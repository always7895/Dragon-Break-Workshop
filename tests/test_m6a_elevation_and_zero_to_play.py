"""M6-A: elevated OS optimize handoff, can_elevate gates, restore validation before UAC, Auto HDR audit row, bootstrap CLI."""
import json, os, shlex, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_bootstrap as bs, modops_elevate as el, modops_hardware as hw
RESULT = "os-optimize-result.json"
GAME = Path("E:/Games/Skyrim Special Edition")
EXE = str(Path(GAME, "SkyrimSE.exe"))

def split(params): return [a.strip('"') for a in shlex.split(params, posix=False)]

class Launcher:
    """Stands in for the UAC prompt: records argv and writes the elevated child's result file."""
    def __init__(self, code=0, data=None): self.code, self.data, self.calls = code, data, []
    def __call__(self, exe, params):
        argv = split(params)
        self.calls.append((Path(exe), argv))
        if self.data is not None: Path(argv[argv.index("--result-file") + 1]).write_text(json.dumps(self.data), encoding="utf-8")
        return self.code

@unittest.skipUnless(os.name == "nt", "drive-letter paths and UAC are Windows only")
class ElevateOsOptimize(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(el, "_LATCH", []))
        self.modops = str(Path(el.__file__).with_name("modops.py").resolve())
    def head(self): return ["-B", self.modops, "optimize", "--os-only", "--no-elevate", "--json", "--result-file"]
    def test_apply_passes_exact_argv_and_marks_valid_result_elevated(self):
        run = Launcher(0, {"schema": "modops.os-optimize-apply.v1", "steps": []})
        code, res = el.elevate_os_optimize("apply", profile="ModOps-Main", mo2=self.tmp, catalog=self.tmp / "cat.json", include_mpo=True, launcher=run)
        (exe, argv), = run.calls
        self.assertEqual(Path(sys.executable).resolve(), exe)
        self.assertEqual(self.head(), argv[:7])
        self.assertEqual(RESULT, Path(argv[7]).name)
        self.assertEqual(["--profile", "ModOps-Main", "--mo2", str(self.tmp.resolve()), "--catalog", str((self.tmp / "cat.json").resolve()), "--apply", "--include-mpo"], argv[8:])
        self.assertEqual((0, True, []), (code, res["elevated"], res["steps"]))
        self.assertFalse(Path(argv[7]).exists(), "result folder is removed after the run")
    def test_audit_and_restore_argv(self):
        run = Launcher(0, {"schema": "modops.os-optimize.v1", "checks": {}})
        self.assertTrue(el.elevate_os_optimize("audit", profile="Main", launcher=run)[1]["elevated"])
        self.assertEqual(["--profile", "Main", "--audit"], run.calls[0][1][8:])
        (snap := self.tmp / "backup.json").write_text("{}", encoding="utf-8")
        run = Launcher(0, {"schema": "modops.os-optimize-restore.v1", "steps": []})
        self.assertTrue(el.elevate_os_optimize("restore", profile="Main", include_mpo=True, restore_path=snap, launcher=run)[1]["elevated"])
        self.assertEqual(["--profile", "Main", "--restore-os", str(snap.resolve())], run.calls[0][1][8:])
        with self.assertRaisesRegex(el.ElevationError, "MISSING_RESTORE_PATH"): el.elevate_os_optimize("restore", profile="Main", launcher=Launcher())
    def test_declined_missing_and_tampered_results(self):
        self.assertEqual((22, {"status": "ELEVATION_DECLINED", "exit_code": 22}), el.elevate_os_optimize("apply", profile="Main", launcher=Launcher(22, {"schema": "modops.os-optimize-apply.v1"})))
        self.assertEqual((29, {"status": "ELEVATION_FAILED", "exit_code": 29}), el.elevate_os_optimize("apply", profile="Main", launcher=Launcher(0)))
        self.assertEqual((5, {"status": "ELEVATION_FAILED", "exit_code": 5}), el.elevate_os_optimize("audit", profile="Main", launcher=Launcher(5, {"schema": "modops.os-optimize-apply.v1"})))
        self.assertEqual("ELEVATION_FAILED", el.elevate_os_optimize("apply", profile="Main", launcher=Launcher(0, ["modops.os-optimize-apply.v1"]))[1]["status"])
        self.assertEqual("ELEVATION_FAILED", el.elevate_os_optimize("apply", profile="Main", launcher=Launcher(0, {"schema": "x" * 70000}))[1]["status"])
    def test_reparse_result_file_is_refused(self):
        real, run = el.NativeHost.is_reparse, Launcher(0, {"schema": "modops.os-optimize-apply.v1"})
        with mock.patch.object(el.NativeHost, "is_reparse", lambda self, p: Path(p).name == RESULT or real(self, p)):
            res = el.elevate_os_optimize("apply", profile="Main", launcher=run)
        self.assertEqual((29, "RESULT_UNVERIFIED", []), (res[0], res[1]["status"], run.calls))
    def test_result_folder_swapped_for_a_junction_while_elevated_is_not_read(self):
        real, swapped = el.NativeHost.is_reparse, []
        class Swap(Launcher):
            def __call__(self, exe, params):
                code = super().__call__(exe, params)
                swapped.append(1)
                return code
        fake = lambda self, p: bool(swapped) and Path(p).name.startswith("dbw-osopt-") or real(self, p)
        run = Swap(0, {"schema": "modops.os-optimize-apply.v1", "steps": ["planted"]})
        with mock.patch.object(el.NativeHost, "is_reparse", fake), mock.patch.object(el, "_read_json", side_effect=AssertionError("read")):
            res = el.elevate_os_optimize("apply", profile="Main", launcher=run)
        self.assertEqual((29, {"status": "RESULT_UNVERIFIED", "exit_code": 29}, 1), (res[0], res[1], len(run.calls)))
    def test_symlinked_result_or_reparse_temp_base_never_prompts(self):
        real_link, run = Path.is_symlink, Launcher(0, {"schema": "modops.os-optimize.v1"})
        with mock.patch.object(Path, "is_symlink", lambda p: p.name == RESULT or real_link(p)):
            self.assertEqual("RESULT_UNVERIFIED", el.elevate_os_optimize("audit", profile="Main", launcher=run)[1]["status"])
        real, base = el.NativeHost.is_reparse, Path(tempfile.gettempdir()).absolute()
        with mock.patch.object(el.NativeHost, "is_reparse", lambda self, p: Path(p) == base or real(self, p)):
            self.assertEqual((29, "RESULT_UNVERIFIED"), (lambda r: (r[0], r[1]["status"]))(el.elevate_os_optimize("audit", profile="Main", launcher=run)))
        self.assertEqual([], run.calls)
    def test_game_root_is_validated_and_forwarded(self):
        run = Launcher(0, {"schema": "modops.os-optimize.v1"})
        el.elevate_os_optimize("audit", profile="Main", game_root=self.tmp, launcher=run)
        self.assertEqual(["--profile", "Main", "--game-root", str(self.tmp.resolve()), "--audit"], run.calls[0][1][8:])
        with self.assertRaisesRegex(el.ElevationError, "UNSAFE_PATH"): el.elevate_os_optimize("audit", profile="Main", game_root="C:\\Games%TEMP%", launcher=run)
        self.assertEqual(1, len(run.calls))
    def test_verify_safe_result_path(self):
        (ok := self.tmp / RESULT).write_text("{}", encoding="utf-8")
        self.assertTrue(el.verify_safe_result_path(ok))
        self.assertTrue(el.verify_safe_result_path(self.tmp / "missing.json"))
        self.assertFalse(el.verify_safe_result_path("\\\\server\\share\\r.json"))
        real = el.NativeHost.is_reparse
        for name in (self.tmp.name, RESULT):
            with self.subTest(reparse=name), mock.patch.object(el.NativeHost, "is_reparse", lambda self, p, n=name: Path(p).name == n or real(self, p)):
                self.assertFalse(el.verify_safe_result_path(ok))
        with mock.patch.object(Path, "is_symlink", lambda p: p.name == RESULT): self.assertFalse(el.verify_safe_result_path(ok))
    def test_invalid_action_profile_and_paths_never_prompt(self):
        run = Launcher(0, {"schema": "modops.os-optimize.v1"})
        with self.assertRaisesRegex(el.ElevationError, "UNSUPPORTED_ACTION"): el.elevate_os_optimize("delete", profile="Main", launcher=run)
        for bad in ("", ".", "..", "Main.", " Main", "Main ", "-x", "a/b", "a\\b", "C:x", 'a"b', "a\tb", "a\nb", "a\x00b", None, 3):
            with self.subTest(profile=bad), self.assertRaisesRegex(el.ElevationError, "INVALID_PROFILE"): el.elevate_os_optimize("audit", profile=bad, launcher=run)
        for kw in ({"mo2": "C:\\Mods%TEMP%"}, {"catalog": "\\\\server\\share\\cat.json"}, {"mo2": 'C:\\a"b'}, {"mo2": "\\/srv/sh"}, {"mo2": "/\\srv\\sh"}):
            with self.subTest(**kw), self.assertRaisesRegex(el.ElevationError, "UNSAFE_PATH"): el.elevate_os_optimize("audit", profile="Main", launcher=run, **kw)
        self.assertEqual([], run.calls)
    def test_profile_with_spaces_and_cjk_is_one_argument(self):
        run = Launcher(0, {"schema": "modops.os-optimize.v1"})
        el.elevate_os_optimize("audit", profile="Dragon Break 主檔", launcher=run)
        self.assertEqual(["--profile", "Dragon Break 主檔", "--audit"], run.calls[0][1][8:])
    def test_latch_and_noninteractive_refuse_a_prompt(self):
        with mock.patch.object(el, "_shell_execute", side_effect=AssertionError("UAC prompt")):
            self.assertEqual("ELEVATION_REQUIRED_NONINTERACTIVE", el.elevate_os_optimize("audit", profile="Main")[1]["status"])
            el._LATCH.append("earlier")
            self.assertEqual((22, "ELEVATION_ALREADY_USED"), (lambda r: (r[0], r[1]["status"]))(el.elevate_os_optimize("audit", profile="Main")))
        with self.assertRaises(el.ElevationError) as cm: el._shell_execute("powershell.exe", "")
        self.assertEqual(22, cm.exception.code)

