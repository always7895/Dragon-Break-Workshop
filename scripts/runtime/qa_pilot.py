"""Drive Skyrim with the System-One sidecar xor 1.2 and a pre-authored scenario. Standard library only.

    python scripts/runtime/qa_pilot.py \\
        scripts/runtime/scenarios/continue-walk-save.json --pid <game PID> --hwnd <game HWND> \\
        --creation-filetime <exact process creation FILETIME integer> --out <evidence dir>

The sidecar is the owner's loopback llama-server; tools/system_one_client.py is the only code that talks to it. The scenario is a
small state machine written in advance. Each tick the pilot grabs one frame, asks every question of the current state through the
client (the server caches the frame's image after the first question), and runs the action of the first rule answered with enough
confidence. A client error for any question (an unreachable server, a reply that is not an option code, an image the server did
not read) ends the tick as "nothing confident": every answer of that tick counts as unanswered, so a rule that could not be
answered never lets a later rule fire in its place, and three such ticks in a row end the run with result SYSTEM_ONE_ERROR.
  {"ask": "<yes/no question>", "yes": <action>, "no": <action>}  fires on a confident "yes" (or "no", when given)
  {"choose": "<question>", "options": {"<option>": <action>}}    runs the chosen option's action
An action may hold: "keys" (names, or [name, hold_ms]), "chord" [[names], hold_ms], "click" (["left"|"right"|"middle", hold_ms]),
"console" [commands] (opens the ~ console, types and enters each command, closes it; disposable QA saves only),
"mouse" [dx, dy], "wait_s", "record" [count, every_ms] (frames captured while the action runs), "goto" <state>, "done" <result>, "after" N: fire only once the rule has given that same
confident answer N ticks in a row in this state (a less confident tick breaks the streak; until then the next rules
are tried), and "min_p": the confidence this answer needs, in place of the scenario's min_confidence. Tutorial boxes and menus hide the HUD, so "the HUD is confidently gone for N ticks -> Tab" closes them
without ever firing on a frame where the model merely was unsure.
Nothing confident -> the state's "otherwise" action (default: wait 1 s). A state may cap its ticks (whatever fires) with "max_ticks" and
"on_max". The whole run stops at "timeout_s" with result TIMEOUT. Every decision is logged with its probabilities.
The model only picks among these pre-written options; pass/fail still comes from SKSE logs, crash logs and save hashes.
A sidecar that cannot be bound at the start ends the run with result SYSTEM_ONE_UNAVAILABLE before the game is touched.

The pilot takes the foreground only when the owner has not touched keyboard or mouse for MODOPS_QA_IDLE_S seconds
(default 600, checked once before starting); otherwise it writes pilot.json with result OWNER_ACTIVE and exits 4. The sidecar is bound
first (binding hashes the whole models folder and takes minutes), so the gate is judged after it, and any keyboard or mouse input that
happened while it was being bound is refused the same way (OWNER_ACTIVE, exit 4, whatever MODOPS_QA_IDLE_S is). The weights must be
bound: without a System-One folder the run ends SYSTEM_ONE_UNAVAILABLE (NO_FOLDER).
"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_vision import Frame, load_client  # noqa: E402  (the shared standard-library frame and client loader)
SCAN = {"Esc": 0x01, "Enter": 0x1C, "Tab": 0x0F, "Space": 0x39, "W": 0x11, "A": 0x1E, "S": 0x1F, "D": 0x20,
        "E": 0x12, "R": 0x13, "I": 0x17, "J": 0x24, "M": 0x32, "F5": 0x3F, "F9": 0x43, "Up": 0xC8, "Down": 0xD0,
        "Left": 0xCB, "Right": 0xCD, "LShift": 0x2A, "LAlt": 0x38, "LCtrl": 0x1D, "CapsLock": 0x3A, "C": 0x2E,
        "Q": 0x10, "Z": 0x2C, "1": 0x02, "2": 0x03, "F": 0x21, "G": 0x22, "Console": 0x29}
# US-layout scan codes for typing console commands, e.g. "coc riverwood"
TYPE_SCAN = {**{c: s for c, s in zip("1234567890", range(0x02, 0x0C))},
             **{c: s for c, s in zip("qwertyuiop", range(0x10, 0x1A))},
             **{c: s for c, s in zip("asdfghjkl", range(0x1E, 0x27))},
             **{c: s for c, s in zip("zxcvbnm", range(0x2C, 0x33))}, " ": 0x39, ".": 0x34, "_": 0x0C}
BUTTONS = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}  # MOUSEEVENTF down/up flags
IDLE_S = float(os.environ.get("MODOPS_QA_IDLE_S", "600"))

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.IsWindow.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
kernel32 = ctypes.WinDLL("kernel32")
kernel32.GetTickCount.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
                                     ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
TARGET_PID = None
TARGET_HWND = None
TARGET_CREATION_FILETIME = None
TARGET_PROCESS_HANDLE = None


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def last_input_tick():
    """The tick (ms) of the last keyboard or mouse input in this session (GetLastInputInfo); None when it cannot be read."""
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    return info.dwTime


def owner_idle_seconds():
    """Seconds since the last keyboard or mouse input in this session (GetLastInputInfo); 0 when it cannot be read."""
    tick = last_input_tick()
    if tick is None:
        return 0.0
    return ((kernel32.GetTickCount() - tick) & 0xFFFFFFFF) / 1000


def start_gate(idle_fn=None, threshold=None):
    """(may start, idle seconds): the pilot pulls the game to the front only when the owner has been away long enough."""
    idle = (idle_fn or owner_idle_seconds)()
    return idle >= (IDLE_S if threshold is None else threshold), idle


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def send(inp):
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def key(name, hold_ms=80):
    # Skyrim reads DirectInput, so send hardware scan codes; codes above 0x7F are extended keys.
    code = SCAN[name]
    ext = 0x1 if code > 0x7F else 0
    for up in (0, 0x2):
        send(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0x8 | ext | up, 0, 0)))
        if not up:
            time.sleep(hold_ms / 1000)


def type_text(text):
    codes = [TYPE_SCAN[ch] for ch in text.lower()]  # an untypeable character fails before any key is sent
    for code in codes:
        for up in (0, 0x2):
            send(INPUT(type=1, ki=KEYBDINPUT(0, code, 0x8 | up, 0, 0)))
            time.sleep(0.03)


def console(commands):
    """Run commands in the ~ console and close it again, e.g. ["set gamehour to 12", "coc riverwood"]."""
    key("Console")
    time.sleep(0.5)
    for command in commands:
        require_game_focus()
        type_text(command)
        time.sleep(0.1)
        key("Enter")
        time.sleep(0.6)
    require_game_focus()
    key("Console")


def mouse(dx, dy, steps=10):
    for _ in range(steps):
        send(INPUT(type=0, mi=MOUSEINPUT(dx // steps, dy // steps, 0, 0x1, 0, 0)))
        time.sleep(0.01)


def click(button="left", hold_ms=80):
    down, up = BUTTONS[button]
    send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, down, 0, 0)))
    time.sleep(hold_ms / 1000)
    send(INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, up, 0, 0)))


def chord(keys, hold_ms):
    """Hold several keys together, e.g. ["W", "LAlt"] to sprint forward."""
    for name in keys:
        code = SCAN[name]
        send(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0x8 | (0x1 if code > 0x7F else 0), 0, 0)))
    time.sleep(hold_ms / 1000)
    for name in reversed(keys):
        code = SCAN[name]
        send(INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, 0xA | (0x1 if code > 0x7F else 0), 0, 0)))


def bind_target(pid, hwnd, creation_filetime):
    """Retain one process handle and bind it to the launch-observed creation FILETIME."""
    global TARGET_PID, TARGET_HWND, TARGET_CREATION_FILETIME, TARGET_PROCESS_HANDLE
    if isinstance(creation_filetime, bool) or not isinstance(creation_filetime, int) or creation_filetime <= 0:
        return False
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    old = TARGET_PROCESS_HANDLE
    TARGET_PID, TARGET_HWND, TARGET_CREATION_FILETIME, TARGET_PROCESS_HANDLE = pid, hwnd, creation_filetime, handle
    if old:
        kernel32.CloseHandle(old)
    if not target_matches():
        kernel32.CloseHandle(handle)
        TARGET_PROCESS_HANDLE = None
        return False
    return True


def close_target():
    global TARGET_PROCESS_HANDLE
    if TARGET_PROCESS_HANDLE:
        kernel32.CloseHandle(TARGET_PROCESS_HANDLE)
        TARGET_PROCESS_HANDLE = None


def target_matches():
    """Require the retained launch-bound process identity and exact window; never discover by title."""
    if not TARGET_PID or not TARGET_HWND or not TARGET_PROCESS_HANDLE or not user32.IsWindow(TARGET_HWND):
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(TARGET_HWND, ctypes.byref(pid))
    if pid.value != TARGET_PID:
        return False
    created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
    code = wintypes.DWORD()
    if not kernel32.GetProcessTimes(TARGET_PROCESS_HANDLE, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)):
        return False
    actual_creation = (created.dwHighDateTime << 32) | created.dwLowDateTime
    return actual_creation == TARGET_CREATION_FILETIME and bool(kernel32.GetExitCodeProcess(TARGET_PROCESS_HANDLE, ctypes.byref(code)) and code.value == 259)


def _print_window_rgb():
    """Render only the bound HWND into a zeroed memory DIB; never read a display DC.

    Pillow12.3 ImageGrab(window=...) uses GetDC/BitBlt and returned blank Skyrim frames in the real observation.
    PW_RENDERFULLCONTENT is the same renderer path verified by the PowerShell capture, not a desktop fallback.
    Runs exclusively inside the owned, timed capture child.
    """
    class Header(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                    ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                    ("image_bytes", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG),
                    ("used", wintypes.DWORD), ("important", wintypes.DWORD)]
    class Info(ctypes.Structure):
        _fields_ = [("header", Header), ("colors", wintypes.DWORD * 3)]
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]; gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(Info), wintypes.UINT,
                                    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi.CreateDIBSection.restype = wintypes.HBITMAP
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]; gdi.SelectObject.restype = wintypes.HANDLE
    gdi.DeleteObject.argtypes = [wintypes.HANDLE]; gdi.DeleteObject.restype = wintypes.BOOL
    gdi.DeleteDC.argtypes = [wintypes.HDC]; gdi.DeleteDC.restype = wintypes.BOOL
    gdi.GdiFlush.argtypes = []; gdi.GdiFlush.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    before = wintypes.RECT()
    if not user32.GetWindowRect(TARGET_HWND, ctypes.byref(before)):
        raise FocusLost("TARGET_CAPTURE_FAILED: window dimensions unavailable")
    width, height = before.right - before.left, before.bottom - before.top
    size = width * height * 4
    if width <= 0 or height <= 0 or size > 256 * 1024 * 1024:
        raise FocusLost("TARGET_CAPTURE_FAILED: invalid or oversized window dimensions")
    info = Info(); info.header = Header(size=ctypes.sizeof(Header), width=width, height=-height,
                                       planes=1, bits=32, compression=0, image_bytes=size)
    dc = gdi.CreateCompatibleDC(None)
    bitmap = old = None
    try:
        if not dc:
            raise FocusLost("TARGET_CAPTURE_FAILED: no memory DC")
        bits = ctypes.c_void_p()
        bitmap = gdi.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not bitmap or not bits.value:
            raise FocusLost("TARGET_CAPTURE_FAILED: no memory DIB")
        old = gdi.SelectObject(dc, bitmap)
        if not old or old == ctypes.c_void_p(-1).value:
            old = None
            raise FocusLost("TARGET_CAPTURE_FAILED: memory DIB selection failed")
        ctypes.memset(bits, 0, size)
        if not user32.PrintWindow(TARGET_HWND, dc, 2) or not gdi.GdiFlush():
            raise FocusLost("TARGET_CAPTURE_FAILED: PrintWindow renderer failed")
        sampled_qpc_s = time.perf_counter()  # same Windows QPC epoch as the collector's Stopwatch
        after = wintypes.RECT()
        if not target_matches() or not user32.GetWindowRect(TARGET_HWND, ctypes.byref(after)) or (
                after.left, after.top, after.right, after.bottom) != (before.left, before.top, before.right, before.bottom):
            raise FocusLost("TARGET_LOST: window changed during render")
        return Frame.from_bgrx(width, height, ctypes.string_at(bits, size), {"sampled_qpc_s": sampled_qpc_s})
    finally:
        if old:
            gdi.SelectObject(dc, old)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if dc:
            gdi.DeleteDC(dc)


def _capture_target_direct():
    if not target_matches():
        raise FocusLost("TARGET_LOST: bound game process/window is no longer valid")
    try:
        frame = _print_window_rgb()
    except FocusLost:
        raise
    except Exception as exc:
        raise FocusLost(f"TARGET_CAPTURE_FAILED: window-only renderer failed: {exc}") from exc
    if not target_matches():
        raise FocusLost("TARGET_LOST: bound game process/window changed during capture")
    global LAST_CAPTURE_QPC
    LAST_CAPTURE_QPC = frame.info["sampled_qpc_s"]
    if frame.width <= 0 or frame.height <= 0 or frame.is_uniform():
        return None
    return frame


CAPTURE_TIMEOUT = 4
LAST_CAPTURE_QPC = None
RAW_FRAME_LIMIT = 256 * 1024 * 1024


def write_raw_frame(path, frame):
    """The capture child's hand-over file: one header line `MODOPS-RGB1 <width> <height>` and the RGB bytes (a temporary file, never evidence)."""
    with open(path, "wb") as stream:
        stream.write(f"MODOPS-RGB1 {frame.width} {frame.height}\n".encode("ascii"))
        stream.write(frame.rgb)


