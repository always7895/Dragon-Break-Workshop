"""P3-T12b-2/3/4 (T12g): the generated "ModOps - Conflict Patch.esp", offline fixtures."""
import collections, datetime, json, os, struct, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_bashtags as bt, modops_conflict_patch as cp, modops_conflicts as conflicts, modops_leveled as lv
import test_p3_t11_leveled_lists as _t11, test_smoke_translate as _x

SKY, EXTRA = "Skyrim.esm", "Extra.esp"
u32 = lambda *values: struct.pack("<%dI" % len(values), *values)
edid = lambda text: _x.sub("EDID", _x.z(text))
group_of = lambda kind, records: _x.group(kind, b"".join(records))
plugin = lambda groups, masters=(SKY,): _x.plugin_bytes(groups, masters=masters)

def armo(form_id, name, keywords=(), extra=()):
    subs = [edid(name), _x.sub("OBND", bytes(12))]
    if keywords: subs += [_x.sub("KSIZ", u32(len(keywords))), _x.sub("KWDA", u32(*keywords))]
    return _x.record("ARMO", form_id, subs + list(extra))

def npc(form_id, name, items=(), spells=(), packages=(), factions=(), coed=None, template=None, acbs=None):
    subs = [edid(name), _x.sub("ACBS", acbs if acbs is not None else bytes(24))]
    if template: subs.append(_x.sub("TPLT", u32(template)))
    subs += [_x.sub("SNAM", struct.pack("<IB3x", fid, rank)) for fid, rank in factions]
    if spells: subs += [_x.sub("SPCT", u32(len(spells))), *(_x.sub("SPLO", u32(s)) for s in spells)]
    subs += [_x.sub("PKID", u32(p)) for p in packages]
    if items:
        subs.append(_x.sub("COCT", u32(len(items))))
        for at, (fid, count) in enumerate(items):
            subs.append(_x.sub("CNTO", u32(fid, count)))
            if coed and at == len(items) - 1: subs.append(_x.sub("COED", u32(coed[0], coed[1], 0)))
    return _x.record("NPC_", form_id, subs)

otft = lambda form_id, name, items: _x.record("OTFT", form_id, [edid(name), _x.sub("INAM", u32(*items))])
cell = lambda form_id, name, interior=True, **fields: _x.record("CELL", form_id, [edid(name), _x.sub("DATA", bytes([1 if interior else 0, 0])), *(_x.sub(t, p) for t, p in fields.items())])

def cell_group(records):
    blocks = {}
    for fid, data in records: blocks.setdefault((fid & 0xFFFFFF) % 10, {}).setdefault(((fid & 0xFFFFFF) // 10) % 10, []).append(data)
    return _x.group("CELL", b"".join(_x.group(struct.pack("<I", b), b"".join(_x.group(struct.pack("<I", s), b"".join(d), 3) for s, d in sorted(subs.items())), 2) for b, subs in sorted(blocks.items())))
class Env(_t11.Env):
    def setUp(self):
        super().setUp()
        self.tags = {}
    def execute(self, mods_high_first, plugins, tags=None, generated=()):
        self.profile(mods_high_first, plugins)
        vis = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order, wanted = conflicts.effective_load_order([SKY, *plugins], vis), {k.casefold(): frozenset(v) for k, v in (tags or {}).items()}
        return cp.run(order, vis, {g.casefold() for g in generated}, lambda k: wanted.get(k, frozenset())), order, vis
    def written(self, result, order, visible, number=0):
        data, info = cp.build_plugin(result["parts"][number], order, visible, number + 1)
        path = self.base / info["name"]
        path.write_bytes(data)
        cp.validate_plugin(path, info, order, visible, cp.type_lookup(result["analysis"]["meta"]), result["analysis"]["meta"])
        return path, info, data
    def read_back(self, path):
        found = cp.scan_plugin(path, path.name)
        meta, owner = {"p": {"name": path.name, "path": str(path), "masters": found["masters"], "recs": found["recs"]}}, cp.type_lookup({"skyrim.esm": {"path": str(self.game / "Data" / SKY)}})
        with cp.Reader(meta) as reader:
            return {rk: [(t.decode(), cp.decode_sub(rk[2].decode(), t.decode(), p, rec["masters"], path.name, owner)) for t, p in rec["subs"]] for rk in found["recs"] for rec in [reader.record("p", rk)]}
    @staticmethod
    def keys(subs, tag): return [p.key for t, parts in subs if t == tag for p in parts if isinstance(p, cp.F)]
    @staticmethod
    def raw(subs, tag): return [b"".join(p if isinstance(p, bytes) else b"?" for p in parts) for t, parts in subs if t == tag]
    def three(self, game, a, b, tags, a_masters=(SKY,), b_masters=(SKY,), extra=False):
        self.game_plugin(SKY, plugin(game, masters=()))
        self.mod("ModA", {"A.esp": plugin(a, a_masters)})
        self.mod("ModB", {"B.esp": plugin(b, b_masters)})
        if extra:
            self.mod("ModX", {EXTRA: plugin([], (SKY,))})
            return self.execute(["ModB", "ModA", "ModX"], [EXTRA, "A.esp", "B.esp"], tags)
        return self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], tags)
    def sky_key(self, obj): return ("skyrim.esm", obj)
    def back(self, res, o, v, rk): return self.read_back(self.written(res, o, v)[0])[rk]
