"""E15: config/vmad-fixes.json and the VMAD property encoder of the conflict patch (offline, synthetic)."""
import json, struct, tempfile, unittest
from pathlib import Path
from fixture import modops  # noqa: F401
import modops_conflict_patch as cp, modops_conflict_report as report, modops_conflict_rules as R

MASTERS, OWN, TARGET, SKY_KEY = ["Skyrim.esm"], "Mod.esp", ("extra.esp", 0x801), ("skyrim.esm", 0x14)
pstr = lambda t: struct.pack("<H", len(d := t.encode("latin-1"))) + d
obj = lambda fid, alias=-1: struct.pack("<HhI", 0, alias, fid)
prop = lambda name, kind, val: pstr(name) + bytes((kind, 1)) + val
script = lambda name, props: pstr(name) + b"\x00" + struct.pack("<H", len(props)) + b"".join(props)
vmad = lambda scripts, tail=b"": struct.pack("<hhH", 5, 2, len(scripts)) + b"".join(scripts) + tail
parts_of = lambda payload: cp.decode_sub("MGEF", "VMAD", payload, MASTERS, OWN)
fid = lambda key: {"skyrim.esm": 0, "mod.esp": 1, "extra.esp": 2}[key[0]] << 24 | key[1]

class Encoder(unittest.TestCase):
    sample = lambda self: vmad([script("MyScript", [prop("A", 1, obj(0x14)), prop("N", 3, struct.pack("<i", 7))]), script("Other", [prop("B", 1, obj(0x01000802))])])
    def test_encode_round_trip_fmt1_and_fail_closed(self):
        raw = self.sample()
        parts, added, present = cp.vmad_add_object_properties(parts_of(raw), "myscript", [("Mark", TARGET)], "MGEF")
        self.assertEqual((added, present), (["Mark"], []))
        out = cp.encode_parts(parts, fid)
        fmt, scripts = cp.vmad_parse(out)
        kind, at, alias = scripts[0]["props"]["mark"]
        self.assertEqual((fmt, scripts[0]["count"], sorted(scripts[0]["props"]), kind, alias, struct.unpack_from("<I", out, at)[0], struct.unpack_from("<I", out, scripts[1]["props"]["b"][1])[0]), (2, 3, ["a", "mark", "n"], 1, -1, 0x02000801, 0x01000802))
        self.assertEqual([p.key for p in cp.decode_sub("MGEF", "VMAD", out, MASTERS + [OWN, "Extra.esp"], OWN) if isinstance(p, cp.F)], [SKY_KEY, TARGET, ("mod.esp", 0x802)])
        p2, a2, pr2 = cp.vmad_add_object_properties(parts_of(raw), "MyScript", [("A", SKY_KEY)], "MGEF")
        self.assertEqual((a2, pr2, cp.encode_parts(p2, lambda k: 0x14 if k == SKY_KEY else fid(k))), ([], ["A"], raw))
        r1 = struct.pack("<hhH", 4, 1, 1) + pstr("S") + b"\x00" + struct.pack("<H", 0)
        p3, a3, _ = cp.vmad_add_object_properties(cp.decode_sub("MGEF", "VMAD", r1, MASTERS, OWN), "S", [("P", TARGET)], "MGEF")
        o3 = cp.encode_parts(p3, fid)
        _, s3 = cp.vmad_parse(o3)
        self.assertEqual((a3, s3[0]["props"]["p"][2], struct.unpack_from("<I", o3, s3[0]["props"]["p"][1])[0]), (["P"], -1, 0x02000801))
        for pld, sn, prs, reason in ((raw, "Nope", [("Mark", TARGET)], "VMAD_SCRIPT_ABSENT"), (raw, "MyScript", [("A", TARGET)], "VMAD_PROPERTY_EXISTS_DIFFERENT"),
                                    (raw, "MyScript", [("N", TARGET)], "VMAD_PROPERTY_EXISTS_DIFFERENT"), (vmad([script("S", []), script("s", [])]), "S", [("Mark", TARGET)], "VMAD_SCRIPT_AMBIGUOUS")):
            with self.assertRaises(cp.Skip) as ctx: cp.vmad_add_object_properties(parts_of(pld), sn, prs, "MGEF")
            self.assertTrue(ctx.exception.reason.startswith(reason))
        with self.assertRaises(cp.Skip) as ctx: cp.vmad_add_object_properties([raw + b"\x02\x00"], "MyScript", [("Mark", TARGET)], "MGEF")
        self.assertEqual(ctx.exception.reason, "VMAD_NOT_SCRIPTS_ONLY")
        with self.assertRaises(cp.Skip): cp.vmad_add_object_properties(parts_of(vmad([script("S", [prop("A", 1, obj(0x14, alias=3))])])), "S", [("A", SKY_KEY)], "MGEF")

