"""P3-T9: LOD trigger decoupled from the English-UI verdict, grass consumption policy, NGIO log proof."""
import json, sys, tempfile, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_ngio as ngio  # noqa: E402
import modops_uiqa  # noqa: E402
import modops_stability as stability  # noqa: E402

FROZEN = Path(__file__).resolve().parent / "fixtures" / "t9-world-english-only.json"

def _verdict(language="all_zh", screen="PASS"):
    lang = "PASS" if language == "all_zh" else "FAIL"
    att = [{"backend": "systemone", "status": lang, "reason": None}]
    return {"status": "PASS" if lang == "PASS" and screen == "PASS" else "FAIL", "attempts": att,
            "parts": {"screen": {"status": screen, "answer": {"choice": "screen_ok"}, "attempts": att},
                      "language": {"status": lang, "answer": {"choice": language}, "attempts": att}}}

def _ui(screen_fail=False):
    checks = []
    for name in ("inventory", "magic", "map", "skills"):
        eng = name in ("magic", "skills")
        v = _verdict("some_english" if eng else "all_zh", "FAIL" if screen_fail and name == "magic" else "PASS")
        checks.extend([{"name": name, "status": "FAIL" if eng else "PASS", "verdict": v}, {"name": name + "_closed", "status": "PASS", "proof": "NATIVE_MENU_CLOSED"}])
    return {"status": "UNVERIFIED", "reason": "UI_SCREEN_OR_NATIVE_UNVERIFIED", "phase": "all", "checks": checks, "missing": ["magic", "skills"],
            "navigation": [{"verdict": {"attempts": [{"status": "FAIL", "reason": None}]}, "first_verdict": {"parts": {"screen": {"status": "FAIL", "reason": "VISION_WRONG_CHOICE"}}}}]}

ENGLISH = _ui()

def world(**over):
    return {"status": "UNVERIFIED", "reason": "VISUAL_OR_ACTION_QA_UNVERIFIED", "startup": {"status": "PASS"}, "save_check": {"status": "PASS"},
            "game_closed": True, "profile_restored": True, "crashed": False, "camera_qa": {modops_uiqa.CAMERA_GATING_GROUP: {"status": "PASS"}},
            "combat_qa": {"status": "PASS"}, "qa_player_restore": {"status": "VERIFIED"}, "qa_equipment_restore": {"status": "VERIFIED"},
            "actions": {"status": "PASS"}, "extra_actions": {"status": "PASS"}, "ui_qa": dict(ENGLISH), **over}

class LodTrigger(unittest.TestCase):
    def ctx(self, data, settings=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        if data is not None: (Path(self.tmp.name) / "modops-world.json").write_text(json.dumps(data), encoding="utf-8")
        return types.SimpleNamespace(_go_report={"mode": "VERIFY", "game_closed": True}, local_settings=settings or {}, profile_dir=Path(self.tmp.name))

    def test_english_only_and_non_blocking_gates_allow_lod(self):
        due, why = modops._lod_decision(self.ctx(world()), 1)
        self.assertTrue(due and "outcome 1" in why, why)
        self.assertTrue(modops._lod_after_verify_due(self.ctx(world(combat_qa={"status": "PASS"}, perf={"status": "UNVERIFIED"}, log_gates={"status": "UNVERIFIED"})), 1))
        self.assertTrue(modops._lod_after_verify_due(self.ctx(None), 0))

    def test_blocking_failures_refuse_lod(self):
        for over in ({"status": "CRASH", "crashed": True}, {"crash": {"file": "x"}}, {"startup": {"status": "STARTUP_UNVERIFIED"}}, {"save_check": {"status": "FAIL"}}, {"save_check": {}}):
            due, why = modops._lod_decision(self.ctx(world(**over)), 1)
            self.assertFalse(due, over)
            self.assertIn("passed VERIFY", why)
        for over in ({"actions": {"status": "FAIL"}}, {"extra_actions": {"status": "UNVERIFIED"}}, {"combat_qa": {"status": "FAIL"}}, {"game_closed": False}):
            self.assertFalse(modops._lod_after_verify_due(self.ctx(world(**over)), 1), over)
        self.assertFalse(modops._lod_after_verify_due(self.ctx(None), 1) or modops._lod_after_verify_due(self.ctx(world(), {"lod_after_verify": False}), 1))

    def test_ui_failure_other_than_english_blocks(self):
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa=_ui(screen_fail=True))), 1)
                         or modops._lod_after_verify_due(self.ctx(world(ui_qa={"status": "UNVERIFIED"})), 1))
        for mut in (lambda b: b.__setitem__("missing", ["magic"]), lambda b: b.__setitem__("phase", "menus"), lambda b: b["checks"][0].__setitem__("status", "UNVERIFIED")):
            bad = _ui()
            mut(bad)
            self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa=bad)), 1))

    def test_frozen_live_english_only_report_and_combat_rules(self):
        data = json.loads(FROZEN.read_text(encoding="utf-8"))
        ok, why = modops._lod_world_verdict(data)
        self.assertTrue(ok, why)
        for restore in ("qa_player_restore", "qa_equipment_restore"):
            bad = json.loads(json.dumps(data))
            bad[restore] = {"status": "UNVERIFIED"}
            self.assertFalse(modops._lod_world_verdict(bad)[0], restore)
        w = world()
        del w["combat_qa"]
        self.assertTrue(not modops._lod_world_verdict(w)[0] and modops._lod_world_verdict(w, smoke=True)[0])
        w["combat_qa"] = {"status": "FAIL"}
        self.assertFalse(modops._lod_world_verdict(w, smoke=True)[0] or modops._lod_after_verify_due(self.ctx(world(combat_qa={"status": "UNVERIFIED"})), 1))
        w["combat_qa"] = {"status": "SKIPPED_SMOKE"}
        self.assertTrue(modops._lod_world_verdict(w)[0])

