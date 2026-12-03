"""P3-T12h: layouts for the types the conflict patch used to skip, localized generator bases, rule (a) on"""
import struct, unittest
from fixture import modops  # noqa: F401
import modops_conflict_patch as cp, modops_conflict_report as RP, modops_conflicts as conflicts, modops_leveled as lv
import test_p3_t11_leveled_lists as _t11, test_p3_t12_conflict_patch as _cp, test_smoke_translate as _x

SKY, EXTRA, FID = "Skyrim.esm", "Extra.esp", 0x01000A00
u32, edid, group_of, plugin = _cp.u32, _cp.edid, _cp.group_of, _cp.plugin

def fp(size, offsets, fid):
    data = bytearray(size)
    for o in offsets: struct.pack_into("<I", data, o, fid)
    return bytes(data)

lenstr = lambda text, width="<H": struct.pack(width, len(text)) + text
vmad = lambda fid, of=2: struct.pack("<hhH", 5, of, 1) + lenstr(b"S") + b"\0" + struct.pack("<H", 1) + lenstr(b"P") + bytes([1, 1]) + (struct.pack("<HhI", 0, -1, fid) if of == 2 else struct.pack("<IhH", fid, -1, 0))
alttex = lambda fid: struct.pack("<II", 1, 3) + b"abc" + struct.pack("<Ii", fid, 0)

def ctda(fid, function=1, kind=0, comp=0, run_on=0, ref=0, size=32):
    d = bytearray(32)
    d[0] = kind
    struct.pack_into("<IHxxIIIII", d, 4, comp, function, fid, 0, run_on, ref, 0)
    return bytes(d[:size])

def body(rtype, fid):
    dest, sounds, effects = [("DEST", bytes(8), 0), ("DSTD", fp(20, (8, 12), fid), 2)], [("YNAM", u32(fid), 1), ("ZNAM", u32(fid), 1)], [("EFID", u32(fid), 1), ("EFIT", bytes(12), 0)]
    return {
        "ACTI": [("VMAD", vmad(fid), 1), ("SNAM", u32(fid), 1), ("KNAM", u32(fid), 1), ("MODS", alttex(fid), 1)] + dest,
        "ALCH": sounds + [("ETYP", u32(fid), 1), ("DATA", bytes(4), 0), ("ENIT", fp(20, (8, 16), fid), 2)] + effects + [("CTDA", ctda(fid), 1)] + dest,
        "BOOK": [("DATA", bytes([4, 0, 0, 0]) + u32(fid) + bytes(8), 1), ("INAM", u32(fid), 1)] + sounds + dest,
        "CONT": [("DATA", bytes(5), 0), ("SNAM", u32(fid), 1), ("QNAM", u32(fid), 1)] + dest,
        "COBJ": [("CNAM", u32(fid), 1), ("BNAM", u32(fid), 1), ("CTDA", ctda(fid), 1)],
        "INGR": sounds + [("ETYP", u32(fid), 1), ("DATA", bytes(8), 0), ("ENIT", bytes(8), 0)] + effects + dest,
        "LIGH": [("DATA", bytes(48), 0), ("FNAM", bytes(4), 0), ("SNAM", u32(fid), 1), ("LNAM", u32(fid), 1)] + dest,
        "MGEF": [("MDOB", u32(fid), 1), ("DATA", fp(152, (8, 24, 32, 36, 72, 76, 92, 96, 100, 108, 116, 120, 124, 128, 132, 136), fid), 16), ("ESCE", u32(fid), 1), ("SNDD", fp(16, (4, 12), fid), 2)],
        "SCRL": [("MDOB", u32(fid), 1), ("ETYP", u32(fid), 1), ("DATA", bytes(8), 0), ("SPIT", fp(36, (32,), fid), 1)] + sounds + effects + dest,
        "SLGM": [("DATA", bytes(8), 0), ("SOUL", bytes(1), 0), ("SLCP", bytes(1), 0), ("NAM0", u32(fid), 1)] + sounds + dest,
        "WEAP": [("VMAD", vmad(fid), 1), ("EITM", u32(fid), 1), ("EAMT", bytes(2), 0), ("ETYP", u32(fid), 1), ("BIDS", u32(fid), 1), ("BAMT", u32(fid), 1), ("MO3S", alttex(fid), 1),
                 ("INAM", u32(fid), 1), ("WNAM", u32(fid), 1), ("SNAM", u32(fid), 1), ("XNAM", u32(fid), 1), ("NAM7", u32(fid), 1), ("TNAM", u32(fid), 1), ("UNAM", u32(fid), 1),
                 ("NAM9", u32(fid), 1), ("NAM8", u32(fid), 1), ("DATA", bytes(10), 0), ("DNAM", bytes(100), 0), ("CRDT", fp(24, (16,), fid), 1), ("VNAM", bytes(4), 0), ("CNAM", u32(fid), 1)] + sounds + dest,
        "LCTN": [("ACPR", fp(12, (0, 4), fid), 2), ("LCPR", fp(12, (0, 4), fid), 2), ("RCPR", u32(fid), 1), ("ACUN", fp(12, (0, 4, 8), fid), 3), ("LCUN", fp(12, (0, 4, 8), fid), 3),
                 ("RCUN", u32(fid), 1), ("ACSR", fp(16, (0, 4, 8), fid), 3), ("LCSR", fp(16, (0, 4, 8), fid), 3), ("RCSR", u32(fid), 1), ("ACEC", u32(fid) + bytes(8), 1),
                 ("LCEC", u32(fid) + bytes(4), 1), ("RCEC", u32(fid), 1), ("ACID", u32(fid), 1), ("LCID", u32(fid), 1), ("ACEP", fp(12, (0, 4), fid), 2),
                 ("LCEP", fp(12, (0, 4), fid), 2), ("PNAM", u32(fid), 1), ("NAM1", u32(fid), 1), ("FNAM", u32(fid), 1), ("MNAM", u32(fid), 1), ("NAM0", u32(fid), 1),
                 ("RNAM", bytes(4), 0), ("CNAM", bytes(4), 0)],
    }[rtype]

