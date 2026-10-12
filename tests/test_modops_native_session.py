"""S5a-4b DELIV-6: the REAL NativeSession (the named Windows job object) under the runtime stages, with a trivial PowerShell 5.1 producer against a synthetic instance.

The job's name is global to the machine. The units of the parallel runner are whole modules, so these tests share one worker and never meet another test of the
suite; nothing in this module needs `--serial-classes`. A machine that already holds the job (a real run, another checkout's test) or an account that cannot create a
Global job object skips these tests with that reason, which unittest records; any other failure to create the job is an error. Nothing here starts MO2, the game, SKSE or
Steam: the producer is a script of this test. The first test's prints three facts and asks the toolkit's own marker check; the third writes the minimal valid result of an
owner-active refusal (no game is needed), its manifest and the digest line, and exits 4, so that the whole runtime stage, the restore and the marker removal run against
the real job object. Every path is a synthetic folder.

The marker check is the real `modops.py autopilot --verify-launch-marker`, started through BOOT (the idiom of test_modops_dedicated.CHILD): the toolkit decides "checkout or
bundled installation" by the presence of `private-evidence/` in its own root, and a checkout without it (a clean CI checkout) is a bundled installation that refuses a baseline
it did not find in the known folder, so that the check ended on a line of stderr (DEDICATED_OUTPUT_UNSAFE, "a protected folder cannot be determined (the formal baseline)").
The child is therefore given the fixture's synthetic checkout-mode toolkit (`self.toolkit`) and the plan's own baseline, and never reads the machine's real baseline.

S5a-JOB (the nested inner job; PLAN-S5a-JOB tests 1 to 8): `NestedJobTests` runs the real kernel objects (a producer script starts grandchildren with and without
CREATE_BREAKAWAY_FROM_JOB inside the session's jobs J1 and J2, and a child process that owns a session is ended to prove the kernel's kill-on-close); `NestedJobUnitTests` runs the REAL
NativeSession and run_producer over a pure fake kernel32 and needs no real job. `MODOPS_REQUIRE_TRIAL_JOB=1` (read by the tests of this module only; CI never sets it) turns the skip of every test
that needs the Global job into a failure. Every process a real test starts is ended by its PID and creation time, never by image name.
"""
import base64
import ctypes
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import uuid
from collections import namedtuple
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot_runtime as rtm

ROOT = Path(__file__).resolve().parents[1]
ap = rtm.ap

# A producer in the shape of the real one for the three things the runtime stage relies on: the parameters of the plan's argv, the run folder found as the unique ancestor of
# the pinned inputs, and the marker check as a child process that must find the dedicated root in its environment (F-2b-1). It prints facts; it leaves no evidence.
# Windows PowerShell 5.1 ends a script at the first line a native command writes to stderr when that command runs under `2>&1` and ErrorActionPreference is Stop
# (NativeCommandError): the script then printed nothing at all. So the child runs under Continue, its stderr lines are told apart by their type, and both streams are printed.
PRODUCER = r'''param([string]$ProfileName, [string]$OutDir, [string]$FormalSavesBaseline, [string]$TrialReceipt, [string]$TrialAutomatedInputs,
      [int]$PreauditTimeoutSec, [int]$ObserveSec, [switch]$NoVision, [switch]$KeepLogs)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$run = $null
$dir = Split-Path -Parent $TrialAutomatedInputs
for ($i = 0; $i -lt 8 -and $dir; $i++) {
  if (Test-Path -LiteralPath (Join-Path $dir '.modops-autopilot')) { $run = $dir; break }
  $dir = Split-Path -Parent $dir
}
$json = Join-Path $OutDir 'marker-check.json'
$ErrorActionPreference = 'Continue'
$all = @(& $env:MODOPS_PYTHON -B '@BOOT@' '@REAL@' '@SENTINEL@' '@TOOLS@' $FormalSavesBaseline '@TOOLKIT@' autopilot --verify-launch-marker $run --session $env:MODOPS_TRIAL_QA_SESSION --json $json 2>&1)
$code = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
$output = @($all | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] })
$errors = @($all | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] } | ForEach-Object { $_.Exception.Message })
'root=' + $env:MODOPS_AUTOPILOT_MO2_ROOT
'session=' + $env:MODOPS_TRIAL_QA_SESSION
'job=' + $env:MODOPS_TRIAL_QA_JOB
'run=' + $run
'marker_exit=' + $code
'marker_text=' + (($output | ForEach-Object { [string]$_ }) -join ' | ')
'err=' + (($errors | ForEach-Object { [string]$_ }) -join ' | ')
'budget=' + $PreauditTimeoutSec + ',' + $ObserveSec
exit 1
'''

# The child's bootstrap (test_modops_dedicated.CHILD): the real CLI of the checkout's tools, with the toolkit root and the baseline of this test instead of the machine's. Its
# open-audit hook (F-4b-4, the same hook as CHILD) ends the child with exit 97 and leaves a sentinel file if anything opens the machine's REAL FORMAL-SAVES.json: that the child never
# reads it is then a fact the test asserts, not a property of BOOT's construction.
BOOT = r'''import os, sys
from pathlib import Path
real, sentinel, tools, baseline, toolkit = sys.argv[1:6]
real = os.path.normcase(os.path.abspath(real))

def hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)) and os.path.normcase(os.path.abspath(os.fsdecode(args[0]))) == real:
        Path(sentinel).write_text("REAL-FORMAL-BASELINE-OPENED", encoding="ascii")
        os._exit(97)
sys.addaudithook(hook)
sys.path.insert(0, tools)
import modops
modops.FORMAL_BASELINE = Path(baseline)
modops.DEDICATED_TOOLKIT_ROOT = Path(toolkit)
sys.argv = ["modops.py"] + sys.argv[6:]
modops.main()
'''

# DELIV-6: a producer that leaves the evidence of a refusal because the owner is active: result.json of the early-owner variant (the profile name is filled in by the script),
# the flat manifest that lists it, and the digest line; it exits 4 like the real script. The bytes are the fixture's own (rtm.NOT_STARTED, rtm.compact). It also rewrites the
# instance's ModOrganizer.ini by rename, so that the tree equality at the end proves a restore that applied the bundle and not an instance that never changed.
OWNER_ACTIVE_PRODUCER = r'''param([string]$ProfileName, [string]$OutDir, [string]$FormalSavesBaseline, [string]$TrialReceipt, [string]$TrialAutomatedInputs,
      [int]$PreauditTimeoutSec, [int]$ObserveSec, [switch]$NoVision, [switch]$KeepLogs)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding($false)
# what a launch does to the dedicated instance: MO2 rewrites its ini by rename, so that the restore has something real to apply
$ini = Join-Path $env:MODOPS_AUTOPILOT_MO2_ROOT 'ModOrganizer.ini'
$new = $ini + '.new'
[System.IO.File]::WriteAllBytes($new, [byte[]]([System.IO.File]::ReadAllBytes($ini) + $utf8.GetBytes("`r`n[Launched]`r`nvalue=1`r`n")))
Move-Item -LiteralPath $new -Destination $ini -Force
$sha = [System.Security.Cryptography.SHA256]::Create()
function Get-Hex([byte[]]$bytes) { -join ($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString('x2') }) }
$result = $utf8.GetBytes('@RESULT@'.Replace('@PROFILE@', $ProfileName))
[System.IO.File]::WriteAllBytes((Join-Path $OutDir 'result.json'), $result)
$session = $env:MODOPS_TRIAL_QA_SESSION
$manifest = $utf8.GetBytes('{"schema":"@SCHEMA@","session":"' + $session + '","exit":4,"files":[{"name":"result.json","bytes":' + $result.Length + ',"sha256":"' + (Get-Hex $result) + '"}],"dirs":[],"unreadable":[]}')
[System.IO.File]::WriteAllBytes((Join-Path $OutDir 'evidence-manifest.json'), $manifest)
'modops-trial-evidence-v1 session=' + $session + ' manifest_sha256=' + (Get-Hex $manifest) + ' manifest_bytes=' + $manifest.Length + ' exit=4'
exit 4
'''


