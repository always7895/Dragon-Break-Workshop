"""Host lock: one heavy job at a time on this PC (suites, CI, go, game launches)."""
from __future__ import annotations
import argparse, ctypes, csv, hashlib, io, json, os, re, secrets, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager, suppress
from ctypes import wintypes
from pathlib import Path
from modops_hardware import query_dxgi_vram_usage
from modops_shared import owner_gone, owner_record, read_json_or, run_hidden, terminate_tree, wapi, write_json
TOKEN_ENV, LOCK_ENV = "DBW_HOST_LOCK_TOKEN", "MODOPS_HOST_LOCK"
LLM_NAMES = frozenset({"abyss", "basalt", "llama-server", "delta-inference", "vllm", "sglang"})
RAM_MIN_BYTES, VRAM_MIN_MIB = 64 * 1024 ** 3, 24 * 1024
COMFY_BUSY_WAIT_S, COMFY_BUSY_RETRY_S, LLM_RECLAIM_WAIT_S = 6 * 3600, 300, 30
class HostLockError(RuntimeError): pass
def lock_path() -> Path:
    if (override := os.environ.get(LOCK_ENV)): return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Skyrim-ModOps" / "host.lock"
def _read_record(path: Path): return read_json_or(path)
def basalt_resume_path() -> Path: return lock_path().with_name("resume-basalt.json")
def resume_llm_servers(*, force=False, starter=None, env=None, max_age_s=6 * 3600) -> dict:
    e, marker = os.environ if env is None else env, basalt_resume_path()
    if e.get("MODOPS_NO_MODEL_CONFIG") == "1" or e.get("MODOPS_AUTO_RESUME_BASALT") == "0" or _HELD: return {"ok": False, "reason": "RESUME_GATED"}
    rec = read_json_or(marker)
    marker.unlink(missing_ok=True)  # consumed once, fresh or stale, so a missing launcher never loops
    if not force and (not isinstance(rec, dict) or time.time() - float(rec.get("stopped_at") or 0) > max_age_s): return {"ok": False, "reason": "NO_MARKER"}
    return (starter or (lambda: __import__("modops_models").ensure_executor_server("basalt", env=e)))()
