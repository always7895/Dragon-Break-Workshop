"""Offline save/load verification: no MO2, Skyrim, Windows input or real game files."""
import argparse
import base64
import hashlib
import statistics
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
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
        self.sleeps = []
        self.on_advance = None

    def monotonic(self):
        return self.now

    def epoch(self):
        return self.base + self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds
        if self.on_advance is not None:
            self.on_advance()


class FakeConsole:
    """Reconstruct the exact text from guarded scan-code calls, not clipboard text."""
    def __init__(self, ess, clock, *, make_save=True, lose_at=None):
        self.ess = ess
        self.clock = clock
        self.make_save = make_save
        self.lose_at = lose_at
        self.sent = 0
        self.pid = 4242
        self.commands = []
        self.keys = []
        self.buffer = []
        self.in_console = False
        self.close_blocked = False
        self.load_keeps_console = False
        self.ready_for_load = False
        self.gray_panel = False
        self.delayed_save_seconds = 0
        self.pending_save_at = None

    def _write_save(self):
        self.ess.parent.mkdir(parents=True, exist_ok=True)
        self.ess.write_bytes(b"save contents" * 4000)
        (self.ess.parent / (wq.QA_SAVE_NAME + ".skse")).write_bytes(b"cosave")
        stamp = self.clock.epoch() + 0.5
        for name in (wq.QA_SAVE_NAME + ".ess", wq.QA_SAVE_NAME + ".skse"):
            path = self.ess.parent / name
            import os
            os.utime(path, (stamp, stamp))

    def finish_pending_save(self):
        if self.pending_save_at is not None and self.clock.now >= self.pending_save_at:
            self.pending_save_at = None
            self._write_save()

    def guard(self):
        if self.lose_at == "after_open" and self.in_console:
            raise wq.ForegroundLost("Skyrim focus lost after Grave")
        if (self.lose_at == "after_save_enter" and self.commands and
                self.commands[-1] == "save " + wq.QA_SAVE_NAME):
            raise wq.ForegroundLost("Skyrim focus lost after save Enter")
        if self.lose_at == "save" and not self.commands:
            raise wq.ForegroundLost("Skyrim focus lost during save")
        if self.lose_at == "load" and self.ready_for_load and not self.in_console:
            raise wq.ForegroundLost("Skyrim focus lost during load")

    def key(self, name, hold_ms=80):
        self.guard()
        self.sent += 1
        self.keys.append(name)
        if name == "Grave":
            if not (self.close_blocked and self.in_console and self.commands):
                self.in_console = not self.in_console
        elif name == "Enter":
            command = "".join(self.buffer)
            self.commands.append(command)
            self.buffer = []
            if command == "load " + wq.QA_SAVE_NAME and not self.load_keeps_console:
                self.in_console = False  # the engine normally closes menus on load
            if command == "save " + wq.QA_SAVE_NAME and self.make_save:
                if self.delayed_save_seconds:
                    self.pending_save_at = self.clock.now + self.delayed_save_seconds
                else:
                    self._write_save()
        elif name == "Space":
            self.buffer.append(" ")
        else:
            self.buffer.append(name.lower())

    def chord(self, names, hold_ms):
        self.guard()
        self.sent += len(names)
        self.buffer.append("_" if names[-1] == "Minus" else names[-1].upper())


def sample_frame(label, *, console=False, night=False, gray_panel=False):
    """Synthetic 16x9 world: moving when closed, paused for a console."""
    cells = ([12.5 + (index % 16) * 0.5 for index in range(144)] if night
             else [35.0 + (index % 16) * 2.0 for index in range(144)])
    if label.endswith("console-before-motion") and not console:
        # Nonuniform idle/motion frame, >3x the 0.48 stationary noise floor.
        cells = [value + (4.0 if index % 2 == 0 else 0.0)
                 for index, value in enumerate(cells)]
    if console:
        opacity = 8.0 if night else 18.0
        cells = [(0.5 * value + 20.0) if gray_panel and index >= 16 * 5
                 else max(0.0, value - opacity) if index >= 16 * 5 else value
                 for index, value in enumerate(cells)]
    if label == "save-check-post-20s":
        cells = [value + 1.0 for value in cells]
    return {"path": "fake/" + label + ".png",
            "image": {"mean_luma": round(sum(cells) / len(cells), 2),
                      "spread_luma": 5.0 if night else 30.0,
                      "grid_size": [16, 9], "grid": cells}}


# Read-only authored fixture cells from the actual 3840x2160 screenshots,
# quantized to 8-bit 16x9 luminance. Offline tests never read E:.
# 17 = run 20261116-060942; 16 = run 20261116-055119.
_REAL_SAVE_FRAMES = {
    "post17": (
        "JyIcJxMTExYTDg4PEhsfHx8dEQ0PCAUGBAUSHA8RGyEaHRQGExkRCAsZLkg0"
        "ISUUKSIWDiIlOyUvNTYsIyoxOC0nGRoZFQ4lOS07NBEvJUc3KBUYCwwOKi46"
        "OSoYLB4QJiwUFA4VHhcyHiAdCAwiKCojFRAdJRkbIxctLQ0NHS4xMSUpKi4t"
        "HTYqNyshERYj"),
    "after17": (
        "JjMhGgoJCw0ICAUGBwwQECwvCgYHBAICAgIIDwYGDRANEwwECQ0LBQYNFyca"
        "DxIJGRIMDBcYIBQZGxsVDxQYHRgSDxMSDAYTHRYcGQYWESYZEgwNBQcJGBYc"
        "GxMKFg4HERILCQYOFA4YDQ4NAgUQFBIOCAYMFRIREAoWFQUFDhcVFA8SEhcc"
        "EhwTGhMOBgkQ"),
    "open17": (
        "HhwZHg0MDQ8LCQcICA4SEhUYDQkJBQQEAgMJDwcIEBMRGA8FCw4LBQYOGiod"
        "EhUMHhYODRkaIhUbHh4ZExgcIR4WEhYWEAgXITQhHQkaFSwSDAkJBAUEEhAT"
        "Ew4IEQwEDQQCAgEDBAMFAwMCAAEDBBYDAgECBAMDAwIEBAEBAwQEBAMDAwQF"
        "AwUEBQQDAQID"),
    "typed17": (
        "HxwZHg0MDhALCQcICQ4SExUYDQkKBQQEAgMJDwcIEBMSGA8GCw4LBQYOGiod"
        "EhUMHhYODRkaIxUbHh8ZExgcIR4WExYWEAgXITQhHgkbFSwSDQoJBAUEEhAT"
        "FA4IEQwEDQQCAgEDBAMFAwMCAAEDBBYDAgECBAMDAwIEBAEBAwQEBAMDAwQF"
        "AwUEBQQDAQID"),
    "open16": (
        "DRMTDgwQFhQcEhYQFxQeHg0NDQ0LEAwVHhITEhUZGBYODhEQCgwYEhkWIRgP"
        "IB8fDREPEAgOAh0QAxMUDhIUGwwOEA0JIkgBKSkNFBAVHSQJCQoFBAIBAQED"
        "DAgMEQsOHQECAQEBAgQEBAMDAgMDAhoCAgEBAQIEBAQDBAQCAQIBAgICAgEC"
        "BAUFBAMCAQIC"),
    "typed16": (
        "DRMTDgwQFhQcExYRGBQfHg0NDQ0LEAwVHhIUEhYaGBYODhEQCgwZEhkXIhkP"
        "IR8gDREPEAgPAh0QAxMUDxIVGwwOEA0JIkgBKSkNFBAVHSQJCQoFBAIBAQED"
        "DAgMEQwOHQECAQEBAgQEBAMDAgMDAhoCAgEBAQIEBAQDBAQDAQIBAgICAgEC"
        "BAUFBAMCAQIC"),
}


def real_save_frame(label):
    grid = list(base64.b64decode(_REAL_SAVE_FRAMES[label]))
    assert len(grid) == 144, (label, len(grid))
    return {"path": "offline-real-grid/" + label + ".png",
            "image": {"grid_size": [16, 9], "grid": grid,
                      "mean_luma": statistics.mean(grid),
                      "spread_luma": statistics.pstdev(grid)}}


