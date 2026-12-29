import contextlib, datetime as dt, io, json, os, time, unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops, put
from _helpers import bsa_file, group, plugin_bytes, record, sub
import modops_compact as cmp, modops_compat_patches as cpp, modops_conflict_patch as cp, modops_conflicts as conf
import modops_fastpath as fp, modops_leveled as lv, modops_lod as lod, modops_mcm as mcm, modops_oar as oar
import modops_pandora as pan, modops_requirements as req, modops_rules as rules, modops_shared as sh
import modops_sources as src, modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs


class V1111cTrackBRegressions(FakeMO2, unittest.TestCase):
    def _mods(self, *names):
        put(self.ctx.profile_dir / "modlist.txt", "".join(f"+{n}\n" for n in names))
        return self.mo2 / "mods"

    def test_requirements_batch25_split_budget_cache_and_batched_candidates(self):
        ad, mp, eq = src.NexusGithubAdapter(), mock.patch.object, self.assertEqual
        eq(25, ad.requirements_batch_size)
        # 1. Binary split on non-schema per-alias error vs stop on true schema error
        e1 = self.entry("Good", kind="nexus", modid=101, fileid=1, version="1.0")
        e2 = self.entry("Bad", kind="nexus", modid=102, fileid=2, version="1.0")
        self.catalog([e1, e2])
        self._mods()
        calls = []

        def fake_gql(query, _vars):
            calls.append(query)
            if '"101"' in query and '"102"' in query: raise modops.ModopsError("Nexus GraphQL batch item error")
            if '"102"' in query: raise modops.ModopsError("Nexus GraphQL batch item error")
            return {"r0": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": []}}}

        with mp(modops, "nexus_query", side_effect=fake_gql): _, r = req.audit(self.ctx, adapter=ad, persist=True)
        self.assertTrue(len(calls) >= 3 and r["metadata_failures"] >= 2)
        rc = self.ctx.profile_dir / "modops-requirements-cache.json"
        c_data = modops.load_json(rc)
        self.assertIn(req._cache_key(101), c_data["items"])
        eq(2, c_data["cursor"])
        resp_srv = mock.MagicMock(headers={}, __enter__=lambda s: s, __exit__=lambda *_: False, read=lambda n: b'{"data":null,"errors":[{"message":"Rate limit"}]}')
        with mp(modops.urllib.request, "urlopen", return_value=resp_srv), mp(modops, "_nexus_next_call", 0.0), \
                self.assertRaises(modops.ModopsError) as cm_srv: ad.requirements_batch([101])
        self.assertNotIsInstance(cm_srv.exception, src.RequirementsSchemaError)

        scalls = []
        with mp(modops, "nexus_query", side_effect=lambda q, _: (scalls.append(q), (_ for _ in ()).throw(modops.ModopsError("Nexus GraphQL metadata error; never downloading from website")))[1]):
            rc.unlink()
            req.audit(self.ctx, adapter=ad, persist=False)
        eq(1, len(scalls))

        put(rc, json.dumps({"schema": req.CACHE_SCHEMA, "items": {
            "[101, 1, \"1.0\"]": {"checked_utc": "2026-12-28T00:00:00+00:00", "data": {"requirements": []}}}}))
        now = dt.datetime(2026, 12, 28, 0, 5, tzinfo=dt.timezone.utc)
        with mp(modops, "_nexus_next_call", time.monotonic() + 10.0), mp(modops, "nexus_query", return_value={"r0": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": []}}}) as mq:
            req.audit(self.ctx, adapter=ad, now=now, full=False, persist=False)
            eq(0, mq.call_count)
            req.audit(self.ctx, adapter=ad, now=now, full=True, persist=False)
            eq(1, mq.call_count)

        self.catalog([self.entry("Child", kind="nexus", modid=201, fileid=10, version="1.0")])
        put(rc, json.dumps({"schema": req.CACHE_SCHEMA, "items": {
            "[201]": {"checked_utc": "2026-12-28T00:00:00+00:00", "data": {"requirements": [{"modId": 301, "modName": "Lib", "url": "https://www.nexusmods.com/skyrimspecialedition/mods/301"}]}}}}))
        meta_row = {"files": [{"fileId": 900, "name": "Lib 1.0", "version": "1.0", "category": "MAIN", "date": 1, "size": 100}],
                    "name": "Lib", "author": "A", "version": "1.0", "updated": "2026-01-01", "adult": False,
                    "description": "", "requirements": [], "contents": None, "metadata_complete": True}
        with mp(ad, "metadata_batch", return_value={301: meta_row}) as mb, \
                mp(ad, "file_contents", return_value=[{"filePath": "SKSE/Plugins/Lib.dll"}]) as fc, \
                mp(src.add, "nexus_metadata", side_effect=AssertionError("must not call unbatched")):
            req.audit(self.ctx, adapter=ad, now=now, persist=False)
        eq((1, 1), (mb.call_count, fc.call_count))

    def test_damaged_stat_cache_pandora_skip_tool_rules_and_pgpatcher(self):
        eq, mp = self.assertEqual, mock.patch.object
        # 1. damaged() stat-hash cache hit + tamper detection
        out = self.mo2 / "mods" / "LODOut"
        f = put(out / "meshes/a.nif", b"hello")
        os.utime(f, (1700000000, 1700000000))
        files = {"meshes/a.nif": sh.sha256_bytes(b"hello")}
        eq("", rules.damaged(out, files, ctx=self.ctx))
        with mp(sh, "hash_file", side_effect=AssertionError("should use stat cache")):
            eq("", rules.damaged(out, files, ctx=self.ctx))
        f.write_bytes(b"tampered!")
        self.assertIn("changed", rules.damaged(out, files, ctx=self.ctx))
        f.write_bytes(b"HELLO")  # same size, different mtime -> full SHA-256 catches tamper
        os.utime(f, (1700000100, 1700000100))
        self.assertIn("changed", rules.damaged(out, files, ctx=self.ctx))

        # 2. Pandora keep_originals skips OAR/DAR case-insensitively
        mods = self._mods("AnimMod")
        for rel, data in (("idle.hkx", b"ok"), ("OpenAnimationReplacer/x/a.hkx", b"skip1"), ("DynamicAnimationReplacer/y/b.hkx", b"skip2")):
            put(mods / "AnimMod/meshes/actors/character/animations" / rel, data)
        store = self.base / "store"
        pan.keep_originals(mods, ["AnimMod"], store)
        eq(["AnimMod/meshes/actors/character/animations/idle.hkx"], sorted(p.relative_to(store).as_posix() for p in store.rglob("*") if p.is_file()))

        # 3. DynDOLOD/TexGen/xLODGen track PGPatcher Output and TexGen tracks PBR landscape/DLC
        trules, pd = modops.load_json(ROOT / "config" / "tool-rules.json")["tools"], self.ctx.profile_dir
        for k in ("texgen", "dyndolod", "xlodgen"): self.assertNotIn("PGPatcher Output*", trules[k].get("ignore", []))
        mods = self._mods("PGPatcher Output")
        put(pd / "plugins.txt", "*PGPatcher.esp\n")
        pg_esp, pg_dds = mods / "PGPatcher Output/PGPatcher.esp", mods / "PGPatcher Output/textures/pbr/landscape/rock.dds"
        put(pg_esp, plugin_bytes([group("TXST", [record("TXST", 0x801, [sub("EDID", b"A\0")])])]))
        put(pg_dds, b"d1")
        fp1 = (rules.inputs(self.ctx, "dyndolod"), rules.inputs(self.ctx, "texgen"))
        put(pg_esp, plugin_bytes([group("TXST", [record("TXST", 0x801, [sub("EDID", b"BB\0")])])]))
        put(pg_dds, b"d2-updated")
        fp2 = (rules.inputs(self.ctx, "dyndolod"), rules.inputs(self.ctx, "texgen"))
        self.assertTrue(fp1[0] != fp2[0] and fp1[1] != fp2[1])

        # 4. PGPatcher clean-machine 4K TruePBR settings seed + 5400s timeout + marker completion
        exe = put(mods / "PGPatcher/PGPatcher.exe", b"mz")
        cfg_p = exe.parent / "cfg/settings.json"
        modops.carry_pgpatcher_settings(self.ctx, exe)
        seeded = modops.load_json(cfg_p)
        self.assertTrue("RACE" in seeded["processing"]["allowedmodelrecordtypes"] and seeded["output"]["dir"].endswith("PGPatcher Output"))
        put(cfg_p, '{"output":{"dir":"Z:/old"}}')
        modops.carry_pgpatcher_settings(self.ctx, exe)
        eq(str(mods / "PGPatcher Output"), modops.load_json(cfg_p)["output"]["dir"])
        done, lp = mods / "PGPatcher Output/PGPatcher.esp", exe.parent / "log/PGPatcher.log"
        proc = mock.Mock(pid=999, returncode=0, poll=mock.Mock(return_value=None))
        spawn = lambda *a, **k: (put(lp, "Finished patching cleanly\n"), put(done, b"esp"), proc)[2]
        with mock.patch("subprocess.Popen", side_effect=spawn), mp(modops, "terminate_tree") as kill, \
                mock.patch("time.sleep"), mock.patch("time.monotonic", side_effect=[0, 1, 2, 3]):
            modops.run_mo2_generator(self.ctx, exe, [], "PGPatcher", done_file=done)
        eq(1, kill.call_count)
        put(lp, "hdr1\nFinished patching cleanly\n")
        pre = {lp: modops._log_snap(lp)}
        put(lp, "hdr2\nFinished patching cleanly\n")
        os.utime(lp, (time.time() + 2, time.time() + 2))
        eq((True, True), modops._done_file_sig(done, (lp,), time.time() - 5, pre)[1:])
        with mp(Path, "open", side_effect=PermissionError("locked")):
            eq((False, False), modops._done_file_sig(done, (lp,), time.time() - 5, pre)[1:])

    def test_conflict_patch_and_5000mod_hotspots(self):
        mods, eq, mp = self._mods("A", "LOD"), self.assertEqual, mock.patch.object
        p_a = put(mods / "A/A.esp", plugin_bytes([]))
        p_d = put(mods / "LOD/DynDOLOD.esm", plugin_bytes([]))
        vis = {"a.esp": {"path": p_a, "mod": "A"}, "dyndolod.esm": {"path": p_d, "mod": "LOD"}}
        eq(cp.fingerprint(["A.esp"], vis, exclusions=("DynDOLOD.esm",)), cp.fingerprint(["A.esp", "DynDOLOD.esm"], vis, exclusions=("DynDOLOD.esm",)))
        p_m = put(mods / "A/M.esp", plugin_bytes([], masters=("DynDOLOD.esm",)))
        vis["m.esp"] = {"path": p_m, "mod": "A"}
        self.assertNotEqual(cp.fingerprint(["M.esp"], vis, exclusions=("DynDOLOD.esm",)), cp.fingerprint(["M.esp", "DynDOLOD.esm"], vis, exclusions=("DynDOLOD.esm",)))
        many = [f"P{i:02d}.esp" for i in range(10)]
        mvis = {n.casefold(): {"path": put(mods / "A" / n, plugin_bytes([])), "name": n, "mod": "A"} for n in many}
        eq((len(many), []), (len(cp.scan_order(many, mvis)), lv.analyse(many, mvis)["errors"]))

        eq(["B", "A", "C"], conf.priority_order(["A", "B", "C"], [{"name": "A", "after": ["B"]}])[0])
        with self.assertRaises(ValueError): conf.priority_order(["A", "B"], [{"name": "A", "after": ["B"]}, {"name": "B", "after": ["A"]}])
        self.assertIs(lod.BASE_PLUGINS, vfs.BASE_PLUGINS)

        self.ctx.compact = True
        ents = [self.entry("M1", plugins=["M1.esp"]), self.entry("M2", plugins=["M2.esp"])]
        with mp(cmp, "all_dependents", return_value={}), mp(modops, "requires_install", return_value=False), \
                mp(cmp, "build_reference_index", return_value={"ok": True}) as bri, mp(cmp, "preview_one", return_value=(True, "PROVEN_COMPACTABLE")):
            eq(2, len(cmp.budget_compaction_projection(self.ctx, ents)))
        eq(1, bri.call_count)

        put(self.ctx.profile_dir / "plugins.txt", "*A.esp\n")
        with mp(st, "scan_formids", wraps=st.scan_formids) as sf: st.capacity(self.ctx)
        eq(1, sf.call_count)

        gc = mods / "Grass Cache"
        put(gc / ".modops-grass.json", '{"ok":true}')
        cg_a = put(gc / "Grass/a.cgid", b"1")
        put(self.ctx.profile_dir / "modlist.txt", "+Grass Cache\n")
        d1 = fp.install_digests(self.ctx)["install/grass cache"]
        cg_a.write_bytes(b"1234")
        d1b = fp.install_digests(self.ctx)["install/grass cache"]
        put(gc / "Grass/b.cgid", b"2")
        self.assertTrue(d1 != d1b and d1b != fp.install_digests(self.ctx)["install/grass cache"])

        hkx = "meshes/actors/character/animations/openanimationreplacer/x/s1"
        c_txt = json.dumps({"priority": 100, "conditions": [{"condition": "IsSneaking"}]})
        trees = [("LowMod", [(f"{hkx}/config.json", put(mods / "LowMod" / hkx / "config.json", c_txt)), (f"{hkx}/a.hkx", put(mods / "LowMod" / hkx / "a.hkx", b"1"))]),
                 ("HighMod", [(f"{hkx.replace('s1', 's2')}/config.json", put(mods / "HighMod" / hkx.replace("s1", "s2") / "config.json", c_txt)),
                              (f"{hkx.replace('s1', 's2')}/a.hkx", put(mods / "HighMod" / hkx.replace("s1", "s2") / "a.hkx", b"2"))])]
        res0, res1 = oar.apply(self.ctx, trees), oar.apply(self.ctx, trees, resolve_ties=True)
        eq((1, 0, 1, 1, 99), (len(res0["ties"]), res0["changed"], len(res1["ties"]), res1["changed"], modops.load_json(mods / oar.MOD_NAME / hkx / "user.json")["priority"]))
        r_inv = [{"folder": f"f{i}", "owner": f"O{i}", "player": False, "open": False, "priority": p, "files": {"a.hkx"}} for i, p in enumerate((99, 100, 100))]
        r_pp = [{"folder": f"p{i}", "owner": f"O{i}", "player": True, "open": False, "priority": 100, "files": {"a.hkx"}} for i in range(2)]
        r_fb = [{"folder": "a", "owner": "A", "player": True, "open": False, "priority": oar.FALLBACK, "files": {"a.hkx"}},
                {"folder": "b", "owner": "B", "player": False, "open": True, "priority": oar.FALLBACK, "files": {"a.hkx"}}]
        eq(({"f0": 98, "f1": 99}, {"p1": 101}, {"b": oar.FALLBACK + 1}),
           (oar.equal_priority_ties(r_inv)[1], oar.equal_priority_ties(r_pp)[1], oar.equal_priority_ties(r_fb)[1]))

        rep = {"counts": {}, "candidates": [{"nexus_modid": 11, "status": "NEEDS_FILE", "patch_plugins": ["P1.esp"]},
                                            {"nexus_modid": 22, "status": "NEEDS_FILE", "patch_plugins": ["P2.esp"]}]}
        with mp(src, "_batch_mod_files", return_value={11: [], 22: []}) as bmf: cpp.resolve_files(rep, contents=lambda m, f: [])
        eq((1, [11, 22]), (bmf.call_count, bmf.call_args.args[0]))

    def test_mcm_bsa_cache_key_problems_smoothcam_hotkeys_and_readback_audit(self):
        c, mods, eq, mp = self.ctx, self._mods(mcm.MOD_NAME, "BsaMod", "Keys", "SCMod", "SCPreset"), self.assertEqual, mock.patch.object
        bp = put(mods / "BsaMod/Demo.bsa", bsa_file({"scripts/demo_mcm.pex": b"SKI_ConfigBase OnPageReset"}))
        mcm._BSA_PEX_MEMO.clear()
        with mp(tr, "_bsa_resources", wraps=tr._bsa_resources) as spy:
            eq(["BsaMod: demo_mcm.pex"], mcm.undecided_menus(c))
            eq(["BsaMod: demo_mcm.pex"], mcm.undecided_menus(c))
            mcm._BSA_PEX_MEMO.clear()
            eq(["BsaMod: demo_mcm.pex"], mcm.undecided_menus(c))
            eq(1, spy.call_count)
            put(bp, bsa_file({"scripts/demo_mcm.pex": b"MCM_ConfigBase OnPageReset"}))
            os.utime(bp, (bp.stat().st_atime + 10, bp.stat().st_mtime + 10))
            eq([], mcm.undecided_menus(c))
            eq(2, spy.call_count)

        for pid in ("Morning Fogs SSE", "DynDOLOD", "HitWhereYouAim", "DismemberingFramework",
                    "StealthKillDetectionFix", "DragonsUseThuum", "PerfectlyValidWards", "FireBurns"):
            put(mods / "Keys/MCM/Config" / pid / "settings.ini", "[Main]\na=1\n")
        for scr in ("sr_mcm_scr clwmcm01script _lull_mcmconfig ssmainquestsettingsmcmscript dfmainquestsettingsmcmscript cste_mcmlayoutscript "
                    "kssc_mcmlayoutscript _ShadowOfSkyrimMCM hm_mcm aaaQLMCMScript Helios_MCM revmcmscript crbmcmscript condiexp_MCM "
                    "JB1ChattyMCMScript JB1EOOMCMScript").split():
            put(mods / "Keys/Scripts" / f"{scr}.pex", b"SKI_ConfigBase OnPageReset")
        eq([], mcm.undecided_menus(c))

        for rel, body in (
            ("Keys/MCM/Config/SkyUI_SE/settings.ini", "[Controls]\niFavoriteGroupUseHotkey1=59\niFavoriteGroupUseHotkey2=61\n"),
            (f"{mcm.MOD_NAME}/MCM/Settings/SkyUI_SE.ini", "[Controls]\niFavoriteGroupUseHotkey1=-1\niFavoriteGroupUseHotkey2=0\n"),
            ("Keys/SKSE/Plugins/skyprompt/settings.json", '{"n_max_buttons": 4, "button_count": 3, "num_keys": 2}'),
            ("Keys/SKSE/Plugins/DetailedMiniMap.ini", "[Map]\nToggleKey=49\nLocalMapKey=38\nBeamKey=48\n"),
            ("Keys/SKSE/Plugins/DragonAspectFlight.ini", "[Hotkeys]\nActivationCode=0x30\nAscendCode=57\nDescendCode=42\n"),
            ("Keys/SKSE/Plugins/UnsearchedCorpsesIndicator.ini", "iToggleKey = 38\niToggleModifier = 0\n"),
            ("Keys/SKSE/Plugins/FightWithMe.ini", "[BattlePlan]\niKey = 71\niOverheadKey = 76\niGamepadKey = 2\niOverheadGamepadKey = 128\n"),
            ("Keys/SKSE/Plugins/float_ok.json", '{"buttonScale": 2.5}'),
        ): put(mods / rel, body)
        ow = self.mo2 / "overwrite/SKSE/Plugins"
        put(ow / "DetailedMiniMap_User.ini", "[Map]\nToggleKey=49\nLocalMapKey=38\nBeamKey=48\n")
        put(ow / "wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 34\ntoggleEditHints = 35\n")
        preset_d = {"alwaysOffsetStealthMeter": True, "hideNonCombatCrosshair": True, "hideCrosshairMeleeCombat": True,
                    "disableDeltaTime": True, "shoulderSwapKey": -1}
        vanilla_d = mcm.read_json(mcm.RUNTIME_PRESETS_FILE)["smoothcam"]["vanilla_defaults"]
        put(mods / "SCMod/SKSE/Plugins/SmoothCam.dll", b"dll")
        put(mods / "SCPreset/SKSE/Plugins/SmoothCamPreset3.json", json.dumps(preset_d))
        ow_sc = put(ow / "SmoothCam.json", json.dumps(vanilla_d))
        put(c.profile_dir / "Skyrim.ini", "[VATS]\nbVATSDisable=0\n")
        put(c.profile_dir / "SkyrimPrefs.ini", "[Interface]\nbGeneralSubtitles=1\nbDialogueSubtitles=1\n")

        with contextlib.redirect_stdout(io.StringIO()): rep = mcm.apply_runtime_settings(c, cpu_cores=8, ram_gb=32)
        eq(("APPLIED", True, False, preset_d), (
            rep["smoothcam"]["status"], rep["smoothcam"]["overwrite_cleared"], ow_sc.exists(),
            modops.load_json(mods / mcm.MOD_NAME / "SKSE/Plugins/SmoothCam.json")))
        wh_m = mods / mcm.MOD_NAME / "SKSE/Plugins/wheeler/Controls.ini"
        self.assertTrue(wh_m.is_file())
        eq([], mcm.key_problems(c))
        put(ow / "wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 35\ntoggleEditHints = 22\n# edited\n")
        eq("PASS", mcm.verify_runtime_settings(c, cpu_cores=8, ram_gb=32)["status"])
        custom_d = {**vanilla_d, "standing": {**vanilla_d["standing"], "sideOffset": 33.0}}
        put(ow_sc, json.dumps(custom_d))
        with contextlib.redirect_stdout(io.StringIO()): rep2 = mcm.apply_runtime_settings(c, cpu_cores=8, ram_gb=32)
        eq((False, str(ow_sc), True, custom_d), (
            rep2["smoothcam"]["overwrite_cleared"], rep2["smoothcam"]["path"], "# edited" in wh_m.read_text("utf-8"), modops.load_json(ow_sc)))

        put(mods / "Keys/MCM/Config/StillUndecided/settings.ini", "[A]\nx=1\n")
        ver = mcm.verify_runtime_settings(c, cpu_cores=8, ram_gb=32)
        eq(("PASS", ["Keys: StillUndecided"], []), (ver["status"], ver["undecided_menus"], ver["key_problems"]))
        with mp(st, "readback", return_value={"status": "PASS", "differences": []}), contextlib.redirect_stdout(io.StringIO()): modops.go_readback(c)
        saved = modops.load_json(c.profile_dir / mcm.AUDIT_FILE)
        eq((["Keys: StillUndecided"], []), (saved["undecided_menus"], saved["key_problems"]))
        with mp(st, "readback", return_value={"status": "PASS", "differences": []}), \
                mp(mcm, "verify_runtime_settings", side_effect=RuntimeError("boom")), contextlib.redirect_stdout(io.StringIO()): modops.go_readback(c)
        saved2 = modops.load_json(c.profile_dir / mcm.AUDIT_FILE)
        eq((["Keys: StillUndecided"], []), (saved2["undecided_menus"], saved2["key_problems"]))
