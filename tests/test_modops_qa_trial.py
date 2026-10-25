"""S5a-2b: the automated owned mode of scripts/runtime/Invoke-QaLaunch.ps1 (-TrialAutomatedInputs), binding v2 and the automated result reader.

Windows only for the producer. Everything is synthetic: temporary folders, a stub SkyrimQa.ps1 whose facts of the system come from a JSON state
file, a stub modops.py, and fake process objects. Nothing here starts MO2, the game or Steam, enables a code path, writes consent or a marker of
the real instance, or reads a real instance, formal save, baseline or %APPDATA%/%LOCALAPPDATA% toolkit folder.

The producer runs once per scenario inside ONE PowerShell process per batch: `& script.ps1` returns to the driver at the script's own `exit`.
"""
import ast
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot as apt

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/runtime/Invoke-QaLaunch.ps1"
LIBRARY = ROOT / "scripts/runtime/SkyrimQa.ps1"
POWERSHELL = Path(os.environ["WINDIR"] if os.name == "nt" else "Windows") / "System32/WindowsPowerShell/v1.0/powershell.exe"
RULE_DOC = ROOT / "docs/development/dedicated-instance-exemption.md"
SESSION = "0123456789abcdef0123456789abcdef"
IID, OLD_IID = "a1b2c3d4e5f6", "0f0e0d0c0b0a"
TRIAL, OLD = f"Trial -nm-{IID}", f"Old -nm-{OLD_IID}"
RUN_MARKER_BYTES = b"modops.autopilot-run.v1\n"
HEX = "0123456789abcdef"
TOOLKIT_NAMES = ("modops.py", "nexus_mcp.py", "trial_localization.py", "localization_binary.py", "localization_inline.py", "font_coverage.py",
                 "system_one_client.py", "system_one.py")
SEVEN = ("AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", "AUDIT_RECORD_ORDER_UNQUALIFIED", "AUDIT_RECORD_ORIGIN_GAPS", "AUDIT_RECORDS_NOT_ANALYSED",
         "AUDIT_CONTAINERS_NOT_PARSED", "AUDIT_CONTAINER_ORDER_UNQUALIFIED", "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def clean_env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
    env.update(MODOPS_NO_MODEL_CONFIG="1", MODOPS_NO_NEXUS_KEY="1", MODOPS_NEXUS_OFFLINE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               PSModulePath=str(POWERSHELL.parent / "Modules"))
    env.update(extra)
    return env


def launcher_machine_patches(local, roaming, documents, settings, dedicated, real, game_data, baseline, toolkit):
    """MARKER-FIX-1: the patches that make tools/modops.py see a fake launcher machine (the known folders Local and Roaming AppData and Documents, the settings file, the dedicated and the real
    instance, the game's Data folder, the formal baseline and a checkout-mode toolkit root); an ExitStack to use as a context manager. Nothing of the real machine is named."""
    autonomy = modops.toolkit_sibling("autonomy")
    stack = contextlib.ExitStack()
    for patch in (mock.patch.object(autonomy, "_local_appdata", return_value=Path(local)), mock.patch.object(autonomy, "_roaming_appdata", return_value=Path(roaming)),
                  mock.patch.object(modops, "documents_dir", return_value=Path(documents)), mock.patch.object(modops, "LOCAL_SETTINGS", Path(settings)),
                  mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", str(dedicated)), mock.patch.object(modops, "DEFAULT_MO2", str(real)),
                  mock.patch.object(modops, "GAME_DATA", str(game_data)), mock.patch.object(modops, "FORMAL_BASELINE", Path(baseline)),
                  mock.patch.object(modops, "DEDICATED_TOOLKIT_ROOT", Path(toolkit))):
        stack.enter_context(patch)
    return stack


# --------------------------------------------------------------------------------------------------------------- stubs
STUB_LIBRARY = r'''# Stub of SkyrimQa.ps1 for tests/test_modops_qa_trial.py: every fact of the system comes from QA_TEST_STATE (JSON).
$script:Mo2Root = $env:MODOPS_MO2_ROOT
$script:QaOwnedJobName = 'Global\SkyrimModOps-TrialQaObservation-v1'
$script:QaIdleCalls = 0
function Get-QaTestState { [IO.File]::ReadAllText($env:QA_TEST_STATE) | ConvertFrom-Json }
function Add-QaTestEvent([string]$Text) { [IO.File]::AppendAllText($env:QA_TEST_EVENTS, $Text + "`n") }
$script:QaTestInit = Get-QaTestState
if ($null -ne $script:QaTestInit.formal_max_files) { $script:QaFormalMaxFiles = [int]$script:QaTestInit.formal_max_files }
if ($null -ne $script:QaTestInit.formal_seconds) { $script:QaFormalSeconds = [double]$script:QaTestInit.formal_seconds }
$script:QaDialogCalls = 0
function ConvertTo-QaTestList($Value) { $list = @(); foreach ($item in @($Value)) { if ($null -ne $item) { $list += [string]$item } }; return $list }
function Get-ModOpsSetting([string]$Name, [string]$Key) { [Environment]::GetEnvironmentVariable($Name) }
function Get-QaMo2Root { $script:Mo2Root }
function Get-QaMyGamesRoot { $env:QA_TEST_MYGAMES }
function Get-QaOwnedContract {
  $mode = (Get-QaTestState).contract
  if ($mode -eq 'absent') { return $null }
  if ($mode -eq 'partial') { throw 'incomplete owned-orchestration contract' }
  return [ordered]@{ job = $script:QaOwnedJobName; version = '1'; session = $env:MODOPS_TRIAL_QA_SESSION }
}
function Enable-QaOwnedMode($Contract) {
  if ((Get-QaTestState).job_member -eq $false) { throw 'this producer is not provably in the owned job' }
  Add-QaTestEvent 'enable-owned'
}
function Test-QaLocalSaves([string]$ProfileDir) {
  $ini = Join-Path $ProfileDir 'settings.ini'
  if (-not (Test-Path -LiteralPath $ini -PathType Leaf)) { return $false }
  $section = ''; $values = @()
  foreach ($line in [IO.File]::ReadAllLines($ini)) {
    $t = $line.Trim()
    if ($t -match '^\[(.+)\]$') { $section = $Matches[1].Trim(); continue }
    $eq = $t.IndexOf('=')
    if ($section -eq 'General' -and $eq -gt 0 -and $t.Substring(0, $eq).Trim() -eq 'LocalSaves') { $values += $t.Substring($eq + 1).Trim() }
  }
  return ($values.Count -gt 0 -and @($values | Where-Object { $_ -ne 'true' }).Count -eq 0)
}
function Get-QaOwnerIdleSeconds {
  $script:QaIdleCalls++
  $state = Get-QaTestState
  if ($script:QaIdleCalls -eq 1 -and $state.remove_on_idle) { Remove-Item -LiteralPath ([string]$state.remove_on_idle) -Force }  # F-xr-3: a pre-check that throws
  $value = if ($script:QaIdleCalls -eq 1) { $state.idle_first } elseif ($script:QaIdleCalls -eq 2) { $state.idle_second } else { $state.idle_loop }
  if ($null -eq $value) { return 100000.0 }
  return [double]$value
}
function Test-QaSteamAlive { (Get-QaTestState).steam_alive -ne $false }
function Test-QaSessionLocked { (Get-QaTestState).session_locked -eq $true }
function Get-QaGuardedCensus {
  $state = Get-QaTestState
  Add-QaTestEvent 'census'
  [pscustomobject]@{ Complete = ($state.census_complete -ne $false); Processes = @(ConvertTo-QaTestList $state.census | ForEach-Object { [pscustomobject]@{ ProcessName = $_; Id = 7 } }) }
}
function Remove-QaProcessObjects($Processes) { }
function Get-QaProcessProbe($Process) { [pscustomobject]@{ Member = 0; Error = [uint32]0; Image = $null } }
function Get-QaSteamInJob { return @(ConvertTo-QaTestList (Get-QaTestState).steam_in_job) }
function Start-QaLineage {
  $state = Get-QaTestState
  Add-QaTestEvent 'lineage-arm'
  if ($state.lineage_arm_throws) { throw [string]$state.lineage_arm_throws }
}
function Get-QaGameLineage {
  $state = Get-QaTestState
  Add-QaTestEvent 'lineage-snapshot'
  if ($state.lineage_throws) { throw [string]$state.lineage_throws }
  return $state.lineage
}
function Close-QaLineage {
  Add-QaTestEvent 'lineage-close'
  $state = Get-QaTestState
  if ($state.lineage_close_message) { return [string]$state.lineage_close_message }
  return $null
}
function Get-QaGuardedRemaining([string]$DedicatedRoot) {
  $remaining = (Get-QaTestState).remaining
  [ordered]@{ owned = @(ConvertTo-QaTestList $remaining.owned); foreign = @(ConvertTo-QaTestList $remaining.foreign); unknown = @(ConvertTo-QaTestList $remaining.unknown) }
}
function Start-QaGame($ProfileName, $LaunchRecord) {
  $state = Get-QaTestState
  if ($state.start_throws) { Add-QaTestEvent 'start-refused'; throw [string]$state.start_throws }
  Add-QaTestEvent 'start'
  [IO.File]::WriteAllText($LaunchRecord, '{"pid":4241,"creation_filetime":"1","argv":["substitute"]}')
  [IO.File]::WriteAllText("$LaunchRecord.game.json", '{"pid":4242,"creation_filetime":"2"}')
  if ($state.formal_limit_after_start) { $script:QaFormalMaxFiles = 0 }
  $process = [pscustomobject]@{ Id = 4242; StartTime = (Get-Date).AddSeconds(-25); HasExited = [bool]$state.exited_at_start; ExitCode = $(if ($state.exited_at_start) { 7 } else { 0 }); MainWindowHandle = [IntPtr]123 }
  $process | Add-Member ScriptMethod Refresh { }
  $script:QaTargetProcess = $process
  return $process
}
function Stop-QaGame($Process) {
  Add-QaTestEvent 'stop'
  $state = Get-QaTestState
  foreach ($write in @($state.stop_write)) { if ($write) { [IO.File]::AppendAllText($write.append, $write.text) } }
  $script:QaGameStop = if ($state.game_stop) { [string]$state.game_stop } else { 'closed' }
  $script:QaGameExitCode = if ($null -ne $state.game_exit_code) { $state.game_exit_code } else { 0 }
  $script:QaCleanupErrors = @(ConvertTo-QaTestList $state.cleanup_errors)
  return @(ConvertTo-QaTestList $state.stop_remaining)
}
function Get-QaDialogs($Process) { $script:QaDialogCalls++; if ($script:QaDialogCalls -le [int](Get-QaTestState).dialog_calls) { @('Title|a dialog body') } else { @() } }
function Close-QaDialogs($Process) { 0 }
function Copy-QaSkseLogsBounded([string]$Source, [string]$Destination, [datetime]$Since, [string[]]$ProducerOwned = @(), [string[]]$ProtectedRoots = @()) {
  $state = Get-QaTestState
  Add-QaTestEvent ('skse-copy protected=' + ($ProtectedRoots -join '|'))
  if (-not $state.no_skse) { [IO.File]::WriteAllText((Join-Path $Destination 'skse64.log'), "SKSE64 runtime: initialize`n") }
  if ($state.crash_log) { [IO.File]::WriteAllText((Join-Path $Destination 'crash-1.log'), 'CALL STACK') }
  [ordered]@{ copied = @(); skipped = @(); skipped_more = 0; older = 0; bytes = [int64]0; limit = $state.skse_limit; source_present = $true }
}
'''

STUB_MODOPS = r'''"""Stub tools/modops.py of the automated-mode tests: the four commands the producer runs, driven by QA_TEST_STATE."""
import hashlib, json, os, sys, time
from pathlib import Path

STATE = Path(os.environ["QA_TEST_STATE"])


def state():
    return json.loads(STATE.read_text("utf-8"))


def event(text):
    with open(os.environ["QA_TEST_EVENTS"], "a", encoding="utf-8") as fh:
        fh.write(text + "\n")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bump(name):
    current = state()
    counts = current.setdefault("calls", {})
    counts[name] = counts.get(name, 0) + 1
    STATE.write_text(json.dumps(current), "utf-8")
    return counts[name]


def run_actions(actions):
    for action in actions or []:
        if "write" in action:
            Path(action["write"]).write_bytes(action["text"].encode("utf-8"))
        elif "append" in action:
            with open(action["append"], "ab") as fh:
                fh.write(action["text"].encode("utf-8"))
        elif "delete" in action:
            Path(action["delete"]).unlink()
        elif "sleep" in action:
            time.sleep(action["sleep"])
        elif "status" in action:
            current = state()
            current["status"].update(action["status"])
            STATE.write_text(json.dumps(current), "utf-8")


def derive(findings, humans):
    escalated = {row.get("escalate") for row in findings}
    return ("ROLLBACK_FAILED" if "ROLLBACK_FAILED" in escalated else "FAIL" if any(r["severity"] == "error" for r in findings)
            else "DEFER" if "DEFER" in escalated else "NEEDS_HUMAN" if humans else "PASS")


EXIT = {"PASS": 0, "FAIL": 1, "NEEDS_HUMAN": 3, "DEFER": 4, "ROLLBACK_FAILED": 5}
argv = sys.argv[1:]
options = {}
while argv and argv[0].startswith("--"):
    options[argv[0]] = argv[1]
    argv = argv[2:]
command, rest = argv[0], argv[1:]
event("modops " + command + " " + " ".join(rest))


def option(name, default=None):
    return rest[rest.index(name) + 1] if name in rest else default


if command == "autopilot":
    n = bump("marker")
    spec = state().get("marker", {})
    out = Path(option("--json"))
    with open(os.environ["QA_TEST_EVENTS"] + ".marker", "a", encoding="utf-8") as fh:  # what the producer made in the verdict's folder before it asked (a file of its own: the event list stays as it was)
        fh.write(("|".join(sorted(os.listdir(out.parent))) if out.parent.is_dir() else "<absent>") + "\n")
    if spec.get("crash"):
        print("boom", file=sys.stderr)
        sys.exit(2)
    guard = state().get("marker_guard")  # the CLI checks the destination before anything is written (dedicated_output_check)
    if guard and os.path.normcase(os.path.abspath(str(out))).startswith(os.path.normcase(os.path.abspath(guard)) + os.sep):
        print(str(out) + ": it is, contains or lies inside the local settings folder, or its separation from it cannot be proven; nothing was written", file=sys.stderr)
        sys.exit(1)
    doc = {"schema": "modops.autopilot-launch-marker-check.v1", "ok": True, "mode": "live", "problem": None, "session": option("--session"), "run": option("--verify-launch-marker")}
    doc.update(spec.get("doc", {}))
    if not spec.get("nowrite"):
        out.write_bytes(spec["raw"].encode("utf-8") if "raw" in spec else json.dumps(doc).encode("utf-8"))
    sys.exit(spec.get("exit", 0 if doc["ok"] is True and doc["problem"] is None else 1))
elif command == "autonomy-status":
    n = bump("autonomy")
    current = state()
    run_actions(current.get("on_autonomy", {}).get(str(n)))
    status = state()["status"]
    Path(option("--json")).write_bytes(json.dumps(status).encode("utf-8"))
    sys.exit(state().get("status_exit", 0))
elif command == "audit-new-trial":
    n = bump("audit")
    spec = state().get("audit", {})
    run_actions(spec.get("before"))
    if spec.get("sleep"):
        time.sleep(spec["sleep"])
    if spec.get("crash"):
        sys.exit(2)
    receipt_path = Path(option("--receipt"))
    receipt_bytes = receipt_path.read_bytes()
    receipt = json.loads(receipt_bytes)
    mo2 = Path(option("--target-mo2"))
    profile = mo2 / "profiles" / receipt["profile"]["name"]
    findings = [{"code": c, "severity": s, "subject": "subject", "detail": "detail", "rule": None} for c, s in spec.get("findings", [])]
    humans = [{"code": c, "text": "1 case(s); first: " + c} for c in spec.get("human", [])]
    status = derive(findings, humans)
    sha_map = {name: sha((profile / name).read_bytes()) for name in ("modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt") if (profile / name).is_file()}
    ini_states = {}
    for seed in receipt["profile"]["ini_files"]:
        target = profile / seed["name"]
        ini_states[seed["name"]] = ("SEEDED_MISSING" if not target.is_file() else "SEEDED_UNCHANGED" if sha(target.read_bytes()) == seed["sha256"] else "SEEDED_CHANGED")
    ini_states.update(spec.get("ini_states", {}))
    audit = {"schema": "modops.new-trial-audit.v1", "result": status, "accepted": False, "runtime_ready": False, "authorizes_write": False,
             "receipt": {"path": str(receipt_path), "bytes": len(receipt_bytes), "sha256": sha(receipt_bytes), "install_id": receipt["install_id"]},
             "profile": {"sha256": sha_map, "ini_files": ini_states}, "statuses": {"input_integrity": "PASS"}, "gaps": ["a gap"]}
    report = {"schema": "modops.stage-report.v1", "stage": "audit-new-trial", "status": status, "started": "2026-10-09T00:00:00+00:00",
              "finished": "2026-10-09T00:00:01+00:00", "inputs": {str(receipt_path): sha(receipt_bytes)}, "outputs": {}, "findings": findings,
              "human_actions": humans, "rollback": {}, "audit": audit}
    Path(options["--report"]).write_bytes(json.dumps(report).encode("utf-8"))
    run_actions(spec.get("after"))
    sys.exit(EXIT[status])
elif command == "qa-verdict":
    n = bump("verdict")
    spec = state().get("verdict", {})
    status = spec.get("status", "FAIL")
    findings = [{"code": "VISION_UNAVAILABLE", "severity": "error", "subject": "x", "detail": "d", "rule": None}] if status == "FAIL" else []
    verdict = {"schema": "modops.qa-verdict.v1", "status": status, "profile": option("--profile"), "created": "2026-10-09T00:00:00+00:00",
               "lists_sha256": {}, "launch": option("--launch"), "pilots": [], "frames": None, "findings": findings, "human_actions": []}
    Path(option("--out")).write_bytes(json.dumps(verdict).encode("utf-8"))
    print("qa-verdict: " + status)
    sys.exit(spec.get("exit", EXIT[status]))
else:
    print("unknown command " + command, file=sys.stderr)
    sys.exit(2)
'''

DRIVER = r'''param([string]$CasesPath)
$ErrorActionPreference = 'Stop'
$cases = [IO.File]::ReadAllText($CasesPath) | ConvertFrom-Json
foreach ($case in $cases) {
  foreach ($name in @($case.clear)) { [Environment]::SetEnvironmentVariable($name, $null) }
  foreach ($property in $case.env.PSObject.Properties) { [Environment]::SetEnvironmentVariable($property.Name, [string]$property.Value) }
  $splat = @{}
  foreach ($property in $case.args.PSObject.Properties) { if ($property.Value -is [bool]) { if ($property.Value) { $splat[$property.Name] = [switch]$true } } else { $splat[$property.Name] = $property.Value } }
  $global:LASTEXITCODE = $null
  $text = ''; $threw = $null
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try { $text = (& $case.script @splat *>&1 | Out-String) } catch { $threw = $_.Exception.Message }
  [IO.File]::WriteAllText($case.result, (ConvertTo-Json ([ordered]@{ exit = $global:LASTEXITCODE; text = $text; threw = $threw; ms = [int]$clock.ElapsedMilliseconds }) -Depth 4), [Text.UTF8Encoding]::new($false))
}
'''


def lineage_record(folder=None, pid=4242, created=134373220875418419) -> dict:
    """A game_lineage record of the shape tools/modops.py QA_LINEAGE_* reads and tf_game_lineage proves: the producer, MO2, the SKSE loader that MO2 started and the game that the
    loader started (folder is the game folder; the drive is the temp folder's, never a literal)."""
    folder = str(folder if folder is not None else Path(tempfile.gettempdir()) / "Game")

    def member(seq, member_pid, member_created, parent, image):
        return {"seq": seq, "pid": member_pid, "creation_filetime": member_created, "parent_pid": parent, "image": image, "in_job": 1, "error": 0}
    return {"source": "JOB_NEW_PROCESS", "events": {"received": 4, "expected": 4, "ignored": 0, "overflow": False, "settled": True, "port_error": 0, "counter_error": 0},
            "members": [member(1, 5000, 134373220000000000, 4000, folder + "\\Host\\powershell.exe"), member(2, 4241, 134373220800000000, 5000, folder + "\\Dedicated\\ModOrganizer.exe"),
                        member(3, 321, 134373220870000000, 4241, folder + "\\skse64_loader.exe"), member(4, pid, created, 321, folder + "\\SkyrimSE.exe")]}


# ---------------------------------------------------------------------------------------------------------------- world
RULE_SHA = sha(RULE_DOC.read_bytes())
CONSENT_SHA = "c" * 64
JOB = "Global\\SkyrimModOps-TrialQaObservation-v1"
MANAGED = ("MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_QA_IDLE_S", "MODOPS_LOCAL_SETTINGS", "MODOPS_PYTHON", "MODOPS_TRIAL_QA_JOB",
           "MODOPS_TRIAL_QA_JOB_VERSION", "MODOPS_TRIAL_QA_SESSION", "MODOPS_RULES", "MODOPS_AUTOPILOT_MO2_ROOT", "QA_TEST_STATE", "QA_TEST_EVENTS",
           "QA_TEST_MYGAMES")
DEFAULT_STATE = {
    "contract": "ok", "job_member": True, "steam_alive": True, "session_locked": False, "census": [], "census_complete": True,
    "idle_first": 100000, "idle_second": 100000, "idle_loop": 100000, "remaining": {"owned": [], "foreign": [], "unknown": []}, "stop_remaining": [],
    "steam_in_job": [], "lineage": lineage_record(), "marker": {}, "status_exit": 0,
    "audit": {"findings": [[SEVEN[3], "warn"], [SEVEN[4], "warn"]], "human": [SEVEN[3], SEVEN[4]]},
    "verdict": {"status": "FAIL"},
}


class World:
    """One synthetic automated launch under base/name: a toolkit checkout (the real script, a stub library and a stub modops.py), the dedicated
    instance with its launcher-written marker, one trial profile and one exempt profile, a formal baseline, and a run folder with the pinned inputs."""

    def __init__(self, base: Path, name: str, script: Path = None):
        self.root = Path(base) / name
        r = self.root
        self.checkout, self.mo2, self.real, self.game = r / "checkout", r / "MO2-Dedicated", r / "MO2-Real", r / "Game"
        self.mygames, self.run, self.saves_root = r / "MyGames", r / "run", r / "MyGames" / "Saves"
        self.prep = self.run / "work/stages/00001-prep"
        self.out = self.run / "work/stages/00002-runtime" / f"trial-launch-{SESSION}"
        self.state_path, self.events, self.baseline = r / "state.json", r / "events.txt", r / "baseline/FORMAL-SAVES.json"
        self.tmp = r / "tmp"  # the default TEMP and TMP of the producer: where its dedicated-instance outputs go (MARKER-FIX-1)
        self.temp_dir = self.tmp  # the TEMP and TMP this world's case hands the producer (a scenario setup may move it, before case() is called)
        self.inputs_path = self.prep / "launch-inputs.json"
        self.profile = self.mo2 / "profiles" / TRIAL
        self.receipt = self.mo2 / "modops/new-installs" / IID / "receipt.json"
        self.script = self.checkout / "scripts/runtime/Invoke-QaLaunch.ps1"
        self.state = json.loads(json.dumps(DEFAULT_STATE))
        self.build(script or SCRIPT)

    def put(self, path: Path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def build(self, script: Path):
        for name in TOOLKIT_NAMES:
            self.put(self.checkout / "tools" / name, b"# stub\n")
        self.put(self.checkout / "tools/modops.py", STUB_MODOPS)
        for name in ("qa_pilot.py", "qa_vision.py"):
            self.put(self.checkout / "scripts/runtime" / name, b"# stub\n")
        self.put(self.checkout / "scripts/runtime/SkyrimQa.ps1", b"\xef\xbb\xbf" + STUB_LIBRARY.encode("utf-8"))
        shutil.copyfile(script, self.script)
        shutil.copyfile(ROOT / "scripts/development/Bounded-Native.ps1", self.put(self.checkout / "scripts/development/Bounded-Native.ps1", b""))
        self.policy = self.put(self.checkout / "config/autonomy-policy.json", json.dumps({"schema": "stub", "observed_launch_exemption_rule_sha256": RULE_SHA}))
        self.put(self.checkout / "config/modops-rules.json", json.dumps({"schema": "modops.rules.v1", "formal_profile": "Formal Profile", "qa_profile": "QA Profile"}))
        shutil.copyfile(RULE_DOC, self.put(self.checkout / "docs/development/dedicated-instance-exemption.md", b""))
        # the dedicated instance and its marker (the launcher's work, done by the test)
        for rel, data in {"ModOrganizer.exe": b"mo2 program", "uibase.dll": b"ui", "usvfs_x64.dll": b"vfs", "plugins/a.py": b"x = 1", "plugins/__pycache__/a.pyc": b"c",
                          "dlls/d.dll": b"d", "platforms/q.dll": b"q", "portable.txt": b"", "ModOrganizer.ini": b"[General]\r\ngamePath=@ByteArray(game)\r\n"}.items():
            self.put(self.mo2 / rel, data)
        (self.mo2 / "mods").mkdir()
        self.real.mkdir(parents=True)
        (self.game / "Data").mkdir(parents=True)
        self.marker = {"schema": modops.DEDICATED_SCHEMA, "root": str(self.mo2), "root_id": modops.dedicated_root_id(self.mo2), "real_instance": str(self.real),
                       "portable_sha256": sha(b""), "program": modops.dedicated_program_manifest(self.mo2)}
        self.put(self.mo2 / "modops/dedicated-instance.json", json.dumps(self.marker))
        # the trial profile and its receipt, the exempt profile and its receipt
        self.lists = {"modlist.txt": "+A\r\n", "plugins.txt": "*A.esp\r\n", "loadorder.txt": "A.esp\r\n", "settings.ini": "[General]\r\nLocalSaves=true\r\n",
                      "Skyrim.ini": "[General]\r\nsLanguage=ENGLISH\r\n", "SkyrimCustom.ini": ""}
        for name, text in self.lists.items():
            self.put(self.profile / name, text)
        seeds = [{"name": n, "source": "seed", "bytes": len(self.lists[n].encode()), "sha256": sha(self.lists[n].encode())} for n in ("Skyrim.ini", "SkyrimCustom.ini")]
        self.receipt_doc = {"schema": "modops.new-modlist-install.v1", "install_id": IID, "trial": "Trial", "profile": {"name": TRIAL, "dir_id": [1, 2], "ini_files": seeds},
                            "catalogue": {"qualification": "automated-policy"}, "review": {"kind": "automated-policy", "trial_only": True}, "target": {"mo2": str(self.mo2)}}
        self.put(self.receipt, json.dumps(self.receipt_doc))
        self.old_profile = self.mo2 / "profiles" / OLD
        self.put(self.old_profile / "saves/old.ess", b"old save")
        self.put(self.old_profile / "settings.ini", self.lists["settings.ini"])
        self.old_receipt = self.mo2 / "modops/new-installs" / OLD_IID / "receipt.json"
        self.old_doc = {"schema": "modops.new-modlist-install.v1", "install_id": OLD_IID, "trial": "Old", "profile": {"name": OLD, "dir_id": [3, 4], "ini_files": []},
                        "catalogue": {"qualification": "automated-policy"}, "review": {"kind": "automated-policy", "trial_only": True}, "target": {"mo2": str(self.mo2)}}
        self.put(self.old_receipt, json.dumps(self.old_doc))
        # the formal saves and their baseline
        self.put(self.saves_root / "a.ess", b"formal save")
        self.put(self.baseline, json.dumps({"roots": [str(self.saves_root)], "count": 1, "files": [{"path": str(self.saves_root / "a.ess"), "sha256": sha(b"formal save")}]}))
        self.tmp.mkdir(parents=True, exist_ok=True)
        # the run folder with the pinned inputs
        self.put(self.run / ".modops-autopilot", RUN_MARKER_BYTES)
        self.put(self.run / "run.json", b"{}")
        self.out.parent.mkdir(parents=True)
        self.pinned = {n: self.put(self.prep / f"{n}.json", json.dumps({"pinned": n})) for n in ("plan", "candidates", "request", "facts")}
        self.sources = self.prep / "sources"
        self.put(self.sources / (sha(b"one") + ".json"), b'{"capture": 1}')
        self.set_status()
        self.write_inputs()
        self.save()

    def set_status(self, **edit):
        self.state["status"] = {"code_paths": {"observed_launch": {"configured": True, "honoured": True, "reason": "ENABLED"}},
                                "policy_sha256": sha(self.policy.read_bytes()), "consent_sha256": CONSENT_SHA, **edit}

    def row(self, path: Path) -> dict:
        data = path.read_bytes()
        return {"path": str(path), "bytes": len(data), "sha256": sha(data)}

    def inputs(self) -> dict:
        files = [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha(p.read_bytes())} for p in sorted(self.sources.iterdir())]
        audit = self.state["audit"]
        identity = os.lstat(self.old_profile)
        return {
            "schema": modops.QA_AUTOMATED_INPUTS_SCHEMA, **{n: self.row(p) for n, p in self.pinned.items()},
            "sources": {"dir": str(self.sources), "listing_sha256": modops.qa_automated_listing_sha256(files), "files": files},
            "audit": {"report_sha256": "0" * 64, "verdict": "LAUNCHABLE_INCOMPLETE" if audit["human"] else "LAUNCHABLE_PASS",
                      "findings": [{"code": c, "severity": s} for c, s in sorted({tuple(x) for x in audit["findings"]})], "human_codes": sorted(set(audit["human"]))},
            "dedicated": {"root": str(self.mo2), "root_id": self.marker["root_id"], "marker_sha256": sha((self.mo2 / "modops/dedicated-instance.json").read_bytes()),
                          "program_sha256": self.marker["program"]["sha256"], "real_instance": str(self.real)},
            "exempt": [{"profile": OLD, "receipt": f"modops/new-installs/{OLD_IID}/receipt.json", "receipt_sha256": sha(self.old_receipt.read_bytes()),
                        "dir_id": [str(identity.st_dev), str(identity.st_ino)]}],
            "rule_sha256": RULE_SHA, "game_data": str(self.game / "Data"),
            "mo2_ini": {"sha256": sha((self.mo2 / "ModOrganizer.ini").read_bytes()), "bytes": (self.mo2 / "ModOrganizer.ini").stat().st_size},
            "portable_sha256": sha(b""), "mo2_exe_sha256": sha(b"mo2 program"),
            "autonomy": {"policy_sha256": sha(self.policy.read_bytes()), "consent_sha256": CONSENT_SHA, "rule_sha256": RULE_SHA}}

    def write_inputs(self, edit=None, raw: bytes = None):
        doc = self.inputs()
        if edit is not None:
            edit(doc)
        self.doc = doc
        self.inputs_path.write_bytes(raw if raw is not None else canonical(doc))

    def save(self):
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")

    def case(self, args=None, env=None, drop_args=(), drop_env=()) -> dict:
        a = {"ProfileName": TRIAL, "OutDir": str(self.out), "FormalSavesBaseline": str(self.baseline), "TrialReceipt": str(self.receipt),
             "TrialAutomatedInputs": str(self.inputs_path), "PreauditTimeoutSec": 600, "ObserveSec": 1, "NoVision": True, "KeepLogs": True}
        e = {"MODOPS_MO2_ROOT": str(self.mo2), "MODOPS_GAME_DATA": str(self.game / "Data"), "MODOPS_LOCAL_SETTINGS": str(self.root / "none.json"),
             "MODOPS_PYTHON": sys.executable, "MODOPS_TRIAL_QA_JOB": JOB, "MODOPS_TRIAL_QA_JOB_VERSION": "1", "MODOPS_TRIAL_QA_SESSION": SESSION,
             "QA_TEST_STATE": str(self.state_path), "QA_TEST_EVENTS": str(self.events), "QA_TEST_MYGAMES": str(self.mygames), "TEMP": str(self.temp_dir), "TMP": str(self.temp_dir)}
        a.update(args or {})
        e.update(env or {})
        for name in drop_args:
            a.pop(name, None)
        for name in drop_env:
            e.pop(name, None)
        self.save()
        return {"script": str(self.script), "args": a, "env": e, "clear": list(MANAGED), "result": str(self.root / "outcome.json"), "world": self}


class Outcome:
    """What one scenario left behind: the driver's record, the text, the events, the output folder and the parsed documents."""

    def __init__(self, case):
        self.world = case["world"]
        record = json.loads(Path(case["result"]).read_text("utf-8"))
        self.exit, self.text, self.threw, self.ms = record["exit"], record["text"], record["threw"], record["ms"]
        w = self.world
        self.events = w.events.read_text("utf-8").splitlines() if w.events.is_file() else []
        marker_file = w.events.with_name(w.events.name + ".marker")
        self.marker_parents = marker_file.read_text("utf-8").splitlines() if marker_file.is_file() else []  # one line per marker call: the entries of the verdict's folder at the call
        self.out_exists = w.out.is_dir()
        self.files = sorted(p.name for p in w.out.iterdir()) if self.out_exists else []
        self.temp_left = sorted(p.name for p in w.temp_dir.iterdir()) if w.temp_dir.is_dir() else []  # what the producer left in its temp folder
        self.result = json.loads((w.out / "result.json").read_text("utf-8")) if (w.out / "result.json").is_file() else None
        self.manifest = json.loads((w.out / "evidence-manifest.json").read_text("utf-8")) if (w.out / "evidence-manifest.json").is_file() else None
        self.refusal = modops.tf_refusal_line(self.text)
        try:
            self.digest = modops.tf_evidence_line(self.text)
        except modops.ModopsError:
            self.digest = None

    def started(self) -> bool:
        return "start" in self.events


def run_batch(test, cases, timeout=900):
    """Every case in one Windows PowerShell 5.1 process; returns the Outcomes in order."""
    work = Path(tempfile.mkdtemp()).resolve()
    test.addCleanup(shutil.rmtree, work, ignore_errors=True)
    driver, listing = work / "driver.ps1", work / "cases.json"
    driver.write_bytes(b"\xef\xbb\xbf" + DRIVER.encode("utf-8"))
    listing.write_bytes(json.dumps([{k: v for k, v in c.items() if k != "world"} for c in cases]).encode("utf-8"))
    done = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(driver), str(listing)],
                          env=clean_env(), capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    test.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
    return [Outcome(c) for c in cases]


