import unittest
from unittest import mock
from types import SimpleNamespace
import os
from fixture import FakeMO2, modops


class SavesSmoke(FakeMO2, unittest.TestCase):
    def test_formal_and_local_saves_copied_without_changes(self):
        formal = self.ini / "Saves"
        local = self.mo2 / "profiles" / "Smoke" / "saves"
        formal.mkdir()
        local.mkdir(parents=True)
        (formal / "a.ess").write_bytes(b"formal")
        (local / "b.skse").write_bytes(b"local")
        backup = modops.backup_saves(self.ctx)
        self.assertEqual(b"formal", (backup / "formal" / "a.ess").read_bytes())
        self.assertEqual(b"local", (backup / "profile" / "b.skse").read_bytes())
        self.assertEqual(2, modops.load_json(backup / "manifest.json")["count"])
        self.assertEqual(b"formal", (formal / "a.ess").read_bytes())


class SoakIsolationSmoke(FakeMO2, unittest.TestCase):
    def test_crash_suspect_module_and_plugin_extraction(self):
        from modops_stability import crash_suspects
        report=crash_suspects(
            "CrashLogger 1.27\nCall Stack:\n[0] SkyrimSE.exe\n"
            "[1] CombatFix.dll +0x3B\nPlugins: RealCombat.esp\n")
        self.assertEqual("CombatFix.dll",report["first_module"])
        self.assertIn("RealCombat.esp",report["plugins"])

    def test_bisect_sixteen_mods_within_eight_launches(self):
        from modops_stability import bisect_culprit
        all_mods=[f"M{i:02d}" for i in range(16)]
        culprit="M11"
        calls=[]
        def crashed(enabled):
            calls.append(list(enabled))
            return culprit in enabled
        report=bisect_culprit(all_mods,crashed,limit=8)
        self.assertEqual(culprit,report["culprit"])
        self.assertTrue(report["confirmed"])
        self.assertLessEqual(report["launches"],8)
        self.assertEqual(report["launches"],len(calls))

    def test_qa_local_save_required_before_any_probe(self):
        from modops_stability import soak
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+SomeMod\n")
        with self.assertRaisesRegex(ValueError,"LocalSaves=true"):
            soak(self.ctx,qa_save=None,
                 launcher=lambda *_a,**_kw: self.fail("launcher must not run"))
        external=self.ini/"Saves"/"real.ess"
        external.parent.mkdir()
        external.write_bytes(b"formal")
        with self.assertRaisesRegex(ValueError,"inside profile-local saves"):
            soak(self.ctx,qa_save=str(external),
                 launcher=lambda *_a,**_kw: self.fail("launcher must not run"))

    def test_main_menu_coc_needs_only_local_saves_and_never_loads_formal(self):
        from modops_stability import soak
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"settings.ini",
                          "[General]\nLocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+TestMod\n")
        (self.mo2/"mods"/"TestMod").mkdir()
        formal=self.ini/"Saves"/"Important.ess"
        formal.parent.mkdir()
        formal.write_bytes(b"untouched")
        runs=[]
        def probe(ctx,minutes,qa_save):
            runs.append(qa_save)
            return {"crashed":False,"process_alive":True,
                    "reason":"PROCESS_ALIVE_NO_NEW_LOG"}
        result=soak(self.ctx,qa_save=None,launcher=probe,minutes=1)
        self.assertEqual("PASS",result["status"])
        self.assertEqual([None],runs)
        self.assertEqual(b"untouched",formal.read_bytes())
        self.assertFalse(result["formal_saves_loaded"])

    def test_mock_soak_crash_suspect_disables_only_culprit(self):
        from modops_stability import soak
        self.ctx.profile_dir.mkdir()
        saves=self.ctx.profile_dir/"saves"
        saves.mkdir()
        qa=saves/"Disposable_QA.ess"
        qa.write_bytes(b"fake QA save")
        modops.write_text(self.ctx.profile_dir/"settings.ini",
                          "[General]\nLocalSaves = true\nLocalSettings = true\n")
        names=["MyMod","OtherMod","AlreadyGood"]
        for name in names:
            (self.mo2/"mods"/name).mkdir()
        modops.write_text(self.ctx.profile_dir/"modlist.txt",
                          "".join("+"+n+"\n" for n in names))
        calls=[]
        def fake_launcher(ctx,minutes,qa_save):
            from modops_conflicts import ordered_mods
            active=ordered_mods(ctx.profile_dir)
            calls.append(active)
            return ({"crashed":True,"reason":"NEW_CRASH_LOG",
                     "crash":{"suspects":{"modules":["MyMod.dll"]}}}
                    if "MyMod" in active else
                    {"crashed":False,"process_alive":True,
                     "reason":"PROCESS_ALIVE_NO_NEW_LOG"})
        report=soak(self.ctx,qa_save=str(qa),launcher=fake_launcher,minutes=1)
        self.assertEqual("CULPRIT",report["status"])
        self.assertEqual(["MyMod"],report["result"]["culprits"])
        self.assertLessEqual(report["launches"],8)
        self.assertEqual(2,len(calls))
        content=(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8")
        self.assertIn("-MyMod",content)
        self.assertIn("+OtherMod",content)
        self.assertTrue((self.ctx.profile_dir/"modops-soak.json").is_file())


    def test_isolation_deactivates_plugins_from_disabled_provider(self):
        from modops_stability import _sync_active_plugins_after_isolation
        from modops_conflicts import ordered_mods
        self.ctx.profile_dir.mkdir()
        folder=self.mo2/"mods"/"Kept"
        folder.mkdir()
        (folder/"Kept.esp").write_bytes(b"fake")
        hidden=self.mo2/"mods"/"Hidden"
        hidden.mkdir()
        (hidden/"Hidden.esp").write_bytes(b"fake")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Kept\n-Hidden\n")
        modops.write_text(self.ctx.profile_dir/"plugins.txt",
                          "*Kept.esp\n*Hidden.esp\n")
        self.assertEqual(["Kept"],ordered_mods(self.ctx.profile_dir))
        self.assertEqual(1,_sync_active_plugins_after_isolation(self.ctx))
        updated=(self.ctx.profile_dir/"plugins.txt").read_text(encoding="utf-8")
        self.assertIn("*Kept.esp",updated)
        self.assertIn("Hidden.esp",updated)
        self.assertNotIn("*Hidden.esp",updated)

    def test_soak_cleanup_only_targets_new_skyrim_pid(self):
        from modops_stability import stop_owned_skyrim
        from types import SimpleNamespace
        calls=[]
        def fake_runner(args,**kw):
            calls.append(list(args))
            if args[0]=="tasklist":
                return SimpleNamespace(returncode=0,
                    stdout='"SkyrimSE.exe","100","Console","1","1 K"\n'
                           '"SkyrimSE.exe","101","Console","1","1 K"\n')
            return SimpleNamespace(returncode=0,stdout="")
        stopped=stop_owned_skyrim({100},runner=fake_runner,windows=True)
        self.assertEqual([101],stopped)
        self.assertEqual(["taskkill","/PID","101","/T","/F"],calls[1])


    def test_keyboard_console_uses_wchar_and_checks_foreground_skyrim_pid(self):
        import modops_stability
        seen = []
        class API:
            def __init__(self, action):
                self.action=action
            def __call__(self, *args):
                return self.action(*args)
        def get_title(_hwnd, buf, _length):
            buf.value="Skyrim Special Edition"
            return 1
        def get_pid(_hwnd, pointer):
            pointer._obj.value=1234
            return 1
        def vk_scan(char):
            self.assertIsInstance(char, str)
            self.assertEqual(1,len(char))
            seen.append(char)
            return ord(char.upper()) if char != " " else 0x20
        def key_event(*args):
            self.assertEqual(4,len(args))
        user=SimpleNamespace(
            GetForegroundWindow=API(lambda: 777),
            GetWindowTextW=API(get_title),
            VkKeyScanW=API(vk_scan),
            GetWindowThreadProcessId=API(get_pid),
            keybd_event=API(key_event))
        with mock.patch.object(modops_stability.ctypes,"windll",
                               SimpleNamespace(user32=user)), \
             mock.patch.object(modops_stability,"skyrim_pids",
                               return_value={1234}), \
             mock.patch.object(modops_stability.time,"sleep",
                               return_value=None):
            modops_stability._win_keyboard_command("coc Riverwood")
        self.assertEqual(list("coc Riverwood"),seen)


class GrassPrecacheSmoke(FakeMO2, unittest.TestCase):
    def test_missing_grass_helper_never_claims_success(self):
        from modops_stability import grass_precache
        self.ctx.profile_dir.mkdir()
        with mock.patch.dict(os.environ, {"MODOPS_GRASS_PRECACHE_EXE":""}):
            first=grass_precache(self.ctx,execute=False)
            self.assertEqual("NEEDS_PRECACHE",first["status"])
            with self.assertRaisesRegex(ValueError,"requires MO2 Precache Grass plugin"):
                grass_precache(self.ctx,execute=True)
        self.assertFalse((self.game/"PrecacheGrass.txt").is_file())

    def test_disabled_grass_cache_does_not_count_as_ready(self):
        from modops_stability import grass_precache
        cache=self.mo2/"mods"/"Grass Cache"/"Grass"
        cache.mkdir(parents=True)
        (cache/"Cell.cgid").write_bytes(b"test")
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"modlist.txt","-Grass Cache\n")
        self.assertEqual("NEEDS_PRECACHE",grass_precache(self.ctx)["status"])
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Grass Cache\n")
        self.assertEqual("PREGENERATED",grass_precache(self.ctx)["status"])

    def test_optional_official_grass_suite_argv_and_generated_cache(self):
        from modops_stability import grass_precache
        self.ctx.profile_dir.mkdir()
        exe=self.base/"NGIO_Automation_Suite.exe"
        exe.write_bytes(b"test tool")
        calls=[]
        def run(argv,**kw):
            calls.append(argv)
            folder=self.mo2/"overwrite"/"Grass"
            folder.mkdir(parents=True)
            (folder/"Whiterun.cgid").write_bytes(b"synthetic grass")
            return SimpleNamespace(returncode=0)
        with mock.patch.dict(os.environ,{"MODOPS_GRASS_PRECACHE_EXE":str(exe)}), \
             mock.patch("modops_stability.subprocess.run",side_effect=run):
            report=grass_precache(self.ctx,execute=True)
        self.assertEqual("PASS",report["status"])
        self.assertIn("--unattended",calls[0][5])
        self.assertIn("--season all",calls[0][5])
        self.assertEqual(str(exe),calls[0][6])
        self.assertEqual("ALREADY_DONE",grass_precache(self.ctx)["status"])
        self.assertFalse((self.game/"PrecacheGrass.txt").exists())


if __name__ == "__main__":
    unittest.main()
