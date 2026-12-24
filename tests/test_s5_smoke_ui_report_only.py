"""S5: on the smoke size the UI language part and the MCM rows are report-only (offline)."""
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "tools")]
import fixture  # noqa: F401  a quiet PC
import modops_uiqa as ui  # noqa: E402
from test_t20_qa import FakeNative, FakeSender  # noqa: E402

PASS = {"status": "PASS", "answer": {"choice": "x", "confidence": .97}}
FAIL = {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "answer": {"choice": "some_english", "confidence": .97}}

class Judge:
    def __init__(self, language=PASS, screen=PASS, mcm_reachable=True):
        self.language, self.screen, self.mcm_reachable, self.expected, self.native = language, screen, mcm_reachable, [], None
    def __call__(self, path, prompt, choices, expected, **kw):
        self.expected.append(expected)
        if expected == "mcm_selected":
            if not self.mcm_reachable:
                return {"status": "PASS", "answer": {"choice": "need_system", "confidence": .97}}
            self.native.mcm_mode = True
            return dict(PASS, answer={"choice": expected, "confidence": .97})
        return dict(self.language) if expected == "all_zh" else (dict(self.screen) if expected == "screen_ok" else {"status": "PASS", "answer": {"choice": expected, "confidence": .97}})

class SmokeUiReportOnlyTests(unittest.TestCase):
    FLAGS = {"language_gating": False, "mcm_gating": False}
    def run_ui(self, judge, phase="all", **flags):
        sender, native = FakeSender(), FakeNative()
        sender.native = judge.native = native
        return ui.run_ui_checks(sender, native, lambda l: {"path": "x/" + l + ".png"}, judge=judge, health_check=lambda: False, sleep=lambda s: None, phase=phase, **flags)

    def test_a_menu_whose_picture_was_refused_is_opened_once_more(self):
        first = self.run_ui(Judge(), phase="menus")
        next(c for c in first["checks"] if c["name"] == "inventory").update(status="FAIL")  # a message lay over it
        self.assertEqual("UNVERIFIED", ui.finalize_ui_result(dict(first), mcm_gating=False)["status"])
        second = self.run_ui(Judge(), phase="mcm", again=["inventory", "map"])
        self.assertEqual(["inventory", "inventory_closed", "map", "map_closed"], [c["name"] for c in second["checks"]][:4])
        self.assertEqual("PASS", ui.finalize_ui_result(ui.merge_ui_results(first, second))["status"])

    def test_default_gating_smoke_report_only_and_worldqa_wiring(self):
        r_def = self.run_ui(Judge(language=FAIL), phase="menus")
        self.assertTrue(r_def["status"] == "UNVERIFIED" and any(c["status"] == "FAIL" for c in r_def["checks"]) and {w["name"] for w in r_def["report_only"]} == ui.MENU_OPTIONAL)  # out of reach of this fake
        v_def = ui.ui_verdict({"path": "m.png"}, "main_menu", judge=Judge(language=FAIL))
        self.assertTrue(v_def["status"] == "FAIL" and "report_only" not in v_def)
        r_mcm = self.run_ui(Judge(mcm_reachable=False), phase="mcm")
        self.assertEqual(("UNVERIFIED", "MCM_LIST_NOT_REACHED", False),
                         (r_mcm["status"], next(c for c in r_mcm["checks"] if c["name"] == "mcm_list")["reason"], "report_only" in r_mcm))
        j = Judge(language=FAIL)
        r_sm = self.run_ui(j, phase="menus", **self.FLAGS)
        self.assertTrue(r_sm["status"] == "PASS" and "all_zh" in j.expected)
        for c in r_sm["checks"]:
            if c.get("verdict") and c["verdict"].get("parts"):
                self.assertEqual(("PASS", "FAIL", [{"part": "language", "status": "FAIL", "reason": "VISION_WRONG_CHOICE"}]),
                                 (c["status"], c["verdict"]["parts"]["language"]["status"], c["verdict"]["report_only"]))
        self.assertTrue("inventory.language" in {w["name"] for w in r_sm["report_only"]} and all(w["status"] == "FAIL" for w in r_sm["report_only"] if w["name"] not in ui.MENU_OPTIONAL))
        r_scr = self.run_ui(Judge(screen=FAIL), phase="menus", **self.FLAGS)
        self.assertTrue(r_scr["status"] == "UNVERIFIED" and any(c["status"] == "FAIL" for c in r_scr["checks"]))
        r_mr = self.run_ui(Judge(mcm_reachable=False), phase="mcm", **self.FLAGS)
        got = {w["name"]: w for w in r_mr["report_only"]}
        self.assertEqual(("PASS", "MCM_LIST_NOT_REACHED", "UNVERIFIED", True),
                         (r_mr["status"], got["mcm_list"]["reason"], got["mcm_list"]["status"], "mcm_page" in got))
        v1 = ui.ui_verdict({"path": "m.png"}, "main_menu", judge=Judge(language=FAIL), report_only=("language",))
        v2 = ui.ui_verdict({"path": "m.png"}, "main_menu", judge=Judge(screen=FAIL), report_only=("language",))
        self.assertEqual(("PASS", "FAIL", "language", "FAIL"), (v1["status"], v1["parts"]["language"]["status"], v1["report_only"][0]["part"], v2["status"]))
        merged = ui.merge_ui_results(r_sm, r_mr)
        self.assertEqual(("PASS", len(r_sm["report_only"]) + len(r_mr["report_only"])), (merged["status"], len(merged["report_only"])))
        src = (Path(__file__).resolve().parents[1] / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        self.assertTrue('smoke_ui_flags = {"language_gating": not smoke_menu_report_only, "mcm_gating": not smoke}' in src
                        and 'smoke_menu_report_only = ("language",) if smoke or getattr(ctx, "lang", "zh") == "en" else ()' in src and src.count("**smoke_ui_flags") == 2)
