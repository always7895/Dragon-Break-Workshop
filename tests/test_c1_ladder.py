"""Offline tests for the C1 quality ladder (modops_c1 driven with a fake launcher)."""
import unittest
import fixture  # noqa: F401
import modops_c1 as c1
KEYS = ("whiterun", "riften", "windhelm")
vistas = lambda median, status="PASS": [{"key": k, "status": status, "reason": "R", "frame_time": {"median_fps": median}} for k in KEYS]
world = lambda median, fg=True, status="PASS", wstatus="PASS": {"status": wstatus, "reason": "X", "c1": {"fg": fg, "vistas": vistas(median, status)}}

class Ladder:
    """Fake launcher: the median fps of a launch depends on the applied preset (and its FG mode)."""
    def __init__(self, fps, off_fps=None):
        self.fps, self.off_fps, self.applied, self.saved = fps, off_fps or {}, [], []

    apply = lambda self, preset: self.applied.append(preset)

    def run(self):
        preset = self.applied[-1]
        if ((preset or {}).get("cs") or {}).get("Upscaling", {}).get("frameGenerationMode", 1) == 0:
            return world(self.off_fps.get(preset["name"], 90.0), fg=False)
        med = self.fps[preset["name"]]
        return world(med, status="PASS" if med >= 60 else "FAIL")

    def go(self, readback="PASS", ratio=1.25):
        cfg = {"presets": [{"name": n, "cs": {}} for n in ("ultra", "high", "medium")], "fg_ratio_max": ratio}
        return c1.run_ladder(cfg, run=self.run, apply=self.apply, save=lambda r: self.saved.append(dict(r)), readback=lambda: {"status": readback, "differences": []})

class LadderTests(unittest.TestCase):
    def test_ladder_pass_fail_ab_and_restore(self):
        g1 = Ladder({"ultra": 40, "high": 75, "medium": 100}, {"high": 80})
        r1 = g1.go()
        self.assertEqual((["ultra", "high", "high"], "high", "PASS", "C1_PASS", None, "high", "PASS"),
                         ([t["name"] for t in r1["presets"]], r1["winner"]["name"], r1["status"], r1["reason"], g1.applied[-1], g1.saved[0]["winner"]["name"], r1["readback"]["status"]))
        g_fg = Ladder({"ultra": 60}, {"ultra": 90})
        r_fg = g_fg.go()  # FG frame time above the ratio: roll back to the verified FG-off trial, keep the A/B evidence
        self.assertEqual(("PASS", "C1_PASS_FG_OFF", "ultra", True, False, "FAIL", 0, 90), (r_fg["status"], r_fg["reason"], r_fg["winner"]["name"], r_fg["fg_rollback"], r_fg["selected_fg"],
                         r_fg["fg_ab"]["status"], g_fg.saved[0]["winner"]["preset"]["cs"]["Upscaling"]["frameGenerationMode"], r_fg["vistas"]["riften"]["median_fps"]))
        g_off, run0 = (g := Ladder({"ultra": 60}, {"ultra": 90})), g.run
        g_off.run = lambda: dict(r, status="CRASH", reason="NEW_CRASH_LOG") if (r := run0())["c1"]["fg"] is False else r
        self.assertEqual(("FAIL", "FG_AB_FAIL", False, True), (lambda r: (r["status"], r["reason"], r["fg_rollback"], r["selected_fg"]))(g_off.go()))  # the FG-off trial crashed: no rollback
        on, off = {"fg": True, "vistas": vistas(80)}, {"fg": False, "vistas": vistas(100)}
        self.assertEqual(("PASS", "FAIL", "UNVERIFIED", "UNVERIFIED", "UNVERIFIED"),
                         (c1.fg_ab(on, off, 1.25)["status"], c1.fg_ab(on, {"fg": False, "vistas": vistas(101)}, 1.25)["status"],
                          c1.fg_ab({"fg": False, "vistas": vistas(80)}, off, 1.25)["status"],
                          c1.fg_ab(on, {"fg": None, "vistas": vistas(100)}, 1.25)["status"],
                          c1.fg_ab(on, {"fg": False, "vistas": vistas(100)[:2]}, 1.25)["status"]))
        g_pol = Ladder({"fgoff": 70}); r_pol = c1.run_ladder({"presets": [{"name": "fgoff", "cs": {"Upscaling": {"frameGenerationMode": 0}}}], "fg_ratio_max": 1.25}, run=g_pol.run, apply=g_pol.apply, save=lambda r: None, readback=lambda: {"status": "PASS"})
        self.assertEqual((1, "C1_PASS", None), (len(r_pol["presets"]), r_pol["reason"], r_pol["fg_ab"]))  # FG-off preset: no FG A/B trials
        g_none = Ladder({"ultra": 20, "high": 30, "medium": 40})
        r_none = g_none.go()
        self.assertEqual((3, "FAIL", "NO_PRESET_PASSED", None, None, None),
                         (len(r_none["presets"]), r_none["status"], r_none["reason"], r_none["winner"], g_none.saved[0]["winner"], g_none.applied[-1]))
        self.assertEqual(("FAIL", "READBACK_FAIL"), (Ladder({"ultra": 70}, {"ultra": 80}).go(readback="FAIL")["status"], Ladder({"ultra": 70}, {"ultra": 80}).go(readback="FAIL")["reason"]))
        g_err = Ladder({"ultra": 70})
        g_err.run = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            g_err.go()
        self.assertTrue(g_err.applied[-1] is None and g_err.saved[0]["winner"] is None)

    def test_trial_gate_stage_and_config(self):
        t = c1._trial("p", "as-is", {"name": "p"}, lambda: {"status": "CRASH", "reason": "NEW_CRASH_LOG"}, lambda p: None)
        self.assertEqual(("CRASH", "NEW_CRASH_LOG"), (t["status"], t["reason"]))
        rows_f = vistas(70)
        rows_f[1] = {"key": "riften", "status": "FAIL", "reason": "PERF_VISTA_MEDIAN_FPS_BELOW_30"}
        self.assertEqual(("PASS", "UNVERIFIED", ("FAIL", "PERF_VISTA_MEDIAN_FPS_BELOW_30")),
                         (c1.gate({"vistas": vistas(70)})[0], c1.gate({"vistas": vistas(70)[:2]})[0], c1.gate({"vistas": rows_f})))
        specs, log = [{"key": k} for k in KEYS], []
        rows_s = c1.run_stage(specs, hop=lambda s: (log.append("hop " + s["key"]), ({"status": "FAIL" if s["key"] == "riften" else "PASS", "reason": "ARRIVAL_TIMEOUT"}, False))[1],
                              warmup_s=20, fg=True, wait=lambda s: log.append(f"wait {s}") or False, vista=lambda: {"status": "PASS", "reason": "OK"})
        self.assertEqual((["hop whiterun", "wait 20", "hop riften"], ["PASS", "FAIL"], "HOP_ARRIVAL_TIMEOUT"), (log, [r["status"] for r in rows_s], rows_s[1]["reason"]))
        self.assertIsNone(c1.run_stage(specs, hop=lambda s: ({}, True), warmup_s=1, wait=None, vista=None, fg=True))
        cfg = c1.load_config()
        self.assertTrue(len(cfg["specs"]) == 3 and all(s["kind"] == "exterior" for s in cfg["specs"]))
