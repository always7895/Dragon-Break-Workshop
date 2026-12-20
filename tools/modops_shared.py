"""Shared stdlib-only file, process, lease, and MO2 helpers for ModOps tools."""
from __future__ import annotations
import ctypes, datetime, hashlib, hmac, ipaddress, json, math, os, re, secrets, shutil, socket, stat, struct, subprocess, sys, tempfile, time
from ctypes import wintypes
from contextlib import contextmanager
from pathlib import Path
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LEASE_ENV_KEYS = ("DBW_LEASE_STATE_PATH", "DBW_LEASE_RUN_ID", "DBW_LEASE_ATTEMPT_ID", "DBW_LEASE_SESSION_ID", "DBW_LEASE_FENCE_PATH", "DBW_LEASE_HOLDER_PID", "DBW_LEASE_START_FILETIME")
_LEASE_FIELDS = frozenset(("run_id", "attempt_id", "user", "session_id", "pid", "start_filetime", "issued_at", "expires_at", "ttl_seconds", "port", "key"))
_HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")
_PRIVATE_DESKTOP_RE = re.compile(r"DBWPrivate-[0-9a-f]{32}\Z")
_LEASE_MAX_TTL = 86400
_LEASE_IO_TIMEOUT = 0.75
_PRUNE_BARRIER_KEYS = ("DBW_PRUNE_BARRIER_REQUIRED", "DBW_PRUNE_BARRIER_SCRIPT", "DBW_PRUNE_BARRIER_SHA256")
OWNER_SUFFIX = ".modops-owner.json"
class DesktopLeaseError(RuntimeError): """Raised when an active DBW desktop lease is incomplete, expired, or revoked."""
@contextmanager
def inherited_temp_dir(parent, prefix):
    """Stage publishable folders with the parent's DACL, not tempfile's 0o700."""
    parent = Path(parent)
    if not isinstance(prefix, str) or not prefix or "/" in prefix or "\\" in prefix: raise ValueError("invalid inherited temporary directory prefix")
    for _ in range(32):
        stage = parent / (prefix + secrets.token_hex(10))
        try:
            os.mkdir(stage)
            break
        except FileExistsError: continue
    else: raise FileExistsError("could not allocate inherited temporary directory")
    def unlock(func, path, _exc):
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
        func(path)
    try: yield stage
    finally:
        original = sys.exc_info()[1]
        try: shutil.rmtree(stage, onerror=unlock)
        except Exception as exc:
            message = f"could not clean inherited staging directory {stage}: {exc}"
            if original is not None and hasattr(original, "add_note"): original.add_note(message)
            print(f"[temp] warning: {message}", file=sys.stderr)
def sha256_bytes(data: bytes) -> str:
    """Return lowercase hex SHA-256 of bytes."""
    return hashlib.sha256(data).hexdigest()
def sha256_json(obj) -> str:
    """Return deterministic SHA-256 hex digest of a JSON-serializable value."""
    return sha256_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8"))
_HASH_MEMO: dict = {}
def hash_file(path: Path, algorithm: str = "sha256") -> str:
    """Hash file contents in bounded 1 MiB chunks; memoised in-process by (path, size, mtime_ns, inode)."""
    try: key = (os.path.abspath(path), (st := os.stat(path)).st_size, st.st_mtime_ns, st.st_ino, algorithm)
    except OSError: key = None
    if key is not None and (hit := _HASH_MEMO.get(key)): return hit
    h = hashlib.new(algorithm)
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""): h.update(chunk)
    # racy-mtime guard: a same-size rewrite within the filesystem or subprocess settling window keeps its mtime, so only memo settled files
    if key is not None and time.time_ns() - key[2] > 60_000_000_000:
        if len(_HASH_MEMO) >= 65536: _HASH_MEMO.clear()
        _HASH_MEMO[key] = h.hexdigest()
    return h.hexdigest()
def folder_digest(folder: Path, hash_suffixes=None) -> str:
    """SHA-256 over sorted (relative posix path, content hash or size) rows in folder."""
    base, rows = Path(folder), []
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.name != "meta.ini" and not path.name.startswith(".modops-"):
            by_content = hash_suffixes is None or path.suffix.casefold() in hash_suffixes
            rows.append([path.relative_to(base).as_posix(), hash_file(path) if by_content else path.stat().st_size])
    return sha256_bytes(json.dumps(rows, ensure_ascii=False).encode("utf-8"))
