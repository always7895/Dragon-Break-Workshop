"""Host lock: one heavy job at a time on this PC (suites, CI, go, game launches)."""
from __future__ import annotations
import argparse, ctypes, csv, io, json, os, secrets, shutil, subprocess, sys, tempfile, time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from modops_shared import owner_gone, owner_record, read_json_or, run_hidden, terminate_tree
TOKEN_ENV, LOCK_ENV = "DBW_HOST_LOCK_TOKEN", "MODOPS_HOST_LOCK"
LLM_NAMES = frozenset({"abyss", "llama-server", "delta-inference"})
RAM_MIN_BYTES, VRAM_MIN_MIB = 64 * 1024 ** 3, 24 * 1024
COMFY_BUSY_WAIT_S, COMFY_BUSY_RETRY_S, LLM_RECLAIM_WAIT_S = 6 * 3600, 300, 30
class HostLockError(RuntimeError): pass
def lock_path() -> Path:
    if (override := os.environ.get(LOCK_ENV)): return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Skyrim-ModOps" / "host.lock"
def _read_record(path: Path): return read_json_or(path)
def _try_create(path: Path, purpose: str, token: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try: fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError: return False
    with os.fdopen(fd, "w", encoding="utf-8") as h: json.dump({**owner_record(), "purpose": purpose, "token": token}, h)
    return True
@contextmanager
def held(purpose: str, timeout: float = 600, poll: float = 2.0):
    path, inherited = lock_path(), os.environ.get(TOKEN_ENV)
    if inherited and (_read_record(path) or {}).get("token") == inherited:
        yield inherited
        return
    token, deadline = secrets.token_hex(16), time.monotonic() + timeout
    while not _try_create(path, purpose, token):
        if owner_gone(record := _read_record(path)):
            path.unlink(missing_ok=True)
            continue
        if time.monotonic() >= deadline: raise HostLockError(f"host lock busy: held by {record} ; {purpose!r} refused")
        time.sleep(poll)
    try: yield token
    finally:
        if (_read_record(path) or {}).get("token") == token: path.unlink(missing_ok=True)
def llm_pids_from_tasklist(text: str) -> list[int]: return [int(r[1]) for r in csv.reader(io.StringIO(text)) if len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() in LLM_NAMES and r[1].isdigit()]
def _tasklist_csv() -> str: return run_hidden(["tasklist", "/FO", "CSV", "/NH"], timeout=30).stdout
def stop_llm_servers() -> list[int]:
    listing = _tasklist_csv()
    pids = llm_pids_from_tasklist(listing)
    if any(len(r) >= 2 and r[0].rsplit(".", 1)[0].casefold() == "abyss" and r[1].isdigit() for r in csv.reader(io.StringIO(listing))):
        stop_abyss()
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else: remaining = pids
    for pid in remaining: terminate_tree(pid, timeout=30)
    return pids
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
