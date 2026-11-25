"""T20 round 4: PID evidence, helper exit proof, VERIFY grass skip, book base-form, MCM page signal."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))

import modops
import modops_stability as st
import modops_uiqa as ui


class Done:
    def __init__(self, out="", code=0):
        self.stdout, self.returncode = out, code


class Round4Tests(unittest.TestCase):
    def test_budget_violation_names_the_extra_process(self):
        budget = modops.GameLaunchBudget()
        budget.launch_attempts = 1
        budget.observe([70296])
        real = st.skyrim_process_details
        st.skyrim_process_details = lambda pids: [{"ProcessId": p, "ParentProcessId": 4} for p in sorted(pids)]
        try:
            with self.assertRaises(modops.ModopsError) as ctx:
                budget.observe([6192])
        finally:
            st.skyrim_process_details = real
        text = str(ctx.exception)
        self.assertIn("multiple Skyrim PIDs [6192, 70296]", text)
        self.assertIn("ParentProcessId", text)

    def test_process_details_parse_and_missing(self):
        def runner(cmd, **kw):
            return Done(json.dumps({"ProcessId": 6192, "ParentProcessId": 11,
                                    "ExecutablePath": "x/SkyrimSE.exe", "CommandLine": "y"}))
        rows = st.skyrim_process_details({6192, 7}, runner=runner, windows=True)
        self.assertEqual("ALREADY_EXITED", rows[0]["detail"])  # pid 7
        self.assertEqual(11, rows[1]["ParentProcessId"])
        def broken(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 1)
        self.assertEqual("UNAVAILABLE", st.skyrim_process_details({5}, runner=broken, windows=True)[0]["detail"])
        self.assertEqual([], st.skyrim_process_details({5}, windows=False))

    def test_helper_exit_is_proven_or_refused(self):
        seq = iter(['"FasterNGIO.exe","41","Console","1","1 K"', ""])
        calls = []
        def runner(cmd, **kw):
            calls.append(cmd)
            return Done(next(seq))
        now = [0.0]
        self.assertTrue(st.await_helpers_exit(timeout_s=5, runner=runner, windows=True,
                                              clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
        self.assertEqual(2, len(calls))
        stuck = lambda cmd, **kw: Done('"FasterNGIO.exe","41","Console","1","1 K"')
        with self.assertRaises(ValueError):
            st.await_helpers_exit(timeout_s=1, runner=stuck, windows=True,
                                  clock=lambda: now.__setitem__(0, now[0] + 1) or now[0], sleep=lambda s: None)

    def test_verify_skips_grass_generation_and_helper_is_awaited_after_run(self):
        text = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        self.assertIn('ctx._go_report.get("mode") == "VERIFY"', text)
        self.assertIn("SKIPPED in VERIFY: cache not ready; no helper process started", text)
        stab = (ROOT / "tools" / "modops_stability.py").read_text(encoding="utf-8")
        self.assertIn("await_helpers_exit(timeout_s=30.0)", stab)

    def test_native_book_base_form_fallback(self):
        cpp = (ROOT / "tools" / "qa_coc" / "ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertIn("RE::BookMenu::OpenMenuFromBaseForm(book)", cpp)
        self.assertIn("QA_BOOK_BASEFORM_REQUESTED", cpp)
        self.assertLess(cpp.index("book->Read(player)"), cpp.index("OpenMenuFromBaseForm(book)"))
        self.assertLess(cpp.index("OpenMenuFromBaseForm(book)"), cpp.index("PlaceObjectAtMe(book"))

    def test_mcm_page_question_is_unambiguous(self):
        prompt, choices, expected = ui.question("mcm_page")
        self.assertEqual("mcm_page_zh", expected)
        self.assertIn("ONE mod's own settings page", prompt)
        self.assertEqual("The mod list, an empty or half-drawn panel or any other screen", choices["other"])


class McmPageSignal(unittest.TestCase):
    def test_page_is_photographed_only_after_native_signal_and_settle(self):
        from test_t20_ui_flow import FakeSender, FakeNative
        sender, native = FakeSender(), FakeNative()
        sender.native = native
        shots = []
        def capture(label):
            shots.append(label)
            return {"path": "fake/" + label + ".png"}
        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected":
                native.mcm_mode = True
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        r = ui.run_ui_checks(sender, native, capture, judge=judge, health_check=lambda: False,
                             sleep=lambda s: None)
        steps = [n for n in r["navigation"] if n.get("step") == "mcm-page-settle"]
        self.assertEqual(1, len(steps))
        self.assertTrue(steps[0]["native_signal"])
        self.assertIn("ui-mcm_page", shots)

    def test_empty_page_is_retried_once_then_passes(self):
        from test_t20_ui_flow import FakeSender, FakeNative
        sender, native = FakeSender(), FakeNative()
        sender.native = native
        seen = []
        def capture(label):
            return {"path": "fake/" + label + ".png"}
        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected":
                native.mcm_mode = True
            if expected == "screen_ok" and "mcm_page" in path:
                seen.append(path)
                if len(seen) == 1:
                    return {"status": "FAIL", "answer": {"choice": "other", "confidence": .9}}
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": .97}}
        r = ui.run_ui_checks(sender, native, capture, judge=judge, health_check=lambda: False,
                             sleep=lambda s: None)
        pages = [c for c in r["checks"] if c["name"] == "mcm_page"]
        self.assertEqual(["PASS"], [c["status"] for c in pages])
        self.assertEqual(2, len(seen))
        self.assertTrue(any(n.get("step") == "mcm-page-retry" for n in r["navigation"]))


if __name__ == "__main__":
    unittest.main()
