"""T20 round 4: PID evidence, helper exit proof, VERIFY grass skip, book base-form, MCM page signal."""
import json, subprocess, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))

import modops, modops_stability as st, modops_uiqa as ui


class Done:
    def __init__(self, out="", code=0):
        self.stdout, self.returncode = out, code


class Round4Tests(unittest.TestCase):
    def test_budget_process_details_helpers_and_sources(self):
        budget, real = modops.GameLaunchBudget(), st.skyrim_process_details
        budget.launch_attempts = 1
        budget.observe([70296])
        st.skyrim_process_details = lambda pids: [{"ProcessId": p, "ParentProcessId": 4} for p in sorted(pids)]
        try:
            with self.assertRaises(modops.ModopsError) as ctx:
                budget.observe([6192])
        finally:
            st.skyrim_process_details = real
        self.assertTrue("multiple Skyrim PIDs [6192, 70296]" in str(ctx.exception) and "ParentProcessId" in str(ctx.exception))
        rows = st.skyrim_process_details({6192, 7}, runner=lambda c, **kw: Done(json.dumps({"ProcessId": 6192, "ParentProcessId": 11, "ExecutablePath": "x/SkyrimSE.exe", "CommandLine": "y"})), windows=True)
        self.assertEqual(("ALREADY_EXITED", 11, "UNAVAILABLE", []),
                         (rows[0]["detail"], rows[1]["ParentProcessId"],
                          st.skyrim_process_details({5}, runner=lambda c, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(c, 1)), windows=True)[0]["detail"],
                          st.skyrim_process_details({5}, windows=False)))
        seq, calls, now = iter(['"FasterNGIO.exe","41","Console","1","1 K"', ""]), [], [0.0]
        self.assertTrue(st.await_helpers_exit(timeout_s=5, runner=lambda c, **kw: (calls.append(c), Done(next(seq)))[1], windows=True, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
        self.assertEqual(2, len(calls))
        with self.assertRaises(ValueError):
            st.await_helpers_exit(timeout_s=1, runner=lambda c, **kw: Done('"FasterNGIO.exe","41","Console","1","1 K"'), windows=True, clock=lambda: now.__setitem__(0, now[0] + 1) or now[0], sleep=lambda s: None)
        text, stab, cpp = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8"), (ROOT / "tools" / "modops_stability.py").read_text(encoding="utf-8"), (ROOT / "tools" / "qa_coc" / "ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertTrue('ctx._go_report.get("mode") == "VERIFY"' in text and "SKIPPED in VERIFY: cache not ready; no helper process started" in text and "await_helpers_exit(timeout_s=30.0)" in stab)
        self.assertTrue("RE::BookMenu::OpenMenuFromBaseForm(book)" in cpp and "QA_BOOK_BASEFORM_REQUESTED" in cpp and cpp.index("book->Read(player)") < cpp.index("OpenMenuFromBaseForm(book)") < cpp.index("PlaceObjectAtMe(book"))
        prompt, choices, expected = ui.question("mcm_page")
        self.assertEqual(("mcm_page_zh", "The mod list, an empty or half-drawn panel or any other screen"), (expected, choices["other"]))
        self.assertIn("ONE mod's own settings page", prompt)


class McmPageSignal(unittest.TestCase):
    def test_page_settle_and_empty_retry(self):
        from test_t20_ui_flow import FakeNative, FakeSender
        s1, n1, shots = FakeSender(), FakeNative(), []
        s1.native = n1
        def j1(p, pr, ch, ex, **kw):
            if ex == "mcm_selected":
                n1.mcm_mode = True
            return {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}}
        r1 = ui.run_ui_checks(s1, n1, lambda l: (shots.append(l), {"path": f"fake/{l}.png"})[1], judge=j1, health_check=lambda: False, sleep=lambda s: None)
        steps = [n for n in r1["navigation"] if n.get("step") == "mcm-page-settle"]
        self.assertTrue(len(steps) == 1 and steps[0]["native_signal"] and "ui-mcm_page" in shots)
        s2, n2, seen = FakeSender(), FakeNative(), []
        s2.native = n2
        def j2(p, pr, ch, ex, **kw):
            if ex == "mcm_selected":
                n2.mcm_mode = True
            if ex == "screen_ok" and "mcm_page" in p:
                seen.append(p)
                if len(seen) == 1:
                    return {"status": "FAIL", "answer": {"choice": "other", "confidence": .9}}
            return {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}}
        r2 = ui.run_ui_checks(s2, n2, lambda l: {"path": f"fake/{l}.png"}, judge=j2, health_check=lambda: False, sleep=lambda s: None)
        self.assertTrue(["PASS"] == [c["status"] for c in r2["checks"] if c["name"] == "mcm_page"] and len(seen) == 2 and any(n.get("step") == "mcm-page-retry" for n in r2["navigation"]))

    def test_mcm_blank_right_panel_detection_and_subtab_advance(self):
        blank = [0.1] * 144
        populated = list(blank)
        populated[3 * 16 + 7] = 48.5
        self.assertTrue(ui._mcm_right_panel_blank({"image": {"grid": blank}}))
        self.assertFalse(ui._mcm_right_panel_blank({"image": {"grid": populated}}))
        self.assertFalse(ui._mcm_right_panel_blank({"image": {"grid": [0.1] * 10}}))
        self.assertFalse(ui._mcm_right_panel_blank(None))
        from test_t20_ui_flow import FakeNative, FakeSender
        s3, n3, mcm_page_judged, cap_count = FakeSender(), FakeNative(), [], [0]
        s3.native = n3
        def cap(l):
            if l == "ui-mcm_page":
                cap_count[0] += 1
                grid = blank if cap_count[0] <= 2 else populated
                return {"path": f"fake/{l}.png", "image": {"grid": grid}}
            return {"path": f"fake/{l}.png"}
        def j3(p, pr, ch, ex, **kw):
            if ex == "mcm_selected": n3.mcm_mode = True
            if "row_3" in ch: return {"status": "STEER", "reason": "NAVIGATION_STEP_NOT_FINAL", "answer": {"choice": "row_3", "confidence": .99}}
            if ex == "screen_ok" and "mcm_page" in str(p): mcm_page_judged.append(p)
            return {"status": "PASS", "backend": "fake", "answer": {"choice": ex, "confidence": .97}}
        r3 = ui.run_ui_checks(s3, n3, cap, judge=j3, health_check=lambda: False, sleep=lambda _s: None, phase="mcm")
        self.assertTrue(r3["status"] == "PASS" and len(mcm_page_judged) == 1 and any(n.get("step") == "mcm-page-subtab" for n in r3["navigation"]))


if __name__ == "__main__":
    unittest.main()
