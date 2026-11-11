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

    def test_d1_capacity_json_reports_unreadable_path(self):
        from modops_stability import capacity
        blocked = self.folder / "Locked.dat"
        blocked.write_bytes(b"not readable during indexing")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Pack.esp\n", encoding="utf-8")
        original_read = Path.read_bytes

        def deny_file(path):
            if path == blocked:
                raise PermissionError("synthetic locked file")
            return original_read(path)

        self.ctx.compact = True
        with mock.patch.object(Path, "read_bytes", new=deny_file):
            result = capacity(self.ctx, fix=True)
        self.assertEqual(str(blocked), result["unreadable_blocks"][0]["path"])
        self.assertIn("PermissionError", result["unreadable_blocks"][0]["reason"])
        report_path = self.ctx.profile_dir / "modops-capacity.json"
        modops.write_json(report_path, result)
        reported = modops.load_json(report_path)
        self.assertEqual(str(blocked),
                         reported["unreadable_blocks"][0]["path"])

    def test_d2_custom_ini_save_subfolder_blocks_compaction(self):
        nested = self.ini / "Saves" / "Custom" / "OtherCharacter.ess"
        nested.parent.mkdir(parents=True)
        nested.write_bytes(make_sse_save(
            full=["Pack.esp"], light=["Other.esl"]))
        indexed = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertIn("pack.esp", indexed["saves"][0])
        self.assertEqual([], indexed["saves"][1])
        allowed, reason = compact.preview_one(
            self.ctx, "Pack.esp", provider="Provider",
            reference_index=indexed)
        self.assertFalse(allowed)
        self.assertEqual("SAVE_REFERENCES_PLUGIN", reason)

    def test_d2_symlinked_ini_subdirectory_blocks_without_following(self):
        import modops_saverefs as sr
        nested = self.ini / "Saves" / "External"
        nested.mkdir(parents=True)
        (nested / "save.ess").write_bytes(make_sse_save(full=["Pack.esp"]))
        real_is_symlink = Path.is_symlink

        def mark_link(path):
            return path == nested or real_is_symlink(path)

        with mock.patch.object(Path, "is_symlink", new=mark_link):
            plugins, unknown, _ = sr.collect_save_plugins(self.ctx)
        self.assertNotIn("pack.esp", plugins)
        self.assertTrue(any(str(nested) in item and
                            "SAVE_DIRECTORY_UNVERIFIED" in item
                            for item in unknown))
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",
                         sr.save_blocker(self.ctx, "Pack.esp",
                                         inventory=(plugins, unknown, [])))

    def test_c1_sparse_file_beyond_128_mib_scans_and_finds_reference(self):
        size = (129 << 20) + 111
        blob = self.folder / "LargeDebugSymbols.pdb"
        with blob.open("wb") as handle:
            handle.truncate(size)
            handle.seek((128 << 20) + 45)
            handle.write(b"\x00Pack.esp\x00")
        indexed = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual("CONFIG_FORMID_REFERENCE",
                         indexed["hits"]["pack.esp"])
        self.assertEqual([], indexed["unreadable_blocks"])
        with blob.open("r+b") as handle:
            handle.seek((128 << 20) + 45)
            handle.write(bytes(len(b"\x00Pack.esp\x00")))
        cleared = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertIsNone(cleared["hits"]["pack.esp"])
        self.assertEqual([], cleared["unreadable_blocks"])

    def test_c1_unreadable_file_records_path_and_reason(self):
        blob = self.folder / "Unreadable.txt"
        blob.write_text("no reference", encoding="utf-8")
        original_open = Path.open

        def refuse(target, *args, **kwargs):
            if target == blob:
                raise PermissionError("synthetic sharing violation")
            return original_open(target, *args, **kwargs)

        with mock.patch.object(Path, "open", new=refuse):
            indexed = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual("CONFIG_UNREADABLE", indexed["hits"]["pack.esp"])
        self.assertEqual(str(blob), indexed["unreadable_blocks"][0]["path"])
        self.assertIn("PermissionError",
                      indexed["unreadable_blocks"][0]["reason"])

    def test_c1_over_4_gib_sparsely_oversized_file_fails_closed(self):
        blob = self.folder / "OverHardCap.pdb"
        with blob.open("wb") as handle:
            handle.truncate((4 << 30) + 1)
        indexed = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual("CONFIG_UNREADABLE", indexed["hits"]["pack.esp"])
        self.assertEqual(str(blob), indexed["unreadable_blocks"][0]["path"])
        self.assertIn("4_GIB", indexed["unreadable_blocks"][0]["reason"])

    def test_c2_other_profile_save_blocks_shared_mod_compaction(self):
        other = self.mo2 / "profiles" / "OtherProfile" / "saves"
        other.mkdir(parents=True, exist_ok=True)
        (other / "OtherHero.ess").write_bytes(
            make_sse_save(full=["Pack.esp"], light=["Extra.esl"]))
        # A size-change guard for the current profile must stay scoped.
        from modops_saverefs import newest_save_plugin_sets
        used_current, unknown_current = newest_save_plugin_sets(self.ctx)
        self.assertNotIn("pack.esp", used_current)
        self.assertEqual([], unknown_current)
        indexed = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertEqual([], indexed["saves"][1])
        self.assertIn("pack.esp", indexed["saves"][0])
        approved, reason = compact.preview_one(
            self.ctx, "Pack.esp", provider="Provider", reference_index=indexed)
        self.assertFalse(approved)
        self.assertEqual("SAVE_REFERENCES_PLUGIN", reason)
        self.assertEqual("SAVE_REFERENCES_PLUGIN",
                         compact.preview_one(self.ctx, "Pack.esp",
                                             provider="Provider")[1])
        result = compact.compact_one(self.ctx, "Pack.esp",
                                     provider="Provider", allow=True)
        self.assertEqual("SKIPPED", result["status"])
        self.assertEqual("SAVE_REFERENCES_PLUGIN", result["reason"])

    def test_c2_unknown_other_profile_save_fails_closed(self):
        other = self.mo2 / "profiles" / "UnverifiedProfile" / "saves"
        other.mkdir(parents=True, exist_ok=True)
        (other / "Unreadable.ess").write_bytes(b"TESV_SAVEGAME" + bytes(30))
        indexed = build_reference_index(self.ctx, self.candidates()[:1])
        self.assertTrue(indexed["saves"][1])
        approved, reason = compact.preview_one(
            self.ctx, "Pack.esp", provider="Provider", reference_index=indexed)
        self.assertFalse(approved)
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED", reason)

    def test_c4_progress_prints_per_bounded_file_count(self):
        import contextlib
        import io
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture):
            indexed = build_reference_index(self.ctx, self.candidates()[:1],
                                            progress_every=1)
        self.assertIn("[capacity-index] scanned 1 files", capture.getvalue())
        self.assertIn("candidates=1", capture.getvalue())
        self.assertGreaterEqual(indexed["scanned_files"], 2)


if __name__ == "__main__":
    unittest.main()
