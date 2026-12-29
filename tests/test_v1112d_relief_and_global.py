import io, json, struct, unittest, zipfile
from unittest import mock
from fixture import FakeMO2, ROOT, modops, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
from fixture_ess import make_sse_save
from _helpers import bsa_file, edid, group, pex_bytes, plugin_bytes, record, sub, U32
from test_smoke_compat import pe_dll
import modops_add as add, modops_compact as compact, modops_owner_click as oc, modops_relief as relief
import modops_size as sz, modops_sources as src, modops_stability as st, modops_vfs_engine as vfs

SHA1, SHA2 = "1" * 64, "2" * 64
_EF_V7 = (
    "[Patches]\nbMaxStdIO = true\niSaveGameMaxSize = 256\niMaxStdIO = 8192\n"
    "[MemoryManager]\nbOverrideMemoryManager = true\n[Fixes]\n[Experimental]\nbSaveScreenshots = false\n"
)
_EF_V6 = "[Patches]\nMaxStdIO = 4096\nSaveGameMaxSize = false\nMemoryManager = false\n"
_NG_BAD = b"Data/SKSE/Plugins/versionlib-{}.bin\x66\x83\xf8\x06\x0f\x95\xc0\xfe\xc0"

def _esp(recs, *, masters=(), flags=0, version=1.70, form_ver=44):
    raw = bytearray(plugin_bytes(recs, masters=masters, flags=flags, version=version))
    if form_ver != 44: struct.pack_into("<H", raw, 20, form_ver)
    return bytes(raw)

def _m_esp(fid, nm="Obj", *, masters=("Skyrim.esm",), flags=0, form_ver=44, rec_flags=0):
    return _esp([group("MISC", [record("MISC", fid, [edid(nm)], flags=rec_flags)])], masters=masters, flags=flags, form_ver=form_ver)

def _rec_ver(kind, fid, body, *, flags=0, form_ver=44):
    raw = bytearray(record(kind, fid, body, flags=flags))
    if form_ver != 44: struct.pack_into("<H", raw, 20, form_ver)
    return bytes(raw)

def _bsa_lz4f(rel, payload, *, corrupt=False):
    folder, fname = rel.rsplit("/", 1)
    ef, fn_tbl = folder.encode() + b"\0", fname.encode() + b"\0"
    packed = b"\x04\x22\x4d\x18\xff\x00" if corrupt else b"\x04\x22\x4d\x18\x60\x40\x82" + U32(0x80000000 | len(payload)) + payload + U32(0)
    blob = U32(len(payload)) + packed
    foff, doff = 60 + len(fn_tbl), 61 + len(ef) + 16 + len(fn_tbl)
    hdr = struct.pack("<4s8I", b"BSA\0", 105, 36, 7, 1, 1, len(ef), len(fn_tbl), 0)
    return hdr + struct.pack("<QIIQ", 0, 1, 0, foff) + bytes([len(ef)]) + ef + struct.pack("<QII", 0, len(blob), doff) + fn_tbl + blob

