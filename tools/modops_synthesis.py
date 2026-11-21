"""Pinned Synthesis 0.36.6 orchestration; standard library, no runtime builds.

External interface only, not an upstream source port. Contract inspected at
Mutagen-Modding/Synthesis d8150fb29d544216081e37e2704e56e3b48460f7:
Execution/Settings/V2, Settings/CliPatcherSettings.cs and Commands/
RunPatcherPipelineCommand.cs. Upstream remains a separately licensed GPL tool.

Admitted profiles require English, UTF-8 embedded strings and explicit Full
master style without fallback. BSA digests are cached by file identity and
change metadata, including NTFS ChangeTime on Windows. A dead generation owner
can be recovered using the process birth identity recorded in the lock.
"""
from __future__ import annotations

import copy
import contextlib
import hashlib
import json
import os
import signal
import sys
import time
import uuid
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile

from modops_conflicts import ordered_mods, read_tes4, iter_records
from modops_shared import inherited_temp_dir, require_desktop_lease, terminate_tree

SOURCE_COMMIT = "d8150fb29d544216081e37e2704e56e3b48460f7"
CLI_TYPE = "Synthesis.Bethesda.Execution.Settings.CliPatcherSettings, Synthesis.Bethesda.Execution"
PROFILE_TYPE = "Synthesis.Bethesda.Execution.Settings.V2.SynthesisProfile, Synthesis.Bethesda.Execution"
RECEIPT = ".modops-synthesis.json"
PERSISTENCE = ".modops-synthesis-persistence"
LOCK_NAME = ".synthesis-generation.lock"
_ARCHIVE_CACHE = {}
PLUGIN_SUFFIXES = {".esp", ".esm", ".esl"}


def _modops():
    import modops
    return modops


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate Synthesis JSON key: {key}")
        result[key] = value
    return result


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs)


def _path(ctx, value):
    if not isinstance(value, str) or not value:
        raise ValueError("Synthesis requires an explicit file/directory path")
    path = Path(value)
    return path if path.is_absolute() else ctx.catalogue.parent / path


def _hash(path, expected):
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"missing SHA256 pin: {path}")
    actual = _modops().sha256(path)
    if actual != expected:
        raise ValueError(f"Synthesis SHA256 mismatch: {path}")
    return actual


def _relative(name):
    if (not isinstance(name, str) or not name or "\\" in name or ":" in name
            or PurePosixPath(name).is_absolute()
            or any(part in ("", ".", "..") for part in name.split("/"))):
        raise ValueError(f"unsafe Synthesis manifest path: {name}")
    return name


def _name(value):
    _relative(value)
    if "/" in value or value.rstrip(" .") != value:
        raise ValueError("Synthesis names must be plain filenames")
    return _modops().simple_name(value)


def _paths(root, *, exclude=()):
    if not root.is_dir() or root.is_symlink() or root.is_junction():
        raise ValueError(f"Synthesis requires an ordinary directory: {root}")
    files, seen = {}, set()
    def fail(exc):
        raise exc
    for folder, dirs, names in os.walk(root, onerror=fail, followlinks=False):
        for name in dirs + names:
            path = Path(folder) / name
            if path.is_symlink() or path.is_junction():
                raise ValueError(f"linked Synthesis input/output: {path}")
        for name in names:
            path = Path(folder) / name
            relative = path.relative_to(root).as_posix()
            if relative in exclude:
                continue
            key = relative.casefold()
            if key in seen:
                raise ValueError("case-colliding Synthesis files")
            seen.add(key)
            files[relative] = path
    return dict(sorted(files.items()))


def _tree(root, *, exclude=()):
    return {name: _modops().sha256(path) for name, path in _paths(root, exclude=exclude).items()}


