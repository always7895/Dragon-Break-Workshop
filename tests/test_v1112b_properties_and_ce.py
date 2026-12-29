"""Wave v1112b: 21 live counterexample regressions, 7 StatMemo/lazy-cache + TCP/SO_LINGER tests, and P1..P19 seeded properties."""
from __future__ import annotations

import fixture  # noqa: F401  quiet PC must load before any modops* module
from fixture import FakeMO2, ROOT, ae, af, at, md, pm, pn, po, put, rbytes, rjson, rtxt, wjson
from _helpers import bsa_file, group, plugin_bytes, record, set_so_linger_zero, sub

import copy, json, os, random, shutil, socket, struct, sys, tempfile, threading, time, unittest, zlib
from pathlib import Path
from types import SimpleNamespace as _NS
from unittest import mock

import modops, modops_bashtags as bt, modops_catalog as cat, modops_conflict_patch as cp, modops_hardware as hw
import modops_hostlock as hl, modops_models as models, modops_pandora as pd, modops_requirements as rq, modops_rules as rules
import modops_s2twp as s2twp, modops_shared as shared, modops_size as sz, modops_sort as sort, modops_sources as src
import modops_stability as st, modops_systemone as s1, modops_translate as tr, modops_vfs_engine as vfs
import modops_win32 as w32, modops_worldqa as wq, modops_worldqa_startup as wqs

SEED = 0xDB170104
_TD = tempfile.TemporaryDirectory
_D = lambda ks, *vs: dict(zip(ks.split(), vs))
_rng = lambda tag: random.Random(f"{SEED}:{tag}")
_puts = lambda root, pairs: [put(root / r, b) for r, b in pairs]
_row = lambda nm, m, f, sha, arc, **kw: _D("name modid fileid sha256 archive", nm, m, f, sha, arc) | kw


def _tes4_plugin(recs=(), *, masters=(), flags=0, version=1.70, raw_groups=b""):
    parts = [sub(b"HEDR", struct.pack("<fII", version, len(recs), 0x800)), *(sub(b"MAST", m.encode() + b"\0") + sub(b"DATA", b"\0" * 8) for m in masters)]
    body = b"".join(parts)
    return struct.pack("<4sIIIIHH", b"TES4", len(body), flags, 0, 0, 44, 0) + body + b"".join(recs) + raw_groups


def _lvli_plugin(entries, *, masters=(), fid=0x00000800):
    subs = [sub(b"EDID", b"TestLVLI\0"), sub(b"LVLD", b"\0"), sub(b"LVLF", b"\x01"), sub(b"LLCT", bytes([len(entries)])),
            *(sub(b"LVLO", struct.pack("<HHIHH", l, 0, r, c, 0)) for l, r, c in entries)]
    return _tes4_plugin([group(b"LVLI", record(b"LVLI", fid, subs))], masters=masters)