class BootHookTests(unittest.TestCase):
    """F-4b-4: the open-audit hook of BOOT (the same hook as test_modops_dedicated.CHILD) really ends a child that opens the file it guards. Any existing file stands in for the
    machine's real FORMAL-SAVES.json; the child is BOOT with its last statement replaced by an open of that file."""

    def test_the_hook_ends_a_child_that_opens_the_guarded_file_and_leaves_its_sentinel(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            guarded, sentinel, baseline = ROOT / "tests" / "mo2fixture.py", folder / "SENTINEL", folder / "baseline.json"
            for opens, code, left in ((str(guarded), 97, True), (str(baseline), 0, False)):  # a file the hook does not guard is opened freely
                boot = folder / "Hook-Probe-Boot.py"
                boot.write_bytes(BOOT.replace("modops.main()", f"open({opens!r}, 'rb').read(1)").encode("utf-8"))
                baseline.write_bytes(b"{}")
                sentinel.unlink(missing_ok=True)
                done = subprocess.run([sys.executable, "-B", str(boot), str(guarded), str(sentinel), str(ROOT / "tools"), str(baseline), str(ROOT)], capture_output=True, text=True,
                                      timeout=120, env=dict(os.environ, MODOPS_NO_MODEL_CONFIG="1"))
                self.assertEqual((done.returncode, sentinel.exists()), (code, left), done.stdout + done.stderr)


def job_unavailable(case, exc):
    """The skip of every test that needs the real Global job. MODOPS_REQUIRE_TRIAL_JOB=1 (read by this module's tests only, never set in CI) turns it into a failure, so a required run proves that none skipped."""
    message = f"the real job object could not be created here ({exc.code}): {exc}"
    if os.environ.get("MODOPS_REQUIRE_TRIAL_JOB") == "1":
        case.fail("MODOPS_REQUIRE_TRIAL_JOB=1: " + message)
    case.skipTest(message)


class NativeSessionTests(rtm.RuntimeFixture):
    def setUp(self):
        super().setUp()
        if os.name != "nt":
            self.skipTest("the job object is a Windows facility")
        probe = self.real_session_class("0" * 32)
        try:
            probe.acquire()
        except self.real.TrialQaNativeError as exc:
            if exc.code not in ("JOB_NAMESPACE", "JOB_EXISTS"):  # the Global namespace is denied to this account, or another holder has the job; nothing else is a reason to skip
                raise
            job_unavailable(self, exc)
        finally:
            probe.close()
        patch = mock.patch.object(modops, "LOCAL_SETTINGS", self.root / "no-local-settings.json")  # the producer's children never read the owner's settings file
        patch.start()
        self.addCleanup(patch.stop)
        self.script = self.root / "producer" / "Trivial-Producer.ps1"
        self.script.parent.mkdir()
        boot = self.script.parent / "Marker-Check-Boot.py"
        boot.write_bytes(BOOT.encode("utf-8"))
        self.real_baseline = ROOT / "private-evidence" / "project-final" / "runtime-preflight" / "FORMAL-SAVES.json"  # the machine's own: never opened (absent in CI, where nothing could be)
        self.sentinel = self.script.parent / "REAL-BASELINE-OPENED"
        self.script.write_bytes(PRODUCER.replace("@BOOT@", str(boot)).replace("@REAL@", str(self.real_baseline)).replace("@SENTINEL@", str(self.sentinel))
                                .replace("@TOOLS@", str(ROOT / "tools")).replace("@TOOLKIT@", str(self.toolkit))
                                .replace("\n", "\r\n").encode("utf-8"))
        self.owner_script = self.root / "producer" / "Owner-Active-Producer.ps1"
        result = rtm.compact(dict(rtm.NOT_STARTED, profile="@PROFILE@", started="2026-10-10T00:00:00Z", not_started="OWNER_ACTIVE")).decode("utf-8")
        self.owner_script.write_bytes(OWNER_ACTIVE_PRODUCER.replace("@RESULT@", result).replace("@SCHEMA@", modops.QA_EVIDENCE_SCHEMA).replace("\n", "\r\n").encode("utf-8"))

    def real_native(self):
        real = self.real
        return types.SimpleNamespace(NativeSession=self.real_session_class, TrialQaNativeError=real.TrialQaNativeError, contract_environment=real.contract_environment,
                                     decode_text=real.decode_text, progression_blockers=real.progression_blockers, HARD_PIN_FILE_LIMIT=real.HARD_PIN_FILE_LIMIT,
                                     HARD_PIN_TOTAL_LIMIT=real.HARD_PIN_TOTAL_LIMIT, JOB_NAME=real.JOB_NAME)

    def launched(self):
        run = self.journal_doc()
        last = run["outcomes"][-1]
        folder = last["evidence"].rsplit("/", 1)[0]
        return run, last, folder

    def producer_detail(self, folder):
        """What the producer wrote, for the message of an assertion: its decoded stdout and stderr (bytes that are not UTF-8 replaced). It never hides the assertion it explains."""
        try:
            outcome = self.artifact(folder + "/native-outcome.json")
            out, err = (base64.b64decode(outcome[name + "_b64"]).decode("utf-8", "replace") for name in ("stdout", "stderr"))
        except Exception as exc:  # noqa: BLE001 - a diagnostic only
            return f"\n(the producer's streams could not be read: {exc!r})"
        return f"\n--- producer stdout ---\n{out}\n--- producer stderr ---\n{err}\n---"

    def test_the_real_session_runs_the_producer_inside_its_job_with_the_dedicated_root_and_a_bound_marker(self):
        result = self.pipeline(self.real_native(), producer_script=self.script)
        run, last, folder = self.launched()
        detail = self.producer_detail(folder)
        # the stub producer leaves no evidence, so the stage ends on the digest line it never wrote: a HARD_STOP that keeps the marker. The point is the native layer.
        self.assertEqual((last["stage"], last["terminal"], last["code"]), ("runtime", "HARD_STOP", "RUNTIME_EVIDENCE_UNPINNED"), detail)
        self.assertEqual((result["terminal"], result["code"]), ("HARD_STOP", "RUNTIME_EVIDENCE_UNPINNED"), detail)
        outcome = self.artifact(folder + "/native-outcome.json")
        raw, plan = self.prepared_plan()
        self.assertEqual((outcome["schema"], outcome["reason"], outcome["started"], outcome["assigned"], outcome["resumed"]), (self.real.SCHEMA, "COMPLETED", True, True, True), detail)
        self.assertEqual((outcome["root_exit_code"], outcome["timed_out"], outcome["interrupted"], outcome["cleanup_unproven"]), (1, False, False, False), detail)
        self.assertEqual((outcome["forced_termination"]["called"], outcome["natural"]["job_empty"], outcome["errors"], outcome["read_errors"]), (False, True, [], []), detail)
        self.assertEqual(outcome["progression"], {"allowed": True, "blockers": []}, "a nonzero producer exit is not a blocker; ownership and capture are proven" + detail)
        self.assertEqual(outcome["contract"]["session_id"], plan["session"], detail)
        self.assertEqual(outcome["argv"], plan["argv"], detail)
        self.assertEqual(outcome["environment_overrides"], plan["env"], detail)
        self.assertEqual(plan["env"]["MODOPS_AUTOPILOT_MO2_ROOT"], str(self.ded), "F-2b-1: the dedicated root is a producer override of the plan, not an inherited setting" + detail)
        lines = dict(line.split("=", 1) for line in base64.b64decode(outcome["stdout_b64"]).decode("utf-8", "replace").splitlines() if "=" in line)

        def fact(key):
            self.assertIn(key, lines, f"the producer printed no {key}= line" + detail)
            return lines[key]
        self.assertEqual(fact("root"), str(self.ded), "the producer's own environment names the dedicated root" + detail)
        self.assertEqual((fact("session"), fact("job")), (plan["session"], self.real.JOB_NAME), "the ownership contract of the session reached the child" + detail)
        self.assertEqual(fact("run"), str(self.run), "the run folder is the unique ancestor of the pinned inputs that holds the run marker" + detail)
        self.assertEqual((fact("marker_exit"), fact("marker_text")), ("0", "launch marker: bound"),
                         "the child found the dedicated root and the marker bound to this run and session" + detail)
        self.assertEqual(fact("err"), "", "the marker check is a read-only command that prints one line to stdout and nothing to stderr" + detail)
        self.assertFalse(self.sentinel.exists(), "F-4b-4: the child never opened the machine's real FORMAL-SAVES.json (its open-audit hook would have ended it with exit 97)" + detail)
        self.assertEqual(fact("budget"), "600,120", detail)
        check = json.loads((Path(plan["out_dir"]) / "marker-check.json").read_bytes())
        self.assertEqual((check["ok"], check["mode"], check["problem"], check["session"]), (True, "live", None, plan["session"]), detail)
        close = self.artifact(folder + "/native-close.json")
        self.assertEqual((close["job_acquired"], close["cleanup_proven"], close["job_handle_closed"], close["forced"], close["close_errors"], close["pins_closed"]),
                         (True, True, True, None, [], 3), detail)
        self.assertEqual(ap.LaunchRestore.read_marker(self.ded), ap.marker_from_plan(raw), "the unclassifiable outcome keeps the marker (ASTRA-5)" + detail)
        again = self.real_session_class("1" * 32)  # the job was released with the session: nothing of ours holds the name any more
        try:
            again.acquire()
        finally:
            self.assertTrue(again.close()["cleanup_proven"])

    def test_a_real_session_with_an_owner_active_refusal_defers_restores_and_removes_the_marker(self):
        """DELIV-6: the producer leaves valid evidence (the owner-active refusal, no game) and exits 4; the stage classifies it R7, restores the instance, removes the marker."""
        before = {}
        patch = mock.patch.object(ap.ObservedRuntime, "launch", lambda rt, prefix, _real=ap.ObservedRuntime.launch: (before.update(self.instance_tree()), _real(rt, prefix))[1])
        patch.start()
        self.addCleanup(patch.stop)
        result = self.pipeline(self.real_native(), producer_script=self.owner_script)
        run, last, folder = self.launched()
        self.assertEqual((last["stage"], last["terminal"], last["code"], last["exit"]), ("runtime", "DEFER", "RUNTIME_OWNER_ACTIVE", 4))
        # S5a-4c (ASTRA-11): the closure is restore-aware. The producer rewrote the ini by rename, the engine restored it (a new file identity and stamp, frozen in the restore
        # record), and the closure checks the live bytes, the live metadata against that record, the name sets and the normalized preimage: the recorded DEFER stands.
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("DEFER", 4, "RUNTIME_OWNER_ACTIVE"))
        self.assertEqual((result["runtime"], result["runtime_reason"]), ("DEFERRED", "OWNER_ACTIVE"))
        native = self.artifact(folder + "/native-outcome.json")
        self.assertEqual((native["reason"], native["root_exit_code"], native["progression"]), ("COMPLETED", 4, {"allowed": True, "blockers": []}))
        close = self.artifact(folder + "/native-close.json")
        self.assertEqual((close["cleanup_proven"], close["job_handle_closed"], close["forced"]), (True, True, None))
        outcome = self.artifact(last["evidence"])
        self.assertEqual((outcome["pre_restore"], outcome["marker_disposition"], outcome["alarm"], outcome["alarm_codes"]),
                         ({"table": "R", "row": "R7", "code": "RUNTIME_OWNER_ACTIVE"}, "REMOVED_AFTER_VERIFIED_RESTORE", False, []))
        self.assertEqual(len(outcome["restore_record_sha256"]), 64)
        self.assertTrue((self.run / folder / "restore-record.json").is_file())
        restored = self.artifact(folder + "/restore-record.json")["restored"]
        self.assertIn("ModOrganizer.ini", [row["path"] for row in restored], "the producer rewrote the ini by rename: the restore applied the bundle to a changed instance")
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists(), "the marker was removed after the verified restore")
        self.assertEqual(self.instance_tree(), before, "the instance is what the snapshot was, after a launch that had changed it")
        self.assertNotIn(b"[Launched]", (self.ded / "ModOrganizer.ini").read_bytes())
        self.assertEqual(ap.LaunchRestore.record_problem(self.artifact(folder + "/restore-record.json")), None)

    def test_a_job_that_somebody_else_holds_is_a_defer_before_any_marker_and_is_not_adopted(self):
        holder = self.real_session_class("2" * 32)
        holder.acquire()
        self.addCleanup(holder.close)
        result = self.pipeline(self.real_native(), producer_script=self.script)
        last = self.journal_doc()["outcomes"][-1]
        self.assertEqual((last["stage"], last["terminal"], last["code"], last["exit"]), ("runtime", "DEFER", "RUNTIME_JOB_BUSY", 4))
        self.assertEqual((result["terminal"], result["code"]), ("DEFER", "RUNTIME_JOB_BUSY"))
        self.assertFalse((self.ded / "modops" / "launch-restore-pending.json").exists())
        self.assertFalse(list((self.run).rglob("native-outcome.json")), "no producer was started")
        self.assertEqual(holder.job_accounting()["state"], "EMPTY", "the holder's job was neither adopted nor terminated")


