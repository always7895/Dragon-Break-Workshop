"""Offline verification service contract: fake child, TEMP queue, no go or schtasks."""
from copy import copy
import json, os, pathlib, struct, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock
from fixture import FakeMO2, modops

REPO = pathlib.Path(__file__).resolve().parents[1]
CSC = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
BUILD = REPO / "tools" / "launcher" / "build.ps1"

class VerificationServiceSmoke(unittest.TestCase):
    @unittest.skipUnless(CSC.is_file(), "Framework64 C# 5 compiler unavailable")
    def test_self_test_and_dpi_previews(self):
        with tempfile.TemporaryDirectory(prefix="dragonbreak-service-") as temp:
            folder = pathlib.Path(temp)
            app = folder / "DragonBreak.exe"
            built = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(BUILD), "-OutputFile", str(app), "-NoManifest"],
                                   cwd=REPO, text=True, capture_output=True, timeout=120)
            self.assertEqual((0, True), (built.returncode, app.is_file()), built.stdout + built.stderr)
            cmds = [
                ([str(app), "--service-self-test"], temp, dict(os.environ, DRAGONBREAK_SELFTEST="1"), 40),
                ([str(app), "--render", str(folder / "service-96.png"), "--render-dpi", "96"], REPO, os.environ, 30),
                ([str(app), "--render", str(folder / "service-144.png"), "--render-dpi", "144"], REPO, os.environ, 30),
            ]
            with ThreadPoolExecutor(max_workers=2) as pool:
                tested, r96, r144 = list(pool.map(lambda c: subprocess.run(c[0], cwd=c[1], env=c[2], text=True, capture_output=True, timeout=c[3]), cmds))
            self.assertEqual((0, True), (tested.returncode, "SERVICE-SELF-TEST PASS" in tested.stdout), tested.stdout + tested.stderr)
            for dpi, dimensions, rendered in ((96, (1100, 710), r96), (144, (1650, 1065), r144)):
                with self.subTest(dpi=dpi):
                    output = folder / f"service-{dpi}.png"
                    self.assertEqual((0, True), (rendered.returncode, output.is_file()), rendered.stdout + rendered.stderr)
                    data = output.read_bytes()
                    self.assertEqual((True, dimensions, True), (data.startswith(b"\x89PNG\r\n\x1a\n"), struct.unpack(">II", data[16:24]), len(data) > 12000))

    def test_interrupted_recovery_contract(self):
        source = (REPO / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        enable = source[source.index("private void EnableCore()"):source.index("private void RecoverInterrupted()")]
        self.assertLess(enable.index('"service.lock"'), enable.index("if (first == LegacyState.Clear) RecoverInterrupted();"))
        recover = source[source.index("private void RecoverInterrupted()"):source.index("// Owner click only")]
        for s in ("[runner] INTERRUPTED ", '"-1\\n"', "OwnerAlive(pid)"):
            self.assertIn(s, recover)
        for s in ("File.Move", "File.Delete", "factory(", '"request")'):  # never requeued or relaunched
            self.assertNotIn(s, recover)
        self.assertIn("CheckInterrupted(Path.Combine(temp", source)  # behaviour runs in --service-self-test
        ui = (REPO / "tools" / "launcher" / "ServiceUI.cs").read_text(encoding="utf-8")
        self.assertEqual(1, ui.count("service.RequeueInterrupted()"))
        self.assertLess(ui.index("requeue.Click +="), ui.index("service.RequeueInterrupted()"))

    def test_settings_example_and_source_gates(self):
        settings = json.loads((REPO / "config" / "local-settings.example.json").read_text(encoding="utf-8"))
        self.assertEqual({"profile": "ModOps-Main", "wait_seconds": 900}, settings["service"])
        source = (REPO / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        program = (REPO / "tools" / "launcher" / "Program.cs").read_text(encoding="utf-8")
        service_ui = (REPO / "tools" / "launcher" / "ServiceUI.cs").read_text(encoding="utf-8")
        for s in ("runner.Poll()", "OwnedJob.Assign(active)", '"/Create", "/XML"', '"/Run", "/TN", Name', '"ExecutionTimeLimit", "PT0S"', '"RunLevel", "LeastPrivilege"',
                  '"MultipleInstancesPolicy", "IgnoreNew"', '"RestartOnFailure"', '"Interval", "PT1M"', '"Count", "3"', "TaskXml(exe, user)", "!File.Exists(lastTempXml)",
                  "Inspection task = Ensure(enabled, IsElevated()", "EnsureRunning(enabled, task.State,", "GoGate", "if (message.Msg == 0x0011)", "ActualSessionEnd(",
                  "message.Msg, message.WParam", "msg == 0x0016 && wParam != IntPtr.Zero", "!exiting && !systemClosing && !confirming", "if (!runner.Running || confirming) return;",
                  'interrupted by " + cause', "SameAccount(ids[0].InnerText, user)", "LastProblem", "if (startAsService && settings.Problem != null) throw", "{ SettingsProblem = settings.Problem }"):
            self.assertIn(s, source)
        self.assertTrue("TaskScheduler.Set(" not in source and '"/SC", "ONLOGON"' not in source)
        for s in ('args[0] == "--service"', "StartupTask.PrepareProcess(root, serviceMode)", "StartupTask.ServiceMutex", 'local["service_autostart"] = ServiceAutostart', "StartupTask.Preferred(local)"):
            self.assertIn(s, program)
        for s in ("startup.Checked = originalStartup", "StartupTask.ApplyAutostartAsync(root, settings.ServiceAutostart", 'L.Get("saving"', "自動啟動排程狀態未知:", "service.SettingsProblem == null;", "settings = LauncherSettings.Load(root, LauncherSettings.UserFile)"):
            self.assertIn(s, service_ui)
        # The window timer only queues a poll; a worker thread runs it.
        app = source[source.index("class VerificationApplication"):source.index("class ServiceSelfTest")]
        for s in ("runner.StartWorker(work =>", "runner.PollAsync(() => !exiting && !systemClosing && !confirming);"):
            self.assertIn(s, app)
        self.assertTrue("runner.Poll(" not in app and ".WaitForExit()" not in source)
        self.assertRegex((REPO / "tools" / "launcher" / "UI.cs").read_text(encoding="utf-8"), r"(?s)Problem = initial\.Problem.*if \(child == run\) exitCallbackFailed = 1;.*if \(held\) AcceptLine\(")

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
            deadline = time.monotonic() + 10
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
