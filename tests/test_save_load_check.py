"""Offline save/load verification: no MO2, Skyrim, Windows input or real game files."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_worldqa as wq


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.base = time.time()

    def monotonic(self):
        return self.now

    def epoch(self):
        return self.base + self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeConsole:
    """Reconstruct the exact text from guarded scan-code calls, not clipboard text."""
    def __init__(self, ess, clock, *, make_save=True, lose_at=None):
        self.ess = ess
        self.clock = clock
        self.make_save = make_save
        self.lose_at = lose_at
        self.sent = 0
        self.commands = []
        self.buffer = []
        self.in_console = False

    def guard(self):
        if self.lose_at == "save" and not self.commands:
            raise wq.ForegroundLost("Skyrim focus lost during save")
        if self.lose_at == "load" and self.commands and not self.in_console:
            raise wq.ForegroundLost("Skyrim focus lost during load")

    def key(self, name, hold_ms=80):
        self.guard()
        self.sent += 1
        if name == "Grave":
            self.in_console = not self.in_console
        elif name == "Enter":
            command = "".join(self.buffer)
            self.commands.append(command)
            self.buffer = []
            if command == "save " + wq.QA_SAVE_NAME and self.make_save:
                self.ess.parent.mkdir(parents=True, exist_ok=True)
                self.ess.write_bytes(b"save contents" * 4000)
                (self.ess.parent / (wq.QA_SAVE_NAME + ".skse")).write_bytes(b"cosave")
                stamp = self.clock.epoch() + 0.5
                for name in (wq.QA_SAVE_NAME + ".ess", wq.QA_SAVE_NAME + ".skse"):
                    path = self.ess.parent / name
                    import os
                    os.utime(path, (stamp, stamp))
        elif name == "Space":
            self.buffer.append(" ")
        else:
            self.buffer.append(name.lower())

    def chord(self, names, hold_ms):
        self.guard()
        self.sent += len(names)
        self.buffer.append("_" if names[-1] == "Minus" else names[-1].upper())


def sample_frame(label):
    cells = [35.0 + (index % 16) * 2.0 for index in range(144)]
    if label == "save-check-post-20s":
        cells = [value + 1.0 for value in cells]
    return {"path": "fake/" + label + ".png",
            "image": {"mean_luma": 65.0, "spread_luma": 30.0,
                      "grid_size": [16, 9], "grid": cells}}


class SaveLoadOffline(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="save-check-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.ctx = SimpleNamespace(ini=root / "MyGames",
                                   profile_dir=root / "MO2" / "profiles" / "Smoke")
        self.clock = FakeClock()
        self.ess = self.ctx.profile_dir / "saves" / (wq.QA_SAVE_NAME + ".ess")
        self.sender = FakeConsole(self.ess, self.clock)
        self.frames = []

    def capture(self, label):
        self.frames.append(label)
        return sample_frame(label)

    def run_check(self, *, signal=True, **kwargs):
        def load_signal(_at):
            return {"burst_lines": 30, "followup_delay": 20} if (
                signal and self.clock.now >= 6) else None
        return wq.run_save_load_check(
            self.ctx, self.sender, 4242, health_check=lambda: False,
            process_alive=lambda: True,
            window_state=lambda: {"source": "IsHungAppWindow",
                                  "window_found": True, "hung": False},
            capture=self.capture, cpu_seconds=lambda: 100 + self.clock.now,
            load_signal=load_signal, clock=self.clock.monotonic,
            sleep=self.clock.sleep, epoch=self.clock.epoch,
            save_timeout=3, load_timeout=8, post_seconds=20, **kwargs)

    def test_pass_save_stable_reload_world_for_20s_and_cleanup(self):
        other = self.ess.parent / "MyRealSave.ess"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_bytes(b"untouched")
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual("SAVE_RELOAD_VERIFIED", result["reason"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME],
                         self.sender.commands)
        self.assertGreater(result["size"], 0)
        self.assertGreaterEqual(result["timings"]["save_s"], 2)
        self.assertGreaterEqual(result["timings"]["post_load_s"], 20)
        self.assertEqual("papyrus_activity", result["load_signal"]["source"])
        self.assertIn("after-load", result["screenshot_after_load"]["path"])
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())
        self.assertEqual(b"untouched", other.read_bytes())
        self.assertEqual(2, len(result["cleanup"]["removed"]))

    def test_save_never_appears_is_fail(self):
        self.sender.make_save = False
        result = self.run_check()
        self.assertEqual(("FAIL", "SAVE_FILE_NOT_CREATED_OR_NOT_STABLE"),
                         (result["status"], result["reason"]))
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertFalse(self.ess.exists())

    def test_reload_never_signals_world_is_fail_and_removes_qa(self):
        result = self.run_check(signal=False)
        self.assertEqual(("FAIL", "LOAD_WORLD_TIMEOUT"),
                         (result["status"], result["reason"]))
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())

    def test_save_input_foreground_lost_is_unverified(self):
        self.sender.lose_at = "save"
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_REFUSED_FOREGROUND"),
                         (result["status"], result["reason"]))
        self.assertEqual([], self.sender.commands)

    def test_load_input_foreground_lost_is_unverified_and_cleaned(self):
        self.sender.lose_at = "load"
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "LOAD_INPUT_REFUSED_FOREGROUND"),
                         (result["status"], result["reason"]))
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertFalse(self.ess.exists())

    def test_cleanup_removes_exact_qa_names_only(self):
        self.ess.parent.mkdir(parents=True, exist_ok=True)
        preserved = [self.ess.parent / ("ModOpsQA_SaveCheck2.ess"),
                     self.ess.parent / ("ModOpsQA_SaveCheck.ess.bak"),
                     self.ess.parent / ("modops-owner.skse"),
                     self.ctx.ini / "Saves" / "Unrelated.ess"]
        for path in preserved:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"owner")
        result = self.run_check()
        self.assertEqual("PASS", result["status"])
        self.assertTrue(all(path.read_bytes() == b"owner" for path in preserved))
        self.assertEqual({str(self.ess), str(self.ess.with_suffix(".skse"))},
                         set(result["cleanup"]["removed"]))

    def test_preexisting_qa_save_is_not_overwritten_or_deleted(self):
        self.ess.parent.mkdir(parents=True, exist_ok=True)
        self.ess.write_bytes(b"owner's existing save")
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_NAME_ALREADY_EXISTS"),
                         (result["status"], result["reason"]))
        self.assertEqual(b"owner's existing save", self.ess.read_bytes())
        self.assertFalse(self.sender.commands)

    def test_frame_or_cpu_not_stable_blocks_pass(self):
        self.capture = lambda label: sample_frame("save-check-before-load")
        result = self.run_check()
        self.assertEqual(("FAIL", "POSTLOAD_WORLD_NOT_STABLE"),
                         (result["status"], result["reason"]))
        self.assertFalse(self.ess.exists())

    def test_loading_screen_then_world_fallback(self):
        seen = iter([
            {"error": "SCREENSHOT_BLANK"},
            sample_frame("save-check-after-load")])
        result = self.run_check(signal=False, load_frame=lambda: next(seen))
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual("loading_then_world_frames", result["load_signal"]["source"])


class VerifyGateOffline(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_report = modops._go_verify_record(
            argparse.Namespace(play=False, no_world_qa=False, save_check=True))
        self.args.no_world_qa = False
        self.args.play = False
        self.args.save_check = True
        self.args.world_review = False
        self.args.no_world_review = False
        self.args.launch_timeout = 180
        backup = self.ctx.backup / "fake-save-backup"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "manifest.json").write_text(
            json.dumps({"schema": "modops.minimal-save-backup.v1", "count": 0}),
            encoding="utf-8")
        self.ctx._go_launch_budget.backup = backup

    def verify(self, save_status):
        seen = []
        def fake_world(ctx, **kwargs):
            seen.append(kwargs)
            modops.game_launch_claim(ctx)
            modops.game_pid_observed(ctx, {4242})
            return {"status": "PASS", "reason": "WORLD_PASS",
                    "startup": {"status": "PASS", "reason": "STARTUP_PASS"},
                    "profile_restored": True, "game_closed": True,
                    "ime": {"status": "IME_CLOSED"},
                    "evidence": {}, "attempts": [],
                    "save_check": {"status": save_status,
                                   "reason": "SAVE_RELOAD_VERIFIED" if save_status == "PASS"
                                   else "LOAD_WORLD_TIMEOUT",
                                   "size": 12_300_000, "timings": {"reload_s": 34}}}
        with mock.patch("modops_worldqa.world_qa", side_effect=fake_world), \
             mock.patch("modops_worldqa.advisor_wanted", return_value=False), \
             mock.patch.object(modops, "prune") as prune:
            code = modops.run_one_game_stage(self.ctx, self.args, [])
        return code, seen, prune

    def test_save_fail_blocks_verify_and_prune_even_if_world_passed(self):
        code, seen, prune = self.verify("FAIL")
        self.assertEqual(1, code)
        self.assertTrue(seen[0]["save_check"])
        self.assertEqual("VERIFY_UNVERIFIED", self.ctx._go_report["result"])
        self.assertEqual("FAIL", self.ctx._go_report["save_check"]["status"])
        prune.assert_not_called()

    def test_save_pass_keeps_verify_gate(self):
        code, seen, prune = self.verify("PASS")
        self.assertEqual(0, code)
        self.assertTrue(seen[0]["save_check"])
        self.assertEqual("VERIFY_PASS", self.ctx._go_report["result"])
        prune.assert_called_once()


class GoSaveCheckSettingOffline(FakeMO2, unittest.TestCase):
    """Exercise the real go CLI in read-only dry-run mode, never a game launch."""
    ABSENT = object()

    def dry_go(self, setting=ABSENT, *, flags=()):
        if setting is not self.ABSENT:
            (self.base / "absent.json").write_text(
                json.dumps({"save_check": setting}), encoding="utf-8")
        seen = []
        resolve = modops._go_save_check_enabled

        def capture(args, local_settings):
            effective = resolve(args, local_settings)
            seen.append(effective)
            return effective

        out, err = StringIO(), StringIO()
        argv = ["go", "--profile", "Smoke", "--mo2", str(self.mo2),
                "--game-root", str(self.game), "--ini-dir", str(self.ini),
                "--catalog", str(self.base / "catalog.json"), "--dry-run", *flags]
        with mock.patch.object(modops, "read_catalogue", return_value=[]), \
             mock.patch.object(modops, "build_identity", return_value="offline"), \
             mock.patch.object(modops, "_go_save_check_enabled", side_effect=capture), \
             redirect_stdout(out), redirect_stderr(err):
            code = modops.main(argv)
        return code, seen, out.getvalue(), err.getvalue()

    def test_local_setting_true_enables_service_default_go(self):
        code, seen, out, err = self.dry_go(True)
        self.assertEqual((0, [True], ""), (code, seen, err))
        self.assertIn("[save-check] enabled by local-settings", out)
        self.assertIn("DRY-RUN", out)

    def test_absent_and_false_setting_disable(self):
        code, seen, out, err = self.dry_go()
        self.assertEqual((0, [False], ""), (code, seen, err))
        self.assertNotIn("[save-check] enabled", out)
        code, seen, out, err = self.dry_go(False)
        self.assertEqual((0, [False], ""), (code, seen, err))
        self.assertNotIn("[save-check] enabled", out)

    def test_no_save_check_overrides_true_setting(self):
        code, seen, out, err = self.dry_go(True, flags=("--no-save-check",))
        self.assertEqual((0, [False], ""), (code, seen, err))
        self.assertNotIn("[save-check] enabled", out)
        self.assertNotIn("[save-check] ignored", out)

    def test_play_ignores_persistent_setting_with_one_note(self):
        code, seen, out, err = self.dry_go(True, flags=("--play",))
        self.assertEqual((0, [False], ""), (code, seen, err))
        self.assertEqual(1, out.count("[save-check] ignored outside VERIFY"))
        self.assertNotIn("[save-check] enabled", out)

    def test_no_world_qa_ignores_persistent_setting(self):
        code, seen, out, err = self.dry_go(True, flags=("--no-world-qa",))
        self.assertEqual((0, [False], ""), (code, seen, err))
        self.assertEqual(1, out.count("[save-check] ignored outside VERIFY"))

    def test_cli_flag_still_works_and_takes_source_precedence(self):
        code, seen, out, err = self.dry_go(True, flags=("--save-check",))
        self.assertEqual((0, [True], ""), (code, seen, err))
        self.assertIn("[save-check] enabled by --save-check", out)
        self.assertNotIn("[save-check] enabled by local-settings", out)

    def test_non_boolean_local_setting_fails_before_dry_run(self):
        for bad_value in ("true", 1, None, {}):
            with self.subTest(bad_value=bad_value):
                code, seen, out, err = self.dry_go(bad_value)
                self.assertEqual((1, []), (code, seen))
                self.assertIn("local-settings save_check must be boolean", err)
                self.assertNotIn("DRY-RUN", out)


if __name__ == "__main__":
    unittest.main()
