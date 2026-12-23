"""Offline tests for the Whiterun and dungeon in-world visits (modops_visits and the guarded console send)."""
import json, unittest
from pathlib import Path
from unittest import mock
import fixture  # noqa: F401
import modops_visits as mv, modops_worldqa as wq, test_save_load_check as _slc

WHITERUN, DUNGEON = mv.VISITS
SENT = {"status": "SENT", "reason": "COMMAND_SUBMITTED", "keys": 20}

def loaded(cell_id, *, exterior, worldspace_id=None, name="", t=None):
    cell = {"formId": f"{cell_id:08X}", "name": name, "isExterior": exterior, "isInterior": not exterior}
    if exterior:
        cell.update(worldspaceFormId=f"{worldspace_id:08X}", worldspace="Whiterun" if worldspace_id == 0x1A26F else "Tamriel")
    obs = mv.observe({"loaded": True, "cell": cell, "position": {"x": 1.0, "y": 2.0, "z": 3.0}})
    return obs if t is None else dict(obs, t=t)

RIVERWOOD = loaded(0x0000A6C1, exterior=True, worldspace_id=0x3C)
in_whiterun = lambda t: loaded(0x1A27F, exterior=True, worldspace_id=0x1A26F, t=t)
in_dungeon = lambda t: loaded(0x371DE, exterior=False, name="Bleak Falls Barrow", t=t)
loading = lambda t: dict(mv.observe({"loaded": False, "reason": "loading"}), t=t)

class Evaluate(unittest.TestCase):
    series = lambda self, make: [loading(1.0), loading(2.0)] + [make(float(t)) for t in range(3, 13)]

    def test_evaluate_visit_cases(self):
        self.assertEqual((("coc whiterunorigin", "coc bleakfallsbarrow01"), (0x1A27F, 0x371DE)), (mv.VISIT_COMMANDS, (WHITERUN["form_id"], DUNGEON["form_id"])))
        rec = mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(in_whiterun), alive=True, console=SENT, when="T")
        self.assertEqual(("PASS", "ARRIVED_STABLE", None, "0001A27F", "T", True), (rec["status"], rec["reason"], rec["crash_log"], rec["cell"]["cell_form_id"], rec["time"], rec["stable_s"] >= mv.STABLE_S))
        d_rec = mv.evaluate_visit(DUNGEON, RIVERWOOD, self.series(in_dungeon), alive=True, when="W")
        self.assertEqual(("PASS", "Bleak Falls Barrow", False, True), (d_rec["status"], d_rec["cell"]["cell_name"], d_rec["cell"]["exterior"], {"status", "reason", "cell", "time", "crash_log", "command", "editor_id", "expected_form_id"} <= set(d_rec)))
        wrong_d = mv.evaluate_visit(DUNGEON, RIVERWOOD, self.series(lambda t: loaded(0x371DF, exterior=False, t=t)), alive=True)
        self.assertEqual(("FAIL", "WRONG_CELL", "WRONG_CELL"), (wrong_d["status"], wrong_d["reason"], mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(lambda t: loaded(0x1A27F, exterior=True, worldspace_id=0x3C, t=t)), alive=True)["reason"]))
        c_rec = mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(in_whiterun), alive=True, crash="C:/x/crash-1.log")
        self.assertEqual(("FAIL", "NEW_CRASH_LOG", "C:/x/crash-1.log"), (c_rec["status"], c_rec["reason"], c_rec["crash_log"]))
        for reason, args in (("PROCESS_EXIT", (RIVERWOOD, self.series(in_whiterun), False)), ("LOADING_NOT_FINISHED", (RIVERWOOD, [loading(float(t)) for t in range(5)], True)),
                             ("NO_SAMPLES", (RIVERWOOD, [], True)), ("WINDOW_TOO_SHORT", (RIVERWOOD, [loading(1.0), in_whiterun(2.0), in_whiterun(5.0)], True)),
                             ("ALREADY_AT_TARGET", (in_whiterun(0.0), self.series(in_whiterun), True)),
                             ("LEFT_CELL", (RIVERWOOD, [in_whiterun(float(t)) for t in range(1, 6)] + [dict(RIVERWOOD, t=float(t)) for t in range(6, 10)], True)),
                             ("UNRESPONSIVE", (RIVERWOOD, [in_whiterun(float(t)) for t in range(1, 6)] + [loading(float(t)) for t in range(6, 12)], True))):
            self.assertEqual(reason, mv.evaluate_visit(WHITERUN, args[0], args[1], alive=args[2])["reason"])
        stray = [in_whiterun(float(t)) for t in range(1, 6)] + [dict(RIVERWOOD, t=6.0)] + [in_whiterun(float(t)) for t in range(7, 12)]
        self.assertEqual("PASS", mv.evaluate_visit(WHITERUN, RIVERWOOD, stray, alive=True)["status"])

