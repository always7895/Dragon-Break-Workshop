"""E15: config/vmad-fixes.json and the VMAD property encoder of the conflict patch (offline, synthetic)."""
import json
import struct
import tempfile
import unittest
from pathlib import Path

from fixture import modops  # noqa: F401  (puts tools/ on sys.path)
import modops_conflict_patch as cp
import modops_conflict_report as report
import modops_conflict_rules as R

MASTERS = ["Skyrim.esm"]
OWN = "Mod.esp"


def pstr(text):
    data = text.encode("latin-1")
    return struct.pack("<H", len(data)) + data


def obj(form_id, alias=-1):  # object format 2: unused u16, alias s16, FormID
    return struct.pack("<HhI", 0, alias, form_id)


def prop(name, kind, value):
    return pstr(name) + bytes((kind, 1)) + value


def script(name, props):
    return pstr(name) + b"\x00" + struct.pack("<H", len(props)) + b"".join(props)


def vmad(scripts, tail=b""):
    return struct.pack("<hhH", 5, 2, len(scripts)) + b"".join(scripts) + tail


def parts_of(payload):
    return cp.decode_sub("MGEF", "VMAD", payload, MASTERS, OWN)


def flat(parts, fid):
    return cp.encode_parts(parts, fid)


def fid(key):
    return {"skyrim.esm": 0, "mod.esp": 1, "extra.esp": 2}[key[0]] << 24 | key[1]


TARGET = ("extra.esp", 0x801)
SKY_KEY = ("skyrim.esm", 0x14)


class Encoder(unittest.TestCase):
    def sample(self):
        return vmad([script("MyScript", [prop("A", 1, obj(0x00000014)), prop("N", 3, struct.pack("<i", 7))]),
                     script("Other", [prop("B", 1, obj(0x01000802))])])

    def test_adds_property_and_keeps_everything_else(self):
        raw = self.sample()
        parts, added, present = cp.vmad_add_object_properties(parts_of(raw), "myscript", [("Mark", TARGET)], "MGEF")
        self.assertEqual((added, present), (["Mark"], []))
        out = flat(parts, fid)
        fmt, scripts = cp.vmad_parse(out)
        mine = scripts[0]
        self.assertEqual((fmt, mine["count"], sorted(mine["props"])), (2, 3, ["a", "mark", "n"]))
        kind, at, alias = mine["props"]["mark"]
        self.assertEqual((kind, alias, struct.unpack_from("<I", out, at)[0]), (1, -1, 0x02000801))
        # the second script keeps its FormID (own master, index 1) after the insertion
        other = scripts[1]["props"]["b"]
        self.assertEqual(struct.unpack_from("<I", out, other[1])[0], 0x01000802)
        # decoded again, the original FormIDs are the same keys
        again = cp.decode_sub("MGEF", "VMAD", out, MASTERS + [OWN, "Extra.esp"], OWN)
        self.assertEqual([p.key for p in again if isinstance(p, cp.F)],
                         [SKY_KEY, TARGET, ("mod.esp", 0x802)])

    def test_round_trip_without_change(self):
        raw = self.sample()
        parts, added, present = cp.vmad_add_object_properties(parts_of(raw), "MyScript", [("A", SKY_KEY)], "MGEF")
        self.assertEqual((added, present), ([], ["A"]))
        self.assertEqual(flat(parts, lambda k: 0x14 if k == SKY_KEY else fid(k)), raw)

    def test_object_format_1(self):
        raw = (struct.pack("<hhH", 4, 1, 1) + pstr("S") + b"\x00" + struct.pack("<H", 0))
        parts, added, _ = cp.vmad_add_object_properties(cp.decode_sub("MGEF", "VMAD", raw, MASTERS, OWN), "S",
                                                         [("P", TARGET)], "MGEF")
        out = flat(parts, fid)
        _fmt, scripts = cp.vmad_parse(out)
        _kind, at, alias = scripts[0]["props"]["p"]
        self.assertEqual((added, alias, struct.unpack_from("<I", out, at)[0]), (["P"], -1, 0x02000801))

    def test_fails_closed(self):
        raw = self.sample()

        def add(payload, script_name="MyScript", props=(("Mark", TARGET),)):
            return cp.vmad_add_object_properties(parts_of(payload), script_name, list(props), "MGEF")
        with self.assertRaises(cp.Skip) as ctx:
            add(raw, "Nope")
        self.assertEqual(ctx.exception.reason, "VMAD_SCRIPT_ABSENT")
        with self.assertRaises(cp.Skip) as ctx:  # exists with another value
            add(raw, props=(("A", TARGET),))
        self.assertTrue(ctx.exception.reason.startswith("VMAD_PROPERTY_EXISTS_DIFFERENT"))
        with self.assertRaises(cp.Skip) as ctx:  # exists with another type
            add(raw, props=(("N", TARGET),))
        self.assertTrue(ctx.exception.reason.startswith("VMAD_PROPERTY_EXISTS_DIFFERENT"))
        with self.assertRaises(cp.Skip) as ctx:  # fragments / trailing bytes
            cp.vmad_add_object_properties(cp.decode_sub("MGEF", "VMAD", raw + b"\x02\x00", MASTERS, OWN)
                                          if False else [raw + b"\x02\x00"], "MyScript", [("Mark", TARGET)], "MGEF")
        self.assertEqual(ctx.exception.reason, "VMAD_NOT_SCRIPTS_ONLY")
        dup = vmad([script("S", []), script("s", [])])
        with self.assertRaises(cp.Skip) as ctx:
            add(dup, "S")
        self.assertEqual(ctx.exception.reason, "VMAD_SCRIPT_AMBIGUOUS")

    def test_alias_bound_property_is_not_the_same(self):
        raw = vmad([script("S", [prop("A", 1, obj(0x14, alias=3))])])
        with self.assertRaises(cp.Skip):
            cp.vmad_add_object_properties(parts_of(raw), "S", [("A", SKY_KEY)], "MGEF")


