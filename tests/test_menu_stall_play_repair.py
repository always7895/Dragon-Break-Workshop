"""Offline menu-stall and PLAY crash-safety regressions; no real launch."""
import contextlib
import copy
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import modops
import modops_autodebug as ad
import modops_stability as stability
import modops_worldqa as wq


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1762000000.0 + self.now

    def sleep(self, seconds):
        self.now += seconds


class MenuStallFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ctx = SimpleNamespace(
            mo2=root / "MO2", game=root / "game", ini=root / "ini",
            profile="Smoke", profile_dir=root / "profile",
            backup=root / "backups", _go_launch_budget=None)
        for folder in (self.ctx.mo2, self.ctx.game, self.ctx.ini,
                       self.ctx.profile_dir, self.ctx.backup):
            folder.mkdir(parents=True)

    def simulate(self, screen="menu", *, signal=False):
        clock = Clock()
        game = {"started": False}
        sent = []
        shots = []
        cpu = {"value": 0}

        class Watch:
            done = False
            def __init__(self, *args):
                pass
            def poll(self):
                return False
            def evidence(self):
                return {"done": False, "events": []}

        class Sender:
            sent = 0
            _last_injected_tick = None
            def __init__(self, _pid):
                pass
            def guard(self):
                pass
            def key(self, name):
                self.sent += 1
                sent.append(name)
                if name == "Enter":
                    game["resend"] = True

        class Ime:
            def __init__(self, pid):
                self.last = {"status": "IME_CLOSED", "pid": pid}
            def ensure(self, **kwargs):
                return dict(self.last)

        def process_cpu(*args):
            cpu["value"] += 4
            return float(cpu["value"])

        def screenshot(pid, path, **kwargs):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"offline-fake")
            shots.append(path)
            return {"path": str(path), "size": [64, 36], "image": {
                "mean_luma": 40, "spread_luma": 20,
                "grid_size": [16, 9], "grid": [40] * 144}}

        def activity(ctx, since, *, coc_at=None):
            if signal and game.get("resend") and clock.now >= 150:
                return {"signal": "papyrus_activity", "verified": False,
                        "coc_at": coc_at, "burst_at": coc_at + 3,
                        "burst_lines": 40, "followup_at": coc_at + 25,
                        "followup_delay": 22}
            return None

        def papyrus_marker(*args):
            return (100, 1) if screen == "papyrus_loading" and clock.now >= 30 else None

        def coc_lines(*args):
            if screen == "command_loading":
                return ["[2026-11-15 08:00:00] command[coc riverwood] execute[true]"]
            if screen == "late_command" and game.get("walked"):
                stamp = dt.datetime.fromtimestamp(1762000000 + 154).strftime(
                    "%Y-%m-%d %H:%M:%S")
                return [f"[{stamp}] command[coc riverwood] execute[true]"]
            return []

        def launch(*args, **kwargs):
            game["started"] = True
            process = mock.Mock()
            process.poll.return_value = 0
            return process

        st = mock.Mock()
        st.skyrim_pids.side_effect = lambda: {4242} if game["started"] else set()
        st.latest_crash.return_value = None
        st.skyrim_dll_dialog.return_value = None
        st._data_loaded.return_value = True
        st._process_cpu_seconds.side_effect = process_cpu
        st.MENU_TIMEOUT, st.MENU_SETTLE = 5, 0
        focus = SimpleNamespace(events=[], is_front=lambda: True)
        st.FocusRecovery.return_value = focus
        res = wq._base_result()
        res["evidence"]["skylink_qa"] = {"status": "disabled"}
        fake_walk = {"seconds": 8.0, "actions": 10, "refused": False,
                     "status": "DONE", "log": [], "interruptions": [], "failure": False}
        def walk(*args, **kwargs):
            if screen == "late_command":
                clock.sleep(8)
                game["walked"] = True
            return dict(fake_walk)
        window = {"source": "IsHungAppWindow", "window_found": True,
                  "hung": screen == "hung"}
        with contextlib.ExitStack() as stack:
            for target, name, value in (
                    (wq, "time", clock),
                    (wq.subprocess, "Popen", launch),
                    (modops, "skyrim_running", lambda: game["started"]),
                    (wq, "SignalWatch", Watch),
                    (wq, "InputSender", Sender),
                    (wq, "coc_plugin_evidence", lambda *a: {"loaded": True}),
                    (wq, "coc_command_failure", lambda *a: None),
                    (wq, "skylink_enabled", lambda *a: False),
                    (wq, "_papyrus_marker", papyrus_marker),
                    (wq, "_coc_log_lines", coc_lines),
                    (wq, "owned_skyrim_window_hung", lambda *a: window),
                    (wq, "_foreground_pid", lambda: 4242),
                    (wq, "_foreground_hwnd", lambda: 1234),
                    (wq, "_skyrim_hwnd", lambda _pid: 1234),
                    (wq, "capture_window", screenshot),
                    (wq, "papyrus_activity_signal", activity),
                    (wq, "walk_phase", walk),
                    (wq, "recover_after_walk_occlusion",
                     lambda *a, **kw: ({"triggered": False}, False)),
                    (wq, "evaluate_world_calibration",
                     lambda *a, **kw: {"status": "PASS",
                                      "reason": "WORLD_PASS", "checks": {}}),
                    (wq, "WORLD_TIMEOUT", 156),
                    (wq, "WORLD_SETTLE", 0),
                    (wq, "SAMPLE_EVERY", 9999),
                    (wq, "CHECK_EVERY", 3),
                    ):
                stack.enter_context(mock.patch.object(target, name, value))
            stack.enter_context(mock.patch("modops_ime.GameImeGuard", Ime))
            wq._run(self.ctx, st, res, walk_seconds=8, idle_seconds=5,
                    screenshots=True, run_dir=self.ctx.profile_dir)
        return res, sent, shots, clock

    def test_resend_once_after_120_then_pass_and_samples(self):
        out, sent, shots, clock = self.simulate(signal=True)
        self.assertEqual(("PASS", "WORLD_PASS"), (out["status"], out["reason"]))
        resend = out["evidence"]["coc_resend"]
        self.assertGreaterEqual(resend["t"] - next(
            row["t"] for row in out["evidence"]["timeline"]
            if row["event"] == "menu_settled"), 120)
        self.assertEqual("SENT", resend["result"]["status"])
        self.assertEqual(["Grave"] + [("Space" if x == " " else x.upper())
                         for x in "coc riverwood"] + ["Enter", "Grave"], sent)
        rows = out["evidence"]["menu_stall_samples"]
        self.assertGreaterEqual(len(rows), 4)
        self.assertEqual([30, 60, 90, 120],
                         [round(row["since_menu_s"]) for row in rows[:4]])
        self.assertTrue(all(row["window"]["hung"] is False and
                            row["cpu_delta_s"] is not None and
                            row["coc_last_line"] is None and
                            Path(row["screenshot"]["path"]).is_file()
                            for row in rows))
        self.assertTrue(shots)
        self.assertGreaterEqual(clock.now, 150)

    def test_late_coc_logged_at_idle_end_after_resend(self):
        # The fake plugin emits its delayed command during the synthetic walk.
        # This verifies the production idle_end re-read, not just a hand-built
        # calibration dictionary (the fake _run calibrator itself always PASS).
        out, sent, _, _ = self.simulate("late_command", signal=True)
        resend = out["evidence"]["coc_resend"]
        log = resend["coc_log_at_idle_end"]
        self.assertTrue(log["checked"])
        self.assertEqual(1, len(log["commands"]))
        self.assertIn("command[coc riverwood]", resend["late_command_line"])
        self.assertEqual(log["commands"][0]["line"], log["late_line"])
        self.assertGreater(log["commands"][0]["at"], resend["command_at"] + 1.5)
        self.assertIn("Enter", sent)

    def test_hung_not_resent(self):
        out, sent, _, _ = self.simulate("hung")
        self.assertEqual(("UNVERIFIED", "MENU_HUNG"), (out["status"], out["reason"]))
        self.assertNotIn("coc_resend", out["evidence"])
        self.assertEqual([], sent)

    def test_loading_screen_not_resent(self):
        for screen in ("command_loading", "papyrus_loading"):
            with self.subTest(screen=screen):
                out, sent, _, _ = self.simulate(screen)
                self.assertEqual(("UNVERIFIED", "LOADING_STALL"),
                                 (out["status"], out["reason"]))
                self.assertNotIn("coc_resend", out["evidence"])
                self.assertEqual([], sent)

    def test_command_already_executed_skips_resend(self):
        out, sent, _, _ = self.simulate("command_loading")
        self.assertEqual("LOADING_STALL", out["reason"])
        self.assertNotIn("coc_resend", out["evidence"])
        self.assertTrue(any(row["coc_last_line"] for row in
                            out["evidence"]["menu_stall_samples"]))
        self.assertEqual([], sent)

    def manual_world_fixture(self):
        # Same validated screenshot/CPU fixture, re-timed for an authenticated
        # manual console command after a 120 s menu stall.
        from test_smoke_worldqa import WorldCalibrationSmoke
        world = WorldCalibrationSmoke().world_fixture()
        launch = dt.datetime.fromisoformat(
            world["evidence"]["launched_at"]).timestamp()
        proof = world["evidence"]
        proof["timeline"] = [
            {"t": 12, "event": "data_loaded"},
            {"t": 13, "event": "menu_settled"},
            {"t": 170, "event": "world_signal"},
            {"t": 190, "event": "walk_start"},
            {"t": 230, "event": "walk_end"},
            {"t": 270, "event": "idle_end"}]
        proof["coc_on_load"]["command_at"] = None
        proof["coc_on_load"]["log_tail"] = []
        proof["papyrus_activity"].update(
            coc_at=launch + 133, burst_at=launch + 137,
            followup_at=launch + 159)
        for row, new_t in zip(proof["calibration"]["samples"],
                              (232, 250, 270)):
            row["t"] = new_t
        proof["menu_stall_samples"] = [{
            "t": 133, "since_menu_s": 120,
            "screen_state": "STILL_AT_MENU",
            "window": {"source": "IsHungAppWindow",
                       "window_found": True, "hung": False}}]
        proof["coc_resend"] = {
            "t": 133, "command_at": launch + 133,
            "reason": "STILL_AT_MENU after 120 s",
            "result": {"status": "SENT", "command": "coc riverwood",
                       "keys": len("coc riverwood") + 3},
            "coc_log_at_idle_end": {"checked": True, "commands": [],
                                    "late_line": None}}
        return world

    def test_manual_coc_provenance_keeps_all_calibration_checks(self):
        world = self.manual_world_fixture()
        proof = world["evidence"]
        decision = wq.evaluate_world_calibration(world)
        self.assertEqual(("PASS", "WORLD_PASS"),
                         (decision["status"], decision["reason"]))
        self.assertTrue(all(row["passed"] for row in decision["checks"].values()))
        self.assertEqual("foreground_guarded_console",
                         decision["checks"]["coc_current_launch"]["actual"]["command_source"])
        # Resend does not bypass even one existing validation, e.g. walk proof.
        world["walk"]["actions"] = 0
        withheld = wq.evaluate_world_calibration(world)
        self.assertNotEqual("PASS", withheld["status"])
        self.assertFalse(withheld["checks"]["walk_completed"]["passed"])
        world["walk"]["actions"] = 32
        proof["menu_stall_samples"][0]["window"]["hung"] = True
        self.assertFalse(wq.evaluate_world_calibration(world)["checks"]["coc_current_launch"]["passed"])


    def test_late_coc_reload_during_walk_blocks_world_pass(self):
        world = self.manual_world_fixture()
        proof = world["evidence"]
        launch = dt.datetime.fromisoformat(proof["launched_at"]).timestamp()
        delayed = launch + 210  # walk_start=190, walk_end=230
        line = (f"[{dt.datetime.fromtimestamp(delayed):%Y-%m-%d %H:%M:%S}] "
                "command[coc riverwood] execute[true]")
        resend = proof["coc_resend"]
        resend["coc_log_at_idle_end"]["commands"] = [
            {"at": delayed, "line": line}]
        resend["coc_log_at_idle_end"]["late_line"] = line
        resend["late_command_line"] = line
        decision = wq.evaluate_world_calibration(world)
        self.assertEqual(("UNVERIFIED", "WORLD_CHECK_NO_SECOND_COC"),
                         (decision["status"], decision["reason"]))
        self.assertFalse(decision["checks"]["no_second_coc"]["passed"])
        self.assertEqual(line, decision["checks"]["no_second_coc"]["actual"]["late_command_line"])
        # Missing idle_end re-read must fail closed; it is not proof of no reload.
        resend.pop("coc_log_at_idle_end")
        self.assertFalse(wq.evaluate_world_calibration(world)["checks"]["no_second_coc"]["passed"])

    def test_coc_log_stamp_parser_preserves_delayed_command_line(self):
        launch = 1700000000
        line = (f"[{dt.datetime.fromtimestamp(launch + 210):%Y-%m-%d %H:%M:%S}] "
                "command[coc riverwood] execute[true]")
        with mock.patch.object(wq, "_coc_log_lines", return_value=[
                "plugin initialized", line]):
            self.assertEqual([{"line": line, "at": float(launch + 210)}],
                             wq.coc_command_rows(self.ctx, launch))

class PlayCrashSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ctx = SimpleNamespace(
            mo2=root / "MO2", game=root / "game", ini=root / "ini",
            profile="Smoke", profile_dir=root / "profile",
            backup=root / "backups", catalogue=root / "catalog.json",
            _go_report={"mode": "VERIFY"})
        for folder in (self.ctx.mo2, self.ctx.game, self.ctx.ini,
                       self.ctx.profile_dir, self.ctx.backup):
            folder.mkdir(parents=True)

    def test_provider_attributed_crash_disables_only_in_verify_and_prints_restore(self):
        triage = {"faulting_module": "Bad.dll+0x15", "stack_hits": []}
        with mock.patch.object(ad, "_providers", return_value={"bad.dll": "BadMod"}), \
             mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            self.assertEqual("BadMod", ad.select_evidence_culprit(self.ctx, triage))
        rows = [{"name": "BadMod", "plugins": ["Bad.esp"]}]
        import modops_stability as st
        output = io.StringIO()
        snap = self.ctx.backup / "snapshot-before-quarantine"
        with mock.patch.object(ad, "_active_plugin_masters",
                               return_value=(False, "NO_ACTIVE_PLUGIN_DEPENDENT")), \
             mock.patch.object(st, "_enabled_mod_names",
                               return_value=["BadMod", "Other"]), \
             mock.patch.object(st, "_quarantine") as mark_disabled, \
             mock.patch.object(st, "_set_mods") as set_mods, \
             mock.patch.object(st, "_sync_active_plugins_after_isolation"), \
             mock.patch.object(modops, "repair_active_masters"), \
             mock.patch.object(modops, "snapshot", return_value=snap), \
             mock.patch.object(ad, "_active_plugin_names", return_value=[]), \
             contextlib.redirect_stdout(output):
            result = ad.quarantine(self.ctx, triage["probable_mod"], rows)
        self.assertEqual("QUARANTINED", result["status"])
        mark_disabled.assert_called_once_with(self.ctx, ["BadMod"])
        set_mods.assert_called_once_with(self.ctx, ["Other"])
        self.assertIn(str(snap), output.getvalue())
        self.assertIn("restore --snapshot", output.getvalue())
        self.assertIn("BadMod", output.getvalue())

    def test_system_fault_and_stack_only_do_not_blame_a_provider(self):
        with mock.patch.object(ad, "_providers", return_value={"bad.dll": "BadMod"}), \
             mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            for fault in ("ntdll.dll+0x42", "ucrtbase.dll+0x42"):
                triage = {"faulting_module": fault,
                          "stack_hits": ["Bad.dll+0x15"]}
                self.assertEqual("unknown",
                                 ad.select_evidence_culprit(self.ctx, triage))
                self.assertEqual((False, "NO_EVIDENCE"),
                                 ad.can_quarantine(self.ctx, triage["probable_mod"], []))
            # A loaded plugin named in the Crash Logger report is not a
            # probable call-stack frame and must never be inferred as culprit.
            context = {"mapping": {"probable_mod": "BadMod",
                                   "stack_source": None, "via": "plugin:Bad.esp"}}
            self.assertEqual("unknown", ad.select_evidence_culprit(
                self.ctx, {"faulting_module": "ucrtbase.dll+0x42", "stack_hits": []},
                crash_mapping=context))

    def test_play_with_newer_save_reports_only_without_disabling(self):
        import os
        self.ctx._go_report = {"mode": "PLAY"}
        self.ctx._go_rollback_snapshot = self.ctx.backup / "snapshot-play"
        marker = self.ctx.profile_dir / ".modops-minimal-profile.json"
        marker.write_text("{}", encoding="utf-8")
        os.utime(marker, (100, 100))
        save = self.ctx.profile_dir / "saves" / "Played.ess"
        save.parent.mkdir()
        save.write_bytes(b"save")
        os.utime(save, (200, 200))
        with mock.patch.object(stability, "_quarantine",
                               side_effect=AssertionError("must not quarantine")), \
             mock.patch.object(stability, "_set_mods",
                               side_effect=AssertionError("must not disable")):
            result = ad.quarantine(self.ctx, "BadMod", [{"name": "BadMod"}])
        self.assertEqual("REPORT_ONLY", result["status"])
        self.assertEqual([], result["auto_disabled"])
        self.assertTrue(result["save_protection"]["played_save"])
        self.assertEqual(str(save), result["save_protection"]["latest_save"])
        self.assertIn(str(self.ctx._go_rollback_snapshot), result["restore_command"])
        report = self.ctx.profile_dir / "modops-play-crash-repair.json"
        self.assertTrue(report.is_file())
        self.assertIn("BadMod", report.read_text(encoding="utf-8"))

    def test_play_disables_only_qa_mods_without_installing_any(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        # The first +QA line is preceded by a UTF-8 BOM in real MO2 profiles.
        modlist.write_bytes(("\ufeff+" + wq.COC_MOD + "\n+NormalMod\n+" +
                             wq.SKYLINK_MOD + "\n-Other\n").encode("utf-8"))
        qa = self.ctx.mo2 / "mods" / wq.COC_MOD / wq.COC_INI
        qa.parent.mkdir(parents=True)
        qa.write_text("[Main]\nbAutoExecute=1\n", encoding="utf-8")
        snapshot = self.ctx.backup / "qa-before-play"
        with mock.patch.object(modops, "snapshot", return_value=snapshot) as snap, \
             mock.patch.object(wq, "ensure_qa_mod",
                               side_effect=AssertionError("QA install forbidden")):
            result = wq.prepare_plain_launch_qa(self.ctx)
        snap.assert_called_once_with(self.ctx)
        self.assertTrue(modlist.read_bytes().startswith(b"\xef\xbb\xbf"))
        text = modlist.read_text(encoding="utf-8-sig")
        self.assertIn("+NormalMod", text)
        self.assertIn("-" + wq.COC_MOD, text)
        self.assertIn("-" + wq.SKYLINK_MOD, text)
        self.assertIn(str(snapshot), result["restore_command"])
        self.assertCountEqual([wq.COC_MOD, wq.SKYLINK_MOD], result["disabled"])

    def test_qa_loose_dll_fails_closed_before_mutating_profile(self):
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text("+NormalMod\n+" + wq.COC_MOD + "\n", encoding="utf-8")
        payload = self.ctx.mo2 / "overwrite" / wq.COC_DLL
        payload.parent.mkdir(parents=True)
        payload.write_bytes(b"not a real dll")
        before = modlist.read_bytes()
        with mock.patch.object(modops, "snapshot",
                               side_effect=AssertionError("must not snapshot")):
            with self.assertRaisesRegex(modops.ModopsError, "outside owned QA mods"):
                wq.prepare_plain_launch_qa(self.ctx)
        self.assertEqual(before, modlist.read_bytes())

    def test_plain_launch_checks_qa_before_game_or_save_backup(self):
        with mock.patch.object(wq, "restore_stale_overrides"), \
             mock.patch.object(wq, "prepare_plain_launch_qa",
                               side_effect=modops.ModopsError("QA file found")) as gate, \
             mock.patch.object(modops, "game_save_backup",
                               side_effect=AssertionError("no game backup")), \
             mock.patch.object(modops.subprocess, "Popen",
                               side_effect=AssertionError("no game launch")):
            with self.assertRaisesRegex(modops.ModopsError, "QA file found"):
                modops.launch(self.ctx, keep_open=True, play_session=True)
        gate.assert_called_once_with(self.ctx)

    def test_go_pass_log_distinguishes_authentic_resend(self):
        result = {
            "status": "PASS", "reason": "WORLD_PASS", "startup": {"status": "PASS"},
            "profile_restored": True, "game_closed": True,
            "ime": {"status": "IME_CLOSED"},
            "evidence": {"coc_resend": {"result": {"status": "SENT"},
                                       "t": 133}}, "attempts": []}
        report = {"mode": "VERIFY", "result": "PRELAUNCH",
                  "prune": {"ran": False}}
        self.ctx._go_report = report
        self.ctx._go_launch_budget = SimpleNamespace(
            launch_attempts=1, game_pids={4242})
        output = io.StringIO()
        with mock.patch.object(wq, "advisor_wanted", return_value=False), \
             mock.patch.object(wq, "world_qa", return_value=result), \
             mock.patch.object(modops, "prune"), \
             contextlib.redirect_stdout(output):
            code = modops.run_one_game_stage(self.ctx, SimpleNamespace(), [])
        self.assertEqual(0, code)
        self.assertIn("[world] PASS WORLD_PASS (coc resend: menu stall classified as QA trigger artifact)",
                      output.getvalue())
        self.assertEqual("VERIFY_PASS", report["result"])
        self.assertEqual(133, report["coc_resend"]["t"])


if __name__ == "__main__":
    unittest.main()