class CanElevate(unittest.TestCase):
    def test_false_under_unittest(self):
        self.assertTrue(el.under_test_runner())
        self.assertFalse(el.can_elevate())
        self.assertFalse(el.console_interactive())
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_ci_actions_and_unattended_refuse(self):
        env = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS", "DBW_UNATTENDED")}
        with mock.patch.object(el, "under_test_runner", return_value=False), mock.patch.object(el, "visible_window_station", return_value=True):
            with mock.patch.dict(os.environ, env, clear=True): self.assertTrue(el.can_elevate())
            for k, v in (("CI", "1"), ("CI", "true"), ("GITHUB_ACTIONS", "true"), ("DBW_UNATTENDED", "1"), ("DBW_UNATTENDED", "yes")):
                with self.subTest(**{k: v}), mock.patch.dict(os.environ, {**env, k: v}, clear=True): self.assertFalse(el.can_elevate())
            with mock.patch.dict(os.environ, {**env, "CI": "false"}, clear=True): self.assertTrue(el.can_elevate())
        with mock.patch.object(el, "under_test_runner", return_value=False), mock.patch.object(el, "visible_window_station", return_value=False), mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(el.can_elevate())

def backup(tmp, steps, schema="modops.os-optimize-backup.v1"):
    (p := Path(tmp) / "os-optimize-backup.json").write_text(json.dumps({"schema": schema, "steps": steps}), encoding="utf-8")
    return p
