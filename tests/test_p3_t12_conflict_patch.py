"""P3-T12b-2/3/4 (T12g): the generated "ModOps - Conflict Patch.esp", offline fixtures.

Every rule and every subrecord layout is exercised with synthetic plugins: each test writes real
plugin bytes, runs the production analysis and writer, re-parses the written plugin and checks it.
"""
import collections
import json
import struct
import unittest
from pathlib import Path

from fixture import FakeMO2, modops  # noqa: F401  (puts tools/ on sys.path)
import modops_bashtags as bt
import modops_conflict_patch as cp
import modops_conflicts as conflicts
import modops_leveled as lv
import test_p3_t11_leveled_lists as _t11
import test_smoke_translate as _x

SKY = "Skyrim.esm"
EXTRA = "Extra.esp"


def u32(*values):
    return struct.pack("<%dI" % len(values), *values)


def edid(text):
    return _x.sub("EDID", _x.z(text))


def armo(form_id, name, keywords=(), extra=()):
    subs = [edid(name), _x.sub("OBND", bytes(12))]
    if keywords:
        subs += [_x.sub("KSIZ", u32(len(keywords))), _x.sub("KWDA", u32(*keywords))]
    subs += list(extra)
    return _x.record("ARMO", form_id, subs)


def npc(form_id, name, items=(), spells=(), packages=(), factions=(), coed=None, template=None, acbs=None):
    """items: [(FormID, count)]; coed: (owner, global) attached to the last item."""
    subs = [edid(name), _x.sub("ACBS", acbs if acbs is not None else bytes(24))]
    if template:
        subs.append(_x.sub("TPLT", u32(template)))
    subs += [_x.sub("SNAM", struct.pack("<IB3x", fid, rank)) for fid, rank in factions]
    if spells:
        subs.append(_x.sub("SPCT", u32(len(spells))))
        subs += [_x.sub("SPLO", u32(s)) for s in spells]
    subs += [_x.sub("PKID", u32(p)) for p in packages]
    if items:
        subs.append(_x.sub("COCT", u32(len(items))))
        for at, (fid, count) in enumerate(items):
            subs.append(_x.sub("CNTO", u32(fid, count)))
            if coed and at == len(items) - 1:
                subs.append(_x.sub("COED", u32(coed[0], coed[1], 0)))
    return _x.record("NPC_", form_id, subs)


def otft(form_id, name, items):
    return _x.record("OTFT", form_id, [edid(name), _x.sub("INAM", u32(*items))])


def cell(form_id, name, interior=True, **fields):
    subs = [edid(name), _x.sub("DATA", bytes([1 if interior else 0, 0]))]
    for tag, payload in fields.items():
        subs.append(_x.sub(tag, payload))
    return _x.record("CELL", form_id, subs)


def cell_group(records):
    """Interior cells as a game plugin writes them: block group (2), sub-block group (3), records."""
    blocks = {}
    for form_id, data in records:
        obj = form_id & 0xffffff
        blocks.setdefault(obj % 10, {}).setdefault((obj // 10) % 10, []).append(data)
    inner = b""
    for block, subs in sorted(blocks.items()):
        inner += _x.group(struct.pack("<I", block), b"".join(
            _x.group(struct.pack("<I", sub), b"".join(data), 3) for sub, data in sorted(subs.items())), 2)
    return _x.group("CELL", inner)


def group_of(kind, records):
    return _x.group(kind, b"".join(records))


def plugin(groups, masters=(SKY,)):
    return _x.plugin_bytes(groups, masters=masters)


class Env(_t11.Env):
    def setUp(self):
        super().setUp()
        self.tags = {}

    def execute(self, mods_high_first, plugins, tags=None, generated=()):
        self.profile(mods_high_first, plugins)
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, *plugins], visible)
        wanted = {k.casefold(): frozenset(v) for k, v in (tags or {}).items()}
        result = cp.run(order, visible, {g.casefold() for g in generated},
                        lambda key: wanted.get(key, frozenset()))
        return result, order, visible

    def written(self, result, order, visible, number=0):
        data, info = cp.build_plugin(result["parts"][number], order, visible, number + 1)
        path = self.base / info["name"]
        path.write_bytes(data)
        cp.validate_plugin(path, info, order, visible, cp.type_lookup(result["analysis"]["meta"]),
                           result["analysis"]["meta"])
        return path, info, data

    def read_back(self, path):
        """{(origin, object id, type): [(tag, parts)]} of the written plugin, FormIDs as keys."""
        found = cp.scan_plugin(path, path.name)
        meta = {"p": {"name": path.name, "path": str(path), "masters": found["masters"], "recs": found["recs"]}}
        owner = cp.type_lookup({k: v for k, v in (("skyrim.esm", {"path": str(self.game / "Data" / SKY)}),)})
        out = {}
        with cp.Reader(meta) as reader:
            for rk in found["recs"]:
                rec = reader.record("p", rk)
                out[rk] = [(t.decode(), cp.decode_sub(rk[2].decode(), t.decode(), p, rec["masters"], path.name, owner))
                           for t, p in rec["subs"]]
        return out

    @staticmethod
    def keys(subs, tag):
        return [p.key for t, parts in subs if t == tag for p in parts if isinstance(p, cp.F)]

    @staticmethod
    def raw(subs, tag):
        return [b"".join(p if isinstance(p, bytes) else b"?" for p in parts) for t, parts in subs if t == tag]

    def three(self, game, a, b, tags, a_masters=(SKY,), b_masters=(SKY,), extra=False):
        """Skyrim.esm `game`, A.esp `a`, B.esp `b` (groups lists); B is the winner. `extra` adds an
        empty Extra.esp that A may master."""
        self.game_plugin(SKY, plugin(game, masters=()))
        self.mod("ModA", {"A.esp": plugin(a, a_masters)})
        self.mod("ModB", {"B.esp": plugin(b, b_masters)})
        if extra:
            self.mod("ModX", {EXTRA: plugin([], (SKY,))})
            return self.execute(["ModB", "ModA", "ModX"], [EXTRA, "A.esp", "B.esp"], tags)
        return self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], tags)

    def sky_key(self, obj):
        return ("skyrim.esm", obj)


