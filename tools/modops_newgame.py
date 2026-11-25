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
   PLAY mode keeps this path unchanged: owner saves still block the PLAY new game.
4. run_ap_cycle is the automated VERIFY-stage test (never PLAY): new game, drive
   Alternate Perspective (AP) through the console, save to the dedicated slot, quit,
   relaunch, `load modopsng`, and check again. AP is the only alternate start. After
   character creation AP waits for the player to activate the APOpenStartMenu object
   (AP_MessengerMenuOpen opens the AP menu) and then to enter the APEnterGameTrigger
   volume (enterGame). No key can do that, so resolve_ap_refs reads both references from
   the AP plugin at runtime, maps them through the load-order index, and the console runs
   `prid <menu>`, `activate player`, the menu choice, `player.moveto <trigger>`.
   AP logs nothing usable (Papyrus logging is off), so the landing is proven from the
   saved .ess: a real location (not the AP start cell, not empty) and a plugin table
   inside the active set; polled until the deadline. Autosaves are off for that launch
   only (ini_overrides, applied and restored through the profile INI snapshot), so
   owner saves, autosaves included, stay byte-identical. Owner saves are never written.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import threading
import time

DEFAULTS_MOD = "ModOps - New Game Defaults"
RECEIPT = ".modops-newgame-defaults.json"
SCHEMA = "modops.newgame-defaults.v1"
SCANCODES = {"enter": (0x1C, False), "escape": (0x01, False), "space": (0x39, False),
             "up": (0xC8, True), "down": (0xD0, True), "left": (0xCB, True),
             "right": (0xCD, True), "y": (0x15, False), "n": (0x31, False), "e": (0x12, False),
             "tab": (0x0F, False), "grave": (0x29, False), "period": (0x34, False)}
