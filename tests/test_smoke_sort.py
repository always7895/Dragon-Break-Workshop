import shutil, struct, unittest
from pathlib import Path
from fixture import FakeMO2, modops
from modops_conflicts import ordered_mods, plugin_paths, priority_order, scan_files, scan_plugins
from modops_stability import capacity, eligibility, scan_formids

def tes4(masters=()):
    body = b"".join(b"MAST" + (len(m) + 1).to_bytes(2, "little") + m.encode() + b"\0" for m in masters)
    return b"TES4" + len(body).to_bytes(4, "little") + bytes(16) + body

def real_tes4(masters=(), records=(), grouped=False):
    data = b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode("cp1252") + b"\0" for m in masters)
    body = b"".join(struct.pack("<4sIIIII", b"NPC_", 0, flags, formid, 0, 0) for formid, flags in records)
    return struct.pack("<4sIIIII", b"TES4", len(data), 0, 0, 0, 0) + data + (struct.pack("<4sI4sIII", b"GRUP", len(body) + 24, b"NPC_", 0, 0, 0) + body if grouped and body else body)

class SortAndConflictSmoke(FakeMO2, unittest.TestCase):
    def make_mod(self, name, filename, body):
        path = self.mo2 / "mods" / name / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return path

    def setup_profile(self, mods, plugins):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "".join(f"+{m}\n" for m in mods))
        modops.write_text(self.ctx.profile_dir / "plugins.txt", "".join(f"*{p}\n" for p in plugins))

    def test_sort_determinism_masters_loot_order_and_quarantine_providers(self):
        r1, r2 = self.entry("Base", priority=0, plugins=["A.esm"]), self.entry("Child", priority=1, plugins=["B.esp"], dependencies=["Base"])
        self.make_mod("Base", "A.esm", tes4())
        self.make_mod("Child", "B.esp", tes4(["A.esm"]))
        self.assertEqual((modops.sort_mods([r1, r2]), ["A.esm", "B.esp"]), (modops.sort_mods([r1, r2]), modops.sort_plugins(self.ctx, [r1, r2])))
        modops.write_profile(self.ctx, [r1, r2])
        txt = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertLess(txt.index("A.esm"), txt.index("B.esp"))
        for n, m in (("A", ["Lost.esm"]), ("B", ["A.esp"]), ("C", [])):
            self.make_mod(n, n + ".esp", tes4(m))
        modops.write_profile(self.ctx, [self.entry(n) for n in ("A", "B", "C")])
        out = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        self.assertTrue("A.esp\n" in out and "*A.esp" not in out and "*B.esp" not in out and "*C.esp" in out
                        and {r["plugin"] for r in modops.load_json(self.ctx.profile_dir / "modops-masters.json")["deactivated"]} == {"A.esp", "B.esp"})
        (self.mo2 / "mods/SKSE Scripts").mkdir()
        modops.write_profile(self.ctx, [])
        self.assertIn("+SKSE Scripts", (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8"))
        shutil.rmtree(self.mo2 / "mods/SKSE Scripts")  # it has a note for Mod Organizer by now
        for n, m in (("A", []), ("B", []), ("C", []), ("D", ["A.esp"])):
            self.make_mod(n, n + ".esp", tes4(m))
        ents, pfile = [self.entry(n) for n in ("A", "B", "C", "D")], self.ctx.profile_dir / "plugins.txt"
        modops.write_profile(self.ctx, ents)
        order = lambda: [l.lstrip("*") for l in pfile.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
        comp, loot = order(), ["C.esp", "D.esp", "B.esp", "A.esp"]
        self.assertNotEqual(comp, loot)
        pfile.write_text("".join(f"*{p}\n" for p in loot), encoding="utf-8")
        modops.write_profile(self.ctx, ents, keep_plugin_order=True)
        self.assertEqual(["C.esp", "B.esp", "A.esp", "D.esp"], order())
        modops.write_profile(self.ctx, ents)
        self.assertEqual(comp, order())
        p_ents, rels = [self.entry("Disabled"), self.entry("Patch", dependencies=["Base"]), self.entry("Base")], ("Shared.esp", "SKSE/Plugins/EngineFixes.toml", "SKSE/Plugins/Shared.dll")
        for e in p_ents:
            for rel in rels:
                self.make_mod(e["name"], rel, tes4() if rel.endswith(".esp") else e["name"].encode())
        modops.write_json(self.ctx.profile_dir / "modops-quarantine.json", {"Disabled": ""})
        modops.write_profile(self.ctx, p_ents)
        enabled = ordered_mods(self.ctx.profile_dir)
        self.assertEqual((["Base", "Patch"], {r.casefold(): "Patch" for r in rels}, "Patch"),
                         (enabled, {r["file"].casefold(): r["winner"] for r in scan_files(self.mo2 / "mods", enabled)}, plugin_paths(self.mo2, self.game, enabled)["shared.esp"]["provider"]))

    def test_record_conflicts_file_overrides_and_priority_reordering(self):
        self.make_mod("Source", "Source.esm", real_tes4(records=[(0x00001234, 0)]))
        self.make_mod("Override", "Override.esp", real_tes4(masters=["Source.esm"], records=[(0x00001234, 0), (0x00001235, 0x00040000)], grouped=True))
        self.setup_profile(["Source", "Override"], ["Source.esm", "Override.esp"])
        rep = scan_plugins(self.mo2, self.game, self.ctx.profile_dir, ["Source", "Override"])
        rc = rep["record_conflicts"][0]
        self.assertEqual((1, "Override.esp", ["Source.esm"], "source.esm", "001234", 1, []),
                         (len(rep["record_conflicts"]), rc["winner"], rc["losers"], rc["origin"], rc["formid"], rep["record_counts"]["Override.esp"]["compressed_records_skipped"], rep["issues"]))
        self.make_mod("Broken", "Broken.esp", real_tes4(masters=["Lost.esm"]))
        (self.ctx.profile_dir / "plugins.txt").write_text("*Broken.esp\n", encoding="utf-8")
        self.assertTrue(any(x["issue"] == "MISSING_MASTER" for x in scan_plugins(self.mo2, self.game, self.ctx.profile_dir, ["Broken"])["issues"]))
        a, b = self.entry("Patch", priority=0, after=["Base"]), self.entry("Base", priority=1)
        for e in (a, b):
            self.make_mod(e["name"], "textures/test.dds", e["name"].encode())
            self.make_mod(e["name"], "shared.dds", e["name"].encode())
        modops.write_json(self.base / "catalog.json", {"schema": "modops.modlist-catalog.v1", "entries": [a, b], "file_winners": {"textures/test.dds": "Base"}})
        modops.write_profile(self.ctx, [a, b])
        r_dds = next(r for r in scan_files(self.mo2 / "mods", ["Base", "Patch"], {"textures/test.dds": "Base"}) if r["file"].casefold() == "textures/test.dds")
        _, c_rep = modops.run_conflicts(self.ctx, [a, b], fix=False)
        self.assertEqual((("Patch", ["Base"], True), (["Base", "Patch"], []), c_rep["schema"]),
                         ((r_dds["winner"], r_dds["losers"], r_dds["unexpected"]), priority_order(["Patch", "Base"], [a, b]), modops.load_json(self.ctx.profile_dir / "modops-conflicts.json")["schema"]))
        modops.write_text(self.ctx.profile_dir / "modlist.txt", "# synthetic unsorted\n+Base\n+Patch\n")
        orig = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertLess(orig.index("+Base"), orig.index("+Patch"))
        _, f_rep = modops.run_conflicts(self.ctx, [a, b], fix=True)
        upd = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertTrue(upd.index("+Patch") < upd.index("+Base") and f_rep["generators"]["priority_reordered"] and f_rep["file_overrides"][0]["winner"] == "Patch")
        self.assertEqual(((False, []), upd), (modops.reapply_priority(self.ctx, [a, b], True), (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")))

    def test_scale_capacity_esl_boundaries_and_3000_mod_sort(self):
        info = scan_formids(self.make_mod("Good", "Good.esp", real_tes4(records=[(0x800, 0), (0xfff, 0)], grouped=True)))
        esm_b = bytearray(real_tes4(records=[(0x800, 0)]))
        struct.pack_into("<I", esm_b, 8, 1)
        mk_i = lambda cnt, ids, hedr=1.71: {"flags": 0, "new_records": cnt, "new_ids": ids, "hedr_version": hedr}
        self.assertEqual(["NEW_FORMID_OUT_OF_RANGE"] * 3 + ["ELIGIBLE"], [eligibility(mk_i(1, [i], 1.7))[1] for i in (0x000, 0x100, 0x7FF, 0x800)])
        self.assertEqual(((2, (True, "ELIGIBLE")), "NEW_FORMID_OUT_OF_RANGE", "TOO_MANY_NEW_RECORDS", "ESM_MASTER",
                          (True, "ELIGIBLE"), (True, "ELIGIBLE"), "TOO_MANY_NEW_RECORDS", "NEW_FORMID_OUT_OF_RANGE"),
                         ((info["new_records"], eligibility(info)), eligibility(scan_formids(self.make_mod("Bad", "Bad.esp", real_tes4(records=[(0x1000, 0)]))))[1],
                          eligibility(scan_formids(self.make_mod("Many", "Many.esp", real_tes4(records=[(0x800, 0)] * 4096, grouped=True))))[1],
                          eligibility(scan_formids(self.make_mod("Master", "Master.esp", esm_b)))[1],
                          eligibility(mk_i(2, [0x000, 0xFFF])), eligibility(mk_i(4095, [0x000, 0xFFF])), eligibility(mk_i(4096, [0xFFF]))[1], eligibility(mk_i(1, [0x1000]))[1]))
        pa = self.make_mod("M1", "A.esp", real_tes4(records=[(0x800, 0)]))
        self.make_mod("M2", "B.esp", real_tes4(masters=["A.esp"], records=[(0x01000801, 0)]))
        self.make_mod("M3", "C.esl", real_tes4(records=[(0x801, 0)]))
        self.setup_profile(["M1", "M2", "M3"], ["A.esp", "B.esp", "C.esl"])
        res = capacity(self.ctx)
        self.assertTrue(res["counts"] == {"full": 2, "light": 1} and "B.esp" in res["candidates"][1]["plugin"] and "B.esp" in res["candidates"][0]["dependents"])
        fixed = capacity(self.ctx, fix=True)
        self.assertTrue("A.esp" in fixed["flagged"] and fixed["snapshot"] and (struct.unpack_from("<I", pa.read_bytes(), 8)[0] & 0x200) == 0x200)
        modops.restore(Path(fixed["snapshot"]))
        self.assertEqual(0, struct.unpack_from("<I", pa.read_bytes(), 8)[0] & 0x200)
        p255 = [f"Plugin{i:03d}.esp" for i in range(255)]
        for i, n in enumerate(p255):
            self.make_mod("Many255", n, real_tes4(records=[(0x1000 + i, 0)]))
        self.setup_profile(["Many255"], p255)
        ov = capacity(self.ctx)
        self.assertTrue(ov["over_capacity"] and ov["counts"]["full"] == 255 and ov["merge_candidates"])
        with self.assertRaisesRegex(ValueError, "merge candidates"):
            capacity(self.ctx, fix=True)
        rows = [self.entry(f"Mod-{i:04d}", priority=i, dependencies=[f"Mod-{i-1:04d}"] if i else []) for i in range(3000)]
        actual = modops.sort_mods(rows)
        self.assertEqual((3000, "Mod-2999", "Mod-0000", actual), (len(actual), actual[0], actual[-1], modops.sort_mods(rows)))