class Forwarding(Env, unittest.TestCase):
    def test_tagged_keywords_add_the_loser_items_and_regenerate_ksiz(self):
        result, order, visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Winner", [0x900])])], {"a.esp": {"Keywords"}})
        self.assertEqual({"FORWARD_TAGGED": 1}, result["analysis"]["classes"])
        path, info, _ = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))
        self.assertEqual([u32(2)], self.raw(subs, "KSIZ"))
        self.assertEqual([_x.z("Winner")], self.raw(subs, "EDID"))  # the winner is the base of the override
        self.assertEqual([SKY], info["masters"])

    def test_rule_a_forwards_the_old_value_the_winner_carried(self):
        result, order, visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])], {})
        self.assertEqual({"FORWARD_A": 1}, result["analysis"]["classes"])
        self.assertEqual("SINGLE_LOSER", [r for r in result["analysis"]["row_reasons"] if "FORWARD_A" in r][0].split("|")[1])
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))

    def test_analysis_records_agree_with_classes_and_the_run_labels(self):
        """P3-T12e: analyse()['records'] is one entry per conflict record, its classes equal `classes`,
        and the labels match the labels of the written records and the build skips."""
        import modops_conflict_report as RP
        result, _order, _visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])], {})
        analysis = result["analysis"]
        records = analysis["records"]
        self.assertEqual(len(records), analysis["conflict_records"] - len(analysis["errors"]))
        self.assertEqual(analysis["classes"], dict(collections.Counter(r["class"] for r in records)))
        label = "ARMO skyrim.esm:000800"
        self.assertEqual([label], [r["label"] for r in records])
        self.assertEqual(len(analysis["plans"][0]["forwards"]), records[0]["forwards"])
        self.assertEqual(label, RP.label_of("ARMO", "skyrim.esm", 0x800))
        self.assertTrue(RP.written_labels(result["parts"]) <= {r["label"] for r in records})
        self.assertIn(label, RP.written_labels(result["parts"]))
        self.assertTrue(result["no_change"] == [] or all(l in {r["label"] for r in records}
                                                        for l in result["no_change"]))

    def test_pure_addition_is_added_to_the_winners_set(self):
        result, order, visible = self.three(
            [group_of("NPC_", [npc(0x810, "N", spells=[0x900])])],
            [group_of("NPC_", [npc(0x810, "N", spells=[0x900, 0x901])])],
            [group_of("NPC_", [npc(0x810, "N", spells=[0x900, 0x902])])], {})
        self.assertIn("FORWARD_A|B_PURE_ADDITION", result["analysis"]["row_reasons"])
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x810, b"NPC_")]
        self.assertEqual([self.sky_key(k) for k in (0x900, 0x902, 0x901)], self.keys(subs, "SPLO"))
        self.assertEqual([u32(3)], self.raw(subs, "SPCT"))

    def test_both_changed_untagged_is_never_forwarded(self):
        result, _o, _v = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x902])])], {})
        self.assertEqual([], result["items"])
        self.assertEqual({"NEEDS_PATCH": 1}, result["analysis"]["classes"])

    def test_winner_that_masters_the_loser_gets_zero_forwards(self):
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])], (SKY, "A.esp"))})
        result, _o, _v = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([], result["analysis"]["plans"])
        self.assertEqual([], result["items"])
        self.assertEqual({"RESOLVED": 1}, result["analysis"]["classes"])

    def test_winner_masters_loser_row_is_kept_when_another_loser_forwards(self):
        # C wins over A and B; C masters A (so A can never forward) but not B (tagged, forwards).
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x902])])])})
        self.mod("ModC", {"C.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])], (SKY, "A.esp"))})
        result, order, visible = self.execute(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"],
                                              {"a.esp": {"Keywords"}, "b.esp": {"Keywords"}})
        self.assertIn("KEPT|WINNER_MASTERS_LOSER", result["analysis"]["row_reasons"])
        forwarded = {f["loser"] for p in result["analysis"]["plans"] for f in p["forwards"]}
        self.assertEqual({"b.esp"}, forwarded)
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x902)], self.keys(subs, "KWDA"))

    def test_names_without_a_tag_are_never_forwarded(self):
        full = lambda text: [_x.sub("FULL", _x.z(text))]
        result, _o, _v = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [], full("Old"))])],
            [group_of("ARMO", [armo(0x800, "Base", [], full("New"))])],
            [group_of("ARMO", [armo(0x800, "Base", [], full("Old"))])], {})
        self.assertEqual([], result["items"])
        self.assertIn("KEPT|NAMES_TEXT_WITHOUT_TAG", result["analysis"]["row_reasons"])

    def test_placed_references_are_never_patched(self):
        refr = lambda text: _x.record("REFR", 0x00000900, [edid(text)])
        result, _o, _v = self.three(
            [group_of("REFR", [_x.record("REFR", 0x900, [edid("Base")])])],
            [group_of("REFR", [refr("A")])], [group_of("REFR", [refr("B")])], {"a.esp": {"Keywords"}})
        self.assertEqual(0, result["analysis"]["conflict_records"])
        self.assertEqual([], result["items"])

    def test_unknown_layout_fails_closed_and_is_reported(self):
        zzzz = [_x.sub("ZZZZ", b"\1\2\3\4")]
        result, _o, _v = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Winner", [0x900], zzzz)])], {"a.esp": {"Keywords"}})
        self.assertEqual([], result["items"])
        self.assertEqual("UNKNOWN_LAYOUT ARMO.ZZZZ", result["skipped"][0]["reason"])
        self.assertEqual(1, result["skip_reasons"]["UNKNOWN_LAYOUT ARMO.ZZZZ"])

    def test_generated_plugin_after_the_winner_is_the_base_of_the_override(self):
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])])})
        self.mod("ModG", {"Gen.esp": plugin([group_of("ARMO", [armo(0x800, "Gen", [0x900])])])})
        result, order, visible = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"],
                                              {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([_x.z("Gen")], self.raw(subs, "EDID"))  # the generator's record, not the winner's
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))
        self.assertEqual("gen.esp", result["items"][0][1]["source"])

    def test_modops_fill_after_winner_does_not_suppress_conflict_patch(self):
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])])})
        self.mod("Fill", {"ModOps - CHT Fill - ModOps - Conflict Patch.esp": plugin(
            [group_of("ARMO", [armo(0x800, "Winner", [0x900])])], (SKY, "A.esp", "B.esp"))})
        plain, _, _ = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        with_fill, order, visible = self.execute(
            ["Fill", "ModB", "ModA"], ["A.esp", "B.esp", "ModOps - CHT Fill - ModOps - Conflict Patch.esp"],
            {"a.esp": {"Keywords"}}, generated=["ModOps - CHT Fill - ModOps - Conflict Patch.esp"])
        self.assertEqual(plain["analysis"]["classes"], with_fill["analysis"]["classes"])
        path, _, _ = self.written(with_fill, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([self.sky_key(0x900), self.sky_key(0x901)], self.keys(subs, "KWDA"))

    def test_a_group_the_generator_changed_is_never_forwarded(self):
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])])})
        self.mod("ModG", {"Gen.esp": plugin([group_of("ARMO", [armo(0x800, "Gen", [0x900, 0x905])])])})
        result, _o, _v = self.execute(["ModG", "ModB", "ModA"], ["A.esp", "B.esp", "Gen.esp"],
                                      {"a.esp": {"Keywords"}}, generated=["Gen.esp"])
        self.assertEqual([], result["items"])
        self.assertEqual("GENERATOR_CHANGED_GROUP", result["group_notes"][0]["reason"])

    def test_generated_plugin_hash_is_part_of_the_fingerprint(self):
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModG", {"NPC Appearances Merged.esp": plugin([group_of("ARMO", [armo(0x800, "Gen1", [0x900])])])})
        self.profile(["ModG"], ["NPC Appearances Merged.esp"])
        visible = conflicts.plugin_paths(self.mo2, self.game, ["ModG"])
        order = conflicts.effective_load_order([SKY, "NPC Appearances Merged.esp"], visible)
        before = cp.fingerprint(order, visible, "m", True)
        path = visible["npc appearances merged.esp"]["path"]
        path.write_bytes(path.read_bytes().replace(b"Gen1", b"Gen2"))
        self.assertNotEqual(before, cp.fingerprint(order, visible, "m", True))

    def test_armature_formid_of_a_cross_master_winner_is_remapped(self):
        """ARMO MODL is an ARMA FormID: the winner's own master order differs from the patch's."""
        arma = lambda fid: _x.sub("MODL", u32(fid))
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900], [arma(0x901)])])], masters=()))
        self.mod("ModO", {"Other.esp": plugin([], (SKY,))})
        self.mod("ModX", {EXTRA: plugin([], (SKY,))})
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x902], [arma(0x901)])])])})
        # the winner masters Other.esp (index 1) and Extra.esp (index 2); its armature is Extra's 0xA00
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900], [arma(0x02000A00)])])],
                                         (SKY, "Other.esp", EXTRA))})
        result, order, visible = self.execute(["ModB", "ModA", "ModX", "ModO"],
                                              ["Other.esp", EXTRA, "A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        path, info, data = self.written(result, order, visible)
        self.assertEqual([SKY, EXTRA], info["masters"])  # Other.esp is not referenced, so not a master
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([("extra.esp", 0xA00)], self.keys(subs, "MODL"))
        # in the file the armature is index 1 (Extra.esp), not the winner's index 2
        self.assertIn(struct.pack("<4sH", b"MODL", 4) + struct.pack("<I", 0x01000A00), data)

    def test_world_large_reference_entries_are_remapped(self):
        """WRLD RNAM (SSE large references): Y, X, u32 count, then FormID/Y/X entries."""
        payload = struct.pack("<hhI", 3, -4, 2) + struct.pack("<Ihh", 0x01000A01, 1, 2) + struct.pack("<Ihh", 0x900, 3, 4)
        parts = cp.decode_sub("WRLD", "RNAM", payload, [SKY, EXTRA], "W.esp")
        self.assertEqual([("extra.esp", 0xA01), ("skyrim.esm", 0x900)], [p.key for p in parts if isinstance(p, cp.F)])
        self.assertEqual(payload, cp.encode_parts(parts, lambda k: ({"skyrim.esm": 0, "extra.esp": 1}[k[0]] << 24) | k[1]))
        with self.assertRaises(cp.Skip):
            cp.decode_sub("WRLD", "RNAM", struct.pack("<hhI", 3, -4, 5) + bytes(8), [SKY], "W.esp")

    def test_rules_digest_covers_the_code_constants(self):
        first = cp.rules_digest()
        old = cp.NORMALIZE_ARRAYS
        cp.NORMALIZE_ARRAYS = not old
        try:
            self.assertNotEqual(first, cp.rules_digest())
        finally:
            cp.NORMALIZE_ARRAYS = old
        self.assertEqual(first, cp.rules_digest())

    def test_validate_compares_resolved_formids_with_the_source(self):
        result, order, visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Winner", [0x900])])], {"a.esp": {"Keywords"}})
        path, info, data = self.written(result, order, visible)
        path.write_bytes(data.replace(_x.z("Winner"), _x.z("Wonner")))
        with self.assertRaises(ValueError):
            cp.validate_plugin(path, info, order, visible, cp.type_lookup(result["analysis"]["meta"]),
                               result["analysis"]["meta"])

    def test_order_only_array_difference_is_no_conflict(self):
        result, _o, _v = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x901, 0x900])])],
            [group_of("ARMO", [armo(0x800, "Winner", [0x900, 0x901])])], {"a.esp": {"Keywords"}})
        self.assertEqual([], result["analysis"]["plans"])
        self.assertEqual([], result["items"])

    def test_a_record_equal_to_the_winner_is_never_written(self):
        # tagged forward whose result has the winner's keyword set in another order
        result, _o, _v = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Winner", [0x901, 0x900])])], {"a.esp": {"Keywords"}})
        self.assertEqual([], result["items"])

    def test_tagged_keywords_merge_per_item(self):
        result, order, visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x902])])],   # A removes 0x901, adds 0x902
            [group_of("ARMO", [armo(0x800, "Winner", [0x900, 0x901, 0x903])])],  # the winner added 0x903
            {"a.esp": {"Keywords"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x800, b"ARMO")]
        self.assertEqual([self.sky_key(k) for k in (0x900, 0x903, 0x902)], self.keys(subs, "KWDA"))
        self.assertEqual([u32(3)], self.raw(subs, "KSIZ"))

    def test_localized_winner_fails_closed(self):
        full = _x.sub("FULL", u32(0x1234))
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": _x.plugin_bytes([group_of("ARMO", [armo(0x800, "Winner", [0x900], [full])])],
                                                  masters=[SKY], localized=True)})
        result, _o, _v = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Keywords"}})
        self.assertEqual([], result["items"])
        self.assertEqual("LOCALIZED_STRINGS_NOT_FOUND", result["skipped"][0]["reason"])  # T12h: no table next to B.esp


