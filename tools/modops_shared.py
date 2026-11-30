"""Shared stdlib-only file and process primitives for ModOps tools."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def inherited_temp_dir(parent, prefix):
    """Stage publishable folders with the parent's DACL, not tempfile's 0o700."""
    parent = Path(parent)
    if not isinstance(prefix, str) or not prefix or "/" in prefix or "\\" in prefix:
        raise ValueError("invalid inherited temporary directory prefix")
    for _ in range(32):
        stage = parent / (prefix + secrets.token_hex(10))
        try:
            os.mkdir(stage)  # No mode: Windows inherits the parent's security descriptor.
            break
        except FileExistsError:
            continue
    else:
        raise FileExistsError("could not allocate inherited temporary directory")

    def unlock(func, path, _exc):
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
        func(path)

    try:
        yield stage
    finally:
        original = sys.exc_info()[1]
        try:
            shutil.rmtree(stage, onerror=unlock)
        except Exception as exc:
            message = f"could not clean inherited staging directory {stage}: {exc}"
            if original is not None and hasattr(original, "add_note"):
                original.add_note(message)
            print(f"[temp] warning: {message}", file=sys.stderr)


def hash_file(path: Path, algorithm: str = "sha256") -> str:
    """Hash file contents in bounded chunks, without reading the entire file."""
    h = hashlib.new(algorithm)
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def folder_digest(folder: Path, hash_suffixes=None) -> str:
    """SHA-256 over the sorted (relative path, content hash or size) rows of a generator output.

    Files named meta.ini or .modops-* (MO2 and receipt bookkeeping) are not output. A file whose
    suffix is not in hash_suffixes is identified by size only (None hashes every file).
    shortcut: size-only rows miss an in-place edit that keeps the byte count, fine for bulk
    textures and meshes; list the suffixes whose content matters.
    """
    base, rows = Path(folder), []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.name == "meta.ini" or path.name.startswith(".modops-"):
            continue
        by_content = hash_suffixes is None or path.suffix.casefold() in hash_suffixes
        rows.append([path.relative_to(base).as_posix(),
                     hash_file(path) if by_content else path.stat().st_size])
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()


def generator_modlist_sha256(path: Path, output_mod: str):
    """Hash every MO2 modlist row except the generator's own publication row.

    A first successful publish normally inserts +Output into modlist.txt; that
    self-insertion must not make its own receipt stale on the next check.
    Every OTHER +/-, order or owner comment is still fingerprinted.
    """
    path = Path(path)
    if not path.is_file():
        return None
    if not isinstance(output_mod, str) or not output_mod:
        raise ValueError("generator output mod must be named")
    wanted = output_mod.casefold()
    source = path.read_text(encoding="utf-8-sig")
    stable = "".join(
        line for line in source.splitlines(keepends=True)
        if not (line[:1] in ("+", "-") and line[1:].strip().casefold() == wanted)
    )
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def read_json(path: Path, *, encoding="utf-8-sig"):
    """Read a UTF-8 JSON file; callers retain their own validation/fallbacks."""
    with Path(path).open(encoding=encoding) as handle:
        return json.load(handle)


def atomic_replace_bytes(path: Path, data: bytes, *, make_parents=False,
                         durable=False, suffix=".modops-tmp") -> None:
    """Replace a file from its adjacent temporary file.

    Durable mode uses a unique temp plus flush/fsync for MCM receipts.
    Other call sites retain their original fixed temporary name and cleanup.
    """
    path = Path(path)
    if make_parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    if durable:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
        temp = Path(name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return
    temp = path.with_name(path.name + suffix)
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def terminate_tree(pid: int, *, runner=None, text=False, timeout=None):
    """Stop only a caller-owned Windows process tree via taskkill."""
    options = {"capture_output": True, "check": False,
               "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    if text:
        options["text"] = True
    if timeout is not None:
        options["timeout"] = timeout
    return (runner or subprocess.run)(
        ["taskkill", "/PID", str(pid), "/T", "/F"], **options)


def game_launch_env(base_env=None):
    """Return a child environment with per-process HighDpiAware (no registry edits)."""
    env = dict(os.environ if base_env is None else base_env)
    tokens = env.get("__COMPAT_LAYER", "").split()
    if not any(token.casefold() == "highdpiaware" for token in tokens):
        tokens.append("HighDpiAware")
    env["__COMPAT_LAYER"] = " ".join(tokens)
    return env


class DesktopLeaseError(RuntimeError):
    """Raised when an active DBW desktop lease is incomplete, expired, or revoked."""


_LEASE_ENV_KEYS = (
    "DBW_LEASE_STATE_PATH",
    "DBW_LEASE_RUN_ID",
    "DBW_LEASE_ATTEMPT_ID",
    "DBW_LEASE_SESSION_ID",
    "DBW_LEASE_FENCE_PATH",
    "DBW_LEASE_HOLDER_PID",
    "DBW_LEASE_START_FILETIME",
)
_LEASE_FIELDS = frozenset((
    "run_id", "attempt_id", "user", "session_id", "pid",
    "start_filetime", "issued_at", "expires_at", "ttl_seconds",
    "port", "key",
))
_HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")
_PRIVATE_DESKTOP_RE = re.compile(r"DBWPrivate-[0-9a-f]{32}\Z")
_LEASE_MAX_TTL = 86400
_LEASE_IO_TIMEOUT = 0.75


def _checked_win32(value):
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())
    return value


def _lease_process_info(pid: int) -> tuple[int, int, str, bool]:
    """Return (session_id, start_filetime, DOMAIN\\User, alive) for a Windows PID."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    open_proc = k.OpenProcess
    open_proc.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    open_proc.restype = wintypes.HANDLE
    close_handle = k.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL
    wait_single = k.WaitForSingleObject
    wait_single.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait_single.restype = wintypes.DWORD
    get_times = k.GetProcessTimes
    get_times.argtypes = (wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4))
    get_times.restype = wintypes.BOOL
    pid_to_sid = k.ProcessIdToSessionId
    pid_to_sid.argtypes = (wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    pid_to_sid.restype = wintypes.BOOL
    open_token = a.OpenProcessToken
    open_token.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    open_token.restype = wintypes.BOOL
    get_token_info = a.GetTokenInformation
    get_token_info.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    get_token_info.restype = wintypes.BOOL
    lookup_sid = a.LookupAccountSidW
    lookup_sid.argtypes = (wintypes.LPCWSTR, ctypes.c_void_p, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
                           wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD))
    lookup_sid.restype = wintypes.BOOL

    handle = _checked_win32(open_proc(0x101000, False, pid))
    try:
        sid = wintypes.DWORD()
        _checked_win32(pid_to_sid(pid, ctypes.byref(sid)))
        times = [wintypes.FILETIME() for _ in range(4)]
        _checked_win32(get_times(handle, *(ctypes.byref(t) for t in times)))
        start_ft = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        state = wait_single(handle, 0)
        if state not in (0, 0x102):
            raise ctypes.WinError(ctypes.get_last_error())
        alive = state == 0x102
        token = wintypes.HANDLE()
        _checked_win32(open_token(handle, 8, ctypes.byref(token)))
        try:
            n = wintypes.DWORD()
            if get_token_info(token, 1, None, 0, ctypes.byref(n)) or ctypes.get_last_error() != 122 or not n.value:
                raise DesktopLeaseError("Cannot size holder TokenUser")
            raw = ctypes.create_string_buffer(n.value)
            _checked_win32(get_token_info(token, 1, raw, n, ctypes.byref(n)))
            user_sid = ctypes.cast(raw, ctypes.POINTER(ctypes.c_void_p))[0]
            nn, dn, use = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            if (lookup_sid(None, user_sid, None, ctypes.byref(nn), None, ctypes.byref(dn), ctypes.byref(use))
                    or ctypes.get_last_error() != 122 or not nn.value or not dn.value):
                raise DesktopLeaseError("Cannot size holder account")
            name = ctypes.create_unicode_buffer(nn.value)
            domain = ctypes.create_unicode_buffer(dn.value)
            _checked_win32(lookup_sid(None, user_sid, name, ctypes.byref(nn), domain, ctypes.byref(dn), ctypes.byref(use)))
            return sid.value, start_ft, domain.value + "\\" + name.value, alive
        finally:
            close_handle(token)
    finally:
        close_handle(handle)


