"""Normal launcher routing with local successful substitutes; no live game, model or ETW calls."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from mo2fixture import make_mo2

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class LaunchLifecycleTests(unittest.TestCase):
    def test_normal_owned_completion_and_explicit_handoff(self):
        for keep_running in (False, True):
            with self.subTest(keep_running=keep_running), tempfile.TemporaryDirectory() as temp:
                # PowerShell expands 8.3 TEMP aliases in $PSScriptRoot; construct canonical inputs up front.
                root = Path(temp).resolve()
                mo2 = make_mo2(temp, profiles={"QA": {"modlist": "+A\r\n", "plugins": "*A.esp\r\n"}})
                runtime = root / "scripts" / "runtime"
                runtime.mkdir(parents=True)
                development = root / "scripts" / "development"
                development.mkdir()
                shutil.copyfile(ROOT / "scripts/runtime/Invoke-QaLaunch.ps1", runtime / "Invoke-QaLaunch.ps1")
                shutil.copyfile(ROOT / "scripts/development/Bounded-Native.ps1", development / "Bounded-Native.ps1")
                (root / "tools").mkdir()
                shutil.copyfile(ROOT / "tools/modops.py", root / "tools/modops.py")
                (root / "config").mkdir()
                (root / "config/modops-rules.json").write_text(json.dumps({"schema": "modops.rules.v1"}), encoding="utf-8")
                scenario = root / "normal.json"
                scenario.write_text('{"name":"normal"}', encoding="utf-8")
                events = root / "events.txt"
                skse = root / "skse64.log"
                skse.write_text("SKSE64 runtime: initialize\n", encoding="utf-8")
                os.utime(skse, (skse.stat().st_mtime + 60, skse.stat().st_mtime + 60))
                stub = r'''
$script:Mo2Root = $env:MODOPS_MO2_ROOT
function Record($event) { [IO.File]::AppendAllText($env:QA_TEST_EVENTS,($event+"`n")) }
function Get-QaMo2Root { $script:Mo2Root }
function Get-QaOwnedContract { $null }
function Get-ModOpsSetting($Name,$Key) { $null }
function Test-QaLocalSaves($Path) { $true }
function Get-QaOwnerIdleSeconds { 600.0 }
function Test-QaFormalSaves($Baseline) {
  Record 'formal'
  [IO.File]::AppendAllText(($env:QA_TEST_EVENTS+'.idle'),($env:MODOPS_QA_IDLE_S+"`n"))
  [pscustomobject]@{Pass=$true;Current=3;Added=@();Removed=@();Changed=@()}
}
function Start-QaGame($ProfileName,$LaunchRecord) {
  if (-not $LaunchRecord) { throw 'early launch record was not requested' }
  Record 'start'
  [IO.File]::WriteAllText($LaunchRecord,'{"pid":4241,"creation_filetime":"1","argv":["substitute"]}')
  [IO.File]::WriteAllText("$LaunchRecord.game.json",'{"pid":4242,"creation_filetime":"2"}')
  $p=[pscustomobject]@{Id=4242;StartTime=(Get-Date).AddSeconds(-25);HasExited=$false;ExitCode=0;MainWindowHandle=[IntPtr]123}
  $p|Add-Member ScriptMethod Refresh { }
  $script:QaTargetProcess=$p
  return $p
}
function Get-QaDialogs($Process) { @() }
function Test-QaGameFocused($Process,$Hwnd) { $true }
function Save-QaScreenBounded($Path,$Process,$Hwnd) { Record 'screen'; [IO.File]::WriteAllText($Path,'synthetic'); $Path }
function Stop-QaGame($Process) {
  Record 'stop'
  $script:QaGameStop='closed';$script:QaGameExitCode=0;$script:QaCleanupErrors=@()
  @()
}
function Move-QaStraySaveFiles($Since,$Destination,$QaSaves,$Baseline) {
  Record 'stray'; [pscustomobject]@{moved=@();left=@()}
}
# Isolate the real user's SKSE folder while forwarding only the fixture's other file operations.
function Test-Path([string]$LiteralPath) {
  if ($LiteralPath -like '*\My Games\Skyrim Special Edition\SKSE') { return $true }
  Microsoft.PowerShell.Management\Test-Path -LiteralPath $LiteralPath
}
function Get-ChildItem([string]$LiteralPath,[switch]$File,[string]$Filter) {
  if ($LiteralPath -like '*\My Games\Skyrim Special Edition\SKSE') { return Get-Item -LiteralPath $env:QA_TEST_SKSE }
  Microsoft.PowerShell.Management\Get-ChildItem @PSBoundParameters
}
'''
                (runtime / "SkyrimQa.ps1").write_text(stub, encoding="utf-8-sig")
                (runtime / "qa_pilot.py").write_text(
                    "import json,os,sys\nfrom pathlib import Path\n"
                    "out=Path(sys.argv[sys.argv.index('--out')+1]);out.mkdir(parents=True,exist_ok=True)\n"
                    "(out/'pilot.json').write_text(json.dumps({'scenario':'normal','result':'PASS','seconds':1}))\n"
                    "with open(os.environ['QA_TEST_EVENTS'],'a') as f:f.write('pilot-completed\\n')\n"
                    "print('owned pilot substitute complete')\n", encoding="utf-8")
                (runtime / "qa_vision.py").write_text(
                    "import json,os,sys\nfrom pathlib import Path\n"
                    "out=Path(sys.argv[sys.argv.index('--json')+1])\n"
                    "out.write_text(json.dumps({'results':[{'image':sys.argv[1],"
                    "'health_bar':{'answer':'yes'},'compass':{'answer':'yes'},"
                    "'menu_list':{'answer':'no'},'white_textures':{'answer':'no'}}]}))\n"
                    "with open(os.environ['QA_TEST_EVENTS'],'a') as f:f.write('vision-completed\\n')\n",
                    encoding="utf-8")
                ps = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                env = dict(os.environ, MODOPS_MO2_ROOT=str(mo2), MODOPS_QA_IDLE_S="1",
                           MODOPS_DECIDER_PYTHON=sys.executable, MODOPS_PYTHON=sys.executable,
                           MODOPS_NO_MODEL_CONFIG="1", MODOPS_NO_NEXUS_KEY="1", MODOPS_NEXUS_OFFLINE="1",
                           PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PSModulePath=str(ps.parent / "Modules"),
                           QA_TEST_EVENTS=str(events), QA_TEST_SKSE=str(skse))
                for name in ("MODOPS_TRIAL_QA_JOB", "MODOPS_TRIAL_QA_JOB_VERSION", "MODOPS_TRIAL_QA_SESSION"):
                    env.pop(name, None)
                out = root / "run"
                quote = lambda p: "'" + str(p).replace("'", "''") + "'"
                command = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); & " +
                           quote(runtime / "Invoke-QaLaunch.ps1") + " -ProfileName QA -OutDir " + quote(out) +
                           " -FormalSavesBaseline " + quote(root / "unused-baseline.json") +
                           " -ObserveSec 1 -ShotEverySec 1 -Pilot " + quote(scenario) + " -KeepLogs" +
                           (" -KeepRunning" if keep_running else ""))
                completed = subprocess.run([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                                           env=env, capture_output=True, encoding="utf-8", timeout=120)
                self.assertEqual(completed.returncode, 1 if keep_running else 0, completed.stdout + completed.stderr)
                result = json.loads((out / "result.json").read_text("utf-8-sig"))
                self.assertEqual(result["lifecycle_errors"], [])
                self.assertTrue((out / "launch-identity.json.game.json").is_file())
                pilot = json.loads((out / "pilot-1.native.json").read_text("utf-8-sig"))
                self.assertEqual(pilot["executable"], sys.executable)
                self.assertEqual(pilot["argv"], ["-B", str(runtime / "qa_pilot.py"), str(scenario),
                    "--pid", "4242", "--hwnd", "0x7B", "--creation-filetime", str(result["creation_filetime"]),
                    "--out", str(out / "pilot-normal")])
                self.assertIn("owned pilot substitute complete", pilot["native_result"]["Stdout"])
                self.assertTrue(pilot["native_result"]["RootProcessExited"])
                self.assertTrue(pilot["native_result"]["ProcessTreeClean"])
                sequence = events.read_text().splitlines()
                self.assertEqual(sequence.count("formal"), 2)
                self.assertEqual(Path(str(events) + ".idle").read_text().splitlines(), ["1", "1"])
                self.assertTrue((out / "verdict.json").is_file())
                self.assertFalse((out / "verdict.pending.json").exists())
                self.assertEqual(sequence[0:2], ["formal", "start"])
                if keep_running:
                    self.assertNotIn("stop", sequence)
                    self.assertNotIn("stray", sequence)
                    self.assertNotIn("vision-completed", sequence)
                    self.assertIn("formal_saves_handoff", result)
                    self.assertNotIn("formal_saves_after", result)
                else:
                    self.assertLess(sequence.index("pilot-completed"), sequence.index("stop"))
                    self.assertLess(sequence.index("stop"), sequence.index("stray"))
                    self.assertLess(sequence.index("stray"), len(sequence)-1)
                    self.assertEqual(sequence[-1], "vision-completed")
                    self.assertEqual((result["game_stop"], result["game_exit_code"]), ("closed", 0))
                    self.assertTrue(result["formal_saves_after"]["pass"])
                    self.assertEqual(result["verdict"], "PASS")
                verdict_native = json.loads((out / "verdict.native.json").read_text("utf-8"))
                self.assertEqual(verdict_native["native_result"]["ExitCode"], completed.returncode)


if __name__ == "__main__":
    unittest.main()
