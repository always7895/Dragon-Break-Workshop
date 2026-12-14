"""M6-C: stale crash logs, benign E4+ notices, save plugin limits, doctor play verdict and launcher maintenance tools."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT
import modops_audit
import modops_loggates as lg
import test_m5b_optimize_and_doctor as _m5b

LAUNCHER = ROOT / "tools" / "launcher"
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
MERGE = "[03:24:08.037] [1] [W] Failed to dispatch message to MergeMapper"
NOT_LOADED = "[03:24:08.040] [1] [E] Plugin Unofficial Patch.esp is not loaded, skipping configs"
BAD_KEY = "[03:24:08.050] [1] [E] Error: invalid key. Key should begin with $."


class CrashStaleness(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.ctx.ini = self.base / "ini"
        (self.ctx.ini / "SKSE").mkdir(parents=True)
        self.log = self.ctx.ini / "SKSE" / "crash-2026-12-06.log"
        self.log.write_text(_m5b.CRASH_NIF, encoding="utf-8")
        os.utime(self.log, (1_000_000, 1_000_000))
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MODOPS_CRASH_DIR", None)

    def report(self, name, data, mtime):
        (p := self.ctx.profile_dir / f"modops-{name}.json").write_text(json.dumps(data), encoding="utf-8")
        os.utime(p, (mtime, mtime))

    def test_since_marks_stale_but_keeps_evidence(self):
        fresh, old = lg.diagnose_crash_log(self.log), lg.diagnose_crash_log(self.log, since=2_000_000)
        self.assertEqual((False, 1_000_000.0, True), (fresh["stale"], fresh["mtime"], old["stale"]))
        self.assertEqual({k: v for k, v in fresh.items() if k != "stale"}, {k: v for k, v in old.items() if k != "stale"})
        self.assertFalse(lg.diagnose_crash_log(self.log, since=500_000)["stale"])
        self.assertEqual("ABSENT", lg.diagnose_crash_log(None, since=1)["status"])

    def test_doctor_crash_is_stale_after_a_clean_run_only(self):
        self.assertFalse(modops_audit._latest_crash(self.ctx)["stale"])  # no run report
        self.report("verify", {"result": "FAILED"}, 2_000_000)
        self.report("done", {"status": "NOT_DONE"}, 2_000_000)
        self.assertFalse(modops_audit._latest_crash(self.ctx)["stale"])  # failed runs prove nothing
        self.report("verify", {"result": "VERIFY_PASS"}, 900_000)
        self.assertFalse(modops_audit._latest_crash(self.ctx)["stale"])  # the crash came after the pass
        self.report("done", {"status": "DONE"}, 2_000_000)
        rep = modops_audit._latest_crash(self.ctx)
        self.assertEqual(("DIAGNOSED", True, "skyrimse.exe"), (rep["status"], rep["stale"], rep["module"].lower()))
        self.assertEqual(2_000_000, modops_audit._last_clean_run(self.ctx))


class BenignRuleNotices(unittest.TestCase):
    def test_optional_mod_absent_is_info_not_warn(self):
        out = lg.gate_rule_log(f"{MERGE}\n{NOT_LOADED}\n[I] 12 swaps\n")
        self.assertEqual(("INFO", 0, 0, 2, False), (out["status"], out["errors"], out["warnings"], out["benign_warnings"], out["blocking"]))
        self.assertEqual(("PASS", 0), (lg.gate_rule_log("[I] 0 invalid entries\n")["status"], lg.gate_rule_log("[I] ok\n")["benign_warnings"]))

    def test_real_errors_win_and_lead_the_samples(self):
        out = lg.gate_rule_log(f"{MERGE}\n[W] [ANY] SKIP - (form not found)\n{NOT_LOADED}\n{BAD_KEY}\n")
        self.assertEqual(("WARN", 1, 1, 2), (out["status"], out["errors"], out["warnings"], out["benign_warnings"]))
        self.assertIn("invalid key", out["samples"][0])
        self.assertIn("SKIP", out["samples"][1])
        self.assertEqual(("WARN", 0, 1), (lambda r: (r["status"], r["errors"], r["warnings"]))(lg.gate_rule_log("[W] [ANY] SKIP - x\n" + MERGE)))


class SavePluginLimits(FakeMO2, unittest.TestCase):
    ess = _m5b.RuleLogsAndSaves.ess

    def health(self, full, light):
        det = {"full": ["x.esp"] * full, "light": ["y.esl"] * light, "verified": True}
        with mock.patch("modops_vfs_engine.save_details", return_value=det):
            return lg.inspect_save_health(self.ctx)

    def test_plugin_limit_warnings(self):
        self.ess("a.ess")
        self.assertEqual(("PASS", []), (lambda r: (r["status"], r["saves"][0]["reasons"]))(self.health(244, 3800)))
        rep = self.health(245, 3801)
        self.assertEqual(("WARN", ["PLUGINS_FULL_OVER_244", "PLUGINS_LIGHT_OVER_3800"], 245), (rep["status"], rep["saves"][0]["reasons"], rep["saves"][0]["plugins_full"]))
        self.assertEqual(["PLUGINS_LIGHT_OVER_3800"], self.health(10, 3900)["saves"][0]["reasons"])


class DoctorVerdict(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.ctx.ini = self.base / "ini"
        (self.ctx.profile_dir / "modlist.txt").write_text("", encoding="utf-8")
        for name, data in (("capacity", {"counts": {"full": 136, "light": 953}, "limit_full": 254, "limit_light": 4096, "over_capacity": False}),
                           ("refcount", {"spec_count": 319446, "spec_threshold": 800000, "status": "REPORT"}), ("done", {"status": "DONE", "generated_at": "t"}),
                           ("finalscan", {"ok": True, "counts": {"english_left": 0}})):
            self.write(name, data)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MODOPS_CRASH_DIR", None)

    def write(self, name, data): (self.ctx.profile_dir / f"modops-{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def doctor(self):
        with mock.patch("modops_size.scale_ceiling_report", create=True, new=None):
            return modops_audit.run_doctor(self.ctx, os_audit={"summary": {"OPTIMAL": 9}})

    def test_ready_headroom_and_lines(self):
        rep = self.doctor()
        self.assertEqual({"ready": True, "blockers": []}, rep["ready_to_play"])
        self.assertEqual(("headroom", 118, 3143, 480554), tuple(rep["scale_ceiling"][k] for k in ("source", "full_free", "light_free", "ref_handles_free")))
        lines = modops_audit.doctor_lines(rep)
        self.assertEqual(9, len(lines))
        self.assertTrue(lines[0].startswith("[doctor] ready to play: YES; OS/GPU:"))
        with mock.patch("modops_size.scale_ceiling_report", create=True, return_value={"source": "size", "ceiling": 3000}) as sc:
            self.assertEqual({"source": "size", "ceiling": 3000}, modops_audit.run_doctor(self.ctx, os_audit={})["scale_ceiling"])
        sc.assert_called_once_with(self.ctx)

    def test_blockers_stale_crash_and_top_rule_error(self):
        self.write("capacity", {"counts": {"full": 255, "light": 1}, "limit_full": 254, "limit_light": 4096, "over_capacity": True})
        self.write("refcount", {"spec_count": 800000, "spec_threshold": 800000})
        self.write("finalscan", {"ok": False, "counts": {"english_left": 3}})
        (skse := self.ctx.ini / "SKSE").mkdir(parents=True)
        (skse / "po3_KeywordItemDistributor.log").write_text(f"{MERGE}\n{BAD_KEY}\n", encoding="utf-8")
        (skse / "SkyPatcher.log").write_text(f"{NOT_LOADED}\n", encoding="utf-8")
        (crash := skse / "crash-1.log").write_text(_m5b.CRASH_NIF, encoding="utf-8")
        os.utime(crash, (1_000_000, 1_000_000))
        rep = self.doctor()
        self.assertEqual(["OVER_CAPACITY", "REF_HANDLES_OVER_800K", "CHT_FINALSCAN_FAIL", "CHT_ENGLISH_LEFT"], rep["ready_to_play"]["blockers"])
        self.assertEqual(("WARN", 1, 1, "INFO", 1), (rep["e4_extended"]["kid"]["status"], rep["e4_extended"]["kid"]["errors"], rep["e4_extended"]["kid"]["benign_warnings"],
                                                     rep["e4_extended"]["skypatcher"]["status"], rep["e4_extended"]["skypatcher"]["benign_warnings"]))
        self.assertTrue(rep["crash"]["stale"])  # modops-done.json DONE is newer than the crash
        lines = modops_audit.doctor_lines(rep)
        self.assertEqual(9, len(lines))
        self.assertIn("ready to play: NO ['OVER_CAPACITY'", lines[0])
        self.assertIn("; kid error: [03:24:08.050] [1] [E] Error: invalid key", lines[6])
        self.assertTrue(lines[8].startswith("[doctor] crash: DIAGNOSED [stale] SkyrimSE.exe"))
        os.utime(crash, None)
        rep = self.doctor()
        self.assertIn("FRESH_CRASH", rep["ready_to_play"]["blockers"])
        self.assertNotIn("[stale]", modops_audit.doctor_lines(rep)[8])

    def test_verdict_ignores_unknown_optional_data(self):
        base = {"capacity": {}, "ref_handles": {}, "cht": {}, "crash": {"status": "NONE"}, "save_health": {"status": "ABSENT"}}
        self.assertEqual({"ready": True, "blockers": []}, modops_audit._ready_to_play(base))
        self.assertEqual(["SAVES_FAIL"], modops_audit._ready_to_play({**base, "save_health": {"status": "FAIL"}})["blockers"])
        for bad in ({"crash": {"status": "ERROR"}}, {"save_health": {"status": "ERROR"}}):  # a check that raised proves nothing
            self.assertEqual(["CHECK_ERROR"], modops_audit._ready_to_play({**base, **bad})["blockers"])


class LauncherMaintenanceTools(unittest.TestCase):
    def setUp(self):
        self.ui, self.program = ((LAUNCHER / n).read_text(encoding="utf-8") for n in ("UI.cs", "Program.cs"))

    def test_csharp5_only(self):
        for name, text in (("UI.cs", self.ui), ("Program.cs", self.program)):
            self.assertNotIn("\r", text, name)
            self.assertIsNone(re.search(r'(?<=[\s(=,+:?])\$@?"|\?\.[A-Za-z_]|\bnameof\s*\(|\?\?=', text), name)
            self.assertIsNone(re.search(r"^\s*(?:(?:internal|private|public|protected|static|override|readonly)\s+)+[\w<>\[\],. ]+\s+\w+\s*(?:\([^)]*\))?\s*=>", text, re.M), name)

    def test_strings_and_subcommand_wiring(self):
        for key, zh, en in (("toolsMenu", "維護工具", "Tools"), ("doctor", "全系統健檢", "Health Check"), ("optimize", "系統與遊戲最佳化", "Optimize"),
                            ("update", "更新模組", "Update Mods"), ("tierExpand", "擴充模組規模", "Expand Tier")):
            self.assertIn(f'{{"{key}",new[]{{"{zh}","{en}"}}}}', self.ui)
        for tok in ('ToolKeys = { "doctor", "optimize", "update", "tierExpand" }', 'return "doctor" + p', '"optimize" + p + " --apply"',
                    '"update" + p + " --apply"', '"tier-expand" + p + " --curate-to " + target + " --include-tier-upgrades --zero-full-slots --apply"', '"-B -u tools/modops.py " +',
                    "StartRun(key)", "toolCommand = tool", "(toolCommand != null || stages.Booted)", "tools.Enabled = false", "tools.Enabled = true",
                    "Math.Min(10000, Math.Max(2000, size + 500))", "addMods.Enabled = false;"):
            self.assertIn(tok, self.ui)
        self.assertIn('LauncherForm.ToolArgs("tierExpand", "Main", 1500) == "tier-expand --profile \\"Main\\" --curate-to 2000 --include-tier-upgrades --zero-full-slots --apply"', self.program)
        # curate_tier_batch accepts 2000..10000 only, so Smoke (0) and tier 1000 must expand to 2000.
        self.assertIn("LauncherForm.NextTier(0) == 2000 && LauncherForm.NextTier(1000) == 2000", self.program)
        self.assertNotIn("Math.Max(1000, size + 500)", self.ui)
        src = [(LAUNCHER / n).read_text(encoding="utf-8") for n in ("Program.cs", "UI.cs", "Runtime.cs", "Icon.cs", "AddMods.cs")]
        self.assertLess(sum(len(t.splitlines()) for t in src), 2000)
        import modops
        for argv in (["doctor", "--profile", "P"], ["optimize", "--profile", "P", "--apply"], ["update", "--profile", "P", "--apply"],
                     ["tier-expand", "--profile", "P", "--curate-to", "4000", "--include-tier-upgrades", "--zero-full-slots", "--apply"]):
            with mock.patch.object(modops, "run_health_command", return_value=0) as h, mock.patch.object(modops, "run_update", return_value=0) as u, \
                    mock.patch.object(modops, "run_tier_expand_command", return_value=0) as t:
                self.assertEqual(0, modops.main(argv), argv)
            self.assertEqual(1, h.call_count + u.call_count + t.call_count, argv)

    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_offline_build_and_self_test(self):
        with tempfile.TemporaryDirectory(prefix="dbw-m6c-launcher-") as temp:
            exe = Path(temp) / "DragonBreak.exe"
            built = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(LAUNCHER / "build.ps1"), "-OutputFile", str(exe), "-NoManifest"],
                                   cwd=str(ROOT), capture_output=True, text=True, timeout=180)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            res = subprocess.run([str(exe), "--self-test"], cwd=temp, env=dict(os.environ, DRAGONBREAK_SELFTEST="1"), capture_output=True, text=True, timeout=60)
            self.assertEqual(0, res.returncode, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
