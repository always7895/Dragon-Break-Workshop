"""P3-T12b-5: final winner and fill order of the conflict patch."""
import json, struct, unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
from modops_conflicts import iter_records, read_tes4
import modops_faceforward as ff, modops_translate as tr
from test_smoke_translate import group, plugin_bytes, record, sub, z

PATCH_MOD, PATCH_PLUGIN = "ModOps - Conflict Patch", "ModOps - Conflict Patch.esp"
weap = lambda form_id, text: record("WEAP", form_id, [sub("EDID", z(f"Id{form_id & 0xffffff:X}")), sub("FULL", z(text))])
plugin = lambda *records, masters=(): plugin_bytes([group("WEAP", b"".join(records))], masters=masters)

class ConflictPatchFinalWinnerTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.base / "root"
        (self.root / "config").mkdir(parents=True)
        (self.root / "config/cht-dictionary.json").write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False), encoding="utf-8")
        p = mock.patch.object(modops, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        self.ctx.profile_dir.mkdir()
        self.output = self.mo2 / "mods" / tr.FILL_MOD
        self.write("A", "A.esp", plugin(weap(0x800, "Iron Sword"), weap(0x801, "Steel Sword")))
        self.write("B", "B.esp", plugin(weap(0x800, "Steel Sword")))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        modops.write_json(self.mo2 / "mods" / PATCH_MOD / ".modops-generate.json", {"schema": "modops.conflict-patch-receipt.v1", "mod": PATCH_MOD})
        self.profile(f"+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
    def profile(self, mods, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text(mods, encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")
    def write(self, mod, name, data):
        (self.mo2 / "mods" / mod).mkdir(exist_ok=True)
        (self.mo2 / "mods" / mod / name).write_bytes(data)
    def texts(self, path):
        return {(t[1], t[3]): t[5].rstrip(b"\0").decode() for t in tr.read_plugin_text(Path(path))["texts"]}
    def fills(self, dictionary=None, scan=None):
        return tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"} if dictionary is None else dictionary,
                                 self.base / "out" / tr.FILL_NAME, scan=scan or tr.scan_profile(self.ctx))

    def test_skip_set_fill_order_and_fingerprints(self):
        built = self.fills()
        by_src = {r["source"]: self.texts(r["path"]) for r in built["files"]}
        self.assertEqual(({(0x801, "FULL"): "鋼劍"}, {(0x800, "FULL"): "鐵劍"}, {(0x800, "FULL"): "鋼劍"}, {("a.esp", 0x800)}),
                         (by_src["A.esp"], by_src[PATCH_PLUGIN], by_src["B.esp"], tr.scan_profile(self.ctx).patch_skip))
        scan = tr.scan_profile(self.ctx)
        scan.refill_gaps = [{**next(g for g in scan.gaps if g["plugin"] == PATCH_PLUGIN), "plugin": "A.esp", "parsed": next(i for i, p in enumerate(scan.parsed) if p["name"] == "A.esp")}]
        b_ref = self.fills(scan=scan)
        bs_ref = {r["source"]: self.texts(r["path"]) for r in b_ref["files"]}
        self.assertTrue((0x800, "FULL") not in bs_ref["A.esp"] and b_ref["skipped"]["conflict_patch_wins"] == 1 and bs_ref[PATCH_PLUGIN] == {(0x800, "FULL"): "鐵劍"})
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        by_no = {r["source"]: self.texts(r["path"]) for r in self.fills()["files"]}
        self.assertTrue(by_no["A.esp"] == {(0x800, "FULL"): "鐵劍", (0x801, "FULL"): "鋼劍"} and PATCH_PLUGIN not in by_no)
        self.write("Late", "Late.esp", plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        self.profile(f"+Late\n+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n*Late.esp\n")
        self.assertEqual(set(), tr.scan_profile(self.ctx).patch_skip)
        self.write("Z", "Z.esp", plugin(weap(0x900, "Iron Sword")))
        self.profile(f"+Z\n+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n*Z.esp\n")
        self.assertEqual(["A.esp", "B.esp", "Z.esp", PATCH_PLUGIN], [r["source"] for r in self.fills()["files"]])
        self.profile(f"+{PATCH_MOD}\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
        first = modops.generate_cht_fill(self.ctx)
        rows = [r.lstrip("*") for r in (self.ctx.profile_dir / "plugins.txt").read_text().splitlines()]
        rec = modops.load_json(self.output / ".modops-cht-fill.json")["inputs"]["conflict_patch"]
        self.assertEqual((PATCH_PLUGIN, "ModOps - CHT Fill - ModOps - Conflict Patch.esp", [PATCH_PLUGIN], 1, True),
                         (tr.plugin_header(self.output / first["plugins"][-1])["masters"][-1], first["plugins"][-1], [n for n, _ in rec["plugins"]], rec["records"], modops.generate_cht_fill(self.ctx)["cached"]))
        self.assertTrue(rows.index(PATCH_PLUGIN) < rows.index(first["plugins"][0]) and rows[-len(first["plugins"]):] == first["plugins"])
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), weap(0x801, "Steel Sword"), masters=["A.esp"]))
        sec = modops.generate_cht_fill(self.ctx)
        chg = modops.load_json(self.output / ".modops-cht-fill.json")["inputs"]["conflict_patch"]
        self.assertTrue(not sec["cached"] and chg["records"] == 2 and rec["skip_sha256"] != chg["skip_sha256"] and rec["plugins"] != chg["plugins"]
                        and sec["plugins"] == ["ModOps - CHT Fill - B.esp", "ModOps - CHT Fill - ModOps - Conflict Patch.esp"] and first["plugins"] != sec["plugins"])
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Swore"), masters=["A.esp"]))
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        self.assertEqual({"plugins": [], "records": 0, "skip_sha256": tr.conflict_patch_digest(set())}, modops.load_json(self.output / ".modops-cht-fill.json")["inputs"]["conflict_patch"])
        self.write("A", "A.esp", plugin(weap(0x800, "Zorkblade of Quux"), weap(0x801, "Steel Sword")))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Zorkblade of Quux"), masters=["A.esp"]))
        self.write("ATr", "A.esp", plugin(weap(0x800, "佐克刃之奎"), weap(0x801, "鋼劍")))
        self.profile(f"+{PATCH_MOD}\n+B\n+A\n+ATr\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
        self.assertEqual({(0x800, "FULL"): "佐克刃之奎"}, {r["source"]: self.texts(r["path"]) for r in self.fills(dictionary={})["files"]}.get(PATCH_PLUGIN))
        self.write(PATCH_MOD, ".modops-generate.json", b"{}")
        self.write("Someone's mod", PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        self.profile("+Someone's mod\n+B\n+A\n", f"*A.esp\n*B.esp\n*{PATCH_PLUGIN}\n")
        self.assertEqual(set(), tr.scan_profile(self.ctx).patch_skip)
        rows_fn = lambda fn: [r.lstrip("*") for r in (self.ctx.profile_dir / fn).read_text().splitlines()]
        for initial, expected in ((["A.esp", "B.esp", "ModOps - CHT Fill - A.esp", "ModOps - CHT Fill - B.esp", ff.PLUGIN], ["A.esp", "B.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp", "ModOps - CHT Fill - B.esp", ff.PLUGIN]),
                                  (["A.esp", "ModOps - CHT Fill - A.esp", "B.esp", "C.esp", "ModOps - CHT Fill - B.esp", ff.PLUGIN], ["A.esp", "ModOps - CHT Fill - A.esp", "B.esp", "C.esp", PATCH_PLUGIN, "ModOps - CHT Fill - B.esp", ff.PLUGIN]),
                                  (["A.esp", "B.esp"], ["A.esp", "B.esp", PATCH_PLUGIN]), (["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"], ["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"])):
            self.profile("+B\n+A\n", "".join(f"*{n}\n" for n in initial))
            modops._conflict_patch_rows(self.ctx, [PATCH_PLUGIN])
            self.assertEqual((expected, expected), (rows_fn("plugins.txt"), rows_fn("loadorder.txt")))
        mods = self.mo2 / "mods"
        for names in (["A.esp", "ModOps - CHT Fill - A.esp", PATCH_PLUGIN], ["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"]):
            self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
            like = {"plugin_names": names, "mods_lowest_first": ["A", PATCH_MOD], "game_data": None}
            before, _ = ff.fingerprint(like, mods)
            self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), weap(0x801, "More"), masters=["A.esp"]))
            self.assertNotEqual(before, ff.fingerprint(like, mods)[0])
        like_np = {"plugin_names": ["A.esp", "ModOps - CHT Fill - A.esp", "Late.esp"], "mods_lowest_first": ["A", "Late"], "game_data": None}
        b_np, _ = ff.fingerprint(like_np, mods)
        self.write("Late", "Late.esp", plugin(weap(0x900, "x")))
        self.assertEqual(b_np, ff.fingerprint(like_np, mods)[0])

    def test_patch_won_parent_borrowed_not_reasserted(self):
        u32 = lambda n: struct.pack("<I", n)
        world, cell = record("WRLD", 0x800, [sub("FULL", z("World"))]), record("CELL", 0x801, [sub("FULL", z("Room"))])
        self.write("A", "A.esp", plugin_bytes([group("WRLD", world + group(u32(0x800), cell, 1))]))
        self.write("X", "X.esp", plugin_bytes([group("WRLD", world + group(u32(0x800), cell + group(u32(0x801), group(u32(0x801), record("REFR", 0x01000803, [sub("FULL", z("Marker"))]), 8), 6), 1))], masters=["A.esp"]))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin_bytes([group("WRLD", world)], masters=["A.esp"]))
        modops.write_json(self.mo2 / "mods" / PATCH_MOD / ".modops-generate.json", {"schema": "modops.conflict-patch-receipt.v1", "mod": PATCH_MOD})
        self.profile(f"+{PATCH_MOD}\n+X\n+A\n", f"*A.esp\n*X.esp\n*{PATCH_PLUGIN}\n")
        def kinds(p):
            with open(p, "rb") as f:
                sz = p.stat().st_size
                return {(k.decode(), fid & 0xffffff) for _p, k, _f, fid, _e, _d in iter_records(f, sz, read_tes4(f, sz)["start"]) if fid}
        def run(dictionary):
            built = self.fills(dictionary=dictionary)
            after = tr.scan_profile(self.ctx, extra=[(Path(r["path"]).name, r["path"]) for r in built["files"]])
            return built, {r["source"]: Path(r["path"]) for r in built["files"]}, Path(after.record_winners[("a.esp", 0x800)]).name
        # An untranslated patch-won parent is borrowed verbatim by X's fill and never re-emitted unchanged by the patch fill.
        built, by_src, winner = run({"Marker": "標記"})
        self.assertEqual((["X.esp"], True, tr.FILL_NAME), ([r["source"] for r in built["files"]], ("WRLD", 0x800) in kinds(by_src["X.esp"]), winner))
        built, by_src, winner = run({"Marker": "標記", "World": "世界"})
        self.assertEqual((["X.esp", PATCH_PLUGIN], {("WRLD", 0x800)}, by_src[PATCH_PLUGIN].name, "世界"),
                         ([r["source"] for r in built["files"]], kinds(by_src[PATCH_PLUGIN]), winner, self.texts(by_src["X.esp"]).get((0x800, "FULL"))))
        self.write("X", "X.esp", plugin(weap(0x900, "Marker")))
        self.assertEqual(["X.esp"], [r["source"] for r in self.fills(dictionary={"Marker": "標記"})["files"]])

    def test_conflict_patch_rows_preserves_modlist_position_and_state(self):
        mods = lambda: (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        plugs = lambda fn: (self.ctx.profile_dir / fn).read_text(encoding="utf-8").splitlines()
        for initial, expected, plugins in (
            (["# header", "+A", f"+{PATCH_MOD}", "+B"], ["# header", "+A", f"+{PATCH_MOD}", "+B"], [PATCH_PLUGIN]),
            (["# header", "+A", f"-{PATCH_MOD}", "+B"], ["# header", "+A", f"-{PATCH_MOD}", "+B"], [PATCH_PLUGIN]),
            (["# header", "+A", f"+{PATCH_MOD}", "+B", f"-{PATCH_MOD}"], ["# header", "+A", f"+{PATCH_MOD}", "+B"], [PATCH_PLUGIN]),
            (["# comment", "+A", "+B"], ["# comment", f"+{PATCH_MOD}", "+A", "+B"], [PATCH_PLUGIN]),
            (["# header", "+A", f"+{PATCH_MOD}", "+B"], ["# header", "+A", "+B"], []),
        ):
            self.profile("\n".join(initial) + "\n", f"*A.esp\n*{PATCH_PLUGIN}\n")
            modops._conflict_patch_rows(self.ctx, plugins)
            self.assertEqual(expected, mods())
            if plugins and f"+{PATCH_MOD}" in expected:
                self.assertIn(f"*{PATCH_PLUGIN}", plugs("plugins.txt"))
                self.assertIn(PATCH_PLUGIN, plugs("loadorder.txt"))
            else:
                self.assertFalse(any(PATCH_PLUGIN in r for r in plugs("plugins.txt") + plugs("loadorder.txt")))

if __name__ == "__main__":
    unittest.main()
