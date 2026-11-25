"""P3-T11 leveled-list merge rules, now written into "ModOps - Conflict Patch.esp" (T12g); offline fixtures."""
import struct
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_conflicts as conflicts
import modops_conflict_patch as cp
import modops_leveled as lv
import modops_translate as tr
import test_smoke_translate as _x

SKY = "Skyrim.esm"
BASE_FORM = 0x000800


def lvlo(level, form_id, count=1):
    return _x.sub("LVLO", struct.pack("<HHIHBB", level, 0, form_id, count, 0, 0))


def lvli(form_id, entries, chance=0, flags=0, lvlg=None, edid="TestList"):
    """entries: [(level, FormID in the owning plugin's space, count)]."""
    subs = [_x.sub("EDID", _x.z(edid)), _x.sub("LVLD", bytes([chance])), _x.sub("LVLF", b"\x01")]
    if lvlg is not None:
        subs.append(_x.sub("LVLG", struct.pack("<I", lvlg)))
    subs.append(_x.sub("LLCT", bytes([len(entries)])))
    subs.extend(lvlo(*e) for e in entries)
    return _x.record("LVLI", form_id, subs, flags=flags)


def plugin(records, masters=()):
    return _x.plugin_bytes([_x.group("LVLI", b"".join(records))], masters=masters)


class Env(FakeMO2):
    def mod(self, name, plugins):
        for file, data in plugins.items():
            path = self.mo2 / "mods" / name / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def game_plugin(self, name, data):
        (self.game / "Data" / name).write_bytes(data)

    def profile(self, mods_high_first, plugins):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "# header\n" + "".join(f"+{m}\n" for m in mods_high_first), encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "# header\n" + "".join(f"*{p}\n" for p in plugins), encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text(
            "".join(f"{p}\n" for p in plugins), encoding="utf-8")

    def plan(self, mods_high_first, plugins):
        self.profile(mods_high_first, plugins)
        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order([SKY, *plugins], visible)
        return lv.analyse(order, visible), order, visible

    def two_mods(self, base, a_entries, b_entries, a_masters=(SKY,), b_masters=(SKY,), **kw):
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, base)]))
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, a_entries)], a_masters)})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, b_entries, **kw)], b_masters)})


