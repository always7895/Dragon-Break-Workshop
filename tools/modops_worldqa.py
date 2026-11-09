"""In-world QA for the soak: enter a disposable world, walk, idle, and name the mod behind a crash.

The soak (modops_stability.live_soak_probe) stops at the main menu, so CTDs that only happen once a
cell is loaded and the player moves are never tested. live_world_probe launches Skyrim once more
through MO2, waits for SKSE kDataLoaded, enters Riverwood without touching any save (sStartingConsoleCommand
`coc riverwood` in a temporary profile ini override, or the keyboard console as the fallback), walks
and turns with a foreground-guarded input sender, then idles. Every check looks at the owned process,
the Win32 DLL dialogs and new Crash Logger logs. A crash log is mapped to the MO2 mod that provides the
faulting DLL/plugin by the modlist.txt winner rule.

World evidence is the Papyrus.0.log pair "VM is freezing..." then "VM is thawing..." written after this
launch. Whether `coc` from the main menu writes that pair is uncalibrated (WORLD_SIGNAL_CALIBRATED), so
until one supervised live run proves it a run that reaches the signal and survives ends UNVERIFIED,
never PASS.

Result status: PASS | CRASH | UNVERIFIED. CRASH only for PROCESS_EXIT, NEW_CRASH_LOG, DLL_DIALOG.

Standard library only (ctypes on Windows). Input is only ever sent while the foreground window already
belongs to the Skyrim process this module launched (Skyrim is never activated); otherwise nothing is sent.
"""
from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

# ---- scenario -------------------------------------------------------------------------------

SCENARIO_CELL = "riverwood"
STARTUP_COMMAND = f"coc {SCENARIO_CELL}"
# False until one supervised live run shows that `coc` from the main menu writes the Papyrus
# freezing/thawing pair and that the walk then runs in a loaded cell. While False, no run is PASS.
# Flip rule (read modops-world.json of that run): the pair's own Papyrus timestamps
# (evidence.papyrus.events[].line_t, seconds since launch) fall after the `data_loaded` timeline
# entry; walk.status == "DONE" with evidence.foreground showing Skyrim during the walk; and the
# `arrival` screenshot shows Riverwood.
WORLD_SIGNAL_CALIBRATED = False
WORLD_TIMEOUT = 300      # seconds from main-menu settle to the world signal
WORLD_SETTLE = 20        # seconds after the signal before the walk; calibrate with the live run above
WALK_SECONDS = 120       # nominal: the sum of the planned action durations
IDLE_SECONDS = 60
# My Minimalistic AutoSave Mod (and its 10 Minute Addon, both enabled in the catalogue) saves from a
# Papyrus timer that bSaveOn*/fAutosaveEveryXMins do not control. Keep the time in the world
# (WORLD_SETTLE + WALK_SECONDS + IDLE_SECONDS, plus the load) well under 10 minutes so no QA save is
# written. [INFERENCE] the mod's timer starts when the world loads.
CHECK_EVERY = 3          # seconds between health checks while waiting
SAMPLE_EVERY = 15        # seconds between CPU / log-size calibration samples while waiting
DUMP_WAIT = 20           # seconds to wait for the Crash Logger thread dump after its hotkey
HOLD_SLICE_MS = 100      # a held key re-checks the foreground guard at least this often
# A main-menu stall is never retried: the same mods stall the same menu in console mode.
RETRY_REASONS = {"WORLD_TIMEOUT"}
CRASH_REASONS = {"PROCESS_EXIT", "NEW_CRASH_LOG", "DLL_DIALOG"}
STUDIO_ROOT = Path("D:/AI_Projects/_studio")
REVIEW_CRITERION = ("The screenshot shows a normally rendered Skyrim 3D scene (terrain, sky and objects "
                    "visible) with no black screen, no error dialog and no missing white or purple textures")
FREEZING = b"VM is freezing..."
THAWING = b"VM is thawing..."
DRIVER_ERRORS = (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired)


# ---- profile ini override ------------------------------------------------------------------

BACKUP_SUFFIX = ".modops-worldqa"
ABSENT_SUFFIX = ".modops-worldqa-absent"
PROFILE_INIS = ("Skyrim.ini", "SkyrimPrefs.ini")
# MO2 with LocalSaves=true writes [General] sLocalSavePath into the profile's Skyrimcustom.ini at every
# launch (modorganizer-game_gamebryo gamebryolocalsavegames.cpp, game_skyrimse gameskyrimse.cpp:121), and
# Skyrimcustom.ini outranks Skyrim.ini, so a Skyrim.ini sLocalSavePath override cannot work. Saves already
# live in <profile>/saves; the QA launch only switches the engine autosaves off (the autosave mod is
# covered by the timing note above).
AUTOSAVE_OFF = {("MAIN", "bSaveOnPause"): "0", ("MAIN", "bSaveOnTravel"): "0",
                ("MAIN", "bSaveOnWait"): "0", ("MAIN", "bSaveOnRest"): "0",
                ("SaveGame", "fAutosaveEveryXMins"): "9999"}


def _sidecars(path: Path):
    return Path(f"{path}{BACKUP_SUFFIX}"), Path(f"{path}{ABSENT_SUFFIX}")


def restore_stale(path):
    """Undo an override that a killed run left behind; True if something was restored."""
    path = Path(path)
    backup, absent = _sidecars(path)
    if backup.is_file():
        path.write_bytes(backup.read_bytes())
        backup.unlink()
        return True
    if absent.is_file():
        path.unlink(missing_ok=True)
        absent.unlink()
        return True
    return False


def restore_stale_overrides(profile_dir):
    """restore_stale for every profile ini this module overrides (call before any normal launch)."""
    return [name for name in PROFILE_INIS if restore_stale(Path(profile_dir) / name)]


class RestoreFailed(OSError):
    """An ini override could not be undone: the profile is in an unknown state, so go must stop."""


