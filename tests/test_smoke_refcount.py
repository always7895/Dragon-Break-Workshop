"""E12 placed-reference count: all inputs are synthetic plugins built in a temp MO2 tree."""
import struct
import tempfile
import unittest
from pathlib import Path

from fixture import modops  # noqa: F401  (puts tools/ on sys.path)
import modops_refcount as rc
from test_smoke_compact import group, plugin, record, sr


def refs(kind, start, n):
    return b"".join(record(kind, start + i, sr(b"NAME", struct.pack("<I", 1))) for i in range(n))


def build(records, *, esm=False):
    return plugin(group(0x31, records), esm=esm)


def flagged(kind, formid, flags):
    """Uncompressed record with explicit header flags (e.g. PERSISTENT_FLAG)."""
    body = sr(b"NAME", struct.pack("<I", 1))
    hdr = bytearray(24)
    struct.pack_into("<4sIII", hdr, 0, kind, len(body), flags, formid)
    struct.pack_into("<H", hdr, 20, 44)
    return bytes(hdr) + body


class RefCountSmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="refcount-smoke-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.mo2 = self.base / "MO2"
        self.profile = self.mo2 / "profiles" / "Synthetic"
        self.profile.mkdir(parents=True)
        (self.mo2 / "mods" / "ModA").mkdir(parents=True)
        (self.mo2 / "mods" / "ModB").mkdir(parents=True)
        # modlist.txt lists highest priority first; ModB wins over ModA.
        (self.profile / "modlist.txt").write_text("+ModB\n+ModA\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text(
            "# synthetic\n*Base.esm\n*Pack.esp\n*Ghost.esp\n*Bad.esp\nOff.esp\n", encoding="utf-8")
        a = self.mo2 / "mods" / "ModA"
        b = self.mo2 / "mods" / "ModB"
        # Base.esm: 2 REFR and 1 STAT (STAT not counted), ESM flagged.
        (a / "Base.esm").write_bytes(build(refs(b"REFR", 0x100, 2)
                                           + record(b"STAT", 0x200, sr(b"EDID", b"S\0")), esm=True))
        # Pack.esp in ModA: 3 REFR and 2 ACHR, overridden by ModB.
        (a / "Pack.esp").write_bytes(build(refs(b"REFR", 0x300, 3) + refs(b"ACHR", 0x400, 2)))
        (b / "Pack.esp").write_bytes(build(refs(b"REFR", 0x500, 1)))
        # Off.esp is disabled in plugins.txt and must not count.
        (a / "Off.esp").write_bytes(build(refs(b"REFR", 0x600, 5)))
        (a / "Bad.esp").write_bytes(b"not a plugin")

    def test_counts_winning_active_plugins_only(self):
        result = rc.count_refs(self.mo2, self.profile)
        self.assertEqual(3, result["total"])  # Base 2 + Pack(ModB winner) 1, context only
        self.assertEqual(1, result["spec_count"])  # Base.esm is ESM-flagged, excluded from spec
        self.assertEqual(["Pack.esp"], [row["plugin"] for row in result["top"]])
        rows = {row["plugin"]: row for row in result["top"]}
        self.assertEqual(1, rows["Pack.esp"]["count"])
        self.assertEqual(1, rows["Pack.esp"]["total"])  # ModB winner has 1 REFR
        self.assertFalse(rows["Pack.esp"]["esm"])
        self.assertEqual("ModB", rows["Pack.esp"]["provider"])
        self.assertIn("Neither is the runtime handle count", result["label"])

    def test_persistent_and_esm_excluded_from_spec(self):
        def persistent_refr(formid):
            body = sr(b"NAME", struct.pack("<I", 1))
            hdr = bytearray(24)
            struct.pack_into("<4sIII", hdr, 0, b"REFR", len(body), rc.PERSISTENT_FLAG, formid)
            struct.pack_into("<H", hdr, 20, 44)
            return bytes(hdr) + body
        (self.mo2 / "mods" / "ModB" / "Pack.esp").write_bytes(
            build(persistent_refr(0x700) + refs(b"REFR", 0x710, 4)))
        result = rc.count_refs(self.mo2, self.profile)
        self.assertEqual(4, result["spec_count"])  # 4 temporary; the persistent one is excluded
        self.assertEqual(5, result["top"][0]["total"])  # all 5 REFR counted in total only

    def test_missing_and_unreadable_are_reported_not_counted(self):
        result = rc.count_refs(self.mo2, self.profile)
        self.assertEqual(["Ghost.esp"], result["missing"])
        self.assertEqual(["Bad.esp"], [row["plugin"] for row in result["unreadable"]])

    def test_top_n_sorted_and_capped(self):
        mod = self.mo2 / "mods" / "ModB"
        lines = []
        for i in range(25):
            name = f"Many{i:02d}.esp"
            (mod / name).write_bytes(build(refs(b"REFR", 0x1000 + i * 0x10, i + 1)))
            lines.append(f"*{name}")
        with (self.profile / "plugins.txt").open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        result = rc.count_refs(self.mo2, self.profile)
        self.assertEqual(rc.TOP_N, len(result["top"]))
        counts = [row["count"] for row in result["top"]]
        self.assertEqual(sorted(counts, reverse=True), counts)
        self.assertEqual(25, counts[0])

    def test_verdict_requires_verified_source(self):
        self.assertEqual("REPORT", rc.verdict(800_000, verified=False))
        self.assertEqual("FAIL", rc.verdict(800_000, verified=True))
        self.assertEqual("REPORT", rc.verdict(799_999, verified=True))

    def test_nested_world_cell_groups_compressed_refr_and_esl(self):
        mod = self.mo2 / "mods" / "ModB"
        cell_id = 0x1001  # group() takes the label as an integer
        persistent = group(cell_id, flagged(b"REFR", 0x1100, rc.PERSISTENT_FLAG)
                           + flagged(b"ACHR", 0x1101, rc.PERSISTENT_FLAG), group_type=8)
        temporary = group(cell_id, flagged(b"REFR", 0x1200, 0)
                          + record(b"PARW", 0x1201, sr(b"NAME", struct.pack("<I", 1)))
                          + record(b"ACRE", 0x1202, sr(b"NAME", struct.pack("<I", 1)))
                          + record(b"REFR", 0x1300, sr(b"NAME", struct.pack("<I", 1)),
                                   compressed=True), group_type=9)
        cell = record(b"CELL", 0x1001, sr(b"EDID", b"C\0"))
        cell_children = group(cell_id, persistent + temporary, group_type=6)
        world_children = group(0x1000, cell + cell_children, group_type=1)
        wrld = record(b"WRLD", 0x1000, sr(b"EDID", b"W\0"))
        nested = plugin(group(struct.unpack("<I", b"WRLD")[0], wrld + world_children, group_type=0))
        (mod / "Nested.esp").write_bytes(nested)
        (mod / "Light.esl").write_bytes(build(refs(b"REFR", 0x1400, 2)))
        with (self.profile / "plugins.txt").open("a", encoding="utf-8") as f:
            f.write("*Nested.esp\n*Light.esl\n")
        result = rc.count_refs(self.mo2, self.profile)
        rows = {row["plugin"]: row for row in result["top"]}
        # Nested: 2 persistent (excluded from spec), 3 temporary incl. compressed REFR, ACRE not counted.
        self.assertEqual({"REFR": 2, "PARW": 1}, rows["Nested.esp"]["by_type"])
        self.assertEqual(3, rows["Nested.esp"]["count"])
        self.assertEqual(5, rows["Nested.esp"]["total"])
        # Light.esl is excluded from spec despite having temporary refs.
        self.assertNotIn("Light.esl", rows)
        self.assertEqual(1 + 3, result["spec_count"])  # Pack.esp 1 + Nested.esp 3, Light.esl 0
        self.assertEqual(2 + 1 + 5 + 2, result["total"])  # Base 2, Pack 1, Nested 5, Light 2

    def test_status_is_report_while_source_unverified(self):
        self.assertFalse(rc.SOURCE["verified"])
        self.assertEqual("REPORT", rc.count_refs(self.mo2, self.profile)["status"])

    def test_no_plugins_txt(self):
        empty = self.mo2 / "profiles" / "Empty"
        empty.mkdir(parents=True)
        result = rc.count_refs(self.mo2, empty)
        self.assertEqual("NO_PLUGINS_TXT", result["error"])
        self.assertEqual("REPORT", result["status"])


if __name__ == "__main__":
    unittest.main()
