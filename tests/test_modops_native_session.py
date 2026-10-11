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
"""
import base64
import json
import os
import types
import unittest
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
$all = @(& $env:MODOPS_PYTHON -B '@BOOT@' '@TOOLS@' $FormalSavesBaseline '@TOOLKIT@' autopilot --verify-launch-marker $run --session $env:MODOPS_TRIAL_QA_SESSION --json $json 2>&1)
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

# The child's bootstrap (test_modops_dedicated.CHILD): the real CLI of the checkout's tools, with the toolkit root and the baseline of this test instead of the machine's.
BOOT = r'''import sys
from pathlib import Path
tools, baseline, toolkit = sys.argv[1:4]
sys.path.insert(0, tools)
import modops
modops.FORMAL_BASELINE = Path(baseline)
modops.DEDICATED_TOOLKIT_ROOT = Path(toolkit)
sys.argv = ["modops.py"] + sys.argv[4:]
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
            self.skipTest(f"the real job object could not be created here ({exc.code}): {exc}")
        finally:
            probe.close()
        patch = mock.patch.object(modops, "LOCAL_SETTINGS", self.root / "no-local-settings.json")  # the producer's children never read the owner's settings file
        patch.start()
        self.addCleanup(patch.stop)
        self.script = self.root / "producer" / "Trivial-Producer.ps1"
        self.script.parent.mkdir()
        boot = self.script.parent / "Marker-Check-Boot.py"
        boot.write_bytes(BOOT.encode("utf-8"))
        self.script.write_bytes(PRODUCER.replace("@BOOT@", str(boot)).replace("@TOOLS@", str(ROOT / "tools")).replace("@TOOLKIT@", str(self.toolkit))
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
        # S5a-4c HAND-OFF, as in the clean-launch test of test_modops_autopilot_runtime: the stage ended DEFER (above) and the instance is restored and verified (below), but the
        # closure is not restore-aware yet and finds the restored ini changed by its raw metadata comparison. Before the producer changed the instance the result was the DEFER.
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("HARD_STOP", 1, "AUTOPILOT_TARGET_CHANGED"))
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


if __name__ == "__main__":
    unittest.main()
