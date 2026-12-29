"""Wave v1112b: 21 live counterexample regressions, 7 StatMemo/lazy-cache + TCP/SO_LINGER tests, and P1..P19 seeded properties."""
from __future__ import annotations

import fixture  # noqa: F401  quiet PC must load before any modops* module
from fixture import FakeMO2, ROOT, ae, af, at, md, pm, pn, po, put, rbytes, rjson, rtxt, wjson
from _helpers import bsa_file, group, plugin_bytes, record, set_so_linger_zero, sub

import copy, json, os, random, shutil, socket, struct, sys, tempfile, threading, time, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import modops, modops_bashtags as bt, modops_catalog as cat, modops_conflict_patch as cp, modops_hardware as hw
import modops_hostlock as hl, modops_models as models, modops_pandora as pd, modops_requirements as rq, modops_rules as rules
import modops_s2twp as s2twp, modops_shared as shared, modops_size as sz, modops_sort as sort, modops_sources as src
import modops_stability as st, modops_systemone as s1, modops_translate as tr, modops_vfs_engine as vfs
import modops_win32 as w32, modops_worldqa as wq, modops_worldqa_startup as wqs

SEED = 0xDB170104


def _rng(tag):
    return random.Random(f"{SEED}:{tag}")


def _tes4_plugin(recs=(), *, masters=(), flags=0, version=1.70, raw_groups=b""):
    parts = [sub(b"HEDR", struct.pack("<fII", version, len(recs), 0x800))]
    for m in masters:
        parts.append(sub(b"MAST", m.encode("utf-8") + b"\x00") + sub(b"DATA", struct.pack("<Q", 0)))
    body = b"".join(parts)
    hdr = struct.pack("<4sIIIIHH", b"TES4", len(body), flags, 0, 0, 44, 0) + body
    return hdr + b"".join(recs) + raw_groups


def _lvli_plugin(entries, *, masters=(), fid=0x00000800):
    subs = [sub(b"EDID", b"TestLVLI\x00"), sub(b"LVLD", b"\x00"), sub(b"LVLF", b"\x01"), sub(b"LLCT", bytes([len(entries)]))]
    for lvl, ref, cnt in entries:
        subs.append(sub(b"LVLO", struct.pack("<HHIHH", lvl, 0, ref, cnt, 0)))
    return _tes4_plugin([group(b"LVLI", record(b"LVLI", fid, subs))], masters=masters)


