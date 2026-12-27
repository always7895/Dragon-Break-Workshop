"""Host lock: one heavy job at a time on this PC (suites, CI, launches)."""
from __future__ import annotations
import argparse, ctypes, csv, hashlib, io, json, os, re, secrets, shlex, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager, suppress
from ctypes import wintypes
from pathlib import Path
from modops_hardware import memory_status, query_dxgi_vram_usage
from modops_shared import owner_gone, owner_record, process_start, read_json_or, run_hidden, terminate_tree, wapi, write_json
TOKEN_ENV, LOCK_ENV = "DBW_HOST_LOCK_TOKEN", "MODOPS_HOST_LOCK"
LLM_NAMES = frozenset({"abyss", "basalt", "llama-server", "delta-inference", "vllm", "sglang", "koboldcpp", "lm studio", "lemonadeserver"})
_SHELL_STEMS = frozenset({"cmd", "powershell", "pwsh", "sh", "bash", "wscript", "cscript", "mshta"})
_BAD_CMD_CH = frozenset("&|;`\n\r><%^")
_TERMINAL_RESUME = frozenset({"LAUNCHER_NOT_FOUND", "ENGINE_EXE_NOT_FOUND", "STUDIO_UNCONFIGURED", "UNSAFE_ENGINE_EXE", "UNKNOWN_ENGINE_KIND"})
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
def vram_handoff_log_path() -> Path: return basalt_resume_path().with_name("vram-handoff.json")
def _dxgi_free_mib() -> int | None:
    with suppress(Exception):
        if (dxgi := query_dxgi_vram_usage()) is not None: return dxgi[0] >> 20
    return None
def _record_handoff(event: dict) -> None:
    with suppress(Exception):
        path = vram_handoff_log_path()
        cur = read_json_or(path)
        events = list(cur.get("events", [])) if isinstance(cur, dict) else []
        events.append({"at": round(time.time(), 3), **event})
        write_json(path, {"schema": "modops.vram-handoff.v1", "events": events[-100:]})
def skyrim_live() -> bool:  # an unreadable process list counts as live: never risk Skyrim's VRAM
    try: return bool(__import__("modops_stability").skyrim_pids())
    except Exception: return True
def _split_cmdline(cmdline: str) -> list[str]:
    if os.name == "nt":
        try:
            s32, k32, n = ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32"), ctypes.c_int()
            fn = wapi(s32, "CommandLineToArgvW", ctypes.POINTER(wintypes.LPWSTR), wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int))
            ptr = fn(cmdline, ctypes.byref(n))
            if ptr:
                try: argv = [ptr[i] for i in range(n.value)]
                finally: wapi(k32, "LocalFree", wintypes.LPVOID, wintypes.LPVOID)(ptr)
                if argv and not argv[0].casefold().endswith(".exe"):  # unquoted lpApplicationName with spaces
                    for i in range(1, min(len(argv), 6)):
                        if (cand := " ".join(argv[:i + 1])).casefold().endswith(".exe"):
                            argv = [cand, *argv[i + 1:]]
                            break
                return argv
        except Exception: pass
    try: return [a.strip('"') for a in shlex.split(cmdline, posix=False)]
    except ValueError: return []
def _extract_port(argv: list[str]) -> int | None:
    for i, a in enumerate(argv[1:], 1):
        val = None
        if a in ("--port", "-p") and i + 1 < len(argv): val = argv[i + 1]
        elif a.startswith(("--port=", "-p=")): val = a.partition("=")[2]
        if val and val.isdigit() and 1024 <= int(val) <= 65535: return int(val)
    return None
def _parse_safe_cmdline(cmdline: str, stem: str) -> tuple[list[str], int | None] | None:
    if any(ch in cmdline for ch in _BAD_CMD_CH): return None
    argv = _split_cmdline(cmdline)
    if not argv or any(not isinstance(a, str) or any(ch in a for ch in _BAD_CMD_CH) for a in argv): return None
    if any(a.startswith("--type=") or a == "--multiprocessing-fork" for a in argv[1:]): return None  # skip child helpers
    p = Path(argv[0])
    if p.stem.casefold() in _SHELL_STEMS or stem in _SHELL_STEMS: return None
    if p.suffix and p.suffix.casefold() != ".exe": return None
    return argv, _extract_port(argv)
