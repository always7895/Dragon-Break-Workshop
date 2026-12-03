"""T21 round 5: every in-game foreground check uses the same bounded refocus."""
import sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (ROOT / "tools", HERE):
    sys.path.insert(0, str(p))
import modops_ime as ime, modops_refocus as refocus_mod, modops_worldqa as wq, test_t20_round3 as _t
class LateStability(_t.FakeStability):
    def __init__(self, front_after_polls, **kw):
        super().__init__(**kw)
        self.polls, self.front_after = 0, front_after_polls
    def _foreground_hwnd(self):
        if self.front == "other" and self.attempts:
            self.polls += 1
            if self.polls >= self.front_after:
                self.front = "game"
        return super()._foreground_hwnd()
def real_sender(state):
    sent = []
    return wq.InputSender( 7, foreground_pid=lambda: 7 if state["front"] == "game" else 99, foreground_hwnd=lambda: 1 if state["front"] == "game" else 2, main_hwnd=lambda pid: 1, last_input=lambda: 1, send_scan=lambda code, up: sent.append((code, up)), sleep=lambda _s: None), sent
def wrapped(stab, state, tries=3):
    raw, sent = real_sender(state)
    events = []
    class Link:
        def __getattr__(self, name):
            return getattr(stab, name)
        def _foreground_skyrim(self, pid, *, trace=None, allow_alt=False):
            ok, err = stab._foreground_skyrim(pid, trace=trace, allow_alt=allow_alt)
            state["front"] = stab.front
            return ok, err
    refocus = refocus_mod.make_refocus(7, Link(), sender=raw, events=events, tries=tries, sleep=lambda _s: None)
    return refocus_mod.RefocusSender(raw, refocus), raw, sent, events
class SetupLoss(unittest.TestCase):
    def test_refocus_regain_failure_late_private_and_wiring(self):
        stab = _t.FakeStability(accept_on=2, thief={ "hwnd": 2, "pid": 99, "exe": "windowsterminal.exe", "class": "CASCADIA_HOSTING_WINDOW_CLASS", "title": "Windows Terminal"})
        proxy, _, sent, events = wrapped(stab, {"front": "other"})
        proxy.key("Enter", 10)
        self.assertTrue(sent)
        self.assertEqual(("windowsterminal.exe", 2, True), (events[0]["thief_exe"], events[0]["tries"], events[0]["regained"]))
        proxy, _, sent, events = wrapped(_t.FakeStability(accept_on=None), {"front": "other"})
        self.assertRaises(wq.ForegroundLost, lambda: proxy.key("Enter", 10))
        self.assertEqual([], sent)
        self.assertEqual((3, False), (events[0]["tries"], events[0]["regained"]))
        self.assertTrue(refocus_mod.make_refocus(1, LateStability(front_after_polls=4), events=[], sleep=lambda _s: None)())
        proxy, raw, _, events = wrapped(_t.FakeStability(accept_on=1), {"front": "other"})
        self.assertEqual(99, proxy._foreground_pid())
        self.assertEqual([], events)
        self.assertIs(raw._last_injected_tick, proxy._last_injected_tick)
        src = (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8")
        self.assertIn("sender = ui_sender = modops_refocus.RefocusSender(", src)
        self.assertNotIn(" sender = InputSender(state[\"pid\"])", src)
class SaveCheckLoss(unittest.TestCase):
    def test_save_check_console_regain_and_refuse(self):
        proxy, _, _, events = wrapped(_t.FakeStability(accept_on=1), {"front": "other"})
        out = wq.send_guarded_console_command(proxy, "save " + wq.QA_SAVE_NAME, sleep=lambda _s: None)
        self.assertNotEqual("REFUSED_FOREGROUND", out["status"])
        self.assertEqual(1, len(events))
        self.assertTrue(events[0]["regained"])
        proxy, _, sent, events = wrapped(_t.FakeStability(accept_on=None), {"front": "other"})
        out = wq.send_guarded_console_command(proxy, "save " + wq.QA_SAVE_NAME, sleep=lambda _s: None)
        self.assertEqual(("REFUSED_FOREGROUND", 3, []), (out["status"], events[0]["tries"], sent))
class ImeTimeout(unittest.TestCase):
    class Backend:
        pid_of = staticmethod(lambda hwnd: 7)
        get_context = staticmethod(lambda hwnd: None)
        default_ime_hwnd = staticmethod(lambda hwnd: 5)
        def message(self, hwnd, command, value=0, timeout_ms=300):
            raise TimeoutError("SendMessageTimeoutW failed or timed out")
    def test_ime_timeouts_and_verify_veto_comment(self):
        out = ime.close_window_ime(7, 1, backend=self.Backend(), main_hwnd=lambda pid: 1)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("TimeoutError", out["error"])
        guard = ime.GameImeGuard(7, backend=self.Backend(), main_hwnd=lambda pid: 1)
        for _ in range(4):
            out = guard.ensure(hwnd=1, retry=True)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto", (ROOT / "tools" / "modops.py").read_text(encoding="utf-8"))
if __name__ == "__main__":
    unittest.main()
