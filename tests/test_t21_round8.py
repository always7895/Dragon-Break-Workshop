"""T21 round 8: vision judging never runs inside the timed in-game phase; split questions."""
import sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "tools", HERE):
    sys.path.insert(0, str(p))
import modops_models as models, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq
import test_action_qa as _aq, test_t20_ui_flow as _flow
def verdict(expected, choice, conf):
    status = "UNVERIFIED" if conf < vision.THRESHOLD else "PASS" if choice == expected else "FAIL"
    reason = ("VISION_LOW_CONFIDENCE" if conf < vision.THRESHOLD else "VISION_EXPECTED" if choice == expected else "VISION_WRONG_CHOICE")
    return {"status": status, "reason": reason, "backend": "fake", "answer": {"choice": choice, "confidence": conf}}
class CameraSplit(unittest.TestCase):
    def run_cam(self, answers):
        calls = []
        def judge(path, prompt, choices, expected, **kw):
            calls.append((path, expected))
            return answers(path, expected)
        return ui.camera_verdict({"path": "a.png"}, judge=judge), calls
    def test_camera_verdict_and_extra_frame_recheck(self):
        out, calls = self.run_cam(lambda p, e: verdict(e, e, .9))
        self.assertEqual(("PASS", {"yes", "behind_level"}, {"visibility", "position"}), (out["status"], {e for _, e in calls}, set(out["parts"])))
        self.assertEqual("FAIL", self.run_cam(lambda p, e: verdict(e, "partly" if e == "yes" else e, .95))[0]["status"])
        self.assertEqual("FAIL", self.run_cam(lambda p, e: verdict(e, "below" if e == "behind_level" else e, .95))[0]["status"])
        out, _ = self.run_cam(lambda p, e: verdict(e, e, .6 if e == "yes" else .9))
        self.assertEqual(("UNVERIFIED", "VISION_LOW_CONFIDENCE", .8), (out["status"], out["reason"], vision.THRESHOLD))
        group = {"screenshot": {"path": "first.png"}, "camera_extra_screenshot": {"path": "extra.png"}}
        seen = []
        def judge(path, prompt, choices, expected, **kw):
            seen.append(path)
            return verdict(expected, expected, .5 if path == "first.png" else .9)
        out = ui.camera_group_verdict(group, judge=judge)
        self.assertEqual(("PASS", "first.png", {"first.png", "extra.png"}), (out["status"], out["recheck"]["first_screenshot"], set(seen)))
        seen.clear()
        self.assertEqual("UNVERIFIED", ui.camera_group_verdict(dict(group, camera_extra_screenshot=None), judge=judge)["status"])
        self.assertEqual({"first.png"}, set(seen))
class NoInlineJudging(unittest.TestCase):
    def test_no_inline_judging_order_and_timing(self):
        result, _, _ = _aq.ActionQAOffline("run_actions").run_actions()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for name in wq.CAMERA_RECHECK_GROUPS:
            row = next(g for g in result["groups"] if g["name"] == name)
            extra = row["camera_extra_screenshot"]["path"]
            self.assertTrue(extra.endswith(name + "-recheck.png") or name + "-recheck" in extra)
            self.assertNotIn("camera_verdict", row)
        self.assertNotIn("camera_judge", wq.run_action_qa.__code__.co_varnames)
        order = models.DEFAULT_ORDERS["vision"]
        self.assertEqual(("claude-cli", "agy"), (order[0], order[1]["backend"]))
        self.assertNotIn("systemone", order)
        listing = {"jobs": {"vision": [{"backend": "claude-cli"}]}, "backends": [{"name": "claude-cli", "status": "AVAILABLE"}]}
        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "x.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 200)
            out = vision.judge(img, "q", {"a": "A", "b": "B"}, "a", listing=listing, invoke=lambda *a: {"ok": True, "answer": {"choice": "a", "confidence": .9, "reason": "ok"}})
        self.assertEqual("claude-cli", out["backend"])
        self.assertIn("elapsed_s", out)
        self.assertIn("elapsed_s", out["attempts"][0])
class MenuSplit(_flow.UIFlowOffline):
    def test_menu_split_and_rejudge(self):
        r = ui.ui_verdict({"path": "m.png"}, "inventory", judge=lambda p, pr, c, e, **kw: verdict(e, "some_english" if e == "all_zh" else e, .95))
        self.assertEqual(("FAIL", {"screen", "language"}), (r["status"], set(r["parts"])))
        seen = []
        def judge(path, prompt, choices, expected, **kw):
            if expected in ("screen_ok", "all_zh"):
                seen.append(path)
                if path.endswith("mcm_page.png") or "mcm_page" in path and "recheck" not in path:
                    return verdict(expected, expected, .5)
            return self.judge(path, prompt, choices, expected)
        row = [c for c in self.run_case(judge=judge)["checks"] if c["name"] == "mcm_page"][-1]
        self.assertTrue(row.get("extra_screenshot"))
        self.assertTrue(any("recheck" in p for p in seen))
if __name__ == "__main__":
    unittest.main()
