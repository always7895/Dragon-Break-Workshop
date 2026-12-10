"""T21 round 3: fail-closed protected combat recovery and MCM language proof."""
import inspect, sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import modops_translate as tr, modops_uiqa, modops_worldqa as wq
from modops_worldqa_startup import await_action_startup_quiet


class Clock:
    t = 0.0
    now = lambda self: self.t
    sleep = lambda self, d: setattr(self, "t", self.t + d)


class StartupCombatRecovery(unittest.TestCase):
    def run_case(self, *, recover="ok", initially_protected=True, camera=True, max_wait_s=22):
        clock, calls, guards = Clock(), [], []
        state = {"ok": True, "ready": True, "protected": initially_protected, "menu_blocked": False, "in_combat": True, "first_person": camera, "third_person": False}
        def recover_combat():
            calls.append(clock.now())
            if recover == "ok":
                state["in_combat"] = False
            return {"command": "combat_quiet", "ok": recover != "refuse", "ready": True, "protected": True, "in_combat": state["in_combat"]}
        out = await_action_startup_quiet(
            read_log_stamp=lambda: 1, probe_state=lambda: (clock.sleep(.1), dict(state))[1],
            valid_state=lambda x: x.get("ok") is True and x.get("ready") is True and x.get("protected") is True and x.get("in_combat") is False and x.get("first_person") != x.get("third_person"),
            recover_combat=recover_combat, guard=lambda: guards.append(clock.now()), health_check=lambda: False,
            clock=clock.now, sleep=clock.sleep, min_settle_s=8, quiet_s=4, max_wait_s=max_wait_s,
            combat_recovery_after_s=5, combat_recovery_cooldown_s=3, max_combat_recoveries=2, sample_interval_s=1)
        return out, calls, guards

    def test_combat_recovery_variants_and_native_surface(self):
        out, calls, guards = self.run_case()
        self.assertEqual(("PASS", 1, True, 4), (out["status"], len(calls), out["combat_recoveries"][0]["accepted"], out["samples"][-1]["consecutive_fast"]), out)
        self.assertTrue(out["samples"][-1]["quiet_s"] >= 4 and len(guards) > 3)
        for kw, exp_st, exp_rs, exp_c in (({"recover": "stuck", "max_wait_s": 18}, "UNVERIFIED", "COMBAT_QUIET_NOT_VERIFIED", 2),
                                          ({"recover": "refuse"}, "UNVERIFIED", "COMBAT_QUIET_REFUSED", 1),
                                          ({"initially_protected": False, "max_wait_s": 12}, "UNVERIFIED", "STARTUP_QUIET_DEADLINE", 0),
                                          ({"camera": False, "max_wait_s": 18}, "UNVERIFIED", "POST_COMBAT_NATIVE_STATE_UNVERIFIED", 1)):
            with self.subTest(**kw):
                o, c, _ = self.run_case(**kw)
                self.assertEqual((exp_st, exp_rs, exp_c), (o["status"], o["reason"], len(c)))
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ('command == "combat_quiet"', "original.captured && !original.restoreRequested", "player->StopCombat();",
                       "actor->IsCombatTarget(player)", "QA_COMBAT_TARGET_LIMIT", "highActorHandles", "middleHighActorHandles",
                       "middleLowActorHandles", "lowActorHandles", "QA_COMBAT_CANDIDATE", '"quiet_affected":{}',
                       "quiet_player_still_in_combat", '"restore_failed_terms":{}', "QA_EQUIPMENT_RESTORE_FAILED_TERMS",
                       "QA_COMBAT_MOUNT_REFUSED_STATE", "IsWeaponDrawn() != original.drawn) player->DrawWeaponMagicHands(original.drawn)"):
            self.assertIn(needle, cpp)
        quiet = cpp[cpp.index('command == "combat_quiet"'):cpp.index("QA_COMBAT_ALREADY_QUIET")]
        self.assertTrue("ToggleGlobalAI" not in cpp and "3000.0f" not in quiet and "Is3DLoaded() &&" not in quiet)
        self.assertEqual(3, inspect.signature(await_action_startup_quiet).parameters["max_combat_recoveries"].default)


class McmCombatAndAtlasTests(unittest.TestCase):
    def test_mcm_mixed_language_and_combat_pending_and_atlas(self):
        prompt, choices, expected = modops_uiqa.question("mcm_page")
        self.assertTrue(all(s in prompt for s in ("EVERY", "even ONE", "mixed Chinese-English")) and "some_english" in choices and expected == "mcm_page_zh")
        def mixed_judge(path, pr, ch, ex, profile_dir=None):
            if ex != "all_zh":
                return {"status": "PASS", "backend": "fixture", "answer": {"choice": ex, "confidence": 0.99}}
            self.assertTrue("even ONE" in pr and "some_english" in ch)
            return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "backend": "fixture", "answer": {"choice": "some_english", "confidence": 0.99}}
        verdict = modops_uiqa.ui_verdict({"path": "mixed-mcm.png"}, "mcm_page", judge=mixed_judge)
        self.assertEqual(("FAIL", "some_english"), (verdict["status"], verdict["answer"]["choice"]))
        state = {"ok": True, "ready": True, "protected": True, "tutorials_disabled": True, "bindings_standard": True,
                 "menu_blocked": False, "sword_right": True, "left_empty": True, "in_combat": True}
        class Native:
            request = lambda self, cmd, **kw: (assert_eq := (cmd == "prepare"), dict(state))[1] if cmd == "prepare" else (_ for _ in ()).throw(AssertionError(cmd))
            await_state = lambda self, rep, pred, **kw: rep if pred(rep) else (_ for _ in ()).throw(AssertionError(rep))
        class Sender:
            guard = lambda self: None
        with mock.patch.object(wq, "_save_check_world_frame", return_value=True):
            res = wq.protect_qa_player(Sender(), {"path": "arrival.png"}, None, native=Native())
        self.assertEqual(("SENT", "NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING", False), (res["status"], res["reason"], wq.qa_native_ready(res["state"])))
        dictionary, _ = tr.usable_dictionary(tr.load_dictionary(ROOT / "config/cht-dictionary.json"))
        self.assertEqual(("阿特拉斯 地圖標記", "自動載入設定"), (dictionary["Atlas Map Markers"], dictionary["Autoload Settings"]))
        tab, nl = "\t", "\r\n"
        src = f"$ATLAS_AtlasMapMarkers{tab}Atlas Map Markers{nl}$AutoloadSettings_Header{tab}Autoload Settings{nl}"
        data, changed = tr.fill_translation_txt(bytes.fromhex("fffe") + src.encode("utf-16-le"), dictionary)
        rendered = data[2:].decode("utf-16-le")
        self.assertTrue(len(changed) == 2 and f"$ATLAS_AtlasMapMarkers{tab}阿特拉斯 地圖標記{nl}" in rendered and f"$AutoloadSettings_Header{tab}自動載入設定{nl}" in rendered)


if __name__ == "__main__":
    unittest.main()