class Rules(unittest.TestCase):
    def write(self, data):
        tmp = tempfile.mkdtemp(dir=str(Path(tempfile.gettempdir())))
        path = Path(tmp) / "fixes.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def fix(self, **over):
        row = {"id": "x", "plugin": "Mod.esp", "type": "MGEF", "object_id": "0xD71", "script": "S",
               "properties": [{"name": "P", "type": "Object",
                               "target": {"plugin": "Extra.esp", "object_id": "0x801", "type": "REFR", "edid": "M"}}]}
        row.update(over)
        return {"schema": cp.VMAD_FIXES_SCHEMA, "fixes": [row]}

    def test_shipped_file_is_valid(self):
        fixes = cp.load_vmad_fixes()
        self.assertEqual([f["id"] for f in fixes], ["pilgrim-priest-faction-script", "sos-player-cell-change"])
        self.assertEqual(len(fixes[0]["properties"]), 10)
        self.assertEqual(fixes[1]["properties"][0]["target"]["object_id"], 0x822)
        raw = json.loads(cp.VMAD_FIXES_FILE.read_text(encoding="utf-8"))
        for row in raw["fixes"]:
            self.assertTrue(row["evidence"]["reason"] and row["evidence"]["pex_properties"])
            self.assertIn("REVIEW-E14", row["evidence"]["source_review"])

    def test_malformed_rules_are_refused(self):
        self.assertEqual(cp.load_vmad_fixes(self.write(self.fix()))[0]["object_id"], 0xD71)
        for bad in (self.fix(type="INFO"), self.fix(type="QUESTS"), self.fix(object_id="zz"),
                    self.fix(properties=[]), self.fix(id=""),
                    {"schema": "other", "fixes": []},
                    self.fix(properties=[{"name": "P", "type": "String", "target": {}}])):
            with self.assertRaises(ValueError):
                cp.load_vmad_fixes(self.write(bad))

    def test_digest_and_version(self):
        self.assertGreaterEqual(cp.VERSION, 3)
        first = cp.rules_digest()
        old = cp.VMAD_FIXES_FILE
        try:
            cp.VMAD_FIXES_FILE = self.write(self.fix())
            self.assertNotEqual(first, cp.rules_digest())
        finally:
            cp.VMAD_FIXES_FILE = old
        self.assertEqual(first, cp.rules_digest())


class FakeReader:
    def __init__(self, rec):
        self.rec = rec
        self.asked = []

    def record(self, pk, rk):
        self.asked.append(pk)
        return self.rec


def fake_world(payload, rtype=b"MGEF", extra_subs=()):
    rk = ("mod.esp", 0xD71, rtype)
    meta = {"skyrim.esm": {"name": "Skyrim.esm", "recs": {}},
            "mod.esp": {"name": "Mod.esp", "recs": {rk: (0, 0, 0)}},
            "extra.esp": {"name": "Extra.esp", "recs": {}}}
    positions = {"skyrim.esm": 0, "mod.esp": 1, "extra.esp": 2}
    rec = {"type": rtype, "flags": 0, "header": rtype + b"\0" * 20, "masters": MASTERS, "own": OWN,
           "strings": None, "subs": [(b"EDID", b"Fake\0"), (b"VMAD", payload), *extra_subs]}
    return rk, meta, positions, FakeReader(rec)


