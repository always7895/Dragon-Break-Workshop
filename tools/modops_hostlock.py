"""Host lock: one heavy job at a time on this PC (suites, CI, launches)."""
from __future__ import annotations
import argparse, ctypes, csv, hashlib, io, json, os, re, secrets, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager, suppress
from ctypes import wintypes
from pathlib import Path
from modops_hardware import memory_status, query_dxgi_vram_usage
from modops_shared import owner_gone, owner_record, process_start, read_json_or, run_hidden, terminate_tree, wapi, write_json
TOKEN_ENV, LOCK_ENV = "DBW_HOST_LOCK_TOKEN", "MODOPS_HOST_LOCK"
LLM_NAMES = frozenset({"abyss", "basalt", "llama-server", "delta-inference", "vllm", "sglang"})
RAM_MIN_BYTES, VRAM_MIN_MIB = 64 * 1024 ** 3, 24 * 1024
COMFY_BUSY_WAIT_S, COMFY_BUSY_RETRY_S, LLM_RECLAIM_WAIT_S = 6 * 3600, 15, 30
# SYNCHRONIZE | MUTEX_MODIFY_STATE for SYSTEM, Administrators, NETWORK SERVICE (CI) and interactive users
MUTEX_ACCESS, MUTEX_SDDL = 0x100001, "D:P(A;;0x100001;;;SY)(A;;0x100001;;;BA)(A;;0x100001;;;NS)(A;;0x100001;;;IU)"
class HostLockError(RuntimeError): pass
class HostLockBusy(HostLockError): pass
def lock_path() -> Path:
    if (override := os.environ.get(LOCK_ENV)): return Path(override)
    if os.name == "nt": return Path(os.environ.get("PUBLIC") or r"C:\Users\Public") / "Skyrim-ModOps" / "host.lock"  # shared by all sessions
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Skyrim-ModOps" / "host.lock"
def basalt_resume_path() -> Path:  # per user: CI in session 0 must never start the user's Basalt
    if os.environ.get(LOCK_ENV): return lock_path().with_name("resume-basalt.json")
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Skyrim-ModOps" / "resume-basalt.json"
def skyrim_live() -> bool:  # an unreadable process list counts as live: never risk Skyrim's VRAM
    try: return bool(__import__("modops_stability").skyrim_pids())
    except Exception: return True
def resume_llm_servers(*, force=False, starter=None, env=None, max_age_s=6 * 3600, timeout=None) -> dict:
    e, marker = os.environ if env is None else env, basalt_resume_path()
    if e.get("MODOPS_NO_MODEL_CONFIG") == "1" or e.get("MODOPS_AUTO_RESUME_BASALT") == "0" or skyrim_live(): return {"ok": False, "reason": "RESUME_GATED"}
    rec, now = read_json_or(marker), time.time()
    at = rec.get("stopped_at") if isinstance(rec, dict) else None
    if not force and not (type(at) in (int, float) and now - max_age_s <= at <= now + 5):  # bool, NaN, infinity, stale and future all fail
        marker.unlink(missing_ok=True)
        return {"ok": False, "reason": "NO_MARKER"}
    opts = {k: v for k, v in (("env", env), ("timeout", timeout)) if v is not None}
    if starter is None and _basalt_pids(_tasklist_csv()): opts["spawner"] = lambda argv: None  # already loading: wait for health, never start a second one
    result = (starter or (lambda: __import__("modops_models").ensure_executor_server("basalt", **opts)))()
    if result.get("ok") or result.get("reason") == "LAUNCHER_NOT_FOUND": marker.unlink(missing_ok=True)  # any other failure retries on the next release
    return result
