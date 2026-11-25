"""P3-T12b-5: final winner and fill order of the conflict patch.

For every record the conflict patch writes, the final winner is the patch, the patch's own CHT fill
or Face Forward. The fill of any other plugin skips such a record, the patch's fill loads after every
other fill, the fill fingerprint covers the patch and its skip set, and the patch loads before the
last fill so Face Forward's fingerprint covers it.
"""
import json
import struct
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_faceforward as ff
import modops_translate as tr
from test_smoke_translate import group, plugin_bytes, record, sub, z

PATCH_MOD = "ModOps - Conflict Patch"
PATCH_PLUGIN = "ModOps - Conflict Patch.esp"


def weap(form_id, text):
    return record("WEAP", form_id, [sub("EDID", z("Id%X" % (form_id & 0xffffff))), sub("FULL", z(text))])


def plugin(*records, masters=()):
    return plugin_bytes([group("WEAP", b"".join(records))], masters=masters)


class Env(FakeMO2):
    """A.esp owns 0x800 and 0x801, B.esp owns its own 0x800; the patch overrides A.esp 0x800."""

    def setUp(self):
        super().setUp()
        self.root = self.base / "root"
        (self.root / "config").mkdir(parents=True)
        (self.root / "config" / "cht-dictionary.json").write_text(
            json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}, ensure_ascii=False),
            encoding="utf-8")
        patch = mock.patch.object(modops, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)
        self.ctx.profile_dir.mkdir()
        self.output = self.mo2 / "mods" / tr.FILL_MOD
        self.write("A", "A.esp", plugin(weap(0x800, "Iron Sword"), weap(0x801, "Steel Sword")))
        self.write("B", "B.esp", plugin(weap(0x800, "Steel Sword")))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        modops.write_json(self.mo2 / "mods" / PATCH_MOD / ".modops-generate.json",
                          {"schema": "modops.conflict-patch-receipt.v1", "mod": PATCH_MOD})
        self.profile("+%s\n+B\n+A\n" % PATCH_MOD, "*A.esp\n*B.esp\n*%s\n" % PATCH_PLUGIN)

    def profile(self, mods, plugins):
        (self.ctx.profile_dir / "modlist.txt").write_text(mods, encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(plugins, encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(plugins.replace("*", ""), encoding="utf-8")

    def receipt(self):
        return modops.load_json(self.output / ".modops-cht-fill.json")

    def write(self, mod, name, data):
        folder = self.mo2 / "mods" / mod
        folder.mkdir(exist_ok=True)
        (folder / name).write_bytes(data)

    def texts(self, path):
        return {(t[1], t[3]): t[5].rstrip(b"\0").decode() for t in tr.read_plugin_text(Path(path))["texts"]}

    def fills(self, dictionary=None, scan=None):
        dictionary = dictionary or {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}
        return tr.build_cht_fill(self.ctx, dictionary, self.base / "out" / tr.FILL_NAME,
                                 scan=scan or tr.scan_profile(self.ctx))


class SkipSet(Env, unittest.TestCase):
    def test_the_fill_of_the_losing_plugin_skips_a_record_the_patch_wins(self):
        built = self.fills()
        by_source = {row["source"]: self.texts(row["path"]) for row in built["files"]}
        self.assertEqual({(0x801, "FULL"): "鋼劍"}, by_source["A.esp"])
        self.assertEqual({(0x800, "FULL"): "鐵劍"}, by_source[PATCH_PLUGIN])
        self.assertEqual({(0x800, "FULL"): "鋼劍"}, by_source["B.esp"])

    def test_without_the_patch_the_losing_plugin_fills_the_record(self):
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        built = self.fills()
        by_source = {row["source"]: self.texts(row["path"]) for row in built["files"]}
        self.assertEqual({(0x800, "FULL"): "鐵劍", (0x801, "FULL"): "鋼劍"}, by_source["A.esp"])
        self.assertNotIn(PATCH_PLUGIN, by_source)

    def test_the_skip_set_names_exactly_the_records_the_patch_wins(self):
        scan = tr.scan_profile(self.ctx)
        self.assertEqual({("a.esp", 0x800)}, scan.patch_skip)

    def test_a_plugin_after_the_patch_wins_its_record_back(self):
        self.write("Late", "Late.esp", plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        self.profile("+Late\n+%s\n+B\n+A\n" % PATCH_MOD,
                     "*A.esp\n*B.esp\n*%s\n*Late.esp\n" % PATCH_PLUGIN)
        self.assertEqual(set(), tr.scan_profile(self.ctx).patch_skip)

    def test_a_stale_refill_copy_of_a_patch_record_is_skipped(self):
        scan = tr.scan_profile(self.ctx)
        position = next(i for i, p in enumerate(scan.parsed) if p["name"] == "A.esp")
        gap = next(g for g in scan.gaps if g["plugin"] == PATCH_PLUGIN)
        scan.refill_gaps = [{**gap, "plugin": "A.esp", "parsed": position}]
        built = self.fills(scan=scan)
        by_source = {row["source"]: self.texts(row["path"]) for row in built["files"]}
        self.assertNotIn((0x800, "FULL"), by_source["A.esp"])
        self.assertEqual(1, built["skipped"]["conflict_patch_wins"])
        self.assertEqual({(0x800, "FULL"): "鐵劍"}, by_source[PATCH_PLUGIN])

    def test_a_not_owned_patch_name_is_no_patch(self):
        self.write(PATCH_MOD, ".modops-generate.json", b"{}")
        other = self.mo2 / "mods" / "Someone's mod"
        other.mkdir()
        (other / PATCH_PLUGIN).write_bytes(plugin(weap(0x800, "Iron Sword"), masters=["A.esp"]))
        self.profile("+Someone's mod\n+B\n+A\n", "*A.esp\n*B.esp\n*%s\n" % PATCH_PLUGIN)
        self.assertEqual(set(), tr.scan_profile(self.ctx).patch_skip)


class PatchFill(Env, unittest.TestCase):
    def test_the_patch_fill_loads_after_every_other_fill(self):
        # Z.esp loads after the patch, and its own fill must still come before the patch's fill.
        self.write("Z", "Z.esp", plugin(weap(0x900, "Iron Sword")))
        self.profile("+Z\n+%s\n+B\n+A\n" % PATCH_MOD,
                     "*A.esp\n*B.esp\n*%s\n*Z.esp\n" % PATCH_PLUGIN)
        built = self.fills()
        self.assertEqual(["A.esp", "B.esp", "Z.esp", PATCH_PLUGIN], [row["source"] for row in built["files"]])

    def test_the_patch_fill_takes_the_translated_source_when_the_dictionary_lacks_the_text(self):
        # The base copy of A.esp is English, an older translation mod ships the Chinese names.
        self.write("A", "A.esp", plugin(weap(0x800, "Zorkblade of Quux"), weap(0x801, "Steel Sword")))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Zorkblade of Quux"), masters=["A.esp"]))
        self.write("ATr", "A.esp", plugin(weap(0x800, "佐克刃之奎"), weap(0x801, "鋼劍")))
        self.profile("+%s\n+B\n+A\n+ATr\n" % PATCH_MOD, "*A.esp\n*B.esp\n*%s\n" % PATCH_PLUGIN)
        built = self.fills(dictionary={})
        by_source = {row["source"]: self.texts(row["path"]) for row in built["files"]}
        self.assertEqual({(0x800, "FULL"): "佐克刃之奎"}, by_source.get(PATCH_PLUGIN))

    def test_generate_places_the_patch_fill_last_and_cached_run_keeps_it(self):
        first = modops.generate_cht_fill(self.ctx)
        self.assertEqual(PATCH_PLUGIN, tr.plugin_header(self.output / first["plugins"][-1])["masters"][-1])
        self.assertEqual("ModOps - CHT Fill - ModOps - Conflict Patch.esp", first["plugins"][-1])
        rows = [r.lstrip("*") for r in (self.ctx.profile_dir / "plugins.txt").read_text().splitlines()]
        self.assertLess(rows.index(PATCH_PLUGIN), rows.index(first["plugins"][0]))
        self.assertEqual(first["plugins"], rows[-len(first["plugins"]):])
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])


class ParentCopies(Env, unittest.TestCase):
    """A fill that carries a child of a worldspace the patch wins copies that worldspace as a parent."""

    def setUp(self):
        super().setUp()
        u32 = lambda n: struct.pack("<I", n)
        self.world_a = record("WRLD", 0x800, [sub("FULL", z("World"))])
        cell = record("CELL", 0x801, [sub("FULL", z("Room"))])
        marker = record("REFR", 0x802, [sub("FULL", z("Marker"))])
        self.write("A", "A.esp", plugin_bytes([group("WRLD", self.world_a + group(u32(0x800), cell, 1))]))
        # X.esp adds a map marker under A's cell: the worldspace and the cell are its parents.
        child = record("REFR", 0x01000803, [sub("FULL", z("Marker"))])
        world = record("WRLD", 0x00000800, [sub("FULL", z("World"))])
        room = record("CELL", 0x00000801, [sub("FULL", z("Room"))])
        self.write("X", "X.esp", plugin_bytes([group("WRLD", world + group(
            u32(0x800), room + group(u32(0x801), group(u32(0x801), child, 8), 6), 1))], masters=["A.esp"]))
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin_bytes(
            [group("WRLD", record("WRLD", 0x00000800, [sub("FULL", z("World"))]))], masters=["A.esp"]))
        self.profile("+%s\n+X\n+A\n" % PATCH_MOD, "*A.esp\n*X.esp\n*%s\n" % PATCH_PLUGIN)

    def kinds(self, path):
        from modops_conflicts import iter_records, read_tes4
        with open(path, "rb") as f:
            size = path.stat().st_size
            return {(kind.decode(), fid & 0xffffff) for _p, kind, _f, fid, _e, _d in
                    iter_records(f, size, read_tes4(f, size)["start"]) if fid}

    def test_the_patch_fill_reasserts_the_record_another_fill_copied_as_a_parent(self):
        built = self.fills(dictionary={"Marker": "標記"})
        by_source = {row["source"]: Path(row["path"]) for row in built["files"]}
        self.assertEqual(["X.esp", PATCH_PLUGIN], [row["source"] for row in built["files"]])
        self.assertIn(("WRLD", 0x800), self.kinds(by_source["X.esp"]))   # the parent copy
        self.assertEqual({("WRLD", 0x800)}, self.kinds(by_source[PATCH_PLUGIN]))
        names = [Path(row["path"]).name for row in built["files"]]
        after = tr.scan_profile(self.ctx, extra=[(Path(row["path"]).name, row["path"]) for row in built["files"]])
        winner = after.record_winners[("a.esp", 0x800)]
        self.assertEqual(names[-1], Path(winner).name)

    def test_a_failed_reassert_fails_the_fill_step(self):
        real = tr._fill_one

        def broken(plugin, items, winners, **kw):
            result = real(plugin, items, winners, **kw)
            if kw.get("force"):
                result["keys"] = set()
            return result
        with mock.patch.object(tr, "_fill_one", broken):
            with self.assertRaises(ValueError) as caught:
                self.fills(dictionary={"Marker": "標記"})
        self.assertIn("could not re-assert", str(caught.exception))

    def test_without_a_forced_record_the_patch_has_no_fill(self):
        self.write("X", "X.esp", plugin(weap(0x900, "Marker")))
        built = self.fills(dictionary={"Marker": "標記"})
        self.assertEqual(["X.esp"], [row["source"] for row in built["files"]])