def read_raw_frame(path):
    """The Frame of a hand-over file; FocusLost when it is malformed or its size does not match its header."""
    try:
        with open(path, "rb") as stream:
            head = re.fullmatch(rb"MODOPS-RGB1 ([0-9]{1,5}) ([0-9]{1,5})\n", stream.readline(40))
            if head is None:
                raise FocusLost("TARGET_CAPTURE_FAILED: child produced an invalid image")
            width, height = int(head[1]), int(head[2])
            size = width * height * 3
            data = stream.read(size + 1) if 0 < size <= RAW_FRAME_LIMIT else b""
    except OSError as exc:
        raise FocusLost(f"TARGET_CAPTURE_FAILED: child image unreadable: {exc.__class__.__name__}") from exc
    if len(data) != size or size <= 0:
        raise FocusLost("TARGET_CAPTURE_FAILED: child produced an invalid image")
    return Frame(width, height, data)


def capture_target(timeout=CAPTURE_TIMEOUT):
    """Capture the exact bound HWND in an owned child so synchronous GDI cannot block pilot cleanup."""
    if not target_matches():
        raise FocusLost("TARGET_LOST: bound game process/window is no longer valid")
    fd, path = tempfile.mkstemp(prefix="modops-qa-capture-", suffix=".rgb")
    os.close(fd)
    os.unlink(path)
    argv = [sys.executable, str(Path(__file__).resolve()), "--capture-worker", str(TARGET_PID),
            str(TARGET_HWND), str(TARGET_CREATION_FILETIME), path]
    try:
        try:
            proc = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise FocusLost("TARGET_CAPTURE_TIMEOUT: owned window-capture child exceeded its bound") from exc
        global LAST_CAPTURE_QPC
        LAST_CAPTURE_QPC = json.loads(proc.stdout)["sampled_qpc_s"] if proc.returncode in (0, 3) else None
        if proc.returncode == 3:
            return None
        if proc.returncode != 0 or not target_matches() or not os.path.isfile(path):
            detail = proc.stderr.decode("utf-8", "replace")[-1000:]
            raise FocusLost("TARGET_CAPTURE_FAILED: owned window-capture child failed " + detail)
        frame = read_raw_frame(path)
        frame.info["sampled_qpc_s"] = LAST_CAPTURE_QPC
        return frame
    finally:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def capture_worker(argv):
    if len(argv) != 4 or not bind_target(int(argv[0]), int(argv[1]), int(argv[2])):
        return 2
    try:
        user32.SetProcessDPIAware()
        frame = _capture_target_direct()
        print(json.dumps({"sampled_qpc_s": LAST_CAPTURE_QPC}), flush=True)
        if frame is None:
            return 3
        write_raw_frame(argv[3], frame)
        return 0
    except FocusLost as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        close_target()