def make(rtype, form_id, name, parts, forward):
    subs = [edid(name)] + [_x.sub(tag, payload) for tag, payload, _n in parts]
    if forward[0] == "obnd": subs.append(_x.sub("OBND", struct.pack("<6h", *forward[1])))
    elif forward[0] == "kwda": subs += [_x.sub("KSIZ", u32(len(forward[1]))), _x.sub("KWDA", u32(*forward[1]))]
    else: subs += [_x.sub("COCT", u32(len(forward[1])))] + [_x.sub("CNTO", u32(item, 1)) for item in forward[1]]
    return _x.record(rtype, form_id, subs)

FORWARD = {"ACTI": ("obnd", ()), "BOOK": ("obnd", ()), "INGR": ("obnd", ()), "LIGH": ("obnd", ()), "SLGM": ("obnd", ()),
           "ALCH": ("kwda", ("Keywords",)), "SCRL": ("kwda", ("Keywords",)), "WEAP": ("kwda", ("Keywords",)),
           "MGEF": ("kwda", ("Keywords",)), "LCTN": ("kwda", ("Keywords",)), "CONT": ("cnto", ("Invent.Add",)), "COBJ": ("cnto", ("Invent.Add",))}

class Layouts(_cp.Env, unittest.TestCase):
    def test_every_new_type_is_forwarded_and_its_formids_are_remapped(self):
        for rtype, (kind, tags) in sorted(FORWARD.items()):
            with self.subTest(rtype=rtype):
                self.setUp()
                base_f = {"obnd": ("obnd", (0,) * 6), "kwda": ("kwda", [0x900]), "cnto": ("cnto", [0x900])}[kind]
                lose_f = {"obnd": ("obnd", (1, 2, 3, 4, 5, 6)), "kwda": ("kwda", [0x900, 0x901]), "cnto": ("cnto", [0x900, 0x901])}[kind]
                win_f, plain, rich = ("cnto", [FID]) if kind == "cnto" else base_f, body(rtype, 0x900), body(rtype, FID)
                res, order, visible = self.three([group_of(rtype, [make(rtype, 0x800, "Base", plain, base_f)])], [group_of(rtype, [make(rtype, 0x800, "Base", plain, lose_f)])],
                                                 [group_of(rtype, [make(rtype, 0x800, "Winner", rich, win_f)])], {"a.esp": set(tags)} if tags else {}, b_masters=(SKY, EXTRA), extra=True)
                self.assertEqual([], res["skipped"], rtype)
                path, info, _ = self.written(res, order, visible)
                self.assertEqual([SKY, EXTRA], info["masters"])
                subs = self.read_back(path)[("skyrim.esm", 0x800, rtype.encode())]
                for tag, _p, count in rich:
                    if count: self.assertEqual([("extra.esp", 0xA00)] * count, self.keys(subs, tag), f"{rtype}.{tag}")
                self.assertEqual([_x.z("Winner")], self.raw(subs, "EDID"))
                if kind == "obnd": self.assertEqual([struct.pack("<6h", 1, 2, 3, 4, 5, 6)], self.raw(subs, "OBND"))
                elif kind == "kwda": self.assertEqual(([self.sky_key(0x900), self.sky_key(0x901)], [u32(2)]), (self.keys(subs, "KWDA"), self.raw(subs, "KSIZ")))
                else: self.assertEqual(([("extra.esp", 0xA00), self.sky_key(0x901)], [u32(2)]), (self.keys(subs, "CNTO"), self.raw(subs, "COCT")))

    def test_insert_position_unsupported_counter_and_deferred_groups(self):
        plain = body("ALCH", 0x900)
        res, order, vis = self.three([group_of("ALCH", [_x.record("ALCH", 0x800, [edid("B")] + [_x.sub(t, p) for t, p, _ in plain])])],
                                     [group_of("ALCH", [make("ALCH", 0x800, "B", plain, ("kwda", [0x900]))])],
                                     [group_of("ALCH", [_x.record("ALCH", 0x800, [edid("W"), _x.sub("OBND", bytes(12)), _x.sub("FULL", _x.z("Name"))] + [_x.sub(t, p) for t, p, _ in plain])])], {"a.esp": {"Keywords"}})
        tags = [t for t, _ in self.read_back(self.written(res, order, vis)[0])[("skyrim.esm", 0x800, b"ALCH")]]
        self.assertTrue(tags.index("FULL") < tags.index("KSIZ") and tags.index("KWDA") < tags.index("DEST"))
        self.setUp()
        ammo = lambda n, w: _x.record("AMMO", 0x800, [edid(n), _x.sub("KSIZ", u32(len(w))), _x.sub("KWDA", u32(*w))])
        self.assertEqual("UNSUPPORTED_TYPE AMMO", self.three([group_of("AMMO", [ammo("B", [0x900])])], [group_of("AMMO", [ammo("B", [0x900, 0x901])])], [group_of("AMMO", [ammo("B", [0x900])])], {})[0]["skipped"][0]["reason"])
        self.setUp()
        ammo_c = lambda n, c: _x.record("AMMO", 0x800, [edid(n), _x.sub("KSIZ", u32(c)), _x.sub("KWDA", u32(0x900))])
        r_c, _, _ = self.three([group_of("AMMO", [ammo_c("B", 1)])], [group_of("AMMO", [ammo_c("B", 2)])], [group_of("AMMO", [ammo_c("B", 1)])], {})
        rep = RP.build_report(r_c)
        self.assertEqual(("NO_WHITELISTED_GROUP:AMMO", "KEPT", 0, 1, {"NO_WHITELISTED_GROUP:AMMO": 1}, 0), (r_c["skipped"][0]["reason"], r_c["skipped"][0]["class"], rep["classification"]["unclassified"], rep["classification"]["skipped"], rep["skips"]["by_reason"], rep["skips"]["unsupported_type_total"]))
        self.setUp()
        base, loser = [x for x in plain if x[0] != "DATA"] + [("DATA", struct.pack("<IfH", 10, 1.0, 5), 0)], [x for x in plain if x[0] != "DATA"] + [("DATA", struct.pack("<IfH", 99, 1.0, 5), 0)]
        r_d, _, _ = self.three([group_of("WEAP", [make("WEAP", 0x800, "B", base, ("obnd", (0,) * 6))])], [group_of("WEAP", [make("WEAP", 0x800, "B", loser, ("obnd", (0,) * 6))])], [group_of("WEAP", [make("WEAP", 0x800, "B", base, ("obnd", (0,) * 6))])], {"a.esp": {"Stats"}})
        self.assertEqual(([], []), (r_d["items"], r_d["skipped"]))

