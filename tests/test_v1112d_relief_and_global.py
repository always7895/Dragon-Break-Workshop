import hashlib, io, json, struct, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, ROOT, modops, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
from fixture_ess import make_sse_save
from _helpers import bsa_file, edid, group, pex_bytes, plugin_bytes, record, sub, U32
from test_smoke_compat import pe_dll
import modops_add as add, modops_compact as compact, modops_owner_click as oc, modops_relief as relief
import modops_size as sz, modops_sources as src, modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs

SHA1 = "1" * 64
SHA2 = "2" * 64
_EF_V7 = (
    "[Patches]\nbMaxStdIO = true\niSaveGameMaxSize = 256\niMaxStdIO = 8192\n"
    "[MemoryManager]\nbOverrideMemoryManager = true\n[Fixes]\n[Experimental]\nbSaveScreenshots = false\n"
)
_EF_V6 = "[Patches]\nMaxStdIO = 4096\nSaveGameMaxSize = false\nMemoryManager = false\n"

def _esp(recs, *, masters=(), flags=0, version=1.70, form_ver=44):
    raw = bytearray(plugin_bytes(recs, masters=masters, flags=flags, version=version))
    if form_ver != 44:
        struct.pack_into("<H", raw, 20, form_ver)
    return bytes(raw)

def _rec_ver(kind, fid, body, *, flags=0, form_ver=44):
    raw = bytearray(record(kind, fid, body, flags=flags))
    if form_ver != 44:
        struct.pack_into("<H", raw, 20, form_ver)
    return bytes(raw)

def _lz4f_frame(payload):
    hdr = b"\x04\x22\x4d\x18\x60\x40\x82"
    return hdr + U32(0x80000000 | len(payload)) + payload + U32(0)

def _bsa_lz4f(rel, payload, *, corrupt=False):
    folder, fname = rel.rsplit("/", 1)
    ef = folder.encode() + b"\0"
    fn_tbl = fname.encode() + b"\0"
    packed = b"\x04\x22\x4d\x18\xff\x00" if corrupt else _lz4f_frame(payload)
    blob = U32(len(payload)) + packed
    foff = 36 + 24 + len(fn_tbl)
    doff = 36 + 24 + 1 + len(ef) + 16 + len(fn_tbl)
    hdr = struct.pack("<4s8I", b"BSA\0", 105, 36, 7, 1, 1, len(ef), len(fn_tbl), 0)
    frec = struct.pack("<QIIQ", 0, 1, 0, foff)
    fblk = bytes([len(ef)]) + ef + struct.pack("<QII", 0, len(blob), doff)
    return hdr + frec + fblk + fn_tbl + blob

def _pe_v5(*, indep=5, indep_ex=2, skse_req=0x02030010, build_time=1_700_000_000):
    buf = bytearray(pe_dll(runtimes=(), independence=indep, independence_ex=indep_ex))
    struct.pack_into("<I", buf, 0x84 + 4, build_time)
    struct.pack_into("<I", buf, 0x600 + 844, skse_req)
    return bytes(buf)

