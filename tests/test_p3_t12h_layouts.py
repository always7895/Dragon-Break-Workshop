"""P3-T12h: layouts for the types the conflict patch used to skip, localized generator bases, rule (a) on
leveled lists and the NO_WHITELISTED_GROUP class. Offline synthetic plugins; every test writes real plugin bytes,
runs the production analysis and writer and re-parses the result (`written` also runs validate_plugin, which
re-decodes the patch and its source by resolved FormID)."""
import struct
import unittest

from fixture import modops  # noqa: F401  (puts tools/ on sys.path)
import modops_conflict_patch as cp
import modops_conflict_report as RP
import modops_conflicts as conflicts
import modops_leveled as lv
import test_p3_t11_leveled_lists as _t11
import test_p3_t12_conflict_patch as _cp
import test_smoke_translate as _x

SKY, EXTRA = "Skyrim.esm", "Extra.esp"
FID = 0x01000A00  # Extra.esp (index 1) in the winner's master list [Skyrim.esm, Extra.esp]
u32 = _cp.u32
edid = _cp.edid
group_of = _cp.group_of
plugin = _cp.plugin


def fp(size, offsets, fid):
    """A payload of `size` zero bytes with the FormID at each offset."""
    data = bytearray(size)
    for offset in offsets:
        struct.pack_into("<I", data, offset, fid)
    return bytes(data)


def lenstr(text, width="<H"):
    return struct.pack(width, len(text)) + text


def vmad(fid, object_format=2):
    """One script, one object property (format 2: unused, alias, FormID; format 1: FormID, alias, unused)."""
    value = struct.pack("<HhI", 0, -1, fid) if object_format == 2 else struct.pack("<IhH", fid, -1, 0)
    return (struct.pack("<hhH", 5, object_format, 1) + lenstr(b"S") + b"\0" + struct.pack("<H", 1)
            + lenstr(b"P") + bytes([1, 1]) + value)


def alttex(fid):
    return struct.pack("<II", 1, 3) + b"abc" + struct.pack("<Ii", fid, 0)


def ctda(fid, function=1, kind=0, comp=0, run_on=0, ref=0, size=32):
    data = bytearray(32)
    data[0] = kind
    struct.pack_into("<IHxxIIIII", data, 4, comp, function, fid, 0, run_on, ref, 0)
    return bytes(data[:size])


