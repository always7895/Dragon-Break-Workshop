"""Offline verification service contract: fake child, TEMP queue, no go or schtasks."""
import json
import os
import pathlib
import struct
import subprocess
import tempfile
import unittest
from fixture import FakeMO2, modops

REPO = pathlib.Path(__file__).resolve().parents[1]
CSC = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
BUILD = REPO / "tools" / "launcher" / "build.ps1"


class VerificationServiceSmoke(unittest.TestCase):
    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_fake_queue_manual_gate_log_and_scheduler_arguments(self):
        with tempfile.TemporaryDirectory(prefix="dragonbreak-service-") as temp:
            app = pathlib.Path(temp) / "DragonBreak.exe"
            built = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"],
                cwd=REPO, text=True, capture_output=True, timeout=120)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            self.assertTrue(app.is_file())
            env = dict(os.environ, DRAGONBREAK_SELFTEST="1")
            # Only --service-self-test is executed. It spawns a fake child of
            # this manifest-free binary and writes requests under TEMP.
            # It never opens the real service queue or invokes schtasks.
            tested = subprocess.run([str(app), "--service-self-test"],
                                    cwd=temp, env=env, text=True,
                                    capture_output=True, timeout=40)
            self.assertEqual(0, tested.returncode, tested.stdout + tested.stderr)
            self.assertIn("SERVICE-SELF-TEST PASS", tested.stdout)

    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_preview_100_percent_and_144_dpi(self):
        with tempfile.TemporaryDirectory(prefix="dragonbreak-dpi-") as temp:
            folder = pathlib.Path(temp)
            app = folder / "DragonBreak.exe"
            built = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"],
                cwd=REPO, capture_output=True, text=True, timeout=120)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            renders = ((96, (1100, 710)), (144, (1650, 1065)))
            for dpi, dimensions in renders:
                with self.subTest(dpi=dpi):
                    output = folder / ("service-" + str(dpi) + ".png")
                    rendered = subprocess.run(
                        [str(app), "--render", str(output), "--render-dpi", str(dpi)],
                        cwd=REPO, text=True, capture_output=True, timeout=30)
                    self.assertEqual(0, rendered.returncode,
                                     rendered.stdout + rendered.stderr)
                    self.assertTrue(output.is_file())
                    data = output.read_bytes()
                    self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
                    self.assertEqual(dimensions, struct.unpack(">II", data[16:24]))
                    self.assertGreater(len(data), 12000)

    def test_settings_example_and_source_gates(self):
        settings = json.loads(
            (REPO / "config" / "local-settings.example.json").read_text(encoding="utf-8"))
        self.assertEqual({"queue": r"D:\t\runner", "worktree": r"D:\t\verify-wt",
                          "profile": "ModOps-Main", "wait_seconds": 900},
                         settings["service"])
        source = (REPO / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        program = (REPO / "tools" / "launcher" / "Program.cs").read_text(encoding="utf-8")
        self.assertIn('args[0] == "--service"', program)
        self.assertIn('runner.Poll()', source)
        self.assertIn("OwnedJob.Assign(active)", source)
        self.assertIn('"/Create", "/XML"', source)
        self.assertIn('"/Run", "/TN", Name', source)
        self.assertIn('"ExecutionTimeLimit", "PT0S"', source)
        self.assertIn('"RunLevel", "HighestAvailable"', source)
        self.assertIn('"MultipleInstancesPolicy", "IgnoreNew"', source)
        self.assertIn('"RestartOnFailure"', source)
        self.assertIn('"Interval", "PT1M"', source)
        self.assertIn('"Count", "3"', source)
        self.assertIn('TaskXml(exe, user)', source)
        self.assertIn('!File.Exists(lastTempXml)', source)
        self.assertIn('StartupTask.PrepareProcess(root, serviceMode)', program)
        self.assertIn('Inspection task = Ensure(enabled, IsElevated()', source)
        self.assertIn('EnsureRunning(enabled, task.State,', source)
        self.assertIn('StartupTask.ServiceMutex', program)
        self.assertIn('local["service_autostart"] = ServiceAutostart', program)
        self.assertIn('StartupTask.Preferred(local)', program)
        self.assertIn("GoGate", source)
        self.assertIn("if (message.Msg == 0x0011)", source)
        self.assertIn("ActualSessionEnd(", source)
        self.assertIn("message.Msg, message.WParam", source)
        self.assertIn("msg == 0x0016 && wParam != IntPtr.Zero", source)
        self.assertIn("!exiting && !systemClosing && !confirming", source)
        self.assertIn("if (!runner.Running || confirming) return;", source)
        self.assertIn("interrupted by \" + cause", source)
        self.assertNotIn("TaskScheduler.Set(", source)
        self.assertNotIn('"/SC", "ONLOGON"', source)
        self.assertIn("SameAccount(ids[0].InnerText, user)", source)
        self.assertIn("LastProblem", source)
        service_ui = (REPO / "tools" / "launcher" / "ServiceUI.cs").read_text(
            encoding="utf-8")
        self.assertIn("startup.Checked = originalStartup", service_ui)
        self.assertIn("startup.Checked, Application.ExecutablePath", service_ui)
        self.assertIn("自動啟動排程狀態未知:", service_ui)
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        self.assertIn("## 自動驗證服務", readme)
        self.assertIn('schtasks /Run /TN "DragonBreak Verification Service"', readme)
        self.assertIn("ExecutionTimeLimit PT0S", readme)
        self.assertNotIn("start-runner.cmd", readme)


class GoProfileLockSmoke(FakeMO2, unittest.TestCase):
    """Offline decorated fake go, never executes the real run_go body."""

    def setUp(self):
        super().setUp()
        self.modops = modops
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def test_second_process_refused_and_killed_holder_immediately_releases_lock(self):
        import subprocess
        import sys
        import time
        from unittest import mock
        lock, info = self.modops._go_lock_paths(self.ctx)
        ready = self.base / "fake-held-ready.txt"
        child = self.base / "fake-go-lock-holder.py"
        child.write_text(
            "import sys, time\n"
            "from pathlib import Path\n"
            "from types import SimpleNamespace\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import modops\n"
            "modops.Context = lambda a: a\n"
            "ctx = SimpleNamespace(mo2=Path(sys.argv[2]), profile=sys.argv[3], dry=False)\n"
            "def fake_go(args):\n"
            "    Path(sys.argv[4]).write_text('HELD', encoding='utf-8')\n"
            "    time.sleep(90)\n"
            "modops._exclusive_go_profile(fake_go)(ctx)\n",
            encoding="utf-8", newline="\n")
        proc = subprocess.Popen(
            [sys.executable, "-B", str(child), str(REPO / "tools"),
             str(self.ctx.mo2), self.ctx.profile, str(ready)],
            cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 10
            while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue(ready.is_file(),
                            "synthetic second process failed: " +
                            (proc.stderr.read().decode("utf-8", "replace")
                             if proc.poll() is not None else "timeout"))
            self.assertTrue(lock.is_file())
            self.assertTrue(info.is_file())
            called = []
            guarded = self.modops._exclusive_go_profile(
                lambda args: called.append("go") or 7)
            with mock.patch("builtins.print") as messages:
                with self.assertRaisesRegex(self.modops.ModopsError,
                                            "another go is running for profile"):
                    guarded(self.args)
            self.assertEqual([], called)
            self.assertTrue(any("[go] another go is running" in str(msg)
                                for msg in messages.call_args_list))
        finally:
            proc.kill()  # synthetic holder only, no game/real service
            proc.wait(timeout=10)
            proc.stderr.close()
        self.assertEqual(7, guarded(self.args),
                         "OS releases byte lock immediately on process termination")
        self.assertEqual(["go"], called)
        self.assertTrue(lock.is_file(), "stable lock file is never unlinked")
        self.assertFalse((self.ctx.profile_dir / ".modops-go.lock").exists())

    def test_empty_lock_and_garbage_json_are_never_stale_barriers(self):
        lock, info = self.modops._go_lock_paths(self.ctx)
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_bytes(b"")
        info.write_text("{malformed", encoding="utf-8")
        guarded = self.modops._exclusive_go_profile(lambda args: 11)
        self.assertEqual(11, guarded(self.args))
        self.assertTrue(lock.exists())
        info.write_text(json.dumps({"pid": 99999999, "process_start": "unknown"}),
                        encoding="utf-8")
        self.assertEqual(11, guarded(self.args))
        self.assertTrue(lock.exists(), "byte lock persists harmlessly after go")
        self.assertFalse((self.ctx.profile_dir / ".modops-go.lock").exists())

    def test_foreign_profile_guard_still_rejects_extra_content(self):
        foreign = self.ctx.profile_dir / "foreign-owner.txt"
        foreign.write_text("not owned by modops", encoding="utf-8")
        original = foreign.read_bytes()
        guarded = self.modops._exclusive_go_profile(
            lambda args: self.modops.require_owned_profile(
                self.modops.Context(args)))
        with self.assertRaisesRegex(self.modops.ModopsError,
                                    "not a minimal-owned profile"):
            guarded(self.args)
        self.assertEqual(original, foreign.read_bytes())
        self.assertFalse((self.ctx.profile_dir / ".modops-go.lock").exists())
        self.assertTrue(self.modops._go_lock_paths(self.ctx)[0].exists(),
                        "lock is outside profile and remains after refusal")

    def test_existing_empty_profile_dir_is_not_adopted(self):
        from unittest import mock
        lock, _ = self.modops._go_lock_paths(self.ctx)
        # FakeMO2's setup created this directory but no ownership marker.
        self.assertTrue(self.ctx.profile_dir.is_dir())
        self.assertEqual([], list(self.ctx.profile_dir.iterdir()))
        guarded = self.modops._exclusive_go_profile(
            lambda args: self.modops.require_owned_profile(
                self.modops.Context(args)))
        with self.assertRaisesRegex(self.modops.ModopsError,
                                    "not a minimal-owned profile"):
            guarded(self.args)
        self.assertTrue(lock.exists())
        self.assertEqual([], list(self.ctx.profile_dir.iterdir()))

    def test_go_dry_run_does_not_create_profile_lock(self):
        from copy import copy
        dry = copy(self.args)
        dry.dry_run = True
        lock, info = self.modops._go_lock_paths(self.ctx)
        ran = self.modops._exclusive_go_profile(lambda args: "DRY")
        self.assertEqual("DRY", ran(dry))
        self.assertFalse(lock.exists())
        self.assertFalse(info.exists())
        self.assertFalse((self.ctx.profile_dir / ".modops-go.lock").exists())


if __name__ == "__main__":
    unittest.main()