def _bundle(ctx, spec, *, cli=False):
    manifest_path = _path(ctx, spec["manifest"])
    _hash(manifest_path, spec["sha256"])
    manifest = _json(manifest_path)
    if (manifest.get("schema") != "modops.synthesis-bundle.v1"
            or manifest.get("self_contained") is not True
            or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", manifest.get("repo", ""))
            or not re.fullmatch(r"[0-9a-f]{40}", manifest.get("commit", ""))):
        raise ValueError("Synthesis requires a commit-pinned self-contained bundle manifest")
    if cli and (manifest["repo"] != "Mutagen-Modding/Synthesis"
                or manifest["commit"] != SOURCE_COMMIT or manifest.get("sdk") != "10.0.403"):
        raise ValueError("unqualified Synthesis CLI source/SDK pin")
    locks = manifest.get("dependency_locks")
    if not isinstance(locks, dict) or not locks or any(
            not re.fullmatch(r"[0-9a-f]{64}", str(v)) for v in locks.values()):
        raise ValueError("Synthesis bundle requires frozen build dependency lock hashes")
    root = _path(ctx, spec["root"])
    expected = manifest.get("files")
    if not isinstance(expected, dict) or not expected:
        raise ValueError("Synthesis bundle has no complete file manifest")
    for name in expected:
        _relative(name)
    if _tree(root) != expected:
        raise ValueError("Synthesis bundle files differ from their pinned manifest")
    entry = _relative(manifest["entrypoint"])
    if entry not in expected or Path(entry).suffix.casefold() != ".exe":
        raise ValueError("Synthesis bundle entrypoint must be a pinned executable")
    return root / entry, manifest