# ----------------------------------------------------------------------------------------------- the readers (pure Python)
BASE = {"skipped_screenshots_unfocused": 0, "skipped_screenshots_target_unavailable": 0, "skipped_screenshots_not_ready": 0, "profile": TRIAL,
        "started": "2026-10-09T00:00:00Z", "keep_running": False, "dialogs": [], "screenshots": [], "auto_frames_requested": False,
        "formal_saves_before": {"pass": True, "count": 1}}
LISTS = {"modlist.txt": HEX * 4, "plugins.txt": HEX * 4, "loadorder.txt": HEX * 4}
TEMPDIR = Path(tempfile.gettempdir())


def drive(*names) -> str:
    """An absolute drive path of this machine that nothing opens (the readers only compare it)."""
    return str(TEMPDIR.joinpath(*names))


def early(reason="OWNER_ACTIVE", passed=True):
    return {**BASE, "formal_saves_before": {"pass": passed, "count": 1}, "not_started": reason, "owner_idle_s": 12.5, "finished": "2026-10-09T00:00:01Z"}


def prestart(reason="STEAM_NOT_RUNNING", **extra):
    return {**early(reason), "profile_lists_sha256": dict(LISTS), "trial_binding": {"schema": modops.QA_BINDING_V2_SCHEMA}, **extra}


def started(**edit):
    doc = {**BASE, "profile_lists_sha256": dict(LISTS), "trial_binding": {"schema": modops.QA_BINDING_V2_SCHEMA}, "lifecycle_errors": [], "launch_record": drive("x", "id.json"),
           "finished": "2026-10-09T00:00:02Z", "screenshots_skipped": "NO_VISION_AUTOMATED", "stray_save_move": "SKIPPED_AUTOMATED", "pid": 4242, "creation_filetime": 1,
           "game_lineage": lineage_record(), "remaining": [], "game_stop": "closed", "game_exit_code": 0, "remaining_owned": [], "remaining_foreign": [],
           "remaining_unknown": [], "steam_in_job": [], "stray_save_files_moved": [], "formal_saves_after": {"pass": True, "count": 1, "added": [], "removed": [], "changed": []},
           "formal_root_new_files": [], "crash_logs": [], "vision": "UNAVAILABLE", "verdict": "FAIL"}
    doc.update(edit)
    return {k: v for k, v in doc.items() if v is not Ellipsis}


def refused(test, fn, *args, code=None):
    with test.assertRaises(modops.ModopsError) as caught:
        fn(*args)
    if code:
        test.assertEqual(caught.exception.code, "TRIALFEEDBACK_" + code)


def binding_v2():
    row = {"path": drive("x", "f"), "bytes": 3, "sha256": "a" * 64}
    return {"schema": modops.QA_BINDING_V2_SCHEMA, "mo2_root": drive("x", "mo2"), "receipt": {**row, "install_id": IID}, "profile": {"name": TRIAL, "dir_id": [1, 2]},
            "admission": None, "audit_report": dict(row), "native_record": {"path": row["path"], "sha256": row["sha256"]}, "formal_baseline": dict(row), "scenarios": [],
            "toolkit": {"tools/modops.py": dict(row), "scripts/runtime/qa_pilot.py": dict(row)}, "profile_lists_match_audit": True, "runtime_ready": False, "accepted": False,
            "authorizes_write": False, "note": "n", "automated_inputs": {"path": row["path"], "sha256": "b" * 64}, "preaudit": {"verdict": "LAUNCHABLE_INCOMPLETE", "blocking_codes": []},
            "exempt": [{"profile": OLD, "receipt": f"modops/new-installs/{OLD_IID}/receipt.json", "receipt_sha256": "c" * 64, "dir_id": ["1", "2"]}], "rule_sha256": RULE_SHA,
            "dedicated": {"root": drive("x", "mo2"), "root_id": ["1", "2"], "marker_sha256": "d" * 64, "program_sha256": "e" * 64, "portable_sha256": "f" * 64,
                          "mo2_ini": {"sha256": "1" * 64, "bytes": 5}, "mo2_exe_sha256": "2" * 64, "real_instance": drive("y", "real")}}


