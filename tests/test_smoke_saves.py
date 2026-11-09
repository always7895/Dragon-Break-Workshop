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

    def test_unlaunchable_soak_reasons_stop_after_one_launch(self):
        from modops_stability import soak
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        for name in ("One", "Two", "Three"):
            (self.mo2 / "mods" / name).mkdir()
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+One\n+Two\n+Three\n")
        for reason in ("GAME_NOT_LAUNCHED", "MAIN_MENU_TIMEOUT",
                       "QA_DRIVER_UNVERIFIED", "SKYRIM_ALREADY_RUNNING"):
            with self.subTest(reason=reason):
                calls = []
                def probe(*_args, **_kwargs):
                    calls.append(reason)
                    return {"crashed": True, "reason": reason}
                result = soak(self.ctx, launcher=probe, minutes=1)
                self.assertEqual("UNRESOLVED", result["status"])
                self.assertEqual(reason, result["result"]["reason"])
                self.assertEqual(1, result["launches"])
                self.assertEqual([reason], calls)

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
        with self.assertRaisesRegex(ValueError,"qa_save is not supported without keyboard input"):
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

    def test_crash_reports_suspects_and_candidates_without_relaunching(self):
        from modops_stability import soak
        from modops_conflicts import ordered_mods
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        names = ["MyMod", "OtherMod", "AlreadyGood"]
        for name in names:
            (self.mo2 / "mods" / name).mkdir()
        modops.write_text(self.ctx.profile_dir / "modlist.txt",
                          "".join("+" + name + "\n" for name in names))
        modops.write_json(self.ctx.profile_dir / "modops-soak-good.json",
                          {"enabled_mods": ["AlreadyGood"]})
        original = ordered_mods(self.ctx.profile_dir)
        suspects = {"modules": ["MyMod.dll"], "plugins": ["OtherMod.esp"],
                    "first_module": "MyMod.dll"}
        for reason in ("PROCESS_EXIT", "NEW_CRASH_LOG"):
            for crash in ({"suspects": suspects}, None):
                with self.subTest(reason=reason, crash=crash):
                    launcher = mock.Mock(return_value={
                        "crashed": True, "reason": reason, "crash": crash})
                    report = soak(self.ctx, launcher=launcher, minutes=1)
                    self.assertEqual("UNRESOLVED", report["status"])
                    self.assertEqual(reason, report["result"]["reason"])
                    self.assertEqual([], report["result"]["culprits"])
                    self.assertEqual(suspects if crash else {}, report["result"]["suspects"])
                    self.assertEqual([n for n in original if n != "AlreadyGood"],
                                     report["result"]["candidate_mods"])
                    self.assertEqual(crash or {}, report["result"]["evidence"])
                    self.assertEqual(1, report["launches"])
                    launcher.assert_called_once()
                    self.assertEqual(original, ordered_mods(self.ctx.profile_dir))
                    self.assertFalse((self.ctx.profile_dir / "modops-quarantine.json").exists())

    def test_dll_dialog_relaunches_at_most_twice(self):
        from modops_stability import soak
        from modops_conflicts import ordered_mods
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        names = ["BadOne", "BadTwo", "BadThree", "Good"]
        for name in names:
            folder = self.mo2 / "mods" / name / "SKSE" / "Plugins"
            folder.mkdir(parents=True)
            (folder / (name + ".dll")).write_bytes(b"fixture")
        for limit in (None, 8, 2):
            with self.subTest(max_launches=limit):
                modops.write_text(self.ctx.profile_dir / "modlist.txt",
                                  "".join("+" + name + "\n" for name in names))
                modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {})
                calls = []
                def probe(*_args, **_kwargs):
                    calls.append(ordered_mods(self.ctx.profile_dir))
                    return {"crashed": True, "reason": "DLL_DIALOG",
                            "dlls": [names[len(calls) - 1] + ".dll"]}
                kwargs = {} if limit is None else {"max_launches": limit}
                report = soak(self.ctx, launcher=probe, minutes=1, **kwargs)
                expected_launches = 2 if limit == 2 else 3
                disabled = names[:expected_launches - 1]
                self.assertEqual("UNRESOLVED", report["status"])
                self.assertEqual("DLL_DIALOG", report["result"]["reason"])
                self.assertEqual(expected_launches, report["launches"])
                self.assertEqual(expected_launches, len(calls))
                self.assertEqual(disabled, report["dll_dialog_disabled"])
                self.assertEqual({name: "" for name in disabled},
                                 modops.load_json(self.ctx.profile_dir / "modops-quarantine.json"))
                for index, active in enumerate(calls):
                    self.assertEqual(set(names[index:]), set(active))
                self.assertEqual(set(names) - set(disabled),
                                 set(ordered_mods(self.ctx.profile_dir)))

    def test_crash_after_dll_dialog_does_not_trigger_another_retry(self):
        from modops_stability import soak
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Bad\n+Good\n")
        for name in ("Bad", "Good"):
            folder = self.mo2 / "mods" / name / "SKSE" / "Plugins"
            folder.mkdir(parents=True)
            (folder / (name + ".dll")).write_bytes(b"fixture")
        suspects = {"modules": ["Good.dll"]}
        launcher = mock.Mock(side_effect=[
            {"crashed": True, "reason": "DLL_DIALOG", "dlls": ["Bad.dll"]},
            {"crashed": True, "reason": "PROCESS_EXIT", "crash": {"suspects": suspects}},
        ])
        report = soak(self.ctx, launcher=launcher, minutes=1)
        self.assertEqual("UNRESOLVED", report["status"])
        self.assertEqual(2, report["launches"])
        self.assertEqual(2, launcher.call_count)
        self.assertEqual(["Bad"], report["dll_dialog_disabled"])
        self.assertEqual(suspects, report["result"]["suspects"])
        self.assertEqual(["Good"], report["result"]["candidate_mods"])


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


    def test_startup_ini_is_temporary_for_existing_and_missing_file(self):
        import modops_stability
        ini = self.ctx.profile_dir / "Skyrim.ini"
        self.ctx.profile_dir.mkdir()
        for original in (b"\xef\xbb\xbf[Display]\r\nfFoo=1\r\n[General]\r\nsStartingConsoleCommand=old\r\n", None):
            with self.subTest(original=original is not None):
                if original is None:
                    ini.unlink(missing_ok=True)
                else:
                    ini.write_bytes(original)
                process = mock.Mock()
                process.poll.return_value = 0
                def launch(*_args, **_kwargs):
                    self.assertIn(b"sStartingConsoleCommand = coc WhiterunOrigin", ini.read_bytes())
                    return process
                with mock.patch.object(modops_stability, "skyrim_pids", return_value=set()), \
                     mock.patch.object(modops, "skyrim_running", return_value=True), \
                     mock.patch.object(modops_stability, "skyrim_dll_dialog", return_value=None), \
                     mock.patch.object(modops_stability, "latest_crash", return_value=None), \
                     mock.patch.object(modops_stability, "stop_owned_skyrim"), \
                     mock.patch.object(modops_stability, "_data_loaded", return_value=True), \
                     mock.patch.object(modops_stability, "MENU_SETTLE", 0), \
                     mock.patch.object(modops_stability, "START_COMMAND", "coc WhiterunOrigin"), \
                     mock.patch.object(modops_stability.time, "sleep"), \
                     mock.patch.object(modops_stability.subprocess, "Popen", side_effect=launch):
                    result = modops_stability.live_soak_probe(self.ctx, minutes=1)
                self.assertEqual(("ALIVE", "WhiterunOrigin"), (result["reason"], result["cell"]))
                self.assertTrue(result["verified"])
                self.assertEqual(original, ini.read_bytes() if ini.exists() else None)

    def test_default_probe_leaves_skyrim_ini_untouched(self):
        import modops_stability
        ini = self.ctx.profile_dir / "Skyrim.ini"
        self.ctx.profile_dir.mkdir()
        ini.write_bytes(b"[General]\r\n")
        process = mock.Mock()
        process.poll.return_value = 0
        def launch(*_args, **_kwargs):
            self.assertEqual(b"[General]\r\n", ini.read_bytes())
            return process
        with mock.patch.object(modops_stability, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "skyrim_running", return_value=True), \
             mock.patch.object(modops_stability, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(modops_stability, "latest_crash", return_value=None), \
             mock.patch.object(modops_stability, "stop_owned_skyrim"), \
             mock.patch.object(modops_stability, "_data_loaded", return_value=True), \
             mock.patch.object(modops_stability, "MENU_SETTLE", 0), \
             mock.patch.object(modops_stability.time, "sleep"), \
             mock.patch.object(modops_stability.subprocess, "Popen", side_effect=launch):
            result = modops_stability.live_soak_probe(self.ctx, minutes=1)
        self.assertEqual(("ALIVE", "main menu"), (result["reason"], result["cell"]))
        self.assertEqual(b"[General]\r\n", ini.read_bytes())

    def test_live_soak_dialog_during_observation_restores_ini(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        ini = self.ctx.profile_dir / "Skyrim.ini"
        ini.write_bytes(b"[General]\nMySetting=1\n")
        process = mock.Mock()
        process.poll.return_value = 0
        with mock.patch.object(modops_stability, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "skyrim_running", return_value=True), \
             mock.patch.object(modops_stability, "skyrim_dll_dialog",
                               side_effect=[None, "Broken.dll"]), \
             mock.patch.object(modops_stability, "latest_crash", return_value=None), \
             mock.patch.object(modops_stability, "stop_owned_skyrim"), \
             mock.patch.object(modops_stability, "_data_loaded", return_value=True), \
             mock.patch.object(modops_stability, "MENU_SETTLE", 0), \
             mock.patch.object(modops_stability.time, "sleep"), \
             mock.patch.object(modops_stability.subprocess, "Popen", return_value=process):
            result = modops_stability.live_soak_probe(self.ctx, minutes=1)
        self.assertEqual("DLL_DIALOG", result["reason"])
        self.assertEqual(["Broken.dll"], result["dlls"])
        self.assertEqual(b"[General]\nMySetting=1\n", ini.read_bytes())

    def test_live_soak_process_exit_during_observation_restores_missing_ini(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        ini = self.ctx.profile_dir / "Skyrim.ini"
        process = mock.Mock()
        process.poll.return_value = 0
        with mock.patch.object(modops_stability, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "skyrim_running",
                               side_effect=[True, True, True, False]), \
             mock.patch.object(modops_stability, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(modops_stability, "latest_crash", return_value=None), \
             mock.patch.object(modops_stability, "stop_owned_skyrim"), \
             mock.patch.object(modops_stability, "_data_loaded", return_value=True), \
             mock.patch.object(modops_stability, "MENU_SETTLE", 0), \
             mock.patch.object(modops_stability.time, "sleep"), \
             mock.patch.object(modops_stability.subprocess, "Popen", return_value=process):
            result = modops_stability.live_soak_probe(self.ctx, minutes=1)
        self.assertEqual("PROCESS_EXIT", result["reason"])
        self.assertFalse(ini.exists())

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
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+High\n+Low\n")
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
        self.assertEqual({"High": ""}, modops.load_json(self.ctx.profile_dir / "modops-quarantine.json"))


    def test_dialog_quarantine_persists_until_install_receipt_changes(self):
        from modops_stability import soak
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Good\n+Bad\n")
        (self.mo2 / "mods" / "Good").mkdir()
        bad = self.mo2 / "mods" / "Bad"
        plugin_dir = bad / "SKSE" / "Plugins"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "Bad.dll").write_bytes(b"bad DLL fixture")
        receipt = bad / ".modops-install.json"
        receipt.write_bytes(b'{"version":"first"}')
        calls = []
        def probe(*_args, **_kwargs):
            calls.append(True)
            if len(calls) == 1:
                return {"crashed": True, "reason": "DLL_DIALOG", "dlls": ["Bad.dll"]}
            return {"crashed": False, "process_alive": True, "verified": True, "reason": "ALIVE"}
        report = soak(self.ctx, launcher=probe, minutes=1)
        self.assertEqual("PASS", report["status"])
        self.assertEqual(["Bad"], report["dll_dialog_disabled"])
        quarantine_file = self.ctx.profile_dir / "modops-quarantine.json"
        self.assertEqual({"Bad": modops.sha256(receipt)}, modops.load_json(quarantine_file))
        entries = [self.entry("Good"), self.entry("Bad")]
        with mock.patch("builtins.print") as printed:
            modops.write_profile(self.ctx, entries)
        printed.assert_any_call("[quarantine] keeping Bad disabled (startup dialog)")
        modlist = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertIn("-Bad\n", modlist)
        self.assertIn("+Good\n", modlist)
        receipt.write_bytes(b'{"version":"updated"}')
        modops.write_profile(self.ctx, entries)
        modlist = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertIn("+Bad\n", modlist)
        self.assertEqual({}, modops.load_json(quarantine_file))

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

    def test_main_menu_stall_reports_evidence_without_relaunching(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"settings.ini","LocalSaves=true"+chr(10))
        modops.write_text(self.ctx.profile_dir/"modlist.txt",chr(10).join(["+A","+B",""]))
        for n in ("A","B"):
            (self.mo2/"mods"/n).mkdir(parents=True)
        stall={"cpu_seconds_in_10s":{"1":0.0},"thread_dump_sent":True,"thread_dumps":["d.log"]}
        calls=[]
        def probe(ctx,minutes,qa_save):
            calls.append(1)
            return {"crashed":True,"reason":"MAIN_MENU_TIMEOUT","stall":stall}
        result=modops_stability.soak(self.ctx,launcher=probe,minutes=1)
        self.assertEqual("UNRESOLVED",result["status"])
        self.assertEqual(stall,result["result"]["stall"])
        self.assertEqual(stall,result["trace"][0]["stall"])
        self.assertEqual([1],calls)

    def test_stall_evidence_reads_logs_without_a_game(self):
        import modops_stability
        skse=Path(self.ctx.ini)/"SKSE"
        skse.mkdir(parents=True)
        (skse/"skse64.log").write_text(chr(10).join(["a","b","dispatch message (6) to plugin listeners",""]),encoding="utf-8")
        (skse/"threaddump-1.log").write_text("x",encoding="utf-8")
        with mock.patch.object(modops_stability,"skyrim_pids",return_value=set()), \
             mock.patch.object(modops_stability.time,"sleep"):
            ev=modops_stability._stall_evidence(self.ctx,0)
        self.assertEqual({},ev["cpu_seconds_in_10s"])
        self.assertFalse(ev["thread_dump_sent"])
        self.assertTrue(ev["skse_tail"][-1].startswith("dispatch message (6)"))
        self.assertEqual([], ev["thread_dumps"])
        self.assertIn("no Skyrim PID", ev["thread_dump_error"])

    def test_stall_foreground_failure_uses_minidump(self):
        import modops_stability as stability
        with mock.patch.object(stability, "skyrim_pids", return_value={42}), \
             mock.patch.object(stability, "_process_cpu_seconds", side_effect=[1, 3]), \
             mock.patch.object(stability, "_foreground_skyrim", return_value=(False, "focus denied")), \
             mock.patch.object(stability, "_send_thread_dump_hotkey") as hotkey, \
             mock.patch.object(stability, "_write_minidump",
                               return_value={"path": "fallback.dmp", "size": 123}) as fallback, \
             mock.patch.object(stability.time, "sleep"):
            ev = stability._stall_evidence(self.ctx, 0)
        hotkey.assert_not_called()
        fallback.assert_called_once_with(self.ctx, 42)
        self.assertFalse(ev["thread_dump_sent"])
        self.assertEqual({"path": "fallback.dmp", "size": 123}, ev["minidump"])
        self.assertIn("focus denied", ev["thread_dump_error"])
        self.assertEqual({"42": 2}, ev["cpu_seconds_in_10s"])

    def test_stall_records_new_crash_logger_dump_without_minidump(self):
        import modops_stability as stability
        skse = Path(self.ctx.ini) / "SKSE"
        skse.mkdir(parents=True)
        stale = skse / "threaddump-old.log"
        stale.write_text("old", encoding="utf-8")
        fresh = skse / "threaddump-new.log"
        def send(_pid):
            fresh.write_text("new", encoding="utf-8")
            os.utime(fresh, (2001, 2001))
            return True, None
        with mock.patch.object(stability, "skyrim_pids", return_value={42}), \
             mock.patch.object(stability, "_process_cpu_seconds", return_value=0), \
             mock.patch.object(stability, "_foreground_skyrim", return_value=(True, None)), \
             mock.patch.object(stability, "_send_thread_dump_hotkey", side_effect=send), \
             mock.patch.object(stability, "_write_minidump") as fallback, \
             mock.patch.object(stability.time, "time", return_value=2000), \
             mock.patch.object(stability.time, "sleep"):
            ev = stability._stall_evidence(self.ctx, 0)
        self.assertTrue(ev["thread_dump_sent"])
        self.assertEqual([str(fresh)], ev["thread_dumps"])
        self.assertIsNone(ev["thread_dump_error"])
        self.assertIsNone(ev["minidump"])
        fallback.assert_not_called()

    def test_live_soak_records_two_spaced_probes_in_one_launch(self):
        import modops_stability as stability
        clock = [0.0]
        starts = []
        def sleep(seconds):
            clock[0] += seconds
        def evidence(_ctx, _since):
            starts.append(clock[0])
            clock[0] += 30
            return {"cpu_seconds_in_10s": {"42": len(starts)}, "thread_dump_sent": False,
                    "thread_dumps": [], "skse_tail": []}
        process = mock.Mock()
        process.poll.return_value = 0
        with mock.patch.object(stability, "skyrim_pids", return_value=set()), \
             mock.patch.object(modops, "skyrim_running", return_value=True), \
             mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
             mock.patch.object(stability, "latest_crash", return_value=None), \
             mock.patch.object(stability, "stop_owned_skyrim"), \
             mock.patch.object(stability, "_data_loaded", return_value=False), \
             mock.patch.object(stability, "_stall_evidence", side_effect=evidence), \
             mock.patch.object(stability, "MENU_TIMEOUT", 380), \
             mock.patch.object(stability.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(stability.time, "sleep", side_effect=sleep), \
             mock.patch.object(stability.subprocess, "Popen", return_value=process) as launch:
            result = stability.live_soak_probe(self.ctx, minutes=1)
        self.assertEqual("MAIN_MENU_TIMEOUT", result["reason"])
        self.assertEqual([300, 345], starts)
        probes = result["stall"]["probes"]
        self.assertEqual([300, 345], [probe["after_seconds"] for probe in probes])
        self.assertEqual([{"42": 1}, {"42": 2}], [probe["cpu_seconds_in_10s"] for probe in probes])
        self.assertEqual(probes[0]["cpu_seconds_in_10s"], result["stall"]["cpu_seconds_in_10s"])
        launch.assert_called_once()

    def test_live_stall_exit_keeps_evidence_and_never_relaunches(self):
        import modops_stability as stability
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+TestMod\n")
        (self.mo2 / "mods" / "TestMod").mkdir()
        for crash in (None, {"log": "crash-new.log", "suspects": {"modules": ["TestMod.dll"]}}):
            with self.subTest(crash=crash):
                clock = [0.0]
                def sleep(seconds):
                    clock[0] += seconds
                def evidence(*_args):
                    return {"cpu_seconds_in_10s": {"42": 0.0}, "thread_dump_sent": True,
                            "thread_dumps": ["stall.log"], "skse_tail": ["loading"]}
                process = mock.Mock()
                process.poll.return_value = 0
                with mock.patch.object(stability, "skyrim_pids", return_value=set()), \
                     mock.patch.object(modops, "skyrim_running", side_effect=lambda: clock[0] < 690), \
                     mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
                     mock.patch.object(stability, "latest_crash", side_effect=[None, crash]), \
                     mock.patch.object(stability, "stop_owned_skyrim"), \
                     mock.patch.object(stability, "_data_loaded", return_value=False), \
                     mock.patch.object(stability, "_stall_evidence", side_effect=evidence), \
                     mock.patch.object(stability.time, "monotonic", side_effect=lambda: clock[0]), \
                     mock.patch.object(stability.time, "sleep", side_effect=sleep), \
                     mock.patch.object(stability.subprocess, "Popen", return_value=process) as launch:
                    report = stability.soak(self.ctx, minutes=1)
                self.assertEqual("UNRESOLVED", report["status"])
                self.assertEqual("MAIN_MENU_STALL_EXIT", report["result"]["reason"])
                self.assertEqual(1, report["launches"])
                self.assertEqual(crash or {}, report["result"]["evidence"])
                stall = report["result"]["stall"]
                self.assertEqual([300, 345], [p["after_seconds"] for p in stall["probes"]])
                self.assertEqual(["stall.log"], stall["thread_dumps"])
                self.assertEqual(stall, report["trace"][0]["stall"])
                self.assertTrue(report["trace"][0]["crashed"])
                launch.assert_called_once()

    def test_loading_exit_threshold_without_captured_stall_evidence(self):
        import modops_stability as stability
        self.ctx.profile_dir.mkdir()
        for exit_at, loaded, reason in (
                (299, False, "PROCESS_EXIT"),
                (300, False, "MAIN_MENU_STALL_EXIT"),
                (300, True, "PROCESS_EXIT")):
            with self.subTest(exit_at=exit_at, menu_loaded=loaded):
                clock = [0.0]
                def sleep(seconds):
                    clock[0] += seconds
                def running():
                    if clock[0] >= 2:
                        clock[0] = exit_at
                        return False
                    return True
                process = mock.Mock()
                process.poll.return_value = 0
                with mock.patch.object(stability, "skyrim_pids", return_value=set()), \
                     mock.patch.object(modops, "skyrim_running", side_effect=running), \
                     mock.patch.object(stability, "skyrim_dll_dialog", return_value=None), \
                     mock.patch.object(stability, "latest_crash", return_value=None), \
                     mock.patch.object(stability, "stop_owned_skyrim"), \
                     mock.patch.object(stability, "_data_loaded", return_value=loaded), \
                     mock.patch.object(stability, "_stall_evidence") as evidence, \
                     mock.patch.object(stability.time, "monotonic", side_effect=lambda: clock[0]), \
                     mock.patch.object(stability.time, "sleep", side_effect=sleep), \
                     mock.patch.object(stability.subprocess, "Popen", return_value=process):
                    result = stability.live_soak_probe(self.ctx, minutes=1)
                self.assertEqual(reason, result["reason"])
                self.assertTrue(result["crashed"])
                self.assertIsNone(result["stall"])
                evidence.assert_not_called()

    def test_recent_logs_only_include_current_launch_with_metadata(self):
        import datetime
        import modops_stability as stability
        skse = Path(self.ctx.ini) / "SKSE"
        skse.mkdir(parents=True)
        stale = skse / "stale.log"
        stale.write_text("old", encoding="utf-8")
        os.utime(stale, (999, 999))
        for i in range(13):
            log = skse / f"plugin-{i}.log"
            log.write_bytes(b"first\n" + b"x" * 210 + b"\n\n")
            os.utime(log, (1001 + i, 1001 + i))
        logs = stability._recent_skse_logs(skse, 1000)
        self.assertEqual(12, len(logs))
        self.assertNotIn("stale.log", [entry["name"] for entry in logs])
        self.assertEqual("plugin-12.log", logs[0]["name"])
        self.assertEqual(218, logs[0]["size"])
        self.assertEqual("x" * 200, logs[0]["last_line"])
        self.assertEqual(datetime.datetime.fromtimestamp(
            1013, datetime.timezone.utc).isoformat(), logs[0]["last_write"])

    def test_dialog_titled_after_the_dll_disables_its_mod(self):
        import modops_stability
        self.ctx.profile_dir.mkdir()
        modops.write_text(self.ctx.profile_dir/"settings.ini","LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir/"modlist.txt","+SmoothCam Unofficial Patch 2\n+Other\n")
        for mod,dll in (("SmoothCam Unofficial Patch 2","SmoothCam.dll"),("Other","Other.dll")):
            folder=self.mo2/"mods"/mod/"SKSE"/"Plugins"
            folder.mkdir(parents=True)
            (folder/dll).write_bytes(b"x")
        calls=[]
        def probe(ctx,minutes,qa_save):
            calls.append(True)
            return ({"crashed":True,"reason":"DLL_DIALOG","dlls":["SmoothCamera"]}
                    if len(calls)==1 else
                    {"crashed":False,"process_alive":True,"verified":True})
        result=modops_stability.soak(self.ctx,launcher=probe,minutes=1)
        self.assertEqual(["SmoothCam Unofficial Patch 2"],result["dll_dialog_disabled"])
        self.assertEqual(["SmoothCamera"],result["trace"][0]["dialog"])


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
             mock.patch.object(modops_stability,"stop_owned_skyrim") as stopped, \
             mock.patch("builtins.print"):
            self.assertTrue(modops.launch(self.ctx,timeout=10))
            stopped.assert_called_once_with(set())
        with mock.patch.object(modops,"skyrim_running",return_value=False), \
             mock.patch.object(modops_stability,"skyrim_pids",side_effect=[set(),{99},{99}]), \
             mock.patch.object(modops_stability,"skyrim_dll_dialog",return_value=None), \
             mock.patch.object(modops,"backup_saves"), \
             mock.patch.object(modops.subprocess,"Popen"), \
             mock.patch.object(modops.time,"monotonic",side_effect=[0,0,0,1,61]), \
             mock.patch.object(modops.time,"sleep"), \
             mock.patch.object(modops_stability,"stop_owned_skyrim") as stopped, \
             mock.patch("builtins.print") as printed:
            self.assertTrue(modops.launch(self.ctx,timeout=10,keep_open=True))
            printed.assert_any_call("[launch] BOOTED")
            stopped.assert_not_called()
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