def _pipeline(ctx, config):
    path = _path(ctx, config["pipeline"])
    pipeline_hash = _hash(path, config["pipeline_sha256"])
    pipeline = _json(path)
    profiles = pipeline.get("Profiles", [])
    if pipeline.get("Version") != 2 or not isinstance(profiles, list) or len(profiles) != 1:
        raise ValueError("locked Synthesis requires exactly one V2 profile")
    profile = profiles[0]
    identifier = config["profile_identifier"]
    if not identifier or identifier not in (profile.get("ID"), profile.get("Nickname")):
        raise ValueError("Synthesis profile identifier does not match pinned pipeline")
    _name(profile["Nickname"])
    if profile.get("$type", PROFILE_TYPE) != PROFILE_TYPE or "$type" in pipeline:
        raise ValueError("unqualified Synthesis pipeline/profile type")
    if (profile.get("TargetRelease") != "SkyrimSE"
            or profile.get("UpdateLoadOrderAfterRun") is not False
            or profile.get("SplitIfMaxMastersExceeded") is not False
            or profile.get("IgnoreMissingMods") is not False
            or profile.get("FormIdPersistence") != "Text"):
        raise ValueError("Synthesis requires SkyrimSE, text persistence, no missing mods, splitting or load-order mutation")
    for library in ("Mutagen", "Synthesis"):
        version = profile.get(library + "ManualVersion", "")
        if (profile.get(library + "Versioning") != "Manual"
                or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", version)):
            raise ValueError("Synthesis pipeline version selection must be exact/manual")
    if (profile.get("ConsiderPrereleaseNugets", False)
            or profile.get("LockToCurrentVersioning") is not True
            or pipeline.get("DotNetPathOverride")):
        raise ValueError("Synthesis runtime version/SDK overrides are not allowed")
    if (profile.get("TargetLanguage") != "English"
            or profile.get("UseUtf8ForEmbeddedStrings") is not True):
        raise ValueError("Synthesis requires English and UTF-8 embedded strings")
    if profile.get("MasterStyle") != "Full" or profile.get("MasterStyleFallbackEnabled", False) is not False:
        raise ValueError("Synthesis requires explicit Full master style without fallback")
    pins = config.get("patchers", {})
    declared, active = {}, []
    groups = profile.get("Groups", [])
    if not isinstance(groups, list) or not groups:
        raise ValueError("Synthesis pipeline has no groups")
    for group in groups:
        _name(group["Name"])
        if "$type" in group or type(group.get("On")) is not bool:
            raise ValueError("invalid Synthesis group policy")
        for patcher in group.get("Patchers", []):
            # Upstream PrepForRun prepares disabled patchers too. Reject all
            # source/Git kinds, not merely the enabled ones.
            if (patcher.get("$type") != CLI_TYPE or set(patcher) - {
                    "$type", "On", "Nickname", "PathToExecutable"}
                    or type(patcher.get("On")) is not bool):
                raise ValueError("only pinned prebuilt CliPatcherSettings are allowed, even when disabled")
            nickname = _name(patcher["Nickname"])
            if nickname.casefold() in {n.casefold() for n in declared} or nickname not in pins:
                raise ValueError("duplicate or unpinned Synthesis patcher")
            pin = pins[nickname]
            exe, manifest = _bundle(ctx, pin["bundle"])
            if not Path(patcher["PathToExecutable"]).is_absolute() or Path(patcher["PathToExecutable"]).resolve() != exe.resolve():
                raise ValueError("Synthesis patcher executable differs from pinned bundle")
            settings_root = _path(ctx, pin["settings_root"])
            settings_files = pin["settings_files"]
            for name in settings_files:
                _relative(name)
            if not settings_files or _tree(settings_root) != settings_files:
                raise ValueError("Synthesis patcher settings/recipe files differ from pins")
            declared[nickname] = {"manifest": manifest, "settings": settings_files,
                                  "settings_root": str(settings_root)}
            if group["On"] and patcher["On"]:
                active.append(nickname)
    if set(declared) != set(pins) or not active:
        raise ValueError("Synthesis needs an explicit nonempty set of pinned active patchers")
    return pipeline, profile, {"pipeline_sha256": pipeline_hash, "patchers": declared}


def _archive_identity(path):
    """Identify archive contents using change metadata, including NTFS ChangeTime."""
    if os.name != "nt":
        stat = path.stat()
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    import ctypes
    import msvcrt
    from ctypes import wintypes

    class FileBasicInfo(ctypes.Structure):
        _fields_ = [("CreationTime", ctypes.c_longlong),
                    ("LastAccessTime", ctypes.c_longlong),
                    ("LastWriteTime", ctypes.c_longlong),
                    ("ChangeTime", ctypes.c_longlong),
                    ("FileAttributes", wintypes.DWORD)]

    get_info = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
    get_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    get_info.restype = wintypes.BOOL
    with path.open("rb") as stream:
        stat = os.fstat(stream.fileno())
        info = FileBasicInfo()
        if not get_info(msvcrt.get_osfhandle(stream.fileno()), 0,
                        ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not info.ChangeTime:
            raise OSError("Synthesis archive change time is unavailable")
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns,
                stat.st_ctime_ns, info.ChangeTime)


def _inputs(ctx, output_name, outputs, archive_cache=None):
    if ctx.game is None:
        raise ValueError("Synthesis requires game Data")
    mods = [n for n in ordered_mods(ctx.profile_dir) if n.casefold() != output_name.casefold()]
    roots = [("<game>", ctx.game / "Data")]
    roots += [(n, ctx.mo2 / "mods" / n) for n in mods]
    roots.append(("<overwrite>", ctx.mo2 / "overwrite"))
    winners = {}
    for owner, root in roots:
        if not root.is_dir():
            if owner == "<overwrite>":
                continue
            raise ValueError(f"missing Synthesis input provider: {root}")
        # Plugin records, BSA-contained strings and loose localized strings.
        for path in root.iterdir():
            if path.is_file() and path.suffix.casefold() in PLUGIN_SUFFIXES | {".bsa"}:
                winners[path.name.casefold()] = (owner, path)
        strings = root / "Strings"
        if strings.is_dir():
            for relative, path in _paths(strings).items():
                winners["strings/" + relative.casefold()] = (owner, path)
    if any(name.casefold() in winners for name in outputs):
        raise ValueError("Synthesis output plugin is supplied by another mod/Data/overwrite")
    file = ctx.profile_dir / "plugins.txt"
    listed = [line[1:].strip() for line in file.read_text(encoding="utf-8-sig").splitlines()
              if line.startswith("*") and line[1:].strip()]
    if len({n.casefold() for n in listed}) != len(listed):
        raise ValueError("duplicate active Synthesis input plugin")
    implicit = list(_modops().BASE_MASTERS)
    ccc = ctx.game / "Skyrim.ccc"
    if ccc.is_file():
        implicit += [line.strip() for line in ccc.read_text(encoding="utf-8-sig").splitlines()
                     if line.strip() and not line.lstrip().startswith("#")]
    excluded = {name.casefold() for name in outputs}
    order, seen = [], set()
    for name in [n for n in implicit if n.casefold() in winners] + listed:
        _name(name)
        key = name.casefold()
        if key in seen or key in excluded:
            continue
        if key not in winners:
            raise ValueError(f"missing active Synthesis input: {name}")
        owner, path = winners[key]
        with path.open("rb") as stream:
            header = read_tes4(stream, path.stat().st_size)
        if any(m.casefold() not in seen for m in header["masters"]):
            raise ValueError(f"missing or misordered Synthesis master: {name}")
        seen.add(key)
        order.append(path.name)
    if not order:
        raise ValueError("Synthesis input load order is empty")
    def file_hash(path):
        if path.suffix.casefold() != ".bsa":
            return _modops().sha256(path)
        cache = _ARCHIVE_CACHE if archive_cache is None else archive_cache
        key = _archive_identity(path)
        resolved = str(path.resolve())
        cached = cache.get(resolved)
        if cached is not None and cached[0] == key:
            return cached[1]
        digest = _modops().sha256(path)
        if _archive_identity(path) != key:
            raise ValueError("Synthesis archive changed while hashing")
        cache[resolved] = (key, digest)
        return digest
    files = {name: {"provider": owner, "sha256": file_hash(path)}
             for name, (owner, path) in sorted(winners.items())
             if path.suffix.casefold() not in PLUGIN_SUFFIXES or name in seen}
    from modops_shared import generator_modlist_sha256
    modlist = ctx.profile_dir / "modlist.txt"
    return {"profile": ctx.profile, "game": str(ctx.game.resolve()),
            "modlist_sha256": generator_modlist_sha256(modlist, output_name),
            "load_order": order, "files": files}


def _outputs(root, expected, inputs, max_masters):
    files = _tree(root, exclude=(RECEIPT,))
    found = [name for name in files if Path(name).suffix.casefold() in PLUGIN_SUFFIXES]
    if set(found) != set(expected):
        raise ValueError("Synthesis output plugin set differs from the pinned contract")
    available = {name.casefold() for name in inputs["load_order"]}
    for name in expected:
        path = root / name
        with path.open("rb") as stream:
            size = path.stat().st_size
            header = read_tes4(stream, size)
            if header["flags"] & 0x200 or Path(name).suffix.casefold() == ".esl":
                raise ValueError("Synthesis Full master style produced a light plugin")
            if header["version"] is None or header["records"] is None:
                raise ValueError(f"Synthesis output lacks a valid TES4 HEDR: {name}")
            masters = header["masters"]
            if len(masters) > max_masters or any(m.casefold() not in available for m in masters):
                raise ValueError(f"Synthesis output has unexpected/excess masters: {name}")
            for _ in iter_records(stream, size, header["start"]):
                pass
        available.add(name.casefold())
    return files


def _idle(ctx):
    from modops_worldqa import mo2_running
    if mo2_running() or _modops().skyrim_running():
        raise ValueError("close MO2 and Skyrim before locked Synthesis execution/publication")


_SHIM = '''import subprocess
import sys
log, status, program = sys.argv[1:4]
try:
    with open(log, "wb") as out:
        code = subprocess.run([program] + sys.argv[4:], stdin=subprocess.DEVNULL,
                              stdout=out, stderr=subprocess.STDOUT).returncode
except OSError as error:
    with open(log, "ab") as out:
        out.write(("shim could not start the program: %s\\n" % error).encode("utf-8", "replace"))
    code = 127
with open(status, "w", encoding="ascii") as out:
    out.write(str(code))
'''



def _windows_descendant_handles(root_pid):
    """Pin waitable child handles before a taskkill /T can reap the parent."""
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for name in ("Process32FirstW", "Process32NextW"):
        getattr(kernel, name).argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
        getattr(kernel, name).restype = wintypes.BOOL
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateProcess.restype = wintypes.BOOL

    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    parents = {}
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            ok = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(snapshot)

    owned = {root_pid}
    for _ in range(len(parents)):
        expanded = owned | {pid for pid, parent in parents.items() if parent in owned}
        if expanded == owned:
            break
        owned = expanded
    handles = []
    try:
        for pid in owned - {root_pid}:
            handle = kernel.OpenProcess(0x00100001, False, pid)  # SYNCHRONIZE | TERMINATE
            if handle:
                handles.append(handle)
            elif ctypes.get_last_error() != 87:  # Already exited
                raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        for handle in handles:
            kernel.CloseHandle(handle)
        raise
    return kernel, handles


def _stop_windows_tree(proc):
    """Do not return while an owned descendant can still hold synthesis.log."""
    import ctypes
    try:
        kernel, children = _windows_descendant_handles(proc.pid)
    except BaseException:
        if proc.poll() is None:
            terminate_tree(proc.pid, runner=subprocess.run, timeout=20)
            proc.wait(timeout=30)
        raise
    try:
        if proc.poll() is None:
            try:
                terminate_tree(proc.pid, runner=subprocess.run, timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                pass  # Individually terminate and join the captured children below.
        for child in children:
            state = kernel.WaitForSingleObject(child, 0)
            if state == 0x102:  # WAIT_TIMEOUT
                if not kernel.TerminateProcess(child, 1):
                    error = ctypes.get_last_error()  # Before any other WinAPI call.
                    # taskkill may already be terminating this child (ERROR_ACCESS_DENIED).
                    # The bounded final wait below must still prove it has exited.
                    if error != 5:
                        raise ctypes.WinError(error)
            elif state != 0:  # WAIT_OBJECT_0
                raise RuntimeError("cannot inspect timed-out Synthesis child")
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=30)
        deadline = time.monotonic() + 30
        for child in children:
            remaining = max(0, int((deadline - time.monotonic()) * 1000))
            if kernel.WaitForSingleObject(child, remaining) != 0:
                raise RuntimeError("timed-out Synthesis descendant did not exit")
    finally:
        for child in children:
            kernel.CloseHandle(child)

def _execute(ctx, exe, args, env, timeout, log):
    # Place the script/status in the private run directory, not in the snapshot.
    with tempfile.TemporaryDirectory(prefix="synthesis-shim-", dir=ctx.mo2 / "modops") as temp:
        shim, status = Path(temp) / "shim.py", Path(temp) / "exit"
        shim.write_text(_SHIM, encoding="utf-8", newline="\n")
        arguments = [str(shim), str(log), str(status), str(exe), *args]
        command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run",
                   "--arguments", subprocess.list2cmdline(arguments), sys.executable]
        options = {} if os.name == "nt" else {"start_new_session": True}
        require_desktop_lease("synthesis_mo2_launch")
        proc = subprocess.Popen(command, cwd=ctx.mo2, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
        try:
            code = proc.wait(timeout=timeout)
        except BaseException:
            if os.name == "nt":
                _stop_windows_tree(proc)
            elif proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=30)
            raise
        require_desktop_lease("synthesis_mo2_complete")
        if code:
            raise ValueError(f"MO2 exited {code}; previous output retained")
        try:
            child_code = int(status.read_text(encoding="ascii").strip())
        except (OSError, ValueError) as exc:
            raise ValueError("Synthesis exit marker missing or invalid; previous output retained") from exc
        if child_code:
            raise ValueError(f"Synthesis exited {child_code}; previous output retained")