class AutomatedReaderTests(unittest.TestCase):
    """The explicit automated result variants (ASTRA-10), binding v2, the digest and refusal lines, the manifest and the pinned inputs: pure Python."""

    def test_the_four_variants_are_accepted_by_name(self):
        names = (modops.tf_result_automated_check(early()), modops.tf_result_automated_check(early("FORMAL_PRECHECK_FAILED", False)),
                 modops.tf_result_automated_check(prestart()), modops.tf_result_automated_check(started()))
        self.assertEqual(names, modops.QA_VARIANTS)
        self.assertEqual(set(early()), set(modops.TF_RESULT_OWNER) - {"trial_binding", "profile_lists_sha256"})
        for reason in modops.QA_PRESTART_NOT_STARTED[:4]:
            self.assertEqual(modops.tf_result_automated_check(prestart(reason)), "pre-start-not-started")
        failed = prestart("TRIAL_BINDING_FAILED", trial_binding_failure="x", trial_binding_reason="SEED_INI")
        self.assertEqual(modops.tf_result_automated_check(failed), "pre-start-not-started")
        early_failure = {k: v for k, v in failed.items() if k not in ("trial_binding", "profile_lists_sha256")}
        self.assertEqual(modops.tf_result_automated_check(early_failure), "pre-start-not-started")
        self.assertEqual(modops.tf_result_automated_check(prestart("OWNER_ACTIVE")), "pre-start-not-started")  # stored evidence of an earlier build; the producer no longer emits it
        refusal = started(pid=Ellipsis, creation_filetime=Ellipsis, verdict=Ellipsis, game_lineage=Ellipsis, startup_refusal="OWNER_PROCESS_RUNNING")
        self.assertEqual(modops.tf_result_automated_check(refusal), "started")

    def test_a_missing_required_key_an_unknown_key_or_a_wrong_type_refuses_every_variant(self):
        for doc in (early(), early("FORMAL_PRECHECK_FAILED", False), prestart(), started()):
            variant = modops.tf_result_automated_check(doc)
            for key in set(doc) & (set(modops.TF_AUTOMATED_EARLY) | set(modops.TF_AUTOMATED_STARTED_REQUIRED) | set(modops.TF_AUTOMATED_PRESTART_OPTIONAL)):
                if variant == "started" and key not in modops.TF_AUTOMATED_STARTED_REQUIRED:
                    continue
                with self.subTest(variant=variant, removed=key):
                    refused(self, modops.tf_result_automated_check, {k: v for k, v in doc.items() if k != key})
            with self.subTest(variant=variant, unknown=True):
                refused(self, modops.tf_result_automated_check, {**doc, "surprise": 1}, code="RESULT_UNMODELLED")
            for telemetry in ("frames", "scene", "formal_saves_handoff", "auto_frames_receipt", "loaded", "rejected"):
                with self.subTest(variant=variant, telemetry=telemetry):
                    refused(self, modops.tf_result_automated_check, {**doc, telemetry: 1}, code="RESULT_TELEMETRY")
            with self.subTest(variant=variant, screenshots=True):
                refused(self, modops.tf_result_automated_check, {**doc, "screenshots": ["screen.png"]})
        wrong = {"remaining_owned": "x", "remaining_foreign": [1], "remaining_unknown": ["a"] * 65, "steam_in_job": ["a"] * 17, "owner_input_at_s": -1, "game_lineage": {"pid": 321, "image": "skse64_loader.exe"},
                 "stray_save_move": "MOVED", "screenshots_skipped": "NO_VISION", "formal_unverified_reason": "SOON", "trial_binding_reason": "SOON", "game_stop": "killed",
                 "startup_refusal": "OTHER", "vision": [], "stray_save_files_moved": ["x"], "formal_saves_after": {"pass": 1}}
        for key, value in wrong.items():
            with self.subTest(wrong=key):
                refused(self, modops.tf_result_automated_check, started(**{key: value}, **({"formal_saves_after": Ellipsis} if key == "formal_unverified_reason" else {})))
        with self.subTest(wrong="owner_input_at_s bool"):
            refused(self, modops.tf_result_automated_check, started(owner_input_at_s=True))

    def test_an_unverifiable_formal_precheck_states_its_reason_in_the_early_variant_only(self):
        """F-xr-3: the formal-precheck failure may carry formal_unverified_reason, one of the reasons a pre-check can state; no other early form, no pre-start form and no unknown or
        post-check reason does."""
        self.assertEqual(modops.QA_FORMAL_PRECHECK_UNVERIFIED, ("FILE_LIMIT", "DEADLINE", "ERROR"))
        self.assertEqual(modops.TF_AUTOMATED_EARLY_OPTIONAL, ("formal_unverified_reason",))
        for reason in modops.QA_FORMAL_PRECHECK_UNVERIFIED:
            with self.subTest(reason=reason):
                doc = {**early("FORMAL_PRECHECK_FAILED", False), "formal_unverified_reason": reason}
                self.assertEqual(modops.tf_result_automated_check(doc), "formal-precheck-failure")
        proven = early("FORMAL_PRECHECK_FAILED", False)
        self.assertNotIn("formal_unverified_reason", proven)
        self.assertEqual(modops.tf_result_automated_check(proven), "formal-precheck-failure", "a proven change keeps the exact early key set")
        for label, doc in {"the reason of the post-check": {**proven, "formal_unverified_reason": "BASELINE_CHANGED"},
                           "an unknown reason": {**proven, "formal_unverified_reason": "SOON"},
                           "an owner refusal with a reason": {**early("OWNER_ACTIVE"), "formal_unverified_reason": "DEADLINE"},
                           "an owner refusal that did not pass, with a reason": {**early("OWNER_ACTIVE", False), "formal_unverified_reason": "DEADLINE"},
                           "a pre-start form with a reason": {**prestart(), "formal_unverified_reason": "DEADLINE"},
                           "a reason beside a passing pre-check": {**early("FORMAL_PRECHECK_FAILED", True), "formal_unverified_reason": "DEADLINE"}}.items():
            with self.subTest(label):
                refused(self, modops.tf_result_automated_check, doc)

    def test_boolean_false_is_accepted_only_for_the_formal_precheck_failure(self):
        refused(self, modops.tf_result_automated_check, early("OWNER_ACTIVE", False), code="RESULT_INVALID")
        refused(self, modops.tf_result_automated_check, early("FORMAL_PRECHECK_FAILED", True), code="RESULT_INVALID")
        refused(self, modops.tf_result_automated_check, {**prestart(), "formal_saves_before": {"pass": False, "count": 1}}, code="RESULT_INVALID")
        refused(self, modops.tf_result_automated_check, started(formal_saves_before={"pass": False, "count": 1}), code="RESULT_INVALID")
        refused(self, modops.tf_result_automated_check, prestart("FORMAL_PRECHECK_FAILED"), code="RESULT_INVALID")  # that reason belongs to the early variant only
        refused(self, modops.tf_result_automated_check, {**early("FORMAL_PRECHECK_FAILED", False), "dialogs": [{"at_s": 1, "text": "x"}]}, code="RESULT_INVALID")

    def test_impossible_combinations_refuse(self):
        cases = {
            "binding failure without its text": prestart("TRIAL_BINDING_FAILED", trial_binding_reason="SEED_INI"),
            "binding text on another reason": prestart("STEAM_NOT_RUNNING", trial_binding_failure="x", trial_binding_reason="OTHER"),
            "failure with a binding but no lists": {k: v for k, v in prestart("TRIAL_BINDING_FAILED", trial_binding_failure="x", trial_binding_reason="OTHER").items()
                                                    if k != "profile_lists_sha256"},
            "binding without the lists": {k: v for k, v in prestart().items() if k != "profile_lists_sha256"},
            "refusal after the binding without it": {k: v for k, v in prestart().items() if k != "trial_binding"},
            "both formal results": started(formal_unverified_reason="ERROR"),
            "startup refusal with a game": started(startup_refusal="OWNER_PROCESS_RUNNING"),
            "game lineage without a game": started(pid=Ellipsis, creation_filetime=Ellipsis, verdict=Ellipsis, game_lineage=lineage_record()),
            "owner idle in a started result": started(owner_idle_s=1.0),
            "hwnd in a started result": started(hwnd="0x7B"),
            "unknown reason": early("SOON"),
        }
        for label, doc in cases.items():
            with self.subTest(label):
                refused(self, modops.tf_result_automated_check, doc)
        for reason in ("TRIAL_BINDING_FAILED", "FORMAL_PRECHECK_FAILED"):
            with self.subTest(early=reason):
                refused(self, modops.tf_result_automated_check, early(reason))

    def test_the_shared_tables_model_no_automated_only_form(self):
        """The legacy result reader is removed; what made it refuse each automated-only form stays pinned on the tables it consulted: the key is a telemetry key or is
        absent from the shared TF_RESULT_TYPES, the legacy value types refuse the odd game_stop, a not_started reason other than OWNER_ACTIVE and an unpassed early pre-check."""
        legacy = {**BASE, "lifecycle_errors": [], "launch_record": drive("x"), "profile_lists_sha256": dict(LISTS), "trial_binding": {}}
        self.assertTrue(all(key in modops.TF_RESULT_TYPES and modops.TF_RESULT_TYPES[key](value) for key, value in legacy.items()))
        self.assertFalse([key for key in modops.TF_RESULT_COMMON if key not in legacy])
        for key in ("remaining_owned", "remaining_foreign", "remaining_unknown", "steam_in_job", "stray_save_move", "screenshots_skipped", "owner_input_at_s", "game_lineage",
                    "startup_refusal", "formal_unverified_reason", "trial_binding_reason", "trial_binding_failure"):
            with self.subTest(key=key):
                self.assertTrue(key in modops.TF_TELEMETRY or key not in modops.TF_RESULT_TYPES, key)
        self.assertFalse(modops.TF_RESULT_TYPES["game_stop"]("untouched"))
        for reason in ("OWNER_PROCESS_RUNNING", "STEAM_NOT_RUNNING", "SESSION_LOCKED", "TRIAL_BINDING_FAILED", "FORMAL_PRECHECK_FAILED"):
            with self.subTest(early=reason):
                self.assertFalse(modops.TF_RESULT_TYPES["not_started"](early(reason)["not_started"]), reason)
        self.assertTrue(modops.TF_RESULT_TYPES["not_started"](early("OWNER_ACTIVE")["not_started"]))
        self.assertFalse(modops.TF_RESULT_TYPES["formal_saves_before"](early("OWNER_ACTIVE", False)["formal_saves_before"]))
        v1 = {k: v for k, v in binding_v2().items() if k in modops.TF_BINDING_KEYS}
        v1.update(schema="modops.qa-trial-binding.v1")
        modops.tf_binding(v1)
        refused(self, modops.tf_binding, binding_v2(), code="BINDING_INVALID")
        refused(self, modops.tf_binding_v2, v1, code="BINDING_INVALID")
        # P-L0F0 (MIN-2b): -TrialAdmission is gone, so the key stays in the document but only as null; a v1 binding that names an admission is refused, valid row or not
        refused(self, modops.tf_binding, dict(v1, admission=dict(v1["audit_report"])), code="BINDING_INVALID")
        refused(self, modops.tf_binding, dict(v1, admission={"path": "x"}), code="BINDING_INVALID")
        self.assertIn("admission", modops.TF_BINDING_KEYS)

    def test_binding_v2_is_exact(self):
        modops.tf_binding_v2(binding_v2())
        edits = {
            "admission": lambda b: b.update(admission=dict(b["audit_report"])),
            "scenarios": lambda b: b["scenarios"].append({"path": b["audit_report"]["path"], "sha256": "a" * 64, "output_stem": "scenario"}), "schema": lambda b: b.update(schema="modops.qa-trial-binding.v1"),
            "extra key": lambda b: b.update(extra=1), "inputs": lambda b: b["automated_inputs"].update(sha256="x"), "inputs key": lambda b: b["automated_inputs"].update(bytes=1),
            "blocked": lambda b: b["preaudit"].update(verdict="BLOCKED"), "blocking codes": lambda b: b["preaudit"].update(blocking_codes=["X"]),
            "exempt unsorted": lambda b: b.update(exempt=[b["exempt"][0], {**b["exempt"][0], "profile": "A -nm-0f0e0d0c0b0a"}]),
            "exempt receipt": lambda b: b["exempt"][0].update(receipt="x.json"), "exempt dir id": lambda b: b["exempt"][0].update(dir_id=[1, 2]),
            "rule": lambda b: b.update(rule_sha256="G" * 64), "dedicated key": lambda b: b["dedicated"].pop("program_sha256"), "root id": lambda b: b["dedicated"].update(root_id=["01", "2"]),
            "root": lambda b: b["dedicated"].update(root="relative"), "ini": lambda b: b["dedicated"]["mo2_ini"].update(bytes=1 << 21), "exe": lambda b: b["dedicated"].update(mo2_exe_sha256="x"),
            "v1 part": lambda b: b["receipt"].update(install_id="short"), "flags": lambda b: b.update(accepted=True),
        }
        for label, edit in edits.items():
            doc = binding_v2()
            edit(doc)
            with self.subTest(label):
                refused(self, modops.tf_binding_v2, doc, code="BINDING_INVALID")

    def test_the_digest_line_is_found_exactly_once_among_other_output(self):
        line = f"modops-trial-evidence-v1 session={SESSION} manifest_sha256={'a' * 64} manifest_bytes=1088 exit=1"
        want = {"session": SESSION, "manifest_sha256": "a" * 64, "manifest_bytes": 1088, "exit": 1}
        for text in (line, line + "\n", "owned-job-membership: x\nWARNING: y\n" + line + "\r\ntrailing child output\n", "\n\n" + line + "\r\n"):
            self.assertEqual(modops.tf_evidence_line(text), want)
        for label, text in {"none": "nothing here\n", "twice": line + "\n" + line + "\n", "indented": " " + line, "exit 2": line.replace("exit=1", "exit=2"),
                            "short hash": line.replace("a" * 64, "a" * 63), "upper hash": line.replace("a" * 64, "A" * 64), "leading zero": line.replace("=1088", "=01088"),
                            "non-ascii": line + "é", "extra field": line + " x=1", "session": line.replace(SESSION, "z" * 32)}.items():
            with self.subTest(label):
                refused(self, modops.tf_evidence_line, text, code="EVIDENCE_LINE")
        self.assertEqual(modops.tf_refusal_line("a\nmodops-trial-refused-v1 reason=MARKER_BINDING\r\n"), "MARKER_BINDING")
        self.assertIsNone(modops.tf_refusal_line("nothing\n"))
        for text in ("modops-trial-refused-v1 reason=SOON\n", "modops-trial-refused-v1 reason=ARGS\nmodops-trial-refused-v1 reason=ARGS\n", "modops-trial-refused-v1 reason=args\n"):
            refused(self, modops.tf_refusal_line, text, code="EVIDENCE_LINE")

    def test_the_manifest_shape(self):
        good = {"schema": modops.QA_EVIDENCE_SCHEMA, "session": SESSION, "exit": 4, "files": [{"name": "a.json", "bytes": 1, "sha256": "a" * 64}, {"name": "b.json", "bytes": 2, "sha256": "b" * 64}],
                "dirs": [], "unreadable": []}
        self.assertIsNone(modops.tf_evidence_manifest_problem(good, SESSION))
        edits = {"KEYS": lambda d: d.update(extra=1), "SESSION": lambda d: d.update(session="x"), "EXIT": lambda d: d.update(exit=2), "FILES": lambda d: d["files"][0].update(sha256="x"),
                 "ORDER": lambda d: d["files"].reverse(), "LISTS": lambda d: d.update(dirs="x")}
        for want, edit in edits.items():
            doc = json.loads(json.dumps(good))
            edit(doc)
            with self.subTest(want):
                self.assertEqual(modops.tf_evidence_manifest_problem(doc), want)
        twice = json.loads(json.dumps(good))
        twice["files"][1]["name"] = "A.json"
        self.assertEqual(modops.tf_evidence_manifest_problem(twice), "ORDER")
        self.assertEqual(modops.tf_evidence_manifest_problem(good, "f" * 32), "SESSION")

    def test_the_pinned_inputs_shape(self):
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        world = World(base, "w")
        doc = world.inputs()
        self.assertIsNone(modops.qa_automated_inputs_problem(doc))
        for key in doc:
            copy = json.loads(json.dumps(doc))
            del copy[key]
            with self.subTest(removed=key):
                self.assertEqual(modops.qa_automated_inputs_problem(copy), "KEYS")
        for label, (want, edit) in INPUT_EDITS.items():
            copy = json.loads(json.dumps(doc))
            edit(copy)
            with self.subTest(label):
                self.assertEqual(modops.qa_automated_inputs_problem(copy), want)


INPUT_EDITS = {
    "extra key": ("KEYS", lambda d: d.update(extra=1)), "schema": ("SCHEMA", lambda d: d.update(schema="x")),
    "plan bytes bool": ("PLAN", lambda d: d["plan"].update(bytes=True)), "candidates hash": ("CANDIDATES", lambda d: d["candidates"].update(sha256="A" * 64)),
    "request key": ("REQUEST", lambda d: d["request"].update(extra=1)), "facts path": ("FACTS", lambda d: d["facts"].update(path="relative")),
    "sources digest": ("SOURCES", lambda d: d["sources"].update(listing_sha256="0" * 64)), "sources name": ("SOURCES", lambda d: d["sources"]["files"][0].update(name="x.json")),
    "sources unsorted": ("SOURCES", lambda d: d["sources"]["files"].extend([{"name": "f" * 64 + ".json", "bytes": 1, "sha256": "a" * 64}, {"name": "e" * 64 + ".json", "bytes": 1, "sha256": "a" * 64}])),
    "audit verdict": ("AUDIT", lambda d: d["audit"].update(verdict="BLOCKED")), "audit finding": ("AUDIT", lambda d: d["audit"]["findings"][0].update(severity="note")),
    "audit unsorted": ("AUDIT", lambda d: d["audit"]["findings"].reverse()), "audit human": ("AUDIT", lambda d: d["audit"].update(human_codes=["AUDIT_B", "AUDIT_A"])),
    "dedicated root id": ("DEDICATED", lambda d: d["dedicated"].update(root_id=[1, 2])), "dedicated key": ("DEDICATED", lambda d: d["dedicated"].update(extra=1)),
    "exempt row": ("EXEMPT", lambda d: d["exempt"][0].update(receipt="x")), "exempt many": ("EXEMPT", lambda d: d.update(exempt=d["exempt"] * 2)),
    "rule": ("RULE_SHA256", lambda d: d.update(rule_sha256="x")), "game data": ("GAME_DATA", lambda d: d.update(game_data="relative")),
    "ini": ("MO2_INI", lambda d: d["mo2_ini"].update(bytes=-1)), "portable": ("HASHES", lambda d: d.update(portable_sha256="x")),
    "exe": ("HASHES", lambda d: d.update(mo2_exe_sha256=None)), "autonomy": ("AUTONOMY", lambda d: d["autonomy"].update(rule_sha256="a" * 64)),
    "autonomy hash": ("AUTONOMY", lambda d: d["autonomy"].update(consent_sha256="x")),
}


# ---------------------------------------------------------------------------------------------- the producer, scenario by scenario
class BatchCase(unittest.TestCase):
    """A class whose scenarios all run in one PowerShell process during setUpClass; each test judges some of the outcomes."""
    LABELS = ()

    @classmethod
    def run_scenarios(cls, scenarios):
        cls.base = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.base, ignore_errors=True)
        cls.scenarios = {}
        cases = []
        for label, setup, case in scenarios(cls.base):
            cls.scenarios[label] = len(cases)
            cases.append(case)
        work = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, work, ignore_errors=True)
        driver, listing = work / "driver.ps1", work / "cases.json"
        driver.write_bytes(b"\xef\xbb\xbf" + DRIVER.encode("utf-8"))
        listing.write_bytes(json.dumps([{k: v for k, v in c.items() if k != "world"} for c in cases]).encode("utf-8"))
        done = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(driver), str(listing)],
                              env=clean_env(), capture_output=True, encoding="utf-8", errors="replace", timeout=900)
        if done.returncode != 0:
            raise AssertionError(done.stdout[-2000:] + done.stderr[-2000:])
        cls.outcomes = {label: Outcome(cases[index]) for label, index in cls.scenarios.items()}

    def out(self, label):
        return self.outcomes[label]

    def assertMarkerVerdictInTemp(self, label):
        """MARKER-FIX-1: the one marker call of the scenario (None of them: False) was given `--json <TEMP>\\modops-qa-<session>-<32 hex>.json`, a file directly in the temp folder and outside the
        run folder; the producer had created nothing in that folder when it made the call (the CLI checks the destination before it writes anything); and nothing is left behind, whatever the
        validator did (a crash, no verdict, a malformed one, a refusal)."""
        out = self.out(label)
        calls = [e for e in out.events if e.startswith("modops autopilot")]
        if not calls:
            return False
        self.assertEqual(len(calls), 1, label)
        target = Path(calls[0].rsplit(" --json ", 1)[1])
        self.assertEqual(os.path.normcase(os.path.realpath(target.parent)), os.path.normcase(os.path.realpath(out.world.temp_dir)), label)
        self.assertRegex(target.name, "^modops-qa-" + SESSION + "-[0-9a-f]{32}\\.json$", label)
        self.assertFalse(os.path.normcase(str(target)).startswith(os.path.normcase(str(out.world.run)) + os.sep), label)
        self.assertEqual(out.marker_parents, [""], label)  # the folder of the verdict was empty at the call: no file, no folder made before the CLI could judge the path
        self.assertEqual(out.temp_left, [], label)
        self.assertEqual([p.name for p in out.world.run.glob("work/qa-marker-*")], [], label)
        return True

    def assertRefused(self, label, reason, folder=False):
        out = self.out(label)
        self.assertEqual((out.exit, out.refusal, out.out_exists, out.started(), out.digest), (1, reason, folder, False, None), label + "\n" + out.text[-900:])
        self.assertEqual(out.text.count(modops.QA_REFUSAL_PREFIX), 1, label)
        self.assertEqual(out.text.strip().splitlines()[-1], f"{modops.QA_REFUSAL_PREFIX} reason={reason}", label)
        self.assertIsNone(out.threw, label)

    def assertEvidence(self, label, variant, code):
        """The output folder exists: the result is that explicit variant, the manifest lists exactly the folder and the digest line, last, binds it."""
        out = self.out(label)
        w = out.world
        self.assertIsNone(out.threw, label)
        self.assertEqual(out.exit, code, label + "\n" + out.text[-900:])
        self.assertIsNotNone(out.result, label)
        self.assertEqual(modops.tf_result_automated_check(out.result), variant, label)
        raw = (w.out / "evidence-manifest.json").read_bytes()
        self.assertEqual(out.digest, {"session": SESSION, "manifest_sha256": sha(raw), "manifest_bytes": len(raw), "exit": code}, label)
        self.assertEqual(out.text.strip().splitlines()[-1].strip(), f"modops-trial-evidence-v1 session={SESSION} manifest_sha256={sha(raw)} manifest_bytes={len(raw)} exit={code}", label)
        self.assertIsNone(modops.tf_evidence_manifest_problem(out.manifest, SESSION), label)
        on_disk = sorted((p.name, p.stat().st_size, sha(p.read_bytes())) for p in w.out.iterdir() if p.name != "evidence-manifest.json")
        self.assertEqual(sorted((f["name"], f["bytes"], f["sha256"]) for f in out.manifest["files"]), on_disk, label)
        self.assertEqual((out.manifest["dirs"], out.manifest["unreadable"], out.manifest["exit"]), ([], [], code), label)
        return out

    def assertBindingFailure(self, label, reason, code=1):
        out = self.assertEvidence(label, "pre-start-not-started", code)
        self.assertEqual((out.result["not_started"], out.result["trial_binding_reason"]), ("TRIAL_BINDING_FAILED", reason), label + " " + out.result["trial_binding_failure"])
        self.assertNotIn("start", out.events, label)
        self.assertNotIn("stop", out.events, label)
        return out


def add_scenario(items, base, label, setup=None, **case):
    """One scenario: a fresh world, the setup applied to it, and the driver case; a value of `case` may be a function of the world."""
    world = World(base, f"w{len(items):02d}")
    if setup is not None:
        setup(world)
    items.append((label, setup, world.case(**{k: (v(world) if callable(v) else v) for k, v in case.items()})))
    return world


def junction(link: Path, target: Path):
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise unittest.SkipTest("cannot create a junction: " + done.stderr.strip())


def bad_inputs(edit):
    return lambda w: w.write_inputs(edit)


def write_raw_inputs(raw_for):
    return lambda w: w.write_inputs(raw=raw_for(w))


def refusal_scenarios(base):
    items = []

    def add(label, setup=None, **case):
        return add_scenario(items, base, label, setup, **case)
    for name, args in {"pilot": {"Pilot": "x"}, "scene": {"Scene": "x"}, "autoframes": {"AutoFrames": True},
                       "keeprunning": {"KeepRunning": True}, "installreport": {"InstallReport": "x"}, "frames": {"Frames": "x"}, "shot": {"ShotEverySec": 5}}.items():
        add("args forbidden " + name, args=args)
    add("args no NoVision", drop_args=("NoVision",))
    add("args no KeepLogs", drop_args=("KeepLogs",))
    add("args no receipt", drop_args=("TrialReceipt",))
    add("args no baseline", drop_args=("FormalSavesBaseline",))
    add("args no preaudit timeout", drop_args=("PreauditTimeoutSec",))
    for value in (0, 601):
        add(f"args preaudit {value}", args={"PreauditTimeoutSec": value})
    for value in (0, 121):
        add(f"args observe {value}", args={"ObserveSec": value})
    # Owner decision 2026-10-18: the automated mode reads no idle threshold, so whatever MODOPS_QA_IDLE_S holds (nothing, a low, a malformed or the old minimum) changes nothing:
    # each call passes every gate up to the next refusal, which here is COVERAGE.
    for value in ("599.9", "NaN", "soon", "0", "600"):
        add("threshold " + value, lambda w: (w.mo2 / "profiles/Other/saves").mkdir(parents=True), env={"MODOPS_QA_IDLE_S": value})
    add("threshold absent", lambda w: (w.mo2 / "profiles/Other/saves").mkdir(parents=True))
    # PLAN-S5a-R4 2.3 order: the contract, the marker binding, the inputs, the authorization, the dedicated assertions, then the game data. Each case also lacks the
    # threshold (or holds a bad one), and must still be refused by its own gate.
    gone = base / "elsewhere"
    for label, setup, case in (
            ("args", None, {"args": {"Scene": "x"}, "drop_env": ("MODOPS_QA_IDLE_S",)}),
            ("contract", lambda w: w.state.update(contract="absent"), {"drop_env": ("MODOPS_QA_IDLE_S",)}),
            ("contract and a malformed threshold", lambda w: w.state.update(contract="absent"), {"env": {"MODOPS_QA_IDLE_S": "NaN"}}),
            ("marker", lambda w: w.state.update(marker={"exit": 1, "doc": {"ok": False, "problem": "RUN_FOREIGN"}}), {"env": {"MODOPS_QA_IDLE_S": "599"}}),
            ("marker and a malformed threshold", lambda w: w.state.update(marker={"crash": True}), {"env": {"MODOPS_QA_IDLE_S": "soon"}}),
            ("inputs", lambda w: w.inputs_path.unlink(), {"drop_env": ("MODOPS_QA_IDLE_S",)}),
            ("disabled", lambda w: w.state["status"]["code_paths"]["observed_launch"].update(honoured=False), {"drop_env": ("MODOPS_QA_IDLE_S",)}),
            ("dedicated", lambda w: (w.mo2 / "ModOrganizer.exe").write_bytes(b"other program"), {"env": {"MODOPS_QA_IDLE_S": "599"}}),
            ("game data", None, {"env": {"MODOPS_GAME_DATA": str(gone)}, "drop_env": ("MODOPS_QA_IDLE_S",)})):
        add("order " + label, setup, **case)
    add("contract absent", lambda w: w.state.update(contract="absent"))
    add("contract partial", lambda w: w.state.update(contract="partial"))
    add("contract not in the job", lambda w: w.state.update(job_member=False))
    add("contract outdir", args=lambda w: {"OutDir": str(w.out.parent / ("trial-launch-" + "f" * 32))})
    add("contract no session", drop_env=("MODOPS_TRIAL_QA_SESSION",))
    for label, spec in {"foreign": {"exit": 1, "doc": {"ok": False, "problem": "RUN_FOREIGN"}}, "crash": {"crash": True}, "nowrite": {"nowrite": True}, "raw": {"raw": "not json"},
                        "session": {"doc": {"session": "f" * 32}}, "problem": {"exit": 0, "doc": {"problem": "STALE"}}, "mode": {"doc": {"mode": "interrupted"}},
                        "exit three": {"exit": 3}, "ok int": {"exit": 0, "doc": {"ok": 1}}, "ok false": {"exit": 0, "doc": {"ok": False}}, "extra key": {"doc": {"extra": 1}}}.items():
        add("marker " + label, lambda w, spec=spec: w.state.update(marker=spec))
    add("marker no run marker", lambda w: (w.run / ".modops-autopilot").unlink())
    add("marker two run markers", lambda w: w.put(w.root / ".modops-autopilot", RUN_MARKER_BYTES))  # one above the run: the nearest is the right folder, the pair is still ambiguous
    add("marker run marker changed", lambda w: w.put(w.run / ".modops-autopilot", b"another" + chr(10).encode()))
    add("marker outdir elsewhere", lambda w: (w.root / "elsewhere").mkdir(), args=lambda w: {"OutDir": str(w.root / "elsewhere" / f"trial-launch-{SESSION}")})

    def temp_in_the_data_root(w):
        """MARKER-FIX-1: the user's TEMP lies inside the launcher's data root, <Local>\\SkyrimModOps. The stub refuses the destination the way the CLI's dedicated_output_check does, before it
        writes anything; the producer must not have made a file or a folder there."""
        data = w.root / "Local" / "SkyrimModOps"
        w.temp_dir = data / "Temp"
        w.temp_dir.mkdir(parents=True)
        w.state["marker_guard"] = str(data)
    add("marker temp inside the data root", temp_in_the_data_root)
    add("inputs missing", lambda w: w.inputs_path.unlink())
    add("inputs not json", write_raw_inputs(lambda w: b"not json"))
    add("inputs duplicate key", write_raw_inputs(lambda w: b'{"schema":"modops.qa-trial-automated-inputs.v1",' + canonical(w.inputs())[1:]))
    add("inputs extra key", bad_inputs(lambda d: d.update(extra=1)))
    add("inputs rule mismatch", bad_inputs(lambda d: d["autonomy"].update(rule_sha256="a" * 64)))
    add("inputs game data", env={"MODOPS_GAME_DATA": str(base / "elsewhere")})
    add("inputs pinned file changed", lambda w: w.pinned["request"].write_bytes(b'{"pinned": "other"}'))
    add("inputs source changed", lambda w: next(w.sources.iterdir()).write_bytes(b'{"capture": 2}'))
    add("inputs source added", lambda w: w.put(w.sources / ("f" * 64 + ".json"), b"{}"))
    for label, edit in {"not honoured": lambda s: s["code_paths"]["observed_launch"].update(honoured=False), "no field": lambda s: s["code_paths"].pop("observed_launch"),
                        "policy digest": lambda s: s.update(policy_sha256="a" * 64),
                        "consent revoked": lambda s: s.update(consent_sha256="b" * 64)}.items():
        def setup(w, edit=edit):
            edit(w.state["status"])
        add("policy " + label, setup)
    add("policy exit two", lambda w: w.state.update(status_exit=2))
    add("policy file changed", lambda w: w.policy.write_bytes(w.policy.read_bytes() + b" "))
    add("policy rule document changed", lambda w: (w.checkout / "docs/development/dedicated-instance-exemption.md").write_bytes(RULE_DOC.read_bytes() + b" "))

    def other_rule_key(w):
        w.policy.write_bytes(json.dumps({"schema": "stub", "observed_launch_exemption_rule_sha256": "a" * 64}).encode())
        w.set_status()
        w.write_inputs()
    add("policy rule key", other_rule_key)
    add("dedicated root", None, env=lambda w: {"MODOPS_MO2_ROOT": str(w.real)})
    add("dedicated marker bytes", lambda w: (w.mo2 / "modops/dedicated-instance.json").write_bytes((w.mo2 / "modops/dedicated-instance.json").read_bytes() + b" "))
    add("dedicated ini", lambda w: (w.mo2 / "ModOrganizer.ini").write_bytes(b"[General]\r\n"))
    add("dedicated portable", lambda w: (w.mo2 / "portable.txt").write_bytes(b"x"))
    add("dedicated exe", lambda w: (w.mo2 / "ModOrganizer.exe").write_bytes(b"other program"))
    add("dedicated root id", bad_inputs(lambda d: d["dedicated"].update(root_id=["1", "2"])))
    add("coverage other profile", lambda w: (w.mo2 / "profiles/Other/saves").mkdir(parents=True))
    add("coverage no exempt list", bad_inputs(lambda d: d.update(exempt=[])))
    add("coverage exempt receipt changed", lambda w: w.old_receipt.write_bytes(w.old_receipt.read_bytes() + b" "))
    add("coverage exempt profile is the qa profile", lambda w: w.put(w.checkout / "config/modops-rules.json", json.dumps({"schema": "modops.rules.v1", "formal_profile": "x", "qa_profile": OLD})))
    add("coverage no local saves", lambda w: w.put(w.profile / "settings.ini", "[General]\r\nLocalSaves=false\r\n"))
    add("coverage trial saves covered", lambda w: w.put(w.baseline, json.dumps({"roots": [str(w.saves_root), str(w.profile / "saves")], "count": 1,
                                                                                "files": [{"path": str(w.saves_root / "a.ess"), "sha256": sha(b"formal save")}]})))
    add("path outdir not fresh", lambda w: w.put(w.out / "stale.txt", b"x"))
    add("path baseline root relative", lambda w: w.put(w.baseline, json.dumps({"roots": ["relative"], "count": 0, "files": []})))
    # C1 (SX1 repair 1): the toolkit binding requires the System-One client and the calibration module it loads; a checkout without one is not an early start
    add("path toolkit file missing: system_one_client.py", lambda w: (w.checkout / "tools/system_one_client.py").unlink())
    add("path toolkit file missing: system_one.py", lambda w: (w.checkout / "tools/system_one.py").unlink())
    add("path toolkit file missing: font_coverage.py", lambda w: (w.checkout / "tools/font_coverage.py").unlink())  # the check itself: an older name is still required
    return items