GAME_MODE = {"name": "game_mode", "kind": "reg", "hive": "HKCU", "key": hw.OS_REGISTRY["game_mode"][1], "value": "AutoGameModeEnabled", "set": 1, "previous": 0}

class NeedsElevation(unittest.TestCase):
    def setUp(self): self.tmp = self.enterContext(tempfile.TemporaryDirectory())
    def test_os_needs_elevation(self):
        row = lambda **c: {"checks": {k: {"status": v} for k, v in c.items()}}
        self.assertFalse(hw.os_needs_elevation(row(game_mode="CHANGE", game_dvr="CHANGE", power_plan="CHANGE", hags="CHANGE")))
        self.assertTrue(hw.os_needs_elevation(row(ntfs_last_access="CHANGE")))
        self.assertTrue(hw.os_needs_elevation(row(ntfs_8dot3="CHANGE")))
        self.assertTrue(hw.os_needs_elevation({"checks": {"ntfs_8dot3": {"status": "UNKNOWN", "detail": "NEEDS_ELEVATION: access denied"}}}))
        self.assertFalse(hw.os_needs_elevation(row(mpo="CHANGE")))
        self.assertTrue(hw.os_needs_elevation(row(mpo="CHANGE"), include_mpo=True))
        self.assertFalse(hw.os_needs_elevation({}))
    def test_restore_needs_elevation_per_step(self):
        self.assertFalse(hw.restore_needs_elevation(backup(self.tmp, [GAME_MODE])))
        self.assertFalse(hw.restore_needs_elevation(backup(self.tmp, [{"name": "power_plan", "kind": "cmd", "previous": hw.HIGH_PLAN, "made": True}])))
        self.assertTrue(hw.restore_needs_elevation(backup(self.tmp, [GAME_MODE, {"name": "ntfs_8dot3", "kind": "cmd", "previous": 0, "drive": "E:"}])))
        self.assertTrue(hw.restore_needs_elevation(backup(self.tmp, [{"name": "ntfs_last_access", "kind": "cmd", "previous": 2}])))
        mpo = {"name": "mpo", "kind": "reg", "hive": "HKLM", "key": hw.OS_REGISTRY["mpo"][1], "value": "OverlayTestMode", "previous": None}
        self.assertTrue(hw.restore_needs_elevation(backup(self.tmp, [mpo])))
    def test_crafted_snapshots_raise_value_error(self):
        crafted = [[{"name": "ntfs_8dot3", "previous": 0, "drive": "C: & calc"}], [{"name": "ntfs_last_access", "previous": True}],
                   [{**GAME_MODE, "hive": "HKLM", "key": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"}], [{**GAME_MODE, "previous": "1"}],
                   [{"name": "power_plan", "previous": "x; calc", "made": False}], [{"name": "hags", "previous": 2}], ["ntfs_8dot3"], {"name": "mpo"}]
        for steps in crafted:
            with self.subTest(steps=steps), self.assertRaises(ValueError): hw.restore_needs_elevation(backup(self.tmp, steps))
        with self.assertRaises(ValueError): hw.restore_needs_elevation(backup(self.tmp, [GAME_MODE], schema="modops.os-optimize-apply.v1"))
        (junk := Path(self.tmp, "junk.json")).write_bytes(b"\xff\xfe not json")
        with self.assertRaises(ValueError): hw.restore_needs_elevation(junk)
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_crafted_restore_stops_before_uac_and_valid_one_elevates(self):
        import modops
        crafted = backup(self.tmp, [{"name": "ntfs_8dot3", "previous": 0, "drive": "C:\" & calc"}])
        args = SimpleNamespace(no_elevate=False, elevate=True, restore_os=crafted, apply=False, include_mpo=False, result_file=None, os_only=True)
        ctx = SimpleNamespace(profile="Main", mo2=Path(self.tmp), game=Path(self.tmp), catalogue=Path(self.tmp, "cat.json"), profile_dir=Path(self.tmp))
        uac = Launcher(0, {"schema": "modops.os-optimize-restore.v1", "steps": [{"name": "ntfs_8dot3", "status": "RESTORED"}]})
        with mock.patch.object(el, "is_admin", return_value=False), mock.patch.object(el, "can_elevate", return_value=True), mock.patch.object(el, "_LATCH", []), mock.patch.object(el, "_shell_execute", uac):
            with self.assertRaises(ValueError): modops._run_optimize(args, ctx)
            self.assertEqual([], uac.calls)
            args.restore_os = backup(self.tmp, [{"name": "ntfs_8dot3", "kind": "cmd", "previous": 0, "drive": "E:"}])
            res = modops._run_optimize(args, ctx)
        self.assertEqual((1, True, "RESTORED"), (len(uac.calls), res["elevated"], res["steps"][0]["status"]))
        self.assertEqual(["--restore-os", str(args.restore_os.resolve())], uac.calls[0][1][-2:])
        self.assertIn(["--game-root", str(Path(self.tmp).resolve())], [uac.calls[0][1][i:i + 2] for i in range(len(uac.calls[0][1]))])

def runner(_cmd): return SimpleNamespace(returncode=1, stdout=b"", stderr=b"unavailable")

class AutoHdrAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.values, self.reads = {}, []
        if os.name == "nt": self.enterContext(mock.patch("winreg.OpenKey", side_effect=AssertionError("live registry read")))
    def reg(self, hive, key, name):
        self.reads.append((hive, key, name))
        if isinstance(v := self.values.get(name), BaseException): raise v
        return v if key == hw.AUTOHDR_KEY else None
    def audit(self, hdr=True, **ctx):
        if hdr is not None: (self.tmp / "modops-hardware-report.json").write_text(json.dumps({"display": {"hdr_active": hdr}}), encoding="utf-8")
        return hw.audit_os_optimization(SimpleNamespace(profile_dir=self.tmp, **ctx), runner=runner, reg_reader=self.reg, cache_dirs=[])["checks"]
    def test_conflict_is_a_change_row(self):
        self.values[EXE] = "AppStatus=1;AutoHDREnable=2097;"
        row = self.audit(game=GAME)["auto_hdr"]
        self.assertEqual((True, "CHANGE", "CONFLICT", "DISABLE_AUTOHDR_FOR_SKYRIMSE"), (row["current"], row["status"], row["policy"], row["action"]))
        self.assertIn(("HKCU", hw.AUTOHDR_KEY, EXE), self.reads)
    def test_app_entry_overrides_global_and_other_states(self):
        self.values.update({hw.AUTOHDR_GLOBAL: "AutoHDREnable=1;", EXE: "AutoHDREnable=0;"})
        self.assertEqual(("OPTIMAL", "CS_HDR"), (lambda r: (r["status"], r["policy"]))(self.audit(game=GAME)["auto_hdr"]))
        del self.values[EXE]
        self.assertEqual("CHANGE", self.audit(game=GAME)["auto_hdr"]["status"])
        self.assertEqual(("OPTIMAL", "SDR_DESKTOP"), (lambda r: (r["status"], r["policy"]))(self.audit(False, game=GAME)["auto_hdr"]))
        self.assertEqual(("OPTIMAL", "AUTOHDR"), (lambda r: (r["status"], r["policy"]))(self.audit(game=GAME, cs_hdr=False)["auto_hdr"]))
        self.assertEqual("CHANGE", self.audit(None, game=GAME)["auto_hdr"]["status"], "no hardware report assumes the HDR target")
    def test_unreadable_is_unknown_and_game_exe_wins(self):
        self.assertEqual(("UNKNOWN", "AUTOHDR_UNVERIFIED", None), (lambda r: (r["status"], r["policy"], r["current"]))(self.audit(game=GAME)["auto_hdr"]))
        self.values[hw.AUTOHDR_GLOBAL] = PermissionError(5, "Access is denied")
        self.assertEqual("UNKNOWN", self.audit(game=GAME)["auto_hdr"]["status"])
        self.values.clear()
        self.values["D:\\Other\\SkyrimSE.exe"] = "AutoHDREnable=1;"
        self.assertEqual("CHANGE", self.audit(game=GAME, game_exe="D:\\Other\\SkyrimSE.exe")["auto_hdr"]["status"])
    def test_no_game_keeps_the_old_audit_shape(self):
        checks = self.audit()
        self.assertNotIn("auto_hdr", checks)
        self.assertFalse(any(k == hw.AUTOHDR_KEY for _h, k, _n in self.reads))
        res = hw.apply_os_optimization(SimpleNamespace(profile_dir=self.tmp, game=GAME), runner=runner, reg_reader=self.reg, cache_dirs=[])
        self.assertIn("auto_hdr", res["audit"]["checks"])
        self.assertNotIn("auto_hdr", [s["name"] for s in res["steps"]], "Auto HDR is surfaced, never written")

class BootstrapCli(unittest.TestCase):
    def test_result_unverified_returns_nonzero_exit_code(self):
        import modops
        self.assertTrue(modops._skip_hostlock(["modops.py", "optimize", "--os-only", "--no-elevate", "--result-file", "r.json"]))
        self.assertFalse(modops._skip_hostlock(["modops.py", "optimize", "--apply"]))
        with tempfile.TemporaryDirectory(prefix="dbw-resunv-") as td:
            p = Path(td)
            (p / "profiles" / "Main").mkdir(parents=True)
            with mock.patch.object(modops, "_run_optimize", return_value={"elevation": "RESULT_UNVERIFIED", "exit_code": 29}), \
                 mock.patch("builtins.print"):
                self.assertEqual(1, modops.main(["optimize", "--profile", "Main", "--mo2", str(p), "--elevate", "--os-only", "--json"]))
    def test_dangling_profile_flag_stops_before_provisioning(self):
        with mock.patch.object(bs, "Bootstrap", side_effect=AssertionError("provisioned")), mock.patch("sys.stderr"):
            self.assertEqual(2, bs.main(["go", "--profile"]))
            self.assertEqual(2, bs.main(["go", "--profile", "--size", "1000"]))
            self.assertEqual(2, bs.main(["update"]))
            self.assertEqual(2, bs.main([]))
        with mock.patch.object(bs, "Bootstrap") as boot, mock.patch.dict(sys.modules, {"modops": SimpleNamespace(main=lambda a: 0)}):
            self.assertEqual(0, bs.main(["go", "--profile", "Main", "--size", "1000"]))
            boot.return_value.go_sizes.return_value = ["smoke", "1500"]
            seen = []
            sys.modules["modops"].main = lambda a: seen.append(a) or 0
            self.assertEqual(0, bs.main(["go", "--profile", "Main"]))
        self.assertEqual(("Main", [["go", "--profile", "Main", "--size", n] for n in ("smoke", "1500")]), (boot.call_args.kwargs["profile"], seen))
if __name__ == "__main__": unittest.main()
