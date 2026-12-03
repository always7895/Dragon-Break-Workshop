"""One-SKSE-request go contract, all launches/PIDs/Win32 are synthetic."""
import argparse, contextlib, io, json, subprocess, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_worldqa as worldqa, modops_stability as stability
class FakeClock:
    def __init__(self, step=31.0):
        self.t, self.step, self.intervals = 0.0, step, []
    def now(self):
        return self.t
    def monotonic(self):
        self.t += self.step
        return self.t
    def sleep(self, seconds):
        self.intervals.append(seconds)
        self.t += seconds
class FakeStop:
    def __init__(self):
        self.waits = []
    def is_set(self):
        return False
    def wait(self, seconds):
        self.waits.append(seconds)
class SingleLaunchSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.catalog([])
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_report = modops._go_verify_record(argparse.Namespace(play=False, no_world_qa=False))
        self.args.play = self.args.no_world_qa = self.args.world_review = self.args.no_world_review = False
        self.args.launch_timeout = 180
        self.popen = mock.Mock(side_effect=AssertionError("a real game must not launch"))
        self.backup = self.ctx.backup / "saves-one"
        self.backup.mkdir(parents=True, exist_ok=True)
        (self.backup / "manifest.json").write_text(json.dumps({"schema": "modops.minimal-save-backup.v1", "count": 0}), encoding="utf-8")
        self.ctx._go_launch_budget.backup = self.backup
    def world(self, *, status="PASS", startup="PASS", restored=True, closed=True):
        return {"status": status, "reason": "WORLD_PASS" if status == "PASS" else ("NEW_CRASH_LOG" if status == "CRASH" else "WORLD_UNCALIBRATED"), "startup": {"status": startup, "reason": "STARTUP_PASS" if startup == "PASS" else "MAIN_MENU_TIMEOUT"}, "profile_restored": restored, "game_closed": closed, "evidence": {"focus_incidents": [{"action": "natural"}]}, "ime": {"status": "IME_CLOSED"}, "attempts": [{"mode": "coc_on_load", "reason": status}]}
    def invoke(self, world, *, review=False):
        calls = []
        def one_world(ctx, **kwargs):
            calls.append(kwargs)
            self.assertTrue((self.backup / "manifest.json").is_file())
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return world
        with mock.patch.object(worldqa, "world_qa", side_effect=one_world) as run,  mock.patch.object(modops, "launch", side_effect=AssertionError("extra final game launch")),  mock.patch.object(modops, "prune") as pruning, mock.patch.object(worldqa, "advisor_wanted", return_value=review):
            try:
                code, error = modops.run_one_game_stage(self.ctx, self.args, []), None
            except modops.ModopsError as exc:
                code, error = 1, str(exc)
        return code, error, run, pruning, calls
    def test_verify_pass_failures_wer_and_modes(self):
        code, error, run, prune, calls = self.invoke(self.world())
        self.assertEqual((0, None, 1, {4242}, "VERIFY_PASS", "NOT_RUN_SINGLE_LAUNCH", "NOT_RUN_IN_VERIFY", True, True, "IME_CLOSED", False), (code, error, self.ctx._go_launch_budget.launch_attempts, self.ctx._go_launch_budget.game_pids, self.ctx._go_report["result"], self.ctx._go_report["menu_only_soak"], self.ctx._go_report["plain_profile_boot"], self.ctx._go_report["profile_restored"], self.ctx._go_report["game_closed"], self.ctx._go_report["ime"]["status"], calls[0]["review"]))
        run.assert_called_once()
        prune.assert_called_once()
        self.setUp()
        def wer_world(ctx, **_kw):
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            ctx._go_launch_budget.wer_clones.append({"pid": 5555, "parent": 4242, "creation": None})
            return self.world()
        with mock.patch.object(worldqa, "world_qa", side_effect=wer_world),  mock.patch.object(modops, "launch", side_effect=AssertionError("extra launch")),  mock.patch.object(modops, "prune") as pruning, mock.patch.object(worldqa, "advisor_wanted", return_value=False):
            try:
                wcode = modops.run_one_game_stage(self.ctx, self.args, [])
            except modops.ModopsError:
                wcode = 1
        self.assertEqual((1, "VERIFY_UNVERIFIED"), (wcode, self.ctx._go_report["result"]))
        pruning.assert_not_called()
        for label, kwargs in (("UNVERIFIED", {"status": "UNVERIFIED"}), ("PASS_UNATTENDED", {"status": "PASS_UNATTENDED"}), ("CRASH", {"status": "CRASH"}), ("startup", {"startup": "STARTUP_UNVERIFIED"}), ("restore", {"restored": False}), ("close", {"closed": False})):
            with self.subTest(label=label):
                self.setUp()
                code, error, run, pruning, _ = self.invoke(self.world(**kwargs))
                self.assertEqual((1, 1), (code, self.ctx._go_launch_budget.launch_attempts))
                self.assertIn("NEW_CRASH_LOG", error) if label == "CRASH" else self.assertEqual("VERIFY_UNVERIFIED", self.ctx._go_report["result"])
                run.assert_called_once()
                pruning.assert_not_called()
        self.setUp()
        code, _, _, _, calls = self.invoke(self.world(), review=True)
        self.assertTrue(((0, True, True)) == ((code, calls[0]["review"], self.ctx._go_report["advisor_enabled"])) and not (worldqa.advisor_wanted(self.ctx, argparse.Namespace(world_review=True, no_world_review=True))))
        for mode in ("PLAY", "BOOT_ONLY"):
            with self.subTest(mode=mode):
                self.setUp()
                self.args.play, self.args.no_world_qa = (mode == "PLAY"), (mode != "PLAY")
                self.ctx._go_report = modops._go_verify_record(self.args)
                pcalls = []
                def fake_launch(ctx, **kwargs):
                    pcalls.append(kwargs)
                    self.assertTrue((self.backup / "manifest.json").is_file())
                    modops.game_launch_claim(ctx)
                    modops.game_pid_observed(ctx, {4242})
                    ctx._last_game_launch = {"booted": True, "game_closed": True, "ime": {"status": "IME_CLOSED" if mode == "PLAY" else "IME_UNVERIFIED"}, "focus_incidents": [{"phase": "play"}] if mode == "PLAY" else []}
                    return True
                with mock.patch.object(modops, "launch", side_effect=fake_launch),  mock.patch.object(worldqa, "world_qa", side_effect=AssertionError("must not COC")),  mock.patch.object(modops, "prune") as prune:
                    self.assertEqual(0, modops.run_one_game_stage(self.ctx, self.args, []))
                self.assertEqual((1, mode == "PLAY", mode == "PLAY", 1, "PASS", "PLAY_COMPLETE" if mode == "PLAY" else "BOOT_ONLY_PASS"), (len(pcalls), pcalls[0]["keep_open"], pcalls[0]["play_session"], self.ctx._go_launch_budget.launch_attempts, self.ctx._go_report["plain_profile_boot"], self.ctx._go_report["result"]))
                prune.assert_not_called()
    def test_budget_backup_preflight_advisor_and_qa_refusal(self):
        budget = self.ctx._go_launch_budget
        budget.claim()
        self.assertRaisesRegex(modops.ModopsError, "second SKSE", lambda: budget.claim())
        budget.observe({4242})
        self.assertRaisesRegex(modops.ModopsError, "multiple Skyrim", lambda: budget.observe({4243}))
        self.assertEqual(1, budget.launch_attempts)
        self.setUp()
        b2 = self.ctx._go_launch_budget
        b2.backup = None
        self.assertRaisesRegex(modops.ModopsError, "backup", lambda: modops.game_launch_claim(self.ctx))
        self.assertEqual((0, set()), (b2.launch_attempts, b2.game_pids))
        self.popen.assert_not_called()
        seen = []
        def fake_probe(ctx, *, holder, **kwargs):
            self.assertTrue((ctx._go_launch_budget.backup / "manifest.json").is_file())
            seen.append("backup_checked")
            modops.game_launch_claim(ctx)
            seen.append("popen")
            modops.game_pid_observed(ctx, {4242})
            return self.world()
        with mock.patch.object(worldqa, "live_world_probe", side_effect=fake_probe),  mock.patch.object(modops.subprocess, "Popen", side_effect=AssertionError("no real MO2/Game")):
            worldqa.world_qa(self.ctx, review=False)
        self.assertTrue(((["backup_checked", "popen"], 1, True)) == ((seen, b2.launch_attempts, b2.backup.exists())) and (1) == (len([x for x in self.ctx.backup.glob("saves-*/manifest.json") if x.parent != self.backup])))
        self.setUp()
        self.ctx._go_launch_budget.backup = None
        with mock.patch.object(worldqa, "mo2_running", return_value=False),  mock.patch.object(worldqa, "ensure_qa_mod", side_effect=worldqa.QaToolError("synthetic missing pin")),  mock.patch.object(modops.subprocess, "Popen", side_effect=AssertionError("must not launch")):
            world = worldqa.world_qa(self.ctx)
        self.assertEqual(("QA_TOOL_REFUSED", 0, []), (world["reason"], self.ctx._go_launch_budget.launch_attempts, sorted(self.ctx._go_launch_budget.game_pids)))
        self.assertIs(False, modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")["world_qa"]["advisor"])
        self.catalog([])
        for wr, nwr, exp in ((False, False, False), (True, False, True), (True, True, False)):
            self.assertEqual(exp, worldqa.advisor_wanted(self.ctx, argparse.Namespace(world_review=wr, no_world_review=nwr)))
    def test_real_launch_wiring_play_and_boot_only(self):
        clock, pids = FakeClock(), iter((set(), {99}, {99}, {99}, {99}, set()))
        guardian = mock.Mock()
        guardian.start.return_value = guardian
        guardian.stop.return_value = [{"phase": "play", "lost_t": 5.0, "back_t": 6.0}]
        ime = mock.Mock(last={"status": "IME_CLOSED", "pid": 99})
        ime.ensure.return_value = dict(ime.last)
        with mock.patch.object(modops, "skyrim_running", return_value=False),  mock.patch.object(stability, "skyrim_pids", side_effect=lambda: next(pids, set())),  mock.patch.object(stability, "skyrim_dll_dialog", return_value=None),  mock.patch.object(stability, "stop_owned_skyrim", side_effect=AssertionError("play must not terminate game")),  mock.patch.object(stability, "_skyrim_hwnd", return_value=199),  mock.patch.object(stability, "PlayFocusGuardian", return_value=guardian) as factory,  mock.patch("modops_ime.GameImeGuard", return_value=ime) as ime_factory,  mock.patch.object(modops.subprocess, "Popen") as popen,  mock.patch.object(modops.time, "monotonic", side_effect=clock.monotonic),  mock.patch.object(modops.time, "sleep", side_effect=clock.sleep),  mock.patch.object(worldqa, "live_world_probe", side_effect=AssertionError("plain PLAY cannot COC")):
            popen.return_value.poll.return_value = 0
            self.assertTrue(modops.launch(self.ctx, keep_open=True, play_session=True))
        self.assertTrue(((1, 99)) == ((popen.call_count, factory.call_args.args[0])) and ("moshortcut://:SKSE") in (popen.call_args.args[0]))
        self.assertGreaterEqual(factory.call_args.kwargs["stamp"](), 0)
        guardian.start.assert_called_once()
        guardian.stop.assert_called_once()
        ime_factory.assert_called_once_with(99)
        self.assertTrue((ime.ensure.called and self.ctx._last_game_launch["game_closed"]) and (("IME_CLOSED", "play", 1, {99})) == ((self.ctx._last_game_launch["ime"]["status"], self.ctx._last_game_launch["focus_incidents"][0]["phase"], self.ctx._go_launch_budget.launch_attempts, self.ctx._go_launch_budget.game_pids)))
        self.setUp()
        clock2, pids2 = FakeClock(), iter((set(), {99}, {99}, set()))
        with mock.patch.object(modops, "skyrim_running", return_value=False),  mock.patch.object(stability, "skyrim_pids", side_effect=lambda: next(pids2, set())),  mock.patch.object(stability, "skyrim_dll_dialog", return_value=None),  mock.patch.object(stability, "stop_owned_skyrim") as stop,  mock.patch.object(stability, "PlayFocusGuardian", side_effect=AssertionError("boot-only no guardian")),  mock.patch.object(modops.subprocess, "Popen") as popen2,  mock.patch.object(modops.time, "monotonic", side_effect=clock2.monotonic),  mock.patch.object(modops.time, "sleep", side_effect=clock2.sleep):
            popen2.return_value.poll.return_value = 0
            self.assertTrue(modops.launch(self.ctx, keep_open=False))
        self.assertEqual(1, popen2.call_count)
        stop.assert_called_once_with(set())
        self.assertEqual((True, True, 1), (self.ctx._last_game_launch["booted"], self.ctx._last_game_launch["game_closed"], self.ctx._go_launch_budget.launch_attempts))
    def _fake_play_with_pid_frames(self, frames, *, crash=None, guardian_report=None):
        clock, frame_iter = FakeClock(), iter(frames)
        def pids():
            row = next(frame_iter, set())
            if isinstance(row, BaseException):
                raise row
            return set(row)
        guardian = mock.Mock()
        guardian.start.return_value = guardian
        guardian.stop.return_value = [{"phase": "play", "lost_t": 4.5}]
        guardian.evidence.return_value = guardian_report
        ime = mock.Mock(last={"status": "IME_CLOSED", "pid": 99})
        ime.ensure.return_value = dict(ime.last)
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(modops, "skyrim_running", return_value=False),  mock.patch.object(stability, "skyrim_pids", side_effect=pids), mock.patch.object(stability, "skyrim_dll_dialog", return_value=None),  mock.patch.object(stability, "stop_owned_skyrim") as stopped, mock.patch.object(stability, "_skyrim_hwnd", return_value=199),  mock.patch.object(stability, "PlayFocusGuardian", return_value=guardian) as gcls, mock.patch("modops_ime.GameImeGuard", return_value=ime),  mock.patch.object(stability, "latest_crash", return_value=crash) as creader, mock.patch.object(modops.subprocess, "Popen") as popen,  mock.patch.object(modops.time, "monotonic", side_effect=clock.monotonic), mock.patch.object(modops.time, "sleep", side_effect=clock.sleep):
            popen.return_value.poll.return_value = 0
            self.assertTrue(modops.launch(self.ctx, keep_open=True, play_session=True))
        self.assertTrue(popen.call_count == 1 and guardian.start.called and guardian.stop.called and gcls.called and creader.called)
        return {"launch": self.ctx._last_game_launch, "stopped": stopped, "output": output.getvalue(), "clock": clock}
    def test_play_supervision_crash_poll_booted_and_obsolete_flags(self):
        out1 = self._fake_play_with_pid_frames([set(), {99}, {99}] + [ValueError("synthetic tasklist transient failure")] * 5)
        out1["stopped"].assert_not_called()
        d1 = out1["launch"]
        self.assertTrue(((True, None, "DETACHED_AFTER_ERRORS", 5, 5, 5, {99}, [2, 2, 2, 2, 2])) == ((d1["booted"], d1["game_closed"], d1["play_supervision"]["status"], d1["play_supervision"]["consecutive_errors"], len(d1["play_supervision"]["errors"]), out1["output"].count("[play] supervision warning"), self.ctx._go_launch_budget.game_pids, out1["clock"].intervals[-5:])) and ("owner's game left running") in (out1["output"]))
        self.setUp()
        out2 = self._fake_play_with_pid_frames([set(), {99}, {99}, subprocess.TimeoutExpired("tasklist", 15), {99}, ValueError("one more failure"), {99}, set()])
        out2["stopped"].assert_not_called()
        d2 = out2["launch"]
        self.assertEqual(("GAME_EXITED", 0, 2, True, 2), (d2["play_supervision"]["status"], d2["play_supervision"]["consecutive_errors"], len(d2["play_supervision"]["errors"]), d2["game_closed"], out2["output"].count("[play] supervision warning")))
        self.setUp()
        out3 = self._fake_play_with_pid_frames([set(), {99}, {99}, {99, 100}, {100}])
        out3["stopped"].assert_not_called()
        d3 = out3["launch"]
        self.assertTrue((([100], False, "DETACHED_OTHER_PIDS", {99})) == ((d3["extra_game_pids"], d3["game_closed"], d3["play_supervision"]["status"], self.ctx._go_launch_budget.game_pids)) and ("additional Skyrim PID(s)") in (out3["output"]))
        self.setUp()
        crash = {"log": "crash-new.log", "mtime": 12345.0, "suspects": {"modules": ["Example.dll"]}}
        out = self._fake_play_with_pid_frames([set(), {99}, {99}, set()], crash=crash)
        out["stopped"].assert_not_called()
        self.assertEqual(crash, out["launch"]["crash"])
        self.args.play = True
        self.ctx._go_report = modops._go_verify_record(self.args)
        with mock.patch.object(modops, "launch", return_value=True):
            self.assertEqual(0, modops.run_one_game_stage(self.ctx, self.args, []))
        self.assertEqual(("PLAY_COMPLETE", crash, "GAME_EXITED"), (self.ctx._go_report["result"], self.ctx._go_report["crash"], self.ctx._go_report["play_supervision"]["status"]))
        self.setUp()
        self.assertEqual(2.0, stability.PlayFocusGuardian(99, recovery=mock.Mock(), pids=lambda: set())._poll)
        out_p = self._fake_play_with_pid_frames([set(), {99}, {99}, {99}, set()])
        self.assertTrue(0.5 not in out_p["clock"].intervals and 2 in out_p["clock"].intervals)
        self.setUp()
        out_b = io.StringIO()
        with contextlib.redirect_stdout(out_b):
            code, error, _run, prune, _ = self.invoke(self.world())
        self.assertEqual((0, None), (code, error))
        prune.assert_called_once()
        lines, token = out_b.getvalue().splitlines(), "[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)"
        self.assertEqual([token], [l for l in lines if l.startswith("[launch] BOOTED")])
        self.assertLess(next(i for i, l in enumerate(lines) if l.startswith("[prune]")), lines.index(token))
        for row in (self.world(status="CRASH"), self.world(status="UNVERIFIED"), self.world(status="PASS_UNATTENDED"), self.world(startup="STARTUP_UNVERIFIED"), self.world(restored=False), self.world(closed=False)):
            with self.subTest(reason=row["reason"], status=row["status"]):
                self.setUp()
                out2 = io.StringIO()
                with contextlib.redirect_stdout(out2):
                    self.invoke(row)
                self.assertNotIn("[launch] BOOTED", out2.getvalue())
        self.setUp()
        out3 = io.StringIO()
        with mock.patch.object(worldqa, "world_qa", side_effect=lambda c, **_k: (modops.game_launch_claim(c), modops.game_pid_observed(c, {4242}), self.world())[2]),  mock.patch.object(modops, "prune", side_effect=OSError("synthetic disk error")),  mock.patch.object(worldqa, "advisor_wanted", return_value=False), contextlib.redirect_stdout(out3):
            self.assertRaisesRegex(OSError, "synthetic disk error", lambda: modops.run_one_game_stage(self.ctx, self.args, []))
        self.assertNotIn("[launch] BOOTED", out3.getvalue())
        for dep in (["--qa-save", "QA.ess"], ["--soak-minutes", "6"]):
            with self.subTest(flag=dep[0]), mock.patch.object(modops, "Context", side_effect=AssertionError("pipeline must not start")),  contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertTrue((1) == (modops.main(["go", "--profile", "Smoke"] + dep)) and ("obsolete") in (err.getvalue()))
    def test_late_skyrim_guardian_persistence_close_and_ime_unverified(self):
        for stop_ok in (True, False):
            with self.subTest(stop_succeeds=stop_ok):
                self.setUp()
                state, st, mo2, clock, result = {"late": False, "stops": 0}, mock.Mock(), mock.Mock(), FakeClock(50), worldqa._base_result()
                st.skyrim_pids.side_effect = lambda: {77} if state["late"] else set()
                st.latest_crash.return_value = None
                def stop_owned(orig):
                    self.assertEqual(set(), orig)
                    state["stops"] += 1
                    if state["stops"] == 2 and stop_ok:
                        state["late"] = False
                    return [77] if state["stops"] == 2 and stop_ok else []
                st.stop_owned_skyrim.side_effect = stop_owned
                mo2.poll.return_value = None
                mo2.wait.side_effect = lambda timeout: state.update(late=True)
                with mock.patch.object(modops, "skyrim_running", return_value=False), mock.patch.object(worldqa.subprocess, "Popen", return_value=mo2) as popen,  mock.patch.object(worldqa.time, "monotonic", side_effect=clock.monotonic), mock.patch.object(worldqa.time, "sleep", return_value=None):
                    worldqa._run(self.ctx, st, result, walk_seconds=0, idle_seconds=0, screenshots=False, run_dir=self.base)
                self.assertEqual((1, "GAME_NOT_LAUNCHED", 2, [77], {77}, stop_ok), (popen.call_count, result["reason"], state["stops"], result["evidence"]["late_game_pids"], self.ctx._go_launch_budget.game_pids, result["game_closed"]))
                mo2.wait.assert_called_once_with(timeout=10)
                if not stop_ok:
                    self.assertIn("Skyrim still running", result["evidence"]["cleanup_error"])
        rows, rec, stop = iter([ValueError("tasklist transient"), {99}, {99}, set()]), mock.Mock(events=[]), FakeStop()
        rec.is_front.side_effect = [True, False]
        rec.wait.return_value = {"back": True, "failure": None, "event": {}}
        g = stability.PlayFocusGuardian(99, recovery=rec, pids=lambda: next(rows), stamp=lambda: 12.5)
        g._stop, out = stop, io.StringIO()
        with mock.patch.object(stability, "stop_owned_skyrim") as term, contextlib.redirect_stdout(out):
            g.run()
            term.assert_not_called()
        ev = g.evidence()
        self.assertEqual(("GAME_EXITED", 1, 0, 1, [2.0, 2.0, 2.0], 1), (ev["status"], ev["error_count"], ev["consecutive_errors"], out.getvalue().count("[play] guardian warning"), stop.waits, rec.wait.call_count))
        rec.wait.assert_called_once_with(check=mock.ANY, phase="play", limit_s=stability.FocusRecovery.RETURN_SECONDS, stamp=g._stamp)
        failures, rec2, stop2 = iter([ValueError("e1"), subprocess.TimeoutExpired("tasklist", 15), OSError("denied"), RuntimeError("poll"), ValueError("e1")]), mock.Mock(events=[]), FakeStop()
        g2 = stability.PlayFocusGuardian(99, recovery=rec2, pids=lambda: next(failures))
        g2._stop, out2 = stop2, io.StringIO()
        with mock.patch.object(stability, "stop_owned_skyrim") as term2, contextlib.redirect_stdout(out2):
            g2.run()
            term2.assert_not_called()
        ev2 = g2.evidence()
        self.assertEqual(("STOPPED_AFTER_ERRORS", 5, 5, 5, [2.0] * 4, 5), (ev2["status"], ev2["error_count"], ev2["consecutive_errors"], len(ev2["errors"]), stop2.waits, out2.getvalue().count("[play] guardian warning")))
        rec2.wait.assert_not_called()
        self.assertIn("owner's game left running", out2.getvalue())
        rows3, rec3, stop3 = iter([ValueError("s")] * 4 + [{99}] + [subprocess.TimeoutExpired("tasklist", 15)] * 4 + [set()]), mock.Mock(events=[]), mock.Mock()
        rec3.is_front.return_value, stop3.is_set.return_value = True, False
        g3 = stability.PlayFocusGuardian(99, recovery=rec3, pids=lambda: next(rows3))
        g3._stop = stop3
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(stability, "stop_owned_skyrim") as term3:
            g3.run()
            term3.assert_not_called()
        self.assertEqual(("GAME_EXITED", 8, 4, 1, 2.0), (g3.evidence()["status"], g3.evidence()["error_count"], g3.evidence()["consecutive_errors"], rec3.is_front.call_count, g3.evidence()["poll_seconds"]))
        for ending, expected, errs in (("STOPPED_BY_CALLER", "RUNNING_UNTIL_GAME_EXIT", 1), ("STOPPED_AFTER_ERRORS", "STOPPED_AFTER_ERRORS", 5)):
            with self.subTest(ending=ending):
                self.setUp()
                grep = {"status": ending, "error_count": errs, "consecutive_errors": 5 if errs == 5 else 0, "errors": ["ValueError: fake tasklist"] * errs, "poll_seconds": 2.0}
                outcome = self._fake_play_with_pid_frames([set(), {99}, {99}, set()], guardian_report=grep)
                outcome["stopped"].assert_not_called()
                self.assertEqual(expected, outcome["launch"]["play_supervision"]["guardian"]["status"])
                self.args.play = True
                self.ctx._go_report, self.ctx._go_report_writable = modops._go_verify_record(self.args), True
                @modops._record_go_verification
                def fake_go(args):
                    args._go_receipt_context = self.ctx
                    with mock.patch.object(modops, "launch", return_value=True):
                        return modops.run_one_game_stage(self.ctx, args, [])
                self.assertEqual(0, fake_go(self.args))
                saved = modops.load_json(self.ctx.profile_dir / "modops-verify.json")
                self.assertEqual(("modops.verify.v1", "PLAY_COMPLETE", "GAME_EXITED", expected, errs, 5 if errs == 5 else 0, errs), (saved["schema"], saved["result"], saved["play_supervision"]["status"], saved["play_supervision"]["guardian"]["status"], saved["play_supervision"]["guardian"]["error_count"], saved["play_supervision"]["guardian"]["consecutive_errors"], len(saved["play_supervision"]["guardian"]["errors"])))
        self.setUp()
        clock, budget, st = FakeClock(), self.ctx._go_launch_budget, mock.Mock()
        budget.claim()
        budget.observe({49584})
        st.skyrim_pids.side_effect = [{49584}, {49584}, set()]
        st.stop_owned_skyrim.side_effect = AssertionError("dying PID is not late")
        r1 = worldqa.await_go_skyrim_close(self.ctx, st, set(), launched_pid=49584, clock=clock.now, sleep=clock.sleep)
        self.assertEqual((True, [], [], [], 3, [0.5, 0.5], {49584}), (r1["game_closed"], r1["late_game_pids"], r1["remaining_pids"], r1["errors"], r1["polls"], clock.intervals, budget.game_pids))
        st.stop_owned_skyrim.assert_not_called()
        self.setUp()
        c2, b2, st2 = FakeClock(), self.ctx._go_launch_budget, mock.Mock()
        b2.claim()
        b2.observe({49584})
        st2.skyrim_pids.side_effect = [{49584, 50000}, {49584}, set()]
        r2 = worldqa.await_go_skyrim_close(self.ctx, st2, set(), launched_pid=49584, clock=c2.now, sleep=c2.sleep)
        self.assertTrue((r2["game_closed"], r2["late_game_pids"], r2["remaining_pids"]) == (True, [50000], []) and any("budget violation" in e for e in r2["errors"]))
        st2.stop_owned_skyrim.assert_called_once_with(set())
        self.setUp()
        c3, b3, st3 = FakeClock(), self.ctx._go_launch_budget, mock.Mock()
        b3.claim()
        b3.observe({49584})
        st3.skyrim_pids.return_value = {49584}
        r3 = worldqa.await_go_skyrim_close(self.ctx, st3, set(), launched_pid=49584, timeout_s=1.0, clock=c3.now, sleep=c3.sleep)
        self.assertEqual((False, [49584], [], 3, 1.0), (r3["game_closed"], r3["remaining_pids"], r3["late_game_pids"], r3["polls"], r3["wait_seconds"]))
        st3.stop_owned_skyrim.assert_not_called()
        self.setUp()
        world = self.world()
        world["ime"] = {"status": "IME_UNVERIFIED", "method": "WM_IME_CONTROL_TIMEOUT", "after": None, "error": "TimeoutError: message pump busy", "attempt_count": 3, "attempts": [{"phase": p, "status": "IME_UNVERIFIED"} for p in ("loading", "menu_settled", "arrival")]}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code, error, _run, pruned, _ = self.invoke(world)
        self.assertEqual((0, None, "VERIFY_PASS", world["ime"]), (code, error, self.ctx._go_report["result"], self.ctx._go_report["ime"]))
        pruned.assert_called_once()
        ime_lines = [l for l in out.getvalue().splitlines() if l.startswith("[ime] ")]
        self.assertTrue(len(ime_lines) == 1 and "IME_UNVERIFIED" in ime_lines[0] and "attempts=3" in ime_lines[0] and "TimeoutError" in ime_lines[0])