class ProfileIni:
    """Apply ini settings for the QA launch only; restore the original bytes (or absence) on exit.

    The original is also kept next to the ini (`<name>.modops-worldqa`, or `-absent` when there was
    none) until the restore completes, so a hard kill is repaired by the next restore_stale. A write
    that fails while applying is rolled back at once; if the rollback fails too, RestoreFailed."""

    def __init__(self, path: Path, settings: dict):
        self.path, self.settings = Path(path), settings
        self.original = None
        self.applied = False

    def __enter__(self):
        from modops_stability import _section_values
        try:
            restore_stale(self.path)
        except OSError as exc:
            raise RestoreFailed(f"{self.path}: stale override not restored: {exc}") from exc
        self.original = self.path.read_bytes() if self.path.is_file() else None
        text = self.original.decode("utf-8-sig") if self.original is not None else ""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        backup, absent = _sidecars(self.path)
        staging = Path(f"{backup}.tmp")
        try:
            if self.original is None:
                absent.write_bytes(b"")
            else:
                staging.write_bytes(self.original)
                os.replace(staging, backup)  # a partial copy never carries the backup's name
            self.applied = True
            self.path.write_bytes(_section_values(text, self.settings).encode("utf-8"))
        except BaseException:
            self.applied = False
            try:
                staging.unlink(missing_ok=True)
                restore_stale(self.path)
            except OSError as exc:
                raise RestoreFailed(f"{self.path}: rollback failed: {exc}") from exc
            raise
        return self

    def __exit__(self, *_exc):
        if not self.applied:
            return False
        restore_stale(self.path)
        self.applied = False
        return False


def ini_overrides(mode):
    """{ini file name: settings} for one QA launch. Console mode never types in the ini."""
    skyrim = {("Papyrus", "bEnableLogging"): "1"}
    if mode == "ini":
        skyrim[("General", "sStartingConsoleCommand")] = STARTUP_COMMAND
    return {"Skyrim.ini": skyrim, "SkyrimPrefs.ini": dict(AUTOSAVE_OFF)}


# ---- guarded input --------------------------------------------------------------------------

class ForegroundLost(Exception):
    """Skyrim is not the foreground window: nothing was sent."""


class ImeActive(Exception):
    """The foreground keyboard layout is not English: typed commands could be garbled."""


SCAN = {"Enter": 0x1C, "W": 0x11, "LShift": 0x2A, "Console": 0x29, "LCtrl": 0x1D, "F12": 0x58}
# US-layout scan code and whether Shift is needed, for typing console commands.
TYPE_SCAN = {**{c: (s, False) for c, s in zip("1234567890", range(0x02, 0x0C))},
             **{c: (s, False) for c, s in zip("qwertyuiop", range(0x10, 0x1A))},
             **{c: (s, False) for c, s in zip("asdfghjkl", range(0x1E, 0x27))},
             **{c: (s, False) for c, s in zip("zxcvbnm", range(0x2C, 0x33))},
             " ": (0x39, False)}
LANG_ENGLISH = 0x09  # primary language id; 0x0409, 0x0809, 0x0C09 ... all share it


def _foreground_pid():
    """PID owning the current foreground window, or None."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    owner = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    return owner.value or None


def _foreground_layout():
    """Keyboard layout language id (low word of the HKL) of the foreground window's thread, or None."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetKeyboardLayout.argtypes = (wintypes.DWORD,)
    user32.GetKeyboardLayout.restype = ctypes.c_void_p
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    thread = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wintypes.DWORD()))
    hkl = user32.GetKeyboardLayout(thread)
    return (hkl or 0) & 0xFFFF or None


def _input_types():
    """INPUT structure for SendInput (built once, Windows only)."""
    global _INPUT_TYPES
    if _INPUT_TYPES is None:
        from ctypes import wintypes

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
        _INPUT_TYPES = (INPUT, KEYBDINPUT, MOUSEINPUT)
    return _INPUT_TYPES


_INPUT_TYPES = None


def _send_scan(code, up):
    """One hardware scan-code event; Skyrim reads DirectInput. Codes above 0x7F are extended."""
    INPUT, KEYBDINPUT, _ = _input_types()
    flags = 0x8 | (0x1 if code > 0x7F else 0) | (0x2 if up else 0)
    inp = INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, flags, 0, 0))
    ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _send_mouse(dx, dy):
    INPUT, _, MOUSEINPUT = _input_types()
    inp = INPUT(type=0, mi=MOUSEINPUT(dx, dy, 0, 0x1, 0, 0))
    ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


