"""P3-T12c-1: a patch file on the page of an installed mod is its own catalogue entry."""
import unittest
from fixture import FakeMO2, modops
import modops_add as addon

URL = "https://www.nexusmods.com/skyrimspecialedition/mods/52130"

class AdditionalFile(FakeMO2, unittest.TestCase):
    FILES = [{"fileId": 100, "category": "MAIN", "name": "Apothecary", "version": "1.3.9"},
             {"fileId": 200, "category": "OPTIONAL", "name": "Apothecary - Rare Curios Patch", "version": "1.0"}]

    def info(self, files, contents):
        return {"name": "Apothecary", "author": "a", "version": "1.3.9", "updated": "2026-01-01", "adult": False,
                "metadata_complete": True, "description": "Anniversary Edition", "files": files, "contents": contents, "requirements": [], "translations": []}

    def setUp(self):
        super().setUp()
        self.main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100, plugins=["Apothecary.esp"], version="1.3.9", archive="Apothecary.zip")
        self.catalog([self.main])
        self.catalogue = modops.load_json(self.ctx.catalogue)
        self.ctx.size = 1500

    def screen(self, file_id, contents, **kw):
        meta = self.info(self.FILES, contents)
        return addon.screen_one(f"{URL}?tab=files&file_id={file_id}", self.catalogue, nexus=lambda m: meta, github=lambda *a: {}, rules={}, ctx=self.ctx, **kw)

    def test_screening_and_apply_rules(self):
        self.assertIn(self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"])["verdict"], ("ALREADY_INSTALLED", "UPDATE_AVAILABLE"))
        row = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        e = row["entry"]
        self.assertEqual(("ACCEPT", (52130, 200), True, True, ["Apothecary - Rare Curios Patch.esp"], None),
                         (row["verdict"], (e["modid"], e["fileid"]), e["name"] != "Apothecary 1.3.9", "Rare Curios Patch" in e["name"], e["plugins"], row["translation_row"]))

        self.assertEqual("ALREADY_INSTALLED", self.screen(100, ["Data/Apothecary.esp"], additional_file=True)["verdict"])
        dup = self.screen(200, ["Data/Apothecary.esp"], additional_file=True)
        self.assertEqual(("REJECT", True), (dup["verdict"], "duplicate plugin" in " ".join(dup["reasons"])))

        bad = self.screen(200, ["Data/Apothecary - Rare Curios Patch.esp"], additional_file=True)
        bad["url"] = URL
        with self.assertRaisesRegex(modops.ModopsError, "duplicate or already installed"):
            addon.apply_selected(self.ctx, self.catalogue, [bad], selected_keys=[addon.selection_key(bad)])

        row["url"], row["entry"]["patch_for"] = URL, ["Apothecary 1.3.9"]
        res = addon.apply_selected(self.ctx, self.catalogue, [row], selected_keys=[addon.selection_key(row)])
        entries = modops.load_json(self.ctx.catalogue)["entries"]
        self.assertEqual((1, [(52130, 100), (52130, 200)], ["Apothecary 1.3.9"], len(entries), True),
                         (len(res["applied"]), sorted((x["modid"], x["fileid"]) for x in entries if x["modid"] == 52130),
                          next(x for x in entries if x.get("fileid") == 200)["patch_for"], len({x["name"].casefold() for x in entries}),
                          "file_id=200" in (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")))

    def test_two_patch_files_and_update_isolation(self):
        files = self.FILES + [{"fileId": 300, "category": "OPTIONAL", "name": "Apothecary - Wyrmstooth Patch", "version": "1.0"}]
        rows = []
        for fid, pl in ((200, "Rare.esp"), (300, "Wyrm.esp")):
            meta = self.info(files, ["Data/" + pl])
            r = addon.screen_one(f"{URL}?file_id={fid}", self.catalogue, nexus=lambda m, meta=meta: meta, github=lambda *a: {}, rules={}, ctx=self.ctx, additional_file=True)
            r["url"], r["entry"]["patch_for"] = URL, ["Apothecary 1.3.9"]
            rows.append(r)
        keys = [addon.selection_key(r) for r in rows]
        res = addon.apply_selected(self.ctx, self.catalogue, rows, selected_keys=keys)
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertEqual((2, 2, True, True), (len(set(keys)), len(res["applied"]), "file_id=200" in page, "file_id=300" in page))

        main = self.entry("Apothecary 1.3.9", kind="nexus", modid=52130, fileid=100, file_name="Apothecary", version="1.3.9")
        patch = self.entry("Apothecary - Rare Curios Patch 1.0", kind="nexus", modid=52130, fileid=200, file_name="Apothecary - Rare Curios Patch", version="1.0", patch_for=["Apothecary 1.3.9"])
        ufiles = [{"fileId": 101, "name": "Apothecary", "version": "2.0", "category": "MAIN"},
                  {"fileId": 200, "name": "Apothecary - Rare Curios Patch", "version": "1.0", "category": "OPTIONAL"},
                  {"fileId": 150, "name": "Apothecary - Old Patch", "version": "0.5", "category": "OLD_VERSION"}]
        names = {r["name"]: r for r in modops.detect_updates(self.ctx, [main, patch], nexus_lookup=lambda m: ufiles, github_lookup=lambda r: "v0") if r["source"] == "nexus"}
        self.assertEqual((101, False), (names["Apothecary 1.3.9"]["fileid"], patch["name"] in names))
        ufiles.append({"fileId": 210, "name": "Apothecary - Rare Curios Patch", "version": "1.1", "category": "OPTIONAL"})
        names2 = {r["name"]: r for r in modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: ufiles, github_lookup=lambda r: "v0") if r["source"] == "nexus"}
        self.assertEqual(210, names2[patch["name"]]["fileid"])
        self.assertEqual([], [r for r in modops.detect_updates(self.ctx, [patch], nexus_lookup=lambda m: ufiles[:1], github_lookup=lambda r: "v0") if r["source"] == "nexus"])

if __name__ == "__main__":
    unittest.main()
