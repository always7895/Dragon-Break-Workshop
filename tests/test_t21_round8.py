"""T21 round 8: vision judging never runs inside the timed in-game phase; split questions."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE))

import modops_models as models
import modops_uiqa as ui
import modops_vision as vision
import modops_worldqa as wq
import test_action_qa as _aq
import test_t20_ui_flow as _flow


def verdict(expected, choice, conf):
    status = ("UNVERIFIED" if conf < vision.THRESHOLD else "PASS" if choice == expected else "FAIL")
    reason = ("VISION_LOW_CONFIDENCE" if conf < vision.THRESHOLD else
              "VISION_EXPECTED" if choice == expected else "VISION_WRONG_CHOICE")
    return {"status": status, "reason": reason, "backend": "fake",
            "answer": {"choice": choice, "confidence": conf}}


class CameraSplit(unittest.TestCase):
    def run_cam(self, answers):
        calls = []

        def judge(path, prompt, choices, expected, **kw):
            calls.append((path, expected))
            return answers(path, expected)
        return ui.camera_verdict({"path": "a.png"}, judge=judge), calls

    def test_both_expected_answers_pass(self):
        out, calls = self.run_cam(lambda p, e: verdict(e, e, .9))
        self.assertEqual("PASS", out["status"])
        self.assertEqual({"yes", "behind_level"}, {e for _, e in calls})
        self.assertEqual({"visibility", "position"}, set(out["parts"]))

    def test_partly_visible_fails(self):
        out, _ = self.run_cam(lambda p, e: verdict(e, "partly" if e == "yes" else e, .95))
        self.assertEqual("FAIL", out["status"])

    def test_below_fails_and_low_confidence_is_unverified(self):
        out, _ = self.run_cam(lambda p, e: verdict(e, "below" if e == "behind_level" else e, .95))
        self.assertEqual("FAIL", out["status"])
        out, _ = self.run_cam(lambda p, e: verdict(e, e, .6 if e == "yes" else .9))
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("VISION_LOW_CONFIDENCE", out["reason"])
        self.assertEqual(.8, vision.THRESHOLD)

    def test_extra_frame_rejudged_only_when_first_is_low(self):
        group = {"screenshot": {"path": "first.png"}, "camera_extra_screenshot": {"path": "extra.png"}}
        seen = []

        def judge(path, prompt, choices, expected, **kw):
            seen.append(path)
            return verdict(expected, expected, .5 if path == "first.png" else .9)
        out = ui.camera_group_verdict(group, judge=judge)
        self.assertEqual("PASS", out["status"])
        self.assertEqual("first.png", out["recheck"]["first_screenshot"])
        self.assertEqual({"first.png", "extra.png"}, set(seen))
        seen.clear()
        group2 = dict(group, camera_extra_screenshot=None)
        self.assertEqual("UNVERIFIED", ui.camera_group_verdict(group2, judge=judge)["status"])
        self.assertEqual({"first.png"}, set(seen))


class NoInlineJudging(unittest.TestCase):
    def test_action_phase_takes_extra_frame_and_never_judges(self):
        helper = _aq.ActionQAOffline("run_actions")
        result, sender, bridge = helper.run_actions()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for name in wq.CAMERA_RECHECK_GROUPS:
            row = next(g for g in result["groups"] if g["name"] == name)
            self.assertTrue(row["camera_extra_screenshot"]["path"].endswith(name + "-recheck.png")
                            or name + "-recheck" in row["camera_extra_screenshot"]["path"])
            self.assertNotIn("camera_verdict", row)
        self.assertNotIn("camera_judge", wq.run_action_qa.__code__.co_varnames)

    def test_vision_default_order_claude_then_agy_no_systemone(self):
        order = models.DEFAULT_ORDERS["vision"]
        self.assertEqual("claude-cli", order[0])
        self.assertEqual("agy", order[1]["backend"])
        self.assertNotIn("systemone", order)

    def test_judge_records_backend_and_time(self):
        listing = {"jobs": {"vision": [{"backend": "claude-cli"}]},
                   "backends": [{"name": "claude-cli", "status": "AVAILABLE"}]}
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "x.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 200)
            out = vision.judge(img, "q", {"a": "A", "b": "B"}, "a", listing=listing,
                               invoke=lambda *a: {"ok": True, "answer": {"choice": "a", "confidence": .9, "reason": "ok"}})
        self.assertEqual("claude-cli", out["backend"])
        self.assertIn("elapsed_s", out)
        self.assertIn("elapsed_s", out["attempts"][0])


class MenuSplit(_flow.UIFlowOffline):
    def test_menu_needs_both_screen_and_language(self):
        def judge(path, prompt, choices, expected, **kw):
            if expected == "all_zh":
                return verdict(expected, "some_english", .95)
            return verdict(expected, expected, .95)
        r = ui.ui_verdict({"path": "m.png"}, "inventory", judge=judge)
        self.assertEqual("FAIL", r["status"])
        self.assertEqual({"screen", "language"}, set(r["parts"]))

    def test_low_confidence_menu_rejudged_on_extra_frame_not_new_navigation(self):
        seen = []

        def judge(path, prompt, choices, expected, **kw):
            if expected in ("screen_ok", "all_zh"):
                seen.append(path)
                if path.endswith("mcm_page.png") or "mcm_page" in path and "recheck" not in path:
                    return verdict(expected, expected, .5)
            return self.judge(path, prompt, choices, expected)
        r = self.run_case(judge=judge)
        row = [c for c in r["checks"] if c["name"] == "mcm_page"][-1]
        self.assertTrue(row.get("extra_screenshot"))
        self.assertTrue(any("recheck" in p for p in seen))


if __name__ == "__main__":
    unittest.main()
