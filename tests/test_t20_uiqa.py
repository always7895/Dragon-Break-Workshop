"""T20 UI screenshot judge and fail-closed menu navigation tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_uiqa as ui

class UIQAOffline(unittest.TestCase):
    def test_classifiers_and_verdicts(self):
        for key, expected in ui.MENU_CHOICES.items():
            q, options, choice = ui.question(key)
            self.assertEqual(expected, choice)
            self.assertIn(expected, options)
            self.assertIn("Traditional Chinese", q)
            self.assertTrue("english" in options and "missing" in options)

        called = []
        def ui_judge(path, prompt, options, expected, **kw):
            called.append((path, expected))
            return {"status": "PASS", "answer": {"choice": expected, "confidence": .97}}
        out = ui.ui_verdict({"path": "private/ui-mcm_list.png"}, "mcm_list", judge=ui_judge)
        self.assertEqual(("PASS", [("private/ui-mcm_list.png", "all_zh"), ("private/ui-mcm_list.png", "screen_ok")]),
                         (out["status"], sorted(called)))
        self.assertEqual("UNVERIFIED", ui.ui_verdict(None, "mcm_page", judge=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("must not call model")))["status"])

        def cam_judge(path, prompt, choices, expected, **kw):
            self.assertTrue(expected in ("yes", "behind_level") and expected in choices)
            return {"status": "PASS", "backend": "claude-cli", "answer": {"choice": expected, "confidence": .91}}
        self.assertEqual("PASS", ui.camera_verdict({"path": "private/action-third-person.png"}, judge=cam_judge)["status"])
        self.assertEqual("UNVERIFIED", ui.camera_verdict(None)["status"])

if __name__ == "__main__":
    unittest.main()