def generator_modlist_sha256(path: Path, output_mod: str):
    """Hash every MO2 modlist row except the generator's own output mod row."""
    path = Path(path)
    if not path.is_file(): return None
    if not isinstance(output_mod, str) or not output_mod: raise ValueError("generator output mod must be named")
    wanted = output_mod.casefold()
    stable = "".join(line for line in path.read_text(encoding="utf-8-sig").splitlines(keepends=True) if not (line[:1] in ("+", "-") and line[1:].strip().casefold() == wanted))
    return sha256_bytes(stable.encode("utf-8"))
def read_json(path: Path, *, encoding="utf-8-sig"):
    """Read a UTF-8 JSON file; callers retain their own validation/fallbacks."""
    with Path(path).open(encoding=encoding) as handle: return json.load(handle)
def read_json_or(path: Path, default=None, *, encoding="utf-8-sig"):
    """Read JSON from path, returning default on missing/unreadable/invalid JSON."""
    try: return read_json(path, encoding=encoding)
    except (OSError, ValueError): return default
def atomic_replace_bytes(path: Path, data: bytes, *, make_parents=False, durable=False, suffix=".modops-tmp", replace=None) -> None:
    """Atomically replace path via an adjacent temp file; durable mode fsyncs and calls replace (default os.replace)."""
    path = Path(path)
    if make_parents: path.parent.mkdir(parents=True, exist_ok=True)
    if durable:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
        temp = Path(name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            (replace or os.replace)(temp, path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return
    temp = path.with_name(path.name + suffix)
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally: temp.unlink(missing_ok=True)
def write_json(path: Path, obj, *, indent=2, sort_keys=True) -> None:
    """Atomically write obj as UTF-8 JSON with trailing LF."""
    text = json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=sort_keys) + "\n"
    atomic_replace_bytes(path, text.encode("utf-8"), make_parents=True)
def run_hidden(argv, *, cwd=None, env=None, timeout=None, check=False, text=True, input=None, capture_output=True, stdin=None):
    """Run a child process with CREATE_NO_WINDOW on Windows."""
    return subprocess.run(argv, cwd=cwd, env=env, timeout=timeout, check=check, text=text, input=input, capture_output=capture_output, stdin=stdin, creationflags=_NO_WINDOW)
def terminate_tree(pid: int, *, runner=None, text=False, timeout=None):
    """Stop only a caller-owned Windows process tree via taskkill."""
    opts = {"capture_output": True, "check": False, "creationflags": _NO_WINDOW}
    if text: opts["text"] = True
    if timeout is not None: opts["timeout"] = timeout
    return (runner or subprocess.run)(["taskkill", "/PID", str(pid), "/T", "/F"], **opts)
def game_launch_env(base_env=None):
    """Return a child environment with per-process HighDpiAware."""
    env = dict(os.environ if base_env is None else base_env)
    tokens = env.get("__COMPAT_LAYER", "").split()
    if not any(token.casefold() == "highdpiaware" for token in tokens): tokens.append("HighDpiAware")
    env["__COMPAT_LAYER"] = " ".join(tokens)
    return env
def _profile_lines(profile_dir, filename: str, prefixes: tuple[str, ...]) -> list[str]:
    path = Path(profile_dir) / filename
    return [line for line in path.read_text(encoding="utf-8-sig").splitlines() if line.startswith(prefixes)] if path.is_file() else []
def read_modlist_lines(profile_dir) -> list[str]:
    """Return active/inactive (+/-) mod lines from MO2 modlist.txt."""
    return _profile_lines(profile_dir, "modlist.txt", ("+", "-"))
def enabled_mods(profile_dir) -> list[str]:
    """Return enabled mod names (without leading '+') from MO2 modlist.txt."""
    return [line[1:] for line in read_modlist_lines(profile_dir) if line.startswith("+")]
def active_plugins_list(profile_dir) -> list[str]:
    """Return enabled plugin names from MO2 plugins.txt."""
    return [line[1:].strip() for line in _profile_lines(profile_dir, "plugins.txt", ("*",))]
def enable_plugin_lines(profile_dir, names, drop=()) -> list[str]:
    """Drop `drop` rows, then activate `names` in plugins.txt (a bare row turns *) and loadorder.txt; return names newly active."""
    key, gone, fresh = lambda ln: ln.lstrip("*").strip().casefold(), {d.casefold() for d in drop}, []
    for fn, pfx in (("plugins.txt", "*"), ("loadorder.txt", "")):
        path = Path(profile_dir) / fn
        rows = [ln for ln in (path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []) if key(ln) not in gone]
        on, have = {key(ln) for ln in rows if ln.startswith(pfx) and ln.strip()}, {key(ln) for ln in rows}
        new = [n for n in names if n.casefold() not in on]
        rows = [pfx + ln.lstrip("*") if key(ln) in {n.casefold() for n in new} else ln for ln in rows] + [pfx + n for n in new if n.casefold() not in have]
        atomic_replace_bytes(path, ("\n".join(rows) + "\n").encode("utf-8"), make_parents=True)
        fresh = new if pfx else fresh
    return fresh
def _checked_win32(value):
    if not value: raise ctypes.WinError(ctypes.get_last_error())
    return value
def _req(cond, msg: str) -> None:
    if not cond: raise DesktopLeaseError(msg)
def _wapi(dll, name: str, restype, *argtypes):
    lib = ctypes.WinDLL(dll, use_last_error=True) if isinstance(dll, str) else dll
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = argtypes, restype
    return fn
wapi = _wapi
checked_win32 = _checked_win32
def _lease_process_info(pid: int) -> tuple[int, int, str, bool]:
    """Return (session_id, start_filetime, DOMAIN\\User, alive) for a Windows PID."""
    k, a = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    dw, p_dw, p_ft, h_t = wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.FILETIME), wintypes.HANDLE
    open_proc, close_h = _wapi(k, "OpenProcess", h_t, dw, wintypes.BOOL, dw), _wapi(k, "CloseHandle", wintypes.BOOL, h_t)
    wait_s = _wapi(k, "WaitForSingleObject", dw, h_t, dw)
    get_times = _wapi(k, "GetProcessTimes", wintypes.BOOL, h_t, p_ft, p_ft, p_ft, p_ft)
    pid_sid = _wapi(k, "ProcessIdToSessionId", wintypes.BOOL, dw, p_dw)
    open_tok = _wapi(a, "OpenProcessToken", wintypes.BOOL, h_t, dw, ctypes.POINTER(h_t))
    get_tok = _wapi(a, "GetTokenInformation", wintypes.BOOL, h_t, dw, ctypes.c_void_p, dw, p_dw)
    lookup = _wapi(a, "LookupAccountSidW", wintypes.BOOL, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.LPWSTR, p_dw, wintypes.LPWSTR, p_dw, p_dw)
    handle = _checked_win32(open_proc(0x101000, False, pid))
    try:
        sid, times = dw(), [wintypes.FILETIME() for _ in range(4)]
        _checked_win32(pid_sid(pid, ctypes.byref(sid)))
        _checked_win32(get_times(handle, *(ctypes.byref(t) for t in times)))
        start_ft, state = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime, wait_s(handle, 0)
        if state not in (0, 0x102): raise ctypes.WinError(ctypes.get_last_error())
        token = h_t()
        _checked_win32(open_tok(handle, 8, ctypes.byref(token)))
        try:
            n, nn, dn, use = dw(), dw(), dw(), dw()
            if get_tok(token, 1, None, 0, ctypes.byref(n)) or ctypes.get_last_error() != 122 or not n.value: raise DesktopLeaseError("Cannot size holder TokenUser")
            raw = ctypes.create_string_buffer(n.value)
            _checked_win32(get_tok(token, 1, raw, n, ctypes.byref(n)))
            user_sid = ctypes.cast(raw, ctypes.POINTER(ctypes.c_void_p))[0]
            if (lookup(None, user_sid, None, ctypes.byref(nn), None, ctypes.byref(dn), ctypes.byref(use)) or ctypes.get_last_error() != 122 or not nn.value or not dn.value):
                raise DesktopLeaseError("Cannot size holder account")
            name, domain = ctypes.create_unicode_buffer(nn.value), ctypes.create_unicode_buffer(dn.value)
            _checked_win32(lookup(None, user_sid, name, ctypes.byref(nn), domain, ctypes.byref(dn), ctypes.byref(use)))
            return sid.value, start_ft, f"{domain.value}\\{name.value}", state == 0x102
        finally: close_h(token)
    finally: close_h(handle)
