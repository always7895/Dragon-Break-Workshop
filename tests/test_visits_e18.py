"""Offline tests for the Whiterun and dungeon in-world visits (modops_visits and the guarded console send)."""
import json
import tempfile
import unittest
from pathlib import Path

import fixture  # noqa: F401 - puts tools/ on sys.path
import modops_visits as mv
import modops_worldqa as wq
import test_save_load_check as _slc

WHITERUN, DUNGEON = mv.VISITS


def loaded(cell_id, *, exterior, worldspace_id=None, name="", t=None):
    cell = {"formId": f"{cell_id:08X}", "name": name, "isExterior": exterior, "isInterior": not exterior}
    if exterior:
        cell.update(worldspaceFormId=f"{worldspace_id:08X}",
                    worldspace="Whiterun" if worldspace_id == 0x1A26F else "Tamriel")
    obs = mv.observe({"loaded": True, "cell": cell, "position": {"x": 1.0, "y": 2.0, "z": 3.0}})
    if t is not None:
        obs["t"] = t
    return obs


RIVERWOOD = loaded(0x0000A6C1, exterior=True, worldspace_id=0x3C)


def in_whiterun(t):
    return loaded(0x1A27F, exterior=True, worldspace_id=0x1A26F, t=t)


def in_dungeon(t):
    return loaded(0x371DE, exterior=False, name="Bleak Falls Barrow", t=t)


def loading(t):
    return dict(mv.observe({"loaded": False, "reason": "loading"}), t=t)


def at(obs, t):
    return dict(obs, t=t)


SENT = {"status": "SENT", "reason": "COMMAND_SUBMITTED", "keys": 20}


class Evaluate(unittest.TestCase):
    def series(self, make):
        return [loading(1.0), loading(2.0)] + [make(float(t)) for t in range(3, 13)]

    def test_form_ids_and_commands_are_pinned(self):
        self.assertEqual(("coc whiterunorigin", "coc bleakfallsbarrow01"), mv.VISIT_COMMANDS)
        self.assertEqual((0x1A27F, 0x371DE), (WHITERUN["form_id"], DUNGEON["form_id"]))

    def test_whiterun_pass(self):
        rec = mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(in_whiterun), alive=True, console=SENT, when="T")
        self.assertEqual(("PASS", "ARRIVED_STABLE"), (rec["status"], rec["reason"]))
        self.assertIsNone(rec["crash_log"])
        self.assertEqual("0001A27F", rec["cell"]["cell_form_id"])
        self.assertEqual("T", rec["time"])
        self.assertGreaterEqual(rec["stable_s"], mv.STABLE_S)

    def test_dungeon_pass_and_wrong_interior_fails(self):
        self.assertEqual("PASS", mv.evaluate_visit(DUNGEON, RIVERWOOD, self.series(in_dungeon), alive=True)["status"])

        def other(t):
            return loaded(0x371DF, exterior=False, t=t)
        rec = mv.evaluate_visit(DUNGEON, RIVERWOOD, self.series(other), alive=True)
        self.assertEqual(("FAIL", "WRONG_CELL"), (rec["status"], rec["reason"]))

    def test_exterior_in_other_worldspace_is_wrong_cell(self):
        def tamriel(t):
            return loaded(0x1A27F, exterior=True, worldspace_id=0x3C, t=t)
        self.assertEqual("WRONG_CELL",
                         mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(tamriel), alive=True)["reason"])

    def test_crash_and_exit_fail(self):
        rec = mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(in_whiterun), alive=True, crash="C:/x/crash-1.log")
        self.assertEqual(("FAIL", "NEW_CRASH_LOG", "C:/x/crash-1.log"),
                         (rec["status"], rec["reason"], rec["crash_log"]))
        self.assertEqual("PROCESS_EXIT",
                         mv.evaluate_visit(WHITERUN, RIVERWOOD, self.series(in_whiterun), alive=False)["reason"])

    def test_never_finished_loading(self):
        rec = mv.evaluate_visit(WHITERUN, RIVERWOOD, [loading(float(t)) for t in range(5)], alive=True)
        self.assertEqual("LOADING_NOT_FINISHED", rec["reason"])
        self.assertEqual("NO_SAMPLES", mv.evaluate_visit(WHITERUN, RIVERWOOD, [], alive=True)["reason"])

    def test_window_too_short_and_already_there(self):
        short = [loading(1.0), in_whiterun(2.0), in_whiterun(5.0)]
        self.assertEqual("WINDOW_TOO_SHORT", mv.evaluate_visit(WHITERUN, RIVERWOOD, short, alive=True)["reason"])
        self.assertEqual("ALREADY_AT_TARGET",
                         mv.evaluate_visit(WHITERUN, in_whiterun(0.0), self.series(in_whiterun), alive=True)["reason"])

    def test_left_cell_and_unresponsive(self):
        stray = [in_whiterun(float(t)) for t in range(1, 6)] + [at(RIVERWOOD, 6.0)] + \
                [in_whiterun(float(t)) for t in range(7, 12)]
        self.assertEqual("PASS", mv.evaluate_visit(WHITERUN, RIVERWOOD, stray, alive=True)["status"])
        left = [in_whiterun(float(t)) for t in range(1, 6)] + [at(RIVERWOOD, float(t)) for t in range(6, 10)]
        self.assertEqual("LEFT_CELL", mv.evaluate_visit(WHITERUN, RIVERWOOD, left, alive=True)["reason"])
        hung = [in_whiterun(float(t)) for t in range(1, 6)] + [loading(float(t)) for t in range(6, 12)]
        self.assertEqual("UNRESPONSIVE", mv.evaluate_visit(WHITERUN, RIVERWOOD, hung, alive=True)["reason"])

    def test_record_carries_the_required_fields(self):
        rec = mv.evaluate_visit(DUNGEON, RIVERWOOD, self.series(in_dungeon), alive=True, when="W")
        for key in ("status", "reason", "cell", "time", "crash_log", "command", "editor_id", "expected_form_id"):
            self.assertIn(key, rec)
        self.assertEqual("Bleak Falls Barrow", rec["cell"]["cell_name"])
        self.assertFalse(rec["cell"]["exterior"])


