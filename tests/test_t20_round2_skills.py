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


class SkillsNativeProof(unittest.TestCase):
    """T34: run 20261124-005616 answered skills_selected at 0.72 and never pressed Enter."""
    def setUp(self):
        self.sender=FakeSender()
        self.native=FakeNative()
        self.sender.native=self.native
    def run_ui(self, choice, confidence, sleep=lambda _:None):
        def judge(path,prompt,choices,expected,**kwargs):
            if expected=="skills_selected":
                low=confidence<.8
                return {"status":"UNVERIFIED" if low else
                        ("PASS" if choice==expected else "FAIL"),
                        "reason":"VISION_LOW_CONFIDENCE" if low else None,
                        "answer":{"choice":choice,"confidence":confidence}}
            return {"status":"PASS","answer":{"choice":expected,"confidence":.97}}
        return ui.run_ui_checks(self.sender,self.native,
            lambda label:{"path":"fake/"+label+".png"},phase="menus",
            judge=judge,health_check=lambda:False,sleep=sleep)
    def test_low_confidence_correct_answer_still_enters_with_native_proof(self):
        out=self.run_ui("skills_selected",.72)
        self.assertEqual("PASS",out["status"],out)
        self.assertEqual(1,self.sender.keys.count("Enter"))
        skills=next(c for c in out["checks"] if c["name"]=="skills")
        self.assertEqual("PASS",skills["status"])
    def test_low_confidence_unknown_choice_still_enters(self):
        out=self.run_ui("skills_other",.5)
        self.assertEqual("PASS",out["status"],out)
    def test_enter_without_native_stats_flag_is_unverified(self):
        original=self.sender.key
        def key(name,hold_ms=80):
            original(name,hold_ms)
            if name=="Enter":
                self.native.stats_open=False
                self.native.tween_open=True
        self.sender.key=key
        out=self.run_ui("skills_selected",.95)
        skills=next(c for c in out["checks"] if c["name"]=="skills")
        self.assertEqual("UNVERIFIED",skills["status"])
        self.assertEqual("NATIVE_SKILLS_MENU_NOT_OPEN",skills["reason"])
        self.assertNotEqual("PASS",out["status"])
    def test_dropped_enter_is_retried_once_after_fresh_native_read(self):
        original=self.sender.key
        dropped=[]
        def key(name,hold_ms=80):
            if name=="Enter" and not dropped:
                dropped.append(1)
                self.sender.keys.append(name)
                return
            original(name,hold_ms)
        self.sender.key=key
        out=self.run_ui("skills_selected",.95)
        self.assertEqual("PASS",out["status"],out)
        self.assertEqual(2,self.sender.keys.count("Enter"))
        steps=[n for n in out["navigation"] if n.get("step")=="skills"]
        self.assertEqual([0,1],[n["attempt"] for n in steps])
    def test_tween_not_open_sends_no_navigation_keys(self):
        original=self.sender.key
        def key(name,hold_ms=80):
            original(name,hold_ms)
            if name=="Tab":
                self.native.tween_open=False
        self.sender.key=key
        out=self.run_ui("skills_selected",.95)
        keys=self.sender.keys
        self.assertEqual(2,keys.count("Tab"))
        skills=next(c for c in out["checks"] if c["name"]=="skills")
        self.assertEqual("SKILLS_NAVIGATION_UNVERIFIED",skills["reason"])


if __name__=="__main__":
    unittest.main()