def _lease_listener_pid(port: int) -> int:
    """Return the unique loopback TCP listener PID bound to port."""
    dw = wintypes.DWORD
    table = _wapi("iphlpapi", "GetExtendedTcpTable", dw, ctypes.c_void_p, ctypes.POINTER(dw), wintypes.BOOL, wintypes.ULONG, dw, wintypes.ULONG)
    n = dw()
    if table(None, ctypes.byref(n), False, socket.AF_INET, 3, 0) != 122: raise DesktopLeaseError("Cannot size TCP listener table")
    for _ in range(3):
        raw = ctypes.create_string_buffer(n.value)
        status = table(raw, ctypes.byref(n), False, socket.AF_INET, 3, 0)
        if status == 122: continue
        if status: raise DesktopLeaseError(f"Cannot read TCP listener table: {status}")
        count, = struct.unpack_from("<I", raw)
        matches = [
            pid for i in range(count)
            for _, addr, lport, _, _, pid in (struct.unpack_from("<6I", raw, 4 + 24 * i),)
            if socket.ntohs(lport & 0xffff) == port and ipaddress.IPv4Address(addr.to_bytes(4, "little")).is_loopback
        ]
        if len(matches) != 1: raise DesktopLeaseError("Lease endpoint does not have a unique loopback listener")
        return matches[0]
    raise DesktopLeaseError("TCP listener table did not stabilize")
