import datetime as dt, json, os, time, unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops, put, quiet
from _helpers import bsa_file, group, plugin_bytes, record, sub
import modops_compact as cmp, modops_compat_patches as cpp, modops_conflict_patch as cp, modops_conflicts as conf
import modops_fastpath as fp, modops_leveled as lv, modops_lod as lod, modops_mcm as mcm, modops_oar as oar
import modops_pandora as pan, modops_requirements as req, modops_rules as rules, modops_shared as sh
import modops_sources as src, modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs

lj, jd, jl, ME = modops.load_json, json.dumps, json.loads, modops.ModopsError


class V1111cTrackBRegressions(FakeMO2, unittest.TestCase):
    def _mods(self, *names):
        put(self.ctx.profile_dir / "modlist.txt", "".join(f"+{n}\n" for n in names))
        return self.mo2 / "mods"

    def test_requirements_batch25_split_budget_cache_and_batched_candidates(self):
        ad, mp, eq, ok, c, E = src.NexusGithubAdapter(), mock.patch.object, self.assertEqual, self.assertTrue, self.ctx, self.entry
        au = lambda **k: req.audit(c, adapter=ad, **k)
        empty_r0 = jl('{"r0":{"modRequirements":{"nexusRequirements":{"nodes":[]},"dlcRequirements":[]}}}')
        eq(25, ad.requirements_batch_size)
        self.catalog([E("Good", kind="nexus", modid=101, fileid=1, version="1.0"), E("Bad", kind="nexus", modid=102, fileid=2, version="1.0")])
        self._mods()
        calls = []

        def fake_gql(query, _vars):
            calls.append(query)
            if '"102"' in query: raise ME("Nexus GraphQL batch item error")
            return empty_r0

        with mp(modops, "nexus_query", side_effect=fake_gql): _, r = au(persist=True)
        rc = c.profile_dir / "modops-requirements-cache.json"
        cd = lj(rc)
        ok(len(calls) >= 3 and r["metadata_failures"] >= 2 and req._cache_key(101) in cd["items"])
        eq(2, cd["cursor"])
        resp_srv = mock.MagicMock(headers={}, __enter__=lambda s: s, __exit__=lambda *_: False, read=lambda n: b'{"data":null,"errors":[{"message":"Rate limit"}]}')
        with mp(modops.urllib.request, "urlopen", return_value=resp_srv), mp(modops, "_nexus_next_call", 0.0), \
                self.assertRaises(ME) as cm_srv: ad.requirements_batch([101])
        ok(not isinstance(cm_srv.exception, src.RequirementsSchemaError))

        scalls = []
        def schema_err(q, _):
            scalls.append(q)
            raise ME("Nexus GraphQL metadata error; never downloading from website")
        with mp(modops, "nexus_query", side_effect=schema_err):
            rc.unlink()
            au(persist=False)
        eq(1, len(scalls))

        ts = "2026-12-28T00:00:00+00:00"
        put(rc, jd({"schema": req.CACHE_SCHEMA, "items": {'[101, 1, "1.0"]': {"checked_utc": ts, "data": {"requirements": []}}}}))
        now = dt.datetime(2026, 12, 28, 0, 5, tzinfo=dt.timezone.utc)
        with mp(modops, "_nexus_next_call", time.monotonic() + 10.0), mp(modops, "nexus_query", return_value=empty_r0) as mq:
            au(now=now, full=False, persist=False)
            eq(0, mq.call_count)
            au(now=now, full=True, persist=False)
            eq(1, mq.call_count)

        self.catalog([E("Child", kind="nexus", modid=201, fileid=10, version="1.0")])
        put(rc, jd({"schema": req.CACHE_SCHEMA, "items": {"[201]": {"checked_utc": ts, "data": {
            "requirements": [{"modId": 301, "modName": "Lib", "url": "https://www.nexusmods.com/skyrimspecialedition/mods/301"}]}}}}))
        meta_row = jl(
            '{"files":[{"fileId":900,"name":"Lib 1.0","version":"1.0","category":"MAIN","date":1,"size":100}],'
            '"name":"Lib","author":"A","version":"1.0","updated":"2026-01-01","adult":false,'
            '"description":"","requirements":[],"contents":null,"metadata_complete":true}')
        with mp(ad, "metadata_batch", return_value={301: meta_row}) as mb, \
                mp(ad, "file_contents", return_value=[{"filePath": "SKSE/Plugins/Lib.dll"}]) as fc, \
                mp(src.add, "nexus_metadata", side_effect=AssertionError("must not call unbatched")):
            au(now=now, persist=False)
        eq((1, 1), (mb.call_count, fc.call_count))

    def test_damaged_stat_cache_pandora_skip_tool_rules_and_pgpatcher(self):
        eq, ok, mp, c = self.assertEqual, self.assertTrue, mock.patch.object, self.ctx
        out = self.mo2 / "mods/LODOut"
        f, files = put(out / "meshes/a.nif", b"hello"), {"meshes/a.nif": sh.sha256_bytes(b"hello")}
        dm = lambda: rules.damaged(out, files, ctx=c)
        os.utime(f, (1700000000, 1700000000))
        eq("", dm())
        with mp(sh, "hash_file", side_effect=AssertionError("should use stat cache")): eq("", dm())
        f.write_bytes(b"tampered!")
        ok("changed" in dm())
        f.write_bytes(b"HELLO")
        os.utime(f, (1700000100, 1700000100))
        ok("changed" in dm())

        mods = self._mods("AnimMod")
        for rel, data in (("idle.hkx", b"ok"), ("OpenAnimationReplacer/x/a.hkx", b"skip1"), ("DynamicAnimationReplacer/y/b.hkx", b"skip2")):
            put(mods / "AnimMod/meshes/actors/character/animations" / rel, data)
        store = self.base / "store"
        pan.keep_originals(mods, ["AnimMod"], store)
        eq(["AnimMod/meshes/actors/character/animations/idle.hkx"], sorted(p.relative_to(store).as_posix() for p in store.rglob("*") if p.is_file()))

        trules = lj(ROOT / "config/tool-rules.json")["tools"]
        ok(all("PGPatcher Output*" not in trules[k].get("ignore", []) for k in ("texgen", "dyndolod", "xlodgen")))
        mods = self._mods("PGPatcher Output")
        put(c.profile_dir / "plugins.txt", "*PGPatcher.esp\n")
        pg_esp, pg_dds = mods / "PGPatcher Output/PGPatcher.esp", mods / "PGPatcher Output/textures/pbr/landscape/rock.dds"
        put(pg_esp, plugin_bytes([group("TXST", [record("TXST", 0x801, [sub("EDID", b"A\0")])])]))
        put(pg_dds, b"d1")
        fp1 = (rules.inputs(c, "dyndolod"), rules.inputs(c, "texgen"))
        put(pg_esp, plugin_bytes([group("TXST", [record("TXST", 0x801, [sub("EDID", b"BB\0")])])]))
        put(pg_dds, b"d2-updated")
        fp2 = (rules.inputs(c, "dyndolod"), rules.inputs(c, "texgen"))
        ok(fp1[0] != fp2[0] and fp1[1] != fp2[1])

        exe = put(mods / "PGPatcher/PGPatcher.exe", b"mz")
        cfg_p = exe.parent / "cfg/settings.json"
        modops.carry_pgpatcher_settings(c, exe)
        seeded = lj(cfg_p)
        ok("RACE" in seeded["processing"]["allowedmodelrecordtypes"] and seeded["output"]["dir"].endswith("PGPatcher Output"))
        put(cfg_p, '{"output":{"dir":"Z:/old"}}')
        modops.carry_pgpatcher_settings(c, exe)
        eq(str(mods / "PGPatcher Output"), lj(cfg_p)["output"]["dir"])
        done, lp = mods / "PGPatcher Output/PGPatcher.esp", exe.parent / "log/PGPatcher.log"
        proc = mock.Mock(pid=999, returncode=0, poll=mock.Mock(return_value=None))
        spawn = lambda *a, **k: (put(lp, "Finished patching cleanly\n"), put(done, b"esp"), proc)[2]
        with mock.patch("subprocess.Popen", side_effect=spawn), mp(modops, "terminate_tree") as kill, \
                mock.patch("time.sleep"), mock.patch("time.monotonic", side_effect=[0, 1, 2, 3]):
            modops.run_mo2_generator(c, exe, [], "PGPatcher", done_file=done)
        eq(1, kill.call_count)
        put(lp, "hdr1\nFinished patching cleanly\n")
        pre = {lp: modops._log_snap(lp)}
        put(lp, "hdr2\nFinished patching cleanly\n")
        os.utime(lp, (time.time() + 2, time.time() + 2))
        sig = lambda: modops._done_file_sig(done, (lp,), time.time() - 5, pre)[1:]
        eq((True, True), sig())
        with mp(Path, "open", side_effect=PermissionError("locked")): eq((False, False), sig())

    def test_conflict_patch_and_5000mod_hotspots(self):
        mods, eq, ok, mp, c = self._mods("A", "LOD"), self.assertEqual, self.assertTrue, mock.patch.object, self.ctx
        P = lambda r, d: put(mods / r, d)
        vis = {"a.esp": {"path": P("A/A.esp", plugin_bytes([])), "mod": "A"},
               "dyndolod.esm": {"path": P("LOD/DynDOLOD.esm", plugin_bytes([])), "mod": "LOD"}}
        fg = lambda ps: cp.fingerprint(ps, vis, exclusions=("DynDOLOD.esm",))
        eq(fg(["A.esp"]), fg(["A.esp", "DynDOLOD.esm"]))
        vis["m.esp"] = {"path": P("A/M.esp", plugin_bytes([], masters=("DynDOLOD.esm",))), "mod": "A"}
        ok(fg(["M.esp"]) != fg(["M.esp", "DynDOLOD.esm"]))
        many = [f"P{i:02d}.esp" for i in range(10)]
        mvis = {n.casefold(): {"path": P(f"A/{n}", plugin_bytes([])), "name": n, "mod": "A"} for n in many}
        eq((len(many), []), (len(cp.scan_order(many, mvis)), lv.analyse(many, mvis)["errors"]))

        eq(["B", "A", "C"], conf.priority_order(["A", "B", "C"], [{"name": "A", "after": ["B"]}])[0])
        with self.assertRaises(ValueError): conf.priority_order(["A", "B"], jl('[{"name":"A","after":["B"]},{"name":"B","after":["A"]}]'))
        ok(lod.BASE_PLUGINS is vfs.BASE_PLUGINS)

        c.compact = True
        ents = [self.entry(n, plugins=[f"{n}.esp"]) for n in ("M1", "M2")]
        with mp(cmp, "all_dependents", return_value={}), mp(modops, "requires_install", return_value=False), \
                mp(cmp, "build_reference_index", return_value={"ok": True}) as bri, mp(cmp, "preview_one", return_value=(True, "PROVEN_COMPACTABLE")):
            eq((2, 1), (len(cmp.budget_compaction_projection(c, ents)), bri.call_count))

        put(c.profile_dir / "plugins.txt", "*A.esp\n")
        with mp(st, "scan_formids", wraps=st.scan_formids) as sf: st.capacity(c)
        eq(1, sf.call_count)

        P("Grass Cache/.modops-grass.json", '{"ok":true}')
        cg_a = P("Grass Cache/Grass/a.cgid", b"1")
        put(c.profile_dir / "modlist.txt", "+Grass Cache\n")
        ig = lambda: fp.install_digests(c)["install/grass cache"]
        d1 = ig()
        cg_a.write_bytes(b"1234")
        d1b = ig()
        P("Grass Cache/Grass/b.cgid", b"2")
        ok(d1 != d1b and d1b != ig())

        hkx = "meshes/actors/character/animations/openanimationreplacer/x/s1"
        c_txt = '{"priority":100,"conditions":[{"condition":"IsSneaking"}]}'
        trees = [(nm, [(f"{p}/config.json", P(f"{nm}/{p}/config.json", c_txt)), (f"{p}/a.hkx", P(f"{nm}/{p}/a.hkx", b"1"))])
                 for nm, p in (("LowMod", hkx), ("HighMod", hkx.replace("s1", "s2")))]
        res0, res1 = oar.apply(c, trees), oar.apply(c, trees, resolve_ties=True)
        eq((1, 0, 1, 1, 99), (len(res0["ties"]), res0["changed"], len(res1["ties"]), res1["changed"], lj(mods / oar.MOD_NAME / hkx / "user.json")["priority"]))
        row = lambda f, o, p, op, pr, k: {"folder": f, "owner": o, "player": p, "open": op, "priority": pr, "files": {k}}
        r_inv = [row(f"f{i}", f"O{i}", False, False, p, "a.hkx") for i, p in enumerate((99, 100, 100))]
        r_pp = [row(f"p{i}", f"O{i}", True, False, 100, "a.hkx") for i in range(2)]
        r_fb = [row("a", "A", True, False, oar.FALLBACK, "a.hkx"), row("b", "B", False, True, oar.FALLBACK, "a.hkx")]
        r_fb4 = [row(f, f.upper(), p, op, oar.FALLBACK + d, k) for f, p, op, d, k in jl(
            '[["x",false,false,10,"k.hkx"],["y",false,false,10,"k.hkx"],["a",true,false,-1,"i.hkx"],["b",false,true,-1,"i.hkx"]]')]
        eq(({"f0": 98, "f1": 99}, {"p1": 101}, {"b": oar.FALLBACK + 1}, {"a": oar.FALLBACK - 2, "x": oar.FALLBACK + 9}),
           tuple(oar.equal_priority_ties(r)[1] for r in (r_inv, r_pp, r_fb, r_fb4)))

        rep = jl('{"counts":{},"candidates":[{"nexus_modid":11,"status":"NEEDS_FILE","patch_plugins":["P1.esp"]},'
                 '{"nexus_modid":22,"status":"NEEDS_FILE","patch_plugins":["P2.esp"]}]}')
        with mp(src, "_batch_mod_files", return_value={11: [], 22: []}) as bmf: cpp.resolve_files(rep, contents=lambda m, f: [])
        eq((1, [11, 22]), (bmf.call_count, bmf.call_args.args[0]))

    def test_mcm_bsa_cache_key_problems_smoothcam_hotkeys_and_readback_audit(self):
        c, mods, eq, mp = self.ctx, self._mods(mcm.MOD_NAME, "BsaMod", "Keys", "SCMod", "SCPreset"), self.assertEqual, mock.patch.object
        P, um = lambda r, d: put(mods / r, d), lambda: mcm.undecided_menus(c)
        bp = P("BsaMod/Demo.bsa", bsa_file({"scripts/demo_mcm.pex": b"SKI_ConfigBase OnPageReset"}))
        mcm._BSA_PEX_MEMO.clear()
        with mp(tr, "_bsa_resources", wraps=tr._bsa_resources) as spy:
            eq((["BsaMod: demo_mcm.pex"], ["BsaMod: demo_mcm.pex"]), (um(), um()))
            mcm._BSA_PEX_MEMO.clear()
            eq((["BsaMod: demo_mcm.pex"], 1), (um(), spy.call_count))
            put(bp, bsa_file({"scripts/demo_mcm.pex": b"MCM_ConfigBase OnPageReset"}))
            os.utime(bp, (bp.stat().st_atime + 10, bp.stat().st_mtime + 10))
            eq(([], 2), (um(), spy.call_count))

        for pid in ("Morning Fogs SSE", "DynDOLOD", "HitWhereYouAim", "DismemberingFramework",
                    "StealthKillDetectionFix", "DragonsUseThuum", "PerfectlyValidWards", "FireBurns"):
            P(f"Keys/MCM/Config/{pid}/settings.ini", "[Main]\na=1\n")
        for scr in ("sr_mcm_scr clwmcm01script _lull_mcmconfig ssmainquestsettingsmcmscript dfmainquestsettingsmcmscript cste_mcmlayoutscript "
                    "kssc_mcmlayoutscript _ShadowOfSkyrimMCM hm_mcm aaaQLMCMScript Helios_MCM revmcmscript crbmcmscript condiexp_MCM "
                    "JB1ChattyMCMScript JB1EOOMCMScript").split():
            P(f"Keys/Scripts/{scr}.pex", b"SKI_ConfigBase OnPageReset")
        eq([], um())

        for rel, body in jl(
            '[["Keys/MCM/Config/SkyUI_SE/settings.ini","[Controls]\\niFavoriteGroupUseHotkey1=59\\niFavoriteGroupUseHotkey2=61\\n"],'
            '["Keys/SKSE/Plugins/skyprompt/settings.json","{\\"n_max_buttons\\": 4, \\"button_count\\": 3, \\"num_keys\\": 2}"],'
            '["Keys/SKSE/Plugins/DetailedMiniMap.ini","[Map]\\nToggleKey=49\\nLocalMapKey=38\\nBeamKey=48\\n"],'
            '["Keys/SKSE/Plugins/DragonAspectFlight.ini","[Hotkeys]\\nActivationCode=0x30\\nAscendCode=57\\nDescendCode=42\\n"],'
            '["Keys/SKSE/Plugins/UnsearchedCorpsesIndicator.ini","iToggleKey = 38\\niToggleModifier = 0\\n"],'
            '["Keys/SKSE/Plugins/FightWithMe.ini","[BattlePlan]\\niKey = 71\\niOverheadKey = 76\\niGamepadKey = 2\\niOverheadGamepadKey = 128\\n"],'
            '["Keys/SKSE/Plugins/float_ok.json","{\\"buttonScale\\": 2.5}"]]'): P(rel, body)
        P(f"{mcm.MOD_NAME}/MCM/Settings/SkyUI_SE.ini", "[Controls]\niFavoriteGroupUseHotkey1=-1\niFavoriteGroupUseHotkey2=0\n")
        ow = self.mo2 / "overwrite/SKSE/Plugins"
        put(ow / "DetailedMiniMap_User.ini", "[Map]\nToggleKey=49\nLocalMapKey=38\nBeamKey=48\n")
        put(ow / "wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 34\ntoggleEditHints = 35\n")
        preset_s = (
            '{"alwaysOffsetStealthMeter":true,"hideNonCombatCrosshair":true,'
            '"hideCrosshairMeleeCombat":true,"disableDeltaTime":true,"shoulderSwapKey":-1}')
        preset_d, vanilla_d = jl(preset_s), mcm.read_json(mcm.RUNTIME_PRESETS_FILE)["smoothcam"]["vanilla_defaults"]
        P("SCMod/SKSE/Plugins/SmoothCam.dll", b"dll")
        P("SCPreset/SKSE/Plugins/SmoothCamPreset3.json", preset_s)
        ow_sc = put(ow / "SmoothCam.json", jd(vanilla_d))
        put(c.profile_dir / "Skyrim.ini", "[VATS]\nbVATSDisable=0\n")
        put(c.profile_dir / "SkyrimPrefs.ini", "[Interface]\nbGeneralSubtitles=1\nbDialogueSubtitles=1\n")

        kw = dict(cpu_cores=8, ram_gb=32)
        rep = quiet(mcm.apply_runtime_settings, c, **kw)
        wh_m = mods / mcm.MOD_NAME / "SKSE/Plugins/wheeler/Controls.ini"
        eq(("APPLIED", True, False, preset_d, True, []), (
            rep["smoothcam"]["status"], rep["smoothcam"]["overwrite_cleared"], ow_sc.exists(),
            lj(mods / mcm.MOD_NAME / "SKSE/Plugins/SmoothCam.json"), wh_m.is_file(), mcm.key_problems(c)))
        put(ow / "wheeler/Controls.ini", "[InputBindings.MKB]\ntoggleWheel = 35\ntoggleEditHints = 22\n# edited\n")
        eq("PASS", mcm.verify_runtime_settings(c, **kw)["status"])
        custom_d = {**vanilla_d, "standing": {**vanilla_d["standing"], "sideOffset": 33.0}}
        put(ow_sc, jd(custom_d))
        rep2 = quiet(mcm.apply_runtime_settings, c, **kw)
        eq((False, str(ow_sc), True, custom_d), (
            rep2["smoothcam"]["overwrite_cleared"], rep2["smoothcam"]["path"], "# edited" in wh_m.read_text("utf-8"), lj(ow_sc)))

        P("Keys/MCM/Config/StillUndecided/settings.ini", "[A]\nx=1\n")
        ver = mcm.verify_runtime_settings(c, **kw)
        eq(("PASS", ["Keys: StillUndecided"], []), (ver["status"], ver["undecided_menus"], ver["key_problems"]))
        aud = lambda: lj(c.profile_dir / mcm.AUDIT_FILE)
        with mp(st, "readback", return_value={"status": "PASS", "differences": []}):
            quiet(modops.go_readback, c)
            s1 = aud()
            with mp(mcm, "verify_runtime_settings", side_effect=RuntimeError("boom")): quiet(modops.go_readback, c)
            s2 = aud()
        eq((["Keys: StillUndecided"], [], ["Keys: StillUndecided"], []), (s1["undecided_menus"], s1["key_problems"], s2["undecided_menus"], s2["key_problems"]))
