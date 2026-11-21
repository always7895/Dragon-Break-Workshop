"""Offline launcher contract: no MO2, game, LOOT, xEdit or go is started."""
import os
import pathlib
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
CSC = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
BUILD = REPO / "tools" / "launcher" / "build.ps1"


class LauncherSmoke(unittest.TestCase):
    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_build_without_uac_and_run_self_test(self):
        with tempfile.TemporaryDirectory(prefix="skyrim-launcher-test-") as temp:
            app = pathlib.Path(temp) / "DragonBreak.exe"
            command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                       "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"]
            built = subprocess.run(command, cwd=str(REPO), capture_output=True,
                                   text=True, timeout=120)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            self.assertTrue(app.is_file())
            # This test-only binary carries no manifest.
            env = dict(os.environ, DRAGONBREAK_SELFTEST="1")
            result = subprocess.run([str(app), "--self-test"], cwd=temp,
                                    env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_offscreen_render_idle_and_running_without_go(self):
        import struct
        with tempfile.TemporaryDirectory(prefix="skyrim-render-test-") as temp:
            folder = pathlib.Path(temp)
            app = folder / "DragonBreak-preview.exe"
            built = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"],
                cwd=str(REPO), capture_output=True, text=True, timeout=120)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            sample = folder / "safe-offline.log"
            sample.write_text(
                "\ufeff[plan] 1057 selected catalogue entries\n"
                "[acquire] 671 Nexus files; manual download only\n"
                "[acquire] identified 671/671 Nexus archives by MD5\n"
                "[install] existing SkyUI\n"
                "[install] Texture: SHA256 abcdef1234567890\n"
                "[sort] deterministic fallback order\n"
                "[soak] BOOTED main menu\n", encoding="utf-8")
            idle = folder / "idle.png"
            running = folder / "running.png"
            for arguments in ([str(app), "--render", str(idle)],
                              [str(app), "--render", str(running),
                               "--render-log", str(sample)]):
                rendered = subprocess.run(arguments, cwd=str(REPO),
                                          capture_output=True, text=True, timeout=30)
                self.assertEqual(0, rendered.returncode,
                                 rendered.stdout + rendered.stderr)
            a, b = idle.read_bytes(), running.read_bytes()
            self.assertTrue(a.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(b.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual((1100, 710), struct.unpack(">II", a[16:24]))
            self.assertNotEqual(a, b)
            self.assertGreater(len(a), 12000)
            self.assertGreater(len(b), 12000)

    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_icon_sheet_from_manifest_free_executable(self):
        import struct
        with tempfile.TemporaryDirectory(prefix="dragonbreak-icon-test-") as temp:
            folder = pathlib.Path(temp)
            exe = folder / "DragonBreak.exe"
            built = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(BUILD), "-OutputFile", str(exe), "-NoManifest"],
                cwd=str(REPO), capture_output=True, text=True, timeout=120)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            ico = folder / "bin" / "dragonbreak.ico"
            self.assertTrue(ico.is_file(), "build must generate icon in test-only folder")
            raw = ico.read_bytes()
            self.assertEqual((0, 1, 6), struct.unpack("<HHH", raw[:6]))
            dimensions = []
            for index in range(6):
                at = 6 + 16 * index
                width, height, _, _, planes, bits, length, offset = struct.unpack(
                    "<BBBBHHII", raw[at:at + 16])
                side = width or 256
                self.assertEqual(side, height or 256)
                self.assertEqual((1, 32), (planes, bits))
                self.assertLessEqual(offset + length, len(raw))
                payload = raw[offset:offset + length]
                self.assertTrue(payload.startswith(
                    b"\x89PNG\r\n\x1a\n" if side == 256
                    else struct.pack("<I", 40)))
                dimensions.append(side)
            self.assertEqual([16, 24, 32, 48, 64, 256], dimensions)
            self.assertNotEqual(ico.parent.resolve(),
                                (REPO / "tools" / "launcher" / "bin").resolve())
            self.assertGreater(len(raw), 1000)
            sheet = folder / "mascot.png"
            result = subprocess.run([str(exe), "--render-icon", str(sheet)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(0, result.returncode, result.stderr)
            data = sheet.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual((512, 512), struct.unpack(">II", data[16:24]))
            self.assertGreater(len(data), 3000)
            strip = folder / "dragon-16-32-48.png"
            result = subprocess.run([str(exe), "--render-icon-strip", str(strip)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual((240, 110),
                             struct.unpack(">II", strip.read_bytes()[16:24]))
            mascot = REPO / "tools" / "launcher" / "dragonbreak.png"
            data = mascot.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            width, height = struct.unpack(">II", data[16:24])
            self.assertEqual(width, height)
            self.assertEqual(6, data[25], "trimmed mascot retains RGBA alpha")

    def test_manifest_and_build_flags(self):
        manifest = (REPO / "tools" / "launcher" / "app.manifest").read_text(encoding="utf-8")
        build = BUILD.read_text(encoding="utf-8-sig")
        self.assertIn('level="asInvoker"', manifest)
        self.assertIn("PerMonitorV2", manifest)
        self.assertIn("/target:winexe", build)
        self.assertIn("/optimize+", build)
        self.assertIn("/nowin32manifest", build)
        self.assertNotIn("Invoke-Expression", build)
        self.assertTrue(BUILD.read_bytes().startswith(b"\xef\xbb\xbf"))
        src = [(REPO / "tools" / "launcher" / name).read_text(encoding="utf-8")
               for name in ("Program.cs", "UI.cs", "Runtime.cs", "Icon.cs", "AddMods.cs")]
        # Permit the targeted fixes without reformatting unrelated C# lines.
        self.assertLess(sum(len(text.splitlines()) for text in src), 2000)
        self.assertIn("--size", src[1])
        self.assertIn("SizeListing.Read", src[1])
        self.assertIn("SizeListing.ProfileSize", src[1])
        self.assertIn("catch (IOException ex)", src[1])
        self.assertIn("listingUnknown", src[1])
        self.assertIn('Value > 1000 ? L.Get("unverified", Language)', src[1])
        self.assertIn("(UNVERIFIED)", src[1])
        self.assertIn("sizeStateError", src[1])
        self.assertIn("start.Enabled = false", src[1])
        self.assertIn("The go log lists exact names", src[1])
        self.assertIn("AddModsDialog", src[4])
        self.assertIn("tools/modops.py add", src[4])
        self.assertIn("--from-report", src[4])
        self.assertIn("--select", src[4])
        self.assertIn("--report-sha256", src[4])
        self.assertIn("reviewedHash", src[4])
        self.assertIn("blocking", src[4])
        self.assertIn("addMods.Enabled = false;", src[1])
        self.assertIn("RequireFreshReport", src[4])
        self.assertIn("600000", src[4])
        self.assertIn("Name = \"tier\"", src[4])
        self.assertIn("OpenAddMods", src[1])
        self.assertIn("0x2800", src[2])  # kill on close with MO2 breakaway permission
        self.assertIn("PostMessage", src[0])
        self.assertIn("modops-nexus-click.html", src[1])
        self.assertNotIn("modops-nexus-missing.html", src[1])
        self.assertIn("refresh.Interval = 100", src[1])
        self.assertIn("DrawToBitmap", src[2])
        self.assertIn("namespace DragonBreak", src[0])
        self.assertIn("AssemblyTitle(\"Dragon Break Workshop\")", src[0])
        self.assertIn("AssemblyProduct(\"Dragon Break Workshop\")", src[0])
        self.assertIn("DragonMascot.Draw", src[1])
        self.assertIn("RenderSheet", src[3])
        self.assertIn("DragonBreak.exe", build)
        self.assertIn("/win32icon:", build)
        self.assertIn("/tools/launcher/bin/", (REPO / ".gitignore").read_text())
        ico = (REPO / "tools" / "launcher" / "bin" / "dragonbreak.ico")
        if ico.is_file():
            self.assertEqual(b"\x00\x00\x01\x00\x06\x00", ico.read_bytes()[:6])



if __name__ == "__main__":
    unittest.main()