class AutomatedRefusalTests(BatchCase):
    """Every refusal before the output folder exists: one line, exit 1, no output folder, nothing started."""

    @classmethod
    def setUpClass(cls):
        cls.run_scenarios(refusal_scenarios)

    def labels(self, prefix):
        return [label for label in self.scenarios if label.startswith(prefix)]

    def test_arguments(self):
        for label in self.labels("args "):
            with self.subTest(label):
                self.assertRefused(label, "ARGS")

    def test_no_idle_threshold_is_judged_whatever_the_variable_holds(self):
        """Owner decision 2026-10-18: no value of MODOPS_QA_IDLE_S (or none) is refused for itself; each call reaches the COVERAGE gate."""
        self.assertEqual(len(self.labels("threshold ")), 6)
        for label in self.labels("threshold "):
            with self.subTest(label):
                self.assertRefused(label, "COVERAGE")
        self.assertNotIn("IDLE_THRESHOLD", modops.QA_REFUSAL_REASONS)

    def test_the_gates_are_judged_in_the_plan_order(self):
        """An automated call that fails an earlier gate is refused by that gate, whatever MODOPS_QA_IDLE_S holds (a missing, malformed or low value included)."""
        expected = {"order args": "ARGS", "order contract": "CONTRACT", "order contract and a malformed threshold": "CONTRACT", "order marker": "MARKER_BINDING",
                    "order marker and a malformed threshold": "MARKER_BINDING", "order inputs": "INPUTS", "order disabled": "DISABLED", "order dedicated": "DEDICATED",
                    "order game data": "INPUTS"}
        self.assertEqual(set(expected), set(self.labels("order ")))
        for label, reason in expected.items():
            with self.subTest(label):
                self.assertRefused(label, reason)

    def test_contract(self):
        for label in self.labels("contract "):
            with self.subTest(label):
                self.assertRefused(label, "CONTRACT")

    def test_marker_binding(self):
        for label in self.labels("marker "):
            with self.subTest(label):
                self.assertRefused(label, "MARKER_BINDING")
        good = [e for e in self.out("marker foreign").events if e.startswith("modops autopilot")]
        self.assertEqual(len(good), 1)
        world = self.out("marker foreign").world
        self.assertEqual(good[0].split(" ")[0:3], ["modops", "autopilot", "--verify-launch-marker"])
        self.assertIn(f"--session {SESSION}", good[0])
        self.assertIn(str(world.run), good[0])

    def test_the_marker_verdict_is_a_new_file_of_the_temp_folder_never_in_the_run_folder(self):
        """MARKER-FIX-1: modops refuses a dedicated-instance output anywhere inside %LOCALAPPDATA%\\SkyrimModOps, where the launcher keeps every run (QS5 attempt 3: MARKER_BINDING after
        1.6 s). The producer passes `--json <TEMP>\\modops-qa-<session>-<32 hex>.json` in every scenario that reaches the validator, makes nothing before the call and leaves nothing after it."""
        seen = sum(1 for label in self.scenarios if self.assertMarkerVerdictInTemp(label))
        self.assertGreaterEqual(seen, 20)

    def test_a_temp_folder_inside_the_launcher_data_root_is_refused_and_the_producer_created_nothing_there(self):
        """MARKER-FIX-1 (Astra A1): with TEMP inside <Local>\\SkyrimModOps the producer still passes a plain new file path to the CLI, whose dedicated_output_check refuses it before any write:
        the REAL check is run on the very path the producer gave, in the fake launcher layout of this scenario, and the producer made neither a file nor a folder in that data root."""
        label = "marker temp inside the data root"
        self.assertRefused(label, "MARKER_BINDING")
        self.assertTrue(self.assertMarkerVerdictInTemp(label))  # empty at the call and afterwards
        out = self.out(label)
        w = out.world
        data = w.root / "Local" / "SkyrimModOps"
        target = Path(next(e for e in out.events if e.startswith("modops autopilot")).rsplit(" --json ", 1)[1])
        self.assertEqual(target.parent, data / "Temp")
        self.assertEqual(sorted(str(p.relative_to(data)) for p in data.rglob("*")), ["Temp"])  # nothing in the data root but the TEMP folder this test made
        (w.checkout / "private-evidence").mkdir(exist_ok=True)
        with launcher_machine_patches(w.root / "Local", w.root / "Roaming", w.root / "Docs", w.root / "no-settings.json", w.mo2, w.real, w.game / "Data", w.baseline, w.checkout):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.dedicated_output_check(target, w.mo2)
        self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE")
        self.assertIn("the local settings folder", str(caught.exception))
        self.assertFalse(target.exists())

    def test_inputs(self):
        for label in self.labels("inputs "):
            with self.subTest(label):
                self.assertRefused(label, "INPUTS")

    def test_policy(self):
        for label in self.labels("policy "):
            with self.subTest(label):
                self.assertRefused(label, "DISABLED")

    def test_dedicated_instance(self):
        for label in self.labels("dedicated "):
            with self.subTest(label):
                self.assertRefused(label, "DEDICATED")

    def test_coverage_and_paths(self):
        for label in self.labels("coverage "):
            with self.subTest(label):
                self.assertRefused(label, "COVERAGE")
        for label in self.labels("path "):
            with self.subTest(label):
                self.assertRefused(label, "PATH", folder=label in ("path outdir not fresh",))

    def test_no_refusal_starts_runs_the_audit_or_leaves_a_temporary_file(self):
        for label in self.scenarios:
            out = self.out(label)
            self.assertNotIn("start", out.events, label)
            self.assertFalse(any(e.startswith("modops audit-new-trial") or e.startswith("modops qa-verdict") for e in out.events), label)
            self.assertEqual([p.name for p in out.world.run.glob("work/qa-*.json")], [], label)  # the temporary status and verdict files are removed
        self.assertEqual(len([e for e in self.out("policy not honoured").events if e.startswith("modops autonomy-status")]), 1)


def append_to(path: Path, text: str) -> dict:
    return {"append": str(path), "text": text}


def during_audit(*actions):
    """The setup of a scenario in which the stub pre-audit changes things on disk after it wrote its report (a drift DURING the audit)."""
    def setup(w):
        w.state["audit"]["after"] = [a(w) if callable(a) else a for a in actions]
    return setup


def binding_scenarios(base):
    items = []

    def add(label, setup=None, **case):
        return add_scenario(items, base, label, setup, **case)
    add("formal changed", lambda w: w.put(w.saves_root / "a.ess", b"changed"))
    add("formal changed and owner active", lambda w: (w.put(w.saves_root / "a.ess", b"changed"), w.state.update(idle_first=100)))
    add("formal unverified", lambda w: w.state.update(formal_max_files=0))
    add("formal deadline", lambda w: w.state.update(formal_seconds=0))
    add("formal error", lambda w: w.state.update(remove_on_idle=str(w.baseline)))
    add("audit blocked", lambda w: w.state["audit"].update(findings=[["AUDIT_LOOSE_DIFFERS", "warn"]], human=["AUDIT_LOOSE_DIFFERS"]))
    add("audit blocked by an info finding", lambda w: w.state["audit"].update(findings=[["AUDIT_COMMIT_UNRECORDED", "info"]], human=[]))

    add("audit drift in the findings", lambda w: w.state.update(audit={"findings": [[SEVEN[0], "warn"], [SEVEN[3], "warn"]], "human": [SEVEN[0], SEVEN[3]]}))
    add("audit drift to clean", lambda w: w.state.update(audit={"findings": [], "human": []}))
    add("seed ini changed", lambda w: w.put(w.profile / "Skyrim.ini", "[General]\r\nsLanguage=OTHER\r\n"))
    add("seed ini missing", lambda w: (w.profile / "SkyrimCustom.ini").unlink())
    add("audit timeout", lambda w: w.state["audit"].update(sleep=8), args={"PreauditTimeoutSec": 2})
    add("audit crash", lambda w: w.state["audit"].update(crash=True))
    add("inputs changed during the audit: plan", during_audit(lambda w: {"write": str(w.pinned["plan"]), "text": '{"pinned": "other"}'}))
    add("inputs changed during the audit: toolkit", during_audit(lambda w: {"write": str(w.checkout / "tools/nexus_mcp.py"), "text": "# changed\n"}))
    add("inputs changed during the audit: baseline", during_audit(lambda w: append_to(w.baseline, " ")))
    # ASTRA-8: the authorization and the dedicated instance, re-checked immediately before MO2 would start
    add("consent revoked during the audit", lambda w: w.state.update(on_autonomy={"2": [{"status": {"consent_sha256": "b" * 64}}]}))
    add("portable removed during the audit", during_audit(lambda w: {"delete": str(w.mo2 / "portable.txt")}))
    add("ini changed during the audit", during_audit(lambda w: append_to(w.mo2 / "ModOrganizer.ini", "[Settings]\r\n")))
    # R3 finding 8: the whole program manifest
    add("program dll modified", during_audit(lambda w: {"write": str(w.mo2 / "uibase.dll"), "text": "UI"}))  # as long as before: only the digest differs
    add("program dll added", during_audit(lambda w: {"write": str(w.mo2 / "extra.dll"), "text": "x"}))
    add("program plugin added", during_audit(lambda w: {"write": str(w.mo2 / "plugins/b.py"), "text": "y = 2"}))
    add("program plugin removed", during_audit(lambda w: {"delete": str(w.mo2 / "plugins/a.py")}))
    add("program executable modified", during_audit(lambda w: {"write": str(w.mo2 / "ModOrganizer.exe"), "text": "other program"}))

    def linked(w):
        outside = w.root / "elsewhere"
        outside.mkdir()
        junction(w.mo2 / "plugins/link", outside)
    add("program link in plugins", linked)
    add("seed ini changed after the audit", lambda w: w.state.update(on_autonomy={"2": [append_to(w.profile / "Skyrim.ini", "x")]}))
    add("session locked", lambda w: w.state.update(session_locked=True))
    add("steam absent", lambda w: w.state.update(steam_alive=False))
    add("guarded process running", lambda w: w.state.update(census=["ModOrganizer"]))
    add("guarded census incomplete", lambda w: w.state.update(census_complete=False))
    return items


DEDICATED_DRIFT = ("portable removed during the audit", "ini changed during the audit", "program dll modified", "program dll added", "program plugin added",
                   "program plugin removed", "program executable modified", "program link in plugins")


class AutomatedBindingTests(BatchCase):
    """The not-started forms and the binding failures: what the producer records, and that MO2 is never started."""

    @classmethod
    def setUpClass(cls):
        cls.run_scenarios(binding_scenarios)

    def test_every_scenario_verifies_the_marker_through_the_temp_folder_and_leaves_it_clean(self):
        """MARKER-FIX-1: past the marker gate the folder of the verdict is already removed, whatever stops the run later."""
        self.assertTrue(all(self.assertMarkerVerdictInTemp(label) for label in self.scenarios))

    def test_the_formal_precheck_failure_has_its_own_variant_and_still_records_the_idle_reading(self):
        """The first idle reading is kept for the record (owner_idle_s) and decides nothing: a changed formal save ends the run as FORMAL_PRECHECK_FAILED whatever it was."""
        for label in ("formal changed", "formal changed and owner active", "formal unverified", "formal deadline", "formal error"):
            with self.subTest(label):
                out = self.assertEvidence(label, "formal-precheck-failure", 1)
                self.assertEqual((out.result["not_started"], out.result["formal_saves_before"]["pass"]), ("FORMAL_PRECHECK_FAILED", False))
                self.assertEqual(out.files, ["evidence-manifest.json", "result.json"], label)
                self.assertFalse(any(e.startswith("modops audit-new-trial") for e in out.events))
        self.assertEqual(self.out("formal changed and owner active").result["owner_idle_s"], 100.0)

    def test_an_unverifiable_formal_precheck_states_its_reason_and_a_proven_change_states_none(self):
        """F-xr-3: the producer records why a pre-check could not be completed (the file bound, the deadline, an exception of the check), so the autopilot can tell it from a proven
        change; a proven change carries no reason and keeps the exact early key set."""
        early = set(modops.TF_AUTOMATED_EARLY)
        for label, reason in {"formal changed": None, "formal changed and owner active": None, "formal unverified": "FILE_LIMIT", "formal deadline": "DEADLINE", "formal error": "ERROR"}.items():
            with self.subTest(label):
                result = self.out(label).result
                self.assertEqual(result.get("formal_unverified_reason"), reason)
                self.assertEqual(set(result), early | ({"formal_unverified_reason"} if reason else set()))
                self.assertEqual(result["formal_saves_before"]["pass"], False)
                self.assertEqual(result["not_started"], "FORMAL_PRECHECK_FAILED")
                if reason:
                    self.assertIn(reason, modops.QA_FORMAL_PRECHECK_UNVERIFIED)

    def test_a_pre_audit_that_is_not_launchable_is_a_binding_failure_with_its_reason(self):
        for label in ("audit blocked", "audit blocked by an info finding"):
            with self.subTest(label):
                out = self.assertBindingFailure(label, "PREAUDIT_BLOCKED")
                self.assertIn("trial-preaudit.native.json", out.files)
                self.assertNotIn("trial_binding", out.result)
                self.assertNotIn("profile_lists_sha256", out.result)
        self.assertIn("AUDIT_LOOSE_DIFFERS", self.out("audit blocked").result["trial_binding_failure"])

    def test_drift_between_the_recorded_audit_and_the_pre_audit(self):
        for label in ("audit drift in the findings", "audit drift to clean"):
            with self.subTest(label):
                self.assertBindingFailure(label, "PREAUDIT_DRIFT")

    def test_the_seeded_ini_binding_refuses_before_and_after_the_audit(self):
        for label in ("seed ini changed", "seed ini missing", "seed ini changed after the audit"):
            with self.subTest(label):
                out = self.assertBindingFailure(label, "SEED_INI")
        self.assertIn("trial_binding", self.out("seed ini changed after the audit").result)  # the drift after the audit is caught by the re-hash before MO2
        self.assertNotIn("trial_binding", self.out("seed ini changed").result)

    def test_audit_timeout_crash_and_changed_inputs(self):
        self.assertBindingFailure("audit timeout", "PREAUDIT_TIMEOUT")
        self.assertBindingFailure("audit crash", "OTHER")
        for label in self.scenarios:
            if label.startswith("inputs changed during the audit"):
                with self.subTest(label):
                    self.assertBindingFailure(label, "INPUTS_CHANGED")

    def test_authorization_drift_during_the_audit_refuses_before_mo2(self):
        for label in ("consent revoked during the audit",):
            with self.subTest(label):
                out = self.assertBindingFailure(label, "DISABLED")
                self.assertIn("trial_binding", out.result)
                self.assertEqual(len([e for e in out.events if e.startswith("modops autonomy-status")]), 2)

    def test_dedicated_instance_drift_during_the_audit_refuses_before_mo2(self):
        for label in DEDICATED_DRIFT:
            with self.subTest(label):
                out = self.assertBindingFailure(label, "DEDICATED")
                self.assertIn("trial_binding", out.result)

    def test_pre_start_refusals_are_deferrals_with_the_binding_recorded(self):
        for label, reason in {"session locked": "SESSION_LOCKED", "steam absent": "STEAM_NOT_RUNNING",
                              "guarded process running": "OWNER_PROCESS_RUNNING", "guarded census incomplete": "OWNER_PROCESS_RUNNING"}.items():
            with self.subTest(label):
                out = self.assertEvidence(label, "pre-start-not-started", 4)
                self.assertEqual(out.result["not_started"], reason)
                self.assertTrue({"profile_lists_sha256", "trial_binding"} <= set(out.result))
                self.assertNotIn("trial_binding_reason", out.result)
                self.assertNotIn("start", out.events)
                modops.tf_binding_v2(out.result["trial_binding"])
                self.assertIn("trial-preaudit.json", out.files)

    def test_nothing_is_ever_started_by_a_failure_before_the_game_call(self):
        for label in self.scenarios:
            with self.subTest(label):
                self.assertNotIn("start", self.out(label).events)
                self.assertNotIn("stop", self.out(label).events)
                self.assertNotIn("skse-copy", [e.split(" ")[0] for e in self.out(label).events])


def launch_scenarios(base):
    items = []

    def add(label, setup=None, **case):
        return add_scenario(items, base, label, setup, **case)

    def happy(w):
        w.put(w.mo2 / "modops/launch-restore-pending.json", b"{}")  # the pipeline's own pending marker: U1 does not apply to the automated producer
        w.state["audit"]["after"] = [{"write": str(w.mo2 / "plugins/__pycache__/b.pyc"), "text": "cache"}]  # outside the program manifest
    add("happy", happy)
    # owner decision 2026-10-18: the owner used the PC a moment before both readings (100 s of idle time); the launch is neither refused nor deferred for it
    add("owner at the PC before the start", lambda w: (happy(w), w.state.update(idle_first=100, idle_second=100)))

    def clean(w):
        w.state.update(audit={"findings": [], "human": []}, verdict={"status": "PASS"}, idle_loop=3, dialog_calls=2)
        w.write_inputs()
    add("clean pass", clean)
    add("startup race", lambda w: w.state.update(start_throws="MO2 or the game is already running", stop_remaining=["ModOrganizer:5"],
                                                 remaining={"owned": [], "foreign": ["ModOrganizer:5"], "unknown": []}))
    add("start failure", lambda w: w.state.update(start_throws="SkyrimSE did not start within 90 s; "))
    add("lineage arm refused", lambda w: w.state.update(lineage_arm_throws="lineage arm: the completion port could not be associated with the owned job (win32 error 87)"))
    add("lineage snapshot fails", lambda w: w.state.update(lineage_throws="the job counter could not be read"))
    add("lineage none", lambda w: w.state.update(lineage=None))
    add("lineage shutdown incomplete", lambda w: w.state.update(lineage_close_message="lineage watcher: its worker did not stop within the shutdown wait; it closes its own port and handles when it leaves"))
    add("chaos", lambda w: w.state.update(exited_at_start=True, game_stop="forced", game_exit_code=7, cleanup_errors=["game cleanup: x"], stop_remaining=["SkyrimSE:99"],
                                          remaining={"owned": ["SkyrimSE:99"], "foreign": ["steam:5"], "unknown": ["x:1"]}, steam_in_job=["steam:12"], crash_log=True,
                                          skse_limit="FILE_LIMIT", stop_write=[append_to(w.saves_root / "a.ess", "x"), append_to(w.saves_root / "new.ess", "n")]))
    add("formal unverified after", lambda w: w.state.update(formal_limit_after_start=True))
    add("baseline replaced", lambda w: w.state.update(stop_write=[append_to(w.baseline, " ")]))
    return items


