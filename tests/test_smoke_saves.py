import unittest
from unittest import mock
from types import SimpleNamespace
import os
from pathlib import Path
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
        self.assertEqual("BOOTED",result["status"])
        self.assertFalse(result["result"]["verified"])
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

    def test_live_soak_foregrounds_owned_pid_and_verifies_each_command(self):
        import modops_stability
        from unittest.mock import call
        process=mock.Mock()
        process.poll.return_value=0
        with mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{88}]), \
             mock.patch.object(modops,"skyrim_running",return_value=True), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value=None), \
             mock.patch.object(modops_stability,"latest_crash",return_value=None), \
             mock.patch.object(modops_stability,"stop_owned_skyrim"), \
             mock.patch.object(modops_stability.subprocess,"Popen",return_value=process), \
             mock.patch.object(modops_stability,"_foreground_owned_skyrim",return_value=True) as focus, \
             mock.patch.object(modops_stability,"_win_keyboard_command") as send, \
             mock.patch.object(modops_stability,"_data_loaded",side_effect=[False,True]), \
             mock.patch.object(modops_stability,"MENU_SETTLE",0), \
             mock.patch.object(modops_stability.time,"sleep"):
            result=modops_stability.live_soak_probe(self.ctx,minutes=1)
        self.assertTrue(result["verified"])
        self.assertEqual(len(modops_stability.SOAK_CELLS),len(result["sent_commands"]))
        self.assertEqual(len(modops_stability.SOAK_CELLS),focus.call_count)
        self.assertEqual([call("coc "+x) for x in modops_stability.SOAK_CELLS],
                         [c for c in send.call_args_list if c.args[0].startswith("coc ")])

    def test_live_soak_types_nothing_before_the_main_menu(self):
        import modops_stability
        process=mock.Mock()
        process.poll.return_value=0
        alive=iter([True,True,False])
        with mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{88},set()]), \
             mock.patch.object(modops,"skyrim_running",side_effect=lambda: next(alive,False)), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value=None), \
             mock.patch.object(modops_stability,"latest_crash",return_value=None), \
             mock.patch.object(modops_stability,"stop_owned_skyrim"), \
             mock.patch.object(modops_stability.subprocess,"Popen",return_value=process), \
             mock.patch.object(modops_stability,"_win_keyboard_command") as send, \
             mock.patch.object(modops_stability,"_data_loaded",return_value=False), \
             mock.patch.object(modops_stability.time,"sleep"):
            result=modops_stability.live_soak_probe(self.ctx,minutes=1)
        self.assertEqual(("PROCESS_EXIT","loading"),(result["reason"],result["stage"]))
        send.assert_not_called()

    def test_data_loaded_reads_only_this_launch_log(self):
        import modops_stability
        log=Path(self.ctx.ini)/"SKSE"/"skse64.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        log.write_text("dispatch message (8) to plugin listeners\n",encoding="utf-8")
        self.assertTrue(modops_stability._data_loaded(self.ctx,0))
        self.assertFalse(modops_stability._data_loaded(self.ctx,log.stat().st_mtime+60))
        log.write_text("dispatch message (5) to plugin listeners\n",encoding="utf-8")
        self.assertFalse(modops_stability._data_loaded(self.ctx,0))

    def test_isolation_sync_runs_before_each_probe_attempt(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"settings.ini","LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Kept\n")
        modops.write_text(self.ctx.profile_dir/"plugins.txt","*Kept.esp\n")
        folder=self.mo2/"mods"/"Kept"
        folder.mkdir()
        (folder/"Kept.esp").write_bytes(b"TES4"+bytes(24))
        observed=[]
        def probe(*args,**kwargs):
            observed.append(synced.call_count)
            return {"crashed":False,"process_alive":True,"verified":True}
        with mock.patch.object(modops_stability,"_sync_active_plugins_after_isolation",
                               wraps=modops_stability._sync_active_plugins_after_isolation) as synced:
            result=modops_stability.soak(self.ctx,launcher=probe,minutes=1)
        self.assertEqual("PASS",result["status"])
        self.assertEqual([1],observed)
        self.assertEqual(2,synced.call_count)  # attempt and final-state sync

    def test_dll_dialog_disables_only_highest_priority_provider(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"settings.ini","LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Low\n+High\n")
        for mod in ("Low","High"):
            folder=self.mo2/"mods"/mod/"SKSE"/"Plugins"
            folder.mkdir(parents=True)
            (folder/"Broken.dll").write_bytes(mod.encode())
        calls=[]
        def probe(ctx,minutes,qa_save):
            calls.append(True)
            return ({"crashed":True,"reason":"DLL_DIALOG","dlls":["Broken.dll"]}
                    if len(calls)==1 else
                    {"crashed":False,"process_alive":True,"verified":True})
        result=modops_stability.soak(self.ctx,launcher=probe,minutes=1)
        self.assertEqual("PASS",result["status"])
        self.assertEqual(["High"],result["dll_dialog_disabled"])
        modlist=(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8")
        self.assertIn("+Low",modlist)
        self.assertIn("-High",modlist)


    def test_plugin_named_dialog_disables_that_mod(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"settings.ini","LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+Infinity UI 2.1.3 1.7.104\n+Other\n")
        for mod in ("Infinity UI 2.1.3 1.7.104","Other"):
            folder=self.mo2/"mods"/mod/"SKSE"/"Plugins"
            folder.mkdir(parents=True)
            (folder/(mod[:5]+".dll")).write_bytes(b"x")
        calls=[]
        def probe(ctx,minutes,qa_save):
            calls.append(True)
            return ({"crashed":True,"reason":"DLL_DIALOG","dlls":["Infinity UI"]}
                    if len(calls)==1 else
                    {"crashed":False,"process_alive":True,"verified":True})
        result=modops_stability.soak(self.ctx,launcher=probe,minutes=1)
        self.assertEqual(["Infinity UI 2.1.3 1.7.104"],result["dll_dialog_disabled"])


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



class FinalLaunchSmoke(FakeMO2, unittest.TestCase):
    def test_final_launch_rejects_existing_and_checks_dialog_and_survival(self):
        import modops_stability
        with mock.patch.object(modops,"skyrim_running",return_value=True), \
             mock.patch.object(modops.time,"sleep") as slept, \
             mock.patch.object(modops.subprocess,"Popen") as started:
            with self.assertRaisesRegex(modops.ModopsError,"already running"):
                modops.launch(self.ctx)
            started.assert_not_called()
            self.assertEqual(15,slept.call_count)
        # A QA session that is still exiting is waited for, then launch proceeds.
        with mock.patch.object(modops,"skyrim_running",side_effect=[True,False]), \
             mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{99},{99}]), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value=None), \
             mock.patch.object(modops,"backup_saves"), \
             mock.patch.object(modops.subprocess,"Popen"), \
             mock.patch.object(modops.time,"monotonic",side_effect=[0,0,0,1,61]), \
             mock.patch.object(modops.time,"sleep"), \
             mock.patch("builtins.print"):
            self.assertTrue(modops.launch(self.ctx,timeout=10))
        with mock.patch.object(modops,"skyrim_running",return_value=False), \
             mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{99},{99}]), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value=None), \
             mock.patch.object(modops,"backup_saves"), \
             mock.patch.object(modops.subprocess,"Popen"), \
             mock.patch.object(modops.time,"monotonic",side_effect=[0,0,0,1,61]), \
             mock.patch.object(modops.time,"sleep"), \
             mock.patch("builtins.print") as printed:
            self.assertTrue(modops.launch(self.ctx,timeout=10))
            printed.assert_any_call("[launch] BOOTED")
        with mock.patch.object(modops,"skyrim_running",return_value=False), \
             mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{99}]), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value="Bad.dll"), \
             mock.patch.object(modops,"backup_saves"), \
             mock.patch.object(modops.subprocess,"Popen"), \
             mock.patch.object(modops.time,"monotonic",side_effect=[0,0,0,1]):
            with self.assertRaisesRegex(modops.ModopsError,"Bad.dll"):
                modops.launch(self.ctx,timeout=10)
        with mock.patch.object(modops,"skyrim_running",return_value=False), \
             mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{99},set()]), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value=None), \
             mock.patch.object(modops,"backup_saves"), \
             mock.patch.object(modops,"newest_crash",return_value="synthetic crash"), \
             mock.patch.object(modops.subprocess,"Popen"), \
             mock.patch.object(modops.time,"monotonic",side_effect=[0,0,0,1]):
            with self.assertRaisesRegex(modops.ModopsError,"exited during 60 s"):
                modops.launch(self.ctx,timeout=10)

if __name__ == "__main__":
    unittest.main()
