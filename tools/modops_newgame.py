"""Fully automatic new game for go --play, plus first-load defaults and classic MCM steps.

Owner rule 2026-11-24: nothing may need an in-game click. Three pieces:

1. apply_defaults writes first-load defaults (MCM Helper settings, PapyrusUtil JSON,
   INI) into the MO2 mod "ModOps - New Game Defaults" through a snapshot and a hashed
   receipt. Only plain relative paths inside that mod are accepted.
2. classic_mcm replays optional classic MCM steps: an MCM Recorder recording copied
   into the mod when MCM Recorder is installed, a settings file written through the
   mod's own JSON/INI, or the recorded decision "defaults are the intended settings".
3. drive_new_game sends the documented keyboard sequence (main menu, New, accept
   defaults, the Alternate Start default) with a bounded time budget. The input path is
   only proven by tests with a fake sender; landing in the world stays UNVERIFIED unless
   the configured ready log pattern appears. Saves are backed up by launch() already.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import threading
import time

DEFAULTS_MOD = "ModOps - New Game Defaults"
RECEIPT = ".modops-newgame-defaults.json"
SCHEMA = "modops.newgame-defaults.v1"
SCANCODES = {"enter": (0x1C, False), "escape": (0x01, False), "space": (0x39, False),
             "up": (0xC8, True), "down": (0xD0, True), "left": (0xCB, True),
             "right": (0xCD, True), "y": (0x15, False), "n": (0x31, False), "e": (0x12, False),
             "tab": (0x0F, False)}
DEFAULT_STEPS = [
    {"wait": 6},                       # main menu settles after BOOTED
    {"key": "up", "repeat": 10},       # top of the menu
    {"key": "down", "repeat": "saves_exist"},   # skip Continue when saves exist
    {"key": "enter"},                  # New
    {"wait": 20},
    {"key": "enter", "repeat": 6, "wait_between": 4},  # accept the character defaults
]


class NewGameError(RuntimeError):
    pass


def _safe_relative(value):
    path = PurePosixPath(str(value).replace("\\", "/"))
    if (not str(value) or path.is_absolute() or ".." in path.parts or ":" in str(value)
            or any(part in ("", ".") for part in path.parts)):
        raise NewGameError("unsafe relative path: " + str(value))
    return path


def _sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


def render_file(spec):
    """Content for one defaults file: JSON object, INI sections or raw text."""
    if "json" in spec:
        return (json.dumps(spec["json"], indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    if "ini" in spec:
        lines = []
        for section, pairs in spec["ini"].items():
            lines.append(f"[{section}]")
            lines += [f"{key}={value}" for key, value in pairs.items()]
            lines.append("")
        return ("\n".join(lines)).encode("utf-8")
    if "text" in spec:
        return str(spec["text"]).encode("utf-8")
    raise NewGameError("file spec needs json, ini or text")


def plan(spec, mods_installed):
    """Resolve the planned file set. Returns {files, classic, notes}."""
    files = {}
    notes = []
    for relative, content in (spec.get("files") or {}).items():
        files[_safe_relative(relative).as_posix()] = render_file(content)
    classic = []
    for item in spec.get("classic_mcm") or []:
        mode = item.get("mode", "defaults")
        row = {"name": item.get("name", ""), "mod": item.get("mod", ""), "mode": mode}
        if mode == "recording":
            if any(str(n).casefold().startswith("mcm recorder") for n in mods_installed):
                target = _safe_relative(item.get("target", "McmRecorder/" + row["name"] + ".json"))
                files[target.as_posix()] = render_file(item)
                row["status"] = "WRITTEN"
            else:
                row.update(mode="defaults", status="DEFAULTS_INTENDED",
                           reason="MCM Recorder not installed")
        elif mode == "file":
            files[_safe_relative(item["target"]).as_posix()] = render_file(item)
            row["status"] = "WRITTEN"
        elif mode == "defaults":
            row["status"] = "DEFAULTS_INTENDED"
        else:
            raise NewGameError("unknown classic MCM mode: " + str(mode))
        classic.append(row)
    return {"files": files, "classic": classic, "notes": notes}


def apply_defaults(ctx, spec, *, snapshot, restore, installed_names=()):
    """Write the planned files into the defaults mod through snapshot + receipt.

    Non-empty `files` need the defaults mod as a catalogue entry so MO2 enables it."""
    resolved = plan(spec, set(installed_names))
    target = ctx.mo2 / "mods" / spec.get("defaults_mod", DEFAULTS_MOD)
    result = {"status": "CURRENT", "files": len(resolved["files"]), "classic": resolved["classic"]}
    if not resolved["files"]:
        return result
    digest = {rel: _sha(data) for rel, data in sorted(resolved["files"].items())}
    receipt_path = target / RECEIPT
    try:
        previous = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    if previous.get("files") == digest and all((target / rel).is_file() for rel in digest):
        return result
    snap = snapshot(ctx, mods=[target.name])
    try:
        for rel, data in resolved["files"].items():
            path = target.joinpath(*rel.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        receipt_path.write_text(json.dumps({"schema": SCHEMA, "files": digest}, indent=1,
                                           sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    except BaseException:
        restore(snap)
        raise
    result.update(status="WRITTEN", snapshot=str(snap))
    return result


def saves_exist(saves_dir):
    try:
        return any(Path(saves_dir).glob("*.ess"))
    except OSError:
        return False


def resolve_steps(spec, *, saves_dir):
    steps = []
    for step in spec.get("steps") or DEFAULT_STEPS:
        step = dict(step)
        if step.get("repeat") == "saves_exist":
            step["repeat"] = 1 if saves_exist(saves_dir) else 0
        steps.append(step)
    return steps


class KeySender:
    """SendInput scan-code sender for the Skyrim window (Windows only)."""

    def __init__(self, hwnd_for_pid):
        self.hwnd_for_pid = hwnd_for_pid

    def send(self, pid, key):
        import ctypes
        from ctypes import wintypes
        code, extended = SCANCODES[key]
        hwnd = self.hwnd_for_pid(pid)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if hwnd:
            user32.SetForegroundWindow(hwnd)

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        class INPUT(ctypes.Structure):
            class _U(ctypes.Union):
                _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
            _anonymous_ = ("u",)
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        for up in (False, True):
            flags = 0x0008 | (0x0001 if extended else 0) | (0x0002 if up else 0)
            event = INPUT(type=1)
            event.ki = KEYBDINPUT(0, code, flags, 0, 0)
            if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
                raise NewGameError("SendInput failed for " + key)
            time.sleep(0.06)


def drive_new_game(ctx, spec, pid, *, sender, sleep=time.sleep, now=time.monotonic,
                   read_text=None, saves_dir=None, evidence_path=None):
    """Send the new-game key sequence and watch for the ready log pattern.

    Returns the evidence dict; never raises (play must not be blocked)."""
    read_text = read_text or (lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))
    evidence = {"status": "STARTED", "landed": "UNVERIFIED", "sent": []}
    deadline = now() + int(spec.get("timeout_seconds", 900))
    try:
        for step in resolve_steps(spec, saves_dir=saves_dir):
            if "wait" in step:
                sleep(float(step["wait"]))
            if "key" in step:
                if step["key"] not in SCANCODES:
                    raise NewGameError("unknown key: " + str(step["key"]))
                for index in range(int(step.get("repeat", 1))):
                    if now() >= deadline:
                        raise NewGameError("time budget exhausted")
                    sender.send(pid, step["key"])
                    evidence["sent"].append(step["key"])
                    if step.get("wait_between") and index + 1 < int(step.get("repeat", 1)):
                        sleep(float(step["wait_between"]))
        evidence["status"] = "SENT"
        ready = spec.get("ready_log") or {}
        if ready.get("file") and ready.get("pattern"):
            pattern = re.compile(ready["pattern"], re.M)
            while now() < deadline:
                if pattern.search(read_text(ready["file"])):
                    evidence["landed"] = "CONFIRMED"
                    break
                sleep(5)
            else:
                evidence["note"] = "ready log pattern not seen before the time budget"
    except (NewGameError, OSError) as exc:
        evidence.update(status="FAILED", error=str(exc))
    if evidence_path is not None:
        try:
            Path(evidence_path).write_text(json.dumps(evidence, indent=1, sort_keys=True) + "\n",
                                           encoding="utf-8", newline="\n")
        except OSError:
            pass
    return evidence


def start_in_background(ctx, spec, pid, *, sender, saves_dir, evidence_path):
    """Run drive_new_game on a daemon thread so the PLAY supervision loop keeps going."""
    thread = threading.Thread(
        target=drive_new_game, args=(ctx, spec, pid),
        kwargs={"sender": sender, "saves_dir": saves_dir, "evidence_path": evidence_path},
        name="modops-newgame", daemon=True)
    thread.start()
    return thread