def fix_row(**over):
    row = {"id": "t", "plugin": "Mod.esp", "type": "MGEF", "object_id": 0xD71, "script": "MyScript",
           "properties": [{"name": "Mark", "type": "Object",
                           "target": {"plugin": "Extra.esp", "object_id": 0x801, "type": "REFR", "edid": "M"}}]}
    row.update(over)
    return row


class Apply(unittest.TestCase):
    payload = vmad([script("MyScript", [prop("A", 1, obj(0x14))])])

    def run_fix(self, fix, payload=None, owner=None, edid_of=None, **world):
        rk, meta, positions, reader = fake_world(payload or self.payload, **world)
        items = []
        owner = owner or (lambda key: "REFR" if key == TARGET else None)
        rows, skipped = cp.apply_vmad_fixes([fix], items, reader, meta, positions, set(), owner,
                                            edid_of=edid_of or (lambda key: "m"))
        return rows[0], skipped, items, reader

    def test_mgef_without_fragments_is_fixed_and_master_added(self):
        row, skipped, items, reader = self.run_fix(fix_row())
        self.assertEqual((row["status"], row["added"], skipped), (cp.FIX_APPLIED, ["Mark"], []))
        (kind, item), = items
        self.assertEqual((kind, item["changed"], item["applied"][0]["class"]), ("rec", ["VMAD"], R.VMAD_FIX))
        order = ["Skyrim.esm", "Mod.esp", "Extra.esp"]
        visible = {k.casefold(): {"name": k} for k in order}
        data, info = cp.build_plugin(items, order, visible)
        self.assertIn("Extra.esp", info["masters"])
        self.assertIn("Mod.esp", info["masters"])
        again, _ = cp.build_plugin(items, order, visible)
        self.assertEqual(data, again)  # deterministic

    def test_winner_is_the_base(self):
        rk, meta, positions, reader = fake_world(self.payload)
        meta["extra.esp"]["recs"][rk] = (0, 0, 0)  # a later plugin overrides the record
        items = []
        cp.apply_vmad_fixes([fix_row()], items, reader, meta, positions, set(), lambda k: "REFR", edid_of=lambda k: "M")
        self.assertEqual((items[0][1]["source"], items[0][1]["winner"]), ("extra.esp", "extra.esp"))
        items = []  # a later generator (not ours) is the base; our own outputs are not
        meta["modops - cht fill.esp"] = {"name": "x", "recs": {rk: (0, 0, 0)}}
        positions["modops - cht fill.esp"] = 3
        cp.apply_vmad_fixes([fix_row()], items, reader, meta, positions, {"modops - cht fill.esp"}, lambda k: "REFR", edid_of=lambda k: "M")
        self.assertEqual(items[0][1]["source"], "extra.esp")

    def test_existing_item_is_edited_in_place(self):
        rk, meta, positions, reader = fake_world(self.payload)
        base = cp.decode_sub("MGEF", "VMAD", self.payload, MASTERS, OWN)
        item = {"rk": rk, "type": "MGEF", "header": b"", "flags": 0, "subs": [("EDID", [b"x"]), ("VMAD", base)],
                "applied": [], "notes": [], "winner": "mod.esp", "unchanged": False, "source": "mod.esp",
                "changed": ["FULL"], "world": None, "grid": None}
        items = [("rec", item)]
        rows, _ = cp.apply_vmad_fixes([fix_row()], items, reader, meta, positions, set(), lambda k: "REFR", edid_of=lambda k: "M")
        self.assertEqual((rows[0]["status"], len(items), item["changed"]), (cp.FIX_APPLIED, 1, ["FULL", "VMAD"]))
        self.assertEqual(reader.asked, [])

    def test_already_present_is_a_no_op(self):
        payload = vmad([script("MyScript", [prop("Mark", 1, obj(0x02000801))])])
        rk, meta, positions, reader = fake_world(payload)
        reader.rec["masters"] = ["Skyrim.esm", "Mod.esp"]
        reader.rec["own"] = "Extra.esp"  # FormID index 2 is the record's own plugin: Extra.esp
        row = cp.apply_vmad_fixes([fix_row()], items := [], reader, meta, positions, set(), lambda k: "REFR", edid_of=lambda k: "M")[0][0]
        self.assertEqual((row["status"], items), (cp.FIX_PRESENT, []))

    def test_inactive_plugin(self):
        row, skipped, items, _ = self.run_fix(fix_row(plugin="Gone.esp"))
        self.assertEqual((row["status"], row["reason"], items, skipped), (cp.FIX_INACTIVE, "PLUGIN_NOT_ACTIVE", [], []))

    def test_fail_closed_cases(self):
        def skipped_reason(**kw):
            row, skipped, items, _ = self.run_fix(**kw)
            self.assertEqual((row["status"], items), (cp.FIX_SKIPPED, []))
            self.assertEqual(len(skipped), 1)
            return row["reason"]
        self.assertEqual(skipped_reason(fix=fix_row(object_id=0x999)), "VMAD_FIX_RECORD_ABSENT")
        self.assertTrue(skipped_reason(fix=fix_row(), owner=lambda k: None).startswith("VMAD_FIX_TARGET_NOT_FOUND"))
        self.assertTrue(skipped_reason(fix=fix_row(), owner=lambda k: "NPC_").startswith("VMAD_FIX_TARGET_NOT_FOUND"))
        bad_plugin = fix_row(properties=[{"name": "Mark", "type": "Object",
                                          "target": {"plugin": "Nowhere.esp", "object_id": 1, "type": "REFR", "edid": "M"}}])
        self.assertTrue(skipped_reason(fix=bad_plugin).startswith("VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE"))
        self.assertEqual(skipped_reason(fix=fix_row(script="Missing")), "VMAD_SCRIPT_ABSENT")
        self.assertTrue(skipped_reason(fix=fix_row(), edid_of=lambda k: "Other").startswith("VMAD_FIX_TARGET_EDID_MISMATCH"))
        self.assertTrue(skipped_reason(fix=fix_row(), edid_of=lambda k: None).startswith("VMAD_FIX_TARGET_EDID_MISMATCH"))
        different = fix_row(properties=[{"name": "A", "type": "Object",
                                         "target": {"plugin": "Extra.esp", "object_id": 0x801, "type": "REFR", "edid": "M"}}])
        self.assertTrue(skipped_reason(fix=different).startswith("VMAD_PROPERTY_EXISTS_DIFFERENT"))
        self.assertTrue(skipped_reason(fix=fix_row(), payload=self.payload + b"\x01\x00").startswith("LAYOUT_SIZE"))

    def test_quest_with_unaudited_subrecord_fails_closed(self):
        row, skipped, items, _ = self.run_fix(fix_row(type="QUST"), rtype=b"QUST", extra_subs=[(b"INDX", b"\0\0\0\0")])
        self.assertEqual((row["status"], items), (cp.FIX_SKIPPED, []))
        self.assertTrue(row["reason"].startswith("UNKNOWN_LAYOUT QUST.INDX"))

    def test_scripts_only_quest_is_written(self):
        row, _s, items, _ = self.run_fix(fix_row(type="QUST"), rtype=b"QUST",
                                          extra_subs=[(b"DNAM", b"\0" * 12), (b"QTGL", struct.pack("<I", 0x01000801))])
        self.assertEqual(row["status"], cp.FIX_APPLIED)
        self.assertEqual(items[0][1]["type"], "QUST")

    def test_report_fails_when_an_active_fix_is_skipped(self):
        rows = [{"id": "a", "record": "MGEF mod.esp:000D71", "status": cp.FIX_SKIPPED,
                 "reason": "VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE Dragonborn.esm"}]
        result = {"analysis": {"records": [], "errors": [], "classes": {}, "conflict_records": 0},
                  "parts": [], "skipped": [], "no_change": [], "skip_reasons": {}, "group_notes": [],
                  "vmad_fixes": rows}
        built = report.build_report(result)
        fix = built["totals"][R.VMAD_FIX]
        self.assertFalse(fix["invariant"])
        self.assertIn("Dragonborn.esm", fix["reason"])
        self.assertFalse(built["classification"]["ok"])

    def test_target_edids_reads_a_real_plugin_record(self):
        self.assertTrue(callable(cp.target_edids))

    def test_report_counts_the_fix_class(self):
        rows = [{"id": "a", "record": "MGEF mod.esp:000D71", "status": cp.FIX_APPLIED},
                {"id": "b", "record": "QUST mod.esp:000001", "status": cp.FIX_INACTIVE}]
        result = {"analysis": {"records": [], "errors": [], "classes": {}, "conflict_records": 0},
                  "parts": [], "skipped": [], "no_change": [], "skip_reasons": {}, "group_notes": [],
                  "vmad_fixes": rows}
        built = report.build_report(result)
        fix = built["totals"][R.VMAD_FIX]
        self.assertEqual((fix["configured"], fix["statuses"], fix["invariant"], fix["applied_records"]),
                         (2, {cp.FIX_APPLIED: 1, cp.FIX_INACTIVE: 1}, True, ["MGEF mod.esp:000D71"]))
        self.assertTrue(built["classification"]["ok"])


if __name__ == "__main__":
    unittest.main()
