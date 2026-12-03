"""Skills navigation may not send Enter without a model-confirmed selection."""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import modops_uiqa as ui
from test_t20_ui_flow import FakeSender, FakeNative

class SkillsSelection(unittest.TestCase):
    def setUp(self):
        self.sender, self.native = FakeSender(), FakeNative()
        self.sender.native = self.native

    def run_ui(self, answer):
        def judge(path, prompt, choices, expected, **kwargs):
            st = "PASS" if (expected != "skills_selected" or answer == "skills_selected") else "FAIL"
            return {"status": st, "answer": {"choice": answer if expected == "skills_selected" else expected, "confidence": .98}}
        return ui.run_ui_checks(self.sender, self.native, lambda label: {"path": f"fake/{label}.png"},
                                 phase="menus", judge=judge, health_check=lambda: False, sleep=lambda _: None)

    def test_selection_cases(self):
        out = self.run_ui("skills_selected")
        self.assertEqual(("PASS", 1), (out["status"], self.sender.keys.count("Enter")))
        self.assertIn("ui-skills-nav.png", " ".join(str(r.get("screenshot")) for r in out.get("navigation", [])))
        self.setUp()
        out = self.run_ui("skills_other")
        self.assertEqual(("UNVERIFIED", 0), (out["status"], self.sender.keys.count("Enter")))
        self.assertIn("skills", out["missing"])
        self.assertTrue(any(r["name"] == "skills" and r.get("reason") == "SKILLS_NAVIGATION_UNVERIFIED" for r in out["checks"]))

class SkillsNativeProof(unittest.TestCase):
    """T34: run 20261124-005616 answered skills_selected at 0.72 and never pressed Enter."""
    def setUp(self):
        self.sender, self.native = FakeSender(), FakeNative()
        self.sender.native = self.native

    def run_ui(self, choice, confidence):
        def judge(path, prompt, choices, expected, **kwargs):
            if expected == "skills_selected":
                low = confidence < .8
                return {"status": "UNVERIFIED" if low else ("PASS" if choice == expected else "FAIL"),
                        "reason": "VISION_LOW_CONFIDENCE" if low else None,
                        "answer": {"choice": choice, "confidence": confidence}}
            return {"status": "PASS", "answer": {"choice": expected, "confidence": .97}}
        return ui.run_ui_checks(self.sender, self.native, lambda label: {"path": f"fake/{label}.png"},
                                 phase="menus", judge=judge, health_check=lambda: False, sleep=lambda _: None)

    def test_native_proof_cases(self):
        for choice, conf in (("skills_selected", .72), ("skills_other", .5)):
            self.setUp()
            out = self.run_ui(choice, conf)
            self.assertEqual("PASS", out["status"], out)
            if choice == "skills_selected":
                self.assertEqual(1, self.sender.keys.count("Enter"))
                self.assertEqual("PASS", next(c for c in out["checks"] if c["name"] == "skills")["status"])

        self.setUp()
        orig = self.sender.key
        def no_stats(name, hold_ms=80):
            orig(name, hold_ms)
            if name == "Enter":
                self.native.stats_open, self.native.tween_open = False, True
        self.sender.key = no_stats
        out = self.run_ui("skills_selected", .95)
        skills = next(c for c in out["checks"] if c["name"] == "skills")
        self.assertEqual(("UNVERIFIED", "NATIVE_SKILLS_MENU_NOT_OPEN"), (skills["status"], skills["reason"]))
        self.assertNotEqual("PASS", out["status"])

        self.setUp()
        orig, dropped = self.sender.key, []
        def drop_once(name, hold_ms=80):
            if name == "Enter" and not dropped:
                dropped.append(1)
                self.sender.keys.append(name)
                return
            orig(name, hold_ms)
        self.sender.key = drop_once
        out = self.run_ui("skills_selected", .95)
        self.assertEqual(("PASS", 2), (out["status"], self.sender.keys.count("Enter")))
        self.assertEqual([0, 1], [n["attempt"] for n in out["navigation"] if n.get("step") == "skills"])

        self.setUp()
        orig = self.sender.key
        def no_tween(name, hold_ms=80):
            orig(name, hold_ms)
            if name == "Tab":
                self.native.tween_open = False
        self.sender.key = no_tween
        out = self.run_ui("skills_selected", .95)
        self.assertEqual(2, self.sender.keys.count("Tab"))
        self.assertEqual("SKILLS_NAVIGATION_UNVERIFIED", next(c for c in out["checks"] if c["name"] == "skills")["reason"])

if __name__ == "__main__":
    unittest.main()