class SubrecordKinds(unittest.TestCase):
    MASTERS = [SKY, EXTRA]
    decode = lambda self, rtype, tag, payload, **kw: cp.decode_sub(rtype, tag, payload, self.MASTERS, "P.esp", **kw)
    keys = lambda self, parts: [p.key for p in parts if isinstance(p, cp.F)]
    def test_vmad_ctda_alttex_book_crdt_lstring_and_orders(self):
        self.assertEqual(([("extra.esp", 0xA00)], [("extra.esp", 0xA00)]), (self.keys(self.decode("NPC_", "VMAD", vmad(FID))), self.keys(self.decode("NPC_", "VMAD", vmad(FID, 1)))))
        for of in (1, 2): self.assertEqual(vmad(FID, of), cp.encode_parts(self.decode("ARMO", "VMAD", vmad(FID, of)), lambda k: (1 << 24 | k[1]) if k[0] == "extra.esp" else k[1]))
        props = [(2, lenstr(b"text")), (3, struct.pack("<i", 7)), (4, struct.pack("<f", 1.5)), (5, b"\1"), (11, struct.pack("<I", 2) + struct.pack("<HhI", 0, -1, FID) * 2),
                 (12, struct.pack("<I", 1) + lenstr(b"x")), (13, struct.pack("<I", 2) + bytes(8)), (14, struct.pack("<I", 1) + bytes(4)), (15, struct.pack("<I", 3) + bytes(3)), (0, b"")]
        pl = struct.pack("<hhH", 5, 2, 1) + lenstr(b"S") + b"\0" + struct.pack("<H", len(props)) + b"".join(lenstr(b"p") + bytes([k, 1]) + v for k, v in props)
        self.assertEqual([("extra.esp", 0xA00)] * 2, self.keys(self.decode("CONT", "VMAD", pl)))
        for bad in (vmad(FID) + b"\0", vmad(FID)[:-1], struct.pack("<hhH", 5, 3, 0)):
            with self.assertRaises(cp.Skip): self.decode("NPC_", "VMAD", bad)
        self.assertEqual(("rn", [("extra.esp", 0xA00)], [], [], [("extra.esp", 0xA00)] * 3, [("extra.esp", 0xA00)]),
                         (cp.CTDA_FUNCTIONS[1], self.keys(self.decode("COBJ", "CTDA", ctda(FID))), self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x02))),
                          self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x08))), self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x04, comp=FID, run_on=2, ref=FID))), self.keys(self.decode("COBJ", "CTDA", ctda(FID, size=28)))))
        cpay = ctda(FID, kind=0x04, comp=FID, run_on=2, ref=FID)
        self.assertEqual(cpay, cp.encode_parts(self.decode("MGEF", "CTDA", cpay), lambda k: 0x01000A00))
        for bad_c in (ctda(FID, function=9999), ctda(FID)[:30]):
            with self.assertRaises(cp.Skip): self.decode("COBJ", "CTDA", bad_c)
        base_v = bytearray(ctda(0, function=next(i for i, c in cp.CTDA_FUNCTIONS.items() if "v" in c)))
        struct.pack_into("<Ii", base_v, 16, FID, 0)
        struct.pack_into("<i", base_v, 12, 0)
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("COBJ", "CTDA", bytes(base_v))))
        struct.pack_into("<i", base_v, 12, 5)
        self.assertEqual([], self.keys(self.decode("COBJ", "CTDA", bytes(base_v))))
        flags = lambda v: bytes([v, 0, 0, 0]) + u32(FID) + bytes(8)
        self.assertEqual(([("extra.esp", 0xA00)], [("extra.esp", 0xA00)], [], [("extra.esp", 0xA00)], [("extra.esp", 0xA00)]),
                         (self.keys(self.decode("WEAP", "MO3S", alttex(FID))), self.keys(self.decode("BOOK", "DATA", flags(4))), self.keys(self.decode("BOOK", "DATA", flags(1))), self.keys(self.decode("WEAP", "CRDT", fp(24, (16,), FID))), self.keys(self.decode("WEAP", "CRDT", fp(16, (12,), FID)))))
        for rt, tg, pay in (("WEAP", "MO3S", alttex(FID) + b"\0"), ("WEAP", "CRDT", bytes(20))):
            with self.assertRaises(cp.Skip): self.decode(rt, tg, pay)
        seen = []
        self.assertEqual(([b"Name\0"], [b"Text\0"], [("WEAP", "FULL", u32(5))]), (self.decode("WEAP", "FULL", b"Name\0"), self.decode("WEAP", "FULL", u32(5), strings=lambda r, t, p: seen.append((r, t, p)) or b"Text\0"), seen))
        for rt in FORWARD: self.assertEqual([], [t for t in cp.LAYOUT[rt] if t not in cp.ORDER[rt]], rt)

