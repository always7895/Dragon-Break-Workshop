import contextlib, datetime, os, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_autodebug, modops_stability as stability
from modops_conflicts import ordered_mods

class SavesSmoke(FakeMO2, unittest.TestCase):
    def test_formal_and_local_saves_copied_without_changes(self):
        formal = self.ini / "Saves"
        local = self.mo2 / "profiles/Smoke/saves"
        formal.mkdir()
        local.mkdir(parents=True)
        (formal / "a.ess").write_bytes(b"formal")
        (local / "b.skse").write_bytes(b"local")
        backup = modops.backup_saves(self.ctx)
        self.assertEqual((b"formal", b"local", 2, b"formal"),
                         ((backup / "formal/a.ess").read_bytes(), (backup / "profile/b.skse").read_bytes(),
                          modops.load_json(backup / "manifest.json")["count"], (formal / "a.ess").read_bytes()))

class CrashIsolationSmoke(FakeMO2, unittest.TestCase):
    def test_suspects_data_loaded_and_recent_logs(self):
        rep = stability.crash_suspects("CrashLogger 1.27\nCall Stack:\n[0] SkyrimSE.exe\n[1] CombatFix.dll +0x3B\nPlugins: RealCombat.esp\n")
        self.assertTrue(rep["first_module"] == "CombatFix.dll" and "RealCombat.esp" in rep["plugins"])
        log = Path(self.ctx.ini) / "SKSE/skse64.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("dispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\ndispatched message.\n", encoding="utf-8")
        self.assertTrue(stability._data_loaded(self.ctx, 0) and not stability._data_loaded(self.ctx, log.stat().st_mtime + 60))
        log.write_text("dispatch message (5) to plugin listeners\n", encoding="utf-8")
        self.assertFalse(stability._data_loaded(self.ctx, 0))
        skse = log.parent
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
    def test_isolation_follows_the_mod_list_and_only_new_games_are_stopped(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        for m in ("Kept", "Hidden"):
            (self.mo2 / "mods" / m).mkdir(exist_ok=True)
            (self.mo2 / "mods" / m / f"{m}.esp").write_bytes(b"TES4" + bytes(24))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Kept\n-Hidden\n")
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "*Kept.esp\n*Hidden.esp\n")
        self.assertEqual((["Kept"], 1), (ordered_mods(self.ctx.profile_dir), stability._sync_active_plugins_after_isolation(self.ctx)))
        upd = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertTrue("*Kept.esp" in upd and "Hidden.esp" in upd and "*Hidden.esp" not in upd)
        tcalls = []
        stopped = stability.stop_owned_skyrim({100}, windows=True, runner=lambda args, **kw: tcalls.append(list(args)) or SimpleNamespace(
            returncode=0, stdout='"SkyrimSE.exe","100","Console","1","1 K"\n"SkyrimSE.exe","101","Console","1","1 K"\n' if args[0] == "tasklist" else ""))
        self.assertEqual(([101], ["taskkill", "/PID", "101", "/T", "/F"]), (stopped, tcalls[1]))
    def test_a_quarantined_mod_stays_off_until_its_files_change(self):
        q_file = self.ctx.profile_dir / "modops-quarantine.json"
        entries = [self.entry("Good"), self.entry("Bad")]
        self.ctx.profile_dir.mkdir(exist_ok=True)
        self.catalog(entries)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "+Good\n+Bad\n")
        for m in ("Good", "Bad"): (self.mo2 / "mods" / m).mkdir(exist_ok=True)
        receipt = self.mo2 / "mods/Bad/.modops-install.json"
        receipt.write_bytes(b'{"version":"first"}')
        self.assertEqual(('QUARANTINED', {'Bad': modops.sha256(receipt)}),
            (modops_autodebug.quarantine(self.ctx, 'Bad', entries)['status'], modops.load_json(q_file)))
        with mock.patch("builtins.print") as printed:
            modops.write_profile(self.ctx, entries)
        printed.assert_any_call("[quarantine] keeping Bad disabled (an earlier start named it; a new version is tried again)")
        ml = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertTrue("-Bad\n" in ml and "+Good\n" in ml)
        receipt.write_bytes(b'{"version":"updated"}')
        modops.write_profile(self.ctx, entries)
        self.assertTrue("+Bad\n" in (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8") and modops.load_json(q_file) == {})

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
                stopped = s.enter_context(mock.patch.object(stability, "stop_owned_skyrim"))
                printed = s.enter_context(mock.patch("builtins.print"))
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
