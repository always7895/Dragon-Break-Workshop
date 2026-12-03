"""Read-only, PID-bound SkyLink state sampling: evidence for worldqa, never a status or a launch."""
import ctypes, json, math, os, re, time, uuid
from ctypes import wintypes
from modops_shared import wapi
PIPE_NAME, MAX_FRAME_BYTES, CELL_SPAN = r"\\.\pipe\SkyrimMCP", 1024 * 1024, 4096
READ_ONLY_ACTIONS = frozenset({"get_player_info", "get_cell_info", "get_menu_state", "get_game_safety", "get_load_order", "get_loaded_skse_plugins", "get_quest_stage"})
class SkyLinkError(Exception): pass
def _remaining(deadline):
    if (rem := deadline - time.monotonic()) <= 0: raise SkyLinkError("request deadline exceeded")
    return rem
def _pause(deadline): time.sleep(min(0.005, _remaining(deadline)))
class _WindowsPipe:
    def __init__(self, deadline):
        if os.name != "nt": raise SkyLinkError("SkyLink named pipes require Windows")
        self.handle, self.api = None, ctypes.WinDLL("kernel32", use_last_error=True)
        h, dw, p_dw, ul = wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.ULONG
        wapi(self.api, "CreateFileW", h, wintypes.LPCWSTR, dw, dw, ctypes.c_void_p, dw, dw, h)
        wapi(self.api, "GetNamedPipeServerProcessId", wintypes.BOOL, h, ctypes.POINTER(ul))
        wapi(self.api, "SetNamedPipeHandleState", wintypes.BOOL, h, p_dw, ctypes.c_void_p, ctypes.c_void_p)
        wapi(self.api, "ReadFile", wintypes.BOOL, h, ctypes.c_void_p, dw, p_dw, ctypes.c_void_p)
        wapi(self.api, "WriteFile", wintypes.BOOL, h, ctypes.c_void_p, dw, p_dw, ctypes.c_void_p)
        wapi(self.api, "CloseHandle", wintypes.BOOL, h)
        while True:
            _remaining(deadline)
            if (handle := self.api.CreateFileW(PIPE_NAME, 0xC0000000, 0, None, 3, 0x00100000, None)) != ctypes.c_void_p(-1).value:
                self.handle = handle
                break
            if ctypes.get_last_error() not in (2, 231): self._fail("CreateFileW")
            _pause(deadline)
        try:
            server_pid, mode = ul(), dw(1)
            if not self.api.GetNamedPipeServerProcessId(handle, ctypes.byref(server_pid)): self._fail("GetNamedPipeServerProcessId")
            self.server_pid = server_pid.value
            if not self.api.SetNamedPipeHandleState(handle, ctypes.byref(mode), None, None): self._fail("SetNamedPipeHandleState")
            _remaining(deadline)
        except BaseException:
            self.close()
            raise
    @staticmethod
    def _fail(operation): raise SkyLinkError(f"{operation} failed: winerror {ctypes.get_last_error()}")
    def write(self, data):
        count, buf = wintypes.DWORD(), ctypes.create_string_buffer(data)
        if not self.api.WriteFile(self.handle, buf, len(data), ctypes.byref(count), None):
            if ctypes.get_last_error() == 232: raise SkyLinkError("pipe closed")
            self._fail("WriteFile")
        return count.value
    def read(self, size):
        count, buf = wintypes.DWORD(), ctypes.create_string_buffer(size)
        if not self.api.ReadFile(self.handle, buf, size, ctypes.byref(count), None):
            if ctypes.get_last_error() == 232: return None
            self._fail("ReadFile")
        return buf.raw[:count.value]
    def close(self):
        if self.handle is not None:
            self.api.CloseHandle(self.handle)
            self.handle = None
def _bounded(value, limit=200): return t if len(t := repr(value)) <= limit else t[:limit] + "..."
def _object(pairs):
    res = {}
    for k, v in pairs:
        if k in res: raise ValueError(f"duplicate JSON key: {k}")
        res[k] = v
    return res
