"""T40: localized-flag plugins with inline lstrings (and the reverse) are detected and repaired."""
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2  # noqa: E402  (also puts tools/ on sys.path)

import modops  # noqa: E402
import modops_lstring as ls  # noqa: E402

NAME = "賈斯汀"  # three CJK characters


def sub(tag, payload):
    return tag + struct.pack("<H", len(payload)) + payload


def record(kind, form_id, subs, flags=0, compress=False):
    body = b"".join(subs)
    if compress:
        flags |= 0x00040000
        body = struct.pack("<I", len(body)) + zlib.compress(body)
    return kind + struct.pack("<IIIIHH", len(body), flags, form_id, 0, 44, 0) + body


def group(label, records):
    inner = b"".join(records)
    return (b"GRUP" + struct.pack("<I", 24 + len(inner)) + label
            + struct.pack("<IHHHH", 0, 0, 0, 0, 0) + inner)


def plugin(localized, groups):
    body = sub(b"HEDR", struct.pack("<fII", 1.7, 0, 0x800))
    return (b"TES4" + struct.pack("<IIIIHH", len(body), 0x80 if localized else 0, 0, 0, 44, 0)
            + body + b"".join(groups))


def zs(text):
    return text.encode("utf-8") + b"\0"


def sid(n):
    return struct.pack("<I", n)


def table(kind, rows):
    return ls.build_table([(i, ls.encode_entry(kind, t.encode("utf-8"))) for i, t in rows])


def mixed_plugin():
    npc_a = record(b"NPC_", 0x800, [sub(b"EDID", b"A\0"), sub(b"FULL", sid(1))])
    npc_b = record(b"NPC_", 0x801, [sub(b"EDID", b"B\0"), sub(b"FULL", zs(NAME))])
    npc_c = record(b"NPC_", 0x802, [sub(b"EDID", b"C\0"), sub(b"FULL", zs(NAME))], compress=True)
    race = record(b"RACE", 0x803, [sub(b"EDID", b"R\0"), sub(b"FULL", sid(2)),
                                   sub(b"DESC", zs("A long race description."))])
    return plugin(True, [group(b"NPC_", [npc_a, npc_b, npc_c]), group(b"RACE", [race])])


class Scan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, name, data):
        path = self.dir / name
        path.write_bytes(data)
        return path

    def test_mixed_localized_is_detected(self):
        scan = ls.scan_plugin(self.write("m.esp", mixed_plugin()))
        self.assertTrue(scan["localized"])
        self.assertEqual(3, len(scan["inline"]))
        self.assertEqual(2, scan["ids"])
        self.assertEqual("inline_in_localized", ls.classify(scan))

    def test_all_inline_localized(self):
        npc = record(b"NPC_", 0x800, [sub(b"FULL", zs("Abcdef"))])
        scan = ls.scan_plugin(self.write("a.esp", plugin(True, [group(b"NPC_", [npc])])))
        self.assertEqual("all_inline_localized", ls.classify(scan))

    def test_non_localized_with_ids_is_detected(self):
        npc = record(b"NPC_", 0x800, [sub(b"FULL", sid(0x1A2B3C))])
        scan = ls.scan_plugin(self.write("n.esp", plugin(False, [group(b"NPC_", [npc])])))
        self.assertEqual("ids_in_nonlocalized", ls.classify(scan))

    def test_short_cjk_inline_name_is_not_an_id(self):
        npc = record(b"NPC_", 0x800, [sub(b"FULL", zs(NAME[0]))])  # 3 bytes + NUL
        scan = ls.scan_plugin(self.write("c.esp", plugin(False, [group(b"NPC_", [npc])])))
        self.assertEqual("ok", ls.classify(scan))

    def test_clean_plugin_is_ok(self):
        npc = record(b"NPC_", 0x800, [sub(b"FULL", sid(7))])
        scan = ls.scan_plugin(self.write("l.esp", plugin(True, [group(b"NPC_", [npc])])))
        self.assertEqual("ok", ls.classify(scan))

    def test_every_record_type_is_covered(self):
        hdpt = record(b"HDPT", 0x800, [sub(b"FULL", zs("Brow"))])
        scan = ls.scan_plugin(self.write("h.esp", plugin(True, [group(b"HDPT", [hdpt])])))
        self.assertEqual([("HDPT", 0x800, "FULL", zs("Brow"))], scan["inline"])


