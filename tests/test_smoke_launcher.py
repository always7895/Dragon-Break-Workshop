"""Offline launcher contract: no MO2, game, LOOT, xEdit or go is started."""
import os
import pathlib
import re
import struct
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
CSC = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
BUILD = REPO / "tools" / "launcher" / "build.ps1"

class LauncherSmoke(unittest.TestCase):
    def _build(self, exe):
        built = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(BUILD), "-OutputFile", str(exe), "-NoManifest"],
            cwd=str(REPO), capture_output=True, text=True, timeout=120)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        self.assertTrue(exe.is_file())

    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_build_self_test_render_and_icon_sheet(self):
        with tempfile.TemporaryDirectory(prefix="skyrim-launcher-test-") as temp:
            folder = pathlib.Path(temp)
            app = folder / "DragonBreak.exe"
            self._build(app)
            result = subprocess.run([str(app), "--self-test"], cwd=temp,
                                    env=dict(os.environ, DRAGONBREAK_SELFTEST="1"),
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            sample = folder / "safe-offline.log"
            sample.write_text(
                "\ufeff[plan] 1057 selected catalogue entries\n"
                "[acquire] 671 Nexus files; manual download only\n"
                "[acquire] identified 671/671 Nexus archives by MD5\n"
                "[install] existing SkyUI\n[install] Texture: SHA256 abcdef1234567890\n"
                "[sort] deterministic fallback order\n[soak] BOOTED main menu\n", encoding="utf-8")
            idle, running = folder / "idle.png", folder / "running.png"
            for args in ([str(app), "--render", str(idle)],
                         [str(app), "--render", str(running), "--render-log", str(sample)]):
                res = subprocess.run(args, cwd=str(REPO), capture_output=True, text=True, timeout=30)
                self.assertEqual(0, res.returncode, res.stdout + res.stderr)
            a, b = idle.read_bytes(), running.read_bytes()
            self.assertTrue(a.startswith(b"\x89PNG\r\n\x1a\n") and b.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual((1100, 710), struct.unpack(">II", a[16:24]))
            self.assertNotEqual(a, b)
            self.assertTrue(len(a) > 12000 and len(b) > 12000)
            ico = folder / "bin" / "dragonbreak.ico"
            self.assertTrue(ico.is_file(), "build must generate icon in test-only folder")
            raw = ico.read_bytes()
            self.assertEqual((0, 1, 6), struct.unpack("<HHH", raw[:6]))
            dims = []
            for i in range(6):
                w, h, _, _, planes, bits, length, offset = struct.unpack("<BBBBHHII", raw[6 + 16 * i:22 + 16 * i])
                side = w or 256
                self.assertEqual((side, 1, 32), (h or 256, planes, bits))
                self.assertLessEqual(offset + length, len(raw))
                self.assertTrue(raw[offset:offset + length].startswith(
                    b"\x89PNG\r\n\x1a\n" if side == 256 else struct.pack("<I", 40)))
                dims.append(side)
            self.assertEqual([16, 24, 32, 48, 64, 256], dims)
            self.assertNotEqual(ico.parent.resolve(), (REPO / "tools" / "launcher" / "bin").resolve())
            self.assertGreater(len(raw), 1000)
            for flag, out, size, min_len in (("--render-icon", folder / "mascot.png", (512, 512), 3000),
                                             ("--render-icon-strip", folder / "dragon-16-32-48.png", (240, 110), 0)):
                res = subprocess.run([str(app), flag, str(out)], capture_output=True, text=True, timeout=30)
                self.assertEqual(0, res.returncode, res.stderr)
                data = out.read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertEqual(size, struct.unpack(">II", data[16:24]))
                self.assertGreater(len(data), min_len)
            mascot = (REPO / "tools" / "launcher" / "dragonbreak.png").read_bytes()
            self.assertTrue(mascot.startswith(b"\x89PNG\r\n\x1a\n"))
            w, h = struct.unpack(">II", mascot[16:24])
            self.assertEqual((w, 6), (h, mascot[25]), "trimmed mascot retains RGBA alpha")

    def test_manifest_and_build_flags(self):
        manifest = (REPO / "tools" / "launcher" / "app.manifest").read_text(encoding="utf-8")
        build = BUILD.read_text(encoding="utf-8-sig")
        for s in ('level="asInvoker"', "PerMonitorV2"):
            self.assertIn(s, manifest)
        for s in ("/target:winexe", "/optimize+", "/nowin32manifest", "DragonBreak.exe", "/win32icon:"):
            self.assertIn(s, build)
        self.assertNotIn("Invoke-Expression", build)
        self.assertTrue(BUILD.read_bytes().startswith(b"\xef\xbb\xbf"))
        src = [(REPO / "tools" / "launcher" / n).read_text(encoding="utf-8")
               for n in ("Program.cs", "UI.cs", "Runtime.cs", "Icon.cs", "AddMods.cs")]
        self.assertLess(sum(len(t.splitlines()) for t in src), 2000)
        checks = {
            0: ("PostMessage", "namespace DragonBreak", 'AssemblyTitle("Dragon Break Workshop")',
                'AssemblyProduct("Dragon Break Workshop")'),
            1: ("--size", "SizeListing.Read", "SizeListing.ProfileSize", "catch (IOException ex)",
                "listingUnknown", 'Value > 1000 ? L.Get("unverified", Language)', "(UNVERIFIED)",
                "sizeStateError", "start.Enabled = false", "The go log lists exact names",
                "addMods.Enabled = false;", "OpenAddMods", "modops-nexus-click.html",
                "refresh.Interval = 100", "DragonMascot.Draw", '" --apply" + " --include-tools" + " --renew"',
                'success && toolCommand == "update"', 'Confirmed("askRebuild"'),
            2: ("0x2800", "DrawToBitmap"),
            3: ("RenderSheet",),
            4: ("AddModsDialog", "tools/modops.py add", "--from-report", "--select",
                "--report-sha256", "reviewedHash", "blocking", "RequireFreshReport", "600000", 'Name = "tier"'),
        }
        for idx, tokens in checks.items():
            for tok in tokens:
                self.assertIn(tok, src[idx])
        self.assertNotIn("modops-nexus-missing.html", src[1])

    def test_window_never_blocks_on_work(self):
        code = {n: (REPO / "tools" / "launcher" / n).read_text(encoding="utf-8")
                for n in ("Program.cs", "UI.cs", "ServiceUI.cs", "Runtime.cs")}
        for name, text in code.items():
            self.assertNotIn("\r", text, name)
            self.assertIsNone(re.search(r"WaitForExit\(\s*\)", text), name + ": unbounded wait")
        ui, program, service_ui = code["UI.cs"], code["Program.cs"], code["ServiceUI.cs"]
        # A held pipe ends the run after five seconds, off the window thread.
        for s in ("GoStop.WaitProcessAndStreams(run, outEnd, errEnd, 5000)", "if (line.Data == null) outEnd.Set()",
                  "if (line.Data == null) errEnd.Set()", "if (!ended)"):
            self.assertIn(s, ui)
        self.assertIn("GoStop.WaitProcessAndStreams(held, outEnd, errEnd, 1000)", program)
        # The window appears before the logon task is checked; only the service path waits for it.
        self.assertIn("StartupTask.PrepareProcessAsync(root, false,", ui)
        self.assertIn("if (serviceMode && !detached) StartupTask.PrepareProcess(root, serviceMode);", program)
        self.assertIn("StartupTask.ApplyAutostartAsync(root, settings.ServiceAutostart,", service_ui)
        self.assertNotIn("StartupTask.Set(", ui + service_ui)
        # Log flood: capped ticks, bounded memory, redraw always restored.
        for s in ("LogKeep = 2000, LinesPerTick = 300, MillisecondsPerTick = 15", "if (logOpen) AppendLog(batch);",
                  "Theme.SetRedraw(log, false);", "} finally { Theme.SetRedraw(log, true); }", "msg.Msg == 0x02E0", "Theme.SetDpi("):
            self.assertIn(s, ui)

    def test_ignore_rule_and_icon(self):
        self.assertIn("/tools/launcher/bin/", (REPO / ".gitignore").read_text())
        ico = REPO / "tools" / "launcher" / "bin" / "dragonbreak.ico"
        if ico.is_file():
            self.assertEqual(b"\x00\x00\x01\x00\x06\x00", ico.read_bytes()[:6])
