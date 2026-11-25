"""R3: no jump/sprint input during a busy initialization, strict native proof kept."""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from modops_worldqa_startup import await_action_startup_quiet


class _Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class StartupQuietGateTests(unittest.TestCase):
    def setUp(self):
        self.clock = _Clock()
        self.guards = 0
        self.probes = 0

    def run_gate(self, stamp=None, latency=0.05, state=True, health=False, **kwargs):
        def guard():
            self.guards += 1

        def probe():
            self.probes += 1
            self.clock.sleep(latency)
            return {"ready": state}

        def read_stamp():
            return stamp(self.clock.t) if callable(stamp) else stamp

        return await_action_startup_quiet(
            read_log_stamp=read_stamp, probe_state=probe,
            valid_state=lambda r: r.get("ready") is True,
            guard=guard, health_check=lambda: health,
            clock=self.clock.now, sleep=self.clock.sleep,
            **kwargs)

    def test_pass_only_after_quiet_duration_and_four_fast_native_samples(self):
        out = self.run_gate(stamp=lambda t: 1 if t < 15 else 2)
        self.assertEqual(out["status"], "PASS")
        self.assertGreaterEqual(out["elapsed_s"], 25)
        self.assertGreaterEqual(out["samples"][-1]["quiet_s"], 10)
        self.assertGreaterEqual(out["samples"][-1]["consecutive_fast"], 4)
        self.assertGreaterEqual(self.guards, 4)

    def test_persistent_papyrus_activity_never_authorizes_actions(self):
        out = self.run_gate(stamp=lambda t: int(t // 2),
                            max_wait_s=16, min_settle_s=5, quiet_s=8)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertEqual(out["reason"], "STARTUP_QUIET_DEADLINE")

    def test_consistently_slow_native_replies_cannot_pass(self):
        out = self.run_gate(stamp=1, latency=1.3,
                            max_wait_s=12, min_settle_s=3, quiet_s=3)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertFalse(any(s["native_fast_ready"] for s in out["samples"]))

    def test_health_failure_is_fail_closed_without_input(self):
        out = self.run_gate(stamp=1, health=True)
        self.assertEqual(out["reason"], "GAME_HEALTH_FAILED")
        self.assertEqual(self.probes, 0)

    def test_absent_papyrus_log_never_passes(self):
        out = self.run_gate(stamp=None)
        self.assertEqual(out["reason"], "PAPYRUS_LOG_UNAVAILABLE")

    def test_foreground_failure_aborts(self):
        class ForegroundLost(Exception):
            pass

        def guard():
            raise ForegroundLost()

        out = await_action_startup_quiet(
            read_log_stamp=lambda: 1, probe_state=lambda: {},
            valid_state=bool, guard=guard, health_check=lambda: False,
            clock=self.clock.now, sleep=self.clock.sleep)
        self.assertEqual(out["status"], "UNVERIFIED")
        self.assertEqual(out["reason"], "HEALTH_OR_FOREGROUND_UNVERIFIED")

    def test_source_preflight_order_and_mandatory_sprinting_true(self):
        source = (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run")
        named_calls = [
            (n.func.id, n.lineno) for n in ast.walk(main)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        names = dict(named_calls)
        self.assertLess(names["await_action_startup_quiet"], names["run_action_qa"])
        action = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_action_qa")
        seen = False
        for n in ast.walk(action):
            if (isinstance(n, ast.Compare) and
                len(n.ops) == 1 and isinstance(n.ops[0], ast.Is) and
                isinstance(n.comparators[0], ast.Constant) and n.comparators[0].value is True and
                isinstance(n.left, ast.Call) and isinstance(n.left.func, ast.Attribute) and
                n.left.func.attr == "get" and n.left.args and
                isinstance(n.left.args[0], ast.Constant) and n.left.args[0].value == "sprinting"):
                seen = True
        self.assertTrue(seen, "native sprinting_true must still be required")


if __name__ == "__main__":
    unittest.main()
