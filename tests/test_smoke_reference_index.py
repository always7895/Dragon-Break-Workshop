"""F3-F5 reference indexing and save preflight are entirely synthetic."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
from fixture_ess import make_sse_save
import modops_compact as compact
from modops_reference_index import build_reference_index
from test_smoke_archive_refs import bsa105
from test_smoke_compact import fixture


class ReferenceIndexSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+Provider\n", encoding="utf-8")
        self.folder = self.mo2 / "mods" / "Provider"
        self.folder.mkdir(parents=True)
        (self.folder / "Pack.esp").write_bytes(fixture())
        (self.folder / "Other.esp").write_bytes(fixture())

    def candidates(self):
        return [{"plugin": "Pack.esp", "mod": "Provider"},
                {"plugin": "Other.esp", "mod": "Provider"}]

    def test_one_index_all_candidate_names_and_bsa(self):
        config = self.folder / "Config.ini"
        config.write_text("plugin = Other.esp", encoding="utf-8")
        archive = self.folder / "Indexed.bsa"
        archive.write_bytes(bsa105([("test.pex", b"GetFormFromFile Pack.esp")]))
        with mock.patch("modops_reference_index.bsa_inventory",
                        wraps=__import__("modops_reference_index").bsa_inventory) as inventory:
            indexed = build_reference_index(self.ctx, self.candidates())
        self.assertEqual(1, inventory.call_count)
        self.assertEqual(1, indexed["scanned_archives"])
        self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE", indexed["hits"]["pack.esp"])
        self.assertEqual("CONFIG_FORMID_REFERENCE", indexed["hits"]["other.esp"])
        self.assertEqual(2, indexed["candidate_count"])
        self.assertEqual([], indexed["symlink_blocks"])

    def test_save_blocker_precedes_any_preflight_approval(self):
        folder = self.ini / "Saves"
        folder.mkdir(parents=True)
        (folder / "Original.ess").write_bytes(make_sse_save(
            full=["Pack.esp"], light=["Other.esl"]))
        indexed = build_reference_index(self.ctx, self.candidates())
        approved, reason = compact.preview_one(
            self.ctx, "Pack.esp", provider="Provider", reference_index=indexed)
        self.assertFalse(approved)
        self.assertEqual("SAVE_REFERENCES_PLUGIN", reason)
        self.assertEqual("SAVE_REFERENCES_PLUGIN",
                         compact.preview_one(self.ctx, "Pack.esp",
                                             provider="Provider")[1])

    def test_file_path_only_has_distinct_reason(self):
        folder = self.folder / "SKSE" / "Plugins"
        folder.mkdir(parents=True)
        file = folder / "Pack.esp.notes.txt"
        file.write_text("file contents contain no target identifier", encoding="utf-8")
        indexed = build_reference_index(self.ctx, self.candidates())
        self.assertEqual("PATH_FILENAME_REFERENCE", indexed["hits"]["pack.esp"])
        self.assertTrue(indexed["path_name_blocks"])
        self.assertEqual("PATH_FILENAME_REFERENCE",
                         compact.external_blocker(self.ctx, self.folder / "Pack.esp",
                                                  "Provider"))

    def test_symlink_reported_in_reference_index(self):
        path = self.folder / "linked.ini"
        target = self.folder / "actual.ini"
        target.write_text("no content", encoding="utf-8")
        try:
            path.symlink_to(target)
        except OSError:
            self.skipTest("Windows symlink creation disabled for this account")
        indexed = build_reference_index(self.ctx, self.candidates())
        self.assertTrue(indexed["symlink_blocks"])
        self.assertEqual("EXTERNAL_LINK_UNVERIFIED",
                         indexed["hits"]["pack.esp"])


    def test_remainder_stale_filename_hits_shared_index(self):
        archive = self.folder / "Padded.bsa"
        archive.write_bytes(bsa105([("harmless.pex", b"irrelevant")],
                                   trailing=b"Pack.esp\0stale filename"))
        indexed = build_reference_index(self.ctx, self.candidates())
        self.assertEqual("ARCHIVE_FILENAME_REFERENCE",
                         indexed["hits"]["pack.esp"])
        self.assertEqual(1, indexed["scanned_archives"])
        self.assertEqual([], indexed["archive_blocks"])

    def test_unverified_bsa_path_and_exception_are_reported(self):
        archive = self.folder / "Broken.bsa"
        archive.write_bytes(b"BSA\0truncated")
        indexed = build_reference_index(self.ctx, self.candidates())
        self.assertEqual("ARCHIVE_UNVERIFIED",
                         indexed["hits"]["pack.esp"])
        self.assertEqual(1, len(indexed["archive_blocks"]))
        self.assertEqual(str(archive), indexed["archive_blocks"][0]["path"])
        self.assertIn("ArchiveUnverified",
                      indexed["archive_blocks"][0]["reason"])

    def test_ba2_offending_path_is_listed_fail_closed(self):
        archive = self.folder / "Alien.ba2"
        archive.write_bytes(b"BTDX" + bytes(30))
        indexed = build_reference_index(self.ctx, self.candidates())
        self.assertEqual("ARCHIVE_UNVERIFIED",
                         indexed["hits"]["pack.esp"])
        self.assertEqual(str(archive), indexed["archive_blocks"][0]["path"])
        self.assertIn("BA2", indexed["archive_blocks"][0]["reason"])

    def test_capacity_json_reports_unsupported_archive_path(self):
        from modops_stability import capacity
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Pack.esp\n", encoding="utf-8")
        archive = self.folder / "Alien.ba2"
        archive.write_bytes(b"BTDX" + bytes(30))
        original = (self.folder / "Pack.esp").read_bytes()
        self.ctx.compact = True
        result = capacity(self.ctx, fix=True)
        self.assertEqual(str(archive), result["archive_blocks"][0]["path"])
        self.assertEqual("BA2 archive unsupported for Skyrim SE",
                         result["archive_blocks"][0]["reason"])
        self.assertEqual(original, (self.folder / "Pack.esp").read_bytes())
        report_path = self.ctx.profile_dir / "modops-capacity.json"
        modops.write_json(report_path, result)
        report = modops.load_json(report_path)
        self.assertEqual(str(archive), report["archive_blocks"][0]["path"])

if __name__ == "__main__":
    unittest.main()