def _resume_cmdline_engine(eng: dict, timeout: float = 30.0) -> dict:
    if skyrim_live(): return {"ok": False, "id": eng.get("id", "unknown"), "reason": "RESUME_GATED"}
    argv, port = eng.get("argv"), eng.get("port")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
        return {"ok": False, "id": eng.get("id", "unknown"), "reason": "UNSAFE_ENGINE_EXE"}
    if any(any(ch in a for ch in _BAD_CMD_CH) for a in argv):
        return {"ok": False, "id": eng.get("id", "unknown"), "reason": "UNSAFE_ENGINE_EXE"}
    raw_exe = Path(argv[0])
    if os.name == "nt" and raw_exe.is_absolute() and not re.fullmatch(r"[A-Za-z]:", raw_exe.drive):
        return {"ok": False, "id": eng.get("id", "unknown"), "reason": "UNSAFE_ENGINE_EXE"}  # reject UNC paths
    exe = argv[0] if raw_exe.is_absolute() else (shutil.which(argv[0], path=os.environ.get("PATH", "")) or "")
    if not exe or not Path(exe).is_file():
        return {"ok": False, "id": eng.get("id", "unknown"), "reason": "ENGINE_EXE_NOT_FOUND"}
    models = __import__("modops_models")
    try:
        p, resolved = Path(exe), Path(exe).resolve(strict=True)
    except OSError:
        return {"ok": False, "id": eng.get("id", "unknown"), "reason": "ENGINE_EXE_NOT_FOUND"}
    if (resolved.suffix.casefold() != ".exe" or resolved.stem.casefold() not in (LLM_NAMES - _SHELL_STEMS)
            or (os.name == "nt" and not re.fullmatch(r"[A-Za-z]:", resolved.drive)) or not models._no_link_chain(p)):
        return {"ok": False, "id": eng.get("id", "unknown"), "reason": "UNSAFE_ENGINE_EXE"}
    def ready():
        if not isinstance(port, int) or not models._port_open(port): return False
        return bool(models.probe_local_models(f"http://127.0.0.1:{port}/v1", "openai"))
    if isinstance(port, int) and ready():
        return {"ok": True, "id": eng["id"], "port": port, "started": False}
    live = [int(r[1]) for r in csv.reader(io.StringIO(_tasklist_csv())) if len(r) >= 2 and r[0].casefold() == resolved.name.casefold() and r[1].isdigit()]
    already = bool(live) and (port is None or any(_extract_port(_split_cmdline(c)) == port for c in _llm_cmdlines(live).values()))
    if not already:
        if skyrim_live(): return {"ok": False, "id": eng["id"], "reason": "RESUME_GATED"}
        if models._spawn_detached([str(resolved), *argv[1:]]) is None:
            return {"ok": False, "id": eng["id"], "reason": "SPAWN_FAILED"}
    if not isinstance(port, int): return {"ok": True, "id": eng["id"], "started": not already}
    deadline = time.monotonic() + max(1.0, float(timeout))
    while time.monotonic() < deadline:
        if skyrim_live(): return {"ok": False, "id": eng["id"], "port": port, "reason": "RESUME_GATED"}
        if ready(): return {"ok": True, "id": eng["id"], "port": port, "started": not already}
        time.sleep(0.5)
    return {"ok": False, "id": eng["id"], "port": port, "reason": "NOT_HEALTHY_AFTER_START"}