class V1112dReliefTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+ModA\n")
        put(self.pf("plugins.txt"), "*Skyrim.esm\n*A.esp\n")
        put(self.pf("loadorder.txt"), "Skyrim.esm\nA.esp\n")
        put(self.game / "Data/Skyrim.esm", _esp([], flags=1))
        self.mod_a = self.mp("ModA")
        md(self.mod_a)

    def _small_esp(self, fid=0x801, *, interior_cell=False, form_ver=44):
        recs = [group("MISC", [record("MISC", fid, [edid("Obj")])])]
        if interior_cell:
            recs.append(group("CELL", [_rec_ver("CELL", fid + 1, [edid("IntCell"), sub("DATA", b"\x01")], form_ver=form_ver)]))
        return _esp(recs, masters=("Skyrim.esm",), form_ver=form_ver)

    def test_l1_guards_utf16le_pex_cell_save_and_happy_path(self):
        p = self.mod_a / "A.esp"
        put(p, self._small_esp(0x01000801))
        cands = [{"plugin": "A.esp", "mod": "ModA"}]
        # Save in ANOTHER profile blocks L1 (all_profiles=True)
        other_save = self.mo2 / "profiles/AltProf/saves/Alt.ess"
        put(other_save, make_sse_save(full=["Skyrim.esm", "A.esp"]))
        flg, skp, tid = relief.apply_layer1(self.ctx, cands, engine_fixes={"bESLCellLoadBug": True})
        ae(([], "SAVE_REFERENCES_PLUGIN", None), (flg, skp[0]["reason"], tid))
        other_save.unlink()
        # UTF-16LE DLL ref & PEX GetModByName+GetFormEx block L1; pure GetFormFromFile does NOT block L1
        for rel, raw, want in (
            ("SKSE/Plugins/u16.dll", "A.esp".encode("utf-16-le"), "DLL_PLUGIN_REFERENCE"),
            ("Scripts/x.pex", pex_bytes(["GetModByName", "GetFormEx", "A.esp"]), "PEX_MOD_INDEX_REFERENCE"),
        ):
            f = self.mod_a / rel
            put(f, raw)
            flg, skp, _ = relief.apply_layer1(self.ctx, cands, engine_fixes={"bESLCellLoadBug": True})
            ae(([], want), (flg, skp[0]["reason"]))
            f.unlink()
        pf_ok = self.mod_a / "Scripts/ok.pex"
        put(pf_ok, pex_bytes(["GetFormFromFile", "A.esp"]))
        idx = vfs.build_reference_index(self.ctx, cands, progress_every=0)
        at(not idx["l1_hits"].get("a.esp") and bool(idx["hits"].get("a.esp")))
        pf_ok.unlink()
        # Form < 44 & interior CELL without bESLCellLoadBug block L1
        put(p, self._small_esp(0x01000801, form_ver=43))
        ae("UNSUPPORTED_FORM_VERSION", relief.apply_layer1(self.ctx, cands, engine_fixes={"bESLCellLoadBug": True})[1][0]["reason"])
        put(p, self._small_esp(0x01000801, interior_cell=True))
        ae("ESL_CELL_LOAD_BUG_UNPROTECTED", relief.apply_layer1(self.ctx, cands, engine_fixes={"bESLCellLoadBug": False})[1][0]["reason"])
        # Happy path with bESLCellLoadBug=True creates receipt + tx log + backup
        flg, skp, tid = relief.apply_layer1(self.ctx, cands, engine_fixes={"bESLCellLoadBug": True})
        at(flg == ["A.esp"] and not skp and tid and (self.mod_a / ".modops-relief/A.esp.L1.orig").is_file())
        ae("modops.relief.v1", rjson(self.mod_a / ".modops-relief/A.esp.json")["schema"])
        at(bool(st.scan_formids(p)["flags"] & st.LIGHT_FLAG))

    def test_l2_37_types_book_coed_ctda_mods_vmad_hedr_regen_cht_and_lz4f(self):
        ae(37, len(vfs.l2_layouts()))
        # BOOK.DATA (flags & 4 rewrites [4:8], flags == 0 preserves [4:8]) + COED + CTDA + MODS
        old1, old2 = 0x01012345, 0x01012346
        ctda = struct.pack("<BBHfHHIIIiI", 0, 0, 0, 1.0, 0x0048, 0, old2, 0, 0, 0, 0)
        mods_ok = struct.pack("<I", 1) + struct.pack("<I", 2) + b"ab" + U32(old2) + U32(0)
        recs = [
            group("BOOK", [
                record("BOOK", old1, [edid("BSpell"), sub("DATA", struct.pack("<BBHIIf", 4, 0, 0, old2, 10, 1.0))]),
                record("BOOK", old2, [edid("BSkill"), sub("DATA", struct.pack("<BBHIIf", 0, 0, 0, old1, 10, 1.0))]),
            ]),
            group("CONT", [record("CONT", 0x01012347, [edid("Box"), sub("COED", struct.pack("<III", old1, 0, 0))])]),
            group("SPEL", [record("SPEL", 0x01012348, [edid("Sp"), sub("CTDA", ctda)])]),
            group("STAT", [record("STAT", 0x01012349, [edid("St"), sub("MODS", mods_ok)])]),
        ]
        blob = _esp(recs, masters=("Skyrim.esm",))
        mp_map = {old1: 0x01000800, old2: 0x01000801, 0x01012347: 0x01000802, 0x01012348: 0x01000803, 0x01012349: 0x01000804}
        rew, stats = vfs.transform(blob, mp_map, light=True)
        at(vfs.validate_rewrite(blob, rew, mp_map, stats))
        # Verify BOOK[4:8] rewritten for flags=4 and untouched for flags=0
        b1_at = rew.index(b"BSpell\0")
        b2_at = rew.index(b"BSkill\0")
        ae(
            (0x01000801, old1),
            (
                struct.unpack_from("<I", rew, rew.index(b"DATA", b1_at) + 10)[0],
                struct.unpack_from("<I", rew, rew.index(b"DATA", b2_at) + 10)[0],
            ),
        )
        # Fail-closed: COED ambiguous [4:8], malformed MODS, and global VMAD
        for bad_rec, code in (
            (group("CONT", [record("CONT", old1, [edid("C"), sub("COED", struct.pack("<III", old1, old2, 0))])]), "UNSUPPORTED_REFERENCE_LAYOUT"),
            (group("STAT", [record("STAT", old1, [edid("S"), sub("MODS", b"\0" * 24)])]), "UNSUPPORTED_REFERENCE_LAYOUT"),
            (group("MISC", [record("MISC", old1, [edid("V"), sub("VMAD", b"\x05\x00\x02\x00\x00\x00")])]), "VMAD_UNSUPPORTED"),
        ):
            with self.assertRaisesRegex(compact.CompactSkip, code):
                vfs.transform(_esp([bad_rec], masters=("Skyrim.esm",)), mp_map, light=True)
        # Spill-only HEDR 1.70 -> 1.71
        big_ids = list(range(0x12000, 0x12000 + 2049))
        hinfo = {"new_ids": big_ids, "masters": [], "new_records": 2049, "hedr_version": 1.70, "all_form_version_44": True}
        with self.assertRaisesRegex(compact.CompactSkip, "FORM_VERSION_TOO_OLD"):
            vfs.allocation(hinfo)
        hmap = vfs.allocation(hinfo, allow_hedr_upgrade=True)
        at(len(hmap) == 2049 and hinfo.get("_hedr_upgrade") and min(hmap.values()) == 1)
        big_esp = _esp([group("MISC", [record("MISC", i, [edid(f"M{i}")]) for i in big_ids])], version=1.70)
        rew2, st2 = vfs.transform(big_esp, hmap, light=True, upgrade_hedr=True)
        at(abs(vfs.read_tes4(rew2, len(rew2))["version"] - 1.71) < 1e-4 and vfs.validate_rewrite(big_esp, rew2, hmap, st2, upgrade_hedr=True))
        # Regen dependents allowed & invalidate Step-6 receipt; real dependent still blocks
        cp_rec = self.mp("ModOps - Conflict Patch/.modops-generate.json")
        put(cp_rec, "{}")
        put(self.mod_a / "A.esp", _esp([group("MISC", [record("MISC", 0x01012345, [edid("M1")])])], masters=("Skyrim.esm",)))
        ae("HAS_ACTIVE_DEPENDENTS", compact.compact_one(self.ctx, "A.esp", provider="ModA", allow=True, dependents=["RealPatch.esp"])["reason"])
        r_ok = compact.compact_one(self.ctx, "A.esp", provider="ModA", allow=True, dependents=["ModOps - Conflict Patch.esp", "DynDOLOD.esp"])
        at(r_ok["status"] == "COMPACTED" and "ModOps - Conflict Patch.esp" in r_ok["invalidated_generators"] and not cp_rec.exists())
        # Active reverse FormID map for CHT Fill
        rev = relief.active_reverse_formid_map(self.ctx)
        ae(0x012345, rev.get(("a.esp", 0x800)))
        # LZ4F compressed BSA v105 ref scanning + corrupt UNREADABLE_COMPRESSED_BSA
        bsa_p = self.mod_a / "Test.bsa"
        put(bsa_p, _bsa_lz4f("scripts/ref.pex", pex_bytes(["GetFormFromFile", "A.esp"])))
        idx1 = vfs.build_reference_index(self.ctx, [{"plugin": "A.esp", "mod": "ModA"}], progress_every=0)
        ae("ARCHIVE_SCRIPT_DLL_REFERENCE", idx1["hits"].get("a.esp"))
        put(bsa_p, _bsa_lz4f("scripts/ref.pex", b"bad", corrupt=True))
        idx2 = vfs.build_reference_index(self.ctx, [{"plugin": "A.esp", "mod": "ModA"}], progress_every=0)
        ae(("ARCHIVE_SCRIPT_DLL_REFERENCE", "UNREADABLE_COMPRESSED_BSA"), (idx2["hits"].get("a.esp"), idx2["archive_blocks"][0]["code"]))
        put(bsa_p, b"BSA\0truncated")
        idx3 = vfs.build_reference_index(self.ctx, [{"plugin": "A.esp", "mod": "ModA"}], progress_every=0)
        ae(("ARCHIVE_UNVERIFIED", "UNREADABLE_COMPRESSED_BSA"), (idx3["hits"].get("a.esp"), idx3["archive_blocks"][0]["code"]))
        bsa_p.unlink()

    def test_l3_merge_l4_esmify_pack_bsa_and_unwind_floor_restore(self):
        # Set up 4 ESL override patches (L3 window) + 1 heavy-REFR ESP (L4) + loose assets (Pack)
        put(self.pf("modlist.txt"), "+Heavy\n+P4\n+P3\n+P2\n+P1\n+ModA\n")
        put(self.pf("plugins.txt"), "*Skyrim.esm\n*A.esp\n*P1.esp\n*P2.esp\n*P3.esp\n*P4.esp\n*Heavy.esp\n")
        put(self.pf("loadorder.txt"), "Skyrim.esm\nA.esp\nP1.esp\nP2.esp\nP3.esp\nP4.esp\nHeavy.esp\n")
        put(self.mod_a / "A.esp", self._small_esp(0x01000801))
        for i in range(1, 5):
            md(d := self.mp(f"P{i}"))
            ov = group("MISC", [record("MISC", 0x00000800 + i, [edid(f"Ov{i}")])])
            put(d / f"P{i}.esp", _esp([ov], masters=("Skyrim.esm",), flags=st.LIGHT_FLAG))
        md(hdir := self.mp("Heavy"))
        trefs = [record("REFR", 0x01001000 + i, [sub("NAME", U32(0x10))]) for i in range(2005)]
        put(hdir / "Heavy.esp", _esp([group("REFR", trefs)], masters=("Skyrim.esm",)))
        # L3 dormant below trigger; force=True merges window; loot_fn failure rolls back cleanly
        ae("DORMANT", relief.apply_layer3(self.ctx)["status"])
        rb3 = relief.apply_layer3(self.ctx, force=True, loot_fn=lambda _c: (_ for _ in ()).throw(RuntimeError("LOOT_BOOM")))
        ae("ROLLED_BACK", rb3["status"])
        m3 = relief.apply_layer3(self.ctx, force=True)
        at(m3["status"] == "MERGED" and len(m3["merged"]) == 4 and (self.mp("ModOps - Light Patch Merge/ModOps - Light Patch Merge 1.esp")).is_file())
        # L4 dormant < 650k; rejects unsafe plugins; accepts safe heavy ESP; post-LOOT failure rolls back
        ae("DORMANT", relief.apply_layer4(self.ctx, spec_count=100_000)["status"])
        # Negative predicates on _esmify_check
        for raw, why in (
            (_esp([group("LAND", [record("LAND", 0x00000100, [])])], masters=("Skyrim.esm",)), "MASTER_OVERRIDE_LAND"),
            (_esp([group("ACHR", [record("ACHR", 0x01000900, [])])], masters=("Skyrim.esm",)), "NEW_NON_PERSISTENT_ACHR"),
            (_esp([group("CELL", [record("CELL", 0x00000200, [sub("DATA", b"\x00")])])], masters=("Skyrim.esm",)), "EXTERIOR_WRLD_CELL_OVERRIDE"),
            (_esp([group("QUST", [record("QUST", 0x01000300, [sub("DNAM", b"\x01\x00")])])], masters=("Skyrim.esm",)),
             "MISSING_SEQ_FOR_START_ENABLED_QUEST"),
        ):
            tmp_p = hdir / "Bad.esp"
            put(tmp_p, raw)
            ae(why, relief._esmify_check(tmp_p, ["Skyrim.esm"], hdir)[1])
            tmp_p.unlink()
        rb4 = relief.apply_layer4(
            self.ctx, force=True, spec_count=660_000,
            loot_fn=lambda _c: (_ for _ in ()).throw(RuntimeError("BAD_ORDER")),
        )
        hb = rbytes(hdir / "Heavy.esp")
        at(rb4["status"] == "ROLLED_BACK" and "ESMIFY_ROLLBACK_POST_LOOT" in rb4["reason"] and not (vfs.read_tes4(hb, len(hb))["flags"] & 1))
        ok4 = relief.apply_layer4(self.ctx, force=True, spec_count=660_000)
        hb2 = rbytes(hdir / "Heavy.esp")
        at(ok4["status"] == "ESMIFIED" and ok4["esmified"] == ["Heavy.esp"] and bool(vfs.read_tes4(hb2, len(hb2))["flags"] & 1), ok4)
        # Shared batch Pack ESL BSA + exclusions + slot budget block
        put(self.mod_a / "textures/a.dds", b"DDS_DATA")
        put(self.mod_a / "skse/plugins/keep.dll", b"DLL")
        put(self.mod_a / "meshes/actors/character/facegendata/x.nif", b"FACE")
        ae("DORMANT", relief.pack_loose_asset_packs(self.ctx)["status"])
        pk = relief.pack_loose_asset_packs(self.ctx, force=True)
        at(pk["status"] == "PACKED" and pk["packs"][0]["files"] == 1)
        ae(1, len(vfs.bsa_inventory(self.mp("ModOps - Asset Pack/ModOps - Asset Pack 1.bsa"))))
        # Stack L1 + unwind-floor restore (layer 2 unwinds 4->3->2 leaving L1 active; tamper raises hash mismatch)
        relief.apply_layer1(self.ctx, [{"plugin": "A.esp", "mod": "ModA"}], engine_fixes={"bESLCellLoadBug": True})
        dr = relief.restore_relief(self.ctx, layer=2, dry_run=True)
        at(dr["status"] == "DRY_RUN" and dr["floor_layer"] == 2 and len(dr["unwound_txs"]) == 3)
        # Tamper L4 backup -> fails closed with RELIEF_BACKUP_HASH_MISMATCH
        bak4 = hdir / ".modops-relief/Heavy.esp.L4.orig"
        good_b = rbytes(bak4)
        put(bak4, good_b + b"X")
        with self.assertRaisesRegex(ValueError, "RELIEF_BACKUP_HASH_MISMATCH"):
            relief.restore_relief(self.ctx, layer=2)
        put(bak4, good_b)
        rs = relief.restore_relief(self.ctx, layer=2)
        at(rs["status"] == "RESTORED" and not (self.mp("ModOps - Light Patch Merge/ModOps - Light Patch Merge 1.esp")).exists())
        at(bool(st.scan_formids(self.mod_a / "A.esp")["flags"] & st.LIGHT_FLAG))  # L1 preserved!
        # CLI check: restore-relief present, forbidden names absent
        cmds = {r["name"] for r in json.loads((ROOT / "config/qa-tables.json").read_text("utf-8"))["cli"]["commands"]}
        at("restore-relief" in cmds and "pack-bsa" not in cmds and "compact-esl" not in cmds)

