"""T21 round 5: every in-game foreground check uses the same bounded refocus."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))

import modops_ime as ime
import modops_refocus as refocus_mod
import modops_worldqa as wq
import test_t20_round3 as _t


class LateStability(_t.FakeStability):
    """Activation is reported refused, but the window comes to the front a little later."""

    def __init__(self, front_after_polls, **kw):
        super().__init__(**kw)
        self.polls = 0
        self.front_after = front_after_polls

    def _foreground_hwnd(self):
        if self.front == "other" and self.attempts:
            self.polls += 1
            if self.polls >= self.front_after:
                self.front = "game"
        return super()._foreground_hwnd()


def real_sender(state):
    """A real InputSender whose foreground is driven by `state['front']`."""
    sent = []
    return wq.InputSender(
        7, foreground_pid=lambda: 7 if state["front"] == "game" else 99,
        foreground_hwnd=lambda: 1 if state["front"] == "game" else 2,
        main_hwnd=lambda pid: 1, last_input=lambda: 1,
        send_scan=lambda code, up: sent.append((code, up)), sleep=lambda _s: None), sent


def wrapped(stab, state, tries=3):
    raw, sent = real_sender(state)
    events = []
    stab_front = stab

    class Link:
        def __getattr__(self, name):
            return getattr(stab_front, name)

        def _foreground_skyrim(self, pid, *, trace=None, allow_alt=False):
            ok, err = stab_front._foreground_skyrim(pid, trace=trace, allow_alt=allow_alt)
            state["front"] = stab_front.front
            return ok, err

    refocus = refocus_mod.make_refocus(7, Link(), sender=raw, events=events, tries=tries,
                                       sleep=lambda _s: None)
    return refocus_mod.RefocusSender(raw, refocus), raw, sent, events


class SetupLoss(unittest.TestCase):
    def test_setup_input_regains_focus_and_records_the_thief(self):
        state = {"front": "other"}
        stab = _t.FakeStability(accept_on=2, thief={
            "hwnd": 2, "pid": 99, "exe": "windowsterminal.exe",
            "class": "CASCADIA_HOSTING_WINDOW_CLASS", "title": "Windows Terminal"})
        proxy, raw, sent, events = wrapped(stab, state)
        proxy.key("Enter", 10)
        self.assertTrue(sent)
        self.assertEqual("windowsterminal.exe", events[0]["thief_exe"])
        self.assertEqual(2, events[0]["tries"])
        self.assertTrue(events[0]["regained"])

    def test_refocus_that_never_works_stops_after_three_tries_and_sends_nothing(self):
        state = {"front": "other"}
        proxy, raw, sent, events = wrapped(_t.FakeStability(accept_on=None), state)
        with self.assertRaises(wq.ForegroundLost):
            proxy.key("Enter", 10)
        self.assertEqual([], sent)
        self.assertEqual(3, events[0]["tries"])
        self.assertFalse(events[0]["regained"])

    def test_window_that_arrives_late_is_waited_for(self):
        stab = LateStability(front_after_polls=4)
        func = refocus_mod.make_refocus(1, stab, events=[], sleep=lambda _s: None)
        self.assertTrue(func())

    def test_private_helpers_are_not_guarded_proxies(self):
        state = {"front": "other"}
        proxy, raw, sent, events = wrapped(_t.FakeStability(accept_on=1), state)
        self.assertEqual(99, proxy._foreground_pid())   # no refocus, no event
        self.assertEqual([], events)
        self.assertIs(raw._last_injected_tick, proxy._last_injected_tick)

    def test_run_uses_one_refocus_wrapped_sender_for_everything(self):
        src = (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8")
        self.assertIn("sender = ui_sender = modops_refocus.RefocusSender(", src)
        self.assertNotIn(" sender = InputSender(state[\"pid\"])", src)


class SaveCheckLoss(unittest.TestCase):
    def test_save_check_console_regains_focus_instead_of_refusing(self):
        state = {"front": "other"}
        stab = _t.FakeStability(accept_on=1)
        proxy, raw, sent, events = wrapped(stab, state)
        out = wq.send_guarded_console_command(proxy, "save " + wq.QA_SAVE_NAME,
                                              sleep=lambda _s: None)
        self.assertNotEqual("REFUSED_FOREGROUND", out["status"])
        self.assertEqual(1, len(events))
        self.assertTrue(events[0]["regained"])

    def test_save_check_console_refuses_only_when_focus_cannot_be_regained(self):
        state = {"front": "other"}
        proxy, raw, sent, events = wrapped(_t.FakeStability(accept_on=None), state)
        out = wq.send_guarded_console_command(proxy, "save " + wq.QA_SAVE_NAME,
                                              sleep=lambda _s: None)
        self.assertEqual("REFUSED_FOREGROUND", out["status"])
        self.assertEqual(3, events[0]["tries"])
        self.assertEqual([], sent)


class ImeTimeout(unittest.TestCase):
    class Backend:
        def pid_of(self, hwnd):
            return 7

        def get_context(self, hwnd):
            return None

        def default_ime_hwnd(self, hwnd):
            return 5

        def message(self, hwnd, command, value=0, timeout_ms=300):
            raise TimeoutError("SendMessageTimeoutW failed or timed out")

    def test_wm_ime_control_timeout_is_evidence_not_an_exception(self):
        out = ime.close_window_ime(7, 1, backend=self.Backend(), main_hwnd=lambda pid: 1)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("TimeoutError", out["error"])

    def test_guard_survives_repeated_timeouts(self):
        guard = ime.GameImeGuard(7, backend=self.Backend(), main_hwnd=lambda pid: 1)
        for _ in range(4):
            out = guard.ensure(hwnd=1, retry=True)
        self.assertEqual("IME_UNVERIFIED", out["status"])

    def test_ime_status_is_not_a_verify_veto(self):
        src = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        self.assertIn("IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto", src)


if __name__ == "__main__":
    unittest.main()