# ---- S5a-JOB: the nested inner job -------------------------------------------------------------------------------------------------------------------------------------
# MO2 2.5.2 starts programs with CREATE_BREAKAWAY_FROM_JOB (src/spawn.cpp line 457), which fails with error 5 in a job without the breakaway right. The session therefore also creates
# an unnamed inner job J2 (BREAKAWAY_OK only) under the named job J1 and places the producer root in both. NestedJobTests runs the real kernel objects (it needs the Global job and
# skips like NativeSessionTests, or fails with MODOPS_REQUIRE_TRIAL_JOB=1); NestedJobUnitTests drives the REAL NativeSession and run_producer over a pure fake kernel32 and runs everywhere.
PYTHON = getattr(sys, "_base_executable", sys.executable)  # a venv launcher would start the real interpreter as a child of the one the job holds (as tests/test_modops_nxm_box.py)

# One script, several roles (argv[1]). Every process it starts is created with bInheritHandles=FALSE and CREATE_NO_WINDOW, and prints the PID and creation FILETIME of what it starts.
PROBE = r'''import ctypes, json, os, sys, time
from ctypes import wintypes

BREAKAWAY, SUSPENDED, NO_WINDOW = 0x01000000, 0x4, 0x08000000
H, B, D = wintypes.HANDLE, wintypes.BOOL, wintypes.DWORD
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.GetCurrentProcess.restype = H
k32.GetCurrentProcessId.restype = D
k32.OpenJobObjectW.argtypes = [D, B, wintypes.LPCWSTR]
k32.OpenJobObjectW.restype = H
k32.IsProcessInJob.argtypes = [H, H, ctypes.POINTER(B)]
k32.IsProcessInJob.restype = B
k32.QueryInformationJobObject.argtypes = [H, ctypes.c_int, ctypes.c_void_p, D, ctypes.c_void_p]
k32.QueryInformationJobObject.restype = B
k32.ResumeThread.argtypes = [H]
k32.ResumeThread.restype = D
k32.WaitForSingleObject.argtypes = [H, D]
k32.WaitForSingleObject.restype = D
k32.GetExitCodeProcess.argtypes = [H, ctypes.POINTER(D)]
k32.GetExitCodeProcess.restype = B
k32.TerminateProcess.argtypes = [H, wintypes.UINT]
k32.TerminateProcess.restype = B
k32.GetProcessTimes.argtypes = [H, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
k32.GetProcessTimes.restype = B
k32.CloseHandle.argtypes = [H]
k32.CloseHandle.restype = B


class FT(ctypes.Structure):
    _fields_ = [("lo", D), ("hi", D)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", D), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR), ("dwX", D), ("dwY", D), ("dwXSize", D),
                ("dwYSize", D), ("dwXCountChars", D), ("dwYCountChars", D), ("dwFillAttribute", D), ("dwFlags", D), ("wShowWindow", wintypes.WORD),
                ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p), ("hStdInput", H), ("hStdOutput", H), ("hStdError", H)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", H), ("hThread", H), ("dwProcessId", D), ("dwThreadId", D)]


class ACCOUNTING(ctypes.Structure):
    _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64), ("ThisPeriodTotalUserTime", ctypes.c_int64),
                ("ThisPeriodTotalKernelTime", ctypes.c_int64), ("TotalPageFaultCount", D), ("TotalProcesses", D), ("ActiveProcesses", D),
                ("TotalTerminatedProcesses", D)]


class PIDLIST(ctypes.Structure):
    _fields_ = [("NumberOfAssignedProcesses", D), ("NumberOfProcessIdsInList", D), ("ProcessIdList", ctypes.c_size_t * 64)]


k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, B, D, ctypes.c_void_p, wintypes.LPCWSTR,
                               ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)]
k32.CreateProcessW.restype = B


def create(cmdline, flags):
    si, pi = STARTUPINFOW(), PROCESS_INFORMATION()
    si.cb = ctypes.sizeof(si)
    ok = k32.CreateProcessW(None, ctypes.create_unicode_buffer(cmdline), None, None, False, flags, None, None, ctypes.byref(si), ctypes.byref(pi))
    return (pi if ok else None), (0 if ok else ctypes.get_last_error())


def created(handle):
    c, x, y, z = FT(), FT(), FT(), FT()
    if not k32.GetProcessTimes(handle, ctypes.byref(c), ctypes.byref(x), ctypes.byref(y), ctypes.byref(z)):
        raise OSError("GetProcessTimes failed: %d" % ctypes.get_last_error())
    return (c.hi << 32) | c.lo


def member(process, job):
    flag = B()
    if not k32.IsProcessInJob(process, job, ctypes.byref(flag)):
        return "error %d" % ctypes.get_last_error()
    return bool(flag.value)


def pids(job):
    lst = PIDLIST()
    if not k32.QueryInformationJobObject(job, 3, ctypes.byref(lst), ctypes.sizeof(lst), None):
        raise OSError("QueryInformationJobObject(3) failed: %d" % ctypes.get_last_error())
    return sorted(int(lst.ProcessIdList[i]) for i in range(lst.NumberOfProcessIdsInList))


def active(job):
    acc = ACCOUNTING()
    if not k32.QueryInformationJobObject(job, 1, ctypes.byref(acc), ctypes.sizeof(acc), None):
        raise OSError("QueryInformationJobObject(1) failed: %d" % ctypes.get_last_error())
    return int(acc.ActiveProcesses)


def end(info):
    k32.TerminateProcess(info.hProcess, 1)
    k32.WaitForSingleObject(info.hProcess, 5000)


def say(key, value):
    print("%s=%s" % (key, value), flush=True)


def open_job():
    # IsProcessInJob(p, NULL) answers "in any job" and a NULL-handle class-3 query reads the caller's immediate job J2: a J1 handle that is NULL must never be used.
    handle = k32.OpenJobObjectW(0x0004, False, os.environ["MODOPS_TRIAL_QA_JOB"])  # JOB_OBJECT_QUERY
    say("j1_open", bool(handle))
    if not handle:
        say("j1_open_error", ctypes.get_last_error())
        sys.exit(3)
    return handle


def grand():
    # argv: report path. A process that has already left J2 (it is only in J1) asks for breakaway once more. Exit code: the last error (5 expected), 200 when it was created;
    # then the identity (PID,FILETIME) of what it created is in the report file, written atomically before the process is ended, so that the test can end it by identity.
    pi, err = create('"%s" /c exit 0' % os.environ["COMSPEC"], BREAKAWAY | SUSPENDED | NO_WINDOW)
    if pi is None:
        sys.exit(err)
    try:
        with open(sys.argv[2] + ".tmp", "w") as fh:
            fh.write("%d,%d" % (pi.dwProcessId, created(pi.hProcess)))
        os.replace(sys.argv[2] + ".tmp", sys.argv[2])
    finally:
        end(pi)
    sys.exit(200)


def breakaway():
    j1, me = open_job(), os.getpid()
    say("producer", me)
    report = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grand-child.id")  # written by the grandchild only if its own breakaway wrongly succeeds
    pi, err = create('"%s" -I -B "%s" grand "%s"' % (sys.executable, os.path.abspath(__file__), report), BREAKAWAY | SUSPENDED | NO_WINDOW)
    say("created", pi is not None)
    say("create_error", err)
    if pi is None:
        sys.exit(2)
    resumed = False
    try:
        say("grandchild", "%d,%d" % (pi.dwProcessId, created(pi.hProcess)))
        say("grandchild_in_j1", member(pi.hProcess, j1))
        own = pids(None)  # a NULL handle names the caller's immediate job: J2
        say("j2_list_has_producer", me in own)
        say("j2_list_has_grandchild", pi.dwProcessId in own)
        for _ in range(40):  # a stable snapshot: the same list before and after the accounting read
            before = pids(j1)
            count = active(j1)
            if before == pids(j1) and count == len(before):
                break
            time.sleep(0.05)
        else:
            before, count = None, None
        say("j1_stable", before is not None)
        say("j1_list_has_producer", before is not None and me in before)
        say("j1_list_has_grandchild", before is not None and pi.dwProcessId in before)
        say("j1_active", count)
        say("j1_listed", None if before is None else len(before))
        k32.ResumeThread(pi.hThread)
        resumed = True
        say("grandchild_wait", k32.WaitForSingleObject(pi.hProcess, 60000))
        code = D()
        k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(code))
        say("breakaway_again_exit", code.value)
    finally:
        if not resumed:
            end(pi)


def plain():
    j1, me = open_job(), os.getpid()
    pi, err = create('"%s" /c exit 0' % os.environ["COMSPEC"], SUSPENDED | NO_WINDOW)  # no breakaway flag
    say("created", pi is not None)
    if pi is None:
        sys.exit(2)
    try:
        say("grandchild", "%d,%d" % (pi.dwProcessId, created(pi.hProcess)))  # before any other fact: the test ends it by this identity
        own = pids(None)
        say("plain_in_j1", member(pi.hProcess, j1))
        say("j2_list_has_producer", me in own)
        say("j2_list_has_plain", pi.dwProcessId in own)
        say("j1_list_has_plain", pi.dwProcessId in pids(j1))
    finally:
        end(pi)


def ping():
    # argv: identity file, packets. A breakaway ping that outlives this process.
    target, packets = sys.argv[2], sys.argv[3]
    pi, err = create('"%s" -n %s 127.0.0.1' % (os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), packets), BREAKAWAY | NO_WINDOW)
    say("created", pi is not None)
    say("create_error", err)
    if pi is None:
        sys.exit(2)
    identity = {"grandchild": [pi.dwProcessId, created(pi.hProcess)], "producer": [os.getpid(), created(k32.GetCurrentProcess())]}
    say("grandchild", "%d,%d" % tuple(identity["grandchild"]))
    with open(target + ".tmp", "w") as fh:
        json.dump(identity, fh)
    os.replace(target + ".tmp", target)


{"grand": grand, "breakaway": breakaway, "plain": plain, "ping": ping}[sys.argv[1]]()
'''