def body(rtype, fid):
    """(tag, payload, FormIDs the layout must find) of the type-specific subrecords with `fid` in them."""
    dest = [("DEST", bytes(8), 0), ("DSTD", fp(20, (8, 12), fid), 2)]
    sounds = [("YNAM", u32(fid), 1), ("ZNAM", u32(fid), 1)]
    effects = [("EFID", u32(fid), 1), ("EFIT", bytes(12), 0)]
    table = {
        "ACTI": [("VMAD", vmad(fid), 1), ("SNAM", u32(fid), 1), ("KNAM", u32(fid), 1), ("MODS", alttex(fid), 1)] + dest,
        "ALCH": sounds + [("ETYP", u32(fid), 1), ("DATA", bytes(4), 0), ("ENIT", fp(20, (8, 16), fid), 2)]
                + effects + [("CTDA", ctda(fid), 1)] + dest,
        "BOOK": [("DATA", bytes([4, 0, 0, 0]) + u32(fid) + bytes(8), 1), ("INAM", u32(fid), 1)] + sounds + dest,
        "CONT": [("DATA", bytes(5), 0), ("SNAM", u32(fid), 1), ("QNAM", u32(fid), 1)] + dest,
        "COBJ": [("CNAM", u32(fid), 1), ("BNAM", u32(fid), 1), ("CTDA", ctda(fid), 1)],
        "INGR": sounds + [("ETYP", u32(fid), 1), ("DATA", bytes(8), 0), ("ENIT", bytes(8), 0)] + effects + dest,
        "LIGH": [("DATA", bytes(48), 0), ("FNAM", bytes(4), 0), ("SNAM", u32(fid), 1), ("LNAM", u32(fid), 1)] + dest,
        "MGEF": [("MDOB", u32(fid), 1), ("DATA", fp(152, (8, 24, 32, 36, 72, 76, 92, 96, 100, 108, 116, 120, 124,
                                                           128, 132, 136), fid), 16),
                 ("ESCE", u32(fid), 1), ("SNDD", fp(16, (4, 12), fid), 2)],
        "SCRL": [("MDOB", u32(fid), 1), ("ETYP", u32(fid), 1), ("DATA", bytes(8), 0),
                 ("SPIT", fp(36, (32,), fid), 1)] + sounds + effects + dest,
        "SLGM": [("DATA", bytes(8), 0), ("SOUL", bytes(1), 0), ("SLCP", bytes(1), 0), ("NAM0", u32(fid), 1)]
                + sounds + dest,
        "WEAP": [("VMAD", vmad(fid), 1), ("EITM", u32(fid), 1), ("EAMT", bytes(2), 0), ("ETYP", u32(fid), 1),
                 ("BIDS", u32(fid), 1), ("BAMT", u32(fid), 1), ("MO3S", alttex(fid), 1), ("INAM", u32(fid), 1),
                 ("WNAM", u32(fid), 1), ("SNAM", u32(fid), 1), ("XNAM", u32(fid), 1), ("NAM7", u32(fid), 1),
                 ("TNAM", u32(fid), 1), ("UNAM", u32(fid), 1), ("NAM9", u32(fid), 1), ("NAM8", u32(fid), 1),
                 ("DATA", bytes(10), 0), ("DNAM", bytes(100), 0), ("CRDT", fp(24, (16,), fid), 1),
                 ("VNAM", bytes(4), 0), ("CNAM", u32(fid), 1)] + sounds + dest,
        "LCTN": [("ACPR", fp(12, (0, 4), fid), 2), ("LCPR", fp(12, (0, 4), fid), 2), ("RCPR", u32(fid), 1),
                 ("ACUN", fp(12, (0, 4, 8), fid), 3), ("LCUN", fp(12, (0, 4, 8), fid), 3), ("RCUN", u32(fid), 1),
                 ("ACSR", fp(16, (0, 4, 8), fid), 3), ("LCSR", fp(16, (0, 4, 8), fid), 3), ("RCSR", u32(fid), 1),
                 ("ACEC", u32(fid) + bytes(8), 1), ("LCEC", u32(fid) + bytes(4), 1), ("RCEC", u32(fid), 1),
                 ("ACID", u32(fid), 1), ("LCID", u32(fid), 1), ("ACEP", fp(12, (0, 4), fid), 2),
                 ("LCEP", fp(12, (0, 4), fid), 2), ("PNAM", u32(fid), 1), ("NAM1", u32(fid), 1),
                 ("FNAM", u32(fid), 1), ("MNAM", u32(fid), 1), ("NAM0", u32(fid), 1), ("RNAM", bytes(4), 0),
                 ("CNAM", bytes(4), 0)],
    }
    return table[rtype]


def make(rtype, form_id, name, parts, forward):
    """A record: EDID, the type's body and the forwarded group (kind: obnd, kwda or cnto) with its value."""
    subs = [edid(name)] + [_x.sub(tag, payload) for tag, payload, _n in parts]
    if forward[0] == "obnd":
        subs.append(_x.sub("OBND", struct.pack("<6h", *forward[1])))
    elif forward[0] == "kwda":
        subs += [_x.sub("KSIZ", u32(len(forward[1]))), _x.sub("KWDA", u32(*forward[1]))]
    else:
        subs.append(_x.sub("COCT", u32(len(forward[1]))))
        subs += [_x.sub("CNTO", u32(item, 1)) for item in forward[1]]
    return _x.record(rtype, form_id, subs)


# type: (forward kind, tags) - OBND forwards by untagged rule (a), KWDA by the Keywords tag, CNTO by Invent.Add
FORWARD = {"ACTI": ("obnd", ()), "BOOK": ("obnd", ()), "INGR": ("obnd", ()), "LIGH": ("obnd", ()),
           "SLGM": ("obnd", ()), "ALCH": ("kwda", ("Keywords",)), "SCRL": ("kwda", ("Keywords",)),
           "WEAP": ("kwda", ("Keywords",)), "MGEF": ("kwda", ("Keywords",)), "LCTN": ("kwda", ("Keywords",)),
           "CONT": ("cnto", ("Invent.Add",)), "COBJ": ("cnto", ("Invent.Add",))}


