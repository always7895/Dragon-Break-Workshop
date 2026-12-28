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
        ad = src.NexusGithubAdapter()
        self.assertEqual(25, ad.requirements_batch_size)
        # 1. Binary split on non-schema per-alias error vs stop on true schema error
        e1 = self.entry("Good", kind="nexus", modid=101, fileid=1, version="1.0")
        e2 = self.entry("Bad", kind="nexus", modid=102, fileid=2, version="1.0")
        self.catalog([e1, e2])
        self._mods()
        calls = []

        def fake_gql(query, _vars):
            calls.append(query)
            if '"101"' in query and '"102"' in query:
                raise modops.ModopsError("Nexus GraphQL batch item error")
            if '"102"' in query:
                raise modops.ModopsError("Nexus GraphQL batch item error")
            return {"r0": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": []}}}

        with mock.patch.object(modops, "nexus_query", side_effect=fake_gql):
            _, r = req.audit(self.ctx, adapter=ad, persist=True)
        self.assertTrue(len(calls) >= 3 and r["metadata_failures"] >= 2)
        c_data = json.loads((self.ctx.profile_dir / "modops-requirements-cache.json").read_text("utf-8"))
        self.assertIn(req._cache_key(101), c_data["items"])
        self.assertEqual(2, c_data["cursor"])
        resp_srv = mock.MagicMock(headers={}, __enter__=lambda s: s, __exit__=lambda *_: False, read=lambda n: b'{"data":null,"errors":[{"message":"Rate limit"}]}')
        with mock.patch.object(modops.urllib.request, "urlopen", return_value=resp_srv), mock.patch.object(modops, "_nexus_next_call", 0.0), \
                self.assertRaises(modops.ModopsError) as cm_srv:
            ad.requirements_batch([101])
        self.assertNotIsInstance(cm_srv.exception, src.RequirementsSchemaError)

        # Schema error stops without splitting
        scalls = []
        with mock.patch.object(modops, "nexus_query", side_effect=lambda q, _: (scalls.append(q), (_ for _ in ()).throw(modops.ModopsError("Nexus GraphQL metadata error; never downloading from website")))[1]):
            (self.ctx.profile_dir / "modops-requirements-cache.json").unlink()
            req.audit(self.ctx, adapter=ad, persist=False)
        self.assertEqual(1, len(scalls))

        # 2. full=True survives >5s next_call guard while full=False stops; modid cache hits across fileid change
        put(self.ctx.profile_dir / "modops-requirements-cache.json", json.dumps({"schema": req.CACHE_SCHEMA, "items": {
            "[101, 1, \"1.0\"]": {"checked_utc": "2026-12-28T00:00:00+00:00", "data": {"requirements": []}}}}))
        now = dt.datetime(2026, 12, 28, 0, 5, tzinfo=dt.timezone.utc)
        with mock.patch.object(modops, "_nexus_next_call", time.monotonic() + 10.0), mock.patch.object(modops, "nexus_query", return_value={"r0": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": []}}}) as mq:
            req.audit(self.ctx, adapter=ad, now=now, full=False, persist=False)
            self.assertEqual(0, mq.call_count)
            req.audit(self.ctx, adapter=ad, now=now, full=True, persist=False)
            self.assertEqual(1, mq.call_count)

        # 3. Batched candidate metadata + file_contents without double nexus_metadata call
        parent = self.entry("Child", kind="nexus", modid=201, fileid=10, version="1.0")
        self.catalog([parent])
        put(self.ctx.profile_dir / "modops-requirements-cache.json", json.dumps({"schema": req.CACHE_SCHEMA, "items": {
            "[201]": {"checked_utc": "2026-12-28T00:00:00+00:00", "data": {"requirements": [{"modId": 301, "modName": "Lib", "url": "https://www.nexusmods.com/skyrimspecialedition/mods/301"}]}}}}))
        meta_row = {"files": [{"fileId": 900, "name": "Lib 1.0", "version": "1.0", "category": "MAIN", "date": 1, "size": 100}],
                    "name": "Lib", "author": "A", "version": "1.0", "updated": "2026-01-01", "adult": False,
                    "description": "", "requirements": [], "contents": None, "metadata_complete": True}
        with mock.patch.object(ad, "metadata_batch", return_value={301: meta_row}) as mb, \
                mock.patch.object(ad, "file_contents", return_value=[{"filePath": "SKSE/Plugins/Lib.dll"}]) as fc, \
                mock.patch.object(src.add, "nexus_metadata", side_effect=AssertionError("must not call unbatched")):
            req.audit(self.ctx, adapter=ad, now=now, persist=False)
        self.assertEqual((1, 1), (mb.call_count, fc.call_count))

    def test_damaged_stat_cache_pandora_skip_tool_rules_and_pgpatcher(self):
        # 1. damaged() stat-hash cache hit + tamper detection
        out = self.mo2 / "mods" / "LODOut"
        f = put(out / "meshes/a.nif", b"hello")
        os.utime(f, (1700000000, 1700000000))
        files = {"meshes/a.nif": sh.sha256_bytes(b"hello")}
        self.assertEqual("", rules.damaged(out, files, ctx=self.ctx))
        with mock.patch.object(sh, "hash_file", side_effect=AssertionError("should use stat cache")):
            self.assertEqual("", rules.damaged(out, files, ctx=self.ctx))
        f.write_bytes(b"tampered!")
        self.assertIn("changed", rules.damaged(out, files, ctx=self.ctx))
        f.write_bytes(b"HELLO")  # same size, different mtime -> full SHA-256 catches tamper
        os.utime(f, (1700000100, 1700000100))
        self.assertIn("changed", rules.damaged(out, files, ctx=self.ctx))

        # 2. Pandora keep_originals skips OAR/DAR case-insensitively
        mods = self._mods("AnimMod")
        put(mods / "AnimMod/meshes/actors/character/animations/idle.hkx", b"ok")
        put(mods / "AnimMod/meshes/actors/character/animations/OpenAnimationReplacer/x/a.hkx", b"skip1")
        put(mods / "AnimMod/meshes/actors/character/animations/DynamicAnimationReplacer/y/b.hkx", b"skip2")
        store = self.base / "store"
        pan.keep_originals(mods, ["AnimMod"], store)
        kept = sorted(p.relative_to(store).as_posix() for p in store.rglob("*") if p.is_file())
        self.assertEqual(["AnimMod/meshes/actors/character/animations/idle.hkx"], kept)

        # 3. DynDOLOD/TexGen/xLODGen track PGPatcher Output and TexGen tracks PBR landscape/DLC
        trules = json.loads((ROOT / "config" / "tool-rules.json").read_text("utf-8"))["tools"]
        for k in ("texgen", "dyndolod", "xlodgen"):
            self.assertNotIn("PGPatcher Output*", trules[k].get("ignore", []))
        mods = self._mods("PGPatcher Output")
        put(self.ctx.profile_dir / "plugins.txt", "*PGPatcher.esp\n")
        put(mods / "PGPatcher Output/PGPatcher.esp", plugin_bytes([group("TXST", [record("TXST", 0x801, [sub("EDID", b"A\0")])])]))
        put(mods / "PGPatcher Output/textures/pbr/landscape/rock.dds", b"d1")
        fp1 = (rules.inputs(self.ctx, "dyndolod"), rules.inputs(self.ctx, "texgen"))
        put(mods / "PGPatcher Output/PGPatcher.esp", plugin_bytes([group("TXST", [record("TXST", 0x801, [sub("EDID", b"BB\0")])])]))
        put(mods / "PGPatcher Output/textures/pbr/landscape/rock.dds", b"d2-updated")
        fp2 = (rules.inputs(self.ctx, "dyndolod"), rules.inputs(self.ctx, "texgen"))
        self.assertTrue(fp1[0] != fp2[0] and fp1[1] != fp2[1])

        # 4. PGPatcher clean-machine 4K TruePBR settings seed + 5400s timeout + marker completion
        exe = put(mods / "PGPatcher/PGPatcher.exe", b"mz")
        modops.carry_pgpatcher_settings(self.ctx, exe)
        seeded = json.loads((exe.parent / "cfg/settings.json").read_text("utf-8"))
        self.assertTrue("RACE" in seeded["processing"]["allowedmodelrecordtypes"] and seeded["output"]["dir"].endswith("PGPatcher Output"))
        put(exe.parent / "cfg/settings.json", json.dumps({"output": {"dir": "Z:/old"}}))
        modops.carry_pgpatcher_settings(self.ctx, exe)
        self.assertEqual(str(mods / "PGPatcher Output"), modops.load_json(exe.parent / "cfg/settings.json")["output"]["dir"])
        done = mods / "PGPatcher Output/PGPatcher.esp"
        proc = mock.Mock(pid=999, returncode=0, poll=mock.Mock(return_value=None))
        spawn = lambda *a, **k: (put(exe.parent / "log/PGPatcher.log", "Finished patching cleanly\n"), put(done, b"esp"), proc)[2]
        with mock.patch("subprocess.Popen", side_effect=spawn), mock.patch.object(modops, "terminate_tree") as kill, \
                mock.patch("time.sleep"), mock.patch("time.monotonic", side_effect=[0, 1, 2, 3]):
            modops.run_mo2_generator(self.ctx, exe, [], "PGPatcher", done_file=done)
        self.assertEqual(1, kill.call_count)

    def test_conflict_patch_and_5000mod_hotspots(self):
        # 1. conflict_patch fingerprint skips redundant run when excluded_masters empty, invalidates if mastered
        mods = self._mods("A", "LOD")
        p_a = put(mods / "A/A.esp", plugin_bytes([]))
        p_d = put(mods / "LOD/DynDOLOD.esm", plugin_bytes([]))
        vis = {"a.esp": {"path": p_a, "mod": "A"}, "dyndolod.esm": {"path": p_d, "mod": "LOD"}}
        self.assertEqual(cp.fingerprint(["A.esp"], vis, exclusions=("DynDOLOD.esm",)), cp.fingerprint(["A.esp", "DynDOLOD.esm"], vis, exclusions=("DynDOLOD.esm",)))
        p_m = put(mods / "A/M.esp", plugin_bytes([], masters=("DynDOLOD.esm",)))
        vis["m.esp"] = {"path": p_m, "mod": "A"}
        self.assertNotEqual(cp.fingerprint(["M.esp"], vis, exclusions=("DynDOLOD.esm",)), cp.fingerprint(["M.esp", "DynDOLOD.esm"], vis, exclusions=("DynDOLOD.esm",)))
        # Parallel scan_order & lv.analyse deterministic parity (>8 plugins)
        many = [f"P{i:02d}.esp" for i in range(10)]
        mvis = {n.casefold(): {"path": put(mods / "A" / n, plugin_bytes([])), "name": n, "mod": "A"} for n in many}
        self.assertEqual((len(many), []), (len(cp.scan_order(many, mvis)), lv.analyse(many, mvis)["errors"]))

        # 2. priority_order Kahn/heapq tie-break & cycle parity + modops_lod BASE_PLUGINS reuse
        self.assertEqual(["B", "A", "C"], conf.priority_order(["A", "B", "C"], [{"name": "A", "after": ["B"]}])[0])
        with self.assertRaises(ValueError):
            conf.priority_order(["A", "B"], [{"name": "A", "after": ["B"]}, {"name": "B", "after": ["A"]}])
        self.assertIs(lod.BASE_PLUGINS, vfs.BASE_PLUGINS)

        # 3. budget_compaction_projection builds reference index once across multiple candidates
        self.ctx.compact = True
        ents = [self.entry("M1", plugins=["M1.esp"]), self.entry("M2", plugins=["M2.esp"])]
        with mock.patch.object(cmp, "all_dependents", return_value={}), \
                mock.patch.object(modops, "requires_install", return_value=False), \
                mock.patch.object(cmp, "build_reference_index", return_value={"ok": True}) as bri, \
                mock.patch.object(cmp, "preview_one", return_value=(True, "PROVEN_COMPACTABLE")):
            self.assertEqual(2, len(cmp.budget_compaction_projection(self.ctx, ents)))
        self.assertEqual(1, bri.call_count)

        # 4. capacity() avoids duplicate scan_formids
        put(self.ctx.profile_dir / "plugins.txt", "*A.esp\n")
        with mock.patch.object(st, "scan_formids", wraps=st.scan_formids) as sf:
            st.capacity(self.ctx)
        self.assertEqual(1, sf.call_count)

        # 5. fastpath.install_digests fast Grass Cache path + in-place .cgid tamper detection
        gc = mods / "Grass Cache"
        put(gc / ".modops-grass.json", '{"ok":true}')
        cg_a = put(gc / "Grass/a.cgid", b"1")
        put(self.ctx.profile_dir / "modlist.txt", "+Grass Cache\n")
        d1 = fp.install_digests(self.ctx)["install/grass cache"]
        cg_a.write_bytes(b"1234")
        d1b = fp.install_digests(self.ctx)["install/grass cache"]
        put(gc / "Grass/b.cgid", b"2")
        self.assertTrue(d1 != d1b and d1b != fp.install_digests(self.ctx)["install/grass cache"])

        # 6. OAR cross-mod equal-priority ties: cascade preserves order (no inversion) + player-vs-player tie
        hkx = "meshes/actors/character/animations/openanimationreplacer/x/s1"
        c_txt = json.dumps({"priority": 100, "conditions": [{"condition": "IsSneaking"}]})
        trees = [("LowMod", [(f"{hkx}/config.json", put(mods / "LowMod" / hkx / "config.json", c_txt)), (f"{hkx}/a.hkx", put(mods / "LowMod" / hkx / "a.hkx", b"1"))]),
                 ("HighMod", [(f"{hkx.replace('s1', 's2')}/config.json", put(mods / "HighMod" / hkx.replace("s1", "s2") / "config.json", c_txt)),
                              (f"{hkx.replace('s1', 's2')}/a.hkx", put(mods / "HighMod" / hkx.replace("s1", "s2") / "a.hkx", b"2"))])]
        res0 = oar.apply(self.ctx, trees)
        self.assertEqual((1, 0), (len(res0["ties"]), res0["changed"]))
        res1 = oar.apply(self.ctx, trees, resolve_ties=True)
        self.assertEqual((1, 1, 99), (len(res1["ties"]), res1["changed"], json.loads((mods / oar.MOD_NAME / hkx / "user.json").read_text("utf-8"))["priority"]))
        r_inv = [{"folder": f"f{i}", "owner": f"O{i}", "player": False, "open": False, "priority": p, "files": {"a.hkx"}} for i, p in enumerate((99, 100, 100))]
        r_pp = [{"folder": f"p{i}", "owner": f"O{i}", "player": True, "open": False, "priority": 100, "files": {"a.hkx"}} for i in range(2)]
        self.assertEqual(({"f0": 98, "f1": 99}, {"p1": 101}), (oar.equal_priority_ties(r_inv)[1], oar.equal_priority_ties(r_pp)[1]))

        # 7. compat_patches batches _batch_mod_files across candidate modids
        rep = {"counts": {}, "candidates": [{"nexus_modid": 11, "status": "NEEDS_FILE", "patch_plugins": ["P1.esp"]},
                                            {"nexus_modid": 22, "status": "NEEDS_FILE", "patch_plugins": ["P2.esp"]}]}
        with mock.patch.object(src, "_batch_mod_files", return_value={11: [], 22: []}) as bmf:
            cpp.resolve_files(rep, contents=lambda m, f: [])
        self.assertEqual((1, [11, 22]), (bmf.call_count, bmf.call_args.args[0]))

    def test_mcm_bsa_cache_key_problems_smoothcam_hotkeys_and_readback_audit(self):
        mods = self._mods(mcm.MOD_NAME, "BsaMod", "Keys", "SCMod", "SCPreset")
        # 1. undecided_menus BSA .pex cache hit + invalidation on mtime/size change
        bp = put(mods / "BsaMod/Demo.bsa", bsa_file({"scripts/demo_mcm.pex": b"SKI_ConfigBase OnPageReset"}))
        mcm._BSA_PEX_MEMO.clear()
        with mock.patch.object(tr, "_bsa_resources", wraps=tr._bsa_resources) as spy:
            self.assertEqual(["BsaMod: demo_mcm.pex"], mcm.undecided_menus(self.ctx))
            self.assertEqual(["BsaMod: demo_mcm.pex"], mcm.undecided_menus(self.ctx))
            mcm._BSA_PEX_MEMO.clear()  # disk marshal cache still hits!
            self.assertEqual(["BsaMod: demo_mcm.pex"], mcm.undecided_menus(self.ctx))
            self.assertEqual(1, spy.call_count)
            put(bp, bsa_file({"scripts/demo_mcm.pex": b"MCM_ConfigBase OnPageReset"}))
            os.utime(bp, (bp.stat().st_atime + 10, bp.stat().st_mtime + 10))
            self.assertEqual([], mcm.undecided_menus(self.ctx))
            self.assertEqual(2, spy.call_count)

        # 2. All 24 live undecided_menus IDs/scripts resolve to empty
        for pid in ("Morning Fogs SSE", "DynDOLOD", "HitWhereYouAim", "DismemberingFramework",
                    "StealthKillDetectionFix", "DragonsUseThuum", "PerfectlyValidWards", "FireBurns"):
            put(mods / "Keys/MCM/Config" / pid / "settings.ini", "[Main]\na=1\n")
        for scr in ("sr_mcm_scr.pex", "clwmcm01script.pex", "_lull_mcmconfig.pex", "ssmainquestsettingsmcmscript.pex",
                    "dfmainquestsettingsmcmscript.pex", "cste_mcmlayoutscript.pex", "kssc_mcmlayoutscript.pex",
                    "_ShadowOfSkyrimMCM.pex", "hm_mcm.pex", "aaaQLMCMScript.pex", "Helios_MCM.pex", "revmcmscript.pex",
                    "crbmcmscript.pex", "condiexp_MCM.pex", "JB1ChattyMCMScript.pex", "JB1EOOMCMScript.pex"):
            put(mods / "Keys/Scripts" / scr, b"SKI_ConfigBase OnPageReset")
        self.assertEqual([], mcm.undecided_menus(self.ctx))

        # 3. key_problems -1/0 unbound tombstone & n_max_buttons/count/num filter + 4 live hotkey overlays + Wheeler mirror
        put(mods / "Keys/MCM/Config/SkyUI_SE/settings.ini", "[Controls]\niFavoriteGroupUseHotkey1=59\niFavoriteGroupUseHotkey2=61\n")
        put(mods / mcm.MOD_NAME / "MCM/Settings/SkyUI_SE.ini", "[Controls]\niFavoriteGroupUseHotkey1=-1\niFavoriteGroupUseHotkey2=0\n")
        put(mods / "Keys/SKSE/Plugins/skyprompt/settings.json", '{"n_max_buttons": 4, "button_count": 3, "num_keys": 2}')
        put(mods / "Keys/SKSE/Plugins/DetailedMiniMap.ini", "[Map]\nToggleKey=49\nLocalMapKey=38\nBeamKey=48\n")
        put(self.mo2 / "overwrite/SKSE/Plugins/DetailedMiniMap_User.ini", "[Map]\nToggleKey=49\nLocalMapKey=38\nBeamKey=48\n")
        put(mods / "Keys/SKSE/Plugins/DragonAspectFlight.ini", "[Hotkeys]\nActivationCode=0x30\nAscendCode=57\nDescendCode=42\n")
        put(mods / "Keys/SKSE/Plugins/UnsearchedCorpsesIndicator.ini", "iToggleKey = 38\niToggleModifier = 0\n")
        put(mods / "Keys/SKSE/Plugins/FightWithMe.ini", "[BattlePlan]\niKey = 71\niOverheadKey = 76\niGamepadKey = 2\niOverheadGamepadKey = 128\n")
        put(self.mo2 / "overwrite/SKSE/Plugins/wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 34\ntoggleEditHints = 35\n")
        # 4. SmoothCam preset auto-seed + vanilla overwrite cleanup vs customized overwrite preservation + Wheeler Run 2+ mirror + JSON float
        put(mods / "Keys/SKSE/Plugins/float_ok.json", '{"buttonScale": 2.5}')
        preset_d = {"alwaysOffsetStealthMeter": True, "hideNonCombatCrosshair": True, "hideCrosshairMeleeCombat": True,
                    "disableDeltaTime": True, "shoulderSwapKey": -1}
        vanilla_d = mcm.read_json(mcm.RUNTIME_PRESETS_FILE)["smoothcam"]["vanilla_defaults"]
        put(mods / "SCMod/SKSE/Plugins/SmoothCam.dll", b"dll")
        put(mods / "SCPreset/SKSE/Plugins/SmoothCamPreset3.json", json.dumps(preset_d))
        ow_sc = put(self.mo2 / "overwrite/SKSE/Plugins/SmoothCam.json", json.dumps(vanilla_d))
        put(self.ctx.profile_dir / "Skyrim.ini", "[VATS]\nbVATSDisable=0\n")
        put(self.ctx.profile_dir / "SkyrimPrefs.ini", "[Interface]\nbGeneralSubtitles=1\nbDialogueSubtitles=1\n")

        with contextlib.redirect_stdout(io.StringIO()):
            rep = mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        self.assertEqual(("APPLIED", True, False, preset_d), (
            rep["smoothcam"]["status"], rep["smoothcam"]["overwrite_cleared"], ow_sc.exists(),
            json.loads((mods / mcm.MOD_NAME / "SKSE/Plugins/SmoothCam.json").read_text("utf-8"))))
        wh_m = mods / mcm.MOD_NAME / "SKSE/Plugins/wheeler/Controls.ini"
        self.assertTrue(wh_m.is_file())
        self.assertEqual([], mcm.key_problems(self.ctx))
        # Wheeler Run 2+ mirror updates without failing read-only verify; customized SmoothCam offset preserves ow_sc & reports ow_sc path
        put(self.mo2 / "overwrite/SKSE/Plugins/wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 35\ntoggleEditHints = 22\n# edited\n")
        self.assertEqual("PASS", mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)["status"])
        custom_d = {**vanilla_d, "standing": {**vanilla_d["standing"], "sideOffset": 33.0}}
        put(ow_sc, json.dumps(custom_d))
        with contextlib.redirect_stdout(io.StringIO()):
            rep2 = mcm.apply_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        self.assertEqual((False, str(ow_sc), True, custom_d), (
            rep2["smoothcam"]["overwrite_cleared"], rep2["smoothcam"]["path"], "# edited" in wh_m.read_text("utf-8"), modops.load_json(ow_sc)))

        # 5. verify_runtime_settings & go_readback preserve undecided_menus and key_problems
        put(mods / "Keys/MCM/Config/StillUndecided/settings.ini", "[A]\nx=1\n")
        ver = mcm.verify_runtime_settings(self.ctx, cpu_cores=8, ram_gb=32)
        self.assertEqual(("PASS", ["Keys: StillUndecided"], []), (ver["status"], ver["undecided_menus"], ver["key_problems"]))
        with mock.patch.object(st, "readback", return_value={"status": "PASS", "differences": []}), contextlib.redirect_stdout(io.StringIO()):
            modops.go_readback(self.ctx)
        saved = json.loads((self.ctx.profile_dir / mcm.AUDIT_FILE).read_text("utf-8"))
        self.assertEqual((["Keys: StillUndecided"], []), (saved["undecided_menus"], saved["key_problems"]))
        with mock.patch.object(st, "readback", return_value={"status": "PASS", "differences": []}), \
                mock.patch.object(mcm, "verify_runtime_settings", side_effect=RuntimeError("boom")), contextlib.redirect_stdout(io.StringIO()):
            modops.go_readback(self.ctx)
        saved2 = json.loads((self.ctx.profile_dir / mcm.AUDIT_FILE).read_text("utf-8"))
        self.assertEqual((["Keys: StillUndecided"], []), (saved2["undecided_menus"], saved2["key_problems"]))