def focus_game():
    if not target_matches():
        return False
    user32.keybd_event(0x12, 0, 0, 0); user32.keybd_event(0x12, 0, 2, 0)  # Alt tap lets SetForegroundWindow succeed
    user32.SetForegroundWindow(TARGET_HWND)
    return user32.GetForegroundWindow() == TARGET_HWND


class FocusLost(Exception):
    pass


def require_game_focus():
    """Never inject input into another window: the owner may be using the desktop while a test runs."""
    if not target_matches() or user32.GetForegroundWindow() != TARGET_HWND:
        raise FocusLost()


def pick_action(rules, answers, threshold, streak):
    """The action of the first rule whose confident answer has an action that is due, or None.

    answers holds (option, probability) per rule. An action's own "min_p" replaces the scenario threshold for that
    answer: a recovery that needs many ticks in a row can accept a dimmer frame. streak maps (rule index, option) to
    how many ticks in a row that answer has come back confidently; it lives as long as the state and is updated here."""
    def action_for(rule, option):
        return rule.get(option) if "ask" in rule else rule["options"].get(option)

    confident = {(i, option) for i, (option, p) in enumerate(answers)
                 if p >= (action_for(rules[i], option) or {}).get("min_p", threshold)}
    for k in [k for k in streak if k not in confident]:
        del streak[k]
    for k in confident:
        streak[k] = streak.get(k, 0) + 1
    for i, (rule, (option, p)) in enumerate(zip(rules, answers)):
        action = action_for(rule, option)
        if (i, option) in confident and action is not None and streak[(i, option)] >= action.get("after", 1):
            return action
    return None