def _try_create(path: Path, purpose: str, token: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try: fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError: return False
    with os.fdopen(fd, "w", encoding="utf-8") as h: json.dump({**owner_record(), "purpose": purpose, "token": token}, h)
    return True
def _boot_time() -> float:
    return time.time() - wapi(ctypes.WinDLL("kernel32"), "GetTickCount64", ctypes.c_uint64)() / 1000.0 if os.name == "nt" else 0.0
def _dead_record(path: Path):
    try: mtime = path.stat().st_mtime
    except OSError: return False
    record = read_json_or(path)  # a lock older than this boot is dead even if another account reused its PID
    if isinstance(record, dict) and type(start := record.get("start")) is int and process_start(record.get("pid")) == start: return False  # alive, whatever the clock says
    return record if (record is None and time.time() - mtime > 5) or mtime < _boot_time() - 2.0 or owner_gone(record) else False
class _SecurityAttributes(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("descriptor", wintypes.LPVOID), ("inherit", wintypes.BOOL)]
def _create_mutex(k32, name: str):
    a32, sd = ctypes.WinDLL("advapi32", use_last_error=True), wintypes.LPVOID()
    convert = wapi(a32, "ConvertStringSecurityDescriptorToSecurityDescriptorW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID), wintypes.LPVOID)
    if not convert(MUTEX_SDDL, 1, ctypes.byref(sd), None): raise HostLockError(f"host lock guard: SDDL error {ctypes.get_last_error()}")
    try:
        sa = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), sd, False)
        create = wapi(k32, "CreateMutexExW", wintypes.HANDLE, wintypes.LPVOID, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
        if not (h := create(ctypes.byref(sa), name, 0, MUTEX_ACCESS)): raise HostLockError(f"host lock guard: CreateMutexExW error {ctypes.get_last_error()}")
        return h
    finally: wapi(k32, "LocalFree", wintypes.LPVOID, wintypes.LPVOID)(sd)
@contextmanager
def _guard(path: Path):
    if os.name != "nt":  # shortcut: POSIX keeps the rename gap; add fcntl.flock on the lock dir if hosts ever run there
        yield
        return
    k32, name = ctypes.WinDLL("kernel32", use_last_error=True), "Global\\DBW-HostLock-" + hashlib.sha256(str(path.absolute()).casefold().encode()).hexdigest()[:32]
    h = _create_mutex(k32, name)
    try:
        if wapi(k32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)(h, 30_000) not in (0, 0x80): raise HostLockError("host lock guard busy")
        try: yield
        finally: wapi(k32, "ReleaseMutex", wintypes.BOOL, wintypes.HANDLE)(h)
    finally: wapi(k32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(h)
@contextmanager
def held(purpose: str, timeout: float = 600, poll: float = 2.0):
    path, inherited = lock_path(), os.environ.get(TOKEN_ENV)
    if inherited and (read_json_or(path) or {}).get("token") == inherited:
        yield inherited
        return
    token, deadline, told = secrets.token_hex(16), time.monotonic() + timeout, False
    while True:
        with _guard(path):  # every creator and taker holds the guard, so path cannot be recreated in the rename gap
            if _try_create(path, purpose, token): break
            if (dead := _dead_record(path)) is not False:
                grave = path.with_name(f"{path.name}.{token}.stale")
                try: os.replace(path, grave)  # rename, then re-judge the moved file: never delete a lock another waiter just took
                except OSError: continue
                if _dead_record(grave) == dead: grave.unlink(missing_ok=True)
                else:
                    with suppress(OSError): os.rename(grave, path)  # only a pre-guard process can still race here
                continue
        record = read_json_or(path)
        if not told: print(f"[hostlock] 等待另一個工作結束：{(record or {}).get('purpose', '不明')}（最多 {timeout / 60:.0f} 分鐘）", file=sys.stderr, flush=True)
        told = True
        if time.monotonic() >= deadline: raise HostLockBusy(f"host lock busy: held by {record} ; {purpose!r} refused")
        time.sleep(poll)
    try: yield token
    finally:
        if (read_json_or(path) or {}).get("token") == token:
            for _ in range(10):
                try:
                    path.unlink(missing_ok=True)
                    break
                except PermissionError: time.sleep(0.05)
        if "unittest" not in sys.modules and basalt_resume_path().is_file():
            try: result = resume_llm_servers(timeout=45)
            except Exception as exc: result = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
            if not result.get("ok") and result.get("reason") != "RESUME_GATED": print(f"[hostlock] Basalt not resumed: {result.get('reason')}", file=sys.stderr, flush=True)
def llm_pids_from_tasklist(text: str) -> list[int]: return [int(r[1]) for r in csv.reader(io.StringIO(text)) if len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() in LLM_NAMES and r[1].isdigit()]
def _basalt_pids(text: str) -> list[int]: return [int(r[1]) for r in csv.reader(io.StringIO(text)) if len(r) >= 2 and r[0].casefold() in ("basalt", "basalt.exe") and r[1].isdigit()]
def _tasklist_csv() -> str:
    if os.name == "nt":
        try:
            from modops_stability import _toolhelp_processes
            return "".join(f'"{exe}","{pid}"\n' for pid, (_, exe) in _toolhelp_processes(strict=True).items())
        except Exception: pass
    return run_hidden(["tasklist", "/FO", "CSV", "/NH"], timeout=30).stdout
CPU_LLM = re.compile(r"(?i)(?:(?:-ngl|--n-gpu-layers)\s+0\b|nemotron-decision|piccolo_vl_server)")
def _cpu_only_llm_pids(pids) -> set[int]:  # 0-VRAM CPU System One servers among pids, by command line; empty when unknown
    if not pids or os.name != "nt": return set()
    query = "Get-CimInstance Win32_Process -Filter '" + " OR ".join(f"ProcessId={int(p)}" for p in pids) + "' | ForEach-Object { '' + $_.ProcessId + ' ' + $_.CommandLine }"
    try: out = run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query], timeout=30).stdout or ""
    except Exception: return set()
    return {int(f[0]) for f in (line.split(None, 1) for line in out.splitlines()) if len(f) == 2 and f[0].isdigit() and CPU_LLM.search(f[1])}
