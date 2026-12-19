"""Offline tests for the C1 quality ladder (modops_c1 driven with a fake launcher)."""
import unittest, tempfile, pathlib  # noqa: E401
import fixture  # noqa: F401
import modops_c1 as c1
KEYS = ("whiterun", "riften", "windhelm")
vistas = lambda median, status="PASS": [{"key": k, "status": status, "reason": "R", "frame_time": {"median_fps": median}} for k in KEYS]
world = lambda median, fg=True, status="PASS", wstatus="PASS": {"status": wstatus, "reason": "X", "c1": {"fg": fg, "vistas": vistas(median, status)}}

class Ladder:
    """Fake launcher: the median fps of a launch depends on the applied preset and its FG mode (on: fps, off: off_fps)."""
    def __init__(self, fps, off_fps=None):
        self.fps, self.off_fps, self.applied, self.saved = fps, off_fps or {}, [], []

    apply = lambda self, preset: self.applied.append(preset)

    def run(self):
        preset = self.applied[-1]
        on = preset["cs"]["Upscaling"]["frameGenerationMode"] == 1
        med = (self.fps if on else self.off_fps)[preset["name"]]
        return world(med, fg=on, status="PASS" if med >= 60 else "FAIL")

    def go(self, readback="PASS", ratio=1.25):
        cfg = {"presets": [{"name": n, "cs": {}} for n in ("ultra", "high", "medium")], "fg_ratio_max": ratio}
        return c1.run_ladder(cfg, run=self.run, apply=self.apply, save=lambda r: self.saved.append(dict(r)), readback=lambda: {"status": readback, "differences": []})

class LadderTests(unittest.TestCase):
    def test_ladder_pass_fail_ab_and_restore(self):
        fgm = lambda r: (r["status"], r["reason"], r["winner"]["name"], r["selected_fg"], r["fg_rollback"], r["winner"]["preset"]["cs"]["Upscaling"]["frameGenerationMode"])
        g1 = Ladder({"ultra": 40, "high": 75}, {"ultra": 40, "high": 70})  # both pass on high but FG on gains < 15%: keep FG off
        r1 = g1.go()
        self.assertEqual((["ultra", "ultra", "high", "high"], ("PASS", "C1_PASS_FG_OFF", "high", False, True, 0), None, "PASS"),
                         ([t["name"] for t in r1["presets"]], fgm(r1), g1.applied[-1], r1["readback"]["status"]))
        self.assertEqual(("PASS", "C1_PASS", "ultra", True, False, 1), fgm(Ladder({"ultra": 100}, {"ultra": 70}).go()))  # FG on gains 43%
        self.assertEqual(("ultra", True), (lambda r: (r["winner"]["name"], r["selected_fg"]))(Ladder({"ultra": 90}, {"ultra": 50}).go()))  # only FG on passes
        r_fg = Ladder({"ultra": 60}, {"ultra": 90}).go()  # FG frame time above the ratio: keep the verified FG-off trial and the A/B evidence
        self.assertEqual((("PASS", "C1_PASS_FG_OFF", "ultra", False, True, 0), "FAIL", 90), (fgm(r_fg), r_fg["fg_ab"]["status"], r_fg["vistas"]["riften"]["median_fps"]))
        on, off = {"fg": True, "vistas": vistas(80)}, {"fg": False, "vistas": vistas(100)}
        self.assertEqual(("PASS", "FAIL", "UNVERIFIED", "UNVERIFIED", "UNVERIFIED"),
                         (c1.fg_ab(on, off, 1.25)["status"], c1.fg_ab(on, {"fg": False, "vistas": vistas(101)}, 1.25)["status"],
                          c1.fg_ab({"fg": False, "vistas": vistas(80)}, off, 1.25)["status"],
                          c1.fg_ab(on, {"fg": None, "vistas": vistas(100)}, 1.25)["status"],
                          c1.fg_ab(on, {"fg": False, "vistas": vistas(100)[:2]}, 1.25)["status"]))
        r_none = (g_none := Ladder({"ultra": 20, "high": 30, "medium": 40}, {"ultra": 20, "high": 30, "medium": 40})).go()
        self.assertEqual((3, "FAIL", "NO_PRESET_PASSED", None, None, None),
                         (len(r_none["presets"]) // 2, r_none["status"], r_none["reason"], r_none["winner"], g_none.saved[0]["winner"], g_none.applied[-1]))
        self.assertEqual(("FAIL", "READBACK_FAIL"), ((r := Ladder({"ultra": 70}, {"ultra": 80}).go(readback="FAIL"))["status"], r["reason"]))
        g_err = Ladder({"ultra": 70}, {"ultra": 70})
        g_err.run = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            g_err.go()
        self.assertTrue(g_err.applied[-1] is None and g_err.saved[0]["winner"] is None)

    def test_trial_gate_stage_and_config(self):
        t = c1._trial("p", "as-is", {"name": "p"}, lambda: {"status": "CRASH", "reason": "NEW_CRASH_LOG"}, lambda p: None, 0)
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

    def test_demote_on_perf_floor(self):
        d, cfg, applied, w = pathlib.Path(tempfile.mkdtemp()), c1.load_config(), [], {"reason": "PERF_P1_LOW_FPS_BELOW_30", "perf": {"frame_time": {"p1_low_fps": 23.2}}}
        ladder = Ladder({"ultra": 75}, {"ultra": 70})  # FG off selected, FG on verified too
        c1.write_json(d / "modops-c1.json", c1.run_ladder(cfg, run=ladder.run, apply=ladder.apply, save=lambda r: None, readback=lambda: {"status": "PASS"}))
        got = [(f["to"], f["fg"]) for f in (c1.demote(d, w, applied.append, cfg) for _ in range(2))] + [c1.demote(d, dict(w, reason="PERF_HITCH_ABOVE_100MS"), applied.append, cfg)]
        self.assertEqual(([("ultra", 1), ("ultra-gi", 0)], None, 2, ("UNVERIFIED", {})), (got[:2], got[2], len(applied), (lambda r: (r["status"], r["vistas"]))(c1.read_json(d / "modops-c1.json"))))