def _lease_listener_pid(port: int) -> int:
    """Return the unique loopback TCP listener PID bound to port."""
    table = ctypes.WinDLL("iphlpapi", use_last_error=True).GetExtendedTcpTable
    table.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                      wintypes.ULONG, wintypes.DWORD, wintypes.ULONG)
    table.restype = wintypes.DWORD
    n = wintypes.DWORD()
    if table(None, ctypes.byref(n), False, socket.AF_INET, 3, 0) != 122:
        raise DesktopLeaseError("Cannot size TCP listener table")
    for _ in range(3):
        raw = ctypes.create_string_buffer(n.value)
        status = table(raw, ctypes.byref(n), False, socket.AF_INET, 3, 0)
        if status == 122:
            continue
        if status:
            raise DesktopLeaseError(f"Cannot read TCP listener table: {status}")
        count, = struct.unpack_from("<I", raw)
        matches = []
        for i in range(count):
            _, addr, local_port, _, _, pid = struct.unpack_from("<6I", raw, 4 + 24 * i)
            if (socket.ntohs(local_port & 0xffff) == port
                    and ipaddress.IPv4Address(addr.to_bytes(4, "little")).is_loopback):
                matches.append(pid)
        if len(matches) != 1:
            raise DesktopLeaseError("Lease endpoint does not have a unique loopback listener")
        return matches[0]
    raise DesktopLeaseError("TCP listener table did not stabilize")