def _try_create(path: Path, purpose: str, token: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try: fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError: return False
    with os.fdopen(fd, "w", encoding="utf-8") as h: json.dump({**owner_record(), "purpose": purpose, "token": token}, h)
    return True
def _dead_record(path: Path):
    """The dead owner's record, None for a lock left empty or truncated for 5 s, or False while it may be live."""
    try: age = time.time() - path.stat().st_mtime
    except OSError: return False
    record = _read_record(path)
    return record if (record is None and age > 5) or owner_gone(record) else False
@contextmanager
def _guard(path: Path):
    """A named mutex serialises create and stale takeover, so no third creator lands in the takeover rename gap."""
    if os.name != "nt":  # shortcut: POSIX keeps the rename gap; add fcntl.flock on the lock dir if hosts ever run there
        yield
        return
    k32, name = ctypes.WinDLL("kernel32", use_last_error=True), "Local\\DBW-HostLock-" + hashlib.sha256(str(path.absolute()).casefold().encode()).hexdigest()[:32]
    if not (h := wapi(k32, "CreateMutexW", wintypes.HANDLE, wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)(None, False, name)): raise HostLockError("host lock guard: CreateMutexW failed")
    try:
        if wapi(k32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)(h, 30_000) not in (0, 0x80): raise HostLockError("host lock guard busy")
        try: yield
        finally: wapi(k32, "ReleaseMutex", wintypes.BOOL, wintypes.HANDLE)(h)
    finally: wapi(k32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(h)
@contextmanager
def held(purpose: str, timeout: float = 600, poll: float = 2.0):
    path, inherited = lock_path(), os.environ.get(TOKEN_ENV)
    if inherited and (_read_record(path) or {}).get("token") == inherited:
        yield inherited
        return
    token, deadline = secrets.token_hex(16), time.monotonic() + timeout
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
        record = _read_record(path)
        if time.monotonic() >= deadline: raise HostLockError(f"host lock busy: held by {record} ; {purpose!r} refused")
        time.sleep(poll)
    try: yield token
    finally:
        if (_read_record(path) or {}).get("token") == token: path.unlink(missing_ok=True)
        if "unittest" not in sys.modules and purpose.startswith(("bootstrap", "go", "worldqa", "soak", "c1", "verify", "l3")):
            with suppress(Exception): resume_llm_servers(starter=lambda: __import__("modops_models").ensure_executor_server("basalt", timeout=0))
def llm_pids_from_tasklist(text: str) -> list[int]: return [int(r[1]) for r in csv.reader(io.StringIO(text)) if len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() in LLM_NAMES and r[1].isdigit()]
def _tasklist_csv() -> str:
    if os.name == "nt":
        try:
            from modops_stability import _toolhelp_processes
            buf = io.StringIO()
            w = csv.writer(buf)
            for pid, (_, exe) in _toolhelp_processes(strict=True).items(): w.writerow([exe, str(pid)])
            return buf.getvalue()
        except Exception: pass
    return run_hidden(["tasklist", "/FO", "CSV", "/NH"], timeout=30).stdout
CPU_LLM = re.compile(r"(?i)(?:(?:-ngl|--n-gpu-layers)\s+0\b|nemotron-decision|piccolo_vl_server)")
def _cpu_only_llm_pids(pids) -> set[int]:  # 0-VRAM CPU System One servers among pids, by command line; empty when unknown
    if not pids or os.name != "nt": return set()
    query = "Get-CimInstance Win32_Process -Filter '" + " OR ".join(f"ProcessId={int(p)}" for p in pids) + "' | ForEach-Object { '' + $_.ProcessId + ' ' + $_.CommandLine }"
    try: out = run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query], timeout=30).stdout or ""
    except Exception: return set()
    return {int(f[0]) for f in (line.split(None, 1) for line in out.splitlines()) if len(f) == 2 and f[0].isdigit() and CPU_LLM.search(f[1])}
def stop_llm_servers() -> list[int]:
    listing = _tasklist_csv()
    pids = llm_pids_from_tasklist(listing)
    keep = _cpu_only_llm_pids(pids)  # GPU servers go before Skyrim; CPU-only System One servers keep running
    if any(len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() == "abyss" and r[1].isdigit() for r in csv.reader(io.StringIO(listing))):
        stop_abyss()
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else: remaining = pids
    for pid in (p for p in remaining if p not in keep): terminate_tree(pid, timeout=30)
    if (basalt := [int(r[1]) for r in csv.reader(io.StringIO(listing)) if len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() == "basalt" and r[1].isdigit() and int(r[1]) not in keep]): write_json(basalt_resume_path(), {"stopped_at": time.time(), "pids": basalt})  # none stopped: keep a pending marker
    return [p for p in pids if p not in keep]
class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD), ("total_phys", ctypes.c_uint64), ("avail_phys", ctypes.c_uint64), ("total_page", ctypes.c_uint64), ("avail_page", ctypes.c_uint64), ("total_virtual", ctypes.c_uint64), ("avail_virtual", ctypes.c_uint64), ("avail_extended", ctypes.c_uint64)]
def free_ram_bytes() -> int:
    status = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
    if not ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)): raise HostLockError("cannot read RAM: GlobalMemoryStatusEx failed")
    return status.avail_phys
def free_vram_mib() -> int:
    try: return max(int(l) for l in run_hidden(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], timeout=30, check=True).stdout.split())
    except (OSError, subprocess.SubprocessError, ValueError) as exc: raise HostLockError(f"cannot read VRAM via nvidia-smi: {exc}") from None