for _row, _start in (("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C), ("1234567890", 0x02)):
    for _i, _c in enumerate(_row):
        SCANCODES.setdefault(_c, (_start + _i, False))
SAVE_SLOT = "modopsng"          # dedicated test slot; owner saves are never written
AP_PLUGIN = "AlternatePerspective.esp"
AP_MENU_SCRIPT = "APOpenStartMenu"
AP_TRIGGER_SCRIPT = "APEnterGameTrigger"
AP_AUTOSAVE_OFF = {("MAIN", "bSaveOnPause"): "0", ("MAIN", "bSaveOnTravel"): "0",
                   ("MAIN", "bSaveOnWait"): "0", ("MAIN", "bSaveOnRest"): "0",
                   ("SaveGame", "fAutosaveEveryXMins"): "9999"}   # mirrors modops_worldqa.AUTOSAVE_OFF
# Menu steps shared by the PLAY driver and the VERIFY cycle (before AP takes over).
MENU_STEPS = [
    {"wait": 6}, {"key": "up", "repeat": 10}, {"key": "down", "repeat": "saves_exist"},
    {"key": "enter"}, {"wait": 20}, {"key": "enter", "repeat": 6, "wait_between": 4},
]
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


# ---- E3: automated VERIFY-stage AP cycle (never PLAY) -------------------------------

def ini_overrides():
    """Settings for the E3 launch only (SkyrimPrefs.ini); the controller applies and restores
    them through the profile INI snapshot. Autosaves off keeps owner Autosave*.ess untouched."""
    return {"SkyrimPrefs.ini": dict(AP_AUTOSAVE_OFF)}


def type_text(sender, pid, text, *, sleep=time.sleep):
    for char in text.lower():
        key = "space" if char == " " else "period" if char == "." else char
        if len(key) > 1 and key not in ("space", "period") or key not in SCANCODES:
            raise NewGameError("cannot type: " + repr(char))
        sender.send(pid, key)
        sleep(0.05)


def console_command(sender, pid, text, *, sleep=time.sleep):
    """Type one console command (the console is already open) and press Enter."""
    type_text(sender, pid, text, sleep=sleep)
    sender.send(pid, "enter")
    sleep(1.0)


def console_save(sender, pid, slot=SAVE_SLOT, *, sleep=time.sleep):
    """Open the console, run `save <slot>`, close it. Only the dedicated slot is named."""
    if not re.fullmatch(r"[a-z0-9]+", slot):
        raise NewGameError("unsafe save slot: " + slot)
    sender.send(pid, "grave")
    sleep(1.0)
    console_command(sender, pid, "save " + slot, sleep=sleep)
    sleep(2.0)
    sender.send(pid, "grave")


def console_load(sender, pid, slot=SAVE_SLOT, *, sleep=time.sleep):
    if not re.fullmatch(r"[a-z0-9]+", slot):
        raise NewGameError("unsafe save slot: " + slot)
    sender.send(pid, "grave")
    sleep(1.0)
    console_command(sender, pid, "load " + slot, sleep=sleep)
    sender.send(pid, "grave")


def snapshot_saves(saves_dir):
    result = {}
    try:
        for path in Path(saves_dir).iterdir():
            if path.is_file():
                info = path.stat()
                result[path.name] = (info.st_size, info.st_mtime_ns)
    except OSError:
        pass
    return result


def owner_saves_untouched(before, after, slot=SAVE_SLOT):
    """Every file that existed before (outside the dedicated slot) keeps its size and mtime.
    Files created during the cycle (AP's own RequestSave) are not owner files; see new_cycle_saves."""
    mine = slot.lower() + "."
    return all(after.get(name) == value for name, value in before.items()
               if not name.lower().startswith(mine))


def new_cycle_saves(before, after, slot=SAVE_SLOT):
    """Files that appeared during the cycle, outside the dedicated slot."""
    mine = slot.lower() + "."
    return sorted(name for name in after if name not in before and not name.lower().startswith(mine))


def cosave_status(saves_dir, slot=SAVE_SLOT):
    """PASS only when the slot has a non-empty .ess and a non-empty .skse next to it."""
    ess = Path(saves_dir) / (slot + ".ess")
    skse = Path(saves_dir) / (slot + ".skse")
    try:
        ess_size = ess.stat().st_size if ess.is_file() else 0
        skse_size = skse.stat().st_size if skse.is_file() else None
    except OSError:
        return {"status": "FAIL", "reason": "SAVE_UNREADABLE"}
    if not ess_size:
        return {"status": "FAIL", "reason": "ESS_MISSING_OR_EMPTY"}
    if skse_size is None:
        return {"status": "FAIL", "reason": "COSAVE_MISSING"}
    if skse_size == 0:
        return {"status": "FAIL", "reason": "COSAVE_ZERO_BYTES"}
    return {"status": "PASS", "reason": "COSAVE_OK", "ess_bytes": ess_size, "skse_bytes": skse_size}


def cosave_log_gate(log_text):
    """SKSE co-save/serialization log gate. E4's skse_cosave_problems missing = UNVERIFIED."""
    try:
        from modops_loggates import skse_cosave_problems
    except ImportError:
        return {"status": "UNVERIFIED", "reason": "SKSE_COSAVE_GATE_UNAVAILABLE", "problems": []}
    problems = [str(p) for p in skse_cosave_problems(log_text)]
    return {"status": "FAIL" if problems else "PASS", "reason": "COSAVE_LOG", "problems": problems}


# ---- resolve the AP references at runtime -------------------------------------------

def runtime_formid(load_order, plugin, local, is_light=False):
    """Runtime FormID of `local` (low 24 bits) from `plugin`; load_order is active names in order,
    is_light(name) tells ESL-flagged plugins (they take FE slots, 12-bit object ids)."""
    names = [str(n) for n in load_order]
    folded = [n.casefold() for n in names]
    if plugin.casefold() not in folded:
        raise NewGameError(plugin + " is not in the load order")
    light = is_light if callable(is_light) else (lambda _name: bool(is_light))
    if light(plugin):
        slot = sum(1 for n in names[:folded.index(plugin.casefold())] if light(n))
        return "FE%03X%03X" % (slot, local & 0xFFF)
    slot = sum(1 for n in names[:folded.index(plugin.casefold())] if not light(n))
    if slot > 0xFD:
        raise NewGameError("plugin index out of range")
    return "%02X%06X" % (slot, local & 0xFFFFFF)


def resolve_ap_refs(plugin_path, load_order, *, is_light=False, plugin=AP_PLUGIN):
    """Find the menu activator and trigger references in the AP plugin.

    A script sits on a REFR (VMAD) or on its base record; REFRs of a scripted base count too.
    Returns {"menu": [runtime ids], "trigger": [runtime ids]}, raises NewGameError when absent."""
    import mmap
    from modops_conflicts import iter_records, iter_subrecords, read_tes4, COMPRESSED, PluginError
    from modops_plugincheck import _decompress
    path = Path(plugin_path)
    wanted = {"menu": AP_MENU_SCRIPT.encode(), "trigger": AP_TRIGGER_SCRIPT.encode()}
    direct = {"menu": set(), "trigger": set()}
    bases = {"menu": set(), "trigger": set()}
    refrs = []
    cells = {}          # REFR formid -> FULL of the CELL it follows (the start cell's name)
    cell_name = None
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            header = read_tes4(handle, size)
            own = len(header["masters"])
            with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                    if kind in (b"NAVM", b"NAVI") or formid >> 24 != own:
                        continue
                    raw = mm[pos + 24:end]
                    body = _decompress(raw) if flags & COMPRESSED else raw
                    base = None
                    vmad = b""
                    full = None
                    for tag, payload in iter_subrecords(body):
                        if tag == b"VMAD":
                            vmad = payload
                        elif tag == b"FULL" and kind == b"CELL":
                            full = payload.rstrip(b"\0").decode("cp1252", "replace")
                        elif tag == b"NAME" and kind == b"REFR" and len(payload) == 4:
                            base = int.from_bytes(payload, "little")
                    if kind == b"CELL":
                        cell_name = full
                    folded = vmad.lower()
                    for label, needle in wanted.items():
                        if vmad and len(needle).to_bytes(2, "little") + needle.lower() in folded:
                            (direct if kind == b"REFR" else bases)[label].add(formid)
                            if kind == b"REFR":
                                cells[formid] = cell_name
                    if kind == b"REFR" and base is not None:
                        refrs.append((formid, base))
                        cells.setdefault(formid, cell_name)
    except (OSError, ValueError, PluginError) as exc:
        raise NewGameError("cannot read the AP plugin: " + type(exc).__name__) from exc
    result = {}
    names = set()
    for label in wanted:
        found = set(direct[label]) | {f for f, base in refrs if base in bases[label]}
        if not found:
            raise NewGameError("AP %s reference not found in the plugin" % label)
        result[label] = [runtime_formid(load_order, plugin, f & 0xFFFFFF, is_light)
                         for f in sorted(found)]
        names |= {cells.get(f) for f in found if cells.get(f)}
    result["start_cells"] = sorted(names)   # FULL of the CELLs holding the menu and trigger
    return result


# ---- landing proof from the saved .ess ----------------------------------------------

START_MARKERS = ("alternate perspective", "ap start", "apstart", "start cell")


def save_header(path):
    """(player, level, location, date) of an SSE save header; raises on a bad file."""
    from modops_saverefs import Cursor, SAVE_MAGIC, SaveFormatError
    with Path(path).open("rb") as handle:
        if handle.read(len(SAVE_MAGIC)) != SAVE_MAGIC:
            raise SaveFormatError("invalid TESV_SAVEGAME magic")
        size = struct.unpack("<I", handle.read(4))[0]
        cursor = Cursor(handle.read(size))
    cursor.number("<I")
    cursor.number("<I")
    player = cursor.wstring(header=True)
    level = cursor.number("<I")
    location = cursor.wstring(header=True)
    date = cursor.wstring(header=True)
    return {"player": player, "level": level, "location": location, "date": date}


def landing_from_ess(path, active, *, markers=START_MARKERS, plugin=AP_PLUGIN, exact=()):
    """PASS: real location, AP in the plugin table, table inside the active set.
    FAIL: the save needs a plugin that is not active (missing master).
    UNVERIFIED: unreadable save, AP absent, empty or AP start-cell location."""
    from modops_saverefs import save_details
    try:
        header = save_header(path)
    except (OSError, ValueError, ImportError, struct.error):
        return {"status": "UNVERIFIED", "reason": "ESS_UNREADABLE"}
    detail = save_details(path)
    if not detail.get("verified"):
        return {"status": "UNVERIFIED", "reason": "ESS_PLUGIN_TABLE_UNREADABLE", **header}
    table = detail["full"] + detail["light"]
    active_folded = {str(n).casefold() for n in active}
    missing = [p for p in table if p.casefold() not in active_folded]
    result = {**header, "plugins": len(table), "missing_masters": missing}
    if missing:
        return {**result, "status": "FAIL", "reason": "MISSING_MASTERS"}
    if plugin.casefold() not in {p.casefold() for p in table}:
        return {**result, "status": "UNVERIFIED", "reason": "AP_NOT_IN_PLUGIN_TABLE"}
    location = header["location"].strip()
    folded = location.casefold()
    # The live AP start cell (APStartCell, APKawoosh) is named "???": all-question-mark names count.
    if (not location or set(location) <= {"?"} or folded in {str(m).casefold() for m in exact}
            or any(m in folded for m in markers)):
        return {**result, "status": "UNVERIFIED", "reason": "STILL_IN_START_CELL"}
    return {**result, "status": "PASS", "reason": "LANDED"}


def prove_landing(sender, pid, *, saves_dir, active, deadline, sleep=time.sleep, now=time.monotonic,
                  slot=SAVE_SLOT, newer_than_ns=0, markers=START_MARKERS, interval=10, exact=()):
    """Save to the slot and read it back; poll until PASS, FAIL or the deadline.
    A save older than newer_than_ns is not this session's save."""
    ess = Path(saves_dir) / (slot + ".ess")
    result = {"status": "UNVERIFIED", "reason": "NO_SAVE_BEFORE_DEADLINE"}
    while True:
        console_save(sender, pid, slot, sleep=sleep)
        sleep(2.0)
        try:
            fresh = ess.stat().st_mtime_ns > newer_than_ns
        except OSError:
            fresh = False
        if fresh:
            result = landing_from_ess(ess, active, markers=markers, exact=exact)
            if result["status"] in ("PASS", "FAIL"):
                return result
        if now() >= deadline:
            return result
        sleep(interval)


def drive_ap(sender, pid, refs, *, choice_keys=("enter",), judge=None, sleep=time.sleep):
    """Console activation of the AP menu object, the menu choice, then the trigger.

    `judge` (optional) receives the stage name after the menu opens ("menu") and may veto by
    returning False: the model judges the screenshot (owner rule), never a blind order."""
    menu, trigger = refs["menu"][0], refs["trigger"][0]
    sender.send(pid, "grave")
    sleep(1.0)
    console_command(sender, pid, "prid " + menu, sleep=sleep)
    console_command(sender, pid, "activate player", sleep=sleep)
    sender.send(pid, "grave")
    sleep(3.0)
    if judge is not None and judge("menu") is False:
        raise NewGameError("AP menu was not shown")
    for key in choice_keys:
        sender.send(pid, key)
        sleep(1.0)
    sleep(2.0)
    sender.send(pid, "grave")
    sleep(1.0)
    console_command(sender, pid, "player.moveto " + trigger, sleep=sleep)
    sender.send(pid, "grave")


def run_ap_cycle(spec, *, saves_dir, active, refs, launch, close, sender, read_skse_log,
                 judge=None, sleep=time.sleep, now=time.monotonic, slot=SAVE_SLOT):
    """VERIFY-stage cycle. launch() -> pid (autosaves off via ini_overrides, saves backed up by
    the caller), close(pid) ends that game; every launched game is closed in a finally.
    Owner saves that existed before are only compared; files created during the cycle (AP's
    own RequestSave) belong to the test character and are removed with their .skse."""
    markers = tuple(spec.get("start_location_markers") or START_MARKERS)
    exact = tuple(refs.get("start_cells") or ())
    evidence = {"status": "UNVERIFIED", "steps": []}
    saves = Path(saves_dir)
    for suffix in (".ess", ".skse"):          # stale dedicated slot only
        try:
            (saves / (slot + suffix)).unlink()
        except OSError:
            pass
    before = snapshot_saves(saves)
    budget = int(spec.get("timeout_seconds", 900))
    open_pids = []

    def start():
        pid = launch()
        open_pids.append(pid)
        return pid

    def shut(pid):
        if pid in open_pids:
            open_pids.remove(pid)
            close(pid)

    try:
        pid = start()
        for step in resolve_steps({"steps": MENU_STEPS}, saves_dir=saves):
            if "wait" in step:
                sleep(float(step["wait"]))
            if "key" in step:
                for index in range(int(step.get("repeat", 1))):
                    sender.send(pid, step["key"])
                    if step.get("wait_between") and index + 1 < int(step.get("repeat", 1)):
                        sleep(float(step["wait_between"]))
        sleep(float(spec.get("ap_start_wait", 30)))
        drive_ap(sender, pid, refs, judge=judge, sleep=sleep)
        evidence["steps"].append("ap_driven")
        first = prove_landing(sender, pid, saves_dir=saves, active=active, deadline=now() + budget,
                              sleep=sleep, now=now, slot=slot, markers=markers, exact=exact)
        evidence["landing"] = first
        evidence["cosave"] = cosave_status(saves, slot)
        shut(pid)
        if first["status"] != "PASS" or evidence["cosave"]["status"] != "PASS":
            evidence["status"] = "FAIL" if "FAIL" in (first["status"], evidence["cosave"]["status"]) else "UNVERIFIED"
            return _finish(evidence, saves, before, slot)
        stamp = (saves / (slot + ".ess")).stat().st_mtime_ns
        pid = start()
        sleep(6.0)
        console_load(sender, pid, slot, sleep=sleep)
        sleep(float(spec.get("load_wait", 45)))
        second = prove_landing(sender, pid, saves_dir=saves, active=active, deadline=now() + budget,
                               sleep=sleep, now=now, slot=slot, newer_than_ns=stamp, markers=markers,
                               exact=exact)
        evidence["reload"] = second
        evidence["reload_cosave"] = cosave_status(saves, slot)
        evidence["cosave_log"] = cosave_log_gate(read_skse_log())
        shut(pid)
        statuses = [second["status"], evidence["reload_cosave"]["status"], evidence["cosave_log"]["status"]]
        evidence["status"] = ("FAIL" if "FAIL" in statuses else
                              "UNVERIFIED" if "UNVERIFIED" in statuses else "PASS")
    except Exception as exc:  # any error is a FAIL row; the game is still closed below
        evidence.update(status="FAIL", error=type(exc).__name__ + ": " + str(exc))
    finally:
        for pid in list(open_pids):
            try:
                shut(pid)
            except Exception as exc:
                evidence.setdefault("close_errors", []).append(type(exc).__name__ + ": " + str(exc))
                evidence["status"] = "FAIL"
    return _finish(evidence, saves, before, slot)


def _finish(evidence, saves, before, slot):
    after = snapshot_saves(saves)
    untouched = owner_saves_untouched(before, after, slot)
    evidence["owner_saves_untouched"] = untouched
    created = new_cycle_saves(before, after, slot)
    evidence["cycle_saves"] = created
    for name in created:                    # the test character's saves, with their co-saves
        stem = name.rsplit(".", 1)[0]
        for suffix in (".ess", ".skse"):
            try:
                (saves / (stem + suffix)).unlink()
            except OSError:
                pass
    if not untouched:
        evidence["status"] = "FAIL"
    return evidence
