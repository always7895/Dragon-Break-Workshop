"""T36: fixes for LOD detection/reconciliation, EasyNPC CLI/UIA, grass inputs, and HIMBO detection."""
import functools, io, json, os, re, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import make_plugin  # noqa: E402
from fixture import FakeEasyNpc, FakeLod, FakeMO2, FakeProc, FakeUia, ROOT, easynpc_launch, make_hooks, put  # noqa: E402
import modops, modops_autogen as ag, modops_gui_run as gr, modops_stability as st, modops_uia as uia, modops_worldqa as wq  # noqa: E402

_w = functools.partial(put, newline="\n")

class LodDetectionAndResourcesTests(FakeLod, unittest.TestCase):
    SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}}
    def setUp(self):
        super().setUp()
        self.profile_files(modlist="+Lux\n")
    def _write_catalog(self, entries, *, automated=True):
        modops.write_json(self.ctx.catalogue, {"schema": "modops.catalog.v1", "entries": entries,
                                               "lod_generation": {"mode": "automated" if automated else "owner-run", "outputs": ["DynDOLOD Output"],
                                                                  "steps": ["step"], "automation": {"enabled": automated, "idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}}})
    def _run_lod(self, hooks=None):
        return ag.autogen_lod(self.ctx, self.SPEC, hooks or make_hooks(self.clock), snapshot=lambda ctx, mods=(): self.base / "snap",
                              restore=lambda s: None)
    def test_x64_detection_missing_resources_and_version_ordering(self):
        cat = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        rules = json.loads((ROOT / "config" / "modops-rules.json").read_text(encoding="utf-8"))
        by_name = {e["name"]: e for e in cat["entries"]}
        self.assertTrue(not (by_name["DynDOLOD Resources SE 3 Alpha-59"]["enabled"] and not by_name["DynDOLOD Resources SE 3 Alpha-59"].get("profile_disabled")) and by_name["DynDOLOD Resources SE Alpha-60"]["enabled"]
                        and not by_name["DynDOLOD Resources SE Alpha-60"].get("profile_disabled") and cat["build_pipeline"]["himbo"]["ksa_only"])
        self.assertEqual("DynDOLOD Resources SE Alpha-60", rules["provided_requirements"]["52897"])
        self.assertTrue(ag._version_key("Alpha-100") > ag._version_key("Alpha-60") and ag._version_key("Alpha-221.1") > ag._version_key("Alpha-220"))
        legacy = self.mo2 / "mods" / "DynDOLOD 3 Standalone Alpha-220" / "DynDOLOD"
        for exe in ("TexGenx64.exe", "DynDOLODx64.exe"):
            _w(legacy / exe, b"x")
        self._write_catalog([{"name": "DynDOLOD 3 Standalone Alpha-220", "kind": "nexus", "modid": 68518, "version": "Alpha-220", "enabled": True, "profile_disabled": True},
                             {"name": "DynDOLOD 3 Standalone Alpha-221.1", "kind": "nexus", "modid": 68518, "version": "Alpha-221.1", "enabled": True}])
        self.assertEqual("WAITING_FOR_NEXUS_CLICK", self._run_lod()["status"])
        sa = self.mo2 / "mods" / "DynDOLOD 3 Standalone Alpha-221.1"
        for exe in ("TexGenx64.exe", "DynDOLODx64.exe"):
            _w(sa / "DynDOLOD" / exe, b"x")
        self._write_catalog([{"name": "DynDOLOD 3 Standalone Alpha-221.1", "kind": "nexus", "modid": 68518, "version": "Alpha-221.1", "enabled": True},
                             {"name": "DynDOLOD Resources SE Alpha-60", "kind": "nexus", "modid": 52897, "version": "Alpha-60", "enabled": True}])
        res = self._run_lod()
        self.assertEqual(("WAITING_FOR_NEXUS_CLICK", True), (res["status"], "DynDOLOD Resources SE Alpha-60" in res["missing"]))
        _w(sa / ".modops-install.json", json.dumps({"modid": 68518, "name": "DynDOLOD 3 Standalone Alpha-221.1"}))
        _w(self.mo2 / "mods" / "DynDOLOD Resources SE Alpha-60" / ".modops-install.json", json.dumps({"modid": 52897, "name": "DynDOLOD Resources SE Alpha-60"}))
        _w(self.profile / "modlist.txt", "+Lux\n-DynDOLOD Resources SE Alpha-60\n")
        waiting = self._run_lod()
        self.assertEqual(("WAITING_FOR_NEXUS_CLICK", True), (waiting["status"], "DynDOLOD Resources SE Alpha-60" in waiting["missing"]))
        _w(self.profile / "modlist.txt", "+Lux\n+DynDOLOD Resources SE Alpha-60\n")
        hooks = self.hooks_for_success()
        res = self._run_lod(hooks)
        self.assertEqual(("CURRENT", ["TexGenx64.exe", "xLODGenx64.exe", "DynDOLODx64.exe"]), (res["status"], hooks.started))
    def test_dyndolod_resources_retire_disable_and_addon_protection(self):
        a60, a59, a58 = [self.mo2 / "mods" / n for n in ("DynDOLOD Resources SE Alpha-60", "DynDOLOD Resources SE 3 Alpha-59", "DynDOLOD Resources SE Alpha-58")]
        a59.mkdir(parents=True)
        for p in (a60, a58):
            _w(p / ".modops-install.json", json.dumps({"modid": 52897, "name": p.name}))
        _w(self.profile / "modlist.txt", f"+{a59.name}\n+{a58.name}\n+{a60.name}\n")
        entries = [{"name": a60.name, "kind": "nexus", "modid": 52897, "enabled": True}]
        stale, disabled = ag.stale_dyndolod_resources(self.ctx, entries), ag.disable_extra_dyndolod_resources(self.ctx, entries)
        lines = (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(([x.name for x in stale], disabled, a59.is_dir()) == ([a58.name], [a59.name], True) and f"-{a59.name}" in lines and f"+{a60.name}" in lines)
        modops.shutil.rmtree(a58)
        addon = self.mo2 / "mods" / "DynDOLOD Resources - CHT Patch"
        _w(addon / ".modops-install.json", json.dumps({"modid": 99999, "name": addon.name}))
        _w(self.profile / "modlist.txt", f"+{a59.name}\n+{addon.name}\n+{a60.name}\n")
        entries2 = entries + [{"name": addon.name, "kind": "nexus", "modid": 99999, "enabled": True}]
        self.assertEqual([], ag.stale_dyndolod_resources(self.ctx, entries2))
        self.ctx.dry = True
        self.assertEqual([], ag.disable_extra_dyndolod_resources(self.ctx, entries2))
        self.assertIn(f"+{a59.name}", (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.ctx.dry = False
        self.assertEqual([a59.name], ag.disable_extra_dyndolod_resources(self.ctx, entries2))
        self.assertIn(f"+{addon.name}", (self.profile / "modlist.txt").read_text(encoding="utf-8"))

class EasyNpcAutomationTests(FakeEasyNpc, unittest.TestCase):
    def test_a_face_mod_installed_later_counts_and_a_persons_pick_stays(self):
        """2026-12-24: EasyNPC kept its first guesses of August, so "Children of the Ash" never got a face and the whole output was refused."""
        line = lambda npc, old, new: f'{{"master":"Skyrim.esm","id":"{npc}","time":"t","field":"FacePlugin","oldValue":"{old}","newValue":"{new}"}}\n'
        guesses, pick, history, at_start = line("01", "Skyrim.esm", "Skyrim.esm") + line("02", "Skyrim.esm", "Old.esp"), line("01", "Skyrim.esm", "Mine.esp"), self.appdata / "Profile.log", []
        def run(fail=False):
            hooks = make_hooks(self.clock)
            launch = easynpc_launch(self.mo2 / "mods", self.appdata, hooks, self.clock, "2026-11-24 [INF] All tasks completed\n")
            def started(exe, args):
                self.assertIn("-ModOps - CHT Fill\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))  # last run's records have last run's faces
                at_start.append(history.read_text(encoding="utf-8") if history.is_file() else "")
                with history.open("a", encoding="utf-8") as f: f.write(guesses)
                if fail: raise KeyboardInterrupt
                return launch(exe, args)
            hooks.launch = started
            return self.autogen(hooks)["status"]
        self.profile_files(modlist="+ModOps - CHT Fill\n+Lux\n")
        put(self.profile / "modops-easynpc-auto.json", '{"status": "CURRENT"}')  # written by an older version: its history holds guesses only
        put(history, guesses)
        self.assertEqual(("CURRENT", "CURRENT", [""], guesses), (run(), run(), at_start, (self.appdata / "Profile.before-dragonbreak.log").read_text(encoding="utf-8")))
        with history.open("a", encoding="utf-8") as f: f.write(guesses[:guesses.index("\n") + 1] + pick)
        with self.assertRaises(KeyboardInterrupt): run(fail=True)  # the power goes while EasyNPC works
        self.assertEqual((["", pick, pick], "CURRENT"), ((run(), at_start)[1], run()))
        self.setUp()
        self.profile_files(modlist="+ModOps - CHT Fill\n+Lux\n")
        put(self.appdata / "Profile.log", guesses + pick)  # somebody used EasyNPC before this program came: what was changed stays
        history, at_start = self.appdata / "Profile.log", []
        self.assertEqual(("CURRENT", [line("02", "Skyrim.esm", "Old.esp") + pick]), (run(), at_start))
    def test_uia_script_baml_ids_and_fail_closed_logs(self):
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertTrue(all(n in text for n in ("AutomationIdProperty", "NameProperty", "fallbacks", "IsEnabled", "SelectionItemPattern", "Step-TimeoutSeconds", "Find-Windows", "Test-WindowAlive", "$step.unless")))
        self.assertTrue(all(re.search(ag.MODULE_SELECTION["unless"], title) for title in ("TexGen Options", "DynDOLOD Options", "DynDOLOD Wizard")))  # each stood open for five minutes beside a question that never came
        self.assertIsNone(re.search(r"(?i)\$matches\b", text))
        uia.validate_spec({"process": "EasyNPC", "steps": [{"op": "wait_window"}, {"op": "click", "id": "IgnoreButton", "optional": True, "timeout": 10}, {"op": "click", "id": "BuildButton", "fallbacks": ["Build Anyway"]}]})
        self.assertEqual(([{"op": "close"}], 10), (ag.EASYNPC_DEFAULTS["finish_steps"], ag.EASYNPC_DEFAULTS["setup_steps"][0]["timeout"]))
        driver, snaps = FakeUia(), []
        hooks = make_hooks(self.clock, uia_driver=driver)
        finished = easynpc_launch(self.mo2 / "mods", self.appdata, hooks, self.clock, "2026-11-24 [INF] All tasks completed\n2026-11-24 [INF] Cleanup succeeded, build has ended.\n")
        def launch(exe, args):
            self.assertEqual([], args)
            return finished(exe, args)
        hooks.launch = launch
        res = self.autogen(hooks, snapshot=lambda c, mods=(): snaps.append(list(mods)) or self.base / "snap")
        ids = [s.get("id") for s in driver.specs[0]["steps"] if s.get("id")]
        self.assertEqual(("CURRENT", True, False), (res["status"], (self.mo2 / "mods" / "EasyNPC Output" / "NPC Appearances Merged.esp").is_file(), (self.mo2 / "mods" / "NPC Merge 2026-11-24").exists()))
        self.assertTrue(["NPC Merge 2026-11-24"] in snaps and "ConfirmLoad" in ids and "BuildButton" in ids)
        for idx, bad_log in enumerate(["2026-11-24 [INF] Cleanup succeeded, build has ended.\n",
                                         '2026-11-24 [ERR] Task \'Pack BSA Archive\' ended with status "Faulted"\n2026-11-24 [INF] Cleanup succeeded, build has ended.\n',
                                         "2026-11-24 [INF] All tasks completed\n2026-11-24 [ERR] Some tasks failed to complete or cancel\n",
                                         "2026-11-24 [ERR] Failed to start any new tasks. The build cannot complete.\n"]):
            (self.profile / "modops-easynpc-auto.json").unlink(missing_ok=True)
            lf, b_logs = self.appdata / f"Log_20261124_09300{idx}_0000001.txt", {}
            hk = make_hooks(self.clock, logs=b_logs)
            hk.launch = lambda exe, args, f=lf, b=bad_log, d=b_logs: (_w(f, b), d.__setitem__(str(f), b), FakeProc(exits_at=5, clock=self.clock))[-1]
            self.assertEqual("FAILED", self.autogen(hk)["status"], idx)
    def test_stale_merge_custom_mod_root_and_process_exit_waits(self):
        stale, old_t = self.mo2 / "mods" / "NPC Merge 2026-08-24", time.time() - 3600
        _w(stale / "NPC Appearances Merged.esp", b"old")
        _w(stale / "build_info.json", "{}")
        for p in (stale, stale / "NPC Appearances Merged.esp", stale / "build_info.json"):
            os.utime(p, (old_t, old_t))
        custom = self.base / "custom-mods"
        custom.mkdir()
        _w(self.appdata / "Settings.json", json.dumps({"modRootDirectory": str(custom)}))
        lf, logs = self.appdata / "Log_20261124_100000_0000001.txt", {}
        hooks = make_hooks(self.clock, logs=logs)
        hooks.launch = lambda exe, args: (_w(lf, "ok"), logs.__setitem__(str(lf), "2026-11-24 [INF] All tasks completed\n"), FakeProc(clock=self.clock))[-1]
        fail_res = self.autogen(hooks)
        self.assertTrue((fail_res["status"], (stale / "NPC Appearances Merged.esp").is_file()) == ("FAILED", True) and "no fresh output" in fail_res["error"])
        def launch_custom(exe, args):
            _w(lf, "ok")
            logs[str(lf)] = "2026-11-24 [INF] All tasks completed\n"
            fresh = custom / "NPC Merge 2026-11-24"
            fresh.mkdir()
            make_plugin(fresh / "NPC Appearances Merged.esp", ["Skyrim.esm"], [0x341FE])
            _w(fresh / "build_info.json", "{}")
            return FakeProc(clock=self.clock)
        hooks.launch = launch_custom
        ok_res = self.autogen(hooks)
        self.assertEqual(("CURRENT", make_plugin(self.base / "expected.esp", ["Skyrim.esm"], [0x341FE]).read_bytes()), (ok_res["status"], (self.mo2 / "mods" / "EasyNPC Output" / "NPC Appearances Merged.esp").read_bytes()))
        waits = []
        class WaitProc:
            def __init__(self, *, hang=False):
                self.pid, self.hang, self._done = 777, hang, False
            poll = lambda self: 0 if self._done else None
            def wait(self, timeout=None):
                waits.append(timeout)
                if self.hang: raise subprocess.TimeoutExpired("cmd", timeout)
                self._done = True
                return 0
        tool = {"label": "t", "exe": "T.exe", "args": [], "process": "P", "title_regex": "T", "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "close"}], "log_path": "log.txt", "success_regex": r"Done", "failure_regex": r"FATAL", "timeout_seconds": 60, "exit_wait_seconds": 12}
        self.assertEqual(("SUCCESS", [12]), (gr.run_gui_tool(make_hooks(self.clock, logs={"log.txt": "Done\n"}, proc=WaitProc()), tool, evidence_path=self.base / "e1.json")["status"], waits))
        waits.clear()
        hk_hang = make_hooks(self.clock, logs={"log.txt": "Done\n"}, proc=WaitProc(hang=True))
        with self.assertRaisesRegex(gr.AutogenError, "EXIT_TIMEOUT"):
            gr.run_gui_tool(hk_hang, tool, evidence_path=self.base / "e2.json")
        self.assertTrue(hk_hang.terminated == [777, 777] and len(waits) >= 2)
        waits.clear()
        hk_fail = make_hooks(self.clock, logs={"log.txt": "FATAL\n"}, proc=WaitProc())
        with self.assertRaisesRegex(gr.AutogenError, "GENERATION_FAILURE"):
            gr.run_gui_tool(hk_fail, tool, evidence_path=self.base / "e3.json")
        self.assertEqual(([777], [12]), (hk_fail.terminated, waits))

class GrassFingerprintTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile, self.ctx.catalogue = self.ctx.profile_dir, self.base / "catalog.json"
        modops.write_json(self.ctx.catalogue, {"schema": "modops.catalog.v1", "entries": [],
                                               "grass_generator": {"backend": "fasterngio", "version": "1.6", "url": "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip",
                                                                   "sha256": "a" * 64, "exe_sha256": "b" * 64, "output_mod": "Grass Cache", "reject": "cpu", "placement": "vanilla", "empty_cells": "write", "seasons": "auto", "worlds": ["all"]}})
        _w(self.profile / "modlist.txt", "+ModA\n# This file was automatically generated by Mod Organizer.\n-ModB\n")
        _w(self.profile / "plugins.txt", "*Skyrim.esm\n*ModA.esp\n")
        _w(self.profile / "loadorder.txt", "Skyrim.esm\nModA.esp\n")
        _w(self.mo2 / "mods" / "ModA" / "ModA.esp", b"x")
        _w(self.ini / "Skyrim.ini", "[General]\nsLanguage=ENGLISH\n")
    def test_fingerprints_hashing_and_profile_restoration(self):
        cfg = st._grass_config(self.ctx)
        before, _, _ = st._grass_inputs(self.ctx, cfg)
        for n, b in (("modlist.txt", b"# This file was automatically generated by Mod Organizer.\r\n+ModA\r\n-ModB\r\n"),
                     ("plugins.txt", b"# This file was automatically generated by Mod Organizer.\r\n*Skyrim.esm\r\n*ModA.esp\r\n"),
                     ("loadorder.txt", b"Skyrim.esm\r\nModA.esp\r\n")):
            (self.profile / n).write_bytes(b)
        (self.ini / "Skyrim.ini").write_bytes(b"[General]\r\nsLanguage=ENGLISH\r\n")
        self.assertEqual(before, st._grass_inputs(self.ctx, cfg)[0])
        (self.profile / "plugins.txt").write_bytes(b"*Skyrim.esm\r\n")
        self.assertNotEqual(before, st._grass_inputs(self.ctx, cfg)[0])
        _w(self.profile / "plugins.txt", "# Generated by Dragon Break Workshop\n*Skyrim.esm\n*Update.esm\n*ModA.esp\n")
        b_imp = st._grass_inputs(self.ctx, cfg)[0]
        (self.profile / "plugins.txt").write_bytes(b"# This file was automatically generated by Mod Organizer.\r\n*ModA.esp\r\n")
        self.assertEqual(b_imp, st._grass_inputs(self.ctx, cfg)[0])
        (self.profile / "plugins.txt").write_bytes(b"ModA.esp\r\n")
        self.assertNotEqual(b_imp, st._grass_inputs(self.ctx, cfg)[0])
        _w(self.profile / "modlist.txt", "+moda\n-ModB\n")
        _w(self.profile / "plugins.txt", "*skyrim.esm\n*moda.esp\nGhost.esp\n")
        _w(self.profile / "loadorder.txt", "Other.esp\n")
        _w(self.ini / "Skyrim.ini", "[General]\nsLanguage=ENGLISH\n[Grass]\nfGrassMaxStartFadeDistance=12000\n")
        _w(self.ini / "SkyrimCustom.ini", "[General]\nsLocalSavePath=x\n")
        self.assertEqual(before, st._grass_inputs(self.ctx, cfg)[0])
        _w(self.ini / "Skyrim.ini", "[General]\nuGridsToLoad=7\n")
        self.assertNotEqual(before, st._grass_inputs(self.ctx, cfg)[0])
        before, _, _ = st._grass_inputs(self.ctx, cfg)
        _w(self.ini / "Skyrim.ini", "[Grass]\r\n;c\r\nbAllowLoadGrass=0\r\n")
        off, _, _ = st._grass_inputs(self.ctx, cfg)
        _w(self.ini / "Skyrim.ini", "[Grass]\nbAllowLoadGrass = 0\nfGrassMaxStartFadeDistance=9\n")
        self.assertEqual((True, off), (before != off, st._grass_inputs(self.ctx, cfg)[0]))
        orig = (self.profile / "modlist.txt").read_bytes()
        with mock.patch.object(st, "_grass_run_mo2", side_effect=lambda *a: ((self.profile / "modlist.txt").write_bytes(b"+moda\n"), (self.profile / "SkyrimCustom.ini").write_bytes(b"x"))):
            st._grass_run(self.ctx, None, [], 1, self.profile)
        self.assertEqual((orig, False), ((self.profile / "modlist.txt").read_bytes(), (self.profile / "SkyrimCustom.ini").exists()))
        (self.profile / "loadorder.txt").write_bytes(b"\xff\xfe\x00bad")
        with wq.ProfileFile(self.profile / "loadorder.txt"): pass
        with mock.patch.object(st, "_grass_run_mo2", return_value=""), mock.patch("modops_worldqa.restore_stale", side_effect=OSError("locked")), self.assertRaises(st.GrassSafetyError):
            st._grass_run(self.ctx, None, [], 1, self.profile)
        _w(self.profile / "SkyrimCustom.ini.modops-worldqa-absent", b"")
        _w(self.profile / "SkyrimCustom.ini", b"x")
        self.assertTrue("SkyrimCustom.ini" in wq.restore_stale_overrides(self.profile) and not (self.profile / "SkyrimCustom.ini").exists())
    def test_grass_precache_normalization_and_changed_inputs(self):
        _w(self.mo2 / "mods" / "NGIO" / "SKSE" / "Plugins" / "GrassControl.ini", "[GrassConfig]\nUse-grass-cache = true\n")
        fake_tool = lambda ctx, tid: Path(tid)
        def ok_run(ctx, exe, args, timeout_seconds, run):
            for n, b in (("modlist.txt", b"# This file was automatically generated by Mod Organizer.\r\n+ModA\r\n-ModB\r\n"), ("plugins.txt", b"*Skyrim.esm\r\n*ModA.esp\r\n"), ("loadorder.txt", b"Skyrim.esm\r\nModA.esp\r\n")):
                (self.profile / n).write_bytes(b)
            _w(Path(args[args.index("--out") + 1]) / "Tamrielx0y0.cgid", b"CGID1234")
            return "1 worldspace(s) with LAND records\nworld Tamriel (0000003C): 1 cell(s) -> ok\nall 1 worldspace(s): wrote 1 file(s), skipped 0, empty 0, failed 0, ok\n"
        with mock.patch.object(st, "_grass_idle"), mock.patch.object(modops, "ensure_registry_tool", side_effect=fake_tool), mock.patch.object(st, "_grass_run", side_effect=ok_run), mock.patch.object(st, "await_helpers_exit"):
            res = st.grass_precache(self.ctx, execute=True, timeout_seconds=60)
        self.assertEqual(("PASS", 1), (res["status"], res["cgid_count"]))
        mutate_run = lambda ctx, exe, args, timeout_seconds, run: (_w(self.profile / "modlist.txt", "-ModA\n"), "all 0 worldspace(s): wrote 0 file(s), skipped 0, empty 0, failed 0, ok\n")[-1]
        with mock.patch.object(st, "_grass_idle"), mock.patch.object(modops, "ensure_registry_tool", side_effect=fake_tool), mock.patch.object(st, "_grass_run", side_effect=mutate_run), \
             mock.patch.object(st, "_grass_completion", return_value={"files": {}, "empty": []}), mock.patch.object(st, "await_helpers_exit"), self.assertRaisesRegex(ValueError, r"changed during generation; old cache retained .*moda\.esp"):
            st.grass_precache(self.ctx, execute=True, timeout_seconds=60)

class HimboDetectionTests(FakeMO2, unittest.TestCase):
    BODY = {"enabled": True, "merge_missing": True, "trimorphs": True, "tool_mod": "BodySlide Tool", "tool_sha256": "0" * 64,
            "source_mods": ["CBBE", "Winged Hussar"], "preset": "CBBE Curvy", "groups": ["CBBE 3BA - Welkynar Hussar"], "output_mod": "BodySlide Output"}
    def test_himbo_ksa_detection_and_not_applicable(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        for mod in ("CBBE", "Winged Hussar", "HIMBO", "BodySlide Tool"):
            (self.mo2 / "mods" / mod / "CalienteTools" / "BodySlide").mkdir(parents=True)
        hbs = self.mo2 / "mods" / "HIMBO" / "CalienteTools" / "BodySlide"
        _w(hbs / "SliderPresets" / "HIMBO.xml", "<SliderPresets><Preset name='HIMBO Default'/></SliderPresets>")
        _w(hbs / "SliderGroups" / "HIMBO Core.xml", "<SliderGroups><Group name='HIMBO'/><Group name='HIMBO Body for SOS'/></SliderGroups>")
        _w(hbs / "SliderSets" / "HIMBO.osp", "<SliderSetInfo><SliderSet name='HIMBO Body - SOS'/></SliderSetInfo>")
        _w(self.ctx.profile_dir / "modlist.txt", "+CBBE\n+HIMBO\n")
        res_na = ag.run_himbo(self.ctx, self.BODY, {"enabled": True, "ksa_only": True, "preset_preferences": ["HIMBO Default"]}, run_bodyslide=lambda *a, **k: self.fail("should not invoke BodySlide"))
        self.assertTrue(res_na["status"] == "NOT_APPLICABLE" and "no KSA or named group" in res_na["reason"])
        wbs = self.mo2 / "mods" / "Winged Hussar" / "CalienteTools" / "BodySlide"
        _w(wbs / "SliderGroups" / "HIMBO KSA - KSWS04.xml", "<SliderGroups><Group name='CBBE 3BA - Welkynar Hussar'/><Group name='CBBE 3BA KSA - Welkynar Hussar'/><Group name='HIMBO KSA - Welkynar Hussar'/></SliderGroups>")
        _w(wbs / "SliderSets" / "HIMBO KSA - KSWS04.osp", "<SliderSetInfo><SliderSet name='HIMBO KSA - Body - Welkynar Hussar'/></SliderSetInfo>")
        _w(self.mo2 / "mods" / "HIMBO Physics Addon" / "CalienteTools" / "BodySlide" / "SliderGroups" / "HIMBO Core Physics.xml", "<SliderGroups><Group name='HIMBO Body for SOS Phys (SMP)'/></SliderGroups>")
        _w(self.ctx.profile_dir / "modlist.txt", "+Winged Hussar\n+HIMBO Physics Addon\n+HIMBO\n+CBBE\n")
        seen = {}
        res = ag.run_himbo(self.ctx, self.BODY, {"enabled": True, "ksa_only": True, "preset_preferences": ["HIMBO Default"]}, run_bodyslide=lambda c, cfg, **kw: seen.update(config=cfg) or {"status": "GENERATED", "added_count": 1, "mesh_count": 2})
        cfg = seen["config"]
        self.assertEqual(("GENERATED", "HIMBO Default", ["HIMBO KSA - Welkynar Hussar"]), (res["status"], cfg["preset"], cfg["groups"]))
        self.assertLess(cfg["source_mods"].index("HIMBO"), cfg["source_mods"].index("HIMBO Physics Addon"))
        named = ag.resolve_himbo(self.ctx, self.BODY, {"ksa_only": True, "groups": ["himbo body for sos phys (smp)", "HIMBO Not Installed"], "preset_preferences": ["HIMBO Default"]})
        self.assertEqual(["HIMBO Body for SOS Phys (SMP)", "HIMBO KSA - Welkynar Hussar"], named["groups"])  # A09 F6: a refit group named in the catalogue builds too
