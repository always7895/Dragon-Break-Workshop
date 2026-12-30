import json, os, struct, subprocess, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, ae, af, ain, at, md, po, put, rjson, rtxt, wjson
import modops_autogen as autogen, modops_combat_qa as cqa, modops_finalscan as fscan, modops_hardware as hw
import modops_loggates as lg, modops_size as size, modops_sources as src, modops_toolpins as tpins
import modops_uiqa as uiqa, modops_vfs_engine as vfs, modops_worldqa as wq
jl = json.loads


def _rec(tag, flags, fid, body):
    return tag + struct.pack("<IIIIHH", len(body), flags, fid, 0, 44, 0) + body


def _sub(tag, pay):
    return tag + struct.pack("<H", len(pay)) + pay


def _grup(label, gtype, body):
    lb = label if isinstance(label, bytes) else struct.pack("<I", label)
    return b"GRUP" + struct.pack("<I", 24 + len(body)) + lb + struct.pack("<III", gtype, 0, 0) + body


def _esp(masters, body):
    h = _sub(b"HEDR", struct.pack("<fII", 1.71, 1, 0x800)) + b"".join(
        _sub(b"MAST", m.encode() + b"\x00") + _sub(b"DATA", b"\x00" * 8) for m in masters
    )
    return _rec(b"TES4", 0, 0, h) + body


def _build_ess(pv, sc, *, sentinel=False, truncate=False):
    w = lambda s: struct.pack("<H", len(s)) + s
    hdr = struct.pack("<II", 12, 1) + w(b"Hero") + struct.pack("<I", 1) + w(b"Riverwood") + w(b"00.01") + w(b"Nord")
    hdr += struct.pack("<HffQIIH", 0, 0.0, 1.0, 0, 1, 1, 1)
    pinfo = struct.pack("<B", 1) + w(b"Skyrim.esm") + struct.pack("<H", 0)
    if pv >= 6:
        s_hdr = struct.pack("<HI", pv, sc)
        ix = 4
    elif sentinel:
        s_hdr = struct.pack("<HHI", pv, 0xFFFF, sc)
        ix = 4
    else:
        s_hdr = struct.pack("<HH", pv, sc)
        ix = 2
    pap = s_hdr + b"".join(w(f"s{i}".encode()) for i in range(sc))
    pap += struct.pack("<I", 1) + (b"\x00" * (2 * ix)) + struct.pack("<I", 0)
    pap += struct.pack("<I", 1) + (b"\x00" * (8 + ix + 8)) + struct.pack("<I", 0)
    pap += struct.pack("<I", 0) + struct.pack("<I", 0) + struct.pack("<I", 2) + (b"\x00" * (2 * 9))
    if truncate:
        pap = pap[:5]
    tbl = struct.pack("<II", 1001, len(pap)) + pap
    bo = 17 + len(hdr) + 4
    fp = 5 + len(pinfo)
    g3 = bo + fp + 100
    flt = [0] * 25
    flt[5] = g3
    flt[8] = 1
    body = struct.pack("<BI", 78, len(pinfo)) + pinfo + struct.pack("<25I", *flt) + tbl
    zbody = zlib.compress(body)
    return b"TESV_SAVEGAME" + struct.pack("<I", len(hdr)) + hdr + b"\x00\x00\x00\x00" + struct.pack("<II", len(body), len(zbody)) + zbody


def _dds_hdr(w, h):
    b = bytearray(128)
    b[0:4] = b"DDS "
    struct.pack_into("<IIII", b, 4, 124, 0x1007, h, w)
    struct.pack_into("<II", b, 76, 32, 4)
    b[84:88] = b"DXT1"
    return bytes(b)