class Driver(unittest.TestCase):
    CELLS = {
        "riverwood": {"loaded": True, "cell": {"formId": "0000A6C1", "name": "", "isExterior": True,
                                               "isInterior": False, "worldspaceFormId": "0000003C",
                                               "worldspace": "Tamriel"}},
        "loading": {"loaded": False, "reason": "loading"},
        "whiterun": {"loaded": True, "cell": {"formId": "0001A27F", "name": "", "isExterior": True,
                                              "isInterior": False, "worldspaceFormId": "0001A26F",
                                              "worldspace": "Whiterun"}},
        "dungeon": {"loaded": True, "cell": {"formId": "000371DE", "name": "Bleak Falls Barrow",
                                             "isExterior": False, "isInterior": True}},
    }

    def make(self, script):
        clock = {"t": 0.0}
        steps = list(script)
        last = {"kind": "riverwood"}

        def sample():
            if steps:
                last["kind"] = steps.pop(0)
            return self.CELLS[last["kind"]]

        def tick(seconds):
            clock["t"] += seconds
            return False
        return clock, sample, tick

    def test_both_visits_pass_and_are_written(self):
        script = (["riverwood", "loading", "whiterun"] + ["whiterun"] * 9 +   # whiterun visit, dungeon before-sample
                  ["loading", "dungeon"] + ["dungeon"] * 12)
        clock, sample, tick = self.make(script)
        sent = []
        visits, failure, aborted = mv.run_visits(
            send_for=lambda c, b: sent.append(c) or dict(SENT), sample=sample, tick=tick, alive=lambda: True,
            crash_probe=lambda: None, clock=lambda: clock["t"], when="NOW")
        self.assertEqual((None, False), (failure, aborted), visits)
        self.assertEqual(["coc whiterunorigin", "coc bleakfallsbarrow01"], sent)
        self.assertEqual(["PASS", "PASS"], [visits["whiterun"]["status"], visits["dungeon"]["status"]])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modops-world.json"
            path.write_text(json.dumps({"status": "PASS", "reason": "ALIVE"}), encoding="utf-8")
            world = mv.write_visits(path, visits)
            on_disk = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(world, on_disk)
            self.assertEqual("PASS", on_disk["status"])
            for key in ("whiterun", "dungeon"):
                block = on_disk["visits"][key]
                self.assertEqual("PASS", block["status"])
                self.assertIsNone(block["crash_log"])
                self.assertTrue(block["time"] and block["cell"]["cell_form_id"])
            self.assertFalse(Path(str(path) + ".tmp").exists())

    def test_whiterun_failure_skips_dungeon_and_names_reason(self):
        clock, sample, tick = self.make(["riverwood"] + ["loading"] * 200)
        visits, failure, aborted = mv.run_visits(
            send_for=lambda c, b: dict(SENT), sample=sample, tick=tick, alive=lambda: True,
            crash_probe=lambda: None, clock=lambda: clock["t"], arrival_timeout=5.0)
        self.assertEqual(("whiterun", "LOADING_NOT_FINISHED"), failure)
        self.assertEqual("NOT_RUN", visits["dungeon"]["status"])
        self.assertEqual("VISIT_WHITERUN_LOADING_NOT_FINISHED", mv.failure_reason(failure))

    def test_console_refusal_fails_before_waiting(self):
        clock, sample, tick = self.make(["riverwood"])
        rec, _ = mv.run_visit(WHITERUN, send=lambda b: {"status": "REFUSED", "reason": "CONSOLE_NOT_OPEN"},
                              sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: None,
                              clock=lambda: clock["t"])
        self.assertEqual(("FAIL", "CONSOLE_CONSOLE_NOT_OPEN"), (rec["status"], rec["reason"]))

    def test_pre_state_must_be_loaded(self):
        rec, aborted = mv.run_visit(WHITERUN, send=lambda b: self.fail("must not send"),
                                    sample=lambda: {"loaded": False, "reason": "menu open"}, tick=lambda s: False,
                                    alive=lambda: True, crash_probe=lambda: None, clock=lambda: 0.0)
        self.assertEqual(("FAIL", "PRE_STATE_UNVERIFIED", False), (rec["status"], rec["reason"], aborted))

    def test_crash_during_visit_records_path(self):
        clock, sample, tick = self.make(["riverwood", "loading"])
        crashes = iter([None, None, None] + ["C:/crash/crash-9.log"] * 10)
        rec, _ = mv.run_visit(WHITERUN, send=lambda b: dict(SENT), sample=sample, tick=tick, alive=lambda: True,
                              crash_probe=lambda: next(crashes), clock=lambda: clock["t"])
        self.assertEqual(("FAIL", "NEW_CRASH_LOG", "C:/crash/crash-9.log"),
                         (rec["status"], rec["reason"], rec["crash_log"]))

    def test_aborted_health_check_never_passes(self):
        clock, sample, tick = self.make(["riverwood"])
        rec, aborted = mv.run_visit(WHITERUN, send=lambda b: dict(SENT), sample=sample, tick=lambda s: True,
                                    alive=lambda: True, crash_probe=lambda: None, clock=lambda: clock["t"])
        self.assertTrue(aborted)
        self.assertEqual("FAIL", rec["status"])