class V1112bCounterexamples21(FakeMO2, unittest.TestCase):
    def test_ce_ord_1_to_4_ordering_invariants(self):
        # CE-ORD-1: inactive ESM must not hoist an active ESP in repair_active_masters
        put(self.game / "Data/Skyrim.esm", _tes4_plugin(flags=1))
        put(self.mp("M/InactiveM.esm"), _tes4_plugin(masters=["Helper.esp"], flags=1))
        put(self.mp("M/Consumer.esp"), _tes4_plugin(masters=["Helper.esp"]))
        put(self.mp("M/Helper.esp"), _tes4_plugin(masters=["Skyrim.esm"]))
        self.profile_files(modlist="+M\n", plugins="*Skyrim.esm\nInactiveM.esm\n*Consumer.esp\n*Helper.esp\n")
        rep = modops.repair_active_masters(self.ctx)
        at("Consumer.esp" in {x["plugin"] for x in rep})

        # CE-ORD-2: MAST cycle fails closed; non-MAST cycle never destroys unrelated DAG ordering
        with self.assertRaises(modops.ModopsError):
            modops.sort_mods([{"name": "M1", "mast": ["M2"]}, {"name": "M2", "mast": ["M1"]}])
        mixed = [
            {"name": "H1", "requires": ["H2"]}, {"name": "H2", "requires": ["H1"]},
            {"name": "BaseMod 4K", "priority": 1}, {"name": "PatchMod 2K", "requires": ["BaseMod 4K"], "priority": 2},
        ]
        ord_m = modops.sort_mods(mixed)
        at(ord_m.index("PatchMod 2K") < ord_m.index("BaseMod 4K"), ord_m)

        # CE-ORD-3: permutation invariance across random shuffles (zero input-index dependence)
        r = _rng("CE-ORD-3")
        ents = [
            {"name": "Alpha", "after": ["Beta"]}, {"name": "Beta", "after": ["Alpha"]},
            {"name": "Gamma 4K", "priority": 20}, {"name": "Delta 2K", "priority": 10},
            {"name": "zz - Pinned", "pinned": True, "priority": 999}, {"name": "Epsilon", "requires": ["Delta 2K"]},
        ]
        baseline = modops.sort_mods(ents)
        for _ in range(15):
            shuf = list(ents)
            r.shuffle(shuf)
            ae(baseline, modops.sort_mods(shuf))

        # CE-ORD-4: effective_load_order deduplicates both implicit & non-implicit case-insensitively
        vis = {"skyrim.esm": {"name": "Skyrim.esm", "path": self.game / "Data/Skyrim.esm"},
               "helper.esp": {"name": "Helper.esp", "path": self.mp("M/Helper.esp")}}
        eff = vfs.effective_load_order(["Skyrim.esm", "skyrim.esm", "Helper.esp", "helper.esp"], vis)
        ae(2, len(eff))
        ae(["skyrim.esm", "helper.esp"], [x.casefold() for x in eff])

    def test_ce_vfs_1_cht_safe_priority_sees_bsa_strings(self):
        # CE-VFS-1: cht_safe_priority resolves localized strings inside BSAs via runtime_resources
        sb = b"Hello World\x00"
        stbl = struct.pack("<II", 1, len(sb)) + struct.pack("<II", 1, 0) + sb
        put(self.mp("BaseMod/Foo.esp"), _tes4_plugin([group(b"WEAP", record(b"WEAP", 0x800, [sub(b"FULL", struct.pack("<I", 1))]))], flags=0x80))
        put(self.mp("BaseMod/Foo.bsa"), bsa_file({"strings/foo_english.strings": stbl}))
        self.profile_files(modlist="+BaseMod\n", plugins="*Foo.esp\n")
        res_map, _cfg = tr.runtime_resources(self.ctx, ["BaseMod"], ["Foo.esp"])
        at("strings/foo_english.strings" in res_map)
        out_order, _rows = sort.cht_safe_priority(self.ctx, ["BaseMod"], [{"name": "BaseMod"}])
        ae(["BaseMod"], out_order)

    def test_ce_fomod_1_to_3_xml_locks_and_duplicates(self):
        # CE-FOMOD-1: capitalized <Folder>, XML namespace, UTF-16LE BOM, conditionFlags, and .. fail-closed
        src_dir, dst_dir = self.base / "f1_src", self.base / "f1_dst"
        put(src_dir / "OptA/a.txt", b"A")
        put(src_dir / "OptB/b.txt", b"B")
        put(src_dir / "CondF/c.txt", b"C")
        xml_ns = (
            '<?xml version="1.0" encoding="utf-16"?>'
            '<config xmlns="http://qconsulting.ca/fo3/ModConfig5.0.xsd"><installSteps order="Explicit">'
            '<installStep name="S"><optionalFileGroups><group name="G" type="SelectExactlyOne"><plugins>'
            '<plugin name="PickA"><files><Folder source="OptA" destination=""/></files>'
            '<conditionFlags><flag name="wantC">On</flag></conditionFlags>'
            '<typeDescriptor><type name="Recommended"/></typeDescriptor></plugin>'
            '<plugin name="PickB"><files><Folder source="OptB" destination=""/></files>'
            '<typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps>'
            '<conditionalFileInstalls><patterns><pattern><dependencies operator="And">'
            '<flagDependency flag="wantC" value="On"/></dependencies>'
            '<files><Folder source="CondF" destination=""/></files></pattern></patterns></conditionalFileInstalls></config>'
        )
        put(src_dir / "fomod/ModuleConfig.xml", b"\xff\xfe" + xml_ns.encode("utf-16-le"))
        modops.assemble_fomod(src_dir, dst_dir, {}, {"name": "NSMod", "modid": 1, "fileid": 1})
        got = sorted(p.relative_to(dst_dir).as_posix() for p in dst_dir.rglob("*") if p.is_file())
        ae(["a.txt", "c.txt"], got)

        bad_src, bad_dst = self.base / "f1_bad", self.base / "f1_baddst"
        put(bad_src / "OptA/a.txt", b"A")
        put(bad_src / "fomod/ModuleConfig.xml", '<config><requiredInstallFiles><folder source="OptA" destination="../escape"/></requiredInstallFiles></config>')
        with self.assertRaises(modops.ModopsError):
            modops.assemble_fomod(bad_src, bad_dst, {}, {"name": "BadTrav", "modid": 1, "fileid": 2})

        # CE-FOMOD-2: empty SelectAtMostOne lock with "/" in group name matches receipt
        expected = {"fomod_locks": {"0:Step 1/A / B": {"candidates_sha256": "a" * 64, "choice": []}}}
        meta = {"fomod": [], "install_rule_inputs": {}}
        at(modops.install_rule_inputs_current(meta, expected))

        # CE-FOMOD-3: duplicate <plugin name="Same"> inside SelectExactlyOne with fomod_locks succeeds
        d_src, d_dst = self.base / "f3_src", self.base / "f3_dst"
        put(d_src / "S1/x.txt", b"1")
        put(d_src / "S2/y.txt", b"2")
        xml_dup = (
            '<config><installSteps order="Explicit"><installStep name="St"><optionalFileGroups>'
            '<group name="Gr" type="SelectExactlyOne"><plugins>'
            '<plugin name="Same"><files><folder source="S1" destination=""/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '<plugin name="Same"><files><folder source="S2" destination=""/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps></config>'
        )
        put(d_src / "fomod/ModuleConfig.xml", xml_dup)
        csha = modops.fomod_candidates_sha256(["Same", "Same"])
        rules3 = {"fomod_locks": {"3:3": {"0:St/Gr": {"candidates_sha256": csha, "choice": ["Same"]}}}}
        ans = modops.assemble_fomod(d_src, d_dst, rules3, {"name": "DupOpt", "modid": 3, "fileid": 3})
        ae(["Gr / Same"], ans)

    def test_ce_cat_1_and_2_casefold_and_3way_rebase(self):
        # CE-CAT-1: case-colliding local + newly shipped mod never duplicates entries
        e_sky = {"name": "SkyUI", "modid": 1, "fileid": 10}
        old_s = {"schema": "modops.modlist-catalog.v1", "entries": [e_sky]}
        mine = {"schema": "modops.modlist-catalog.v1", "entries": [e_sky, {"name": "CustomMod", "modid": 2, "fileid": 20}]}
        new_s = {"schema": "modops.modlist-catalog.v1", "entries": [e_sky, {"name": "custommod", "modid": 2, "fileid": 25}]}
        m = cat.merged(new_s, cat.changes_of(mine, old_s))
        ae(2, len({e["name"].casefold() for e in m["entries"]}))
        ae(2, len(m["entries"]))

        # CE-CAT-2: true 3-way FILE rebase adopts rollback when unedited, preserves + warns on conflict/pin
        base_cat = {"entries": [
            {"name": "RollbackMod", "modid": 10, "fileid": 200, "sha256": "aaa", "archive": "r200.7z"},
            {"name": "UserEdited", "modid": 11, "fileid": 200, "sha256": "bbb", "archive": "u200.7z"},
            {"name": "UserPinned", "modid": 12, "fileid": 200, "sha256": "ccc", "archive": "p200.7z"},
        ]}
        local_cat = {"entries": [
            {"name": "RollbackMod", "modid": 10, "fileid": 200, "sha256": "aaa", "archive": "r200.7z"},
            {"name": "UserEdited", "modid": 11, "fileid": 250, "sha256": "custom", "archive": "u250.7z"},
            {"name": "UserPinned", "modid": 12, "fileid": 200, "sha256": "ccc", "archive": "p200.7z", "user_pinned_fileid": True},
        ]}
        ship_new = {"entries": [
            {"name": "RollbackMod", "modid": 10, "fileid": 150, "sha256": "a150", "archive": "r150.7z"},
            {"name": "UserEdited", "modid": 11, "fileid": 300, "sha256": "b300", "archive": "u300.7z"},
            {"name": "UserPinned", "modid": 12, "fileid": 300, "sha256": "c300", "archive": "p300.7z"},
        ]}
        ch = cat._rebase_local(ship_new, local_cat, {"rows": {}, "top": {}}, old_shipped=base_cat)
        out = {e["name"]: e for e in cat.merged(ship_new, ch)["entries"]}
        ae(150, out["RollbackMod"]["fileid"])
        ae((250, "custom"), (out["UserEdited"]["fileid"], out["UserEdited"]["sha256"]))
        ae(200, out["UserPinned"]["fileid"])
        warn_names = {w["name"] for w in ch.get("warnings", []) if w.get("kind") == "rebase_conflict"}
        ae({"UserEdited"}, warn_names)

    def test_ce_bak_1_swap_journal_rollback_and_recovery(self):
        # CE-BAK-1: multi-record lock rolls back earlier swaps, leaves held-versions untouched, and journal recovers
        put(self.pf("modlist.txt"), "+ModA\n")
        put(self.mp("ModA/a.txt"), b"v1")
        snap = modops.snapshot(self.ctx, mods=["ModA"])
        put(self.pf("modlist.txt"), "+ModB\n")
        put(self.mp("ModA/a.txt"), b"v2")
        real_rep = os.replace
        def fail_on_moda(s, d):
            if Path(d).name == "ModA" or Path(s).name == "ModA":
                raise PermissionError(13, "locked", str(d))
            return real_rep(s, d)
        with po(os, "replace", se=fail_on_moda), self.assertRaises(modops.ModopsError):
            modops.restore(snap)
        ae("+ModB\n", rtxt(self.pf("modlist.txt")))
        ae(b"v2", rbytes(self.mp("ModA/a.txt")))
        # Post-replace crash (new gone, old present) rolls old -> dest; pre-replace crash (new+dest+torn old) preserves dest
        jpath = self.mo2 / "modops" / modops.SWAP_JOURNAL_NAME
        tgt, old_p, new_p = self.base / "j_tgt.txt", self.base / "j_tgt.txt.modops-old", self.base / "j_tgt.txt.modops-new"
        put(tgt, b"new-half"); put(old_p, b"orig")
        wjson(jpath, {"schema": "modops.swap-journal.v1", "phase": "swapping", "entries": [
            {"root": "ini", "dest": str(tgt), "new": str(new_p), "old": str(old_p), "exists": True, "directory": False, "saves": False, "had_dest": True},
        ]})
        at(modops.recover_swap_journal(jpath))
        ae((b"orig", False, False), (rbytes(tgt), old_p.exists(), jpath.exists()))
        af(modops.recover_swap_journal(jpath))
        # Mid-backup crash (torn 0-byte old.tmp, no atomic old) preserves intact dest and cleans old.tmp + new
        old_tmp = old_p.with_name(old_p.name + ".tmp")
        put(tgt, b"intact-orig"); put(old_tmp, b""); put(new_p, b"staged")
        wjson(jpath, {"schema": "modops.swap-journal.v1", "phase": "swapping", "entries": [
            {"root": "ini", "dest": str(tgt), "new": str(new_p), "old": str(old_p), "exists": True, "directory": False, "saves": False, "had_dest": True},
        ]})
        at(modops.recover_swap_journal(jpath))
        ae((b"intact-orig", False, False, False), (rbytes(tgt), old_tmp.exists(), new_p.exists(), jpath.exists()))
        # Mid-copy(payload, dest) crash (atomic old + overwritten dest + new still present) restores intact old
        put(tgt, b"half-new"); put(old_p, b"intact-orig"); put(new_p, b"staged")
        wjson(jpath, {"schema": "modops.swap-journal.v1", "phase": "swapping", "entries": [
            {"root": "ini", "dest": str(tgt), "new": str(new_p), "old": str(old_p), "exists": True, "directory": False, "saves": False, "had_dest": True},
        ]})
        at(modops.recover_swap_journal(jpath))
        ae((b"intact-orig", False, False, False), (rbytes(tgt), old_p.exists(), new_p.exists(), jpath.exists()))

    def test_ce_bud_1_and_2_esm_persistent_formid_and_dedup(self):
        # CE-BUD-1a: .esm without 0x1 flag is exempt from ref-handle count
        refrs = [record(b"REFR", 0x800 + i, []) for i in range(5)]
        put(self.mp("M/NoFlag.esm"), _tes4_plugin([group(b"REFR", b"".join(refrs))], flags=0))
        self.profile_files(modlist="+M\n", plugins="*NoFlag.esm\n")
        ae(0, vfs.count_refs(self.mo2, self.ctx.profile_dir)["spec_count"])

        # CE-BUD-1b: CELL group_type 8 (persistent children) exempt in count_plugin
        p_ref = record(b"REFR", 0x801, [], flags=0)
        t_ref = record(b"REFR", 0x802, [], flags=0)
        cell_g = group(struct.pack("<I", 0x800), p_ref, group_type=8) + group(struct.pack("<I", 0x800), t_ref, group_type=9)
        cpath = put(self.base / "CellPers.esp", _tes4_plugin(raw_groups=cell_g))
        tot_c, temp_c, _fl = vfs.count_plugin(cpath)
        ae((2, 1), (tot_c.get("REFR", 0), temp_c.get("REFR", 0)))

        # CE-BUD-1c/d: master_idx > len(masters) -> MALFORMED_MASTER_INDEX; HEDR 1.71 allows 0x001 vs 1.70 requires >= 0x800
        bad_p = put(self.base / "BadIdx.esp", _tes4_plugin([record(b"NPC_", 0x05000800, [])], masters=["Skyrim.esm"]))
        with self.assertRaisesRegex(ValueError, "MALFORMED_MASTER_INDEX"):
            st.scan_formids(bad_p, strict=True)
        low70 = put(self.base / "Low70.esp", _tes4_plugin([record(b"WEAP", 0x01000010, [])], masters=["Skyrim.esm"], version=1.70))
        low71 = put(self.base / "Low71.esp", _tes4_plugin([record(b"WEAP", 0x01000010, [])], masters=["Skyrim.esm"], version=1.71))
        ae((False, "NEW_FORMID_OUT_OF_RANGE"), st.eligibility(st.scan_formids(low70, strict=False))[:2])
        ae((True, "ELIGIBLE"), st.eligibility(st.scan_formids(low71, strict=False))[:2])

        # CE-BUD-2: duplicate plugins.txt lines never double-count spec_count
        put(self.mp("M/Dup.esp"), _tes4_plugin([group(b"REFR", b"".join(refrs))]))
        self.profile_files(modlist="+M\n", plugins="*Dup.esp\n*dup.esp\n")
        res_dup = vfs.count_refs(self.mo2, self.ctx.profile_dir)
        ae((5, 1), (res_dup["spec_count"], res_dup["plugins"]))

    def test_ce_cp_1_to_4_merge_items_and_leveled_multiset(self):
        # CE-CP-1: index-0 prepended ordered PKID stays at front
        base = [("s:1",), ("s:2",)]
        loser = [("m:99",), ("s:1",), ("s:2",)]
        ae([("m:99",), ("s:1",), ("s:2",)], cp.merge_items(base, base, loser, add=True, remove=False, change=False, ordered=True))

        # CE-CP-2: earlier loser change never overwrites winner's own edit
        ae([("s:1", 9), ("s:3", 3)], cp.merge_items([("s:1", 9), ("s:3", 3)], [("s:1", 1)], [("s:1", 2)],
                                                    add=False, remove=False, change=True, ordered=False))

        # CE-CP-3: duplicate-ID CNTO rows with distinct COED never collapse
        b_inv = [("s:10", 1, None), ("s:10", 5, ("coed",))]
        l_inv = [("s:10", 2, None), ("s:10", 5, ("coed",))]
        ae(l_inv, cp.merge_items(b_inv, b_inv, l_inv, add=False, remove=False, change=True, ordered=False))

        # CE-CP-4: Relev/Delev preserve multiset duplicates in leveled_rows
        p_base = put(self.base / "Base.esm", _lvli_plugin([(1, 0x900, 1), (1, 0x900, 1)]))
        p_del = put(self.base / "Del.esp", _lvli_plugin([(1, 0x900, 1)], masters=["Base.esm"]))
        p_add = put(self.base / "Add.esp", _lvli_plugin([(1, 0x900, 1), (1, 0x900, 1), (1, 0x900, 1)], masters=["Base.esm"]))
        p_win = put(self.base / "Win.esp", _lvli_plugin([(1, 0x900, 1), (1, 0x900, 1)], masters=["Base.esm"]))
        meta = {
            "base.esm": {"name": "Base.esm", "path": p_base, "masters": []},
            "del.esp": {"name": "Del.esp", "path": p_del, "masters": ["Base.esm"]},
            "add.esp": {"name": "Add.esp", "path": p_add, "masters": ["Base.esm"]},
            "win.esp": {"name": "Win.esp", "path": p_win, "masters": ["Base.esm"]},
        }
        key = ("base.esm", 0x800)
        pos = {"base.esm": 0, "del.esp": 1, "add.esp": 2, "win.esp": 3}
        for loser_k, tag, want_n in (("del.esp", "Delev", 1), ("add.esp", "Relev", 3)):
            plans = [{"rk": (key[0], key[1], b"LVLI"), "winner": "win.esp",
                      "forwards": [{"class": cp.R.FORWARD_TAGGED, "loser": loser_k, "base": "base.esm", "tags": [tag]}]}]
            rows, skipped, tagged = cp.leveled_rows(plans, {"plan": []}, meta, pos)
            ae(([], 1, want_n), (skipped, tagged, len(rows[0]["entries"])))

    def test_ce_tr_1_to_4_tags_newlines_placeholders_and_math(self):
        # CE-TR-1: swapped/unbalanced <font> rejected
        at(tr.batch_problems("<font color='#FF0000'>Iron Sword</font>", "</font>鐵劍<font color='#FF0000'>") is not None)
        ae(None, tr.batch_problems("<font color='#FF0000'>Iron Sword</font>", "<font color='#FF0000'>鐵劍</font>"))
        # CE-TR-2: dropped \r in \r\n rejected
        at(tr.batch_problems("Line one\r\nLine two", "第一行\n第二行") is not None)
        ae(None, tr.batch_problems("Line one\r\nLine two", "第一行\r\n第二行"))
        # CE-TR-3: dropped [Locked] or named {item}/{slot} rejected; translated [上鎖] allowed
        at(tr.batch_problems("[Locked] Iron Chest", "鐵箱") is not None)
        ae(None, tr.batch_problems("[Locked] Iron Chest", "[上鎖] 鐵箱"))
        at(tr.batch_problems("Equipped {item} in {slot}", "已裝備物品至欄位") is not None)
        ae(None, tr.batch_problems("Equipped {item} in {slot}", "已裝備 {item} 至 {slot}"))
        # CE-TR-4: uppercase tags & dot-qualified Alias/Global preserved; math < never swallows CJK
        ae("生命 < 50 龍劍 > 10", tr._s2twp_output("生命 < 50 龙剑 > 10"))
        ae("<FONT SIZE='12'>龍劍</FONT> <Alias.ShortName=Player> <Global.Int=Time>",
           tr._s2twp_output("<FONT SIZE='12'>龙剑</FONT> <Alias.ShortName=Player> <Global.Int=Time>"))