def resume_llm_servers(*, force=False, starter=None, env=None, max_age_s=6 * 3600, timeout=None, warmup=False) -> dict:
    e, marker = os.environ if env is None else env, basalt_resume_path()
    if e.get("MODOPS_NO_MODEL_CONFIG") == "1" or e.get("MODOPS_AUTO_RESUME_BASALT") == "0" or skyrim_live(): return {"ok": False, "reason": "RESUME_GATED"}
    if marker.is_symlink(): return {"ok": False, "reason": "RESUME_MARKER_LINK"}
    rec, now = read_json_or(marker), time.time()
    at = rec.get("stopped_at") if isinstance(rec, dict) else None
    if not force and not (type(at) in (int, float) and now - max_age_s <= at <= now + 5):  # bool, NaN, infinity, stale and future all fail
        marker.unlink(missing_ok=True)
        return {"ok": False, "reason": "NO_MARKER"}
    if starter is not None:
        result = starter()
        if result.get("ok") or result.get("reason") == "LAUNCHER_NOT_FOUND": marker.unlink(missing_ok=True)
        return result
    with _guard(marker):
        rec, now = read_json_or(marker), time.time()
        at = rec.get("stopped_at") if isinstance(rec, dict) else None
        if not force and not (type(at) in (int, float) and now - max_age_s <= at <= now + 5):
            marker.unlink(missing_ok=True)
            return {"ok": False, "reason": "NO_MARKER"}
        t0, vram_0 = time.monotonic(), _dxgi_free_mib()
        engines = (
            rec["engines"] if isinstance(rec, dict) and isinstance(rec.get("engines"), list) and rec["engines"]
            else [{"id": "basalt", "kind": "launcher"}]
        )
        opts = {k: v for k, v in (("env", env), ("timeout", timeout)) if v is not None}
        if warmup: opts["warmup"] = True
        results, failed_engines = [], []
        for eng in engines:
            if skyrim_live():
                r = {"ok": False, "id": eng.get("id", "unknown"), "reason": "RESUME_GATED"}
                results.append(r)
                failed_engines.append(eng)
                continue
            kind, eid = eng.get("kind", "launcher"), eng.get("id", "basalt")
            if kind == "launcher":
                eopts = dict(opts)
                if eid == "basalt" and _basalt_pids(_tasklist_csv()): eopts["spawner"] = lambda argv: None
                r = __import__("modops_models").ensure_executor_server(eid, **eopts)
            elif kind == "studio":
                msg = _stop_studio_service(eid, "start")
                r = {"ok": bool(msg and msg.startswith("started")), "id": eid, "reason": msg or "STUDIO_UNCONFIGURED"}
            elif kind == "cmdline": r = _resume_cmdline_engine(eng, timeout=timeout or 30)
            else: r = {"ok": False, "id": eid, "reason": "UNKNOWN_ENGINE_KIND"}
            results.append(r)
            if not r.get("ok") and r.get("reason") not in _TERMINAL_RESUME: failed_engines.append(eng)
        if not failed_engines: marker.unlink(missing_ok=True)
        elif isinstance(rec, dict): write_json(marker, {**rec, "engines": failed_engines})
        if len(results) == 1: out = results[0]
        else:
            why = next((r.get("reason") for r in results if not r.get("ok")), "OK")
            out = {"ok": all(r.get("ok") for r in results), "engines": results, "reason": why}
        _record_handoff({
            "event": "RESUME_AFTER_GAME", "ok": bool(out.get("ok")), "elapsed_s": round(time.monotonic() - t0, 3),
            "vram_before_mib": vram_0, "vram_after_mib": _dxgi_free_mib(), "results": results,
        })
        return out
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
GPU_LAYERS = re.compile(r"(?i)(?:^|\s)(?:-ngl|--n-gpu-layers)(?:\s+|=)(?!0\b)\d+\b")
CPU_LLM = re.compile(r"(?i)(?:(?:^|\s)(?:-ngl|--n-gpu-layers)(?:\s+|=)0\b|nemotron-decision|piccolo_vl_server)")
def _llm_cmdlines(pids) -> dict[int, str]:  # {pid: CommandLine} for pids via one CIM query
    if not pids or os.name != "nt": return {}
    query = "Get-CimInstance Win32_Process -Filter '" + " OR ".join(f"ProcessId={int(p)}" for p in pids) + "' | ForEach-Object { '' + $_.ProcessId + ' ' + $_.CommandLine }"
    try: out = run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query], timeout=30).stdout or ""
    except Exception: return {}
    return {int(f[0]): f[1] for f in (line.split(None, 1) for line in out.splitlines()) if len(f) == 2 and f[0].isdigit()}
def _cpu_only_llm_pids(pids) -> set[int]:  # 0-VRAM CPU System One servers among pids, by command line; empty when unknown
    return {pid for pid, cmd in _llm_cmdlines(pids).items() if CPU_LLM.search(cmd) and not GPU_LAYERS.search(cmd)}
_REAL_CPU_ONLY_LLM_PIDS = _cpu_only_llm_pids
_REAL = (terminate_tree, run_hidden, subprocess.run)
def _under_test() -> bool: return "unittest" in sys.modules and (terminate_tree, run_hidden, subprocess.run) == _REAL  # a test that replaces none of them never stops a real program
def _engine_records(listing: str, stopped: list[int], cmdlines: dict[int, str]) -> list[dict]:
    by_stem: dict[str, list[tuple[str, int]]] = {}
    want = set(stopped)
    for r in csv.reader(io.StringIO(listing)):
        if len(r) >= 2 and r[1].isdigit() and (pid := int(r[1])) in want:
            by_stem.setdefault(r[0].rsplit(".", 1)[0].casefold(), []).append((r[0], pid))
    out = []
    for stem, pairs in by_stem.items():
        epids, exe = [p for _, p in pairs], pairs[0][0]
        if stem == "basalt": out.append({"id": "basalt", "kind": "launcher", "exe": exe, "pids": epids})
        elif stem == "abyss": out.append({"id": "abyss", "kind": "studio", "exe": exe, "pids": epids})
        else:
            seen_keys = set()
            for p in epids:
                if p not in cmdlines or not (parsed := _parse_safe_cmdline(cmdlines[p], stem)): continue
                key = (stem, parsed[1], tuple(parsed[0]))
                if key not in seen_keys:
                    seen_keys.add(key)
                    out.append({"id": stem, "kind": "cmdline", "exe": exe, "pids": [p], "argv": parsed[0], "port": parsed[1]})
    return out