def _lease_challenge(state: dict) -> None:
    """Authenticate a live holder over loopback HMAC-SHA256 challenge-response."""
    nonce = secrets.token_hex(32)
    value = {k: v for k, v in state.items() if k != "key"}
    encoded = json.dumps([nonce, value], sort_keys=True, separators=(",", ":")).encode("ascii")
    expected = hmac.new(bytes.fromhex(state["key"]), encoded, hashlib.sha256).hexdigest().encode("ascii")
    deadline = time.monotonic() + _LEASE_IO_TIMEOUT
    with socket.create_connection(("127.0.0.1", state["port"]), timeout=_LEASE_IO_TIMEOUT) as sock:
        sock.sendall(nonce.encode("ascii"))
        reply = bytearray()
        while len(reply) < 64:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DesktopLeaseError("Lease handshake timed out")
            sock.settimeout(remaining)
            part = sock.recv(64 - len(reply))
            if not part:
                raise DesktopLeaseError("Lease socket disconnected")
            reply.extend(part)
    if not hmac.compare_digest(bytes(reply), expected):
        raise DesktopLeaseError("Invalid live lease challenge response")


def _no_reparse_file(path: Path) -> Path:
    abs_path = Path(os.path.abspath(path))
    for node in (abs_path, *abs_path.parents):
        info = node.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise DesktopLeaseError(f"Reparse path rejected: {node}")
    info = abs_path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise DesktopLeaseError(f"Expected regular file: {abs_path}")
    return abs_path


def _validate_lease_state(state: object, now: float) -> dict:
    if type(state) is not dict or state.keys() not in (_LEASE_FIELDS, _LEASE_FIELDS | {"input_desktop"}):
        raise DesktopLeaseError("Malformed lease state")
    if "input_desktop" in state and (type(state["input_desktop"]) is not str
            or not _PRIVATE_DESKTOP_RE.fullmatch(state["input_desktop"])):
        raise DesktopLeaseError("Invalid isolated desktop name")
    if (any(type(state[k]) is not str or not state[k].strip() or len(state[k]) > 256
            for k in ("run_id", "attempt_id", "user"))
            or state["user"].count("\\") != 1):
        raise DesktopLeaseError("Malformed lease identity")
    for field, maximum in (("pid", 0xffffffff), ("session_id", 0xffffffff),
                           ("start_filetime", 0xffffffffffffffff), ("port", 65535)):
        if type(state[field]) is not int or not 0 < state[field] <= maximum:
            raise DesktopLeaseError(f"Invalid lease {field}")
    if type(state["key"]) is not str or not _HEX64_RE.fullmatch(state["key"]):
        raise DesktopLeaseError("Malformed lease key")
    issued, expires, ttl = (state[k] for k in ("issued_at", "expires_at", "ttl_seconds"))
    if (any(type(n) not in (int, float) or not math.isfinite(n) for n in (issued, expires, ttl))
            or not 0 < ttl <= _LEASE_MAX_TTL or expires != issued + ttl
            or not issued <= now < expires):
        raise DesktopLeaseError("Lease is stale, future-dated or expired")
    return state