class GuardedConsole(unittest.TestCase):
    """The offline console harness of the save check, driving the visit commands."""
    setUp = _slc.SaveLoadOffline.setUp
    capture = _slc.SaveLoadOffline.capture
    closed_world_reference = _slc.SaveLoadOffline.closed_world_reference

    def send(self, command, **kwargs):
        kwargs.setdefault("visit_world_closed", {"verified": True, "source": "skylink_loaded_world"})
        return wq.send_guarded_console_command(
            self.sender, command, capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic,
            sleep=self.clock.sleep, **kwargs)

    def test_visit_commands_type_with_digits_and_leave_the_console_to_the_load(self):
        for command in mv.VISIT_COMMANDS:
            self.sender.commands.clear()
            out = self.send(command)
            self.assertEqual("SENT", out["status"], out)
            self.assertEqual([command], self.sender.commands)
            self.assertEqual("load_auto_close_verify_after_world", out["close_strategy"])
            self.assertEqual("SKYLINK_LOADED_WORLD", out["before_world_proof"]["reason"])
            self.sender.in_console = False
        self.assertEqual("Enter", self.sender.keys[-1])  # no trailing Grave after a coc

    def test_unlisted_commands_are_refused_before_any_input(self):
        with self.assertRaisesRegex(ValueError, "fixed QA save/load commands"):
            self.send(mv.VISIT_COMMANDS[0], visit_world_closed=None,
                      closed_world_reference=self.closed_world_reference())
        with self.assertRaisesRegex(ValueError, "fixed QA save/load commands"):
            self.send("coc riverwood")
        with self.assertRaisesRegex(ValueError, "modifier-required"):
            self.send("coc bleak_falls")
        self.assertEqual(0, self.sender.sent)

    def test_scan_table_covers_every_visit_character(self):
        for command in mv.VISIT_COMMANDS:
            for char in command:
                self.assertIn("Space" if char == " " else char.upper(), wq.SCAN)

    def test_unproven_world_blocks_the_grave(self):
        out = self.send(mv.VISIT_COMMANDS[0], visit_world_closed={"verified": False, "source": "x"})
        self.assertEqual("REFUSED", out["status"])
        self.assertEqual(0, self.sender.sent)


