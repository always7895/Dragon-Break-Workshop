"""T20 round 2: focus wait, UI phase split, book exception, tolerant model JSON."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops_actions_extra as extra
import modops_uiqa as ui
import modops_vision as vision
import test_t20_ui_flow as _flow
FakeSender, FakeNative = _flow.FakeSender, _flow.FakeNative


class ForegroundLost(Exception):
    pass


class FocusWait(unittest.TestCase):
    def test_brief_focus_loss_is_waited_out_not_failed(self):
        calls = {"n": 0}
        now = {"t": 0.0}

        class Sender:
            def guard(self):
                calls["n"] += 1
                if calls["n"] <= 3:
                    raise ForegroundLost("terminal owns foreground")
            def key(self, *a, **k): pass
            def mouse(self, *a, **k): pass
            def button(self, *a, **k): pass

        class Native:
            def request(self, command, **kw):
                return {"ok": True, "ready": True, "sneaking": False, "pitch": -1.0}

        def sleep(s):
            now["t"] += s
        result = extra.run_extra(
            Sender(), Native(), lambda label: {"path": label}, health_check=lambda: False,
            window_state=lambda: {"hung": False}, clock=lambda: now["t"], sleep=sleep)
        reasons = " ".join(str(g.get("reason")) for g in result["groups"])
        self.assertNotIn("ForegroundLost", reasons)

    def test_permanent_focus_loss_still_fails_after_bound(self):
        now = {"t": 0.0}

        class Sender:
            def guard(self):
                raise ForegroundLost("stolen")

        class Native:
            def request(self, *a, **k):
                return {"ok": True, "ready": True}

        def sleep(s):
            now["t"] += s
        result = extra.run_extra(
            Sender(), Native(), lambda label: {"path": label}, health_check=lambda: False,
            window_state=lambda: {"hung": False}, clock=lambda: now["t"], sleep=sleep)
        self.assertNotIn(result["status"], ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS"))
        self.assertTrue(any("ForegroundLost" in str(g.get("reason")) for g in result["groups"]))


class UiPhases(unittest.TestCase):
    def setUp(self):
        self.sender = FakeSender()
        self.native = FakeNative()
        self.sender.native = self.native

    def judge(self, path, prompt, choices, expected, **kw):
        if expected == "mcm_selected":
            self.native.mcm_mode = True
        return {"status": "PASS", "answer": {"choice": expected, "confidence": .97}}

    def run_phase(self, phase):
        return ui.run_ui_checks(self.sender, self.native, lambda l: {"path": "x/" + l + ".png"},
                                judge=self.judge, health_check=lambda: False,
                                sleep=lambda s: None, phase=phase)

    def test_menus_phase_never_touches_mcm(self):
        r = self.run_phase("menus")
        self.assertEqual("PASS", r["status"], r)
        self.assertEqual(1, self.sender.keys.count("Enter"))  # model-gated Skills only
        self.assertFalse(any(c["name"].startswith("mcm") for c in r["checks"]))

    def test_merge_requires_both_phases(self):
        a = self.run_phase("menus")
        b = self.run_phase("mcm")
        merged = ui.merge_ui_results(a, b)
        self.assertEqual("PASS", merged["status"], merged)
        self.assertEqual("all", merged["phase"])
        bad = ui.merge_ui_results(a, dict(b, status="UNVERIFIED", reason="MCM_X"))
        self.assertEqual("UNVERIFIED", bad["status"])

    def test_book_refusal_is_documented_exception_only_for_that_reason(self):
        native = FakeNative()

        def tween_blocked():
            # The Tab (tween) menu pauses the game until Escape closes it.
            keys = self.sender.keys
            last = max((i for i, k in enumerate(keys) if k == "Tab"), default=-1)
            return last >= 0 and "Escape" not in keys[last:]

        def stats_open():
            keys = self.sender.keys
            last = max((i for i, k in enumerate(keys) if k == "Enter"), default=-1)
            return last >= 0 and "Escape" not in keys[last:]
        native.request = lambda command, **kw: (
            {"ok": True, "book_available": True} if command == "book" else
            {"ok": False} if command == "open_book" else
            {"ok": True, "ready": True, "menu_blocked": tween_blocked(),
             "stats_menu_open": stats_open()})
        self.sender.native = native
        r = ui.run_ui_checks(self.sender, native, lambda l: {"path": "x/" + l + ".png"},
                             judge=self.judge, health_check=lambda: False,
                             sleep=lambda s: None, phase="menus")
        self.assertEqual("PASS_WITH_NATIVE_EXCEPTIONS", r["status"], r)
        native.request = lambda command, **kw: (
            {"ok": False, "book_available": False} if command == "book" else
            {"ok": True, "ready": True, "menu_blocked": tween_blocked(),
             "stats_menu_open": stats_open()})
        r = ui.run_ui_checks(self.sender, native, lambda l: {"path": "x/" + l + ".png"},
                             judge=self.judge, health_check=lambda: False,
                             sleep=lambda s: None, phase="menus")
        self.assertEqual("UNVERIFIED", r["status"])


class TolerantJson(unittest.TestCase):
    def test_fenced_object_accepted_garbage_rejected(self):
        self.assertEqual({"a": 1}, vision._extract_json('```json\n{"a": 1}\n```'))
        self.assertEqual({"a": 1}, vision._extract_json('Answer: {"a": 1}'))
        for bad in ("no json", "{", "}{", None):
            with self.assertRaises(ValueError):
                vision._extract_json(bad)


if __name__ == "__main__":
    unittest.main()