class Layouts(_cp.Env, unittest.TestCase):
    def test_every_new_type_is_forwarded_and_its_formids_are_remapped(self):
        for rtype, (kind, tags) in sorted(FORWARD.items()):
            with self.subTest(rtype=rtype):
                self.setUp()
                base_fwd = {"obnd": ("obnd", (0,) * 6), "kwda": ("kwda", [0x900]), "cnto": ("cnto", [0x900])}[kind]
                loser_fwd = {"obnd": ("obnd", (1, 2, 3, 4, 5, 6)), "kwda": ("kwda", [0x900, 0x901]),
                             "cnto": ("cnto", [0x900, 0x901])}[kind]
                winner_fwd = ("cnto", [FID]) if kind == "cnto" else base_fwd
                plain, rich = body(rtype, 0x900), body(rtype, FID)
                result, order, visible = self.three(
                    [group_of(rtype, [make(rtype, 0x800, "Base", plain, base_fwd)])],
                    [group_of(rtype, [make(rtype, 0x800, "Base", plain, loser_fwd)])],
                    [group_of(rtype, [make(rtype, 0x800, "Winner", rich, winner_fwd)])],
                    {"a.esp": set(tags)} if tags else {}, b_masters=(SKY, EXTRA), extra=True)
                self.assertEqual([], result["skipped"], rtype)
                path, info, _data = self.written(result, order, visible)
                self.assertEqual([SKY, EXTRA], info["masters"])
                subs = self.read_back(path)[("skyrim.esm", 0x800, rtype.encode())]
                for tag, _payload, count in rich:
                    if count:
                        self.assertEqual([("extra.esp", 0xA00)] * count, self.keys(subs, tag), f"{rtype}.{tag}")
                self.assertEqual([_x.z("Winner")], self.raw(subs, "EDID"))
                if kind == "obnd":
                    self.assertEqual([struct.pack("<6h", 1, 2, 3, 4, 5, 6)], self.raw(subs, "OBND"))
                elif kind == "kwda":
                    self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))
                    self.assertEqual([u32(2)], self.raw(subs, "KSIZ"))
                else:
                    self.assertEqual([("extra.esp", 0xA00), self.sky_key(0x901)], self.keys(subs, "CNTO"))
                    self.assertEqual([u32(2)], self.raw(subs, "COCT"))

    def test_absent_keywords_are_inserted_at_the_xedit_position(self):
        plain = body("ALCH", 0x900)
        winner = _x.record("ALCH", 0x800, [edid("W"), _x.sub("OBND", bytes(12)), _x.sub("FULL", _x.z("Name"))]
                           + [_x.sub(t, p) for t, p, _n in plain])
        result, order, visible = self.three(
            [group_of("ALCH", [_x.record("ALCH", 0x800, [edid("B")] + [_x.sub(t, p) for t, p, _n in plain])])],
            [group_of("ALCH", [make("ALCH", 0x800, "B", plain, ("kwda", [0x900]))])],
            [group_of("ALCH", [winner])], {"a.esp": {"Keywords"}})
        path, _i, _d = self.written(result, order, visible)
        tags = [t for t, _p in self.read_back(path)[("skyrim.esm", 0x800, b"ALCH")]]
        self.assertLess(tags.index("FULL"), tags.index("KSIZ"))
        self.assertLess(tags.index("KWDA"), tags.index("DEST"))

    def test_a_type_outside_the_table_is_still_unsupported(self):
        ammo = lambda name, words: _x.record("AMMO", 0x800, [edid(name), _x.sub("KSIZ", u32(len(words))),
                                                              _x.sub("KWDA", u32(*words))])
        result, _o, _v = self.three([group_of("AMMO", [ammo("B", [0x900])])],
                                    [group_of("AMMO", [ammo("B", [0x900, 0x901])])],
                                    [group_of("AMMO", [ammo("B", [0x900])])], {})
        self.assertEqual("UNSUPPORTED_TYPE AMMO", result["skipped"][0]["reason"])

    def test_a_type_whose_only_forward_is_a_derived_counter_is_kept_with_a_reason(self):
        ammo = lambda name, count: _x.record("AMMO", 0x800, [edid(name), _x.sub("KSIZ", u32(count)),
                                                              _x.sub("KWDA", u32(0x900))])
        result, _o, _v = self.three([group_of("AMMO", [ammo("B", 1)])], [group_of("AMMO", [ammo("B", 2)])],
                                    [group_of("AMMO", [ammo("B", 1)])], {})
        row = result["skipped"][0]
        self.assertEqual(("NO_WHITELISTED_GROUP:AMMO", "KEPT"), (row["reason"], row["class"]))
        report = RP.build_report(result)
        self.assertEqual(0, report["classification"]["unclassified"])
        self.assertEqual(1, report["classification"]["skipped"])
        self.assertEqual({"NO_WHITELISTED_GROUP:AMMO": 1}, report["skips"]["by_reason"])
        self.assertEqual(0, report["skips"]["unsupported_type_total"])

    def test_deferred_groups_stay_unforwarded(self):
        # a loser that changes the weapon's DATA (Stats, deferred) and nothing else writes no record
        data = lambda value: [("DATA", struct.pack("<IfH", value, 1.0, 5), 0)]
        plain = body("WEAP", 0x900)
        base = [x for x in plain if x[0] != "DATA"] + data(10)
        loser = [x for x in plain if x[0] != "DATA"] + data(99)
        result, _o, _v = self.three(
            [group_of("WEAP", [make("WEAP", 0x800, "B", base, ("obnd", (0,) * 6))])],
            [group_of("WEAP", [make("WEAP", 0x800, "B", loser, ("obnd", (0,) * 6))])],
            [group_of("WEAP", [make("WEAP", 0x800, "B", base, ("obnd", (0,) * 6))])], {"a.esp": {"Stats"}})
        self.assertEqual([], result["items"])
        self.assertEqual([], result["skipped"])


