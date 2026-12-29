import hashlib, json, os, struct, time, unittest, zlib
from pathlib import Path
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


def _ess(player="龍裔", comp=2, ext=False):
    h = pk("<II", 12, 1) + ws(player) + pk("<I", 5) + ws("W") + ws("1") + ws("N") + pk("<HffQIIH", 0, 0, 1, 0, 1, 1, comp)
    bo, pi = 21 + len(h), b"\1" + ws(SKY) + b"\0\0"
    g3r, pap = 65 + len(pi), pk("<H", 2) + (pk("<HI", 0xFFFF, 1) if ext else pk("<H", 1)) + ws("Q") + pk("<IIII", 3, 4, 5, 6)
    g3 = pk("<II", 1000, 0) + pk("<II", 1001, len(pap)) + pap
    bd = b"N" + pk("<I", len(pi)) + pi + pk("<15I", bo + g3r + len(g3), 0, 0, 0, 0, bo + g3r, 0, 0, 1, 0, 0, 0, 0, 0, 0) + g3
    q, r = divmod(max(0, len(bd) - 15), 255)
    cd = (bytes([len(bd) << 4]) + bd if len(bd) < 15 else b"\xf0" + b"\xff" * q + bytes([r]) + bd) if comp == 2 else zlib.compress(bd)
    return b"TESV_SAVEGAME" + pk("<I", len(h)) + h + b"\0\0\0\0" + pk("<II", len(bd), len(cd)) + cd


def _skse(magic=b"SKSE", bad=0, tail=b""):
    return pk("<4sIIIIIIIIII", magic, 1, 0x02020600, 0x01070680, 1, 1, 1, 16 + bad, 0x41424344, 1, 4) + b"abcd" + tail