class Localized(_cp.Env, unittest.TestCase):
    armo_loc = lambda self, n, ids: _x.plugin_bytes([group_of("ARMO", [_cp.armo(0x800, n, [0x900], [_x.sub("FULL", u32(ids[0])), _x.sub("DESC", u32(ids[1]))])])], masters=[SKY], localized=True)
    tables = lambda self, full=((1, "Iron Name"),), desc=((2, "Long text"),): {"Strings/B_english.STRINGS": _x.strings_file(list(full)), "Strings/B_english.DLSTRINGS": _x.strings_file(list(desc), "dlstrings")}
    def setup_world(self, winner_files):
        self.game_plugin(SKY, plugin([group_of("ARMO", [_cp.armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [_cp.armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", winner_files)
    def test_localized_winner_empty_id_missing_and_generator_base(self):
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2)), **self.tables()})
        res, order, vis = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([], res["skipped"])
        p1, _, _ = self.written(res, order, vis)
        self.assertFalse(cp.scan_plugin(p1, p1.name)["flags"] & 0x80)
        s1 = self.read_back(p1)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual(([_x.z("Iron Name")], [_x.z("Long text")], [self.sky_key(0x900), self.sky_key(0x901)]), (self.raw(s1, "FULL"), self.raw(s1, "DESC"), self.keys(s1, "KWDA")))
        self.setup_world({"B.esp": self.armo_loc("Winner", (0, 2)), **self.tables()})
        r2, o2, v2 = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([b"\0"], self.raw(self.read_back(self.written(r2, o2, v2)[0])[("skyrim.esm", 0x800, b"ARMO")], "FULL"))
        self.setUp()
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2))})
        self.assertEqual("LOCALIZED_STRINGS_NOT_FOUND", self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})[0]["skipped"][0]["reason"])
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2)), **self.tables(full=((7, "Other"),))})
        self.assertEqual("LOCALIZED_STRING_MISSING ARMO.FULL", self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})[0]["skipped"][0]["reason"])
        self.setUp()
        self.setup_world({"B.esp": plugin([group_of("ARMO", [_cp.armo(0x800, "Winner", [0x900])])])})
        self.mod("ModG", {"Gen.esp": _x.plugin_bytes([group_of("ARMO", [_cp.armo(0x800, "Gen", [0x900], [_x.sub("FULL", u32(3))])])], masters=[SKY], localized=True), "Strings/Gen_english.STRINGS": _x.strings_file([(3, "Generated Name")])})
        rg, og, vg = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"], {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        sg = self.read_back(self.written(rg, og, vg)[0])[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual(([], [_x.z("Generated Name")], [self.sky_key(0x900), self.sky_key(0x901)]), (rg["skipped"], self.raw(sg, "FULL"), self.keys(sg, "KWDA")))
    def test_english_fallback_and_fingerprint(self):
        folder = self.mo2 / "mods" / "ModB"
        (folder / "Strings").mkdir(parents=True)
        pp = folder / "B.esp"
        pp.write_bytes(b"")
        (folder / "Strings" / "B_chinese.STRINGS").write_bytes(_x.strings_file([(1, "Chinese")]))
        self.assertEqual(b"Chinese", cp.StringTables(pp).table("strings")[1])
        (folder / "Strings" / "B_english.STRINGS").write_bytes(_x.strings_file([(1, "English")]))
        self.assertEqual(b"English", cp.StringTables(pp).table("strings")[1])
        with self.assertRaises(cp.Skip): cp.StringTables(pp).table("ilstrings")
        self.setUp()
        self.setup_world({"B.esp": self.armo_loc("Winner", (1, 2)), **self.tables()})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        vis = conflicts.plugin_paths(self.mo2, self.game, ["ModB", "ModA"])
        order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], vis)
        before = cp.fingerprint(order, vis, "m", True)
        (self.mo2 / "mods" / "ModB" / "Strings" / "B_english.STRINGS").write_bytes(_x.strings_file([(1, "Iron Nome")]))
        self.assertNotEqual(before, cp.fingerprint(order, vis, "m", True))