class AutomatedLaunchTests(BatchCase):
    """The started forms: the whole flow of the automated mode against stub processes."""

    @classmethod
    def setUpClass(cls):
        cls.run_scenarios(launch_scenarios)

    def test_every_scenario_verifies_the_marker_through_the_temp_folder_and_leaves_it_clean(self):
        """MARKER-FIX-1: a started launch has passed the marker gate with its verdict in the temp folder, and the producer leaves nothing there at its end."""
        self.assertTrue(all(self.assertMarkerVerdictInTemp(label) for label in self.scenarios))

    def test_the_whole_flow_in_order_with_the_exact_argv_and_a_valid_binding(self):
        out = self.assertEvidence("happy", "started", 1)
        w = out.world
        names = [e.split(" ")[0] if not e.startswith("modops") else " ".join(e.split(" ")[:2]) for e in out.events]
        self.assertEqual(names[:4], ["enable-owned", "enable-owned", "modops autopilot", "modops autonomy-status"])
        self.assertEqual(names[4:], ["modops audit-new-trial", "modops autonomy-status", "census", "lineage-arm", "start", "stop", "lineage-snapshot", "lineage-close", "skse-copy", "modops qa-verdict"])
        record = json.loads((w.out / "trial-preaudit.native.json").read_text("utf-8"))
        self.assertEqual(record["argv"], ["-B", str(w.checkout / "tools/modops.py"), "--mo2", str(w.mo2), "--report", str(w.out / "trial-preaudit.json"), "audit-new-trial",
                                          "--plan", str(w.pinned["plan"]), "--candidates", str(w.pinned["candidates"]), "--request", str(w.pinned["request"]),
                                          "--facts", str(w.pinned["facts"]), "--sources", str(w.sources), "--target-mo2", str(w.mo2), "--receipt", str(w.receipt),
                                          "--record-overrides", "--container-layer"])
        self.assertEqual((record["timeout_seconds"], record["executable"]), (600, sys.executable))
        self.assertEqual(record["native_result"]["ExitCode"], 3)
        verdict = json.loads((w.out / "verdict.native.json").read_text("utf-8"))
        self.assertEqual(verdict["argv"], ["-B", str(w.checkout / "tools/modops.py"), "--mo2", str(w.mo2), "qa-verdict", "--launch", str(w.out / "result.json"),
                                           "--profile", TRIAL, "--out", str(w.out / "verdict.pending.json")])
        self.assertEqual(verdict["timeout_seconds"], 120)
        self.assertEqual(sorted(out.files), sorted(["evidence-manifest.json", "launch-identity.json", "launch-identity.json.game.json", "result.json", "skse64.log",
                                                    "trial-preaudit.json", "trial-preaudit.native.json", "verdict.json", "verdict.native.json"]))
        result = out.result
        self.assertEqual((result["vision"], result["verdict"], result["lifecycle_errors"], result["screenshots"], result["game_stop"], result["game_exit_code"]),
                         ("UNAVAILABLE", "FAIL", [], [], "closed", 0))
        self.assertEqual((result["screenshots_skipped"], result["stray_save_move"], result["stray_save_files_moved"], result["formal_root_new_files"]),
                         ("NO_VISION_AUTOMATED", "SKIPPED_AUTOMATED", [], []))
        self.assertEqual((result["remaining"], result["remaining_owned"], result["remaining_foreign"], result["remaining_unknown"], result["steam_in_job"]), ([], [], [], [], []))
        self.assertEqual((result["game_lineage"], result["formal_saves_after"]["pass"], "owner_input_at_s" in result), (lineage_record(), True, False))
        binding = result["trial_binding"]
        modops.tf_binding_v2(binding)
        self.assertEqual((binding["automated_inputs"], binding["preaudit"], binding["exempt"], binding["rule_sha256"]),
                         ({"path": str(w.inputs_path), "sha256": sha(w.inputs_path.read_bytes())}, {"verdict": "LAUNCHABLE_INCOMPLETE", "blocking_codes": []},
                          w.doc["exempt"], RULE_SHA))
        self.assertEqual(binding["dedicated"], {"root": str(w.mo2), "root_id": w.marker["root_id"], "marker_sha256": w.doc["dedicated"]["marker_sha256"],
                                                "program_sha256": w.marker["program"]["sha256"], "portable_sha256": sha(b""), "mo2_ini": w.doc["mo2_ini"],
                                                "mo2_exe_sha256": sha(b"mo2 program"), "real_instance": str(w.real)})
        self.assertEqual((binding["scenarios"], binding["admission"], binding["profile_lists_match_audit"]), ([], None, True))
        self.assertEqual(binding["audit_report"]["sha256"], sha((w.out / "trial-preaudit.json").read_bytes()))
        self.assertEqual(binding["native_record"]["sha256"], sha((w.out / "trial-preaudit.native.json").read_bytes()))
        self.assertEqual(binding["toolkit"].keys() - {"tools/" + n for n in TOOLKIT_NAMES}, {"scripts/runtime/Invoke-QaLaunch.ps1", "scripts/runtime/SkyrimQa.ps1", "scripts/runtime/qa_pilot.py",
                                                                                           "scripts/runtime/qa_vision.py", "scripts/development/Bounded-Native.ps1"})
        # the copy of SKSE logs may never write into a protected folder; the call names them all (the library checks each, S5a-2a)
        copy = next(e for e in out.events if e.startswith("skse-copy"))
        roots = copy.split("protected=")[1].split("|")
        for expected in (w.mo2, w.real, w.game, w.game / "Data", w.saves_root):
            self.assertIn(str(expected), roots)
        self.assertTrue(any(r.endswith("SkyrimModOps") for r in roots) and any(r.endswith("project-final") for r in roots))
        self.assertEqual(len(roots), 8)
        self.assertEqual(out.text.count("modops-trial-evidence-v1"), 1)
        self.assertNotIn("qa-verdict:", out.text)  # the verdict text is not echoed

    def test_a_run_outside_the_launcher_data_root_keeps_every_protected_root(self):
        r"""SKSE-COPY-1 regression: Get-QaAutoCopyProtected removes the data root only for a run directly below <data root>\autopilot. This world lives in a temporary folder, so the
        copy is still called with the whole list, the real %LOCALAPPDATA%\SkyrimModOps among it, in the order of the literal (no folder of the real data root is touched)."""
        out = self.assertEvidence("happy", "started", 1)
        w = out.world
        local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
        roaming_app = os.environ.get("APPDATA") or os.path.expanduser(r"~\AppData\Roaming")
        local, roaming = os.path.join(local_app, "SkyrimModOps"), os.path.join(roaming_app, "SkyrimModOps")
        self.assertFalse(str(w.run).lower().startswith(local.lower() + "\\"), "the premise: this run does not lie under the real data root")
        roots = next(e for e in out.events if e.startswith("skse-copy")).split("protected=")[1].split("|")
        self.assertEqual(len(roots), 8)
        self.assertEqual([r.lower() for r in roots[:6]], [str(p).lower() for p in (w.mo2, w.real, w.game, w.game / "Data")] + [roaming.lower(), local.lower()])
        self.assertTrue(roots[6].lower().endswith("private-evidence\\project-final"))

    def test_an_owner_at_the_pc_before_the_start_does_not_stop_the_launch(self):
        """The idle time is read at two points and never compared with anything: 100 s of idle time at both is the same flow as 100000 s, a started result without not_started."""
        out = self.assertEvidence("owner at the PC before the start", "started", 1)
        happy = self.out("happy")
        flow = lambda o: [e.split(" ")[0] if not e.startswith("modops") else " ".join(e.split(" ")[:2]) for e in o.events]  # the steps; paths and marker names differ per world
        self.assertEqual(flow(out), flow(happy))
        self.assertIn("start", out.events)
        self.assertNotIn("not_started", out.result)
        self.assertEqual(sorted(out.files), sorted(happy.files))
        self.assertEqual(set(out.result), set(happy.result))
        self.assertNotIn("owner_input_at_s", out.result, "the loop reading is the third and is large here: nothing was recorded as input during the observation")

    def test_a_clean_audit_a_pass_verdict_owner_input_and_a_dialog(self):
        out = self.assertEvidence("clean pass", "started", 0)
        self.assertEqual((out.result["verdict"], out.result["lifecycle_errors"]), ("PASS", []))
        self.assertEqual(out.world.doc["audit"]["verdict"], "LAUNCHABLE_PASS")
        self.assertEqual(out.result["trial_binding"]["preaudit"], {"verdict": "LAUNCHABLE_PASS", "blocking_codes": []})
        self.assertEqual(json.loads((out.world.out / "trial-preaudit.native.json").read_text("utf-8"))["native_result"]["ExitCode"], 0)
        self.assertTrue(20 <= out.result["owner_input_at_s"] <= 40)
        self.assertEqual(len(out.result["dialogs"]), 1)
        self.assertEqual(out.result["dialogs"][0]["text"], "Title|a dialog body")

    def test_a_startup_refusal_is_a_closed_field_a_deferral_and_runs_no_verdict(self):
        out = self.assertEvidence("startup race", "started", 4)
        r = out.result
        self.assertEqual(r["startup_refusal"], "OWNER_PROCESS_RUNNING")
        self.assertEqual((r["lifecycle_errors"], r["remaining_foreign"], r["remaining_owned"], "pid" in r, "verdict" in r), ([], ["ModOrganizer:5"], [], False, False))
        self.assertIn("start-refused", out.events)
        self.assertIn("stop", out.events)
        self.assertFalse(any(e.startswith("modops qa-verdict") for e in out.events))
        self.assertNotIn("verdict.json", out.files)
        other = self.assertEvidence("start failure", "started", 1)
        self.assertNotIn("startup_refusal", other.result)
        self.assertEqual(other.result["lifecycle_errors"], ["startup : SkyrimSE did not start within 90 s; "])
        self.assertEqual((other.result["vision"], other.result["remaining"]), ("LIFECYCLE_INCOMPLETE", []))  # a lifecycle error alone makes the vision incomplete
        self.assertTrue(any(e.startswith("modops qa-verdict") for e in other.events))

    def test_the_lineage_is_armed_before_mo2_read_after_the_stop_and_published_only_beside_a_game(self):
        """FIX-RT-1: the owned job's process-start events are collected from before MO2 starts, the record is read after the cleanup and closed, and it is published exactly when
        a game process is: a launch that cannot arm the source starts nothing, and a record that cannot be read states why instead of a guess."""
        happy = self.assertEvidence("happy", "started", 1)
        events = happy.events
        order = [events.index(name) for name in ("lineage-arm", "start", "stop", "lineage-snapshot", "lineage-close")]
        self.assertEqual(order, sorted(order))
        self.assertEqual([e for e in events if e.startswith("lineage")], ["lineage-arm", "lineage-snapshot", "lineage-close"])
        self.assertEqual(happy.result["game_lineage"], lineage_record())
        self.assertNotIn("game_parent", happy.result)
        refused = self.assertEvidence("lineage arm refused", "started", 1)
        self.assertNotIn("start", refused.events)  # nothing was started: no MO2, no game
        self.assertEqual(refused.result["lifecycle_errors"], ["startup : lineage arm: the completion port could not be associated with the owned job (win32 error 87)"])
        self.assertTrue({"pid", "creation_filetime", "game_lineage"}.isdisjoint(refused.result))
        self.assertEqual([e for e in refused.events if e.startswith("lineage")], ["lineage-arm", "lineage-close"])  # closed although it was never read
        failed = self.assertEvidence("lineage snapshot fails", "started", 1)
        self.assertEqual(failed.result["lifecycle_errors"], ["lineage: the job counter could not be read"])
        self.assertNotIn("game_lineage", failed.result)
        self.assertIn("pid", failed.result)
        self.assertLess(failed.events.index("lineage-snapshot"), failed.events.index("lineage-close"))
        # R1 A2: an incomplete shutdown of the watcher is a lifecycle error beside the record that was read, never a quiet success
        left = self.assertEvidence("lineage shutdown incomplete", "started", 1)
        self.assertEqual(left.result["lifecycle_errors"], ["lineage watcher: its worker did not stop within the shutdown wait; it closes its own port and handles when it leaves"])
        self.assertEqual(left.result["game_lineage"], lineage_record())
        self.assertEqual(left.result["vision"], "LIFECYCLE_INCOMPLETE")  # a lifecycle error keeps the launch from being clean
        none = self.assertEvidence("lineage none", "started", 1)
        self.assertNotIn("game_lineage", none.result)  # the library returned nothing: nothing is published
        self.assertEqual(none.result["lifecycle_errors"], [])
        race = self.out("startup race")
        self.assertEqual([e for e in race.events if e.startswith("lineage")], ["lineage-arm", "lineage-close"])  # MO2 was refused after the arm: no game, no record
        self.assertNotIn("game_lineage", race.result)

    def test_a_crashed_forced_stop_with_leftovers_is_recorded_not_judged(self):
        out = self.assertEvidence("chaos", "started", 1)
        r = out.result
        self.assertEqual((r["exited_after_s"] >= 0, r["exit_code"], r["game_stop"], r["game_exit_code"]), (True, 7, "forced", 7))
        self.assertEqual((r["remaining"], r["remaining_owned"], r["remaining_foreign"], r["remaining_unknown"], r["steam_in_job"]),
                         (["SkyrimSE:99"], ["SkyrimSE:99"], ["steam:5"], ["x:1"], ["steam:12"]))
        self.assertEqual(r["crash_logs"], ["crash-1.log"])
        self.assertEqual(r["vision"], "LIFECYCLE_INCOMPLETE")
        self.assertEqual(r["lifecycle_errors"], ["game cleanup: x", "SKSE_COPY_LIMIT: FILE_LIMIT"])

    def test_the_formal_saves_are_checked_after_the_launch_and_never_repaired(self):
        out = self.assertEvidence("chaos", "started", 1)
        after = out.result["formal_saves_after"]
        w = out.world
        self.assertEqual((after["pass"], after["changed"], after["added"], after["removed"]), (False, [str(w.saves_root / "a.ess").lower()], [str(w.saves_root / "new.ess").lower()], []))
        self.assertEqual(out.result["formal_root_new_files"], after["added"])
        self.assertEqual(out.result["stray_save_files_moved"], [])
        self.assertTrue((w.saves_root / "new.ess").is_file())  # nothing was moved or removed
        unverified = self.assertEvidence("formal unverified after", "started", 1)
        self.assertEqual(unverified.result["formal_unverified_reason"], "FILE_LIMIT")
        self.assertNotIn("formal_saves_after", unverified.result)
        self.assertNotIn("formal_root_new_files", unverified.result)
        changed = self.assertEvidence("baseline replaced", "started", 1)
        self.assertEqual(changed.result["formal_unverified_reason"], "BASELINE_CHANGED")
        self.assertNotIn("formal_saves_after", changed.result)
        self.assertTrue(any(e.startswith("trial baseline:") for e in changed.result["lifecycle_errors"]))


# ------------------------------------------------------------------------------------------------ functions of the script, one process
PROBE = """$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$null)
foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }
$lib = [Management.Automation.Language.Parser]::ParseFile($args[1], [ref]$null, [ref]$null)
foreach ($f in $lib.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Test-QaLocalSaves' }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }
$script:QaAutoExemptBytes = [long]0
$script:QaTrialDrivePins = @{}
$script:QaFormalMaxFiles = 200000
$script:QaFormalSeconds = 120
$cases = ConvertFrom-QaTrialJson ([IO.File]::ReadAllBytes($args[2])) 'cases'
$i = 0
foreach ($case in $cases.cases) {
  $line = ''
  try {
    switch ($case.op) {
      'unique' { $line = [string](Test-QaJsonUniqueKeys $case.text) }
      'shape' { $r = Test-QaAutoInputsShape (ConvertFrom-QaTrialJson ([Text.Encoding]::UTF8.GetBytes($case.text)) 'doc'); $line = if ($r) { $r } else { 'NONE' } }
      'manifest' { $r = Test-QaAutoProgramManifest $case.root $case.marker $case.sha ([double]$case.seconds); $line = if ($r) { $r } else { 'NONE' } }
      'identity' { $r = Get-QaRootIdentity $case.path; $line = if ($null -eq $r) { 'NULL' } else { $r -join ':' } }
      'formal' {
        $script:QaFormalMaxFiles = [int]$case.max_files; $script:QaFormalSeconds = [double]$case.seconds
        $r = Test-QaFormalSavesBounded $case.baseline
        $line = "$($r.Pass)|$($r.Current)|$(@($r.Added) -join ',')|$(@($r.Removed) -join ',')|$(@($r.Changed) -join ',')|$($r.Unverified)"
      }
      'exempt' {
        $script:QaAuto = 1; $script:QaAutoExempt = @($case.rows); $script:QaAutoExemptBytes = [long]$case.spent
        $script:QaAutoOwnerProfiles = if ($null -eq $case.owners) { $null } else { @($case.owners) }
        $ProfileName = $case.trial
        $line = [string](Test-QaAutoExempt $case.need $case.mo2 $case.profiles)
      }
      'sha' { $clock = [Diagnostics.Stopwatch]::StartNew(); $r = Get-QaAutoFileSha256 $case.path $clock ([double]$case.seconds); $line = if ($null -eq $r) { 'NULL' } else { $r } }
      'verdictpath' { $env:TEMP = $case.temp; $env:TMP = $case.temp; $line = [string](Get-QaAutoVerdictPath $case.session) }
      'marker' {
        # the script's own Test-QaAutoMarkerBinding with a fixed verdict path and a fake native call, both defined in a child scope so that nothing outlives the case
        $script:QaAutoBudget = @{ marker_binding = 30 }
        $script:QaFakeCalls = 0; $script:QaFakeJson = ''; $script:QaFakeResult = $null
        & {
          function Get-QaAutoVerdictPath([string]$Session) { return $case.path }
          function Invoke-QaAutoNative([string]$Name, [string]$FilePath, [string[]]$NativeArgs, [int]$TimeoutSec, [string]$RecordDir) {
            $script:QaFakeCalls++
            $script:QaFakeJson = $NativeArgs[[Array]::IndexOf($NativeArgs, '--json') + 1]
            if ($null -ne $case.write) { [IO.File]::WriteAllText($script:QaFakeJson, [string]$case.write, (New-Object System.Text.UTF8Encoding($false))) }
            return [pscustomobject]@{ Reason = [string]$case.reason; ExitCode = [int]$case.exit; RootProcessExited = $true; ProcessTreeClean = $true }
          }
          $script:QaFakeResult = Test-QaAutoMarkerBinding 'C:\\run' $case.session 'python' 'modops.py'
        }
        $line = ConvertTo-Json -Compress ([ordered]@{ result = [bool]$script:QaFakeResult; calls = $script:QaFakeCalls; json = $script:QaFakeJson })
      }
    }
  } catch { $line = 'THROW ' + $_.Exception.Message }
  "$i|$line"
  $i++
}
"""


def run_probe(cases):
    """The probe over `cases` in one Windows PowerShell 5.1 process; the result text of each, in order."""
    with tempfile.TemporaryDirectory() as work:
        probe_file, corpus = Path(work) / "probe.ps1", Path(work) / "cases.json"
        probe_file.write_bytes(b"\xef\xbb\xbf" + PROBE.encode("utf-8"))
        corpus.write_bytes(json.dumps({"cases": cases}).encode("utf-8"))
        done = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe_file), str(SCRIPT), str(LIBRARY), str(corpus)],
                              env=clean_env(), capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    if done.returncode != 0:
        raise AssertionError(done.stdout[-1500:] + done.stderr[-1500:])
    lines = [line for line in done.stdout.splitlines() if re.match(r"\d+\|", line)]
    if len(lines) != len(cases):
        raise AssertionError(done.stdout[-1500:])
    return [line.split("|", 1)[1] for line in lines]


def exempt_tree(root: Path, edit=None, settings="[General]\r\nLocalSaves=true\r\n", rows=None, receipt_edit=None, name=OLD, iid=OLD_IID, row_edit=None):
    """A minimal instance holding one exempt-shaped profile; returns the probe case of its saves folder."""
    mo2 = root / "mo2"
    profile = mo2 / "profiles" / name
    (profile / "saves").mkdir(parents=True)
    (profile / "settings.ini").write_text(settings, encoding="utf-8")
    doc = {"catalogue": {"qualification": "automated-policy"}, "review": {"kind": "automated-policy", "trial_only": True}, "profile": {"name": name}, "trial": "Old",
           "target": {"mo2": str(mo2)}}
    if receipt_edit:
        receipt_edit(doc)
    raw = json.dumps(doc).encode("utf-8")
    receipt = mo2 / "modops/new-installs" / iid / "receipt.json"
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(raw)
    row = {"profile": name, "receipt": f"modops/new-installs/{iid}/receipt.json", "receipt_sha256": sha(raw), "dir_id": ["1", "2"]}
    if row_edit:
        row_edit(row)
    case = {"op": "exempt", "need": str(profile / "saves"), "mo2": str(mo2), "profiles": str(mo2 / "profiles"), "rows": [row] if rows is None else rows, "spent": 0,
            "owners": ["Formal Profile", "QA Profile"], "trial": TRIAL}
    if edit:
        edit(case, mo2)
    return case