class Rules(unittest.TestCase):
    def write(self, data):
        p = Path(tempfile.mkdtemp(dir=str(Path(tempfile.gettempdir())))) / "fixes.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        return p
    fix = lambda self, **over: {"schema": cp.VMAD_FIXES_SCHEMA, "fixes": [{"id": "x", "plugin": "Mod.esp", "type": "MGEF", "object_id": "0xD71", "script": "S",
                                "properties": [{"name": "P", "type": "Object", "target": {"plugin": "Extra.esp", "object_id": "0x801", "type": "REFR", "edid": "M"}}]} | over]}
    def test_shipped_malformed_and_digest(self):
        fixes = cp.load_vmad_fixes()
        self.assertEqual(([f["id"] for f in fixes], len(fixes[0]["properties"]), fixes[1]["properties"][0]["target"]["object_id"]), (["pilgrim-priest-faction-script", "sos-player-cell-change"], 10, 0x822))
        for row in json.loads(cp.VMAD_FIXES_FILE.read_text(encoding="utf-8"))["fixes"]: self.assertTrue(row["evidence"]["reason"] and row["evidence"]["pex_properties"] and "REVIEW-E14" in row["evidence"]["source_review"])
        self.assertEqual(cp.load_vmad_fixes(self.write(self.fix()))[0]["object_id"], 0xD71)
        for bad in (self.fix(type="INFO"), self.fix(type="QUESTS"), self.fix(object_id="zz"), self.fix(properties=[]), self.fix(id=""), {"schema": "other", "fixes": []}, self.fix(properties=[{"name": "P", "type": "String", "target": {}}])):
            with self.assertRaises(ValueError): cp.load_vmad_fixes(self.write(bad))
        self.assertGreaterEqual(cp.VERSION, 3)
        first, old = cp.rules_digest(), cp.VMAD_FIXES_FILE
        try:
            cp.VMAD_FIXES_FILE = self.write(self.fix())
            self.assertNotEqual(first, cp.rules_digest())
        finally: cp.VMAD_FIXES_FILE = old
        self.assertEqual(first, cp.rules_digest())

class FakeReader:
    def __init__(self, rec): self.rec, self.asked = rec, []
    def record(self, pk, rk):
        self.asked.append(pk)
        return self.rec

def fake_world(payload, rtype=b"MGEF", extra_subs=()):
    rk = ("mod.esp", 0xD71, rtype)
    meta = {"skyrim.esm": {"name": "Skyrim.esm", "recs": {}}, "mod.esp": {"name": "Mod.esp", "recs": {rk: (0, 0, 0)}}, "extra.esp": {"name": "Extra.esp", "recs": {}}}
    rec = {"type": rtype, "flags": 0, "header": rtype + b"\0" * 20, "masters": MASTERS, "own": OWN, "strings": None, "subs": [(b"EDID", b"Fake\0"), (b"VMAD", payload), *extra_subs]}
    return rk, meta, {"skyrim.esm": 0, "mod.esp": 1, "extra.esp": 2}, FakeReader(rec)

