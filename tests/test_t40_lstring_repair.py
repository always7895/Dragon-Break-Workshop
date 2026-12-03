"""T40: localized-flag plugins with inline lstrings (and the reverse) are detected and repaired."""
import struct, sys, tempfile, unittest, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2  # noqa: E402
import modops, modops_conflicts as conflicts, modops_lstring as ls  # noqa: E402

NAME = "賈斯汀"
sub = lambda tag, payload: tag + struct.pack("<H", len(payload)) + payload
zs = lambda text: text.encode("utf-8") + b"\0"
sid = lambda n: struct.pack("<I", n)
table = lambda kind, rows: ls.build_table([(i, ls.encode_entry(kind, t.encode("utf-8"))) for i, t in rows])
group = lambda label, records: b"GRUP" + struct.pack("<I", 24 + len(inner := b"".join(records))) + label + struct.pack("<IHHHH", 0, 0, 0, 0, 0) + inner
plugin = lambda localized, groups: b"TES4" + struct.pack("<IIIIHH", len(b := sub(b"HEDR", struct.pack("<fII", 1.7, 0, 0x800))), 0x80 if localized else 0, 0, 0, 44, 0) + b + b"".join(groups)

def record(kind, form_id, subs, flags=0, compress=False):
    body = b"".join(subs)
    if compress:
        flags, body = flags | 0x00040000, struct.pack("<I", len(body)) + zlib.compress(body)
    return kind + struct.pack("<IIIIHH", len(body), flags, form_id, 0, 44, 0) + body

mixed_plugin = lambda: plugin(True, [
    group(b"NPC_", [record(b"NPC_", 0x800, [sub(b"EDID", b"A\0"), sub(b"FULL", sid(1))]), record(b"NPC_", 0x801, [sub(b"EDID", b"B\0"), sub(b"FULL", zs(NAME))]),
                    record(b"NPC_", 0x802, [sub(b"EDID", b"C\0"), sub(b"FULL", zs(NAME))], compress=True)]),
    group(b"RACE", [record(b"RACE", 0x803, [sub(b"EDID", b"R\0"), sub(b"FULL", sid(2)), sub(b"DESC", zs("A long race description."))])])])

class ScanRepairAndTolerance(unittest.TestCase):
    def test_scan_classifications_repair_and_preexisting_unresolved_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            wr = lambda fn, raw: (p := d / fn, p.write_bytes(raw))[0]
            m = ls.scan_plugin(wr("m.esp", mixed_plugin()))
            self.assertEqual((True, 3, 2, "inline_in_localized"), (m["localized"], len(m["inline"]), m["ids"], ls.classify(m)))
            for fn, loc, kind, val, exp in (("a.esp", True, b"NPC_", zs("Abcdef"), "all_inline_localized"), ("n.esp", False, b"NPC_", sid(0x1A2B3C), "ids_in_nonlocalized"),
                                            ("c.esp", False, b"NPC_", zs(NAME[0]), "ok"), ("l.esp", True, b"NPC_", sid(7), "ok")):
                self.assertEqual(exp, ls.classify(ls.scan_plugin(wr(fn, plugin(loc, [group(kind, [record(kind, 0x800, [sub(b"FULL", val)])])])))))
            self.assertEqual([("HDPT", 0x800, "FULL", zs("Brow"))], ls.scan_plugin(wr("h.esp", plugin(True, [group(b"HDPT", [record(b"HDPT", 0x800, [sub(b"FULL", zs("Brow"))])])])))["inline"])
            raw_in = plugin(True, [group(b"NPC_", [record(b"NPC_", 0x800, [sub(b"FULL", zs("Abcdef"))])])])
            fixed_f = ls.clear_localized_flag(raw_in)
            self.assertEqual((len(raw_in), 0, raw_in[12:], []), (len(fixed_f), struct.unpack_from("<I", fixed_f, 8)[0] & 0x80, fixed_f[12:], ls.verify_plugin(fixed_f)))
            tables = {"strings": ls.table_entries(table("strings", [(1, "Old Name"), (2, "Race")]), "strings"), "dlstrings": [], "ilstrings": []}
            fixed_m, new_t, moved = ls.move_inline_to_tables(mixed_plugin(), tables)
            sc_f = ls.scan_plugin(wr("f.esp", fixed_m))
            self.assertEqual((3, [], tables["strings"], 3, 3, NAME.encode(), 1, b"A long race description.", new_t["strings"], True, ("ok", 5)),
                             (moved, ls.verify_plugin(fixed_m, new_t), new_t["strings"][:2], len(new_t["strings"]), new_t["strings"][2][0], ls.entry_text("strings", new_t["strings"][2][1]),
                              len(new_t["dlstrings"]), ls.entry_text("dlstrings", new_t["dlstrings"][0][1]), ls.table_entries(ls.build_table(new_t["strings"]), "strings"),
                              sid(1) in fixed_m, (ls.classify(sc_f), sc_f["ids"])))
            unres_p = plugin(True, [group(b"NPC_", [record(b"NPC_", 0x800, [sub(b"FULL", sid(999))]), record(b"NPC_", 0x801, [sub(b"FULL", zs(NAME))])])])
            t_u = {"strings": ls.table_entries(table("strings", [(1, "x")]), "strings"), "dlstrings": [], "ilstrings": []}
            before = ls.unresolved_ids(unres_p, t_u)
            fx_u, nw_u, _ = ls.move_inline_to_tables(unres_p, t_u)
            self.assertTrue(before == {("strings", 999)} and ls.verify_plugin(fx_u, nw_u) != [] and ls.verify_plugin(fx_u, nw_u, before) == [])

