import errno, hashlib, json, os, re, stat, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as _NS
from unittest import mock
from fixture import FakeMO2, ROOT, modops, put, pm, po, rbytes, rjson, rtxt, wjson, md, ae, af, at
from _helpers import bsa_file
import modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw, modops_nexus_api as nxapi
import modops_owner_click as oc, modops_size as size, modops_sources as src, modops_stability as st, modops_systemone as s1
import test_smoke_tune as _tune

_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_TD = tempfile.TemporaryDirectory


class TuneTrpHardwareV1111bTests(unittest.TestCase):
    def _case(self, gpu="NVIDIA GeForce RTX 5090", hz=240, display=None, trp_ini="[FrameGeneration]\nEnabled=false\n",
              trp_user=None, cs_extra=None, trp=True, vrr=True, cs_ver="2-0-6-0", drop_cs=False, extra_hw=None):
        t = _tune.TuneSmoke("test_ngio_ied_oar_and_quickloot_files")
        t.setUp()
        self.addCleanup(t.doCleanups)
        if trp:
            t.add_mod("TRP", {"TheosRenderPipeline.dll": b"x", "TheosRenderPipeline/Lang/zh-TW.ini": "",
                              **({"TheosRenderPipeline.ini": trp_ini} if trp_ini is not None else {}),
                              **({"TheosRenderPipeline.User.ini": trp_user} if trp_user is not None else {})})
        if drop_cs: t.cs.unlink()
        else:
            cd = {**({"Version": cs_ver} if cs_ver else {}), **rjson(t.cs)}
            for sec, vals in (cs_extra or {}).items(): cd.setdefault(sec, {}).update(vals)
            wjson(t.cs, cd)
        modops.write_json(t.ctx.profile_dir / "modops-hardware-report.json", {"gpu": {"vram_bytes": 32 << 30}, **({"display": display} if display is not None else {})})
        return t, dict(t.hardware, gpu=gpu, refresh_hz=hz, vrr=vrr, **(extra_hw or {}))

    def test_trp_dlssg_decoupling_user_persistence_and_non_dlssg_disable(self):
        c1, ps, inis = {"cs": {"Upscaling": {"frameGenerationMode": 0}}}, "mods/TRP/SKSE/Plugins", ("TheosRenderPipeline.ini", "TheosRenderPipeline.User.ini")
        t, h = self._case(trp_user="[Overlay]\nLanguage=en\n")
        res = st.tune(t.ctx, dry_run=False, hardware=h, preset=c1)
        tr_, hr = self._case(hz=60, trp_user="[Overlay]\nLanguage=en\n")
        st.tune(tr_.ctx, dry_run=False, hardware=hr, preset=c1)
        u_rat = rtxt(tr_.mo2 / ps / inis[1])
        t2, h2 = self._case(trp_user="[FrameGeneration]\nEnabled=false\n[Overlay]\nLanguage=zh-TW\n")
        st.tune(t2.ctx, dry_run=False, hardware=h2, preset=c1)
        t2u, h2u = self._case(hz=None, trp_user="[FrameGeneration]\nEnabled=true\n")
        st.tune(t2u.ctx, dry_run=False, hardware=h2u, preset=c1)
        t3, h3 = self._case(trp_user="[FrameGeneration]\nEnabled=true\n")
        with po(modops, "read_local_settings", {"tune": {"fg": False}}): r3 = st.tune(t3.ctx, dry_run=False, hardware=h3)
        t3b, h3b = self._case()
        modops.write_json(t3b.ctx.profile_dir / "modops-c1.json", {"fg": False})
        t3c, h3c = self._case()
        put(t3c.ctx.profile_dir / "modops-c1.json", "[]")
        t4, h4 = self._case(gpu="AMD Radeon RX 7900 XTX", trp_ini="[FrameGeneration]\nEnabled=true\n", trp_user="[FrameGeneration]\nEnabled=true\n")
        st.tune(t4.ctx, dry_run=False, hardware=h4)
        ae((True, 0, True, False, None, True, False, True, False, True, True), (
            res["frame_generation"], rjson(t.cs)["Upscaling"]["frameGenerationMode"],
            "Enabled = true" in rtxt(t.mo2 / ps / inis[0]), bool(re.search(r"(?m)^Enabled\s*=", rtxt(t.mo2 / ps / inis[1]))),
            re.search(r"(?m)^Enabled\s*=", u_rat), st.tune(tr_.ctx, dry_run=False, hardware=dict(hr, refresh_hz=240), preset=c1)["frame_generation"],
            r3["frame_generation"], "Enabled = false" in rtxt(t3.mo2 / ps / inis[1]),
            st.tune(t3b.ctx, dry_run=True, hardware=h3b)["frame_generation"],
            st.tune(t3c.ctx, dry_run=True, hardware=h3c)["frame_generation"],
            all("Enabled = false" in rtxt(t4.mo2 / ps / fn) for fn in inis)))
        for tc in (t2, t2u): at(re.search(r"(?m)^Enabled\s*=\s*true\b", rtxt(tc.mo2 / ps / inis[1])))

    def test_non_rtx_cs_v1_v2_hdr_dof_fov_trp_stub_vrr_and_hw_helpers(self):
        for gpu in ("NVIDIA GeForce RTX 5090", "AMD Radeon RX 7900 XTX"):
            t1, h1 = self._case(gpu=gpu, trp=False, cs_ver="")
            d = rjson(t1.cs)
            d["Upscaling"].pop("presetDLSS", None)
            wjson(t1.cs, d)
            st.tune(t1.ctx, dry_run=False, hardware=h1)
            af("presetDLSS" in rjson(t1.cs)["Upscaling"])
        t, h = self._case(gpu="AMD Radeon RX 7900 XTX", hz=144, trp=False, vrr=False,
                          display={"hdr_active": True, "peak_nits": 800.0, "sdr_white_nits": 240.0},
                          cs_extra={"Upscaling": {"upscaleMethod": 3, "presetDLSS": 4}})
        ov = {"ini": {"SkyrimPrefs.ini": {"Imagespace": {"bDoDepthOfField": "1"}}, "Skyrim.ini": {"Display": {"fDefaultWorldFOV": "80"}}}}
        with pm("modops_hardware.read_autohdr", False):
            res = st.tune(t.ctx, dry_run=False, hardware=dict(h, width=3440, height=1440), preset=ov)
            pws = [(st.tune(tc.ctx, dry_run=False, hardware=hc), rjson(tc.cs)["HDR Display"]["hdrPaperWhite"])[1]
                   for sw in (50.0, 600.0, None) for tc, hc in [self._case(trp=False, display={"hdr_active": True, "peak_nits": 1000.0, "sdr_white_nits": sw})]]
        cs = rjson(t.cs)
        t_no, h_no = self._case(gpu="AMD Radeon RX 7900 XTX", trp_ini=None, drop_cs=True)
        st.tune(t_no.ctx, dry_run=False, hardware=h_no)
        t_up, h_up = self._case(gpu="AMD Radeon RX 7900 XTX", trp_ini="[Settings]\nUpscaleType=0\n", drop_cs=True)
        st.tune(t_up.ctx, dry_run=False, hardware=h_up)
        t_trp, h_trp = self._case(drop_cs=True, extra_hw={"vendor": "NVIDIA"})
        r_trp = st.tune(t_trp.ctx, dry_run=True, hardware=h_trp)
        amd = [_D("vendor_id device_id vram_bytes description flags luid", 0x1002, 0x744C, 24 << 30, "AMD RX 7900 XTX", 0, (0, 1))]
        mk_b = lambda hz: mock.Mock(spec=["enum_high_perf_adapters", "supports_tearing", "system_memory_bytes", "query_target_display", "drives"], **{
            "enum_high_perf_adapters.return_value": amd, "supports_tearing.return_value": True, "system_memory_bytes.return_value": 64 << 30,
            "query_target_display.return_value": _D("refresh_hz width height color_space", hz, 2560, 1440, 0), "drives.return_value": []})
        with po(hw, "_reg_read", se=AssertionError("live HKCU leak")):
            vrr_r = (hw.FG_MIN_HZ, hw.dxgi_vrr_fallback(backend=mk_b(75), reg_reader=lambda *a: "VRROptimizeEnable=1;"),
                     hw.dxgi_vrr_fallback(backend=mk_b(60), reg_reader=lambda *a: "VRROptimizeEnable=1;"),
                     hw.dxgi_vrr_fallback(backend=mk_b(75)), hw.dxgi_vrr_fallback(backend=mk_b(75), reg_reader=lambda *a: "SwapEffectUpgradeEnable=1;"))
        with pm("modops_audio.probe_default_audio_format", se=RuntimeError("com")): aud = hw.pc_facts(backend=mk_b(75))["audio"]
        with mock.patch.multiple(hw, probe_dxgi_adapters=lambda: amd, probe_hdr_display=lambda *a: _D("width height refresh_hz", 3840, 2160, 144),
                                 nvapi_vrr=lambda: None, dxgi_vrr_fallback=lambda: True): th = st._tune_hardware()
        gib = 1 << 30
        hc = lambda vb, w: size.hardware_ceiling_check({"gpu": {"vram_bytes": vb}, "display": {"width": w, "height": 1440}, "system": {"ram_bytes": 32 * gib}}, target_mods=1500)
        at("bDoDepthOfField = 0" in rtxt(t.ctx.profile_dir / "SkyrimPrefs.ini") and "fDefaultWorldFOV = 95.0" in rtxt(t.ctx.profile_dir / "Skyrim.ini")
           and any("VRR" in n for n in res["notes"]) and not (t_no.mo2 / "mods/TRP/SKSE/Plugins/TheosRenderPipeline.ini").exists()
           and "UpscaleType = 3" in rtxt(t_up.mo2 / "mods/TRP/SKSE/Plugins/TheosRenderPipeline.ini")
           and r_trp["frame_generation"] and not any("SettingsUser.json not found" in n for n in r_trp["notes"]))
        ae(((2, False, 240, 0), [80, 480, 203], (120, True, None, None, None), "UNKNOWN", ("amd", 0x744C, 2, "fsr_fg", True),
            ["2K", "4K", "4K", "2K", "2K"], ("4K", "2K", "2K"), int(23.8 * gib) // (1 << 20) - 4096), (
            (cs["Upscaling"]["upscaleMethod"], "presetDLSS" in cs["Upscaling"], cs["HDR Display"]["hdrPaperWhite"], cs["Image Based Lighting"]["DisableInInteriors"]),
            pws, vrr_r, aud, tuple(th[k] for k in ("vendor", "device_id", "upscale_method", "fg_family", "fg_supported")),
            [modops.texture_tier({"vram_bytes": vb, "display_width": w, "display_height": h}, {}) for vb, w, h in (
                (int(9.78 * gib), 2560, 1440), (int(19.9 * gib), 3840, 2160), (20 * gib, 3440, 1440), (20 * gib, 2560, 1440), (20 * gib, -1, True))],
            (hc(20 * gib, 3440)["texture_tier"], hc(16 * gib, 3440)["texture_tier"], hc(int(9.78 * gib), 2560)["texture_tier"]),
            hc(int(23.8 * gib), 3440)["vram_qa_ceiling_mib"]))


