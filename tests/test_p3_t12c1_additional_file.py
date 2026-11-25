"""P3-T12c-1: a patch file on the page of an installed mod is its own catalogue entry."""
import unittest

from fixture import FakeMO2, modops
import modops_add as addon

URL = "https://www.nexusmods.com/skyrimspecialedition/mods/52130"


class AdditionalFile(FakeMO2, unittest.TestCase):
    def info(self, files, contents):
        return {"name": "Apothecary", "author": "a", "version": "1.3.9", "updated": "2026-01-01",
                "adult": False, "metadata_complete": True, "description": "Anniversary Edition",
                "files": files, "contents": contents, "requirements": [], "translations": []}

    FILES = [{"fileId": 100, "category": "MAIN", "name": "Apothecary", "version": "1.3.9"},
             {"fileId": 200, "category": "OPTIONAL", "name": "Apothecary - Rare Curios Patch", "version": "1.0"}]

    def setUp(self):
        super().setUp()
        self.main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100,
                               plugins=["Apothecary.esp"], version="1.3.9", archive="Apothecary.zip")
        self.catalog([self.main])
        self.catalogue = modops.load_json(self.ctx.catalogue)
        self.ctx.size = 1500

    def screen(self, file_id, contents, **kw):
        meta = self.info(self.FILES, contents)
        return addon.screen_one(URL + "?tab=files&file_id=%d" % file_id, self.catalogue,
                                nexus=lambda m: meta, github=lambda *a: {}, rules={}, ctx=self.ctx, **kw)

    def test_default_path_still_blocks_the_installed_page(self):
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"])
        self.assertIn(row["verdict"], ("ALREADY_INSTALLED", "UPDATE_AVAILABLE"))

    def test_additional_file_is_screened_as_its_own_entry(self):
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        self.assertEqual("ACCEPT", row["verdict"], row["reasons"])
        entry = row["entry"]
        self.assertEqual((52130, 200), (entry["modid"], entry["fileid"]))
        self.assertNotEqual("Apothecary 1.3.9", entry["name"])
        self.assertIn("Rare Curios Patch", entry["name"])
        self.assertEqual(["Apothecary - Rare Curios Patch.esp"], entry["plugins"])
        self.assertIsNone(row["translation_row"])

    def test_same_file_or_colliding_plugin_is_still_refused(self):
        row = self.screen(100, ["Data/Apothecary.esp"], additional_file=True)
        self.assertEqual("ALREADY_INSTALLED", row["verdict"])
        row = self.screen(200, ["Data/Apothecary.esp"], additional_file=True)
        self.assertEqual("REJECT", row["verdict"])
        self.assertIn("duplicate plugin", " ".join(row["reasons"]))

    def test_apply_writes_two_entries_for_one_modid(self):
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        row["url"] = URL
        row["entry"]["patch_for"] = ["Apothecary 1.3.9"]
        result = addon.apply_selected(self.ctx, self.catalogue, [row], selected_keys=[addon.selection_key(row)])
        self.assertEqual(1, len(result["applied"]))
        entries = modops.load_json(self.ctx.catalogue)["entries"]
        pairs = [(e["modid"], e["fileid"]) for e in entries if e["modid"] == 52130]
        self.assertEqual([(52130, 100), (52130, 200)], sorted(pairs))
        patch = next(e for e in entries if e.get("fileid") == 200)
        self.assertEqual(["Apothecary 1.3.9"], patch["patch_for"])
        self.assertEqual(len({e["name"].casefold() for e in entries}), len(entries))
        # the two entries need their own exact archives on the click page
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertIn("file_id=200", page)

    def test_apply_without_patch_for_still_rejects_a_second_file(self):
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        row["url"] = URL
        with self.assertRaises(modops.ModopsError) as caught:
            addon.apply_selected(self.ctx, self.catalogue, [row], selected_keys=[addon.selection_key(row)])
        self.assertIn("duplicate or already installed", str(caught.exception))

    def test_two_patch_files_of_one_page_are_two_entries(self):
        files = self.FILES + [{"fileId": 300, "category": "OPTIONAL",
                               "name": "Apothecary - Wyrmstooth Patch", "version": "1.0"}]
        meta = self.info(files, ["Data/x.esp"])
        rows = []
        for fid, plugin in ((200, "Rare.esp"), (300, "Wyrm.esp")):
            meta = dict(meta, contents=["Data/" + plugin])
            row = addon.screen_one(URL + "?file_id=%d" % fid, self.catalogue, nexus=lambda m, meta=meta: meta,
                                   github=lambda *a: {}, rules={}, ctx=self.ctx, additional_file=True)
            row["url"] = URL
            row["entry"]["patch_for"] = ["Apothecary 1.3.9"]
            rows.append(row)
        keys = [addon.selection_key(r) for r in rows]
        self.assertEqual(2, len(set(keys)))
        result = addon.apply_selected(self.ctx, self.catalogue, rows, selected_keys=keys)
        self.assertEqual(2, len(result["applied"]))
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertIn("file_id=200", page)
        self.assertIn("file_id=300", page)

    def test_update_never_replaces_a_patch_entry_with_the_main_file(self):
        main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100,
                          file_name="Apothecary", version="1.3.9")
        patch = self.entry("Apothecary - Rare Curios Patch 1.0", kind="nexus", modid=52130, fileid=200,
                           file_name="Apothecary - Rare Curios Patch", version="1.0",
                           patch_for=["Apothecary 1.3.9"])
        files = [{"fileId": 101, "name": "Apothecary", "version": "2.0", "category": "MAIN"},
                 {"fileId": 200, "name": "Apothecary - Rare Curios Patch", "version": "1.0", "category": "OPTIONAL"},
                 {"fileId": 150, "name": "Apothecary - Old Patch", "version": "0.5", "category": "OLD_VERSION"}]
        rows = modops.detect_updates(self.ctx, [main, patch], nexus_lookup=lambda m: files,
                                     github_lookup=lambda r: "v0")
        names = {r["name"]: r for r in rows if r["source"] == "nexus"}
        self.assertEqual(101, names["Apothecary 1.3.9"]["fileid"])
        self.assertNotIn(patch["name"], names)
        # a newer file of the same patch line is still an update for the patch entry
        files.append({"fileId": 210, "name": "Apothecary - Rare Curios Patch", "version": "1.1",
                      "category": "OPTIONAL"})
        rows = modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: files,
                                     github_lookup=lambda r: "v0")
        names = {r["name"]: r for r in rows if r["source"] == "nexus"}
        self.assertEqual(210, names[patch["name"]]["fileid"])
        # no file of the patch line left: no update, never the main file
        rows = modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: files[:1],
                                     github_lookup=lambda r: "v0")
        self.assertEqual([], [r for r in rows if r["source"] == "nexus"])


if __name__ == "__main__":
    unittest.main()