def _ec(subs, mh=b"\1" * 8, rn=b"\0" * 8):
    return gp("WRLD", rc("WRLD", 60, [sb("EDID", z("T")), sb("MHDT", mh), sb("RNAM", rn)])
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
            (mp("W") / "W.esp", pb([_ec([sb("DATA", b"\2\0"), sb("XCLC", x0), sb("XCWT", pk("<I", 24)), sb("XCLW", pk("<f", 5))])], [SKY])),
            (mp("D") / "DynDOLOD.esp", pb([gp("WRLD", rc("WRLD", 60, [sb("RNAM", pk("<IIII", 0, 1, 0x900, 0))]))], [SKY])),
            (mp("O") / "Occlusion.esp", pb([_ec([sb("DATA", b"\0\0"), sb("XCLC", x0), sb("TVDT", b"\5" * 8)], mh=b"\7" * 8)], [SKY])),
            (mp("S") / "meshes/g_SWAP.ini", "[F]\nGRAS 0x1|0x2\n"), (mp("S") / "meshes/o_SWAP.ini", "[F]\nSTAT 0x3|0x4\n"),
        ))
        order, vis = self._prof("O D W S".split(), "W.esp DynDOLOD.esp Occlusion.esp".split())
        c = {}
        fp1 = cp.fingerprint(order, vis, cache=c)
        e = c[str(vis["w.esp"]["path"])]
        g1 = rules.inputs(self.ctx, "grass")["~bos_grass"]
        put(mp("S") / "meshes/o_SWAP.ini", "[F]\nSTAT 0x9|0xA\n")
        snap = rules.pre_run_merkle_snapshot(self.ctx)
        r1, r2 = lod.build_lod_patch(self.ctx, order, vis), lod.build_lod_patch(self.ctx, order, vis)
        with open(r1["path"], "rb") as fh:
            esl = bool(conflicts.read_tes4(fh, Path(r1["path"]).stat().st_size)["flags"] & 0x200)
        eq((4, vis["w.esp"]["path"].stat().st_mtime_ns, g1, "", "GENERATED", "CURRENT"),
           (len(e), e[1], rules.inputs(self.ctx, "grass")["~bos_grass"], rules.decide(self.ctx, t0 := next(iter(snap)), snap[t0], start="")[1],
            r1["status"], r2["status"]))
        ok(fp1 != cp.fingerprint(order, vis, exclusions=("dyndolod.esm", "dyndolod.esp", "occlusion.esp"))
           and all(len(r) == 6 for r in rules._tree(mp("S"), False)) and rules._racily_clean(time.time_ns(), 1, 1)
           and rules._racily_clean(1, 1, 0) and r1["records"] >= 2 and r1["masters"] <= 250 and esl)

    def test_t3_2_ess_v12_and_skse_cosave(self):
        eq, ok, sv = self.assertEqual, self.assertTrue, self.pf("saves")
        for tag, comp, ext in (("lz4", 2, False), ("zlib", 1, True)):
            put(p := sv / f"s_{tag}.ess", _ess("龍裔Hero", comp, ext))
            d = vfs.save_details(p)
            ok(d["verified"] and d["version"] == 12 and d["papyrus"]["strings"] == 1 and d["papyrus"]["suspended_stacks"] == 6)
            eq("龍裔Hero", ng.save_header(p)["player"])
        good = _skse()
        for bad in (_skse(b"ESKS"), _skse(bad=2), _skse(tail=b"\0")):
            with self.assertRaises(vfs.SaveFormatError):
                vfs.parse_skse_cosave(bad)
        self._puts([(sv / f"{nm}.{ex}", b) for nm, sk in (("stub", b"cosave"), ("bad", _skse(b"ESKS")), ("ok", good)) for ex, b in (("ess", _ess()), ("skse", sk))])
        os.utime(sv / "bad.ess", (9e9, 9e9))
        st = {"advice": {}}
        ready._newest_save(self.ctx, st)
        pk_ok = vfs.parse_skse_cosave(good)
        eq((True, 1, 1, "PASS", "COSAVE_CORRUPT", "COSAVE_CORRUPT", "PASS"), (
            pk_ok["ok"], pk_ok["plugins"], pk_ok["chunks"], ng.cosave_status(sv, "stub")["status"],
            ng.cosave_status(sv, "stub", strict_binary=True)["reason"], ng.cosave_status(sv, "bad")["reason"], ng.cosave_status(sv, "ok")["status"],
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
        qh, sc, ca = pk("<hhH", 5, 2, 0), lambda n: pk("<H", len(n)) + n.encode() + b"\0\0\0", lambda b: ("CTDA", [bytes([b]) + b"\0" * 31])
        for err_rx, fn in (
            ("COED_OWNER_NOT_NPC", lambda: cp.decode_sub("NPC_", "COED", pk("<III", 0x900, 3, 0), [SKY], "A.esp", lambda _: "FACT")),
            ("", lambda: cp._vmad_scan(qh + b"\0", "NPC_", "VMAD", strict_end=True)),
            ("QUST_ALST_MISMATCH", lambda: cp.merge_qust_vmad(qh, qh, qh, alst_match=False)),
        ):
            with self.assertRaisesRegex(cp.Skip, err_rx):
                fn()
        v3 = {f"m{i}.esp": {"name": f"M{i}.esp", "path": Path(f"M{i}.esp")} for i in range(260)}
        o3 = [f"M{i}.esp" for i in range(260)]
        it = [("lvl", {"key": (f"m{i}.esp", 1), "type": "LVLI", "entries": [], "record": {"lvlg": None}}) for i in range(260)]
        eq((0, 1, 2, 2, 260, ("skyrim.esm", 0x900), pk("<II", 0xFFFFFFFF, 0), (2, [], (17,)), 2, 4, b"\x22\0", None, [253, 7], [250, 10]), (
            len(an0["plan"]), len(an0["skipped"]), len(kids), len(par["entries"]), sum(len(k["entries"]) for k in kids),
            co[0].key, co[1], cp._vmad_scan(qh + b"\0" + pk("<HHHIIHHH", 0, 0, 1, 0, 0x123, 5, 2, 0), "QUST", "VMAD", strict_end=True),
            struct.unpack_from("<H", cp.merge_qust_vmad(qh, pk("<hhH", 5, 2, 1) + sc("W"), pk("<hhH", 5, 2, 1) + sc("L")), 4)[0],
            len(cp._merge_ctda_clauses([ca(0)], [ca(1), ca(0)], [ca(2), ca(4)])),
            cp._merge_cell_data(b"\0\0", b"\x20\0", b"\2\0"), cp._merge_cell_data(b"\0\0", b"\0\0", b"\x20\0", water_only=True),
            [len(p) for p in cp.partition(it, o3, v3)[0]], [len(p) for p in cp.partition(it, o3, v3, max_masters=250, jaccard=True)[0]],
        ))
        ok(len(cp.LAYOUT) >= 55 and "AMMO" not in cp.LAYOUT
           and all(dict(k["record"]["subs"])[b"LVLD"] == b"\0" and b"LVLG" not in dict(k["record"]["subs"]) for k in kids))

    def test_t3_4_cht_moe_oar_skypatcher_swf_esl(self):
        eq, ok, mp = self.assertEqual, self.assertTrue, self.mp
        for w in "拿著 蒙騙 懷表 宣布 分布 發布 手表 發現".split():
            eq(([], w), (tr.chs_exclusive_sense_hits(w), tr.taiwan_unify(w)))
        orel, sp_rel = "meshes/actors/character/animations/OpenAnimationReplacer/Pack/1/config.json", "SKSE/Plugins/SkyPatcher/npc/t.ini"
        tp = b"\1\0\0\x80\x21" + b"\0" * 10 + b"Iron Sword\0"
        inn = b"\0\0\1\1\0" + pk("<H", (37 << 6) | len(tp)) + tp + b"\0\0"
        self._puts((
            (mp("An") / orel, '{"name":"Iron Sword","description":"Fast Slash","priority":7,"conditions":[{"k":1}]}'),
            (mp("SP") / sp_rel, "filterByNpcs=Skyrim.esm|0x14:fullName=~Iron Sword~\n"),
            (swf_in := self.base / "h.swf", b"CWS\x0a" + pk("<I", 8 + len(inn)) + zlib.compress(inn)),
        ))
        self._prof(["An"], [])
        tr.build_oar_cht_overlay(self.ctx, {"Iron Sword": "鐵劍", "Fast Slash": "快速斬擊"})
        oo = jl((mp(tr.CHT_OAR_MOD) / orel).read_text(encoding="utf-8"))
        (mp("An") / orel).unlink()
        pruned = tr.build_oar_cht_overlay(self.ctx, {"Iron Sword": "鐵劍"})["pruned"]
        sp_r = tr.strip_skypatcher_english_names(mp(), ["SP"], sp_out := mp("SP_Out"), dictionary={"Iron Sword": "鐵|劍:一"}, manifest_path=self.pf("m.json"))
        r_swf = tr._localize_swf_overlay(self.ctx, {"Interface/h.swf": swf_in}, {"Iron Sword": "鐵劍"}, profile_dir=self.pf())
        ov = mp(tr.CHT_OVERRIDES_MOD)
        t_ch, t_en = ((ov / f"Interface/Translations/ModOps_CHT_Overrides_{lg_}.txt").read_bytes() for lg_ in ("CHINESE", "ENGLISH"))
        out_swf, sp_b = (ov / "Interface/h.swf").read_bytes(), (sp_out / sp_rel).read_bytes()
        un = out_swf[:8] + zlib.decompress(out_swf[8:])
        eq(("鐵劍", 7, [{"k": 1}], [orel.casefold()], []), (oo["name"], oo["priority"], oo["conditions"], pruned,
            fs._swf_fonts(b"CFX\x0a" + pk("<I", 15) + zlib.compress(b"\0\0\1\1\0\0\0"))))
        ok(bool(tr.half_s2t_hits("鐵制采礦干淨")) and tr.taiwan_unify("鐵制采礦干淨") == "鐵製採礦乾淨"
           and cl.leak_counts(["剣の試練"], frozenset(), tr.jp_shinjitai_chars())["japanese_left"] == 1
           and {"hp", "mcm"} <= tr.zero_cjk_allowlist() and len(tr.PEX_NOTIFICATIONS) == 52
           and len(sp_r) == 1 and not sp_b.startswith(b"\xef\xbb\xbf") and "鐵 劍：一" in sp_b.decode()
           and r_swf["esp"] == tr.CHT_OVERRIDES_ESP and (ov / tr.CHT_OVERRIDES_ESP).read_bytes() == tr._ESL_DUMMY_ESP
           and t_ch.startswith(b"\xff\xfe") and t_ch == t_en and "鐵劍" in t_ch.decode("utf-16")
           and "*ModOps_CHT_Overrides.esp" in self.pf("plugins.txt").read_text() and b"$ModOps_" in un and un[18:20] == b"\x80\x21")

    def test_t3_5_agi_qa_udr_seq_face_hud_ledger_bisect_done(self):
        eq, ok, mp = self.assertEqual, self.assertTrue, self.mp
        bc = rc("CELL", 0x900, [sb("EDID", z("I")), sb("DATA", b"\1\0")])
        wr = lambda ch: gp("CELL", gp(0, gp(0, bc + gp(0x900, gp(0x900, ch, 9), 6), 3), 2))
        self._puts((
            (self.game / "Data" / SKY, pb([wr(
                rc("REFR", 0x901, [sb("NAME", pk("<I", 16)), sb("DATA", pk("<6f", 1, 2, 3, 0, 0, 0)), sb("XTEL", b"\0" * 4)])
                + rc("ACHR", 0x902, [sb("NAME", pk("<I", 17)), sb("DATA", pk("<6f", 4, 5, 6, 0, 0, 0))]))])),
            (mp("Del") / "Del.esp", pb([wr(rc("REFR", 0x901, [], flags=32) + rc("ACHR", 0x902, [], flags=32))], [SKY])),
            (mp("QM") / "Q.esp", pb([gp("QUST", rc("QUST", 0x810, [sb("EDID", z("SQ")), sb("DNAM", b"\1\0")])),
                                     gp("STAT", rc("STAT", 0x811, [sb("MODL", z("custom/miss.nif"))]))], [SKY])),
            (mp("OarM") / "meshes/actors/character/animations/OpenAnimationReplacer/S/1/config.json", '{"priority":10}'),
        ))
        order, vis = self._prof(["QM", "Del"], ["Del.esp", "Q.esp"])
        ur = vfs.build_udr_undelete_patch(self.ctx, jl('{"udr":{"winning":[{"origin":"Skyrim.esm","object_id":"000901","plugin":"Del.esp"},'
            '{"origin":"Skyrim.esm","object_id":"000902","plugin":"Del.esp"}],"winning_persistent":[]}}'), order, vis)
        ub = (mp(vfs.UDR_PATCH_MOD) / "ModOps_UDR_Undelete_1.esp").read_bytes()
        sr = vfs.build_seq_overrides(self.ctx, order, vis, have_assets=set())
        on_p, off_p, fp = self.base / "on.png", self.base / "off.png", self.base / "f.png"
        write_png(off_p, 320, 200, lambda x, y: (0, 0, 0) if y < 30 or y >= 170 else (80, 80, 80))
        write_png(on_p, 320, 200, lambda x, y: (0, 0, 0) if y < 30 or y >= 170 else ((240, 240, 240) if 30 <= y < 50 and 40 <= x < 80 else (80, 80, 80)))
        write_png(fp, 40, 40, lambda x, y: (20, 20, 20) if y < 20 else (210, 180, 160))
        bw = jl('{"combat_qa":{"status":"PASS"},"perf":{"status":"PASS"},"face_discoloration_fix":{"status":"PASS"}}')
        uq_f = jl('{"ui_qa":{"checks":[{"status":"FAIL","reason":"WIDGET_CLIPPED_BY_LETTERBOX","name":"dialogue"}]},"survey":{"missing_mesh_refs":["0x1"]}}')
        led = jl('{"knob_history":{},"frozen_knobs":[],"last_metrics":{"g1":true}}')
        wq.dispatch_auto_repairs(self.ctx, uq_f, apply=True)
        att = ad.attribute_crash_offline(self.ctx, {"plugins": ["Q.esp"], "assets": []})["probable_mod"]
        self._puts(((mp("P") / "P.esp", pb([], [SKY])), (mp("C") / "C.esp", pb([], [SKY, "P.esp"]))))
        self._prof(["C", "P"], ["P.esp", "C.esp"])
        sd = []
        bs = ad.reverse_mast_bisect(self.ctx, ["P", "C"], probe_fn=lambda dm, dp: (sd.append((dm, dp)) or "P" not in dm))
        restored = "+P" in self.pf("modlist.txt").read_text()
        put(self.pf(ad.BISECT_JOURNAL), '{"modlist.txt":"+Rec\\n"}')
        rec_ok = ad.recover_bisect_journal(self.ctx) and "+Rec" in self.pf("modlist.txt").read_text()
        with mock.patch("modops_ready.gate", return_value={"ready": False, "blockers": ["B"], "checks": {}}), mock.patch("modops_ready.gate_lines", return_value=[]):
            d_st = done.done_report(self.ctx, write=False)["status"]
        eq(("GENERATED", ["ModOps_UDR_Undelete_1.esp"], 2, [("QM", "Q.esp", "meshes/custom/miss.nif")], ["Q.seq"], ["Q.seq"],
            "WIDGET_CLIPPED_BY_LETTERBOX", "FACE_ALL_NOT_IN_VIEW", None, "FAIL", "FAIL", "FAIL",
            {"WIDGET_CLIPPED_BY_LETTERBOX", "MISSING_MESH_MARKER"}, "QM"), (
            ur["status"], ur["plugins"], ur["records"],
            vfs._missing_plugin_meshes(order, {k: v["path"] for k, v in vis.items()}, {"q.esp": "QM"}, set(), all_types=True),
            list(sr["seq_files"]), sr["voices_missing"], uiqa.tm_diff_widget_clip(on_p, off_p)["reason"],
            cqa.world_gate({**bw, "combat_vision": {"face-1": {"reason": "NOT_IN_VIEW"}}}),
            cqa.world_gate({**bw, "combat_vision": {"face-dummy": {"status": "PASS"}, "face-alvor": {"status": "FAIL"}}}),
            lg.gate_hdt_smp("NaN", max_actor_bound_r=4)["status"],
            lg.gate_audio_seq(self.ctx, "xaudio2 error", required_stems=("Q",), have_seq=set())["status"],
            lg.gate_render_flicker([100, 30, 100])["status"],
            {d["code"] for d in wq.visual_blocking_defects(uq_f)}, att,
        ))
        ok(b"XESP" in ub and b"XTEL" not in ub and pk("<f", -3e4) in ub and pk("<f", 6.0) in ub
           and ff.facegen_asset_paths("E.esp", 0xFE001234, is_esl=True)[0].endswith("/00000234.nif")
           and ff.facegen_asset_paths("F.esp", 0x05001234, is_esl=False)[0].endswith("/00001234.nif")
           and "overwrite_shadows" in oar.apply(self.ctx, out_mod=oar.OVERRIDES_MOD)
           and 0 < uiqa.tonemap_pq_luma(32768, 32768, 32768) < 255 and cqa.face_dark_ratio(fp, (20, 10), (20, 30))["dark_face"]
           and not wq.record_knob_delta(led, "k", 1) and wq.record_knob_delta(led, "k", -1)
           and wq.check_pareto_regression(led, {"g1": False}) == ["g1"] and self.pf(wq.REPAIR_LEDGER_FILE).is_file()
           and bs["culprit"] == "P" and "c.esp" in sd[0][1] and restored and rec_ok and d_st in ("BLOCKED", "NOT_DONE"))

    def test_t3_6_qa_coc_cpp_and_catalog_sha256(self):
        cp_p, dl_p = ROOT / "tools/qa_coc/ModOpsQACoc.cpp", ROOT / "tools/qa_coc/dist/ModOpsQACoc.dll"
        cpp = cp_p.read_text(encoding="utf-8")
        qc = jl((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["qa_tools"]["modops_qa_coc"]
        self.assertEqual((1, qc["source_sha256"], qc["dll_sha256"]),
                         (cpp.count("EnableAI(false)"), *(hashlib.sha256(p.read_bytes()).hexdigest() for p in (cp_p, dl_p))))
        self.assertTrue(all(t in cpp for t in "hud_freeze_on hud_freeze_off tm_toggle face_head_xy face_neck_xy marker_error.nif max_actor_bound_r".split()))


if __name__ == "__main__":
    unittest.main()