def _lease_challenge(state: dict) -> None:
    """Authenticate a live holder over loopback HMAC-SHA256 challenge-response."""
    nonce = secrets.token_hex(32)
    encoded = json.dumps([nonce, {k: v for k, v in state.items() if k != "key"}], sort_keys=True, separators=(",", ":")).encode("ascii")
    expected = hmac.new(bytes.fromhex(state["key"]), encoded, hashlib.sha256).hexdigest().encode("ascii")
    deadline = time.monotonic() + _LEASE_IO_TIMEOUT
    with socket.create_connection(("127.0.0.1", state["port"]), timeout=_LEASE_IO_TIMEOUT) as sock:
        sock.sendall(nonce.encode("ascii"))
        reply = bytearray()
        while len(reply) < 64:
            remaining = deadline - time.monotonic()
            if remaining <= 0: raise DesktopLeaseError("Lease handshake timed out")
            sock.settimeout(remaining)
            part = sock.recv(64 - len(reply))
            if not part: raise DesktopLeaseError("Lease socket disconnected")
            reply.extend(part)
    if not hmac.compare_digest(bytes(reply), expected): raise DesktopLeaseError("Invalid live lease challenge response")
def _no_reparse_file(path: Path) -> Path:
    abs_path = Path(os.path.abspath(path))
    for node in (abs_path, *abs_path.parents):
        info = node.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400: raise DesktopLeaseError(f"Reparse path rejected: {node}")
    if not stat.S_ISREG(abs_path.lstat().st_mode): raise DesktopLeaseError(f"Expected regular file: {abs_path}")
    return abs_path
def _validate_lease_state(state: object, now: float) -> dict:
    _req(type(state) is dict and state.keys() in (_LEASE_FIELDS, _LEASE_FIELDS | {"input_desktop"}), "Malformed lease state")
    if "input_desktop" in state: _req(type(state["input_desktop"]) is str and _PRIVATE_DESKTOP_RE.fullmatch(state["input_desktop"]), "Invalid isolated desktop name")
    _req(all(type(state[k]) is str and state[k].strip() and len(state[k]) <= 256 for k in ("run_id", "attempt_id", "user")) and state["user"].count("\\") == 1, "Malformed lease identity")
    for field, maximum in (("pid", 0xffffffff), ("session_id", 0xffffffff), ("start_filetime", 0xffffffffffffffff), ("port", 65535)):
        _req(type(state[field]) is int and 0 < state[field] <= maximum, f"Invalid lease {field}")
    _req(type(state["key"]) is str and _HEX64_RE.fullmatch(state["key"]), "Malformed lease key")
    issued, expires, ttl = (state[k] for k in ("issued_at", "expires_at", "ttl_seconds"))
    _req(all(type(n) in (int, float) and math.isfinite(n) for n in (issued, expires, ttl))
         and 0 < ttl <= _LEASE_MAX_TTL and expires == issued + ttl and issued <= now < expires, "Lease is stale, future-dated or expired")
    return state
