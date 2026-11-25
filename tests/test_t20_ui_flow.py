"""T20 end-to-end UI controls with fake native bridge, fake image judge.

No game, no external model. Models classify typed screenshots only; native
readbacks must gate book and dangerous MCM Enter input.
"""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import modops_uiqa as ui


class FakeSender:
    def __init__(self):
        self.keys=[]
    def guard(self):
        return True
    def key(self,name,hold_ms=80):
        self.keys.append(name)
        native = getattr(self, "native", None)
        if native is not None and name == "Tab":
            native.tween_open = True
        if native is not None and name == "Enter" and native.tween_open and self.keys[-2:-1] == ["Up"]:
            native.tween_open, native.stats_open = False, True
        if native is not None and name == "Escape":
            native.tween_open = False
            native.stats_open = False
            if native.refuse_close: native.closed_refused=True
            if native.opened: native.opened = False
            if native.mcm_page:
                native.mcm_page, native.mcm_mode = False, False
        if native is not None and name == "Enter" and native.mcm_mode:
            native.mcm_page = True


class FakeNative:
    def __init__(self,book=True):
        self.calls=[]
        self.book=book
        self.opened=False
        self.mcm_mode=False
        self.mcm_page=False
        self.refuse_close=False
        self.closed_refused=False
        self.tween_open=False
        self.stats_open=False
    def request(self,command,**kw):
        self.calls.append(command)
        if command=="book":
            return {"ok":self.book,"book_available":self.book}
        if command=="open_book":
            self.opened=self.book
            return {"ok":self.book}
        return {"ok":True,"ready":True,"menu_blocked":self.closed_refused or self.tween_open or self.stats_open,
                "stats_menu_open":self.stats_open,
                "book_menu_open":self.opened,
                "journal_menu_open":self.mcm_mode}


class UIFlowOffline(unittest.TestCase):
    def setUp(self):
        self.sender=FakeSender()
        self.native=FakeNative()
        self.sender.native=self.native
        self.images=[]
        self.calls=[]

    def capture(self,label):
        self.images.append(label)
        return {"path":"fake/"+label+".png"}

    def judge(self,path,prompt,choices,expected,**kwargs):
        self.calls.append((path,expected))
        if expected=="mcm_selected":
            self.native.mcm_mode=True
        return {"status":"PASS","backend":"fake", "answer":
                {"choice":expected,"confidence":.97}}

    def run_case(self,judge=None):
        return ui.run_ui_checks(self.sender,self.native,self.capture,
            judge=judge or self.judge,health_check=lambda:False,
            sleep=lambda _s:None)

    def test_entire_typed_menu_path_passes_when_all_proofs_arrive(self):
        r=self.run_case()
        self.assertEqual("PASS",r["status"],r)
        self.assertEqual({"inventory","magic","map","tween","skills","journal",
                          "book","mcm_list","mcm_page"},
                         {row["name"] for row in r["checks"] if row["status"]=="PASS" and not row["name"].endswith("_closed")})
        self.assertIn("open_book",self.native.calls)
        self.assertEqual(3,self.sender.keys.count("Enter"))  # skills, MCM list, mod page
        self.assertTrue(any("mcm-nav" in p for p in self.images))

    def test_missing_book_does_not_open_without_native_grant(self):
        self.native=FakeNative(book=False)
        self.sender.native=self.native
        r=self.run_case()
        self.assertEqual("UNVERIFIED",r["status"])
        self.assertNotIn("open_book",self.native.calls)
        self.assertTrue(any(row["name"]=="book" and row["status"]=="UNVERIFIED" for row in r["checks"]))

    def test_low_confidence_mcm_never_sends_enter(self):
        def uncertain(path,prompt,choices,expected,**kw):
            if "mcm-nav" in path:
                return {"status":"UNVERIFIED","answer":
                        {"choice":"mcm_selected","confidence":.60}}
            return self.judge(path,prompt,choices,expected,**kw)
        r=self.run_case(uncertain)
        self.assertEqual("UNVERIFIED",r["status"])
        self.assertEqual(1,self.sender.keys.count("Enter"))  # only the model-confirmed Skills choice

    def test_wrong_screen_not_promoted_to_menu_pass(self):
        def wrong(path,prompt,choices,expected,**kw):
            if expected=="all_zh" and "inventory" in str(path):
                return {"status":"FAIL","answer":{"choice":"english","confidence":.98}}
            return self.judge(path,prompt,choices,expected,**kw)
        r=self.run_case(wrong)
        self.assertEqual("UNVERIFIED",r["status"])
        self.assertIn("inventory",r["missing"])

    def test_unclosed_menu_aborts_without_next_hotkey(self):
        self.native.refuse_close=True
        r=self.run_case()
        self.assertEqual("UNVERIFIED",r["status"])
        self.assertIn("UI_CLOSE_UNVERIFIED",r["reason"])
        self.assertNotIn("P",self.sender.keys)


if __name__=="__main__":
    unittest.main()