ag, ng = lambda *r: [group_of("ARMO", list(r))], lambda *r: [group_of("NPC_", list(r))]
class Forwarding(Env, unittest.TestCase):
    def test_forwarding_generated_remapping_validation_and_localized(self):
        import modops_conflict_report as RP
        res, order, vis = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x900])), {"a.esp": {"Keywords"}})
        path, info, _ = self.written(res, order, vis)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual(({"FORWARD_TAGGED": 1}, [self.sky_key(0x900), self.sky_key(0x901)], [u32(2)], [_x.z("Winner")], [SKY]), (res["analysis"]["classes"], self.keys(subs, "KWDA"), self.raw(subs, "KSIZ"), self.raw(subs, "EDID"), info["masters"]))
        res2, o2, v2 = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x900])), {})
        an, recs, label = res2["analysis"], res2["analysis"]["records"], "ARMO skyrim.esm:000800"
        self.assertTrue((an["classes"], [r for r in an["row_reasons"] if "FORWARD_A" in r][0].split("|")[1], len(recs), dict(collections.Counter(r["class"] for r in recs)), [r["label"] for r in recs], recs[0]["forwards"], RP.label_of("ARMO", "skyrim.esm", 0x800))
                        == ({"FORWARD_A": 1}, "SINGLE_LOSER", an["conflict_records"] - len(an["errors"]), an["classes"], [label], len(an["plans"][0]["forwards"]), label)
                        and RP.written_labels(res2["parts"]) <= {r["label"] for r in recs} and label in RP.written_labels(res2["parts"]) and (res2["no_change"] == [] or all(l in {r["label"] for r in recs} for l in res2["no_change"]))
                        and self.keys(self.back(res2, o2, v2, ("skyrim.esm", 0x800, b"ARMO")), "KWDA") == [self.sky_key(0x900), self.sky_key(0x901)])
        res_p, o_p, v_p = self.three(ng(npc(0x810, "N", spells=[0x900])), ng(npc(0x810, "N", spells=[0x900, 0x901])), ng(npc(0x810, "N", spells=[0x900, 0x902])), {})
        subs_p = self.back(res_p, o_p, v_p, ("skyrim.esm", 0x810, b"NPC_"))
        self.assertTrue("FORWARD_A|B_PURE_ADDITION" in res_p["analysis"]["row_reasons"] and (self.keys(subs_p, "SPLO"), self.raw(subs_p, "SPCT")) == ([self.sky_key(k) for k in (0x900, 0x902, 0x901)], [u32(3)]))
        res_b, _, _ = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x901])), ag(armo(0x800, "Base", [0x902])), {})
        full, refr = (lambda t: [_x.sub("FULL", _x.z(t))]), (lambda t: [group_of("REFR", [_x.record("REFR", 0x900, [edid(t)])])])
        res_n, _, _ = self.three(ag(armo(0x800, "Base", [], full("Old"))), ag(armo(0x800, "Base", [], full("New"))), ag(armo(0x800, "Base", [], full("Old"))), {})
        res_u, _, _ = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x900], [_x.sub("ZZZZ", b"\1\2\3\4")])), {"a.esp": {"Keywords"}})
        self.assertEqual((([], {"NEEDS_PATCH": 1}), ([], True), (0, []), ([], "UNKNOWN_LAYOUT ARMO.ZZZZ", 1)),
                         ((res_b["items"], res_b["analysis"]["classes"]), (res_n["items"], "KEPT|NAMES_TEXT_WITHOUT_TAG" in res_n["analysis"]["row_reasons"]),
                          (lambda r: (r["analysis"]["conflict_records"], r["items"]))(self.three(refr("Base"), refr("A"), refr("B"), {"a.esp": {"Keywords"}})[0]), (res_u["items"], res_u["skipped"][0]["reason"], res_u["skip_reasons"]["UNKNOWN_LAYOUT ARMO.ZZZZ"])))
        self.game_plugin(SKY, plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": plugin(ag(armo(0x800, "Winner", [0x900])), (SKY, "A.esp"))})
        r1, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual(([], [], {"RESOLVED": 1}), (r1["analysis"]["plans"], r1["items"], r1["analysis"]["classes"]))
        self.mod("ModB", {"B.esp": plugin(ag(armo(0x800, "Base", [0x900, 0x902])))})
        self.mod("ModC", {"C.esp": plugin(ag(armo(0x800, "Winner", [0x900])), (SKY, "A.esp"))})
        r2, o2, v2 = self.execute(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"], {"a.esp": {"Keywords"}, "b.esp": {"Keywords"}})
        self.assertTrue("KEPT|WINNER_MASTERS_LOSER" in r2["analysis"]["row_reasons"] and {"b.esp"} == {f["loser"] for p in r2["analysis"]["plans"] for f in p["forwards"]} and self.keys(self.back(r2, o2, v2, ("skyrim.esm", 0x800, b"ARMO")), "KWDA") == [self.sky_key(0x900), self.sky_key(0x902)])
        self.game_plugin(SKY, plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": plugin(ag(armo(0x800, "Winner", [0x900])))})
        self.mod("ModG", {"Gen.esp": plugin(ag(armo(0x800, "Gen", [0x900])))})
        r1g, o1g, v1g = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"], {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        subsg = self.back(r1g, o1g, v1g, ("skyrim.esm", 0x800, b"ARMO"))
        self.assertEqual(([_x.z("Gen")], [self.sky_key(0x900), self.sky_key(0x901)], "gen.esp"), (self.raw(subsg, "EDID"), self.keys(subsg, "KWDA"), r1g["items"][0][1]["source"]))
        fill_name = "ModOps - CHT Fill - ModOps - Conflict Patch.esp"
        self.mod("Fill", {fill_name: plugin(ag(armo(0x800, "Winner", [0x900])), (SKY, "A.esp", "B.esp"))})
        plain, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        wf, o2g, v2g = self.execute(["Fill", "ModB", "ModA"], ["A.esp", "B.esp", fill_name], {"a.esp": {"Keywords"}}, generated=[fill_name])
        self.assertEqual((plain["analysis"]["classes"], [self.sky_key(0x900), self.sky_key(0x901)]), (wf["analysis"]["classes"], self.keys(self.back(wf, o2g, v2g, ("skyrim.esm", 0x800, b"ARMO")), "KWDA")))
        self.mod("ModG", {"Gen.esp": plugin(ag(armo(0x800, "Gen", [0x900, 0x905])))})
        r3g, _, _ = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"], {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        self.assertEqual(([], "GENERATOR_CHANGED_GROUP"), (r3g["items"], r3g["group_notes"][0]["reason"]))
        self.mod("ModG", {"NPC Appearances Merged.esp": plugin(ag(armo(0x800, "Gen1", [0x900])))})
        self.profile(["ModG"], ["NPC Appearances Merged.esp"])
        vis = conflicts.plugin_paths(self.mo2, self.game, ["ModG"])
        order = conflicts.effective_load_order([SKY, "NPC Appearances Merged.esp"], vis)
        before, p = cp.fingerprint(order, vis, "m", True), vis["npc appearances merged.esp"]["path"]
        p.write_bytes(p.read_bytes().replace(b"Gen1", b"Gen2"))
        self.assertNotEqual(before, cp.fingerprint(order, vis, "m", True))
        arma = lambda fid: _x.sub("MODL", u32(fid))
        self.game_plugin(SKY, plugin(ag(armo(0x800, "Base", [0x900], [arma(0x901)])), masters=()))
        self.mod("ModO", {"Other.esp": plugin([], (SKY,))})
        self.mod("ModX", {EXTRA: plugin([], (SKY,))})
        self.mod("ModA", {"A.esp": plugin(ag(armo(0x800, "Base", [0x900, 0x902], [arma(0x901)])))})
        self.mod("ModB", {"B.esp": plugin(ag(armo(0x800, "Winner", [0x900], [arma(0x02000A00)])), (SKY, "Other.esp", EXTRA))})
        resm, orderm, vism = self.execute(["ModB", "ModA", "ModX", "ModO"], ["Other.esp", EXTRA, "A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        pathm, infom, datam = self.written(resm, orderm, vism)
        payload = struct.pack("<hhI", 3, -4, 2) + struct.pack("<Ihh", 0x01000A01, 1, 2) + struct.pack("<Ihh", 0x900, 3, 4)
        parts = cp.decode_sub("WRLD", "RNAM", payload, [SKY, EXTRA], "W.esp")
        self.assertTrue((infom["masters"], self.keys(self.read_back(pathm)[("skyrim.esm", 0x800, b"ARMO")], "MODL")) == ([SKY, EXTRA], [("extra.esp", 0xA00)]) and struct.pack("<4sH", b"MODL", 4) + struct.pack("<I", 0x01000A00) in datam
                        and ([p.key for p in parts if isinstance(p, cp.F)], cp.encode_parts(parts, lambda k: ({"skyrim.esm": 0, "extra.esp": 1}[k[0]] << 24) | k[1])) == ([("extra.esp", 0xA01), ("skyrim.esm", 0x900)], payload))
        with self.assertRaises(cp.Skip): cp.decode_sub("WRLD", "RNAM", struct.pack("<hhI", 3, -4, 5) + bytes(8), [SKY], "W.esp")
        first, old = cp.rules_digest(), cp.NORMALIZE_ARRAYS
        cp.NORMALIZE_ARRAYS = not old
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: cp.NORMALIZE_ARRAYS = old
        self.assertEqual(first, cp.rules_digest())
        r_val, o_val, v_val = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x900])), {"a.esp": {"Keywords"}})
        p_val, i_val, d_val = self.written(r_val, o_val, v_val)
        p_val.write_bytes(d_val.replace(_x.z("Winner"), _x.z("Wonner")))
        with self.assertRaises(ValueError): cp.validate_plugin(p_val, i_val, o_val, v_val, cp.type_lookup(r_val["analysis"]["meta"]), r_val["analysis"]["meta"])
        self.assertEqual(([], []), (self.three(ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x901, 0x900])), ag(armo(0x800, "Winner", [0x900, 0x901])), {"a.esp": {"Keywords"}})[0]["items"],
                                    self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Winner", [0x901, 0x900])), {"a.esp": {"Keywords"}})[0]["items"]))
        r_m, o_m, v_m = self.three(ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x900, 0x902])), ag(armo(0x800, "Winner", [0x900, 0x901, 0x903])), {"a.esp": {"Keywords"}})
        subs_m = self.back(r_m, o_m, v_m, ("skyrim.esm", 0x800, b"ARMO"))
        self.assertEqual(([self.sky_key(k) for k in (0x900, 0x903, 0x902)], [u32(3)]), (self.keys(subs_m, "KWDA"), self.raw(subs_m, "KSIZ")))
        self.setUp()
        self.game_plugin(SKY, plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": _x.plugin_bytes(ag(armo(0x800, "Winner", [0x900], [_x.sub("FULL", u32(0x1234))])), masters=[SKY], localized=True)})
        r_loc, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual(([], "LOCALIZED_STRINGS_NOT_FOUND"), (r_loc["items"], r_loc["skipped"][0]["reason"]))

class ListsAndCells(Env, unittest.TestCase):
    FIELDS, TAGS = ("XCLL", "LTMP", "XCIM", "XCCM", "XLCN", "XCAS", "XEZN", "XCMO", "XILL", "XCLR"), {"C.Light", "C.ImageSpace", "C.Climate", "C.Location", "C.Acoustic", "C.Encounter", "C.Music", "C.LockList", "C.Regions"}
    def base_fields(self): return dict(XCLL=bytes(92), LTMP=u32(0x900), XCIM=u32(0x901), XCCM=u32(0x902), XLCN=u32(0x903), XCAS=u32(0x904), XEZN=u32(0x905), XCMO=u32(0x906), XILL=u32(0x907), XCLR=u32(0x908))
    def world_plugin(self, cells):
        wrld, blocks = _x.record("WRLD", 0x3C, [edid("Tamriel"), _x.sub("DATA", b"\0")]), {}
        for (x, y), data in cells: blocks.setdefault((y // 32, x // 32), {}).setdefault((y // 8, x // 8), []).append(data)
        return [_x.group("WRLD", wrld + _x.group(struct.pack("<I", 0x3C), b"".join(_x.group(struct.pack("<hh", by, bx), b"".join(_x.group(struct.pack("<hh", sy, sx), b"".join(d), 5) for (sy, sx), d in subs.items()), 4) for (by, bx), subs in blocks.items()), 1))]
    def exterior(self, grid, **fields):
        base, xclc = self.base_fields(), _x.sub("XCLC", struct.pack("<iiI", grid[0], grid[1], 0))
        mk = lambda n, f: (grid, _x.record("CELL", 0x812, [edid(n), _x.sub("DATA", bytes(2)), xclc, *[_x.sub(k, v) for k, v in f.items()]]))
        return self.world_plugin([mk("C", base)]), self.world_plugin([mk("C", dict(base, **fields))]), self.world_plugin([mk("W", base)])
    def test_lists_leveled_and_cells(self):
        r1, o1, v1 = self.three(ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 4)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1), (0x903, 2)])), {"a.esp": {"Invent.Add", "Invent.Remove"}})
        s1 = self.back(r1, o1, v1, ("skyrim.esm", 0x810, b"NPC_"))
        r2, o2, v2 = self.three(ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 4)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])), {"a.esp": {"Invent.Add"}})
        r3, o3, v3 = self.three(ng(npc(0x810, "N", items=[(0x900, 1)]), npc(0x820, "Owner")), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x903, 1)], coed=(0x820, 0))), {"a.esp": {"Invent.Add"}})
        coed = [p for t, p in self.back(r3, o3, v3, ("skyrim.esm", 0x810, b"NPC_")) if t == "COED"]
        r4, _, _ = self.three([group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1)])]), group_of("FACT", [_x.record("FACT", 0x821, [edid("F")])])], ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x903, 1)], coed=(0x821, 3))), {"a.esp": {"Invent.Add"}})
        self.assertEqual((([self.sky_key(k) for k in (0x900, 0x903, 0x902)], [u32(3)], [1, 2, 4]), [self.sky_key(k) for k in (0x900, 0x901, 0x902)], (1, self.sky_key(0x820), None), ([], "COED_OWNER_NOT_NPC")),
                         ((self.keys(s1, "CNTO"), self.raw(s1, "COCT"), [struct.unpack("<I", p[1])[0] for t, p in s1 if t == "CNTO"]), self.keys(self.back(r2, o2, v2, ("skyrim.esm", 0x810, b"NPC_")), "CNTO"), (len(coed), coed[0][0].key, coed[0][1].key), (r4["items"], r4["skipped"][0]["reason"])))
        r5, o5, v5 = self.three(ng(npc(0x810, "N", spells=[0x900], packages=[0x910], factions=[(0x920, 0)])), ng(npc(0x810, "N", spells=[0x900, 0x901], packages=[0x910, 0x911], factions=[(0x920, 0), (0x921, 2)])), ng(npc(0x810, "N", spells=[0x900, 0x902], packages=[0x910, 0x912], factions=[(0x920, 0), (0x922, 1)])), {"a.esp": {"Actors.Spells", "Actors.AIPackages", "Actors.Factions.Add"}})
        s5 = self.back(r5, o5, v5, ("skyrim.esm", 0x810, b"NPC_"))
        fac, acbs = [(p[0].key, p[1]) for t, p in s5 if t == "SNAM"], bytearray(24)
        struct.pack_into("<H", acbs, 18, 1 << 8)
        r6, _, _ = self.three(ng(npc(0x810, "N", items=[(0x900, 1)])), ng(npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])), ng(npc(0x810, "N", items=[(0x900, 1)], template=0x830, acbs=bytes(acbs))), {"a.esp": {"Invent.Add"}})
        r7, o7, v7 = self.three([group_of("OTFT", [otft(0x840, "O", [0x900])])], [group_of("OTFT", [otft(0x840, "O", [0x900, 0x901])])], [group_of("OTFT", [otft(0x840, "O", [0x900, 0x902])])], {"a.esp": {"Outfits.Add"}})
        self.assertEqual(([self.sky_key(k) for k in (0x900, 0x902, 0x901)], [u32(3)], [self.sky_key(k) for k in (0x910, 0x911, 0x912)], [self.sky_key(0x920), self.sky_key(0x922), self.sky_key(0x921)], 2, ([], "TEMPLATED_NPC_TRAIT"), [self.sky_key(k) for k in (0x900, 0x902, 0x901)]),
                         (self.keys(s5, "SPLO"), self.raw(s5, "SPCT"), self.keys(s5, "PKID"), [f[0] for f in fac], struct.unpack("<B3x", fac[2][1])[0], (r6["items"], r6["group_notes"][0]["reason"]), self.keys(self.back(r7, o7, v7, ("skyrim.esm", 0x840, b"OTFT")), "INAM")))
        sky = [(1, 0x900, 1), (1, 0x901, 1)]
        self.game_plugin(_t11.SKY, _t11.plugin([_t11.lvli(0x800, sky)]))
        self.mod("ModA", {"A.esp": _t11.plugin([_t11.lvli(0x800, [(1, 0x900, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": _t11.plugin([_t11.lvli(0x800, sky + [(2, 0x902, 1)])], [SKY])})
        rl1, ol1, vl1 = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Delev"}})
        self.assertEqual(({0x900, 0x902}, {0x900, 0x902}), ({e[0][1] for e in rl1["items"][0][1]["entries"]}, {e[0][1] for e in lv.read_lists(self.written(rl1, ol1, vl1)[0])["lists"][("skyrim.esm", 0x800)]["entries"]}))
        self.mod("ModA", {"A.esp": _t11.plugin([_t11.lvli(0x800, [(3, 0x900, 1), (1, 0x901, 1)])], [SKY])})
        self.assertEqual([], self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})[0]["items"])
        rl2, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Relev"}})
        entries = {e[0][1]: e[1] for e in rl2["items"][0][1]["entries"]}
        self.assertEqual((3, [2, 3]), (entries[0x900], sorted(v for k, v in entries.items() if k in (0x902, 0x900))))
        self.game_plugin(_t11.SKY, _t11.plugin([_t11.lvli(0x800, [(1, 0x900, 1)])]))
        self.mod("ModA", {"A.esp": _t11.plugin([_t11.lvli(0x800, [(1, 0x900, 1), (2, 0x901, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": _t11.plugin([_t11.lvli(0x800, [(1, 0x900, 1), (3, 0x902, 1)])], [SKY])})
        rl3, ol3, vl3 = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        self.assertEqual(({"t11_records": 1, "t11_entries": 1, "records": 1, "tag_driven_records": 0, "entries": 3}, "LVLI"), (rl3["leveled"], rl3["items"][0][1]["type"]))
        self.written(rl3, ol3, vl3)
        base, cid = self.base_fields(), 0x812
        changed = dict(XCLL=bytes([7]) * 40, LTMP=u32(0x01000A00), XCIM=u32(0x911), XCCM=u32(0x912), XLCN=u32(0x913), XCAS=u32(0x914), XEZN=u32(0x915), XCMO=u32(0x916), XILL=u32(0x917), XCLR=u32(0x918, 0x919))
        rc1, oc1, vc1 = self.three([cell_group([(cid, cell(cid, "C", **base))])], [cell_group([(cid, cell(cid, "C", **changed))])], [cell_group([(cid, cell(cid, "Winner", **base))])], {"a.esp": self.TAGS}, a_masters=(SKY, EXTRA), extra=True)
        pathc, infoc, datac = self.written(rc1, oc1, vc1)
        subsc, top = self.read_back(pathc)[("skyrim.esm", cid, b"CELL")], datac[datac.index(b"GRUP"):]
        blk, subb = top[24:], top[48:]
        self.assertTrue((len(rc1["items"]), infoc["masters"], self.raw(subsc, "XCLL"), self.keys(subsc, "LTMP"), self.keys(subsc, "XCLR"), self.raw(subsc, "EDID"), top[8:12], (struct.unpack_from("<I", blk, 12)[0], struct.unpack_from("<I", blk, 8)[0]), (struct.unpack_from("<I", subb, 12)[0], struct.unpack_from("<I", subb, 8)[0]))
                        == (1, [SKY, EXTRA], [bytes([7]) * 40], [("extra.esp", 0xA00)], [self.sky_key(0x918), self.sky_key(0x919)], [_x.z("Winner")], b"CELL", (2, 6), (3, 6))
                        and all(self.keys(subsc, tag) == [self.sky_key(val)] for tag, val in (("XCIM", 0x911), ("XCCM", 0x912), ("XLCN", 0x913), ("XCAS", 0x914), ("XEZN", 0x915), ("XCMO", 0x916), ("XILL", 0x917))))
        r_nw, _, _ = self.three([cell_group([(cid, cell(cid, "C", False, **base))])], [cell_group([(cid, cell(cid, "C", False, **dict(base, XCIM=u32(0x911))))])], [cell_group([(cid, cell(cid, "W", False, **base))])], {"a.esp": self.TAGS})
        self.assertEqual(([], "EXTERIOR_CELL_WORLD_UNKNOWN"), (r_nw["items"], r_nw["skipped"][0]["reason"]))
        r_ex, o_ex, v_ex = self.three(*self.exterior((-5, 39), XCIM=u32(0x911)), {"a.esp": {"C.ImageSpace"}})
        p_ex, i_ex, _ = self.written(r_ex, o_ex, v_ex)
        got = self.read_back(p_ex)
        with open(p_ex, "rb") as f:
            tes4 = conflicts.read_tes4(f, p_ex.stat().st_size)
            seen = {k: ch for k, _fid, _raw, ch in cp._walk_plugin(f, tes4["start"], p_ex.stat().st_size, tes4["masters"], p_ex.name, None)}
        self.assertTrue((len(r_ex["items"]), i_ex["records"], self.keys(got[("skyrim.esm", cid, b"CELL")], "XCIM"), ("skyrim.esm", 0x3C, b"WRLD") in got, i_ex["sources"][("skyrim.esm", 0x3C, b"WRLD")]["plugin"], seen[b"CELL"])
                        == (1, 2, [self.sky_key(0x911)], True, "b.esp", [(0, b"WRLD"), (1, struct.pack("<I", 0x3C)), (4, struct.pack("<hh", 1, -1)), (5, struct.pack("<hh", 4, -1))])
                        and all(cp.exterior_labels(g) == tuple(struct.pack("<hh", *x) for x in exp) for g, exp in (((7, 7), ((0, 0), (0, 0))), ((7, 39), ((1, 0), (4, 0))), ((-1, -1), ((-1, -1), (-1, -1))))))
        have = {k: v for k, v in base.items() if k in ("XCLL", "XCIM")}
        r_ins, o_ins, v_ins = self.three([cell_group([(cid, cell(cid, "C", **have))])], [cell_group([(cid, cell(cid, "C", **dict(have, XCCM=u32(0x912))))])], [cell_group([(cid, cell(cid, "W", **have))])], {"a.esp": {"C.Climate"}})
        t_ins = [t for t, _ in self.back(r_ins, o_ins, v_ins, ("skyrim.esm", cid, b"CELL"))]
        r_fam, o_fam, v_fam = self.three(ng(npc(0x810, "N")), ng(npc(0x810, "N", spells=[0x900])), ng(npc(0x810, "N", items=[(0x910, 1)])), {"a.esp": {"Actors.Spells"}})
        t_fam = [t for t, _ in self.back(r_fam, o_fam, v_fam, ("skyrim.esm", 0x810, b"NPC_"))]
        a_flag = _x.record("CELL", cid, [edid("C"), _x.sub("DATA", bytes([0x21, 0])), *[_x.sub(k, v) for k, v in base.items()]])
        self.assertEqual((["EDID", "DATA", "XCLL", "XCCM", "XCIM"], ["EDID", "ACBS", "SPCT", "SPLO", "COCT", "CNTO"], []),
                         (t_ins, t_fam, self.three([cell_group([(cid, cell(cid, "C", **base))])], [cell_group([(cid, a_flag)])], [cell_group([(cid, cell(cid, "C", **base))])], {"a.esp": self.TAGS | {"C.Water"}})[0]["items"]))
class MigrationFingerprintPluginRenewal(Env, unittest.TestCase):
    def _old_mod(self, owned=True):
        folder, prof = self.mo2 / "mods" / lv.MOD_NAME, self.ctx.profile_dir
        folder.mkdir(parents=True)
        (folder / lv.OUTPUT_NAME).write_bytes(b"old")
        if owned: (folder / lv.RECEIPT_NAME).write_text(json.dumps({"schema": lv.RECEIPT_SCHEMA, "mod": lv.MOD_NAME, "fingerprint": "x", "plugins": [lv.OUTPUT_NAME], "files": {}}), encoding="utf-8")
        for n, row in (("modlist.txt", "+" + lv.MOD_NAME), ("plugins.txt", "*" + lv.OUTPUT_NAME), ("loadorder.txt", lv.OUTPUT_NAME)): (prof / n).write_text((prof / n).read_text(encoding="utf-8") + row + "\n", encoding="utf-8")
        (prof / "modops-leveled-hashes.json").write_text("{}", encoding="utf-8")
        return folder
    def test_migration_fingerprint_partition_and_tags(self):
        sky = [(1, 0x900, 1)]
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(3, 0x902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        folder, prof, run_patch = self._old_mod(), self.ctx.profile_dir, lambda: mock.patch.object(modops, "BASE_MASTERS", (SKY,))
        with run_patch(): self.assertEqual(("GENERATED", False), (modops.generate_conflict_patch(self.ctx)["status"], folder.exists()))
        snaps = [p for p in self.ctx.backup.iterdir() if p.name.startswith("snapshot-")]
        self.assertTrue(all("Leveled List Merge" not in (prof / n).read_text(encoding="utf-8") and "Conflict Patch" in (prof / n).read_text(encoding="utf-8") for n in ("modlist.txt", "plugins.txt", "loadorder.txt"))
                        and not (prof / "modops-leveled-hashes.json").exists() and len(snaps) == 1 and any(r["root"] == "mods" and r["rel"] == lv.MOD_NAME for r in json.loads((snaps[0] / "manifest.json").read_text(encoding="utf-8"))["records"]) and (self.mo2 / "mods" / cp.MOD_NAME / cp.OUTPUT_NAME).is_file())
        with run_patch(): self.assertEqual("CURRENT", modops.generate_conflict_patch(self.ctx)["status"])
        self.assertTrue(cp.MOD_NAME in conflicts.generator_owners(self.mo2 / "mods")[cp.OUTPUT_NAME.casefold()] and all(cp.part_name(n).casefold() in conflicts.GENERATOR_PLUGIN_NAMES for n in (2, 9, 32)) and conflicts.generator_ownership_problems(self.mo2, conflicts.ordered_mods(prof)) == [])
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=ValueError("boom")): self.assertEqual("FAILED", modops.go_conflict_patch(self.ctx)["status"])
        pt = (prof / "plugins.txt").read_text(encoding="utf-8")
        self.assertTrue(cp.OUTPUT_NAME in pt and ("*" + cp.OUTPUT_NAME) not in pt)
        self.setUp()
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky + [(3, 0x902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        f2 = self._old_mod(owned=False)
        with run_patch(): modops.generate_conflict_patch(self.ctx)
        self.assertTrue((f2 / lv.OUTPUT_NAME).is_file())
        self.setUp()
        self.two_mods(sky, sky + [(2, 0x901, 1)], sky)
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], visible)
        base, p = cp.fingerprint(order, visible, "m1", True), visible["a.esp"]["path"]
        orig = p.read_bytes()
        self.assertTrue(base == cp.fingerprint(order, visible, "m1", True, cache={}) and base != cp.fingerprint(order, visible, "m2", True) and base != cp.fingerprint(order, visible, "m1", False) and base != cp.fingerprint(order[:-1], visible, "m1", True))
        p.write_bytes(orig.replace(struct.pack("<I", 0x901), struct.pack("<I", 0x903)))
        self.assertNotEqual(base, cp.fingerprint(order, visible, "m1", True))
        p.write_bytes(orig)
        self.mod("Gen", {"ModOps - CHT Fill - X.esp": _t11.plugin([])})
        vis = conflicts.plugin_paths(self.mo2, self.game, ["Gen", "ModB", "ModA"])
        self.assertEqual((base, base), (cp.fingerprint(order, visible, "m1", True), cp.fingerprint([*order, "ModOps - CHT Fill - X.esp"], vis, "m1", True)))
        first, old = cp.rules_digest(), bt.TAG_FACTS["Keywords"]["phase1"]
        bt.TAG_FACTS["Keywords"]["phase1"] = "CHANGED"
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: bt.TAG_FACTS["Keywords"]["phase1"] = old
        vis_p = {f"p{i}.esp": {"name": f"P{i}.esp", "path": Path("x")} for i in range(300)}
        items = [("rec", {"rk": (f"p{i}.esp", 0x800, b"ARMO"), "type": "ARMO", "header": bytes(24), "flags": 0, "subs": [("EDID", [b"x\0"])], "applied": [], "notes": [], "winner": "w"}) for i in range(300)]
        parts, dropped = cp.partition(items, [f"P{i}.esp" for i in range(300)], vis_p)
        self.assertEqual(([253, 47], [], "ModOps - Conflict Patch.esp", "ModOps - Conflict Patch 2.esp"), ([len(p) for p in parts], dropped, cp.part_name(1), cp.part_name(2)))
        res, o, v = self.three(ag(armo(0x800, "Base", [0x900])), ag(armo(0x800, "Base", [0x900, 0x901])), ag(armo(0x800, "Base", [0x900])), {})
        path, info, data = self.written(res, o, v)
        self.assertEqual(0x200, struct.unpack_from("<I", data, 8)[0] & 0x200)
        for bad_info in ({**info, "records": 2}, {**info, "masters": [SKY, EXTRA]}):
            with self.assertRaises(ValueError): cp.validate_plugin(path, bad_info, o, v)
        d2 = bytearray(path.read_bytes())
        d2[d2.index(b"KSIZ") + 6] ^= 0xFF
        path.write_bytes(bytes(d2))
        cp.validate_plugin(path, info, o, v)
        d3 = bytearray(path.read_bytes())
        struct.pack_into("<H", d3, d3.index(b"KWDA") + 4, 7)
        path.write_bytes(bytes(d3))
        with self.assertRaises((ValueError, cp.Skip)): cp.validate_plugin(path, info, o, v)
        ml = bt.Masterlist(bt.parse_yaml("plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"), "sha")
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        vis2 = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        ord2 = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], vis2)
        tagger = cp.Tagger(ord2, vis2, ml, None)
        self.assertEqual(({"Keywords"}, set(), {"FORWARD_TAGGED": 1}), (set(tagger.tags("a.esp")), set(tagger.tags("b.esp")), cp.run(ord2, vis2, set(), tagger.tags)["analysis"]["classes"]))
    def test_renewal_noop_updates_tags_cleanup_and_chain(self):
        import modops_faceforward as ff, modops_translate as tr
        text, sha = ["plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"], ["sha-1"]
        self.game_plugin(SKY, plugin(ag(armo(0x800, "Base", [0x900])), masters=()))
        self.mod("ModA", {"A.esp": plugin(ag(armo(0x800, "Base", [0x900, 0x901])))})
        self.mod("ModB", {"B.esp": plugin(ag(armo(0x800, "Winner", [0x900])))})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        mp = self.ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml"
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(text[0], encoding="utf-8")
        output = self.mo2 / "mods" / cp.MOD_NAME
        def assertRebuilds(expected=True):
            with mock.patch.object(modops, "BASE_MASTERS", (SKY,)), mock.patch.object(bt, "load_masterlist", side_effect=lambda _p, _s: bt.Masterlist(bt.parse_yaml(text[0]), sha[0])), mock.patch.object(cp, "run", wraps=cp.run) as run:
                res = modops.generate_conflict_patch(self.ctx)
            self.assertEqual(1 if expected else 0, run.call_count, res)
            return res
        self.assertEqual("GENERATED", assertRebuilds()["status"])
        again = assertRebuilds(False)
        receipt = json.loads((output / cp.RECEIPT_NAME).read_text(encoding="utf-8"))
        self.assertTrue("age_days" in receipt["masterlist"] and "age_days" in receipt["summary"]["masterlist"] and (again["status"], again["masterlist"]) == ("CURRENT", receipt["masterlist"]))
        self.mod("ModC", {"C.esp": plugin(ag(armo(0x801, "Other", [0x900])))})
        for mods, pls in ((["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"]), (["ModB", "ModA"], ["A.esp", "B.esp"]), (["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])):
            self.profile(mods, pls), assertRebuilds(), assertRebuilds(False)
        path = self.mo2 / "mods" / "ModB" / "B.esp"
        b_ns = path.stat().st_mtime_ns
        path.write_bytes(path.read_bytes().replace(b"Winner", b"Winnes"))
        if path.stat().st_mtime_ns == b_ns: os.utime(path, ns=(path.stat().st_atime_ns, b_ns + 1_000_000_000))
        assertRebuilds(), assertRebuilds(False)
        path.write_bytes(plugin(ag(armo(0x800, "Winner2", [0x900, 0x902]))))
        assertRebuilds(), assertRebuilds(False)
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        assertRebuilds(False)
        self.assertEqual(st.st_mtime_ns + 5_000_000_000, json.loads((self.ctx.profile_dir / "modops-conflict-patch-hashes.json").read_text(encoding="utf-8"))[str(path)][1])
        with mock.patch.object(cp, "VERSION", cp.VERSION + 1000): assertRebuilds()
        assertRebuilds(), assertRebuilds(False)
        with mock.patch.object(cp, "load_vmad_fixes", return_value=[{"id": "t", "plugin": "Nope.esp", "type": "NPC_", "object_id": 1, "script": "S", "properties": [{"name": "P", "type": "Object", "target": {"plugin": "Nope.esp", "object_id": 2, "type": "ARMO", "edid": "E"}}]}]):
            assertRebuilds()
        assertRebuilds()
        sha[0] = "sha-2"
        assertRebuilds(), assertRebuilds(False)
        with mock.patch.object(conflicts, "GENERATOR_PLUGIN_NAMES", frozenset(conflicts.GENERATOR_PLUGIN_NAMES | {"b.esp"})):
            assertRebuilds(), assertRebuilds(False)
        assertRebuilds()
        text[0] = "plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n  - name: B.esp\n    tag:\n      - Names\n"
        assertRebuilds(), assertRebuilds(False)
        mods = conflicts.ordered_mods(self.ctx.profile_dir)
        vis, fill = conflicts.plugin_paths(self.mo2, self.game, mods), self.mo2 / "mods" / tr.FILL_MOD
        fill.mkdir(parents=True, exist_ok=True)
        (fill / "ModOps - CHT Fill.esp").write_bytes(b"fill")
        like = {"mods_dir": self.mo2 / "mods", "mods_lowest_first": [*mods, tr.FILL_MOD], "plugin_names": [SKY, "A.esp", "B.esp", "ModOps - CHT Fill.esp", cp.OUTPUT_NAME]}
        chain = lambda: (tr.conflict_patch_inputs(vis, [SKY, "A.esp", "B.esp", cp.OUTPUT_NAME]), ff.fingerprint(like, self.mo2 / "mods")[0])
        ca = chain()
        assertRebuilds(False)
        self.assertEqual(ca, chain())
        (self.mo2 / "mods" / "ModB" / "B.esp").write_bytes(plugin(ag(armo(0x800, "Winner", [0x900, 0x902]))))
        assertRebuilds()
        cc = chain()
        self.assertTrue(ca[0] != cc[0] and ca[1] != cc[1])
        (output / cp.part_name(2)).write_bytes(b"stale")
        assertRebuilds()
        self.assertFalse((output / cp.part_name(2)).exists())
        self.mod("ModA", {"A.esp": plugin(ag(armo(0x800, "Base", [0x900])))})
        self.assertTrue(assertRebuilds()["status"] == "EMPTY" and not (output / cp.OUTPUT_NAME).exists() and cp.OUTPUT_NAME not in (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))
        assertRebuilds(False)
        info = cp.masterlist_pin_info({"commit": "c", "sha256": "s", "pinned": "2026-01-01"}, today=datetime.date(2026, 11, 12))
        self.assertEqual(((315, True), None), ((info["age_days"], info["stale"]), cp.masterlist_pin_info({})["age_days"]))

if __name__ == "__main__":
    unittest.main()
