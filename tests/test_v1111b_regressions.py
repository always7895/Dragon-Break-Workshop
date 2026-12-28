import errno, hashlib, json, os, re, stat, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, ROOT, modops, put
from _helpers import bsa_file
import modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw, modops_nexus_api as nxapi
import modops_owner_click as oc, modops_size as size, modops_sources as src, modops_stability as st, modops_systemone as s1
import test_smoke_tune as _tune


class TuneTrpHardwareV1111bTests(unittest.TestCase):
    def _case(self, gpu="NVIDIA GeForce RTX 5090", hz=240, display=None, trp_ini="[FrameGeneration]\nEnabled=false\n",
              trp_user=None, cs_extra=None, trp=True, vrr=True, cs_ver="2-0-6-0", drop_cs=False, extra_hw=None):
        t = _tune.TuneSmoke("test_ngio_ied_oar_and_quickloot_files")
        t.setUp()
        self.addCleanup(t.doCleanups)
        if trp:
            files = {"TheosRenderPipeline.dll": b"x", "TheosRenderPipeline/Lang/zh-TW.ini": "",
                     **({"TheosRenderPipeline.ini": trp_ini} if trp_ini is not None else {}),
                     **({"TheosRenderPipeline.User.ini": trp_user} if trp_user is not None else {})}
            t.add_mod("TRP", files)
        if drop_cs:
            t.cs.unlink()
        else:
            cs_doc = {**({"Version": cs_ver} if cs_ver else {}), **json.loads(t.cs.read_text("utf-8"))}
            for sec, vals in (cs_extra or {}).items(): cs_doc.setdefault(sec, {}).update(vals)
            t.cs.write_text(json.dumps(cs_doc), "utf-8")
        disp = {"display": display} if display is not None else {}
        modops.write_json(t.ctx.profile_dir / "modops-hardware-report.json", {"gpu": {"vram_bytes": 32 << 30}, **disp})
        return t, dict(t.hardware, gpu=gpu, refresh_hz=hz, vrr=vrr, **(extra_hw or {}))

    def test_trp_dlssg_decoupling_user_persistence_and_non_dlssg_disable(self):
        c1 = {"cs": {"Upscaling": {"frameGenerationMode": 0}}}
        p_sub = "mods/TRP/SKSE/Plugins"
        inis = ("TheosRenderPipeline.ini", "TheosRenderPipeline.User.ini")
        t, h = self._case(trp_user="[Overlay]\nLanguage=en\n")
        res = st.tune(t.ctx, dry_run=False, hardware=h, preset=c1)
        u_txt = (t.mo2 / p_sub / inis[1]).read_text("utf-8")
        self.assertEqual((True, 0, True, False), (
            res["frame_generation"], json.loads(t.cs.read_text("utf-8"))["Upscaling"]["frameGenerationMode"],
            "Enabled = true" in (t.mo2 / p_sub / inis[0]).read_text("utf-8"), bool(re.search(r"(?m)^Enabled\s*=", u_txt))))
        t_rat, h_rat = self._case(hz=60, trp_user="[Overlay]\nLanguage=en\n")
        st.tune(t_rat.ctx, dry_run=False, hardware=h_rat, preset=c1)
        self.assertTrue(
            (re.search('(?m)^Enabled\\s*=', (t_rat.mo2 / p_sub / inis[1]).read_text('utf-8')) is None)
            and (st.tune(t_rat.ctx, dry_run=False, hardware=dict(h_rat, refresh_hz=240), preset=c1)['frame_generation'])
        )
        t2, h2 = self._case(trp_user="[FrameGeneration]\nEnabled=false\n[Overlay]\nLanguage=zh-TW\n")
        st.tune(t2.ctx, dry_run=False, hardware=h2, preset=c1)
        self.assertRegex((t2.mo2 / p_sub / inis[1]).read_text("utf-8"), r"(?m)^Enabled\s*=\s*true\b")
        t2u, h2u = self._case(hz=None, trp_user="[FrameGeneration]\nEnabled=true\n")
        st.tune(t2u.ctx, dry_run=False, hardware=h2u, preset=c1)
        self.assertRegex((t2u.mo2 / p_sub / inis[1]).read_text("utf-8"), r"(?m)^Enabled\s*=\s*true\b")
        t3, h3 = self._case(trp_user="[FrameGeneration]\nEnabled=true\n")
        with mock.patch.object(modops, "read_local_settings", return_value={"tune": {"fg": False}}):
            r3 = st.tune(t3.ctx, dry_run=False, hardware=h3)
        t3b, h3b = self._case()
        modops.write_json(t3b.ctx.profile_dir / "modops-c1.json", {"fg": False})
        t3c, h3c = self._case()
        (t3c.ctx.profile_dir / "modops-c1.json").write_text("[]", "utf-8")
        t4, h4 = self._case(gpu="AMD Radeon RX 7900 XTX", trp_ini="[FrameGeneration]\nEnabled=true\n",
                            trp_user="[FrameGeneration]\nEnabled=true\n")
        st.tune(t4.ctx, dry_run=False, hardware=h4)
        self.assertEqual((False, True, False, True, True), (
            r3["frame_generation"], "Enabled = false" in (t3.mo2 / p_sub / inis[1]).read_text("utf-8"),
            st.tune(t3b.ctx, dry_run=True, hardware=h3b)["frame_generation"],
            st.tune(t3c.ctx, dry_run=True, hardware=h3c)["frame_generation"],
            all("Enabled = false" in (t4.mo2 / p_sub / fn).read_text("utf-8") for fn in inis)))

    def test_non_rtx_cs_v1_v2_hdr_dof_fov_trp_stub_vrr_and_hw_helpers(self):
        eq = self.assertEqual
        for gpu in ("NVIDIA GeForce RTX 5090", "AMD Radeon RX 7900 XTX"):
            t1, h1 = self._case(gpu=gpu, trp=False, cs_ver="")
            d = json.loads(t1.cs.read_text("utf-8"))
            d["Upscaling"].pop("presetDLSS", None)
            t1.cs.write_text(json.dumps(d), "utf-8")
            st.tune(t1.ctx, dry_run=False, hardware=h1)
            self.assertNotIn("presetDLSS", json.loads(t1.cs.read_text("utf-8"))["Upscaling"])
        t, h = self._case(
            gpu="AMD Radeon RX 7900 XTX", hz=144, trp=False, vrr=False,
            display={"hdr_active": True, "peak_nits": 800.0, "sdr_white_nits": 240.0},
            cs_extra={"Upscaling": {"upscaleMethod": 3, "presetDLSS": 4}},
        )
        ov_pre = {"ini": {"SkyrimPrefs.ini": {"Imagespace": {"bDoDepthOfField": "1"}}, "Skyrim.ini": {"Display": {"fDefaultWorldFOV": "80"}}}}
        with mock.patch("modops_hardware.read_autohdr", return_value=False):
            res = st.tune(t.ctx, dry_run=False, hardware=dict(h, width=3440, height=1440), preset=ov_pre)
        cs = json.loads(t.cs.read_text("utf-8"))
        eq((2, False, 240, 0), (cs["Upscaling"]["upscaleMethod"], "presetDLSS" in cs["Upscaling"],
                                cs["HDR Display"]["hdrPaperWhite"], cs["Image Based Lighting"]["DisableInInteriors"]))
        self.assertTrue("bDoDepthOfField = 0" in (t.ctx.profile_dir / "SkyrimPrefs.ini").read_text("utf-8")
                        and "fDefaultWorldFOV = 95.0" in (t.ctx.profile_dir / "Skyrim.ini").read_text("utf-8")
                        and any("VRR" in n for n in res["notes"]))
        t_no, h_no = self._case(gpu="AMD Radeon RX 7900 XTX", trp_ini=None, drop_cs=True)
        st.tune(t_no.ctx, dry_run=False, hardware=h_no)
        self.assertFalse((t_no.mo2 / "mods/TRP/SKSE/Plugins/TheosRenderPipeline.ini").exists())
        t_up, h_up = self._case(gpu="AMD Radeon RX 7900 XTX", trp_ini="[Settings]\nUpscaleType=0\n", drop_cs=True)
        st.tune(t_up.ctx, dry_run=False, hardware=h_up)
        self.assertIn("UpscaleType = 3", (t_up.mo2 / "mods/TRP/SKSE/Plugins/TheosRenderPipeline.ini").read_text("utf-8"))
        t_trp, h_trp = self._case(drop_cs=True, extra_hw={"vendor": "NVIDIA"})
        r_trp = st.tune(t_trp.ctx, dry_run=True, hardware=h_trp)
        self.assertTrue(r_trp["frame_generation"] and not any("SettingsUser.json not found" in n for n in r_trp["notes"]))
        with mock.patch("modops_hardware.read_autohdr", return_value=False):
            eq([80, 480, 203], [
                (st.tune(tc.ctx, dry_run=False, hardware=hc), json.loads(tc.cs.read_text("utf-8"))["HDR Display"]["hdrPaperWhite"])[1]
                for sw in (50.0, 600.0, None)
                for tc, hc in [self._case(trp=False, display={"hdr_active": True, "peak_nits": 1000.0, "sdr_white_nits": sw})]])
        amd = [{"vendor_id": 0x1002, "device_id": 0x744C, "vram_bytes": 24 << 30, "description": "AMD RX 7900 XTX", "flags": 0, "luid": (0, 1)}]
        mk_b = lambda hz: mock.Mock(spec=["enum_high_perf_adapters", "supports_tearing", "system_memory_bytes", "query_target_display", "drives"], **{
            "enum_high_perf_adapters.return_value": amd, "supports_tearing.return_value": True, "system_memory_bytes.return_value": 64 << 30,
            "query_target_display.return_value": {"refresh_hz": hz, "width": 2560, "height": 1440, "color_space": 0}, "drives.return_value": []})
        with mock.patch.object(hw, "_reg_read", side_effect=AssertionError("live HKCU leak")):
            eq((120, True, None, None, None), (
                hw.FG_MIN_HZ, hw.dxgi_vrr_fallback(backend=mk_b(75), reg_reader=lambda *a: "VRROptimizeEnable=1;"),
                hw.dxgi_vrr_fallback(backend=mk_b(60), reg_reader=lambda *a: "VRROptimizeEnable=1;"),
                hw.dxgi_vrr_fallback(backend=mk_b(75)), hw.dxgi_vrr_fallback(backend=mk_b(75), reg_reader=lambda *a: "SwapEffectUpgradeEnable=1;")))
        with mock.patch("modops_audio.probe_default_audio_format", side_effect=RuntimeError("com")): eq("UNKNOWN", hw.pc_facts(backend=mk_b(75))["audio"])
        with mock.patch.multiple(hw, probe_dxgi_adapters=lambda: amd, probe_hdr_display=lambda *a: {"width": 3840, "height": 2160, "refresh_hz": 144},
                                 nvapi_vrr=lambda: None, dxgi_vrr_fallback=lambda: True):
            th = st._tune_hardware()
        eq(("amd", 0x744C, 2, "fsr_fg", True), tuple(th[k] for k in ("vendor", "device_id", "upscale_method", "fg_family", "fg_supported")))
        gib = 2**30
        eq(["2K", "4K", "4K", "2K", "2K"], [modops.texture_tier({"vram_bytes": vb, "display_width": w, "display_height": h}, {}) for vb, w, h in (
            (int(9.78 * gib), 2560, 1440), (int(19.9 * gib), 3840, 2160), (20 * gib, 3440, 1440), (20 * gib, 2560, 1440), (20 * gib, -1, True))])
        hc = lambda vb, w: size.hardware_ceiling_check(
            {"gpu": {"vram_bytes": vb}, "display": {"width": w, "height": 1440}, "system": {"ram_bytes": 32 * gib}}, target_mods=1500)
        eq(("4K", "2K", "2K"), (hc(20 * gib, 3440)["texture_tier"], hc(16 * gib, 3440)["texture_tier"], hc(int(9.78 * gib), 2560)["texture_tier"]))
        self.assertEqual(int(23.8 * gib) // 2**20 - 4096, hc(int(23.8 * gib), 3440)["vram_qa_ceiling_mib"])


class Embers4KAndWave6V1111bTests(FakeMO2, unittest.TestCase):
    def test_embers_4k_vs_2k_ranking_updates_and_repick(self):
        eq = self.assertEqual
        names = ("Embers XD 4K", "Embers XD", "Embers XD 2K", "Embers XD 1K Cubemap", "Embers XD 1K")
        ranks = [src._tex_key({"name": n}, "4K")[0] for n in names]
        eq(sorted(ranks, reverse=True), ranks)
        self.assertGreater(src._tex_key({"name": "Embers XD 2K"}, "2K")[0], src._tex_key({"name": "Embers XD"}, "2K")[0])
        f_un = {"fileId": 1001, "name": "Embers XD", "version": "3.1.1", "category": "MAIN", "sizeInBytes": 400_000_000, "date": 2_000_000}
        f_2k = {"fileId": 1002, "name": "Embers XD 2K", "version": "3.1.1", "category": "MAIN", "sizeInBytes": 100_000_000, "date": 2_000_000}
        f_4k = {"fileId": 1003, "name": "Embers XD 4K", "version": "3.1.1", "category": "MAIN", "sizeInBytes": 400_000_000, "date": 1_999_000}
        e_full = {"name": "Embers XD", "modid": 37085, "fileid": 900, "file_name": "Embers XD", "version": "3.0.0"}
        e_2k = {**e_full, "kind": "nexus", "fileid": 1002, "file_name": "Embers XD 2K", "version": "3.1.1"}
        f_no_sz = [dict(f_un), dict(f_2k, sizeInBytes=0)]
        f_nv = [dict(f_un, version=""), f_2k]
        f_old = [dict(f_un, date=100), f_2k]
        f_tier = [dict(f_4k, version="3.2"), dict(f_2k, version="3.2")]
        eq(([1001], [1001], [1003], [], [], [], [], [1002], [1003, 1002]), tuple([f["fileId"] for f in nxapi.newer_files(*a, texture_tier=t)] for a, t in (
            ((e_full, [f_un, f_2k], "3.0.0", 900), "4K"), ((e_2k, [f_un, f_2k], "3.1.1", 1002), "4K"),
            ((e_2k, [f_un, f_2k, f_4k], "3.1.1", 1002), "4K"), ((e_2k, [f_un, f_2k], "3.1.1", 1002), "2K"),
            ((e_2k, f_no_sz, "3.1.1", 1002), "4K"), ((e_2k, f_nv, "3.1.1", 1002), "4K"), ((e_2k, f_old, "3.1.1", 1002), "4K"),
            ((e_full, f_tier, "3.0.0", 900), "2K"), ((e_full, f_tier, "3.0.0", 900), None))))
        self.ctx._texture_tier = "4K"
        ent = self.entry("Embers XD", kind="nexus", modid=37085, fileid=900, file_name="Embers XD", version="3.0.0")
        ent_v = self.entry("Embers V", kind="nexus", modid=37086, fileid=900, file_name="Embers XD", version="3.0.0", variants={"2K": {"fileid": 900}})
        self.catalog([ent, ent_v])
        with mock.patch("modops.tool_engine.tool_registry_status", return_value=[]):
            got = {r["name"]: r["fileid"] for r in modops.detect_updates(self.ctx, [ent, ent_v], nexus_lookup=lambda m: f_tier if m == 37086 else [f_un, f_2k])}
        eq({"Embers XD": 1001, "Embers V": 1002}, got)
        no_plg = lambda pairs: {fid: [] for _, fid in pairs}
        small = [dict(f_un, sizeInBytes=110_000_000), f_2k]
        eq(([1001], [1003], [], []), tuple([r["fileid"] for r in size.repick([e_2k], {37085: fs}, no_plg, t)] for fs, t in (
            ([f_un, f_2k], "4K"), ([dict(f_un, date=3_000_000), f_2k, f_4k], "4K"), (small, "4K"), ([f_un, f_2k], "2K"))))

    def test_wave6_gates_r1_fixes_and_curate_batch_forwarding(self):
        ex = [{"name": n, "enabled": True} for n in (
            "Nordic UI", "TrueHUD", "EasyNPC Output", "BFCO - Attack Behavior Framework", "Charmers of the Reach (COtR)")]
        fg_v = "meshes/actors/character/facegendata/facegeom/skyrim.esm/00013478.nif"
        fg_c = "meshes/actors/character/facegendata/facegeom/myfollower.esp/00000d62.nif"
        sc = lambda n, **k: src.screen_candidate_quality({"name": n, **k}, ex)
        for code, names in (
            ("BLOCKED_MOD", ("Map Marker Framework",)),
            ("OBSOLETE_OR_EXCLUDED", ("Legacy Mod (Superseded)", "Skyrim is Luminous", "EVLaS", "Faster HDT-SMP - Ultra Performance Config")),
            ("FOREIGN_TRANSLATION", ("Ordinator - PT-BR", "SkyUI Tradução", "Lux - Simplified Chinese", "Lux (German)", "Mod - Polish")),
            ("INCOMPATIBLE_BODY", ("Armor BHUNP", "Robes UUNP", "Outfit UBE", "Armor 7Base", "Dress Touched by Dibella")),
            ("INCOMPATIBLE_ANIMATION", ("Moveset ADXPMCO", "Katana MCODXP", "NemesisPCEA Pack", "FNISPCEA Pack")),
            ("UI_CONFLICT", ("SkyHUD Preset",)),
            (None, ("Hands (Supports VR)", "Armor CBBE 3BA and BHUNP", "Katana BFCO and ADXPMCO", "Papyrus Tweaks 4.1.7b", "Fix 1-7b",
                    "Mod (TBD)", "Skyrim Mesh Polish", "Combat Animation Polish", "Mod [br] Fix", "SE version", "Nordic UI SkyHUD Preset",
                    "Font 繁體", "Font zh-TW")),
        ):
            for nm in names: self.assertEqual(code, sc(nm), nm)
        self.assertEqual(
            ("BLOCKED_MOD", "FOREIGN_TRANSLATION", "VR_ONLY", "VR_ONLY", "VR_ONLY", "FONT_FILE", "STANDALONE_FACEGEOM", "UI_CONFLICT",
             "CHEAT_BAT_FILE", "FONT_FILE", "OBSOLETE_OR_EXCLUDED"),
            (sc("QD Inventory SSE", modid=1970), sc("M", file_paths=["interface/translations/f_french.txt"]),
             sc("VR Bow Physics", dlls=False), sc("Hand", nexus_category="VR"),
             sc("Mod", tags=[{"name": "Skyrim VR Required"}]), sc("Font", file_paths=["interface/fontconfig.txt"]),
             sc("Random Lydia Overhaul", file_paths=[fg_v]), sc("HUD", file_paths=["interface/skyhud/skyhud.txt"]),
             sc("Gold Helper", file_paths=["data/gold.bat"]),
             src.screen_candidate_quality({"name": "BHUNP Font", "file_paths": ["interface/fontconfig.txt"]}, ex, allow_foreign_body=True),
             src.screen_candidate_quality({"name": "Skyrim is Luminous"}, ex, texture_tier="1K", has_pbr_stack=False)))
        tr = [{"name": "Translation"}]
        self.assertEqual([None] * 14, [sc(nm, **kw) for nm, kw in (
            ("Japanese Kimono", {"summary": "Armor"}), ("Quest - Traditional Chinese", {"tags": tr}), ("Quest - English Translation", {"tags": tr}),
            ("Mod - English Translation", {"file_name": "Japanese Voice"}),
            ("Multi", {"file_paths": ["interface/translations/m_english.txt", "interface/translations/m_french.txt"]}),
            ("Trunc", {"file_paths": ["interface/translations/f_french.txt"], "file_paths_truncated": True}),
            ("PBR Eyes for (HPH-UBE-COtR)", {"file_name": "LDD - PBR Eyes For (COtR) 4K"}),
            ("CHT Font Traditional Chinese", {"file_paths": ["interface/fontconfig.txt"]}),
            ("My Follower", {"file_paths": [fg_c]}), ("Bijin Warmaidens", {"file_paths": [fg_v]}),
            ("Quest", {"file_paths": ["Q.pex", "h.bat"]}), ("Pack", {"file_paths": ["Q.bsa", "h.bat"]}),
            ("Dev", {"file_paths": ["tools/build.bat"]}), ("Bow", {"tags": [{"name": "VR"}], "summary": "Works on SE, AE, and Skyrim VR"}))])
        self.assertIsNone(src.screen_candidate_quality({"name": "SkyHUD Preset"}, [{"name": "SkyUI", "enabled": True}]))
        ors_need = (".swf", ".bat", ".pex", ".bsa", "fontconfig*", "fonts_*", "skyhud*", "*facegeom/*.nif", "*interface/translations/*.txt")
        self.assertTrue(src._is_vr_only("YASTM", "YASTM VR (FOMOD)", "Also supports VR", "")
                        and src._is_vr_only("Flat Lighting VR Only", "", "", "")
                        and not src._is_vr_only("Mod", "", "Not compatible with Skyrim VR", "")
                        and all(t in src._ORS for t in ors_need))
        cat = self.base / "cat.json"
        modops.write_json(cat, {"schema": "modops.modlist-catalog.v1", "scale": {"size_base": 1000, "size_unit": 500, "size_max": 5000},
                                "entries": [self.entry("EasyNPC", kind="nexus", modid=1, fileid=1, tier=1000)]})
        self.ctx.catalogue, cache = cat, self.base / "curate.cache.json"
        fq = lambda *a: {"mods": {"nodes": [{"modId": 90001, "name": "Sneaky Font Mod", "summary": "UI", "version": "1.0",
                                             "status": "published", "adultContent": False, "modCategory": {"name": "User Interface"}}]}}
        ff = lambda m: [{"fileId": 7001, "name": "Sneaky Font Mod", "version": "1.0", "category": "MAIN", "sizeInBytes": 1024, "description": "d" * 600}]
        fc = lambda m, f: [{"modId": m, "filePath": "interface/fontconfig.txt"}]
        with mock.patch("modops_compat_patches.adds_files", return_value={7001}):
            rep = src.curate_tier_batch(self.ctx, 2000, target_count=1, max_calls=10, query_fn=fq, files_fn=ff,
                                        contents_fn=fc, global_first=False, cache_path=cache, click_output=False)
        saved = json.loads(cache.read_text("utf-8"))["mods"]["90001"]
        self.assertEqual((0, "FONT_FILE", 500), (rep["count"], saved["rejected_reason"], len(saved["file_description"])))


class SmartFomodPickupBootstrapV1111bTests(FakeMO2, unittest.TestCase):
    def test_smart_fomod_systemone_r1_fixes_and_lock_adapt(self):
        eq = self.assertEqual
        mk = lambda *ns, tp="SelectExactlyOne", opt=False: {
            "step": "Main", "group_name": "Opt", "group_type": tp, "optional_group": opt, "candidates": [{"name": n} for n in ns]}
        with mock.patch.object(s1, "ask", side_effect=AssertionError("deterministic")):
            pairs = ((("1K", "2K (Default)", "4K"), "4K"), (("512", "1024", "2048", "4096", "None"), "4096"),
                     (("Vanilla (Default)", "True PBR"), "True PBR"), (("MCO (Recommended)", "BFCO"), "BFCO"),
                     (("BHUNP (Default)", "CBBE 3BA"), "CBBE 3BA"), (("Russian (Default)", "English"), "English"),
                     (("Skyrim 1.5.97 (Default)", "Skyrim 1.7.104"), "Skyrim 1.7.104"),
                     (("1.6.640 (AE)", "1.6.1170+"), "1.6.1170+"), (("GOG", "Steam"), "Steam"),
                     (("Le Mod", "Vanilla"), "Le Mod"), (("ENB - 2K", "No ENB - 2K"), "No ENB - 2K"),
                     (("ENB - 4K", "No ENB - 2K", "No ENB - 4K"), "No ENB - 4K"))
            eq([[w] for _, w in pairs], [s1.decide_fomod_choice({"name": "M"}, mk(*o), "4K", active_mods=("Le Mod",)) for o, _ in pairs])
            eq((None, 0.5, [], ["SKSE"]), (s1._res_val("4x Damage"), s1._res_val("512"),
               s1._active_hits(["RLO - Lighting Patch"], ("Community Shaders - Grass Lighting",)), s1._active_hits(["SKSE"], ("SKSE",))))
            eq([], s1.decide_fomod_choice({"name": "M"}, mk("Random Patch", tp="SelectAtMostOne", opt=True), "4K", active_mods=("SkyUI",)))
            eq(["SkyUI"], s1.decide_fomod_choice({"name": "M"}, mk("SkyUI", tp="SelectAtMostOne", opt=True), "4K", active_mods=("SkyUI",)))
        with mock.patch.object(s1, "ask", return_value=None):
            eq([], s1.decide_fomod_choice({"name": "M"}, mk("None", "SkyUI", tp="SelectAtMostOne", opt=True), "4K", active_mods=("SkyUI",)))
        saved = dict(s1._SPENT)
        try:
            s1._SPENT[0] = 0.0
            s1._spent_add("fits_list", 1e9)
            eq((0.0, True), (s1._spent_of("fomod_option"), s1._spent_total() >= 1e9))
        finally:
            s1._SPENT.clear()
            s1._SPENT.update(saved)

        put(self.mo2 / "mods/Lux/Lux.esp", b"TES4")
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Lux\n", "utf-8")
        self.assertTrue(modops.fomod_file_active(self.ctx, r"Data\Lux.esp") and modops.fomod_file_installed(self.ctx, "data/Lux.esp"))

        with tempfile.TemporaryDirectory() as td:
            src_d = Path(td) / "src"
            tgt = Path(td) / "tgt"
            for o in ("2K", "4K", "2K Blue", "4K Red", "Armor (CBBE) 2K", "Armor (UNP) 4K", "Tex 2048x2048", "Tex 4096x4096"): put(src_d / o / f"{o}.txt", o)
            grp = lambda g, t, os_: f"<group name='{g}' type='{t}'><plugins>" + "".join(
                f"<plugin name='{o}'><files><folder source='{o}'/></files></plugin>" for o in os_) + "</plugins></group>"
            wrap = lambda body: (
                f"<config><installSteps order='Explicit'><installStep name='S'>"
                f"<optionalFileGroups>{body}</optionalFileGroups></installStep></installSteps></config>"
            )
            xml = (grp("Res", "SelectExactlyOne", ("2K", "4K")) + grp("Color", "SelectExactlyOne", ("2K Blue", "4K Red"))
                   + grp("Body", "SelectExactlyOne", ("Armor (CBBE) 2K", "Armor (UNP) 4K"))
                   + grp("Px", "SelectExactlyOne", ("Tex 2048x2048", "Tex 4096x4096")))
            put(src_d / "fomod/ModuleConfig.xml", wrap(xml))
            sha = modops.fomod_candidates_sha256
            locks = {"0:S/Res": {"candidates_sha256": sha(("2K", "4K")), "choice": ["2K"]},
                     "0:S/Color": {"candidates_sha256": sha(("2K Blue", "4K Red")), "choice": ["2K Blue"]},
                     "0:S/Body": {"candidates_sha256": sha(("Armor (CBBE) 2K", "Armor (UNP) 4K")), "choice": ["Armor (CBBE) 2K"]},
                     "0:S/Px": {"candidates_sha256": sha(("Tex 2048x2048", "Tex 4096x4096")), "choice": ["Tex 2048x2048"]}}
            tgt.mkdir()
            eq(["Body / Armor (CBBE) 2K", "Color / 2K Blue", "Px / Tex 4096x4096", "Res / 4K"], modops.assemble_fomod(
                src_d, tgt, {"fomod_locks": {"1:2": locks}}, {"name": "Tex", "modid": 1, "fileid": 2}, texture_tier="4K"))
            src2 = Path(td) / "s2"
            tgt2 = Path(td) / "t2"
            tgt3 = Path(td) / "t3"
            for o in ("1K", "2K", "4K", "SingleOpt"): put(src2 / o / f"{o}.txt", o)
            g2 = grp("Main", "SelectExactlyOne", ("1K", "2K", "4K")) + grp("Opt", "SelectAtMostOne", ("SingleOpt",))
            put(src2 / "fomod/ModuleConfig.xml", wrap(g2))
            tgt2.mkdir()
            tgt3.mkdir()
            eq(["Main / 2K"], modops.assemble_fomod(
                src2, tgt2, {"fomod_choices": {"1:3": ["$TEXTURE_TIER"]}}, {"name": "Tex2", "modid": 1, "fileid": 3}, texture_tier=None))
            seen_opt = []
            calls = []
            def dec(e, p):
                calls.append(p["group_name"])
                if p["group_name"] == "Opt": seen_opt.append(p.get("optional_group"))
                return ["4K"] if p["group_name"] == "Main" else ["SingleOpt"]
            eq(["Main / 4K", "Opt / SingleOpt"], modops._assemble_decided(
                src2, tgt3, {}, {"name": "Cur"}, decide=dec, absent={"Fake.esp"},
                active_file=lambda r: False, installed_file=lambda r: False))
            eq(([True], ["Main", "Opt"]), (seen_opt, calls))
            # R3 HIGH-1/HIGH-2: decide exception memoized as None (no plan crash), curated replay miss preserves absent
            tgt4 = Path(td) / "t4"
            tgt4.mkdir()
            eq(["Main / 1K"], modops._assemble_decided(
                src2, tgt4, {}, {"name": "Cur", "curated": True}, decide=lambda *_: (_ for _ in ()).throw(RuntimeError("boom")),
                absent={"Fake.esp"}, active_file=lambda r: False, installed_file=lambda r: False))

    def test_pickup_atomic_move_modid_browser_bootstrap_elevate_and_cs(self):
        eq = self.assertEqual
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src_f = put(d / "src.7z", b"7z\xbc\xaf\x27\x1cpayload")
            dst_f = d / "dst.7z"
            os.chmod(src_f, stat.S_IREAD)
            exp_md5, real_rep, calls = hashlib.md5(src_f.read_bytes()).hexdigest(), os.replace, []
            def exdev(a, b):
                calls.append(Path(a).name)
                if len(calls) == 1: raise OSError(errno.EXDEV, "xdev")
                return real_rep(a, b)
            with mock.patch.object(modops.os, "replace", side_effect=exdev): eq((dst_f, False), modops._atomic_move_archive(src_f, dst_f, exp_md5))
            self.assertTrue(dst_f.is_file() and not src_f.exists() and any(c.endswith(".dbw-tmp") for c in calls))
            s2 = put(d / "s2.7z", b"x")
            d2 = d / "d2.7z"
            with mock.patch.object(modops.os, "replace", side_effect=OSError(errno.EEXIST, "exists")):
                self.assertRaises(OSError, modops._atomic_move_archive, s2, d2, "")
            eq(["37085", "12345", "2347", "9", "37085", "42032", "266", "12604", "266", "37085", "37085"], [modops._arc_modid(d / nm) for nm in (
                "Embers XD 37085 3-1-1 2026-04-01T12-30Z abc (1).7z", "Cool Mod 12345 2-0 Final PBR 4K Update 2026-04-01T12-30Z abc.7z",
                "Skyrim-2020-8K-2347-8-0-1700000000.7z", "Small-9-1-0-1700000000.7z", "Embers XD-37085-3-1-1-1710000000 (1).7z",
                "Cathedral-42032-2021-2-1615000000.7z", "USSEP - Patch-1-266-4-3-2-1723456789.7z",
                "Part 1-10-12604-5-2SE-1507311377.7z", "Mod-2024-266-1-0-1712345678.7z",
                "Embers-37085-3-1-1-1710000000(1).7z", "Embers-37085-3-1-1-1710000000-abcdef012345-1.7z")])

            ego, dl_m, stub_m, pers = (put(d / n, b"PK\x03\x04" + n.encode()) for n in (
                "a1b2c3d4-e5f6-7890-abcd-ef1234567890", "m.7z", "StubMod-999-1-0-1700000000.7z", "taxes-2026-04.zip"))
            put(d / "m.7z.meta", "[General]\nmodID=777\nfileID=888\n")
            put(d / "StubMod-999-1-0-1700000000.7z.meta", "[General]\nmodID=0\nfileID=0\n")
            self.ctx.downloads, self.ctx.download_cache = d, None
            cache = {f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}": {"md5": hashlib.md5(p.read_bytes()).hexdigest(), "matches": m}
                     for p, m in ((ego, [{"modId": 555, "fileId": 666}]), (stub_m, [{"modId": 999, "fileId": 1000}]))}
            put(d / ".modops-nexus-cache.json", json.dumps(cache))
            brow_p = d / "brow_pers"
            put(brow_p / "taxes-2026-04.zip", b"personal")
            with mock.patch("modops._browser_download_dirs", return_value=[brow_p]), \
                 mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("no hash")):
                got_a = oc.arrived(self.ctx, want=(555, 777, 999, 2026), online=False)
            eq({(555, 666): ego, (777, 888): dl_m, (999, 1000): stub_m}, got_a)
            idx = src._dl_index(self.ctx, want=(777,), online=False)
            eq(dl_m, idx["by_mod"].get(777))

            ff_p = d / "roam/Mozilla/Firefox/Profiles/p1/prefs.js"
            put(ff_p, 'user_pref("browser.download.folderList", 2);\nuser_pref("browser.download.dir", "D:\\\\Old");\n'
                      'user_pref("browser.download.dir", "D:\\\\New\\u0031");\n')
            with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": "", "APPDATA": str(d / "roam"), "LOCALAPPDATA": str(d / "loc")}), \
                 mock.patch.object(modops.tempfile, "gettempdir", return_value="Z:\\never-matches"):
                bdirs = modops._browser_download_dirs(SimpleNamespace(downloads=d, mo2=None))
            self.assertTrue(Path(r"D:\New1") in bdirs and Path(r"D:\Old") not in bdirs)

            proj, dl, brow = (d / n for n in ("proj", "dl", "brow"))
            for p in (proj, dl, brow): p.mkdir()
            payload = b"PK\x03\x04skse-payload"
            f_pfx = put(brow / "skse64_2_03_01.7z", payload)
            f_mid = put(brow / "SKSE-30379-2-2-6-1700000000.7z", b"newer-mid")
            put(brow / "junk-30379-notes.7z", b"ignore")
            os.utime(f_mid, (f_pfx.stat().st_atime + 10, f_pfx.stat().st_mtime + 10))
            pins = {"schema": "dragonbreak.bootstrap-lock.v1", "artifacts": {"skse": {
                "url": "https://www.nexusmods.com/skyrimspecialedition/mods/30379?tab=files",
                "filename": "skse64_2_03_01.7z", "version": "2.3.1", "sha256": hashlib.sha256(payload).hexdigest(), "owner_click": True}}}
            b = boot.Bootstrap(proj, ops=mock.Mock(**{"downloads.return_value": brow}), pins=pins, profile="Smoke")
            b.settings = {"downloads_dir": str(dl), "mo2_root": str(d / "mo2")}
            eq(f_pfx, b.find_archive("skse"))

            game = d / "Steam/steamapps/common/Skyrim Special Edition"
            for m in (*boot.REQUIRED_MASTERS, boot.VOICES): put(game / "Data" / m, b"BSA")
            put(game / "Data" / boot.TEXTS, bsa_file({"Strings/SKYRIM_CHINESE.STRINGS": b"ok"}))
            b.ensure_files(game)
            put(game / "Data" / boot.TEXTS, b"corrupt-bsa")
            with mock.patch.dict(os.environ, {"MODOPS_LANG": "en"}): b.ensure_files(game)

            host = el.NativeHost(SimpleNamespace(project_root=str(proj), mo2_root=r"D:\MO2"))
            ntfs = {"actions": {"ntfs_8dot3": {"status": "APPLIED", "detail": "D:"}}}
            with mock.patch.object(el, "_reg", return_value=0x80000001): eq("COMPLIANT", host.ntfs_last_access())
            with mock.patch.object(el, "_reg", return_value=None), mock.patch.object(el.subprocess, "run", side_effect=OSError("no fsutil")):
                eq("UNVERIFIED", host.ntfs_last_access())
            with mock.patch.object(el, "_vol_fs", return_value="REFS"): eq("NOT_APPLICABLE", host.ntfs_8dot3())
            with mock.patch.object(el, "_vol_fs", return_value="NTFS"), mock.patch.object(
                el.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="Vol state is 1 (disabled)\nReg state is 0 (enabled all)\n")
            ):
                eq("MISSING", host.ntfs_8dot3())
            with mock.patch.object(el, "_vol_fs", return_value="NTFS"), mock.patch.object(
                el.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="Access denied")
            ):
                miss = host.ntfs_8dot3()
                host._pending_receipt = ntfs
                eq(("MISSING", "COMPLIANT", "D:"), (miss, host.ntfs_8dot3(), el._carry_prior({"actions": {}}, ntfs)["actions"]["ntfs_8dot3"]["detail"]))
            p_rb = put(d / "p.json", json.dumps({"schema": el.ROLLBACK_SCHEMA, "actions": ["ntfs_8dot3"], "ntfs_8dot3": 0, "ntfs_8dot3_drive": "D:"}))
            c_rb = put(d / "c.json", json.dumps({"schema": el.ROLLBACK_SCHEMA, "actions": ["long_paths"], "ntfs_8dot3": None}))
            el._merge_rollback(p_rb, c_rb)
            eq(0, json.loads(c_rb.read_text("utf-8"))["ntfs_8dot3"])
            ps1 = (ROOT / "tools/bootstrap-elevated.ps1").read_text("utf-8-sig")
            cs_b = (ROOT / "tools/launcher/Bootstrap.cs").read_text("utf-8")
            self.assertTrue("function Has-Prop" in ps1 and r"[\uFF08(]" in ps1 and "ALREADY_COMPLIANT" in ps1
                            and 'EndsWith(":",' in cs_b and "0xFFFF0FFFu" in cs_b and "0x80000021u" in cs_b)