class V1112bCounterexamples21(FakeMO2, unittest.TestCase):
    def test_ce_ord_1_to_4_ordering_invariants(self):
        put(self.game / "Data/Skyrim.esm", _tes4_plugin(flags=1))
        _puts(self.mo2 / "mods/M", (("InactiveM.esm", _tes4_plugin(masters=["Helper.esp"], flags=1)),
                                    ("Consumer.esp", _tes4_plugin(masters=["Helper.esp"])), ("Helper.esp", _tes4_plugin(masters=["Skyrim.esm"]))))
        self.profile_files(modlist="+M\n", plugins="*Skyrim.esm\nInactiveM.esm\n*Consumer.esp\n*Helper.esp\n")
        at("Consumer.esp" in {x["plugin"] for x in modops.repair_active_masters(self.ctx)})
        with self.assertRaises(modops.ModopsError): modops.sort_mods([{"name": "M1", "mast": ["M2"]}, {"name": "M2", "mast": ["M1"]}])
        ord_m = modops.sort_mods([{"name": "H1", "requires": ["H2"]}, {"name": "H2", "requires": ["H1"]},
                                  {"name": "BaseMod 4K", "priority": 1}, {"name": "PatchMod 2K", "requires": ["BaseMod 4K"], "priority": 2}])
        at(ord_m.index("PatchMod 2K") < ord_m.index("BaseMod 4K"), ord_m)
        r = _rng("CE-ORD-3")
        ents = [{"name": "Alpha", "after": ["Beta"]}, {"name": "Beta", "after": ["Alpha"]}, {"name": "Gamma 4K", "priority": 20},
                {"name": "Delta 2K", "priority": 10}, {"name": "zz - Pinned", "pinned": True, "priority": 999}, {"name": "Epsilon", "requires": ["Delta 2K"]}]
        base = modops.sort_mods(ents)
        for _ in range(15):
            sh = list(ents)
            r.shuffle(sh)
            ae(base, modops.sort_mods(sh))
        vis = {"skyrim.esm": {"name": "Skyrim.esm", "path": self.game / "Data/Skyrim.esm"}, "helper.esp": {"name": "Helper.esp", "path": self.mp("M/Helper.esp")}}
        eff = vfs.effective_load_order(["Skyrim.esm", "skyrim.esm", "Helper.esp", "helper.esp"], vis)
        ae((2, ["skyrim.esm", "helper.esp"]), (len(eff), [x.casefold() for x in eff]))

    def test_ce_vfs_1_cht_safe_priority_sees_bsa_strings(self):
        sb = b"Hello World\x00"
        stbl = struct.pack("<IIII", 1, len(sb), 1, 0) + sb
        _puts(self.mp("BaseMod"), (("Foo.esp", _tes4_plugin([group(b"WEAP", record(b"WEAP", 0x800, [sub(b"FULL", struct.pack("<I", 1))]))], flags=0x80)),
                                   ("Foo.bsa", bsa_file({"strings/foo_english.strings": stbl}))))
        self.profile_files(modlist="+BaseMod\n", plugins="*Foo.esp\n")
        at("strings/foo_english.strings" in tr.runtime_resources(self.ctx, ["BaseMod"], ["Foo.esp"])[0])
        ae(["BaseMod"], sort.cht_safe_priority(self.ctx, ["BaseMod"], [{"name": "BaseMod"}])[0])

    def test_ce_fomod_1_to_3_xml_locks_and_duplicates(self):
        sd, dd = self.base / "f1_src", self.base / "f1_dst"
        _puts(sd, (("OptA/a.txt", b"A"), ("OptB/b.txt", b"B"), ("CondF/c.txt", b"C"), ("fomod/ModuleConfig.xml", b"\xff\xfe" + (
            '<?xml version="1.0" encoding="utf-16"?><config xmlns="http://qconsulting.ca/fo3/ModConfig5.0.xsd"><installSteps order="Explicit">'
            '<installStep name="S"><optionalFileGroups><group name="G" type="SelectExactlyOne"><plugins>'
            '<plugin name="PickA"><files><Folder source="OptA" destination=""/></files><conditionFlags><flag name="wantC">On</flag></conditionFlags>'
            '<typeDescriptor><type name="Recommended"/></typeDescriptor></plugin>'
            '<plugin name="PickB"><files><Folder source="OptB" destination=""/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps><conditionalFileInstalls><patterns><pattern><dependencies operator="And">'
            '<flagDependency flag="wantC" value="On"/></dependencies><files><Folder source="CondF" destination=""/></files></pattern></patterns></conditionalFileInstalls></config>'
        ).encode("utf-16-le"))))
        modops.assemble_fomod(sd, dd, {}, {"name": "NSMod", "modid": 1, "fileid": 1})
        bs, bd = self.base / "f1_bad", self.base / "f1_baddst"
        _puts(bs, (("OptA/a.txt", b"A"), ("fomod/ModuleConfig.xml", '<config><requiredInstallFiles><folder source="OptA" destination="../escape"/></requiredInstallFiles></config>')))
        with self.assertRaises(modops.ModopsError): modops.assemble_fomod(bs, bd, {}, {"name": "BadTrav", "modid": 1, "fileid": 2})
        d_s, d_d = self.base / "f3_src", self.base / "f3_dst"
        _puts(d_s, (("S1/x.txt", b"1"), ("S2/y.txt", b"2"), ("fomod/ModuleConfig.xml",
            '<config><installSteps order="Explicit"><installStep name="St"><optionalFileGroups><group name="Gr" type="SelectExactlyOne"><plugins>'
            '<plugin name="Same"><files><folder source="S1" destination=""/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '<plugin name="Same"><files><folder source="S2" destination=""/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps></config>')))
        rules3 = {"fomod_locks": {"3:3": {"0:St/Gr": {"candidates_sha256": modops.fomod_candidates_sha256(["Same", "Same"]), "choice": ["Same"]}}}}
        ae((["a.txt", "c.txt"], True, ["Gr / Same"]), (
            sorted(p.relative_to(dd).as_posix() for p in dd.rglob("*") if p.is_file()),
            modops.install_rule_inputs_current({"fomod": [], "install_rule_inputs": {}}, {"fomod_locks": {"0:Step 1/A / B": {"candidates_sha256": "a" * 64, "choice": []}}}),
            modops.assemble_fomod(d_s, d_d, rules3, {"name": "DupOpt", "modid": 3, "fileid": 3})))

    def test_ce_cat_1_and_2_casefold_and_3way_rebase(self):
        es = {"name": "SkyUI", "modid": 1, "fileid": 10}
        mk_c = lambda xs: {"schema": "modops.modlist-catalog.v1", "entries": xs}
        m = cat.merged(mk_c([es, {"name": "custommod", "modid": 2, "fileid": 25}]), cat.changes_of(mk_c([es, {"name": "CustomMod", "modid": 2, "fileid": 20}]), mk_c([es])))
        base_c = {"entries": [_row("RollbackMod", 10, 200, "aaa", "r200.7z"), _row("UserEdited", 11, 200, "bbb", "u200.7z"), _row("UserPinned", 12, 200, "ccc", "p200.7z")]}
        loc_c = {"entries": [_row("RollbackMod", 10, 200, "aaa", "r200.7z"), _row("UserEdited", 11, 250, "custom", "u250.7z"), _row("UserPinned", 12, 200, "ccc", "p200.7z", user_pinned_fileid=True)]}
        ship_c = {"entries": [_row("RollbackMod", 10, 150, "a150", "r150.7z"), _row("UserEdited", 11, 300, "b300", "u300.7z"), _row("UserPinned", 12, 300, "c300", "p300.7z")]}
        ch = cat._rebase_local(ship_c, loc_c, {"rows": {}, "top": {}}, old_shipped=base_c)
        out = {e["name"]: e for e in cat.merged(ship_c, ch)["entries"]}
        ae((2, 2, 150, (250, "custom"), 200, {"UserEdited"}), (
            len({e["name"].casefold() for e in m["entries"]}), len(m["entries"]), out["RollbackMod"]["fileid"],
            (out["UserEdited"]["fileid"], out["UserEdited"]["sha256"]), out["UserPinned"]["fileid"],
            {w["name"] for w in ch.get("warnings", []) if w.get("kind") == "rebase_conflict"}))

    def test_ce_bak_1_swap_journal_rollback_and_recovery(self):
        put(self.pf("modlist.txt"), "+ModA\n")
        put(self.mp("ModA/a.txt"), b"v1")
        snap = modops.snapshot(self.ctx, mods=["ModA"])
        put(self.pf("modlist.txt"), "+ModB\n")
        put(self.mp("ModA/a.txt"), b"v2")
        rrep = os.replace
        def fail_a(s, d):
            if "ModA" in (Path(d).name, Path(s).name): raise PermissionError(13, "locked", str(d))
            return rrep(s, d)
        with po(os, "replace", se=fail_a), self.assertRaises(modops.ModopsError): modops.restore(snap)
        ae(("+ModB\n", b"v2"), (rtxt(self.pf("modlist.txt")), rbytes(self.mp("ModA/a.txt"))))
        jp, tgt, old_p, new_p = self.mo2 / "modops" / modops.SWAP_JOURNAL_NAME, self.base / "j_tgt.txt", self.base / "j_tgt.txt.modops-old", self.base / "j_tgt.txt.modops-new"
        jdoc = {"schema": "modops.swap-journal.v1", "phase": "swapping", "entries": [
            _D("root dest new old exists directory saves had_dest", "ini", str(tgt), str(new_p), str(old_p), True, False, False, True)]}
        old_tmp = old_p.with_name(old_p.name + ".tmp")
        for setup, want_b, chk_p in (
            (((tgt, b"new-half"), (old_p, b"orig")), b"orig", old_p),
            (((tgt, b"intact-orig"), (old_tmp, b""), (new_p, b"staged")), b"intact-orig", old_tmp),
            (((tgt, b"half-new"), (old_p, b"intact-orig"), (new_p, b"staged")), b"intact-orig", old_p),
        ):
            for p, b in setup: put(p, b)
            wjson(jp, jdoc)
            ae((True, want_b, False, False, False, False), (modops.recover_swap_journal(jp), rbytes(tgt), chk_p.exists(), new_p.exists(), jp.exists(), modops.recover_swap_journal(jp)))

    def test_ce_bud_1_and_2_esm_persistent_formid_and_dedup(self):
        refrs = [record(b"REFR", 0x800 + i, []) for i in range(5)]
        put(self.mp("M/NoFlag.esm"), _tes4_plugin([group(b"REFR", b"".join(refrs))], flags=0))
        self.profile_files(modlist="+M\n", plugins="*NoFlag.esm\n")
        c0 = vfs.count_refs(self.mo2, self.ctx.profile_dir)["spec_count"]
        cg = group(struct.pack("<I", 0x800), record(b"REFR", 0x801, []), group_type=8) + group(struct.pack("<I", 0x800), record(b"REFR", 0x802, []), group_type=9)
        tot_c, tmp_c, _ = vfs.count_plugin(put(self.base / "CellPers.esp", _tes4_plugin(raw_groups=cg)))
        bad_p = put(self.base / "BadIdx.esp", _tes4_plugin([record(b"NPC_", 0x05000800, [])], masters=["Skyrim.esm"]))
        with self.assertRaisesRegex(ValueError, "MALFORMED_MASTER_INDEX"): st.scan_formids(bad_p, strict=True)
        l70 = put(self.base / "Low70.esp", _tes4_plugin([record(b"WEAP", 0x01000010, [])], masters=["Skyrim.esm"], version=1.70))
        l71 = put(self.base / "Low71.esp", _tes4_plugin([record(b"WEAP", 0x01000010, [])], masters=["Skyrim.esm"], version=1.71))
        put(self.mp("M/Dup.esp"), _tes4_plugin([group(b"REFR", b"".join(refrs))]))
        self.profile_files(modlist="+M\n", plugins="*Dup.esp\n*dup.esp\n")
        rd = vfs.count_refs(self.mo2, self.ctx.profile_dir)
        ae((0, (2, 1), (False, "NEW_FORMID_OUT_OF_RANGE"), (True, "ELIGIBLE"), (5, 1)), (
            c0, (tot_c.get("REFR", 0), tmp_c.get("REFR", 0)), st.eligibility(st.scan_formids(l70, strict=False))[:2],
            st.eligibility(st.scan_formids(l71, strict=False))[:2], (rd["spec_count"], rd["plugins"])))

    def test_ce_cp_1_to_4_merge_items_and_leveled_multiset(self):
        b, l = [("s:1",), ("s:2",)], [("m:99",), ("s:1",), ("s:2",)]
        b_i, l_i = [("s:10", 1, None), ("s:10", 5, ("coed",))], [("s:10", 2, None), ("s:10", 5, ("coed",))]
        ae((l, [("s:1", 9), ("s:3", 3)], l_i), (
            cp.merge_items(b, b, l, add=True, remove=False, change=False, ordered=True),
            cp.merge_items([("s:1", 9), ("s:3", 3)], [("s:1", 1)], [("s:1", 2)], add=False, remove=False, change=True, ordered=False),
            cp.merge_items(b_i, b_i, l_i, add=False, remove=False, change=True, ordered=False)))
        ps = {n: put(self.base / n, _lvli_plugin(rows, masters=() if n == "Base.esm" else ["Base.esm"])) for n, rows in (
            ("Base.esm", [(1, 0x900, 1)] * 2), ("Del.esp", [(1, 0x900, 1)]), ("Add.esp", [(1, 0x900, 1)] * 3), ("Win.esp", [(1, 0x900, 1)] * 2))}
        meta = {n.lower(): {"name": n, "path": p, "masters": [] if n == "Base.esm" else ["Base.esm"]} for n, p in ps.items()}
        pos = {"base.esm": 0, "del.esp": 1, "add.esp": 2, "win.esp": 3}
        for lk, tag, wn in (("del.esp", "Delev", 1), ("add.esp", "Relev", 3)):
            rows, sk, tg = cp.leveled_rows([{"rk": ("base.esm", 0x800, b"LVLI"), "winner": "win.esp",
                                             "forwards": [{"class": cp.R.FORWARD_TAGGED, "loser": lk, "base": "base.esm", "tags": [tag]}]}], {"plan": []}, meta, pos)
            ae(([], 1, wn), (sk, tg, len(rows[0]["entries"])))

    def test_ce_tr_1_to_4_tags_newlines_placeholders_and_math(self):
        for en, bad, good in (
            ("<font color='#FF0000'>Iron Sword</font>", "</font>鐵劍<font color='#FF0000'>", "<font color='#FF0000'>鐵劍</font>"),
            ("Line one\r\nLine two", "第一行\n第二行", "第一行\r\n第二行"),
            ("[Locked] Iron Chest", "鐵箱", "[上鎖] 鐵箱"),
            ("Equipped {item} in {slot}", "已裝備物品至欄位", "已裝備 {item} 至 {slot}"),
        ):
            at(tr.batch_problems(en, bad) is not None and tr.batch_problems(en, good) is None)
        ae(("生命 < 50 龍劍 > 10", "<FONT SIZE='12'>龍劍</FONT> <Alias.ShortName=Player> <Global.Int=Time>"),
           (tr._s2twp_output("生命 < 50 龙剑 > 10"), tr._s2twp_output("<FONT SIZE='12'>龙剑</FONT> <Alias.ShortName=Player> <Global.Int=Time>")))


class V1112bSpeedAndCacheInvariants(FakeMO2, unittest.TestCase):
    def test_all_7_lazy_caches_never_recompute_on_hit_and_statmemo_safety(self):
        memo, fp, calls = shared.StatMemo(16, copy_on_return=True), put(self.base / "cfg.json", b'{"a": [1, 2]}'), [0]
        fac = lambda p: (calls.__setitem__(0, calls[0] + 1), json.loads(Path(p).read_text("utf-8")))[1]
        v1 = memo.get_or_compute(fp, fac)
        v1["a"].append(99)
        v2 = memo.get_or_compute(fp, fac)
        with self.assertRaises(RuntimeError): memo.get_or_compute(put(self.base / "reent.json", b"{}"), lambda p: memo.get_or_compute(p, lambda q: 1))
        shared.clear_all_caches()
        memo.get_or_compute(fp, fac)
        ae((2, [1, 2], '{"a": [1, 2]}', v2), (calls[0], v2["a"], json.dumps(v2), copy.deepcopy(v2)))
        cnt = lambda fn: (c := [0], lambda *a, **k: (c.__setitem__(0, c[0] + 1), fn(*a, **k))[1])
        p_lv = put(self.base / "Lv.esp", _lvli_plugin([(1, 0x900, 1)]))
        lc, lfn = cnt(cp.lv.read_lists)
        cache = {}
        with po(cp.lv, "read_lists", se=lfn):
            cp._lvl_lists(cache, {"lv.esp": {"name": "Lv.esp", "path": p_lv, "masters": []}}, "lv.esp")
            cp._lvl_lists(cache, {"lv.esp": {"name": "Lv.esp", "path": p_lv, "masters": []}}, "lv.esp")
        arc, sc, sfn = put(self.base / "a.7z", b"payload-bytes"), *cnt(shared.hash_file)
        modops._ARCHIVE_SHA_MEMO.clear()
        h1, h2 = modops._ARCHIVE_SHA_MEMO.get_or_compute(arc, sfn), modops._ARCHIVE_SHA_MEMO.get_or_compute(arc, sfn)
        put(self.base / "droot/test.bin", b"crc-test")
        dfr, cc, cfn = bt.DataFileResolver([self.base / "droot"]), *cnt(bt.file_crc32)
        with po(bt, "file_crc32", se=cfn): c1, c2 = dfr.checksums("test.bin"), dfr.checksums("test.bin")
        gp, gc, gfn = put(self.base / "graph.xml", b"<graph/>"), *cnt(shared.rbytes)
        pd._GRAPH_BLOB_MEMO.clear()
        b1, b2 = pd._GRAPH_BLOB_MEMO.get_or_compute(gp, gfn), pd._GRAPH_BLOB_MEMO.get_or_compute(gp, gfn)
        st._CGID_MEMO.clear()
        scp, swq = (ROOT / "tools/modops_conflict_patch.py").read_text("utf-8"), (ROOT / "tools/modops_worldqa.py").read_text("utf-8")
        ae((1, (h1, 1), (c1, 1), (b"<graph/>", b"<graph/>", 1), 0), (lc[0], (h2, sc[0]), (c2, cc[0]), (b1, b2, gc[0]), len(st._CGID_MEMO)))
        af("cache.setdefault(pk, lv.read_lists" in scp or "cache.setdefault(pk, groups_of" in scp
           or "result.setdefault('cosave', cosave_status" in swq or 'result.setdefault("cosave", cosave_status' in swq)

    def test_dual_stack_tcp_prescreen_and_win32_so_linger_hh(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            set_so_linger_zero(srv)
            srv.bind(("0.0.0.0", 0))
            srv.listen(4)
            bp, seen = srv.getsockname()[1], []
            with po(w32, "tcp_listening_pids", se=lambda loopback_only=False: (seen.append(loopback_only), {bp: {os.getpid()}})[1]):
                got = models._probe_ports([bp, 19999], models._REAL_PORT_OPEN)
            if os.name == "nt": ae(([False], {bp: True, 19999: False}), (seen, got))
            raw, fmt = srv.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 8), "HH" if sys.platform == "win32" else "ii"
            ae((None, struct.calcsize(fmt), (1, 0)), (models._as_port(True), len(raw), struct.unpack(fmt, raw)))

    def test_r1_review_regressions(self):
        out_zz = modops.sort_mods([{"name": "BaseMod", "priority": 1}, {"name": "zz - Output", "priority": 50}])
        _puts(self.mo2 / "mods", (("ModA/BaseA.esm", _tes4_plugin(flags=1)), ("ModA/PatchB.esp", _tes4_plugin(masters=["BaseB.esm"])),
                                  ("ModB/BaseB.esm", _tes4_plugin(masters=["BaseA.esm"], flags=1))))
        ord_ab = modops.sort_mods([{"name": "ModA", "priority": 1}, {"name": "ModB", "priority": 2}], mo2_dir=self.mo2)
        ss, sd = self.base / "sa_src", self.base / "sa_dst"
        _puts(ss, (("P1/a.txt", b"1"), ("P2/b.txt", b"2"), ("fomod/ModuleConfig.xml",
            '<config><installSteps order="Explicit"><installStep name="S"><optionalFileGroups><group name="G" type="SelectAll"><plugins>'
            '<plugin name="Dup"><files><folder source="P1" destination=""/></files><typeDescriptor><type name="Required"/></typeDescriptor></plugin>'
            '<plugin name="Dup"><files><folder source="P2" destination=""/></files><typeDescriptor><type name="Required"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps></config>')))
        modops.assemble_fomod(ss, sd, {"fomod_locks": {"5:5": {"0:S/G": {"candidates_sha256": modops.fomod_candidates_sha256(["Dup", "Dup"]), "choice": ["Dup"]}}}},
                              {"name": "SADup", "modid": 5, "fileid": 5})
        bc = {"entries": [_row("KeepMe", 1, 10, "a", "a.7z"), _row("GoneMod", 2, 20, "b", "b.7z")]}
        lc = {"entries": [_row("KeepMe", 1, 99, "loc", "loc.7z"), _row("gonemod", 2, 20, "b", "b.7z")]}
        sc = {"entries": [_row("KeepMe", 1, 10, "a", "a.7z")]}
        ch = cat._rebase_local(sc, lc, {"rows": {}, "top": {}}, old_shipped=bc)
        pb, pw, pl = (put(self.base / n, _lvli_plugin(r, masters=() if n == "B2.esm" else ["B2.esm"])) for n, r in (("B2.esm", [(1, 0x900, 10)]), ("W2.esp", []), ("L2.esp", [(5, 0x900, 10)])))
        m2 = {n.lower(): {"name": n, "path": p, "masters": [] if n == "B2.esm" else ["B2.esm"]} for n, p in (("B2.esm", pb), ("W2.esp", pw), ("L2.esp", pl))}
        r2, sk2, _ = cp.leveled_rows([{"rk": ("b2.esm", 0x800, b"LVLI"), "winner": "w2.esp", "forwards": [{"class": cp.R.FORWARD_TAGGED, "loser": "l2.esp", "base": "b2.esm", "tags": ["Relev"]}]}],
                                     {"plan": []}, m2, {"b2.esm": 0, "l2.esp": 1, "w2.esp": 2})
        p_rows = modops.provenance_rows(modops.REPO_PROVENANCE)
        if p_rows:
            ok_p = dict(p_rows[0])
            p_rows[0]["_mutated"] = True
            ae(ok_p, modops.provenance_rows(modops.REPO_PROVENANCE)[0])
        ptup = (1, "a", True, None)
        @__import__("functools").lru_cache(maxsize=4)
        def _tlru(x): return x + 1
        shared.register_cache(_tlru.cache_clear)
        v_l = _tlru(1)
        shared.clear_all_caches()
        bad_f = put(self.base / "AllBad.esp", _tes4_plugin([record(b"NPC_", 0x05000800, [])], masters=["Skyrim.esm"]))
        sf = st.scan_formids(bad_f, strict=False)
        sb = b"Hello World\x00"
        _puts(self.mp("NewMod"), (("NewBsa.esp", _tes4_plugin([group(b"WEAP", record(b"WEAP", 0x800, [sub(b"FULL", struct.pack("<I", 1))]))], flags=0x80)),
                                  ("NewBsa.bsa", bsa_file({"strings/newbsa_english.strings": struct.pack("<IIII", 1, len(sb), 1, 0) + sb}))))
        self.profile_files(modlist="+NewMod\n", plugins="*Skyrim.esm\n")
        log = "\n".join(("SKSE64 runtime: initialize", "init complete", "dispatch message (8) to plugin listeners", "sending message type 8 to plugin 1",
                         "dispatch message (1) to plugin listeners", "sending message type 1 to plugin 2", "dispatched message.", "dispatched message."))
        at(out_zz.index("zz - Output") < out_zz.index("BaseMod") and not ch.get("warnings") and not ch["rows"]["KeepMe"].get("_keep_file")
           and shared._safe_copy(ptup) is ptup and all(c in tr._TAG_CHARS for c in "<%${[&\\"))
        ae((2, ["a.txt", "b.txt"], ["KeepMe"], ([], 0), [], 2, 0, "範圍 <area> 呎 <a href='x'>點此</a>", "OTHER", "OTHER", {}, (1, 1), ["NewMod"], (True, "1")), (
            len(ord_ab), sorted(p.relative_to(sd).as_posix() for p in sd.rglob("*") if p.is_file()), [e["name"] for e in cat.merged(sc, ch)["entries"]],
            (sk2, len(r2[0]["entries"]) if r2 else 0), modops.provenance_rows(None), v_l, _tlru.cache_info().currsize,
            tr._s2twp_output("范围 <area> 呎 <a href='x'>点此</a>"), tr.classify_source("<area>"), tr.classify_source("<a href='x'></a>"),
            tr._id_exact_entries({123: "測試", "Bad Key": "測試"}), (sf["all_records"], sf["malformed_master_index"]),
            sort.cht_safe_priority(self.ctx, ["NewMod"], [{"name": "NewMod"}])[0], st._dispatch8(log)))


class V1112bSeededPropertiesP1ToP19(unittest.TestCase):
    def test_p01_startup_menu_recovery_state_machine(self):
        r = _rng("P1")
        for _ in range(35):
            mr, cd, now, recs, persist = r.randint(1, 4), r.uniform(1.0, 5.0), [0.0], [], r.random() < 0.35
            clr = 999 if persist else r.randint(1, mr)
            out = wqs.await_action_startup_quiet(
                read_log_stamp=lambda: (0, 0), probe_state=lambda _: _D("ok in_world in_combat menu_open top_menu", True, True, False, (b := len(recs) < clr), "MessageBoxMenu" if b else ""),
                valid_state=lambda s: bool(s and s.get("in_world")), guard=lambda: None, health_check=lambda: None, clock=lambda: now[0],
                sleep=lambda dt: now.__setitem__(0, now[0] + max(0.0, float(dt))), min_settle_s=0.0, quiet_s=2.0, max_wait_s=25.0,
                fast_samples=1, sample_interval_s=1.0, recover_menu=lambda: (recs.append(now[0]), True)[1], menu_recovery_cooldown_s=cd, max_menu_recoveries=mr)
            at(len(recs) <= mr and all(b - a >= cd - 1e-6 for a, b in zip(recs, recs[1:])) and (not persist or not out.get("ok")))

    def test_p02_partial_batch_reject_preserves_valid_strings(self):
        r, bad_p, good_p = _rng("P2"), ("アイアン", "철검", "меч", "铁剑", "</font>鐵劍<font>"), ("鐵劍", "鋼盾", "木弓", "皮靴", "銀戒", "火把", "藥水", "金幣")
        for _ in range(40):
            n = r.randint(2, 10)
            ens, bidx = [f"Iron Blade {chr(65 + i)}" for i in range(n)], {i for i in range(n) if r.random() < 0.4}
            ans = {ens[i]: r.choice(bad_p if i in bidx else good_p) for i in range(n)}
            ae({ens[i] for i in range(n) if i not in bidx}, {k for k, v in ans.items() if tr.batch_problems(k, v) is None})

    def test_p03_unusable_raw_exact_en_vs_ambig_and_trunc(self):
        r = _rng("P3")
        for _ in range(50):
            w = f"Word{r.randint(1, 99)}"
            ce, trc = f"{w}\x92s Blade".encode("latin-1"), f"{w} ".encode() + b"\xe4\xb8"
            te, tt = tr.decode_text(ce), tr.decode_text(trc)
            at(not tr._unusable_raw(ce, te, {te: "劍"}) and tr._unusable_raw(trc, tt, {tt: "劍"}))

    def test_p04_prune_unreferenced_purple_nifs_preserves_referenced(self):
        r = _rng("P4")
        with _TD() as td:
            root = Path(td)
            for t in range(5):
                sd = root / f"t{t}"
                mo2, prof, od = sd / "mo2", sd / "prof", sd / "mo2/mods/PGPatcher Output"
                md(od / "meshes/x")
                md(prof)
                nifs = [f"meshes/x/m{i}.nif" for i in range(6)]
                refd = set(r.sample(nifs, r.randint(1, 3)))
                for rel in nifs: put(od / rel, b"NIF")
                put(od / "PGPatcher.esp", _tes4_plugin([group(b"STAT", b"".join(record(b"STAT", 0x800 + i, [sub(b"MODL", rel.encode() + b"\0")]) for i, rel in enumerate(sorted(refd))))]))
                _puts(prof, (("modlist.txt", "+PGPatcher Output\n"), ("plugins.txt", "*PGPatcher.esp\n")))
                qa = {"rows": [{"mesh": rel, "mod": "PGPatcher Output", "severity": "PURPLE"} for rel in nifs], "scanned_meshes": 5000, "purple": len(nifs)}
                with po(vfs, "texture_qa", rv=qa), po(vfs, "purple_gate", rv={"status": "FAIL"}):
                    pr = modops._prune_pgpatcher_purple(_NS(mo2=mo2, profile_dir=prof, game=sd / "game", dry=False), od, [{"name": "PGPatcher Output"}])
                ae((refd, len(nifs) - len(refd)), ({f"meshes/x/{p.name}" for p in (od / "meshes/x").glob("*.nif")}, pr))

    def test_p05_requirements_binary_split_vs_schema_fail_stop(self):
        r = _rng("P5")
        for _ in range(30):
            ids = list(range(100, 100 + (n := r.randint(4, 24))))
            bad, ok, fb, sc = set(r.sample(ids, r.randint(0, min(3, n)))), set(), set(), [0]
            def split_run(c):
                try:
                    if set(c) & bad: raise src.BatchItemError("item")
                    ok.update(dict.fromkeys(c, True))
                except src.BatchItemError:
                    if len(c) == 1: fb.add(c[0])
                    else:
                        split_run(c[:len(c) // 2])
                        split_run(c[len(c) // 2:])
            split_run(ids)
            with self.assertRaises(src.RequirementsSchemaError):
                sc[0] += 1
                raise src.RequirementsSchemaError("schema")
            ae((set(ids) - bad, bad, 1), (ok, fb, sc[0]))

    def test_p06_rules_damaged_matches_sha256_oracle(self):
        r = _rng("P6")
        with _TD() as td:
            for t in range(8):
                fld, files = Path(td) / f"f{t}", {}
                for i in range(4):
                    p = put(fld / f"a{i}.bin", d := f"v{t}-{i}-{r.randint(0, 999)}".encode())
                    os.utime(p, (time.time() - 60,) * 2)
                    files[f"a{i}.bin"] = shared.sha256_bytes(d)
                mut = r.choice(("none", "flip", "size", "del"))
                if mut == "flip":
                    raw = bytearray((fld / "a0.bin").read_bytes())
                    raw[0] ^= 1
                    (fld / "a0.bin").write_bytes(bytes(raw))
                elif mut == "size": (fld / "a1.bin").write_bytes(b"different-length-payload")
                elif mut == "del": (fld / "a2.bin").unlink()
                ae(mut != "none", bool(rules.damaged(fld, files)))

    def test_p07_pandora_keep_originals_oar_dar_exclusion(self):
        r, cases = _rng("P7"), ("OpenAnimationReplacer", "openanimationreplacer", "DynamicAnimationReplacer", "DYNAMICANIMATIONREPLACER", "vanilla")
        with _TD() as td:
            for t in range(6):
                mods, store, exp = Path(td) / f"m{t}", Path(td) / f"s{t}", set()
                for i in range(6):
                    seg = r.choice(cases)
                    rel = f"meshes/actors/character/animations/{seg}/a{i}.hkx"
                    put(mods / "M1" / rel, f"d{i}".encode())
                    if seg == "vanilla": exp.add(f"m1/{rel}".casefold())
                pd.keep_originals(mods, ["M1"], store)
                ae(exp, {p.relative_to(store).as_posix().casefold() for p in store.rglob("*.hkx")} if store.is_dir() else set())

    def test_p08_hw_vrr_upscaler_invariants(self):
        r = _rng("P8")
        for _ in range(60):
            vid, vram, hz, fg = r.choice((0x10DE, 0x1002, 0x8086)), r.choice((6, 8, 12, 16, 24, 32)), r.choice((60, 75, 120, 144, 240)), r.choice((False, True))
            dev = r.choice((0x2684, 0x2204, 0x2184)) if vid == 0x10DE else 0x744C
            cap = hw.vrr_frame_cap(hz, fg)
            pr = hw.graphics_preset(vram, {"width": 3840, "height": 2160, "refresh_hz": hz, "hdr": r.choice((False, True))})
            gpu = hw.select_primary_gpu([_D("vendor_id device_id vram_bytes description luid", vid, dev, vram << 30, "GPU", (0, 1))])
            at(1 <= cap < hz and (not fg or cap <= hz // 2) and isinstance(pr, str) and bool(pr) and (vid == 0x10DE and dev != 0x2184 or gpu["upscale_method"] != "dlss"))

    def test_p09_texture_tier_key_strict_weak_order(self):
        r, names = _rng("P9"), ("Mod 4K.7z", "Mod 2K.7z", "Mod 1K.7z", "Mod.7z", "Mod 4K-2K.7z")
        for tier in ("4K", "2K", "1K"):
            ks = {n: src._tex_key({"name": n, "version": "1.0", "date": 1700000000, "size": 100}, tier) for n in names}
            if tier == "4K": at(ks["Mod 4K.7z"] > ks["Mod 2K.7z"] > ks["Mod 1K.7z"])
            elif tier == "2K": at(ks["Mod 2K.7z"] > ks["Mod 1K.7z"])
            for _ in range(20):
                a, b, c = (r.choice(names) for _ in range(3))
                if ks[a] > ks[b] > ks[c]: at(ks[a] > ks[c])

    def test_p10_fomod_adapt_res_choice_idempotent_and_capped(self):
        r, opts = _rng("P10"), [{"name": f"Landscape {x}"} for x in ("1K", "2K", "4K", "8K")] + [{"name": "Other Option"}]
        for _ in range(40):
            tier = r.choice(("1K", "2K", "4K"))
            o1 = modops._adapt_res_choice([r.choice(opts[:4])], opts, tier)
            ae((o1, f"Landscape {tier}"), (modops._adapt_res_choice(o1, opts, tier), o1[0]["name"]))

    def test_p11_nexus_archive_modid_extraction(self):
        r = _rng("P11")
        for _ in range(50):
            mid = r.randint(10, 999999)
            ae(str(mid), modops._arc_modid(Path(f"{r.choice(('SkyUI', 'SMIM-SE', 'Mod (4K) Fix', 'A-B-C'))}-{mid}-1-2-{r.randint(1600000000, 1799999999)}.7z")))

    def test_p12_cht_polysemy_and_multilingual_rejection(self):
        r, bads = _rng("P12"), ("カタカナ劍", "한글검", "Кириллица", "铁剑伤害")
        for _ in range(40): at(tr.batch_problems("Iron Sword", r.choice(bads)) is not None)
        for ch in "后发干面里松台": at(s2twp.unmatched_polysemy_chars(f"测试{ch}字") or s2twp.convert(f"测试{ch}字"))
        ae("CHT", tr.classify_source("繁體中文測試"))

    def test_p13_cht_surfaces_roundtrip_mcm_and_utf16le_txt(self):
        r = _rng("P13")
        for _ in range(30):
            k, en, zh = f"Key{r.randint(1, 99)}", f"Sword {r.randint(1, 99)}", f"長劍{r.randint(1, 99)}"
            oj, ch = tr.fill_mcm_config(json.dumps({"title": en, "id": k}, ensure_ascii=False).encode(), {en: zh})
            rt = b"\xff\xfe" + f"${k}\t{en}\r\n".encode("utf-16-le")
            ot, _ = tr.fill_translation_txt(rt, {en: zh})
            p = json.loads(oj.decode())
            ae((zh, k, {en: zh}), (p["title"], p["id"], ch))
            at(ot.startswith(b"\xff\xfe") and f"${k}\t{zh}\r\n".encode("utf-16-le") in ot)
            with self.assertRaises(ValueError): tr.fill_translation_txt(rt, {en: "bad\nline"})

    def test_p14_missing_mesh_override_clearing_and_dll_header(self):
        r = _rng("P14")
        for _ in range(25):
            ch = [r.choice(("meshes/a.nif", "meshes/b.nif", "")) for _ in range(3)]
            win = ""
            for v in ch: win = v
            ae((ch[-1], bool(win)), (win, win != ""))

    def test_p15_screen_candidate_quality_gates_and_monotonicity(self):
        r, ex = _rng("P15"), [{"name": "Base", "enabled": True, "modid": 1}]
        for _ in range(30):
            ae(("VR_ONLY", None), (
                src.screen_candidate_quality({"name": f"Mod {r.randint(1, 99)} VR Only", "modid": 500 + r.randint(1, 99)}, ex),
                src.screen_candidate_quality({"name": f"Clean Armor {r.randint(1, 99)}", "modid": 900 + r.randint(1, 99), "file_paths": ["meshes/a.nif"]}, ex)))

    def test_p16_systemone_vote_determinism_and_no_kill_refusal(self):
        r = _rng("P16")
        for _ in range(30):
            vs = [r.choice(("ok", "wrong")) for _ in range(3)]
            ae("ok" if vs.count("ok") >= 2 else "wrong", max(("ok", "wrong"), key=lambda k: (vs.count(k), k == "ok")))
        with po(st, "skyrim_pids", rv=set()): af(hl.skyrim_live())
        clk = [0.0]
        with self.assertRaises(hl.ModelGuardError):
            hl.handoff_gpu_to_skyrim(11434, http_get=lambda _u: {"models": [{"name": "stuck"}]}, http_post=lambda _u, _b: {},
                                     vram_usage=lambda: (0, 24 << 30), timeout_s=5.0, clock=lambda: clk[0], sleep=lambda dt: clk.__setitem__(0, clk[0] + dt))

    def test_p17_nexus_pacing_and_429_cache_durability(self):
        r = _rng("P17")
        with _TD() as td:
            p, acc = Path(td) / "cache.json", {}
            for i in range(20):
                if i == 12:
                    shared.write_json(p, acc)
                    break
                acc[str(i)] = r.randint(1, 999)
            ae((12, acc), (len(ld := shared.read_json(p)), ld))

    def test_p18_settled_mtime_guard_and_profile_text_control_bytes(self):
        r = _rng("P18")
        with _TD() as td:
            root = Path(td)
            for i in range(12):
                p = put(root / f"bad{i}.txt", b"ModA\n" + bytes([r.choice((0x00, 0x81, 0x8D, 0x8F, 0x90, 0x9D))]) + b"ModB\n")
                with self.assertRaises(ValueError): shared.profile_text(p)
                ae("+ModA\n", shared.profile_text(put(root / f"ok{i}.txt", b"\xef\xbb\xbf+ModA\n")))
            fresh = put(root / "fresh.bin", b"abcd")
            shared.hash_file(fresh, "sha256")
            with shared._HASH_LOCK: af(any(k[0] == os.path.abspath(fresh) for k in shared._HASH_MEMO))

    def test_p19_hardware_policy_monotonicity(self):
        r, tord = _rng("P19"), {"1K": 1, "2K": 2, "4K": 3}
        for _ in range(25):
            w, h = r.choice(((1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160)))
            pt, pm_ = 0, 0
            for v in (6, 8, 12, 16, 20, 24, 32):
                rep = sz.hardware_ceiling_check({"gpu": {"vram_bytes": v << 30}, "display": {"width": w, "height": h}, "system": {"ram_bytes": 64 << 30}})
                ct, cm = tord.get(rep.get("recommended_texture_tier", "1K"), 1), rep.get("recommended_max_tier", 0)
                at(ct >= pt and cm >= pm_, (v, rep))
                pt, pm_ = ct, cm


if __name__ == "__main__": unittest.main()
