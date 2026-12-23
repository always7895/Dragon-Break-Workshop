"""Offline launcher contract: one window, real pictures of every page; no MO2, game or go is started."""
import os, pathlib, re, struct, subprocess, tempfile, unittest
from fixture import CHILD_LIMIT

REPO = pathlib.Path(__file__).resolve().parents[1]
CSC = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
LAUNCHER = REPO / "tools" / "launcher"
BUILD = LAUNCHER / "build.ps1"

class LauncherSmoke(unittest.TestCase):
    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_build_self_test_and_pictures(self):
        bin_before, exe_before = (LAUNCHER / "bin").exists(), (REPO / "DragonBreak.exe").exists()
        with tempfile.TemporaryDirectory(prefix="dbw-launcher-") as temp:
            app, out = pathlib.Path(temp) / "DragonBreak.exe", pathlib.Path(temp) / "pictures"
            built = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"],
                                   cwd=REPO, capture_output=True, text=True, timeout=CHILD_LIMIT)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            for args in (["--self-test"], ["--render", str(out), "96"]):
                res = subprocess.run([str(app), *args], cwd=temp, env=dict(os.environ, DRAGONBREAK_SELFTEST="1"), capture_output=True, text=True, timeout=CHILD_LIMIT)
                self.assertEqual(0, res.returncode, res.stdout + res.stderr)
            shots = {p.name: p.read_bytes() for p in out.glob("*.png")}
            for name in ("ready", "run", "click", "fresh", "failed", "add-fits", "set"):
                for lang in ("zh", "en"):
                    self.assertEqual((1180, 720), struct.unpack(">II", shots[f"{name}-{lang}-96.png"][16:24]))
            self.assertEqual(len(shots), len(set(shots.values())), "two states look the same")
        self.assertEqual((bin_before, exe_before), ((LAUNCHER / "bin").exists(), (REPO / "DragonBreak.exe").exists()))

    def test_pictures_are_small_and_the_icon_has_every_size(self):
        files = [LAUNCHER / n for n in ("emblem.png", "background.jpg", "dragonbreak.ico")]
        self.assertLess(sum(p.stat().st_size for p in files), 350_000)
        raw = files[2].read_bytes()
        self.assertEqual([16, 20, 24, 32, 40, 48, 64, 128, 256], [raw[6 + 16 * i] or 256 for i in range(struct.unpack("<HHH", raw[:6])[2])])

    def test_manifest_and_build_script(self):
        manifest, raw = (LAUNCHER / "app.manifest").read_text(encoding="utf-8"), BUILD.read_bytes()
        build = raw.decode("utf-8-sig")
        for s in ('level="asInvoker"', "PerMonitorV2"): self.assertIn(s, manifest)
        for s in ("/target:winexe", "/optimize+", "/nowin32manifest", "DragonBreak.exe", "/win32icon:"): self.assertIn(s, build)
        self.assertEqual({p.name for p in LAUNCHER.glob("*.cs")}, set(re.findall(r'"(\w+\.cs)"', build)))
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and "Invoke-Expression" not in build)
        self.assertIn("/tools/launcher/bin/", (REPO / ".gitignore").read_text())

    def test_one_window_that_never_blocks(self):
        code = {p.name: p.read_text(encoding="utf-8") for p in LAUNCHER.glob("*.cs")}
        self.assertLessEqual(sum(len(t.splitlines()) for t in code.values()), 2400)
        for name, text in code.items():
            self.assertNotIn("\r", text, name)
            self.assertIsNone(re.search(r"WaitForExit\(\s*\)", text), name + ": unbounded wait")
        form = code["UI.cs"][code["UI.cs"].index("class LauncherForm"):]
        # Every question to Python runs in Later(), on a pool thread; no dialog, no second form.
        for s in ("PythonRun.C", "WaitForExit", "new Process", "Thread.Sleep", "ShowDialog", "MessageBox", "GetProcesses"): self.assertNotIn(s, form)
        for call in re.findall(r"[^\n]*\bPython\.(?:Models|Add)\([^\n]*", form): self.assertIn("Later(() => ", call)
        tray = code["Service.cs"][code["Service.cs"].index("class TrayApp"):code["Service.cs"].index("class ServiceSelfTest")]
        self.assertTrue("runner.Tick();" in tray and "runner.Poll(" not in tray and "WaitForExit" not in tray and "MessageBox" not in tray)
        self.assertEqual(2, tray.count("menu.Items.Add("))  # open and exit, nothing else

if __name__ == "__main__": unittest.main()
