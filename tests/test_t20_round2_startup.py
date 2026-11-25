"""Round 2 startup gate: bounded focus/low-rate Papyrus, never weaken action proof."""
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from modops_worldqa_startup import await_action_startup_quiet


class Clock:
    t = 0.0
    def now(self): return self.t
    def sleep(self, seconds): self.t += seconds


class ForegroundLost(Exception):
    def __init__(self, owner_input_at_loss=False):
        self.owner_input_at_loss = owner_input_at_loss


class Round2StartupGate(unittest.TestCase):
    def gate(self, log, guard=lambda: None, native=lambda: True, **kw):
        c = Clock()
        out = await_action_startup_quiet(
            read_log_stamp=lambda: log(c.now()),
            probe_state=lambda: {"ready": native(c.now())},
            valid_state=lambda r: r.get("ready") is True,
            guard=guard, health_check=lambda: False,
            clock=c.now, sleep=c.sleep,
            **kw)
        return out

    def test_low_rate_background_papyrus_does_not_reset_real_quiet(self):
        c = Clock()
        def log():
            return (int(c.now()*1e9), 200000+int(c.now()*160))
        out = await_action_startup_quiet(
            read_log_stamp=log, probe_state=lambda: {"ready": True},
            valid_state=lambda r: r["ready"], guard=lambda: None,
            health_check=lambda: False, clock=c.now, sleep=c.sleep,
            min_settle_s=25, quiet_s=10)
        self.assertEqual("PASS", out["status"], out)
        self.assertGreaterEqual(out["elapsed_s"], 25)
        self.assertTrue(any(s["papyrus_rate_bytes_s"] is not None for s in out["samples"]))

    def test_rapid_startup_papyrus_never_certifies(self):
        out = self.gate(lambda t: (int(t*1e9), int(t*10000)),
                        min_settle_s=5, quiet_s=8, max_wait_s=16)
        self.assertEqual(("UNVERIFIED", "STARTUP_QUIET_DEADLINE"),
                         (out["status"], out["reason"]))
        self.assertTrue(any(s["papyrus_startup_burst"] for s in out["samples"]))

    def test_passive_focus_return_requires_new_quiet_window(self):
        c = Clock()
        def guard():
            if 8 <= c.now() < 10:
                raise ForegroundLost(False)
        out = await_action_startup_quiet(
            read_log_stamp=lambda: 1, probe_state=lambda: {"ready": True},
            valid_state=lambda r: r["ready"], guard=guard,
            health_check=lambda: False, clock=c.now, sleep=c.sleep,
            passive_focus_return_s=4.0)
        self.assertEqual("PASS", out["status"], out)
        self.assertEqual("PASSIVE_RETURN", out["focus_pauses"][0]["result"])
        self.assertGreaterEqual(out["elapsed_s"], 25)
        self.assertGreaterEqual(out["samples"][-1]["quiet_s"], 10)

    def test_owner_input_never_recovers_or_injects(self):
        calls = {"n": 0}
        def guard():
            calls["n"] += 1
            raise ForegroundLost(True)
        out = self.gate(lambda t: 1, guard=guard, passive_focus_return_s=6)
        self.assertEqual(("UNVERIFIED", "OWNER_FOREGROUND_INPUT"),
                         (out["status"], out["reason"]))
        self.assertEqual(1, calls["n"])

    def test_persistent_focus_loss_stops_after_bounded_wait(self):
        out = self.gate(lambda t: 1, guard=lambda: (_ for _ in ()).throw(ForegroundLost(False)),
                        passive_focus_return_s=2)
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertEqual("FOREGROUND_NOT_RESTORED", out["reason"])
        self.assertLessEqual(out["elapsed_s"], 2.25)
        self.assertEqual(0, out["sample_count"])

    def test_slow_native_still_never_passes(self):
        c = Clock()
        def probe():
            c.sleep(1.1)
            return {"ready": True}
        out = await_action_startup_quiet(
            read_log_stamp=lambda: 1, probe_state=probe,
            valid_state=lambda r: r["ready"], guard=lambda: None,
            health_check=lambda: False, clock=c.now, sleep=c.sleep,
            max_wait_s=30)
        self.assertEqual("UNVERIFIED", out["status"])


if __name__ == "__main__":
    unittest.main()