def _desktop_fence_path(session_id: int) -> Path:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    get_p, close_h = _wapi(k, "GetCurrentProcess", wintypes.HANDLE), _wapi(k, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    open_tok = _wapi("advapi32", "OpenProcessToken", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    folder_fn = _wapi("shell32", "SHGetFolderPathW", wintypes.LONG, wintypes.HWND, ctypes.c_int, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR)
    folder, token = ctypes.create_unicode_buffer(260), wintypes.HANDLE()
    _checked_win32(open_tok(get_p(), 0x000C, ctypes.byref(token)))
    try:
        if folder_fn(None, 0x001C, token, 0, folder) != 0: raise DesktopLeaseError("Cannot resolve Windows Local AppData")
    finally: _checked_win32(close_h(token))
    return Path(folder.value) / "DragonBreak" / "desktop-leases" / f".desktop-lease-session-{session_id}.json"
def _lease_desktop_names() -> tuple[str, str, str]:
    u, dw, h = ctypes.WinDLL("user32", use_last_error=True), wintypes.DWORD, wintypes.HANDLE
    tid = _wapi("kernel32", "GetCurrentThreadId", dw)
    station, t_desk = _wapi(u, "GetProcessWindowStation", h), _wapi(u, "GetThreadDesktop", h, dw)
    open_in, close_d = _wapi(u, "OpenInputDesktop", h, dw, wintypes.BOOL, dw), _wapi(u, "CloseDesktop", wintypes.BOOL, h)
    query = _wapi(u, "GetUserObjectInformationW", wintypes.BOOL, h, ctypes.c_int, ctypes.c_void_p, dw, ctypes.POINTER(dw))
    def name(handle):
        buf, needed = ctypes.create_unicode_buffer(128), dw()
        _checked_win32(query(_checked_win32(handle), 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)))
        return buf.value
    active = _checked_win32(open_in(0, False, 0x0001))
    try: return name(station()), name(t_desk(tid())), name(active)
    finally: _checked_win32(close_d(active))
def _lease_session_active(session_id: int) -> bool:
    w = ctypes.WinDLL("wtsapi32", use_last_error=True)
    query = _wapi(w, "WTSQuerySessionInformationW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD))
    free = _wapi(w, "WTSFreeMemory", None, ctypes.c_void_p)
    data, count = ctypes.c_void_p(), wintypes.DWORD()
    _checked_win32(query(None, session_id, 8, ctypes.byref(data), ctypes.byref(count)))
    try:
        if not data.value or count.value != ctypes.sizeof(ctypes.c_int): raise DesktopLeaseError("Invalid Windows session state")
        return ctypes.cast(data, ctypes.POINTER(ctypes.c_int)).contents.value == 0
    finally: free(data)
def require_desktop_lease(context: str = "") -> dict | None:
    """Verify active DBW_LEASE_* env vars if present; inert no-op when all are unset."""
    env = {key: os.environ.get(key, "").strip() for key in _LEASE_ENV_KEYS}
    if not any(key in os.environ for key in _LEASE_ENV_KEYS): return None
    _req(all(env.values()), f"DESKTOP_LEASE_LOST:{context}: incomplete DBW_LEASE_* environment")
    try:
        sid_raw = env["DBW_LEASE_SESSION_ID"]
        _req(sid_raw.isdigit() and int(sid_raw) > 0 and str(int(sid_raw)) == sid_raw, "Invalid DBW_LEASE_SESSION_ID")
        sid = int(sid_raw)
        state_path = _no_reparse_file(Path(env["DBW_LEASE_STATE_PATH"]))
        state = _validate_lease_state(json.loads(state_path.read_text(encoding="utf-8")), time.time())
        _req((state["run_id"], state["attempt_id"], state["session_id"], str(state["pid"]),
              str(state["start_filetime"])) == (env["DBW_LEASE_RUN_ID"], env["DBW_LEASE_ATTEMPT_ID"],
              sid, env["DBW_LEASE_HOLDER_PID"], env["DBW_LEASE_START_FILETIME"]), "Lease env identity mismatch")
        recv_sid, _, recv_user, recv_alive = _lease_process_info(os.getpid())
        hold_sid, hold_ft, hold_user, hold_alive = _lease_process_info(state["pid"])
        _req(recv_alive and hold_alive and recv_sid == sid and hold_sid == sid
             and recv_user.casefold() == state["user"].casefold()
             and hold_user.casefold() == state["user"].casefold() and hold_ft == state["start_filetime"],
             "Live receiver/holder process identity mismatch")
        fence_path = _no_reparse_file(_desktop_fence_path(recv_sid))
        _req(Path(os.path.abspath(env["DBW_LEASE_FENCE_PATH"])) == fence_path and not state_path.samefile(fence_path), "Lease does not use the authoritative session fence")
        _req(read_json(fence_path, encoding="utf-8") == state, "Session fence does not match lease state")
        _req(_lease_listener_pid(state["port"]) == state["pid"], "Lease listener PID mismatch")
        _lease_challenge(state)
        _validate_lease_state(state, time.time())
        _, hold_ft2, _, hold_alive2 = _lease_process_info(state["pid"])
        _req(hold_alive2 and hold_ft2 == state["start_filetime"] and _lease_listener_pid(state["port"]) == state["pid"], "Lease holder exited or disconnected during handshake")
        _req(read_json(fence_path, encoding="utf-8") == state, "Session fence changed during handshake")
        expected = state.get("input_desktop")
        if expected is not None:
            station, own, active = _lease_desktop_names()
            _req(all(x.casefold() == y.casefold() for x, y in ((station, "winsta0"), (own, expected), (active, expected))), "Isolated input desktop is no longer active")
            _req(_lease_session_active(recv_sid), "Isolated Windows session is disconnected")
        return dict(state)
    except Exception as exc: raise DesktopLeaseError(f"DESKTOP_LEASE_LOST:{context}: {exc}") from exc
def direct_backup_manifests(backup_dir: Path) -> dict[str, str]:
    """Return sorted {name: manifest_sha256_or_empty} for direct snapshot-/saves- dirs."""
    if not backup_dir.is_dir(): return {}
    return {
        e.name: hash_file(e / "manifest.json") if (e / "manifest.json").is_file() else ""
        for e in sorted(backup_dir.iterdir(), key=lambda p: p.name)
        if e.is_dir() and e.name.startswith(("snapshot-", "saves-"))
    }
def backup_directory_identity(backup: Path) -> dict:
    info = backup.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_ino <= 0 or getattr(info, "st_file_attributes", 0) & 0x400: raise RuntimeError(f"Backup does not have a stable directory identity: {backup}")
    return {"device": info.st_dev, "file_id": info.st_ino, "birth_ns": getattr(info, "st_birthtime_ns", None)}
def backup_completion_identity(backup: Path) -> dict:
    """Bind a completed direct backup to its directory and manifest bytes."""
    before = backup_directory_identity(backup)
    digest = hash_file(_no_reparse_file(backup / "manifest.json"))
    if before != backup_directory_identity(backup): raise RuntimeError(f"Backup changed while recording completion: {backup}")
    return {**before, "manifest_sha256": digest}
def pre_prune_barrier_script() -> bytes | None:
    if not any(key in os.environ for key in _PRUNE_BARRIER_KEYS): return None
    required, path, digest = (os.environ.get(key, "").strip() for key in _PRUNE_BARRIER_KEYS)
    if required != "1" or not path or not _HEX64_RE.fullmatch(digest.lower()): raise RuntimeError("Incomplete or invalid DBW_PRUNE_BARRIER_* environment")
    script = _no_reparse_file(Path(path)).read_bytes()
    if sha256_bytes(script) != digest.lower(): raise RuntimeError("Pre-prune barrier script SHA-256 mismatch")
    return script
def run_pre_prune_barrier(ctx, *, script_bytes: bytes, keep_mod_names, keep_archive_names, archives: bool, direct_backups: dict[str, str], victims: dict[str, list[str]]) -> dict:
    """Run the pinned preservation script before any deletion."""
    require_desktop_lease("prune_pre_barrier")
    def write_sync(p: Path, raw: bytes) -> None:
        with p.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
    with tempfile.TemporaryDirectory(prefix="dbw-prune-barrier-") as tmp:
        tmp_dir = Path(tmp)
        staged_script, req_path, rec_path = tmp_dir / "barrier.py", tmp_dir / "request.json", tmp_dir / "receipt.json"
        write_sync(staged_script, script_bytes)
        payload = {
            "schema": "modops.pre-prune-barrier-request.v1",
            "backup_root": str(ctx.backup), "profile_dir": str(ctx.profile_dir),
            "prune_context": {
                "mods_dir": str(ctx.mo2 / "mods"), "states_dir": str(ctx.mo2 / "modops" / "states"),
                "downloads_dir": str(ctx.downloads), "keep_mod_names": list(keep_mod_names),
                "keep_archive_names": list(keep_archive_names), "archives": bool(archives), "inputs_verified": True,
            },
            "direct_backups": dict(direct_backups),
            "completed_backups": dict(getattr(ctx, "_backup_completions", {})), "victims": dict(victims),
        }
        write_sync(req_path, (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        req_sha = hash_file(req_path)
        proc = run_hidden([sys.executable, "-B", str(staged_script), str(req_path), str(rec_path)], stdin=subprocess.DEVNULL, timeout=600)
        if proc.returncode != 0: raise RuntimeError(f"Pre-prune barrier refused (exit {proc.returncode}): {proc.stderr[-500:]}")
        if not rec_path.is_file(): raise RuntimeError("Pre-prune barrier did not write receipt.json")
        receipt = read_json(rec_path, encoding="utf-8")
        if (not isinstance(receipt, dict) or receipt.get("status") != "PRESERVED_AND_VERIFIED" or receipt.get("request_sha256") != req_sha): raise RuntimeError("Invalid pre-prune barrier receipt")
    require_desktop_lease("prune_post_barrier")
    if direct_backup_manifests(ctx.backup) != direct_backups: raise RuntimeError("Backup roots changed during pre-prune preservation")
    return receipt
def process_start(pid):
    """Return Windows process creation FILETIME, None when gone, or unknown."""
    if type(pid) is not int or pid < 1: return "unknown"
    if os.name == "nt":
        k, dw, p_ft = ctypes.WinDLL("kernel32", use_last_error=True), wintypes.DWORD, ctypes.POINTER(wintypes.FILETIME)
        handle = _wapi(k, "OpenProcess", wintypes.HANDLE, dw, wintypes.BOOL, dw)(0x1000, False, pid)
        if not handle: return None if ctypes.get_last_error() in (87, 1168) else "unknown"
        try:
            get_t = _wapi(k, "GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, p_ft, p_ft, p_ft, p_ft)
            get_e = _wapi(k, "GetExitCodeProcess", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(dw))
            times, status = [wintypes.FILETIME() for _ in range(4)], dw()
            if not get_e(handle, ctypes.byref(status)) or not get_t(handle, *(ctypes.byref(t) for t in times)): return "unknown"
            return None if status.value != 259 else (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        finally: _wapi(k, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)(handle)
    try:
        raw = (Path("/proc") / str(pid) / "stat").read_text(encoding="ascii")
        return int(raw.rsplit(")", 1)[1].split()[19])
    except FileNotFoundError: return None
    except (OSError, ValueError, IndexError): return "unknown"
def owner_record():
    """Owner record of this process for a folder a later run must not touch while it lives."""
    return {"pid": os.getpid(), "start": process_start(os.getpid())}
def owner_gone(record):
    """True when the process of an owner record is gone or reused."""
    if not isinstance(record, dict): return False
    current = process_start(record.get("pid"))
    if current is None: return True
    if current == "unknown" or record.get("start") in (None, "unknown"): return False
    return current != record.get("start")
@contextmanager
def aside_owner(target):
    """Mark target's aside folders as owned by this process during replacement."""
    target = Path(target)
    marker = target.with_name(target.name + OWNER_SUFFIX)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(owner_record()), encoding="utf-8")
    try: yield marker
    finally: marker.unlink(missing_ok=True)
def xedit_skip_developer_message(settings=None, today=None):
    """Mark xEdit's developer message dialog as shown today so headless runs do not block."""
    local = os.environ.get("LOCALAPPDATA", "")
    if not (settings or local): return
    path = Path(settings or Path(local) / "Skyrim Special Edition" / "Plugins.sseviewsettings")
    serial = ((today or datetime.date.today()) - datetime.date(1899, 12, 30)).days
    try: text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        if not isinstance(exc, FileNotFoundError): return
        text = ""
    section = re.search(r"(?ms)^\[DeveloperMessage\][^\[]*", text)
    if section is None: text = (text.rstrip("\n") + "\n\n" if text.strip() else "") + f"[DeveloperMessage]\nLastShownOn={serial}\n"
    else:
        body = section.group()
        new = (re.sub(r"(?m)^LastShownOn=.*$", f"LastShownOn={serial}", body) if "LastShownOn=" in body else body.replace("[DeveloperMessage]", f"[DeveloperMessage]\nLastShownOn={serial}", 1))
        text = text[:section.start()] + new + text[section.end():]
    try: atomic_replace_bytes(path, text.encode("utf-8"), make_parents=True)
    except OSError: pass