def _desktop_fence_path(session_id: int) -> Path:
    # The rehearsal redirects its process profile. Use the actual account token
    # so the Windows known folder still matches the desktop lease holder.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    get_process = kernel.GetCurrentProcess
    get_process.argtypes = ()
    get_process.restype = wintypes.HANDLE
    close_handle = kernel.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL
    open_token = advapi.OpenProcessToken
    open_token.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    open_token.restype = wintypes.BOOL
    known_folder = shell.SHGetFolderPathW
    known_folder.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR)
    known_folder.restype = wintypes.LONG

    folder = ctypes.create_unicode_buffer(260)
    token = wintypes.HANDLE()
    _checked_win32(open_token(get_process(), 0x000C, ctypes.byref(token)))  # TOKEN_QUERY | TOKEN_IMPERSONATE
    try:
        if known_folder(None, 0x001C, token, 0, folder) != 0:
            raise DesktopLeaseError("Cannot resolve Windows Local AppData")
    finally:
        _checked_win32(close_handle(token))
    return (Path(folder.value) / "DragonBreak" / "desktop-leases" /
            f".desktop-lease-session-{session_id}.json")


def _lease_desktop_names() -> tuple[str, str, str]:
    """Read the process window station, thread desktop and active input desktop."""
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    thread_id = kernel.GetCurrentThreadId
    thread_id.argtypes = ()
    thread_id.restype = wintypes.DWORD
    station = user.GetProcessWindowStation
    station.argtypes = ()
    station.restype = wintypes.HANDLE
    thread_desktop = user.GetThreadDesktop
    thread_desktop.argtypes = (wintypes.DWORD,)
    thread_desktop.restype = wintypes.HANDLE
    open_input = user.OpenInputDesktop
    open_input.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    open_input.restype = wintypes.HANDLE
    close_desktop = user.CloseDesktop
    close_desktop.argtypes = (wintypes.HANDLE,)
    close_desktop.restype = wintypes.BOOL
    query = user.GetUserObjectInformationW
    query.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                      ctypes.POINTER(wintypes.DWORD))
    query.restype = wintypes.BOOL

    def name(handle):
        buffer = ctypes.create_unicode_buffer(128)
        needed = wintypes.DWORD()
        _checked_win32(query(_checked_win32(handle), 2, buffer, ctypes.sizeof(buffer), ctypes.byref(needed)))
        return buffer.value

    active = _checked_win32(open_input(0, False, 0x0001))  # DESKTOP_READOBJECTS
    try:
        return name(station()), name(thread_desktop(thread_id())), name(active)
    finally:
        _checked_win32(close_desktop(active))


def _lease_session_active(session_id: int) -> bool:
    """An input desktop can have a name even when its Windows session is disconnected."""
    wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
    query = wts.WTSQuerySessionInformationW
    query.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                      ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD))
    query.restype = wintypes.BOOL
    free = wts.WTSFreeMemory
    free.argtypes = (ctypes.c_void_p,)
    free.restype = None
    data, count = ctypes.c_void_p(), wintypes.DWORD()
    _checked_win32(query(None, session_id, 8, ctypes.byref(data), ctypes.byref(count)))  # WTSConnectState
    try:
        if not data.value or count.value != ctypes.sizeof(ctypes.c_int):
            raise DesktopLeaseError("Invalid Windows session state")
        return ctypes.cast(data, ctypes.POINTER(ctypes.c_int)).contents.value == 0  # WTSActive
    finally:
        free(data)