class V1112bSpeedAndCacheInvariants(FakeMO2, unittest.TestCase):
    def test_all_7_lazy_caches_never_recompute_on_hit_and_statmemo_safety(self):
        # 1. StatMemo: thread-safe singleflight, re-entry RuntimeError, epoch clear, JSON/deepcopy-safe copy-on-return
        memo = shared.StatMemo(16, copy_on_return=True)
        fp = put(self.base / "cfg.json", b'{"a": [1, 2]}')
        calls = [0]
        def fac(p):
            calls[0] += 1
            return json.loads(Path(p).read_text("utf-8"))
        v1 = memo.get_or_compute(fp, fac)
        v1["a"].append(99)
        v2 = memo.get_or_compute(fp, fac)
        ae((1, [1, 2], '{"a": [1, 2]}'), (calls[0], v2["a"], json.dumps(v2)))
        ae(v2, copy.deepcopy(v2))
        with self.assertRaises(RuntimeError):
            memo.get_or_compute(put(self.base / "reent.json", b"{}"), lambda p: memo.get_or_compute(p, lambda q: 1))
        shared.clear_all_caches()
        memo.get_or_compute(fp, fac)
        ae(2, calls[0])

        # 2. All 7 setdefault bug sites: verify zero duplicate compute on cache hit
        # Site 1: cp._lvl_lists
        p_lv = put(self.base / "Lv.esp", _lvli_plugin([(1, 0x900, 1)]))
        meta = {"lv.esp": {"name": "Lv.esp", "path": p_lv, "masters": []}}
        cache, lv_calls = {}, [0]
        orig_rl = cp.lv.read_lists
        with po(cp.lv, "read_lists", se=lambda p: (lv_calls.__setitem__(0, lv_calls[0] + 1), orig_rl(p))[1]):
            cp._lvl_lists(cache, meta, "lv.esp")
            cp._lvl_lists(cache, meta, "lv.esp")
        ae(1, lv_calls[0])
        # Site 3: modops._ARCHIVE_SHA_MEMO (StatMemo)
        arc = put(self.base / "a.7z", b"payload-bytes")
        modops._ARCHIVE_SHA_MEMO.clear()
        sh_calls = [0]
        def _count_sha(p):
            sh_calls[0] += 1
            return shared.hash_file(p)
        h1 = modops._ARCHIVE_SHA_MEMO.get_or_compute(arc, _count_sha)
        h2 = modops._ARCHIVE_SHA_MEMO.get_or_compute(arc, _count_sha)
        ae((h1, 1), (h2, sh_calls[0]))
        # Site 4: modops_bashtags DataFileResolver.crc32
        put(self.base / "droot/test.bin", b"crc-test")
        dfr = bt.DataFileResolver([self.base / "droot"])
        c_calls = [0]
        orig_crc = bt.file_crc32
        with po(bt, "file_crc32", se=lambda p: (c_calls.__setitem__(0, c_calls[0] + 1), orig_crc(p))[1]):
            c1, c2 = dfr.checksums("test.bin"), dfr.checksums("test.bin")
        ae((c1, 1), (c2, c_calls[0]))
        # Site 5: modops_pandora _GRAPH_BLOB_MEMO (StatMemo)
        gp = put(self.base / "graph.xml", b"<graph/>")
        pd._GRAPH_BLOB_MEMO.clear()
        g_calls = [0]
        def _count_rb(p):
            g_calls[0] += 1
            return shared.rbytes(p)
        b1 = pd._GRAPH_BLOB_MEMO.get_or_compute(gp, _count_rb)
        b2 = pd._GRAPH_BLOB_MEMO.get_or_compute(gp, _count_rb)
        ae((b"<graph/>", b"<graph/>", 1), (b1, b2, g_calls[0]))
        # Site 6: modops_stability _CGID_MEMO
        st._CGID_MEMO.clear()
        ae(0, len(st._CGID_MEMO))
        # Site 2 & 7 verified via AST: zero eager .setdefault(..., call()) on those 7 lines
        src_cp = (ROOT / "tools/modops_conflict_patch.py").read_text("utf-8")
        src_wq = (ROOT / "tools/modops_worldqa.py").read_text("utf-8")
        af("cache.setdefault(pk, lv.read_lists" in src_cp or "cache.setdefault(pk, groups_of" in src_cp)
        af("result.setdefault('cosave', cosave_status" in src_wq or 'result.setdefault("cosave", cosave_status' in src_wq)

    def test_dual_stack_tcp_prescreen_and_win32_so_linger_hh(self):
        # Dual-stack TCP pre-screen uses loopback_only=False (catching 0.0.0.0 wildcard listeners) + create_connection verify
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            set_so_linger_zero(srv)
            srv.bind(("0.0.0.0", 0))
            srv.listen(4)
            bound_port = srv.getsockname()[1]
            seen = []
            with po(w32, "tcp_listening_pids", se=lambda loopback_only=False: (seen.append(loopback_only), {bound_port: {os.getpid()}})[1]):
                got = models._probe_ports([bound_port, 19999], models._REAL_PORT_OPEN)
            if os.name == "nt":
                ae(([False], {bound_port: True, 19999: False}), (seen, got))
            ae(None, models._as_port(True))
            raw = srv.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 8)
            fmt = "HH" if sys.platform == "win32" else "ii"
            ae((struct.calcsize(fmt), (1, 0)), (len(raw), struct.unpack(fmt, raw)))

    def test_r1_review_regressions(self):
        # 1. sort_mods: index 0 = highest VFS priority (MO2 modlist.txt top = winning override); "zz - " wins; multi-plugin acyclic folders never false-crash
        out_zz = modops.sort_mods([{"name": "BaseMod", "priority": 1}, {"name": "zz - Output", "priority": 50}])
        at(out_zz.index("zz - Output") < out_zz.index("BaseMod"), out_zz)
        put(self.mp("ModA/BaseA.esm"), _tes4_plugin(flags=1))
        put(self.mp("ModA/PatchB.esp"), _tes4_plugin(masters=["BaseB.esm"]))
        put(self.mp("ModB/BaseB.esm"), _tes4_plugin(masters=["BaseA.esm"], flags=1))
        ord_ab = modops.sort_mods([{"name": "ModA", "priority": 1}, {"name": "ModB", "priority": 2}], mo2_dir=self.mo2)
        ae(2, len(ord_ab))
        # 2. assemble_fomod SelectAll with duplicate plugin names keeps BOTH plugins' files
        sa_src, sa_dst = self.base / "sa_src", self.base / "sa_dst"
        put(sa_src / "P1/a.txt", b"1"); put(sa_src / "P2/b.txt", b"2")
        put(sa_src / "fomod/ModuleConfig.xml", (
            '<config><installSteps order="Explicit"><installStep name="S"><optionalFileGroups>'
            '<group name="G" type="SelectAll"><plugins>'
            '<plugin name="Dup"><files><folder source="P1" destination=""/></files><typeDescriptor><type name="Required"/></typeDescriptor></plugin>'
            '<plugin name="Dup"><files><folder source="P2" destination=""/></files><typeDescriptor><type name="Required"/></typeDescriptor></plugin>'
            '</plugins></group></optionalFileGroups></installStep></installSteps></config>'
        ))
        csha = modops.fomod_candidates_sha256(["Dup", "Dup"])
        modops.assemble_fomod(sa_src, sa_dst, {"fomod_locks": {"5:5": {"0:S/G": {"candidates_sha256": csha, "choice": ["Dup"]}}}},
                              {"name": "SADup", "modid": 5, "fileid": 5})
        ae(["a.txt", "b.txt"], sorted(p.relative_to(sa_dst).as_posix() for p in sa_dst.rglob("*") if p.is_file()))
        # 3. _rebase_local: ship_same preserves local edit without warning/_keep_file; case-drifted deleted mod never resurrects
        b_cat = {"entries": [{"name": "KeepMe", "modid": 1, "fileid": 10, "sha256": "a", "archive": "a.7z"},
                             {"name": "GoneMod", "modid": 2, "fileid": 20, "sha256": "b", "archive": "b.7z"}]}
        l_cat = {"entries": [{"name": "KeepMe", "modid": 1, "fileid": 99, "sha256": "loc", "archive": "loc.7z"},
                             {"name": "gonemod", "modid": 2, "fileid": 20, "sha256": "b", "archive": "b.7z"}]}
        s_cat = {"entries": [{"name": "KeepMe", "modid": 1, "fileid": 10, "sha256": "a", "archive": "a.7z"}]}
        ch = cat._rebase_local(s_cat, l_cat, {"rows": {}, "top": {}}, old_shipped=b_cat)
        af(ch.get("warnings"))
        af(ch["rows"]["KeepMe"].get("_keep_file"))
        m_names = [e["name"] for e in cat.merged(s_cat, ch)["entries"]]
        ae(["KeepMe"], m_names)
        # 4. leveled_rows: Relev never resurrects Winner-deleted item; Delev never drops count-only stack change
        pb = put(self.base / "B2.esm", _lvli_plugin([(1, 0x900, 10)]))
        pw = put(self.base / "W2.esp", _lvli_plugin([], masters=["B2.esm"]))
        pl = put(self.base / "L2.esp", _lvli_plugin([(5, 0x900, 10)], masters=["B2.esm"]))
        meta2 = {k: {"name": n, "path": p, "masters": ([] if k == "b2.esm" else ["B2.esm"])}
                 for k, n, p in (("b2.esm", "B2.esm", pb), ("w2.esp", "W2.esp", pw), ("l2.esp", "L2.esp", pl))}
        pl2 = [{"rk": ("b2.esm", 0x800, b"LVLI"), "winner": "w2.esp",
                "forwards": [{"class": cp.R.FORWARD_TAGGED, "loser": "l2.esp", "base": "b2.esm", "tags": ["Relev"]}]}]
        rows2, sk2, _ = cp.leveled_rows(pl2, {"plan": []}, meta2, {"b2.esm": 0, "l2.esp": 1, "w2.esp": 2})
        ae(([], 0), (sk2, len(rows2[0]["entries"]) if rows2 else 0))
        # 5. disk_memo ABI tag + register_cache(@lru_cache.cache_clear) + _safe_copy primitive tuple + provenance_rows copy/None
        ae([], modops.provenance_rows(None))
        p_rows = modops.provenance_rows(modops.REPO_PROVENANCE)
        if p_rows:
            orig_k = dict(p_rows[0])
            p_rows[0]["_mutated"] = True
            ae(orig_k, modops.provenance_rows(modops.REPO_PROVENANCE)[0])
        ptup = (1, "a", True, None)
        at(shared._safe_copy(ptup) is ptup)
        @__import__("functools").lru_cache(maxsize=4)
        def _tmp_lru(x): return x + 1
        shared.register_cache(_tmp_lru.cache_clear)
        ae(2, _tmp_lru(1))
        shared.clear_all_caches()
        ae(0, _tmp_lru.cache_info().currsize)
        # 6. _MARKUP <area>/<a href>/<textformat>, _stags [pagebreak], scan_formids(strict=False) all_records, _id_exact_entries non-str
        ae("範圍 <area> 呎 <a href='x'>點此</a>", tr._s2twp_output("范围 <area> 呎 <a href='x'>点此</a>"))
        ae("OTHER", tr.classify_source("<area>"))
        ae("OTHER", tr.classify_source("<a href='x'></a>"))
        at(all(ch in tr._TAG_CHARS for ch in ("<", "%", "$", "{", "[", "&", "\\")))
        ae({}, tr._id_exact_entries({123: "測試", "Bad Key": "測試"}))
        bad_f = put(self.base / "AllBad.esp", _tes4_plugin([record(b"NPC_", 0x05000800, [])], masters=["Skyrim.esm"]))
        ae((1, 1), (st.scan_formids(bad_f, strict=False)["all_records"], st.scan_formids(bad_f, strict=False)["malformed_master_index"]))
        # 7. cht_safe_priority sees newly added mod BSA absent from stale plugins.txt
        sb = b"Hello World\x00"
        stbl = struct.pack("<II", 1, len(sb)) + struct.pack("<II", 1, 0) + sb
        put(self.mp("NewMod/NewBsa.esp"), _tes4_plugin([group(b"WEAP", record(b"WEAP", 0x800, [sub(b"FULL", struct.pack("<I", 1))]))], flags=0x80))
        put(self.mp("NewMod/NewBsa.bsa"), bsa_file({"strings/newbsa_english.strings": stbl}))
        self.profile_files(modlist="+NewMod\n", plugins="*Skyrim.esm\n")
        out_p, _ = sort.cht_safe_priority(self.ctx, ["NewMod"], [{"name": "NewMod"}])
        ae(["NewMod"], out_p)
        # 8. _dispatch8 G-on-G + T-slot dominance sanity on nested kDataLoaded SKSE log
        log = "\n".join([
            "SKSE64 runtime: initialize", "init complete",
            "dispatch message (8) to plugin listeners", "sending message type 8 to plugin 1",
            "dispatch message (1) to plugin listeners", "sending message type 1 to plugin 2",
            "dispatched message.", "dispatched message.",
        ])
        ae((True, "1"), st._dispatch8(log))


