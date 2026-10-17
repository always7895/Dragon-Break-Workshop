"""Normal launcher routing with local successful substitutes; no live game, model or ETW calls.

SX1: the System-One sidecar is the xor 1.2 llama-server; the launch asks `tools/system_one_client.py status` (a substitute here) with the
toolkit's Python before it uses the sidecar, and reads qa_vision's answers document and meta file (substitutes) for its vision rows."""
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
SIDECAR_URL = "http://127.0.0.1:8"  # what the substitute settings library hands to Invoke-QaLaunch.ps1; nothing listens there


@unittest.skipUnless(os.name == "nt", "Windows PowerShell")
class LaunchLifecycleTests(unittest.TestCase):
    def launch(self, temp, keep_running=False, sidecar="ready", vision_mode=""):
        """Build a substitute checkout under `temp`, run Invoke-QaLaunch.ps1 in Windows PowerShell and return what the tests inspect.

        sidecar: `ready` (the client substitute exits 0), `down` (exits 1) or `absent` (tools/system_one_client.py does not exist)."""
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
function Get-ModOpsSetting($Name,$Key) { if ($Key -eq 'system_one_url') { 'http://127.0.0.1:8' } else { $null } }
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
            "with open(os.environ['QA_TEST_EVENTS']+'.pilot-url','a') as f:f.write(os.environ.get('MODOPS_SYSTEM_ONE_URL','-')+'\\n')\n"
            "print('owned pilot substitute complete')\n", encoding="utf-8")
        # qa_vision's outputs as the launch reads them: the answers document (one row per frame hash) and the meta file that names the images
        # (the document opens with a decoy row no image has: a launch that took the first row for every image would read the wrong answers)
        # QA_TEST_VISION_MODE breaks the join one way at a time: missing_row, duplicate_row, missing_meta, short_frames, renamed_frame
        (runtime / "qa_vision.py").write_text(r'''import hashlib, json, os, sys
from pathlib import Path
mode = os.environ.get('QA_TEST_VISION_MODE', '')
out = Path(sys.argv[sys.argv.index('--json') + 1])
images = [Path(a) for a in sys.argv[1:sys.argv.index('--json')]]
def row(sha, values):
    return {'sha256': sha, 'size': [1, 1], 'answers': {k: {'answer': v, 'probabilities': {'no': 0.1, 'yes': 0.9}} for k, v in values.items()}}
good = {'health_bar': 'yes', 'compass': 'yes', 'menu_list': 'no', 'white_textures': 'no'}
shas = [hashlib.sha256(p.name.encode()).hexdigest() for p in images]
rows = [row('f' * 64, {k: 'UNSURE' for k in good})] + [row(s, good) for s in (shas[1:] if mode == 'missing_row' else shas)]
if mode == 'duplicate_row':
    rows.append(row(shas[0], good))
frames = [{'image': p.name, 'sha256': s} for p, s in zip(images, shas)]
if mode == 'short_frames':
    frames = frames[:-1]
if mode == 'renamed_frame':
    frames[0]['image'] = 'x-' + frames[0]['image']
out.write_text(json.dumps({'schema': 'modops.system-one-answers.v1', 'results': rows}))
if mode != 'missing_meta':
    Path(str(out) + '.meta.json').write_text(json.dumps({'frames': frames}))
with open(os.environ['QA_TEST_EVENTS'], 'a') as f: f.write('vision-completed\n')
with open(os.environ['QA_TEST_EVENTS'] + '.vision-url', 'a') as f: f.write(os.environ.get('MODOPS_SYSTEM_ONE_URL', '-') + '\n')
''', encoding="utf-8")
        client = root / "tools" / "system_one_client.py"
        if sidecar != "absent":
            client.write_text(
                "import os,sys\n"
                "ok = sys.argv[1:] == ['status', '--require-folder']\n"
                "with open(os.environ['QA_TEST_EVENTS']+'.client','a') as f:f.write(os.environ.get('MODOPS_SYSTEM_ONE_URL','-')+'\\n')\n"
                "print('{\"ok\": true}' if ok else '{}')\n"
                f"sys.exit({0 if sidecar == 'ready' else 1} if ok else 3)\n", encoding="utf-8")
        ps = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        env = dict(os.environ, MODOPS_MO2_ROOT=str(mo2), MODOPS_QA_IDLE_S="1", MODOPS_PYTHON=sys.executable,
                   MODOPS_NO_MODEL_CONFIG="1", MODOPS_NO_NEXUS_KEY="1", MODOPS_NEXUS_OFFLINE="1",
                   PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PSModulePath=str(ps.parent / "Modules"),
                   QA_TEST_EVENTS=str(events), QA_TEST_SKSE=str(skse), QA_TEST_VISION_MODE=vision_mode)
        for name in ("MODOPS_TRIAL_QA_JOB", "MODOPS_TRIAL_QA_JOB_VERSION", "MODOPS_TRIAL_QA_SESSION", "MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR"):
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
        return root, runtime, out, events, scenario, completed

    def test_normal_owned_completion_and_explicit_handoff(self):
        for keep_running in (False, True):
            with self.subTest(keep_running=keep_running), tempfile.TemporaryDirectory() as temp:
                root, runtime, out, events, scenario, completed = self.launch(temp, keep_running)
                self.assertEqual(completed.returncode, 1 if keep_running else 0, completed.stdout + completed.stderr)
                result = json.loads((out / "result.json").read_text("utf-8-sig"))
                self.assertEqual(result["lifecycle_errors"], [])
                self.assertTrue((out / "launch-identity.json.game.json").is_file())
                # the sidecar is asked with the toolkit's Python before any pilot or vision step, and the settings value reaches every child
                status = json.loads((out / "system-one-status.native.json").read_text("utf-8-sig"))
                self.assertEqual(status["executable"], sys.executable)
                self.assertEqual(status["argv"], ["-B", str(root / "tools" / "system_one_client.py"), "status", "--require-folder"])  # runtime QA needs a bound folder (L1F0)
                self.assertEqual(status["native_result"]["ExitCode"], 0)
                self.assertEqual(Path(str(events) + ".client").read_text().split(), [SIDECAR_URL])
                self.assertEqual(Path(str(events) + ".pilot-url").read_text().split(), [SIDECAR_URL])
                pilot = json.loads((out / "pilot-1.native.json").read_text("utf-8-sig"))
                self.assertEqual(pilot["executable"], sys.executable)
                self.assertEqual(pilot["argv"], ["-B", str(runtime / "qa_pilot.py"), str(scenario),
                    "--pid", "4242", "--hwnd", "0x7B", "--creation-filetime", str(result["creation_filetime"]),
                    "--out", str(out / "pilot-normal")])
                self.assertEqual(pilot["timeout_seconds"], 1800)  # the most Invoke-BoundedNative allows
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
                    # the vision rows keep the shape the verdict reads, built from the answers document and the meta file
                    vision = json.loads((out / "vision.native.json").read_text("utf-8-sig"))
                    self.assertEqual(vision["argv"][-2], "--json")
                    shots = [Path(a).name for a in vision["argv"][2:-2]]
                    self.assertTrue(shots and all(s.startswith("screen-") and s.endswith("s.png") for s in shots))
                    self.assertEqual([row["image"] for row in result["vision"]], shots)  # one row per image, in order
                    for row in result["vision"]:  # each row holds the answers of its own hash, never the decoy row's
                        self.assertEqual({k: v for k, v in row.items() if k != "image"},
                                         {"health_bar": "yes", "compass": "yes", "menu_list": "no", "white_textures": "no"})
                    self.assertEqual(result["white_textures_seen"], 0)
                    self.assertEqual(Path(str(events) + ".vision-url").read_text().split(), [SIDECAR_URL])
                    self.assertEqual(vision["timeout_seconds"], min(1800, 900 + 720 * (len(vision["argv"]) - 4)))  # 900 s to bind plus 720 s per frame, capped at the runner's 1800 s
                verdict_native = json.loads((out / "verdict.native.json").read_text("utf-8"))
                self.assertEqual(verdict_native["native_result"]["ExitCode"], completed.returncode)

    def test_the_vision_join_fails_closed_on_anything_but_a_clean_join(self):
        # L1F3: the meta file must name exactly the screenshots passed, in order, and the document holds one row per frame hash; an image without a row, a
        # missing meta file, a shortened or renamed frame list and a duplicated row all end the run as vision FAILED (a lifecycle error), never as a verdict on fewer images
        expected = {"missing_row": "gave no answers for", "missing_meta": "did not produce a successful vision result", "short_frames": "frames for",
                    "duplicate_row": "two rows for one frame hash", "renamed_frame": "names frame 0 as x-"}
        for mode, message in expected.items():
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                root, runtime, out, events, scenario, completed = self.launch(temp, vision_mode=mode)
                result = json.loads((out / "result.json").read_text("utf-8-sig"))
                self.assertEqual(result.get("vision"), "FAILED", (mode, result.get("lifecycle_errors"), (completed.stdout + completed.stderr)[-800:]))  # the evidence if the machine is loaded
                self.assertEqual(len(result["lifecycle_errors"]), 1, result["lifecycle_errors"])
                self.assertTrue(result["lifecycle_errors"][0].startswith("vision: "), result["lifecycle_errors"])
                self.assertIn(message, result["lifecycle_errors"][0])
                self.assertNotIn("white_textures_seen", result)
                self.assertEqual((result["verdict"], completed.returncode), ("FAIL", 1), completed.stdout + completed.stderr)

    def test_a_sidecar_that_is_not_ready_leaves_vision_unavailable_and_skips_the_pilot(self):
        for sidecar in ("down", "absent"):
            with self.subTest(sidecar=sidecar), tempfile.TemporaryDirectory() as temp:
                root, runtime, out, events, scenario, completed = self.launch(temp, sidecar=sidecar)
                result = json.loads((out / "result.json").read_text("utf-8-sig"))
                self.assertEqual(result["vision"], "UNAVAILABLE")
                self.assertEqual(result["lifecycle_errors"], [])
                self.assertFalse((out / "pilot-1.native.json").exists())  # no pilot runs without the sidecar: its missing pilot.json fails the verdict
                self.assertFalse((out / "vision.native.json").exists())
                self.assertEqual(result["verdict"], "FAIL")
                self.assertEqual(completed.returncode, 1, completed.stdout + completed.stderr)
                sequence = events.read_text().splitlines()
                self.assertNotIn("pilot-completed", sequence)
                self.assertNotIn("vision-completed", sequence)
                self.assertEqual((out / "system-one-status.native.json").is_file(), sidecar == "down")
                if sidecar == "down":
                    status = json.loads((out / "system-one-status.native.json").read_text("utf-8-sig"))
                    self.assertEqual(status["native_result"]["ExitCode"], 1)


if __name__ == "__main__":
    unittest.main()