def _stop_studio_service(service: str) -> str | None:
    path = Path(os.environ.get("MODOPS_LOCAL_SETTINGS") or Path(__file__).resolve().parents[1] / "config" / "local-settings.json")
    settings = read_json_or(path)
    root, python = (settings or {}).get("studio_root"), (settings or {}).get("studio_python")
    if not (isinstance(root, str) and root.strip() and isinstance(python, str) and python.strip()): return None
    try: rc = run_hidden([python, "-X", "utf8", "-m", "studio.services", "stop", service], cwd=root, text=False, timeout=120).returncode
    except (OSError, subprocess.SubprocessError) as exc: return f"{service} stop failed: {exc}"
    return f"stopped {service}" if rc == 0 else f"{service} stop exit {rc}"
def stop_comfy() -> str | None: return _stop_studio_service("comfy")
def stop_abyss() -> str | None: return _stop_studio_service("abyss")
def guard_game_launch() -> None:
    stopped = stop_llm_servers()
    ram, vram = free_ram_bytes(), free_vram_mib()
    if stopped and (ram < RAM_MIN_BYTES or vram < VRAM_MIN_MIB) and LLM_RECLAIM_WAIT_S > 0:
        deadline = time.monotonic() + LLM_RECLAIM_WAIT_S
        while (ram < RAM_MIN_BYTES or vram < VRAM_MIN_MIB) and time.monotonic() < deadline:
            time.sleep(2)
            ram, vram = free_ram_bytes(), free_vram_mib()
    comfy = None
    if vram < VRAM_MIN_MIB:
        comfy = stop_comfy()
        for _ in range(COMFY_BUSY_WAIT_S // COMFY_BUSY_RETRY_S):
            if not (comfy or "").startswith("comfy stop exit"): break
            print(f"[hostlock] ComfyUI busy (production); retry in {COMFY_BUSY_RETRY_S} s", flush=True)
            time.sleep(COMFY_BUSY_RETRY_S)
            comfy = stop_comfy()
        deadline = time.monotonic() + 30
        while comfy and not comfy.startswith("comfy stop exit") and vram < VRAM_MIN_MIB and time.monotonic() < deadline:
            time.sleep(2)
            vram = free_vram_mib()
    if ram < RAM_MIN_BYTES or vram < VRAM_MIN_MIB: raise HostLockError(f"game launch refused: free RAM {ram / 1024 ** 3:.1f} GB (need 64), free VRAM {vram / 1024:.1f} GB (need 24); stopped LLM pids {stopped}" + (f"; {comfy}" if comfy else ""))
GPU_MUTEX, GIB, PROBE_TIMEOUT_S, WAIT_ABANDONED = "Local\\DBW_GPU_MUTEX_v1", 1 << 30, 0.8, 0x00000080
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
    for name in resident: (http_post or _loopback_json)(f"http://127.0.0.1:{int(port)}/api/generate", {"model": name, "keep_alive": 0})
def vram_floor_ok(free, total, stage_min): return free >= stage_min + max(2 * GIB, int(0.15 * total))
def handoff_gpu_to_skyrim(port, *, vram_usage=None, stage_min=0, http_get=None, http_post=None, timeout_s=HANDOFF_TIMEOUT_S, clock=time.monotonic, sleep=time.sleep):
    """Evict every resident Ollama model, then wait for /api/ps == [] and, if any was resident, the VRAM floor.
    A port nobody listens on means Ollama is not running: nothing is resident. Unrelated desktop VRAM churn is never compared."""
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
        # shortcut: no DXGI reading (None) leaves /api/ps as the only evidence; grant_gpu_stage still refuses unverified VRAM
        if not listed() and (not resident or (vram := probe()) is None or vram_floor_ok(*vram, stage_min)): return {"ok": True, "status": "GPU_HANDED_OFF", "evicted": resident}
        if clock() >= deadline: raise ModelGuardError("GPU_LEASE_REFUSED", "OLLAMA_EVICT_TIMEOUT")
        sleep(HANDOFF_POLL_S)
_HELD = set()  # a Windows mutex is re-entrant for its owner thread, so in-process holders are tracked here
class GpuLease:
    """<mo2_root>/modops/gpu_lease.lock behind a named mutex: one GPU holder (LLM or graphics stage) at a time.
    WAIT_ABANDONED means a holder died mid-stage, so the GPU is dirty: on_abandoned (Ollama eviction) reruns and the
    stale file goes. Local mutexes are per session, so a file whose owner still lives (runner vs desktop) is kept."""
    def __init__(self, mo2_root, holder, *, mutex_name=GPU_MUTEX, on_abandoned=None):
        self.path, self.holder, self.mutex_name, self._h = Path(mo2_root) / "modops" / "gpu_lease.lock", holder, mutex_name, None
        self.on_abandoned, self.abandoned = on_abandoned, False
    def __enter__(self):
        if self.mutex_name in _HELD: raise ModelGuardError("GPU_LEASE_BUSY", self.mutex_name)
        if os.name == "nt":
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._h = wapi(k32, "CreateMutexW", wintypes.HANDLE, wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)(None, False, self.mutex_name)
            rc = wapi(k32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)(self._h, 0) if self._h else None
            if rc not in (0, WAIT_ABANDONED):
                self._close(False)
                raise ModelGuardError("GPU_LEASE_BUSY", self.mutex_name)
            self.abandoned = rc == WAIT_ABANDONED
        try:  # from here on we own the mutex (an abandoned one too), so every failure must release it
            if self.abandoned or (self.path.exists() and owner_gone(read_json_or(self.path))):  # a dead holder left the GPU dirty too
                self.abandoned = True
                self.path.unlink(missing_ok=True)
                if self.on_abandoned: self.on_abandoned()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try: fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError: raise ModelGuardError("GPU_LEASE_BUSY", str(self.path)) from None
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f: json.dump({"holder": self.holder, **owner_record()}, f)
        except BaseException:
            self._close(True)
            raise
        _HELD.add(self.mutex_name)
        return self
    def __exit__(self, *exc):
        try: self.path.unlink(missing_ok=True)
        finally:
            _HELD.discard(self.mutex_name)
            self._close(True)
        if self.holder in ("worldqa_launch", "live_soak") and "unittest" not in sys.modules and not lock_path().is_file():
            with suppress(Exception): resume_llm_servers(starter=lambda: __import__("modops_models").ensure_executor_server("basalt", timeout=0))
    def _close(self, owned):
        if self._h:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            if owned: wapi(k32, "ReleaseMutex", wintypes.BOOL, wintypes.HANDLE)(self._h)
            wapi(k32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(self._h)
        self._h = None
def grant_gpu_stage(mo2_root, stage, stage_min, *, vram_query=None, evict=None, mutex_name=GPU_MUTEX):  # lease, evict, floor
    lease = GpuLease(mo2_root, stage, mutex_name=mutex_name, on_abandoned=evict).__enter__()
    try:
        if evict and not lease.abandoned: evict()
        vram = (vram_query or query_dxgi_vram_usage)()
        if vram is None or not vram_floor_ok(*vram, stage_min): raise ModelGuardError("GPU_LEASE_REFUSED", "VRAM_UNVERIFIED" if vram is None else "VRAM_FLOOR")
    except BaseException:
        lease.__exit__(None, None, None)
        raise
    return lease
def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run a command while holding the host lock.")
    run = parser.add_subparsers(dest="cmd", required=True).add_parser("run")
    run.add_argument("purpose")
    run.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    cmd[0] = shutil.which(cmd[0]) or cmd[0]
    try:
        with held(args.purpose) as token: return subprocess.run(cmd, env=dict(os.environ, **{TOKEN_ENV: token}), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except HostLockError as exc:
        print(f"[hostlock] {exc}", file=sys.stderr)
        return 3
if __name__ == "__main__": raise SystemExit(_main(sys.argv[1:]))
