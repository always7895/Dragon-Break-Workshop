"""SSE BSA v105 archive reference checks, and Oldrim v104 fallback."""
import struct
import tempfile
import unittest
from pathlib import Path
import fixture
from fixture_ess import lz4_literal_block
from modops_archive_refs import archive_reference, bsa_inventory

def bsa105(members, *, compressed=False, flip=False, embedded=False, trailing=b""):
    """Build a directory with real 24-byte v105 folder records and u64 offset."""
    folder = b"scripts\0"
    names = b"".join(name.encode("ascii") + b"\0" for name, _ in members) + trailing
    payload_start = 36 + 24 + 1 + len(folder) + 16 * len(members) + len(names)
    flags = 3 | (4 if compressed else 0) | (0x100 if embedded else 0)
    records, payloads, pos = [], [], payload_start
    for name, data in members:
        value = struct.pack("<I", len(data)) + lz4_literal_block(data) if compressed != flip else data
        if embedded:
            raw = name.encode("ascii") + b"\0"
            value = bytes((len(raw),)) + raw + value
        records.append(struct.pack("<QII", 0, len(value) | (0x40000000 if flip else 0), pos))
        payloads.append(value)
        pos += len(value)
    header = struct.pack("<4s8I", b"BSA\0", 105, 36, flags, 1, len(members), 0, len(names), 0)
    return header + struct.pack("<QIIQ", 0, len(members), 0, 0) + bytes((len(folder),)) + folder + b"".join(records) + names + b"".join(payloads)

class BSA105Smoke(unittest.TestCase):
    def test_v105_synthetic_archives(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            a = td_p / "test.bsa"
            a.write_bytes(bsa105([("one.pex", b"TES4 uses Pack.esp"), ("other.ini", b"hello")]))
            self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE", archive_reference(a, "Pack.esp"))
            info = bsa_inventory(a)
            self.assertEqual((2, 105, "scripts/one.pex"), (len(info), info[0]["version"], info[0]["name"]))
            self.assertIsNone(archive_reference(a, "NotThere.esp"))
            a.write_bytes(bsa105([("Pack.esp", b"no binary ref")]))
            self.assertEqual("ARCHIVE_FILENAME_REFERENCE", archive_reference(a, "Pack.esp"))

            c = td_p / "compressed.bsa"
            for zipped, flip in ((True, False), (False, True)):
                with self.subTest(zipped=zipped, flip=flip):
                    c.write_bytes(bsa105([("a.pex", b"PACK.ESP")], compressed=zipped, flip=flip, embedded=True))
                    self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE", archive_reference(c, "Pack.esp"))
            bad = bytearray(bsa105([("a.pex", b"Pack.esp")], compressed=True))
            bad[bsa_inventory(c)[0]["offset"] + 4] = 0xF0
            c.write_bytes(bad)
            self.assertIn(archive_reference(c, "Pack.esp"), ("ARCHIVE_SCRIPT_DLL_REFERENCE", "ARCHIVE_UNVERIFIED"))

            (td_p / "bad.bsa").write_bytes(bsa105([("a.pex", b"hello")])[:48])
            self.assertEqual("ARCHIVE_UNVERIFIED", archive_reference(td_p / "bad.bsa", "Pack.esp"))

            pad = td_p / "padded.bsa"
            pad.write_bytes(bsa105([("harmless.ini", b"unrelated")], trailing=b"\0" * 9))
            members = bsa_inventory(pad)
            self.assertEqual((1, b"\0" * 9, None), (len(members), members.remainder, archive_reference(pad, "Pack.esp")))
            pad.write_bytes(bsa105([("harmless.ini", b"unrelated")], trailing=b"Pack.esp\0stale data"))
            self.assertEqual(b"Pack.esp\0stale data", bsa_inventory(pad).remainder)
            self.assertEqual("ARCHIVE_FILENAME_REFERENCE", archive_reference(pad, "Pack.esp"))

            raw = bytearray(bsa105([("first.ini", b"1"), ("second.ini", b"2")]))
            struct.pack_into("<I", raw, 28, len(b"first.ini\0"))
            (td_p / "truncated-names.bsa").write_bytes(raw)
            self.assertEqual("ARCHIVE_UNVERIFIED", archive_reference(td_p / "truncated-names.bsa", "Pack.esp"))

    def _check_real_bsa(self, filename, check_non_ref=False):
        archive = Path(r"E:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data") / filename
        if not archive.is_file():
            self.skipTest(f"{filename} not present")
        rows = bsa_inventory(archive)
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(r["version"] == 105 and r["offset"] >= 36 for r in rows))
        if check_non_ref:
            self.assertIsNone(archive_reference(archive, "zzz_modops_no_real_reference_991.esp"))

    def test_real_skyrim_misc_archive_readonly(self):
        self._check_real_bsa("Skyrim - Misc.bsa")

    def test_marketplace_textures_bsa_readonly_when_present(self):
        self._check_real_bsa("MarketplaceTextures.bsa", check_non_ref=True)

if __name__ == "__main__":
    unittest.main()