class Fingerprint(Env, unittest.TestCase):
    def test_a_patch_change_rebuilds_the_fills_and_the_skip_set_is_recorded(self):
        first = modops.generate_cht_fill(self.ctx)
        recorded = self.receipt()["inputs"]["conflict_patch"]
        self.assertEqual([PATCH_PLUGIN], [name for name, _sha in recorded["plugins"]])
        self.assertEqual(1, recorded["records"])
        self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
        # The patch now also wins 0x801: a new skip set and a new plugin hash.
        self.write(PATCH_MOD, PATCH_PLUGIN,
                   plugin(weap(0x800, "Iron Sword"), weap(0x801, "Steel Sword"), masters=["A.esp"]))
        second = modops.generate_cht_fill(self.ctx)
        self.assertFalse(second["cached"])
        changed = self.receipt()["inputs"]["conflict_patch"]
        self.assertEqual(2, changed["records"])
        self.assertNotEqual(recorded["skip_sha256"], changed["skip_sha256"])
        self.assertNotEqual(recorded["plugins"], changed["plugins"])
        self.assertEqual(["ModOps - CHT Fill - B.esp", "ModOps - CHT Fill - ModOps - Conflict Patch.esp"],
                         second["plugins"])
        self.assertNotEqual(first["plugins"], second["plugins"])

    def test_a_same_size_patch_change_with_the_same_records_rebuilds(self):
        modops.generate_cht_fill(self.ctx)
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Swore"), masters=["A.esp"]))
        self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])

    def test_inputs_are_empty_without_a_patch(self):
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        modops.generate_cht_fill(self.ctx)
        self.assertEqual({"plugins": [], "records": 0, "skip_sha256": tr.conflict_patch_digest(set())},
                         self.receipt()["inputs"]["conflict_patch"])