class Embers4KAndWave6V1111bTests(FakeMO2, unittest.TestCase):
    def test_embers_4k_vs_2k_ranking_updates_and_repick(self):
        ranks = [src._tex_key({"name": n}, "4K")[0] for n in ("Embers XD 4K", "Embers XD", "Embers XD 2K", "Embers XD 1K Cubemap", "Embers XD 1K")]
        at(ranks == sorted(ranks, reverse=True) and src._tex_key({"name": "Embers XD 2K"}, "2K")[0] > src._tex_key({"name": "Embers XD"}, "2K")[0])
        mk_f = lambda i, n, sz, d=2_000_000: _D("fileId name version category sizeInBytes date", i, n, "3.1.1", "MAIN", sz, d)
        fu, f2, f4 = mk_f(1001, "Embers XD", 400_000_000), mk_f(1002, "Embers XD 2K", 100_000_000), mk_f(1003, "Embers XD 4K", 400_000_000, 1_999_000)
        ef = _D("name modid fileid file_name version", "Embers XD", 37085, 900, "Embers XD", "3.0.0")
        e2 = {**ef, "kind": "nexus", "fileid": 1002, "file_name": "Embers XD 2K", "version": "3.1.1"}
        ft = [dict(f4, version="3.2"), dict(f2, version="3.2")]
        self.ctx._texture_tier = "4K"
        ent = self.entry("Embers XD", kind="nexus", modid=37085, fileid=900, file_name="Embers XD", version="3.0.0")
        ent_v = self.entry("Embers V", kind="nexus", modid=37086, fileid=900, file_name="Embers XD", version="3.0.0", variants={"2K": {"fileid": 900}})
        self.catalog([ent, ent_v])
        with pm("modops.tool_engine.tool_registry_status", []):
            got = {r["name"]: r["fileid"] for r in modops.detect_updates(self.ctx, [ent, ent_v], nexus_lookup=lambda m: ft if m == 37086 else [fu, f2])}
        np = lambda pairs: {fid: [] for _, fid in pairs}
        ae((([1001], [1001], [1003], [], [], [], [], [1002], [1003, 1002]), {"Embers XD": 1001, "Embers V": 1002}, ([1001], [1003], [], [])), (
            tuple([f["fileId"] for f in nxapi.newer_files(*a, texture_tier=t)] for a, t in (
                ((ef, [fu, f2], "3.0.0", 900), "4K"), ((e2, [fu, f2], "3.1.1", 1002), "4K"), ((e2, [fu, f2, f4], "3.1.1", 1002), "4K"),
                ((e2, [fu, f2], "3.1.1", 1002), "2K"), ((e2, [dict(fu), dict(f2, sizeInBytes=0)], "3.1.1", 1002), "4K"),
                ((e2, [dict(fu, version=""), f2], "3.1.1", 1002), "4K"), ((e2, [dict(fu, date=100), f2], "3.1.1", 1002), "4K"),
                ((ef, ft, "3.0.0", 900), "2K"), ((ef, ft, "3.0.0", 900), None))),
            got, tuple([r["fileid"] for r in size.repick([e2], {37085: fs}, np, t)] for fs, t in (
                ([fu, f2], "4K"), ([dict(fu, date=3_000_000), f2, f4], "4K"), ([dict(fu, sizeInBytes=110_000_000), f2], "4K"), ([fu, f2], "2K")))))

    def test_wave6_gates_r1_fixes_and_curate_batch_forwarding(self):
        ex = [{"name": n, "enabled": True} for n in ("Nordic UI", "TrueHUD", "EasyNPC Output", "BFCO - Attack Behavior Framework", "Charmers of the Reach (COtR)")]
        fg_v, fg_c = "meshes/actors/character/facegendata/facegeom/skyrim.esm/00013478.nif", "meshes/actors/character/facegendata/facegeom/myfollower.esp/00000d62.nif"
        sc = lambda n, **k: src.screen_candidate_quality({"name": n, **k}, ex)
        for code, names in (
            ("BLOCKED_MOD", ("Map Marker Framework",)), ("OBSOLETE_OR_EXCLUDED", ("Legacy Mod (Superseded)", "Skyrim is Luminous", "EVLaS", "Faster HDT-SMP - Ultra Performance Config")),
            ("FOREIGN_TRANSLATION", ("Ordinator - PT-BR", "SkyUI Tradução", "Lux - Simplified Chinese", "Lux (German)", "Mod - Polish")),
            ("INCOMPATIBLE_BODY", ("Armor BHUNP", "Robes UUNP", "Outfit UBE", "Armor 7Base", "Dress Touched by Dibella")),
            ("INCOMPATIBLE_ANIMATION", ("Moveset ADXPMCO", "Katana MCODXP", "NemesisPCEA Pack", "FNISPCEA Pack")), ("UI_CONFLICT", ("SkyHUD Preset",)),
            (None, ("Hands (Supports VR)", "Armor CBBE 3BA and BHUNP", "Katana BFCO and ADXPMCO", "Papyrus Tweaks 4.1.7b", "Fix 1-7b",
                    "Mod (TBD)", "Skyrim Mesh Polish", "Combat Animation Polish", "Mod [br] Fix", "SE version", "Nordic UI SkyHUD Preset", "Font 繁體", "Font zh-TW")),
        ):
            for nm in names: ae(code, sc(nm), nm)
        tr = [{"name": "Translation"}]
        cat = self.base / "cat.json"
        modops.write_json(cat, {"schema": "modops.modlist-catalog.v1", "scale": _D("size_base size_unit size_max", 1000, 500, 5000),
                                "entries": [self.entry("EasyNPC", kind="nexus", modid=1, fileid=1, tier=1000)]})
        self.ctx.catalogue, cache = cat, self.base / "curate.cache.json"
        with pm("modops_compat_patches.adds_files", {7001}):
            rep = src.curate_tier_batch(
                self.ctx, 2000, target_count=1, max_calls=10, global_first=False, cache_path=cache, click_output=False,
                query_fn=lambda *a: {"mods": {"nodes": [_D("modId name summary version status adultContent modCategory", 90001, "Sneaky Font Mod", "UI", "1.0", "published", False, {"name": "User Interface"})]}},
                files_fn=lambda m: [_D("fileId name version category sizeInBytes description", 7001, "Sneaky Font Mod", "1.0", "MAIN", 1024, "d" * 600)],
                contents_fn=lambda m, f: [{"modId": m, "filePath": "interface/fontconfig.txt"}])
        saved = rjson(cache)["mods"]["90001"]
        ae((("BLOCKED_MOD", "FOREIGN_TRANSLATION", "VR_ONLY", "VR_ONLY", "VR_ONLY", "FONT_FILE", "STANDALONE_FACEGEOM", "UI_CONFLICT", "CHEAT_BAT_FILE", "FONT_FILE", "OBSOLETE_OR_EXCLUDED"),
            [None] * 15, (0, "FONT_FILE", 500)), (
            (sc("QD Inventory SSE", modid=1970), sc("M", file_paths=["interface/translations/f_french.txt"]), sc("VR Bow Physics", dlls=False),
             sc("Hand", nexus_category="VR"), sc("Mod", tags=[{"name": "Skyrim VR Required"}]), sc("Font", file_paths=["interface/fontconfig.txt"]),
             sc("Random Lydia Overhaul", file_paths=[fg_v]), sc("HUD", file_paths=["interface/skyhud/skyhud.txt"]), sc("Gold Helper", file_paths=["data/gold.bat"]),
             src.screen_candidate_quality({"name": "BHUNP Font", "file_paths": ["interface/fontconfig.txt"]}, ex, allow_foreign_body=True),
             src.screen_candidate_quality({"name": "Skyrim is Luminous"}, ex, texture_tier="1K", has_pbr_stack=False)),
            [*[sc(nm, **kw) for nm, kw in (
                ("Japanese Kimono", {"summary": "Armor"}), ("Quest - Traditional Chinese", {"tags": tr}), ("Quest - English Translation", {"tags": tr}),
                ("Mod - English Translation", {"file_name": "Japanese Voice"}),
                ("Multi", {"file_paths": ["interface/translations/m_english.txt", "interface/translations/m_french.txt"]}),
                ("Trunc", {"file_paths": ["interface/translations/f_french.txt"], "file_paths_truncated": True}),
                ("PBR Eyes for (HPH-UBE-COtR)", {"file_name": "LDD - PBR Eyes For (COtR) 4K"}),
                ("CHT Font Traditional Chinese", {"file_paths": ["interface/fontconfig.txt"]}),
                ("My Follower", {"file_paths": [fg_c]}), ("Bijin Warmaidens", {"file_paths": [fg_v]}),
                ("Quest", {"file_paths": ["Q.pex", "h.bat"]}), ("Pack", {"file_paths": ["Q.bsa", "h.bat"]}),
                ("Dev", {"file_paths": ["tools/build.bat"]}), ("Bow", {"tags": [{"name": "VR"}], "summary": "Works on SE, AE, and Skyrim VR"}))],
             src.screen_candidate_quality({"name": "SkyHUD Preset"}, [{"name": "SkyUI", "enabled": True}])],
            (rep["count"], saved["rejected_reason"], len(saved["file_description"]))))
        at(src._is_vr_only("YASTM", "YASTM VR (FOMOD)", "Also supports VR", "") and src._is_vr_only("Flat Lighting VR Only", "", "", "")
           and not src._is_vr_only("Mod", "", "Not compatible with Skyrim VR", "")
           and all(t in src._ORS for t in (".swf", ".bat", ".pex", ".bsa", "fontconfig*", "fonts_*", "skyhud*", "*facegeom/*.nif", "*interface/translations/*.txt")))