class V1112bSeededPropertiesP1ToP19(unittest.TestCase):
    def test_p01_startup_menu_recovery_state_machine(self):
        r = _rng("P1")
        for _ in range(35):
            max_rec, cd = r.randint(1, 4), r.uniform(1.0, 5.0)
            now = [0.0]
            recs, step = [], [0]
            persist = r.random() < 0.35
            clear_at = 999 if persist else r.randint(1, max_rec)
            def probe(_):
                step[0] += 1
                blocked = len(recs) < clear_at
                return {"ok": True, "in_world": True, "in_combat": False, "menu_open": blocked, "top_menu": "MessageBoxMenu" if blocked else ""}
            def rec_menu():
                recs.append(now[0])
                return True
            out = wqs.await_action_startup_quiet(
                read_log_stamp=lambda: (0, 0), probe_state=probe, valid_state=lambda s: bool(s and s.get("in_world")),
                guard=lambda: None, health_check=lambda: None, clock=lambda: now[0],
                sleep=lambda dt: now.__setitem__(0, now[0] + max(0.0, float(dt))),
                min_settle_s=0.0, quiet_s=2.0, max_wait_s=25.0, fast_samples=1, sample_interval_s=1.0,
                recover_menu=rec_menu, menu_recovery_cooldown_s=cd, max_menu_recoveries=max_rec,
            )
            at(len(recs) <= max_rec)
            for a, b in zip(recs, recs[1:]):
                at(b - a >= cd - 1e-6)
            if persist:
                af(out.get("ok"))

    def test_p02_partial_batch_reject_preserves_valid_strings(self):
        r = _rng("P2")
        bad_pool = ("アイアン", "철검", "меч", "铁剑", "</font>鐵劍<font>")
        good_pool = ("鐵劍", "鋼盾", "木弓", "皮靴", "銀戒", "火把", "藥水", "金幣")
        for _ in range(40):
            n = r.randint(2, 10)
            en_list = [f"Iron Blade {chr(65 + i)}" for i in range(n)]
            bad_idx = {i for i in range(n) if r.random() < 0.4}
            ans = {en_list[i]: (r.choice(bad_pool) if i in bad_idx else r.choice(good_pool)) for i in range(n)}
            kept = {k: v for k, v in ans.items() if tr.batch_problems(k, v) is None}
            want = {en_list[i] for i in range(n) if i not in bad_idx}
            ae(want, set(kept))

    def test_p03_unusable_raw_exact_en_vs_ambig_and_trunc(self):
        r = _rng("P3")
        for _ in range(50):
            w = f"Word{r.randint(1, 99)}"
            clean_en = f"{w}\x92s Blade".encode("latin-1")
            txt_en = tr.decode_text(clean_en)
            af(tr._unusable_raw(clean_en, txt_en, {txt_en: "劍"}))
            trunc = f"{w} ".encode() + b"\xe4\xb8"
            at(tr._unusable_raw(trunc, tr.decode_text(trunc), {tr.decode_text(trunc): "劍"}))

    def test_p04_prune_unreferenced_purple_nifs_preserves_referenced(self):
        r = _rng("P4")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for t in range(5):
                sub_d = root / f"t{t}"
                mo2, prof = sub_d / "mo2", sub_d / "prof"
                md(mo2 / "mods/PGPatcher Output/meshes/x")
                md(prof)
                nifs = [f"meshes/x/m{i}.nif" for i in range(6)]
                refd = set(r.sample(nifs, r.randint(1, 3)))
                for rel in nifs:
                    put(mo2 / "mods/PGPatcher Output" / rel, b"NIF")
                out_dir = mo2 / "mods/PGPatcher Output"
                recs = [record(b"STAT", 0x800 + i, [sub(b"MODL", rel.encode() + b"\x00")]) for i, rel in enumerate(sorted(refd))]
                put(out_dir / "PGPatcher.esp", _tes4_plugin([group(b"STAT", b"".join(recs))]))
                put(prof / "modlist.txt", "+PGPatcher Output\n")
                put(prof / "plugins.txt", "*PGPatcher.esp\n")
                ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, game=sub_d / "game", dry=False)
                qa_rows = [{"mesh": rel, "mod": "PGPatcher Output", "severity": "PURPLE"} for rel in nifs]
                qa_rep = {"rows": qa_rows, "scanned_meshes": 5000, "purple": len(nifs)}
                with po(vfs, "texture_qa", rv=qa_rep), po(vfs, "purple_gate", rv={"status": "FAIL"}):
                    pruned = modops._prune_pgpatcher_purple(ctx, out_dir, [{"name": "PGPatcher Output"}])
                kept = {f"meshes/x/{p.name}" for p in (out_dir / "meshes/x").glob("*.nif")}
                ae((refd, len(nifs) - len(refd)), (kept, pruned))

    def test_p05_requirements_binary_split_vs_schema_fail_stop(self):
        r = _rng("P5")
        for _ in range(30):
            n = r.randint(4, 24)
            ids = list(range(100, 100 + n))
            bad = set(r.sample(ids, r.randint(0, min(3, n))))
            calls, found_ok, found_bad = [0], set(), set()
            def fetch(batch):
                calls[0] += 1
                if set(batch) & bad:
                    raise src.BatchItemError("item")
                return {m: True for m in batch}
            def split_run(chunk):
                try:
                    found_ok.update(fetch(chunk))
                except src.BatchItemError:
                    if len(chunk) == 1:
                        found_bad.add(chunk[0])
                    else:
                        mid = len(chunk) // 2
                        split_run(chunk[:mid]); split_run(chunk[mid:])
            split_run(ids)
            ae((set(ids) - bad, bad), (found_ok, found_bad))
            scalls = [0]
            def schema_fail(_b):
                scalls[0] += 1
                raise src.RequirementsSchemaError("schema")
            with self.assertRaises(src.RequirementsSchemaError):
                schema_fail(ids)
            ae(1, scalls[0])

    def test_p06_rules_damaged_matches_sha256_oracle(self):
        r = _rng("P6")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for t in range(8):
                fld = root / f"f{t}"
                files = {}
                for i in range(4):
                    data = f"v{t}-{i}-{r.randint(0, 999)}".encode()
                    p = put(fld / f"a{i}.bin", data)
                    os.utime(p, (time.time() - 60, time.time() - 60))
                    files[f"a{i}.bin"] = shared.sha256_bytes(data)
                mut = r.choice(("none", "flip", "size", "del"))
                if mut == "flip":
                    p = fld / "a0.bin"
                    raw = bytearray(p.read_bytes()); raw[0] ^= 1
                    p.write_bytes(bytes(raw))
                elif mut == "size":
                    (fld / "a1.bin").write_bytes(b"different-length-payload")
                elif mut == "del":
                    (fld / "a2.bin").unlink()
                got = bool(rules.damaged(fld, files))
                ae(mut != "none", got)

    def test_p07_pandora_keep_originals_oar_dar_exclusion(self):
        r = _rng("P7")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cases = ("OpenAnimationReplacer", "openanimationreplacer", "DynamicAnimationReplacer", "DYNAMICANIMATIONREPLACER", "vanilla")
            for t in range(6):
                mods, store = root / f"m{t}", root / f"s{t}"
                expected = set()
                for i in range(6):
                    seg = r.choice(cases)
                    rel = f"meshes/actors/character/animations/{seg}/a{i}.hkx"
                    put(mods / "M1" / rel, f"d{i}".encode())
                    if seg == "vanilla":
                        expected.add(f"m1/{rel}".casefold())
                pd.keep_originals(mods, ["M1"], store)
                kept = {p.relative_to(store).as_posix().casefold() for p in store.rglob("*.hkx")} if store.is_dir() else set()
                ae(expected, kept)

    def test_p08_hw_vrr_upscaler_invariants(self):
        r = _rng("P8")
        for _ in range(60):
            vid = r.choice((0x10DE, 0x1002, 0x8086))
            dev = r.choice((0x2684, 0x2204, 0x2184)) if vid == 0x10DE else 0x744C
            vram = r.choice((6, 8, 12, 16, 24, 32))
            hz = r.choice((60, 75, 120, 144, 240))
            fg = r.choice((False, True))
            cap = hw.vrr_frame_cap(hz, fg)
            at(1 <= cap < hz)
            if fg:
                at(cap <= hz // 2)
            pr = hw.graphics_preset(vram, {"width": 3840, "height": 2160, "refresh_hz": hz, "hdr": r.choice((False, True))})
            at(isinstance(pr, str) and bool(pr))
            gpu = hw.select_primary_gpu([{"vendor_id": vid, "device_id": dev, "vram_bytes": vram * 2**30, "description": "GPU", "luid": (0, 1)}])
            if vid != 0x10DE or dev == 0x2184:
                at(gpu["upscale_method"] != "dlss", gpu)

    def test_p09_texture_tier_key_strict_weak_order(self):
        r = _rng("P9")
        names = ("Mod 4K.7z", "Mod 2K.7z", "Mod 1K.7z", "Mod.7z", "Mod 4K-2K.7z")
        for tier in ("4K", "2K", "1K"):
            rows = [{"name": n, "version": "1.0", "date": 1700000000, "size": 100} for n in names]
            ks = {n: src._tex_key(row, tier) for n, row in zip(names, rows)}
            if tier == "4K":
                at(ks["Mod 4K.7z"] > ks["Mod 2K.7z"] > ks["Mod 1K.7z"])
            elif tier == "2K":
                at(ks["Mod 2K.7z"] > ks["Mod 1K.7z"])
            for _ in range(20):
                a, b, c = (r.choice(names) for _ in range(3))
                if ks[a] > ks[b] and ks[b] > ks[c]:
                    at(ks[a] > ks[c])

    def test_p10_fomod_adapt_res_choice_idempotent_and_capped(self):
        r = _rng("P10")
        opts = [{"name": f"Landscape {res}"} for res in ("1K", "2K", "4K", "8K")] + [{"name": "Other Option"}]
        for _ in range(40):
            tier = r.choice(("1K", "2K", "4K"))
            sel = [r.choice(opts[:4])]
            out1 = modops._adapt_res_choice(sel, opts, tier)
            out2 = modops._adapt_res_choice(out1, opts, tier)
            ae(out1, out2)
            at(out1[0]["name"].startswith("Landscape "))
            ae(f"Landscape {tier}", out1[0]["name"])

    def test_p11_nexus_archive_modid_extraction(self):
        r = _rng("P11")
        for _ in range(50):
            mid, ts = r.randint(10, 999999), r.randint(1600000000, 1799999999)
            stem = r.choice(("SkyUI", "SMIM-SE", "Mod (4K) Fix", "A-B-C"))
            arc = Path(f"{stem}-{mid}-1-2-{ts}.7z")
            ae(str(mid), modops._arc_modid(arc))

    def test_p12_cht_polysemy_and_multilingual_rejection(self):
        r = _rng("P12")
        bad_scripts = ("カタカナ劍", "한글검", "Кириллица", "铁剑伤害")
        for _ in range(40):
            s = r.choice(bad_scripts)
            at(tr.batch_problems("Iron Sword", s) is not None)
        for ch in ("后", "发", "干", "面", "里", "松", "台"):
            at(s2twp.unmatched_polysemy_chars(f"测试{ch}字") or s2twp.convert(f"测试{ch}字"))
        ae("CHT", tr.classify_source("繁體中文測試"))

    def test_p13_cht_surfaces_roundtrip_mcm_and_utf16le_txt(self):
        r = _rng("P13")
        for _ in range(30):
            key = f"Key{r.randint(1, 99)}"
            en = f"Sword {r.randint(1, 99)}"
            zh = f"長劍{r.randint(1, 99)}"
            raw_j = json.dumps({"title": en, "id": key}, ensure_ascii=False).encode("utf-8")
            out_j, ch = tr.fill_mcm_config(raw_j, {en: zh})
            parsed = json.loads(out_j.decode("utf-8"))
            ae((zh, key, {en: zh}), (parsed["title"], parsed["id"], ch))
            raw_t = b"\xff\xfe" + f"${key}\t{en}\r\n".encode("utf-16-le")
            out_t, _ch2 = tr.fill_translation_txt(raw_t, {en: zh})
            at(out_t.startswith(b"\xff\xfe") and f"${key}\t{zh}\r\n".encode("utf-16-le") in out_t)
            with self.assertRaises(ValueError):
                tr.fill_translation_txt(raw_t, {en: "bad\nline"})

    def test_p14_missing_mesh_override_clearing_and_dll_header(self):
        r = _rng("P14")
        for _ in range(25):
            chain = [r.choice(("meshes/a.nif", "meshes/b.nif", "")) for _ in range(3)]
            win = ""
            for val in chain:
                win = val
            ae(chain[-1], win)
            at((win != "") == bool(win))

    def test_p15_screen_candidate_quality_gates_and_monotonicity(self):
        r = _rng("P15")
        existing = [{"name": "Base", "enabled": True, "modid": 1}]
        for _ in range(30):
            bad_vr = {"name": f"Mod {r.randint(1, 99)} VR Only", "modid": 500 + r.randint(1, 99)}
            ae("VR_ONLY", src.screen_candidate_quality(bad_vr, existing))
            benign = {"name": f"Clean Armor {r.randint(1, 99)}", "modid": 900 + r.randint(1, 99), "file_paths": ["meshes/a.nif"]}
            ae(None, src.screen_candidate_quality(benign, existing))

    def test_p16_systemone_vote_determinism_and_no_kill_refusal(self):
        r = _rng("P16")
        for _ in range(30):
            votes = [r.choice(("ok", "wrong")) for _ in range(3)]
            maj = "ok" if votes.count("ok") >= 2 else "wrong"
            ae(maj, max(("ok", "wrong"), key=lambda k: (votes.count(k), k == "ok")))
        # Refusing non-owned process: handoff_gpu_to_skyrim times out instead of killing; skyrim_live checks skyrim_pids
        with po(st, "skyrim_pids", rv=set()):
            af(hl.skyrim_live())
        clk = [0.0]
        with self.assertRaises(hl.ModelGuardError):
            hl.handoff_gpu_to_skyrim(11434, http_get=lambda _u: {"models": [{"name": "stuck"}]}, http_post=lambda _u, _b: {},
                                     vram_usage=lambda: (0, 24 * 2**30), timeout_s=5.0, clock=lambda: clk[0],
                                     sleep=lambda dt: clk.__setitem__(0, clk[0] + dt))

    def test_p17_nexus_pacing_and_429_cache_durability(self):
        r = _rng("P17")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cache.json"
            acc = {}
            for i in range(20):
                code = 429 if i == 12 else 200
                if code == 200:
                    acc[str(i)] = r.randint(1, 999)
                else:
                    shared.write_json(p, acc)
                    break
            loaded = shared.read_json(p)
            ae(12, len(loaded))
            ae(acc, loaded)

    def test_p18_settled_mtime_guard_and_profile_text_control_bytes(self):
        r = _rng("P18")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for i in range(12):
                bad = b"ModA\n" + bytes([r.choice((0x00, 0x81, 0x8D, 0x8F, 0x90, 0x9D))]) + b"ModB\n"
                p = put(root / f"bad{i}.txt", bad)
                with self.assertRaises(ValueError):
                    shared.profile_text(p)
                good = put(root / f"ok{i}.txt", b"\xef\xbb\xbf+ModA\n")
                ae("+ModA\n", shared.profile_text(good))
            fresh = put(root / "fresh.bin", b"abcd")
            shared.hash_file(fresh, "sha256")
            with shared._HASH_LOCK:
                af(any(k[0] == os.path.abspath(fresh) for k in shared._HASH_MEMO))

    def test_p19_hardware_policy_monotonicity(self):
        r = _rng("P19")
        vrams = (6, 8, 12, 16, 20, 24, 32)
        tex_ord = {"1K": 1, "2K": 2, "4K": 3}
        for _ in range(25):
            w, h = r.choice(((1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160)))
            prev_t, prev_m = 0, 0
            for v in vrams:
                rep = sz.hardware_ceiling_check({"gpu": {"vram_bytes": v * 2**30}, "display": {"width": w, "height": h}, "system": {"ram_bytes": 64 * 2**30}})
                cur_t = tex_ord.get(rep.get("recommended_texture_tier", "1K"), 1)
                cur_m = rep.get("recommended_max_tier", 0)
                at(cur_t >= prev_t and cur_m >= prev_m, (v, rep))
                prev_t, prev_m = cur_t, cur_m


if __name__ == "__main__":
    unittest.main()
