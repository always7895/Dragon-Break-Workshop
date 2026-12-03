"""Round 2 startup gate: bounded focus/low-rate Papyrus, never weaken action proof."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from modops_worldqa_startup import await_action_startup_quiet

class Clock:
    t = 0.0
    now = lambda self: self.t
    sleep = lambda self, s: setattr(self, "t", self.t + s)

class ForegroundLost(Exception):
    def __init__(self, owner_input_at_loss=False):
        self.owner_input_at_loss = owner_input_at_loss

class Round2StartupGate(unittest.TestCase):
    def gate(self, log, guard=lambda: None, probe=None, **kw):
        c = Clock()
        return await_action_startup_quiet(read_log_stamp=lambda: log(c.now()), probe_state=probe(c) if probe else (lambda: {"ready": True}),
                                          valid_state=lambda r: r.get("ready") is True, guard=guard(c), health_check=lambda: False, clock=c.now, sleep=c.sleep, **kw)

    def test_papyrus_rates_focus_pauses_owner_input_and_slow_native(self):
        out = self.gate(lambda t: (int(t * 1e9), 200000 + int(t * 160)), guard=lambda c: (lambda: None), min_settle_s=25, quiet_s=10)
        self.assertTrue(out["status"] == "PASS" and out["elapsed_s"] >= 25 and any(s["papyrus_rate_bytes_s"] is not None for s in out["samples"]))

        burst = self.gate(lambda t: (int(t * 1e9), int(t * 10000)), guard=lambda c: (lambda: None), min_settle_s=5, quiet_s=8, max_wait_s=16)
        self.assertEqual(("UNVERIFIED", "STARTUP_QUIET_DEADLINE", True), (burst["status"], burst["reason"], any(s["papyrus_startup_burst"] for s in burst["samples"])))

        ret = self.gate(lambda t: 1, guard=lambda c: (lambda: (_ for _ in ()).throw(ForegroundLost(False)) if 8 <= c.now() < 10 else None), passive_focus_return_s=4.0)
        self.assertEqual(("PASS", "PASSIVE_RETURN", True, True), (ret["status"], ret["focus_pauses"][0]["result"], ret["elapsed_s"] >= 25, ret["samples"][-1]["quiet_s"] >= 10))

        calls = [0]
        own = self.gate(lambda t: 1, guard=lambda c: (lambda: (calls.__setitem__(0, calls[0] + 1), (_ for _ in ()).throw(ForegroundLost(True)))), passive_focus_return_s=6)
        self.assertEqual(("UNVERIFIED", "OWNER_FOREGROUND_INPUT", 1), (own["status"], own["reason"], calls[0]))

        lost = self.gate(lambda t: 1, guard=lambda c: (lambda: (_ for _ in ()).throw(ForegroundLost(False))), passive_focus_return_s=2)
        self.assertEqual(("UNVERIFIED", "FOREGROUND_NOT_RESTORED", True, 0), (lost["status"], lost["reason"], lost["elapsed_s"] <= 2.25, lost["sample_count"]))

        slow = self.gate(lambda t: 1, guard=lambda c: (lambda: None), probe=lambda c: (lambda: (c.sleep(1.1), {"ready": True})[-1]), max_wait_s=30)
        self.assertEqual("UNVERIFIED", slow["status"])

if __name__ == "__main__":
    unittest.main()