def require_desktop_lease(context: str = "") -> dict | None:
    """Verify active DBW_LEASE_* env vars if present; inert no-op when all are unset."""
    env = {key: os.environ.get(key, "").strip() for key in _LEASE_ENV_KEYS}
    if not any(key in os.environ for key in _LEASE_ENV_KEYS):
        return None
    if not all(env.values()):
        raise DesktopLeaseError(f"DESKTOP_LEASE_LOST:{context}: incomplete DBW_LEASE_* environment")
    try:
        sid_raw = env["DBW_LEASE_SESSION_ID"]
        if not sid_raw.isdigit():
            raise DesktopLeaseError("Invalid DBW_LEASE_SESSION_ID")
        sid = int(sid_raw)
        if sid <= 0 or str(sid) != sid_raw:
            raise DesktopLeaseError("Invalid DBW_LEASE_SESSION_ID")
        state_path = _no_reparse_file(Path(env["DBW_LEASE_STATE_PATH"]))
        state = json.loads(state_path.read_text(encoding="utf-8"))
        _validate_lease_state(state, time.time())
        if (state["run_id"] != env["DBW_LEASE_RUN_ID"]
                or state["attempt_id"] != env["DBW_LEASE_ATTEMPT_ID"]
                or state["session_id"] != sid
                or str(state["pid"]) != env["DBW_LEASE_HOLDER_PID"]
                or str(state["start_filetime"]) != env["DBW_LEASE_START_FILETIME"]):
            raise DesktopLeaseError("Lease env identity mismatch")
        recv_sid, _, recv_user, recv_alive = _lease_process_info(os.getpid())
        hold_sid, hold_ft, hold_user, hold_alive = _lease_process_info(state["pid"])
        if (not recv_alive or not hold_alive
                or recv_sid != sid or hold_sid != sid
                or recv_user.casefold() != state["user"].casefold()
                or hold_user.casefold() != state["user"].casefold()
                or hold_ft != state["start_filetime"]):
            raise DesktopLeaseError("Live receiver/holder process identity mismatch")
        fence_path = _no_reparse_file(_desktop_fence_path(recv_sid))
        supplied_fence = Path(os.path.abspath(env["DBW_LEASE_FENCE_PATH"]))
        if supplied_fence != fence_path or state_path.samefile(fence_path):
            raise DesktopLeaseError("Lease does not use the authoritative session fence")
        if read_json(fence_path, encoding="utf-8") != state:
            raise DesktopLeaseError("Session fence does not match lease state")
        if _lease_listener_pid(state["port"]) != state["pid"]:
            raise DesktopLeaseError("Lease listener PID mismatch")
        _lease_challenge(state)
        _validate_lease_state(state, time.time())
        _, hold_ft2, _, hold_alive2 = _lease_process_info(state["pid"])
        if (not hold_alive2 or hold_ft2 != state["start_filetime"]
                or _lease_listener_pid(state["port"]) != state["pid"]):
            raise DesktopLeaseError("Lease holder exited or disconnected during handshake")
        if read_json(fence_path, encoding="utf-8") != state:
            raise DesktopLeaseError("Session fence changed during handshake")
        expected_desktop = state.get("input_desktop")
        if expected_desktop is not None:
            station, own, active = _lease_desktop_names()
            if (station.casefold() != "winsta0" or own.casefold() != expected_desktop.casefold()
                    or active.casefold() != expected_desktop.casefold()):
                raise DesktopLeaseError("Isolated input desktop is no longer active")
            if not _lease_session_active(recv_sid):
                raise DesktopLeaseError("Isolated Windows session is disconnected")
        return dict(state)
    except DesktopLeaseError as exc:
        raise DesktopLeaseError(f"DESKTOP_LEASE_LOST:{context}: {exc}") from exc
    except Exception as exc:
        raise DesktopLeaseError(f"DESKTOP_LEASE_LOST:{context}: {exc}") from exc


def direct_backup_manifests(backup_dir: Path) -> dict[str, str]:
    """Return sorted {name: manifest_sha256_or_empty} for direct snapshot-/saves- dirs."""
    if not backup_dir.is_dir():
        return {}
    result: dict[str, str] = {}
    for entry in sorted(backup_dir.iterdir(), key=lambda p: p.name):
        if entry.is_dir() and entry.name.startswith(("snapshot-", "saves-")):
            manifest = entry / "manifest.json"
            result[entry.name] = hash_file(manifest) if manifest.is_file() else ""
    return result