class Driver(unittest.TestCase):
    CELLS = {
        "riverwood": {"loaded": True, "cell": {"formId": "0000A6C1", "name": "", "isExterior": True, "isInterior": False, "worldspaceFormId": "0000003C", "worldspace": "Tamriel"}},
        "loading": {"loaded": False, "reason": "loading"},
        "whiterun": {"loaded": True, "cell": {"formId": "0001A27F", "name": "", "isExterior": True, "isInterior": False, "worldspaceFormId": "0001A26F", "worldspace": "Whiterun"}},
        "dungeon": {"loaded": True, "cell": {"formId": "000371DE", "name": "Bleak Falls Barrow", "isExterior": False, "isInterior": True}},
    }

    def make(self, script):
        clock, steps, last = {"t": 0.0}, list(script), {"kind": "riverwood"}
        sample = lambda: (last.__setitem__("kind", steps.pop(0)) if steps else None, self.CELLS[last["kind"]])[-1]
        tick = lambda seconds: (clock.__setitem__("t", clock["t"] + seconds), False)[-1]
        return clock, sample, tick

    def test_driver_flows_and_failures(self):
        clock, sample, tick = self.make(["riverwood", "loading", "whiterun"] + ["whiterun"] * 9 + ["loading", "dungeon"] + ["dungeon"] * 12)
        sent = []
        visits, failure, aborted = mv.run_visits(send_for=lambda c, b: sent.append(c) or dict(SENT), sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: None, clock=lambda: clock["t"], when="NOW")
        self.assertEqual((None, False, ["coc whiterunorigin", "coc bleakfallsbarrow01"], ["PASS", "PASS"]), (failure, aborted, sent, [visits["whiterun"]["status"], visits["dungeon"]["status"]]))
        on_disk = json.loads(json.dumps(visits))
        self.assertEqual(visits, on_disk)
        self.assertTrue(all(on_disk[k]["status"] == "PASS" and on_disk[k]["crash_log"] is None and on_disk[k]["time"] and on_disk[k]["cell"]["cell_form_id"] for k in ("whiterun", "dungeon")))
        clock, sample, tick = self.make(["riverwood"] + ["loading"] * 200)
        visits, failure, _ = mv.run_visits(send_for=lambda c, b: dict(SENT), sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: None, clock=lambda: clock["t"], arrival_timeout=5.0)
        self.assertEqual((("whiterun", "LOADING_NOT_FINISHED"), "NOT_RUN", "VISIT_WHITERUN_LOADING_NOT_FINISHED"), (failure, visits["dungeon"]["status"], mv.failure_reason(failure)))
        clock, sample, tick = self.make(["riverwood"])
        self.assertEqual(("FAIL", "CONSOLE_CONSOLE_NOT_OPEN"), (lambda r: (r["status"], r["reason"]))(mv.run_visit(WHITERUN, send=lambda b: {"status": "REFUSED", "reason": "CONSOLE_NOT_OPEN"}, sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: None, clock=lambda: clock["t"])[0]))
        rec, aborted = mv.run_visit(WHITERUN, send=lambda b: self.fail("no send"), sample=lambda: {"loaded": False, "reason": "menu open"}, tick=lambda s: False, alive=lambda: True, crash_probe=lambda: None, clock=lambda: 0.0)
        self.assertEqual(("FAIL", "PRE_STATE_UNVERIFIED", False), (rec["status"], rec["reason"], aborted))
        clock, sample, tick = self.make(["riverwood", "loading"])
        crashes = iter([None, None, None] + ["C:/crash/crash-9.log"] * 10)
        rec, _ = mv.run_visit(WHITERUN, send=lambda b: dict(SENT), sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: next(crashes), clock=lambda: clock["t"])
        self.assertEqual(("FAIL", "NEW_CRASH_LOG", "C:/crash/crash-9.log"), (rec["status"], rec["reason"], rec["crash_log"]))
        clock, sample, _ = self.make(["riverwood"])
        rec, aborted = mv.run_visit(WHITERUN, send=lambda b: dict(SENT), sample=sample, tick=lambda s: True, alive=lambda: True, crash_probe=lambda: None, clock=lambda: clock["t"])
        self.assertEqual((True, "FAIL"), (aborted, rec["status"]))