class Repair(unittest.TestCase):
    def test_clear_flag_when_all_inline(self):
        npc = record(b"NPC_", 0x800, [sub(b"FULL", zs("Abcdef"))])
        data = plugin(True, [group(b"NPC_", [npc])])
        fixed = ls.clear_localized_flag(data)
        self.assertEqual(len(data), len(fixed))
        self.assertEqual(0, struct.unpack_from("<I", fixed, 8)[0] & 0x80)
        self.assertEqual(data[12:], fixed[12:])
        self.assertEqual([], ls.verify_plugin(fixed))

    def test_inline_strings_move_into_tables(self):
        data = mixed_plugin()
        tables = {"strings": ls.table_entries(table("strings", [(1, "Old Name"), (2, "Race")]),
                                              "strings"),
                  "dlstrings": [], "ilstrings": []}
        fixed, new, moved = ls.move_inline_to_tables(data, tables)
        self.assertEqual(3, moved)
        self.assertEqual([], ls.verify_plugin(fixed, new))
        # existing entries and IDs kept; the shared name text got one new ID
        self.assertEqual(tables["strings"], new["strings"][:2])
        self.assertEqual(3, len(new["strings"]))
        self.assertEqual(3, new["strings"][2][0])
        self.assertEqual(NAME.encode(), ls.entry_text("strings", new["strings"][2][1]))
        # DESC goes to the DLSTRINGS table
        self.assertEqual(1, len(new["dlstrings"]))
        self.assertEqual(b"A long race description.",
                         ls.entry_text("dlstrings", new["dlstrings"][0][1]))
        # tables round-trip through the binary format
        self.assertEqual(new["strings"], ls.table_entries(ls.build_table(new["strings"]), "strings"))
        self.assertIn(sid(1), fixed)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "f.esp"
            path.write_bytes(fixed)
            scan = ls.scan_plugin(path)
        self.assertEqual("ok", ls.classify(scan))
        self.assertEqual(5, scan["ids"])


class Tolerance(unittest.TestCase):
    def test_preexisting_unresolved_id_does_not_block_repair(self):
        npc_a = record(b"NPC_", 0x800, [sub(b"FULL", sid(999))])  # not in the table (upstream gap)
        npc_b = record(b"NPC_", 0x801, [sub(b"FULL", zs(NAME))])
        data = plugin(True, [group(b"NPC_", [npc_a, npc_b])])
        tables = {"strings": ls.table_entries(table("strings", [(1, "x")]), "strings"),
                  "dlstrings": [], "ilstrings": []}
        before = ls.unresolved_ids(data, tables)
        self.assertEqual({("strings", 999)}, before)
        fixed, new, _ = ls.move_inline_to_tables(data, tables)
        self.assertNotEqual([], ls.verify_plugin(fixed, new))
        self.assertEqual([], ls.verify_plugin(fixed, new, before))