class InputSender:
    """Keyboard/mouse input for exactly one Skyrim PID.

    Every key press and mouse move first checks that the foreground window belongs to that PID
    and raises ForegroundLost without sending anything otherwise (the owner may be using the
    desktop). A held key re-checks every HOLD_SLICE_MS and is released as soon as focus is lost;
    every press is released in a finally, so a key never stays down (also on Ctrl+C)."""

    def __init__(self, pid, *, foreground_pid=None, foreground_layout=None, send_scan=None,
                 send_mouse=None, sleep=None):
        self.pid = pid
        self._foreground_pid = foreground_pid or _foreground_pid
        self._foreground_layout = foreground_layout or _foreground_layout
        self._send_scan = send_scan or _send_scan
        self._send_mouse = send_mouse or _send_mouse
        self._sleep = sleep or time.sleep
        self.refused = 0
        self.sent = 0

    def guard(self):
        if self._foreground_pid() != self.pid:
            self.refused += 1
            raise ForegroundLost(f"foreground window is not Skyrim PID {self.pid}")

    def check_ime(self):
        """Typing is only attempted under an English keyboard layout (an IME would garble it)."""
        layout = self._foreground_layout()
        if layout is None or layout & 0xFF != LANG_ENGLISH:
            raise ImeActive(f"keyboard layout {layout if layout is None else hex(layout)} is not English")

    def _up(self, code):
        self._send_scan(code, True)

    def _hold(self, ms):
        remaining = ms
        while remaining > 0:
            step = min(HOLD_SLICE_MS, remaining)
            self._sleep(step / 1000)
            remaining -= step
            self.guard()

    def _release(self, codes):
        """Release every key even when one release raises (Ctrl+C); the first error is re-raised."""
        error = None
        for code in reversed(codes):
            try:
                self._up(code)
            except BaseException as exc:
                error = error or exc
        if error:
            raise error

    def _press(self, codes, hold_ms):
        pressed = []
        try:
            for code in codes:
                self.guard()
                pressed.append(code)  # recorded before the send: releasing an unpressed key is harmless
                self._send_scan(code, False)
                self.sent += 1
            self._hold(hold_ms)
        finally:
            self._release(pressed)

    def key(self, name, hold_ms=80):
        self._press([SCAN[name]], hold_ms)

    def chord(self, names, hold_ms):
        self._press([SCAN[n] for n in names], hold_ms)

    def mouse(self, dx, dy, steps=10):
        for _ in range(steps):
            self.guard()
            self._send_mouse(dx // steps, dy // steps)
            self.sent += 1
            self._sleep(0.01)

    def type_text(self, text):
        keys = [TYPE_SCAN[ch] for ch in text.lower()]  # an untypeable character fails before any key is sent
        for code, shift in keys:
            self._press(([SCAN["LShift"]] if shift else []) + [code], 30)
            self._sleep(0.03)

    def console(self, commands):
        """Open the ~ console, type and enter each command. The console is not closed again: `coc`
        closes it itself, and a second ~ could reopen it over the load screen and swallow the walk.
        Refuses before any key when Skyrim is not foreground or the layout is not English."""
        self.guard()
        self.check_ime()
        self.key("Console")
        self._sleep(0.5)
        for command in commands:
            self.type_text(command)
            self._sleep(0.1)
            self.key("Enter")
            self._sleep(0.6)


# ---- crash log -> mod -----------------------------------------------------------------------
# Format source: CrashLoggerSSE v1.27.0 (the installed version).
#   Analysis.cpp:509   "CALL STACK ([P]robable / [S]tack scan):"; frame format at Analysis.cpp:545-547,
#                      rows printed at :549-558 as "\t[{idx}][{P|S|?}] 0x{:012X} {module name right-aligned}{frame_info}"
#   Analysis.cpp:478   "RECONSTRUCTED CALL STACK (STACK SCAN):" (rows without a tag, stack scan only)
#   CrashHandler.cpp:289  "PROBABLE CALL STACK:" and :1691-1693 "CALL STACK (HYBRID):" +
#                      "\tFAILED TO READ TIB" followed by it when the TIB cannot be read
#   CrashHandler.cpp:1002-1020  "PLUGINS:" rows "\t[{:>02X}]{5 spaces}{name}" and "\t[FE:{:>03X}] {name}"
#                      (an explicit fmt alignment overrides the 0 flag: real rows are "[ 0]" and "[FE:  1]")
#   Introspection.cpp:2811-2817  root object header " {name} [{FormID}] ({File})"; :2829-2830 removes the
#                      root FormID/File fields; nested fields print as "\n\t\t{key}: {value}" (:2855) with
#                      keys "\tFile" (value quoted, :141-144) and "\tFormID" (value 0x{:08X}, :214-224);
#                      :3161 "(FormID 0x{:X} -> ...)" is unpadded.

_HEADING = re.compile(r"^\S.*:\s*$")
_FRAME = re.compile(r"^\s*\[\s*\d+\s*\](?:\[([PS?])\])?\s+0x[0-9A-Fa-f]+\s+(.*)$")
_STACK_MODULE = re.compile(r"([A-Za-z0-9_.\-]+\.(?:dll|exe))\+", re.I)
_PLUGIN_LIGHT = re.compile(r"^\s*\[\s*FE\s*:?\s*([0-9A-Fa-f]{1,3})\s*\]\s+(.+?\.(?:esp|esm|esl))\b", re.I)
_PLUGIN_FULL = re.compile(r"^\s*\[\s*([0-9A-Fa-f]{1,2})\s*\]\s+(.+?\.(?:esp|esm|esl))\b", re.I)
_OBJECT_HEADER = re.compile(r'\[0x([0-9A-Fa-f]{1,8})\]\s+\("([^"]+\.(?:esp|esm|esl))"\)', re.I)
_FILE_FIELD = re.compile(r'\bFile:\s*"([^"\n]+?\.(?:esp|esm|esl))"', re.I)
_FORMID = re.compile(r"\bForm ?ID:?\s*0x([0-9A-Fa-f]{1,8})\b", re.I)
_TABLES = {"PLUGINS", "MODULES", "SKSE PLUGINS", "SYSTEM SPECS"}


def _sections(text):
    """[(heading, rows)] for every unindented line ending with ':' (rows are tab-indented)."""
    sections = []
    for line in text.splitlines():
        if _HEADING.match(line):
            sections.append((line.strip().rstrip(":").strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def parse_crash_log(text):
    """Probable DLLs (call-stack order, [P] frames first), plugin names and resolved form ids.

    `stack_sources` maps each DLL to "P" (probable frame) or "S" (stack-scan frame only). A crash
    log is evidence, not proof: the first stack module is only the probable culprit."""
    sections = _sections(text)
    stacks = [(name, rows) for name, rows in sections if "CALL STACK" in name.upper()]
    plugin_rows = [row for name, rows in sections if name.upper() == "PLUGINS" for row in rows]
    dump_rows = [row for name, rows in sections
                 if name.upper() not in _TABLES and "CALL STACK" not in name.upper() for row in rows]
    sources = {}
    for name, rows in stacks:
        default = "S" if "RECONSTRUCTED" in name.upper() else "P"
        for row in rows:
            frame = _FRAME.match(row)
            module = _STACK_MODULE.search(frame.group(2)) if frame else None
            if module:
                tag = "S" if (frame.group(1) or default) != "P" else "P"
                key = next((k for k in sources if k.casefold() == module.group(1).casefold()), module.group(1))
                if sources.get(key) != "P":
                    sources[key] = tag
    order = {name: i for i, name in enumerate(sources)}
    stack_modules = sorted(sources, key=lambda name: (sources[name] != "P", order[name]))
    full, light = {}, {}
    for row in plugin_rows:
        match = _PLUGIN_LIGHT.match(row)
        if match:
            light[int(match.group(1), 16)] = match.group(2).strip()
            continue
        match = _PLUGIN_FULL.match(row)
        if match:
            full[int(match.group(1), 16)] = match.group(2).strip()
    plugins, formids = [], []

    def add_plugin(name):
        if name.casefold() not in {p.casefold() for p in plugins}:
            plugins.append(name)

    def add_formid(value, plugin):
        entry = {"formid": f"{value:08X}", "plugin": plugin}
        if entry not in formids:
            formids.append(entry)
        if plugin:
            add_plugin(plugin)

    for row in dump_rows:
        for raw, plugin in _OBJECT_HEADER.findall(row):
            add_formid(int(raw, 16), plugin.strip())
        for name in _FILE_FIELD.findall(row):
            add_plugin(name.strip())
        for raw in _FORMID.findall(row):
            value = int(raw, 16)
            plugin = light.get((value >> 12) & 0xFFF) if value >> 24 == 0xFE else full.get(value >> 24)
            add_formid(value, plugin)
    return {"stack_modules": stack_modules, "stack_sources": sources, "plugins": plugins, "formids": formids}


def _listing(folder, suffixes):
    try:
        return {p.name.casefold() for p in Path(folder).iterdir()
                if p.is_file() and p.name.casefold().endswith(suffixes)}
    except OSError:
        return set()


class ModIndex:
    """File name -> providing MO2 mod by the modlist.txt winner rule.

    modlist.txt lists highest priority first, so the first '+' line that provides the file wins;
    MO2's overwrite folder outranks every mod. Names are matched case-insensitively. A DLL counts
    only as SKSE/Plugins/<name>.dll (an unloaded optional/ or fomod/ copy never wins); plugins and
    .exe files only at the mod root."""

    def __init__(self, ctx):
        from modops_conflicts import profile_mods
        self.ctx = ctx
        self.order = ["overwrite"] + [n for n, enabled in profile_mods(ctx.profile_dir) if enabled]
        self._files = {}

    def _folder(self, mod):
        return Path(self.ctx.mo2) / (mod if mod == "overwrite" else Path("mods") / mod)

    def _names(self, mod):
        if mod not in self._files:
            folder = self._folder(mod)
            self._files[mod] = (_listing(folder / "SKSE" / "Plugins", (".dll",)),
                                _listing(folder, (".esp", ".esm", ".esl", ".exe")))
        return self._files[mod]

    def winner(self, filename):
        key = filename.casefold()
        for mod in self.order:
            dlls, root = self._names(mod)
            if key in (dlls if key.endswith(".dll") else root):
                return mod
        return None


def map_crash_to_mods(ctx, text):
    """parse_crash_log + winner mapping. `probable_mod` is the first call-stack DLL ([P] frames before
    [S] stack-scan frames; `stack_source` says which) that an enabled MO2 mod provides (system DLLs
    and SkyrimSE.exe map to nothing), else the mod of the first plugin named by a form id, else of
    the first plugin named in the log."""
    parsed = parse_crash_log(text)
    index = ModIndex(ctx)
    modules = {dll: index.winner(dll) for dll in parsed["stack_modules"]}
    plugins = {p: index.winner(p) for p in parsed["plugins"]}
    probable, via, source = None, None, None
    for dll, mod in modules.items():
        if mod:
            probable, via, source = mod, f"dll:{dll}", parsed["stack_sources"][dll]
            break
    if probable is None:
        for entry in parsed["formids"]:
            mod = plugins.get(entry["plugin"]) if entry["plugin"] else None
            if mod:
                probable, via = mod, f"formid:{entry['formid']}:{entry['plugin']}"
                break
    if probable is None:
        for plugin, mod in plugins.items():
            if mod:
                probable, via = mod, f"plugin:{plugin}"
                break
    return {"probable_mod": probable, "via": via, "stack_source": source, "modules": modules,
            "plugins": plugins, "formids": parsed["formids"]}


def crash_mod_report(ctx, crash):
    """Add the mod mapping to a stability.latest_crash dict (or None)."""
    if not crash:
        return None
    try:
        text = Path(crash["log"]).read_text(encoding="utf-8", errors="replace")
        return dict(crash, mapping=map_crash_to_mods(ctx, text))
    except (OSError, ValueError) as exc:
        return dict(crash, mapping={"error": str(exc), "probable_mod": None})


# ---- world evidence -------------------------------------------------------------------------

_PAPYRUS_STAMP = re.compile(rb"^\[(\d{2}/\d{2}/\d{4} - \d{2}:\d{2}:\d{2}[AP]M)\]")


def _line_epoch(raw):
    """Epoch seconds of a Papyrus log line's own '[MM/DD/YYYY - hh:mm:ssAM]' stamp (local time), or None."""
    match = _PAPYRUS_STAMP.match(raw.lstrip())
    if not match:
        return None
    try:
        return dt.datetime.strptime(match.group(1).decode("ascii"), "%m/%d/%Y - %I:%M:%S%p").timestamp()
    except ValueError:
        return None


class SignalWatch:
    """Incremental reader of this launch's Papyrus.0.log (written after `since`): done once a
    "VM is freezing..." line is followed by a "VM is thawing..." line. The VM freezes for a load screen
    and thaws when it ends. Needs [Papyrus] bEnableLogging=1; a main-menu-only launch writes neither.
    Log directory: <My Games>/Skyrim Special Edition/Logs/Script (ctx.ini). Only the bytes appended
    since the previous poll are read and only complete lines are examined. Every freezing/thawing line
    seen is kept as calibration evidence: `t` is when it was polled, `line_t` the line's own Papyrus
    timestamp as seconds since launch (1 s resolution; None when the line has no stamp). The watch is
    created as soon as the Skyrim PID is known and polled from the main menu on, so a pair written
    before kDataLoaded is recorded with its true time."""

    EVENT_CAP = 40

    def __init__(self, ctx, since):
        self.log = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log"
        self.since = since
        self.offset, self.pending = 0, b""
        self.frozen = self.done = False
        self.mtime = None
        self.events = []

    def poll(self):
        try:
            stat = self.log.stat()
            if stat.st_mtime < self.since:
                return False  # a previous launch's log
            self.mtime = stat.st_mtime
            if stat.st_size < self.offset:  # rotated or truncated: start over
                self.offset, self.pending, self.frozen = 0, b"", False
            with self.log.open("rb") as f:
                f.seek(self.offset)
                data = f.read()
        except OSError:
            return self.done
        self.offset += len(data)
        *lines, self.pending = (self.pending + data).split(b"\n")
        for raw in lines:
            if FREEZING in raw:
                kind, self.frozen = "freezing", True
            elif THAWING in raw:
                kind = "thawing"
                self.done = self.done or self.frozen
            else:
                continue
            if len(self.events) < self.EVENT_CAP:
                stamp = _line_epoch(raw)
                self.events.append({"t": round(time.time() - self.since, 1), "marker": kind,
                                    "line_t": None if stamp is None else round(stamp - self.since, 1),
                                    "line": raw.decode("utf-8", "replace").strip()})
        return self.done

    def evidence(self):
        return {"log": str(self.log), "done": self.done, "bytes_read": self.offset, "events": self.events,
                "log_mtime_t": None if self.mtime is None else round(self.mtime - self.since, 1)}


def calibration_sample(ctx, st, pid, launched):
    """Secondary signals, recorded for calibration only: seconds since launch, process CPU seconds
    and skse64.log size. They never decide a result."""
    try:
        skse_bytes = (Path(ctx.ini) / "SKSE" / "skse64.log").stat().st_size
    except OSError:
        skse_bytes = None
    return {"t": round(time.time() - launched, 1), "cpu_s": st._process_cpu_seconds(pid),
            "skse_log_bytes": skse_bytes}


# ---- screenshot of the Skyrim window only ---------------------------------------------------

def encode_png(width, height, rgb):
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))


def _skyrim_hwnd(pid):
    """Largest visible top-level non-dialog window of exactly this PID."""
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    found = []

    @callback_type
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            rect = wintypes.RECT()
            if cls.value != "#32770" and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                found.append(((rect.right - rect.left) * (rect.bottom - rect.top), hwnd))
        return True
    user32.EnumWindows(visit, 0)
    return max(found)[1] if found else None


def _thread_dpi_aware():
    """Make only the calling (capture) thread report real pixels: no process-wide DPI change.
    PER_MONITOR_AWARE_V2 (-4); on Windows builds without the call the size may be DPI-scaled."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass


def _print_window(hwnd):
    """Render only this HWND into a memory DIB (PW_RENDERFULLCONTENT); never read a display DC."""
    from ctypes import wintypes

    class Header(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                    ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                    ("image_bytes", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG),
                    ("used", wintypes.DWORD), ("important", wintypes.DWORD)]

    class Info(ctypes.Structure):
        _fields_ = [("header", Header), ("colors", wintypes.DWORD * 3)]
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(Info), wintypes.UINT,
                                     ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi.CreateDIBSection.restype = wintypes.HBITMAP
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
    gdi.SelectObject.restype = wintypes.HANDLE
    gdi.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi.DeleteDC.argtypes = [wintypes.HDC]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise OSError("window rectangle unavailable")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    size = width * height * 4
    if width <= 0 or height <= 0 or size > 256 * 1024 * 1024:
        raise OSError("invalid or oversized window dimensions")
    info = Info()
    info.header = Header(size=ctypes.sizeof(Header), width=width, height=-height, planes=1, bits=32,
                         compression=0, image_bytes=size)
    dc = gdi.CreateCompatibleDC(None)
    bitmap = old = None
    try:
        bits = ctypes.c_void_p()
        bitmap = gdi.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not dc or not bitmap or not bits.value:
            raise OSError("no memory DIB")
        old = gdi.SelectObject(dc, bitmap)
        ctypes.memset(bits, 0, size)
        if not user32.PrintWindow(hwnd, dc, 2):
            raise OSError("PrintWindow failed")
        bgrx = ctypes.string_at(bits, size)
    finally:
        if old:
            gdi.SelectObject(dc, old)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if dc:
            gdi.DeleteDC(dc)
    rgb = bytearray(width * height * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgrx[2::4], bgrx[1::4], bgrx[0::4]
    return width, height, bytes(rgb)


def capture_window(pid, path, *, timeout=10):
    """PNG of the window of exactly `pid` (never the desktop or another window). A blank
    (single-colour) frame is reported, not published. Runs in a thread so a blocked GDI call
    cannot hang the QA run; a capture that outlives `timeout` is abandoned and never writes."""
    if os.name != "nt":
        return {"error": "screenshot requires Windows"}
    box, lock, abandoned = {}, threading.Lock(), []

    def work():
        try:
            _thread_dpi_aware()
            hwnd = _skyrim_hwnd(pid)
            if not hwnd:
                outcome = {"error": "no visible Skyrim window"}
            else:
                width, height, rgb = _print_window(hwnd)
                if all(rgb[c::3].count(rgb[c]) == width * height for c in range(3)):
                    outcome = {"error": "SCREENSHOT_BLANK"}
                else:
                    png = encode_png(width, height, rgb)
                    outcome = {"path": str(path), "size": [width, height]}
        except Exception as exc:
            outcome, png = {"error": f"capture failed: {exc}"}, None
        with lock:
            if abandoned:
                return
            if "path" in outcome:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_bytes(png)
            box.update(outcome)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout)
    with lock:
        if not box:
            abandoned.append(True)
            return {"error": "capture timed out"}
        return dict(box)


# ---- System One advisory --------------------------------------------------------------------

def _load_review_media():
    if str(STUDIO_ROOT) not in sys.path:
        sys.path.insert(0, str(STUDIO_ROOT))
    from studio.systemone_media import review_media
    return review_media


def advisory_review(png, *, reviewer=None, criterion=REVIEW_CRITERION):
    """System One label for one screenshot, recorded verbatim and never promoted to PASS.

    review_media (D:/AI_Projects/_studio/studio/systemone_media.py) raises when the local
    WeMM service is not ready; that and any import failure are recorded as SYSTEMONE_UNVERIFIED.
    This module never starts the service."""
    try:
        review = reviewer or _load_review_media()
        answer = review(str(png), criterion, frames=1)
    except Exception as exc:
        return {"label": "SYSTEMONE_UNVERIFIED", "advisory_only": True,
                "error": f"{type(exc).__name__}: {exc}"}
    label = answer.get("status") if isinstance(answer, dict) else None
    if not label or str(label).upper() == "PASS":
        return {"label": "SYSTEMONE_UNVERIFIED", "advisory_only": True,
                "error": f"no usable advisory label: {label!r}"}
    return {"label": label, "suggestion": answer.get("suggestion"),
            "probabilities": answer.get("probabilities"), "advisory_only": True,
            "requires_human_approval": True}


# ---- the probe ------------------------------------------------------------------------------

def _stability():
    import modops_stability
    return modops_stability


# (name, action, nominal seconds); the walk runs the plan until the nominal total reaches the request
WALK_PLAN = [("forward", lambda s: s.key("W", 2500), 2.5),
             ("turn-right", lambda s: s.mouse(400, 0), 0.1),
             ("forward-short", lambda s: s.key("W", 1500), 1.5),
             ("turn-left", lambda s: s.mouse(-250, 0), 0.1),
             ("forward", lambda s: s.key("W", 2000), 2.0),
             ("turn-right-wide", lambda s: s.mouse(900, 0), 0.1)]


def walk_phase(sender, seconds, check, *, stamp=None):
    """Walk and turn for `seconds` (nominal), calling `check` after every action. Only W is held:
    no modifier key, so the owner's physical keys cannot combine with an injected one.

    Returns {"seconds", "actions", "refused", "failure", "status", "log"}; refused=True means the
    foreground guard stopped input (nothing was sent for the refused action) and status is
    NOT_FOREGROUND. `log` has one {"t", "action"} per action (t from `stamp()`, when given)."""
    result = {"seconds": 0.0, "actions": 0, "refused": False, "failure": None, "status": "DONE", "log": []}
    elapsed = 0.0
    while elapsed < seconds and not (result["refused"] or result["failure"]):
        for name, act, cost in WALK_PLAN:
            if elapsed >= seconds:
                break
            entry = {"t": stamp() if stamp else None, "action": name}
            try:
                act(sender)
            except ForegroundLost:
                result["refused"] = True
                result["log"].append(dict(entry, refused=True))
                break
            elapsed += cost
            result["actions"] += 1
            result["log"].append(entry)
            result["failure"] = check()
            if result["failure"]:
                break
    result["seconds"] = round(elapsed, 1)
    if result["refused"]:
        result["status"] = "NOT_FOREGROUND"
    elif result["failure"]:
        result["status"] = "FAILED"
    return result


def stall_evidence(ctx, st, pid, since, *, sender=None):
    """Evidence for a main-menu stall, gathered without ever activating Skyrim: a ten-second CPU
    sample, a Crash Logger thread dump only if Skyrim is already the foreground window (the chord
    goes through the guarded InputSender, otherwise it is skipped and the reason recorded), a
    thread-info minidump when no thread dump arrived, the recent SKSE logs and the skse64.log tail."""
    skse_dir = Path(ctx.ini) / "SKSE"
    errors = []
    before = st._process_cpu_seconds(pid)
    time.sleep(10)
    after = st._process_cpu_seconds(pid)
    cpu = None
    if before is not None and after is not None:
        cpu = round(after - before, 2)
    else:
        errors.append(f"CPU sample unavailable for PID {pid}")
    sender = sender or InputSender(pid)
    sent = interrupted = False
    dump = skipped = None
    downs = sender.sent
    try:
        sender.guard()
        existing = st._thread_dump_files(ctx)
        sent_at = time.time()
        sender.chord(["LCtrl", "LShift", "F12"], 100)
        sent = True
    except ForegroundLost as exc:
        # Focus lost inside the hold: if any key-down went out, Crash Logger may still have seen the chord.
        interrupted = sender.sent > downs
        skipped = f"thread dump hotkey {'interrupted' if interrupted else 'skipped'}: {exc}"
    if sent or interrupted:
        deadline = time.monotonic() + DUMP_WAIT
        while dump is None:
            new = [p for p in st._thread_dump_files(ctx) - existing if p.stat().st_mtime > sent_at]
            if new:
                dump = str(max(new, key=lambda p: p.stat().st_mtime))
            elif time.monotonic() >= deadline:
                errors.append(f"no new Crash Logger thread dump within {DUMP_WAIT} seconds")
                break
            else:
                time.sleep(min(1, max(0, deadline - time.monotonic())))
    minidump = None if dump else st._write_minidump(ctx, pid)
    try:
        log = skse_dir / "skse64.log"
        tail = (log.read_text(encoding="utf-8", errors="replace").splitlines()[-4:]
                if log.stat().st_mtime >= since else [])
    except OSError:
        tail = []
    return {"cpu_seconds_in_10s": {str(pid): cpu} if cpu is not None else {}, "thread_dump_sent": sent,
            "thread_dump_interrupted": interrupted,
            "thread_dumps": [dump] if dump else [], "thread_dump_skipped": skipped,
            "errors": errors, "minidump": minidump, "skse_tail": tail,
            "recent_logs": st._recent_skse_logs(skse_dir, since)}


def _base_result(mode):
    return {"schema": "modops.worldqa.v3", "status": "UNVERIFIED", "crashed": False, "verified": False,
            "process_alive": False, "reason": None, "stage": "loading", "cell": SCENARIO_CELL,
            "mode": mode, "evidence": {}, "screenshots": [], "advisory": [], "crash": None}


def _run(ctx, st, res, *, mode, walk_seconds, idle_seconds, screenshots, run_dir):
    """The launch and the phases. Fills `res`; returns when done or on the first failure.

    res["evidence"] is the calibration record: launch time, a timeline (seconds since launch) of every
    phase, kDataLoaded, the Papyrus freezing/thawing lines, CPU / log-size samples, the walk actions
    and every change of the foreground state."""
    from modops import skyrim_running
    evidence = res["evidence"]

    def finish(reason, status=None, **extra):
        status = status or ("CRASH" if reason in CRASH_REASONS else "UNVERIFIED")
        res.update(status=status, crashed=status == "CRASH", verified=status == "PASS", reason=reason, **extra)
        return True

    try:
        original_pids = st.skyrim_pids()
    except DRIVER_ERRORS as exc:
        finish("QA_DRIVER_UNVERIFIED", error=f"{type(exc).__name__}: {exc}")
        return
    if original_pids:
        finish("SKYRIM_ALREADY_RUNNING")
        return
    baseline = st.latest_crash(ctx)
    baseline_mtime = baseline["mtime"] + 0.0001 if baseline else time.time()
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    mo2 = None
    state = {"pid": None, "launched": 0.0, "watch": None, "sampled": 0.0, "foreground": None}

    def since_launch():
        return round(time.time() - state["launched"], 1)

    def mark(event):
        evidence.setdefault("timeline", []).append({"t": since_launch(), "event": event})

    def track_foreground():
        """Record every change of 'Skyrim is the foreground window' (calibration evidence)."""
        on = _foreground_pid() == state["pid"]
        if on != state["foreground"]:
            state["foreground"] = on
            evidence.setdefault("foreground", []).append({"t": since_launch(), "skyrim": on})

    def check():
        """Health check; True after recording the failure into `res`."""
        pid = state["pid"]
        if pid is not None and pid not in st.skyrim_pids():
            return finish("PROCESS_EXIT", crash=st.latest_crash(ctx, after=baseline_mtime))
        dialog = st.skyrim_dll_dialog()
        if dialog:
            return finish("DLL_DIALOG", dlls=st._dialog_dlls(ctx, dialog), dialog=dialog)
        crash = st.latest_crash(ctx, after=baseline_mtime)
        if crash:
            return finish("NEW_CRASH_LOG", crash=crash)
        if pid is not None:
            track_foreground()
        return False

    def sample(label):
        evidence.setdefault("calibration", {}).setdefault("samples", []).append(
            dict(calibration_sample(ctx, st, state["pid"], state["launched"]), label=label))
        state["sampled"] = time.monotonic()

    def wait(seconds, until=None):
        """Sleep in CHECK_EVERY steps with health checks; True means a failure was recorded.
        `until` ends the wait early without a failure."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(min(CHECK_EVERY, max(0, end - time.monotonic())))
            if check():
                return True
            if state["watch"]:
                state["watch"].poll()
            if time.monotonic() - state["sampled"] >= SAMPLE_EVERY:
                sample("wait")
            if until and until():
                break
        return False

    def shot(label):
        if not screenshots or state["pid"] is None:
            return
        out = capture_window(state["pid"], run_dir / f"{label}.png")
        out["label"] = label
        out["t"] = since_launch()
        res["screenshots"].append(out)

    try:
        state["launched"] = time.time()
        state["sampled"] = time.monotonic()
        evidence["launched_at"] = dt.datetime.fromtimestamp(state["launched"], dt.timezone.utc).isoformat()
        evidence["launched_at_local"] = dt.datetime.fromtimestamp(state["launched"]).astimezone().isoformat()
        mo2 = subprocess.Popen(command, cwd=ctx.mo2)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and not skyrim_running():
            time.sleep(2)
        if not skyrim_running():
            finish("GAME_NOT_LAUNCHED", crash=st.latest_crash(ctx, after=baseline_mtime))
            return
        owned = sorted(st.skyrim_pids() - original_pids)
        state["pid"] = owned[0] if owned else None
        if state["pid"] is None:
            finish("QA_DRIVER_UNVERIFIED", error="no new SkyrimSE.exe PID after launch")
            return
        mark("skyrim_started")
        state["watch"] = SignalWatch(ctx, state["launched"])

        # -- main menu (SKSE kDataLoaded)
        loaded = False
        menu_end = time.monotonic() + st.MENU_TIMEOUT
        while time.monotonic() < menu_end:
            time.sleep(2)
            if check():
                return
            state["watch"].poll()
            if st._data_loaded(ctx, state["launched"]):
                loaded = True
                break
        if not loaded:
            finish("MAIN_MENU_TIMEOUT", stall=stall_evidence(ctx, st, state["pid"], state["launched"]),
                   crash=st.latest_crash(ctx, after=baseline_mtime))
            return
        evidence["data_loaded"] = True
        mark("data_loaded")
        if wait(st.MENU_SETTLE):
            return
        sample("menu")
        mark("menu_settled")

        # -- enter the world; Skyrim is never activated. Console mode types the command and so needs
        # Skyrim in the foreground; ini mode types nothing, so it keeps waiting for the world even when
        # the owner is on the desktop (only the walk needs the foreground).
        res["stage"] = "world"
        sender = InputSender(state["pid"])
        if mode == "console":
            try:
                sender.console([STARTUP_COMMAND])
            except ForegroundLost as exc:
                evidence["foreground_error"] = str(exc)
                res.update(process_alive=True)
                finish("NOT_FOREGROUND")
                return
            except ImeActive as exc:
                evidence["ime_error"] = str(exc)
                res.update(process_alive=True)
                finish("IME_ACTIVE")
                return
            mark("console_command_typed")
        else:
            mark("startup_command_from_ini")
        watch = state["watch"]
        if wait(WORLD_TIMEOUT, until=lambda: watch.done):
            return
        if not (watch.done or watch.poll()):
            finish("WORLD_TIMEOUT", crash=st.latest_crash(ctx, after=baseline_mtime))
            return
        evidence["world_signal"] = "papyrus VM freezing/thawing"
        mark("world_signal")
        sample("signal")
        if wait(WORLD_SETTLE):
            return
        shot("arrival")

        # -- walk
        mark("walk_start")
        walk = walk_phase(sender, walk_seconds, check, stamp=since_launch)
        res["walk"] = {k: walk[k] for k in ("seconds", "actions", "refused", "status", "log")}
        mark("walk_end")
        if walk["failure"]:
            return
        shot("after-walk")

        # -- idle
        if wait(idle_seconds):
            return
        shot("final")
        sample("final")
        mark("idle_end")
        crash = st.latest_crash(ctx, after=baseline_mtime)
        if crash:
            finish("NEW_CRASH_LOG", crash=crash)
            return
        if state["pid"] not in st.skyrim_pids():
            finish("PROCESS_EXIT")
            return
        res.update(process_alive=True)
        if walk["refused"]:
            finish("NOT_FOREGROUND", error="the walk was skipped: the foreground window was not Skyrim")
        elif WORLD_SIGNAL_CALIBRATED:
            finish("ALIVE", status="PASS")
        else:
            finish("WORLD_UNCALIBRATED")
    except DRIVER_ERRORS as exc:
        finish("QA_DRIVER_UNVERIFIED", error=f"{type(exc).__name__}: {exc}",
               crash=st.latest_crash(ctx, after=baseline_mtime))
    finally:
        if state["watch"]:
            evidence["papyrus"] = state["watch"].evidence()
        try:
            try:
                st.stop_owned_skyrim(original_pids)
            except DRIVER_ERRORS as exc:
                evidence["cleanup_error"] = f"stop_owned_skyrim: {type(exc).__name__}: {exc}"
        finally:
            if mo2 is not None and mo2.poll() is None:
                mo2.terminate()
                try:
                    mo2.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    mo2.kill()


def live_world_probe(ctx, *, mode="ini", walk_seconds=WALK_SECONDS, idle_seconds=IDLE_SECONDS,
                     screenshots=True, review=False, reviewer=None):
    """One QA launch: main menu -> disposable Riverwood -> walk -> idle -> stop.

    mode "ini": sStartingConsoleCommand in the profile Skyrim.ini for this launch only; nothing is
    typed, so the run waits for the world even when Skyrim is not foreground (the walk is skipped and
    the run ends UNVERIFIED NOT_FOREGROUND).
    mode "console": keyboard console, only while Skyrim is already foreground and the layout is English.
    Returns a dict with status (PASS | CRASH | UNVERIFIED), reason, stage, cell, evidence, screenshots,
    the crash-to-mod mapping and, with review=True, System One advisories. No saves are loaded;
    the engine autosaves are switched off for the launch. A stale override from a killed run is
    restored first. A failed override write is rolled back and reported as QA_DRIVER_UNVERIFIED;
    a failed restore (RestoreFailed or any OSError on exit) propagates."""
    if mode not in ("ini", "console"):
        raise ValueError("mode must be 'ini' or 'console'")
    st = _stability()
    profile = Path(ctx.profile_dir)
    run_dir = profile / "modops-worldqa" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    res = _base_result(mode)
    res["evidence_dir"] = str(run_dir)
    restore_stale_overrides(profile)
    try:
        with contextlib.ExitStack() as stack:
            try:
                for name, settings in ini_overrides(mode).items():
                    stack.enter_context(ProfileIni(profile / name, settings))
            except RestoreFailed:
                raise
            except DRIVER_ERRORS as exc:
                res.update(reason="QA_DRIVER_UNVERIFIED", stage="setup", error=f"{type(exc).__name__}: {exc}")
            else:
                _run(ctx, st, res, mode=mode, walk_seconds=walk_seconds, idle_seconds=idle_seconds,
                     screenshots=screenshots, run_dir=run_dir)
    finally:
        # The game is stopped and the inis restored: now the CPU-heavy advisory and the crash mapping.
        res["crash"] = crash_mod_report(ctx, res.get("crash"))
        if review:
            for shot in res["screenshots"]:
                if shot.get("path"):
                    shot["advisory"] = advisory_review(shot["path"], reviewer=reviewer)
                    res["advisory"].append({"label": shot["label"], **shot["advisory"]})
    return res


def attempt_chain(result):
    """'ini: WORLD_TIMEOUT, console: NOT_FOREGROUND' for go output."""
    return ", ".join(f"{a['mode']}: {a['reason']}" for a in result.get("attempts", []))


def crash_message(world):
    """One line for go when the status is CRASH: reason, the DLLs named by an error dialog, and the
    probable mod (marked when it comes from a stack-scan frame, a weaker clue than a probable frame)."""
    mapping = (world.get("crash") or {}).get("mapping") or {}
    mod = mapping.get("probable_mod")
    culprit = "unknown" if not mod else mod + (" (stack-scan frame)" if mapping.get("stack_source") == "S" else "")
    parts = [f"in-world QA crashed ({world['reason']})"]
    if world.get("dlls"):
        parts.append("error dialog names " + ", ".join(world["dlls"]))
    parts.append(f"probable mod: {culprit}")
    return "; ".join(parts) + "; see modops-world.json and modops-worldqa/"


def _english_layout():
    layout = _foreground_layout()
    return layout is not None and layout & 0xFF == LANG_ENGLISH


def prune_runs(profile_dir, keep):
    """Delete all but the newest `keep` <profile>/modops-worldqa/<YYYYMMDD-HHMMSS> run folders."""
    root = Path(profile_dir) / "modops-worldqa"
    try:
        runs = sorted((p for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d{8}-\d{6}", p.name)),
                      key=lambda p: p.name, reverse=True)
    except OSError:
        return []
    for old in runs[keep:]:
        shutil.rmtree(old, ignore_errors=True)
    return [p.name for p in runs[keep:]]


def world_qa(ctx, *, modes=("ini", "console"), **kwargs):
    """live_world_probe per mode; the next mode runs only after WORLD_TIMEOUT and only while the
    foreground keyboard layout is English (console mode types). Never after a main-menu stall.
    Saves are backed up before every launch. Keeps the newest KEEP_BACKUPS run folders. Writes the one
    result file <profile>/modops-world.json, also when an attempt raises (then with "aborted": the
    exception) before the exception propagates."""
    import modops
    prune_runs(ctx.profile_dir, modops.KEEP_BACKUPS)
    attempts, res, aborted = [], None, None
    try:
        for index, mode in enumerate(modes):
            modops.backup_saves(ctx)
            res = live_world_probe(ctx, mode=mode, **kwargs)
            attempt = {"mode": mode, "status": res["status"], "reason": res["reason"],
                       "evidence": res["evidence"]}
            attempts.append(attempt)
            if res["reason"] not in RETRY_REASONS or index == len(modes) - 1:
                break
            if not _english_layout():
                attempt["retry_skipped"] = "the foreground keyboard layout is not English"
                break
    except BaseException as exc:
        aborted = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        out = res if res is not None else _base_result(modes[0])
        out["attempts"] = attempts
        if aborted:
            out["aborted"] = aborted
        try:
            path = Path(ctx.profile_dir) / "modops-world.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="\n") as f:
                json.dump(out, f, indent=1, ensure_ascii=False, default=str)
                f.write("\n")
        except OSError:
            if not aborted:
                raise  # the original exception outranks a failed report write
    return res