# The session owner of the kill-on-close test: a separate process, so that the test can end it without ending itself.
OWNER = r'''import importlib.util, os, sys
tools, python, probe, identity_file, folder, session_id = sys.argv[1:7]
spec = importlib.util.spec_from_file_location("trial_qa_native_owner", os.path.join(tools, "trial_qa_native.py"))
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
session = native.NativeSession(session_id)
session.acquire()
print("owner_pid=%d" % os.getpid(), flush=True)
outcome = session.run_producer([python, "-I", "-B", probe, "ping", identity_file, "300"], folder, timeout_seconds=native.MAX_SETTLE_SECONDS + 300,
                               settle_seconds=native.MAX_SETTLE_SECONDS)
print("owner_outcome=%s" % outcome["reason"], flush=True)
session.close()
'''

PROCESS_TERMINATE, PROCESS_QUERY_LIMITED, SYNCHRONIZE = 0x1, 0x1000, 0x100000


class Kernel:
    """The few kernel32 calls of the tests themselves (never the module under test's own binding): identity checks and identity-based cleanup. Nothing is ever ended by image name."""

    def __init__(self):
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        H, D = wintypes.HANDLE, wintypes.DWORD

        class FT(ctypes.Structure):
            _fields_ = [("lo", D), ("hi", D)]
        self.FT = FT
        k.OpenProcess.argtypes, k.OpenProcess.restype = [D, wintypes.BOOL, D], H
        k.GetProcessTimes.argtypes, k.GetProcessTimes.restype = [H, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p], wintypes.BOOL
        k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = [H, D], D
        k.TerminateProcess.argtypes, k.TerminateProcess.restype = [H, wintypes.UINT], wintypes.BOOL
        k.CloseHandle.argtypes, k.CloseHandle.restype = [H], wintypes.BOOL
        k.GetSystemTimeAsFileTime.argtypes, k.GetSystemTimeAsFileTime.restype = [ctypes.c_void_p], None
        self.k = k

    def now_filetime(self):
        ft = self.FT()
        self.k.GetSystemTimeAsFileTime(ctypes.byref(ft))
        return (ft.hi << 32) | ft.lo

    def open_identity(self, pid, filetime):
        """A handle to the process with this PID and creation FILETIME, or None when it is gone (or the PID belongs to another process now)."""
        handle = self.k.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY_LIMITED | SYNCHRONIZE, False, pid)
        if not handle:
            return None
        c, x, y, z = (self.FT() for _ in range(4))
        if not self.k.GetProcessTimes(handle, ctypes.byref(c), ctypes.byref(x), ctypes.byref(y), ctypes.byref(z)) or ((c.hi << 32) | c.lo) != filetime:
            self.k.CloseHandle(handle)
            return None
        return handle

    def alive(self, pid, filetime):
        handle = self.open_identity(pid, filetime)
        if handle is None:
            return False
        try:
            return self.k.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
        finally:
            self.k.CloseHandle(handle)

    def wait_exit(self, pid, filetime, milliseconds):
        """True when the identity has exited (or is gone) within the time."""
        handle = self.open_identity(pid, filetime)
        if handle is None:
            return True
        try:
            return self.k.WaitForSingleObject(handle, milliseconds) == 0
        finally:
            self.k.CloseHandle(handle)

    def end(self, pid, filetime):
        handle = self.open_identity(pid, filetime)
        if handle is None:
            return
        try:
            if self.k.WaitForSingleObject(handle, 0) == 258:
                self.k.TerminateProcess(handle, 1)
                self.k.WaitForSingleObject(handle, 5000)
        finally:
            self.k.CloseHandle(handle)