class ScriptFunctionTests(unittest.TestCase):
    """The functions of the script that need no running game, called by name in one PowerShell process (taken from the script's own text)."""

    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.base, ignore_errors=True)
        cls.cases, cls.index = [], {}
        cls.build()
        cls.results = dict(zip(cls.index, run_probe(cls.cases)))

    @classmethod
    def add(cls, label, case):
        cls.index[label] = len(cls.cases)
        cls.cases.append(case)

    @classmethod
    def build(cls):
        add = cls.add
        for n, text in enumerate(['{"a":1,"b":2}', '{"a":1,"a":2}', '{"a":{"x":1},"b":{"x":2}}', '{"a":{"x":1,"x":2}}', '{"a":[{"k":1},{"k":2}],"k":3}', '{"a":[{"k":1,"k":2}]}',
                                  '{"a":1,"\\u0061":2}', '{"x":"\\"a\\":1","a":2}', '{"a":"b,c:d{e}","f":[1,2,3]}', '{}', '{"a":[[],{},[{"z":1}]],"z":{"z":{"z":1}}}', '{"a":1,"A":2}']):
            add(f"unique {n}", {"op": "unique", "text": text})
        base = World(cls.base, "shape")
        valid = base.inputs()
        add("shape valid", {"op": "shape", "text": json.dumps(valid)})
        for key in valid:
            copy = json.loads(json.dumps(valid))
            del copy[key]
            add(f"shape removed {key}", {"op": "shape", "text": json.dumps(copy)})
        for label, (want, edit) in INPUT_EDITS.items():
            copy = json.loads(json.dumps(valid))
            edit(copy)
            add("shape " + label, {"op": "shape", "text": json.dumps(copy)})
        cls.valid_inputs = valid
        # the program manifest of the dedicated instance
        cls.trees = {}
        for label, edit in {
            "same": lambda w: None, "dll modified": lambda w: (w.mo2 / "uibase.dll").write_bytes(b"other"), "dll modified same size": lambda w: (w.mo2 / "uibase.dll").write_bytes(b"UI"), "dll added": lambda w: (w.mo2 / "extra.dll").write_bytes(b"x"),
            "plugin removed": lambda w: (w.mo2 / "plugins/a.py").unlink(), "pycache added": lambda w: w.put(w.mo2 / "plugins/__pycache__/b.pyc", b"cache"),
            "usvfs added": lambda w: (w.mo2 / "usvfs_extra.txt").write_bytes(b"x"), "unrelated file added": lambda w: (w.mo2 / "readme.txt").write_bytes(b"x"),
            "case renamed": lambda w: (w.mo2 / "uibase.dll").rename(w.mo2 / "UiBase.dll"), "link": lambda w: junction(w.mo2 / "dlls/link", w.real),
            "empty file modified": lambda w: (w.mo2 / "portable.txt").write_bytes(b"x"), "dlls modified": lambda w: (w.mo2 / "dlls/d.dll").write_bytes(b"other"),
            "limit": lambda w: [w.put(w.mo2 / "plugins" / f"f{n:04d}.py", b"") for n in range(4100)],
        }.items():
            w = World(cls.base, "tree-" + label.replace(" ", "-"))
            try:
                edit(w)
            except unittest.SkipTest:
                continue
            cls.trees[label] = w
            add("manifest " + label, {"op": "manifest", "root": str(w.mo2), "marker": str(w.mo2 / "modops/dedicated-instance.json"), "sha": w.marker["program"]["sha256"], "seconds": 100})
        same = cls.trees["same"]
        add("manifest timeout", {"op": "manifest", "root": str(same.mo2), "marker": str(same.mo2 / "modops/dedicated-instance.json"), "sha": same.marker["program"]["sha256"], "seconds": -1})
        add("manifest wrong digest", {"op": "manifest", "root": str(same.mo2), "marker": str(same.mo2 / "modops/dedicated-instance.json"), "sha": "0" * 64, "seconds": 100})
        add("manifest no marker", {"op": "manifest", "root": str(same.mo2), "marker": str(same.mo2 / "modops/none.json"), "sha": same.marker["program"]["sha256"], "seconds": 100})
        # identities
        folder = cls.base / "identity"
        folder.mkdir()
        link = cls.base / "identity-link"
        junction(link, folder)
        add("identity folder", {"op": "identity", "path": str(folder)})
        add("identity junction", {"op": "identity", "path": str(link)})
        add("identity missing", {"op": "identity", "path": str(cls.base / "nothing")})
        # the bounded formal-save check
        cls.formal = {}
        for label, edit in {"clean": lambda w: None, "changed": lambda w: (w.saves_root / "a.ess").write_bytes(b"x"), "removed": lambda w: (w.saves_root / "a.ess").unlink(),
                            "added": lambda w: (w.saves_root / "sub").mkdir() or (w.saves_root / "sub/b.ess").write_bytes(b"b"), "root gone": lambda w: shutil.rmtree(w.saves_root)}.items():
            w = World(cls.base, "formal-" + label.replace(" ", "-"))
            edit(w)
            cls.formal[label] = w
            add("formal " + label, {"op": "formal", "baseline": str(w.baseline), "max_files": 200000, "seconds": 100})
        clean = cls.formal["clean"]
        add("formal file limit", {"op": "formal", "baseline": str(clean.baseline), "max_files": 0, "seconds": 100})
        add("formal deadline", {"op": "formal", "baseline": str(clean.baseline), "max_files": 200000, "seconds": -1})
        add("formal baseline unreadable", {"op": "formal", "baseline": str(clean.root / "none.json"), "max_files": 200000, "seconds": 100})
        add("formal case-insensitive hash", {"op": "formal", "baseline": str(cls.upper_baseline(clean)), "max_files": 200000, "seconds": 100})
        add("sha empty", {"op": "sha", "path": str(clean.mo2 / "portable.txt"), "seconds": 100})
        add("sha timeout", {"op": "sha", "path": str(clean.mo2 / "ModOrganizer.exe"), "seconds": -1})
        # rule v1, clause by clause
        exempt = {}

        def edit_tree(label, **kw):
            exempt[label] = exempt_tree(cls.base / ("ex-" + label.replace(" ", "-")), **kw)
        edit_tree("positive")
        edit_tree("no row", rows=[])
        edit_tree("wrong receipt path", row_edit=lambda row: row.update(receipt=f"modops/new-installs/{OLD_IID[::-1]}/receipt.json"))  # the digest is the right one
        edit_tree("changed receipt", edit=lambda c, mo2: (mo2 / "modops/new-installs" / OLD_IID / "receipt.json").write_bytes(
            (mo2 / "modops/new-installs" / OLD_IID / "receipt.json").read_bytes() + b" "))  # still the same document, other bytes
        edit_tree("listed twice", edit=lambda c, mo2: c.update(rows=c["rows"] * 2))
        edit_tree("manual catalogue", receipt_edit=lambda d: d["catalogue"].update(qualification="owner-reviewed"))
        edit_tree("manual review", receipt_edit=lambda d: d["review"].update(kind="owner"))
        edit_tree("not trial only", receipt_edit=lambda d: d["review"].update(trial_only=False))
        edit_tree("trial only string", receipt_edit=lambda d: d["review"].update(trial_only="true"))
        edit_tree("other profile name", receipt_edit=lambda d: d["profile"].update(name="Another -nm-" + OLD_IID))
        edit_tree("other trial label", receipt_edit=lambda d: d.update(trial="Other"))
        edit_tree("other instance", receipt_edit=lambda d: d["target"].update(mo2=str(cls.base / "elsewhere")))
        edit_tree("target missing", receipt_edit=lambda d: d.pop("target"))
        edit_tree("no local saves", settings="[General]\r\nLocalSaves=false\r\n")
        edit_tree("local saves later false", settings="[General]\r\nLocalSaves=true\r\nLocalSaves=false\r\n")
        edit_tree("owner profile", edit=lambda c, mo2: c.update(owners=[OLD.lower()]))
        edit_tree("rules unreadable", edit=lambda c, mo2: c.update(owners=None))
        edit_tree("receipt budget spent", edit=lambda c, mo2: c.update(spent=64 << 20))
        edit_tree("the trial itself", edit=lambda c, mo2: c.update(trial=OLD))
        edit_tree("global saves", edit=lambda c, mo2: c.update(need=str(mo2 / "Saves")))
        edit_tree("not a saves folder", edit=lambda c, mo2: c.update(need=str(mo2 / "profiles" / OLD / "settings.ini")))
        edit_tree("no iid in the name", name="Old", iid=OLD_IID, rows=[{"profile": "Old", "receipt": f"modops/new-installs/{OLD_IID}/receipt.json", "receipt_sha256": "0" * 64, "dir_id": ["1", "2"]}])
        for label, c in exempt.items():
            add("exempt " + label, c)
        # MARKER-FIX-1: the verdict path of the marker check, built under the temp folder of a fake launcher machine
        cls.layout = cls.launcher_layout()
        temp = str(cls.layout["temp"])
        for label in ("verdictpath", "verdictpath again"):
            add(label, {"op": "verdictpath", "temp": temp, "session": SESSION})
        for n, bad in enumerate(("", "abc", SESSION.upper(), SESSION + "0", SESSION[:-1], "..\\" + SESSION[3:], SESSION[:-1] + "\n", SESSION[:-1] + "g")):
            add(f"verdictpath bad session {n}", {"op": "verdictpath", "temp": temp, "session": bad})
        add("verdictpath to publish", {"op": "verdictpath", "temp": temp, "session": SESSION})
        add("verdictpath temp inside the data root", {"op": "verdictpath", "temp": str(cls.layout["data_temp"]), "session": SESSION})
        # Astra A2/A1: the script's own Test-QaAutoMarkerBinding over a fixed verdict path and a fake native call. It deletes only a file it proved absent before the call, never
        # touches a path that already exists, and makes no folder.
        verdict = json.dumps({"schema": "modops.autopilot-launch-marker-check.v1", "ok": True, "mode": "live", "problem": None, "session": SESSION, "run": "C:\run"})
        unbound = json.dumps({"schema": "modops.autopilot-launch-marker-check.v1", "ok": False, "mode": "live", "problem": "RUN_FOREIGN", "session": SESSION, "run": "C:\run"})
        own = cls.layout["temp"] / "ownership"
        own.mkdir()
        cls.owned = {}

        def marker(label, name, write=None, exit_code=0, reason="PASS", before=None, folder=None):
            path = (own / name) if folder is None else (own / folder / name)
            if before is not None:
                if before == "folder":
                    path.mkdir(parents=True)
                    (path / "inner.txt").write_bytes(b"inner")
                else:
                    path.write_bytes(before)
            cls.owned[label] = path
            add("marker " + label, {"op": "marker", "path": str(path), "session": SESSION, "write": write, "exit": exit_code, "reason": reason})
        marker("bound", "bound.json", write=verdict)
        marker("unbound verdict", "unbound.json", write=unbound)
        marker("no verdict written", "none.json")
        marker("native refused", "refused.json", exit_code=1, reason="NONZERO_EXIT")
        marker("native failed after writing", "failed.json", write="junk", exit_code=1, reason="NONZERO_EXIT")
        marker("existing file", "existing.json", write=verdict, before=b"another process owns this file\n")
        marker("existing file with a bound verdict", "existing-bound.json", write=verdict, before=verdict.encode("utf-8"))
        marker("existing folder", "existing-folder.json", write=verdict, before="folder")
        marker("parent folder absent", "absent.json", folder="no-such-folder")

    @classmethod
    def launcher_layout(cls):
        r"""A fake launcher machine: the launcher's data root with a run (<Local>\SkyrimModOps\autopilot\run-<id>), Roaming, the temp folder, the dedicated and the real instance, the
        game, Documents, the formal saves with their baseline and a checkout-mode toolkit. Nothing here is the real %LOCALAPPDATA%."""
        h = cls.base / "launcher"
        layout = {"local": h / "Local", "roaming": h / "Roaming", "temp": h / "Temp", "dedicated": h / "MO2-Dedicated", "real": h / "MO2-Real", "game": h / "Game",
                  "documents": h / "Documents", "saves": h / "Saves", "toolkit": h / "toolkit", "baseline": h / "baseline" / "FORMAL-SAVES.json"}
        layout["run"] = layout["local"] / "SkyrimModOps" / "autopilot" / "run-20261024T080000000Z-0123abcd"
        layout["data_temp"] = layout["local"] / "SkyrimModOps" / "Temp"  # a user TEMP inside the launcher's data root
        for folder in (layout["run"] / "work", layout["data_temp"], layout["roaming"], layout["temp"], layout["dedicated"], layout["real"], layout["game"] / "Data", layout["documents"], layout["saves"],
                       layout["toolkit"] / "private-evidence", layout["baseline"].parent):
            folder.mkdir(parents=True)
        layout["baseline"].write_text(json.dumps({"roots": [str(layout["saves"])], "count": 0, "files": []}), encoding="utf-8")
        return layout

    def launcher_machine(self):
        """The patches that make tools/modops.py see the fake launcher machine (its known folders and instances); use as a context manager."""
        L = self.layout
        return launcher_machine_patches(L["local"], L["roaming"], L["documents"], L["toolkit"] / "no-settings.json", L["dedicated"], L["real"], L["game"] / "Data", L["baseline"], L["toolkit"])

    @staticmethod
    def upper_baseline(world):
        doc = json.loads(world.baseline.read_text("utf-8"))
        for row in doc["files"]:
            row["sha256"] = row["sha256"].upper()
        path = world.root / "upper.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    def result(self, label):
        return self.results[label]

    def test_duplicate_keys_agree_with_the_strict_python_reader(self):
        for label in (l for l in self.index if l.startswith("unique ")):
            case = self.cases[self.index[label]]
            try:
                modops._dedicated_json(case["text"].encode("utf-8"))
                want = "True"
            except ValueError:
                want = "False"
            with self.subTest(label, text=case["text"]):
                self.assertEqual(self.result(label), want)

    def test_the_shape_check_agrees_with_python_on_every_edit(self):
        self.assertEqual(self.result("shape valid"), "NONE")
        for key in self.valid_inputs:
            with self.subTest(removed=key):
                self.assertEqual(self.result("shape removed " + key), "KEYS")
        for label, (want, _) in INPUT_EDITS.items():
            with self.subTest(label):
                self.assertEqual(self.result("shape " + label), want)

    def test_the_program_manifest_recheck(self):
        expected = {"same": "NONE", "dll modified": "MANIFEST_CHANGED", "dll modified same size": "MANIFEST_CHANGED", "dll added": "MANIFEST_CHANGED", "plugin removed": "MANIFEST_CHANGED", "pycache added": "NONE",
                    "usvfs added": "MANIFEST_CHANGED", "unrelated file added": "NONE", "case renamed": "MANIFEST_CHANGED", "link": "MANIFEST_LINK",
                    "empty file modified": "NONE", "dlls modified": "MANIFEST_CHANGED", "limit": "MANIFEST_LIMIT"}
        for label, want in expected.items():
            if label in self.trees:
                with self.subTest(label):
                    self.assertEqual(self.result("manifest " + label), want)
        self.assertEqual(self.result("manifest timeout"), "MANIFEST_TIMEOUT")
        self.assertEqual(self.result("manifest wrong digest"), "MANIFEST_UNREADABLE")
        self.assertEqual(self.result("manifest no marker"), "MANIFEST_UNREADABLE")
        # the PowerShell enumeration is the Python one: the same files with the same sizes and digests
        same = self.trees["same"]
        self.assertEqual(same.marker["program"], modops.dedicated_program_manifest(same.mo2))

    def test_the_root_identity_is_the_pair_python_reports(self):
        folder = self.cases[self.index["identity folder"]]["path"]
        st = os.lstat(folder)
        self.assertEqual(self.result("identity folder"), f"{st.st_dev}:{st.st_ino}")
        link = os.lstat(self.cases[self.index["identity junction"]]["path"])
        self.assertEqual(self.result("identity junction"), f"{link.st_dev}:{link.st_ino}")
        self.assertNotEqual(self.result("identity junction"), self.result("identity folder"))  # a link is itself, never its target
        self.assertEqual(self.result("identity missing"), "NULL")

    def test_the_verdict_path_is_a_new_file_of_the_temp_folder_named_for_the_session(self):
        """MARKER-FIX-1: Get-QaAutoVerdictPath (the script's own text) is pure, names the session, differs per call, makes neither a file nor a folder and takes nothing but a 32-character
        lowercase hexadecimal session."""
        temp = os.path.normcase(os.path.realpath(self.layout["temp"]))
        first, second = self.result("verdictpath"), self.result("verdictpath again")
        for path in (first, second):
            self.assertEqual(os.path.normcase(os.path.realpath(Path(path).parent)), temp)
            self.assertRegex(Path(path).name, "^modops-qa-" + SESSION + "-[0-9a-f]{32}\\.json$")
            self.assertFalse(Path(path).exists(), "the helper builds a path and creates nothing")
        self.assertNotEqual(first, second)
        self.assertEqual([p.name for p in self.layout["temp"].iterdir() if p.is_dir()], ["ownership"], "the helper made no folder in the temp folder")
        bad = [label for label in self.index if label.startswith("verdictpath bad session ")]
        self.assertEqual(len(bad), 8)
        for label in bad:
            with self.subTest(label):
                self.assertEqual(self.result(label), "THROW the session is not 32 lowercase hexadecimal characters")

    def test_the_verdict_path_is_accepted_by_the_real_dedicated_output_check_where_the_run_folder_and_a_temp_inside_the_data_root_are_refused(self):
        r"""MARKER-FIX-1, the launcher layout: a run in <Local>\SkyrimModOps\autopilot\run-<id>. The real dedicated_output_check refuses the path the producer used to build (<run>\work\qa-marker-
        <guid>.json), every other place in the launcher's data and consent folders, and the path the script's own function builds when the user's TEMP lies inside the data root (Astra A1: the
        CLI judges the path before anything is written, and the helper made nothing there); it accepts the path built under the real temp folder, which dedicated_publish then creates once.
        The launcher's own outputs are outside: the recovery record folder is a sibling of the data root and its status files are in the temp folder."""
        L = self.layout
        new = Path(self.result("verdictpath to publish"))
        inside = Path(self.result("verdictpath temp inside the data root"))
        old = L["run"] / "work" / ("qa-marker-" + "a" * 32 + ".json")
        self.assertEqual(os.path.normcase(os.path.realpath(inside.parent)), os.path.normcase(os.path.realpath(L["data_temp"])))
        self.assertEqual(list(L["data_temp"].iterdir()), [], "the helper made nothing in the data root")
        with self.launcher_machine():
            for label, refused in (("the run's work folder (the old verdict path)", old), ("the data root", L["local"] / "SkyrimModOps" / "x.json"),
                                   ("the delegation state folder", L["local"] / "SkyrimModOps" / "delegation" / "state" / "x.json"), ("a temp folder inside the data root", inside),
                                   ("the consent folder", L["roaming"] / "SkyrimModOps" / "x.json")):
                with self.subTest(label), self.assertRaises(modops.ModopsError) as caught:
                    modops.dedicated_output_check(refused, L["dedicated"])
                self.assertEqual(caught.exception.code, "DEDICATED_OUTPUT_UNSAFE", label)
                self.assertIn("the local settings folder" if "consent" not in label else "the consent folder", str(caught.exception), label)
            self.assertEqual(modops.dedicated_output_check(new, L["dedicated"]), Path(os.path.abspath(new)))
            self.assertEqual(modops.dedicated_publish(new, L["dedicated"], b'{"ok":true}\n'), Path(os.path.abspath(new)))
            self.assertEqual(new.read_bytes(), b'{"ok":true}\n')
            with self.assertRaises(modops.ModopsError):  # create-only: the second write is refused
                modops.dedicated_publish(new, L["dedicated"], b"{}")
            self.assertEqual(list(L["data_temp"].iterdir()), [], "nothing was written into the data root")
            for accepted in (L["local"] / "SkyrimModOps-LaunchRecovery" / "run-1-20261024T080000Z-0123abcd" / "recovery-record.json", L["temp"] / ("modops-dedicated-" + "b" * 32 + ".json")):
                self.assertEqual(modops.dedicated_output_check(accepted, L["dedicated"]), Path(os.path.abspath(accepted)), str(accepted))

    def test_the_marker_check_owns_only_the_file_it_proved_absent_and_makes_no_folder(self):
        """MARKER-FIX-1 (Astra A2, A1): the script's own Test-QaAutoMarkerBinding with a fixed verdict path and a fake native call. A path that already exists (another process's file, even one
        holding a bound verdict, or a folder) is $false without a native call and is left byte for byte as it was; a file the call proved absent is the only thing its finally block deletes, on
        every outcome; and no folder is made for it."""
        def outcome(label):
            return json.loads(self.result("marker " + label))
        for label in ("bound", "unbound verdict", "no verdict written", "native refused", "native failed after writing"):
            with self.subTest(label):
                got, path = outcome(label), self.owned[label]
                self.assertEqual((got["result"], got["calls"], got["json"]), (label == "bound", 1, str(path)))
                self.assertFalse(path.exists(), "the file this call made is removed")
        self.assertEqual(outcome("existing file"), {"result": False, "calls": 0, "json": ""})
        self.assertEqual(self.owned["existing file"].read_bytes(), b"another process owns this file\n")
        existing = self.owned["existing file with a bound verdict"]
        self.assertEqual(outcome("existing file with a bound verdict"), {"result": False, "calls": 0, "json": ""})
        self.assertEqual(json.loads(existing.read_bytes())["ok"], True)  # an existing file is never trusted and never touched
        folder = self.owned["existing folder"]
        self.assertEqual(outcome("existing folder"), {"result": False, "calls": 0, "json": ""})
        self.assertEqual([p.name for p in folder.iterdir()], ["inner.txt"])
        self.assertEqual((folder / "inner.txt").read_bytes(), b"inner")
        absent = self.owned["parent folder absent"]
        self.assertEqual(outcome("parent folder absent"), {"result": False, "calls": 1, "json": str(absent)})
        self.assertFalse(absent.parent.exists(), "the producer made no folder for the verdict")

    def test_the_bounded_formal_check(self):
        def fmt(passed, current, added=(), removed=(), changed=(), unverified=""):
            return f"{passed}|{current}|{','.join(added)}|{','.join(removed)}|{','.join(changed)}|{unverified}"

        def low(label, *names):
            return str(self.formal[label].saves_root.joinpath(*names)).lower()
        self.assertEqual(self.result("formal clean"), fmt(True, 1))
        self.assertEqual(self.result("formal changed"), fmt(False, 1, changed=[low("changed", "a.ess")]))
        self.assertEqual(self.result("formal removed"), fmt(False, 0, removed=[low("removed", "a.ess")]))
        self.assertEqual(self.result("formal added"), fmt(False, 2, added=[low("added", "sub", "b.ess")]))
        self.assertEqual(self.result("formal root gone"), fmt(False, 0, removed=[low("root gone", "a.ess")]))
        self.assertEqual(self.result("formal file limit"), fmt(False, 0, removed=[low("clean", "a.ess")], unverified="FILE_LIMIT"))
        self.assertEqual(self.result("formal deadline"), fmt(False, 0, removed=[low("clean", "a.ess")], unverified="DEADLINE"))
        self.assertTrue(self.result("formal baseline unreadable").startswith("THROW"))
        self.assertEqual(self.result("formal case-insensitive hash"), fmt(True, 1))
        self.assertEqual(self.result("sha empty"), sha(b""))
        self.assertEqual(self.result("sha timeout"), "NULL")

    def test_exemption_rule_v1_clause_by_clause(self):
        self.assertEqual(self.result("exempt positive"), "True")
        for label in (l for l in self.index if l.startswith("exempt ") and l != "exempt positive"):
            with self.subTest(label):
                self.assertEqual(self.result(label), "False")


# ------------------------------------------------------------------------------------------------ SKSE-COPY-1: the roots of the SKSE log copy
# The real SkyrimQa.ps1 is dot-sourced (so Copy-QaSkseLogsBounded and its separation checks are the shipped ones) and every function of the script is defined after it.
# Only temporary folders are named: the data root of these cases is a fake folder, never the real %LOCALAPPDATA%\SkyrimModOps.
SKSE_PROBE = """$ErrorActionPreference = 'Stop'
$library = $args[1]
. $library
$ast = [Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$null)
foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }
$script:QaTrialDrivePins = @{}
$script:fakeRoot = $null
function Get-QaMyGamesRoot { $script:fakeRoot }
$cases = ConvertFrom-QaTrialJson ([IO.File]::ReadAllBytes($args[2])) 'cases'
$shapes = [ordered]@{}
$i = 0
foreach ($case in $cases.cases) {
  $line = ''
  try {
    switch ($case.op) {
      'helper' {
        # an if/else used as an expression would enumerate an empty array to nothing and pass $null for it: assign inside the branch, so an empty list stays an empty [string[]]
        $keep = $null
        if ($null -ne $case.keep) { $keep = [string[]]@($case.keep) }
        $shapes["$i"] = if ($null -eq $keep) { 'null' } else { $keep.GetType().FullName + '[' + $keep.Count + ']' }
        $r = Get-QaAutoCopyProtected ([string[]]@($case.roots)) $case.data $case.run $case.out $keep
        $line = ConvertTo-Json -InputObject @($r) -Compress
      }
      'copy' {
        $script:fakeRoot = $case.my_games
        $since = (Get-Date).AddMinutes(-10)
        $raw = [string[]]@($case.roots)
        $rawRefusal = 'NONE'
        try { [void](Copy-QaSkseLogsBounded -Destination $case.out -Since $since -ProtectedRoots $raw) } catch { $rawRefusal = $_.Exception.Message }
        $before = @(Get-ChildItem -LiteralPath $case.out | ForEach-Object { $_.Name })
        $admitted = Get-QaAutoCopyProtected $raw $case.data $case.run $case.out ([string[]]@($case.keep))
        $record = Copy-QaSkseLogsBounded -Destination $case.out -Since $since -ProtectedRoots $admitted
        $after = @(Get-ChildItem -LiteralPath $case.out | ForEach-Object { $_.Name })
        $elsewhere = 'NONE'
        try { [void](Copy-QaSkseLogsBounded -Destination $case.elsewhere -Since $since -ProtectedRoots $admitted) } catch { $elsewhere = $_.Exception.Message }
        $line = ConvertTo-Json -Compress -Depth 5 ([ordered]@{ raw_refusal = $rawRefusal; before = $before; removed = ($raw.Count - @($admitted).Count)
          copied = @($record.copied | ForEach-Object { $_.name }); skipped = @($record.skipped | ForEach-Object { $_.name }); limit = $record.limit; after = $after; elsewhere = $elsewhere })
      }
    }
  } catch { $line = 'THROW ' + $_.Exception.Message }
  "$i|$line"
  $i++
}
'shapes|' + (ConvertTo-Json -InputObject $shapes -Compress)
"""