class Merge(Env, unittest.TestCase):
    def test_add_from_two_mods_merges(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky + [(3, 0x000902, 2)], chance=25)
        result, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertEqual(1, len(result["plan"]))
        row = result["plan"][0]
        self.assertEqual("B.esp", row["winner"])
        self.assertEqual({"A.esp": 1}, row["added_by"])
        data, info = lv.build_plugin(result["plan"], order, visible)
        out = self.base / "merge.esp"
        out.write_bytes(data)
        parsed = lv.validate_plugin(out, 1, order, visible)
        record = parsed["lists"][("skyrim.esm", BASE_FORM)]
        keys = [tuple(e[:3]) for e in record["entries"]]
        self.assertEqual([(("skyrim.esm", 0x900), 1, 1), (("skyrim.esm", 0x901), 2, 1),
                          (("skyrim.esm", 0x902), 3, 2)], keys)  # sorted by level
        lvld = dict(record["subs"])[b"LVLD"]
        self.assertEqual(bytes([25]), lvld)  # the winner's chance is kept
        self.assertEqual(["Skyrim.esm"], info["masters"])

    def test_deletion_is_not_applied(self):
        sky = [(1, 0x000900, 1), (1, 0x000901, 1)]
        # A deletes 0x901 and adds 0x902; B (the winner) keeps 0x901 and adds 0x903.
        self.two_mods(sky, [(1, 0x000900, 1), (1, 0x000902, 1)], sky + [(1, 0x000903, 1)])
        result, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        refs = {e[0][1] for e in result["plan"][0]["entries"]}
        self.assertEqual({0x900, 0x901, 0x902, 0x903}, refs)

    def test_no_row_when_winner_already_has_everything(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky + [(2, 0x000901, 1)])
        result, _o, _v = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertEqual([], result["plan"])

    def test_single_override_is_not_a_conflict(self):
        sky = [(1, 0x000900, 1)]
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, sky + [(2, 0x000901, 1)])], [SKY])})
        result, _o, _v = self.plan(["ModA"], ["A.esp"])
        self.assertEqual([], result["plan"])

    def test_cap_of_255_keeps_winner_list(self):
        sky = [(1, 0x001000 + i, 1) for i in range(250)]
        self.two_mods(sky, sky + [(1, 0x002000 + i, 1) for i in range(4)],
                      sky + [(1, 0x003000 + i, 1) for i in range(4)])
        result, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertEqual([], result["plan"])
        self.assertEqual(1, len(result["skipped"]))
        self.assertIn("258 entries", result["skipped"][0]["reason"])
        self.assertEqual(0, lv.summarize(result)["records"])
        self.assertEqual(1, lv.summarize(result)["skipped"])

    def test_exactly_255_is_written(self):
        sky = [(1, 0x001000 + i, 1) for i in range(250)]
        self.two_mods(sky, sky + [(1, 0x002000 + i, 1) for i in range(2)],
                      sky + [(1, 0x003000 + i, 1) for i in range(3)])
        result, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertEqual(255, len(result["plan"][0]["entries"]))
        data, info = lv.build_plugin(result["plan"], order, visible)
        out = self.base / "merge.esp"
        out.write_bytes(data)
        lv.validate_plugin(out, 1, order, visible)

    def test_formid_master_remapping(self):
        """A's entry is a record of Extra.esp (A master index 1); B has no such master and the
        patch must put Extra.esp at its own master index."""
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, [(1, 0x000900, 1)])]))
        self.mod("Extra", {"Extra.esp": plugin([lvli(0x000A00, [])], [SKY])})
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, [(1, 0x000900, 1), (4, 0x01000A00, 3)])],
                                         [SKY, "Extra.esp"])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, [(1, 0x000900, 1), (2, 0x000901, 1)])],
                                         [SKY])})
        result, order, visible = self.plan(["ModB", "ModA", "Extra"], ["Extra.esp", "A.esp", "B.esp"])
        data, info = lv.build_plugin(result["plan"], order, visible)
        self.assertEqual([SKY, "Extra.esp"], info["masters"])
        out = self.base / "merge.esp"
        out.write_bytes(data)
        parsed = lv.validate_plugin(out, 1, order, visible)
        entries = parsed["lists"][("skyrim.esm", BASE_FORM)]["entries"]
        self.assertIn((("extra.esp", 0xA00), 4, 3), [tuple(e[:3]) for e in entries])
        # The raw FormID in the file uses the patch's own master index (Extra.esp is index 1).
        body = data[data.index(b"LVLI"):]
        self.assertIn(struct.pack("<HHIHBB", 4, 0, 0x01000A00, 3, 0, 0), body)

    def test_written_record_header_is_remapped_and_uncompressed(self):
        sky = [(1, 0x000900, 1)]
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, sky + [(2, 0x000901, 1)])], [SKY])})
        compressed = _x.record("LVLI", BASE_FORM, [_x.sub("EDID", _x.z("L")), _x.sub("LVLD", b"\0"),
                                                  _x.sub("LLCT", b"\x01"), lvlo(1, 0x000900)],
                               compress=True)
        self.mod("ModB", {"B.esp": _x.plugin_bytes([_x.group("LVLI", compressed)], masters=[SKY])})
        result, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        data, _info = lv.build_plugin(result["plan"], order, visible)
        record = data[data.index(b"GRUP") + 24:]
        flags, form_id = struct.unpack_from("<II", record, 8)
        self.assertEqual(0, flags & 0x00040000)
        self.assertEqual(BASE_FORM, form_id)


