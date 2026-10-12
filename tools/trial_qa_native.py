"""Windows session owner for the observed-trial orchestration (``observe-trial-feedback``).

Standard library only. Importing this module performs no native call and does not touch ctypes.WinDLL; the Windows
availability check and the kernel32 binding happen on the first actual use (``NativeSession.acquire`` and later calls).
It is separate from generation_native.py and shares none of its storage or private-home policy.

Public API (the caller is tools/modops.py ``observe-trial-feedback``; every value below is JSON-safe)::

    with NativeSession(session_id) as session:        # session_id: 32 lowercase hex
        pins = session.pin_inputs(entries, per_file_limit=..., total_limit=..., deadline_seconds=...)
        outcome = session.run_producer(argv, cwd, environment_overrides=..., timeout_seconds=...,
                                       stdout_limit=..., stderr_limit=..., settle_seconds=...)
        blockers = progression_blockers(outcome)        # [] means the caller may start automatic consumption
        ... feedback / association work while the owning job handle and the pins are still held ...
        session.recheck_pins(reread=False)               # optional, before publication
    session.close_record                                 # what __exit__ actually observed (never inferred)

``NativeSession.acquire()`` creates the fixed machine-wide named Job Object with CREATE_NEW semantics: when the name
already exists or the namespace is not accessible it raises ``TrialQaNativeError`` (codes JOB_EXISTS, JOB_NAMESPACE,
JOB_CREATE, JOB_LIMITS, JOB_INNER, PLATFORM, SESSION_ID); it never adopts, reuses or terminates a foreign job. The job has
KILL_ON_JOB_CLOSE and no breakaway right. The owning handle is kept until ``close()``/``__exit__``; while it exists, the
name makes any other owner of this new path refuse. Nothing claims that the name persists through the asynchronous
termination that follows the last handle close, and it does not exclude a legacy or manual launcher or any process that
never entered the job: a new session still relies on the existing already-running refusals of the producer, and no
earlier intent is replayed. The name is coordination and membership evidence only, not authentication. Natural job
accounting says only that no process remains IN THIS JOB.

Nested inner job (S5a-JOB). MO2 2.5.2 starts every program through ``spawn()`` in src/spawn.cpp, whose line 457 is
``const DWORD flags = CREATE_BREAKAWAY_FROM_JOB;``. In a job without the breakaway right that start fails with error 5
(ERROR_ACCESS_DENIED) and MO2 shows "Cannot launch program". So ``acquire()`` also creates an unnamed inner job J2 whose only
limit is JOB_OBJECT_LIMIT_BREAKAWAY_OK (0x800), nested under the named job J1 (J1 is assigned first, so J2 nests under it),
and ``run_producer`` places the producer root in both. A program that MO2 creates with CREATE_BREAKAWAY_FROM_JOB leaves J2
only and stays in J1 (proved by tests/test_modops_native_session.py): J1 stays the single kill, accounting and
membership authority, and its KILL_ON_JOB_CLOSE ends every process, MO2's children included. J2 has no
KILL_ON_JOB_CLOSE and decides nothing; its handle is closed after the pins and just before J1's.
What the right enables: every start that goes through MO2's ``spawn()`` can break away from J2, not only the executable
launch; that includes ``startSteam``. In the autopilot runtime stage the existing gates stay: its DG4/R8 gate that Steam must be
running before the launch, F3 RUNTIME_STEAM_IN_JOB for a Steam process in the job, and rule P13 of the dedicated instance, which
refuses a stored Steam answer in ``[DialogChoices]``. On the ``observe-trial-feedback`` path, which has none of those gates, a
stored or clicked "Start Steam" starts Steam inside J1; the session then ends it with the job, and the run ends
TRIALFEEDBACK_NATIVE_INCOMPLETE (follow-up F-s5a-otf-steam).
One level only: a process that has left J2 is only in J1, which has no breakaway right, so a further
CREATE_BREAKAWAY_FROM_JOB in that chain fails with error 5 and surfaces as a start failure, never as an escape. MO2's
administrator restart (``helper::adminLaunch``) is not a ``spawn()`` path and is not shown to stay in J1.

The outcome records argv, the working directory and the caller-supplied ``environment_overrides`` verbatim, never the
inherited environment. Overrides must therefore be nonsecret (names that look like credentials are refused), and argv
must carry no secret.

Validation and precondition problems raise ``TrialQaNativeError``. Native run problems never raise: they come back in the
outcome, which the caller must persist before it makes any progression assertion.

Outcome of ``run_producer`` (schema ``modops.trial-qa-native-outcome.v1``)::

    schema, contract{job_name, version, session_id, environment{3 vars}}, argv[], working_directory,
    environment_overrides{name: value|None}, limits{timeout_seconds, stdout_bytes, stderr_bytes, settle_seconds},
    reason, started, assigned, resumed, interrupted, timed_out,
    root_pid, root_creation_filetime, root_exited, root_exited_naturally, root_exit_code (unsigned),
    root_exit_code_signed, stdout_b64/stderr_b64, stdout_bytes/stderr_bytes, stdout_sha256/stderr_sha256,
    stdout_complete/stderr_complete, stdout_truncated/stderr_truncated, read_errors[],
    natural{observed, state, active_processes, total_processes, job_empty},      # before any forced termination
    forced_termination{called, reason, method, api_ok, win32_error, accounting_after, job_empty_after, waited_ms},
    cleanup_unproven, errors[], elapsed_ms, progression{allowed, blockers[]},
    accepted/runtime_ready/qualified/authorizes_cleanup (all False)

``reason`` is one of COMPLETED, START_FAILED, ASSIGN_FAILED, RESUME_FAILED, DEADLINE_EXCEEDED, SETTLE_TIMEOUT,
OUTPUT_LIMIT, READ_FAILURE, WAIT_FAILED, ACCOUNTING_FAILURE, CANCELLED (KeyboardInterrupt) and NATIVE_EXCEPTION.
``timeout_seconds`` bounds the natural wait; a forced termination may add up to FORCED_CLEANUP_SECONDS +
FORCED_DRAIN_SECONDS. Each session launches at most once; a second ``run_producer`` raises ALREADY_LAUNCHED.

Producer environment contract (inherited; the session injects exactly these three, overriding any inherited value, and
rejects them in ``environment_overrides``)::

    MODOPS_TRIAL_QA_JOB          = Global\\SkyrimModOps-TrialQaObservation-v1   (JOB_NAME)
    MODOPS_TRIAL_QA_JOB_VERSION  = 1                                            (CONTRACT_VERSION)
    MODOPS_TRIAL_QA_SESSION      = <the 32 hex session id>

Handle inheritance is explicit: the child receives only a NUL stdin and the two pipe write ends
(PROC_THREAD_ATTRIBUTE_HANDLE_LIST). The job handle and every pinned file handle are non-inheritable.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import os
import re
import subprocess
import time

SCHEMA = "modops.trial-qa-native-outcome.v1"
JOB_NAME = "Global\\SkyrimModOps-TrialQaObservation-v1"
CONTRACT_VERSION = "1"
ENV_JOB = "MODOPS_TRIAL_QA_JOB"
ENV_VERSION = "MODOPS_TRIAL_QA_JOB_VERSION"
ENV_SESSION = "MODOPS_TRIAL_QA_SESSION"
CONTRACT_ENV_NAMES = (ENV_JOB, ENV_VERSION, ENV_SESSION)

DEFAULT_STREAM_LIMIT = 1 << 20
MAX_STREAM_LIMIT = 16 << 20
MAX_TIMEOUT_SECONDS = 14400
DEFAULT_SETTLE_SECONDS = 15
MAX_SETTLE_SECONDS = 120
FORCED_CLEANUP_SECONDS = 5.0
FORCED_DRAIN_SECONDS = 2.0
PIPE_BUFFER = 65536
MAX_PINS = 4
HARD_PIN_FILE_LIMIT = 64 << 20
HARD_PIN_TOTAL_LIMIT = 128 << 20
MAX_PIN_DEADLINE_SECONDS = 300
MAX_COMMAND_LINE = 30000
MAX_ENVIRONMENT_BLOCK = 32000

_SESSION_RE = re.compile(r"[0-9a-f]{32}\Z")
_DRIVE_PATH_RE = re.compile(r"[A-Za-z]:\\")
_BAD_COMPONENT_RE = re.compile(r'[\x00-\x1f<>:"/|?*]')
_RESERVED_RE = re.compile(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?\Z")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_SECRET_NAME_RE = re.compile(r"(?i)token|secret|passw|credential|api[_-]?key|auth|cookie|private|(?<![a-z])pat(?![a-z])")
_NOT_PLAIN_ATTRIBUTES = 0x10 | 0x40 | 0x400 | 0x1000 | 0x40000 | 0x400000  # dir, device, reparse, offline, recall


class TrialQaNativeError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


_WIN = None


def _win():
    """Bind kernel32 once, on first use; refuses off Windows."""
    global _WIN
    if _WIN is not None:
        return _WIN
    if os.name != "nt":
        raise TrialQaNativeError("PLATFORM", "the trial QA native session owner requires Windows")
    from ctypes import wintypes
    from types import SimpleNamespace

    DWORD, BOOL, HANDLE, LPCWSTR, LPWSTR, UINT = (wintypes.DWORD, wintypes.BOOL, wintypes.HANDLE, wintypes.LPCWSTR,
                                                  wintypes.LPWSTR, wintypes.UINT)
    void_p = ctypes.c_void_p
    PDWORD = ctypes.POINTER(DWORD)

    class FILETIME(ctypes.Structure):
        _fields_ = [("low", DWORD), ("high", DWORD)]

    class BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", DWORD), ("SchedulingClass", DWORD)]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in
                    ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                     "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class EXT_LIMIT(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class ACCOUNTING(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                    ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                    ("TotalPageFaultCount", DWORD), ("TotalProcesses", DWORD),
                    ("ActiveProcesses", DWORD), ("TotalTerminatedProcesses", DWORD)]

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("nLength", DWORD), ("lpSecurityDescriptor", void_p), ("bInheritHandle", BOOL)]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [("cb", DWORD), ("lpReserved", LPWSTR), ("lpDesktop", LPWSTR), ("lpTitle", LPWSTR),
                    ("dwX", DWORD), ("dwY", DWORD), ("dwXSize", DWORD), ("dwYSize", DWORD),
                    ("dwXCountChars", DWORD), ("dwYCountChars", DWORD), ("dwFillAttribute", DWORD),
                    ("dwFlags", DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                    ("lpReserved2", void_p), ("hStdInput", HANDLE), ("hStdOutput", HANDLE), ("hStdError", HANDLE)]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", DWORD), ("dwThreadId", DWORD)]

    class FILE_INFO(ctypes.Structure):  # BY_HANDLE_FILE_INFORMATION
        _fields_ = [("dwFileAttributes", DWORD), ("ftCreationTime", FILETIME), ("ftLastAccessTime", FILETIME),
                    ("ftLastWriteTime", FILETIME), ("dwVolumeSerialNumber", DWORD), ("nFileSizeHigh", DWORD),
                    ("nFileSizeLow", DWORD), ("nNumberOfLinks", DWORD), ("nFileIndexHigh", DWORD),
                    ("nFileIndexLow", DWORD)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)

    def bind(name, restype, *argtypes):
        function = getattr(k, name)
        function.restype = restype
        function.argtypes = list(argtypes)
        return function

    _WIN = SimpleNamespace(
        FILETIME=FILETIME, EXT_LIMIT=EXT_LIMIT, ACCOUNTING=ACCOUNTING, SECURITY_ATTRIBUTES=SECURITY_ATTRIBUTES,
        STARTUPINFOEXW=STARTUPINFOEXW, PROCESS_INFORMATION=PROCESS_INFORMATION, FILE_INFO=FILE_INFO,
        DWORD=DWORD, HANDLE=HANDLE, BOOL=BOOL, INVALID=ctypes.c_void_p(-1).value,
        CreateJobObjectW=bind("CreateJobObjectW", HANDLE, void_p, LPCWSTR),
        SetInformationJobObject=bind("SetInformationJobObject", BOOL, HANDLE, ctypes.c_int, void_p, DWORD),
        QueryInformationJobObject=bind("QueryInformationJobObject", BOOL, HANDLE, ctypes.c_int, void_p, DWORD, void_p),
        AssignProcessToJobObject=bind("AssignProcessToJobObject", BOOL, HANDLE, HANDLE),
        IsProcessInJob=bind("IsProcessInJob", BOOL, HANDLE, HANDLE, ctypes.POINTER(BOOL)),
        TerminateJobObject=bind("TerminateJobObject", BOOL, HANDLE, UINT),
        TerminateProcess=bind("TerminateProcess", BOOL, HANDLE, UINT),
        CloseHandle=bind("CloseHandle", BOOL, HANDLE),
        ResumeThread=bind("ResumeThread", DWORD, HANDLE),
        WaitForSingleObject=bind("WaitForSingleObject", DWORD, HANDLE, DWORD),
        GetExitCodeProcess=bind("GetExitCodeProcess", BOOL, HANDLE, PDWORD),
        GetProcessTimes=bind("GetProcessTimes", BOOL, HANDLE, void_p, void_p, void_p, void_p),
        CreatePipe=bind("CreatePipe", BOOL, ctypes.POINTER(HANDLE), ctypes.POINTER(HANDLE), void_p, DWORD),
        SetHandleInformation=bind("SetHandleInformation", BOOL, HANDLE, DWORD, DWORD),
        PeekNamedPipe=bind("PeekNamedPipe", BOOL, HANDLE, void_p, DWORD, PDWORD, PDWORD, PDWORD),
        ReadFile=bind("ReadFile", BOOL, HANDLE, void_p, DWORD, PDWORD, void_p),
        CreateFileW=bind("CreateFileW", HANDLE, LPCWSTR, DWORD, DWORD, void_p, DWORD, DWORD, HANDLE),
        GetFileInformationByHandle=bind("GetFileInformationByHandle", BOOL, HANDLE, void_p),
        SetFilePointerEx=bind("SetFilePointerEx", BOOL, HANDLE, ctypes.c_int64, void_p, DWORD),
        GetFinalPathNameByHandleW=bind("GetFinalPathNameByHandleW", DWORD, HANDLE, LPWSTR, DWORD, DWORD),
        GetFileType=bind("GetFileType", DWORD, HANDLE),
        GetDriveTypeW=bind("GetDriveTypeW", UINT, LPCWSTR),
        InitializeProcThreadAttributeList=bind("InitializeProcThreadAttributeList", BOOL, void_p, DWORD, DWORD,
                                               ctypes.POINTER(ctypes.c_size_t)),
        UpdateProcThreadAttribute=bind("UpdateProcThreadAttribute", BOOL, void_p, DWORD, ctypes.c_size_t, void_p,
                                       ctypes.c_size_t, void_p, void_p),
        DeleteProcThreadAttributeList=bind("DeleteProcThreadAttributeList", None, void_p),
        CreateProcessW=bind("CreateProcessW", BOOL, LPCWSTR, LPWSTR, void_p, void_p, BOOL, DWORD, void_p, LPCWSTR,
                            void_p, void_p),
    )
    return _WIN


def _last_error() -> int:
    return ctypes.get_last_error()


def _close_handle(w, handle) -> bool:
    if handle in (None, 0, w.INVALID):
        return True
    return bool(w.CloseHandle(handle))


def _filetime(value) -> int:
    return (int(value.high) << 32) | int(value.low)


def contract_environment(session_id: str) -> dict:
    """The exact inherited ownership contract for one orchestrated producer."""
    if not isinstance(session_id, str) or not _SESSION_RE.match(session_id):
        raise TrialQaNativeError("SESSION_ID", "the session id must be 32 lowercase hexadecimal characters")
    return {ENV_JOB: JOB_NAME, ENV_VERSION: CONTRACT_VERSION, ENV_SESSION: session_id}


def decode_text(outcome: dict, stream: str):
    """Strict UTF-8 decode of a captured stream; None when it is not valid UTF-8 (never replaced)."""
    if stream not in ("stdout", "stderr"):
        raise ValueError("stream must be stdout or stderr")
    try:
        return base64.b64decode(outcome[stream + "_b64"], validate=True).decode("utf-8")
    except (KeyError, ValueError, UnicodeError):
        return None


def progression_blockers(outcome) -> list:
    """Why the caller must NOT start automatic consumption; an empty list allows it.

    A nonzero producer exit code is not a blocker. Unproved ownership, forced termination, an incomplete or truncated
    capture, a timeout or any native error is.
    """
    if not isinstance(outcome, dict) or outcome.get("schema") != SCHEMA:
        return ["OUTCOME_SCHEMA"]
    natural = outcome.get("natural") or {}
    forced = outcome.get("forced_termination") or {}
    blockers = []
    if outcome.get("reason") != "COMPLETED":
        blockers.append("REASON_" + str(outcome.get("reason")))
    for key in ("started", "assigned", "resumed"):
        if outcome.get(key) is not True:
            blockers.append("NOT_" + key.upper())
    if outcome.get("root_exited") is not True or outcome.get("root_exited_naturally") is not True \
            or outcome.get("root_exit_code") is None:
        blockers.append("ROOT_NOT_NATURALLY_EXITED")
    if natural.get("job_empty") is not True:
        blockers.append("JOB_TREE_NOT_NATURALLY_EMPTY")
    if forced.get("called"):
        blockers.append("FORCED_TERMINATION")
    for name in ("stdout", "stderr"):
        if outcome.get(name + "_complete") is not True:
            blockers.append(name.upper() + "_INCOMPLETE")
        if outcome.get(name + "_truncated"):
            blockers.append(name.upper() + "_TRUNCATED")
    if outcome.get("timed_out"):
        blockers.append("TIMED_OUT")
    if outcome.get("interrupted"):
        blockers.append("INTERRUPTED")
    if outcome.get("read_errors"):
        blockers.append("READ_ERROR")
    if outcome.get("errors"):
        blockers.append("NATIVE_ERRORS")
    if outcome.get("cleanup_unproven"):
        blockers.append("CLEANUP_UNPROVEN")
    return blockers


def _environment_block(overrides, session_id):
    env = {key.upper(): value for key, value in os.environ.items()}
    recorded = {}
    if overrides is not None:
        if not isinstance(overrides, dict):
            raise TrialQaNativeError("ENVIRONMENT", "environment overrides must be a dict")
        seen = set()
        for name, value in overrides.items():
            if not isinstance(name, str) or not name or "=" in name or "\x00" in name:
                raise TrialQaNativeError("ENVIRONMENT", "invalid environment variable name")
            key = name.upper()
            if key in CONTRACT_ENV_NAMES:
                raise TrialQaNativeError("ENVIRONMENT", "the ownership contract variables are set by the session")
            if _SECRET_NAME_RE.search(name):
                raise TrialQaNativeError("ENVIRONMENT", "an override whose name looks like a credential is refused (it would be recorded)")
            if key in seen:
                raise TrialQaNativeError("ENVIRONMENT", "an environment variable is overridden twice")
            seen.add(key)
            if value is None:
                env.pop(key, None)
            elif isinstance(value, str) and "\x00" not in value:
                env[key] = value
            else:
                raise TrialQaNativeError("ENVIRONMENT", "an environment value must be a string without NUL, or None")
            recorded[name] = value
    contract = contract_environment(session_id)
    env.update(contract)
    block = "".join(f"{key}={value}\x00" for key, value in sorted(env.items()))
    if len(block) > MAX_ENVIRONMENT_BLOCK:
        raise TrialQaNativeError("ENVIRONMENT", "the environment block is too large")
    return (ctypes.c_wchar * (len(block) + 1))(*block), contract, recorded


def _plain_local_path(path, what):
    if not isinstance(path, str) or len(path) > 240 or not _DRIVE_PATH_RE.match(path):
        raise TrialQaNativeError("PIN_PATH", f"{what} is not an absolute local drive path")
    for part in path[3:].split("\\"):
        if (not part or part in (".", "..") or part != part.strip() or part.endswith(".")
                or _BAD_COMPONENT_RE.search(part) or _RESERVED_RE.match(part) or re.search(r"~[0-9]", part)):
            raise TrialQaNativeError("PIN_PATH", f"{what} has an ambiguous path component: {part!r}")


class _Stream:
    def __init__(self, name, handle, limit):
        self.name, self.handle, self.limit = name, handle, limit
        self.buf = bytearray()
        self.eof = False
        self.truncated = False
        self.error = None

    @property
    def done(self):
        return self.eof or self.truncated or self.error is not None


class _Abort(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


class NativeSession:
    """Owns the named job, the pinned input handles and at most one producer launch."""

    def __init__(self, session_id: str):
        contract_environment(session_id)  # validates the id
        self.session_id = session_id
        self.acquire_record = None
        self.close_record = None
        self.reread_bytes = 0
        self._job = None
        self._inner_job = None
        self._pins = []
        self._launched = False
        self._root_cleanup_errors = []

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    # ---- job ownership -------------------------------------------------------------------------------------------
    def acquire(self):
        w = _win()
        if self._job is not None or self.close_record is not None:
            raise TrialQaNativeError("SESSION_STATE", "this session was already acquired or closed")
        ctypes.set_last_error(0)
        handle = w.CreateJobObjectW(None, JOB_NAME)
        error = _last_error()
        if not handle:
            code = "JOB_NAMESPACE" if error == 5 else "JOB_CREATE"
            raise TrialQaNativeError(code, f"the named job could not be created (win32 error {error}); refused")
        if error == 183:  # ERROR_ALREADY_EXISTS: somebody else's job; nothing is configured through this handle
            _close_handle(w, handle)
            raise TrialQaNativeError("JOB_EXISTS", "the orchestration job already exists; refused, not adopted")
        limits = w.EXT_LIMIT()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE only: no breakaway right
        if not w.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = _last_error()
            _close_handle(w, handle)
            raise TrialQaNativeError("JOB_LIMITS", f"the job limits could not be set (win32 error {error})")
        # S5a-JOB: the unnamed inner job J2 (BREAKAWAY_OK only, no kill-on-close), created and limited in locals; the session keeps neither job until both exist.
        inner = None
        try:
            ctypes.set_last_error(0)
            inner = w.CreateJobObjectW(None, None)
            if not inner:
                raise TrialQaNativeError("JOB_INNER", f"the inner job could not be created (win32 error {_last_error()})")
            inner_limits = w.EXT_LIMIT()
            inner_limits.BasicLimitInformation.LimitFlags = 0x800  # JOB_OBJECT_LIMIT_BREAKAWAY_OK only: J1 alone decides termination
            if not w.SetInformationJobObject(inner, 9, ctypes.byref(inner_limits), ctypes.sizeof(inner_limits)):
                raise TrialQaNativeError("JOB_INNER", f"the inner job limits could not be set (win32 error {_last_error()})")
        except BaseException:
            if inner:
                _close_handle(w, inner)
            _close_handle(w, handle)
            raise
        self._job = handle
        self._inner_job = inner
        self.acquire_record = {"job_name": JOB_NAME, "created_new": True, "kill_on_close": True, "breakaway": False}

    def job_accounting(self) -> dict:
        """Kernel accounting of the owned job: EMPTY, ACTIVE or QUERY_FAILED (never guessed)."""
        return self._accounting(self._job)

    def inner_job_accounting(self) -> dict:
        """The same accounting for the inner job J2 (used only to prove the producer root's placement)."""
        return self._accounting(self._inner_job)

    def _accounting(self, handle) -> dict:
        if handle is None:
            return {"state": "NO_JOB", "active_processes": None, "total_processes": None,
                    "terminated_processes": None, "win32_error": None}
        w = _win()
        info = w.ACCOUNTING()
        if not w.QueryInformationJobObject(handle, 1, ctypes.byref(info), ctypes.sizeof(info), None):
            return {"state": "QUERY_FAILED", "active_processes": None, "total_processes": None,
                    "terminated_processes": None, "win32_error": _last_error()}
        return {"state": "EMPTY" if info.ActiveProcesses == 0 else "ACTIVE",
                "active_processes": int(info.ActiveProcesses), "total_processes": int(info.TotalProcesses),
                "terminated_processes": int(info.TotalTerminatedProcesses), "win32_error": None}

    def terminate_owned(self, reason: str = "CALLER_REQUEST", pump=None) -> dict:
        """Terminate ONLY the owned job and report the accounting that followed (bounded)."""
        w = _win()
        record = {"called": True, "reason": reason, "method": "TerminateJobObject", "api_ok": None,
                  "win32_error": None, "accounting_after": "NOT_OBSERVED", "job_empty_after": False, "waited_ms": 0}
        if self._job is None:
            record.update(called=False, api_ok=False, accounting_after="NO_JOB")
            return record
        started = time.monotonic()
        record["api_ok"] = bool(w.TerminateJobObject(self._job, 1))
        if not record["api_ok"]:
            record["win32_error"] = _last_error()
        while True:
            state = self.job_accounting()["state"]
            if state != "ACTIVE" or time.monotonic() - started >= FORCED_CLEANUP_SECONDS:
                break
            if pump is not None:
                pump()
            time.sleep(0.01)
        record["accounting_after"] = state
        record["job_empty_after"] = state == "EMPTY"
        record["waited_ms"] = int((time.monotonic() - started) * 1000)
        return record

    def close(self) -> dict:
        """Idempotent. Terminates the owned job only when accounting is not already EMPTY, verifies the accounting
        BEFORE the handle is closed, then releases the pins and the job handle. cleanup_proven requires that
        accounting AND no unproven suspended-root cleanup, never just the handle close itself."""
        if self.close_record is not None:
            return self.close_record
        record = {"job_acquired": self._job is not None, "accounting_before": None, "forced": None,
                  "cleanup_proven": None, "pins_closed": 0, "close_errors": list(self._root_cleanup_errors),
                  "job_handle_closed": None}
        try:
            if self._job is not None:
                before = self.job_accounting()
                record["accounting_before"] = before["state"]
                final = before["state"]
                if final != "EMPTY":
                    record["forced"] = self.terminate_owned("SESSION_CLOSE")
                    final = record["forced"]["accounting_after"]
                record["cleanup_proven"] = final == "EMPTY" and not self._root_cleanup_errors
        except Exception as exc:  # accounting itself failed: do not claim anything
            record["cleanup_proven"] = False
            record["close_errors"].append(f"accounting: {type(exc).__name__}: {exc}")
        finally:
            w = _WIN
            for handle in reversed(self._pins):
                if not _close_handle(w, handle["handle"]):
                    record["close_errors"].append(f"pin close failed for {handle['label']}")
                record["pins_closed"] += 1
            self._pins = []
            if self._inner_job is not None:  # J2 holds no process that J1 does not count and kills nothing; after the pins, just before J1's handle
                if not _close_handle(w, self._inner_job):
                    record["close_errors"].append("inner job handle close failed")
                self._inner_job = None
            if self._job is not None:
                record["job_handle_closed"] = _close_handle(w, self._job)
                self._job = None
            self.close_record = record
        return record

    # ---- input pinning ------------------------------------------------------------------------------------------
    def pin_inputs(self, entries, *, per_file_limit: int, total_limit: int, deadline_seconds: float) -> list:
        """Hold at most FOUR exact files (GENERIC_READ, FILE_SHARE_READ only) until the session closes.

        ``entries``: dicts with exactly label, path (absolute local drive path the CALLER already validated against its
        protected roots; never a path taken from an unvalidated document field), size (int) and sha256 (the values the
        caller captured). Each file must be plain, single-link, regular and local; its bytes are re-read from the SAME
        held handle and must equal the supplied size and SHA256. Nothing is written. ``self.reread_bytes`` (and each
        record's ``reread_bytes``) is the actual byte count the caller must charge to its own budget.
        """
        w = _win()
        if self._job is None or self.close_record is not None:
            raise TrialQaNativeError("SESSION_STATE", "the session is not open")
        if not isinstance(entries, (list, tuple)) or not entries or len(self._pins) + len(entries) > MAX_PINS:
            raise TrialQaNativeError("PIN_INPUT", f"between 1 and {MAX_PINS} files in total may be pinned")
        if (type(per_file_limit) is not int or not 1 <= per_file_limit <= HARD_PIN_FILE_LIMIT
                or type(total_limit) is not int or not 1 <= total_limit <= HARD_PIN_TOTAL_LIMIT
                or not isinstance(deadline_seconds, (int, float)) or isinstance(deadline_seconds, bool)
                or not 0 < deadline_seconds <= MAX_PIN_DEADLINE_SECONDS):
            raise TrialQaNativeError("PIN_INPUT", "pin limits are outside their fixed bounds")
        declared = 0
        for entry in entries:
            if (not isinstance(entry, dict) or set(entry) != {"label", "path", "size", "sha256"}
                    or not isinstance(entry["label"], str) or not entry["label"]
                    or type(entry["size"]) is not int or not 0 <= entry["size"] <= per_file_limit
                    or not isinstance(entry["sha256"], str) or not _SHA256_RE.match(entry["sha256"])):
                raise TrialQaNativeError("PIN_INPUT", "a pin entry is malformed or over its per-file limit")
            _plain_local_path(entry["path"], entry["label"])
            declared += entry["size"]
        if declared > total_limit:
            raise TrialQaNativeError("PIN_INPUT", "the declared pin sizes exceed the total limit")
        deadline = time.monotonic() + deadline_seconds
        opened, records = [], []
        try:
            for entry in entries:
                pin = self._open_pin(w, entry, deadline)
                opened.append(pin)
                records.append(pin["record"])
        except BaseException:
            for pin in reversed(opened):
                _close_handle(w, pin["handle"])
            raise
        self._pins.extend(opened)
        return records

    def _file_info(self, w, handle):
        info = w.FILE_INFO()
        if not w.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise TrialQaNativeError("PIN_INFO", f"file information unavailable (win32 error {_last_error()})")
        return info

    def _hash_handle(self, w, handle, expected_size, deadline, label):
        if not w.SetFilePointerEx(handle, 0, None, 0):
            raise TrialQaNativeError("PIN_READ", f"{label}: seek failed (win32 error {_last_error()})")
        digest, total = hashlib.sha256(), 0
        chunk = ctypes.create_string_buffer(1 << 20)
        read = w.DWORD(0)
        while total <= expected_size:
            if time.monotonic() >= deadline:
                raise TrialQaNativeError("PIN_DEADLINE", f"{label}: the pin deadline passed")
            want = min(len(chunk), expected_size + 1 - total)
            if not w.ReadFile(handle, chunk, want, ctypes.byref(read), None):
                raise TrialQaNativeError("PIN_READ", f"{label}: read failed (win32 error {_last_error()})")
            if read.value == 0:
                break
            digest.update(ctypes.string_at(chunk, read.value))
            total += read.value
            self.reread_bytes += read.value  # charged as it happens, also when the read later fails
        return digest.hexdigest(), total

    def _open_pin(self, w, entry, deadline):
        label, path = entry["label"], entry["path"]
        ctypes.set_last_error(0)
        # GENERIC_READ, FILE_SHARE_READ only (no write/delete sharing), OPEN_EXISTING, do not follow a reparse point.
        handle = w.CreateFileW(path, 0x80000000, 1, None, 3, 0x00200000, None)
        if handle in (None, 0, w.INVALID):
            error = _last_error()
            raise TrialQaNativeError("PIN_SHARING" if error == 32 else "PIN_OPEN",
                                     f"{label} could not be opened for a deny-write/delete hold (win32 error {error})")
        pin = {"handle": handle, "label": label, "record": {"label": label, "path": path, "reread_bytes": 0}}
        try:
            self._verify_plain(w, handle, path, label)
            info = self._file_info(w, handle)
            size = (int(info.nFileSizeHigh) << 32) | int(info.nFileSizeLow)
            if size != entry["size"]:
                raise TrialQaNativeError("PIN_DRIFT", f"{label} has {size} bytes, not the captured {entry['size']}")
            digest, total = self._hash_handle(w, handle, size, deadline, label)
            pin["record"]["reread_bytes"] = total
            if total != entry["size"] or digest != entry["sha256"]:
                raise TrialQaNativeError("PIN_DRIFT", f"{label} differs from its captured size/SHA256 on re-read")
            after = self._file_info(w, handle)
            if self._identity(info) != self._identity(after):
                raise TrialQaNativeError("PIN_DRIFT", f"{label} changed while it was re-read")
            pin["identity"] = self._identity(after)
            pin["size"], pin["sha256"] = size, digest
            pin["record"].update(size=size, sha256=digest, links=int(after.nNumberOfLinks),
                                 volume_serial=int(after.dwVolumeSerialNumber),
                                 file_index=(int(after.nFileIndexHigh) << 32) | int(after.nFileIndexLow),
                                 last_write_filetime=_filetime(after.ftLastWriteTime))
            return pin
        except BaseException:
            _close_handle(w, handle)
            raise

    @staticmethod
    def _identity(info):
        return (int(info.dwVolumeSerialNumber), (int(info.nFileIndexHigh) << 32) | int(info.nFileIndexLow),
                (int(info.nFileSizeHigh) << 32) | int(info.nFileSizeLow), _filetime(info.ftLastWriteTime),
                int(info.nNumberOfLinks), int(info.dwFileAttributes))

    def _verify_plain(self, w, handle, path, label):
        if w.GetFileType(handle) != 1:
            raise TrialQaNativeError("PIN_PLAIN", f"{label} is not a disk file")
        info = self._file_info(w, handle)
        if info.dwFileAttributes & _NOT_PLAIN_ATTRIBUTES:
            raise TrialQaNativeError("PIN_PLAIN", f"{label} is a directory, link or special file")
        if info.nNumberOfLinks != 1:
            raise TrialQaNativeError("PIN_PLAIN", f"{label} has {info.nNumberOfLinks} hard links")
        buffer = ctypes.create_unicode_buffer(32768)
        length = w.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
        if not 0 < length < len(buffer):
            raise TrialQaNativeError("PIN_PLAIN", f"{label}: the final path is unavailable")
        final = buffer.value
        if not final.startswith("\\\\?\\") or final.startswith("\\\\?\\UNC\\"):
            raise TrialQaNativeError("PIN_PLAIN", f"{label} is not on a local drive path")
        if final[4:].upper() != path.upper():  # a link anywhere in the ancestry changes the final path
            raise TrialQaNativeError("PIN_PLAIN", f"{label} resolves to another path than the one supplied")
        if w.GetDriveTypeW(path[:3]) != 3:
            raise TrialQaNativeError("PIN_PLAIN", f"{label} is not on a fixed drive")

    def recheck_pins(self, *, reread: bool = False, deadline_seconds: float = 60) -> dict:
        """Compare the held handles' identity (and, with reread=True, re-hash through them, charging reread_bytes)."""
        w = _win()
        if self._job is None or self.close_record is not None:
            raise TrialQaNativeError("SESSION_STATE", "the session is not open")
        deadline = time.monotonic() + deadline_seconds
        mismatches, added = [], 0
        for pin in self._pins:
            if self._identity(self._file_info(w, pin["handle"])) != pin["identity"]:
                mismatches.append(f"{pin['label']}: file identity changed")
            if reread:
                digest, total = self._hash_handle(w, pin["handle"], pin["size"], deadline, pin["label"])
                added += total
                if total != pin["size"] or digest != pin["sha256"]:
                    mismatches.append(f"{pin['label']}: bytes changed")
        return {"checked": len(self._pins), "mismatches": mismatches, "reread_bytes_added": added}

    # ---- producer launch ----------------------------------------------------------------------------------------
    def run_producer(self, argv, cwd, *, environment_overrides=None, timeout_seconds: int,
                     stdout_limit: int = DEFAULT_STREAM_LIMIT, stderr_limit: int = DEFAULT_STREAM_LIMIT,
                     settle_seconds: int = DEFAULT_SETTLE_SECONDS) -> dict:
        """Start argv suspended, assign it to the owned job BEFORE its first instruction, resume, drain and account.

        argv[0] must be an absolute executable path; the child gets a NUL stdin, bounded pipes and the three contract
        variables. Returns the outcome dict (see the module docstring); only validation/precondition errors raise.
        """
        w = _win()
        if self._job is None or self.close_record is not None:
            raise TrialQaNativeError("SESSION_STATE", "the session is not open")
        if self._launched:
            raise TrialQaNativeError("ALREADY_LAUNCHED", "this session already launched its one producer")
        if (not isinstance(argv, (list, tuple)) or not argv
                or any(not isinstance(arg, str) or "\x00" in arg for arg in argv)
                or not os.path.isabs(argv[0]) or argv[0].startswith("\\\\")):
            raise TrialQaNativeError("ARGV", "argv must be strings with an absolute, non-UNC executable first")
        if not isinstance(cwd, str) or "\x00" in cwd or not os.path.isabs(cwd) or not os.path.isdir(cwd):
            raise TrialQaNativeError("CWD", "the working directory must be an existing absolute folder")
        limits_ok = (type(timeout_seconds) is int and 1 <= timeout_seconds <= MAX_TIMEOUT_SECONDS
                     and type(stdout_limit) is int and 1 <= stdout_limit <= MAX_STREAM_LIMIT
                     and type(stderr_limit) is int and 1 <= stderr_limit <= MAX_STREAM_LIMIT
                     and type(settle_seconds) is int and 1 <= settle_seconds <= MAX_SETTLE_SECONDS)
        if not limits_ok:
            raise TrialQaNativeError("LIMIT", "a time or output limit is outside its fixed bound")
        command_line = subprocess.list2cmdline(list(argv))
        if len(command_line) > MAX_COMMAND_LINE:
            raise TrialQaNativeError("ARGV", "the command line is too long")
        env_block, contract, recorded = _environment_block(environment_overrides, self.session_id)
        self._launched = True  # even a failed start consumes the session's one launch
        run = _Run(self, w, list(argv), command_line, cwd, env_block, contract, recorded,
                   timeout_seconds, stdout_limit, stderr_limit, settle_seconds)
        return run.execute()


class _Run:
    def __init__(self, session, w, argv, command_line, cwd, env_block, contract, recorded,
                 timeout_seconds, stdout_limit, stderr_limit, settle_seconds):
        self.session, self.w = session, w
        self.command_line, self.cwd, self.env_block = command_line, cwd, env_block
        self.settle_seconds = settle_seconds
        self.timeout_seconds = timeout_seconds
        self.h_process = self.h_thread = self.h_stdin = None
        self.h_out_w = self.h_err_w = None
        self.streams = {}
        self.attr_buffer = None
        self.attr_ready = False
        self.handle_array = None
        self.resumed = False
        self.root_exited = False
        self.forced_done = False
        self.suspended_root_cleanup_proven = False
        self.start = time.monotonic()
        self.deadline = self.start + timeout_seconds
        self.pipe_read = {"stdout": None, "stderr": None}
        self.stream_limits = {"stdout": stdout_limit, "stderr": stderr_limit}
        self.chunk = ctypes.create_string_buffer(PIPE_BUFFER)
        self.res = {
            "schema": SCHEMA,
            "contract": {"job_name": JOB_NAME, "version": CONTRACT_VERSION, "session_id": session.session_id,
                         "environment": dict(contract)},
            "argv": list(argv), "working_directory": cwd, "environment_overrides": dict(recorded),
            "limits": {"timeout_seconds": timeout_seconds, "stdout_bytes": stdout_limit,
                       "stderr_bytes": stderr_limit, "settle_seconds": settle_seconds},
            "reason": "START_FAILED", "started": False, "assigned": False, "resumed": False,
            "interrupted": False, "timed_out": False,
            "root_pid": None, "root_creation_filetime": None, "root_exited": False, "root_exited_naturally": False,
            "root_exit_code": None, "root_exit_code_signed": None, "read_errors": [],
            "natural": {"observed": False, "state": "NOT_OBSERVED", "active_processes": None,
                        "total_processes": None, "job_empty": False},
            "forced_termination": {"called": False, "reason": None, "method": None, "api_ok": None,
                                   "win32_error": None, "accounting_after": "NOT_OBSERVED",
                                   "job_empty_after": False, "waited_ms": 0},
            "cleanup_unproven": False, "errors": [], "elapsed_ms": 0,
            "accepted": False, "runtime_ready": False, "qualified": False, "authorizes_cleanup": False,
        }

    # -- orchestration ------------------------------------------------------------------------------------------
    def execute(self):
        res = self.res
        try:
            self._start()
            self._capture()
        except _Abort as abort:
            res["reason"] = abort.reason
            res["errors"].append(str(abort))
            self._force(abort.reason)
        except KeyboardInterrupt:
            res["reason"] = "CANCELLED"
            res["interrupted"] = True
            self._force("CANCELLED")
        except Exception as exc:
            res["reason"] = "NATIVE_EXCEPTION"
            res["errors"].append(f"{type(exc).__name__}: {exc}")
            self._force("NATIVE_EXCEPTION")
        finally:
            self._cleanup()
        return self._finish()

    def _abort(self, reason, api):
        raise _Abort(reason, f"{api} failed (win32 error {_last_error()})")

    def _start(self):
        w, res = self.w, self.res
        sa = w.SECURITY_ATTRIBUTES()
        sa.nLength = ctypes.sizeof(sa)
        sa.bInheritHandle = 1
        for name in ("stdout", "stderr"):
            read, write = w.HANDLE(), w.HANDLE()
            if not w.CreatePipe(ctypes.byref(read), ctypes.byref(write), ctypes.byref(sa), PIPE_BUFFER):
                self._abort("START_FAILED", "CreatePipe")
            self.pipe_read[name] = read.value
            if name == "stdout":
                self.h_out_w = write.value
            else:
                self.h_err_w = write.value
            if not w.SetHandleInformation(read.value, 1, 0):  # the read end must NOT be inherited
                self._abort("START_FAILED", "SetHandleInformation")
        ctypes.set_last_error(0)
        nul = w.CreateFileW("NUL", 0x80000000, 3, ctypes.byref(sa), 3, 0, None)
        if nul in (None, 0, w.INVALID):
            self._abort("START_FAILED", "CreateFileW(NUL)")
        self.h_stdin = nul
        size = ctypes.c_size_t(0)
        w.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))  # expected to fail with the needed size
        if not 0 < size.value <= 65536:
            self._abort("START_FAILED", "InitializeProcThreadAttributeList(size)")
        self.attr_buffer = ctypes.create_string_buffer(size.value)
        if not w.InitializeProcThreadAttributeList(self.attr_buffer, 1, 0, ctypes.byref(size)):
            self._abort("START_FAILED", "InitializeProcThreadAttributeList")
        self.attr_ready = True
        self.handle_array = (w.HANDLE * 3)(self.h_stdin, self.h_out_w, self.h_err_w)
        if not w.UpdateProcThreadAttribute(self.attr_buffer, 0, 0x00020002, self.handle_array,
                                           ctypes.sizeof(self.handle_array), None, None):
            self._abort("START_FAILED", "UpdateProcThreadAttribute(HANDLE_LIST)")
        startup = w.STARTUPINFOEXW()
        startup.StartupInfo.cb = ctypes.sizeof(startup)
        startup.StartupInfo.dwFlags = 0x100  # STARTF_USESTDHANDLES
        startup.StartupInfo.hStdInput = self.h_stdin
        startup.StartupInfo.hStdOutput = self.h_out_w
        startup.StartupInfo.hStdError = self.h_err_w
        startup.lpAttributeList = ctypes.addressof(self.attr_buffer)
        info = w.PROCESS_INFORMATION()
        command = ctypes.create_unicode_buffer(self.command_line)
        if time.monotonic() >= self.deadline:
            raise _Abort("DEADLINE_EXCEEDED", "the deadline passed before the producer started")
        ctypes.set_last_error(0)
        # SUSPENDED | EXTENDED_STARTUPINFO_PRESENT | NO_WINDOW | UNICODE_ENVIRONMENT; never BREAKAWAY.
        ok = w.CreateProcessW(self.res["argv"][0], command, None, None, True,
                              0x4 | 0x80000 | 0x08000000 | 0x400, self.env_block, self.cwd,
                              ctypes.byref(startup), ctypes.byref(info))
        if not ok:
            self._abort("START_FAILED", "CreateProcessW")
        self.h_process, self.h_thread = info.hProcess, info.hThread
        res = self.res
        res["started"] = True
        res["root_pid"] = int(info.dwProcessId)
        created, ignored = w.FILETIME(), [w.FILETIME(), w.FILETIME(), w.FILETIME()]
        if w.GetProcessTimes(self.h_process, ctypes.byref(created), ctypes.byref(ignored[0]),
                             ctypes.byref(ignored[1]), ctypes.byref(ignored[2])):
            res["root_creation_filetime"] = _filetime(created)
        else:
            res["errors"].append(f"GetProcessTimes failed (win32 error {_last_error()})")
        # The child now owns its inherited copies; closing ours is what lets the pipes report EOF.
        for attribute in ("h_out_w", "h_err_w", "h_stdin"):
            if not _close_handle(w, getattr(self, attribute)):
                res["errors"].append(f"closing the parent's {attribute} failed")
            setattr(self, attribute, None)
        self.streams = {name: _Stream(name, self.pipe_read[name], self.stream_limits[name])
                        for name in ("stdout", "stderr")}
        if not w.AssignProcessToJobObject(self.session._job, self.h_process):
            self._abort("ASSIGN_FAILED", "AssignProcessToJobObject")
        res["assigned"] = True  # assigned to J1, as before
        accounting = self.session.job_accounting()
        if accounting["state"] != "ACTIVE" or accounting["active_processes"] != 1:
            raise _Abort("ASSIGN_FAILED", f"the job does not hold exactly the suspended root: {accounting}")
        # S5a-JOB: J1 first, so that the inner job J2 nests under it; then J2's own accounting and both memberships, all before the first instruction runs.
        if not w.AssignProcessToJobObject(self.session._inner_job, self.h_process):
            self._abort("ASSIGN_FAILED", "AssignProcessToJobObject(inner job)")
        inner = self.session.inner_job_accounting()
        if inner["state"] != "ACTIVE" or inner["active_processes"] != 1:
            raise _Abort("ASSIGN_FAILED", f"the inner job does not hold exactly the suspended root: {inner}")
        for label, job in (("job", self.session._job), ("inner job", self.session._inner_job)):
            member = w.BOOL(0)
            ctypes.set_last_error(0)
            if not w.IsProcessInJob(self.h_process, job, ctypes.byref(member)):
                self._abort("ASSIGN_FAILED", f"IsProcessInJob({label})")
            if not member.value:
                raise _Abort("ASSIGN_FAILED", f"the suspended root is not a member of the {label}")
        resumed = w.ResumeThread(self.h_thread)
        if resumed == 0xFFFFFFFF:
            self._abort("RESUME_FAILED", "ResumeThread")
        self.resumed = True  # from here on the job tree may exist
        res["resumed"] = True
        if resumed != 1:
            raise _Abort("RESUME_FAILED", f"unexpected suspend count {resumed}")

    def _pump(self, stream):
        w = self.w
        for _ in range(64):
            if stream.done:
                return
            available = w.DWORD(0)
            if not w.PeekNamedPipe(stream.handle, None, 0, None, ctypes.byref(available), None):
                error = _last_error()
                if error == 109:  # ERROR_BROKEN_PIPE: every write end is closed and the pipe is drained
                    stream.eof = True
                else:
                    stream.error = f"PeekNamedPipe win32 error {error}"
                return
            if available.value == 0:
                return
            want = min(available.value, PIPE_BUFFER, stream.limit - len(stream.buf) + 1)
            got = w.DWORD(0)
            if not w.ReadFile(stream.handle, self.chunk, want, ctypes.byref(got), None):
                error = _last_error()
                if error == 109:
                    stream.eof = True
                else:
                    stream.error = f"ReadFile win32 error {error}"
                return
            room = stream.limit - len(stream.buf)
            if got.value > room:
                stream.buf.extend(ctypes.string_at(self.chunk, room))
                stream.truncated = True
                return
            stream.buf.extend(ctypes.string_at(self.chunk, got.value))

    def _pump_all(self):
        for stream in self.streams.values():
            self._pump(stream)

    def _capture(self):
        w, res = self.w, self.res
        root_exit_at = None
        while True:
            now = time.monotonic()
            self._pump_all()
            if any(stream.truncated for stream in self.streams.values()):
                res["reason"] = "OUTPUT_LIMIT"
                return self._force("OUTPUT_LIMIT")
            if any(stream.error for stream in self.streams.values()):
                res["reason"] = "READ_FAILURE"
                return self._force("READ_FAILURE")
            if not self.root_exited:
                if now >= self.deadline:
                    res["reason"], res["timed_out"] = "DEADLINE_EXCEEDED", True
                    return self._force("DEADLINE_EXCEEDED")
                wait = w.WaitForSingleObject(self.h_process, 10)
                if wait == 0:
                    self._observe_root(natural=True)
                    root_exit_at = time.monotonic()
                elif wait != 258:
                    res["reason"] = "WAIT_FAILED"
                    res["errors"].append(f"WaitForSingleObject returned {wait} (win32 error {_last_error()})")
                    return self._force("WAIT_FAILED")
                continue
            accounting = self.session.job_accounting()
            natural = res["natural"]
            natural.update(observed=True, state=accounting["state"], active_processes=accounting["active_processes"],
                           total_processes=accounting["total_processes"])
            if accounting["state"] not in ("EMPTY", "ACTIVE"):
                res["reason"] = "ACCOUNTING_FAILURE"
                return self._force("ACCOUNTING_FAILURE")
            natural["job_empty"] = accounting["state"] == "EMPTY"
            if natural["job_empty"] and all(stream.eof for stream in self.streams.values()):
                res["reason"] = "COMPLETED"
                return None
            if now >= self.deadline:
                res["reason"], res["timed_out"] = "DEADLINE_EXCEEDED", True
                return self._force("DEADLINE_EXCEEDED")
            if now >= root_exit_at + self.settle_seconds:
                res["reason"] = "SETTLE_TIMEOUT"
                return self._force("SETTLE_TIMEOUT")
            time.sleep(0.01)

    def _observe_root(self, natural):
        w, res = self.w, self.res
        if self.h_process is None or w.WaitForSingleObject(self.h_process, 0) != 0:
            return
        code = w.DWORD(0)
        if not w.GetExitCodeProcess(self.h_process, ctypes.byref(code)):
            res["errors"].append(f"GetExitCodeProcess failed (win32 error {_last_error()})")
            return
        self.root_exited = True
        res["root_exited"] = True
        res["root_exited_naturally"] = bool(natural) and not self.forced_done
        res["root_exit_code"] = int(code.value)
        res["root_exit_code_signed"] = int(code.value) - (1 << 32) if code.value >= (1 << 31) else int(code.value)

    # -- forced termination: only the owned job (or the owned suspended root before resume) -----------------------
    def _root_cleanup_error(self, message):
        # Sticky evidence: a later EMPTY job cannot prove cleanup of an unassigned root.
        self.res["cleanup_unproven"] = True
        self.res["errors"].append(message)
        self.session._root_cleanup_errors.append(message)

    def _force(self, reason):
        if self.forced_done or self.h_process is None:
            return
        res, w = self.res, self.w
        self.forced_done = True
        if self.resumed:
            record = self.session.terminate_owned(reason, pump=self._pump_all)
            res["forced_termination"] = record
        else:
            record = {"called": True, "reason": reason, "method": "TerminateProcess(suspended root)", "api_ok": None,
                      "win32_error": None, "accounting_after": "NOT_OBSERVED", "job_empty_after": False,
                      "waited_ms": 0}
            res["forced_termination"] = record  # keep the attempted cleanup even if a later native call fails
            started = time.monotonic()
            record["api_ok"] = bool(w.TerminateProcess(self.h_process, 1))
            if not record["api_ok"]:
                record["win32_error"] = _last_error()
                self._root_cleanup_error(f"TerminateProcess(suspended root) failed (win32 error {record['win32_error']})")
            wait = w.WaitForSingleObject(self.h_process, int(FORCED_CLEANUP_SECONDS * 1000))
            if wait != 0:
                detail = f" (win32 error {_last_error()})" if wait == 0xFFFFFFFF else ""
                self._root_cleanup_error(f"suspended root termination wait returned {wait}{detail}")
            self.suspended_root_cleanup_proven = record["api_ok"] is True and wait == 0
            record["waited_ms"] = int((time.monotonic() - started) * 1000)
            state = self.session.job_accounting()["state"]
            record["accounting_after"] = state
            record["job_empty_after"] = state == "EMPTY"
        if not record["job_empty_after"]:
            res["cleanup_unproven"] = True
        self._observe_root(natural=False)
        end = time.monotonic() + FORCED_DRAIN_SECONDS
        while time.monotonic() < end and self.streams and not all(s.done for s in self.streams.values()):
            self._pump_all()
            time.sleep(0.01)

    def _cleanup(self):
        w, res = self.w, self.res
        failed = []
        if self.h_process is not None and not self.resumed:
            # Check the exact retained handle before releasing it, even if _force failed before its bounded wait.
            # This final check never clears an unsuccessful/unknown termination recorded above.
            try:
                wait = w.WaitForSingleObject(self.h_process, 0)
                if wait != 0:
                    self.suspended_root_cleanup_proven = False
                    detail = f" (win32 error {_last_error()})" if wait == 0xFFFFFFFF else ""
                    self._root_cleanup_error(f"suspended root final handle wait returned {wait}{detail}")
            except Exception as exc:
                self.suspended_root_cleanup_proven = False
                self._root_cleanup_error(f"suspended root final handle wait: {type(exc).__name__}: {exc}")
            if not self.suspended_root_cleanup_proven:
                self._root_cleanup_error(f"suspended root cleanup unproven for retained root pid {res['root_pid']}")
        for stream in self.streams.values():
            if not _close_handle(w, stream.handle):
                failed.append(f"{stream.name} read handle")
            self.pipe_read[stream.name] = None
        for name in ("stdout", "stderr"):
            if self.pipe_read[name] is not None and not _close_handle(w, self.pipe_read[name]):
                failed.append(f"{name} read handle")
        for attribute in ("h_out_w", "h_err_w", "h_stdin", "h_thread", "h_process"):
            handle = getattr(self, attribute)
            if handle is not None and not _close_handle(w, handle):
                failed.append(attribute)
            setattr(self, attribute, None)
        if self.attr_ready:
            w.DeleteProcThreadAttributeList(self.attr_buffer)
            self.attr_ready = False
        if failed:
            res["errors"].append("handle close failed: " + ", ".join(failed))

    def _finish(self):
        res = self.res
        for name in ("stdout", "stderr"):
            stream = self.streams.get(name)
            data = bytes(stream.buf) if stream else b""
            res[name + "_b64"] = base64.b64encode(data).decode("ascii")
            res[name + "_bytes"] = len(data)
            res[name + "_sha256"] = hashlib.sha256(data).hexdigest()
            res[name + "_complete"] = bool(stream and stream.eof and not stream.truncated and stream.error is None)
            res[name + "_truncated"] = bool(stream and stream.truncated)
            if stream and stream.error:
                res["read_errors"].append(f"{name}: {stream.error}")
        res["elapsed_ms"] = int((time.monotonic() - self.start) * 1000)
        blockers = progression_blockers(res)
        res["progression"] = {"allowed": not blockers, "blockers": blockers}
        return res