class Lists(Env, unittest.TestCase):
    def test_inventory_merge_adds_and_removes_per_entry(self):
        result, order, visible = self.three(
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x902, 4)])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x901, 1), (0x903, 2)])])],
            {"a.esp": {"Invent.Add", "Invent.Remove"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x810, b"NPC_")]
        self.assertEqual([self.sky_key(k) for k in (0x900, 0x903, 0x902)], self.keys(subs, "CNTO"))
        self.assertEqual([u32(3)], self.raw(subs, "COCT"))
        counts = [struct.unpack("<I", parts[1])[0] for t, parts in subs if t == "CNTO"]
        self.assertEqual([1, 2, 4], counts)

    def test_invent_add_alone_does_not_remove(self):
        result, order, visible = self.three(
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x902, 4)])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x901, 1)])])], {"a.esp": {"Invent.Add"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x810, b"NPC_")]
        self.assertEqual([self.sky_key(k) for k in (0x900, 0x901, 0x902)], self.keys(subs, "CNTO"))

    def test_coed_with_an_npc_owner_is_remapped(self):
        game = [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1)]), npc(0x820, "Owner")])]
        result, order, visible = self.three(
            game,
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x903, 1)], coed=(0x820, 0))])],
            {"a.esp": {"Invent.Add"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x810, b"NPC_")]
        coed = [parts for t, parts in subs if t == "COED"]
        self.assertEqual(1, len(coed))
        self.assertEqual(self.sky_key(0x820), coed[0][0].key)
        self.assertIsNone(coed[0][1].key)

    def test_coed_with_a_non_npc_owner_fails_closed(self):
        game = [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1)])]),
                group_of("FACT", [_x.record("FACT", 0x821, [edid("F")])])]
        result, _o, _v = self.three(
            game,
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1), (0x903, 1)], coed=(0x821, 3))])],
            {"a.esp": {"Invent.Add"}})
        self.assertEqual([], result["items"])
        self.assertEqual("COED_OWNER_NOT_NPC", result["skipped"][0]["reason"])

    def test_spells_packages_and_factions_merge_per_entry(self):
        base = npc(0x810, "N", spells=[0x900], packages=[0x910], factions=[(0x920, 0)])
        a = npc(0x810, "N", spells=[0x900, 0x901], packages=[0x910, 0x911], factions=[(0x920, 0), (0x921, 2)])
        b = npc(0x810, "N", spells=[0x900, 0x902], packages=[0x910, 0x912], factions=[(0x920, 0), (0x922, 1)])
        result, order, visible = self.three(
            [group_of("NPC_", [base])], [group_of("NPC_", [a])], [group_of("NPC_", [b])],
            {"a.esp": {"Actors.Spells", "Actors.AIPackages", "Actors.Factions.Add"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x810, b"NPC_")]
        self.assertEqual([self.sky_key(k) for k in (0x900, 0x902, 0x901)], self.keys(subs, "SPLO"))
        self.assertEqual([u32(3)], self.raw(subs, "SPCT"))
        # packages are ordered: the added package goes after its predecessor in the loser's list
        self.assertEqual([self.sky_key(k) for k in (0x910, 0x911, 0x912)], self.keys(subs, "PKID"))
        factions = [(p[0].key, p[1]) for t, p in subs if t == "SNAM"]
        self.assertEqual([self.sky_key(0x920), self.sky_key(0x922), self.sky_key(0x921)], [f[0] for f in factions])
        self.assertEqual(2, struct.unpack("<B3x", factions[2][1])[0])

    def test_templated_npc_trait_is_never_forwarded(self):
        acbs = bytearray(24)
        struct.pack_into("<H", acbs, 18, 1 << 8)  # use the template's inventory
        a = npc(0x810, "N", items=[(0x900, 1), (0x902, 1)])
        result, _o, _v = self.three(
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1)])])], [group_of("NPC_", [a])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x900, 1)], template=0x830, acbs=bytes(acbs))])],
            {"a.esp": {"Invent.Add"}})
        self.assertEqual([], result["items"])
        self.assertEqual("TEMPLATED_NPC_TRAIT", result["group_notes"][0]["reason"])

    def test_outfit_items_merge(self):
        result, order, visible = self.three(
            [group_of("OTFT", [otft(0x840, "O", [0x900])])],
            [group_of("OTFT", [otft(0x840, "O", [0x900, 0x901])])],
            [group_of("OTFT", [otft(0x840, "O", [0x900, 0x902])])], {"a.esp": {"Outfits.Add"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x840, b"OTFT")]
        self.assertEqual([self.sky_key(k) for k in (0x900, 0x902, 0x901)], self.keys(subs, "INAM"))

    def test_delev_removes_and_relev_relevels_leveled_entries(self):
        sky = [(1, 0x900, 1), (1, 0x901, 1)]
        self.game_plugin(_t11.SKY, _t11.plugin([_t11.lvli(0x800, sky)]))
        self.mod("ModA", {"A.esp": _t11.plugin([_t11.lvli(0x800, [(1, 0x900, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": _t11.plugin([_t11.lvli(0x800, sky + [(2, 0x902, 1)])], [SKY])})
        result, order, visible = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Delev"}})
        row = result["items"][0][1]
        self.assertEqual({0x900, 0x902}, {e[0][1] for e in row["entries"]})
        path, _i, _d = self.written(result, order, visible)
        parsed = lv.read_lists(path)["lists"][("skyrim.esm", 0x800)]
        self.assertEqual({0x900, 0x902}, {e[0][1] for e in parsed["entries"]})
        # Relev: A re-levels 0x900 from 1 to 3; T11 alone ignores a re-level, the tag applies it.
        self.mod("ModA", {"A.esp": _t11.plugin([_t11.lvli(0x800, [(3, 0x900, 1), (1, 0x901, 1)])], [SKY])})
        none, _o, _v = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        self.assertEqual([], none["items"])
        result, _o, _v = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {"a.esp": {"Relev"}})
        entries = {e[0][1]: e[1] for e in result["items"][0][1]["entries"]}
        self.assertEqual(3, entries[0x900])
        self.assertEqual([2, 3], sorted(v for k, v in entries.items() if k in (0x902, 0x900)))

    def test_untagged_leveled_rule_keeps_t11_numbers(self):
        sky = [(1, 0x900, 1)]
        self.game_plugin(_t11.SKY, _t11.plugin([_t11.lvli(0x800, sky)]))
        self.mod("ModA", {"A.esp": _t11.plugin([_t11.lvli(0x800, sky + [(2, 0x901, 1)])], [SKY])})
        self.mod("ModB", {"B.esp": _t11.plugin([_t11.lvli(0x800, sky + [(3, 0x902, 1)])], [SKY])})
        result, order, visible = self.execute(["ModB", "ModA"], ["A.esp", "B.esp"], {})
        self.assertEqual({"t11_records": 1, "t11_entries": 1, "records": 1, "tag_driven_records": 0, "entries": 3},
                         result["leveled"])
        self.assertEqual("LVLI", result["items"][0][1]["type"])
        self.written(result, order, visible)


class Cells(Env, unittest.TestCase):
    FIELDS = ("XCLL", "LTMP", "XCIM", "XCCM", "XLCN", "XCAS", "XEZN", "XCMO", "XILL", "XCLR")
    TAGS = {"C.Light", "C.ImageSpace", "C.Climate", "C.Location", "C.Acoustic", "C.Encounter", "C.Music",
            "C.LockList", "C.Regions"}

    def base_fields(self):
        return dict(XCLL=bytes(92), LTMP=u32(0x900), XCIM=u32(0x901), XCCM=u32(0x902), XLCN=u32(0x903),
                    XCAS=u32(0x904), XEZN=u32(0x905), XCMO=u32(0x906), XILL=u32(0x907), XCLR=u32(0x908))

    def test_every_cell_layout_is_forwarded_and_the_block_groups_are_written(self):
        base = self.base_fields()
        changed = dict(XCLL=bytes([7]) * 40, LTMP=u32(0x01000A00), XCIM=u32(0x911), XCCM=u32(0x912),
                       XLCN=u32(0x913), XCAS=u32(0x914), XEZN=u32(0x915), XCMO=u32(0x916), XILL=u32(0x917),
                       XCLR=u32(0x918, 0x919))
        cid = 0x812
        result, order, visible = self.three(
            [cell_group([(cid, cell(cid, "C", **base))])],
            [cell_group([(cid, cell(cid, "C", **changed))])],
            [cell_group([(cid, cell(cid, "Winner", **base))])], {"a.esp": self.TAGS},
            a_masters=(SKY, EXTRA), extra=True)
        self.assertEqual(1, len(result["items"]))
        path, info, data = self.written(result, order, visible)
        self.assertEqual([SKY, EXTRA], info["masters"])
        subs = self.read_back(path)[("skyrim.esm", cid, b"CELL")]
        self.assertEqual([bytes([7]) * 40], self.raw(subs, "XCLL"))  # an older, shorter XCLL at its own size
        self.assertEqual([("extra.esp", 0xA00)], self.keys(subs, "LTMP"))
        for tag, value in (("XCIM", 0x911), ("XCCM", 0x912), ("XLCN", 0x913), ("XCAS", 0x914),
                           ("XEZN", 0x915), ("XCMO", 0x916), ("XILL", 0x917)):
            self.assertEqual([self.sky_key(value)], self.keys(subs, tag), tag)
        self.assertEqual([self.sky_key(0x918), self.sky_key(0x919)], self.keys(subs, "XCLR"))
        self.assertEqual([_x.z("Winner")], self.raw(subs, "EDID"))
        # interior block and sub-block groups from the FormID's decimal digits: 2066 -> block 6, sub-block 6
        top = data[data.index(b"GRUP"):]
        self.assertEqual(b"CELL", top[8:12])
        block = top[24:]
        self.assertEqual((2, 6), (struct.unpack_from("<I", block, 12)[0], struct.unpack_from("<I", block, 8)[0]))
        sub_block = block[24:]
        self.assertEqual((3, 6), (struct.unpack_from("<I", sub_block, 12)[0], struct.unpack_from("<I", sub_block, 8)[0]))

    def test_cell_without_a_world_is_reported(self):
        base = self.base_fields()
        cid = 0x812
        result, _o, _v = self.three(
            [cell_group([(cid, cell(cid, "C", False, **base))])],
            [cell_group([(cid, cell(cid, "C", False, **dict(base, XCIM=u32(0x911))))])],
            [cell_group([(cid, cell(cid, "W", False, **base))])], {"a.esp": self.TAGS})
        self.assertEqual([], result["items"])
        self.assertEqual("EXTERIOR_CELL_WORLD_UNKNOWN", result["skipped"][0]["reason"])

    def world_plugin(self, cells):
        """WRLD group: the world record, then its children group with exterior blocks and sub-blocks."""
        wrld = _x.record("WRLD", 0x3C, [edid("Tamriel"), _x.sub("DATA", b"\0")])
        blocks = {}
        for (x, y), data in cells:
            blocks.setdefault((y // 32, x // 32), {}).setdefault((y // 8, x // 8), []).append(data)
        inner = b""
        for (by, bx), subs in blocks.items():
            inner += _x.group(struct.pack("<hh", by, bx), b"".join(
                _x.group(struct.pack("<hh", sy, sx), b"".join(d), 5) for (sy, sx), d in subs.items()), 4)
        return [_x.group("WRLD", wrld + _x.group(struct.pack("<I", 0x3C), inner, 1))]

    def exterior(self, grid, **fields):
        base = self.base_fields()
        cid = 0x812
        xclc = _x.sub("XCLC", struct.pack("<iiI", grid[0], grid[1], 0))
        make = lambda name, flds: (grid, _x.record("CELL", cid, [
            edid(name), _x.sub("DATA", bytes([0, 0])), xclc, *[_x.sub(k, v) for k, v in flds.items()]]))
        return (self.world_plugin([make("C", base)]), self.world_plugin([make("C", dict(base, **fields))]),
                self.world_plugin([make("W", base)]))

    def test_exterior_cell_is_written_in_its_world_with_the_block_hierarchy(self):
        game, a, b = self.exterior((-5, 39), XCIM=u32(0x911))
        result, order, visible = self.three(game, a, b, {"a.esp": {"C.ImageSpace"}})
        self.assertEqual(1, len(result["items"]))
        path, info, data = self.written(result, order, visible)
        self.assertEqual(2, info["records"])  # the cell and its WRLD record
        got = self.read_back(path)
        self.assertEqual([self.sky_key(0x911)], self.keys(got[("skyrim.esm", 0x812, b"CELL")], "XCIM"))
        self.assertIn(("skyrim.esm", 0x3C, b"WRLD"), got)
        from modops_conflicts import read_tes4
        with open(path, "rb") as f:
            tes4 = read_tes4(f, path.stat().st_size)
            seen = {kind: chain for kind, _fid, _raw, chain in
                    cp._walk_plugin(f, tes4["start"], path.stat().st_size, tes4["masters"], path.name, None)}
        self.assertEqual([(0, b"WRLD"), (1, struct.pack("<I", 0x3C)), (4, struct.pack("<hh", 1, -1)),
                          (5, struct.pack("<hh", 4, -1))], seen[b"CELL"])
        # the world record is a whole copy of the last holder (B here) and was not forwarded
        self.assertEqual("b.esp", info["sources"][("skyrim.esm", 0x3C, b"WRLD")]["plugin"])

    def test_exterior_labels_use_floor_division_for_negative_grids(self):
        self.assertEqual((struct.pack("<hh", 0, 0), struct.pack("<hh", 0, 0)), cp.exterior_labels((7, 7)))
        self.assertEqual((struct.pack("<hh", 1, 0), struct.pack("<hh", 4, 0)), cp.exterior_labels((7, 39)))
        self.assertEqual((struct.pack("<hh", -1, -1), struct.pack("<hh", -1, -1)), cp.exterior_labels((-1, -1)))

    def test_absent_subrecord_is_inserted_at_its_xedit_position(self):
        base = self.base_fields()
        have = {k: v for k, v in base.items() if k in ("XCLL", "XCIM")}
        cid = 0x812
        result, order, visible = self.three(
            [cell_group([(cid, cell(cid, "C", **have))])],
            [cell_group([(cid, cell(cid, "C", **dict(have, XCCM=u32(0x912))))])],
            [cell_group([(cid, cell(cid, "W", **have))])], {"a.esp": {"C.Climate"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", cid, b"CELL")]
        self.assertEqual(["EDID", "DATA", "XCLL", "XCCM", "XCIM"], [t for t, _p in subs])

    def test_absent_family_is_inserted_at_its_xedit_position(self):
        result, order, visible = self.three(
            [group_of("NPC_", [npc(0x810, "N")])], [group_of("NPC_", [npc(0x810, "N", spells=[0x900])])],
            [group_of("NPC_", [npc(0x810, "N", items=[(0x910, 1)])])], {"a.esp": {"Actors.Spells"}})
        path, _i, _d = self.written(result, order, visible)
        subs = self.read_back(path)[("skyrim.esm", 0x810, b"NPC_")]
        self.assertEqual(["EDID", "ACBS", "SPCT", "SPLO", "COCT", "CNTO"], [t for t, _p in subs])

    def test_cell_data_flags_are_never_forwarded(self):
        base = self.base_fields()
        cid = 0x812
        a = _x.record("CELL", cid, [edid("C"), _x.sub("DATA", bytes([0x21, 0])), *[_x.sub(k, v) for k, v in base.items()]])
        result, _o, _v = self.three(
            [cell_group([(cid, cell(cid, "C", **base))])], [cell_group([(cid, a)])],
            [cell_group([(cid, cell(cid, "C", **base))])], {"a.esp": self.TAGS | {"C.Water"}})
        self.assertEqual([], result["items"])


class Migration(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky + [(3, 0x000902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])

    def old_mod(self, owned=True):
        folder = self.mo2 / "mods" / lv.MOD_NAME
        folder.mkdir(parents=True)
        (folder / lv.OUTPUT_NAME).write_bytes(b"old")
        if owned:
            (folder / lv.RECEIPT_NAME).write_text(json.dumps({
                "schema": lv.RECEIPT_SCHEMA, "mod": lv.MOD_NAME, "fingerprint": "x",
                "plugins": [lv.OUTPUT_NAME], "files": {}}), encoding="utf-8")
        profile = self.ctx.profile_dir
        for name, row in (("modlist.txt", "+" + lv.MOD_NAME), ("plugins.txt", "*" + lv.OUTPUT_NAME),
                          ("loadorder.txt", lv.OUTPUT_NAME)):
            path = profile / name
            path.write_text(path.read_text(encoding="utf-8") + row + "\n", encoding="utf-8")
        (profile / "modops-leveled-hashes.json").write_text("{}", encoding="utf-8")
        return folder

    def run_patch(self):
        from unittest import mock
        with mock.patch.object(modops, "BASE_MASTERS", (SKY,)):
            return modops.generate_conflict_patch(self.ctx)

    def test_first_run_retires_the_old_leveled_merge_through_a_snapshot(self):
        folder = self.old_mod()
        self.assertEqual("GENERATED", self.run_patch()["status"])
        self.assertFalse(folder.exists())
        profile = self.ctx.profile_dir
        for name in ("modlist.txt", "plugins.txt", "loadorder.txt"):
            text = (profile / name).read_text(encoding="utf-8")
            self.assertNotIn("Leveled List Merge", text, name)
            self.assertIn("Conflict Patch", text, name)
        self.assertFalse((profile / "modops-leveled-hashes.json").exists())
        snapshots = [p for p in self.ctx.backup.iterdir() if p.name.startswith("snapshot-")]
        self.assertEqual(1, len(snapshots))
        manifest = json.loads((snapshots[0] / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(any(r["root"] == "mods" and r["rel"] == lv.MOD_NAME for r in manifest["records"]))
        self.assertTrue((self.mo2 / "mods" / cp.MOD_NAME / cp.OUTPUT_NAME).is_file())
        self.assertEqual("CURRENT", self.run_patch()["status"])  # nothing more to migrate

    def test_a_folder_without_the_old_receipt_is_left_alone(self):
        folder = self.old_mod(owned=False)
        self.run_patch()
        self.assertTrue((folder / lv.OUTPUT_NAME).is_file())

    def test_ownership_pattern_for_the_new_output(self):
        self.run_patch()
        owners = conflicts.generator_owners(self.mo2 / "mods")
        self.assertIn(cp.MOD_NAME, owners[cp.OUTPUT_NAME.casefold()])
        for n in (2, 9, 32):
            self.assertIn(cp.part_name(n).casefold(), conflicts.GENERATOR_PLUGIN_NAMES)
        self.assertEqual([], conflicts.generator_ownership_problems(
            self.mo2, conflicts.ordered_mods(self.ctx.profile_dir)))

    def test_failure_warns_and_deactivates_the_plugin(self):
        from unittest import mock
        self.run_patch()
        plugins = self.ctx.profile_dir / "plugins.txt"
        self.assertIn("*" + cp.OUTPUT_NAME, plugins.read_text(encoding="utf-8"))
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=ValueError("boom")):
            self.assertEqual("FAILED", modops.go_conflict_patch(self.ctx)["status"])
        text = plugins.read_text(encoding="utf-8")
        self.assertIn(cp.OUTPUT_NAME, text)
        self.assertNotIn("*" + cp.OUTPUT_NAME, text)


class Fingerprint(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky)
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        self.order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], self.visible)

    def test_stable_and_sensitive_to_every_input(self):
        base = cp.fingerprint(self.order, self.visible, "m1", True)
        self.assertEqual(base, cp.fingerprint(self.order, self.visible, "m1", True, cache={}))
        self.assertNotEqual(base, cp.fingerprint(self.order, self.visible, "m2", True))     # masterlist
        self.assertNotEqual(base, cp.fingerprint(self.order, self.visible, "m1", False))    # scale switch
        path = self.visible["a.esp"]["path"]
        original = path.read_bytes()
        path.write_bytes(original.replace(struct.pack("<I", 0x000901), struct.pack("<I", 0x000903)))
        self.assertNotEqual(base, cp.fingerprint(self.order, self.visible, "m1", True))     # same size update
        path.write_bytes(original)
        self.assertEqual(base, cp.fingerprint(self.order, self.visible, "m1", True))
        self.assertNotEqual(base, cp.fingerprint(self.order[:-1], self.visible, "m1", True))  # removed plugin

    def test_modops_outputs_are_excluded(self):
        base = cp.fingerprint(self.order, self.visible, "m1", True)
        self.mod("Gen", {"ModOps - CHT Fill - X.esp": _t11.plugin([])})
        visible = conflicts.plugin_paths(self.mo2, self.game, ["Gen", "ModB", "ModA"])
        order = [*self.order, "ModOps - CHT Fill - X.esp"]
        self.assertEqual(base, cp.fingerprint(order, visible, "m1", True))

    def test_rules_version_is_part_of_the_digest(self):
        first = cp.rules_digest()
        self.assertEqual(first, cp.rules_digest())
        old = bt.TAG_FACTS["Keywords"]["phase1"]
        bt.TAG_FACTS["Keywords"]["phase1"] = "CHANGED"
        try:
            self.assertNotEqual(first, cp.rules_digest())
        finally:
            bt.TAG_FACTS["Keywords"]["phase1"] = old


class Plugin(Env, unittest.TestCase):
    def test_split_into_numbered_plugins_over_the_master_limit(self):
        visible = {f"p{i}.esp": {"name": f"P{i}.esp", "path": Path("x")} for i in range(300)}
        order = [f"P{i}.esp" for i in range(300)]
        items = [("rec", {"rk": (f"p{i}.esp", 0x800, b"ARMO"), "type": "ARMO", "header": bytes(24), "flags": 0,
                          "subs": [("EDID", [b"x\0"])], "applied": [], "notes": [], "winner": "w"})
                 for i in range(300)]
        parts, dropped = cp.partition(items, order, visible)
        self.assertEqual([253, 47], [len(p) for p in parts])
        self.assertEqual([], dropped)
        self.assertEqual("ModOps - Conflict Patch.esp", cp.part_name(1))
        self.assertEqual("ModOps - Conflict Patch 2.esp", cp.part_name(2))

    def test_validate_rejects_a_wrong_record_count_or_master_list(self):
        result, order, visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])], {})
        path, info, _d = self.written(result, order, visible)
        with self.assertRaises(ValueError):
            cp.validate_plugin(path, {**info, "records": 2}, order, visible)
        with self.assertRaises(ValueError):
            cp.validate_plugin(path, {**info, "masters": [SKY, EXTRA]}, order, visible)
        data = bytearray(path.read_bytes())
        data[data.index(b"KSIZ") + 6] ^= 0xff   # a counter the writer would regenerate: still a valid record
        path.write_bytes(bytes(data))
        cp.validate_plugin(path, info, order, visible)  # byte-identical decode does not read counters
        # a layout violation (KWDA length not a multiple of 4) must fail the re-parse
        broken = bytearray(path.read_bytes())
        at = broken.index(b"KWDA")
        struct.pack_into("<H", broken, at + 4, 7)
        path.write_bytes(bytes(broken))
        with self.assertRaises((ValueError, cp.Skip)):
            cp.validate_plugin(path, info, order, visible)

    def test_esl_flagged_override_only_plugin(self):
        result, order, visible = self.three(
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])],
            [group_of("ARMO", [armo(0x800, "Base", [0x900])])], {})
        _p, _i, data = self.written(result, order, visible)
        self.assertEqual(0x200, struct.unpack_from("<I", data, 8)[0] & 0x200)

    def test_masterlist_tags_reach_the_analysis(self):
        text = "plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"
        masterlist = bt.Masterlist(bt.parse_yaml(text), "sha")
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])])})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, "A.esp", "B.esp"], visible)
        tagger = cp.Tagger(order, visible, masterlist, None)
        self.assertEqual({"Keywords"}, set(tagger.tags("a.esp")))
        self.assertEqual(set(), set(tagger.tags("b.esp")))
        result = cp.run(order, visible, set(), tagger.tags)
        self.assertEqual({"FORWARD_TAGGED": 1}, result["analysis"]["classes"])