def _pe_v5(*, indep=5, indep_ex=2, skse_req=0x02030010, build_time=1_700_000_000, runtimes=()):
    buf = bytearray(pe_dll(runtimes=runtimes, independence=indep, independence_ex=indep_ex))
    struct.pack_into("<I", buf, 0x88, build_time)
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
        if interior_cell: recs.append(group("CELL", [_rec_ver("CELL", fid + 1, [edid("IntCell"), sub("DATA", b"\x01")], form_ver=form_ver)]))
        return _esp(recs, masters=("Skyrim.esm",), form_ver=form_ver)

    def test_l1_guards_utf16le_pex_cell_save_lifo_and_happy_path(self):
        p = self.mod_a / "A.esp"
        put(p, self._small_esp(0x01000801))
        put(self.mod_a / "B.esp", _m_esp(0x01000802, "B1"))
        put(self.mod_a / "M.esm", _esp([], flags=1))
        pm = lambda nm: {"plugin": nm, "mod": "ModA"}
        cands = [pm("A.esp")]
        ef_on = {"bESLCellLoadBug": True}
        # R2 S1: dry_run + dedup + non-esp skip leaves disk untouched
        dr = relief.apply_layer1(self.ctx, [*cands, pm("a.esp"), pm("M.esm")], engine_fixes=ef_on, dry_run=True)
        ae((1, "NOT_REGULAR_ESP", None, 0), (len(dr[0]), dr[1][0]["reason"], dr[2], st.scan_formids(p)["flags"] & st.LIGHT_FLAG))
        # Save in ANOTHER profile blocks L1 (all_profiles=True)
        put(other_save := self.mo2 / "profiles/AltProf/saves/Alt.ess", make_sse_save(full=["Skyrim.esm", "A.esp"]))
        ae(([], "SAVE_REFERENCES_PLUGIN", None), (lambda r: (r[0], r[1][0]["reason"], r[2]))(relief.apply_layer1(self.ctx, cands, engine_fixes=ef_on)))
        other_save.unlink()
        # UTF-16LE DLL ref (incl. CJK) & PEX GetModByName+GetFormEx block L1; pure GetFormFromFile does NOT block L1
        for rel, raw, want in (
            ("SKSE/Plugins/u16.dll", "A.esp".encode("utf-16-le"), "DLL_PLUGIN_REFERENCE"),
            ("Scripts/x.pex", pex_bytes(["GetModByName", "GetFormEx", "A.esp"]), "PEX_MOD_INDEX_REFERENCE"),
        ):
            put(f := self.mod_a / rel, raw)
            ae(([], want), (lambda r: (r[0], r[1][0]["reason"]))(relief.apply_layer1(self.ctx, cands, engine_fixes=ef_on)))
            f.unlink()
        put(pf_ok := self.mod_a / "Scripts/ok.pex", pex_bytes(["GetFormFromFile", "A.esp"]))
        idx = vfs.build_reference_index(self.ctx, cands, progress_every=0)
        at(not idx["l1_hits"].get("a.esp") and bool(idx["hits"].get("a.esp")))
        pf_ok.unlink()
        # R2 S3: UTF-16LE CJK DLL ref + BSA .seq ref + anchored FACEGEN (jks_lux.esp must not block lux.esp)
        put(self.mod_a / "中文.esp", _m_esp(0x01000801, "C1"))
        put(self.mod_a / "lux.esp", _m_esp(0x01000802, "L1"))
        put(self.mod_a / "SKSE/Plugins/cjk.dll", "中文.esp".encode("utf-16-le"))
        put(self.mod_a / "meshes/actors/character/facegendata/facegeom/jks_lux.esp/00000802.nif", b"N")
        put(sb := self.mod_a / "SeqRef.bsa", bsa_file({"seq/lux.seq": b"\x01\x00\x00\x00"}))
        ix = vfs.build_reference_index(self.ctx, [pm("中文.esp"), pm("lux.esp")], progress_every=0)
        ae(("DLL_PLUGIN_REFERENCE", "SEQ_FILE"), (ix["l1_hits"].get("中文.esp"), ix["hits"].get("lux.esp")))
        sb.unlink()
        af(vfs.build_reference_index(self.ctx, [pm("lux.esp")], progress_every=0)["hits"].get("lux.esp"))
        # Form < 44 & interior CELL without bESLCellLoadBug block L1
        put(p, self._small_esp(0x01000801, form_ver=43))
        ae("UNSUPPORTED_FORM_VERSION", relief.apply_layer1(self.ctx, cands, engine_fixes=ef_on)[1][0]["reason"])
        put(p, self._small_esp(0x01000801, interior_cell=True))
        ae("ESL_CELL_LOAD_BUG_UNPROTECTED", relief.apply_layer1(self.ctx, cands, engine_fixes={"bESLCellLoadBug": False})[1][0]["reason"])
        # Happy path + stacked tx forward-dep LIFO + partial sibling mark_plugin_restored + chained/swap rev map + R3 S1 guards
        flg, skp, t1 = relief.apply_layer1(self.ctx, [*cands, pm("B.esp")], engine_fixes=ef_on)
        at(flg == ["A.esp", "B.esp"] and not skp and t1 and (self.mod_a / ".modops-relief/A.esp.L1.orig").is_file())
        ae("modops.relief.v1", rjson(self.mod_a / ".modops-relief/A.esp.json")["schema"])
        at(bool(st.scan_formids(p)["flags"] & st.LIGHT_FLAG))
        ab = rbytes(p)
        t2 = relief.sync_l2_receipt(self.ctx, "ModA", "A.esp", ab, ab, {0x01012345: 0x01000800})
        t2b = relief.sync_l2_receipt(self.ctx, "ModA", "A.esp", ab, ab, {0x01000800: 0x01000801, 0x01000801: 0x01000800})
        rev = relief.active_reverse_formid_map(self.ctx)
        ae((0x012345, 0x801, "NOOP"), (rev.get(("a.esp", 0x801)), rev.get(("a.esp", 0x800)), relief.restore_relief(self.ctx, plugin="NoSuch.esp", layer=2)["status"]))
        put(cp_keep := self.mp("ModOps - Conflict Patch/.modops-generate.json"), "{}")
        put(c_rec := self.mod_a / ".modops-compact/A.esp.json", "{}")
        ae([t2b], relief.restore_relief(self.ctx, tx_id=t2b)["unwound_txs"])
        at(c_rec.is_file() and cp_keep.is_file() and rjson(self.mod_a / ".modops-relief/A.esp.L2.json")["tx_id"] == t2)
        relief.mark_plugin_restored(self.ctx, "A.esp", layer=1)
        at(not (self.mod_a / ".modops-relief/A.esp.L1.orig").exists() and next(t for t in relief.load_tx_log(self.ctx)["transactions"] if t["tx_id"] == t1)["status"] == "ACTIVE")
        ae([t2, t1], relief.restore_relief(self.ctx, tx_id=t1)["unwound_txs"])
        t_bad = relief.record_tx(self.ctx, 2, "l2_compact", [relief._rec(2, "l2_compact", "A.esp", "ModA", SHA1)])
        with self.assertRaisesRegex(ValueError, "RELIEF_BACKUP_MISSING"): relief.restore_relief(self.ctx, tx_id=t_bad)
        relief.mark_plugin_restored(self.ctx, "A.esp", layer=2)
        ae(b"\xfa\x57\xc0\xde", vfs.PEX_MAGIC)

    def test_l2_37_types_book_coed_ctda_mods_vmad_hedr_regen_cht_and_lz4f(self):
        ae(37, len(vfs.l2_layouts()))
        old1, old2 = 0x01012345, 0x01012346
        ctda = struct.pack("<BBHfHHIIIiI", 0, 0, 0, 1.0, 0x0048, 0, old2, 0, 0, 0, 0)
        mods_ok = struct.pack("<II", 1, 2) + b"ab" + U32(old2) + U32(0)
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
        ae((0x01000801, old1), (
            struct.unpack_from("<I", rew, rew.index(b"DATA", rew.index(b"BSpell\0")) + 10)[0],
            struct.unpack_from("<I", rew, rew.index(b"DATA", rew.index(b"BSkill\0")) + 10)[0],
        ))
        for bad_rec, code in (
            (group("CONT", [record("CONT", old1, [edid("C"), sub("COED", struct.pack("<III", old1, old2, 0))])]), "UNSUPPORTED_REFERENCE_LAYOUT"),
            (group("STAT", [record("STAT", old1, [edid("S"), sub("MODS", b"\0" * 24)])]), "UNSUPPORTED_REFERENCE_LAYOUT"),
            (group("MISC", [record("MISC", old1, [edid("V"), sub("VMAD", b"\x05\x00\x02\x00\x00\x00")])]), "VMAD_UNSUPPORTED"),
        ):
            with self.assertRaisesRegex(compact.CompactSkip, code): vfs.transform(_esp([bad_rec], masters=("Skyrim.esm",)), mp_map, light=True)
        # R2 S3: low FormID (<0x800) under 1.70 + old==0 under 1.71 + variable-length fid bounds
        mk_hi = lambda ids, v: {"new_ids": ids, "masters": ["Skyrim.esm"], "new_records": len(ids), "hedr_version": v}
        at(all((v & 0xFFFFFF) >= 0x800 for v in vfs.allocation(mk_hi([0x01000010, 0x01000000], 1.70)).values())
           and (vfs.allocation(mk_hi([0x01000000], 1.71))[0x01000000] & 0xFFFFFF) >= 1)
        with self.assertRaisesRegex(compact.CompactSkip, "BAD_REFERENCE_LAYOUT"): vfs._spec_offsets(b"MISC", b"DATA", b"\x00\x00", ("fid", None, (0,)), None, lambda: "w")
        # Spill-only HEDR 1.70 -> 1.71
        big_ids = list(range(0x12000, 0x12000 + 2049))
        hinfo = {**mk_hi(big_ids, 1.70), "masters": [], "all_form_version_44": True}
        with self.assertRaisesRegex(compact.CompactSkip, "FORM_VERSION_TOO_OLD"): vfs.allocation(hinfo)
        hmap = vfs.allocation(hinfo, allow_hedr_upgrade=True)
        at(len(hmap) == 2049 and hinfo.get("_hedr_upgrade") and min(hmap.values()) == 1)
        big_esp = _esp([group("MISC", [record("MISC", i, [edid(f"M{i}")]) for i in big_ids])], version=1.70)
        rew2, st2 = vfs.transform(big_esp, hmap, light=True, upgrade_hedr=True)
        at(abs(vfs.read_tes4(rew2, len(rew2))["version"] - 1.71) < 1e-4 and vfs.validate_rewrite(big_esp, rew2, hmap, st2, upgrade_hedr=True))
        # Regen dependents + Step-6 invalidation + R2 S4 restore_compact_cli L4 block & live guard
        put(cp_rec := self.mp("ModOps - Conflict Patch/.modops-generate.json"), "{}")
        put(self.mod_a / "A.esp", _m_esp(0x01012345, "M1"))
        ae("HAS_ACTIVE_DEPENDENTS", compact.compact_one(self.ctx, "A.esp", provider="ModA", allow=True, dependents=["RealPatch.esp"])["reason"])
        r_ok = compact.compact_one(self.ctx, "A.esp", provider="ModA", allow=True, dependents=["ModOps - Conflict Patch.esp", "DynDOLOD.esp"])
        at(r_ok["status"] == "COMPACTED" and "ModOps - Conflict Patch.esp" in r_ok["invalidated_generators"] and not cp_rec.exists())
        ae(0x012345, relief.active_reverse_formid_map(self.ctx).get(("a.esp", 0x800)))
        put(cp_rec, "{}")
        relief.record_tx(self.ctx, 4, "l4_esmify", [relief._rec(4, "l4_esmify", "A.esp", "ModA", SHA1)])
        with self.assertRaisesRegex(modops.ModopsError, "RELIEF_HIGHER_LAYER_ACTIVE"): compact.restore_compact_cli(self.ctx, "A.esp")
        relief.mark_plugin_restored(self.ctx, "A.esp", layer=4)
        compact.restore_compact_cli(self.ctx, "A.esp")
        af(cp_rec.exists())
        with mock.patch.object(modops, "skyrim_running", return_value=True):
            ae(1, modops.main(["restore-relief", "--mo2", str(self.mo2), "--game", str(self.game), "--profile", self.ctx.profile]))
        # LZ4F compressed BSA v105 ref scanning + corrupt UNREADABLE_COMPRESSED_BSA
        bsa_p = self.mod_a / "Test.bsa"
        for raw_b, want_h, want_c in (
            (_bsa_lz4f("scripts/ref.pex", pex_bytes(["GetFormFromFile", "A.esp"])), "ARCHIVE_SCRIPT_DLL_REFERENCE", None),
            (_bsa_lz4f("scripts/ref.pex", b"bad", corrupt=True), "ARCHIVE_SCRIPT_DLL_REFERENCE", "UNREADABLE_COMPRESSED_BSA"),
            (b"BSA\0truncated", "ARCHIVE_UNVERIFIED", "UNREADABLE_COMPRESSED_BSA"),
        ):
            put(bsa_p, raw_b)
            ix = vfs.build_reference_index(self.ctx, [{"plugin": "A.esp", "mod": "ModA"}], progress_every=0)
            ae((want_h, want_c), (ix["hits"].get("a.esp"), ix["archive_blocks"][0]["code"] if ix["archive_blocks"] else None))
        bsa_p.unlink()

    def test_l3_merge_l4_esmify_pack_bsa_and_unwind_floor_restore(self):
        put(self.pf("modlist.txt"), "+Heavy\n+P4\n+P3\n+P2\n+P1\n+ModA\n")
        put(self.pf("plugins.txt"), "*Skyrim.esm\n*A.esp\n*P1.esp\n*P2.esp\n*P3.esp\n*P4.esp\n*Heavy.esp\n")
        put(self.pf("loadorder.txt"), "Skyrim.esm\nA.esp\nP1.esp\nP2.esp\nP3.esp\nP4.esp\nHeavy.esp\n")
        put(self.mod_a / "A.esp", self._small_esp(0x01000801))
        for i in range(1, 5):
            md(d := self.mp(f"P{i}"))
            put(d / f"P{i}.esp", _m_esp(0x800 + i, f"Ov{i}", flags=st.LIGHT_FLAG))
        md(hdir := self.mp("Heavy"))
        put(hdir / "Heavy.esp", _esp([group("REFR", [record("REFR", 0x01001000 + i, [sub("NAME", U32(0x10))]) for i in range(2005)])], masters=("Skyrim.esm",)))
        # R2 S2: _build_merged_esl rejections (LOCALIZED, Form-43, self-ref), IGNORED, XXXX, MAST prune, _enable_mod, _hoist_esms, _tes4_hash, BSA v105
        p_loc, p_v43, p_ign, p_big = (self.base / n for n in ("Loc.esp", "V43.esp", "Ign.esp", "Big.esp"))
        put(p_loc, _m_esp(0x801, "L", flags=0x280))
        put(p_v43, _m_esp(0x801, "V", flags=0x200, form_ver=43))
        put(p_ign, _esp([group("MISC", [record("MISC", 0x801, [edid("I")], flags=0x1000), record("MISC", 0x802, [edid("K")])])], masters=("Skyrim.esm", "Unused.esm"), flags=0x200))
        bd = b"X" * 70000 + b"\0"
        bs = b"XXXX" + struct.pack("<HI", 4, len(bd)) + b"DESC" + struct.pack("<H", 0) + bd
        put(p_big, _esp([group("BOOK", [struct.pack("<4sIIIIHH", b"BOOK", len(edid("B") + bs), 0, 0x803, 0, 44, 0) + edid("B") + bs])], masters=("Skyrim.esm",), flags=0x200))
        ae(("LOCALIZED_UNSUPPORTED", "UNSUPPORTED_FORM_VERSION", "SELF_OR_MERGED_MASTER_REF"), (
            relief._build_merged_esl([("Loc.esp", p_loc)], self.base / "m1.esp")[1],
            relief._build_merged_esl([("V43.esp", p_v43)], self.base / "m2.esp")[1],
            relief._build_merged_esl([("Ign.esp", p_ign), ("Skyrim.esm", self.game / "Data/Skyrim.esm")], self.base / "m3.esp")[1],
        ))
        bok, berr = relief._build_merged_esl([("Ign.esp", p_ign), ("Big.esp", p_big)], om := self.base / "m4.esp")
        at(berr is None and bok["masters"] == ["Skyrim.esm"] and bok["records"] == 2 and b"XXXX" in rbytes(om))
        at(relief._tes4_hash("abcdef", ".dds") != relief._tes4_hash("abxdef", ".dds"))
        raw_v = relief.write_bsa_v105(bo := self.base / "v105.bsa", [("textures/z.dds", b"Z"), ("sound/voice/m/a.fuz", b"V"), ("misc/noext", b"N"), ("misc/ß.txt", b"S")])
        at(len(vfs.bsa_inventory(bo)) == 4 and (struct.unpack_from("<I", raw_v, 32)[0] & 0x12) == 0x12 and b"\xdf.txt\x00" in raw_v)
        with self.assertRaisesRegex(ValueError, "BSA_NON_CP1252_PATH"): relief.write_bsa_v105(self.base / "bad_cjk.bsa", [("textures/中文.dds", b"X")])
        # R3 S2A: unsupported VMAD ESL splits without poisoning adjacent window
        put(self.mp("P0/P0.esp"), _esp([group("MISC", [record("MISC", 0x800, [edid("V"), sub("VMAD", b"\x05\x00\x02\x00\x00\x00")])])], masters=("Skyrim.esm",), flags=st.LIGHT_FLAG))
        put(self.pf("modlist.txt"), "+Heavy\n+P4\n+P3\n+P2\n+P1\n+P0\n+ModA\n")
        put(self.pf("plugins.txt"), "*Skyrim.esm\n*A.esp\n*P0.esp\n*P1.esp\n*P2.esp\n*P3.esp\n*P4.esp\n*Heavy.esp\n")
        put(self.pf("loadorder.txt"), "Skyrim.esm\nA.esp\nP0.esp\nP1.esp\nP2.esp\nP3.esp\nP4.esp\nHeavy.esp\n")
        ae(3, relief.estimate_layer3_savings(self.ctx, force=True))
        with mock.patch.object(relief, "LIGHT_MERGE_TRIGGER", 5):
            ae((0, 3), (relief.estimate_layer3_savings(self.ctx, assumed_light=("P1.esp", "NoSuch.esp")),
                        relief.estimate_layer3_savings(self.ctx, assumed_compacted=("A.esp", "a.esp"))))
        # L3 dormant, rollback, merge; L4 dormant, predicates, rollback, esmify
        ae("DORMANT", relief.apply_layer3(self.ctx)["status"])
        ae("ROLLED_BACK", relief.apply_layer3(self.ctx, force=True, loot_fn=lambda _c: (_ for _ in ()).throw(RuntimeError("LOOT_BOOM")))["status"])
        m3 = relief.apply_layer3(self.ctx, force=True)
        at(m3["status"] == "MERGED" and len(m3["merged"]) == 4 and (self.mp("ModOps - Light Patch Merge/ModOps - Light Patch Merge 1.esp")).is_file())
        ae("DORMANT", relief.apply_layer4(self.ctx, spec_count=100_000)["status"])
        for raw, why in (
            (_esp([group("LAND", [record("LAND", 0x100, [])])], masters=("Skyrim.esm",)), "MASTER_OVERRIDE_LAND"),
            (_esp([group("ACHR", [record("ACHR", 0x01000900, [])])], masters=("Skyrim.esm",)), "NEW_NON_PERSISTENT_ACHR"),
            (_esp([group("CELL", [record("CELL", 0x200, [sub("DATA", b"\x00")])])], masters=("Skyrim.esm",)), "EXTERIOR_WRLD_CELL_OVERRIDE"),
            (_esp([group("QUST", [record("QUST", 0x01000300, [sub("DNAM", b"\x01\x00")])])], masters=("Skyrim.esm",)), "MISSING_SEQ_FOR_START_ENABLED_QUEST"),
        ):
            put(tmp_p := hdir / "Bad.esp", raw)
            ae(why, relief._esmify_check(tmp_p, ["Skyrim.esm"], hdir)[1])
            tmp_p.unlink()
        rb4 = relief.apply_layer4(self.ctx, force=True, spec_count=660_000, loot_fn=lambda _c: (_ for _ in ()).throw(RuntimeError("BAD_ORDER")))
        at(rb4["status"] == "ROLLED_BACK" and "ESMIFY_ROLLBACK_POST_LOOT" in rb4["reason"] and not (vfs.read_tes4(hb := rbytes(hdir / "Heavy.esp"), len(hb))["flags"] & 1))
        ok4 = relief.apply_layer4(self.ctx, force=True, spec_count=660_000)
        at(ok4["status"] == "ESMIFIED" and ok4["esmified"] == ["Heavy.esp"] and bool(vfs.read_tes4(hb2 := rbytes(hdir / "Heavy.esp"), len(hb2))["flags"] & 1))
        # Shared batch Pack ESL BSA + exclusions + CJK/mixed-case/skip-conflict/dry_run/crash-safe retry restore
        ae("NO_ELIGIBLE_ASSETS", relief.pack_loose_asset_packs(self.ctx, force=True)["status"])
        put(self.mod_a / "Textures/MixCase.dds", b"DDS_DATA")
        put(self.mod_a / "textures/中文.dds", b"CJK")
        put(self.mod_a / "textures/overlap.dds", b"LOOSE")
        put(self.mp("ModOps - Light Patch Merge/textures/overlap.dds"), b"MERGE")
        put(self.mod_a / "skse/plugins/keep.dll", b"DLL")
        put(self.mod_a / "meshes/actors/character/facegendata/x.nif", b"FACE")
        ae(("DORMANT", 1), (relief.pack_loose_asset_packs(self.ctx)["status"], len(relief.pack_loose_asset_packs(self.ctx, force=True, dry_run=True)["packs"])))
        pk = relief.pack_loose_asset_packs(self.ctx, force=True)
        at(pk["status"] == "PACKED" and pk["packs"][0]["files"] == 1 and not (self.mod_a / "Textures/MixCase.dds").exists() and (self.mod_a / "textures/中文.dds").is_file() and (self.mod_a / "textures/overlap.dds").is_file())
        ae(1, len(vfs.bsa_inventory(self.mp("ModOps - Asset Pack/ModOps - Asset Pack 1.bsa"))))
        put(self.mod_a / "textures/b.dds", b"D2")
        ae("ModOps - Asset Pack 2.esp", relief.pack_loose_asset_packs(self.ctx, force=True)["packs"][0]["esl"])
        # Stack L1 + unwind-floor restore + mid-restore unlink crash preserves stashed files for retry
        relief.apply_layer1(self.ctx, [{"plugin": "A.esp", "mod": "ModA"}], engine_fixes={"bESLCellLoadBug": True})
        dr = relief.restore_relief(self.ctx, layer=2, dry_run=True)
        at(dr["status"] == "DRY_RUN" and dr["floor_layer"] == 2 and len(dr["unwound_txs"]) == 4)
        bak4 = hdir / ".modops-relief/Heavy.esp.L4.orig"
        good_b = rbytes(bak4)
        put(bak4, good_b + b"X")
        with self.assertRaisesRegex(ValueError, "RELIEF_BACKUP_HASH_MISMATCH"): relief.restore_relief(self.ctx, layer=2)
        put(bak4, good_b)
        with mock.patch("pathlib.Path.unlink", side_effect=OSError("BUSY")):
            with self.assertRaises(OSError): relief.restore_relief(self.ctx, layer=2)
        rs = relief.restore_relief(self.ctx, layer=2)
        at(rs["status"] == "RESTORED" and not (self.mp("ModOps - Light Patch Merge/ModOps - Light Patch Merge 1.esp")).exists())
        at((self.mod_a / "Textures/MixCase.dds").is_file() and bool(st.scan_formids(self.mod_a / "A.esp")["flags"] & st.LIGHT_FLAG))
        # R3 S5A capacity rollback note (before synthetic _hoist_esms plugins.txt)
        self.ctx.pack_assets = True
        with mock.patch.object(relief, "apply_layer1", side_effect=RuntimeError("BOOM")), mock.patch.object(relief, "restore_relief", side_effect=ValueError("RB_ERR")), mock.patch.object(relief, "_act_txs", side_effect=[[], [{"tx_id": "tx-x"}]]):
            with self.assertRaises(RuntimeError) as cm_e: st.capacity(self.ctx, fix=True)
            at(any("RB_ERR" in n for n in getattr(cm_e.exception, "__notes__", ())))
        self.ctx.pack_assets = False
        # _enable_mod flip + _hoist_esms mid-master comment/disabled esp + CLI check
        put(self.pf("modlist.txt"), "-ModOps - Light Patch Merge\n+ModA\n")
        relief._enable_mod(self.ctx, "ModOps - Light Patch Merge")
        ae(["+ModOps - Light Patch Merge", "+ModA"], rtxt(self.pf("modlist.txt")).splitlines())
        put(self.pf("plugins.txt"), "# h\n*Skyrim.esm\n# mid\nOff.esp\n*L.esl\n*N.esp\n*H.esp\n")
        relief._hoist_esms(self.ctx, ["H.esp"], {}, {}, active=["Skyrim.esm", "L.esl", "N.esp", "H.esp"])
        ae(["# h", "*Skyrim.esm", "# mid", "*L.esl", "*H.esp", "Off.esp", "*N.esp"], rtxt(self.pf("plugins.txt")).splitlines())
        cmds = {r["name"] for r in json.loads((ROOT / "config/qa-tables.json").read_text("utf-8"))["cli"]["commands"]}
        at("restore-relief" in cmds and "pack-bsa" not in cmds and "compact-esl" not in cmds)