class TrackBCoordTests(FakeMO2, unittest.TestCase):
    def test_ess_papyrus_pv6_and_legacy_parsing(self):
        p6 = self.base / "pv6.ess"
        p5 = self.base / "pv5.ess"
        p5s = self.base / "pv5s.ess"
        pbad = self.base / "pv6bad.ess"
        put(p6, _build_ess(6, 3))
        put(p5, _build_ess(5, 2))
        put(p5s, _build_ess(5, 2, sentinel=True))
        put(pbad, _build_ess(6, 3, truncate=True))
        r6, r5, r5s, rb = (vfs.save_details(p) for p in (p6, p5, p5s, pbad))
        ae((True, 6, 3, 1, 1, 2), (r6["verified"], r6["papyrus"]["version"], r6["papyrus"]["strings"],
            r6["papyrus"]["scripts"], r6["papyrus"]["instances"], r6["papyrus"]["active_scripts"]))
        ae((True, 5, 2, True, 5, 2, False), (r5["verified"], r5["papyrus"]["version"], r5["papyrus"]["strings"],
            r5s["verified"], r5s["papyrus"]["version"], r5s["papyrus"]["strings"], rb["verified"]))

    def test_g15b_vfs_fingerprint_hit_and_invalidation(self):
        put(self.pf("modlist.txt"), "+TexMod\n")
        put(self.pf("plugins.txt"), "*Skyrim.esm\n")
        put(self.mp("TexMod/meshes/x/a.nif"), b"NiNode\x00" + struct.pack("<I", 16) + b"textures\\x\\a.dds\x00")
        put(self.mp("TexMod/textures/x/a.dds"), b"ok")
        entries = [{"name": "TexMod", "enabled": True, "plugins": []}]
        cache = self.pf("modops-textures-cache.json")
        r1 = vfs.texture_qa(self.ctx, entries, cache_path=cache)
        ae(("COMPLETE", 0), (r1["status"], r1["purple_count"]))
        at(bool(r1.get("vfs_fingerprint")) and rjson(cache).get("vfs_fingerprint") == r1["vfs_fingerprint"])
        with po(vfs, "texture_slots", se=AssertionError("should skip via vfs_fingerprint")):
            r2 = vfs.texture_qa(self.ctx, entries, cache_path=cache, skip_if_unchanged=True)
        ae(("VFS_UNCHANGED", r1["vfs_fingerprint"]), (r2["cache_status"], r2["vfs_fingerprint"]))
        tex = self.mp("TexMod/textures/x/a.dds")
        tex.unlink()
        r3 = vfs.texture_qa(self.ctx, entries, cache_path=cache, skip_if_unchanged=True)
        ae((1, "UPDATED", True), (r3["missing_count"], r3["cache_status"], r3["vfs_fingerprint"] != r1["vfs_fingerprint"]))

    def test_g16_overwrite_runtime_routing_and_sseedit_backups(self):
        put(self.pf("modlist.txt"), "# header\n+BaseMod\n")
        put(self.mo2 / "overwrite/ShaderCache/a.bin", b"sc")
        put(self.mo2 / "overwrite/CellOffsets/b.bin", b"co")
        put(self.mo2 / "overwrite/SKSE/Plugins/FasterFileCopy_cache/c.decomp", b"fc")
        put(self.mo2 / "overwrite/SSEEdit Backups/x.esp.bak", b"bk")
        dry = vfs.quarantine(self.ctx, [], dry_run=True)
        ae(([], [], True), (dry["routed"], dry["backed_up"], (self.mo2 / "overwrite/ShaderCache/a.bin").is_file()))
        res = vfs.quarantine(self.ctx, [])
        ae((3, 1), (len(res["routed"]), len(res["backed_up"])))
        rt = self.mp(vfs.RUNTIME_OUTPUT_MOD)
        at((rt / "ShaderCache/a.bin").is_file() and (rt / "CellOffsets/b.bin").is_file()
           and (rt / "SKSE/Plugins/FasterFileCopy_cache/c.decomp").is_file()
           and (self.mo2 / "modops/backups/sseedit-backups/x.esp.bak").is_file()
           and "+" + vfs.RUNTIME_OUTPUT_MOD in rtxt(self.pf("modlist.txt")).splitlines()
           and not (self.mp(vfs.OW_QUARANTINE_MOD)).exists())
        put(self.mo2 / "overwrite/ShaderCache/d.bin", b"sc2")
        lrep = vfs.lean_run(self.ctx, entries=[], temp_dir=self.base / "tmp", runner_dir=None)
        ain("ShaderCache/d.bin", lrep["overwrite_routed"]["routed"])

    def test_g13b_g18_mirrors_blockers_esl_and_configs(self):
        mirrors = jl('[{"modid":100,"fileid":11,"archive_pattern":"Alpha.*","name":"A"},{"modid":100,"fileid":22,"name":"B"}]')
        ae(11, src.match_mirror_entry({"modid": 100, "fileid": 11}, mirrors, shared_modid=True)["fileid"])
        ae(11, src.match_mirror_entry({"modid": 100, "fileid": 99, "file_name": "Alpha-1.zip"}, mirrors, shared_modid=True)["fileid"])
        ae(None, src.match_mirror_entry({"modid": 100, "fileid": 99, "file_name": "Other.zip"}, mirrors, shared_modid=True))
        at(src.lint_mirror_pins()["ok"])
        af(src.lint_mirror_pins({"curated_entries": [{"name": "Bad", "preferred": True, "url": "https://evil.example/a.zip", "sha256": "123"}]}, {"mirrors": []})["ok"])
        for fn in ("bsarch.json", "texconv.json", "bodyslide.json", "dyndolod.json", "texgen.json"):
            at((ROOT / "config/tools" / fn).is_file(), fn)
        rules = rjson(ROOT / "config/modops-rules.json")
        at({"lighting", "grass", "combat-moveset", "npc-appearance-merger"} <= {g["group"] for g in rules["exclusive_groups"]})
        slots = rjson(ROOT / "config/renewal-slots.json")
        at({108069, 143617, 178468, 92919, 103083} <= set(slots["engine_fixes_toml_blocklist"]))
        at({"52768", "110071", "17975", "101747", "69659", "66117", "69941", "74184", "129618", "10176", "54177"} <= set(slots["blocked_modids"]))
        for bid in (52768, 110071, 17975, 101747, 69659, 66117, 69941, 74184, 129618, 10176, 54177):
            ae("BLOCKED_MOD", src.screen_candidate_quality({"name": f"Bad {bid}", "modid": bid}, []))
        at(src._is_light({"name": "M", "plugins": ["m.esp"], "description": "This plugin is ESL-flagged (ESPFE)."}))
        af(src._is_light({"name": "M", "plugins": ["m.esp"], "description": "Cannot be ESL flagged due to new cells."}))
        ex = [{"name": "NORDIC UI", "enabled": True}]
        cases = jl(
            '[[{"name":"EF Tweak","modid":108069},"ENGINE_FIXES_TOML_OVERRIDE"],'
            '[{"name":"EF Path","modid":99999,"file_paths":["SKSE/Plugins/EngineFixes.toml"]},"ENGINE_FIXES_TOML_OVERRIDE"],'
            '[{"name":"CS Legacy","modid":147616},"CS_1X_SUBSUMED"],'
            '[{"name":"VANTA","file_paths":["enbseries/effect.fx"]},"ENB_PRESET"],'
            '[{"name":"RegHack","file_paths":["5 Disable UAC.reg"]},"NON_MOD"],'
            '[{"name":"SrcOnly","file_paths":["main.cpp","PCH.h"]},"NON_MOD"],'
            '[{"name":"CheatTxt","file_paths":["godly.txt"],"summary":"Godly stats batch file"},"CHEAT_BAT_FILE"],'
            '[{"name":"EngStr","file_paths":["Strings/skyrim_english.strings"]},"CHT_OVERWRITE"],'
            '[{"name":"DeStr","file_paths":["Strings/foo_german.dlstrings"]},"CHT_OVERWRITE"],'
            '[{"name":"NoGrass","name":"Remove Grass"},"GRASS_BREAKER"],'
            '[{"name":"VanillaGrass","name":"Grass Precache for Skyrim Vanilla Grass","file_paths":["grass/a.cgid"]},"GRASS_BREAKER"],'
            '[{"name":"Rand","name":"Skyrim World Randomizer"},"STACK_BREAKER"],'
            '[{"name":"MenuMaid","file_paths":["scripts/ski_configmanager.pex"]},"UI_CONFLICT"],'
            '[{"name":"Ctrl","file_paths":["interface/controls/pc/controlmap.txt"]},"CONTROLMAP_CONFLICT"],'
            '[{"name":"QS","name":"Quick Save and Load Disabler"},"CONTROLMAP_CONFLICT"],'
            '[{"name":"MM","name":"TT Main Menus - Dark Fantasy"},"MAIN_MENU_CONFLICT"]]'
        )
        for cand, want in cases:
            ae(want, src.screen_candidate_quality(cand, ex, texture_tier="4K"), cand)
        ae(None, src.screen_candidate_quality({"name": "SSE Engine Fixes", "modid": 17230, "file_paths": ["SKSE/Plugins/EngineFixes.toml"]}, ex))
        ae(None, src.screen_candidate_quality({"name": "Clean Sword PBR", "file_paths": ["meshes/weapons/s.nif", "textures/s.dds"]}, ex))

    def test_q03_q04_q09_q11_q12_static_gates_and_wiring(self):
        put(self.pf("modlist.txt"), "+M1\n")
        put(self.mp("M1/M1_SWAP.ini"), "[Models]\nmeshes/a.nif|meshes/missing_bos.nif\nmeshes/b.nif|meshes/ok.nif\n")
        put(self.mp("M1/PBRTextureSets/bad.json"), "{not json")
        put(self.mp("M1/PBRTextureSets/tex.json"), json.dumps({"diffuse": "textures/pbr/miss.dds", "normal": "textures/pbr/ok_n.dds"}))
        put(self.mp("M1/sound/voice/m1.esp/male/bad_magic.fuz"), b"NOPE" + b"\x00" * 20)
        put(self.mp("M1/sound/voice/m1.esp/male/zero_lip.fuz"), b"FUZE" + struct.pack("<II", 1, 0) + b"audio")
        put(self.mp("M1/sound/voice/m1.esp/male/good.fuz"), b"FUZE" + struct.pack("<II", 1, 4) + b"LIPSaudio")
        put(self.mp("M1/sound/voice/m1.esp/dragon/roar.fuz"), b"FUZE" + struct.pack("<II", 1, 0) + b"audio")
        put(self.mp("M1/sound/fx/empty.wav"), b"")
        # Plugin with deleted ref 0x00000801, XTEL pointing to it with bad Z, adjacent LAND VHGT tear, QUST ALFR -> deleted ref, start-enabled QUST for SEQ
        del_r = _rec(b"REFR", 0x20, 0x00000801, _sub(b"NAME", struct.pack("<I", 0x10)))
        door_r = _rec(b"REFR", 0, 0x00000802, _sub(b"XTEL", struct.pack("<I3f", 0x00000801, 0.0, 0.0, -25000.0)))
        c0 = _rec(b"CELL", 0, 0x00000810, _sub(b"XCLC", struct.pack("<ii", 0, 0))) + _rec(b"LAND", 0, 0x00000811, _sub(b"VHGT", struct.pack("<f", 0.0) + b"\x00" * 1089))
        c1 = _rec(b"CELL", 0, 0x00000812, _sub(b"XCLC", struct.pack("<ii", 1, 0))) + _rec(b"LAND", 0, 0x00000813, _sub(b"VHGT", struct.pack("<f", 50.0) + b"\x00" * 1089))
        wrld = _grup(b"WRLD", 0, _rec(b"WRLD", 0, 0x00000800, b"") + _grup(0x00000800, 1, c0 + c1 + _grup(0x00000810, 6, _grup(0x00000810, 9, del_r + door_r))))
        qust = _grup(b"QUST", 0, _rec(b"QUST", 0, 0x00000820, _sub(b"DNAM", struct.pack("<H", 1)) + _sub(b"ALFR", struct.pack("<I", 0x00000801))))
        esp_p = self.mp("M1/M1.esp")
        put(esp_p, _esp(["Skyrim.esm"], wrld + qust))
        vis = {"m1.esp": {"name": "M1.esp", "path": esp_p}}
        gate = vfs.run_v1113_static_gates(self.ctx, ["M1.esp"], vis, {"meshes/ok.nif"}, {"textures/pbr/ok_n.dds"})
        af(gate["ok"])
        ae(1, len(gate["bos_missing"]))
        ae({"PBR_INVALID_JSON", "PBR_MISSING_DDS"}, {r["code"] for r in gate["pbr_issues"]})
        ae({"XTEL_DELETED_TARGET", "XTEL_INVALID_DEST"}, {r["code"] for r in gate["xtel_issues"]})
        ae(1, len(gate["land_seams"]))
        ae({"FUZ_BAD_HEADER", "FUZ_ZERO_LIP", "AUDIO_EMPTY_FILE"}, {r["code"] for r in gate["fuz_issues"]})
        ae(1, len(gate["quest_alias_issues"]))
        ain("M1.seq", gate["seq"]["seq_files"])
        rep_pbr = vfs.repair_pbr_jsons(gate["pbr_issues"], ctx=self.ctx)
        ae(2, len(rep_pbr["hidden"]))
        at((self.mp("M1/PBRTextureSets/bad.json.mohidden")).is_file())

    def test_g11b_maybe_vram_overlay_and_g14b_q07_finalscan(self):
        ae("SKIPPED", size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 24, "texture_tier": "4K"})["status"])
        ae("TEXCONV_NOT_INSTALLED", size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 8, "texture_tier": "2K"})["reason"])
        put(self.pf("modlist.txt"), "+BigTex\n")
        put(self.mp("BigTex/textures/a.dds"), _dds_hdr(4096, 4096) + b"\x00" * 64)
        tc = self.ctx.tools / "texconv/texconv.exe"
        put(tc, b"MZ")
        def fake_tc(cmd, **_kw):
            out_dir = Path(cmd[cmd.index("-o") + 1])
            put(out_dir / "a.dds", _dds_hdr(2048, 2048) + b"\x00" * 16)
            return subprocess.CompletedProcess(cmd, 0)
        res = size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 8, "texture_tier": "2K"}, run=fake_tc)
        ae(("BUILT", 1), (res["status"], len(res["converted"])))
        ain("+DBW_VRAM_Optimized_2K", rtxt(self.pf("modlist.txt")).splitlines())
        # G14b + Q07 PrismaUI
        put(self.mp("ModP/.modops-install.json"), json.dumps({"auto_defaulted_groups": [{"step": "S", "group": "G", "picked": "P"}]}))
        put(self.mp("ModP/PrismaUI/views/hud.html"), "<div>Inventory Options</div><span>龍破工坊</span>")
        sc = SimpleNamespace(ctx=self.ctx, enabled=["ModP"], winners={}, parsed=[], gaps=[], fill_record_winners={}, providers={}, runtime={})
        auto_d = fscan._fomod_auto_defaulted(sc)
        ae((1, "ModP"), (len(auto_d), auto_d[0]["mod"]))
        pv_bad = fscan._scan_prisma_views(sc, {"all": set("龍破")})
        ae((1, 1), (len(pv_bad["english_leaks"]), len(pv_bad["tofu_glyphs"])))
        pv_ok = fscan._scan_prisma_views(sc, {"all": set("龍破工坊")})
        ae(0, len(pv_ok["tofu_glyphs"]))

    def test_g17b_unified_single_pid_q06_luma_and_native_commands(self):
        self.ctx._go_report = {}
        ok = wq.run_go_game_unified(
            self.ctx, SimpleNamespace(), [],
            callbacks={
                "boot": lambda: {"status": "PASS", "pid": 4242},
                "world_stage": lambda pid: {"status": "PASS", "pid": pid, "interior_frames": {
                    "RiverwoodSleepingGiantInn": {"image": {"grid": [80.0] * 144, "mean_luma": 80.0}},
                    "BleakFallsBarrow01": {"image": {"grid": [60.0] * 144, "mean_luma": 60.0}},
                }},
                "tour_stage": lambda pid: {"status": "PASS", "pid": pid},
                "close": lambda pid: {"status": "PASS"},
            },
        )
        ae(("PASS", True, True), (ok["status"], ok["single_launch"]["single_launch_verified"], self.ctx._go_report["unified_session_done"]))
        ae("PASS", ok["interior_luma"]["status"])
        dark = wq.evaluate_interior_luma_stops({"BleakFallsBarrow01": {"image": {"grid": [10.0] * 144}}})
        clip = wq.evaluate_interior_luma_stops({"RiverwoodSleepingGiantInn": {"image": {"grid": [250.0] * 144}}})
        ae(("FAIL", "INTERIOR_LUMA_CRUSHED", "FAIL", "INTERIOR_HDR_CLIPPED"), (dark["status"], dark["reason"], clip["status"], clip["reason"]))
        at({"tpose_check", "door_walk", "check_quests"} <= set(wq.NativeQAControl.COMMANDS))
        # Verify gate_render_flicker wiring inside dispatch_auto_repairs
        dr = wq.dispatch_auto_repairs(self.ctx, {"status": "PASS", "frame_lumas": [20.0, 220.0, 20.0, 220.0, 20.0, 220.0]}, apply=False)
        ain("render_flicker", {f["failure_class"] for f in dr["diagnosis"]["findings"]})

    def test_g11b_g12b_hw_policy_autogen_and_toolpins(self):
        af("CS 2.0.6" in rtxt(ROOT / "tools/modops_hardware.py"))
        wjson(self.pf("modops-hardware-report.json"), {
            "gpu": {"vendor": "nvidia", "device_id": 0x2684, "vram_bytes": 24 * hw.GIB, "description": "RTX 4090"},
            "display": {"width": 3840, "height": 2160, "refresh_hz": 120}, "system": {"ram_bytes": 64 * hw.GIB},
        })
        p1 = hw.policy_for_ctx(self.ctx)
        at(p1 is hw.policy_for_ctx(self.ctx) and p1["vram_gb"] == 24 and p1["texture_tier"] == "4K")
        ae("High", autogen.choose_preset({}, 8, policy={"dyndolod_preset": "High"}))
        ae("Medium", autogen.choose_preset({}, 64, policy={"dyndolod_preset": "Medium"}))
        af(".resolve()" in rtxt(ROOT / "tools/modops_autogen.py"))
        import inspect
        af(".resolve()" in inspect.getsource(size.reclaim_retired_mods))
        at({"bsarch", "texconv"} <= set(tpins.TOOL_PINS))

    def test_q01_q08_q11_loggates_and_e4_wiring(self):
        skse_bad = "SKSE64 runtime: initialize\nplugin FooBar.dll (00000001) disabled, incompatible with current runtime version\n"
        r_bad = lg.gate_skse_load_failures(skse_bad)
        ae(("FAIL", "SKSE_DLL_LOAD_SKIP", ["FooBar.dll"]), (r_bad["status"], r_bad["reason"], r_bad["dlls"]))
        ae("PASS", lg.gate_skse_load_failures("SKSE64 runtime: initialize\nplugin ok.dll loaded correctly\n")["status"])
        tdr_hit = lg.probe_display_tdr_events(1700000000.0, runner=lambda _c: "Event[0]\n  Date: 2026-12-30T01:00:00Z\n  Event ID: 4101\n")
        tdr_old = lg.probe_display_tdr_events(1900000000.0, runner=lambda _c: "Event[0]\n  Date: 2026-12-30T01:00:00Z\n")
        ae(("FAIL", "DXGI_TDR_4101", "PASS"), (tdr_hit["status"], tdr_hit["reason"], tdr_old["status"]))
        hdr = "[2026-12-30 01:00:00] [info] Creating replacement animations for Skyrim.esm\n"
        oar_ok = hdr + "Loaded 12000 animations\n"
        oar_warn = hdr + "Loaded 50000 animations\n"
        oar_blk = hdr + "Total loaded animations: 61000\n"
        oar_35k = hdr + "Loaded 35000 animations\n"
        ae("PASS", lg.gate_oar(oar_ok, engine_fixes={"bAnimationLoadSignedCrash": True})["status"])
        ae(("WARN", False), (lg.gate_oar(oar_warn)["status"], lg.gate_oar(oar_warn)["blocking"]))
        ae(("FAIL", "OAR_ANIM_LIMIT_NEAR_65K"), (lg.gate_oar(oar_blk)["status"], lg.gate_oar(oar_blk)["reason"]))
        ae(("FAIL", "OAR_SIGNED_CRASH_UNPROTECTED"), (lg.gate_oar(oar_35k, engine_fixes={"bAnimationLoadSignedCrash": False})["status"],
            lg.gate_oar(oar_35k, engine_fixes={"bAnimationLoadSignedCrash": False})["reason"]))
        ae("PASS", lg.gate_oar(oar_35k, engine_fixes={"bAnimationLoadSignedCrash": True})["status"])
        ae(("FAIL", "SRD_OR_FUZRODOH_ERROR"), (lg.gate_audio_seq(self.ctx, have_seq=(), srd_log="FATAL error loading SRD")["status"],
            lg.gate_audio_seq(self.ctx, have_seq=(), srd_log="FATAL error loading SRD")["reason"]))
        ae("PASS", lg.gate_audio_seq(self.ctx, have_seq=(), srd_log="SRD loaded with 0 errors", fuz_log="ok")["status"])
        put(self.ini / "SKSE/skse64.log", skse_bad)
        put(self.ini / "SKSE/SoundRecordDistributor.log", "ERROR: hook failed\n")
        e4 = lg.evaluate_e4(self.ctx, 0)
        ae(("FAIL", "FAIL"), (e4["skse_load_failures"]["status"], e4["audio_seq"]["status"]))

    def test_q05_ui_viewport_and_q10_dxgi_nonlocal_bottleneck(self):
        put(self.mp("HudMod/SKSE/Plugins/TrueHUD.ini"), "[Bar]\nfPosX = 4200\nfPosY = 120\n")
        put(self.mp("HudMod/PrismaUI/views/p.css"), ".box { left: -20px; top: 50px; }\n")
        bad_vp = uiqa.lint_ui_viewport_bounds(self.mo2 / "mods", ["HudMod"], 3840, 2160)
        ae((False, 2), (bad_vp["ok"], len(bad_vp["violations"])))
        put(self.mp("HudMod/SKSE/Plugins/TrueHUD.ini"), "[Bar]\nfPosX = 100\nfPosY = 120\n")
        put(self.mp("HudMod/PrismaUI/views/p.css"), ".box { left: 10px; top: 50px; }\n")
        at(uiqa.lint_ui_viewport_bounds(self.mo2 / "mods", ["HudMod"], 3840, 2160)["ok"])
        frames = {"frames": 600, "seconds": 60.0, "median_fps": 60.0, "avg_fps": 60.0, "p1_low_fps": 45.0, "max_frame_ms": 22.0}
        # Legacy SimpleNamespace monitor without nonlocal_* attrs must still PASS!
        leg = cqa.evaluate_perf(frames, SimpleNamespace(baseline_mib=2000, peak_mib=6000, samples=5))
        ae(("PASS", "balanced"), (leg["status"], leg["bottleneck"]))
        # DXGI Non-Local Shared VRAM spill >= 1536 MiB must FAIL + bottleneck == gpu
        det = iter([{"nonlocal_usage_mib": 200, "local_budget_mib": 11000, "local_usage_mib": 5000},
                    {"nonlocal_usage_mib": 2100, "local_budget_mib": 11000, "local_usage_mib": 9800}])
        vm = cqa.VramMonitor(query=lambda: 5000, detail_query=lambda: next(det))
        vm.take_baseline()
        vm.sample()
        sp = cqa.evaluate_perf(frames, vm)
        ae(("FAIL", "PERF_VRAM_SHARED_SPILL", "gpu", 1900), (sp["status"], sp["reason"], sp["bottleneck"], sp["vram"]["nonlocal_delta_mib"]))
        # CPU hitch bottleneck classification
        cpu_r = cqa.evaluate_perf({**frames, "p1_low_fps": 20.0, "max_frame_ms": 140.0}, SimpleNamespace(baseline_mib=2000, peak_mib=4000, samples=5))
        ae("cpu", cpu_r["bottleneck"])
        # Bonus Layer-1 ESL-flaggable projection inside scale_ceiling_report
        cat = {"scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 10000}, "entries": []}
        rep_l1 = size.scale_ceiling_report(self.ctx, cat, compact_audit={"potential_slots_freed": 2, "layer1_slots_freed": 6}, live_capacity={"full": 250, "light": 100})
        ae(8, rep_l1["compactable_full_slots_freed"])


if __name__ == "__main__":
    unittest.main()
