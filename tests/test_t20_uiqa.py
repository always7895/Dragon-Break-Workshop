"""T20 UI screenshot judge and fail-closed menu navigation tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_uiqa as ui


class UIQAOffline(unittest.TestCase):
    def test_all_required_classifiers(self):
        for key, expected in ui.MENU_CHOICES.items():
            q, options, choice=ui.question(key)
            self.assertEqual(expected, choice)
            self.assertIn(expected, options)
            self.assertIn("Traditional Chinese", q)
            self.assertIn("english", options)
            self.assertIn("missing", options)

    def test_ui_photo_high_confidence_pass(self):
        called=[]
        def judge(path, prompt, options, expected, **kw):
            called.append((path, expected))
            return {"status": "PASS", "answer": {"choice": expected, "confidence": .97}}
        out=ui.ui_verdict({"path":"private/ui-mcm_list.png"},"mcm_list",judge=judge)
        self.assertEqual("PASS",out["status"])
        self.assertEqual([("private/ui-mcm_list.png","all_zh"),("private/ui-mcm_list.png","screen_ok")],sorted(called))

    def test_ui_no_photo_unverified_no_model_call(self):
        def never(*a,**kw): raise AssertionError("must not call model")
        row=ui.ui_verdict(None,"mcm_page",judge=never)
        self.assertEqual("UNVERIFIED",row["status"])

    def test_camera_full_body_model_proof(self):
        def judge(path,prompt,choices,expected,**kw):
            self.assertIn(expected,("yes","behind_level"))
            self.assertIn(expected,choices)
            return {"status":"PASS","backend":"claude-cli",
                    "answer":{"choice":expected,"confidence": .91}}
        r=ui.camera_verdict({"path":"private/action-third-person.png"},judge=judge)
        self.assertEqual("PASS",r["status"])

    def test_camera_not_visible_unverified(self):
        self.assertEqual("UNVERIFIED",ui.camera_verdict(None)["status"])


if __name__ == "__main__":
    unittest.main()
