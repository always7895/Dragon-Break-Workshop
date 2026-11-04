"""Downloads-only autopilot: guarded fresh runs and read-only existing-run status.

Run/target leases, formal-save protection and non-owned metadata observations guard
stage/write/closure boundaries. Terminal reports bind verified closure and release.
There is no resume, claim recovery or interrupted-install probe. These helpers
never enable autonomy. Evidence reads use the bound file list; work is disposable.
"""
from __future__ import annotations

import base64
import contextlib
import copy
import csv
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import types
import urllib.parse

api = _modops_api
CATEGORY = "autopilot.downloads"
MAX_ARCHIVES = 200
MAX_ANSWER = 1 << 20
# Closed expected S2 exclusions for this primitive, not classifier EXCLUDABLE.
GATE_EXCLUSIONS = frozenset({"NOT_PERFORMED", "THREAT", "CODE_CONTENT", "CODE_REVIEW_REQUIRED", "FOMOD_SCRIPT",
                            "NESTED_ARCHIVE", "BA2_UNINSPECTABLE", "XML_LOCATION", "EXTENSION_NOT_ALLOWED",
                            "BSA_UNINSPECTABLE", "FOMOD_AMBIGUOUS", "FOMOD_DESTINATION", "DISGUISED_ARCHIVE",
                            "ARCHIVE_TYPE", "INSTALL_ARCHIVE_INVALID", "INSTALL_ARCHIVE_UNSAFE", "INSTALL_ARCHIVE_LIMIT",
                            "INSTALL_FOMOD_INVALID"})


def canonical(value):
    return api.toolkit_sibling("autonomy")._canonical(value)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Stop(Exception):
    def __init__(self, code, terminal="HARD_STOP", exit_code=1, *, details=None):
        super().__init__(code)
        self.code, self.terminal, self.exit_code = code, terminal, exit_code
        self.details = details
        self.evidence = None  # S5a-0b: a listed evidence file the failing stage already wrote (the runtime refusal document)


def supported_machine_preflight(*, game_root=None, previous=None, check=lambda: None):
    """S1b read-only admission document, separate from the legacy downloads journal.

    Returns QUALIFIED, NOT_QUALIFIED, UNKNOWN or HARD_STOP without creating a run.
    Retain the whole document; require QUALIFIED only at observed-launch entry.
    no result grants consent, rights, provisioning or runtime acceptance.
    """
    return api.toolkit_sibling("hardware_inventory").capture_supported(
        api, root=game_root, previous=previous, check=check)


def machine_input_stop(preflight, reason):
    inventory = api.toolkit_sibling("hardware_inventory")
    body = {"runtime": {"game": None}, "root_sha256": api.path_digest(preflight.game)}
    value = {"schema": inventory.SCHEMA, "status": "HARD_STOP", "reasons": [reason],
             "binding": body, "binding_sha256": inventory.digest(body), "invalidates": inventory.INVALIDATES[:],
             "runtime_accepted": False, "authorizes_mutation": False,
             "handoff": {"action": "Revalidate machine inputs in a separate new run; no automatic retry."}}
    return Stop("AUTOPILOT_INPUTS_CHANGED", details={"supported_runtime": value})


def machine_tick(preflight, *, final=False):
    """Identity has its own deadline and never calls the formal-save tick."""
    deadline = time.monotonic() + preflight.caps["stage_wall_seconds"]
    def check():
        if time.monotonic() > deadline:
            raise machine_input_stop(preflight, "IDENTITY_DEADLINE")
        if not final:
            try:
                preflight.tick()
            except Stop as exc:
                if exc.code == "CAP_REACHED":
                    raise machine_input_stop(preflight, "IDENTITY_DEADLINE") from exc
                raise
    return check


def check_supported_machine(preflight, *, final=False):
    """Cheap file-identity observation; a full capture is required at stage entry."""
    if not hasattr(preflight, "supported_machine"):
        return  # legacy non-owned compositions have no S1b binding
    if getattr(preflight, "supported_stat", None) is None and preflight.supported_machine["status"] == "UNKNOWN":
        return  # no comparison was bound; UNKNOWN still refuses at the full launch gate
    inventory = api.toolkit_sibling("hardware_inventory")
    check = machine_tick(preflight, final=final)
    try:
        current = inventory.stat_identity(preflight.game, check)
        check()
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise machine_input_stop(preflight, "MACHINE_STAT_UNREADABLE") from exc
    if current != getattr(preflight, "supported_stat", None):
        raise machine_input_stop(preflight, "GAME_STAT_IDENTITY_DRIFT")


def observe_supported_machine(preflight, previous=None, *, final=False):
    """Bind observations for every flow; qualification alone never blocks non-launch work."""
    inventory = api.toolkit_sibling("hardware_inventory")
    check = machine_tick(preflight, final=final)
    before = None
    try:
        before = inventory.stat_identity(preflight.game, check)
        value = supported_machine_preflight(game_root=preflight.game, previous=previous, check=check)
        after = inventory.stat_identity(preflight.game, check)
        check()
        if before != after:
            raise machine_input_stop(preflight, "GAME_CHANGED_DURING_CAPTURE")
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        body = {"runtime": {"game": None}, "root_sha256": api.path_digest(preflight.game), "cause": type(exc).__name__}
        value = {"schema": inventory.SCHEMA, "status": "UNKNOWN", "reasons": ["MACHINE_INPUT_UNREADABLE"],
                 "binding": body, "binding_sha256": inventory.digest(body),
                 "invalidates": inventory.INVALIDATES[:], "runtime_accepted": False, "authorizes_mutation": False,
                 "handoff": {"action": "Resolve the unreadable runtime input, then start a separate new run."}}
        after = before
    if not inventory.valid_binding(value):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    if (value["status"] == "HARD_STOP" or previous is not None
            and (not inventory.valid_binding(previous) or value["binding_sha256"] != previous["binding_sha256"])):
        value = copy.deepcopy(value)
        value["invalidates"] = inventory.INVALIDATES[:]
        raise Stop("AUTOPILOT_INPUTS_CHANGED", details={"supported_runtime": value})
    preflight.supported_stat = after
    return value


def require_supported_machine(preflight):
    """Observed-launch prerequisite only; never substitutes for consent or native safety."""
    inventory = api.toolkit_sibling("hardware_inventory")
    value = observe_supported_machine(preflight, getattr(preflight, "supported_machine", None))
    if value["status"] == "QUALIFIED":
        game = value["binding"]["runtime"]["game"]
        if (game.get("runtime") == preflight.inputs["runtime"]
                and game.get("install_root_sha256") == api.path_digest(preflight.game)):
            return value
        value = copy.deepcopy(value)
        value.update(status="NOT_QUALIFIED", reasons=["REQUESTED_GAME_IDENTITY_MISMATCH"], invalidates=inventory.INVALIDATES[:],
                     handoff={"expected_runtime": preflight.inputs["runtime"], "expected_root_sha256": api.path_digest(preflight.game),
                              "observed_runtime": game.get("runtime"), "observed_root_sha256": game.get("install_root_sha256"),
                              "action": "Use the qualified game identity in a separate new run; no automatic update or downgrade."})
    raise Stop("TOOL_MISSING", "TOOL_MISSING", 3, details={"supported_runtime": value})


# ---------------------------------------------------------------- S5a-0a shared helpers (read-only, enable nothing)
# Used by the later observed-launch slices. Budget constants: RUNTIME_STAGE_MIN is the sum of its parts
# (pins 60 + producer 1800 + settle 15 + forced 7 + formal verify 120 + evidence import 60 + restore wait 300 + restore 300 +
# manifest import 120 + margin 18).
RUNTIME_STAGE_MIN = 2800
PREAUDIT_SECONDS = 600
PRODUCER_TIMEOUT = 1800
PIN_DEADLINE = 60
RESTORE_BUDGET = 300
MARKER_UNLINK_TRIES = 5  # D5: the final unlink of the marker retries a sharing violation (a reader that has the file open) this often, MARKER_UNLINK_PAUSE seconds apart
MARKER_UNLINK_PAUSE = 0.2
MARKER_SHARING_VIOLATION = 32  # ERROR_SHARING_VIOLATION
# MO2 helper processes that count as "present" next to api.GUARDED_TOOLS; additions from the QS2 measurement go into CENSUS_EXTRA as data.
# S5a-3m: none of these four ran in J1 during QS2 run-5. The list stays a census superset (it fails closed: an extra name only ever makes the census report a process).
MO2_HELPER_NAMES = ("usvfs_proxy_x64.exe", "usvfs_proxy_x86.exe", "nxmhandler.exe", "lootcli.exe")
CENSUS_EXTRA = ()
CENSUS_MAX_PROCESSES = 32768


def marker_unlink_sleep(seconds):
    time.sleep(seconds)  # a seam of the tests


def toolhelp_processes():
    """(complete, [(image name, pid)]) from one Toolhelp process snapshot, name only (tests replace this function). An enumeration that
    cannot start, passes the fixed limit or does not end with ERROR_NO_MORE_FILES is incomplete."""
    if os.name != "nt":
        return False, []
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wintypes.DWORD), ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("exe", wintypes.WCHAR * 260)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.argtypes, k32.CreateToolhelp32Snapshot.restype = [wintypes.DWORD, wintypes.DWORD], wintypes.HANDLE
    for function in (k32.Process32FirstW, k32.Process32NextW):
        function.argtypes, function.restype = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)], wintypes.BOOL
    k32.CloseHandle.argtypes, k32.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    handle = k32.CreateToolhelp32Snapshot(2, 0)
    if handle in (None, ctypes.c_void_p(-1).value):
        return False, []
    found, entry = [], ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    try:
        ok = k32.Process32FirstW(handle, ctypes.byref(entry))
        while ok:
            if len(found) >= CENSUS_MAX_PROCESSES:
                return False, found
            found.append((entry.exe, int(entry.pid)))
            ok = k32.Process32NextW(handle, ctypes.byref(entry))
        return ctypes.get_last_error() == 18, found  # ERROR_NO_MORE_FILES
    finally:
        k32.CloseHandle(handle)


def process_image_path(pid):
    """The full image path of one process, or None (diagnostics only; tests replace this function)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        buffer, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        return buffer.value if k32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)) else None
    finally:
        k32.CloseHandle(handle)


def guarded_census(*, processes=None, image_path=None):
    """{complete, matches:[{name, pid}], paths:{pid: path or None}}: the processes whose NAME matches a guarded tool or an MO2 helper. The
    verdict is by name alone; an incomplete enumeration must be treated as present by the caller (census_present). Image paths are queried
    for the matching PIDs only, as diagnostics: a failed query never changes the verdict."""
    try:
        complete, listing = (processes or toolhelp_processes)()
    except Exception:
        return {"complete": False, "matches": [], "paths": {}}
    patterns = [p.casefold() for p in (*api.GUARDED_TOOLS, *MO2_HELPER_NAMES, *CENSUS_EXTRA)]
    matches = [{"name": name, "pid": pid} for name, pid in listing
               if isinstance(name, str) and any(api.fnmatch.fnmatchcase(name.casefold(), p) for p in patterns)]
    paths = {}
    for m in matches:
        try:
            paths[m["pid"]] = (image_path or process_image_path)(m["pid"])
        except Exception:
            paths[m["pid"]] = None
    return {"complete": complete is True, "matches": matches, "paths": paths}


def census_present(census):
    """True when a guarded process may be running: any match, or an enumeration that did not complete."""
    return census.get("complete") is not True or bool(census.get("matches"))


def steam_facts():
    """The raw facts of 'Steam is alive', Python ctypes and winreg, no child process (tests replace this function)."""
    import ctypes
    import winreg
    from ctypes import wintypes
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as key:
        pid = int(winreg.QueryValueEx(key, "pid")[0])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        steam_exe = str(winreg.QueryValueEx(key, "SteamExe")[0])
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    k32.WaitForSingleObject.argtypes, k32.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    if pid == 0:
        return {"pid": 0}
    handle = k32.OpenProcess(0x1000 | 0x100000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    if not handle:
        return {"pid": pid, "alive": False}
    try:
        alive = k32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: the process has not ended
        buffer, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        image = buffer.value if k32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)) else None
    finally:
        k32.CloseHandle(handle)
    theirs, mine = wintypes.DWORD(), wintypes.DWORD()
    ok = k32.ProcessIdToSessionId(pid, ctypes.byref(theirs)) and k32.ProcessIdToSessionId(os.getpid(), ctypes.byref(mine))
    return {"pid": pid, "alive": alive, "image": image, "steam_exe": steam_exe, "same_session": bool(ok) and theirs.value == mine.value}


def steam_alive(facts=None):
    """True only when the registered Steam process is alive, is the registered steam.exe and runs in this session. Any error means 'not alive'."""
    try:
        f = (facts or steam_facts)()
        if not isinstance(f, dict) or type(f.get("pid")) is not int or f["pid"] == 0 or f.get("alive") is not True or f.get("same_session") is not True:
            return False
        image, exe = f.get("image"), f.get("steam_exe")
        if not isinstance(image, str) or not isinstance(exe, str) or not image or not exe:
            return False
        norm = lambda text: os.path.normcase(os.path.normpath(text))
        return norm(image) == norm(exe) and os.path.basename(norm(image)) == "steam.exe"
    except Exception:
        return False


# ---------------------------------------------------------------- H2a: an observed launch never reaches a binary that asks for elevation (F-s5a-elevation)
# MO2 2.5.2 answers ERROR_ELEVATION_REQUIRED of a launched binary by a box with no stored answer and, after a human click, by restarting itself elevated (spawn.cpp 719-720, 249, 510):
# a path nothing shows to stay inside the job. So the game folder's two launched binaries are judged before the marker, read-only and without a child process (the PowerShell producer
# is not changed: this runs before it starts). A finding is a string "<binary>:<kind>" (or "environment:COMPAT_LAYER"); an empty list is "no request". Anything that cannot be
# judged is a finding (UNREADABLE, MISSING, NOT_PLAIN), never a pass.
ELEVATION_BINARIES = ("skse64_loader.exe", "SkyrimSE.exe")  # what P15 binds (the SKSE entry of ModOrganizer.ini) and what the loader starts
ELEVATION_PE_LIMIT = 512 << 20  # bytes of one binary
ELEVATION_LAYERS_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
ELEVATION_LAYER_VALUES = 65536  # values of one Layers key; more is UNREADABLE
ELEVATION_LAYER_RE = re.compile(r"(?<![A-Za-z0-9_])(?:RUNASADMIN|RUNASHIGHEST)(?![A-Za-z0-9_])", re.IGNORECASE)  # `~ RUNASADMIN`, `$ WIN7RTM RUNASADMIN`, `~RUNASADMIN`
ELEVATION_LEVELS = {"requireadministrator": "requireAdministrator", "highestavailable": "highestAvailable"}  # requestedExecutionLevel values that ask for elevation (compared case-insensitively)
ELEVATION_NO_REQUEST = frozenset({"asinvoker"})  # the one value that does not; any other value cannot be judged
ELEVATION_MANIFEST_ENTRIES = 100000  # entries of the game folder listed for an external manifest; more is UNREADABLE
ELEVATION_VIEWS = (("HKCU", 64), ("HKCU", 32), ("HKLM", 64), ("HKLM", 32))


def compat_layer_values(hive, view):
    """[(value name, data)] of the AppCompatFlags\\Layers key of `hive` ("HKCU" or "HKLM") in the 64-bit or 32-bit registry `view` (read-only; tests replace this function). Raises
    FileNotFoundError when the key does not exist; any other error means the key cannot be judged."""
    import winreg
    root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive]
    access = winreg.KEY_READ | {64: winreg.KEY_WOW64_64KEY, 32: winreg.KEY_WOW64_32KEY}[view]
    with winreg.OpenKey(root, ELEVATION_LAYERS_KEY, 0, access) as key:
        count = winreg.QueryInfoKey(key)[1]
        if count > ELEVATION_LAYER_VALUES:
            raise OSError("too many compatibility layer values")
        return [winreg.EnumValue(key, index)[:2] for index in range(count)]


def launch_environment(overrides):
    """The environment the producer inherits: this process's variables with the plan's overrides applied (None removes a variable), names upper-cased as NativeSession builds its block."""
    env = {str(key).upper(): value for key, value in os.environ.items()}
    for name, value in dict(overrides).items():
        if value is None:
            env.pop(str(name).upper(), None)
        else:
            env[str(name).upper()] = value
    return env


def _plain_binary(path):
    """The bytes of a plain, single-link regular file of at most ELEVATION_PE_LIMIT bytes whose identity and size did not change while it was read (ValueError otherwise; OSError
    from the file system). It reads the file's own size, never the limit, so a 70 MB binary costs 70 MB."""
    long = api.win_long(path)
    before = os.lstat(long)
    if api._acq_is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > ELEVATION_PE_LIMIT:
        raise ValueError("not a plain single-link file within its size limit")
    with open(long, "rb") as fh:
        opened = os.fstat(fh.fileno())  # the handle that is read, not the name that was looked at
        if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size) or not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
            raise ValueError("the opened file is not the file that was looked at")
        data = fh.read(before.st_size + 1)
    after = os.lstat(long)
    if len(data) != before.st_size or (before.st_dev, before.st_ino, before.st_size) != (after.st_dev, after.st_ino, after.st_size):
        raise ValueError("the file changed while it was read")
    return data


def _layer_path(text):
    text = str(text)
    return os.path.normcase(os.path.normpath(text[4:] if text.startswith("\\\\?\\") else text))


def _external_manifests(game):
    """{binary: entry name} of the entries of the game folder, of any type, whose name casefolds to `<binary>.manifest` (an external manifest is used when none is embedded, and
    always under PreferExternalManifest: its presence alone refuses). One bounded listing; OSError when it cannot be made or passes the bound."""
    wanted = {name.casefold() + ".manifest": name for name in ELEVATION_BINARIES}
    found = {}
    with os.scandir(api.win_long(game)) as it:
        for count, entry in enumerate(it, 1):
            if count > ELEVATION_MANIFEST_ENTRIES:
                raise OSError("too many entries in the game folder")
            if entry.name.casefold() in wanted:
                found[wanted[entry.name.casefold()]] = entry.name
    return found


def elevation_requests(game_dir, environ):
    """The reasons the launched binaries of the game folder `game_dir` (skse64_loader.exe and SkyrimSE.exe) would request elevation, as "<binary>:<kind>" strings; [] when none does.
    Sources: a RUNASADMIN (or RUNASHIGHEST) compatibility layer registered for the binary's full path in HKCU or HKLM, 64-bit or 32-bit view (LAYER:<hive><view>); the same token in
    `__COMPAT_LAYER` of `environ` (the launch environment); an application manifest whose requestedExecutionLevel is requireAdministrator or highestAvailable (MANIFEST:<level>). Not
    judged is a finding too: a binary that is missing (MISSING), not a plain file (NOT_PLAIN) or unreadable (UNREADABLE), a manifest or PE image that cannot be read within the bounds
    of PEFile (MANIFEST_UNREADABLE), a registry key that cannot be read (LAYER_UNREADABLE:<hive><view>), a level that is neither of the two lists. Also a request or a finding: a
    `uiAccess` of true (MANIFEST:uiAccess; an unknown value is MANIFEST_UNREADABLE), an external `<binary>.manifest` entry of any type beside a binary (EXTERNAL_MANIFEST), a layer value
    named by the binary's full path or by its file name in any folder, and a folder listing that fails or passes its bound (UNREADABLE for both binaries), except a game folder that is not there when every binary is already MISSING (then the listing adds nothing). Never raises."""
    try:
        return _elevation_requests(Path(game_dir), environ)
    except Exception:  # fail closed: a bug here must refuse the launch, not end the stage
        return ["elevation:CHECK_FAILED"]


def _elevation_requests(game, environ):
    found, paths, missing = [], {name: game / name for name in ELEVATION_BINARIES}, set()
    for name, path in paths.items():
        try:
            data = _plain_binary(path)
        except (FileNotFoundError, NotADirectoryError):
            found.append(f"{name}:MISSING")
            missing.add(name)
            continue
        except ValueError:
            found.append(f"{name}:NOT_PLAIN")
            continue
        except Exception:
            found.append(f"{name}:UNREADABLE")
            continue
        try:
            levels = api.PEFile.manifest_requests(data)
        except Exception:
            found.append(f"{name}:MANIFEST_UNREADABLE")
            continue
        for level, ui_access in levels:
            key = str(level).strip().casefold()
            if key in ELEVATION_LEVELS:
                found.append(f"{name}:MANIFEST:{ELEVATION_LEVELS[key]}")
            elif key not in ELEVATION_NO_REQUEST:
                found.append(f"{name}:MANIFEST_UNREADABLE")
            if ui_access is not None:  # uiAccess="true" makes CreateProcess fail with ERROR_ELEVATION_REQUIRED too
                flag = str(ui_access).strip().casefold()
                if flag in ("true", "1"):
                    found.append(f"{name}:MANIFEST:uiAccess")
                elif flag not in ("false", "0"):
                    found.append(f"{name}:MANIFEST_UNREADABLE")
    try:
        external = _external_manifests(game)
    except (FileNotFoundError, NotADirectoryError):
        external = {}
        if missing != set(paths):  # benign only when there is nothing to launch; a folder that vanished after the binaries were read is an unexamined listing
            found += [f"{name}:UNREADABLE" for name in paths]
    except Exception:
        found += [f"{name}:UNREADABLE" for name in paths]
        external = {}
    found += [f"{name}:EXTERNAL_MANIFEST" for name in paths if name in external]
    wanted = {_layer_path(path): name for name, path in paths.items()}
    by_name = {name.casefold(): name for name in paths}
    for hive, view in ELEVATION_VIEWS:
        tag = f"{hive}{view}"
        try:
            values = compat_layer_values(hive, view)
        except FileNotFoundError:
            continue
        except Exception:
            found += [f"{name}:LAYER_UNREADABLE:{tag}" for name in paths]
            continue
        try:
            for value_name, data in values:
                folded = _layer_path(value_name)
                name = wanted.get(folded) or by_name.get(folded.rsplit("\\", 1)[-1])  # the binary's path, or its file name in any folder (subst, 8.3 folder, another install)
                if name is None:
                    continue
                if not isinstance(data, str):
                    found.append(f"{name}:LAYER_UNREADABLE:{tag}")
                elif ELEVATION_LAYER_RE.search(data):
                    found.append(f"{name}:LAYER:{tag}")
        except Exception:
            found += [f"{name}:LAYER_UNREADABLE:{tag}" for name in paths]
    for key, value in dict(environ).items():
        if str(key).upper() == "__COMPAT_LAYER" and (not isinstance(value, str) or ELEVATION_LAYER_RE.search(value)):
            found.append("environment:COMPAT_LAYER")
    return found


WTS_INFO_LEVEL = 1
WTS_SESSIONSTATE_UNLOCK = 1  # WTSINFOEX_LEVEL1_W.SessionFlags on Windows 10/11; 0 is LOCK and 0xFFFFFFFF is unknown


def wts_info_ex(blob: bytes, session_id: int) -> int:
    """SessionFlags of a WTSINFOEXW answer for this session. x64 layout: Level (DWORD) at 0, 4 bytes of padding, then the
    WTSINFOEX_LEVEL1_W union at 8: SessionId at 8, SessionState (WTS_CONNECTSTATE_CLASS) at 12, SessionFlags at 16. Anything
    shorter than 20 bytes, another level or another session id raises OSError."""
    import struct
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 20:
        raise OSError("short WTS answer")
    level, _pad, wts_session, _state, flags = struct.unpack_from("<IIIII", blob, 0)
    if level != WTS_INFO_LEVEL:
        raise OSError("unexpected WTS level")
    if wts_session != session_id:
        raise OSError("WTS answer is for another session")
    return flags


def session_state():
    """(input desktop reachable, WTS SessionFlags) of this session (tests replace this function): user32.OpenInputDesktop and the
    WTSSessionInfoEx query decoded by wts_info_ex (SessionFlags: 1 unlocked, 0 locked, 0xFFFFFFFF unknown)."""
    if os.name != "nt":
        raise OSError("not Windows")
    import ctypes
    from ctypes import wintypes
    user32, k32, wts = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("wtsapi32", use_last_error=True)
    user32.OpenInputDesktop.argtypes, user32.OpenInputDesktop.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    desktop = user32.OpenInputDesktop(0, False, 0x100)  # DESKTOP_SWITCHDESKTOP: fails while the secure desktop is up
    reachable = bool(desktop)
    if desktop:
        user32.CloseDesktop(desktop)
    k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    session = wintypes.DWORD()
    if not k32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
        raise OSError("no session id")
    wts.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    buffer, length = ctypes.c_void_p(), wintypes.DWORD()
    if not wts.WTSQuerySessionInformationW(None, session.value, 25, ctypes.byref(buffer), ctypes.byref(length)):  # WTSSessionInfoEx
        raise OSError("WTS query failed")
    try:
        if not buffer.value or length.value < 20:
            raise OSError("short WTS answer")
        return reachable, wts_info_ex(ctypes.string_at(buffer, length.value), session.value)
    finally:
        wts.WTSFreeMemory(buffer)


def session_locked(state=None):
    """True when the interactive session is locked or cannot be proven unlocked. Any error counts as locked.

    Unlocked only when the input desktop is reachable (while the session is locked the input desktop is Winlogon's and
    OpenInputDesktop fails for a user process) AND the WTS SessionFlags prove it: WTS_SESSIONSTATE_UNLOCK (1). The flag 0 (lock),
    0xFFFFFFFF (unknown) and every other value count as locked."""
    try:
        reachable, flags = (state or session_state)()
        return not (reachable is True and type(flags) is int and flags == WTS_SESSIONSTATE_UNLOCK)
    except Exception:
        return True


# ---------------------------------------------------------------- The observed launch does not wait for the owner to be away
# Owner decision 2026-10-18: the launch starts right after the install and audit. Neither runtime-prepare nor the producer (Invoke-QaLaunch.ps1) waits for or requires
# a period without keyboard or mouse input, and the producer is not given MODOPS_QA_IDLE_S. What still defers the run: a guarded process, an owner process or a modlist
# change (DG3), Steam not running (DG4) and a locked session (DG4b); input during the observation defers the result (row F6, RUNTIME_OWNER_INTERFERED).


# ---------------------------------------------------------------- S5a-0b: Table P, runtime plan and refusal document (read-only, OFF)
# Only a run that asked for an observed launch (`--observed-launch`, run schema v3) evaluates these rows, and only after the policy and the
# user's consent enabled observed_launch. A run that passes every row (P24) continues into the pipeline and the runtime stages of S5a-4b (see the end of this
# file); nothing here launches anything, writes a marker or a consent, or touches a save.
RUN_SCHEMA_V3 = "modops.autopilot-run.v3"
RUNTIME_PLATFORM = "win32"
OBSERVED_REQUEST = {"observed_launch": True}
RUNTIME_REFUSAL_SCHEMA = "modops.autopilot-runtime-refusal.v1"
RUNTIME_REFUSAL_NAME = "runtime-refusal.json"
# Table P: row -> its fixed refusal code (first match wins, in this order). Codes never carry a suffix; variable text goes to the refusal document.
TABLE_P = {
    "U1": "AUTOPILOT_LAUNCH_RESTORE_PENDING", "P2": "RUNTIME_PLATFORM_UNSUPPORTED", "P3": "RUNTIME_DEDICATED_NOT_CONFIGURED",
    "P4": "RUNTIME_TARGET_NOT_DEDICATED", "P5": "RUNTIME_SETTING_MISSING", "P6": "RUNTIME_TARGET_IS_REAL_INSTANCE",
    "P8": "RUNTIME_DEDICATED_MARKER_INVALID", "P9": "RUNTIME_PORTABLE_UNPROVEN", "P10": "RUNTIME_PROGRAM_CHANGED",
    "P11": "RUNTIME_TARGET_HOLDS_FORMAL_SAVES", "P12": "RUNTIME_TARGET_HAS_OWNER_PROFILE", "P13": "RUNTIME_MO2_PATHS_CUSTOM",
    "P14": "RUNTIME_GAME_DATA_MISMATCH", "P15": "RUNTIME_SKSE_EXECUTABLE_INVALID", "P16": "RUNTIME_DEDICATED_INSTANCE_IMPURE",
    "P17": "RUNTIME_INSTANCE_NOT_CLEAN", "P18": "RUNTIME_FORMAL_BASELINE_MISSING", "P19": "RUNTIME_PATH_NOT_PLAIN",
    "P20": "RUNTIME_COVERAGE_UNCOVERED", "P21": "CAP_REACHED", "P22": "RUNTIME_ENVIRONMENT_TOO_LARGE", "P23": "STEAM_NOT_RUNNING",
}
RUNTIME_HARD_STOP_CODES = frozenset(code for row, code in TABLE_P.items() if row not in ("P21", "P23"))
# Codes only Table P produces at the preflight stage: such a row must bind its refusal document. CAP_REACHED and U1 also arise elsewhere.
RUNTIME_REFUSAL_CODES = frozenset(TABLE_P.values()) - {"CAP_REACHED", "AUTOPILOT_LAUNCH_RESTORE_PENDING"}
ENVIRONMENT_LIMIT = 31000
OUT_DIR_LIMIT = 200
# S5a-4b: the DEFER codes of the observed-launch stages (clean boundaries that never authorize execution; none is series-retryable)
RUNTIME_DEFER_CODES = frozenset({"STEAM_NOT_RUNNING", "RUNTIME_OWNER_ACTIVE", "RUNTIME_SESSION_LOCKED", "RUNTIME_JOB_BUSY", "RUNTIME_OWNER_INTERFERED"})
DEC_ID_RE = re.compile(r"(?:0|[1-9][0-9]{0,19})")
HEX64_RE = re.compile(r"[0-9a-f]{64}")


def declared_request(preflight):
    """The observed-launch request a preflight carries (a dict), or None for every other preflight."""
    value = getattr(preflight, "runtime_request", None)
    return value if isinstance(value, dict) else None


def _refusal(row, reason, *, paths=(), codes=(), terminal="HARD_STOP", exit_code=1, details=None):
    """One Table P refusal: the fixed row code and, for the refusal document only, the variable reason, paths and codes."""
    return {"row": row, "code": TABLE_P[row], "terminal": terminal, "exit": exit_code, "reason": str(reason)[:300],
            "paths": [str(p)[:1024] for p in list(paths)[:256]], "codes": [str(c)[:64] for c in list(codes)[:64]], "details": details}


def environment_estimate(environ, overrides):
    """Characters of the child's environment block: 'name=value' and a NUL for every variable, plus the final NUL. PSModulePath is dropped."""
    merged = {k: v for k, v in environ.items() if k.upper() != "PSMODULEPATH"}
    merged.update(overrides)
    return sum(len(k) + len(v) + 2 for k, v in merged.items()) + 1


def launch_environment_overrides(p):
    """The overrides the observed launch's producer would add (plan 2.1): an estimate, since the job and session values are not known yet."""
    return {"MODOPS_MO2_ROOT": str(p.target), "MODOPS_GAME_DATA": str(p.game_data), "MODOPS_EVIDENCE": str(p.run),
            "MODOPS_LOCAL_SETTINGS": str(api.LOCAL_SETTINGS), "MODOPS_FORMAL_SAVES_BASELINE": str(p.formal.path),
            "MODOPS_PYTHON": str(sys.executable), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            "MODOPS_TRIAL_QA_JOB": "x" * 80, "MODOPS_TRIAL_QA_VERSION": "1", "MODOPS_TRIAL_QA_SESSION": "0" * 32}


def predicted_launch_paths(p):
    """[(label, path, character limit)] of the paths a launch would use, spelled with placeholders for the values that do not exist yet."""
    stage = p.run / "work" / "stages"
    return [("OUT_DIR", stage / "00000-runtime" / ("trial-launch-" + "0" * 32), OUT_DIR_LIMIT),
            ("RECEIPT", p.target / "modops" / "new-installs" / ("0" * 12) / "receipt.json", api.QA_PATH_LIMIT),
            ("LAUNCH_INPUTS", stage / "00000-runtime-prepare" / "launch-inputs.json", api.QA_PATH_LIMIT)]


def freeze_runtime_plan(root, marker_raw, marker, exempt, ini_raw):
    """The runtime plan a passing Table P freezes once into preflight evidence v3 (it is never recomputed). Pure: the caller proved every value."""
    return {"requested": True, "launch_follows": True,
            "dedicated": {"root": str(root), "root_id": list(marker["root_id"]), "marker_sha256": digest(marker_raw),
                          "portable_sha256": marker["portable_sha256"], "program_sha256": marker["program"]["sha256"],
                          "real_instance": marker["real_instance"]},
            "exempt": copy.deepcopy(exempt), "coverage": "OK", "rule_sha256": api.EXEMPTION_RULE_SHA256,
            "mo2_ini": {"sha256": digest(ini_raw), "bytes": len(ini_raw)}}


def runtime_plan_check(plan, inputs):
    """Strictly validate a frozen runtime plan against the run's inputs (ValueError on any deviation)."""
    syn = api.toolkit_sibling("autonomy_synth")
    syn.obj(plan, ("requested", "launch_follows", "dedicated", "exempt", "coverage", "rule_sha256", "mo2_ini"))
    syn.obj(plan["dedicated"], ("root", "root_id", "marker_sha256", "portable_sha256", "program_sha256", "real_instance"))
    ded, ini = plan["dedicated"], plan["mo2_ini"]
    syn.obj(ini, ("sha256", "bytes"))
    ident = ded["root_id"]
    if (plan["requested"] is not True or plan["launch_follows"] is not True or plan["coverage"] != "OK"
            or plan["rule_sha256"] != api.EXEMPTION_RULE_SHA256 or ded["root"] != inputs["target"]
            or not isinstance(ident, list) or len(ident) != 2 or any(not isinstance(v, str) or not DEC_ID_RE.fullmatch(v) for v in ident)
            or any(not isinstance(ded[k], str) or not HEX64_RE.fullmatch(ded[k]) for k in ("marker_sha256", "portable_sha256", "program_sha256"))
            or not isinstance(ded["real_instance"], str) or not ded["real_instance"]
            or not isinstance(ini["sha256"], str) or not HEX64_RE.fullmatch(ini["sha256"]) or type(ini["bytes"]) is not int
            or not 0 < ini["bytes"] <= api.NI_INI_LIMIT):
        raise ValueError("runtime plan binding")
    rows = plan["exempt"]
    if not isinstance(rows, list) or len(rows) > api.EXEMPT_MAX:
        raise ValueError("exempt rows")
    names = []
    for row in rows:
        syn.obj(row, ("profile", "receipt", "receipt_sha256", "dir_id"))
        match = api.EXEMPT_PROFILE.fullmatch(row["profile"]) if isinstance(row["profile"], str) else None
        if (match is None or row["receipt"] != f"modops/new-installs/{match['iid']}/receipt.json"
                or not isinstance(row["receipt_sha256"], str) or not HEX64_RE.fullmatch(row["receipt_sha256"])
                or not isinstance(row["dir_id"], list) or len(row["dir_id"]) != 2
                or any(not isinstance(v, str) or not DEC_ID_RE.fullmatch(v) for v in row["dir_id"])):
            raise ValueError("exempt row")
        names.append(row["profile"])
    if names != sorted(set(names)):
        raise ValueError("exempt order")


def runtime_refusal_document(row):
    """The closed refusal document of one Table P refusal (the row's evidence)."""
    return {"schema": RUNTIME_REFUSAL_SCHEMA, "row": row["row"], "code": row["code"], "reason": row["reason"],
            "paths": list(row["paths"]), "codes": list(row["codes"])}


def runtime_refusal_check(doc, outcome=None):
    """Strictly validate a refusal document; with `outcome` (the journal row) the codes must agree. ValueError on any deviation."""
    syn = api.toolkit_sibling("autonomy_synth")
    syn.obj(doc, ("schema", "row", "code", "reason", "paths", "codes"))
    if (doc["schema"] != RUNTIME_REFUSAL_SCHEMA or doc["row"] not in TABLE_P or doc["code"] != TABLE_P[doc["row"]]
            or not isinstance(doc["reason"], str) or len(doc["reason"]) > 300
            or not isinstance(doc["paths"], list) or len(doc["paths"]) > 256
            or any(not isinstance(v, str) or len(v) > 1024 for v in doc["paths"])
            or not isinstance(doc["codes"], list) or len(doc["codes"]) > 64
            or any(not isinstance(v, str) or not 0 < len(v) <= 64 for v in doc["codes"])):
        raise ValueError("runtime refusal")
    # A formal-save safety fact found at completion replaces the row's code but keeps the refusal document as its evidence.
    if outcome is not None and (outcome["code"] not in (doc["code"], "AUTOPILOT_SAFETY_FACT") or outcome["stage"] != "preflight"
                                or outcome["terminal"] is None):
        raise ValueError("runtime refusal binding")


def observed_launch_table(p, trial=None):
    """Table P (rows P2 to P24, first match wins) for one preflight of a run that requested an observed launch. U1 and P0/P1 ran earlier.
    Read-only. Returns (plan, refusal) with exactly one of them None: the frozen runtime plan (P24), or the first refusing row.
    With `trial` (the folder name of the profile this run installed, S5a-4b row DG8) the same rows P2-P20 are evaluated again with that profile left out of
    the exempt set and the coverage mirror, and P21-P23 (not rows of P3-P20) are skipped."""
    target, roots = p.target_spelling, [str(r) for r in p.formal.roots]

    def guarded(row, fn):
        try:
            return fn()
        except Stop:
            raise
        except Exception as exc:
            return _refusal(row, f"{type(exc).__name__}: the row cannot be proven")

    def dedicated(rows):
        result = api.dedicated_check(target, only=rows)
        if result["ok"]:
            return None
        failure = result["failure"]
        return _refusal(failure["row"], failure["detail"])

    p.tick()
    if sys.platform != RUNTIME_PLATFORM:
        return None, _refusal("P2", "the platform is not Windows")
    steps = (
        ("P8", lambda: dedicated({"U1", "P3", "P4", "P5", "P6", "P8", "P9", "P10"})),
        ("P11", lambda: next((_refusal("P11", "a formal-baseline root lies inside or contains the dedicated instance", paths=[r])
                              for r in roots if api.dedicated_overlap(target, r)), None)),
        ("P17", lambda: dedicated({"P12", "P13", "P14", "P15", "P16", "P17"})),
        ("P18", lambda: None if p.formal.configured and roots else _refusal("P18", "the formal-save baseline is not configured or has no roots")))
    for row, step in steps:
        p.tick()
        refusal = guarded(row, step)
        if refusal is not None:
            return None, refusal
    # P19: path mirrors (spelling, fixed drive, no reparse point or cloud placeholder in the ancestry, bounded lengths).
    def mirrors():
        probes = [("BASELINE_ROOT", r, api.QA_PATH_LIMIT) for r in roots] + [("RUN_ROOT", p.run, api.QA_PATH_LIMIT), *predicted_launch_paths(p)]
        try:
            probes.append(("MY_GAMES", api.qa_documents_dir() / "My Games" / "Skyrim Special Edition", api.QA_PATH_LIMIT))
        except ValueError as exc:
            return _refusal("P19", "MY_GAMES_" + str(exc), codes=[str(exc)])
        for label, path, limit in probes:
            p.tick()
            try:
                full = api.qa_full_path(str(path))
            except ValueError as exc:
                return _refusal("P19", f"{label}_{exc}", paths=[path], codes=[str(exc)])
            if label in ("MY_GAMES", "BASELINE_ROOT"):
                # Under Documents (and a formal-save root) a link may point at another host: walk root down before anything resolves (F-p19-cloud).
                reason, _, _ = api.root_down_walk(full, api.root_down_admit_strict, leaf_directory=None)
                reason = {None: None, "UNREADABLE": "METADATA_UNREADABLE"}.get(reason, reason) or ("TOO_LONG" if len(full) > limit else None)
            else:
                reason = api.qa_plain_problem(full) or ("TOO_LONG" if len(full) > limit else None)
            if reason:
                return _refusal("P19", f"{label}_{reason}", paths=[full], codes=[reason])
        return None
    refusal = guarded("P19", mirrors)
    if refusal is not None:
        return None, refusal
    # P20: the exempt set and the coverage mirror (the trial profile does not exist yet, so no profile is left out).
    def coverage():
        exempt = api.exempt_set(target, roots, trial, tick=p.tick)
        if exempt["problem"] is not None:
            return _refusal("P20", exempt["problem"]["reason"], codes=[exempt["problem"]["reason"]]), None
        mirror = api.coverage_mirror(target, {"roots": roots}, trial, exempt["exempt"], tick=p.tick)
        if not mirror["ok"]:
            row = "P19" if mirror["code"] == api.COVERAGE_PATH_CODE else "P20"
            return _refusal(row, mirror["reason"], paths=mirror["paths"], codes=[mirror["reason"]]), None
        return None, exempt["exempt"]
    outcome = guarded("P20", coverage)
    if isinstance(outcome, dict):
        return None, outcome
    refusal, exempt = outcome
    if refusal is not None:
        return None, refusal
    if trial is None:
        if p.caps["stage_wall_seconds"] < RUNTIME_STAGE_MIN:  # P21
            return None, _refusal("P21", "the stage wall time cap is below the observed-launch minimum", terminal="CAP_REACHED", exit_code=3,
                                  details={"bound": "stage_wall_seconds", "limit": RUNTIME_STAGE_MIN})
        size = environment_estimate(os.environ, launch_environment_overrides(p))  # P22
        if size > ENVIRONMENT_LIMIT:
            return None, _refusal("P22", f"the estimated environment block is {size} characters (limit {ENVIRONMENT_LIMIT})")
        if not steam_alive():  # P23
            return None, _refusal("P23", "Steam is not running in this session", terminal="DEFER", exit_code=4)

    def freeze():  # P24
        marker_raw = api._dedicated_plain_file(target.joinpath(*api.DEDICATED_MARKER), api.DEDICATED_MARKER_LIMIT)
        marker = api.dedicated_marker_read(target)
        if api._dedicated_json(marker_raw) != marker:
            return _refusal("P8", "the marker changed while it was read")
        return freeze_runtime_plan(p.target, marker_raw, marker, exempt, p.ini)
    plan = guarded("P8", freeze)
    return (None, plan) if "row" in plan else (plan, None)


# ---------------------------------------------------------------- S5a-4b: the closed outcome tables of the runtime stages (pure data; OFF)
# Table DG (runtime-prepare), Table N (native refusals) and Table R (the read-only pre-restore classification) of PLAN-S5a-R4; Table S is LaunchRestore.settle and Table F is
# modops.tf_assess_automated. Every row code is a fixed string (variable reasons go into the stage's evidence document). The stages themselves are at the end of this file.
AUDIT_TIMING_NAME = "audit-timing.json"
PREPARED_SCHEMA = "modops.autopilot-runtime-prepared.v1"
REASON_SCHEMA = "modops.autopilot-runtime-reason.v1"
FEEDBACK_SCHEMA = "modops.autopilot-runtime-feedback.v1"
RUNTIME_ROWS = {  # row -> (terminal, code, exit)
    "DG1": ("STOPPED", "STOPPED", 3), "DG2": ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3),
    "DG3": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4), "DG4": ("DEFER", "STEAM_NOT_RUNNING", 4), "DG4b": ("DEFER", "RUNTIME_SESSION_LOCKED", 4),
    "DG5": ("HARD_STOP", "RUNTIME_PREAUDIT_TIMING_MISSING", 1), "DG6": ("CAP_REACHED", "CAP_REACHED", 3),
    "DG7": ("HARD_STOP", "RUNTIME_ENVIRONMENT_TOO_LARGE", 1), "DG7b": ("HARD_STOP", "RUNTIME_ELEVATION_REQUESTED", 1),  # H2a: a binary asks for elevation; a fixed setting, so never a DEFER
    "DG8": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1),
    "DG8b": ("HARD_STOP", "RUNTIME_SEED_INI_CHANGED", 1), "DG9": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1),
    "DG10": ("HARD_STOP", "FORMAL_SAVE_PROTECTION_FAILED", 1),
    "N1": ("DEFER", "RUNTIME_JOB_BUSY", 4), "N2": ("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED", 1), "N2b": ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", 5),
    "N3": ("HARD_STOP", "RUNTIME_NATIVE_REFUSED", 1), "N4": ("HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", 1),
    "R1": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1), "R1b": ("HARD_STOP", "RUNTIME_OUTSIDE_WRITE", 1), "R2": ("HARD_STOP", "RUNTIME_NATIVE_INCOMPLETE", 1),
    "R3": ("HARD_STOP", "RUNTIME_PRODUCER_REFUSED", 1), "R3b": ("HARD_STOP", "RUNTIME_EVIDENCE_UNPINNED", 1), "R4": ("HARD_STOP", "RUNTIME_EVIDENCE_CHANGED", 1),
    "R5": ("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED", 1), "R5b": ("HARD_STOP", "RUNTIME_EVIDENCE_INVALID", 1),
    "RNX": ("HARD_STOP", "RUNTIME_MO2_STARTUP_DIALOG", 1),  # rule NXM-1 (S5a-2c): MO2's nxm-registration box was not resolved; after R5b, before R7, never a DEFER
    "R6": ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED", 1),
    "R7": ("DEFER", "RUNTIME_OWNER_ACTIVE", 4), "R8": ("DEFER", "STEAM_NOT_RUNNING", 4),  # R8 is also RUNTIME_SESSION_LOCKED (a code of the row, see classify)
    "R8b": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1), "R9": ("HARD_STOP", "RUNTIME_BINDING_FAILED", 1), "R11": ("HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", 1),
    # Table S, the rows LaunchRestore.settle returns before and after the restore (S2b is the pre-restore row itself, S7 is the restored and verified instance)
    "S1": ("ROLLBACK_FAILED", "RUNTIME_CLEANUP_UNPROVEN", 5), "S2": ("HARD_STOP", "FORMAL_SAVE_CHANGED", 1), "S3": ("HARD_STOP", "RUNTIME_RESTORE_BLOCKED", 1),
    "S4": ("DEFER", "RUNTIME_RESTORE_DEFERRED", 4), "S5": ("ROLLBACK_FAILED", "RUNTIME_RESTORE_FAILED", 5), "S6": ("ROLLBACK_FAILED", "RUNTIME_RESTORE_UNSCOPED", 5),  # review S0-3 H1: S4 is owner or modlist activity at the rollback entry, a non-mutating DEFER (marker kept, no alarm)
}
# The codes the engine of S5a-3 (Table S, the marker, the plan and the census) and the assessor of S5a-4a (Table F) add; with the rows above they are every code a runtime
# stage can record (SUMMARY_CODES, and the launcher's copy).
NXM_CODE = RUNTIME_ROWS["RNX"][1]  # RUNTIME_MO2_STARTUP_DIALOG: appended to the codes of a higher row that wins over an unresolved box (rule NXM-1, S5a-2c)
RUNTIME_CODES = frozenset({code for _, code, _ in RUNTIME_ROWS.values()}) | frozenset({
    "TRIAL_CODE_SIGNALS_ONLY", "RUNTIME_CLEANUP_UNPROVEN", "RUNTIME_RESTORE_BLOCKED", "RUNTIME_RESTORE_DEFERRED", "RUNTIME_RESTORE_FAILED", "RUNTIME_RESTORE_UNSCOPED",
    "RUNTIME_RESTORE_PATH", "RUNTIME_RESTORE_BUDGET", "RUNTIME_RESTORE_PROTECTED", "RUNTIME_RESTORE_BUNDLE", "RUNTIME_SNAPSHOT_INVALID", "RUNTIME_SNAPSHOT_CHANGED",
    "RUNTIME_SNAPSHOT_LIMIT", "RUNTIME_MARKER_INVALID", "RUNTIME_PLAN_INVALID", "RUNTIME_TRIAL_LIMIT", "RUNTIME_TRIAL_UNSAFE", "RUNTIME_CENSUS_LIMIT",
    "RUNTIME_RECOVERY_GUARD_UNAVAILABLE", "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_CRASH", "RUNTIME_STEAM_IN_JOB", "RUNTIME_MEMBERSHIP_UNKNOWN",
    "RUNTIME_PROCESSES_REMAINING", "RUNTIME_SIGNAL_UNQUALIFIED", "RUNTIME_TRIAL_PROFILE_CHANGED", "RUNTIME_VERDICT_INCOMPLETE", "RUNTIME_OWNER_INTERFERED",
    "RUNTIME_REGRESSION", "RUNTIME_INPUTS_INVALID", "RUNTIME_CLOSURE_UNOBSERVED"})  # the last one is Table C row C-4 (S5a-4c); S5a-5 mirrors it in the launcher's SUMMARY_CODES
# The codes that raise the launcher's alarm (S5a-5 reads this list); a safety fact has its own alarm.
RUNTIME_ALARM_CODES = frozenset({"RUNTIME_CRASH", "RUNTIME_RESTORE_BLOCKED", "RUNTIME_CLEANUP_UNPROVEN", "RUNTIME_OUTSIDE_WRITE",
                                 "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_STEAM_IN_JOB"})
# Review S0-3 H1: the one non-failure terminal that a run may end with while its pending marker is retained. Owner or modlist activity at the rollback entry is not a blocker: the
# marker stays, nothing is written, no alarm is raised, and a later, separately started Restore revalidates everything and restores once the activity has ended. It is not a
# retryable DEFER (RUNTIME_DEFER_CODES, DEFER_CODES): the run is final and the pending marker refuses every new run until that Restore.
RESTORE_DEFER = ("DEFER", "RUNTIME_RESTORE_DEFERRED")
# What a post-launch guard must never swallow: ownership and journal-integrity failures. They end the runtime stage as they were raised, after ObservedRuntime.retain bound a
# runtime-outcome.json that records the marker's actual state (F-xr-1), so that the run is a final one the owner's Restore accepts; a marker in a state retain cannot name binds
# nothing (the projection stays "unknown"), and a journal that can no longer write keeps its active intent.
RUNTIME_FATAL_CODES = frozenset({"AUTOPILOT_OWNERSHIP_LOST", "AUTOPILOT_OWNERSHIP_INVALID", "AUTOPILOT_RUN_CHANGED", "AUTOPILOT_RUN_INVALID", "AUTOPILOT_JOURNAL_UNUSABLE",
                                 "AUTOPILOT_INTENT_AMBIGUOUS", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_CLOSE_CHANGED", "RUNTIME_MARKER_INVALID"})
RUNTIME_GATED = frozenset({"runtime-prepare", "runtime"})  # the stages whose wrapper reads the authorization (ObservedRuntime.fresh_status) before the bindings
RUNTIME_RESERVE_DOCS = 16 << 20  # the run's own post-launch documents (native outcome, outcome, restore record, imported evidence index)
RUNTIME_IMPORT_MAX = 128 << 20  # the producer's evidence folder, imported as listed artifacts
RUNTIME_STREAM_LIMIT = 65536
RUNTIME_ENVIRONMENT_LIMIT = 32000  # the exact environment block of the producer (NativeSession.MAX_ENVIRONMENT_BLOCK)
RUNTIME_LIMITS = {"timeout_seconds": PRODUCER_TIMEOUT, "stdout_bytes": RUNTIME_STREAM_LIMIT, "stderr_bytes": RUNTIME_STREAM_LIMIT, "settle_seconds": 15}
# The pattern of the MO2 instance line of logs/mo_interface.log (S5a-3m, measured in QS2 run-5): the "starting" line only, pinned to the measured build (MO2 2.5.2 revision
# 9c130cbf, usvfs 0.5.6.1), with the named group "root" (a drive path written with '/'). Another build matches nothing, so the instance line is None and Table F row F0 holds
# (an alarm): the job, rewrite and box behaviour of another build is unmeasured. instance_line additionally requires that the log changed since the snapshot and that exactly one
# line matches.
INSTANCE_LOG_PATTERN = re.compile(
    r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} I\] starting Mod Organizer version 2\.5\.2 revision 9c130cbf in "
    r"(?P<root>[A-Za-z]:/[^\r\n]*?), usvfs: 0\.5\.6\.1$")


def runtime_stop(row, *, details=None, evidence=None, code=None):
    """The Stop of one outcome-table row (the fixed terminal, code and exit); a safety row may name its own formal-save code."""
    terminal, row_code, exit_code = RUNTIME_ROWS[row]
    if code is not None and code != row_code and not (row in ("R1", "R8b", "DG10", "S2") and code in ("FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED")):
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED")
    stop = Stop(code or row_code, terminal, exit_code, details=details)
    stop.evidence = evidence
    return stop


def runtime_merge(terminal, code, facts, stage_wall_seconds):
    """(terminal, code, exit, details) after the facts the post-launch mode recorded (D14, section 4.6): STOP, the deadline and owner activity only ever change a
    TRIAL_CODE_SIGNALS_ONLY or a DEFER, never a HARD_STOP, a safety fact or ROLLBACK_FAILED. Order: CAP_REACHED, STOPPED, DEFER, TRIAL_CODE_SIGNALS_ONLY."""
    if terminal not in ("TRIAL_CODE_SIGNALS_ONLY", "DEFER"):
        return terminal, code, TERMINAL_EXITS[terminal], None
    if facts["deadline_exceeded"]:
        return "CAP_REACHED", "CAP_REACHED", 3, {"bound": "stage_wall_seconds", "limit": stage_wall_seconds}
    if facts["stop_seen"]:
        return "STOPPED", "STOPPED", 3, None
    if facts["owner_seen"] and terminal == "TRIAL_CODE_SIGNALS_ONLY":
        return "DEFER", "RUNTIME_OWNER_INTERFERED", 4, None
    return terminal, code, TERMINAL_EXITS[terminal], None


def runtime_facts(value):
    """A facts document of the post-launch mode, or ValueError."""
    if (not isinstance(value, dict) or set(value) != {"stop_seen", "owner_seen", "deadline_exceeded"} or any(type(v) is not bool for v in value.values())):
        raise ValueError("runtime facts")
    return value


# ---------------------------------------------------------------- S5a-4c: the runtime projection, the disclosure strings, TerminalReport v2 and summary v4 (OFF)
# The strings are byte-exact from PLAN-S5a-R4 (ASTRA-13, second part). RUNTIME_DISCLOSURE is common to every report of a run that asked for a launch; the signals statement
# is appended only where validated evidence derives TRIAL_CODE_SIGNALS_ONLY, and the nxm sentence (PLAN-S5a-NXM-1 2.6) only beside it. A failed or unstarted run reports its
# actual observations through runtime, runtime_reason and runtime_evidence.
RUNTIME_DISCLOSURE = "Code-signal observation requested; no System-One or pilots; not runtime QA, never PASS, not FINAL_ACCEPT."
RUNTIME_DISCLOSURE_SIGNALS = ("The game process stayed up for the observation window with no exit, crash log, crash dump or dialog. "
                              "The main menu is not verified. No screenshots were taken.")
RUNTIME_DISCLOSURE_NXM = "MO2's known nxm-registration startup box was closed once."
SUMMARY_V4 = "modops.autopilot-summary.v4"  # a single observed run: the v2 keys plus runtime_reason, never a series member
REPORT_V2 = "modops.autopilot-report.v2"  # a run that asked for a launch (run schema v3)
RUNTIME_STATES = ("NOT_RUN", "DEFERRED", "CODE_SIGNALS_ONLY", "STOPPED", "RESTORE_PENDING", "RESTORE_FAILED")
RUNTIME_REASONS = {  # runtime_reason -> the runtime states it may accompany; closed, each name at most 64 characters
    "NOT_REACHED": ("NOT_RUN",), "TABLE_P_REFUSED": ("NOT_RUN",), "PREPARE_REFUSED": ("NOT_RUN",), "REFUSED_BEFORE_LAUNCH": ("NOT_RUN",),
    "OWNER_ACTIVE": ("DEFERRED",), "STEAM_NOT_RUNNING": ("DEFERRED",), "SESSION_LOCKED": ("DEFERRED",), "JOB_BUSY": ("DEFERRED",), "OWNER_INTERFERED": ("DEFERRED",),
    "CODE_SIGNALS_ONLY": ("CODE_SIGNALS_ONLY",),
    "STOPPED": ("STOPPED",), "STOPPED_AFTER_LAUNCH": ("STOPPED",), "CAP_REACHED": ("STOPPED",), "CAP_REACHED_AFTER_LAUNCH": ("STOPPED",), "OBSERVATION_REFUSED": ("STOPPED",),
    "MARKER_RETAINED": ("RESTORE_PENDING",), "MARKER_STATE_UNKNOWN": ("RESTORE_PENDING",),
    "RESTORE_FAILED": ("RESTORE_FAILED",), "RESTORE_NOT_VERIFIED": ("RESTORE_FAILED",),
    "CLOSURE_UNOBSERVED": ("CODE_SIGNALS_ONLY", "DEFERRED", "STOPPED"), "CLOSURE_FAILED": ("CODE_SIGNALS_ONLY", "DEFERRED", "STOPPED"),
}
RUNTIME_EVIDENCE_NAMES = {"preflight/runtime-refusal": "refusal", "runtime/runtime-reason": "reason", "runtime/launch/evidence-manifest": "manifest",
                          "runtime/native-outcome": "native_outcome", "runtime/native-close": "native_close", "runtime/restore-record": "restore_record",
                          "runtime/runtime-outcome": "runtime_outcome", "runtime/table-f": "table_f", "runtime-feedback/feedback": "feedback",
                          "runtime-prepare/runtime-reason": "prepare_reason", "runtime-feedback/runtime-reason": "feedback_reason"}  # listed file -> the report's runtime_evidence key
RUNTIME_EVIDENCE_RE = re.compile(r"stages/[0-9]{5}-(" + "|".join(re.escape(name) for name in RUNTIME_EVIDENCE_NAMES) + r")\.json")
RUNTIME_DEFER_REASONS = {"RUNTIME_OWNER_ACTIVE": "OWNER_ACTIVE", "STEAM_NOT_RUNNING": "STEAM_NOT_RUNNING", "RUNTIME_SESSION_LOCKED": "SESSION_LOCKED",
                         "RUNTIME_JOB_BUSY": "JOB_BUSY", "RUNTIME_OWNER_INTERFERED": "OWNER_INTERFERED"}


def runtime_launched(run):
    """The journal context `launched` of Table C (S5a-4c): a runtime row exists, whatever it recorded (the stage was dispatched)."""
    return any(row["stage"] == "runtime" for row in run["outcomes"])


def runtime_disclosure(signals, nxm_closed):
    """The disclosure text of a report of a run that asked for a launch: the common statement, and only for validated TRIAL_CODE_SIGNALS_ONLY the signals statement
    (with the nxm sentence when MO2's known startup box was closed once)."""
    if not signals:
        return RUNTIME_DISCLOSURE
    return RUNTIME_DISCLOSURE + " " + RUNTIME_DISCLOSURE_SIGNALS + (" " + RUNTIME_DISCLOSURE_NXM if nxm_closed else "")


def runtime_signals_problem(run, store):
    """Table C row C-1: None when the run's last three rows are runtime-prepare, runtime and a runtime-feedback row of TRIAL_CODE_SIGNALS_ONLY and each row's evidence
    re-derives exactly that row (the closed read-back of internal_outcome); else the fixed code of the first defect. A terminal nobody derived is never trusted."""
    rows = run["outcomes"]
    if run["schema"] != RUN_SCHEMA_V3 or len(rows) < 3:
        return "ROWS"
    if [(r["stage"], r["terminal"]) for r in rows[-3:]] != [("runtime-prepare", None), ("runtime", None), ("runtime-feedback", "TRIAL_CODE_SIGNALS_ONLY")]:
        return "ROWS"
    for row in rows[-3:]:
        try:
            out = internal_outcome(store, row["stage"], row["evidence"], run["schema"])
        except (Stop, ValueError, KeyError, TypeError, OSError, api.ModopsError):
            return "EVIDENCE"
        if any(out[key] != row[key] for key in ("exit", "code", "terminal", "report_sha256", "classification")):
            return "EVIDENCE"
    return None


def runtime_nxm_closed(run, store):
    """PLAN-S5a-NXM-1 2.6: True when the launch's result.json (the listed copy of the producer's file, bound by its manifest) passes the automated reader and its nxm_box has
    an entry that was closed and ended `matched` (action WM_CLOSE, reason matched: a close past its grace or still pending at cleanup is an unresolved box, NXM-1 2.3).
    What the reader refuses (api.ModopsError), and every run without a runtime outcome row, is False: no sentence is claimed beyond what was validated. A Stop of the
    store (an unlisted or changed file) or an unparsable listed document is not the reader's refusal but an integrity failure, and propagates as it does everywhere else
    in the report build."""
    row = next((r for r in run["outcomes"] if r["stage"] == "runtime"), None)
    if row is None or not row["evidence"]:
        return False
    try:
        result = _decode(store.read(row["evidence"].rsplit("/", 1)[0] + "/launch/result.json"))
        api.tf_result_automated_check(result)
    except api.ModopsError:
        return False
    box = result.get("nxm_box")
    return type(box) is dict and any(entry["action"] == "WM_CLOSE" and entry["reason"] == "matched" for entry in box["entries"])


def recorded_runtime(run, store):
    """(runtime, runtime_reason, restored) the journal itself records for a run v3, from its stage rows (the first row of a stage is its row: no stage repeats, there is no
    resume). `restored` is True when a verified restore removed the pending marker. An active intent of a runtime stage is a launch in progress or interrupted: the marker may
    exist, and nothing is claimed beyond that."""
    rows = {}
    for row in run["outcomes"]:
        rows.setdefault(row["stage"], row)
    active = run["active"]["stage"] if run.get("active") else None
    prepare, launch, feedback = rows.get("runtime-prepare"), rows.get("runtime"), rows.get("runtime-feedback")
    if active == "runtime":
        return "RESTORE_PENDING", "MARKER_STATE_UNKNOWN", False
    if active == "runtime-feedback":
        return "STOPPED", "OBSERVATION_REFUSED", True
    if launch is None:
        if prepare is not None and prepare["terminal"] == "DEFER" and prepare["code"] in RUNTIME_DEFER_REASONS:
            return "DEFERRED", RUNTIME_DEFER_REASONS[prepare["code"]], False
        if prepare is not None and prepare["terminal"] is not None:
            return "NOT_RUN", "PREPARE_REFUSED", False
        first = rows.get("preflight")
        if first is not None and first["terminal"] is not None and first["evidence"] == f"stages/{first['sequence']:05d}-preflight/{RUNTIME_REFUSAL_NAME}":
            return "NOT_RUN", "TABLE_P_REFUSED", False
        return "NOT_RUN", "NOT_REACHED", False
    terminal, code, evidence = launch["terminal"], launch["code"], launch["evidence"] or ""
    if terminal is None:  # LAUNCH_RECORDED: a clean launch row, restored and verified; the feedback row says what the observation came to
        if feedback is None:
            return "STOPPED", "OBSERVATION_REFUSED", True
        if (feedback["terminal"], feedback["code"]) == ("TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY"):
            return "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", True
        if (feedback["terminal"], feedback["code"]) == ("DEFER", "RUNTIME_OWNER_INTERFERED"):
            return "DEFERRED", "OWNER_INTERFERED", True
        if feedback["terminal"] in ("STOPPED", "CAP_REACHED"):
            return "STOPPED", feedback["terminal"] + "_AFTER_LAUNCH", True
        return "STOPPED", "OBSERVATION_REFUSED", True
    if evidence.endswith("/runtime-outcome.json"):  # written once the marker exists: its disposition says whether the instance was restored
        try:
            doc = _decode(store.read(evidence))
            disposition = doc["marker_disposition"] if runtime_outcome_problem(doc) is None else None
        except (Stop, ValueError, KeyError, TypeError, OSError):
            disposition = None
        if disposition == "RETAINED":
            return ("RESTORE_FAILED", "RESTORE_FAILED", False) if terminal == "ROLLBACK_FAILED" else ("RESTORE_PENDING", "MARKER_RETAINED", False)
        if disposition != "REMOVED_AFTER_VERIFIED_RESTORE" or (terminal, code) == RESTORE_DEFER:   # the restore deferral keeps its marker: a document that says otherwise contradicts the row
            return "RESTORE_PENDING", "MARKER_STATE_UNKNOWN", False
        if terminal == "DEFER" and code in RUNTIME_DEFER_REASONS:  # a clean not-started refusal (R7, R8), restored
            return "DEFERRED", RUNTIME_DEFER_REASONS[code], True
        if terminal in ("STOPPED", "CAP_REACHED"):  # section 4.6 merged over such a refusal
            return "STOPPED", terminal, True
        if (terminal, code) == ("HARD_STOP", "AUTOPILOT_INPUTS_CHANGED"):
            return "STOPPED", "OBSERVATION_REFUSED", True
        return "RESTORE_FAILED", "RESTORE_NOT_VERIFIED", True  # R6, or a row that called itself clean: the restore does not hold
    # Review S0-3 H1: the restore deferral is raised only by finish(), which binds the outcome document first, and it keeps the marker by design; the row without that document is not
    # a refusal before the marker: what the marker is cannot be read back, so the state is unknown (fail closed, and never "not run").
    if (terminal, code) == RESTORE_DEFER:
        return "RESTORE_PENDING", "MARKER_STATE_UNKNOWN", False
    # A terminal row without its outcome document. What the row can prove about the marker (S5a-4c repair 1): the five runtime defer codes are raised only
    # before the marker (after it only finish() records a DEFER, and it binds the outcome document first), so DEFER with one of them is a refusal before the marker.
    if terminal == "DEFER" and code in RUNTIME_DEFER_REASONS:
        return "DEFERRED", RUNTIME_DEFER_REASONS[code], False
    # STOPPED and CAP_REACHED are true after a launch as well (the reserved writer's budget inside finish(), where the marker may already be gone): the state says only that.
    if terminal in ("STOPPED", "CAP_REACHED"):
        return "STOPPED", terminal, False
    # Every other terminal that is not a failure (TOOL_MISSING, AUTONOMY_DISABLED = DG2, a DEFER of the guards) is raised before the marker: guard mode raises failures only.
    # A closure that finds a pending marker beside any such terminal ends HARD_STOP AUTOPILOT_LAUNCH_RESTORE_PENDING (C-3).
    if terminal not in FINAL_FAILURES:
        return "NOT_RUN", "REFUSED_BEFORE_LAUNCH", False
    # A failure is "not run" only when the row proves it ended before the marker: its own reason document (reason() writes it before write_marker only). Everything else,
    # including AUTOPILOT_SAFETY_FACT, AUTOPILOT_EVIDENCE_INVALID and AUTOPILOT_STAGE_EXCEPTION, may have left the marker without its outcome document: fail closed.
    if evidence == f"stages/{launch['sequence']:05d}-runtime/runtime-reason.json":
        return "NOT_RUN", "REFUSED_BEFORE_LAUNCH", False
    return "RESTORE_PENDING", "MARKER_STATE_UNKNOWN", False


def closure_runtime(state, reason, restored, final):
    """(runtime, runtime_reason) beside a result the CLOSURE made (it differs from the journal's last row): a pending marker beside a recorded non-failure keeps it pending
    (C-3), STOP and the deadline merge over a clean row (C-5), a restore that does not hold is a failed restore (ASTRA-11), and any other closure failure over a restored
    clean launch (a recorded STOPPED or CAP_REACHED included) keeps the recorded state with the closure named as the reason."""
    terminal, code = final["terminal"], final["code"]
    ran = state == "CODE_SIGNALS_ONLY" or reason == "OWNER_INTERFERED" or reason.endswith("_AFTER_LAUNCH")
    if code == "AUTOPILOT_LAUNCH_RESTORE_PENDING":  # C-3: a pending marker exists beside a recorded non-failure; the closure never removes it (ASTRA-5)
        return "RESTORE_PENDING", "MARKER_RETAINED"
    if terminal in ("STOPPED", "CAP_REACHED") and code == terminal:
        return ("STOPPED", terminal + ("_AFTER_LAUNCH" if ran else "")) if state in ("CODE_SIGNALS_ONLY", "DEFERRED", "STOPPED") else (state, reason)
    if code == "AUTOPILOT_TARGET_CHANGED" and restored:
        return "RESTORE_FAILED", "RESTORE_NOT_VERIFIED"
    # a restored launch whose recorded state is a clean one (a recorded STOPPED or CAP_REACHED included, not a refused observation) keeps it, with the closure as the reason
    held = state in ("CODE_SIGNALS_ONLY", "DEFERRED") or state == "STOPPED" and reason != "OBSERVATION_REFUSED"
    if terminal in FINAL_FAILURES and restored and held:
        return state, "CLOSURE_UNOBSERVED" if code == "RUNTIME_CLOSURE_UNOBSERVED" else "CLOSURE_FAILED"
    return state, reason


def runtime_projection(run, store, final=None):
    """The runtime fields of a result (S5a-4c): {"runtime": "NOT_RUN"} for a run v1 or v2, and for a run v3 runtime and runtime_reason as the journal records them
    (recorded_runtime), a recorded TRIAL_CODE_SIGNALS_ONLY only when its rows re-derive it (C-1), and with `final` (the closure's result) the state beside a result the closure
    changed. Pure on the run state and the listed bytes."""
    if run["schema"] != RUN_SCHEMA_V3:
        return {"runtime": "NOT_RUN"}
    state, reason, restored = recorded_runtime(run, store)
    if state == "CODE_SIGNALS_ONLY" and runtime_signals_problem(run, store) is not None:
        state, reason = "STOPPED", "OBSERVATION_REFUSED"
    if final is not None and run["outcomes"]:
        prior = RunClosure.outcome(run["outcomes"][-1])
        if (final["terminal"], final["code"]) != (prior["terminal"], prior["code"]):
            state, reason = closure_runtime(state, reason, restored, final)
    return {"runtime": state, "runtime_reason": reason}


SUMMARY_COUNTERS = ("network_requests", "network_bytes", "nexus_requests", "disk_bytes")
SERIES_LIMIT = 1 << 42
# AUTO-S0 repair (D8, amendment item (b)): the shared request, byte, disk, time, attempt and exclusion budget persists across fresh runs. The four summary counters are
# always carried; the others are carried when given: the run's own download_bytes, attempts and exclusions counters, and stage_seconds (the wall time earlier runs
# used, which narrows the stage_wall_seconds cap). A baseline without them is the earlier four-counter baseline.
SERIES_EXTRA = ("download_bytes", "attempts", "exclusions", "stage_seconds")
SERIES_REPORTED = ("download_bytes", "attempts", "exclusions")   # the extra items a finished run's own counters report (the launcher adds the time it measured)
SPENT_CAP = {"stage_seconds": "stage_wall_seconds"}


def valid_series_spent(value):
    return (isinstance(value, dict) and set(SUMMARY_COUNTERS) <= set(value) <= set(SUMMARY_COUNTERS + SERIES_EXTRA)
            and all(type(v) is int and 0 <= v <= SERIES_LIMIT for v in value.values()))


def effective_caps(policy_caps, series_spent):
    """The sole budget transformation; the bound policy itself is never edited."""
    if series_spent is None:
        return policy_caps
    if not valid_series_spent(series_spent):
        raise Stop("AUTOPILOT_SERIES_SPENT_INVALID")
    spent = {SPENT_CAP.get(k, k): v for k, v in series_spent.items()}
    return {k: max(0, v - spent.get(k, 0)) for k, v in policy_caps.items()}


def policy_caps(policy, series_spent=None):
    return effective_caps(policy[1]["caps"], series_spent)


def document_caps(policy, doc):
    if not isinstance(doc, dict):
        raise Stop("AUTOPILOT_RUN_INVALID")
    if doc.get("schema") == "modops.autopilot-run.v2":
        if not valid_series_spent(doc.get("series_spent")):
            raise Stop("AUTOPILOT_RUN_INVALID")
        return policy_caps(policy, doc["series_spent"])
    if "series_spent" in doc:  # only a v2 document may carry a baseline
        raise Stop("AUTOPILOT_RUN_INVALID")
    return policy_caps(policy, None)


def plain_chain(path):
    for parent in reversed((path, *path.parents)):
        if not api.ni_plain_dir(parent, "autopilot owned directory", "AUTOPILOT_PATH_UNSAFE"):
            raise Stop("AUTOPILOT_PATH_UNSAFE")


def formal_stat(path):
    """Use FindFirstFile/DirEntry metadata: lstat may disguise cloud reparse tags."""
    if path == path.parent:
        return path.lstat()
    with os.scandir(path.parent) as entries:
        for i, entry in enumerate(entries):
            if i >= 200000:
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
            if os.path.normcase(entry.name) == os.path.normcase(path.name):
                return entry.stat(follow_symlinks=False)
    raise FileNotFoundError(str(path))


def formal_safe(st, *, directory=False, cloud_tag=None):
    """Only resident, non-name-surrogate cloud entries get the formal-save exception."""
    tag, attrs = getattr(st, "st_reparse_tag", 0), getattr(st, "st_file_attributes", 0)
    if (stat.S_ISLNK(st.st_mode) or tag & 0x20000000 or attrs & (0x1000 | 0x40000 | 0x400000)
            or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))):
        return False
    if api._acq_is_link(st):
        return (tag & 0xFFFF0FFF) == 0x9000001A and (cloud_tag is None or tag == cloud_tag)
    return True


def plain_file(path, *, formal=False, cloud_tag=None):
    if formal:
        checked_path(path.parent, formal=True)
        raw = formal_stat(path)
        if not formal_safe(raw, cloud_tag=cloud_tag):
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
    else:
        plain_chain(path.parent)
    st = path.lstat()
    if (api._acq_is_link(st) and not (formal and api._acq_is_link(raw))
            or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1):
        raise Stop("AUTOPILOT_FILE_UNSAFE")
    return st


def formal_admit(st, directory):
    """Admission rule 'formal' of root_down_walk: formal_safe (the resident-cloud exception)."""
    return None if formal_safe(st, directory=directory) else "FORMAL_SAFE_REFUSED"


def checked_path(text, *, directory=True, absent=False, formal=False):
    """Check supplied ancestry root down, from directory metadata, BEFORE anything resolves the path (F-p19-cloud): a link, junction or
    cloud placeholder in the ancestry is refused before it is followed and before any host behind it is contacted. Only then do the
    namespace check and the resolution of ordinary 8.3 aliases run (during the walk an 8.3 alias is mapped to its directory entry through the
    admitted parent folder, and the walk continues with the entry's long name, so an alias never hides a link); never follows reparses."""
    api.ni_named_spelling([("autopilot path", text)])  # lexical only
    path = Path(text)
    if (not str(text) or ".." in path.parts or path.drive and not path.is_absolute()):
        raise Stop("AUTOPILOT_PATH_UNSAFE")
    path = Path(os.path.abspath(path))
    reason, exists, _ = api.root_down_walk(path, formal_admit if formal else api.root_down_admit_link, leaf_directory=directory)
    if reason == "TOO_MANY" and formal:
        raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
    if reason is not None or not exists and not absent:
        raise Stop("AUTOPILOT_PATH_UNSAFE")
    if exists and not directory:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise Stop("AUTOPILOT_PATH_UNSAFE")
    api.ni_named_roots([("autopilot path", text)])  # resolves: only after the walk passed (8.3 aliases were mapped to their entries by the walk)
    resolved = path.resolve()
    # Member checks after expansion accept the runner's ordinary short TMP, not
    # reserved Windows names, streams, trailing spaces or wildcard components.
    for part in resolved.parts[1:]:
        api.ni_member(part, "autopilot path")
    return resolved


def check_stops(run, launcher_stop):
    # Any entry (even an unsafe link/directory) at a STOP path means stop. An
    # uninspectable control also refuses; it can never mean "not requested".
    for path in (Path(run) / "STOP", launcher_stop):
        presence = api.ni_lookup(path)
        if presence == "present":
            raise Stop("STOPPED", "STOPPED", 3)
        if presence != "absent":
            raise Stop("AUTOPILOT_STOP_UNREADABLE")


def owner_processes():
    """Existing ni_* process patterns, with a bounded and fail-closed observation."""
    try:
        result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                                check=True, timeout=5, shell=False)
        rows = list(csv.reader(io.StringIO(result.stdout), strict=True))
        if (not rows or any(len(r) != 5 or not r[0] or not r[1].isdigit() for r in rows)):
            raise ValueError("tasklist shape")
        return api.running_tools(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, csv.Error):
        raise Stop("AUTOPILOT_PROCESS_CHECK_FAILED") from None


class FormalSaves:
    """Read-only bounded baseline binding, with resident-cloud support only for saves.

    Reuses tf_baseline/tf_read/tf_json; only its plain-root refusal has a local
    adapter. Every file is hashed, including additions, with streaming identity
    and one-link checks. The baseline itself never gets the cloud exception.
    """
    @staticmethod
    def path_check(text, *, directory=True):
        path = api.tf_path(text, "formal save")
        try:
            resolved = checked_path(path, directory=directory, absent=True, formal=True)
        except Stop as exc:
            if exc.code == "AUTOPILOT_PATH_UNSAFE":
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED") from exc
            raise
        if api.tf_key(path) != api.tf_key(resolved):
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
        return resolved

    @classmethod
    def baseline_read(cls, reader, path):
        try:
            return api.tf_baseline(reader, path)
        except api.ModopsError as exc:
            if exc.code != "TRIALFEEDBACK_PATH_ALIAS":
                raise
        # tf_baseline's root helper rejects ALL reparse points. Keep its exact
        # byte reader and spelling/count/duplicate checks, but qualify cloud roots.
        raw = api.tf_read(reader, path, api.TF_JSON_LIMIT, "formal-save baseline", "formal_baseline")
        roots = api.tf_json(reader, raw, "formal-save baseline", bom=True).get("roots")
        if type(roots) is not list or not 1 <= len(roots) <= 64:
            raise ValueError("baseline roots")
        found, seen = [], set()
        for text in roots:
            reader.tick()
            root = cls.path_check(text)
            if text.lower() != str(root).lower() or api.tf_key(root) in seen:
                raise ValueError("baseline roots")
            seen.add(api.tf_key(root))
            found.append(root)
        return found, raw

    @staticmethod
    def baseline_source(toolkit_root, baseline):
        """(private evidence folder, baseline path, configured, source) exactly as a run binds them: the checkout baseline when the
        toolkit has private evidence, otherwise the launcher's fixed known-folder baseline. Read-only; it hashes nothing and reads no
        save. Raises Stop on an unsafe, mismatching or unreadable source."""
        private = Path(toolkit_root) / "private-evidence"
        try:
            # P2-D mode, not autonomy.status's git mode. Unknown/link/reparse
            # private evidence is checkout and must never fall back to the bundle.
            checkout = api.ni_lookup(private) != "absent"
            checked_path(private, absent=not checkout)
            if checkout:
                path = checked_path(baseline, directory=False)
                configured, source = True, "checkout"
            else:
                folder = api.toolkit_sibling("autonomy")._roaming_appdata()
                if folder is None or not folder.is_absolute():
                    raise Stop("FORMAL_BASELINE_INVALID")
                path = checked_path(folder / "SkyrimModOps/FORMAL-SAVES.json", directory=False, absent=True)
                supplied = os.environ.get("MODOPS_FORMAL_SAVES_BASELINE")
                if supplied:
                    try:
                        same = (Path(supplied).is_absolute()
                                and os.path.normcase(str(Path(supplied).resolve())) == os.path.normcase(str(path)))
                    except (OSError, ValueError, RuntimeError):
                        same = False
                    if not same:
                        raise Stop("FORMAL_BASELINE_SOURCE_MISMATCH")
                present = api.ni_lookup(path)
                if present == "unknown" or supplied and present == "absent":
                    raise Stop("FORMAL_BASELINE_INVALID")
                configured = present != "absent"
                source = ("environment" if supplied else "known_folder") if configured else "none"
        except (Stop, OSError, ValueError, api.ModopsError) as exc:
            if isinstance(exc, Stop) and exc.code == "FORMAL_BASELINE_SOURCE_MISMATCH":
                raise
            raise Stop("FORMAL_BASELINE_INVALID") from exc
        return private, path, configured, source

    def __init__(self, toolkit_root, baseline, *, check):
        self.check = check
        self.private, self.path, self.configured, self.source = self.baseline_source(toolkit_root, baseline)
        self.roots, self.expected, self.raw, self.cloud_tags = [], {}, None, {}
        self.last = {"status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 0}
        if not self.configured:
            return
        try:
            reader = api._TfRun()
            reader.tick = check
            self.roots, self.raw = self.baseline_read(reader, self.path)
            self.roots = [self.path_check(str(root)) for root in self.roots]
            value = api.tf_json(reader, self.raw, "formal-save baseline", bom=True)
            files = value.get("files")
            if (not isinstance(files, list) or len(files) > 200000 or type(value.get("count")) is not int
                    or value["count"] != len(files)):
                raise ValueError("baseline files")
            for row in files:
                check()
                if not isinstance(row, dict) or not isinstance(row.get("path"), str):
                    raise ValueError("baseline file")
                path = self.path_check(row["path"], directory=False)
                key = api._acq_key(path)
                tag = row.get("local_resident_cloud_reparse_tag")
                if tag is not None:
                    if not isinstance(tag, str) or not re.fullmatch(r"0x[0-9a-fA-F]{8}", tag):
                        raise ValueError("baseline cloud tag")
                    self.cloud_tags[key] = int(tag, 16)
                if api.ni_lookup(path) != "absent" and not formal_safe(formal_stat(path), cloud_tag=self.cloud_tags.get(key)):
                    raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
                size, sha = row.get("bytes"), row.get("sha256")
                if (key in self.expected or not any(path != r and api._acq_within(path, r) for r in self.roots)
                        or "bytes" in row and (type(size) is not int or size < 0)
                        or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", sha)):
                    raise ValueError("baseline file binding")
                self.expected[key] = (size, sha.lower())
        except (OSError, ValueError, KeyError, TypeError, api.ModopsError):
            raise Stop("FORMAL_BASELINE_INVALID") from None
        self.verify()

    def verify(self):
        try:
            self.check()
            if not self.configured:
                if api.ni_lookup(self.path) != "absent" or api.ni_lookup(self.private) != "absent":
                    raise Stop("FORMAL_SAVE_CHANGED")
                self.last = {"status": "NOT_CONFIGURED", "baseline_sha256": None, "files": 0}
                return copy.deepcopy(self.last)
            reader = api._TfRun()
            reader.tick = self.check
            if api.tf_read(reader, self.path, api.TF_JSON_LIMIT, "formal-save baseline", "formal_baseline") != self.raw:
                raise Stop("FORMAL_SAVE_CHANGED")
            current, visited, count = {}, set(), 0
            pending = list(self.roots)
            while pending:
                self.check()
                root = checked_path(pending.pop(), absent=True, formal=True)
                if api.ni_lookup(root) == "absent":
                    continue
                key = api._acq_key(root)
                if key in visited:  # overlapping declared roots are not double-counted
                    continue
                visited.add(key)
                with os.scandir(root) as entries:
                    for entry in entries:
                        self.check()
                        count += 1
                        if count > 200000:
                            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
                        api.ni_member(entry.name, "formal-save member")
                        path = root / entry.name
                        st = entry.stat(follow_symlinks=False)
                        if not formal_safe(st, directory=stat.S_ISDIR(st.st_mode)):
                            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
                        # The root is already resolved. Do not follow a member's
                        # reparse point just to look up its baseline tag.
                        member_key = os.path.normcase(str(path))
                        tag = self.cloud_tags.get(member_key)
                        if not formal_safe(st, directory=stat.S_ISDIR(st.st_mode), cloud_tag=tag):
                            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
                        if stat.S_ISDIR(st.st_mode):
                            pending.append(path)
                            continue
                        before = plain_file(path, formal=True, cloud_tag=tag)
                        sha, size = hashlib.sha256(), 0
                        with path.open("rb") as stream:
                            opened = os.fstat(stream.fileno())
                            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                                raise Stop("FORMAL_SAVE_CHANGED")
                            while True:
                                self.check()
                                block = stream.read(1 << 20)
                                if not block:
                                    break
                                size += len(block)
                                if size > before.st_size:
                                    raise Stop("FORMAL_SAVE_CHANGED")
                                sha.update(block)
                            after = os.fstat(stream.fileno())
                        again = plain_file(path, formal=True, cloud_tag=tag)
                        attrs = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
                        if size != before.st_size or any(getattr(s, k) != getattr(before, k) for s in (after, again) for k in attrs):
                            raise Stop("FORMAL_SAVE_CHANGED")
                        current[member_key] = (size, sha.hexdigest())
            if (set(current) != set(self.expected) or any(current[k][1] != v[1] or v[0] is not None and current[k][0] != v[0]
                                                        for k, v in self.expected.items())):
                raise Stop("FORMAL_SAVE_CHANGED")
            self.last = {"status": "PASS", "baseline_sha256": digest(self.raw), "files": len(current)}
            return copy.deepcopy(self.last)
        except Stop as exc:
            self.last = {"status": "CHANGED" if exc.code == "FORMAL_SAVE_CHANGED" else "UNVERIFIED",
                         "baseline_sha256": digest(self.raw) if self.raw is not None else None, "files": len(self.expected)}
            if exc.code in ("AUTOPILOT_PATH_UNSAFE", "AUTOPILOT_FILE_UNSAFE"):
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED") from exc
            raise
        except (OSError, ValueError, api.ModopsError):
            self.last = {"status": "UNVERIFIED", "baseline_sha256": digest(self.raw) if self.raw is not None else None,
                         "files": len(self.expected)}
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED") from None


class TargetObservation:
    """Bounded metadata observation, never a read of target file contents.

    Non-owned rows bind path/type/size/mtime/identity/link count. Structural
    parents of owned or excluded children bind identity only: our own child
    writes change their size/mtime/link count. Their children are still scanned.
    Only the exact live lease scope and configured download trees are omitted.
    """
    SCHEMA = "modops.autopilot-target-observation.v1"
    MAX_ENTRIES = 1000000

    @classmethod
    def scan(cls, root, check, *, trees=(), files=(), containers=(), mutable=(), rows=False):
        sha, count, total, visited = hashlib.sha256(), 0, 0, 1
        listing = [] if rows else None  # S5a-3: the canonical rows themselves, same order; the digest and the default return are unchanged
        trees, files, containers, mutable = set(trees), set(files), set(containers), set(mutable)
        attrs = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_nlink")
        def stamp(st, names=attrs):
            return tuple(getattr(st, k) for k in names)
        def add(row):
            nonlocal count
            count += 1
            sha.update(canonical(row))
            sha.update(b"\n")
            if listing is not None:
                listing.append(row)
        path = root
        try:
            plain_chain(root)
            pending = [(root, None, None)]
            while pending:
                check()
                path, original, expected_type = pending.pop()
                rel = path.relative_to(root).as_posix()
                if rel in files:
                    continue  # the exact lease lock is verified separately
                st = path.lstat()
                if api._acq_is_link(st):
                    raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                if expected_type is not None and stat.S_IFMT(st.st_mode) != expected_type:
                    raise Stop("AUTOPILOT_TARGET_CHANGED")
                if original is not None:
                    before, names = original
                    if stamp(st) != before:
                        if rel not in mutable or stamp(st, ("st_dev", "st_ino")) != before[:2]:
                            raise Stop("AUTOPILOT_TARGET_CHANGED")
                        with os.scandir(path) as entries:
                            current = set()
                            for entry in entries:
                                check()
                                child = (path / entry.name).relative_to(root).as_posix()
                                if child not in trees and child not in files and child not in containers:
                                    current.add(entry.name)
                                if len(current) > cls.MAX_ENTRIES:
                                    raise Stop("CAP_REACHED", "CAP_REACHED", 3, details={"bound": "target_entries", "limit": cls.MAX_ENTRIES})
                        if current != names:
                            raise Stop("AUTOPILOT_TARGET_CHANGED")
                    continue
                if stat.S_ISDIR(st.st_mode):
                    if rel in trees:
                        continue
                    if rel not in containers:
                        add([rel, "dir", *stamp(st, ("st_dev", "st_ino") if rel in mutable else attrs)])
                    before = stamp(st)
                    children, keys, names = [], set(), set()
                    with os.scandir(path) as entries:
                        for entry in entries:
                            check()
                            child = (path / entry.name).relative_to(root).as_posix()
                            if child in files:
                                continue
                            if child not in trees:
                                visited += 1
                                if visited > cls.MAX_ENTRIES:
                                    raise Stop("CAP_REACHED", "CAP_REACHED", 3, details={"bound": "target_entries", "limit": cls.MAX_ENTRIES})
                            if len(api.ni_member(entry.name, "target activity member")) != 1:
                                raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                            key = api.ni_key(entry.name)
                            if key in keys:
                                raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                            keys.add(key)
                            if child not in containers and child not in trees:
                                names.add(entry.name)
                            try:
                                kind = stat.S_IFMT(entry.stat(follow_symlinks=False).st_mode)
                            except (FileNotFoundError, NotADirectoryError):
                                raise Stop("AUTOPILOT_TARGET_CHANGED") from None
                            children.append((path / entry.name, kind))
                    pending.append((path, (before, names), stat.S_IFDIR))
                    pending.extend((p, None, kind) for p, kind in sorted(children, key=lambda row: row[0].name, reverse=True))
                    continue
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or rel in trees or rel in containers:
                    raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                check()
                again = path.lstat()
                if api._acq_is_link(again):
                    raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                if not stat.S_ISREG(again.st_mode):
                    raise Stop("AUTOPILOT_TARGET_CHANGED")
                if again.st_nlink != 1:
                    raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                if stamp(again) != stamp(st):
                    raise Stop("AUTOPILOT_TARGET_CHANGED")
                total += st.st_size
                add([rel, "file", *stamp(st)])
        except (FileNotFoundError, NotADirectoryError):
            raise Stop("AUTOPILOT_TARGET_CHANGED" if path != root else "AUTOPILOT_ACTIVITY_UNKNOWN") from None
        except (OSError, ValueError, api.ModopsError):
            raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN") from None
        return {"schema": cls.SCHEMA, "sha256": sha.hexdigest(), "entries": count, "bytes": total, **({"rows": listing} if rows else {})}

    @classmethod
    def validate(cls, value):
        api.toolkit_sibling("autonomy_synth").obj(value, ("schema", "sha256", "entries", "bytes"))
        if (value["schema"] != cls.SCHEMA or not api.toolkit_sibling("autonomy")._hex(value["sha256"])
                or type(value["entries"]) is not int or not 1 <= value["entries"] <= cls.MAX_ENTRIES
                or type(value["bytes"]) is not int or value["bytes"] < 0):
            raise ValueError("target observation")


class DownloadsPreflight:
    """Read-only production observations, not exclusive ownership or authorization.

    No run/target/consent file is written here. OwnedSession binds these
    observations durably and acquires run ownership before RunJournal.create.
    Existing-profile timestamps detect activity, NOT a substitute for that lock.
    """
    @classmethod
    def inspect(cls, run, downloads, target, trial, runtime, *, series_spent=None, runtime_request=None):
        self = cls()
        self.runtime_request = copy.deepcopy(runtime_request)  # S5a-0b: None, or exactly {"observed_launch": True} (run schema v3)
        self.runtime_plan = self.runtime_refusal = None
        autonomy = api.toolkit_sibling("autonomy")
        self.toolkit = checked_path(Path(autonomy.__file__).resolve().parents[1])
        self.snapshot = autonomy.status()  # exactly one coordinator snapshot
        paths = self.snapshot.get("code_paths", {})
        disabled = {k: paths.get(k, {}).get("reason", "MISSING") for k in ("autopilot", "automated_review", "network_capture")
                    if paths.get(k, {}).get("honoured") is not True}
        if disabled:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details=disabled)
        if runtime_request is not None:
            # Table P rows P0 and P1. P0: a launch run is a separate single run, never a series member. P1 (after the three-path check above,
            # which is unchanged): the observed_launch code path must be honoured and exemption rule v1 bound (below, once the policy is read).
            if (not isinstance(runtime_request, dict) or set(runtime_request) != {"observed_launch"}
                    or runtime_request["observed_launch"] is not True):
                raise Stop("AUTOPILOT_INPUT_INVALID")
            if series_spent is not None:
                raise Stop("AUTOPILOT_ARGS_CONFLICT")
            state = paths.get("observed_launch", {})
            if state.get("honoured") is not True:
                raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details={"observed_launch": state.get("reason", "MISSING")})
        try:
            self.policy = autonomy.load_policy(self.toolkit / autonomy.POLICY_PATH)
            if runtime_request is not None:
                self.rule_binding()
            self.series_spent = copy.deepcopy(series_spent)
            self.caps = policy_caps(self.policy, self.series_spent)
            self.run = checked_path(run, absent=True)
            self.downloads, self.target = checked_path(downloads), checked_path(target)
            if api.launch_restore_pending(self.target):  # U1 (S5a-0a): a pending launch-restore marker refuses every new run
                raise Stop("AUTOPILOT_LAUNCH_RESTORE_PENDING")
            self.target_spelling = Path(os.path.abspath(target))  # lexical only, for MO2 download ancestry
            self.inputs = {"downloads": str(self.downloads), "target": str(self.target), "trial": trial, "runtime": runtime}
            RunJournal.bindings(self.snapshot, self.policy, self.inputs)
            owner_pins(self.policy[1]["owner_pins"])
            routes = self.policy[1]["acquisition"]["routes"]
            if "nexus_premium" in routes or "nexus_present" not in routes:
                raise Stop("ROUTE_WOULD_FETCH", "ROUTE_WOULD_FETCH", 3)
            local = autonomy._local_appdata()
            if local is None or not local.is_absolute():
                raise Stop("AUTOPILOT_STOP_UNREADABLE")
            self.font_row = None
            if autonomy.font_rows(self.policy[1]):
                # Local selection is never a policy amendment: invalid/unknown rows refuse
                # before the first run or target write, without changing consent bindings.
                try:
                    self.font_row = api.toolkit_sibling("font_store").selected_id(self.policy[1])
                except api.ModopsError as exc:
                    raise Stop(exc.code) from None
            self.launcher_stop = checked_path(Path(local) / "SkyrimModOps", absent=True) / "autopilot.stop"
            self.deadline = time.monotonic() + self.caps["stage_wall_seconds"]
            self.tick()
            for sub in ("mods", "profiles"):
                checked_path(self.target / sub)
            self.modlists = self.modlist_stamps()
            self.ini = self.read_ini()
            self.mo2_downloads = self.download_directory()
            try:
                game = api.mo2_game_dir(self.target)
            except OSError:
                self.ini_changed()
            if game is None or not game.is_absolute():
                raise Stop("AUTOPILOT_GAME_UNKNOWN")
            self.game = checked_path(game)
            require_no_stage_pending(self, action="startup")  # before any run/target ownership
            self.game_data = checked_path(self.game / "Data")
            if self.read_ini() != self.ini:
                self.ini_changed()
            # Bind the checkout or fixed launcher baseline once. Neither a later
            # environment change nor a new resolver result may redirect protection.
            self.formal = FormalSaves(self.toolkit, api.FORMAL_BASELINE, check=self.tick)
            protected = api.ni_protected_roots(self.target)
            def saves_folder_in_a_root(path):
                # _acq_within resolves both spellings: the unresolved Documents path is walked root down first (the formal rule, which refuses
                # every junction and symbolic link and admits only a resident cloud entry), so a link in its ancestry is refused before it is followed.
                # With roots the formal rule also refuses a recall or offline bit that the link rule would admit: this fails closed and is accepted.
                checked_path(path, absent=True, formal=True)
                return any(api._acq_within(root, path) for root in self.formal.roots)
            self.formal_protected = set(self.formal.roots) | {
                path for label, path in protected if label == "the game's saves and settings folder"
                and self.formal.roots and saves_folder_in_a_root(path)}
            self.protected = [(label, self.protected_path(path)) for label, path in protected]
            if self.mo2_downloads is not None:
                self.protected.append(("MO2 downloads", self.mo2_downloads))
            self.protected += [("downloads", self.downloads), ("toolkit", self.toolkit), ("target game", self.game),
                               ("baseline folder", self.formal.path.parent), *(('formal saves', p) for p in self.formal.roots)]
            self.root_check()
            plain_chain(self.run.parent)
            if api.ni_lookup(self.run) != "absent" and any(self.run.iterdir()):
                raise Stop("AUTOPILOT_RUN_NOT_EMPTY")
            # With a spent baseline every disk shortfall, from exhaustion to a
            # remainder below the minimal reservation, is refused after the summary
            # guard, in __enter__, rather than losing the guarded refusal here.
            if (self.series_spent is None
                    and 2 * RUN_LIMIT + len(RUN_MARKER_BYTES) > self.caps["disk_bytes"]):
                raise cap_reached("disk_bytes", self.caps["disk_bytes"])
            with offline_seven_zip():
                pass
            self.check()
            self.defaults = default_plugin_slots(self.game_data, self.tick)
            self.target_folders = TargetOwnership.entries_for(self)
            if set(self.target_folders["profiles"]) != set(self.modlists):
                self.target_changed()
            self.target_observation = self.target_activity()
            if self.runtime_request is not None:
                self.runtime_plan, self.runtime_refusal = observed_launch_table(self)  # P2-P24, once; never recomputed
            self.observed = PreflightEvidence.observation(self)
            self.deadline = None  # journal owns subsequent per-stage deadlines
            return self
        except (OSError, ValueError, TypeError, api.ModopsError) as exc:
            raise Stop("AUTOPILOT_PREFLIGHT_INVALID", details={"cause": getattr(exc, "code", type(exc).__name__)}) from None

    def rule_binding(self):
        """P1, second half: the policy key, EXEMPTION_RULE_SHA256 and the bytes of the rule document must name one rule. A null key refuses."""
        key = self.policy[1].get("observed_launch_exemption_rule_sha256")
        reason = None
        try:
            actual = api.exemption_rule_digest(self.toolkit)
        except (OSError, ValueError):
            actual = None
        if key is None:
            reason = "EXEMPTION_RULE_UNBOUND"
        elif key != api.EXEMPTION_RULE_SHA256:
            reason = "EXEMPTION_RULE_POLICY_MISMATCH"
        elif actual != api.EXEMPTION_RULE_SHA256:
            reason = "EXEMPTION_RULE_DOCUMENT_MISMATCH"
        if reason is not None:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details={"observed_launch": reason})

    def download_directory(self):
        def spelling(text):
            normalized = text.replace("\\", "/")
            parts = [part for part in normalized.split("/") if part]
            if (normalized.startswith(("//?/", "//./", "//??/"))
                    or normalized.startswith("//") and parts and parts[0] in ("?", ".", "??")):
                raise Stop("AUTOPILOT_ROOT_OVERLAP")
            components = (part for part in parts if not re.fullmatch(r"[A-Za-z]:", part))
            if any(re.search(r"~[0-9]", part) or part not in (".", "..") and part.endswith((".", " "))
                   or ":" in part for part in components):
                raise Stop("AUTOPILOT_ROOT_OVERLAP")
        def setting(name):
            values = re.findall(r"^" + name + r"=(.*?)\r?$", self.ini.decode("utf-8-sig"), re.M)
            if len(values) > 1:
                raise Stop("AUTOPILOT_PREFLIGHT_INVALID")
            text = values[0].strip('"') if values else ""
            if text.startswith("@ByteArray(") and text.endswith(")"):
                text = text[11:-1]
            spelling(text)
            text = text.replace("\\\\", "\\")  # QSettings unescape precedes classification too
            spelling(text)
            return text
        base = Path(setting("base_directory") or self.target)
        if not base.is_absolute():
            base = self.target / base
        text = (setting("download_directory") or "%BASE_DIR%/downloads").replace("%BASE_DIR%", str(base))
        path = Path(text)
        if not path.is_absolute():
            path = self.target / path
        spelling(str(path))
        path = Path(os.path.abspath(path))  # lexical only: no outside-target filesystem access
        key = os.path.normcase(str(path))
        def within(inner, outer):
            return inner == outer or inner.startswith(outer.rstrip("\\/") + os.sep)
        if any(within(os.path.normcase(str(target)), key) for target in (self.target, self.target_spelling)):
            raise Stop("AUTOPILOT_TARGET_PROTECTED")
        if not within(key, os.path.normcase(str(self.target))):
            return None
        if "%" in text:
            raise Stop("AUTOPILOT_PREFLIGHT_INVALID")
        path = checked_path(path, absent=True)
        if path == self.target:
            raise Stop("AUTOPILOT_TARGET_PROTECTED")
        return path

    def protection_tick(self):
        # Formal protection must still run after STOP or an owner-activity refusal.
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")

    def tick(self):
        check_stops(self.run, self.launcher_stop)
        checked_path(self.launcher_stop.parent, absent=True)
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3,
                       details={"bound": "stage_wall_seconds", "limit": self.caps["stage_wall_seconds"]})

    def protected_path(self, path, *, absent=True):
        # Only baseline-declared save roots and their chain get the cloud exception.
        if path in self.formal_protected:
            return checked_path(path, absent=absent, formal=True)
        return checked_path(path, absent=absent)

    def root_check(self):
        named = [("run", self.run), ("downloads", self.downloads), ("target", self.target), *self.protected]
        api.ni_named_spelling(named)  # lexical only: ni_named_roots resolves, so it runs after the walks below
        # Resolve each root in this observation once, after checking its complete
        # ancestry. Containment below uses these fresh canonical keys, not a
        # second filesystem resolution for every pair. Nothing is cached across
        # guard calls: a new reparse, alias or missing input must still refuse.
        resolved = {path: os.path.normcase(str(self.protected_path(path, absent=path not in (self.downloads, self.target))))
                    for path in dict.fromkeys(path for _, path in named)}
        api.ni_named_roots(named)  # resolves every root: only now, after protected_path walked each of them root down
        def within(inner, outer):
            return inner == outer or inner.startswith(outer.rstrip("\\/") + os.sep)
        for _, path in self.protected:
            if within(resolved[self.run], resolved[path]) or within(resolved[path], resolved[self.run]):
                raise Stop("AUTOPILOT_ROOT_OVERLAP")
        api.ni_protected_ancestry_guard((self.run, *self.run.parents), "AUTOPILOT", "run")
        # A configured target is not permission to install into downloads, the
        # toolkit/game, or a broadly declared formal-save root. Existing profile
        # save subfolders are allowed: the installer never touches old profiles.
        bounds = [self.downloads, self.toolkit, self.game, self.formal.path.parent, *self.formal.roots]
        if self.mo2_downloads is not None:
            bounds.append(self.mo2_downloads)
        for root in bounds:
            if root not in resolved:
                resolved[root] = os.path.normcase(str(checked_path(root, absent=True)))
        for part in ("mods", "modops", "profiles"):
            dest = os.path.normcase(str(checked_path(self.target / part, absent=True)))
            for root in bounds:
                if within(dest, resolved[root]) or part != "profiles" and within(resolved[root], dest):
                    raise Stop("AUTOPILOT_TARGET_PROTECTED")

    def modlist_stamps(self, *, check=None):
        check = check or self.tick
        result = {}
        root = self.target / "profiles"
        plain_chain(root)
        for i, profile in enumerate(root.iterdir()):
            check()
            if i >= 10000:
                raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
            plain_chain(profile)
            path = profile / "modlist.txt"
            if api.ni_lookup(path) == "absent":
                result[profile.name] = None
            else:
                st = plain_file(path)
                result[profile.name] = tuple(getattr(st, k) for k in ("st_dev", "st_ino", "st_size", "st_mtime_ns"))
        return result

    def owner_active(self, *, final=False, check=None):
        processes = owner_processes()
        current = self.modlist_stamps(check=check or (self.protection_tick if final else self.tick))
        # Cheap per-boundary observations; non-owned metadata is scanned only
        # at preflight, immediately before install dispatch, and at closure.
        return bool(processes) or any(current.get(k) != v or k not in current for k, v in self.modlists.items())

    def ini_changed(self):
        if self.owner_active():
            raise Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        raise Stop("AUTOPILOT_INPUTS_CHANGED")

    def read_ini(self):
        bound = hasattr(self, "ini")
        if bound and self.owner_active():
            raise Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        try:
            raw = api.tf_read(api._TfRun(), self.target / "ModOrganizer.ini", api.NI_INI_LIMIT, "MO2 configuration", "mo2")
        except (OSError, api.ModopsError) as exc:
            if bound or getattr(exc, "code", None) == "TRIALFEEDBACK_INPUT_CHANGED":
                self.ini_changed()
            raise  # first-read missing/size/access refusals retain their cause
        if not bound and self.owner_active():
            raise Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        return raw

    def bound_font_row(self):
        try:
            selected = api.toolkit_sibling("font_store").selected_id(self.policy[1])
        except api.ModopsError as exc:
            raise Stop(exc.code) from None
        if selected != self.font_row:
            raise Stop("FONT_SELECTION_CHANGED")
        return self.font_row

    def check(self):
        self.tick()
        if self.font_row is not None:
            self.bound_font_row()
        self.root_check()
        if self.read_ini() != self.ini:
            self.ini_changed()

    def target_changed(self, *, final=False, check=None):
        if check is not None:
            check()
        active = self.owner_active(final=final, **({"check": check} if check is not None else {}))
        if check is not None:
            check()
        if active:
            raise Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
        raise Stop("AUTOPILOT_TARGET_CHANGED")

    def activity_scope(self, lease=None):
        """The scan scope of every observation of the target against the preimage: the lease's trees, lock and containers, the downloads trees inside the target
        and the folders whose stamps may change with them."""
        scope = lease.activity_scope() if lease is not None else {}
        trees = list(scope.get("trees", ()))
        mutable = {".", "mods", "profiles", "modops", "modops/new-installs"}
        for path in (self.downloads, self.mo2_downloads):
            if path is not None and path != self.target and api._acq_within(path, self.target):
                trees.append(path.relative_to(self.target).as_posix())
                mutable.update(p.relative_to(self.target).as_posix() for p in path.parents
                               if p == self.target or api._acq_within(p, self.target))
        scope.update(trees=trees, mutable=mutable)
        return scope

    def target_activity(self, lease=None, *, final=False, deadline=None):
        # Closure must still observe the target after STOP. Caps during closure
        # are fatal because the target cannot be finalized unverified.
        previous = self.deadline
        limit = time.monotonic() + self.caps["stage_wall_seconds"]
        self.deadline = min(value for value in (previous, deadline, limit) if value is not None)
        def tick():
            if time.monotonic() > self.deadline:
                raise Stop("CAP_REACHED", "HARD_STOP" if final else "CAP_REACHED", 1 if final else 3,
                           details={"bound": "stage_wall_seconds", "limit": self.caps["stage_wall_seconds"]})
            if not final:
                self.tick()
        try:
            scope = self.activity_scope(lease)
            current = TargetObservation.scan(self.target, tick, **scope)
            if lease is not None and lease.phase in ("held", "installing", "installed"):
                lease.verify_lock()
            if hasattr(self, "target_observation") and current != self.target_observation:
                raise Stop("AUTOPILOT_TARGET_CHANGED")
            return current
        except Stop as exc:
            if exc.code == "AUTOPILOT_TARGET_CHANGED":
                self.target_changed(final=final, check=tick)
            elif final and exc.code == "CAP_REACHED":
                raise Stop("CAP_REACHED", details=exc.details) from exc
            raise
        finally:
            self.deadline = previous

    def before_mutation(self):
        self.check()
        # Identity is checked separately by the caller, outside RunJournal.protect.
        return self._formal_verify(final=False)

    def completion(self):
        return self._formal_verify(final=True)

    def _formal_verify(self, *, final):
        # Failure sealing still checks saves after STOP, but never without a bound.
        previous, check = self.deadline, self.formal.check
        self.deadline = time.monotonic() + self.caps["stage_wall_seconds"]
        self.formal.check = self.protection_tick if final else self.tick
        try:
            return self.formal.verify()
        finally:
            self.deadline, self.formal.check = previous, check


class PreflightEvidence:
    """Immutable observations, not a replacement snapshot or resume authorization.

    Only listed bytes are read. Comparison with the original observation happens
    before live rechecking, so a new baseline/target cannot silently become the
    preimage of an interrupted run. RunJournal.protect records actual subsequent
    observations; a baseline preimage alone is not terminal protection proof.
    """
    SCHEMA = "modops.autopilot-preflight.v2"
    SCHEMA_V3 = "modops.autopilot-preflight.v3"  # only with run schema v3: v2 plus the frozen runtime_plan (S5a-0b)

    @staticmethod
    def observation(preflight):
        p = preflight
        roots = {k: getattr(p, k) for k in ("downloads", "target", "toolkit", "game", "game_data")}
        roots.update(mods=p.target / "mods", profiles=p.target / "profiles", run_parent=p.run.parent)
        identities = {}
        for name, path in roots.items():
            plain_chain(path)
            identities[name] = {"path": str(path), "identity": api.ni_file_id(path)}
        v3 = declared_request(p) is not None
        return {"schema": PreflightEvidence.SCHEMA_V3 if v3 else PreflightEvidence.SCHEMA, "inputs": copy.deepcopy(p.inputs), "run": str(p.run),
                "policy_sha256": digest(p.policy[0]), "consent_sha256": p.snapshot["consent_sha256"],
                "roots": identities, "launcher_stop": str(p.launcher_stop),
                "protected": [[label, str(path)] for label, path in p.protected],
                "ini_sha256": digest(p.ini), "default_plugins": copy.deepcopy(p.defaults),
                "target_folders": copy.deepcopy(p.target_folders), "target_observation": copy.deepcopy(p.target_observation),
                "modlists": {k: list(v) if v is not None else None for k, v in p.modlists.items()},
                "formal": {"path": str(p.formal.path), "configured": p.formal.configured, "source": p.formal.source,
                           "roots": [str(r) for r in p.formal.roots],
                           "baseline_sha256": digest(p.formal.raw) if p.formal.raw is not None else None,
                           "files": len(p.formal.expected)},
                **({"runtime_plan": copy.deepcopy(p.runtime_plan)} if v3 else {})}

    @classmethod
    def publish(cls, preflight, artifacts, prefix):
        preflight.before_mutation()
        if (artifacts.root != preflight.run or artifacts.caps != policy_caps(preflight.policy, preflight.series_spent)
                or artifacts.series_spent != preflight.series_spent):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        doc = copy.deepcopy(preflight.observed)
        if doc != cls.observation(preflight):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        refusal = getattr(preflight, "runtime_refusal", None)
        if isinstance(refusal, dict):
            # A Table P refusal: the run exists, so the variable reasons go into a listed document that the failed row binds as its evidence.
            rel = prefix + "/" + RUNTIME_REFUSAL_NAME
            artifacts.json(rel, runtime_refusal_document(refusal), "preflight")
            stop = Stop(refusal["code"], refusal["terminal"], refusal["exit"], details=copy.deepcopy(refusal["details"]))
            stop.evidence = rel
            raise stop
        artifacts.put(prefix + "/policy.json", preflight.policy[0], "preflight")
        artifacts.put(prefix + "/ModOrganizer.ini", preflight.ini, "preflight")
        if hasattr(preflight, "supported_machine"):
            artifacts.json(prefix + "/machine-identity.json", preflight.supported_machine, "preflight")
        if preflight.formal.raw is not None:
            artifacts.put(prefix + "/formal-baseline.json", preflight.formal.raw, "preflight")
        rel = prefix + "/preflight.json"
        artifacts.json(rel, doc, "preflight")
        cls.verify(preflight, artifacts, rel)
        return rel

    @classmethod
    def read(cls, artifacts, rel, run_schema=None):
        """`run_schema` is the schema of the run that listed the evidence: v3 accepts only preflight evidence v3, and run v1/v2 (the default,
        None) accept only evidence v2 (INTEG-12). Any other run schema refuses."""
        if run_schema not in (None, RUN_SCHEMA, "modops.autopilot-run.v2", RUN_SCHEMA_V3):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        v3 = run_schema == RUN_SCHEMA_V3
        doc = _decode(artifacts.read(rel))
        parent = rel.rsplit("/", 1)[0]
        syn = api.toolkit_sibling("autonomy_synth")
        try:
            syn.obj(doc, ("schema", "inputs", "run", "policy_sha256", "consent_sha256", "roots", "launcher_stop",
                          "protected", "ini_sha256", "default_plugins", "target_folders", "target_observation", "modlists", "formal")
                    + (("runtime_plan",) if v3 else ()))
            TargetObservation.validate(doc["target_observation"])
            if doc["schema"] != (cls.SCHEMA_V3 if v3 else cls.SCHEMA) or doc["run"] != str(artifacts.root):
                raise ValueError("preflight binding")
            if v3:
                runtime_plan_check(doc["runtime_plan"], doc["inputs"])
            policy_raw = artifacts.read(parent + "/policy.json")
            policy = _decode(policy_raw)
            snapshot = {k: doc[k] for k in ("policy_sha256", "consent_sha256")}
            snapshot["code_paths"] = {k: {"honoured": True} for k in ("autopilot", "automated_review", "network_capture")}
            # Shape/digest validation only, never a status() snapshot or grant.
            RunJournal.bindings(snapshot, (policy_raw, policy), doc["inputs"])
            if (effective_caps(policy["caps"], artifacts.series_spent) != artifacts.caps
                    or digest(artifacts.read(parent + "/ModOrganizer.ini")) != doc["ini_sha256"]):
                raise ValueError("preflight bytes")
            keys = ("downloads", "target", "toolkit", "game", "game_data", "mods", "profiles", "run_parent")
            syn.obj(doc["roots"], keys)
            for name, row in doc["roots"].items():
                syn.obj(row, ("path", "identity"))
                if (not isinstance(row["path"], str) or not Path(row["path"]).is_absolute()
                        or not isinstance(row["identity"], list) or len(row["identity"]) != 2
                        or any(type(v) is not int or v < 0 for v in row["identity"])):
                    raise ValueError("root identity")
            root = lambda name: Path(doc["roots"][name]["path"])
            if (any(str(root(k)) != doc["inputs"][k] for k in ("downloads", "target"))
                    or root("mods") != root("target") / "mods" or root("profiles") != root("target") / "profiles"
                    or root("game_data") != root("game") / "Data" or root("run_parent") != artifacts.root.parent
                    or not isinstance(doc["launcher_stop"], str) or not Path(doc["launcher_stop"]).is_absolute()
                    or not isinstance(doc["protected"], list) or any(not isinstance(r, list) or len(r) != 2
                       or any(not isinstance(v, str) or not v for v in r) or not Path(r[1]).is_absolute() for r in doc["protected"])
                    or not isinstance(doc["default_plugins"], dict) or not isinstance(doc["modlists"], dict)):
                raise ValueError("preflight paths")
            defaults = doc["default_plugins"]
            syn.obj(defaults, ("counts", "plugins"))
            syn.obj(defaults["counts"], ("full_plugins", "light_plugins"))
            if (any(type(v) is not int or not 0 <= v <= api.NEW_PLAN_ENGINE[k] for k, v in defaults["counts"].items())
                    or not isinstance(defaults["plugins"], list) or len(defaults["plugins"]) > sum(api.NEW_PLAN_ENGINE.values())):
                raise ValueError("default plugins")
            seen, counts = set(), {"full_plugins": 0, "light_plugins": 0}
            for row in defaults["plugins"]:
                syn.obj(row, ("name", "light"))
                if (len(api.ni_member(row["name"], "default plugin")) != 1 or type(row["light"]) is not bool
                        or api.name_key(row["name"]) in seen or Path(row["name"]).suffix.lower() not in (".esm", ".esp", ".esl")):
                    raise ValueError("default plugin")
                seen.add(api.name_key(row["name"]))
                counts["light_plugins" if row["light"] else "full_plugins"] += 1
            if counts != defaults["counts"] or not {api.name_key(n) for n in api.BASE_MASTERS} <= seen:
                raise ValueError("default counts")
            syn.obj(doc["target_folders"], ("mods", "profiles"))
            for rows in doc["target_folders"].values():
                if not isinstance(rows, dict) or len(rows) > 10000:
                    raise ValueError("target folders")
                for name, identity in rows.items():
                    if (len(api.ni_member(name, "target folder")) != 1 or not isinstance(identity, list) or len(identity) != 2
                            or any(type(v) is not int or v < 0 for v in identity)):
                        raise ValueError("target folder identity")
            if set(doc["target_folders"]["profiles"]) != set(doc["modlists"]):
                raise ValueError("profile observation raced")
            for name, stamp in doc["modlists"].items():
                if len(api.ni_member(name, "profile")) != 1 or stamp is not None and (
                        not isinstance(stamp, list) or len(stamp) != 4 or any(type(v) is not int or v < 0 for v in stamp)):
                    raise ValueError("modlist stamps")
            formal = doc["formal"]
            syn.obj(formal, ("path", "configured", "source", "roots", "baseline_sha256", "files"))
            project_baseline = root("toolkit") / "private-evidence/project-final/runtime-preflight/FORMAL-SAVES.json"
            if (not isinstance(formal["path"], str) or not Path(formal["path"]).is_absolute()
                    or formal["source"] not in ("checkout", "known_folder", "environment", "none")
                    or (formal["source"] == "none") != (formal["configured"] is False)
                    or (formal["source"] == "checkout") != (os.path.normcase(formal["path"]) == os.path.normcase(str(project_baseline)))
                    or type(formal["configured"]) is not bool or type(formal["files"]) is not int
                    or not 0 <= formal["files"] <= 200000 or not isinstance(formal["roots"], list)
                    or any(not isinstance(r, str) or not Path(r).is_absolute() for r in formal["roots"])):
                raise ValueError("formal binding")
            if formal["configured"]:
                raw = artifacts.read(parent + "/formal-baseline.json")
                baseline = api.tf_json(api._TfRun(), raw, "listed formal baseline", bom=True)
                if (digest(raw) != formal["baseline_sha256"] or baseline.get("count") != formal["files"]
                        or baseline.get("roots") != formal["roots"]):
                    raise ValueError("formal preimage")
            elif formal != {"path": formal["path"], "configured": False, "source": "none", "roots": [], "baseline_sha256": None, "files": 0}:
                raise ValueError("unconfigured baseline")
        except (ValueError, KeyError, TypeError, api.ModopsError):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
        return doc

    @classmethod
    def verify(cls, preflight, artifacts, rel):
        run_schema = RUN_SCHEMA_V3 if declared_request(preflight) is not None else None
        if cls.read(artifacts, rel, run_schema) != preflight.observed or preflight.observed != cls.observation(preflight):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        if hasattr(preflight, "supported_machine"):
            bound = _decode(artifacts.read(rel.rsplit("/", 1)[0] + "/machine-identity.json"))
            if bound != preflight.supported_machine:
                raise Stop("AUTOPILOT_INPUTS_CHANGED")
        preflight.check()
        if TargetOwnership.entries_for(preflight) != preflight.target_folders:
            preflight.target_changed()
        autonomy = api.toolkit_sibling("autonomy")
        if autonomy.load_policy(preflight.toolkit / autonomy.POLICY_PATH)[0] != preflight.policy[0]:
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        if default_plugin_slots(preflight.game_data, preflight.tick) != preflight.defaults:
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        return preflight.before_mutation()


class TargetOwnership:
    """Exclusive cooperative MO2 lease using the installer's actual O_EXCL lock.

    Never steals an old lock, even for our PID. A process crash leaves it for
    explicit recovery; PID guessing is not ownership. This does not lock out MO2
    itself, so process/activity/protection checks remain mandatory. It also does
    not acquire the run directory: callers still need the owned lifecycle.
    """
    LOCK_GUIDANCE = ("An interrupted run or another installer holds modops/new-installs/.install-new-modlist.lock; "
                     "autopilot never removes it. A new run on the same target will DEFER with AUTOPILOT_TARGET_LOCKED "
                     "until the user clears that lock after confirming no autopilot or installer is running.")

    def __init__(self, preflight, artifacts):
        if not isinstance(preflight, DownloadsPreflight) or artifacts.root != preflight.run:
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.p, self.a = preflight, artifacts
        self.path = preflight.target / "modops/new-installs" / api.NI_LOCK
        self.raw = canonical({"schema": "modops.autopilot-ownership.v1", "pid": os.getpid(),
                              "run": str(artifacts.root), "token": os.urandom(32).hex()})
        self.identity, self.parents, self.bound, self.borrowed = None, {}, None, None
        self.phase, self._scope = "new", False
        self.entries = None
        self.created_dirs = set()

    @staticmethod
    def entries_for(preflight):
        result = {}
        for sub in ("mods", "profiles"):
            root = preflight.target / sub
            plain_chain(root)
            rows = {}
            with os.scandir(root) as entries:
                for i, entry in enumerate(entries):
                    preflight.tick()
                    if i >= 10000:
                        raise Stop("AUTOPILOT_ACTIVITY_UNKNOWN")
                    if len(api.ni_member(entry.name, "target folder")) != 1:
                        raise Stop("AUTOPILOT_PATH_UNSAFE")
                    path = root / entry.name
                    plain_chain(path)
                    rows[entry.name] = api.ni_file_id(path)
            result[sub] = rows
        return result

    def acquire(self):
        if self.phase != "new":
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        self.p.before_mutation()  # all read-only preconditions before target writes
        check_supported_machine(self.p)
        if self.p.observed != PreflightEvidence.observation(self.p):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        self.entries = copy.deepcopy(self.p.target_folders)
        current = self.entries_for(self.p)
        if self.entries != current:
            self.p.target_changed()
        self.parents = {str(p): api.ni_file_id(p) for p in (self.p.target, self.p.target / "mods", self.p.target / "profiles")}
        if api.ni_lookup(self.path) != "absent":
            raise Stop("AUTOPILOT_TARGET_LOCKED", "DEFER", 4, details={"message": self.LOCK_GUIDANCE})
        self.a.charge(len(self.raw))  # cumulative, durable reservation before O_EXCL
        for path in (self.path.parent.parent, self.path.parent):
            checked_path(path, absent=True)
            if api.ni_lookup(path) == "absent":
                path.mkdir()
                self.created_dirs.add(path.relative_to(self.p.target).as_posix())
            plain_chain(path)
            self.parents[str(path)] = api.ni_file_id(path)
        try:
            with api.ni_create(self.path) as stream:
                st = os.fstat(stream.fileno())
                identity = [st.st_dev, st.st_ino]
                stream.write(self.raw)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            raise Stop("AUTOPILOT_TARGET_LOCKED", "DEFER", 4, details={"message": self.LOCK_GUIDANCE}) from None
        # An incomplete write is never adopted/deleted. Recovery must inspect it.
        self.identity, self.phase = identity, "held"
        try:
            self.check()
        except BaseException:
            self.release()
            raise
        return self

    def verify_lock(self):
        if self.phase not in ("held", "installing", "installed"):
            raise Stop("AUTOPILOT_OWNERSHIP_LOST")
        try:
            for text, identity in self.parents.items():
                path = Path(text)
                plain_chain(path)
                if api.ni_file_id(path) != identity:
                    raise Stop("AUTOPILOT_OWNERSHIP_LOST")
            before = plain_file(self.path)
            if ([before.st_dev, before.st_ino] != self.identity or before.st_size != len(self.raw)
                    or self.path.read_bytes() != self.raw or api.ni_file_id(self.path) != self.identity):
                raise Stop("AUTOPILOT_OWNERSHIP_LOST")
        except (OSError, api.ModopsError):
            raise Stop("AUTOPILOT_OWNERSHIP_LOST") from None

    def check(self):
        self.verify_lock()
        self.p.check()
        current = self.entries_for(self.p)
        if self.phase in ("installing", "installed"):
            for sub, names in self.bound["allowed"].items():
                for name in names:
                    current[sub].pop(name, None)
        if current != self.entries:
            self.p.target_changed()

    def activity_scope(self):
        if self.phase not in ("held", "installing", "installed", "released"):
            return {}
        if self.phase != "released":
            self.verify_lock()
        for text, identity in self.parents.items():
            plain_chain(Path(text))
            if api.ni_file_id(Path(text)) != identity:
                raise Stop("AUTOPILOT_OWNERSHIP_LOST")
        trees = []
        if self.phase in ("installing", "installed", "released") and self.bound is not None:
            trees = [f"{sub}/{name}" for sub, names in self.bound["allowed"].items() for name in names]
            trees.append(self.bound["root"].relative_to(self.p.target).as_posix())
        return {"trees": trees, "containers": self.created_dirs,
                "files": [self.path.relative_to(self.p.target).as_posix()] if self.phase != "released" else []}

    def bind_trial(self, trial):
        self.check()
        if (self.bound is not None or self.phase != "held" or trial.target != self.p.target or trial.a is not self.a
                or trial.trial != self.p.inputs["trial"] or trial.policy[0] != self.p.policy[0]):
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        trial.recheck()
        if trial.plan["assumptions"]["game_runtime"] != self.p.inputs["runtime"]:
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        plan_sha = digest(trial.a.read(trial.paths["plan"]))
        iid = digest(json.dumps([api.NI_RECEIPT, plan_sha, trial.trial, os.path.normcase(str(self.p.target))]).encode("utf-8"))[:12]
        if trial.install != {"install_id": iid, "path": self.path.parent / iid / "receipt.json"}:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        folders, profile = api.ni_names(trial.plan, {r["id"]: r for r in trial.plan["install_inputs"]}, iid, trial.trial)
        allowed = {"mods": list(folders.values()), "profiles": [profile]}
        for sub, names in allowed.items():
            if len({api.name_key(n) for n in names}) != len(names):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            for name in names:
                path = checked_path(self.p.target / sub / name, absent=True)
                if api.ni_lookup(path) != "absent":
                    raise Stop("AUTOPILOT_TARGET_CHANGED")
                if any(api._acq_within(path, r) or api._acq_within(r, path) for r in self.p.formal.roots):
                    raise Stop("AUTOPILOT_TARGET_PROTECTED")
        root = self.path.parent / iid
        if api.ni_lookup(root) != "absent":
            raise Stop("AUTOPILOT_TARGET_CHANGED")
        self.bound = {"install_id": iid, "root": root, "plan_sha256": plan_sha, "folders": folders,
                      "profile": profile, "allowed": allowed}

    @contextlib.contextmanager
    def installer_scope(self, trial, *, on_bound=None):
        """Borrow our live lock only for this exact fresh trial; never unlock/relock a gap.

        The backend transaction, input validation, receipt validation and rollback
        remain unchanged. Scoped adapters are restored even on BaseException.
        Other contexts and nested use refuse, rather than bypassing ni_lock.
        """
        if self._scope or self.bound is not None:
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        self.bind_trial(trial)
        if on_bound is not None:
            on_bound(copy.deepcopy(self.bound))
        original_lock, original_unlock = api.ni_lock, api.ni_unlock
        def borrow(ctx):
            self.check()
            b = self.bound
            if (self.borrowed is not None or self.phase != "held" or ctx.mo2 != self.p.target
                    or ctx.root != b["root"] or ctx.install_id != b["install_id"]
                    or ctx.plan_binding["sha256"] != b["plan_sha256"] or ctx.folders != b["folders"] or ctx.profile != b["profile"]):
                raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
            self.p.before_mutation()
            check_supported_machine(self.p)
            self.borrowed, self.phase, ctx.lock_bytes = ctx, "installing", self.raw
            return self.path
        def give_back(ctx, lock):
            if ctx is not self.borrowed or lock != self.path or ctx.lock_bytes != self.raw:
                raise Stop("AUTOPILOT_OWNERSHIP_LOST")
            self.verify_lock()
            self.borrowed, self.phase = None, "installed"
        self._scope, pending = True, None
        api.ni_lock, api.ni_unlock = borrow, give_back
        try:
            yield
        except Stop as exc:
            pending = exc
            raise
        finally:
            api.ni_lock, api.ni_unlock = original_lock, original_unlock
            self._scope = False
            try:
                if self.borrowed is not None:
                    raise Stop("AUTOPILOT_OWNERSHIP_LOST")
                self.verify_lock()
            except Exception as refused:
                if pending is not None:
                    raise pending from refused  # exact earlier Stop, including its evidence
                raise

    def release(self):
        if self.phase == "released":
            return
        if self.borrowed is not None or self._scope:
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        self.verify_lock()  # no STOP/process check: release only our exact file
        self.path.unlink()
        self.phase = "released"
        if api.ni_lookup(self.path) != "absent":
            raise Stop("AUTOPILOT_OWNERSHIP_LOST")


class RunOwnership:
    """Fresh-run O_EXCL claim, acquired before marker/journal publication.

    An interrupted or foreign claim is never adopted, even at the same PID.
    This is a cooperative lease, not a same-user security boundary. The initial
    claim is budgeted in memory before creating it, then charged in the first
    durable journal. A crash in that window is incomplete creation, not resume.
    """
    NAME = ".modops-autopilot.lock"
    SCHEMA = "modops.autopilot-run-owner.v1"

    def __init__(self, preflight):
        if not isinstance(preflight, DownloadsPreflight):
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.p, self.root = preflight, preflight.run
        self.path = self.root / self.NAME
        self.raw = canonical({"schema": self.SCHEMA, "run": str(self.root), "pid": os.getpid(),
                              "token": os.urandom(32).hex(), "policy_sha256": digest(preflight.policy[0]),
                              "consent_sha256": preflight.snapshot["consent_sha256"], "inputs": preflight.inputs})
        self.phase, self.identity, self.parents = "new", None, {}

    def acquire(self):
        if self.phase != "new":
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        self.p.before_mutation()
        check_supported_machine(self.p)
        if self.p.observed != PreflightEvidence.observation(self.p):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        if TargetOwnership.entries_for(self.p) != self.p.target_folders:
            self.p.target_changed()
        if 2 * RUN_LIMIT + len(RUN_MARKER_BYTES) + len(self.raw) > self.p.caps["disk_bytes"]:
            raise cap_reached("disk_bytes", self.p.caps["disk_bytes"])
        plain_chain(self.root.parent)
        if api.ni_lookup(self.root) != "absent":
            plain_chain(self.root)
            if any(self.root.iterdir()):
                raise Stop("AUTOPILOT_RUN_NOT_EMPTY")
        else:
            # Do not accept a directory that raced our absence check.
            try:
                self.root.mkdir()
            except FileExistsError:
                raise Stop("AUTOPILOT_RUN_NOT_EMPTY") from None
        self.parents = {str(p): api.ni_file_id(p) for p in (self.root.parent, self.root)}
        try:
            with api.ni_create(self.path) as stream:
                st = os.fstat(stream.fileno())
                identity = [st.st_dev, st.st_ino]
                stream.write(self.raw)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            raise Stop("AUTOPILOT_RUN_LOCKED", "DEFER", 4) from None
        # A partial/unflushed claim is retained; we cannot prove ownership of it.
        self.identity, self.phase = identity, "held"
        try:
            self.fresh()
            self.p.before_mutation()
            check_supported_machine(self.p)
        except BaseException:
            self.release()
            raise
        return self

    def verify(self):
        if self.phase != "held":
            raise Stop("AUTOPILOT_OWNERSHIP_LOST")
        try:
            for text, identity in self.parents.items():
                plain_chain(Path(text))
                if api.ni_file_id(Path(text)) != identity:
                    raise Stop("AUTOPILOT_OWNERSHIP_LOST")
            st = plain_file(self.path)
            if ([st.st_dev, st.st_ino] != self.identity or st.st_size != len(self.raw)
                    or self.path.read_bytes() != self.raw or api.ni_file_id(self.path) != self.identity):
                raise Stop("AUTOPILOT_OWNERSHIP_LOST")
        except (OSError, api.ModopsError):
            raise Stop("AUTOPILOT_OWNERSHIP_LOST") from None

    def fresh(self):
        self.verify()
        if set(p.name for p in self.root.iterdir()) != {self.NAME}:
            raise Stop("AUTOPILOT_RUN_NOT_EMPTY")

    def binding(self):
        self.verify()
        return {"path": self.NAME, "sha256": digest(self.raw), "bytes": len(self.raw),
                "identity": list(self.identity), "root_identity": self.parents[str(self.root)]}

    def release(self):
        if self.phase == "released":
            return
        self.verify()  # release remains possible after STOP; never delete a foreign claim
        self.path.unlink()
        self.phase = "released"
        if api.ni_lookup(self.path) != "absent":
            raise Stop("AUTOPILOT_OWNERSHIP_LOST")


_ARTIFACT_KEYS = {}


def _artifact_key(rel):
    """api.ni_key(api.ni_member(rel, "artifact")): a pure function of the path text, memoized because Artifacts.record scans every
    indexed file for every lookup (a sealed run lists hundreds of files); a refusal (ModopsError) is never memoized."""
    key = _ARTIFACT_KEYS.get(rel)
    if key is None:
        key = api.ni_key(api.ni_member(rel, "artifact"))
        if len(_ARTIFACT_KEYS) >= 65536:
            _ARTIFACT_KEYS.clear()
        _ARTIFACT_KEYS[rel] = key
    return key


class Artifacts:
    """Immutable artifacts and conservative disk accounting, optionally bound by RunJournal.

    root must already be owned/preflighted. checkpoint persists counters and files
    atomically in the coordinator; it is REQUIRED, never silently a no-op in a run.
    Disk accounting is cumulative full-copy bytes (including temporary work), which
    conservatively bounds the peak even after disposable files have been removed.
    """
    def __init__(self, root, files, counters, caps, *, checkpoint, check, failure_check=None, series_spent=None):
        supplied = Path(os.path.abspath(root))
        plain_chain(supplied)  # Do not resolve away a reparse point.
        self.root = supplied.resolve()  # Expand ordinary 8.3 TMP ancestry, not member names.
        api.ni_named_roots([("run", self.root)])
        self.files, self.counters, self.caps = files, counters, caps
        self.series_spent = copy.deepcopy(series_spent)
        self.checkpoint, self.check = checkpoint, check
        self.failure_check = failure_check or check
        self._reservation = self._rollback_reserve = None
        keys = [api.ni_key(api.ni_member(r["path"], "artifact")) for r in files]
        if len(set(keys)) != len(keys):
            raise Stop("AUTOPILOT_FILE_CHANGED")

    def path(self, rel, *, mkdir=False):
        parts = api.ni_member(rel, "run artifact")
        if "/".join(parts) != rel:
            raise Stop("AUTOPILOT_PATH_UNSAFE")
        plain_chain(self.root)
        parent = self.root
        for part in parts[:-1]:
            parent /= part
            if mkdir and api.ni_lookup(parent) == "absent":
                parent.mkdir()
            if not api.ni_plain_dir(parent, "artifact ancestry", "AUTOPILOT_PATH_UNSAFE"):
                raise Stop("AUTOPILOT_PATH_UNSAFE")
        return parent / parts[-1]

    def record(self, rel):
        key = _artifact_key(rel)
        found = [r for r in self.files if _artifact_key(r["path"]) == key]
        if found and found[0]["path"] != rel:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        return found[0] if found else None

    def charge(self, size):
        if type(size) is not int or size < 0:
            raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
        if self._reservation is not None:
            # This allowance was charged and checkpointed before dispatch. It
            # covers only fatal install evidence, never another operation.
            if self.counters.get("disk_bytes", 0) > self.caps["disk_bytes"]:
                raise cap_reached("disk_bytes", self.caps["disk_bytes"])
            if size > self._reservation[0]:
                raise cap_reached("rollback_binding_bytes", COMMAND_LIMIT + 3 * REPORT_LIMIT)
            self._reservation[0] -= size
            return
        if self.counters.get("disk_bytes", 0) + size > self.caps["disk_bytes"]:
            raise cap_reached("disk_bytes", self.caps["disk_bytes"])
        self.counters["disk_bytes"] = self.counters.get("disk_bytes", 0) + size
        self.checkpoint()  # Reserve before creating/copying bytes; never refund an ambiguous write.

    def attempt(self):
        self.check()
        count = self.counters.get("attempts", 0)
        if type(count) is not int or count < 0:
            raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
        if count >= self.caps["attempts"]:
            raise cap_reached("attempts", self.caps["attempts"])
        self.counters["attempts"] = count + 1
        self.checkpoint()
        return count + 1

    def read(self, rel):
        rec = self.record(rel)
        if rec is None:
            raise Stop("AUTOPILOT_UNLISTED_FILE")
        path = self.path(rel)
        try:
            if plain_file(path).st_size != rec["bytes"]:
                raise Stop("AUTOPILOT_FILE_CHANGED")
            raw = path.read_bytes()
        except OSError:
            raise Stop("AUTOPILOT_FILE_CHANGED") from None
        if len(raw) != rec["bytes"] or digest(raw) != rec["sha256"]:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        return raw

    def put(self, rel, raw, stage):
        self.check()
        if self.record(rel) is not None:
            if self.read(rel) != raw:
                raise Stop("AUTOPILOT_FILE_CHANGED")
            return self.path(rel)
        path = self.path(rel, mkdir=True)
        if api.ni_lookup(path) != "absent":
            raise Stop("AUTOPILOT_UNLISTED_FILE")
        self.charge(len(raw))
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            self.check()
            plain_chain(path.parent)
            if api.ni_lookup(path) != "absent":
                raise Stop("AUTOPILOT_UNLISTED_FILE")
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        self.files.append({"path": rel, "sha256": digest(raw), "bytes": len(raw), "stage": stage})
        self.checkpoint()
        return path

    def json(self, rel, value, stage):
        return self.put(rel, canonical(value), stage)

    def reserved_writer(self, reservation):
        """The same store with its own checks, whose bytes debit an allowance charged and checkpointed before (S5a-4b: the post-launch evidence of one runtime stage)."""
        writer = Artifacts(self.root, self.files, self.counters, self.caps, checkpoint=self.checkpoint, check=self.check, series_spent=self.series_spent)
        writer._reservation = reservation
        return writer

    def failure_writer(self, *, reservation=None):
        """Bind an already-observed fatal result, never authorize another stage.

        Ownership/integrity, immutable publication and checkpoints still apply.
        Bytes debit either the normal budget or a pre-dispatch charged allowance;
        standalone stores without a failure guard retain their ordinary check.
        """
        self.failure_check()
        writer = Artifacts(self.root, self.files, self.counters, self.caps,
                           checkpoint=self.checkpoint, check=self.failure_check)
        writer._reservation = reservation
        return writer


class NexusAdapter:
    """Only this adapter spends Nexus/network budgets, including gate lookups.

    A failed attempt is counted before transport. Successful raw envelopes alone
    are cached. R5 interrupted runs never continue; persisted request counts are
    lower bounds and interrupted response bytes remain unknown. An in-memory
    object or a test callback is not a durable run on its own.
    """
    def __init__(self, artifacts, *, query_once=None, wait=None, pending_check=None):
        self.artifacts = artifacts
        self.query_once = query_once or api.nexus_query_once
        self.wait = wait or time.sleep
        self.pending_check = pending_check or (lambda: None)
        self.mcp = api.toolkit_sibling("nexus_mcp")
        self.pending_stop = None  # S2 catches Exception; restore a budget/STOP refusal after its call.

    def query(self, query, variables=None):
        try:
            return self._query(query, variables)
        except Stop as exc:
            self.pending_stop = exc
            raise

    def _query(self, query, variables):
        a = self.artifacts
        a.check()
        rel = "net/" + digest(canonical({"query": query, "variables": variables or {}})) + ".json"
        if a.record(rel) is not None:
            value = api.toolkit_sibling("autonomy")._decode(a.read(rel))
            if not isinstance(value, dict) or value.get("errors") or not isinstance(value.get("data"), dict):
                raise Stop("AUTOPILOT_FILE_CHANGED")
            return copy.deepcopy(value["data"])
        for attempt in range(3):
            a.check()
            c, caps = a.counters, a.caps
            left = caps["network_bytes"] - c.get("network_bytes", 0)
            for bound in ("network_bytes", "network_requests", "nexus_requests"):
                if c.get(bound, 0) >= caps[bound]:
                    raise cap_reached(bound, caps[bound])
            if attempt:
                a.attempt()
            for k in ("network_requests", "nexus_requests"):
                c[k] = c.get(k, 0) + 1
            a.checkpoint()
            limit = min(left, MAX_ANSWER)
            self.pending_check()  # last read before each acquisition attempt
            try:
                raw, value = self.query_once(query, variables, timeout=60, max_bytes=limit)
            except api.ModopsError as exc:
                size = getattr(exc, "response_bytes", None)
                if type(size) is not int or not 0 <= size <= limit:
                    raise Stop("AUTOPILOT_ACCOUNTING_INVALID") from None
                c["network_bytes"] = c.get("network_bytes", 0) + size
                a.checkpoint()
                if exc.code == "NEXUS_RESPONSE_LIMIT" and limit == left:
                    raise cap_reached("network_bytes", caps["network_bytes"]) from None
                if exc.code == "NEXUS_TRANSPORT" and getattr(exc, "retryable", False) and attempt < 2:
                    # Fixed total waits, interruptible once a second.
                    for _ in range((5, 15)[attempt]):
                        a.check()
                        self.wait(1)
                    continue
                raise Stop("LOOKUP_FAILED", "DEFER", 4) from None
            if not isinstance(raw, bytes) or len(raw) > limit:
                raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
            c["network_bytes"] = c.get("network_bytes", 0) + len(raw)
            a.checkpoint()
            decoded = api.toolkit_sibling("autonomy")._decode(raw)
            if (decoded != value or not isinstance(value, dict) or value.get("errors")
                    or not isinstance(value.get("data"), dict)):
                raise Stop("AUTOPILOT_NETWORK_INVALID")
            a.put(rel, raw, "network")
            return copy.deepcopy(value["data"])
        raise Stop("AUTOPILOT_NETWORK_INVALID")

    def identify(self, *, md5):
        return self.mcp.identify_archive({"md5": md5}, query_fn=self.query)

    def capture(self, mod_id):
        # mod_info intentionally flattens requirements and pops its raw field.
        # Preserve raw presence/shape BEFORE that lossy projection, including a
        # missing payload (which is unknown, never an empty requirements claim).
        observed = {}
        def query(query, variables):
            data = self.query(query, variables)
            observed.update(copy.deepcopy(data))
            if isinstance(data.get("mod"), dict):
                if project_requirements(observed.get("mod"), mod_id) in ("unknown", "incomplete"):
                    data["mod"]["modRequirements"] = None
            return data
        mod = self.mcp.mod_info({"mod_id": mod_id}, query_fn=query)
        mod.pop("requirements", None)  # only the completeness-checked projection below is evidence
        query_failed = False
        def files_query(query, variables):
            nonlocal query_failed
            try:
                return self.query(query, variables)
            except (OSError, ValueError, OverflowError):
                query_failed = True
                raise
        try:
            files = self.mcp.mod_files({"mod_id": mod_id, "include_old": True}, query_fn=files_query)
        except (OSError, ValueError, OverflowError):
            if query_failed:
                raise  # network-cache publication/checkpoint failures remain fatal
            raise self.mcp.ToolError("file date out of range") from None
        return {"mod": mod, "files": files, "requirements": project_requirements(observed.get("mod"), mod_id)}


def canonical_id(value):
    if type(value) is int:
        value = str(value)
    return int(value) if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,9}", value) else None


def project_requirements(mod, mod_id):
    """The requirement projection of a captured mod: a dict for a complete page, "unknown" when the capture holds no requirement list at all (no payload; masters only,
    item (f)), and "incomplete" for a list that is there but cannot be trusted whole (a payload or page of the wrong shape, truncated, paged, a count that differs,
    more nodes than the limit): its dependencies stay unknown and the candidate is excluded (review b-1, B1-3)."""
    if not isinstance(mod, dict):
        return "unknown"
    payload = mod.get("modRequirements")
    if payload is None or isinstance(payload, dict) and payload.get("nexusRequirements") is None:
        return "unknown"
    if not isinstance(payload, dict) or not isinstance(payload.get("nexusRequirements"), dict):
        return "incomplete"
    page = payload["nexusRequirements"]
    nodes, info = page.get("nodes"), page.get("pageInfo", {})
    if (not isinstance(nodes, list) or len(nodes) > 5000 or any(not isinstance(n, dict) for n in nodes)
            or not isinstance(info, dict) or page.get("truncated") or info.get("hasNextPage")
            or type(page.get("totalCount")) is not int or page["totalCount"] != len(nodes)):
        return "incomplete"
    ids, external = set(), False
    for node in nodes:
        mid = canonical_id(node.get("modId"))
        if mid is None or mid > 2**31 - 1:
            external = True
        elif mid != mod_id:
            ids.add(mid)
        if node.get("externalRequirement") not in (None, False):
            external = True
    return {"mod_id": mod_id, "required_mod_ids": sorted(ids), "external": external}


def owner_pins(pins):
    files, conflicts = {}, set()
    for key, value in pins.items():
        if not key.startswith("autopilot."):
            continue
        match = re.fullmatch(r"autopilot\.file\.([1-9][0-9]{0,9})", key)
        if match and canonical_id(value) is not None and isinstance(value, str):
            files[int(match[1])] = int(value)
            continue
        match = re.fullmatch(r"autopilot\.conflict\.(nexus\.[1-9][0-9]{0,9}\.[1-9][0-9]{0,9}|owner\.[0-9a-f]{16})", key)
        if match and value == "keep":
            conflicts.add(match[1])
            continue
        raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    return files, conflicts


def hash_download(path, cap, check):
    """One stream for both identity hashes, with bounded reads and in-loop STOP checks."""
    sha, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > cap:
            raise cap_reached("download_bytes", cap)
        while True:
            check()
            block = stream.read(min(1 << 20, cap - size + 1))
            if not block:
                break
            size += len(block)
            if size > cap:
                raise cap_reached("download_bytes", cap)
            sha.update(block)
            md5.update(block)
    return {"sha256": sha.hexdigest(), "md5": md5.hexdigest(), "size": size}


def identify_downloads(downloads, adapter, artifacts, prefix):
    root = Path(os.path.abspath(downloads))
    plain_chain(root)
    archives = sorted((p for p in root.iterdir() if p.suffix.lower() in (".zip", ".7z", ".rar")),
                      key=lambda p: (p.name.casefold(), p.name))
    if len(archives) > MAX_ARCHIVES:
        raise cap_reached("archives", MAX_ARCHIVES)
    rows, seen = [], set()
    supply = api.toolkit_sibling("autonomy_supply")
    for path in archives:
        artifacts.check()
        plain_file(path)
        hashes = hash_download(path, min(supply.MAX_ARCHIVE, artifacts.caps["download_bytes"]), artifacts.check)
        row = {"file": path.name, "path": str(path), **hashes}
        if hashes["sha256"] in seen:
            row["status"] = "DUPLICATE_ARCHIVE"
        else:
            seen.add(hashes["sha256"])
            answer = adapter.identify(md5=hashes["md5"])
            hits = answer.get("matches")
            if not isinstance(hits, list) or any(not isinstance(h, dict) for h in hits):
                raise Stop("AUTOPILOT_IDENTITY_INVALID")
            if not hits:
                row["status"] = "NOT_FOUND"
            elif len(hits) != 1 or any(canonical_id(hits[0].get(k)) is None for k in ("mod_id", "file_id")):
                row["status"] = "AMBIGUOUS"
            else:
                row.update(status="IDENTIFIED", mod_id=canonical_id(hits[0]["mod_id"]), file_id=canonical_id(hits[0]["file_id"]))
        rows.append(row)
    artifacts.json(prefix + "/identify.json", rows, "identify")
    return rows


def capture_mod(mod_id, adapter, artifacts, rel):
    """One mod, one listed capture; budget/STOP exceptions are never exclusions."""
    artifacts.check()
    try:
        cap = adapter.capture(mod_id)
        if (not isinstance(cap, dict) or set(cap) != {"mod", "files", "requirements"} or not isinstance(cap["mod"], dict)
                or not isinstance(cap["files"], dict) or not isinstance(cap["files"]["files"], list)
                or any(not isinstance(f, dict) or canonical_id(f.get("fileId")) is None for f in cap["files"]["files"])
                or canonical_id(cap["mod"].get("modId")) != mod_id or cap["files"].get("mod_id") != mod_id):
            raise TypeError("malformed capture")
    except (api.toolkit_sibling("nexus_mcp").ToolError, KeyError, TypeError, AttributeError):
        cap = {"mod_id": mod_id, "status": "CAPTURE_INVALID"}
    artifacts.json(rel, cap, "capture")
    return cap


META_LIMIT = 16 << 10
OWNER_COMMUNITY = "owner-supplied"
OWNER_UNVERIFIED = {"state": "SOURCE_UNVERIFIED", "value": None}
OWNER_ID = re.compile(r"owner\.[0-9a-f]{16}")


def parse_meta_source(text):
    """The source that an MO2 download metadata file (<archive>.meta) names, or SOURCE_UNVERIFIED. Strict and never followed: only the [General]
    keys url (a public https URL on a DNS host), repository (a short label) and installationFile (a plain file name, never a path) are read, in
    that order of preference; a duplicate key, a line that is neither a section, a comment nor key=value, a control character, or a value that is
    present but unusable makes the whole file unusable (an empty value is no claim and is skipped). Nothing is fetched, resolved or opened."""
    syn = api.toolkit_sibling("autonomy_synth")
    if not isinstance(text, str) or any(ord(c) < 32 and c not in "\r\n\t" for c in text):
        return dict(OWNER_UNVERIFIED)
    section, found = None, {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in ";#":
            continue
        if line[0] == "[":
            if line[-1] != "]":
                return dict(OWNER_UNVERIFIED)
            section = line[1:-1]
            continue
        if "=" not in line:
            return dict(OWNER_UNVERIFIED)
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if section == "General" and key in ("url", "repository", "installationFile"):
            if key in found:
                return dict(OWNER_UNVERIFIED)
            found[key] = value
    def url_ok(value):
        try:
            syn.url(value)
            parts = urllib.parse.urlsplit(value)
            return len(value) <= 512 and value.isascii() and api.NEW_PLAN_HOST.fullmatch(parts.hostname or "") is not None and parts.port is None
        except (ValueError, syn.SynthError):
            return False
    checks = (("url", "META_URL", url_ok),
              ("repository", "META_REPOSITORY", lambda v: re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}", v) is not None),
              ("installationFile", "META_INSTALLATION_FILE",
               lambda v: re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]{1,255}", v) is not None and v not in (".", "..")))
    chosen = None
    for key, state, ok in checks:
        value = found.get(key, "")
        if value == "":  # unset: MO2 writes an empty value for what it does not know, which is no claim and no failure
            continue
        if not ok(value):  # present but unusable: the whole file's source is unverified, never the next key (review b-1, B1-4)
            return dict(OWNER_UNVERIFIED)
        if chosen is None:
            chosen = {"state": state, "value": value}
    return chosen if chosen is not None else dict(OWNER_UNVERIFIED)


def read_meta_source(archive):
    """(source record, meta SHA256 or None) for the metadata file next to a downloaded archive. A missing, linked, oversized or non-UTF-8 file
    is SOURCE_UNVERIFIED; the run never fails for it."""
    meta = Path(str(archive) + ".meta")
    try:
        if api.ni_lookup(meta) != "present":
            return dict(OWNER_UNVERIFIED), None
        try:
            plain_file(meta)
        except Stop as exc:
            if exc.code not in ("AUTOPILOT_FILE_UNSAFE", "AUTOPILOT_PATH_UNSAFE"):
                raise
            return dict(OWNER_UNVERIFIED), None
        with meta.open("rb") as stream:
            raw = stream.read(META_LIMIT + 1)
        if len(raw) > META_LIMIT:
            return dict(OWNER_UNVERIFIED), None
        return parse_meta_source(raw.decode("utf-8-sig")), digest(raw)
    except (OSError, UnicodeError):
        return dict(OWNER_UNVERIFIED), None


def owner_identity(row, source):
    """The intake projection of an archive the user supplied (item "Owner-supplied archives" of the amendment): its SHA256 is its whole identity,
    its name the archive's file name and its version a label derived from the hash. Raises ValueError for a name the catalogue cannot hold."""
    syn = api.toolkit_sibling("autonomy_synth")
    sha = row["sha256"]
    version = "0." + sha[:12]
    page = source["value"] if source["state"] == "META_URL" else "https://owner-supplied.invalid/" + sha
    intake = {"id": "owner." + sha[:16], "name": Path(row["file"]).stem, "version": version, "family": "owner." + sha[:16],
              "categories": [CATEGORY],
              "source": {"community": OWNER_COMMUNITY, "page_url": page, "release": version, "file_id": sha, "file_name": row["file"],
                         "sha256": sha, "hash_trust": "content-hash", "retrieval": {"route": "manual"}},
              "rights": {"acquire": "unknown", "modify": "unknown", "translate": "unknown", "redistribute": "unknown"}}
    try:
        syn.intake(intake)
    except syn.SynthError as exc:
        raise ValueError(str(exc)) from None
    return intake


def intake_downloads(identified, adapter, artifacts, prefix, captured_on, pins, *, captures=None, owner_supplied=False):
    """All-members rules. A driver supplies read-back captures to avoid a hidden stage.

    owner_supplied (the policy lists the owner_supplied route): an archive that Nexus did not identify unambiguously (NOT_FOUND or AMBIGUOUS)
    becomes OWNER_SUPPLIED, identified by its SHA256 alone. No request is made for it; the .meta file next to it is read, never followed."""
    file_pins, conflict_pins = owner_pins(pins)
    rows = copy.deepcopy(identified)
    mids = sorted({r["mod_id"] for r in rows if r["status"] == "IDENTIFIED"})
    if captures is None:
        captures = {mid: capture_mod(mid, adapter, artifacts, f"{prefix}/captures/{mid}.json") for mid in mids}
    if set(captures) != set(mids):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    for row in rows:
        if row["status"] == "IDENTIFIED" and captures[row["mod_id"]].get("status") == "CAPTURE_INVALID":
            row["status"] = "CAPTURE_INVALID"
    for row in rows:
        if row["status"] != "IDENTIFIED":
            continue
        cap = captures[row["mod_id"]]
        matches = [f for f in cap["files"]["files"] if f["fileId"] == row["file_id"]]
        if len(matches) != 1 or matches[0].get("category") != "MAIN":
            row["status"] = "FILE_NOT_MAIN"
    for mid, fid in file_pins.items():
        if not any(r["status"] == "IDENTIFIED" and (r["mod_id"], r["file_id"]) == (mid, fid) for r in rows):
            raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    for mid in captures:
        group = [r for r in rows if r["status"] == "IDENTIFIED" and r["mod_id"] == mid]
        # Different bytes claiming the same file are ambiguous too; never pick by name.
        if len(group) > 1:
            chosen = [r for r in group if r["file_id"] == file_pins.get(mid)]
            for row in group:
                if len(chosen) != 1 or row is not chosen[0]:
                    row["status"] = "MOD_FILES_AMBIGUOUS"
    for row in rows:
        artifacts.check()
        if row["status"] != "IDENTIFIED":
            continue
        mid, fid = row["mod_id"], row["file_id"]
        cap = captures[mid]
        obs = {"schema": api.NEW_CANDIDATE_OBSERVATIONS, "id": f"autopilot.{mid}.{fid}", "observed_on": captured_on,
               "entries": [{"mod": cap["mod"], "files": cap["files"], "file_id": fid,
                            "family": f"nexus.{mid}", "categories": [CATEGORY]}]}
        artifacts.json(f"{prefix}/intake/{mid}.{fid}.input.json", obs, "intake")
        try:
            cat = api.candidate_intake(obs, {"sha256": digest(canonical(obs))})
        except api.ModopsError as exc:
            row["status"] = exc.code
            continue
        artifacts.json(f"{prefix}/intake/{mid}.{fid}.json", cat, "intake")
        intake = {k: cat["candidates"][0][k] for k in api.toolkit_sibling("autonomy_synth").IDENTITY}
        if intake["source"]["file_name"] == "unknown":
            row["status"] = "ARCHIVE_NAME_UNKNOWN"
        else:
            row.update(intake=intake, requirements=cap["requirements"])
    if owner_supplied:
        for row in rows:
            artifacts.check()
            if row["status"] not in ("NOT_FOUND", "AMBIGUOUS"):
                continue
            source, meta_sha = read_meta_source(row["path"])
            try:
                identity = owner_identity(row, source)
            except ValueError:
                row["status"] = "OWNER_NAME_INVALID"
                continue
            row.update(status="OWNER_SUPPLIED", intake=identity, requirements="unknown", owner_source=source)
            if meta_sha is not None:
                row["meta_sha256"] = meta_sha
    groups = {}
    for row in rows:
        if row["status"] in ("IDENTIFIED", "OWNER_SUPPLIED"):
            groups.setdefault(api.name_key(row["intake"]["name"]), []).append(row)
    for group in groups.values():
        if len(group) > 1:
            for row in group:
                row["status"] = "NAME_COLLISION"
    # A pin to a gate/eligibility-excluded candidate will later be void. A pin to
    # an archive that never became a candidate is invalid, not silently ignored.
    present = {r["intake"]["id"] for r in rows if r["status"] in ("IDENTIFIED", "OWNER_SUPPLIED")}
    if conflict_pins - present:
        raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    artifacts.json(prefix + "/intake.json", rows, "intake")
    return rows


def toolchain_module():
    """tools/toolchain.py (AUTO-S2a), loaded as a bundled sibling the way modops.toolkit_sibling loads the others; that table lives in modops.py, which this slice does not
    edit. ImportError when the file is missing or does not load, so a build without it fails closed (baseline_manifest turns that into TOOL_MISSING)."""
    import importlib.util
    key = "_modops_bundled_toolchain"
    if key in sys.modules:
        return sys.modules[key]
    path = Path(__file__).resolve().with_name("toolchain.py")
    try:
        spec = importlib.util.spec_from_file_location(key, path)
        module = importlib.util.module_from_spec(spec)
        module._modops_api = api
        sys.modules[key] = module
        spec.loader.exec_module(module)
    except (OSError, SyntaxError, AttributeError, ImportError):
        sys.modules.pop(key, None)
        raise ImportError("toolchain") from None
    return module


def baseline_manifest():
    """AUTO-S2a: the fixed baseline manifest (config/tool-manifests/baseline.json), validated and equal to the pins in modops.py. The discovery and planning stages need it, and
    the baseline is all they may use; if it cannot be established the fixed refusal is TOOL_MISSING, exit 3. Nothing is guessed, no other 7-Zip is tried, nothing is written."""
    try:
        toolchain = toolchain_module()
    except ImportError:
        raise Stop("TOOL_MISSING", "TOOL_MISSING", 3) from None
    try:
        return toolchain.baseline_manifest(api)
    except toolchain.ToolchainError as exc:
        raise Stop("TOOL_MISSING", "TOOL_MISSING", 3,
                   details={"toolchain_code": exc.code, "toolchain_record": exc.record}) from exc
    except OSError:
        raise Stop("TOOL_MISSING", "TOOL_MISSING", 3) from None


@contextlib.contextmanager
def offline_seven_zip():
    """Single-controller scope: pin EVERY installer/supply ensure call, never bootstrap.

    ensure_seven_zip normally prefers an unpinned configured executable and can
    bootstrap after a preflight race. Scope it to the managed verified payload;
    reverify on every use and restore the original adapter even on failure.
    AUTO-S2a: the payload is the fixed baseline, so every use also re-reads the baseline
    manifest and its pins (baseline_manifest); a configured or PATH 7-Zip is never an
    alternative, and a baseline that cannot be established is TOOL_MISSING.
    """
    root = api._seven_zip_plain_root(api.seven_zip_root())
    def pinned(*args, **kwargs):
        baseline_manifest()
        toolchain = toolchain_module()
        try:
            toolchain._check_pending(root)
        except toolchain.ToolchainError as exc:
            code = "HARD_STOP" if exc.code in BASELINE_HARD_STOPS else "TOOL_MISSING"
            raise Stop(code, code, TERMINAL_EXITS[code],
                       details={"toolchain_code": exc.code, "toolchain_record": exc.record}) from exc
        api._seven_zip_plain_root(root)
        exe = api._seven_zip_managed_valid(root)
        if exe is None:
            raise Stop("TOOL_MISSING", "TOOL_MISSING", 3)
        return exe
    pinned()
    previous = api.ensure_seven_zip
    api.ensure_seven_zip = pinned
    try:
        yield
    finally:
        api.ensure_seven_zip = previous


def quarantine_copy(row, artifacts, *, before_mutation):
    before_mutation()
    supply = api.toolkit_sibling("autonomy_supply")
    source = Path(row["path"])
    plain_file(source)
    rel = f"q/{row['sha256']}/{row['intake']['source']['file_name']}"
    dest = artifacts.path(rel, mkdir=True)
    artifacts.put(f"q/{row['sha256']}/{supply.MARKER}", b"modops autopilot quarantine\n", "quarantine")
    if api.ni_lookup(dest) != "absent":
        if supply.hash_archive(supply.quarantine(dest)) != {k: row[k] for k in ("sha256", "md5", "size")}:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        return dest
    artifacts.charge(row["size"])
    temp, copied, sha = None, 0, hashlib.sha256()
    try:
        with source.open("rb") as src, tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".copy-", delete=False) as out:
            temp = Path(out.name)
            while block := src.read(min(1 << 20, row["size"] - copied + 1)):
                artifacts.check()
                copied += len(block)
                if copied > row["size"]:
                    raise Stop("ARCHIVE_CHANGED")
                sha.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if copied != row["size"] or sha.hexdigest() != row["sha256"]:
            raise Stop("ARCHIVE_CHANGED")
        before_mutation()
        plain_chain(dest.parent)
        if api.ni_lookup(dest) != "absent":
            raise Stop("AUTOPILOT_FILE_CHANGED")
        os.replace(temp, dest)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    if supply.hash_archive(supply.quarantine(dest)) != {k: row[k] for k in ("sha256", "md5", "size")}:
        raise Stop("ARCHIVE_CHANGED")
    return dest


def unknown_archive():
    supply = api.toolkit_sibling("autonomy_supply")
    return {"schema": "modops.autonomy-archive-facts.v1", "sha256": "unknown", "size": "unknown",
            "facts_code_sha256": digest(Path(supply.__file__).read_bytes()), "seven_zip_version": "unknown",
            "inspection": "unknown", "fomod": {"present": "unknown", "required_only": "unknown", "answers": None},
            "reasons": [], **dict.fromkeys(supply.FACT_FIELDS, "unknown")}


def gate_pass(row, adapter, artifacts, prefix, policy, pass_no, *, runner=None, font=None):
    """A single gate pass, with its own durable-driver intent and evidence namespace."""
    if pass_no not in (1, 2):
        raise Stop("AUTOPILOT_GATE_INVALID")
    supply = api.toolkit_sibling("autonomy_supply")
    cid = row["intake"]["id"]
    qpath = artifacts.path(f"q/{row['sha256']}/{row['intake']['source']['file_name']}")
    work = artifacts.path(f"work/{prefix}/{cid}/anchor", mkdir=True).parent
    limits, failures = api.ni_default_limits(), []
    def lister(path, lim, workdir):
        try:
            artifacts.check()
            kind, entries = supply.list_archive(path, lim, workdir)
            total = sum(size for _, size in entries if size is not None)  # None is a directory, not an unknown file size.
            artifacts.charge(total * 4)
            return kind, entries
        except Stop as exc:
            failures.append(exc)  # S2 catches Exception; never exclude on a cap/STOP.
            raise
    intake = copy.deepcopy(row["intake"])
    # An owner-supplied archive already carries its SHA256 and has no identity lookup: one pass, and that pass is the whole gate.
    owner = row.get("status") == "OWNER_SUPPLIED"
    if owner and (pass_no != 1 or intake["source"]["community"] != OWNER_COMMUNITY):
        raise Stop("AUTOPILOT_GATE_INVALID")
    if pass_no == 2:
        intake["source"].update(sha256=row["sha256"], hash_trust="nexus-identity")
    deps = {"identify": adapter.identify, "work": work, "limits": limits, "runner": runner, "lister": lister, "font": font}
    artifacts.check()
    adapter.pending_stop = None
    with offline_seven_zip():
        record = supply.gate(intake, qpath, None, policy, deps=deps, acquisition_route="owner_supplied" if owner else "nexus_present")
    artifacts.json(f"{prefix}/gates/{cid}.{pass_no}.json", record, "gate")
    if adapter.pending_stop is not None:
        raise adapter.pending_stop
    if failures:
        raise failures[0]
    if "INTERNAL_ERROR" in record["reasons"]:
        raise Stop("AUTOPILOT_GATE_INVALID")
    if "LOOKUP_FAILED" in record["reasons"]:
        raise Stop("LOOKUP_FAILED", "DEFER", 4)
    if "ARCHIVE_CHANGED" in record["reasons"] and not record["facts"].get("scan", {}).get("deleted"):
        raise Stop("ARCHIVE_CHANGED")
    if record["verdict"] == "EXCLUDE":
        codes = set(record["reasons"])
        deleted = record["facts"].get("scan", {}).get("deleted") is True
        if (not codes or codes - GATE_EXCLUSIONS - ({"ARCHIVE_CHANGED"} if deleted else set())
                or ("THREAT" in codes and not deleted)):
            raise Stop("AUTOPILOT_GATE_INVALID")
    elif (record["verdict"] != ("IDENTIFIED_AWAITING_REBIND" if pass_no == 1 and not owner else "PASS")
          or any(record["facts"].get(k) != row[k] for k in ("sha256", "md5", "size"))):
        raise Stop("AUTOPILOT_REBIND_INVALID")
    return record


def inspect_facts(row, record, artifacts, prefix, policy, runtime, font=None):
    """Archive facts after the gate; excluded archives have explicitly unknown facts."""
    supply = api.toolkit_sibling("autonomy_supply")
    cid = row["intake"]["id"]
    artifacts.check()
    if record["verdict"] == "EXCLUDE":
        facts = unknown_archive()
    elif record["verdict"] == "PASS":
        qpath = artifacts.path(f"q/{row['sha256']}/{row['intake']['source']['file_name']}")
        work = artifacts.path(f"work/{prefix}/{cid}/anchor", mkdir=True).parent
        intake = copy.deepcopy(row["intake"])
        if row.get("status") != "OWNER_SUPPLIED":  # an owner-supplied intake already holds its SHA256 and content-hash trust
            intake["source"].update(sha256=row["sha256"], hash_trust="nexus-identity")
        kind = "zip" if qpath.suffix.lower() == ".zip" else ("7z" if qpath.suffix.lower() == ".7z" else "rar")
        with offline_seven_zip():
            facts = supply.archive_facts(qpath, kind, policy, work=work, limits=api.ni_default_limits(), row=intake, runtime=runtime, **({"font": font} if font else {}))
    else:
        raise Stop("AUTOPILOT_FACTS_INVALID")
    artifacts.json(f"{prefix}/archive-facts/{cid}.json", facts, "facts")
    if ("ARCHIVE_CHANGED" in facts["reasons"] or facts["sha256"] not in ("unknown", row["sha256"])
            or facts["size"] not in ("unknown", row["size"])):
        raise Stop("ARCHIVE_CHANGED")
    if "INTERNAL_ERROR" in facts["reasons"]:
        raise Stop("AUTOPILOT_FACTS_INVALID")
    return facts


def gate_and_facts(row, adapter, artifacts, prefix, policy, runtime, *, before_mutation, runner=None, font=None):
    """Compatibility composition; the durable driver dispatches each operation separately."""
    with offline_seven_zip():
        quarantine_copy(row, artifacts, before_mutation=before_mutation)
    record = gate_pass(row, adapter, artifacts, prefix, policy, 1, runner=runner, font=font)
    if record["verdict"] != "EXCLUDE" and row.get("status") != "OWNER_SUPPLIED":
        record = gate_pass(row, adapter, artifacts, prefix, policy, 2, runner=runner, font=font)
    facts = inspect_facts(row, record, artifacts, prefix, policy, runtime, font=font)
    return {"id": row["intake"]["id"], "intake": row["intake"], "gate": record, "archive_facts": facts}


def synthesize_attempt(artifacts, attempt, request, candidates, requirements, policy, captured_on, *, namespace=None):
    """Request first; a<N> is nested under the stage namespace when driven durably."""
    syn = api.toolkit_sibling("autonomy_synth")
    prefix = f"{namespace}/a{attempt}" if namespace is not None else f"a{attempt}"
    rbytes = canonical(request)
    syn.request_input(request)
    artifacts.put(prefix + "/request.json", rbytes, "request")
    sources, refs, rows = {}, [], []
    for candidate in candidates:
        artifacts.check()
        src = {"schema": syn.SOURCE_SCHEMA, "intake": candidate["intake"],
               "nexus_requirements": requirements[candidate["id"]], "github_license": None}
        if "owner_source" in candidate:  # what the download metadata named (or SOURCE_UNVERIFIED); present exactly for an owner-supplied archive
            src["owner_source"] = candidate["owner_source"]
        raw = canonical(src)
        sha = digest(raw)
        artifacts.put(f"{prefix}/sources/{sha}.json", raw, "facts")
        sources[sha] = raw
        refs.append({"file": sha + ".json", "sha256": sha})
        rows.append(dict({k: v for k, v in candidate.items() if k != "owner_source"}, source_ref=sha))
    facts = {"schema": syn.FACTS_SCHEMA, "captured_on": captured_on, "policy_sha256": digest(syn.bound(policy)[0]),
             "request_sha256": digest(rbytes), "sources": refs, "candidates": rows}
    fbytes = canonical(facts)
    artifacts.put(prefix + "/facts.json", fbytes, "facts")
    catalogue = syn.synthesize(fbytes, sources, policy, rbytes)
    artifacts.put(prefix + "/catalogue.json", catalogue, "synthesize")
    return syn.decode(catalogue)


# planning_command remains read-only. TrialStages constructs the other commands
# from listed inputs, with mandatory mutation/protection callbacks.
PLANNING_COMMANDS = {
    "hardware": ("hardware", "--json", "modops.hardware.v1"),
    "plan": ("plan-new-modlist", "--out", api.NEW_PLAN_LEGACY_SCHEMA),
}
COMMANDS = dict(PLANNING_COMMANDS, acquire=("acquire-new-modlist", "--manifest", api.ACQ_SCHEMA),
                install=("install-new-modlist", None, api.NI_RECEIPT),
                **{"install-probe": ("install-new-modlist", None, api.NI_RECEIPT),
                   "audit": ("audit-new-trial", None, api.AUDIT_SCHEMA)})
AUDIT_INCOMPLETE_CODES = api.AUDIT_LAUNCH_PASSABLE  # one shared object: the (e) classes (modops.audit_launch_gate)
FINAL_FAILURES = frozenset({"FAIL", "HARD_STOP", "ROLLBACK_FAILED"})
COMMAND_SCHEMA = "modops.autopilot-command.v2"  # carries the seal digest of a plan-dependent command
COMMAND_SCHEMA_V1 = "modops.autopilot-command.v1"  # historical (pre-S6a) records: no seal digest, never plan-dependent authority
COMMAND_LIMIT = 16 << 20
REPORT_LIMIT = 1 << 20


CAP_BOUNDS = frozenset({"target_entries", "stage_wall_seconds", "disk_bytes", "attempts", "network_requests",
    "nexus_requests", "network_bytes", "download_bytes", "archives", "exclusions", "prestate_bytes",
    "install_files", "extract_mib", "run_bytes", "rollback_binding_bytes", "preaudit_seconds"})


def cap_reached(bound, limit):
    return Stop("CAP_REACHED", "CAP_REACHED", 3, details={"bound": bound, "limit": limit})


def _cap_fields(code, details):
    # Closed, path-free diagnostics only. Never project arbitrary Stop details.
    if (code == "CAP_REACHED" and isinstance(details, dict) and set(details) == {"bound", "limit"}
            and isinstance(details["bound"], str) and details["bound"] in CAP_BOUNDS
            and type(details["limit"]) is int and details["limit"] >= 0):
        return {"details": dict(details)}
    if (code in ("NOT_QUALIFIED", "UNKNOWN") and isinstance(details, dict)
            and set(details) in ({"qualification_sha256"}, {"reason", "qualification_sha256"})
            and api.toolkit_sibling("autonomy")._hex(details.get("qualification_sha256"))
            and ("reason" not in details or details["reason"] == "EVIDENCE_UNCHANGED")):
        return {"details": dict(details)}
    return {}


SAFETY_FACTS = {"FORMAL_SAVE_CHANGED": "formal_save_changed", "FORMAL_SAVE_PROTECTION_FAILED": "protection_failed",
                "AUTOPILOT_FILE_CHANGED": "protection_failed", "AUTOPILOT_INTENT_AMBIGUOUS": "intent_ambiguous"}


def _rollback_failure(refused):
    """An observed install exit 5 survives every subsequent evidence refusal."""
    if isinstance(refused, Stop) and (refused.terminal, refused.exit_code) == ("ROLLBACK_FAILED", 5):
        return refused
    code = refused.code if isinstance(refused, Stop) else "AUTOPILOT_STAGE_EXCEPTION"
    details = copy.deepcopy(refused.details) if isinstance(refused, Stop) and isinstance(refused.details, dict) else {}
    if code not in SAFETY_FACTS:
        details["after"] = code
    return Stop(code if code in SAFETY_FACTS else "ROLLBACK_FAILED", "ROLLBACK_FAILED", 5, details=details or None)


def _keep_failure(earlier, later, *, rollback_failed=False):
    """Earliest safety fact, observed exit 5, classified fatal result, then refusal.

    Completion formal-save facts are handled explicitly at journal/closure sites.
    This selects an exception; callers chain it from the refused operation and
    never retry that operation or relax its write guards.
    """
    if isinstance(earlier, Stop) and earlier.code in SAFETY_FACTS:
        kept = earlier
    elif isinstance(later, Stop) and later.code in SAFETY_FACTS:
        kept = later
    elif rollback_failed:
        kept = _rollback_failure(later)
    elif isinstance(earlier, Stop) and earlier.terminal in FINAL_FAILURES:
        kept = earlier
    else:
        return later
    if rollback_failed:
        kept = _rollback_failure(kept)
    if isinstance(earlier, Stop) and isinstance(earlier.details, dict):
        # Carry the bound report even when a later safety code takes precedence.
        kept.details = {**earlier.details, **(kept.details or {})}
        if kept.code in SAFETY_FACTS:
            kept.details.pop("after", None)
    return kept


def _bind_failure_report(stop, artifacts, report_rel):
    record = artifacts.record(report_rel)
    if record is not None:
        # This is the digest already bound at write time, not adoption of bytes
        # that may have changed since then. Validation still refuses those bytes.
        stop.details = {**(stop.details or {}), "report_sha256": record["sha256"]}
    return stop


def _failure_outcome(writer, desc, result, prefix, exc):
    writer.json(prefix + "/outcome.json", {"stage": desc["stage"], "attempt": writer.counters.get("attempts", 0),
                "exit": desc["exit"], "code": exc.code, "terminal": exc.terminal, "details": exc.details,
                "command": result, "report_sha256": digest(writer.read(desc["report"])) if desc["report"] else None}, desc["stage"])


class _BoundedText(io.StringIO):
    def write(self, text):
        if self.tell() + len(text) > 65536:
            raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
        return super().write(text)


def _read_created(path, limit):
    """First read of a fresh command output, NOT a resume read of unlisted data."""
    if plain_file(path).st_size > limit:
        raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
    return raw


def _decode(raw):
    try:
        return api.toolkit_sibling("autonomy")._decode(raw)
    except (ValueError, RecursionError, UnicodeError):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None


def _stage_report(raw, command):
    rep = _decode(raw)
    required = {"schema", "stage", "status", "started", "finished", "inputs", "outputs", "findings", "human_actions", "rollback"}
    allowed = required | ({"audit"} if command == "audit-new-trial" else {"acquisition_evidence"} if command == "acquire-new-modlist" else set())
    if (not isinstance(rep, dict) or not required <= set(rep) <= allowed or rep["schema"] != "modops.stage-report.v1"
            or not isinstance(rep.get("acquisition_evidence", {}), dict)
            or rep["stage"] != command or not isinstance(rep["findings"], list) or not isinstance(rep["human_actions"], list)
            or not all(isinstance(rep[k], dict) for k in ("inputs", "outputs", "rollback"))
            or not all(isinstance(rep[k], str) and rep[k] for k in ("started", "finished"))):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    derived = api.StageReport(command)
    for row in rep["findings"]:
        if (not isinstance(row, dict) or set(row) - {"code", "severity", "subject", "detail", "rule", "escalate"}
                or not {"code", "severity", "subject", "detail", "rule"} <= set(row)
                or not isinstance(row["code"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", row["code"])
                or not all(isinstance(row[k], str) for k in ("subject", "detail"))
                or not (row["rule"] is None or isinstance(row["rule"], str))):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        try:
            derived.add(**row)
        except (TypeError, ValueError):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
    for row in rep["human_actions"]:
        if (not isinstance(row, dict) or set(row) - {"code", "text", "url"} or not {"code", "text"} <= set(row)
                or not isinstance(row["code"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", row["code"])
                or not isinstance(row["text"], str) or ("url" in row and not isinstance(row["url"], str))):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        derived.human(**row)
    derived.skipped = rep["status"] == "SKIPPED"
    if derived.status != rep["status"]:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    return rep


def planning_command(artifacts, stage, args, prefix, artifact_rel, *, main=None):
    if stage not in PLANNING_COMMANDS:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    return _command(artifacts, stage, args, prefix, artifact_rel, main=main)


def _command(artifacts, stage, args, prefix, artifact_rel, *, main=None, receipt_path=None, dispatch_check=None,
             on_exit_five=None):
    """Bounded in-process main(argv), fresh scratch outputs -> atomic listed bytes.

    The caller supplies a preflighted target and check callback. Scratch is never
    replayed/read on resume. No output/report listed in files is overwritten.
    Wall time is checked at return (in-process Python cannot safely be killed).
    """
    artifacts.check()
    seal = getattr(artifacts, "current_seal", None) if stage in PLAN_DEPENDENT_COMMANDS else None
    if stage in PLAN_DEPENDENT_COMMANDS:
        if seal is None:
            raise Stop("PLAN_SEAL_REQUIRED")
        seal.require_current_seal(stage)
    if stage not in COMMANDS:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    command, flag, _ = COMMANDS[stage]
    if any(str(a).split("=", 1)[0] in ("--report", flag) for a in args):
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    report_rel, result_rel = prefix + "/report.json", prefix + "/command.json"
    paths = (artifact_rel, report_rel, result_rel)
    if len({api.ni_key(api.ni_member(p, "command output")) for p in paths}) != 3:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    for rel in paths:
        if artifacts.record(rel) is not None or api.ni_lookup(artifacts.path(rel, mkdir=True)) != "absent":
            raise Stop("AUTOPILOT_UNLISTED_FILE")
    scratch = artifacts.path("work/" + prefix + "/command/anchor", mkdir=True).parent
    if any(scratch.iterdir()):
        raise Stop("AUTOPILOT_UNLISTED_FILE")
    output, report_path = scratch / "output.json", scratch / "report.json"
    if stage in ("install", "install-probe"):
        if receipt_path is None or dispatch_check is None:
            raise Stop("AUTOPILOT_COMMAND_INVALID")
        output = Path(receipt_path)  # derived from the bound plan, never a report-supplied path
    elif stage == "audit":
        output = report_path  # audit evidence is a section of the exact stage report
    if stage == "acquire" and dispatch_check is None:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    # Reserve scratch output plus atomic writer temporary copies before dispatch.
    # Final immutable copies below are charged separately by Artifacts.put.
    report_limit = COMMAND_LIMIT if stage == "audit" else REPORT_LIMIT
    artifacts.charge(2 * (COMMAND_LIMIT + report_limit))
    if stage == "install":
        # Reserve receipt, report, command and failure outcome before main().
        # The shared allowance is consumed only after an observed exit 5; it is
        # never refunded or made available to later stages.
        size = COMMAND_LIMIT + 3 * REPORT_LIMIT
        artifacts.charge(size)
        artifacts._rollback_reserve = [size]
    artifacts.check()
    if dispatch_check is not None:
        dispatch_check()
    if seal is not None:
        seal.require_current_seal(stage)
    stack = list(api._REPORTS)
    # main removes its stage before plan_write emits the report. That final
    # output() would otherwise leak into the outer autopilot report.
    sink = api.StageReport("autopilot-command")
    api._REPORTS.append(sink)
    started = time.monotonic()
    stdout, stderr = _BoundedText(), _BoundedText()
    code = None
    failure_report = None
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), (seal.command_scope() if seal else contextlib.nullcontext()):
            try:
                # --mo2 is global, not a hardware subparser option.
                argv = ([*map(str, args), command] if stage == "hardware" else [command, *map(str, args)])
                tail = [flag, str(output)] if flag is not None else []
                code = (main or api.main)(["--report", str(report_path), *argv, *tail])
            except SystemExit as exc:
                code = exc.code
                if stage == "install" and type(code) is int and code == 5:
                    failure_report = getattr(exc, "modops_failure_report", None)
                if isinstance(code, str):  # local_setting's malformed-config exit has normal process status 1
                    stderr.write(code[:65536])
                    code = 1
    finally:
        expected = stack + [sink]
        intact = len(api._REPORTS) == len(expected) and all(a is b for a, b in zip(api._REPORTS, expected))
        api._REPORTS[:] = stack
        if not intact:
            refused = Stop("AUTOPILOT_REPORT_STACK_CHANGED")
            if stage == "install" and type(code) is int and code == 5:
                raise _rollback_failure(refused) from refused
            raise refused
    code = 0 if code is None else code
    if type(code) is not int or code not in (0, 1, 2, 3, 4, 5):
        raise Stop("AUTOPILOT_COMMAND_EXIT_INVALID")
    def postflight():
        artifacts.check()
        if time.monotonic() - started > artifacts.caps["stage_wall_seconds"]:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3,
                       details={"bound": "stage_wall_seconds", "limit": artifacts.caps["stage_wall_seconds"]})
    rollback_failed = stage == "install" and code == 5
    if rollback_failed and on_exit_five is not None:
        on_exit_five()
    if not rollback_failed:
        postflight()
        if seal is not None:
            seal.require_current_seal(stage)
    try:
        writer = artifacts.failure_writer(reservation=artifacts._rollback_reserve) if rollback_failed else artifacts
        # local_setting/argparse can exit before a report exists. Preserve the
        # exit, never invent a PASS or let an absent report authorize progress.
        result = {"schema": COMMAND_SCHEMA, "stage": stage, "exit": code, "report": None, "artifact": None,
                  "output_key": str(output), "stdout": stdout.getvalue(), "stderr": stderr.getvalue(),
                  "seal_sha256": seal.sha256 if seal is not None else None}
        for path, rel, key, limit in ((report_path, report_rel, "report", report_limit),
                                       (output, artifact_rel, "artifact", COMMAND_LIMIT)):
            if key == "artifact" and stage in ("install", "install-probe"):
                # Never speculatively read a pre-existing target receipt.
                if result["report"] is None:
                    continue
                rep = _stage_report(artifacts.read(result["report"]), command)
                if str(path) not in rep["outputs"]:
                    continue
            if api.ni_lookup(path) != "absent":
                writer.put(rel, _read_created(path, limit), stage)
                result[key] = rel
            elif key == "report" and rollback_failed and failure_report is not None:
                # Never revive the ordinary report writer after a lost seal.
                # Exit 5 diagnostics use only the precharged owned failure journal.
                raw_report = canonical(failure_report)
                if len(raw_report) > limit:
                    raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
                if _stage_report(raw_report, command)["status"] != "ROLLBACK_FAILED":
                    raise Stop("AUTOPILOT_EVIDENCE_INVALID")
                writer.put(rel, raw_report, stage)
                result[key] = rel
        writer.json(result_rel, result, stage)
        if rollback_failed:
            try:
                postflight()
            except Exception as refused:
                stop = _bind_failure_report(_rollback_failure(refused), artifacts, report_rel)
                # Keep the earlier fact if its outcome write is refused too.
                try:
                    _failure_outcome(writer, result, result_rel, prefix, stop)
                except Exception as later:
                    raise _keep_failure(stop, later, rollback_failed=True) from later
                raise stop from refused
    except Exception as refused:
        if rollback_failed:
            stop = _bind_failure_report(_rollback_failure(refused), artifacts, report_rel)
            if stop is not refused:
                raise stop from refused
        raise
    return result_rel


def planning_outcome(artifacts, result_rel):
    result = _decode(artifacts.read(result_rel))
    if not isinstance(result, dict) or result.get("stage") not in PLANNING_COMMANDS:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    return autopilot_outcome(artifacts, result_rel)["document"]


def _command_row(stage, exit_code, status, causal, codes):
    """The listed row of autopilot_outcome that a validated command report falls in: its label in tools/autonomy.py COMMAND_STAGE_ROWS, else None. A success is a row only
    with the evidence it requires among the report's codes (review S0-2 E7); the deferral and rollback rows are named by their exit, status and causal codes."""
    if stage in ("acquire", "install"):
        if (exit_code, status) == (4, "DEFER"):
            return "STAGE_DEFER"
        if (exit_code, status) == (1, "FAIL") and causal == {"TOOLS_RUNNING"}:
            return "TOOLS_RUNNING"
        if stage == "install" and (exit_code, status) == (1, "FAIL") and len(causal) == 1 and causal <= {"INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"}:
            return next(iter(causal))  # a row only if the owner is also active; autopilot_outcome asks that where it always did
        if stage == "install" and (exit_code, status) == (5, "ROLLBACK_FAILED"):
            return "ROLLBACK_FAILED"
    if exit_code == 0 and status == "PASS":
        if stage == "hardware":
            return "HARDWARE_COMPLETE"
        if stage == "plan":
            return "PLAN_SELECTED" if "PLAN_SELECTED" in codes else None
        if stage == "acquire":
            return "ACQUIRED" if "ACQUIRED" in codes else None
        if stage == "install":
            return "INSTALL_ALREADY_COMPLETE" if "INSTALL_ALREADY_COMPLETE" in codes else "INSTALL_COMPLETE" if "INSTALL_COMPLETE" in codes else None
        if stage == "audit":
            return "AUDIT_COMPLETE"
        return None
    if stage == "install-probe" and (exit_code, status) == (0, "SKIPPED") and "INSTALL_ALREADY_COMPLETE" in codes:
        return "INSTALL_ALREADY_COMPLETE"
    if stage == "audit" and (exit_code, status) == (3, "NEEDS_HUMAN"):
        return "AUDIT_NEEDS_HUMAN"
    return None


def autopilot_outcome(artifacts, result_rel, *, facts=frozenset(), owner_active=None, expected_install=None, launch_follows=False, localize_follows=False):
    """Closed command table. A classifier label alone never admits a table row.

    Exit 1/FAIL is normally unlisted/HARD_STOP; only the exact TOOLS_RUNNING and
    activity-qualified stale-input rows override that classification. Safety facts
    always win. Audit exit 3 is a terminal observation, never an exclusion or PASS.
    With launch_follows (a run that asked for an observed launch, S5a-4b) the audit row is Table A: the shared launch gate decides, a launchable
    audit is NOT terminal (the run goes on to the runtime stages) and a run that asked for a launch never ends 0.
    """
    result = _decode(artifacts.read(result_rel))
    historical = isinstance(result, dict) and result.get("schema") == COMMAND_SCHEMA_V1
    keys = {"schema", "stage", "exit", "report", "artifact", "output_key", "stdout", "stderr"}
    if (not isinstance(result, dict) or set(result) != (keys if historical else keys | {"seal_sha256"})
            or result["schema"] not in (COMMAND_SCHEMA, COMMAND_SCHEMA_V1) or not isinstance(result["stage"], str) or result["stage"] not in COMMANDS
            or not (result["artifact"] is None or isinstance(result["artifact"], str))
            or type(result["exit"]) is not int or result["exit"] not in (0, 1, 2, 3, 4, 5)
            or not all(isinstance(result[k], str) for k in ("output_key", "stdout", "stderr"))):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    stage, exit_code = result["stage"], result["exit"]
    seal = getattr(artifacts, "current_seal", None)
    if stage in PLAN_DEPENDENT_COMMANDS and (historical or not api.toolkit_sibling("autonomy")._hex(result["seal_sha256"])
            or seal is not None and result["seal_sha256"] != seal.sha256):
        raise Stop("PLAN_SEAL_PROJECTION_MISMATCH")
    command, _, schema = COMMANDS[stage]
    if not isinstance(result["report"], str):
        raise Stop("AUTOPILOT_REPORT_MISSING", details={"stage": stage, "exit": exit_code})
    report_raw = artifacts.read(result["report"])
    rep = _stage_report(report_raw, command)
    codes = [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]
    causal = {f["code"] for f in rep["findings"] if f["severity"] == "error" or f.get("escalate")}
    causal.update(h["code"] for h in rep["human_actions"])
    autonomy = api.toolkit_sibling("autonomy")
    # AUTO-S0 repair (D9, review S0-2 E7): the command stages register the exact rows they can act on (schema, exit code, row label) in tools/autonomy.py; a result in none of
    # them is HARD_STOP before classify. A result that falls in no listed row is classified for the report only and ends at AUTOPILOT_OUTCOME_UNLISTED below, after the
    # evidence checks, as it always did.
    row = _command_row(stage, exit_code, rep["status"], causal, codes)
    verdict = autonomy.adjudicate_stage_result(stage, {"schema": autonomy.COMMAND_RESULT_SCHEMA, "exit_code": exit_code, "mods": (), "facts": facts, "code": row})
    listed = verdict.reason != "UNKNOWN_RESULT_SCHEMA"
    if not listed:
        if row is not None:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        verdict = autonomy.classify(autonomy.Outcome(stage, exit_code, sorted(causal)[0] if causal else codes[0] if codes else None, (), facts))
    detail = {"stage": stage, "exit": exit_code, "status": rep["status"], "codes": codes,
              "classification": {"kind": verdict.kind, "reason": verdict.reason}, "report_sha256": digest(report_raw)}
    if facts or verdict.reason in ("TYPE_VIOLATION", "UNKNOWN_FACT"):
        raise Stop("AUTOPILOT_SAFETY_FACT", details=detail)
    # Review S0-3 H3 and S0-4 K3: the report's ACTUAL codes are validated against the contract of its row (tools/autonomy.py COMMAND_ROW_CAUSAL for the causal codes, the stage's
    # COMMAND_STAGE_DIAGNOSTICS for the others) BEFORE any row-specific handling: a refusal, a deferral and an incomplete audit are held to it exactly like a success. Any other
    # code is HARD_STOP AUTOPILOT_OUTCOME_UNLISTED. The safety facts above and a rollback failure (no contract: the stronger outcome) keep precedence.
    if autonomy.command_report_problem(stage, row, causal, codes):
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)

    # If an artifact is present, even a refusal must bind valid evidence. Missing
    # artifacts are allowed ONLY for listed refusal rows that can precede a writer.
    doc = None
    if result["artifact"] is not None:
        raw = artifacts.read(result["artifact"])
        value = _decode(raw)
        if stage == "audit":
            if raw != report_raw:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            doc = value.get("audit")
        else:
            doc = value
            if rep["outputs"].get(result["output_key"]) != digest(raw):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        if not isinstance(doc, dict) or doc.get("schema") != schema:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")

    if stage in ("acquire", "install"):
        if stage == "acquire" and (exit_code, rep["status"]) == (4, "DEFER") and "ACQUIRE_RATE_LIMITED" in causal:
            raise Stop("RATE_LIMITED", "RATE_LIMITED", 4, details=detail)  # a provider's rate limit is its own terminal, never a plain deferral
        if (stage == "acquire" and (exit_code, rep["status"]) == (3, "NEEDS_HUMAN") and causal
                and causal <= {"ACQUIRE_MANUAL", "ACQUIRE_NEXUS_MANUAL", "ACQUIRE_ACCESS_REFUSED"}):
            raise Stop("NEEDS_OWNER_ACTION", "NEEDS_OWNER_ACTION", 3, details=detail)
        if (exit_code, rep["status"]) == (4, "DEFER"):
            raise Stop("STAGE_DEFER", "DEFER", 4, details=detail)
        if (exit_code, rep["status"]) == (1, "FAIL") and causal == {"TOOLS_RUNNING"}:
            raise Stop("TOOLS_RUNNING", "DEFER", 4, details=detail)
        if (stage == "install" and (exit_code, rep["status"]) == (1, "FAIL")
                and len(causal) == 1 and causal <= {"INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"}
                and owner_active is not None and owner_active() is True):
            raise Stop(next(iter(causal)), "DEFER", 4, details=detail)
        if stage == "install" and (exit_code, rep["status"]) == (5, "ROLLBACK_FAILED"):
            raise Stop("ROLLBACK_FAILED", "ROLLBACK_FAILED", 5, details=detail)

    ordinary = exit_code == 0 and rep["status"] == "PASS" and verdict.kind == "PASS"
    probe = stage == "install-probe" and (exit_code, rep["status"]) == (0, "SKIPPED") and "INSTALL_ALREADY_COMPLETE" in codes
    audit_human = stage == "audit" and (exit_code, rep["status"]) == (3, "NEEDS_HUMAN")
    if not (ordinary and stage != "install-probe" or probe or audit_human):
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
    if doc is None:
        raise Stop("AUTOPILOT_ARTIFACT_MISSING")
    terminal = None
    if stage == "hardware":
        try:
            api.plan_hardware(doc)
        except api.ModopsError:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
    elif stage == "plan":
        if doc.get("status") != "SELECTED" or doc.get("blocked") != [] or "PLAN_SELECTED" not in codes:
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
    elif stage == "acquire":
        items = doc.get("items")
        if (doc.get("status") != "COMPLETE" or not isinstance(items, list) or not items or "ACQUIRED" not in codes
                or any(not isinstance(i, dict) or i.get("state") != "ACQUIRED" or i.get("status") != "PASS"
                       or i.get("code") != "ACQUIRED" or i.get("origin") not in ("local", "cache") for i in items)):
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
    elif stage in ("install", "install-probe"):
        wanted = {"INSTALL_COMPLETE", "INSTALL_ALREADY_COMPLETE"} if stage == "install" else {"INSTALL_ALREADY_COMPLETE"}
        if (doc.get("status") != "COMPLETE" or doc.get("stage") != "install" or not wanted.intersection(codes)
                or "INSTALL_CHECK_ONLY" in codes or "INSTALL_RECOVERY_PENDING" in codes
                or doc.get("runtime_ready") is not False or doc.get("accepted") is not False
                or not isinstance(expected_install, dict) or set(expected_install) != {"path", "install_id"}
                or result["output_key"] != str(expected_install["path"]) or doc.get("install_id") != expected_install["install_id"]):
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
        # R4: neither a report path nor a copied receipt is proof of the receipt
        # still at the independently plan-derived target location.
        try:
            current = _read_created(Path(expected_install["path"]), COMMAND_LIMIT)
        except OSError:
            raise Stop("AUTOPILOT_FILE_CHANGED") from None
        if current != artifacts.read(result["artifact"]):
            raise Stop("AUTOPILOT_FILE_CHANGED")
    elif stage == "audit":
        if (doc.get("result") != rep["status"] or any(doc.get(k) is not False for k in ("runtime_ready", "accepted", "authorizes_write"))):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        human = {h["code"] for h in rep["human_actions"]}
        terminal = ("TRIAL_INSTALLED_AUDITED" if ordinary else
                    "TRIAL_INSTALLED_AUDIT_INCOMPLETE" if human and human <= AUDIT_INCOMPLETE_CODES else "AUDIT_FINDINGS")
        if launch_follows:  # Table A (A-1 is the refusals above): A-2 BLOCKED is AUDIT_FINDINGS, A-3 and A-4 name the audit and go on to the runtime
            gate, blocking = api.audit_launch_gate(_decode(report_raw), exit_code)
            if gate not in ("BLOCKED", "LAUNCHABLE_PASS", "LAUNCHABLE_INCOMPLETE"):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            terminal, launch_gate = ("AUDIT_FINDINGS" if gate == "BLOCKED" else None), {"verdict": gate, "blocking_codes": sorted(blocking)}
            if terminal is not None:  # the row exit of a terminal is the terminal's exit; the command may have exited 0 beside a blocking warn finding
                again = autonomy.classify(autonomy.Outcome(stage, TERMINAL_EXITS[terminal], sorted(causal)[0] if causal else codes[0] if codes else None, (), facts))
                detail.update(exit=TERMINAL_EXITS[terminal], classification={"kind": again.kind, "reason": again.reason})
            detail["launch_gate"] = launch_gate
    localized = (stage == "audit" and localize_follows and not launch_follows
                 and terminal in ("TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDIT_INCOMPLETE"))
    if localized:  # G4a: the localization stages follow; this row is not terminal and names the audit, and localize-close carries the terminal
        code, terminal = terminal, None
    elif stage == "audit" and launch_follows and terminal is None:  # A-3 and A-4: a non-terminal row that names the audit
        code = "TRIAL_INSTALLED_AUDITED" if detail["launch_gate"]["verdict"] == "LAUNCHABLE_PASS" else "TRIAL_INSTALLED_AUDIT_INCOMPLETE"
    else:
        code = terminal or ("INSTALL_ALREADY_COMPLETE" if stage in ("install", "install-probe") and "INSTALL_ALREADY_COMPLETE" in codes
                            else {"hardware": "HARDWARE_COMPLETE", "plan": "PLAN_SELECTED", "acquire": "ACQUIRED", "install": "INSTALL_COMPLETE"}[stage])
    return dict(detail, code=code, document=doc, terminal=terminal)


def detect_hardware(artifacts, target, *, main=None):
    result = planning_command(artifacts, "hardware", ["--mo2", str(target)], "hardware-command", "hardware.json", main=main)
    return planning_outcome(artifacts, result)


def default_plugin_slots(game_data, check):
    """Base masters + present Skyrim.ccc entries, matching plugin_load_list's implicit set.

    No active owner profile is read. Headers use ni_plugin (ESL flag OR suffix);
    absent/malformed/unsafe base files or CCC observations cannot imply zero.
    """
    try:
        root = Path(os.path.abspath(game_data))
        plain_chain(root)
        api.ni_named_roots([("game Data", root.resolve())])
        names = {}
        for index, path in enumerate(root.iterdir()):
            check()
            if index >= 20000:
                raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
            if path.suffix.lower() in (".esm", ".esp", ".esl"):
                api.ni_member(path.name, "game plugin")
                key = api.name_key(path.name)
                if key in names:
                    raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
                names[key] = path
        wanted = {api.name_key(n) for n in api.BASE_MASTERS}
        if not wanted <= set(names):
            raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
        ccc = root.parent / "Skyrim.ccc"
        if api.ni_lookup(ccc) != "absent":
            body = _read_created(ccc, 1 << 20).decode("utf-8-sig")
            for line in body.splitlines():
                check()
                name = line.strip()
                if not name:
                    continue
                if len(api.ni_member(name, "Skyrim.ccc plugin")) != 1 or Path(name).suffix.lower() not in (".esm", ".esp", ".esl"):
                    raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
                if api.name_key(name) in names:
                    wanted.add(api.name_key(name))
        counts = {"full_plugins": 0, "light_plugins": 0}
        plugins = []
        for key in sorted(wanted):
            check()
            path = names[key]
            before = plain_file(path)
            with path.open("rb") as stream:
                head = stream.read(8)
            # ni_plugin delegates to plugin_masters, which reads the TES4 body.
            # Bound that read before entering it; do not allocate an arbitrary header.
            if len(head) != 8 or head[:4] != b"TES4" or int.from_bytes(head[4:], "little") > 16 << 20:
                raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
            info = api.ni_plugin(path)
            after = plain_file(path)
            if any(getattr(before, k) != getattr(after, k) for k in ("st_dev", "st_ino", "st_size", "st_mtime_ns")):
                raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
            counts["light_plugins" if info["light"] else "full_plugins"] += 1
            plugins.append({"name": path.name, "light": info["light"]})
        if any(counts[k] > api.NEW_PLAN_ENGINE[k] for k in counts):
            raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
        return {"counts": counts, "plugins": plugins}
    except (OSError, ValueError, api.ModopsError):
        raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN") from None


def planning_request(hardware, policy, counters, default_plugins, runtime, ids, *, series_spent=None):
    caps = policy_caps(api.toolkit_sibling("autonomy_synth").bound(policy), series_spent)
    hw = api.plan_hardware(hardware)
    budgets = {"disk_mib": min(hw["disk_free_mib"], max(0, caps["disk_bytes"] - counters.get("disk_bytes", 0)) >> 20),
               "vram_mib": hw["vram_mib"], "ram_mib": hw["ram_mib"],
               **{k: api.NEW_PLAN_ENGINE[k] - default_plugins["counts"][k] for k in api.NEW_PLAN_ENGINE}}
    req = {"schema": api.NEW_PLAN_REQUEST, "game_runtime": runtime,
           "target_resolution": {k: hw["display"][k] for k in ("width", "height")},
           "required_categories": [], "optional_categories": [CATEGORY], "optional_dependencies": [], "pins": [], "exclude": [],
           "budgets": budgets, "search_limit": 100000, "exact_selection": sorted(ids)}
    return api.plan_request(req, automated=True)


def resolve_candidates(artifacts, catalogue, request, pins, prefix, *, on_update=None, stop_on_terminal=True):
    """Monotonic eligibility/conflict fixpoint using the existing single-category ledger.

    Scratch ledger is NEW, never recovered here. Each update gets an immutable
    listed snapshot; on_update binds it durably before the next exclusion. Ledger
    recovery remains separate. Synthesized dependencies are single required edges.
    """
    syn, autonomy = api.toolkit_sibling("autonomy_synth"), api.toolkit_sibling("autonomy")
    doc = syn.validate_structure(catalogue)
    rows = {c["id"]: c for c in doc["candidates"]}
    identities = doc["candidates"] + doc["catalogue"]["excluded_rows"]
    ids = {c["id"] for c in identities}
    if (len(ids) > MAX_ARCHIVES or any(c["categories"] != [CATEGORY] for c in identities)
            or set(request["exact_selection"]) != ids):
        raise Stop("AUTOPILOT_RESOLUTION_INVALID")
    _, pinned = owner_pins(pins)
    if pinned - ids:
        raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    dependents = {cid: set() for cid in ids}
    for cid, row in rows.items():
        for dep in row["dependencies"] if row["dependencies"] != "unknown" else []:
            if dep["kind"] != "required" or len(dep["any_of"]) != 1:
                raise Stop("AUTOPILOT_RESOLUTION_INVALID")
            dependents[dep["any_of"][0]["id"]].add(cid)
    path = artifacts.path(f"work/{prefix}/ledger.json", mkdir=True)
    if api.ni_lookup(path) != "absent":
        raise Stop("AUTOPILOT_UNLISTED_FILE")
    previous_exclusions = artifacts.counters.get("exclusions", 0)
    if type(previous_exclusions) is not int or not 0 <= previous_exclusions <= artifacts.caps["exclusions"]:
        raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
    exclusion_cap = artifacts.caps["exclusions"] - previous_exclusions
    ledger = autonomy.ExclusionLedger(path, dependents={k: frozenset(v) for k, v in dependents.items()},
                                     category_of=dict.fromkeys(ids, CATEGORY), required_categories=frozenset(),
                                     cap=max(1, exclusion_cap))
    remaining, snapshots = set(ids), []

    def exclude(cid, reason):
        if cid not in remaining:
            return
        artifacts.check()
        if not exclusion_cap:
            raise cap_reached("exclusions", artifacts.caps["exclusions"])
        # Conservative scratch bound: at most 200 rows, IDs <= 128 chars,
        # reason <= 500, plus JSON escaping/metadata. Immutable copy charged too.
        bound = 2048 * (len(ids) + 1)
        artifacts.charge(bound)
        try:
            added = ledger.exclude(cid, reason)
        except autonomy.CapReached:
            raise cap_reached("exclusions", artifacts.caps["exclusions"]) from None
        remaining.difference_update(added)
        raw = _read_created(path, bound)
        rel = f"{prefix}/ledger-{len(snapshots) + 1}.json"
        artifacts.put(rel, raw, "resolve")
        snapshots.append(rel)
        artifacts.counters["exclusions"] = previous_exclusions + ledger.ledger_digest()[1]
        artifacts.checkpoint()
        if on_update is not None:
            binding = f"{prefix}/ledger-binding-{len(snapshots)}.json"
            artifacts.json(binding, {"ledger": ledger_value()}, "resolve")
            on_update(binding)

    def ledger_value():
        return {"sha256": ledger.ledger_digest()[0], "inputs_sha256": ledger.inputs_sha256,
                "snapshots": list(snapshots), "entries": copy.deepcopy(ledger._entries)}

    while remaining:
        artifacts.check()
        live_request = dict(request, exact_selection=sorted(remaining))
        reasons = api.plan_eligibility(doc["catalogue"], rows, live_request)
        bad = [cid for cid in sorted(remaining) if reasons[cid]]
        if bad:
            for cid in bad:
                exclude(cid, reasons[cid][0])
            continue  # void pins BEFORE constructing the conflict graph
        graph = {cid: {c["candidate"] for c in rows[cid]["conflicts"]} & remaining for cid in remaining}
        keep = remaining & pinned
        if any(graph[cid] & keep for cid in keep):
            raise Stop("PINS_CONTRADICT", "PINS_CONTRADICT", 3)
        neighbours = set().union(*(graph[cid] for cid in keep)) if keep else set()
        if neighbours:
            for cid in sorted(neighbours):
                exclude(cid, "CONFLICT_WITH_OWNER_PIN")
            continue  # cascades can void another pin or split a component
        # Item (f): a masters-only candidate (no author-declared dependency list) ranks below one that has a list, so where the two conflict the
        # masters-only one is the loser; equal ranks still tie below. A pinned candidate is never removed here.
        below = {cid for cid in remaining - keep if rows[cid]["ranking"].get("dependency_basis") == "masters-only"
                 and any(rows[other]["ranking"].get("dependency_basis") != "masters-only" for other in graph[cid])}
        if below:
            for cid in sorted(below):
                exclude(cid, "RANKED_BELOW_DECLARED_DEPENDENCIES")
            continue
        seen, tied = set(), set()
        for cid in sorted(remaining):
            if cid in seen:
                continue
            component, todo = set(), [cid]
            while todo:
                artifacts.check()
                current = todo.pop()
                if current not in component:
                    component.add(current)
                    todo.extend(graph[current] - component)
            seen.update(component)
            if len(component) > 1:
                if component & keep:
                    raise Stop("AUTOPILOT_RESOLUTION_INVALID")  # every pinned neighbour was already removed
                tied.update(component)
        if not tied:
            break
        for cid in sorted(tied):
            exclude(cid, "TIE_UNPINNED")
    totals = {k: sum(rows[cid]["resources"][k] for cid in remaining) for k in api.NEW_PLAN_BUDGETS}
    over = [{"key": k, "total": totals[k], "budget": request["budgets"][k]} for k in api.NEW_PLAN_BUDGETS
            if totals[k] > request["budgets"][k]]
    result = {"selected": sorted(remaining), "void_pins": sorted(pinned - remaining), "resource_totals": totals,
              "over_budget": over, "ledger": ledger_value()}
    artifacts.json(prefix + "/resolution.json", result, "resolve")
    if on_update is not None:
        on_update(prefix + "/resolution.json")
    if stop_on_terminal and not remaining:
        raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3, details=result)
    if stop_on_terminal and over:
        raise Stop("OVER_BUDGET", "OVER_BUDGET", 3, details=result)
    return result


def plan_downloads(artifacts, candidates, requirements, policy, captured_on, runtime, hardware_rel, game_data, target, *, main=None):
    """Two synthesis attempts, one exact plan; no acquire/install or production preflight.

    Hardware must already be a listed artifact. Caller owns preflight/protection
    callbacks. Attempt numbers share the central counter with network retries.
    """
    artifacts.check()
    policy = api.toolkit_sibling("autonomy_synth").bound(policy)  # retain exact load_policy bytes, not a re-encoding
    config = policy[1]
    if policy_caps(policy, artifacts.series_spent) != artifacts.caps:
        raise Stop("AUTOPILOT_POLICY_MISMATCH")
    if artifacts.caps["attempts"] < 2:
        raise Stop("POLICY_ATTEMPTS_TOO_LOW", "CAP_REACHED", 3)
    owner_pins(config["owner_pins"])
    ids = [c["id"] for c in candidates]
    if not ids:
        raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3)
    if len(ids) != len(set(ids)) or len(ids) > MAX_ARCHIVES:
        raise Stop("AUTOPILOT_RESOLUTION_INVALID")
    hardware = _decode(artifacts.read(hardware_rel))
    defaults = default_plugin_slots(game_data, artifacts.check)
    req = planning_request(hardware, policy, artifacts.counters, defaults, runtime, ids, series_spent=artifacts.series_spent)
    first = artifacts.attempt()
    artifacts.json(f"a{first}/default-plugins.json", defaults, "request")
    bootstrap = synthesize_attempt(artifacts, first, req, candidates, requirements, policy, captured_on)
    resolution = resolve_candidates(artifacts, bootstrap, req, config["owner_pins"], f"a{first}")
    final_request = dict(req, exact_selection=resolution["selected"])
    second = artifacts.attempt()
    rebound = synthesize_attempt(artifacts, second, final_request, candidates, requirements, policy, captured_on)
    def stable(doc):
        value = copy.deepcopy(doc)
        for key in ("id", "facts_sha256"):
            value["catalogue"].pop(key)
        return canonical(value)
    if stable(bootstrap) != stable(rebound):
        raise Stop("AUTOPILOT_SYNTHESIS_CHANGED")
    prefix = f"a{second}"
    args = ["--candidates", str(artifacts.path(prefix + "/catalogue.json")),
            "--request", str(artifacts.path(prefix + "/request.json")), "--hardware", str(artifacts.path(hardware_rel)),
            "--facts", str(artifacts.path(prefix + "/facts.json")), "--sources", str(artifacts.path(prefix + "/sources/anchor").parent),
            "--target-mo2", str(target)]
    # Recheck every bound planning input immediately before dispatch.
    for record in artifacts.files:
        if record["path"].startswith(prefix + "/") or record["path"] == hardware_rel:
            artifacts.read(record["path"])
    outcome = planning_command(artifacts, "plan", args, prefix + "/plan-command", prefix + "/plan.json", main=main)
    plan = planning_outcome(artifacts, outcome)
    order, selected = plan.get("install_order"), plan.get("selected")
    if (not isinstance(order, list) or len(order) != len(set(order)) or set(order) != set(resolution["selected"])
            or not isinstance(selected, list) or [r.get("id") for r in selected] != order):
        raise Stop("AUTOPILOT_SELECTION_CHANGED")
    return {"bootstrap_attempt": first, "plan_attempt": second, "resolution": resolution,
            "plan": plan, "plan_path": prefix + "/plan.json", "outcome": outcome}


INI_SEED_SCHEMA_V1 = "modops.autopilot-ini-seed.v1"
INI_SEED_SCHEMA = "modops.autopilot-ini-seed.v2"
INI_SEED_SOURCE_V1 = "game:Skyrim_Default.ini"
INI_SEED_SOURCE = "game:Skyrim_Default.ini+my_games:SkyrimPrefs.ini"
INI_SEED_NAMES = ("Skyrim.ini", "SkyrimCustom.ini", "SkyrimPrefs.ini")
INI_SEED_REASONS_V1 = frozenset({"ABSENT", "NOT_PLAIN", "TOO_LARGE", "UNREADABLE", "INI_UNREADABLE", "LISTS_INCOMPLETE"})
INI_SEED_REASONS = INI_SEED_REASONS_V1 | frozenset(
    {"PREFS_ABSENT", "PREFS_NOT_PLAIN", "PREFS_TOO_LARGE", "PREFS_UNREADABLE", "PREFS_UNRESOLVED"})


def _plain_ini_bytes(source, *, strict=False):
    """One bounded, identity-checked read of a plain single-link INI: (data, None) or (None, reason).

    `strict` (read_trial_prefs only): once the first lstat has succeeded, a vanished file or growth past the limit is UNREADABLE, not
    ABSENT or TOO_LARGE; those two stay the verdicts of the first lstat alone."""
    seen = False
    try:
        st = source.lstat()
        seen = True
        if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            return None, "NOT_PLAIN"
        if st.st_size > api.NI_INI_LIMIT:
            return None, "TOO_LARGE"
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_nlink)
        with source.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (st.st_dev, st.st_ino):
                return None, "UNREADABLE"
            if identity(opened) != identity(st) or not stat.S_ISREG(opened.st_mode):
                return None, "UNREADABLE"
            data = stream.read(api.NI_INI_LIMIT + 1)
            if len(data) > api.NI_INI_LIMIT:
                return None, "UNREADABLE" if strict else "TOO_LARGE"
            if identity(os.fstat(stream.fileno())) != identity(st) or identity(source.lstat()) != identity(st) or len(data) != st.st_size:
                return None, "UNREADABLE"
    except FileNotFoundError:
        return None, "UNREADABLE" if strict and seen else "ABSENT"
    except (Stop, api.ModopsError):
        return None, "NOT_PLAIN"
    except OSError:
        return None, "UNREADABLE"
    return data, None


def read_trial_ini(game):
    """Read only the game default, once and bounded; never look up a profile INI (the global SkyrimPrefs.ini is read only by read_trial_prefs)."""
    if game is None:
        return None, "ABSENT"
    try:
        source = checked_path(game) / "Skyrim_Default.ini"
    except FileNotFoundError:
        return None, "ABSENT"
    except (Stop, api.ModopsError):
        return None, "NOT_PLAIN"
    except OSError:
        return None, "UNREADABLE"
    data, reason = _plain_ini_bytes(source)
    if reason is not None:
        return None, reason
    layer = api.toolkit_sibling("container_layer")
    try:
        complete = layer.parse_ini_lists(data, None, api.ni_key)["complete"]
    except layer.IniUnreadable:
        return None, "INI_UNREADABLE"
    return (data, None) if complete else (None, "LISTS_INCOMPLETE")


def _one_entry(parent, name):
    """DirEntry metadata (never following a link) of the exactly one entry of `parent` named `name`; FileNotFoundError when none."""
    found = None
    with os.scandir(str(parent)) as entries:
        for i, entry in enumerate(entries):
            if i >= 200000:
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
            if os.path.normcase(entry.name) == os.path.normcase(name):
                if found is not None:
                    raise Stop("AUTOPILOT_PATH_UNSAFE")
                found = entry.stat(follow_symlinks=False)
    if found is None:
        raise FileNotFoundError(str(Path(parent) / name))
    return found


def _prefs_unsafe(st, *, directory):
    """True unless the metadata is a plain folder/file: no link, no reparse bit, no cloud bit (no resident-cloud exception)."""
    return bool(stat.S_ISLNK(st.st_mode) or api._acq_is_link(st)
                or getattr(st, "st_file_attributes", 0) & (0x400 | api.QA_CLOUD_ATTRIBUTES)
                or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)))


def read_trial_prefs(my_games):
    """Read the owner's global My Games SkyrimPrefs.ini once and bounded: (data, None) or (None, ABSENT|NOT_PLAIN|TOO_LARGE|UNREADABLE).

    Every check runs before the file is opened. Nothing here resolves a path through links: the ancestry is walked root down from
    directory metadata, so a redirected Documents folder is never contacted by this function. Preflight walks the same ancestry
    root down before it resolves anything (checked_path, tf_checked and the P19 My Games probe use api.root_down_walk; slice H2b). Only the folder name 'Skyrim Special Edition' is supported."""
    try:
        path = Path(api.qa_full_path(str(my_games)))
        for node in reversed((path, *path.parents)):
            st = os.lstat(str(node)) if node == node.parent else _one_entry(node.parent, node.name)
            if _prefs_unsafe(st, directory=True):
                return None, "NOT_PLAIN"
        if api.qa_plain_problem(path / "SkyrimPrefs.ini") is not None:
            return None, "NOT_PLAIN"
        if _prefs_unsafe(_one_entry(path, "SkyrimPrefs.ini"), directory=False):
            return None, "NOT_PLAIN"
    except ValueError:
        return None, "NOT_PLAIN"
    except FileNotFoundError:
        return None, "ABSENT"
    except (Stop, api.ModopsError):
        return None, "NOT_PLAIN"
    except OSError:
        return None, "UNREADABLE"
    return _plain_ini_bytes(path / "SkyrimPrefs.ini", strict=True)


def ini_seed_record(raw):
    """Closed, path-free provenance record (v1: two rows, v2: three rows); artifact bytes remain separately bound."""
    doc = _decode(raw)
    if not isinstance(doc, dict) or set(doc) != {"schema", "source", "ini_files", "not_seeded"}:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    if doc["schema"] == INI_SEED_SCHEMA_V1 and doc["source"] == INI_SEED_SOURCE_V1:
        names, reasons = INI_SEED_NAMES[:2], INI_SEED_REASONS_V1
    elif doc["schema"] == INI_SEED_SCHEMA and doc["source"] == INI_SEED_SOURCE:
        names, reasons = INI_SEED_NAMES, INI_SEED_REASONS
    else:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    rows, reason = doc["ini_files"], doc["not_seeded"]
    if reason is not None:
        if not isinstance(reason, str) or reason not in reasons or rows != []:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    elif (not isinstance(rows, list) or len(rows) != len(names)
          or any(not isinstance(row, dict) or set(row) != {"name", "source", "bytes", "sha256"}
                 or row["name"] != name or row["source"] != name
                 or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= api.NI_INI_LIMIT
                 or not api.toolkit_sibling("autonomy")._hex(row["sha256"])
                 for row, name in zip(rows, names))
          or rows[1]["bytes"] != 0 or rows[1]["sha256"] != digest(b"")):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    return doc


SELECTION_INPUTS = "selection-inputs.json"
COMMAND_SEAL = None


def selected_stage_bindings(root, stage, *, owned=None):
    tc = toolchain_module()
    if owned is None:
        bindings = tc.selected_cli_guard(api, root)
        snapshot = api.toolkit_sibling("autonomy").status()
    else:
        owned.boundary()
        owned.p._formal_verify(final=owned.guard is not None)
        snapshot = api.toolkit_sibling("autonomy").status()
        if snapshot.get("code_paths", {}).get("selected_tools", {}).get("honoured") is not True:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3)
        tc._selected_root(api, root, [path for _, path in api.pd_protected_roots()] + owned.p.formal.roots)
        bindings = {"policy_sha256": snapshot["policy_sha256"], "amendment_sha256": snapshot["amendment_section_sha256"],
                    "consent_sha256": snapshot["consent_sha256"], "consent_revision": snapshot["consent_revision"],
                    "formal_baseline_sha256": digest(owned.p.formal.raw)}
        tc._selected_bindings(bindings)
    if stage == "acquire":
        if snapshot.get("code_paths", {}).get("automated_acquisition", {}).get("honoured") is not True:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3)
    return bindings


def selection_request(artifacts):
    """Assemble S4 only from indexed upstream evidence; absence never becomes qualification."""
    if artifacts.record(SELECTION_INPUTS) is None:
        raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3, details={"reason": "S4_EVIDENCE_UNAVAILABLE"})
    refs = _decode(artifacts.read(SELECTION_INPUTS))
    keys = ("inventory", "supported", "matrix", "baseline", "variants", "categories", "pins")
    if not isinstance(refs, dict) or set(refs) != {*keys, "search_limit", "evidence"}:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    request = {"schema": "modops.selection-request.v1", "search_limit": refs["search_limit"]}
    for key in keys:
        if not isinstance(refs[key], str):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        request[key] = _decode(artifacts.read(refs[key]))
    owned = getattr(artifacts, "owner_source", None)
    if owned is not None:
        matches = [v for v in request["variants"] if v["source"]["file"]["id"] == owned["file"]["id"]
                   and v["source"]["file"]["name"] == owned["file"]["name"]
                   and v["source"]["file"]["sha256"] == owned["file"]["sha256"]]
        if len(matches) != 1:
            raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3, details={"reason": "OWNER_S4_EVIDENCE_UNAVAILABLE"})
        selected = matches[0]
        old = copy.deepcopy(selected["source"])
        for key in ("schema", "scan", "owner_source"):
            old.pop(key, None)
        supplied = copy.deepcopy(owned)
        for key in ("schema", "scan", "owner_source"):
            supplied.pop(key, None)
        supplied["file"].pop("size_bytes")
        supplied["source"]["retrieval"] = old["source"]["retrieval"]
        if old != supplied:
            raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
        selected["source"] = copy.deepcopy(owned)
        selected["rights"]["source_sha256"] = api.toolkit_sibling("autonomy_supply")._catalog().digest(owned)
        # Rebind dependency digests in dependency order; cycles remain unqualified.
        pending = list(request["variants"])
        replacements = {}
        while pending:
            ready = [v for v in pending if all(d["variant_sha256"] not in {p["sha256"] for p in pending}
                                               for d in v["dependencies"])]
            if not ready:
                raise Stop("AUTOPILOT_SELECTION_CHANGED")
            for v in ready:
                old_sha = v["sha256"]
                for dep in v["dependencies"]:
                    dep["variant_sha256"] = replacements.get(dep["variant_sha256"], dep["variant_sha256"])
                v["sha256"] = api.toolkit_sibling("autonomy_supply")._catalog().digest({k: x for k, x in v.items() if k != "sha256"})
                replacements[old_sha] = v["sha256"]
                pending.remove(v)
    return request


def index_selected_files(artifacts, root, stage):
    """Index only the new root just created by S5, never an external/adopted tree."""
    root = Path(root)
    root.relative_to(artifacts.root)
    for folder, directories, files in os.walk(root, followlinks=False):
        plain_chain(Path(folder))
        for name in directories:
            plain_chain(Path(folder) / name)
        for name in files:
            path = Path(folder) / name
            st = plain_file(path)
            rel = path.relative_to(artifacts.root).as_posix()
            if artifacts.record(rel) is not None:
                artifacts.read(rel)
                continue
            artifacts.check()
            artifacts.charge(st.st_size)
            artifacts.files.append({"path": rel, "sha256": api.sha256_file(path), "bytes": st.st_size, "stage": stage})
            artifacts.checkpoint()


LEDGER_REL = "work/acq-ledger/ledger.json"
LEDGER_BINDING_SCHEMA = "modops.autopilot-ledger-binding.v1"
LEDGER_SYNC = ("network_requests", "nexus_requests", "network_bytes", "download_bytes", "attempts", "exclusions")  # disk belongs to Artifacts; whole-run time belongs to the launcher
SELECTED_ACQ_STOPS = {"SELECTED_RATE_LIMITED": ("RATE_LIMITED", "RATE_LIMITED", 4), "SELECTED_BUDGET_EXCEEDED": ("ACQUIRE_BUDGET_EXCEEDED", "HARD_STOP", 1),
                      "SELECTED_LEDGER_INVALID": ("ACQUIRE_LEDGER_INVALID", "HARD_STOP", 1),
                      "SELECTED_PROVIDER_STOP_INVALID": ("ACQUIRE_PROVIDER_STOP_INVALID", "HARD_STOP", 1),
                      "SELECTED_PROVIDER_STOP_UNRECORDED": ("ACQUIRE_PROVIDER_STOP_UNRECORDED", "HARD_STOP", 1)}


def indexless_transfer_gate(binding, spent, context):
    """Bind an indexless ledger to the launcher's current, closed transfer without writing."""
    supply, autonomy = api.toolkit_sibling("autonomy_supply"), api.toolkit_sibling("autonomy")
    if context is None:
        raise ValueError()
    run, downloads, target, trial = context
    root = checked_path(run, absent=True)
    ledger_run = Path(binding[0]).parents[2]
    if root.parent != ledger_run.parent:
        raise ValueError()
    transfer = _decode(supply.evidence_file(root.parent / "transfer.json", 4096))
    if (not isinstance(transfer, dict) or set(transfer) != {"schema", "target", "downloads", "run_id", "series_run_id", "trial_id", "started_utc", "spent", "predecessor"}
            or transfer["schema"] != "modops.autopilot-transfer.v2" or transfer["run_id"] != root.name
            or not supply.EVIDENCE_RUN.fullmatch(root.name) or not isinstance(transfer["started_utc"], str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{7}Z", transfer["started_utc"])
            or transfer["target"] != str(checked_path(target)) or transfer["downloads"] != str(checked_path(downloads))
            or transfer["trial_id"] != trial or transfer["spent"] != spent
            or not supply.EVIDENCE_RUN.fullmatch(transfer["series_run_id"]) or transfer["series_run_id"] == root.name):
        raise ValueError()
    datetime.datetime.fromisoformat(transfer["started_utc"].replace("Z", "+00:00"))
    prior = transfer["predecessor"]
    if (not isinstance(prior, dict) or set(prior) != {"last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "ledger", "handoff_sha256"}
            or not isinstance(prior["last_run_id"], str) or not supply.EVIDENCE_RUN.fullmatch(prior["last_run_id"])
            or prior["last_terminal"] not in ("DEFER", "NEEDS_OWNER_ACTION", "RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN")
            or (not supply._hex(prior["evidence_sha256"]) if prior["last_terminal"] in ("NOT_QUALIFIED", "UNKNOWN") else prior["evidence_sha256"] is not None)
            or prior["handoff_sha256"] is not None
            or prior["ledger"] != {"run_id": ledger_run.name, "series": binding[2], "sha256": binding[1], "index_sha256": None}
            or autonomy.fresh_run_identity_problem(prior["last_run_id"], prior["last_trial_id"], root.name, trial) is not None
            or ledger_run.name != prior["last_run_id"] and api.ni_lookup(root.parent / prior["last_run_id"] / LEDGER_REL) != "absent"):
        raise ValueError()


def series_ledger_gate(path, series_spent, policy, *, sha256=None, series=None, runs_root=None, run=None, downloads=None, target=None, trial=None):
    """Validate exact predecessor bytes before staging, then retain that binding through run creation."""
    supply, autonomy = api.toolkit_sibling("autonomy_supply"), api.toolkit_sibling("autonomy")
    try:
        ledger = path if isinstance(path, supply.AcqLedger) else None
        binding = getattr(ledger, "series_binding", None)
        context = getattr(ledger, "series_context", None)
        if run is not None or downloads is not None or target is not None or trial is not None:
            context = (run, downloads, target, trial)
        if sha256 is not None or series is not None or runs_root is not None:
            if (not supply._hex(sha256) or not supply._hex(series) or not valid_series_spent(series_spent)
                    or set(series_spent) != set(supply.LEDGER_COUNTERS)):
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
            original = Path(path.path if ledger is not None else path)
            checked = checked_path(original, directory=False)
            if (not original.is_absolute() or str(original) != str(checked) or checked.parts[-3:] != ("work", "acq-ledger", "ledger.json")
                    or not supply.EVIDENCE_RUN.fullmatch(checked.parents[2].name)
                    or checked.parents[3] != checked_path(runs_root)):
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
            binding = (str(checked), sha256, series)
        if binding is not None:
            raw = supply.evidence_file(binding[0], supply.LEDGER_FILE_LIMIT)
            if digest(raw) != binding[1]:
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
            loaded = supply.AcqLedger.from_document(supply.evidence_document(raw), binding[0])
            if loaded.series != binding[2] or ledger is not None and loaded.document() != ledger.document():
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
            index_path = Path(binding[0]).parent / "evidence-index.json"
            if api.ni_lookup(index_path) != "absent":
                index_raw = supply.evidence_file(index_path, supply.EVIDENCE_LIMIT)
                index = supply.read_acquisition_evidence_index(Path(binding[0]).parents[2], digest(index_raw))
                if index["series"] != binding[2] or index["ledger"]["sha256"] != binding[1]:
                    raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
            else:
                try:
                    indexless_transfer_gate(binding, series_spent, context)
                except (Stop, api.ModopsError):
                    raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID") from None
            ledger = loaded
            ledger.series_binding = binding
            ledger.series_context = context
        elif ledger is None:
            ledger = supply.AcqLedger.load(path)
        ledger._unchanged()
        base = policy_caps(policy)
        caps = {k: base[{"stage_seconds": "stage_wall_seconds"}.get(k, k)] for k in supply.LEDGER_COUNTERS}
        if ledger.caps != caps or any(ledger.counters[k] != (series_spent or {}).get(k, 0) for k in LEDGER_SYNC):
            raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
    except (supply.LedgerError, OSError, ValueError, TypeError):
        raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID") from None
    if ledger.stop is not None:
        problem = autonomy.rate_limit_reset_problem({k: ledger.stop[k] for k in autonomy.RATE_LIMIT_FIELDS}, int(time.time()))
        if problem is not None:
            raise Stop("RATE_LIMITED", "RATE_LIMITED", 4, details={"reason": problem})
    if binding is not None:
        providers = supply.EVIDENCE_HOSTS | ({ledger.stop["provider"]} if ledger.stop is not None else set())
        for provider in sorted(providers):
            problem = supply.provider_stop_problem(provider, int(time.time()), read_only=True)
            if problem is not None:
                if problem[0] == "ACQUIRE_RATE_LIMITED":
                    raise Stop("RATE_LIMITED", "RATE_LIMITED", 4)
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
    return ledger


def prior_qualification_gate(run, downloads, target, trial, spent, sha256, *, ledger=None, ledger_sha256=None, ledger_series=None):
    """Read the launcher's exact transfer; a caller digest alone never names a predecessor."""
    supply = api.toolkit_sibling("autonomy_supply")
    try:
        if not supply._hex(sha256) or not valid_series_spent(spent) or set(spent) != set(supply.LEDGER_COUNTERS):
            raise ValueError()
        root = checked_path(run, absent=True)
        raw = supply.evidence_file(root.parent / "transfer.json", 4096)
        transfer = _decode(raw)
        if (not isinstance(transfer, dict) or set(transfer) != {"schema", "target", "downloads", "run_id", "series_run_id", "trial_id", "started_utc", "spent", "predecessor"}
                or transfer["schema"] != "modops.autopilot-transfer.v2" or transfer["run_id"] != root.name
                or not supply.EVIDENCE_RUN.fullmatch(root.name) or not isinstance(transfer["started_utc"], str)
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{7}Z", transfer["started_utc"])
                or transfer["target"] != str(checked_path(target)) or transfer["downloads"] != str(checked_path(downloads))
                or transfer["trial_id"] != trial or transfer["spent"] != spent
                or not supply.EVIDENCE_RUN.fullmatch(transfer["series_run_id"])
                or transfer["series_run_id"] == root.name):
            raise ValueError()
        datetime.datetime.fromisoformat(transfer["started_utc"].replace("Z", "+00:00"))
        prior = transfer["predecessor"]
        if (not isinstance(prior, dict) or set(prior) != {"last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "ledger", "handoff_sha256"}
                or prior["last_terminal"] not in ("NOT_QUALIFIED", "UNKNOWN") or prior["evidence_sha256"] != sha256
                or prior["handoff_sha256"] is not None or not supply.EVIDENCE_RUN.fullmatch(prior["last_run_id"])
                or api.toolkit_sibling("autonomy").fresh_run_identity_problem(prior["last_run_id"], prior["last_trial_id"], root.name, trial) is not None):
            raise ValueError()
        if prior["ledger"] is not None:
            ref = prior["ledger"]
            if not isinstance(ref, dict) or set(ref) != {"run_id", "series", "sha256", "index_sha256"} or not supply.EVIDENCE_RUN.fullmatch(ref["run_id"]):
                raise ValueError()
            if (ledger is None or str(checked_path(getattr(ledger, "path", ledger), directory=False)) != str(root.parent / ref["run_id"] / LEDGER_REL)
                    or ledger_sha256 != ref["sha256"] or ledger_series != ref["series"]):
                raise ValueError()
            if ref["index_sha256"] is None:
                if (ref["run_id"] != prior["last_run_id"] and api.ni_lookup(root.parent / prior["last_run_id"] / LEDGER_REL) != "absent"
                        or api.ni_lookup(root.parent / ref["run_id"] / supply.EVIDENCE_INDEX_REL) != "absent"):
                    raise ValueError()
                raw_ledger = supply.evidence_file(root.parent / ref["run_id"] / LEDGER_REL, supply.LEDGER_FILE_LIMIT)
                parsed = supply.AcqLedger.from_document(supply.evidence_document(raw_ledger), root.parent / ref["run_id"] / LEDGER_REL)
                if digest(raw_ledger) != ref["sha256"] or parsed.series != ref["series"]:
                    raise ValueError()
            else:
                index = supply.read_acquisition_evidence_index(root.parent / ref["run_id"], ref["index_sha256"])
                if index["series"] != ref["series"] or index["ledger"]["sha256"] != ref["sha256"]:
                    raise ValueError()
        elif any(value is not None for value in (ledger, ledger_sha256, ledger_series)):
            raise ValueError()
        return {"terminal": prior["last_terminal"], "sha256": sha256, "transfer_sha256": digest(raw)}
    except (Stop, supply.LedgerError, api.ModopsError, OSError, ValueError, TypeError, KeyError):
        raise Stop("AUTOPILOT_SERIES_BINDING_INVALID") from None


def owner_handoff_gate(run, downloads, target, trial, spent, sha256, *, ledger, ledger_sha256, ledger_series):
    """Validate the launcher's selected predecessor before any fresh-run write."""
    supply = api.toolkit_sibling("autonomy_supply")
    try:
        root = Path(os.path.abspath(run))
        if not supply._hex(sha256) or not valid_series_spent(spent) or set(spent) != set(supply.LEDGER_COUNTERS):
            raise ValueError()
        raw = supply.evidence_file(root.parent / "transfer.json", 4096)
        t = _decode(raw)
        if (set(t) != {"schema", "target", "downloads", "run_id", "series_run_id", "trial_id", "started_utc", "spent", "predecessor"}
                or t["schema"] != "modops.autopilot-transfer.v2" or t["run_id"] != root.name
                or not supply.EVIDENCE_RUN.fullmatch(root.name) or t["trial_id"] != trial or t["spent"] != spent
                or t["downloads"] != str(checked_path(downloads)) or t["target"] != str(checked_path(target))
                or not supply.EVIDENCE_RUN.fullmatch(t["series_run_id"]) or t["series_run_id"] == root.name
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{7}Z", t["started_utc"])):
            raise ValueError()
        datetime.datetime.fromisoformat(t["started_utc"].replace("Z", "+00:00"))
        p = t["predecessor"]
        if (set(p) != {"last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "ledger", "handoff_sha256"}
                or p["last_terminal"] != "NEEDS_OWNER_ACTION" or p["evidence_sha256"] is not None
                or p["handoff_sha256"] != sha256 or not supply.EVIDENCE_RUN.fullmatch(p["last_run_id"])
                or api.toolkit_sibling("autonomy").fresh_run_identity_problem(p["last_run_id"], p["last_trial_id"], root.name, trial)):
            raise ValueError()
        ref = p["ledger"]
        if (not isinstance(ref, dict) or set(ref) != {"run_id", "series", "sha256", "index_sha256"}
                or root.name == ref["run_id"] or not supply._hex(ref["index_sha256"])
                or ref["run_id"] != p["last_run_id"]
                   and api.ni_lookup(root.parent / p["last_run_id"] / LEDGER_REL) != "absent"
                or ref["sha256"] != ledger_sha256 or ref["series"] != ledger_series
                or str(checked_path(getattr(ledger, "path", ledger), directory=False)) != str(root.parent / ref["run_id"] / LEDGER_REL)):
            raise ValueError()
        index = supply.read_acquisition_evidence_index(root.parent / ref["run_id"], ref["index_sha256"])
        if index["series"] != ledger_series or index["ledger"]["sha256"] != ledger_sha256:
            raise ValueError()
        producer = _decode(supply.evidence_file(root.parent / ref["run_id"] / "run.json", RUN_LIMIT))
        if api.toolkit_sibling("autonomy").fresh_run_identity_problem(
                ref["run_id"], producer["inputs"]["trial"], root.name, trial):
            raise ValueError()
        matches = [r for r in index["handoffs"] if r["sha256"] == sha256]
        if len(matches) != 1:
            raise ValueError()
        supply.read_handoff(root.parent / ref["run_id"] / matches[0]["path"], sha256)
        return {"transfer": t, "transfer_sha256": digest(raw), "handoff": matches[0]}
    except (Stop, supply.LedgerError, api.ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError):
        raise Stop("AUTOPILOT_OWNER_HANDOFF_INVALID") from None


def sealed_external_expectation(runs_root, selection, policy):
    """Read prior immutable evidence; disposable prior archive bytes are not needed."""
    supply, tc = api.toolkit_sibling("autonomy_supply"), toolchain_module()
    try:
        prior = selection["transfer"]["predecessor"]
        ref = prior["ledger"]
        root = checked_path(Path(runs_root) / ref["run_id"])
        index = supply.read_acquisition_evidence_index(root, ref["index_sha256"])
        if (index["ledger"]["sha256"] != ref["sha256"] or index["series"] != ref["series"]
                or [r for r in index["handoffs"] if r["sha256"] == prior["handoff_sha256"]] != [selection["handoff"]]):
            raise ValueError()
        handoff = supply.read_handoff(root / selection["handoff"]["path"], prior["handoff_sha256"])
        run = _decode(supply.evidence_file(root / "run.json", RUN_LIMIT))
        snapshot = {"policy_sha256": run["policy_sha256"], "consent_sha256": run["consent_sha256"],
                    "code_paths": {k: {"honoured": True} for k in ("autopilot", "automated_review", "network_capture")}}
        run = RunJournal.inspect(root, snapshot, policy, run["inputs"])
        if (run["active"] is not None or run["terminal"] != "NEEDS_OWNER_ACTION"
                or ref["run_id"] == prior["last_run_id"] and run["inputs"]["trial"] != prior["last_trial_id"]
                or run["inputs"]["trial"] == selection["transfer"]["trial_id"]
                or any(run["inputs"][k] != selection["transfer"][k] for k in ("target", "downloads"))):
            raise ValueError()
        def no_write():
            raise Stop("AUTOPILOT_INSPECTION_ONLY")
        a = Artifacts(root, run["files"], run["counters"], document_caps(policy, run), checkpoint=no_write, check=lambda: None)
        bindings = [r for r in a.files if r["stage"] == "selected-tools" and r["path"].endswith("/binding.json")]
        projections = [r for r in a.files if r["stage"] == "projection" and r["path"].endswith("/plan.json")]
        if len(bindings) != 1 or len(projections) != 1:
            raise ValueError()
        binding = _decode(a.read(bindings[0]["path"]))
        sealed_root = checked_path(root / binding["root"])
        # This is deliberately read-only: verify_selected_plan's drift handler may
        # invalidate a live seal, which must never happen to this predecessor.
        _, owner, request, proposal, chain = tc._selected_context(api, sealed_root)
        sealed = tc._selected_read(sealed_root / "plan-seal.json")
        completed = tc._selected_read(sealed_root / "sealed-chain.json")
        if (binding["file_sha256"] != digest(a.read(binding["root"] + "/plan-seal.json"))
                or binding["sha256"] != tc._selected_digest(sealed) or binding["parent_identity"] != api.ni_file_id(root)
                or sealed["request_sha256"] != tc._selected_digest(request) or sealed["proposal"] != proposal
                or sealed["owner_sha256"] != owner["sha256"] or sealed["bindings"] != owner["bindings"]
                or api.toolkit_sibling("autonomy").lifecycle_problem(completed) is not None
                or len(completed) != 7 or completed[:5] != chain
                or completed[5]["evidence_sha256"] != tc._selected_digest(sealed["provision"])
                or completed[6]["evidence_sha256"] != tc._selected_digest(sealed)
                or sealed["predecessor_sha256"] != completed[5]["sha256"]
                or sealed["run_id"] != binding["run_id"] or sealed["trial_id"] != api.sealed_trial_id(run["inputs"]["trial"])):
            raise ValueError()
        chosen = tc.validate_selected_requirements(api, request, proposal)
        matches = [v for v in chosen if v["source"]["file"]["id"] == handoff["file_id"]
                   and v["source"]["file"]["name"] == handoff["archive_name"]
                   and v["source"]["release"]["version"] == handoff["file_version"]
                   and v["source"]["source"]["community"] == handoff["community"]
                   and v["source"]["source"]["page"] == handoff["page_url"]
                   and v["source"]["author"]["id"] == handoff["author"]]
        if len(matches) != 1:
            raise ValueError()
        variant = matches[0]
        sha = variant["source"]["file"]["sha256"]
        if not supply._hex(sha) or sha != handoff["integrity"]["expected_sha256"]:
            raise ValueError()
        plan = _decode(a.read(projections[0]["path"]))
        if (plan["seal"]["sha256"] != binding["sha256"] or plan["seal"]["request_sha256"] != tc._selected_digest(request)
                or plan["seal"]["proposal_sha256"] != tc._selected_digest(proposal)):
            raise ValueError()
        cid = plan["seal"]["variants"][variant["sha256"]]
        items = [i for i in plan["acquisition"] if i["id"] == cid]
        source_route = variant["source"]["source"]["retrieval"]["route"]
        trust = {"nexus": "nexus-identity", "github-release": "publisher-digest", "https": "publisher-digest",
                 "owner_supplied": "content-hash"}.get(source_route)
        if (len(items) != 1 or items[0]["sha256"] != sha or items[0]["hash_trust"] != trust
                or items[0]["file_name"] != handoff["archive_name"] or items[0]["file_id"] != handoff["file_id"]):
            raise ValueError()
        facts_rel = projections[0]["path"].rsplit("/", 1)[0] + "/facts.json"
        facts_raw = a.read(facts_rel)
        if plan["inputs"]["facts"]["sha256"] != digest(facts_raw) or plan["inputs"]["facts"]["bytes"] != len(facts_raw):
            raise ValueError()
        facts = [r for r in _decode(facts_raw)["candidates"] if r["id"] == cid]
        if len(facts) != 1:
            raise ValueError()
        gate = facts[0]["gate"]
        size = gate["facts"]["size"]
        if (gate["verdict"] != "PASS" or gate["facts"]["sha256"] != sha
                or type(size) is not int or not 1 <= size <= supply.MAX_ARCHIVE):
            raise ValueError()
        quarantines = []
        for row in run["outcomes"]:
            if row["stage"] == "quarantine" and row["terminal"] is None:
                q = _quarantine_document(a, _decode(a.read(row["evidence"])))
                if q["candidate"] == cid:
                    quarantines.append((row["evidence"], q))
        if (len(quarantines) != 1 or quarantines[0][1]["size"] != size or quarantines[0][1]["sha256"] != sha
                or quarantines[0][1]["archive"] != f"q/{sha}/{handoff['archive_name']}"):
            raise ValueError()
        return {"source": copy.deepcopy(variant["source"]), "variant": copy.deepcopy(variant), "handoff": handoff,
                "previous": {"run_id": ref["run_id"], "trial_id": run["inputs"]["trial"]},
                "size": size, "sha256": sha, "expectation": {"request_sha256": tc._selected_digest(request),
                "variant_sha256": variant["sha256"], "facts": {"path": facts_rel, "sha256": digest(facts_raw)},
                "quarantine": {"path": quarantines[0][0], "sha256": digest(a.read(quarantines[0][0]))}}}
    except (Stop, supply.LedgerError, tc.ToolchainError, api.ModopsError, OSError, ValueError, TypeError, KeyError, IndexError):
        raise Stop("EXTERNAL_EXPECTATION_MISSING", "NEEDS_OWNER_ACTION", 3) from None


def admit_handoff_source(artifacts, selection, policy, trial, captured_on, *, before_mutation, runner=None):
    supply = api.toolkit_sibling("autonomy_supply")
    expected = sealed_external_expectation(artifacts.root.parent, selection, policy)
    h, prior = expected["handoff"], selection["transfer"]["predecessor"]
    if h["rights"]["retrieval"] != "allowed" or h["rights"]["install"] != "allowed":
        raise Stop("EXTERNAL_FILE_RIGHTS", "NEEDS_OWNER_ACTION", 3)
    if "owner_supplied" not in policy[1]["acquisition"]["routes"]:
        raise Stop("ROUTE_WOULD_FETCH", "ROUTE_WOULD_FETCH", 3)
    source = checked_path(Path(selection["transfer"]["downloads"]) / h["archive_name"], directory=False)
    sha, size = expected["sha256"], expected["size"]
    qrel = f"q/{sha}/{h['archive_name']}"
    def reserve(n):
        before_mutation()
        artifacts.charge(n)
        before_mutation()
        artifacts.put(f"q/{sha}/{supply.MARKER}", b"modops autopilot quarantine\n", "quarantine")
    try:
        admitted = supply.admit_external_file(artifacts.root.parent / expected["previous"]["run_id"] / selection["handoff"]["path"],
            selection["handoff"]["sha256"], source, artifacts.root / "q" / sha,
            ids=(artifacts.root.name, trial, h["file_id"]), previous=(expected["previous"]["run_id"], expected["previous"]["trial_id"]),
            expected_size=size, before_copy=reserve, before_mutation=before_mutation, scan_runner=runner)
    except supply.LedgerError as exc:
        if exc.code not in ("EXTERNAL_FILE_RIGHTS", "EXTERNAL_FILE_SIZE", "EXTERNAL_FILE_IDENTITY",
                            "EXTERNAL_FILE_SCAN", "EXTERNAL_FILE_NAME", "EXTERNAL_EXPECTATION_MISSING"):
            raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID") from exc
        raise Stop(exc.code, "NEEDS_OWNER_ACTION", 3) from exc
    scan_rel = f"work/acq-ledger/owner-sources/{sha}.scan.json"
    before_mutation()
    artifacts.json(scan_rel, admitted["scan_evidence"], "quarantine")
    record = {"schema": "modops.owner-supplied-source.v1",
        "handoff": {"run_id": expected["previous"]["run_id"], **selection["handoff"]},
        "previous": expected["previous"],
        "current": {"run_id": artifacts.root.name, "trial_id": trial}, "local_candidate_id": "owner." + sha[:16],
        "expectation": expected["expectation"],
        "file": {"id": h["file_id"], "name": h["archive_name"], "expected_bytes": size, "observed_bytes": admitted["size"],
                 "expected": h["expected"], "expected_sha256": sha, "observed_sha256": admitted["observed_sha256"],
                 "observed_md5": admitted["observed_md5"]},
        "quarantine": {"path": qrel, "sha256": sha},
        "scan": {"status": "PASS", "scanned_on": captured_on, "evidence_sha256": digest(artifacts.read(scan_rel))},
        "rights": dict(h["rights"])}
    supply._catalog().validate_owner_source(record)
    before_mutation()
    artifacts.json(f"work/acq-ledger/owner-sources/{sha}.json", record, "quarantine")
    original = copy.deepcopy(expected["source"])
    original.update(schema="modops.source-candidate.v2", owner_source=record)
    original["file"]["size_bytes"] = size
    original["source"]["retrieval"] = {"route": "owner_supplied"}
    original["scan"] = {"status": "clean", "sha256": sha, "evidence_sha256": record["scan"]["evidence_sha256"], "scanned_on": captured_on}
    return original


def verify_owner_source(artifacts, source, policy, trial):
    """Re-read prior expectation, source record, marker, scan and current payload."""
    supply = api.toolkit_sibling("autonomy_supply")
    catalog = supply._catalog()
    catalog.validate(source)
    record = source["owner_source"]
    catalog.validate_owner_source(record)
    sha, h = source["file"]["sha256"], record["handoff"]
    if record["current"] != {"run_id": artifacts.root.name, "trial_id": trial}:
        raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
    transfer = _decode(supply.evidence_file(artifacts.root.parent / "transfer.json", 4096))
    ref = transfer["predecessor"]["ledger"]
    selection = owner_handoff_gate(artifacts.root, transfer["downloads"], transfer["target"], trial, transfer["spent"], h["sha256"],
        ledger=artifacts.root.parent / ref["run_id"] / LEDGER_REL, ledger_sha256=ref["sha256"], ledger_series=ref["series"])
    expected = sealed_external_expectation(artifacts.root.parent, selection, policy)
    if (record["expectation"] != expected["expectation"] or record["rights"] != expected["handoff"]["rights"]
            or record["file"]["expected"] != expected["handoff"]["expected"] or record["file"]["expected_bytes"] != expected["size"]
            or record["previous"] != expected["previous"]
            or h != {"run_id": expected["previous"]["run_id"], **selection["handoff"]}):
        raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
    wanted = copy.deepcopy(expected["source"])
    wanted.update(schema=catalog.OWNER_SCHEMA, owner_source=record)
    wanted["file"]["size_bytes"] = expected["size"]
    wanted["source"]["retrieval"] = {"route": "owner_supplied"}
    wanted["scan"] = {"status": "clean", "sha256": sha, "evidence_sha256": record["scan"]["evidence_sha256"],
                      "scanned_on": record["scan"]["scanned_on"]}
    if wanted != source:
        raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
    raw = artifacts.read(f"work/acq-ledger/owner-sources/{sha}.json")
    if _decode(raw) != record:
        raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
    scan_raw = artifacts.read(f"work/acq-ledger/owner-sources/{sha}.scan.json")
    scan = _decode(scan_raw)
    if (digest(scan_raw) != record["scan"]["evidence_sha256"] or scan.get("status") != "CLEAN" or scan.get("verdict") != "PASS"
            or scan.get("sha256") != sha or scan.get("exit_code") != 0 or scan.get("root_exited") is not True
            or scan.get("tree_clean") is not True or scan.get("post_exit") != "POST_EXIT_EMPTY"
            or scan.get("reason") not in ("PASS", "STDOUT_INVALID_UTF8") or not scan.get("signature_before")
            or scan.get("signature_before") != scan.get("signature_after") or scan.get("deleted") is not False):
        raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
    if artifacts.read(f"q/{sha}/{supply.MARKER}") != b"modops autopilot quarantine\n":
        raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
    path = supply.quarantine(artifacts.path(record["quarantine"]["path"]))
    if hash_download(path, supply.MAX_ARCHIVE, artifacts.check) != {
            "sha256": sha, "md5": record["file"]["observed_md5"], "size": record["file"]["expected_bytes"]}:
        raise Stop("ARCHIVE_CHANGED")
    return path, {"path": f"work/acq-ledger/owner-sources/{sha}.json", "sha256": digest(raw)}


def qualification_digest(request):
    """Exact stored S4 inputs, including retained provenance dates; no run-generated fields."""
    return digest(json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8"))


def qualification_reentry(request, prior):
    current = qualification_digest(request)
    if prior is not None and not api.toolkit_sibling("autonomy").fresh_run_may_follow(
            prior["terminal"], previous=prior["sha256"], current=current):
        raise Stop(prior["terminal"], prior["terminal"], 3, details={"reason": "EVIDENCE_UNCHANGED", "qualification_sha256": current})
    return current


def acq_ledger_open(artifacts, policy, series_spent, predecessor=None):
    """The one durable acquisition ledger of this run (modops.acquisition-ledger.v2, inside the owned run): caps from the bound policy, spend carried from the series baseline or
    the predecessor ledger (same series, caps never raised, a passed provider stop released). Acquisition and the selected-tool transfers charge it and nothing else."""
    existing = getattr(artifacts, "acq_ledger", None)
    if existing is not None:
        return existing
    supply = api.toolkit_sibling("autonomy_supply")
    prior = series_ledger_gate(predecessor, series_spent, policy) if predecessor is not None else None
    path = artifacts.path(LEDGER_REL, mkdir=True)
    base = policy_caps(policy)  # the single policy caps constructor
    caps = {k: base[{"stage_seconds": "stage_wall_seconds"}.get(k, k)] for k in supply.LEDGER_COUNTERS}
    try:
        if predecessor is not None:
            ledger = prior.carry(path, caps)
            ledger.release_stop(int(time.time()))
        else:
            spent = {k: (series_spent or {}).get(k, 0) for k in supply.LEDGER_COUNTERS}
            ledger = supply.AcqLedger.create(path, caps, spent, carried_from=digest(canonical(series_spent)) if series_spent is not None else None)
    except supply.LedgerError as exc:
        if exc.code in ("RATE_LIMIT_NOT_RESET", "RATE_LIMIT_RESET_MISSING"):
            raise Stop("RATE_LIMITED", "RATE_LIMITED", 4, details={"reason": exc.code}) from None
        raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID") from None
    try:  # one run, one allowance: what this run already charged (capture, resolution) is part of the ledger's spend, so both together never pass the policy cap
        ledger.absorb(**{k: artifacts.counters.get(k, 0) for k in LEDGER_SYNC if artifacts.counters.get(k, 0)})
    except supply.LedgerError:
        raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID") from None
    artifacts.acq_ledger, artifacts.acq_synced = ledger, dict.fromkeys(LEDGER_SYNC, 0)
    artifacts.acq_ledger_base = {k: ledger.counters[k] for k in LEDGER_SYNC}
    artifacts.acq_ledger_binding = {"schema": LEDGER_BINDING_SCHEMA, "path": LEDGER_REL, "series": ledger.series, "policy_sha256": ledger.policy_sha256,
                                    "carried_from": ledger.carried_from, "lowered": ledger.lowered, "ledger_sha256": ledger.document()["sha256"]}
    return ledger


def acq_binding_check(artifacts, ledger):
    """The journal's ledger-binding artifact is the listed evidence of this run's ledger: it must be the artifact on record and match the ledger wherever the ledger is used."""
    binding, rel = getattr(artifacts, "acq_ledger_binding", None), getattr(artifacts, "acq_ledger_binding_rel", None)
    if (binding is None or rel is None or _decode(artifacts.read(rel)) != binding or ledger.series != binding["series"] or ledger.policy_sha256 != binding["policy_sha256"]
            or ledger.carried_from != binding["carried_from"] or ledger.lowered != binding["lowered"]):
        raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")


def acq_reload_check(before, after, evidence=None):
    """Require monotonic bound state and equality with child evidence. Without evidence, only an exactly unchanged ledger is admissible."""
    if (after.series != before.series or after.caps != before.caps or after.carried_from != before.carried_from or after.policy_sha256 != before.policy_sha256
            or after.lowered != before.lowered or after.sequence < before.sequence or any(after.counters[k] < before.counters[k] for k in before.counters)):
        raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
    if evidence is not None:
        stop = after.stop and {k: after.stop[k] for k in ("provider", "status", "reset_epoch", "recorded_epoch")}
        if not isinstance(evidence, dict) or evidence.get("counters") != after.counters or evidence.get("stop") != stop or evidence.get("series") != after.series:
            raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
    elif after.document() != before.document():
        raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")


def sync_acq_ledger(artifacts):
    """Mirror what the ledger spent since this run opened it into the run's own counters (the summary and the next series baseline); never lowers a counter."""
    ledger = getattr(artifacts, "acq_ledger", None)
    if ledger is None:
        return
    for k in LEDGER_SYNC:
        delta = ledger.counters[k] - artifacts.acq_ledger_base[k]
        if delta > artifacts.acq_synced[k]:
            artifacts.counters[k] = artifacts.counters.get(k, 0) + delta - artifacts.acq_synced[k]
            artifacts.acq_synced[k] = delta
    artifacts.checkpoint()


def prepare_selected_run(artifacts, prefix, request_rel, proposal_rel, evidence, *, trial, baseline_root, protected_roots, guard, ledger=None):
    """S4 -> five actual evidence receipts -> fixed S5 actions -> parent-bound seal."""
    tc = toolchain_module()
    request, proposal = _decode(artifacts.read(request_rel)), _decode(artifacts.read(proposal_rel))
    tc.validate_selected_requirements(api, request, proposal)
    autonomy = api.toolkit_sibling("autonomy")
    if set(evidence) != set(autonomy.LIFECYCLE_STATES[:4]):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    run_id = artifacts.root.name
    chain = []
    for state in autonomy.LIFECYCLE_STATES[:5]:
        observed = digest(canonical(proposal)) if state == "SELECTED_UNSEALED" else digest(artifacts.read(evidence[state]))
        chain.append(autonomy.lifecycle_receipt(state, run_id, chain[-1]["sha256"] if chain else None, observed))
    if autonomy.lifecycle_problem(chain) is not None:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    artifacts.json(prefix + "/lifecycle.json", chain, "selected-tools")
    bindings = guard()
    root = tc.create_selected_run(api, artifacts.root, request, proposal, chain, bindings,
        trial_id=api.sealed_trial_id(trial), protected_roots=protected_roots, baseline_root=baseline_root, before_mutation=guard)
    index_selected_files(artifacts, root, "selected-tools")
    for action in ("validate", "provision", "seal", "verify"):
        guard()
        try:
            result = tc.selected_command(api, root, action, ledger)
        except tc.ToolchainError as exc:
            if exc.code in SELECTED_ACQ_STOPS:  # a transfer's ledger stop, after the toolchain's own rollback decision: its own terminal or code, never a selected hard stop
                code, terminal, exit_code = SELECTED_ACQ_STOPS[exc.code]
                raise Stop(code, terminal, exit_code, details={"stage": "selected-tools", "action": action}) from exc
            raise
        finally:
            sync_acq_ledger(artifacts)
        guard()
        index_selected_files(artifacts, root, "selected-tools")
        artifacts.json(prefix + "/" + action + ".json", result, "selected-tools")
    sealed = tc.verify_selected_plan(api, root, bindings=guard(), before_mutation=guard)
    relative = root.relative_to(artifacts.root).as_posix()
    bound = {"schema": "modops.autopilot-seal-binding.v1", "root": relative, "sha256": tc._selected_digest(sealed),
             "file_sha256": digest(artifacts.read(relative + "/plan-seal.json")),
             "run_id": sealed["run_id"], "trial_id": sealed["trial_id"], "parent_identity": api.ni_file_id(artifacts.root)}
    if ledger is not None:  # the owning run journal binds the ledger digest, its series and its predecessor
        artifacts.acq_ledger_binding_rel = artifacts.json(prefix + "/ledger-binding.json", artifacts.acq_ledger_binding, "selected-tools").relative_to(artifacts.root).as_posix()
    rel = prefix + "/binding.json"
    artifacts.json(rel, bound, "selected-tools")
    artifacts.current_seal = CurrentSeal(root, bound["sha256"], guard=guard, artifacts=artifacts, binding_rel=rel)
    artifacts.current_seal.require_current_seal("selected-tools")
    return rel


class CurrentSeal:
    """Fresh S5 proof tied to an indexed parent journal; never a cached authorization."""
    def __init__(self, root, sha256, *, guard=None, artifacts=None, binding_rel=None):
        self.tc = toolchain_module()
        self.root, self.sha256 = Path(root), sha256
        self.guard = guard
        self.artifacts, self.binding_rel = artifacts, binding_rel
        self.failed = False

    def bindings(self, stage):
        return self.guard(stage) if self.guard is not None else selected_stage_bindings(self.root, stage)

    @contextlib.contextmanager
    def command_scope(self):
        global COMMAND_SEAL
        previous = COMMAND_SEAL
        if previous is not None and previous is not self:
            raise Stop("PLAN_SEAL_CONTEXT_CONFLICT")
        COMMAND_SEAL = self
        try:
            yield
        finally:
            COMMAND_SEAL = previous

    def parent_store(self, *, check=True):
        if check and self.artifacts is not None:
            self.artifacts.check()
        parent = self.root.parent
        if _read_created(parent / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES:
            raise Stop("PLAN_SEAL_PARENT_INVALID")
        doc = _decode(_read_created(parent / "run.json", RUN_LIMIT))
        caps = dict.fromkeys(COUNTERS, 1 << 62)
        RunJournal._validate(doc, caps)
        if doc["terminal"] is not None or self.artifacts is None and doc["active"] is not None:
            raise Stop("PLAN_SEAL_INTENT_UNRESOLVED")
        self.parent_document = doc
        if self.artifacts is not None:
            if self.artifacts.root != parent or self.artifacts.files != doc["files"]:
                raise Stop("PLAN_SEAL_PARENT_INVALID")
            return self.artifacts
        def refuse_write():
            raise Stop("AUTOPILOT_INSPECTION_ONLY")
        return Artifacts(parent, doc["files"], doc["counters"], caps, checkpoint=refuse_write, check=lambda: None)

    def invalidate(self, reason="BINDING_DRIFT"):
        self.failed = True
        downstream = [] if self.artifacts is None else [r["sha256"] for r in self.artifacts.files
            if r["stage"] in ("acquire", "install", "install-probe", "audit", *LOCALIZE_STAGES, *RUNTIME_GATED)]
        if api.ni_lookup(self.root / "invalidation.json") == "absent":
            try:
                self.tc.invalidate_selected_plan(api, self.root, sealed_sha256=self.sha256,
                    downstream=downstream, reason=reason, before_mutation=lambda: self.bindings("invalidate"))
            except (self.tc.ToolchainError, Stop, OSError, ValueError):
                # Never bypass a lost owner/activity/formal-save guard with a fallback writer.
                return False
        return True

    def require_current_seal(self, stage):
        if self.failed:
            raise Stop("PLAN_SEAL_INVALIDATED")
        if not isinstance(self.sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
            raise Stop("PLAN_SEAL_REQUIRED")
        try:
            bindings = self.bindings(stage)
        except self.tc.ToolchainError as exc:
            self.failed = True
            if exc.code == "SELECTED_DEFER":
                raise Stop("OWNER_ACTIVE", "DEFER", 4) from exc
            raise Stop(exc.code) from exc
        # Journal, owner and cap Stops of the run itself are not seal drift: they pass through unchanged and never invalidate.
        if self.artifacts is not None:
            self.artifacts.check()
        try:
            a = self.parent_store(check=False)  # the run's own check already ran above, outside the invalidating try
            if any(self.parent_document[key] != bindings[key] for key in ("policy_sha256", "consent_sha256")):
                raise Stop("PLAN_SEAL_STALE")
            relative = self.root.relative_to(a.root).as_posix()
            matches = [r["path"] for r in a.files if r["stage"] == "selected-tools" and r["path"].endswith("/binding.json")]
            if len(matches) != 1 or self.binding_rel is not None and matches[0] != self.binding_rel:
                raise Stop("PLAN_SEAL_PARENT_INVALID")
            bound = _decode(a.read(matches[0]))
            if (bound["schema"] != "modops.autopilot-seal-binding.v1" or bound["root"] != relative
                    or bound["sha256"] != self.sha256 or bound["parent_identity"] != api.ni_file_id(a.root)
                    or bound["file_sha256"] != digest(a.read(relative + "/plan-seal.json"))):
                raise Stop("PLAN_SEAL_STALE")
            for rec in a.files:
                if rec["path"].startswith(relative + "/") or rec["stage"] in ("selection", "projection", "hardware"):
                    a.read(rec["path"])
            sealed = self.tc.verify_selected_plan(api, self.root, bindings=bindings,
                before_mutation=lambda: self.bindings(stage))
            if self.tc._selected_digest(sealed) != self.sha256:
                raise Stop("PLAN_SEAL_STALE")
            if bound["run_id"] != sealed["run_id"] or bound["trial_id"] != sealed["trial_id"]:
                raise Stop("PLAN_SEAL_PROJECTION_MISMATCH")
            return sealed
        except (self.tc.ToolchainError, Stop, OSError, ValueError, KeyError, TypeError) as exc:
            self.invalidate()
            code = exc.code if isinstance(exc, Stop) and exc.code.startswith("PLAN_SEAL_") else ("PLAN_SEAL_INVALIDATED" if getattr(exc, "code", None) == "SELECTED_INVALIDATED" else "PLAN_SEAL_INVALID")
            raise Stop(code, details={"stage": stage, "sealed_sha256": self.sha256,
                       "cause": getattr(exc, "code", type(exc).__name__)}) from exc


PLAN_DEPENDENT_COMMANDS = frozenset({"acquire", "install", "install-probe", "audit"})


class TrialStages:
    """Offline trial composition, NOT a run/resume controller or an authorization.

    The caller must already own the run and target and supply formal-save/activity
    guards. Each method takes a NEW attempt-scoped prefix; no listed output is
    overwritten. The installer alone owns its transaction, lock and rollback.
    """
    def __init__(self, artifacts, plan_rel, hardware_rel, target, trial, policy, *, before_mutation, owner_active, game=None, my_games=None):
        if not callable(before_mutation) or not callable(owner_active):
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.a, self.before_mutation, self.owner_active = artifacts, before_mutation, owner_active
        self.policy = api.toolkit_sibling("autonomy_synth").bound(policy)
        self.target = Path(os.path.abspath(target))
        plain_chain(self.target)
        self.target = self.target.resolve()
        api.ni_named_roots([("target", self.target)])
        if (api._acq_within(self.target, artifacts.root) or api._acq_within(artifacts.root, self.target)
                or not isinstance(trial, str) or not api.NI_LABEL.fullmatch(trial) or api.NEW_PLAN_RESERVED.fullmatch(trial)):
            raise Stop("AUTOPILOT_INPUT_INVALID")
        parent = artifacts.path(plan_rel).parent.relative_to(artifacts.root).as_posix()
        self.paths = {"plan": plan_rel, "hardware": hardware_rel,
                      **{k: f"{parent}/{k}.json" for k in ("candidates", "request", "facts")}}
        self.paths["candidates"] = f"{parent}/catalogue.json"
        self.sources = f"{parent}/sources"
        self.trial, self.install_exit_five = trial, False
        self.localize_follows = False  # G4a: set by the driver when the localization stages may follow the audit (personal use admitted, not a launch run)
        self.game, self.my_games, self.ini_seed_rel, self.launch_follows = game, my_games, None, False  # launch_follows: set by the driver of a run that asked for an observed launch (Table A)
        self.plan, self.catalogue, self.rows = self.recheck()
        plan_sha = digest(artifacts.read(plan_rel))
        # Exact existing ni_verify_inputs identity algorithm, without invoking a
        # mutating check or trusting a report-supplied receipt path.
        iid = digest(json.dumps([api.NI_RECEIPT, plan_sha, trial, os.path.normcase(str(self.target))]).encode("utf-8"))[:12]
        self.install = {"install_id": iid, "path": self.target / "modops/new-installs" / iid / "receipt.json"}

    def recheck(self):
        a = self.a
        self.before_mutation()
        a.check()
        self.seal = getattr(a, "current_seal", None)
        if self.seal is None:
            raise Stop("PLAN_SEAL_REQUIRED")
        sealed = self.seal.require_current_seal("plan")
        if policy_caps(self.policy, a.series_spent) != a.caps:
            raise Stop("AUTOPILOT_POLICY_MISMATCH")
        routes = self.policy[1]["acquisition"]["routes"]
        if "nexus_premium" in routes or "nexus_present" not in routes:
            raise Stop("ROUTE_WOULD_FETCH", "ROUTE_WOULD_FETCH", 3)
        raw = {key: a.read(rel) for key, rel in self.paths.items()}
        plan, cat, facts = (_decode(raw[k]) for k in ("plan", "candidates", "facts"))
        if (plan.get("schema") != api.NEW_PLAN_SCHEMA or plan.get("status") != "SELECTED" or plan.get("blocked") != []
                or plan.get("review", {}).get("policy_sha256") != digest(self.policy[0])
                or cat.get("catalogue", {}).get("qualification") != "automated-policy"):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        for key in ("candidates", "request", "hardware", "facts"):
            binding = plan.get("inputs", {}).get(key, {})
            if binding.get("sha256") != digest(raw[key]) or binding.get("bytes") != len(raw[key]):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        for source in facts["sources"]:
            body = a.read(self.sources + "/" + source["file"])
            if digest(body) != source["sha256"]:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        args = api.argparse.Namespace(**{k: str(a.path(v)) for k, v in self.paths.items()},
                                      sources=str(a.path(self.sources + "/anchor").parent))
        _, binding = api.plan_input(args.candidates, "candidates", allow_null=True, data=raw["candidates"])
        context, _ = api.automated_plan_context(args, raw["candidates"], cat, binding)
        request = _decode(_read_created(self.seal.root / "request.json", COMMAND_LIMIT))
        expected = api.project_selected_plan(request, sealed, *context, plan["seal"]["target_summary"], self.target)
        if (api.plan_json_bytes(expected) != raw["plan"]
                or sealed["trial_id"] != api.sealed_trial_id(self.trial)):
            self.seal.invalidate()
            raise Stop("PLAN_SEAL_PROJECTION_MISMATCH")
        rows = {c["id"]: c for c in facts["candidates"]}
        items = plan.get("acquisition")
        if (not isinstance(items, list) or not items or [i.get("id") for i in items] != plan.get("install_order")
                or len({i["id"] for i in items}) != len(items)):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        for item in items:
            gate = rows.get(item["id"], {}).get("gate", {})
            taken = gate.get("facts", {}).get("route", {}).get("acquisition_route")
            nexus_item = (item.get("retrieval", {}).get("route") == "nexus" and item.get("hash_trust") == "nexus-identity"
                          and taken == "nexus_present")
            # an owner-supplied archive is a local copy bound by its SHA256 (retrieval manual, nothing fetched), and only while the policy lists the route
            owner_item = (item.get("community") == OWNER_COMMUNITY and item.get("retrieval", {}).get("route") == "manual"
                          and item.get("hash_trust") == "content-hash" and taken == "owner_supplied" and "owner_supplied" in routes)
            if item.get("retrieval") == {"route": "owner_supplied"}:
                sources = [v["source"] for v in request["variants"] if v["source"].get("owner_source", {}).get("local_candidate_id") == item["id"]]
                if len(sources) != 1:
                    raise Stop("AUTOPILOT_OWNER_SOURCE_INVALID")
                _, reference = verify_owner_source(a, sources[0], self.policy, self.trial)
                owner_item = (reference == item["owner_source"] and item["hash_trust"] == "content-hash"
                              and taken == "owner_supplied" and "owner_supplied" in routes
                              and gate["facts"]["size"] == item["size_bytes"])
            if (not (nexus_item or owner_item) or gate.get("verdict") != "PASS"
                    or gate.get("facts", {}).get("sha256") != item["sha256"]):
                raise Stop("ROUTE_WOULD_FETCH", "ROUTE_WOULD_FETCH", 3)
        return plan, cat, rows

    def args(self, *, audit=False):
        self.recheck()
        pairs = [("--" + k, str(self.a.path(v))) for k, v in self.paths.items() if not (audit and k == "hardware")]
        seal_args = [] if audit else ["--sealed-root", str(self.seal.root), "--seal-sha256", self.seal.sha256]
        return [v for pair in pairs for v in pair] + seal_args + ["--sources", str(self.a.path(self.sources + "/anchor").parent),
                                                       "--target-mo2", str(self.target)]

    def mutation_check(self):
        self.a.check()
        self.before_mutation()
        self.recheck()

    def finish(self, result, prefix, *, installed=False, validate=None):
        """Immutable outcome record before advancing; active intent belongs to run.json."""
        try:
            desc = _decode(self.a.read(result))
        except Exception as refused:
            if installed and self.install_exit_five:
                raise _bind_failure_report(_rollback_failure(refused), self.a, prefix + "/report.json") from refused
            raise
        try:
            out = autopilot_outcome(self.a, result, owner_active=self.owner_active,
                                    expected_install=self.install if installed else None, launch_follows=self.launch_follows,
                                    localize_follows=self.localize_follows)
            if validate is not None:
                try:
                    validate(out)
                except (api.ModopsError, OSError, ValueError, KeyError, TypeError) as exc:
                    raise Stop("AUTOPILOT_EVIDENCE_INVALID", details={"cause": getattr(exc, "code", type(exc).__name__)}) from None
        except Stop as exc:
            rollback_failed = (desc["stage"] == "install" and desc["exit"] == 5
                               or exc.terminal == "ROLLBACK_FAILED" and exc.exit_code == 5)
            if rollback_failed:
                exc = _rollback_failure(exc)
            exc = _bind_failure_report(exc, self.a, prefix + "/report.json")
            final = exc.terminal in FINAL_FAILURES and TERMINAL_EXITS.get(exc.terminal) == exc.exit_code
            try:
                writer = self.a.failure_writer(reservation=self.a._rollback_reserve if rollback_failed else None) if final else self.a
                _failure_outcome(writer, desc, result, prefix, exc)
            except Exception as refused:
                kept = _keep_failure(exc, refused, rollback_failed=rollback_failed)
                if kept is refused:
                    raise refused from exc
                raise kept from refused
            raise exc
        self.a.json(prefix + "/outcome.json", {k: v for k, v in out.items() if k != "document"}
                    | {"command": result, "attempt": self.a.counters.get("attempts", 0)}, desc["stage"])
        return out

    @contextlib.contextmanager
    def scope(self, prefix, *, installing=False):
        with offline_seven_zip():
            if not installing:
                yield
                return
            # Existing automated install facts use tempfile.gettempdir(). Keep
            # that scratch inside the owned run, not the user's default temp.
            work = self.a.path(f"work/{prefix}/facts/anchor", mkdir=True).parent
            old_temp, old_prestate = tempfile.tempdir, api.ni_prestate
            def bounded_prestate(*args, **kwargs):
                self.a.check()
                value = old_prestate(*args, **kwargs)
                if len(api.plan_json_bytes(value)) > COMMAND_LIMIT:
                    raise cap_reached("prestate_bytes", COMMAND_LIMIT)
                return value
            tempfile.tempdir, api.ni_prestate = str(work), bounded_prestate
            try:
                yield
            finally:
                tempfile.tempdir, api.ni_prestate = old_temp, old_prestate

    def acquire(self, prefix, *, main=None):
        self.mutation_check()
        a = self.a
        local, total, largest = [], 0, 0
        supply = api.toolkit_sibling("autonomy_supply")
        for item in self.plan["acquisition"]:
            a.check()
            rel = f"q/{item['sha256']}/{item['file_name']}"
            a.read(f"q/{item['sha256']}/{supply.MARKER}")
            path = supply.quarantine(a.path(rel))
            observed = hash_download(path, min(supply.MAX_ARCHIVE, a.caps["download_bytes"]), a.check)
            expected = self.rows[item["id"]]["gate"]["facts"]
            if any(observed[k] != expected[k] for k in ("md5", "sha256", "size")):
                raise Stop("ARCHIVE_CHANGED")
            total += observed["size"]
            largest = max(largest, observed["size"])
            if item["retrieval"]["route"] != "owner_supplied":
                local.append(str(path.parent))
        # One copy, atomic rename (not a second copy), plus cache marker. Charge
        # conservatively again on replay, even when an identical cache hit wins.
        a.charge(total + len(api.ACQ_CACHE_ID))
        cache = a.path("cache")
        args = self.args() + ["--cache", str(cache), "--execute", "--max-mib", str(max(1, (largest + (1 << 20) - 1) >> 20)),
                              "--deadline-s", str(min(86400, a.caps["stage_wall_seconds"])), "--local", *local]
        ledger = getattr(a, "acq_ledger", None)
        supply_module = api.toolkit_sibling("autonomy_supply")
        if ledger is not None:  # the one acquisition ledger of this run, bound by the journal's binding artifact and by its exact current digest
            try:
                current = supply_module.AcqLedger.load(ledger.path)
            except (supply_module.LedgerError, OSError):
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID") from None
            if current.document() != ledger.document():
                raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
            acq_binding_check(a, current)
            binding = a.acq_ledger_binding
            args += ["--budget-ledger", str(ledger.path), "--budget-ledger-sha256", current.document()["sha256"], "--budget-carried-from", binding["carried_from"] or "none"]
        result = None
        try:
            with self.scope(prefix):
                result = _command(a, "acquire", args, prefix, prefix + "/manifest.json", main=main, dispatch_check=self.mutation_check)
        finally:
            if ledger is not None:
                try:
                    reloaded = supply_module.AcqLedger.load(ledger.path)
                except (supply_module.LedgerError, OSError):
                    raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID") from None
                child, child_evidence = None, None
                if result is not None:
                    try:
                        child_evidence = _decode(a.read(_decode(a.read(result))["report"])).get("acquisition_evidence")
                        child = child_evidence.get("ledger") if isinstance(child_evidence, dict) else None
                    except (Stop, KeyError, TypeError, AttributeError):
                        child = None
                acq_reload_check(ledger, reloaded, child)
                acq_binding_check(a, reloaded)
                a.acq_ledger = reloaded
                sync_acq_ledger(a)
        def publish_evidence():
            if ledger is None:
                return
            def retain(rel, raw):
                a.check()
                if a.record(rel) is not None:
                    if a.read(rel) != raw:
                        raise Stop("AUTOPILOT_FILE_CHANGED")
                    return
                a.charge(len(raw))
                a.files.append({"path": rel, "sha256": digest(raw), "bytes": len(raw), "stage": "acquire"})
                a.checkpoint()
            try:
                supply_module.write_acquisition_evidence_index(a.root, a.acq_ledger, child_evidence,
                    {item["id"] for item in self.plan["acquisition"]},
                    publish=lambda rel, raw: a.put(rel, raw, "acquire"), retain=retain)
            except (supply_module.LedgerError, OSError, ValueError, TypeError) as exc:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID") from exc
        try:
            out = self.finish(result, prefix, validate=lambda out: self.verify_manifest(prefix + "/manifest.json"))
        except Stop as exc:
            if exc.terminal in ("DEFER", "RATE_LIMITED", "NEEDS_OWNER_ACTION", "NOT_QUALIFIED", "UNKNOWN"):
                publish_evidence()
            raise
        publish_evidence()
        return dict(out, manifest_path=prefix + "/manifest.json", outcome=result)

    def verify_manifest(self, manifest_rel):
        self.recheck()
        man = _decode(self.a.read(manifest_rel))
        _, binding = api.plan_input(self.a.path(self.paths["plan"]), "plan", allow_null=True, data=self.a.read(self.paths["plan"]))
        cands = {c["id"]: c for c in self.catalogue["candidates"]}
        cache = api.ni_manifest(man, self.plan, binding, self.plan["inputs"], cands)
        if cache != self.a.path("cache") or any(i["origin"] not in ("local", "cache") for i in man["items"]):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        archives = []
        for item in man["items"]:
            self.a.check()
            archives.append(api.ni_archive(cache, item))
        return man, archives

    def seed_ini(self, prefix):
        if self.ini_seed_rel is None:
            game = self.game if self.game is not None else api.mo2_game_dir(self.target)
            data, reason = read_trial_ini(game)
            try:  # resolved here, never in __init__; P19 probes the same expression
                my_games = self.my_games if self.my_games is not None else api.qa_documents_dir() / "My Games" / "Skyrim Special Edition"
            except ValueError:
                prefs, prefs_reason = None, "UNRESOLVED"
            else:
                prefs, prefs_reason = read_trial_prefs(my_games)
            if reason is None and prefs_reason is not None:
                reason = "PREFS_" + prefs_reason
            rows = []
            if reason is None:  # all or nothing: both reads are done before any file is written
                for name, body in (("Skyrim.ini", data), ("SkyrimCustom.ini", b""), ("SkyrimPrefs.ini", prefs)):
                    self.a.put(f"{prefix}/ini/{name}", body, "install")
                    rows.append({"name": name, "source": name, "bytes": len(body), "sha256": digest(body)})
            rel = prefix + "/ini-seed.json"
            self.a.json(rel, {"schema": INI_SEED_SCHEMA, "source": INI_SEED_SOURCE,
                             "ini_files": rows, "not_seeded": reason}, "install")
            self.ini_seed_rel = rel
        return self.seed_binding()

    def seed_binding(self):
        if self.ini_seed_rel is None:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        doc = ini_seed_record(self.a.read(self.ini_seed_rel))
        parent = self.ini_seed_rel.rsplit("/", 1)[0]
        for row in doc["ini_files"]:
            data = self.a.read(f"{parent}/ini/{row['name']}")
            if len(data) != row["bytes"] or digest(data) != row["sha256"]:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        return doc["ini_files"]

    def install_trial(self, manifest_rel, prefix, *, probe=False, main=None, observe_target=None):
        self.mutation_check()  # a probe still writes disposable facts scratch
        self.seed_ini(prefix)  # made once; the check-only probe uses the same copies
        with self.scope(prefix, installing=True):
            man, archives = self.verify_manifest(manifest_rel)
            supply = api.toolkit_sibling("autonomy_supply")
            lim = api.ni_default_limits()
            work = self.a.path(f"work/{prefix}/listing/anchor", mkdir=True).parent
            sizes, entries = [], 0
            for path in archives:
                self.a.check()
                _, listing = supply.list_archive(path, lim, work)
                sizes.append(sum(size or 0 for _, size in listing))
                entries += len(listing)
            placed = [self.rows[cid]["archive_facts"] for cid in self.plan["install_order"]]
            limit_mib = max(1, (max([*sizes, *(r["unpacked_bytes"] for r in placed)]) + (1 << 20) - 1) >> 20)
            max_files = max(1, entries + sum(len(r["installed_paths"]) + 1 for r in placed))
            if max_files > 200000:
                raise cap_reached("install_files", 200000)
            if limit_mib > 65536:
                raise cap_reached("extract_mib", 65536)
            # Archive-facts quarantine copy + extraction, installer extraction +
            # staged mapping. All three are bounded by the same CLI byte limit.
            # Include generous per-entry inventory/journal/receipt overhead and
            # a bounded prestate (plus atomic copies); reserve BEFORE dispatch.
            reserve = sum(i["bytes"] for i in man["items"]) + 3 * len(archives) * (limit_mib << 20)
            reserve += max_files * 16384 + len(archives) * (1 << 20) + 4 * COMMAND_LIMIT
            self.a.charge(reserve)
            args = self.args() + ["--manifest", str(self.a.path(manifest_rel)), "--trial", self.trial,
                                  "--max-extract-mib", str(limit_mib), "--max-files", str(max_files),
                                  "--deadline-s", str(min(86400, self.a.caps["stage_wall_seconds"]))]
            seeded = self.seed_binding()
            if seeded:
                parent = self.ini_seed_rel.rsplit("/", 1)[0]
                args.extend(["--ini-file", *[str(self.a.path(f"{parent}/ini/{row['name']}")) for row in seeded]])
            if not probe:
                args.append("--execute")
            stage = "install-probe" if probe else "install"
            def dispatch_check():
                self.mutation_check()
                if observe_target is not None:
                    observe_target()
                self.a.check()  # observation time and run-claim drift precede main()
            self.install_exit_five = False
            result = _command(self.a, stage, args, prefix, prefix + "/receipt.json", main=main,
                              receipt_path=self.install["path"], dispatch_check=dispatch_check,
                              on_exit_five=lambda: setattr(self, "install_exit_five", True))
        def validate(out):
            receipt = out["document"]
            if (receipt.get("plan", {}).get("sha256") != digest(self.a.read(self.paths["plan"]))
                    or receipt.get("manifest", {}).get("sha256") != digest(self.a.read(manifest_rel))
                    or receipt.get("inputs") != self.plan["inputs"] or receipt.get("review") != self.plan["review"]
                    or receipt.get("profile", {}).get("ini_files") != self.seed_binding()):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        out = self.finish(result, prefix, installed=True, validate=validate)
        return dict(out, receipt_path=prefix + "/receipt.json", outcome=result)

    def audit(self, receipt_rel, prefix, *, main=None):
        args = self.args(audit=True) + ["--receipt", str(self.install["path"]), "--record-overrides", "--container-layer"]
        expected = self.a.read(receipt_rel)
        if _read_created(self.install["path"], COMMAND_LIMIT) != expected:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        with self.scope(prefix):
            result = _command(self.a, "audit", args, prefix, prefix + "/audit.json", main=main)
        def validate(out):
            desc = _decode(self.a.read(result))
            rep = _stage_report(self.a.read(desc["report"]), "audit-new-trial")
            doc = out["document"]
            seeded = {row["name"]: "SEEDED_UNCHANGED" for row in self.seed_binding()}
            layer = doc.get("container_layer", {})
            if (doc.get("profile", {}).get("ini_files") != seeded
                    or layer.get("status") not in (None, "NOT_APPLICABLE", "NOT_ANALYSED")
                    and layer.get("ini_lists") != ("COMPLETE" if seeded else "INCOMPLETE")):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            binding = doc.get("receipt", {})
            if (rep["inputs"].get(str(self.install["path"])) != digest(expected) or binding.get("sha256") != digest(expected)
                    or binding.get("install_id") != self.install["install_id"] or binding.get("path") != str(self.install["path"])
                    or _read_created(self.install["path"], COMMAND_LIMIT) != expected):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        out = self.finish(result, prefix, validate=validate)
        return dict(out, audit_path=prefix + "/audit.json", outcome=result)


RUN_SCHEMA = "modops.autopilot-run.v1"
RUN_MARKER = ".modops-autopilot"
RUN_MARKER_BYTES = b"modops.autopilot-run.v1\n"
RUN_LIMIT = 8 << 20
COUNTERS = frozenset({"network_requests", "nexus_requests", "network_bytes", "download_bytes",
                      "disk_bytes", "exclusions", "attempts"})
IDENTIFY_CODES = frozenset({"IDENTIFIED", "NOT_FOUND", "AMBIGUOUS", "DUPLICATE_ARCHIVE"})
INTAKE_CODES = IDENTIFY_CODES | frozenset({"CAPTURE_INVALID", "FILE_NOT_MAIN", "MOD_FILES_AMBIGUOUS",
                                        "ARCHIVE_NAME_UNKNOWN", "NAME_COLLISION", "PLAN_INPUT_INVALID",
                                        "OWNER_SUPPLIED", "OWNER_NAME_INVALID"})  # the last two: the owner_supplied route (identify rows never carry them)
INTERNAL_CODES = {"ownership": "OWNERSHIP_COMPLETE", "preflight": "PREFLIGHT_COMPLETE", "identify": "IDENTIFY_COMPLETE", "capture": "CAPTURE_COMPLETE", "intake": "INTAKE_COMPLETE",
                  "quarantine": "QUARANTINE_COMPLETE", "gate": "GATE_COMPLETE", "facts": "FACTS_COMPLETE",
                  "synthesize": "SYNTHESIS_COMPLETE", "resolve": "RESOLUTION_COMPLETE",
                  "selection": "SELECTION_COMPLETE", "selected-tools": "SELECTED_TOOLS_COMPLETE", "projection": "PROJECTION_COMPLETE",
                  # S5a-4b: the observed-launch stages (only a run that asked for a launch, run schema v3, ever reaches them)
                  "runtime-prepare": "RUNTIME_PREPARED", "runtime": "LAUNCH_RECORDED", "runtime-feedback": "FEEDBACK_ASSESSED",
                  # G4a (DESIGN-G4 r5 4.1): exactly these four localization stages; COMMANDS is not extended (the commands run inside the adapter)
                  "localize-queue": "LOCALIZE_QUEUED", "localize-translate": "LOCALIZE_TRANSLATED", "localize-build": "LOCALIZE_BUILT", "localize-close": "LOCALIZE_CLOSED"}
LOCALIZE_STAGES = ("localize-queue", "localize-translate", "localize-build", "localize-close")
PLAN_DEPENDENT_STAGES = frozenset({*PLAN_DEPENDENT_COMMANDS, "projection", "ownership", "runtime-feedback", *LOCALIZE_STAGES, *RUNTIME_GATED})
STAGE_CAPABILITY = {"acquire": "automated_acquisition"}
RUN_STAGES = frozenset(COMMANDS) | frozenset(INTERNAL_CODES) | {"quarantine", "resolve", "report", "guard"}
# AUTO-S0 (amendment 2026-10-24, "Owner-activity deferral"): every stage is classified once against the entry points of tools/autonomy.py ENTRY_POINTS. A stage that mutates the
# target, writes the cache or quarantine, launches or restores names its entry point; a stage that only reads, or writes only this run's own evidence folder, names None. The
# journal begins no stage that is not classified here, so a new stage cannot be added without deciding whether it is a mutation (StageTableTests in tests/test_modops_autopilot.py
# checks the mapping against RUN_STAGES and against the entry-point table). The activity DEFER itself is raised by RunJournal.begin through its check, immediately before the dispatch.
STAGE_ENTRY_POINTS = {
    "hardware": None, "plan": None, "install-probe": None, "audit": None,
    "selection": None, "selected-tools": "tool_provisioning", "projection": None,
    "acquire": "acquisition_cache_write", "quarantine": "acquisition_cache_write",
    "install": "install_publish", "ownership": "install_publish",
    "preflight": None, "identify": None, "capture": None, "intake": None, "gate": None, "facts": None, "synthesize": None, "resolve": None, "report": None, "guard": None,
    "runtime-prepare": None, "runtime": "launch", "runtime-feedback": None,
    "localize-queue": None, "localize-translate": "localization_write", "localize-build": "localization_write", "localize-close": None,
}
# AUTO-S0 repair (D6): the capability path that governs each entry point of the 2026-10-08 pipeline, and the production boundaries that call the entry contract of
# tools/autonomy.py (guarded_entry) immediately before their dispatch with the observers the journal already uses: DownloadsDriver.stage (acquire, quarantine, install),
# the ownership claim, the localization stages (translate, build), the launch (the step before the marker) and the rollback (LaunchRestore.settle, before the first write).
# AUTO-S2a: the baseline bootstrap is not a journal stage (STAGE_ENTRY_POINTS is unchanged); provision_baseline calls the same entry contract with its own capability path.
ENTRY_CAPABILITY = {"acquisition_cache_write": "autopilot", "install_publish": "autopilot", "localization_write": "localization_admission", "launch": "observed_launch",
                    "rollback": "observed_launch", "baseline_provisioning": "fixed_baseline", "tool_provisioning": "selected_tools"}


def require_no_stage_pending(preflight, *, action):
    """Recheck the global S5a obligation independently of launch Restore."""
    try:
        return api.skse_require_no_pending(preflight.game, action=action)
    except api.ModopsError as exc:
        raise Stop(exc.code) from exc


def stage_decision(owned, entry, *, activity=None, run_id=None, receipt=None):
    """(decision, seen). The entry decision of tools/autonomy.py with this run's observers: owner and modlist activity (`activity`, the preflight's by default), the STOP
    controls of the run, and the formal saves read from the baseline (read-only). `seen` holds the Stop an observer raised, so a refusal can keep the code it always had."""
    autonomy = api.toolkit_sibling("autonomy")
    p, seen = owned.p, []

    def observed(call):
        def observe():
            try:
                return call()
            except Stop as exc:
                seen.append(exc)
                raise
        return observe

    def stop():
        try:
            check_stops(p.run, p.launcher_stop)
            return False
        except Stop as exc:
            if exc.code == "STOPPED":
                return True
            raise

    def formal():
        try:
            p._formal_verify(final=False)
            return "UNCHANGED"
        except Stop as exc:
            if exc.code == "FORMAL_SAVE_CHANGED":
                return "CHANGED"
            raise
    capability = STAGE_CAPABILITY.get(owned.j.state["stage"], ENTRY_CAPABILITY[entry]) if getattr(owned, "j", None) is not None else ENTRY_CAPABILITY[entry]
    decision, _ = autonomy.guarded_entry(entry, capability, p.snapshot, lambda: None, activity=observed(activity or p.owner_active),
                                         formal_save=observed(formal), stop=observed(stop), run_id=run_id, receipt=receipt)
    return decision, seen


def stage_refusal(decision, seen):
    """The Stop for a refused entry decision: the Stop an observer raised when there was one, else the code the pipeline already uses for that refusal."""
    if seen:
        return seen[0]
    if decision.kind == "STOPPED":
        return Stop("STOPPED", "STOPPED", 3)
    if decision.kind == "DEFER":
        return Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4)
    if decision.kind == "AUTONOMY_DISABLED":
        return Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details={ENTRY_CAPABILITY.get(decision.entry, "autopilot"): decision.reason})
    if decision.reason == "FORMAL_SAVE_DELTA":
        return Stop("FORMAL_SAVE_CHANGED")
    if decision.reason == "FORMAL_SAVE_UNKNOWN":
        return Stop("FORMAL_SAVE_PROTECTION_FAILED")
    return Stop("AUTOPILOT_COMMAND_INVALID")


def stage_guard(owned, entry, *, activity=None, defer=None):
    """Proceed only on a PROCEED decision; the stage body that follows is the dispatch. `defer` (a callable returning the exception to raise) replaces the DEFER Stop where a
    boundary has its own outcome for owner activity (the localization stages end NOT_ADMITTED)."""
    decision, seen = stage_decision(owned, entry, activity=activity)
    if decision.kind == "PROCEED":
        return decision
    if decision.kind == "DEFER" and defer is not None and not seen:
        raise defer()
    raise stage_refusal(decision, seen)


# AUTO-S2a: toolchain refusals after which something may still lie on disk or an earlier attempt is unresolved: these end the run as a HARD_STOP and are never retried.
# Every other toolchain refusal means the baseline could not be established (nothing, or nothing that remains, was written): the fixed refusal TOOL_MISSING.
BASELINE_HARD_STOPS = frozenset({"TOOLCHAIN_ROLLBACK_RETAINED", "TOOLCHAIN_LOCK_LOST", "TOOLCHAIN_LOCKED",
                               "TOOLCHAIN_WORKDIR_CHANGED", "TOOLCHAIN_OUTPUT_UNDECLARED"})


def _baseline_retained(details):
    return isinstance(details, dict) and (
        "toolchain_retained" in details or details.get("toolchain_code") in BASELINE_HARD_STOPS)


def provision_baseline(owned, *, root=None, activity=None, run_id=None):
    """AUTO-S2a: provision the fixed baseline (config/tool-manifests/baseline.json) into the toolkit's own 7-Zip folder through the existing pinned bootstrap, or confirm it.

    This is the only production route that creates baseline bytes, and it is its own gated capability: tools/autonomy.py `baseline_provisioning` under the code path
    `fixed_baseline`. The entry contract is checked before the first write, again before
    the child, and before cleanup. An initial refusal writes nothing. A later refusal
    retains setup and the lock. Safety facts and STOPPED keep their original exception;
    every other guard refusal becomes HARD_STOP with its original code in details.
    No rollback runs during that refusal. A clean existing baseline is verified read-only.
    Returns the provisioning record for a later BASELINE_READY receipt."""
    manifest = baseline_manifest()
    toolchain = toolchain_module()
    try:
        return toolchain.provision_baseline(api, manifest, root, run_id=run_id or Path(owned.p.run).name, guard_stop_type=Stop,
                                            before_mutation=lambda: stage_guard(owned, "baseline_provisioning", activity=activity))
    except Stop as exc:
        if _baseline_retained(exc.details) and exc.code not in SAFETY_FACTS and exc.code != "STOPPED":
            raise Stop("HARD_STOP", details=dict(exc.details, toolchain_guard_code=exc.code)) from exc
        raise
    except toolchain.ToolchainError as exc:
        code = "HARD_STOP" if exc.code in BASELINE_HARD_STOPS else "TOOL_MISSING"
        raise Stop(code, code, TERMINAL_EXITS[code],
                   details={"toolchain_code": exc.code, "toolchain_record": exc.record}) from exc


TERMINAL_EXITS = {"HARD_STOP": 1, "FAIL": 1, "ROLLBACK_FAILED": 5, "DEFER": 4, "RATE_LIMITED": 4,
                  "TRIAL_INSTALLED_AUDITED": 0, **dict.fromkeys(("TRIAL_INSTALLED_AUDIT_INCOMPLETE", "AUDIT_FINDINGS",
                  "NOTHING_ELIGIBLE", "OVER_BUDGET", "PINS_CONTRADICT", "PIN_INVALID", "ROUTE_WOULD_FETCH",
                  "TOOL_MISSING", "STOPPED", "CAP_REACHED", "AUTONOMY_DISABLED", "TRIAL_CODE_SIGNALS_ONLY",
                  "NEEDS_OWNER_ACTION", "NOT_QUALIFIED", "UNKNOWN"), 3)}


def _quarantine_document(artifacts, doc):
    """Validate immutable copy evidence separately from its disposable payload."""
    syn = api.toolkit_sibling("autonomy_synth")
    syn.obj(doc, ("schema", "candidate", "archive", "marker", "sha256", "md5", "size"))
    if (doc["schema"] != "modops.autopilot-quarantine.v1"
            or not isinstance(doc["candidate"], str)
            or not re.fullmatch(r"nexus\.[1-9][0-9]{0,9}\.[1-9][0-9]{0,9}|owner\.[0-9a-f]{16}", doc["candidate"])
            or not re.fullmatch(r"[0-9a-f]{64}", doc["sha256"])
            or not re.fullmatch(r"[0-9a-f]{32}", doc["md5"])
            or type(doc["size"]) is not int or doc["size"] < 0):
        raise ValueError("quarantine identity")
    supply = api.toolkit_sibling("autonomy_supply")
    parts = api.ni_member(doc["archive"], "quarantine")
    parent = f"q/{doc['sha256']}"
    if (len(parts) != 3 or "/".join(parts[:2]) != parent
            or doc["marker"] != parent + "/" + supply.MARKER
            or artifacts.read(doc["marker"]) != b"modops autopilot quarantine\n"):
        raise ValueError("quarantine path")
    return doc


def internal_outcome(artifacts, stage, evidence_rel, run_schema=None):
    """Closed read-back table for internal evidence, not classifier EXCLUDABLE.

    Quarantine success binds the current disposable copy; later threat deletion
    is not drift of a listed immutable artifact. Reports have no success row yet.
    """
    if stage not in INTERNAL_CODES:
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED")
    raw = artifacts.read(evidence_rel)
    doc = _decode(raw)
    syn = api.toolkit_sibling("autonomy_synth")
    def requirements(value, mid):
        if value not in ("unknown", "incomplete"):
            syn.obj(value, ("mod_id", "required_mod_ids", "external"))
            syn.integer(value["mod_id"], 1, 2**31 - 1)
            syn.sequence(value["required_mod_ids"], lambda v: syn.integer(v, 1, 2**31 - 1), 5000)
            syn.boolean(value["external"])
            if value["mod_id"] != mid:
                raise ValueError("requirements identity")
    try:
        if stage == "ownership":
            doc = OwnedSession.read_ownership(artifacts, evidence_rel, run_schema)
        elif stage == "preflight":
            doc = PreflightEvidence.read(artifacts, evidence_rel, run_schema)
        elif stage == "selection":
            syn.obj(doc, ("request", "proposal"))
            prefix = evidence_rel.rsplit("/", 1)[0] + "/"
            if any(not isinstance(rel, str) or not rel.startswith(prefix)
                   or artifacts.record(rel)["stage"] != stage for rel in doc.values()):
                raise ValueError("selection evidence references")
            tc = toolchain_module()
            try:
                tc.validate_selected_requirements(api, _decode(artifacts.read(doc["request"])),
                                                   _decode(artifacts.read(doc["proposal"])))
            except tc.ToolchainError:
                raise ValueError("selection proposal") from None
        elif stage in ("selected-tools", "projection"):
            syn.obj(doc, ("schema", "root", "sha256", "file_sha256", "run_id", "trial_id", "parent_identity")
                    if stage == "selected-tools" else ("plan", "seal_sha256", "binding"))
            seal = getattr(artifacts, "current_seal", None)
            if seal is None:
                raise Stop("PLAN_SEAL_REQUIRED")
            sealed = seal.require_current_seal(stage)
            if stage == "selected-tools":
                if evidence_rel != seal.binding_rel:
                    raise ValueError("selected-tool binding reference")
            else:
                plans = [r["path"] for r in artifacts.files if r["stage"] == "projection" and r["path"].endswith("/plan.json")]
                hardware = [r["path"] for r in artifacts.files if r["stage"] == "hardware" and r["path"].rsplit("/", 1)[-1] == "hardware.json"]
                if (plans != [doc["plan"]] or len(hardware) != 1 or doc["binding"] != seal.binding_rel
                        or doc["seal_sha256"] != seal.sha256):
                    raise ValueError("projection binding")
                plan_raw = artifacts.read(doc["plan"])
                plan = _decode(plan_raw)
                prefix = doc["plan"].rsplit("/", 1)[0]
                args = api.argparse.Namespace(**{key: str(artifacts.path(prefix + "/" + name + ".json"))
                    for key, name in (("candidates", "catalogue"), ("request", "request"), ("facts", "facts"))},
                    hardware=str(artifacts.path(hardware[0])), sources=str(artifacts.path(prefix + "/sources/anchor").parent))
                catalogue_raw = artifacts.read(prefix + "/catalogue.json")
                catalogue, binding = api.plan_input(args.candidates, "candidates", allow_null=True, data=catalogue_raw)
                context, _ = api.automated_plan_context(args, catalogue_raw, catalogue, binding)
                request = _decode(_read_created(seal.root / "request.json", COMMAND_LIMIT))
                inputs = seal.parent_document["inputs"]
                expected = api.project_selected_plan(request, sealed, *context, plan["seal"]["target_summary"], Path(inputs["target"]))
                if plan.get("install_order") != expected["install_order"] or plan.get("selected") != expected["selected"]:
                    seal.invalidate()
                    raise Stop("AUTOPILOT_SELECTION_CHANGED")
                if api.plan_json_bytes(expected) != plan_raw or sealed["trial_id"] != api.sealed_trial_id(inputs["trial"]):
                    seal.invalidate()
                    raise Stop("PLAN_SEAL_PROJECTION_MISMATCH")
        elif stage in ("identify", "intake"):
            allowed = IDENTIFY_CODES if stage == "identify" else INTAKE_CODES
            if not isinstance(doc, list) or len(doc) > MAX_ARCHIVES:
                raise ValueError("archive rows")
            seen = set()
            for row in doc:
                if (not isinstance(row, dict) or row.get("status") not in allowed
                        or not isinstance(row.get("file"), str) or len(api.ni_member(row["file"], "archive")) != 1
                        or not re.fullmatch(r"[0-9a-f]{64}", row.get("sha256", ""))
                        or not re.fullmatch(r"[0-9a-f]{32}", row.get("md5", ""))
                        or type(row.get("size")) is not int or row["size"] < 0):
                    raise ValueError("archive identity")
                key = api.name_key(row["file"])
                if key in seen:
                    raise ValueError("duplicate archive name")
                seen.add(key)
                if row["status"] == "IDENTIFIED":
                    if any(canonical_id(row.get(k)) is None for k in ("mod_id", "file_id")):
                        raise ValueError("Nexus identity")
                    if stage == "intake":
                        syn.intake(row["intake"])
                        if row["intake"]["id"] != f"nexus.{row['mod_id']}.{row['file_id']}":
                            raise ValueError("intake identity")
                        requirements(row["requirements"], row["mod_id"])
                elif row["status"] == "OWNER_SUPPLIED":
                    # intake rows only (identify rows cannot carry the code): identity is the SHA256, nothing from Nexus
                    if any(k in row for k in ("mod_id", "file_id")) or row.get("requirements") != "unknown":
                        raise ValueError("owner-supplied identity")
                    syn.intake(row["intake"])
                    src = row["intake"]["source"]
                    if (src["community"] != OWNER_COMMUNITY or src["sha256"] != row["sha256"] or src["file_name"] != row["file"]
                            or row["intake"]["id"] != "owner." + row["sha256"][:16]):
                        raise ValueError("owner-supplied intake identity")
                    given = syn.obj(row["owner_source"], ("state", "value"))
                    syn.enum(given["state"], syn.OWNER_SOURCES)
                    if (given["state"] == "SOURCE_UNVERIFIED") != (given["value"] is None) or (
                            given["state"] == "META_URL") != (src["page_url"] == given["value"]):
                        raise ValueError("owner source")
        elif stage == "capture":
            if isinstance(doc, dict) and set(doc) == {"mod_id", "status"}:
                if canonical_id(doc["mod_id"]) is None or doc["status"] != "CAPTURE_INVALID":
                    raise ValueError("capture exclusion")
            elif (not isinstance(doc, dict) or set(doc) != {"mod", "files", "requirements"}
                    or not isinstance(doc["mod"], dict) or "requirements" in doc["mod"]
                    or not isinstance(doc["files"], dict) or not isinstance(doc["files"].get("files"), list)
                    or any(not isinstance(f, dict) or canonical_id(f.get("fileId")) is None for f in doc["files"]["files"])):
                raise ValueError("capture shape")
            else:
                mid = canonical_id(doc["mod"].get("modId"))
                if mid is None or doc["files"].get("mod_id") != mid:
                    raise ValueError("capture identity")
                requirements(doc["requirements"], mid)
        elif stage == "gate":
            syn.gate_input(doc)
            if "LOOKUP_FAILED" in doc["reasons"]:
                raise Stop("LOOKUP_FAILED", "DEFER", 4)
            if doc["verdict"] == "IDENTIFIED_AWAITING_REBIND" and doc["reasons"] != ["IDENTIFIED_AWAITING_REBIND"]:
                raise ValueError("rebind reason")
            if doc["verdict"] == "EXCLUDE":
                deleted = doc["facts"].get("scan", {}).get("deleted") is True
                reasons = set(doc["reasons"])
                if (not reasons or reasons - GATE_EXCLUSIONS - ({"ARCHIVE_CHANGED"} if deleted else set())
                        or "THREAT" in reasons and not deleted):
                    raise ValueError("gate exclusion")
            elif doc["verdict"] not in ("PASS", "IDENTIFIED_AWAITING_REBIND"):
                raise ValueError("gate verdict")
        elif stage == "facts":
            syn.archive_input(doc)
            if {"ARCHIVE_CHANGED", "INTERNAL_ERROR"} & set(doc["reasons"]):
                raise ValueError("facts failure")
        elif stage == "synthesize":
            syn.validate_structure(doc)
        elif stage == "quarantine":
            _quarantine_document(artifacts, doc)
            supply = api.toolkit_sibling("autonomy_supply")
            path = supply.quarantine(artifacts.path(doc["archive"]))
            if hash_download(path, min(supply.MAX_ARCHIVE, artifacts.caps["download_bytes"]), artifacts.check) != {
                    k: doc[k] for k in ("sha256", "md5", "size")}:
                raise Stop("ARCHIVE_CHANGED")
        elif stage == "resolve":
            syn.obj(doc, ("selected", "void_pins", "resource_totals", "over_budget", "ledger"))
            for key in ("selected", "void_pins"):
                if (not isinstance(doc[key], list) or any(not isinstance(v, str) for v in doc[key])
                        or doc[key] != sorted(set(doc[key])) or len(doc[key]) > MAX_ARCHIVES):
                    raise ValueError("resolution IDs")
            if (not isinstance(doc["resource_totals"], dict) or set(doc["resource_totals"]) != set(api.NEW_PLAN_BUDGETS)
                    or any(type(v) is not int or v < 0 for v in doc["resource_totals"].values())
                    or not isinstance(doc["over_budget"], list)):
                raise ValueError("resolution totals")
            for row in doc["over_budget"]:
                syn.obj(row, ("key", "total", "budget"))
                if (row["key"] not in api.NEW_PLAN_BUDGETS or type(row["total"]) is not int
                        or row["total"] != doc["resource_totals"][row["key"]] or type(row["budget"]) is not int
                        or not 0 <= row["budget"] < row["total"]):
                    raise ValueError("resolution budget")
            ledger = doc["ledger"]
            syn.obj(ledger, ("sha256", "inputs_sha256", "snapshots", "entries"))
            if (not isinstance(ledger["entries"], list) or not isinstance(ledger["snapshots"], list)
                    or len(ledger["entries"]) > artifacts.counters["exclusions"]
                    or not re.fullmatch(r"[0-9a-f]{64}", ledger["inputs_sha256"])):
                raise ValueError("resolution ledger")
            body = {"schema": api.toolkit_sibling("autonomy").LEDGER_SCHEMA,
                    "inputs_sha256": ledger["inputs_sha256"], "entries": ledger["entries"]}
            if digest(canonical(body)) != ledger["sha256"]:
                raise ValueError("resolution digest")
            if ledger["entries"]:
                if _decode(artifacts.read(ledger["snapshots"][-1])) != dict(body, self_sha256=ledger["sha256"]):
                    raise ValueError("resolution snapshot")
            elif ledger["snapshots"]:
                raise ValueError("empty ledger")
            if not doc["selected"]:
                raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3, details=doc)
            if doc["over_budget"]:
                raise Stop("OVER_BUDGET", "OVER_BUDGET", 3, details=doc)
        elif stage == "runtime-prepare":  # S5a-4b: the observed-launch stages, each with a closed evidence document
            runtime_prepared_check(artifacts, doc, evidence_rel)
        elif stage == "runtime":
            runtime_outcome_check(artifacts, doc, evidence_rel)
        elif stage == "runtime-feedback":
            merged = runtime_feedback_check(artifacts, doc, evidence_rel)  # raises the Stop of every merged row but the one terminal below
        elif stage in LOCALIZE_STAGES:
            localize_terminal = localize_evidence_check(artifacts, stage, doc, evidence_rel)
    except (ValueError, TypeError, KeyError, IndexError, api.ModopsError):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
    autonomy = api.toolkit_sibling("autonomy")
    code = INTERNAL_CODES[stage]
    if stage == "localize-close":  # the close row carries the audit's terminal: the run ends exactly as it would have without localization
        verdict = autonomy.classify(autonomy.Outcome(stage, TERMINAL_EXITS[localize_terminal], localize_terminal, (), frozenset()))
        return {"stage": stage, "exit": TERMINAL_EXITS[localize_terminal], "code": localize_terminal, "terminal": localize_terminal, "report_sha256": digest(raw),
                "classification": {"kind": verdict.kind, "reason": verdict.reason}, "document": doc}
    if stage == "runtime-feedback":  # the one terminal that is not a failure: the observation stayed clean (exit 3, never a PASS)
        verdict = autonomy.classify(autonomy.Outcome(stage, 3, merged["code"], (), frozenset()))
        return {"stage": stage, "exit": 3, "code": merged["code"], "terminal": merged["terminal"], "report_sha256": digest(raw),
                "classification": {"kind": verdict.kind, "reason": verdict.reason}, "document": doc}
    verdict = autonomy.classify(autonomy.Outcome(stage, 0, code, (), frozenset()))
    if verdict.kind != "PASS":
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED")
    return {"stage": stage, "exit": 0, "code": code, "terminal": None, "report_sha256": digest(raw),
            "classification": {"kind": verdict.kind, "reason": verdict.reason}, "document": doc}


# The moments a formal-save observation is recorded; before_launch and launch (S5a-4b) are always the final, STOP-free verify.
PROTECT_WHEN = ("before_mutation", "completion", "before_launch", "launch")
LAUNCH_PROTECT_WHEN = ("before_launch", "launch")


class RunJournal:
    """Durable single-writer lifecycle kernel, NOT production preflight or a CLI.

    The caller must supply preflight/ownership and per-stage protection checks.
    This class cannot acquire MO2 ownership or authorize mutation. inspect() is
    read-only: no resume/retry dispatch is implemented. An interrupted active
    intent is retained verbatim. R5 forbids its replay, including install.
    """
    @staticmethod
    def bindings(snapshot, policy, inputs):
        try:
            policy = api.toolkit_sibling("autonomy_synth").bound(policy)
            api.toolkit_sibling("autonomy")._validate_policy(policy[1])
        except (ValueError, TypeError, KeyError):
            raise Stop("AUTOPILOT_POLICY_MISMATCH") from None
        if (not isinstance(snapshot, dict) or snapshot.get("policy_sha256") != digest(policy[0])
                or not isinstance(snapshot.get("consent_sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", snapshot["consent_sha256"])):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        paths = snapshot.get("code_paths")
        if not isinstance(paths, dict) or any(not isinstance(v, dict) for v in paths.values()):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        disabled = {k: snapshot.get("code_paths", {}).get(k, {}).get("reason", "MISSING")
                    for k in ("autopilot", "automated_review", "network_capture")
                    if snapshot.get("code_paths", {}).get(k, {}).get("honoured") is not True}
        if disabled:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details=disabled)
        if (not isinstance(inputs, dict) or set(inputs) != {"downloads", "target", "trial", "runtime"}
                or not all(isinstance(v, str) and v for v in inputs.values())
                or not api.NI_LABEL.fullmatch(inputs["trial"]) or api.NEW_PLAN_RESERVED.fullmatch(inputs["trial"])
                or not re.fullmatch(api.toolkit_sibling("autonomy_synth").RUNTIME, inputs["runtime"])
                or any(not Path(inputs[k]).is_absolute() for k in ("downloads", "target"))):
            raise Stop("AUTOPILOT_INPUT_INVALID")
        if policy_caps(policy)["attempts"] < 2:
            raise Stop("POLICY_ATTEMPTS_TOO_LOW", "CAP_REACHED", 3)
        return policy

    @classmethod
    def create(cls, root, snapshot, policy, inputs, *, preflight, check, ownership=None, finalization=False, reporting=False,
               series_spent=None, runtime_request=None):
        # No policy/consent writer, and no production default for either guard.
        if not callable(preflight) or not callable(check):
            raise Stop("AUTOPILOT_GUARD_MISSING")
        policy = cls.bindings(snapshot, policy, inputs)
        if runtime_request is not None:  # S5a-0b: run schema v3 = an observed-launch request, never a series member, only when honoured
            if (not isinstance(runtime_request, dict) or set(runtime_request) != {"observed_launch"}
                    or runtime_request["observed_launch"] is not True):
                raise Stop("AUTOPILOT_INPUT_INVALID")
            if series_spent is not None:
                raise Stop("AUTOPILOT_ARGS_CONFLICT")
            state = snapshot.get("code_paths", {}).get("observed_launch", {})
            if state.get("honoured") is not True:
                raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details={"observed_launch": state.get("reason", "MISSING")})
        preflight()
        check()
        root = Path(os.path.abspath(root))
        plain_chain(root.parent)
        api.ni_named_roots([("run", root.resolve())])
        if ownership is not None:
            if (not isinstance(ownership, RunOwnership) or ownership.root != root.resolve()
                    or ownership.p.inputs != inputs or ownership.p.policy != policy
                    or ownership.p.snapshot != snapshot
                    or declared_request(ownership.p) != runtime_request):
                raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
            ownership.fresh()
        elif api.ni_lookup(root) != "absent":
            plain_chain(root)
            if any(root.iterdir()):
                raise Stop("AUTOPILOT_RUN_NOT_EMPTY")
        caps = policy_caps(policy, series_spent)
        for key in SUMMARY_COUNTERS:
            if caps[key] <= 0:
                raise cap_reached(key, 0)
        # run.json uses a reusable pair of bounded metadata slots (old + temp).
        # Reservation precedes even marker creation and survives every rewrite.
        if (type(finalization) is not bool or finalization and ownership is None
                or type(reporting) is not bool or reporting and not finalization):
            raise Stop("AUTOPILOT_GUARD_MISSING")
        reservation = RunClosure.reservation(reporting) if finalization else None
        reserve = (2 * RUN_LIMIT + len(RUN_MARKER_BYTES) + (len(ownership.raw) if ownership is not None else 0)
                   + (reservation["bytes"] if reservation else 0))
        if reserve > caps["disk_bytes"]:
            raise cap_reached("disk_bytes", caps["disk_bytes"])
        self = cls()
        self.root, self.caps, self._check = root.resolve(), copy.deepcopy(caps), check
        self._head, self._broken, self._deadline = None, False, None
        self.guard = None  # S5a-4b: the PostLaunchGuard while post-launch guard mode is on (ASTRA-7)
        self.localize_follows = False  # G4a: the driver sets it when the localization stages may follow the audit row
        self._ownership = ownership
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self.state = {"schema": RUN_SCHEMA, "policy_sha256": snapshot["policy_sha256"],
                      "consent_sha256": snapshot["consent_sha256"], "inputs": copy.deepcopy(inputs),
                      "started": now, "captured_on": now[:10], "stage": None, "attempt": 0,
                      "counters": dict.fromkeys(COUNTERS, 0), "ledger": None, "files": [],
                      "active": None, "outcomes": [], "terminal": None,
                      "run_owner": ownership.binding() if ownership is not None else None, "protections": [],
                      "finalization": reservation}
        if series_spent is not None:
            self.state.update(schema="modops.autopilot-run.v2", series_spent=copy.deepcopy(series_spent))
        if runtime_request is not None:
            self.state.update(schema=RUN_SCHEMA_V3, runtime_request=copy.deepcopy(runtime_request))
        self.state["counters"]["disk_bytes"] = reserve
        root.mkdir(exist_ok=True)
        plain_chain(root)
        # The marker is also published from a flushed temporary. A crash between
        # marker and run.json is incomplete creation, never an adoptable run.
        if ownership is not None:
            ownership.fresh()
        self._atomic(root / RUN_MARKER, RUN_MARKER_BYTES)
        self.checkpoint()
        self.artifacts = Artifacts(self.root, self.state["files"], self.state["counters"], self.caps,
                                   checkpoint=self.checkpoint, check=self.check, failure_check=self.check_failure_write, series_spent=series_spent)
        return self

    def check_failure_write(self):
        """No cooperative guards: only fatal-result evidence may use this path."""
        if self._broken:
            raise Stop("AUTOPILOT_JOURNAL_UNUSABLE")
        if self._ownership is not None:
            self._ownership.verify()
        if (self._head is None or _read_created(self.root / "run.json", RUN_LIMIT) != self._head
                or _read_created(self.root / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES):
            raise Stop("AUTOPILOT_RUN_CHANGED")
        self._validate(_decode(self._head), self.caps)

    def check(self):
        if self.guard is not None:  # post-launch guard mode: only ownership and journal integrity raise; STOP, owner activity and the deadline are facts
            self.guard.verify()
            return
        if self._ownership is not None:
            self._ownership.verify()
        self._check()
        if self._deadline is not None and time.monotonic() > self._deadline:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3,
                       details={"bound": "stage_wall_seconds", "limit": self.caps["stage_wall_seconds"]})

    def _atomic(self, path, raw):
        if self._ownership is not None:
            self._ownership.verify()
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".run-write-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            plain_chain(self.root)
            if self._ownership is not None:
                self._ownership.verify()
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def checkpoint(self):
        if self._broken:
            raise Stop("AUTOPILOT_JOURNAL_UNUSABLE")
        try:
            if self._ownership is not None:
                self._ownership.verify()
            plain_chain(self.root)
            if _read_created(self.root / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES:
                raise Stop("AUTOPILOT_RUN_INVALID")
            path = self.root / "run.json"
            if self._head is None:
                if api.ni_lookup(path) != "absent":
                    raise Stop("AUTOPILOT_RUN_CHANGED")
            elif _read_created(path, RUN_LIMIT) != self._head:
                raise Stop("AUTOPILOT_RUN_CHANGED")
            self.state["attempt"] = self.state["counters"]["attempts"]
            body = {k: v for k, v in self.state.items() if k != "self_sha256"}
            doc = dict(body, self_sha256=digest(canonical(body)))
            raw = canonical(doc)
            if len(raw) > RUN_LIMIT:
                raise cap_reached("run_bytes", RUN_LIMIT)
            self._validate(doc, self.caps)
            if self._head is not None:
                previous = _decode(self._head)
                fixed = ("schema", "policy_sha256", "consent_sha256", "inputs", "started", "captured_on", "run_owner", "finalization")
                if previous["schema"] == "modops.autopilot-run.v2":
                    fixed += ("series_spent",)
                if previous["schema"] == RUN_SCHEMA_V3:
                    fixed += ("runtime_request",)
                count = len(previous["outcomes"])
                advanced = len(doc["outcomes"]) - count
                if (any(doc[k] != previous[k] for k in fixed)
                        or any(doc["counters"][k] < previous["counters"][k] for k in COUNTERS)
                        or doc["files"][:len(previous["files"])] != previous["files"]
                        or doc["protections"][:len(previous["protections"])] != previous["protections"]
                        or doc["outcomes"][:count] != previous["outcomes"] or advanced not in (0, 1)
                        or previous["terminal"] is not None and doc != previous
                        or advanced and (previous["active"] is None or doc["active"] is not None
                                         or doc["outcomes"][-1]["stage"] != previous["active"]["stage"])
                        or not advanced and previous["active"] is not None and doc["active"] != previous["active"]):
                    raise Stop("AUTOPILOT_RUN_CHANGED")
            self._atomic(path, raw)
            self._head = raw
            self.state["self_sha256"] = doc["self_sha256"]
        except BaseException:
            # Never continue with in-memory counters/intent ahead of durable state.
            self._broken = True
            raise

    @staticmethod
    def _validate(doc, caps):
        autonomy = api.toolkit_sibling("autonomy")
        try:
            autonomy._object(doc, ("schema", "policy_sha256", "consent_sha256", "inputs", "started", "captured_on",
                             "stage", "attempt", "counters", "ledger", "files", "active", "outcomes", "terminal", "self_sha256",
                             "run_owner", "protections", "finalization") +
                             (("series_spent",) if doc.get("schema") == "modops.autopilot-run.v2" else ())
                             + (("runtime_request",) if doc.get("schema") == RUN_SCHEMA_V3 else ()), "run")
            if doc["schema"] == "modops.autopilot-run.v2" and not valid_series_spent(doc["series_spent"]):
                raise ValueError("series spent")
            if doc["schema"] == RUN_SCHEMA_V3 and (not isinstance(doc["runtime_request"], dict) or set(doc["runtime_request"]) != {"observed_launch"}
                                                     or doc["runtime_request"]["observed_launch"] is not True):
                raise ValueError("runtime request")
            body = {k: v for k, v in doc.items() if k != "self_sha256"}
            if (doc["schema"] not in (RUN_SCHEMA, "modops.autopilot-run.v2", RUN_SCHEMA_V3) or doc["self_sha256"] != digest(canonical(body))
                    or not all(autonomy._hex(doc[k]) for k in ("policy_sha256", "consent_sha256"))
                    or datetime.datetime.fromisoformat(doc["started"]).utcoffset() != datetime.timedelta(0)
                    or datetime.date.fromisoformat(doc["captured_on"]).isoformat() != doc["started"][:10]
                    or doc["stage"] is not None and doc["stage"] not in RUN_STAGES):
                raise ValueError("run binding")
            autonomy._object(doc["inputs"], ("downloads", "target", "trial", "runtime"), "inputs")
            if not all(isinstance(v, str) and v for v in doc["inputs"].values()):
                raise ValueError("inputs")
            autonomy._object(doc["counters"], COUNTERS, "counters")
            if (any(type(v) is not int or not 0 <= v <= caps[k] for k, v in doc["counters"].items())
                    or type(doc["attempt"]) is not int or doc["attempt"] != doc["counters"]["attempts"]
                    or doc["counters"]["disk_bytes"] < 2 * RUN_LIMIT + len(RUN_MARKER_BYTES)):
                raise ValueError("counters")
            if not isinstance(doc["files"], list) or len(doc["files"]) > 20000:
                raise ValueError("files")
            names = set()
            for r in doc["files"]:
                autonomy._object(r, ("path", "sha256", "bytes", "stage"), "file")
                parts = api.ni_member(r["path"], "artifact")
                key = api.ni_key(parts)
                if ("/".join(parts) != r["path"] or key in names or parts[0].casefold() in
                        ("run.json", RUN_MARKER, RunOwnership.NAME, RunClosure.NAME, RunClosure.RELEASE, "report.json", "report.md")
                        or not autonomy._hex(r["sha256"]) or type(r["bytes"]) is not int or r["bytes"] < 0
                        or not isinstance(r["stage"], str) or not r["stage"]):
                    raise ValueError("file binding")
                names.add(key)
            if sum(r["bytes"] for r in doc["files"]) > doc["counters"]["disk_bytes"]:
                raise ValueError("uncharged files")
            records = {r["path"]: r for r in doc["files"]}
            if not isinstance(doc["outcomes"], list) or len(doc["outcomes"]) > 10000:
                raise ValueError("outcomes")
            for seq, row in enumerate(doc["outcomes"], 1):
                autonomy._object(row, ("sequence", "stage", "attempt", "exit", "code", "report_sha256", "terminal",
                                      "classification", "evidence") + (("details",) if "details" in row else ()), "outcome")
                if "details" in row and _cap_fields(row["code"], row["details"]) != {"details": row["details"]}:
                    raise ValueError("cap details")
                if (type(row["sequence"]) is not int or row["sequence"] != seq or row["stage"] not in RUN_STAGES
                        or type(row["attempt"]) is not int or not 0 <= row["attempt"] <= doc["attempt"]
                        or type(row["exit"]) is not int or row["exit"] not in (0, 1, 2, 3, 4, 5)
                        or not autonomy._match(r"[A-Z][A-Z0-9_]{0,63}", row["code"])
                        or row["terminal"] is not None and TERMINAL_EXITS.get(row["terminal"]) != row["exit"]
                           and not (row["terminal"] == "DEFER" and row["exit"] == 1 and row["code"] in
                                    ("TOOLS_RUNNING", "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"))
                        or row["report_sha256"] is not None and not autonomy._hex(row["report_sha256"])
                        or row["stage"] == "guard" and (row["terminal"] is None or row["evidence"] is not None or row["report_sha256"] is not None)
                        or row["evidence"] is not None and row["evidence"] not in records):
                    raise ValueError("outcome binding")
                autonomy._object(row["classification"], ("kind", "reason"), "classification")
                if (row["classification"]["kind"] not in ("PASS", "FAIL", "DEFER", "HARD_STOP")
                        or not isinstance(row["classification"]["reason"], str)):
                    raise ValueError("classification")
                if row["stage"] in ("preflight", "ownership") and row["terminal"] is None and (
                        row["exit"] != 0 or row["code"] != INTERNAL_CODES[row["stage"]] or row["classification"]["kind"] != "PASS"
                        or not isinstance(row["evidence"], str) or not row["evidence"].startswith(f"stages/{seq:05d}-{row['stage']}/")
                        or row["report_sha256"] != records[row["evidence"]]["sha256"]):
                    raise ValueError("preflight/ownership outcome")
                if row["stage"] == "ownership" and row["terminal"] is None and (
                        doc["run_owner"] is None or doc["outcomes"][0]["stage"] != "preflight"
                        or doc["outcomes"][0]["terminal"] is not None
                        # current runs claim the target after the projection; a historical (pre-S6a) run
                        # claimed it second, which stays valid read-only and carries no seal or authority
                        or seq != 2 and not any(previous["stage"] == "projection" and previous["terminal"] is None
                                                for previous in doc["outcomes"][:seq - 1])):
                    raise ValueError("ownership bootstrap")
            active = doc["active"]
            if active is not None:
                autonomy._object(active, ("sequence", "stage", "attempt", "prefix", "inputs"), "active")
                if (type(active["sequence"]) is not int or active["sequence"] != len(doc["outcomes"]) + 1
                        or active["stage"] != doc["stage"] or active["stage"] not in RUN_STAGES
                        or type(active["attempt"]) is not int or not 0 <= active["attempt"] <= doc["attempt"]
                        or active["prefix"] != f"stages/{active['sequence']:05d}-{active['stage']}"
                        or not isinstance(active["inputs"], list) or active["stage"] == "guard" and active["inputs"]
                        or any(not isinstance(r, dict) or r != records.get(r.get("path")) for r in active["inputs"])):
                    raise ValueError("active intent")
            owner = doc["run_owner"]
            if owner is not None:
                autonomy._object(owner, ("path", "sha256", "bytes", "identity", "root_identity"), "run owner")
                if (owner["path"] != RunOwnership.NAME or not autonomy._hex(owner["sha256"])
                        or type(owner["bytes"]) is not int or not 1 <= owner["bytes"] <= 65536
                        or doc["counters"]["disk_bytes"] < 2 * RUN_LIMIT + len(RUN_MARKER_BYTES) + owner["bytes"]
                        or any(not isinstance(owner[k], list) or len(owner[k]) != 2
                               or any(type(v) is not int or v < 0 for v in owner[k]) for k in ("identity", "root_identity"))):
                    raise ValueError("run owner binding")
            if doc["finalization"] is not None and (doc["finalization"] not in (RunClosure.reservation(False), RunClosure.reservation(True)) or owner is None
                    or doc["counters"]["disk_bytes"] < 2 * RUN_LIMIT + len(RUN_MARKER_BYTES) + owner["bytes"] + doc["finalization"]["bytes"]):
                raise ValueError("finalization reservation")
            protections = doc["protections"]
            if not isinstance(protections, list) or len(protections) > 2048:
                raise ValueError("protection log")
            previous_intent = 0
            for seq, row in enumerate(protections, 1):
                autonomy._object(row, ("sequence", "intent", "stage", "when", "preflight", "status", "baseline_sha256", "files"), "protection")
                intent = row["intent"]
                intents = [*doc["outcomes"], *([active] if active else [])]
                if (row["sequence"] != seq or type(row["sequence"]) is not int or type(intent) is not int
                        or not previous_intent <= intent <= len(intents) or intent < 1
                        or row["stage"] != intents[intent - 1]["stage"]
                        or row["when"] not in PROTECT_WHEN
                        or row["preflight"] not in records
                        or type(row["files"]) is not int or not 0 <= row["files"] <= 200000
                        or not (row["status"] == "NOT_CONFIGURED" and row["baseline_sha256"] is None and row["files"] == 0
                                or row["status"] in ("PASS", "CHANGED", "UNVERIFIED") and
                                (autonomy._hex(row["baseline_sha256"]) or row["status"] != "PASS" and row["baseline_sha256"] is None))):
                    raise ValueError("protection binding")
                previous_intent = intent
            if any(r["terminal"] is not None for r in doc["outcomes"][:-1]):
                raise ValueError("progress after terminal")
            if doc["outcomes"] and doc["outcomes"][-1]["terminal"] != doc["terminal"]:
                raise ValueError("lost terminal")
            if doc["terminal"] is not None:
                if (active is not None or not doc["outcomes"] or doc["outcomes"][-1]["terminal"] != doc["terminal"]
                        or doc["terminal"] not in TERMINAL_EXITS):
                    raise ValueError("terminal")
            ledger = doc["ledger"]
            if ledger is not None:
                autonomy._object(ledger, ("sha256", "inputs_sha256", "resolution"), "ledger")
                if (not all(autonomy._hex(ledger[k]) for k in ("sha256", "inputs_sha256"))
                        or ledger["resolution"] not in records):
                    raise ValueError("ledger binding")
        except (ValueError, TypeError, KeyError, AttributeError, api.ModopsError):
            raise Stop("AUTOPILOT_RUN_INVALID") from None

    @classmethod
    def inspect(cls, root, snapshot, policy, inputs):
        """Validate durable state and every listed byte, without claiming a resume."""
        policy = cls.bindings(snapshot, policy, inputs)
        root = Path(os.path.abspath(root))
        plain_chain(root)
        root = root.resolve()
        try:
            if _read_created(root / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES:
                raise Stop("AUTOPILOT_RUN_INVALID")
            doc = _decode(_read_created(root / "run.json", RUN_LIMIT))
        except OSError:
            raise Stop("AUTOPILOT_RUN_INVALID") from None
        caps = document_caps(policy, doc)
        cls._validate(doc, caps)
        if any(doc[k] != snapshot[k] for k in ("policy_sha256", "consent_sha256")) or doc["inputs"] != inputs:
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        def no_write():
            raise Stop("AUTOPILOT_INSPECTION_ONLY")
        store = Artifacts(root, doc["files"], doc["counters"], caps, checkpoint=no_write, check=lambda: None,
                          series_spent=doc.get("series_spent"))
        for record in doc["files"]:
            store.read(record["path"])
        for row in doc["outcomes"]:
            if row["stage"] == "preflight" and row["terminal"] is None:
                observed = PreflightEvidence.read(store, row["evidence"], doc["schema"])
                if (row["code"] != "PREFLIGHT_COMPLETE" or row["exit"] != 0
                        or row["report_sha256"] != digest(store.read(row["evidence"]))
                        or any(observed[k] != doc[k] for k in ("inputs", "policy_sha256", "consent_sha256"))):
                    raise Stop("AUTOPILOT_INPUTS_CHANGED")
            elif row["stage"] == "preflight":
                # A Table P refusal binds its refusal document as its evidence (S5a-0b); other failed preflight rows keep theirs unchanged.
                refusal_rel = f"stages/{row['sequence']:05d}-preflight/{RUNTIME_REFUSAL_NAME}"
                if row["evidence"] == refusal_rel or row["code"] in RUNTIME_REFUSAL_CODES:
                    try:
                        if row["evidence"] != refusal_rel:
                            raise ValueError("runtime refusal evidence")
                        runtime_refusal_check(_decode(store.read(refusal_rel)), row)
                    except ValueError:
                        raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
        for row in doc["outcomes"]:
            if row["stage"] == "ownership" and row["terminal"] is None:
                owned = OwnedSession.read_ownership(store, row["evidence"], doc["schema"])
                if (row["code"] != "OWNERSHIP_COMPLETE" or row["exit"] != 0
                        or row["report_sha256"] != digest(store.read(row["evidence"]))
                        or owned["run_owner"] != doc["run_owner"] or owned["preflight"] != doc["outcomes"][0]["evidence"]
                        # a seal-bearing (v2) claim follows a projection; a historical (v1) one is the second outcome and has no seal
                        or (owned["schema"] == OwnedSession.SCHEMA_V1) != (row["sequence"] == 2)
                        or owned["schema"] == OwnedSession.SCHEMA and not any(
                            earlier["stage"] == "projection" and earlier["terminal"] is None for earlier in doc["outcomes"][:row["sequence"] - 1])):
                    raise Stop("AUTOPILOT_INPUTS_CHANGED")
        for row in doc["protections"]:
            preimage = PreflightEvidence.read(store, row["preflight"], doc["schema"])
            formal = preimage["formal"]
            if (row["baseline_sha256"] != formal["baseline_sha256"] or row["files"] != formal["files"]
                    or row["status"] == "NOT_CONFIGURED" and formal["configured"]
                    or row["status"] == "PASS" and not formal["configured"]
                    or any(preimage[k] != doc[k] for k in ("inputs", "policy_sha256", "consent_sha256"))):
                raise Stop("AUTOPILOT_INPUTS_CHANGED")
        if doc["ledger"] is not None:
            value = _decode(store.read(doc["ledger"]["resolution"]))
            ledger = value.get("ledger", {}) if isinstance(value, dict) else {}
            if any(ledger.get(k) != doc["ledger"][k] for k in ("sha256", "inputs_sha256")):
                raise Stop("AUTOPILOT_LEDGER_INVALID")
        if _decode(_read_created(root / "run.json", RUN_LIMIT)) != doc:
            raise Stop("AUTOPILOT_RUN_CHANGED")
        return doc

    def protect(self, preflight, preflight_rel, *, final=False, when=None):
        """Durably record an actual hash observation, including failure after STOP.

        Uses the pre-reserved metadata slots, not an artifact write with a disabled
        STOP check. Never edits baseline bytes, creates authorization, or records a
        mutable FormalSaves.last value as successful proof. No post-terminal append.
        `when` (S5a-4b) names the observed-launch moments, before_launch and launch, which are backed by the final (bounded, STOP-free) verify.
        """
        when = when if when is not None else "completion" if final else "before_mutation"
        if when not in PROTECT_WHEN or when in LAUNCH_PROTECT_WHEN and not final:
            raise Stop("AUTOPILOT_GUARD_MISSING")
        if self.state["terminal"] is not None or self.state["active"] is None or self._broken:
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")
        if len(self.state["protections"]) >= 2048:
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
        observed = PreflightEvidence.read(self.artifacts, preflight_rel, self.state["schema"])
        if (observed != preflight.observed or observed != PreflightEvidence.observation(preflight)
                or any(observed[k] != self.state[k] for k in ("inputs", "policy_sha256", "consent_sha256"))):
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
        formal = observed["formal"]
        error = None
        try:
            value = preflight.completion() if final else preflight.before_mutation()
            self._completion(lambda: value)
        except Exception as exc:
            error = exc
            value = {"status": "CHANGED" if isinstance(exc, Stop) and exc.code == "FORMAL_SAVE_CHANGED" else "UNVERIFIED",
                     "baseline_sha256": formal["baseline_sha256"], "files": formal["files"]}
        if value["baseline_sha256"] != formal["baseline_sha256"] or value["files"] != formal["files"]:
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
        active = self.state["active"]
        self.state["protections"].append(dict(value, sequence=len(self.state["protections"]) + 1,
            intent=active["sequence"], stage=active["stage"], when=when, preflight=preflight_rel))
        self.checkpoint()
        if error is not None:
            raise error
        return copy.deepcopy(value)

    def bind_resolution(self, resolution_rel):
        """Bind a monotonic listed ledger snapshot; never recreate or reset one."""
        value = _decode(self.artifacts.read(resolution_rel))
        try:
            ledger = value["ledger"]
            entries = ledger["entries"]
            autonomy = api.toolkit_sibling("autonomy")
            if (not autonomy._hex(ledger["inputs_sha256"]) or not isinstance(entries, list)
                    or len(entries) > self.state["counters"]["exclusions"]):
                raise ValueError("ledger")
            body = {"schema": autonomy.LEDGER_SCHEMA, "inputs_sha256": ledger["inputs_sha256"], "entries": entries}
            if digest(canonical(body)) != ledger["sha256"]:
                raise ValueError("ledger digest")
            if entries:
                snapshot = _decode(self.artifacts.read(ledger["snapshots"][-1]))
                if snapshot != dict(body, self_sha256=ledger["sha256"]):
                    raise ValueError("ledger snapshot")
            elif ledger["snapshots"]:
                raise ValueError("empty ledger snapshots")
            previous = self.state["ledger"]
            if previous is not None:
                old = _decode(self.artifacts.read(previous["resolution"]))["ledger"]
                if old["inputs_sha256"] != ledger["inputs_sha256"] or entries[:len(old["entries"])] != old["entries"]:
                    raise ValueError("non-monotonic ledger")
        except (ValueError, TypeError, KeyError, IndexError):
            raise Stop("AUTOPILOT_LEDGER_INVALID") from None
        self.state["ledger"] = {"sha256": ledger["sha256"], "inputs_sha256": ledger["inputs_sha256"], "resolution": resolution_rel}
        self.checkpoint()

    def _idle(self):
        if self._broken:
            raise Stop("AUTOPILOT_JOURNAL_UNUSABLE")
        if self.state["terminal"] is not None:
            raise Stop("AUTOPILOT_FINAL")  # every terminal requires a new run
        if self.state["active"] is not None:
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")

    def begin(self, stage, inputs=()):
        self._idle()
        self.check()
        if (stage not in RUN_STAGES or stage not in STAGE_ENTRY_POINTS
                or not isinstance(inputs, (list, tuple)) or len(set(inputs)) != len(inputs)):
            raise Stop("AUTOPILOT_COMMAND_INVALID")
        for rel in inputs:
            self.artifacts.read(rel)
        return self._intent(stage, inputs)

    def _intent(self, stage, inputs):
        seq = len(self.state["outcomes"]) + 1
        prefix = f"stages/{seq:05d}-{stage}"
        self.state["stage"] = stage
        self.state["active"] = {"sequence": seq, "stage": stage, "attempt": self.state["attempt"], "prefix": prefix,
                                "inputs": [copy.deepcopy(self.artifacts.record(rel)) for rel in inputs]}
        self.checkpoint()  # durable intent BEFORE operation or any command dispatch
        return prefix

    def _finish(self, out, evidence):
        active = self.state["active"]
        row = {k: out[k] for k in ("exit", "code", "report_sha256", "terminal", "classification")}
        row.update(_cap_fields(out["code"], out.get("details")))
        row.update(sequence=active["sequence"], stage=active["stage"], attempt=self.state["counters"]["attempts"], evidence=evidence)
        self.state["outcomes"].append(row)
        self.state.update(active=None, terminal=row["terminal"])
        self.checkpoint()  # outcome BEFORE another stage may begin

    def seal(self, exc, *, completion_check=None, input_check=None):
        """Record a boundary refusal without an intent/dispatch for the next product stage."""
        self._idle()
        self._intent("guard", ())  # pre-reserved journal metadata only; bypass the tripped guard
        return self._failure(exc, None, completion_check, input_check)

    @staticmethod
    def _completion(check):
        if check is None:
            return
        try:
            value = check()
            if (not isinstance(value, dict) or set(value) != {"status", "baseline_sha256", "files"}
                    or type(value["files"]) is not int or not 0 <= value["files"] <= 200000
                    or not (value["status"] == "NOT_CONFIGURED" and value["baseline_sha256"] is None and value["files"] == 0
                            or value["status"] == "PASS" and api.toolkit_sibling("autonomy")._hex(value["baseline_sha256"]))):
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
        except Exception as exc:
            if isinstance(exc, Stop) and exc.code in ("FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED"):
                raise
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED") from exc

    def _failure(self, exc, evidence, completion_check, input_check=None):
        rollback_failed = isinstance(exc, Stop) and exc.terminal == "ROLLBACK_FAILED" and exc.exit_code == 5
        try:
            self._completion(completion_check)
        except Stop as protection:
            protection.details = copy.deepcopy(exc.details) if isinstance(exc, Stop) else None
            exc = protection  # completion formal-save facts override earlier observations
        else:
            # Independent input observation cannot turn a proven formal PASS into
            # UNVERIFIED, or replace an existing safety/rollback hard stop or
            # a restore deferral whose retained marker remains authoritative.
            if input_check is not None and not (isinstance(exc, Stop) and
                    (exc.code in SAFETY_FACTS or exc.terminal in ("HARD_STOP", "ROLLBACK_FAILED")
                     or (exc.terminal, exc.code) == RESTORE_DEFER)):
                try:
                    input_check()
                except Exception as changed:
                    exc = changed
        stop = exc if isinstance(exc, Stop) else Stop("AUTOPILOT_STAGE_EXCEPTION", details={"type": type(exc).__name__})
        safety = frozenset({SAFETY_FACTS[stop.code]}) if stop.code in SAFETY_FACTS else frozenset()
        autonomy = api.toolkit_sibling("autonomy")
        detail = stop.details if isinstance(stop.details, dict) else {}
        stage = self.state["active"]["stage"]
        allowed = (stop.terminal in FINAL_FAILURES or stop.code == stop.terminal and stop.terminal in
                   ("STOPPED", "CAP_REACHED", "TOOL_MISSING", "NOTHING_ELIGIBLE", "OVER_BUDGET",
                    "PINS_CONTRADICT", "PIN_INVALID", "ROUTE_WOULD_FETCH", "AUTONOMY_DISABLED", "RATE_LIMITED",
                    "NEEDS_OWNER_ACTION", "NOT_QUALIFIED", "UNKNOWN")
                   or stop.terminal == "DEFER" and (stop.code in ("LOOKUP_FAILED", "STAGE_DEFER", "TOOLS_RUNNING", "AUTOPILOT_TARGET_LOCKED", "AUTOPILOT_RUN_LOCKED",
                       "NO_OBSERVATION_OWNER_ACTIVE", "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED") or stop.code in RUNTIME_DEFER_CODES or (stop.terminal, stop.code) == RESTORE_DEFER)
                   or stop.code == "POLICY_ATTEMPTS_TOO_LOW" and stop.terminal == "CAP_REACHED")
        if safety or not allowed or TERMINAL_EXITS.get(stop.terminal) != stop.exit_code:
            if safety:
                detail = {k: v for k, v in detail.items() if k != "after"}
            stop = Stop("AUTOPILOT_SAFETY_FACT" if safety else "AUTOPILOT_OUTCOME_UNLISTED",
                        "ROLLBACK_FAILED" if rollback_failed and safety else "HARD_STOP",
                        5 if rollback_failed and safety else 1, details=copy.deepcopy(detail) if safety else None)
        detail = stop.details if isinstance(stop.details, dict) else {}
        # Only the listed exit-1 DEFER rows retain a backend exit here. All
        # other failure rows carry the terminal's pipeline exit; command.json
        # and outcome.json retain the backend observation, including exit zero.
        row_exit = (1 if stop.terminal == "DEFER" and detail.get("exit") == 1 and stop.code in
                    ("TOOLS_RUNNING", "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED") else TERMINAL_EXITS[stop.terminal])
        verdict = autonomy.classify(autonomy.Outcome(stage, row_exit, stop.code, (), safety))
        self._finish({"exit": row_exit, "code": stop.code, "terminal": stop.terminal,
                      "report_sha256": detail.get("report_sha256") if stage != "guard" else None,
                      "classification": {"kind": verdict.kind, "reason": verdict.reason},
                      **_cap_fields(stop.code, stop.details)},
                     evidence if isinstance(evidence, str) and self.artifacts.record(evidence) else None)
        return stop

    def perform(self, stage, operation, *, inputs=(), owner_active=None, expected_install=None, validate=None, completion_check=None, input_check=None):
        """Durable intent, guarded operation, post-validation, protection, then outcome.

        BaseException interruptions retain active verbatim. Deadlines are cooperative
        in our loops and checked after synchronous calls, NOT preemptive cancellation.
        TrialStages' post-validation must not be bypassed by a bare command call.
        """
        self._idle()  # an old interrupted/terminal observation is never overwritten
        self._deadline = time.monotonic() + self.caps["stage_wall_seconds"]
        evidence, completed = None, False
        try:
            prefix = self.begin(stage, inputs)
            evidence = operation(prefix)
            self.check()
            if not isinstance(evidence, str) or not evidence.startswith(prefix + "/"):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            out = (autopilot_outcome(self.artifacts, evidence, owner_active=owner_active, expected_install=expected_install,
                                     launch_follows=self.state["schema"] == RUN_SCHEMA_V3, localize_follows=self.localize_follows)
                   if stage in COMMANDS else internal_outcome(self.artifacts, stage, evidence, self.state["schema"]))
            if out["stage"] != stage:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            if stage == "preflight" and any(out["document"][k] != self.state[k] for k in ("inputs", "policy_sha256", "consent_sha256")):
                raise Stop("AUTOPILOT_INPUTS_CHANGED")
            if stage == "ownership" and (out["document"]["run_owner"] != self.state["run_owner"]
                    or not self.state["outcomes"] or self.state["outcomes"][0]["stage"] != "preflight"
                    or not any(row["stage"] == "projection" and row["terminal"] is None for row in self.state["outcomes"])
                    or getattr(self.artifacts, "current_seal", None) is None
                    or out["document"].get("schema") != OwnedSession.SCHEMA  # a historical v1 claim never satisfies a current seal
                    or out["document"].get("seal_sha256") != self.artifacts.current_seal.sha256
                    or out["document"]["preflight"] != self.state["outcomes"][0]["evidence"]):
                raise Stop("AUTOPILOT_INPUTS_CHANGED")
            if validate is not None:
                validate(out)
            if out["terminal"] is not None and completion_check is not None:
                completed = True
                self._completion(completion_check)
            if input_check is not None:
                input_check()
            self.check()  # validation/protection time is part of the stage too
        except Exception as exc:
            if self._broken:
                raise
            finish = None if completed else completion_check
            if evidence is None and isinstance(exc, Stop) and exc.evidence is not None:
                evidence = exc.evidence  # a Table P refusal already wrote its listed refusal document (S5a-0b)
            if stage == "preflight" and self.state["active"] is None and not self.state["outcomes"]:
                # The bootstrap begin check refused before publish. Record that
                # preflight refusal, not an indistinguishable later-stage guard.
                # Reserved metadata only; the operation is never dispatched.
                self._intent("preflight", ())
            stop = (self.seal(exc, completion_check=finish, input_check=input_check) if self.state["active"] is None
                    else self._failure(exc, evidence, finish, input_check))
            if stop is exc:
                raise
            raise stop from exc
        finally:
            self._deadline = None
        self._finish(out, evidence)
        return out


class TerminalReport:
    """Deterministic projection of listed evidence, not a new success authority.

    Reports are immutable, bounded and reserved before the run's first write.
    They are prepared before run release. Only the separately verified closure
    proof finalizes their proposed result; a stale report never masks close failure.
    """
    SCHEMA = "modops.autopilot-report.v1"
    LIMIT = 1 << 20
    HONESTY = "automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed"
    DOWNLOADS = "autopilot writes nothing in the downloads folder"
    CONDITIONAL = "Prepared while owned; final result requires verified closure and release proof. Closure failure overrides this report."
    NEW_RUN = "Start a new run with a new trial label and run directory; leave the earlier trial as the installer left it. Inspect the trial profile with audit-new-trial; install_probe: NOT_RUN."

    CLAIM_CAVEAT = "if another autopilot process is still running this run, wait for it to finish; otherwise the run was interrupted and is final"

    @classmethod
    def advice(cls, result, *, interrupted=False, target_claim=False):
        if _baseline_retained(result.get("details")):
            text = ("Baseline provisioning is unresolved; inspect .toolchain-baseline.lock and retained setup paths "
                    "before any new run. Do not remove the lock automatically. No runtime QA or acceptance is implied.")
        else:
            text = cls.NEW_RUN if interrupted or result["terminal"] in ("DEFER", "STOPPED", "RATE_LIMITED") else "No runtime QA or acceptance is implied."
        if result["code"] == "AUTOPILOT_TARGET_LOCKED" or interrupted and target_claim:
            text += " " + TargetOwnership.LOCK_GUIDANCE
        return text

    @staticmethod
    def runtime_reference(store, rel, record):
        """A listed runtime evidence file as report v2 names it (S5a-4c): its path, SHA256 and size, and for the refusal, the reason and the runtime outcome the closed fields of
        the document, strictly validated (a document that fails its validator refuses the report: AUTOPILOT_EVIDENCE_INVALID)."""
        reference, name = {"path": rel, "sha256": record["sha256"], "bytes": record["bytes"]}, rel.rsplit("/", 1)[1]
        try:
            if name in (RUNTIME_REFUSAL_NAME, "runtime-reason.json", "runtime-outcome.json"):
                doc = _decode(store.read(rel))
                if name == RUNTIME_REFUSAL_NAME:
                    runtime_refusal_check(doc)
                elif name == "runtime-reason.json":
                    api.toolkit_sibling("autonomy_synth").obj(doc, ("schema", "row", "code", "reasons", "codes", "paths"))
                    if (doc["schema"] != REASON_SCHEMA or not isinstance(doc["row"], str) or not isinstance(doc["code"], str)
                            or any(not isinstance(doc[k], list) or any(not isinstance(v, str) for v in doc[k]) for k in ("reasons", "codes", "paths"))):
                        raise ValueError("runtime reason")
                else:
                    if runtime_outcome_problem(doc) is not None:
                        raise ValueError("runtime outcome")
                    doc = {k: doc.get(k) for k in ("pre_restore", "marker_disposition", "facts", "alarm", "alarm_codes", "codes")}
                reference["document"] = doc
        except (ValueError, KeyError, TypeError):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
        return reference

    @classmethod
    def project(cls, run, store, result, protections, *, interrupted=False, target_released=False, final=None):
        archives, exclusions, selected, gaps, findings = {}, {}, [], {"QUALITY_UNASSESSED", "DEPENDENCIES_AUTHOR_DECLARED"}, []
        over_budget, ledger, stops, ini_seed, owner_taken = [], None, [], None, set()
        v3, evidence, audit_codes = run.get("schema") == RUN_SCHEMA_V3, dict.fromkeys(RUNTIME_EVIDENCE_NAMES.values()), []  # S5a-4c: report v2 only for a run that asked for a launch
        completed_gates = {row["evidence"] for row in run["outcomes"]
                           if row["stage"] == "gate" and row["terminal"] is None}
        gate_stops = {f"stages/{row['sequence']:05d}-gate": row["code"] for row in run["outcomes"]
                      if row["stage"] == "gate" and row["terminal"] is not None}
        def exclude(cid, code, evidence):
            exclusions.setdefault((cid, code), set()).add(evidence)
        def collect_gaps(doc):
            if isinstance(doc, dict):
                for key, value in doc.items():
                    if key in ("gaps", "plan_gaps"):
                        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                            raise Stop("AUTOPILOT_REPORT_INVALID")
                        gaps.update(value)
                    else:
                        collect_gaps(value)
            elif isinstance(doc, list):
                for value in doc:
                    collect_gaps(value)
        for record in run["files"]:
            rel = record["path"]
            # Only the coordinator's exact stage outputs, never scratch/orphans.
            match = re.fullmatch(r"stages/[0-9]{5}-(identify|intake)/(identify|intake)\.json", rel)
            if match and match[1] == match[2]:
                for row in _decode(store.read(rel)):
                    if row["status"] == "OWNER_SUPPLIED":  # selected like any identified archive; its identify row (NOT_FOUND or AMBIGUOUS) is withdrawn below
                        owner_taken.add((row["file"], row["sha256"]))
                    elif row["status"] != "IDENTIFIED":
                        key = (row["file"], row["sha256"], row["status"])
                        archives.setdefault(key, set()).add(rel)
            elif re.fullmatch(r"stages/[0-9]{5}-gate/gates/(?:nexus\.[0-9]+\.[0-9]+|owner\.[0-9a-f]{16})\.[12]\.json", rel):
                doc = _decode(store.read(rel))
                if doc["verdict"] == "EXCLUDE":
                    cid = rel.rsplit("/", 1)[1].rsplit(".", 2)[0]
                    if rel in completed_gates:
                        for code in doc["reasons"]:
                            exclude(cid, code, rel)
                    else:
                        stops.append({"id": cid, "code": gate_stops.get(rel.split("/gates/", 1)[0], result["code"]),
                                      "gate_reasons": doc["reasons"], "evidence": [rel]})
            elif re.fullmatch(r"stages/[0-9]{5}-synthesize/a[0-9]+/catalogue\.json", rel):
                doc = api.toolkit_sibling("autonomy_synth").validate_structure(_decode(store.read(rel)))
                gaps.update(doc["catalogue"]["gaps"])
                for row in doc["catalogue"]["excluded"]:
                    exclude(row["id"], row["code"], rel)
            elif re.fullmatch(r"stages/[0-9]{5}-resolve/resolution\.json", rel):
                doc = _decode(store.read(rel))
                selected, over_budget = doc["selected"], doc["over_budget"]
            elif re.fullmatch(r"stages/[0-9]{5}-(plan/plan|acquire/manifest|install/receipt)\.json", rel):
                collect_gaps(_decode(store.read(rel)))
            elif re.fullmatch(r"stages/[0-9]{5}-install/ini-seed\.json", rel):
                ini_seed = ini_seed_record(store.read(rel))
                if ini_seed["not_seeded"] is not None:
                    gaps.add("TRIAL_INI_NOT_SEEDED:" + ini_seed["not_seeded"])
            elif re.fullmatch(r"stages/[0-9]{5}-audit/report\.json", rel):
                rep = _stage_report(store.read(rel), "audit-new-trial")
                findings = copy.deepcopy(rep["findings"] + rep["human_actions"])
                collect_gaps(rep.get("audit", {}))
                gaps.update(row["code"] for row in rep["human_actions"])
                audit_codes = sorted({row["code"] for row in rep["human_actions"]} & AUDIT_INCOMPLETE_CODES)
            elif LOCALIZE_CLOSE_RE.fullmatch(rel):  # G4a: the localization result as gaps; a run without localization has no such file and its report is unchanged
                doc = _decode(store.read(rel))
                if localize_document_problem("localize-close", doc) is not None:
                    raise Stop("AUTOPILOT_REPORT_INVALID")
                gaps.update(doc["gaps"])
            elif v3 and RUNTIME_EVIDENCE_RE.fullmatch(rel):
                evidence[RUNTIME_EVIDENCE_NAMES[RUNTIME_EVIDENCE_RE.fullmatch(rel)[1]]] = cls.runtime_reference(store, rel, record)
        for key in [k for k in archives if k[:2] in owner_taken and k[2] in ("NOT_FOUND", "AMBIGUOUS")]:
            del archives[key]  # the route took it; it is a candidate now (or an excluded candidate), not an unidentified archive
        if run["ledger"] is not None:
            ledger = _decode(store.read(run["ledger"]["resolution"]))["ledger"]
            for row in ledger["entries"]:
                exclude(row["mod"], row["reason"], run["ledger"]["resolution"])
        latest = protections[-1] if protections else {"status": "UNVERIFIED", "baseline_sha256": None, "files": 0}
        preflights = [r["evidence"] for r in run["outcomes"] if r["stage"] == "preflight" and r["terminal"] is None]
        source = PreflightEvidence.read(store, preflights[0], run["schema"])["formal"]["source"] if preflights else None
        counters = copy.deepcopy(run["counters"])
        extra, runtime = {}, "NOT_RUN"
        if v3:  # S5a-4c: the recorded runtime, its evidence, the audit state and the disclosure; the signals statement only for a validated TRIAL_CODE_SIGNALS_ONLY (ASTRA-13)
            projected = runtime_projection(run, store, final)
            runtime = projected["runtime"]
            signals = result["terminal"] == "TRIAL_CODE_SIGNALS_ONLY"
            if signals and (runtime, projected["runtime_reason"]) != ("CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"):
                raise Stop("AUTOPILOT_REPORT_INVALID")
            audit = next((row for row in reversed(run["outcomes"]) if row["stage"] == "audit"), None)
            state = ("NOT_AUDITED" if audit is None else {"TRIAL_INSTALLED_AUDITED": "PASS", "TRIAL_INSTALLED_AUDIT_INCOMPLETE": "INCOMPLETE",
                                                          "AUDIT_FINDINGS": "BLOCKED"}.get(audit["code"], "FAILED"))
            formal_observations = [{k: row[k] for k in ("sequence", "stage", "when", "status")} for row in run["protections"] if row["when"] in LAUNCH_PROTECT_WHEN]
            extra = {"runtime_reason": projected["runtime_reason"], "runtime_evidence": dict(evidence, formal_observations=formal_observations),
                     "runtime_disclosure": runtime_disclosure(signals, signals and runtime_nxm_closed(run, store)),
                     "audit_state": {"state": state, "codes": audit_codes if state == "INCOMPLETE" else []}}
        return {**extra, "schema": REPORT_V2 if v3 else cls.SCHEMA, "run_sha256": run["self_sha256"], "result": copy.deepcopy(result),
                "finalization": cls.CONDITIONAL, "closure": RunClosure.NAME, "release_proof": RunClosure.RELEASE,
                "runtime": runtime, "honesty": cls.HONESTY, "downloads": cls.DOWNLOADS,
                "inputs": copy.deepcopy(run["inputs"]), "policy_sha256": run["policy_sha256"],
                "consent_sha256": run["consent_sha256"], "counters": counters,
                **({"series_spent": copy.deepcopy(run["series_spent"])} if "series_spent" in run else {}),
                "counter_semantics": "LOWER_BOUNDS" if interrupted else "PERSISTED",
                "accounting": (f"at least {counters['network_requests']} requests; bytes of an interrupted attempt unknown"
                               if interrupted else "Persisted cumulative counters; disk bytes are conservative reservations."),
                "interrupted": interrupted, "next_action": cls.advice(result, interrupted=interrupted,
                    target_claim=not target_released and (
                        any(row["stage"] == "ownership" and row["terminal"] is None for row in run["outcomes"])
                        or bool(run["active"] and run["active"]["stage"] == "ownership")))
                + (" " + RESTORE_GUIDANCE[(runtime, extra["runtime_reason"])] if (runtime, extra.get("runtime_reason")) in RESTORE_GUIDANCE else ""),
                "install_probe": "NOT_RUN", "formal_saves": copy.deepcopy(latest), "formal_baseline_source": source,
                "protection_observations": copy.deepcopy(protections), "selected": sorted(selected),
                "excluded_archives": [{"file": f, "sha256": sha, "code": code, "evidence": sorted(refs)}
                                      for (f, sha, code), refs in sorted(archives.items())],
                "excluded_candidates": [{"id": cid, "code": code, "evidence": sorted(refs)}
                                        for (cid, code), refs in sorted(exclusions.items())],
                "stop_reasons": stops, "ledger": copy.deepcopy(ledger), "over_budget": copy.deepcopy(over_budget),
                "gaps": sorted(gaps), "audit_findings": findings, "ini_seed": ini_seed}

    @classmethod
    def render(cls, doc):
        # JSON quoting keeps filenames/codes from becoming executable Markdown/HTML.
        text = lambda value: json.dumps(value, ensure_ascii=True, sort_keys=True)
        lines = ["# Autopilot terminal report", "", cls.HONESTY, "", cls.DOWNLOADS + ".", "", cls.CONDITIONAL,
                 "", "Result: " + text(doc["result"]),
                 "Runtime: NOT_RUN" if doc["schema"] == cls.SCHEMA else "Runtime: " + doc["runtime"] + " (" + doc["runtime_reason"] + ")", "Formal saves: " + text(doc["formal_saves"]),
                 "Formal baseline source: " + text(doc["formal_baseline_source"]),
                 "Policy SHA256: " + doc["policy_sha256"], "Consent SHA256: " + doc["consent_sha256"],
                 "Counters: " + text(doc["counters"]), doc["accounting"], doc["next_action"],
                 "", "## Trial INI seed", text(doc["ini_seed"]),
                 ((("Skyrim.ini values (including language and display) are game defaults, not the owner's settings. "
                   "SkyrimPrefs.ini is a byte copy of the owner's global SkyrimPrefs.ini, taken at install. "
                   "SkyrimCustom.ini is empty. The container-layer result holds only for the audited INI bytes.")
                  if doc["ini_seed"]["schema"] == INI_SEED_SCHEMA else
                  ("Skyrim.ini values (including language and display) are game defaults, not the owner's settings. "
                   "SkyrimCustom.ini is empty. MO2 copies the owner's global SkyrimPrefs.ini at first open. "
                   "The container-layer result holds only for the audited INI bytes."))
                  if doc["ini_seed"] and doc["ini_seed"]["not_seeded"] is None else "No game-default INI seed was recorded."),
                 "", "## Selected", *["    " + text(v) for v in doc["selected"]], "", "## Excluded archives",
                 *["    " + text(v) for v in doc["excluded_archives"]], "", "## Excluded candidates",
                 *["    " + text(v) for v in doc["excluded_candidates"]], "", "## Stop reasons",
                 *["    " + text(v) for v in doc["stop_reasons"]], "", "## Gaps", *["    " + text(v) for v in doc["gaps"]],
                 "", "## Aggregate budget exceedances", *["    " + text(v) for v in doc["over_budget"]],
                 "", "## Audit findings", *["    " + text(v) for v in doc["audit_findings"]],
                 "", "## Protection observations", *["    " + text(v) for v in doc["protection_observations"]]]
        if doc["schema"] == REPORT_V2:
            lines += ["", "## Runtime observation", doc["runtime_disclosure"], "Audit state: " + text(doc["audit_state"]),
                      *["    " + k + ": " + text(v) for k, v in doc["runtime_evidence"].items()]]
        return ("\n".join(lines) + "\n").encode("utf-8")

    @classmethod
    def publish(cls, closure, result, protection):
        j, o = closure.j, closure.o
        protections = [*j.state["protections"], *[e["protection"] for e in closure.doc["events"]], protection]
        doc = cls.project(j.state, j.artifacts, result, protections, final=result)
        files = {"report.json": canonical(doc), "REPORT.md": cls.render(doc)}
        if any(len(raw) > cls.LIMIT for raw in files.values()):
            raise Stop("AUTOPILOT_REPORT_LIMIT")
        records = []
        for name, raw in files.items():
            o.run_lease.verify()
            dest, temp = j.root / name, None
            if api.ni_lookup(dest) != "absent":
                raise Stop("AUTOPILOT_UNLISTED_FILE")
            try:
                with tempfile.NamedTemporaryFile(dir=j.root, prefix=".report-write-", delete=False) as stream:
                    temp = Path(stream.name)
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                o.run_lease.verify()
                # Windows non-replacing rename: never adopt/overwrite a report.
                os.rename(temp, dest)
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)
            if _read_created(dest, cls.LIMIT) != raw:
                raise Stop("AUTOPILOT_FILE_CHANGED")
            records.append({"path": name, "sha256": digest(raw), "bytes": len(raw)})
        return records

    @classmethod
    def verify(cls, root, run, closure, store):
        records = closure["reports"]
        if records is None:
            if closure["events"][-1]["phase"] == "RUN_RELEASE_INTENT":
                raise Stop("AUTOPILOT_REPORT_MISSING")
            return
        if (not isinstance(records, list) or len(records) != 2
                or [r.get("path") if isinstance(r, dict) else None for r in records] != ["report.json", "REPORT.md"]):
            raise Stop("AUTOPILOT_REPORT_INVALID")
        raw = {}
        for row in records:
            if (set(row) != {"path", "sha256", "bytes"} or type(row["bytes"]) is not int
                    or not 0 < row["bytes"] <= cls.LIMIT or not api.toolkit_sibling("autonomy")._hex(row["sha256"])):
                raise Stop("AUTOPILOT_REPORT_INVALID")
            try:
                value = _read_created(root / row["path"], cls.LIMIT)
            except OSError:
                raise Stop("AUTOPILOT_FILE_CHANGED") from None
            if len(value) != row["bytes"] or digest(value) != row["sha256"]:
                raise Stop("AUTOPILOT_FILE_CHANGED")
            raw[row["path"]] = value
        events = closure["events"]
        if len(events) == 4 and events[3]["phase"] == "FAILED":
            # Report bytes are still bound, but the release-intent projection
            # never became durable. This is incomplete closure, not bad reports.
            return
        if len(events) < 4 or events[3]["phase"] != "RUN_RELEASE_INTENT":
            raise Stop("AUTOPILOT_REPORT_INVALID")
        expected = cls.project(run, store, events[3]["result"], [*run["protections"], *[e["protection"] for e in events[:4]]], final=events[3]["result"])
        if raw["report.json"] != canonical(expected) or raw["REPORT.md"] != cls.render(expected):
            raise Stop("AUTOPILOT_REPORT_INVALID")


class RunClosure:
    """Opt-in closure journal; the product-stage journal remains immutable.

    Reserve both metadata slots before first write. Publish release intent while
    holding the run claim, then rename that exact claim to RELEASE (Windows
    rename never replaces an existing destination). The inode/bytes at RELEASE
    plus absence of the claim are the release proof. No write follows release.
    An intent without that proof is NOT finalized; interruption is not recovery
    permission. This is a cooperative same-user protocol, like the backend lock.
    """
    SCHEMA = "modops.autopilot-closure.v1"
    NAME = ".modops-autopilot-close.json"
    RELEASE = ".modops-autopilot-released"
    LIMIT = 1 << 20
    RESERVATION = {"path": NAME, "release": RELEASE, "bytes": 2 * LIMIT}
    PHASES = ("PREPARED", "TARGET_RELEASE_INTENT", "TARGET_RELEASED", "RUN_RELEASE_INTENT")

    @classmethod
    def reservation(cls, reporting):
        # Two immutable report files plus their temporary slots, reserved before
        # the terminal makes run.json/counters immutable. No fresh budget at close.
        return (dict(cls.RESERVATION, bytes=2 * cls.LIMIT + 4 * TerminalReport.LIMIT, reports=True)
                if reporting else copy.deepcopy(cls.RESERVATION))

    # The recorded terminals over which a closure owner DEFER is HARD_STOP RUNTIME_CLOSURE_UNOBSERVED (C-4, OQ7): the closure's final observation of a launch that did not fail
    # was not made. A recorded AUTONOMY_DISABLED or TOOL_MISSING row launched nothing (the stage ended before the marker), so a DEFER stays a DEFER there.
    C4_RECORDED = ("TRIAL_CODE_SIGNALS_ONLY", "DEFER", "STOPPED", "CAP_REACHED")
    localize_busy = False  # G4a (r5 5.6): set per closure by finish; the class default keeps every closure built without it exactly as before

    def __init__(self, owned):
        self.o, self.j = owned, owned.j
        self.path, self.head = owned.p.run / self.NAME, None
        self.doc, self.launched, self.recorded = None, False, None  # launched, recorded: the journal context of Table C and the journal's last row, set by finish (S5a-4c)
        self.localize_busy = False  # G4a (r5 5.6): the journal's localize-close row says GAME_RUNNING and nothing was launched; set by finish

    @staticmethod
    def outcome(previous, error=None, *, completion=False, launched=False, recorded=None, driver=False, localize_busy=False):
        """The closure's result over a recorded one. `launched` is the journal context of Table C (S5a-4c, runtime_launched: a runtime row exists), `recorded` the journal's last
        row when `previous` is already a provisional closure result (default: `previous` is the recorded row), `driver` marks the error of the driver's own refusal that finish
        passes in. A recorded HARD_STOP, safety fact or ROLLBACK_FAILED is preserved whatever the closure observes about owner activity, STOP or the deadline (C-2, C-3, C-3b:
        ASTRA-6); over a recorded row of C4_RECORDED (TRIAL_CODE_SIGNALS_ONLY, DEFER, STOPPED, CAP_REACHED: OQ7, every outcome that is not a failure and launched something) a
        closure owner DEFER is HARD_STOP RUNTIME_CLOSURE_UNOBSERVED, not retryable (C-4), judged on the recorded row and not on a result an earlier observation merged; the
        driver's own refusal is never converted; STOP and the deadline merge in the order of section 4.6, CAP_REACHED over STOPPED over DEFER (C-5); an observed target
        change (AUTOPILOT_TARGET_CHANGED, from the restore-aware check or from the raw-preimage observation once the owner has left) replaces the closure's own unobserved
        boundary (HARD_STOP RUNTIME_CLOSURE_UNOBSERVED, raised only by C-4: not observed is weaker than observed broken) and nothing else; everything else, and every run that launched nothing, is what it was (C-6)."""
        result = {k: copy.deepcopy(previous[k]) for k in ("terminal", "exit", "code", "classification")}
        result.update(_cap_fields(previous["code"], previous.get("details")))
        # Backend observation exit may be 1 for a DEFER; closure reports the
        # pipeline exit without rewriting that original observation.
        result["exit"] = TERMINAL_EXITS[result["terminal"]]
        if error is None:
            return result
        stop = error if isinstance(error, Stop) else Stop("AUTOPILOT_CLOSE_EXCEPTION")
        if (stop.terminal, stop.exit_code) == ("ROLLBACK_FAILED", 5):
            result.update(terminal="ROLLBACK_FAILED", exit=5)
        recorded = previous if recorded is None else recorded
        if (launched and not driver and stop.terminal == "DEFER" and stop.code == "NO_OBSERVATION_OWNER_ACTIVE" and recorded["terminal"] in RunClosure.C4_RECORDED):
            stop = Stop("RUNTIME_CLOSURE_UNOBSERVED")  # C-4: the final observation of a launched run was not made; HARD_STOP, never a retryable DEFER
        if (localize_busy and not launched and not driver and stop.terminal == "DEFER" and stop.code == "NO_OBSERVATION_OWNER_ACTIVE"):
            # G4a (r5 5.6): the owner-activity boundary is not weakened (the closure still sees the owner and reports DEFER, exit 4), but the code is the non-retryable
            # LOCALIZE_OWNER_ACTIVE, so the launcher starts no retry that re-queues the translation. Switching to the retryable code is this one line.
            stop = Stop(LOCALIZE_OWNER_ACTIVE, "DEFER", 4)
        if (stop.code, stop.terminal, stop.exit_code) == (result["code"], result["terminal"], result["exit"]):
            return result  # the already-classified driver refusal is not a new closure outcome
        safety = frozenset({SAFETY_FACTS[stop.code]}) if stop.code in SAFETY_FACTS else frozenset()
        prior_fact = result["classification"]["reason"].removeprefix("FACT:")
        if result["code"] == "AUTOPILOT_SAFETY_FACT" and prior_fact in SAFETY_FACTS.values():
            if not (completion and stop.code in ("FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED")):
                return result  # earliest fact, unless completion has a formal-save fact
            if prior_fact in ("formal_save_changed", "protection_failed"):
                # Missing closure evidence cannot erase an already observed
                # save change; preserve the original formal-fact precedence.
                safety |= frozenset({prior_fact})
        # Not observed is weaker than observed broken: an observed target change (AUTOPILOT_TARGET_CHANGED, from the restore-aware check or from the raw-preimage observation once the
        # owner has left) replaces the closure's own unobserved boundary (RUNTIME_CLOSURE_UNOBSERVED, which only C-4 raises).
        # Only a HARD_STOP result carrying that code: a safety fact (returned above), any other code and a ROLLBACK_FAILED result stay. RunClosure.validate exempts exactly this step.
        unobserved = stop.code == "AUTOPILOT_TARGET_CHANGED" and result["terminal"] == "HARD_STOP" and result["code"] == "RUNTIME_CLOSURE_UNOBSERVED"
        if (result["terminal"] in FINAL_FAILURES or (result["terminal"], result["code"]) == RESTORE_DEFER) and not safety and not unobserved:
            return result   # a recorded failure is preserved, and so is the recorded restore deferral (review S0-3 H1): the retained marker is the dominant fact
        if launched and not safety and (stop.terminal == "DEFER" and result["terminal"] in ("STOPPED", "CAP_REACHED")
                                        or result["terminal"] == "CAP_REACHED" and stop.terminal == "STOPPED"):
            return result  # C-5, section 4.6: CAP_REACHED over STOPPED over DEFER
        allowed = (stop.terminal in FINAL_FAILURES or stop.code == stop.terminal and stop.terminal in
                   ("STOPPED", "CAP_REACHED", "TOOL_MISSING")
                   or stop.terminal == "DEFER" and (stop.code in ("NO_OBSERVATION_OWNER_ACTIVE", LOCALIZE_OWNER_ACTIVE) or stop.code in RUNTIME_DEFER_CODES
                                                    or (stop.terminal, stop.code) == RESTORE_DEFER))
        if safety or not allowed or TERMINAL_EXITS.get(stop.terminal) != stop.exit_code:
            stop = Stop("AUTOPILOT_SAFETY_FACT" if safety else "AUTOPILOT_CLOSE_EXCEPTION")
        autonomy = api.toolkit_sibling("autonomy")
        verdict = autonomy.classify(autonomy.Outcome("closure", stop.exit_code, stop.code, (), safety))
        return {"terminal": "ROLLBACK_FAILED" if result["terminal"] == "ROLLBACK_FAILED" else stop.terminal,
                "exit": 5 if result["terminal"] == "ROLLBACK_FAILED" else stop.exit_code, "code": stop.code,
                "classification": {"kind": verdict.kind, "reason": verdict.reason},
                **_cap_fields(stop.code, stop.details)}

    @staticmethod
    def preflight_refusal(run):
        """Only a single non-safety bootstrap refusal can close unverified."""
        rows = run["outcomes"]
        return (len(rows) == 1 and rows[0]["stage"] == "preflight"
                and (rows[0]["terminal"] in ("DEFER", "STOPPED", "CAP_REACHED", "TOOL_MISSING")
                     or (rows[0]["terminal"], rows[0]["code"]) == ("HARD_STOP", "AUTOPILOT_TARGET_CHANGED")
                     or rows[0]["terminal"] == "HARD_STOP" and rows[0]["code"] in RUNTIME_HARD_STOP_CODES)
                and rows[0]["code"] != "AUTOPILOT_SAFETY_FACT"
                and not rows[0]["classification"]["reason"].startswith("FACT:"))

    def protection(self):
        # No STOP check here: finite completion protection also runs after STOP.
        fallback = {"status": "UNVERIFIED", "baseline_sha256": None, "files": 0}
        try:
            if self.o.preflight_rel is None:
                if self.preflight_refusal(self.j.state):
                    # No durable preimage means UNVERIFIED, never PASS. Its
                    # absence alone is not a safety fact for a refused bootstrap.
                    return fallback, None
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
            observed = PreflightEvidence.read(self.j.artifacts, self.o.preflight_rel, self.j.state["schema"])
            formal = observed["formal"]
            fallback.update(baseline_sha256=formal["baseline_sha256"], files=formal["files"])
            if (observed != self.o.p.observed or observed != PreflightEvidence.observation(self.o.p)
                    or any(observed[k] != self.j.state[k] for k in ("inputs", "policy_sha256", "consent_sha256"))):
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
            value = self.o.p.completion()
            RunJournal._completion(lambda: value)
            if value["baseline_sha256"] != formal["baseline_sha256"] or value["files"] != formal["files"]:
                raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
            return value, None
        except Exception as exc:
            changed = isinstance(exc, Stop) and exc.code == "FORMAL_SAVE_CHANGED"
            fallback["status"] = "CHANGED" if changed else "UNVERIFIED"
            return fallback, Stop("FORMAL_SAVE_CHANGED" if changed else "FORMAL_SAVE_PROTECTION_FAILED")

    def publish(self, phase, result, protection):
        self.o.run_lease.verify()
        if (_read_created(self.j.root / "run.json", RUN_LIMIT) != self.j._head
                or _read_created(self.j.root / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES):
            raise Stop("AUTOPILOT_RUN_CHANGED")
        if self.head is None:
            if api.ni_lookup(self.path) != "absent":
                raise Stop("AUTOPILOT_CLOSE_CHANGED")
        elif _read_created(self.path, self.LIMIT) != self.head:
            raise Stop("AUTOPILOT_CLOSE_CHANGED")
        doc = copy.deepcopy(self.doc)
        doc["events"].append({"phase": phase, "result": result, "protection": protection})
        doc["self_sha256"] = digest(canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
        raw = canonical(doc)
        if len(raw) > self.LIMIT:
            raise Stop("AUTOPILOT_CLOSE_INVALID")
        self.validate(doc, self.j.state, self.j.artifacts)
        self.j._atomic(self.path, raw)
        self.head, self.doc = raw, doc

    @classmethod
    def validate(cls, doc, run, store=None):
        """The closure document against the run. `store` (the run's listed bytes) is needed for row C-1 (S5a-4c): a result of TRIAL_CODE_SIGNALS_ONLY, in any event, is
        valid only when the run's runtime rows and their evidence re-derive it; without a store nothing can, so it is refused."""
        syn, autonomy = api.toolkit_sibling("autonomy_synth"), api.toolkit_sibling("autonomy")
        try:
            reporting = run["finalization"] == cls.reservation(True)
            syn.obj(doc, ("schema", "run_sha256", "preflight", "target_lock", "events", "self_sha256") + (("reports",) if reporting else ()))
            if (run["finalization"] not in (cls.reservation(False), cls.reservation(True)) or run["terminal"] is None or run["active"] is not None
                    or doc["schema"] != cls.SCHEMA or doc["run_sha256"] != run["self_sha256"]
                    or doc["self_sha256"] != digest(canonical({k: v for k, v in doc.items() if k != "self_sha256"}))):
                raise ValueError("closure binding")
            preflights = [r["evidence"] for r in run["outcomes"] if r["stage"] == "preflight" and r["terminal"] is None]
            if doc["preflight"] != (preflights[0] if preflights else None):
                raise ValueError("closure preflight")
            lock = doc["target_lock"]
            if lock is not None:
                syn.obj(lock, ("path", "sha256", "bytes", "identity"))
                if (lock["path"] != str(Path(run["inputs"]["target"]) / "modops/new-installs" / api.NI_LOCK)
                        or not autonomy._hex(lock["sha256"]) or type(lock["bytes"]) is not int or not 1 <= lock["bytes"] <= 65536
                        or not isinstance(lock["identity"], list) or len(lock["identity"]) != 2
                        or any(type(v) is not int or v < 0 for v in lock["identity"])):
                    raise ValueError("closure target claim")
            events = doc["events"]
            if not isinstance(events, list) or not 1 <= len(events) <= 5:
                raise ValueError("closure events")
            prior = cls.outcome(run["outcomes"][-1])
            for i, event in enumerate(events):
                syn.obj(event, ("phase", "result", "protection"))
                phase, result, protection = event["phase"], event["result"], event["protection"]
                if not (i < 4 and phase == cls.PHASES[i] or phase == "FAILED" and i == len(events) - 1):
                    raise ValueError("closure order")
                syn.obj(result, ("terminal", "exit", "code", "classification") + (("details",) if "details" in result else ()))
                if "details" in result and _cap_fields(result["code"], result["details"]) != {"details": result["details"]}:
                    raise ValueError("cap details")
                syn.obj(result["classification"], ("kind", "reason"))
                if result["terminal"] == "TRIAL_CODE_SIGNALS_ONLY" and (store is None or runtime_signals_problem(run, store) is not None):
                    raise ValueError("closure runtime derivation")  # C-1
                if (result["terminal"] not in TERMINAL_EXITS or type(result["exit"]) is not int
                        or result["exit"] != TERMINAL_EXITS[result["terminal"]]
                        or not autonomy._match(r"[A-Z][A-Z0-9_]{0,63}", result["code"])
                        or result["classification"]["kind"] not in ("PASS", "FAIL", "DEFER", "HARD_STOP")
                        or not isinstance(result["classification"]["reason"], str)
                        or (prior["terminal"] in FINAL_FAILURES or (prior["terminal"], prior["code"]) == RESTORE_DEFER) and result != prior and not (
                            result["terminal"] == ("ROLLBACK_FAILED" if prior["terminal"] == "ROLLBACK_FAILED" else "HARD_STOP")
                            and result["code"] == "AUTOPILOT_SAFETY_FACT" and result["classification"]["kind"] == "HARD_STOP"
                            and result["classification"]["reason"] in {"FACT:" + fact for fact in SAFETY_FACTS.values()}
                            or (prior["terminal"], prior["code"], result["terminal"], result["code"])
                            == ("HARD_STOP", "RUNTIME_CLOSURE_UNOBSERVED", "HARD_STOP", "AUTOPILOT_TARGET_CHANGED"))  # the one step outcome() makes over a failure besides a safety fact
                        or result["terminal"].startswith("TRIAL_INSTALLED") and result != prior
                        or result["exit"] == 0 and result != prior
                        or phase == "FAILED" and result["terminal"] not in FINAL_FAILURES):
                    raise ValueError("closure outcome")
                syn.obj(protection, ("status", "baseline_sha256", "files"))
                if (protection["status"] not in ("PASS", "NOT_CONFIGURED", "CHANGED", "UNVERIFIED")
                        or type(protection["files"]) is not int or not 0 <= protection["files"] <= 200000
                        or protection["baseline_sha256"] is not None and not autonomy._hex(protection["baseline_sha256"])
                        or protection["status"] == "PASS" and protection["baseline_sha256"] is None
                        or protection["status"] == "NOT_CONFIGURED" and (protection["baseline_sha256"] is not None or protection["files"])
                        or protection["status"] in ("CHANGED", "UNVERIFIED") and result["terminal"] not in FINAL_FAILURES and not (
                            protection["status"] == "UNVERIFIED" and doc["preflight"] is None and cls.preflight_refusal(run)
                            and result["terminal"] in ("DEFER", "STOPPED", "CAP_REACHED", "TOOL_MISSING")
                            and result["code"] != "AUTOPILOT_SAFETY_FACT" and not result["classification"]["reason"].startswith("FACT:"))
                        or doc["preflight"] is None and protection != {"status": "UNVERIFIED", "baseline_sha256": None, "files": 0}
                        or i in (1, 2) and phase != "FAILED" and any(event[k] != events[i - 1][k] for k in ("result", "protection"))):
                    raise ValueError("closure protection")
                if result != prior:
                    reason = result["classification"]["reason"]
                    facts = (frozenset({reason[5:]}) if result["code"] == "AUTOPILOT_SAFETY_FACT"
                             and reason in {"FACT:" + fact for fact in SAFETY_FACTS.values()} else frozenset())
                    verdict = autonomy.classify(autonomy.Outcome("closure", result["exit"], result["code"], (), facts))
                    if (result["classification"] != {"kind": verdict.kind, "reason": verdict.reason}
                            or not (result["terminal"] in FINAL_FAILURES or result["code"] == result["terminal"] and
                                    result["terminal"] in ("STOPPED", "CAP_REACHED", "TOOL_MISSING")
                                    or result["terminal"] == "DEFER" and (result["code"] in ("NO_OBSERVATION_OWNER_ACTIVE", LOCALIZE_OWNER_ACTIVE) or result["code"] in RUNTIME_DEFER_CODES
                                                                         or (result["terminal"], result["code"]) == RESTORE_DEFER))
                            or result["code"] == "AUTOPILOT_SAFETY_FACT" and not facts):
                        raise ValueError("unlisted closure outcome")
                prior = result
        except (ValueError, KeyError, TypeError, AttributeError, api.ModopsError):
            raise Stop("AUTOPILOT_CLOSE_INVALID") from None

    @classmethod
    def inspect(cls, root, snapshot, policy, inputs):
        """Read-only finalization verdict; never repairs, claims or replays."""
        run = RunJournal.inspect(root, snapshot, policy, inputs)
        root = Path(root).resolve()
        if run["finalization"] not in (cls.reservation(False), cls.reservation(True)):
            raise Stop("AUTOPILOT_CLOSE_UNCONFIGURED")
        store = Artifacts(root, run["files"], run["counters"], document_caps(policy, run), checkpoint=lambda: None,
                          check=lambda: None, series_spent=run.get("series_spent"))
        if api.ni_lookup(root / cls.NAME) == "absent":
            incomplete = {"terminal": "HARD_STOP", "exit": 1, "code": "AUTOPILOT_CLOSE_INCOMPLETE"}
            return {"finalized": False, "phase": "NOT_STARTED", **runtime_projection(run, store, incomplete), **incomplete}
        raw = _read_created(root / cls.NAME, cls.LIMIT)
        doc = _decode(raw)
        cls.validate(doc, run, store)
        formal = None
        if doc["preflight"] is not None:
            formal = PreflightEvidence.read(store, doc["preflight"], run["schema"])["formal"]
            for event in doc["events"]:
                p = event["protection"]
                if (p["baseline_sha256"] != formal["baseline_sha256"] or p["files"] != formal["files"]
                        or p["status"] == "PASS" and not formal["configured"]
                        or p["status"] == "NOT_CONFIGURED" and formal["configured"]):
                    raise Stop("AUTOPILOT_CLOSE_INVALID")
        ownership = [r for r in run["outcomes"] if r["stage"] == "ownership" and r["terminal"] is None]
        if ownership and OwnedSession.read_ownership(store, ownership[0]["evidence"], run["schema"])["target_lock"] != doc["target_lock"]:
            raise Stop("AUTOPILOT_CLOSE_INVALID")
        if run["finalization"] == cls.reservation(True):
            TerminalReport.verify(root, run, doc, store)
        last = doc["events"][-1]
        result = dict(copy.deepcopy(last["result"]), finalized=False, phase=last["phase"],
                      formal_saves=copy.deepcopy(last["protection"]), closure_sha256=digest(raw),
                      formal_baseline_source=formal["source"] if formal is not None else None,
                      target_released=doc["target_lock"] is None or any(e["phase"] == "TARGET_RELEASED" for e in doc["events"]))
        proof = root / cls.RELEASE
        if api.ni_lookup(proof) != "absent":
            owner = run["run_owner"]
            if (last["phase"] != "RUN_RELEASE_INTENT" or api.ni_lookup(root / RunOwnership.NAME) != "absent"
                    or api.ni_file_id(root) != owner["root_identity"] or api.ni_file_id(proof) != owner["identity"]
                    or digest(_read_created(proof, owner["bytes"])) != owner["sha256"]):
                raise Stop("AUTOPILOT_OWNERSHIP_LOST")
            result.update(finalized=True, phase="RELEASED")
        elif last["phase"] != "FAILED":
            result.pop("details", None)
            result.update(terminal="HARD_STOP", exit=1, code="AUTOPILOT_CLOSE_INCOMPLETE",
                          classification={"kind": "HARD_STOP", "reason": "FACT:intent_ambiguous"})
        if (_read_created(root / cls.NAME, cls.LIMIT) != raw
                or _decode(_read_created(root / "run.json", RUN_LIMIT)) != run):
            raise Stop("AUTOPILOT_RUN_CHANGED")
        result.update(runtime_projection(run, store, result))  # S5a-4c: the recorded runtime of a run v3 (run v1 and v2: NOT_RUN), beside the closure's final result
        return result

    @staticmethod
    def recorded_restore(run, store):
        """(manifest, rows, record) of a launched run whose pending marker was removed after a verified restore, from its listed bytes; None for every other run (no runtime
        outcome document, or a marker that was retained). ValueError, Stop or KeyError when the run says its marker was removed and its evidence does not say so."""
        if run["schema"] != RUN_SCHEMA_V3:
            return None
        rows = {}
        for row in run["outcomes"]:
            rows.setdefault(row["stage"], row)
        launch, prepare = rows.get("runtime"), rows.get("runtime-prepare")
        if launch is None or not (launch["evidence"] or "").endswith("/runtime-outcome.json"):
            return None
        outcome = _decode(store.read(launch["evidence"]))
        if runtime_outcome_problem(outcome) is not None:
            raise ValueError("runtime outcome")
        if outcome["marker_disposition"] != "REMOVED_AFTER_VERIFIED_RESTORE":
            return None
        if prepare is None or prepare["terminal"] is not None:
            raise ValueError("runtime-prepare row")
        internal_outcome(store, "runtime-prepare", prepare["evidence"], run["schema"])  # the plan, the snapshot, the rows and the launch inputs agree
        prepared = _decode(store.read(prepare["evidence"]))
        manifest, rows_raw = _decode(store.read(prepared["files"]["manifest"])), store.read(prepared["files"]["rows"])
        record_raw = store.read(launch["evidence"].rsplit("/", 1)[0] + "/restore-record.json")
        record = _decode(record_raw)
        if (digest(record_raw) != outcome["restore_record_sha256"] or LaunchRestore.record_problem(record) is not None
                or LaunchRestore.manifest_problem(manifest) is not None or digest(rows_raw) != manifest["rows_sha256"]):
            raise ValueError("restore evidence")
        return manifest, _decode(rows_raw), record

    def restore_problem(self, restore):
        """ASTRA-11 at closure: the restore-aware checks of section 3.1 over the live instance, in their order (live restored bytes against the snapshot, live restored-path
        metadata against the frozen restore record, directory name sets, then the normalized preimage comparison and the ini), with the scope of the released lease. The fixed
        code of the first defect, else None."""
        p, (manifest, rows, record) = self.o.p, restore
        engine = LaunchRestore(p.target, manifest, rows, p.activity_scope(self.o.lease), check=lambda: None, ini=p.ini,
                               read_ini=lambda: api._dedicated_plain_file(p.target / "ModOrganizer.ini", api.NI_INI_LIMIT),
                               protected=[*p.formal.roots, api.DEFAULT_MO2, p.game])
        engine._deadline = engine._clock() + RESTORE_BUDGET
        return engine.verify_restored(record)

    def observe_target(self):
        """The closure's one observation of the target after release. A launched run whose marker was removed is compared restore-aware (ASTRA-11): its instance is the
        snapshot's with the restored files' own fresh metadata, so the raw preimage comparison cannot hold. Every other run, including a blocker that kept the marker (C-3), is
        compared against the raw preimage as before. A failed restore-aware check is HARD_STOP AUTOPILOT_TARGET_CHANGED whatever the owner is doing (ASTRA-11): a restore that
        does not hold is not an observation that owner activity could excuse, so it never goes through p.target_changed, which DEFERs when an owner process is active. With an
        owner active from the closure's first observation, that first DEFER is C-4's unobserved boundary; this failure then replaces it (RunClosure.outcome)."""
        p = self.o.p
        try:
            restore = self.recorded_restore(self.j.state, self.j.artifacts)
        except (Stop, ValueError, KeyError, TypeError, OSError, api.ModopsError):
            restore = False  # the run says its marker was removed and its bytes do not say so: not restored, as far as anyone can prove
        if restore is None:
            p.target_activity(self.o.lease, final=True)
        elif restore is False or self.restore_problem(restore) is not None:
            raise Stop("AUTOPILOT_TARGET_CHANGED")

    def launch_checks(self, run, result):
        """Rows C-1 and C-3 over the recorded result of a run v3: a recorded TRIAL_CODE_SIGNALS_ONLY that its rows do not re-derive is HARD_STOP AUTOPILOT_CLOSE_INVALID, and
        a recorded non-failure of a launched run beside a pending marker is inconsistent (the marker is removed only after a verified restore): HARD_STOP
        AUTOPILOT_LAUNCH_RESTORE_PENDING. The closure never touches the marker."""
        if run["schema"] != RUN_SCHEMA_V3:
            return result
        stop = None
        if run["outcomes"][-1]["terminal"] == "TRIAL_CODE_SIGNALS_ONLY" and runtime_signals_problem(run, self.j.artifacts) is not None:
            stop = Stop("AUTOPILOT_CLOSE_INVALID")
        elif (self.launched and result["terminal"] not in FINAL_FAILURES and (result["terminal"], result["code"]) != RESTORE_DEFER
              and api.launch_restore_pending(self.o.p.target)):
            stop = Stop("AUTOPILOT_LAUNCH_RESTORE_PENDING")
        return result if stop is None else self.outcome(result, stop, launched=self.launched, localize_busy=getattr(self, "localize_busy", False))

    def boundary_result(self, result, *, observe=False):
        # These two are the closure's own observations: only their Stops can be converted by C-4, judged on the recorded row (self.recorded), not on `result`.
        try:
            self.o.boundary()
        except Exception as exc:
            result = self.outcome(result, exc, launched=self.launched, localize_busy=getattr(self, "localize_busy", False), recorded=self.recorded)
        # One closure observation, after target release, also covers interference
        # during release. It runs even after a cooperative STOP/activity refusal.
        if observe:
            try:
                self.observe_target()
            except Exception as exc:
                result = self.outcome(result, exc, launched=self.launched, localize_busy=getattr(self, "localize_busy", False), recorded=self.recorded)
        return result

    def finish(self, *, error=None):
        o, j = self.o, self.j
        if (j._broken or j.state["terminal"] is None or j.state["active"] is not None
                or j.state["finalization"] not in (self.reservation(False), self.reservation(True)) or os.name != "nt"):
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")
        inspected = RunJournal.inspect(j.root, o.p.snapshot, o.p.policy, o.p.inputs)
        if inspected != _decode(j._head):
            raise Stop("AUTOPILOT_RUN_CHANGED")
        held = o.lease is not None and o.lease.phase in ("held", "installing", "installed")
        lock = ({"path": str(o.lease.path), "sha256": digest(o.lease.raw), "bytes": len(o.lease.raw),
                 "identity": copy.deepcopy(o.lease.identity)} if held else None)
        self.doc = {"schema": self.SCHEMA, "run_sha256": inspected["self_sha256"], "preflight": o.preflight_rel,
                    "target_lock": lock, "events": []}
        if o.reporting:
            self.doc["reports"] = None
        self.launched, self.recorded = runtime_launched(inspected), inspected["outcomes"][-1]
        self.localize_busy = localize_game_running(inspected, j.artifacts)
        result = self.outcome(self.recorded, error, launched=self.launched, localize_busy=getattr(self, "localize_busy", False), driver=True)  # `error` is the driver's own refusal: C-4 converts only what the closure observes
        result = self.launch_checks(inspected, result)
        protection, failed = self.protection()
        result = self.outcome(result, failed, completion=True, launched=self.launched, localize_busy=getattr(self, "localize_busy", False))
        o.closure_result, o.closure_protection = result, copy.deepcopy(protection)
        try:
            # STOP/activity/byte checks can change a provisional audit result,
            # but never prevent completion hashing or verified lock release.
            result = self.boundary_result(result)
            o.closure_result = result
            self.publish("PREPARED", result, protection)
            self.publish("TARGET_RELEASE_INTENT", result, protection)
            if held:
                o.lease.release()
            self.publish("TARGET_RELEASED", result, protection)
            protection, failed = self.protection()  # include interference during release
            result = self.outcome(result, failed, completion=True, launched=self.launched, localize_busy=getattr(self, "localize_busy", False))
            o.closure_result, o.closure_protection = result, copy.deepcopy(protection)
            result = self.boundary_result(result, observe=True)
            o.closure_result = result
            if o.reporting:
                self.doc["reports"] = TerminalReport.publish(self, result, protection)
            self.publish("RUN_RELEASE_INTENT", result, protection)
            o.run_lease.verify()
            proof = j.root / self.RELEASE
            if api.ni_lookup(proof) != "absent":
                raise Stop("AUTOPILOT_OWNERSHIP_LOST")
            # Atomic, NO replacement on Windows. The claim itself becomes the
            # receipt; there is no unowned post-release write or extra copy.
            os.rename(o.run_lease.path, proof)
            o.run_lease.phase = "released"
        except Exception as exc:
            # If ownership is gone or journal bytes drifted, even failure writes
            # are prohibited. Preserve the incomplete intent for inspection.
            o.closure_result = self.outcome(result, exc, launched=self.launched, localize_busy=getattr(self, "localize_busy", False))
            o.run_lease.verify()
            result = self.outcome(o.closure_result, Stop("AUTOPILOT_RELEASE_FAILED"), launched=self.launched, localize_busy=getattr(self, "localize_busy", False))
            self.publish("FAILED", result, protection)
            raise exc
        result = self.inspect(j.root, o.p.snapshot, o.p.policy, o.p.inputs)
        if not result["finalized"]:
            raise Stop("AUTOPILOT_RELEASE_FAILED")
        return result


class ResumeInspection:
    """Read-only historical inspection; the legacy name grants no execution.

    No lock reclamation, stage replay or install probe. Interruptions are final;
    even a clean boundary is status only and requires a new run to do more work.
    """
    DEFER_CODES = frozenset({"NO_OBSERVATION_OWNER_ACTIVE", "TOOLS_RUNNING", "LOOKUP_FAILED",
                             "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"}) | RUNTIME_DEFER_CODES

    @staticmethod
    def store(root, run, policy):
        def refuse():
            raise Stop("AUTOPILOT_INSPECTION_ONLY")
        return Artifacts(root, run["files"], run["counters"], document_caps(policy, run), checkpoint=refuse,
                         check=lambda: None, series_spent=run.get("series_spent"))

    @classmethod
    def inspect(cls, root, snapshot, policy, inputs):
        run = RunJournal.inspect(root, snapshot, policy, inputs)
        root = Path(root).resolve()
        def decision(action, code, *, interrupted=False, closure=None):
            terminal = "HARD_STOP_INTERRUPTED" if interrupted else "HARD_STOP"
            autonomy = api.toolkit_sibling("autonomy")
            facts = frozenset({"intent_ambiguous"}) if interrupted else frozenset()
            verdict = autonomy.classify(autonomy.Outcome("status", 1, code, (), facts))
            value = {"terminal": terminal, "exit": 1, "code": code,
                     "classification": {"kind": verdict.kind, "reason": verdict.reason}}
            # No fresh protection claim during read-only refusal. Retain all old
            # observations, explicitly followed by UNVERIFIED current protection.
            protections = copy.deepcopy(run["protections"])
            if closure is not None and "formal_saves" in closure:
                protections.append(copy.deepcopy(closure["formal_saves"]))
            prior = protections[-1] if protections else {}
            protections.append({"status": "UNVERIFIED", "baseline_sha256": prior.get("baseline_sha256"), "files": prior.get("files", 0)})
            store = cls.store(root, run, policy)
            settled = {k: closure[k] for k in ("terminal", "code")} if closure is not None and "terminal" in closure else None  # the closure's result, when there is one
            report = TerminalReport.project(run, store, value, protections, interrupted=interrupted,
                                            target_released=bool(closure and closure.get("target_released")), final=settled)
            if interrupted and api.ni_lookup(root / RunOwnership.NAME) != "absent":
                report["next_action"] = TerminalReport.CLAIM_CAVEAT + ". " + report["next_action"]
            advice = report["next_action"] if interrupted else TerminalReport.advice(dict(closure or value, terminal="DEFER"))
            return dict(value, action=action, eligible=False, finalized=False, **runtime_projection(run, store, settled), report=report, next_action=advice,
                        recorded_terminal=closure["terminal"] if closure else run["terminal"],
                        run_sha256=run["self_sha256"], counters=copy.deepcopy(run["counters"]))
        # This precedes closure/target access and applies to EVERY stage, including
        # the old nominally replay-safe ones and install-probe itself.
        if run["active"] is not None or run["terminal"] is None:
            return decision("FINAL", "HARD_STOP_INTERRUPTED", interrupted=True)
        closure = RunClosure.inspect(root, snapshot, policy, inputs)
        if not closure["finalized"]:
            return decision("FINAL", "HARD_STOP_INTERRUPTED", interrupted=True, closure=closure)
        if run["terminal"] not in ("DEFER", "STOPPED"):
            return decision("FINAL", "AUTOPILOT_FINAL", closure=closure)
        last = run["outcomes"][-1]
        if not (run["terminal"] == "STOPPED" and last["code"] == "STOPPED"
                or run["terminal"] == "DEFER" and last["code"] in cls.DEFER_CODES):
            return decision("FINAL", "AUTOPILOT_FINAL", closure=closure)
        if (closure["terminal"], closure["code"]) != (run["terminal"], last["code"]):
            return decision("FINAL", "AUTOPILOT_FINAL", closure=closure)
        if run["counters"]["attempts"] >= document_caps(policy, run)["attempts"]:
            return decision("REFUSE", "CAP_REACHED", closure=closure)
        # Historical clean-boundary classification only; never execution permission.
        return {"action": "CLEAN_BOUNDARY", "eligible": True, "authorizes_execution": False,
                "run_sha256": run["self_sha256"], "terminal": run["terminal"],
                "counters": copy.deepcopy(run["counters"]), "closure": closure}

SUMMARY_CODES = frozenset(TERMINAL_EXITS) | frozenset(SAFETY_FACTS) | frozenset({
    "HARD_STOP_INTERRUPTED", "FORMAL_BASELINE_INVALID", "FORMAL_BASELINE_SOURCE_MISMATCH", "ARCHIVE_CHANGED",
    "POLICY_ATTEMPTS_TOO_LOW", "LOOKUP_FAILED", "NO_OBSERVATION_OWNER_ACTIVE", "STAGE_DEFER", "TOOLS_RUNNING",
    "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED", "LOCALIZE_OWNER_ACTIVE", "FORMAL_BASELINE_MISMATCH", "FONT_ROW_MISMATCH",
    "PLAN_SEAL_REQUIRED", "PLAN_SEAL_STALE", "PLAN_SEAL_INVALID", "PLAN_SEAL_INVALIDATED", "PLAN_SEAL_MANUAL_SOURCE",
    "PLAN_SEAL_PROJECTION_MISMATCH", "PLAN_SEAL_PARENT_INVALID", "PLAN_SEAL_INTENT_UNRESOLVED", "PLAN_SEAL_CONTEXT_CONFLICT", "OWNER_ACTIVE",
    "EXTERNAL_EXPECTATION_MISSING", "EXTERNAL_FILE_RIGHTS", "EXTERNAL_FILE_SIZE", "EXTERNAL_FILE_IDENTITY",
    "EXTERNAL_FILE_SCAN", "EXTERNAL_FILE_NAME",
    "AUTOPILOT_OWNER_HANDOFF_INVALID", "AUTOPILOT_OWNER_SOURCE_INVALID",
    "FONT_SELECTION_CHANGED", "FONT_SELECTION_UNKNOWN", "FONT_STORE_UNAVAILABLE", "FONT_PATH_UNSAFE"}) | frozenset(TABLE_P.values()) | RUNTIME_CODES | RUNTIME_DEFER_CODES | frozenset("AUTOPILOT_" + name for name in (
    "ACCOUNTING_INVALID ACTIVITY_UNKNOWN ARGS_CONFLICT ARTIFACT_MISSING BASE_PLUGINS_UNKNOWN CLOSE_CHANGED CLOSE_EXCEPTION "
    "CLOSE_INCOMPLETE CLOSE_INVALID CLOSE_UNCONFIGURED COMMAND_EXIT_INVALID COMMAND_INVALID COMMAND_OUTPUT_LIMIT "
    "EVIDENCE_INVALID FACTS_INVALID FILE_CHANGED FILE_UNSAFE FINAL GAME_UNKNOWN GATE_INVALID GUARD_MISSING "
    "IDENTITY_INVALID INPUT_INVALID INPUTS_CHANGED INSPECTION_ONLY INTENT_AMBIGUOUS JOURNAL_UNUSABLE LAUNCH_RESTORE_PENDING LEDGER_INVALID "
    "NETWORK_INVALID OUTCOME_UNLISTED OWNERSHIP_INVALID OWNERSHIP_LOST PATH_UNSAFE PLATFORM_UNQUALIFIED "
    "POLICY_MISMATCH PREFLIGHT_INVALID PROCESS_CHECK_FAILED REBIND_INVALID RELEASE_FAILED REPORT_EXISTS "
    "REPORT_INVALID REPORT_LIMIT REPORT_MISSING REPORT_STACK_CHANGED REPORT_WRITE_FAILED RESOLUTION_INVALID "
    "ROOT_OVERLAP RUN_CHANGED RUN_EXISTS RUN_INVALID RUN_LOCKED RUN_NOT_EMPTY SAFETY_FACT SELECTION_CHANGED "
    "SERIES_LEDGER_INVALID SERIES_BINDING_INVALID STAGE_EXCEPTION STOP_UNREADABLE SYNTHESIS_CHANGED TARGET_CHANGED TARGET_LOCKED TARGET_PROTECTED UNLISTED_FILE"
).split())


def summary_document(result, *, series=False, observed=False):
    """Closed path-free projection: legacy v2, v3 for a spent-baseline run, or v4 for a single observed run (S5a-4c: the v2 keys plus runtime_reason; runtime is then one of
    RUNTIME_STATES with a reason that fits it, and TRIAL_CODE_SIGNALS_ONLY is exactly CODE_SIGNALS_ONLY). A v2 or v3 summary can only say NOT_RUN."""
    phase = "FINAL" if result.get("finalized") is True else result.get("phase")
    terminal = result.get("terminal") if phase in ("FINAL", "REFUSED") else None
    recorded = (result.get("recorded_terminal") if phase == "EXISTING" else "HARD_STOP" if phase == "INTERRUPTED" else None)
    code, exit_code = result.get("code"), result.get("exit")
    formal = result.get("formal_saves")
    source, reusable = result.get("formal_baseline_source"), result.get("run_reusable", False)
    details = _cap_fields(code, result.get("details")).get("details")
    if terminal in ("NOT_QUALIFIED", "UNKNOWN") and (code != terminal or details is None):
        raise Stop("AUTOPILOT_SUMMARY_INVALID")
    runtime, reason = result.get("runtime"), result.get("runtime_reason")
    bad_runtime = (runtime != "NOT_RUN" or reason is not None) if not observed else (
        series or runtime not in RUNTIME_STATES or not isinstance(reason, str) or reason not in RUNTIME_REASONS or runtime not in RUNTIME_REASONS[reason]
        or phase in ("FINAL", "REFUSED") and ((terminal == "TRIAL_CODE_SIGNALS_ONLY") != ((runtime, reason) == ("CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY"))
                                              or runtime in ("RESTORE_PENDING", "RESTORE_FAILED") and terminal not in FINAL_FAILURES
                                              and not (runtime == "RESTORE_PENDING" and (terminal, code) == RESTORE_DEFER)))
    if (phase not in ("FINAL", "REFUSED", "EXISTING", "INTERRUPTED") or code not in SUMMARY_CODES
            or type(exit_code) is not int or bad_runtime
            or type(result.get("finalized")) is not bool or type(reusable) is not bool
            or phase in ("FINAL", "REFUSED") and (terminal not in TERMINAL_EXITS or TERMINAL_EXITS[terminal] != exit_code)
            or phase == "EXISTING" and (recorded not in TERMINAL_EXITS or code != "AUTOPILOT_RUN_EXISTS" or exit_code != 3)
            or phase == "INTERRUPTED" and (code != "HARD_STOP_INTERRUPTED" or exit_code != 1)
            or reusable and (phase != "REFUSED" or not (terminal in ("DEFER", "STOPPED")
                             or series and terminal == code == "CAP_REACHED" and details is not None
                                and details["bound"] in SUMMARY_COUNTERS and details["limit"] == 0)
                             or code in SAFETY_FACTS or code == "AUTOPILOT_RUN_LOCKED")
            or code == "CAP_REACHED" and details is None
            or formal is not None and (not isinstance(formal, dict) or formal.get("status") not in
                                       ("PASS", "NOT_CONFIGURED", "CHANGED", "UNVERIFIED"))
            or source not in (None, "checkout", "known_folder", "environment", "none")):
        raise Stop("AUTOPILOT_SUMMARY_INVALID")
    counters = result.get("counters") if phase == "FINAL" else None
    if series and phase == "FINAL" and not valid_series_spent(counters):
        raise Stop("AUTOPILOT_SUMMARY_INVALID")
    return {"schema": SUMMARY_V4 if observed else "modops.autopilot-summary.v3" if series else "modops.autopilot-summary.v2",
            **({"counters": copy.deepcopy(counters)} if series else {}), **({"runtime_reason": reason} if observed else {}), "honesty": TerminalReport.HONESTY,
            "phase": phase, "terminal": terminal, "recorded_terminal": recorded, "exit": exit_code, "code": code,
            "runtime": runtime if observed else "NOT_RUN", "finalized": phase == "FINAL", "run_reusable": reusable, "details": details,
            "formal_saves": {"status": formal["status"]} if formal is not None else None, "formal_baseline_source": source}


def summary_guard(root, run, policy):
    """Build only from this run's validated, listed preflight; never inspect live saves."""
    rows = [r for r in run["outcomes"] if r["stage"] == "preflight" and r["terminal"] is None]
    if not rows:
        return None
    doc = PreflightEvidence.read(ResumeInspection.store(root, run, policy), rows[0]["evidence"], run["schema"])
    return api.argparse.Namespace(run=Path(doc["run"]), target=Path(doc["inputs"]["target"]), runtime_request=copy.deepcopy(run.get("runtime_request")),
        protected=[*((label, Path(path)) for label, path in doc["protected"]),
                   ("baseline folder", Path(doc["formal"]["path"]).parent),
                   *(("formal saves", Path(path)) for path in doc["formal"]["roots"])],
        formal_baseline_source=doc["formal"]["source"])


def refused_runtime(owned, stop):
    """The runtime fields of the refusal result of a run that asked for a launch (S5a-4c): the journal's, beside the refusal; a journal that cannot be read says what is
    certain, NOT_RUN when no runtime stage was reached and an unknown marker state when one was."""
    run = owned.j.state if owned.j is not None else None
    try:
        if run is None:
            return {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"}
        return runtime_projection(run, owned.j.artifacts, {"terminal": stop.terminal, "code": stop.code})
    except Exception:
        reached = runtime_launched(run) or (run.get("active") or {}).get("stage") in ("runtime", "runtime-feedback")
        return {"runtime": "RESTORE_PENDING", "runtime_reason": "MARKER_STATE_UNKNOWN"} if reached else {"runtime": "NOT_RUN", "runtime_reason": "NOT_REACHED"}


def _empty_run(run):
    try:
        path = checked_path(run, absent=True)
        return api.ni_lookup(path) == "absent" or not any(path.iterdir())
    except Exception:
        return False  # reuse information never overrides a path/protection refusal


def summary_destination(preflight, text, *, series=False):
    """Optional redacted CLI summary, never a second copy of private run evidence.

    The complete preflight guard (live or listed) and exclusive creation apply to
    every external summary. No weaker guard exists for early/inspection refusals.
    """
    path = checked_path(text, directory=False, absent=True)
    if path == preflight.run / "report.json":
        return None  # the canonical closure-bound JSON is already published
    def validate():
        plain_chain(path.parent)
        if api.ni_lookup(path) != "absent":
            raise Stop("AUTOPILOT_REPORT_EXISTS")
        args = api.argparse.Namespace(report=str(path))
        protected = [("run", preflight.run), ("target", preflight.target), *preflight.protected]
        roots = api.ni_named_roots([("report", path), *protected])
        api.ni_report_guard(args, "AUTOPILOT", roots, protected, [])
    validate()
    observed = declared_request(preflight) is not None  # a run that asked for a launch: summary v4 (it is never a series member)
    def publish(result):
        raw = canonical(summary_document(result, series=series, observed=observed))
        if len(raw) > 4096:
            raise Stop("AUTOPILOT_REPORT_LIMIT")
        validate()
        with api.ni_create(path) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if _read_created(path, 4096) != raw:
            raise Stop("AUTOPILOT_FILE_CHANGED")
    return publish


def refusal_guidance(stop, run, *, prerun, series_spent, nothing_written):
    """One reuse and next-action rule for preflight and pre-run staging refusals."""
    exhausted = (series_spent is not None and stop.terminal == stop.code == "CAP_REACHED"
                 and stop.details is not None and stop.details.get("bound") in SUMMARY_COUNTERS
                 and stop.details.get("limit") == 0)
    reusable = (prerun and (stop.terminal in ("DEFER", "STOPPED") or exhausted) and stop.code not in SAFETY_FACTS
                and stop.code != "AUTOPILOT_RUN_LOCKED" and not _baseline_retained(stop.details) and _empty_run(run))
    advice = TerminalReport.NEW_RUN if stop.terminal in ("DEFER", "STOPPED") else None
    if prerun:
        start = "Nothing was written" if nothing_written else "No run was started"
        ending = ("the same empty --run may be reused."
                  if reusable and series_spent is None else "use a new empty --run.")
        advice = {"DEFER": start + "; resolve the refusal (close MO2, the game and tools), then run again; " + ending,
                  "STOPPED": start + "; clear the requested STOP (<run>/STOP or the launcher's autopilot.stop), then run again; " + ending}.get(stop.terminal)
    if stop.code == "AUTOPILOT_RUN_LOCKED":
        advice = "another autopilot may be running this run; wait for it, or use a new empty --run."
    return reusable, advice


def run_downloads(run, downloads, target, trial, runtime, *, report=None, series_spent=None, observed_launch=False, series_ledger=None,
                  series_ledger_sha256=None, series_ledger_series=None, prior_qualification_sha256=None, owner_handoff_sha256=None, **test_seams):
    """Fresh execution or read-only status of an existing marked run. No resume.

    Fresh reports are closure-bound; no finalized result precedes verified release.
    Refusals/status may write one guarded external summary, never run evidence.
    No claim is reclaimed and no install probe is run. Early refusals have no
    complete destination guard and therefore cannot write a summary.
    """
    owned, summary, existing = None, None, False
    summary_error, canonical_only = "AUTOPILOT_SUMMARY_UNGUARDED", False
    def reported(result):
        if report is not None:
            if summary is None:
                if not (canonical_only and result["finalized"]):
                    result.update(summary="NOT_WRITTEN", summary_error=(
                        "AUTOPILOT_REPORT_CANONICAL_ONLY_FINAL" if canonical_only else summary_error))
            else:
                try:
                    summary(result)
                except Exception as exc:
                    # Optional output never replaces the invocation's outcome.
                    result.update(summary="NOT_WRITTEN", summary_error=getattr(exc, "code", "AUTOPILOT_REPORT_WRITE_FAILED"))
        return result
    try:
        if type(observed_launch) is not bool:
            raise Stop("AUTOPILOT_INPUT_INVALID")
        if observed_launch and series_spent is not None:  # P0: a launch run is never a series member; before the run exists
            raise Stop("AUTOPILOT_ARGS_CONFLICT")
        root = checked_path(run, absent=True)
        if series_spent is not None and (not valid_series_spent(series_spent) or api.ni_lookup(root) != "absent"):
            raise Stop("AUTOPILOT_SERIES_SPENT_INVALID")
        prior_qualification = None
        if prior_qualification_sha256 is not None:
            if observed_launch:
                raise Stop("AUTOPILOT_ARGS_CONFLICT")
            prior_qualification = prior_qualification_gate(run, downloads, target, trial, series_spent, prior_qualification_sha256,
                ledger=series_ledger, ledger_sha256=series_ledger_sha256, ledger_series=series_ledger_series)
        triplet = (series_ledger, series_ledger_sha256, series_ledger_series)
        if any(v is not None for v in triplet) and not all(v is not None for v in triplet):
            raise Stop("AUTOPILOT_SERIES_LEDGER_INVALID")
        if series_ledger is not None:  # the predecessor ledger of the series: only a series member has one, and a standing provider stop gates this run before anything is written
            if series_spent is None or observed_launch:
                raise Stop("AUTOPILOT_ARGS_CONFLICT")
            autonomy = api.toolkit_sibling("autonomy")
            policy = autonomy.load_policy(Path(autonomy.__file__).resolve().parents[1] / autonomy.POLICY_PATH)
            series_ledger = series_ledger_gate(series_ledger, series_spent, policy, sha256=series_ledger_sha256,
                                              series=series_ledger_series, runs_root=root.parent, run=root,
                                              downloads=downloads, target=target, trial=trial)
        owner_handoff = None
        if owner_handoff_sha256 is not None:
            if observed_launch or prior_qualification_sha256 is not None or series_ledger is None:
                raise Stop("AUTOPILOT_ARGS_CONFLICT")
            owner_handoff = owner_handoff_gate(run, downloads, target, trial, series_spent, owner_handoff_sha256,
                ledger=series_ledger, ledger_sha256=series_ledger_sha256, ledger_series=series_ledger_series)
        if api.ni_lookup(root / RUN_MARKER) != "absent":
            existing = True
            autonomy = api.toolkit_sibling("autonomy")
            snapshot = autonomy.status()
            toolkit = checked_path(Path(autonomy.__file__).resolve().parents[1])
            policy = autonomy.load_policy(toolkit / autonomy.POLICY_PATH)
            inputs = {"downloads": str(checked_path(downloads)), "target": str(checked_path(target)),
                      "trial": trial, "runtime": runtime}
            decision = ResumeInspection.inspect(root, snapshot, policy, inputs)
            if decision.get("code") == "HARD_STOP_INTERRUPTED":
                result = dict(decision, phase="INTERRUPTED", run_reusable=False)
            else:
                recorded = decision.get("recorded_terminal", decision["terminal"])
                carried = decision if "runtime" in decision else decision.get("closure", {})  # S5a-4c: the runtime of a run v3 as its journal records it
                result = {"finalized": False, "phase": "EXISTING", "terminal": recorded,
                          "recorded_terminal": recorded, "exit": 3, "code": "AUTOPILOT_RUN_EXISTS",
                          "runtime": carried.get("runtime", "NOT_RUN"), **({"runtime_reason": carried["runtime_reason"]} if "runtime_reason" in carried else {}),
                          "run_reusable": False, "report_path": str(root / "REPORT.md"),
                          "next_action": decision.get("next_action", TerminalReport.advice(dict(
                              decision.get("closure", {"code": "AUTOPILOT_RUN_EXISTS"}), terminal="DEFER")))}
            if report is not None:
                # An inspection refusal, even on this second consistency read,
                # goes to the outer write-free handler with its own code/exit.
                historical = RunJournal.inspect(root, snapshot, policy, inputs)
                guard = summary_guard(root, historical, policy)
                if guard is not None:
                    result.update(formal_saves={"status": "UNVERIFIED"}, formal_baseline_source=guard.formal_baseline_source)
                    try:
                        summary = summary_destination(guard, report)
                        canonical_only = summary is None
                    except Exception as exc:
                        summary_error = getattr(exc, "code", "AUTOPILOT_REPORT_WRITE_FAILED")
            return reported(result)
        owned = OwnedSession(run, downloads, target, trial, runtime, durable_close=True, reporting=True, series_spent=series_spent,
                             runtime_request=dict(OBSERVED_REQUEST) if observed_launch else None)
        if report is not None:
            try:
                summary = summary_destination(owned.p, report, **({"series": True} if series_spent is not None else {}))
                canonical_only = summary is None
            except Exception as exc:
                summary_error = getattr(exc, "code", "AUTOPILOT_REPORT_WRITE_FAILED")
                raise
        owned.series_ledger = series_ledger
        owned.prior_qualification = prior_qualification
        owned.owner_handoff = owner_handoff
        with owned:
            if summary is not None:
                try:
                    owned.j.artifacts.charge(4096)  # bounded optional output, reserved before product dispatch
                except Exception as exc:
                    raise owned.j.seal(exc, completion_check=owned.completion, input_check=owned.input_completion) from exc
            owned.driver(**test_seams).run()  # a run that passed Table P (P24) goes on through the pipeline into runtime-prepare, runtime and runtime-feedback
    except Exception as exc:
        if owned is None or not owned.closed or owned.result is None:
            stop = exc if isinstance(exc, Stop) else Stop(getattr(exc, "code", "AUTOPILOT_STAGE_EXCEPTION"))
            kept = None
            if owned is not None and owned.j is not None and owned.j.state["outcomes"]:
                prior = getattr(owned, "closure_result", owned.j.state["outcomes"][-1])
                error = getattr(owned, "closure_error", None)
                if (prior["terminal"] is None and isinstance(error, Stop)
                        and (error.terminal, error.exit_code) == ("ROLLBACK_FAILED", 5)):
                    # Binding may break the journal before its install row exists.
                    # Preserve the observed failure, without inventing a durable row.
                    autonomy = api.toolkit_sibling("autonomy")
                    facts = frozenset({SAFETY_FACTS[error.code]}) if error.code in SAFETY_FACTS else frozenset()
                    verdict = autonomy.classify(autonomy.Outcome("closure", 5, error.code, (), facts))
                    prior = {"terminal": "ROLLBACK_FAILED", "exit": 5,
                             "code": "AUTOPILOT_SAFETY_FACT" if facts else error.code,
                             "classification": {"kind": verdict.kind, "reason": verdict.reason}}
                if prior["terminal"] is not None:
                    kept = RunClosure.outcome(prior, stop)
                    details = copy.deepcopy(kept.get("details"))
                    if kept["terminal"] == "ROLLBACK_FAILED" and kept["code"] != "AUTOPILOT_SAFETY_FACT":
                        details = {**(details or {}), "after": stop.code}
                    stop = Stop(kept["code"], kept["terminal"], kept["exit"], details=details)
            prerun = not existing and (owned is None or owned.j is None)
            reusable, advice = refusal_guidance(stop, run, prerun=prerun, series_spent=series_spent,
                                                nothing_written=prerun and (owned is None or owned.run_lease.phase == "new"))
            result = {"finalized": False, "phase": "REFUSED", "terminal": stop.terminal, "exit": stop.exit_code,
                      "code": stop.code, "runtime": "NOT_RUN", "details": stop.details, "next_action": advice,
                      "run_reusable": reusable, **({"classification": kept["classification"]} if kept is not None else {})}
            if _baseline_retained(stop.details):
                result["next_action"] = TerminalReport.advice(result)
            if owned is not None:
                # Pre-mutation hashes are not completion evidence. Once a journal
                # exists, only the closure's own observation may be projected.
                formal = (owned.p.formal.last if owned.j is None else
                          getattr(owned, "closure_protection", {"status": "UNVERIFIED"}))
                result.update(formal_saves=copy.deepcopy(formal), formal_baseline_source=owned.p.formal.source)
                if declared_request(owned.p) is not None:
                    result.update(refused_runtime(owned, stop))
            return reported(result)
    result = dict(owned.result, report_path=str(owned.p.run / "REPORT.md"), run_reusable=False)
    if series_spent is not None and result.get("finalized") is True:
        # Use the final persisted journal, not an adapter's in-memory counters.
        try:
            final = RunJournal.inspect(owned.p.run, owned.p.snapshot, owned.p.policy, owned.p.inputs)
            result["counters"] = {k: final["counters"][k] for k in SUMMARY_COUNTERS + SERIES_REPORTED}
        except Exception as exc:
            # The run is already final; unreadable counters only forfeit the summary.
            # canonical_only is kept: the closure already published report.json.
            summary = None
            summary_error = getattr(exc, "code", "AUTOPILOT_RUN_INVALID")
    if result["terminal"] in ("DEFER", "STOPPED", "RATE_LIMITED"):
        result["next_action"] = TerminalReport.advice(result)
    return reported(result)


class OwnedSession:
    """Fresh, guarded bootstrap and lease scope for the downloads entry.

    Use as a context manager, then construct driver() inside it. The driver audit
    result is provisional until scope exit succeeds. durable_close opts into the
    reserved RunClosure protocol used by run_downloads; legacy compositions remain
    provisional. reporting adds immutable closure-bound reports. No orphan
    recovery or execution resume exists. BaseException retains both claims and
    the active intent; R5 forbids replay and reports a final interrupted refusal.
    """
    SCHEMA = "modops.autopilot-owned.v2"  # seal-bearing: written only after the projection of a current S5 seal
    SCHEMA_V1 = "modops.autopilot-owned.v1"  # historical (pre-S6a) runs: read-only validation, never a seal or authority

    def __init__(self, run, downloads, target, trial, runtime, *, durable_close=False, reporting=False, series_spent=None, runtime_request=None):
        # Exactly one real snapshot, with no caller-supplied authorization/guards.
        if type(durable_close) is not bool or type(reporting) is not bool or reporting and not durable_close:
            raise Stop("AUTOPILOT_INPUT_INVALID")
        self.reporting = reporting
        self.durable_close, self.result, self._closure_started = durable_close, None, False
        self.p = DownloadsPreflight.inspect(run, downloads, target, trial, runtime, series_spent=series_spent, runtime_request=runtime_request)
        # G4a (r5 5.1, 8): admitted at run start and not a launch run: the localization stages may follow, and the model environment is scrubbed once, here.
        self.localize, self.scrubbed = False, {}
        if runtime_request is None:
            self.localize = api.toolkit_sibling("autonomy").personal_use_admitted(self.p.snapshot, *self.p.policy)
            if self.localize:
                # r5 7.1: translated text is written into the run folder, so the run folder may not lie in a Git tree or the checkout
                if api.toolkit_sibling("trial_localization").git_tree_problem(self.p.run) is not None:
                    raise Stop("AUTOPILOT_ROOT_OVERLAP")
                self.scrubbed = scrub_model_environment()
        self.run_lease = RunOwnership(self.p)
        self.j, self.lease, self.preflight_rel, self.ownership_rel = None, None, None, None
        self.started, self.closed = False, False
        self.guard, self.recovery_guard = None, None  # S5a-4b: post-launch guard mode, and the exclusive recovery guard held through marker disposition

    def __enter__(self):
        if self.started or self.closed:
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        self.started = True
        try:
            self.bindings()
            for key in SUMMARY_COUNTERS:
                if self.p.caps[key] <= 0:
                    raise cap_reached(key, 0)
            # Include closure's reusable metadata slots BEFORE even the run claim.
            if self.durable_close:
                if os.name != "nt":
                    raise Stop("AUTOPILOT_PLATFORM_UNQUALIFIED")
                if (2 * RUN_LIMIT + len(RUN_MARKER_BYTES) + len(self.run_lease.raw)
                        + RunClosure.reservation(self.reporting)["bytes"] > self.p.caps["disk_bytes"]):
                    raise cap_reached("disk_bytes", self.p.caps["disk_bytes"])
            # Bind machine identity only on entry, before the first claim; construction stays inert.
            # NOT_QUALIFIED/UNKNOWN may still do non-launch work; launch qualification is a separate gate.
            self.p.supported_machine = observe_supported_machine(self.p)
            self.run_lease.acquire()
            require_no_stage_pending(self.p, action="startup")  # re-read after run ownership
            self.j = RunJournal.create(self.p.run, self.p.snapshot, self.p.policy, self.p.inputs,
                                       preflight=self.p.before_mutation, check=self.check, ownership=self.run_lease,
                                       finalization=self.durable_close, reporting=self.reporting, series_spent=self.p.series_spent,
                                       runtime_request=self.p.runtime_request)
            self.j.perform("preflight", lambda prefix: PreflightEvidence.publish(self.p, self.j.artifacts, prefix),
                           completion_check=self.p.completion, input_check=self.input_completion)
            self.preflight_rel = self.j.state["outcomes"][-1]["evidence"]
            self.lease = TargetOwnership(self.p, self.j.artifacts)
            # Detect contention read-only; only the sealed ownership stage may create a target lock.
            if api.ni_lookup(self.lease.path) != "absent":
                raise self.j.seal(Stop("AUTOPILOT_TARGET_LOCKED", "DEFER", 4),
                                  completion_check=self.completion, input_check=self.input_completion)
            self.bootstrap_files = copy.deepcopy(self.j.state["files"])
            return self
        except Exception as exc:
            # Terminal observations remain immutable. A close error is never
            # suppressed to return a successful driver result.
            self.close(error=exc)
            raise

    def acquire_target(self):
        if self.ownership_rel is not None or self.lease is None or self.lease.phase != "new":
            raise Stop("AUTOPILOT_OWNERSHIP_INVALID")
        seal = getattr(self.j.artifacts, "current_seal", None)
        if seal is None:
            raise Stop("PLAN_SEAL_REQUIRED")
        def claim(prefix):
            observe_supported_machine(self.p, self.p.supported_machine)
            self.before_mutation()
            stage_guard(self, "install_publish")
            seal.require_current_seal("ownership")
            require_no_stage_pending(self.p, action="acquisition")
            self.lease.acquire()
            require_no_stage_pending(self.p, action="acquisition")  # re-read after target ownership
            seal.require_current_seal("ownership")
            rel = prefix + "/ownership.json"
            self.j.artifacts.json(rel, {"schema": self.SCHEMA, "preflight": self.preflight_rel,
                "seal_sha256": seal.sha256, "run_owner": self.run_lease.binding(), "target_containers": self.target_containers(),
                "target_lock": {"path": str(self.lease.path), "sha256": digest(self.lease.raw),
                                "bytes": len(self.lease.raw), "identity": self.lease.identity}}, "ownership")
            return rel
        self.j.perform("ownership", claim, inputs=[self.preflight_rel, seal.binding_rel],
                       completion_check=self.completion, input_check=self.input_completion)
        self.ownership_rel = self.j.state["outcomes"][-1]["evidence"]
        self.bootstrap_files = copy.deepcopy(self.j.state["files"])

    @classmethod
    def read_ownership(cls, artifacts, rel, run_schema=None):
        doc = _decode(artifacts.read(rel))
        syn = api.toolkit_sibling("autonomy_synth")
        try:
            historical = isinstance(doc, dict) and doc.get("schema") == cls.SCHEMA_V1
            syn.obj(doc, ("schema", "preflight", "run_owner", "target_lock", "target_containers")
                    + (() if historical else ("seal_sha256",)))
            if not historical and (doc["schema"] != cls.SCHEMA or not api.toolkit_sibling("autonomy")._hex(doc["seal_sha256"])):
                raise ValueError("owned schema")
            preflight = PreflightEvidence.read(artifacts, doc["preflight"], run_schema)
            owner, lock = doc["run_owner"], doc["target_lock"]
            containers = doc["target_containers"]
            if (not isinstance(containers, dict) or not set(containers) <= {"modops", "modops/new-installs"}
                    or any(not isinstance(v, list) or len(v) != 2 or any(type(n) is not int or n < 0 for n in v)
                           for v in containers.values())):
                raise ValueError("owned target containers")
            syn.obj(owner, ("path", "sha256", "bytes", "identity", "root_identity"))
            syn.obj(lock, ("path", "sha256", "bytes", "identity"))
            if (owner["path"] != RunOwnership.NAME or lock["path"] != str(Path(preflight["inputs"]["target"]) / "modops/new-installs" / api.NI_LOCK)):
                raise ValueError("owned paths")
            for row in (owner, lock):
                if (not api.toolkit_sibling("autonomy")._hex(row["sha256"]) or type(row["bytes"]) is not int
                        or not 1 <= row["bytes"] <= 65536 or not isinstance(row["identity"], list) or len(row["identity"]) != 2
                        or any(type(v) is not int or v < 0 for v in row["identity"])):
                    raise ValueError("owned identity")
            if (not isinstance(owner["root_identity"], list) or len(owner["root_identity"]) != 2
                    or any(type(v) is not int or v < 0 for v in owner["root_identity"])):
                raise ValueError("owned root")
        except (ValueError, KeyError, TypeError, api.ModopsError):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
        return doc

    def check(self):
        if self.guard is not None:
            return self.guard.verify()
        self.run_lease.verify()
        if self.lease is not None and self.lease.phase in ("held", "installing", "installed"):
            self.lease.check()  # includes p.check, then the target-folder observation
        else:
            self.p.check()

    def target_containers(self):
        return {rel: self.lease.parents[str(self.p.target / rel)] for rel in sorted(self.lease.created_dirs)}

    def bindings(self):
        if self.guard is not None:  # post-launch: the launch rewrote the instance; the policy, consent and plugin-slot bindings were checked before the marker
            recheck = getattr(self.guard, "bindings", None)  # G4a: the localization guard re-runs the policy and consent comparison of r5 3.3 here
            if recheck is not None:
                recheck()
            return
        autonomy = api.toolkit_sibling("autonomy")
        if (autonomy.load_policy(self.p.toolkit / autonomy.POLICY_PATH)[0] != self.p.policy[0]
                or autonomy.load_consent(None)["consent_sha256"] != self.p.snapshot["consent_sha256"]
                or default_plugin_slots(self.p.game_data, self.p.tick) != self.p.defaults):
            raise Stop("AUTOPILOT_INPUTS_CHANGED")
        with offline_seven_zip():
            pass

    def boundary(self):
        self.check()
        self.bindings()

    def before_mutation(self):
        self.boundary()
        if self.preflight_rel is None:
            raise Stop("AUTOPILOT_GUARD_MISSING")
        result = self.j.protect(self.p, self.preflight_rel)
        check_supported_machine(self.p, final=self.guard is not None)
        return result

    def completion(self):
        return self.j.protect(self.p, self.preflight_rel, final=True)

    def input_completion(self):
        check_supported_machine(self.p, final=True)

    def driver(self, *, query_once=None, wait=None, runner=None, main=None, native=None, producer_script=None):
        if self.j is None or self.preflight_rel is None or self.closed:
            raise Stop("AUTOPILOT_GUARD_MISSING")
        driver = DownloadsDriver(self.j, self.p.policy, self.p.game_data, before_mutation=self.before_mutation,
            owner_active=self.p.owner_active, completion_check=self.completion, bootstrap=self,
            query_once=query_once, wait=wait, runner=runner, main=main, native=native, producer_script=producer_script)
        driver.a.series_ledger = getattr(self, "series_ledger", None)
        driver.a.prior_qualification = getattr(self, "prior_qualification", None)
        driver.a.owner_handoff = getattr(self, "owner_handoff", None)
        return driver

    def enter_guard(self, root, marker):
        """Post-launch guard mode (ASTRA-7) from the pending marker's write until the outcome is assessed: every cooperative guard of the journal, the stage wrapper,
        the artifact store and this session is replaced by the guard's bounded read-only check."""
        if self.guard is not None or self.j is None:
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")
        self.guard = self.j.guard = PostLaunchGuard(self, root, marker)
        return self.guard

    def enter_localize_guard(self):
        """G4a (r5 5.4): the localization stages run under a LocalizeGuard in BOTH slots, so none of the owner-activity DEFER sites is reached; the adapter observes the game itself."""
        if self.guard is not None or self.j is None:
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")
        self.guard = self.j.guard = LocalizeGuard(self)
        return self.guard

    def leave_guard(self):
        self.guard = None
        if self.j is not None:
            self.j.guard = None

    def release_runtime(self):
        """End of the closure (or of the session): leave guard mode and release the recovery guard. An abrupt end releases it with the process."""
        self.leave_guard()
        held, self.recovery_guard = self.recovery_guard, None
        if held is not None:
            held.release()

    def admit(self, driver):
        # This exact in-memory bootstrap only. A token/path on its own is NOT a
        # restart permission, and no old hardware/identify edge may be skipped.
        if (self.closed or driver.j is not self.j or driver.before_mutation != self.before_mutation
                or driver.owner_active != self.p.owner_active or driver.completion_check != self.completion
                or driver.game_data != self.p.game_data or self.j.state["active"] is not None
                or self.j.state["terminal"] is not None or self.j.state["files"] != self.bootstrap_files
                or [(r["stage"], r["evidence"], r["terminal"]) for r in self.j.state["outcomes"]] !=
                   [("preflight", self.preflight_rel, None)]):
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")
    def verify_bootstrap(self):
        doc = PreflightEvidence.read(self.j.artifacts, self.preflight_rel, self.j.state["schema"])
        self.boundary()
        if (self.j.state["run_owner"] != self.run_lease.binding() or doc["inputs"] != self.p.inputs
                or self.ownership_rel is not None or self.lease.phase != "new"):
            raise Stop("AUTOPILOT_OWNERSHIP_LOST")

    def installer_scope(self, trial, prefix):
        def bound(value):
            value["root"] = str(value["root"])
            self.j.artifacts.json(prefix + "/target-scope.json", {"schema": "modops.autopilot-target-scope.v1",
                "ownership": self.ownership_rel, "preflight": self.preflight_rel, "trial": value}, "install")
        return self.lease.installer_scope(trial, on_bound=bound)

    def close(self, *, error=None):
        if self.closed:
            return
        try:
            if self.durable_close and self.j is not None:
                if self._closure_started:
                    raise Stop("AUTOPILOT_CLOSE_CHANGED")
                self._closure_started = True
                self.closure_error = error
                self.leave_guard()  # the closure observes with the ordinary guards; a recorded failure outranks what they find (RunClosure.outcome)
                self.result = RunClosure(self).finish(error=error)
                self.closed = True
                return
            # No PID reclamation or best-effort removal. A partial/foreign claim is
            # retained; an error here blocks the caller from accepting a result.
            if self.lease is not None and self.lease.phase in ("held", "installing", "installed"):
                self.lease.release()
            if self.run_lease.phase == "held":
                self.run_lease.release()
            self.closed = True
        finally:
            self.release_runtime()
            restore_model_environment(self.scrubbed)
            self.scrubbed = {}

    def __exit__(self, kind, value, tb):
        if kind is not None and not issubclass(kind, Exception):
            return False  # actual interruption: preserve claims/active, do not pretend closure
        if self.durable_close and self._closure_started:
            return False  # preserve the first closure failure; never implicitly retry it
        self.close(error=value)
        return False


class DownloadsDriver:
    """Ordered fresh-run driver with durable edges, NOT a production entry point.

    Requires the caller's already-owned/preflighted journal, game Data and guards.
    OwnedSession supplies the exact guarded fresh bootstrap; bare compatibility
    callers still need their own guards. run_downloads owns final reporting.
    No resume is provided. A test callback is not authorization. Re-entry refuses.
    """
    def __init__(self, journal, policy, game_data, *, before_mutation, owner_active,
                 query_once=None, wait=None, runner=None, main=None, completion_check=None, bootstrap=None, native=None, producer_script=None):
        if (not isinstance(journal, RunJournal) or not callable(before_mutation) or not callable(owner_active)
                or completion_check is not None and not callable(completion_check)):
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.j, self.a = journal, journal.artifacts
        self.policy = api.toolkit_sibling("autonomy_synth").bound(policy)
        if (digest(self.policy[0]) != journal.state["policy_sha256"] or document_caps(self.policy, journal.state) != journal.caps):
            raise Stop("AUTOPILOT_POLICY_MISMATCH")
        self.inputs = copy.deepcopy(journal.state["inputs"])
        self.game_data = Path(game_data)
        self.before_mutation, self.owner_active = before_mutation, owner_active
        self.adapter = NexusAdapter(
            self.a, query_once=query_once, wait=wait,
            pending_check=lambda: require_no_stage_pending(self.bootstrap.p, action="acquisition")
            if self.bootstrap is not None else None)
        self.runner, self.main, self.completion_check = runner, main, completion_check
        self.bootstrap = bootstrap
        self.native, self.producer_script = native, producer_script  # S5a-4b test seams: the native session module, and the script a test substitutes for the producer

    runtime_gate = None  # set by ObservedRuntime: the authorization check the wrapper of a runtime stage runs before the bindings
    localize_gate = None  # G4a: set by LocalizeStages: the fresh personal-use check (r5 3.3) the wrapper of a localization stage runs first

    def stage(self, name, operation, *, inputs=(), validate=None, expected_install=None):
        if self.bootstrap is not None:
            self.bootstrap.check()
        evidence = None
        def guarded(prefix):
            nonlocal evidence
            if name in RUNTIME_GATED and self.runtime_gate is not None:
                self.runtime_gate()  # a policy or consent change before the marker is AUTONOMY_DISABLED (DG2), not the generic bindings mismatch
            if name in LOCALIZE_STAGES and self.localize_gate is not None:
                self.localize_gate()  # G4a: a change of the personal-use admission, the policy or the consent is AUTONOMY_DISABLED before the stage runs
            if self.bootstrap is not None:
                self.bootstrap.boundary()
                observe_supported_machine(self.bootstrap.p, self.bootstrap.p.supported_machine,
                                          final=self.bootstrap.guard is not None)
            if self.bootstrap is not None and name in ("acquire", "quarantine", "runtime"):
                require_no_stage_pending(self.bootstrap.p, action="launch" if name == "runtime" else "acquisition")
            if self.bootstrap is not None and STAGE_ENTRY_POINTS.get(name) in ("acquisition_cache_write", "install_publish"):
                stage_guard(self.bootstrap, STAGE_ENTRY_POINTS[name], activity=self.owner_active)   # AUTO-S0 repair (D6)
            seal = getattr(self.a, "current_seal", None)
            if name in PLAN_DEPENDENT_STAGES:
                # Active runtime/localization guards own activity and deadline handling.
                # Their boundary ran above; seal bindings still verify formal saves.
                if self.bootstrap is None or self.bootstrap.guard is None:
                    self.before_mutation()
                if seal is None:
                    raise Stop("PLAN_SEAL_REQUIRED")
                seal.require_current_seal(name)
            if self.bootstrap is not None and name in ("acquire", "quarantine", "runtime"):
                require_no_stage_pending(self.bootstrap.p, action="launch" if name == "runtime" else "acquisition")
            evidence = operation(prefix)
            if name in PLAN_DEPENDENT_STAGES:
                seal.require_current_seal(name)
            if self.bootstrap is not None:
                self.bootstrap.boundary()
                check_supported_machine(self.bootstrap.p, final=self.bootstrap.guard is not None)
            return evidence
        def postvalidate(out):
            if validate is not None:
                validate(dict(out, evidence=evidence))
        try:
            out = self.j.perform(name, guarded, inputs=inputs, validate=postvalidate,
                                 owner_active=self.owner_active, expected_install=expected_install, completion_check=self.completion_check,
                                 input_check=self.bootstrap.input_completion if self.bootstrap is not None else None)
        finally:
            # Post-launch guard mode ends when the outcome is assessed: at the end of runtime-feedback, or when the runtime stage ended on its blocker row.
            if self.bootstrap is not None and self.bootstrap.guard is not None and (name == "runtime-feedback" or self.j.state["terminal"] is not None):
                self.bootstrap.leave_guard()
        return out, self.j.state["outcomes"][-1]["evidence"]

    def document(self, rel):
        return _decode(self.a.read(rel))

    def run(self):
        j, a = self.j, self.a
        if j._broken:
            raise Stop("AUTOPILOT_JOURNAL_UNUSABLE")
        if j.state["terminal"] is not None:
            raise Stop("AUTOPILOT_FINAL")
        if self.bootstrap is not None:
            self.bootstrap.admit(self)
        elif j.state["active"] is not None or j.state["outcomes"] or a.files:
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")  # not an implicit restart/resume
        try:
            if self.bootstrap is not None:
                self.bootstrap.verify_bootstrap()
            return self._run()
        except Exception as exc:
            if j._broken or j.state["terminal"] is not None or j.state["active"] is not None:
                raise
            raise j.seal(exc, completion_check=self.completion_check,
                         input_check=self.bootstrap.input_completion if self.bootstrap is not None else None) from exc

    def _run(self):
        j, a = self.j, self.a
        target, runtime = self.inputs["target"], self.inputs["runtime"]
        captured_on, pins = j.state["captured_on"], self.policy[1]["owner_pins"]
        launch = j.state["schema"] == RUN_SCHEMA_V3  # a run that asked for an observed launch: Table A at the audit row, then the runtime stages
        _, hw_command = self.stage("hardware", lambda prefix: planning_command(
            a, "hardware", ["--mo2", target], prefix, prefix + "/hardware.json", main=self.main))
        hardware_rel = self.document(hw_command)["artifact"]

        def identify(prefix):
            owner_pins(pins)
            selection = getattr(a, "owner_handoff", None)
            if selection is None:
                identify_downloads(self.inputs["downloads"], self.adapter, a, prefix)
            else:
                expected = sealed_external_expectation(a.root.parent, selection, self.policy)
                path = checked_path(Path(self.inputs["downloads"]) / expected["handoff"]["archive_name"], directory=False)
                if plain_file(path).st_size != expected["size"]:
                    raise Stop("EXTERNAL_FILE_SIZE", "NEEDS_OWNER_ACTION", 3)
                observed = hash_download(path, expected["size"], a.check)
                if observed["sha256"] != expected["sha256"]:
                    raise Stop("EXTERNAL_FILE_IDENTITY", "NEEDS_OWNER_ACTION", 3)
                a.json(prefix + "/identify.json", [{"file": path.name, "path": str(path), "status": "NOT_FOUND", **observed}], "identify")
            return prefix + "/identify.json"
        _, identified_rel = self.stage("identify", identify)
        capture_paths = {}
        for mid in sorted({r["mod_id"] for r in self.document(identified_rel) if r["status"] == "IDENTIFIED"}):
            def capture_one(prefix):
                rel = f"{prefix}/captures/{mid}.json"
                capture_mod(mid, self.adapter, a, rel)
                return rel
            _, capture_paths[mid] = self.stage("capture", capture_one, inputs=[identified_rel])
        owner_route = "owner_supplied" in self.policy[1]["acquisition"]["routes"]
        def intake(prefix):
            intake_downloads(self.document(identified_rel), self.adapter, a, prefix, captured_on, pins,
                             captures={mid: self.document(rel) for mid, rel in capture_paths.items()}, owner_supplied=owner_route)
            return prefix + "/intake.json"
        _, intake_rel = self.stage("intake", intake, inputs=[identified_rel, *capture_paths.values()])
        candidate_edges = []
        for row in self.document(intake_rel):
            if row["status"] not in ("IDENTIFIED", "OWNER_SUPPLIED"):
                continue
            owner = row["status"] == "OWNER_SUPPLIED"
            cid = row["intake"]["id"]
            def quarantine(prefix):
                selection = getattr(a, "owner_handoff", None)
                if selection is None:
                    qpath = quarantine_copy(row, a, before_mutation=self.before_mutation)
                else:
                    a.owner_source = admit_handoff_source(a, selection, self.policy, self.inputs["trial"], captured_on,
                        before_mutation=self.before_mutation, runner=self.runner)
                    qpath = a.path(a.owner_source["owner_source"]["quarantine"]["path"])
                rel = prefix + "/quarantine.json"
                marker = qpath.parent / api.toolkit_sibling("autonomy_supply").MARKER
                a.json(rel, {"schema": "modops.autopilot-quarantine.v1", "candidate": cid,
                             "archive": qpath.relative_to(a.root).as_posix(), "marker": marker.relative_to(a.root).as_posix(),
                             **{k: row[k] for k in ("sha256", "md5", "size")}}, "quarantine")
                return rel
            _, quarantine_rel = self.stage("quarantine", quarantine, inputs=[intake_rel])
            gate_rel = None
            for pass_no in ((1,) if owner else (1, 2)):  # an owner-supplied archive has no identity rebind: its one pass is the whole gate
                def gate_one(prefix):
                    # The copy is disposable, but each pass rechecks its identity;
                    # do not use a cached success to skip a missing/changed copy.
                    internal_outcome(a, "quarantine", quarantine_rel)
                    gate_pass(row, self.adapter, a, prefix, self.policy, pass_no, runner=self.runner, font=self.font_context())
                    return f"{prefix}/gates/{cid}.{pass_no}.json"
                _, gate_rel = self.stage("gate", gate_one, inputs=[intake_rel, quarantine_rel] + ([gate_rel] if gate_rel else []))
                if self.document(gate_rel)["verdict"] == "EXCLUDE":
                    break
            def facts(prefix):
                inspect_facts(row, self.document(gate_rel), a, prefix, self.policy, runtime, font=self.font_context())
                return f"{prefix}/archive-facts/{cid}.json"
            _, facts_rel = self.stage("facts", facts, inputs=[intake_rel, gate_rel])
            candidate_edges.append((cid, gate_rel, facts_rel))

        def candidates():
            rows = {r["intake"]["id"]: r for r in self.document(intake_rel) if r["status"] in ("IDENTIFIED", "OWNER_SUPPLIED")}
            return ([{"id": cid, "intake": rows[cid]["intake"], "gate": self.document(g), "archive_facts": self.document(f)}
                     | ({"owner_source": rows[cid]["owner_source"]} if rows[cid]["status"] == "OWNER_SUPPLIED" else {})
                     for cid, g, f in candidate_edges], {cid: rows[cid]["requirements"] for cid in rows})
        synth_inputs = [hardware_rel, intake_rel, *[p for _, g, f in candidate_edges for p in (g, f)]]
        def synthesize_first(prefix):
            values, requirements = candidates()
            if not values:
                raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3)
            defaults = default_plugin_slots(self.game_data, a.check)
            req = planning_request(self.document(hardware_rel), self.policy, a.counters, defaults, runtime, [c["id"] for c in values],
                                   series_spent=a.series_spent)
            attempt = a.attempt()
            a.json(f"{prefix}/a{attempt}/default-plugins.json", defaults, "request")
            synthesize_attempt(a, attempt, req, values, requirements, self.policy, captured_on, namespace=prefix)
            return f"{prefix}/a{attempt}/catalogue.json"
        _, first_rel = self.stage("synthesize", synthesize_first, inputs=synth_inputs)
        first_prefix = first_rel.rsplit("/", 1)[0]
        request_rel = first_prefix + "/request.json"
        def resolve(prefix):
            resolve_candidates(a, self.document(first_rel), self.document(request_rel), pins, prefix,
                               on_update=j.bind_resolution, stop_on_terminal=False)
            return prefix + "/resolution.json"
        _, resolution_rel = self.stage("resolve", resolve, inputs=[first_rel, request_rel])

        def synthesize_second(prefix):
            values, requirements = candidates()
            req = dict(self.document(request_rel), exact_selection=self.document(resolution_rel)["selected"])
            attempt = a.attempt()
            synthesize_attempt(a, attempt, req, values, requirements, self.policy, captured_on, namespace=prefix)
            return f"{prefix}/a{attempt}/catalogue.json"
        def stable(out):
            def normalized(doc):
                value = copy.deepcopy(doc)
                for key in ("id", "facts_sha256"):
                    value["catalogue"].pop(key)
                return canonical(value)
            if normalized(out["document"]) != normalized(self.document(first_rel)):
                raise Stop("AUTOPILOT_SYNTHESIS_CHANGED")
        _, second_rel = self.stage("synthesize", synthesize_second,
                                   inputs=[*synth_inputs, first_rel, request_rel, resolution_rel], validate=stable)
        second_prefix = second_rel.rsplit("/", 1)[0]
        plan_sources = self.document(second_prefix + "/facts.json")["sources"]
        plan_inputs = [second_prefix + "/" + n for n in ("request.json", "facts.json", "catalogue.json")]
        plan_inputs += [second_prefix + "/sources/" + s["file"] for s in plan_sources]
        def select(prefix):
            request = selection_request(a)
            qualification_sha = qualification_reentry(request, getattr(a, "prior_qualification", None))
            rel = prefix + "/request.json"
            a.json(rel, request, "selection")
            stdout, stderr = _BoundedText(), _BoundedText()
            self.before_mutation()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                try:
                    code = (self.main or api.main)(["select-candidates", "--input", str(a.path(rel))])
                except SystemExit as exc:
                    code = exc.code
            a.check()
            proposal = _decode(stdout.getvalue().encode("utf-8"))
            proposal_rel = prefix + "/proposal.json"
            a.put(proposal_rel, stdout.getvalue().encode("utf-8"), "selection")
            if not isinstance(proposal, dict) or type(code) is not int:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            if code != 0 or proposal.get("status") != "SELECTED_UNSEALED":
                catalog = api.toolkit_sibling("autonomy_supply")._catalog()
                if (code != 3 or proposal.get("status") not in ("UNKNOWN", "NOT_QUALIFIED")
                        or proposal != catalog.select(api, request)):
                    raise Stop("AUTOPILOT_EVIDENCE_INVALID")
                raise Stop(proposal["status"], proposal["status"], 3, details={"qualification_sha256": qualification_sha})
            return a.json(prefix + "/selection.json", {"request": rel, "proposal": proposal_rel}, "selection").relative_to(a.root).as_posix()
        _, selection_rel = self.stage("selection", select, inputs=[hardware_rel, *plan_inputs])
        selected = self.document(selection_rel)
        def selected_guard(stage="selected-tools"):
            if stage == "selected-tools" or self.bootstrap is None:
                self.before_mutation()
            if stage == "selected-tools" and self.bootstrap is not None:
                stage_guard(self.bootstrap, "tool_provisioning", activity=self.owner_active)
            return selected_stage_bindings(a.root, stage, owned=self.bootstrap)
        def seal(prefix):
            refs = self.document(SELECTION_INPUTS).get("evidence")
            if not isinstance(refs, dict) or set(refs) != {"PREFLIGHTED", "MACHINE_BOUND", "BASELINE_READY"}:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            evidence = dict(refs, CANDIDATES_REVIEWED=second_rel)
            ledger = acq_ledger_open(a, self.policy, a.series_spent, getattr(a, "series_ledger", None))
            return prepare_selected_run(a, prefix, selected["request"], selected["proposal"], evidence,
                trial=self.inputs["trial"], baseline_root=api.seven_zip_root(), protected_roots=[target], guard=selected_guard, ledger=ledger)
        _, seal_rel = self.stage("selected-tools", seal, inputs=[selection_rel, selected["request"], selected["proposal"]])
        trial = None
        def project(prefix):
            for rel in plan_inputs:
                a.put(prefix + rel[len(second_prefix):], a.read(rel), "projection")
            args = api.argparse.Namespace(candidates=str(a.path(prefix + "/catalogue.json")),
                request=str(a.path(prefix + "/request.json")), hardware=str(a.path(hardware_rel)),
                facts=str(a.path(prefix + "/facts.json")), sources=str(a.path(prefix + "/sources/anchor").parent))
            raw = a.read(prefix + "/catalogue.json")
            cat, binding = api.plan_input(args.candidates, "candidates", allow_null=True, data=raw)
            context, _ = api.automated_plan_context(args, raw, cat, binding)
            document = api.project_selected_plan(self.document(selected["request"]),
                a.current_seal.require_current_seal("projection"), *context, api.plan_target(target), target)
            a.put(prefix + "/plan.json", api.plan_json_bytes(document), "projection")
            return a.json(prefix + "/projection.json", {"plan": prefix + "/plan.json",
                "seal_sha256": a.current_seal.sha256, "binding": seal_rel}, "projection").relative_to(a.root).as_posix()
        def projected(out):
            nonlocal trial
            artifact = self.document(out["evidence"])
            doc = self.document(artifact["plan"])
            trial = TrialStages(a, artifact["plan"], hardware_rel, target, self.inputs["trial"],
                                self.policy, before_mutation=self.before_mutation, owner_active=self.owner_active,
                                game=self.game_data.parent)
            trial.launch_follows = launch
            if self.localize_possible(doc):
                trial.localize_follows = j.localize_follows = True
        self.stage("projection", project, inputs=[seal_rel, selected["request"], selected["proposal"], hardware_rel, *plan_inputs],
                   validate=projected)
        bound_inputs = [seal_rel, *trial.paths.values(), *[trial.sources + "/" + s["file"] for s in plan_sources]]
        _, acquired = self.stage("acquire", lambda prefix: trial.acquire(prefix, main=self.main)["outcome"], inputs=bound_inputs)
        manifest_rel = self.document(acquired)["artifact"]
        if self.bootstrap is not None:
            self.bootstrap.acquire_target()
        def install(prefix):
            scope = self.bootstrap.installer_scope(trial, prefix) if self.bootstrap is not None else contextlib.nullcontext()
            with scope:
                observe = (lambda: self.bootstrap.p.target_activity(self.bootstrap.lease, deadline=self.j._deadline)) if self.bootstrap is not None else None
                return trial.install_trial(manifest_rel, prefix, main=self.main, observe_target=observe)["outcome"]
        _, installed = self.stage("install", install, inputs=[*bound_inputs, manifest_rel], expected_install=trial.install)
        receipt_rel = self.document(installed)["artifact"]
        def font_verify():
            problem = font_route_problem(self.policy[1], self.document(receipt_rel), trial.target, disk=True, tick=a.check)
            if problem is not None:
                raise Stop("FONT_ROW_MISMATCH", details={"reason": problem})
        font_verify()   # G4FA: the installed SWF set and the winning fontconfig equal one font row (written bytes re-read and hashed)
        def audit(prefix):
            started = time.monotonic()
            outcome = trial.audit(receipt_rel, prefix, main=self.main)["outcome"]
            if launch:  # the pre-audit budget of the producer is derived from this measurement (Table DG, rows DG5 and DG6)
                a.json(prefix + "/" + AUDIT_TIMING_NAME, {"elapsed_ms": max(1, int((time.monotonic() - started) * 1000))}, "audit")
            return outcome
        audited, audited_rel = self.stage("audit", audit, inputs=[*bound_inputs, manifest_rel, receipt_rel])
        font_verify()   # G4FA: and again after the audit
        done = {"plan": trial.paths["plan"], "manifest": manifest_rel, "receipt": receipt_rel, "intake": intake_rel, "resolution": resolution_rel}
        if launch and audited["terminal"] is None:  # A-3 / A-4: launchable, so the run goes on
            final = ObservedRuntime(self, trial, audited, audited_rel, receipt_rel).run()
            return dict(done, terminal=final["terminal"], exit=TERMINAL_EXITS[final["terminal"]])
        if j.localize_follows and audited["terminal"] is None:  # G4a: the audit row named the audit and went on; localize-close carries its terminal
            final = LocalizeStages(self, trial, audited, receipt_rel).run()
            return dict(done, terminal=final["terminal"], exit=TERMINAL_EXITS[final["terminal"]])
        return dict(done, terminal=audited["terminal"], exit=TERMINAL_EXITS[audited["terminal"]])

    def font_context(self):
        """Supply/facts font admission; launch uses only OWNER-DECISION-14's dedicated disposable trial."""
        o = self.bootstrap
        autonomy = api.toolkit_sibling("autonomy")
        launch = self.j.state["schema"] == RUN_SCHEMA_V3 or getattr(getattr(o, "p", None), "runtime_request", None) is not None
        admitted = isinstance(o, OwnedSession) and (launch or getattr(o, "localize", False))
        launch_trial = self._font_launch_trial() if admitted and launch else False
        open_ = (admitted and autonomy.font_gate_open(o.p.snapshot, *o.p.policy, launch=launch, launch_trial=launch_trial))
        ctx = api.toolkit_sibling("autonomy_supply").font_context(self.policy, open_)
        if ctx is not None:
            chosen = o.p.bound_font_row()
            ctx["rows"] = [r for r in ctx["rows"] if r.get("kind") == "local" and r.get("id") == chosen]
        return ctx

    def _font_launch_trial(self):
        """Check the existing ownership/preflight proof, not a new authority flag. Installation still binds a fresh
        plan-derived profile through TargetOwnership.bind_trial; pre-existing and formal profiles are never adopted."""
        o = self.bootstrap
        try:
            p, lease = o.p, o.lease
            if (o.j is not self.j or self.j.state["schema"] != RUN_SCHEMA_V3
                    or p.runtime_request != {"observed_launch": True} or p.runtime_refusal is not None
                    or not isinstance(lease, TargetOwnership) or lease.p is not p
                    or lease.phase not in ("held", "installed") or self.inputs != p.inputs
                    or self.policy != p.policy or str(p.target) != p.inputs["target"]):
                return False
            runtime_plan_check(p.runtime_plan, p.inputs)
            if (api.dedicated_overlap(p.target, p.runtime_plan["dedicated"]["real_instance"])
                    or not p.formal.configured or not p.formal.roots
                    or any(api.dedicated_overlap(p.target, path) for path in p.formal.roots)):
                return False
            if lease.phase == "held":
                if lease.bound is not None:
                    return False
            else:
                bound = lease.bound
                profile = f"{p.inputs['trial']} -nm-{bound['install_id']}"
                if (bound["profile"] != profile or bound["allowed"]["profiles"] != [profile]
                        or profile in lease.entries["profiles"]):
                    return False
            lease.check()
            return self.localize_gate_problem(o) is None
        except (AttributeError, KeyError, TypeError, ValueError, OSError, api.ModopsError):
            return False

    def localize_possible(self, plan):
        """r5 4.1: personal use admitted at run start and still now (the same policy and consent), not a launch run, run schema not v3, and at least one planned item."""
        o = self.bootstrap
        if (o is None or not getattr(o, "localize", False) or self.j.state["schema"] == RUN_SCHEMA_V3 or self.localize_gate_problem(o) is not None):
            return False
        return bool(plan.get("acquisition"))

    @staticmethod
    def localize_gate_problem(o):
        """None while the fresh status still admits the personal-use translation for this exact run; else the reason (the stage wrapper turns it into AUTONOMY_DISABLED)."""
        autonomy = api.toolkit_sibling("autonomy")
        try:
            snapshot = autonomy.status()
            raw, policy = autonomy.load_policy(o.p.toolkit / autonomy.POLICY_PATH)
        except (autonomy.AutonomyPolicyError, OSError, ValueError, KeyError, TypeError):
            return "STATUS_UNREADABLE"
        if not autonomy.personal_use_admitted(snapshot, raw, policy):
            state = snapshot.get("code_paths", {}).get("localization_admission", {}) if isinstance(snapshot, dict) else {}
            return str(state.get("reason", "NOT_ADMITTED")) if isinstance(state, dict) and state.get("honoured") is not True else "NOT_ADMITTED"
        if snapshot.get("policy_sha256") != o.j.state["policy_sha256"] or snapshot.get("consent_sha256") != o.j.state["consent_sha256"]:
            return "POLICY_OR_CONSENT_CHANGED"
        return None


# ---------------------------------------------------------------- G4a: zh-TW localization in the automatic run (DESIGN-G4 r5; build only, nothing is installed)
# Four internal stages follow a clean or incomplete audit of a run that is not a launch run, only while the owner's personal-use clause is admitted
# (autonomy.personal_use_admitted): localize-queue, localize-translate (one per table), localize-build and localize-close. The text is made only by the owner's
# loopback sidecar; the isolated artifact is labelled QUALITY_UNVERIFIED, nothing reaches the trial, and the run ends exactly as it would have without localization.
LOCALIZE_OWNER_ACTIVE = "LOCALIZE_OWNER_ACTIVE"  # r5 5.6: the closure code of a game still running; non-retryable. Switching to the plain retryable code is the line in RunClosure.outcome.
LOCALIZE_SCHEMAS = {stage: "modops.autopilot-localize-" + stage.split("-", 1)[1] + ".v1" for stage in LOCALIZE_STAGES}
LOCALIZE_REASONS = frozenset({"QUEUE_EMPTY", "RULES_UNAVAILABLE", "SIDECAR_UNAVAILABLE", "SIDECAR_IDENTITY", "SIDECAR_LOST", "SERVER_CHANGED", "GAME_RUNNING",
                              "TIME_CAP", "FONT_SELECTION_MISSING", "FONT_NOT_QUALIFIED", "FORMAL_BASELINE_UNCONFIGURED", "TRANSLATION_INCOMPLETE", "BUILD_REFUSED"})
LOCALIZE_STATES = {"localize-queue": ("QUEUED", "NOT_ADMITTED"), "localize-translate": ("TRANSLATED", "NOT_ADMITTED"), "localize-build": ("BUILT", "NOT_ADMITTED"),
                   "localize-close": ("BUILT_NOT_INSTALLED", "NOT_ADMITTED", "NOT_APPLICABLE")}   # ADMITTED is reserved for G4b
LOCALIZE_KEYS = {
    "localize-queue": ("schema", "state", "reason", "basis", "queue_sha256", "rows", "files", "rules_sha256", "font_selection_sha256", "policy_sha256",
                       "consent_sha256", "amendment_section_sha256", "flag", "sidecar", "models_stat_sha256", "queue", "manifest", "tables", "gaps"),
    "localize-translate": ("schema", "state", "reason", "table", "file", "rows", "validated", "remaining", "requests", "seconds", "prompt_tokens",
                           "completion_tokens", "part", "part_sha256"),
    "localize-build": ("schema", "state", "reason", "label", "files", "manifest_sha256", "font"),
    "localize-close": ("schema", "state", "reason", "audit_terminal", "gaps")}
LOCALIZE_SIDECAR_KEYS = ("url", "model_path", "build_info", "n_ctx", "weights_sha256", "chat_config_sha256")
# Every HARD_STOP code a localization stage can raise itself; each must be a listed summary code (a code outside SUMMARY_CODES leaves the run without a summary).
LOCALIZE_HARD_STOP_CODES = frozenset({"FORMAL_BASELINE_MISMATCH", "FONT_ROW_MISMATCH", "FONT_SELECTION_CHANGED", "FONT_SELECTION_UNKNOWN",
                                      "FONT_STORE_UNAVAILABLE", "FONT_PATH_UNSAFE", "AUTOPILOT_OUTCOME_UNLISTED", "AUTOPILOT_EVIDENCE_INVALID", "AUTOPILOT_REPORT_STACK_CHANGED",
                                      "AUTOPILOT_COMMAND_EXIT_INVALID", "AUTOPILOT_REPORT_MISSING", "AUTOPILOT_UNLISTED_FILE", "AUTOPILOT_COMMAND_OUTPUT_LIMIT",
                                      "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_GUARD_MISSING", "AUTOPILOT_INTENT_AMBIGUOUS", "AUTOPILOT_RUN_CHANGED", "AUTOPILOT_ROOT_OVERLAP",
                                      "AUTOPILOT_REPORT_INVALID"})
LOCALIZE_REQUEST_SECONDS = 300      # per request (r5 5.5)
LOCALIZE_TOKEN_CAP = 4096           # the output budget of one request, and the bound the batches are sized to
LOCALIZE_TOKENS_PER_ROW = 64        # the id, the JSON wrapper and the separators of one answered row
LOCALIZE_TOKENS_PER_CHAR = 2        # an upper estimate of the zh-TW output tokens for one source character
LOCALIZE_TOKEN_BASE = 256
LOCALIZE_MARGIN_SECONDS = 120       # the stage deadline must keep this much beyond one request
LOCALIZE_RUN_SECONDS = 4 * 3600     # the run-level cap, summed from the listed translate evidence
LOCALIZE_BATCH_ROWS = 20
LOCALIZE_BATCH_CHARS = 8000
LOCALIZE_TRANSLATE_RE = re.compile(r"stages/[0-9]{5}-localize-translate/localize-translate\.json")
LOCALIZE_CLOSE_RE = re.compile(r"stages/[0-9]{5}-localize-close/localize-close\.json")
LOCALIZE_MODEL_ENV = ("MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR")


def model_environment_names(environ=None):
    environ = os.environ if environ is None else environ
    return sorted(name for name in environ if name.upper().startswith("MODOPS_LLM_") or name.upper() in LOCALIZE_MODEL_ENV)


def scrub_model_environment():
    """r5 5.1: no model configuration may reach a localization stage. Removes MODOPS_LLM_* and the System-One URL and folder variables and sets
    MODOPS_NO_MODEL_CONFIG=1 (MODOPS_LOCAL_SETTINGS stays: it is the launcher's route to the sidecar). Returns the previous values for restore_model_environment."""
    previous = {name: os.environ.get(name) for name in [*model_environment_names(), "MODOPS_NO_MODEL_CONFIG"]}
    for name in model_environment_names():
        del os.environ[name]
    os.environ["MODOPS_NO_MODEL_CONFIG"] = "1"
    return previous


def restore_model_environment(previous):
    for name, value in previous.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def localize_document_problem(stage, doc):
    """None when `doc` is a well-formed evidence document of `stage` (closed keys, enums, hex digests, bounded lists); else a short reason."""
    if not isinstance(doc, dict) or set(doc) != set(LOCALIZE_KEYS[stage]) or doc.get("schema") != LOCALIZE_SCHEMAS[stage]:
        return "keys"
    hexed = lambda v: isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) is not None
    maybe_hex = lambda v: v is None or hexed(v)
    if doc["state"] not in LOCALIZE_STATES[stage]:
        return "state"
    if (doc["state"] == "NOT_ADMITTED") != (doc["reason"] in LOCALIZE_REASONS) or doc["state"] != "NOT_ADMITTED" and doc["reason"] is not None and stage != "localize-close":
        return "reason"
    if stage == "localize-queue":
        sidecar = doc["sidecar"]
        if (doc["basis"] != "OWNER_PERSONAL_USE" or doc["flag"] is not True or not all(maybe_hex(doc[k]) for k in (
                "queue_sha256", "rules_sha256", "font_selection_sha256", "policy_sha256", "consent_sha256", "amendment_section_sha256", "models_stat_sha256"))
                or type(doc["rows"]) is not int or not 0 <= doc["rows"] <= 10000 or type(doc["files"]) is not int or doc["files"] < 0
                or not (sidecar is None or isinstance(sidecar, dict) and set(sidecar) == set(LOCALIZE_SIDECAR_KEYS))
                or not (doc["queue"] is None or isinstance(doc["queue"], str)) or not (doc["manifest"] is None or isinstance(doc["manifest"], str))
                or not isinstance(doc["tables"], list) or len(doc["tables"]) > 256
                or any(not isinstance(t, dict) or set(t) != {"file", "rows"} or not isinstance(t["file"], str) or type(t["rows"]) is not int or t["rows"] < 1
                       for t in doc["tables"])
                or doc["state"] == "QUEUED" and sum(t["rows"] for t in doc["tables"]) != doc["rows"]):
            return "queue"
        if doc["state"] == "QUEUED" and (not doc["tables"] or doc["queue"] is None or doc["manifest"] is None or sidecar is None or not all(
                hexed(doc[k]) for k in ("queue_sha256", "rules_sha256", "font_selection_sha256", "policy_sha256", "consent_sha256", "amendment_section_sha256"))):
            return "queued"
    elif stage == "localize-translate":
        if (type(doc["table"]) is not int or doc["table"] < 1 or not isinstance(doc["file"], str) or type(doc["rows"]) is not int or doc["rows"] < 0
                or type(doc["validated"]) is not int or not 0 <= doc["validated"] <= doc["rows"] or not isinstance(doc["remaining"], list)
                or any(not isinstance(v, str) for v in doc["remaining"]) or len(doc["remaining"]) > doc["rows"]
                or type(doc["requests"]) is not int or doc["requests"] < 0 or not isinstance(doc["seconds"], (int, float)) or isinstance(doc["seconds"], bool)
                or doc["seconds"] < 0 or any(type(doc[k]) is not int or doc[k] < 0 for k in ("prompt_tokens", "completion_tokens"))
                or not (doc["part"] is None or isinstance(doc["part"], str)) or not maybe_hex(doc["part_sha256"]) or (doc["part"] is None) != (doc["part_sha256"] is None)):
            return "translate"
        if doc["state"] == "TRANSLATED" and (doc["validated"] + len(doc["remaining"]) != doc["rows"] or (doc["part"] is None) != bool(doc["remaining"])):
            return "translated"
    elif stage == "localize-build":
        if (doc["label"] != "QUALITY_UNVERIFIED" or not maybe_hex(doc["manifest_sha256"]) or not isinstance(doc["files"], list) or len(doc["files"]) > 1024
                or any(not isinstance(f, dict) or set(f) != {"path", "bytes", "sha256"} or not isinstance(f["path"], str) or type(f["bytes"]) is not int
                       or not hexed(f["sha256"]) for f in doc["files"]) or not (doc["font"] is None or isinstance(doc["font"], dict))):
            return "build"
    else:
        if (doc["audit_terminal"] not in ("TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDIT_INCOMPLETE") or not isinstance(doc["gaps"], list)
                or len(doc["gaps"]) > 600 or any(not isinstance(g, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}(:[A-Z][A-Z0-9_]{0,63})?", g) for g in doc["gaps"])
                or doc["state"] == "NOT_ADMITTED" and "LOCALIZATION_NOT_ADMITTED:" + str(doc["reason"]) not in doc["gaps"]):
            return "close"
        if doc["state"] != "NOT_ADMITTED" and doc["reason"] is not None:
            return "close reason"
    return None


def localize_evidence_check(artifacts, stage, doc, evidence_rel):
    """The closed read-back of one localization evidence document. Returns the audit terminal for localize-close (the row carries it), else None."""
    problem = localize_document_problem(stage, doc)
    if problem is not None:
        raise ValueError("localize evidence " + problem)
    if not re.fullmatch(r"stages/[0-9]{5}-" + stage + "/" + stage + r"\.json", evidence_rel):
        raise ValueError("localize evidence path")
    return doc["audit_terminal"] if stage == "localize-close" else None


def localize_game_running(run, store):
    """r5 5.6: True when the run launched nothing and its localize-close row recorded NOT_ADMITTED(GAME_RUNNING). Any unreadable evidence is False."""
    try:
        rows = [row for row in run["outcomes"] if row["stage"] == "localize-close"]
        if not rows or runtime_launched(run):
            return False
        doc = _decode(store.read(rows[-1]["evidence"]))
        return localize_document_problem("localize-close", doc) is None and (doc["state"], doc["reason"]) == ("NOT_ADMITTED", "GAME_RUNNING")
    except (Stop, ValueError, KeyError, TypeError, OSError, api.ModopsError):
        return False


FONT_DISK_LIMIT = 32 << 20


def font_route_problem(policy, receipt, target, *, disk=True, tick=None):
    """None, or a short reason (G4FA, DESIGN-G4FA r5 5.4): the installed trial of one install receipt holds either no .swf or .gfx file, or exactly the SWF set of one policy
    font row and, by receipt priority, that row's pinned fontconfig. With `disk` every file the check relied on is also re-read from the target MO2 folder (bounded,
    plain files only) and re-hashed, so a change after the install is found here. The caller turns a reason into the HARD_STOP FONT_ROW_MISMATCH."""
    autonomy = api.toolkit_sibling("autonomy")
    reason, used = autonomy.font_receipt_problem(autonomy.font_rows(policy), receipt)
    if reason is not None or not disk:
        return reason
    for folder, rel, sha in used:
        if tick is not None:
            tick()
        try:
            raw = _read_created(Path(target) / "mods" / folder / Path(*rel.split("/")), FONT_DISK_LIMIT)
        except (OSError, Stop):
            return "DISK_READ"
        if digest(raw) != sha:
            return "DISK_HASH"
    return None


class LocalizeGuard:
    """r5 5.4: the guard of the localization stages, installed in BOTH OwnedSession.guard and RunJournal.guard, so none of the owner-activity DEFER sites of
    DownloadsPreflight is reached. verify() keeps the run claim, the target lock, the run.json head and the STOP controls (STOPPED, or AUTOPILOT_STOP_UNREADABLE);
    owner activity is not raised here (the adapter observes it and ends the stage NOT_ADMITTED(GAME_RUNNING)) and the stage deadline is a recorded fact
    (each stage maps it to NOT_ADMITTED(TIME_CAP)). bindings() re-runs the policy and consent comparison of r5 3.3, which OwnedSession.bindings skips under a guard."""

    def __init__(self, owned):
        self.o = owned
        self.facts = {"deadline_exceeded": False}

    def verify(self):
        o, j = self.o, self.o.j
        o.run_lease.verify()
        if o.lease is not None:
            o.lease.verify_lock()
        try:
            head = _read_created(j.root / "run.json", RUN_LIMIT)
        except (OSError, Stop):
            raise Stop("AUTOPILOT_RUN_CHANGED") from None
        if j._head is None or head != j._head:
            raise Stop("AUTOPILOT_RUN_CHANGED")
        check_stops(o.p.run, o.p.launcher_stop)
        if j._deadline is not None and time.monotonic() > j._deadline:
            self.facts["deadline_exceeded"] = True

    def bindings(self):
        problem = DownloadsDriver.localize_gate_problem(self.o)
        if problem is not None:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details={"localization_admission": problem})


class LocalizeAbort(Exception):
    """One localization stage ends NOT_ADMITTED(reason): a normal outcome (the stage is PASS and the run continues), never a failure."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class LocalizeStages:
    """The four localization stages of one run (r5 4). Everything that talks to a model or runs the localization commands is here; the commands run in-process
    through api.main with the report-stack isolation of _command, and the in-process token of trial_localization is set only around those calls."""

    def __init__(self, driver, trial, audited, receipt_rel):
        owned = driver.bootstrap
        if not isinstance(owned, OwnedSession) or owned.j is not driver.j:
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.d, self.o, self.p, self.j, self.a, self.trial = driver, owned, owned.p, driver.j, driver.a, trial
        self.audited, self.receipt_rel = audited, receipt_rel
        self.audit_terminal = audited["code"]
        self.tl = api.toolkit_sibling("trial_localization")
        self.sysone = api.toolkit_sibling("system_one_client")
        self.client = self.identity = self.models_stat = None
        self.queue_rows = None
        self.docs = {}
        driver.localize_gate = self.gate

    # ---- the run
    def gate(self):
        problem = DownloadsDriver.localize_gate_problem(self.o)
        if problem is not None:
            raise Stop("AUTONOMY_DISABLED", "AUTONOMY_DISABLED", 3, details={"localization_admission": problem})

    def run(self):
        d = self.d
        self.o.enter_localize_guard()
        try:
            t = self.trial
            sources = [f"{t.sources}/{row['file']}" for row in _decode(self.a.read(t.paths["facts"]))["sources"]]
            base = [*t.paths.values(), *sources, self.receipt_rel]
            _, queue_rel = d.stage("localize-queue", self.queue, inputs=base)
            queue = self.docs["queue"] = _decode(self.a.read(queue_rel))
            parts, translate_rels = [], []
            if queue["state"] == "QUEUED":
                for number, table in enumerate(queue["tables"], 1):
                    _, rel = d.stage("localize-translate", lambda prefix, n=number, tab=table: self.translate(prefix, n, tab, queue),
                                     inputs=[queue_rel, queue["queue"], queue["manifest"], *translate_rels])
                    translate_rels.append(rel)
                    doc = _decode(self.a.read(rel))
                    if doc["state"] != "TRANSLATED" or doc["remaining"]:
                        break   # the build is all-or-nothing: no later table is translated once one is left incomplete (L2F5)
                    parts.append(doc)
            self.docs["translate"] = [_decode(self.a.read(r)) for r in translate_rels]
            built_rel = None
            if queue["state"] == "QUEUED" and len(parts) == len(queue["tables"]):
                _, built_rel = d.stage("localize-build", lambda prefix: self.build(prefix, queue, parts), inputs=[queue_rel, queue["queue"], queue["manifest"], *translate_rels,
                                       *[p["part"] for p in parts if p["part"]]])
                self.docs["build"] = _decode(self.a.read(built_rel))
            last = [r for r in (queue_rel, *translate_rels, built_rel) if r]
            out, close_rel = d.stage("localize-close", self.close, inputs=last)
            return out
        finally:
            self.o.leave_guard()
            d.localize_gate = None

    # ---- shared helpers
    def blank(self, stage, state, reason, **fields):
        doc = {"schema": LOCALIZE_SCHEMAS[stage], "state": state, "reason": reason}
        if stage == "localize-queue":
            doc.update(basis="OWNER_PERSONAL_USE", queue_sha256=None, rows=0, files=0, rules_sha256=None, font_selection_sha256=None, policy_sha256=None,
                       consent_sha256=None, amendment_section_sha256=None, flag=True, sidecar=None, models_stat_sha256=None, queue=None, manifest=None, tables=[], gaps=[])
        elif stage == "localize-translate":
            doc.update(table=0, file="", rows=0, validated=0, remaining=[], requests=0, seconds=0, prompt_tokens=0, completion_tokens=0, part=None, part_sha256=None)
        elif stage == "localize-build":
            doc.update(label="QUALITY_UNVERIFIED", files=[], manifest_sha256=None, font=None)
        doc.update(fields)
        return doc

    def write(self, prefix, stage, doc):
        problem = localize_document_problem(stage, doc)
        if problem is not None:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID", details={"cause": "LOCALIZE_" + problem.upper()})
        rel = f"{prefix}/{stage}.json"
        self.a.json(rel, doc, stage)
        return rel

    def begin_stage(self):
        """The guard's deadline fact belongs to one stage: it is cleared when a stage's operation starts, so an overrun is charged to the stage that overran (L2F1).
        Every stage entry also re-hashes the installed font-library files (G4FA): a change after the audit is the HARD_STOP FONT_ROW_MISMATCH."""
        if self.o.guard is not None:
            self.o.guard.facts["deadline_exceeded"] = False
        self.font_check()

    def font_check(self):
        try:
            receipt, policy, target = _decode(self.a.read(self.receipt_rel)), self.p.policy[1], self.trial.target
        except (AttributeError, TypeError, KeyError):
            return   # a stage unit without a pipeline has no receipt to check
        problem = font_route_problem(policy, receipt, target, disk=True, tick=self.a.check)
        if problem is not None:
            raise Stop("FONT_ROW_MISMATCH", details={"reason": problem})

    @staticmethod
    def output_tokens(rows):
        """The output budget of one request for `rows`, from their characters (L2F3): per-row overhead plus an upper estimate per source character, at most the cap."""
        return min(LOCALIZE_TOKEN_CAP, LOCALIZE_TOKENS_PER_ROW * len(rows) + LOCALIZE_TOKENS_PER_CHAR * sum(len(r["source"]) for r in rows) + LOCALIZE_TOKEN_BASE)

    def over_deadline(self):
        guard = self.o.guard
        return (guard is not None and guard.facts["deadline_exceeded"]) or (self.j._deadline is not None and time.monotonic() > self.j._deadline)

    def owner_busy(self):
        """True when the game, MO2 or a tool runs or a modlist stamp changed; a failed process check is also True (fail closed). A STOP raised by the observation propagates."""
        try:
            return bool(self.p.owner_active())
        except Stop as exc:
            if exc.code == "AUTOPILOT_PROCESS_CHECK_FAILED":
                return True
            raise

    def pre_request(self, seconds_so_far=0.0):
        """Before the stage, every batch and every retry: STOP first (it raises), then the game, then the stage deadline and the run-level seconds."""
        self.o.guard.verify()
        if self.owner_busy():
            raise LocalizeAbort("GAME_RUNNING")
        remaining = (self.j._deadline - time.monotonic()) if self.j._deadline is not None else float("inf")
        if remaining < LOCALIZE_REQUEST_SECONDS + LOCALIZE_MARGIN_SECONDS or self.run_seconds() + seconds_so_far >= LOCALIZE_RUN_SECONDS:
            raise LocalizeAbort("TIME_CAP")

    def run_seconds(self):
        total = 0.0
        for record in list(self.a.files):
            if LOCALIZE_TRANSLATE_RE.fullmatch(record["path"]):
                total += float(_decode(self.a.read(record["path"]))["seconds"])
        return total

    def model_environment_present(self):
        return bool(model_environment_names())

    def rules_bytes(self):
        path = Path(api.RULES_FILE)
        try:
            if plain_file(path).st_size > self.tl.LIMIT:
                return None
            return path.read_bytes()
        except (OSError, Stop):
            return None

    @staticmethod
    def rules_parse(raw):
        """True when the rules bytes load exactly as the export loads them (L2F6): a malformed file is RULES_UNAVAILABLE, not a failing export."""
        try:
            api.plan_input(api.RULES_FILE, "translation rules", data=raw)
            api.load_rules(Path(api.RULES_FILE), data=raw)
        except (api.ModopsError, OSError, ValueError, KeyError, TypeError, RecursionError):
            return False
        return True

    def models_signature(self, folder):
        """names, sizes and mtimes of the sidecar's models folder (r5 5.2); more than 20000 entries or an unreadable entry is a change."""
        root, rows = Path(folder) / "models", []
        pending = [root]
        while pending:
            current = pending.pop()
            with os.scandir(current) as entries:
                for entry in entries:
                    if len(rows) > 20000:
                        raise OSError("too many entries")
                    info = entry.stat(follow_symlinks=False)
                    rows.append([Path(entry.path).relative_to(root).as_posix(), info.st_size, info.st_mtime_ns, stat.S_ISDIR(info.st_mode)])
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(Path(entry.path))
        return digest(canonical(sorted(rows)))

    def template(self):
        return {"system": api.LLM_SYSTEM, "user": "json array of {id, source}", "batch_rows": LOCALIZE_BATCH_ROWS, "batch_chars": LOCALIZE_BATCH_CHARS,
                "max_tokens": {"cap": LOCALIZE_TOKEN_CAP, "per_row": LOCALIZE_TOKENS_PER_ROW, "per_char": LOCALIZE_TOKENS_PER_CHAR, "base": LOCALIZE_TOKEN_BASE,
                               "rule": "min(cap, per_row * rows + per_char * source characters + base); batches split before the estimate reaches the cap; finish_reason length splits"}}

    def bind_sidecar(self):
        """First contact (queue stage): loopback URL only, a configured folder, weights bound. Raises LocalizeAbort."""
        sc = self.sysone
        try:
            client = sc.SystemOneClient(settings=api.LOCAL_SETTINGS)
            if urllib.parse.urlsplit(client.url).hostname not in ("127.0.0.1", "::1"):
                raise LocalizeAbort("SIDECAR_IDENTITY")
            client.require_folder()
            identity = client.identity(hash_weights=True)
            if identity["weights_state"] != "bound" or not identity.get("weights_sha256"):
                raise LocalizeAbort("SIDECAR_IDENTITY")
            self.models_stat = self.models_signature(client.folder)
        except sc.SystemOneError as exc:
            raise LocalizeAbort("SIDECAR_UNAVAILABLE" if exc.code in ("UNREACHABLE", "HTTP_STATUS", "NOT_READY", "RESPONSE_FIELDS", "RESPONSE_MALFORMED",
                                                                      "RESPONSE_TOO_LARGE") else "SIDECAR_IDENTITY") from None
        except OSError:
            raise LocalizeAbort("SIDECAR_IDENTITY") from None
        self.client, self.identity = client, identity
        return {"url": identity["url"], "model_path": identity["model_path"], "build_info": identity["build_info"], "n_ctx": identity["n_ctx"],
                "weights_sha256": identity["weights_sha256"],
                "chat_config_sha256": sc.chat_config_sha256(identity["model_path"], identity["build_info"], identity["n_ctx"], self.template())}

    def reverify_sidecar(self):
        """r5 5.2: before and after every table stage /props is re-read and the models folder re-stat'ed."""
        sc = self.sysone
        if self.model_environment_present():
            raise LocalizeAbort("SIDECAR_IDENTITY")
        try:
            now = self.client.identity(hash_weights=False)
            signature = self.models_signature(self.client.folder)
        except sc.SystemOneError:
            raise LocalizeAbort("SIDECAR_LOST") from None
        except OSError:
            raise LocalizeAbort("SERVER_CHANGED") from None
        if any(now[k] != self.identity[k] for k in ("model_path", "build_info", "n_ctx")) or signature != self.models_stat:
            raise LocalizeAbort("SERVER_CHANGED")

    def scratch(self, prefix, name):
        folder = self.a.path(f"work/{prefix}/{name}/anchor", mkdir=True).parent
        if any(folder.iterdir()):
            raise Stop("AUTOPILOT_UNLISTED_FILE")
        return folder

    def run_command(self, command, args, scratch, token):
        """api.main in-process under the report-stack isolation of _command; returns (exit code, the validated stage report, stdout, stderr)."""
        self.a.check()
        report_path = scratch / "command-report.json"
        stack = list(api._REPORTS)
        sink = api.StageReport("autopilot-command")
        api._REPORTS.append(sink)
        stdout, stderr = _BoundedText(), _BoundedText()
        code = None
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                try:
                    with self.tl.localize_token(token):
                        code = (self.d.main or api.main)(["--report", str(report_path), command, *map(str, args)])
                except SystemExit as exc:
                    code = exc.code
                    if isinstance(code, str):
                        stderr.write(code[:65536])
                        code = 1
        finally:
            expected = stack + [sink]
            intact = len(api._REPORTS) == len(expected) and all(x is y for x, y in zip(api._REPORTS, expected))
            api._REPORTS[:] = stack
            if not intact:
                raise Stop("AUTOPILOT_REPORT_STACK_CHANGED")
        code = 0 if code is None else code
        if type(code) is not int or code not in (0, 1, 2, 3, 4, 5):
            raise Stop("AUTOPILOT_COMMAND_EXIT_INVALID")
        if api.ni_lookup(report_path) == "absent":
            raise Stop("AUTOPILOT_REPORT_MISSING", details={"stage": command, "exit": code})
        return code, self.stage_report(_read_created(report_path, REPORT_LIMIT * 16), command), stdout.getvalue(), stderr.getvalue()

    @staticmethod
    def stage_report(raw, command):
        """_stage_report for a localization command: the same strict derivation, with the two report sections these commands add."""
        rep = _decode(raw)
        required = {"schema", "stage", "status", "started", "finished", "inputs", "outputs", "findings", "human_actions", "rollback"}
        if (not isinstance(rep, dict) or not required <= set(rep) <= required | {"trial_localization", "localization_source_audit"}):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        shell = {k: rep[k] for k in required}
        return dict(_stage_report(canonical(shell), command), sections={k: rep[k] for k in rep if k not in required})

    @staticmethod
    def codes(rep):
        return [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]

    def classify(self, command, code, rep, allowed_info, refusals):
        """r5 4.2 closed table. Returns None for the success row, a LocalizeAbort reason for a NOT_ADMITTED row; anything else is HARD_STOP."""
        codes = self.codes(rep)
        errors = {f["code"] for f in rep["findings"] if f["severity"] == "error"}
        if "TRIAL_LOCALIZATION_FORMAL_BASELINE_MISMATCH" in codes:
            raise Stop("FORMAL_BASELINE_MISMATCH")
        if (code, rep["status"]) == (0, "PASS") and set(codes) <= allowed_info:
            return None
        if code == 3 and rep["status"] == "NEEDS_HUMAN":
            human = {h["code"] for h in rep["human_actions"]}
            if len(human) == 1 and not errors:
                found = next(iter(human))
                if found in refusals:
                    return refusals[found]
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details={"stage": command, "exit": code, "status": rep["status"], "codes": codes})

    def common_args(self, rules_path, selection_path):
        t = self.trial
        formal = self.p.formal
        try:   # the bound baseline is re-read here exactly as FormalSaves.verify reads it (bounded, deadline-ticked, no reparse point), so a changed (and perhaps malformed) file ends as its own code (L1F0 round 4, L0F1 round 5)
            reader = api._TfRun()
            reader.tick = formal.check
            current = api.tf_read(reader, formal.path, api.TF_JSON_LIMIT, "formal-save baseline", "formal_baseline")
        except (api.ModopsError, OSError):
            current = None
        if current is None or current != formal.raw:
            raise Stop("FORMAL_BASELINE_MISMATCH")
        return [*t.args(audit=True), "--receipt", str(t.install["path"]), "--translation-rules", str(rules_path), "--execute",
                "--font-selection", str(selection_path), "--formal-baseline-path", str(formal.path), "--formal-baseline-sha256", digest(formal.raw)]

    def token(self, parts=None, translated=None):
        sidecar = (self.docs.get("queue") or {}).get("sidecar") or self.docs.get("sidecar")
        return {"run": self.j.state["started"], "policy_sha256": self.j.state["policy_sha256"], "consent_sha256": self.j.state["consent_sha256"],
                "sidecar": dict(sidecar) if sidecar else {}, "parts": parts or [], "translated_sha256": digest(translated) if translated is not None else None}

    # ---- localize-queue
    def queue(self, prefix):
        a, p = self.a, self.p
        def refuse(reason, **fields):
            return self.write(prefix, "localize-queue", self.blank("localize-queue", "NOT_ADMITTED", reason, **fields))
        snapshot, policy = self.p.snapshot, self.p.policy
        common = dict(policy_sha256=self.j.state["policy_sha256"], consent_sha256=self.j.state["consent_sha256"],
                      amendment_section_sha256=snapshot.get("amendment_section_sha256"))
        try:
            self.o.guard.verify()   # STOP first (it raises)
            if policy[1].get("localization_font") is None:   # a pure policy fact, decided before the owner observation: a run that can never localize ends here, never as GAME_RUNNING (L2F2)
                raise LocalizeAbort("TIME_CAP" if self.over_deadline() else "FONT_SELECTION_MISSING")   # a passed deadline is named first, as pre_request would have (L0F0 round 2)
            self.pre_request()
            if self.model_environment_present():
                raise LocalizeAbort("SIDECAR_IDENTITY")
            self.begin_stage()
            rules = self.rules_bytes()
            if rules is None or not self.rules_parse(rules):
                raise LocalizeAbort("RULES_UNAVAILABLE")
            common["rules_sha256"] = digest(rules)
            selection = policy[1].get("localization_font")
            if selection is None:
                raise LocalizeAbort("FONT_SELECTION_MISSING")
            selection = copy.deepcopy(selection)
            if api.toolkit_sibling("autonomy").font_rows(policy[1]):
                selected = api.toolkit_sibling("font_store").rows(policy[1])[p.bound_font_row()]
                selection["config"] = selected["fontconfig"]["path"]
            selection_rel = prefix + "/font-selection.json"
            a.json(selection_rel, selection, "localize-queue")
            common["font_selection_sha256"] = a.record(selection_rel)["sha256"]
            if not p.formal.configured:
                raise LocalizeAbort("FORMAL_BASELINE_UNCONFIGURED")
            sidecar = self.bind_sidecar()
            self.docs["sidecar"] = sidecar
            common.update(sidecar=sidecar, models_stat_sha256=self.models_stat)
            rules_path = a.path(prefix + "/translation-rules.json")
            a.put(prefix + "/translation-rules.json", rules, "localize-queue")
            scratch = self.scratch(prefix, "export")
            a.charge(2 * (COMMAND_LIMIT + REPORT_LIMIT))
            out_root = scratch / "export"
            args = [*self.common_args(rules_path, a.path(selection_rel)), "--out-root", str(out_root)]
            code, rep, _, _ = self.run_command("export-trial-localization", args, scratch, self.token())
            if self.over_deadline() or (self.j._deadline is not None and time.monotonic() > self.j._deadline):
                raise LocalizeAbort("TIME_CAP")
            refusal = self.classify("export-trial-localization", code, rep, {"TRIAL_LOCALIZATION_SCOPE", "TRIAL_LOCALIZATION_FONT_SCOPE"},
                                    {"TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED": "BUILD_REFUSED", "TRIAL_LOCALIZATION_FILE_FOLDER_CLASH": "BUILD_REFUSED"})
            if refusal is not None:
                raise LocalizeAbort(refusal)
            raw_queue = _read_created(out_root / "queue.jsonl", COMMAND_LIMIT)
            raw_manifest = _read_created(out_root / "manifest.json", COMMAND_LIMIT)
            manifest = _decode(raw_manifest)
            if (manifest.get("schema") != self.tl.QUEUE or manifest.get("queue", {}).get("sha256") != digest(raw_queue)
                    or manifest.get("accepted") is not False or manifest.get("runtime_ready") is not False):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            personal = manifest["inputs"].get("personal_use")
            if (not isinstance(personal, dict) or personal.get("policy_sha256") != common["policy_sha256"] or personal.get("consent_sha256") != common["consent_sha256"]
                    or personal.get("amendment_section_sha256") != common["amendment_section_sha256"]):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            queue_rel, manifest_rel = prefix + "/queue.jsonl", prefix + "/queue-manifest.json"
            a.put(queue_rel, raw_queue, "localize-queue")
            a.put(manifest_rel, raw_manifest, "localize-queue")
            rows = [json.loads(line) for line in raw_queue.decode("utf-8").splitlines() if line.strip()]
            tables = [{"file": f["path"], "rows": f["queued"]} for f in manifest["source_files"] if f["queued"]]
            if sum(t["rows"] for t in tables) != len(rows) or [r["file"] for r in rows] != [t["file"] for t in tables for _ in range(t["rows"])]:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            common["gaps"] = sorted({"TABLE_REFUSED:" + g["code"].split(":", 1)[1] for g in manifest["gaps"] if g["code"].startswith("TABLE_REFUSED:")})
            if not rows:
                raise LocalizeAbort("QUEUE_EMPTY")
            self.queue_rows = rows
            if self.over_deadline():   # the final check comes after the stage's last write (L2F1)
                raise LocalizeAbort("TIME_CAP")
            doc = self.blank("localize-queue", "QUEUED", None, queue_sha256=digest(raw_queue), rows=len(rows), files=len(manifest["source_files"]),
                             queue=queue_rel, manifest=manifest_rel, tables=tables, **common)
            return self.write(prefix, "localize-queue", doc)
        except LocalizeAbort as abort:
            return refuse(abort.reason, **{k: v for k, v in common.items()})

    # ---- localize-translate
    def table_rows(self, queue, table):
        if self.queue_rows is None:
            self.queue_rows = [json.loads(line) for line in self.a.read(queue["queue"]).decode("utf-8").splitlines() if line.strip()]
        return [row for row in self.queue_rows if row["file"] == table["file"]]

    def batches(self, rows):
        batch, chars = [], 0
        for row in rows:
            size = len(row["source"])
            if batch and (len(batch) >= LOCALIZE_BATCH_ROWS or chars + size > LOCALIZE_BATCH_CHARS or self.output_tokens([*batch, row]) >= LOCALIZE_TOKEN_CAP):
                yield batch
                batch, chars = [], 0
            batch.append(row)
            chars += size
        if batch:
            yield batch

    def request(self, batch, usage, rules):
        """One batch (split on HTTP 400). Returns ({id: target} of rows that passed the deterministic validator, [ids that failed])."""
        sc = self.sysone
        self.pre_request(usage["seconds"])
        payload = json.dumps([{"id": row["id"], "source": row["source"]} for row in batch], ensure_ascii=False)
        messages = [{"role": "system", "content": api.LLM_SYSTEM}, {"role": "user", "content": payload}]
        started = time.monotonic()
        usage["requests"] += 1
        try:
            reply = self.client.chat_text(messages, max_tokens=self.output_tokens(batch), timeout=LOCALIZE_REQUEST_SECONDS)
        except sc.SystemOneError as exc:
            usage["seconds"] += time.monotonic() - started
            if exc.code in ("UNREACHABLE", "NOT_READY"):
                try:
                    self.client.identity(hash_weights=False)
                except sc.SystemOneError:
                    raise LocalizeAbort("SIDECAR_LOST") from None
                return {}, [row["id"] for row in batch]
            if exc.code == "HTTP_STATUS":
                if exc.status == 400:
                    if len(batch) == 1:
                        return {}, [batch[0]["id"]]
                    middle = len(batch) // 2
                    done, failed = {}, []
                    for half in (batch[:middle], batch[middle:]):
                        ok, bad = self.request(half, usage, rules)
                        done.update(ok)
                        failed += bad
                    return done, failed
                raise LocalizeAbort("SIDECAR_LOST") from None
            return {}, [row["id"] for row in batch]
        usage["seconds"] += time.monotonic() - started
        usage["prompt_tokens"] += reply["prompt_tokens"]
        usage["completion_tokens"] += reply["completion_tokens"]
        content = reply["content"]
        if reply["reasoning_content"] or re.search(r"</?think>", content, re.I):
            raise LocalizeAbort("SIDECAR_IDENTITY")   # a reasoning block: the sidecar is not the qualified no-thinking model
        if reply["finish_reason"] == "length":   # the answer did not fit its budget: a retryable batch outcome (split, then a row failure), never an identity verdict (L2F3)
            if len(batch) == 1:
                return {}, [batch[0]["id"]]
            middle = len(batch) // 2
            done, failed = {}, []
            for half in (batch[:middle], batch[middle:]):
                ok, bad = self.request(half, usage, rules)
                done.update(ok)
                failed += bad
            return done, failed
        wanted = {row["id"]: row for row in batch}
        items = api.first_json_array(content) if reply["finish_reason"] == "stop" and len(content) <= self.sysone.REPLY_LIMIT else None
        if (items is None or any(not isinstance(i, dict) or set(i) != {"id", "target"} or not isinstance(i["id"], str) or not isinstance(i["target"], str) for i in items)
                or len({i["id"] for i in items}) != len(items) or {i["id"] for i in items} - set(wanted)):
            return {}, [row["id"] for row in batch]
        done = {}
        for item in items:
            if self.tl.translated_row_problem(api, wanted[item["id"]], item["target"], rules, False) is None and self.tl.value_line_ok(item["target"]):
                done[item["id"]] = item["target"]   # exactly the build's own translated-row acceptance (L0F0 round 3), plus the table line predicate (L2F2)
        return done, [row["id"] for row in batch if row["id"] not in done]

    def translate(self, prefix, number, table, queue):
        usage = {"requests": 0, "seconds": 0.0, "prompt_tokens": 0, "completion_tokens": 0}
        self.begin_stage()
        doc = self.blank("localize-translate", "NOT_ADMITTED", None, table=number, file=table["file"], rows=table["rows"])
        rows = self.table_rows(queue, table)
        rules = api.load_rules(Path(self.a.path(queue["queue"]).parent / "translation-rules.json"))
        validated = {}
        try:
            stage_guard(self.o, "localization_write", activity=self.owner_busy, defer=lambda: LocalizeAbort("GAME_RUNNING"))   # AUTO-S0 repair (D6)
            self.reverify_sidecar()
            self.pre_request()
            pending = rows
            for _attempt in (1, 2):   # one retry of the rows that failed
                failed = []
                for batch in self.batches(pending):
                    ok, bad = self.request(batch, usage, rules)
                    validated.update(ok)
                    failed += bad
                pending = [row for row in pending if row["id"] in set(failed)]
                if not pending:
                    break
            self.reverify_sidecar()
            if self.over_deadline():
                raise LocalizeAbort("TIME_CAP")
            remaining = [row["id"] for row in rows if row["id"] not in validated]
            part = part_sha = None
            if not remaining:
                part = f"{prefix}/localize-part-{number:03d}.jsonl"
                raw = self.tl.jsonl([dict(row, target=validated[row["id"]]) for row in rows])
                self.a.put(part, raw, "localize-translate")
                part_sha = self.a.record(part)["sha256"]
                if self.over_deadline():   # the final check comes after the stage's last write (L1F2): the listed part stays, the stage is not admitted
                    raise LocalizeAbort("TIME_CAP")
            doc.update(state="TRANSLATED", reason=None, validated=len(validated), remaining=remaining, part=part, part_sha256=part_sha)
        except LocalizeAbort as abort:
            doc.update(state="NOT_ADMITTED", reason=abort.reason, validated=0, remaining=[], part=None, part_sha256=None)
        doc.update(requests=usage["requests"], seconds=round(usage["seconds"], 3), prompt_tokens=usage["prompt_tokens"], completion_tokens=usage["completion_tokens"])
        return self.write(prefix, "localize-translate", doc)

    # ---- localize-build
    def build(self, prefix, queue, parts):
        a = self.a
        def refuse(reason, **fields):
            return self.write(prefix, "localize-build", self.blank("localize-build", "NOT_ADMITTED", reason, **fields))
        self.begin_stage()
        try:
            stage_guard(self.o, "localization_write", activity=self.owner_busy, defer=lambda: LocalizeAbort("GAME_RUNNING"))   # AUTO-S0 repair (D6)
            self.pre_request()
            if any(p["remaining"] for p in parts) or any(p["part"] is None for p in parts):
                raise LocalizeAbort("TRANSLATION_INCOMPLETE")
            records, chunks = [], []
            for doc in parts:
                raw = a.read(doc["part"])
                if a.record(doc["part"])["sha256"] != doc["part_sha256"]:
                    raise Stop("AUTOPILOT_FILE_CHANGED")
                records.append({"name": doc["part"], "sha256": doc["part_sha256"], "lines": len(raw.splitlines())})
                chunks.append(raw)
            translated = b"".join(chunks)
            scratch = self.scratch(prefix, "build")
            a.charge(4 * COMMAND_LIMIT + 2 * REPORT_LIMIT)
            queue_root = scratch / "queue"
            queue_root.mkdir()
            (queue_root / "queue.jsonl").write_bytes(a.read(queue["queue"]))
            (queue_root / "manifest.json").write_bytes(a.read(queue["manifest"]))
            translated_path = scratch / "translated.jsonl"
            translated_path.write_bytes(translated)
            rules_path = a.path(queue["queue"].rsplit("/", 1)[0] + "/translation-rules.json")
            selection_path = a.path(queue["queue"].rsplit("/", 1)[0] + "/font-selection.json")
            out_root = scratch / "artifact"
            args = [*self.common_args(rules_path, selection_path), "--out-root", str(out_root), "--queue-root", str(queue_root), "--translated", str(translated_path)]
            code, rep, _, _ = self.run_command("build-trial-localization", args, scratch, self.token(records, translated))
            if self.over_deadline():
                raise LocalizeAbort("TIME_CAP")
            if code == 3 and {h["code"] for h in rep["human_actions"]} == {"TRIAL_LOCALIZATION_UNACCEPTED"}:
                self.accept_build(rep)
                refusal = None
            elif code == 0:
                raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details={"stage": "build-trial-localization", "exit": 0, "status": rep["status"], "codes": self.codes(rep)})
            else:
                refusal = self.classify("build-trial-localization", code, rep, set(),
                                        {"TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED": "BUILD_REFUSED", "TRIAL_LOCALIZATION_FILE_FOLDER_CLASH": "BUILD_REFUSED"})
            if refusal is not None:
                raise LocalizeAbort(refusal)
            return self.publish_build(prefix, out_root)
        except LocalizeAbort as abort:
            return refuse(abort.reason)

    @staticmethod
    def accept_build(rep):
        """The success row of the build: exit 3 NEEDS_HUMAN with the human code TRIAL_LOCALIZATION_UNACCEPTED and only the three info findings."""
        if rep["status"] != "NEEDS_HUMAN" or any(f["severity"] != "info" or f["code"] not in (
                "TRIAL_LOCALIZATION_SCOPE", "TRIAL_LOCALIZATION_FONT_SCOPE", "TRIAL_LOCALIZATION_INLINE_SELECTION") for f in rep["findings"]):
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details={"stage": "build-trial-localization", "exit": 3, "status": rep["status"], "codes": LocalizeStages.codes(rep)})
        return None

    def publish_build(self, prefix, out_root):
        a = self.a
        listed, total = [], 0
        for folder, _, names in os.walk(out_root):
            for name in sorted(names):
                path = Path(folder) / name
                rel = path.relative_to(out_root).as_posix()
                raw = _read_created(path, COMMAND_LIMIT)
                total += len(raw)
                if total > 4 * COMMAND_LIMIT or len(listed) >= 1024:
                    raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
                a.put(f"{prefix}/artifact/{rel}", raw, "localize-build")
                listed.append({"path": f"{prefix}/artifact/{rel}", "bytes": len(raw), "sha256": digest(raw)})
        manifest_rel = f"{prefix}/artifact/manifest.json"
        manifest = _decode(a.read(manifest_rel))
        if (manifest.get("accepted") is not False or manifest.get("runtime_ready") is not False or manifest.get("label") != "QUALITY_UNVERIFIED"
                or manifest.get("basis") != "OWNER_PERSONAL_USE" or manifest.get("activated") is not False):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        status = manifest.get("status")
        if status not in ("BUILT_UNVERIFIED", "NO_TEXT_WORK"):
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details={"stage": "build-trial-localization", "status": str(status)[:40]})
        font = manifest.get("font_target_coverage")
        summary = font.get("summary") if isinstance(font, dict) else None
        qualified = (isinstance(summary, dict) and summary.get("static_table_membership_all_present") is True
                     and summary.get("aliases_not_evaluated") == 0 and summary.get("aliases_with_dependency_gaps") == 0)
        rows = api.toolkit_sibling("autonomy").font_rows(self.p.policy[1])
        if rows and qualified:   # G4FA (T44): with font rows configured, the selection's fontconfig must be one a row pins; without rows the G4a rule stands unchanged
            provider = ((manifest.get("font_selection") or {}).get("config") or {}).get("provider")
            qualified = isinstance(provider, dict) and provider.get("sha256") in {row["fontconfig"]["sha256"] for row in rows}
        font_doc = {k: summary.get(k) for k in ("aliases", "aliases_evaluated", "aliases_not_evaluated", "aliases_with_dependency_gaps",
                                                 "static_table_membership_all_present")} if isinstance(summary, dict) else None
        state, reason = ("BUILT", None) if status == "BUILT_UNVERIFIED" and qualified else ("NOT_ADMITTED", "QUEUE_EMPTY" if status == "NO_TEXT_WORK" else "FONT_NOT_QUALIFIED")
        if self.over_deadline():   # the final check comes after the stage's last write (L2F1)
            raise LocalizeAbort("TIME_CAP")
        doc = self.blank("localize-build", state, reason, files=listed, manifest_sha256=digest(a.read(manifest_rel)), font=font_doc)
        return self.write(prefix, "localize-build", doc)

    # ---- localize-close
    def close(self, prefix):
        self.begin_stage()
        queue = self.docs.get("queue")
        built = self.docs.get("build")
        reason, state = None, "BUILT_NOT_INSTALLED"
        if self.over_deadline():   # the final check of the last stage (L2F1): even the close cannot pass after its own deadline
            state, reason = "NOT_ADMITTED", "TIME_CAP"
        elif built is not None and built["state"] == "BUILT":
            pass
        else:
            state = "NOT_ADMITTED"
            if built is not None:
                reason = built["reason"]
            else:
                bad = next((d for d in self.docs.get("translate", []) if d["state"] == "NOT_ADMITTED"), None)
                reason = queue["reason"] if queue["state"] != "QUEUED" else bad["reason"] if bad is not None else "TRANSLATION_INCOMPLETE"
        gaps = set(queue.get("gaps", []))
        if state == "NOT_ADMITTED":
            gaps.add("LOCALIZATION_NOT_ADMITTED:" + reason)
        else:
            gaps.add("LOCALIZATION_BUILT_NOT_INSTALLED:QUALITY_UNVERIFIED")
        return self.write(prefix, "localize-close", self.blank("localize-close", state, reason, audit_terminal=self.audit_terminal, gaps=sorted(gaps)))


# ---------------------------------------------------------------- S5a-3: launch snapshot, restore engine, recovery guard, binding validator
# OFF: nothing in a live path calls these; S5a-4b wires them and S5a-3b adds the owner-started recovery. There is NO automatic restore after a
# crash, regression, protection failure, malformed evidence or unknown outcome (ASTRA-5): LaunchRestore.settle restores only after a clean outcome
# (CLEAN_OUTCOMES, a closed list) and every blocker keeps the pending marker and writes nothing to the instance.
LAUNCH_PLAN_SCHEMA = "modops.autopilot-launch-plan.v1"
SNAPSHOT_SCHEMA = "modops.autopilot-launch-snapshot.v1"
RESTORE_RECORD_SCHEMA = "modops.autopilot-restore-record.v1"
OUTCOME_SCHEMA = "modops.autopilot-runtime-outcome.v1"
MARKER_CHECK_SCHEMA = "modops.autopilot-launch-marker-check.v1"
MARKER_REL = "modops/launch-restore-pending.json"
MARKER_KEYS = frozenset({"run", "snapshot_sha256", "root_id", "launch_plan_sha256"})
PLAN_PATH = re.compile(r"stages/[0-9]{5}-runtime-prepare/launch-plan\.json")
SNAPSHOT_MAX_FILES, SNAPSHOT_MAX_BYTES = 512, 96 << 20
REMOVE_MAX_ENTRIES, REMOVE_HASH_FILE, REMOVE_HASH_BUDGET = 10000, 16 << 20, 256 << 20
EVIDENCE_MAX_FILES, EVIDENCE_MAX_BYTES = 64, 32 << 20
TRIAL_MAX_ENTRIES = 50000
# S5a-3m (PLAN-S5a-3m section 3 item 0): the top-level profile files whose bytes trial_observation keeps (at most api.NI_INI_LIMIT each, hashed whatever the shared hash budget) for
# the rewrite rules of LaunchRestore.trial_changes, folded with api.name_key. The closed set: the four lists, the two seeded INIs and the two files MO2 adds.
TRIAL_REWRITE_LEAVES = frozenset({"MODLIST.TXT", "PLUGINS.TXT", "LOADORDER.TXT", "ARCHIVES.TXT", "SKYRIM.INI", "SKYRIMCUSTOM.INI", "INITWEAKS.INI", "LOCKEDORDER.TXT"})
TRIAL_LISTS_BEFORE_SCHEMA = "modops.trial-lists-before.v1"
TRIAL_LISTS_BEFORE_NAME = "trial-lists-before.json"
SESSION_RE = re.compile(r"[0-9a-f]{32}")
HEX64 = re.compile(r"[0-9a-f]{64}")
DEC_ID = re.compile(r"(?:0|[1-9][0-9]{0,19})")
# Pre-restore rows (Table R/F) after which the instance may be restored: (row, terminal, code). Every other row, including an unknown or malformed one, is a blocker.
CLEAN_OUTCOMES = frozenset({("R7", "DEFER", "RUNTIME_OWNER_ACTIVE"), ("R8", "DEFER", "STEAM_NOT_RUNNING"), ("R8", "DEFER", "RUNTIME_SESSION_LOCKED"),
                            ("F6", "DEFER", "RUNTIME_OWNER_INTERFERED"), ("F9", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY")})
RESTORE_PENDING_GUIDANCE = "launch-restore-pending.json exists: do not clear the lock; run Restore the dedicated MO2 instance first."
# S5a-4c repair 1: each runtime projection that needs the owner's attention has its own fixed guidance; every other projection has none. MARKER_STATE_UNKNOWN also covers a failure
# before the marker (a row that proves nothing), where "exists" would be false; RESTORE_NOT_VERIFIED is reached only after the marker was removed, where Restore would refuse.
RESTORE_UNKNOWN_GUIDANCE = "launch-restore-pending.json may exist: if it does, do not clear the lock; run Restore the dedicated MO2 instance first."
RESTORE_NOT_VERIFIED_GUIDANCE = "The pending-launch marker was removed but the restored instance did not verify: inspect the dedicated MO2 instance before another run."
RESTORE_GUIDANCE = {("RESTORE_PENDING", "MARKER_RETAINED"): RESTORE_PENDING_GUIDANCE, ("RESTORE_FAILED", "RESTORE_FAILED"): RESTORE_PENDING_GUIDANCE,
                    ("RESTORE_PENDING", "MARKER_STATE_UNKNOWN"): RESTORE_UNKNOWN_GUIDANCE, ("RESTORE_FAILED", "RESTORE_NOT_VERIFIED"): RESTORE_NOT_VERIFIED_GUIDANCE}


def _hex_ok(value):
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def _root_id_ok(value):
    return isinstance(value, list) and len(value) == 2 and all(isinstance(v, str) and DEC_ID.fullmatch(v) for v in value)


def _stamp(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_nlink]


def _rows_digest(rows):
    sha = hashlib.sha256()
    for row in rows:
        sha.update(canonical(row))
        sha.update(b"\n")
    return sha.hexdigest()


def launch_plan_problem(plan):
    """The fixed code of the first defect of a launch-plan document (strict, closed key sets), else None."""
    try:
        if (not isinstance(plan, dict) or set(plan) != {"schema", "session", "argv", "env", "out_dir", "snapshot", "rows_sha256", "launch_inputs_sha256",
                                                          "pins", "marker_descriptor"} or plan["schema"] != LAUNCH_PLAN_SCHEMA):
            return "PLAN_SHAPE"
        if not isinstance(plan["session"], str) or not SESSION_RE.fullmatch(plan["session"]):
            return "PLAN_SESSION"
        argv, env, snap, pins, desc = plan["argv"], plan["env"], plan["snapshot"], plan["pins"], plan["marker_descriptor"]
        if (not isinstance(argv, list) or not 1 <= len(argv) <= 64 or any(not isinstance(a, str) or len(a) > 4096 for a in argv)
                or not isinstance(env, dict) or len(env) > 64
                or any(not isinstance(k, str) or not 0 < len(k) <= 128 or v is not None and (not isinstance(v, str) or len(v) > 32767) for k, v in env.items())
                or not isinstance(plan["out_dir"], str) or not 0 < len(plan["out_dir"]) <= 260):
            return "PLAN_FIELDS"
        if (not isinstance(snap, dict) or set(snap) != {"bundle_sha256", "manifest_sha256"} or not all(_hex_ok(v) for v in snap.values())
                or not _hex_ok(plan["rows_sha256"]) or not _hex_ok(plan["launch_inputs_sha256"])):
            return "PLAN_HASHES"
        if (not isinstance(pins, list) or len(pins) > 16 or any(not isinstance(p, dict) or set(p) != {"path", "sha256", "bytes"} or not isinstance(p["path"], str)
                                                                or not _hex_ok(p["sha256"]) or type(p["bytes"]) is not int or p["bytes"] < 0 for p in pins)):
            return "PLAN_PINS"
        if (not isinstance(desc, dict) or set(desc) != {"run", "snapshot_sha256", "root_id"} or not isinstance(desc["run"], str) or not desc["run"]
                or len(desc["run"]) > 1024 or desc["snapshot_sha256"] != snap["manifest_sha256"] or not _root_id_ok(desc["root_id"])):
            return "PLAN_DESCRIPTOR"
    except (KeyError, TypeError):
        return "PLAN_SHAPE"
    return None


def build_launch_plan(*, run, root_id, session, argv, env, out_dir, bundle_sha256, manifest_sha256, rows_sha256, launch_inputs_sha256, pins):
    """The canonical bytes of the launch plan, serialized ONCE (ASTRA-2). The plan carries the marker DESCRIPTOR {run, snapshot_sha256, root_id}, never the
    marker body or its own digest: the runtime intent binds sha256(these bytes) and the marker is the descriptor plus that digest (marker_from_plan)."""
    plan = {"schema": LAUNCH_PLAN_SCHEMA, "session": session, "argv": argv, "env": env, "out_dir": out_dir,
            "snapshot": {"bundle_sha256": bundle_sha256, "manifest_sha256": manifest_sha256}, "rows_sha256": rows_sha256,
            "launch_inputs_sha256": launch_inputs_sha256, "pins": pins,
            "marker_descriptor": {"run": str(run), "snapshot_sha256": manifest_sha256, "root_id": list(root_id)}}
    if launch_plan_problem(plan) is not None:
        raise Stop("RUNTIME_PLAN_INVALID")
    return canonical(plan)


def marker_from_plan(raw):
    """The pending marker of frozen plan bytes: the plan's descriptor plus the plan's SHA256. The plan is never rewritten."""
    plan = _decode(raw)
    if launch_plan_problem(plan) is not None:
        raise Stop("RUNTIME_PLAN_INVALID")
    return dict(plan["marker_descriptor"], launch_plan_sha256=digest(raw))


def runtime_outcome_problem(doc):
    """The fixed code of the first defect of a runtime outcome document (S5a-4b writes it; recovery validates it), else None."""
    try:
        base = {"schema", "launch_plan_sha256", "marker_descriptor", "session", "pre_restore", "marker_disposition", "restore_record_sha256", "facts", "reasons", "codes", "paths"}
        if (not isinstance(doc, dict) or set(doc) not in (base, base | {"alarm", "alarm_codes"}) or doc["schema"] != OUTCOME_SCHEMA):  # alarm and alarm_codes: S5a-4b writes both
            return "OUTCOME_SHAPE"
        pre, facts, desc = doc["pre_restore"], doc["facts"], doc["marker_descriptor"]
        if (not _hex_ok(doc["launch_plan_sha256"]) or not isinstance(doc["session"], str) or not SESSION_RE.fullmatch(doc["session"])
                or not isinstance(desc, dict) or set(desc) != {"run", "snapshot_sha256", "root_id"} or not _hex_ok(desc["snapshot_sha256"])
                or not isinstance(desc["run"], str) or not _root_id_ok(desc["root_id"])
                or not isinstance(pre, dict) or set(pre) != {"table", "row", "code"} or any(not isinstance(v, str) for v in pre.values())
                or not isinstance(facts, dict) or set(facts) != {"stop_seen", "owner_seen", "deadline_exceeded"} or any(type(v) is not bool for v in facts.values())
                or doc["marker_disposition"] not in ("RETAINED", "REMOVED_AFTER_VERIFIED_RESTORE")
                or (doc["marker_disposition"] == "RETAINED") != (doc["restore_record_sha256"] is None)
                or doc["restore_record_sha256"] is not None and not _hex_ok(doc["restore_record_sha256"])):
            return "OUTCOME_FIELDS"
        for key, limit in (("reasons", 64), ("codes", 64), ("paths", 256), *((("alarm_codes", 64),) if "alarm" in doc else ())):
            if not isinstance(doc[key], list) or len(doc[key]) > limit or any(not isinstance(v, str) or len(v) > 1024 for v in doc[key]):
                return "OUTCOME_LISTS"
        if "alarm" in doc and (type(doc["alarm"]) is not bool or doc["alarm"] != (doc["alarm"] or bool(doc["alarm_codes"])) or not set(doc["alarm_codes"]) <= set(RUNTIME_ALARM_CODES)):
            return "OUTCOME_FIELDS"
    except (KeyError, TypeError):
        return "OUTCOME_SHAPE"
    return None


class LaunchRestore:
    """Snapshot, restore and verify the dedicated MO2 instance around ONE observed launch.

    Classes (first match on the relative path; NTFS name comparison): COPY = ModOrganizer.ini, root *.ini, logs/**, plugins/**/__pycache__/*.pyc
    (restored from one bundle); DELETE-NEW = a new entry under overwrite/, logs/, crashDumps/, webcache/ or any plugins/**/__pycache__, and at the
    root ModOrganizer.ini.lock, *.tmp and the .modops-tmp / .modops-restore-tmp names of a COPY path (removed); TRIAL-OWNED trees are outside the
    rows and are only observed (trial_observation); everything else is IMMUTABLE and any change of it is Table S row S6 before a single write.
    Every write goes through _path: a relative path of a closed class, joined to the verified root, with a plain ancestry checked again
    immediately before the write; a link is removed as the link itself and never descended. webcache is never opened."""
    NEW_DIRS = frozenset({"OVERWRITE", "LOGS", "CRASHDUMPS", "WEBCACHE"})
    ROOT_NEW = frozenset({"MODORGANIZER.INI.LOCK"})  # S5a-3m: QS2 run-5 measured no Qt temp name at the root, so the set is unchanged
    SUFFIXES = (".MODOPS-TMP", ".MODOPS-RESTORE-TMP")

    @staticmethod
    def keys(rel):
        return [api.name_key(p) for p in rel.split("/")]

    @classmethod
    def is_copy(cls, rel):
        k = cls.keys(rel)
        if len(k) == 1:
            return k[0].endswith(".INI")
        return k[0] == "LOGS" or k[0] == "PLUGINS" and len(k) >= 3 and "__PYCACHE__" in k[1:-1] and k[-1].endswith(".PYC")

    @classmethod
    def is_new(cls, rel):
        k = cls.keys(rel)
        if k[0] in cls.NEW_DIRS or k[0] == "PLUGINS" and "__PYCACHE__" in k[1:] or api.name_key(rel) == api.name_key(MARKER_REL + ".modops-tmp"):
            return True
        if len(k) == 1:
            return k[0] in cls.ROOT_NEW or k[0].endswith(".TMP") or any(k[0].endswith(s) and cls.is_copy(rel[:-len(s)]) for s in cls.SUFFIXES)
        return False

    @staticmethod
    def parts(rel):
        names = api.ni_member(rel, "launch path")
        if "/".join(names) != rel:
            raise Stop("RUNTIME_RESTORE_PATH")
        return names

    @classmethod
    def _read(cls, path, row, check):
        """The bytes of a plain file whose lstat stamp equals `row` before and after the chunked read (a check before the open, per chunk and at EOF)."""
        long = api.win_long(path)
        check()
        before = os.lstat(long)
        if api._acq_is_link(before) or not stat.S_ISREG(before.st_mode) or _stamp(before) != list(row[2:7]):
            raise Stop("RUNTIME_SNAPSHOT_CHANGED")
        chunks, size = [], 0
        with open(long, "rb") as stream:
            while True:
                check()
                block = stream.read(1 << 20)
                if not block:
                    break
                size += len(block)
                if size > before.st_size:
                    raise Stop("RUNTIME_SNAPSHOT_CHANGED")
                chunks.append(block)
        if size != before.st_size or _stamp(os.lstat(long)) != _stamp(before):
            raise Stop("RUNTIME_SNAPSHOT_CHANGED")
        return b"".join(chunks)

    @classmethod
    def manifest_problem(cls, manifest, bundle=None):
        """The fixed code of the first defect of a snapshot manifest (and of its bundle bytes when given), else None. Strict and closed."""
        try:
            if (not isinstance(manifest, dict) or set(manifest) != {"schema", "root_id", "observation", "rows_sha256", "files", "bundle_bytes", "bundle_sha256",
                                                                      "trial"} or manifest["schema"] != SNAPSHOT_SCHEMA):
                return "MANIFEST_SHAPE"
            TargetObservation.validate(manifest["observation"])
            files = manifest["files"]
            if (not _root_id_ok(manifest["root_id"]) or not _hex_ok(manifest["rows_sha256"]) or not _hex_ok(manifest["bundle_sha256"])
                    or not isinstance(files, list) or len(files) > SNAPSHOT_MAX_FILES or type(manifest["bundle_bytes"]) is not int
                    or not 0 <= manifest["bundle_bytes"] <= SNAPSHOT_MAX_BYTES or manifest["trial"] is not None and not isinstance(manifest["trial"], dict)):
                return "MANIFEST_FIELDS"
            offset, seen = 0, set()
            for f in files:
                if (not isinstance(f, dict) or set(f) != {"path", "bytes", "sha256", "offset", "mtime_ns"} or not isinstance(f["path"], str)
                        or type(f["bytes"]) is not int or f["bytes"] < 0 or type(f["offset"]) is not int or f["offset"] != offset
                        or type(f["mtime_ns"]) is not int or f["mtime_ns"] < 0 or not _hex_ok(f["sha256"])):
                    return "MANIFEST_FILE"
                cls.parts(f["path"])
                key = api.name_key(f["path"])
                if key in seen or not cls.is_copy(f["path"]):
                    return "MANIFEST_PATH"
                seen.add(key)
                offset += f["bytes"]
            if offset != manifest["bundle_bytes"]:
                return "MANIFEST_BYTES"
            if bundle is not None and (len(bundle) != offset or digest(bundle) != manifest["bundle_sha256"]
                                       or any(digest(bundle[f["offset"]:f["offset"] + f["bytes"]]) != f["sha256"] for f in files)):
                return "BUNDLE_MISMATCH"
        except (ValueError, KeyError, TypeError, Stop, api.ModopsError):
            return "MANIFEST_INVALID"
        return None

    @classmethod
    def snapshot(cls, root, rows, observation, check, *, trial=None):
        """(bundle bytes, manifest) of the COPY files named by the preimage `rows` (one `disk_bytes` charge for the bundle, the caller's). At most 512
        files and 96 MiB; every file is read in chunks and must still have its row's stamp afterwards. `observation` is the preimage digest document."""
        root, files, chunks, total = Path(root), [], [], 0
        if _rows_digest(rows) != observation.get("sha256") or len(rows) != observation.get("entries"):
            raise Stop("RUNTIME_SNAPSHOT_INVALID")  # the rows ARE the preimage observation (p.target_observation)
        for row in rows:
            check()
            if row[1] != "file" or not cls.is_copy(row[0]):
                continue
            if len(files) >= SNAPSHOT_MAX_FILES or total + row[4] > SNAPSHOT_MAX_BYTES:
                raise Stop("RUNTIME_SNAPSHOT_LIMIT")
            raw = cls._read(root.joinpath(*cls.parts(row[0])), row, check)
            files.append({"path": row[0], "bytes": len(raw), "sha256": digest(raw), "offset": total, "mtime_ns": row[5]})
            chunks.append(raw)
            total += len(raw)
        bundle = b"".join(chunks)
        manifest = {"schema": SNAPSHOT_SCHEMA, "root_id": api.dedicated_root_id(root), "rows_sha256": digest(canonical(rows)), "files": files,
                    "observation": {k: observation[k] for k in ("schema", "sha256", "entries", "bytes")}, "bundle_bytes": total,
                    "bundle_sha256": digest(bundle), "trial": trial}
        if cls.manifest_problem(manifest, bundle) is not None:
            raise Stop("RUNTIME_SNAPSHOT_INVALID")
        return bundle, manifest

    @classmethod
    def observe(cls, root, check, scope):
        """The row-level scan with the pending marker exempt (it is a run-owned entry of the modops/ name set). Same digest as p.target_observation."""
        kw = dict(scope)
        kw["files"] = set(kw.get("files", ())) | {MARKER_REL}
        return TargetObservation.scan(Path(root), check, rows=True, **kw)

    @classmethod
    def trial_observation(cls, root, trial, iid, check, keep=None):
        """TRIAL-OWNED metadata (never restored, observed before and after): the profile folder file by file (sha256 within bounds), and every -nm-<iid>
        mod folder and modops/new-installs/<iid> as one aggregate. A link refuses.
        S5a-3m (PLAN-S5a-3m section 3 item 0): a top-level profile file of TRIAL_REWRITE_LEAVES of at most api.NI_INI_LIMIT bytes is hashed whatever the shared hash budget
        (so its row always carries a sha256), and when `keep` is a dict the very bytes the row hashed are left in keep[api.name_key(leaf)] (None when two names fold to one).
        The bytes are returned beside the observation, never inside it: the observation keeps its shape, and two observations made the same way stay comparable (DG9)."""
        root, count, hashed = Path(root), [0], [0]

        def walk(path, rel, rows, hashes):
            check()
            count[0] += 1
            if count[0] > TRIAL_MAX_ENTRIES:
                raise Stop("RUNTIME_TRIAL_LIMIT")
            st = os.lstat(api.win_long(path))
            if api._acq_is_link(st):
                raise Stop("RUNTIME_TRIAL_UNSAFE")
            if stat.S_ISDIR(st.st_mode):
                rows.append([rel, "dir"])
                with os.scandir(api.win_long(path)) as it:
                    names = sorted(e.name for e in it)
                for name in names:
                    walk(path / name, rel + "/" + name, rows, hashes)
            elif stat.S_ISREG(st.st_mode):
                sha, leaf = None, None
                if hashes and rel.count("/") == 1 and st.st_size <= api.NI_INI_LIMIT and api.name_key(rel.partition("/")[2]) in TRIAL_REWRITE_LEAVES:
                    leaf = api.name_key(rel.partition("/")[2])  # a file of the closed set: hashed whatever the budget
                if leaf is not None or (hashes and st.st_size <= REMOVE_HASH_FILE and hashed[0] + st.st_size <= REMOVE_HASH_BUDGET):
                    raw = cls._read(path, [rel, "file", *_stamp(st)], check)
                    sha, hashed[0] = digest(raw), hashed[0] + st.st_size
                    if leaf is not None and keep is not None:
                        keep[leaf] = None if leaf in keep else raw
                rows.append([rel, "file", st.st_size, st.st_mtime_ns, sha])
            else:
                raise Stop("RUNTIME_TRIAL_UNSAFE")
        profile, trees = [], {}
        if api.ni_lookup(root / "profiles" / trial) == "present":
            walk(root / "profiles" / trial, trial, profile, True)
        trees_at = [(f"modops/new-installs/{iid}", root / "modops" / "new-installs" / iid)]
        if api.ni_lookup(root / "mods") == "present":
            with os.scandir(api.win_long(root / "mods")) as it:
                trees_at += [(f"mods/{e.name}", root / "mods" / e.name) for e in sorted(it, key=lambda e: e.name) if e.name.endswith(f" -nm-{iid}")]
        for rel, path in trees_at:
            if api.ni_lookup(path) == "present":
                rows = []
                walk(path, rel, rows, False)
                trees[rel] = {"entries": len(rows), "sha256": digest(canonical(rows))}
        return {"profile": profile, "trees": trees}

    @staticmethod
    def plugin_name(name):
        """A plugin name of the closed list parse: no leading or trailing whitespace, ends (folded) with .esp, .esm or .esl, and none of the characters <>:"/\\|?*."""
        return (bool(name) and name == name.strip() and api.name_key(name).endswith((".ESP", ".ESM", ".ESL")) and not set('<>:"/\\|?*') & set(name))

    @classmethod
    def list_entries(cls, kind, data):
        """The entries [(mark, name)] of one MO2 list file under the closed parse of PLAN-S5a-3m section 3 item 5, in file order, or None when the bytes do not parse. `kind` is
        modlist (mark +, - or *), plugins (mark * enabled, or empty for disabled) or loadorder (empty mark). Strict UTF-8 (a leading BOM does not parse); every line ends with
        CRLF and holds no control character (U+0000-U+001F, U+007F); an empty line or a line with leading or trailing whitespace does not parse; lines starting with # are comments,
        validated and skipped; no two entries have names equal under api.name_key. An empty file has no lines."""
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if text == "":
            return []
        pieces = text.split("\r\n")
        if pieces.pop() != "" or text.startswith("\ufeff"):
            return None
        entries, seen = [], set()
        for piece in pieces:
            if not piece or piece != piece.strip() or any(ord(c) < 32 or ord(c) == 127 for c in piece):
                return None
            if piece.startswith("#"):
                continue
            if kind == "modlist":
                mark, name = piece[0], piece[1:]
                if mark not in ("+", "-", "*") or not name or name != name.strip():
                    return None
            else:
                mark, name = ("*", piece[1:]) if kind == "plugins" and piece.startswith("*") else ("", piece)
                if not cls.plugin_name(name):
                    return None
            key = api.name_key(name)
            if key in seen:
                return None
            seen.add(key)
            entries.append((mark, name))
        return entries

    @staticmethod
    def list_allowed(kind, old, new, plugins_after):
        """Whether the parsed list `new` is a measured kind of rewrite of the parsed `old` (PLAN-S5a-3m section 3 item 5, names as exact text): modlist keeps the sequence of its
        + and - entries and every * entry and only adds * entries; plugins keeps the sequence of its enabled entries and every disabled entry and only adds disabled ones; loadorder
        keeps its entries in order, only adds plugin names, and holds every enabled entry of the after plugins.txt (`plugins_after`, parsed) in the same relative order."""
        text = lambda entry: entry[0] + entry[1]
        if kind == "modlist":
            fixed = lambda entries: [text(e) for e in entries if e[0] in ("+", "-")]
            return fixed(old) == fixed(new) and {text(e) for e in old if e[0] == "*"} <= {text(e) for e in new if e[0] == "*"}
        if kind == "plugins":
            return ([text(e) for e in old if e[0] == "*"] == [text(e) for e in new if e[0] == "*"]
                    and {e[1] for e in old if e[0] == ""} <= {e[1] for e in new if e[0] == ""})
        names = [e[1] for e in new]
        if plugins_after is None:
            return False
        for expected in ([e[1] for e in old], [e[1] for e in plugins_after if e[0] == "*"]):
            at = -1
            for name in expected:
                if name not in names or names.index(name) <= at:
                    return False
                at = names.index(name)
        return True

    @classmethod
    def rewrite_rule(cls, key, rb, ra, lists_before, kept):
        """The name of the one rule of PLAN-S5a-3m section 3 that makes the change of the profile row `key` (before row `rb`, after row `ra`, either may be None) a measured
        rewrite of MO2's launch, else None (the change stays a change, Table F7 or F7b). `lists_before` is {lower-case leaf: the bound before bytes of a list} and `kept` the
        after bytes trial_observation kept; every rule judges those bytes and the sha256 of the rows."""
        plain = lambda row: row is not None and row[1] == "file" and len(row) == 5
        if plain(rb) and plain(ra) and rb[2] == ra[2] and rb[4] is not None and rb[4] == ra[4]:
            return "CONTENT_EQUAL"  # metadata only (any file of the profile folder)
        if key.count("/") != 1:
            return None
        leaf = api.name_key(key.partition("/")[2])
        new = kept.get(leaf)
        if leaf == "SKYRIMPREFS.INI":
            return "PREFS_REWRITE" if plain(rb) and plain(ra) and rb[4] is not None and ra[4] is not None and rb[4] != ra[4] else None
        if leaf in ("INITWEAKS.INI", "LOCKEDORDER.TXT"):
            pinned = api.TF_ADDED_PINNED[leaf.lower()]
            return "ADDED_PINNED" if rb is None and plain(ra) and new is not None and digest(new) == pinned and ra[4] == pinned else None
        if leaf == "SKYRIM.INI":
            suffix, seed = api.MO2_SKYRIM_INI_APPEND, None if new is None else new[:-len(api.MO2_SKYRIM_INI_APPEND)]
            return ("SEED_INI_APPEND" if plain(rb) and plain(ra) and rb[4] is not None and new is not None and digest(new) == ra[4] and new.endswith(suffix)
                    and digest(seed) == rb[4] and (seed == b"" or seed.endswith(b"\r\n")) else None)
        if leaf == "SKYRIMCUSTOM.INI":
            return ("CUSTOM_INI_LOCAL_SAVES" if plain(rb) and plain(ra) and rb[2] == 0 and rb[4] == api.TF_EMPTY_SHA256 and new == api.MO2_SKYRIM_CUSTOM_INI
                    and ra[4] == api.TF_CUSTOM_INI_SHA256 else None)
        if leaf in ("MODLIST.TXT", "PLUGINS.TXT", "LOADORDER.TXT"):
            old = lists_before.get(leaf.lower())
            if (not plain(rb) or not plain(ra) or rb[4] is None or ra[4] is None or old is None or new is None
                    or digest(old) != rb[4] or digest(new) != ra[4]):  # both rows plain with a sha256, the before bytes bound to the manifest's row, the after bytes the observation's
                return None
            kind = leaf.partition(".")[0].lower()
            parsed_old, parsed_new = cls.list_entries(kind, old), cls.list_entries(kind, new)
            plugins = kept.get("PLUGINS.TXT")  # the after plugins.txt, parsed: only the loadorder rule reads it (None when it is not kept or does not parse)
            parsed_plugins = None if plugins is None else cls.list_entries("plugins", plugins)
            if parsed_old is None or parsed_new is None:
                return None
            return "LIST_REWRITE" if cls.list_allowed(kind, parsed_old, parsed_new, parsed_plugins) else None
        return None

    @classmethod
    def trial_changes(cls, before, after, *, lists_before=None, kept=None):
        """The three results of comparing two trial observations (PLAN-S5a-3m section 3), what the later Table F reads:
        trial_changes: the sorted names that differ and meet no rule (profile:<row> and tree:<row>; what Table F maps to LISTS_*, INI and profile-change rows);
        trial_rewrite: one {"path", "rule", "before", "after"} per profile change that meets a rule of rewrite_rule (MO2's measured launch rewrite), sorted by path, disjoint from
        trial_changes; trial_lists: {leaf: [before, after]} for the four list leaves, each a sha256, None (absent) or NOT_HASHED (present without a sha256, or not a plain file).
        `lists_before` is {lower-case leaf: bytes} of trial-lists-before.json and `kept` the bytes trial_observation(keep=) left for the after observation; both default to none,
        so only the rules that need no bytes can apply."""
        b, a = {r[0]: r for r in before["profile"]}, {r[0]: r for r in after["profile"]}
        lists_before, kept = lists_before or {}, kept or {}
        changes, rewrite = [], []
        for k in sorted(set(a) | set(b)):
            rb, ra = b.get(k), a.get(k)
            if rb == ra:
                continue
            rule = cls.rewrite_rule(k, rb, ra, lists_before, kept)
            if rule is None:
                changes.append(f"profile:{k}")
            else:
                rewrite.append({"path": f"profile:{k}", "rule": rule, "before": None if rb is None else rb[4], "after": ra[4]})

        def listed(rows, leaf):
            hits = [row for key, row in rows.items() if key.count("/") == 1 and api.name_key(key.partition("/")[2]) == api.name_key(leaf)]
            if not hits:
                return None
            return hits[0][4] if len(hits) == 1 and hits[0][1] == "file" and hits[0][4] is not None else api.TF_NOT_HASHED
        lists = {leaf: [listed(b, leaf), listed(a, leaf)] for leaf in api.TF_TRIAL_LISTS}
        changes += [f"tree:{k}" for k in sorted(set(before["trees"]) | set(after["trees"])) if before["trees"].get(k) != after["trees"].get(k)]
        return {"trial_changes": changes, "trial_rewrite": rewrite, "trial_lists": lists}

    @staticmethod
    def lists_before_document(kept):
        """trial-lists-before.json (TRIAL_LISTS_BEFORE_SCHEMA): the kept bytes of the list files present when the manifest's trial observation was taken, as leaf -> size, sha256 and
        base64 bytes. Evidence for the rules after the launch; it is never restored."""
        files = {}
        for leaf in api.TF_TRIAL_LISTS:
            raw = kept.get(api.name_key(leaf))
            if raw is not None:
                files[leaf] = {"bytes": len(raw), "sha256": digest(raw), "base64": base64.b64encode(raw).decode("ascii")}
        return {"schema": TRIAL_LISTS_BEFORE_SCHEMA, "files": files}

    @staticmethod
    def lists_before_bytes(doc):
        """{leaf: bytes} of a trial-lists-before.json document, or {} when it is not exactly that closed form (a missing or malformed document binds nothing: no list rule applies)."""
        try:
            if (not isinstance(doc, dict) or set(doc) != {"schema", "files"} or doc["schema"] != TRIAL_LISTS_BEFORE_SCHEMA or not isinstance(doc["files"], dict)
                    or not set(doc["files"]) <= set(api.TF_TRIAL_LISTS)):
                return {}
            out = {}
            for leaf, row in doc["files"].items():
                if not isinstance(row, dict) or set(row) != {"bytes", "sha256", "base64"} or type(row["bytes"]) is not int or not isinstance(row["base64"], str):
                    return {}
                raw = base64.b64decode(row["base64"], validate=True)
                if len(raw) != row["bytes"] or not 0 <= len(raw) <= api.NI_INI_LIMIT or not _hex_ok(row["sha256"]) or digest(raw) != row["sha256"]:
                    return {}
                out[leaf] = raw
            return out
        except (ValueError, TypeError):
            return {}

    @staticmethod
    def marker_problem(marker):
        if (not isinstance(marker, dict) or set(marker) != MARKER_KEYS or not isinstance(marker["run"], str) or not 0 < len(marker["run"]) <= 1024
                or not _hex_ok(marker["snapshot_sha256"]) or not _hex_ok(marker["launch_plan_sha256"]) or not _root_id_ok(marker["root_id"])):
            return "MARKER_MALFORMED"
        return None

    @classmethod
    def read_marker(cls, root):
        """The strictly validated pending marker of `root`: Stop RUNTIME_MARKER_INVALID when it is missing, not a plain file or malformed."""
        try:
            doc = _decode(api._dedicated_plain_file(Path(root).joinpath(*api.LAUNCH_RESTORE_PENDING), 4096))
        except (OSError, ValueError, Stop):
            raise Stop("RUNTIME_MARKER_INVALID") from None
        if cls.marker_problem(doc) is not None:
            raise Stop("RUNTIME_MARKER_INVALID")
        return doc

    @classmethod
    def write_marker(cls, root, marker):
        """Create-only and atomic (temp name, then os.rename, which refuses an existing marker). The first mutation of a launch; only S5a-4b and tests call it."""
        if cls.marker_problem(marker) is not None:
            raise Stop("RUNTIME_MARKER_INVALID")
        folder = Path(root) / "modops"
        plain_chain(folder)
        final, temp = api.win_long(folder / "launch-restore-pending.json"), api.win_long(folder / "launch-restore-pending.json.modops-tmp")
        try:
            with open(temp, "xb") as stream:
                stream.write(canonical(marker))
                stream.flush()
                os.fsync(stream.fileno())
            os.rename(temp, final)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(temp)

    @classmethod
    def remove_marker(cls, root, marker):
        """Remove the marker if and only if it is still exactly `marker`; the LAST step of a verified restore. A reader that holds the file open (the launcher's timer reads it
        every second) can make the unlink fail with a sharing violation (ERROR_SHARING_VIOLATION, 32): that one error is retried a few times, bounded (MARKER_UNLINK_TRIES
        tries, MARKER_UNLINK_PAUSE seconds apart), and any other error, or the last failure, surfaces as before (a locked file is never forced)."""
        if cls.read_marker(root) != marker:
            raise Stop("RUNTIME_MARKER_INVALID")
        path = api.win_long(Path(root).joinpath(*api.LAUNCH_RESTORE_PENDING))
        for attempt in range(MARKER_UNLINK_TRIES):
            try:
                os.unlink(path)
                break
            except OSError as exc:
                if getattr(exc, "winerror", None) != MARKER_SHARING_VIOLATION or attempt == MARKER_UNLINK_TRIES - 1:
                    raise
                marker_unlink_sleep(MARKER_UNLINK_PAUSE)
        if api.ni_lookup(Path(root).joinpath(*api.LAUNCH_RESTORE_PENDING)) != "absent":
            raise Stop("RUNTIME_MARKER_INVALID")

    def __init__(self, root, manifest, rows, scope, *, check, bundle=None, ini=None, read_ini=None, marker=None, protected=(), census=None,
                 sleep=time.sleep, clock=time.monotonic, rollback_receipt=None, run_id=None):
        self.root = Path(os.path.abspath(str(root)))
        for folder in protected:  # the formal-save roots, the configured real MO2 instance and the game folder are never written (SAFETY-9)
            if api.dedicated_overlap(self.root, folder):
                raise Stop("RUNTIME_RESTORE_PROTECTED")
        self.manifest, self.rows, self.scope, self.bundle, self.marker = manifest, rows, dict(scope), bundle, marker
        self.ini, self.read_ini, self._check, self._census = ini, read_ini, check, census
        self._sleep, self._clock, self._deadline, self.files = sleep, clock, None, {}
        # AUTO-S0 repair (D2, D6): the receipt of the owned launch that this restore undoes and the run it belongs to; settle dispatches nothing without them
        self.rollback_receipt, self.run_id = rollback_receipt, run_id

    def tick(self):
        self._check()
        if self._deadline is not None and self._clock() > self._deadline:
            raise Stop("RUNTIME_RESTORE_BUDGET")

    def _path(self, rel):
        if rel == ".":
            return self.root
        path = self.root.joinpath(*self.parts(rel))
        plain_chain(path.parent)
        return path

    def _observe(self):
        return self.observe(self.root, self.tick, self.scope)

    def _bind(self):
        problem = self.manifest_problem(self.manifest, self.bundle)
        if problem is not None or self.bundle is None:
            raise Stop("RUNTIME_RESTORE_BUNDLE")
        self.files = {f["path"]: f for f in self.manifest["files"]}

    # -- Table S rows S3-S7 and the closed gate in front of them ------------------------------------------------------------------------------

    @staticmethod
    def close_problem(close):
        """S1: the owned-process teardown is not proven."""
        if not isinstance(close, dict):
            return True
        forced = close.get("forced")
        return (close.get("job_acquired") is not True or close.get("cleanup_proven") is not True or close.get("close_errors") != []
                or bool(forced) and (not isinstance(forced, dict) or forced.get("accounting_after") != "EMPTY"))

    @staticmethod
    def pre_restore_row(pre):
        """(row, terminal, code, clean) of the classified pre-restore row. Clean ONLY when (row, terminal, code) is in CLEAN_OUTCOMES; a malformed or
        unknown row is a blocker (never a flag a caller can pass)."""
        if not isinstance(pre, dict) or set(pre) != {"table", "row", "terminal", "code"} or any(not isinstance(v, str) for v in pre.values()):
            return "MALFORMED", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", False
        key = (pre["row"], pre["terminal"], pre["code"])
        if key not in CLEAN_OUTCOMES and pre["terminal"] not in ("HARD_STOP", "ROLLBACK_FAILED"):
            return "MALFORMED", "HARD_STOP", "RUNTIME_OUTCOME_UNLISTED", False
        return (*key, key in CLEAN_OUTCOMES)

    def capture_evidence(self, publish):
        """Step 3, read-only for the instance: new or changed files under logs/ and crashDumps/ (at most 64 files and 32 MiB, plain paths, webcache
        excluded) are handed to `publish("evidence/<path>", bytes)`; any new or changed crashDumps entry is reported in crash_dumps."""
        pre = {r[0]: r for r in self.rows}
        picked, total, omitted, crash = [], 0, 0, []
        for row in self._observe()["rows"]:
            k = self.keys(row[0])
            if k[0] not in ("LOGS", "CRASHDUMPS") or pre.get(row[0]) == row:
                continue
            if k[0] == "CRASHDUMPS":
                crash.append(row[0])
            if row[1] != "file":
                continue
            if len(picked) >= EVIDENCE_MAX_FILES or total + row[4] > EVIDENCE_MAX_BYTES:
                omitted += 1
                continue
            raw = self._read(self._path(row[0]), row, self.tick)
            publish("evidence/" + row[0], raw)
            picked.append({"path": row[0], "bytes": len(raw), "sha256": digest(raw)})
            total += len(raw)
        return {"files": picked, "crash_dumps": sorted(crash), "omitted": omitted}

    def plan(self, live):
        """The class-checked diff of the live rows against the preimage rows: restore, remove (top-most new entries), their parents and the unscoped
        paths (`bad`: an IMMUTABLE change, an unknown new entry, a vanished or retyped entry). Nothing is written."""
        pre, now = {r[0]: r for r in self.rows}, {r[0]: r for r in live}
        restore, new, bad = [], [], []
        for rel in sorted(set(pre) | set(now)):
            a, b = pre.get(rel), now.get(rel)
            if a == b or a is not None and b is not None and a[1] == b[1] == "dir":
                continue  # an unchanged row, or a folder whose stamp changed (judged below)
            if a is not None and a[1] == "file" and (b is None or b[1] == "file"):
                (restore if self.is_copy(rel) and rel in self.files else bad).append(rel)
            elif a is None:
                (new if self.is_new(rel) else bad).append(rel)
            else:
                bad.append(rel)
        newset = set(new)
        parent = lambda rel: rel.rpartition("/")[0] or "."
        tops = [rel for rel in new if parent(rel) not in newset]
        # A folder whose stamp changed is benign only where class members can live (the root, a DELETE-NEW zone, the parent of a COPY file, a plugins/
        # folder that may gain a __pycache__): it is then listed as a parent, so a re-run after an interrupted restore is explained too. Any other is IMMUTABLE.
        zone = {".", *(parent(f) for f in self.files)}
        stamped = [rel for rel in sorted(set(pre) & set(now)) if pre[rel] != now[rel] and pre[rel][1] == now[rel][1] == "dir"]
        bad += [rel for rel in stamped if rel not in zone and not self.is_new(rel) and self.keys(rel)[0] != "PLUGINS"]
        parents = sorted({parent(rel) for rel in [*restore, *tops]} | {rel for rel in stamped if rel not in bad})
        return {"restore": restore, "remove": tops, "remove_count": len(new), "parents": parents, "bad": sorted(set(bad))}

    def _write_copy(self, rel, data, entry):
        path = self._path(rel)
        long, temp = api.win_long(path), api.win_long(path.with_name(path.name + ".modops-restore-tmp"))
        self.tick()
        with contextlib.suppress(FileNotFoundError):  # a stale temp of an interrupted restore is a DELETE-NEW name: replace it
            st = os.lstat(temp)
            if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode):
                raise Stop("RUNTIME_RESTORE_PATH")
            os.unlink(temp)
        with contextlib.suppress(FileNotFoundError):
            _plain = os.lstat(long)
            if api._acq_is_link(_plain) or not stat.S_ISREG(_plain.st_mode) or _plain.st_nlink != 1:
                raise Stop("RUNTIME_RESTORE_PATH")
        try:
            with open(temp, "xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.utime(temp, ns=(entry["mtime_ns"], entry["mtime_ns"]))
            self.tick()
            plain_chain(path.parent)  # again immediately before the replace
            os.replace(temp, long)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(temp)
        st = os.lstat(long)
        if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise Stop("RUNTIME_RESTORE_PATH")
        return _stamp(st)

    @staticmethod
    def _same_plain_dir(path, long, before):
        """F-xr-2: `path` is still the plain folder `before` (an lstat taken a moment ago) described: no link anywhere in its chain, a folder, and the same volume and file id. A
        same-user process that swapped it for a junction in the window would otherwise make the scan, the hashing and the unlinks of _remove leave the instance. Any change, or an
        answer that cannot be had, is RUNTIME_RESTORE_PATH (the engine's S5, the marker kept)."""
        try:
            plain_chain(path)
            now = os.lstat(long)
        except (Stop, OSError, api.ModopsError):
            raise Stop("RUNTIME_RESTORE_PATH") from None
        if api._acq_is_link(now) or not stat.S_ISDIR(now.st_mode) or (now.st_dev, now.st_ino) != (before.st_dev, before.st_ino):
            raise Stop("RUNTIME_RESTORE_PATH")

    @classmethod
    def _parent_unchanged(cls, path, parent):
        """F-xr-2: the folder `path` is listed in is still the folder that was scanned. `parent` is (its path, its long form, its lstat) from the scan, or None for a top-level entry,
        whose folder is only checked to be a plain chain (the verified path of apply built it a moment ago). Asked before the lstat of an entry and again immediately before the call
        that deletes it, so a folder swapped for a junction after the scan cannot route the hashing or the unlink out of the instance."""
        if parent is not None:
            cls._same_plain_dir(*parent)
            return
        try:
            plain_chain(path.parent)
        except (Stop, OSError, api.ModopsError):
            raise Stop("RUNTIME_RESTORE_PATH") from None

    def _remove(self, path, rel, out, budget, parent=None):
        self.tick()
        long = api.win_long(path)
        self._parent_unchanged(path, parent)
        try:
            st = os.lstat(long)
        except FileNotFoundError:
            return  # already gone (for example a stale temp the restore itself replaced)
        if len(out) >= REMOVE_MAX_ENTRIES:
            raise Stop("RUNTIME_RESTORE_UNSCOPED")
        if api._acq_is_link(st):  # the link itself, never what it points at
            out.append({"path": rel, "kind": "link", "bytes": 0, "sha256": None})
            self._parent_unchanged(path, parent)
            (os.rmdir if getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY else os.unlink)(long)
        elif stat.S_ISDIR(st.st_mode):
            self._same_plain_dir(path, long, st)  # F-xr-2: immediately before the scan, as _write_copy checks its parents before the replace
            with os.scandir(long) as it:
                names = sorted(e.name for e in it)
            for name in names:
                self._remove(path / name, rel + "/" + name, out, budget, (path, long, st))
            out.append({"path": rel, "kind": "dir", "bytes": 0, "sha256": None})
            self._same_plain_dir(path, long, st)  # and again before the folder itself goes
            os.rmdir(long)
        elif stat.S_ISREG(st.st_mode):
            sha = None  # sha256 only within bounds, and never for webcache (name and size only)
            if self.keys(rel)[0] != "WEBCACHE" and st.st_size <= REMOVE_HASH_FILE and budget[0] >= st.st_size:
                sha, budget[0] = digest(self._read(path, [rel, "file", *_stamp(st)], self.tick)), budget[0] - st.st_size
            out.append({"path": rel, "kind": "file", "bytes": st.st_size, "sha256": sha})
            self._parent_unchanged(path, parent)
            os.unlink(long)  # a locked or read-only file is never forced: it surfaces as S5 and the marker stays
        else:
            raise Stop("RUNTIME_RESTORE_PATH")

    def apply(self, plan):
        """COPY restore (temp + os.replace), then DELETE-NEW removal; the frozen restore record. Only settle calls this, after a clean outcome."""
        record = {"schema": RESTORE_RECORD_SCHEMA, "root_id": self.manifest["root_id"], "snapshot_sha256": digest(canonical(self.manifest)),
                  "restored": [], "removed": [], "parents": []}
        for rel in plan["restore"]:
            entry = self.files[rel]
            stamp = self._write_copy(rel, self.bundle[entry["offset"]:entry["offset"] + entry["bytes"]], entry)
            record["restored"].append({"path": rel, "bytes": entry["bytes"], "sha256": entry["sha256"], "stamp": stamp})
        budget = [REMOVE_HASH_BUDGET]
        for rel in plan["remove"]:
            self._remove(self._path(rel), rel, record["removed"], budget)
        for rel in plan["parents"]:
            st = os.lstat(api.win_long(self._path(rel)))
            if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise Stop("RUNTIME_RESTORE_PATH")
            record["parents"].append({"path": rel, "stamp": _stamp(st)})
        return record

    @staticmethod
    def record_problem(record):
        try:
            if (not isinstance(record, dict) or set(record) != {"schema", "root_id", "snapshot_sha256", "restored", "removed", "parents"}
                    or record["schema"] != RESTORE_RECORD_SCHEMA or not _root_id_ok(record["root_id"]) or not _hex_ok(record["snapshot_sha256"])):
                return "RECORD_SHAPE"
            for key in ("restored", "removed", "parents"):
                if not isinstance(record[key], list) or len(record[key]) > REMOVE_MAX_ENTRIES + SNAPSHOT_MAX_FILES:
                    return "RECORD_SHAPE"
            for r in record["restored"]:
                if (not isinstance(r, dict) or set(r) != {"path", "bytes", "sha256", "stamp"} or not isinstance(r["path"], str) or type(r["bytes"]) is not int
                        or not _hex_ok(r["sha256"]) or not isinstance(r["stamp"], list) or len(r["stamp"]) != 5 or any(type(v) is not int for v in r["stamp"])):
                    return "RECORD_RESTORED"
            for r in record["parents"]:
                if (not isinstance(r, dict) or set(r) != {"path", "stamp"} or not isinstance(r["path"], str) or not isinstance(r["stamp"], list)
                        or len(r["stamp"]) != 5 or any(type(v) is not int for v in r["stamp"])):
                    return "RECORD_PARENTS"
            for r in record["removed"]:
                if (not isinstance(r, dict) or set(r) != {"path", "kind", "bytes", "sha256"} or not isinstance(r["path"], str)
                        or r["kind"] not in ("file", "dir", "link") or type(r["bytes"]) is not int or r["sha256"] is not None and not _hex_ok(r["sha256"])):
                    return "RECORD_REMOVED"
        except (KeyError, TypeError):
            return "RECORD_SHAPE"
        return None

    def verify_restored(self, record):
        """ASTRA-11, in this order, reading only: (1) the live restored-file bytes against the snapshot hashes, (2) the live metadata of every restored path
        and parent folder against the frozen record, (3) the name set of every COPY/DELETE-NEW folder against the snapshot, and only then (4) the observation
        with exactly the rows the record lists normalized to their preimage rows against the preimage digest; every other row stays an exact comparison;
        (5) read_ini() == the preflight INI. Returns the fixed code of the first defect, else None. Used after the restore, as R6 and again at closure."""
        try:
            if self.manifest_problem(self.manifest) is not None or self.record_problem(record) is not None:
                return "RECORD_INVALID"
            self.files = {f["path"]: f for f in self.manifest["files"]}
            pre = {r[0]: r for r in self.rows}
            if (record["root_id"] != self.manifest["root_id"] or record["snapshot_sha256"] != digest(canonical(self.manifest))
                    or any(pre.get(r["path"], (None, None))[1] != "dir" for r in record["parents"])):
                return "RECORD_FOREIGN"
            for r in record["restored"]:
                f = self.files.get(r["path"])
                if f is None or (r["bytes"], r["sha256"]) != (f["bytes"], f["sha256"]):
                    return "RECORD_FOREIGN"
                st = os.lstat(api.win_long(self._path(r["path"])))
                if (api._acq_is_link(st) or not stat.S_ISREG(st.st_mode)
                        or digest(self._read(self._path(r["path"]), [r["path"], "file", *_stamp(st)], self.tick)) != f["sha256"]):
                    return "RESTORED_BYTES"
            for r in [*record["restored"], *record["parents"]]:
                self.tick()
                if _stamp(os.lstat(api.win_long(self._path(r["path"])))) != r["stamp"]:
                    return "RESTORED_METADATA"
            children = {}
            for rel in pre:
                if rel == ".":
                    continue
                children.setdefault(rel.rpartition("/")[0] or ".", set()).add(rel.rpartition("/")[2])
            exempt = set(self.scope.get("trees", ())) | set(self.scope.get("files", ())) | set(self.scope.get("containers", ())) | {MARKER_REL}
            folders = {r["path"] for r in record["parents"]} | {rel for rel, r in pre.items() if r[1] == "dir" and self.is_new(rel)}
            for rel in sorted(folders):
                self.tick()
                with os.scandir(api.win_long(self._path(rel))) as it:
                    names = {e.name for e in it if (rel + "/" + e.name if rel != "." else e.name) not in exempt}
                if names != children.get(rel, set()):
                    return "NAME_SET"
            allowed = {r["path"] for r in [*record["restored"], *record["parents"]]}
            live = self._observe()["rows"]
            if _rows_digest([pre[r[0]] if r[0] in allowed and r[0] in pre else r for r in live]) != self.manifest["observation"]["sha256"]:
                return "OBSERVATION"
            if len(live) != self.manifest["observation"]["entries"]:
                return "OBSERVATION"
            if self.read_ini is None or self.ini is None or self.read_ini() != self.ini:
                return "INI_CHANGED"
        except Stop as exc:
            return exc.code if exc.code == "RUNTIME_RESTORE_BUDGET" else "OBSERVATION_UNAVAILABLE"
        except (OSError, ValueError, KeyError, TypeError, api.ModopsError):
            return "VERIFY_UNAVAILABLE"
        return None

    def settle(self, *, close, formal, pre_restore, publish, recovery=False, facts=None):
        """Table S. S1, S2 and S2b are decided before any restore write; a blocker (every row but the clean ones of CLEAN_OUTCOMES) keeps the marker,
        publishes diagnostics through `publish(name, bytes)` and writes NOTHING to the instance (ASTRA-5). Recovery (owner-started, S5a-3b) skips S1 and
        S2b because it exists for retained blockers; it still requires a proven formal state, an empty complete census and the marker."""
        def done(row, code=None, terminal=None, exit_code=0, marker="RETAINED", alarm=False, **more):
            result = {"row": row, "code": code, "terminal": terminal, "exit": exit_code, "marker": marker, "alarm": alarm, "recovery": recovery,
                      "restore_record_sha256": None, "reasons": [], "facts": facts or {}, "published": True}
            result.update(more)
            if row != "S7":
                try:
                    publish("launch-restore-result.json", canonical(result))
                except Exception:
                    result["published"] = False
            return result
        if not recovery and self.close_problem(close):
            return done("S1", "RUNTIME_CLEANUP_UNPROVEN", "ROLLBACK_FAILED", 5)
        status = formal.get("status") if isinstance(formal, dict) else None
        if status != "PASS":
            return done("S2", "FORMAL_SAVE_CHANGED" if status == "CHANGED" else "FORMAL_SAVE_PROTECTION_FAILED", "HARD_STOP", 1, alarm=True, safety=True)
        if not recovery:
            row, terminal, code, clean = self.pre_restore_row(pre_restore)
            if not clean:
                return done("S2b", code, terminal, TERMINAL_EXITS.get(terminal, 1), pre_restore=row)
        try:  # an exception before step 6 is S3
            if self.marker is None or self.read_marker(self.root) != self.marker:
                return done("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, alarm=True, reasons=["MARKER"])
            # Review S0-2 E3: the activity is evaluated once, here at the rollback entry, before anything else; there is no wait for it to clear. Owner or modlist activity ends
            # this call at S4 (below, by the entry's DEFER) with the marker retained and nothing written; a later, separately started Restore revalidates everything again.
            census = (self._census or guarded_census)()
            if not isinstance(census, dict) or census.get("complete") is not True:
                return done("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, alarm=True, reasons=["CENSUS_INCOMPLETE"])
        except Exception as exc:
            return done("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, alarm=True, reasons=[getattr(exc, "code", type(exc).__name__)])
        # AUTO-S0 repair (D2, D6): the rollback entry of tools/autonomy.py, immediately before the first write of the restore. It needs the receipt of the owned launch it undoes,
        # finds no owner or modlist process (the census again) and the formal saves as the caller verified them; a refusal keeps the marker and is a row of Table S.
        def rollback_activity():   # the census taken right before this entry: no second observation
            if not isinstance(census, dict) or census.get("complete") is not True:
                raise Stop("RUNTIME_RESTORE_BLOCKED")
            return bool(census.get("matches"))
        decision, _ = api.toolkit_sibling("autonomy").guarded_entry(
            "rollback", "observed_launch", None, lambda: None, activity=rollback_activity, formal_save=lambda: "UNCHANGED" if status == "PASS" else "CHANGED",
            stop=lambda: False, run_id=self.run_id, receipt=self.rollback_receipt)
        if decision.kind != "PROCEED":
            if decision.reason == "OWNER_ACTIVE":   # review S0-3 H1: a non-mutating DEFER end to end (Table S row S4: marker RETAINED, nothing written, no alarm)
                return done("S4", "RUNTIME_RESTORE_DEFERRED", "DEFER", 4)
            if decision.reason in ("FORMAL_SAVE_DELTA", "FORMAL_SAVE_UNKNOWN"):
                return done("S2", "FORMAL_SAVE_CHANGED" if decision.reason == "FORMAL_SAVE_DELTA" else "FORMAL_SAVE_PROTECTION_FAILED", "HARD_STOP", 1, alarm=True, safety=True)
            return done("S3", "RUNTIME_RESTORE_BLOCKED", "HARD_STOP", 1, alarm=True, reasons=["CENSUS_INCOMPLETE" if decision.reason == "ACTIVITY_UNKNOWN" else decision.reason])
        self._deadline = self._clock() + RESTORE_BUDGET
        try:  # from step 6 on, an exception is S5
            self._bind()
            try:
                plan = self.plan(self._observe()["rows"])
            except Stop as exc:
                if exc.code == "RUNTIME_RESTORE_BUDGET":
                    raise
                return done("S6", "RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5, reasons=[exc.code])
            if plan["bad"] or plan["remove_count"] > REMOVE_MAX_ENTRIES:
                return done("S6", "RUNTIME_RESTORE_UNSCOPED", "ROLLBACK_FAILED", 5, paths=plan["bad"][:256], remove_count=plan["remove_count"])
            record = self.apply(plan)
            raw = canonical(record)
            publish("restore-record.json", raw)
            problem = self.verify_restored(record)
            if problem is not None:
                return done("S5", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5, reasons=[problem])
            self.remove_marker(self.root, self.marker)  # LAST
        except Exception as exc:
            return done("S5", "RUNTIME_RESTORE_FAILED", "ROLLBACK_FAILED", 5, reasons=[getattr(exc, "code", type(exc).__name__)])
        finally:
            self._deadline = None
        return done("S7", None, None, 0, marker="REMOVED", restore_record_sha256=digest(raw))

    # -- the launch binding validator (ASTRA-1, ASTRA-4) --------------------------------------------------------------------------------------

    @classmethod
    def binding_problem(cls, run_dir, marker, *, session=None, mode, root=None):
        """The fixed code of the first reason the pending `marker` is NOT bound, else None. Read-only and bounded; any surprise is a problem, never a pass.
        mode "live" (the producer; needs `session`) and "interrupted" (recovery of a dead run) require the run's verified ACTIVE runtime intent to list the
        launch plan; "finalized" (recovery of a blocker) requires the run's durable runtime outcome document, which retains the same plan binding.
        With `session`, the plan's session must equal it. The run is verified with the journal's own structural validator (self digest, schema, files,
        outcomes, intent), caps lifted: this is not an authorization check and needs no consent or policy."""
        try:
            return cls._binding_problem(run_dir, marker, session, mode, root)
        except Exception:
            return "BINDING_UNVERIFIABLE"

    @classmethod
    def _listed(cls, run, doc, rel):
        record = next((r for r in doc["files"] if r["path"] == rel), None)
        if record is None:
            return None
        try:
            path = run.joinpath(*rel.split("/"))
            plain_chain(path.parent)
            if plain_file(path).st_size != record["bytes"] or record["bytes"] > REPORT_LIMIT:
                return None
            raw = path.read_bytes()
        except (Stop, OSError):
            return None
        return raw if len(raw) == record["bytes"] and digest(raw) == record["sha256"] else None

    @classmethod
    def _binding_problem(cls, run_dir, marker, session, mode, root):
        if mode not in ("live", "interrupted", "finalized"):
            return "MODE_INVALID"
        if cls.marker_problem(marker) is not None:
            return "MARKER_MALFORMED"
        if mode == "live" and session is None:
            return "SESSION_REQUIRED"
        if session is not None and not (isinstance(session, str) and SESSION_RE.fullmatch(session)):
            return "SESSION_INVALID"
        run = Path(os.path.abspath(str(run_dir)))
        plain_chain(run)
        if os.path.normcase(os.path.realpath(marker["run"])) != os.path.normcase(os.path.realpath(run)):  # 8.3 and long spellings are one run
            return "RUN_FOREIGN"
        if _read_created(run / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES:
            return "RUN_INVALID"
        try:
            doc = _decode(_read_created(run / "run.json", RUN_LIMIT))
            RunJournal._validate(doc, dict.fromkeys(COUNTERS, 1 << 62))
        except (Stop, OSError):
            return "RUN_INVALID"
        target = Path(os.path.abspath(doc["inputs"]["target"]))
        if root is not None and api.dedicated_root_id(Path(root)) != api.dedicated_root_id(target):
            return "ROOT_FOREIGN"
        current = api.dedicated_root_id(target)
        try:
            dedicated = api.dedicated_marker_read(target)
        except api.ModopsError:
            return "DEDICATED_MARKER_INVALID"
        if marker["root_id"] != current or dedicated["root_id"] != current or os.path.normcase(dedicated["root"]) != os.path.normcase(str(target)):
            return "ROOT_FOREIGN"
        found = [r for r in doc["files"] if r["sha256"] == marker["launch_plan_sha256"] and PLAN_PATH.fullmatch(r["path"])]
        if len(found) != 1:
            return "PLAN_STALE"
        raw = cls._listed(run, doc, found[0]["path"])
        if raw is None:
            return "PLAN_CHANGED"
        plan = _decode(raw)
        if launch_plan_problem(plan) is not None:
            return "PLAN_INVALID"
        if plan["marker_descriptor"] != {k: marker[k] for k in ("run", "snapshot_sha256", "root_id")}:
            return "DESCRIPTOR_MISMATCH"
        if session is not None and plan["session"] != session:
            return "SESSION_FOREIGN"
        if mode in ("live", "interrupted"):
            active = doc["active"]
            if doc["terminal"] is not None or active is None or active["stage"] != "runtime":
                return "INTENT_MISSING"
            if found[0] not in active["inputs"]:
                return "INTENT_FOREIGN"
            return None
        rows = [r for r in doc["outcomes"] if r["stage"] == "runtime"]
        if doc["active"] is not None or doc["terminal"] is None or len(rows) != 1:
            return "OUTCOME_MISSING"
        outcome_raw = cls._listed(run, doc, f"stages/{rows[0]['sequence']:05d}-runtime/runtime-outcome.json")
        if outcome_raw is None:
            return "OUTCOME_MISSING"
        outcome = _decode(outcome_raw)
        if runtime_outcome_problem(outcome) is not None:
            return "OUTCOME_INVALID"
        if (outcome["launch_plan_sha256"] != marker["launch_plan_sha256"] or outcome["marker_descriptor"] != plan["marker_descriptor"]
                or outcome["session"] != plan["session"] or outcome["marker_disposition"] != "RETAINED"):
            return "OUTCOME_FOREIGN"
        return None


def verify_launch_marker_command(run_dir, session, json_out):
    """modops.py autopilot --verify-launch-marker <run dir> --session <id> --json <file>: read-only, writes only its create-only JSON verdict
    (outside every protected folder, checked before the evaluation and again before the write). Exit 0 when the marker is bound, 1 when it is not."""
    root = api.AUTOPILOT_MO2_ROOT
    if not isinstance(root, str) or not root or not session or not json_out:
        print("autopilot --verify-launch-marker: needs --session, --json and a configured autopilot_mo2_root", file=sys.stderr)
        return 2
    api.dedicated_output_check(json_out, root)
    try:
        problem = LaunchRestore.binding_problem(run_dir, LaunchRestore.read_marker(root), session=session, mode="live", root=root)
    except Stop as exc:
        problem = exc.code
    doc = {"schema": MARKER_CHECK_SCHEMA, "ok": problem is None, "mode": "live", "problem": problem, "session": session, "run": os.path.abspath(str(run_dir))}
    api.dedicated_publish(json_out, root, canonical(doc) + b"\n")
    print("launch marker: " + ("bound" if problem is None else problem))
    return 0 if problem is None else 1


class RecoveryGuard:
    """The exclusive, target-identity-bound, process-lifetime recovery guard (ASTRA-4): a named kernel mutex keyed by the dedicated root's identity. Runtime
    holds it from before the marker is written through its disposition; recovery refuses a live holder and takes it before any write. It is acquired
    without waiting and the OS releases it when the holder's process ends (an abandoned mutex counts as free: the holder died). A process census or a
    launcher 'Occupied' state is not ownership. It touches no file and no lock of an installer or run."""
    NAMESPACE = "Global"
    held = {}

    def __init__(self, name, handle):
        self.name, self.handle = name, handle

    @classmethod
    def mutex_name(cls, root_id):
        if not _root_id_ok(root_id):
            raise Stop("RUNTIME_RECOVERY_GUARD_UNAVAILABLE")
        return f"{cls.NAMESPACE}\\SkyrimModOps-LaunchRecovery-v1-" + digest(canonical(list(root_id)))[:32]

    @classmethod
    def acquire(cls, root_id):
        """The guard, or None when a live holder (another process, or this one) has it. Any failure to ask is Stop RUNTIME_RECOVERY_GUARD_UNAVAILABLE."""
        if os.name != "nt":
            raise Stop("RUNTIME_RECOVERY_GUARD_UNAVAILABLE")
        name = cls.mutex_name(root_id)
        if name in cls.held:
            return None
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes, k32.CreateMutexW.restype = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE
        k32.WaitForSingleObject.argtypes, k32.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k32.CreateMutexW(None, False, name)
        if not handle:
            raise Stop("RUNTIME_RECOVERY_GUARD_UNAVAILABLE")
        state = k32.WaitForSingleObject(handle, 0)
        if state in (0, 0x80):  # WAIT_OBJECT_0, WAIT_ABANDONED
            cls.held[name] = handle
            return cls(name, handle)
        k32.CloseHandle(handle)
        if state == 0x102:  # WAIT_TIMEOUT: a live holder
            return None
        raise Stop("RUNTIME_RECOVERY_GUARD_UNAVAILABLE")

    def release(self):
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.ReleaseMutex.argtypes = k32.CloseHandle.argtypes = [wintypes.HANDLE]
        if self.held.pop(self.name, None) is not None:
            k32.ReleaseMutex(self.handle)
            k32.CloseHandle(self.handle)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


def outside_registry(check=lambda: None):
    """{key: {value name: text}} of HKCU\\Software\\Mod Organizer*, the nxm ProgID and its URL association (bounded; tests replace this function)."""
    import winreg
    out, count = {}, [0]

    def walk(path):
        check()
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            return
        with key:
            count[0] += 1
            if count[0] > 5000:
                raise Stop("RUNTIME_CENSUS_LIMIT")
            values, index = {}, 0
            while True:
                try:
                    name, data, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                values[name] = repr(data)
                index += 1
            out[path] = values
            subs, index = [], 0
            while True:
                try:
                    subs.append(winreg.EnumKey(key, index))
                except OSError:
                    break
                index += 1
        for sub in sorted(subs):
            walk(path + "\\" + sub)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software") as software:
        index, names = 0, []
        while True:
            try:
                names.append(winreg.EnumKey(software, index))
            except OSError:
                break
            index += 1
    for name in sorted(names):
        if name.casefold().startswith("mod organizer"):
            walk("Software\\" + name)
    walk("Software\\Classes\\nxm")
    walk("Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations\\nxm")
    return out


def outside_census(my_games, local_appdata, *, registry=None, check=lambda: None):
    """The read-only census of what an MO2 launch could write OUTSIDE the instance (SAFETY-6): the SHA256 of My Games Skyrim.ini, SkyrimPrefs.ini and
    SkyrimCustom.ini, the name set of the My Games game root (not recursive; SKSE and Saves are covered by the formal baseline and the SKSE copy), the
    registry values of outside_registry, and the name/size/mtime set of %LOCALAPPDATA%\\ModOrganizer. Taken before the marker and again at evidence
    capture; any difference is Table R row R1b and is never restored automatically."""
    games, census = Path(my_games), {"inis": {}, "names": [], "registry": (registry or outside_registry)(check), "modorganizer": []}
    for name in ("Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini"):
        check()
        try:
            census["inis"][name] = digest(api._dedicated_plain_file(games / name, 64 << 20))
        except FileNotFoundError:
            census["inis"][name] = None
    with contextlib.suppress(FileNotFoundError, NotADirectoryError):
        with os.scandir(api.win_long(games)) as it:
            census["names"] = sorted(e.name for e in it if e.name.casefold() not in ("skse", "saves"))
    base, stack = Path(local_appdata) / "ModOrganizer", []
    if api.ni_lookup(base) == "present":
        stack = [(base, "")]
    while stack:
        folder, prefix = stack.pop()
        with os.scandir(api.win_long(folder)) as it:
            for entry in sorted(it, key=lambda e: e.name):
                check()
                st = entry.stat(follow_symlinks=False)
                census["modorganizer"].append([prefix + entry.name, "dir" if stat.S_ISDIR(st.st_mode) else "file", st.st_size, st.st_mtime_ns])
                if len(census["modorganizer"]) > 20000:
                    raise Stop("RUNTIME_CENSUS_LIMIT")
                if stat.S_ISDIR(st.st_mode) and not api._acq_is_link(st):
                    stack.append((folder / entry.name, prefix + entry.name + "/"))
    census["modorganizer"].sort()
    return census


def outside_changes(before, after):
    """The sorted names that differ between two outside censuses; a malformed pair is reported as ['MALFORMED'] (never as 'unchanged')."""
    keys = {"inis", "names", "registry", "modorganizer"}
    if not (isinstance(before, dict) and isinstance(after, dict) and set(before) == set(after) == keys):
        return ["MALFORMED"]
    changed = [f"inis:{k}" for k in sorted(set(before["inis"]) | set(after["inis"])) if before["inis"].get(k) != after["inis"].get(k)]
    changed += [f"registry:{k}" for k in sorted(set(before["registry"]) | set(after["registry"])) if before["registry"].get(k) != after["registry"].get(k)]
    return changed + [k for k in ("names", "modorganizer") if before[k] != after[k]]


# ---------------------------------------------------------------- S5a-4b: the runtime stages of an observed launch (OFF: only run_downloads(observed_launch=True) reaches them)
# After a launchable audit (Table A) the driver runs three stages. runtime-prepare (Table DG) freezes everything the launch needs, with normal guards and no mutation of the
# instance. runtime acquires the owned job, writes the pending marker (the first mutation; post-launch guard mode begins), pins the inputs, runs the producer, tears the job
# down and classifies the evidence READ-ONLY (Tables N and R, then Table F): only a clean outcome (CLEAN_OUTCOMES) reaches the automatic restore (Table S); every blocker keeps
# the marker, writes nothing to the instance and publishes its evidence (ASTRA-5). runtime-feedback re-derives Table F and merges the recorded STOP, owner and deadline
# facts (4.6). The cooperative guards (STOP, owner activity, the stage deadline) are facts, not exceptions, from the marker's write until the outcome is assessed (ASTRA-7).

def runtime_environment(p):
    """The environment overrides of the producer (plan 2.1): the dedicated instance, its marker root (F-2b-1, so --verify-launch-marker finds it); it names no idle threshold (owner decision 2026-10-18)."""
    return {"MODOPS_MO2_ROOT": str(p.target), "MODOPS_GAME_DATA": str(p.game_data), "MODOPS_EVIDENCE": str(p.run), "MODOPS_LOCAL_SETTINGS": str(api.LOCAL_SETTINGS),
            "MODOPS_FORMAL_SAVES_BASELINE": str(p.formal.path), "MODOPS_PYTHON": str(sys.executable), "PSModulePath": None, "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8", "MODOPS_AUTOPILOT_MO2_ROOT": str(p.target)}


def instance_line(root, manifest):
    """The instance root the MO2 log names (INSTANCE_LOG_PATTERN, measured by S5a-3m), or None (Table F row F0). It is tied to THIS launch (PLAN-S5a-3m section 2 item 1): the
    log bytes read now must differ from the manifest's COPY entry for logs/mo_interface.log (the pre-launch sha256; no entry when the log did not exist), since this MO2 build
    rewrites the log when it starts, and the file must hold exactly one line that matches the pattern. No pattern, no log, a malformed manifest, an unchanged log, no match
    or more than one matching line is None."""
    if INSTANCE_LOG_PATTERN is None:
        return None
    try:
        raw = api._dedicated_plain_file(Path(root) / "logs" / "mo_interface.log", 4 << 20)
        entries = [f for f in manifest["files"] if api.name_key(f["path"]) == api.name_key("logs/mo_interface.log")]
        before = [f["sha256"] for f in entries]
    except (OSError, ValueError, KeyError, TypeError, api.ModopsError):
        return None
    if len(before) > 1 or digest(raw) in before:
        return None  # the log is the one the snapshot saw: it holds no line of this launch
    found = [m.group("root") for m in map(INSTANCE_LOG_PATTERN.search, raw.decode("utf-8", "replace").splitlines()) if m]
    return found[0] if len(found) == 1 else None


def runtime_row(row, *, code=None, reasons=(), codes=(), paths=(), alarm=False, **more):
    """One classified row as a dict: the table, the fixed terminal, code and exit, and the variable evidence (a clean row is one of CLEAN_OUTCOMES)."""
    terminal, row_code, exit_code = RUNTIME_ROWS[row]
    code = code or row_code
    out = {"table": "DG" if row.startswith("DG") else row[0], "row": row, "terminal": terminal, "code": code, "exit": exit_code,
           "reasons": list(reasons), "codes": list(codes), "paths": list(paths), "alarm": alarm or code in RUNTIME_ALARM_CODES}
    out["clean"] = (row, terminal, code) in CLEAN_OUTCOMES  # the very key LaunchRestore.pre_restore_row reads
    out.update(more)
    return out


def f_row(name, *, reasons=(), codes=(), paths=()):
    """A blocker of Table F's own constants (its terminal, code and alarm) for a result that ran no game but carries facts a clean DEFER must not carry."""
    terminal, code, _, alarm, why = api.TF_ASSESS_TABLE[name]
    return {"table": "F", "row": name, "terminal": terminal, "code": code, "exit": api.TF_ASSESS_EXITS[terminal], "clean": False,
            "alarm": bool(alarm) or code in RUNTIME_ALARM_CODES, "reasons": [why, *reasons], "codes": list(codes), "paths": list(paths)}


STARTUP_OBSERVATION_KEYS = ("exited_after_s", "exit_code", "dialog_blocked_s", "target_capture_error", "owner_input_at_s")  # written only by the observation loop of a game that ran
STARTUP_PARTITION_KEYS = ("remaining", "remaining_owned", "remaining_foreign", "remaining_unknown")  # one statement each of the finally block, `:875` and `:880`
STARTUP_REQUIRED_KEYS = ("game_stop", "game_exit_code", "steam_in_job", "crash_logs", "vision", "stray_save_files_moved")  # the other keys the finally block always writes
STARTUP_IDENTITY_FILES = ("launch-identity.json", "launch-identity.json.game.json")  # written by Start-QaGame after the point where it throws


def startup_shape_problems(result, names):
    """The ways a startup refusal differs from the shape the producer writes (see not_started_blocker): a lifecycle error, an observation key, a dialog, a missing key the
    finally block always writes, a game that was stopped or has an exit code, a vision other than the one `:913` computes, a launch identity file in the manifest."""
    problems = []
    if result.get("lifecycle_errors"):
        problems.append("LIFECYCLE_ERRORS")
    problems += [f"KEY:{key}" for key in STARTUP_OBSERVATION_KEYS if key in result]
    if result.get("dialogs"):
        problems.append("DIALOGS")
    problems += [f"MISSING:{key}" for key in STARTUP_REQUIRED_KEYS if key not in result]
    if "formal_saves_after" in result and "formal_root_new_files" not in result:
        problems.append("MISSING:formal_root_new_files")
    if "game_stop" in result and result["game_stop"] != "exited":
        problems.append("GAME_STOP")
    if result.get("game_exit_code") is not None:
        problems.append("GAME_EXIT_CODE")
    if "vision" in result and result["vision"] != ("LIFECYCLE_INCOMPLETE" if result.get("lifecycle_errors") or result.get("remaining") else "UNAVAILABLE"):
        problems.append("VISION")
    problems += [f"FILE:{name}" for name in STARTUP_IDENTITY_FILES if name in names]
    return problems


def not_started_blocker(result, captured, omitted, refused, names):
    """Every fact a result that ran no game carries that a clean DEFER (R7, R8) must not carry, as ONE classified blocker row, or None when it is clean. The facts are
    collected in the order of Table F (F1, F1b, F2, F3, F4 / F5, F7b) and then R11 for a shape the producer never writes there. The first fact held is the row (its table, row,
    terminal, code and exit); the alarm is the OR over every held row (Table F's flag, or the code is an alarm code), as tf_assess_automated.finish does; `codes` gains the code of
    every other held row, `reasons` lists them all and `paths` holds the crash dumps, then the trial changes, then the trial_rewrite paths (each part capped at 64), whichever row wins, so that a formal-save fact never hides a crash.
    `captured` are the read-only facts of the capture, `omitted` the files it left out, `refused` a startup refusal (a started-form result with startup_refusal and no game
    process), `names` the files the evidence manifest lists.

    The real shape of a startup refusal (scripts/runtime/Invoke-QaLaunch.ps1, Invoke-QaAutomatedLaunch, with SkyrimQa.ps1; the line numbers are Invoke-QaLaunch.ps1's unless a file
    is named): Start-QaGame throws 'MO2 or the game is already
    running' (SkyrimQa.ps1:498) before any game object exists and before it writes launch-identity.json or launch-identity.json.game.json (SkyrimQa.ps1:529, :546), the catch sets
    startup_refusal (:863), and the finally block runs Stop-QaGame $null (:875). That closes nothing (it has no process object) and reports EVERY running ModOrganizer, SkyrimSE and
    skse64_loader process by name (SkyrimQa.ps1:621), so `remaining` holds the owner's own process (label name:pid); Get-QaGuardedRemaining partitions the census into
    remaining_owned, remaining_foreign and remaining_unknown with the same labels (:880), game_stop is 'exited' and game_exit_code null (:876), and the block then always writes
    steam_in_job (:882), stray_save_files_moved (:883), the formal postflight (:893-894 or the reason, :890 / :900), crash_logs (:911) and vision (:913: LIFECYCLE_INCOMPLETE when a
    lifecycle error or a remainder exists, otherwise UNAVAILABLE). No pid, no verdict and none of the observation keys exist. A foreign-only remainder is therefore the owner's,
    not the launch's: clean when `remaining` equals `remaining_foreign` as a set (also when both are empty, and a foreign set beside an empty remainder is not that); an owned
    entry is F5; an unknown one, an entry the partition does not explain, a partition of which any of the four keys is absent or not a list, or a foreign set that is not the
    remainder is F4 (membership unproven)."""
    dumps, trial, rewrite = captured["crash_dumps"], captured["trial_changes"], [entry["path"] for entry in captured["trial_rewrite"]]
    held = []
    if refused:
        after = result.get("formal_saves_after")
        if result.get("formal_root_new_files") or (after is not None and after.get("pass") is not True):
            held.append(("F1", "THE_STARTUP_REFUSAL_CARRIES_IT"))  # a proven change comes before an unverifiable state
        if "formal_unverified_reason" in result or after is None:
            held.append(("F1b", "THE_STARTUP_REFUSAL_CARRIES_IT"))
    if dumps or omitted or (refused and result.get("crash_logs")):  # ASTRA-5: crash facts (or files the capture left out) outrank every not-started row
        held.append(("F2", "CRASH_DUMPS_AFTER_A_LAUNCH_THAT_RAN_NO_GAME" if dumps else "CAPTURE_LEFT_FILES_OUT" if omitted else "CRASH_LOG_IN_A_STARTUP_REFUSAL"))
    if refused:
        if result.get("steam_in_job"):
            held.append(("F3", "THE_STARTUP_REFUSAL_CARRIES_IT"))
        parts = [result.get(key) for key in STARTUP_PARTITION_KEYS]
        if any(type(part) is not list for part in parts):  # the producer writes the four keys on every refusal: a partition that is incomplete proves nothing
            held.append(("F4", "THE_PARTITION_IS_INCOMPLETE"))
        else:
            remaining, owned, foreign, unknown = parts
            if unknown or set(remaining) - set(owned) - set(foreign):
                held.append(("F4", "THE_MEMBERSHIP_OF_A_REMAINING_PROCESS_IS_UNPROVEN"))
            elif owned:
                held.append(("F5", "A_PROCESS_OF_THE_LAUNCH_REMAINS"))
            elif set(remaining) != set(foreign):
                held.append(("F4", "THE_FOREIGN_SET_IS_NOT_THE_REMAINDER"))
    if trial or rewrite:  # the trial profile changed while nothing was started (F7b, as for a started launch); a rewrite MO2 made is accepted only beside a game run (S5a-3m), so it holds F7b here too
        held.append(("F7b", "TRIAL_CHANGES_WHILE_NOTHING_STARTED"))
    problems = startup_shape_problems(result, names) if refused else []
    if problems:
        held.append(("R11", "A_STARTUP_REFUSAL_OF_A_SHAPE_THE_PRODUCER_DOES_NOT_WRITE_THERE:" + ",".join(problems)))
    if not held:
        return None
    code_of = lambda name: "RUNTIME_OUTCOME_UNLISTED" if name == "R11" else api.TF_ASSESS_TABLE[name][1]
    first = held[0][0]
    codes = []
    for name, _ in held[1:]:
        if code_of(name) != code_of(first) and code_of(name) not in codes:
            codes.append(code_of(name))
    alarm = any(name != "R11" and (api.TF_ASSESS_TABLE[name][3] or code_of(name) in RUNTIME_ALARM_CODES) for name, _ in held)
    reasons, paths = [f"{name}: {why}" for name, why in held], [*dumps[:64], *trial[:64], *rewrite[:64]]
    out = f_row(first, reasons=reasons, codes=codes, paths=paths) if first != "R11" else runtime_row("R11", reasons=reasons, codes=codes, paths=paths)
    out["alarm"] = alarm or out["alarm"]
    return out


def read_plain_bytes(path, limit):
    """The bytes of a plain single-link file of at most `limit` bytes (Stop for an unsafe one, ValueError for an oversized or shifting one)."""
    st = plain_file(path)
    if st.st_size > limit:
        raise ValueError("file over its limit")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != st.st_size:
        raise ValueError("file changed while it was read")
    return data


def runtime_prepared_check(artifacts, doc, rel):
    """The closed runtime-prepared document and every file it names: the plan, the snapshot, the rows and the launch inputs agree (ValueError otherwise)."""
    syn = api.toolkit_sibling("autonomy_synth")
    syn.obj(doc, ("schema", "profile", "iid", "session", "reserve", "files"))
    prefix = rel.rsplit("/", 1)[0]
    names = {"launch_inputs": "launch-inputs.json", "rows": "rows.json", "bundle": "snapshot-bundle.bin", "manifest": "snapshot-manifest.json", "plan": "launch-plan.json"}
    syn.obj(doc["files"], tuple(names))
    if (doc["schema"] != PREPARED_SCHEMA or not isinstance(doc["profile"], str) or not doc["profile"] or not re.fullmatch(r"[0-9a-f]{12}", str(doc["iid"]))
            or not SESSION_RE.fullmatch(str(doc["session"])) or type(doc["reserve"]) is not int or not 0 < doc["reserve"] <= 1 << 34
            or doc["files"] != {key: f"{prefix}/{name}" for key, name in names.items()} or not PLAN_PATH.fullmatch(doc["files"]["plan"])):
        raise ValueError("prepared document")
    raw = {key: artifacts.read(path) for key, path in doc["files"].items()}
    plan, manifest = _decode(raw["plan"]), _decode(raw["manifest"])
    if (launch_plan_problem(plan) is not None or plan["session"] != doc["session"] or LaunchRestore.manifest_problem(manifest, raw["bundle"]) is not None
            or digest(canonical(manifest)) != plan["snapshot"]["manifest_sha256"] or manifest["bundle_sha256"] != plan["snapshot"]["bundle_sha256"]
            or manifest["rows_sha256"] != plan["rows_sha256"] or digest(raw["rows"]) != plan["rows_sha256"] or digest(raw["launch_inputs"]) != plan["launch_inputs_sha256"]
            or plan["marker_descriptor"]["root_id"] != manifest["root_id"] or api.qa_automated_inputs_problem(_decode(raw["launch_inputs"])) is not None):
        raise ValueError("prepared files")


def runtime_outcome_check(artifacts, doc, rel):
    """A runtime outcome document that ends the runtime stage non-terminal (LAUNCH_RECORDED): the pre-restore row is a clean launch row (F6, F9), the marker was removed
    after a verified restore and the restore record, the launch plan and Table F's document are the listed bytes (ValueError otherwise)."""
    if runtime_outcome_problem(doc) is not None or "alarm" not in doc or doc["alarm"] is not False or doc["alarm_codes"] != []:
        raise ValueError("runtime outcome")
    pre, prefix = doc["pre_restore"], rel.rsplit("/", 1)[0]
    runtime_facts(doc["facts"])
    if (pre["table"], pre["row"]) not in (("F", "F6"), ("F", "F9")) or doc["marker_disposition"] != "REMOVED_AFTER_VERIFIED_RESTORE":
        raise ValueError("runtime outcome row")
    record = artifacts.read(prefix + "/restore-record.json")
    if digest(record) != doc["restore_record_sha256"] or LaunchRestore.record_problem(_decode(record)) is not None:
        raise ValueError("restore record")
    plans = [r for r in artifacts.files if r["sha256"] == doc["launch_plan_sha256"] and PLAN_PATH.fullmatch(r["path"])]
    if len(plans) != 1:
        raise ValueError("launch plan")
    plan = _decode(artifacts.read(plans[0]["path"]))
    if launch_plan_problem(plan) is not None or plan["marker_descriptor"] != doc["marker_descriptor"] or plan["session"] != doc["session"]:
        raise ValueError("launch plan binding")
    table = _decode(artifacts.read(prefix + "/table-f.json"))
    if (table.get("table"), table.get("row"), table.get("code"), table.get("clean")) != ("F", pre["row"], pre["code"], True):
        raise ValueError("table F document")


def runtime_feedback_check(artifacts, doc, rel):
    """The runtime-feedback document: Table F evaluated again equals the pre-restore document byte for byte, the facts only grow, and the merged row is the one section
    4.6 derives. Returns the merged row for TRIAL_CODE_SIGNALS_ONLY and raises the Stop of every other (ValueError for a document that is not exactly that)."""
    syn = api.toolkit_sibling("autonomy_synth")
    syn.obj(doc, ("schema", "runtime_outcome", "table_f", "table_f_again", "facts", "merged"))
    if doc["schema"] != FEEDBACK_SCHEMA:
        raise ValueError("feedback schema")
    raw = {}
    for key in ("runtime_outcome", "table_f", "table_f_again"):
        syn.obj(doc[key], ("path", "sha256"))
        raw[key] = artifacts.read(doc[key]["path"])
        if digest(raw[key]) != doc[key]["sha256"]:
            raise ValueError("feedback binding")
    outcome = _decode(raw["runtime_outcome"])
    runtime_outcome_check(artifacts, outcome, doc["runtime_outcome"]["path"])
    first, facts = _decode(raw["table_f"]), runtime_facts(doc["facts"])
    pre = outcome["pre_restore"]
    if (raw["table_f"] != raw["table_f_again"] or canonical(first) != raw["table_f"] or (first["table"], first["row"], first["code"]) != (pre["table"], pre["row"], pre["code"])
            or any(outcome["facts"][k] and not facts[k] for k in facts)):
        raise ValueError("table F evaluated again")
    terminal, code, exit_code, details = runtime_merge(first["terminal"], first["code"], facts, artifacts.caps["stage_wall_seconds"])
    merged = {"terminal": terminal, "code": code, "exit": exit_code, "details": details}
    if doc["merged"] != merged:
        raise ValueError("merged row")
    if terminal == "TRIAL_CODE_SIGNALS_ONLY":
        return merged
    if terminal == "CAP_REACHED":
        raise cap_reached(details["bound"], details["limit"])
    raise Stop(code, terminal, exit_code)


class PostLaunchGuard:
    """Post-launch guard mode (ASTRA-7), from the pending marker's write until the outcome is assessed. verify() is post_launch_check(): the run claim, the target lock,
    the run.json head and the marker while it exists, or, after its verified removal, the durable restore record and the marker's absence. It is the only guard that
    RunJournal.check, OwnedSession.check/boundary/bindings and every artifact write consult meanwhile; STOP, owner activity and the stage deadline never raise here, they
    are recorded as facts (observe) and merged by precedence (runtime_merge). Only ownership and journal integrity raise."""

    def __init__(self, owned, root, marker):
        self.o, self.root, self.marker, self.restore = owned, Path(root), marker, None
        self.facts = {"stop_seen": False, "owner_seen": False, "deadline_exceeded": False}

    def verify(self):
        o, j = self.o, self.o.j
        o.run_lease.verify()
        if o.lease is not None:
            o.lease.verify_lock()
        try:
            head = _read_created(j.root / "run.json", RUN_LIMIT)
        except (OSError, Stop):
            raise Stop("AUTOPILOT_RUN_CHANGED") from None
        if j._head is None or head != j._head:
            raise Stop("AUTOPILOT_RUN_CHANGED")
        if self.restore is None:
            if LaunchRestore.read_marker(self.root) != self.marker:
                raise Stop("RUNTIME_MARKER_INVALID")
        else:
            if api.ni_lookup(self.root.joinpath(*api.LAUNCH_RESTORE_PENDING)) != "absent":
                raise Stop("RUNTIME_MARKER_INVALID")
            record = j.artifacts.read(self.restore["rel"])
            if digest(record) != self.restore["sha256"] or LaunchRestore.record_problem(_decode(record)) is not None:
                raise Stop("AUTOPILOT_FILE_CHANGED")
        if j._deadline is not None and time.monotonic() > j._deadline:
            self.facts["deadline_exceeded"] = True

    def observe(self, *, owners=False):
        """Record, never raise: a STOP (also an uninspectable control), owner activity (asked for only when no process of the launch can remain) and the deadline."""
        p, j = self.o.p, self.o.j
        try:
            check_stops(p.run, p.launcher_stop)
        except Exception:
            self.facts["stop_seen"] = True
        if owners:
            try:
                if p.owner_active(final=True):
                    self.facts["owner_seen"] = True
            except Exception:
                self.facts["owner_seen"] = True
        if j._deadline is not None and time.monotonic() > j._deadline:
            self.facts["deadline_exceeded"] = True
        return dict(self.facts)


class ObservedRuntime:
    """runtime-prepare, runtime and runtime-feedback of one run (the three stages of PLAN-S5a-R4 section 4)."""

    def __init__(self, driver, trial, audited, audited_rel, receipt_rel):
        owned = driver.bootstrap
        if not isinstance(owned, OwnedSession) or owned.lease is None or owned.j is not driver.j or declared_request(owned.p) is None or owned.lease.bound is None:
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.d, self.o, self.p, self.j, self.a, self.trial = driver, owned, owned.p, driver.j, driver.a, trial
        self.audited, self.audited_rel, self.receipt_rel = audited, audited_rel, receipt_rel
        self.profile, self.iid = owned.lease.bound["profile"], owned.lease.bound["install_id"]
        self.native = driver.native or api.toolkit_sibling("trial_qa_native")
        driver.runtime_gate = self.fresh_status
        self.census = lambda: guarded_census()  # looked up at call time: the process census is a seam of the tests
        self.prepared_rel = self.launched_rel = None

    def run(self):
        d, t = self.d, self.trial
        sources = [f"{t.sources}/{row['file']}" for row in _decode(self.a.read(t.paths["facts"]))["sources"]]
        _, self.prepared_rel = d.stage("runtime-prepare", self.prepare, inputs=[*t.paths.values(), *sources, self.receipt_rel, self.audited_rel])
        plan_rel = self.prepared_rel.rsplit("/", 1)[0] + "/launch-plan.json"
        lists_rel = self.prepared_rel.rsplit("/", 1)[0] + "/" + TRIAL_LISTS_BEFORE_NAME
        _, self.launched_rel = d.stage("runtime", self.launch, inputs=[self.prepared_rel, plan_rel, lists_rel])
        prefix = self.launched_rel.rsplit("/", 1)[0]
        final, _ = d.stage("runtime-feedback", self.feedback, inputs=[self.launched_rel, prefix + "/table-f.json", prefix + "/captured.json"])
        return final

    # ---- shared pieces
    def reason(self, prefix, row, *, reasons=(), codes=(), paths=(), details=None, code=None):
        """The Stop of one outcome-table row; the variable reasons go into a listed document the failed row binds as its evidence."""
        stop = runtime_stop(row, details=details, code=code)
        try:
            rel = prefix + "/runtime-reason.json"
            self.a.json(rel, {"schema": REASON_SCHEMA, "row": row, "code": stop.code, "reasons": [str(r)[:300] for r in list(reasons)[:64]],
                              "codes": [str(c)[:64] for c in list(codes)[:64]], "paths": [str(x)[:1024] for x in list(paths)[:256]]}, prefix.split("/")[-1].split("-", 1)[1])
            stop.evidence = rel
        except Exception:
            stop.evidence = None
        return stop

    def fresh_status(self):
        """DG2 / step 1: observed_launch is honoured now and the policy, consent and exemption rule are the ones this run was created with."""
        status = api.toolkit_sibling("autonomy").status()
        state = status.get("code_paths", {}).get("observed_launch", {}) if isinstance(status, dict) else {}
        try:
            rule_ok = (self.p.policy[1].get("observed_launch_exemption_rule_sha256") == api.EXEMPTION_RULE_SHA256
                       and api.exemption_rule_digest(self.p.toolkit) == api.EXEMPTION_RULE_SHA256)
        except (OSError, ValueError):
            rule_ok = False
        if (not isinstance(status, dict) or status.get("policy_sha256") != self.j.state["policy_sha256"] or status.get("consent_sha256") != self.j.state["consent_sha256"]
                or not isinstance(state, dict) or state.get("honoured") is not True or not rule_ok):
            raise runtime_stop("DG2", details={"observed_launch": str(state.get("reason", "MISSING")) if isinstance(state, dict) else "MISSING"})

    def font_check(self):
        """Revalidate the launch exception and installed bytes before prepare and again before any native session."""
        autonomy = api.toolkit_sibling("autonomy")
        receipt = _decode(self.a.read(self.receipt_rel))
        reason, used = autonomy.font_receipt_problem(autonomy.font_rows(self.p.policy[1]), receipt)
        if reason is None and used:
            if self.d.font_context() is None:
                reason = "LAUNCH_NOT_ADMITTED"
            else:
                reason = font_route_problem(self.p.policy[1], receipt, self.p.target, tick=self.p.tick)
        if reason is not None:
            raise Stop("FONT_ROW_MISMATCH", details={"reason": reason})

    def audit_elapsed(self, prefix):
        rel = self.audited_rel.rsplit("/", 1)[0] + "/" + AUDIT_TIMING_NAME
        if self.a.record(rel) is None:
            raise self.reason(prefix, "DG5", reasons=["AUDIT_TIMING_MISSING"])
        doc = _decode(self.a.read(rel))
        if not isinstance(doc, dict) or set(doc) != {"elapsed_ms"} or type(doc["elapsed_ms"]) is not int or not 0 < doc["elapsed_ms"] <= 86400000:
            raise self.reason(prefix, "DG5", reasons=["AUDIT_TIMING_INVALID"])
        return doc["elapsed_ms"]

    def command(self, inputs_path, out_dir):
        p = self.p
        script = self.d.producer_script or p.toolkit / "scripts" / "runtime" / "Invoke-QaLaunch.ps1"
        shell = Path(api.WINDOWS_DIR) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        argv = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-ProfileName", self.profile, "-OutDir", str(out_dir),
                "-FormalSavesBaseline", str(p.formal.path), "-TrialReceipt", str(self.trial.install["path"]), "-TrialAutomatedInputs", str(inputs_path),
                "-PreauditTimeoutSec", str(PREAUDIT_SECONDS), "-ObserveSec", "120", "-NoVision", "-KeepLogs"]
        return argv, runtime_environment(p)

    def launch_inputs(self):
        """The pinned modops.qa-trial-automated-inputs.v1 the producer re-reads (plan 2.2), built from this run's own listed evidence."""
        a, p, t = self.a, self.p, self.trial
        row = lambda rel: {"path": str(a.path(rel)), "bytes": a.record(rel)["bytes"], "sha256": a.record(rel)["sha256"]}
        files = [{"name": s["file"], "bytes": len(a.read(f"{t.sources}/{s['file']}")), "sha256": s["sha256"]} for s in _decode(a.read(t.paths["facts"]))["sources"]]
        report = _decode(a.read(_decode(a.read(self.audited_rel))["report"]))
        plan = p.runtime_plan
        ded = plan["dedicated"]
        doc = {"schema": api.QA_AUTOMATED_INPUTS_SCHEMA, "plan": row(t.paths["plan"]), "candidates": row(t.paths["candidates"]), "request": row(t.paths["request"]),
               "facts": row(t.paths["facts"]),
               "sources": {"dir": str(a.path(t.sources + "/anchor").parent), "listing_sha256": api.qa_automated_listing_sha256(files), "files": sorted(files, key=lambda f: f["name"])},
               "audit": {"report_sha256": self.audited["report_sha256"], "verdict": self.audited["launch_gate"]["verdict"],
                         "findings": [{"code": c, "severity": s} for c, s in sorted({(f["code"], f["severity"]) for f in report["findings"]})],
                         "human_codes": sorted({h["code"] for h in report["human_actions"]})},
               "dedicated": {k: ded[k] for k in ("root", "root_id", "marker_sha256", "program_sha256", "real_instance")},
               "exempt": copy.deepcopy(plan["exempt"]), "rule_sha256": plan["rule_sha256"], "game_data": str(p.game_data), "mo2_ini": dict(plan["mo2_ini"]),
               "portable_sha256": ded["portable_sha256"], "mo2_exe_sha256": digest(api._dedicated_plain_file(p.target / "ModOrganizer.exe", 1 << 28)),
               "autonomy": {"policy_sha256": digest(p.policy[0]), "consent_sha256": p.snapshot["consent_sha256"], "rule_sha256": plan["rule_sha256"]}}
        if api.qa_automated_inputs_problem(doc) is not None or len(canonical(doc)) > 262144:
            raise Stop("RUNTIME_INPUTS_INVALID")
        return doc

    # ---- runtime-prepare (Table DG)
    def prepare(self, prefix):
        p, o, j, a, t = self.p, self.o, self.j, self.a, self.trial
        p.tick()  # DG1: a stop request is a clean STOPPED (the guards of begin() ran already)
        self.fresh_status()  # DG2
        self.font_check()
        if p.owner_active():
            raise self.reason(prefix, "DG3", reasons=["OWNER_ACTIVE"])
        if not steam_alive():
            raise self.reason(prefix, "DG4", reasons=["STEAM_NOT_RUNNING"])
        if session_locked():
            raise self.reason(prefix, "DG4b", reasons=["SESSION_LOCKED"])
        elapsed = self.audit_elapsed(prefix)  # DG5
        if elapsed / 1000 * 1.5 + 60 > PREAUDIT_SECONDS:  # DG6
            raise self.reason(prefix, "DG6", reasons=[f"AUDIT_ELAPSED_MS_{elapsed}"], details={"bound": "preaudit_seconds", "limit": PREAUDIT_SECONDS})
        session = os.urandom(16).hex()
        out_dir = a.path(f"work/stages/{j.state['active']['sequence'] + 1:05d}-runtime/trial-launch-{session}", mkdir=True)  # the runtime stage follows this one
        inputs_path = a.path(prefix + "/launch-inputs.json", mkdir=True)
        argv, env = self.command(inputs_path, out_dir)
        size = environment_estimate(os.environ, {k: v for k, v in {**env, **self.native.contract_environment(session)}.items() if v is not None})  # DG7
        if size > RUNTIME_ENVIRONMENT_LIMIT:
            raise self.reason(prefix, "DG7", reasons=[f"ENVIRONMENT_BLOCK_{size}"])
        elevation = elevation_requests(p.game, launch_environment(env))  # DG7b (H2a): neither launched binary may ask for elevation, by manifest, compatibility layer or environment
        if elevation:
            raise self.reason(prefix, "DG7b", reasons=elevation)
        again, refusal = observed_launch_table(p, trial=self.profile)  # DG8: Table P again (P3-P20, this run's own trial left out) must equal the plan frozen at preflight
        if refusal is not None or again != PreflightEvidence.read(a, o.preflight_rel, RUN_SCHEMA_V3)["runtime_plan"]:
            row = refusal or {"row": "P?", "reason": "the frozen runtime plan differs", "codes": [], "paths": []}
            raise self.reason(prefix, "DG8", reasons=[f"{row['row']}: {row['reason']}"], codes=row["codes"], paths=row["paths"])
        receipt_raw = a.read(self.receipt_rel)
        problem = api.seed_ini_launch_problem(_decode(receipt_raw), self.audited["document"], p.target / "profiles" / self.profile)  # DG8b
        if problem is not None:
            raise self.reason(prefix, "DG8b", reasons=[problem], codes=[problem])
        p.target_activity(o.lease)  # DG9: nothing but this run's own trial differs from the preimage
        scan = LaunchRestore.observe(p.target, p.tick, p.activity_scope(o.lease))
        if {k: scan[k] for k in ("schema", "sha256", "entries", "bytes")} != p.target_observation:
            raise self.reason(prefix, "DG9", reasons=["ROWS_DIFFER_FROM_PREIMAGE"])
        o.before_mutation()  # DG10: the formal saves are proven (a safety fact on failure)
        rows_raw = canonical(scan["rows"])  # DG11: everything the launch needs, written once
        kept = {}  # S5a-3m: the list bytes of the manifest's trial observation (PLAN-S5a-3m section 3 item 0), for the rules after the launch
        bundle, manifest = LaunchRestore.snapshot(p.target, scan["rows"], p.target_observation, p.tick,
                                                  trial=LaunchRestore.trial_observation(p.target, self.profile, self.iid, p.tick, keep=kept))
        manifest_raw, inputs_raw = canonical(manifest), canonical(self.launch_inputs())
        a.put(prefix + "/" + TRIAL_LISTS_BEFORE_NAME, canonical(LaunchRestore.lists_before_document(kept)), "runtime-prepare")  # evidence, never restored
        a.put(prefix + "/rows.json", rows_raw, "runtime-prepare")
        a.put(prefix + "/snapshot-bundle.bin", bundle, "runtime-prepare")
        a.put(prefix + "/snapshot-manifest.json", manifest_raw, "runtime-prepare")
        a.put(prefix + "/launch-inputs.json", inputs_raw, "runtime-prepare")
        pins = [{"path": str(p.formal.path), "sha256": digest(p.formal.raw), "bytes": len(p.formal.raw)},
                {"path": str(t.install["path"]), "sha256": digest(receipt_raw), "bytes": len(receipt_raw)},
                {"path": str(inputs_path), "sha256": digest(inputs_raw), "bytes": len(inputs_raw)}]
        a.put(prefix + "/launch-plan.json", build_launch_plan(run=p.run, root_id=manifest["root_id"], session=session, argv=argv, env=env, out_dir=str(out_dir),
                                                              bundle_sha256=manifest["bundle_sha256"], manifest_sha256=digest(manifest_raw), rows_sha256=digest(rows_raw),
                                                              launch_inputs_sha256=digest(inputs_raw), pins=pins), "runtime-prepare")
        reserve = sum(pin["bytes"] for pin in pins) + RUNTIME_IMPORT_MAX + EVIDENCE_MAX_BYTES + RUNTIME_RESERVE_DOCS
        a.charge(reserve)  # one charge for the pin re-reads, the evidence imports and the run's own post-launch documents, made before any marker exists
        rel = prefix + "/runtime-prepared.json"
        a.json(rel, {"schema": PREPARED_SCHEMA, "profile": self.profile, "iid": self.iid, "session": session, "reserve": reserve,
                     "files": {"launch_inputs": prefix + "/launch-inputs.json", "rows": prefix + "/rows.json", "bundle": prefix + "/snapshot-bundle.bin",
                               "manifest": prefix + "/snapshot-manifest.json", "plan": prefix + "/launch-plan.json"}}, "runtime-prepare")
        return rel

    # ---- runtime (the launch)
    def engine(self, c):
        p = self.p
        return LaunchRestore(p.target, c.manifest, c.rows, p.activity_scope(self.o.lease), check=self.restore_check(), bundle=c.bundle, ini=p.ini,
                             read_ini=lambda: api._dedicated_plain_file(p.target / "ModOrganizer.ini", api.NI_INI_LIMIT), marker=c.marker,
                             protected=[*p.formal.roots, api.DEFAULT_MO2, p.game], census=lambda: guarded_census())

    def restore_check(self):
        """The restore-mode check (no STOP, no stage deadline, no owner raise): the run claim and the target lock, at most twice a second."""
        last = [0.0]

        def check():
            if time.monotonic() - last[0] >= 0.5:
                last[0] = time.monotonic()
                self.o.run_lease.verify()
                self.o.lease.verify_lock()
        return check

    def context(self, prefix):
        """The frozen launch (plan, marker, snapshot, rows) of the prepared run, read back from its listed bytes, with the notes of the runtime stage."""
        a = self.a
        prepared = _decode(a.read(self.prepared_rel))
        plan_raw = a.read(prepared["files"]["plan"])
        lists_rel = self.prepared_rel.rsplit("/", 1)[0] + "/" + TRIAL_LISTS_BEFORE_NAME  # a run file of runtime-prepare, listed with its sha256; missing or malformed binds nothing
        lists_before = LaunchRestore.lists_before_bytes(_decode(a.read(lists_rel)) if a.record(lists_rel) is not None else None)
        return types.SimpleNamespace(prefix=prefix, prepared=prepared, plan_raw=plan_raw, plan=_decode(plan_raw), marker=marker_from_plan(plan_raw), lists_before=lists_before,
                                     manifest=_decode(a.read(prepared["files"]["manifest"])), rows=_decode(a.read(prepared["files"]["rows"])),
                                     bundle=a.read(prepared["files"]["bundle"]), notes={"reasons": [], "codes": [], "paths": [], "facts": {}}, outcome=None, omitted=0)

    def attach(self, c, writer):
        """The store the evidence of a runtime stage is published through (a store whose bytes debit the allowance charged before the launch)."""
        c.writer = writer
        c.publish = lambda name, raw: c.writer.put(c.prefix + "/" + name, raw, "runtime")

    def launch(self, prefix):
        p, o, a = self.p, self.o, self.a
        c = self.context(prefix)
        self.fresh_status()  # step 1 (INTEG-8): no job and no marker when the authorization went away between prepare and now
        self.font_check()  # AMEND-2 admission first; both font and machine gates precede every native session.
        require_no_stage_pending(p, action="launch")
        o.j.protect(p, o.preflight_rel, final=True, when="before_launch")  # step 2, a safety fact on failure
        require_supported_machine(p)  # S1b: qualification is a launch prerequisite, not a planning/install gate.
        native = self.native
        c.session = native.NativeSession(c.plan["session"])  # step 3
        try:
            c.session.acquire()
        except native.TrialQaNativeError as exc:
            raise self.reason(prefix, "N1" if exc.code == "JOB_EXISTS" else "N3", reasons=[exc.message], codes=[exc.code]) from None
        try:
            return self.under_job(c)
        finally:
            c.session.close()  # idempotent: the close record of the teardown is kept

    def launch_receipt(self, c):
        """The hash-bound receipt of the owned launch that the entry contract just released (AUTO-S0 repair D2): the rollback of this launch is dispatched against it only."""
        return api.toolkit_sibling("autonomy").entry_receipt("launch", ENTRY_CAPABILITY["launch"], Path(self.p.run).name, digest(c.plan_raw))

    def under_job(self, c):
        p, o, a = self.p, self.o, self.a
        c.lr = self.engine(c)
        # step 4: owner processes, Steam and the session, immediately before the marker (SAFETY-8). AUTO-S0 repair (D6): the launch entry of tools/autonomy.py decides, with
        # these observers; a deferral keeps the DG3 row, and the receipt of this PROCEED is what the rollback of this launch is later dispatched against.
        decision, seen = stage_decision(o, "launch", activity=lambda: census_present(self.census()) or p.owner_active())
        if seen:
            raise seen[0]
        if decision.kind == "DEFER":
            raise self.reason(c.prefix, "DG3", reasons=["OWNER_PROCESS_BEFORE_MARKER"])
        if decision.kind != "PROCEED":
            raise stage_refusal(decision, seen)
        c.lr.run_id, c.lr.rollback_receipt = Path(p.run).name, self.launch_receipt(c)
        if not steam_alive():
            raise self.reason(c.prefix, "DG4", reasons=["STEAM_NOT_RUNNING"])
        if session_locked():
            raise self.reason(c.prefix, "DG4b", reasons=["SESSION_LOCKED"])
        elevation = elevation_requests(p.game, launch_environment(c.plan["env"]))  # DG7b again (H2a), beside the Steam check: the frozen plan's environment, the folder as it is now
        if elevation:
            raise self.reason(c.prefix, "DG7b", reasons=elevation)
        p.target_activity(o.lease)  # the instance still is the snapshot's preimage, and so is the trial
        if LaunchRestore.trial_observation(p.target, self.profile, self.iid, p.tick) != c.manifest["trial"]:
            raise self.reason(c.prefix, "DG9", reasons=["TRIAL_CHANGED_SINCE_SNAPSHOT"])
        self.observe_outside(c, p.tick)  # step 5
        guard = RecoveryGuard.acquire(c.manifest["root_id"])  # step 5b: held through marker disposition (released when the session closes)
        if guard is None:
            raise self.reason(c.prefix, "N1", reasons=["RECOVERY_GUARD_HELD"])
        o.recovery_guard = guard
        try:
            require_no_stage_pending(p, action="launch")  # after ownership, before marker/child dispatch
            LaunchRestore.write_marker(p.target, c.marker)  # step 6: the first mutation
        except BaseException:
            o.release_runtime()
            raise
        try:  # F-xr-1: the marker exists, so no exception may leave this stage before runtime-outcome.json is bound (retain)
            c.post = o.enter_guard(p.target, c.marker)  # post-launch guard mode begins
            self.attach(c, a.reserved_writer([c.prepared["reserve"]]))
            try:
                final = self.drive(c)
            except Stop as exc:
                if exc.code in RUNTIME_FATAL_CODES:
                    raise
                final = self.blocker(c, runtime_row("N4", reasons=[f"STOP:{exc.code}"]))
            except Exception as exc:
                final = self.blocker(c, runtime_row("N4", reasons=[type(exc).__name__]))
            c.final = final  # the classified final row: retain() keeps it when finish() fails before it binds the document
            return self.finish(c, final)
        except Exception as exc:
            stop = self.retain(c, exc)
            if stop is exc:
                raise
            raise stop from exc

    def retain(self, c, exc):
        """F-xr-1: the exception to raise for `exc`, which left the runtime stage after the pending marker was written. A RUNTIME_FATAL_CODES Stop of the post-launch guard, or any
        exception of enter_guard, attach or finish() before its document is bound, would let RunJournal.perform record a terminal row with no runtime-outcome.json, and such a run is
        neither interrupted (no active intent) nor finalized (no outcome document): the owner's Restore refuses it on every attempt (binding_problem OUTCOME_MISSING) and the dedicated
        instance stays blocked. So the document is bound first, with the same launch-plan binding as finish() writes, and the Stop that is raised is the one that was raised
        (a non-Stop becomes the AUTOPILOT_STAGE_EXCEPTION perform would have recorded), with the document as its evidence. The writer is the failure writer: it asks the journal's own
        ownership and integrity checks, not the post-launch guard, which may be the very check that raised. The document keeps the final row drive() classified when there is one
        (its pre-restore row, reasons, codes, paths and alarm, so a formal change or a crash is never hidden), else the N4 blocker; POST_MARKER:<code> is appended. The disposition is
        the live marker's, in both directions: REMOVED only when the restore is known and the marker is absent, RETAINED only when the marker is there and equal to this launch's;
        any other state (absent without a known restore, a different or unreadable marker) binds nothing, so the run keeps the projection of a marker in an unknown state. Facts
        that could not be observed are recorded as unobserved (FACTS_UNOBSERVED, with the conservative value of PostLaunchGuard.observe for an uninspectable fact). When nothing can
        be written (the journal or the ownership is gone, so the durable run still holds its active intent, which recovery accepts as an interrupted run) the original exception is
        returned. Never raises."""
        if getattr(c, "outcome_rel", None) is not None:
            return exc  # finish() bound the document before it raised
        stop = exc if isinstance(exc, Stop) else Stop("AUTOPILOT_STAGE_EXCEPTION", details={"type": type(exc).__name__})
        try:
            post, facts, unobserved = getattr(c, "post", None), dict.fromkeys(("stop_seen", "owner_seen", "deadline_exceeded"), True), True
            with contextlib.suppress(Exception):  # the facts of the post-launch mode are evidence for the document, not a condition of writing it
                facts, unobserved = post.observe(owners=False), False
            restore = getattr(post, "restore", None)  # set only after the engine removed the marker behind a verified restore (S7)
            state = self.marker_state(c)  # the marker's actual state, never an assumption
            if restore is not None and state == "ABSENT":
                disposition, restore_sha = "REMOVED", restore["sha256"]
            elif state == "MINE":
                disposition, restore_sha = "RETAINED", None
            else:
                return exc
            known = getattr(c, "final", None)
            base, code = (self.blocker(c, runtime_row("N4", codes=[stop.code])), stop.code) if known is None else (known, known["code"])
            final = dict(base, disposition=disposition, restore_sha=restore_sha, reasons=[*base["reasons"], f"POST_MARKER:{stop.code}", *(["FACTS_UNOBSERVED"] if unobserved else [])],
                         codes=[*base["codes"], *([stop.code] if stop.code != code and stop.code not in base["codes"] else [])])
            doc = self.outcome_document(c, final, code, facts)
            if runtime_outcome_problem(doc) is not None:
                return exc
            writer = self.a.failure_writer(reservation=getattr(getattr(c, "writer", None), "_reservation", None) or [c.prepared["reserve"]])
            rel = c.prefix + "/runtime-outcome.json"
            writer.json(rel, doc, "runtime")
            c.outcome_rel = rel
        except Exception:
            return exc
        stop.evidence = rel
        return stop

    def marker_state(self, c):
        """The live pending marker as retain() needs it: "ABSENT", "MINE" (there, strictly valid and equal to this launch's marker) or None (anything else, unreadable included)."""
        state = api.ni_lookup(self.p.target.joinpath(*api.LAUNCH_RESTORE_PENDING))
        if state == "absent":
            return "ABSENT"
        if state != "present":
            return None
        try:
            return "MINE" if LaunchRestore.read_marker(self.p.target) == c.marker else None
        except (Stop, OSError, ValueError, api.ModopsError):
            return None

    def observe_outside(self, c, check):
        """The outside-instance census (3.4) as it stands: My Games, the registry values of MO2 and the nxm handler, and MO2's application data. Read-only."""
        c.games = api.qa_documents_dir() / "My Games" / "Skyrim Special Edition"
        c.local = api.toolkit_sibling("autonomy")._local_appdata()
        c.outside_before = outside_census(c.games, c.local, check=check)

    def blocker(self, c, row):
        """A final row that keeps the marker: the instance is not restored (ASTRA-5)."""
        return dict(row, pre={k: row[k] for k in ("table", "row", "terminal", "code")}, disposition="RETAINED", restore_sha=None,
                    reasons=[*c.notes["reasons"], *row["reasons"]], codes=[*c.notes["codes"], *row["codes"]], paths=[*c.notes["paths"], *row["paths"]])

    def refused(self, c, exc):
        """N2 / N3: native or identity refusal before the producer starts. Verify the snapshot read-only; retain the marker."""
        c.session.close()
        row = "N2" if exc.code in ("PIN_DRIFT", "AUTOPILOT_INPUTS_CHANGED") else "N3"
        scan = c.lr._observe()
        if {k: scan[k] for k in ("schema", "sha256", "entries", "bytes")} != c.manifest["observation"]:
            row = "N2b"
        return self.blocker(c, runtime_row(row, reasons=[exc.code if isinstance(exc, Stop) else exc.message[:300]], codes=[exc.code]))

    def drive(self, c):
        """Steps 7 to 10; ownership and journal-integrity failures propagate, every other failure is a blocker of the caller."""
        p, native, session, plan, lr = self.p, self.native, c.session, c.plan, c.lr
        entries = [{"label": label, "path": pin["path"], "size": pin["bytes"], "sha256": pin["sha256"]}
                   for label, pin in zip(("formal_baseline", "receipt", "launch_inputs"), plan["pins"])]
        try:  # step 7
            session.pin_inputs(entries, per_file_limit=native.HARD_PIN_FILE_LIMIT, total_limit=native.HARD_PIN_TOTAL_LIMIT, deadline_seconds=PIN_DEADLINE)
        except native.TrialQaNativeError as exc:
            return self.refused(c, exc)
        try:
            check_supported_machine(p, final=True)  # guard mode: last identity screen before a producer can start
        except Stop as exc:
            if exc.code != "AUTOPILOT_INPUTS_CHANGED":
                raise
            c.writer.json(c.prefix + "/pre-producer-identity.json", {"code": exc.code, "details": exc.details}, "runtime")
            return self.refused(c, exc)
        outcome, failed = None, None
        try:  # step 8
            outcome = session.run_producer(plan["argv"], str(p.toolkit), environment_overrides=plan["env"], timeout_seconds=RUNTIME_LIMITS["timeout_seconds"],
                                           stdout_limit=RUNTIME_LIMITS["stdout_bytes"], stderr_limit=RUNTIME_LIMITS["stderr_bytes"],
                                           settle_seconds=RUNTIME_LIMITS["settle_seconds"])
        except native.TrialQaNativeError as exc:
            return self.refused(c, exc)
        except Exception as exc:  # N4: the outcome is unknown
            failed = f"RUN_PRODUCER:{type(exc).__name__}"
        if failed is None:  # 3.2 step 1: the pins and the root while the handles are held
            try:
                checked = session.recheck_pins(reread=False, deadline_seconds=PIN_DEADLINE)
                if (checked.get("mismatches") != [] or checked.get("checked") != len(entries) or checked.get("reread_bytes_added") != 0
                        or api.dedicated_root_id(p.target) != c.manifest["root_id"]):
                    failed = "PINS_OR_ROOT_CHANGED"
            except Exception as exc:
                failed = f"RECHECK:{type(exc).__name__}"
        try:  # 3.2 step 2: owned-process teardown
            close = session.close()
        except Exception as exc:
            failed = failed or f"CLOSE:{type(exc).__name__}"
            close = session.close_record
        c.facts = c.post.observe(owners=True)  # nothing of the launch can run any more: an owner process now is the owner's
        c.outcome = outcome
        if outcome is not None:
            c.writer.json(c.prefix + "/native-outcome.json", outcome, "runtime")
        c.writer.json(c.prefix + "/native-close.json", close if close is not None else {}, "runtime")
        c.notes["reasons"].append("PRODUCER_STARTED" if outcome and outcome.get("started") and outcome.get("root_pid") else "PRODUCER_NOT_STARTED")
        captured, outside, restore_mode = None, [], self.restore_check()  # 3.2 steps 3 and 4: read-only evidence capture, then the independent formal verify
        try:
            evidence = lr.capture_evidence(c.publish)
            c.omitted = evidence["omitted"]
            kept = {}  # the bytes the after observation hashed: the rules of trial_changes judge those, never a second read
            after = lr.trial_observation(p.target, self.profile, self.iid, restore_mode, keep=kept)
            facts = {"instance_line": instance_line(p.target, c.manifest), "crash_dumps": evidence["crash_dumps"],
                     **lr.trial_changes(c.manifest["trial"], after, lists_before=c.lists_before, kept=kept)}
            c.writer.json(c.prefix + "/captured.json", facts, "runtime")
            captured = facts  # only once the document is listed: feedback re-reads exactly these bytes
        except (Stop, OSError, ValueError, api.ModopsError) as exc:
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES:
                raise
            c.notes["reasons"].append(f"CAPTURE:{getattr(exc, 'code', type(exc).__name__)}")
        try:  # the outside census after the launch, apart from the capture: a capture that failed does not hide an outside write (PLAN §3.4)
            outside = outside_changes(c.outside_before, outside_census(c.games, c.local, check=restore_mode))
        except (Stop, OSError, ValueError, api.ModopsError) as exc:
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES:
                raise
            c.notes["reasons"].append(f"OUTSIDE_CENSUS:{getattr(exc, 'code', type(exc).__name__)}")
            outside = ["UNKNOWN_OUTSIDE_STATE:" + str(getattr(exc, "code", type(exc).__name__))[:60]]  # what cannot be compared is not clean
        formal = self.completion_observation(c)

        def with_outside(row):  # a row decided before the classification keeps the outside write it did not look for
            if outside:
                c.notes["paths"].extend(outside[:64])
                c.notes["codes"].append("RUNTIME_OUTSIDE_WRITE")
                return dict(row, alarm=True)
            return row
        if failed is not None:
            pre = with_outside(runtime_row("N4", reasons=[failed]))
        elif close is None or LaunchRestore.close_problem(close):
            pre = with_outside(runtime_row("R2", reasons=["TEARDOWN_UNPROVEN"]))
        elif formal["status"] != "PASS":
            pre = with_outside(runtime_row("R1", code="FORMAL_SAVE_CHANGED" if formal["status"] == "CHANGED" else "FORMAL_SAVE_PROTECTION_FAILED"))
        else:
            pre = self.classify(c, captured, outside)
        return self.settle(c, close, formal, pre)

    def formal_after(self, c):
        """protect(when='launch'), backed by the final formal verify: the status settle() needs, never a raise."""
        try:
            return self.j.protect(self.p, self.o.preflight_rel, final=True, when="launch")
        except Stop as exc:
            if exc.code in RUNTIME_FATAL_CODES:
                raise
            return {"status": "CHANGED" if exc.code == "FORMAL_SAVE_CHANGED" else "UNVERIFIED"}

    def completion_observation(self, c):
        """Record identity drift independently; classification and settlement must still run."""
        formal = self.formal_after(c)
        c.identity_error = None
        if formal["status"] == "PASS":
            try:
                check_supported_machine(self.p, final=True)
            except Stop as exc:
                if exc.code != "AUTOPILOT_INPUTS_CHANGED":
                    raise
                c.identity_error = exc
                c.notes["codes"].append(exc.code)
                c.writer.json(c.prefix + "/post-launch-identity.json", {"code": exc.code, "details": exc.details}, "runtime")
        return formal

    def classify(self, c, captured, outside):
        """Table R, read-only for the instance, then Table F for a started launch (3.2 step 4a), in the order of the plan (first match wins): R1 was decided by the caller, then
        R1b (an outside write, alarm), the native and the evidence integrity rows, the formal precheck, the crash dumps, and the launch rows."""
        p, native, plan, outcome = self.p, self.native, c.plan, c.outcome
        row = runtime_row
        if outside:  # R1b, after R1 and before R2: the paths and the code are in the row, and so in the outcome document
            return row("R1b", alarm=True, paths=outside[:64], codes=["RUNTIME_OUTSIDE_WRITE"], reasons=["an outside write was found, or the outside state could not be compared"])
        if captured is None:
            return row("R5b", reasons=["CAPTURE_FAILED"])
        command = {"argv": plan["argv"], "working_directory": str(p.toolkit), "environment_overrides": plan["env"], "limits": dict(RUNTIME_LIMITS)}
        try:
            blockers = api.to_native_blockers(outcome, command, plan["session"])
        except api.ModopsError as exc:
            return row("R2", reasons=[str(exc)[:300]], codes=["OUTCOME_INVALID"])
        if blockers:
            return row("R2", codes=blockers)
        text = native.decode_text(outcome, "stdout")
        try:
            refusal = api.tf_refusal_line(text)
            if refusal is not None:
                return row("R3", reasons=["the producer refused"], codes=[refusal]) if not text.count(api.QA_EVIDENCE_PREFIX) else row("R3b", reasons=["refusal and digest"])
            line = api.tf_evidence_line(text)
        except api.ModopsError as exc:
            return row("R3b", reasons=[str(exc)[:300]])
        if line["session"] != plan["session"] or line["exit"] != outcome["root_exit_code"]:
            return row("R3b", reasons=["the digest line names another session or exit"])
        try:  # R4
            raw, listed, blobs = self.read_evidence(c, line)
            c.publish("launch/evidence-manifest.json", raw)
            for name, data in blobs.items():
                c.publish("launch/" + name, data)
        except (ValueError, OSError, Stop, api.ModopsError) as exc:
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES:
                raise
            return row("R4", reasons=[f"{type(exc).__name__}:{getattr(exc, 'code', exc)}"[:300]])
        try:  # R5: the pinned files and the listed inputs are still the bytes the plan names
            for pin in plan["pins"]:
                data = read_plain_bytes(Path(pin["path"]), 64 << 20)
                if len(data) != pin["bytes"] or digest(data) != pin["sha256"]:
                    raise ValueError("pinned file changed")
            for rel in c.prepared["files"].values():
                c.writer.read(rel)
        except (ValueError, OSError, Stop) as exc:
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES and exc.code != "AUTOPILOT_FILE_CHANGED":
                raise
            return row("R5", reasons=[f"{type(exc).__name__}:{getattr(exc, 'code', exc)}"[:300]])
        try:  # R5b
            result = _decode(blobs["result.json"]) if "result.json" in blobs else None
            variant = api.tf_result_automated_check(result) if result is not None else None
        except (api.ModopsError, Stop) as exc:
            return row("R5b", reasons=[str(getattr(exc, "code", exc))[:300]])
        if variant is None:
            return row("R11", reasons=["result.json is not in the manifest"])
        started, reason = "pid" in result, result.get("not_started")
        if variant == api.QA_VARIANTS[1]:  # R8b keeps its place (a safety row); the crash and trial facts a result that ran no game can hold are merged into its alarm, codes and paths (F-4b-2)
            unverified = result.get("formal_unverified_reason")  # F-xr-3: a pre-check that could not be completed (DEADLINE, FILE_LIMIT, an exception) is FORMAL_SAVE_PROTECTION_FAILED, a proven change FORMAL_SAVE_CHANGED
            code = "FORMAL_SAVE_PROTECTION_FAILED" if unverified is not None else "FORMAL_SAVE_CHANGED"
            why = "R8b: the formal precheck of the producer failed" if unverified is None else f"R8b: the formal precheck of the producer could not be completed ({unverified})"
            held = not_started_blocker(result, captured, c.omitted, False, set(blobs))
            if held is None:
                return row("R8b", code=code, reasons=[] if unverified is None else [why])
            return row("R8b", code=code, reasons=[why, *held["reasons"][1:]], codes=[held["code"], *held["codes"]], paths=held["paths"], alarm=held["alarm"])
        refused = variant == api.QA_VARIANTS[3] and not started  # a started-form result without a game process: the startup refusal
        unresolved = api.qa_nxm_unresolved(result)  # rule NXM-1: MO2's nxm-registration box was left unresolved; the record never raises a verdict by itself, this row does
        game_ran = variant == api.QA_VARIANTS[3] and started and ("verdict.json" in blobs or "verdict.pending.json" in blobs)
        blocker = None
        if variant != api.QA_VARIANTS[3] or refused:  # nothing of the game ran: the facts a clean DEFER must not carry
            blocker = not_started_blocker(result, captured, c.omitted, refused, set(blobs))
            if blocker is not None and not (unresolved and blocker["row"] == "R11"):  # the shape of a startup that NXM-1 ended is not the shape of an owner refusal: RNX replaces R11
                return dict(blocker, codes=[*blocker["codes"], NXM_CODE]) if unresolved and NXM_CODE not in blocker["codes"] else blocker  # a higher row wins, but the summary still names the box
        if unresolved and not game_ran:  # after R5b and the not-started blockers (F1, F1b, F2 to F5, F7b outrank it), before R7: an unresolved box can never become a DEFER
            return row("RNX", reasons=["NXM_BOX_UNRESOLVED", *(blocker["reasons"] if blocker else [])], codes=blocker["codes"] if blocker else [],
                       paths=blocker["paths"] if blocker else [], alarm=bool(blocker and blocker["alarm"]))
        if (variant == api.QA_VARIANTS[0] or variant == api.QA_VARIANTS[2] and reason in ("OWNER_ACTIVE", "OWNER_PROCESS_RUNNING")
                or refused and result.get("startup_refusal") == "OWNER_PROCESS_RUNNING"):
            return row("R7")
        if variant == api.QA_VARIANTS[2]:
            if reason == "STEAM_NOT_RUNNING":
                return row("R8")
            if reason == "SESSION_LOCKED":  # row R8 with its own code (R8c is only this reason)
                return row("R8", code="RUNTIME_SESSION_LOCKED", reasons=["R8c: SESSION_LOCKED"])
            if reason == "TRIAL_BINDING_FAILED":
                return row("R9", codes=[str(result.get("trial_binding_reason", "OTHER"))])
        if not (variant == api.QA_VARIANTS[3] and started and ("verdict.json" in blobs or "verdict.pending.json" in blobs)):
            return row("R11", reasons=["no row of Table R describes this result"])
        c.notes["facts"] = {k: result[k] for k in ("crash_logs", "exited_after_s", "formal_saves_after") if k in result}
        try:  # R10 and Table F
            doc = api.tf_assess_automated(Path(plan["out_dir"]), listed, line["manifest_sha256"], p.formal.path, p.target, api.DEFAULT_MO2, p.game_data, captured=captured)
            c.publish("table-f.json", canonical(doc))
        except Exception as exc:
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES:
                raise
            return row("R5b", reasons=[f"ASSESSOR:{getattr(exc, 'code', type(exc).__name__)}"[:300]])
        if unresolved and doc["class"] not in api.TF_PRECEDENCE[:api.TF_PRECEDENCE.index("other-findings")]:  # RNX is an other-finding: it ranks above the owner-defer and code-signals classes of Table F and below every class the global precedence puts first
            return row("RNX", reasons=["NXM_BOX_UNRESOLVED"], codes=[doc["code"], *c.notes["codes"]], paths=doc["paths"][:256], alarm=bool(doc["alarm"]))
        if doc["clean"] and c.omitted:  # a clean launch row over files the capture left out would let the restore delete them
            return f_row("F2", reasons=["CAPTURE_LEFT_FILES_OUT"])
        return {"table": "F", "row": doc["row"], "terminal": doc["terminal"], "code": doc["code"], "exit": doc["exit"], "clean": doc["clean"],
                "alarm": bool(doc["alarm"]) or doc["code"] in RUNTIME_ALARM_CODES, "reasons": doc["reasons"], "codes": doc["codes"] + c.notes["codes"] + ([NXM_CODE] if unresolved else []),
                "paths": doc["paths"]}

    def read_evidence(self, c, line):
        """R4: the producer's folder is exactly the manifest the digest line names: its bytes, its listing and every file (at most RUNTIME_IMPORT_MAX bytes in all)."""
        out = Path(c.plan["out_dir"])
        plain_chain(out)
        raw = read_plain_bytes(out / "evidence-manifest.json", api.TF_DOC_LIMIT)
        if len(raw) != line["manifest_bytes"] or digest(raw) != line["manifest_sha256"]:
            raise ValueError("the manifest is not the bytes the digest line names")
        listed = _decode(raw)
        if api.tf_evidence_manifest_problem(listed, c.plan["session"]) is not None or listed["dirs"] or listed["unreadable"] or listed["exit"] != line["exit"]:
            raise ValueError("the manifest is not the flat manifest of this session")
        with os.scandir(api.win_long(out)) as entries:
            names = sorted(e.name for e in entries)
        if names != sorted([row["name"] for row in listed["files"]] + ["evidence-manifest.json"]):
            raise ValueError("the folder holds other entries than the manifest lists")
        total, blobs = len(raw), {}
        for row in listed["files"]:
            if row["bytes"] > api.TF_DOC_LIMIT or total + row["bytes"] > RUNTIME_IMPORT_MAX:
                raise ValueError("the evidence exceeds its bound")
            blobs[row["name"]] = read_plain_bytes(out / row["name"], api.TF_DOC_LIMIT)
            if len(blobs[row["name"]]) != row["bytes"] or digest(blobs[row["name"]]) != row["sha256"]:
                raise ValueError("a file is not the bytes the manifest lists")
            total += row["bytes"]
        return raw, listed, blobs

    def settle(self, c, close, formal, pre):
        """Table S over the classified row: S1, S2 and S2b are decided before any restore write (a blocker writes nothing to the instance); a clean row restores, then R6."""
        lr, a = c.lr, self.a
        pre_restore = {k: pre[k] for k in ("table", "row", "terminal", "code")}
        done = lr.settle(close=close, formal=formal, pre_restore=pre_restore, publish=c.publish, facts=c.notes["facts"])
        reasons, codes, paths = [*c.notes["reasons"], *pre["reasons"], *done["reasons"]], [*c.notes["codes"], *pre["codes"]], [*c.notes["paths"], *pre["paths"], *done.get("paths", [])]
        row = {"pre": pre_restore, "reasons": reasons, "codes": codes, "paths": paths, "alarm": bool(pre["alarm"]) or bool(done["alarm"])}
        if done["row"] != "S7":
            if done["row"] == "S2b":
                return dict(pre, **row, disposition="RETAINED", restore_sha=None)
            name = done["row"]
            return dict(runtime_row(name, code=done["code"], alarm=row["alarm"]), **{k: row[k] for k in ("pre", "reasons", "codes", "paths")}, disposition="RETAINED", restore_sha=None)
        rel = c.prefix + "/restore-record.json"
        c.post.restore = {"rel": rel, "sha256": done["restore_record_sha256"]}
        try:
            problem = lr.verify_restored(_decode(a.read(rel)))  # R6, after S7
        except Exception as exc:  # F-4c-1: the marker is gone by now (S7), so an exception here is the row R6 over a REMOVED marker, never a blocker that says RETAINED
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES:
                raise  # ownership and journal integrity still propagate; retain() then records the marker's actual state
            problem = f"VERIFY_EXCEPTION:{type(exc).__name__}"
        if problem is not None:
            return dict(runtime_row("R6", alarm=row["alarm"]), **{k: row[k] for k in ("pre", "codes", "paths")}, reasons=[*row["reasons"], str(problem)[:300]],
                        disposition="REMOVED", restore_sha=done["restore_record_sha256"])
        return dict(pre, **row, disposition="REMOVED", restore_sha=done["restore_record_sha256"])

    def outcome_document(self, c, final, code, facts):
        """The runtime-outcome.json document (4.7) of a final row: the launch-plan binding, the pre-restore row, the marker's disposition and the variable evidence. `code` is the code
        of the Stop the stage raises, listed first among the codes. finish() writes it for every ended stage, retain() for an exception that left before finish() could (F-xr-1)."""
        return {"schema": OUTCOME_SCHEMA, "launch_plan_sha256": digest(c.plan_raw), "marker_descriptor": c.plan["marker_descriptor"], "session": c.plan["session"],
                "pre_restore": {"table": final["pre"]["table"], "row": final["pre"]["row"], "code": final["pre"]["code"]},
                "marker_disposition": "REMOVED_AFTER_VERIFIED_RESTORE" if final["disposition"] == "REMOVED" else "RETAINED", "restore_record_sha256": final["restore_sha"],
                "facts": facts, "reasons": [str(r)[:1024] for r in final["reasons"][:64]], "codes": list(dict.fromkeys(str(x)[:1024] for x in [code, *final["codes"]]))[:64],
                "paths": [str(x)[:1024] for x in final["paths"][:256]], "alarm": bool(final["alarm"]) or any(x in RUNTIME_ALARM_CODES for x in [code, *final["codes"]]),
                "alarm_codes": sorted({x for x in [code, *final["codes"]] if x in RUNTIME_ALARM_CODES})}

    def finish(self, c, final):
        """runtime-outcome.json (4.7), then the stage's result: non-terminal for a clean launch row, the Stop of the final row otherwise."""
        facts = c.post.observe(owners=False)
        terminal, code, exit_code, details = final["terminal"], final["code"], final["exit"], None
        clean = final["clean"] and final["row"] == final["pre"]["row"] and final["disposition"] == "REMOVED"
        inconsistent = final["clean"] and not clean  # a clean row is the launch row itself and its marker is gone after a verified restore, or the stage is inconsistent
        if clean and final["pre"]["table"] == "R":  # a clean not-started DEFER: STOP and the deadline are merged over it (4.6)
            terminal, code, exit_code, details = runtime_merge(terminal, code, facts, self.j.caps["stage_wall_seconds"])
        identity_error = getattr(c, "identity_error", None)
        if identity_error is not None and terminal not in ("HARD_STOP", "ROLLBACK_FAILED") and (terminal, code) != RESTORE_DEFER:
            terminal, code, exit_code, details = "HARD_STOP", identity_error.code, 1, identity_error.details
        doc = self.outcome_document(c, final, code, facts)
        if runtime_outcome_problem(doc) is not None:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        rel = c.prefix + "/runtime-outcome.json"
        c.writer.json(rel, doc, "runtime")  # written before anything below raises, so that every retained marker has its finalized binding
        c.outcome_rel = rel  # retain() writes no second document
        if inconsistent:
            stop = Stop("AUTOPILOT_EVIDENCE_INVALID")
            stop.evidence = rel
            raise stop
        if clean and final["pre"]["table"] == "F" and terminal in ("TRIAL_CODE_SIGNALS_ONLY", "DEFER") and (terminal, code) == (final["terminal"], final["code"]):
            return rel  # LAUNCH_RECORDED: Table F's clean row, the instance restored and verified
        stop = Stop(code, terminal, exit_code, details=details)
        stop.evidence = rel
        raise stop

    # ---- runtime-feedback
    def feedback(self, prefix):
        o, a, p = self.o, self.a, self.p
        if o.guard is None:
            raise Stop("AUTOPILOT_INTENT_AMBIGUOUS")
        launched = self.launched_rel.rsplit("/", 1)[0]
        outcome = _decode(a.read(self.launched_rel))
        plan = _decode(a.read(_decode(a.read(self.prepared_rel))["files"]["plan"]))
        manifest_raw = a.read(launched + "/launch/evidence-manifest.json")
        try:
            again = api.tf_assess_automated(Path(plan["out_dir"]), _decode(manifest_raw), digest(manifest_raw), p.formal.path, p.target, api.DEFAULT_MO2, p.game_data,
                                            captured=_decode(a.read(launched + "/captured.json")))
        except Exception as exc:
            if isinstance(exc, Stop) and exc.code in RUNTIME_FATAL_CODES:
                raise
            raise self.reason(prefix, "R5b", reasons=[f"ASSESSOR_AGAIN:{getattr(exc, 'code', type(exc).__name__)}"[:300]]) from None
        again_raw, first_raw = canonical(again), a.read(launched + "/table-f.json")
        if again_raw != first_raw:
            raise self.reason(prefix, "R5b", reasons=["TABLE_F_DIFFERS_FROM_PRE_RESTORE"], codes=[again["code"]])
        facts = o.guard.observe(owners=True)
        facts = {k: facts[k] or outcome["facts"][k] for k in facts}
        a.put(prefix + "/table-f-again.json", again_raw, "runtime-feedback")
        terminal, code, exit_code, details = runtime_merge(again["terminal"], again["code"], facts, self.j.caps["stage_wall_seconds"])
        row = lambda rel: {"path": rel, "sha256": digest(a.read(rel))}
        rel = prefix + "/feedback.json"
        a.json(rel, {"schema": FEEDBACK_SCHEMA, "runtime_outcome": row(self.launched_rel), "table_f": row(launched + "/table-f.json"),
                     "table_f_again": row(prefix + "/table-f-again.json"), "facts": facts,
                     "merged": {"terminal": terminal, "code": code, "exit": exit_code, "details": details}}, "runtime-feedback")
        return rel



# ---------------------------------------------------------------- S5a-3b: owner-started launch recovery (OFF: only one CLI branch of modops.py autopilot calls it)
# `modops.py autopilot --recover-launch <dead run dir> --out <new folder>` (PLAN-S5a-R4 section S5a-3b, design note r-3b/DESIGN.md). It restores the dedicated MO2 instance of a dead
# observed-launch run through LaunchRestore.settle(recovery=True) and removes the pending marker LAST. Rule W: nothing is ever written to the dead run's folder; nothing is written to
# the instance before settle's apply; exactly one create-only file (recovery-record.json) goes into --out through dedicated_publish, and only when the engine was entered or the
# marker was found absent. It is a rollback: it reads no consent, policy status or observed-launch gate. It never steals or clears an installer or run lock, starts nothing and
# touches no formal save. The new codes are RECOVERY_*; they are NOT run summary codes and join neither RUNTIME_CODES nor SUMMARY_CODES (a recovery writes no run summary).
RECOVERY_SCHEMA = "modops.autopilot-launch-recovery.v1"
RECOVERY_RECORD_NAME = "recovery-record.json"
RECOVERY_CODES = {  # the new result codes: code -> (result, exit)
    "RECOVERY_NOT_PENDING": ("HARD_STOP", 1), "RECOVERY_RUN_SHAPE": ("HARD_STOP", 1), "RECOVERY_BINDING_FAILED": ("HARD_STOP", 1),
    "RECOVERY_EVIDENCE_INVALID": ("HARD_STOP", 1), "RECOVERY_SCOPE_INVALID": ("HARD_STOP", 1),
    "RECOVERY_GUARD_HELD": ("DEFER", 4), "RECOVERY_OWNER_ACTIVE": ("DEFER", 4), "RECOVERY_CENSUS_INCOMPLETE": ("DEFER", 4)}
RECOVERY_REUSED = {  # existing codes a recovery result may carry: code -> (result, exit)
    "RUNTIME_MARKER_INVALID": ("HARD_STOP", 1), "RUNTIME_RECOVERY_GUARD_UNAVAILABLE": ("HARD_STOP", 1), "RUNTIME_RESTORE_BLOCKED": ("HARD_STOP", 1),
    "RUNTIME_RESTORE_DEFERRED": ("DEFER", 4), "RUNTIME_RESTORE_FAILED": ("ROLLBACK_FAILED", 5), "RUNTIME_RESTORE_UNSCOPED": ("ROLLBACK_FAILED", 5),
    "FORMAL_SAVE_CHANGED": ("HARD_STOP", 1), "FORMAL_SAVE_PROTECTION_FAILED": ("HARD_STOP", 1)}
RECOVERY_PUBLISH_NAMES = frozenset({"restore-record.json", "launch-restore-result.json"})  # the only documents the engine may hand to a recovery
RECOVERY_PUBLISH_LIMIT = 8 << 20
RECOVERY_RECORD_LIMIT = 16 << 20
RECOVERY_NEXT_ACTION = ("The dedicated MO2 instance is restored and its pending marker is removed. The interrupted run stays final. Recovery never clears a lock: if "
                        "modops/new-installs/.install-new-modlist.lock still exists, clear it yourself only after confirming that no autopilot or installer is running. A new run "
                        "needs a new run directory and a new trial label.")
RECOVERY_FORMAL_ACTION = ("The dedicated MO2 instance is restored and its pending marker is removed, but the formal saves changed or could not be verified afterwards. Start no new run "
                          "and change nothing in MO2 or the game until the owner has checked the formal saves.")
RECOVERY_TARGET_SCOPE_SCHEMA = "modops.autopilot-target-scope.v1"


class RecoveryRefusal(Exception):
    """A recovery verdict that is not RECOVERED: a result code (RECOVERY_CODES or RECOVERY_REUSED), its reasons, and whether the record is written (record=True only when
    the marker was found absent)."""
    def __init__(self, code, reasons=(), *, record=False):
        super().__init__(code)
        self.code, self.reasons, self.record = code, [str(r)[:1024] for r in list(reasons)[:64]], record


class RecoveryDefect(ValueError):
    """One check of the bound evidence failed. `code` is its fixed reason; the guard below reports group:code, never exception text or a path."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@contextlib.contextmanager
def _recovery_evidence_guard(name, code="RECOVERY_EVIDENCE_INVALID"):
    """Every defect of one piece of evidence is one RecoveryRefusal naming it (group:fixed reason of the check, or group:class or code of a reused reader's exception); a
    BaseException (an interrupted recovery) passes through."""
    try:
        yield
    except RecoveryRefusal:
        raise
    except (Stop, ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, api.ModopsError) as exc:
        raise RecoveryRefusal(code, [f"{name}:{getattr(exc, 'code', type(exc).__name__)}"]) from None


class RecoveryStore(Artifacts):
    """The dead run's listed bytes, read-only: every read verifies the listed size and sha256 and is logged (the record's inputs); no write ever reaches the run."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reads = []

    def read(self, rel):
        raw = super().read(rel)
        if rel not in self.reads:
            self.reads.append(rel)
        return raw


def _recovery_refuse_write():
    raise Stop("AUTOPILOT_INSPECTION_ONLY")


def recovery_run(run_dir):
    """(run path, run.json document, its bytes) of the dead run, validated like binding_problem does (marker bytes, self digest, structure; no policy, snapshot or consent)."""
    run = Path(os.path.abspath(str(run_dir)))
    try:
        plain_chain(run)
        if _read_created(run / RUN_MARKER, len(RUN_MARKER_BYTES)) != RUN_MARKER_BYTES:
            raise Stop("AUTOPILOT_RUN_INVALID")
        raw = _read_created(run / "run.json", RUN_LIMIT)
        doc = _decode(raw)
        RunJournal._validate(doc, dict.fromkeys(COUNTERS, 1 << 62))
    except (Stop, OSError, ValueError, KeyError, TypeError, api.ModopsError):
        raise RecoveryRefusal("RECOVERY_BINDING_FAILED", ["RUN_INVALID"]) from None
    return run, doc, raw


def recovery_mode(doc):
    """interrupted (an active intent, no terminal) or finalized (no active intent, a terminal) of a run v3; anything else is RECOVERY_RUN_SHAPE."""
    if doc["schema"] != RUN_SCHEMA_V3:
        raise RecoveryRefusal("RECOVERY_RUN_SHAPE", ["SCHEMA"])
    if doc["active"] is not None and doc["terminal"] is None:
        return "interrupted"
    if doc["active"] is None and doc["terminal"] is not None:
        return "finalized"
    raise RecoveryRefusal("RECOVERY_RUN_SHAPE", ["STATE"])


def recovery_rows_problem(rows, manifest):
    """The fixed code of the first defect of the rows artifact against the manifest's preimage observation (the checks LaunchRestore.snapshot enforces and runtime_prepared_check
    does not), else None."""
    obs = manifest["observation"]
    if not isinstance(rows, list) or not rows:
        return "ROWS_SHAPE"
    seen, size = set(), 0
    for row in rows:
        if not isinstance(row, list) or len(row) < 2 or not isinstance(row[0], str) or not row[0] or row[1] not in ("file", "dir"):
            return "ROWS_SHAPE"
        if len(row) not in ((7,) if row[1] == "file" else (4, 7)) or any(type(v) is not int for v in row[2:]):  # a mutable folder keeps only (dev, ino)
            return "ROWS_SHAPE"
        key = api.name_key(row[0])
        if key in seen:
            return "ROWS_DUPLICATE"
        seen.add(key)
        size += row[4] if row[1] == "file" else 0
    if _rows_digest(rows) != obs["sha256"] or len(rows) != obs["entries"] or size != obs["bytes"]:
        return "ROWS_OBSERVATION"
    return None


def recovery_scope(preflight, ownership, scope_doc, prepared, manifest):
    """The scan scope p.activity_scope(lease) had at the runtime stage, rebuilt from the dead run's listed evidence only (ValueError for any defect): the trial trees of
    target-scope.json (cross-checked with the prepared document and the manifest's trial observation), the downloads folders inside the target, the containers the run
    created, the installer lock path and the mutable folders. Pure."""
    syn = api.toolkit_sibling("autonomy_synth")
    syn.obj(scope_doc, ("schema", "ownership", "preflight", "trial"))
    trial = syn.obj(scope_doc["trial"], ("install_id", "root", "plan_sha256", "folders", "profile", "allowed"))
    allowed = syn.obj(trial["allowed"], ("mods", "profiles"))
    iid, profile = prepared["iid"], prepared["profile"]
    target = Path(preflight["inputs"]["target"])
    if (scope_doc["schema"] != RECOVERY_TARGET_SCOPE_SCHEMA or trial["install_id"] != iid or trial["profile"] != profile or allowed["profiles"] != [profile]
            or not isinstance(trial["root"], str) or os.path.normcase(trial["root"]) != os.path.normcase(str(target / "modops" / "new-installs" / iid))
            or not isinstance(allowed["mods"], list) or len(allowed["mods"]) > 4096):
        raise RecoveryDefect("TARGET_SCOPE_IDENTITY")
    for name in [profile, *allowed["mods"]]:
        if not isinstance(name, str) or len(api.ni_member(name, "target scope")) != 1:
            raise RecoveryDefect("TARGET_SCOPE_NAME")
    if any(not name.endswith(f" -nm-{iid}") for name in allowed["mods"]):
        raise RecoveryDefect("TARGET_SCOPE_MOD")
    trees = {f"profiles/{profile}", f"modops/new-installs/{iid}", *(f"mods/{name}" for name in allowed["mods"])}
    seen = manifest["trial"]
    if not isinstance(seen, dict) or set(seen) != {"profile", "trees"} or not isinstance(seen["trees"], dict) or not set(seen["trees"]) <= trees:
        raise RecoveryDefect("MANIFEST_TRIAL_TREES")
    containers = ownership["target_containers"]
    if not isinstance(containers, dict) or not set(containers) <= {"modops", "modops/new-installs"}:
        raise RecoveryDefect("CONTAINERS")
    mutable = {".", "mods", "profiles", "modops", "modops/new-installs"}
    mo2 = [path for label, path in preflight["protected"] if label == "MO2 downloads"]
    if len(mo2) > 1:
        raise RecoveryDefect("MO2_DOWNLOADS")
    for text in (preflight["inputs"]["downloads"], *mo2):
        path = Path(text)
        if path != target and api._acq_within(path, target):
            trees.add(path.relative_to(target).as_posix())
            mutable.update(p.relative_to(target).as_posix() for p in path.parents if p == target or api._acq_within(p, target))
    return {"trees": sorted(trees), "containers": sorted(containers), "files": [f"modops/new-installs/{api.NI_LOCK}"], "mutable": sorted(mutable)}


def recovery_evidence(run, doc, marker, mode):
    """The dead run's bound inputs (design G1), read only through RecoveryStore: preflight, ownership, the prepared document and its five files, the install target scope, the
    ini and the formal baseline the run bound, and for a finalized run its outcome document. Raises RecoveryRefusal (RECOVERY_EVIDENCE_INVALID or RECOVERY_SCOPE_INVALID)."""
    first, count = {}, {}
    for row in doc["outcomes"]:
        first.setdefault(row["stage"], row)
        count[row["stage"]] = count.get(row["stage"], 0) + 1
    for stage in ("preflight", "ownership", "install", "runtime-prepare"):
        if count.get(stage) != 1 or first[stage]["terminal"] is not None or not isinstance(first[stage]["evidence"], str):
            raise RecoveryRefusal("RECOVERY_EVIDENCE_INVALID", [f"ROWS:{stage}"])
    pre, own, ins, prep = (first[stage] for stage in ("preflight", "ownership", "install", "runtime-prepare"))
    pre_dir = pre["evidence"].rsplit("/", 1)[0]
    with _recovery_evidence_guard("STORE"):
        lifted = Artifacts(run, doc["files"], doc["counters"], dict.fromkeys(COUNTERS, 1 << 62), checkpoint=_recovery_refuse_write, check=lambda: None,
                           series_spent=doc.get("series_spent"))
        policy_raw = lifted.read(pre_dir + "/policy.json")
        caps = policy_caps((policy_raw, _decode(policy_raw)), doc.get("series_spent"))
        store = RecoveryStore(run, doc["files"], doc["counters"], caps, checkpoint=_recovery_refuse_write, check=lambda: None, series_spent=doc.get("series_spent"))
    with _recovery_evidence_guard("PREFLIGHT"):
        preflight = PreflightEvidence.read(store, pre["evidence"], doc["schema"])
        if preflight["inputs"] != doc["inputs"]:
            raise RecoveryDefect("INPUTS")
    with _recovery_evidence_guard("OWNERSHIP"):
        ownership = OwnedSession.read_ownership(store, own["evidence"], doc["schema"])
        if ownership["preflight"] != pre["evidence"]:
            raise RecoveryDefect("PREFLIGHT_REL")
    with _recovery_evidence_guard("PREPARED"):
        if not prep["evidence"].endswith("/runtime-prepared.json"):
            raise RecoveryDefect("PATH")
        prepared = _decode(store.read(prep["evidence"]))
        runtime_prepared_check(store, prepared, prep["evidence"])  # the plan, the snapshot, the rows and the launch inputs agree
        plan_rel = prepared["files"]["plan"]
        found = [r["path"] for r in doc["files"] if r["sha256"] == marker["launch_plan_sha256"] and PLAN_PATH.fullmatch(r["path"])]
        if found != [plan_rel]:
            raise RecoveryDefect("PLAN_PATH")
        manifest = _decode(store.read(prepared["files"]["manifest"]))
        rows = _decode(store.read(prepared["files"]["rows"]))
        bundle = store.read(prepared["files"]["bundle"])
        if digest(canonical(manifest)) != marker["snapshot_sha256"]:  # implied by binding_problem and runtime_prepared_check, kept explicit (DESIGN 6.2 item 3)
            raise RecoveryDefect("MANIFEST_SNAPSHOT")
        if manifest["root_id"] != marker["root_id"]:
            raise RecoveryDefect("MANIFEST_ROOT")
        problem = recovery_rows_problem(rows, manifest)
        if problem is not None:
            raise RecoveryDefect(problem)
        if manifest["observation"] != preflight["target_observation"]:
            raise RecoveryDefect("PREIMAGE")
        ini = store.read(pre_dir + "/ModOrganizer.ini")
        entries = [f for f in manifest["files"] if api.name_key(f["path"]) == api.name_key("ModOrganizer.ini")]
        if len(entries) != 1 or entries[0]["sha256"] != digest(ini):
            raise RecoveryDefect("INI")
        formal_raw = store.read(pre_dir + "/formal-baseline.json") if preflight["formal"]["configured"] is True else None
        if mode == "interrupted":
            if not {prep["evidence"], plan_rel} <= {r["path"] for r in doc["active"]["inputs"]}:
                raise RecoveryDefect("ACTIVE_INPUTS")
    outcome = None
    if mode == "finalized":
        with _recovery_evidence_guard("OUTCOME"):
            rows_runtime = [r for r in doc["outcomes"] if r["stage"] == "runtime"]
            if len(rows_runtime) != 1:
                raise RecoveryDefect("LAUNCH_ROWS")
            raw = _decode(store.read(f"stages/{rows_runtime[0]['sequence']:05d}-runtime/runtime-outcome.json"))
            if runtime_outcome_problem(raw) is not None:
                raise RecoveryDefect("OUTCOME")
            outcome = {k: copy.deepcopy(raw[k]) for k in ("pre_restore", "codes", "facts", "marker_disposition", "restore_record_sha256")}
    with _recovery_evidence_guard("SCOPE", "RECOVERY_SCOPE_INVALID"):
        scope_doc = _decode(store.read(ins["evidence"].rsplit("/", 1)[0] + "/target-scope.json"))
        if scope_doc.get("ownership") != own["evidence"] or scope_doc.get("preflight") != pre["evidence"]:
            raise RecoveryDefect("BINDINGS")
        scope = recovery_scope(preflight, ownership, scope_doc, prepared, manifest)
    return types.SimpleNamespace(store=store, preflight=preflight, ownership=ownership, prepared=prepared, manifest=manifest, rows=rows, bundle=bundle, ini=ini,
                                 formal_raw=formal_raw, outcome=outcome, scope=scope, stage_seconds=caps["stage_wall_seconds"])


def recovery_deadline(seconds):
    """A check that raises FORMAL_SAVE_PROTECTION_FAILED once `seconds` have passed (the bound of a formal verify, as protection_tick)."""
    end = time.monotonic() + seconds

    def check():
        if time.monotonic() > end:
            raise Stop("FORMAL_SAVE_PROTECTION_FAILED")
    return check


def recovery_formal(ev):
    """(FormalSaves, observation) of the live formal saves, required to be PASS (OQ9) and to be the baseline the dead run bound: NOT_CONFIGURED is not PASS. A proven change is
    FORMAL_SAVE_CHANGED; everything else that cannot be proven is FORMAL_SAVE_PROTECTION_FAILED. Read-only, bounded by the run's own stage_wall_seconds."""
    try:
        toolkit = checked_path(Path(api.toolkit_sibling("autonomy").__file__).resolve().parents[1])
        formal = FormalSaves(toolkit, api.FORMAL_BASELINE, check=recovery_deadline(ev.stage_seconds))
        status = formal.verify()
    except Stop as exc:
        raise RecoveryRefusal("FORMAL_SAVE_CHANGED" if exc.code == "FORMAL_SAVE_CHANGED" else "FORMAL_SAVE_PROTECTION_FAILED", [exc.code]) from None
    except (OSError, ValueError, KeyError, TypeError, api.ModopsError):
        raise RecoveryRefusal("FORMAL_SAVE_PROTECTION_FAILED", ["FORMAL_UNREADABLE"]) from None
    if not formal.configured or status.get("status") != "PASS":
        raise RecoveryRefusal("FORMAL_SAVE_PROTECTION_FAILED", [str(status.get("status"))])
    # The listed formal-baseline.json is the file PreflightEvidence.read bound to the run's recorded sha256, roots and file count: the live baseline must be those very bytes.
    if ev.preflight["formal"]["configured"] is not True or formal.raw is None or formal.raw != ev.formal_raw:
        raise RecoveryRefusal("FORMAL_SAVE_PROTECTION_FAILED", ["BASELINE_NOT_THE_RUNS"])
    return formal, status


def recovery_check(root, root_id):
    """The restore-mode check of a recovery (no STOP, no stage deadline, no owner raise): at most twice a second, the dedicated instance still has the identity the marker binds."""
    last = [0.0]

    def check():
        if time.monotonic() - last[0] >= 0.5:
            last[0] = time.monotonic()
            if api.dedicated_root_id(root) != root_id:
                raise Stop("RECOVERY_ROOT_CHANGED")
    return check


def recovery_census():
    """The census seam of the engine: a complete, empty census, or a Stop that makes settle return S3 at once (a recovery defers to the owner; it never polls for a process)."""
    census = guarded_census()
    if not isinstance(census, dict) or census.get("complete") is not True:
        raise Stop("RECOVERY_CENSUS_INCOMPLETE")
    if census.get("matches"):
        raise Stop("RECOVERY_CENSUS_BUSY")
    return census


def _recovery_out_apart(out, run_dir):
    """Rule W: nothing is ever written to the dead run's folder, so `out` must be apart from it. Paths and identities only (no file of the run is read); one inside the other, the
    same folder, or a separation that cannot be proven refuses, with the wording of dedicated_output_check."""
    if api.dedicated_overlap(out, run_dir):
        raise api.ModopsError("DEDICATED_OUTPUT_UNSAFE", f"{str(out)[:200]}: it is, contains or lies inside the dead run's folder, or its separation from it cannot be proven; nothing was written")


def _recovery_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _recovery_state(root, marker_path):
    state = api.ni_lookup(marker_path)
    return "REMOVED" if state == "absent" else "RETAINED" if state == "present" else "UNKNOWN"


def _recovery_steps(run_dir, out, root, rec, held):
    """S1 to S3 of the design: returns the engine's `done` dict, or raises RecoveryRefusal. `rec` is the record under construction, `held` receives the guard."""
    marker_path = root.joinpath(*api.LAUNCH_RESTORE_PENDING)
    run = Path(os.path.abspath(str(run_dir)))
    rec["run"]["path"] = str(run)
    # S1a: the marker. Absent is the idempotent re-run (LAUNCH-11): nothing to restore, and the record is the only thing written.
    if api.ni_lookup(marker_path) == "absent":
        rec["marker_after"] = "ABSENT"
        with contextlib.suppress(Stop, OSError, ValueError, api.ModopsError):
            rec["run"]["run_json_sha256"] = digest(_read_created(run / "run.json", RUN_LIMIT))
        raise RecoveryRefusal("RECOVERY_NOT_PENDING", ["MARKER_ABSENT"], record=True)
    try:
        marker = LaunchRestore.read_marker(root)
        marker_sha = digest(api._dedicated_plain_file(marker_path, 4096))
    except (Stop, OSError, ValueError, api.ModopsError):
        raise RecoveryRefusal("RUNTIME_MARKER_INVALID", ["MARKER"]) from None
    rec["marker"] = dict(marker, sha256=marker_sha)
    # S1b, S1c: the run and the launch binding validator
    run, doc, raw = recovery_run(run_dir)
    mode = recovery_mode(doc)
    rec["mode"], rec["run"]["run_json_sha256"], rec["run"]["terminal"] = mode, digest(raw), doc["terminal"]
    problem = LaunchRestore.binding_problem(run, marker, mode=mode, root=root)
    if problem is not None:
        raise RecoveryRefusal("RECOVERY_BINDING_FAILED", [problem])
    # S1d: the bound inputs (G1) and the scope
    ev = recovery_evidence(run, doc, marker, mode)
    rec["scope"], rec["run"]["runtime_outcome"] = ev.scope, ev.outcome
    # S2a: the recovery guard, before any write
    try:
        guard = RecoveryGuard.acquire(marker["root_id"])
    except Stop as exc:
        raise RecoveryRefusal(exc.code, ["GUARD"]) from None
    if guard is None:
        raise RecoveryRefusal("RECOVERY_GUARD_HELD", ["LIVE_HOLDER"])
    held.append(guard)
    rec["guard"] = {"name": RecoveryGuard.mutex_name(marker["root_id"])}
    # S2b: under the guard the marker and its binding must still be what S1 saw
    if api.ni_lookup(marker_path) == "absent":
        rec["marker_after"] = "ABSENT"
        raise RecoveryRefusal("RECOVERY_NOT_PENDING", ["MARKER_ABSENT_UNDER_GUARD"], record=True)
    try:
        again = LaunchRestore.read_marker(root)
    except Stop:
        raise RecoveryRefusal("RUNTIME_MARKER_INVALID", ["MARKER"]) from None
    problem = "MARKER_CHANGED" if again != marker else LaunchRestore.binding_problem(run, marker, mode=mode, root=root)
    if problem is not None:
        raise RecoveryRefusal("RECOVERY_BINDING_FAILED", [problem])
    # S2c: nothing of the launch, and no owner tool, runs (two independent views of the process list)
    census = guarded_census()
    if not isinstance(census, dict) or census.get("complete") is not True:
        raise RecoveryRefusal("RECOVERY_CENSUS_INCOMPLETE", ["CENSUS"])
    if census.get("matches"):
        raise RecoveryRefusal("RECOVERY_OWNER_ACTIVE", [f"{m.get('name')}:{m.get('pid')}" for m in census["matches"]])
    try:
        owners = owner_processes()
    except Stop:
        raise RecoveryRefusal("RECOVERY_CENSUS_INCOMPLETE", ["OWNER_PROCESSES"]) from None
    if owners:
        raise RecoveryRefusal("RECOVERY_OWNER_ACTIVE", list(owners))
    rec["census"] = {"complete": True, "matches": [], "owner_processes": []}
    # S2d: the formal saves must verify PASS, and be the baseline the dead run bound (OQ9)
    formal, before = recovery_formal(ev)
    rec["formal"]["before"] = dict(before)
    # S2e: the record's destination is still valid before the first write to the instance
    api.dedicated_output_check(out, root)
    _recovery_out_apart(out, run_dir)
    # S3: the engine. settle(recovery=True) skips S1 (no native session) and S2b (the retained blocker is what a recovery undoes); it never reads pre_restore.
    collected = {}

    def publish(name, data):
        if name not in RECOVERY_PUBLISH_NAMES or not isinstance(data, bytes) or sum(map(len, collected.values())) + len(data) > RECOVERY_PUBLISH_LIMIT:
            raise Stop("RECOVERY_PUBLISH_REFUSED")
        collected[name] = data
    # AUTO-S0 repair (D2): the verified pending marker bound to the dead run is the receipt of the launch this recovery undoes
    engine = LaunchRestore(root, ev.manifest, ev.rows, ev.scope, check=recovery_check(root, marker["root_id"]), bundle=ev.bundle, ini=ev.ini,
                           read_ini=lambda: api._dedicated_plain_file(root / "ModOrganizer.ini", api.NI_INI_LIMIT), marker=marker,
                           protected=[*formal.roots, *([api.DEFAULT_MO2] if api.DEFAULT_MO2 else []), Path(ev.preflight["roots"]["game"]["path"])],
                           census=recovery_census, run_id=run.name,
                           rollback_receipt=api.toolkit_sibling("autonomy").entry_receipt("launch", ENTRY_CAPABILITY["launch"], run.name, marker_sha))
    rec["engine_entered"] = True
    done = engine.settle(close=None, formal=before, pre_restore=None, publish=publish, recovery=True, facts={})
    rec["engine"] = {k: done.get(k) for k in ("row", "code", "terminal", "exit", "marker", "alarm", "restore_record_sha256", "reasons", "paths")}
    rec["marker_after"] = _recovery_state(root, marker_path)
    if "restore-record.json" in collected:
        rec["restore_record"] = _decode(collected["restore-record.json"])
    # S4: the formal saves once more (D5): a restore must leave them as they were
    formal.check = recovery_deadline(ev.stage_seconds)
    try:
        after = dict(formal.verify())
    except Stop as exc:
        after = {"status": "CHANGED" if exc.code == "FORMAL_SAVE_CHANGED" else "UNVERIFIED", "error": exc.code}
    except (OSError, ValueError, KeyError, TypeError, api.ModopsError):
        after = {"status": "UNVERIFIED", "error": "FORMAL_UNREADABLE"}
    rec["formal"]["after"] = after
    rec["locks"] = {"installer_lock": api.ni_lookup(root.joinpath("modops", "new-installs", api.NI_LOCK)), "run_lock": api.ni_lookup(run / RunOwnership.NAME)}
    rec["inputs"] = [{"path": rel, "sha256": ev.store.record(rel)["sha256"], "bytes": ev.store.record(rel)["bytes"]} for rel in ev.store.reads]
    return done, after


def _recovery_verdict(done, after):
    """(code, reasons) of the engine's Table S row and the formal saves after it (design section 4)."""
    row, reasons = done["row"], list(done.get("reasons") or [])
    if row == "S7":
        code = "RECOVERED"
    elif row in ("S5", "S6"):
        code = done["code"]
    elif row == "S3":
        code = ("RECOVERY_OWNER_ACTIVE" if reasons == ["RECOVERY_CENSUS_BUSY"] else "RECOVERY_CENSUS_INCOMPLETE" if reasons == ["RECOVERY_CENSUS_INCOMPLETE"]
                else "RUNTIME_RESTORE_BLOCKED")
    else:
        code = done["code"] if done.get("code") in RECOVERY_REUSED else "RUNTIME_RESTORE_BLOCKED"
    if after.get("status") != "PASS":
        fact = "FORMAL_SAVE_CHANGED" if after.get("status") == "CHANGED" else "FORMAL_SAVE_PROTECTION_FAILED"
        reasons.append("FORMAL_AFTER:" + fact)
        if (RECOVERY_CODES.get(code) or RECOVERY_REUSED.get(code, ("RECOVERED", 0)))[0] != "ROLLBACK_FAILED":  # a formal change outranks a restored or deferred result; a failed restore stays worse
            code = fact
    return code, reasons


def _recovery_next_action(code, engine):
    """The fixed text the owner reads after a recovery: RECOVERY_NEXT_ACTION only when the result is RECOVERED; RECOVERY_FORMAL_ACTION when the instance was restored (engine row S7)
    but a formal fact ended the result (a formal change blocks every further run); None in every other case."""
    if code == "RECOVERED":
        return RECOVERY_NEXT_ACTION
    if (engine or {}).get("row") == "S7" and code in ("FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED"):
        return RECOVERY_FORMAL_ACTION
    return None


def recovery_result(code, reasons, extra=None):
    table = RECOVERY_CODES.get(code) or RECOVERY_REUSED.get(code) or (("RECOVERED", 0) if code == "RECOVERED" else None)
    if table is None:
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED")
    result, exit_code = table
    return dict(extra or {}, result=result, exit=exit_code, code=code, reasons=[str(r)[:1024] for r in list(reasons)[:64]])


def recover_launch(run_dir, out, *, root):
    """The whole recovery of one dead run (design sections 3 and 4). Returns {result, exit, code, reasons, record, next_action}; an unsafe or existing `out` is the
    ModopsError of dedicated_output_check, raised before anything else is read. The guard is released on every exit, a BaseException included."""
    root = Path(os.path.abspath(str(root)))
    api.dedicated_output_check(out, root)  # S0, first
    _recovery_out_apart(out, run_dir)  # S0: the record's folder is apart from the dead run's folder, decided from paths and identities before anything of the run is read
    rec = {"schema": RECOVERY_SCHEMA, "started": _recovery_utc(), "finished": None, "result": None, "exit": None, "code": None, "reasons": [], "mode": None,
           "run": {"path": None, "run_json_sha256": None, "terminal": None, "runtime_outcome": None}, "marker": None, "inputs": [], "scope": None, "guard": None,
           "census": None, "formal": {"before": None, "after": None}, "engine": None, "restore_record": None, "marker_after": None, "locks": None,
           "next_action": None}
    held, write = [], False
    try:
        try:
            done, after = _recovery_steps(run_dir, out, root, rec, held)
            code, reasons = _recovery_verdict(done, after)
            write = True
        except RecoveryRefusal as refusal:
            code, reasons, write = refusal.code, refusal.reasons, refusal.record
        except api.ModopsError as exc:
            if exc.code == "DEDICATED_OUTPUT_UNSAFE":
                raise
            code, reasons, write = "RECOVERY_EVIDENCE_INVALID", [f"UNEXPECTED:{exc.code}"], rec.get("engine_entered", False)
        except (Stop, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            code, reasons, write = "RECOVERY_EVIDENCE_INVALID", [f"UNEXPECTED:{getattr(exc, 'code', type(exc).__name__)}"], rec.get("engine_entered", False)
        rec.pop("engine_entered", None)
        result = recovery_result(code, reasons)
        rec.update(result=result["result"], exit=result["exit"], code=code, reasons=result["reasons"], finished=_recovery_utc())
        rec["next_action"] = _recovery_next_action(code, rec["engine"])
        result.update(record=None, next_action=rec["next_action"], mode=rec["mode"])
        if write:
            data = canonical(rec) + b"\n"
            if len(data) > RECOVERY_RECORD_LIMIT:
                data = canonical(dict(rec, restore_record=None, restore_record_omitted=True)) + b"\n"
            try:
                _recovery_out_apart(out, run_dir)
                result["record"] = str(api.dedicated_publish(os.path.join(str(out), RECOVERY_RECORD_NAME), root, data))
            except (api.ModopsError, OSError) as exc:
                result["record_error"] = getattr(exc, "code", type(exc).__name__)
        return result
    finally:
        for guard in held:
            guard.release()


def recover_launch_command(run_dir, out):
    """modops.py autopilot --recover-launch <dead run dir> --out <new folder>: the owner-started rollback. Exit 0 RECOVERED, 1 HARD_STOP, 4 DEFER, 5 ROLLBACK_FAILED, 2 for a
    missing option or dedicated root. Nothing in the pipeline calls it."""
    root = api.AUTOPILOT_MO2_ROOT
    if not isinstance(root, str) or not root or not isinstance(run_dir, str) or not run_dir.strip() or not isinstance(out, str) or not out.strip():
        print("autopilot --recover-launch: needs a run directory, --out and a configured autopilot_mo2_root", file=sys.stderr)
        return 2
    result = recover_launch(run_dir, out, root=root)
    print(f"{result['result']}: {result['code']}; record: {result['record'] or 'not written'}")
    if result["reasons"]:
        reasons = sorted(result["reasons"], key=lambda reason: not str(reason).startswith("FORMAL_AFTER:"))  # F-5-1: a formal fact first, the line shows at most 8 (the record keeps every one)
        print("reasons: " + "; ".join(reasons[:8]))
    if result.get("record_error"):
        print(f"warning: record NOT_WRITTEN: {result['record_error']}")
    if result.get("next_action"):
        print(result["next_action"])
    return result["exit"]


# ---------------------------------------------------------------- route-1: `route-state` (read-only; the clean-start fact of the delegated launcher route)
# modops.py route-state --data <launcher data folder> --json <new file>. SKSE rewrites <Documents>\My Games\Skyrim Special Edition\SKSE\skse64.log at every start of the
# game, so its bytes identify one start. An observed run keeps a copy of that log in its launch folder. The document says whether the current log is byte-equal to the copy
# in exactly one launch folder of a run under <data>\autopilot\. The launcher judges that run (its summary, its anchor, the difference); this command only reads. Its only
# write is the document, create-only. Standard library only.
ROUTE_STATE_SCHEMA = "modops.route-state.v1"
ROUTE_STATE_REASONS = ("MATCH", "NO_SKSE_LOG", "LOG_READONLY", "NO_MATCH", "AMBIGUOUS", "GAME_RUNNING", "TOO_MANY_RUNS", "BAD_DATA", "ERROR")
ROUTE_LOG_LIMIT = 16 << 20  # bytes of the current log or of one copy
ROUTE_MAX_RUNS = 4096  # run folders read at most
ROUTE_MAX_COPIES = 64  # launch folders read at most in one run
ROUTE_DOCUMENT_LIMIT = 4096
ROUTE_RUN_NAME = re.compile(r"run-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8}")
ROUTE_GAME_NAMES = ("skyrimse.exe", "skse64_loader.exe")  # compared with casefold, as guarded_census does


def route_game_present(processes=None):
    """True unless the process census completed and holds neither SkyrimSE.exe nor skse64_loader.exe. An exception, an incomplete enumeration, a malformed row, a
    non-str or empty name all count as present (the wrapper never says 'no game' on a doubt). `processes` and toolhelp_processes are the tests' seams."""
    try:
        complete, listing = (processes or toolhelp_processes)()
        if complete is not True:
            return True
        for row in listing:
            name = row[0]
            if not isinstance(name, str) or not name or name.casefold() in ROUTE_GAME_NAMES:
                return True
    except Exception:
        return True
    return False


def route_read_plain(path, limit=ROUTE_LOG_LIMIT):
    """The bytes of a regular file of at most `limit` bytes with no reparse point or cloud placeholder in its ancestry or at the file itself.
    FileNotFoundError when it is absent; ValueError for an unsafe, oversized or shifting file; OSError from the file system."""
    problem = api.qa_plain_problem(path)
    if problem is not None:
        raise ValueError(problem)
    long = api.win_long(path)
    before = os.lstat(long)
    if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
        raise ValueError("NOT_REGULAR_OR_OVER_LIMIT")
    with open(long, "rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != before.st_size:
        raise ValueError("CHANGED_WHILE_READ")
    return data


def route_state(data, *, documents=None, processes=None):
    """The route-state document (a dict of at most ROUTE_DOCUMENT_LIMIT bytes) for the launcher data folder `data`. It never raises."""
    doc = {"schema": ROUTE_STATE_SCHEMA, "reason": "ERROR", "run_id": None, "skse64_sha256": None, "unreadable": 0}
    try:
        if not isinstance(data, str) or not data or "\0" in data or not os.path.isabs(data) or not re.match(r"[A-Za-z]:[\\/]", data):
            doc["reason"] = "BAD_DATA"
            return doc
        if api.qa_plain_problem(Path(data)) is not None:
            doc["reason"] = "BAD_DATA"
            return doc
        if route_game_present(processes):
            doc["reason"] = "GAME_RUNNING"
            return doc
        folder = (documents or api.qa_documents_dir)()
        log = Path(folder) / "My Games" / "Skyrim Special Edition" / "SKSE" / "skse64.log"
        try:
            attributes = getattr(os.lstat(api.win_long(log)), "st_file_attributes", 0)
        except FileNotFoundError:
            doc["reason"] = "NO_SKSE_LOG"
            return doc
        if attributes & stat.FILE_ATTRIBUTE_READONLY:
            doc["reason"] = "LOG_READONLY"
            return doc
        current = route_read_plain(log, ROUTE_LOG_LIMIT)
        doc["skse64_sha256"] = digest(current)
        runs = []
        root = Path(data) / "autopilot"
        try:
            with os.scandir(api.win_long(root)) as entries:
                for entry in entries:
                    if ROUTE_RUN_NAME.fullmatch(entry.name):
                        if len(runs) >= ROUTE_MAX_RUNS:
                            doc["reason"] = "TOO_MANY_RUNS"
                            return doc
                        runs.append(entry.name)
        except (FileNotFoundError, NotADirectoryError):
            runs = []
        matches, unreadable = [], 0
        for name in sorted(runs):
            copies = []
            try:
                stages = root / name / "work" / "stages"
                with os.scandir(api.win_long(stages)) as entries:
                    stage_names = sorted(entry.name for entry in entries if re.fullmatch(r"[0-9]+-runtime", entry.name))
                for stage in stage_names:
                    with os.scandir(api.win_long(stages / stage)) as entries:
                        copies += [stages / stage / entry.name / "skse64.log" for entry in sorted(entries, key=lambda e: e.name) if entry.name.startswith("trial-launch-")]
            except (FileNotFoundError, NotADirectoryError):
                pass
            except OSError:
                unreadable += 1
            if len(copies) > ROUTE_MAX_COPIES:
                unreadable += len(copies) - ROUTE_MAX_COPIES
                copies = copies[:ROUTE_MAX_COPIES]
            for copy in copies:
                try:
                    if route_read_plain(copy, ROUTE_LOG_LIMIT) == current:
                        matches.append(name)
                except FileNotFoundError:
                    continue
                except (OSError, ValueError):
                    unreadable += 1
        doc["unreadable"] = unreadable
        if len(matches) == 1:
            doc["reason"], doc["run_id"] = "MATCH", matches[0]
        else:
            doc["reason"] = "NO_MATCH" if not matches else "AMBIGUOUS"
    except Exception:
        doc["reason"], doc["run_id"] = "ERROR", None
    return doc


def route_state_command(data, json_out, *, documents=None, processes=None):
    """modops.py route-state --data <launcher data folder> --json <new file>. Exit 0 whenever the document is produced; 2 for a usage error, an existing file, an unsafe
    destination or a failed write (then no document and nothing on stdout)."""
    if not isinstance(data, str) or not data or not isinstance(json_out, str) or not json_out or "\0" in json_out or not os.path.isabs(json_out):
        print("route-state: needs --data and an absolute --json", file=sys.stderr)
        return 2
    target = Path(json_out)
    try:
        if api.qa_plain_problem(target) is not None or not target.parent.is_dir():
            print("route-state: the --json destination is unsafe or its folder is absent", file=sys.stderr)
            return 2
        raw = canonical(route_state(data, documents=documents, processes=processes)) + b"\n"
        if len(raw) > ROUTE_DOCUMENT_LIMIT:
            return 2
        created = False
        try:
            with open(api.win_long(target), "xb") as stream:
                created = True
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        except OSError:
            if created:  # a partial document is no document
                try:
                    os.unlink(api.win_long(target))
                except OSError:
                    pass
            raise
    except OSError as exc:
        print(f"route-state: the document was not written ({type(exc).__name__})", file=sys.stderr)
        return 2
    return 0
