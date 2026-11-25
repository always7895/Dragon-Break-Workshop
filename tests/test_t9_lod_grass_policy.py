"""P3-T9: LOD trigger decoupled from the English-UI verdict, grass consumption policy, NGIO log proof."""
import json
import sys
import tempfile
import types
import unittest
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
    attempts = [{"backend": "systemone", "status": lang, "reason": None}]
    return {"status": "PASS" if lang == "PASS" and screen == "PASS" else "FAIL",
            "attempts": attempts,
            "parts": {"screen": {"status": screen, "answer": {"choice": "screen_ok"}, "attempts": attempts},
                      "language": {"status": lang, "answer": {"choice": language}, "attempts": attempts}}}


def _ui(screen_fail=False):
    """Trimmed copy of the real ui_qa structure (20:13 VERIFY): checks, closers, navigation noise."""
    checks = []
    for name in ("inventory", "magic", "map", "skills"):
        english = name in ("magic", "skills")
        verdict = _verdict("some_english" if english else "all_zh",
                           "FAIL" if screen_fail and name == "magic" else "PASS")
        checks.append({"name": name, "status": "FAIL" if english else "PASS", "verdict": verdict})
        checks.append({"name": name + "_closed", "status": "PASS", "proof": "NATIVE_MENU_CLOSED"})
    return {"status": "UNVERIFIED", "reason": "UI_SCREEN_OR_NATIVE_UNVERIFIED", "phase": "all",
            "checks": checks, "missing": ["magic", "skills"],
            "navigation": [{"verdict": {"attempts": [{"status": "FAIL", "reason": None}]},
                            "first_verdict": {"parts": {"screen": {"status": "FAIL",
                                                                   "reason": "VISION_WRONG_CHOICE"}}}}]}


ENGLISH = _ui()


def world(**over):
    data = {"status": "UNVERIFIED", "reason": "VISUAL_OR_ACTION_QA_UNVERIFIED",
            "startup": {"status": "PASS"}, "save_check": {"status": "PASS"},
            "game_closed": True, "profile_restored": True, "crashed": False,
            "camera_qa": {modops_uiqa.CAMERA_GATING_GROUP: {"status": "PASS"}},
            "combat_qa": {"status": "PASS"}, "qa_player_restore": {"status": "VERIFIED"}, "qa_equipment_restore": {"status": "VERIFIED"},
            "actions": {"status": "PASS"}, "extra_actions": {"status": "PASS"},
            "ui_qa": dict(ENGLISH)}
    data.update(over)
    return data


class LodTrigger(unittest.TestCase):
    def ctx(self, data, settings=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        if data is not None:
            (Path(self.tmp.name) / "modops-world.json").write_text(json.dumps(data), encoding="utf-8")
        return types.SimpleNamespace(_go_report={"mode": "VERIFY", "game_closed": True},
                                     local_settings=settings or {}, profile_dir=Path(self.tmp.name))

    def test_english_only_ui_failure_still_runs_lod_and_says_why(self):
        due, why = modops._lod_decision(self.ctx(world()), 1)
        self.assertTrue(due, why)
        self.assertIn("outcome 1", why)

    def test_combat_group_and_unverified_gates_do_not_block(self):
        data = world(combat_qa={"status": "PASS"}, perf={"status": "UNVERIFIED"}, log_gates={"status": "UNVERIFIED"})
        self.assertTrue(modops._lod_after_verify_due(self.ctx(data), 1))

    def test_crash_startup_and_save_failures_never_run_lod(self):
        for over in ({"status": "CRASH", "crashed": True}, {"crash": {"file": "x"}},
                     {"startup": {"status": "STARTUP_UNVERIFIED"}},
                     {"save_check": {"status": "FAIL"}}, {"save_check": {}}):
            due, why = modops._lod_decision(self.ctx(world(**over)), 1)
            self.assertFalse(due, over)
            self.assertIn("passed VERIFY", why)

    def test_group_failures_block(self):
        for over in ({"actions": {"status": "FAIL"}}, {"extra_actions": {"status": "UNVERIFIED"}},
                     {"combat_qa": {"status": "FAIL"}}, {"game_closed": False}):
            self.assertFalse(modops._lod_after_verify_due(self.ctx(world(**over)), 1), over)

    def test_ui_failure_other_than_english_blocks(self):
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa=_ui(screen_fail=True))), 1))
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa={"status": "UNVERIFIED"})), 1))
        bad = _ui()
        bad["missing"] = ["magic"]
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa=bad)), 1))
        bad = _ui()
        bad["phase"] = "menus"
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa=bad)), 1))
        bad = _ui()
        bad["checks"][0]["status"] = "UNVERIFIED"
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(ui_qa=bad)), 1))

    def test_frozen_live_english_only_report_allows_lod(self):
        data = json.loads(FROZEN.read_text(encoding="utf-8"))
        ok, why = modops._lod_world_verdict(data)
        self.assertTrue(ok, why)
        for restore in ("qa_player_restore", "qa_equipment_restore"):
            bad = json.loads(json.dumps(data))
            bad[restore] = {"status": "UNVERIFIED"}
            self.assertFalse(modops._lod_world_verdict(bad)[0], restore)

    def test_combat_group_is_required_unless_smoke(self):
        data = world()
        del data["combat_qa"]
        self.assertFalse(modops._lod_world_verdict(data)[0])
        self.assertTrue(modops._lod_world_verdict(data, smoke=True)[0])
        data["combat_qa"] = {"status": "FAIL"}
        self.assertFalse(modops._lod_world_verdict(data, smoke=True)[0])
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(combat_qa={"status": "UNVERIFIED"})), 1))
        data["combat_qa"] = {"status": "SKIPPED_SMOKE"}
        self.assertTrue(modops._lod_world_verdict(data)[0])

    def test_missing_world_json_and_setting_off_block(self):
        self.assertFalse(modops._lod_after_verify_due(self.ctx(None), 1))
        self.assertFalse(modops._lod_after_verify_due(self.ctx(world(), {"lod_after_verify": False}), 1))

    def test_passed_verify_unchanged(self):
        self.assertTrue(modops._lod_after_verify_due(self.ctx(None), 0))