def backup_directory_identity(backup: Path) -> dict:
    info = backup.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_ino <= 0
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise RuntimeError(f"Backup does not have a stable directory identity: {backup}")
    return {"device": info.st_dev, "file_id": info.st_ino,
            "birth_ns": getattr(info, "st_birthtime_ns", None)}


def backup_completion_identity(backup: Path) -> dict:
    """Bind a completed direct backup to its directory and manifest bytes."""
    before = backup_directory_identity(backup)
    manifest = _no_reparse_file(backup / "manifest.json")
    digest = hash_file(manifest)
    if before != backup_directory_identity(backup):
        raise RuntimeError(f"Backup changed while recording completion: {backup}")
    return {**before, "manifest_sha256": digest}


_PRUNE_BARRIER_KEYS = (
    "DBW_PRUNE_BARRIER_REQUIRED", "DBW_PRUNE_BARRIER_SCRIPT", "DBW_PRUNE_BARRIER_SHA256",
)


def pre_prune_barrier_script() -> bytes | None:
    if not any(key in os.environ for key in _PRUNE_BARRIER_KEYS):
        return None
    required, path, digest = (os.environ.get(key, "").strip() for key in _PRUNE_BARRIER_KEYS)
    if required != "1" or not path or not _HEX64_RE.fullmatch(digest.lower()):
        raise RuntimeError("Incomplete or invalid DBW_PRUNE_BARRIER_* environment")
    script = _no_reparse_file(Path(path)).read_bytes()
    if hashlib.sha256(script).hexdigest() != digest.lower():
        raise RuntimeError("Pre-prune barrier script SHA-256 mismatch")
    return script


def run_pre_prune_barrier(
    ctx,
    *,
    script_bytes: bytes,
    keep_mod_names,
    keep_archive_names,
    archives: bool,
    direct_backups: dict[str, str],
    victims: dict[str, list[str]],
) -> dict:
    """Run the pinned preservation script before any deletion."""
    require_desktop_lease("prune_pre_barrier")
    with tempfile.TemporaryDirectory(prefix="dbw-prune-barrier-") as tmp:
        tmp_dir = Path(tmp)
        staged_script = tmp_dir / "barrier.py"
        with staged_script.open("xb") as out:
            out.write(script_bytes)
            out.flush()
            os.fsync(out.fileno())
        request_path = tmp_dir / "request.json"
        receipt_path = tmp_dir / "receipt.json"
        payload = {
            "schema": "modops.pre-prune-barrier-request.v1",
            "backup_root": str(ctx.backup),
            "profile_dir": str(ctx.profile_dir),
            "prune_context": {
                "mods_dir": str(ctx.mo2 / "mods"),
                "states_dir": str(ctx.mo2 / "modops" / "states"),
                "downloads_dir": str(ctx.downloads),
                "keep_mod_names": list(keep_mod_names),
                "keep_archive_names": list(keep_archive_names),
                "archives": bool(archives),
                "inputs_verified": True,
            },
            "direct_backups": dict(direct_backups),
            "completed_backups": dict(getattr(ctx, "_backup_completions", {})),
            "victims": dict(victims),
        }
        with request_path.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(payload, out, ensure_ascii=False, indent=2, sort_keys=True)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        req_sha = hash_file(request_path)
        proc = subprocess.run(
            [sys.executable, "-B", str(staged_script), str(request_path), str(receipt_path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Pre-prune barrier refused (exit {proc.returncode}): {proc.stderr[-500:]}")
        if not receipt_path.is_file():
            raise RuntimeError("Pre-prune barrier did not write receipt.json")
        receipt = read_json(receipt_path, encoding="utf-8")
        if (not isinstance(receipt, dict)
                or receipt.get("status") != "PRESERVED_AND_VERIFIED"
                or receipt.get("request_sha256") != req_sha):
            raise RuntimeError("Invalid pre-prune barrier receipt")

    require_desktop_lease("prune_post_barrier")
    if direct_backup_manifests(ctx.backup) != direct_backups:
        raise RuntimeError("Backup roots changed during pre-prune preservation")
    return receipt


def process_start(pid):
    """Return Windows process creation FILETIME, None when gone, or unknown.

    Never call os.kill(pid, 0) on Windows: the OS signal backend may terminate
    the target instead of merely probing its existence.
    """
    if type(pid) is not int or pid < 1:
        return "unknown"
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None if ctypes.get_last_error() in (87, 1168) else "unknown"
        try:
            created, exited, kernel_time, user_time = (wintypes.FILETIME(),
                wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME())
            kernel.GetProcessTimes.argtypes = [wintypes.HANDLE,
                ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME),
                ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME)]
            kernel.GetProcessTimes.restype = wintypes.BOOL
            kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE,
                                                  ctypes.POINTER(wintypes.DWORD)]
            kernel.GetExitCodeProcess.restype = wintypes.BOOL
            status = wintypes.DWORD()
            if (not kernel.GetExitCodeProcess(handle, ctypes.byref(status)) or
                    not kernel.GetProcessTimes(handle, ctypes.byref(created),
                        ctypes.byref(exited), ctypes.byref(kernel_time),
                        ctypes.byref(user_time))):
                return "unknown"
            if status.value != 259:  # STILL_ACTIVE
                return None
            return (created.dwHighDateTime << 32) | created.dwLowDateTime
        finally:
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel.CloseHandle(handle)
    # POSIX test/runtime fallback: /proc stat field 22 is process start time.
    try:
        raw = (Path("/proc") / str(pid) / "stat").read_text(encoding="ascii")
        return int(raw.rsplit(")", 1)[1].split()[19])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, IndexError):
        return "unknown"