class GuardedConsole(unittest.TestCase):
    setUp, capture, closed_world_reference = _slc.SaveLoadOffline.setUp, _slc.SaveLoadOffline.capture, _slc.SaveLoadOffline.closed_world_reference

    def send(self, command, **kw):
        kw.setdefault("visit_world_closed", {"verified": True, "source": "skylink_loaded_world"})
        return wq.send_guarded_console_command(self.sender, command, capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic, sleep=self.clock.sleep, **kw)

    def test_console_commands_allowlist_and_world_proof(self):
        for cmd in mv.VISIT_COMMANDS:
            self.assertTrue(all(("Space" if ch == " " else ch.upper()) in wq.SCAN for ch in cmd))
            self.sender.commands.clear()
            out = self.send(cmd)
            self.assertEqual(("SENT", [cmd], "load_auto_close_verify_after_world", "SKYLINK_LOADED_WORLD"), (out["status"], self.sender.commands, out["close_strategy"], out["before_world_proof"]["reason"]))
            self.sender.in_console = False
        self.assertEqual("Enter", self.sender.keys[-1])
        self.sender.sent = 0
        for call, pat in ((lambda: self.send(mv.VISIT_COMMANDS[0], visit_world_closed=None, closed_world_reference=self.closed_world_reference()), "fixed QA save/load commands"),
                          (lambda: self.send("coc riverwood"), "fixed QA save/load commands"), (lambda: self.send("coc bleak_falls"), "modifier-required")):
            with self.assertRaisesRegex(ValueError, pat):
                call()
        out = self.send(mv.VISIT_COMMANDS[0], visit_world_closed={"verified": False, "source": "x"})
        self.assertEqual(("REFUSED", 0), (out["status"], self.sender.sent))