def _process_start(pid):
    """Return an OS process birth identity, None only when the PID is gone."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
                                           ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME),
                                           ctypes.POINTER(wintypes.FILETIME))
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            if ctypes.get_last_error() == 87:
                return None
            raise OSError(ctypes.get_last_error(), "cannot inspect lock owner")
        try:
            exit_code = wintypes.DWORD()
            created, exited, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                raise ctypes.WinError(ctypes.get_last_error())
            if exit_code.value != 259:
                return None
            if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                          ctypes.byref(kernel_time), ctypes.byref(user_time)):
                raise ctypes.WinError(ctypes.get_last_error())
            return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
        finally:
            kernel.CloseHandle(handle)
    try:
        data = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        raise ValueError("cannot inspect lock owner's process start time")
    return data[data.rfind(")") + 2:].split()[19]


@contextlib.contextmanager
def _lock_guard(work):
    # This stable guard is never unlinked: deleting an advisory-lock inode would
    # let another process lock a different inode while we still hold the old one.
    with (work / (LOCK_NAME + ".guard")).open("a+b") as guard:
        if os.name == "nt":
            import msvcrt
            guard.seek(0, 2)
            if guard.tell() == 0:
                guard.write(b"\0")
                guard.flush()
            guard.seek(0)
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(guard.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                guard.seek(0)
                msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(guard.fileno(), fcntl.LOCK_UN)


def _acquire_lock(work):
    lock = work / LOCK_NAME
    owner = {"pid": os.getpid(), "start": _process_start(os.getpid()),
             "timestamp": time.time(), "token": uuid.uuid4().hex}
    if owner["start"] is None:
        raise ValueError("cannot determine Synthesis lock owner")
    with _lock_guard(work):
        if lock.exists():
            try:
                previous = _json(lock)
                pid, start = previous["pid"], previous["start"]
                if type(pid) is not int or pid <= 0 or not isinstance(start, str) or not start:
                    raise ValueError("invalid owner")
                actual = _process_start(pid)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise ValueError("cannot safely inspect Synthesis generation lock") from exc
            if actual == start:
                raise ValueError(f"Synthesis generation already owned by PID {pid}")
            lock.unlink()
        with lock.open("x", encoding="utf-8", newline="\n") as stream:
            try:
                json.dump(owner, stream)
            except BaseException:
                stream.close()
                lock.unlink(missing_ok=True)
                raise
    return owner


def _release_lock(work, owner):
    with _lock_guard(work):
        lock = work / LOCK_NAME
        try:
            current = _json(lock)
        except (OSError, ValueError):
            return
        if current == owner:
            lock.unlink()


def run_synthesis(ctx, config):
    """Run a fully pinned executable-only pipeline, preserving prior output on failure."""
    if not isinstance(config, dict) or not config.get("enabled", False):
        return {"status": "NOT_CONFIGURED"}
    output_name = _name(config.get("output_mod", "Synthesis Output"))
    expected = config["outputs"]
    if (not isinstance(expected, list) or not expected or len(set(n.casefold() for n in expected)) != len(expected)
            or any(_name(n) != n or Path(n).suffix.casefold() not in PLUGIN_SUFFIXES for n in expected)):
        raise ValueError("Synthesis requires explicit unique output plugin names")
    max_masters = config["max_masters"]
    timeout = config.get("timeout_seconds", 1200)
    if type(max_masters) is not int or not 0 <= max_masters <= 253 or timeout <= 0:
        raise ValueError("invalid Synthesis master limit or timeout")
    exe, tool = _bundle(ctx, config["cli"], cli=True)
    pipeline, profile, pins = _pipeline(ctx, config)
    inputs = _inputs(ctx, output_name, expected)
    identity = {"schema": "modops.synthesis-inputs.v1", "config": config,
                "tool": tool, "pipeline": pins, "inputs": inputs}
    fingerprint = _digest(identity)
    target = ctx.mo2 / "mods" / output_name
    old = None
    if target.exists() and any(target.iterdir()):
        old = _json(target / RECEIPT)
        if old.get("schema") != "modops.synthesis-receipt.v1" or _tree(target, exclude=(RECEIPT,)) != old.get("files"):
            raise ValueError("existing Synthesis output/state is not receipt-verified; preserve it for recovery")
        if old.get("input_fingerprint") == fingerprint:
            _outputs(target, expected, inputs, max_masters)
            return {"status": "CURRENT", "output_mod": output_name, "plugins": expected,
                    "receipt": str(target / RECEIPT), "release": "0.36.6"}
    _idle(ctx)
    work = ctx.mo2 / "modops"
    work.mkdir(parents=True, exist_ok=True)
    owner = _acquire_lock(work)
    try:
        with inherited_temp_dir(work, "synthesis-") as run:
            staged = run / "output"
            staged.mkdir()
            snapshot = _modops().snapshot(ctx, mods=[output_name])
            persistence = staged / PERSISTENCE
            if old and (target / PERSISTENCE).is_dir():
                shutil.copytree(target / PERSISTENCE, persistence)
            persistence.mkdir(exist_ok=True)
            extra = run / "ExtraData"
            for nickname, pin in pins["patchers"].items():
                shutil.copytree(Path(pin["settings_root"]), extra / profile["Nickname"] / nickname)
            materialized = copy.deepcopy(pipeline)
            materialized["WorkingDirectory"] = str(run / "work")
            materialized["BlockBuildingWithinMo2"] = True
            materialized["Profiles"][0]["DataPathOverride"] = str(ctx.game / "Data")
            materialized_path = run / "PipelineSettings.json"
            _modops().write_json(materialized_path, materialized)
            order = run / "plugins.txt"
            _modops().write_text(order, "".join("*" + name + "\n" for name in inputs["load_order"]))
            # All patchers are prebuilt. No restore/build/git command is available
            # through this pipeline; this config also clears accidental NuGet feeds.
            _modops().write_text(run / "NuGet.Config", '<configuration><packageSources><clear /></packageSources></configuration>\n')
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("DOTNET_", "NUGET_"))}
            for key, relative in {"DOTNET_CLI_HOME": "home", "NUGET_PACKAGES": "packages",
                                  "NUGET_HTTP_CACHE_PATH": "http-cache", "TEMP": "temp", "TMP": "temp"}.items():
                folder = run / relative
                folder.mkdir(exist_ok=True)
                env[key] = str(folder)
            env.update(DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
                       DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="true", DOTNET_MULTILEVEL_LOOKUP="0")
            args = ["run-pipeline", "--OutputDirectory", str(staged), "--PipelineSettingsPath", str(materialized_path),
                    "--ProfileIdentifier", config["profile_identifier"], "--DataFolderPath", str(ctx.game / "Data"),
                    "--LoadOrderFilePath", str(order), "--ExtraDataFolder", str(extra),
                    "--PersistencePath", str(persistence), "--PersistenceMode", "Text", "--BlockBuildingWithinMo2"]
            _execute(ctx, exe, args, env, timeout, Path(snapshot) / "synthesis.log")
            files = _outputs(staged, expected, inputs, max_masters)
            for nickname, pin in pins["patchers"].items():
                if _tree(extra / profile["Nickname"] / nickname) != pin["settings"]:
                    raise ValueError("Synthesis consumed settings were modified or generated implicitly")
            if (_inputs(ctx, output_name, expected) != inputs or _pipeline(ctx, config)[2] != pins
                    or _bundle(ctx, config["cli"], cli=True)[1] != tool):
                raise ValueError("Synthesis input/tool/pipeline changed during execution; old output retained")
            _idle(ctx)
            if old is not None:
                if (_json(target / RECEIPT) != old
                        or _tree(target, exclude=(RECEIPT,)) != old["files"]):
                    raise ValueError("accepted Synthesis output changed concurrently")
            elif target.exists() and any(target.iterdir()):
                raise ValueError("Synthesis output was created concurrently")
            _modops().write_json(staged / RECEIPT, {"schema": "modops.synthesis-receipt.v1",
                "input_fingerprint": fingerprint, "config_sha256": _digest(config),
                "identity": identity, "files": files,
                "plugins": expected, "snapshot": str(snapshot)})
            previous = run / "previous"
            moved = False
            try:
                if target.exists():
                    target.rename(previous)
                    moved = True
                staged.rename(target)
            except BaseException:
                if moved:
                    previous.rename(target)
                raise
            return {"status": "GENERATED", "output_mod": output_name, "plugins": expected,
                    "receipt": str(target / RECEIPT), "snapshot": str(snapshot), "release": "0.36.6"}
    finally:
        _release_lock(work, owner)