class Stage(unittest.TestCase):
    """run_visits_stage with fakes: reasons, crash mapping, report content, focus retry and labels."""

    def setUp(self):
        self.res = {"status": "PASS", "reason": "ALIVE", "evidence": {}}
        self.evidence = {}
        self.finished = []
        self.labels = []
        self.t = {"now": 0.0}

    def finish(self, reason, status=None, **extra):
        status = status or ("CRASH" if reason in wq.CRASH_REASONS else "UNVERIFIED")
        self.res.update(status=status, reason=reason, **extra)
        self.finished.append(reason)
        return True

    def tick(self, seconds):
        self.t["now"] += seconds
        return False

    def sample_fn(self, script):
        steps = list(script)
        last = {"k": "riverwood"}

        def sample():
            if steps:
                last["k"] = steps.pop(0)
            return Driver.CELLS[last["k"]]
        return sample

    def run_stage(self, sample, *, sky_ok=True, crash=None, alive=True, recover=None, sender_status="SENT", sender_obj=None,
                  visit_fits=None, native_sample=None):
        calls = {"n": 0}

        def fake_send(sender, command, *, capture, visit_world_closed):
            calls["n"] += 1
            capture("before")
            self.sent_proof = visit_world_closed
            status = sender_status[min(calls["n"] - 1, len(sender_status) - 1)] if isinstance(sender_status, list) else sender_status
            return {"status": status, "reason": "X", "keys": 0 if status == "REFUSED_FOREGROUND" else 5}
        orig = wq.send_guarded_console_command
        wq.send_guarded_console_command = fake_send
        self.addCleanup(setattr, wq, "send_guarded_console_command", orig)
        return wq.run_visits_stage(
            self.res, self.evidence, sky_ok=sky_ok, sender=object(), capture=lambda l: self.labels.append(l),
            wait=self.tick, sample=sample, alive=lambda: alive, crash_probe=lambda: crash,
            finish=self.finish, mark=lambda e: None, since_launch=lambda: self.t["now"],
            latest_crash=lambda: {"log": crash} if crash else None, recover_focus=recover,
            clock=lambda: self.t["now"], visit_fits=visit_fits, native_sample=native_sample)

    def test_without_skylink_the_native_readback_drives_the_visits(self):
        script = list(self.PASSING)
        last = {"k": "riverwood"}

        def native_sample():
            if script:
                last["k"] = script.pop(0)
            return Driver.CELLS[last["k"]]
        never = lambda: self.fail("SkyLink sampled")  # noqa: E731
        self.assertFalse(self.run_stage(never, sky_ok=False, native_sample=native_sample))
        self.assertEqual(["PASS", "PASS"], [self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")])
        self.assertEqual("native_loaded_world", self.sent_proof["source"])
        self.assertEqual("native_loaded_world", self.evidence["visits_world_source"])

    def test_native_world_sample_reads_cell_and_loading_end(self):
        class Native:
            reply = {}

            def request(self, command, timeout=None):
                if isinstance(self.reply, Exception):
                    raise self.reply
                return self.reply
        native = Native()
        native.reply = {"ready": True, "cell_form_id": 0x1A27F, "cell_exterior": True,
                        "worldspace_form_id": 0x1A26F, "pos_x": 1.0, "pos_y": 2.0, "pos_z": 3.0}
        obs = mv.observe(wq.native_world_sample(native))
        self.assertTrue(mv.cell_matches(WHITERUN, obs))
        self.assertFalse(mv.cell_matches(DUNGEON, obs))
        native.reply = {"ready": True, "cell_form_id": 0x371DE, "cell_exterior": False, "worldspace_form_id": 0}
        self.assertTrue(mv.cell_matches(DUNGEON, mv.observe(wq.native_world_sample(native))))
        native.reply = dict(native.reply, ready=False)   # loading screen up
        self.assertFalse(wq.native_world_sample(native)["loaded"])
        native.reply = {"ready": True}   # an old plugin without the cell fields
        self.assertEqual("NATIVE_NOT_READY", wq.native_world_sample(native)["reason"])
        native.reply = wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
        self.assertFalse(wq.native_world_sample(native)["loaded"])

    def test_stage_gate_skips_smoke_no_screenshots_and_not_pass(self):
        self.assertTrue(wq.visits_due(True, False, True, "PASS"))
        for args in ((False, False, True, "PASS"), (True, True, True, "PASS"),
                     (True, False, False, "PASS"), (True, False, True, "UNVERIFIED")):
            self.assertFalse(wq.visits_due(*args), args)

    PASSING = ["riverwood", "loading", "whiterun"] + ["whiterun"] * 9 + ["loading", "dungeon"] + ["dungeon"] * 12

    def test_pass_writes_both_blocks_and_distinct_labels(self):
        self.assertFalse(self.run_stage(self.sample_fn(self.PASSING)))
        self.assertEqual(["PASS", "PASS"], [self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")])
        self.assertEqual("PASS", self.res["status"])
        self.assertEqual(["visit-whiterun-before", "visit-dungeon-before"], self.labels)
        self.assertTrue(self.sent_proof["verified"])

    def budget(self, end):
        return wq.NativeSessionBudget(end, clock=lambda: self.t["now"])

    def test_first_visit_that_does_not_fit_the_session_is_budget_not_a_visit_failure(self):
        budget = self.budget(wq.native_step_cost_s("visit") + wq.NATIVE_TAIL_S - 1)
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING), visit_fits=lambda spec: budget.fits("visit")))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (self.res["status"], self.res["reason"]))
        self.assertEqual([], self.labels)   # no console command was typed
        self.assertEqual(["NOT_RUN", "NOT_RUN"], [self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")])
        self.assertEqual("NATIVE_SESSION_BUDGET", self.res["visits"]["whiterun"]["reason"])
        # REVIEW-F14d finding 5: Whiterun never ran, so the dungeon is not "after a Whiterun failure"
        self.assertEqual("NATIVE_SESSION_BUDGET", self.res["visits"]["dungeon"]["reason"])

    def test_a_focus_resend_that_does_not_fit_the_session_is_a_budget_skip(self):
        # the focus thief took the first send; the second console send needs a whole visit again
        budget = self.budget(wq.native_step_cost_s("visit") + wq.NATIVE_TAIL_S + 5)
        spent = {"n": 0}

        def fits(spec):
            spent["n"] += 1
            if spent["n"] == 2:
                self.t["now"] += 30.0          # the 8 s focus wait and more went by
            return budget.fits("visit")
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING), recover=lambda: True,
                                       sender_status=["REFUSED_FOREGROUND", "SENT"], visit_fits=fits))
        self.assertEqual(("UNVERIFIED", "NATIVE_SESSION_BUDGET"), (self.res["status"], self.res["reason"]))
        self.assertEqual(["NOT_RUN", "NOT_RUN"], [self.res["visits"][k]["status"] for k in ("whiterun", "dungeon")])
        self.assertEqual(["visit-whiterun-before"], self.labels)   # the second console send never happened

    def test_second_visit_that_does_not_fit_is_skipped_after_the_first_passed(self):
        budget = self.budget(wq.native_step_cost_s("visit") + wq.NATIVE_TAIL_S + 5)
        self.assertTrue(self.run_stage(self.sample_fn(self.PASSING), visit_fits=lambda spec: budget.fits("visit")))
        self.assertEqual("PASS", self.res["visits"]["whiterun"]["status"])
        self.assertEqual(("NOT_RUN", "NATIVE_SESSION_BUDGET"),
                         (self.res["visits"]["dungeon"]["status"], self.res["visits"]["dungeon"]["reason"]))
        self.assertEqual("NATIVE_SESSION_BUDGET", self.res["reason"])
        self.assertEqual(["visit-whiterun-before"], self.labels)

    def test_visits_that_fit_the_session_still_pass(self):
        budget = self.budget(900.0)
        self.assertFalse(self.run_stage(self.sample_fn(self.PASSING), visit_fits=lambda spec: budget.fits("visit")))
        self.assertEqual("PASS", self.res["status"])
        self.assertEqual([], budget.skipped)

    def test_wrong_cell_gives_visit_reason_and_skips_dungeon(self):
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood"] + ["riverwood"] * 120)))
        self.assertEqual(("UNVERIFIED", "VISIT_WHITERUN_WRONG_CELL"), (self.res["status"], self.res["reason"]))
        self.assertEqual("NOT_RUN", self.res["visits"]["dungeon"]["status"])

    def test_crash_maps_to_crash_status(self):
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"]), crash="C:/c/crash-1.log"))
        self.assertEqual(("CRASH", "NEW_CRASH_LOG"), (self.res["status"], self.res["reason"]))
        self.assertEqual("C:/c/crash-1.log", self.res["visits"]["whiterun"]["crash_log"])

    def test_process_exit_maps_to_crash_status(self):
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood", "loading"]), alive=False))
        self.assertEqual(("CRASH", "PROCESS_EXIT"), (self.res["status"], self.res["reason"]))

    def test_skylink_unavailable_writes_both_blocks(self):
        self.assertTrue(self.run_stage(self.sample_fn([]), sky_ok=False))
        self.assertEqual("VISIT_SKYLINK_UNAVAILABLE", self.res["reason"])
        self.assertEqual(("FAIL", "NOT_RUN"), (self.res["visits"]["whiterun"]["status"], self.res["visits"]["dungeon"]["status"]))

    def test_unloaded_before_sample_blocks_the_proof(self):
        self.assertTrue(self.run_stage(self.sample_fn(["loading"] * 3)))
        self.assertEqual("VISIT_WHITERUN_PRE_STATE_UNVERIFIED", self.res["reason"])
        self.assertEqual([], self.labels)

    def test_focus_loss_before_any_key_retries_once(self):
        recovered = []
        out = self.run_stage(self.sample_fn(["riverwood"] + self.PASSING), recover=lambda: recovered.append(1) or True,
                             sender_status=["REFUSED_FOREGROUND", "SENT", "SENT"])
        self.assertFalse(out)
        self.assertEqual(1, len(recovered))
        self.assertTrue(self.res["visits"]["whiterun"]["console"] is not None)

    def test_focus_retry_resamples_the_world_and_does_not_resend_into_a_menu(self):
        out = self.run_stage(self.sample_fn(["riverwood", "loading"]), recover=lambda: True,
                             sender_status="REFUSED_FOREGROUND")
        self.assertTrue(out)
        self.assertEqual(1, len(self.labels))  # one send only: the resample was not a loaded world
        self.assertFalse(self.sent_proof["verified"])

    def test_focus_retry_proof_is_fresh_when_the_world_is_loaded(self):
        self.assertFalse(self.run_stage(self.sample_fn(["riverwood", "riverwood"] + self.PASSING[1:]),
                                        recover=lambda: True,
                                        sender_status=["REFUSED_FOREGROUND", "SENT", "SENT"]))
        self.assertEqual(3, len(self.labels))

    def test_worldqa_restore_check_keeps_an_earlier_visit_failure_reason(self):
        src = (Path(wq.__file__)).read_text(encoding="utf-8")
        # a budget skip is not a visit failure (REVIEW-F14d finding 5): an unverified restore still names itself
        self.assertIn("visits_failed = res.get(\"reason\") != NATIVE_SESSION_BUDGET", src)
        tail = src[src.index("and res[\"reason\"] not in (\"IN_GAME_MESSAGE_BOX\""):]
        self.assertIn("and not visits_failed", tail[:200])

    def test_focus_loss_without_recovery_fails(self):
        self.assertTrue(self.run_stage(self.sample_fn(["riverwood"]), recover=lambda: False,
                                       sender_status="REFUSED_FOREGROUND"))
        self.assertEqual("VISIT_WHITERUN_CONSOLE_X", self.res["reason"])

    def test_report_reaches_modops_world_json(self):
        self.run_stage(self.sample_fn(self.PASSING))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modops-world.json"
            path.write_text(json.dumps(self.res, default=str), encoding="utf-8")
            on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual("PASS", on_disk["visits"]["whiterun"]["status"])
        self.assertIsNone(on_disk["visits"]["dungeon"]["crash_log"])


if __name__ == "__main__":
    unittest.main()
