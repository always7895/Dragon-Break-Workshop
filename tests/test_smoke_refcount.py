"""E12 placed-reference count: all inputs are synthetic plugins built in a temp MO2 tree."""
import struct, tempfile, unittest
from pathlib import Path

from fixture import modops  # noqa: F401
import modops_refcount as rc
from test_smoke_compact import group, plugin, record, sr

refs = lambda kind, start, n: b"".join(record(kind, start + i, sr(b"NAME", struct.pack("<I", 1))) for i in range(n))
build = lambda records, *, esm=False: plugin(group(0x31, records), esm=esm)


def flagged(kind, formid, flags):
    body = sr(b"NAME", struct.pack("<I", 1))
    hdr = bytearray(24)
    struct.pack_into("<4sIII", hdr, 0, kind, len(body), flags, formid)
    struct.pack_into("<H", hdr, 20, 44)
    return bytes(hdr) + body


class RefCountSmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="refcount-smoke-")
        self.addCleanup(self.temp.cleanup)
        self.mo2 = Path(self.temp.name) / "MO2"
        self.profile = self.mo2 / "profiles/Synthetic"
        self.profile.mkdir(parents=True)
        a, b = self.mo2 / "mods/ModA", self.mo2 / "mods/ModB"
        a.mkdir(parents=True)
        b.mkdir(parents=True)
        (self.profile / "modlist.txt").write_text("+ModB\n+ModA\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text("# synthetic\n*Base.esm\n*Pack.esp\n*Ghost.esp\n*Bad.esp\nOff.esp\n", encoding="utf-8")
        (a / "Base.esm").write_bytes(build(refs(b"REFR", 0x100, 2) + record(b"STAT", 0x200, sr(b"EDID", b"S\0")), esm=True))
        (a / "Pack.esp").write_bytes(build(refs(b"REFR", 0x300, 3) + refs(b"ACHR", 0x400, 2)))
        (b / "Pack.esp").write_bytes(build(refs(b"REFR", 0x500, 1)))
        (a / "Off.esp").write_bytes(build(refs(b"REFR", 0x600, 5)))
        (a / "Bad.esp").write_bytes(b"not a plugin")

    def test_winners_missing_persistent_top_n_and_verdict(self):
        self.assertEqual((False, "FAIL", "REPORT"), (rc.SOURCE["verified"], rc.verdict(800_000), rc.verdict(799_999)))
        res = rc.count_refs(self.mo2, self.profile)
        row = res["top"][0]
        self.assertEqual(("REPORT", 3, 1, ["Pack.esp"], 1, 1, False, "ModB", ["Ghost.esp"], ["Bad.esp"]),
                         (res["status"], res["total"], res["spec_count"], [r["plugin"] for r in res["top"]],
                          row["count"], row["total"], row["esm"], row["provider"], res["missing"], [r["plugin"] for r in res["unreadable"]]))
        self.assertIn("Neither is the runtime handle count", res["label"])

        (self.mo2 / "mods/ModB/Pack.esp").write_bytes(build(flagged(b"REFR", 0x700, rc.PERSISTENT_FLAG) + refs(b"REFR", 0x710, 4)))
        rp = rc.count_refs(self.mo2, self.profile)
        self.assertEqual((4, 5), (rp["spec_count"], rp["top"][0]["total"]))

        mod = self.mo2 / "mods/ModB"
        for i in range(25):
            (mod / f"Many{i:02d}.esp").write_bytes(build(refs(b"REFR", 0x1000 + i * 0x10, i + 1)))
        with (self.profile / "plugins.txt").open("a", encoding="utf-8") as f:
            f.write("\n".join(f"*Many{i:02d}.esp" for i in range(25)) + "\n")
        rt = rc.count_refs(self.mo2, self.profile)
        counts = [r["count"] for r in rt["top"]]
        self.assertEqual((rc.TOP_N, sorted(counts, reverse=True), 25), (len(rt["top"]), counts, counts[0]))

    def test_nested_world_cell_groups_esl_and_empty_profile(self):
        mod, cid = self.mo2 / "mods/ModB", 0x1001
        pers = group(cid, flagged(b"REFR", 0x1100, rc.PERSISTENT_FLAG) + flagged(b"ACHR", 0x1101, rc.PERSISTENT_FLAG), group_type=8)
        temp = group(cid, flagged(b"REFR", 0x1200, 0) + record(b"PARW", 0x1201, sr(b"NAME", struct.pack("<I", 1)))
                     + record(b"ACRE", 0x1202, sr(b"NAME", struct.pack("<I", 1)))
                     + record(b"REFR", 0x1300, sr(b"NAME", struct.pack("<I", 1)), compressed=True), group_type=9)
        nested = plugin(group(struct.unpack("<I", b"WRLD")[0], record(b"WRLD", 0x1000, sr(b"EDID", b"W\0"))
                              + group(0x1000, record(b"CELL", cid, sr(b"EDID", b"C\0")) + group(cid, pers + temp, group_type=6), group_type=1), group_type=0))
        (mod / "Nested.esp").write_bytes(nested)
        (mod / "Light.esl").write_bytes(build(refs(b"REFR", 0x1400, 2)))
        with (self.profile / "plugins.txt").open("a", encoding="utf-8") as f:
            f.write("*Nested.esp\n*Light.esl\n")
        res = rc.count_refs(self.mo2, self.profile)
        rows = {r["plugin"]: r for r in res["top"]}
        self.assertEqual(({"REFR": 2, "PARW": 1}, 3, 5, 4, 10),
                         (rows["Nested.esp"]["by_type"], rows["Nested.esp"]["count"], rows["Nested.esp"]["total"], res["spec_count"], res["total"]))
        self.assertNotIn("Light.esl", rows)

        empty = self.mo2 / "profiles/Empty"
        empty.mkdir(parents=True)
        re_emp = rc.count_refs(self.mo2, empty)
        self.assertEqual(("NO_PLUGINS_TXT", "REPORT"), (re_emp["error"], re_emp["status"]))


if __name__ == "__main__":
    unittest.main()
