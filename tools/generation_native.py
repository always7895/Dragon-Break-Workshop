"""Internal bounded host for Generation-Native.ps1; not a public generation command.

generation_execution is the scoped coordinator: it admits recipe/tool/input
bytes, creates a separate owned run, snapshots protected namespaces and journals
an execution intent. Lexical inputs remain incomplete for game/runtime purposes. This layer bounds the wrapper (including its platform compiler)
and preserves raw results; it neither grants that admission nor installs outputs.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import threading
import time

WRAPPER = "scripts/development/Generation-Native.ps1"
WRAPPER_SIZE = 14059
WRAPPER_SHA256 = "48901ca5d29e63d553e5e1a5c0ad1554fef4efb50452c2f16f150a28ad371f45"
HELPER = "scripts/development/Bounded-Native.ps1"
HELPER_SIZE = 13201
HELPER_SHA256 = "98c0bf3757818324828264a275a19ff44e0a79fa49b7a04b4757e6cb1737fdab"
STDOUT_LIMIT = 16 << 20  # inner JSON may escape each log byte as six ASCII bytes
STDERR_LIMIT = 1 << 20
HOST_ALLOWANCE_SECONDS = 120
# Only already-owned handles are retained on unprovable cleanup; never adopt,
# resume or replay processes. Such a command is a hard retained failure.
_RETAINED_PINS = []
_RETAINED_JOBS = []


def fail(api, code, message):
    raise api.ModopsError("GENERATION_NATIVE_" + code, message, "ROLLBACK_FAILED")


def environment(api, run: Path, engine_host=False):
    """Fresh host environment; no inherited credentials, module paths or hooks."""
    if os.name != "nt":
        fail(api, "PLATFORM", "the native generation transport requires Windows")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_system = k32.GetSystemDirectoryW
    get_system.argtypes = [ctypes.c_wchar_p, ctypes.c_uint]
    get_system.restype = ctypes.c_uint
    buffer = ctypes.create_unicode_buffer(32768)
    length = get_system(buffer, len(buffer))
    if not 0 < length < len(buffer):
        fail(api, "SYSTEM_DIRECTORY", "Windows did not supply a bounded system directory")
    system = Path(buffer.value)
    windows = system.parent
    paths = {
        "TEMP": "temp", "TMP": "temp", "LOCALAPPDATA": "home/local",
        "APPDATA": "home/roaming", "USERPROFILE": "home", "HOME": "home",
        "DOTNET_CLI_HOME": "home", "XDG_CACHE_HOME": "home/local",
        "DOTNET_BUNDLE_EXTRACT_BASE_DIR": "bundle",
    }
    env = {
        "SystemRoot": str(windows), "windir": str(windows), "SystemDrive": windows.drive,
        "OS": "Windows_NT", "PROCESSOR_ARCHITECTURE": "AMD64",
        "PATH": str(system) + ";" + str(windows),
        "DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    }
    env.update({key: str(run.joinpath(*rel.split("/"))) for key, rel in paths.items()})
    if engine_host:
        env.update({"DOTNET_MULTILEVEL_LOOKUP": "0", "DOTNET_ROLL_FORWARD": "Disable", "DOTNET_EnableDiagnostics": "0"})
    return system / "WindowsPowerShell/v1.0/powershell.exe", env


@contextmanager
def locked_inputs(api, entries, *, lease=None):
    """Pin producer/request bytes and hold Windows deny-write/delete handles.

    No locks or directories are created. Caller-owned paths must already have
    passed ancestry/root protection checks; tm_plain_file repeats plain-file
    checks. The child rehashes request/helper/entry executable independently.
    """
    if os.name != "nt":
        fail(api, "PLATFORM", "the native generation transport requires Windows")
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = k32.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = k32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # Keep the inherited SMALL control-file bound. Deployment pinning has its
    # own separately charged streaming path; it does not loosen this API.
    entries = list(entries)
    if any(type(size) is not int or not 0 <= size <= 32768 for _, size, _ in entries):
        fail(api, "INPUT", "transport input size is outside its fixed bound")
    with pinned_files(api, entries, [], [2 * sum(row[1] for row in entries)], 32768, lease=lease):
        yield


@contextmanager
def pinned_files(api, entries, directories, budget, file_max, *, lease=None):
    """Hash THROUGH held handles, not an unlocked pathname; keep ancestry pinned.

    Directories deny deletion/rename (not child creation); files deny write and
    deletion. This is producer integrity, not an ACL or malicious-code sandbox.
    The self-contained pre-entry loader closure still requires registered review.
    """
    if os.name != "nt":
        fail(api, "PLATFORM", "Windows lifetime pins required")
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    class Info(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("created", wintypes.FILETIME), ("accessed", wintypes.FILETIME),
                    ("written", wintypes.FILETIME), ("volume", wintypes.DWORD), ("size_hi", wintypes.DWORD),
                    ("size_lo", wintypes.DWORD), ("links", wintypes.DWORD), ("index_hi", wintypes.DWORD), ("index_lo", wintypes.DWORD)]
    create, close, info = k32.CreateFileW, k32.CloseHandle, k32.GetFileInformationByHandle
    create.argtypes, create.restype = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE], wintypes.HANDLE
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    info.argtypes, info.restype = [wintypes.HANDLE, ctypes.POINTER(Info)], wintypes.BOOL
    final = k32.GetFinalPathNameByHandleW
    final.argtypes, final.restype = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD], wintypes.DWORD
    read_file, seek = k32.ReadFile, k32.SetFilePointerEx
    read_file.argtypes, read_file.restype = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p], wintypes.BOOL
    seek.argtypes, seek.restype = [wintypes.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD], wintypes.BOOL
    entries = list(entries)
    if (len(entries) > 4100 or sum(row[1] for row in entries) > (2 << 30) + (10 << 20)
            or any(type(row[1]) is not int or not 0 <= row[1] <= file_max for row in entries)):
        fail(api, "PIN_LIMIT", "streaming producer pin bounds exceeded")
    dirs = set(Path(p) for p in directories)
    for path, _, _ in entries:
        dirs.update(Path(path).parents)
    if len(dirs) > 32768:
        fail(api, "PIN_LIMIT", "producer ancestry pin bound exceeded")
    handles, file_rows, dir_rows = [], [], []
    def observe(handle, path, directory):
        facts = Info()
        if not info(handle, ctypes.byref(facts)):
            fail(api, "PIN_IDENTITY", "cannot observe held producer identity")
        name = ctypes.create_unicode_buffer(32768)
        length = final(handle, name, len(name), 0)
        if not 0 < length < len(name) or name.value.removeprefix("\\\\?\\").casefold() != str(Path(path).absolute()).casefold():
            fail(api, "PIN_PATH", "held producer handle has a different canonical pathname")
        if facts.attributes & 0x400 or bool(facts.attributes & 0x10) != directory or (not directory and facts.links != 1):
            fail(api, "PIN_KIND", "held producer is linked, reparse or of another kind")
        return (facts.volume, facts.index_hi, facts.index_lo, facts.attributes, facts.links,
                facts.size_hi << 32 | facts.size_lo, facts.written.dwHighDateTime, facts.written.dwLowDateTime)
    def verify(handle, path, size, sha, expected):
        if observe(handle, path, False) != expected or expected[5] != size or budget[0] < size:
            fail(api, "PIN_DRIFT_OR_BUDGET", "producer identity, size or shared hash allowance differs")
        budget[0] -= size
        if not seek(handle, 0, None, 0):
            fail(api, "PIN_READ", "cannot rewind held producer")
        hashed, left = hashlib.sha256(), size
        buffer = ctypes.create_string_buffer(1 << 20)
        end = time.monotonic() + api.GX_VERIFY_DEADLINE_S
        while left:
            api.tm_deadline_check(end)
            got = wintypes.DWORD()
            if not read_file(handle, buffer, min(left, len(buffer)), ctypes.byref(got), None) or not got.value:
                fail(api, "PIN_READ", "held producer read failed")
            hashed.update(buffer.raw[:got.value])
            left -= got.value
        if hashed.hexdigest() != sha or observe(handle, path, False) != expected:
            fail(api, "PIN_DRIFT", "held producer bytes changed")
    try:
        for path in sorted(dirs, key=lambda p: (len(p.parts), str(p).casefold())):
            api.tm_plain_chain(path)
            handle = create(str(path), 0x80, 3, None, 3, 0x02200000, None)
            if handle in (None, ctypes.c_void_p(-1).value):
                fail(api, "PIN_DIRECTORY", "producer ancestry cannot be held against rename/deletion")
            handles.append(handle)
            dir_rows.append((handle, path, observe(handle, path, True)))
        for path, size, sha in entries:
            handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
            if handle in (None, ctypes.c_void_p(-1).value):
                fail(api, "PIN_FILE", "producer cannot be held against write/deletion")
            handles.append(handle)
            expected = observe(handle, path, False)
            verify(handle, path, size, sha, expected)
            file_rows.append((handle, path, size, sha, expected))
        try:
            yield
        finally:
            # Unconditional post-cleanup handle reobservation BEFORE release.
            for row in file_rows:
                verify(*row)
            for handle, path, expected in dir_rows:
                now = observe(handle, path, True)
                if now[:5] != expected[:5]:
                    fail(api, "PIN_DIRECTORY_DRIFT", "producer ancestry identity changed")
    finally:
        if lease is not None and lease.get("release_allowed") is not True:
            # Do NOT unlock a pathname while owned descendants may still load it.
            # Keep these handles for the remaining coordinator lifetime; process
            # shutdown/kill-on-close behavior still needs runtime qualification.
            _RETAINED_PINS.append(handles)
            fail(api, "PIN_LIFETIME_UNPROVEN", "owned cleanup is unproven; attempt and producer handles retained")
        close_failed = False
        for handle in reversed(handles):
            if not close(handle):
                close_failed = True
        if close_failed:
            fail(api, "PIN_CLOSE", "producer pin release could not be accounted")


@contextmanager
def producer_pins(api, toolkit, paths, request_path, request_bytes, host):
    contracts = api.toolkit_sibling("generation_host")
    contracts.recheck(api, host)
    sha = hashlib.sha256(request_bytes).hexdigest()
    inputs = [(toolkit / WRAPPER, WRAPPER_SIZE, WRAPPER_SHA256), (toolkit / HELPER, HELPER_SIZE, HELPER_SHA256),
              (request_path, len(request_bytes), sha)]
    request = contracts.decode(api, request_bytes)
    entries = [(paths["host_deployment"].joinpath(*rel.split("/")), size, digest)
               for rel, (size, digest) in sorted(host["manifest"]["inventory"].items())]
    entries += [(paths["engine_request"], request["engine_request"]["bytes"], request["engine_request"]["sha256"]),
                (Path(host["admission"]), len(host["_raw"]), host["sha256"])]
    lease = {"release_allowed": True}  # no child exists yet
    with ExitStack() as stack:
        stack.enter_context(locked_inputs(api, inputs, lease=lease))
        stack.enter_context(pinned_files(api, entries, [paths["host_deployment"], paths["outcome"]], host["_budget"], contracts.FILE_MAX, lease=lease))
        yield lease


def live_usage(api, root, max_bytes, min_free_bytes, deadline):
    """Sample a native-writable tree without following links; not a disk quota.

    The caller kills the owned job on any exceeded bound. A native writer can
    overshoot between observations; this is explicitly not filesystem sandboxing.
    """
    total, entries, todo = 0, 0, [Path(root)]
    while todo:
        if time.monotonic() >= deadline:
            raise TimeoutError("native live observation deadline")
        folder = todo.pop()
        st = os.lstat(folder)
        if api._acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise ValueError("native live tree link")
        with os.scandir(folder) as scan:
            for item in scan:
                entries += 1
                if entries > 1_000_000 or time.monotonic() >= deadline:
                    raise ValueError("native live tree limit")
                try:
                    current = item.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # an owned scratch writer may remove a temporary file
                if api._acq_is_link(current):
                    raise ValueError("native live tree link")
                if stat.S_ISDIR(current.st_mode):
                    todo.append(Path(item.path))
                elif stat.S_ISREG(current.st_mode) and current.st_nlink == 1:
                    total += current.st_size
                    if total > max_bytes:
                        raise ValueError("native live byte limit")
                else:
                    raise ValueError("native live special file")
    free = shutil.disk_usage(root).free
    if free < min_free_bytes:
        raise ValueError("native free-space reserve")
    return {"entries": entries, "bytes": total, "free_bytes": free}


def capture(api, argv, cwd, env, timeout, limits):
    """Return raw bounded evidence BEFORE a caller makes success assertions.

    On interruption/overflow/timeout everything is retained by the caller. This
    function never retries, deletes outputs or converts cleanup into acceptance.
    """
    if os.name != "nt" or type(timeout) is not int or not 1 <= timeout <= 1920:
        fail(api, "LIMIT", "unsupported host or wrapper deadline")
    if (not isinstance(limits, dict) or set(limits) != {"root", "max_bytes", "min_free_bytes"}
            or type(limits["max_bytes"]) is not int or not 1 <= limits["max_bytes"] <= 128 << 30
            or type(limits["min_free_bytes"]) is not int or not 0 <= limits["min_free_bytes"] <= 1 << 40):
        fail(api, "LIMIT", "invalid live storage observation bounds")
    if any(not isinstance(arg, str) or "\x00" in arg for arg in argv):
        fail(api, "ARGV", "invalid wrapper argv")
    result = {
        "schema": "modops.generation-host-observation.v1", "argv": list(argv),
        "working_directory": str(cwd), "environment": dict(env),
        "reason": "START_FAILED", "pid": None, "exit_code": None,
        "live_limits": dict(limits), "live_usage_last": None,
        "natural_tree_exit": False, "process_tree_clean": False,
        "stdout_complete": False, "stderr_complete": False,
        "stdout": b"", "stderr": b"", "exception_type": None,
        "generation_ready": False, "runtime_ready": False, "accepted": False,
    }
    proc, job, readers = None, None, []
    overflow, io_failed = threading.Event(), threading.Event()
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    finished = {"stdout": threading.Event(), "stderr": threading.Event()}
    start = time.monotonic()

    def drain(name, stream, limit):
        try:
            while True:
                block = stream.read(65536)
                if not block:
                    finished[name].set()
                    break
                remaining = limit - len(buffers[name])
                buffers[name].extend(block[:max(0, remaining)])
                if len(block) > remaining:
                    overflow.set()
                    # Keep draining until the owned job ends; never grow buffers.
        except (OSError, ValueError):
            io_failed.set()

    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, cwd=str(cwd), env=env, close_fds=True,
                                creationflags=0x08000000 | 0x00000004)
        result["pid"] = proc.pid
        job = api.WinJob(proc)  # assign the suspended host before any compiler/child can start
        for name, limit in (("stdout", STDOUT_LIMIT), ("stderr", STDERR_LIMIT)):
            thread = threading.Thread(target=drain, args=(name, getattr(proc, name), limit), daemon=True)
            thread.start()
            readers.append(thread)
        job.resume()
        result["reason"] = "RUNNING"
        deadline = start + timeout
        next_usage = start
        while True:
            if time.monotonic() >= deadline:
                result["reason"] = "DEADLINE_EXCEEDED"
                break
            if overflow.is_set() or io_failed.is_set():
                result["reason"] = "OUTPUT_LIMIT_OR_READ_FAILURE"
                break
            if time.monotonic() >= next_usage:
                result["live_usage_last"] = live_usage(api, limits["root"], limits["max_bytes"], limits["min_free_bytes"], deadline)
                next_usage = time.monotonic() + 1.0
            code = proc.poll()
            if code is not None:
                result["exit_code"] = code
                # Observe natural descendant exit before terminating anything.
                settle = min(deadline, time.monotonic() + 0.2)
                active = job.active()
                while active > 0 and time.monotonic() < settle:
                    time.sleep(0.01)
                    active = job.active()
                result["natural_tree_exit"] = active == 0
                result["reason"] = "HOST_COMPLETE" if code == 0 and active == 0 else "HOST_FAILED"
                break
            time.sleep(0.01)
    except KeyboardInterrupt:
        result["reason"] = "HOST_CANCELLED"
        result["exception_type"] = "KeyboardInterrupt"
    except (OSError, ValueError, RuntimeError) as exc:
        result["reason"] = "HOST_EXCEPTION"
        result["exception_type"] = type(exc).__name__
    finally:
        result["operation_reason"] = result["reason"]
        if job is not None:
            try:
                result["process_tree_clean"] = job.terminate()
            except (OSError, ValueError, RuntimeError) as exc:
                result["cleanup_exception_type"] = type(exc).__name__
                result["process_tree_clean"] = False
            finally:
                if result["process_tree_clean"]:
                    job.close()
                else:
                    _RETAINED_JOBS.append(job)
        elif proc is not None:
            # Assignment failed while suspended: no descendant was allowed to
            # start, but do not assert job-accounted cleanup or transport success.
            try:
                proc.kill()
            except OSError:
                pass
        if proc is not None:
            try:
                result["exit_code"] = proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                result["process_tree_clean"] = False
        for thread in readers:
            thread.join(timeout=2)
        for name in buffers:
            done = finished[name].is_set()
            result[name + "_complete"] = done
            # A still-running reader's partial byte buffer is not a complete log.
            result[name] = bytes(buffers[name])
        if proc is not None and not any(thread.is_alive() for thread in readers):
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        if (not result["process_tree_clean"] or not all(result[name + "_complete"] for name in buffers)
                or overflow.is_set() or io_failed.is_set()):
            result["reason"] = "HOST_CLEANUP_OR_OUTPUT_UNPROVEN"
        result["elapsed_ms"] = int((time.monotonic() - start) * 1000)
    return result


def invoke(api, toolkit_root: Path, run: Path, request_path: Path, request_bytes: bytes, timeout_seconds: int,
           max_run_bytes: int, min_free_bytes: int, *, engine_host=None, producer_locked=False):
    """Private transport adapter; caller persists the returned raw evidence first.

    It intentionally does not load/admit a generation context or expose a CLI;
    generation_execution owns those checks. The committed preparation tree is
    never the writable run.
    """
    if engine_host is None or not producer_locked:
        fail(api, "AUTHORITATIVE_PRODUCER", "legacy native execution has no authoritative completion producer; lifetime-pinned original host required")
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 1800:
        fail(api, "LIMIT", "native timeout is outside the supported bound")
    if not isinstance(request_bytes, bytes) or not 2 <= len(request_bytes) <= 16384:
        fail(api, "INPUT", "invalid captured native request bytes")
    try:
        request = json.loads(request_bytes.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        fail(api, "INPUT", "native request is not bounded canonical JSON")
    contracts = api.toolkit_sibling("generation_host")
    contracts.validate_native_request(api, request, run, engine_host, timeout_seconds)
    if api.plan_json_bytes(request) != request_bytes:
        fail(api, "INPUT", "native request differs from the exact canonical invocation")
    shell, env = environment(api, run, engine_host=True)
    wrapper = toolkit_root / WRAPPER
    digest = hashlib.sha256(request_bytes).hexdigest()
    argv = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(wrapper), "-RequestPath", str(request_path), "-RequestSha256", digest]
    # The coordinator already entered producer_pins BEFORE this call and keeps
    # it entered through unconditional protection/control postflight.
    return capture(api, argv, run / "cwd", env, timeout_seconds + HOST_ALLOWANCE_SECONDS,
                   {"root": str(run), "max_bytes": max_run_bytes, "min_free_bytes": min_free_bytes})