def parse_facts(text):
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


class NestedJobTests(unittest.TestCase):
    """S5a-JOB tests 1 to 4: the real nested jobs. Each uses the Global job, so it skips where the job cannot be created (MODOPS_REQUIRE_TRIAL_JOB=1 makes that a failure)."""

    def setUp(self):
        if os.name != "nt":
            self.skipTest("the job object is a Windows facility")
        self.real = modops.toolkit_sibling("trial_qa_native")
        probe = self.real.NativeSession("0" * 32)
        try:
            probe.acquire()
        except self.real.TrialQaNativeError as exc:
            if exc.code not in ("JOB_NAMESPACE", "JOB_EXISTS"):
                raise
            job_unavailable(self, exc)
        finally:
            probe.close()
        self.kernel = Kernel()
        self.folder = Path(tempfile.mkdtemp(prefix="nj"))
        self.addCleanup(shutil.rmtree, str(self.folder), True)
        self.probe_script = self.folder / "probe.py"
        self.probe_script.write_bytes(PROBE.encode("utf-8"))

    def own(self, pid, filetime):
        """Whatever a failing test leaves running is ended by its PID and creation time, never by name."""
        self.addCleanup(self.kernel.end, pid, filetime)

    def open_session(self):
        session = self.real.NativeSession(uuid.uuid4().hex)
        session.acquire()
        self.addCleanup(session.close)
        return session

    def run_probe(self, session, role, *args, settle=15, timeout=60):
        return session.run_producer([PYTHON, "-I", "-B", str(self.probe_script), role, *args], str(self.folder), timeout_seconds=timeout, settle_seconds=settle)

    @staticmethod
    def detail(outcome):
        try:
            out, err = (base64.b64decode(outcome[name + "_b64"]).decode("utf-8", "replace") for name in ("stdout", "stderr"))
        except Exception as exc:  # noqa: BLE001 - a diagnostic only
            return f"\n(no streams: {exc!r})"
        return f"\n--- reason {outcome.get('reason')} errors {outcome.get('errors')} ---\n--- producer stdout ---\n{out}\n--- producer stderr ---\n{err}\n---"

    def facts(self, outcome):
        text = base64.b64decode(outcome["stdout_b64"]).decode("utf-8", "replace")
        facts = parse_facts(text)
        if "grandchild" in facts:  # a producer that started something prints its identity first: it is ended by that identity whatever the test concludes
            pid, filetime = (int(part) for part in facts["grandchild"].split(","))
            self.own(pid, filetime)
        return facts

    def test_real1_a_breakaway_grandchild_stays_in_j1_and_cannot_break_away_again(self):
        """S5a-JOB test 1. The producer (in J1 and J2) starts a suspended grandchild with CREATE_BREAKAWAY_FROM_JOB: it succeeds, the grandchild is in J1, not in J2, and J1's
        process list holds both. The grandchild, now only in J1, asks for breakaway once more and gets error 5. Mutants: J2 not created, not assigned, created without 0x800, 0x800 on J1."""
        session = self.open_session()
        outcome = self.run_probe(session, "breakaway")
        detail = self.detail(outcome)
        facts = self.facts(outcome)
        report = self.folder / "grand-child.id"  # the grandchild's own breakaway succeeded: whatever it created is ended by identity, and the test fails
        if report.is_file():
            pid, filetime = (int(part) for part in report.read_text().split(","))
            self.own(pid, filetime)
        self.assertFalse(report.exists(), "a second CREATE_BREAKAWAY_FROM_JOB succeeded from a process that had left J2 (it must fail with error 5)" + detail)
        self.assertEqual(facts.get("j1_open"), "True", f"the probe opened J1 by name (j1_open_error={facts.get('j1_open_error')})" + detail)
        self.assertEqual((outcome["reason"], outcome["progression"]), ("COMPLETED", {"allowed": True, "blockers": []}), detail)
        self.assertEqual((facts.get("created"), facts.get("create_error")), ("True", "0"), "CREATE_BREAKAWAY_FROM_JOB is allowed for a member of J2" + detail)
        self.assertEqual(facts.get("producer"), str(outcome["root_pid"]), "the printed PID is the process the session placed (no launcher stands between)" + detail)
        self.assertEqual(facts.get("grandchild_in_j1"), "True", "IsProcessInJob(grandchild, J1 opened by name)" + detail)
        self.assertEqual((facts.get("j2_list_has_producer"), facts.get("j2_list_has_grandchild")), ("True", "False"),
                         "the NULL-handle class-3 list is the producer's immediate job J2: the producer is in it, the breakaway grandchild is not" + detail)
        self.assertEqual((facts.get("j1_stable"), facts.get("j1_list_has_producer"), facts.get("j1_list_has_grandchild")), ("True", "True", "True"), detail)
        # REPRO-BREAKAWAY-E: J1 may hold one more process than the two this producer created (a console host), so a lower bound and the equality of two reads of the same step
        self.assertGreaterEqual(int(facts["j1_active"]), 2, detail)
        self.assertEqual(facts["j1_active"], facts["j1_listed"], "J1's ActiveProcesses equals the length of its class-3 list read in the same step" + detail)
        self.assertEqual((facts.get("grandchild_wait"), facts.get("breakaway_again_exit")), ("0", "5"),
                         "a process that has left J2 is only in J1, which has no breakaway right: a further breakaway fails with error 5" + detail)
        command = {key: outcome[key] for key in ("argv", "working_directory", "environment_overrides", "limits")}
        blockers = modops.to_native_blockers(outcome, command, session.session_id)  # any ModopsError fails the test
        self.assertEqual(blockers, outcome["progression"]["blockers"])
        self.assertEqual(blockers, [])
        close = session.close()
        self.assertEqual((close["cleanup_proven"], close["job_handle_closed"], close["close_errors"]), (True, True, []), detail)

    def test_real2_a_breakaway_grandchild_that_outlives_the_root_is_ended_by_the_forced_termination_of_j1(self):
        """S5a-JOB test 2: the grandchild left J2 but not J1, so the settle timeout's TerminateJobObject(J1) ends it and the close proof holds."""
        session = self.open_session()
        identity = self.folder / "identity.json"
        outcome = self.run_probe(session, "ping", str(identity), "30", settle=1)
        detail = self.detail(outcome)
        facts = self.facts(outcome)
        self.assertEqual(facts.get("created"), "True", detail)
        pid, filetime = (int(part) for part in facts["grandchild"].split(","))
        forced = outcome["forced_termination"]
        self.assertEqual((outcome["reason"], forced["called"], forced["method"], forced["api_ok"], forced["job_empty_after"]),
                         ("SETTLE_TIMEOUT", True, "TerminateJobObject", True, True), detail)
        self.assertTrue(self.kernel.wait_exit(pid, filetime, 5000), "the breakaway grandchild is gone" + detail)
        self.assertEqual((outcome["cleanup_unproven"], outcome["natural"]["job_empty"]), (False, False), detail)
        close = session.close()
        self.assertEqual((close["accounting_before"], close["cleanup_proven"], close["forced"], close["close_errors"], close["job_handle_closed"]),
                         ("EMPTY", True, None, [], True), detail)

    def test_real3_the_kernel_ends_a_breakaway_grandchild_when_the_session_owner_dies(self):
        """S5a-JOB test 3: KILL_ON_JOB_CLOSE of J1 reaches a grandchild that left J2. The owner is a child process that is ended by the test; no settle timeout or deadline can end the
        grandchild first (settle 120 s, deadline 420 s, the grandchild lives about 299 s)."""
        identity, owner_info, owner_err = self.folder / "identity.json", self.folder / "owner.out", self.folder / "owner.err"
        with open(owner_info, "wb") as out, open(owner_err, "wb") as err:
            owner = subprocess.Popen([PYTHON, "-I", "-B", "-c", OWNER, str(ROOT / "tools"), PYTHON, str(self.probe_script), str(identity), str(self.folder), uuid.uuid4().hex],
                                     stdin=subprocess.DEVNULL, stdout=out, stderr=err, creationflags=0x08000000, cwd=str(self.folder))

        def end_owner():
            if owner.poll() is None:
                owner.terminate()
            owner.wait(30)
        self.addCleanup(end_owner)
        deadline = time.monotonic() + 60
        while not identity.is_file() and owner.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        note = f"\n--- owner stdout ---\n{owner_info.read_text(errors='replace')}\n--- owner stderr ---\n{owner_err.read_text(errors='replace')}\n---"
        self.assertTrue(identity.is_file(), "the producer wrote its identity file" + note)
        ids = json.loads(identity.read_bytes())
        for key in ("grandchild", "producer"):  # neither may outlive a failing test
            self.own(*ids[key])
        grandchild = tuple(ids["grandchild"])
        printed = (owner_info.read_text(errors="replace").splitlines() or [""])[0]
        self.assertEqual(printed, f"owner_pid={owner.pid}", "the owner printed the PID that the test ends" + note)
        self.assertIsNone(owner.poll(), "the owner is still running just before it is ended" + note)
        self.assertTrue(self.kernel.alive(*grandchild), "the grandchild is alive just before the owner is ended" + note)
        remaining = 299.0 - (self.kernel.now_filetime() - grandchild[1]) / 1e7  # `ping -n 300` lives about 299 s
        self.assertGreater(remaining, 10.0, "the 10 s bound is below the grandchild's remaining natural life" + note)
        started = time.monotonic()
        owner.terminate()
        owner.wait(30)
        self.assertTrue(self.kernel.wait_exit(*grandchild, 10000), "J1's kill-on-close ended the grandchild after the owner died" + note)
        self.assertLess(time.monotonic() - started, 10.0, note)

    def test_real4_a_child_without_the_breakaway_flag_is_in_j1_and_in_j2(self):
        """S5a-JOB test 4: a child that does not ask for breakaway is in both jobs, as before."""
        session = self.open_session()
        outcome = self.run_probe(session, "plain")
        detail = self.detail(outcome)
        facts = self.facts(outcome)
        self.assertEqual(facts.get("j1_open"), "True", f"the probe opened J1 by name (j1_open_error={facts.get('j1_open_error')})" + detail)
        pid, _, filetime = facts.get("grandchild", "").partition(",")
        self.assertTrue(pid.isdigit() and filetime.isdigit() and pid != str(outcome["root_pid"]), "the probe printed the identity of the child it started (ended by it on failure)" + detail)
        self.assertEqual((outcome["reason"], outcome["progression"]), ("COMPLETED", {"allowed": True, "blockers": []}), detail)
        self.assertEqual((facts.get("created"), facts.get("plain_in_j1"), facts.get("j2_list_has_producer"), facts.get("j2_list_has_plain"), facts.get("j1_list_has_plain")),
                         ("True", "True", "True", "True", "True"), detail)
        close = session.close()
        self.assertEqual((close["cleanup_proven"], close["close_errors"]), (True, []), detail)



