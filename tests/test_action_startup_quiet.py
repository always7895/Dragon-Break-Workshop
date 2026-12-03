"""R3: no jump/sprint input during a busy initialization, strict native proof kept."""
import ast, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from modops_worldqa_startup import await_action_startup_quiet
class _Clock:
    def __init__(self):
        self.t = 0.0
    def sleep(self, seconds):
        self.t += seconds
class StartupQuietGateTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.guards, self.probes = _Clock(), 0, 0
    def run_gate(self, stamp=None, latency=0.05, state=True, health=False, **kwargs):
        def guard():
            self.guards += 1
        def probe():
            self.probes += 1
            self.clock.sleep(latency)
            return {"ready": state}
        return await_action_startup_quiet( read_log_stamp=lambda: stamp(self.clock.t) if callable(stamp) else stamp, probe_state=probe, valid_state=lambda r: r.get("ready") is True, guard=guard, health_check=lambda: health, clock=lambda: self.clock.t, sleep=self.clock.sleep, **kwargs)
    def test_startup_quiet_gate_outcomes(self):
        out = self.run_gate(stamp=lambda t: 1 if t < 15 else 2)
        self.assertEqual("PASS", out["status"])
        self.assertGreaterEqual(out["elapsed_s"], 25)
        self.assertGreaterEqual(out["samples"][-1]["quiet_s"], 10)
        self.assertGreaterEqual(out["samples"][-1]["consecutive_fast"], 4)
        self.assertGreaterEqual(self.guards, 4)
        self.assertEqual(("UNVERIFIED", "STARTUP_QUIET_DEADLINE"), (lambda o: (o["status"], o["reason"]))( self.run_gate(stamp=lambda t: int(t // 2), max_wait_s=16, min_settle_s=5, quiet_s=8)))
        out = self.run_gate(stamp=1, latency=1.3, max_wait_s=12, min_settle_s=3, quiet_s=3)
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertFalse(any(s["native_fast_ready"] for s in out["samples"]))
        self.setUp()
        self.assertEqual("GAME_HEALTH_FAILED", self.run_gate(stamp=1, health=True)["reason"])
        self.assertEqual(0, self.probes)
        self.assertEqual("PAPYRUS_LOG_UNAVAILABLE", self.run_gate(stamp=None)["reason"])
        class ForegroundLost(Exception):
            pass
        out = await_action_startup_quiet( read_log_stamp=lambda: 1, probe_state=lambda: {}, valid_state=bool, guard=lambda: (_ for _ in ()).throw(ForegroundLost()), health_check=lambda: False, clock=lambda: self.clock.t, sleep=self.clock.sleep)
        self.assertEqual(("UNVERIFIED", "HEALTH_OR_FOREGROUND_UNVERIFIED"), (out["status"], out["reason"]))
    def test_source_preflight_order_and_mandatory_sprinting_true(self):
        tree = ast.parse((ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8-sig"))
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run")
        names = {n.func.id: n.lineno for n in ast.walk(main) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertLess(names["await_action_startup_quiet"], names["run_action_qa"])
        action = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_action_qa")
        seen = any( isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], ast.Is) and isinstance(n.comparators[0], ast.Constant) and n.comparators[0].value is True and isinstance(n.left, ast.Call) and isinstance(n.left.func, ast.Attribute) and n.left.func.attr == "get" and n.left.args and isinstance(n.left.args[0], ast.Constant) and n.left.args[0].value == "sprinting" for n in ast.walk(action))
        self.assertTrue(seen, "native sprinting_true must still be required")
if __name__ == "__main__":
    unittest.main()