OWNER_SUFFIX = ".modops-owner.json"


def owner_record():
    """Owner record of this process for a folder a later run must not touch while it lives."""
    return {"pid": os.getpid(), "start": process_start(os.getpid())}


def owner_gone(record):
    """True when the process of an owner record is gone or its pid now names another process.
    An unreadable or unknown record counts as live: the folder is left alone."""
    if not isinstance(record, dict):
        return False
    current = process_start(record.get("pid"))
    if current is None:
        return True
    if current == "unknown" or record.get("start") in (None, "unknown"):
        return False
    return current != record.get("start")


@contextmanager
def aside_owner(target):
    """Mark the aside folders of target (<name>.modops-new/-old/-prev) as this process's while
    it replaces target, so a recovery run by another process leaves them alone. A kill leaves
    the marker behind; its owner is then gone and the asides are recovered."""
    target = Path(target)
    marker = target.with_name(target.name + OWNER_SUFFIX)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(owner_record()), encoding="utf-8")
    try:
        yield marker
    finally:
        marker.unlink(missing_ok=True)


def xedit_skip_developer_message(settings=None, today=None):
    """Mark xEdit's "A message from the developer" box as shown today, so a headless xEdit run does
    not wait on it (L1 run 25: QuickAutoClean timed out on it). Same effect as clicking Close."""
    import datetime
    local = os.environ.get("LOCALAPPDATA", "")
    if not (settings or local):
        return
    path = Path(settings or Path(local) / "Skyrim Special Edition" / "Plugins.sseviewsettings")
    serial = ((today or datetime.date.today()) - datetime.date(1899, 12, 30)).days  # Delphi TDate
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        text = ""
    except OSError:
        return
    section = re.search(r"(?ms)^\[DeveloperMessage\][^\[]*", text)
    if section is None:
        text = (text.rstrip("\n") + "\n\n" if text.strip() else "") + f"[DeveloperMessage]\nLastShownOn={serial}\n"
    else:
        body = section.group()
        new = (re.sub(r"(?m)^LastShownOn=.*$", f"LastShownOn={serial}", body) if "LastShownOn=" in body
               else body.replace("[DeveloperMessage]", f"[DeveloperMessage]\nLastShownOn={serial}", 1))
        text = text[:section.start()] + new + text[section.end():]
    try:
        atomic_replace_bytes(path, text.encode("utf-8"), make_parents=True)
    except OSError:
        pass  # best effort: the run then waits on the box and times out as before
