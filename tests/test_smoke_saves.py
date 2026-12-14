import contextlib, datetime, os, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_stability as stability
from modops_conflicts import ordered_mods

class SavesSmoke(FakeMO2, unittest.TestCase):
    def test_formal_and_local_saves_copied_without_changes(self):
        formal, local = self.ini / "Saves", self.mo2 / "profiles/Smoke/saves"
        formal.mkdir()
        local.mkdir(parents=True)
        (formal / "a.ess").write_bytes(b"formal")
        (local / "b.skse").write_bytes(b"local")
        backup = modops.backup_saves(self.ctx)
        self.assertEqual((b"formal", b"local", 2, b"formal"),
                         ((backup / "formal/a.ess").read_bytes(), (backup / "profile/b.skse").read_bytes(),
                          modops.load_json(backup / "manifest.json")["count"], (formal / "a.ess").read_bytes()))

class SoakIsolationSmoke(FakeMO2, unittest.TestCase):
    def _setup_soak(self, mods, dll_map=None):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "settings.ini", "LocalSaves=true\n")
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "".join(f"+{m}\n" for m in mods))
        for m in mods:
            folder = self.mo2 / "mods" / m
            folder.mkdir(parents=True, exist_ok=True)
            if dll_map and m in dll_map:
                (folder / "SKSE/Plugins").mkdir(parents=True, exist_ok=True)
                (folder / "SKSE/Plugins" / dll_map[m]).write_bytes(m.encode())

    @contextlib.contextmanager
    def _probe_patches(self, *, running=True, dialog=None, crash=None, loaded=True, popen=None,
                       start_cmd=mock.sentinel, menu_timeout=None, clock=None, sleep=None, stall_ev=None):
        proc = mock.Mock()
        proc.poll.return_value = 0
        opt = lambda v, allow_call=False: {"side_effect": v} if (allow_call and callable(v)) or isinstance(v, list) else {"return_value": v}
        with contextlib.ExitStack() as s:
            for tgt, attr, kw in ((stability, "skyrim_pids", {"return_value": set()}), (modops, "skyrim_running", opt(running, True)),
                                  (stability, "skyrim_dll_dialog", opt(dialog)), (stability, "latest_crash", opt(crash)),
                                  (stability, "stop_owned_skyrim", {}), (stability, "_data_loaded", {"return_value": loaded}),
                                  (stability.time, "sleep", {"side_effect": sleep} if sleep else {})):
                s.enter_context(mock.patch.object(tgt, attr, **kw))
            s.enter_context(mock.patch.object(stability, "MENU_SETTLE", 0))
            if start_cmd is not mock.sentinel:
                s.enter_context(mock.patch.object(stability, "START_COMMAND", start_cmd))
            if menu_timeout is not None:
                s.enter_context(mock.patch.object(stability, "MENU_TIMEOUT", menu_timeout))
            if clock is not None:
                s.enter_context(mock.patch.object(stability.time, "monotonic", side_effect=clock))
            ev_mock = s.enter_context(mock.patch.object(stability, "_stall_evidence", **({"side_effect": stall_ev} if stall_ev else {})))
            launch_mock = s.enter_context(mock.patch.object(stability.subprocess, "Popen", **({"side_effect": popen(proc)} if popen else {"return_value": proc})))
            yield launch_mock, ev_mock

    def test_suspects_unlaunchable_reasons_and_local_saves_guards(self):
        rep = stability.crash_suspects("CrashLogger 1.27\nCall Stack:\n[0] SkyrimSE.exe\n[1] CombatFix.dll +0x3B\nPlugins: RealCombat.esp\n")
        self.assertTrue(rep["first_module"] == "CombatFix.dll" and "RealCombat.esp" in rep["plugins"])
        self._setup_soak(["One", "Two", "Three"])
        for reason in ("GAME_NOT_LAUNCHED", "MAIN_MENU_TIMEOUT", "QA_DRIVER_UNVERIFIED", "SKYRIM_ALREADY_RUNNING"):
            calls = []
            res = stability.soak(self.ctx, launcher=lambda *a, **kw: calls.append(reason) or {"crashed": True, "reason": reason}, minutes=1)
            self.assertEqual(("UNRESOLVED", reason, 1, [reason]), (res["status"], res["result"]["reason"], res["launches"], calls))
        (self.ctx.profile_dir / "settings.ini").unlink()
        with self.assertRaisesRegex(ValueError, "LocalSaves=true"):
            stability.soak(self.ctx, qa_save=None, launcher=lambda *a, **kw: self.fail("must not run"))
        ext = self.ini / "Saves/real.ess"
        ext.parent.mkdir()
        ext.write_bytes(b"formal")
        with self.assertRaisesRegex(ValueError, "qa_save is not supported without keyboard input"):
            stability.soak(self.ctx, qa_save=str(ext), launcher=lambda *a, **kw: self.fail("must not run"))
        modops.write_text(self.ctx.profile_dir / "settings.ini", "[General]\nLocalSaves=true\n")
        runs = []
        r_boot = stability.soak(self.ctx, qa_save=None, minutes=1, launcher=lambda ctx, minutes, qa_save: runs.append(qa_save) or {"crashed": False, "process_alive": True, "reason": "PROCESS_ALIVE_NO_NEW_LOG"})
        self.assertEqual(("BOOTED", False, [None], b"formal", False), (r_boot["status"], r_boot["result"]["verified"], runs, ext.read_bytes(), r_boot["formal_saves_loaded"]))

    def test_crash_candidates_dll_dialog_quarantine_and_isolation_sync(self):
        self._setup_soak(["MyMod", "OtherMod", "AlreadyGood"])
        modops.write_json(self.ctx.profile_dir / "modops-soak-good.json", {"enabled_mods": ["AlreadyGood"]})
        orig, suspects = ordered_mods(self.ctx.profile_dir), {"modules": ["MyMod.dll"], "plugins": ["OtherMod.esp"], "first_module": "MyMod.dll"}
        for reason in ("PROCESS_EXIT", "NEW_CRASH_LOG"):
            for crash in ({"suspects": suspects}, None):
                launcher = mock.Mock(return_value={"crashed": True, "reason": reason, "crash": crash})
                rep = stability.soak(self.ctx, launcher=launcher, minutes=1)
                self.assertEqual(("UNRESOLVED", reason, [], suspects if crash else {}, [n for n in orig if n != "AlreadyGood"], crash or {}, 1),
                                 (rep["status"], rep["result"]["reason"], rep["result"]["culprits"], rep["result"]["suspects"], rep["result"]["candidate_mods"], rep["result"]["evidence"], rep["launches"]))
                self.assertTrue(launcher.call_count == 1 and ordered_mods(self.ctx.profile_dir) == orig and not (self.ctx.profile_dir / "modops-quarantine.json").exists())
        d_names = ["BadOne", "BadTwo", "BadThree", "Good"]
        self.catalog([self.entry(n) for n in d_names])
        self._setup_soak(d_names, {n: f"{n}.dll" for n in d_names})
        for limit in (None, 8, 2):
            self.ctx._autodebug_retries, calls = 0, []
            modops.write_text(self.ctx.profile_dir / "modlist.txt", "".join(f"+{n}\n" for n in d_names))
            modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {})
            rep = stability.soak(self.ctx, minutes=1, **({} if limit is None else {"max_launches": limit}),
                                 launcher=lambda *a, **k: calls.append(ordered_mods(self.ctx.profile_dir)) or {"crashed": True, "reason": "DLL_DIALOG", "dlls": [d_names[len(calls) - 1] + ".dll"]})
            exp, dis = (2 if limit == 2 else 3), d_names[:(1 if limit == 2 else 2)]
            self.assertEqual(("UNRESOLVED", "DLL_DIALOG", exp, exp, dis, {n: "" for n in dis}, set(d_names) - set(dis)),
                             (rep["status"], rep["result"]["reason"], rep["launches"], len(calls), rep["dll_dialog_disabled"],
                              modops.load_json(self.ctx.profile_dir / "modops-quarantine.json"), set(ordered_mods(self.ctx.profile_dir))))
            self.assertTrue(all(set(d_names[i:]) == set(act) for i, act in enumerate(calls)))
        self.ctx._autodebug_retries = 0
        modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {})
        self.catalog([self.entry("Bad"), self.entry("Good")])
        self._setup_soak(["Bad", "Good"], {"Bad": "Bad.dll", "Good": "Good.dll"})
        r2 = stability.soak(self.ctx, minutes=1, launcher=mock.Mock(side_effect=[{"crashed": True, "reason": "DLL_DIALOG", "dlls": ["Bad.dll"]},
                                                                                 {"crashed": True, "reason": "PROCESS_EXIT", "crash": {"suspects": {"modules": ["Good.dll"]}}}]))
        self.assertEqual(("UNRESOLVED", 2, ["Bad"], {"modules": ["Good.dll"]}, ["Good"]),
                         (r2["status"], r2["launches"], r2["dll_dialog_disabled"], r2["result"]["suspects"], r2["result"]["candidate_mods"]))
        for m in ("Kept", "Hidden"):
            (self.mo2 / "mods" / m).mkdir(exist_ok=True)
            (self.mo2 / "mods" / m / f"{m}.esp").write_bytes(b"TES4" + bytes(24))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Kept\n-Hidden\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Kept.esp\n*Hidden.esp\n")
        self.assertEqual((["Kept"], 1), (ordered_mods(self.ctx.profile_dir), stability._sync_active_plugins_after_isolation(self.ctx)))
        upd = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertTrue("*Kept.esp" in upd and "Hidden.esp" in upd and "*Hidden.esp" not in upd)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Kept\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Kept.esp\n")
        obs = []
        with mock.patch.object(stability, "_sync_active_plugins_after_isolation", wraps=stability._sync_active_plugins_after_isolation) as synced:
            rs = stability.soak(self.ctx, launcher=lambda *a, **kw: obs.append(synced.call_count) or {"crashed": False, "process_alive": True, "verified": True}, minutes=1)
        self.assertEqual(("PASS", [1], 2), (rs["status"], obs, synced.call_count))
        tcalls = []
        stopped = stability.stop_owned_skyrim({100}, windows=True, runner=lambda args, **kw: tcalls.append(list(args)) or SimpleNamespace(
            returncode=0, stdout='"SkyrimSE.exe","100","Console","1","1 K"\n"SkyrimSE.exe","101","Console","1","1 K"\n' if args[0] == "tasklist" else ""))
        self.assertEqual(([101], ["taskkill", "/PID", "101", "/T", "/F"]), (stopped, tcalls[1]))

    def test_dll_dialog_matching_and_receipt_quarantine_expiry(self):
        for mods, dll_map, dialog_name, expected_dis in (
            (["High", "Low"], {"Low": "Broken.dll", "High": "Broken.dll"}, "Broken.dll", "High"),
            (["Infinity UI 2.1.3 1.7.104", "Other"], {"Infinity UI 2.1.3 1.7.104": "Infin.dll", "Other": "Other.dll"}, "Infinity UI", "Infinity UI 2.1.3 1.7.104"),
            (["SmoothCam Unofficial Patch 2", "Other"], {"SmoothCam Unofficial Patch 2": "SmoothCam.dll", "Other": "Other.dll"}, "SmoothCamera", "SmoothCam Unofficial Patch 2"),
        ):
            self.ctx._autodebug_retries, c = 0, []
            (self.ctx.profile_dir / "modops-quarantine.json").unlink(missing_ok=True)
            self.catalog([self.entry(m) for m in mods])
            self._setup_soak(mods, dll_map)
            res = stability.soak(self.ctx, minutes=1, launcher=lambda *a, **k: c.append(1) or ({"crashed": True, "reason": "DLL_DIALOG", "dlls": [dialog_name]} if len(c) == 1 else {"crashed": False, "process_alive": True, "verified": True}))
            self.assertEqual(("PASS", [expected_dis], [dialog_name]), (res["status"], res["dll_dialog_disabled"], res["trace"][0]["dialog"]))
            if expected_dis == "High":
                ml = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
                self.assertTrue("+Low" in ml and "-High" in ml and modops.load_json(self.ctx.profile_dir / "modops-quarantine.json") == {"High": ""})
        self.ctx._autodebug_retries, q_file, c = 0, self.ctx.profile_dir / "modops-quarantine.json", []
        q_file.unlink(missing_ok=True)
        entries = [self.entry("Good"), self.entry("Bad")]
        self.catalog(entries)
        self._setup_soak(["Good", "Bad"], {"Bad": "Bad.dll"})
        receipt = self.mo2 / "mods/Bad/.modops-install.json"
        receipt.write_bytes(b'{"version":"first"}')
        rep = stability.soak(self.ctx, minutes=1, launcher=lambda *a, **k: c.append(1) or ({"crashed": True, "reason": "DLL_DIALOG", "dlls": ["Bad.dll"]} if len(c) == 1 else {"crashed": False, "process_alive": True, "verified": True, "reason": "ALIVE"}))
        self.assertEqual(("PASS", ["Bad"], {"Bad": modops.sha256(receipt)}), (rep["status"], rep["dll_dialog_disabled"], modops.load_json(q_file)))
        with mock.patch("builtins.print") as printed:
            modops.write_profile(self.ctx, entries)
        printed.assert_any_call("[quarantine] keeping Bad disabled (startup dialog)")
        ml = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertTrue("-Bad\n" in ml and "+Good\n" in ml)
        receipt.write_bytes(b'{"version":"updated"}')
        modops.write_profile(self.ctx, entries)
        self.assertTrue("+Bad\n" in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") and modops.load_json(q_file) == {})

    def test_live_soak_ini_restoration_and_data_loaded_log(self):
        ini = self.ctx.profile_dir / "Skyrim.ini"
        self.ctx.profile_dir.mkdir()
        for orig in (b"\xef\xbb\xbf[Display]\r\nfFoo=1\r\n[General]\r\nsStartingConsoleCommand=old\r\n", None):
            ini.unlink(missing_ok=True) if orig is None else ini.write_bytes(orig)
            with self._probe_patches(start_cmd="coc WhiterunOrigin", popen=lambda p: lambda *a, **k: (self.assertIn(b"sStartingConsoleCommand = coc WhiterunOrigin", ini.read_bytes()) or p)):
                res = stability.live_soak_probe(self.ctx, minutes=1)
            self.assertEqual(("ALIVE", "WhiterunOrigin", True, orig), (res["reason"], res["cell"], res["verified"], ini.read_bytes() if ini.exists() else None))
        ini.write_bytes(b"[General]\r\n")
        with self._probe_patches(popen=lambda p: lambda *a, **k: (self.assertEqual(b"[General]\r\n", ini.read_bytes()) or p)):
            res = stability.live_soak_probe(self.ctx, minutes=1)
        self.assertEqual(("ALIVE", "main menu", b"[General]\r\n"), (res["reason"], res["cell"], ini.read_bytes()))
        ini.write_bytes(b"[General]\nMySetting=1\n")
        with self._probe_patches(dialog=[None, "Broken.dll"]):
            res = stability.live_soak_probe(self.ctx, minutes=1)
        self.assertEqual(("DLL_DIALOG", ["Broken.dll"], b"[General]\nMySetting=1\n"), (res["reason"], res["dlls"], ini.read_bytes()))
        ini.unlink()
        with self._probe_patches(running=[True, True, True, False]):
            res = stability.live_soak_probe(self.ctx, minutes=1)
        self.assertTrue(res["reason"] == "PROCESS_EXIT" and not ini.exists())
        log = Path(self.ctx.ini) / "SKSE/skse64.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("dispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\ndispatched message.\n", encoding="utf-8")
        self.assertTrue(stability._data_loaded(self.ctx, 0) and not stability._data_loaded(self.ctx, log.stat().st_mtime + 60))
        log.write_text("dispatch message (5) to plugin listeners\n", encoding="utf-8")
        self.assertFalse(stability._data_loaded(self.ctx, 0))

    def test_stall_evidence_spaced_probes_and_recent_logs(self):
        self._setup_soak(["A", "B"])
        stall, c = {"cpu_seconds_in_10s": {"1": 0.0}, "thread_dump_sent": True, "thread_dumps": ["d.log"]}, []
        r = stability.soak(self.ctx, minutes=1, launcher=lambda *a, **k: c.append(1) or {"crashed": True, "reason": "MAIN_MENU_TIMEOUT", "stall": stall})
        self.assertEqual(("UNRESOLVED", stall, stall, [1]), (r["status"], r["result"]["stall"], r["trace"][0]["stall"], c))
        skse = Path(self.ctx.ini) / "SKSE"
        skse.mkdir(parents=True)
        (skse / "skse64.log").write_text("a\nb\ndispatch message (6) to plugin listeners\n", encoding="utf-8")
        (skse / "threaddump-1.log").write_text("x", encoding="utf-8")
        with mock.patch.object(stability, "skyrim_pids", return_value=set()), mock.patch.object(stability.time, "sleep"):
            ev = stability._stall_evidence(self.ctx, 0)
        self.assertTrue(ev["cpu_seconds_in_10s"] == {} and not ev["thread_dump_sent"] and ev["skse_tail"][-1].startswith("dispatch message (6)")
                        and ev["thread_dumps"] == [] and "no Skyrim PID" in ev["thread_dump_error"])
        with mock.patch.object(stability, "skyrim_pids", return_value={42}), mock.patch.object(stability, "_process_cpu_seconds", side_effect=[1, 3]), \
             mock.patch.object(stability, "_skyrim_hwnd", return_value=123), mock.patch.object(stability, "_foreground_hwnd", return_value=456), \
             mock.patch.object(stability, "_window_pid", return_value=42), mock.patch.object(stability, "_foreground_skyrim", side_effect=AssertionError("no focus steal")), \
             mock.patch.object(stability, "_send_thread_dump_hotkey") as hotkey, mock.patch.object(stability, "_write_minidump", return_value={"path": "fallback.dmp", "size": 123}) as fb, \
             mock.patch.object(stability.time, "sleep"):
            ev2 = stability._stall_evidence(self.ctx, 0)
        hotkey.assert_not_called()
        fb.assert_called_once_with(self.ctx, 42)
        self.assertTrue((ev2["thread_dump_sent"], ev2["minidump"], ev2["cpu_seconds_in_10s"]) == (False, {"path": "fallback.dmp", "size": 123}, {"42": 2}) and "D4 focus recovery skipped during stall" in ev2["thread_dump_error"])
        fresh = skse / "threaddump-new.log"
        send = lambda _pid: (fresh.write_text("new", encoding="utf-8"), os.utime(fresh, (2001, 2001)), (True, None))[2]
        with mock.patch.object(stability, "skyrim_pids", return_value={42}), mock.patch.object(stability, "_process_cpu_seconds", return_value=0), \
             mock.patch.object(stability, "_skyrim_hwnd", return_value=123), mock.patch.object(stability, "_foreground_hwnd", return_value=123), \
             mock.patch.object(stability, "_window_pid", return_value=42), mock.patch.object(stability, "_foreground_skyrim", side_effect=AssertionError("no focus steal")), \
             mock.patch.object(stability, "_send_thread_dump_hotkey", side_effect=send), mock.patch.object(stability, "_write_minidump") as fb2, \
             mock.patch.object(stability.time, "time", return_value=2000), mock.patch.object(stability.time, "sleep"):
            ev3 = stability._stall_evidence(self.ctx, 0)
        self.assertEqual((True, [str(fresh)], None, None), (ev3["thread_dump_sent"], ev3["thread_dumps"], ev3["thread_dump_error"], ev3["minidump"]))
        fb2.assert_not_called()
        clock, starts = [0.0], []
        ev_spaced = lambda _c, _s: (starts.append(clock[0]), clock.__setitem__(0, clock[0] + 30), {"cpu_seconds_in_10s": {"42": len(starts)}, "thread_dump_sent": False, "thread_dumps": [], "skse_tail": []})[2]
        with self._probe_patches(loaded=False, menu_timeout=380, clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s), stall_ev=ev_spaced) as (launch, _):
            r_sp = stability.live_soak_probe(self.ctx, minutes=1)
        probes = r_sp["stall"]["probes"]
        self.assertEqual(("MAIN_MENU_TIMEOUT", [300, 345], [300, 345], [{"42": 1}, {"42": 2}], probes[0]["cpu_seconds_in_10s"], 1),
                         (r_sp["reason"], starts, [p["after_seconds"] for p in probes], [p["cpu_seconds_in_10s"] for p in probes], r_sp["stall"]["cpu_seconds_in_10s"], launch.call_count))
        self._setup_soak(["TestMod"])
        for crash in (None, {"log": "crash-new.log", "suspects": {"modules": ["TestMod.dll"]}}):
            clk = [0.0]
            with self._probe_patches(running=lambda: clk[0] < 690, crash=[None, crash], loaded=False, clock=lambda: clk[0], sleep=lambda s: clk.__setitem__(0, clk[0] + s),
                                     stall_ev=lambda *a: {"cpu_seconds_in_10s": {"42": 0.0}, "thread_dump_sent": True, "thread_dumps": ["stall.log"], "skse_tail": ["loading"]}) as (l_st, _), \
                 mock.patch.object(stability, "triage_missing_crashlog", return_value={"probable_mod": "unknown", "stack_hits": []}):
                rep = stability.soak(self.ctx, minutes=1)
            st = rep["result"]["stall"]
            self.assertEqual(("UNRESOLVED", "MAIN_MENU_STALL_EXIT", 1, crash or {}, [300, 345], ["stall.log"], st, True, 1),
                             (rep["status"], rep["result"]["reason"], rep["launches"], rep["result"]["evidence"], [p["after_seconds"] for p in st["probes"]],
                              st["thread_dumps"], rep["trace"][0]["stall"], rep["trace"][0]["crashed"], l_st.call_count))
        for exit_at, loaded, reason in ((299, False, "PROCESS_EXIT"), (300, False, "MAIN_MENU_STALL_EXIT"), (300, True, "PROCESS_EXIT")):
            clk = [0.0]
            run_chk = lambda ea=exit_at, ck=clk: (ck.__setitem__(0, ea), False)[1] if ck[0] >= 2 else True
            with self._probe_patches(running=run_chk, loaded=loaded, clock=lambda: clk[0], sleep=lambda s: clk.__setitem__(0, clk[0] + s)) as (_, ev_m):
                r_th = stability.live_soak_probe(self.ctx, minutes=1)
            self.assertEqual((reason, True, None, 0), (r_th["reason"], r_th["crashed"], r_th["stall"], ev_m.call_count))
        stale = skse / "stale.log"
        stale.write_text("old", encoding="utf-8")
        for p in skse.glob("*.log"):
            os.utime(p, (999, 999))
        for i in range(13):
            lg = skse / f"plugin-{i}.log"
            lg.write_bytes(b"first\n" + b"x" * 210 + b"\n\n")
            os.utime(lg, (1001 + i, 1001 + i))
        logs = stability._recent_skse_logs(skse, 1000)
        self.assertEqual((12, "plugin-12.log", 218, "x" * 200, datetime.datetime.fromtimestamp(1013, datetime.timezone.utc).isoformat(), False),
                         (len(logs), logs[0]["name"], logs[0]["size"], logs[0]["last_line"], logs[0]["last_write"], "stale.log" in [e["name"] for e in logs]))