class SubrecordKinds(unittest.TestCase):
    MASTERS = [SKY, EXTRA]

    def decode(self, rtype, tag, payload, **kw):
        return cp.decode_sub(rtype, tag, payload, self.MASTERS, "P.esp", **kw)

    def keys(self, parts):
        return [p.key for p in parts if isinstance(p, cp.F)]

    def test_vmad_object_formats_arrays_and_trailing_data(self):
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("NPC_", "VMAD", vmad(FID))))
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("NPC_", "VMAD", vmad(FID, 1))))
        for object_format in (1, 2):
            payload = vmad(FID, object_format)
            parts = self.decode("ARMO", "VMAD", payload)
            self.assertEqual(payload, cp.encode_parts(parts, lambda key: (1 << 24 | key[1]) if key[0] == "extra.esp" else key[1]))
        # every property type: string, int, float, bool and the arrays of each
        props = [(2, lenstr(b"text")), (3, struct.pack("<i", 7)), (4, struct.pack("<f", 1.5)), (5, b"\1"),
                 (11, struct.pack("<I", 2) + struct.pack("<HhI", 0, -1, FID) * 2),
                 (12, struct.pack("<I", 1) + lenstr(b"x")), (13, struct.pack("<I", 2) + bytes(8)),
                 (14, struct.pack("<I", 1) + bytes(4)), (15, struct.pack("<I", 3) + bytes(3)), (0, b"")]
        payload = struct.pack("<hhH", 5, 2, 1) + lenstr(b"S") + b"\0" + struct.pack("<H", len(props))
        for kind, value in props:
            payload += lenstr(b"p") + bytes([kind, 1]) + value
        self.assertEqual([("extra.esp", 0xA00)] * 2, self.keys(self.decode("CONT", "VMAD", payload)))
        for bad in (vmad(FID) + b"\0", vmad(FID)[:-1], struct.pack("<hhH", 5, 3, 0)):
            with self.assertRaises(cp.Skip):
                self.decode("NPC_", "VMAD", bad)

    def test_ctda_parameters_follow_the_function_table(self):
        self.assertEqual("rn", cp.CTDA_FUNCTIONS[1])  # GetDistance(object reference)
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("COBJ", "CTDA", ctda(FID))))
        self.assertEqual([], self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x02))))   # use aliases
        self.assertEqual([], self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x08))))   # use package data
        both = self.keys(self.decode("COBJ", "CTDA", ctda(FID, kind=0x04, comp=FID, run_on=2, ref=FID)))
        self.assertEqual([("extra.esp", 0xA00)] * 3, both)                                    # global, param, reference
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("COBJ", "CTDA", ctda(FID, size=28))))
        payload = ctda(FID, kind=0x04, comp=FID, run_on=2, ref=FID)
        self.assertEqual(payload, cp.encode_parts(self.decode("MGEF", "CTDA", payload), lambda k: 0x01000A00))
        with self.assertRaises(cp.Skip):
            self.decode("COBJ", "CTDA", ctda(FID, function=9999))
        with self.assertRaises(cp.Skip):
            self.decode("COBJ", "CTDA", ctda(FID)[:30])

    def test_ctda_vats_value_parameter_depends_on_parameter_one(self):
        function = next(i for i, c in cp.CTDA_FUNCTIONS.items() if "v" in c)
        base = bytearray(ctda(0, function=function))
        struct.pack_into("<I", base, 16, FID)
        struct.pack_into("<i", base, 12, 0)  # parameter 1 = 0: a weapon FormID
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("COBJ", "CTDA", bytes(base))))
        struct.pack_into("<i", base, 12, 5)  # target part: an actor value, no FormID
        self.assertEqual([], self.keys(self.decode("COBJ", "CTDA", bytes(base))))

    def test_alternate_textures_book_data_and_sized_structs(self):
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("WEAP", "MO3S", alttex(FID))))
        with self.assertRaises(cp.Skip):
            self.decode("WEAP", "MO3S", alttex(FID) + b"\0")
        flags = lambda value: bytes([value, 0, 0, 0]) + u32(FID) + bytes(8)
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("BOOK", "DATA", flags(4))))
        self.assertEqual([], self.keys(self.decode("BOOK", "DATA", flags(1))))  # teaches a skill: s32
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("WEAP", "CRDT", fp(24, (16,), FID))))
        self.assertEqual([("extra.esp", 0xA00)], self.keys(self.decode("WEAP", "CRDT", fp(16, (12,), FID))))
        with self.assertRaises(cp.Skip):
            self.decode("WEAP", "CRDT", bytes(20))

    def test_lstring_is_an_id_only_in_a_localized_plugin(self):
        self.assertEqual([b"Name\0"], self.decode("WEAP", "FULL", b"Name\0"))
        seen = []
        resolver = lambda rtype, tag, payload: seen.append((rtype, tag, payload)) or b"Text\0"
        self.assertEqual([b"Text\0"], self.decode("WEAP", "FULL", u32(5), strings=resolver))
        self.assertEqual([("WEAP", "FULL", u32(5))], seen)

    def test_every_new_type_has_an_order_that_covers_its_layout(self):
        for rtype in FORWARD:
            self.assertEqual([], [t for t in cp.LAYOUT[rtype] if t not in cp.ORDER[rtype]], rtype)