def _invalid_constant(value): raise ValueError(f"non-finite JSON number: {value}")
class Client:
    def __init__(self, pid, *, timeout=2.0, max_bytes=MAX_FRAME_BYTES, transport_factory=None):
        if type(pid) is not int or not 0 < pid <= 0xFFFFFFFF: raise ValueError("owned game PID must be a positive DWORD")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0: raise ValueError("timeout must be finite and positive")
        if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_FRAME_BYTES: raise ValueError("max_bytes exceeds the frame bound")
        self.pid, self.timeout, self.max_bytes, self._factory = pid, timeout, max_bytes, transport_factory or _WindowsPipe
    def request(self, action, params=None):
        if not isinstance(action, str) or action not in READ_ONLY_ACTIONS: raise SkyLinkError(f"action not read-only allowlisted: {action}")
        params = {} if params is None else params
        if not isinstance(params, dict): raise SkyLinkError("params must be an object")
        if action == "get_quest_stage":
            if set(params) != {"formId"} or not isinstance(params["formId"], str) or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{1,8}", params["formId"]): raise SkyLinkError("get_quest_stage requires one hexadecimal formId")
        elif params: raise SkyLinkError("this read-only action takes no parameters")
        request_id = uuid.uuid4().hex
        payload = (json.dumps({"id": request_id, "action": action, "params": params}, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if len(payload) > self.max_bytes: raise SkyLinkError("request exceeds frame bound")
        deadline = time.monotonic() + self.timeout
        pipe = self._factory(deadline)
        try:
            _remaining(deadline)
            if pipe.server_pid != self.pid: raise SkyLinkError(f"pipe server PID {pipe.server_pid} != owned game PID {self.pid}")
            sent = 0
            while sent < len(payload):
                _remaining(deadline)
                count = pipe.write(payload[sent:sent + 4096])
                if type(count) is not int or not 0 <= count <= min(4096, len(payload) - sent): raise SkyLinkError("invalid pipe write count")
                sent += count
                if not count: _pause(deadline)
            frame = bytearray()
            while True:
                _remaining(deadline)
                chunk = pipe.read(min(4096, self.max_bytes - len(frame) + 1))
                _remaining(deadline)
                if chunk is None:
                    _pause(deadline)
                    continue
                if not chunk: raise SkyLinkError("pipe closed before newline")
                frame.extend(chunk)
                if len(frame) > self.max_bytes: raise SkyLinkError("response exceeds frame bound")
                if b"\n" in chunk:
                    line, extra = frame.split(b"\n", 1)
                    if extra: raise SkyLinkError("unexpected data after response frame")
                    break
            try: reply = json.loads(line.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid_constant)
            except (UnicodeError, ValueError, RecursionError) as exc: raise SkyLinkError(f"invalid response JSON: {exc}") from exc
            if not isinstance(reply, dict) or reply.get("id") != request_id: raise SkyLinkError("response id mismatch or non-object response")
            if reply.get("success") is not True: raise SkyLinkError(f"server rejected request: {_bounded(reply.get('error', 'invalid success flag'))}")
            if "data" not in reply: raise SkyLinkError("response has no data")
            return reply["data"]
        finally: pipe.close()
def world_state(pid, *, timeout=2.0, transport_factory=None):
    evidence = {"owned_pid": pid, "samples": {}, "source": "SkyLink named pipe"}
    try:
        client = Client(pid, timeout=timeout, transport_factory=transport_factory)
        for action in ("get_player_info", "get_cell_info", "get_menu_state", "get_game_safety"):
            data = client.request(action)
            evidence["samples"][action] = data
            if not isinstance(data, dict) or not data: raise SkyLinkError(f"{action}: unavailable object")
        s = evidence["samples"]
        player, cell, menu, safety = s["get_player_info"], s["get_cell_info"], s["get_menu_state"], s["get_game_safety"]
        menus, ext, intr = menu.get("openMenus"), cell.get("isExterior"), cell.get("isInterior")
        if not isinstance(menus, list) or any(not isinstance(n, str) for n in menus) or menu.get("menuCount") != len(menus) or menus or menu.get("gameIsPaused") is not False: raise SkyLinkError("menu open, paused, or invalid menu evidence")
        if safety.get("safe") is not True or any(safety.get(k) is not False for k in ("isLoading", "isPaused", "isSaving", "isInDialogue")): raise SkyLinkError("loading, paused, saving, dialogue or incomplete safety evidence")
        if not isinstance(fid := cell.get("formId"), str) or not re.fullmatch(r"[0-9a-fA-F]{8}", fid) or int(fid, 16) == 0: raise SkyLinkError("missing or null player cell")
        if not isinstance(player.get("name"), str) or not player["name"].strip() or player["name"].casefold() == "unknown" or not isinstance(player.get("level"), int) or isinstance(player["level"], bool) or player["level"] <= 0: raise SkyLinkError("missing or null player")
        if type(ext) is not bool or type(intr) is not bool or ext is intr: raise SkyLinkError("cell flags are missing or not exactly one of exterior and interior")
        if ext and (not isinstance(wid := cell.get("worldspaceFormId"), str) or not re.fullmatch(r"[0-9a-fA-F]{8}", wid) or int(wid, 16) == 0 or not isinstance(cell.get("worldspace"), str) or player.get("worldspaceName") != cell["worldspace"]): raise SkyLinkError("exterior cell and player worldspace disagree or are unavailable")
        if not ext and ("worldspace" in cell or player.get("worldspaceName") != "interior"): raise SkyLinkError("interior cell and player worldspace disagree")
        if not isinstance(cell.get("name"), str) or player.get("cellName") != cell["name"]: raise SkyLinkError("player/cell samples disagree or cell unavailable")
        if any(type(sample.get(axis)) not in (int, float) or not math.isfinite(sample[axis]) for sample in (player, cell) for axis in ("posX", "posY", "posZ")): raise SkyLinkError("missing or non-finite player position")
        if any(abs(player[a] - cell[a]) > CELL_SPAN for a in ("posX", "posY", "posZ")): raise SkyLinkError("player and cell positions are more than one cell apart")
        return {"cell": cell, "position": {a: cell["pos" + a.upper()] for a in ("x", "y", "z")}, "menus": menus, "loaded": True, "evidence": evidence}
    except (SkyLinkError, OSError, ValueError, TypeError, OverflowError) as exc: return {"status": "UNVERIFIED", "reason": str(exc), "loaded": False, "evidence": evidence}