def water_like_frame(frame):
    """Flowing-water luminance: ~4.8 raw delta, ~0.94 shape correlation."""
    image = frame["image"]
    image["grid"] = [
        value + 4.8 + (3.4 if index // 16 < 4 else
                       -3.4 if index // 16 < 8 else 0.0)
        for index, value in enumerate(image["grid"])
    ]
    image["mean_luma"] = round(sum(image["grid"]) / len(image["grid"]), 2)
    return frame


def panel_overlay_frame(frame):
    """A large menu/console-shaped overlay disrupts spatial structure."""
    image = frame["image"]
    image["grid"] = [
        max(0.0, value - 30.0) if index // 16 >= 5 else value
        for index, value in enumerate(image["grid"])
    ]
    image["mean_luma"] = round(sum(image["grid"]) / len(image["grid"]), 2)
    return frame


class SaveLoadOffline(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="save-check-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.ctx = SimpleNamespace(ini=root / "MyGames",
                                   mo2=root / "MO2",
                                   profile_dir=root / "MO2" / "profiles" / "Smoke")
        self.run_dir = self.ctx.profile_dir / "modops-worldqa" / "20261116-120000"
        crash_env = mock.patch.dict(os.environ, {"MODOPS_CRASH_DIR": str(root / "CrashLogs")})
        self.addCleanup(crash_env.stop)
        crash_env.start()
        self.clock = FakeClock()
        self.ess = self.ctx.profile_dir / "saves" / (wq.QA_SAVE_NAME + ".ess")
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        self.frames = []
        self.night = False

    def capture(self, label):
        self.frames.append(label)
        if label == "save-check-before-load":
            self.sender.ready_for_load = True
        return sample_frame(label, console=self.sender.in_console, night=self.night,
                            gray_panel=self.sender.gray_panel)

    def closed_world_reference(self):
        return {
            "source": "world_qa_final", "pid": 4242,
            "frame": sample_frame("world-qa-final", night=self.night),
            "sent_at_checkpoint": self.sender.sent, "world_qa_passed": True,
            "walk_checks": {key: True for key in wq.CONSOLE_REQUIRED_WALK_CHECKS},
        }

    def run_check(self, *, signal=True, **kwargs):
        def load_signal(_at):
            return {"burst_lines": 30, "followup_delay": 20} if (
                signal and self.clock.now >= 6) else None
        kwargs.setdefault("closed_world_reference", self.closed_world_reference())
        kwargs.setdefault("health_check", lambda: False)
        kwargs.setdefault("process_alive", lambda: True)
        kwargs.setdefault("run_dir", self.run_dir)
        kwargs.setdefault("launched_at", self.clock.base - 60)
        return wq.run_save_load_check(
            self.ctx, self.sender, 4242,
            window_state=lambda: {"source": "IsHungAppWindow",
                                  "window_found": True, "hung": False},
            capture=self.capture, cpu_seconds=lambda: 100 + self.clock.now,
            load_signal=load_signal, clock=self.clock.monotonic,
            sleep=self.clock.sleep, epoch=self.clock.epoch,
            save_timeout=8, load_timeout=8, post_seconds=20, **kwargs)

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
        self.assertNotIn("crash_evidence", result)
        self.assertFalse((self.run_dir / "save-check-crash").exists())

    def load_crashes(self):
        return "load " + wq.QA_SAVE_NAME in self.sender.commands

    def _check_immediate_load_enter_refusal(self, *, process_exits=False, copy_fails=False):
        owner = self.ess.parent / "OwnerSave.ess"
        owner.parent.mkdir(parents=True, exist_ok=True)
        owner.write_bytes(b"owner save")
        original_guard = self.sender.guard

        def guard_after_enter():
            if self.load_crashes():
                raise wq.ForegroundLost("game exited" if process_exits else "focus lost")
            original_guard()

        self.sender.guard = guard_after_enter
        with mock.patch.object(wq.shutil, "copyfileobj", wraps=wq.shutil.copyfileobj) as copier:
            if copy_fails:
                copier.side_effect = OSError("evidence copy failed")
            result = self.run_check(process_alive=lambda: not (process_exits and self.load_crashes()))
        load = result["commands"]["load"]
        self.assertTrue(load["enter_attempted"])
        self.assertTrue(load["enter_sent"])
        self.assertEqual("REFUSED_FOREGROUND", load["status"])
        self.assertEqual("UNVERIFIED", result["status"])
        if copy_fails:
            self.assertEqual("QA_SAVE_CLEANUP_UNCERTAIN", result["reason"])
            self.assertEqual("LOAD_INPUT_REFUSED_FOREGROUND", result["cleanup"]["prior_reason"])
            self.assertEqual("UNCERTAIN", result["crash_evidence"]["status"])
            self.assertEqual([], result["cleanup"]["removed"])
            self.assertEqual(b"save contents" * 4000, self.ess.read_bytes())
            self.assertEqual(b"cosave", self.ess.with_suffix(".skse").read_bytes())
        else:
            self.assertEqual("LOAD_INPUT_REFUSED_FOREGROUND", result["reason"])
            self.assertEqual("VERIFIED", result["crash_evidence"]["status"])
            records = result["crash_evidence"]["files"]
            self.assertEqual({str(self.ess), str(self.ess.with_suffix(".skse"))},
                             {r["source"] for r in records})
            for record in records:
                self.assertTrue(record["verified"])
                self.assertEqual(record["source_sha256"], record["copy_sha256"])
                self.assertEqual(record["copy_sha256"],
                                 hashlib.sha256(Path(record["copy"]).read_bytes()).hexdigest())
            self.assertFalse(self.ess.exists())
            self.assertFalse(self.ess.with_suffix(".skse").exists())
        self.assertEqual(b"owner save", owner.read_bytes())

    def test_process_exit_immediately_after_load_enter_retains_verified_evidence(self):
        self._check_immediate_load_enter_refusal(process_exits=True)

    def test_foreground_loss_immediately_after_load_enter_retains_verified_evidence(self):
        self._check_immediate_load_enter_refusal()

    def test_immediate_load_exit_copy_failure_keeps_originals(self):
        self._check_immediate_load_enter_refusal(process_exits=True, copy_fails=True)

    def test_load_crash_copies_save_pair_and_newest_launch_log_with_hashes(self):
        owners = [self.ess.parent / "MyRealSave.ess",
                  self.ess.parent / "MyRealSave.skse",
                  self.ess.parent / (wq.QA_SAVE_NAME + "2.ess"),
                  self.ess.parent / (wq.QA_SAVE_NAME + ".ess.bak"),
                  self.ess.parent / (wq.QA_SAVE_NAME + ".skse.bak"),
                  self.ess.parent / "ModOpsQA_SaveCheck.ess",
                  self.ctx.profile_dir / "save-backups" / (wq.QA_SAVE_NAME + ".ess")]
        for owner in owners:
            owner.parent.mkdir(parents=True, exist_ok=True)
            owner.write_bytes(b"owner data")
        # The newest in-launch log can predate the save check; an older launch
        # must not qualify just because its filename sorts last.
        logs = [(self.ctx.ini / "SKSE" / "crash-old.log", -90, b"previous launch"),
                (self.ctx.ini / "SKSE" / "crash-first.log", -40, b"first log"),
                (self.ctx.mo2 / "overwrite" / "SKSE" / "crash-newest.log", -20,
                 b"newest launch crash")]
        for path, delta, contents in logs:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
            stamp = self.clock.base + delta
            os.utime(path, (stamp, stamp))
        result = self.run_check(health_check=self.load_crashes)
        self.assertEqual(("FAIL", "GAME_HEALTH_FAILED_DURING_LOAD"),
                         (result["status"], result["reason"]))
        evidence = result["crash_evidence"]
        directory = self.run_dir / "save-check-crash"
        self.assertEqual("VERIFIED", evidence["status"], evidence)
        self.assertEqual(str(directory), evidence["directory"])
        self.assertEqual({self.ess.name, self.ess.with_suffix(".skse").name,
                          logs[-1][0].name}, {p.name for p in directory.iterdir()})
        expected = {str(self.ess): b"save contents" * 4000,
                    str(self.ess.with_suffix(".skse")): b"cosave",
                    str(logs[-1][0]): logs[-1][2]}
        for record in evidence["files"]:
            contents = expected[record["source"]]
            digest = hashlib.sha256(contents).hexdigest()
            self.assertTrue(record["verified"], record)
            self.assertEqual(len(contents), record["size"])
            self.assertIsInstance(record["mtime"], float)
            self.assertIsInstance(record["mtime_ns"], int)
            self.assertEqual(digest, record["source_sha256"])
            self.assertEqual(digest, record["copy_sha256"])
            self.assertEqual(contents, Path(record["copy"]).read_bytes())
        self.assertEqual("VERIFIED", result["cleanup"]["status"])
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())
        self.assertTrue(all(p.read_bytes() == b"owner data" for p in owners))
        self.assertTrue(all(p.read_bytes() == data for p, _delta, data in logs))

    def test_copy_hash_mismatch_preserves_original_pair_and_reports_uncertain(self):
        original_hash = wq.hash_file

        def mismatched_copy(path):
            if Path(path).parent.name == "save-check-crash" and Path(path).suffix == ".skse":
                return "0" * 64
            return original_hash(path)

        with mock.patch.object(wq, "hash_file", side_effect=mismatched_copy):
            result = self.run_check(health_check=self.load_crashes)
        self.assertEqual(("UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN"),
                         (result["status"], result["reason"]), result)
        self.assertEqual("UNCERTAIN", result["cleanup"]["status"])
        self.assertEqual("GAME_HEALTH_FAILED_DURING_LOAD", result["cleanup"]["prior_reason"])
        self.assertEqual([], result["cleanup"]["removed"])
        self.assertEqual(b"save contents" * 4000, self.ess.read_bytes())
        self.assertEqual(b"cosave", self.ess.with_suffix(".skse").read_bytes())
        evidence = result["crash_evidence"]
        self.assertEqual("UNCERTAIN", evidence["status"])
        cosave = next(r for r in evidence["files"] if r["source"].endswith(".skse"))
        self.assertFalse(cosave["verified"])
        self.assertEqual(hashlib.sha256(b"cosave").hexdigest(), cosave["source_sha256"])
        self.assertNotEqual(cosave["source_sha256"], cosave["copy_sha256"])

    def test_copy_io_failure_keeps_originals_and_records_uncertain(self):
        with mock.patch.object(wq.shutil, "copyfileobj", side_effect=OSError("copy refused")):
            result = self.run_check(health_check=self.load_crashes)
        self.assertEqual("QA_SAVE_CLEANUP_UNCERTAIN", result["reason"], result)
        self.assertTrue(self.ess.exists())
        self.assertTrue(self.ess.with_suffix(".skse").exists())
        self.assertEqual([], result["cleanup"]["removed"])
        self.assertTrue(all(not r["verified"] and "copy refused" in r["error"]
                            for r in result["crash_evidence"]["files"]))

    def test_unstable_cosave_is_preserved_without_copying_it(self):
        def changing_cosave():
            if self.load_crashes():
                cosave = self.ess.with_suffix(".skse")
                with cosave.open("ab") as handle:
                    handle.write(b"still writing")
                # An append stamps the real, coarse OS clock, which can land at or before the
                # fake-clock start (time.time() taken in setUp) and trip the "newly owned" check
                # instead of the stability check this test is about. Stamp it like FakeConsole does.
                stamp = self.clock.epoch() + 0.5
                os.utime(cosave, (stamp, stamp))

        self.clock.on_advance = changing_cosave
        result = self.run_check(health_check=self.load_crashes)
        self.assertEqual("QA_SAVE_CLEANUP_UNCERTAIN", result["reason"], result)
        cosave = self.ess.with_suffix(".skse")
        self.assertTrue(self.ess.exists())
        self.assertTrue(cosave.exists())
        self.assertFalse((self.run_dir / "save-check-crash" / cosave.name).exists())
        record = next(r for r in result["crash_evidence"]["files"]
                      if r["source"] == str(cosave))
        self.assertFalse(record["verified"])
        self.assertIn("stable observation", record["error"])

    def test_changed_stable_save_is_preserved_without_copying_it(self):
        def crash_and_change_save():
            if self.load_crashes():
                self.ess.write_bytes(b"changed after stable observation")
                return True
            return False

        result = self.run_check(health_check=crash_and_change_save)
        self.assertEqual("QA_SAVE_CLEANUP_UNCERTAIN", result["reason"], result)
        self.assertEqual(b"changed after stable observation", self.ess.read_bytes())
        self.assertFalse((self.run_dir / "save-check-crash" / self.ess.name).exists())

    def test_existing_evidence_is_not_overwritten_and_originals_are_kept(self):
        directory = self.run_dir / "save-check-crash"
        directory.mkdir(parents=True)
        existing = directory / self.ess.name
        existing.write_bytes(b"earlier evidence")
        result = self.run_check(health_check=self.load_crashes)
        self.assertEqual("QA_SAVE_CLEANUP_UNCERTAIN", result["reason"], result)
        self.assertEqual(b"earlier evidence", existing.read_bytes())
        self.assertTrue(self.ess.exists())
        self.assertTrue(self.ess.with_suffix(".skse").exists())

    def test_prelaunch_crash_log_is_not_copied_on_failed_load(self):
        old = self.ctx.ini / "SKSE" / "crash-old.log"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"previous launch")
        os.utime(old, (self.clock.base - 120, self.clock.base - 120))
        result = self.run_check(health_check=self.load_crashes)
        self.assertEqual("GAME_HEALTH_FAILED_DURING_LOAD", result["reason"], result)
        self.assertIsNone(result["crash_evidence"]["crash_log"])
        self.assertFalse((self.run_dir / "save-check-crash" / old.name).exists())
        self.assertEqual(b"previous launch", old.read_bytes())

    def test_failed_load_cosave_symlink_and_owner_target_are_untouched(self):
        owner = self.ctx.ini / "owner.skse"
        owner.parent.mkdir(parents=True)
        owner.write_bytes(b"owner co-save")
        probe = owner.with_name("symlink-probe")
        try:
            probe.symlink_to(owner)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        probe.unlink()
        original_key = self.sender.key
        cosave = self.ess.with_suffix(".skse")

        def load_with_symlink(name, hold_ms=80):
            original_key(name, hold_ms)
            if name == "Enter" and self.load_crashes():
                cosave.unlink()
                cosave.symlink_to(owner)

        self.sender.key = load_with_symlink
        result = self.run_check(health_check=self.load_crashes)
        self.assertEqual("QA_SAVE_CLEANUP_UNCERTAIN", result["reason"], result)
        self.assertTrue(cosave.is_symlink())
        self.assertTrue(self.ess.exists())
        self.assertEqual(b"owner co-save", owner.read_bytes())
        self.assertFalse((self.run_dir / "save-check-crash" / cosave.name).exists())
        record = next(r for r in result["crash_evidence"]["files"]
                      if r["source"] == str(cosave))
        self.assertFalse(record["verified"])
        self.assertIsNone(record["source_sha256"])
        self.assertIn("symlink preserved", record["error"])

    def test_console_evidence_paths_and_settle_timing_on_pass(self):
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        for verb in ("save", "load"):
            evidence = result["commands"][verb]
            self.assertEqual("SENT", evidence["status"])
            self.assertEqual("COMMAND_SUBMITTED", evidence["reason"])
            for step in ("before", "open", "typed", "after_enter"):
                self.assertEqual(
                    f"fake/save-check-{verb}-console-{step.replace('_', '-')}.png",
                    evidence["screenshots"][step])
                self.assertIn(step + "_capture_s", evidence["timings"])
            self.assertGreaterEqual(evidence["open_grid_delta"],
                                    evidence["console_open_proof"]["threshold"])
            self.assertLess(evidence["open_signed_grid_delta"], 0)
            self.assertEqual("darkening", evidence["console_open_proof"]["direction"])
            self.assertGreaterEqual(evidence["timings"]["open_settle_s"], 0.6)
            self.assertGreaterEqual(evidence["timings"]["after_enter_settle_s"], 1.0)
            for key in ("open_key_s", "enter_key_s", "total_s"):
                self.assertIn(key, evidence["timings"])
            if verb == "save":
                self.assertEqual("guarded_grave_verified", evidence["close_strategy"])
                self.assertTrue(evidence["console_close_proof"]["closed"])
                self.assertIn("close_key_s", evidence["timings"])
                self.assertIn("close_settle_s", evidence["timings"])
                self.assertIn("closed", evidence["screenshots"])
            else:
                self.assertEqual("load_auto_close_verify_after_world",
                                 evidence["close_strategy"])
                self.assertNotIn("close_key_s", evidence["timings"])
                self.assertTrue(evidence["console_close_proof"]["after_load"]["closed"])
                self.assertTrue(evidence["console_close_proof"]["post_20s"]["closed"])
            self.assertGreaterEqual(evidence["timings"]["typing_s"],
                                    0.04 * (len(verb + " " + wq.QA_SAVE_NAME) - 1) - 0.001)
        self.assertIn("save-check-save-console-typed", self.frames)
        self.assertIn("save-check-load-console-after-enter", self.frames)

    def test_console_does_not_open_refuses_without_typing(self):
        original = self.capture

        def no_open_change(label):
            if label.endswith(("console-open", "console-open-paused")):
                return sample_frame("save-check-save-console-before")
            return original(label)

        self.capture = no_open_change
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN"),
                         (result["status"], result["reason"]))
        evidence = result["commands"]["save"]
        self.assertEqual(("REFUSED", "CONSOLE_NOT_OPEN"),
                         (evidence["status"], evidence["reason"]))
        self.assertEqual(0.0, evidence["open_grid_delta"])
        self.assertEqual(1, self.sender.sent)  # Grave only; no typed keys or Enter
        self.assertEqual([], self.sender.commands)
        self.assertNotIn("typed", evidence["screenshots"])
        self.assertFalse(self.ess.exists())

    def test_already_open_console_brightens_on_grave_and_refuses_without_typing(self):
        # An already-open console is paused BEFORE the first Grave: no toggle.
        self.sender.in_console = True
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        evidence = result["commands"]["save"]
        self.assertEqual(("REFUSED", "CONSOLE_STATE_UNCERTAIN"),
                         (evidence["status"], evidence["reason"]))
        self.assertFalse(evidence["before_world_proof"]["verified"])
        self.assertGreater(evidence["before_world_proof"]["grid_delta"], 1.5)
        self.assertIsNone(evidence["console_open_proof"])
        self.assertEqual([], self.sender.keys)  # even Grave must not be sent
        self.assertEqual([], self.sender.commands)
        self.assertFalse(self.ess.exists())

    def test_night_dark_gray_console_already_open_darkens_on_close_no_input(self):
        # The old signed-darkening proof would have *accepted* the first
        # Grave CLOSING a light-gray panel over a dark Riverwood scene.
        self.night = True
        self.sender.gray_panel = True
        self.sender.in_console = True
        opened = sample_frame("gray-open", console=True, night=True, gray_panel=True)
        closed = sample_frame("gray-closed", console=False, night=True)
        signed = sum(a - b for a, b in zip(closed["image"]["grid"],
                                          opened["image"]["grid"])) / 144
        self.assertLess(signed, -1.5)  # closing panel darkens the night scene
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        evidence = result["commands"]["save"]
        self.assertFalse(evidence["before_world_proof"]["verified"])
        self.assertGreater(evidence["before_world_proof"]["grid_delta"], 1.5)
        self.assertEqual([], self.sender.keys)
        self.assertEqual([], self.sender.commands)
        self.assertFalse(self.ess.exists())

    def test_night_dark_gray_panel_opens_and_closes_without_colour_assumption(self):
        self.night = True
        self.sender.gray_panel = True
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        evidence = result["commands"]["save"]
        self.assertEqual("brightening", evidence["console_open_proof"]["direction"])
        self.assertGreater(evidence["open_signed_grid_delta"], 0)
        self.assertTrue(evidence["before_world_proof"]["verified"])
        self.assertEqual("OPEN_PROOF", evidence["console_open_proof"]["reason"])
        self.assertTrue(evidence["console_close_proof"]["closed"])

    def test_static_idle_world_matching_final_proceeds_without_motion(self):
        # A standing character may have essentially no movement after QA walk.
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        proof = result["commands"]["save"]["before_world_proof"]
        self.assertTrue(proof["verified"])
        self.assertEqual(0.0, proof["grid_delta"])
        self.assertEqual(1.0, proof["grid_correlation"])
        self.assertEqual("world_qa_final", proof["source"])
        self.assertEqual("CLOSED_WORLD_REFERENCE_MATCH", proof["reason"])
        self.assertNotIn("before_motion", result["commands"]["save"]["screenshots"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME],
                         self.sender.commands)

    def test_idle_048_noise_relative_to_world_final_is_allowed(self):
        original = self.capture

        def noisy_before(label):
            frame = original(label)
            if label == "save-check-save-console-before":
                frame["image"]["grid"] = [v + 0.48 for v in frame["image"]["grid"]]
                frame["image"]["mean_luma"] += 0.48
            return frame

        self.capture = noisy_before
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        proof = result["commands"]["save"]["before_world_proof"]
        self.assertTrue(proof["verified"])
        self.assertEqual(0.48, proof["grid_delta"])
        self.assertGreaterEqual(proof["grid_correlation"], 0.9)

    def test_live_like_idle_grid_delta_0558_matches_final_and_proceeds(self):
        # The live 2026-11-16 Riverwood player stood idle: 0.558 is below
        # the retired >1.44 world-motion premise but valid final-frame noise.
        original = self.capture

        def standing_player(label):
            frame = original(label)
            if label == "save-check-save-console-before":
                frame["image"]["grid"] = [v + 0.558 for v in frame["image"]["grid"]]
                frame["image"]["mean_luma"] += 0.558
            return frame

        self.capture = standing_player
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        proof = result["commands"]["save"]["before_closed_world_proof"]
        self.assertEqual(0.558, proof["grid_delta"])
        self.assertGreaterEqual(proof["grid_correlation"], 0.9)
        self.assertTrue(proof["verified"])
        self.assertEqual(3, self.sender.keys.count("Grave"))

    def test_flowing_river_delta_48_corr_094_allows_save_without_panel(self):
        original = self.capture

        def flowing_water(label):
            frame = original(label)
            if label == "save-check-save-console-before":
                water_like_frame(frame)
            return frame

        self.capture = flowing_water
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        proof = result["commands"]["save"]["before_closed_world_proof"]
        self.assertTrue(proof["verified"], proof)
        self.assertAlmostEqual(4.8, proof["grid_delta"], places=3)
        self.assertGreaterEqual(proof["grid_correlation"], 0.93)
        self.assertLessEqual(proof["grid_correlation"], 0.96)
        self.assertEqual(0.85, proof["min_correlation"])
        self.assertNotIn("max_delta", proof)
        self.assertEqual("CLOSED_WORLD_REFERENCE_MATCH", proof["reason"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME],
                         self.sender.commands)

    def test_flowing_river_delta_48_corr_094_allows_load_reference(self):
        original = self.capture

        def flowing_water(label):
            frame = original(label)
            if label in ("save-check-before-load", "save-check-load-console-before"):
                water_like_frame(frame)
            return frame

        self.capture = flowing_water
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        proof = result["preload_closed_world_proof"]
        self.assertTrue(proof["verified"], proof)
        self.assertAlmostEqual(4.8, proof["grid_delta"], places=3)
        self.assertGreater(proof["grid_correlation"], 0.93)
        self.assertLess(proof["grid_correlation"], 0.96)
        self.assertTrue(result["commands"]["load"]["before_world_proof"]["verified"])
        self.assertEqual(3, self.sender.keys.count("Grave"))

    def _mirror_before_load(self):
        original = self.capture

        def moved_actor(label):
            frame = original(label)
            if label == "save-check-before-load":
                grid = frame["image"]["grid"]
                # Mirror each row: same row means (no panel), different spatial shape.
                frame["image"]["grid"] = [v for r in range(9) for v in reversed(grid[r * 16:r * 16 + 16])]
            return frame

        self.capture = moved_actor

    def test_moving_actor_without_panel_allows_load_reference(self):
        self._mirror_before_load()
        result = self.run_check(post_load_state=mock.Mock(return_value=self.postload_native_state()))
        proof = result["preload_closed_world_proof"]
        self.assertLess(proof["grid_correlation"], wq.CONSOLE_CLOSED_MATCH_MIN_CORR)
        self.assertTrue(proof["verified"] and proof["panel_absent"] and proof["native_world_observed"], proof)
        self.assertEqual("PASS", result["status"], result)

    def _mirror_before_save(self, native_world):
        # Mirror the walk-final reference rows: same row means (no panel), different shape.
        reference = self.closed_world_reference()
        grid = reference["frame"]["image"]["grid"]
        reference["frame"]["image"]["grid"] = [
            v for r in range(9) for v in reversed(grid[r * 16:r * 16 + 16])]
        if native_world is not None:
            reference["native_world"] = native_world
        return self.run_check(closed_world_reference=reference)

    def test_idle_actor_moved_since_walk_final_allows_save_with_native_world(self):
        # live L1 run 9: corr 0.80 (idle arm against a wall), no panel, menu-free native state
        result = self._mirror_before_save(lambda: True)
        proof = result["commands"]["save"]["before_closed_world_proof"]
        self.assertLess(proof["grid_correlation"], wq.CONSOLE_CLOSED_MATCH_MIN_CORR)
        self.assertTrue(proof["verified"] and proof["panel_absent"] and proof["native_world_observed"], proof)
        self.assertEqual("PASS", result["status"], result)

    def test_idle_actor_moved_since_walk_final_refuses_save_without_native_world(self):
        for native_world in (None, lambda: False):
            with self.subTest(native_world=native_world):
                self.sender.keys.clear()
                result = self._mirror_before_save(native_world)
                self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                                 (result["status"], result["reason"]))
                self.assertEqual([], self.sender.keys)  # never send the first Grave
                self.assertEqual([], self.sender.commands)

    def test_panel_absent_fallback_refuses_a_near_black_current_frame(self):
        original = self.capture

        def dim(label):
            frame = original(label)
            if label == "save-check-save-console-before":   # above the 3.0 black floor, below the fallback minimum
                frame["image"]["grid"] = [v * 0.1 for v in frame["image"]["grid"]]
                frame["image"]["mean_luma"] = round(sum(frame["image"]["grid"]) / 144, 2)
            return frame

        self.capture = dim
        result = self._mirror_before_save(lambda: True)
        proof = result["commands"]["save"]["before_closed_world_proof"]
        self.assertTrue(proof["panel_absent"] and proof["native_world_observed"], proof)
        self.assertFalse(proof["frame_not_black"], proof)
        self.assertFalse(proof["verified"], proof)
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"), (result["status"], result["reason"]))
        self.assertEqual([], self.sender.keys)

    def _assert_moving_actor_refused(self, probe):
        self._mirror_before_load()
        result = self.run_check(post_load_state=probe)
        self.assertEqual(("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertFalse(result["preload_closed_world_proof"]["native_world_observed"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertEqual(2, self.sender.keys.count("Grave"))

    def test_moving_actor_with_blocked_menu_refuses_load(self):
        self._assert_moving_actor_refused(
            mock.Mock(return_value=self.postload_native_state(menu_blocked=True)))

    def test_moving_actor_without_native_state_refuses_load(self):
        self._assert_moving_actor_refused(None)

    def test_moving_actor_with_failed_native_read_refuses_load(self):
        self._assert_moving_actor_refused(mock.Mock(side_effect=wq.NativeQAError("no state")))

    def test_large_panel_overlay_structure_refuses_before_first_grave(self):
        original = self.capture

        def menu_on_world(label):
            frame = original(label)
            if label == "save-check-save-console-before":
                panel_overlay_frame(frame)
            return frame

        self.capture = menu_on_world
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        proof = result["commands"]["save"]["before_closed_world_proof"]
        self.assertFalse(proof["verified"], proof)
        self.assertLess(proof["grid_correlation"], 0.85)
        self.assertGreater(proof["grid_delta"], 1.5)
        self.assertEqual([], self.sender.keys)  # never send the first Grave
        self.assertEqual([], self.sender.commands)

    def test_keys_after_save_closed_proof_refuse_load_without_grave(self):
        original = self.capture

        def extra_sender_input(label):
            frame = original(label)
            if label == "save-check-before-load":
                self.sender.sent += 1  # changed since save's verified close
            return frame

        self.capture = extra_sender_input
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertFalse(result["preload_closed_world_proof"]["verified"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertEqual(2, self.sender.keys.count("Grave"))
        self.assertFalse(self.ess.exists())

    def test_world_qa_final_mismatch_refuses_before_any_grave(self):
        original = self.capture

        def changed_before(label):
            frame = original(label)
            if label == "save-check-save-console-before":
                panel_overlay_frame(frame)
            return frame

        self.capture = changed_before
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        proof = result["commands"]["save"]["before_world_proof"]
        self.assertFalse(proof["verified"])
        self.assertGreater(proof["grid_delta"], 1.5)
        self.assertLess(proof["grid_correlation"], wq.CONSOLE_CLOSED_MATCH_MIN_CORR)
        self.assertEqual([], self.sender.keys)
        self.assertEqual([], self.sender.commands)

    def test_low_shape_correlation_refuses_even_if_delta_within_noise_limit(self):
        self.night = True
        original = self.capture

        def scrambled_before(label):
            frame = original(label)
            if label == "save-check-save-console-before":
                grid = frame["image"]["grid"]
                frame["image"]["grid"] = [
                    v + (-1.4 if index % 2 else 1.4)
                    for index, v in enumerate(grid)]
            return frame

        self.capture = scrambled_before
        result = self.run_check()
        proof = result["commands"]["save"]["before_world_proof"]
        self.assertLessEqual(proof["grid_delta"], 1.5)
        self.assertLess(proof["grid_correlation"], wq.CONSOLE_CLOSED_MATCH_MIN_CORR)
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertEqual([], self.sender.keys)

    def test_missing_same_launch_walk_gate_refuses_before_grave(self):
        for gate in wq.CONSOLE_REQUIRED_WALK_CHECKS:
            with self.subTest(gate=gate):
                reference = self.closed_world_reference()
                reference["walk_checks"][gate] = False
                result = self.run_check(closed_world_reference=reference)
                self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                                 (result["status"], result["reason"]))
                self.assertFalse(result["commands"]["save"]["before_world_proof"]
                                 ["walk_checks"][gate])
                self.assertEqual([], self.sender.keys)
        reference = self.closed_world_reference()
        reference["world_qa_passed"] = False
        result = self.run_check(closed_world_reference=reference)
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertEqual([], self.sender.keys)

    def test_input_since_world_final_refuses_even_with_identical_frame(self):
        reference = self.closed_world_reference()
        self.sender.sent += 1  # a later sender key-down invalidates the checkpoint
        result = self.run_check(closed_world_reference=reference)
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        proof = result["commands"]["save"]["before_world_proof"]
        self.assertFalse(proof["verified"])
        self.assertEqual("CONSOLE_STATE_UNCERTAIN", proof["reason"])
        self.assertEqual([], self.sender.keys)
        self.assertEqual([], self.sender.commands)

    def test_invalid_reference_pid_or_missing_final_frame_refuses(self):
        for kind in ("pid", "frame", "none"):
            with self.subTest(kind=kind):
                reference = self.closed_world_reference()
                if kind == "pid":
                    reference["pid"] = 9999
                elif kind == "frame":
                    reference["frame"] = {"error": "MISSING_WORLD_QA_FINAL"}
                else:
                    reference = None
                result = self.run_check(closed_world_reference=reference)
                self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                                 (result["status"], result["reason"]))
                self.assertEqual([], self.sender.keys)

    def test_preload_closed_world_mismatch_refuses_without_load_grave(self):
        original = self.capture

        def preload_differs(label):
            frame = original(label)
            if label == "save-check-before-load":
                panel_overlay_frame(frame)
            return frame

        self.capture = preload_differs
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertFalse(result["preload_closed_world_proof"]["verified"])
        self.assertLess(result["preload_closed_world_proof"]["grid_correlation"],
                        wq.CONSOLE_CLOSED_MATCH_MIN_CORR)
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertEqual(2, self.sender.keys.count("Grave"))
        self.assertFalse(self.ess.exists())

    def test_load_before_frame_drift_refuses_without_load_grave(self):
        original = self.capture

        def load_before_differs(label):
            frame = original(label)
            if label == "save-check-load-console-before":
                panel_overlay_frame(frame)
            return frame

        self.capture = load_before_differs
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "LOAD_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertTrue(result["preload_closed_world_proof"]["verified"])
        self.assertFalse(result["commands"]["load"]["before_world_proof"]["verified"])
        self.assertLess(result["commands"]["load"]["before_world_proof"]["grid_correlation"],
                        wq.CONSOLE_CLOSED_MATCH_MIN_CORR)
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertEqual(2, self.sender.keys.count("Grave"))
        self.assertFalse(self.ess.exists())

    def test_console_remains_animated_after_grave_refuses_typing(self):
        original = self.capture

        def animated_console(label):
            if label.endswith("console-open-paused"):
                frame = original(label)
                frame["image"]["grid"] = [v + (4.0 if index % 2 else 0.0)
                                          for index, v in enumerate(frame["image"]["grid"])]
                frame["image"]["mean_luma"] += 2.0
                return frame
            return original(label)

        self.capture = animated_console
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_STATE_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertGreater(result["commands"]["save"]["console_open_proof"]
                           ["paused_grid_delta"], 1.44)
        self.assertEqual(["Grave"], self.sender.keys)
        self.assertEqual([], self.sender.commands)

    def test_real_darker_open_panel_proceeds_and_closes(self):
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        evidence = result["commands"]["save"]
        self.assertEqual("darkening", evidence["console_open_proof"]["direction"])
        self.assertLess(evidence["open_signed_grid_delta"], 0)
        self.assertEqual("guarded_grave_verified", evidence["close_strategy"])
        self.assertTrue(evidence["console_close_proof"]["closed"])
        self.assertEqual("fake/save-check-save-console-closed.png",
                         evidence["screenshots"]["closed"])
        self.assertFalse(self.sender.in_console)

    def test_night_luma_console_panel_passes_below_old_twelve_gate(self):
        # A translucent panel over the lower four grid rows of a night scene.
        self.night = True
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        evidence = result["commands"]["save"]
        delta = evidence["open_grid_delta"]
        self.assertGreater(delta, 2.8)
        self.assertLess(delta, 7.3)
        self.assertLess(delta, wq.WORLD_MIN_GRID_CHANGE)
        self.assertLess(evidence["open_signed_grid_delta"], 0)
        self.assertGreater(delta, evidence["console_open_proof"]["threshold"])
        self.assertGreater(evidence["console_open_proof"]["threshold"],
                           3 * wq.CONSOLE_STILL_GRID_NOISE)

    def test_stationary_noise_floor_cannot_prove_console_open(self):
        original = self.capture

        def noisy_open(label):
            if label.endswith(("console-open", "console-open-paused")):
                frame = sample_frame("save-check-save-console-before")
                frame["image"]["grid"] = [v - 0.48 for v in frame["image"]["grid"]]
                frame["image"]["mean_luma"] -= 0.48
                return frame
            return original(label)

        self.capture = noisy_open
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN"),
                         (result["status"], result["reason"]))
        self.assertLess(result["commands"]["save"]["open_grid_delta"], 1.5)
        self.assertEqual(["Grave"], self.sender.keys)
        self.assertEqual([], self.sender.commands)

    def test_save_close_still_open_blocks_pass_and_cleans_exact_qa_files(self):
        self.sender.close_blocked = True
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN"),
                         (result["status"], result["reason"]))
        evidence = result["commands"]["save"]
        self.assertEqual(("REFUSED", "CONSOLE_LEFT_OPEN"),
                         (evidence["status"], evidence["reason"]))
        self.assertEqual("guarded_grave_verified", evidence["close_strategy"])
        self.assertFalse(evidence["console_close_proof"]["closed"])
        self.assertTrue(evidence["screenshots"]["closed"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertTrue(self.sender.in_console)
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())

    def test_load_does_not_send_trailing_grave_and_checks_closed_world(self):
        result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        load = result["commands"]["load"]
        self.assertEqual("load_auto_close_verify_after_world", load["close_strategy"])
        self.assertEqual(3, self.sender.keys.count("Grave"))  # 2 save, 1 load
        self.assertNotIn("close_key_s", load["timings"])
        self.assertNotIn("closed", load["screenshots"])
        self.assertTrue(load["console_close_proof"]["after_load"]["closed"])
        self.assertTrue(load["console_close_proof"]["post_20s"]["closed"])
        self.assertFalse(self.sender.in_console)

    def test_load_that_keeps_console_open_blocks_pass_without_grave(self):
        self.sender.load_keeps_console = True
        result = self.run_check()
        self.assertEqual(("FAIL", "CONSOLE_LEFT_OPEN"),
                         (result["status"], result["reason"]))
        load = result["commands"]["load"]
        self.assertEqual("SENT", load["status"])
        self.assertFalse(load["console_close_proof"]["after_load"]["closed"])
        self.assertEqual(3, self.sender.keys.count("Grave"))
        self.assertTrue(self.sender.in_console)
        self.assertFalse(self.ess.exists())

    def test_run17_postload_frames_with_different_world_are_closed(self):
        # Run 17: after-load and 20s frames are quite different scenes.
        # The old pre-load baseline proof falsely reported CONSOLE_LEFT_OPEN.
        original = self.capture

        def scene_changes(label):
            if label == "save-check-after-load":
                return real_save_frame("after17")
            if label == "save-check-post-20s":
                return real_save_frame("post17")
            return original(label)

        self.capture = scene_changes
        result = self.run_check()
        self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED"),
                         (result["status"], result["reason"]), result)
        proofs = result["commands"]["load"]["console_close_proof"]
        for stage in ("after_load", "post_20s"):
            self.assertTrue(proofs[stage]["closed"], proofs[stage])
            self.assertEqual("CLOSED_VERIFIED", proofs[stage]["reason"])
            self.assertEqual("current_frame_panel_region", proofs[stage]["method"])
            self.assertFalse(proofs[stage]["panel_detected"])
        self.assertGreater(result["post_load_checks"]["frame_grid_delta"], 1)
        self.assertFalse(self.ess.exists())

    def test_real_open_typed_console_panels_from_runs_16_and_17_fail(self):
        # Fixture grids come directly from the saved 3840x2160 PNG metrics.
        for name in ("open17", "typed17", "open16", "typed16"):
            with self.subTest(name=name):
                proof = wq._postload_console_panel_proof(real_save_frame(name))
                self.assertEqual(("CONSOLE_LEFT_OPEN", False),
                                 (proof["reason"], proof["closed"]), proof)
                self.assertTrue(proof["panel_detected"])
                self.assertLess(proof["separator_band_ratio"], 0.5)
                self.assertLess(proof["bottom_to_top_ratio"], 0.3)
                self.assertGreater(proof["separator_step"], 10)

    @staticmethod
    def postload_native_state(**updates):
        state = {"schema": "modops.qa-control.v1", "pid": 4242, "command": "state",
                 "request_id": "1" * 32, "ok": True, "ready": True, "control_map_present": True,
                 "movement_controls_enabled": True, "menu_blocked": False,
                 "first_person": True, "third_person": False}
        return state | updates

    def test_native_postload_state_distinguishes_dark_water_from_the_console(self):
        original = self.capture
        river = real_save_frame("after17")
        # Row means from the visually verified, console-free 20261120-103308 reload.
        rows = (55.547, 39.782, 45.629, 36.752, 41.999, 36.113, 31.640, 30.074, 29.099)
        river["image"]["grid"] = [row for row in rows for _ in range(16)]
        self.assertTrue(wq._postload_console_panel_proof(river)["panel_detected"])
        self.capture = lambda label: river if label == "save-check-after-load" else original(label)
        probe = mock.Mock(side_effect=[self.postload_native_state(), self.postload_native_state(request_id="2" * 32)])

        result = self.run_check(post_load_state=probe)

        self.assertEqual(("PASS", "SAVE_RELOAD_VERIFIED"), (result["status"], result["reason"]))
        self.assertEqual(2, probe.call_count)
        close = result["commands"]["load"]["console_close_proof"]
        self.assertTrue(close["after_load"]["panel_diagnostic"]["panel_detected"])
        self.assertTrue(close["after_load"]["closed"])
        self.assertTrue(close["post_20s"]["closed"])
        self.assertEqual(3, self.sender.keys.count("Grave"))

    def test_native_blocked_menu_after_twenty_seconds_refuses_even_with_clear_pixels(self):
        probe = mock.Mock(side_effect=[self.postload_native_state(), self.postload_native_state(
            request_id="2" * 32, menu_blocked=True)])

        result = self.run_check(post_load_state=probe)

        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED"), (result["status"], result["reason"]))
        close = result["commands"]["load"]["console_close_proof"]
        self.assertTrue(close["after_load"]["closed"])
        self.assertFalse(close["post_20s"]["closed"])
        self.assertFalse(close["post_20s"]["panel_diagnostic"]["panel_detected"])
        self.assertEqual(3, self.sender.keys.count("Grave"))

    def test_native_postload_state_from_another_pid_refuses_before_the_late_check(self):
        probe = mock.Mock(return_value=self.postload_native_state(pid=4243))

        result = self.run_check(post_load_state=probe)

        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED"), (result["status"], result["reason"]))
        probe.assert_called_once_with()
        self.assertEqual(3, self.sender.keys.count("Grave"))

    def test_postload_native_reply_requires_foreground_at_acceptance(self):
        original_guard = self.sender.guard
        focus_lost = False

        def guard():
            if focus_lost:
                raise wq.ForegroundLost("End of native read")
            original_guard()

        def read_then_lose_focus():
            nonlocal focus_lost
            focus_lost = True
            return self.postload_native_state()

        self.sender.guard = guard
        result = self.run_check(post_load_state=read_then_lose_focus)

        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED"), (result["status"], result["reason"]))
        self.assertEqual("End of native read", result["commands"]["load"]["console_close_proof"]["after_load"]["error"])
        self.assertFalse(self.ess.exists())

    def test_postload_native_read_failure_still_cleans_the_owned_test_save(self):
        probe = mock.Mock(side_effect=OSError("Native reply unavailable"))

        result = self.run_check(post_load_state=probe)

        self.assertEqual(("FAIL", "POSTLOAD_NATIVE_STATE_UNVERIFIED"), (result["status"], result["reason"]))
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())

    def test_real_open_console_panel_after_load_blocks_pass(self):
        original = self.capture
        for index, (label, name) in enumerate((("save-check-after-load", "typed16"),
                                             ("save-check-post-20s", "open17"))):
            with self.subTest(label=label, name=name):
                def panel_on_screen(step):
                    if step == label:
                        return real_save_frame(name)
                    return original(step)

                self.capture = panel_on_screen
                result = self.run_check(run_dir=self.run_dir.with_name(f"20261116-12000{index}"))
                self.assertEqual(("FAIL", "CONSOLE_LEFT_OPEN"),
                                 (result["status"], result["reason"]))
                load = result["commands"]["load"]["console_close_proof"]
                target = "after_load" if label == "save-check-after-load" else "post_20s"
                self.assertFalse(load[target]["closed"])
                self.assertEqual("current_frame_panel_region", load[target]["method"])
                self.assertFalse(self.ess.exists())

    def test_console_reappearing_after_load_blocks_pass_at_final_frame(self):
        original = self.capture

        def console_returns(label):
            if label == "save-check-post-20s":
                return sample_frame(label, console=True)
            return original(label)

        self.capture = console_returns
        result = self.run_check()
        self.assertEqual(("FAIL", "CONSOLE_LEFT_OPEN"),
                         (result["status"], result["reason"]))
        close = result["commands"]["load"]["console_close_proof"]
        self.assertTrue(close["after_load"]["closed"])
        self.assertFalse(close["post_20s"]["closed"])
        self.assertEqual(3, self.sender.keys.count("Grave"))

    def test_console_open_frame_without_saved_image_refuses(self):
        original = self.capture

        def no_image_path(label):
            frame = original(label)
            if label.endswith("console-open"):
                frame.pop("path", None)
            return frame

        self.capture = no_image_path
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN"),
                         (result["status"], result["reason"]))
        self.assertIsNone(result["commands"]["save"]["screenshots"]["open"])
        self.assertEqual([], self.sender.commands)
        self.assertEqual(1, self.sender.sent)

    def test_console_open_empty_image_path_refuses_before_typing(self):
        original = self.capture

        def empty_path(label):
            frame = original(label)
            if label.endswith("console-open"):
                frame["path"] = ""
            return frame

        self.capture = empty_path
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_NOT_OPEN"),
                         (result["status"], result["reason"]))
        self.assertEqual([], self.sender.commands)
        self.assertEqual(["Grave"], self.sender.keys)

    def test_foreground_lost_during_open_settle_refuses_without_typing(self):
        self.sender.lose_at = "after_open"
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_REFUSED_FOREGROUND"),
                         (result["status"], result["reason"]))
        command = result["commands"]["save"]
        self.assertEqual("REFUSED_FOREGROUND", command["status"])
        self.assertEqual("opening", command["phase"])
        self.assertEqual(1, self.sender.sent)  # opening Grave only
        self.assertEqual([], self.sender.commands)
        self.assertFalse(self.ess.exists())

    def test_console_command_whitelist_rejects_before_input(self):
        with self.assertRaisesRegex(ValueError, "fixed QA save/load commands"):
            wq.send_guarded_console_command(
                self.sender, "coc riverwood", capture=self.capture,
                epoch=self.clock.epoch, clock=self.clock.monotonic,
                sleep=self.clock.sleep)
        self.assertEqual(0, self.sender.sent)
        self.assertEqual([], self.frames)

    def test_lowercase_qa_save_and_load_never_send_modifier_scan_codes(self):
        self.assertEqual("modopsqasavecheck", wq.QA_SAVE_NAME)
        self.assertTrue(wq.QA_SAVE_NAME.isascii())
        self.assertTrue(wq.QA_SAVE_NAME.isalpha())
        self.assertTrue(wq.QA_SAVE_NAME.islower())
        with mock.patch.object(self.sender, "chord",
                               side_effect=AssertionError("modifier chord forbidden")) as chord:
            result = self.run_check()
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(["save modopsqasavecheck", "load modopsqasavecheck"],
                         self.sender.commands)
        chord.assert_not_called()
        self.assertTrue(self.sender.keys)
        forbidden = {"LShift", "RShift", "LControl", "RControl",
                     "LCtrl", "RCtrl", "LAlt", "RAlt", "LWin", "RWin"}
        self.assertTrue(forbidden.isdisjoint(self.sender.keys),
                        self.sender.keys)
        self.assertTrue(all(key in {"Grave", "Enter", "Space"} or
                            len(key) == 1 and "A" <= key <= "Z"
                            for key in self.sender.keys), self.sender.keys)

    def test_uppercase_and_underscore_console_commands_refuse_before_any_keys(self):
        # This is a scan-code safety rule, not only the current exact-name
        # whitelist: a future QA name requiring Shift must fail closed too.
        commands = ["save ModOpsQA_SaveCheck", "save modopsqa_savecheck",
                    "load modopsqasavecheck_", "SAVE modopsqasavecheck",
                    "load MODOPSQASAVECHECK"]
        for command in commands:
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "modifier-required"):
                    wq.send_guarded_console_command(
                        self.sender, command, capture=self.capture,
                        epoch=self.clock.epoch, clock=self.clock.monotonic,
                        sleep=self.clock.sleep,
                        closed_world_reference=self.closed_world_reference())
                self.assertEqual(0, self.sender.sent)
                self.assertEqual([], self.sender.keys)
                self.assertEqual([], self.sender.commands)
                self.assertEqual([], self.frames)

    def test_future_whitelisted_name_still_rejects_modifier_characters(self):
        # Simulate a later code change which reintroduces a shifted character
        # into the *fixed* whitelist. Validation must precede even Grave.
        for future_name in ("modopsqa_SaveCheck", "ModOpsqasavecheck",
                            "modopsqa_savecheck"):
            with self.subTest(future_name=future_name):
                with mock.patch.object(wq, "QA_SAVE_NAME", future_name):
                    with self.assertRaisesRegex(ValueError, "modifier-required"):
                        wq.send_guarded_console_command(
                            self.sender, "save " + wq.QA_SAVE_NAME,
                            capture=self.capture, epoch=self.clock.epoch,
                            clock=self.clock.monotonic, sleep=self.clock.sleep,
                            closed_world_reference=self.closed_world_reference())
                self.assertEqual(0, self.sender.sent)
                self.assertEqual([], self.frames)

    def test_interkey_sleep_applied_after_console_open(self):
        command = "save " + wq.QA_SAVE_NAME
        evidence = wq.send_guarded_console_command(
            self.sender, command, capture=self.capture,
            epoch=self.clock.epoch, clock=self.clock.monotonic, sleep=self.clock.sleep,
            closed_world_reference=self.closed_world_reference())
        self.assertEqual("SENT", evidence["status"])
        delays = [value for value in self.clock.sleeps if abs(value - 0.04) < 1e-9]
        self.assertEqual(len(command) - 1, len(delays))
        self.assertEqual([command], self.sender.commands)
        self.assertEqual(0.6, evidence["timings"]["open_settle_s"])
        self.assertEqual(1.0, evidence["timings"]["after_enter_settle_s"])

    def test_missing_typed_frame_refuses_before_enter(self):
        original = self.capture
        self.capture = lambda label: ({"error": "SCREENSHOT_PREPARE_FAILED"}
                                      if label.endswith("console-typed") else original(label))
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_TYPED_EVIDENCE_MISSING"),
                         (result["status"], result["reason"]))
        command = result["commands"]["save"]
        self.assertEqual("REFUSED", command["status"])
        self.assertIsNone(command["screenshots"]["typed"])
        self.assertEqual("SCREENSHOT_PREPARE_FAILED",
                         command["screenshot_errors"]["typed"])
        self.assertEqual([], self.sender.commands)

    def test_missing_after_enter_screenshot_reflected_in_save_timeout(self):
        self.sender.make_save = False
        original = self.capture
        self.capture = lambda label: ({"error": "capture timed out"}
                                      if label.endswith("console-after-enter") else original(label))
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_FILE_NOT_CREATED"),
                         (result["status"], result["reason"]))
        self.assertEqual("SAVE_INPUT_CONSOLE_LEFT_OPEN",
                         result["cleanup"]["prior_reason"])
        self.assertEqual("NOT_CREATED", result["cleanup"]["status"])
        evidence = result["commands"]["save"]
        self.assertEqual(("REFUSED", "CONSOLE_LEFT_OPEN"),
                         (evidence["status"], evidence["reason"]))
        self.assertTrue(evidence["screenshots"]["typed"])
        self.assertIsNone(evidence["screenshots"]["after_enter"])
        self.assertEqual("capture timed out", evidence["screenshot_errors"]["after_enter"])

    def test_delayed_save_after_enter_close_proof_refusal_is_cleaned(self):
        self.sender.close_blocked = True
        self.sender.delayed_save_seconds = 3.0
        foreign = self.ess.parent / "MyRealSave.ess"
        foreign.parent.mkdir(parents=True, exist_ok=True)
        foreign.write_bytes(b"owner data")
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN"),
                         (result["status"], result["reason"]))
        self.assertTrue(result["commands"]["save"]["enter_sent"])
        self.assertEqual("VERIFIED", result["cleanup"]["status"])
        self.assertEqual("STABLE", result["cleanup"]["save_observation"]["status"])
        self.assertEqual(str(self.ess), result["cleanup"]["late_save_stable"])
        self.assertEqual({str(self.ess), str(self.ess.with_suffix(".skse"))},
                         set(result["cleanup"]["removed"]))
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())
        self.assertEqual(b"owner data", foreign.read_bytes())
        # Second run cannot be blocked by a leftover test .ess.
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        again = self.run_check()
        self.assertEqual("PASS", again["status"], again)

    def test_delayed_save_after_enter_screenshot_failure_is_cleaned(self):
        self.sender.delayed_save_seconds = 3.0
        original = self.capture
        self.capture = lambda label: ({"error": "post-Enter capture failed"}
                                      if label.endswith("console-after-enter")
                                      else original(label))
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN"),
                         (result["status"], result["reason"]))
        self.assertEqual("STABLE", result["cleanup"]["save_observation"]["status"])
        self.assertEqual("VERIFIED", result["cleanup"]["status"])
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())
        self.sender = FakeConsole(self.ess, self.clock)
        self.clock.on_advance = self.sender.finish_pending_save
        self.capture = original
        again = self.run_check()
        self.assertEqual("PASS", again["status"], again)

    def test_delayed_save_after_enter_foreground_loss_is_cleaned(self):
        self.sender.delayed_save_seconds = 3.0
        self.sender.lose_at = "after_save_enter"
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_REFUSED_FOREGROUND"),
                         (result["status"], result["reason"]))
        command = result["commands"]["save"]
        self.assertTrue(command["enter_attempted"])
        self.assertTrue(command["enter_sent"])
        self.assertEqual("STABLE", result["cleanup"]["save_observation"]["status"])
        self.assertEqual("VERIFIED", result["cleanup"]["status"])
        self.assertFalse(self.ess.exists())
        self.assertFalse(self.ess.with_suffix(".skse").exists())
        self.assertEqual([str(self.ess), str(self.ess.with_suffix(".skse"))],
                         result["cleanup"]["removed"])

    def test_delayed_save_in_mygames_exact_paths_is_cleaned(self):
        self.sender.delayed_save_seconds = 3.0
        self.sender.close_blocked = True
        global_save = self.ctx.ini / "Saves" / (wq.QA_SAVE_NAME + ".ess")
        self.sender.ess = global_save
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN"),
                         (result["status"], result["reason"]))
        self.assertEqual({str(global_save), str(global_save.with_suffix(".skse"))},
                         set(result["cleanup"]["removed"]))
        self.assertFalse(global_save.exists())
        self.assertFalse(global_save.with_suffix(".skse").exists())

    def test_missing_save_after_enter_timeout_is_not_created(self):
        self.sender.delayed_save_seconds = 30.0  # later than the 8 s cleanup horizon
        self.sender.close_blocked = True
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_FILE_NOT_CREATED"),
                         (result["status"], result["reason"]))
        self.assertEqual("NOT_CREATED", result["cleanup"]["status"])
        self.assertEqual("SAVE_INPUT_CONSOLE_LEFT_OPEN",
                         result["cleanup"]["prior_reason"])
        self.assertEqual("NOT_WRITTEN", result["cleanup"]["save_observation"]["status"])
        self.assertFalse(self.ess.exists())

    def test_save_created_just_before_timeout_stays_cleanup_uncertain(self):
        # A fresh .ess exists, but has had less than the 2-second stability
        # window. Do not mistake it for a rejected "cannot save now" action.
        self.sender.delayed_save_seconds = 7.5
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN"),
                         (result["status"], result["reason"]), result)
        self.assertEqual("UNCERTAIN", result["cleanup"]["status"])
        self.assertEqual("NOT_STABLE", result["cleanup"]["save_observation"]["status"])
        self.assertFalse(result["cleanup"]["absence_verified"])
        self.assertTrue(self.ess.is_file())
        self.assertEqual([str(self.ess), str(self.ess.with_suffix(".skse"))],
                         result["cleanup"]["preserved_unstable"])
        self.assertEqual(["save " + wq.QA_SAVE_NAME], self.sender.commands)
        self.assertEqual(1, self.sender.keys.count("Enter"))

    def test_zero_byte_qa_file_without_stability_is_uncertain(self):
        self.sender.make_save = False
        original = self.sender.key

        def create_empty_save(name, hold_ms=80):
            original(name, hold_ms)
            if name == "Enter" and self.sender.commands == [
                    "save " + wq.QA_SAVE_NAME]:
                self.ess.parent.mkdir(parents=True, exist_ok=True)
                self.ess.write_bytes(b"")  # exists, but never a complete save
                # Reproduce the Windows/full-suite clock/mtime race exactly:
                # created after Enter but an on-disk timestamp that can
                # compare <= started_at (coarse or differing clocks).
                # The absence-before-run guard already proved it was new.
                older = self.clock.base - 5.0
                os.utime(self.ess, (older, older))

        self.sender.key = create_empty_save
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "QA_SAVE_CLEANUP_UNCERTAIN"),
                         (result["status"], result["reason"]))
        self.assertEqual("UNCERTAIN", result["cleanup"]["status"])
        self.assertEqual([], result["cleanup"]["errors"])
        self.assertTrue(self.ess.exists())
        self.assertEqual(0, self.ess.stat().st_size)
        self.assertLess(self.ess.stat().st_mtime, self.clock.base)
        self.assertEqual([str(self.ess)], result["cleanup"]["preserved_unstable"])
        self.assertEqual(1, self.sender.keys.count("Enter"))

    def test_save_never_appears_is_not_created_without_retry(self):
        self.sender.make_save = False
        result = self.run_check()
        self.assertEqual(("UNVERIFIED", "SAVE_FILE_NOT_CREATED"),
                         (result["status"], result["reason"]))
        self.assertEqual("NOT_CREATED", result["cleanup"]["status"])
        self.assertTrue(result["cleanup"]["absence_verified"])
        self.assertEqual(1, self.sender.keys.count("Enter"))
        self.assertEqual(1, self.sender.keys.count("Grave") - 1)
        self.assertGreaterEqual(self.clock.monotonic(),
                                result["commands"]["save"]["enter_clock"] + 8.0)
        self.assertEqual("SAVE_NOT_WRITTEN_AFTER_CONSOLE_TYPED",
                         result["cleanup"]["prior_reason"])
        self.assertEqual("NOT_WRITTEN", result["cleanup"]["save_observation"]["status"])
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
        self.assertEqual("modopsqasavecheck", wq.QA_SAVE_NAME)
        preserved = [self.ess.parent / (wq.QA_SAVE_NAME + "2.ess"),
                     self.ess.parent / (wq.QA_SAVE_NAME + ".ess.bak"),
                     self.ess.parent / (wq.QA_SAVE_NAME + ".skse.bak"),
                     self.ess.parent / "ModOpsQA_SaveCheck.ess",
                     self.ess.parent / "ModOpsQA_SaveCheck.skse",
                     self.ess.parent / "modops-owner.skse",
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
        regular_capture = self.capture
        self.capture = lambda label: (sample_frame("save-check-before-load")
                                      if label in ("save-check-after-load", "save-check-post-20s")
                                      else regular_capture(label))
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

    def run_visual_reload(self, load_enter_frame, *, poll_error=None):
        original = self.capture

        def capture(label):
            if label == "save-check-load-console-after-enter":
                return load_enter_frame
            if label == "save-check-loading-sample" and poll_error:
                return {"error": poll_error}
            return original(label)

        self.capture = capture
        return self.run_check(signal=False, load_frame=lambda: capture("save-check-loading-sample"))

    def test_fast_load_blank_at_enter_then_visible_world_completes_postload(self):
        result = self.run_visual_reload({"error": "SCREENSHOT_BLANK"})
        self.assertEqual("PASS", result["status"], result)
        self.assertIn("save-check-loading-sample", self.frames)
        self.assertIn("save-check-post-20s", self.frames)
        self.assertGreaterEqual(result["timings"]["post_load_s"], 20)

    def test_fast_load_captured_black_at_enter_then_visible_world_completes_postload(self):
        # The actual fast-load repro wrote a valid PNG with sparse near-black pixels.
        after_enter = {"path": "fake/after-enter.png", "image": {
            "mean_luma": 0.00112, "spread_luma": 0.07943,
            "grid_size": [16, 9], "grid": [0.0] * 144,
        }}
        result = self.run_visual_reload(after_enter)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual({"t": 0.0, "source": "commands.load.after_enter_loading_frame",
                          "pid": self.sender.pid, "visible": False, "path": after_enter["path"],
                          "error": None}, result["loading_samples"][0])
        self.assertTrue(result["loading_samples"][1]["visible"])
        self.assertGreaterEqual(result["timings"]["post_load_s"], 20)

    def test_after_enter_black_without_luminance_grid_does_not_start_transition(self):
        result = self.run_visual_reload({"path": "fake/incomplete.png", "image": {
            "mean_luma": 0.0, "spread_luma": 0.0,
        }})
        self.assertEqual(("FAIL", "LOAD_WORLD_TIMEOUT"), (result["status"], result["reason"]))
        self.assertTrue(all(sample["visible"] for sample in result["loading_samples"]))

    def test_load_enter_capture_error_then_visible_world_is_not_a_transition(self):
        result = self.run_visual_reload({"error": "SCREENSHOT_TOO_LARGE"})
        self.assertEqual(["save " + wq.QA_SAVE_NAME, "load " + wq.QA_SAVE_NAME],
                         self.sender.commands)
        self.assertEqual(("FAIL", "LOAD_WORLD_TIMEOUT"), (result["status"], result["reason"]))

    def test_focus_loss_after_reading_save_history_never_publishes_checkpoint(self):
        root = self.ctx.ini / "Saves"
        original = root / "ConversationHistory" / (wq.QA_SAVE_NAME + ".json")
        new = root / "DialogueHistory" / (wq.QA_SAVE_NAME + ".json")
        for path in (original, new):
            path.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"owner baseline")
        initial = wq._qa_history_snapshot(self.ctx)
        snapshot = wq._qa_history_snapshot
        observed = {}

        def lose_after_read(ctx):
            original.write_bytes(b"game history")
            new.write_bytes(b"new game history")
            result = snapshot(ctx)
            self.sender.lose_at = "after_save_enter"
            return result

        with mock.patch.object(wq, "_qa_history_snapshot", side_effect=lose_after_read):
            result = self.run_check(history_checkpoint=observed)
        self.assertNotEqual("PASS", result["status"])
        self.assertEqual(observed, {})
        self.assertTrue(result["commands"]["save"]["enter_sent"])
        with self.assertRaisesRegex(OSError, "differs from the owned save checkpoint"):
            wq._restore_qa_history(initial, observed, game_closed=True,
                                   save_command=result["commands"]["save"], run_dir=root / "evidence")
        self.assertEqual(original.read_bytes(), b"game history")
        self.assertEqual(new.read_bytes(), b"new game history")

    def test_load_enter_blank_without_visible_world_times_out(self):
        result = self.run_visual_reload({"error": "SCREENSHOT_BLANK"}, poll_error="SCREENSHOT_BLANK")
        self.assertEqual(("FAIL", "LOAD_WORLD_TIMEOUT"), (result["status"], result["reason"]))


