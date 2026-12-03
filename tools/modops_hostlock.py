"""Host lock: one heavy job at a time on this PC (suites, CI, go, game launches).

Lock file: %LOCALAPPDATA%\\Skyrim-ModOps\\host.lock (override: MODOPS_HOST_LOCK). Holders that
run as children of a lock holder inherit DBW_HOST_LOCK_TOKEN and do not take the lock again.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import csv
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from modops_shared import owner_record, owner_gone, terminate_tree

TOKEN_ENV = "DBW_HOST_LOCK_TOKEN"
LOCK_ENV = "MODOPS_HOST_LOCK"
LLM_NAMES = frozenset({"abyss", "llama-server", "delta-inference"})  # image stems, casefolded
RAM_MIN_BYTES = 64 * 1024 ** 3
VRAM_MIN_MIB = 24 * 1024
COMFY_BUSY_WAIT_S = 6 * 3600  # production job holds the GPU lease; force kill is not allowed
COMFY_BUSY_RETRY_S = 300
LLM_RECLAIM_WAIT_S = 30


class HostLockError(RuntimeError):
    """Lock busy past its timeout, or the game-launch headroom is not met."""


def lock_path() -> Path:
    override = os.environ.get(LOCK_ENV)
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Skyrim-ModOps" / "host.lock"


def _read_record(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # missing, or still being written: owner_gone(None) is False, so it is kept


def _try_create(path: Path, purpose: str, token: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump({**owner_record(), "purpose": purpose, "token": token}, handle)
    return True


@contextmanager
def held(purpose: str, timeout: float = 600, poll: float = 2.0):
    """Hold the host lock for the block; yields the token that children must inherit."""
    path = lock_path()
    inherited = os.environ.get(TOKEN_ENV)
    if inherited and (_read_record(path) or {}).get("token") == inherited:
        yield inherited  # a child of the holder: the lock is already ours
        return
    token = secrets.token_hex(16)
    deadline = time.monotonic() + timeout
    while not _try_create(path, purpose, token):
        record = _read_record(path)
        if owner_gone(record):
            # shortcut: stale clear is check-then-unlink, two clearers can race; upgrade to a
            # byte-range lock if two live holders ever both get in.
            path.unlink(missing_ok=True)
            continue
        if time.monotonic() >= deadline:
            raise HostLockError(f"host lock busy: held by {record} ; {purpose!r} refused")
        time.sleep(poll)
    try:
        yield token
    finally:
        if (_read_record(path) or {}).get("token") == token:
            path.unlink(missing_ok=True)


def llm_pids_from_tasklist(text: str) -> list[int]:
    """PIDs of running known local LLM servers from `tasklist /FO CSV /NH` output."""
    pids = []
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 2 and row[0].rsplit(".", 1)[0].casefold() in LLM_NAMES and row[1].isdigit():
            pids.append(int(row[1]))
    return pids


def _tasklist_csv() -> str:
    return subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
        timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def stop_llm_servers() -> list[int]:
    """Stop known local LLM servers. Called only while this process holds the lock."""
    listing = _tasklist_csv()
    pids = llm_pids_from_tasklist(listing)
    if any(len(row) >= 2 and row[0].rsplit(".", 1)[0].casefold() == "abyss" and row[1].isdigit()
           for row in csv.reader(io.StringIO(listing))):
        stop_abyss()
        remaining = llm_pids_from_tasklist(_tasklist_csv())
    else:
        remaining = pids
    for pid in remaining:
        terminate_tree(pid, timeout=30)
    return pids


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD),
                ("total_phys", ctypes.c_uint64), ("avail_phys", ctypes.c_uint64),
                ("total_page", ctypes.c_uint64), ("avail_page", ctypes.c_uint64),
                ("total_virtual", ctypes.c_uint64), ("avail_virtual", ctypes.c_uint64),
                ("avail_extended", ctypes.c_uint64)]


def free_ram_bytes() -> int:
    status = _MemoryStatus()
    status.length = ctypes.sizeof(_MemoryStatus)
    if not ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
        raise HostLockError("cannot read RAM: GlobalMemoryStatusEx failed")
    return status.avail_phys


def free_vram_mib() -> int:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=30, check=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return max(int(line) for line in out.split())
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise HostLockError(f"cannot read VRAM via nvidia-smi: {exc}") from None


def _stop_studio_service(service: str) -> str | None:
    """Stop a Studio GPU service when local-settings configures studio_root and studio_python;
    None when not configured. Same settings file as modops.read_local_settings (no import: avoids a cycle)."""
    path = Path(os.environ.get("MODOPS_LOCAL_SETTINGS") or Path(__file__).resolve().parents[1] / "config" / "local-settings.json")
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    root, python = (settings or {}).get("studio_root"), (settings or {}).get("studio_python")
    if not (isinstance(root, str) and root.strip() and isinstance(python, str) and python.strip()):
        return None
    try:
        rc = subprocess.run([python, "-X", "utf8", "-m", "studio.services", "stop", service], cwd=root,
                            capture_output=True, timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{service} stop failed: {exc}"
    return f"stopped {service}" if rc == 0 else f"{service} stop exit {rc}"


def stop_comfy() -> str | None:
    """Stop ComfyUI via the studio package when local-settings has studio_root and studio_python."""
    return _stop_studio_service("comfy")


def stop_abyss() -> str | None:
    """Stop Abyss/DeepSeek supervisor via the studio package when local-settings configures it."""
    return _stop_studio_service("abyss")


def guard_game_launch() -> None:
    """Before a Skyrim launch: stop local LLM servers, then refuse without RAM and VRAM headroom.
    Low VRAM also stops ComfyUI (when configured) and waits up to 30 s for it to be freed.
    The caller holds the host lock, so no job can be using those servers."""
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
            if not (comfy or "").startswith("comfy stop exit"):
                break
            print(f"[hostlock] ComfyUI busy (production); retry in {COMFY_BUSY_RETRY_S} s", flush=True)
            time.sleep(COMFY_BUSY_RETRY_S)
            comfy = stop_comfy()
        deadline = time.monotonic() + 30
        while comfy and not comfy.startswith("comfy stop exit") and vram < VRAM_MIN_MIB and time.monotonic() < deadline:
            time.sleep(2)
            vram = free_vram_mib()
    if ram < RAM_MIN_BYTES or vram < VRAM_MIN_MIB:
        raise HostLockError(
            f"game launch refused: free RAM {ram / 1024 ** 3:.1f} GB (need 64), "
            f"free VRAM {vram / 1024:.1f} GB (need 24); stopped LLM pids {stopped}"
            + (f"; {comfy}" if comfy else ""))


def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run a command while holding the host lock.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("purpose")
    run.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    command[0] = shutil.which(command[0]) or command[0]  # Windows CreateProcess ignores child PATH
    try:
        with held(args.purpose) as token:
            env = dict(os.environ, **{TOKEN_ENV: token})
            return subprocess.run(command, env=env,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except HostLockError as exc:
        print(f"[hostlock] {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
