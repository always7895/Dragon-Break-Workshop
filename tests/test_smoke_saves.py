import contextlib, datetime, os, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, pm, po, put, rbytes, rtxt, md, ae, at
import modops_autodebug, modops_stability as stability
from modops_conflicts import ordered_mods

class SavesSmoke(FakeMO2, unittest.TestCase):
    def test_formal_and_local_saves_copied_without_changes(self):
        formal = self.ini / "Saves"
        local = self.mo2 / "profiles/Smoke/saves"
        formal.mkdir()
        md(local)
        put(formal / "a.ess", b"formal")
        put(local / "b.skse", b"local")
        backup = modops.backup_saves(self.ctx)
        ae((b"formal", b"local", 2, b"formal"),
                         (rbytes(backup / "formal/a.ess"), rbytes(backup / "profile/b.skse"),
                          modops.load_json(backup / "manifest.json")["count"], rbytes(formal / "a.ess")))

class CrashIsolationSmoke(FakeMO2, unittest.TestCase):
    def test_suspects_data_loaded_and_recent_logs(self):
        rep = stability.crash_suspects("CrashLogger 1.27\nCall Stack:\n[0] SkyrimSE.exe\n[1] CombatFix.dll +0x3B\nPlugins: RealCombat.esp\n")
        at(rep["first_module"] == "CombatFix.dll" and "RealCombat.esp" in rep["plugins"])
        log = Path(self.ctx.ini) / "SKSE/skse64.log"
        put(log, "dispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\ndispatched message.\n")
        at(stability._data_loaded(self.ctx, 0) and not stability._data_loaded(self.ctx, log.stat().st_mtime + 60))
        put(log, "dispatch message (5) to plugin listeners\n")
        self.assertFalse(stability._data_loaded(self.ctx, 0))
        skse = log.parent
        stale = skse / "stale.log"
        put(stale, "old")
        for p in skse.glob("*.log"):
            os.utime(p, (999, 999))
        for i in range(13):
            lg = skse / f"plugin-{i}.log"
            put(lg, b"first\n" + b"x" * 210 + b"\n\n")
            os.utime(lg, (1001 + i, 1001 + i))
        logs = stability._recent_skse_logs(skse, 1000)
        ae((12, "plugin-12.log", 218, "x" * 200, datetime.datetime.fromtimestamp(1013, datetime.timezone.utc).isoformat(), False),
                         (len(logs), logs[0]["name"], logs[0]["size"], logs[0]["last_line"], logs[0]["last_write"], "stale.log" in [e["name"] for e in logs]))
    def test_isolation_follows_the_mod_list_and_only_new_games_are_stopped(self):
        md(self.ctx.profile_dir)
        for m in ("Kept", "Hidden"):
            md(self.mp(m))
            (self.mp(m) / f"{m}.esp").write_bytes(b"TES4" + bytes(24))
        modops.write_text(self.pf("modlist.txt"), "+Kept\n-Hidden\n")
        modops.write_text(self.pf("plugins.txt"), "*Kept.esp\n*Hidden.esp\n")
        ae((["Kept"], 1), (ordered_mods(self.ctx.profile_dir), stability._sync_active_plugins_after_isolation(self.ctx)))
        upd = rtxt(self.pf("plugins.txt"))
        at("*Kept.esp" in upd and "Hidden.esp" in upd and "*Hidden.esp" not in upd)
        tcalls = []
        stopped = stability.stop_owned_skyrim({100}, windows=True, runner=lambda args, **kw: tcalls.append(list(args)) or SimpleNamespace(
            returncode=0, stdout='"SkyrimSE.exe","100","Console","1","1 K"\n"SkyrimSE.exe","101","Console","1","1 K"\n' if args[0] == "tasklist" else ""))
        ae(([101], ["taskkill", "/PID", "101", "/T", "/F"]), (stopped, tcalls[1]))
    def test_a_quarantined_mod_stays_off_until_its_files_change(self):
        q_file = self.pf("modops-quarantine.json")
        entries = [self.entry("Good"), self.entry("Bad")]
        md(self.ctx.profile_dir)
        self.catalog(entries)
        modops.write_text(self.pf("modlist.txt"), "+Good\n+Bad\n")
        for m in ("Good", "Bad"): md(self.mp(m))
        receipt = self.mp('Bad/.modops-install.json')
        put(receipt, b'{"version":"first"}')
        ae(('QUARANTINED', {'Bad': modops.sha256(receipt)}),
            (modops_autodebug.quarantine(self.ctx, 'Bad', entries)['status'], modops.load_json(q_file)))
        with pm("builtins.print") as printed:
            modops.write_profile(self.ctx, entries)
        printed.assert_any_call("[quarantine] keeping Bad disabled (an earlier start named it; a new version is tried again)")
        ml = rtxt(self.pf("modlist.txt"))
        at("-Bad\n" in ml and "+Good\n" in ml)
        put(receipt, b'{"version":"updated"}')
        modops.write_profile(self.ctx, entries)
        at("+Bad\n" in rtxt(self.pf("modlist.txt")) and modops.load_json(q_file) == {})

class FinalLaunchSmoke(FakeMO2, unittest.TestCase):
    def test_final_launch_rejects_existing_and_checks_dialog_and_survival(self):
        with po(modops, "skyrim_running", True), po(modops.time, "sleep") as slept, po(modops.subprocess, "Popen") as started:
            with self.assertRaisesRegex(modops.ModopsError, "already running"):
                modops.launch(self.ctx)
            ae((0, 15), (started.call_count, slept.call_count))
        def run_launch(running, pids, dialog=None, mono=(0, 0, 0, 1, 61), keep_open=False, crash=None):
            with contextlib.ExitStack() as s:
                s.enter_context(mock.patch.object(modops, "skyrim_running", **({"side_effect": running} if isinstance(running, list) else {"return_value": running})))
                s.enter_context(po(stability, "skyrim_pids", se=pids))
                s.enter_context(po(stability, "skyrim_dll_dialog", dialog))
                s.enter_context(po(modops, "backup_saves"))
                s.enter_context(po(modops.subprocess, "Popen"))
                s.enter_context(po(modops.time, "monotonic", se=list(mono)))
                s.enter_context(po(modops.time, "sleep"))
                if crash:
                    s.enter_context(po(modops, "newest_crash", crash))
                stopped = s.enter_context(po(stability, "stop_owned_skyrim"))
                printed = s.enter_context(pm("builtins.print"))
                return modops.launch(self.ctx, timeout=10, keep_open=keep_open), stopped, printed
        ok1, st1, _ = run_launch([True, False], [set(), {99}, {99}])
        at(ok1)
        st1.assert_called_once_with(set())
        ok2, st2, pr2 = run_launch(False, [set(), {99}, {99}], keep_open=True)
        at(ok2)
        pr2.assert_any_call("[launch] BOOTED")
        st2.assert_not_called()
        with self.assertRaisesRegex(modops.ModopsError, "Bad.dll"):
            run_launch(False, [set(), {99}], dialog="Bad.dll", mono=(0, 0, 0, 1))
        with self.assertRaisesRegex(modops.ModopsError, "exited during 60 s"):
            run_launch(False, [set(), {99}, set()], mono=(0, 0, 0, 1), crash="synthetic crash")
