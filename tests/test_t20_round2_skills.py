"""Skills navigation may not send Enter without a model-confirmed selection."""
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"tools"),str(ROOT/"tests")]
import modops_uiqa as ui
from test_t20_ui_flow import FakeSender,FakeNative


class SkillsSelection(unittest.TestCase):
    def setUp(self):
        self.sender=FakeSender()
        self.native=FakeNative()
        self.sender.native=self.native
    def run_ui(self, answer):
        def judge(path,prompt,choices,expected,**kwargs):
            if expected=="skills_selected":
                return {"status":"PASS" if answer=="skills_selected" else "FAIL",
                        "answer":{"choice":answer,"confidence":.98}}
            return {"status":"PASS","answer":{"choice":expected,"confidence":.98}}
        return ui.run_ui_checks(self.sender,self.native,
            lambda label:{"path":"fake/"+label+".png"},phase="menus",
            judge=judge,health_check=lambda:False,sleep=lambda _:None)
    def test_confidently_selected_skills_enters_perk_menu(self):
        out=self.run_ui("skills_selected")
        self.assertEqual("PASS",out["status"])
        self.assertEqual(1,self.sender.keys.count("Enter"))
        self.assertIn("ui-skills-nav.png"," ".join(
            str(r.get("screenshot")) for r in out.get("navigation",[])))
    def test_wrong_selection_must_not_send_enter(self):
        out=self.run_ui("skills_other")
        self.assertEqual("UNVERIFIED",out["status"])
        self.assertIn("skills",out["missing"])
        self.assertEqual(0,self.sender.keys.count("Enter"))
        self.assertTrue(any(r["name"]=="skills" and
            r.get("reason")=="SKILLS_NAVIGATION_UNVERIFIED" for r in out["checks"]))


if __name__=="__main__":
    unittest.main()