def action_confidence(rules, answers, action):
    """Return the model probability for the exact chosen rule/action pair."""
    for rule, (option, probability) in zip(rules, answers):
        candidate = rule.get("options", {}).get(option) if "choose" in rule else rule.get(option)
        if candidate is action or candidate == action:
            return probability
    return None


def start_owned_capture(argv, popen=subprocess.Popen):
    """Start exactly the configured collector process; the pilot retains and joins this handle."""
    return popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def wait_owned_capture(process, timeout):
    stdout, stderr = process.communicate(timeout=timeout)
    return {"exit_code": process.returncode, "stdout": stdout.decode("utf-8", "replace"),
            "stderr": stderr.decode("utf-8", "replace")}


def cleanup_owned_session(config, session, owner_token, ownership_path):
    """Bounded exact-session cleanup, including after the owning helper was forcibly terminated."""
    argv = [config["powershell"], "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
            config["collector_script"], "-CleanupOwned", "-SessionName", session,
            "-OwnerToken", owner_token, "-OwnershipPath", ownership_path]
    try:
        completed = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=20, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = json.loads(completed.stdout)
        result.update(argv=argv, exit_code=completed.returncode,
                      stdout=completed.stdout.decode("utf-8", "replace"), stderr=completed.stderr.decode("utf-8", "replace"))
        if completed.returncode != 0 or result.get("verify_status") != 4201:
            result["status"] = "INVALID"
        return result
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"status": "INVALID", "argv": argv, "error": str(exc)}