_REAL = (terminate_tree, run_hidden, subprocess.run)
def _under_test() -> bool: return "unittest" in sys.modules and (terminate_tree, run_hidden, subprocess.run) == _REAL  # a test that replaces none of them never stops a real program
def stop_llm_servers(*, spare_refusing=False) -> list[int]:
    if _under_test(): return []
    listing = _tasklist_csv()
    pids = llm_pids_from_tasklist(listing)
    keep = _cpu_only_llm_pids(pids)  # GPU servers go before Skyrim; CPU-only System One servers keep running
    if (abyss := {int(r[1]) for r in csv.reader(io.StringIO(listing)) if len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() == "abyss" and r[1].isdigit()}):
        if not (answer := stop_abyss() or "stopped").startswith("stopped") and spare_refusing: keep |= abyss
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else: remaining = pids
    if spare_refusing: keep |= {*remaining} - {*_basalt_pids(listing)}  # the owner plays: end only what resume_llm_servers starts again
    for pid in (p for p in remaining if p not in keep): terminate_tree(pid, timeout=30)
    if (basalt := [p for p in _basalt_pids(listing) if p not in keep]): write_json(basalt_resume_path(), {"stopped_at": time.time(), "pids": basalt})  # none stopped: keep a pending marker
    return [p for p in pids if p not in keep]
def _ram(field) -> int:
    if not (status := memory_status()): raise HostLockError("cannot read RAM: GlobalMemoryStatusEx failed")
    return getattr(status, field)
def free_ram_bytes() -> int: return _ram("q0")  # ullAvailPhys
def _vram_mib(field, index) -> int:
    try: return max(int(l) for l in run_hidden(["nvidia-smi", "--query-gpu=memory." + field, "--format=csv,noheader,nounits"], timeout=30, check=True).stdout.split())
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        if (dxgi := query_dxgi_vram_usage()) is None: raise HostLockError(f"cannot read VRAM via nvidia-smi or DXGI: {exc}") from None
        return dxgi[index] >> 20  # AMD and Intel