Call = namedtuple("Call", "name role info")


class FakeKernel32:
    """A pure fake of the kernel32 namespace of trial_qa_native (no kernel object exists): it answers every call that acquire, run_producer and close make, records each with the
    role of its handle, and fails any call the plan names. The ctypes structure classes are the module's own. An unanswered call is recorded in `unanswered` and raises, a call that
    breaks a contract of the module in `problems`; run_producer turns an exception into an outcome, so every test asserts both lists empty."""
    ROOT_PID, ROOT_FILETIME = 4242, 133_000_000_000_000_000

    def __init__(self, real, **plan):
        for name in ("FILETIME", "EXT_LIMIT", "ACCOUNTING", "SECURITY_ATTRIBUTES", "STARTUPINFOEXW", "PROCESS_INFORMATION", "FILE_INFO", "DWORD", "HANDLE", "BOOL", "INVALID"):
            setattr(self, name, getattr(real, name))
        self.plan = plan  # create_j1 (exists|denied|other), limit_j1_fails, create_j2_fails, limit_j2_fails, assign_fails {role}, active {role: n}, query_fails {role}, member {role: bool|"fail"}, close_fails {role}, extra_active {role: n}
        self.calls, self.problems, self.unanswered = [], [], []
        self.roles, self.members, self.open = {}, {"J1": set(), "J2": set()}, set()
        self.counter = itertools.count(0x1000, 4)
        self.pipes = 0
        self.root_alive, self.terminated, self.resumed = True, False, False
        self.query_raises = False

    # -- bookkeeping ---------------------------------------------------------------------------------------------------------------------------------------------------
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        self.unanswered.append(name)
        raise AttributeError(f"the fake kernel32 has no {name}")

    def new(self, role):
        handle = next(self.counter)
        self.roles[handle] = role
        self.open.add(handle)
        return handle

    def record(self, call, handle=None, **info):
        self.calls.append(Call(call, self.roles.get(handle) if handle is not None else None, info))

    def problem(self, text):
        self.problems.append(text)
        raise AssertionError(text)

    def index(self, name, role=None, after=-1):
        """The position of the first call `name` (on the handle role) after position `after`; -1 when there is none."""
        for i, call in enumerate(self.calls):
            if i > after and call.name == name and (role is None or call.role == role):
                return i
        return -1

    def count(self, name, role=None):
        return sum(1 for call in self.calls if call.name == name and (role is None or call.role == role))

    def fail(self, error):
        ctypes.set_last_error(error)
        return 0

    # -- jobs ----------------------------------------------------------------------------------------------------------------------------------------------------------
    def CreateJobObjectW(self, attributes, name):
        self.record("CreateJobObjectW", None, name=name, attributes=attributes)
        if attributes is not None:
            self.problem("a job must be created without security attributes")
        if name is not None:
            mode = self.plan.get("create_j1")
            if mode == "denied":
                return self.fail(5)
            if mode == "other":
                return self.fail(2)
            handle = self.new("J1")
            ctypes.set_last_error(183 if mode == "exists" else 0)
            return handle
        if self.plan.get("create_j2_fails"):
            return self.fail(8)
        ctypes.set_last_error(0)
        return self.new("J2")

    def SetInformationJobObject(self, handle, kind, ref, size):
        self.record("SetInformationJobObject", handle, kind=kind, raw=bytes(ref._obj), size=size, flags=ref._obj.BasicLimitInformation.LimitFlags)
        role = self.roles.get(handle)
        if role not in ("J1", "J2") or kind != 9 or size != ctypes.sizeof(self.EXT_LIMIT):
            self.problem(f"unexpected SetInformationJobObject({role}, {kind}, {size})")
        if self.plan.get("limit_j1_fails" if role == "J1" else "limit_j2_fails"):
            return self.fail(87)
        return 1

    def AssignProcessToJobObject(self, job, process):
        self.record("AssignProcessToJobObject", job, process=self.roles.get(process))
        role = self.roles.get(job)
        if self.roles.get(process) != "root" or role not in ("J1", "J2"):
            self.problem("only the suspended root is assigned to a job")
        if role in self.plan.get("assign_fails", ()):
            return self.fail(5)
        self.members[role].add("root")
        return 1

    def QueryInformationJobObject(self, job, kind, ref, size, returned):
        self.record("QueryInformationJobObject", job, kind=kind)
        if self.query_raises:
            raise RuntimeError("the accounting query broke")
        role = self.roles.get(job)
        if role not in ("J1", "J2") or kind != 1 or size != ctypes.sizeof(self.ACCOUNTING):
            self.problem(f"unexpected QueryInformationJobObject({role}, {kind})")
        if role in self.plan.get("query_fails", ()):
            return self.fail(5)
        live = len([m for m in self.members[role] if self.root_alive]) + self.plan.get("extra_active", {}).get(role, 0)
        if self.root_alive:  # an injected count holds only while the root lives: its termination empties the job
            live = self.plan.get("active", {}).get(role, live)
        ref._obj.ActiveProcesses, ref._obj.TotalProcesses, ref._obj.TotalTerminatedProcesses = live, max(live, len(self.members[role])), 0
        return 1

    def IsProcessInJob(self, process, job, ref):
        self.record("IsProcessInJob", job, process=self.roles.get(process))
        role = self.roles.get(job)
        if self.roles.get(process) != "root" or role not in ("J1", "J2"):
            self.problem("IsProcessInJob is asked about the suspended root and one of the two jobs")
        answer = self.plan.get("member", {}).get(role, "root" in self.members[role])
        if answer == "fail":
            return self.fail(6)
        ref._obj.value = int(bool(answer))
        return 1

    def TerminateJobObject(self, job, code):
        self.record("TerminateJobObject", job)
        self.root_alive = False
        self.plan.get("extra_active", {}).pop(self.roles.get(job), None)
        return 1

    def CloseHandle(self, handle):
        self.record("CloseHandle", handle)
        if handle not in self.open:
            self.problems.append(f"CloseHandle on a closed or unknown handle ({self.roles.get(handle)})")
            return self.fail(6)
        self.open.discard(handle)
        if self.roles.get(handle) in self.plan.get("close_fails", ()):
            return self.fail(6)
        return 1

    # -- the producer's start, wait and cleanup ----------------------------------------------------------------------------------------------------------------------------
    def CreatePipe(self, read, write, attributes, size):
        name = ("stdout", "stderr")[self.pipes]
        self.pipes += 1
        self.record("CreatePipe", None, name=name)
        read._obj.value, write._obj.value = self.new(name + "-r"), self.new(name + "-w")
        return 1

    def SetHandleInformation(self, handle, mask, flags):
        self.record("SetHandleInformation", handle)
        return 1

    def CreateFileW(self, path, access, share, attributes, disposition, flags, template):
        self.record("CreateFileW", None, path=path)
        if path != "NUL":
            self.problem(f"unexpected CreateFileW({path})")
        return self.new("nul")

    def InitializeProcThreadAttributeList(self, buffer, count, flags, size):
        self.record("InitializeProcThreadAttributeList", None, first=buffer is None)
        if buffer is None:
            size._obj.value = 128
            return self.fail(122)
        return 1

    def UpdateProcThreadAttribute(self, *args):
        self.record("UpdateProcThreadAttribute", None)
        return 1

    def DeleteProcThreadAttributeList(self, buffer):
        self.record("DeleteProcThreadAttributeList", None)

    def CreateProcessW(self, application, command, pa, ta, inherit, flags, env, cwd, startup, info):
        self.record("CreateProcessW", None, flags=flags, application=application)
        info._obj.hProcess, info._obj.hThread = self.new("root"), self.new("thread")
        info._obj.dwProcessId, info._obj.dwThreadId = self.ROOT_PID, self.ROOT_PID + 1
        return 1

    def GetProcessTimes(self, handle, created, *others):
        self.record("GetProcessTimes", handle)
        created._obj.low, created._obj.high = self.ROOT_FILETIME & 0xFFFFFFFF, self.ROOT_FILETIME >> 32
        return 1

    def ResumeThread(self, handle):
        self.record("ResumeThread", handle)
        self.resumed = True
        return 1

    def WaitForSingleObject(self, handle, milliseconds):
        self.record("WaitForSingleObject", handle, milliseconds=milliseconds)
        if self.roles.get(handle) != "root":
            self.problem("only the root process is waited for")
        if not self.root_alive:
            return 0
        if self.resumed:  # the resumed root exits at once
            self.root_alive = False
            return 0
        return 258

    def TerminateProcess(self, handle, code):
        self.record("TerminateProcess", handle)
        self.root_alive, self.terminated = False, True
        return 1

    def GetExitCodeProcess(self, handle, ref):
        self.record("GetExitCodeProcess", handle)
        ref._obj.value = 1 if self.terminated else 0
        return 1

    def PeekNamedPipe(self, handle, *rest):
        self.record("PeekNamedPipe", handle)
        return self.fail(109)  # ERROR_BROKEN_PIPE: the pipe is drained and every write end is closed


