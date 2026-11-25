"""S5: on the smoke size the UI language part and the MCM rows are report-only (offline)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops_uiqa as ui
import test_t20_ui_flow as _flow
FakeSender, FakeNative = _flow.FakeSender, _flow.FakeNative

PASS = {"status": "PASS", "answer": {"choice": "x", "confidence": .97}}
FAIL = {"status": "FAIL", "reason": "VISION_WRONG_CHOICE",
        "answer": {"choice": "some_english", "confidence": .97}}


class Judge:
    """Fake judge: language/screen answers are configurable; navigation never reaches the list."""
    def __init__(self, language=PASS, screen=PASS, mcm_reachable=True):
        self.language, self.screen, self.mcm_reachable = language, screen, mcm_reachable
        self.expected = []
        self.native = None

    def __call__(self, path, prompt, choices, expected, **kw):
        self.expected.append(expected)
        if expected == "mcm_selected":
            if not self.mcm_reachable:
                return {"status": "PASS", "answer": {"choice": "need_system", "confidence": .97}}
            self.native.mcm_mode = True
            return dict(PASS, answer={"choice": expected, "confidence": .97})
        if expected == "all_zh":
            return dict(self.language)
        if expected == "screen_ok":
            return dict(self.screen)
        return {"status": "PASS", "answer": {"choice": expected, "confidence": .97}}


class Base(unittest.TestCase):
    def run_ui(self, judge, phase="all", **flags):
        sender, native = FakeSender(), FakeNative()
        sender.native = judge.native = native
        return ui.run_ui_checks(sender, native, lambda l: {"path": "x/" + l + ".png"},
                                judge=judge, health_check=lambda: False,
                                sleep=lambda s: None, phase=phase, **flags)


class DefaultGating(Base):
    def test_language_fail_blocks_row_and_ui(self):
        j = Judge(language=FAIL)
        r = self.run_ui(j, phase="menus")
        self.assertEqual("UNVERIFIED", r["status"], r)
        self.assertTrue(any(c["status"] == "FAIL" for c in r["checks"]))
        self.assertNotIn("report_only", r)

    def test_main_menu_language_fail_is_fail(self):
        v = ui.ui_verdict({"path": "m.png"}, "main_menu", judge=Judge(language=FAIL))
        self.assertEqual("FAIL", v["status"])
        self.assertNotIn("report_only", v)

    def test_mcm_not_reached_keeps_ui_unverified(self):
        r = self.run_ui(Judge(mcm_reachable=False), phase="mcm")
        self.assertEqual("UNVERIFIED", r["status"], r)
        self.assertEqual("MCM_LIST_NOT_REACHED",
                         [c for c in r["checks"] if c["name"] == "mcm_list"][0]["reason"])
        self.assertNotIn("report_only", r)


class SmokeReportOnly(Base):
    FLAGS = {"language_gating": False, "mcm_gating": False}

    def test_language_fail_leaves_rows_pass_and_is_recorded(self):
        j = Judge(language=FAIL)
        r = self.run_ui(j, phase="menus", **self.FLAGS)
        self.assertEqual("PASS", r["status"], r)
        self.assertIn("all_zh", j.expected)  # the language part is still asked
        for c in r["checks"]:
            if c.get("verdict") and c["verdict"].get("parts"):
                self.assertEqual("PASS", c["status"], c)
                self.assertEqual("FAIL", c["verdict"]["parts"]["language"]["status"])
                self.assertEqual([{"part": "language", "status": "FAIL",
                                   "reason": "VISION_WRONG_CHOICE"}],
                                 c["verdict"]["report_only"])
        names = {w["name"] for w in r["report_only"]}
        self.assertIn("inventory.language", names)
        self.assertTrue(all(w["status"] == "FAIL" for w in r["report_only"]))

    def test_screen_fail_still_fails_row(self):
        r = self.run_ui(Judge(screen=FAIL), phase="menus", **self.FLAGS)
        self.assertEqual("UNVERIFIED", r["status"], r)
        self.assertTrue(any(c["status"] == "FAIL" for c in r["checks"]))

    def test_mcm_not_reached_no_longer_blocks(self):
        r = self.run_ui(Judge(mcm_reachable=False), phase="mcm", **self.FLAGS)
        self.assertEqual("PASS", r["status"], r)
        got = {w["name"]: w for w in r["report_only"]}
        self.assertEqual("MCM_LIST_NOT_REACHED", got["mcm_list"]["reason"])
        self.assertEqual("UNVERIFIED", got["mcm_list"]["status"])
        self.assertIn("mcm_page", got)

    def test_main_menu_language_report_only_screen_still_gates(self):
        v = ui.ui_verdict({"path": "m.png"}, "main_menu", judge=Judge(language=FAIL),
                          report_only=("language",))
        self.assertEqual("PASS", v["status"])
        self.assertEqual("FAIL", v["parts"]["language"]["status"])
        self.assertEqual("language", v["report_only"][0]["part"])
        v = ui.ui_verdict({"path": "m.png"}, "main_menu", judge=Judge(screen=FAIL),
                          report_only=("language",))
        self.assertEqual("FAIL", v["status"])

    def test_merge_keeps_report_only(self):
        a = self.run_ui(Judge(language=FAIL), phase="menus", **self.FLAGS)
        b = self.run_ui(Judge(mcm_reachable=False), phase="mcm", **self.FLAGS)
        m = ui.merge_ui_results(a, b)
        self.assertEqual("PASS", m["status"], m)
        self.assertEqual(len(a["report_only"]) + len(b["report_only"]), len(m["report_only"]))


class WorldqaWiring(unittest.TestCase):
    def test_smoke_flags_are_derived_from_size_only(self):
        src = (Path(__file__).resolve().parents[1] / "tools" / "modops_worldqa.py").read_text(
            encoding="utf-8")
        self.assertIn('smoke_ui_flags = {"language_gating": not smoke, "mcm_gating": not smoke}',
                      src)
        self.assertIn('smoke_menu_report_only = ("language",) if smoke else ()', src)
        self.assertEqual(2, src.count("**smoke_ui_flags"))


if __name__ == "__main__":
    unittest.main()