class LeveledRuleA(_cp.Env, unittest.TestCase):
    lvl = staticmethod(lambda form_id, entries, lvlf=1, llct=None, edid_text="L", chance=0: _x.record("LVLI", form_id, [edid(edid_text), _x.sub("LVLD", bytes([chance])), _x.sub("LVLF", bytes([lvlf])), _x.sub("LLCT", bytes([len(entries) if llct is None else llct]))] + [_t11.lvlo(*e) for e in entries]))
    def run_case(self, game, loser, winner):
        self.game_plugin(SKY, _x.plugin_bytes([group_of("LVLI", [game])], masters=()))
        self.mod("ModA", {"A.esp": _x.plugin_bytes([group_of("LVLI", [loser])], masters=[SKY])})
        self.mod("ModB", {"B.esp": _x.plugin_bytes([group_of("LVLI", [winner])], masters=[SKY])})
        res, order, vis = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        data, info = cp.build_plugin(res["parts"][0], order, vis, 1)
        path = self.base / info["name"]
        path.write_bytes(data)
        cp.validate_plugin(path, info, order, vis, cp.type_lookup(res["analysis"]["meta"]), res["analysis"]["meta"])
        return res, lv.read_lists(path)["lists"][("skyrim.esm", 0x800)]
    def test_leveled_rule_a_and_unsupported_group(self):
        sky1, sky2 = [(1, 0x900, 1)], [(1, 0x900, 1), (5, 0x901, 1)]
        r1, rec1 = self.run_case(self.lvl(0x800, sky1, lvlf=0), self.lvl(0x800, sky1, lvlf=3), self.lvl(0x800, sky1, lvlf=0, edid_text="Winner"))
        rep1 = RP.build_report(r1)["classification"]
        self.assertEqual((b"\3", b"Winner\0", 0, 0, True, 1), (next(p for t, p in rec1["subs"] if t == b"LVLF"), next(p for t, p in rec1["subs"] if t == b"EDID"), rep1["dropped_by_build"], rep1["unclassified"], rep1["ok"], r1["leveled"]["records"]))
        self.setUp()
        r2, rec2 = self.run_case(self.lvl(0x800, sky2), self.lvl(0x800, [(3, 0x900, 1), (5, 0x901, 1)]), self.lvl(0x800, sky2))
        self.assertEqual(([3, 5], 2, 1), ([e[1] for e in rec2["entries"]], len(rec2["entries"]), r2["leveled"]["tag_driven_records"]))
        self.setUp()
        r3, rec3 = self.run_case(self.lvl(0x800, sky2), self.lvl(0x800, sky2, llct=9), self.lvl(0x800, sky2))
        self.assertEqual((sky2, 0, 0), ([(e[1], e[0][1], e[2]) for e in rec3["entries"]], RP.build_report(r3)["classification"]["dropped_by_build"], r3["leveled"]["tag_driven_records"]))
        self.setUp()
        _, rec4 = self.run_case(self.lvl(0x800, sky1), _x.record("LVLI", 0x800, [edid("L"), _x.sub("LVLD", bytes(1)), _x.sub("LLCT", bytes([1])), _t11.lvlo(1, 0x900, 1)]), self.lvl(0x800, sky1))
        self.assertNotIn(b"LVLF", [t for t, _ in rec4["subs"]])
        with self.assertRaises(cp.Skip): cp._lvl_apply_forward_a({"entries": []}, {"subs": []}, [{"sub": "COCT", "loser": "a", "reason": "SINGLE_LOSER"}, {"sub": "XYZ", "loser": "a", "reason": "SINGLE_LOSER"}], lambda pk: {}, {"a": 0}, None, [])

class Versioning(unittest.TestCase):
    def test_version_and_digest_cover_the_new_tables(self):
        self.assertGreaterEqual(cp.VERSION, 2)
        first = cp.rules_digest()
        cp.CTDA_FUNCTIONS[1] = "nn"
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: cp.CTDA_FUNCTIONS[1] = "rn"
        self.assertEqual(first, cp.rules_digest())
        old, cp.LAYOUT["WEAP"]["CRDT"] = cp.LAYOUT["WEAP"]["CRDT"], ("raw", None)
        try: self.assertNotEqual(first, cp.rules_digest())
        finally: cp.LAYOUT["WEAP"]["CRDT"] = old

if __name__ == "__main__":
    unittest.main()
