"""W4-RELEASE: the program finds a home, renews itself or goes back, removes only itself; Defender and the privacy gate stop what must not pass."""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
from fixture import CHILD_LIMIT, ROOT
import modops, modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw, modops_hostlock, modops_selfupdate as su
sys.path.insert(0, str(ROOT / ".github"))
import privacy

def tree(root): return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and ".update" not in p.parts}
def program(root, mark, rows):
    for name in ("tools/modops.py", "DragonBreak.exe", "README.md", f"docs/{mark}.md"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(mark, "utf-8")
    modops.write_catalogue(root / "config" / "modlist-catalog.json", {"schema": mark, "entries": rows})
def row(name, fileid=1, **more): return {"name": name, "modid": 7, "fileid": fileid, "enabled": True, **more}

class SelfUpdate(unittest.TestCase):
    starts = staticmethod(su.starts)
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root, self.new = self.base / "home", self.base / "release"
        program(self.root, "old", [row("A"), row("Mine")])
        program(self.new, "new", [row("A", 2), row("B")])
        (self.root / "config" / "local-settings.json").write_text('{"mo2_root": "X"}', "utf-8")
        modops.atomic_replace_bytes(self.root / "MO2" / "save", b"save", make_parents=True)
        self.enterContext(mock.patch.dict(os.environ, {"MODOPS_HOST_LOCK": str(self.base / "host.lock")}))
        for where, name, value in ((su, "starts", True), (modops_hostlock, "skyrim_live", False), (su, "launchers", set()), (su, "print", None)):
            self.enterContext(mock.patch.object(where, name, create=True, return_value=value))
    def test_a_new_version_keeps_settings_and_mo2(self):
        self.assertEqual(0, su.main(self.root, self.new))
        got = tree(self.root)
        self.assertEqual((b"new", b"new", b"save", b'{"mo2_root": "X"}'), tuple(got[n] for n in ("tools/modops.py", "DragonBreak.exe", "MO2/save", "config/local-settings.json")))
        self.assertNotIn("docs/old.md", got)
        self.assertEqual([("A", 2), ("B", 1)], [(e["name"], e["fileid"]) for e in json.loads(got["config/modlist-catalog.json"])["entries"]])
    def test_nothing_changes_when_it_must_not(self):
        before, moves = tree(self.root), []
        def replace(src, dst, real=os.replace):
            moves.append(src)
            self.assertTrue((self.root / ".update" / "swapping").is_file() and ((self.root / "DragonBreak.exe").is_file() or len(moves) > 9), "a power cut now can be repaired by the next start")
            if len(moves) == self.locked: raise PermissionError(13, "locked", str(src))
            real(src, dst)
        for self.locked in range(1, 11):  # each rename can meet a locked folder
            moves.clear()
            with mock.patch.object(su.os, "replace", replace): self.assertEqual(1, su.main(self.root, self.new))
            self.assertEqual(before, tree(self.root), self.locked)
        for busy in (mock.patch.object(modops_hostlock, "skyrim_live", return_value=True), modops_hostlock.held("a run")):
            with busy, contextlib.redirect_stderr(io.StringIO()): self.assertEqual(0, su.main(self.root, self.new))
        for bad in ("starts", "comes_up"):  # it does not answer; it answers, but its window never comes
            with mock.patch.object(su, bad, return_value=False), mock.patch.object(su, "launchers", return_value={5}): self.assertEqual(1, su.main(self.root, self.new))
        (self.root / ".git").write_text("", "utf-8")
        with mock.patch.object(su, "starts", side_effect=AssertionError): self.assertEqual(0, su.main(self.root, self.new))
        (self.root / ".git").unlink()
        self.assertEqual(before, tree(self.root))
        with mock.patch.object(su, "newest", return_value=("v9.0.0", {})) as asked:  # a version that failed here is not tried again
            (self.root / ".update" / "refused").write_text("v9.0.0", "utf-8")
            self.assertEqual((0, 1, before), (su.main(self.root), asked.call_count, tree(self.root)))
    def test_only_a_newer_public_release_counts(self):
        for tag, want in (("v2.0.0", None), ("v1.99.9", None), ("v10.0.0", "v10.0.0"), ("v2.0.1-rc1", None), (None, None)):
            asset = {"name": f"DragonBreak-Workshop-{tag}.zip", "digest": "sha256:" + "a" * 64, "browser_download_url": f"https://github.com/{su.REPO}/releases/download/{tag}/x.zip"}
            with mock.patch.object(modops, "request_json", return_value={"tag_name": tag, "assets": [asset]}): self.assertEqual(want, (su.newest() or [None])[0], tag)
        with mock.patch.object(modops, "request_json", side_effect=modops.ModopsError("404")): self.assertIsNone(su.newest())
    def test_the_new_process_has_to_stay(self):
        for seen, want in ((lambda t: {1} if t < 14 else {2}, True), (lambda t: {1}, False), (lambda t: {1, 100 + int(t // 10)}, False)):
            now = [0]
            with mock.patch.object(su, "launchers", lambda: seen(now[0])):
                self.assertEqual(want, su.comes_up({1}, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    def test_removal_takes_back_every_change_oldest_state_last(self):
        profile, done, root = self.root / "MO2" / "profiles" / "P", [], self.root
        modops.write_json(root / "config" / "local-settings.json", {"mo2_root": str(root / "MO2")})
        dvr, mpo = ({"name": n, "kind": "reg", **dict(zip(("hive", "key", "value"), hw.OS_REGISTRY[n]))} for n in ("game_dvr", "mpo"))
        plan = {"name": "power_plan", "kind": "cmd", "made": True, "previous": "381b4222-f694-41f0-9685-ff5bb260df2e"}
        def fill():
            done.clear()
            for age, name in ((9, "first"), (5, "second"), (1, "third")):
                modops.atomic_replace_bytes(at := root / ".bootstrap" / "elevate" / name / "rollback.json", b"{}", make_parents=True)
                os.utime(at, (time.time() - age,) * 2)
            for day, steps in ((1, [plan, {**dvr, "previous": None}, {**mpo, "previous": None}]), (2, [{**dvr, "previous": 1}])):
                modops.write_json(profile / f"os-optimize-backup-{day}.json", {"schema": "modops.os-optimize-backup.v1", "steps": steps})
        def helper(ps1, task, sha, rollback):
            done.append(task.parent.name)
            if stuck: task.with_name("left.txt").write_text("defender_exclusions", "utf-8")
            return 28 if stuck and task.parent.name == "second" else 0
        def elevated(exe, params):  # maybe under another account: it must not touch the user's settings
            done.append("prompt")
            return answer or su.undo_windows(root, system=True)
        run = lambda argv: mock.Mock(returncode=int(argv[1] == "/delete"), stdout=b"no plan of ours", stderr=b"")  # our power plan is gone already
        user, pc = [("HKCU", 1), ("HKCU", None)], [("HKLM", None), "third", "second", "first"]
        with mock.patch.multiple(el, _shell_execute=elevated, launch_elevated=helper), mock.patch.multiple(hw, _run=run, _reg_write=lambda hive, key, name, value: done.append((hive, value))):
            for answer, stuck, code in ((0, False, 0), (0, True, 1), (22, False, 22)):
                fill()
                with mock.patch.object(su, "print", return_value=None) as said: self.assertEqual(code, su.undo_windows(root))
                self.assertEqual([*user, "prompt", *([] if answer else pc)], done)
                self.assertEqual("defender_exclusions" if stuck else "", said.call_args[0][0] if said.called else "")
                self.assertEqual(0 if not code else 2, len(list(profile.glob("*.json"))))
            shutil.rmtree(root / ".bootstrap")
            modops.write_json(profile / "os-optimize-backup-1.json", {"schema": "modops.os-optimize-backup.v1", "steps": []})
            done.clear()
            self.assertEqual((0, [("HKCU", 1)]), (su.undo_windows(root), done))  # nothing of the PC was changed: nobody is asked
    def test_the_trial_start_runs_the_new_modules(self):
        new = self.base / "trial" / "tools"
        shutil.copytree(ROOT / "tools", new, ignore=lambda at, names: [n for n in names if not n.endswith(".py")])
        shutil.copytree(ROOT / "config", new.parent / "config")
        (new / "modops_shared.py").write_text((new / "modops_shared.py").read_text("utf-8") + "\nTRIAL = 1\n", "utf-8")
        text = (new / "modops.py").read_text("utf-8")
        (new / "modops.py").write_text(text.replace("\nimport ", "\nfrom modops_shared import TRIAL\nimport ", 1), "utf-8")
        real = lambda argv, **kw: mock.Mock(stdout="a" * 40) if argv[-1] == "--version" else subprocess.run(argv, capture_output=True, text=True, **kw)
        embedded = {"PYTHONSAFEPATH": "1", "PYTHONPATH": str(ROOT / "tools")}  # as python-*._pth: the installed tools, never the script's folder
        with mock.patch.dict(os.environ, embedded), mock.patch.object(su, "run_hidden", real):
            self.assertTrue(self.starts(new.parent))
            (new / "modops_shared.py").write_text("broken(", "utf-8")
            self.assertFalse(self.starts(new.parent))
    def test_mo2_goes_to_the_best_drive_when_the_program_lives_with_its_user(self):
        for user, drive in (("alice", "C:"), ("alice", "E:"), ("\u738b\u5c0f\u660e", "D:")):
            pc = mock.Mock(project=self.base / user / "AppData/Local/Programs/DragonBreak", best={"drive": drive}, **{"ops.writable.return_value": True})
            with mock.patch.object(Path, "home", return_value=self.base / user): self.assertEqual(Path(drive + "\\DBW"), boot.Bootstrap.home(pc))

class Gates(unittest.TestCase):
    def test_defender(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(su, "SCANNER", Path(sys.executable)), mock.patch("builtins.print") as said:
            answer = lambda text: lambda argv, **kw: mock.Mock(stdout=text(Path(argv[argv.index("-File") + 1])))
            hit = lambda at: f"found 1 threats.\r\nLIST OF DETECTED THREATS\r\n file : {at / '1-b.exe'}\r\n".encode()
            for text, want in ((lambda at: b"found no threats", None), (lambda at: b"Failed with hr = 0x800106ba", None), (hit, "b.exe"), (lambda at: (at / "0-a.dll").unlink() or b"found no threats", "a.dll")):
                for name in ("a.dll", "b.exe", "c.dds"): (Path(td) / name).write_bytes(b"x")
                got = su.defender_hit(td, "Mod 1.0", run=answer(text))
                self.assertEqual((want is None, 3 if want is None else 1), (got is None, len(os.listdir(td))))
                self.assertTrue(want is None or want in got and "不會安裝" in got and modops.deferrable_install_error(modops.ModopsError(got)), got)  # only this mod waits
            self.assertEqual(1, said.call_count)  # Defender off: said once, not a reason to stop
    def test_privacy(self):
        mail, home = "jane.doe" + "@" + "gmail.com", "C:" + "\\Users\\" + "jdoe\\x"
        for data, want in ((mail, ["e-mail"]), (home, ["user path"]), ("gh" + "p_" + "a" * 36, ["key"]), ("by JaneDoe99", ["account"]), ("bot@users.noreply.github.com C:/Us" + "ers/alice/x", [])):
            for raw in (data.encode(), b"\0\0" + data.encode("utf-16-le")): self.assertEqual(want, privacy.hits("config/x.json", raw, {"janedoe99"}), data)
        with mock.patch.object(privacy, "git", return_value=b"") as git, mock.patch.object(privacy, "scan", return_value={"a": ["key"]}), mock.patch("builtins.print"):
            self.assertEqual(1, privacy.main(["export", str(ROOT / "never-made")]))
            self.assertFalse((ROOT / "never-made").exists() or any("init" in c.args for c in git.mock_calls))
    def test_one_stuck_step_never_holds_back_the_others(self):
        block = re.search(r"(?ms)^if \(\$Rollback\) \{$.*?^\}$", (ROOT / "tools" / "bootstrap-elevated.ps1").read_text("utf-8-sig"))[0].replace("exit ", "return ")
        with tempfile.TemporaryDirectory() as td:
            modops.write_json(Path(td) / "rollback.json", {"schema": "dragonbreak.elevation-rollback.v1", "run_id": "r", "actions": ["defender_exclusions", "pagefile", "long_paths"], "dbw_added": ["E:\\Game"]})
            fakes = "function Restore-Values($S, $Which) { if ($Which -contains 'pagefile') { throw 'x' }\n Add-Content (Join-Path $RunDir 'done.txt') $Which }\nfunction Remove-MpPreference($ExclusionPath) { throw 'another antivirus' }\n"
            script = f"$ErrorActionPreference = 'Stop'\n$Rollback, $RunId, $RunDir = $true, 'r', '{td}'\n$HashFile = '{td}\\rollback.json'\n{fakes}function Go {{\n{block}\n}}\nexit (Go)\n"
            (Path(td) / "t.ps1").write_text(script, "utf-8-sig")
            code = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(td) / "t.ps1")], capture_output=True, timeout=CHILD_LIMIT).returncode
            self.assertEqual((28, ["defender_exclusions", "pagefile"], ["defender_exclusions", "long_paths"]), (code, *((Path(td) / n).read_text("utf-8").split() for n in ("left.txt", "done.txt"))))
    @unittest.skipUnless(shutil.which("powershell.exe"), "PowerShell 5.1 unavailable")
    def test_home_and_removal(self):
        with tempfile.TemporaryDirectory() as td:
            zipped, home, env = Path(td) / "zip", Path(td) / "la" / "Programs" / "DragonBreak", {**os.environ, "LOCALAPPDATA": str(Path(td) / "la")}
            program(zipped, "v", [])
            shutil.copy2(ROOT / "tools" / "setup.ps1", zipped / "tools")
            shell = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
            setup = lambda at, *args: subprocess.run([*shell, str(at / "tools" / "setup.ps1"), "-LinkFolder", td, *args], env=env, capture_output=True, timeout=CHILD_LIMIT, check=True)
            links = lambda: {p.parent.name for p in Path(td).glob("*/Dragon Break Workshop.lnk")}
            setup(zipped)
            self.assertFalse(home.exists() or links())  # only a preview
            setup(zipped, "-Apply")
            self.assertEqual((tree(zipped), {"Programs", "Desktop"}), (tree(home), links()))
            (home / "tools" / "modops.py").unlink()
            setup(zipped, "-Apply")  # an exe without its tools is not an installation
            self.assertEqual(tree(zipped), tree(home))
            for kept in ("MO2/mods/a", ".bootstrap/game-before/b"): modops.atomic_replace_bytes(home / kept, b"k", make_parents=True)
            setup(home, "-Remove", "-Apply")
            self.assertEqual((["MO2/mods/a", ".bootstrap/game-before/b"], set()), (sorted(tree(home), key=len), links()))