class FinalLaunchSmoke(FakeMO2, unittest.TestCase):
    def test_final_launch_rejects_existing_and_checks_dialog_and_survival(self):
        with mock.patch.object(modops, "skyrim_running", return_value=True), mock.patch.object(modops.time, "sleep") as slept, mock.patch.object(modops.subprocess, "Popen") as started:
            with self.assertRaisesRegex(modops.ModopsError, "already running"):
                modops.launch(self.ctx)
            self.assertEqual((0, 15), (started.call_count, slept.call_count))
        def run_launch(running, pids, dialog=None, mono=(0, 0, 0, 1, 61), keep_open=False, crash=None):
            with contextlib.ExitStack() as s:
                s.enter_context(mock.patch.object(modops, "skyrim_running", **({"side_effect": running} if isinstance(running, list) else {"return_value": running})))
                s.enter_context(mock.patch.object(stability, "skyrim_pids", side_effect=pids))
                s.enter_context(mock.patch.object(stability, "skyrim_dll_dialog", return_value=dialog))
                s.enter_context(mock.patch.object(modops, "backup_saves"))
                s.enter_context(mock.patch.object(modops.subprocess, "Popen"))
                s.enter_context(mock.patch.object(modops.time, "monotonic", side_effect=list(mono)))
                s.enter_context(mock.patch.object(modops.time, "sleep"))
                if crash:
                    s.enter_context(mock.patch.object(modops, "newest_crash", return_value=crash))
                stopped, printed = s.enter_context(mock.patch.object(stability, "stop_owned_skyrim")), s.enter_context(mock.patch("builtins.print"))
                return modops.launch(self.ctx, timeout=10, keep_open=keep_open), stopped, printed
        ok1, st1, _ = run_launch([True, False], [set(), {99}, {99}])
        self.assertTrue(ok1)
        st1.assert_called_once_with(set())
        ok2, st2, pr2 = run_launch(False, [set(), {99}, {99}], keep_open=True)
        self.assertTrue(ok2)
        pr2.assert_any_call("[launch] BOOTED")
        st2.assert_not_called()
        with self.assertRaisesRegex(modops.ModopsError, "Bad.dll"):
            run_launch(False, [set(), {99}], dialog="Bad.dll", mono=(0, 0, 0, 1))
        with self.assertRaisesRegex(modops.ModopsError, "exited during 60 s"):
            run_launch(False, [set(), {99}, set()], mono=(0, 0, 0, 1), crash="synthetic crash")