class V1112dGlobalAndGatesTests(FakeMO2, unittest.TestCase):
    def test_scale_8k_10k_and_engine_fixes_v7_v6(self):
        ae((800_000, 10000), (vfs.FAIL_THRESHOLD, sz.SIZE_MAX))
        hw10 = {"system": {"ram_bytes": 32 << 30}, "gpu": {"vram_bytes": 32 << 30}}
        hw16 = {"system": {"ram_bytes": 16 << 30}, "gpu": {"vram_bytes": 24 << 30}}
        at(sz.hardware_ceiling_check(hw10, target_mods=10000, commit_gib=64, bsas=1200, full_plugins=200, light_plugins=3000, oar_animations=20000)["ok"])
        for kw, code in (
            ({"hardware": hw16, "target_mods": 8000, "commit_gib": 32}, "RAM_FLOOR"),
            ({"hardware": hw10, "target_mods": 10000, "bsas": 1801}, "BSA_CAP"),
            ({"hardware": hw10, "target_mods": 10000, "bsas": 1500, "full_plugins": 200, "light_plugins": 5000}, "STDIO_HANDLES"),
            ({"hardware": hw10, "target_mods": 10000, "oar_animations": 31000}, "OAR_ANIMATIONS"),
        ):
            r = sz.hardware_ceiling_check(**kw)
            at(not r["ok"] and any(code in b for b in r["blockers"]), (code, r["blockers"]))
        # EngineFixes v7 & v6 parsing, check, and tune()
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+EF\n")
        ef = self.mp("EF/SKSE/Plugins/EngineFixes.toml")
        put(ef, _EF_V7)
        ae(("v7", False), (st.parse_engine_fixes_toml(_EF_V7)["schema_version"], st.check_engine_fixes(self.ctx)["bESLCellLoadBug"]))
        put(self.mp("EF/SKSE/Plugins/SSEDisplayTweaks.ini"), "[Render]\nFramerateLimit=60\n")
        st.tune(self.ctx, fps=60, vrr="off", hardware={"width": 1920, "height": 1080, "refresh_hz": 60})
        txt_v7 = rtxt(ef)
        at("bESLCellLoadBug = true" in txt_v7 and "iSaveGameMaxSize = 256" in txt_v7 and "iMaxStdIO = 8192" in txt_v7 and "bSaveScreenshots = false" in txt_v7)
        at(st.check_engine_fixes(self.ctx)["bESLCellLoadBug"])
        put(ef, _EF_V6)
        rep6 = st.tune(self.ctx, fps=60, vrr="off", hardware={"width": 1920, "height": 1080, "refresh_hz": 60})
        at(any("ENGINE_FIXES_LEGACY_V6" in n for n in rep6["notes"]) and "bESLCellLoadBug" not in rtxt(ef) and "MaxStdIO = 8192" in rtxt(ef))

    def test_multi_forge_scoring_curate_archive_gate_quarantine_and_pe848(self):
        # Multi-asset scoring: 1.7.104 (300) > NG (200) > 1.6.1170 (100) > generic (50); rejects VR/LE/1.5.97/PDB
        ae((300, 200, 100, 50, None, None), (
            src.score_release_asset("Mod-1.7.104.7z"), src.score_release_asset("Mod-NG.zip"),
            src.score_release_asset("Mod-1.6.1170.zip"), src.score_release_asset("Mod.zip"),
            src.score_release_asset("Mod-VR.zip"), src.score_release_asset("Mod-1.5.97.pdb"),
        ))
        # GitLab & Codeberg tag-scoped pins + checksum sidecar + strict default vs scored multi-asset
        gl_rel = {"tag_name": "v2.0", "description": f"Mod-1.7.104.zip sha256: {SHA1}", "assets": {"links": [
            {"name": "Mod-1.6.1170.zip", "direct_asset_url": "https://gitlab.com/org/mod/-/releases/v2.0/downloads/Mod-1.6.1170.zip"},
            {"name": "Mod-1.7.104.zip", "direct_asset_url": "https://gitlab.com/org/mod/-/releases/v2.0/downloads/Mod-1.7.104.zip"},
        ]}}
        cb_rel = {"tag_name": "v3.0", "assets": [
            {"name": "CB-NG.7z", "browser_download_url": "https://codeberg.org/u/r/releases/download/v3.0/CB-NG.7z"},
            {"name": "CB-NG.7z.sha256", "browser_download_url": "https://codeberg.org/u/r/releases/download/v3.0/CB-NG.7z.sha256"},
        ]}
        gl_e = {"name": "GL", "kind": "gitlab", "repo": "org/mod", "modid": 101}
        ae("NO_SINGLE_RELEASE_ARCHIVE", src.resolve_preferred_source(gl_e, mirrors=[gl_e], gitlab_fn=lambda _r: gl_rel, prefer_fresh=True)["reason"])
        got_gl = src.resolve_preferred_source(gl_e, mirrors=[gl_e], gitlab_fn=lambda _r: gl_rel, prefer_fresh=True, score_assets=True)
        ae(("gitlab", "Mod-1.7.104.zip", SHA1), (got_gl["kind"], got_gl["archive"], got_gl["sha256"]))
        cb_e = {"name": "CB", "kind": "codeberg", "repo": "u/r", "modid": 102}
        got_cb = src.resolve_preferred_source(
            cb_e, mirrors=[cb_e], codeberg_fn=lambda _r: cb_rel,
            sidecar_fn=lambda _u: f"{SHA2}  CB-NG.7z\n", prefer_fresh=True,
        )
        ae(("codeberg", "CB-NG.7z", SHA2), (got_cb["kind"], got_cb["archive"], got_cb["sha256"]))
        # curate_mirrors ETag cache + parse_url GitLab/Codeberg + owner_click_plan intercept
        mp_f = self.base / "mirrors.json"
        et_f = self.base / "etag.json"
        wjson(mp_f, {"schema": "modops.direct-mirrors.v1", "mirrors": [cb_e]})
        cm = src.curate_mirrors(
            self.ctx, mirrors_path=mp_f, etag_cache=et_f, apply=True,
            codeberg_fn=lambda _r: cb_rel, sidecar_fn=lambda _u: f"{SHA2}  CB-NG.7z\n",
        )
        at(cm["applied"] and len(cm["updated"]) == 1 and et_f.is_file())
        ae(("gitlab", "codeberg"), (add.parse_url("https://gitlab.com/org/proj")["kind"], add.parse_url("https://codeberg.org/u/repo")["kind"]))
        plan = oc.owner_click_plan(
            required=[{"name": "CB", "kind": "nexus", "modid": 102, "fileid": 1}],
            mirrors=[{**cb_e, "url": got_cb["url"], "sha256": SHA2, "tag": "v3.0"}],
        )
        ae((0, 0), (len(plan["groups"]["required"]), plan["overall"]["total"]))
        plan_q = oc.owner_click_plan(
            required=[{"name": "CB", "kind": "nexus", "modid": 102, "fileid": 1}],
            mirrors=[{**cb_e, "url": got_cb["url"], "sha256": SHA2, "tag": "v3.0"}],
            quarantined={102},
        )
        ae(1, plan_q["overall"]["total"])
        # Archive magic + pre-extract safety gate (zip-slip, ADS, reserved DOS name)
        bad_zip = self.base / "fake.zip"
        put(bad_zip, b"NOTAZIP")
        with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_MAGIC_MISMATCH"):
            modops.verify_archive_magic(bad_zip)
        for bad_nm in ("../escape.txt", "foo:ads.txt", "sub/CON.txt", "NUL"):
            zp = self.base / f"bad_{abs(hash(bad_nm))}.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr(bad_nm, b"x")
            with self.assertRaises(modops.ModopsError):
                modops._extract(zp, self.base / f"out_{abs(hash(bad_nm))}")
        # validate_mirror_payload: exec reject, root dll reject, missing plugin parity, PE quarantine
        stg = self.base / "stg"
        md(stg)
        put(stg / "bad.exe", b"MZ")
        with self.assertRaisesRegex(modops.ModopsError, "MIRROR_EXEC_REJECTED"):
            modops.validate_mirror_payload(self.ctx, {"name": "M", "modid": 55}, stg, SHA1)
        (stg / "bad.exe").unlink()
        put(stg / "root.dll", b"MZ")
        with self.assertRaisesRegex(modops.ModopsError, "MIRROR_DLL_PATH_REJECTED"):
            modops.validate_mirror_payload(self.ctx, {"name": "M", "modid": 55}, stg, SHA1)
        (stg / "root.dll").unlink()
        put(stg / "SKSE/Plugins/bad_pe.dll", _pe_v5(indep=5, indep_ex=0, build_time=2_000_000_000))
        with self.assertRaisesRegex(modops.ModopsError, "MIRROR_PE_QUARANTINED"):
            modops.validate_mirror_payload(self.ctx, {"name": "M", "modid": 55}, stg, SHA1)
        at(f"55:{SHA1}" in rjson(self.mo2 / "modops/.modops-mirror-quarantine.json"))
        # 848-byte AddressLibraryV5 PE gate (indep_ex mask, skse_required, no build_time bypass)
        for name, raw, want_st in (
            ("ok_zero_ts.dll", _pe_v5(indep=5, indep_ex=2, skse_req=0x02030010, build_time=0), "HEADER_OK"),
            ("bad_no_v5_future_ts.dll", _pe_v5(indep=5, indep_ex=0, skse_req=0x02030010, build_time=2_000_000_000), "HEADER_BAD"),
            ("bad_indep_ex_bit.dll", _pe_v5(indep=5, indep_ex=6, skse_req=0x02030010), "HEADER_BAD"),
            ("bad_skse_req.dll", _pe_v5(indep=5, indep_ex=2, skse_req=0x02030011), "HEADER_BAD"),
        ):
            dp = self.base / name
            put(dp, raw)
            ae(want_st, st.parse_skse_version(dp)["status"], name)