class SaveHistoryOffline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ctx = SimpleNamespace(ini=self.root / "ini", profile_dir=self.root / "profile")
        self.original = self.ctx.ini / "Saves" / "ConversationHistory" / (wq.QA_SAVE_NAME + ".json")
        self.original.parent.mkdir(parents=True)
        self.original.write_bytes(b"[]")
        self.created = self.ctx.profile_dir / "saves" / "DialogueHistory" / (wq.QA_SAVE_NAME + ".json")
        self.created.parent.mkdir(parents=True)
        self.unrelated = self.created.with_name("owner.json")
        self.unrelated.write_bytes(b"owner")
        self.command = {"command": "save " + wq.QA_SAVE_NAME, "enter_sent": True, "command_at": time.time() - 2}
        self.before = wq._qa_history_snapshot(self.ctx)

    def restore(self, *, checkpoint=None, **kwargs):
        if checkpoint is None:
            checkpoint = wq._qa_history_snapshot(self.ctx)
        return wq._restore_qa_history(self.before, checkpoint, run_dir=self.root / "run",
                                      **({"game_closed": True, "save_command": self.command} | kwargs))

    def test_late_files_after_owned_save_checkpoint_are_preserved_in_place(self):
        at_save = wq._qa_history_snapshot(self.ctx)
        self.created.write_bytes(b"another writer's late creation")
        self.original.write_bytes(b"another writer's late change")
        with self.assertRaisesRegex(OSError, "differs from the owned save checkpoint"):
            self.restore(checkpoint=at_save)
        self.assertEqual(self.created.read_bytes(), b"another writer's late creation")
        self.assertEqual(self.original.read_bytes(), b"another writer's late change")

    @unittest.skipUnless(os.name == "nt", "native Windows file exclusion")
    def test_changed_and_generated_history_restores_legacy_bytes(self):
        self.original.write_bytes(b"updated history")
        self.created.write_bytes(b"new history")
        restored = self.restore()
        self.assertEqual(restored["status"], "RESTORED")
        self.assertEqual(self.original.read_bytes(), b"[]")
        self.assertFalse(self.created.exists())
        self.assertEqual(self.unrelated.read_bytes(), b"owner")
        self.assertEqual({Path(copy["copy"]).read_bytes() for copy in restored["preserved"]},
                         {b"updated history", b"new history"})

    def test_missing_old_history_without_observed_mutation_time_stays_absent(self):
        self.original.unlink()
        with self.assertRaisesRegex(OSError, "no observed mutation time"):
            self.restore()
        self.assertFalse(self.original.exists())

    @unittest.skipUnless(os.name == "nt", "native Windows file exclusion")
    def test_locked_history_excludes_external_writes_and_path_replacement(self):
        updated = b"new bytes"
        self.original.write_bytes(updated)
        other = self.original.with_name("alternate.json")
        other.write_bytes(b"untouched")
        moved = self.original.parent.with_name("moved")
        with wq._locked_qa_history(self.original, delete=False):
            with self.assertRaises(OSError):
                os.replace(other, self.original)
            with self.assertRaises(OSError):
                os.rename(self.original.parent, moved)
            with self.assertRaises(OSError):
                self.original.write_bytes(b"blocked")
        self.assertEqual(self.original.read_bytes(), updated)
        self.assertEqual(other.read_bytes(), b"untouched")

    @unittest.skipUnless(os.name == "nt", "native Windows file exclusion")
    def test_failed_history_write_restores_preserved_current_bytes(self):
        self.original.write_bytes(b"QA run history")
        rewrite = wq._rewrite_qa_history
        writes = []

        def fail_first(stream, data):
            writes.append(data)
            if len(writes) == 1:
                rewrite(stream, b"partially written")
                raise OSError("injected disk failure")
            rewrite(stream, data)

        with mock.patch.object(wq, "_rewrite_qa_history", side_effect=fail_first):
            with self.assertRaisesRegex(OSError, "injected disk failure"):
                self.restore()
        self.assertEqual(writes, [b"[]", b"QA run history"])
        self.assertEqual(self.original.read_bytes(), b"QA run history")

    def test_live_or_unsubmitted_or_older_history_is_never_changed(self):
        self.original.write_bytes(b"external history")
        for options in (
                {"game_closed": False},
                {"save_command": {**self.command, "enter_sent": False}},
                {"save_command": {**self.command, "command_at": time.time() + 1}}):
            with self.subTest(options=options), self.assertRaises(OSError):
                self.restore(**options)
            self.assertEqual(self.original.read_bytes(), b"external history")