fix_row = lambda **over: {"id": "t", "plugin": "Mod.esp", "type": "MGEF", "object_id": 0xD71, "script": "MyScript", "properties": [{"name": "Mark", "type": "Object", "target": {"plugin": "Extra.esp", "object_id": 0x801, "type": "REFR", "edid": "M"}}]} | over

class Apply(unittest.TestCase):
    payload = vmad([script("MyScript", [prop("A", 1, obj(0x14))])])
    def run_fix(self, fix, payload=None, owner=None, edid_of=None, **world):
        rk, meta, positions, reader = fake_world(payload or self.payload, **world)
        items = []
        rows, skipped = cp.apply_vmad_fixes([fix], items, reader, meta, positions, set(), owner or (lambda k: "REFR" if k == TARGET else None), edid_of=edid_of or (lambda k: "m"))
        return rows[0], skipped, items, reader
    def test_apply_winner_inplace_present_inactive_and_quest(self):
        row, skipped, items, _ = self.run_fix(fix_row())
        (kind, item), = items
        self.assertEqual((row["status"], row["added"], skipped, kind, item["changed"], item["applied"][0]["class"]), (cp.FIX_APPLIED, ["Mark"], [], "rec", ["VMAD"], R.VMAD_FIX))
        order = ["Skyrim.esm", "Mod.esp", "Extra.esp"]
        vis = {k.casefold(): {"name": k} for k in order}
        data, info = cp.build_plugin(items, order, vis)
        self.assertTrue("Extra.esp" in info["masters"] and "Mod.esp" in info["masters"] and data == cp.build_plugin(items, order, vis)[0])
        rk, meta, pos, reader = fake_world(self.payload)
        meta["extra.esp"]["recs"][rk], items2 = (0, 0, 0), []
        cp.apply_vmad_fixes([fix_row()], items2, reader, meta, pos, set(), lambda k: "REFR", edid_of=lambda k: "M")
        self.assertEqual((items2[0][1]["source"], items2[0][1]["winner"]), ("extra.esp", "extra.esp"))
        meta["modops - cht fill.esp"], pos["modops - cht fill.esp"], items3 = {"name": "x", "recs": {rk: (0, 0, 0)}}, 3, []
        cp.apply_vmad_fixes([fix_row()], items3, reader, meta, pos, {"modops - cht fill.esp"}, lambda k: "REFR", edid_of=lambda k: "M")
        self.assertEqual(items3[0][1]["source"], "extra.esp")
        rk, meta, pos, reader = fake_world(self.payload)
        it = {"rk": rk, "type": "MGEF", "header": b"", "flags": 0, "subs": [("EDID", [b"x"]), ("VMAD", cp.decode_sub("MGEF", "VMAD", self.payload, MASTERS, OWN))],
              "applied": [], "notes": [], "winner": "mod.esp", "unchanged": False, "source": "mod.esp", "changed": ["FULL"], "world": None, "grid": None}
        r_ip, _ = cp.apply_vmad_fixes([fix_row()], items4 := [("rec", it)], reader, meta, pos, set(), lambda k: "REFR", edid_of=lambda k: "M")
        self.assertEqual((r_ip[0]["status"], len(items4), it["changed"], reader.asked), (cp.FIX_APPLIED, 1, ["FULL", "VMAD"], []))
        rk, meta, pos, reader = fake_world(vmad([script("MyScript", [prop("Mark", 1, obj(0x02000801))])]))
        reader.rec["masters"], reader.rec["own"] = ["Skyrim.esm", "Mod.esp"], "Extra.esp"
        self.assertEqual((cp.FIX_PRESENT, []), (cp.apply_vmad_fixes([fix_row()], items5 := [], reader, meta, pos, set(), lambda k: "REFR", edid_of=lambda k: "M")[0][0]["status"], items5))
        ri, si, ii, _ = self.run_fix(fix_row(plugin="Gone.esp"))
        self.assertEqual((ri["status"], ri["reason"], ii, si), (cp.FIX_INACTIVE, "PLUGIN_NOT_ACTIVE", [], []))
        rq, _, iq, _ = self.run_fix(fix_row(type="QUST"), rtype=b"QUST", extra_subs=[(b"DNAM", b"\0" * 12), (b"QTGL", struct.pack("<I", 0x01000801))])
        self.assertTrue((rq["status"], iq[0][1]["type"]) == (cp.FIX_APPLIED, "QUST") and callable(cp.target_edids))
    def test_fail_closed_and_report_counts(self):
        for kw, pfx in (({"fix": fix_row(object_id=0x999)}, "VMAD_FIX_RECORD_ABSENT"), ({"fix": fix_row(), "owner": lambda k: None}, "VMAD_FIX_TARGET_NOT_FOUND"),
                        ({"fix": fix_row(), "owner": lambda k: "NPC_"}, "VMAD_FIX_TARGET_NOT_FOUND"),
                        ({"fix": fix_row(properties=[{"name": "Mark", "type": "Object", "target": {"plugin": "Nowhere.esp", "object_id": 1, "type": "REFR", "edid": "M"}}])}, "VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE"),
                        ({"fix": fix_row(script="Missing")}, "VMAD_SCRIPT_ABSENT"), ({"fix": fix_row(), "edid_of": lambda k: "Other"}, "VMAD_FIX_TARGET_EDID_MISMATCH"),
                        ({"fix": fix_row(), "edid_of": lambda k: None}, "VMAD_FIX_TARGET_EDID_MISMATCH"),
                        ({"fix": fix_row(properties=[{"name": "A", "type": "Object", "target": {"plugin": "Extra.esp", "object_id": 0x801, "type": "REFR", "edid": "M"}}])}, "VMAD_PROPERTY_EXISTS_DIFFERENT"),
                        ({"fix": fix_row(), "payload": self.payload + b"\x01\x00"}, "LAYOUT_SIZE"), ({"fix": fix_row(type="QUST"), "rtype": b"QUST", "extra_subs": [(b"INDX", b"\0\0\0\0")]}, "UNKNOWN_LAYOUT QUST.INDX")):
            row, skipped, items, _ = self.run_fix(**kw)
            self.assertTrue((row["status"], items) == (cp.FIX_SKIPPED, []) and len(skipped) == 1 and row["reason"].startswith(pfx), (pfx, row["reason"]))
        base_res = {"analysis": {"records": [], "errors": [], "classes": {}, "conflict_records": 0}, "parts": [], "skipped": [], "no_change": [], "skip_reasons": {}, "group_notes": []}
        b1 = report.build_report(base_res | {"vmad_fixes": [{"id": "a", "record": "MGEF mod.esp:000D71", "status": cp.FIX_SKIPPED, "reason": "VMAD_FIX_TARGET_PLUGIN_NOT_ACTIVE Dragonborn.esm"}]})
        self.assertTrue(not b1["totals"][R.VMAD_FIX]["invariant"] and "Dragonborn.esm" in b1["totals"][R.VMAD_FIX]["reason"] and not b1["classification"]["ok"])
        b2 = report.build_report(base_res | {"vmad_fixes": [{"id": "a", "record": "MGEF mod.esp:000D71", "status": cp.FIX_APPLIED}, {"id": "b", "record": "QUST mod.esp:000001", "status": cp.FIX_INACTIVE}]})
        f2 = b2["totals"][R.VMAD_FIX]
        self.assertEqual((f2["configured"], f2["statuses"], f2["invariant"], f2["applied_records"], b2["classification"]["ok"]), (2, {cp.FIX_APPLIED: 1, cp.FIX_INACTIVE: 1}, True, ["MGEF mod.esp:000D71"], True))

if __name__ == "__main__":
    unittest.main()
