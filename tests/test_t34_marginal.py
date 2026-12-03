"""T34: marginal (0.80-0.85) PASS verdicts are re-judged on the extra frame; closes poll natively."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import modops_uiqa as uiqa  # noqa: E402
from test_t20_ui_flow import FakeNative, FakeSender  # noqa: E402

def judge_by_path(table):
    def judge(path, prompt, choices, expected, **kw):
        conf = table.get(Path(str(path)).name, .97)
        return {"status": "UNVERIFIED" if conf < .8 else "PASS",
                "answer": {"choice": expected if conf >= .5 else "other", "confidence": conf}}
    return judge

class MarginalAndSlowCloseTests(unittest.TestCase):
    group = {"screenshot": {"path": "a.png"}, "camera_extra_screenshot": {"path": "b.png"}}

    def test_marginal_rechecks_and_slow_native_close(self):
        self.assertEqual(.81, uiqa.min_confidence({"answer": {"confidence": .9}, "parts": {"x": {"answer": {"confidence": .81}}}}))
        o_sec = uiqa.camera_group_verdict(self.group, judge=judge_by_path({"a.png": .82}))
        self.assertTrue(o_sec["status"] == "PASS" and o_sec["recheck"]["kept"] == "second" and uiqa.min_confidence(o_sec) >= .85)
        o_fst = uiqa.camera_group_verdict(self.group, judge=judge_by_path({"a.png": .84, "b.png": .81}))
        self.assertEqual(("PASS", "first"), (o_fst["status"], o_fst["recheck"]["kept"]))
        o_bad = uiqa.camera_group_verdict(self.group, judge=lambda p, pr, ch, ex, **kw: (
            {"status": "PASS", "answer": {"choice": ex, "confidence": .8}} if Path(p).name == "a.png"
            else {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": next(k for k in ch if k != ex), "confidence": .95}}))
        self.assertEqual("FAIL", o_bad["status"])
        self.assertNotIn("recheck", uiqa.camera_group_verdict(self.group, judge=judge_by_path({})))
        self.assertEqual("PASS", uiqa.camera_group_verdict({"screenshot": {"path": "a.png"}}, judge=judge_by_path({"a.png": .8}))["status"])
        sender, native = FakeSender(), FakeNative()
        sender.native = native
        stale, orig_key, orig_req = {"n": 0}, sender.key, native.request
        sender.key = lambda nm, hold_ms=80: orig_key(nm, hold_ms) or (stale.update(n=2) if nm == "Escape" else None)
        def req(cmd, **kw):
            out = orig_req(cmd, **kw)
            if cmd == "state" and stale["n"] > 0:
                stale["n"] -= 1
                return dict(out, menu_blocked=True)
            return out
        native.request = req
        res = uiqa.run_ui_checks(sender, native, lambda l: {"path": "fake/" + l + ".png"}, judge=judge_by_path({}),
                                 health_check=lambda: False, sleep=lambda s: None, phase="menus")
        self.assertEqual("PASS", res["status"], res)
        self.assertTrue(all(c["attempt"] == 1 for c in res["checks"] if c["name"].endswith("_closed")))

if __name__ == "__main__":
    unittest.main()