class NestedJobUnitTests(unittest.TestCase):
    """S5a-JOB tests 5 to 8: the REAL NativeSession and run_producer over a pure fake kernel32 patched over `_WIN` of the module object that the other tests use. No kernel object
    exists, so these run where the Global job is unavailable too (no real-job probe, and a plain TestCase)."""
    SESSION = "a" * 32

    def setUp(self):
        if os.name != "nt":
            self.skipTest("the job object is a Windows facility")
        self.mod = modops.toolkit_sibling("trial_qa_native")
        self.real_win = self.mod._win()  # the real binding only supplies the module's own ctypes structure classes
        self.folder = Path(tempfile.mkdtemp(prefix="nju"))
        self.addCleanup(shutil.rmtree, str(self.folder), True)

    def fake(self, **plan):
        fake = FakeKernel32(self.real_win, **plan)
        patch = mock.patch.object(self.mod, "_WIN", fake)
        patch.start()
        self.addCleanup(patch.stop)
        return fake

    def acquired(self, **plan):
        fake = self.fake(**plan)
        session = self.mod.NativeSession(self.SESSION)
        session.acquire()
        return fake, session

    def launch(self, session):
        return session.run_producer([r"C:\fake\producer.exe", "-x"], str(self.folder), timeout_seconds=30, settle_seconds=5)

    def clean(self, fake):
        self.assertEqual((fake.unanswered, fake.problems), ([], []))

    def limit_bytes(self, flags):
        expected = self.real_win.EXT_LIMIT()
        expected.BasicLimitInformation.LimitFlags = flags
        return bytes(expected)

    # -- test 5: acquire --------------------------------------------------------------------------------------------------------------------------------------------------
    def test_unit5_acquire_limits_j1_exactly_0x2000_and_creates_the_unnamed_j2_with_exactly_0x800(self):
        fake, session = self.acquired()
        self.clean(fake)
        creates = [call for call in fake.calls if call.name == "CreateJobObjectW"]
        self.assertEqual([(call.info["name"], call.info["attributes"]) for call in creates], [(self.mod.JOB_NAME, None), (None, None)], "J1 named, then J2 unnamed, neither with security attributes")
        limits = {call.role: call for call in fake.calls if call.name == "SetInformationJobObject"}
        self.assertEqual(limits["J1"].info["raw"], self.limit_bytes(0x2000), "J1: KILL_ON_JOB_CLOSE only, every other limit field zero")
        self.assertEqual(limits["J2"].info["raw"], self.limit_bytes(0x800), "J2: BREAKAWAY_OK only, every other limit field zero (no kill-on-close)")
        self.assertEqual((limits["J1"].info["kind"], limits["J2"].info["kind"]), (9, 9))
        self.assertLess(fake.index("SetInformationJobObject", "J1"), fake.index("CreateJobObjectW", None, fake.index("CreateJobObjectW")), "J2 is created after J1 is limited")
        self.assertEqual((fake.roles[session._job], fake.roles[session._inner_job]), ("J1", "J2"))
        session.close()
        self.clean(fake)

    def test_unit5_a_j2_failure_raises_job_inner_closes_j2_before_j1_and_keeps_nothing(self):
        for plan, closes in (({"create_j2_fails": True}, ["J1"]), ({"limit_j2_fails": True}, ["J2", "J1"])):
            with self.subTest(plan=plan):
                fake = self.fake(**plan)
                session = self.mod.NativeSession(self.SESSION)
                with self.assertRaises(self.mod.TrialQaNativeError) as caught:
                    session.acquire()
                self.assertEqual(caught.exception.code, "JOB_INNER")
                self.assertEqual([call.role for call in fake.calls if call.name == "CloseHandle"], closes, "J2 (when created) is closed before J1")
                self.assertEqual((session._job, session._inner_job, session.acquire_record), (None, None, None))
                self.assertEqual(fake.open, set(), "no handle created so far stays open")
                before = len(fake.calls)
                record = session.close()
                self.assertEqual(len(fake.calls), before, "a close after the failure makes no CloseHandle, accounting or terminate call")
                self.assertEqual((record["job_acquired"], record["close_errors"]), (False, []))
                self.clean(fake)

    def test_unit5_a_j1_refusal_creates_no_j2(self):
        for plan, code in (({"create_j1": "exists"}, "JOB_EXISTS"), ({"limit_j1_fails": True}, "JOB_LIMITS"), ({"create_j1": "denied"}, "JOB_NAMESPACE"), ({"create_j1": "other"}, "JOB_CREATE")):
            with self.subTest(code=code):
                fake = self.fake(**plan)
                session = self.mod.NativeSession(self.SESSION)
                with self.assertRaises(self.mod.TrialQaNativeError) as caught:
                    session.acquire()
                self.assertEqual(caught.exception.code, code)
                self.assertEqual([call.info["name"] for call in fake.calls if call.name == "CreateJobObjectW"], [self.mod.JOB_NAME], "no J2 is created on a J1 refusal")
                self.assertEqual((session._job, session._inner_job, session.acquire_record), (None, None, None))
                self.assertEqual(fake.open, set())
                self.clean(fake)

    # -- test 6: placement ------------------------------------------------------------------------------------------------------------------------------------------------
    def test_unit6_the_root_is_placed_in_j1_then_j2_and_both_are_proved_before_resume(self):
        fake, session = self.acquired()
        outcome = self.launch(session)
        self.clean(fake)
        self.assertEqual((outcome["reason"], outcome["errors"], outcome["assigned"], outcome["resumed"]), ("COMPLETED", [], True, True))
        assign1 = fake.index("AssignProcessToJobObject", "J1")
        account1 = fake.index("QueryInformationJobObject", "J1", assign1)
        assign2 = fake.index("AssignProcessToJobObject", "J2")
        account2 = fake.index("QueryInformationJobObject", "J2", assign2)
        member1, member2 = fake.index("IsProcessInJob", "J1"), fake.index("IsProcessInJob", "J2")
        resume = fake.index("ResumeThread")
        self.assertTrue(-1 < assign1 < account1 < assign2 < account2 < min(member1, member2) and max(member1, member2) < resume,
                        (assign1, account1, assign2, account2, member1, member2, resume))
        self.assertNotEqual(min(member1, member2), -1)
        self.assertEqual(fake.count("AssignProcessToJobObject"), 2)
        self.assertEqual(fake.count("TerminateProcess"), 0)
        self.assertEqual(fake.count("CloseHandle", "J1"), 0, "the session still owns both jobs while the producer runs")
        self.assertEqual(fake.count("CloseHandle", "J2"), 0)
        flags = [call.info["flags"] for call in fake.calls if call.name == "CreateProcessW"]
        self.assertEqual(flags, [0x4 | 0x80000 | 0x08000000 | 0x400], "suspended, never CREATE_BREAKAWAY_FROM_JOB")
        session.close()
        self.clean(fake)
        self.assertEqual(fake.open, set(), "every handle was closed")

    PLACEMENT_FAILURES = (  # (case, fake plan, the text of the one error: each check stops the launch with its own message)
        ("the J2 assignment fails", {"assign_fails": {"J2"}}, "AssignProcessToJobObject(inner job) failed (win32 error 5)"),
        ("J2's accounting says EMPTY", {"active": {"J2": 0}}, "the inner job does not hold exactly the suspended root"),
        ("J2's accounting says two processes", {"active": {"J2": 2}}, "the inner job does not hold exactly the suspended root"),
        ("J2's accounting query fails", {"query_fails": {"J2"}}, "the inner job does not hold exactly the suspended root"),
        ("IsProcessInJob(J1) answers false", {"member": {"J1": False}}, "the suspended root is not a member of the job"),
        ("IsProcessInJob(J2) answers false", {"member": {"J2": False}}, "the suspended root is not a member of the inner job"),
        ("IsProcessInJob(J1) fails", {"member": {"J1": "fail"}}, "IsProcessInJob(job) failed (win32 error 6)"),
        ("IsProcessInJob(J2) fails", {"member": {"J2": "fail"}}, "IsProcessInJob(inner job) failed (win32 error 6)"),
    )

    def test_unit6_every_placement_failure_is_assign_failed_and_the_suspended_root_is_terminated_before_it_runs(self):
        baseline_fake, baseline_session = self.acquired(active={"J1": 2})  # the shape of today's J1-check failure, produced on the same fake
        baseline = self.launch(baseline_session)
        baseline_session.close()
        self.clean(baseline_fake)
        self.assertEqual((baseline["reason"], len(baseline["errors"]), baseline_fake.count("AssignProcessToJobObject")), ("ASSIGN_FAILED", 1, 1), "the J1 check stops before the J2 assignment")
        for label, plan, text in self.PLACEMENT_FAILURES:
            with self.subTest(label):
                fake, session = self.acquired(**plan)
                outcome = self.launch(session)
                self.clean(fake)
                self.assertEqual(outcome["reason"], "ASSIGN_FAILED", outcome["errors"])
                self.assertEqual(fake.count("ResumeThread"), 0, "the root never runs")
                self.assertEqual(fake.count("TerminateProcess", "root"), 1, "the suspended root is terminated")
                self.assertEqual(len(outcome["errors"]), 1, outcome["errors"])
                self.assertIn(text, outcome["errors"][0], "the check that failed is the one that stopped the launch")
                # today's J1-check failure shape, field by field (the error texts differ: the J1 text embeds the accounting)
                self.assertEqual(set(outcome), set(baseline))
                for key in ("reason", "started", "assigned", "resumed", "interrupted", "timed_out", "root_exited", "root_exited_naturally", "root_exit_code", "cleanup_unproven", "progression"):
                    self.assertEqual(outcome[key], baseline[key], key)
                self.assertEqual((outcome["assigned"], outcome["resumed"]), (True, False), "assigned keeps meaning assigned to J1")
                forced = {key: value for key, value in outcome["forced_termination"].items() if key != "waited_ms"}
                self.assertEqual(forced, {key: value for key, value in baseline["forced_termination"].items() if key != "waited_ms"})
                self.assertEqual((forced["method"], forced["called"], forced["reason"]), ("TerminateProcess(suspended root)", True, "ASSIGN_FAILED"))
                session.close()
                self.clean(fake)
                self.assertEqual(fake.open, set(), "every handle was closed")

    # -- test 7: close ----------------------------------------------------------------------------------------------------------------------------------------------------
    def test_unit7_j2_is_closed_once_after_the_accounting_the_forced_termination_and_the_pins_and_before_j1(self):
        fake, session = self.acquired(extra_active={"J1": 1})  # J1 still holds a process at close: the forced termination runs
        for label in ("pin-a", "pin-b"):
            handle = fake.new(label)
            session._pins.append({"handle": handle, "label": label})
        record = session.close()
        self.clean(fake)
        accounting, terminate = fake.index("QueryInformationJobObject", "J1"), fake.index("TerminateJobObject", "J1")
        pins = [i for i, call in enumerate(fake.calls) if call.name == "CloseHandle" and call.role in ("pin-a", "pin-b")]
        inner, outer = fake.index("CloseHandle", "J2"), fake.index("CloseHandle", "J1")
        self.assertTrue(-1 < accounting < terminate < min(pins) and max(pins) < inner < outer, (accounting, terminate, pins, inner, outer))
        self.assertEqual((fake.count("CloseHandle", "J2"), fake.count("CloseHandle", "J1")), (1, 1), "each job handle is closed exactly once")
        self.assertEqual((record["cleanup_proven"], record["forced"]["accounting_after"], record["pins_closed"], record["close_errors"], record["job_handle_closed"]), (True, "EMPTY", 2, [], True))
        self.assertEqual(session.close(), record, "idempotent")
        self.assertEqual(fake.count("CloseHandle", "J2"), 1)
        self.assertEqual(set(record), {"job_acquired", "accounting_before", "forced", "cleanup_proven", "pins_closed", "close_errors", "job_handle_closed"}, "close_record keeps its keys")

    def test_unit7_a_j2_close_failure_is_recorded_and_cleanup_proven_still_follows_j1(self):
        fake, session = self.acquired(close_fails={"J2"})
        record = session.close()
        self.clean(fake)
        self.assertEqual(record["close_errors"], ["inner job handle close failed"])
        self.assertEqual((record["accounting_before"], record["cleanup_proven"], record["job_handle_closed"]), ("EMPTY", True, True))
        self.assertLess(fake.index("CloseHandle", "J2"), fake.index("CloseHandle", "J1"))

    def test_unit7_a_raising_j1_accounting_still_closes_j2_once_before_j1_and_proves_nothing(self):
        fake, session = self.acquired()
        fake.query_raises = True
        record = session.close()
        self.clean(fake)
        self.assertFalse(record["cleanup_proven"])
        self.assertIn("accounting: RuntimeError: the accounting query broke", record["close_errors"])
        self.assertEqual((fake.count("CloseHandle", "J2"), fake.count("CloseHandle", "J1")), (1, 1))
        self.assertLess(fake.index("CloseHandle", "J2"), fake.index("CloseHandle", "J1"))
        self.assertEqual((record["job_handle_closed"], session._inner_job, session._job), (True, None, None))

    # -- test 8: records --------------------------------------------------------------------------------------------------------------------------------------------------
    def test_unit8_acquire_record_is_exactly_the_j1_record(self):
        fake, session = self.acquired()
        self.assertEqual(session.acquire_record, {"job_name": self.mod.JOB_NAME, "created_new": True, "kill_on_close": True, "breakaway": False})
        session.close()
        self.clean(fake)


if __name__ == "__main__":
    unittest.main()
