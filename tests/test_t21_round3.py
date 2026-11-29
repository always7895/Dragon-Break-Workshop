"""T21 round 3: fail-closed protected combat recovery and MCM language proof."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_uiqa
from modops_worldqa_startup import await_action_startup_quiet


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, duration):
        self.t += duration


class StartupCombatRecovery(unittest.TestCase):
    def run_case(self, *, recover="ok", initially_protected=True, camera=True, max_wait_s=22):
        clock = Clock()
        state = {"ok": True, "ready": True, "protected": initially_protected,
                 "menu_blocked": False, "in_combat": True,
                 "first_person": camera, "third_person": False}
        calls = []
        guards = []
        def probe():
            clock.sleep(.1)
            return dict(state)
        def recover_combat():
            calls.append(clock.now())
            if recover == "ok":
                state["in_combat"] = False
            return {"command": "combat_quiet", "ok": recover != "refuse",
                    "ready": True, "protected": True, "in_combat": state["in_combat"]}
        def guard():
            guards.append(clock.now())
        out = await_action_startup_quiet(
            read_log_stamp=lambda: 1,
            probe_state=probe,
            valid_state=lambda x: (x.get("ok") is True and x.get("ready") is True
                                   and x.get("protected") is True
                                   and x.get("in_combat") is False
                                   and x.get("first_person") != x.get("third_person")),
            recover_combat=recover_combat, guard=guard, health_check=lambda: False,
            clock=clock.now, sleep=clock.sleep,
            min_settle_s=8, quiet_s=4, max_wait_s=max_wait_s,
            combat_recovery_after_s=5, combat_recovery_cooldown_s=3,
            max_combat_recoveries=2, sample_interval_s=1)
        return out, calls, guards

    def test_stuck_in_combat_uses_bounded_native_path_then_passes_after_fresh_proof(self):
        out, calls, guards = self.run_case()
        self.assertEqual("PASS", out["status"], out)
        self.assertEqual(1, len(calls), calls)
        self.assertTrue(out["combat_recoveries"][0]["accepted"])
        self.assertEqual(4, out["samples"][-1]["consecutive_fast"])
        self.assertGreaterEqual(out["samples"][-1]["quiet_s"], 4)
        self.assertGreater(len(guards), 3)

    def test_permanent_combat_never_passes_and_reports_explicit_unverified(self):
        out, calls, _ = self.run_case(recover="stuck", max_wait_s=18)
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("COMBAT_QUIET_NOT_VERIFIED", out["reason"], out)
        self.assertEqual(2, len(calls), calls)

    def test_refused_combat_quiet_fails_closed(self):
        out, calls, _ = self.run_case(recover="refuse")
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("COMBAT_QUIET_REFUSED", out["reason"])
        self.assertEqual(1, len(calls))

    def test_unprotected_native_state_must_not_issue_command(self):
        out, calls, _ = self.run_case(initially_protected=False, max_wait_s=12)
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("STARTUP_QUIET_DEADLINE", out["reason"])
        self.assertFalse(calls)

    def test_cleared_combat_without_camera_proof_remains_unverified(self):
        out, calls, _ = self.run_case(camera=False, max_wait_s=18)
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("POST_COMBAT_NATIVE_STATE_UNVERIFIED", out["reason"], out)
        self.assertEqual(1, len(calls))

    def test_native_only_targets_disposable_qa_scope(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertIn('command == "combat_quiet"', cpp)
        self.assertIn("original.captured && !original.restoreRequested", cpp)
        self.assertIn("player->StopCombat();", cpp)
        self.assertIn("actor->IsCombatTarget(player)", cpp)
        self.assertIn("QA_COMBAT_TARGET_LIMIT", cpp)
        self.assertNotIn("ToggleGlobalAI", cpp)

    def test_native_combat_quiet_scans_every_process_list_and_reports_diagnostics(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ("highActorHandles", "middleHighActorHandles", "middleLowActorHandles", "lowActorHandles",
                       "QA_COMBAT_CANDIDATE", '"quiet_affected":{}', "quiet_player_still_in_combat",
                       '"restore_failed_terms":{}', "QA_EQUIPMENT_RESTORE_FAILED_TERMS"):
            self.assertIn(needle, cpp)
        quiet = cpp[cpp.index('command == "combat_quiet"'):cpp.index("QA_COMBAT_ALREADY_QUIET")]
        self.assertNotIn("3000.0f", quiet)
        self.assertNotIn("Is3DLoaded() &&", quiet)

    def test_native_logs_mount_refusal_state_and_resheathes_during_restore(self):
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertIn("QA_COMBAT_MOUNT_REFUSED_STATE", cpp)
        self.assertIn("IsWeaponDrawn() != original.drawn) player->DrawWeaponMagicHands(original.drawn)", cpp)

    def test_combat_quiet_retries_up_to_three_times(self):
        import inspect
        from modops_worldqa_startup import await_action_startup_quiet
        self.assertEqual(3, inspect.signature(await_action_startup_quiet).parameters["max_combat_recoveries"].default)


class McmPageEveryVisibleLabel(unittest.TestCase):
    def test_prompt_enforces_one_english_label_rule_even_on_correct_mcm(self):
        prompt, choices, expected = modops_uiqa.question("mcm_page")
        self.assertIn("EVERY", prompt)
        self.assertIn("even ONE", prompt)
        self.assertIn("mixed Chinese-English", prompt)
        self.assertIn("some_english", choices)
        self.assertEqual("mcm_page_zh", expected)

    def test_mixed_language_page_fails_instead_of_accepted(self):
        def mixed_language_judge(path, prompt, choices, expected, profile_dir=None):
            if expected != "all_zh":
                return {"status": "PASS", "backend": "fixture",
                        "answer": {"choice": expected, "confidence": 0.99}}
            self.assertIn("even ONE", prompt)
            self.assertIn("some_english", choices)
            return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE",
                    "backend": "fixture", "answer": {"choice": "some_english",
                                                   "confidence": 0.99}}
        verdict = modops_uiqa.ui_verdict({"path": "mixed-mcm.png"},
                                         "mcm_page", judge=mixed_language_judge)
        self.assertEqual("FAIL", verdict["status"])
        self.assertEqual("some_english", verdict["answer"]["choice"])


class PreparedButInCombat(unittest.TestCase):
    def test_protection_readback_may_be_in_combat_but_action_ready_must_fail(self):
        from unittest import mock
        import modops_worldqa as wq

        state = {"ok": True, "ready": True, "protected": True,
                 "tutorials_disabled": True, "bindings_standard": True,
                 "menu_blocked": False, "sword_right": True, "left_empty": True,
                 "in_combat": True}
        class Native:
            def request(self, command, **kw):
                assert command == "prepare"
                return dict(state)
            def await_state(self, reply, predicate, **kw):
                assert predicate(reply), reply
                return reply
        class Sender:
            def guard(self):
                pass
        with mock.patch.object(wq, "_save_check_world_frame", return_value=True):
            result = wq.protect_qa_player(Sender(), {"path": "arrival.png"},
                                           None, native=Native())
        self.assertEqual("SENT", result["status"])
        self.assertEqual("NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING", result["reason"])
        self.assertFalse(wq.qa_native_ready(result["state"]),
                         "actions still refused until combat is cleared")


class AtlasMcmTranslation(unittest.TestCase):
    def test_atlas_txt_uses_exact_taiwanese_values_without_changing_keys(self):
        import modops_translate as tr
        raw = tr.load_dictionary(ROOT / "config/cht-dictionary.json")
        dictionary, rejected = tr.usable_dictionary(raw)
        self.assertEqual("阿特拉斯 地圖示記", dictionary["Atlas Map Markers"])
        self.assertEqual("自動載入設定", dictionary["Autoload Settings"])
        tab, newline = chr(9), chr(13) + chr(10)
        source = (f"$ATLAS_AtlasMapMarkers{tab}Atlas Map Markers{newline}"
                  f"$AutoloadSettings_Header{tab}Autoload Settings{newline}")
        data, changed = tr.fill_translation_txt(bytes.fromhex("fffe") + source.encode("utf-16-le"),
                                                 dictionary)
        rendered = data[2:].decode("utf-16-le")
        self.assertEqual(2, len(changed), changed)
        self.assertIn(f"$ATLAS_AtlasMapMarkers{tab}阿特拉斯 地圖示記{newline}", rendered)
        self.assertIn(f"$AutoloadSettings_Header{tab}自動載入設定{newline}", rendered)


if __name__ == "__main__":
    unittest.main()