class Stage(unittest.TestCase):
    PASSING = ["riverwood", "loading", "whiterun"] + ["whiterun"] * 9 + ["loading", "dungeon"] + ["dungeon"] * 12

    def reset_stage(self):
        self.res, self.evidence, self.finished, self.labels, self.t = {"status": "PASS", "reason": "ALIVE", "evidence": {}}, {}, [], [], {"now": 0.0}

    setUp = reset_stage

    def finish(self, reason, status=None, **extra):
        self.res.update(status=status or ("CRASH" if reason in wq.CRASH_REASONS else "UNVERIFIED"), reason=reason, **extra)
        self.finished.append(reason)
        return True

    def sample_fn(self, script):
        steps, last = list(script), {"k": "riverwood"}
        return lambda: (last.__setitem__("k", steps.pop(0)) if steps else None, Driver.CELLS[last["k"]])[-1]

    def run_stage(self, sample, *, sky_ok=True, crash=None, alive=True, recover=None, sender_status="SENT", visit_fits=None, native_sample=None, probe_open=False, unverify=(), panel=None):
        self.reset_stage()
        calls, (before, opened, probe) = {"n": 0}, panel or (_slc.sample_frame("b"), _slc.sample_frame("o", console=True), _slc.sample_frame("retry-probe", console=probe_open))
        def fake_send(sender, command, *, capture, visit_world_closed):
            calls["n"] += 1
            capture("before")
            if command in unverify: visit_world_closed["verified"] = False
            self.sent_proof = visit_world_closed
            st = sender_status[min(calls["n"] - 1, len(sender_status) - 1)] if isinstance(sender_status, list) else sender_status
            return {"status": st, "reason": "X", "keys": 0 if st == "REFUSED_FOREGROUND" else 5, "console_reference": {"before": before["image"], "open": opened["image"]}}
        orig = wq.send_guarded_console_command
        wq.send_guarded_console_command = fake_send
        try:
            return wq.run_visits_stage(self.res, self.evidence, sky_ok=sky_ok, sender=object(), capture=lambda l: self.labels.append(l) or (probe if l.endswith("retry-probe") else _slc.sample_frame(l)),
                                       wait=lambda s: self.t.update(now=self.t["now"] + s) or False, sample=sample, alive=lambda: alive, crash_probe=lambda: crash,
                                       finish=self.finish, mark=lambda e: None, since_launch=lambda: self.t["now"], latest_crash=lambda: {"log": crash} if crash else None,
                                       recover_focus=recover, clock=lambda: self.t["now"], visit_fits=visit_fits, native_sample=native_sample)
        finally:
            wq.send_guarded_console_command = orig

    def test_native_sample_gates_budgets_and_stage_outcomes(self):
        self.assertTrue(wq.visits_due(True, False, True, True) and not any(wq.visits_due(*a) for a in ((False, False, True, True), (True, True, True, True), (True, False, False, True), (True, False, True, False))))
        src = Path(wq.__file__).read_text(encoding="utf-8")
        self.assertTrue('visits_failed = NATIVE_SESSION_BUDGET not in (res.get("reason"), *res.get("secondary_reasons", ()))' in src and "and not visits_failed" in src[src.index('and res["reason"] not in ("IN_GAME_MESSAGE_BOX"'):][:200])
        class Native:
            reply = {}
            def request(self, command, timeout=None):
                if isinstance(self.reply, Exception): raise self.reply
                return self.reply
        nat = Native()
        nat.reply = {"ready": True, "cell_form_id": 0x1A27F, "cell_exterior": True, "worldspace_form_id": 0x1A26F, "pos_x": 1.0, "pos_y": 2.0, "pos_z": 3.0}
        self.assertEqual((True, False), (mv.cell_matches(WHITERUN, mv.observe(wq.native_world_sample(nat))), mv.cell_matches(DUNGEON, mv.observe(wq.native_world_sample(nat)))))
        nat.reply = {"ready": True, "cell_form_id": 0x371DE, "cell_exterior": False, "worldspace_form_id": 0}
        self.assertTrue(mv.cell_matches(DUNGEON, mv.observe(wq.native_world_sample(nat))))
        nat.reply = dict(nat.reply, ready=False)
        self.assertFalse(wq.native_world_sample(nat)["loaded"])
        nat.reply = {"ready": True}
        self.assertEqual("NATIVE_NOT_READY", wq.native_world_sample(nat)["reason"])
        nat.reply = wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
        self.assertFalse(wq.native_world_sample(nat)["loaded"])
        self.assertFalse(self.run_stage(lambda: self.fail("SkyLink"), sky_ok=False, native_sample=self.sample_fn(self.PASSING)))
        self.assertEqual((["PASS", "PASS"], "native_loaded_world", "native_loaded_world"), ([self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")], self.sent_proof["source"], self.evidence["visits_world_source"]))
        self.assertFalse(self.run_stage(self.sample_fn(self.PASSING)))
        self.assertEqual((["PASS", "PASS"], "PASS", ["visit-whiterun-before", "visit-dungeon-before", "visit-dungeon-arrival", "visit-dungeon-arrival-2"], True), ([self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")], self.res["status"], self.labels, self.sent_proof["verified"]))
        b1 = wq.NativeSessionBudget(wq.native_step_cost_s("visit") + wq.NATIVE_TAIL_S - 1, clock=lambda: self.t["now"])
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING), visit_fits=lambda s: b1.fits("visit")))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET", [], ["NOT_RUN", "NOT_RUN"]), (self.res["status"], self.res["reason"], self.labels, [self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")]))
        spent, b2 = {"n": 0}, wq.NativeSessionBudget(wq.native_step_cost_s("visit") + wq.NATIVE_TAIL_S + 5, clock=lambda: self.t["now"])
        def fits_resend(spec):
            spent["n"] += 1
            if spent["n"] == 2: self.t["now"] += 30.0
            return b2.fits("visit")
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING), recover=lambda: True, sender_status=["REFUSED_FOREGROUND", "SENT"], visit_fits=fits_resend))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET", ["NOT_RUN", "NOT_RUN"], ["visit-whiterun-before"]), (self.res["status"], self.res["reason"], [self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")], self.labels))
        b3 = wq.NativeSessionBudget(wq.native_step_cost_s("visit") + wq.NATIVE_TAIL_S + 5, clock=lambda: self.t["now"])
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING), visit_fits=lambda s: b3.fits("visit")))
        self.assertEqual(("PASS", ("NOT_RUN", "NATIVE_SESSION_BUDGET"), "NATIVE_SESSION_BUDGET", ["visit-whiterun-before"]), (self.res["visits"]["whiterun"]["status"], (self.res["visits"]["dungeon"]["status"], self.res["visits"]["dungeon"]["reason"]), self.res["reason"], self.labels))
        b_ok = wq.NativeSessionBudget(900.0, clock=lambda: self.t["now"])
        self.assertFalse(self.run_stage(self.sample_fn(self.PASSING), visit_fits=lambda s: b_ok.fits("visit")))
        self.assertEqual(("PASS", []), (self.res["status"], b_ok.skipped))
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood"] * 121)))
        self.assertEqual(("UNVERIFIED", "VISIT_WHITERUN_WRONG_CELL", "NOT_RUN"), (self.res["status"], self.res["reason"], self.res["visits"]["dungeon"]["status"]))
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"]), crash="C:/c/crash-1.log"))
        self.assertEqual(("CRASH", "NEW_CRASH_LOG", "C:/c/crash-1.log"), (self.res["status"], self.res["reason"], self.res["visits"]["whiterun"]["crash_log"]))
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"]), alive=False))
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (self.res["status"], self.res["reason"]))
        self.assertTrue(self.run_stage(self.sample_fn([]), sky_ok=False))
        self.assertEqual(("VISIT_SKYLINK_UNAVAILABLE", ("FAIL", "NOT_RUN")), (self.res["reason"], (self.res["visits"]["whiterun"]["status"], self.res["visits"]["dungeon"]["status"])))
        self.assertTrue(self.run_stage(self.sample_fn(["loading"] * 3)))
        self.assertEqual(("VISIT_WHITERUN_PRE_STATE_UNVERIFIED", []), (self.res["reason"], self.labels))
        recovered = []
        self.assertFalse(self.run_stage(self.sample_fn(["riverwood"] + self.PASSING), recover=lambda: recovered.append(1) or True, sender_status=["REFUSED_FOREGROUND", "SENT", "SENT"]))
        self.assertEqual((1, True, 5), (len(recovered), self.res["visits"]["whiterun"]["console"] is not None, len(self.labels)))
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"]), recover=lambda: True, sender_status="REFUSED_FOREGROUND"))
        self.assertEqual((1, False), (len(self.labels), self.sent_proof["verified"]))
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood"]), recover=lambda: False, sender_status="REFUSED_FOREGROUND"))
        self.assertEqual("VISIT_WHITERUN_CONSOLE_X", self.res["reason"])

    def test_stuck_coc_resends_once_then_arrives(self):  # Run 1c: coc bleakfallsbarrow01 sat in Whiterun for 115 s
        self.assertFalse(self.run_stage(self.sample_fn(["riverwood", "loading"] + ["whiterun"] * 30 + ["loading"] + ["dungeon"] * 12)))
        dungeon = self.res["visits"]["dungeon"]
        self.assertEqual(("PASS", "PASS", ["visit-whiterun-before", "visit-dungeon-before", "visit-dungeon-retry-probe", "visit-dungeon-retry-before", "visit-dungeon-arrival", "visit-dungeon-arrival-2"], "SENT", False, False),  # the retry keeps the first try's evidence
                         (self.res["visits"]["whiterun"]["status"], dungeon["status"], self.labels, dungeon["coc_retry"]["status"], not dungeon["coc_retry"]["console_probe"]["closed"], "coc_retry" in self.res["visits"]["whiterun"]))
        self.assertGreater(dungeon["arrival_s"], 13.0)
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"] + ["whiterun"] * 200)))
        self.assertEqual(("VISIT_DUNGEON_WRONG_CELL", 1, 1, "SENT"), (self.res["reason"], self.labels.count("visit-dungeon-before"), self.labels.count("visit-dungeon-retry-before"), self.res["visits"]["dungeon"]["coc_retry"]["status"]))
        self.assertFalse(self.run_stage(self.sample_fn(self.PASSING)))
        self.assertEqual((4, False), (len(self.labels), any("coc_retry" in v for v in self.res["visits"].values())))

    def test_arrival_lighting_gates_only_pitch_black(self):
        shot = lambda luma, *warn: {"path": f"{luma}.png", "image": {"mean_luma": luma, "visual_fidelity": {"warnings": list(warn)}}}
        blank = {"error": "SCREENSHOT_BLANK"}
        for frames, want in (([shot(2.9), shot(1.0)], ("FAIL", "PITCH_BLACK")), ([blank, blank], ("FAIL", "PITCH_BLACK")), ([shot(3.0)], ("PASS", "LIGHTING_OK")), ([shot(1.0), shot(9.0)], ("PASS", "LIGHTING_OK")),
                             ([shot(240.0)], ("UNVERIFIED", "HDR_CAPTURE_UNVERIFIED")), ([shot(120.0, "SKY_WHITE_CLIPPED")], ("UNVERIFIED", "HDR_CAPTURE_UNVERIFIED")), ([None, {"error": "capture timed out"}], ("UNVERIFIED", "ARRIVAL_LUMA_MISSING"))):
            with self.subTest(want=want, frames=frames): self.assertEqual(want, tuple(mv.lighting_report(frames)[k] for k in ("status", "reason")))
        real = _slc.sample_frame
        for luma, want in ((1.0, (True, "VISIT_DUNGEON_PITCH_BLACK", "FAIL")), (250.0, (False, "ALIVE", "PASS"))):
            with mock.patch.object(_slc, "sample_frame", side_effect=lambda l, **kw: shot(luma) if "arrival" in l else real(l, **kw)): stopped = self.run_stage(self.sample_fn(self.PASSING))
            self.assertEqual(want, (bool(stopped), self.res["reason"], self.res["visits"]["dungeon"]["status"]))
            self.assertEqual("LIGHTING_OK", self.res["visits"]["whiterun"]["lighting"]["reason"])

    def test_console_captures_stay_fresh(self):  # the kept Whiterun frame must not replace later console captures
        got = []
        def send(sender, command, *, capture, visit_world_closed):
            got.append([capture(l)["path"] for l in ("before", "open")])
            return {"status": "SENT", "reason": "X", "keys": 5}
        with mock.patch.object(wq, "send_guarded_console_command", side_effect=send):
            self.reset_stage()
            wq.run_visits_stage(self.res, self.evidence, sky_ok=True, sender=object(), capture=lambda l: {"path": l}, wait=lambda s: self.t.update(now=self.t["now"] + s) or False, sample=self.sample_fn(self.PASSING), alive=lambda: True,
                                crash_probe=lambda: None, finish=self.finish, mark=lambda e: None, since_launch=lambda: 0.0, latest_crash=lambda: None, clock=lambda: self.t["now"])
        self.assertEqual([["visit-whiterun-before", "visit-whiterun-open"], ["visit-dungeon-before", "visit-dungeon-open"]], got)
        self.assertEqual(["visit-dungeon-before"], self.res["visits"]["whiterun"]["lighting"]["screenshots"])

    def test_retry_never_toggles_a_console_left_open(self):  # Neon P1-1: the retry's Grave closed the open console and the command went into the live world
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"] + ["whiterun"] * 200), probe_open=True))
        retry = self.res["visits"]["dungeon"]["coc_retry"]
        self.assertEqual(("REFUSED", "CONSOLE_LEFT_OPEN", 0, True, ["visit-whiterun-before", "visit-dungeon-before", "visit-dungeon-retry-probe"]), (retry["status"], retry["reason"], retry["keys"], not retry["console_probe"]["closed"], self.labels))
        f, loaded = _slc.sample_frame, {"verified": True, "source": "skylink_loaded_world", "reason": "SKYLINK_LOADED_WORLD"}
        night = lambda l, c: f(l, console=c, night=True, gray_panel=True)
        proofs = [wq._console_open_proof(a, b, b, loaded) for a, b in ((f("b", console=True), f("a")), (night("b", False), night("o", True)), (f("b"), f("o", console=True)))]
        self.assertEqual([("brightening", "CONSOLE_STATE_UNCERTAIN"), ("brightening", "OPEN_PROOF"), ("darkening", "OPEN_PROOF")], [(p["direction"], p["reason"]) for p in proofs])
        shadow, menu = _slc._mod_grid(f("s"), lambda i, v: v - 10.0), {"verified": True, "source": "unobscured_main_menu"}  # a passing shadow darkens the world with no panel drawn
        self.assertEqual([("darkening", "CONSOLE_STATE_UNCERTAIN"), ("darkening", "OPEN_PROOF")], [(p["direction"], p["reason"]) for p in (wq._console_open_proof(f("b"), shadow, shadow, w) for w in (loaded, menu))])
        mic = {"path": "fake/m.png", "image": {"mean_luma": 36.0, "spread_luma": 18.0, "grid_size": [16, 9], "grid": [55.0] * 64 + [52.0] * 16 + [30.0] * 16 + [10.0] * 16 + [13.7] * 16 + [11.5] * 16}}  # sunlit translucent console with bottom text variance > 2.5
        self.assertEqual(("darkening", "OPEN_PROOF", False), (lambda q: (q["direction"], q["reason"], wq._postload_console_panel_proof(mic)["panel_detected"]))(wq._console_open_proof(f("b"), mic, mic, loaded)))

    def test_mixed_shift_without_panel_is_not_open_proof(self):  # R3 P3: a checkerboard shift nets to "mixed" yet exceeds the threshold
        f, loaded = _slc.sample_frame, {"verified": True, "source": "skylink_loaded_world", "reason": "SKYLINK_LOADED_WORLD"}
        mixed = _slc._mod_grid(f("m"), lambda i, v: v + 10.0 if i % 2 else v - 10.0)
        p = wq._console_open_proof(f("b"), mixed, mixed, loaded)
        self.assertEqual(("mixed", "CONSOLE_STATE_UNCERTAIN", True), (p["direction"], p["reason"], p["grid_delta"] > p["threshold"]))
        self.assertEqual(("mixed", "CONSOLE_NOT_OPEN"), (lambda q: (q["direction"], q["reason"]))(wq._console_open_proof(f("b"), f("c"), f("c"), loaded)))

    def test_retry_refuses_a_drifting_or_shadowed_console(self):  # Neon R2 P1-1: the negated open probe retried into a night console whose text drifted
        mk = lambda v: {"path": "fake/p.png", "image": {"mean_luma": round((1600.0 + 64 * v) / 144, 2), "spread_luma": 10.0, "grid_size": [16, 9], "grid": [20.0] * 80 + [float(v)] * 64}}
        for b, o, p in ((15, 28, 36), (100, 40, 5), (100, 40, 160)):  # night gray panel with text drift, daytime shadow, bright menu
            self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"] + ["whiterun"] * 200), panel=(mk(b), mk(o), mk(p))))
            retry = self.res["visits"]["dungeon"]["coc_retry"]
            self.assertEqual(("REFUSED", "CONSOLE_LEFT_OPEN", 0, False, False), (retry["status"], retry["reason"], retry["keys"], retry["console_probe"]["closed"], "visit-dungeon-retry-before" in self.labels), (b, o, p))
        self.assertFalse(wq._console_panel_state(mk(15)["image"], mk(28)["image"], mk(36), want_open=True)["open"])  # the old negation read this as closed

    def test_retry_state_is_per_visit_and_follows_the_focus_resend(self):
        # a stale whiterun row must not fire "coc whiterunorigin" while the dungeon visit runs
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING[:12] + ["whiterun"] + ["riverwood"] * 100), unverify=(DUNGEON["command"],)))
        self.assertEqual((["visit-whiterun-before", "visit-dungeon-before"], False), (self.labels, any("coc_retry" in v for v in self.res["visits"].values())))
        # the focus resend starts from the fresh cell, so a stuck coc there is retried
        self.assertFalse(self.run_stage(self.sample_fn(["riverwood", "dungeon"] + ["dungeon"] * 14 + ["loading"] + ["whiterun"] * 8 + ["loading"] + ["dungeon"] * 8), recover=lambda: True, sender_status=["REFUSED_FOREGROUND", "SENT"]))
        self.assertEqual(("PASS", "SENT", True), (self.res["visits"]["whiterun"]["status"], self.res["visits"]["whiterun"]["coc_retry"]["status"], "visit-whiterun-retry-before" in self.labels))