class WorldReportCopyOffline(unittest.TestCase):
    """Run-scoped report snapshots use only a temporary profile, no game."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="world-report-copy-")
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name) / "profiles" / "Smoke"
        self.profile.mkdir(parents=True)
        self.ctx = SimpleNamespace(profile_dir=self.profile)

    def _result(self, stamp, reason):
        return {"status": "UNVERIFIED", "reason": reason,
                "evidence": {"source": "offline_fixture"},
                "evidence_dir": str(self.profile / "modops-worldqa" / stamp)}

    def test_every_run_copies_report_and_next_run_cannot_overwrite_it(self):
        a = self._result("20261116-060942", "FIRST_RUN_REASON")
        b = self._result("20261116-061942", "SECOND_RUN_REASON")
        with mock.patch.object(wq, "prune_runs", return_value=[]), \
             mock.patch.object(modops, "game_save_backup"), \
             mock.patch.object(wq, "live_world_probe", side_effect=[a, b]):
            wq.world_qa(self.ctx)
            first = (self.profile / "modops-worldqa" / "20261116-060942" /
                     "modops-world.json")
            original_bytes = first.read_bytes()
            self.assertEqual("FIRST_RUN_REASON",
                             json.loads(original_bytes)["reason"])
            wq.world_qa(self.ctx)
        second = (self.profile / "modops-worldqa" / "20261116-061942" /
                  "modops-world.json")
        latest = self.profile / "modops-world.json"
        self.assertEqual(original_bytes, first.read_bytes())
        self.assertEqual(second.read_bytes(), latest.read_bytes())
        self.assertNotEqual(original_bytes, second.read_bytes())
        self.assertEqual("SECOND_RUN_REASON",
                         json.loads(second.read_text(encoding="utf-8"))["reason"])

    def test_aborted_run_also_preserves_full_report_in_run_folder(self):
        failure = self._result("20261116-062042", "BEFORE_ABORT")

        def fail_after_creating_result(_ctx, *, holder, **_kwargs):
            holder["res"] = failure
            raise RuntimeError("simulated offline abort")

        with mock.patch.object(wq, "prune_runs", return_value=[]), \
             mock.patch.object(modops, "game_save_backup"), \
             mock.patch.object(wq, "live_world_probe", side_effect=fail_after_creating_result):
            with self.assertRaisesRegex(RuntimeError, "simulated offline abort"):
                wq.world_qa(self.ctx)
        latest = self.profile / "modops-world.json"
        snapshot = (self.profile / "modops-worldqa" / "20261116-062042" /
                    "modops-world.json")
        self.assertEqual(latest.read_bytes(), snapshot.read_bytes())
        data = json.loads(snapshot.read_text(encoding="utf-8"))
        self.assertEqual("UNVERIFIED", data["status"])
        self.assertIn("RuntimeError: simulated offline abort", data["aborted"])
        self.assertEqual("BEFORE_ABORT", data["reason"])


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
