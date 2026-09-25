"""generate: rules-driven Pandora and PGPatcher runs with a stubbed MO2 tool runner, log checks and rollback (M09)."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes
from test_modops import _plugin

ROOT = Path(__file__).resolve().parents[1]
# The block Pandora 4.4 wrote to Engine.log on 2026-09-25 (names only; the surrounding lines are INFO/WARN/DEBUG noise).
ENGINE_LOG = """INFO : Skyrim Patcher 4.4.0-beta
WARN : FNIS Parser > Scan FNIS Animations > Precision in defaultmale > FAILED
INFO : Successfully merged OutputAnimData file
INFO : Pandora Mod 1 : Precision - v.1.0.0
INFO : Pandora Mod 2 : Precision - Attack Collision Fixes - v.1.0.0
INFO : Pandora Mod 3 : True Directional Movement - 360 Horse Archery - v.1.0.0
INFO : Pandora Mod 4 : True Directional Movement - Headtracking - v.1.0.0
INFO : Pandora Mod 5 : True Directional Movement - Procedural Leaning - v.1.0.0
INFO : Pandora Mod 6 : Payload Interpreter - v.1.0.0
INFO : Pandora Mod 7 : BFCO - Attack Behavior - v.1.0.0
INFO : Pandora Mod 8 : XPMSE Patch For Pandora - v.1.0.0
INFO : Pandora Mod 9 : Pandora Base - v.1.0.0
INFO : FNIS Mod 1 : FNIS_XPMSE_List
INFO : Mod settings saved.
"""
OBSERVED = ["Precision", "Precision - Attack Collision Fixes", "True Directional Movement - 360 Horse Archery",
            "True Directional Movement - Headtracking", "True Directional Movement - Procedural Leaning", "Payload Interpreter",
            "BFCO - Attack Behavior", "XPMSE Patch For Pandora"]
TRACKED = modops.load_rules(str(ROOT / "config" / "modops-rules.json"))


def info(name):
    return f"name={name}\r\nauthor=someone\r\nauto=null\r\n"


class PartsTests(unittest.TestCase):
    def test_active_mods_keep_order_and_flags(self):
        previous = [{"code": "patckf", "active": True, "priority": 1}, {"code": "bfco", "active": False, "priority": 2},
                    {"code": "gone", "active": True, "priority": 3}]
        codes = [("bfco", "BFCO - Attack Behavior"), ("pi_", "Payload Interpreter"), ("patckf", "Precision - Attack Collision Fixes")]
        rows, removed = modops.active_mods(previous, codes)
        self.assertEqual(rows, [{"code": "patckf", "active": True, "priority": 1}, {"code": "bfco", "active": False, "priority": 2},
                                {"code": "pi_", "active": True, "priority": 3}])
        self.assertEqual(removed, ["gone"])
        self.assertEqual(modops.active_mods(None, codes)[0][0], {"code": "bfco", "active": True, "priority": 1})

    def test_engine_log(self):
        problems, extra = modops.verify_pandora_log(ENGINE_LOG, OBSERVED)
        self.assertEqual((problems, extra), ([], ["Pandora Base"]))
        self.assertEqual(modops.verify_pandora_log(ENGINE_LOG, OBSERVED + ["Missing Mod"])[0], ["0 lines for 'Missing Mod'"])
        self.assertEqual(modops.verify_pandora_log(ENGINE_LOG + "ERROR : Behavior graph failed\n", OBSERVED)[0],
                         ["log: ERROR : Behavior graph failed"])
        self.assertTrue(modops.verify_pandora_log("INFO : nothing\n", [])[0])  # no mod line at all fails closed

    def test_done_pattern(self):
        done = TRACKED["generators"]["pgpatcher"]["done_pattern"]
        self.assertRegex("[2026-09-25 18:53:16.937] [info] PGPatcher took 63 seconds to complete (does not include time in user interface)", done)
        for progress in ("[info] Processing meshes 4512/15615", "[info] PGPatcher took a snapshot of load order", "[info] Took 63 seconds"):
            self.assertIsNone(re.search(done, progress))

    def test_triggers(self):
        pandora, pg = TRACKED["generators"]["pandora"], TRACKED["generators"]["pgpatcher"]
        behavior = {"Mod": ["nemesis_engine/mod/colis/info.ini"]}
        textures = {"Mod": ["textures/armor/steel/steel_n.dds", "textures/x_rmaos.dds", "textures/pbr/a/b.dds"]}
        self.assertTrue(modops.triggered_by(pandora, behavior))
        self.assertFalse(modops.triggered_by(pandora, textures))
        self.assertEqual(len(modops.triggered_by(pg, textures)), 3)
        self.assertFalse(modops.triggered_by(pg, behavior))
        self.assertTrue(modops.triggered_by(pandora, {"Mod": ["meshes/actors/character/animations/x/a.hkx"]}))
        self.assertFalse(modops.triggered_by(pg, {"Mod": ["textures/armor/steel/steel_d.dds"]}))

    def test_rules_reject_bad_generators(self):
        good = {"executable": "Pandora", "output_mod": "Pandora Output", "log": "{output}/Engine.log", "verify": "pandora_log",
                "timeout_s": 900, "triggers": ["Nemesis_Engine/**"]}
        self.assertEqual(modops._generators({"pandora": good}, "generators")["pandora"], good)
        for bad in (good | {"verify": "anything"}, good | {"timeout_s": 0}, good | {"close_on_done": True}, good | {"unknown": 1},
                    good | {"triggers": ["a/{b"]}, {k: v for k, v in good.items() if k != "log"}):
            with self.assertRaises(modops.ModopsError):
                modops._generators({"pandora": bad}, "generators")

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell 5.1 is not available")
    def test_invoke_script_reads_a_log_the_tool_holds_open(self):
        # PGPatcher keeps its log open for writing; the done-line check must still read it (and not raise).
        script = (ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1").as_posix()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "PGPatcher.log")
            probe = Path(tmp, "probe.ps1")
            probe.write_bytes(("\ufeff$ErrorActionPreference = 'Stop'\n"
                               "$ast = [Management.Automation.Language.Parser]::ParseFile('" + script + "', [ref]$null, [ref]$null)\n"
                               "foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and "
                               "$n.Name -in 'Read-SharedText', 'Test-DoneLine' }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }\n"
                               "$LogPath = '" + log.as_posix() + "'; $DonePattern = 'PGPatcher took (\\d+) seconds'\n"
                               "$start = (Get-Date).AddMinutes(-1); $result = [ordered]@{ done_seen = $false }\n"
                               "$w = [IO.File]::Open($LogPath, 'Create', 'Write', 'ReadWrite')\n"
                               "$b = [Text.Encoding]::UTF8.GetBytes(\"[info] PGPatcher took 63 seconds to complete`n\"); $w.Write($b, 0, $b.Length); $w.Flush()\n"
                               "try { Test-DoneLine; 'DONE=' + $result.done_seen } finally { $w.Dispose() }\n").encode("utf-8"))
            proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe)],
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, "DONE=True"), proc.stderr)

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell 5.1 is not available")
    def test_invoke_script_ignores_the_previous_runs_done_line(self):
        # PGPatcher appends to its old log: the previous run's done line must not count, only text written after the start.
        script = (ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1").as_posix()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "PGPatcher.log")
            log.write_bytes(b"[info] PGPatcher took 63 seconds to complete\n")
            probe = Path(tmp, "probe.ps1")
            probe.write_bytes(("﻿$ErrorActionPreference = 'Stop'\n"
                               "$ast = [Management.Automation.Language.Parser]::ParseFile('" + script + "', [ref]$null, [ref]$null)\n"
                               "foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and "
                               "$n.Name -in 'Read-SharedText', 'Test-DoneLine' }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }\n"
                               "$LogPath = '" + log.as_posix() + "'; $DonePattern = 'PGPatcher took (\\d+) seconds'\n"
                               "$start = (Get-Date).AddMinutes(-1); $result = [ordered]@{ done_seen = $false }\n"
                               "$bytes = [IO.File]::ReadAllBytes($LogPath); $script:logOffset = $bytes.Length\n"
                               "$script:logHead = $bytes[0..([Math]::Min(255, $bytes.Length - 1))]\n"
                               "Add-Content -LiteralPath $LogPath -Value '[info] Mesh Patcher Starting...'\n"
                               "Test-DoneLine; $first = $result.done_seen\n"
                               "Add-Content -LiteralPath $LogPath -Value '[info] PGPatcher took 12 seconds to complete'\n"
                               "Test-DoneLine; 'OLD=' + $first + ' NEW=' + $result.done_seen\n").encode("utf-8"))
            proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe)],
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, "OLD=False NEW=True"), proc.stderr)

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell 5.1 is not available")
    def test_invoke_script_reads_a_recreated_log_from_the_start(self):
        # PGPatcher recreates its log each run at about the old size: skipping the old length would miss the new done line.
        script = (ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1").as_posix()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "PGPatcher.log")
            log.write_bytes(b"[2026-09-26 01:00:00.000] [info] Welcome to PGPatcher\n" + b"x" * 200 + b"\n[info] PGPatcher took 40 seconds\n")
            probe = Path(tmp, "probe.ps1")
            probe.write_bytes(("﻿$ErrorActionPreference = 'Stop'\n"
                               "$ast = [Management.Automation.Language.Parser]::ParseFile('" + script + "', [ref]$null, [ref]$null)\n"
                               "foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and "
                               "$n.Name -in 'Read-SharedText', 'Test-DoneLine' }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }\n"
                               "$LogPath = '" + log.as_posix() + "'; $DonePattern = 'PGPatcher took (\\d+) seconds'\n"
                               "$start = (Get-Date).AddMinutes(-1); $result = [ordered]@{ done_seen = $false }\n"
                               "$bytes = [IO.File]::ReadAllBytes($LogPath); $script:logOffset = $bytes.Length\n"
                               "$script:logHead = $bytes[0..([Math]::Min(255, $bytes.Length - 1))]\n"
                               "[IO.File]::WriteAllText($LogPath, \"[2026-09-26 01:30:00.000] [info] Welcome to PGPatcher`n\" + ('y' * 180) + \"`n[info] PGPatcher took 46 seconds`n\")\n"
                               "Test-DoneLine; 'DONE=' + $result.done_seen\n").encode("utf-8"))
            proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe)],
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, "DONE=True"), proc.stderr)

    def test_invoke_script_has_bom_and_no_invoke_expression(self):
        data = (ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1").read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"Invoke-Expression", data)
        self.assertNotIn(b"\r\n", data)


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "executables": {"Pandora": "--auto_run -o \"{mods}\\Pandora Output\""},
                                          "generators": {k: v for k, v in TRACKED["generators"].items()}}), encoding="utf-8")
        self.guard = fake_tasklist("")
        self.guard.__enter__()
        previous = [{"code": "patckf", "active": True, "priority": 1}, {"code": "bfco", "active": False, "priority": 2},
                    {"code": "gone", "active": True, "priority": 3}]
        modlist = ("# header\r\n+Pandora Output\r\n+PGPatcher Output\r\n+DynDOLOD Output - E115\r\n+PatchA\r\n+BFCO\r\n+New Mod\r\n"
                   "-Disabled\r\n+Pandora Engine\r\n+PGPatcher 2\r\n+Textures\r\n")
        self.mo2 = make_mo2(self.tmp, mods={
            "PatchA": {"Nemesis_Engine/mod/patckf/info.ini": info("Precision - Attack Collision Fixes")},
            "BFCO": {"Nemesis_Engine/mod/bfco/info.ini": info("BFCO - Attack Behavior")},
            "New Mod": {"Nemesis_Engine/mod/pi_/info.ini": info("Payload Interpreter")},
            "Disabled": {"Nemesis_Engine/mod/xyz/info.ini": info("Disabled Patch")},
            "Pandora Engine": {"Pandora Behaviour Engine+.exe": b"MZ", "Nemesis_Engine/mod/snusnu/x.txt": b""},
            "PGPatcher 2": {"PGPatcher/PGPatcher.exe": b"MZ"},
            "Textures": {"textures/armor/steel_n.dds": b"DDS"},
            "Pandora Output": {"meta.ini": "[General]\nversion=1\n", "Pandora_Engine/ActiveMods.json": json.dumps(previous),
                               "meshes/actors/character/behaviors/0_master.hkx": b"old behavior"},
            "PGPatcher Output": {"meta.ini": "[General]\n", "PG_1.esp": _plugin([]), "textures/old.dds": b"old"},
            "DynDOLOD Output - E115": {"DynDOLOD.esp": _plugin([])}},
            profiles={"QA": {"modlist": modlist, "plugins": "# p\r\n*PG_1.esp\r\n*DynDOLOD.esp\r\n",
                             "loadorder": "PG_1.esp\r\nDynDOLOD.esp\r\n"}})
        mods = (self.mo2 / "mods").as_posix()  # MO2 writes binaries with forward slashes
        (self.mo2 / "ModOrganizer.ini").write_text(
            "[General]\ngameName=Skyrim Special Edition\n\n[customExecutables]\nsize=2\n"
            f"1\\title=Pandora\n1\\binary={mods}/Pandora Engine/Pandora Behaviour Engine+.exe\n1\\arguments=--old\n"
            f"2\\title=PGPatcher\n2\\binary={mods}/PGPatcher 2/PGPatcher/PGPatcher.exe\n2\\arguments=\n", encoding="utf-8")
        self.data = self.tmp / "Data"
        self.data.mkdir()
        (self.data / "Skyrim.esm").write_bytes(_plugin([]))
        self.lists = {n: (self.mo2 / "profiles" / "QA" / n).read_bytes() for n in ("modlist.txt", "plugins.txt", "loadorder.txt")}
        self.calls = []

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def generate(self, name, runner, *extra):
        out = self.tmp / "stage.json"
        with mock.patch.object(modops, "tool_runner", runner), mock.patch.object(modops, "GAME_DATA", str(self.data)):
            code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), "generate", name, "--profile", "QA",
                        "--apply", *extra])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def record(self, **kw):
        self.calls.append({"args": kw, "modlist": (self.mo2 / "profiles" / "QA" / "modlist.txt").read_text(encoding="utf-8"),
                           "plugins": (self.mo2 / "profiles" / "QA" / "plugins.txt").read_text(encoding="utf-8")})

    def lists_now(self):
        return {n: (self.mo2 / "profiles" / "QA" / n).read_bytes() for n in self.lists}

    def pandora_runner(self, mo2, profile, executable, arguments, log, gen, image, out_json):
        self.record(executable=executable, arguments=arguments, log=str(log), image=image)
        active = json.loads((mo2 / "mods" / "Pandora Output" / "Pandora_Engine" / "ActiveMods.json").read_text(encoding="utf-8"))
        names = {"patckf": "Precision - Attack Collision Fixes", "bfco": "BFCO - Attack Behavior", "pi_": "Payload Interpreter"}
        lines = [f"INFO : Pandora Mod {i} : {names[r['code']]} - v.1.0.0" for i, r in enumerate(active, 1) if r["active"]]
        log.write_text("INFO : Skyrim Patcher 4.4.0-beta\n" + "\n".join(lines) + "\nINFO : Pandora Mod 9 : Pandora Base - v.1.0.0\n", encoding="utf-8")
        hkx = mo2 / "mods" / "Pandora Output" / "meshes" / "actors" / "character" / "behaviors" / "0_master.hkx"
        hkx.parent.mkdir(parents=True)
        hkx.write_bytes(b"new behavior")
        return {"script_exit": 0, "exit_code": 0, "done_seen": False, "dialogs": []}

    def test_pandora_run_passes_and_cleans_up(self):
        code, stage = self.generate("pandora", self.pandora_runner)
        self.assertEqual((code, stage["status"]), (0, "PASS"))
        args = self.calls[0]["args"]
        self.assertEqual((args["executable"], args["image"]), ("Pandora", "Pandora Behaviour Engine+.exe"))
        self.assertEqual(args["arguments"], f"--auto_run -o \"{self.mo2 / 'mods'}\\Pandora Output\"")
        self.assertEqual(args["log"], str(self.mo2 / "mods" / "Pandora Output" / "Engine.log"))
        active = json.loads((self.mo2 / "mods" / "Pandora Output" / "Pandora_Engine" / "ActiveMods.json").read_text(encoding="utf-8"))
        self.assertEqual(active, [{"code": "patckf", "active": True, "priority": 1}, {"code": "bfco", "active": False, "priority": 2},
                                  {"code": "pi_", "active": True, "priority": 3}])
        self.assertIn(b"\r\n", (self.mo2 / "mods" / "Pandora Output" / "Pandora_Engine" / "ActiveMods.json").read_bytes())
        self.assertEqual((self.mo2 / "mods" / "Pandora Output" / "meta.ini").read_text(encoding="utf-8"), "[General]\nversion=1\n")
        self.assertEqual(self.lists_now(), self.lists)
        self.assertEqual([p.name for p in (self.mo2 / "mods").iterdir() if "rollback" in p.name], [])
        self.assertIn("CODE_REMOVED", [f["code"] for f in stage["findings"]])

    def test_failed_run_rolls_back_output_and_lists(self):
        before = tree_hashes(self.mo2 / "mods" / "Pandora Output")

        def silent(mo2, profile, executable, arguments, log, gen, image, out_json):
            self.record()
            return {"script_exit": 0, "exit_code": 0}

        code, stage = self.generate("pandora", silent)
        self.assertEqual((code, stage["status"]), (1, "FAIL"))
        self.assertEqual(tree_hashes(self.mo2 / "mods" / "Pandora Output"), before)
        self.assertEqual(self.lists_now(), self.lists)
        self.assertEqual([p.name for p in (self.mo2 / "mods").iterdir() if "rollback" in p.name], [])
        self.assertTrue(any("was not written" in f["detail"] for f in stage["findings"] if f["code"] == "GENERATOR_VERIFY"))

    def test_runner_crash_rolls_back(self):
        before = tree_hashes(self.mo2 / "mods" / "Pandora Output")

        def crash(*a, **kw):
            raise RuntimeError("runner died")

        with self.assertRaises(RuntimeError):
            self.generate("pandora", crash)
        stage = json.loads((self.tmp / "stage.json").read_text(encoding="utf-8"))
        self.assertEqual(stage["status"], "FAIL")
        self.assertEqual(tree_hashes(self.mo2 / "mods" / "Pandora Output"), before)
        self.assertEqual(self.lists_now(), self.lists)

    def test_not_triggered_is_skipped(self):
        ir = self.tmp / "install.json"
        ir.write_text(json.dumps({"schema": "modops.install-report.v1", "entries": [{"folder": "Textures", "status": "PASS"}]}), encoding="utf-8")
        before = tree_hashes(self.mo2)
        code, stage = self.generate("pandora", self.pandora_runner, "--changed-from", str(ir))
        self.assertEqual((code, stage["status"], self.calls), (0, "SKIPPED", []))
        self.assertEqual(tree_hashes(self.mo2), before)
        code, stage = self.generate("pgpatcher", lambda *a: {"script_exit": 1}, "--changed-from", str(ir))
        self.assertEqual(stage["status"], "FAIL")  # triggered by the textures, then the failed run is rolled back

    def test_pgpatcher_run(self):
        def pg(mo2, profile, executable, arguments, log, gen, image, out_json):
            self.record(arguments=arguments, log=str(log))
            out = mo2 / "mods" / "PGPatcher Output"
            (out / "PG_1.esp").write_bytes(_plugin([]))
            (out / "PG_2.esp").write_bytes(_plugin([]))
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text("[info] Processing meshes 10/20\n[info] PGPatcher took 63 seconds to complete\n", encoding="utf-8")
            return {"script_exit": 0, "exit_code": -1, "done_seen": True, "dialogs": [], "killed": True}

        code, stage = self.generate("pgpatcher", pg)
        self.assertEqual((code, stage["status"]), (0, "PASS"), stage["findings"])
        during = self.calls[0]
        self.assertIn("-DynDOLOD Output - E115", during["modlist"])
        self.assertIn("-PGPatcher Output", during["modlist"])
        self.assertIn("\nDynDOLOD.esp", during["plugins"])
        # MO2 runs the tool from its Data path, so usvfs puts the new log in overwrite (observed 2026-09-25)
        self.assertEqual(during["args"]["log"], str(self.mo2 / "overwrite" / "PGPatcher" / "log" / "PGPatcher.log"))
        self.assertEqual(self.lists_now()["modlist.txt"], self.lists["modlist.txt"])
        self.assertEqual((self.mo2 / "profiles" / "QA" / "plugins.txt").read_bytes(), b"# p\r\n*PG_1.esp\r\n*PG_2.esp\r\n*DynDOLOD.esp\r\n")
        self.assertFalse((self.mo2 / "mods" / "PGPatcher Output" / "textures" / "old.dds").exists())
        codes = [f["code"] for f in stage["findings"]]
        self.assertIn("PLUGIN_ACTIVATED", codes)
        self.assertIn("LOD_REGEN_SUGGESTED", codes)

    def test_profile_name_with_glob_characters_is_restored(self):
        # A profile such as "QA [v2]" must not be read as a glob when the lists are put back after the run.
        (self.mo2 / "profiles" / "QA").rename(self.mo2 / "profiles" / "QA [v2]")
        out = self.tmp / "stage.json"
        with mock.patch.object(modops, "tool_runner", lambda *a: {"script_exit": 1}), mock.patch.object(modops, "GAME_DATA", str(self.data)):
            code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), "generate", "pgpatcher",
                        "--profile", "QA [v2]", "--apply"])
        self.assertEqual((code, json.loads(out.read_text(encoding="utf-8"))["status"]), (1, "FAIL"))
        self.assertEqual({n: (self.mo2 / "profiles" / "QA [v2]" / n).read_bytes() for n in self.lists}, self.lists)

    def test_dry_run_changes_nothing(self):
        before = tree_hashes(self.mo2)
        out = self.tmp / "stage.json"
        with mock.patch.object(modops, "tool_runner", self.pandora_runner):
            code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), "generate", "pandora", "--profile", "QA"])
        self.assertEqual((code, self.calls), (0, []))
        self.assertEqual(tree_hashes(self.mo2), before)


if __name__ == "__main__":
    unittest.main()


class ReclaimStrayLogTests(unittest.TestCase):
    def test_moves_a_fresh_log_out_of_game_data_only(self):
        import os
        import time
        with tempfile.TemporaryDirectory() as tmp:
            data, out = Path(tmp, "Data"), Path(tmp, "Pandora Output")
            data.mkdir(); out.mkdir()
            saved = modops.GAME_DATA
            modops.GAME_DATA = str(data)
            try:
                started = time.time()
                (data / "Engine.log").write_text("INFO : Pandora Mod 1 : X\n")
                self.assertTrue(modops.reclaim_stray_log(out / "Engine.log", started))
                self.assertFalse((data / "Engine.log").exists())
                self.assertIn("Pandora Mod 1", (out / "Engine.log").read_text())
                # the output already has this run's log: a newer stray copy is left alone
                (data / "Engine.log").write_text("other\n")
                self.assertFalse(modops.reclaim_stray_log(out / "Engine.log", started))
                # an old stray log (before the run) is never taken for this run's
                (out / "Engine.log").unlink()
                os.utime(data / "Engine.log", (started - 60, started - 60))
                self.assertFalse(modops.reclaim_stray_log(out / "Engine.log", started))
            finally:
                modops.GAME_DATA = saved


class DialogRulesTests(unittest.TestCase):
    def test_ignore_dialog_is_validated_and_declared(self):
        gen = {"executable": "PGPatcher", "output_mod": "PGPatcher Output", "log": "overwrite/PGPatcher/log/PGPatcher.log",
               "timeout_s": 60, "verify": "pg_plugins", "triggers": ["meshes/**"], "ignore_dialog": ["^PGPatcher Generation Progress"]}
        self.assertEqual(modops._generators({"pgpatcher": gen}, "generators")["pgpatcher"]["ignore_dialog"], gen["ignore_dialog"])
        with self.assertRaises(modops.ModopsError):
            modops._generators({"pgpatcher": gen | {"ignore_dialog": ["(unclosed"]}}, "generators")
        script = (ROOT / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("[string]$IgnoreDialog", script)
        # progress windows are filtered before the unknown-dialog check, and a dialog after the done line is not an error
        self.assertLess(script.index("$_ -notmatch $IgnoreDialog"), script.index("Stop-Tool 'DIALOG_UNKNOWN'"))
        self.assertIn("-not $result.done_seen -and", script)


class PgLogVerifyTests(unittest.TestCase):
    def _output(self, tmp):
        out = Path(tmp, "PGPatcher Output")
        out.mkdir()
        tes4 = b"TES4" + (0).to_bytes(4, "little") + b"\0" * 16
        (out / "PG_1.esp").write_bytes(tes4)
        return out

    def test_errors_warn_and_only_this_runs_critical_fails(self):
        import datetime
        import time
        with tempfile.TemporaryDirectory() as tmp:
            out = self._output(tmp)
            started = time.time()
            stamp = lambda t: datetime.datetime.fromtimestamp(t).strftime("[%Y-%m-%d %H:%M:%S.000]")
            old = f"{stamp(started - 3600)} [critical] Output directory cannot be the same directory as your data folder.\n"
            new = (f"{stamp(started + 5)} [error] Failed to copy model record: Skyrim.esm / 10D08C\n"
                   f"{stamp(started + 6)} [error] Failed to copy model record: Skyrim.esm / 0ECA5B\n"
                   f"{stamp(started + 7)} [info] PGPatcher took 49 seconds to complete\n")
            rep = modops.StageReport("t")
            modops._REPORTS.append(rep)
            try:
                self.assertEqual(modops.verify_pg_output(out, old + new, started), [])
            finally:
                modops._REPORTS.remove(rep)
            warns = [f for f in rep.findings if f["code"] == "GENERATOR_LOG_ERROR"]
            self.assertEqual(len(warns), 1)
            self.assertTrue(warns[0]["detail"].startswith("2 x Failed to copy model record"))
            crit = f"{stamp(started + 8)} [critical] Failed to create output directory\n"
            self.assertEqual(len(modops.verify_pg_output(out, old + new + crit, started)), 1)


class PlaceAfterMastersTests(unittest.TestCase):
    @staticmethod
    def plugin(path, masters, esm=False):
        import struct
        body = b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode() + b"\0" + b"DATA" + struct.pack("<H", 8) + b"\0" * 8 for m in masters)
        path.write_bytes(b"TES4" + struct.pack("<III", len(body), 1 if esm else 0, 0) + b"\0" * 8 + body)
        return path

    def test_moves_after_last_master_but_before_lod(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = Path(tmp)
            prof = mo2 / "profiles" / "QA"
            prof.mkdir(parents=True)
            (prof / "plugins.txt").write_bytes(b"# h\r\n*PG_1.esp\r\n*A.esp\r\n*B.esp\r\n*DynDOLOD.esp\r\n")
            (prof / "loadorder.txt").write_bytes(b"PG_1.esp\nA.esp\nB.esp\nDynDOLOD.esp\n")
            pg = self.plugin(Path(tmp, "PG_1.esp"), ["Skyrim.esm", "B.esp"])
            esm = self.plugin(Path(tmp, "PGPatcher.esp"), ["B.esp"], esm=True)
            moved = modops.place_after_masters(mo2, "QA", {"PG_1.esp": pg, "PGPatcher.esp": esm}, ["DynDOLOD.esp"])
            self.assertEqual(moved, ["PG_1.esp"])
            self.assertEqual((prof / "plugins.txt").read_bytes(), b"# h\r\n*A.esp\r\n*B.esp\r\n*PG_1.esp\r\n*DynDOLOD.esp\r\n")
            self.assertEqual((prof / "loadorder.txt").read_bytes(), b"A.esp\nB.esp\nPG_1.esp\nDynDOLOD.esp\n")
            self.assertEqual(modops.place_after_masters(mo2, "QA", {"PG_1.esp": pg}, ["DynDOLOD.esp"]), [])


class PruneSnapshotsTests(unittest.TestCase):
    def test_keeps_the_newest_per_stage_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("generate-pandora-20260925T170000Z", "generate-pandora-20260925T171000Z", "generate-pandora-20260925T171000Z-2",
                         "generate-pandora-20260925T172000Z", "profile-sync-20260925T170000Z", "generate-pandora-notes"):
                (folder / name).mkdir()
            removed = modops.prune_snapshots(folder, "generate-pandora", keep=2)
            self.assertEqual(removed, ["generate-pandora-20260925T170000Z", "generate-pandora-20260925T171000Z"])
            self.assertEqual(sorted(p.name for p in folder.iterdir()),
                             ["generate-pandora-20260925T171000Z-2", "generate-pandora-20260925T172000Z", "generate-pandora-notes",
                              "profile-sync-20260925T170000Z"])