class ModLevel(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod, other, self.profile = self.mo2 / "mods/zz - Fake CHT Overlay", self.mo2 / "mods/Plain Mod", self.ctx.profile_dir
        (self.mod / "Strings").mkdir(parents=True)
        (self.mod / "Fake.esp").write_bytes(mixed_plugin())
        (self.mod / "Strings/Fake_English.STRINGS").write_bytes(table("strings", [(1, "Old Name"), (2, "Race")]))
        other.mkdir()
        (other / "Plain.esp").write_bytes(mixed_plugin())
        self.profile.mkdir(parents=True, exist_ok=True)
        modops.write_text(self.profile / "modlist.txt", "# generated\n+zz - Fake CHT Overlay\n+Plain Mod\n")

    lines = lambda self: (self.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()

    def test_defect_scope_overlay_lifecycle_and_foreign_folder_guard(self):
        enabled = conflicts.ordered_mods(self.profile)
        rows = ls.find_defects(self.mo2, enabled)
        self.assertEqual((["Fake.esp"], "inline_in_localized"), ([r["plugin"] for r in rows], rows[0]["class"]))
        (self.mo2 / "mods" / ls.OVERLAY_MOD).mkdir()
        with self.assertRaises(modops.ModopsError):
            modops.repair_lstring_defects(self.ctx)
        (self.mo2 / "mods" / ls.OVERLAY_MOD).rmdir()
        str_p = self.mod / "Strings/Fake_English.STRINGS"
        saved_s = str_p.read_bytes()
        str_p.unlink()
        with self.assertRaises(ls.Unrepairable):
            ls.repair_row(self.mo2, enabled, ls.find_defects(self.mo2, enabled)[0])
        str_p.write_bytes(saved_s)
        before = (self.mod / "Fake.esp").read_bytes()
        rep = modops.repair_lstring_defects(self.ctx)
        overlay = self.mo2 / "mods" / ls.OVERLAY_MOD
        fixed = ls.scan_plugin(overlay / "Fake.esp")
        self.assertEqual((["Fake.esp"], before, "ok", 0, {"Fake_English.STRINGS", "Fake_English.DLSTRINGS"}, "+" + ls.OVERLAY_MOD),
                         (rep["repaired"], (self.mod / "Fake.esp").read_bytes(), ls.classify(fixed), len(fixed["inline"]), {p.name for p in (overlay / "Strings").iterdir()}, self.lines()[0]))
        self.assertTrue((overlay / ls.RECEIPT_NAME).is_file() and list((self.base / "backups").glob("snapshot-*")) and (self.profile / "modops-lstring.json").is_file())
        stamp = (overlay / "Fake.esp").stat().st_mtime_ns
        modops.repair_lstring_defects(self.ctx)
        self.assertEqual((stamp, 1), ((overlay / "Fake.esp").stat().st_mtime_ns, self.lines().count("+" + ls.OVERLAY_MOD)))
        modops.write_profile(self.ctx, [self.entry("zz - Fake CHT Overlay"), self.entry("Plain Mod")])
        self.assertEqual("+" + ls.OVERLAY_MOD, [r for r in self.lines() if r[:1] in "+-"][0])
        (self.mod / "Fake.esp").write_bytes(plugin(True, [group(b"NPC_", [record(b"NPC_", 0x800, [sub(b"FULL", zs("Abcdef"))])])]))
        modops.repair_lstring_defects(self.ctx)
        self.assertTrue((struct.unpack_from("<I", (overlay / "Fake.esp").read_bytes(), 8)[0] & 0x80) == 0 and not (overlay / "Strings").exists())
        (self.mod / "Fake.esp").write_bytes(plugin(True, [group(b"NPC_", [record(b"NPC_", 0x800, [sub(b"FULL", sid(1))])])]))
        modops.repair_lstring_defects(self.ctx)
        self.assertTrue(not overlay.exists() and ls.OVERLAY_MOD not in "\n".join(self.lines()))

if __name__ == "__main__":
    unittest.main()
