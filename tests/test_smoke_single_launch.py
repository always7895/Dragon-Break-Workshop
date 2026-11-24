"""One-SKSE-request go contract, all launches/PIDs/Win32 are synthetic."""
import argparse
import contextlib
import io
import json
import pathlib
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_worldqa as worldqa
import modops_stability as stability


class SingleLaunchSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.catalog([])
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_report = modops._go_verify_record(argparse.Namespace(
            play=False, no_world_qa=False))
        self.args.play = False
        self.args.no_world_qa = False
        self.args.world_review = False
        self.args.no_world_review = False
        self.args.launch_timeout = 180
        self.popen = mock.Mock(side_effect=AssertionError("a real game must not launch"))
        self.backup = self.ctx.backup / "saves-one"
        self.backup.mkdir(parents=True, exist_ok=True)
        (self.backup / "manifest.json").write_text(
            json.dumps({"schema": "modops.minimal-save-backup.v1", "count": 0}),
            encoding="utf-8")
        self.ctx._go_launch_budget.backup = self.backup

    def world(self, *, status="PASS", startup="PASS", restored=True, closed=True):
        return {"status": status, "reason": "WORLD_PASS" if status == "PASS" else
                ("NEW_CRASH_LOG" if status == "CRASH" else "WORLD_UNCALIBRATED"),
                "startup": {"status": startup, "reason": "STARTUP_PASS" if startup == "PASS" else "MAIN_MENU_TIMEOUT"},
                "profile_restored": restored, "game_closed": closed,
                "evidence": {"focus_incidents": [{"action": "natural"}]},
                "ime": {"status": "IME_CLOSED"}, "attempts": [
                    {"mode": "coc_on_load", "reason": status}]}

    def invoke(self, world, *, review=False):
        calls = []
        def one_world(ctx, **kwargs):
            calls.append(kwargs)
            self.assertTrue((self.backup / "manifest.json").is_file())
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return world
        with mock.patch.object(worldqa, "world_qa", side_effect=one_world) as run, \
             mock.patch.object(modops, "launch",
                               side_effect=AssertionError("extra final game launch")), \
             mock.patch.object(modops, "prune") as pruning, \
             mock.patch.object(worldqa, "advisor_wanted", return_value=review):
            try:
                code = modops.run_one_game_stage(self.ctx, self.args, [])
                error = None
            except modops.ModopsError as exc:
                code, error = 1, str(exc)
        return code, error, run, pruning, calls

    def test_default_verify_pass_one_qa_launch_only_then_prune(self):
        code, error, run, prune, calls = self.invoke(self.world())
        self.assertEqual((0, None), (code, error))
        run.assert_called_once()
        prune.assert_called_once()
        self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)
        self.assertEqual({4242}, self.ctx._go_launch_budget.game_pids)
        self.assertEqual("VERIFY_PASS", self.ctx._go_report["result"])
        self.assertEqual("NOT_RUN_SINGLE_LAUNCH", self.ctx._go_report["menu_only_soak"])
        self.assertEqual("NOT_RUN_IN_VERIFY", self.ctx._go_report["plain_profile_boot"])
        self.assertTrue(self.ctx._go_report["profile_restored"])
        self.assertTrue(self.ctx._go_report["game_closed"])
        self.assertEqual("IME_CLOSED", self.ctx._go_report["ime"]["status"])
        self.assertFalse(calls[0]["review"])

    def test_s7_gate_refuses_a_pass_when_a_wer_clone_was_recorded(self):
        def one_world(ctx, **kwargs):
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            ctx._go_launch_budget.wer_clones.append({"pid": 5555, "parent": 4242, "creation": None})
            return self.world()
        with mock.patch.object(worldqa, "world_qa", side_effect=one_world),              mock.patch.object(modops, "launch", side_effect=AssertionError("extra launch")),              mock.patch.object(modops, "prune") as pruning,              mock.patch.object(worldqa, "advisor_wanted", return_value=False):
            try:
                code = modops.run_one_game_stage(self.ctx, self.args, [])
            except modops.ModopsError:
                code = 1
        self.assertEqual(1, code)
        self.assertEqual("VERIFY_UNVERIFIED", self.ctx._go_report["result"])
        pruning.assert_not_called()

    def test_unverified_and_pass_unattended_never_prune_or_boot_again(self):
        for status in ("UNVERIFIED", "PASS_UNATTENDED"):
            with self.subTest(status=status):
                self.setUp()
                code, error, run, pruning, _ = self.invoke(self.world(status=status))
                self.assertEqual(1, code)
                self.assertEqual("VERIFY_UNVERIFIED", self.ctx._go_report["result"])
                self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)
                run.assert_called_once()
                pruning.assert_not_called()

    def test_crash_never_autoretries_and_names_failure(self):
        code, error, run, pruning, _ = self.invoke(self.world(status="CRASH"))
        self.assertEqual(1, code)
        self.assertIn("NEW_CRASH_LOG", error)
        self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)
        run.assert_called_once()
        pruning.assert_not_called()

    def test_startup_restore_close_each_block_verify_and_prune(self):
        for variant in ("startup", "restore", "close"):
            with self.subTest(variant=variant):
                self.setUp()
                kwargs = {"startup": "STARTUP_UNVERIFIED"} if variant == "startup" else (
                    {"restored": False} if variant == "restore" else {"closed": False})
                code, _, run, pruning, _ = self.invoke(self.world(**kwargs))
                self.assertEqual(1, code)
                self.assertEqual("VERIFY_UNVERIFIED", self.ctx._go_report["result"])
                run.assert_called_once()
                pruning.assert_not_called()

    def test_explicit_world_review_opt_in_and_no_review_priority(self):
        code, _, _, _, calls = self.invoke(self.world(), review=True)
        self.assertEqual(0, code)
        self.assertTrue(calls[0]["review"])
        self.assertTrue(self.ctx._go_report["advisor_enabled"])
        self.assertFalse(worldqa.advisor_wanted(self.ctx, argparse.Namespace(
            world_review=True, no_world_review=True)))


    def test_single_plain_boot_modes_never_coc_or_prune(self):
        for mode in ("PLAY", "BOOT_ONLY"):
            with self.subTest(mode=mode):
                self.setUp()
                self.args.play = mode == "PLAY"
                self.args.no_world_qa = mode != "PLAY"
                self.ctx._go_report = modops._go_verify_record(self.args)
                calls = []
                def fake_launch(ctx, **kwargs):
                    calls.append(kwargs)
                    self.assertTrue((self.backup / "manifest.json").is_file())
                    modops.game_launch_claim(ctx)
                    modops.game_pid_observed(ctx, {4242})
                    ctx._last_game_launch = {
                        "booted": True, "game_closed": True,
                        "ime": {"status": "IME_CLOSED"} if mode == "PLAY"
                        else {"status": "IME_UNVERIFIED"},
                        "focus_incidents": [{"phase": "play"}] if mode == "PLAY" else []}
                    return True
                with mock.patch.object(modops, "launch", side_effect=fake_launch), \
                     mock.patch.object(worldqa, "world_qa",
                                       side_effect=AssertionError("must not COC")), \
                     mock.patch.object(modops, "prune") as prune:
                    self.assertEqual(0, modops.run_one_game_stage(
                        self.ctx, self.args, []))
                self.assertEqual(1, len(calls))
                self.assertEqual(mode == "PLAY", calls[0]["keep_open"])
                self.assertEqual(mode == "PLAY", calls[0]["play_session"])
                prune.assert_not_called()
                self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)
                self.assertEqual("PASS", self.ctx._go_report["plain_profile_boot"])
                self.assertEqual("PLAY_COMPLETE" if mode == "PLAY" else "BOOT_ONLY_PASS",
                                 self.ctx._go_report["result"])

    def test_budget_denies_any_second_request_or_second_new_pid(self):
        budget = self.ctx._go_launch_budget
        budget.claim()
        with self.assertRaisesRegex(modops.ModopsError, "second SKSE"):
            budget.claim()
        budget.observe({4242})
        with self.assertRaisesRegex(modops.ModopsError, "multiple Skyrim"):
            budget.observe({4243})
        self.assertEqual(1, budget.launch_attempts)

    def test_no_backup_preflight_refuses_with_zero_game_launches(self):
        budget = self.ctx._go_launch_budget
        budget.backup = None
        with self.assertRaisesRegex(modops.ModopsError, "backup"):
            modops.game_launch_claim(self.ctx)
        self.assertEqual(0, budget.launch_attempts)
        self.assertEqual(set(), budget.game_pids)
        self.popen.assert_not_called()

    def test_world_qa_makes_exactly_one_backup_before_fake_popen(self):
        self.ctx._go_launch_budget.backup = None
        seen = []
        def fake_probe(ctx, *, holder, **kwargs):
            receipt = ctx._go_launch_budget.backup
            self.assertTrue((receipt / "manifest.json").is_file())
            seen.append("backup_checked")
            modops.game_launch_claim(ctx)  # where the single Popen would occur
            seen.append("popen")
            modops.game_pid_observed(ctx, {4242})
            return self.world()
        with mock.patch.object(worldqa, "live_world_probe", side_effect=fake_probe), \
             mock.patch.object(modops.subprocess, "Popen",
                               side_effect=AssertionError("no real MO2/Game")):
            worldqa.world_qa(self.ctx, review=False)
        self.assertEqual(["backup_checked", "popen"], seen)
        self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)
        self.assertTrue(self.ctx._go_launch_budget.backup.exists())
        receipts = [x for x in self.ctx.backup.glob("saves-*/manifest.json")
                    if x.parent != self.backup]  # initial synthetic budget fixture
        self.assertEqual(1, len(receipts))

    def test_qa_tool_setup_refusal_has_zero_actual_launch_requests(self):
        self.ctx._go_launch_budget.backup = None
        with mock.patch.object(worldqa, "mo2_running", return_value=False), \
             mock.patch.object(worldqa, "ensure_qa_mod",
                               side_effect=worldqa.QaToolError("synthetic missing pin")), \
             mock.patch.object(modops.subprocess, "Popen",
                               side_effect=AssertionError("must not launch")):
            world = worldqa.world_qa(self.ctx)
        self.assertEqual("QA_TOOL_REFUSED", world["reason"])
        self.assertEqual(0, self.ctx._go_launch_budget.launch_attempts)
        self.assertEqual([], sorted(self.ctx._go_launch_budget.game_pids))

    def test_catalogue_advisor_off_by_default_and_flags_still_override(self):
        real = modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")
        self.assertIs(False, real["world_qa"]["advisor"])
        self.catalog([])
        import argparse
        self.assertFalse(worldqa.advisor_wanted(self.ctx, argparse.Namespace(
            world_review=False, no_world_review=False)))
        self.assertTrue(worldqa.advisor_wanted(self.ctx, argparse.Namespace(
            world_review=True, no_world_review=False)))
        self.assertFalse(worldqa.advisor_wanted(self.ctx, argparse.Namespace(
            world_review=True, no_world_review=True)))


    def test_real_launch_wiring_is_fake_process_only_play_guardian_and_ime(self):
        class Clock:
            t = 0.0
            def monotonic(self):
                self.t += 31.0
                return self.t
            def sleep(self, seconds):
                self.t += seconds
        clock = Clock()
        pids = iter((set(), {99}, {99}, {99}, {99}, set()))
        guardian = mock.Mock()
        guardian.start.return_value = guardian
        guardian.stop.return_value = [{"phase": "play", "lost_t": 5.0, "back_t": 6.0}]
        ime = mock.Mock()
        ime.last = {"status": "IME_CLOSED", "pid": 99}
        ime.ensure.return_value = dict(ime.last)
        with mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(stability, "skyrim_pids",
                               side_effect=lambda: next(pids, set())), \
             mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(stability, "stop_owned_skyrim",
                               side_effect=AssertionError("play must not terminate game")), \
             mock.patch.object(stability, "_skyrim_hwnd", return_value=199), \
             mock.patch.object(stability, "PlayFocusGuardian", return_value=guardian) as factory, \
             mock.patch("modops_ime.GameImeGuard", return_value=ime) as ime_factory, \
             mock.patch.object(modops.subprocess, "Popen") as popen, \
             mock.patch.object(modops.time, "monotonic", side_effect=clock.monotonic), \
             mock.patch.object(modops.time, "sleep", side_effect=clock.sleep), \
             mock.patch.object(worldqa, "live_world_probe",
                               side_effect=AssertionError("plain PLAY cannot COC")):
            popen.return_value.poll.return_value = 0
            self.assertTrue(modops.launch(self.ctx, keep_open=True, play_session=True))
        self.assertEqual(1, popen.call_count)
        self.assertIn("moshortcut://:SKSE", popen.call_args.args[0])
        factory.assert_called_once()
        self.assertEqual(99, factory.call_args.args[0])
        self.assertGreaterEqual(factory.call_args.kwargs["stamp"](), 0)
        guardian.start.assert_called_once()
        guardian.stop.assert_called_once()
        ime_factory.assert_called_once_with(99)
        self.assertTrue(ime.ensure.called)
        self.assertTrue(self.ctx._last_game_launch["game_closed"])
        self.assertEqual("IME_CLOSED", self.ctx._last_game_launch["ime"]["status"])
        self.assertEqual("play", self.ctx._last_game_launch["focus_incidents"][0]["phase"])
        self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)
        self.assertEqual({99}, self.ctx._go_launch_budget.game_pids)

    def test_plain_boot_only_closes_and_does_not_create_play_guardian(self):
        class Clock:
            t = 0
            def monotonic(self):
                self.t += 31
                return self.t
            def sleep(self, seconds):
                self.t += seconds
        clock = Clock()
        pids = iter((set(), {99}, {99}, set()))
        with mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(stability, "skyrim_pids",
                               side_effect=lambda: next(pids, set())), \
             mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(stability, "stop_owned_skyrim") as stop, \
             mock.patch.object(stability, "PlayFocusGuardian",
                               side_effect=AssertionError("boot-only no guardian")), \
             mock.patch.object(modops.subprocess, "Popen") as popen, \
             mock.patch.object(modops.time, "monotonic", side_effect=clock.monotonic), \
             mock.patch.object(modops.time, "sleep", side_effect=clock.sleep):
            popen.return_value.poll.return_value = 0
            self.assertTrue(modops.launch(self.ctx, keep_open=False))
        self.assertEqual(1, popen.call_count)
        stop.assert_called_once_with(set())
        self.assertTrue(self.ctx._last_game_launch["booted"])
        self.assertTrue(self.ctx._last_game_launch["game_closed"])
        self.assertEqual(1, self.ctx._go_launch_budget.launch_attempts)



    def _fake_play_with_pid_frames(self, frames, *, crash=None, guardian_report=None):
        """All process/clock/guardian/IME calls fake; never foreground the OS."""
        class Clock:
            t = 0.0
            intervals = []
            def monotonic(self):
                self.t += 31.0
                return self.t
            def sleep(self, seconds):
                self.intervals.append(seconds)
                self.t += seconds

        clock = Clock()
        frame_iter = iter(frames)

        def pids():
            row = next(frame_iter, set())
            if isinstance(row, BaseException):
                raise row
            return set(row)

        guardian = mock.Mock()
        guardian.start.return_value = guardian
        guardian.stop.return_value = [{"phase": "play", "lost_t": 4.5}]
        guardian.evidence.return_value = guardian_report
        ime = mock.Mock()
        ime.last = {"status": "IME_CLOSED", "pid": 99}
        ime.ensure.return_value = dict(ime.last)
        output = io.StringIO()
        with contextlib.redirect_stdout(output), \
             mock.patch.object(modops, "skyrim_running", return_value=False), \
             mock.patch.object(stability, "skyrim_pids", side_effect=pids), \
             mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(stability, "stop_owned_skyrim") as stopped, \
             mock.patch.object(stability, "_skyrim_hwnd", return_value=199), \
             mock.patch.object(stability, "PlayFocusGuardian", return_value=guardian) as guardian_class, \
             mock.patch("modops_ime.GameImeGuard", return_value=ime), \
             mock.patch.object(stability, "latest_crash", return_value=crash) as crash_reader, \
             mock.patch.object(modops.subprocess, "Popen") as popen, \
             mock.patch.object(modops.time, "monotonic", side_effect=clock.monotonic), \
             mock.patch.object(modops.time, "sleep", side_effect=clock.sleep):
            popen.return_value.poll.return_value = 0
            result = modops.launch(self.ctx, keep_open=True, play_session=True)
        self.assertEqual(1, popen.call_count)
        self.assertTrue(result)
        guardian.start.assert_called_once()
        guardian.stop.assert_called_once()
        guardian_class.assert_called_once()
        crash_reader.assert_called_once()
        return {"launch": self.ctx._last_game_launch, "stopped": stopped,
                "output": output.getvalue(), "clock": clock}

    def test_g1_play_p1_five_tasklist_failures_detach_without_killing(self):
        frames = ([set(), {99}, {99}] +
                  [ValueError("synthetic tasklist transient failure")] * 5)
        outcome = self._fake_play_with_pid_frames(frames)
        outcome["stopped"].assert_not_called()
        data = outcome["launch"]
        self.assertTrue(data["booted"])
        self.assertIsNone(data["game_closed"])
        self.assertEqual("DETACHED_AFTER_ERRORS", data["play_supervision"]["status"])
        self.assertEqual(5, data["play_supervision"]["consecutive_errors"])
        self.assertEqual(5, len(data["play_supervision"]["errors"]))
        self.assertEqual(5, outcome["output"].count("[play] supervision warning"))
        self.assertIn("owner's game left running", outcome["output"])
        self.assertEqual({99}, self.ctx._go_launch_budget.game_pids)
        self.assertEqual([2, 2, 2, 2, 2], outcome["clock"].intervals[-5:])

    def test_g1_transient_timeout_retries_then_recovers_and_exits(self):
        frames = ([set(), {99}, {99},
                   __import__("subprocess").TimeoutExpired("tasklist", 15),
                   {99}, ValueError("one more failure"), {99}, set()])
        outcome = self._fake_play_with_pid_frames(frames)
        outcome["stopped"].assert_not_called()
        data = outcome["launch"]
        self.assertEqual("GAME_EXITED", data["play_supervision"]["status"])
        self.assertEqual(0, data["play_supervision"]["consecutive_errors"])
        self.assertEqual(2, len(data["play_supervision"]["errors"]))
        self.assertTrue(data["game_closed"])
        self.assertEqual(2, outcome["output"].count("[play] supervision warning"))

    def test_g1_second_pid_in_play_is_recorded_not_killed(self):
        outcome = self._fake_play_with_pid_frames([
            set(), {99}, {99}, {99, 100}, {100}])
        outcome["stopped"].assert_not_called()
        data = outcome["launch"]
        self.assertEqual([100], data["extra_game_pids"])
        self.assertFalse(data["game_closed"])
        self.assertEqual("DETACHED_OTHER_PIDS", data["play_supervision"]["status"])
        self.assertIn("additional Skyrim PID(s)", outcome["output"])
        self.assertEqual({99}, self.ctx._go_launch_budget.game_pids)

    def test_n3_play_crash_log_is_preserved_in_verify_receipt(self):
        crash = {"log": "crash-new.log", "mtime": 12345.0,
                 "suspects": {"modules": ["Example.dll"]}}
        outcome = self._fake_play_with_pid_frames([set(), {99}, {99}, set()],
                                                  crash=crash)
        outcome["stopped"].assert_not_called()
        self.assertEqual(crash, outcome["launch"]["crash"])
        self.args.play = True
        self.ctx._go_report = modops._go_verify_record(self.args)
        with mock.patch.object(modops, "launch", return_value=True):
            self.assertEqual(0, modops.run_one_game_stage(self.ctx, self.args, []))
        report = self.ctx._go_report
        self.assertEqual("PLAY_COMPLETE", report["result"])
        self.assertEqual(crash, report["crash"])
        self.assertEqual("GAME_EXITED", report["play_supervision"]["status"])

    def test_n4_play_guardian_and_supervisor_use_two_second_poll(self):
        self.assertEqual(2.0, stability.PlayFocusGuardian(
            99, recovery=mock.Mock(), pids=lambda: set())._poll)
        outcome = self._fake_play_with_pid_frames([set(), {99}, {99}, {99}, set()])
        self.assertNotIn(0.5, outcome["clock"].intervals)
        self.assertIn(2, outcome["clock"].intervals)

    def test_g2_success_emits_one_launcher_booted_after_prune(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code, error, _run, prune, _calls = self.invoke(self.world())
        self.assertEqual((0, None), (code, error))
        prune.assert_called_once()
        lines = output.getvalue().splitlines()
        token = "[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)"
        self.assertEqual([token], [line for line in lines if line.startswith("[launch] BOOTED")])
        self.assertLess(next(i for i, line in enumerate(lines) if line.startswith("[prune]")),
                        lines.index(token))

    def test_g2_failures_never_emit_launcher_booted_even_if_prune_fails(self):
        token = "[launch] BOOTED"
        for row in (self.world(status="CRASH"), self.world(status="UNVERIFIED"),
                    self.world(status="PASS_UNATTENDED"),
                    self.world(startup="STARTUP_UNVERIFIED"),
                    self.world(restored=False), self.world(closed=False)):
            with self.subTest(reason=row["reason"], status=row["status"]):
                self.setUp()
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.invoke(row)
                self.assertNotIn(token, output.getvalue())
        self.setUp()
        output = io.StringIO()
        with mock.patch.object(worldqa, "world_qa", side_effect=lambda ctx, **_kw: (
                 modops.game_launch_claim(ctx),
                 modops.game_pid_observed(ctx, {4242}), self.world())[2]), \
             mock.patch.object(modops, "prune", side_effect=OSError("synthetic disk error")), \
             mock.patch.object(worldqa, "advisor_wanted", return_value=False), \
             contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(OSError, "synthetic disk error"):
                modops.run_one_game_stage(self.ctx, self.args, [])
        self.assertNotIn(token, output.getvalue())

    def test_n2_obsolete_go_options_rejected_before_context(self):
        argv = ["go", "--profile", "Smoke"]
        for deprecated in (["--qa-save", "QA.ess"], ["--soak-minutes", "6"]):
            with self.subTest(flag=deprecated[0]), \
                 mock.patch.object(modops, "Context",
                                   side_effect=AssertionError("pipeline must not start")), \
                 contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(1, modops.main(argv + deprecated))
                self.assertIn("obsolete", stderr.getvalue())

    def test_n1_late_skyrim_after_mo2_wait_is_rechecked_and_cleaned(self):
        class Clock:
            n = 0
            def monotonic(self):
                self.n += 50
                return self.n
        for stop_succeeds in (True, False):
            with self.subTest(stop_succeeds=stop_succeeds):
                self.setUp()
                state = {"late": False, "stops": 0}
                st = mock.Mock()
                st.skyrim_pids.side_effect = (
                    lambda: {77} if state["late"] else set())
                st.latest_crash.return_value = None

                def stop_owned(original):
                    self.assertEqual(set(), original)
                    state["stops"] += 1
                    if state["stops"] == 2 and stop_succeeds:
                        state["late"] = False
                    return [77] if state["stops"] == 2 and stop_succeeds else []

                st.stop_owned_skyrim.side_effect = stop_owned
                mo2 = mock.Mock()
                mo2.poll.return_value = None
                mo2.wait.side_effect = lambda timeout: state.update(late=True)
                clock = Clock()
                result = worldqa._base_result()
                with mock.patch.object(modops, "skyrim_running", return_value=False), \
                     mock.patch.object(worldqa.subprocess, "Popen", return_value=mo2) as popen, \
                     mock.patch.object(worldqa.time, "monotonic",
                                       side_effect=clock.monotonic), \
                     mock.patch.object(worldqa.time, "sleep", return_value=None):
                    worldqa._run(self.ctx, st, result, walk_seconds=0,
                                 idle_seconds=0, screenshots=False, run_dir=self.base)
                self.assertEqual(1, popen.call_count)
                self.assertEqual("GAME_NOT_LAUNCHED", result["reason"])
                self.assertEqual(2, state["stops"])
                mo2.wait.assert_called_once_with(timeout=10)
                self.assertEqual([77], result["evidence"]["late_game_pids"])
                self.assertEqual({77}, self.ctx._go_launch_budget.game_pids)
                self.assertEqual(stop_succeeds, result["game_closed"])
                if not stop_succeeds:
                    self.assertIn("Skyrim still running",
                                  result["evidence"]["cleanup_error"])

    def test_u1_one_guardian_pid_error_then_recovers_focus_later(self):
        # Synthetic PID stream and D4 mock: no desktop, process or game action.
        rows = iter([ValueError("tasklist transient"), {99}, {99}, set()])
        recovery = mock.Mock()
        recovery.events = []
        recovery.is_front.side_effect = [True, False]
        recovery.wait.return_value = {"back": True, "failure": None, "event": {}}
        waits = []

        class FakeStop:
            def is_set(self):
                return False
            def wait(self, seconds):
                waits.append(seconds)

        guardian = stability.PlayFocusGuardian(
            99, recovery=recovery, pids=lambda: next(rows),
            stamp=lambda: 12.5)
        guardian._stop = FakeStop()
        output = io.StringIO()
        with mock.patch.object(stability, "stop_owned_skyrim") as terminate, \
             contextlib.redirect_stdout(output):
            guardian.run()
            terminate.assert_not_called()
        evidence = guardian.evidence()
        self.assertEqual("GAME_EXITED", evidence["status"])
        self.assertEqual(1, evidence["error_count"])
        self.assertEqual(0, evidence["consecutive_errors"])
        self.assertEqual(1, output.getvalue().count("[play] guardian warning"))
        self.assertEqual([2.0, 2.0, 2.0], waits)
        self.assertEqual(1, recovery.wait.call_count)
        recovery.wait.assert_called_once_with(
            check=mock.ANY, phase="play",
            limit_s=stability.FocusRecovery.RETURN_SECONDS, stamp=guardian._stamp)

    def test_u1_five_consecutive_guardian_errors_stop_only_guardian(self):
        import subprocess
        failures = iter([
            ValueError("tasklist exit 1"),
            subprocess.TimeoutExpired("tasklist", 15),
            OSError("process denied"), RuntimeError("one poll failed"),
            ValueError("tasklist exit 1")])
        recovery = mock.Mock()
        recovery.events = []
        waits = []

        class FakeStop:
            def is_set(self):
                return False
            def wait(self, seconds):
                waits.append(seconds)

        guardian = stability.PlayFocusGuardian(
            99, recovery=recovery, pids=lambda: next(failures))
        guardian._stop = FakeStop()
        output = io.StringIO()
        with mock.patch.object(stability, "stop_owned_skyrim") as terminate, \
             contextlib.redirect_stdout(output):
            guardian.run()
            terminate.assert_not_called()
        evidence = guardian.evidence()
        self.assertEqual("STOPPED_AFTER_ERRORS", evidence["status"])
        self.assertEqual(5, evidence["error_count"])
        self.assertEqual(5, evidence["consecutive_errors"])
        self.assertEqual(5, len(evidence["errors"]))
        self.assertEqual([2.0] * 4, waits)
        recovery.wait.assert_not_called()
        self.assertEqual(5, output.getvalue().count("[play] guardian warning"))
        self.assertIn("owner's game left running", output.getvalue())

    def test_u1_one_good_poll_resets_four_errors_before_next_four(self):
        import subprocess
        rows = iter(
            [ValueError("synthetic") for _ in range(4)] +
            [{99}] +
            [subprocess.TimeoutExpired("tasklist", 15) for _ in range(4)] +
            [set()])
        recovery = mock.Mock()
        recovery.events = []
        recovery.is_front.return_value = True
        stop = mock.Mock()
        stop.is_set.return_value = False
        guardian = stability.PlayFocusGuardian(
            99, recovery=recovery, pids=lambda: next(rows))
        guardian._stop = stop
        with contextlib.redirect_stdout(io.StringIO()), \
             mock.patch.object(stability, "stop_owned_skyrim") as terminate:
            guardian.run()
            terminate.assert_not_called()
        self.assertEqual("GAME_EXITED", guardian.evidence()["status"])
        self.assertEqual(8, guardian.evidence()["error_count"])
        # The successful fifth poll reset the first four failures; otherwise
        # the next error would have triggered STOPPED_AFTER_ERRORS.
        self.assertEqual(4, guardian.evidence()["consecutive_errors"])
        self.assertEqual(1, recovery.is_front.call_count)
        self.assertEqual(2.0, guardian.evidence()["poll_seconds"])

    def test_u1_guardian_end_state_persists_in_play_verify_receipt(self):
        # Synthetic launcher / no actual game: exercise launch evidence mapping
        # and the existing modops-verify.json finally writer.
        for ending, expected, errors in (
                ("STOPPED_BY_CALLER", "RUNNING_UNTIL_GAME_EXIT", 1),
                ("STOPPED_AFTER_ERRORS", "STOPPED_AFTER_ERRORS", 5)):
            with self.subTest(ending=ending):
                self.setUp()
                guardian_report = {
                    "status": ending, "error_count": errors,
                    "consecutive_errors": 5 if errors == 5 else 0,
                    "errors": ["ValueError: fake tasklist"] * errors,
                    "poll_seconds": 2.0}
                outcome = self._fake_play_with_pid_frames(
                    [set(), {99}, {99}, set()],
                    guardian_report=guardian_report)
                outcome["stopped"].assert_not_called()
                self.assertEqual(expected,
                    outcome["launch"]["play_supervision"]["guardian"]["status"])
                self.args.play = True
                self.ctx._go_report = modops._go_verify_record(self.args)
                self.ctx._go_report_writable = True

                @modops._record_go_verification
                def fake_go(args):
                    args._go_receipt_context = self.ctx
                    with mock.patch.object(modops, "launch", return_value=True):
                        return modops.run_one_game_stage(self.ctx, args, [])

                self.assertEqual(0, fake_go(self.args))
                saved = modops.load_json(
                    self.ctx.profile_dir / "modops-verify.json")
                self.assertEqual("modops.verify.v1", saved["schema"])
                self.assertEqual("PLAY_COMPLETE", saved["result"])
                self.assertEqual("GAME_EXITED", saved["play_supervision"]["status"])
                guardian = saved["play_supervision"]["guardian"]
                self.assertEqual(expected, guardian["status"])
                self.assertEqual(errors, guardian["error_count"])
                self.assertEqual(5 if errors == 5 else 0,
                                 guardian["consecutive_errors"])
                self.assertEqual(errors, len(guardian["errors"]))

    def test_t3_dying_launched_pid_clears_after_two_polls_not_late(self):
        class Clock:
            t = 0.0
            waits = []
            def now(self):
                return self.t
            def sleep(self, seconds):
                self.waits.append(seconds)
                self.t += seconds
        clock = Clock()
        budget = self.ctx._go_launch_budget
        budget.claim()
        budget.observe({49584})
        st = mock.Mock()
        st.skyrim_pids.side_effect = [{49584}, {49584}, set()]
        st.stop_owned_skyrim.side_effect = AssertionError(
            "the dying original game PID is not a new late launch")
        result = worldqa.await_go_skyrim_close(
            self.ctx, st, set(), launched_pid=49584,
            clock=clock.now, sleep=clock.sleep)
        self.assertTrue(result["game_closed"])
        self.assertEqual([], result["late_game_pids"])
        self.assertEqual([], result["remaining_pids"])
        self.assertEqual([], result["errors"])
        self.assertEqual(3, result["polls"])
        self.assertEqual([0.5, 0.5], clock.waits)
        st.stop_owned_skyrim.assert_not_called()
        self.assertEqual({49584}, budget.game_pids)

    def test_t3_real_second_pid_classified_late_and_budget_violation(self):
        class Clock:
            t = 0.0
            def now(self):
                return self.t
            def sleep(self, seconds):
                self.t += seconds
        clock = Clock()
        budget = self.ctx._go_launch_budget
        budget.claim()
        budget.observe({49584})
        st = mock.Mock()
        st.skyrim_pids.side_effect = [{49584, 50000}, {49584}, set()]
        result = worldqa.await_go_skyrim_close(
            self.ctx, st, set(), launched_pid=49584,
            clock=clock.now, sleep=clock.sleep)
        self.assertTrue(result["game_closed"])
        self.assertEqual([50000], result["late_game_pids"])
        self.assertEqual([], result["remaining_pids"])
        self.assertTrue(any("budget violation" in e for e in result["errors"]))
        st.stop_owned_skyrim.assert_called_once_with(set())

    def test_t3_one_owned_pid_survives_deadline_and_stays_unclosed(self):
        class Clock:
            t = 0.0
            def now(self):
                return self.t
            def sleep(self, seconds):
                self.t += seconds
        clock = Clock()
        budget = self.ctx._go_launch_budget
        budget.claim()
        budget.observe({49584})
        st = mock.Mock()
        st.skyrim_pids.return_value = {49584}
        result = worldqa.await_go_skyrim_close(
            self.ctx, st, set(), launched_pid=49584,
            timeout_s=1.0, clock=clock.now, sleep=clock.sleep)
        self.assertFalse(result["game_closed"])
        self.assertEqual([49584], result["remaining_pids"])
        self.assertEqual([], result["late_game_pids"])
        self.assertEqual(3, result["polls"])
        self.assertEqual(1.0, result["wait_seconds"])
        st.stop_owned_skyrim.assert_not_called()

    def test_t3_ime_unverified_is_reported_but_not_verify_pass_veto(self):
        world = self.world()
        world["ime"] = {
            "status": "IME_UNVERIFIED",
            "method": "WM_IME_CONTROL_TIMEOUT", "after": None,
            "error": "TimeoutError: message pump busy",
            "attempt_count": 3,
            "attempts": [{"phase": "loading", "status": "IME_UNVERIFIED"},
                         {"phase": "menu_settled", "status": "IME_UNVERIFIED"},
                         {"phase": "arrival", "status": "IME_UNVERIFIED"}]}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code, error, run, pruned, _calls = self.invoke(world)
        self.assertEqual((0, None), (code, error))
        pruned.assert_called_once()
        self.assertEqual("VERIFY_PASS", self.ctx._go_report["result"])
        self.assertEqual(world["ime"], self.ctx._go_report["ime"])
        ime_lines = [line for line in output.getvalue().splitlines()
                     if line.startswith("[ime] ")]
        self.assertEqual(1, len(ime_lines))
        self.assertIn("IME_UNVERIFIED", ime_lines[0])
        self.assertIn("attempts=3", ime_lines[0])
        self.assertIn("TimeoutError", ime_lines[0])