def run_skse_probe(cases, cwd):
    """The probe over `cases` in one Windows PowerShell 5.1 process started in `cwd`; returns the result text of each, in order, and {case position: the shape of the kept-roots
    argument the helper received ('null' or 'System.String[][<count>]')} for the helper cases."""
    with tempfile.TemporaryDirectory() as work:
        probe_file, corpus = Path(work) / "probe.ps1", Path(work) / "cases.json"
        probe_file.write_bytes(b"\xef\xbb\xbf" + SKSE_PROBE.encode("utf-8"))
        corpus.write_bytes(json.dumps({"cases": cases}).encode("utf-8"))
        env = clean_env(MODOPS_LOCAL_SETTINGS=str(Path(work) / "no-settings.json"))
        for name in MANAGED:
            env.pop(name, None)
        done = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe_file), str(SCRIPT), str(LIBRARY), str(corpus)],
                              env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300, cwd=cwd)
    if done.returncode != 0:
        raise AssertionError(done.stdout[-1500:] + done.stderr[-1500:])
    lines = [line for line in done.stdout.splitlines() if re.match(r"\d+\|", line)]
    shapes = [line for line in done.stdout.splitlines() if line.startswith("shapes|")]
    if len(lines) != len(cases) or len(shapes) != 1:
        raise AssertionError(done.stdout[-1500:] + done.stderr[-1500:])
    return [line.split("|", 1)[1] for line in lines], json.loads(shapes[0].split("|", 1)[1])