class V1112dGlobalAndGatesTests(FakeMO2, unittest.TestCase):
    def test_scale_8k_10k_and_engine_fixes_v7_v6(self):
        ae((800_000, 10000), (vfs.FAIL_THRESHOLD, sz.SIZE_MAX))
        hw = lambda r, v=32: {"system": {"ram_bytes": int(r * (1 << 30))}, "gpu": {"vram_bytes": v << 30}}
        hw10 = hw(32)
        at(sz.hardware_ceiling_check(hw10, target_mods=10000, commit_gib=64, bsas=1200, full_plugins=200, light_plugins=3000, oar_animations=20000)["ok"])
        at(sz.hardware_ceiling_check(hw(31.4), target_mods=10000, commit_gib=63.2)["ok"])
        for kw, code in (
            ({"hardware": hw(16, 24), "target_mods": 8000, "commit_gib": 32}, "RAM_FLOOR"),
            ({"hardware": hw(20, 24), "target_mods": 7500, "commit_gib": 40}, "COMMIT_FLOOR"),
            ({"hardware": hw10, "target_mods": 10000, "bsas": 1801}, "BSA_CAP"),
            ({"hardware": hw10, "target_mods": 10000, "bsas": 1500, "full_plugins": 200, "light_plugins": 5000}, "STDIO_HANDLES"),
            ({"hardware": hw10, "target_mods": 10000, "oar_animations": 31000}, "OAR_ANIMATIONS"),
        ):
            r = sz.hardware_ceiling_check(**kw)
            at(not r["ok"] and any(code in b for b in r["blockers"]), (code, r["blockers"]))
        for bad in ("[Patches]\n; ini\niMaxStdIO = 8192\n", "[Patches]\niMaxStdIO = 1\niMaxStdIO = 2\n", "[Patches]\nbMaxStdIO = true\nMaxStdIO = 1\n"):
            at(bool(st.parse_engine_fixes_toml(bad)["errors"]))
        ae("256", st.parse_engine_fixes_toml("[Patches]\niSaveGameMaxSize = 256#MB\n")["sections"]["patches"]["isavegamemaxsize"][2])
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+EF\n")
        ef = self.mp("EF/SKSE/Plugins/EngineFixes.toml")
        for bad_c in ("[Patches]\nbMaxStdIO = True\n", "[Patches]\nbmaxstdio = true\n"):
            put(ef, bad_c)
            at(bool(st.check_engine_fixes(self.ctx)["wrong"]))
        put(ef, _EF_V7)
        ae(("v7", False), (st.parse_engine_fixes_toml(_EF_V7)["schema_version"], st.check_engine_fixes(self.ctx)["bESLCellLoadBug"]))
        put(self.mp("EF/SKSE/Plugins/SSEDisplayTweaks.ini"), "[Render]\nFramerateLimit=60\n")
        tune = lambda: st.tune(self.ctx, fps=60, vrr="off", hardware={"width": 1920, "height": 1080, "refresh_hz": 60})
        tune()
        txt_v7 = rtxt(ef)
        at(all(s in txt_v7 for s in ("bESLCellLoadBug = true", "iSaveGameMaxSize = 256", "iMaxStdIO = 8192", "bSaveScreenshots = false")) and st.check_engine_fixes(self.ctx)["bESLCellLoadBug"])
        put(ef, "[Patches]\nbMaxStdIO = true\niSaveGameMaxSize = 128\niMaxStdIO = 4096\n[MemoryManager]\nbOverrideMemoryManager = true\n")
        tune()
        ain("bESLCellLoadBug = true", rtxt(ef))
        put(ef, _EF_V6)
        at(any("ENGINE_FIXES_LEGACY_V6" in n for n in tune()["notes"]) and "bESLCellLoadBug" not in rtxt(ef) and "MaxStdIO = 8192" in rtxt(ef))

    def test_multi_forge_scoring_curate_archive_gate_quarantine_and_pe848(self):
        ae((300, 200, 100, 50, None, None, None), (
            src.score_release_asset("Mod-1.7.104.7z"), src.score_release_asset("Mod-NG.zip"),
            src.score_release_asset("Mod-1.6.1170.zip"), src.score_release_asset("Mod.zip"),
            src.score_release_asset("Mod-VR.zip"), src.score_release_asset("Mod-1.5.97.pdb"),
            src.score_release_asset("Mod-VR.zip", tag="v1.7.104"),
        ))
        # R2/R3 S6B: sidecar anchoring, tag-scoped URLs (%2F ok, numeric/port/traversal blocked), repo-backed pins, browser_download_url, score_assets=True on single bad asset
        ae(("", SHA1, ""), (src._extract_sha256_for("Mod.zip", sidecar_text=f"{SHA1}  Part2-Mod.zip\n"), src._extract_sha256_for("Mod.zip", sidecar_text=SHA1, exact_sidecar=True), src._extract_sha256_for("Mod.zip", sidecar_text=SHA1)))
        at(src._tag_scoped_url("gitlab", "org/mod", "https://gitlab.com/api/v4/projects/org%2Fmod/packages/generic/m/1.0/a.zip"))
        for k, r, u in (("github", "u/r", "https://github.com/u/r/releases/download/v1/../x.zip"), ("gitlab", "u/r", "https://gitlab.com/api/v4/projects/42/packages/x.zip"), ("gitlab", "u/r", "https://x@gitlab.com:8443/api/v4/projects/u%2Fr/packages/x.zip")):
            af(src._tag_scoped_url(k, r, u))
        at(not any(map(src._safe_arc, ("CON.zip", "NUL.7z", "bad.zip ", "x:y.zip"))))
        for bad_m in ({"kind": "gitlab", "repo": "org/mod", "tag": "v1.0", "sha256": SHA1, "url": "https://gitlab.com/evil/mod/-/releases/v1.0/downloads/a.zip"},
                      {"kind": "codeberg", "repo": "a/b/c"}, {"kind": "direct", "url": "https://github.com/a/b/releases/download/v1/x.zip"}):
            af(src._pin_ok(bad_m) or src._mirror_ok(bad_m))
        gh_e = {"name": "GH", "kind": "github", "repo": "u/r", "url": None}
        gh_rel = {"tag_name": "v1.0", "assets": [{"name": "M.7z", "url": "https://api.github.com/a/1", "browser_download_url": "https://github.com/u/r/releases/download/v1.0/M.7z", "digest": f"sha256:{SHA1}"}]}
        ae("https://github.com/u/r/releases/download/v1.0/M.7z", src.resolve_preferred_source(gh_e, mirrors=[gh_e], github_fn=lambda _r: gh_rel)["url"])
        ae("NO_COMPATIBLE_RELEASE_ARCHIVE", src.resolve_preferred_source(gh_e, mirrors=[gh_e], github_fn=lambda _r: {"tag_name": "v1", "assets": [{"name": "M-VR.7z", "browser_download_url": "https://github.com/u/r/releases/download/v1/M-VR.7z", "digest": f"sha256:{SHA1}"}]}, score_assets=True)["reason"])
        ae("UNPINNED_RELEASE_ASSET", src.resolve_preferred_source(gh_e, mirrors=[gh_e], github_fn=lambda _r: {"tag_name": "", "assets": gh_rel["assets"]})["reason"])
        gl_rel = {"tag_name": "v2.0", "description": f"Mod-1.7.104.zip sha256: {SHA1}", "assets": {"links": [
            {"name": "Mod-1.6.1170.zip", "direct_asset_url": "https://gitlab.com/org/mod/-/releases/v2.0/downloads/Mod-1.6.1170.zip"},
            {"name": "Mod-1.7.104.zip", "direct_asset_url": "https://gitlab.com/org/mod/-/releases/v2.0/downloads/Mod-1.7.104.zip"},
        ]}}
        cb_rel = {"tag_name": "v3.0", "assets": [
            {"name": "CB-NG.7z", "browser_download_url": "https://codeberg.org/u/r/releases/download/v3.0/CB-NG.7z"},
            {"name": "CB-NG.7z.sig.sha256", "browser_download_url": "https://codeberg.org/u/r/releases/download/v3.0/CB-NG.7z.sig.sha256"},
            {"name": "CB-NG.7z.sha256", "browser_download_url": "https://codeberg.org/u/r/releases/download/v3.0/CB-NG.7z.sha256"},
        ]}
        gl_e = {"name": "GL", "kind": "gitlab", "repo": "org/mod", "modid": 101}
        ae("NO_SINGLE_RELEASE_ARCHIVE", src.resolve_preferred_source(gl_e, mirrors=[gl_e], gitlab_fn=lambda _r: gl_rel, prefer_fresh=True)["reason"])
        got_gl = src.resolve_preferred_source(gl_e, mirrors=[gl_e], gitlab_fn=lambda _r: gl_rel, prefer_fresh=True, score_assets=True)
        ae(("gitlab", "Mod-1.7.104.zip", SHA1), (got_gl["kind"], got_gl["archive"], got_gl["sha256"]))
        cb_e = {"name": "CB", "kind": "codeberg", "repo": "u/r", "modid": 102}
        got_cb = src.resolve_preferred_source(cb_e, mirrors=[cb_e], codeberg_fn=lambda _r: cb_rel, sidecar_fn=lambda u: SHA1 if ".sig." in u else f"{SHA2}  CB-NG.7z\n", prefer_fresh=True)
        ae(("codeberg", "CB-NG.7z", SHA2), (got_cb["kind"], got_cb["archive"], got_cb["sha256"]))
        wjson(mp_f := self.base / "mirrors.json", {"schema": "modops.direct-mirrors.v1", "mirrors": [cb_e]})
        cm = src.curate_mirrors(self.ctx, mirrors_path=mp_f, etag_cache=(et_f := self.base / "etag.json"), apply=True, codeberg_fn=lambda _r: cb_rel, sidecar_fn=lambda u: SHA1 if ".sig." in u else f"{SHA2}  CB-NG.7z\n")
        at(cm["applied"] and len(cm["updated"]) == 1 and et_f.is_file())
        ae(("gitlab", "codeberg"), (add.parse_url("https://gitlab.com/org/proj")["kind"], add.parse_url("https://codeberg.org/u/repo")["kind"]))
        for bad_u in ("https://github.com/owner/.git", "https://codeberg.org/owner/", "https://gitlab.com/org/proj/-/releases/v1%2F..%2Fv2", "https://codeberg.org/org/repo/releases/tag/%2e%2e"): ae("UNSUPPORTED_SOURCE", add.parse_url(bad_u)["verdict"])
        cb_pin = {**cb_e, "url": got_cb["url"], "sha256": SHA2, "tag": "v3.0"}
        oc_req = {"name": "CB", "kind": "nexus", "modid": 102, "fileid": 1}
        ae((0, 0), (lambda p: (len(p["groups"]["required"]), p["overall"]["total"]))(oc.owner_click_plan(required=[oc_req], mirrors=[cb_pin], quarantined={102: False})))
        ae((2, 1, 1), (
            oc.owner_click_plan(required=[oc_req, {**oc_req, "name": "C2", "fileid": 2}], mirrors=[cb_pin])["overall"]["total"],
            oc.owner_click_plan(required=[{**oc_req, "file_name": "CB-4.0.7z"}], mirrors=[cb_pin])["overall"]["total"],
            len(oc.owner_click_plan(needs_fomod_pin=[{"nexus_modid": 102, "file_id": 1, "name": "P"}])["needs_fomod_pin"]),
        ))
        for q in ({102}, {f"102:{SHA2}"}, {102: SHA2}, [SHA2], {"102:"}):
            ae(1, oc.owner_click_plan(required=[oc_req], mirrors=[cb_pin], quarantined=q)["overall"]["total"])
        # Archive magic (incl. .7z before 7z-missing & polyglot .zip before ZipFile parse), pre-extract safety gate, spoofed-size ZIP bomb
        put(bad_zip := self.base / "fake.zip", b"NOTAZIP")
        put(bad_7z := self.base / "fake.7z", b"NOT7Z!!")
        with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_MAGIC_MISMATCH"): modops.verify_archive_magic(bad_zip)
        with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_MAGIC_MISMATCH"): modops._extract(bad_7z, self.base / "o7", seven_zip=None)
        for bad_nm in ("../escape.txt", "foo:ads.txt", "sub/CON.txt", "NUL"):
            with zipfile.ZipFile(zp := self.base / f"bad_{abs(hash(bad_nm))}.zip", "w") as zf: zf.writestr(bad_nm, b"x")
            with self.assertRaises(modops.ModopsError): modops._extract(zp, self.base / f"out_{abs(hash(bad_nm))}")
        for slt in ("Type = PE\nOffset = 0\nPath = x.txt\nSize = 4\nAttributes = A\n", "Type = 7z\nOffset = 1024\nPath = x.txt\nSize = 4\nAttributes = A\n",
                    "Type = 7z\nOffset = 0\nPath = x.txt\nSize = 4\nAttributes = DL\n", "Type = 7z\nOffset = 0\nPath = .\nSize = 4\nAttributes = A\n"):
            with self.assertRaises(modops.ModopsError): modops._seven_zip_members(slt)
        buf_z = io.BytesIO()
        with zipfile.ZipFile(buf_z, "w") as zf: zf.writestr("a.txt", b"ok")
        put(zp_mz := self.base / "poly.zip", b"MZ" + b"\0" * 62 + buf_z.getvalue())
        with mock.patch.object(zipfile, "ZipFile", side_effect=AssertionError("MUST_NOT_OPEN")):
            with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_MAGIC_MISMATCH"): modops._extract(zp_mz, self.base / "po")
        with zipfile.ZipFile(zp_b := self.base / "bomb.zip", "w") as zf: zf.writestr("b.txt", b"A" * 10)
        with mock.patch.object(zipfile.ZipFile, "open", side_effect=lambda *_a, **_k: io.BytesIO(b"A" * 200)):
            with self.assertRaisesRegex(modops.ModopsError, "ARCHIVE_CAP_EXCEEDED"): modops._extract(zp_b, self.base / "bo")
        # validate_mirror_payload: exec, root dll, PE quarantine
        md(stg := self.base / "stg")
        for rel, raw, err_c in (
            ("bad.exe", b"MZ", "MIRROR_EXEC_REJECTED"),
            ("root.dll", b"MZ", "MIRROR_DLL_PATH_REJECTED"),
            ("SKSE/Plugins/bad_pe.dll", _pe_v5(indep=5, indep_ex=0, build_time=2_000_000_000), "MIRROR_PE_QUARANTINED"),
        ):
            put(fp := stg / rel, raw)
            with self.assertRaisesRegex(modops.ModopsError, err_c): modops.validate_mirror_payload(self.ctx, {"name": "M", "modid": 55}, stg, SHA1)
            fp.unlink()
        at(f"55:{SHA1}" in rjson(self.mo2 / "modops/.modops-mirror-quarantine.json"))
        # 848B PE gate + R2 S5 .bss zero-tail + ng_minor6_bad beats exact runtime
        pe_bss = bytearray(_pe_v5(indep=5, indep_ex=2, skse_req=0x02030010))
        struct.pack_into("<I", pe_bss, 0x190, 0x1000)
        struct.pack_into("<I", pe_bss, 0x198, 0x74C)
        for name, raw, want_st in (
            ("ok_zero_ts.dll", _pe_v5(build_time=0), "HEADER_OK"),
            ("ok_bss.dll", bytes(pe_bss[:0x94C]), "HEADER_OK"),
            ("bad_no_v5_future_ts.dll", _pe_v5(indep_ex=0, build_time=2_000_000_000), "HEADER_BAD"),
            ("bad_indep_ex_bit.dll", _pe_v5(indep_ex=6), "HEADER_BAD"),
            ("bad_skse_req.dll", _pe_v5(skse_req=0x02030011), "HEADER_BAD"),
            ("bad_ng_exact.dll", _pe_v5(runtimes=((1, 7, 104, 0),)) + _NG_BAD, "HEADER_BAD"),
        ):
            put(dp := self.base / name, raw)
            ae(want_st, st.parse_skse_version(dp)["status"], name)