def stop_llm_servers(*, spare_refusing=False) -> list[int]:
    if _under_test(): return []
    listing, vram_0 = _tasklist_csv(), _dxgi_free_mib()
    pids = llm_pids_from_tasklist(listing)
    if _cpu_only_llm_pids is _REAL_CPU_ONLY_LLM_PIDS:
        cmds = _llm_cmdlines(pids)
        keep = {pid for pid, cmd in cmds.items() if CPU_LLM.search(cmd) and not GPU_LAYERS.search(cmd)}
    else:
        cmds, keep = {}, _cpu_only_llm_pids(pids)
    if (abyss := {int(r[1]) for r in csv.reader(io.StringIO(listing)) if len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() == "abyss" and r[1].isdigit()}):
        if not (answer := stop_abyss() or "stopped").startswith("stopped") and spare_refusing: keep |= abyss
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else: remaining = pids
    if spare_refusing:
        resumable = {p for e in _engine_records(listing, remaining, cmds) for p in e["pids"]} | {*_basalt_pids(listing)}
        keep |= {*remaining} - resumable  # the owner plays: end only what resume_llm_servers starts again
    for pid in (p for p in remaining if p not in keep): terminate_tree(pid, timeout=30)
    stopped = [p for p in pids if p not in keep]
    engines = _engine_records(listing, stopped, cmds)
    if engines:
        marker, now = basalt_resume_path(), time.time()
        old = read_json_or(marker) if not marker.is_symlink() else None
        merged = list(engines)
        if isinstance(old, dict) and type(old.get("stopped_at")) in (int, float) and now - 6 * 3600 <= old["stopped_at"] <= now + 5:
            have = {(e.get("id"), e.get("port")) for e in merged}
            for e in (old.get("engines") or ()):
                if isinstance(e, dict) and (e.get("id"), e.get("port")) not in have:
                    merged.append(e)
                    have.add((e.get("id"), e.get("port")))
        basalt = [p for p in _basalt_pids(listing) if p not in keep]
        write_json(marker, {"stopped_at": now, "pids": basalt or stopped, "engines": merged, "vram_before_mib": vram_0})
    return stopped
def _ram(field) -> int:
    if not (status := memory_status()): raise HostLockError("cannot read RAM: GlobalMemoryStatusEx failed")
    return getattr(status, field)
def free_ram_bytes() -> int: return _ram("q0")  # ullAvailPhys
def _vram_mib(field, index) -> int:
    if (dxgi := query_dxgi_vram_usage()) is not None: return dxgi[index] >> 20
    try: return max(int(l) for l in run_hidden(["nvidia-smi", "--query-gpu=memory." + field, "--format=csv,noheader,nounits"], timeout=30, check=True).stdout.split())
    except (OSError, subprocess.SubprocessError, ValueError) as exc: raise HostLockError(f"cannot read VRAM via DXGI or nvidia-smi: {exc}") from None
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
    if stopped or comfy:
        rec = (read_json_or(basalt_resume_path()) or {}) if stopped else {}
        v0 = rec.get("vram_before_mib") if isinstance(rec, dict) else None
        engs = [e.get("id") for e in (rec.get("engines") or ())] if isinstance(rec, dict) else []
        _record_handoff({
            "event": "YIELD_TO_GAME", "stopped_pids": stopped, "engines": engs, "vram_before_mib": v0,
            "vram_after_mib": vram, "reclaimed_vram_mib": (vram - v0) if isinstance(v0, int) else None,
            "free_ram_gb": round(ram / 1024 ** 3, 2), "comfy": comfy,
        })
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
    run.add_argument("--beside", action="store_true", help="after the wait run beside the other job, but never beside the game")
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
            return subprocess.run(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode  # at low priority the LOD tools starve it
        print(f"[hostlock] {exc}", file=sys.stderr)
        return 3
if __name__ == "__main__": raise SystemExit(_main(sys.argv[1:]))
