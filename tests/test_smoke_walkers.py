import io, mmap, struct, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, po, put, rbytes, md, ae, at
from _helpers import group, plugin_bytes, record, sub, z
from modops_conflicts import MAX_GROUP_DEPTH, PluginError, iter_records, iter_subrecords, ordered_mods, plugin_paths, plugin_records, read_tes4, scan_files
from modops_stability import _read_header, capacity, scan_formids
import modops_translate as tr

class WalkerSmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "Candidate.esp"

    def test_subrecord_extended_size_selection_and_mmap(self):
        data = b"XXXX" + struct.pack("<HI", 4, 0) + b"FULL\xff\xff" + sub("DESC", b"next")
        opaque = b"x" * 70000
        body = b"XXXX" + struct.pack("<HI", 4, len(opaque)) + b"JUNK\x00\x00" + opaque + sub("FULL", b"keep") + sub("DESC", b"last")
        for factory in (bytes, bytearray, io.BytesIO):
            with self.subTest(source=factory.__name__):
                rows = list(iter_subrecords(factory(data)))
                rows2 = list(iter_subrecords(factory(body + b"trailing partial header"), len(body), wanted={b"FULL", b"DESC"}))
                at(
                    (([(b"FULL", b""), (b"DESC", b"next")], [(b"FULL", b"keep"), (b"DESC", b"last")])) == ((rows, rows2))
                    and (all(type(p) is bytes for _, p in rows + rows2))
                )
        put(self.path, b"not a subrecord" + sub("JUNK", b"skip") + data)
        with self.path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            m.seek(15)
            rows = list(iter_subrecords(m, wanted={b"FULL", b"DESC"}))
        at(([(b"FULL", b""), (b"DESC", b"next")]) == (rows) and (all(type(p) is bytes for _, p in rows)))

    def test_malformed_subrecords_rejected(self):
        ext = b"XXXX" + struct.pack("<HI", 4, 9)
        for factory in (bytes, bytearray, io.BytesIO):
            for d in (b"F", b"FULL\x02\x00x", b"XXXX\x03\x00abc", b"XXXX\x04\x00ab", ext, ext + ext, ext + b"FULL\x00\x00short"):
                with self.subTest(source=factory.__name__, data=d), self.assertRaises(PluginError): list(iter_subrecords(factory(d)))
            for b, end in ((b"FULL\x00", 6), (b"XXXX\x04\x00ab", 10), (b"FULL\x02\x00x", 8)):
                with self.subTest(source=factory.__name__, body=b), self.assertRaises(PluginError): list(iter_subrecords(factory(b), end))

    def test_tes4_extended_masters_and_escape_boundaries(self):
        name = "M\u00e9tal.esm".encode("cp1252") + b"\0"
        body = sub("HEDR", struct.pack("<fII", 1.71, 7, 0x800)) + b"XXXX" + struct.pack("<HI", 4, len(name)) + b"MAST\x00\x00" + name + sub("MAST", b"Other.esm\0") + sub("MAST", b"Raw\x81.esm\0\0")
        data = record("TES4", 0, [body])
        names = ["M\u00e9tal.esm", "Other.esm", "Raw\x81.esm"]
        put(self.path, data)
        meta = read_tes4(io.BytesIO(data), len(data))
        hdr = tr.plugin_header(self.path)
        ae(([name, b"Other.esm\0", b"Raw\x81.esm\0\0"], names, names, 7), (meta["raw_masters"], meta["masters"], plugin_records(self.path)["masters"],
            hdr["records"]))
        at(all(type(p) is bytes for p in meta["raw_masters"]))
        self.assertAlmostEqual(1.71, hdr["version"], places=5)
        put(self.path, record("TES4", 0, [body + b"XXXX\x04\x00"]))
        at(plugin_records(self.path)["errors"])
        with self.assertRaises(PluginError): tr.plugin_header(self.path)
        escaped = bytearray(record("WEAP", 0x800, []))
        struct.pack_into("<I", escaped, 4, 24)
        put(self.path, plugin_bytes([group("WEAP", escaped), record("ARMO", 0x801, [])]))
        at(plugin_records(self.path)["records"] == set() and all(fn(self.path)["errors"] for fn in (plugin_records, tr.read_plugin_text, tr.plugin_index)))
        with self.assertRaises(PluginError): scan_formids(self.path)

    def test_cell_blocks_and_literal_loot_names(self):
        import modops_bashtags as bt, modops_conflict_patch as cp, modops_vfs_engine as v
        cell, name = plugin_bytes([group("CELL", record("CELL", 0x1000, []))]), "A+B (x) [y].esp"
        ae(1, v.transform(cell, {}, light=True)[1]["records"])
        with self.assertRaises(v.CompactSkip): v.transform(cell, {0x1000: 0x800}, light=True)
        reader = type("Reader", (), {"record": lambda *_: {"flags": 0x400, "subs": [(b"DATA", b"\0\0")]}})()
        with self.assertRaises(cp.Skip) as caught: cp.build_record({"rk": ("a.esm", "00001000", b"CELL"), "winner": "a.esm", "later_gen": []}, reader, {}, None, {}, worlds=object())
        ae("PERSISTENT_WORLD_CELL", caught.exception.reason)
        ctx = bt.ConditionContext(active=[name], files=lambda p: p == name, list_dir=lambda _d: [name])
        at(ctx.exists(name) and all(bt._Parser([], ctx).call("active", [("str", p)]) for p in (name, r"A\+B.*\.esp")))

    def test_group_boundaries_depth_and_unresolved_master(self):
        for frag in (b"x", b"GRUP" + struct.pack("<I", 23) + b"\0" * 16, group("WEAP", b"x")):
            put(self.path, plugin_bytes([frag]))
            with self.subTest(fragment=frag), self.assertRaises(PluginError): scan_formids(self.path)
        content = record("WEAP", 0x800, [])
        for _ in range(MAX_GROUP_DEPTH): content = group("WEAP", content)
        put(self.path, plugin_bytes([content]))
        ae([0x800], scan_formids(self.path)["new_ids"])
        put(self.path, plugin_bytes([group("WEAP", content)]))
        with self.assertRaises(PluginError): scan_formids(self.path)
        put(self.path, plugin_bytes([record("WEAP", 0x02000800, [])], masters=["Base.esm"]))
        at(plugin_records(self.path)["errors"])
        with self.assertRaises(ValueError): scan_formids(self.path)

    def test_header_only_and_selective_groups(self):
        opaque = b"x" * 8192
        head = record("TES4", 0, [b"XXXX" + struct.pack("<HI", 4, len(opaque)) + b"JUNK\x00\x00" + opaque, sub("MAST", b"Base.esm\0")])
        data = head + group("WEAP", record("WEAP", 0x01000800, [opaque], flags=0x40000))
        put(self.path, data)
        forbidden = [(40, 40 + len(opaque)), (len(head) + 48, len(data))]
        class HeadersOnly(io.BytesIO):
            def read(self, size=-1):
                start = self.tell()
                end = len(data) if size < 0 else self.tell() + size
                if any(start < b and end > a for a, b in forbidden): raise AssertionError("record/opaque header payload was read")
                return super().read(size)
        with po(Path, "open", se=lambda *a, **k: HeadersOnly(data)):
            info = scan_formids(self.path)
            conflicts = plugin_records(self.path)
            header = _read_header(self.path)
        ae(((len(head) - 24, 0), {"flags": 0, "masters": ["Base.esm"], "new_records": 1, "new_ids": [0x800], "all_records": 1, "hedr_version": None},
                          ({("candidate.esp", 0x800)}, 1, [])), (header, info, (conflicts["records"], conflicts["compressed_records_skipped"], conflicts["errors"])))
        first = record("DIAL", 0x800, []) + group(struct.pack("<I", 0x800), record("INFO", 0x801, [sub("NAM1", z("First"))], compress=True), 7)
        second = record("DIAL", 0x802, []) + group(struct.pack("<I", 0x802), record("INFO", 0x803, [sub("NAM1", z("Second"))]), 7)
        sel = plugin_bytes([group("DIAL", first + second), group("STAT", b"bad skipped data"), group("WEAP", record("WEAP", 0x804, [sub("FULL", z("Sword"))]))])
        put(self.path, sel)
        stream = io.BytesIO(sel)
        rows = list(iter_records(stream, len(sel), read_tes4(stream, len(sel))["start"], top={b"DIAL", b"WEAP"}))
        text = tr.read_plugin_text(self.path)
        ae(([0x800, 0x801, 0x802, 0x803, 0x804], (rows[0][0], rows[2][0], None), [], [b"First", b"Second", b"Sword"]),
                         ([r[3] for r in rows], (rows[1][5], rows[3][5], rows[4][5]), text["errors"], [t[5] for t in text["texts"]]))