class SmartFomodPickupBootstrapV1111bTests(FakeMO2, unittest.TestCase):
    def test_smart_fomod_systemone_r1_fixes_and_lock_adapt(self):
        mk = lambda *ns, tp="SelectExactlyOne", opt=False: _D("step group_name group_type optional_group candidates", "Main", "Opt", tp, opt, [{"name": n} for n in ns])
        with po(s1, "ask", se=AssertionError("deterministic")):
            pairs = ((("1K", "2K (Default)", "4K"), "4K"), (("512", "1024", "2048", "4096", "None"), "4096"),
                     (("Vanilla (Default)", "True PBR"), "True PBR"), (("MCO (Recommended)", "BFCO"), "BFCO"),
                     (("BHUNP (Default)", "CBBE 3BA"), "CBBE 3BA"), (("Russian (Default)", "English"), "English"),
                     (("Skyrim 1.5.97 (Default)", "Skyrim 1.7.104"), "Skyrim 1.7.104"), (("1.6.640 (AE)", "1.6.1170+"), "1.6.1170+"),
                     (("GOG", "Steam"), "Steam"), (("Le Mod", "Vanilla"), "Le Mod"), (("ENB - 2K", "No ENB - 2K"), "No ENB - 2K"),
                     (("ENB - 4K", "No ENB - 2K", "No ENB - 4K"), "No ENB - 4K"))
            ae(([[w] for _, w in pairs], (None, 0.5, [], ["SKSE"]), [], ["SkyUI"]), (
                [s1.decide_fomod_choice({"name": "M"}, mk(*o), "4K", active_mods=("Le Mod",)) for o, _ in pairs],
                (s1._res_val("4x Damage"), s1._res_val("512"), s1._active_hits(["RLO - Lighting Patch"], ("Community Shaders - Grass Lighting",)), s1._active_hits(["SKSE"], ("SKSE",))),
                s1.decide_fomod_choice({"name": "M"}, mk("Random Patch", tp="SelectAtMostOne", opt=True), "4K", active_mods=("SkyUI",)),
                s1.decide_fomod_choice({"name": "M"}, mk("SkyUI", tp="SelectAtMostOne", opt=True), "4K", active_mods=("SkyUI",))))
        with po(s1, "ask", None):
            ae([], s1.decide_fomod_choice({"name": "M"}, mk("None", "SkyUI", tp="SelectAtMostOne", opt=True), "4K", active_mods=("SkyUI",)))
        saved = dict(s1._SPENT)
        try:
            s1._SPENT[0] = 0.0
            s1._spent_add("fits_list", 1e9)
            ae((0.0, True), (s1._spent_of("fomod_option"), s1._spent_total() >= 1e9))
        finally:
            s1._SPENT.clear()
            s1._SPENT.update(saved)
        put(self.mp("Lux/Lux.esp"), b"TES4")
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+Lux\n")
        at(modops.fomod_file_active(self.ctx, r"Data\Lux.esp") and modops.fomod_file_installed(self.ctx, "data/Lux.esp"))
        with _TD() as td:
            sd, tgt, s2, t2, t3, t4 = (Path(td) / n for n in ("src", "tgt", "s2", "t2", "t3", "t4"))
            for p in (tgt, t2, t3, t4): p.mkdir()
            for o in ("2K", "4K", "2K Blue", "4K Red", "Armor (CBBE) 2K", "Armor (UNP) 4K", "Tex 2048x2048", "Tex 4096x4096"): put(sd / o / f"{o}.txt", o)
            grp = lambda g, tp, os_: f"<group name='{g}' type='{tp}'><plugins>" + "".join(f"<plugin name='{o}'><files><folder source='{o}'/></files></plugin>" for o in os_) + "</plugins></group>"
            wrap = lambda b: f"<config><installSteps order='Explicit'><installStep name='S'><optionalFileGroups>{b}</optionalFileGroups></installStep></installSteps></config>"
            put(sd / "fomod/ModuleConfig.xml", wrap(
                grp("Res", "SelectExactlyOne", ("2K", "4K")) + grp("Color", "SelectExactlyOne", ("2K Blue", "4K Red"))
                + grp("Body", "SelectExactlyOne", ("Armor (CBBE) 2K", "Armor (UNP) 4K")) + grp("Px", "SelectExactlyOne", ("Tex 2048x2048", "Tex 4096x4096"))))
            sha = modops.fomod_candidates_sha256
            locks = {f"0:S/{k}": {"candidates_sha256": sha(cs), "choice": [ch]} for k, cs, ch in (
                ("Res", ("2K", "4K"), "2K"), ("Color", ("2K Blue", "4K Red"), "2K Blue"),
                ("Body", ("Armor (CBBE) 2K", "Armor (UNP) 4K"), "Armor (CBBE) 2K"), ("Px", ("Tex 2048x2048", "Tex 4096x4096"), "Tex 2048x2048"))}
            for o in ("1K", "2K", "4K", "SingleOpt"): put(s2 / o / f"{o}.txt", o)
            put(s2 / "fomod/ModuleConfig.xml", wrap(grp("Main", "SelectExactlyOne", ("1K", "2K", "4K")) + grp("Opt", "SelectAtMostOne", ("SingleOpt",))))
            seen_o, calls = [], []
            def dec(e, p):
                calls.append(p["group_name"])
                if p["group_name"] == "Opt": seen_o.append(p.get("optional_group"))
                return ["4K"] if p["group_name"] == "Main" else ["SingleOpt"]
            ae((["Body / Armor (CBBE) 2K", "Color / 2K Blue", "Px / Tex 4096x4096", "Res / 4K"], ["Main / 2K"],
                ["Main / 4K", "Opt / SingleOpt"], ([True], ["Main", "Opt"]), ["Main / 1K"]), (
                modops.assemble_fomod(sd, tgt, {"fomod_locks": {"1:2": locks}}, {"name": "Tex", "modid": 1, "fileid": 2}, texture_tier="4K"),
                modops.assemble_fomod(s2, t2, {"fomod_choices": {"1:3": ["$TEXTURE_TIER"]}}, {"name": "Tex2", "modid": 1, "fileid": 3}, texture_tier=None),
                modops._assemble_decided(s2, t3, {}, {"name": "Cur"}, decide=dec, absent={"Fake.esp"}, active_file=lambda r: False, installed_file=lambda r: False),
                (seen_o, calls),
                modops._assemble_decided(s2, t4, {}, {"name": "Cur", "curated": True}, decide=lambda *_: (_ for _ in ()).throw(RuntimeError("boom")),
                                         absent={"Fake.esp"}, active_file=lambda r: False, installed_file=lambda r: False)))

    def test_pickup_atomic_move_modid_browser_bootstrap_elevate_and_cs(self):
        with _TD() as td:
            d = Path(td)
            sf, df = put(d / "src.7z", b"7z\xbc\xaf\x27\x1cpayload"), d / "dst.7z"
            os.chmod(sf, stat.S_IREAD)
            exp_m, rrep, calls = hashlib.md5(rbytes(sf)).hexdigest(), os.replace, []
            def exdev(a, b):
                calls.append(Path(a).name)
                if len(calls) == 1: raise OSError(errno.EXDEV, "xdev")
                return rrep(a, b)
            with po(modops.os, "replace", se=exdev): mv_r = modops._atomic_move_archive(sf, df, exp_m)
            s2 = put(d / "s2.7z", b"x")
            with po(modops.os, "replace", se=OSError(errno.EEXIST, "exists")): self.assertRaises(OSError, modops._atomic_move_archive, s2, d / "d2.7z", "")
            ego, dl_m, stub_m, _ = (put(d / n, b"PK\x03\x04" + n.encode()) for n in (
                "a1b2c3d4-e5f6-7890-abcd-ef1234567890", "m.7z", "StubMod-999-1-0-1700000000.7z", "taxes-2026-04.zip"))
            put(d / "m.7z.meta", "[General]\nmodID=777\nfileID=888\n")
            put(d / "StubMod-999-1-0-1700000000.7z.meta", "[General]\nmodID=0\nfileID=0\n")
            self.ctx.downloads, self.ctx.download_cache = d, None
            wjson(d / ".modops-nexus-cache.json", {f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}": {"md5": hashlib.md5(rbytes(p)).hexdigest(), "matches": m}
                                                   for p, m in ((ego, [{"modId": 555, "fileId": 666}]), (stub_m, [{"modId": 999, "fileId": 1000}]))})
            bp = d / "brow_pers"
            put(bp / "taxes-2026-04.zip", b"personal")
            with pm("modops._browser_download_dirs", [bp]), po(modops, "nexus_hash_batch", se=AssertionError("no hash")):
                got_a = oc.arrived(self.ctx, want=(555, 777, 999, 2026), online=False)
            idx = src._dl_index(self.ctx, want=(777,), online=False)
            put(d / "roam/Mozilla/Firefox/Profiles/p1/prefs.js",
                'user_pref("browser.download.folderList", 2);\nuser_pref("browser.download.dir", "D:\\\\Old");\nuser_pref("browser.download.dir", "D:\\\\New\\u0031");\n')
            with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": "", "APPDATA": str(d / "roam"), "LOCALAPPDATA": str(d / "loc")}), \
                 po(modops.tempfile, "gettempdir", "Z:\\never-matches"):
                bdirs = modops._browser_download_dirs(_NS(downloads=d, mo2=None))
            proj, dl, brow = (d / n for n in ("proj", "dl", "brow"))
            for p in (proj, dl, brow): p.mkdir()
            payload = b"PK\x03\x04skse-payload"
            f_pfx, f_mid = put(brow / "skse64_2_03_01.7z", payload), put(brow / "SKSE-30379-2-2-6-1700000000.7z", b"newer-mid")
            put(brow / "junk-30379-notes.7z", b"ignore")
            os.utime(f_mid, (f_pfx.stat().st_atime + 10, f_pfx.stat().st_mtime + 10))
            b = boot.Bootstrap(proj, ops=mock.Mock(**{"downloads.return_value": brow}), profile="Smoke",
                               pins={"schema": "dragonbreak.bootstrap-lock.v1", "artifacts": {"skse": _D(
                                   "url filename version sha256 owner_click", "https://www.nexusmods.com/skyrimspecialedition/mods/30379?tab=files",
                                   "skse64_2_03_01.7z", "2.3.1", hashlib.sha256(payload).hexdigest(), True)}})
            b.settings = {"downloads_dir": str(dl), "mo2_root": str(d / "mo2")}
            game = d / "Steam/steamapps/common/Skyrim Special Edition"
            for m in (*boot.REQUIRED_MASTERS, boot.VOICES): put(game / "Data" / m, b"BSA")
            put(game / "Data" / boot.TEXTS, bsa_file({"Strings/SKYRIM_CHINESE.STRINGS": b"ok"}))
            b.ensure_files(game)
            put(game / "Data" / boot.TEXTS, b"corrupt-bsa")
            with mock.patch.dict(os.environ, {"MODOPS_LANG": "en"}): b.ensure_files(game)
            host, ntfs = el.NativeHost(_NS(project_root=str(proj), mo2_root=r"D:\MO2")), {"actions": {"ntfs_8dot3": {"status": "APPLIED", "detail": "D:"}}}
            with po(el, "_reg", 0x80000001): nla1 = host.ntfs_last_access()
            with po(el, "_reg", None), po(el.subprocess, "run", se=OSError("no fsutil")): nla2 = host.ntfs_last_access()
            with po(el, "_vol_fs", "REFS"): n81 = host.ntfs_8dot3()
            with po(el, "_vol_fs", "NTFS"), po(el.subprocess, "run", _NS(returncode=0, stdout="Vol state is 1 (disabled)\nReg state is 0 (enabled all)\n")): n82 = host.ntfs_8dot3()
            with po(el, "_vol_fs", "NTFS"), po(el.subprocess, "run", _NS(returncode=1, stdout="Access denied")):
                miss = host.ntfs_8dot3()
                host._pending_receipt = ntfs
                n83 = host.ntfs_8dot3()
            p_rb = wjson(d / "p.json", {"schema": el.ROLLBACK_SCHEMA, "actions": ["ntfs_8dot3"], "ntfs_8dot3": 0, "ntfs_8dot3_drive": "D:"})
            c_rb = wjson(d / "c.json", {"schema": el.ROLLBACK_SCHEMA, "actions": ["long_paths"], "ntfs_8dot3": None})
            el._merge_rollback(p_rb, c_rb)
            ps1, cs_b = (ROOT / "tools/bootstrap-elevated.ps1").read_text("utf-8-sig"), rtxt(ROOT / "tools/launcher/Bootstrap.cs")
            at(df.is_file() and not sf.exists() and any(c.endswith(".dbw-tmp") for c in calls) and Path(r"D:\New1") in bdirs and Path(r"D:\Old") not in bdirs
               and "function Has-Prop" in ps1 and r"[\uFF08(]" in ps1 and "ALREADY_COMPLIANT" in ps1
               and 'EndsWith(":",' in cs_b and "0xFFFF0FFFu" in cs_b and "0x80000021u" in cs_b)
            ae(((df, False), ["37085", "12345", "2347", "9", "37085", "42032", "266", "12604", "266", "37085", "37085"],
                {(555, 666): ego, (777, 888): dl_m, (999, 1000): stub_m}, dl_m, f_pfx,
                ("COMPLIANT", "UNVERIFIED", "NOT_APPLICABLE", "MISSING", "MISSING", "COMPLIANT", "D:", 0)), (
                mv_r, [modops._arc_modid(d / nm) for nm in (
                    "Embers XD 37085 3-1-1 2026-04-01T12-30Z abc (1).7z", "Cool Mod 12345 2-0 Final PBR 4K Update 2026-04-01T12-30Z abc.7z",
                    "Skyrim-2020-8K-2347-8-0-1700000000.7z", "Small-9-1-0-1700000000.7z", "Embers XD-37085-3-1-1-1710000000 (1).7z",
                    "Cathedral-42032-2021-2-1615000000.7z", "USSEP - Patch-1-266-4-3-2-1723456789.7z",
                    "Part 1-10-12604-5-2SE-1507311377.7z", "Mod-2024-266-1-0-1712345678.7z",
                    "Embers-37085-3-1-1-1710000000(1).7z", "Embers-37085-3-1-1-1710000000-abcdef012345-1.7z")],
                got_a, idx["by_mod"].get(777), b.find_archive("skse"),
                (nla1, nla2, n81, n82, miss, n83, el._carry_prior({"actions": {}}, ntfs)["actions"]["ntfs_8dot3"]["detail"], rjson(c_rb)["ntfs_8dot3"])))
