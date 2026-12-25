"""Offline verification service contract: fake child, TEMP queue, no go or schtasks."""
from copy import copy
import json, os, pathlib, subprocess, sys, tempfile, time, unittest
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, modops

REPO = pathlib.Path(__file__).resolve().parents[1]
CSC = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
BUILD = REPO / "tools" / "launcher" / "build.ps1"

class VerificationServiceSmoke(unittest.TestCase):
    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_service_self_test(self):
        with tempfile.TemporaryDirectory(prefix="dragonbreak-service-") as temp:
            app = pathlib.Path(temp) / "DragonBreak.exe"
            built = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"],
                                   cwd=REPO, text=True, capture_output=True, timeout=CHILD_LIMIT)
            self.assertEqual((0, True), (built.returncode, app.is_file()), built.stdout + built.stderr)
            tested = subprocess.run([str(app), "--service-self-test"], cwd=temp, env=dict(os.environ, DRAGONBREAK_SELFTEST="1"), text=True, capture_output=True, timeout=CHILD_LIMIT)
            self.assertEqual((0, True), (tested.returncode, "SERVICE-SELF-TEST PASS" in tested.stdout), tested.stdout + tested.stderr)

    def test_settings_example_and_source_gates(self):
        settings = json.loads((REPO / "config" / "local-settings.example.json").read_text(encoding="utf-8"))
        self.assertEqual({"profile": "ModOps-Main", "wait_seconds": 900}, settings["service"])
        source = (REPO / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        program = (REPO / "tools" / "launcher" / "Program.cs").read_text(encoding="utf-8")
        # Behaviour runs in --service-self-test; these need Windows itself.
        for s in ("new OwnedJob(process)", "message.Msg == 0x0011", "message.WParam != IntPtr.Zero", "Environment.SpecialFolder.Startup", "TestRunner(temp)"):
            self.assertIn(s, source)
        main = program[program.index("private static int Main"):program.index("class LauncherSettings")]
        self.assertLess(main.index("CleanStart.Needed("), main.index("new TrayApp("))  # no foreign job or elevated token ever reaches MO2
        self.assertIn('local["service_autostart"] = ServiceAutostart', program)

class GoProfileLockSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.modops = modops
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def test_second_process_refused_and_killed_holder_releases_lock(self):
        lock, info = self.modops._go_lock_paths(self.ctx)
        ready, child = self.base / "fake-held-ready.txt", self.base / "fake-go-lock-holder.py"
        child.write_text("import sys, time\nfrom pathlib import Path\nfrom types import SimpleNamespace\nsys.path.insert(0, sys.argv[1])\nimport modops\n"
                         "modops.Context = lambda a: a\nctx = SimpleNamespace(mo2=Path(sys.argv[2]), profile=sys.argv[3], dry=False)\n"
                         "def fake_go(args):\n    Path(sys.argv[4]).write_text('HELD', encoding='utf-8')\n    time.sleep(90)\nmodops._exclusive_go_profile(fake_go)(ctx)\n",
                         encoding="utf-8", newline="\n")
        proc = subprocess.Popen([sys.executable, "-B", str(child), str(REPO / "tools"), str(self.ctx.mo2), self.ctx.profile, str(ready)], cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + CHILD_LIMIT
            while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue(ready.is_file(), proc.stderr.read().decode("utf-8", "replace") if proc.poll() is not None else "timeout")
            self.assertTrue(lock.is_file() and info.is_file())
            called = []
            guarded = self.modops._exclusive_go_profile(lambda args: called.append("go") or 7)
            with mock.patch("builtins.print") as messages, self.assertRaisesRegex(self.modops.ModopsError, "another go is running for profile"):
                guarded(self.args)
            self.assertEqual(([], True), (called, any("[go] another go is running" in str(m) for m in messages.call_args_list)))
        finally:
            proc.kill()
            proc.wait(timeout=10)
            proc.stderr.close()
        self.assertEqual((7, ["go"], True, False), (guarded(self.args), called, lock.is_file(), (self.ctx.profile_dir / ".modops-go.lock").exists()))

    def test_stale_json_foreign_empty_and_dry_run_guards(self):
        dry = copy(self.args)
        dry.dry_run = True
        lock, info = self.modops._go_lock_paths(self.ctx)
        self.assertEqual(("DRY", False, False, False), (self.modops._exclusive_go_profile(lambda args: "DRY")(dry), lock.exists(), info.exists(), (self.ctx.profile_dir / ".modops-go.lock").exists()))
        guarded_own = self.modops._exclusive_go_profile(lambda args: self.modops.require_owned_profile(self.modops.Context(args)))
        with self.assertRaisesRegex(self.modops.ModopsError, "not a minimal-owned profile"):
            guarded_own(self.args)
        self.assertEqual((True, []), (lock.exists(), list(self.ctx.profile_dir.iterdir())))
        foreign = self.ctx.profile_dir / "foreign-owner.txt"
        foreign.write_text("not owned by modops", encoding="utf-8")
        orig = foreign.read_bytes()
        with self.assertRaisesRegex(self.modops.ModopsError, "not a minimal-owned profile"):
            guarded_own(self.args)
        self.assertEqual((orig, False, True), (foreign.read_bytes(), (self.ctx.profile_dir / ".modops-go.lock").exists(), lock.exists()))
        lock.write_bytes(b"")
        info.write_text("{malformed", encoding="utf-8")
        guarded = self.modops._exclusive_go_profile(lambda args: 11)
        self.assertEqual((11, True), (guarded(self.args), lock.exists()))
        info.write_text(json.dumps({"pid": 99999999, "process_start": "unknown"}), encoding="utf-8")
        self.assertEqual((11, True, False), (guarded(self.args), lock.exists(), (self.ctx.profile_dir / ".modops-go.lock").exists()))