def persist_emergency_capture(process, config, session, owner_token, ownership_path):
    """Retain owned join/cleanup evidence even when normal pilot summary construction is interrupted."""
    evidence = {"schema": "modops.frame-capture-emergency.v1", "status": "INVALID",
                "session_name": session, "ownership_path": ownership_path}
    try:
        try:
            evidence["collector"] = wait_owned_capture(process, config["seconds"] + 180)
        except subprocess.TimeoutExpired as exc:
            evidence["join_timeout"] = str(exc)
            process.kill()  # only the retained helper handle
            evidence["collector"] = wait_owned_capture(process, 10)
    except Exception as exc:
        evidence["join_error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            evidence["session_cleanup"] = cleanup_owned_session(config, session, owner_token, ownership_path)
        except Exception as exc:
            evidence["session_cleanup"] = {"status": "INVALID", "error": f"{type(exc).__name__}: {exc}"}
        # stderr is already retained by Invoke-QaLaunch; keep a second, independent fresh JSON artifact.
        serialized = json.dumps(evidence, ensure_ascii=False, indent=1)
        print(serialized, file=sys.stderr, flush=True)
        path = Path(config["receipt"]).with_suffix(".emergency.json")
        with path.open("x", encoding="utf-8") as fh:
            fh.write(serialized)
    return evidence


def run_action(action, log, record=None):
    """Recording belongs to this action and must finish before its state can advance."""
    if any(k in action for k in ("keys", "chord", "click", "mouse", "console")):
        require_game_focus()
    recorder = stop = None
    if record and "record" in action:
        import threading
        stop = threading.Event()
        def record_owned():
            try:
                record(*action["record"], stop=stop)
            except Exception as exc:
                log["record_error"] = f"REQUIRED_RECORDING_FAILED: {type(exc).__name__}: {exc}"
        recorder = threading.Thread(target=record_owned)  # no daemon survives its owning action
        recorder.start()
    try:
        for k in action.get("keys", []):
            require_game_focus()
            name, hold = (k, 80) if isinstance(k, str) else k
            key(name, hold)
            time.sleep(0.15)
        if "console" in action:
            console(action["console"])
        if "chord" in action:
            chord(action["chord"][0], action["chord"][1])
        for c in action.get("click", []):
            require_game_focus()
            button, hold = (c, 80) if isinstance(c, str) else c
            click(button, hold)
            time.sleep(0.3)
        if "mouse" in action:
            mouse(*action["mouse"])
        time.sleep(action.get("wait_s", 0))
    except BaseException:
        if stop is not None:
            stop.set()
        raise
    finally:
        if recorder:
            count, every_ms = action["record"]
            recorder.join(timeout=count * (CAPTURE_TIMEOUT + every_ms / 1000) + 5)
            if recorder.is_alive():
                log["record_error"] = "REQUIRED_RECORDING_TIMEOUT: no progression; waiting for owned capture cleanup"
                stop.set()
                recorder.join()  # at most the current bounded capture plus local image I/O; no next capture starts
            if "record_error" not in log and len(log.get("recorded", [])) != count:
                log["record_error"] = "REQUIRED_RECORDING_INCOMPLETE: requested frame count not produced"
    log["action"] = {k: v for k, v in action.items()}


MODEL_NAME = "xor 1.2"
MAX_ERROR_TICKS = 3  # ticks in a row with a client error after which the run ends with result SYSTEM_ONE_ERROR


class SidecarUnavailable(Exception):
    """The System-One sidecar could not be bound; `code` and `detail` mirror the client's SystemOneError."""

    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


def open_sidecar():
    """(client module, client, identity, producer) of the xor 1.2 sidecar bound to this process (a System-One folder is required and its
    weights are hashed); SidecarUnavailable (NO_FOLDER without a folder) when it cannot be bound."""
    try:
        module = load_client()
    except (OSError, ImportError, SyntaxError) as exc:
        raise SidecarUnavailable("SYSTEM_ONE_CLIENT_MISSING", str(exc)) from None
    try:
        client = module.SystemOneClient()
        client.require_folder()  # no folder, no bound weights: the run ends before the game is touched
        identity = client.identity()
        return module, client, identity, client.producer()
    except module.SystemOneError as exc:
        raise SidecarUnavailable(exc.code, exc.detail) from None


def ask_tick(client, error_type, png, rules, context):
    """(answers, entries, error, image_tokens, infer_ms) for one frame: every rule's question through the client.

    answers holds (option, probability) per rule as pick_action wants it; entries are the log rows. A client error for any rule
    makes the whole tick "nothing confident": no later rule is asked and every answer is ("ERROR", 0.0), so a rule that could not
    be answered never lets a later rule fire in its place. When the forward and the reversed request agree on one option (the
    client's `agree`), the answer is that option with its mean probability, even below the client's 0.75 floor, so a rule's `min_p`
    (the scenarios use 0.6) and the scenario threshold decide as before; a disagreement or a tie counts as ("UNSURE", 0.0)."""
    began = time.monotonic()
    answers, entries, tokens = [], [], None
    for index, rule in enumerate(rules):
        text = rule["ask"] if "ask" in rule else rule["choose"]
        options = ["no", "yes"] if "ask" in rule else list(rule["options"])
        try:
            result = client.ask(png, context + "\n\n" + text, options)
        except error_type as exc:
            entries.append({"q": text, "answer": "ERROR", "p": 0.0, "error": exc.code})
            entries += [{"q": r["ask"] if "ask" in r else r["choose"], "answer": "NOT_ASKED", "p": 0.0} for r in rules[index + 1:]]
            return [("ERROR", 0.0)] * len(rules), entries, exc.code, tokens, int((time.monotonic() - began) * 1000)
        winner, mean = result.get("winner"), result.get("winner_probability")
        if result.get("agree") is True and winner is not None and isinstance(mean, (int, float)):
            option, probability = winner, mean
        else:
            option, probability = "UNSURE", 0.0
        answers.append((option, probability))
        entries.append({"q": text, "answer": option, "p": round(probability, 3)})
        tokens = result["image_tokens"]
    return answers, entries, None, tokens, int((time.monotonic() - began) * 1000)


def main(argv=None, idle_fn=None, input_fn=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--capture-worker":
        return capture_worker(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scenario")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pid", type=int, help="required for active runs: game PID supplied by the observed launcher")
    ap.add_argument("--hwnd", type=lambda value: int(value, 0), help="required for active runs: game HWND supplied by the observed launcher")
    ap.add_argument("--creation-filetime", type=int, help="exact Windows process creation FILETIME integer supplied by the observed launcher")
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--save-frames", action="store_true", help="keep every frame, not only the ones where an action fired")
    ap.add_argument("--duration", type=float, help="override the scenario's duration_s")
    ap.add_argument("--frame-capture-config", help="opt-in owned PresentMon capture configuration from Invoke-QaLaunch")
    args = ap.parse_args(argv)
    sc = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    frame_config = json.loads(Path(args.frame_capture_config).read_text(encoding="utf-8-sig")) if args.frame_capture_config else None
    scenario_hash = hashlib.sha256(Path(args.scenario).read_bytes()).hexdigest()
    if frame_config and frame_config["scenario_sha256"] != scenario_hash:
        raise ValueError("frame capture scenario hash differs from the loaded scenario")
    if frame_config and not any(action.get("frames_ready") for state in sc.get("states", {}).values()
                                for rule in state.get("rules", []) for action in (rule.get("yes"), rule.get("no"), *rule.get("options", {}).values())
                                if isinstance(action, dict)):
        raise ValueError("requested frame capture requires an explicit frames_ready action in this scenario")
    if args.duration:
        sc["duration_s"] = args.duration
    # The sidecar is bound first: binding hashes the whole models folder and takes minutes, so the owner-idle gate below is judged after it,
    # and any keyboard or mouse input during the binding refuses too (the tick of the last input is compared with one taken just before).
    last_input = input_fn or last_input_tick
    input_before = last_input()
    try:  # nothing of the game is touched until the sidecar is bound and the scenario clock has not started
        module, client, identity, producer = open_sidecar()
    except SidecarUnavailable as exc:
        summary = {"scenario": sc["name"], "scenario_sha256": scenario_hash, "model": MODEL_NAME, "result": "SYSTEM_ONE_UNAVAILABLE",
                   "system_one_error": {"code": exc.code, "detail": exc.detail}, "seconds": 0, "decisions": []}
        (out / "pilot.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"RESULT SYSTEM_ONE_UNAVAILABLE: {exc.code}: {exc.detail}; the game was not touched")
        sys.exit(1)
    input_after = last_input()
    may_start, idle = start_gate(idle_fn)
    typed = input_before is None or input_after is None or input_after != input_before  # an unreadable tick fails closed
    if not may_start or typed:
        summary = {"scenario": sc["name"], "model": MODEL_NAME, "result": "OWNER_ACTIVE", "idle_s": round(idle, 1),
                   "required_idle_s": IDLE_S, "input_during_binding": typed, "seconds": 0, "decisions": []}
        (out / "pilot.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        if typed:
            print("RESULT OWNER_ACTIVE: keyboard or mouse input while the sidecar was being bound; the game was not touched")
        else:
            print(f"RESULT OWNER_ACTIVE: last input {idle:.0f} s ago, {IDLE_S:.0f} s needed; the game was not touched")
        sys.exit(4)
    if args.pid is None or args.hwnd is None or args.creation_filetime is None:
        sys.exit("TARGET_UNAVAILABLE: active runs require observed launcher PID, HWND and creation FILETIME")
    if not bind_target(args.pid, args.hwnd, args.creation_filetime):
        sys.exit("TARGET_UNAVAILABLE: supplied PID/HWND/creation FILETIME do not identify the observed live game")
    import atexit
    atexit.register(close_target)
    user32.SetProcessDPIAware()  # preserve native target-window dimensions
    context = sc.get("context", "This is a screenshot from the video game The Elder Scrolls V: Skyrim Special Edition.")
    threshold = sc.get("min_confidence", 0.75)
    state, ticks, result, decisions, streak = sc["start"], 0, "TIMEOUT", [], {}
    capture_error = system_one_error = None
    error_ticks = 0
    frame_capture = {"requested": bool(frame_config), "status": "NOT_STARTED" if frame_config else "NOT_REQUESTED"}
    frame_process = None
    observations = []
    ready_questions = {rule["ask"] for entry in sc.get("states", {}).values() for rule in entry.get("rules", [])
                       if rule.get("yes", {}).get("frames_ready") and "ask" in rule}
    frame_session = frame_owner_token = frame_ownership_path = None
    started = time.time()
    if not focus_game():
        sys.exit("Skyrim window not found")
    timed_usable = 0.0
    last_usable = None
    while time.time() - started < sc.get("timeout_s", 300):
        st = sc["states"][state]
        try:
            require_game_focus()  # also keeps screenshots from capturing the owner's desktop
        except FocusLost:
            result = "FOCUS_LOST"
            break
        try:
            frame = capture_target()
        except FocusLost as exc:
            result = "TARGET_CAPTURE_FAILED"
            capture_error = str(exc)
            print(capture_error, file=sys.stderr)
            break
        sampled_qpc_s = LAST_CAPTURE_QPC if frame is None else frame.info.get("sampled_qpc_s")
        if frame is None:  # normal renderer/loading blank: only the overall timeout advances
            if frame_process is not None:
                observations.append({"sampled_qpc_s": sampled_qpc_s, "qualified": False, "reason": "blank"})
            last_usable = None
            time.sleep(0.2)
            continue
        now = time.time()
        observation = {"sampled_qpc_s": sampled_qpc_s, "qualified": False, "reason": "unsupported"}
        if frame_process is not None:
            observations.append(observation)
        if st.get("timed"):
            if last_usable is not None:
                timed_usable += max(0.0, now - last_usable)
            last_usable = now
            if timed_usable >= sc.get("duration_s", 600):
                log = {"t": round(now - started, 1), "state": state, "infer_ms": 0, "answers": []}
                try:
                    run_action(sc.get("on_duration", {}), log)
                except FocusLost:
                    result = "FOCUS_LOST"
                    break
                decisions.append(log)
                state = sc.get("on_duration", {}).get("goto", state)
                streak.clear()
                timed_usable = 0.0
                last_usable = None
                sc["duration_s"] = float("inf")
                continue
        else:
            timed_usable = 0.0
            last_usable = None
        ticks += 1
        small = frame.resize((args.width, round(frame.height * args.width / frame.width)))
        answers, entries, tick_error, image_tokens, infer_ms = ask_tick(client, module.SystemOneError, small.to_png(), st["rules"], st.get("context", context))
        log = {"t": round(time.time() - started, 1), "sampled_qpc_s": sampled_qpc_s, "state": state,
               "infer_ms": infer_ms, "image_tokens": image_tokens, "answers": entries}
        if tick_error:
            log["system_one_error"] = tick_error
            error_ticks += 1
        else:
            error_ticks = 0
        if error_ticks >= MAX_ERROR_TICKS:  # the sidecar is not answering: do not keep pressing the otherwise action blind
            decisions.append(log)
            result, system_one_error = "SYSTEM_ONE_ERROR", f"{tick_error} on {error_ticks} ticks in a row"
            break
        supporting = next((dict(answer, p=p) for answer, (option, p) in zip(log["answers"], answers)
                           if answer["q"] in ready_questions and option == "yes" and p >= threshold), None)
        # Qualify only the existing readiness question's confident affirmative, never mere nonblank pixels.
        observation.update(qualified=supporting is not None, reason="ready_answer" if supporting else "unsupported",
                           answer=supporting)
        chosen = pick_action(st["rules"], answers, threshold, streak)
        if chosen and "after" in chosen:
            streak.clear()  # a streak action needs a fresh streak before it may fire again
        # max_ticks caps the state even while a rule keeps firing: continue-walk-save's world state walked confidently
        # every tick on 2026-09-26 and never reached its quicksave
        if st.get("max_ticks") and ticks >= st["max_ticks"]:
            chosen = st.get("on_max", {"done": "STUCK"})
        action = chosen or st.get("otherwise", {"wait_s": 1})
        if chosen or args.save_frames:
            frame_path = out / f"pilot-{len(decisions):03d}-{state}.png"
            frame.resize((1280, round(frame.height * 1280 / frame.width))).save(frame_path)
            log.update(frame_path=str(frame_path), frame_sha256=hashlib.sha256(frame_path.read_bytes()).hexdigest())

        def record(count, every_ms, *, stop, index=len(decisions), where=state, action_log=log):
            saved = []
            for k in range(count):
                if stop.is_set():
                    break
                try:
                    require_game_focus()
                    shot = capture_target()
                except FocusLost as exc:
                    action_log["record_error"] = str(exc) or "FOCUS_LOST during required recording"
                    break
                if shot is None:
                    stop.wait(every_ms / 1000)
                    continue
                name = f"pilot-{index:03d}-{where}-rec{k:02d}.png"
                shot.resize((1280, round(shot.height * 1280 / shot.width))).save(out / name)
                saved.append(name)
                stop.wait(every_ms / 1000)
            action_log["recorded"] = saved
            if len(saved) != count and "record_error" not in action_log:
                action_log["record_error"] = f"REQUIRED_RECORDING_INCOMPLETE: captured {len(saved)} of {count} usable frames"
        try:
            run_action(action, log, record)
        except FocusLost:
            result = "FOCUS_LOST"
            break
        decisions.append(log)
        if action.get("frames_ready") and frame_config and frame_process is None:
            # This action was selected from the just-classified usable frame by pick_action(), which enforces
            # the unchanged scenario confidence threshold. Start only after its action completed successfully.
            confidence = action_confidence(st["rules"], answers, chosen)
            if confidence is None or confidence < threshold or supporting is None or not any(
                    rule.get("ask") == supporting["q"] and rule.get("yes") is chosen for rule in st["rules"]):
                frame_capture.update(status="INVALID", error="frames_ready action lacked a confident affirmative answer")
                result = "FRAME_CAPTURE_FAILED"
                break
            observations.append(observation)
            import uuid
            frame_session = "ModOps-" + uuid.uuid4().hex
            frame_owner_token = uuid.uuid4().hex
            frame_ownership_path = str(Path(frame_config["receipt"]).with_suffix(".ownership.json"))
            ready_image = out / f"pilot-{len(decisions)-1:03d}-{state}.png"
            ready = {"scenario": sc["name"], "scenario_sha256": frame_config["scenario_sha256"],
                     "state": state, "decision_index": len(decisions)-1, "frame_elapsed_s": log["t"],
                     "sampled_qpc_s": sampled_qpc_s, "ready_answer": supporting,
                     "ready_frame_path": str(ready_image), "ready_frame_sha256": hashlib.sha256(ready_image.read_bytes()).hexdigest(),
                     "usable_frame": True, "confidence": confidence, "confidence_threshold": threshold,
                     "target": {"pid": args.pid, "hwnd": format(args.hwnd, "X"), "creation_filetime": str(args.creation_filetime)},
                     "action": action, "scene": frame_config["scene"], "scene_basis": "scenario/operator provenance; not independently classified",
                     "ready_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            Path(frame_config["ready_marker"]).write_text(json.dumps(ready, ensure_ascii=False, indent=1), encoding="utf-8")
            ps = frame_config["powershell"]
            script = frame_config["collector_script"]
            argv = [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script,
                    "-PresentMon", frame_config["presentmon"], "-PresentMonSha256", frame_config["presentmon_sha256"],
                    "-TargetPid", str(args.pid), "-TargetHwnd", format(args.hwnd, "X"),
                    "-CreationFiletime", str(args.creation_filetime), "-Seconds", str(frame_config["seconds"]),
                    "-OutputCsv", frame_config["csv"], "-Receipt", frame_config["receipt"],
                    "-ReadyMarker", frame_config["ready_marker"], "-Scene", frame_config["scene"], "-ScenarioHash", frame_config["scenario_sha256"],
                    "-SessionName", frame_session, "-OwnerToken", frame_owner_token, "-OwnershipPath", frame_ownership_path]
            try:
                frame_process = start_owned_capture(argv)
                import atexit
                def join_owned_capture():
                    frame_capture["emergency"] = persist_emergency_capture(
                        frame_process, frame_config, frame_session, frame_owner_token, frame_ownership_path)
                atexit.register(join_owned_capture)
                frame_capture.update(status="RUNNING", argv=argv, ready=ready)
            except OSError as exc:
                frame_capture.update(status="INVALID", error=f"collector launch failed: {exc}")
                result = "FRAME_CAPTURE_FAILED"
                break
        if "record_error" in log:
            result = "TARGET_CAPTURE_FAILED"
            capture_error = log["record_error"]
            break
        print(json.dumps(log, ensure_ascii=False), flush=True)
        if "goto" in action:
            state, ticks = action["goto"], 0
            streak.clear()
        if "done" in action:
            result = action["done"]
            break
    if frame_process is not None:
        try:
            joined = wait_owned_capture(frame_process, frame_config["seconds"] + 180)
            frame_capture.update(status="PASS" if joined["exit_code"] == 0 else "INVALID",
                                 **joined, receipt=frame_config["receipt"], csv=frame_config["csv"])
        except subprocess.TimeoutExpired:
            # The collector is a child owned by this pilot; terminate only this handle, never adopt by name/PID.
            frame_process.kill()
            stdout, stderr = frame_process.communicate(timeout=10)
            frame_capture.update(status="INVALID", error="owned collector exceeded its bounded lifetime",
                                 stdout=stdout.decode("utf-8", "replace"), stderr=stderr.decode("utf-8", "replace"))
        frame_capture["session_cleanup"] = cleanup_owned_session(frame_config, frame_session, frame_owner_token, frame_ownership_path)
        if frame_capture["session_cleanup"].get("status") != "PASS":
            frame_capture["status"] = "INVALID"
        if frame_capture["status"] != "PASS" and result == "PASS":
            result = "FRAME_CAPTURE_FAILED"
    if frame_config and frame_process is None and result == "PASS":
        frame_capture.update(status="INVALID", error="pilot completed without a usable confident frames_ready action")
        result = "FRAME_CAPTURE_FAILED"
    frame_capture.update(observation={"clock": "windows-qpc-seconds", "samples": observations,
                                      "scene_basis": "scenario/operator provenance; not independently classified"})
    summary = {"scenario": sc["name"], "scenario_sha256": scenario_hash, "confidence_threshold": threshold,
               "model": MODEL_NAME, "producer": producer, "weights_sha256": identity["weights_sha256"], "weights_state": identity["weights_state"],
               "sidecar": {k: identity[k] for k in ("url", "model_path", "build_info", "n_ctx")}, "result": result,
               "system_one_error": system_one_error, "capture_error": capture_error, "frame_capture": frame_capture,
               "seconds": round(time.time() - started, 1), "decisions": decisions}
    (out / "pilot.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    if frame_process is not None:
        import atexit
        atexit.unregister(join_owned_capture)
    print(f"RESULT {result} in {summary['seconds']} s, {len(decisions)} ticks on {MODEL_NAME}")
    sys.exit(0 if result == "PASS" else 1)


if __name__ == "__main__":
    worker_result = main()
    if isinstance(worker_result, int):
        sys.exit(worker_result)