class Localized(_cp.Env, unittest.TestCase):
    def armo_localized(self, name, ids):
        subs = [_x.sub("FULL", u32(ids[0])), _x.sub("DESC", u32(ids[1]))]
        return _x.plugin_bytes([group_of("ARMO", [_cp.armo(0x800, name, [0x900], subs)])], masters=[SKY],
                               localized=True)

    def setup_world(self, winner_files, extra_tables=None):
        self.game_plugin(SKY, plugin([group_of("ARMO", [_cp.armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [_cp.armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", winner_files)

    def tables(self, full=((1, "Iron Name"),), desc=((2, "Long text"),)):
        return {"Strings/B_english.STRINGS": _x.strings_file(list(full)),
                "Strings/B_english.DLSTRINGS": _x.strings_file(list(desc), "dlstrings")}

    def test_localized_winner_is_written_with_resolved_inline_strings(self):
        self.setup_world({"B.esp": self.armo_localized("Winner", (1, 2)), **self.tables()})
        result, order, visible = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([], result["skipped"])
        path, _i, _d = self.written(result, order, visible)
        self.assertFalse(cp.scan_plugin(path, path.name)["flags"] & 0x80)  # the patch is not localized
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([_x.z("Iron Name")], self.raw(subs, "FULL"))
        self.assertEqual([_x.z("Long text")], self.raw(subs, "DESC"))  # DLSTRINGS, without the length prefix
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))

    def test_string_id_zero_is_the_empty_string(self):
        self.setup_world({"B.esp": self.armo_localized("Winner", (0, 2)), **self.tables()})
        result, order, visible = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        path, _i, _d = self.written(result, order, visible)
        self.assertEqual([b"\0"], self.raw(self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")], "FULL"))

    def test_missing_table_or_id_fails_the_record_with_a_reason(self):
        self.setup_world({"B.esp": self.armo_localized("Winner", (1, 2))})
        result, _o, _v = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual("LOCALIZED_STRINGS_NOT_FOUND", result["skipped"][0]["reason"])
        self.setup_world({"B.esp": self.armo_localized("Winner", (1, 2)), **self.tables(full=((7, "Other"),))})
        result, _o, _v = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual("LOCALIZED_STRING_MISSING ARMO.FULL", result["skipped"][0]["reason"])

    def test_localized_generator_base_is_read_through_its_string_tables(self):
        """The live case: NPC Appearances Merged.esp (localized) loads after the winner and is the base."""
        self.game_plugin(SKY, plugin([group_of("ARMO", [_cp.armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [_cp.armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [_cp.armo(0x800, "Winner", [0x900])])])})
        gen = _x.plugin_bytes([group_of("ARMO", [_cp.armo(0x800, "Gen", [0x900], [_x.sub("FULL", u32(3))])])],
                              masters=[SKY], localized=True)
        self.mod("ModG", {"Gen.esp": gen, "Strings/Gen_english.STRINGS": _x.strings_file([(3, "Generated Name")])})
        result, order, visible = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"],
                                              {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        self.assertEqual([], result["skipped"])
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([_x.z("Generated Name")], self.raw(subs, "FULL"))
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))

    def test_english_tables_are_preferred_and_other_languages_are_a_fallback(self):
        folder = self.mo2 / "mods" / "ModB"
        (folder / "Strings").mkdir(parents=True)
        plugin_path = folder / "B.esp"
        plugin_path.write_bytes(b"")
        (folder / "Strings" / "B_chinese.STRINGS").write_bytes(_x.strings_file([(1, "Chinese")]))
        self.assertEqual(b"Chinese", cp.StringTables(plugin_path).table("strings")[1])
        (folder / "Strings" / "B_english.STRINGS").write_bytes(_x.strings_file([(1, "English")]))
        self.assertEqual(b"English", cp.StringTables(plugin_path).table("strings")[1])
        with self.assertRaises(cp.Skip):
            cp.StringTables(plugin_path).table("ilstrings")

    def test_string_tables_are_part_of_the_fingerprint(self):
        self.setup_world({"B.esp": self.armo_localized("Winner", (1, 2)), **self.tables()})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        visible = conflicts.plugin_paths(self.mo2, self.game, ["ModB", "ModA"])
        order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], visible)
        before = cp.fingerprint(order, visible, "m", True)
        table = self.mo2 / "mods" / "ModB" / "Strings" / "B_english.STRINGS"
        table.write_bytes(_x.strings_file([(1, "Iron Nome")]))  # same size
        self.assertNotEqual(before, cp.fingerprint(order, visible, "m", True))


class LeveledRuleA(_cp.Env, unittest.TestCase):
    @staticmethod
    def lvl(form_id, entries, lvlf=1, llct=None, edid_text="L", chance=0):
        subs = [edid(edid_text), _x.sub("LVLD", bytes([chance])), _x.sub("LVLF", bytes([lvlf])),
                _x.sub("LLCT", bytes([len(entries) if llct is None else llct]))]
        subs += [_t11.lvlo(*e) for e in entries]
        return _x.record("LVLI", form_id, subs)

    def run_case(self, game, loser, winner):
        self.game_plugin(SKY, _x.plugin_bytes([group_of("LVLI", [game])], masters=()))
        self.mod("ModA", {"A.esp": _x.plugin_bytes([group_of("LVLI", [loser])], masters=[SKY])})
        self.mod("ModB", {"B.esp": _x.plugin_bytes([group_of("LVLI", [winner])], masters=[SKY])})
        result, order, visible = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        data, info = cp.build_plugin(result["parts"][0], order, visible, 1)
        path = self.base / info["name"]
        path.write_bytes(data)
        cp.validate_plugin(path, info, order, visible, cp.type_lookup(result["analysis"]["meta"]),
                           result["analysis"]["meta"])
        return result, lv.read_lists(path)["lists"][("skyrim.esm", 0x800)]

    def test_an_untagged_flag_change_is_written_and_nothing_is_dropped(self):
        """The live LVLI 101069: USSEP sets LVLF, the winner carries the old flags."""
        sky = [(1, 0x900, 1)]
        result, record = self.run_case(self.lvl(0x800, sky, lvlf=0), self.lvl(0x800, sky, lvlf=3),
                                       self.lvl(0x800, sky, lvlf=0, edid_text="Winner"))
        self.assertEqual(b"\3", next(p for t, p in record["subs"] if t == b"LVLF"))
        self.assertEqual(b"Winner\0", next(p for t, p in record["subs"] if t == b"EDID"))
        report = RP.build_report(result)["classification"]
        self.assertEqual((0, 0, True), (report["dropped_by_build"], report["unclassified"], report["ok"]))
        self.assertEqual(1, result["leveled"]["records"])

    def test_untagged_entries_replace_the_winners_old_list(self):
        sky = [(1, 0x900, 1), (5, 0x901, 1)]
        loser = [(3, 0x900, 1), (5, 0x901, 1)]  # the loser re-levels one entry
        result, record = self.run_case(self.lvl(0x800, sky), self.lvl(0x800, loser), self.lvl(0x800, sky))
        self.assertEqual([3, 5], [e[1] for e in record["entries"]])
        self.assertEqual(2, len(record["entries"]))
        self.assertEqual(1, result["leveled"]["tag_driven_records"])

    def test_a_forward_that_only_holds_the_count_writes_the_winners_record(self):
        """The live LVLN 039D71: the only forwarded group is the derived LLCT."""
        sky = [(1, 0x900, 1), (5, 0x901, 1)]
        result, record = self.run_case(self.lvl(0x800, sky), self.lvl(0x800, sky, llct=9), self.lvl(0x800, sky))
        self.assertEqual(sky, [(e[1], e[0][1], e[2]) for e in record["entries"]])
        report = RP.build_report(result)["classification"]
        self.assertEqual(0, report["dropped_by_build"])
        self.assertEqual(0, result["leveled"]["tag_driven_records"])

    def test_a_flag_group_the_loser_removed_is_removed(self):
        sky = [(1, 0x900, 1)]
        loser = _x.record("LVLI", 0x800, [edid("L"), _x.sub("LVLD", bytes(1)), _x.sub("LLCT", bytes([1])),
                                          _t11.lvlo(1, 0x900, 1)])
        result, record = self.run_case(self.lvl(0x800, sky), loser, self.lvl(0x800, sky))
        self.assertNotIn(b"LVLF", [t for t, _p in record["subs"]])

    def test_an_unsupported_forwarded_group_fails_closed(self):
        with self.assertRaises(cp.Skip):
            cp._lvl_apply_forward_a({"entries": []}, {"subs": []},
                                    [{"sub": "COCT", "loser": "a", "reason": "SINGLE_LOSER"}, {"sub": "XYZ",
                                     "loser": "a", "reason": "SINGLE_LOSER"}], lambda pk: {}, {"a": 0}, None, [])


class Versioning(unittest.TestCase):
    def test_version_and_digest_cover_the_new_tables(self):
        self.assertGreaterEqual(cp.VERSION, 2)
        first = cp.rules_digest()
        cp.CTDA_FUNCTIONS[1] = "nn"
        try:
            self.assertNotEqual(first, cp.rules_digest())
        finally:
            cp.CTDA_FUNCTIONS[1] = "rn"
        self.assertEqual(first, cp.rules_digest())
        old = cp.LAYOUT["WEAP"]["CRDT"]
        cp.LAYOUT["WEAP"]["CRDT"] = ("raw", None)
        try:
            self.assertNotEqual(first, cp.rules_digest())
        finally:
            cp.LAYOUT["WEAP"]["CRDT"] = old


if __name__ == "__main__":
    unittest.main()
