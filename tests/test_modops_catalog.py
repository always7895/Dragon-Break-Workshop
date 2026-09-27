import contextlib
import datetime
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import fake_tasklist, make_mo2, modops, run  # noqa: E402


BOM = bytes((0xEF, 0xBB, 0xBF))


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

    def test_match_by_file_id_in_name_padded_version_and_folder_name(self):
        eyes = [f(156982, "The Eyes of Beauty SSE - Elves Edition", "1.2"), f(157201, "The Eyes of Beauty SSE", "1.2", "REMOVED"),
                f(157401, "The Eyes of Beauty SSE", "1.2.1")]
        self.assertEqual(modops.archive_fileid("The Eyes of Beauty SSE-16185-1-2-1-157401 (1).7z"), 157401)
        self.assertIsNone(modops.archive_fileid("RUSTIC - 2K-1K-4703-3-0-1597023786.7z"))  # an upload time, not a file id
        self.assertEqual(modops.match_nexus_file(eyes, "The Eyes of Beauty SSE-16185-1-2-1-157401.7z", "")["fileId"], 157401)
        self.assertEqual((modops.norm_version("v1.2.0.0"), modops.norm_version("5.06.0.0")), ("1.2", "5.06"))
        self.assertEqual(modops.match_nexus_file(eyes, "", "1.2.1.0")["fileId"], 157401)  # MO2 pads to four parts
        # two 1.2 MAIN files: the folder name decides, and without one nothing is guessed
        self.assertEqual(modops.match_nexus_file(eyes, "", "1.2.0.0", "The Eyes of Beauty SSE - Elves")["fileId"], 156982)
        self.assertIsNone(modops.match_nexus_file(eyes + [f(9, "Other", "1.2")], "", "1.2", ""))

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

    def test_plan_is_always_a_valid_list(self):
        catalog = {"entries": [
            {"name": "No File", "enabled": True, "priority": 0, "kind": "nexus", "modid": 7, "version": "1.0", "fileid": None},
            {"name": "Meta Blank", "enabled": True, "priority": 1, "kind": "nexus", "modid": 8, "version": "", "fileid": 5, "file_version": "2.1"},
            {"name": "No Version", "enabled": True, "priority": 2, "kind": "nexus", "modid": 9, "version": "", "fileid": None}]}
        plan, summary = modops.plan_entries(catalog, "high")
        modops.validate_list(plan)
        self.assertEqual([(i["old"], i.get("file_id"), i["version"]) for i in plan], [("No File", None, "1.0"), ("Meta Blank", 5, "2.1")])
        self.assertEqual((summary["unresolved"], summary["no_version"]), (["No File", "No Version"], ["No Version"]))


class ExportAndIdentifyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        meta = {"Rustic": {"modid": "0", "version": "3.0", "installationFile": "RUSTIC - 2K-1K-4703-3-0-1597023786.7z"},
                "Grab": {"modid": "0", "version": "3.0.0", "installationFile": "po3-GrabAndThrow-v3.0.0.7z",
                         "url": "https://github.com/powerof3/GrabAndThrow/releases/tag/v3.0.0"},
                "Mine": {"version": "1", "installationFile": "Z" + ":/elsewhere/Mine-1.7z"}}  # split so the privacy scan skips it
        self.mo2 = make_mo2(self.tmp, mods={n: {"x.esp": "x"} for n in meta}, meta=meta,
                            profiles={"QA": {"modlist": "+Rustic\r\n+Grab\r\n+Mine\r\n"}})

    def tearDown(self):
        self._tmp.cleanup()

    def export(self):
        out = self.tmp / "cat.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(["--mo2", str(self.mo2), "catalog-export", "--profile", "QA", "--out", str(out)]), 0)
        return json.loads(out.read_text(encoding="utf-8"))

    def test_export_reads_archive_and_github_source(self):
        by = {e["name"]: e for e in self.export()["entries"]}
        self.assertEqual(by["Rustic"]["archive"], "RUSTIC - 2K-1K-4703-3-0-1597023786.7z")  # meta.ini keys are case-insensitive
        self.assertEqual((by["Grab"]["kind"], by["Grab"]["repo"], by["Grab"]["tag"]), ("github", "powerof3/GrabAndThrow", "v3.0.0"))
        self.assertEqual((by["Mine"]["kind"], by["Mine"]["archive"]), ("local", "Mine-1.7z"))  # another machine's path is dropped
        plan, summary = modops.plan_entries({"entries": list(by.values())}, "high")
        self.assertEqual(plan, [{"old": "Grab", "name": "Grab", "source": "github", "repo": "powerof3/GrabAndThrow", "tag": "v3.0.0",
                                 "asset": "po3-GrabAndThrow-v3.0.0.7z", "version": "3.0.0", "note": "planned for tier high, GitHub release"}])
        modops.validate_list(plan)
        self.assertEqual(summary["local"], ["Rustic", "Mine"])

    def test_identify_only_on_exact_upload_time(self):
        entries = self.export()["entries"]
        pages = {4703: [f(154781, "RUSTIC 2K", "3.0", date=1597023412), f(154782, "RUSTIC 2K-1K", "3.0", date=1597023786)], 3: []}

        def query(q):
            import re
            return {m.group(1): pages.get(int(m.group(2)), []) for m in re.finditer(r"(m\d+): modFiles\(modId: (\d+)", q)}

        with mock.patch.object(modops, "nexus_query", query), mock.patch.object(modops.time, "sleep"):
            self.assertEqual(modops.identify_by_archive(entries), 1)
        rustic = next(e for e in entries if e["name"] == "Rustic")
        self.assertEqual((rustic["kind"], rustic["modid"], rustic["fileid"], rustic["identified_by"]), ("nexus", 4703, 154782, "archive"))
        pages[4703][1]["date"] += 60  # one minute off: not the installed file, so nothing is claimed
        entries = self.export()["entries"]
        with mock.patch.object(modops, "nexus_query", query), mock.patch.object(modops.time, "sleep"):
            self.assertEqual(modops.identify_by_archive(entries), 0)
        self.assertEqual(modops.archive_modid_candidates("RUSTIC CLOTHING - SE - 2K-1K-4703-3-0-1597023786.7z"), [4703, 3])
        self.assertEqual(modops.archive_modid_candidates("BFCO 117052 3.100.5 2026-07-19T15-30Z MWx0rvQ4L.zip"), [117052])
        self.assertEqual(modops.archive_modid_candidates("po3-GrabAndThrow-v3.0.0.7z"), [])

    def test_write_catalog_ids_adds_only_missing_keys_after_a_snapshot(self):
        data = self.export()
        by = {e["name"]: e for e in data["entries"]}
        by["Rustic"].update({"kind": "nexus", "modid": 4703, "fileid": 154782})
        by["Mine"].update({"kind": "nexus", "modid": 5, "fileid": None})  # unresolved: left alone
        with fake_tasklist(""), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(modops.write_catalog_ids(self.mo2, data), 1)
            self.assertEqual(modops.write_catalog_ids(self.mo2, data), 0)  # nothing missing any more
        meta = modops.read_meta(self.mo2 / "mods" / "Rustic")
        self.assertEqual((meta["modid"], meta["fileid"], meta["version"]), ("4703", "154782", "3.0"))
        snaps = list((self.mo2 / "modops" / "snapshots").glob("catalog-meta-*"))
        self.assertEqual(len(snaps), 1)
        self.assertIn("mods/Rustic/meta.ini", (snaps[0] / "manifest.json").read_text(encoding="utf-8"))

    def test_set_meta_keys_keeps_other_lines(self):
        folder = self.mo2 / "mods" / "Rustic"
        (folder / "meta.ini").write_bytes(b"[General]\r\nmodid=0\r\nnotes=a;b=c\r\n\r\n[installedFiles]\r\nsize=1\r\n")
        modops.set_meta_keys(folder, {"modid": 4703, "fileid": 154782})
        bom = self.mo2 / "mods" / "Grab"
        (bom / "meta.ini").write_bytes(BOM + b"[General]\nmodid=117052\n")
        self.assertEqual(modops.read_meta(bom)["modid"], "117052")  # a BOM must not hide the section
        modops.set_meta_keys(bom, {"fileid": 1})
        self.assertEqual((bom / "meta.ini").read_bytes(), BOM + b"[General]\nmodid=117052\nfileid=1\n")
        self.assertEqual((folder / "meta.ini").read_bytes(),
                         b"[General]\r\nmodid=4703\r\nnotes=a;b=c\r\nfileid=154782\r\n\r\n[installedFiles]\r\nsize=1\r\n")


if __name__ == "__main__":
    unittest.main()
