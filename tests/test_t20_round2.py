"""T20 round 2: focus wait, UI phase split, book exception, tolerant model JSON."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops_actions_extra as extra, modops_uiqa as ui, modops_vision as vision, test_t20_ui_flow as _flow

FakeSender, FakeNative = _flow.FakeSender, _flow.FakeNative


class ForegroundLost(Exception):
    pass


class FocusWait(unittest.TestCase):
    def test_brief_and_permanent_focus_loss(self):
        calls, now = {"n": 0}, {"t": 0.0}
        class Sender1:
            key = mouse = button = lambda *a, **k: None
            def guard(self):
                calls["n"] += 1
                if calls["n"] <= 3:
                    raise ForegroundLost("terminal owns foreground")
        class Native1:
            request = lambda self, cmd, **kw: {"ok": True, "ready": True, "sneaking": False, "pitch": -1.0}
        r1 = extra.run_extra(Sender1(), Native1(), lambda l: {"path": l}, health_check=lambda: False, window_state=lambda: {"hung": False},
                             clock=lambda: now["t"], sleep=lambda s: now.__setitem__("t", now["t"] + s))
        self.assertNotIn("ForegroundLost", " ".join(str(g.get("reason")) for g in r1["groups"]))
        class Sender2:
            guard = lambda self: (_ for _ in ()).throw(ForegroundLost("stolen"))
        class Native2:
            request = lambda self, *a, **k: {"ok": True, "ready": True}
        r2 = extra.run_extra(Sender2(), Native2(), lambda l: {"path": l}, health_check=lambda: False, window_state=lambda: {"hung": False},
                             clock=lambda: now["t"], sleep=lambda s: now.__setitem__("t", now["t"] + s))
        self.assertTrue(r2["status"] not in ("PASS", "PASS_WITH_NATIVE_EXCEPTIONS") and any("ForegroundLost" in str(g.get("reason")) for g in r2["groups"]))


class UiPhases(unittest.TestCase):
    def setUp(self):
        self.sender, self.native = FakeSender(), FakeNative()
        self.sender.native = self.native

    def judge(self, path, prompt, choices, expected, **kw):
        if expected == "mcm_selected":
            self.native.mcm_mode = True
        return {"status": "PASS", "answer": {"choice": expected, "confidence": .97}}

    run_phase = lambda self, phase: ui.run_ui_checks(self.sender, self.native, lambda l: {"path": f"x/{l}.png"}, judge=self.judge, health_check=lambda: False, sleep=lambda s: None, phase=phase)

    def test_phases_merge_and_book_refusal_exceptions(self):
        a = self.run_phase("menus")
        self.assertTrue(a["status"] == "PASS" and self.sender.keys.count("Enter") == 1 and not any(c["name"].startswith("mcm") for c in a["checks"]))
        self.setUp()
        b = self.run_phase("mcm")
        merged = ui.merge_ui_results(a, b)
        self.assertEqual(("PASS", "all", "UNVERIFIED"), (merged["status"], merged["phase"], ui.merge_ui_results(a, dict(b, status="UNVERIFIED", reason="MCM_X"))["status"]))
        self.setUp()
        native = FakeNative()
        tween_b = lambda: (last := max((i for i, k in enumerate(self.sender.keys) if k == "Tab"), default=-1)) >= 0 and "Escape" not in self.sender.keys[last:]
        stats_o = lambda: (last := max((i for i, k in enumerate(self.sender.keys) if k == "Enter"), default=-1)) >= 0 and "Escape" not in self.sender.keys[last:]
        native.request = lambda cmd, **kw: {"ok": True, "book_available": True} if cmd == "book" else {"ok": False} if cmd == "open_book" else {"ok": True, "ready": True, "menu_blocked": tween_b(), "stats_menu_open": stats_o()}
        self.sender.native = native
        self.assertEqual("PASS_WITH_NATIVE_EXCEPTIONS", ui.run_ui_checks(self.sender, native, lambda l: {"path": f"x/{l}.png"}, judge=self.judge, health_check=lambda: False, sleep=lambda s: None, phase="menus")["status"])
        self.setUp()
        self.sender.native = native
        native.request = lambda cmd, **kw: {"ok": False, "book_available": False} if cmd == "book" else {"ok": True, "ready": True, "menu_blocked": tween_b(), "stats_menu_open": stats_o()}
        self.assertEqual("UNVERIFIED", ui.run_ui_checks(self.sender, native, lambda l: {"path": f"x/{l}.png"}, judge=self.judge, health_check=lambda: False, sleep=lambda s: None, phase="menus")["status"])


class TolerantJson(unittest.TestCase):
    def test_fenced_object_accepted_garbage_rejected(self):
        self.assertEqual(({"a": 1}, {"a": 1}), (vision._extract_json('```json\n{"a": 1}\n```'), vision._extract_json('Answer: {"a": 1}')))
        for bad in ("no json", "{", "}{", None):
            with self.assertRaises(ValueError):
                vision._extract_json(bad)


if __name__ == "__main__":
    unittest.main()