class CompletionDialog(unittest.TestCase):
    def test_texgen_exit_prompt_and_unsafe_buttons(self):
        tool = {"completion_dialog": gr.COMPLETION_DIALOGS["texgen"]}
        text = ("tool dialog: TexGen: Exit TexGen, zip and exit, check log or restart? | done "
                "[buttons: Exit TexGen, Zip and Exit, Check Log, Restart]")
        self.assertEqual("Exit TexGen", gr.completion_button(tool, text))
        self.assertEqual("", gr.completion_button(tool, text.replace("Exit TexGen, Zip", "Zip")))
        self.assertEqual("", gr.completion_button(tool, "tool dialog: X: Something else? [buttons: OK]"))
        self.assertNotIn("xlodgen", gr.COMPLETION_DIALOGS)


class GrassPolicy(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.ini = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        self.ini.parent.mkdir(parents=True)

    def values(self):
        return stability._grass_ini_values(self.ini.read_text(encoding="utf-8"))

    def test_current_cache_sets_three_keys(self):
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\nExtend-grass-distance = false\n"
                            "Only-load-from-cache = false\n", encoding="utf-8")
        result = stability.grass_apply_policy(self.ctx, {"status": "PASS"})
        self.assertTrue(result["applied"], result)
        got = self.values()
        for key in ("use-grass-cache", "extend-grass-distance", "only-load-from-cache"):
            self.assertEqual("true", got[("grassconfig", key)])

    def test_stale_cache_forces_only_load_false_and_keeps_other_keys(self):
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = true\nExtend-grass-distance = false\n"
                            "Only-load-from-cache = true\n", encoding="utf-8")
        result = stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})
        self.assertTrue(result["applied"], result)
        got = self.values()
        self.assertEqual("false", got[("grassconfig", "only-load-from-cache")])
        self.assertEqual("true", got[("grassconfig", "use-grass-cache")])
        self.assertEqual("false", got[("grassconfig", "extend-grass-distance")])

    def test_fade_follows_the_policy(self):
        prefs = self.ctx.profile_dir / "SkyrimPrefs.ini"
        skyrim = self.ctx.profile_dir / "Skyrim.ini"
        prefs.write_text("[Grass]\nfGrassStartFadeDistance = 7000\n", encoding="utf-8")
        skyrim.write_text("[Grass]\nfGrassMaxStartFadeDistance = 7000\n", encoding="utf-8")
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\n", encoding="utf-8")
        stability.grass_apply_policy(self.ctx, {"status": "PASS"})
        self.assertIn("12000", prefs.read_text(encoding="utf-8"))
        self.assertIn("12000", skyrim.read_text(encoding="utf-8"))
        self.assertEqual(2, prefs.read_text(encoding="utf-8").count("12000"))
        stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})
        self.assertIn("7000", prefs.read_text(encoding="utf-8"))
        self.assertIn("7000", skyrim.read_text(encoding="utf-8"))

    def test_policy_keys_are_not_cache_inputs(self):
        names = {key for _, key, _ in stability.GRASS_POLICY_KEYS}
        self.assertEqual({"Use-grass-cache", "Extend-grass-distance", "Only-load-from-cache"}, names)

    def test_allow_load_grass_is_never_written(self):
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\n", encoding="utf-8")
        stability.grass_apply_policy(self.ctx, {"status": "PASS"})
        self.assertNotIn("ballowloadgrass", self.ini.read_text(encoding="utf-8").casefold())


class NgioLog(FakeMO2, unittest.TestCase):
    def test_cache_hit_lines_are_the_proof(self):
        log = self.ctx.ini / "SKSE" / "NGIO-NG.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("Grass Cache is Enabled. PrecacheGrass.txt is not detected, assuming normal usage.\n"
                       "Indexed 9144 grass cache files for 5 worldspaces in 12.3 ms\n", encoding="utf-8")
        got = ngio.cache_consumption_evidence(self.ctx)
        self.assertEqual(("PASS", 9144, 5), (got["status"], got["indexed_files"], got["worldspaces"]))
        log.write_text("Grass Cache is Disabled\n", encoding="utf-8")
        self.assertEqual("UNVERIFIED", ngio.cache_consumption_evidence(self.ctx)["status"])
        self.assertEqual("UNVERIFIED", ngio.cache_consumption_evidence(self.ctx, since=1e12)["status"])


if __name__ == "__main__":
    unittest.main()