def free_vram_mib() -> int: return _vram_mib("free", 0)
def launch_floor(ram=None, vram=None) -> tuple[int, int]:  # what must be free: 64/24 GB, or the share of a smaller PC a launch can really get
    return min(RAM_MIN_BYTES, (_ram("total_phys") if ram is None else ram) // 2), min(VRAM_MIN_MIB, (_vram_mib("total", 1) if vram is None else vram) * 3 // 4)
IDLE_S, MIN_FREE = 600, 20 << 30
def hold(processes, disk, growing=False):
    """(reason, detail) why no heavy job may start by itself now, cheapest first; ("", "") when it may. processes: {pid: (parent, exe)}."""
    import modops_hardware as hw, modops_stability as st
    pids = lambda exe: [pid for pid, (_, name) in processes.items() if name.casefold() == exe]
    if pids("skyrimse.exe"): return "GAME_RUNNING", ""
    if pids("modorganizer.exe"): return "MO2_OPEN", ""
    if any(hw.session_of(p) == hw.session_of(os.getpid()) for p in pids("logonui.exe")): return "SCREEN_LOCKED", ""
    if hw.on_battery(): return "ON_BATTERY", ""
    if (last := st._last_input_tick()) is not None and (st._tick_ms() - last) % (1 << 32) < IDLE_S * 1000 or hw.gamepad_used(): return "OWNER_ACTIVE", ""
    if hw.screen_taken(): return "FULL_SCREEN", ""
    if lock_path().is_file() and _dead_record(lock_path()) is False: return "HOST_BUSY", ""
    if growing: return "DOWNLOADING", ""
    if (free := shutil.disk_usage(disk).free) < MIN_FREE: return "DISK_SHORT", free >> 30
    if free_vram_mib() >= launch_floor()[1]: return "", ""
    servers = {pid for pid, (_, name) in processes.items() if name.casefold().rsplit(".", 1)[0] in LLM_NAMES}
    return ("", "") if servers - _cpu_only_llm_pids(servers) else ("GPU_BUSY", "")  # go stops AI servers on the GPU itself
def _stop_studio_service(service: str, action="stop") -> str | None:
    if _under_test(): return None
    path = Path(os.environ.get("MODOPS_LOCAL_SETTINGS") or Path(__file__).resolve().parents[1] / "config" / "local-settings.json")
    settings = read_json_or(path)
    root, python = (settings or {}).get("studio_root"), (settings or {}).get("studio_python")
    if not (isinstance(root, str) and root.strip() and isinstance(python, str) and python.strip()): return None
    try: rc = run_hidden([python, "-X", "utf8", "-m", "studio.services", action, service], cwd=root, text=False, timeout=120).returncode
    except (OSError, subprocess.SubprocessError) as exc: return f"{service} {action} failed: {exc}"
    return f"{'stopped' if action == 'stop' else 'started'} {service}" if rc == 0 else f"{service} {action} exit {rc}"
def stop_comfy() -> str | None: return _stop_studio_service("comfy")
def stop_abyss() -> str | None: return _stop_studio_service("abyss")
def guard_game_launch() -> None:
    stopped, (need_ram, need_vram) = stop_llm_servers(), launch_floor()
    ram, vram = free_ram_bytes(), free_vram_mib()
    if stopped and (ram < need_ram or vram < need_vram) and LLM_RECLAIM_WAIT_S > 0:
        deadline = time.monotonic() + LLM_RECLAIM_WAIT_S
        while (ram < need_ram or vram < need_vram) and time.monotonic() < deadline:
            time.sleep(2)
            ram, vram = free_ram_bytes(), free_vram_mib()
    comfy = None
    if vram < need_vram:
        comfy = stop_comfy()
        for attempt in range(COMFY_BUSY_WAIT_S // COMFY_BUSY_RETRY_S):
            if not (comfy or "").startswith("comfy stop exit"): break
            if not attempt: print(f"[hostlock] 顯示卡正由 ComfyUI 生產使用，每 {COMFY_BUSY_RETRY_S} 秒再試一次（最多 {COMFY_BUSY_WAIT_S // 3600} 小時）", flush=True)
            time.sleep(COMFY_BUSY_RETRY_S)
            comfy = stop_comfy()
        deadline = time.monotonic() + 30
        while comfy and not comfy.startswith("comfy stop exit") and vram < need_vram and time.monotonic() < deadline:
            time.sleep(2)
            vram = free_vram_mib()
    if ram < need_ram or vram < need_vram: raise HostLockError(f"game launch refused: free RAM {ram / 1024 ** 3:.1f} GB (need {need_ram / 1024 ** 3:.0f}), free VRAM {vram / 1024:.1f} GB (need {need_vram / 1024:.0f}); stopped LLM pids {stopped}" + (f"; {comfy}" if comfy else ""))
def comfy_online() -> bool:
    try: return bool(_loopback_json("http://127.0.0.1:8188/system_stats"))
    except (OSError, ValueError, ModelGuardError): return False
def guard_play(poll=15) -> int:
    """The owner plays from MO2: free the GPU of what we can start again, name the other programs in gpu-kept.json for the owner, and give it back afterwards."""
    busy, comfy = True, False
    while skyrim_live():
        holder = read_json_or(lock_path()) if lock_path().is_file() and _dead_record(lock_path()) is False else None
        if holder and str(holder.get("purpose")).startswith("modops go"): return 0  # that game belongs to a go; a suite or CI must not keep the GPU from the owner
        if busy:
            comfy = comfy or comfy_online()
            stop_llm_servers(spare_refusing=True)
            with suppress(ModelGuardError, OSError, ValueError): handoff_gpu_to_skyrim(11434)
            busy = (stop_comfy() or "").startswith("comfy stop exit")
            kept = llm_pids_from_tasklist(listing := _tasklist_csv())
            kept = {str(p) for p in {*kept} - _cpu_only_llm_pids(kept)}
            write_json(lock_path().with_name("gpu-kept.json"), {"at": time.time(), "names": sorted({row[0] for row in csv.reader(io.StringIO(listing)) if row[1] in kept})})
        time.sleep(poll)
    resume_llm_servers(max_age_s=7 * 86400)
    if comfy and not busy: _stop_studio_service("comfy", "start")
    return 0
GIB, PROBE_TIMEOUT_S = 1 << 30, 0.8
HANDOFF_TIMEOUT_S, HANDOFF_POLL_S = 6.0, 0.25  # bounded 5-8 s wait for Ollama to free VRAM
class ModelGuardError(Exception):
    def __init__(self, status, reason):
        self.status, self.reason = status, reason
        super().__init__(reason)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): raise urllib.error.HTTPError(req.full_url, code, "REDIRECT_REFUSED", headers, fp)
def _loopback_json(url, payload=None):  # literal 127.0.0.1 only (names can rebind), no env proxy, no redirect
    if urllib.parse.urlsplit(url).hostname != "127.0.0.1": raise ModelGuardError("UNAVAILABLE", "LOCAL_URL_NOT_LOOPBACK")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect).open(req, timeout=PROBE_TIMEOUT_S) as resp: return json.loads(resp.read(1 << 20))