@unittest.skipUnless(os.name == "nt" and POWERSHELL.is_file(), "Windows PowerShell 5.1")
class SkseCopyAdmissionTests(unittest.TestCase):
    """SKSE-COPY-1: Get-QaAutoCopyProtected on temporary folders, and the shipped Copy-QaSkseLogsBounded with and without its result. The helper takes the launcher's data root
    out of the protected roots in exactly one case: the run folder is a direct child of <data root>\\autopilot, the output folder lies strictly inside it and both are plain."""

    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.base, ignore_errors=True)
        cls.junctions, cls.junction_skip = [], None
        cls.addClassCleanup(cls.drop_junctions)
        cls.cases, cls.index, cls.roots = [], {}, {}
        cls.build()
        results, shapes = run_skse_probe(cls.cases, cls.base)
        cls.results = dict(zip(cls.index, results))
        cls.kept_shapes = {label: shapes.get(str(position)) for label, position in cls.index.items()}

    @classmethod
    def drop_junctions(cls):
        for link in cls.junctions:  # a junction is removed as a link, never by recursing through it
            try:
                os.rmdir(link)
            except OSError:
                pass

    @classmethod
    def link(cls, link: Path, target: Path) -> bool:
        try:
            junction(link, target)
        except unittest.SkipTest as skipped:
            cls.junction_skip = str(skipped)
            return False
        cls.junctions.append(link)
        return True

    @classmethod
    def add(cls, label, op="helper", roots=None, keep=..., **case):
        """`keep` is the list of kept role roots (Roaming, the real instance) the call site passes; the default names two folders that are not the data root, None passes no list."""
        cls.index[label] = len(cls.cases)
        cls.roots[label] = list(cls.protected if roots is None else roots)
        cls.cases.append({"op": op, "roots": cls.roots[label], "keep": cls.keep if keep is ... else keep, **case})

    @staticmethod
    def folder(path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def build(cls):
        h = cls.base / "h"
        data = cls.folder(h / "Local" / "SkyrimModOps")
        run = cls.folder(data / "autopilot" / "run-1")
        out = cls.folder(run / "work" / "stages" / "00001-runtime" / "trial-launch-s")
        # the launcher's roots, then decoys that contain the run folder or lie inside the data root: only the data root itself may go
        names = {"mo2": h / "MO2-Dedicated", "real": h / "MO2-Real", "game": h / "Game", "game_data": h / "Game" / "Data", "roaming": h / "Roaming" / "SkyrimModOps",
                 "project": h / "repo" / "private-evidence" / "project-final", "saves": h / "MyGames" / "Saves", "local": h / "Local", "autopilot": data / "autopilot",
                 "run": run, "inside": data / "mo2"}
        for path in names.values():
            cls.folder(path)
        n = {key: str(path) for key, path in names.items()}
        spellings = [str(data).upper() + "\\", str(data).replace("\\", "/")]  # the data root again, spelled differently
        # a protected entry relative to the probe's working folder (cls.base) that resolves to the data root: it is not an absolute drive path, so it is never taken for the data root and stays
        relative = data.relative_to(cls.base).as_posix()
        cls.protected = [n["mo2"], n["real"], n["game"], n["game_data"], n["roaming"], str(data), n["project"], n["saves"], n["local"], n["autopilot"], n["run"], n["inside"], *spellings, relative]
        cls.kept = [p for p in cls.protected if p != str(data) and p not in spellings]
        cls.keep = [n["roaming"], n["real"]]  # the roots of the other roles that the call site passes as the kept roots
        cls.paths = {"data": str(data), "run": str(run), "out": str(out), "relative": relative}
        add = cls.add
        add("admitted", data=str(data), run=str(run), out=str(out))
        add("admitted respelled", data=str(data) + "\\", run=str(run).upper(), out=str(out).replace("\\", "/") + "/")
        # kept roots that name other folders, inside or around the data root, do not stop the admission: only a root equal to the data root does
        add("keep control: kept roots inside and around the data root", data=str(data), run=str(run), out=str(out), keep=[str(data / "mo2"), str(h / "Local")])
        # CI fix 1: a '~' not followed by a digit is a plain name character and still admits
        add("keep control: a kept root with '~' not followed by a digit", data=str(data), run=str(run), out=str(out), keep=[str(h / "Roaming" / "a~b"), n["real"]])
        # a role root that is the data root (Roaming AppData redirected to the same folder, or the real instance naming it) must stay protected whatever it names: the raw list is returned
        for role, index in (("roaming", 4), ("real", 1)):
            for how, spelled in (("exact", str(data)), ("respelled", spellings[0] if role == "roaming" else spellings[1])):
                roots = list(cls.protected)
                roots[index] = spelled
                add(f"{role} root is the data root, {how}", roots=roots, data=str(data), run=str(run), out=str(out), keep=[spelled if r == role else n[r] for r in ("roaming", "real")])
        # the kept roots must be absolute drive paths that normalise, and there must be some
        add("kept root is empty", data=str(data), run=str(run), out=str(out), keep=["", n["real"]])
        add("kept root is null", data=str(data), run=str(run), out=str(out), keep=[None, n["real"]])
        add("kept root is relative, naming another folder", data=str(data), run=str(run), out=str(out), keep=[(h / "Roaming" / "SkyrimModOps").relative_to(cls.base).as_posix(), n["real"]])
        add("kept root has an ambiguous 8.3 component", data=str(data), run=str(run), out=str(out), keep=[str(h / "Roaming") + "\\SKYRIM~1", n["real"]])
        # CI fix 1: a ~digit component is refused as written, even where '..' removes it before normalisation, so these refuse on every volume (8.3 names or not)
        dotted = "\\X~1\\..\\"
        add("kept root has a ~digit component that '..' removes", data=str(data), run=str(run), out=str(out), keep=[str(h / "Roaming") + dotted + "SkyrimModOps", n["real"]])
        add("data root has a ~digit component that '..' removes", data=str(h / "Local") + "\\X~0\\..\\SkyrimModOps", run=str(run), out=str(out))  # ~0: a ~[1-9] rule would miss it
        add("run folder has a ~digit component that '..' removes", data=str(data), run=str(data / "autopilot") + dotted + "run-1", out=str(out))
        add("output folder has a ~digit component that '..' removes", data=str(data), run=str(run), out=str(run / "work") + dotted + "stages\\00001-runtime\\trial-launch-s")
        # a protected root that names the data root through a ~digit component is never taken for the data root: it stays protected on every volume
        add("admitted, a protected root names the data root through a ~digit component", roots=[*cls.protected, str(h / "Local") + dotted + "SkyrimModOps"], data=str(data), run=str(run), out=str(out))
        # ...while a '~' not followed by a digit is a plain spelling: that alias of the data root is removed like the others
        add("admitted, a protected root names the data root through a '~' not followed by a digit", roots=[*cls.protected, str(h / "Local") + "\\a~b\\..\\SkyrimModOps"], data=str(data), run=str(run), out=str(out))
        add("no kept roots are given", data=str(data), run=str(run), out=str(out), keep=None)
        add("the kept roots are an empty list", data=str(data), run=str(run), out=str(out), keep=[])
        # the run folder is not a direct child of <data root>\autopilot
        for label, parent in {"parent is the data root": data, "parent is another folder of the data root": data / "other", "parent is nested below autopilot": data / "autopilot" / "nested",
                              "parent is the data root's parent": h / "Local", "run is the autopilot folder": None}.items():
            folder = cls.folder(data / "autopilot") if parent is None else cls.folder(parent / "run-1")
            inner = cls.folder(folder / "work" / "stages" / "00001-runtime" / "trial-launch-s")
            add(label, data=str(data), run=str(folder), out=str(inner))
        # a sibling data root that shares a string prefix: SkyrimModOps2\autopilot\run-x is not under SkyrimModOps
        sibling = cls.folder(h / "Local" / "SkyrimModOps2" / "autopilot" / "run-x")
        add("sibling data root with a shared prefix", data=str(data), run=str(sibling), out=str(cls.folder(sibling / "out")))
        add("sibling data root as the data root", data=str(h / "Local" / "SkyrimModOps2"), run=str(run), out=str(out))
        # the output folder must lie strictly inside the run folder
        add("out equals run", data=str(data), run=str(run), out=str(run))
        add("out equals run, spelled differently", data=str(data), run=str(run), out=str(run).upper() + "\\")
        add("out is the parent of run", data=str(data), run=str(run), out=str(data / "autopilot"))
        other = cls.folder(data / "autopilot" / "run-2" / "work")
        add("out is inside another run", data=str(data), run=str(run), out=str(other))
        near = cls.folder(data / "autopilot" / "run-1x" / "out")
        add("out is a sibling sharing the run's string prefix", data=str(data), run=str(run), out=str(near))
        add("out is outside the data root", data=str(data), run=str(run), out=str(cls.folder(h / "elsewhere" / "out")))
        # empty and relative paths, and a drive root as the data root
        add("run is null", data=str(data), run=None, out=str(out))
        add("run is empty", data=str(data), run="", out=str(out))
        add("out is null", data=str(data), run=str(run), out=None)
        add("out is empty", data=str(data), run=str(run), out="")
        add("data root is empty", data=None, run=str(run), out=str(out))
        add("relative run", data=str(data), run="autopilot/run-1", out=str(out))
        add("relative out", data=str(data), run=str(run), out="work/stages/00001-runtime/trial-launch-s")
        # all three relative: they would resolve against the folder the probe starts in (cls.base) to the very folders of "admitted", but the helper reads no current folder
        add("data root, run and out folder all relative", data=data.relative_to(cls.base).as_posix(), run=run.relative_to(cls.base).as_posix(), out=out.relative_to(cls.base).as_posix())
        drive = os.path.splitdrive(str(cls.base))[0] + "\\"
        add("drive root as the data root", roots=[*cls.protected, drive], data=drive, run=drive + "autopilot\\run-x", out=drive + "autopilot\\run-x\\out")
        # a junction anywhere in the existing ancestry of the output folder or the run folder
        autopilot = data / "autopilot"
        inside = cls.folder(autopilot / "run-j")
        # the same shapes without a link are admitted, so the refusals below come from the link and from nothing else
        plain = cls.folder(inside / "work-plain" / "stages" / "s")
        add("control: a plain folder between the run and the out folder", data=str(data), run=str(inside), out=str(plain))
        add("control: a plain run folder", data=str(data), run=str(cls.folder(autopilot / "run-p")), out=str(cls.folder(autopilot / "run-p" / "out")))
        cls.folder(h / "target-a" / "stages" / "s")
        if cls.link(inside / "work", h / "target-a"):
            add("junction between the run and the out folder", data=str(data), run=str(inside), out=str(inside / "work" / "stages" / "s"))
        cls.folder(h / "target-b" / "out")
        if cls.link(autopilot / "run-jl", h / "target-b"):
            add("the run folder is a junction", data=str(data), run=str(autopilot / "run-jl"), out=str(autopilot / "run-jl" / "out"))
        if cls.link(h / "alias", h / "Local"):
            alias = h / "alias" / "SkyrimModOps"
            add("a junction above the data root", roots=[*cls.protected, str(alias)], data=str(alias), run=str(alias / "autopilot" / "run-1"), out=str(alias / "autopilot" / "run-1" / "work" / "stages" / "00001-runtime" / "trial-launch-s"))
        # the real Copy-QaSkseLogsBounded, a fake SKSE folder holding a new skse64.log, and the destination of a launcher observed launch
        e = cls.base / "e2e"
        e_data = cls.folder(e / "Local" / "SkyrimModOps")
        e_run = cls.folder(e_data / "autopilot" / "run-x")
        e_out = cls.folder(e_run / "work" / "stages" / "00001-runtime" / "trial-launch-s")
        my_games = cls.folder(e / "Docs" / "My Games" / "Skyrim Special Edition")
        cls.skse_bytes = b"SKSE64 runtime: initialize\n"
        log = cls.folder(my_games / "SKSE") / "skse64.log"
        log.write_bytes(cls.skse_bytes)
        os.utime(log, (log.stat().st_atime - 30, log.stat().st_mtime - 30))
        roaming = cls.folder(e / "Roaming" / "SkyrimModOps")
        e_roots = [str(cls.folder(e / "MO2-Dedicated")), str(cls.folder(e / "MO2-Real")), str(cls.folder(e / "Game")), str(cls.folder(e / "Game" / "Data")), str(roaming), str(e_data),
                   str(cls.folder(e / "repo" / "private-evidence" / "project-final")), str(cls.folder(e / "Saves"))]
        cls.e2e = {"out": e_out, "data": e_data}
        add("copy", op="copy", roots=e_roots, keep=[str(roaming), e_roots[1]], data=str(e_data), run=str(e_run), out=str(e_out), my_games=str(my_games), elsewhere=str(cls.folder(roaming / "logs")))

    def result(self, label):
        return json.loads(self.results[label])

    def test_the_admitted_case_removes_only_the_data_root_in_every_spelling_and_keeps_the_order(self):
        self.assertEqual(self.result("admitted"), self.kept)
        self.assertEqual(self.result("admitted respelled"), self.kept)
        # the decoys that contain the run folder or lie inside the data root stay, so does every launcher root
        for decoy in (self.paths["run"], str(Path(self.paths["data"]).parent), str(Path(self.paths["data"]) / "autopilot"), str(Path(self.paths["data"]) / "mo2")):
            self.assertIn(decoy, self.result("admitted"))
        # an entry relative to the working folder that resolves to the data root is not an absolute drive path: it is kept, never taken for the data root
        self.assertIn(self.paths["relative"], self.result("admitted"))
        self.assertEqual(len(self.kept), len(self.protected) - 3)

    def test_the_controls_without_a_link_are_admitted(self):
        controls = [label for label in self.index if label.startswith("control: ")]
        self.assertEqual(len(controls), 2)
        for label in controls:
            with self.subTest(label):
                self.assertEqual(self.result(label), self.kept)

    def test_kept_roots_that_name_other_folders_still_admit(self):
        """The kept roots stop the admission only when one of them is the data root itself; roots inside it or around it do not."""
        self.assertEqual(self.result("keep control: kept roots inside and around the data root"), self.kept)

    def refused(self):
        return [label for label in self.index if not label.startswith(("control: ", "keep control: ", "admitted, ")) and label not in ("admitted", "admitted respelled", "copy")]

    def test_a_protected_root_spelled_with_a_tilde_digit_stays_protected(self):
        """CI fix 1: the data root is removed in its plain spellings only; an entry that names it through a ~digit component stays, whatever the volume does with 8.3 names."""
        label = "admitted, a protected root names the data root through a ~digit component"
        self.assertEqual(self.result(label), [*self.kept, self.roots[label][-1]])
        self.assertEqual(self.result("admitted, a protected root names the data root through a '~' not followed by a digit"), self.kept)

    def test_a_tilde_not_followed_by_a_digit_still_admits(self):
        self.assertEqual(self.result("keep control: a kept root with '~' not followed by a digit"), self.kept)

    def test_every_refused_case_returns_the_roots_unchanged(self):
        refused_labels = self.refused()
        self.assertGreaterEqual(len(refused_labels), 36)  # 36 without the junction cases (CI fix 1 added four)
        for label in refused_labels:
            with self.subTest(label):
                self.assertTrue(self.results[label].startswith("["), self.results[label])
                self.assertEqual(self.result(label), self.roots[label])

    def test_a_role_root_that_names_the_data_root_keeps_the_raw_list(self):
        """L0F0: the Roaming root or the real instance equal to the data root (exact or spelled differently) must stay protected: the data root is not taken out of the list."""
        labels = [f"{role} root is the data root, {how}" for role in ("roaming", "real") for how in ("exact", "respelled")]
        self.assertTrue(set(labels) <= set(self.refused()))
        for label in labels:
            with self.subTest(label):
                result = self.result(label)
                self.assertEqual(result, self.roots[label])
                self.assertEqual(sum(1 for p in result if p.lower().replace("/", "\\").rstrip("\\") == self.paths["data"].lower()), 4)  # the data root, its two spellings and the role root
        # the kept roots that are missing, empty, relative or not normalisable also keep the raw list
        for label in ("kept root is empty", "kept root is null", "kept root is relative, naming another folder", "kept root has an ambiguous 8.3 component", "no kept roots are given",
                      "the kept roots are an empty list"):
            with self.subTest(label):
                self.assertIn(label, self.refused())
                self.assertEqual(self.result(label), self.protected)

    def test_a_null_and_an_empty_kept_roots_list_reach_the_helper_as_different_values(self):
        """The probe must not turn an empty list into $null: the two cases pin the two disjuncts of the helper's missing-or-empty check, so the helper has to receive a genuine empty
        [string[]] in the one case and $null in the other (the shape is read from the argument variable right before the call)."""
        self.assertEqual(self.kept_shapes["no kept roots are given"], "null")
        self.assertEqual(self.kept_shapes["the kept roots are an empty list"], "System.String[][0]")
        self.assertEqual(self.kept_shapes["admitted"], "System.String[][2]")
        self.assertEqual(self.kept_shapes["kept root is null"], "System.String[][2]")  # a null element is still an element of a two-entry list
        self.assertNotEqual(self.kept_shapes["no kept roots are given"], self.kept_shapes["the kept roots are an empty list"])

    def test_the_junction_cases_ran_or_say_why_not(self):
        if self.junction_skip:
            self.skipTest("cannot create a junction: " + self.junction_skip)
        for label in ("junction between the run and the out folder", "the run folder is a junction", "a junction above the data root"):
            self.assertIn(label, self.index)

    def test_the_defect_and_the_fix_with_the_real_copy(self):
        out = self.result("copy")
        # the raw list names the data root, which the run lies under: the copy refuses (the defect)
        self.assertTrue(out["raw_refusal"].startswith("SKSE log copy refused"), out["raw_refusal"])
        self.assertEqual(out["before"], [])
        # the helper's result: only the data root is gone, and the new skse64.log is copied into the launch's own output folder
        self.assertEqual((out["removed"], out["copied"], out["skipped"], out["limit"], out["after"]), (1, ["skse64.log"], [], None, ["skse64.log"]))
        self.assertEqual((self.e2e["out"] / "skse64.log").read_bytes(), self.skse_bytes)
        # every other root still protects: the Roaming SkyrimModOps folder refuses a copy even with the helper's list
        self.assertTrue(out["elsewhere"].startswith("SKSE log copy refused"), out["elsewhere"])


# ------------------------------------------------------------------------------------------------ the text of the script
def ps_list(text: str, name: str) -> list:
    match = re.search(r"\$script:" + re.escape(name) + r" = @\((.*?)\)\n", text, re.S)
    assert match, name
    return re.findall(r"'([^']*)'", match.group(1))


def ps_function(text: str, name: str) -> str:
    match = re.search(r"^function " + re.escape(name) + r"\b.*?\n(?=^function |^\$script:|^if \(|^# )", text, re.S | re.M)
    assert match, name
    return match.group(0)


class ScriptTextTests(unittest.TestCase):
    """The pins that tie the script's literals to tools/modops.py, the plan's budget and the other files of the toolkit."""

    @classmethod
    def setUpClass(cls):
        cls.raw = SCRIPT.read_bytes()
        cls.text = cls.raw.decode("utf-8-sig")
        cls.library = LIBRARY.read_text("utf-8-sig")

    def test_bom_lf_and_the_conventions(self):
        self.assertTrue(self.raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", self.raw)
        self.assertNotIn(b"Invoke-Expression", self.raw)
        self.assertNotIn(b"iex ", self.raw)
        self.assertEqual(self.raw.count(b"\xef\xbb\xbf"), 1)
        self.assertTrue(self.raw[3:].isascii())

    def test_the_skse_copy_call_site_passes_the_roots_through_the_helper(self):
        """SKSE-COPY-1: the list literal is unchanged, the helper then gets the launcher's data root, the run folder, the output folder and the kept roots (Roaming and the real instance),
        and the one copy call takes its result. The data root of a real launch is the real %LOCALAPPDATA%, so this call site is pinned by its text: no test may start a run below that folder."""
        literal = ("    $protected = @($mo2, $auto.doc.dedicated.real_instance, $trial.game_root, $auto.doc.game_data, (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'SkyrimModOps'),\n"
                   "      (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SkyrimModOps'), (Join-Path (Join-Path $PSScriptRoot '..\\..') 'private-evidence\\project-final')) + @($trial.roots)\n")
        call = ("    $keepRoots = @((Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'SkyrimModOps'), $auto.doc.dedicated.real_instance)\n"
                "    $protected = Get-QaAutoCopyProtected $protected (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SkyrimModOps') $runDir $script:OutDir $keepRoots\n"
                "    $copy = Copy-QaSkseLogsBounded -Destination $script:OutDir -Since $start -ProtectedRoots $protected\n")
        self.assertIsNotNone(re.search(re.escape(literal) + r"    # [^\n]+\n" + re.escape(call), self.text))
        self.assertEqual((self.text.count("Get-QaAutoCopyProtected"), self.text.count("Copy-QaSkseLogsBounded")), (2, 1))  # the definition and this call; no other copy
        self.assertEqual(self.text.count("$keepRoots"), 2)  # the one assignment and the one use

    @unittest.skipUnless(os.name == "nt" and POWERSHELL.is_file(), "Windows PowerShell 5.1")
    def test_the_script_parses_with_the_51_parser(self):
        code = ("$e = $null; $t = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + str(SCRIPT).replace("'", "''")
                + "', [ref]$t, [ref]$e); if ($e.Count) { $e | ForEach-Object { $_.ToString() }; exit 1 }; 'PARSED'")
        done = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "PARSED"), done.stdout + done.stderr)

    def test_the_closed_lists_equal_the_python_constants(self):
        self.assertEqual(ps_list(self.text, "QaAutoRefusals"), list(modops.QA_REFUSAL_REASONS))
        self.assertEqual(ps_list(self.text, "QaAutoBindingReasons"), list(modops.QA_BINDING_REASONS))
        self.assertEqual(ps_list(self.text, "QaAutoFormalReasons"), list(modops.QA_FORMAL_UNVERIFIED))
        self.assertEqual(ps_list(self.text, "QaAutoFormalPrecheckReasons"), list(modops.QA_FORMAL_PRECHECK_UNVERIFIED))  # F-xr-3
        self.assertEqual(ps_list(self.text, "QaAutoKeysEarlyOptional"), list(modops.TF_AUTOMATED_EARLY_OPTIONAL))
        self.assertEqual(ps_list(self.text, "QaAutoNotStarted"), list(modops.QA_NOT_STARTED))
        self.assertEqual(ps_list(self.text, "QaAutoKeysEarly"), list(modops.TF_AUTOMATED_EARLY))
        self.assertEqual(ps_list(self.text, "QaAutoKeysPrestartOptional"), list(modops.TF_AUTOMATED_PRESTART_OPTIONAL))
        self.assertEqual(ps_list(self.text, "QaAutoKeysStartedRequired"), list(modops.TF_AUTOMATED_STARTED_REQUIRED))
        self.assertEqual(ps_list(self.text, "QaAutoKeysStartedOptional"), list(modops.TF_AUTOMATED_STARTED_OPTIONAL))
        # every literal reason the script emits belongs to its list, and each refusal reason is emitted
        refusals = set(re.findall(r"Stop-QaPreRefusal '([A-Z_]+)'", self.text))
        self.assertEqual(refusals, set(modops.QA_REFUSAL_REASONS))
        reasons = set(re.findall(r"Stop-QaAuto(?:Binding|Reason) '([A-Z_]+)'", self.text))
        self.assertLessEqual(reasons, set(modops.QA_BINDING_REASONS))
        self.assertGreaterEqual(reasons, set(modops.QA_BINDING_REASONS) - {"COVERAGE", "PATH"})
        started = set(re.findall(r"Stop-QaAutoNotStarted '([A-Z_]+)'", self.text))
        self.assertLessEqual(started, set(modops.QA_NOT_STARTED))
        # OWNER_ACTIVE stays in the reader's list (stored evidence of an earlier build, result schema unchanged) but the producer no longer emits it (owner decision 2026-10-18)
        self.assertEqual(set(modops.QA_NOT_STARTED) - started, {"OWNER_ACTIVE"})
        formal = set(re.findall(r"'(FILE_LIMIT|DEADLINE|BASELINE_CHANGED|ERROR)'", self.text))
        self.assertEqual(formal, set(modops.QA_FORMAL_UNVERIFIED))

    def test_the_automated_mode_judges_no_idle_threshold_and_reads_the_idle_time_only_for_the_record(self):
        """Owner decision 2026-10-18: no IDLE_THRESHOLD refusal, no OWNER_ACTIVE deferral and no use of MODOPS_QA_IDLE_S in the automated mode; the two readings stay and are
        recorded as owner_idle_s by Stop-QaAutoNotStarted, and the observation loop still records input during the observation (the autopilot's row F6)."""
        main = ps_function(self.text, "Invoke-QaAutomatedLaunch")
        self.assertNotIn("IDLE_THRESHOLD", self.text)
        self.assertNotIn("QaAutoIdleNeed", self.text)
        self.assertNotIn("MODOPS_QA_IDLE_S", main, "the automated launch never reads the variable")
        early = self.text[self.text.index("if ($automated) {\n  # ARGS"):]
        self.assertNotIn("MODOPS_QA_IDLE_S", early[:early.index("\n}\n")])  # the argument gate does not look at the threshold
        self.assertEqual(main.count("$script:QaAutoIdle = [double](Get-QaOwnerIdleSeconds)"), 2, "the two readings of the idle time")
        self.assertEqual(len(re.findall(r"\$script:QaAutoIdle\b", main)), 3, "the initial value and the two readings, nothing else")
        self.assertEqual(self.text.count("$script:QaR.owner_idle_s = [math]::Round($script:QaAutoIdle, 1)"), 1)
        self.assertNotRegex(self.text, r"QaAutoIdle\s+-(?:lt|le|gt|ge|eq|ne)\b", "no reading is compared with anything")
        self.assertNotIn("Stop-QaAutoNotStarted 'OWNER_ACTIVE'", self.text)
        self.assertIn("-not $result.Contains('owner_input_at_s') -and [double](Get-QaOwnerIdleSeconds) -lt $elapsed) { $result.owner_input_at_s = $elapsed }", self.text)
        # the pre-start checks stay: the session lock, Steam and the guarded census
        for kept in ("if (Test-QaSessionLocked) { Stop-QaAutoNotStarted 'SESSION_LOCKED' 4 }", "if (-not (Test-QaSteamAlive)) { Stop-QaAutoNotStarted 'STEAM_NOT_RUNNING' 4 }",
                     "if ($busy) { Stop-QaAutoNotStarted 'OWNER_PROCESS_RUNNING' 4 }"):
            self.assertIn(kept, main)
        # a manual launch still parses the threshold exactly as before; an automated call leaves it alone
        self.assertEqual(self.text.count("if ($env:MODOPS_QA_IDLE_S -and -not $automated) {"), 1)
        self.assertIn("must be a finite number of seconds >= 0", self.text)

    def test_the_formal_precheck_states_its_reason_through_the_closed_list_and_the_result_may_carry_it(self):
        """F-xr-3: the producer coerces a reason outside its pre-check list to ERROR, and the key it writes is one Save-QaAutoResult allows in the early variant."""
        self.assertIn("$script:QaAutoFormalPrecheckReasons -ccontains [string]$formalBefore.Unverified", self.text)
        self.assertIn("$script:QaAutoKeysEarly + $script:QaAutoKeysEarlyOptional + $script:QaAutoKeysPrestartOptional", self.text)
        self.assertIn("catch { $formalBefore = [pscustomobject]@{ Pass = $false; Current = 0; Unverified = 'ERROR' } }", self.text)

    def test_the_pinned_names_and_prefixes(self):
        self.assertIn(f"'{modops.QA_REFUSAL_PREFIX} reason='", self.text)
        self.assertIn(f"'{modops.QA_EVIDENCE_PREFIX} session='", self.text)
        self.assertIn(f"'{modops.QA_EVIDENCE_SCHEMA}'", self.text)
        self.assertIn(f"'{modops.QA_BINDING_V2_SCHEMA}'", self.text)
        self.assertIn(f"'{modops.QA_AUTOMATED_INPUTS_SCHEMA}'", self.text)
        self.assertIn("'modops.autopilot-launch-marker-check.v1'", self.text)
        self.assertEqual(self.text.count("function Initialize-QaTrialBinding"), 1)
        # the sources of the inputs are listed by the line format the Python function digests
        self.assertIn('"`t" + [string]$file.bytes + "`t" + $file.sha256 + "`n"', self.text)

    def test_the_inner_budget_is_the_plan_table_and_fits_the_stage(self):
        match = re.search(r"\$script:QaAutoBudget = \[ordered\]@\{(.*?)\}\n", self.text, re.S)
        budget = {k: int(v) for k, v in re.findall(r"(\w+) = (\d+)", match.group(1))}
        self.assertEqual(budget, {"marker_binding": 30, "autonomy_status": 30, "toolkit_hashing": 30, "exemption_reads": 20, "quick_checks": 5, "formal_precheck": 120, "preaudit": 600,
                                  "prestart_autonomy": 30, "prestart_dedicated": 10, "prestart_manifest": 120, "game_acquisition": 90, "observation": 128, "stop_game": 145,
                                  "formal_postcheck": 120, "verdict": 120, "manifest": 30, "sleep": 2})
        self.assertEqual(sum(budget.values()), 1630)
        limit = int(re.search(r"\$script:QaAutoStageLimit = (\d+)", self.text).group(1))
        self.assertEqual(limit, 1800 - 15 - 7 - 5)
        self.assertLessEqual(sum(budget.values()), limit)
        post = int(re.search(r"\$script:QaAutoPostStart = (\d+)", self.text).group(1))
        self.assertEqual(post, sum(budget[k] for k in ("game_acquisition", "observation", "stop_game", "formal_postcheck", "verdict", "manifest", "sleep")))
        # the literal waits of the other files are those rows
        start = ps_function(self.library, "Start-QaGame")
        self.assertEqual(int(re.search(r"\[int\]\$TimeoutSec = (\d+)", start).group(1)), budget["game_acquisition"])
        stop = self.library[self.library.index("function Stop-QaGame"):self.library.index("# Re-hashes every file under the formal save roots")]
        self.assertEqual(int(re.search(r"\[int\]\$TimeoutSec = (\d+)", stop).group(1)) + 10 * stop.count("WaitForExit(10000)") + 60 * stop.count("WaitForExit(60000)"), budget["stop_game"])
        self.assertEqual((stop.count("WaitForExit(10000)"), stop.count("WaitForExit(60000)")), (4, 1))
        self.assertIn("-gt 120", self.text)  # -ObserveSec at most 120, plus the 8 s of overrun
        self.assertEqual(budget["observation"], 120 + 8)
        self.assertIn("$PreauditTimeoutSec -gt 600", self.text)
        self.assertEqual(budget["preaudit"], 600)
        self.assertIn("Start-Sleep -Seconds 2", self.text)
        self.assertEqual(budget["sleep"], 2)
        self.assertEqual(int(re.search(r"\$script:QaFormalSeconds = (\d+)", self.text).group(1)), budget["formal_precheck"])
        self.assertEqual(budget["formal_postcheck"], budget["formal_precheck"])
        self.assertEqual(int(re.search(r"\$script:QaFormalMaxFiles = (\d+)", self.text).group(1)), 200000)
        for name in ("marker_binding", "autonomy_status", "prestart_manifest", "verdict", "manifest"):
            self.assertIn("$script:QaAutoBudget." + name, self.text, name)
        # the bounded copy of the SKSE logs has a 30 s deadline of its own; the stage keeps more than that in hand
        self.assertEqual(int(re.search(r"\$script:QaSkseCopySeconds = (\d+)", self.library).group(1)), 30)
        self.assertLessEqual(30, limit - sum(budget.values()))

    def test_the_producer_arms_reads_and_closes_the_lineage_in_order_and_has_no_other_parent_lookup(self):
        main = "\n".join(line for line in ps_function(self.text, "Invoke-QaAutomatedLaunch").splitlines() if not line.lstrip().startswith("#"))  # code, not comments
        self.assertEqual((main.count("Start-QaLineage"), main.count("Get-QaGameLineage"), main.count("Close-QaLineage")), (1, 1, 1))
        arm, start = main.index("Start-QaLineage"), main.index("$launched = Start-QaGame")
        stop, read, close = main.index("$result.remaining = @(Stop-QaGame $game)"), main.index("Get-QaGameLineage"), main.index("Close-QaLineage")
        self.assertLess(main.index("if (Test-QaAutoDedicated $auto $false)"), arm)
        self.assertLess(arm, start)  # armed before MO2 exists
        self.assertLess(stop, read)  # the record covers the whole launch
        self.assertLess(read, close)
        self.assertIn("if ($result.Contains('pid'))", main[read - 80:read])  # only beside a game process
        self.assertIn('catch { $result.lifecycle_errors += "lineage: $($_.Exception.Message)" }', main)
        self.assertIn("finally { $lineageLeft = Close-QaLineage; if ($lineageLeft) { $result.lifecycle_errors += [string]$lineageLeft } }", main)
        for gone in ("Get-QaGameParent", "game_parent", "Win32_Process", "Get-CimInstance"):
            self.assertNotIn(gone, self.text, gone)
        self.assertEqual(self.text.count("'game_lineage'"), 1)  # the key list of the started variant, once

    def test_nothing_builds_the_automated_invocation_yet(self):
        holders = set()
        for folder, pattern in (("tools", "*.py"), ("scripts", "**/*.py"), ("scripts", "**/*.ps1"), ("tools/Launcher", "*.cs")):
            for path in (ROOT / folder).glob(pattern):
                text = path.read_text("utf-8-sig", errors="replace")
                if path.suffix == ".py":
                    code = [n.value for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]  # strings, not comments
                else:
                    code = [line for line in text.splitlines() if not line.lstrip().startswith(("#", "//"))]
                if any("TrialAutomatedInputs" in piece for piece in code):
                    holders.add(path.relative_to(ROOT).as_posix())
        # S5a-4b: autopilot (tools/autopilot.py, ObservedRuntime.command) is the one builder of the automated invocation, exactly as this test announced; nothing else is
        self.assertEqual(holders, {"scripts/runtime/Invoke-QaLaunch.ps1", "tools/autopilot.py"})

    def test_the_legacy_main_flow_follows_the_automated_branch_unchanged(self):
        call = self.text.index("if ($automated) { Invoke-QaAutomatedLaunch; exit 1 }")
        legacy = self.text.index("[void](Get-QaMo2Root)  # a launch without a configured MO2 root stops before anything starts")
        self.assertLess(call, legacy)
        self.assertLess(legacy, self.text.index("$game = Start-QaGame -ProfileName $ProfileName -LaunchRecord $launchRecord"))
        self.assertEqual(self.text.count("$game = Start-QaGame"), 1)
        self.assertEqual(self.text.count("$result.not_started = 'OWNER_ACTIVE'"), 1)
        self.assertEqual(self.text.count("Move-QaStraySaveFiles -Since"), 1)  # the automated mode never calls it
        main = ps_function(self.text, "Invoke-QaAutomatedLaunch")
        for forbidden in ("Move-QaStraySaveFiles", "Save-QaScreenBounded", "qa_pilot", "qa_vision", "Test-QaFormalSaves ", "Invoke-QaRecordedNative", "Stop-QaTrialBinding", "-Pilot"):
            self.assertNotIn(forbidden, main + ps_function(self.text, "Invoke-QaAutoPreaudit"), forbidden)
        # the unbound hooks inside the legacy trial functions leave a legacy launch as it was
        self.assertIn("if ($null -eq $script:QaAuto -and ((Test-Path -LiteralPath $pendingMarker)", self.text)
        self.assertIn("$myGamesRaw = if ($null -ne $script:QaAuto) { Get-QaMyGamesRoot } else {", self.text)
        self.assertIn("if (-not $covered -and -not (Test-QaAutoExempt $need $mo2 $profilesDir))", self.text)
        self.assertEqual(self.text.count("[Environment]::GetFolderPath('MyDocuments')"), 2)  # the legacy two: the automated mode asks the library seam instead

    def test_the_parameters_are_the_two_new_ones_and_the_legacy_ones(self):
        block = self.text[self.text.index("param("):self.text.index("\n)\n")]
        names = re.findall(r"\$(\w+)(?:\s*=|,|\s*$)", block, re.M)
        for new in ("TrialAutomatedInputs", "PreauditTimeoutSec"):
            self.assertIn(new, names)
        self.assertEqual(len(names), 22)  # MIN-2b (P-L0F0): -TrialAdmission is gone
        self.assertNotIn("TrialAdmission", names)
        for gone in ("TrialAdmission", "trialHasAdmission", "$T.admission", "$t.admission", "$admissionBinding", "--admission"):
            self.assertNotIn(gone, self.text, gone)
        self.assertEqual(self.text.count("admission = $null"), 2)  # the binding documents keep the key, null in v1 and v2
        self.assertIn("[ValidateRange(60,900)][int]$FrameSeconds = 180", self.text)  # untouched

    def test_the_budget_guard_before_the_game_and_no_prompt_output_in_the_helpers(self):
        self.assertIn("$script:QaAutoClock.Elapsed.TotalSeconds + $script:QaAutoPostStart -gt $script:QaAutoStageLimit", self.text)
        for name in ("Test-QaAutoPolicy", "Test-QaAutoDedicated", "Test-QaAutoProgramManifest", "Test-QaAutoExempt", "Read-QaAutoInputs", "Test-QaAutoMarkerBinding"):
            body = ps_function(self.text, name)
            self.assertNotIn("Write-Output", body, name)
            self.assertNotIn("Stop-QaPreRefusal", body, name)
            self.assertNotIn("exit ", body, name)
        for name in ("Stop-QaPreRefusal", "Complete-QaAuto"):
            self.assertIn("exit", ps_function(self.text, name))

    def test_the_marker_verdict_path_is_a_new_file_of_the_temp_folder_and_the_producer_makes_no_folder(self):
        """MARKER-FIX-1: tools/modops.py refuses a dedicated-instance output inside %LOCALAPPDATA%\\SkyrimModOps, where the launcher keeps every run (QS5 attempt 3). The verdict of
        `autopilot --verify-launch-marker` therefore goes to a new file directly in [IO.Path]::GetTempPath() (the launcher's own pattern), read back as before. The producer creates no folder
        (the CLI judges the path before anything is written: Astra A1), refuses a path that already exists and deletes only the file it proved absent before the call (Astra A2)."""
        helper = ps_function(self.text, "Get-QaAutoVerdictPath")
        self.assertIn("[IO.Path]::GetTempPath()", helper)
        self.assertIn("('modops-qa-' + $Session + '-' + [guid]::NewGuid().ToString('N') + '.json')", helper)
        self.assertIn("if ($Session -cnotmatch '^[0-9a-f]{32}\\z') { throw", helper)
        for forbidden in ("$RunDir", "$OutDir", "LocalApplicationData", "LOCALAPPDATA", "SkyrimModOps", "CreateDirectory", "New-Item", "Delete"):
            self.assertNotIn(forbidden, helper, forbidden)
        body = ps_function(self.text, "Test-QaAutoMarkerBinding")
        self.assertIn("$json = Get-QaAutoVerdictPath $Session", body)
        self.assertIn("if ([IO.File]::Exists($json) -or [IO.Directory]::Exists($json)) { return $false }\n    $owned = $true\n    $native = Invoke-QaAutoNative 'marker'", body)
        self.assertIn("'--verify-launch-marker', $RunDir, '--session', $Session, '--json', $json)", body)
        self.assertIn("(Read-QaTrialFile $json 65536 'marker verdict')", body)
        for forbidden in ("Join-Path", "$RunDir)", "work\\", "qa-marker", "LocalApplicationData", "CreateDirectory", "New-Item", "Directory]::Delete", "Remove-Item", "-Recurse"):
            self.assertNotIn(forbidden, body, forbidden)
        self.assertEqual(body.count("$owned = $true"), 1)
        self.assertEqual(body.count("::Delete("), 1)
        self.assertRegex(body, r"  finally \{ try \{ if \(\$owned -and \$json -and \[IO\.File\]::Exists\(\$json\)\) \{ \[IO\.File\]::Delete\(\$json\) \} \} catch \{ \} \}\s*\}\s*\Z")

    def test_the_audit_of_the_dedicated_outputs_the_producer_asks_for(self):
        """MARKER-FIX-1 audit pin: the only command of this script whose output tools/modops.py guards with dedicated_output_check is `autopilot --verify-launch-marker`, once. The
        `--json` of autonomy-status is written by write_json without that guard (it stays in the run folder); the dedicated-instance, recovery and route-state commands are not run here."""
        code = "\n".join(line for line in self.text.splitlines() if not line.lstrip().startswith("#"))
        self.assertEqual(code.count("--verify-launch-marker"), 1)
        self.assertEqual(code.count("'--json', $json"), 2)  # the marker verdict and autonomy-status (the legacy vision call names its own file)
        self.assertEqual(code.count("'autonomy-status', '--json', $json)"), 1)
        for name in ("'dedicated-instance'", "'--recover-launch'", "'route-state'", "'--for-mark'"):
            self.assertNotIn(name, code, name)
        policy = ps_function(self.text, "Test-QaAutoPolicy")
        self.assertIn("$json = Join-Path $RunDir ('work\\qa-autonomy-'", policy)
        modops_text = (ROOT / "tools/modops.py").read_text("utf-8")
        status = modops_text[modops_text.index("def cmd_autonomy_status(args):"):modops_text.index("def cmd_route_state(args):")]
        self.assertIn("write_json(Path(args.json), result)", status)
        for guarded in ("dedicated_output_check", "dedicated_publish"):
            self.assertNotIn(guarded, status)


class DefaultInstanceAuditTests(apt.ProtectionFixture):
    """PROD-15: the producer's children see the dedicated root as DEFAULT_MO2 (its MODOPS_MO2_ROOT); the autopilot's own audit saw the owner's
    real instance. One real offline trial is audited under both: the same findings, the same human actions."""

    def test_the_audit_does_not_depend_on_which_instance_is_the_default(self):
        (self.game_data.parent / "Skyrim_Default.ini").write_bytes(apt.S34N_INI)  # a seeded INI and a packed archive: an audit with findings to compare
        self.add(1, members={"One.esp": apt.plugin(), "One.bsa": apt.s34n_bsa()})
        rows = self.intake()
        planned = self.plan_downloads([self.inspect(row) for row in rows], {r["intake"]["id"]: r["requirements"] for r in rows})
        self.trial = apt.ap.TrialStages(self.store, planned["plan_path"], "hardware.json", self.mo2, "Equality", self.policy, before_mutation=self.before, owner_active=self.active)
        acquired = self.trial.acquire("eq/acquire")
        installed = self.trial.install_trial(acquired["manifest_path"], "eq/install")
        real = self.root / "real-instance"
        (real / "mods").mkdir(parents=True)
        (real / "profiles").mkdir()
        rows = []
        for number, default in enumerate((str(self.mo2), str(real))):
            with mock.patch.object(modops, "DEFAULT_MO2", default):
                audited = self.audit_trial(installed["receipt_path"], f"eq/audit{number}")
            outcome = json.loads(self.store.read(audited["outcome"]))
            report = json.loads(self.store.read(outcome["report"]))
            rows.append((outcome["exit"], sorted((f["code"], f["severity"]) for f in report["findings"]), sorted(h["code"] for h in report["human_actions"]),
                         report["audit"]["result"]))
        self.assertEqual(rows[0], rows[1])
        self.assertEqual(rows[0][0], 3)
        self.assertTrue(rows[0][1] and rows[0][2])  # a comparison of real findings, not of two empty lists


if __name__ == "__main__":
    unittest.main()
