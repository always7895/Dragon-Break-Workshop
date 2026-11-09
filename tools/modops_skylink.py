"""Read-only, PID-bound SkyLink state sampling: evidence for worldqa, never a status or a launch.

Protocol reference (no upstream code copied): jarvann/SkryimMCM,
82a0a80d31ae7d2254d40c129650d1e260da38a2, SkyrimMCPPlugin/src/
Protocol.cpp, PipeServer.cpp, PlayerQueries.cpp, WorldManager.cpp,
UIManager.cpp and Helpers.h; upstream README declares MIT.

world_state(pid) returns sampled cell/position/menus/loaded/evidence, or
status=UNVERIFIED with a reason. This is not runtime compatibility approval,
a navigation API, a crash-free verdict or permission to send input. The caller
must supply its owned game PID. No process discovery, launch or mutation occurs.
Requires the SkyLink SKSE plugin running in the game. Upstream serves one client at a
time: a persistent MCP client that holds the pipe (e.g. SkyLink's own server) makes
this client see ERROR_PIPE_BUSY until its deadline, reported as UNVERIFIED. The plugin
exposes unauthenticated mutating actions (execute_command, load_save, ...) to any local
process through the default DACL, so enable it only for QA launches, as with COC On Load.
menus covers upstream's fixed list only; dialogue is read from isInDialogue.
"""
import ctypes
from ctypes import wintypes
import json
import math
import os
import re
import time
import uuid

PIPE_NAME = r"\\.\pipe\SkyrimMCP"
READ_ONLY_ACTIONS = frozenset({
    "get_player_info", "get_cell_info", "get_menu_state", "get_game_safety",
    "get_load_order", "get_loaded_skse_plugins", "get_quest_stage",
})
MAX_FRAME_BYTES = 1024 * 1024
CELL_SPAN = 4096  # one exterior cell in game units: the largest allowed player/cell position gap


class SkyLinkError(Exception):
    """Unavailable transport or untrusted/incomplete protocol evidence."""


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SkyLinkError("request deadline exceeded")
    return remaining


def _pause(deadline):
    time.sleep(min(0.005, _remaining(deadline)))


class _WindowsPipe:
    """Byte-mode PIPE_NOWAIT I/O: never leave pending native I/O behind on timeout."""

    def __init__(self, deadline):
        if os.name != "nt":
            raise SkyLinkError("SkyLink named pipes require Windows")
        self.handle = None
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateFileW": (wintypes.HANDLE, [wintypes.LPCWSTR, wintypes.DWORD,
                wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                wintypes.HANDLE]),
            "GetNamedPipeServerProcessId": (wintypes.BOOL, [wintypes.HANDLE,
                ctypes.POINTER(wintypes.ULONG)]),
            "SetNamedPipeHandleState": (wintypes.BOOL, [wintypes.HANDLE,
                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]),
            "ReadFile": (wintypes.BOOL, [wintypes.HANDLE, ctypes.c_void_p,
                wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]),
            "WriteFile": (wintypes.BOOL, [wintypes.HANDLE, ctypes.c_void_p,
                wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]),
            "CloseHandle": (wintypes.BOOL, [wintypes.HANDLE]),
        }
        for name, (result, arguments) in signatures.items():
            function = getattr(self.api, name)
            function.restype, function.argtypes = result, arguments
        while True:
            _remaining(deadline)
            # SECURITY_SQOS_PRESENT + SECURITY_ANONYMOUS prevents server impersonation.
            handle = self.api.CreateFileW(PIPE_NAME, 0xC0000000, 0, None, 3,
                                          0x00100000, None)
            if handle != ctypes.c_void_p(-1).value:
                self.handle = handle
                break
            error = ctypes.get_last_error()
            if error not in (2, 231):  # absent, all instances busy
                raise SkyLinkError(f"CreateFileW failed: winerror {error}")
            _pause(deadline)
        try:
            server_pid = wintypes.ULONG()
            if not self.api.GetNamedPipeServerProcessId(handle, ctypes.byref(server_pid)):
                self._fail("GetNamedPipeServerProcessId")
            self.server_pid = server_pid.value
            mode = wintypes.DWORD(1)  # PIPE_READMODE_BYTE | PIPE_NOWAIT
            if not self.api.SetNamedPipeHandleState(handle, ctypes.byref(mode), None, None):
                self._fail("SetNamedPipeHandleState")
            _remaining(deadline)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _fail(operation):
        raise SkyLinkError(f"{operation} failed: winerror {ctypes.get_last_error()}")

    def write(self, data):
        count = wintypes.DWORD()
        buffer = ctypes.create_string_buffer(data)
        if not self.api.WriteFile(self.handle, buffer, len(data), ctypes.byref(count), None):
            if ctypes.get_last_error() == 232:  # ERROR_NO_DATA on write: the server closed the pipe
                raise SkyLinkError("pipe closed")
            self._fail("WriteFile")
        return count.value

    def read(self, size):
        count = wintypes.DWORD()
        buffer = ctypes.create_string_buffer(size)
        if not self.api.ReadFile(self.handle, buffer, size, ctypes.byref(count), None):
            if ctypes.get_last_error() == 232:
                return None  # connected, but no data yet
            self._fail("ReadFile")
        return buffer.raw[:count.value]

    def close(self):
        if self.handle is not None:
            self.api.CloseHandle(self.handle)
            self.handle = None