class LoadOrder(Env, unittest.TestCase):
    def rows(self, filename):
        return [r.lstrip("*") for r in (self.ctx.profile_dir / filename).read_text().splitlines()]

    def test_the_patch_rows_go_before_the_first_fill_and_face_forward(self):
        fills = ["ModOps - CHT Fill - A.esp", "ModOps - CHT Fill - B.esp"]
        text = "".join("*%s\n" % n for n in ["A.esp", "B.esp", *fills, ff.PLUGIN])
        self.profile("+B\n+A\n", text)
        modops._conflict_patch_rows(self.ctx, [PATCH_PLUGIN])
        for filename in ("plugins.txt", "loadorder.txt"):
            self.assertEqual(["A.esp", "B.esp", PATCH_PLUGIN, *fills, ff.PLUGIN], self.rows(filename))
        self.assertIn("*" + PATCH_PLUGIN, (self.ctx.profile_dir / "plugins.txt").read_text().splitlines())

    def test_a_fill_moved_among_ordinary_plugins_does_not_pull_the_patch_forward(self):
        text = "".join("*%s\n" % n for n in ["A.esp", "ModOps - CHT Fill - A.esp", "B.esp", "C.esp",
                                              "ModOps - CHT Fill - B.esp", ff.PLUGIN])
        self.profile("+B\n+A\n", text)
        modops._conflict_patch_rows(self.ctx, [PATCH_PLUGIN])
        for filename in ("plugins.txt", "loadorder.txt"):
            self.assertEqual(["A.esp", "ModOps - CHT Fill - A.esp", "B.esp", "C.esp", PATCH_PLUGIN,
                              "ModOps - CHT Fill - B.esp", ff.PLUGIN], self.rows(filename))

    def test_the_patch_goes_last_when_there_is_no_fill_yet(self):
        self.profile("+B\n+A\n", "*A.esp\n*B.esp\n")
        modops._conflict_patch_rows(self.ctx, [PATCH_PLUGIN])
        self.assertEqual(["A.esp", "B.esp", PATCH_PLUGIN], self.rows("plugins.txt"))

    def test_a_rebuilt_patch_keeps_its_place_before_the_fills(self):
        fills = ["ModOps - CHT Fill - A.esp"]
        self.profile("+B\n+A\n", "".join("*%s\n" % n for n in ["A.esp", PATCH_PLUGIN, *fills]))
        modops._conflict_patch_rows(self.ctx, [PATCH_PLUGIN])
        self.assertEqual(["A.esp", PATCH_PLUGIN, *fills], self.rows("plugins.txt"))

    def test_face_forward_fingerprint_covers_a_patch_part_after_the_last_fill(self):
        mods = self.mo2 / "mods"
        names = ["A.esp", "ModOps - CHT Fill - A.esp", PATCH_PLUGIN]
        like = {"plugin_names": names, "mods_lowest_first": ["A", PATCH_MOD], "game_data": None}
        before, _ = ff.fingerprint(like, mods)
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), weap(0x801, "More"),
                                                   masters=["A.esp"]))
        after, _ = ff.fingerprint(like, mods)
        self.assertNotEqual(before, after)

    def test_face_forward_fingerprint_changes_with_the_patch_before_the_last_fill(self):
        mods = self.mo2 / "mods"
        names = ["A.esp", PATCH_PLUGIN, "ModOps - CHT Fill - A.esp"]
        like = {"plugin_names": names, "mods_lowest_first": ["A", PATCH_MOD], "game_data": None}
        before, _ = ff.fingerprint(like, mods)
        self.write(PATCH_MOD, PATCH_PLUGIN, plugin(weap(0x800, "Iron Sword"), weap(0x801, "More"),
                                                   masters=["A.esp"]))
        self.assertNotEqual(before, ff.fingerprint(like, mods)[0])

    def test_a_plugin_that_is_no_patch_after_the_last_fill_is_no_input(self):
        mods = self.mo2 / "mods"
        names = ["A.esp", "ModOps - CHT Fill - A.esp", "Late.esp"]
        like = {"plugin_names": names, "mods_lowest_first": ["A", "Late"], "game_data": None}
        before, _ = ff.fingerprint(like, mods)
        self.write("Late", "Late.esp", plugin(weap(0x900, "x")))
        self.assertEqual(before, ff.fingerprint(like, mods)[0])


if __name__ == "__main__":
    unittest.main()