class Semantics(Env, unittest.TestCase):
    def test_contributor_that_is_a_master_of_a_later_overrider_is_skipped(self):
        sky = [(1, 0x000900, 1)]
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        self.mod("ModA", {"A.esp": plugin([lvli(BASE_FORM, sky + [(2, 0x000901, 1)])], [SKY])})
        # B has A as a master and removed A's entry on purpose; C adds its own entry.
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY, "A.esp"])})
        self.mod("ModC", {"C.esp": plugin([lvli(BASE_FORM, sky + [(3, 0x000902, 1)])], [SKY])})
        result, _o, _v = self.plan(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])
        self.assertEqual([], result["plan"])  # A's addition is not re-added over B's choice
        # With no later overrider mastering A, the entry is carried.
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY])})
        result, _o, _v = self.plan(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])
        self.assertIn(0x901, {e[0][1] for e in result["plan"][0]["entries"]})

    def test_relevel_of_a_base_entry_is_not_an_addition(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, [(3, 0x000900, 1), (2, 0x000901, 1)], sky + [(2, 0x000902, 1)])
        result, _o, _v = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        entries = [tuple(e[:3]) for e in result["plan"][0]["entries"]]
        self.assertNotIn((("skyrim.esm", 0x900), 3, 1), entries)
        self.assertIn((("skyrim.esm", 0x901), 2, 1), entries)

    def test_merged_list_is_stably_sorted_by_level(self):
        sky = [(5, 0x000900, 1), (1, 0x000901, 1), (1, 0x000902, 1)]
        self.two_mods(sky, sky + [(3, 0x000903, 1), (1, 0x000904, 1)], sky)
        result, _o, _v = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        entries = result["plan"][0]["entries"]
        self.assertEqual([1, 1, 1, 3, 5], [e[1] for e in entries])
        self.assertEqual([0x901, 0x902, 0x904], [e[0][1] for e in entries[:3]])

    def test_lvlo_padding_bytes_are_preserved(self):
        sky = [(1, 0x000900, 1)]
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        odd = _x.sub("LVLO", struct.pack("<HHIHBB", 2, 0x1234, 0x000901, 1, 0x56, 0x78))
        a = _x.record("LVLI", BASE_FORM, [_x.sub("EDID", _x.z("L")), _x.sub("LLCT", b""),
                                          lvlo(1, 0x000900), odd])
        self.mod("ModA", {"A.esp": _x.plugin_bytes([_x.group("LVLI", a)], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky)], [SKY])})
        result, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        data, _i = lv.build_plugin(result["plan"], order, visible)
        self.assertIn(struct.pack("<HHIHBB", 2, 0x1234, 0x000901, 1, 0x56, 0x78), data)

    def test_coed_and_lvln_mods_records_fail_closed(self):
        sky = [(1, 0x000900, 1)]
        self.game_plugin(SKY, plugin([lvli(BASE_FORM, sky)]))
        coed = _x.sub("COED", struct.pack("<III", 0x000900, 0, 0))
        a = _x.record("LVLI", BASE_FORM, [_x.sub("EDID", _x.z("L")), _x.sub("LLCT", b""),
                                          lvlo(1, 0x000900), lvlo(2, 0x000901), coed])
        self.mod("ModA", {"A.esp": _x.plugin_bytes([_x.group("LVLI", a)], masters=[SKY])})
        self.mod("ModB", {"B.esp": plugin([lvli(BASE_FORM, sky + [(3, 0x000902, 1)])], [SKY])})
        result, _o, _v = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.assertEqual([], result["plan"])
        self.assertIn("COED", result["skipped"][0]["reason"])
        mods = _x.record("LVLN", 0x000800, [_x.sub("EDID", _x.z("N")), _x.sub("MODS", bytes(8))])
        self.mod("ModA", {"A.esp": _x.plugin_bytes([_x.group("LVLN", mods)], masters=[SKY])})
        self.assertTrue(lv.read_lists(self.mo2 / "mods" / "ModA" / "A.esp")["lists"][("skyrim.esm", 0x800)]["problems"])

    def test_same_size_plugin_update_changes_fingerprint(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky + [(3, 0x000902, 1)])
        _r, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        first = lv.fingerprint(order, visible)
        path = visible["a.esp"]["path"]
        data = path.read_bytes().replace(struct.pack("<I", 0x000901), struct.pack("<I", 0x000903))
        path.write_bytes(data)
        self.assertNotEqual(first, lv.fingerprint(order, visible))
        cache = {}
        self.assertEqual(lv.fingerprint(order, visible, cache=cache), lv.fingerprint(order, visible, cache=cache))
        self.assertEqual(3, len(cache))


class InputSet(Env, unittest.TestCase):
    def test_analyse_skips_generated_modops_plugins(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky)
        self.mod("Gen", {"ModOps - Face Forward.esp": plugin([lvli(BASE_FORM, sky + [(4, 0x000905, 1)])], [SKY])})
        result, _o, _v = self.plan(["Gen", "ModB", "ModA"], ["A.esp", "B.esp", "ModOps - Face Forward.esp"])
        self.assertEqual(1, len(result["plan"]))
        self.assertEqual("B.esp", result["plan"][0]["winner"])

    def test_hash_cache_drops_missing_paths(self):
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky, sky)
        _r, order, visible = self.plan(["ModB", "ModA"], ["A.esp", "B.esp"])
        cache = {"X:/gone.esp": [1, 2, "abc"]}
        lv.fingerprint(order, visible, cache=cache)
        self.assertNotIn("X:/gone.esp", cache)
        self.assertEqual(3, len(cache))