class ModLevel(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod = self.mo2 / "mods" / "zz - Fake CHT Overlay"
        (self.mod / "Strings").mkdir(parents=True)
        (self.mod / "Fake.esp").write_bytes(mixed_plugin())
        (self.mod / "Strings" / "Fake_English.STRINGS").write_bytes(
            table("strings", [(1, "Old Name"), (2, "Race")]))
        other = self.mo2 / "mods" / "Plain Mod"
        other.mkdir()
        (other / "Plain.esp").write_bytes(mixed_plugin())  # not CHT-owned: left alone
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        modops.write_text(self.profile / "modlist.txt",
                          "# generated\n+zz - Fake CHT Overlay\n+Plain Mod\n")

    def run_repair(self):
        return modops.repair_lstring_defects(self.ctx)

    def lines(self):
        return (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()

    def test_find_defects_limits_scope_and_reports_class(self):
        import modops_conflicts as conflicts
        rows = ls.find_defects(self.mo2, conflicts.ordered_mods(self.profile))
        self.assertEqual(["Fake.esp"], [r["plugin"] for r in rows])
        self.assertEqual("inline_in_localized", rows[0]["class"])

    def test_missing_table_with_ids_is_unrepairable(self):
        import modops_conflicts as conflicts
        (self.mod / "Strings" / "Fake_English.STRINGS").unlink()
        enabled = conflicts.ordered_mods(self.profile)
        rows = ls.find_defects(self.mo2, enabled)
        with self.assertRaises(ls.Unrepairable):
            ls.repair_row(self.mo2, enabled, rows[0])

    def test_go_repairs_through_overlay_snapshot_and_receipt(self):
        before = (self.mod / "Fake.esp").read_bytes()
        report = self.run_repair()
        self.assertEqual(["Fake.esp"], report["repaired"])
        self.assertEqual(before, (self.mod / "Fake.esp").read_bytes())  # source never edited
        overlay = self.mo2 / "mods" / ls.OVERLAY_MOD
        self.assertTrue((overlay / ls.RECEIPT_NAME).is_file())
        fixed = ls.scan_plugin(overlay / "Fake.esp")
        self.assertEqual("ok", ls.classify(fixed))
        self.assertEqual(0, len(fixed["inline"]))
        names = {p.name for p in (overlay / "Strings").iterdir()}
        self.assertEqual({"Fake_English.STRINGS", "Fake_English.DLSTRINGS"}, names)
        self.assertEqual("+" + ls.OVERLAY_MOD, self.lines()[0])
        self.assertTrue(list((self.base / "backups").glob("snapshot-*")))
        self.assertTrue((self.profile / "modops-lstring.json").is_file())
        # a second run finds the overlay current and rewrites nothing
        stamp = (overlay / "Fake.esp").stat().st_mtime_ns
        self.run_repair()
        self.assertEqual(stamp, (overlay / "Fake.esp").stat().st_mtime_ns)
        self.assertEqual(1, self.lines().count("+" + ls.OVERLAY_MOD))

    def test_all_inline_plugin_gets_flag_cleared_overlay(self):
        npc = record(b"NPC_", 0x800, [sub(b"FULL", zs("Abcdef"))])
        (self.mod / "Fake.esp").write_bytes(plugin(True, [group(b"NPC_", [npc])]))
        self.run_repair()
        overlay = self.mo2 / "mods" / ls.OVERLAY_MOD
        flags = struct.unpack_from("<I", (overlay / "Fake.esp").read_bytes(), 8)[0]
        self.assertEqual(0, flags & 0x80)
        self.assertFalse((overlay / "Strings").exists())

    def test_overlay_removed_when_defect_is_gone(self):
        self.run_repair()
        clean = record(b"NPC_", 0x800, [sub(b"FULL", sid(1))])
        (self.mod / "Fake.esp").write_bytes(plugin(True, [group(b"NPC_", [clean])]))
        self.run_repair()
        self.assertFalse((self.mo2 / "mods" / ls.OVERLAY_MOD).exists())
        self.assertNotIn(ls.OVERLAY_MOD, "\n".join(self.lines()))

    def test_foreign_folder_is_never_overwritten(self):
        (self.mo2 / "mods" / ls.OVERLAY_MOD).mkdir()
        with self.assertRaises(modops.ModopsError):
            self.run_repair()

    def test_write_profile_keeps_overlay_on_top(self):
        self.run_repair()
        modops.write_profile(self.ctx, [self.entry("zz - Fake CHT Overlay"), self.entry("Plain Mod")])
        rows = [r for r in self.lines() if r[:1] in "+-"]
        self.assertEqual("+" + ls.OVERLAY_MOD, rows[0])


if __name__ == "__main__":
    unittest.main()
