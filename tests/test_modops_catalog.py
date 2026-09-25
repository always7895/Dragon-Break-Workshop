import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops  # noqa: E402


def f(fid, name, version="1.0", category="MAIN", date=0):
    return {"fileId": fid, "name": name, "version": version, "category": category, "date": date}


class ArchiveMatchTests(unittest.TestCase):
    def test_upload_stamp_old_and_new_archive_names(self):
        self.assertEqual(modops.archive_upload("Precision-72347-2-0-4-1674360214.7z"), ("epoch", 1674360214))
        self.assertEqual(modops.archive_upload("TrueHUD 62775 1.1.10 2026-08-31T16-21Z 31i7IoHze.7z"), ("minute", "2026-08-31T16-21"))
        self.assertIsNone(modops.archive_upload("Some Mod.zip"))

    def test_match_by_stamp_then_by_unique_or_main_version(self):
        stamp = int(datetime.datetime(2026, 8, 31, 16, 21, 30, tzinfo=datetime.UTC).timestamp())
        files = [f(1, "TrueHUD", "1.1.10", date=stamp), f(2, "TrueHUD old", "1.1.9", date=stamp - 9999)]
        self.assertEqual(modops.match_nexus_file(files, "TrueHUD 62775 1.1.10 2026-08-31T16-21Z x.7z", "")["fileId"], 1)
        self.assertEqual(modops.match_nexus_file([f(5, "Main", "3.3.0"), f(6, "Patch", "3.3.0", "OPTIONAL")], "", "3.3.0")["fileId"], 5)
        self.assertIsNone(modops.match_nexus_file([f(5, "A", "3.3.0"), f(6, "B", "3.3.0")], "", "3.3.0"))

    def test_resolution_variants_group_by_name_shape(self):
        files = [f(10, "ElSopa - Training Dummies Redone 4k"), f(11, "ElSopa - Training Dummies Redone 2k"),
                 f(12, "ElSopa - Training Dummies Redone 1k"), f(13, "ElSopa - Training Dummies Redone FIX", category="UPDATE")]
        # the installed file is the FIX: the mod name's 2K picks the one group that offers 2K
        self.assertEqual(modops.resolution_variants(files, files[3], "2K"), {"4K": 10, "2K": 11, "1K": 12})
        self.assertEqual(modops.resolution_variants(files, files[1]), {"4K": 10, "2K": 11, "1K": 12})
        self.assertEqual(modops.resolution_variants([f(1, "Water Mod")], f(1, "Water Mod"), "4K"), {})


class PlanTests(unittest.TestCase):
    def test_tier_picks_resolution_and_skips_non_nexus(self):
        catalog = {"entries": [
            {"name": "Clouds - 4K", "enabled": True, "priority": 0, "kind": "nexus", "modid": 1, "version": "1", "fileid": 104,
             "resolution": "4K", "variants": {"1K": 101, "2K": 102, "4K": 104}},
            {"name": "My Patch", "enabled": True, "priority": 1, "kind": "local", "modid": 0, "version": ""},
            {"name": "Pandora Output", "enabled": True, "priority": 2, "kind": "generated", "modid": 0, "version": ""},
            {"name": "Off", "enabled": False, "priority": 3, "kind": "nexus", "modid": 3, "version": "1", "fileid": 9}]}
        ultra, s_ultra = modops.plan_entries(catalog, "ultra")
        low, s_low = modops.plan_entries(catalog, "low")
        self.assertEqual([(e["name"], e["file_id"]) for e in ultra], [("Clouds - 4K", 104)])
        self.assertEqual([(e["name"], e["file_id"]) for e in low], [("Clouds - 1K", 101)])
        self.assertEqual((s_low["local"], s_low["generated"], s_ultra["variant_changes"]), (["My Patch"], ["Pandora Output"], []))


if __name__ == "__main__":
    unittest.main()
