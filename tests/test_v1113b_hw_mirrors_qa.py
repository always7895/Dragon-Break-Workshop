import json, os, struct, subprocess, tempfile, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, ae, af, ain, at, md, po, put, rjson, rtxt, wjson
import modops_autogen as autogen, modops_combat_qa as cqa, modops_finalscan as fscan, modops_hardware as hw
import modops_loggates as lg, modops_size as size, modops_sources as src, modops_toolpins as tpins
import modops_uiqa as uiqa, modops_vfs_engine as vfs, modops_worldqa as wq
import modops_models as _mm_mod
_REAL_DETECT = _mm_mod.detect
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


def _build_ess(pv, sc, *, sentinel=False, truncate=None, comp=1):
    w = lambda s: struct.pack("<H", len(s)) + s
    hdr = struct.pack("<II", 12, 1) + w(b"Hero") + struct.pack("<I", 1) + w(b"Riverwood") + w(b"00.01") + w(b"Nord")
    hdr += struct.pack("<HffQIIH", 0, 0.0, 1.0, 0, 1, 1, comp)
    pinfo = struct.pack("<B", 1) + w(b"Skyrim.esm") + struct.pack("<H", 0)
    s_hdr, ix = (struct.pack("<HI", pv, sc), 4) if pv >= 6 else (struct.pack("<HHI", pv, 0xFFFF, sc), 4) if sentinel else (struct.pack("<HH", pv, sc), 2)
    idx = struct.pack("<I" if ix == 4 else "<H", 1)
    pap = s_hdr + b"".join(w(f"s{i}".encode()) for i in range(sc))
    pap += struct.pack("<I", 1) + idx + idx + struct.pack("<I", 0)
    pap += struct.pack("<I", 1) + (b"\x00" * 8) + idx + (b"\x00" * 8) + struct.pack("<I", 0)
    pap += struct.pack("<I", 0) + struct.pack("<I", 0) + struct.pack("<I", 2) + (b"\x00" * 18)
    if truncate == "hdr":
        pap = pap[:5]
    elif truncate == "mid":
        pap = pap[:-4]
    tbl = struct.pack("<II", 1001, len(pap)) + pap
    bo = 17 + len(hdr) + 4
    g3 = bo + 5 + len(pinfo) + 100
    flt = [0] * 25
    flt[5], flt[8] = g3, 1
    body = struct.pack("<BI", 78, len(pinfo)) + pinfo + struct.pack("<25I", *flt) + tbl
    head = b"TESV_SAVEGAME" + struct.pack("<I", len(hdr)) + hdr + b"\x00\x00\x00\x00"
    if comp == 0:
        return head + body
    zbody = zlib.compress(body)
    return head + struct.pack("<II", len(body), len(zbody)) + zbody


def _dds_hdr(w, h):
    b = bytearray(128)
    b[0:4] = b"DDS "
    struct.pack_into("<IIII", b, 4, 124, 0x1007, h, w)
    struct.pack_into("<II", b, 76, 32, 4)
    b[84:88] = b"DXT1"
    return bytes(b)


def _bsa_one(rel, payload=b"x"):
    folder, fname = rel.rsplit("/", 1)
    ef, fn = folder.encode() + b"\0", fname.encode() + b"\0"
    foff, doff = 60 + len(fn), 77 + len(ef) + len(fn)
    return (struct.pack("<4s8IQIIQ", b"BSA\0", 105, 36, 3, 1, 1, len(ef), len(fn), 0, 0, 1, 0, foff)
            + bytes([len(ef)]) + ef + struct.pack("<QII", 0, len(payload), doff) + fn + payload)