class Generation(Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        sky = [(1, 0x000900, 1)]
        self.two_mods(sky, sky + [(2, 0x000901, 1)], sky + [(3, 0x000902, 1)])
        self.profile(["ModB", "ModA"], ["A.esp", "B.esp"])
        self.target = self.mo2 / "mods" / cp.MOD_NAME / cp.OUTPUT_NAME

    def run_merge(self):
        with mock.patch.object(modops, "BASE_MASTERS", (SKY,)):
            return modops.generate_conflict_patch(self.ctx)

    def test_generate_registers_rows_and_owner(self):
        self.assertEqual("GENERATED", self.run_merge()["status"])
        self.assertTrue(self.target.is_file())
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual("*" + cp.OUTPUT_NAME, plugins[-1])
        self.assertEqual(cp.OUTPUT_NAME, (self.ctx.profile_dir / "loadorder.txt")
                         .read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual("+" + cp.MOD_NAME, (self.ctx.profile_dir / "modlist.txt")
                         .read_text(encoding="utf-8").splitlines()[1])
        owners = conflicts.generator_owners(self.mo2 / "mods")
        self.assertIn(cp.MOD_NAME, owners[cp.OUTPUT_NAME.casefold()])
        self.assertEqual([], conflicts.generator_ownership_problems(
            self.mo2, conflicts.ordered_mods(self.ctx.profile_dir)))

    def test_unchanged_fingerprint_does_not_rerun(self):
        self.assertEqual("GENERATED", self.run_merge()["status"])
        before = self.target.read_bytes()
        with mock.patch.object(cp, "run", side_effect=AssertionError("must not rerun")):
            self.assertEqual("CURRENT", self.run_merge()["status"])
        self.assertEqual(before, self.target.read_bytes())
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(1, sum(p.lstrip("*") == cp.OUTPUT_NAME for p in plugins))

    def test_generated_plugins_after_the_merge_do_not_trigger_a_rebuild(self):
        self.assertEqual("GENERATED", self.run_merge()["status"])
        for name in ("ModOps - CHT Fill.esp", "ModOps - Face Forward.esp", "ModOps - CHT Lstring Repair.esp"):
            self.mod(name[:-4], {name: plugin([])})
        rows = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8")
        names = ("ModOps - CHT Fill.esp", "ModOps - Face Forward.esp", "ModOps - CHT Lstring Repair.esp")
        extra = "".join(f"*{n}" + chr(10) for n in names)
        (self.ctx.profile_dir / "plugins.txt").write_text(rows + extra, encoding="utf-8")
        modlist = self.ctx.profile_dir / "modlist.txt"
        modlist.write_text(modlist.read_text(encoding="utf-8")
                           + "".join("+" + n[:-4] + chr(10) for n in names), encoding="utf-8")
        with mock.patch.object(cp, "run", side_effect=AssertionError("must not rerun")):
            self.assertEqual("CURRENT", self.run_merge()["status"])

    def test_changed_plugin_set_reruns(self):
        self.run_merge()
        self.mod("ModC", {"C.esp": plugin([lvli(BASE_FORM, [(1, 0x000900, 1), (5, 0x000903, 1)])], [SKY])})
        self.profile(["ModC", "ModB", "ModA"], ["A.esp", "B.esp", "C.esp"])
        self.assertEqual("GENERATED", self.run_merge()["status"])
        # C wins and lacks A's and B's additions: the new plan has three overriders.
        parsed = lv.read_lists(self.target)
        entries = parsed["lists"][("skyrim.esm", BASE_FORM)]["entries"]
        self.assertEqual({0x900, 0x901, 0x902, 0x903}, {e[0][1] for e in entries})

    def test_scale_switch_off_retires_output(self):
        self.run_merge()
        self.ctx.catalogue.write_text('{"entries": [], "scale": {"conflict_patch": false}}',
                                      encoding="utf-8")
        self.assertEqual("DISABLED", self.run_merge()["status"])
        self.assertFalse((self.mo2 / "mods" / cp.MOD_NAME).exists())
        self.assertNotIn(cp.OUTPUT_NAME, (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8"))

    def test_foreign_folder_is_not_overwritten(self):
        folder = self.mo2 / "mods" / cp.MOD_NAME
        folder.mkdir(parents=True)
        (folder / "other.esp").write_bytes(b"x")
        with self.assertRaises(modops.ModopsError):
            self.run_merge()
        self.assertTrue((folder / "other.esp").is_file())

    def test_go_wrapper_never_raises(self):
        with mock.patch.object(modops, "generate_conflict_patch", side_effect=ValueError("boom")):
            self.assertEqual("FAILED", modops.go_conflict_patch(self.ctx)["status"])


if __name__ == "__main__":
    unittest.main()
