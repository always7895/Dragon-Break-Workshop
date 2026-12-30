import hashlib, json, os, struct, time, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fixture  # noqa: F401
from fixture import FakeMO2, ROOT, put, write_png
from _helpers import group as gp, plugin_bytes as pb, record as rc, sub as sb, z
import modops_autodebug as ad, modops_combat_qa as cqa, modops_conflict_patch as cp
import modops_conflicts as conflicts, modops_contracts_leaf as cl, modops_done as done
import modops_faceforward as ff, modops_finalscan as fs, modops_leveled as lv
import modops_lod as lod, modops_loggates as lg, modops_newgame as ng, modops_oar as oar
import modops_ready as ready, modops_rules as rules, modops_translate as tr
import modops_uiqa as uiqa, modops_vfs_engine as vfs, modops_worldqa as wq

SKY, pk, jl = "Skyrim.esm", struct.pack, json.loads
ws = lambda s: pk("<H", len(b := s.encode())) + b


def _ess(player="龍裔", comp=2, ext=False, bad_flt=0):
    h = pk("<II", 12, 1) + ws(player) + pk("<I", 5) + ws("W") + ws("1") + ws("N") + pk("<HffQIIH", 0, 0, 1, 0, 1, 1, comp)
    bo, pi, ix = 21 + len(h), b"\1" + ws(SKY) + b"\0\0", 4 if ext else 2
    s_rec = (pk("<II", 0, 0) if ext else pk("<HH", 0, 0)) + pk("<I", 0)
    pap = (pk("<H", 2) + (pk("<HI", 0xFFFF, 1) if ext else pk("<H", 1)) + ws("Q")
           + pk("<I", 1) + s_rec + pk("<I", 2) + b"\0" * (2 * (8 + ix + 8))
           + pk("<I", 0) + pk("<I", 0) + pk("<II", 0, 3) + b"\0" * (3 * 9))
    g3 = pk("<II", 1000, 0) + pk("<II", 1001, len(pap)) + pap
    fp = 5 + len(pi)
    if bad_flt == 1: bd = b"N" + pk("<I", len(pi)) + pi + b"\1" * 60
    else:
        g3o = (bo - 4) if bad_flt == 2 else (bo + fp + 100)
        flt = pk("<25I", bo + fp + 100 + len(g3), 0, 0, 0, 0, g3o, 0, 0, 1, *(0,) * 16)
        bd = b"N" + pk("<I", len(pi)) + pi + flt + g3
    q, r = divmod(max(0, len(bd) - 15), 255)
    cd = (bytes([len(bd) << 4]) + bd if len(bd) < 15 else b"\xf0" + b"\xff" * q + bytes([r]) + bd) if comp == 2 else zlib.compress(bd)
    return b"TESV_SAVEGAME" + pk("<I", len(h)) + h + b"\0\0\0\0" + pk("<II", len(bd), len(cd)) + cd


def _skse(magic=b"SKSE", bad=0, tail=b""):
    return pk("<4sIIIIIIIIII", magic, 1, 0x02020600, 0x01070680, 1, 1, 1, 16 + bad, 0x41424344, 1, 4) + b"abcd" + tail


def _ec(subs, mh=b"\1" * 8, rn=b"\0" * 8, wf=()):
    return gp("WRLD", rc("WRLD", 60, [sb("EDID", z("T")), sb("MHDT", mh), sb("RNAM", rn), *wf])
              + gp(60, gp(0, gp(0, rc("CELL", 0x900, subs), 5), 4), 1))