def _bounded(value, limit=200):
    """Server-supplied text for error messages: repr-escaped and length-capped."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


class Client:
    """One connection per request; injectable nonblocking transport for offline tests."""

    def __init__(self, pid, *, timeout=2.0, max_bytes=MAX_FRAME_BYTES,
                 transport_factory=None):
        if type(pid) is not int or not 0 < pid <= 0xFFFFFFFF:
            raise ValueError("owned game PID must be a positive DWORD")
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout) or timeout <= 0):
            raise ValueError("timeout must be finite and positive")
        if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_FRAME_BYTES:
            raise ValueError("max_bytes exceeds the frame bound")
        self.pid, self.timeout, self.max_bytes = pid, timeout, max_bytes
        self._factory = transport_factory or _WindowsPipe

    def request(self, action, params=None):
        if not isinstance(action, str) or action not in READ_ONLY_ACTIONS:
            raise SkyLinkError(f"action not read-only allowlisted: {action}")
        params = {} if params is None else params
        if not isinstance(params, dict):
            raise SkyLinkError("params must be an object")
        if action == "get_quest_stage":
            if (set(params) != {"formId"} or not isinstance(params["formId"], str)
                    or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{1,8}", params["formId"])):
                raise SkyLinkError("get_quest_stage requires one hexadecimal formId")
        elif params:
            raise SkyLinkError("this read-only action takes no parameters")
        request_id = uuid.uuid4().hex
        payload = (json.dumps({"id": request_id, "action": action, "params": params},
                              separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if len(payload) > self.max_bytes:
            raise SkyLinkError("request exceeds frame bound")
        deadline = time.monotonic() + self.timeout
        pipe = self._factory(deadline)
        try:
            _remaining(deadline)
            if pipe.server_pid != self.pid:
                raise SkyLinkError(f"pipe server PID {pipe.server_pid} != owned game PID {self.pid}")
            sent = 0
            while sent < len(payload):
                _remaining(deadline)
                count = pipe.write(payload[sent:sent + 4096])
                if type(count) is not int or not 0 <= count <= min(4096, len(payload) - sent):
                    raise SkyLinkError("invalid pipe write count")
                sent += count
                if not count:
                    _pause(deadline)
            frame = bytearray()
            while True:
                _remaining(deadline)
                chunk = pipe.read(min(4096, self.max_bytes - len(frame) + 1))
                _remaining(deadline)
                if chunk is None:
                    _pause(deadline)
                    continue
                if not chunk:
                    raise SkyLinkError("pipe closed before newline")
                frame.extend(chunk)
                if len(frame) > self.max_bytes:
                    raise SkyLinkError("response exceeds frame bound")
                if b"\n" in chunk:
                    line, extra = frame.split(b"\n", 1)
                    if extra:
                        raise SkyLinkError("unexpected data after response frame")
                    break
            try:
                reply = json.loads(line.decode("utf-8"), object_pairs_hook=_object,
                                   parse_constant=_invalid_constant)
            except (UnicodeError, ValueError, RecursionError) as exc:
                raise SkyLinkError(f"invalid response JSON: {exc}") from exc
            if not isinstance(reply, dict) or reply.get("id") != request_id:
                raise SkyLinkError("response id mismatch or non-object response")
            if reply.get("success") is not True:
                raise SkyLinkError(f"server rejected request: {_bounded(reply.get('error', 'invalid success flag'))}")
            if "data" not in reply:
                raise SkyLinkError("response has no data")
            return reply["data"]
        finally:
            pipe.close()


def world_state(pid, *, timeout=2.0, transport_factory=None):
    """Fail closed on missing player/cell, menus, loading, paused or ambiguous safety.

    Upstream omits Main Menu from openMenus. Therefore require affirmative safe,
    unpaused, non-saving evidence too; safe alone cannot establish world entry.
    Evidence is sequential samples, not an atomic or calibrated runtime verdict.
    """
    evidence = {"owned_pid": pid, "samples": {}, "source": "SkyLink named pipe"}
    try:
        client = Client(pid, timeout=timeout, transport_factory=transport_factory)
        for action in ("get_player_info", "get_cell_info", "get_menu_state", "get_game_safety"):
            data = client.request(action)
            evidence["samples"][action] = data
            if not isinstance(data, dict) or not data:
                raise SkyLinkError(f"{action}: unavailable object")
        samples = evidence["samples"]
        player, cell = samples["get_player_info"], samples["get_cell_info"]
        menu, safety = samples["get_menu_state"], samples["get_game_safety"]
        menus = menu.get("openMenus")
        if not isinstance(menus, list) or any(not isinstance(name, str) for name in menus):
            raise SkyLinkError("missing or invalid menu evidence")
        if menu.get("menuCount") != len(menus):
            raise SkyLinkError("inconsistent menu count")
        if menus or menu.get("gameIsPaused") is not False:
            raise SkyLinkError("menu open or paused; world entry unverified")
        if (safety.get("safe") is not True or safety.get("isLoading") is not False
                or safety.get("isPaused") is not False or safety.get("isSaving") is not False
                or safety.get("isInDialogue") is not False):
            raise SkyLinkError("loading, paused, saving, dialogue or incomplete safety evidence")
        form_id = cell.get("formId")
        if (not isinstance(form_id, str) or not re.fullmatch(r"[0-9a-fA-F]{8}", form_id)
                or int(form_id, 16) == 0):
            raise SkyLinkError("missing or null player cell")
        if (not isinstance(player.get("name"), str) or not player["name"].strip()
                or player["name"].casefold() == "unknown"
                or not isinstance(player.get("level"), int) or isinstance(player["level"], bool)
                or player["level"] <= 0):
            raise SkyLinkError("missing or null player")
        exterior, interior = cell.get("isExterior"), cell.get("isInterior")
        if type(exterior) is not bool or type(interior) is not bool or exterior is interior:
            raise SkyLinkError("cell flags are missing or not exactly one of exterior and interior")
        if exterior:
            worldspace_id = cell.get("worldspaceFormId")
            if (not isinstance(worldspace_id, str) or not re.fullmatch(r"[0-9a-fA-F]{8}", worldspace_id)
                    or int(worldspace_id, 16) == 0 or not isinstance(cell.get("worldspace"), str)
                    or player.get("worldspaceName") != cell["worldspace"]):
                raise SkyLinkError("exterior cell and player worldspace disagree or are unavailable")
        elif "worldspace" in cell or player.get("worldspaceName") != "interior":
            raise SkyLinkError("interior cell and player worldspace disagree")
        # Unnamed exterior cells have no FULL name, so the non-zero formId above is the identity; "" matches "".
        if not isinstance(cell.get("name"), str) or player.get("cellName") != cell["name"]:
            raise SkyLinkError("player/cell samples disagree or cell unavailable")
        for sample in (player, cell):
            for axis in ("posX", "posY", "posZ"):
                value = sample.get(axis)
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise SkyLinkError("missing or non-finite player position")
        if any(abs(player[axis] - cell[axis]) > CELL_SPAN for axis in ("posX", "posY", "posZ")):
            raise SkyLinkError("player and cell positions are more than one cell apart")
        return {"cell": cell, "position": {axis: cell["pos" + axis.upper()] for axis in ("x", "y", "z")},
                "menus": menus, "loaded": True, "evidence": evidence}
    except (SkyLinkError, OSError, ValueError, TypeError, OverflowError) as exc:
        return {"status": "UNVERIFIED", "reason": str(exc), "loaded": False, "evidence": evidence}