class TrackBCoordTests(FakeMO2, unittest.TestCase):
    def test_ess_papyrus_pv6_legacy_and_uncompressed_parsing(self):
        cases = (("pv6.ess", 6, 3, {}), ("pv5.ess", 5, 2, {}), ("pv5s.ess", 5, 2, {"sentinel": True}),
                 ("pv0.ess", 6, 2, {"comp": 0}), ("badh.ess", 6, 3, {"truncate": "hdr"}),
                 ("badm.ess", 6, 3, {"truncate": "mid"}), ("badc.ess", 6, 2, {"comp": 3}))
        out = {}
        for fn, pv, sc, kw in cases:
            p = self.base / fn
            put(p, _build_ess(pv, sc, **kw))
            out[fn] = vfs.save_details(p)
        for fn, want in (("pv6.ess", (True, 6, 3, 1, 1, 2)), ("pv5.ess", (True, 5, 2, 1, 1, 2)),
                         ("pv5s.ess", (True, 5, 2, 1, 1, 2)), ("pv0.ess", (True, 6, 2, 1, 1, 2))):
            r = out[fn]
            ae(want, (r["verified"], r["papyrus"]["version"], r["papyrus"]["strings"],
                r["papyrus"]["scripts"], r["papyrus"]["instances"], r["papyrus"]["active_scripts"]), fn)
        for fn in ("badh.ess", "badm.ess", "badc.ess"):
            af(out[fn]["verified"], fn)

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
        ae(("VFS_UNCHANGED", r1["vfs_fingerprint"], "COMPLETE", 0, 0),
           (r2["cache_status"], r2["vfs_fingerprint"], r2["status"], r2["purple_count"], r2["missing_count"]))
        self.mp("TexMod/textures/x/a.dds").unlink()
        r3 = vfs.texture_qa(self.ctx, entries, cache_path=cache, skip_if_unchanged=True)
        ae((1, "UPDATED", True), (r3["missing_count"], r3["cache_status"], r3["vfs_fingerprint"] != r1["vfs_fingerprint"]))
        with po(vfs, "texture_slots", se=AssertionError("should preserve cached failure")):
            r4 = vfs.texture_qa(self.ctx, entries, cache_path=cache, skip_if_unchanged=True)
        ae((True, 1), (r4["cache_status"] in ("VFS_UNCHANGED", "UNCHANGED"), r4["missing_count"]))
        put(self.mp("TexMod/SKSE/Plugins/a.ini"), "k=1\n")
        fp_ini = vfs.texture_qa(self.ctx, entries, cache_path=cache, skip_if_unchanged=True)["vfs_fingerprint"]
        at(fp_ini != r3["vfs_fingerprint"])
        put(self.pf("modlist.txt"), "-TexMod\n")
        r5 = vfs.texture_qa(self.ctx, entries, cache_path=cache, skip_if_unchanged=True)
        ae(("UPDATED", 0, True), (r5["cache_status"], r5["missing_count"], r5["vfs_fingerprint"] != fp_ini))

    def test_g16_overwrite_runtime_routing_and_sseedit_backups(self):
        put(self.pf("modlist.txt"), "# header\n+BaseMod\n")
        ow_files = ("ShaderCache/a.bin", "CellOffsets/b.bin", "SKSE/Plugins/FasterFileCopy_cache/c.decomp", "SSEEdit Backups/x.esp.bak")
        for rel in ow_files:
            put(self.mo2 / "overwrite" / rel, b"dat")
        dry = vfs.quarantine(self.ctx, [], dry_run=True)
        ae(([], [], True, False, "# header\n+BaseMod\n"), (dry["routed"], dry["backed_up"],
            (self.mo2 / "overwrite/ShaderCache/a.bin").is_file(), self.mp(vfs.RUNTIME_OUTPUT_MOD).exists(), rtxt(self.pf("modlist.txt"))))
        res = vfs.quarantine(self.ctx, [])
        ae((3, 1, False), (len(res["routed"]), len(res["backed_up"]), any((self.mo2 / "overwrite").rglob("*.*"))))
        rt = self.mp(vfs.RUNTIME_OUTPUT_MOD)
        at((rt / "ShaderCache/a.bin").is_file() and (rt / "CellOffsets/b.bin").is_file()
           and (rt / "SKSE/Plugins/FasterFileCopy_cache/c.decomp").is_file()
           and (self.mo2 / "modops/backups/sseedit-backups/x.esp.bak").is_file()
           and not self.mp(vfs.OW_QUARANTINE_MOD).exists())
        put(self.mo2 / "overwrite/ShaderCache/d.bin", b"sc2")
        lrep = vfs.lean_run(self.ctx, entries=[], temp_dir=self.base / "tmp", runner_dir=None)
        ae((["ShaderCache/d.bin"], 1, False), (lrep["overwrite_routed"]["routed"],
            rtxt(self.pf("modlist.txt")).splitlines().count("+" + vfs.RUNTIME_OUTPUT_MOD), (self.mo2 / "overwrite/ShaderCache/d.bin").exists()))
        put(self.mo2 / "overwrite/Data/SKSE/Plugins/sub/stray.ini", b"[S]\nk=1\n")
        q2 = vfs.quarantine(self.ctx, [])
        at(bool(q2["moved"]) and not (self.mo2 / "overwrite/Data/SKSE/Plugins/sub/stray.ini").exists()
           and (self.mp(vfs.OW_QUARANTINE_MOD) / "Data/SKSE/Plugins/sub/stray.ini").is_file())

    def test_g13b_g18_mirrors_blockers_esl_and_configs(self):
        mirrors = jl('[{"modid":100,"fileid":11,"archive_pattern":"^Alpha.*","name":"A"},{"modid":100,"fileid":22,"name":"B"},'
                     '{"modid":100,"archive_pattern":"^Gamma.*\\\\.zip$","name":"G"},{"modid":200,"name":"Solo"}]')
        ae(11, src.match_mirror_entry({"modid": 100, "fileid": 11}, mirrors, shared_modid=True)["fileid"])
        ae(22, src.match_mirror_entry({"modid": 100, "fileid": 22}, mirrors, shared_modid=True)["fileid"])
        ae(None, src.match_mirror_entry({"modid": 100, "fileid": 99, "file_name": "Alpha-1.zip"}, mirrors, shared_modid=True))
        ae("G", src.match_mirror_entry({"modid": 100, "file_name": "Display Name", "archive": "Gamma-2.zip"}, mirrors, shared_modid=True)["name"])
        ae(None, src.match_mirror_entry({"modid": 100, "file_name": "Patch_Alpha-1.zip"}, mirrors, shared_modid=True))
        ae("Solo", src.match_mirror_entry({"modid": 200}, mirrors, shared_modid=False)["name"])
        nm_m = jl('[{"name":"SKSE64","archive_pattern":"skse64_2_02_06\\\\.7z","url":"u1"},{"name":"SKSE64","archive_pattern":"skse64_2_02_07\\\\.7z","url":"u2"},'
                  '{"modid":17230,"fileid":510000,"name":"SSE Engine Fixes","url":"u3"}]')
        ae((None, "u2", None), (
            src.match_mirror_entry({"name": "SKSE64 2.2.8", "archive": "skse64_2_02_08.7z"}, nm_m),
            src.match_mirror_entry({"name": "SKSE64 2.2.7", "archive": "skse64_2_02_07.7z"}, nm_m)["url"],
            src.match_mirror_entry({"name": "SSE Engine Fixes", "archive": "part2.zip"}, nm_m)))
        b_rx = src.lint_mirror_pins({"curated_entries": [{"name": "R", "url": "https://github.com/o/r/releases/download/v1/a.zip", "sha256": "a" * 64, "archive_pattern": "[bad"}]}, {"mirrors": []})
        at(not b_rx["ok"] and any("invalid_archive_pattern" in e["issues"] for e in b_rx["errors"]))
        at(src.lint_mirror_pins()["ok"])
        ok_h = "a" * 64
        b_host = src.lint_mirror_pins({"curated_entries": [{"name": "H", "preferred": True, "url": "https://evil.example/a.zip", "sha256": ok_h}]}, {"mirrors": []})
        b_sha = src.lint_mirror_pins({"curated_entries": [{"name": "S", "preferred": True, "url": "https://github.com/o/r/releases/download/v1/a.zip", "sha256": "123"}]}, {"mirrors": []})
        b_miss = src.lint_mirror_pins({"curated_entries": [{"name": "M", "preferred": True}]}, {"mirrors": []})
        ae((False, False, False), (b_host["ok"], b_sha["ok"], b_miss["ok"]))
        at(any("invalid_or_disallowed_url" in e["issues"] for e in b_host["errors"])
           and any("invalid_sha256" in e["issues"] for e in b_sha["errors"])
           and any("invalid_or_disallowed_url" in e["issues"] for e in b_miss["errors"]))
        for fn in ("bsarch.json", "texconv.json", "bodyslide.json", "dyndolod.json", "texgen.json"):
            doc = rjson(ROOT / "config/tools" / fn)
            at(isinstance(doc, dict) and bool(doc.get("pin", {}).get("sha256")), fn)
        rules = {g["group"]: g for g in rjson(ROOT / "config/modops-rules.json")["exclusive_groups"]}
        for grp in ("lighting", "grass", "combat-moveset", "npc-appearance-merger"):
            at(grp in rules and "match_words" in rules[grp] and "category_words" in rules[grp], grp)
        at(157055 in rules["npc-appearance-merger"]["modids"] and 109131 not in rules["npc-appearance-merger"]["modids"]
           and 59247 not in rules["combat-moveset"]["modids"] and 55464 not in rules["lighting"]["modids"])
        slots = rjson(ROOT / "config/renewal-slots.json")
        at({108069, 143617, 178468, 92919, 103083} <= set(slots["engine_fixes_toml_blocklist"]))
        live_bad = (52768, 110071, 17975, 101747, 69659, 66117, 69941, 74184, 129618, 10176, 54177, 108460, 48033, 17403, 787, 133758)
        at({str(i) for i in live_bad} <= set(slots["blocked_modids"]))
        for bid in live_bad:
            ae("BLOCKED_MOD", src.screen_candidate_quality({"name": f"Bad {bid}", "modid": bid}, []))
        at(src._is_light({"name": "M", "plugins": ["m.esp"], "description": "This plugin is ESL-flagged (ESPFE)."}))
        for desc in ("Cannot be ESL flagged due to new cells.", "This plugin is NOT ESL-flagged.", "Do not compact or ESL-flag (ESPFE) this plugin."):
            af(src._is_light({"name": "M", "plugins": ["m.esp"], "description": desc}), desc)
        ex = [{"name": "NORDIC UI", "enabled": True}, {"name": "TrueHUD", "enabled": True}]
        cases = jl(
            '[[{"name":"EF Tweak","modid":"108069"},"ENGINE_FIXES_TOML_OVERRIDE"],'
            '[{"name":"EF Path","modid":99999,"file_paths":["00 Core\\\\SKSE\\\\Plugins\\\\EngineFixes.toml"]},"ENGINE_FIXES_TOML_OVERRIDE"],'
            '[{"name":"EF Root","modid":99998,"file_paths":["EngineFixes.toml"]},"ENGINE_FIXES_TOML_OVERRIDE"],'
            '[{"name":"CS Legacy","modid":147616},"CS_1X_SUBSUMED"],'
            '[{"name":"VANTA","file_paths":["enbseries/effect.fx"]},"ENB_PRESET"],'
            '[{"name":"RegHack","file_paths":["5 Disable UAC.reg"]},"NON_MOD"],'
            '[{"name":"SrcOnly","file_paths":["main.cpp","PCH.h"]},"NON_MOD"],'
            '[{"name":"CheatTxt","file_paths":["godly.txt"],"summary":"Godly stats batch file"},"CHEAT_BAT_FILE"],'
            '[{"name":"EngStr","file_paths":["Strings/skyrim_english.strings"],"summary":"Chinese translation available separately"},"CHT_OVERWRITE"],'
            '[{"name":"DeStr","file_paths":["Strings/foo_german.dlstrings"]},"CHT_OVERWRITE"],'
            '[{"name":"Remove Grass"},"GRASS_BREAKER"],'
            '[{"name":"GrassCache","file_paths":["grass/a.cgid"]},"GRASS_BREAKER"],'
            '[{"name":"Skyrim World Randomizer"},"STACK_BREAKER"],'
            '[{"name":"MenuMaid","file_paths":["scripts/ski_configmanager.pex"]},"UI_CONFLICT"],'
            '[{"name":"Ctrl","file_paths":["Data\\\\Interface\\\\Controls\\\\PC\\\\ControlMap.txt"]},"CONTROLMAP_CONFLICT"],'
            '[{"name":"Quick Save and Load Disabler"},"CONTROLMAP_CONFLICT"],'
            '[{"name":"TT Main Menus - Dark Fantasy"},"MAIN_MENU_CONFLICT"],'
            '[{"name":"RawSkel","modid":99997,"file_paths":["meshes/actors/character/character assets/skeleton.nif"]},"SKELETON_OVERWRITE"]]'
        )
        for cand, want in cases:
            ae(want, src.screen_candidate_quality(cand, ex, texture_tier="4K"), cand)
        clean_cands = (
            {"name": "SSE Engine Fixes", "modid": 17230, "file_paths": ["SKSE/Plugins/EngineFixes.toml"]},
            {"name": "SkyUI", "modid": 12604, "file_paths": ["scripts/ski_configmanager.pex"]},
            {"name": "SkyHUD", "modid": 463, "file_paths": ["Interface/skyhud/skyhud.txt"]},
            {"name": "XPMSSE", "modid": 1988, "file_paths": ["meshes/actors/character/character assets/skeleton.nif"]},
            {"name": "CHT Strings", "file_paths": ["Strings/foo_tchinese.strings", "Strings/foo_chinese.dlstrings"]},
            {"name": "DLL Plus Src", "file_paths": ["SKSE/Plugins/x.dll", "src/main.cpp"]},
            {"name": "Skoglendi - A Grass Mod", "file_paths": ["meshes/landscape/grass/g.nif"]},
            {"name": "Clean Sword PBR", "file_paths": ["meshes/weapons/s.nif", "textures/s.dds", "readme.txt"], "summary": "batch of 4K textures"},
        )
        for cand in clean_cands:
            ae(None, src.screen_candidate_quality(cand, ex), cand)

    def test_q03_q04_q09_q11_q12_static_gates_and_wiring(self):
        put(self.pf("modlist.txt"), "+M1\n")
        put(self.mp("M1/M1_SWAP.ini"), "[Models]\nmeshes/a.nif|meshes/missing_bos.nif\nmeshes/b.nif|meshes/ok.nif\n")
        put(self.mp("M1/PBRTextureSets/bad.json"), "{not json")
        put(self.mp("M1/PBRTextureSets/tex.json"), json.dumps({
            "match_diffuse": "ignored_filter.dds", "diffuse": "textures/pbr/miss.dds", "normal": "textures/pbr/ok_n.dds", "texture": "pbr/glob_*.dds"}))
        put(self.mp("M1/sound/voice/m1.esp/male/bad_magic.fuz"), b"NOPE" + b"\x00" * 20)
        put(self.mp("M1/sound/voice/m1.esp/male/zero_lip.fuz"), b"FUZE" + struct.pack("<II", 1, 0) + b"audio")
        put(self.mp("M1/sound/voice/m1.esp/male/good.fuz"), b"FUZE" + struct.pack("<II", 1, 4) + b"LIPSaudio")
        put(self.mp("M1/sound/voice/m1.esp/dragon/roar.fuz"), b"FUZE" + struct.pack("<II", 1, 0) + b"audio")
        put(self.mp("M1/sound/voice/dragonborn.esm/maleeventoned/human_zero.fuz"), b"FUZE" + struct.pack("<II", 1, 0) + b"audio")
        put(self.mp("M1/sound/fx/empty.wav"), b"")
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
        ae((1, {"PBR_INVALID_JSON", "PBR_MISSING_DDS"}, {"XTEL_DELETED_TARGET", "XTEL_INVALID_DEST"}, 1, 1),
           (len(gate["bos_missing"]), {r["code"] for r in gate["pbr_issues"]}, {r["code"] for r in gate["xtel_issues"]},
            len(gate["land_seams"]), len(gate["quest_alias_issues"])))
        ae((4, {("sound/voice/m1.esp/male/bad_magic.fuz", "FUZ_BAD_HEADER"),
                ("sound/voice/m1.esp/male/zero_lip.fuz", "FUZ_ZERO_LIP"),
                ("sound/voice/dragonborn.esm/maleeventoned/human_zero.fuz", "FUZ_ZERO_LIP"),
                ("sound/fx/empty.wav", "AUDIO_EMPTY_FILE")}),
           (len(gate["fuz_issues"]), {(r["file"], r["code"]) for r in gate["fuz_issues"]}))
        gate_empty = vfs.run_v1113_static_gates(self.ctx, [], {}, set(), set())
        at(not gate_empty["ok"] and bool(gate_empty["bos_missing"]) and bool(gate_empty["pbr_issues"]))
        ain("M1.seq", gate["seq"]["seq_files"])
        rep_pbr = vfs.repair_pbr_jsons(gate["pbr_issues"], ctx=self.ctx)
        ae(2, len(rep_pbr["hidden"]))
        at(self.mp("M1/PBRTextureSets/bad.json.mohidden").is_file() and self.mp("M1/PBRTextureSets/tex.json.mohidden").is_file()
           and not self.mp("M1/PBRTextureSets/bad.json").exists() and not self.mp("M1/PBRTextureSets/tex.json").exists())
        # Vanilla Data/Skyrim - *.bsa & overwrite/*.bsa satisfy auto-collected PBR/BOS without auditing Data/*.bsa audio
        put(self.pf("modlist.txt"), "+M2\n")
        put(self.mp("M2/M2_SWAP.ini"), "[Models]\nmeshes/a.nif|meshes/ow_ok.nif\n")
        put(self.mp("M2/PBRTextureSets/van.json"), json.dumps({"diffuse": "textures/pbr/van.dds"}))
        put(self.game / "Data/Skyrim - Textures0.bsa", _bsa_one("textures/pbr/van.dds"))
        put(self.game / "Data/Skyrim - Sounds.bsa", _bsa_one("sound/fx/van_zero.wav", b""))
        put(self.mo2 / "overwrite/M2.bsa", _bsa_one("meshes/ow_ok.nif"))
        g_van = vfs.run_v1113_static_gates(self.ctx, ["M2.esp"], {})
        ae(([], [], []), (g_van["pbr_issues"], g_van["bos_missing"], g_van["fuz_issues"]))

    def test_g11b_maybe_vram_overlay_and_g14b_q07_finalscan(self):
        ae("SKIPPED", size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 24, "texture_tier": "4K"})["status"])
        ae("TEXCONV_NOT_INSTALLED", size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 8, "texture_tier": "2K"})["reason"])
        put(self.pf("modlist.txt"), "+BigTex\n")
        put(self.mp("BigTex/textures/a.dds"), _dds_hdr(4096, 4096) + b"\x00" * 64)
        tc = self.ctx.tools / "texconv/texconv.exe"
        put(tc, b"MZ_UNPINNED")
        def fake_tc(cmd, **_kw):
            ae(("2048", "2048"), (cmd[cmd.index("-w") + 1], cmd[cmd.index("-h") + 1]))
            out_dir = Path(cmd[cmd.index("-o") + 1])
            put(out_dir / Path(cmd[-1]).name, _dds_hdr(2048, 2048) + b"\x00" * 16)
            return subprocess.CompletedProcess(cmd, 0)
        with self.assertRaisesRegex(ValueError, "TEXCONV_PIN_MISMATCH"):
            size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 8, "texture_tier": "2K"}, run=fake_tc)
        for bad_p in (frozenset(), "", []):
            with self.assertRaisesRegex(ValueError, "TEXCONV_PIN_MISMATCH"):
                size.build_vram_texture_overlay(self.ctx, tier="2K", texconv_exe=tc, run=fake_tc, pinned_sha256=bad_p)
        put(self.pf("modlist.txt"), "# header\n+BigTex\n-DBW_VRAM_Optimized_2K\n+DBW_VRAM_Optimized_2K\n")
        res = size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 8, "texture_tier": "2K"}, run=fake_tc, texconv_exe=tc)
        ml_lines = rtxt(self.pf("modlist.txt")).splitlines()
        ae(("BUILT", 1, True, 1), (res["status"], len(res["converted"]), self.mp("DBW_VRAM_Optimized_2K/textures/a.dds").is_file(),
            ml_lines.count("+DBW_VRAM_Optimized_2K")))
        at(ml_lines.index("+DBW_VRAM_Optimized_2K") < ml_lines.index("+BigTex"))
        size.maybe_build_vram_overlay(self.ctx, {"vram_gb": 24, "texture_tier": "4K"})
        ain("-DBW_VRAM_Optimized_2K", rtxt(self.pf("modlist.txt")).splitlines())
        # G14b + Q07 PrismaUI (public verify_final_winners + inline <script> + PUA/emoji + locale skip)
        put(self.pf("modlist.txt"), "+ModP\n")
        put(self.pf("plugins.txt"), "*Skyrim.esm\n")
        put(self.mp("ModP/.modops-install.json"), json.dumps({"auto_defaulted_groups": [{"step": "S", "group": "G", "picked": "P"}]}))
        put(self.mp("ModP/PrismaUI/views/hud.html"), "<!-- Hidden Comment --><div>Inventory Options</div><span>龍破工坊\ue001🔍</span><script>const t = {label: \"Don't Quit\"};</script>")
        put(self.mp("ModP/PrismaUI/views/locales/en.json"), json.dumps({"ok": "Cancel Settings"}))
        put(self.mp("ModP/PrismaUI/views/locales/zh-TW.json"), json.dumps({"ok": "取消設定", "leak": "Apply Changes", "miss": "龍破工坊"}))
        put(self.mp("ModP/PrismaUI/views/i18n/en.json"), json.dumps({"ok": "Hidden English"}))
        put(self.mp("ModP/PrismaUI/views/i18n/zh-tw.json"), json.dumps({"ok": "開啟選單", "leak2": "Reset Defaults"}))
        sc = SimpleNamespace(ctx=self.ctx, enabled=["ModP"], winners={}, parsed=[], gaps=[], fill_record_winners={}, providers={}, runtime={})
        rep = fscan.verify_final_winners(self.ctx, scan=sc, glyphs=set("龍破取消設定開啟選單"))
        ae((False, 1, "ModP", {"工", "坊"}), (rep["ok"], len(rep["fomod_auto_defaulted"]), rep["fomod_auto_defaulted"][0]["mod"],
            set("".join(x["missing"] for x in rep["prisma_views"]["tofu_glyphs"]))))
        leaks = rep["prisma_views"]["english_leaks"]
        at(any("Don't Quit" in x["text"] for x in leaks)
           and any(x["file"].endswith("locales/zh-tw.json") and "Apply Changes" in x["text"] for x in leaks)
           and any(x["file"].endswith("i18n/zh-tw.json") and "Reset Defaults" in x["text"] for x in leaks)
           and not any(x["text"] in ("Cancel Settings", "Hidden English") for x in leaks))
        at(any(x["file"].endswith("locales/zh-tw.json") for x in rep["prisma_views"]["tofu_glyphs"]))

    def test_g17b_unified_single_pid_q06_luma_and_native_commands(self):
        self.ctx._go_report = {}
        closed = []
        ok = wq.run_go_game_unified(
            self.ctx, SimpleNamespace(), [],
            callbacks={
                "boot": lambda: {"status": "PASS", "pid": 4242},
                "world_stage": lambda pid: {"status": "PASS", "pid": pid, "interior_frames": {
                    "RiverwoodSleepingGiantInn": {"image": {"grid": [80.0] * 144, "mean_luma": 80.0}},
                    "BleakFallsBarrow01": {"image": {"grid": [60.0] * 144, "mean_luma": 60.0}},
                }},
                "tour_stage": lambda pid: {"status": "PASS", "pid": pid},
                "close": lambda pid: closed.append(pid) or {"status": "PASS"},
            },
        )
        ae(("PASS", True, True, [4242], "PASS"), (ok["status"], ok["single_launch"]["single_launch_verified"],
            self.ctx._go_report["unified_session_done"], closed, ok["interior_luma"]["status"]))
        # PID drift must FAIL and close both PIDs
        c_pid = []
        drift = wq.run_go_game_unified(self.ctx, SimpleNamespace(), [], callbacks={
            "boot": lambda: {"status": "PASS", "pid": 4242},
            "world_stage": lambda pid: {"status": "PASS", "pid": pid},
            "tour_stage": lambda pid: {"status": "PASS", "pid": 9999},
            "close": lambda pid: c_pid.append(pid) or {"status": "PASS"},
        })
        ae(("FAIL", "SINGLE_PID_VIOLATION", False, {4242, 9999}),
           (drift["status"], drift["reason"], drift["single_launch"]["single_launch_verified"], set(c_pid)))
        # Boolean PID rejected without close(True), and *_stage kwargs + split interior_frames merge across stages
        c_bool = []
        b_res = wq.run_go_game_unified(self.ctx, boot=lambda: {"status": "PASS", "pid": 4242},
            world_stage=lambda p: {"status": "PASS", "pid": p, "interior_frames": {"RiverwoodSleepingGiantInn": {"image": {"grid": [80.0] * 144}}}},
            tour_stage=lambda p: {"status": "PASS", "pid": True, "interior_frames": {"BleakFallsBarrow01": {"image": {"grid": [70.0] * 144}}}},
            close=lambda p: c_bool.append(p) or {"status": "PASS"})
        ae(("FAIL", "SINGLE_PID_VIOLATION", [4242], "PASS"), (b_res["status"], b_res["reason"], c_bool, b_res["interior_luma"]["status"]))
        # Crushed interior luma inside world_stage rolls up to top-level FAIL + triggers close
        c_lum = []
        bad_l = wq.run_go_game_unified(self.ctx, SimpleNamespace(), [], callbacks={
            "boot": lambda: {"status": "PASS", "pid": 4242},
            "world_stage": lambda pid: {"status": "PASS", "pid": pid, "interior_frames": {
                "RiverwoodSleepingGiantInn": {"image": {"grid": [10.0] * 144}},
                "BleakFallsBarrow01": {"image": {"grid": [80.0] * 144}},
            }},
            "close": lambda pid: c_lum.append(pid) or {"status": "PASS"},
        })
        ae(("FAIL", [4242]), (bad_l["status"], c_lum))
        ain("interior_luma", {f["failure_class"] for f in bad_l["diagnosis"]["findings"]})
        # Raising stage still closes PID
        c_err = []
        wq.run_go_game_unified(self.ctx, SimpleNamespace(), [], callbacks={
            "boot": lambda: {"status": "PASS", "pid": 4242},
            "world_stage": lambda pid: (_ for _ in ()).throw(RuntimeError("boom")),
            "close": lambda pid: c_err.append(pid) or {"status": "PASS"},
        })
        ae([4242], c_err)
        dark = wq.evaluate_interior_luma_stops({"BleakFallsBarrow01": {"image": {"grid": [10.0] * 144}}})
        clip = wq.evaluate_interior_luma_stops({"RiverwoodSleepingGiantInn": {"image": {"grid": [250.0] * 144}}})
        ae(("FAIL", "INTERIOR_LUMA_CRUSHED", "FAIL", "INTERIOR_HDR_CLIPPED", "UNVERIFIED"),
           (dark["status"], dark["reason"], clip["status"], clip["reason"], wq.evaluate_interior_luma_stops({})["status"]))
        # NativeQAControl framing & non-string guard
        md(self.ini / "SKSE")
        cur_c = [""]
        def _ans(_):
            req = ctl.request_path.read_text("utf-8").strip().split()
            put(ctl.reply_for(req[0]), json.dumps({"schema": "modops.qa-control.v1", "request_id": req[0], "pid": 4242, "command": cur_c[0], "ok": True}))
        ctl = wq.NativeQAControl(self.ctx, 4242, sleep=_ans)
        for cmd in ("tpose_check", "door_walk", "check_quests"):
            cur_c[0] = cmd
            ae(True, ctl.request(cmd, timeout=2.0)["ok"])
        with self.assertRaises(wq.NativeQAError):
            ctl.request(None, timeout=0.5)
        for bad_id in (".", ".foo", "req1.", "a..b"):
            with self.assertRaises(wq.NativeQAError):
                ctl.reply_for(bad_id)
        dr = wq.dispatch_auto_repairs(self.ctx, {"status": "PASS", "frame_lumas": [20.0, 220.0, 20.0, 220.0, 20.0, 220.0]}, apply=False)
        ain("render_flicker", {f["failure_class"] for f in dr["diagnosis"]["findings"]})
        # world_qa branch: 0-launch, non-dict raw, and set-backed object bgt.game_pids
        self.ctx._go_launch_budget = SimpleNamespace(launch_attempts=0, game_pids=())
        with po(wq, "world_qa", rv={"status": "PASS"}):
            r0 = wq.run_go_game_unified(self.ctx, SimpleNamespace(), [])
        ae(("PASS", False), (r0["status"], r0["single_launch_verified"]))
        self.ctx._go_launch_budget = None
        with po(wq, "world_qa", rv="not_a_dict"):
            rnd = wq.run_go_game_unified(self.ctx, SimpleNamespace(), [])
        ae(("UNVERIFIED", False), (rnd["status"], rnd["single_launch_verified"]))
        self.ctx._go_launch_budget = SimpleNamespace(launch_attempts=1, game_pids={10, 20})
        with po(wq, "world_qa", rv={"status": "PASS"}):
            rmp = wq.run_go_game_unified(self.ctx, SimpleNamespace(), [])
        ae(("FAIL", "SINGLE_PID_VIOLATION", False), (rmp["status"], rmp["reason"], rmp["single_launch_verified"]))
        self.ctx._go_launch_budget = None

    def test_g11b_g12b_hw_policy_autogen_and_toolpins(self):
        wjson(self.pf("modops-hardware-report.json"), {
            "gpu": {"vendor": "NVIDIA", "device_id": 0x2684, "vram_bytes": 24 * hw.GIB, "description": "RTX 4090"},
            "display": {"width": 3840, "height": 2160, "refresh_hz": 120}, "system": {"ram_bytes": 64 * hw.GIB},
        })
        p1 = hw.policy_for_ctx(self.ctx)
        p1["vram_gb"] = 0
        p2 = hw.policy_for_ctx(self.ctx)
        ae((24, "4K"), (p2["vram_gb"], p2["texture_tier"]))
        p_low = hw.hardware_policy({"gpu": {"vendor": "nvidia", "vram_bytes": 10 * hw.GIB}, "display": {"width": 1920, "height": 1080},
            "system": {"ram_bytes": 16 * hw.GIB}}, scale_cfg={"low_ram_mod_cap": 1500})
        p_hi = hw.hardware_policy({"gpu": {"vendor": "nvidia", "vram_bytes": 20 * hw.GIB}, "display": {"width": 1920, "height": 1080},
            "system": {"ram_bytes": 16 * hw.GIB}})
        ae(("Medium", 1500, "Medium"), (p_low["dyndolod_preset"], p_low["mod_cap"], p_hi["dyndolod_preset"]))
        ae(("Medium", "High", "High", "Medium"), (autogen.choose_preset({}, 8, policy={"dyndolod_preset": "High"}),
            autogen.choose_preset({}, 64, policy={"dyndolod_preset": "High"}), autogen.choose_preset({}, None, policy={"dyndolod_preset": "High"}),
            autogen.choose_preset({}, 64, policy={"dyndolod_preset": "Medium"})))
        # Behavioral reclaim_retired_mods: real dir, traversal rejection, symlink protection
        wjson(self.pf(".modops-minimal-profile.json"), {"schema": "modops.minimal-profile.v1", "profile": self.ctx.profile})
        put(self.pf("modlist.txt"), "+KeepMod\n")
        wjson(self.ctx.catalogue, {"entries": [{"name": "KeepMod", "enabled": True}]})
        put(self.mp("OldMod/a.txt"), b"old")
        outside = self.base / "outside_dir"
        put(outside / "safe.txt", b"keep")
        rec_r = size.reclaim_retired_mods(self.ctx, ["OldMod", "../outside_dir"], dry_run=False, snapshot_fn=lambda: self.base / "snap")
        ae((["OldMod"], ["../outside_dir"], False, True), (rec_r["reclaimed_mods"], [x["mod"] for x in rec_r["refused"]],
            self.mp("OldMod").exists(), (outside / "safe.txt").is_file()))
        for tid in ("bsarch", "texconv"):
            shas = tpins.TOOL_PINS[tid]["sha256"]
            at(shas and all(len(h) == 64 for h in shas), tid)

    def test_q01_q08_q11_loggates_and_e4_wiring(self):
        skse_bad = "SKSE64 runtime: initialize\nplugin FooBar.dll (00000001) disabled, incompatible with current runtime version\n"
        r_bad = lg.gate_skse_load_failures(skse_bad)
        ae(("FAIL", "SKSE_DLL_LOAD_SKIP", ["FooBar.dll"]), (r_bad["status"], r_bad["reason"], r_bad["dlls"]))
        ae("PASS", lg.gate_skse_load_failures("SKSE64 runtime: initialize\nplugin ok.dll loaded correctly\n")["status"])
        xml_ev = "<Event><System><EventID>4101</EventID><TimeCreated SystemTime='2026-12-30T01:00:00.1234567Z'/></System></Event>"
        seen_cmds = []
        def _tdr(c):
            seen_cmds.append(c)
            return xml_ev
        tdr_hit = lg.probe_display_tdr_events(1700000000.0, runner=_tdr)
        tdr_old = lg.probe_display_tdr_events(1900000000.0, runner=_tdr)
        tdr_err = lg.probe_display_tdr_events(1700000000.0, runner=lambda _c: SimpleNamespace(returncode=1, stdout=""))
        tdr_bytes = lg.probe_display_tdr_events(1700000000.0, runner=lambda _c: SimpleNamespace(returncode=0, stdout=xml_ev.encode()))
        tdr_dict = lg.probe_display_tdr_events(1700000000.0, runner=lambda _c: {"returncode": 1, "stdout": ""})
        ae(("FAIL", "DXGI_TDR_4101", "PASS", "N/A", "FAIL", "N/A", True),
           (tdr_hit["status"], tdr_hit["reason"], tdr_old["status"], tdr_err["status"], tdr_bytes["status"], tdr_dict["status"], "/f:xml" in seen_cmds[0]))
        hdr = "[2026-12-30 01:00:00] [info] Creating replacement animations for Skyrim.esm\n"
        oar_ok, oar_warn, oar_blk, oar_35k = hdr + "Loaded 12000 animations\n", hdr + "Loaded 50000 animations\n", hdr + "Total loaded animations: 61000\n", hdr + "Loaded 35000 animations\n"
        ae(("PASS", "PASS"), (lg.gate_oar(oar_ok, engine_fixes={"bAnimationLoadSignedCrash": True})["status"],
            lg.gate_oar(oar_35k, engine_fixes={"Patches": {"AnimationLoadSignedCrash": True}})["status"]))
        ae(("WARN", False), (lg.gate_oar(oar_warn, engine_fixes={"bAnimationLoadSignedCrash": True})["status"],
            lg.gate_oar(oar_warn, engine_fixes={"bAnimationLoadSignedCrash": True})["blocking"]))
        for txt, ef in ((oar_warn, None), (oar_warn, {"bAnimationLoadSignedCrash": False}), (oar_35k, None), (oar_35k, {"bAnimationLoadSignedCrash": False})):
            r = lg.gate_oar(txt, engine_fixes=ef)
            ae(("FAIL", "OAR_SIGNED_CRASH_UNPROTECTED"), (r["status"], r["reason"]))
        ae(("FAIL", "OAR_ANIM_LIMIT_NEAR_65K", "PASS"), (lg.gate_oar(oar_blk)["status"], lg.gate_oar(oar_blk)["reason"],
            lg.gate_oar(oar_35k, engine_fixes={"bAnimationLoadSignedCrash": True})["status"]))
        ae(("FAIL", "SEQ_MISSING", "PASS", "FAIL", "SRD_OR_FUZRODOH_ERROR", "PASS"), (
            lg.gate_audio_seq(self.ctx, required_stems=("Q1",), have_seq=())["status"],
            lg.gate_audio_seq(self.ctx, required_stems=("Q1",), have_seq=())["reason"],
            lg.gate_audio_seq(self.ctx, required_stems=("Q1",), have_seq=("q1.seq",))["status"],
            lg.gate_audio_seq(self.ctx, have_seq=(), srd_log="FATAL error loading SRD")["status"],
            lg.gate_audio_seq(self.ctx, have_seq=(), srd_log="FATAL error loading SRD")["reason"],
            lg.gate_audio_seq(self.ctx, have_seq=(), srd_log="SRD loaded with 0 errors", fuz_log="ok")["status"]))
        ae(("PASS", "FAIL", "FAIL"), (
            lg.gate_audio_seq(self.ctx, required_stems=("Kaidan 2.1.1", "Kaidan 2.1.1.esp"), have_seq=("kaidan 2.1.1.seq",))["status"],
            lg.gate_audio_seq(self.ctx, required_stems=("Kaidan 2.1.1",), have_seq=("kaidan 2.1.seq",))["status"],
            lg.gate_audio_seq(self.ctx, required_stems=("MyMod.v2",), have_seq=("mymod.seq",))["status"]))
        put(self.ini / "SKSE/skse64.log", skse_bad)
        put(self.ini / "SKSE/SoundRecordDistributor.log", "ERROR: hook failed\n")
        ae("PASS", lg.gate_audio_seq(self.ctx, required_stems=(), have_seq=())["status"])
        e4 = lg.evaluate_e4(self.ctx, 1700000000.0, tdr_runner=_tdr)
        merged = lg.merge_e4({"status": "PASS", "blockers": []}, e4)
        ae(("UNVERIFIED", True, "FAIL", "FAIL", "FAIL"),
           (merged["status"], {"SKSE_DLL_LOAD_SKIP", "SRD_OR_FUZRODOH_ERROR", "DXGI_TDR_4101"} <= set(merged["blockers"]),
            e4["skse_load_failures"]["status"], e4["audio_seq"]["status"], e4["tdr"]["status"]))
        os.utime(self.ini / "SKSE/SoundRecordDistributor.log", (1600000000.0, 1600000000.0))
        ae("PASS", lg.gate_audio_seq(self.ctx, launched_at=1700000000.0)["status"])

    def test_q05_ui_viewport_and_q10_dxgi_nonlocal_bottleneck(self):
        put(self.mp("HudBase/SKSE/Plugins/TrueHUD.ini"), "[Bar]\n; fPosX = -50\nfPosX = 4200\nfPosY = 120\n")
        put(self.mp("HudBase/PrismaUI/views/p.css"), "/* left: -999px; */ .box { left: 120vw; right: 1400px; top: 50px; }\n")
        bad_vp = uiqa.lint_ui_viewport_bounds(self.mo2 / "mods", ["HudBase"], 1920, 1080)
        ae((False, 2, False), (bad_vp["ok"], len(bad_vp["violations"]), uiqa.lint_ui_viewport_bounds(self.mo2 / "mods")["ok"]))
        put(self.mp("HudPatch/SKSE/Plugins/TrueHUD.ini"), "[Bar]\nfPosX = 100\nfPosY = 120\n")
        put(self.mp("HudPatch/PrismaUI/views/p.css"), ".box { left: 10vw; right: 1400px; top: 50px; }\n")
        at(uiqa.lint_ui_viewport_bounds(self.mo2 / "mods", ["HudBase", "HudPatch"], 1920, 1080)["ok"])
        frames = {"frames": 600, "seconds": 60.0, "median_fps": 60.0, "avg_fps": 60.0, "p1_low_fps": 45.0, "max_frame_ms": 22.0}
        leg = cqa.evaluate_perf(frames, SimpleNamespace(baseline_mib=2000, peak_mib=6000, samples=5))
        ae(("PASS", "balanced"), (leg["status"], leg["bottleneck"]))
        det = iter([{"nonlocal_usage_mib": 200, "local_budget_mib": 11000, "local_usage_mib": 5000},
                    {"nonlocal_usage_mib": 2100, "local_budget_mib": 11000, "local_usage_mib": 9800},
                    {"nonlocal_usage_mib": 300, "local_budget_mib": 11000, "local_usage_mib": 6000}])
        vm = cqa.VramMonitor(query=lambda: 5000, detail_query=lambda: next(det))
        vm.take_baseline()
        vm.sample()
        vm.sample()
        sp = cqa.evaluate_perf(frames, vm)
        ae(("FAIL", "PERF_VRAM_SHARED_SPILL", "gpu", 1900), (sp["status"], sp["reason"], sp["bottleneck"], sp["vram"]["nonlocal_delta_mib"]))
        vm_np = cqa.VramMonitor(interval_s=0.01, pid_fn=lambda: None)
        with po(cqa, "dxgi_used_mib", 4000), po(cqa, "nvidia_smi_used_mib", 4000):
            vm_np.take_baseline()
            vm_np.start()
            vm_np.sample()
            vm_np.stop()
        ae((0, None, None), (vm_np.nonlocal_baseline_mib, vm_np.local_peak_mib, vm_np.nonlocal_peak_mib))
        cpu_r = cqa.evaluate_perf({**frames, "p1_low_fps": 20.0, "max_frame_ms": 140.0}, SimpleNamespace(baseline_mib=2000, peak_mib=4000, samples=5))
        ae("cpu", cpu_r["bottleneck"])
        cat = {"scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 10000}, "entries": []}
        ae(8, size.scale_ceiling_report(self.ctx, cat, compact_audit={"potential_slots_freed": 2, "layer1_slots_freed": 6},
            live_capacity={"full": 250, "light": 100})["compactable_full_slots_freed"])
        ae(3, size.scale_ceiling_report(self.ctx, cat, compact_audit={"potential_slots_freed": 2, "layer1_slots_freed": 6},
            live_capacity={"full": 250, "light": 3797})["compactable_full_slots_freed"])
        r_hi = size.scale_ceiling_report(self.ctx, cat, compact_audit={"potential_slots_freed": 0, "layer1_slots_freed": 50},
            live_capacity={"full": 180, "light": 3760})
        at(r_hi["steps_left"]["light_plugins"] >= 0)

    def test_hotfix2_autogen_path_dependents_and_conflict_patch_wrld_dedup(self):
        import modops_conflict_patch as cp
        ae("F(('a.esp', 2048))", repr(cp.F(("a.esp", 2048))))
        # 1. autogen_lod handles Path objects returned by lod_output_dependents without AttributeError
        dep_p = self.mp("LodDep/LodDep.esp")
        put(dep_p, _esp(["DynDOLOD.esm"], b""))
        put(self.mp("ModOps - CHT Fill/ModOps - CHT Fill - LodDep.esp"), _esp(["DynDOLOD.esm"], b""))
        put(self.pf("modlist.txt"), "+ModOps - CHT Fill\n+LodDep\n")
        put(self.pf("plugins.txt"), "*LodDep.esp\n*ModOps - CHT Fill - LodDep.esp\n")
        put(self.pf("loadorder.txt"), "LodDep.esp\nModOps - CHT Fill - LodDep.esp\n")
        deps = autogen.lod_output_dependents(self.ctx)
        at(all(isinstance(p, Path) for p in deps) and any(p.name == "LodDep.esp" for p in deps))
        tdir = self.base / "tools"
        for rel in ("texgen/TexGenx64.exe", "dyndolod/DynDOLODx64.exe", "xlodgen/xLODGenx64.exe"):
            put(tdir / rel, b"MZ")
        self.ctx.tools = tdir
        spec = {"automation": {"enabled": True, "presets": {"high": {}}, "tools": {}}}
        with po(autogen, "grass_lod_plan", False), \
                po(autogen, "lod_fingerprint", "fp1"), \
                po(autogen, "find_tool", tdir / "texgen/TexGenx64.exe"), \
                po(autogen, "ensure_xlodgen", tdir / "xlodgen/xLODGenx64.exe"), \
                po(autogen.toolpins, "require", tdir / "texgen/TexGenx64.exe"), \
                po(autogen, "stage_standalone_tool", tdir / "texgen/TexGenx64.exe"), \
                po(autogen, "write_grass_options", None), \
                po(autogen, "build_lod_tools", [{"key": k, "output_mod": k} for k in autogen.LOD_TOOL_ORDER]), \
                po(autogen, "resolve_output_mod", "TexGen Output"), \
                po(autogen, "register_fresh_output", None), \
                po(autogen, "lod_chain_state", {"complete": True}), \
                po(autogen, "_tool_due", ("fp", "")):
            res = autogen.autogen_lod(self.ctx, spec, autogen.default_hooks(self.ctx), snapshot=lambda *_: None, restore=lambda *_: None)
        ae("CURRENT", res["status"])
        # 2. conflict_patch: forwarded WRLD (with OFST) + exterior CELL in same worldspace deduplicates into 1 GRUP WRLD
        w_fid, c_fid = 0x00000800, 0x00000801
        w_base = _sub(b"EDID", b"TestWorld\x00") + _sub(b"FULL", b"Base\x00") + _sub(b"CNAM", struct.pack("<I", 0x810)) + _sub(b"NAM2", struct.pack("<I", 0x820)) + _sub(b"OFST", b"\x00" * 16)
        w_mod1 = _sub(b"EDID", b"TestWorld\x00") + _sub(b"FULL", b"Base\x00") + _sub(b"CNAM", struct.pack("<I", 0x811)) + _sub(b"NAM2", struct.pack("<I", 0x820)) + _sub(b"OFST", b"\x00" * 16)
        w_mod2 = _sub(b"EDID", b"TestWorld\x00") + _sub(b"FULL", b"Base\x00") + _sub(b"CNAM", struct.pack("<I", 0x810)) + _sub(b"NAM2", struct.pack("<I", 0x821)) + _sub(b"OFST", b"\x00" * 16)
        c_base = _sub(b"DATA", b"\x02\x00") + _sub(b"XCLC", struct.pack("<iiI", 0, 0, 0)) + _sub(b"XCCM", struct.pack("<I", 0x810)) + _sub(b"XCWT", struct.pack("<I", 0x830))
        c_mod1 = _sub(b"DATA", b"\x02\x00") + _sub(b"XCLC", struct.pack("<iiI", 0, 0, 0)) + _sub(b"XCCM", struct.pack("<I", 0x811)) + _sub(b"XCWT", struct.pack("<I", 0x830))
        c_mod2 = _sub(b"DATA", b"\x02\x00") + _sub(b"XCLC", struct.pack("<iiI", 0, 0, 0)) + _sub(b"XCCM", struct.pack("<I", 0x810)) + _sub(b"XCWT", struct.pack("<I", 0x831))
        def _wplug(masters, wbody, cbody, wf, cf_):
            cell_g = _grup(struct.pack("<hh", 0, 0), 4, _grup(struct.pack("<hh", 0, 0), 5, _rec(b"CELL", 0, cf_, cbody)))
            return _esp(masters, _grup(b"WRLD", 0, _rec(b"WRLD", 0, wf, wbody) + _grup(wf, 1, cell_g)))
        pdir = self.base / "cp_wrld"
        p_a, p_b, p_c = pdir / "Base.esm", pdir / "ModA.esp", pdir / "ModB.esp"
        put(p_a, _wplug([], w_base, c_base, w_fid, c_fid))
        put(p_b, _wplug(["Base.esm"], w_mod1, c_mod1, w_fid, c_fid))
        put(p_c, _wplug(["Base.esm"], w_mod2, c_mod2, w_fid, c_fid))
        vis = {n.casefold(): {"name": n, "path": p} for n, p in (("Base.esm", p_a), ("ModA.esp", p_b), ("ModB.esp", p_c))}
        order = ["Base.esm", "ModA.esp", "ModB.esp"]
        res_cp = cp.run(order, vis, set(), lambda _p: {"C.Climate"} if _p.casefold() == "moda.esp" else set())
        wrlds = [i for k, i in res_cp["items"] if k == "rec" and i["type"] == "WRLD"]
        cells = [i for k, i in res_cp["items"] if k == "rec" and i["type"] == "CELL"]
        at(len(wrlds) == 1 and len(cells) == 1 and cells[0]["world"]["built"] is wrlds[0] and "OFST" in wrlds[0]["changed"])
        raw, plan = cp.build_plugin(res_cp["parts"][0], order, vis, 1)
        out_p = pdir / plan["name"]
        put(out_p, raw)
        val = cp.validate_plugin(out_p, plan, order, vis, meta=res_cp["analysis"]["meta"], owner_type=res_cp["owner_type"])
        ae(2, val["records"])
        at(struct.pack("<I", 0x811) in raw and struct.pack("<I", 0x821) in raw and b"OFST" not in raw)
        # Cross-partition check: CELL-only part carries both forwarded WRLD CNAM (0x811) and NAM2 (0x821)
        raw2, plan2 = cp.build_plugin([("rec", cells[0])], order, vis, 2)
        out_p2 = pdir / plan2["name"]
        put(out_p2, raw2)
        val2 = cp.validate_plugin(out_p2, plan2, order, vis, meta=res_cp["analysis"]["meta"], owner_type=res_cp["owner_type"])
        ae(2, val2["records"])
        at(struct.pack("<I", 0x811) in raw2 and struct.pack("<I", 0x821) in raw2 and b"OFST" not in raw2)
        # Negative check: WRLD without OFST must NOT mark OFST in changed
        p_a2, p_b2, p_c2 = pdir / "Base2.esm", pdir / "ModA2.esp", pdir / "ModB2.esp"
        strip_ofst = lambda b: b[:-22]
        put(p_a2, _wplug([], strip_ofst(w_base), c_base, w_fid, c_fid))
        put(p_b2, _wplug(["Base2.esm"], strip_ofst(w_mod1), c_mod1, w_fid, c_fid))
        put(p_c2, _wplug(["Base2.esm"], strip_ofst(w_mod2), c_mod2, w_fid, c_fid))
        vis2 = {n.casefold(): {"name": n, "path": p} for n, p in (("Base2.esm", p_a2), ("ModA2.esp", p_b2), ("ModB2.esp", p_c2))}
        res_no = cp.run(["Base2.esm", "ModA2.esp", "ModB2.esp"], vis2, set(), lambda _p: {"C.Climate"} if _p.casefold() == "moda2.esp" else set())
        wrlds_no = [i for k, i in res_no["items"] if k == "rec" and i["type"] == "WRLD"]
        at(len(wrlds_no) == 1 and "OFST" not in wrlds_no[0]["changed"])

    def test_hotfix3_static_v1113_and_go_gates_pgpatcher_self_heal(self):
        import modops
        # 1. Blocked modid 173841 (Contundris - WeelBones Ria Overhaul) rejected with exact BLOCKED_MOD reason
        ae("BLOCKED_MOD", src.screen_candidate_quality({"name": "Contundris - Weelbones' Ria Overhaul", "modid": 173841}, set()))
        # 2. _prune_pgpatcher_purple accepts precomputed rep, prunes unreferenced purple NIF, spares PGPatcher.esp-referenced NIF
        pg = self.mp("PGPatcher Output")
        bad_nif = pg / "meshes/clutter/upperclass/upperbeddouble01.nif"
        ref_nif = pg / "meshes/clutter/upperclass/kept.nif"
        put(bad_nif, b"NIF")
        put(ref_nif, b"NIF")
        put(pg / "PGPatcher.esp", _esp([], b""))
        put(pg / ".modops-generate.json", json.dumps({"generator": "PGPatcher", "output_sha256": "stale"}))
        rep_fail = {
            "status": "COMPLETE", "scanned_meshes": 50000, "purple_pgpatcher": 2,
            "rows": [
                {"mod": "PGPatcher Output", "severity": "PURPLE", "mesh": "meshes/clutter/upperclass/upperbeddouble01.nif"},
                {"mod": "PGPatcher Output", "severity": "PURPLE", "mesh": "meshes/clutter/upperclass/kept.nif"},
            ],
        }
        with po(vfs, "named_models", {vfs._model_key("meshes/clutter/upperclass/kept.nif")}):
            ae(1, modops._prune_pgpatcher_purple(self.ctx, pg, [], rep=rep_fail))
        at((not bad_nif.exists()) and ref_nif.exists())
        # 3. go_gates runs run_v1113_static_gates(emit_seq=False) without polluting go.open on advisory findings & auto-prunes PGPatcher purple
        put(bad_nif, b"NIF")
        put(self.pf("modlist.txt"), "+PGPatcher Output\n")
        put(self.pf("plugins.txt"), "*PGPatcher.esp\n")
        put(self.pf("loadorder.txt"), "PGPatcher.esp\n")
        self.ctx._go_report = {}
        sg_calls = []
        qa_calls = []
        def _fake_sg(ctx, eff, vis, *a, **kw):
            sg_calls.append((list(eff), kw.get("emit_seq")))
            return {"ok": False, "findings": [{"code": "FUZ_ZERO_LIP"}]}
        def _fake_qa(ctx, entries, changed_mods=()):
            qa_calls.append(list(changed_mods))
            return rep_fail if len(qa_calls) == 1 else {"status": "COMPLETE", "scanned_meshes": 50000, "purple_pgpatcher": 0, "rows": []}
        go_obj = SimpleNamespace(ctx=self.ctx, entries=[], payload=[], lod=False, retexture=True, open=[])
        with po(modops, "go_asset_pack", None), \
                po(modops.modops_stability, "baseline_status", {"ready": True, "unverified": [], "blockers": []}), \
                po(modops, "plugin_gate", None), \
                po(modops, "repair_active_masters", None), \
                po(modops.modops_saves, "lost", []), \
                po(modops, "require_generator_ownership", None), \
                po(modops, "require_valid_load_order", None), \
                po(modops.modops_sort, "problems", []), \
                po(modops, "go_refcount_report", None), \
                po(modops, "post_cht_capacity_gate", {}), \
                po(vfs, "compat", {"mods": []}), \
                po(vfs, "compat_summary", "ok"), \
                po(modops, "require_compatible_plugins", None), \
                po(modops, "run_texture_qa", se=_fake_qa), \
                po(vfs, "run_v1113_static_gates", se=_fake_sg), \
                po(vfs, "named_models", {vfs._model_key("meshes/clutter/upperclass/kept.nif")}), \
                mock.patch("modops_audit.static_findings", return_value=[]):
            modops.go_gates(go_obj)
        ae((1, False, [], 2, False, True), (len(sg_calls), sg_calls[0][1], go_obj.open, len(qa_calls), bad_nif.exists(), ref_nif.exists()))
        at("v1113_static_gates" in self.ctx._go_report and rjson(pg / ".modops-generate.json")["output_sha256"] != "stale")
        # 4. emit_seq=False and dry-run never create MO2/mods/ModOps_SEQ_Overrides
        q_esp = self.mp("QuestMod/QuestMod.esp")
        put(q_esp, _esp([], _grup(b"QUST", 0, _rec(b"QUST", 0, 0x800, _sub(b"DNAM", struct.pack("<H", 1))))))
        vis_q = {"questmod.esp": {"name": "QuestMod.esp", "path": q_esp}}
        g_no_seq = vfs.run_v1113_static_gates(self.ctx, ["QuestMod.esp"], vis_q, set(), set(), emit_seq=False)
        ae(None, g_no_seq["seq"])
        af((self.mo2 / "mods" / vfs.SEQ_MOD).exists())
        self.ctx.dry = True
        try:
            sr_dry = vfs.build_seq_overrides(self.ctx, ["QuestMod.esp"], vis_q, have_assets=set())
            at("QuestMod.seq" in sr_dry["seq_files"] and not (self.mo2 / "mods" / vfs.SEQ_MOD).exists())
        finally:
            self.ctx.dry = False

    def test_v1114_models_translate_archive_and_fomod_gaps(self):
        import zipfile, modops, modops_model_translate as mt, modops_models as mm
        # 1. detect() tolerates custom listening ports from _own_port_engines() without KeyError and never hijacks System One port 9931
        with po(mm, "_own_port_engines", {8781: "llamacpp", 9931: "llamacpp"}), \
                po(mm, "_probe_ports", se=lambda ports, _pr: {p: getattr(p, "port", p) in (8781, 9931) for p in ports}), \
                po(mm, "probe_local_models", se=lambda u, *_a, **_k: ["s1-only"] if ":9931" in u else ["m5-nano"]), \
                po(mm, "_catalog_models", []), \
                po(mm, "_settings", {}), \
                po(mm, "skyrim_live", False), \
                po(mm._hl, "vram_fence_active", False):
            det = _REAL_DETECT()
        af("error" in det)
        p_llama = next(b for b in det["backends"] if b["name"] == "provider:llamacpp")
        ae(("AVAILABLE", ["m5-nano"]), (p_llama["status"], p_llama["models"]))
        with po(mm._hl, "vram_fence_active", True), po(mm, "skyrim_live", False), po(mm, "_port_open", False), po(mm, "_launch_argv", ["pwsh", "x.ps1"]):
            ae("GPU_RESERVED_SKYRIM_LIVE", mm.ensure_executor_server("basalt")["reason"])
        # 2. _choices() normalizes pi/harness:pi (preferring AVAILABLE) and translate_profile() auto-verifies agy canary / auto-wakes executor
        pi_lst = {
            "backends": [
                {"name": "harness:pi", "status": "UNAVAILABLE", "reason": "LOCAL_PORT_CLOSED", "models": []},
                {"name": "pi", "status": "AVAILABLE", "reason": "DOCUMENTED_NO_TOOLS", "models": ["local-basalt/m5"]},
            ],
            "jobs": {"translate": [{"backend": "harness:pi"}]},
        }
        ae([("pi", "", None)], list(mt._choices(pi_lst)))
        unv_agy = {
            "backends": [{"name": "agy", "status": "UNSAFE_TOOLS", "reason": "AGY_CANARY_NOT_VERIFIED", "models": []}],
            "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}, {"backend": "pi"}]},
        }
        ok_pi = {
            "backends": [
                {"name": "agy", "status": "UNAVAILABLE", "reason": "SIGNED_OUT", "models": []},
                {"name": "pi", "status": "AVAILABLE", "reason": "DOCUMENTED_NO_TOOLS", "models": ["local-basalt/m5"]},
            ],
            "jobs": {"translate": [{"backend": "agy", "model": "gemini-4-neon-medium"}, {"backend": "pi"}]},
        }
        events = []
        dets = [unv_agy, {**unv_agy, "backends": [{"name": "agy", "status": "UNAVAILABLE", "reason": "SIGNED_OUT", "models": []}]}, ok_pi]
        cat_p = self.base / "cat_v1114.json"
        wjson(cat_p, {"scale": {"translate_batches_per_run": 1}})
        tctx = SimpleNamespace(profile_dir=self.ctx.profile_dir, game=self.game, catalogue=cat_p, profile="ModOps-Main")
        qplan = {
            "learned": {}, "stale": set(), "completed": {}, "rules_id": "r1", "skipped_large": [],
            "fixed": {}, "rejection_runs": {}, "enforced_index": {}, "dictionary": {}, "books": {},
            "todo": [], "scan": SimpleNamespace(gaps=[]), "deferred": [], "batches": [], "ambiguous": {},
            "state": {}, "state_path": self.ctx.profile_dir / "st.json",
        }
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}), \
                po(mm, "detect", se=lambda **_k: dets.pop(0)), \
                po(mm, "_resting", None), \
                po(mm, "agy_isolation_canary", se=lambda *_a, **_k: events.append("canary") or {"status": "PASS"}), \
                po(mm, "skyrim_live", False), \
                po(mm._hl, "vram_fence_active", False), \
                po(mm, "discover_launchers", [{"role": "executor"}, {"id": "basalt", "role": "executor"}]), \
                po(mm, "ensure_executor_server", se=lambda tid: events.append(f"wake:{tid}") or {"ok": True}), \
                po(mt, "_queue_plan", qplan), \
                po(mt, "_save_rejections", None), \
                po(mt, "_propose_recurring", 0):
            res_tp = mt.translate_profile(tctx, report=lambda _m: None)
        ae((["canary", "wake:basalt"], "COMPLETE"), (events, res_tp["status"]))
        # Negative: VRAM fence active blocks auto-wake, and canary ModelGuardError/TIMEOUT never crash translate_profile
        rests = []
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}), \
                po(mm, "detect", unv_agy), \
                po(mm, "_resting", None), \
                po(mm, "_rest", se=lambda *a: rests.append(a)), \
                po(mm, "agy_isolation_canary", {"status": "UNSAFE_TOOLS", "reason": "TIMEOUT"}), \
                po(mm, "skyrim_live", False), \
                po(mm._hl, "vram_fence_active", True), \
                po(mm, "ensure_executor_server", se=AssertionError("MUST_NOT_WAKE_UNDER_VRAM_FENCE")), \
                po(mt, "sync_hand_dictionary", None):
            res_fence = mt.translate_profile(tctx, report=lambda _m: None)
        ae(("OFF", [("agy-check", "TIMEOUT", 21600)]), (res_fence["status"], rests))
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}), \
                po(mm, "detect", ok_pi | {"backends": [{"name": "agy", "status": "UNSAFE_TOOLS", "reason": "AGY_CANARY_NOT_VERIFIED", "models": []}, ok_pi["backends"][1]]}), \
                po(mm, "_resting", None), \
                po(mm, "agy_isolation_canary", se=mm.ModelGuardError("UNSAFE_TOOLS", "BOOM")), \
                po(mt, "_queue_plan", qplan), \
                po(mt, "_save_rejections", None), \
                po(mt, "_propose_recurring", 0):
            ae("COMPLETE", mt.translate_profile(tctx, report=lambda _m: None)["status"])
        # 3. .rar file containing genuine ZIP magic extracts cleanly; non-archive .rar and Rar!+PK polyglot .zip fail ARCHIVE_MAGIC_MISMATCH; corrupt .zip raises BadZipFile
        rar_zip = self.base / "misnamed.rar"
        with zipfile.ZipFile(rar_zip, "w") as zf:
            zf.writestr("meshes/spider.nif", b"NIFDATA")
        modops._extract(rar_zip, out_rz := self.base / "out_rz")
        ae(b"NIFDATA", (out_rz / "meshes/spider.nif").read_bytes())
        put(bad_rar := self.base / "bad.rar", b"<html>nope</html>")
        with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_MAGIC_MISMATCH"):
            modops._extract(bad_rar, self.base / "out_bad")
        put(poly_rar_zip := self.base / "evil.zip", b"Rar!\x1a\x07\x00" + b"\x00" * 32 + rar_zip.read_bytes())
        with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_MAGIC_MISMATCH"):
            modops._extract(poly_rar_zip, self.base / "out_poly")
        put(corrupt_zip := self.base / "corrupt.zip", b"not a zip")
        with self.assertRaises(zipfile.BadZipFile):
            modops._extract(corrupt_zip, self.base / "out_corrupt")
        # 4. _assemble_decided mixed-case destinations with absent fileDependency + 1-option dummy guide folder (and negative real missing 1-option payload)
        fsrc = self.base / "fsrc"
        put(fsrc / "01 A/Textures/a.dds", b"A")
        put(fsrc / "02 B/textures/b.dds", b"B")
        fxml = (
            '<config><installSteps order="Explicit">'
            '<installStep name="Guide"><optionalFileGroups order="Explicit">'
            '<group name="Banner" type="SelectExactlyOne"><plugins order="Explicit">'
            '<plugin name="Info"><files><folder source="no folder" destination=""/></files>'
            '<typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep>'
            '<installStep name="Main"><visible><dependencies><fileDependency file="Absent.esp" state="Missing"/></dependencies></visible>'
            '<optionalFileGroups order="Explicit">'
            '<group name="G1" type="SelectExactlyOne"><plugins order="Explicit">'
            '<plugin name="Opt1"><files><file source="01 A/Textures/a.dds" destination="Textures/a.dds"/></files>'
            '<typeDescriptor><type name="Optional"/></typeDescriptor></plugin></plugins></group>'
            '<group name="G2" type="SelectExactlyOne"><plugins order="Explicit">'
            '<plugin name="Opt2"><files><file source="02 B/textures/b.dds" destination="textures/b.dds"/></files>'
            '<typeDescriptor><type name="Optional"/></typeDescriptor></plugin></plugins></group>'
            '</optionalFileGroups></installStep></installSteps></config>'
        )
        put(fsrc / "fomod/ModuleConfig.xml", fxml)
        md(fstg := self.base / "fstg")
        absent = set()
        ch = modops._assemble_decided(
            fsrc, fstg, {}, {"name": "MixCase", "modid": 9, "fileid": 9, "curated": True}, None,
            active_file=lambda r: False and absent.add(r) or (absent.add(r) or False),
            installed_file=lambda _r: False, absent=absent,
        )
        ae((3, True, True), (len(ch), (fstg / "Textures/a.dds").is_file(), (fstg / "Textures/b.dds").is_file()))
        fbad = self.base / "fbad"
        put(fbad / "base.dds", b"X")
        put(fbad / "fomod/ModuleConfig.xml", fxml.replace('source="no folder"', 'source="00 Data/MissingRealPayload"'))
        with self.assertRaisesRegex(modops.ModopsError, "missing or linked payload"):
            modops.assemble_fomod(fbad, self.base / "fbad_out", {}, {"name": "Broken1Opt", "curated": True})


if __name__ == "__main__":
    unittest.main()
