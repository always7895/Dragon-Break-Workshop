"""SSE BSA v105 archive reference checks, and Oldrim v104 fallback."""
import struct
import tempfile
import unittest
from pathlib import Path
import fixture
from fixture_ess import lz4_literal_block
from modops_archive_refs import archive_reference, bsa_inventory


def bsa105(members, *, compressed=False, flip=False, embedded=False,
           trailing=b""):
    """Build a directory with real 24-byte v105 folder records and u64 offset."""
    folder = b"scripts\0"
    names = b"".join(name.encode("ascii") + b"\0" for name, _ in members) + trailing
    record_start = 36 + 24 + 1 + len(folder)
    payload_start = record_start + 16 * len(members) + len(names)
    archive_flags = 3 | (4 if compressed else 0) | (0x100 if embedded else 0)
    records, payloads = [], []
    position = payload_start
    for name, data in members:
        zipped = compressed != flip
        value = struct.pack("<I", len(data)) + lz4_literal_block(data) if zipped else data
        if embedded:
            raw = name.encode("ascii") + b"\0"
            value = bytes((len(raw),)) + raw + value
        length = len(value) | (0x40000000 if flip else 0)
        records.append(struct.pack("<QII", 0, length, position))
        payloads.append(value)
        position += len(value)
    header = struct.pack("<4s8I", b"BSA\0", 105, 36, archive_flags,
                         1, len(members), 0, len(names), 0)
    folder_entry = struct.pack("<QIIQ", 0, len(members), 0, 0)
    return (header + folder_entry + bytes((len(folder),)) + folder +
            b"".join(records) + names + b"".join(payloads))


class BSA105Smoke(unittest.TestCase):
    def test_uncompressed_pex_reference_and_names(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "test.bsa"
            archive.write_bytes(bsa105([("one.pex", b"TES4 uses Pack.esp"),
                                        ("other.ini", b"hello")]))
            self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE",
                             archive_reference(archive, "Pack.esp"))
            info = bsa_inventory(archive)
            self.assertEqual(2, len(info))
            self.assertEqual(105, info[0]["version"])
            self.assertEqual("scripts/one.pex", info[0]["name"])
            self.assertIsNone(archive_reference(archive, "NotThere.esp"))
            archive.write_bytes(bsa105([("Pack.esp", b"no binary ref")]))
            self.assertEqual("ARCHIVE_FILENAME_REFERENCE",
                             archive_reference(archive, "Pack.esp"))

    def test_v105_compressed_lz4_and_toggle(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "compressed.bsa"
            for zipped, flip in ((True, False), (False, True)):
                with self.subTest(zipped=zipped, flip=flip):
                    archive.write_bytes(bsa105([("a.pex", b"PACK.ESP")],
                                               compressed=zipped, flip=flip,
                                               embedded=True))
                    self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE",
                                     archive_reference(archive, "Pack.esp"))
            bad = bytearray(bsa105([("a.pex", b"Pack.esp")], compressed=True))
            offset = bsa_inventory(archive)[0]["offset"]
            bad[offset + 4] = 0xF0  # corrupt the LZ4 token, not the referenced name
            archive.write_bytes(bad)
            self.assertIn(archive_reference(archive, "Pack.esp"),
                          ("ARCHIVE_SCRIPT_DLL_REFERENCE", "ARCHIVE_UNVERIFIED"))

    def test_v105_fail_closed_truncation(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "bad.bsa"
            archive.write_bytes(bsa105([("a.pex", b"hello")])[:48])
            self.assertEqual("ARCHIVE_UNVERIFIED",
                             archive_reference(archive, "Pack.esp"))

    def test_real_skyrim_misc_archive_readonly(self):
        archive = (Path(r"E:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data") /
                   "Skyrim - Misc.bsa")
        if not archive.is_file():
            self.skipTest("real SSE Misc BSA not present")
        rows = bsa_inventory(archive)
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(row["version"] == 105 for row in rows))
        self.assertTrue(all(row["offset"] >= 36 for row in rows))
        # Names, paths, and owner plugin names are not emitted.


    def test_v105_padded_name_table_is_verified_and_stale_name_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "padded.bsa"
            archive.write_bytes(bsa105([("harmless.ini", b"unrelated")],
                                       trailing=b"\0" * 9))
            members = bsa_inventory(archive)
            self.assertEqual(1, len(members))
            self.assertEqual(b"\0" * 9, members.remainder)
            self.assertIsNone(archive_reference(archive, "Pack.esp"))
            archive.write_bytes(bsa105([("harmless.ini", b"unrelated")],
                                       trailing=b"Pack.esp\0stale data"))
            members = bsa_inventory(archive)
            self.assertEqual(b"Pack.esp\0stale data", members.remainder)
            self.assertEqual("ARCHIVE_FILENAME_REFERENCE",
                             archive_reference(archive, "Pack.esp"))

    def test_v105_missing_counted_filename_stays_unverified(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "truncated-names.bsa"
            raw = bytearray(bsa105([("first.ini", b"1"), ("second.ini", b"2")]))
            # The count is 2, but only one NUL-terminated filename is within
            # the declared table. The unread next name remains fail-closed.
            struct.pack_into("<I", raw, 28, len(b"first.ini\0"))
            archive.write_bytes(raw)
            self.assertEqual("ARCHIVE_UNVERIFIED",
                             archive_reference(archive, "Pack.esp"))

    def test_marketplace_textures_bsa_readonly_when_present(self):
        archive = (Path(r"E:\SteamLibrary\steamapps\common\Skyrim Special Edition\Data") /
                   "MarketplaceTextures.bsa")
        if not archive.is_file():
            self.skipTest("MarketplaceTextures.bsa not present")
        members = bsa_inventory(archive)
        self.assertGreater(len(members), 0)
        self.assertTrue(all(item["version"] == 105 for item in members))
        # A sentinel is not a real filename and should not be reported.
        self.assertIsNone(archive_reference(archive,
                                           "zzz_modops_no_real_reference_991.esp"))



if __name__ == "__main__":
    unittest.main()
