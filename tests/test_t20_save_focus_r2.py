"""T20: only policy-checked natural/authorized focus return permits native postload read."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from modops_worldqa import ForegroundLost, save_native_state_with_focus_recovery


class Sender:
    def __init__(self, owner=False, permanent=False):
        self.n, self.owner, self.permanent, self._last_injected_tick = 0, owner, permanent, 123

    def guard(self):
        self.n += 1
        if self.n == 1 or self.permanent:
            raise ForegroundLost("away", owner_input_at_loss=self.owner)


class Native:
    def __init__(self):
        self.calls = 0

    def request(self, cmd, guard=None):
        if guard:
            guard()
        self.calls += 1
        return {"ok": True, "ready": True, "command": cmd}


class Recovery:
    def __init__(self, back=True, failed=None):
        self.calls, self.back, self.failed = [], back, failed

    def wait(self, **kwargs):
        self.calls.append(kwargs)
        return {"back": self.back, "failure": self.failed}


class SaveFocus(unittest.TestCase):
    def test_focus_recovery_and_refusals(self):
        sender, native, focus = Sender(), Native(), Recovery()
        state = save_native_state_with_focus_recovery(sender, native, focus, lambda: False, lambda: 7)
        self.assertEqual(("state", 1, "save_check", 123),
                         (state["command"], native.calls, focus.calls[0]["phase"], focus.calls[0]["injected_tick"]))
        for name, s, f, no_wait in (
            ("owner_input", Sender(owner=True), Recovery(), True),
            ("unrecovered", Sender(permanent=True), Recovery(back=False), False),
            ("policy_failure", Sender(), Recovery(back=True, failed="health"), False),
        ):
            with self.subTest(name=name):
                nat = Native()
                with self.assertRaises(ForegroundLost):
                    save_native_state_with_focus_recovery(s, nat, f, lambda: False, lambda: 7)
                self.assertEqual(0, nat.calls)
                if no_wait:
                    self.assertEqual([], f.calls)


if __name__ == "__main__":
    unittest.main()
