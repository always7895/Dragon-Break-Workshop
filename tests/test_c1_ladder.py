"""Offline tests for the C1 quality ladder (modops_c1 driven with a fake launcher)."""
import unittest

import fixture  # noqa: F401 - puts tools/ on sys.path
import modops_c1 as c1

KEYS = ("whiterun", "riften", "windhelm")


def vistas(median, status="PASS"):
    return [{"key": k, "status": status, "reason": "R", "frame_time": {"median_fps": median}} for k in KEYS]


def world(median, fg=True, status="PASS", wstatus="PASS"):
    return {"status": wstatus, "reason": "X", "c1": {"fg": fg, "vistas": vistas(median, status)}}


class Ladder:
    """Fake launcher: the median fps of a launch depends on the applied preset (and its FG mode)."""

    def __init__(self, fps, off_fps=None):
        self.fps, self.off_fps = fps, off_fps or {}
        self.applied, self.saved = [], []

    def apply(self, preset):
        self.applied.append(preset)

    def run(self):
        preset = self.applied[-1]
        mode = ((preset or {}).get("cs") or {}).get("Upscaling", {}).get("frameGenerationMode", 1)
        name = preset["name"]
        if mode == 0:
            return world(self.off_fps.get(name, 90.0), fg=False)
        median = self.fps[name]
        return world(median, status="PASS" if median >= 60 else "FAIL")

    def go(self, readback="PASS", ratio=1.25):
        cfg = {"presets": [{"name": n, "cs": {}} for n in ("ultra", "high", "medium")], "fg_ratio_max": ratio}
        return c1.run_ladder(cfg, run=self.run, apply=self.apply, save=lambda r: self.saved.append(dict(r)),
                             readback=lambda: {"status": readback, "differences": []})


class LadderTests(unittest.TestCase):
    def test_first_passing_preset_wins_and_is_kept(self):
        game = Ladder({"ultra": 40, "high": 75, "medium": 100}, {"high": 80})
        report = game.go()
        self.assertEqual(["ultra", "high", "high"], [t["name"] for t in report["presets"]])  # medium never launched
        self.assertEqual("high", report["winner"]["name"])
        self.assertEqual(("PASS", "C1_PASS"), (report["status"], report["reason"]))
        self.assertIsNone(game.applied[-1])                       # settles on the winner via tune's receipt
        self.assertEqual("high", game.saved[0]["winner"]["name"])  # receipt written before that final apply
        self.assertEqual("PASS", report["readback"]["status"])

    def test_fg_ab_fails_above_ratio(self):
        report = Ladder({"ultra": 60}, {"ultra": 90}).go()         # 90 / 60 = 1.5 > 1.25
        self.assertEqual(("FAIL", "FG_AB_FAIL"), (report["status"], report["reason"]))
        self.assertEqual("ultra", report["winner"]["name"])        # the winner stays applied

    def test_fg_ab_boundary_and_unproven_state(self):
        on, off = {"fg": True, "vistas": vistas(80)}, {"fg": False, "vistas": vistas(100)}
        self.assertEqual("PASS", c1.fg_ab(on, off, 1.25)["status"])        # exactly 1.25
        self.assertEqual("FAIL", c1.fg_ab(on, {"fg": False, "vistas": vistas(101)}, 1.25)["status"])
        self.assertEqual("UNVERIFIED", c1.fg_ab({"fg": False, "vistas": vistas(80)}, off, 1.25)["status"])
        self.assertEqual("UNVERIFIED", c1.fg_ab(on, {"fg": None, "vistas": vistas(100)}, 1.25)["status"])
        self.assertEqual("UNVERIFIED", c1.fg_ab(on, {"fg": False, "vistas": vistas(100)[:2]}, 1.25)["status"])

    def test_no_preset_passes_restores_baseline(self):
        game = Ladder({"ultra": 20, "high": 30, "medium": 40})
        report = game.go()
        self.assertEqual(3, len(report["presets"]))
        self.assertEqual(("FAIL", "NO_PRESET_PASSED", None), (report["status"], report["reason"], report["winner"]))
        self.assertIsNone(game.saved[0]["winner"])
        self.assertIsNone(game.applied[-1])

    def test_readback_failure_fails_the_ladder(self):
        report = Ladder({"ultra": 70}, {"ultra": 80}).go(readback="FAIL")
        self.assertEqual(("FAIL", "READBACK_FAIL"), (report["status"], report["reason"]))

    def test_launch_error_still_restores(self):
        game = Ladder({"ultra": 70})
        game.run = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            game.go()
        self.assertIsNone(game.applied[-1])
        self.assertIsNone(game.saved[0]["winner"])

    def test_crashed_world_is_not_a_pass(self):
        trial = c1._trial("p", "as-is", {"name": "p"}, lambda: {"status": "CRASH", "reason": "NEW_CRASH_LOG"},
                          lambda p: None)
        self.assertEqual(("CRASH", "NEW_CRASH_LOG"), (trial["status"], trial["reason"]))

    def test_gate_needs_three_passing_vistas(self):
        self.assertEqual("PASS", c1.gate({"vistas": vistas(70)})[0])
        self.assertEqual("UNVERIFIED", c1.gate({"vistas": vistas(70)[:2]})[0])
        rows = vistas(70)
        rows[1] = {"key": "riften", "status": "FAIL", "reason": "PERF_VISTA_MEDIAN_FPS_BELOW_60"}
        self.assertEqual(("FAIL", "PERF_VISTA_MEDIAN_FPS_BELOW_60"), c1.gate({"vistas": rows}))

    def test_stage_warms_up_samples_each_vista_and_stops_at_a_failed_hop(self):
        specs = [{"key": k} for k in KEYS]
        log = []

        def hop(spec):
            log.append("hop " + spec["key"])
            return ({"status": "FAIL" if spec["key"] == "riften" else "PASS", "reason": "ARRIVAL_TIMEOUT"}, False)
        rows = c1.run_stage(specs, hop=hop, warmup_s=20, fg=True,
                            wait=lambda s: log.append(f"wait {s}") or False,
                            vista=lambda: {"status": "PASS", "reason": "OK"})
        self.assertEqual(["hop whiterun", "wait 20", "hop riften"], log)
        self.assertEqual(["PASS", "FAIL"], [r["status"] for r in rows])
        self.assertEqual("HOP_ARRIVAL_TIMEOUT", rows[1]["reason"])
        self.assertIsNone(c1.run_stage(specs, hop=lambda s: ({}, True), warmup_s=1, wait=None, vista=None, fg=True))

    def test_config_loads_three_exterior_vistas(self):
        cfg = c1.load_config()
        self.assertEqual(3, len(cfg["specs"]))
        self.assertTrue(all(s["kind"] == "exterior" for s in cfg["specs"]))


if __name__ == "__main__":
    unittest.main()