def evict_ollama(port, resident, *, http_post=None):  # keep_alive 0 frees VRAM before a GPU stage
    if http_post is None and _under_test(): return
    for name in resident: (http_post or _loopback_json)(f"http://127.0.0.1:{int(port)}/api/generate", {"model": name, "keep_alive": 0})
def vram_floor_ok(free, total, stage_min): return free >= stage_min + max(2 * GIB, int(0.15 * total))
def handoff_gpu_to_skyrim(port, *, vram_usage=None, stage_min=0, http_get=None, http_post=None, timeout_s=HANDOFF_TIMEOUT_S, clock=time.monotonic, sleep=time.sleep):
    if not 5.0 <= timeout_s <= 8.0: raise ValueError("HANDOFF_TIMEOUT_OUT_OF_RANGE")
    get, probe, ps_url = http_get or _loopback_json, vram_usage or query_dxgi_vram_usage, f"http://127.0.0.1:{int(port)}/api/ps"
    def listed():
        try: return [m["name"] for m in get(ps_url).get("models", [])]
        except OSError as exc:  # urllib wraps only connect-phase errors in URLError; Windows loopback refusal outlasts 0.8 s
            if isinstance(getattr(exc, "reason", exc), ConnectionRefusedError) or isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError): return []
            raise
        except (KeyError, AttributeError, TypeError, ValueError) as exc: raise ModelGuardError("GPU_LEASE_REFUSED", "OLLAMA_PS_MALFORMED") from exc
    if not (resident := listed()): return {"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}
    evict_ollama(port, resident, http_post=http_post)
    deadline = clock() + timeout_s
    while True:
        # shortcut: no DXGI reading (None) leaves /api/ps as the only evidence; guard_game_launch still checks free VRAM
        if not listed() and (not resident or (vram := probe()) is None or vram_floor_ok(*vram, stage_min)): return {"ok": True, "status": "GPU_HANDED_OFF", "evicted": resident}
        if clock() >= deadline: raise ModelGuardError("GPU_LEASE_REFUSED", "OLLAMA_EVICT_TIMEOUT")
        sleep(HANDOFF_POLL_S)
def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run a command while holding the host lock.")
    (sub := parser.add_subparsers(dest="cmd", required=True)).add_parser("play", help="free the GPU while the owner plays")
    run = sub.add_parser("run")
    run.add_argument("--timeout", type=float, default=600, help="seconds to wait for the lock; goes before the purpose")
    run.add_argument("--beside", action="store_true", help="after the wait run beside the other job at low priority, but never beside the game")
    run.add_argument("purpose")
    run.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.cmd == "play": return guard_play()
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    cmd[0] = shutil.which(cmd[0]) or cmd[0]
    try:
        with held(args.purpose, timeout=args.timeout) as token: return subprocess.run(cmd, env=dict(os.environ, **{TOKEN_ENV: token}), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except HostLockError as exc:
        if args.beside and isinstance(exc, HostLockBusy):  # a go holds the lock for hours, its game only for minutes
            while skyrim_live(): time.sleep(15)
            return subprocess.run(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)).returncode
        print(f"[hostlock] {exc}", file=sys.stderr)
        return 3
if __name__ == "__main__": raise SystemExit(_main(sys.argv[1:]))
