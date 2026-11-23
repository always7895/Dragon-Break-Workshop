"""T34: marginal (0.80-0.85) PASS verdicts are re-judged on the extra frame; closes poll natively."""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import modops_uiqa as uiqa
from test_t20_ui_flow import FakeSender, FakeNative


def judge_by_path(table):
    def judge(path, prompt, choices, expected, **kw):
        conf = table.get(Path(str(path)).name, .97)
        choice = expected if conf >= .5 else "other"
        status = "UNVERIFIED" if conf < .8 else "PASS"
        return {"status": status, "answer": {"choice": choice, "confidence": conf}}
    return judge


class Marginal(unittest.TestCase):
    group = {"screenshot": {"path": "a.png"}, "camera_extra_screenshot": {"path": "b.png"}}

    def test_min_confidence_reads_every_part(self):
        v = {"answer": {"confidence": .9}, "parts": {"x": {"answer": {"confidence": .81}}}}
        self.assertEqual(.81, uiqa.min_confidence(v))

    def test_marginal_camera_pass_uses_stronger_second_frame(self):
        out = uiqa.camera_group_verdict(self.group, judge=judge_by_path({"a.png": .82}))
        self.assertEqual("PASS", out["status"])
        self.assertEqual("second", out["recheck"]["kept"])
        self.assertGreaterEqual(uiqa.min_confidence(out), .85)

    def test_marginal_first_kept_when_second_is_weaker(self):
        out = uiqa.camera_group_verdict(self.group, judge=judge_by_path({"a.png": .84, "b.png": .81}))
        self.assertEqual("PASS", out["status"])
        self.assertEqual("first", out["recheck"]["kept"])

    def test_marginal_pass_contradicted_by_second_frame_is_not_pass(self):
        def judge(path, prompt, choices, expected, **kw):
            if Path(path).name == "a.png":
                return {"status": "PASS", "answer": {"choice": expected, "confidence": .8}}
            wrong = next(k for k in choices if k != expected)
            return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE",
                    "answer": {"choice": wrong, "confidence": .95}}
        out = uiqa.camera_group_verdict(self.group, judge=judge)
        self.assertEqual("FAIL", out["status"])

    def test_confident_pass_is_not_rechecked(self):
        out = uiqa.camera_group_verdict(self.group, judge=judge_by_path({}))
        self.assertNotIn("recheck", out)

    def test_marginal_without_extra_frame_stays_pass(self):
        out = uiqa.camera_group_verdict({"screenshot": {"path": "a.png"}},
                                        judge=judge_by_path({"a.png": .8}))
        self.assertEqual("PASS", out["status"])


class SlowClose(unittest.TestCase):
    def test_close_waits_natively_before_second_escape(self):
        sender, native = FakeSender(), FakeNative()
        sender.native = native
        stale = {"n": 0, "seen": 0}
        original_key = sender.key

        def key(name, hold_ms=80):
            original_key(name, hold_ms)
            if name == "Escape":
                stale["n"] = 2  # the close animation outlasts the first two reads
        sender.key = key
        real = native.request

        def request(command, **kw):
            out = real(command, **kw)
            if command == "state" and stale["n"] > 0:
                stale["n"] -= 1
                out = dict(out, menu_blocked=True)
            return out
        native.request = request
        result = uiqa.run_ui_checks(sender, native, lambda l: {"path": "fake/" + l + ".png"},
                                    judge=judge_by_path({}), health_check=lambda: False,
                                    sleep=lambda s: None, phase="menus")
        self.assertEqual("PASS", result["status"], result)
        closes = [c for c in result["checks"] if c["name"].endswith("_closed")]
        self.assertTrue(all(c["attempt"] == 1 for c in closes), closes)


if __name__ == "__main__":
    unittest.main()
