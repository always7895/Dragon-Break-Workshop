"""Add-by-URL is fully offline in this suite: metadata is recorded fixture data."""
import copy
import json
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as addon


class AddURLSmoke(FakeMO2, unittest.TestCase):
    url = "https://www.nexusmods.com/skyrimspecialedition/mods/888"
    def info(self, ident=888, **overrides):
        result = {"name": "Clean Modular Content", "author": "Example author",
                  "version": "1.2", "updated": "2026-11-09", "adult": False,
                  "metadata_complete": True, "description": "Anniversary Edition",
                  "files": [{"fileId": 990, "category": "MAIN",
                             "name": "Clean Modular Content", "version": "1.2"}],
                  "contents": ["Data/Clean.esp", "Data/Textures/blank.dds"],
                  "requirements": [], "translations": []}
        result.update(overrides)
        return result

    def catalogue(self, entries=()):
        self.catalog(list(entries))
        return modops.load_json(self.ctx.catalogue)

    def screen(self, entries=(), info=None, *, url=None, rules=None, file_id=None):
        catalogue = self.catalogue(entries)
        return addon.screen_one(
            url or self.url, catalogue,
            nexus=lambda ident: info or self.info(ident),
            github=lambda repo, tag: {},
            rules=rules or {}, file_id=file_id, ctx=self.ctx)

    def test_url_security_and_different_nexus_game(self):
        self.assertEqual(888, addon.parse_url(self.url + "?tab=files&file_id=990")["modid"])
        self.assertEqual(990, addon.parse_url(self.url + "?file_id=990")["fileid"])
        self.assertEqual("REJECT", addon.parse_url(
            "https://www.nexusmods.com/skyrim/mods/888")["verdict"])
        for url in ("http://www.nexusmods.com/skyrimspecialedition/mods/888",
                    "https://evil.example/mods/1", "https://user:pass@github.com/x/y",
                    "https://github.com/x/y/issues/1"):
            self.assertEqual("UNSUPPORTED_SOURCE", addon.parse_url(url)["verdict"])
        self.assertEqual("github", addon.parse_url(
            "https://github.com/myorg/tool/releases/tag/v1.3")["kind"])

    def test_main_file_choice_ambiguity_and_runtime_preference(self):
        files = [{"fileId": 1, "category": "MAIN", "name": "SE 1.5.97 only"},
                 {"fileId": 2, "category": "MAIN", "name": "AE 1.6.1170+"}]
        self.assertEqual(2, addon.choose_file(files)[0]["fileId"])
        self.assertIsNone(addon.choose_file([dict(x, name="Universal") for x in files])[0])
        self.assertEqual(1, addon.choose_file(files, 1)[0]["fileId"])
        self.assertEqual(["file ID 19 is not available"], addon.choose_file(files, 19)[1])

    def test_accept_and_json_manifest_data(self):
        row = self.screen()
        self.assertEqual("ACCEPT", row["verdict"], row["reasons"])
        self.assertEqual("Clean.esp", row["entry"]["plugins"][0])
        self.assertEqual(990, row["entry"]["fileid"])
        self.assertEqual("Example author", row["author"])
        self.assertTrue(row["manifest"]["known"])

    def test_accepted_and_existing_or_update(self):
        item = self.entry("Already", modid=888, fileid=990, plugins=[])
        self.assertEqual("ALREADY_INSTALLED", self.screen([item])["verdict"])
        item["fileid"] = 900
        self.assertEqual("UPDATE_AVAILABLE", self.screen([item])["verdict"])

    def test_missing_archive_manifest_needs_review(self):
        self.assertEqual("REVIEW", self.screen(info=self.info(contents=None))["verdict"])
        self.assertIn("archive contents unverified",
                      " ".join(self.screen(info=self.info(contents=None))["reasons"]))

    def test_skse_dll_runtime_accept_review_reject(self):
        data = self.info(contents=["SKSE/Plugins/Test.dll"],
                         files=[{"fileId": 990, "category": "MAIN",
                                 "name": "NG AE 1.6.1170+ build", "version": "1.2"}])
        self.assertEqual("ACCEPT", self.screen(info=data)["verdict"])
        self.assertEqual("REVIEW", self.screen(info=self.info(
            contents=["SKSE/Plugins/Test.dll"], description="Untested build",
            name="Unknown DLL"))["verdict"])
        self.assertEqual("REJECT", self.screen(info=self.info(
            contents=["SKSE/Plugins/Test.dll"],
            files=[{"fileId": 990, "category": "MAIN",
                    "name": "SE 1.5.97 only", "version": "1.2"}]))["verdict"])

    def test_duplicate_plugin_and_exclusive_replacement(self):
        existing = self.entry("Installed", modid=14, plugins=["Clean.esp"])
        self.assertEqual("REJECT", self.screen([existing])["verdict"])
        existing["plugins"] = []
        self.assertEqual("REVIEW", self.screen(
            [existing], rules={"exclusive_groups": [
                {"group": "ui-skin", "modids": [14, 888]}]})["verdict"])

    def test_capacity_gate_rejects_new_full_plugin(self):
        existing = self.entry("Mass", plugins=[f"P{i}.esp" for i in range(244)],
                              light=False)
        result = self.screen([existing])
        self.assertEqual("REJECT", result["verdict"])
        self.assertIn("capacity exceeded", " ".join(result["reasons"]))

    def test_requirement_expansion_depth_and_translation(self):
        mapping = {888: self.info(requirements=[{"modId": 889}],
                                  translations=[{"modId": 890, "fileId": 101,
                                                 "name": "Traditional Chinese"}]),
                   889: self.info(name="Requirement One", contents=["Scripts/Requirement.pex"],
                                  files=[{"fileId": 991, "category": "MAIN",
                                          "name": "Requirement archive"}])}
        result = addon.screen_one(self.url, self.catalogue(),
                                  nexus=lambda ident: mapping[ident],
                                  ctx=self.ctx)
        self.assertEqual("ACCEPT", result["verdict"], result["reasons"])
        self.assertEqual("Requirement One", result["also_needed"][0]["name"])
        self.assertEqual(result["also_needed"][0]["entry"]["name"],
                         result["entry"]["requires"][0])
        self.assertEqual("Translation", result["translation"]["category"])
        nested = self.info(requirements=[{"modId": 890}])
        mapping[889] = nested
        mapping[890] = self.info(requirements=[{"modId": 891}])
        result = addon.screen_one(self.url, self.catalogue(),
                                  nexus=lambda ident: mapping[ident],
                                  ctx=self.ctx)
        self.assertEqual("REVIEW", result["verdict"])
        self.assertEqual("REVIEW", result["also_needed"][0]["also_needed"][0]["verdict"])

    def test_screening_report_and_apply_only_accept(self):
        catalogue = self.catalogue()
        accepted = self.screen(info=self.info(contents=["Textures/example.dds"]))
        review = self.screen(info=self.info(name="Unverified", contents=None),
                             url="https://www.nexusmods.com/skyrimspecialedition/mods/889")
        # Avoid fixture identity collision by making a distinct second mod.
        review["entry"]["modid"] = 889
        review["entry"]["name"] = "Unverified"
        reject = self.screen(info=self.info(
            contents=["SKSE/Plugins/A.dll"], description="VR only",
            files=[{"fileId": 990, "category": "MAIN",
                    "name": "VR only", "version": "1.2"}]),
                             url="https://www.nexusmods.com/skyrimspecialedition/mods/890")
        outcome = addon.apply_selected(self.ctx, catalogue,
                                       [accepted, review, reject])
        self.assertEqual(1, len(outcome["applied"]))
        saved = modops.load_json(self.ctx.catalogue)
        self.assertEqual(1, len(saved["entries"]))
        self.assertEqual(888, saved["entries"][0]["modid"])
        self.assertTrue(Path(outcome["backup"]).is_file())
        self.assertTrue(Path(outcome["manual_page"]).is_file())
        doc = addon.make_report(self.ctx, [accepted, review, reject], applied=outcome,
                                lang="zh")
        self.assertEqual("modops.add-report.v1", doc["schema"])
        self.assertEqual(3, len(doc["screened"]))
        self.assertEqual("REJECT", doc["screened"][2]["verdict"])
        self.assertEqual(["Clean Modular Content 1.2"], doc["applied"])
        self.assertIn('"entries": [', self.ctx.catalogue.read_text(encoding="utf-8"))

    def test_github_verified_and_unverified_asset(self):
        fixture = {"name": "Tool", "author": "a", "version": "v1",
                   "updated": "", "adult": False, "metadata_complete": True,
                   "description": "General assets",
                   "files": [{"name": "tool.zip",
                              "digest": "sha256:" + "a" * 64,
                              "browser_download_url":
                              "https://github.com/a/tool/releases/download/v1/tool.zip"}],
                   "contents": ["Textures/tool.dds"]}
        catalog = self.catalogue()
        row = addon.screen_one("https://github.com/a/tool/releases/tag/v1",
                               catalog, github=lambda *x: fixture, ctx=self.ctx)
        self.assertEqual("ACCEPT", row["verdict"], row["reasons"])
        self.assertEqual("a/tool", row["entry"]["repo"])
        fixture["files"][0]["digest"] = None
        self.assertEqual("REVIEW", addon.screen_one(
            "https://github.com/a/tool/releases/tag/v1", catalog,
            github=lambda *x: fixture, ctx=self.ctx)["verdict"])


    def test_apply_paired_translation_and_optional_review(self):
        catalogue = self.catalogue()
        parent = self.screen(info=self.info(
            contents=["Textures/example.dds"], translations=[{"modId": 891, "fileId": 991,
                                       "name": "Traditional Chinese"}]))
        reviewed = self.screen(info=self.info(name="Needs Review", contents=None),
            url="https://www.nexusmods.com/skyrimspecialedition/mods/893")
        reviewed["entry"]["name"] = "Needs Review 1.2"
        # No child/translation is automatically approved; all three are
        # explicitly ticked, including the two REVIEW rows.
        chosen = [addon.selection_key(parent), addon.selection_key(reviewed),
                  addon.selection_key(parent["translation_row"])]
        result = addon.apply_selected(
            self.ctx, catalogue, [parent, reviewed], include_review=True,
            selected_keys=chosen)
        self.assertEqual(3, len(result["applied"]))
        entries = modops.load_json(self.ctx.catalogue)["entries"]
        self.assertEqual({888, 891, 893}, {e["modid"] for e in entries})
        translated = next(e for e in entries if e["modid"] == 891)
        self.assertEqual("Translation", translated["category"])
        self.assertEqual([parent["entry"]["name"]], translated["patch_for"])

    def test_apply_never_includes_rejected_or_missing_dependency(self):
        cat = self.catalogue()
        denied = self.screen(info=self.info(
            contents=["SKSE/Plugins/Bad.dll"], description="VR only"))
        self.assertEqual([], addon.apply_selected(self.ctx, cat, [denied])["applied"])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])

if __name__ == "__main__":
    unittest.main()