class CompletionDialog(unittest.TestCase):
    def test_texgen_exit_prompt_and_unsafe_buttons(self):
        tool = {"completion_dialog": gr.COMPLETION_DIALOGS["texgen"]}
        text = "tool dialog: TexGen: Exit TexGen, zip and exit, check log or restart? | done [buttons: Exit TexGen, Zip and Exit, Check Log, Restart]"
        self.assertEqual(("Exit TexGen", "", ""), (gr.completion_button(tool, text), gr.completion_button(tool, text.replace("Exit TexGen, Zip", "Zip")),
                                                   gr.completion_button(tool, "tool dialog: X: Something else? [buttons: OK]")))
        self.assertNotIn("xlodgen", gr.COMPLETION_DIALOGS)

class GrassPolicy(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.ini = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        self.ini.parent.mkdir(parents=True)
    def values(self): return stability._grass_ini_values(self.ini.read_text(encoding="utf-8"))
    def test_policy_keys_and_fade_follow_cache_status(self):
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\nExtend-grass-distance = false\nOnly-load-from-cache = false\n", encoding="utf-8")
        self.assertTrue(stability.grass_apply_policy(self.ctx, {"status": "PASS"})["applied"])
        got = self.values()
        for k in ("use-grass-cache", "extend-grass-distance", "only-load-from-cache"): self.assertEqual("true", got[("grassconfig", k)])
        self.assertNotIn("ballowloadgrass", self.ini.read_text(encoding="utf-8").casefold())
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = true\nExtend-grass-distance = false\nOnly-load-from-cache = true\n", encoding="utf-8")
        self.assertTrue(stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})["applied"])
        got2 = self.values()
        self.assertEqual(("false", "true", "false"), (got2[("grassconfig", "only-load-from-cache")], got2[("grassconfig", "use-grass-cache")], got2[("grassconfig", "extend-grass-distance")]))
        prefs, skyrim = self.ctx.profile_dir / "SkyrimPrefs.ini", self.ctx.profile_dir / "Skyrim.ini"
        prefs.write_text("[Grass]\nfGrassStartFadeDistance = 7000\n", encoding="utf-8")
        skyrim.write_text("[Grass]\nfGrassMaxStartFadeDistance = 7000\n", encoding="utf-8")
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\n", encoding="utf-8")
        stability.grass_apply_policy(self.ctx, {"status": "PASS"})
        self.assertEqual((2, True), (prefs.read_text(encoding="utf-8").count("12000"), "12000" in skyrim.read_text(encoding="utf-8")))
        stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})
        self.assertTrue("7000" in prefs.read_text(encoding="utf-8") and "7000" in skyrim.read_text(encoding="utf-8"))
        self.assertEqual({"Use-grass-cache", "Extend-grass-distance", "Only-load-from-cache"}, {k for _, k, _ in stability.GRASS_POLICY_KEYS})

class NgioLog(FakeMO2, unittest.TestCase):
    def test_cache_hit_lines_are_the_proof(self):
        log = self.ctx.ini / "SKSE" / "NGIO-NG.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("Grass Cache is Enabled. PrecacheGrass.txt is not detected, assuming normal usage.\nIndexed 9144 grass cache files for 5 worldspaces in 12.3 ms\n", encoding="utf-8")
        got = ngio.cache_consumption_evidence(self.ctx)
        self.assertEqual(("PASS", 9144, 5), (got["status"], got["indexed_files"], got["worldspaces"]))
        log.write_text("Grass Cache is Disabled\n", encoding="utf-8")
        self.assertEqual(("UNVERIFIED", "UNVERIFIED"), (ngio.cache_consumption_evidence(self.ctx)["status"], ngio.cache_consumption_evidence(self.ctx, since=1e12)["status"]))

if __name__ == "__main__":
    unittest.main()