class HeaderCapacitySmoke(FakeMO2, unittest.TestCase):
    def test_non_candidate_and_profile_winners(self):
        folder = self.mp('Master')
        md(folder)
        put(folder / "Master.esm", plugin_bytes([]) + b"not a record body")
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+Master\n")
        put(self.pf("plugins.txt"), "*Master.esm\n")
        res0 = capacity(self.ctx)
        ae(({"full": 1, "light": 0}, [], []), (res0["counts"], res0["issues"], res0["candidates"]))
        put(self.pf("modlist.txt"), "-Disabled\n+High\n-X_separator\n+Low\n")
        put(self.pf("plugins.txt"), "*Base.esm\n*Candidate.esp\n*Light.esl\n")
        put(self.game / 'Data/Base.esm', record("TES4", 0, [sub("HEDR", struct.pack("<fII", 1.7, 0, 0x800))], flags=1))
        high = plugin_bytes([group("WEAP", record("WEAP", 0x00000801, []) + record("WEAP", 0x01000802, []))], masters=["Base.esm"])
        low = plugin_bytes([record("WEAP", 0x1000, [])])
        for name, data in (("Low", low), ("High", high), ("Disabled", b"invalid"), ("X_separator", b"invalid")):
            d = self.mp(name)
            md(d / "textures")
            put(d / "Candidate.esp", data)
            put(d / 'textures/shared.dds', name.encode())
        light = self.mp('High/Light.esl')
        ov = self.mo2 / "overwrite"
        put(light, record("TES4", 0, [], flags=0x200))
        md(ov / "textures")
        put(ov / "Candidate.esp", b"invalid overwrite plugin")
        put(ov / 'textures/shared.dds', b"overwrite")
        put(ov / 'textures/low-only.dds', b"overwrite")
        put(self.mp('Low/textures/low-only.dds'), b"low")
        order = ordered_mods(self.ctx.profile_dir)
        collisions = {r["file"]: r for r in scan_files(self.mo2 / "mods", order)}
        cand = self.mp('High/Candidate.esp')
        res = capacity(self.ctx)
        ae((["Low", "High"], {"Candidate.esp", "textures/shared.dds"}, {"name": "Candidate.esp", "path": cand, "provider": "High"},
                          (struct.unpack_from("<I", high, 4)[0], 0), (0, 0x200), {"flags": 0, "masters": ["Base.esm"], "new_records": 1, "new_ids": [0x802], "all_records": 2, "hedr_version": mock.ANY},
                          ({"full": 2, "light": 1}, {"full": 1, "light": 2}, [], []), [{"plugin": "Candidate.esp", "mod": "High", "eligible": True, "reason": "ELIGIBLE", "dependents": [], "new_records": 1}], high),
                         (order, set(collisions), plugin_paths(self.mo2, self.game, order)["candidate.esp"], _read_header(cand), _read_header(light),
                          scan_formids(cand), (res["counts"], res["projected_after_fix"], res["issues"], res["flagged"]), res["candidates"], rbytes(cand)))
        for r in collisions.values(): ae(("High", ["Low"]), (r["winner"], r["losers"]))