class WaveV1112eTrack3Tests(FakeMO2, unittest.TestCase):
    def _prof(self, mods, plgs):
        for fn, pre, it in (("modlist.txt", "+", mods), ("plugins.txt", "*", plgs), ("loadorder.txt", "", plgs)):
            put(self.pf(fn), "".join(f"{pre}{x}\n" for x in it))
        vis = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        return conflicts.effective_load_order([SKY, *plgs], vis), vis

    def _puts(self, rows):
        for p, d in rows:
            put(p, d)

    def test_t3_1_cache_merkle_and_lod_patch(self):
        eq, ok, mp, x0 = self.assertEqual, self.assertTrue, self.mp, b"\0" * 12
        self._puts((
            (self.game / "Data" / SKY, pb([_ec([sb("EDID", z("E")), sb("DATA", b"\0\0"), sb("XCLC", x0), sb("XCWT", pk("<I", 24)), sb("TVDT", b"\0" * 8)])])),
            (mp("W") / "W.esp", pb([_ec([sb("DATA", b"\2\0"), sb("XCLC", x0), sb("XCWT", pk("<I", 24)), sb("XCLW", pk("<f", 5))],
                                        wf=[sb("CNAM", pk("<I", 9))])], [SKY])),
            (mp("D") / "DynDOLOD.esp", pb([gp("WRLD", rc("WRLD", 60, [sb("RNAM", pk("<IIII", 0, 1, 0x900, 0))]))], [SKY])),
            (mp("O") / "Occlusion.esp", pb([_ec([sb("DATA", b"\0\0"), sb("XCLC", x0), sb("TVDT", b"\5" * 8)], mh=b"\7" * 8)], [SKY])),
            (mp("S") / "meshes/g_SWAP.ini", "[F]\nGRAS 0x1|0x2\n"), (mp("S") / "meshes/o_SWAP.ini", "[F]\nSTAT 0x3|0x4\n"),
            (self.pf("Skyrim.ini"), "[Archive]\nsResourceArchiveList=Base.bsa\n"),
            (mp("W") / "W.ini", "[Archive]\nsResourceArchiveList=PluginExtra.bsa\n"),
            (mp("W") / "Base.bsa", b"x"), (mp("W") / "PluginExtra.bsa", b"x"),
        ))
        order, vis = self._prof("O D W S".split(), "W.esp DynDOLOD.esp Occlusion.esp".split())
        c = {}
        fp1 = cp.fingerprint(order, vis, cache=c)
        e = c[str(vis["w.esp"]["path"])]
        g1 = rules.inputs(self.ctx, "grass")["~bos_grass"]
        put(mp("S") / "meshes/o_SWAP.ini", "[F]\nSTAT 0x9|0xA\n")
        g2, pg_in = rules.inputs(self.ctx, "grass")["~bos_grass"], rules.inputs(self.ctx, "pgpatcher")
        snap = rules.pre_run_merkle_snapshot(self.ctx)
        no_marks_pre = not self.pf(rules.MARKS).exists()
        t0 = next(iter(snap))
        hit_why = rules.decide(self.ctx, t0, snap[t0], start="")[1]
        rules.decide(self.ctx, t0, "stale", start="RAN")
        inv_pre = self.ctx._pre_run_merkle is None
        r1, r2 = lod.build_lod_patch(self.ctx, order, vis), lod.build_lod_patch(self.ctx, order, vis)
        # Downstream ModOps - * and ModOps_CHT_Overrides.esp must NOT disturb LOD patch fingerprint/output
        self._puts(((mp("ModOps - CHT Fill") / "ModOps - CHT Fill.esp", pb([_ec([], wf=[sb("CNAM", pk("<I", 77))])], [SKY])),
                    (mp(tr.CHT_OVERRIDES_MOD) / tr.CHT_OVERRIDES_ESP, pb([], [SKY]))))
        o_ds, v_ds = self._prof("ModOps_CHT_Overrides|ModOps - CHT Fill|O|D|W|S".split("|"),
                                ["W.esp", "DynDOLOD.esp", "Occlusion.esp", "ModOps - CHT Fill.esp", tr.CHT_OVERRIDES_ESP])
        r_ds = lod.build_lod_patch(self.ctx, o_ds, v_ds)["status"]
        # Localized 0x80 pw FULL stripped when non-localized lr lacks FULL; lr MHDT preserved without Occlusion.esp
        self._puts(((mp("WL") / "WL.esp", pb([gp("WRLD", rc("WRLD", 60, [
            sb("EDID", z("T")), sb("FULL", pk("<I", 42)), sb("CNAM", pk("<I", 9))]))], [SKY], localized=True)),
                    (mp("DL") / "DynDOLOD.esp", pb([gp("WRLD", rc("WRLD", 60, [
            sb("EDID", z("T")), sb("MHDT", b"\x09" * 8), sb("RNAM", pk("<IIII", 0, 1, 0x900, 0))]))], [SKY]))))
        o_l2, v_l2 = self._prof(["DL", "WL"], ["WL.esp", "DynDOLOD.esp"])
        r_l2 = lod.build_lod_patch(self.ctx, o_l2, v_l2, out_dir=self.base / "lod2")
        b_l2 = (self.base / "lod2" / lod.LOD_PATCH_ESP).read_bytes()
        self.ctx.dry = True
        r_dry = lod.build_lod_patch(self.ctx, order, vis)["status"]
        self.ctx.dry = False
        r_emp = lod.build_lod_patch(self.ctx, [SKY, "W.esp"], vis)["status"]
        with open(mp(lod.LOD_PATCH_MOD) / lod.LOD_PATCH_ESP, "wb") as _: pass
        r_emp2 = lod.build_lod_patch(self.ctx, [SKY, "W.esp"], vis)["status"]
        eq((4, vis["w.esp"]["path"].stat().st_mtime_ns, g1, "", "GENERATED", "CURRENT", "CURRENT", "GENERATED", "DRY_RUN", "EMPTY", "EMPTY"),
           (len(e), e[1], g2, hit_why, r1["status"], r2["status"], r_ds, r_l2["status"], r_dry, r_emp, r_emp2))
        ok(no_marks_pre and inv_pre and not (mp(lod.LOD_PATCH_MOD) / lod.LOD_PATCH_ESP).exists()
           and b"FULL" not in b_l2 and b"MHDT\x08\x00" + b"\x09" * 8 in b_l2
           and "base.bsa" in pg_in and "pluginextra.bsa" in pg_in
           and fp1 != cp.fingerprint(order, vis, exclusions=("dyndolod.esm", "dyndolod.esp", "occlusion.esp"))
           and all(len(r) == 6 for r in rules._tree(mp("S"), False)) and rules._racily_clean(time.time_ns(), 1, 1)
           and rules._racily_clean(1, 1, 0) and rules._racily_clean(10**17, 1, time.time_ns() + rules._WIN_EPOCH_NS)
           and not rules._racily_clean(1, 1, 1) and r1["records"] >= 2 and r1["masters"] <= 250)

    def test_t3_2_ess_v12_and_skse_cosave(self):
        eq, ok, sv = self.assertEqual, self.assertTrue, self.pf("saves")
        for tag, comp, ext in (("lz4", 2, False), ("zlib", 1, True)):
            put(p := sv / f"s_{tag}.ess", _ess("龍裔Hero", comp, ext))
            d = vfs.save_details(p)
            d["full"].append("MUT")
            ok(d["verified"] and d["version"] == 12 and d["papyrus"] == {
                "version": 2, "strings": 1, "scripts": 1, "instances": 2, "active_scripts": 3, "suspended_stacks": None,
            } and "MUT" not in vfs.save_details(p)["full"])
            eq("龍裔Hero", ng.save_header(p)["player"])
        for tag, bf in (("trunc_flt", 1), ("oob_g3", 2)):
            put(bp := sv / f"{tag}.ess", _ess(bad_flt=bf))
            self.assertFalse(vfs.save_details(bp)["verified"])
        good = _skse()
        for bad in (_skse(b"ESKS"), _skse(bad=2), _skse(tail=b"\0")):
            with self.assertRaises(vfs.SaveFormatError):
                vfs.parse_skse_cosave(bad)
        self._puts([(sv / f"{nm}.{ex}", b) for nm, sk in (
            ("stub", b"cosave"), ("bad", _skse(b"ESKS")), ("zeros", b"\0" * 24), ("short", b"SKSE"), ("ok", good),
        ) for ex, b in (("ess", _ess()), ("skse", sk))])
        os.utime(sv / "bad.ess", (9e9, 9e9))
        st = {"advice": {}}
        ready._newest_save(self.ctx, st)
        pk_ok = vfs.parse_skse_cosave(good)
        eq((True, 1, 1, "PASS", "COSAVE_CORRUPT", "COSAVE_CORRUPT", "COSAVE_CORRUPT", "COSAVE_CORRUPT", "PASS"), (
            pk_ok["ok"], pk_ok["plugins"], pk_ok["chunks"], ng.cosave_status(sv, "stub")["status"],
            ng.cosave_status(sv, "stub", strict_binary=True)["reason"], ng.cosave_status(sv, "bad")["reason"],
            ng.cosave_status(sv, "zeros")["reason"], ng.cosave_status(sv, "short")["reason"], ng.cosave_status(sv, "ok")["status"],
        ))
        ok("bad.skse" in st["advice"].get("newest_save", ""))

    def test_t3_3_conflict_patcher_55plus_and_merges(self):
        eq, ok, mp = self.assertEqual, self.assertTrue, self.mp
        lvf = lambda es, ms=(): pb([gp("LVLI", rc("LVLI", 0x800, [
            sb("EDID", z("L")), sb("LVLD", b"\x14"), sb("LVLF", b"\1"), sb("LVLG", pk("<I", 0x111)),
            sb("LLCT", bytes([min(len(es), 255)])), *(sb("LVLO", pk("<HHIHBB", l, 0, f, 1, 0, 0)) for l, f in es),
        ]))], ms)
        es = [(1 + i % 5, 0x1000 + i) for i in range(260)]
        self._puts(((self.game / "Data" / SKY, lvf(es[:250])), (mp("A") / "A.esp", lvf(es[:255], [SKY])), (mp("B") / "B.esp", lvf(es[:250] + es[255:], [SKY]))))
        order, vis = self._prof(["B", "A"], ["A.esp", "B.esp"])
        an0, seq = lv.analyse(order, vis), iter(range(0x800, 0x900))
        par, kids = lv.split_over_255(lv.analyse(order, vis, split_over_255=True)["plan"][0], lambda: next(seq))
        co = cp.decode_sub("NPC_", "COED", pk("<III", 0x900, 0xFFFFFFFF, 0), [SKY], "A.esp", lambda _: "NPC_")
        co0 = cp.decode_sub("NPC_", "COED", pk("<III", 0x900, 0, 0), [SKY], "A.esp", lambda _: "NPC_")
        # Null COED owner & LVLG stay 0x00000000 even when own_idx > 0
        null_p = mp("NullL") / "NullL.esp"
        put(null_p, pb([gp("LVLI", rc("LVLI", 0x01000801, [
            sb("LVLG", pk("<I", 0)), sb("LLCT", b"\1"), sb("LVLO", pk("<HHIHBB", 1, 0, 0x10, 1, 0, 0)), sb("COED", pk("<III", 0, 0, 0)),
        ]))], [SKY]))
        nl_rec = lv.read_lists(null_p)["lists"][("nulll.esp", 0x801)]
        _, nl_raw = lv.row_record({"key": ("nulll.esp", 0x801), "entries": nl_rec["entries"], "record": nl_rec}, lambda k: k[1], own_idx=2)
        qh, sc, ca = pk("<hhH", 5, 2, 0), lambda n: pk("<H", len(n)) + n.encode() + b"\0\0\0", lambda b: ("CTDA", [bytes([b]) + b"\0" * 31])
        qfrag = qh + b"\0" + pk("<HHHIIHHH", 0, 0, 1, 0, 0x123, 5, 2, 0)
        # CTDA CIS1 preservation + dangling trailing OR cleared when appending loser clause
        c_cis = cp._merge_ctda_clauses([ca(0)], [ca(1), ("CIS1", [b"vA\0"])], [ca(2), ("CIS1", [b"vB\0"])])
        for err_rx, fn in (
            ("COED_OWNER_NOT_NPC", lambda: cp.decode_sub("NPC_", "COED", pk("<III", 0x900, 3, 0), [SKY], "A.esp", lambda _: "FACT")),
            ("", lambda: cp._vmad_scan(qh + b"\0", "NPC_", "VMAD", strict_end=True)),
            ("VMAD_NOT_SCRIPTS_ONLY", lambda: cp.vmad_parse(qfrag, "QUST")),
            ("QUST_VMAD_HAS_FRAGMENTS", lambda: cp.merge_qust_vmad(qh, qh, qfrag)),
            ("QUST_ALST_MISMATCH", lambda: cp.merge_qust_vmad(qh, qh, qh, alst_match=False)),
        ):
            with self.assertRaisesRegex(cp.Skip, err_rx):
                fn()
        ac0 = b"\0" * 18 + pk("<H", 1 << 8) + b"\0" * 4
        mk_n = lambda sp: gp("NPC_", rc("NPC_", 0x850, [sb("EDID", z("N")), sb("ACBS", ac0), sb("TPLT", pk("<I", 0)),
                                                        sb("SPCT", pk("<I", 1)), sb("SPLO", pk("<I", sp))]))
        mk_s = lambda n: gp("SPEL", rc("SPEL", 0x860, [sb("EDID", z("S")), sb("EFID", pk("<I", 0x20)), *[sb("EFIT", b"\0" * 12)] * n]))
        self._puts(((self.game / "Data" / SKY, pb([mk_n(0x10), mk_s(1)])),
                    (mp("LA") / "LA.esp", pb([mk_n(0x11), mk_s(2)], [SKY])),
                    (mp("WB") / "WB.esp", pb([mk_n(0x12), mk_s(1)], [SKY]))))
        o_br, v_br = self._prof(["WB", "LA"], ["LA.esp", "WB.esp"])
        m_br = cp.scan_order(o_br, v_br)
        for mv_ in m_br.values(): mv_["masters_set"] = {x.casefold() for x in mv_["masters"]}
        p_br, ot_br = {x.casefold(): i for i, x in enumerate(o_br)}, cp.type_lookup(m_br)
        with cp.Reader(m_br) as rdr_br:
            w_br = cp.Worlds(m_br, p_br, rdr_br, ot_br)
            b_rec = lambda rk_, sub_, cls_, tgs_: cp.build_record(
                {"rk": rk_, "winner": "wb.esp", "later_gen": [], "forwards": [
                    {"sub": sub_, "loser": "la.esp", "base": "skyrim.esm", "class": cls_, "reason": "R", "tags": tgs_}]},
                rdr_br, m_br, ot_br, p_br, w_br)
            it_npc = b_rec(("skyrim.esm", 0x850, b"NPC_"), "SPLO", "FORWARD_TAGGED", ["Actors.Spells"])
            it_spl = b_rec(("skyrim.esm", 0x860, b"SPEL"), "EFID", "FORWARD_A", [])
        v3 = {f"m{i}.esp": {"name": f"M{i}.esp", "path": Path(f"M{i}.esp")} for i in range(260)}
        o3 = [f"M{i}.esp" for i in range(260)]
        it = [("lvl", {"key": (f"m{i}.esp", 1), "type": "LVLI", "entries": [], "record": {"lvlg": None}}) for i in range(260)]
        big_l = [("lvl", {"key": ("m0.esp", 1), "type": "LVLI", "entries": [(("m0.esp", 1), 1, 1, None, (0, 0, 0))] * 600, "record": {"lvlg": None}})]
        eq((0, 1, 2, 2, 260, ("skyrim.esm", 0x900), pk("<II", 0xFFFFFFFF, 0), None, (2, [], (17,)), 2, 4,
            b"\x22\0", b"\x20\0", b"\x22\0", b"\x82\0", None, b"\2\0", [253, 7], [250, 10], 1, 4, 0, b"vA\0", b"vB\0", False, True, []), (
            len(an0["plan"]), len(an0["skipped"]), len(kids), len(par["entries"]), sum(len(k["entries"]) for k in kids),
            co[0].key, co[1], co0[1].key, cp._vmad_scan(qfrag, "QUST", "VMAD", strict_end=False),
            struct.unpack_from("<H", cp.merge_qust_vmad(qh, pk("<hhH", 5, 2, 1) + sc("W"), pk("<hhH", 5, 2, 1) + sc("L")), 4)[0],
            len(cp._merge_ctda_clauses([ca(0)], [ca(1), ca(0)], [ca(2), ca(4)])),
            cp._merge_cell_data(b"\2\0", b"\2\0", b"\x20\0"), cp._merge_cell_data(b"\0\0", b"\0\0", b"\x22\0"),
            cp._merge_cell_data(b"\0\0", b"\x20\0", b"\2\0", force_water=True),
            cp._merge_cell_data(b"\2\0", b"\x80\0", b"\2\0", water_only=True, force_water=True),
            cp._merge_cell_data(b"\0\0", b"\0\0", b"\2\0", water_only=True, force_water=False),
            cp._merge_cell_data(b"\0\0", None, b"\2\0", force_water=True),
            [len(p) for p in cp.partition(it, o3, v3)[0]], [len(p) for p in cp.partition(it, o3, v3, max_masters=250, jaccard=True)[0]],
            len(cp.partition(big_l, o3, v3, max_new_records=2)[1]), len(c_cis), c_cis[0][1][0][0] & 1, c_cis[1][1][0], c_cis[3][1][0],
            it_npc["unchanged"], it_spl["unchanged"], it_spl["applied"],
        ))
        ok(len(cp.LAYOUT) >= 55 and "AMMO" not in cp.LAYOUT and nl_rec["lvlg"] == (None, 0)
           and b"COED\x0c\x00" + b"\0" * 12 in nl_raw
           and all(dict(k["record"]["subs"])[b"LVLD"] == b"\0" and b"LVLG" not in dict(k["record"]["subs"]) for k in kids))

    def test_t3_4_cht_moe_oar_skypatcher_swf_esl(self):
        eq, ok, mp = self.assertEqual, self.assertTrue, self.mp
        for w in "拿著 蒙騙 懷表 宣布 分布 發布 手表 發現 魔族外來神祇".split():
            eq(([], w), (tr.chs_exclusive_sense_hits(w), tr.taiwan_unify(w)))
        orel, sp_rel = "meshes/actors/character/animations/OpenAnimationReplacer/Pack/1/config.json", "SKSE/Plugins/SkyPatcher/npc/t.ini"
        tp = b"\1\0\0\x80\x21" + b"\0" * 10 + b"Iron Sword\0"
        inn = b"\0\0\1\1\0" + pk("<H", (37 << 6) | len(tp)) + tp + b"\0\0"
        tp_fc = b"\1\0\0\x80\x80" + b"MyFont\0" + b"\0\0" + b"\0Iron Sword\0"
        inn_fc = b"\0\0\1\1\0" + pk("<H", (37 << 6) | len(tp_fc)) + tp_fc + b"\0\0"
        inn_no_end = b"\0\0\1\1\0" + pk("<H", (37 << 6) | len(tp)) + tp
        self._puts((
            (mp("An") / orel, '{"name":"Iron Sword","description":"Fast Slash","priority":7,"conditions":[{"k":1}]}'),
            (mp("SP") / sp_rel, b"filterByNpcs=Skyrim.esm|0x14:fullName=~Iron Sword~\r\n"),
            (swf_in := self.base / "h.swf", b"CWS\x0a" + pk("<I", 8 + len(inn)) + zlib.compress(inn)),
            (swf_fc := self.base / "fc.swf", b"FWS\x0a" + pk("<I", 8 + len(inn_fc)) + inn_fc),
            (swf_bad := self.base / "bad.swf", b"FWS\x0a" + pk("<I", 8 + len(inn_no_end)) + inn_no_end),
        ))
        self._prof(["An"], [])
        put(self.pf("plugins.txt"), "ModOps_CHT_Overrides.esp\n")
        tr.build_oar_cht_overlay(self.ctx, {"Iron Sword": "鐵劍", "Fast Slash": "快速斬擊"})
        oo = jl((mp(tr.CHT_OAR_MOD) / orel).read_text(encoding="utf-8"))
        (mp("An") / orel).unlink()
        pruned = tr.build_oar_cht_overlay(self.ctx, {"Iron Sword": "鐵劍"})["pruned"]
        sp_r = tr.strip_skypatcher_english_names(mp(), ["SP"], sp_out := mp("SP_Out"), dictionary={"Iron Sword": "鐵|劍:一~號"}, manifest_path=self.pf("m.json"))
        r_swf = tr._localize_swf_overlay(self.ctx, {"Interface/h.swf": swf_in, "Interface/fc.swf": swf_fc, "Interface/bad.swf": swf_bad},
                                         {"Iron Sword": "鐵劍\n二"}, profile_dir=self.pf())
        ov = mp(tr.CHT_OVERRIDES_MOD)
        t_ch, t_en = ((ov / f"Interface/Translations/ModOps_CHT_Overrides_{lg_}.txt").read_bytes() for lg_ in ("CHINESE", "ENGLISH"))
        out_swf, sp_b = (ov / "Interface/h.swf").read_bytes(), (sp_out / sp_rel).read_bytes()
        un = out_swf[:8] + zlib.decompress(out_swf[8:])
        pl_lines = self.pf("plugins.txt").read_text().splitlines()
        r_swf_empty = tr._localize_swf_overlay(self.ctx, {}, {}, profile_dir=self.pf())
        # Multi-face TTC where face 0 lacks cmap and face 1 has format-4 cmap for 'A' (65)
        f0 = pk(">IHHHH", 0x10000, 1, 0, 0, 0) + b"head" + pk(">III", 0, 0, 0)
        cm = pk(">HHHHI", 0, 1, 3, 1, 12) + pk(">HHHHHHHH", 4, 24, 0, 4, 0, 0, 0, 0) + pk(">HHHHH", 65, 65535, 0, 65, 65535)
        f1 = pk(">IHHHH", 0x10000, 1, 0, 0, 0) + b"cmap" + pk(">III", 0, 20 + len(f0) + 28, len(cm))
        ttc = b"ttcf" + pk(">IIII", 0x10000, 2, 20, 20 + len(f0)) + f0 + f1 + cm
        eq(("鐵劍", 7, [{"k": 1}], [orel.casefold()], [], 1, ["Interface/fc.swf", "Interface/h.swf"], None, True), (
            oo["name"], oo["priority"], oo["conditions"], pruned,
            fs._swf_fonts(b"CFX\x0a" + pk("<I", 15) + zlib.compress(b"\0\0\1\1\0\0\0")),
            cl.leak_counts(["<スキル=火球>"], frozenset(), tr.jp_shinjitai_chars())["japanese_left"],
            r_swf["written"], r_swf_empty["esp"], "A" in fs._ttf_glyphs(ttc),
        ))
        ok(bool(tr.half_s2t_hits("鐵制采礦干淨")) and tr.taiwan_unify("鐵制采礦干淨") == "鐵製採礦乾淨"
           and tr.taiwan_unify("供求關係[PAGEBREAK]") == "供需關係[PAGEBREAK]" and "狂暴" in cl.body("當生命<半血時，狀態=狂暴，耐力>50")
           and cl.leak_counts(["剣の試練"], frozenset(), tr.jp_shinjitai_chars())["japanese_left"] == 1
           and {"hp", "mcm"} <= tr.zero_cjk_allowlist() and len(tr.PEX_NOTIFICATIONS) == 52
           and len(sp_r) == 1 and not sp_b.startswith(b"\xef\xbb\xbf") and b"\r\n" in sp_b and "鐵 劍：一～號" in sp_b.decode()
           and r_swf["esp"] == tr.CHT_OVERRIDES_ESP and not (ov / tr.CHT_OVERRIDES_ESP).exists()
           and t_ch.startswith(b"\xff\xfe") and t_ch == t_en and "鐵劍\\n二" in t_ch.decode("utf-16")
           and pl_lines == ["*ModOps_CHT_Overrides.esp"] and not self.pf("plugins.txt").read_text().strip()
           and b"$ModOps_" in un and un[18:20] == b"\x80\x21")

    def test_t3_5_agi_qa_udr_seq_face_hud_ledger_bisect_done(self):
        eq, ok, mp = self.assertEqual, self.assertTrue, self.mp
        bc = rc("CELL", 0x900, [sb("EDID", z("I")), sb("FULL", pk("<I", 1)), sb("DATA", b"\1\0"), sb("LTMP", pk("<I", 0x10))], flags=0x20000)
        pf_c = rc("CELL", 0x900, [sb("EDID", z("I"))], flags=0x4000)
        wr = lambda ch, c_=bc: gp("CELL", gp(0, gp(0, c_ + gp(0x900, gp(0x900, ch, 9), 6), 3), 2))
        q_dial = gp("DIAL", rc("DIAL", 0x01000812, []) + gp(0x01000812, rc("INFO", 0x01000813, []), 7))
        str_tbl = pk("<IIII", 1, 13, 1, 0) + b"WhiterunHall\0"
        self._puts((
            (self.game / "Data" / SKY, pb([wr(
                rc("REFR", 0x901, [sb("NAME", pk("<I", 16)), sb("DATA", pk("<6f", 1, 2, 3, 0, 0, 0)), sb("XTEL", b"\0" * 4), sb("XLKR", pk("<II", 0, 1))])
                + rc("ACHR", 0x902, [sb("NAME", pk("<I", 17)), sb("DATA", pk("<6f", 4, 5, 6, 0, 0, 0))], flags=0x400))], localized=True)),
            (self.game / "Data/Strings/Skyrim_english.strings", str_tbl),
            (mp("Del") / "Del.esp", pb([wr(rc("REFR", 0x901, [], flags=32) + rc("ACHR", 0x902, [], flags=0x420), pf_c)], [SKY])),
            (mp("Del") / "DisabledOpt.esp", pb([], [SKY])),
            (mp("QM") / "Q.esp", pb([gp("QUST", rc("QUST", 0x810, [sb("EDID", z("SQ")), sb("DNAM", b"\1\0")])),
                                     q_dial, gp("STAT", rc("STAT", 0x811, [sb("MODL", z("custom/miss.nif"))]))], [SKY])),
            (mp("QM2") / "Mcm.esp", pb([gp("QUST", rc("QUST", 0x820, [sb("EDID", z("M")), sb("DNAM", b"\1\0")]))], [SKY])),
            (mp("OarM") / "meshes/actors/character/animations/OpenAnimationReplacer/S/1/config.json", '{"priority":10}'),
        ))
        order, vis = self._prof(["QM2", "QM", "Del"], ["Del.esp", "Q.esp", "Mcm.esp"])
        ur = vfs.build_udr_undelete_patch(self.ctx, jl('{"udr":{"winning":[{"origin":"Skyrim.esm","object_id":"000901","plugin":"Del.esp"},'
            '{"origin":"Skyrim.esm","object_id":"000999","plugin":"DisabledOpt.esp"}],'
            '"winning_persistent":[{"origin":"Skyrim.esm","object_id":"000902","plugin":"Del.esp"}]}}'), order, vis)
        ub = (mp(vfs.UDR_PATCH_MOD) / "ModOps_UDR_Undelete_1.esp").read_bytes()
        sr = vfs.build_seq_overrides(self.ctx, order, vis, have_assets=set())
        ur_empty = vfs.build_udr_undelete_patch(self.ctx, {"udr": {}}, order, vis)
        sr_empty = vfs.build_seq_overrides(self.ctx, [SKY], vis, have_assets=set())
        on_p, off_p, fp = self.base / "on.png", self.base / "off.png", self.base / "f.png"
        write_png(off_p, 320, 200, lambda x, y: (0, 0, 0) if y < 30 or y >= 170 else (80, 80, 80))
        write_png(on_p, 320, 200, lambda x, y: (0, 0, 0) if y < 30 or y >= 170 else ((240, 240, 240) if 30 <= y < 50 and 40 <= x < 80 else (80, 80, 80)))
        write_png(fp, 40, 40, lambda x, y: (20, 20, 20) if y < 20 else (210, 180, 160))
        bw = jl('{"combat_qa":{"status":"PASS"},"perf":{"status":"PASS"},"face_discoloration_fix":{"status":"PASS"}}')
        uq_f = jl('{"ui_qa":{"checks":[{"status":"FAIL","reason":"WIDGET_CLIPPED_BY_LETTERBOX","name":"dialogue"}]},"survey":{"missing_mesh_refs":["0x1"]}}')
        uq_r = {**uq_f, "blocking_defects": wq.visual_blocking_defects(uq_f)}
        led = jl('{"knob_history":{},"frozen_knobs":[],"last_metrics":{"g1":true}}')
        self.ctx.dry = True
        dr_dry = wq.dispatch_auto_repairs(self.ctx, uq_r, apply=True)
        self.ctx.dry = False
        wq.dispatch_auto_repairs(self.ctx, uq_r, apply=True)
        hud_mounted = "+ModOps_HUD_Overrides" in self.pf("modlist.txt").read_text()
        wq.dispatch_auto_repairs(self.ctx, {}, apply=True, gate_metrics={"g_clean": True})
        clean_saved = jl(self.pf(wq.REPAIR_LEDGER_FILE).read_text())["last_metrics"].get("g_clean")
        att = ad.attribute_crash_offline(self.ctx, {"plugins": ["Q.esp"], "assets": []})["probable_mod"]
        self._puts(((mp("P") / "P.esp", pb([], [SKY])), (mp("C") / "C.esp", pb([], [SKY, "P.esp"]))))
        self._prof(["C", "P"], ["P.esp", "C.esp"])
        sd = []
        bs = ad.reverse_mast_bisect(self.ctx, ["P", "C"], probe_fn=lambda dm, dp: (sd.append((dm, dp)) or "P" not in dm))
        bs_c = ad.reverse_mast_bisect(self.ctx, ["P", "C"], probe_fn=lambda dm, dp: "C" not in dm)
        restored = "+P" in self.pf("modlist.txt").read_text()
        put(self.pf(ad.BISECT_JOURNAL), '{"modlist.txt":"+Rec\\n"}')
        rec_ok = ad.recover_bisect_journal(self.ctx) and "+Rec" in self.pf("modlist.txt").read_text()
        m_fail = lg.merge_e4({"status": "FAIL"}, {"hdt_smp": {"status": "FAIL", "reason": "HDT_SMP_EXPLOSION"}})
        xa_g = lg.gate_audio_seq(self.ctx, "xaudio2 init failed", have_seq=set())
        xa_route = lg.classify_live_failures({"log_gates": {"e4": {"audio_seq": xa_g}}})["findings"][0]["action"]
        put(self.pf("modops-grass-auto.json"), '{"status":"DONE","fingerprint":"stale"}')
        with (mock.patch("modops_ready.gate", return_value={"ready": False, "blockers": ["B"], "checks": {}}),
              mock.patch("modops_ready.gate_lines", return_value=[]),
              mock.patch("modops_done._grass_cache_status", return_value="PASS"),
              mock.patch("modops_done._current_grass_fingerprint", return_value="cur")):
            d_rep = done.done_report(self.ctx, write=False)
            d_st, g_st = d_rep["status"], next(r["status"] for r in d_rep["rows"] if r["id"] == "grass")
        eq(("GENERATED", ["ModOps_UDR_Undelete_1.esp"], 2, "EMPTY", [("QM", "Q.esp", "meshes/custom/miss.nif")],
            ["Q.seq", "Mcm.seq"], ["Q.seq"], {},
            "WIDGET_CLIPPED_BY_LETTERBOX", "FACE_ALL_NOT_IN_VIEW", None, "FAIL", "PASS", "PASS", "XAUDIO2_ERROR", "audio_triage", "FAIL", "FAIL",
            {"WIDGET_CLIPPED_BY_LETTERBOX", "MISSING_MESH_MARKER"}, "QM", "PLANNED", True, True, "P", "C", "NOT_DONE"), (
            ur["status"], ur["plugins"], ur["records"], ur_empty["status"],
            vfs._missing_plugin_meshes(order, {k: v["path"] for k, v in vis.items()}, {"q.esp": "QM"}, set(), all_types=True),
            list(sr["seq_files"]), sr["voices_missing"], sr_empty["seq_files"],
            uiqa.tm_diff_widget_clip(on_p, off_p)["reason"],
            cqa.world_gate({**bw, "combat_vision": {"face-1": {"reason": "NOT_IN_VIEW"}}}),
            cqa.world_gate({**bw, "combat_vision": {"face-dummy": {"status": "PASS"}, "face-alvor": {"status": "FAIL"}}}),
            lg.gate_hdt_smp("NaN", max_actor_bound_r=4)["status"],
            lg.gate_audio_seq(self.ctx, "xaudio2 ok\nother error", have_seq=set())["status"],
            lg.gate_audio_seq(self.ctx, "xaudio2: 0 errors", have_seq=set())["status"],
            xa_g["reason"], xa_route, m_fail["status"],
            lg.gate_render_flicker([100, 30, 100])["status"],
            {d["code"] for d in wq.visual_blocking_defects(uq_f)}, att, dr_dry["status"], hud_mounted, clean_saved, bs["culprit"], bs_c["culprit"], g_st,
        ))
        ok(b"XESP" in ub and b"XTEL" not in ub and b"XLKR" not in ub and b"LTMP" in ub and b"WhiterunHall\0" in ub
           and b"DisabledOpt.esp" not in ub and ub.count(b"CELL") == 2
           and pk("<f", -3e4) in ub and pk("<f", 6.0) in ub and not (mp(vfs.UDR_PATCH_MOD) / "ModOps_UDR_Undelete_1.esp").exists()
           and not (mp(vfs.SEQ_MOD) / "Seq/Q.seq").exists()
           and ff._fg_k(SimpleNamespace(plugins={}), ("foo.esl", "00001234"))[0].endswith("/00000234.nif")
           and ff.facegen_asset_paths("F.esp", 0x05001234, is_esl=False)[0].endswith("/00001234.nif")
           and "overwrite_shadows" in oar.apply(self.ctx, out_mod=oar.OVERRIDES_MOD)
           and oar.apply(self.ctx, out_mod=oar.OVERRIDES_MOD)["changed"] == 0
           and 0 < uiqa.tonemap_pq_luma(32768, 32768, 32768) < 255 and cqa.face_dark_ratio(fp, (99, -5), (20, 30))["dark_face"]
           and not wq.record_knob_delta(led, "k", 1) and wq.record_knob_delta(led, "k", -1)
           and wq.check_pareto_regression(led, {"g1": False}) == ["g1"] and self.pf(wq.REPAIR_LEDGER_FILE).is_file()
           and "c.esp" in sd[0][1] and restored and rec_ok and d_st in ("BLOCKED", "NOT_DONE"))

    def test_t3_6_qa_coc_cpp_and_catalog_sha256(self):
        cp_p, dl_p = ROOT / "tools/qa_coc/ModOpsQACoc.cpp", ROOT / "tools/qa_coc/dist/ModOpsQACoc.dll"
        cpp = cp_p.read_text(encoding="utf-8")
        qc = jl((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["qa_tools"]["modops_qa_coc"]
        self.assertEqual((1, qc["source_sha256"], qc["dll_sha256"]),
                         (cpp.count("EnableAI(false)"), *(hashlib.sha256(p.read_bytes()).hexdigest() for p in (cp_p, dl_p))))
        self.assertTrue(all(t in cpp for t in "hud_freeze_on hud_freeze_off tm_toggle face_head_xy face_neck_xy marker_error.nif max_actor_bound_r".split()))


if __name__ == "__main__":
    unittest.main()
