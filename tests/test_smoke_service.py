"""Offline verification service contract: fake child, TEMP queue, no go or schtasks."""
import json
import os
import pathlib
import struct
import subprocess
import tempfile
import unittest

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
        self.assertIn('"/IT"', source)
        self.assertIn('"/RL", "HIGHEST"', source)
        self.assertIn("GoGate", source)
        self.assertNotIn("TaskScheduler.Set(", source)
        self.assertIn("## 自動驗證服務", (REPO / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
