"""In-world QA for the soak: enter a disposable world, walk, idle, and name the mod behind a crash.

The soak (modops_stability.live_soak_probe) stops at the main menu, so CTDs that only happen once a
cell is loaded and the player moves are never tested. live_world_probe launches Skyrim once more
through MO2, waits for SKSE kDataLoaded, enters Riverwood without touching any save, walks and turns
with a foreground-guarded input sender, then idles. Every check looks at the owned process, the Win32
DLL dialogs and new Crash Logger logs. A crash log is mapped to the MO2 mod that provides the faulting
DLL/plugin by the modlist.txt winner rule.

World entry normally uses the QA-only SKSE plugin COC On Load (GPL, pinned by commit and SHA256 in the catalogue's
"qa_tools" block). It is installed as the MO2 mod "ModOps QA - COC On Load" and enabled in modlist.txt
for the QA launch only; after kDataLoaded it opens the console through the UI message queue, writes
`coc riverwood` into the Scaleform field and sends the Enter to that movie itself, so no OS keyboard
input and no keyboard-layout dependence. sStartingConsoleCommand is not used: on 1.7.104 its only directly
referenced reader (offline scan) runs when the main loop ends, not at the main menu. A launch whose
CocOnLoad.dll "loaded correctly" ends UNVERIFIED COC_PLUGIN_NOT_LOADED.

COC On Load's actual in-world signal is a dense Papyrus.0.log initialization burst after
this launch's command[coc riverwood] line in CocOnLoad.log, followed by script activity 20+ seconds
later; the older "VM is freezing..."/"VM is thawing..." pair does not appear with this plugin.
Controller service run-20261112-030944 (2026-11-12) reached Riverwood and walked; its captured
frames, foreground timeline, and idle CPU readings calibrate deterministic WORLD_PASS checks.
The legacy VM-pair path remains uncalibrated, never automatically promoted to PASS.

With the System One live advisor (LiveAdvisor, `review=True`) the Skyrim window is also judged while it runs;
the answers are only evidence under "advisor" in modops-world.json and never set a status or a reason.

Result status: PASS | CRASH | UNVERIFIED. CRASH only for PROCESS_EXIT, NEW_CRASH_LOG, DLL_DIALOG.

Standard library only (ctypes on Windows). Input is only ever sent while the foreground window already
belongs to the Skyrim process this module launched (Skyrim is never activated); otherwise nothing is sent.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import ctypes
import datetime as dt
import http.client
import json
import math
import os
import re
import shutil
import stat
import statistics
import struct
import subprocess
import sys
import threading
import time
import uuid
import zipfile
import zlib
from pathlib import Path

import modops_l3
import modops_visits
from modops_shared import DesktopLeaseError, atomic_replace_bytes, game_launch_env, hash_file, require_desktop_lease
from modops_size import SMOKE

# ---- scenario -------------------------------------------------------------------------------

SCENARIO_CELL = "riverwood"
# Legacy VM freezing/thawing pair only: still uncalibrated because COC On Load
# does not emit it. The real papyrus_activity path uses evaluate_world_calibration()
# and the 2026-11-12 service run-20261112-030944 evidence independently.
WORLD_SIGNAL_CALIBRATED = False
WORLD_TIMEOUT = 300      # seconds from main-menu settle to the world signal
MENU_STALL_SAMPLE_EVERY = 30  # bounded diagnostic screenshot, CPU, HWND, log tail
MENU_COC_RESEND_AT = 120      # one foreground-guarded rescue, NEVER while loading/hung
WORLD_SETTLE = 10        # bounded settle after confirmed world; native quiet remains mandatory
WALK_SECONDS = 6         # two short forward samples, native sprint stays mandatory
IDLE_SECONDS = 6         # minimum responsive stability proof, overlapping UI/vision QA
# My Minimalistic AutoSave Mod (and its 10 Minute Addon, both enabled in the catalogue) saves from a
# Papyrus timer that bSaveOn*/fAutosaveEveryXMins do not control. The default world QA stays
# well under 10 minutes. The optional save/load probe may run longer and does not delete any
# unrelated autosave. [INFERENCE] the mod's timer starts when the world loads.
CHECK_EVERY = 3          # seconds between health checks while waiting
SAMPLE_EVERY = 15        # seconds between CPU / log-size calibration samples while waiting
DUMP_WAIT = 20           # seconds to wait for the Crash Logger thread dump after its hotkey
HOLD_SLICE_MS = 100      # a held key re-checks the foreground guard at least this often
NATIVE_REQUEST_TIMEOUT_S = 6.0
AUTOSAVE_TIMER_WARN_S = 540   # the autosave addon fires a Papyrus timer at 10 minutes
PERF_EXTENSION_MAX_S = 40     # idle extension so the perf sample reaches its minimum length
NATIVE_RERUN_ERRORS = ("NATIVE_REPLY_TIMEOUT", "NATIVE_REQUEST_PUBLISH_TIMEOUT")
ATTACK_LATCH_S = 2.5  # the same non-zero attack_state this long is a latched kDraw (L1 run 11), not a swing
ATTACK_EVENT_QUIET_MS = 800  # no attack graph event this long = the swing is over (graph events replace attack_state)
NATIVE_CONTROLS_WAIT_S = 20.0  # input_ready window: covers a ~10 s control outage
NATIVE_READY_WAIT_S = 5.0  # fresh-request window for a not-yet-ready native state before it stays a hard FAIL
ACTION_QA_BUDGET_S = 300.0  # fail-closed 5-minute cap; normal native replies much faster
CAMERA_JUDGED_GROUPS = ("third_person", "jump_sprint", "draw_sword", "light_attacks",
                         "power_attack", "block", "flames")
# Fixed QA spot (must equal kSpotX/Y/Z/Yaw in qa_coc/ModOpsQACoc.cpp): the open
# Riverwood road in Tamriel cell (4,-12), facing east along it (T42 west put the camera inside a pine and failed six groups; T43 restores east
# and adds the native camera_los probe). Skyrim.esm data:
# the road runs west to east at y about -47080 (RoadCurveLong45R01 at 17947,-47094;
# RoadChunkM03 at 18928,-47054) and the COC arrival (cell centre 18432,-47104) lies
# on it; the nearest trees, rocks and thickets stand 220 units or more off the line
# and nothing lies on it for 500 units west, behind the zoomed-out camera.
QA_SPOT = {"x": 18450.0, "y": -47085.0, "z": -100.0, "yaw": 1.5707964}
QA_SPOT_XY_TOLERANCE = 150.0
QA_SPOT_Z_TOLERANCE = 200.0   # the player drops from +50 onto the road after placement
QA_SPOT_YAW_TOLERANCE = 0.35
# T43 camera probe: native line of sight from the live camera to the player's head and feet, recorded
# per shot (report only). S1 removed the yaw step: the player is never turned away from the spot yaw.
# Every judged group gets one recheck frame (T42): the player is re-placed at the open spot and the
# camera pinned again before it, so a low-confidence verdict is re-judged on a clean, unobstructed shot.
CAMERA_RECHECK_GROUPS = CAMERA_JUDGED_GROUPS
# Camera-only prerequisites of the report-only groups: a failure is recorded in row["camera_report"]
# and the shot is skipped. The native action facts of the group stay gating.
CAMERA_ONLY_REASONS = ("QA_SPOT_UNVERIFIED", "QA_SPOT_REFUSED", "CAMERA_FRAME_UNVERIFIED")
THIRD_PERSON_ZOOM_DETENTS = 12   # QA-only camera zoom-out (two bounded wheel calls), restored later
# QA-only third-person framing, pinned natively (ModOpsQACoc camera_frame) and read back from every
# state reply: the zoom offset is held at the farthest value and must be settled (current == target),
# and the camera must not look up (looking up pushes the feet out of the lower frame edge).
CAMERA_FRAME_ZOOM_MIN = 0.95
CAMERA_ZOOM_SETTLE_EPS = 0.02
CAMERA_FRAME_PITCH_MIN = -0.10   # radians; positive pitch looks down in Skyrim
CAMERA_FRAME_PITCH_MAX = 0.35
SPRINT_OBSERVE_S = 9.5
SPRINT_RETAP_S = 1.5     # native-moving but not sprinting: re-press the sprint key after this
SPRINT_MAX_RETAPS = 3
CRASH_REASONS = {"PROCESS_EXIT", "NEW_CRASH_LOG", "DLL_DIALOG", "GAME_CRASH_WER_CLONE"}
SAVE_CHECK_CYCLES_MAX = 32


def run_save_check_cycles(one_check, cycles, *, clock=time.monotonic):
    """Repeat the save+load probe up to `cycles` times; stop at the first non-PASS.

    Returns (outcome, records). outcome is the first failing cycle, else the last."""
    outcome, records = None, []
    for number in range(1, max(1, cycles) + 1):
        started = clock()
        outcome = one_check(number)
        records.append({"cycle": number, "status": outcome.get("status"),
                        "reason": outcome.get("reason"), "timings": outcome.get("timings"),
                        "elapsed_s": round(clock() - started, 2)})
        if outcome.get("status") != "PASS":
            break
    return outcome, records


def diagnostic_knobs(ctx):
    """Diagnostic-only local-settings knobs: (save_check_cycles, skip_ui_menus).

    Defaults (1, False) change nothing. An invalid value raises ValueError; it is
    never accepted silently. Used only to investigate a crash, never as a gate."""
    settings = getattr(ctx, "local_settings", None)
    settings = settings if isinstance(settings, dict) else {}
    cycles = settings.get("save_check_cycles", 1)
    if type(cycles) is not int or not 1 <= cycles <= SAVE_CHECK_CYCLES_MAX:
        raise ValueError(f"local-settings save_check_cycles must be an integer 1..{SAVE_CHECK_CYCLES_MAX}")
    skip = settings.get("skip_ui_menus", False)
    if type(skip) is not bool:
        raise ValueError("local-settings skip_ui_menus must be boolean (true or false)")
    return cycles, skip
FREEZING = b"VM is freezing..."
THAWING = b"VM is thawing..."
DRIVER_ERRORS = (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired)


# ---- profile ini override ------------------------------------------------------------------

BACKUP_SUFFIX = ".modops-worldqa"
ABSENT_SUFFIX = ".modops-worldqa-absent"
PROFILE_INIS = ("Skyrim.ini", "SkyrimPrefs.ini")
PROFILE_LISTS = ("modlist.txt", "plugins.txt")  # backed up around the QA mod's enable line
# ---- QA-only world-entry plugin ---------------------------------------------------------------
# modops.prune keeps every mods/ folder whose name starts with QA_MOD_PREFIX: MO2 reads mods only from
# its mods folder, so the QA mod lives there between runs. It is enabled in modlist.txt only inside
# QaModList; modops.write_profile builds modlist.txt from the catalogue entries and never lists it.
QA_MOD_PREFIX = "ModOps QA - "
COC_TOOL = "modops_qa_coc"
COC_MOD = QA_MOD_PREFIX + "ModOpsQACoc"
COC_DLL = "SKSE/Plugins/ModOpsQACoc.dll"
COC_LOG = "ModOpsQACoc.log"
MAIN_MENU_SETTLE_S = 1.0       # after the native rendered-menu event; the plugin holds the console 2.5 s
MAIN_MENU_SIGNAL_WAIT_S = 20.0


def main_menu_frame_when_rendered(log_lines, capture, *, settle_s, sleep=time.sleep):
    """The genuine main-menu photograph, or None while no rendered-menu signal exists.

    The only signal is the QA plugin's native QA_MAIN_MENU_READY event (the MainMenu is
    open with a live movie). It is followed by a short settle; there is no timer capture.
    """
    if not any("event=QA_MAIN_MENU_READY" in line for line in log_lines):
        return None
    sleep(settle_s)
    return capture()

QA_COC_ROOT = Path(__file__).resolve().parent / "qa_coc"
QA_COC_SOURCE = QA_COC_ROOT / "ModOpsQACoc.cpp"
QA_COC_BUILT_DLL = QA_COC_ROOT / "dist" / "ModOpsQACoc.dll"
LEGACY_COC_MOD = QA_MOD_PREFIX + "COC On Load"
LEGACY_COC_DLL = "SKSE/Plugins/CocOnLoad.dll"
LEGACY_COC_INI = "SKSE/Plugins/CocOnLoad.ini"
QA_COC_UPSTREAM_COMMIT = "7b27b1c44659d5e67e94e733d0800eda02b6ac49"
QA_COC_COMMONLIB_COMMIT = "786b514953853a9a75bd8fe990d1e6b977d7809d"
_COC_REJECTED = re.compile(r"(?i)disabled|incompatible|could(?:n't| not) load|failed to load|"
                           r"must be recompiled|no version data|not a valid plugin|crashed during")
# SkyLink (read-only evidence; on only when catalogue qa_tools.skylink.enabled is true). Its plugin is
# SkyrimMCPPlugin.dll: CMake OUTPUT_NAME in jarvann/SkryimMCM at 82a0a80d31ae7d2254d40c129650d1e260da38a2.
SKYLINK_PLUGIN = "skyrimmcpplugin.dll"  # lowercase: matched casefolded against skse64.log plugin paths
SKYLINK_TIMEOUT = 1.0  # seconds per pipe request
SKYLINK_TOOL = "skylink"  # catalogue qa_tools key: the Nexus pin (archive name, sha256, file hashes)
SKYLINK_MOD = QA_MOD_PREFIX + "SkyLink"
SKYLINK_DLL = "SKSE/Plugins/SkyrimMCPPlugin.dll"  # the pinned plugin inside the owner's archive
# MO2 with LocalSaves=true writes [General] sLocalSavePath into the profile's Skyrimcustom.ini at every
# launch (modorganizer-game_gamebryo gamebryolocalsavegames.cpp, game_skyrimse gameskyrimse.cpp:121), and
# Skyrimcustom.ini outranks Skyrim.ini, so a Skyrim.ini sLocalSavePath override cannot work. Saves already
# live in <profile>/saves; the QA launch only switches the engine autosaves off (the autosave mod is
# covered by the timing note above).
AUTOSAVE_OFF = {("MAIN", "bSaveOnPause"): "0", ("MAIN", "bSaveOnTravel"): "0",
                ("MAIN", "bSaveOnWait"): "0", ("MAIN", "bSaveOnRest"): "0",
                ("SaveGame", "fAutosaveEveryXMins"): "9999"}
# QA-only: no grass or ground-cover blades near the fixed spot. Foreground pine needles kept the
# camera verdicts marginal (VISION_LOW_CONFIDENCE, three runs). SkyrimPrefs.ini is backed up and
# restored byte-for-byte around the QA launch (ProfileIni), so play mode never sees these values.
QA_GRASS_OFF = {("Grass", "bAllowCreateGrass"): "0", ("Grass", "bAllowLoadGrass"): "0"}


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
    """restore_stale for every profile file this module overrides: the inis and the modlist.txt /
    plugins.txt around the QA mod (call before any normal launch)."""
    # loadorder.txt and SkyrimCustom.ini are overridden by the grass run (modops_stability._grass_run)
    names = PROFILE_INIS + PROFILE_LISTS + ("loadorder.txt", "SkyrimCustom.ini")
    return [name for name in names if restore_stale(Path(profile_dir) / name)]


class RestoreFailed(OSError):
    """A profile file override could not be undone: the profile is in an unknown state, so go must stop."""


class ProfileFile:
    """Change one profile file for the QA launch only; restore the original bytes (or absence) on exit.

    The original is also kept next to the file (`<name>.modops-worldqa`, or `-absent` when there was
    none) until the restore completes, so a hard kill is repaired by the next restore_stale. A write
    that fails while applying is rolled back at once; if the rollback fails too, RestoreFailed.
    render(text) returns the bytes to write, or None to leave the file as it is (backup and restore
    only: MO2 may rewrite plugins.txt during the launch)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.original = None
        self.applied = False

    def render(self, text):
        return None

    def __enter__(self):
        try:
            restore_stale(self.path)
        except OSError as exc:
            raise RestoreFailed(f"{self.path}: stale override not restored: {exc}") from exc
        self.original = self.path.read_bytes() if self.path.is_file() else None
        # a backup-only subclass (render not overridden) never reads the text: do not fail on its encoding
        text = (self.original.decode("utf-8-sig")
                if self.original is not None and type(self).render is not ProfileFile.render else "")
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
            rendered = self.render(text)
            if rendered is not None:
                self.path.write_bytes(rendered)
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
        try:
            restore_stale(self.path)
        except OSError as exc:
            raise RestoreFailed(f"{self.path}: restore failed: {exc}") from exc
        self.applied = False
        return False


class ProfileIni(ProfileFile):
    """ProfileFile that upserts ini settings {(section, key): value}."""

    def __init__(self, path: Path, settings: dict):
        super().__init__(path)
        self.settings = settings

    def render(self, text):
        from modops_stability import _section_values
        return _section_values(text, self.settings).encode("utf-8")


class QaModList(ProfileFile):
    """modlist.txt with the QA mods enabled as the first mod lines, in the given order (top = highest priority).
    A mod named in disable is switched off for the launch wherever the owner's modlist enables it ('+' becomes '-')."""

    def __init__(self, path, mods=(COC_MOD,), disable=()):
        super().__init__(path)
        self.mods = tuple(mods)
        self.disable = {name.casefold() for name in disable}

    def render(self, text):
        if self.original is None:
            raise FileNotFoundError(f"{self.path}: no modlist to enable the QA mods in")
        newline = "\r\n" if "\r\n" in text else "\n"
        names = {mod.casefold() for mod in self.mods}
        lines = [line for line in text.splitlines(keepends=True)
                 if not (line[:1] in ("+", "-") and line.strip()[1:].casefold() in names)]
        lines = [("-" + line[1:]) if line[:1] == "+" and line.strip()[1:].casefold() in self.disable else line
                 for line in lines]
        top = 0
        while top < len(lines) and lines[top].startswith("#"):
            top += 1
        if top and not lines[top - 1].endswith("\n"):
            lines[top - 1] += newline
        for mod in reversed(self.mods):
            lines.insert(top, f"+{mod}{newline}")
        return "".join(lines).encode("utf-8")


def ini_overrides():
    """{ini file name: settings} for one QA launch: Papyrus logging on (the world signal) and the
    engine autosaves off and grass off (clear camera frames). The world entry is not an ini setting (see the module docstring)."""
    return {"Skyrim.ini": {("Papyrus", "bEnableLogging"): "1",
                           ("Interface", "bShowTutorials"): "0"},
            "SkyrimPrefs.ini": {**AUTOSAVE_OFF, **QA_GRASS_OFF}}


class QaToolError(Exception):
    """The QA world-entry plugin is not pinned, altered, or not loadable on this runtime: nothing was launched."""


def qa_tool(ctx):
    """Validate the immutable local QA DLL/source pin (no runtime downloads)."""
    import modops
    try:
        block = modops.load_json(ctx.catalogue)["qa_tools"][COC_TOOL]
        upstream = block["upstream_commit"]
        commonlib = block["commonlib_commit"]
        dll_sha = block["dll_sha256"]
        source_sha = block["source_sha256"]
        if (upstream != QA_COC_UPSTREAM_COMMIT or
                commonlib != QA_COC_COMMONLIB_COMMIT or
                not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
                        for v in (dll_sha, source_sha))):
            raise ValueError("invalid local DLL/source SHA256 or source commit pin")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise QaToolError(f"catalogue qa_tools.{COC_TOOL} is unusable: {type(exc).__name__}: {exc}") from exc
    return {"commit": upstream, "commonlib_commit": commonlib,
            "dll_sha256": dll_sha, "source_sha256": source_sha}


def _write_atomic(path: Path, data: bytes):
    atomic_replace_bytes(path, data)


def ensure_qa_mod(ctx):
    """Verify local pinned source + DLL, then install the VERIFY-only QA mod.

    Never download or compile during go. A missing/tampered source or binary
    fails before any MO2 file is changed. No legacy CocOnLoad DLL is installed.
    """
    import modops
    tool = qa_tool(ctx)
    for path, digest in ((QA_COC_SOURCE, tool["source_sha256"]),
                         (QA_COC_BUILT_DLL, tool["dll_sha256"])):
        if not path.is_file():
            raise QaToolError(f"pinned local QA file is missing: {path}")
        if modops.sha256(path) != digest:
            raise QaToolError(f"SHA256 mismatch for pinned local QA file: {path}")
    info = _stability().parse_skse_version(QA_COC_BUILT_DLL)
    header = {k: info.get(k) for k in ("status", "reason", "address_library_independent",
                                       "signature_independent", "exact_runtime_match")}
    header["runtime_versions"] = sorted(set(info.get("runtime_versions") or []))
    if info.get("status") != "HEADER_OK" or not info.get("compatible"):
        raise QaToolError(f"{COC_DLL}: SKSE header does not declare this runtime ({info.get('status')}: "
                          f"{info.get('reason')})")

    target = Path(ctx.mo2) / "mods" / COC_MOD
    dll = target / COC_DLL
    if target.is_dir():
        unexpected = [p for p in target.rglob("*") if p.is_file() and p != dll]
        if unexpected:
            raise QaToolError("unexpected file inside owned QA mod: " + str(unexpected[0]))
    if not dll.is_file() or modops.sha256(dll) != tool["dll_sha256"]:
        dll.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(dll, QA_COC_BUILT_DLL.read_bytes())
    return {"mod": COC_MOD, "commit": tool["commit"],
            "commonlib_commit": tool["commonlib_commit"],
            "sha256": tool["dll_sha256"], "header": header}


def _plain_relpath(rel):
    return isinstance(rel, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*", rel) is not None


def ensure_skylink_qa(ctx):
    """Install SkyLink as a QA mod, like COC On Load, from the owner-downloaded archive: enabled only when
    qa_tools.skylink.enabled is true, the archive and every pinned file match their SHA256, and the plugin's
    SKSE header declares this runtime. The QA folder is rebuilt from the verified files and swapped in whole,
    so no file outside the pin survives. Returns {"status": "enabled", "mod", "archive", "sha256", "header"} or
    {"status": "refused", "reason"}. A refusal never aborts the launch; it only leaves SkyLink out of it."""
    import modops
    st = _stability()

    def refused(reason):
        return {"status": "refused", "reason": reason}

    try:
        block = modops.load_json(ctx.catalogue)["qa_tools"][SKYLINK_TOOL]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return refused(f"catalogue qa_tools.{SKYLINK_TOOL} unreadable: {type(exc).__name__}")
    if not isinstance(block, dict) or block.get("enabled") is not True:
        return refused("disabled: qa_tools.skylink.enabled is not true")
    archive, digest, files = block.get("archive"), block.get("sha256"), block.get("files")
    if not (isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)):
        return refused("archive sha256 not pinned: the owner must download the archive first")
    if not (isinstance(archive, str) and re.fullmatch(r"[^\\/]+", archive) and archive not in (".", "..")):
        return refused("archive file name not pinned")
    if not (isinstance(files, dict) and SKYLINK_DLL in files and all(
            _plain_relpath(rel) and isinstance(want, str) and re.fullmatch(r"[0-9a-f]{64}", want)
            for rel, want in files.items())):
        return refused(f"file hashes not pinned: {SKYLINK_DLL} needs a 64-hex sha256")
    try:
        modops.check_download_cache_paths(ctx)
        cached = modops._verified_cache_archive(ctx, archive, digest)
    except (modops.ModopsError, OSError) as exc:
        return refused(f"{archive}: {type(exc).__name__}: {exc}")
    source = cached or Path(ctx.downloads) / archive
    if not source.is_file():
        return refused(f"archive not in downloads: {archive}")
    qa_tools = Path(ctx.mo2) / "modops" / "qa-tools"
    out = qa_tools / f"{SKYLINK_TOOL}-{digest[:12]}"
    stage = qa_tools / f"{SKYLINK_TOOL}-stage"
    old = qa_tools / f"{SKYLINK_TOOL}-old"
    target = Path(ctx.mo2) / "mods" / SKYLINK_MOD
    try:
        if modops.sha256(source) != digest:
            return refused(f"{archive}: sha256 does not match the pin")

        def extracted_ok():
            return all((out / rel).is_file() and modops.sha256(out / rel) == want for rel, want in files.items())

        if not extracted_ok():
            shutil.rmtree(out, ignore_errors=True)
            modops.extract(source, out, seven_zip=getattr(ctx, "seven_zip", None))
        bad = [rel for rel, want in files.items()
               if not ((out / rel).is_file() and modops.sha256(out / rel) == want)]
        if bad:
            return refused(f"{archive}: pinned file {', '.join(bad)} is missing or its sha256 does not match")
        info = st.parse_skse_version(out / SKYLINK_DLL)
        header = {k: info.get(k) for k in ("status", "reason", "address_library_independent",
                                           "signature_independent", "exact_runtime_match")}
        header["runtime_versions"] = sorted(set(info.get("runtime_versions") or []))
        if info.get("status") != "HEADER_OK" or not info.get("compatible"):
            return refused(f"{SKYLINK_DLL}: SKSE header does not declare this runtime "
                           f"({info.get('status')}: {info.get('reason')})")
        # Fresh staging from the verified cache, then swap the whole QA folder: no unpinned file survives.
        shutil.rmtree(stage, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        for rel in files:
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            (stage / rel).write_bytes((out / rel).read_bytes())
        if target.exists():
            os.replace(target, old)
        try:
            os.replace(stage, target)
        except OSError:
            if old.exists():
                os.replace(old, target)
            raise
    except (modops.ModopsError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        return refused(f"{archive}: {type(exc).__name__}: {exc}")
    shutil.rmtree(old, ignore_errors=True)
    return {"status": "enabled", "mod": SKYLINK_MOD, "archive": archive, "sha256": digest, "header": header}


def skylink_profile_warning(ctx):
    """Where SkyLink's plugin is active outside the QA launch, as labels (empty when none): an enabled
    modlist.txt line or mod folder carrying it, the overwrite folder, or the game's Data folder. SkyLink is
    QA-only: a permanent install exposes its unauthenticated actions to every launch. Never edits a file."""
    mo2 = Path(ctx.mo2)
    try:
        text = (Path(ctx.profile_dir) / "modlist.txt").read_bytes().decode("utf-8", "replace")
    except FileNotFoundError:
        text = ""
    found = []
    for line in text.splitlines():
        if not line.startswith("+"):
            continue
        name = line[1:].strip()
        if "skylink" in name.casefold() or (mo2 / "mods" / name / SKYLINK_DLL).is_file():
            found.append(f"mod:{name}")
    if (mo2 / "overwrite" / SKYLINK_DLL).is_file():
        found.append("overwrite")
    game = getattr(ctx, "game", None)
    if game is not None and (Path(game) / "Data" / SKYLINK_DLL).is_file():
        found.append("game Data")
    return found

def prepare_plain_launch_qa(ctx):
    """Disable only owned QA mods for plain PLAY/BOOT_ONLY, never install QA.

    A QA DLL in MO2 overwrite, game Data, or a mixed-purpose provider cannot
    be safely switched off by a modlist edit: refuse the launch instead of
    exposing the QA DLL or removing a potentially save-critical provider.
    """
    import modops
    rels = (COC_DLL, LEGACY_COC_DLL, LEGACY_COC_INI, SKYLINK_DLL)
    if getattr(ctx, "game", None) is None:
        raise modops.ModopsError("plain-profile QA safety requires a verified game root")
    loose = [str(root / rel) for root in
             (Path(ctx.mo2) / "overwrite", Path(ctx.game) / "Data")
             for rel in rels if (root / rel).is_file()]
    if loose:
        raise modops.ModopsError("plain-profile QA files outside owned QA mods: " +
                                ", ".join(loose) + "; remove or isolate them before PLAY")
    modlist = Path(ctx.profile_dir) / "modlist.txt"
    try:
        before = modlist.read_bytes()
    except FileNotFoundError:
        return {"disabled": [], "snapshot": None, "restore_command": None}
    bom = b"\xef\xbb\xbf" if before.startswith(b"\xef\xbb\xbf") else b""
    lines = before[len(bom):].splitlines(keepends=True)
    modified, disabled = [], []
    for line in lines:
        if not line.startswith(b"+"):
            modified.append(line)
            continue
        name = line[1:].strip().decode("utf-8-sig", "replace")
        owned = name.casefold().startswith(QA_MOD_PREFIX.casefold())
        contents = [rel for rel in rels if (Path(ctx.mo2) / "mods" / name / rel).is_file()]
        if contents and not owned:
            raise modops.ModopsError(
                "QA payload in non-QA mod " + name + ": " + ", ".join(contents) +
                "; refusing to disable a possibly save-critical mod automatically")
        if owned:
            modified.append(b"-" + line[1:])
            disabled.append(name)
        else:
            modified.append(line)
    if not disabled:
        return {"disabled": [], "snapshot": None, "restore_command": None}
    snap = modops.snapshot(ctx)
    atomic_replace_bytes(modlist, bom + b"".join(modified))
    command = (f'python -B "{Path(modops.__file__)}" restore '
               f'--snapshot "{snap}"')
    print(f"[play] disabled QA-only mods: {', '.join(disabled)}; "
          f"snapshot: {snap}; restore: {command}")
    return {"disabled": disabled, "snapshot": str(snap), "restore_command": command}


def skylink_pinned_archive(ctx):
    """The archive name pinned for SkyLink in the catalogue, or None. prune keeps it, so a pruned download
    does not force the owner to fetch it again by hand."""
    import modops
    try:
        archive = modops.load_json(ctx.catalogue)["qa_tools"][SKYLINK_TOOL]["archive"]
    except (modops.ModopsError, OSError, ValueError, KeyError, TypeError):
        return None
    return archive if isinstance(archive, str) else None


# ---- guarded input --------------------------------------------------------------------------

class ForegroundLost(Exception):
    """Skyrim is not the owned main foreground HWND; no new key-down is sent."""

    def __init__(self, message, *, owner_input_at_loss=False):
        super().__init__(message)
        self.owner_input_at_loss = owner_input_at_loss


SCAN = {"W": 0x11, "S": 0x1F, "LShift": 0x2A, "LCtrl": 0x1D, "F12": 0x58, "Enter": 0x1C,
        "Grave": 0x29, "C": 0x2E, "O": 0x18, "Space": 0x39, "R": 0x13,
        "I": 0x17, "V": 0x2F, "CapsLock": 0x3A, "E": 0x12, "D": 0x20,
        "A": 0x1E, "M": 0x32, "P": 0x19, "Q": 0x10, "H": 0x23,
        "K": 0x25, "L": 0x26, "F": 0x21, "LAlt": 0x38, "Escape": 0x01, "Minus": 0x0C,
        "J": 0x24, "B": 0x30, "Z": 0x2C, "Tab": 0x0F, "Up": 0xC8,
        "Down": 0xD0, "Left": 0xCB, "Right": 0xCD,
        # Console text for the in-world visits (modops_visits): the extra unshifted keys they type.
        "T": 0x14, "U": 0x16, "G": 0x22, "N": 0x31, "1": 0x02, "0": 0x0B}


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


class InputNotSent(OSError):
    """Windows explicitly reported that it accepted no input event."""


def _send_scan(code, up):
    """One hardware scan-code event; Skyrim reads DirectInput. Codes above 0x7F are extended."""
    INPUT, KEYBDINPUT, _ = _input_types()
    flags = 0x8 | (0x1 if code > 0x7F else 0) | (0x2 if up else 0)
    inp = INPUT(type=1, ki=KEYBDINPUT(0, code & 0x7F, flags, 0, 0))
    if ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise InputNotSent("SendInput scan code failed")


def _send_mouse(dx, dy):
    INPUT, _, MOUSEINPUT = _input_types()
    inp = INPUT(type=0, mi=MOUSEINPUT(dx, dy, 0, 0x1, 0, 0))
    if ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise InputNotSent("SendInput mouse movement failed")


def _send_button(name, up):
    INPUT, _, MOUSEINPUT = _input_types()
    flags = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[name][bool(up)]
    inp = INPUT(type=0, mi=MOUSEINPUT(0, 0, 0, flags, 0, 0))
    if ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise InputNotSent("SendInput mouse button failed")


def _send_wheel(delta):
    """One SendInput scroll; negative zooms away from actor in Skyrim."""
    INPUT, _, MOUSEINPUT = _input_types()
    inp = INPUT(type=0, mi=MOUSEINPUT(0, 0, delta & 0xFFFFFFFF, 0x0800, 0, 0))
    if ctypes.WinDLL("user32", use_last_error=True).SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise InputNotSent("SendInput mouse wheel failed")


class InputSender:
    """Owned game input: check both PID and exact main HWND before every send.

    Explicit foreground_pid injection is for legacy offline tests only. Production
    always uses the full HWND guard. Emergency key-ups remain unconditional
    and may reach a foreign window; the ONLY other foreign keyboard exception
    is one policy-gated Alt tap by FocusRecovery's activation helper after an
    input-free SetForegroundWindow attempt fails. Game movement never sends a
    deliberate key-down/mouse event to a foreign HWND; SendInput has a race.
    """

    def __init__(self, pid, *, foreground_pid=None, foreground_hwnd=None,
                 main_hwnd=None, last_input=None, send_scan=None,
                 send_mouse=None, send_button=None, send_wheel=None,
                 sleep=None, clock=None, epoch=None):
        self.pid = pid
        self._foreground_pid = foreground_pid or _foreground_pid
        self._foreground_hwnd = foreground_hwnd or _foreground_hwnd
        self._main_hwnd = main_hwnd or _skyrim_hwnd
        self._strict_hwnd = (foreground_pid is None or foreground_hwnd is not None
                             or main_hwnd is not None)
        self._last_input = last_input or _stability()._last_input_tick
        self._last_injected_tick = None
        self._send_scan = send_scan or _send_scan
        self._send_mouse = send_mouse or _send_mouse
        self._send_button = send_button or _send_button
        self._send_wheel = send_wheel or _send_wheel
        self._sleep = sleep or time.sleep
        self._clock = clock or time.monotonic
        self._epoch = epoch or time.time
        self.key_events = []
        self.key_events_dropped = 0
        self.refused = 0
        self.sent = 0

    def guard(self):
        wrong_pid = self._foreground_pid() != self.pid
        target = self._main_hwnd(self.pid) if self._strict_hwnd else None
        wrong_hwnd = self._strict_hwnd and (
            not target or self._foreground_hwnd() != target)
        if wrong_pid or wrong_hwnd:
            self.refused += 1
            last = self._last_input() if self._strict_hwnd else None
            owner = (last is not None and self._last_injected_tick is not None
                     and last != self._last_injected_tick)
            raise ForegroundLost(f"foreground is not the main HWND of Skyrim PID {self.pid}",
                                 owner_input_at_loss=owner)

    def _mark_sent(self):
        if self._strict_hwnd:
            self._last_injected_tick = self._last_input()

    def _trace_scan(self, code, up):
        attempted = self._clock()
        result = "SENT"
        try:
            self._send_scan(code, up)
        except BaseException:
            result = "ERROR"
            raise
        finally:
            record = {"scan": code, "direction": "up" if up else "down", "result": result,
                      "attempted_monotonic_s": attempted, "monotonic_s": self._clock(), "epoch_s": self._epoch()}
            if len(self.key_events) < 1024:
                self.key_events.append(record)
            else:
                self.key_events_dropped += 1

    def _up(self, code):
        self._trace_scan(code, True)
        self._mark_sent()

    def _hold(self, ms):
        remaining = ms
        while remaining > 0:
            step = min(HOLD_SLICE_MS, remaining)
            self._sleep(step / 1000)
            remaining -= step
            self.guard()

    def _release(self, codes):
        """Release every key even when one release raises (Ctrl+C)."""
        error = None
        for code in reversed(codes):
            try:
                self._up(code)
            except BaseException as exc:
                error = error or exc
        if error:
            raise error

    def _press(self, codes, hold_ms, during=None, lead_ms=0, until=None):
        pressed = []
        try:
            for index, code in enumerate(codes):
                require_desktop_lease("worldqa_scan_down")
                self.guard()
                if until is not None and self._clock() + (lead_ms / 1000 if index == 0 else 0) >= until:
                    raise ActionQAError("SPRINT_OBSERVATION_DEADLINE")
                # Once dispatch begins, an asynchronous interrupt or a
                # transport exception may arrive after Windows accepted it.
                pressed.append(code)
                try:
                    self._trace_scan(code, False)
                except InputNotSent:
                    pressed.pop()
                    raise
                self.sent += 1
                self._mark_sent()
                if self._strict_hwnd:
                    self.guard()  # detect a focus switch in the guard/send race
                if index == 0 and lead_ms:
                    self._hold(lead_ms)
            first = min(200, hold_ms) if during else hold_ms
            self._hold(first)
            if during:
                observed_at = self._clock()
                during()
                elapsed_ms = max(0, int((self._clock() - observed_at) * 1000))
                self._hold(max(0, hold_ms - first - elapsed_ms))
        finally:
            self._release(pressed)

    def key(self, name, hold_ms=80, *, during=None):
        self._press([SCAN[name]], hold_ms, during)

    def chord(self, names, hold_ms, *, during=None):
        self._press([SCAN[n] for n in names], hold_ms, during)

    def sprint(self, sprint_scan, hold_ms, *, during=None, until=None):
        # Establish forward movement before pressing the runtime-mapped key.
        if type(sprint_scan) is not int or not 1 <= sprint_scan < 0xFF or sprint_scan == SCAN["W"]:
            raise ValueError("invalid sprint scan code")
        self._press([SCAN["W"], sprint_scan], hold_ms, during, lead_ms=300, until=until)

    def retap(self, code, gap_ms=120):
        """Release and press one already-held key again (sprint start is press-edge driven)."""
        if type(code) is not int or not 1 <= code < 0xFF:
            raise ValueError("invalid scan code")
        require_desktop_lease("worldqa_scan_retap")
        self.guard()
        self._up(code)
        self._hold(gap_ms)
        self._trace_scan(code, False)
        self.sent += 1
        self._mark_sent()

    def button(self, name, hold_ms=80, *, during=None, first_ms=600):
        pressed = False
        try:
            require_desktop_lease("worldqa_button_down")
            self.guard()
            pressed = True
            try:
                self._send_button(name, False)
            except InputNotSent:
                pressed = False
                raise
            self.sent += 1
            self._mark_sent()
            self.guard()
            first = min(first_ms, hold_ms) if during else hold_ms
            self._hold(first)
            if during:
                during()
                self._hold(hold_ms - first)
        finally:
            if pressed:
                self._send_button(name, True)
                self._mark_sent()

    def wheel(self, detents):
        """Zoom through the native game input, only under our exact focus lease."""
        if type(detents) is not int or not -6 <= detents <= 6 or detents == 0:
            raise ValueError("bounded nonzero wheel detents required")
        for _ in range(abs(detents)):
            require_desktop_lease("worldqa_mouse_wheel")
            self.guard()
            self._send_wheel(-120 if detents < 0 else 120)
            self.sent += 1
            self._mark_sent()
            if self._strict_hwnd:
                self.guard()

    def mouse(self, dx, dy, steps=10):
        for _ in range(steps):
            require_desktop_lease("worldqa_mouse")
            self.guard()
            self._send_mouse(dx // steps, dy // steps)
            self.sent += 1
            self._mark_sent()
            if self._strict_hwnd:
                self.guard()
            self._sleep(0.01)


def resend_coc_from_menu(sender, *, menu_frame=None, capture=None, sleep=None):
    """Attempt one guarded COC only on the *unobscured* proven main menu.

    A Bethesda-news or open-console overlay cannot be safely dismissed from
    a 16x9 brightness grid. Do NOT guess Escape, Enter or other menu actions.
    Such frames return MAIN_MENU_NEWS_BLOCKING without sending any keys.
    A clean menu can use the only permitted console toggle, Grave, but the
    opened/paused and typed console screenshots must prove it is still open
    before submitting Enter. COC starts loading: NEVER send a trailing Grave.
    """
    command = "coc riverwood"
    before_sent = sender.sent
    evidence = {"command": command, "screenshots": {}, "menu_visual": None,
                "console_open_proof": None, "typed_console_proof": None,
                "news_overlay_checks": {},
                "keys": 0, "command_at": None}

    def finish(status, reason, **details):
        evidence.update(status=status, reason=reason,
                        keys=sender.sent - before_sent,
                        partial=sender.sent > before_sent, **details)
        return evidence

    preview = menu_stall_visual_proof(menu_frame)
    evidence["menu_visual"] = preview
    if preview["state"] != "MAIN_MENU":
        return finish("REFUSED", "MAIN_MENU_NOT_PROVEN")
    if not preview["unobscured"]:
        return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
    if capture is None:
        return finish("REFUSED", "MAIN_MENU_NOT_PROVEN")
    sleep = sleep or time.sleep

    def shot(label):
        frame = capture("menu-resend-" + label)
        frame = frame if isinstance(frame, dict) else {"error": "CAPTURE_UNAVAILABLE"}
        evidence["screenshots"][label] = frame.get("path")
        if frame.get("error"):
            evidence.setdefault("screenshot_errors", {})[label] = frame["error"]
        return frame

    try:
        sender.guard()
        original = shot("before")
        ready = menu_stall_visual_proof(original)
        evidence["fresh_menu_visual"] = ready
        if ready["state"] != "MAIN_MENU":
            return finish("REFUSED", "MAIN_MENU_NOT_PROVEN")
        if not ready["unobscured"]:
            return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        sender.guard()
        sender.key("Grave")
        sleep(0.6)
        sender.guard()
        opened = shot("open")
        news = menu_stall_news_overlay_proof(opened)
        evidence["news_overlay_checks"]["open"] = news
        if news["matched"]:
            # The observed news overlay can appear *after* Grave and mimic
            # the still/dim console. Never type a menu-navigation letter.
            return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        sleep(1.5)
        sender.guard()
        paused = shot("open-paused")
        news = menu_stall_news_overlay_proof(paused)
        evidence["news_overlay_checks"]["open-paused"] = news
        if news["matched"]:
            return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        proof = _console_open_proof(
            original, opened, paused, {"verified": True,
                                       "source": "unobscured_main_menu"})
        evidence["console_open_proof"] = proof
        if proof["reason"] != "OPEN_PROOF":
            return finish("REFUSED", "MAIN_MENU_CONSOLE_NOT_PROVEN")

        for i, char in enumerate(command):
            sender.guard()
            sender.key("Space" if char == " " else char.upper())
            if i + 1 < len(command):
                sleep(0.04)
                sender.guard()
        sender.guard()
        typed = shot("typed")
        news = menu_stall_news_overlay_proof(typed)
        evidence["news_overlay_checks"]["typed"] = news
        if news["matched"]:
            # Some letters may already have gone to the panel, but never
            # send Enter which could select Continue/Load/news content.
            return finish("REFUSED", "MAIN_MENU_NEWS_BLOCKING")
        typed_proof = _console_still_open_proof(
            original["image"], opened["image"], typed)
        evidence["typed_console_proof"] = typed_proof
        if not typed_proof["open"]:
            return finish("REFUSED", "MAIN_MENU_CONSOLE_NOT_PROVEN")
        sender.guard()
        sent_at = time.time()
        sender.key("Enter")
    except ForegroundLost as exc:
        return finish("REFUSED_FOREGROUND", "FOREGROUND_LOST", error=str(exc))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return finish("SEND_ERROR", "CONSOLE_SEND_ERROR",
                      error=f"{type(exc).__name__}: {exc}")
    return finish("SENT", "COC_SUBMITTED", command_at=sent_at)


# ---- opt-in save/reload verification ----------------------------------------------------------

QA_SAVE_NAME = "modopsqasavecheck"
SAVE_CHECK_SAVE_TIMEOUT = 90.0
SAVE_CHECK_LOAD_TIMEOUT = 180.0
SAVE_CHECK_STABLE_SECONDS = 2.0
SAVE_CHECK_POST_SECONDS = 20.0
# What the session gate counts for the two waits. The timeouts above are hang guards (the 1500 modlist wrote
# the save and reloaded it in 5.7 MB / 7.5 s, run 29); counting them made the gate need 462.5 s and skipped
# the release gate with 410.7 s left (run 32), while the hang itself ends the run UNVERIFIED anyway.
SAVE_CHECK_GATE_SAVE_S = 30.0
SAVE_CHECK_GATE_LOAD_S = 60.0


def _qa_save_paths(ctx):
    """Use the same two save locations as modops.backup_saves (local profile and My Games)."""
    return tuple(
        (folder / (QA_SAVE_NAME + ".ess"), folder / (QA_SAVE_NAME + ".skse"))
        for folder in (Path(ctx.ini) / "Saves", Path(ctx.profile_dir) / "saves")
    )


# Stationary night-Riverwood raw-grid movement measured 0.48 over 60 s.
# Requiring >3x that baseline filters ordinary noise while a translucent
# console panel with observed/simulated night delta 2.8-7.3 can be seen.
CONSOLE_STILL_GRID_NOISE = 0.48


CONSOLE_CLOSED_MATCH_MIN_CORR = 0.85
CONSOLE_REQUIRED_WALK_CHECKS = (
    "walk_completed", "walk_grid_changed", "walk_shape_changed",
    "foreground_entire_walk",
)


def _console_closed_reference_proof(reference, before, sender):
    """Tie a closed world to a passed walk and a *prior* frame in this launch.

    No post-walk world motion is required: idle standing is legitimate. Require
    all calibrated walk gates, an owned PID, no sender keystroke since the
    checkpoint, and brightness-invariant structural correlation with the
    verified closed-world reference. Flowing water can change raw luminance
    without introducing a menu or console overlay. Missing or inconsistent
    evidence cannot authorize the first Grave.
    """
    proof = {"verified": False, "grid_delta": None, "grid_correlation": None,
             "min_correlation": CONSOLE_CLOSED_MATCH_MIN_CORR,
             "reason": "CONSOLE_STATE_UNCERTAIN",
             "source": reference.get("source") if isinstance(reference, dict) else None}
    if not isinstance(reference, dict):
        return proof
    checks = reference.get("walk_checks")
    required = {name: isinstance(checks, dict) and
                checks.get(name) is True for name in CONSOLE_REQUIRED_WALK_CHECKS}
    proof["walk_checks"] = required
    if not (reference.get("world_qa_passed") is True and all(required.values())):
        return proof
    if (reference.get("source") not in ("world_qa_final", "pre_load_closed") or
            reference.get("pid") != getattr(sender, "pid", None) or
            type(reference.get("sent_at_checkpoint")) is not int or
            reference["sent_at_checkpoint"] != sender.sent):
        return proof
    if (reference["source"] == "pre_load_closed" and
            reference.get("save_close_verified") is not True):
        return proof
    trusted = reference.get("frame")
    if not (_save_check_world_frame(trusted) and _save_check_world_frame(before)):
        return proof
    try:
        delta = grid_luminance_difference(trusted["image"], before["image"])
        correlation = grid_shape_correlation(trusted["image"], before["image"])
    except (ValueError, TypeError, KeyError, AttributeError):
        return proof
    proof.update(grid_delta=delta, grid_correlation=correlation)
    # Preserve raw delta as diagnostic evidence only; water animation can
    # move it by several luma levels while the camera/HUD structure agrees.
    proof["verified"] = correlation >= CONSOLE_CLOSED_MATCH_MIN_CORR
    if (not proof["verified"] and _postload_console_panel_proof(before)["closed"]):
        # The reference frame is >1 s old and the third-person camera and idle actor keep
        # moving (live L1 run 3: corr 0.64 with no panel; run 9: 0.80 from an idle arm against a
        # wall, world_qa_final). The verified walk or save close, same PID and no input since
        # carry the provenance. The panel detector cannot
        # see game menus/popups, so a fresh no-input native state (menu_blocked false, same
        # PID) must also show a usable 3D world; no native state keeps it uncertain.
        native_world = reference.get("native_world")
        proof["panel_absent"] = True
        proof["native_world_observed"] = bool(callable(native_world) and native_world() is True)
        proof["frame_not_black"] = before["image"]["mean_luma"] >= CONSOLE_FALLBACK_MIN_LUMA
        proof["verified"] = proof["native_world_observed"] and proof["frame_not_black"]
    if proof["verified"]:
        proof["reason"] = "CLOSED_WORLD_REFERENCE_MATCH"
    return proof


def _console_open_proof(before, after, paused, world_closed):
    """Prove a verified closed-world-to-paused-console transition.

    The previously passed same-launch walk and matching world-final frame
    establish that the console was closed *before* Grave, without requiring
    movement from an idle player. After Grave, a visible change and a stable
    pair are required; panel brightness/direction is diagnostic only.
    """
    info = {"direction": "unverified", "grid_delta": None,
            "signed_grid_delta": None, "threshold": None,
            "paused_grid_delta": None,
            "pause_limit": round(3 * CONSOLE_STILL_GRID_NOISE, 3),
            "world_reference": world_closed, "reason": "CONSOLE_STATE_UNCERTAIN"}
    if not world_closed.get("verified"):
        return info
    if not (_save_check_world_frame(before) and _save_check_world_frame(after)):
        info["reason"] = "CONSOLE_NOT_OPEN"
        return info
    if not _save_check_world_frame(paused):
        return info
    try:
        base, shown = _paired_grids(before["image"], after["image"])
        raw_delta = grid_luminance_difference(before["image"], after["image"])
        signed_delta = round(sum(b - a for a, b in zip(base, shown)) / len(base), 3)
        paused_delta = grid_luminance_difference(after["image"], paused["image"])
        mean = before["image"]["mean_luma"]
        threshold = round(max(1.5, min(8.0, 0.12 * mean)), 3)
    except (KeyError, ValueError, TypeError, AttributeError):
        return info
    direction = ("darkening" if signed_delta < -threshold else
                 "brightening" if signed_delta > threshold else "mixed")
    info.update(grid_delta=raw_delta, signed_grid_delta=signed_delta,
                paused_grid_delta=paused_delta, direction=direction,
                threshold=threshold, noise_floor=CONSOLE_STILL_GRID_NOISE)
    if paused_delta > info["pause_limit"]:
        info["reason"] = "CONSOLE_STATE_UNCERTAIN"
    elif raw_delta <= threshold:
        info["reason"] = "CONSOLE_NOT_OPEN"
    else:
        info["reason"] = "OPEN_PROOF"
    return info


def _console_still_open_proof(before_image, opened_image, frame):
    """Avoid a blind save-close Grave unless Enter left the panel visible."""
    proof = {"open": False, "reason": "CONSOLE_STATE_UNCERTAIN"}
    if not _save_check_world_frame(frame):
        return proof
    try:
        baseline, opened = _paired_grids(before_image, opened_image)
        _, current = _paired_grids(before_image, frame["image"])
        cells = [i for i, (a, b) in enumerate(zip(baseline, opened))
                 if abs(a - b) > 3 * CONSOLE_STILL_GRID_NOISE]
        if len(cells) < 12:
            return proof
        contrast = sum(abs(opened[i] - baseline[i]) for i in cells) / len(cells)
        open_error = sum(abs(current[i] - opened[i]) for i in cells) / len(cells)
        baseline_error = sum(abs(current[i] - baseline[i]) for i in cells) / len(cells)
    except (KeyError, ValueError, TypeError, AttributeError):
        return proof
    proof.update(open=open_error < baseline_error and open_error <= contrast * 0.5,
                 panel_cells=len(cells), open_error=round(open_error, 3),
                 baseline_error=round(baseline_error, 3),
                 panel_contrast=round(contrast, 3))
    proof["reason"] = "OPEN_PROOF" if proof["open"] else "CONSOLE_STATE_UNCERTAIN"
    return proof


def _console_closed_proof(before_image, open_image, frame):
    """Colour-independent return-to-world proof on panel-sensitive cells.

    The evidence must return near the original world, whether a console panel
    brightened or darkened it. Unrelated scene changes fail closed.
    """
    verdict = {"closed": False, "reason": "CONSOLE_LEFT_OPEN"}
    if not _save_check_world_frame(frame):
        return dict(verdict, detail="CLOSED_FRAME_UNVERIFIED")
    try:
        original, opened = _paired_grids(before_image, open_image)
        _, current = _paired_grids(before_image, frame["image"])
        cells = [i for i, (a, b) in enumerate(zip(original, opened))
                 if abs(a - b) > 3 * CONSOLE_STILL_GRID_NOISE]
        if len(cells) < 12:
            return dict(verdict, detail="INSUFFICIENT_PANEL_CELLS")
        contrast = sum(abs(original[i] - opened[i]) for i in cells) / len(cells)
        rebound = sum(abs(current[i] - opened[i]) for i in cells) / len(cells)
        before_error = sum(abs(current[i] - original[i]) for i in cells) / len(cells)
        open_error = sum(abs(current[i] - opened[i]) for i in cells) / len(cells)
    except (KeyError, TypeError, ValueError, AttributeError):
        return dict(verdict, detail="INVALID_FRAME_GRID")
    required = max(3 * CONSOLE_STILL_GRID_NOISE, contrast * 0.5)
    closed = (rebound >= required and before_error < open_error and
              before_error <= contrast * 0.5)
    return {"closed": bool(closed), "reason": "CLOSED_VERIFIED" if closed else "CONSOLE_LEFT_OPEN",
            "panel_cells": len(cells), "panel_contrast": round(contrast, 3),
            "rebound": round(rebound, 3), "required_rebound": round(required, 3),
            "baseline_error": round(before_error, 3), "open_error": round(open_error, 3)}


def _postload_console_panel_proof(frame):
    """Detect the console's bottom panel + separator in ONE current frame.

    The reloaded world can be a completely different scene after 20 seconds:
    comparing to pre-load pixels would reject genuine gameplay. Detect only
    the horizontal panel boundary (grid row 4 -> 5), lower-region brightness
    and its three flat rows. Signed contrasts allow dark or bright panels.
    All inputs are the owned-window 16x9 screenshot grid, not OCR or a menu key.
    """
    verdict = {"closed": False, "reason": "CONSOLE_LEFT_OPEN",
               "method": "current_frame_panel_region"}
    if not _save_check_world_frame(frame):
        return dict(verdict, detail="POSTLOAD_FRAME_UNVERIFIED")
    try:
        cells, _ = _paired_grids(frame["image"], frame["image"])
        rows = [sum(cells[i:i + 16]) / 16 for i in range(0, 144, 16)]
        upper = sum(rows[:4]) / 4
        lower = sum(rows[6:]) / 3
        if upper <= 0 or rows[4] <= 0:
            return dict(verdict, detail="INVALID_PANEL_REFERENCE")
        band_ratio = rows[5] / rows[4]
        lower_ratio = lower / upper
        separator = rows[4] - rows[5]
        lower_range = max(rows[6:]) - min(rows[6:])
        flat_limit = max(2.5, lower * 0.2)
        # Dark console in run17: band 0.458, bottom/top 0.208;
        # run16: 0.308 and 0.186. Light translucent panels remain
        # detectable with an inverted separator, independently of scene.
        dark_panel = band_ratio <= 0.72 and lower_ratio <= 0.78
        lighter_panel = (band_ratio <= 0.93 and lower_ratio <= 0.93)
        bright_panel = band_ratio >= 1.3 and lower_ratio >= 1.3
        panel = (abs(separator) >= 3.0 and lower_range <= flat_limit and
                 (dark_panel or lighter_panel or bright_panel))
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError):
        return dict(verdict, detail="INVALID_PANEL_GRID")
    return {"closed": not panel,
            "reason": "CONSOLE_LEFT_OPEN" if panel else "CLOSED_VERIFIED",
            "method": "current_frame_panel_region",
            "separator_step": round(separator, 3),
            "separator_band_ratio": round(band_ratio, 3),
            "bottom_to_top_ratio": round(lower_ratio, 3),
            "bottom_row_range": round(lower_range, 3),
            "bottom_flat_limit": round(flat_limit, 3),
            "panel_detected": bool(panel)}


def _postload_console_proof(frame, pid, read_state, guard):
    panel = _postload_console_panel_proof(frame)
    if read_state is None:
        return panel
    proof = {"closed": False, "reason": "POSTLOAD_NATIVE_STATE_UNVERIFIED",
             "method": "native_world_state", "panel_diagnostic": panel}
    try:
        state = read_state()
        require_desktop_lease("worldqa_postload_state")
        guard()
    except (NativeQAError, ForegroundLost, OSError, ValueError) as exc:
        return dict(proof, error=str(exc))
    proof["native_state"] = state
    if qa_native_world_observed(state, pid):
        proof.update(closed=True, reason="CLOSED_VERIFIED")
    return proof


_QA_MODAL_ANCHOR = base64.b64decode(
    "CQcEAwIDAwMEBwYEBAMEBAUFBgYEAwQEHgYFAwECAgMFCAo8Ojk6BAQEBQUEBAQFBgUGBAICBAMDBgRENGcDAwMDBAQEAwQGKk9PTk5OTk5OTk5OT05OT05OTk9OTk8qBgUEAztBBD5CLgQFBIEGQkJ4gQUEAwYGBoIEYgIDwEJCgHqBVL2BBQSB/wpDGgYFBAUEAwICAgICAgQEAwIEBAMCAgQGBAQFAgPAgQK5wEJ4gUQj/4IDBAMDBQYFBAQGAQExAQEBAgIDBAQEFwUEBAMCAwQDBAQFAgIBAQECAgICAgMEBAQEBAQDBAYEBAQEAwICAgICAgICAgICAgIDAgIDAwUEAwQGAgICAgICAgICAgICAgICAgICAwQEBAMCAgICAgECAgICAgICAgIDAwICAwQDAgMEISk3OzIiHiI5PCgYLT86MBsfIz89IBgaAAAAAAAAAAAAAAAAAAAAAAAAAhIHAQMGAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM")
_QA_SAVE_REFUSAL_ANCHOR = base64.b64decode(
    "PG2Wqq+xsLCtqqinopyWkpScoKChoaCfnpydnJydm5iXmIR8c2xcODFeiJDC2MKgq7qgubG0jIWWk52go6KgoJ2eoKChn5yam5aSjHRQJCAuSLCWmlLIiYWBMo+4cDhyoHuMnqKioqCeoKKjpJ2VnJmVl3RGHRkZLzys1Jahc6ublIysZHJoWqB9iJugoqKgoKOjpKKUjJiOhmw6HRgUEj02ZHeToIGgr6WkpKSjnJmSlJaZnqOjoaKkoqKbiISKdFQuGxgXFBNBPml5mKZ8mrKqp6ampqSinJaVlpyjpaSop6OhkH50Zj4lGhYWFxQR")


def save_refusal_proof(frame):
    """Conservative menu/notification evidence; never changes a PASS criterion.

    Tight region anchors come from run 24's after-enter screenshot. A generic
    central dark dialog is blocking too, but only the known modal allows Enter.
    Missing regional evidence cannot authorize dismissal/retry.
    """
    frame = frame if isinstance(frame, dict) else {}
    image = frame.get("image") if isinstance(frame.get("image"), dict) else {}
    regions = image.get("qa_menu_regions")
    regions = regions if isinstance(regions, dict) else {}
    def numbers(values, count):
        return (isinstance(values, list) and len(values) == count and
                all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 255 for v in values))
    available = (numbers(regions.get("modal"), 384) and numbers(regions.get("notification"), 240) and
                 all(type(regions.get(k)) in (int, float) and math.isfinite(regions[k])
                     for k in ("modal_dark_fraction", "modal_light_fraction", "modal_contrast")))
    if not available:
        regions = {}
    def match(name, anchor):
        values = regions.get(name)
        if (not isinstance(values, list) or len(values) != len(anchor) or
                any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 255 for v in values)):
            return False
        a, b = statistics.mean(anchor), statistics.mean(values)
        denom = math.sqrt(sum((x-a)**2 for x in anchor) * sum((y-b)**2 for y in values))
        corr = sum((x-a)*(y-b) for x, y in zip(anchor, values)) / denom if denom else 0
        return corr >= 0.95 and statistics.mean(abs(x-y) for x, y in zip(anchor, values)) <= 6
    known = match("modal", _QA_MODAL_ANCHOR)
    notification = match("notification", _QA_SAVE_REFUSAL_ANCHOR)
    modal = (known or (regions.get("modal_dark_fraction", 0) >= 0.70 and
                       regions.get("modal_light_fraction", 0) >= 0.02 and
                       regions.get("modal_contrast", 0) >= 10))
    return {"blocked": bool(modal or notification), "modal": bool(modal),
            "known_modal": known, "cannot_save_notification": notification,
            "regions_available": bool(available), "screenshot": frame.get("path"),
            "source": "run24_after_enter_regions"}


class NativeQAError(RuntimeError):
    pass


def _read_native_reply(path):
    """Read a bounded nonce-specific reply with delete sharing on Windows."""
    if os.name != "nt":
        with path.open("rb") as stream:
            data = stream.read(16385)
    else:
        import msvcrt
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                           ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        create.restype = ctypes.c_void_p
        handle = create(str(path), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            kernel.CloseHandle(ctypes.c_void_p(handle))
            raise
        with os.fdopen(fd, "rb") as stream:
            data = stream.read(16385)
    if len(data) > 16384:
        raise NativeQAError("NATIVE_REPLY_OVERSIZED")
    return data.decode("utf-8")


def _native_poll_guard(guard):
    """Mark a focus/budget-only callback as safe while a request is pending."""
    def guarded():
        return guard()
    guarded.native_poll_guard = guarded
    return guarded


class NativeQAControl:
    """Fixed-command, PID/nonce-correlated main-thread bridge; no console text."""
    COMMANDS = {"prepare", "state", "flames", "bow", "healing", "book", "open_book",
                "shout", "equip", "activate", "equipment_restore", "restore",
                "combat_quiet", "spot", "camera_frame", "camera_unframe",
                "camera_los", "yaw_step",
                # T8a combat group, face close-ups and frame-time sampler (all argument-free)
                "combat_spawn", "combat_engage", "combat_heal", "combat_hp1", "combat_remove",
                "combat_horse", "combat_mount", "combat_dodge", "combat_weapon_1h", "combat_weapon_2h",
                "combat_weapon_unarmed", "face_dummy", "face_alvor", "face_sigrid", "face_end",
                "perf_start", "perf_stop", "perf_sample", "perf_reset", "vista_lock", "vista_release",
                # L3 stability pass: collision off + speedmult 250 with readback
                "l3_fly_on", "l3_fly_off"}

    def __init__(self, ctx, pid, *, clock=None, sleep=None, launched_at=None):
        self.pid = pid
        self.request_path = Path(ctx.ini) / "SKSE" / f"ModOpsQACoc-{pid}.request"
        self.reply_path = self.request_path.with_suffix(".reply")
        self.log_path = Path(ctx.ini) / "SKSE" / COC_LOG
        self.launched_at = launched_at
        self.clock, self.sleep = clock or time.monotonic, sleep or time.sleep
        self.started, self.ids, self.receipts = False, set(), []
        self.latencies_s = []
        self.reply_timeouts = 0
        self.stage_timings = []

    def session_expiry_restore(self):
        """The plugin's own verified restore at its fixed control-session expiry, or None.

        After expiry the plugin answers no request, so this log proof is the only one left."""
        if self.launched_at is None:
            return None
        try:
            if self.log_path.stat().st_mtime < self.launched_at:
                return None
            lines = self.log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return None
        return native_session_expiry_restore(lines)

    def reply_for(self, ident):
        return self.reply_path.with_name(self.reply_path.name + "." + ident)

    def request(self, command, *, guard=None, timeout=NATIVE_REQUEST_TIMEOUT_S):
        timings = {"command": command, "preflight_s": None, "write_s": 0.0,
                   "first_read_s": None, "reply_read_s": 0.0, "reply_observed_s": None,
                   "guard_total_s": 0.0, "guard_calls": 0, "guard_samples_s": [],
                   "result": "ERROR"}
        start = self.clock()
        timings["started_monotonic_s"] = start
        try:
            return self._request(command, guard=guard, timeout=timeout, timings=timings)
        except (NativeQAError, OSError, ValueError) as exc:
            timings["error"] = str(exc)
            raise
        finally:
            timings["elapsed_s"] = round(max(0.0, self.clock() - start), 3)
            for key in ("preflight_s", "write_s", "first_read_s", "reply_read_s", "reply_observed_s", "guard_total_s"):
                if timings[key] is not None:
                    timings[key] = round(timings[key], 3)
            self.stage_timings.append(timings)

    def _request(self, command, *, guard, timeout, timings):
        preflight_start = self.clock()
        if command not in self.COMMANDS:
            raise NativeQAError("NATIVE_COMMAND_REFUSED")
        for path in (self.request_path, self.reply_path):
            _save_check_no_symlinks(path)
        if not self.started and any(p.exists() for p in (self.request_path, self.reply_path)):
            raise NativeQAError("NATIVE_CHANNEL_ALREADY_EXISTS")
        self.started = True
        ident = uuid.uuid4().hex
        timings["request_id"] = ident
        reply_path = self.reply_for(ident)
        _save_check_no_symlinks(reply_path)
        if reply_path.exists():
            raise NativeQAError("NATIVE_REPLY_ALREADY_EXISTS")
        self.ids.add(ident)
        timings["preflight_s"] = max(0.0, self.clock() - preflight_start)
        next_guard = self.clock()
        def check_guard(callback):
            nonlocal next_guard
            if callback and self.clock() >= next_guard:
                start = self.clock()
                try:
                    callback()
                finally:
                    elapsed = max(0.0, self.clock() - start)
                    timings["guard_total_s"] += elapsed
                    timings["guard_samples_s"].append(round(elapsed, 3))
                    timings["guard_calls"] += 1
                    next_guard = self.clock() + 1.0
        # An arbitrary guard may perform blocking health checks. Run it before
        # publishing and start the transport timeout after it has completed.
        check_guard(guard)
        deadline = self.clock() + timeout
        while True:
            check_guard(guard)
            write_start = self.clock()
            try:
                if require_desktop_lease("worldqa_native_request") is not None:
                    check_guard(guard)
                try:
                    atomic_replace_bytes(self.request_path, f"{ident} {command}\n".encode("ascii"), make_parents=True)
                finally:
                    timings["write_s"] += max(0.0, self.clock() - write_start)
                written_at = self.clock()
                break
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33):
                    raise
                if self.clock() >= deadline:
                    raise NativeQAError("NATIVE_REQUEST_PUBLISH_TIMEOUT") from exc
                self.sleep(min(.05, max(0, deadline-self.clock())))
        poll_guard = getattr(guard, "native_poll_guard", None)
        final_read = False
        while True:
            read_start = self.clock()
            if timings["first_read_s"] is None:
                timings["first_read_s"] = max(0.0, read_start - written_at)
            try:
                reply = json.loads(_read_native_reply(reply_path))
            except (FileNotFoundError, json.JSONDecodeError):
                reply = {}
            finally:
                timings["reply_read_s"] += max(0.0, self.clock() - read_start)
            if not isinstance(reply, dict):
                raise NativeQAError("NATIVE_REPLY_MALFORMED")
            if reply.get("request_id") == ident:
                if (reply.get("schema") != "modops.qa-control.v1" or reply.get("pid") != self.pid or
                        reply.get("command") != command or type(reply.get("ok")) is not bool):
                    raise NativeQAError("NATIVE_REPLY_IDENTITY_UNVERIFIED")
                self.receipts.append(reply)
                timings["reply_observed_s"] = max(0.0, self.clock() - written_at)
                self.latencies_s.append(timings["reply_observed_s"])
                timings["result"] = "REPLY"
                return reply
            if self.clock() >= deadline:
                if not final_read:
                    final_read = True
                    continue  # Re-open after the deadline, even after descheduling.
                self.reply_timeouts += 1
                timings["result"] = "TIMEOUT"
                raise NativeQAError("NATIVE_REPLY_TIMEOUT")
            if poll_guard and self.clock() >= next_guard:
                check_guard(poll_guard)
                continue  # Always read again, even if the guard passed the deadline.
            self.sleep(min(.05, max(0, deadline - self.clock())))

    def await_state(self, reply, predicate, *, guard=None, timeout=12, retry_timeouts=False):
        deadline = self.clock() + timeout
        while not predicate(reply):
            if self.clock() >= deadline:
                raise NativeQAError("NATIVE_STATE_UNVERIFIED")
            self.sleep(0.1)
            try:
                reply = self.request("state", guard=guard, timeout=min(NATIVE_REQUEST_TIMEOUT_S, max(0.05, deadline-self.clock())))
            except NativeQAError as exc:
                if not retry_timeouts or str(exc) not in ("NATIVE_REPLY_TIMEOUT", "NATIVE_REQUEST_PUBLISH_TIMEOUT"):
                    raise
        return reply

    def restore(self, *, alive):
        if not self.started:
            return {"status": "NOT_REQUIRED"}
        if not alive():
            return {"status": "PROCESS_GONE", "memory_state": "discarded_with_owned_process"}
        # An expired session cannot change state any more and answers nothing: its own
        # verified restore is the proof, without waiting for a reply that never comes.
        expired = self.session_expiry_restore()
        if expired is not None:
            return {"status": "VERIFIED", "source": "NATIVE_SESSION_EXPIRY_RESTORE", "evidence": expired}
        try:
            reply = self.await_state(self.request("restore"), lambda s:
                s.get("ok") is True and s.get("restored") is True and s.get("equipment_restored") is True and
                type(s.get("original_protected")) is bool and type(s.get("original_tutorials")) is bool and
                s.get("protected") == s["original_protected"] and s.get("tutorials_disabled") == (not s["original_tutorials"]))
            return {"status": "VERIFIED", "state": reply}
        except (NativeQAError, OSError, ValueError) as exc:
            expired = self.session_expiry_restore()
            if expired is not None:
                return {"status": "VERIFIED", "source": "NATIVE_SESSION_EXPIRY_RESTORE",
                        "error": str(exc), "evidence": expired}
            return {"status": "UNVERIFIED", "error": str(exc)}

    def cleanup(self):
        errors = []
        replies = [self.reply_for(ident) for ident in self.ids]
        for path in [self.request_path, self.reply_path] + replies + [p.with_name(p.name + ".tmp") for p in replies]:
            try:
                _save_check_no_symlinks(path)
                if path.is_file():
                    text = path.read_text(encoding="utf-8")
                    owned = (text.split(" ", 1)[0] in self.ids if path == self.request_path else
                             json.loads(text).get("request_id") in self.ids)
                    if not owned:
                        raise ValueError("foreign control file preserved")
                    path.unlink()
            except (OSError, ValueError) as exc:
                errors.append(f"{path}: {exc}")
        return errors


def save_native_state_with_focus_recovery(sender, native, recovery, health_check, stamp):
    """Read post-load native evidence after at most one policy-checked focus return.

    Never sends gameplay keys, never clears a failed lease or owner input;
    refusal propagates to the existing UNVERIFIED save-check proof.
    """
    try:
        sender.guard()
    except ForegroundLost as lost:
        if recovery is None or lost.owner_input_at_loss:
            raise
        restored = recovery.wait(
            check=health_check, limit_s=FOCUS_RETURN_S, stamp=stamp, phase="save_check",
            owner_input_at_loss=lost.owner_input_at_loss,
            injected_tick=getattr(sender, "_last_injected_tick", None))
        if restored.get("back") is not True or restored.get("failure"):
            raise
        sender.guard()
    return native.request("state", guard=_native_poll_guard(sender.guard))


def qa_native_ready(state, *, allow_combat=False):
    return (state.get("ok") is True and state.get("ready") is True and state.get("protected") is True and
            state.get("tutorials_disabled") is True and state.get("bindings_standard") is True and
            (allow_combat or state.get("in_combat") is False) and state.get("menu_blocked") is False)


def qa_attack_events_live(state):
    return type(state.get("attack_events")) is int and state["attack_events"] > 0


def qa_attack_evidence(power, base, state):
    """A fresh attack graph event after the request, or a fresh attack_state 0 -> >0 (A1c rule)."""
    key = "power_attack_events" if power else "attack_events"
    count = state.get(key)
    if type(count) is int and count > (base.get(key) if type(base.get(key)) is int else 0):
        return True
    attack = state.get("attack_state")
    return base.get("attack_state") == 0 and type(attack) is int and attack > 0


def qa_controls_on(state):
    """Jump, ready-weapon and sprint input are not switched off (an unknown value passes).

    L1 run 35: right after the spot teleport these three went false for ~10 s while movement stayed on,
    and the F presses sent meanwhile were swallowed. Cause not identified (see RESULT-R35 round 2)."""
    return all(state.get(k) is not False for k in ("jump_input_enabled", "ready_weapon_input_enabled",
                                                   "sprint_input_enabled"))


def qa_input_ready(state, *, allow_latched=False):
    """Safe moment for any action or combat input: idle, steady and no menu open.

    Shared by action QA and combat QA (L1 run 11 pressed into a latched attack_state and an open combat).
    `allow_latched`: a kDraw that stopped moving is not a swing in progress, so it does not block inputs."""
    attack = state.get("attack_state")
    age = state.get("attack_event_age_ms")
    if type(age) is int and 0 <= age < ATTACK_EVENT_QUIET_MS:
        return False
    # Once graph events arrive they judge the swing; a non-zero attack_state alone no longer blocks.
    live = qa_attack_events_live(state)
    return ((attack == 0 or ((allow_latched or live) and type(attack) is int and attack > 0))
            and state.get("staggered") is False
            and state.get("menu_blocked") is False
            and not any(v for k, v in state.items() if k.endswith("_menu_open")))


def qa_native_world_observed(state, pid):
    """Require usable 3D player state from the current native control channel."""
    if not isinstance(state, dict) or type(pid) is not int or pid <= 0:
        return False
    first = state.get("first_person")
    third = state.get("third_person")
    return (type(state.get("pid")) is int and state["pid"] == pid
            and state.get("schema") == "modops.qa-control.v1"
            and state.get("command") == "state" and isinstance(state.get("request_id"), str)
            and re.fullmatch(r"[0-9a-f]{32}", state["request_id"]) is not None
            and all(state.get(key) is True for key in
                    ("ok", "ready", "control_map_present", "movement_controls_enabled"))
            and state.get("menu_blocked") is False
            and type(first) is bool and type(third) is bool and first != third)


def qa_native_restored_ready(state):
    """Verify original player settings and the same input/combat gates before saving."""
    return (state.get("ok") is True and state.get("ready") is True and
            state.get("restored") is True and state.get("equipment_restored") is True and
            type(state.get("original_protected")) is bool and
            type(state.get("original_tutorials")) is bool and
            type(state.get("protected")) is bool and type(state.get("tutorials_disabled")) is bool and
            state.get("protected") == state["original_protected"] and
            state.get("tutorials_disabled") == (not state["original_tutorials"]) and
            state.get("bindings_standard") is True and state.get("in_combat") is False and
            state.get("menu_blocked") is False)


def protect_qa_player(sender, arrival, capture, *, native=None):
    """Set and read back VERIFY state; never toggle invulnerability."""
    result = {"status": "REFUSED", "command": "prepare", "claim": "qa_state_isolation_only"}
    if native is None or not _save_check_world_frame(arrival):
        return dict(result, reason="NATIVE_SETUP_UNAVAILABLE")
    try:
        sender.guard()
        focus_guard = _native_poll_guard(sender.guard)
        reply = native.request("prepare", guard=focus_guard)
        # Protection is established before the startup-quiet gate. A hostile
        # Riverwood spawn can trigger combat between prepare and its readback;
        # do not reject the *protection* setup before the combat recovery gate
        # has a chance to run. No action is authorized here: the later strict
        # native startup gate still requires in_combat=false and camera proof.
        reply = native.await_state(reply, lambda s:
            s.get("ok") is True and s.get("ready") is True and
            s.get("protected") is True and s.get("tutorials_disabled") is True and
            s.get("bindings_standard") is True and s.get("menu_blocked") is False and
            s.get("sword_right") is True and s.get("left_empty") is True,
            guard=focus_guard)
        reason = ("NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING" if
                  reply.get("in_combat") is True else "NATIVE_STATE_VERIFIED")
        return dict(result, status="SENT", reason=reason, state=reply)
    except (NativeQAError, ForegroundLost, OSError) as exc:
        return dict(result, reason="NATIVE_STATE_UNVERIFIED", error=str(exc))


def qa_camera_zoom_framed(state):
    """True when native state shows the QA-pinned, settled, farthest third-person zoom."""
    if not isinstance(state, dict) or state.get("zoom_valid") is not True             or state.get("zoom_framed_by_qa") is not True:
        return False
    target, current = state.get("zoom_target"), state.get("zoom_current")
    if any(type(v) not in (int, float) or isinstance(v, bool) or not math.isfinite(v)
           for v in (target, current)):
        return False
    return target >= CAMERA_FRAME_ZOOM_MIN and abs(current - target) <= CAMERA_ZOOM_SETTLE_EPS


def qa_camera_framed(state):
    """Zoom framed (see qa_camera_zoom_framed) and a pitch that does not look up."""
    if not qa_camera_zoom_framed(state) or state.get("third_person") is not True:
        return False
    pitch = state.get("pitch")
    if type(pitch) not in (int, float) or isinstance(pitch, bool) or not math.isfinite(pitch):
        return False
    return CAMERA_FRAME_PITCH_MIN <= pitch <= CAMERA_FRAME_PITCH_MAX


def qa_at_spot(state, *, check_yaw=True):
    """True when native state puts the player at the fixed QA spot (with tolerance)."""
    if not isinstance(state, dict):
        return False
    values = {key: state.get(key) for key in ("pos_x", "pos_y", "pos_z", "yaw")}
    if any(type(v) not in (int, float) or isinstance(v, bool) or not math.isfinite(v)
           for v in values.values()):
        return False
    if math.hypot(values["pos_x"] - QA_SPOT["x"], values["pos_y"] - QA_SPOT["y"]) > QA_SPOT_XY_TOLERANCE:
        return False
    if abs(values["pos_z"] - QA_SPOT["z"]) > QA_SPOT_Z_TOLERANCE:
        return False
    if check_yaw:
        delta = (values["yaw"] - QA_SPOT["yaw"] + math.pi) % (2 * math.pi) - math.pi
        if abs(delta) > QA_SPOT_YAW_TOLERANCE:
            return False
    return True


class ActionQAError(RuntimeError):
    def __init__(self, reason, status="UNVERIFIED"):
        super().__init__(reason)
        self.status = status


def action_log_baseline(ctx):
    """Snapshot in-game logs immediately before actions, recording read failures."""
    result = {}
    for name in ("skse64.log", COC_LOG, "OpenAnimationReplacer.log"):
        path = Path(ctx.ini) / "SKSE" / name
        try:
            data = path.read_bytes()
            result[name] = data if len(data) <= 8_000_000 else None
        except FileNotFoundError:
            result[name] = b""
        except OSError as exc:
            result[name] = {"path": str(path), "error": str(exc), "type": type(exc).__name__}
    return result


def _apply_log_gates(ctx, res, launched_at, finish):
    """After the game has closed: OAR, Pandora, BDI and TDM log gates for this run only.

    Recorded under res["log_gates"]; only a blocking gate turns a PASS into UNVERIFIED. Never raises."""
    if not launched_at or res.get("game_closed") is False:
        res["log_gates"] = {"status": "N/A", "reason": "GAME_CLOSE_UNVERIFIED", "blockers": []}
        return
    import modops_loggates
    try:
        gates = modops_loggates.evaluate_run(ctx, launched_at)
    except Exception as exc:  # a broken gate must not hide the run result
        gates = {"status": "UNVERIFIED", "reason": "LOG_GATES_UNVERIFIED",
                 "blockers": ["LOG_GATES_UNVERIFIED"],
                 "error": f"{type(exc).__name__}: {exc}"}
    try:  # E4: VERIFY only (this probe is never PLAY); the Papyrus gate needs VERIFY's logging
        modops_loggates.merge_e4(gates, modops_loggates.evaluate_e4(ctx, launched_at))
    except Exception as exc:  # an unreadable E4 gate is UNVERIFIED, never a hidden PASS
        gates["e4_error"] = f"{type(exc).__name__}: {exc}"
        gates["e4_unverified"] = ["E4_ERROR"]  # reported, never a silent PASS (E9 counts it NOT_DONE)
    res["log_gates"] = gates
    for line in modops_loggates.summary_lines(gates):
        print(line)
    if gates.get("blockers") and res.get("status") == "PASS":
        finish(gates["reason"], status="UNVERIFIED")


def action_runtime_logs(ctx, launched_at, baseline):
    """Only enabled runtime components require current-launch logs; generators are separate."""
    from modops_conflicts import profile_mods
    plugins = {p.name.casefold() for name, enabled in profile_mods(ctx.profile_dir) if enabled
               for p in (Path(ctx.mo2) / "mods" / name / "SKSE" / "Plugins").glob("*.dll")}
    # Unmanaged game-root plugins also participate in the winning runtime.
    plugins.update(p.name.casefold() for p in
                   (Path(ctx.game) / "Data" / "SKSE" / "Plugins").glob("*.dll"))
    required = {"SKSE": "skse64.log", "ModOpsQACoc": COC_LOG}
    if "openanimationreplacer.dll" in plugins:
        required["OpenAnimationReplacer"] = "OpenAnimationReplacer.log"
    result = {"components": {}, "errors": [], "warnings": [], "missing": [],
              "generators": {"status": "N/A", "reason": "generation_phase_evidence"}}
    if "OpenAnimationReplacer" not in required:
        result["components"]["OpenAnimationReplacer"] = {"status": "N/A", "reason": "not_enabled"}
        old = baseline.get("OpenAnimationReplacer.log")
        if isinstance(old, dict):
            result["components"]["OpenAnimationReplacer"]["baseline_error"] = old
    for component, filename in required.items():
        path = Path(ctx.ini) / "SKSE" / filename
        row = {"path": str(path), "status": "UNVERIFIED", "errors": [], "warnings": []}
        old = baseline.get(filename)
        if isinstance(old, dict):
            row["baseline_error"] = old
        try:
            info = path.stat()
            if info.st_mtime < launched_at:
                raise ValueError("STALE_LOG")
            if info.st_size > 8_000_000:
                raise ValueError("LOG_EXCEEDS_REVIEW_BOUND")
            data = path.read_bytes()
            if old is None or isinstance(old, dict):
                raise ValueError("LOG_BASELINE_UNVERIFIED")
            full_text = data.decode("utf-8-sig", errors="replace")
            if component == "SKSE":
                marker = "SKSE64 runtime: initialize"
                if marker not in full_text:
                    raise ValueError("CURRENT_LAUNCH_MARKER_MISSING")
            if not full_text.strip():
                raise ValueError("EMPTY_LOG")
            if not data.startswith(old):
                raise ValueError("ACTION_LOG_CHANGED_SINCE_BASELINE")
            appended = data[len(old):]
            boundary = old.rsplit(b"\n", 1)[-1] if old and not old.endswith(b"\n") else b""
            if boundary and not appended:
                raise ValueError("ACTION_LOG_BASELINE_LINE_INCOMPLETE")
            # Classify the whole boundary line when it spans the snapshot, not
            # just the appended suffix; older complete lines remain excluded.
            text = (boundary + appended).decode("utf-8-sig", errors="replace")
            for line in text.splitlines():
                level = re.search(r"\[(trace|debug|info|warn(?:ing)?|error|critical|fatal|[TDIWECF])\]", line, re.I)
                severity = level.group(1).lower() if level else None
                if severity in ("w", "warn", "warning"):
                    row["warnings"].append(line[:500])
                elif severity in ("e", "c", "f", "error", "critical", "fatal") or (
                        severity is None and re.search(r"\b(error|fatal|exception|failed)\b", line, re.I)):
                    row["errors"].append(line[:500])
            row["errors"] = row["errors"][:30]
            row["warnings"] = row["warnings"][:30]
            if boundary and b"\n" not in appended and not row["errors"]:
                row["error"] = "ACTION_LOG_BASELINE_LINE_INCOMPLETE"
                result["missing"].append(component)
            else:
                row["status"] = "FAIL" if row["errors"] else "PASS"
            result["errors"].extend({"component": component, "line": line} for line in row["errors"])
            result["warnings"].extend({"component": component, "line": line} for line in row["warnings"])
        except (OSError, ValueError) as exc:
            row["error"] = str(exc)
            result["missing"].append(component)
        result["components"][component] = row
    result["status"] = "FAIL" if result["errors"] else "UNVERIFIED" if result["missing"] else "PASS"
    return result


def _skyrim_pid_alive(pid, enumerate_pids):
    """Fresh PID/name check; fall back to tasklist when Windows cannot prove it."""
    if os.name != "nt":
        return pid in enumerate_pids()
    from ctypes import wintypes
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD,
                                                      wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
        kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(0x1000 | 0x00100000, False, pid)
        if not handle:
            return pid in enumerate_pids()
        try:
            status = kernel.WaitForSingleObject(handle, 0)
            if status == 0:
                return False
            if status != 0x102:
                return pid in enumerate_pids()
            size = wintypes.DWORD(32768)
            path = ctypes.create_unicode_buffer(size.value)
            if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                return pid in enumerate_pids()
            status = kernel.WaitForSingleObject(handle, 0)
            if status == 0:
                return False
            if status != 0x102:
                return pid in enumerate_pids()
            return Path(path.value).name.casefold() == "skyrimse.exe"
        finally:
            kernel.CloseHandle(handle)
    except (OSError, AttributeError, ValueError):
        return pid in enumerate_pids()


def run_action_qa(sender, native, *, capture, health_check, process_alive,
                  window_state, logs, clock=None, sleep=None, health_and_process=None,
                  defer_equipment_restore=False, place_spot=False, pin_camera=False):
    """Exercise fixed VERIFY actions, collect a short sequence, never certify animation quality.

    The bounded work deadline accommodates 30+ sequential state reads. Capture runs
    without input on a daemon worker during holds; the input owner keeps guarding
    focus and always releases held keys/buttons, even on timeout or interruption.
    """
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    # An attack that wakes a bystander (L1 run 11, power_attack) opens combat; the protected player
    # takes no harm and the later save check clears it with combat_quiet, so no row needs it closed.
    # Combat that was already open when the run began (no calm read yet) still blocks every row.
    calm_seen = []
    attack_seen = [None, None]  # [value, first seen at] of the current non-zero attack_state

    def attack_latched(s):
        value = s.get("attack_state")
        if type(value) is not int or value <= 0:
            attack_seen[:] = [None, None]
            return False
        if attack_seen[0] != value:
            attack_seen[:] = [value, clock()]
        return clock() - attack_seen[1] >= ATTACK_LATCH_S

    def action_ready(s):
        if qa_native_ready(s):
            calm_seen.append(True)
            return True
        return bool(calm_seen) and qa_native_ready(s, allow_combat=True)
    started = clock()
    result = {"status": "UNVERIFIED", "claim": "exercised_actions_observed_stability",
              "animation_review": "REVIEW_REQUIRED", "balance_review": "N/A_QA_PROTECTION",
              "groups": [], "frame_sequence": [], "limit_s": ACTION_QA_BUDGET_S}
    row, pending, previous = None, None, None
    latency_start = len(getattr(native, "latencies_s", ()))
    timeouts_start = getattr(native, "reply_timeouts", 0)
    stages_start = len(getattr(native, "stage_timings", ()))
    guard_timings = {}
    last_heavy_guard = None

    def timed(name, function):
        start = clock()
        try:
            return function()
        finally:
            elapsed = max(0.0, clock() - start)
            item = guard_timings.setdefault(name, {"count": 0, "total_s": 0.0, "max_s": 0.0, "samples_s": []})
            item["count"] += 1
            item["total_s"] += elapsed
            item["max_s"] = max(item["max_s"], elapsed)
            item["samples_s"].append(round(elapsed, 3))

    def guard_impl():
        nonlocal last_heavy_guard
        if clock() - started >= ACTION_QA_BUDGET_S:
            raise ActionQAError("ACTION_TIME_BUDGET")
        if last_heavy_guard is None or clock() - last_heavy_guard >= 1.0:
            if health_and_process is not None:
                failed, alive = timed("health_and_process", health_and_process)
            else:
                failed = timed("health_check", health_check)
                alive = not failed and timed("process_alive", process_alive)
            if failed or not alive:
                raise ActionQAError("GAME_HEALTH_FAILED", "FAIL")
            if timed("window_state", window_state).get("hung") is True:
                raise ActionQAError("ACTION_WINDOW_HUNG", "FAIL")
            last_heavy_guard = clock()
        timed("focus_guard", sender.guard)

    def guard():
        return timed("guard", guard_impl)

    def native_focus_check():
        if clock() - started >= ACTION_QA_BUDGET_S:
            raise ActionQAError("ACTION_TIME_BUDGET")
        timed("focus_guard", sender.guard)
    native_guard = _native_poll_guard(native_focus_check)

    def completion_safety():
        # A reply may arrive after the last periodic check. PASS requires a
        # fresh check, regardless of the normal heavy-guard cadence.
        nonlocal last_heavy_guard
        if clock() - started >= ACTION_QA_BUDGET_S:
            raise ActionQAError("ACTION_TIME_BUDGET")
        if health_and_process is not None:
            failed, alive = timed("health_and_process", health_and_process)
            no_crash = not failed
        else:
            alive = timed("process_alive", process_alive)
            no_crash = not timed("health_check", health_check)
        window = timed("window_state", window_state)
        if window.get("hung") is True:
            raise ActionQAError("ACTION_WINDOW_HUNG", "FAIL")
        if window.get("window_found") is not True or window.get("hung") is not False:
            raise ActionQAError("ACTION_RESPONSIVENESS_UNVERIFIED")
        if not alive or not no_crash:
            raise ActionQAError("GAME_HEALTH_FAILED", "FAIL")
        timed("focus_guard", sender.guard)
        last_heavy_guard = clock()
        return {"process_alive": alive, "no_new_crash": no_crash, "window": window}

    def state(command="state", predicate=None, *, observe_timeout=12, retry_timeouts=False,
              request_guard=None, criterion=None, until=None):
        request_guard = request_guard or guard
        request_guard()
        deadline = min(started + ACTION_QA_BUDGET_S, clock() + observe_timeout) if predicate else None
        if until is not None:
            deadline = min(deadline, until)
            if clock() >= deadline:
                raise ActionQAError("ACTION_OBSERVATION_DEADLINE")
        stage_index = len(getattr(native, "stage_timings", ()))
        observed_ids = set()
        def observe(reply):
            attack_latched(reply)  # every fresh reply feeds the latch timer
            ident = reply.get("request_id")
            if row is not None and reply and (not ident or ident not in observed_ids):
                row["state_samples"].append({"t_s": round(clock()-started, 3),
                    "request_id": ident, "sprinting": reply.get("sprinting"),
                    "running": reply.get("running"),
                    "sprint_scan": reply.get("sprint_scan"),
                    "moving_forward": reply.get("moving_forward"), "walking": reply.get("walking"),
                    "sneaking": reply.get("sneaking"), "swimming": reply.get("swimming"),
                    "sitting": reply.get("sitting"), "staggered": reply.get("staggered"),
                    "control_map_present": reply.get("control_map_present"),
                    "movement_controls_enabled": reply.get("movement_controls_enabled"),
                    "jump_input_enabled": reply.get("jump_input_enabled"),
                    "sprint_input_enabled": reply.get("sprint_input_enabled"),
                    "movement_controls_disabled": (not reply["movement_controls_enabled"]
                        if reply.get("control_map_present") is True and type(reply.get("movement_controls_enabled")) is bool else None),
                    "stamina_valid": reply.get("stamina_valid"), "stamina_current": reply.get("stamina_current"),
                    "stamina_max": reply.get("stamina_max"),
                    "stamina_depleted": (reply["stamina_current"] <= 0
                        if reply.get("stamina_valid") is True and type(reply.get("stamina_current")) in (int, float)
                        and math.isfinite(reply["stamina_current"]) else None),
                    "first_person": reply.get("first_person"), "third_person": reply.get("third_person"),
                    "weapon_drawn": reply.get("weapon_drawn"),
                    "ready_weapon_input_enabled": reply.get("ready_weapon_input_enabled"),
                    "camera": reply.get("camera"),
                    "airborne": reply.get("airborne"), "position": reply.get("position"),
                    "command": reply.get("command", command), "result": "REPLY"})
                if ident:
                    observed_ids.add(ident)
            return predicate(reply) if predicate else True
        try:
            try:
                reply = native.request(command, guard=native_guard,
                                       timeout=min(NATIVE_REQUEST_TIMEOUT_S, max(.05, (deadline or started + ACTION_QA_BUDGET_S)-clock())))
            except NativeQAError as exc:
                if not retry_timeouts or str(exc) not in ("NATIVE_REPLY_TIMEOUT", "NATIVE_REQUEST_PUBLISH_TIMEOUT"):
                    raise
                reply = {}
            if predicate:
                reply = native.await_state(reply, observe, guard=native_guard,
                    timeout=max(0, deadline-clock()), retry_timeouts=retry_timeouts)
            else:
                observe(reply)
                if not action_ready(reply):
                    # Fresh requests, bounded; a read that stays unready falls through to the hard fail below.
                    try:
                        reply = native.await_state(reply, lambda r: observe(r) and action_ready(r),
                            guard=native_guard, timeout=NATIVE_READY_WAIT_S, retry_timeouts=True)
                    except NativeQAError as exc:
                        if str(exc) != "NATIVE_STATE_UNVERIFIED":
                            raise
            if not action_ready(reply):
                if row is not None:
                    row["failing_criterion"] = "native_ready"
                raise ActionQAError("NATIVE_ACTION_STATE_UNVERIFIED")
            return reply
        except (NativeQAError, ActionQAError):
            if row is not None:
                row.setdefault("failing_criterion", criterion or ("state_predicate" if predicate else "native_ready"))
            raise
        finally:
            if row is not None:
                for stage in list(getattr(native, "stage_timings", ()))[stage_index:]:
                    if stage.get("result") != "REPLY":
                        row["state_samples"].append({"t_s": round(stage.get("started_monotonic_s", clock()) +
                            stage.get("elapsed_s", 0) - started, 3), "request_id": stage.get("request_id"),
                            "sprinting": None, "airborne": None, "position": None,
                            "running": None,
                            "sprint_scan": None,
                            "first_person": None, "third_person": None, "camera": None,
                            "command": stage.get("command"), "result": stage.get("result"),
                            "error": stage.get("error")})
                row["state_samples"].sort(key=lambda sample: sample["t_s"])

    def start_capture(label):
        box = {}
        def worker():
            try:
                box["frame"] = capture("action-" + label)
            except Exception as exc:
                box["frame"] = {"error": str(exc)}
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        return thread, box

    def get_capture(job):
        thread, box = job
        deadline = min(started+ACTION_QA_BUDGET_S, clock()+3.5)
        while thread.is_alive() and clock() < deadline:
            guard()
            thread.join(.05)
            # Join uses real time; fake clocks must also advance in offline tests.
            if thread.is_alive():
                sleep(.01)
        if thread.is_alive():
            raise ActionQAError("ACTION_CAPTURE_TIMEOUT")
        frame = box.get("frame")
        if not _save_check_world_frame(frame) or frame.get("error"):
            raise ActionQAError("ACTION_SCREENSHOT_UNREADABLE")
        return frame

    def held():
        nonlocal pending
        sprint_deadline = deadline if row["name"] == "jump_sprint" else None
        def held_focus_guard():
            if clock() - started >= ACTION_QA_BUDGET_S:
                raise ActionQAError("ACTION_TIME_BUDGET")
            timed("focus_guard", sender.guard)
        active_guard = held_focus_guard if row["name"] == "jump_sprint" else guard
        active_guard()
        tap = {"at": clock(), "count": 0}
        def maybe_retap(s):
            # The sprint press can be ignored when it lands before the game starts
            # moving (observed: W down 5.89s, sprint 6.22s, first native movement
            # 6.70s, never sprinting). While natively moving and still not sprinting,
            # press the held sprint key again; sprinting_true stays mandatory.
            retap = getattr(sender, "retap", None)
            scan = row["input"][-1].get("sprint_scan") if row["input"] else None
            if (not callable(retap) or type(scan) is not int or s.get("moving_forward") is not True
                    or tap["count"] >= SPRINT_MAX_RETAPS or clock() - tap["at"] < SPRINT_RETAP_S
                    or clock() >= sprint_deadline - .3):
                return
            active_guard()
            retap(scan)
            tap["at"], tap["count"] = clock(), tap["count"] + 1
            row["sprint_retaps"] = tap["count"]
        # One photograph per action group, taken mid-action while the camera is still
        # level (the pitch is set once before the group and never driven by feedback).
        def active(s):
            name = row["name"]
            if name == "jump_sprint":
                if s and not action_ready(s):
                    raise ActionQAError("NATIVE_ACTION_STATE_UNVERIFIED")
                # The mailbox's final read can return a real but late reply.
                if s.get("sprinting") is True and clock() > sprint_deadline:
                    raise ActionQAError("SPRINT_OBSERVATION_DEADLINE")
                if s.get("sprinting") is not True:
                    maybe_retap(s)
                return s.get("sprinting") is True
            if name == "block":
                return s.get("blocking") is True
            if name == "flames":
                return s.get("casting_flames") is True
            return qa_attack_evidence(name == "power_attack", row.get("attack_base") or {}, s)
        row["during"] = state(predicate=active, until=sprint_deadline,
                              retry_timeouts=row["name"] == "jump_sprint", request_guard=active_guard,
                              criterion="sprinting_true" if row["name"] == "jump_sprint" else row["name"] + "_active")
        if pending is None:
            pending = start_capture(row["name"])

    def level_camera(target_pitch, *, tolerance=.13, current=None):
        """Native-feedback reset before each third-person screenshot.

        Aiming away from NPCs is a separate input safety gate; an extreme
        aim direction is never allowed to contaminate camera evidence.
        """
        current = current or state()
        if type(target_pitch) not in (int, float) or not math.isfinite(target_pitch):
            raise ActionQAError("CAMERA_PITCH_TARGET_UNVERIFIED")
        pixels = 1500
        for attempt in range(32):
            value = current.get("pitch")
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ActionQAError("CAMERA_PITCH_UNVERIFIED")
            error = target_pitch - value
            if abs(error) <= tolerance:
                return current
            guard()
            sender.mouse(0, pixels if error > 0 else -pixels, steps=2)
            updated = state()
            new_pitch = updated.get("pitch")
            if type(new_pitch) not in (int, float) or not math.isfinite(new_pitch):
                raise ActionQAError("CAMERA_PITCH_UNVERIFIED")
            if abs(target_pitch - new_pitch) >= abs(error):
                guard()
                sender.mouse(0, -2*pixels if error > 0 else 2*pixels, steps=2)
                updated = state()
                new_pitch = updated.get("pitch")
            if abs(target_pitch-new_pitch) >= abs(error):
                pixels = max(2, pixels//2)
            current = updated
        raise ActionQAError("CAMERA_RESET_UNVERIFIED")

    def aim_safely():
        # Preferred: keep the level third-person camera and prove natively that no actor is
        # under the crosshair (aim_actor False with a known aim). Only when that cannot be
        # proven do we fall back to looking away, which the camera judge will then reject.
        first = state()
        first_pitch = first.get("pitch")
        if (first.get("aim_known") is True and first.get("aim_actor") is False
                and type(first_pitch) in (int, float) and math.isfinite(first_pitch)):
            row["aim_mode"] = "level_clear"
            return first
        row["aim_mode"] = "look_away"
        # Allow one wrong-way probe, one move to undo it, and two useful moves.
        max_moves = 4
        dy = -1600
        previous_pitch = None
        for moves in range(max_moves + 1):
            current = state()
            pitch = current.get("pitch")
            if type(pitch) not in (int, float) or not math.isfinite(pitch):
                break
            if pitch <= -1.1 and current.get("aim_known") is True and current.get("aim_actor") is False:
                return current
            if moves == max_moves:
                break
            if previous_pitch is not None and pitch >= previous_pitch:
                dy = -dy
            previous_pitch = pitch
            guard()
            sender.mouse(0, dy, steps=8)
        raise ActionQAError("AIM_AWAY_FROM_NPCS_UNVERIFIED")

    def locomotion_permission(flag, deadline, current=None):
        deadline = min(deadline, clock() + SPRINT_OBSERVE_S)
        def enabled(sample):
            if not action_ready(sample):
                raise ActionQAError("NATIVE_ACTION_STATE_UNVERIFIED")
            return sample.get(flag) is True and qa_input_ready(sample, allow_latched=attack_latched(sample))

        if current is None or not enabled(current):
            current = state(predicate=enabled, until=deadline, criterion=flag, request_guard=camera_guard)
        if clock() >= deadline:
            raise ActionQAError("ACTION_OBSERVATION_DEADLINE")
        return current

    def ready_for_input(until=None):
        """One wait before every action input: fresh echoed replies until idle, steady, menu closed."""
        try:
            return state(predicate=lambda s: action_ready(s) and qa_input_ready(s, allow_latched=attack_latched(s))
                         and qa_controls_on(s),
                         observe_timeout=NATIVE_CONTROLS_WAIT_S, retry_timeouts=True, criterion="input_ready",
                         until=until)
        except NativeQAError as exc:
            if str(exc) != "NATIVE_STATE_UNVERIFIED":
                raise
            raise ActionQAError("NATIVE_ACTION_STATE_UNVERIFIED") from exc

    def key(name, ms=80, during=False, *, until=None, ready=True):
        if ready:
            try:
                ready_for_input(until)
            except ActionQAError as exc:  # the shared wait ran into this key's own deadline
                if str(exc) == "ACTION_OBSERVATION_DEADLINE" and name == "R":
                    raise ActionQAError("WEAPON_TRANSITION_DEADLINE") from exc
                raise
        guard()
        if until is not None and clock() + ms / 1000 >= until:
            raise ActionQAError("WEAPON_TRANSITION_DEADLINE" if name == "R" else "ACTION_OBSERVATION_DEADLINE")
        row["input"].append({"key": name, "hold_ms": ms})
        sender.key(name, ms, during=held if during else None)

    def button(name, ms, during=True):
        idle = ready_for_input()
        # A swing is only proof when attack_state starts at 0; a latched kDraw cannot show a fresh 0 -> >0.
        if row["name"] in ("light_attacks", "power_attack") and not any("button" in i for i in row["input"]):
            row["attack_base"] = idle
            if idle.get("attack_state") != 0 and not qa_attack_events_live(idle):
                raise ActionQAError("ATTACK_STATE_STUCK")
        row["input"].append({"button": name, "hold_ms": ms})
        guard()
        sender.button(name, ms, during=held if during else None)

    def set_weapon_drawn(current, *, drawn):
        # R is a toggle. A static binding does not mean its event group is
        # enabled; wait without input and use one deadline for the transition.
        deadline = min(started + ACTION_QA_BUDGET_S, clock() + 12)

        def check(s):
            if not action_ready(s):
                raise ActionQAError("NATIVE_ACTION_STATE_UNVERIFIED")
            # Drawing is proven with an empty left hand or with the Flames
            # spell the flames group leaves equipped; sheathing needs Flames.
            left_ok = (s.get("left_empty") is True or s.get("flames_left") is True) if drawn                 else s.get("flames_left") is True
            if s.get("sword_right") is not True or not left_ok:
                raise ActionQAError("WEAPON_EQUIPMENT_UNVERIFIED")
            if type(s.get("weapon_drawn")) is not bool:
                raise ActionQAError("WEAPON_DRAW_STATE_UNVERIFIED")
            return s["weapon_drawn"]

        pre = {}

        def can_toggle(s):
            if check(s) is drawn:
                # One-time recovery for a draw that happened without any input
                # from this group: sheathe once with R, then draw with R again.
                if drawn and not row["input"] and "predrawn" not in row and not pre:
                    pre["sample"] = s
                    return True
                raise ActionQAError("WEAPON_TOGGLE_SOURCE_UNVERIFIED")
            return s.get("ready_weapon_input_enabled") is True

        if not can_toggle(current):
            state(predicate=can_toggle, until=deadline, criterion="ready_weapon_input_enabled")
        if pre:
            seen = pre["sample"]
            ident = seen.get("request_id")
            stamp = next((x["t_s"] for x in reversed(row["state_samples"])
                          if ident and x.get("request_id") == ident), round(clock() - started, 3))
            row["predrawn"] = {"t_s": stamp, "request_id": ident}
            state(predicate=lambda s: check(s) is True and s.get("ready_weapon_input_enabled") is True,
                  until=deadline, criterion="ready_weapon_input_enabled")
            key("R", until=deadline)
            current = state(predicate=lambda s: check(s) is False, until=deadline,
                            criterion="weapon_sheathed_before_draw")
            if clock() > deadline:
                raise ActionQAError("WEAPON_TRANSITION_DEADLINE")
            if not can_toggle(current):
                state(predicate=can_toggle, until=deadline, criterion="ready_weapon_input_enabled")
        key("R", until=deadline)
        reply = state(predicate=lambda s: check(s) is drawn, until=deadline,
                      criterion="weapon_drawn" if drawn else "weapon_sheathed")
        if clock() > deadline:
            raise ActionQAError("WEAPON_TRANSITION_DEADLINE")
        return reply

    def camera_is(value, *, first):
        return (value.get("first_person") is first and value.get("third_person") is (not first))

    def camera_guard():
        # No input is held while waiting; preserve focus and budget, and run
        # the full completion safety check before the group can pass.
        if clock() - started >= ACTION_QA_BUDGET_S:
            raise ActionQAError("ACTION_TIME_BUDGET")
        timed("focus_guard", sender.guard)

    def set_camera(current, *, first):
        criterion = "first_person_true" if first else "third_person_true"

        def at_target(s):
            if camera_is(s, first=first):
                return True
            if camera_is(s, first=not first):
                return False
            raise ActionQAError("CAMERA_STATE_UNVERIFIED")

        if not at_target(current):
            # The one long wait (a control outage can last ~10 s) comes before the toggle window starts.
            current = ready_for_input()
            at_target(current)
        deadline = min(started + ACTION_QA_BUDGET_S, clock() + 12)
        attempts = 0
        while clock() < deadline:
            if not at_target(current):
                if attempts >= 2:
                    raise NativeQAError("NATIVE_STATE_UNVERIFIED")
                try:
                    current = ready_for_input(deadline)  # fresh read, bounded by the toggle window
                    if not at_target(current):
                        key("F", until=deadline, ready=False)
                        attempts += 1
                except ActionQAError as exc:
                    if str(exc) not in ("NATIVE_ACTION_STATE_UNVERIFIED", "ACTION_OBSERVATION_DEADLINE"):
                        raise
                    break
            remaining = deadline - clock()
            if remaining <= 0:
                break
            try:
                reply = state(predicate=lambda s: camera_is(s, first=first),
                              observe_timeout=min(6.5, remaining), retry_timeouts=True,
                              request_guard=camera_guard, criterion=criterion)
                row.pop("failing_criterion", None)
                return reply
            except NativeQAError as exc:
                if str(exc) not in ("NATIVE_STATE_UNVERIFIED", "NATIVE_REPLY_TIMEOUT", "NATIVE_REQUEST_PUBLISH_TIMEOUT"):
                    raise
                if clock() >= deadline:
                    raise
                # The last request could have been lost or delayed. Re-read
                # before deciding whether another toggle is actually needed.
                current = state(predicate=action_ready, observe_timeout=deadline-clock(),
                                retry_timeouts=True, request_guard=camera_guard, criterion=criterion)
        row["failing_criterion"] = criterion
        raise NativeQAError("NATIVE_STATE_UNVERIFIED")

    def place_at_spot():
        """Move the protected QA player to the fixed open spot and verify it natively.

        Runs at the start of every group so each camera shot has the same clear
        view (the player faces along the road; the camera follows the heading).
        A refusal or a position that does not read back is UNVERIFIED.
        """
        for attempt in range(2):
            timed("focus_guard", sender.guard)
            reply = native.request("spot", guard=native_guard)
            if reply.get("ok") is not True:
                raise ActionQAError("QA_SPOT_REFUSED")
            outage = {"seen": False}

            def at_spot_ready(s):
                if not qa_controls_on(s):
                    outage["seen"] = True
                    return False
                return action_ready(s) and qa_at_spot(s)

            try:
                placed = state(predicate=at_spot_ready,
                               observe_timeout=8, retry_timeouts=True,
                               request_guard=camera_guard, criterion="at_qa_spot")
                break
            except NativeQAError as exc:
                if str(exc) != "NATIVE_STATE_UNVERIFIED":
                    raise
                if attempt == 0 and outage["seen"]:
                    row.pop("failing_criterion", None)
                    try:
                        ready_for_input()
                    except ActionQAError as wait_exc:
                        if str(wait_exc) != "NATIVE_ACTION_STATE_UNVERIFIED":
                            raise
                        row["failing_criterion"] = "at_qa_spot"
                        raise ActionQAError("QA_SPOT_UNVERIFIED") from wait_exc
                    continue
                raise ActionQAError("QA_SPOT_UNVERIFIED") from exc
        row.pop("failing_criterion", None)
        row["qa_spot"] = {k: placed.get(k) for k in ("pos_x", "pos_y", "pos_z", "yaw")}
        return placed

    def frame_camera():
        """Pin the third-person zoom natively and read zoom and pitch back before any shot."""
        timed("focus_guard", sender.guard)
        try:
            framed = state("camera_frame", predicate=qa_camera_framed, observe_timeout=8,
                           retry_timeouts=True, request_guard=camera_guard, criterion="camera_framed")
        except NativeQAError as exc:
            if str(exc) != "NATIVE_STATE_UNVERIFIED":
                raise
            raise ActionQAError("CAMERA_FRAME_UNVERIFIED") from exc
        row.pop("failing_criterion", None)
        zoom_state["framed"] = True
        row["camera_frame"] = {"zoom_target": framed["zoom_target"], "zoom_current": framed["zoom_current"],
                               "pitch": framed["pitch"], "third_person": framed["third_person"]}
        return framed

    def _is_pine_fringe_pocket(los):
        """Treat the known Riverwood combat-camera pine-fringe pocket as obstructed."""
        if not isinstance(los, dict):
            return False
        cx, cy = los.get("camera_x"), los.get("camera_y")
        if any(type(v) not in (int, float) or isinstance(v, bool) or not math.isfinite(v)
               for v in (cx, cy)):
            return False
        return cx < QA_SPOT["x"] - 650.0 and abs(cy - QA_SPOT["y"]) < 80.0

    def clear_camera_view(tag):
        """Read-only native line-of-sight probe before a shot (report only, S1).

        Records whether the live camera sees the player's head and feet in
        row["camera_clear"][tag]. It never turns the player: the T43 yaw step left the player at
        a yaw outside the QA spot tolerance while an attack animation was still playing, and the
        next group's re-place failed QA_SPOT_UNVERIFIED (run 20261124-212036). An unavailable
        probe is recorded and never blocks the run.
        """
        if not (place_spot and pin_camera):
            return None
        timed("focus_guard", sender.guard)
        try:
            reply = native.request("camera_los", guard=native_guard)
        except NativeQAError as exc:
            if str(exc) not in NATIVE_RERUN_ERRORS:
                raise
            # A read-only probe that times out is unavailable, never a failed group.
            record = {"attempts": [], "clear": False, "steps": 0, "unavailable": True,
                      "error": str(exc)}
            row.setdefault("camera_clear", {})[tag] = record
            return record
        los = {k: reply.get(k) for k in ("camera_x", "camera_y", "camera_z", "los_checked",
                                          "los_head_clear", "los_feet_clear", "yaw")}
        record = {"attempts": [los], "clear": False, "steps": 0, "chosen_yaw": los.get("yaw")}
        if reply.get("los_checked") is not True:
            record["unavailable"] = True
        else:
            if _is_pine_fringe_pocket(los):
                los["foliage_fringe"] = True
            if (los["los_head_clear"] is True and los["los_feet_clear"] is True
                    and not los.get("foliage_fringe")):
                record["clear"] = True
        row.setdefault("camera_clear", {})[tag] = record
        return record

    def soft_camera(step, function, *args):
        """Run a camera-only prerequisite of a report-only group.

        A failed framing or re-place is recorded in row["camera_report"] and returns None so the
        caller skips the shot; nothing raises. Other errors (budget, health, focus) still raise.
        """
        try:
            return function(*args)
        except ActionQAError as exc:
            if str(exc) not in CAMERA_ONLY_REASONS:
                raise
            reason = str(exc)
        except NativeQAError as exc:
            if str(exc) != "NATIVE_STATE_UNVERIFIED":
                raise
            reason = str(exc)
        row.pop("failing_criterion", None)
        row.setdefault("camera_report", {})[step] = {"status": "UNVERIFIED", "reason": reason}
        return None

    def unframe_camera():
        """Restore the original third-person zoom natively and read it back."""
        timed("focus_guard", sender.guard)
        reply = native.request("camera_unframe", guard=native_guard)
        if reply.get("ok") is not True:
            raise ActionQAError("CAMERA_UNFRAME_REFUSED")
        after_zoom = state(predicate=lambda s: s.get("zoom_valid") is True and s.get("zoom_framed_by_qa") is False,
                           observe_timeout=8, retry_timeouts=True, request_guard=camera_guard,
                           criterion="camera_unframed")
        zoom_state["framed"] = False
        row["camera_unframed"] = {"zoom_target": after_zoom.get("zoom_target"),
                                  "zoom_current": after_zoom.get("zoom_current")}
        return after_zoom

    group_names = ("third_person", "jump_sprint", "draw_sword", "light_attacks",
                   "power_attack", "block", "flames", "sheathe_first_person")
    regain_focus = getattr(sender, "regain_focus", None)
    focus_reruns, native_reruns, start_at, initial = {}, {}, 0, None
    zoom_state = {"detents": 0, "framed": False}
    result["focus_reruns"] = []
    result["native_reruns"] = []
    before_sent = key_trace_start = key_trace_dropped = 0
    try:
        while True:
            try:
                if initial is None:
                    initial = state()
                    if not (camera_is(initial, first=True) or camera_is(initial, first=False)) or initial.get("weapon_drawn") is not False:
                        raise ActionQAError("INITIAL_CAMERA_OR_SHEATH_UNVERIFIED")
                    previous = get_capture(start_capture("baseline"))
                    result["frame_sequence"].append(previous["path"])
                for name in group_names[start_at:]:
                    row = {"name": name, "status": "UNVERIFIED", "input": [], "state_samples": [], "started_s": round(clock()-started, 3)}
                    if name in native_reruns:
                        row["attempt"] = 2
                        row["rerun_reason"] = native_reruns[name]["reason"]
                    result["groups"].append(row)
                    pending = None
                    before_sent = sender.sent
                    key_trace_start = len(getattr(sender, "key_events", ()))
                    key_trace_dropped = getattr(sender, "key_events_dropped", 0)
                    # Only third_person gates on the camera; the other judged groups are report-only.
                    soft = pin_camera and name in CAMERA_JUDGED_GROUPS and name != "third_person"
                    shot_ok = True
                    pitch_stale = False
                    if place_spot:
                        placed = soft_camera("place_at_spot", place_at_spot) if soft else place_at_spot()
                        if placed is None:
                            shot_ok = False
                            pitch_stale = True  # the pitch of the previous group is not this spot's
                        else:
                            # The native spot sets pitch 0: the camera-level target is the
                            # pitch at the spot, not the COC arrival pitch (T22 run 103658
                            # failed CAMERA_RESET_UNVERIFIED against the arrival pitch 0.2058).
                            initial = dict(initial, pitch=placed.get("pitch"))
                    current = (state(predicate=action_ready, retry_timeouts=True, request_guard=camera_guard,
                                     criterion="native_ready") if name == "third_person"
                               else state())
                    if pin_camera and name in CAMERA_JUDGED_GROUPS and name != "third_person":
                        # The spot teleport can reset the camera: pin and read the zoom back again.
                        framed = soft_camera("frame_camera", frame_camera)
                        if framed is None:
                            shot_ok = False
                        else:
                            current = framed
                    if name == "third_person":
                        current = set_camera(current, first=False)
                        if place_spot and not qa_at_spot(current):
                            placed = place_at_spot()
                            initial = dict(initial, pitch=placed.get("pitch"))
                            current = placed
                        # Native pin first, so the shot never depends on wheel easing.
                        if pin_camera:
                            frame_camera()
                        # Default Skyrim third-person zoom crops feet at 1280x720.
                        # Pull back only in game world; native+model proof is mandatory.
                        if callable(getattr(sender, "wheel", None)):
                            # Known distance for every third-person frame: zoom all the way out
                            # (the game clamps at its maximum), restored before first person.
                            for _ in range(THIRD_PERSON_ZOOM_DETENTS // 6):
                                guard()
                                sender.wheel(-6)
                                sleep(.3)
                            current = state()
                            row["zoom_out_detents"] = THIRD_PERSON_ZOOM_DETENTS
                            zoom_state["detents"] = THIRD_PERSON_ZOOM_DETENTS
                            if pin_camera:
                                current = frame_camera()
                    elif name == "jump_sprint":
                        # A key held while its group is masked may acquire its event
                        # name later, without supplying the down edge that starts it.
                        # From the first safe sample, charge every subsequent native
                        # read to one allowance. Only the physical Space hold and the
                        # one-second landing interval are excluded before the chord.
                        deadline = min(started + ACTION_QA_BUDGET_S, clock() + SPRINT_OBSERVE_S)
                        locomotion_permission("jump_input_enabled", deadline, current)
                        # key() rechecks the deadline after its foreground/health guard.
                        key("Space", 150, until=min(started + ACTION_QA_BUDGET_S, deadline + .15), ready=False)
                        land_at = clock() + 1
                        deadline = min(started + ACTION_QA_BUDGET_S, deadline + 1.15)
                        binding = locomotion_permission("sprint_input_enabled", deadline)
                        if clock() < land_at:
                            sleep(land_at - clock())
                            binding = locomotion_permission("sprint_input_enabled", deadline)
                        sprint_scan = binding.get("sprint_scan")
                        if (type(sprint_scan) is not int or not 1 <= sprint_scan < 0xFF or
                                sprint_scan in (SCAN["W"], SCAN["Space"], SCAN["R"], SCAN["F"])):
                            raise ActionQAError("SPRINT_BINDING_UNVERIFIED")
                        guard()
                        sprint_observe_s = deadline - clock()
                        if sprint_observe_s <= 0:
                            raise ActionQAError("ACTION_OBSERVATION_DEADLINE")
                        row["input"].append({"forward_scan": SCAN["W"], "sprint_scan": sprint_scan,
                                             "forward_lead_ms": 300, "hold_ms": 2000,
                                             "observe_limit_ms": int(1000 * sprint_observe_s)})
                        sender.sprint(sprint_scan, 2000, during=held, until=deadline)
                        completion_safety()
                        if (row.get("during") or {}).get("sprinting") is not True:
                            raise ActionQAError("SPRINT_STATE_UNVERIFIED")
                    elif name == "draw_sword":
                        current = set_weapon_drawn(current, drawn=True)
                    elif name in ("light_attacks", "power_attack", "block", "flames"):
                        if pin_camera and name in CAMERA_JUDGED_GROUPS:
                            clear_camera_view(name)
                        row["aim"] = aim_safely()
                        # A flames rerun after a lost foreground starts with the spell already equipped.
                        left_ready = current.get("left_empty") is True or (
                            name == "flames" and (name in focus_reruns or name in native_reruns)
                            and current.get("flames_left") is True)
                        if current.get("sword_right") is not True or not left_ready:
                            raise ActionQAError("SWORD_BLOCK_SETUP_UNVERIFIED")
                        if name == "flames":
                            # The native flames command is refused (ok=false) while the player is in combat
                            # (L1 run 14: a bystander woke during block); combat_quiet clears it, then retry.
                            # A refusal can also come back as a later state read that action_ready accepts
                            # (combat is allowed once calm was seen): no flames_left while in combat is a refusal.
                            try:
                                reply = state("flames")
                                refused = reply.get("flames_left") is not True and reply.get("in_combat") is True
                            except ActionQAError as exc:
                                if str(exc) != "NATIVE_ACTION_STATE_UNVERIFIED":
                                    raise
                                refused = True
                            if refused:
                                row.pop("failing_criterion", None)
                                state("combat_quiet")
                                state(predicate=lambda s: s.get("in_combat") is False)
                                state("flames")
                            current = state(predicate=lambda s: s.get("flames_left") is True and s.get("sword_right") is True)
                            row["equipment"] = current
                        if name == "light_attacks":
                            button("left", 80, during=False)
                            sleep(.6)
                            button("left", 100)
                        elif name == "power_attack":
                            button("left", 1400)
                        else:
                            button("right", 1800 if name == "flames" else 1000)
                        during = row.get("during") or {}
                        if name in ("light_attacks", "power_attack") and not qa_attack_evidence(
                                name == "power_attack", row.get("attack_base") or {}, during):
                            raise ActionQAError("ATTACK_STATE_UNVERIFIED")
                        if name == "block" and during.get("blocking") is not True:
                            raise ActionQAError("BLOCK_STATE_UNVERIFIED")
                        if name == "flames" and during.get("casting_flames") is not True:
                            raise ActionQAError("CAST_STATE_UNVERIFIED")
                        dp = during.get("pitch")
                        row["camera_during"] = {"pitch": dp, "target_pitch": initial.get("pitch"),
                                                "third_person": during.get("third_person"),
                                                "aim_mode": row.get("aim_mode")}
                        if row.get("aim_mode") == "level_clear" and not (soft and pitch_stale) and (
                                during.get("third_person") is not True or type(dp) not in (int, float)
                                or abs(dp - initial["pitch"]) > .35):
                            if not soft:
                                raise ActionQAError("CAMERA_NOT_LEVEL_DURING_ACTION")
                            row.setdefault("camera_report", {})["level_during_action"] = {
                                "status": "UNVERIFIED", "reason": "CAMERA_NOT_LEVEL_DURING_ACTION"}
                            shot_ok = False
                    else:
                        if current.get("weapon_drawn") is False:
                            # A mod (BFCO) legitimately sheathes the weapon when the
                            # Flames spell is cast. Read the real state, draw once with
                            # R, then sheathe once with R: both directions are observed.
                            row["weapon_state_at_start"] = "sheathed"
                            current = set_weapon_drawn(current, drawn=True)
                        current = set_weapon_drawn(current, drawn=False)
                        if zoom_state["detents"] and callable(getattr(sender, "wheel", None)):
                            # Restore the QA zoom: wheel back in while still in third person.
                            for _ in range(zoom_state["detents"] // 6):
                                guard()
                                sender.wheel(6)
                                sleep(.3)
                            row["zoom_restored_detents"] = zoom_state["detents"]
                            zoom_state["detents"] = 0
                            current = state()
                        if zoom_state["framed"]:
                            current = unframe_camera()
                        current = set_camera(current, first=True)
                        row["aim_restored"] = level_camera(initial.get("pitch"), tolerance=.12)
                    if name != "sheathe_first_person":
                        if soft and pitch_stale:
                            row.setdefault("camera_report", {})["level"] = {
                                "status": "SKIPPED", "reason": "PITCH_AT_SPOT_UNKNOWN"}
                        else:
                            level = level_camera(initial.get("pitch"), current=row.get("during") or current)
                            if (level.get("third_person") is not True or
                                    abs(level["pitch"] - initial["pitch"]) > .13):
                                if not soft:
                                    raise ActionQAError("THIRD_PERSON_LEVEL_UNVERIFIED")
                                row.setdefault("camera_report", {})["level"] = {
                                    "status": "UNVERIFIED", "reason": "THIRD_PERSON_LEVEL_UNVERIFIED"}
                                shot_ok = False
                            else:
                                row["camera_level"] = {"third_person": level["third_person"],
                                                       "pitch": level["pitch"],
                                                       "target_pitch": initial["pitch"]}
                    if name != "sheathe_first_person" and callable(getattr(sender, "wheel", None)):
                        # Camera easing must settle after the real hardware zoom/pitch move.
                        # Fake offline clocks and old native sprint deadlines stay unchanged.
                        sleep(.2)
                    if pin_camera and name in CAMERA_JUDGED_GROUPS and pending is None:
                        clear_camera_view(name)
                    if pin_camera and name in CAMERA_JUDGED_GROUPS and shot_ok:
                        # Last native read before the shot: settled farthest zoom, pitch not looking up.
                        if pending is None:
                            def read_frame_at_shot():
                                return state(predicate=qa_camera_framed, observe_timeout=6, retry_timeouts=True,
                                             request_guard=camera_guard, criterion="camera_framed_at_shot")
                            ensure = (soft_camera("camera_framed_at_shot", read_frame_at_shot) if soft
                                      else read_frame_at_shot())
                            if ensure is None:
                                shot_ok = False
                            else:
                                row["camera_frame_at_shot"] = {"zoom_target": ensure["zoom_target"],
                                                               "zoom_current": ensure["zoom_current"],
                                                               "pitch": ensure["pitch"]}
                        elif row.get("during") and not qa_camera_zoom_framed(row["during"]):
                            if not soft:
                                raise ActionQAError("CAMERA_FRAME_LOST_DURING_ACTION")
                            row.setdefault("camera_report", {})["camera_frame_lost_during_action"] = {
                                "status": "UNVERIFIED", "reason": "CAMERA_FRAME_LOST_DURING_ACTION"}
                            shot_ok = False
                    if shot_ok:
                        frame = get_capture(pending or start_capture(name))
                        row["screenshot"] = frame
                        result["frame_sequence"].append(frame["path"])
                        row["frame_delta"] = grid_luminance_difference(previous["image"], frame["image"])
                        previous = frame
                    else:
                        # Report-only group without a usable framing: skip the shot, keep the facts.
                        if pending is not None and pending[0].is_alive():
                            pending[0].join(3)
                        pending = None
                        row.setdefault("camera_report", {})["shot"] = {
                            "status": "SKIPPED", "reason": "CAMERA_FRAMING_NOT_VERIFIED"}
                    guard()
                    if name in ("light_attacks", "power_attack"):
                        # The swing proved itself with a fresh 0 -> >0 (button() refuses a non-zero start).
                        # Afterwards attack_state settles at 0, or stays latched (a later swing then refuses).
                        try:
                            row["after"] = state(predicate=lambda s: (s.get("attack_state") == 0 or attack_latched(s)
                                                                 or (qa_attack_events_live(s) and qa_input_ready(s, allow_latched=True))),
                                                 observe_timeout=NATIVE_READY_WAIT_S + ATTACK_LATCH_S,
                                                 retry_timeouts=True, criterion="attack_state_idle")
                        except NativeQAError as exc:
                            if str(exc) != "NATIVE_STATE_UNVERIFIED":
                                raise
                            raise ActionQAError("ATTACK_STATE_STUCK") from exc
                        row["attack_state_latched"] = row["after"].get("attack_state") != 0
                    else:
                        row["after"] = state()
                    row["runtime_logs"] = logs()
                    row["inputs_sent"] = sender.sent-before_sent
                    row["key_events"] = [dict(event, t_s=round(event["monotonic_s"]-started, 3))
                                         for event in getattr(sender, "key_events", ())[key_trace_start:]]
                    row["key_events_dropped"] = getattr(sender, "key_events_dropped", 0)-key_trace_dropped
                    if row["runtime_logs"]["status"] != "PASS":
                        raise ActionQAError("ACTION_RUNTIME_LOGS_"+row["runtime_logs"]["status"], row["runtime_logs"]["status"])
                    if shot_ok and row["frame_delta"] <= 0:
                        if not soft:
                            raise ActionQAError("ACTION_FRAME_UNCHANGED")
                        row.setdefault("camera_report", {})["frame_delta"] = {
                            "status": "UNVERIFIED", "reason": "ACTION_FRAME_UNCHANGED"}
                    row.update(completion_safety())
                    if name in CAMERA_RECHECK_GROUPS and shot_ok:
                        # No vision judging in the timed phase. One extra short capture right
                        # after the group (camera re-levelled) lets a later low-confidence
                        # verdict be re-judged without any new game input.
                        try:
                            guard()
                            if place_spot and pin_camera:
                                # The sprint carries the player off the open road (into ferns and
                                # trees) and other groups may drift: re-place natively, pin and read
                                # back before every recheck frame.
                                place_at_spot()
                                frame_camera()
                                clear_camera_view(name + "-recheck")
                            level_camera(initial.get("pitch"), tolerance=.12)
                            sleep(.2)
                            row["camera_extra_screenshot"] = get_capture(start_capture(name + "-recheck"))
                        except (ActionQAError, NativeQAError, OSError, ValueError) as extra_exc:
                            row["camera_extra_error"] = str(extra_exc)
                    row.update(status="PASS", reason="EXERCISED_OBSERVED_STABILITY", ended_s=round(clock()-started, 3))
                if defer_equipment_restore:
                    result["equipment_restore"] = {"status": "DEFERRED_TO_FULL_QA"}
                else:
                    restored = state("equipment_restore", lambda s: s.get("equipment_restored") is True)
                    result["equipment_restore"] = restored
                result["completion_safety"] = completion_safety()
                result.update(status="PASS", reason="EXERCISED_OBSERVED_STABILITY")
                break
            except (ActionQAError, NativeQAError, ForegroundLost, OSError, ValueError, TypeError) as exc:
                if (isinstance(exc, ForegroundLost) and row is not None
                        and row["name"] not in focus_reruns and callable(regain_focus)):
                    # InputSender._hold lost the foreground mid-action. The keys and buttons were
                    # already released by the sender; refocus through the same bounded refocus and
                    # rerun the interrupted group once. The interrupted attempt is recorded.
                    name_lost = row["name"]
                    try:
                        regained = bool(regain_focus())
                    except Exception:
                        regained = False
                    note = {"group": name_lost, "reason": str(exc), "regained": regained,
                            "inputs_sent": sender.sent-before_sent, "at_s": round(clock()-started, 3),
                            "key_events": [dict(event, t_s=round(event["monotonic_s"]-started, 3))
                                           for event in getattr(sender, "key_events", ())[key_trace_start:][-12:]]}
                    focus_reruns[name_lost] = note
                    result["focus_reruns"].append(note)
                    if regained:
                        if pending is not None and pending[0].is_alive():
                            pending[0].join(3)
                        pending = None
                        result["groups"].pop()
                        start_at = group_names.index(name_lost)
                        continue
                if (isinstance(exc, NativeQAError) and str(exc) in NATIVE_RERUN_ERRORS and row is not None
                        and row["name"] not in native_reruns and row["name"] in group_names):
                    # One native timeout in a group: the keys/buttons are already released by the
                    # sender. Re-sync the channel with the existing state request; only a ready
                    # fresh reply allows ONE rerun of the same group under the same proof
                    # requirements. Both attempts are recorded; a second timeout stays UNVERIFIED.
                    name_lost = row["name"]
                    attempt = {key: row.get(key) for key in (
                        "name", "status", "input", "started_s", "failing_criterion", "aim_mode")}
                    attempt.update(reason=str(exc), ended_s=round(clock()-started, 3),
                                   state_samples=len(row.get("state_samples") or ()),
                                   last_samples=list((row.get("state_samples") or ())[-3:]),
                                   inputs_sent=sender.sent-before_sent)
                    note = {"group": name_lost, "reason": str(exc), "first_attempt": attempt,
                            "resync": {"command": "state", "ok": False}}
                    native_reruns[name_lost] = note
                    result["native_reruns"].append(note)
                    try:
                        if pending is not None and pending[0].is_alive():
                            pending[0].join(3)
                        pending = None
                        sync = native.request("state", guard=native_guard, timeout=NATIVE_REQUEST_TIMEOUT_S)
                        note["resync"] = {"command": "state", "ok": bool(action_ready(sync)),
                                          "request_id": sync.get("request_id"), "at_s": round(clock()-started, 3)}
                    except (NativeQAError, ActionQAError, ForegroundLost, OSError, ValueError) as sync_exc:
                        note["resync"] = {"command": "state", "ok": False, "error": str(sync_exc)}
                    if note["resync"]["ok"]:
                        result["groups"].pop()
                        start_at = group_names.index(name_lost)
                        continue
                status = exc.status if isinstance(exc, ActionQAError) else "UNVERIFIED"
                if row is not None:
                    row.update(status=status, reason=str(exc), ended_s=round(clock()-started, 3))
                    row.setdefault("failing_criterion", str(exc))
                    row.setdefault("inputs_sent", sender.sent-before_sent)
                    row["key_events"] = [dict(event, t_s=round(event["monotonic_s"]-started, 3))
                                         for event in getattr(sender, "key_events", ())[key_trace_start:]]
                    row["key_events_dropped"] = getattr(sender, "key_events_dropped", 0)-key_trace_dropped
                    row.setdefault("process_alive", timed("process_alive", process_alive))
                    row.setdefault("no_new_crash", not timed("health_check", health_check))
                    row.setdefault("window", timed("window_state", window_state))
                    row.setdefault("runtime_logs", logs())
                    if pending and not pending[0].is_alive():
                        frame = pending[1].get("frame")
                        row.setdefault("screenshot", frame)
                        if isinstance(frame, dict) and frame.get("path"):
                            result["frame_sequence"].append(frame["path"])
                result.update(status=status, reason=str(exc), failed_group=row["name"] if row else "setup")
                break
    finally:
        result["elapsed_s"] = round(clock()-started, 3)
        latencies = list(getattr(native, "latencies_s", ()))[latency_start:]
        result["native_latency"] = {"count": len(latencies),
                                    "max_s": round(max(latencies), 3) if latencies else None,
                                    "p50_s": round(statistics.median(latencies), 3) if latencies else None,
                                    "reply_timeouts": getattr(native, "reply_timeouts", 0) - timeouts_start}
        result["native_latency"]["stages"] = list(getattr(native, "stage_timings", ()))[stages_start:]
        result["native_latency"]["setup_stages"] = list(getattr(native, "stage_timings", ()))[:stages_start]
        result["native_latency"]["guard_components"] = {
            name: {key: round(value, 3) if key in ("total_s", "max_s") else value for key, value in item.items()}
            for name, item in guard_timings.items()}
        result["within_budget"] = result["elapsed_s"] < ACTION_QA_BUDGET_S
        if not result["within_budget"]:
            result.update(status="UNVERIFIED", reason="ACTION_TIME_BUDGET")
    return result


def visits_due(visual_checks, smoke, screenshots, status):
    """The visit stage runs only on a full visual, non-smoke, screenshot run that has passed so far."""
    return bool(visual_checks and not smoke and screenshots and status == "PASS")


def native_world_sample(native):
    """A modops_skylink.world_state-shaped sample from the plugin's own state readback (sends no keys).

    loaded is true only while the plugin reports a ready world: the player has a parent cell and 3D and
    neither the main menu nor the loading screen is open, so a pending load reads as not loaded."""
    try:
        reply = native.request("state", timeout=1.0)
    except (NativeQAError, OSError, ValueError) as exc:
        return {"loaded": False, "reason": "native " + str(exc)[:80]}
    cell_id, world_id = reply.get("cell_form_id"), reply.get("worldspace_form_id")
    if (reply.get("ready") is not True or type(cell_id) is not int or cell_id == 0 or
            type(world_id) is not int or type(reply.get("cell_exterior")) is not bool):
        return {"loaded": False, "reason": "NATIVE_NOT_READY"}
    cell = {"formId": f"{cell_id:08X}", "name": None, "isExterior": reply["cell_exterior"]}
    if cell["isExterior"]:
        cell["worldspaceFormId"] = f"{world_id:08X}"
    return {"loaded": True, "cell": cell,
            "position": {axis: reply.get("pos_" + axis) for axis in ("x", "y", "z")}}


def run_visits_stage(res, evidence, *, sky_ok, sender, capture, wait, sample, alive, crash_probe, finish,
                     mark, since_launch, latest_crash, recover_focus=None, clock=time.monotonic,
                     visit_fits=None, native_sample=None):
    """The VERIFY visit stage. Writes res["visits"]; returns True when the caller must stop (failure recorded).

    Without SkyLink the cell readback comes from native_sample (the QA plugin's state reply)."""
    import modops_visits as vm
    mark("visits_start")
    if not sky_ok and native_sample is None:
        res["visits"] = vm.unavailable_blocks("SKYLINK_UNAVAILABLE")
        finish("VISIT_SKYLINK_UNAVAILABLE", status="UNVERIFIED")
        return True
    source = "skylink_loaded_world" if sky_ok else "native_loaded_world"
    sample = sample if sky_ok else native_sample
    evidence["visits_world_source"] = source

    def safe_sample():
        try:
            return sample()
        except Exception as exc:  # a sampler bug is a failed observation, never an abort
            return {"loaded": False, "reason": f"sampler raised {type(exc).__name__}"}

    def spec_for(command):
        return next(spec for spec in vm.VISITS if spec["command"] == command)

    def send_for(command, before):
        key = spec_for(command)["key"]
        world_closed = {"verified": isinstance(before, dict) and before.get("loaded") is True,
                        "source": source}

        def once():
            return send_guarded_console_command(
                sender, command, capture=lambda label: capture(f"visit-{key}-{label}"),
                visit_world_closed=world_closed)
        outcome = once()
        # A focus thief before any key: one bounded return and one resend, never after a key was sent.
        # The resend is a second console send: it runs only while the native session still holds a
        # whole visit (visit_fits), otherwise the visit ends NATIVE_SESSION_BUDGET.
        if (isinstance(outcome, dict) and outcome.get("status") == "REFUSED_FOREGROUND" and
                outcome.get("keys") == 0 and recover_focus is not None and recover_focus()):
            if visit_fits is not None and not visit_fits(spec_for(command)):
                return {"status": "REFUSED", "reason": vm.BUDGET_REASON, "keys": 0, "focus_retry": False}
            # The focus loss may have opened the pause or system menu: sample the world again and
            # resend only into a loaded world.
            fresh = safe_sample()
            if isinstance(fresh, dict) and fresh.get("loaded") is True:
                world_closed["verified"] = True
                outcome = dict(once(), focus_retry=True)
            else:
                world_closed["verified"] = False
                outcome = dict(outcome, focus_retry=True, world_after_focus=fresh)
        return outcome

    visits, failure, aborted = vm.run_visits(
        send_for=send_for, sample=safe_sample, tick=wait, alive=alive, crash_probe=crash_probe, clock=clock,
        fits=visit_fits)
    res["visits"] = visits
    evidence["visits_stage"] = {"stage_s": round(since_launch(), 1)}
    mark("visits_end")
    if aborted:
        return True  # check() inside wait() already recorded the crash or exit
    if failure:
        if failure[1] == vm.BUDGET_REASON:
            finish(NATIVE_SESSION_BUDGET, status="UNVERIFIED")   # the budget, not a visit failure
        elif failure[1] == "NEW_CRASH_LOG":
            finish("NEW_CRASH_LOG", crash=latest_crash())
        elif failure[1] == "PROCESS_EXIT":
            finish("PROCESS_EXIT", crash=latest_crash())
        else:
            finish(vm.failure_reason(failure), status="UNVERIFIED")
        return True
    return False


def run_l3_stage(res, evidence, *, sky_ok, sender, native, capture, wait, sample, alive, crash_probe, save_cycle,
                 check, finish, mark, latest_crash, clock=time.monotonic, native_sample=None):
    """The L3 stability pass (modops_l3): 8 cells with a save/reload each, and a 60 s flight. Writes res["l3"];
    returns True when the caller must stop (the failure is recorded).
    Without SkyLink the cell and position readback comes from native_sample (native_world_sample)."""
    mark("l3_start")

    def stop(reason, status="UNVERIFIED"):
        res["l3"] = dict(res.get("l3") or {"schema": modops_l3.SCHEMA}, status=status, reason=reason)
        finish(reason, status=status)
        return True

    def request(command):
        return native.request(command)

    def safe_sample():
        try:
            return sample()
        except Exception as exc:  # a sampler bug is a failed observation, never an abort
            return {"loaded": False, "reason": f"sampler raised {type(exc).__name__}"}

    if not sky_ok and native_sample is None:
        return stop("L3_SKYLINK_UNAVAILABLE")
    source = "skylink_loaded_world" if sky_ok else "native_loaded_world"
    if not sky_ok:
        sample = native_sample
    evidence["l3_world_source"] = source

    def yaw(command):
        try:
            reply = request(command)
        except (NativeQAError, OSError, ValueError):
            return None
        return reply.get("yaw") if reply.get("ok") is True else None

    def hop(spec):
        turner = modops_l3.Turner(lambda: yaw("state"), lambda: yaw("yaw_step"))
        seen = {"at_target": False}

        def at_spec():
            raw = safe_sample()
            seen["at_target"] = modops_visits.cell_matches(spec, modops_visits.observe(raw))
            return raw

        def tick(seconds):   # one 30 degree turn per poll, only once the target cell is loaded
            if seen["at_target"]:
                turner()
            return wait(seconds)

        def send(before):
            return send_guarded_console_command(
                sender, spec["command"], capture=lambda label: capture(f"l3-{spec['key']}-{label}"),
                visit_world_closed={"verified": before.get("loaded") is True, "source": source})
        record, aborted = modops_visits.run_visit(
            spec, send=send, sample=at_spec, tick=tick, alive=alive, crash_probe=crash_probe, clock=clock,
            stable_s=modops_l3.IDLE_S)
        record["turn_rad"] = round(turner.total, 2)
        return record, aborted

    def run():
        def hold_forward(seconds, probe):
            end = clock() + seconds
            while clock() < end and not check():
                sender.key("W", hold_ms=int(modops_l3.PROBE_S * 1000), during=probe)

        def toggle_run():
            sender.key("CapsLock")
            sender.key("CapsLock")
        ev = modops_l3.straight_run(
            request=request, jump=lambda: sender.key("Space", hold_ms=250), toggle_run=toggle_run,
            hold_forward=hold_forward,
            probe=lambda: modops_l3.grid_of(modops_visits.observe(safe_sample()).get("position")))
        crash = crash_probe()
        if crash or not alive():
            ev["error"] = "NEW_CRASH_LOG" if crash else "PROCESS_EXIT"
        return ev

    def cycle(number, spec):
        saved = save_cycle(number + 1)   # cycle_no > 1: fresh closed-world frame and history checkpoint
        after = modops_visits.observe(safe_sample())
        status, reason = saved.get("status"), saved.get("reason")
        if status == "PASS" and not modops_visits.cell_matches(spec, after):
            status, reason = ("FAIL", "RELOAD_WRONG_CELL") if after.get("loaded") else ("UNVERIFIED", "RELOAD_CELL_UNREAD")
        return {"status": status, "reason": reason, "cell": modops_visits._cell_view(after),
                "save": {k: saved.get(k) for k in ("status", "reason", "timings")}}

    res["l3"] = modops_l3.run_l3(hop=hop, run=run, cycle=cycle)
    mark("l3_end")
    reason = res["l3"]["reason"]
    if res["l3"]["status"] == "PASS":
        return False
    if reason in modops_l3.CRASH_REASONS:
        finish(reason, crash=latest_crash())
        return True
    return stop("L3_" + str(reason).upper())


def run_c1_stage(res, evidence, *, cfg, fg, sky_ok, sender, perf_request, capture, wait, sample, native_sample,
                 alive, crash_probe, budget, finish, mark, latest_crash, clock=time.monotonic):
    """C1 quality ladder sample (modops_c1): hop to 3 fixed vistas, warm up, one locked-weather perf sample
    each. Writes res["c1"]; returns True when the caller must stop (the failure is recorded)."""
    import modops_c1
    mark("c1_start")
    if not sky_ok and native_sample is None:
        res["c1"] = {"fg": fg, "vistas": []}
        finish("C1_SKYLINK_UNAVAILABLE", status="UNVERIFIED")
        return True
    source = "skylink_loaded_world" if sky_ok else "native_loaded_world"
    sample = sample if sky_ok else native_sample

    def hop(spec):
        def send(before):
            return send_guarded_console_command(
                sender, spec["command"], capture=lambda label: capture(f"c1-{spec['key']}-{label}"),
                visit_world_closed={"verified": before.get("loaded") is True, "source": source})
        return modops_visits.run_visit(spec, send=send, sample=sample, tick=wait, alive=alive,
                                       crash_probe=crash_probe, clock=clock)

    # Gate every vista at the 60 / 45 floors whatever the run's FG state; the real state is recorded as fg.
    rows = modops_c1.run_stage(cfg["specs"], hop=hop, warmup_s=cfg["warmup_s"], wait=wait, fg=fg,
                               vista=lambda: run_vista_perf(perf_request, wait, budget, True))
    res["c1"] = {"fg": fg, "vistas": rows or []}
    mark("c1_end")
    if rows is None:
        return True   # check() inside wait() already recorded the crash or exit
    if crash_probe() or not alive():
        finish("NEW_CRASH_LOG" if crash_probe() else "PROCESS_EXIT", crash=latest_crash())
        return True
    return False


def _visit_commands():
    import modops_visits
    return modops_visits.VISIT_COMMANDS + modops_l3.COMMANDS


def send_guarded_console_command(sender, command, *, capture=None, epoch=None,
                                 clock=None, sleep=None, closed_world_reference=None,
                                 visit_world_closed=None):
    """One whitelisted command with same-launch, foreground-guarded console proof.

    The before frame must match a prior trusted, closed in-world screenshot,
    with all calibrated walk gates passing and no intervening sender input.
    Standing still is valid. After Grave, a visible transition and paused
    console frames remain mandatory, regardless of panel colour.
    """
    # Validate the entire scan-code sequence before even opening the console.
    # A shifted letter (e.g. Shift+O) can trigger an SKSE ImGui hotkey, and
    # underscore also needs Shift. Only unmodified ASCII letters/space are safe.
    # The in-world visit commands (modops_visits.VISIT_COMMANDS) are allowed only with a caller-proven
    # closed world (visit_world_closed, SkyLink loaded and menu-free) and may contain digits.
    visit = (visit_world_closed is not None and
             command in _visit_commands())
    if (not isinstance(command, str) or not command or
            any(char != " " and not ("a" <= char <= "z" or (visit and "0" <= char <= "9"))
                for char in command)):
        raise ValueError("QA console command has modifier-required or unsupported characters")
    if not visit and command not in ("save " + QA_SAVE_NAME, "load " + QA_SAVE_NAME):
        raise ValueError("only the fixed QA save/load commands are allowed")
    epoch = epoch or time.time
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    kind = command.split(" ", 1)[0]
    before_sent, start = sender.sent, clock()
    outcome = {"status": "REFUSED", "reason": "NOT_STARTED", "command": command,
               "command_at": None, "keys": 0, "partial": False,
               "screenshots": {}, "timings": {}, "open_grid_delta": None,
               "open_signed_grid_delta": None, "console_open_proof": None,
               "console_close_proof": None, "close_strategy": None,
               "enter_attempted": False, "enter_sent": False, "enter_clock": None}
    phase = "pre_open"

    def snapshot(step):
        began = clock()
        frame = capture(f"save-check-{kind}-console-{step.replace('_', '-')}") if capture else None
        frame = frame if isinstance(frame, dict) else {"error": "CAPTURE_UNAVAILABLE"}
        outcome["screenshots"][step] = frame.get("path")
        if frame.get("error"):
            outcome.setdefault("screenshot_errors", {})[step] = frame["error"]
        outcome["timings"][step + "_capture_s"] = round(clock() - began, 3)
        return frame

    def result(status, reason):
        outcome.update(status=status, reason=reason, keys=sender.sent - before_sent,
                       partial=sender.sent > before_sent)
        outcome["timings"]["total_s"] = round(clock() - start, 3)
        outcome["phase"] = phase
        return outcome

    try:
        sender.guard()
        phase = "proving_closed_world"
        original = snapshot("before")
        menu = save_refusal_proof(original)
        if menu["blocked"]:
            outcome["save_refusal"] = menu
            outcome["refusal_frame"] = original
            return result("REFUSED", "SAVE_REFUSED_BY_GAME" if kind == "save" else "QA_MENU_BLOCKING")
        if visit:
            closed = {"verified": visit_world_closed.get("verified") is True and
                      _save_check_world_frame(original),
                      "source": visit_world_closed.get("source"),
                      "reason": ("NATIVE_LOADED_WORLD" if visit_world_closed.get("source") == "native_loaded_world"
                                 else "SKYLINK_LOADED_WORLD")}
        else:
            closed = _console_closed_reference_proof(closed_world_reference, original, sender)
        outcome["before_world_proof"] = closed  # stable evidence key for review
        outcome["before_closed_world_proof"] = closed
        if not closed["verified"]:
            return result("REFUSED", "CONSOLE_STATE_UNCERTAIN")
        phase = "opening"
        sender.guard()
        opening_at = clock()
        sender.key("Grave")
        outcome["timings"]["open_key_s"] = round(clock() - opening_at, 3)
        opened_at = clock()
        sleep(0.6)
        sender.guard()
        outcome["timings"]["open_settle_s"] = round(clock() - opened_at, 3)
        opened = snapshot("open")
        open_at = clock()
        sleep(1.5)
        sender.guard()
        outcome["timings"]["console_pause_sample_s"] = round(clock() - open_at, 3)
        paused = snapshot("open_paused")
        proof = _console_open_proof(original, opened, paused, closed)
        outcome["console_open_proof"] = proof
        outcome["open_grid_delta"] = proof["grid_delta"]
        outcome["open_signed_grid_delta"] = proof["signed_grid_delta"]
        if proof["reason"] != "OPEN_PROOF":
            return result("REFUSED", proof["reason"])
        # Only calibrated, saved screenshots may authorize console keystrokes.
        outcome["console_reference"] = {
            "before": original["image"], "open": opened["image"]}
        phase = "typing"
        typing_at = clock()
        for index, char in enumerate(command):
            if char == " ":
                sender.key("Space")
            else:
                # The uppercase *SCAN table name* is an unshifted physical
                # letter key. Never hold Shift/Ctrl/Alt for console text.
                sender.key(char.upper())
            if index + 1 < len(command):
                sleep(0.04)
                sender.guard()
        outcome["timings"]["typing_s"] = round(clock() - typing_at, 3)
        phase = "typed_frame"
        sender.guard()
        typed = snapshot("typed")
        if not _save_check_world_frame(typed):
            return result("REFUSED", "CONSOLE_TYPED_EVIDENCE_MISSING")
        phase = "submitting"
        sender.guard()
        outcome["command_at"] = epoch()  # immediately before the submitting Enter
        submitted_at = clock()
        outcome["enter_clock"] = submitted_at
        outcome["enter_attempted"] = True  # conservatively settle even if key raises
        sender.key("Enter")
        outcome["enter_sent"] = True
        outcome["timings"]["enter_key_s"] = round(clock() - submitted_at, 3)
        phase = "after_enter"
        entered_at = clock()
        sleep(1.0)
        sender.guard()
        outcome["timings"]["after_enter_settle_s"] = round(clock() - entered_at, 3)
        after_enter = snapshot("after_enter")
        if kind == "save":
            # Save should leave the console open after Enter. Refuse a blind
            # toggle when that state or its screenshot cannot be established.
            after_proof = _console_still_open_proof(original["image"],
                                                         opened["image"], after_enter)
            outcome["after_enter_console_proof"] = after_proof
            refusal = save_refusal_proof(after_enter)
            if kind == "save" and refusal["blocked"]:
                outcome["save_refusal"] = refusal
                outcome["refusal_frame"] = after_enter
                return result("REFUSED", "SAVE_REFUSED_BY_GAME")
            if not after_proof["open"]:
                return result("REFUSED", "CONSOLE_LEFT_OPEN")
            phase = "closing"
            sender.guard()
            closing_at = clock()
            sender.key("Grave")
            outcome["timings"]["close_key_s"] = round(clock() - closing_at, 3)
            closed_at = clock()
            sleep(0.6)
            sender.guard()
            outcome["timings"]["close_settle_s"] = round(clock() - closed_at, 3)
            closed = snapshot("closed")
            verification = _console_closed_proof(original["image"],
                                                  opened["image"], closed)
            if _save_check_world_frame(closed):
                outcome["console_reference"]["closed"] = closed
            outcome["console_close_proof"] = verification
            outcome["close_strategy"] = "guarded_grave_verified"
            if not verification["closed"]:
                return result("REFUSED", "CONSOLE_LEFT_OPEN")
            outcome["sent_at_verified_close"] = sender.sent
        else:
            # The load closes menus on its own; another Grave during loading
            # can re-open the console after the new world appears.
            outcome["close_strategy"] = "load_auto_close_verify_after_world"
            if _save_check_black_frame(after_enter):
                outcome["after_enter_loading_frame"] = after_enter
            outcome["console_close_proof"] = {"closed": None, "reason": "AWAIT_POSTLOAD"}
    except ForegroundLost as exc:
        outcome["error"] = str(exc)
        return result("REFUSED_FOREGROUND", "FOREGROUND_LOST")
    except (OSError, ValueError, KeyError) as exc:
        outcome["error"] = f"{type(exc).__name__}: {exc}"
        return result("SEND_ERROR", "CONSOLE_SEND_ERROR")
    return result("SENT", "COMMAND_SUBMITTED")


def _save_check_world_frame(frame):
    """Apply the existing world-QA luminance-grid/black-floor checks, not image recognition."""
    if (not isinstance(frame, dict) or
            not isinstance(frame.get("path"), str) or not frame["path"]):
        return False
    image = frame.get("image") or {}
    try:
        _paired_grids(image, image)
        mean, spread = image["mean_luma"], image["spread_luma"]
        return (type(mean) in (int, float) and type(spread) in (int, float) and
                math.isfinite(mean) and math.isfinite(spread) and
                WORLD_BLACK_FLOOR_LUMA <= mean <= 255 and
                WORLD_BLACK_FLOOR_SPREAD <= spread <= 128)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _save_check_black_frame(frame):
    """Recognize a captured near-black transition without treating it as a usable world frame."""
    if (not isinstance(frame, dict) or frame.get("error") or
            not isinstance(frame.get("path"), str) or not frame["path"]):
        return False
    image = frame.get("image") or {}
    try:
        _paired_grids(image, image)
        mean, spread = image["mean_luma"], image["spread_luma"]
        return (type(mean) in (int, float) and type(spread) in (int, float) and
                0 <= mean < WORLD_BLACK_FLOOR_LUMA and
                0 <= spread < WORLD_BLACK_FLOOR_SPREAD)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _save_check_no_symlinks(path):
    for part in (path, *path.parents):
        if part.is_symlink():
            raise OSError(f"symlink preserved: {part}")


def _save_check_file_stat(path):
    _save_check_no_symlinks(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise OSError(f"not a regular file: {path}")
    return info


def _copy_save_check_evidence(source, directory, *, expected=None, newer_than=None, settle=None):
    """Copy exclusively; a changing source or mismatched digest never permits cleanup."""
    target = directory / source.name
    record = {"source": str(source), "copy": str(target), "size": None,
              "mtime": None, "mtime_ns": None, "source_sha256": None,
              "copy_sha256": None, "verified": False}
    try:
        before = _save_check_file_stat(source)
        record.update(size=before.st_size, mtime=before.st_mtime,
                      mtime_ns=before.st_mtime_ns)
        if newer_than is not None and before.st_mtime <= newer_than:
            raise OSError("source is not newly owned by this save check")
        if expected is not None and (before.st_size, before.st_mtime_ns) != expected:
            raise OSError("source changed since its stable observation")
        if settle is not None:
            settle(SAVE_CHECK_STABLE_SECONDS)
            stable = _save_check_file_stat(source)
            if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) !=
                    (stable.st_dev, stable.st_ino, stable.st_size, stable.st_mtime_ns)):
                raise OSError("source changed since its stable observation")
        _save_check_no_symlinks(target)
        directory.mkdir(parents=True, exist_ok=True)
        record["source_sha256"] = hash_file(source)
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        record["copy_sha256"] = hash_file(target)
        after = _save_check_file_stat(source)
        if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) !=
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or
                hash_file(source) != record["source_sha256"]):
            raise OSError("source changed while copying evidence")
        if record["source_sha256"] != record["copy_sha256"]:
            raise OSError("evidence SHA-256 mismatch")
        record["verified"] = True
    except (OSError, ValueError) as exc:
        record["error"] = f"{type(exc).__name__}: {exc}"
    return record


def _qa_history_stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _qa_history_file(path):
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise OSError(f"reparse path preserved: {part}")
    try:
        before = _save_check_file_stat(path)
    except FileNotFoundError:
        return None
    with path.open("rb") as stream:
        data = stream.read()
        after = os.fstat(stream.fileno())
    stamp = _qa_history_stamp(before)
    if stamp != _qa_history_stamp(after):
        raise OSError(f"QA history changed during observation: {path}")
    return data, stamp


def _qa_history_snapshot(ctx):
    paths = dict.fromkeys(
        ess.parent / kind / (QA_SAVE_NAME + ".json")
        for ess, _ in _qa_save_paths(ctx)
        for kind in ("ConversationHistory", "DialogueHistory"))
    return {path: _qa_history_file(path) for path in paths}


@contextlib.contextmanager
def _locked_qa_history(path, *, delete):
    """Pin every directory and exclude other readers, writers and renames of this file."""
    if os.name != "nt":
        raise OSError("Exclusive QA history restoration is Windows-only")
    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt

    k = c.WinDLL("kernel32", use_last_error=True)
    create = k.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    close = k.CloseHandle
    close.argtypes = (w.HANDLE,)
    close.restype = w.BOOL
    info = k.GetFileInformationByHandleEx
    info.argtypes = (w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
    info.restype = w.BOOL
    set_info = k.SetFileInformationByHandle
    set_info.argtypes = (w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
    set_info.restype = w.BOOL

    def open_native(target, access, share, flags):
        handle = create(str(target), access, share, None, 3, flags | 0x00200000, None)
        if handle in (None, c.c_void_p(-1).value):
            raise c.WinError(c.get_last_error())
        return handle

    def verify_handle(handle, *, directory):
        attributes = (w.DWORD * 2)()
        if not info(handle, 9, attributes, c.sizeof(attributes)):  # FileAttributeTagInfo
            raise c.WinError(c.get_last_error())
        if attributes[0] & 0x400 or bool(attributes[0] & 0x10) != directory:
            raise OSError("Reparse point or unexpected type in QA history path")

    with contextlib.ExitStack() as stack:
        for folder in reversed(path.absolute().parents):
            # FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES. Do not share DELETE.
            directory_handle = open_native(folder, 0x81, 0x3, 0x02000000)
            stack.callback(close, directory_handle)
            verify_handle(directory_handle, directory=True)
        access = 0x80000000 | (0x10000 if delete else 0x40000000)
        handle = open_native(path, access, 0, 0)
        try:
            verify_handle(handle, directory=False)
            fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDONLY if delete else os.O_RDWR))
        except BaseException:
            close(handle)
            raise

        def delete_exact_file():
            value = c.c_ubyte(1)  # FILE_DISPOSITION_INFO.DeleteFile is a BOOLEAN.
            if not set_info(handle, 4, c.byref(value), c.sizeof(value)):
                raise c.WinError(c.get_last_error())

        with os.fdopen(fd, "rb" if delete else "r+b") as stream:
            yield stream, delete_exact_file


def _rewrite_qa_history(stream, data):
    stream.seek(0)
    stream.write(data)
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())
    stream.seek(0)
    if stream.read() != data:
        raise OSError("Could not verify the QA history bytes after writing")


def _restore_qa_history(before, checkpoint, *, game_closed, save_command, run_dir):
    """Preserve changed history evidence, then restore only this QA save's sidecars."""
    def contents(snapshot):
        return snapshot[0] if snapshot is not None else None

    current = {path: _qa_history_file(path) for path in before}
    changed = [path for path in before if contents(before[path]) != contents(current[path])]
    if not changed:
        return {"status": "UNCHANGED", "paths": [], "preserved": []}
    submitted = save_command.get("command_at")
    if (game_closed is not True or save_command.get("enter_sent") is not True
            or save_command.get("command") != "save " + QA_SAVE_NAME
            or type(submitted) not in (int, float) or not math.isfinite(submitted) or submitted <= 0):
        raise OSError("QA history differs without a proven save and game exit")
    if any(path not in checkpoint or checkpoint[path] != current[path] for path in changed):
        raise OSError("QA history differs from the owned save checkpoint")
    submitted_ns = round(submitted * 1_000_000_000)
    preserved = []
    for index, path in enumerate(changed, 1):
        observed = current[path]
        if observed is None:
            raise OSError(f"Missing QA history has no observed mutation time: {path}")
        if observed[1][3] < submitted_ns:
            raise OSError(f"Changed QA history predates submission: {path}")
        copy = _copy_save_check_evidence(
            path, run_dir / "save-check-history" / f"{index}-{path.parent.name}",
            expected=(observed[1][2], observed[1][3]))
        if not copy["verified"] or _qa_history_file(path) != observed:
            raise OSError(f"Cannot verify preserved QA history: {path}")
        preserved.append(copy)
    for path in changed:
        original = contents(before[path])
        with _locked_qa_history(path, delete=original is None) as (stream, delete_exact_file):
            require_desktop_lease("save_check_history_restore")
            info = os.fstat(stream.fileno())
            if (info.st_nlink != 1
                    or (stream.read(), _qa_history_stamp(info)) != current[path]):
                raise OSError(f"QA history changed before exclusive restoration: {path}")
            if original is None:
                delete_exact_file()
            else:
                try:
                    _rewrite_qa_history(stream, original)
                except OSError:
                    _rewrite_qa_history(stream, current[path][0])
                    raise
        if contents(_qa_history_file(path)) != original:
            raise OSError(f"QA history restoration differs: {path}")
    return {"status": "RESTORED", "paths": [str(path) for path in changed], "preserved": preserved}


def _save_check_crash_evidence(ctx, run_dir, observed, started_at, launched_at, sleep):
    directory = run_dir / "save-check-crash"
    evidence = {"directory": str(directory), "files": [], "errors": [],
                "crash_log": None}
    # Only the stable, freshly owned ESS and its exact paired co-save qualify.
    ess = Path(observed["path"])
    for path in (ess, ess.with_suffix(".skse")):
        expected = (observed["size"], observed["mtime_ns"])
        settle = None
        if path.suffix == ".skse":
            if not path.exists() and not path.is_symlink():
                evidence["missing_cosave"] = str(path)
                continue
            expected, settle = None, sleep
        evidence["files"].append(_copy_save_check_evidence(
            path, directory, expected=expected, newer_than=started_at, settle=settle))
    roots = [Path(ctx.ini) / "SKSE", Path(ctx.mo2) / "overwrite" / "SKSE"]
    if os.environ.get("MODOPS_CRASH_DIR"):
        roots.insert(0, Path(os.environ["MODOPS_CRASH_DIR"]))
    logs = []
    for root in roots:
        try:
            _save_check_no_symlinks(root)
            for path in root.glob("crash-*.log"):
                if path.is_symlink():
                    continue
                info = _save_check_file_stat(path)
                if info.st_mtime >= launched_at:
                    logs.append((info.st_mtime_ns, path, info.st_size))
        except OSError as exc:
            evidence["errors"].append(f"{root}: {type(exc).__name__}: {exc}")
    if logs:
        mtime_ns, path, size = max(logs, key=lambda item: item[0])
        copied = _copy_save_check_evidence(path, directory, expected=(size, mtime_ns))
        evidence["files"].append(copied)
        evidence["crash_log"] = copied["copy"]
    evidence["status"] = ("VERIFIED" if not evidence["errors"] and
                          all(item["verified"] for item in evidence["files"])
                          else "UNCERTAIN")
    return evidence


def dismiss_save_refusal(sender, command, capture, sleep, reference=None):
    """One bounded known-modal dismissal; only guarded Escape/Enter, no blind toggle."""
    evidence = {"closed": False, "screenshots": [], "keys": [], "reason": "DISMISSAL_UNVERIFIED"}
    if not (command.get("save_refusal") or {}).get("known_modal"):
        return evidence
    original = ((command.get("console_reference") or {}).get("before") or
                (command.get("refusal_frame") or {}).get("image"))
    def clear_world(frame):
        menu = save_refusal_proof(frame)
        if (not menu["regions_available"] or menu["blocked"] or not _save_check_world_frame(frame)):
            return False
        # Only UI dismissal may rebase the save reference. Require the same
        # world outside the central dialog/notification; an unrelated menu
        # must not become a fresh trusted world just because its panel moved.
        a, b = _paired_grids(original, frame["image"])
        indexes = [i for i in range(144) if not (3 <= i//16 <= 5 and 5 <= i%16 <= 10)
                   and not (i//16 == 0 and i%16 <= 4)]
        x, y = [a[i] for i in indexes], [b[i] for i in indexes]
        mx, my = statistics.mean(x), statistics.mean(y)
        denominator = math.sqrt(sum((v-mx)**2 for v in x) * sum((v-my)**2 for v in y))
        return bool(denominator and sum((v-mx)*(w-my) for v,w in zip(x,y)) / denominator >= CONSOLE_CLOSED_MATCH_MIN_CORR)
    try:
        def shot(label):
            sender.guard()
            frame = capture("save-refusal-" + label)
            evidence["screenshots"].append(frame)
            return frame
        if command.get("enter_sent"):
            if not (command.get("after_enter_console_proof") or {}).get("open"):
                return evidence
            # Waiting for a possibly delayed save can take the full timeout.
            # Re-prove the current console before Escape; the after-enter shot
            # alone is stale and must never authorize a menu-navigation key.
            current = shot("before-console-close")
            pair = command.get("console_reference") or {}
            fresh = _console_still_open_proof(pair["before"], pair["open"], current)
            evidence["console_open_before_escape"] = fresh
            if not fresh["open"] or not save_refusal_proof(current)["known_modal"]:
                return evidence
            sender.guard()
            sender.key("Escape")
            evidence["keys"].append("Escape")
            sleep(0.6)
        frame = shot("before-dismiss")
        if command.get("enter_sent"):
            pair = command.get("console_reference") or {}
            closed = _console_closed_proof(pair["before"], pair["open"], frame)
        else:
            closed = _console_closed_reference_proof(reference, frame, sender)
            closed = dict(closed, closed=closed["verified"])
        evidence["console_closed_before_dismissal"] = closed
        if not closed["closed"]:
            return evidence
        menu = save_refusal_proof(frame)
        if menu["known_modal"]:
            sender.guard()
            sender.key("Enter")
            evidence["keys"].append("Enter")
            sleep(1)
        elif menu["blocked"]:
            return evidence
        # A fading cannot-save notification is not a reason to press more keys.
        for index in range(4):
            frame = shot(f"closed-{index}")
            menu = save_refusal_proof(frame)
            if clear_world(frame):
                sleep(0.5)
                second = shot("closed-confirmed")
                proof = save_refusal_proof(second)
                if clear_world(second):
                    # Console closure was independently proved BEFORE Enter.
                    # Only the known modal's Enter was allowed afterwards: no
                    # console toggle, no letters, and no other menu inputs.
                    # The absolute post-load detector is diagnostic here; run24
                    # radial blur falsely resembles its bottom-panel signature.
                    evidence.update(closed=True, frame=second, reason="MODAL_CLOSED_VERIFIED",
                                    console_strategy="proven_closed_then_only_modal_enter",
                                    console_diagnostic=_postload_console_panel_proof(second))
                    return evidence
            sleep(1)
    except (ForegroundLost, OSError, ValueError, KeyError) as exc:
        evidence["error"] = f"{type(exc).__name__}: {exc}"
    return evidence


def run_save_load_check(ctx, sender, pid, *, health_check, process_alive,
                        window_state, capture, cpu_seconds, load_frame=None,
                        load_signal=None, clock=None, sleep=None, epoch=None,
                        save_timeout=SAVE_CHECK_SAVE_TIMEOUT,
                        load_timeout=SAVE_CHECK_LOAD_TIMEOUT,
                        post_seconds=SAVE_CHECK_POST_SECONDS, closed_world_reference=None,
                        run_dir=None, launched_at=None, pre_save_state=None, pre_save_restored=False,
                        post_load_state=None, history_checkpoint=None, second_attempt_fits=None):
    """One in-process, fail-closed save/load probe; no second launch or other save edits.

    second_attempt_fits() is asked after a game-refused save was dismissed, before the one retry:
    False means the native session cannot hold another save/load, so the probe ends UNVERIFIED
    NATIVE_SESSION_BUDGET instead of starting it.

    Injected callbacks make every path testable without Windows, MO2 or Skyrim.
    health_check is the world probe's crash/PID/dialog checker; when it reports a
    failure its original CRASH evidence remains authoritative.
    """
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    epoch = epoch or time.time
    load_signal = load_signal or (
        lambda at: papyrus_activity_signal(ctx, at, coc_at=at))
    if history_checkpoint is not None:
        history_checkpoint.clear()
    result = {"status": "UNVERIFIED", "reason": "NOT_STARTED",
              "save_path": None, "size": 0, "timings": {},
              "screenshot_after_load": None, "commands": {},
              "load_signal": None, "cleanup": {"removed": [], "errors": []}}
    candidates = _qa_save_paths(ctx)
    paths = [path for pair in candidates for path in pair]
    started_at = epoch()
    preexisting = [str(path) for path in paths if path.exists() or path.is_symlink()]

    def stop(status, reason, **details):
        result.update(status=status, reason=reason, **details)
        return result

    def wait_for_owned_save(deadline, submitted_at, *, check_health=False):
        """Wait only for the exact fresh QA .ess, nonempty and unchanged for 2s.

        Used both in the ordinary verification path and in finally after any
        attempted Enter, including failed screenshots, foreground loss and
        errors. No broad save glob, no retry of console input.
        """
        fingerprint, candidate, unchanged_since = None, None, None
        while True:
            if check_health and (health_check() or not process_alive()):
                return {"status": "HEALTH_FAILED"}
            for ess, _cosave in candidates:
                if ess.is_symlink():
                    return {"status": "SYMLINK", "path": str(ess)}
                try:
                    info = ess.stat()
                except FileNotFoundError:
                    continue
                if info.st_size <= 0 or info.st_mtime <= submitted_at:
                    continue
                current = (str(ess), info.st_size, info.st_mtime_ns)
                if current != fingerprint:
                    fingerprint, candidate, unchanged_since = current, ess, clock()
                if clock() - unchanged_since >= SAVE_CHECK_STABLE_SECONDS:
                    return {"status": "STABLE", "path": str(ess),
                            "size": info.st_size, "mtime_ns": info.st_mtime_ns}
            if clock() >= deadline:
                return {"status": "NOT_STABLE" if candidate is not None else "NOT_WRITTEN",
                        "path": str(candidate) if candidate else None}
            sleep(min(0.5, max(0.0, deadline - clock())))

    if preexisting:
        # A QA-named owner file is never overwritten and never deleted.
        return stop("UNVERIFIED", "SAVE_NAME_ALREADY_EXISTS", existing=preexisting)

    try:
        reference = closed_world_reference
        for attempt in range(2):
            if pre_save_state is not None:
                state = pre_save_state()
                result.setdefault("pre_save_states", []).append(state)
                ready = (qa_native_restored_ready(state) if pre_save_restored else
                         qa_native_ready(state) and state.get("equipment_restored") is True)
                if not ready:
                    return stop("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED")
            save_capture = capture if attempt == 0 else lambda label: capture("retry-" + label)
            command = send_guarded_console_command(
                sender, "save " + QA_SAVE_NAME, capture=save_capture,
                epoch=epoch, clock=clock, sleep=sleep, closed_world_reference=reference)
            result["commands"]["save"] = command
            result["commands"].setdefault("save_attempts", []).append(command)
            if command.get("reason") == "SAVE_REFUSED_BY_GAME":
                result.setdefault("save_refusals", []).append(command["save_refusal"])
                if attempt:
                    return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                # Modal handling has the same prior walk/PID provenance as the
                # console. A visual match alone never authorizes menu input.
                prior = command.get("before_closed_world_proof")
                if not prior:
                    prior = _console_closed_reference_proof(reference, command["refusal_frame"], sender)
                if not prior.get("verified"):
                    return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                if command.get("enter_attempted"):
                    settled = wait_for_owned_save(command["enter_clock"] + save_timeout,
                                                  command["command_at"], check_health=True)
                    result["cleanup"]["save_observation"] = settled
                    if settled["status"] != "NOT_WRITTEN":
                        return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                if any(p.exists() or p.is_symlink() for p in paths) or health_check() or not process_alive():
                    return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                dismissal = dismiss_save_refusal(sender, command, capture, sleep, reference)
                result["save_refusal_dismissal"] = dismissal
                if not dismissal["closed"]:
                    return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                if second_attempt_fits is not None and not second_attempt_fits():
                    return stop("UNVERIFIED", NATIVE_SESSION_BUDGET)
                reference = dict(closed_world_reference or {}, frame=dismissal["frame"],
                                 sent_at_checkpoint=sender.sent)
                continue
            if command["status"] != "SENT":
                if result.get("save_refusals"):
                    return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
                detail = command.get("reason") if command["status"] == "REFUSED" else command["status"]
                return stop("UNVERIFIED", "SAVE_INPUT_" + detail)
            break
        sent_at = command["command_at"]
        save_started = clock()
        # The timeout starts with Enter, not after screenshot/console cleanup.
        deadline = command["enter_clock"] + save_timeout
        if health_check() or not process_alive():
            return stop("FAIL", "GAME_HEALTH_FAILED_DURING_SAVE")
        observed = wait_for_owned_save(deadline, sent_at, check_health=True)
        result["cleanup"]["save_observation"] = observed
        if observed["status"] == "HEALTH_FAILED":
            return stop("FAIL", "GAME_HEALTH_FAILED_DURING_SAVE")
        if observed["status"] == "SYMLINK":
            return stop("FAIL", "SAVE_FILE_IS_SYMLINK")
        if observed["status"] != "STABLE":
            if result.get("save_refusals"):
                return stop("UNVERIFIED", "SAVE_REFUSED_BY_GAME")
            screens = command.get("screenshots") or {}
            if not screens.get("typed"):
                return stop("FAIL", "SAVE_NOT_WRITTEN_CONSOLE_TYPED_EVIDENCE_MISSING")
            if not screens.get("after_enter"):
                return stop("FAIL", "SAVE_NOT_WRITTEN_CONSOLE_AFTER_ENTER_EVIDENCE_MISSING")
            if observed["status"] == "NOT_STABLE":
                return stop("FAIL", "SAVE_FILE_NOT_STABLE_AFTER_CONSOLE_TYPED")
            return stop("FAIL", "SAVE_NOT_WRITTEN_AFTER_CONSOLE_TYPED")
        result["save_path"], result["size"] = observed["path"], observed["size"]
        if history_checkpoint is not None:
            sender.guard()
            if not process_alive():
                return stop("FAIL", "GAME_HEALTH_FAILED_AT_SAVE_CHECKPOINT")
            snapshot = _qa_history_snapshot(ctx)
            sender.guard()
            if not process_alive():
                return stop("FAIL", "GAME_HEALTH_FAILED_AT_SAVE_CHECKPOINT")
            history_checkpoint.update(snapshot)
        result["timings"]["save_s"] = round(clock() - save_started, 2)

        before = capture("save-check-before-load")
        if not _save_check_world_frame(before):
            return stop("FAIL", "PRELOAD_WORLD_FRAME_UNVERIFIED")
        # The save command has already proved its own closing Grave. Ensure the
        # pre-load closed-world frame still matches that verified frame before
        # trusting it as the load command's baseline. No input in between.
        def preload_native_world():
            # Read-only native state (sends no keys); any failure keeps the check UNVERIFIED.
            if post_load_state is None:
                return False
            try:
                state = post_load_state()
            except (NativeQAError, ForegroundLost, OSError, ValueError) as exc:
                result["preload_native_state"] = {"error": str(exc)}
                return False
            result["preload_native_state"] = state
            return qa_native_world_observed(state, pid)

        save_command = result["commands"]["save"]
        verified_close = ((save_command.get("console_close_proof") or {}).get("closed") is True
                          and save_command.get("sent_at_verified_close") == sender.sent)
        save_closed = (save_command.get("console_reference") or {}).get("closed")
        load_reference = {
            "source": "pre_load_closed", "frame": save_closed,
            "pid": pid, "sent_at_checkpoint": sender.sent,
            "world_qa_passed": (closed_world_reference or {}).get("world_qa_passed"),
            "walk_checks": (closed_world_reference or {}).get("walk_checks"),
            "save_close_verified": verified_close,
            "native_world": preload_native_world,
        }
        preload_proof = _console_closed_reference_proof(load_reference, before, sender)
        result["preload_closed_world_proof"] = preload_proof
        if not preload_proof["verified"]:
            return stop("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN")
        # This second checkpoint binds the load's own pre-Grave screenshot to
        # the most recently verified closed world. No key may intervene.
        load_reference["frame"] = before
        load_reference["sent_at_checkpoint"] = sender.sent
        command = send_guarded_console_command(
            sender, "load " + QA_SAVE_NAME, capture=capture,
            epoch=epoch, clock=clock, sleep=sleep,
            closed_world_reference=load_reference)
        result["commands"]["load"] = command
        if command["status"] != "SENT":
            detail = command.get("reason") if command["status"] == "REFUSED" else command["status"]
            return stop("UNVERIFIED", "LOAD_INPUT_" + detail)
        started = clock()
        deadline = started + load_timeout
        # Both capture callbacks target this launch's PID. A fast load can be
        # blank in the guarded after-Enter capture and visible by the first poll.
        samples = []
        after_enter_error = (command.get("screenshot_errors") or {}).get("after_enter")
        after_enter_path = command["screenshots"].get("after_enter")
        after_enter_frame = command.get("after_enter_loading_frame")
        if command.get("enter_sent") is True:
            if after_enter_error == "SCREENSHOT_BLANK" and after_enter_path is None:
                samples.append({"t": 0.0, "source": "commands.load.screenshot_errors.after_enter",
                                "pid": pid, "visible": False, "path": None, "error": after_enter_error})
            elif (not after_enter_error and _save_check_black_frame(after_enter_frame)
                  and after_enter_path == after_enter_frame["path"]):
                samples.append({"t": 0.0, "source": "commands.load.after_enter_loading_frame",
                                "pid": pid, "visible": False, "path": after_enter_path, "error": None})
        result["loading_samples"] = samples
        loading_seen = bool(samples)
        last_frame_at = float("-inf")
        while clock() < deadline:
            if health_check() or not process_alive():
                return stop("FAIL", "GAME_HEALTH_FAILED_DURING_LOAD")
            signal = load_signal(command["command_at"])
            if signal:
                result["load_signal"] = {"source": "papyrus_activity",
                                         "evidence": signal}
                break
            if load_frame is not None and clock() - last_frame_at >= 5:
                last_frame_at = clock()
                frame = load_frame()
                visible = _save_check_world_frame(frame)
                if not visible and (frame.get("error") == "SCREENSHOT_BLANK" or
                                    ("path" in frame and "image" in frame)):
                    loading_seen = True
                samples.append({"t": round(clock() - started, 2),
                                "visible": visible, "path": frame.get("path"),
                                "error": frame.get("error")})
                if loading_seen and visible:
                    result["load_signal"] = {"source": "loading_then_world_frames"}
                    break
            sleep(min(2.0, max(0.0, deadline - clock())))
        if result["load_signal"] is None:
            return stop("FAIL", "LOAD_WORLD_TIMEOUT")
        result["timings"]["reload_s"] = round(clock() - started, 2)

        first = capture("save-check-after-load")
        result["screenshot_after_load"] = first
        if not _save_check_world_frame(first):
            return stop("FAIL", "POSTLOAD_WORLD_FRAME_UNVERIFIED")
        # A dark world region can resemble the console panel. The guarded
        # native state reports the active UI and playable world for this PID.
        first_closed = _postload_console_proof(first, pid, post_load_state, sender.guard)
        command["screenshots"]["post_load_closed"] = first.get("path")
        command["console_close_proof"] = {"after_load": first_closed}
        if not first_closed["closed"]:
            return stop("FAIL", first_closed["reason"])
        first_cpu = cpu_seconds()
        if first_cpu is None:
            return stop("FAIL", "POSTLOAD_CPU_UNVERIFIED")
        post_started = clock()
        while clock() - post_started < post_seconds:
            if health_check() or not process_alive():
                return stop("FAIL", "GAME_HEALTH_FAILED_AFTER_LOAD")
            window = window_state()
            if window.get("window_found") is not True or window.get("hung") is not False:
                return stop("FAIL", "POSTLOAD_WINDOW_UNRESPONSIVE", window=window)
            sleep(min(2.0, max(0.0, post_seconds - (clock() - post_started))))
        if health_check() or not process_alive():
            return stop("FAIL", "GAME_HEALTH_FAILED_AFTER_LOAD")
        window = window_state()
        if window.get("window_found") is not True or window.get("hung") is not False:
            return stop("FAIL", "POSTLOAD_WINDOW_UNRESPONSIVE", window=window)
        last = capture("save-check-post-20s")
        result["post_load_screenshot"] = last
        if not _save_check_world_frame(last):
            return stop("FAIL", "POSTLOAD_WORLD_FRAME_UNVERIFIED")
        final_closed = _postload_console_proof(last, pid, post_load_state, sender.guard)
        command["screenshots"]["post_20s_closed"] = last.get("path")
        command["console_close_proof"]["post_20s"] = final_closed
        if not final_closed["closed"]:
            return stop("FAIL", final_closed["reason"])
        last_cpu = cpu_seconds()
        wall = clock() - post_started
        delta = (last_cpu - first_cpu) if last_cpu is not None else None
        try:
            frame_change = grid_luminance_difference(first["image"], last["image"])
        except (ValueError, TypeError, KeyError):
            frame_change = None
        result["timings"]["post_load_s"] = round(wall, 2)
        result["post_load_checks"] = {
            "frame_grid_delta": frame_change, "cpu_delta_s": delta,
            "window": window, "process_alive": True}
        if (delta is None or wall < post_seconds or
                delta / wall < WORLD_MIN_IDLE_CPU_PER_WALL or
                frame_change is None or frame_change <= WORLD_MIN_IDLE_FRAME_CHANGE):
            return stop("FAIL", "POSTLOAD_WORLD_NOT_STABLE")
        return stop("PASS", "SAVE_RELOAD_VERIFIED")
    except (NativeQAError, ForegroundLost) as exc:
        return stop("UNVERIFIED", "PRE_SAVE_STATE_UNVERIFIED", error=str(exc))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return stop("FAIL", "SAVE_CHECK_DRIVER_ERROR",
                    error=f"{type(exc).__name__}: {exc}")
    finally:
        # Enter may have been delivered even when the sender later refuses on
        # focus loss or a post-Enter screenshot/close proof. The game can write
        # the exact QA save *after* that early return. Never exit immediately
        # and let a delayed file poison the next SAVE_NAME_ALREADY_EXISTS check.
        cleanup = result["cleanup"]
        saved = result["commands"].get("save") or {}
        entered = saved.get("enter_attempted", False)
        observed = cleanup.get("save_observation") or {}
        unsettled = False
        not_created = False
        if entered and observed.get("status") != "STABLE":
            waited_at = clock()
            try:
                observed = wait_for_owned_save(
                    saved["enter_clock"] + save_timeout, saved["command_at"])
            except (OSError, ValueError, TypeError) as exc:
                observed = {"status": "CHECK_ERROR",
                            "error": f"{type(exc).__name__}: {exc}"}
            cleanup["settle_wait_s"] = round(clock() - waited_at, 2)
            cleanup["save_observation"] = observed
            if observed["status"] == "STABLE":
                cleanup["late_save_stable"] = observed["path"]
                result["save_path"], result["size"] = observed["path"], observed["size"]
            else:
                # A rejected in-game save (e.g. "cannot save now") leaves no
                # QA file at all. That is NOT an unstable-file cleanup race.
                # An existing .ess or .skse (even zero-byte) stays uncertain.
                try:
                    not_created = (observed["status"] == "NOT_WRITTEN" and
                                   not any(p.exists() or p.is_symlink()
                                           for p in paths))
                except OSError:
                    not_created = False
                unsettled = not not_created
                cleanup["absence_verified"] = bool(not_created)
        # Only paths absent before this opt-in check are eligible. Never glob,
        # recurse, retry input, or delete owner saves with a different stem.
        load = result["commands"].get("load") or {}
        # A crash/focus loss after Enter can surface as an UNVERIFIED sender
        # refusal before the health check. Every unsuccessful attempt needs evidence.
        failed_load = (load.get("enter_attempted") and
                       result["status"] != "PASS" and
                       observed.get("status") == "STABLE")
        crash_evidence = None
        if failed_load:
            if run_dir is None:
                run_dir = (Path(ctx.profile_dir) / "modops-worldqa" /
                           dt.datetime.fromtimestamp(started_at).strftime("%Y%m%d-%H%M%S"))
            try:
                run_dir = Path(run_dir)
                if run_dir.parent != Path(ctx.profile_dir) / "modops-worldqa":
                    raise ValueError("crash evidence must stay in this profile's world QA run")
                crash_evidence = _save_check_crash_evidence(
                    ctx, run_dir, observed, started_at,
                    started_at if launched_at is None else launched_at, sleep)
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                crash_evidence = {"status": "UNCERTAIN", "files": [],
                                  "errors": [f"{type(exc).__name__}: {exc}"]}
            result["crash_evidence"] = crash_evidence
            unsettled = unsettled or crash_evidence["status"] != "VERIFIED"
        for path in paths:
            try:
                if failed_load and (path.exists() or path.is_symlink()):
                    copied = next((item for item in crash_evidence["files"]
                                   if item["source"] == str(path)), None)
                    if crash_evidence["status"] == "VERIFIED" and copied:
                        try:
                            info = _save_check_file_stat(path)
                            if ((info.st_size, info.st_mtime_ns) !=
                                    (copied["size"], copied["mtime_ns"]) or
                                    hash_file(path) != copied["source_sha256"]):
                                raise OSError("source changed before cleanup")
                        except OSError as exc:
                            copied.update(verified=False, error=f"{type(exc).__name__}: {exc}")
                            crash_evidence["status"] = "UNCERTAIN"
                    if crash_evidence["status"] != "VERIFIED" or not copied:
                        unsettled = True
                        cleanup.setdefault("preserved_evidence", []).append(str(path))
                        continue
                if path.is_symlink():
                    cleanup["errors"].append(f"symlink preserved: {path}")
                elif path.is_file():
                    info = path.stat()
                    if unsettled or not_created:
                        # No stable proof: preserve even if the filesystem's
                        # mtime compares <= started_at. The preflight already
                        # established that this exact QA name was absent.
                        # Windows timestamp precision or an injected test
                        # clock must never turn a zero-byte file into a
                        # cleanup error (nor authorize deleting it).
                        unsettled = True
                        not_created = False
                        cleanup.setdefault("preserved_unstable", []).append(str(path))
                    elif info.st_mtime <= started_at:
                        # This ownership check remains mandatory when cleanup
                        # otherwise has stable evidence to allow unlinking.
                        cleanup["errors"].append(f"older file preserved: {path}")
                    elif (entered and path.suffix.casefold() == ".ess" and
                          observed.get("status") == "STABLE" and
                          str(path) == observed["path"] and
                          (info.st_size != observed["size"] or
                           info.st_mtime_ns != observed["mtime_ns"])):
                        unsettled = True
                        cleanup.setdefault("preserved_unstable", []).append(str(path))
                    else:
                        path.unlink()
                        cleanup["removed"].append(str(path))
            except OSError as exc:
                cleanup["errors"].append(f"{path}: {type(exc).__name__}: {exc}")
        if cleanup["errors"]:
            cleanup["status"] = "FAILED"
            result["status"], result["reason"] = "FAIL", "QA_SAVE_CLEANUP_FAILED"
        elif unsettled:
            cleanup["status"] = "UNCERTAIN"
            cleanup["prior_status"], cleanup["prior_reason"] = (
                result["status"], result["reason"])
            result["status"], result["reason"] = "UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN"
        elif not_created:
            cleanup["status"] = "NOT_CREATED"
            cleanup["prior_status"], cleanup["prior_reason"] = (
                result["status"], result["reason"])
            result["status"], result["reason"] = "UNVERIFIED", (
                "SAVE_REFUSED_BY_GAME" if result.get("save_refusals") else "SAVE_FILE_NOT_CREATED")
        else:
            cleanup["status"] = "VERIFIED" if entered else "NOT_REQUIRED"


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
    """Add the mod mapping to a stability.latest_crash dict (or None); an already mapped dict is kept."""
    if not crash or "mapping" in crash:
        return crash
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


_COC_STAMP = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
_COC_EVENT_TID = re.compile(r"\bevent=(QA_[A-Z_]+)\b.*?\btid=(\d+)\b")
_COC_STAMP_MS = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})\]")


def native_session_expiry_restore(lines):
    """Proof that ModOpsQACoc restored the player when its control session expired.

    The plugin's control session is fixed (900 s from kDataLoaded); at expiry one main-thread
    task runs RestoreAll() and then logs QA_NATIVE_SESSION_EXPIRED. RestoreAll checks the same
    state as the restore reply (equipment, god mode and tutorials against the captured originals).
    Only the last two events that task logged on that thread directly before the expiry, equipment
    and native state both *_RESTORED_VERIFIED within one second of it, count; nothing else (an
    older restore, an UNVERIFIED line, a missing line) does. Returns the three log lines, else None."""
    events = []
    for line in lines:
        found = _COC_EVENT_TID.search(line)
        if found:
            events.append((found.group(1), found.group(2), line.strip()))
    expiry = [i for i, (event, _tid, _line) in enumerate(events) if event == "QA_NATIVE_SESSION_EXPIRED"]
    if len(expiry) != 1:
        return None
    tid = events[expiry[0]][1]
    before = [row for row in events[:expiry[0]] if row[1] == tid][-2:]
    if [row[0] for row in before] != ["QA_EQUIPMENT_RESTORED_VERIFIED", "QA_NATIVE_STATE_RESTORED_VERIFIED"]:
        return None
    if any(event == "QA_PREPARE_VERIFIED" for event, _tid, _line in events[expiry[0] + 1:]):
        return None
    proof = [row[2] for row in before] + [events[expiry[0]][2]]
    try:
        stamps = [dt.datetime.strptime(_COC_STAMP_MS.match(line).group(1), "%Y-%m-%d %H:%M:%S.%f")
                  for line in proof]
    except (AttributeError, ValueError):
        return None
    if not dt.timedelta(0) <= stamps[2] - stamps[0] <= dt.timedelta(seconds=1):
        return None
    return proof


# ModOpsQACoc.cpp StartClockPoster: the control session ends a fixed 900 s after kDataLoaded
# (QA_DATA_LOADED_ARMED); afterwards PostControl ignores every request.
NATIVE_SESSION_S = 900.0
# One table of worst-case step costs (seconds), all derived from the timeout constants the steps
# really use (module globals are read when a cost is asked for, never cached). Every native step
# after the menus is gated on session_left() >= its own cost + the mandatory tail (restore +
# reserve); a step that does not fit is skipped as UNVERIFIED NATIVE_SESSION_BUDGET and the run
# goes straight to native.restore.
NATIVE_STATE_WAIT_S = 12.0         # await_state(timeout=12) default
NATIVE_RESERVE_S = 20.0            # fixed safety reserve kept after native.restore
NATIVE_MCM_MIN_S = 60.0            # least useful MCM budget [INFERENCE: both UI phases took ~106 s in the passing runs]
NATIVE_OCCLUSION_RECOVERY_S = 4 * (0.8 + 0.5)   # recover_after_walk_occlusion: 4 x (S key 800 ms + settle 0.5 s)
# Screenshots of the native steps are abandoned after this long (a capture that outlives it never
# writes). The recorded full-size captures of the passing runs took at most 2.06 s
# (modops-world.json "*_capture_s" of 20261125-091255 and 20261125-200542), so 4 s is twice that.
CAPTURE_TIMEOUT_S = 4.0
ARRIVAL_CAPTURE_TIMEOUT_S = 10  # arrival/protection frames: before the session budget matters, a timeout fails protection
FOCUS_RETURN_S = 8.0               # one policy-checked focus return before a console send or a state read
CONSOLE_OPEN_S, CONSOLE_PAUSE_S, CONSOLE_ENTER_S, CONSOLE_CLOSE_S = 0.6, 1.5, 1.0, 0.6  # send_guarded_console_command sleeps
CONSOLE_KEY_GAP_S = 0.04           # sleep between two typed characters
LOAD_POLL_OVERSHOOT_S = 3.0 + 2.0  # a loading frame (3 s capture) and the poll sleep after the last deadline check
NATIVE_SESSION_BUDGET = "NATIVE_SESSION_BUDGET"
NATIVE_RESTORE_S = NATIVE_REQUEST_TIMEOUT_S + NATIVE_STATE_WAIT_S
NATIVE_TAIL_S = NATIVE_RESTORE_S + NATIVE_RESERVE_S   # mandatory after any skippable step
VISION_RESULT_TIMEOUT_S = 360.0


def console_cost_s(command, *, save=False):
    """Worst-case seconds of one send_guarded_console_command: its fixed sleeps, the typing gap
    and one capture per proof frame (before, open, paused, typed, after Enter and, for a save,
    the closing frame), each bounded by CAPTURE_TIMEOUT_S."""
    sleeps = CONSOLE_OPEN_S + CONSOLE_PAUSE_S + CONSOLE_ENTER_S + (CONSOLE_CLOSE_S if save else 0.0)
    frames = 6 if save else 5
    return sleeps + CONSOLE_KEY_GAP_S * (len(command) - 1) + frames * CAPTURE_TIMEOUT_S


def native_step_cost_s(step):
    """Worst-case seconds of one native step, derived from its real timeout constants."""
    import modops_combat_qa
    import modops_uiqa
    visit_console = max(console_cost_s(c) for c in modops_visits.VISIT_COMMANDS)
    visit = (visit_console + FOCUS_RETURN_S + modops_visits.ARRIVAL_TIMEOUT_S + modops_visits.STABLE_S
             + modops_visits.POLL_S + SKYLINK_TIMEOUT)
    # Walk interruptions (focus pauses of up to WALK_FOREGROUND_RETURN_S, at most
    # WALK_MAX_INTERRUPTIONS), the after-walk capture, up to 4 recovery captures and their key presses,
    # and the perf_stop request.
    walk_post = (NATIVE_REQUEST_TIMEOUT_S + NATIVE_OCCLUSION_RECOVERY_S + 5 * CAPTURE_TIMEOUT_S)
    # pre-save state, the re-read after combat_quiet, and the two post-load reads: each a request
    # plus one focus return; combat_quiet adds a request and a 1 s sleep
    state_reads = 4 * (NATIVE_REQUEST_TIMEOUT_S + FOCUS_RETURN_S) + NATIVE_REQUEST_TIMEOUT_S + 1.0
    table = {
        "equipment_restore": NATIVE_REQUEST_TIMEOUT_S + NATIVE_STATE_WAIT_S,
        "walk_post": walk_post,
        # vista sample: lock, reset, start, stop and release requests, the settle and the sample
        "vista_perf": (5 * NATIVE_REQUEST_TIMEOUT_S + modops_combat_qa.PERF_VISTA_SETTLE_S
                       + modops_combat_qa.PERF_VISTA_SECONDS),
        # perf yaw step of the extension: a request plus its 2 s wait
        "perf_yaw": NATIVE_REQUEST_TIMEOUT_S + 2.0,
        # walk + its focus pauses + perf_start and perf_sample + the 40 s perf extension + walk_post
        "walk_perf": (WALK_SECONDS + WALK_MAX_INTERRUPTIONS * WALK_FOREGROUND_RETURN_S
                      + 2 * NATIVE_REQUEST_TIMEOUT_S + PERF_EXTENSION_MAX_S + walk_post),
        # the idle wait, one focus pause inside it and the final capture
        "idle": IDLE_SECONDS + WALK_FOREGROUND_RETURN_S + CAPTURE_TIMEOUT_S,
        # one attempt: state reads, save console + file wait, pre-load capture, load console + load
        # wait, post-load capture, post-load window and the closing capture (the refusal retry and
        # every extra diagnostic cycle are gated on their own)
        "save_check": (state_reads + console_cost_s("save " + QA_SAVE_NAME, save=True)
                       + min(SAVE_CHECK_SAVE_TIMEOUT, SAVE_CHECK_GATE_SAVE_S) + CAPTURE_TIMEOUT_S
                       + console_cost_s("load " + QA_SAVE_NAME) + min(SAVE_CHECK_LOAD_TIMEOUT, SAVE_CHECK_GATE_LOAD_S)
                       + LOAD_POLL_OVERSHOOT_S + CAPTURE_TIMEOUT_S + SAVE_CHECK_POST_SECONDS
                       + 2.0 + CAPTURE_TIMEOUT_S),
        # budget-exempt menu close after an early exit: 4 x (Escape + 0.2 s + polls) with a bounded
        # state read after the Escape and after every poll, plus the cleanup read before it
        "menu_close": (4 * (0.2 + modops_uiqa.CLOSE_POLLS * 0.25
                            + (1 + modops_uiqa.CLOSE_POLLS) * modops_uiqa.CLOSE_READ_TIMEOUT_S)
                       + modops_uiqa.CLOSE_READ_TIMEOUT_S),
        "mcm_min": NATIVE_MCM_MIN_S,
        "visit": visit,
        "visits": len(modops_visits.VISITS) * visit,
        "restore": NATIVE_RESTORE_S,
        "reserve": NATIVE_RESERVE_S,
    }
    return table[step]


MENUS_LATER_STEPS = ("menu_close", "equipment_restore", "walk_perf", "idle")


def native_now():
    return time.time()


class NativeSessionBudget:
    """session_left(now) = native session end (QA_DATA_LOADED_ARMED + 900 s) - now, plus the one
    gate every later native step asks."""

    def __init__(self, end, clock=None):
        self.end, self.clock, self.skipped = end, clock or native_now, []

    def session_left(self, now=None):
        return self.end - (self.clock() if now is None else now)

    def fits(self, step, *, extra=0.0):
        """True when the step (own worst cost + `extra` for steps that must still follow) and the
        mandatory tail fit into the session; otherwise the skip is recorded."""
        left = self.session_left()
        need = native_step_cost_s(step) + extra + NATIVE_TAIL_S
        if left >= need:
            return True
        self.skipped.append({"step": step, "left_s": round(left, 1), "need_s": round(need, 1)})
        return False

    def deadline_before(self, *later):
        """Epoch by which a bounded phase must end so that the `later` steps and the tail still fit."""
        return self.end - sum(native_step_cost_s(s) for s in later) - NATIVE_TAIL_S


def run_vista_perf(request, wait, budget, frame_generation):
    """Locked weather and hour, settle, one fixed rendered-frame sample, release.

    `request(command)` is the perf_request wrapper (None for a refused or lost reply), `wait(s)` is true
    when the run must stop (then None is returned). A step that does not fit the native session is
    UNVERIFIED, never skipped silently."""
    import modops_combat_qa as qa
    if budget is not None and not budget.fits(
            "vista_perf", extra=native_step_cost_s("walk_post") + native_step_cost_s("idle")):
        return {"status": "UNVERIFIED", "reason": "PERF_VISTA_" + NATIVE_SESSION_BUDGET}
    locked, frames = request("vista_lock"), None
    try:
        if isinstance(locked, dict) and locked.get("vista_locked") is True:
            if wait(qa.PERF_VISTA_SETTLE_S):
                return None
            request("perf_reset")
            request("perf_start")
            if wait(qa.PERF_VISTA_SECONDS):
                return None
            frames = qa.native_perf(request("perf_stop"))
    finally:
        request("vista_release")
    return qa.evaluate_vista_perf(frames, locked, frame_generation)


def before_native_deadline(deadline, fn, *args, clock=time.time):
    """Run a vision job only while the native session deadline (epoch) has not passed; a job
    that starts late is UNVERIFIED and never calls the vision backend."""
    if clock() >= deadline:
        return {"status": "UNVERIFIED", "reason": "JUDGE_NATIVE_SESSION_DEADLINE"}
    return fn(*args)


def native_session_deadline(lines, launched):
    """Wall-clock epoch by which every vision wait must have ended: the session end minus the
    mandatory tail (native.restore + reserve)."""
    return native_session_end(lines, launched) - NATIVE_TAIL_S


def native_session_end(lines, launched):
    """Wall-clock epoch at which the plugin's control session ends: the first QA_DATA_LOADED_ARMED
    of this launch + 900 s. Without a readable arm line the launch time (always earlier)
    is the base, so an unknown arm time only makes the bound stricter."""
    base = launched
    for line in lines:
        found = _COC_EVENT_TID.search(line)
        if found and found.group(1) == "QA_DATA_LOADED_ARMED":
            stamp = _COC_STAMP_MS.match(line)
            try:
                armed = dt.datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S.%f").timestamp()
            except (AttributeError, ValueError, OverflowError):
                break
            if armed >= launched:
                base = armed
            break
    return base + NATIVE_SESSION_S


def settle_vision_jobs(jobs, deadline, *, clock=time.time, cap_s=VISION_RESULT_TIMEOUT_S):
    """Collect vision verdicts without ever waiting past `deadline` (epoch).

    A verdict still running at the deadline (or after cap_s) is UNVERIFIED, never PASS; a job
    that has not started is cancelled so it stops occupying the vision backend."""
    out = {}
    for what, job in jobs.items():
        if isinstance(job, dict):
            out[what] = job
            continue
        remaining = deadline - clock()
        try:
            out[what] = job.result(timeout=max(0.0, min(cap_s, remaining)))
        except TimeoutError:
            job.cancel()
            out[what] = {"status": "UNVERIFIED", "reason": (
                "JUDGE_NATIVE_SESSION_DEADLINE:" if remaining <= cap_s else "JUDGE_TimeoutError:") + what}
        except Exception as exc:
            out[what] = {"status": "UNVERIFIED", "reason": "JUDGE_" + type(exc).__name__ + ":" + what}
    return out


def coc_command_time(ctx, since):
    """Timestamp of this launch's one-shot UI-task COC_SUBMITTED event.

    The native plugin logs transitions before and after opening the console.
    Only a completed submission may anchor the Papyrus world-signal gate.
    """
    for command in reversed(coc_command_rows(ctx, since)):
        if command["at"] is not None:
            return command["at"]
    return None


def papyrus_activity_signal(ctx, since, *, coc_at=None, threshold=25,
                            include_coc_second=False, allow_pending_followup=False):
    """True only after COC, a dense initialization burst and script lines 20+ s later.

    The Papyrus line's own timestamp is used, not the host polling time.
    With allow_pending_followup, return a real burst with followup_at=None
    only when a complete signal is absent. Including the COC second still
    requires callers to separately verify current native world state.
    """
    coc_at = coc_at if coc_at is not None else coc_command_time(ctx, since)
    if coc_at is None:
        return None
    path = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log"
    try:
        if path.stat().st_mtime < since:
            return None
        raw_lines = path.read_bytes().splitlines()
    except OSError:
        return None
    seconds = []
    for raw in raw_lines:
        instant = _line_epoch(raw)
        if instant is not None and (instant > coc_at or include_coc_second and instant == coc_at):
            seconds.append(instant)
    minimum = threshold if allow_pending_followup else threshold + 1
    if len(seconds) < minimum:
        return None
    pending = None
    for i, stamp in enumerate(seconds):
        if stamp - coc_at > 120:
            break
        j = i
        while j < len(seconds) and seconds[j] - stamp <= 8:
            j += 1
        if j - i < threshold:
            continue
        late = next((value for value in seconds[j:] if value >= stamp + 20), None)
        burst = {"signal": "papyrus_activity", "coc_at": coc_at,
                 "burst_at": stamp, "burst_lines": j - i, "followup_at": late,
                 "followup_delay": None if late is None else round(late - stamp, 2),
                 "verified": False}
        if late is not None:
            return burst
        if allow_pending_followup and pending is None:
            pending = burst
    return pending


def _single_executed_coc(commands):
    if not isinstance(commands, list) or len(commands) != 1 or not isinstance(commands[0], dict):
        return None
    row = commands[0]
    line = row.get("line")
    at = row.get("at")
    if (not isinstance(line, str) or type(at) not in (int, float) or
            (type(at) is float and not math.isfinite(at))):
        return None
    stamp = _COC_STAMP.match(line)
    submitted = re.search(
        r"^\[[^\]]+\](?:[ \t]+\[[^\]]+\])*[ \t]+event=COC_SUBMITTED[ \t]+"
        r"command\[coc riverwood\][ \t]+execute\[true\](?:[ \t]+tid=\d+)?[ \t]*$",
        line, re.IGNORECASE)
    if stamp is None or submitted is None:
        return None
    try:
        logged_at = dt.datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
    except (ValueError, OverflowError, OSError):
        return None
    return at if at == logged_at else None


def _smoke_papyrus_followup(ctx, since, read_state, guard, pid):
    """Prove continued smoke-world readiness after a real initialization burst."""
    command_at = _single_executed_coc(coc_command_rows(ctx, since))
    if command_at is None or command_at + 1.5 < since:
        return None
    burst = papyrus_activity_signal(ctx, since, coc_at=command_at, include_coc_second=True,
                                    allow_pending_followup=True)
    if burst is None or burst["followup_at"] is not None:
        return burst
    try:
        guard()
        started = time.time()
        if started - burst["burst_at"] < 20:
            return None
        require_desktop_lease("worldqa_smoke_followup")
        reply = read_state()
        require_desktop_lease("worldqa_smoke_followup")
        guard()
    except (NativeQAError, ForegroundLost, OSError, ValueError):
        return None
    followed = time.time()
    if not qa_native_world_observed(reply, pid) or not 0 <= followed - started <= 3:
        return None
    return dict(burst, followup_at=followed, followup_delay=round(followed - burst["burst_at"], 2),
                followup_source="native_state", native_followup_started_at=started,
                native_followup_state=reply)


def calibration_sample(ctx, st, pid, launched):
    """Secondary signals, recorded for calibration only: seconds since launch, process CPU seconds
    and skse64.log size. They never decide a result."""
    try:
        skse_bytes = (Path(ctx.ini) / "SKSE" / "skse64.log").stat().st_size
    except OSError:
        skse_bytes = None
    return {"t": round(time.time() - launched, 1), "cpu_s": st._process_cpu_seconds(pid),
            "skse_log_bytes": skse_bytes}


def skse_plugin_loaded(ctx, since, marker):
    """Whether this launch's skse64.log shows a plugin whose path contains `marker` (lowercase) loaded: a line
    'plugin <path> (<version> <name> <version>) loaded correctly (handle N)'. A rejection line for that plugin
    (disabled, incompatible, could not load, ...) or a log older than the launch is not loaded.
    Only the text after the last 'SKSE64 runtime: initialize' counts (the log can hold several launches)."""
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    out = {"loaded": False, "line": None, "rejected_lines": [], "log": str(log)}
    try:
        if log.stat().st_mtime < since:
            return out
        text = log.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return out
    starts = [m.start() for m in re.finditer(r"(?im)^SKSE64 runtime: initialize", text)]
    if starts:
        text = text[starts[-1]:]
    for line in text.splitlines():
        if marker not in line.casefold():
            continue
        if _COC_REJECTED.search(line):
            out["rejected_lines"].append(line.strip())
        elif re.match(r"(?i)^plugin\s", line) and "loaded correctly" in line.casefold():
            out["line"] = line.strip()
    out["loaded"] = out["line"] is not None and not out["rejected_lines"]
    return out


def coc_plugin_evidence(ctx, since):
    """Whether this launch loaded the distinct, pinned ModOpsQACoc.dll."""
    return skse_plugin_loaded(ctx, since, "modopsqacoc.dll")


def skylink_enabled(ctx):
    """True only when the catalogue's qa_tools.skylink.enabled is the boolean true. A missing or
    unreadable catalogue reads as disabled: SkyLink is optional evidence, never a launch requirement."""
    import modops
    try:
        return modops.load_json(ctx.catalogue)["qa_tools"]["skylink"]["enabled"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _coc_log_lines(ctx, since):
    """Read only this VERIFY launch's ModOpsQACoc.log, never legacy CocOnLoad."""
    log = Path(ctx.ini) / "SKSE" / COC_LOG
    try:
        if log.stat().st_mtime < since:
            return []
        return log.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []


def coc_log_tail(ctx, since, lines=12):
    """Bounded QA transition evidence from the new named SKSE plugin log."""
    return _coc_log_lines(ctx, since)[-lines:]


def message_box_menu_evidence(ctx, since):
    """Exact menu events only; legacy menu_blocked/console/pause is ambiguous.

    Requires native QA_MESSAGE_BOX_OPEN_EVENT / CLOSE_EVENT telemetry. The
    current DLL does not emit it; missing telemetry never proves a message box.
    """
    latest = None
    for line in _coc_log_lines(ctx, since):
        event = re.search(r"\bevent=QA_MESSAGE_BOX_(OPEN|CLOSE)_EVENT\b", line)
        if event:
            latest = {"open": event.group(1) == "OPEN", "line": line.strip(),
                      "source": "MessageBoxMenu_open_close_event"}
    return latest if latest and latest["open"] else None


def qa_coc_events(ctx, since):
    """Parse timed, thread-tagged native transitions for the world QA receipt."""
    events = []
    for line in _coc_log_lines(ctx, since):
        event = re.search(r"\bevent=(QA_[A-Z_]+|COC_SUBMITTED)\b", line)
        stamp = _COC_STAMP.match(line)
        if not (event and stamp):
            continue
        try:
            at = dt.datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
        except (ValueError, OverflowError):
            continue
        tid = re.search(r"\btid=(\d+)\b", line)
        events.append({"event": event.group(1), "at": at,
                       "thread_id": int(tid.group(1)) if tid else None,
                       "line": line})
        if len(events) >= 256:
            break
    return events


def qa_input_trace(ctx, since):
    """Keep the bounded native keyboard trace separately from transition events."""
    lines = [line for line in _coc_log_lines(ctx, since)
             if "event=QA_INPUT_" in line or "event=QA_SPRINT_TRACE" in line]
    trace_log = Path(ctx.ini) / "SKSE" / "ModOpsQACoc.trace.log"
    try:
        if trace_log.stat().st_mtime >= since:
            lines.extend(trace_log.read_text(encoding="utf-8-sig", errors="replace").splitlines())
    except OSError:
        pass
    return {"lines": lines[:520],
            "truncated": len(lines) > 520 or any("event=QA_INPUT_TRACE_LIMIT_REACHED" in line or
                                                  "event=QA_INPUT_TRACE_OVERFLOW" in line for line in lines)}


def coc_command_rows(ctx, since):
    """Only a one-shot COC_SUBMITTED event can establish command provenance."""
    commands = []
    for line in _coc_log_lines(ctx, since):
        if ("event=COC_SUBMITTED" not in line or
                "command[coc riverwood]" not in line.casefold()):
            continue
        stamp = _COC_STAMP.match(line)
        at = None
        if stamp:
            try:
                at = dt.datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
            except ValueError:
                pass
        commands.append({"line": line, "at": at})
    return commands


def _papyrus_marker(ctx, since):
    """Cheap size/mtime stamp, restricted to this launch's Papyrus log."""
    path = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log"
    try:
        info = path.stat()
        if info.st_mtime < since:
            return None
        return (info.st_size, info.st_mtime_ns)
    except OSError:
        return None


# Read-only visual anchor from the verified *unobscured* menu-background
# screenshot in the 2026-11-16 04:14 live run (menu-stall-120.png). The
# quantized 16x9 luminance cells are pinned evidence, NOT a generic Skyrim
# screen recognizer. A different modded menu/background must fail closed.
_MENU_STALL_BG_CELLS_B64 = (
    "iX6HycStenSVxca/wrixqJWLdFBqaFhNXnqBipGWnGxZTEZLX1xlV1haXG54jJxh"
    "EDZSaXlkaHh2bXuDdI5RXAgLKEN2YHN9gnJuVDlXLUQJBAwXWWZtb0kxRDYlDQgx"
    "CAUDAgMTExwZIFx4NwsHAgMDAgICAhkeGhouGwcGAwIAAgMCAQEDEBAaFAUEBAMC"
)
_MENU_STALL_BG = {"grid_size": [16, 9],
                  "grid": list(base64.b64decode(_MENU_STALL_BG_CELLS_B64))}
_MENU_STALL_MIN_SHAPE_CORR = 0.94
# Tight gate for *unobscured* news-free, console-free rescue. The observed
# 120 s screenshot differs from this integer-quantized anchor by ~0.25,
# while the actual news/console screen differs by ~17. No blind dismissal.
_MENU_STALL_MAX_CLEAN_DELTA = 0.9

# Independently pinned 16x9 grid from the live 2026-11-16 04:14 news
# overlay (menu-stall-300.png). Screenshots at 151–300 s varied by only
# ~0.1–0.5 mean absolute grid luma. Compare at every post-Grave stage:
# the news panel can arrive *after* the clean pre-Grave screenshot.
_MENU_STALL_NEWS_OVERLAY_CELLS_B64 = (
    "b2hznZaJZmR2lpWUmJKKfXRvY0xfXVJLV2hqdoaaf1xSS0VJWFVaUlRUVmBmcXhY"
    "ETJQXmVaXWZlYGhYTl9AMgUJJ0dgVWBna2JgRzpHLj0HAQsPNz8+PS4hKh0UBAIc"
    "AQAAAAADAwQEBQ0QBgECAwIAAAAAAAMEBAQIAwEAAQIEAgAAAAAAAgMEAwAAAAAA"
)
_MENU_STALL_NEWS_OVERLAY = {
    "grid_size": [16, 9],
    "grid": list(base64.b64decode(_MENU_STALL_NEWS_OVERLAY_CELLS_B64))}
_MENU_STALL_NEWS_MIN_CORR = 0.98
_MENU_STALL_NEWS_MAX_DELTA = 3.0


def menu_stall_news_overlay_proof(frame):
    """Tight match to the observed news/console overlay, not any overlay.

    An independently observed console-only frame must not be rejected just
    because it dims the menu background. Keep metrics on every sampled stage
    so a different layout is diagnosable and can fail through other guards.
    """
    proof = {"matched": False, "correlation": None, "grid_delta": None,
             "min_correlation": _MENU_STALL_NEWS_MIN_CORR,
             "max_grid_delta": _MENU_STALL_NEWS_MAX_DELTA,
             "source": "pinned_20261116_menu_news_300"}
    if not _save_check_world_frame(frame):
        return proof
    try:
        correlation = grid_shape_correlation(
            _MENU_STALL_NEWS_OVERLAY, frame["image"])
        delta = grid_luminance_difference(
            _MENU_STALL_NEWS_OVERLAY, frame["image"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return proof
    proof.update(correlation=correlation, grid_delta=delta,
                 matched=(correlation >= _MENU_STALL_NEWS_MIN_CORR and
                          delta <= _MENU_STALL_NEWS_MAX_DELTA))
    return proof


def menu_stall_visual_proof(frame):
    """Recognize this known main-menu BACKGROUND through news/console overlays.

    A positive menu match allows stage classification but never, by itself,
    authorizes keys. Rescue needs an independently clean, unobscured match.
    """
    result = {"state": "UNKNOWN", "correlation": None, "grid_delta": None,
              "unobscured": False, "overlay_blocking": False,
              "source": "pinned_20261116_menu_background"}
    if not _save_check_world_frame(frame):
        return result
    try:
        image = frame["image"]
        corr = grid_shape_correlation(_MENU_STALL_BG, image)
        delta = grid_luminance_difference(_MENU_STALL_BG, image)
    except (KeyError, TypeError, AttributeError, ValueError):
        return result
    result.update(correlation=corr, grid_delta=delta)
    if corr >= _MENU_STALL_MIN_SHAPE_CORR:
        clean = delta <= _MENU_STALL_MAX_CLEAN_DELTA
        result.update(state="MAIN_MENU", unobscured=clean,
                      overlay_blocking=not clean)
    return result


def classify_menu_stall(ctx, since, menu_papyrus, window, frame=None):
    """Use owned-window visual proof, NOT a CocOnLoad command as loading proof.

    The plugin can log execute[true] while Skyrim remains on the main menu.
    A strongly matching menu backdrop remains MAIN_MENU even with console or
    news overlays; it is never silently promoted to permission to resend.
    A genuinely different frame after a COC attempt stays LOADING_SCREEN,
    with no keyboard intervention. Missing images and unknown HWND fail closed.
    """
    if window.get("hung") is True:
        return "MENU_HUNG"
    if window.get("window_found") is not True or window.get("hung") is not False:
        return "UNKNOWN"
    visual = menu_stall_visual_proof(frame)
    if visual["state"] == "MAIN_MENU":
        return "MAIN_MENU"
    papyrus = _papyrus_marker(ctx, since)
    if (coc_command_rows(ctx, since) or
            (papyrus is not None and papyrus != menu_papyrus)):
        return "LOADING_SCREEN"
    return "UNKNOWN"


_COC_FAILURE = re.compile(r"QA_MENU_NOT_READY|QA_CONSOLE_NOT_READY|QA_PLUGIN_INIT_FAILED")


def coc_command_failure(ctx, since):
    """First named fail-closed ModOpsQACoc transition in this launch, if any."""
    for line in _coc_log_lines(ctx, since):
        if _COC_FAILURE.search(line):
            return line.strip()
    return None


# ---- screenshot of the Skyrim window only ---------------------------------------------------

def encode_png(width, height, rgb):
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))


def _skyrim_hwnd(pid):
    """One shared main-HWND selector for screenshots, IME, focus, and input."""
    return _stability()._skyrim_hwnd(pid)


def _foreground_hwnd():
    return _stability()._foreground_hwnd()


def owned_skyrim_window_hung(pid):
    """Read-only main-thread responsiveness of this PID's own HWND.

    IsHungAppWindow returns true for an unresponsive message pump (roughly 5s).
    An absent HWND, unsupported platform or Win32 failure is UNKNOWN, never
    proof of responsiveness.
    """
    result = {"source": "IsHungAppWindow", "window_found": False,
              "hung": None}
    if os.name != "nt":
        return dict(result, error="WINDOWS_ONLY")
    try:
        from ctypes import wintypes
        hwnd = _skyrim_hwnd(pid)
        if not hwnd:
            return dict(result, error="SKYRIM_HWND_NOT_FOUND")
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.IsHungAppWindow.argtypes = (wintypes.HWND,)
        user32.IsHungAppWindow.restype = wintypes.BOOL
        return {"source": "IsHungAppWindow", "window_found": True,
                "hung": bool(user32.IsHungAppWindow(hwnd))}
    except (AttributeError, OSError, ValueError, TypeError) as exc:
        return dict(result, error=type(exc).__name__)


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


def _decimate(width, height, rgb, max_width):
    """(width, height, rgb) integer-decimated so that the width is at most max_width (stdlib only)."""
    step = -(-width // max_width)  # ceil: keep every step-th column and row
    out_w, row_len = -(-width // step), width * 3
    out = bytearray()
    for y in range(0, height, step):
        row = rgb[y * row_len:(y + 1) * row_len]
        new = bytearray(out_w * 3)
        for c in range(3):
            new[c::3] = row[c::3][::step]
        out += new
    return out_w, -(-height // step), bytes(out)


def frame_metrics(width, height, rgb):
    """Deterministic 16x9 luminance grid from raw RGB before PNG encoding.

    Each cell samples a regular 4x4 sub-grid: 2,304 source pixels total,
    independent of resolution. The standard-library mean and spread are
    measurements of that sample, not an image recognition model.
    """
    if (type(width) is not int or type(height) is not int or
            width < 1 or height < 1 or len(rgb) != width * height * 3):
        raise ValueError("invalid RGB frame for calibration")
    cells, samples = [], []
    for gy in range(9):
        for gx in range(16):
            values = []
            for sy in range(4):
                y = min(height - 1, ((gy * 4 + sy) * 2 + 1) * height // 72)
                for sx in range(4):
                    x = min(width - 1, ((gx * 4 + sx) * 2 + 1) * width // 128)
                    pos = (y * width + x) * 3
                    lum = (77 * rgb[pos] + 150 * rgb[pos + 1] +
                           29 * rgb[pos + 2] + 128) // 256
                    values.append(lum)
            cells.append(round(sum(values) / 16, 2))
            samples.extend(values)
    return {"mean_luma": round(statistics.mean(samples), 2),
            "spread_luma": round(statistics.pstdev(samples), 2),
            "grid_size": [16, 9], "grid": cells,
            "sample_count": len(samples),
            "qa_menu_regions": qa_menu_regions(width, height, rgb)}


def qa_menu_regions(width, height, rgb):
    """Fixed UI regions, sampled from owned-window pixels, never OCR/model advice."""
    def patch(rect, cols, rows):
        x0, y0, x1, y1 = rect
        cells = []
        for y in range(rows):
            for x in range(cols):
                values = []
                for dy in (0.25, 0.75):
                    for dx in (0.25, 0.75):
                        px = min(width - 1, int((x0 + (x + dx) / cols * (x1 - x0)) * width))
                        py = min(height - 1, int((y0 + (y + dy) / rows * (y1 - y0)) * height))
                        p = (py * width + px) * 3
                        values.append((77 * rgb[p] + 150 * rgb[p + 1] + 29 * rgb[p + 2] + 128) // 256)
                cells.append(round(statistics.mean(values), 2))
        return cells
    modal = patch((0.345, 0.345, 0.655, 0.655), 24, 16)
    surround = patch((0.31, 0.30, 0.69, 0.34), 24, 2)
    return {"modal": modal, "notification": patch((0, 0.015, 0.22, 0.065), 40, 6),
            "modal_dark_fraction": sum(v <= 20 for v in modal) / len(modal),
            "modal_light_fraction": sum(v >= 50 for v in modal) / len(modal),
            "modal_contrast": statistics.mean(surround) - statistics.mean(modal)}


def _paired_grids(first, second):
    """Same-sized finite 16x9 luminance grids; never accept NaN/Inf."""
    a, b = first.get("grid"), second.get("grid")
    if (not isinstance(a, list) or not isinstance(b, list) or
            len(a) != 144 or len(b) != 144 or
            any(type(v) not in (int, float) or not math.isfinite(v)
                for v in a + b) or
            first.get("grid_size") != [16, 9] or
            second.get("grid_size") != [16, 9]):
        raise ValueError("missing or incompatible screenshot luminance grids")
    return a, b


def grid_luminance_difference(first, second):
    """Mean absolute change across corresponding 16x9 cell luminances."""
    a, b = _paired_grids(first, second)
    return round(sum(abs(x - y) for x, y in zip(a, b)) / 144, 3)


def grid_shape_correlation(first, second):
    """Pearson correlation of normalized 16x9 grid shapes (brightness invariant).

    A uniform grid has zero spread and cannot provide movement proof.
    """
    a, b = _paired_grids(first, second)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    ca, cb = [v - ma for v in a], [v - mb for v in b]
    va, vb = sum(x * x for x in ca), sum(y * y for y in cb)
    if va < 1e-8 or vb < 1e-8:
        raise ValueError("uniform grid cannot prove shape change")
    corr = sum(x * y for x, y in zip(ca, cb)) / math.sqrt(va * vb)
    return round(max(-1.0, min(1.0, corr)), 6)


# Controller calibration, service run-20261112-030944 (2026-11-12).
# Arrival: mean 35.88, spread 41.18; real walk grid delta 29.199,
# normalized shape correlation -0.21. No-input idle delta 24.497 and corr 0.92.
# A large raw delta alone is not evidence of physical movement.
WORLD_MIN_LUMA = 15.0               # COC arrival only
WORLD_MIN_SPREAD = 12.0             # COC arrival only
WORLD_BLACK_FLOOR_LUMA = 3.0        # after-walk and final
WORLD_BLACK_FLOOR_SPREAD = 3.0
CONSOLE_FALLBACK_MIN_LUMA = 8.0      # the panel-absent save-check fallback needs a clearly non-black frame
WORLD_MIN_GRID_CHANGE = 12.0
# Night Riverwood (2026-11-15): grid delta 11.748 / mean luma ~16.8 = ~0.70.
# The 0.40 fallback requires visible frames AND independent shape-change proof.
WORLD_MIN_RELATIVE_GRID_CHANGE = 0.40
WORLD_MAX_WALK_SHAPE_CORR = 0.6
WORLD_MIN_IDLE_FRAME_CHANGE = 0.0   # must be strictly greater than zero
WORLD_MIN_IDLE_CPU_PER_WALL = 0.5   # core seconds / wall second


def evaluate_world_calibration(world, *, archival_replay=False):
    """Fail-closed live Riverwood gate, independent of System One.

    Live callers require a measured IsHungAppWindow reading at idle_end.
    archival_replay is only for copied historical run-1 artifacts, which
    predate that measurement; the exception is explicit in checks and MUST
    NOT be used by the live probe. Live run-2 is the final runtime proof.
    """
    evidence = world.get("evidence") or {}
    timeline = evidence.get("timeline") or []
    activity = evidence.get("papyrus_activity") or {}
    coc = evidence.get("coc_on_load") or {}
    checks = {}

    def check(name, good, actual, required):
        checks[name] = {"passed": bool(good), "actual": actual,
                        "required": required}

    def num(value):
        return float(value) if type(value) in (int, float) and value == value else None

    def moment(name):
        entries = [num(e.get("t")) for e in timeline
                   if isinstance(e, dict) and e.get("event") == name]
        return entries[0] if len(entries) == 1 else None

    try:
        launched = dt.datetime.fromisoformat(evidence["launched_at"]).timestamp()
    except (KeyError, TypeError, ValueError, OverflowError):
        launched = None
    data_t = moment("data_loaded")
    signal_t = moment("world_signal")
    start_t = moment("walk_start")
    end_t = moment("walk_end")
    idle_start_t = moment("idle_start")
    if idle_start_t is None:
        idle_start_t = end_t  # archived pre-action evidence
    idle_t = moment("idle_end")
    command = num(coc.get("command_at"))
    if command is None:
        # Never infer a submitted command from an earlier log transition.
        for line in reversed(coc.get("log_tail") or []):
            if not (isinstance(line, str) and "event=COC_SUBMITTED" in line and
                    "command[coc riverwood]" in line.casefold()):
                continue
            match = _COC_STAMP.match(line)
            if match:
                try:
                    command = dt.datetime.strptime(
                        match.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
                except (ValueError, OverflowError):
                    pass
            break
    from_activity = num(activity.get("coc_at"))
    resend = evidence.get("coc_resend") or {}
    manual = resend.get("result") or {}
    manual_t = num(resend.get("t"))
    settled_t = moment("menu_settled")
    samples = evidence.get("menu_stall_samples") or []
    authenticated_resend = (
        manual.get("status") == "SENT" and manual.get("command") == "coc riverwood" and
        manual.get("keys") == len("coc riverwood") + 2 and
        resend.get("reason") == "STILL_AT_MENU after 120 s" and
        manual_t is not None and settled_t is not None and
        manual_t - settled_t >= MENU_COC_RESEND_AT - CHECK_EVERY and
        any(isinstance(row, dict) and row.get("screen_state") == "MAIN_MENU" and
            (row.get("window") or {}).get("window_found") is True and
            (row.get("window") or {}).get("hung") is False and
            num(row.get("t")) is not None and abs(num(row["t"]) - manual_t) <= 4
            for row in samples))
    manual_command = num(resend.get("command_at")) if authenticated_resend else None
    # A guarded console resend has an independently timestamped Enter press;
    # the original SKSE plugin log can remain silent. Preserve the same fresh
    # command, post-data, Papyrus, walk/idle, and no-crash gates on this path.
    source = COC_LOG
    if manual_command is not None:
        command, source = manual_command, "foreground_guarded_console"
    # On resend, Papyrus.coc_at was supplied from the Enter press. It is NOT
    # an independent timestamp agreement; the burst/follow-up below is proof.
    source_time_ok = (from_activity is not None and
                      (source == "foreground_guarded_console" or
                       (command is not None and abs(command - from_activity) <= 1.5)))
    fresh = (
        evidence.get("data_loaded") is True and coc.get("loaded") is True and
        launched is not None and command is not None and source_time_ok and
        launched <= command and
        signal_t is not None and 0 <= command - launched <= signal_t + 1.5
    )
    check("coc_current_launch", fresh,
          {"command_epoch": command, "activity_epoch": from_activity,
           "launch_epoch": launched, "command_source": source,
           "resend_authenticated": authenticated_resend},
          "fresh CocOnLoad.log command agrees with Papyrus coc_at; on guarded "
          "resend the timestamp is the Enter press, and a >=25-line Papyrus "
          "burst after the press with a >=20s follow-up is required below")
    # The QA plugin can issue its own delayed COC while the manually entered
    # world is already walking. Do not certify a walk spanning two loads.
    resend_sent = manual.get("status") == "SENT"
    idle_log = resend.get("coc_log_at_idle_end") or {}
    rows = idle_log.get("commands")
    idle_epoch = launched + idle_t if launched is not None and idle_t is not None else None
    late_line = None
    unparseable = None
    if isinstance(rows, list):
        for row in rows:
            at = num(row.get("at")) if isinstance(row, dict) else None
            line = row.get("line") if isinstance(row, dict) else None
            if at is None or not isinstance(line, str):
                unparseable = line if isinstance(line, str) else repr(row)
                break
            if (manual_command is not None and idle_epoch is not None and
                    manual_command + 1.5 < at <= idle_epoch):
                late_line = line
                break
    no_second = (not resend_sent or (
        idle_log.get("checked") is True and isinstance(rows, list) and
        manual_command is not None and idle_epoch is not None and
        late_line is None and unparseable is None))
    if resend_sent:
        check("no_second_coc", no_second,
              {"idle_log_checked": idle_log.get("checked") is True,
               "late_command_line": late_line, "unparseable_command_line": unparseable,
               "command_epoch": manual_command, "idle_epoch": idle_epoch},
              "after SENT resend, an idle_end CocOnLoad.log re-read must show no "
              "second coc riverwood command stamped > press+1.5s and <= idle_end")
    after_data = (fresh and data_t is not None and
                  command >= launched + data_t - 1.5)
    check("coc_after_data_loaded", after_data,
          {"command_t": None if launched is None or command is None else
           round(command - launched, 2), "data_loaded_t": data_t},
          "command at or after this launch's data_loaded (-1.5s timestamp precision)")
    chronology = (all(t is not None for t in
                      (data_t, signal_t, start_t, end_t, idle_t)) and
                  0 <= data_t < signal_t < start_t < end_t <= idle_start_t < idle_t)
    check("timeline_order", chronology,
          {"data_loaded": data_t, "world_signal": signal_t,
           "walk_start": start_t, "walk_end": end_t, "idle_end": idle_t},
          "data_loaded < signal < walk_start < walk_end < idle_end")
    burst_at = num(activity.get("burst_at"))
    followup = num(activity.get("followup_at"))
    lines = activity.get("burst_lines")
    startup = world.get("startup") or {}
    same_second_observed = (source == COC_LOG and burst_at == command
                            and qa_native_world_observed(activity.get("native_state"), startup.get("pid")))
    followup_source = activity.get("followup_source", "papyrus")
    native_started = num(activity.get("native_followup_started_at"))
    profile_size = evidence.get("profile_size")
    native_fields = {"native_followup_state", "native_followup_started_at", "native_coc_commands_at_idle"}
    smoke_native_ok = (
            followup_source == "native_state" and type(profile_size) is int and profile_size == SMOKE
            and source == COC_LOG and not resend_sent
            and burst_at is not None and command is not None and burst_at >= command
            and _single_executed_coc(activity.get("native_coc_commands_at_idle")) == command
            and followup is not None and native_started is not None and
            native_started - burst_at >= 20 and 0 <= followup - native_started <= 3 and
            qa_native_world_observed(activity.get("native_followup_state"), startup.get("pid"))
    )
    native_followup_ok = (
        (followup_source == "papyrus" and native_fields.isdisjoint(activity)) or smoke_native_ok
    )
    papyrus_ok = (
        activity.get("signal") == "papyrus_activity" and fresh and native_followup_ok and
        type(lines) is int and lines >= 25 and burst_at is not None and
        followup is not None and (burst_at > command or same_second_observed or smoke_native_ok) and
        followup - burst_at >= 20 and
        launched is not None and signal_t is not None and
        followup <= launched + signal_t + 1.5
    )
    check("papyrus_burst_followup", papyrus_ok,
          {"burst_lines": lines, "burst_at": burst_at,
           "followup_at": followup, "same_second_native_observation": same_second_observed,
           "followup_source": followup_source,
           "delay_s": None if burst_at is None or followup is None
           else round(followup - burst_at, 2)},
          ">=25 lines after COC, or within its second with native in-world proof; "
          "a script line or guarded smoke native-world observation >=20s later by world_signal")
    walk = world.get("walk") or {}
    walk_ok = (walk.get("status") == "DONE" and walk.get("refused") is False and
               type(walk.get("actions")) is int and walk["actions"] > 0 and
               start_t is not None and end_t is not None and end_t - start_t >= 5)
    check("walk_completed", walk_ok,
          {"status": walk.get("status"), "refused": walk.get("refused"),
           "actions": walk.get("actions")}, "DONE, refused=false, actions>0, duration>=5s")
    foreground = evidence.get("foreground") or []
    events = [(num(e.get("t")), e.get("skyrim")) for e in foreground
              if isinstance(e, dict) and type(e.get("skyrim")) is bool]
    events = sorted((t, value) for t, value in events if t is not None)
    before = [value for t, value in events if start_t is not None and t <= start_t]
    lost = [t for t, value in events if start_t is not None and end_t is not None
            and start_t <= t <= end_t and value is False]
    # A loss is excused only inside a pause the walker recorded: nothing was sent, Skyrim came
    # back by itself within WALK_FOREGROUND_RETURN_S, and the tracker saw it back before walk_end.
    pauses = []
    raw_pauses = walk.get("interruptions")
    pauses_ok = raw_pauses is None or (isinstance(raw_pauses, list) and
                                       len(raw_pauses) <= WALK_MAX_INTERRUPTIONS)
    for row in raw_pauses if isinstance(raw_pauses, list) else []:
        lost_at = num(row.get("lost_t")) if isinstance(row, dict) else None
        back_at = num(row.get("back_t")) if isinstance(row, dict) else None
        if (lost_at is None or back_at is None or back_at < lost_at or
                back_at - lost_at > WALK_FOREGROUND_RETURN_S + 2.0 or
                row.get("action") not in ("recaptured", "natural")):
            pauses_ok = False
            continue
        pauses.append((lost_at, back_at))
    def excused(t):
        return any(a - 1.5 <= t <= b + 1.5 for a, b in pauses)
    unexcused = [t for t in lost if not excused(t)]
    final_on = [value for t, value in events if end_t is not None and t <= end_t]
    fg_ok = (bool(before) and before[-1] is True and not unexcused and pauses_ok and
             (not lost or (final_on and final_on[-1] is True)) and chronology)
    check("foreground_entire_walk", fg_ok,
          {"at_start": before[-1] if before else None, "lost_t": lost,
           "excused_pauses": [[a, b] for a, b in pauses], "unexcused_lost_t": unexcused,
           "pauses_valid": pauses_ok},
          "Skyrim foreground at walk_start; every false transition through walk_end lies in a "
          f"recorded pause of <= {WALK_FOREGROUND_RETURN_S:g}s that ended with Skyrim in front "
          f"(at most {WALK_MAX_INTERRUPTIONS})")

    images = {row.get("label"): row.get("image") for row in
              (world.get("screenshots") or []) if isinstance(row, dict) and
              "path" in row and isinstance(row.get("image"), dict)}
    def visible(label):
        frame = images.get(label) or {}
        mean, spread = num(frame.get("mean_luma")), num(frame.get("spread_luma"))
        min_mean = WORLD_MIN_LUMA if label == "arrival" else WORLD_BLACK_FLOOR_LUMA
        min_spread = WORLD_MIN_SPREAD if label == "arrival" else WORLD_BLACK_FLOOR_SPREAD
        try:
            _paired_grids(frame, frame)
            grid_valid = True
        except (ValueError, TypeError, AttributeError):
            grid_valid = False
        ok = (mean is not None and spread is not None and
              min_mean <= mean <= 255 and min_spread <= spread <= 128 and
              grid_valid)
        check(label.replace("-", "_") + "_visible", ok,
              {"mean_luma": mean, "spread_luma": spread,
               "grid_valid": grid_valid},
              f"mean>={min_mean} and spread>={min_spread} (0-255)")
        return ok
    arrival_ok = visible("arrival")
    after_ok = visible("after-walk")
    final_ok = visible("final")
    change = corr = None
    if arrival_ok and after_ok:
        try:
            change = grid_luminance_difference(images["arrival"], images["after-walk"])
            corr = grid_shape_correlation(images["arrival"], images["after-walk"])
        except (TypeError, ValueError):
            pass
    shape_ok = corr is not None and corr <= WORLD_MAX_WALK_SHAPE_CORR
    absolute_ok = change is not None and change >= WORLD_MIN_GRID_CHANGE
    mean_luma = relative_delta = None
    if change is not None and arrival_ok and after_ok:
        mean_luma = (num(images["arrival"]["mean_luma"]) +
                     num(images["after-walk"]["mean_luma"])) / 2
        relative_delta = change / max(mean_luma, 1.0)
    relative_ok = (relative_delta is not None and
                   relative_delta >= WORLD_MIN_RELATIVE_GRID_CHANGE and
                   arrival_ok and after_ok and shape_ok)
    grid_rule = "absolute" if absolute_ok else "relative" if relative_ok else None
    check("walk_grid_changed", absolute_ok or relative_ok,
          {"mean_absolute_grid_delta": change,
           "relative_delta": None if relative_delta is None else round(relative_delta, 4),
           "mean_luma": None if mean_luma is None else round(mean_luma, 3),
           "rule": grid_rule},
          f"absolute 16x9 grid delta>={WORLD_MIN_GRID_CHANGE}, or visible arrival "
          f"and after-walk with relative delta>={WORLD_MIN_RELATIVE_GRID_CHANGE} "
          f"and shape correlation<={WORLD_MAX_WALK_SHAPE_CORR}")
    check("walk_shape_changed", shape_ok,
          {"normalized_grid_correlation": corr},
          f"normalized 16x9 grid correlation<={WORLD_MAX_WALK_SHAPE_CORR}")
    idle_change = None
    if after_ok and final_ok:
        try:
            idle_change = grid_luminance_difference(images["after-walk"], images["final"])
        except (TypeError, ValueError):
            pass
    check("idle_frame_changed", idle_change is not None and
          idle_change > WORLD_MIN_IDLE_FRAME_CHANGE,
          {"mean_absolute_grid_delta": idle_change,
           "after_walk": {k: images["after-walk"].get(k) for k in
                          ("mean_luma", "spread_luma")} if after_ok else None,
           "final": {k: images["final"].get(k) for k in
                     ("mean_luma", "spread_luma")} if final_ok else None},
          "final frame grid must differ from after-walk (>0 raw delta)")

    samples = (evidence.get("calibration") or {}).get("samples") or []
    idle_samples = sorted(
        (num(s.get("t")), num(s.get("cpu_s")))
        for s in samples if isinstance(s, dict) and
        num(s.get("t")) is not None and num(s.get("cpu_s")) is not None and
        idle_start_t is not None and idle_t is not None and
        idle_start_t <= num(s["t"]) <= idle_t + 1.5)
    idle_wall = (round(idle_t - idle_start_t, 3)
                 if idle_t is not None and idle_start_t is not None and idle_t > idle_start_t else None)
    cpu_delta = (round(idle_samples[-1][1] - idle_samples[0][1], 3)
                 if len(idle_samples) >= 2 else None)
    cpu_rate = (round(cpu_delta / idle_wall, 4) if cpu_delta is not None
                and idle_wall is not None and idle_wall > 0 else None)
    sample_bounded = (len(idle_samples) >= 2 and idle_wall is not None and
                      idle_samples[0][0] - idle_start_t <= min(20, idle_wall) and
                      abs(idle_samples[-1][0] - idle_t) <= 3 and
                      all(b[0] > a[0] and b[1] >= a[1]
                          for a, b in zip(idle_samples, idle_samples[1:])))
    cpu_ok = (sample_bounded and cpu_rate is not None and
              cpu_rate >= WORLD_MIN_IDLE_CPU_PER_WALL)
    check("idle_cpu_advanced", cpu_ok,
          {"cpu_delta_s": cpu_delta, "wall_s": idle_wall,
           "cpu_per_wall_s": cpu_rate,
           "first_sample_t": idle_samples[0][0] if idle_samples else None,
           "last_sample_t": idle_samples[-1][0] if idle_samples else None,
           "samples": len(idle_samples)},
          f">={WORLD_MIN_IDLE_CPU_PER_WALL} core seconds per wall second "
          "across idle, first sample <=20s after idle_start (legacy walk_end), last <=3s from idle_end")

    window = (evidence.get("calibration") or {}).get("window") or {}
    measured = (window.get("source") == "IsHungAppWindow" and
                window.get("window_found") is True and
                window.get("hung") is False)
    historical_missing = archival_replay and not window
    check("idle_window_responsive", measured or historical_missing,
          {"hung": window.get("hung"), "window_found": window.get("window_found"),
           "source": window.get("source"),
           "historical_replay_exception": historical_missing},
          "owned Skyrim window IsHungAppWindow=false at idle_end; "
          "explicit archived-run replay exception only")
    check("process_alive_at_idle_end",
          world.get("process_alive") is True and idle_t is not None,
          {"process_alive": world.get("process_alive"), "idle_end": idle_t},
          "same launched process alive at idle_end")
    no_crash = (world.get("crashed") is False and not world.get("crash") and
                not world.get("dialog") and not world.get("dlls"))
    check("no_new_crash_or_dialog", no_crash,
          {"crashed": world.get("crashed"), "crash": bool(world.get("crash")),
           "dialog": bool(world.get("dialog")), "dlls": bool(world.get("dlls"))},
          "no new crash log and no DLL dialog")

    failed = [name for name, item in checks.items() if not item["passed"]]
    if not failed:
        return {"status": "PASS", "reason": "WORLD_PASS", "checks": checks}
    alone_unattended = all(name in ("walk_completed", "foreground_entire_walk")
                           for name in failed)
    return {"status": "PASS_UNATTENDED" if alone_unattended else "UNVERIFIED",
            "reason": "WORLD_CHECK_" + failed[0].upper(),
            "checks": checks}


def capture_window(pid, path, *, timeout=10, max_width=None, max_bytes=None):
    """PNG of the window of exactly `pid` (never the desktop or another window). A blank
    (single-colour) frame is reported, not published. Runs in a thread so a blocked GDI call
    cannot hang the QA run; a capture that outlives `timeout` is abandoned and never writes.
    max_width decimates a wider frame; a PNG over max_bytes is not written. Each failure keeps its own
    reason: no window, SCREENSHOT_BLANK, SCREENSHOT_PREPARE_FAILED, SCREENSHOT_TOO_LARGE."""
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
                    try:
                        if max_width and width > max_width:
                            width, height, rgb = _decimate(width, height, rgb, max_width)
                        image = frame_metrics(width, height, rgb)
                        png = encode_png(width, height, rgb)
                    except Exception as exc:
                        outcome = {"error": f"SCREENSHOT_PREPARE_FAILED: {type(exc).__name__}: {exc}"}
                    else:
                        if max_bytes and len(png) > max_bytes:
                            outcome = {"error": "SCREENSHOT_TOO_LARGE", "bytes": len(png)}
                        else:
                            outcome = {"path": str(path), "size": [width, height],
                                       "image": image}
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


def menu_stall_sample(ctx, st, pid, since, menu_papyrus, run_dir, elapsed,
                      previous_cpu=None):
    """One 30-second bounded diagnostic, persisted by the caller in modops-world.json.

    Capture uses the owned Skyrim HWND, never a desktop screenshot. A capture
    failure is retained as evidence rather than changing the stage decision.
    """
    window = owned_skyrim_window_hung(pid)
    cpu = st._process_cpu_seconds(pid)
    delta = (round(cpu - previous_cpu, 3) if cpu is not None and
             previous_cpu is not None else None)
    tail = coc_log_tail(ctx, since, lines=1)
    picture = capture_window(pid, run_dir / f"menu-stall-{int(elapsed):03d}.png",
                             timeout=3, max_width=640, max_bytes=1_000_000)
    visual = menu_stall_visual_proof(picture)
    return {"since_menu_s": round(elapsed, 1), "window": window,
            "cpu_s": cpu, "cpu_delta_s": delta,
            "coc_last_line": tail[-1] if tail else None,
            "papyrus_changed": (_papyrus_marker(ctx, since) not in (None, menu_papyrus)),
            "screen_state": classify_menu_stall(ctx, since, menu_papyrus, window,
                                                 frame=picture),
            "menu_visual": visual, "screenshot": picture}


# ---- System One live advisor ----------------------------------------------------------------
# Reference only (owner 2026-11-09): System One (LemonDecider-v3, CPU, localhost) judges the Skyrim window
# while the QA runs so the controller can measure how fast and how well it judges and operates. It never
# decides: it cannot set a status or a reason, and the one input it may ask for is an Enter tap on a
# message box, sent by the QA thread through the foreground-guarded sender. This module never starts the
# service.

ADVISOR_MAX_CALLS = 40          # evaluate() calls per run
ADVISOR_EVERY = 15              # seconds between the extra screenshots
ADVISOR_JOIN = 30               # seconds the worker may take to finish after the stage ended
ADVISOR_ACT_P = 0.80            # both screen=message_box and the action must reach this probability
ADVISOR_MAX_ACTIONS = 3         # Enter taps per run
ADVISOR_ACT_MAX_AGE = 10        # seconds after a frame was submitted, past which its Enter is not sent
ADVISOR_ENTER_STAGES = ("world_settle", "walk", "idle")  # the only stages whose judged frames may ask for Enter
ADVISOR_MAX_WIDTH = 1280        # advisor frames are decimated to at most this width before they are sent
ADVISOR_MAX_BYTES = 16 * 1024 * 1024  # a PNG over this is not sent (the client's request limit)
ADVISOR_FLAG_P = 0.6            # render_defect / error_text value that flags a call
ADVISOR_FLAG_SCREENS = ("message_box", "black_or_frozen", "other_window")
ADVISOR_IN_WORLD = ("world_signal", "walk_start", "walk_end", "idle_end")  # controller-side in-world signals
ENTER_ACTION = "press_enter_to_dismiss_message"
ADVISOR_QUESTIONS = {
    "screen": {"type": "choice", "instructions": "Which screen does this screenshot of the Skyrim window show?",
               "criteria": {
                   "main_menu": "The Skyrim main menu.",
                   "loading_screen": "A loading screen (artwork or a model with tips or a progress bar).",
                   "in_world": "The 3D game world seen from the player's view.",
                   "message_box": "A message box or dialog with a message and a button such as OK.",
                   "console_open": "The in-game console is open.",
                   "black_or_frozen": "An all-black or frozen blank frame.",
                   "other_window": "A window that is not the Skyrim game screen."}},
    "render_defect": {"type": "noul", "instructions": (
        "Are visible rendering defects shown, such as purple or missing textures, stretched or exploded "
        "meshes, or T-posed or floating actors?")},
    "error_text": {"type": "noul", "instructions": (
        "Is an error, warning or missing-requirement message visible on the screen?")},
    "action": {"type": "choice", "instructions": "What should an operator do next with this screen?",
               "criteria": {
                   "none": "Nothing: no input is needed.",
                   "wait": "Wait: a load or transition is in progress.",
                   ENTER_ACTION: "A message box is visible and pressing Enter dismisses it."}},
}


def advisor_default(ctx):
    """The catalogue's world_qa.advisor switch (False when the block is absent)."""
    import modops
    block = modops.load_json(ctx.catalogue).get("world_qa")
    if block is None:
        return False
    if not isinstance(block, dict) or not isinstance(block.get("advisor", False), bool):
        raise modops.ModopsError("catalogue world_qa must be an object with a boolean advisor")
    return block.get("advisor", False)


def advisor_wanted(ctx, args):
    """Whether go runs the live advisor: --no-world-review always wins, else --world-review or the
    catalogue's world_qa.advisor."""
    if getattr(args, "no_world_review", False):
        return False
    return bool(getattr(args, "world_review", False)) or advisor_default(ctx)


def studio_root():
    """Folder that holds the `studio` package of the System One client: MODOPS_STUDIO_ROOT, else
    local-settings studio_root; None when neither is set (the package must then be importable)."""
    import modops
    configured = os.environ.get("MODOPS_STUDIO_ROOT") or modops.read_local_settings().get("studio_root")
    return Path(configured) if isinstance(configured, str) and configured.strip() else None


def _studio_client():
    root = studio_root()
    if root is not None and str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from studio.systemone import SystemOneClient
    return SystemOneClient()  # auto_start is off: it never starts the service


def _parse_answers(answers):
    """(recorded answers, wants_enter) from one evaluate() result. wants_enter is True only when the
    action is ENTER_ACTION and the screen is message_box, both at ADVISOR_ACT_P or more."""
    summary = {}
    for key in ("screen", "action"):
        choice, probs = answers[key]["choice"], answers[key]["probabilities"]
        if choice not in probs:
            raise ValueError(f"{key}: chosen key absent")
        summary[key] = {"choice": choice, "probabilities": {k: round(float(v), 4) for k, v in probs.items()}}
    for key in ("render_defect", "error_text"):
        summary[key] = round(float(answers[key]["noul"]), 4)
    screen, action = answers["screen"], answers["action"]
    wants = (action["choice"] == ENTER_ACTION and action["probabilities"][ENTER_ACTION] >= ADVISOR_ACT_P
             and screen["choice"] == "message_box" and screen["probabilities"]["message_box"] >= ADVISOR_ACT_P)
    return summary, wants


class LiveAdvisor:
    """One background worker that asks System One about the newest Skyrim-window screenshot.

    wants_frame() is true only while no frame waits, so the QA thread holds at most one frame ahead.
    submit() keeps only the newest waiting frame: an older one is dropped and counted, and a scratch
    frame (one only the advisor uses) has its file deleted with it; a report screenshot's file stays.
    The worker makes at most ADVISOR_MAX_CALLS evaluate() calls with the ADVISOR_QUESTIONS. A service that
    is not ready at start ends the advisor with one SYSTEMONE_UNVERIFIED record and no further frames, so
    the run goes exactly as without it. The worker only proposes the whitelisted Enter, and only for a
    judged frame from an ADVISOR_ENTER_STAGES stage: claim_enter() hands it to the QA thread, which sends
    it through the guarded sender and reports back with confirm_action(). stop() ends frames and input at
    once; evidence() seals the record after join(), and a call still running then is recorded unverified."""

    def __init__(self, client=None, *, clock=time.perf_counter):
        self._client = client
        self._clock = clock
        self._cv = threading.Condition()
        self._thread = None
        self._slot = None  # (path, state, monotonic submit time, scratch) of the one waiting frame
        self._stop = self._down = self._sealed = False
        self._issued = self._dropped = self._actions = 0
        self._records = []
        self._down_record = None
        self._pending = None  # (record, monotonic submit time) of a judged frame that asks for Enter
        self._inflight = None  # what evaluate() works on now: the record fields and the start time
        self._frame_failures = {}

    def start(self):
        self._thread = threading.Thread(target=self._work, name="LiveAdvisor", daemon=True)
        self._thread.start()

    @property
    def running(self):
        with self._cv:
            return self._thread is not None and not (self._stop or self._down or self._sealed)

    def accepting(self):
        with self._cv:
            return not (self._stop or self._down or self._sealed) and self._issued < ADVISOR_MAX_CALLS

    def wants_frame(self):
        """True when the QA thread may capture a frame now: the advisor takes frames and none waits."""
        with self._cv:
            return (self._slot is None and not (self._stop or self._down or self._sealed)
                    and self._issued < ADVISOR_MAX_CALLS)

    @property
    def completed(self):
        """Number of finished evaluate() calls."""
        with self._cv:
            return len(self._records)

    @property
    def in_flight(self):
        """True while evaluate() works on a frame."""
        with self._cv:
            return self._inflight is not None

    def frame_failed(self, reason):
        """Count one frame that could not be captured or prepared, by its reason."""
        with self._cv:
            self._frame_failures[reason] = self._frame_failures.get(reason, 0) + 1

    def submit(self, path, state, *, scratch=False):
        """Offer a frame; False when the advisor takes no more frames. A waiting frame it replaces is
        dropped and counted."""
        with self._cv:
            if self._stop or self._down or self._sealed or self._issued >= ADVISOR_MAX_CALLS:
                if scratch:
                    try:
                        Path(path).unlink()
                    except OSError:
                        pass  # a leftover scratch file is harmless; the report never lists it
                return False
            if self._slot is not None:
                self._dropped += 1
                self._discard_slot()
            self._slot = (str(path), dict(state), time.monotonic(), scratch)
            self._cv.notify_all()
            return True

    def _discard_slot(self):
        """Drop the waiting frame; the advisor's own scratch file goes with it."""
        if self._slot is not None and self._slot[3]:
            try:
                Path(self._slot[0]).unlink()
            except OSError:
                pass  # a leftover scratch file is harmless; the report never lists it
        self._slot = None

    def stop(self):
        with self._cv:
            self._stop = True
            self._discard_slot()
            self._pending = None
            self._cv.notify_all()

    def join(self, timeout):
        if self._thread is not None:
            self._thread.join(timeout)

    def claim_enter(self):
        """The record of a judged frame that asks for one Enter tap, or None. Hands it out once, only
        while running, under the action cap and while the frame is younger than ADVISOR_ACT_MAX_AGE,
        counted from its submission."""
        with self._cv:
            pending, self._pending = self._pending, None
            if pending is None or self._stop or self._sealed or self._actions >= ADVISOR_MAX_ACTIONS:
                return None
            record, submitted_at = pending
            if time.monotonic() - submitted_at > ADVISOR_ACT_MAX_AGE:
                record["action_taken"] = "STALE_NOT_SENT"
                return None
            return record

    def confirm_action(self, record, outcome):
        """What the QA thread did with a claimed Enter. A tap whose key-down went out counts toward
        ADVISOR_MAX_ACTIONS even when the foreground was lost during its hold."""
        with self._cv:
            record["action_taken"] = outcome
            if outcome in ("ENTER_SENT", "ENTER_INTERRUPTED"):
                self._actions += 1

    def _go_down(self, reason):
        with self._cv:
            self._down = True
            self._discard_slot()
            self._pending = None
            self._down_record = {"label": "SYSTEMONE_UNVERIFIED", "reason": reason}

    def _work(self):
        try:
            client = self._client or _studio_client()
            status = client.state()
        except Exception as exc:  # import or health failure: the advisor is simply unavailable
            self._go_down(f"{type(exc).__name__}: {exc}")
            return
        if status != "ready":
            self._go_down(f"System One is {status}")
            return
        while True:
            with self._cv:
                while self._slot is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                path, state, submitted_at, _ = self._slot
                self._slot = None
                self._issued += 1
                self._inflight = {"t": state.get("seconds_since_launch"), "stage": state.get("stage"),
                                  "controller_signal": state.get("controller_signal"), "screenshot": path,
                                  "started": time.monotonic()}
            record, wants_enter = self._judge(client, path, state)
            with self._cv:
                self._inflight = None
                if self._sealed:
                    return  # evidence() already recorded this call as unverified
                self._records.append(record)
                offer = wants_enter and state.get("stage") in ADVISOR_ENTER_STAGES
                self._pending = (record, submitted_at) if offer and not self._stop else None

    def _judge(self, client, path, state):
        record = {"t": state.get("seconds_since_launch"), "stage": state.get("stage"),
                  "controller_signal": state.get("controller_signal"), "screenshot": path,
                  "latency_s": None, "answers": None, "action_taken": None}
        started = self._clock()
        error, answers = None, None
        try:
            answers = client.evaluate(state, ADVISOR_QUESTIONS, [path])
            if not answers:
                error = "no verified answer"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        record["latency_s"] = round(self._clock() - started, 2)
        if answers:
            try:
                record["answers"], wants = _parse_answers(answers)
                return record, wants
            except (KeyError, TypeError, ValueError) as exc:
                error = f"unusable answers: {type(exc).__name__}: {exc}"
        record.update(label="SYSTEMONE_UNVERIFIED", reason=error)
        return record, False

    def evidence(self):
        """{"calls": [...], "summary": {...}} for modops-world.json; seals the advisor. A call still
        running at the join timeout is recorded unverified, with the time it had run."""
        if self._thread is None:
            self._go_down("never started: the run ended before the menu settled")
        with self._cv:
            self._sealed = True
            if self._inflight is not None:
                started = self._inflight.pop("started")
                self._records.append(dict(self._inflight, label="SYSTEMONE_UNVERIFIED",
                                          reason="no answer before the join timeout", answers=None,
                                          action_taken=None, latency_s=round(time.monotonic() - started, 2)))
                self._inflight = None
            if self._down:
                calls = [dict(self._down_record)]
            else:
                calls = copy.deepcopy(self._records)
            latencies = [c["latency_s"] for c in calls if c.get("latency_s") is not None]
            flagged = []
            for index, call in enumerate(calls):
                answers = call.get("answers")
                if not answers:
                    continue
                reasons = [k for k in ("render_defect", "error_text") if answers[k] >= ADVISOR_FLAG_P]
                if (answers["screen"]["choice"] in ADVISOR_FLAG_SCREENS
                        and call["controller_signal"] in ADVISOR_IN_WORLD):
                    reasons.append("screen:" + answers["screen"]["choice"])
                if reasons:
                    flagged.append({"index": index, "t": call["t"], "stage": call["stage"],
                                    "screenshot": call["screenshot"], "reasons": reasons})
            summary = {
                "available": not self._down,
                "calls": 0 if self._down else len(calls),
                "unverified": 0 if self._down else sum(1 for c in calls if c.get("label")),
                "median_latency_s": round(statistics.median(latencies), 2) if latencies else None,
                "max_latency_s": max(latencies) if latencies else None,
                "actions_taken": self._actions,
                "frames_dropped": self._dropped,
                "frame_failures": dict(self._frame_failures),
                "flagged": flagged,
                "worker_still_running": self._thread is not None and self._thread.is_alive(),
            }
            return {"calls": calls, "summary": summary}


def advisor_line(world):
    """One go line for the live advisor evidence of `world`, or None when the advisor did not run."""
    advisor = world.get("advisor")
    if not advisor:
        return None
    s = advisor["summary"]
    if not s["available"]:
        return "[world] System One advisor unavailable (SYSTEMONE_UNVERIFIED): the stage ran without it"
    return (f"[world] System One advisor: {s['calls']} calls ({s['unverified']} unverified), median "
            f"{s['median_latency_s']} s, max {s['max_latency_s']} s, {len(s['flagged'])} flagged, "
            f"{s['actions_taken']} Enter taps; advisory only, the controller decides")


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
# Another program may pop a window over Skyrim for a moment (the owner's own scheduled tasks
# open a console every 5 minutes). The walk pauses, sends nothing, and goes on only when Skyrim
# comes back to the foreground by itself; focus is never taken back.
WALK_FOREGROUND_RETURN_S = 10.0
WALK_MAX_INTERRUPTIONS = 3


def _await_foreground(sender, check, limit_s, poll_s=0.25, *,
                      recovery=None, stamp=None, owner_input_at_loss=False):
    """Health-checked pause; policy-gated recovery if a controller is provided.

    The legacy no-controller branch remains for standalone offline probes.
    Emergency key-ups have already been emitted by InputSender before this call.
    """
    if recovery is not None:
        out = recovery.wait(check=check, limit_s=limit_s, stamp=stamp,
                            phase="walk", owner_input_at_loss=owner_input_at_loss,
                            injected_tick=sender._last_injected_tick)
        return out["back"], out["failure"], out["event"]
    thief = sender._foreground_pid()
    waited = 0.0
    while waited < limit_s:
        failure = check()
        if failure:
            return False, failure, thief
        if sender._foreground_pid() == sender.pid:
            return True, None, thief
        sender._sleep(poll_s)
        waited += poll_s
    return sender._foreground_pid() == sender.pid, None, thief


def walk_phase(sender, seconds, check, *, stamp=None, on_action=None, recovery=None):
    """Walk and turn for `seconds` (nominal), calling `check` after every action. Only W is held:
    no modifier key, so the owner's physical keys cannot combine with an injected one.

    Returns {"seconds", "actions", "refused", "failure", "status", "log", "interruptions"};
    refused=True means the foreground guard stopped input (nothing was sent for the refused
    action) and Skyrim did not return to the foreground within WALK_FOREGROUND_RETURN_S, or
    more than WALK_MAX_INTERRUPTIONS pauses happened; status is then NOT_FOREGROUND. A pause
    that ends with Skyrim back in front is recorded in `interruptions` ({"lost_t", "back_t",
    "action", "thief_pid"}) and the walk goes on; the interrupted action is not counted. `log`
    has one {"t", "action"} per action (t from `stamp()`, when given); `on_action(name)` is
    called before each action."""
    result = {"seconds": 0.0, "actions": 0, "refused": False, "failure": None, "status": "DONE",
              "log": [], "interruptions": []}
    elapsed = 0.0
    while elapsed < seconds and not (result["refused"] or result["failure"]):
        for name, act, cost in WALK_PLAN:
            if elapsed >= seconds:
                break
            entry = {"t": stamp() if stamp else None, "action": name}
            if on_action:
                on_action(name)
            try:
                act(sender)
            except ForegroundLost as loss:
                lost_t = stamp() if stamp else None
                if len(result["interruptions"]) < WALK_MAX_INTERRUPTIONS:
                    back, failure, detail = _await_foreground(
                        sender, check, WALK_FOREGROUND_RETURN_S,
                        recovery=recovery, stamp=stamp,
                        owner_input_at_loss=loss.owner_input_at_loss)
                    if failure:
                        result["failure"] = failure
                        break
                    if back:
                        if isinstance(detail, dict):
                            pause = dict(detail, lost_t=lost_t, walk_action=name)
                        else:
                            pause = {"lost_t": lost_t, "back_t": stamp() if stamp else None,
                                     "action": "natural", "walk_action": name, "thief_pid": detail}
                        result["interruptions"].append(pause)
                        result["log"].append(dict(entry, interrupted=True))
                        continue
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


def after_walk_occluded(capture):
    """Only a recovery trigger; calibration acceptance thresholds are unchanged."""
    if not isinstance(capture, dict) or "path" not in capture:
        return True
    frame = capture.get("image")
    if not isinstance(frame, dict):
        return True
    mean, spread = frame.get("mean_luma"), frame.get("spread_luma")
    if (type(mean) not in (int, float) or type(spread) not in (int, float)
            or not math.isfinite(mean) or not math.isfinite(spread)):
        return True
    try:
        _paired_grids(frame, frame)
    except (ValueError, TypeError, AttributeError):
        return True
    return (mean < 2 * WORLD_BLACK_FLOOR_LUMA or
            spread < 2 * WORLD_BLACK_FLOOR_SPREAD)


def recover_after_walk_occlusion(sender, first, capture, health_check, settle):
    """Up to four guarded backoffs and turns. Never steal foreground or relax a gate.

    All captures remain in screenshots and on disk. Only the last captured
    frame receives the after-walk label evaluated by world calibration.
    """
    result = {"triggered": False, "attempts": 0, "frames": [], "recovered": False}
    if first is None:
        return result, False
    captured = [first]
    failed = False
    result["triggered"] = after_walk_occluded(first)
    if result["triggered"]:
        first["label"] = "after-walk-occluded-1"
        for attempt in range(1, 5):
            if health_check():
                failed = True
                break
            try:
                sender.key("S", 800)
                if health_check():
                    failed = True
                    break
                sender.mouse(600, 0)
            except ForegroundLost:
                result["foreground_lost"] = True
                break  # no foreground activation and no further game input
            if health_check() or settle(0.5):
                failed = True
                break
            result["attempts"] = attempt
            frame = capture(f"after-walk-recovery-{attempt}")
            if frame is None:
                break
            frame["label"] = f"after-walk-occluded-{attempt + 1}"
            captured.append(frame)
            if not after_walk_occluded(frame):
                result["recovered"] = True
                break
        captured[-1]["label"] = "after-walk"
    result["frames"] = [
        {"label": row.get("label"),
         "mean_luma": (row.get("image") or {}).get("mean_luma"),
         "spread_luma": (row.get("image") or {}).get("spread_luma")}
        for row in captured]
    return result, failed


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


def _base_result():
    return {"schema": "modops.worldqa.v5", "status": "UNVERIFIED", "crashed": False, "verified": False,
            "process_alive": False, "reason": None, "stage": "loading", "cell": SCENARIO_CELL,
            "mode": COC_TOOL, "evidence": {}, "screenshots": [], "crash": None,
            "startup": {"status": "STARTUP_UNVERIFIED", "reason": "NOT_REACHED"},
            "profile_restored": False, "game_closed": False,
            "ime": {"hwnd": None, "pid": None, "before": None, "after": None,
                    "method": None, "status": "IME_UNVERIFIED", "error": "NOT_LAUNCHED"}}


def await_go_skyrim_close(ctx, st, original_pids, launched_pid=None, *,
                          clock=None, sleep=None, timeout_s=30.0, poll_s=0.5, managed=False):
    """After MO2 exits, await taskkill's asynchronous process-list removal.

    The owned launch PID is never a 'late' game. A genuinely new PID is
    recorded and stopped once; all polling is bounded, with no new launch.
    """
    import modops
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    original = set(original_pids)
    # Only the actual launched PID is exempt; do not launder a second PID
    # that the budget happened to observe earlier into a "known" launch.
    known = {launched_pid} if launched_pid is not None else set()
    started = clock()
    deadline = started + max(0.0, timeout_s)
    late_seen = set()
    errors = []
    polls = 0
    while True:
        remaining = set(st.skyrim_pids()) - original
        polls += 1
        new_late = remaining - known - late_seen
        if new_late:
            late_seen.update(new_late)
            try:
                modops.game_pid_observed(ctx, new_late)
            except modops.ModopsError as exc:
                errors.append(f"late PID budget violation: {exc}")
            if managed:
                errors.append(f"Unattributed Skyrim PID(s) left running: {sorted(new_late)}")
            else:
                try:
                    st.stop_owned_skyrim(original)
                except DRIVER_ERRORS as exc:
                    errors.append(f"late Skyrim cleanup: {type(exc).__name__}: {exc}")
            # The second stop may complete immediately; observe its effect
            # before testing the shared deadline or assigning game_closed.
            remaining = set(st.skyrim_pids()) - original
            polls += 1
        if not remaining:
            break
        now = clock()
        if now >= deadline:
            break
        sleep(min(poll_s, max(0.0, deadline - now)))
    return {"game_closed": not remaining, "remaining_pids": sorted(remaining),
            "late_game_pids": sorted(late_seen), "polls": polls,
            "wait_seconds": round(max(0.0, clock() - started), 2),
            "errors": errors}


def mo2_running():
    """True when any ModOrganizer.exe process exists (tasklist, no console window)."""
    if os.name != "nt":
        return False
    result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ModOrganizer.exe", "/NH"],
                            capture_output=True, text=True, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return "modorganizer.exe" in result.stdout.lower()


def _run(ctx, st, res, *, walk_seconds, idle_seconds, screenshots, run_dir,
         advisor=None, save_check=False, history_checkpoint=None,
         visual_checks=False, save_check_cycles=1, skip_ui_menus=False, l3=False, c1=False):
    """The launch and the phases. Fills `res`; returns when done or on the first failure.

    res["evidence"] is the calibration record: launch time, a timeline (seconds since launch) of every
    phase, kDataLoaded, the CocOnLoad.dll load line, the Papyrus freezing/thawing lines, CPU / log-size
    samples, the walk actions and every change of the foreground state."""
    from modops import skyrim_running
    evidence = res["evidence"]

    def finish(reason, status=None, **extra):
        status = status or ("CRASH" if reason in CRASH_REASONS else "UNVERIFIED")
        if res["startup"]["status"] != "PASS":
            res["startup"]["reason"] = reason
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
    import modops_combat_qa as combat_qa
    vram = combat_qa.VramMonitor()
    if visual_checks:
        vram.take_baseline()   # total card VRAM before launch; the perf gate compares the sample peak with it
    perf_running = False

    def perf_request(command):
        """A perf_* native command; a refused or lost reply is recorded, never raised."""
        if native is None:
            return None
        try:
            return native.request(command, guard=_native_poll_guard(ui_sender.guard))
        except (NativeQAError, OSError, ValueError, DesktopLeaseError) as exc:
            evidence.setdefault("perf_errors", []).append({"command": command, "error": str(exc)})
            return None
    baseline = st.latest_crash(ctx)
    baseline_mtime = baseline["mtime"] + 0.0001 if baseline else time.time()
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    mo2 = owned_game = None
    managed = False
    focus = None
    ime_guard = None
    native = None
    native_prepared = False
    native_restored = False
    visits_failed = False  # an earlier VISIT_* failure reason must survive the restore check
    vision_jobs = {}  # pending screenshot verdicts: pool, deadline and futures until settled
    native_budget = None  # NativeSessionBudget of a visual run; gates every native step after the menus

    def budget_skip(step, *, extra=0.0, **details):
        """True (and the run UNVERIFIED NATIVE_SESSION_BUDGET) when `step` plus the mandatory tail
        no longer fits into the native session. The caller then goes straight to native.restore."""
        if native_budget is None or native_budget.fits(step, extra=extra):
            return False
        evidence["native_session_budget"] = list(native_budget.skipped)
        if res["status"] == "PASS" or res["reason"] is None:   # never hide an earlier failure reason
            finish(NATIVE_SESSION_BUDGET, status="UNVERIFIED", **details)
        return True

    def settle_pending_vision():
        """Verdicts change no game state, so they are awaited only after the native steps, and
        never past the plugin's control session deadline: a pending verdict stays UNVERIFIED."""
        if not vision_jobs:
            return
        import modops_uiqa
        pool, deadline = vision_jobs.pop("pool"), vision_jobs.pop("deadline")
        submit = vision_jobs.pop("submit")
        try:
            submit()   # an early exit never reached the walk: the verdicts still get judged (bounded)
            res["camera_qa"] = settle_vision_jobs(vision_jobs["camera"], deadline)
            res["combat_vision"] = settle_vision_jobs(vision_jobs["combat"], deadline)
            res["main_menu_qa"] = settle_vision_jobs({"main_menu": vision_jobs["menu"]}, deadline)["main_menu"]
            modops_uiqa.log_english_text("main_menu", res["main_menu_qa"])
        finally:
            vision_jobs.clear()
            pool.shutdown(wait=False, cancel_futures=True)

    state = {"pid": None, "launched": 0.0, "watch": None, "sampled": 0.0, "foreground": None,
             "phase": "launch", "signal": None, "walk_action": None, "advised": float("-inf"),
             "advice_n": 0, "idle_loss_handled": False}

    def since_launch():
        return round(time.time() - state["launched"], 1)

    def mark(event):
        state["signal"] = event
        evidence.setdefault("timeline", []).append({"t": since_launch(), "event": event})

    def track_foreground():
        """Record every change of 'Skyrim is the foreground window' (calibration evidence)."""
        main = _skyrim_hwnd(state["pid"]) if state["pid"] else None
        on = bool(main and _foreground_pid() == state["pid"] and _foreground_hwnd() == main)
        if on != state["foreground"]:
            state["foreground"] = on
            entry = {"t": since_launch(), "skyrim": on}
            if not on:
                info_fn = getattr(st, "_foreground_window_info", None)
                if callable(info_fn):
                    try:
                        info = info_fn()
                    except DRIVER_ERRORS:
                        info = None
                    if isinstance(info, dict):
                        entry["owner"] = {
                            k: info.get(k) for k in ("title", "pid", "exe", "class", "hwnd")
                        }
            evidence.setdefault("foreground", []).append(entry)
        return main  # reuse this HWND for IME: no second EnumWindows per check

    def check(current_pids=None):
        """Health check; True after recording the failure into `res`."""
        require_desktop_lease("worldqa_observe")
        pid = state["pid"]
        if pid is not None:
            if current_pids is None:
                current_pids = st.skyrim_pids()
            if getattr(ctx, "_go_launch_budget", None) is not None:
                # The first PID is not enough: reject a replacement or second
                # process at every world health check without another launch.
                import modops
                try:
                    modops.game_pid_observed(ctx, current_pids - original_pids)
                except modops.WerCloneObserved as exc:
                    # A WER dump clone of the game is crash evidence, not a second launch.
                    res["wer_clone"] = exc.records
                    return finish("GAME_CRASH_WER_CLONE", wer_clone=exc.records,
                                  crash=st.latest_crash(ctx, after=baseline_mtime))
            if pid not in current_pids:
                return finish("PROCESS_EXIT", crash=st.latest_crash(ctx, after=baseline_mtime))
        dialog = st.skyrim_dll_dialog()
        if dialog:
            try:
                body = st.skyrim_dll_dialog_text()
            except Exception:
                body = ""
            return finish("DLL_DIALOG", dlls=st._dialog_dlls(ctx, dialog), dialog=dialog,
                          dialog_text=body if isinstance(body, str) else "")
        crash = st.latest_crash(ctx, after=baseline_mtime)
        if crash:
            return finish("NEW_CRASH_LOG", crash=crash)
        if pid is not None:
            message_box = message_box_menu_evidence(ctx, state["launched"])
            if message_box:
                if "in_game_message_box" not in evidence:
                    try:
                        frame = capture_window(pid, run_dir / "in-game-message-box.png")
                    except DRIVER_ERRORS as exc:
                        frame = {"error": f"{type(exc).__name__}: {exc}"}
                    frame.update(label="in-game-message-box", t=since_launch())
                    res["screenshots"].append(frame)
                    evidence["in_game_message_box"] = {
                        **message_box, "phase": state["phase"], "screenshot": frame}
                return finish("IN_GAME_MESSAGE_BOX", status="UNVERIFIED")
            main_hwnd = track_foreground()
            if ime_guard is not None:
                try:
                    res["ime"] = ime_guard.ensure(hwnd=main_hwnd)
                except (OSError, ValueError, AttributeError, TypeError) as exc:
                    res["ime"] = {"pid": pid, "hwnd": None, "before": None, "after": None,
                                  "method": None, "status": "IME_UNVERIFIED",
                                  "error": f"{type(exc).__name__}: {exc}"}
        return False

    def retry_ime_when_responsive(phase):
        """Retry a failed IME close only at a confirmed responsive game phase.

        The first loading-time attempt may time out while the message pump is
        busy. Never change other HWNDs or a Windows-global keyboard setting.
        """
        if ime_guard is None or state["pid"] is None or (
                res.get("ime") or {}).get("status") == "IME_CLOSED":
            return
        pid = state["pid"]
        try:
            responsiveness = owned_skyrim_window_hung(pid)
            evidence.setdefault("ime_responsiveness", []).append(
                dict(responsiveness, phase=phase, t=since_launch()))
            if responsiveness.get("window_found") and responsiveness.get("hung") is False:
                require_desktop_lease("worldqa_ime_retry")
                res["ime"] = ime_guard.ensure(
                    hwnd=_skyrim_hwnd(pid), retry=True, phase=phase)
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            evidence.setdefault("ime_retry_errors", []).append(
                {"phase": phase, "error": f"{type(exc).__name__}: {exc}"})

    def sample(label):
        evidence.setdefault("calibration", {}).setdefault("samples", []).append(
            dict(calibration_sample(ctx, st, state["pid"], state["launched"]), label=label,
                 advisor_in_flight=advisor.in_flight if advisor is not None else None))
        state["sampled"] = time.monotonic()

    def record_coc_at_idle():
        """Re-read the owned COC log to rule out a second world entry."""
        activity = evidence.get("papyrus_activity") or {}
        if activity.get("followup_source") == "native_state":
            activity["native_coc_commands_at_idle"] = coc_command_rows(ctx, state["launched"])
        resend = evidence.get("coc_resend") or {}
        if (resend.get("result") or {}).get("status") != "SENT":
            return
        commands = coc_command_rows(ctx, state["launched"])
        pressed = resend.get("command_at")
        idle_epoch = state["launched"] + evidence["timeline"][-1]["t"]
        late = next((row for row in commands
                     if (isinstance(row["at"], (int, float)) and
                         isinstance(pressed, (int, float)) and
                         pressed + 1.5 < row["at"] <= idle_epoch)), None)
        resend["coc_log_at_idle_end"] = {
            "checked": True, "commands": commands,
            "idle_epoch": idle_epoch, "late_line": late["line"] if late else None}
        if late:
            resend["late_command_line"] = late["line"]

    def finish_papyrus(*, no_foreground=False):
        """Only the deterministic evidence checks can grant WORLD_PASS."""
        require_desktop_lease("worldqa_result")
        decision = evaluate_world_calibration(res)
        record = evidence.setdefault("calibration", {})
        record["checks"] = decision["checks"]
        record["thresholds"] = {
            "arrival_mean_luma": WORLD_MIN_LUMA,
            "arrival_spread_luma": WORLD_MIN_SPREAD,
            "post_arrival_black_mean": WORLD_BLACK_FLOOR_LUMA,
            "post_arrival_black_spread": WORLD_BLACK_FLOOR_SPREAD,
            "walk_raw_grid_delta": WORLD_MIN_GRID_CHANGE,
            "walk_shape_correlation_max": WORLD_MAX_WALK_SHAPE_CORR,
            "idle_frame_raw_delta_min_exclusive": WORLD_MIN_IDLE_FRAME_CHANGE,
            "idle_cpu_per_wall_s": WORLD_MIN_IDLE_CPU_PER_WALL}
        evidence["papyrus_activity"]["verified"] = decision["status"] == "PASS"
        if no_foreground:
            # Preserve the legacy unattended classification when the owner
            # retains focus and no walk was even attempted. It is never PASS.
            if visual_checks:
                # L1 r19: the owner/agent window kept focus from the start, no input was sent and none of the
                # native QA rows ran; a run that was asked for full QA is never labelled PASS_*.
                return finish("FULL_QA_NOT_RUN_FOREGROUND_DENIED", status="UNVERIFIED")
            return finish("WORLD_CHECK_FOREGROUND_ENTIRE_WALK",
                          status="PASS_UNATTENDED")
        if visual_checks and (decision["status"] == "PASS_UNATTENDED" or (
                decision["status"] == "PASS" and "actions" not in res)):
            # Full QA was requested: PASS_UNATTENDED is the owner-absent smoke label and a PASS without the
            # native rows is not a PASS, on every path (L1 r19, r21).
            reason = decision["reason"] if decision["status"] != "PASS" else "FULL_QA_ROWS_NOT_RUN"
            return finish(reason, status="UNVERIFIED")
        return finish(decision["reason"], status=decision["status"])

    def skylink_sample(label):
        """Read-only SkyLink sample of the owned game. Evidence only: it never decides the status."""
        sky = evidence["skylink"]
        if not (sky["enabled"] and sky["plugin_loaded"]):
            return
        import modops_skylink as skylink
        try:
            reply = skylink.world_state(state["pid"], timeout=SKYLINK_TIMEOUT)
        except Exception as exc:  # evidence only: a sampler bug must not abort the QA run
            reply = {"status": "UNVERIFIED", "reason": f"sampler raised {type(exc).__name__}", "loaded": False}
        sky["samples"].append(dict(reply, t=round(since_launch(), 1), label=label))

    def wait(seconds, until=None, on_tick=None):
        """Sleep in CHECK_EVERY steps with health checks; True means a failure was recorded.
        `until` ends the wait early; optional on_tick is a read-only world-wait sampler."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(min(CHECK_EVERY, max(0, end - time.monotonic())))
            if check():
                return True
            if state["phase"] == "idle" and focus is not None:
                if focus.is_front():
                    state["idle_loss_handled"] = False
                elif not state["idle_loss_handled"]:
                    state["idle_loss_handled"] = True
                    paused = focus.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S,
                                        stamp=since_launch, phase="idle")
                    if paused["failure"]:
                        return True
            if state["watch"]:
                state["watch"].poll()
            if time.monotonic() - state["sampled"] >= SAMPLE_EVERY:
                sample("wait")
            advise()
            if until and until():
                break
            if on_tick:
                on_tick()
        return False

    def shot(label, timeout=CAPTURE_TIMEOUT_S):
        if not screenshots or state["pid"] is None:
            return
        started = time.monotonic()
        out = capture_window(state["pid"], run_dir / f"{label}.png", timeout=timeout)
        out["capture_s"] = round(time.monotonic() - started, 3)
        out["label"] = label
        out["t"] = since_launch()
        res["screenshots"].append(out)
        if advisor is not None and "path" in out:
            advisor.submit(out["path"], frame_state())
        return out

    def frame_state():
        """The short state dict System One sees with a frame."""
        return {"stage": state["phase"], "seconds_since_launch": since_launch(),
                "controller_signal": state["signal"], "walk_action": state["walk_action"]}

    def advise():
        """Advisor duty on the QA thread: an extra Skyrim-window screenshot every ADVISOR_EVERY seconds
        while Skyrim is the foreground window and no earlier frame waits, then the one whitelisted input
        it may ask for, sent through the guarded sender. Never changes `res`."""
        if advisor is None or not advisor.running:
            return
        now = time.monotonic()
        if now - state["advised"] >= ADVISOR_EVERY and advisor.wants_frame() and _foreground_pid() == state["pid"]:
            state["advised"] = now
            state["advice_n"] += 1
            out = capture_window(state["pid"], run_dir / f"advisor-{state['advice_n']:03d}.png",
                                 max_width=ADVISOR_MAX_WIDTH, max_bytes=ADVISOR_MAX_BYTES)
            if "path" in out:
                advisor.submit(out["path"], frame_state(), scratch=True)
            else:
                advisor.frame_failed(out["error"])
        request = advisor.claim_enter()
        if request is not None:
            sent_before = sender.sent
            try:
                sender.key("Enter")
                advisor.confirm_action(request, "ENTER_SENT")
                evidence.setdefault("advisor_input", []).append({"t": since_launch(), "key": "Enter"})
            except ForegroundLost:
                if sender.sent > sent_before:  # the key-down went out before the foreground was lost
                    advisor.confirm_action(request, "ENTER_INTERRUPTED")
                    evidence.setdefault("advisor_input", []).append(
                        {"t": since_launch(), "key": "Enter", "interrupted": True})
                else:
                    advisor.confirm_action(request, "REFUSED_NOT_FOREGROUND")

    def walk_check():
        failure = check()
        if not failure:
            advise()
        return failure

    def coc_failure():
        """The CocOnLoad.log line that says the plugin could not deliver `coc riverwood`, or None."""
        return coc_command_failure(ctx, state["launched"])

    try:
        state["launched"] = time.time()
        state["sampled"] = time.monotonic()
        evidence["launched_at"] = dt.datetime.fromtimestamp(state["launched"], dt.timezone.utc).isoformat()
        evidence["launched_at_local"] = dt.datetime.fromtimestamp(state["launched"]).astimezone().isoformat()
        import modops
        managed = require_desktop_lease("worldqa_launch") is not None
        modops.game_launch_claim(ctx)  # immediately before the only SKSE request
        mo2 = subprocess.Popen(command, cwd=ctx.mo2, env=game_launch_env())
        deadline = time.monotonic() + 90
        if managed:
            owned_game = st.ManagedSkyrimProcess(mo2, ctx.game)
            while time.monotonic() < deadline:
                require_desktop_lease("worldqa_wait_for_game")
                current = st.skyrim_pids() - original_pids
                owned_game.observe(current)
                if current:
                    if current != {owned_game.pid}:
                        evidence["recovery_required_pids"] = sorted(current - {owned_game.pid})
                        finish("SKYRIM_OWNERSHIP_UNVERIFIED")
                        return
                    break
                time.sleep(0.25)
            owned = [owned_game.pid] if owned_game.pid is not None else []
        else:
            while time.monotonic() < deadline and not skyrim_running():
                time.sleep(2)
            owned = sorted(st.skyrim_pids() - original_pids) if skyrim_running() else []
        if not owned:
            finish("GAME_NOT_LAUNCHED", crash=st.latest_crash(ctx, after=baseline_mtime))
            return
        modops.game_pid_observed(ctx, owned)
        state["pid"] = owned[0]
        if state["pid"] is None:
            finish("QA_DRIVER_UNVERIFIED", error="no new SkyrimSE.exe PID after launch")
            return
        mark("skyrim_started")
        from modops_ime import GameImeGuard
        ime_guard = GameImeGuard(state["pid"])
        focus = st.FocusRecovery(state["pid"], mode="verify")
        # Offline callers may inject a bare Mock stability backend. Without
        # a real incident ledger the only safe policy is no focus activation.
        if not isinstance(getattr(focus, "events", None), list):
            focus = None
        res["ime"] = dict(ime_guard.last)
        state["watch"] = SignalWatch(ctx, state["launched"])
        raw_sender = InputSender(state["pid"])
        import modops_refocus
        focus_events = []
        res["focus_events"] = focus_events
        # Every in-game check (setup, COC, walk, save-check, QA groups) goes through
        # the same bounded refocus: at most 3 tries per check, each thief recorded.
        sender = ui_sender = modops_refocus.RefocusSender(
            raw_sender, modops_refocus.make_refocus(
                state["pid"], st, sender=raw_sender, events=focus_events))
        state["phase"] = "main_menu_wait"

        # -- main menu (SKSE kDataLoaded)
        loaded = False
        menu_end = time.monotonic() + st.MENU_TIMEOUT
        initial_menu_frame = None
        menu_signal = {"status": "NOT_SEEN"}
        res["main_menu_signal"] = menu_signal

        def capture_menu_if_rendered():
            """Photograph the menu only after the native rendered-menu event plus a settle.

            The QA plugin holds the console back for 2.5 s after the event, so this window
            is deterministic; no blind timer is involved.
            """
            nonlocal initial_menu_frame
            if not visual_checks or initial_menu_frame is not None:
                return

            def photograph():
                frame = capture_window(
                    state["pid"], run_dir / "ui-main-menu.png",
                    timeout=3, max_width=1280, max_bytes=3_000_000)
                frame["label"] = "ui-main-menu"
                frame["t"] = since_launch()
                return frame
            frame = main_menu_frame_when_rendered(
                _coc_log_lines(ctx, state["launched"]), photograph,
                settle_s=MAIN_MENU_SETTLE_S)
            if frame is None:
                return
            res["screenshots"].append(frame)
            initial_menu_frame = frame
            menu_signal.update(status="RENDERED_MENU_EVENT_THEN_SETTLE",
                               settle_s=MAIN_MENU_SETTLE_S, t=since_launch())

        # Fine polling only while a screenshot is wanted; health checks stay every 2 s.
        step, every, tick = (0.25, 8, 0) if visual_checks else (2.0, 1, 0)
        while time.monotonic() < menu_end:
            time.sleep(step)
            tick += 1
            capture_menu_if_rendered()
            if tick % every:
                continue
            if check():
                return
            state["watch"].poll()
            advise()
            if st._data_loaded(ctx, state["launched"]):
                loaded = True
                break
        if not loaded:
            finish("MAIN_MENU_TIMEOUT", stall=stall_evidence(ctx, st, state["pid"], state["launched"]),
                   crash=st.latest_crash(ctx, after=baseline_mtime))
            return
        evidence["data_loaded"] = True
        mark("data_loaded")
        # kDataLoaded is the only chance to capture the genuine main menu:
        # COC On Load will soon enter the world without keyboard input.
        if visual_checks and initial_menu_frame is None:
            # kDataLoaded precedes the rendered menu: wait (bounded) for the native
            # event, never a blind timer. A missing event leaves the check UNVERIFIED.
            until = time.monotonic() + MAIN_MENU_SIGNAL_WAIT_S
            while initial_menu_frame is None and time.monotonic() < until:
                capture_menu_if_rendered()
                if initial_menu_frame is None:
                    time.sleep(0.1)
            if initial_menu_frame is None:
                menu_signal.update(status="MAIN_MENU_SIGNAL_MISSING")
        coc = coc_plugin_evidence(ctx, state["launched"])
        evidence.setdefault("coc_on_load", {}).update(coc)
        # Sampling needs this launch's verified QA install: a permanently enabled SkyLink is never sampled.
        qa_enabled = res["evidence"].get("skylink_qa", {}).get("status") == "enabled"
        sky = {"enabled": skylink_enabled(ctx) and qa_enabled, "plugin": None, "plugin_loaded": False, "samples": []}
        if sky["enabled"]:
            sky["plugin"] = skse_plugin_loaded(ctx, state["launched"], SKYLINK_PLUGIN)
            sky["plugin_loaded"] = sky["plugin"]["loaded"]
        evidence["skylink"] = sky
        if not coc["loaded"]:
            res.update(process_alive=True)
            finish("COC_PLUGIN_NOT_LOADED")
            return
        mark("coc_plugin_loaded")
        state["phase"] = "menu_settle"
        if wait(st.MENU_SETTLE):
            return
        sample("menu")
        mark("menu_settled")
        retry_ime_when_responsive("menu_settled")
        # Current-launch kDataLoaded, dialog/crash checks and the settled
        # live process are the startup gate. This is NOT a menu-only soak.
        res["startup"] = {"status": "PASS", "reason": "STARTUP_PASS",
                          "pid": state["pid"], "data_loaded": True,
                          "settle_seconds": st.MENU_SETTLE}
        if advisor is not None:
            advisor.start()  # the advisor judges the world stages, so it starts once the menu has settled

        # -- the world: COC On Load normally enters without OS input. If the
        # responsive main menu demonstrably stalls for 120 s, the only rescue
        # is one strictly foreground-guarded console command. Never activate Skyrim.
        res["stage"] = "world"
        state["phase"] = "world_wait"
        watch = state["watch"]
        profile_size = getattr(ctx, "_size_selected", None)
        smoke = type(profile_size) is int and profile_size == SMOKE
        if smoke:
            evidence["profile_size"] = profile_size
        activity = None
        last_activity_check = float("-inf")
        def world_activity():
            nonlocal activity, last_activity_check, native
            if activity is not None:
                return True
            if time.monotonic() - last_activity_check >= 5:
                last_activity_check = time.monotonic()
                resend = evidence.get("coc_resend") or {}
                manual_at = (resend.get("command_at") if
                             (resend.get("result") or {}).get("status") == "SENT" else None)
                observed = papyrus_activity_signal(ctx, state["launched"], coc_at=manual_at)
                if observed is None and manual_at is None:
                    observed = papyrus_activity_signal(ctx, state["launched"], include_coc_second=True)
                    if observed is not None:
                        if native is None:
                            native = NativeQAControl(ctx, state["pid"], launched_at=state["launched"])
                        try:
                            reply = native.request("state", timeout=1.0)
                        except (NativeQAError, OSError, ValueError):
                            return False
                        if not qa_native_world_observed(reply, state["pid"]):
                            return False
                        observed["native_state"] = reply
                if observed is None and manual_at is None and smoke:
                    if native is None:
                        native = NativeQAControl(ctx, state["pid"], launched_at=state["launched"])
                    observed = _smoke_papyrus_followup(
                        ctx, state["launched"],
                        lambda: native.request("state", timeout=1.0, guard=_native_poll_guard(sender.guard)),
                        sender.guard, state["pid"])
                activity = observed
            return activity is not None
        menu_start = time.monotonic()
        menu_papyrus = _papyrus_marker(ctx, state["launched"])
        menu_cpu = (st._process_cpu_seconds(state["pid"])
                    if WORLD_TIMEOUT >= MENU_STALL_SAMPLE_EVERY else None)
        next_menu_sample = MENU_STALL_SAMPLE_EVERY
        resend_decided = False
        resend_blocked_reason = None

        def menu_tick():
            nonlocal menu_cpu, next_menu_sample, resend_decided, resend_blocked_reason
            elapsed = time.monotonic() - menu_start
            if elapsed < next_menu_sample:
                return
            row = menu_stall_sample(ctx, st, state["pid"], state["launched"],
                                    menu_papyrus, run_dir, elapsed, menu_cpu)
            row["t"] = since_launch()
            evidence.setdefault("menu_stall_samples", []).append(row)
            menu_cpu = row["cpu_s"]
            next_menu_sample += MENU_STALL_SAMPLE_EVERY
            if not resend_decided and elapsed >= MENU_COC_RESEND_AT:
                # Native COC has priority. Do NOT race a still-armed UI task:
                # guarded keyboard rescue is only after a named terminal failure.
                failed = coc_failure()
                if failed is None:
                    row["resend_deferred"] = "QA_COC_STILL_ARMED"
                    return
                native_log = _coc_log_lines(ctx, state["launched"])
                if any("event=QA_COMMAND_SET" in line or
                       "event=COC_SUBMITTED" in line for line in native_log):
                    resend_decided = True
                    resend_blocked_reason = "QA_COMMAND_MAY_HAVE_EXECUTED"
                    return
                resend_decided = True
                if row["screen_state"] == "MAIN_MENU":
                    def capture_resend(label):
                        return capture_window(
                            state["pid"], run_dir / f"{label}.png",
                            timeout=3, max_width=640, max_bytes=1_000_000)
                    outcome = resend_coc_from_menu(
                        sender, menu_frame=row["screenshot"],
                        capture=capture_resend)
                    evidence["coc_resend"] = {
                        # The authenticated resend starts at this proven menu
                        # sample. Screen captures/guarded typing can take >4 s;
                        # retain the actual Enter time separately as command_at.
                        "t": row["t"], "finished_at": since_launch(),
                        "reason": "STILL_AT_MENU after 120 s",
                        "result": outcome}
                    if outcome.get("status") == "SENT":
                        evidence["coc_resend"]["command_at"] = outcome["command_at"]
                    else:
                        # No unsafe retry, news dismissal, or blind console
                        # toggling. Stop with the exact safety blocker.
                        resend_blocked_reason = outcome.get("reason", "MAIN_MENU_NOT_PROVEN")
                else:
                    row["resend_skipped"] = row["screen_state"]

        if wait(WORLD_TIMEOUT, until=lambda: (watch.done or world_activity() or
                                               bool(resend_blocked_reason)),
                on_tick=menu_tick):
            return
        if resend_blocked_reason:
            evidence["menu_stall_final"] = {
                "t": since_launch(), "screen_state": "MAIN_MENU",
                "reason": resend_blocked_reason}
            finish(resend_blocked_reason)
            return
        failure_line = None if watch.done or activity else coc_failure()
        if failure_line:
            evidence["coc_on_load"]["failure_line"] = failure_line
            res.update(process_alive=True)
            finish("COC_COMMAND_NOT_DELIVERED")
            return
        if not (watch.done or activity or watch.poll()):
            window = owned_skyrim_window_hung(state["pid"])
            rows = evidence.get("menu_stall_samples") or []
            frame = rows[-1].get("screenshot") if rows else None
            stage = classify_menu_stall(
                ctx, state["launched"], menu_papyrus, window, frame=frame)
            visual = menu_stall_visual_proof(frame)
            evidence["menu_stall_final"] = {
                "t": since_launch(), "screen_state": stage,
                "menu_visual": visual, "window": window}
            reason = ("MENU_HUNG" if stage == "MENU_HUNG" else
                      "LOADING_STALL" if stage == "LOADING_SCREEN" else
                      "MAIN_MENU_NEWS_BLOCKING" if
                      stage == "MAIN_MENU" and visual["overlay_blocking"] else
                      "MAIN_MENU_STALL" if stage == "MAIN_MENU" else
                      "WORLD_TIMEOUT")
            finish(reason, crash=st.latest_crash(ctx, after=baseline_mtime))
            return
        activity_mode = activity is not None and not watch.done
        evidence["world_signal"] = ("papyrus_activity" if activity_mode else
                                    "papyrus VM freezing/thawing")
        if activity_mode:
            evidence["papyrus_activity"] = activity
            # Re-read the current launch's CocOnLoad.log; no skse64.log fallback.
            evidence["coc_on_load"]["command_at"] = coc_command_time(
                ctx, state["launched"])
            res["signal"] = "papyrus_activity"
        mark("world_signal")
        sample("signal")
        skylink_sample("world_signal")
        state["phase"] = "world_settle"
        cpu_before = st._process_cpu_seconds(state["pid"]) if activity_mode else None
        if wait(WORLD_SETTLE):
            return
        if activity_mode:
            cpu_after = st._process_cpu_seconds(state["pid"])
            evidence["papyrus_activity"]["cpu_before"] = cpu_before
            evidence["papyrus_activity"]["cpu_after"] = cpu_after
            if (cpu_before is None or cpu_after is None or cpu_after <= cpu_before or
                    state["pid"] not in st.skyrim_pids()):
                finish("WORLD_ACTIVITY_CPU_NOT_ADVANCING")
                return
            if focus is None or not focus.is_front():
                recovery = (focus.wait(check=check, limit_s=WALK_FOREGROUND_RETURN_S,
                                       stamp=since_launch, phase="prewalk",
                                       injected_tick=sender._last_injected_tick)
                            if focus is not None else
                            {"back": False, "failure": None,
                             "event": {"action": "refused", "reason": "NO_FOCUS_CONTROLLER"}})
                evidence["foreground_attempt"] = {
                    "focused": recovery["back"], "event": recovery["event"]}
                if recovery["failure"]:
                    return
                if not recovery["back"]:
                    res["walk"] = {"seconds": 0.0, "actions": 0,
                                   "refused": True, "status": "NOT_FOREGROUND", "log": []}
                    res["evidence"]["walk_skipped"] = "owner window retained focus"
                    state["phase"] = "idle"
                    if wait(idle_seconds):
                        return
                    # A final check closes the <=CHECK_EVERY gap after the
                    # last wait poll: no stale PID/crash can yield UNATTENDED.
                    if check():
                        return
                    sample("final")
                    mark("idle_end")
                    record_coc_at_idle()
                    res.update(process_alive=True)
                    finish_papyrus(no_foreground=True)  # no walk/frames: never PASS
                    return
        arrival = shot("arrival", ARRIVAL_CAPTURE_TIMEOUT_S)
        retry_ime_when_responsive("arrival")

        # This function is the VERIFY-only launch path. Protect this disposable
        # player once, after arrival and before movement; establish/read back
        # native state and preserve the original values for verified restoration.
        protected_capture = (lambda label: shot(label, ARRIVAL_CAPTURE_TIMEOUT_S)) if screenshots             else lambda label: capture_window(state["pid"], run_dir / (label + ".png"),
                                              timeout=ARRIVAL_CAPTURE_TIMEOUT_S)
        if arrival is None:
            arrival = protected_capture("arrival-protection")
        if native is None:
            native = NativeQAControl(ctx, state["pid"], launched_at=state["launched"])
        native_prepared = True
        protection = protect_qa_player(ui_sender, arrival, protected_capture, native=native)
        res["qa_player_protection"] = protection
        if protection["status"] != "SENT":
            if check():
                return  # Preserve authoritative process/crash/dialog evidence.
            finish("QA_PLAYER_PROTECTION_UNVERIFIED", status="UNVERIFIED")
            return

        # R3: the game's Papyrus startup can still be flooding after the first
        # in-world signal. Never send action keys until initialization has been
        # quiet and the actual native control channel is responding promptly.
        # This is a fail-closed preflight, not a substitute for sprinting_true.
        from modops_worldqa_startup import await_action_startup_quiet
        papyrus_log = Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log"

        def papyrus_startup_stamp():
            try:
                stat = papyrus_log.stat()
            except OSError:
                return None
            if stat.st_mtime < state["launched"]:
                return None
            return stat.st_mtime_ns, stat.st_size

        startup_last_invalid = {}

        def ready_for_action_qa(reply):
            ok = ready_for_action_qa_flags(reply)
            if not ok and isinstance(reply, dict):
                # Diagnostic only: which native flags kept the gate closed.
                startup_last_invalid.clear()
                startup_last_invalid.update({k: reply.get(k) for k in (
                    "ok", "ready", "protected", "tutorials_disabled", "bindings_standard",
                    "in_combat", "menu_blocked", "control_map_present",
                    "movement_controls_enabled", "jump_input_enabled",
                    "sprint_input_enabled", "stamina_valid", "first_person",
                    "third_person", "weapon_drawn", "sneaking", "swimming",
                    "staggered", "sitting")})
            return ok

        def ready_for_action_qa_flags(reply):
            return (isinstance(reply, dict) and qa_native_ready(reply)
                    and reply.get("control_map_present") is True
                    and reply.get("movement_controls_enabled") is True
                    and reply.get("jump_input_enabled") is True
                    and reply.get("sprint_input_enabled") is True
                    and reply.get("stamina_valid") is True
                    and type(reply.get("first_person")) is bool
                    and type(reply.get("third_person")) is bool
                    and reply["first_person"] != reply["third_person"])

        state["phase"] = "action_startup_quiet"
        res["action_startup_quiet"] = await_action_startup_quiet(
            read_log_stamp=papyrus_startup_stamp,
            probe_state=lambda: native.request(
                "state", guard=_native_poll_guard(ui_sender.guard)),
            valid_state=ready_for_action_qa,
            guard=ui_sender.guard, health_check=check,
            passive_focus_return_s=6.0,
            recover_combat=lambda: native.request(
                "combat_quiet", guard=_native_poll_guard(ui_sender.guard)))
        if startup_last_invalid:
            res["action_startup_quiet"]["last_invalid_state"] = dict(startup_last_invalid)
        if res["action_startup_quiet"]["status"] != "PASS":
            if check():
                return
            finish("ACTION_STARTUP_NOT_QUIET", status="UNVERIFIED")
            return

        state["phase"] = "actions"
        log_baseline = action_log_baseline(ctx)
        baseline_errors = {name: value for name, value in log_baseline.items() if isinstance(value, dict)}
        if baseline_errors:
            evidence["action_log_baseline_errors"] = baseline_errors
        mark("actions_start")
        def action_health_and_process():
            # Share one fresh enumeration between the two identical PID tests;
            # check() still applies all dialog/crash/identity/IME checks.
            pids = st.skyrim_pids()
            return check(current_pids=pids), _skyrim_pid_alive(state["pid"], st.skyrim_pids)
        # c1 and l3 are stability passes with their own cells: no action rows there.
        actions = {"status": "SKIPPED", "reason": "C1_L3_MODE", "groups": []} if (c1 or l3) else run_action_qa(
            ui_sender, native,
            capture=lambda label: capture_window(state["pid"], run_dir / (label+".png"),
                                                  timeout=3, max_width=1280, max_bytes=3_000_000),
            health_check=check, process_alive=lambda: state["pid"] in st.skyrim_pids(),
            health_and_process=action_health_and_process,
            window_state=lambda: owned_skyrim_window_hung(state["pid"]),
            logs=lambda: action_runtime_logs(ctx, state["launched"], log_baseline),
            defer_equipment_restore=visual_checks, place_spot=True, pin_camera=True)
        res["actions"] = actions
        mark("actions_end")
        if actions["status"] not in ("PASS", "SKIPPED"):
            if check():
                return
            finish("ACTION_QA_" + actions["reason"], status="UNVERIFIED")
            return
        if visual_checks:
            import modops_actions_extra
            res["extra_actions"] = modops_actions_extra.run_extra(
                ui_sender, native,
                capture=lambda label: capture_window(
                    state["pid"], run_dir / (label + ".png"),
                    timeout=3, max_width=1280, max_bytes=3_000_000),
                health_check=check,
                window_state=lambda: owned_skyrim_window_hung(state["pid"]))
            res["face_discoloration_fix"] = combat_qa.face_fix_check(ctx.profile_dir)
            if smoke:
                res["combat_qa"] = {"status": "SKIPPED_SMOKE", "reason": "SMOKE_PROFILE"}
            else:
                state["phase"] = "combat_qa"
                mark("combat_start")
                perf_request("perf_start")
                perf_running = True
                vram.start()
                res["combat_qa"] = combat_qa.run_combat(
                    ui_sender, native,
                    capture=lambda label: capture_window(
                        state["pid"], run_dir / (label + ".png"),
                        timeout=3, max_width=1280, max_bytes=3_000_000),
                    health_check=check,
                    window_state=lambda: owned_skyrim_window_hung(state["pid"]))
                perf_request("perf_stop")   # pause: the menu checks below must not enter the sample
                perf_running = False
                mark("combat_end")
                # The autosave mod's Papyrus timer (10 minutes) is not controlled by AUTOSAVE_OFF: record how
                # long the world has run so a long run is visible.
                evidence["world_run_s_at_combat_end"] = round(since_launch(), 1)
                if since_launch() > AUTOSAVE_TIMER_WARN_S:
                    evidence["autosave_timer_warning"] = "world ran past %d s before the walk" % AUTOSAVE_TIMER_WARN_S
        if visual_checks:
            # All screenshot verdicts are stored; missing model/low confidence
            # never grants a PASS. The owner does not review a contact sheet.
            import functools
            import modops_models
            import modops_vision
            import modops_uiqa
            from modops_uiqa import ui_verdict, camera_group_verdict
            # One read-only discovery per run: all photographs share the same
            # backend eligibility, avoiding repeated service/CLI probes.
            vision_listing = modops_models.detect(profile_dir=ctx.profile_dir)
            judge_frame = functools.partial(modops_vision.judge, listing=vision_listing)
            cam_groups = {g.get("name"): g for g in actions.get("groups", [])}
            # S5: on the smoke size only, the language part and the MCM rows are report-only.
            smoke_menu_report_only = ("language",) if smoke else ()
            smoke_ui_flags = {"language_gating": not smoke, "mcm_gating": not smoke}
            # The photographs already exist: judge them while the game keeps moving on.
            import concurrent.futures
            vision_pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=4, thread_name_prefix="vision-judge")
            # Every vision wait ends before the plugin's control session does, and every later
            # native step is gated on session_left() (native_step_cost_s: one cost table).
            coc_lines = _coc_log_lines(ctx, state["launched"])
            session_deadline = native_session_deadline(coc_lines, state["launched"])
            native_budget = NativeSessionBudget(native_session_end(coc_lines, state["launched"]))
            evidence["native_session_deadline_t"] = round(session_deadline - state["launched"], 1)
            evidence["native_session_end_t"] = round(native_budget.end - state["launched"], 1)
            menus_deadline = native_budget.deadline_before(*MENUS_LATER_STEPS)
            evidence["native_menus_deadline_t"] = round(menus_deadline - state["launched"], 1)
            camera_jobs, combat_jobs = {}, {}

            def session_time_left():
                return session_deadline - time.time()

            def submit_pending_vision():
                """Start the stored screenshot verdicts once. They are submitted only after the
                menu phase and the perf-gated walk, so they neither starve the navigation judgments
                (one System One lock) nor compute during the frame-time sample. A job that starts
                after the native session deadline never calls the vision backend."""
                if vision_jobs.get("menu") is not None:
                    return
                for label in CAMERA_JUDGED_GROUPS:
                    camera_jobs[label] = vision_pool.submit(
                        camera_group_verdict, cam_groups.get(label) or {},
                        judge=judge_frame, profile_dir=ctx.profile_dir,
                        gating=(label == modops_uiqa.CAMERA_GATING_GROUP),
                        time_left=session_time_left)
                combat_result = res.get("combat_qa") if isinstance(res.get("combat_qa"), dict) else {}
                for item in combat_result.get("faces") or []:
                    combat_jobs["face-" + item["subject"]] = vision_pool.submit(
                        before_native_deadline, session_deadline, functools.partial(
                            combat_qa.judge_face, item.get("paths") or item["path"], judge_frame, ctx.profile_dir))
                for item in combat_result.get("frames") or []:
                    if item.get("label") in ("midswing", "shout", "mounted"):
                        combat_jobs["tpose-" + item["label"]] = vision_pool.submit(
                            before_native_deadline, session_deadline, functools.partial(
                                combat_qa.judge_tpose, item["path"], judge_frame, ctx.profile_dir))
                vision_jobs["menu"] = vision_pool.submit(
                    before_native_deadline, session_deadline, functools.partial(
                        ui_verdict, initial_menu_frame, "main_menu",
                        judge=judge_frame, profile_dir=ctx.profile_dir,
                        report_only=smoke_menu_report_only))
                evidence["vision_jobs_submitted"] = len(camera_jobs) + len(combat_jobs) + 1

            # Settled by settle_pending_vision after the native steps (or in the finally block).
            vision_jobs.update(pool=vision_pool, deadline=session_deadline, camera=camera_jobs,
                               combat=combat_jobs, menu=None, submit=submit_pending_vision)
            if skip_ui_menus:
                res["ui_qa"] = {"status": "SKIPPED_DIAGNOSTIC"}
            else:
                res["ui_qa"] = modops_uiqa.run_ui_checks(
                    ui_sender, native,
                    capture=lambda label: capture_window(
                        state["pid"], run_dir / (label + ".png"),
                        timeout=3, max_width=1280, max_bytes=3_000_000),
                    profile_dir=ctx.profile_dir, health_check=check,
                    judge=judge_frame, phase="menus",
                    deadline_s=menus_deadline - native_budget.clock(), **smoke_ui_flags)
            if "CLOSE_UNVERIFIED" in res["ui_qa"].get("reason", ""):
                if check():
                    return
                finish("UI_MENU_CLOSE_UNVERIFIED")
                return
        # T22: the QA protection stays active through walk, idle and the save-check
        # (an unprotected player drifted into combat before the save). Only the
        # equipment is restored here; the full native restore runs after the
        # save-check and the MCM pages, and the finally block restores on any exit.
        if visual_checks or actions["status"] == "SKIPPED":   # skipped rows restored nothing
            try:
                equipment = native.await_state(
                    native.request("equipment_restore", guard=_native_poll_guard(ui_sender.guard)),
                    lambda s: s.get("ok") is True and s.get("equipment_restored") is True,
                    guard=_native_poll_guard(ui_sender.guard))
                res["qa_equipment_restore"] = {"status": "VERIFIED", "state": equipment}
            except (NativeQAError, OSError, ValueError) as exc:
                res["qa_equipment_restore"] = {"status": "UNVERIFIED", "error": str(exc)}
                if check():
                    return
                expired = getattr(native, "session_expiry_restore", lambda: None)()
                if expired is not None:
                    # Not a restore failure: the plugin's fixed control session ran out (the
                    # player restore itself is proven by its log) and no native step can follow.
                    res["qa_equipment_restore"]["native_session_expired"] = expired
                    finish("QA_NATIVE_SESSION_EXPIRED", status="UNVERIFIED")
                    return
                finish("QA_PLAYER_RESTORE_UNVERIFIED", status="UNVERIFIED")
                return

        # -- walk (gated: walk/perf + idle must fit before the restore and the reserve)
        if budget_skip("walk_perf", extra=native_step_cost_s("idle")):
            return   # the finally block runs native.restore
        mark("walk_start")
        state["phase"] = "walk"
        if visual_checks and not smoke and isinstance(res.get("combat_qa"), dict) and res["combat_qa"].get("groups"):
            perf_request("perf_start")   # resume the same sample for the walk
            perf_running = True
        walk = walk_phase(sender, walk_seconds, walk_check, stamp=since_launch,
                          on_action=lambda name: state.update(walk_action=name), recovery=focus)
        state["walk_action"] = None
        # L1 r21: the walk ends here. The perf extension and the vista sample that follow are native-only (no
        # input), so a focus incident during them (a scheduled PowerShell window, regained 7 s later) must not
        # count as a walk foreground loss; it stays recorded in evidence.foreground.
        mark("walk_end")
        if perf_running:
            # The sample needs PERF_MIN_SECONDS of frames: extend it by idling (protected player) up to a cap.
            seen = combat_qa.native_perf(perf_request("perf_sample")) or {}
            extra = min(PERF_EXTENSION_MAX_S, combat_qa.PERF_MIN_SECONDS + 2 - (seen.get("seconds") or 0))
            if extra > 0:
                evidence["perf_extension_s"] = round(extra, 1)
                # Keep new views rendering while idling: turn the protected player 30 degrees every 2 s.
                spent = 0.0
                while spent < extra:
                    if native_budget is not None and not native_budget.fits(
                            "perf_yaw", extra=native_step_cost_s("walk_post") + native_step_cost_s("idle")):
                        # The rest of the extension would push the idle and the restore past the
                        # session: the perf sample stays short (its own non-PASS verdict).
                        evidence["perf_extension_cut_s"] = round(spent, 1)
                        evidence["native_session_budget"] = list(native_budget.skipped)
                        break
                    perf_request("yaw_step")
                    step = min(2.0, extra - spent)
                    if wait(step):
                        return
                    spent += step
            perf_final = perf_request("perf_stop")
            perf_running = False
            vram.stop()
            import modops_loggates
            fg = modops_loggates.frame_generation_enabled(ctx, state["launched"])
            res["perf"] = combat_qa.evaluate_perf(combat_qa.native_perf(perf_final), vram, active=seen or None,
                                                  frame_generation=fg)
            vista = run_vista_perf(perf_request, wait, native_budget, fg)
            if vista is None:
                return
            combat_qa.merge_vista(res["perf"], vista)
            mark("perf_end")
        if vision_jobs:
            vision_jobs["submit"]()   # the perf sample has ended: verdicts may compute from here
        res["walk"] = {k: walk[k] for k in ("seconds", "actions", "refused", "status", "log",
                                            "interruptions")}
        if walk["failure"]:
            return
        after_walk = shot("after-walk")
        if screenshots:
            recovery, recovery_failed = recover_after_walk_occlusion(
                sender, after_walk, shot, walk_check, wait)
            res["walk"]["occlusion_recovery"] = recovery
            if recovery.get("foreground_lost"):
                res["walk"].update(refused=True, status="NOT_FOREGROUND")
            if recovery_failed:
                return
        skylink_sample("after_walk")
        mark("idle_start")
        sample("idle_start")
        state["phase"] = "idle"

        # -- idle
        if wait(idle_seconds):
            return
        final_world_frame = shot("final")
        final_sender_sent = sender.sent  # no later console input may precede save-check
        sample("final")
        skylink_sample("idle")
        mark("idle_end")
        record_coc_at_idle()
        if activity_mode:
            evidence.setdefault("calibration", {})["window"] = (
                owned_skyrim_window_hung(state["pid"]))
        crash = st.latest_crash(ctx, after=baseline_mtime)
        if crash:
            finish("NEW_CRASH_LOG", crash=crash)
            return
        if state["pid"] not in st.skyrim_pids():
            finish("PROCESS_EXIT")
            return
        res.update(process_alive=True)
        if activity_mode:
            finish_papyrus()
        elif walk["refused"]:
            finish("NOT_FOREGROUND", error="the walk was skipped: the foreground window was not Skyrim")
        elif WORLD_SIGNAL_CALIBRATED:
            finish("ALIVE", status="PASS")  # legacy VM pair path unchanged
        else:
            finish("WORLD_UNCALIBRATED")
        # The original walk/idle calibration must pass before any save is written.
        # The check runs while this exact game PID is still alive, before cleanup.
        if save_check and res["status"] == "PASS" and budget_skip("save_check"):
            # Not started: the save/load would run past the plugin's control session.
            res["save_check"] = dict(res.get("save_check") or {}, status="UNVERIFIED",
                                     reason=NATIVE_SESSION_BUDGET)
        if save_check and res["status"] == "PASS":
            state["phase"] = "save_check"
            res["stage"] = "save_check"
            load_sample_n = 0

            def loading_sample():
                nonlocal load_sample_n
                load_sample_n += 1
                return capture_window(
                    state["pid"], run_dir / f"save-check-loading-{load_sample_n:02d}.png",
                    timeout=3, max_width=640, max_bytes=1_000_000)

            def read_save_check_state():
                return save_native_state_with_focus_recovery(
                    sender, native, focus, check, since_launch)

            def read_pre_save_state():
                """Pre-save state; in combat -> the protected combat_quiet path, then re-read.

                One bounded quiet attempt; a second in-combat reading is returned
                as is, so the save-check stays UNVERIFIED (never forced).
                """
                first = read_save_check_state()
                if not (isinstance(first, dict) and first.get("in_combat") is True):
                    return first
                quiet = {"before": first}
                res["save_check_combat_quiet"] = quiet
                try:
                    quiet["reply"] = native.request(
                        "combat_quiet", guard=_native_poll_guard(ui_sender.guard))
                except (NativeQAError, OSError, ValueError) as exc:
                    quiet["error"] = str(exc)
                    return first
                sleep_quiet = time.sleep
                sleep_quiet(1.0)
                after = read_save_check_state()
                quiet["after_in_combat"] = (after or {}).get("in_combat") if isinstance(after, dict) else None
                return after

            def _native_world_now():
                # Read-only native state (sends no keys); any failure keeps the save refused.
                try:
                    return qa_native_world_observed(read_save_check_state(), state["pid"])
                except (NativeQAError, ForegroundLost, OSError, ValueError):
                    return False

            checks = (evidence.get("calibration") or {}).get("checks") or {}
            closed_world_reference = {
                "source": "world_qa_final", "pid": state["pid"],
                "frame": final_world_frame, "sent_at_checkpoint": final_sender_sent,
                "world_qa_passed": res["status"] == "PASS",
                "walk_checks": {key: (checks.get(key) or {}).get("passed")
                                for key in CONSOLE_REQUIRED_WALK_CHECKS},
                "native_world": _native_world_now,
            }
            def one_save_check(cycle_no=1):
                if (cycle_no > 1 and native_budget is not None and
                        not native_budget.fits("save_check", extra=CAPTURE_TIMEOUT_S)):
                    # every diagnostic cycle is a full save/load: it must fit on its own
                    return {"status": "UNVERIFIED", "reason": NATIVE_SESSION_BUDGET, "timings": {}}
                reference = closed_world_reference
                checkpoint = history_checkpoint
                if cycle_no > 1:
                    # Fresh state per diagnostic cycle: a new closed-world frame and
                    # sender checkpoint from the current world, and a private history
                    # checkpoint that replaces the shared one only after its snapshot.
                    reference = dict(
                        closed_world_reference, frame=shot(f"save-check-cycle-{cycle_no}-world"),
                        sent_at_checkpoint=sender.sent)
                    checkpoint = {} if history_checkpoint is not None else None
                outcome = run_save_load_check(
                    ctx, sender, state["pid"], health_check=check,
                    process_alive=lambda: state["pid"] in st.skyrim_pids(),
                    window_state=lambda: owned_skyrim_window_hung(state["pid"]),
                    capture=shot, cpu_seconds=lambda: st._process_cpu_seconds(state["pid"]),
                    load_frame=loading_sample,
                    closed_world_reference=reference,
                    run_dir=run_dir, launched_at=state["launched"],
                    pre_save_state=read_pre_save_state, pre_save_restored=False,
                    post_load_state=read_save_check_state, history_checkpoint=checkpoint,
                    second_attempt_fits=(None if native_budget is None else
                                         lambda: native_budget.fits("save_check")))
                if save_check_cycles > 1 and history_checkpoint is not None and checkpoint:
                    if checkpoint is not history_checkpoint:
                        history_checkpoint.clear()
                        history_checkpoint.update(checkpoint)
                    res["save_check_history_command"] = (
                        (outcome.get("commands") or {}).get("save") or {})
                return outcome
            outcome, cycle_records = run_save_check_cycles(one_save_check, save_check_cycles)
            if save_check_cycles > 1:
                res["save_check_cycles"] = cycle_records
            res["save_check"] = outcome
            if outcome["status"] != "PASS" and res["status"] != "CRASH":
                if outcome["reason"] == NATIVE_SESSION_BUDGET:   # the budget, not a save-check failure
                    evidence["native_session_budget"] = list(native_budget.skipped)
                    finish(NATIVE_SESSION_BUDGET, status="UNVERIFIED")
                else:
                    finish("SAVE_CHECK_" + outcome["reason"], status="UNVERIFIED")
            if l3 and res["status"] == "PASS":
                # The L3 pass follows the Riverwood save-check. Every L3 reload keeps its history proof.
                save_check_cycles = max(save_check_cycles, 2)
                state["phase"] = "l3"
                import modops_skylink
                if run_l3_stage(
                        res, evidence, sky_ok=evidence["skylink"]["enabled"] and evidence["skylink"]["plugin_loaded"],
                        sender=sender, native=native, capture=shot, wait=wait,
                        sample=lambda: modops_skylink.world_state(state["pid"], timeout=SKYLINK_TIMEOUT),
                        native_sample=lambda: native_world_sample(native),
                        alive=lambda: state["pid"] in st.skyrim_pids(),
                        crash_probe=lambda: (st.latest_crash(ctx, after=baseline_mtime) or {}).get("log"),
                        save_cycle=one_save_check, check=check, finish=finish, mark=mark,
                        latest_crash=lambda: st.latest_crash(ctx, after=baseline_mtime)):
                    visits_failed = True   # keep the L3 failure reason through the restore check
                    return
        if c1 and res["status"] == "PASS":
            import modops_c1
            import modops_loggates
            import modops_skylink
            state["phase"] = "c1"
            if run_c1_stage(
                    res, evidence, cfg=modops_c1.load_config(),
                    fg=modops_loggates.frame_generation_enabled(ctx, state["launched"]),
                    sky_ok=evidence["skylink"]["enabled"] and evidence["skylink"]["plugin_loaded"],
                    sender=sender, perf_request=perf_request, capture=shot, wait=wait,
                    sample=lambda: modops_skylink.world_state(state["pid"], timeout=SKYLINK_TIMEOUT),
                    native_sample=lambda: native_world_sample(native),
                    alive=lambda: state["pid"] in st.skyrim_pids(),
                    crash_probe=lambda: (st.latest_crash(ctx, after=baseline_mtime) or {}).get("log"),
                    budget=native_budget, finish=finish, mark=mark,
                    latest_crash=lambda: st.latest_crash(ctx, after=baseline_mtime)):
                return
        if (visual_checks and res["status"] == "PASS" and
                isinstance(res.get("ui_qa"), dict) and res["ui_qa"].get("phase") == "menus"):
            # The Mod Configuration pages run AFTER the save/load proof: opening
            # them before the save preceded a load crash, and no save may be
            # written from a game that has just visited mod script UI.
            # The MCM budget leaves room for the visits that follow (a PASS needs both), the menu
            # close and the tail; without a useful MCM budget the phase is skipped.
            mcm_extra = native_step_cost_s("visits") + native_step_cost_s("menu_close")
            if budget_skip("mcm_min", extra=mcm_extra):
                res["mcm_skipped"] = {"status": "UNVERIFIED", "reason": NATIVE_SESSION_BUDGET}
            else:
                state["phase"] = "mcm_ui"
                mcm_ui = modops_uiqa.run_ui_checks(
                    ui_sender, native,
                    capture=lambda label: capture_window(
                        state["pid"], run_dir / (label + ".png"),
                        timeout=3, max_width=1600, max_bytes=2_900_000),
                    profile_dir=ctx.profile_dir, health_check=check,
                    judge=judge_frame, phase="mcm",
                    deadline_s=native_budget.deadline_before("visits", "menu_close") - native_budget.clock(),
                    **smoke_ui_flags)
                res["ui_qa"] = modops_uiqa.merge_ui_results(res["ui_qa"], mcm_ui)
                if "CLOSE_UNVERIFIED" in mcm_ui.get("reason", ""):
                    if check():
                        return
                    finish("UI_MENU_CLOSE_UNVERIFIED")
                    return
        # Every native step that the gate below depends on has run: now the verdicts.
        settle_pending_vision()
        if visual_checks and res["status"] == "PASS":
            # Only the action-specific, explicitly recorded native absence
            # exceptions are acceptable; an image/model UNVERIFIED is never PASS.
            # S1: only the third_person shot gates; other camera verdicts are report-only warnings.
            _blockers, camera_warnings = modops_uiqa.camera_gate(res.get("camera_qa"))
            if camera_warnings:
                res["camera_warnings"] = camera_warnings
                print("[world] WARNING: report-only camera verdicts: "
                      + ", ".join(f"{w['group']}={w['status']}" for w in camera_warnings))
            smoke_report_only = []
            for item in ((res.get("main_menu_qa") or {}).get("report_only") or []):
                smoke_report_only.append({"name": "main_menu." + str(item.get("part")),
                                          "status": item.get("status"), "reason": item.get("reason")})
            smoke_report_only += list((res.get("ui_qa") or {}).get("report_only") or [])
            smoke_report_only = [w for w in smoke_report_only if w.get("status") != "PASS"]
            if smoke and smoke_report_only:
                res["smoke_ui_report_only"] = smoke_report_only
                print("[world] WARNING: report-only smoke UI verdicts: "
                      + ", ".join(f"{w['name']}={w['status']}" for w in smoke_report_only))
            visual = [res.get("main_menu_qa"), (res.get("camera_qa") or {}).get(
                modops_uiqa.CAMERA_GATING_GROUP), res.get("ui_qa")]
            extra = res.get("extra_actions") or {}
            ui_ok = (res.get("ui_qa") or {}).get("status") in ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS")
            if (not visual or any((r or {}).get("status") != "PASS" for r in visual[:-1])
                    or not ui_ok or (res.get("ui_qa") or {}).get("phase") == "menus"
                    or extra.get("status") not in ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS")):
                finish("VISUAL_OR_ACTION_QA_UNVERIFIED", status="UNVERIFIED")
            if res["status"] == "PASS" and not smoke:
                gate_reason = combat_qa.world_gate(res)
                if gate_reason:
                    finish(gate_reason, status="UNVERIFIED")
        if visits_due(visual_checks, smoke, screenshots, res["status"]):
            # In-world visits for the done report: Whiterun, then one dungeon (modops_visits). They run
            # after the visual and combat gates, so a failed gate is never masked and costs no loads.
            state["phase"] = "visits"
            sky_ok = evidence["skylink"]["enabled"] and evidence["skylink"]["plugin_loaded"]

            def visit_recover():
                if focus is None:
                    return False
                back = focus.wait(check=check, limit_s=FOCUS_RETURN_S, stamp=since_launch, phase="visits")
                return back.get("back") is True and not back.get("failure")

            def visit_crash():
                found = st.latest_crash(ctx, after=baseline_mtime)
                return found["log"] if found else None

            import modops_skylink
            if run_visits_stage(
                    res, evidence, sky_ok=sky_ok, sender=sender, capture=shot, wait=wait,
                    sample=lambda: modops_skylink.world_state(state["pid"], timeout=SKYLINK_TIMEOUT),
                    native_sample=lambda: native_world_sample(native),
                    alive=lambda: state["pid"] in st.skyrim_pids(),
                    crash_probe=visit_crash,
                    finish=finish, mark=mark, since_launch=since_launch,
                    latest_crash=lambda: st.latest_crash(ctx, after=baseline_mtime),
                    recover_focus=visit_recover,
                    visit_fits=(None if native_budget is None else
                                lambda _spec: native_budget.fits("visit"))):
                if native_budget is not None and native_budget.skipped:
                    evidence["native_session_budget"] = list(native_budget.skipped)
                # A budget skip is not a visit failure: an unverified restore still names itself,
                # exactly as after the walk, save-check and MCM skips.
                visits_failed = res.get("reason") != NATIVE_SESSION_BUDGET
                return
        # Full native restore after the save-check and the MCM pages (T22).
        try:
            restored = native.restore(alive=lambda: state["pid"] in st.skyrim_pids())
        except (NativeQAError, OSError, ValueError) as exc:
            restored = {"status": "UNVERIFIED", "error": str(exc)}
        res["qa_player_restore"] = restored
        native_restored = True
        if restored["status"] != "VERIFIED":
            if check():
                return
            finish("QA_PLAYER_RESTORE_UNVERIFIED", status="UNVERIFIED")
            return
        require_desktop_lease("worldqa_complete")
    except DesktopLeaseError as exc:
        finish("DESKTOP_LEASE_LOST", error=str(exc))
    except DRIVER_ERRORS as exc:
        finish("QA_DRIVER_UNVERIFIED", error=f"{type(exc).__name__}: {exc}",
               crash=st.latest_crash(ctx, after=baseline_mtime))
    finally:
        if native is not None:
            if native_prepared and not native_restored:
                try:
                    restored = native.restore(alive=lambda: state["pid"] in st.skyrim_pids())
                except (NativeQAError, DesktopLeaseError, OSError, ValueError) as exc:
                    restored = {"status": "UNVERIFIED", "error": str(exc)}
                res["qa_player_restore"] = restored
            if isinstance(getattr(native, "receipts", None), list):
                evidence["qa_native_control"] = list(native.receipts)
            if (native_prepared and res["qa_player_restore"]["status"] == "UNVERIFIED" and res["status"] != "CRASH"
                    and res["reason"] not in ("IN_GAME_MESSAGE_BOX", "DESKTOP_LEASE_LOST")
                    and not visits_failed):
                # The restore result is secondary evidence once an earlier gate named a failure
                # (L1 r15: COMBAT_QUIET_NOT_VERIFIED was masked); it only names a run that had none.
                if res["status"] != "PASS" and res["reason"] not in (None, NATIVE_SESSION_BUDGET):
                    res["secondary_reasons"] = [*res.get("secondary_reasons", []), "QA_PLAYER_RESTORE_UNVERIFIED"]
                else:
                    finish("QA_PLAYER_RESTORE_UNVERIFIED", status="UNVERIFIED")
        try:
            settle_pending_vision()  # early exit: after the restore, still bounded by the deadline
        except Exception as exc:  # evidence only; the run already has a non-PASS reason
            evidence["vision_settle_error"] = f"{type(exc).__name__}: {exc}"
        try:
            vram.stop()
        except Exception:
            pass
        evidence["focus_incidents"] = list(focus.events) if focus is not None else []
        if advisor is not None:
            advisor.stop()  # no frames and no input from here on
        if state["watch"]:
            evidence["papyrus"] = state["watch"].evidence()
        if "coc_on_load" in evidence:
            evidence["coc_on_load"]["log_tail"] = coc_log_tail(ctx, state["launched"])
            evidence["coc_on_load"]["qa_events"] = qa_coc_events(ctx, state["launched"])
            evidence["coc_on_load"]["input_trace"] = qa_input_trace(ctx, state["launched"])
        try:
            try:
                if owned_game is not None:
                    owned_game.stop()
                elif mo2 is not None and not managed:
                    st.stop_owned_skyrim(original_pids)
                if native is not None:
                    errors = native.cleanup()
                    if errors:
                        evidence["native_cleanup_errors"] = errors
                        if res["status"] != "CRASH":
                            finish("QA_NATIVE_CLEANUP_UNVERIFIED", status="UNVERIFIED")
            except DRIVER_ERRORS as exc:
                evidence["cleanup_error"] = f"stop_owned_skyrim: {type(exc).__name__}: {exc}"
            finally:
                if owned_game is not None:
                    owned_game.close()
                if mo2 is not None and mo2.poll() is None:
                    mo2.terminate()
                    try:
                        mo2.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        mo2.kill()
            # taskkill /T returns before the launched PID disappears from
            # tasklist. Wait boundedly AFTER mo2.wait; it is never a late PID.
            # Standalone world QA retains its original PID sampling behavior.
            if mo2 is not None and (managed or getattr(ctx, "_go_launch_budget", None) is not None):
                try:
                    closure_options = {"managed": True} if managed else {}
                    closure = await_go_skyrim_close(
                        ctx, st, original_pids, launched_pid=state["pid"], **closure_options)
                    res["game_closed"] = closure["game_closed"]
                    evidence["cleanup_wait"] = {
                        "polls": closure["polls"],
                        "seconds": closure["wait_seconds"]}
                    if closure["late_game_pids"]:
                        evidence["late_game_pids"] = closure["late_game_pids"]
                    for error in closure["errors"]:
                        evidence.setdefault("cleanup_error", error)
                    if not closure["game_closed"]:
                        if managed:
                            evidence["recovery_required_pids"] = closure["remaining_pids"]
                            if res["status"] != "CRASH":
                                finish("QA_CLEANUP_UNVERIFIED")
                        evidence.setdefault(
                            "cleanup_error", "Skyrim still running: " +
                            repr(closure["remaining_pids"]))
                except DRIVER_ERRORS as exc:
                    res["game_closed"] = False
                    evidence.setdefault("cleanup_error", "game closure unverified: " +
                                        type(exc).__name__)
        finally:
            if advisor is not None:
                advisor.join(ADVISOR_JOIN)
                res["advisor"] = advisor.evidence()
        _apply_log_gates(ctx, res, state["launched"], finish)


def live_world_probe(ctx, *, walk_seconds=WALK_SECONDS, idle_seconds=IDLE_SECONDS,
                     screenshots=True, review=False, advisor_client=None, holder=None,
                     save_check=False, visual_checks=False, l3=False, c1=False):
    """One QA launch: main menu -> disposable Riverwood -> walk -> idle -> stop.

    The world is entered by the QA mod COC On Load (ensure_qa_mod), enabled in modlist.txt for this
    launch only; nothing is typed, so the run waits for the world even when Skyrim is not foreground
    (the walk is skipped and the run ends UNVERIFIED NOT_FOREGROUND). modlist.txt, plugins.txt and the
    inis are restored on every path. Returns a dict with status (PASS | CRASH | UNVERIFIED), reason,
    stage, cell, evidence, screenshots, the crash-to-mod mapping and, with review=True, the System One
    live advisor's evidence under "advisor" (advisory only, see LiveAdvisor; needs screenshots=True;
    advisor_client replaces the studio client). Only save_check=True writes and reloads the fixed
    QA-named save; otherwise no saves are loaded. Engine autosaves are switched off
    for the launch. A stale
    override from a killed run is restored first, but a running ModOrganizer.exe ends the call before
    anything is touched (UNVERIFIED MO2_ALREADY_RUNNING, setup stage). A QA plugin that is not pinned,
    fails its SHA256 or SKSE header check is reported as QA_TOOL_REFUSED (setup stage, nothing launched);
    a failed override
    write is rolled back and reported as QA_DRIVER_UNVERIFIED; a failed restore (RestoreFailed or any
    OSError on exit) propagates."""
    if getattr(ctx, "play", False) or getattr(ctx, "command", None) == "play":
        return dict(_base_result(), reason="QA_ONLY_VERIFY", stage="setup")
    try:
        cycles, skip_menus = diagnostic_knobs(ctx)
    except ValueError as exc:
        return dict(_base_result(), reason="QA_DIAGNOSTIC_SETTING_INVALID", stage="setup", error=str(exc))
    diagnostic = cycles != 1 or skip_menus
    if diagnostic:
        print(f"[world] DIAGNOSTIC run: save_check_cycles={cycles} skip_ui_menus={skip_menus}")
    st = _stability()
    profile = Path(ctx.profile_dir)
    run_dir = profile / "modops-worldqa" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    res = _base_result()
    if save_check:
        res["save_check"] = {
            "status": "UNVERIFIED", "reason": "WORLD_QA_NOT_YET_PASS",
            "save_path": None, "size": 0, "timings": {},
            "screenshot_after_load": None}
    if holder is not None:
        holder["res"] = res  # the dict the run fills: still there when the run raises
    res["evidence_dir"] = str(run_dir)
    # Before any profile file is touched: a running MO2 hands the launch to its primary instance, which
    # keeps its own in-memory profile (the QA modlist is never read) and would rewrite the lists.
    try:
        mo2_busy = mo2_running()
    except DRIVER_ERRORS as exc:
        res.update(reason="QA_DRIVER_UNVERIFIED", stage="setup", error=f"{type(exc).__name__}: {exc}")
        return res
    if mo2_busy:
        res.update(reason="MO2_ALREADY_RUNNING", stage="setup",
                   error="ModOrganizer.exe is already running; close MO2 and run go again. Nothing was modified.")
        return res
    restore_stale_overrides(profile)
    # Fail closed if a temporary QA override cannot be restored byte-for-byte.
    # Capture AFTER stale-sidecar recovery, before any new QA-only edit.
    original_profile = {
        name: (profile / name).read_bytes() if (profile / name).is_file() else None
        for name in PROFILE_INIS + PROFILE_LISTS}
    warning = skylink_profile_warning(ctx)  # before QaModList: reads the owner's own modlist.txt
    if warning:
        res["evidence"]["skylink_profile_warning"] = warning
    try:
        with contextlib.ExitStack() as stack:
            try:
                for name, settings in ini_overrides().items():
                    stack.enter_context(ProfileIni(profile / name, settings))
                res["evidence"]["coc_on_load"] = ensure_qa_mod(ctx)
                # Never raises: a refused SkyLink is recorded and the launch goes on without it.
                sky_qa = ensure_skylink_qa(ctx)
                res["evidence"]["skylink_qa"] = sky_qa
                sky_on = sky_qa["status"] == "enabled"
                qa_mods = [SKYLINK_MOD, COC_MOD] if sky_on else [COC_MOD]
                stack.enter_context(ProfileFile(profile / "plugins.txt"))
                # Disable legacy CocOnLoad even if left enabled by an interrupted run.
                # A refused SkyLink is also force-disabled for the VERIFY launch.
                disabled_qa = (LEGACY_COC_MOD,) if sky_on else (LEGACY_COC_MOD, SKYLINK_MOD)
                stack.enter_context(QaModList(profile / "modlist.txt", qa_mods,
                                              disable=disabled_qa))
            except RestoreFailed:
                raise
            except QaToolError as exc:
                res.update(reason="QA_TOOL_REFUSED", stage="setup", error=str(exc))
            except DRIVER_ERRORS as exc:
                res.update(reason="QA_DRIVER_UNVERIFIED", stage="setup", error=f"{type(exc).__name__}: {exc}")
            else:
                try:
                    history = _qa_history_snapshot(ctx) if save_check else None
                except OSError as exc:
                    res.update(reason="QA_SAVE_HISTORY_UNVERIFIED", stage="setup", error=str(exc))
                    return res
                observed_history = {}
                launch_before_run = time.time()  # before _run can start Skyrim
                _run(ctx, st, res, walk_seconds=walk_seconds, idle_seconds=idle_seconds,
                     screenshots=screenshots, run_dir=run_dir,
                     advisor=LiveAdvisor(advisor_client) if review and screenshots else None,
                     save_check=save_check, history_checkpoint=observed_history if save_check else None,
                     visual_checks=visual_checks, save_check_cycles=cycles, skip_ui_menus=skip_menus, l3=l3, c1=c1)
                if history is not None:
                    command = (res.get("save_check_history_command")
                               or res.get("save_check", {}).get("commands", {}).get("save") or {})
                    try:
                        res["evidence"]["save_history"] = _restore_qa_history(
                            history, observed_history, game_closed=res["game_closed"],
                            save_command=command, run_dir=run_dir)
                    except (DesktopLeaseError, OSError) as exc:
                        res["evidence"]["save_history"] = {"status": "UNVERIFIED", "error": str(exc)}
                        if res["status"] == "PASS":
                            res.update(status="UNVERIFIED", reason="QA_SAVE_HISTORY_UNVERIFIED", verified=False)
                if diagnostic:
                    # Applied after every check so the evidence is complete; a diagnostic
                    # run is never a PASS. A crash or an earlier failure keeps its reason.
                    res["diagnostic"] = {"save_check_cycles": cycles, "skip_ui_menus": skip_menus,
                                         "original_status": res.get("status"),
                                         "original_reason": res.get("reason")}
                    if res.get("status") == "PASS":
                        res.update(status="UNVERIFIED", reason="DIAGNOSTIC_RUN", verified=False)
                res["crash"] = crash_mod_report(ctx, res.get("crash"))
                if res.get("status") == "CRASH":
                    import modops_autodebug
                    start = res.get("evidence", {}).get("launched_at")
                    launch_epoch = (dt.datetime.fromisoformat(start).timestamp()
                                    if start else launch_before_run)
                    res["triage"] = modops_autodebug.collect(
                        ctx, launch_epoch, crash_mapping=res.get("crash"))
                    res["probable_mod"] = res["triage"]["probable_mod"]
    finally:
        # ExitStack has restored every QA-only INI/list override, or raised.
        # Never certify a PASS from a partially restored profile.
        try:
            res["profile_restored"] = all(
                ((profile / name).read_bytes() if (profile / name).is_file() else None) == original
                and not any(_sidecars(profile / name)[i].exists() for i in (0, 1))
                for name, original in original_profile.items())
        except OSError as exc:
            res["profile_restored"] = False
            res["evidence"]["restore_verification_error"] = str(exc)
        res["crash"] = crash_mod_report(ctx, res.get("crash"))
    return res


def attempt_chain(result):
    """'coc_on_load: WORLD_TIMEOUT' for go output."""
    return ", ".join(f"{a['mode']}: {a['reason']}" for a in result.get("attempts", []))


def crash_message(world):
    """One line for go when the status is CRASH: reason, the DLLs named by an error dialog, and the
    probable mod (marked when it comes from a stack-scan frame, a weaker clue than a probable frame)."""
    mapping = (world.get("crash") or {}).get("mapping") or {}
    mod = mapping.get("probable_mod") or world.get("probable_mod")
    culprit = "unknown" if not mod or mod == "unknown" else mod + (" (stack-scan frame)" if mapping.get("stack_source") == "S" else "")
    parts = [f"in-world QA crashed ({world['reason']})"]
    if world.get("dlls"):
        parts.append("error dialog names " + ", ".join(world["dlls"]))
    if world.get("dialog_text"):
        parts.append("dialog text: " + str(world["dialog_text"]).replace("\n", " | ")[:300])
    parts.append(f"probable mod: {culprit}")
    return "; ".join(parts) + "; see modops-world.json and modops-worldqa/"


def prune_runs(profile_dir, keep):
    """Delete all but the newest `keep` <profile>/modops-worldqa/<YYYYMMDD-HHMMSS> run folders and the
    newest PASS run."""
    import modops_lean
    victims, _kept = modops_lean.qa_run_victims(Path(profile_dir) / "modops-worldqa", keep)
    for old in victims:
        shutil.rmtree(old, ignore_errors=True)
    return [p.name for p in victims]


def world_qa(ctx, **kwargs):
    """live_world_probe once (kwargs go to it). Saves are backed up before the launch. Keeps the newest
    KEEP_BACKUPS run folders. Writes the one result file <profile>/modops-world.json, also when the probe
    raises (then with "aborted": the exception) before the exception propagates. There is never a second
    game launch: at most one guarded console COC rescue is allowed inside the existing launch."""
    import modops
    prune_runs(ctx.profile_dir, modops.KEEP_BACKUPS)
    attempts, aborted, res = [], None, None
    probe = {}  # live_world_probe stores its result here before the run, so a raise keeps the evidence
    try:
        modops.game_save_backup(ctx)
        res = live_world_probe(ctx, holder=probe, **kwargs)
        attempts.append({"mode": COC_TOOL, "status": res["status"], "reason": res["reason"],
                         "evidence": res["evidence"]})
    except BaseException as exc:
        aborted = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        out = res if res is not None else (probe["res"] if "res" in probe else _base_result())
        out["attempts"] = attempts
        if aborted:
            # A run that had already passed is not verified once the restore or a later step aborted.
            out["run_status"] = out["status"]
            out["status"] = "UNVERIFIED"
            out["aborted"] = aborted
        try:
            path = Path(ctx.profile_dir) / "modops-world.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="\n") as f:
                json.dump(out, f, indent=1, ensure_ascii=False, default=str)
                f.write("\n")
            # Preserve an identical run-scoped snapshot. The profile-level
            # report is overwritten on the next run; screenshots alone cannot
            # reconstruct the final save-check reason or close-proof evidence.
            run_ref = out.get("evidence_dir")
            if run_ref:
                run_dir = Path(run_ref)
                expected_root = Path(ctx.profile_dir) / "modops-worldqa"
                if (run_dir.parent.resolve() != expected_root.resolve() or
                        not re.fullmatch(r"\d{8}-\d{6}", run_dir.name) or
                        run_dir.is_symlink()):
                    raise OSError("untrusted world-QA run report directory")
                run_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, run_dir / "modops-world.json")
        except OSError:
            if not aborted:
                raise  # the original exception outranks a failed report write
    return out