class Renewal(Env, unittest.TestCase):
    """T12d: the patch is renewed when, and only when, an input changed (fake plugins, real go step)."""

    TEXT = "plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"

    def setUp(self):
        super().setUp()
        self.sha = "sha-1"
        self.game_plugin(SKY, plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])], masters=()))
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900, 0x901])])])})
        self.mod("ModB", {"B.esp": plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900])])])})
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        path = self.ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.TEXT, encoding="utf-8")
        self.output = self.mo2 / "mods" / cp.MOD_NAME

    def go(self):
        from unittest import mock
        loader = lambda _path, _sha: bt.Masterlist(bt.parse_yaml(self.TEXT), self.sha)
        with mock.patch.object(modops, "BASE_MASTERS", (SKY,)),                 mock.patch.object(bt, "load_masterlist", side_effect=loader),                 mock.patch.object(cp, "run", wraps=cp.run) as run:
            result = modops.generate_conflict_patch(self.ctx)
        return result, run.call_count

    def assertRebuilds(self, expected=True):
        result, calls = self.go()
        self.assertEqual(1 if expected else 0, calls, result)
        return result

    def test_first_run_builds_and_second_run_is_a_no_op(self):
        self.assertEqual("GENERATED", self.assertRebuilds()["status"])
        again = self.assertRebuilds(False)
        self.assertEqual("CURRENT", again["status"])
        receipt = json.loads((self.output / cp.RECEIPT_NAME).read_text(encoding="utf-8"))
        self.assertIn("age_days", receipt["masterlist"])
        self.assertIn("age_days", receipt["summary"]["masterlist"])
        self.assertEqual(receipt["masterlist"], again["masterlist"])

    def test_add_remove_and_add_back_a_plugin(self):
        self.go()
        self.mod("ModC", {"C.esp": plugin([group_of("ARMO", [armo(0x801, "Other", [0x900])])])})
        self.profile(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])
        self.assertRebuilds()
        self.assertRebuilds(False)
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])          # removed
        self.assertRebuilds()
        self.assertRebuilds(False)
        self.profile(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])  # added back
        self.assertRebuilds()
        self.assertRebuilds(False)

    def test_update_and_same_size_update(self):
        import os
        self.go()
        path = self.mo2 / "mods" / "ModB" / "B.esp"
        original = path.read_bytes()
        before_ns = path.stat().st_mtime_ns
        path.write_bytes(original.replace(b"Winner", b"Winnes"))     # same size
        self.assertEqual(len(original), path.stat().st_size)
        if path.stat().st_mtime_ns == before_ns:
            os.utime(path, ns=(path.stat().st_atime_ns, before_ns + 1_000_000_000))
        self.assertRebuilds()
        self.assertRebuilds(False)
        path.write_bytes(plugin([group_of("ARMO", [armo(0x800, "Winner2", [0x900, 0x902])])]))  # new size
        self.assertRebuilds()
        self.assertRebuilds(False)

    def test_mtime_only_touch_does_not_rebuild(self):
        import os
        self.go()
        path = self.mo2 / "mods" / "ModB" / "B.esp"
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
        self.assertRebuilds(False)
        cache = json.loads((self.ctx.profile_dir / "modops-conflict-patch-hashes.json").read_text(encoding="utf-8"))
        self.assertEqual(stat.st_mtime_ns + 5_000_000_000, cache[str(path)][1])   # the rehash refreshed the stamp

    def test_rules_version_and_vmad_fixes_rebuild(self):
        from unittest import mock
        self.go()
        with mock.patch.object(cp, "VERSION", cp.VERSION + 1000):
            self.assertRebuilds()
        self.assertRebuilds()           # back to the real rules: the receipt has the bumped digest
        self.assertRebuilds(False)
        with mock.patch.object(cp, "load_vmad_fixes", return_value=[{
                "id": "t", "plugin": "Nope.esp", "type": "NPC_", "object_id": 1, "script": "S", "properties": [
                    {"name": "P", "type": "Object", "target": {
                        "plugin": "Nope.esp", "object_id": 2, "type": "ARMO", "edid": "E"}}]}]):
            self.assertRebuilds()
        self.assertRebuilds()

    def test_masterlist_change_rebuilds(self):
        self.go()
        self.sha = "sha-2"
        self.assertRebuilds()
        self.assertRebuilds(False)

    def test_exclusion_change_rebuilds(self):
        from unittest import mock
        self.go()
        names = frozenset(conflicts.GENERATOR_PLUGIN_NAMES | {"b.esp"})
        with mock.patch.object(conflicts, "GENERATOR_PLUGIN_NAMES", names):
            self.assertRebuilds()
            self.assertRebuilds(False)
        self.assertRebuilds()

    def test_bash_tag_inputs_rebuild_without_any_plugin_change(self):
        self.go()
        self.TEXT = ("plugins:\n  - name: A.esp\n    tag:\n      - Keywords\n"
                     "  - name: B.esp\n    tag:\n      - Names\n")
        self.sha = "sha-1"           # same pinned file hash, different effective tags
        self.assertRebuilds()
        self.assertRebuilds(False)

    def test_stale_part_is_cleaned_and_the_empty_patch_removes_the_plugin(self):
        self.go()
        (self.output / cp.part_name(2)).write_bytes(b"stale")       # a part the receipt does not list
        self.assertRebuilds()
        self.assertFalse((self.output / cp.part_name(2)).exists())
        self.mod("ModA", {"A.esp": plugin([group_of("ARMO", [armo(0x800, "Base", [0x900])])])})  # no conflict left
        result = self.assertRebuilds()
        self.assertEqual("EMPTY", result["status"])
        self.assertFalse((self.output / cp.OUTPUT_NAME).exists())
        self.assertNotIn(cp.OUTPUT_NAME, (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))
        self.assertRebuilds(False)

    def chain(self):
        import modops_faceforward as ff
        import modops_translate as tr
        mods = conflicts.ordered_mods(self.ctx.profile_dir)
        visible = conflicts.plugin_paths(self.mo2, self.game, mods)
        active = [SKY, "A.esp", "B.esp", cp.OUTPUT_NAME]
        fill = self.mo2 / "mods" / tr.FILL_MOD
        fill.mkdir(parents=True, exist_ok=True)
        if not (fill / "ModOps - CHT Fill.esp").exists():
            (fill / "ModOps - CHT Fill.esp").write_bytes(b"fill")
        like = {"mods_dir": self.mo2 / "mods", "mods_lowest_first": [*mods, tr.FILL_MOD],
                "plugin_names": [SKY, "A.esp", "B.esp", "ModOps - CHT Fill.esp", cp.OUTPUT_NAME]}
        return tr.conflict_patch_inputs(visible, active), ff.fingerprint(like, self.mo2 / "mods")[0]

    def test_cht_fill_and_face_forward_fingerprints_chain_on_the_patch(self):
        self.go()
        fill_a, ff_a = self.chain()
        self.assertRebuilds(False)
        fill_b, ff_b = self.chain()
        self.assertEqual((fill_a, ff_a), (fill_b, ff_b))             # a no-op patch leaves both alone
        path = self.mo2 / "mods" / "ModB" / "B.esp"
        path.write_bytes(plugin([group_of("ARMO", [armo(0x800, "Winner", [0x900, 0x902])])]))
        self.assertRebuilds()                                          # the patch changed ...
        fill_c, ff_c = self.chain()
        self.assertNotEqual(fill_a, fill_c)                            # ... so the fill re-runs
        self.assertNotEqual(ff_a, ff_c)                                # ... and so does Face Forward

    def test_pin_age_is_reported(self):
        import datetime
        info = cp.masterlist_pin_info({"commit": "c", "sha256": "s", "pinned": "2026-01-01"},
                                      today=datetime.date(2026, 11, 12))
        self.assertEqual((315, True), (info["age_days"], info["stale"]))
        self.assertIsNone(cp.masterlist_pin_info({})["age_days"])


if __name__ == "__main__":
    unittest.main()
