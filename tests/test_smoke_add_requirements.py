"""Offline checks for the current Nexus GraphQL schema in add screening."""
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as addon


class AddRequirementSchema(FakeMO2, unittest.TestCase):
    url = "https://www.nexusmods.com/skyrimspecialedition/mods/888"

    def info(self, requirements, **overrides):
        result = {"name": "Clean Modular Content", "author": "Example author",
                  "version": "1.2", "updated": "2026-11-09", "adult": False,
                  "metadata_complete": True, "description": "",
                  "files": [{"fileId": 990, "category": "MAIN",
                             "name": "Clean Modular Content", "version": "1.2"}],
                  "contents": ["Data/Textures/blank.dds"],
                  "requirements": requirements, "translations": []}
        result.update(overrides)
        return result

    def screen(self, entries, requirements, rules):
        self.catalog(list(entries))
        catalogue = modops.load_json(self.ctx.catalogue)
        seen = []

        def nexus(ident):
            seen.append(ident)
            return self.info(requirements if ident == 888 else [])
        row = addon.screen_one(self.url, catalogue, nexus=nexus,
                               github=lambda repo, tag: {}, rules=rules, ctx=self.ctx)
        return row, seen

    def test_string_requirement_ids_are_screened(self):
        row, seen = self.screen([], [{"modId": "889", "modName": "Dependency",
                                      "url": "", "externalRequirement": False}], {})
        self.assertEqual([889], row["requires_modids"])
        self.assertIn(889, seen)
        self.assertEqual(row["also_needed"][0]["entry"]["modid"], 889)
        self.assertIn(row["also_needed"][0]["entry"]["name"], row["entry"]["requires"])

    def test_provided_requirements_bootstrap_host_dlc_and_local_entry(self):
        local = self.entry("Local USSEP", kind="local", modid=0, plugins=[])
        rules = {"provided_requirements": {"host:silverlock.org": "bootstrap",
                                           "30379": "bootstrap", "106441": "runtime",
                                           "266": "Local USSEP"}}
        row, seen = self.screen([local], [
            {"modId": "0", "modName": "SKSE64", "url": "https://skse.silverlock.org/",
             "externalRequirement": True},
            {"modId": "30379", "modName": "SKSE", "url": "", "externalRequirement": False},
            {"modId": "266", "modName": "USSEP", "url": "", "externalRequirement": False},
            {"modId": "106441", "modName": "BEES", "url": "", "externalRequirement": False},
            {"name": "Dawnguard", "dlcName": "Dawnguard", "externalRequirement": True}], rules)
        self.assertEqual("ACCEPT", row["verdict"], row["reasons"])
        self.assertEqual([888], seen)
        self.assertEqual(["Local USSEP"], row["entry"]["requires"])
        self.assertEqual([30379, 266, 106441], row["requires_modids"])

    def test_unmapped_offsite_and_unavailable_provider_need_review(self):
        rules = {"provided_requirements": {"266": "Missing Entry"}}
        row, seen = self.screen([], [
            {"modId": "0", "modName": "Tool", "url": "https://example.invalid/",
             "externalRequirement": True},
            {"name": "Anniversary Edition", "dlcName": "Anniversary Edition",
             "externalRequirement": True}], rules)
        self.assertEqual("REVIEW", row["verdict"])
        self.assertIn("off-site or DLC requirement", row["reasons"])
        row, seen = self.screen([], [{"modId": "266", "modName": "USSEP", "url": "",
                                      "externalRequirement": False}], rules)
        self.assertIn(266, seen)  # an unknown provider name never hides the requirement

    def test_file_contents_paged_filtered_and_owner_checked(self):
        pages = [
            {"all": {"totalCount": 3, "nodes": [{"modId": 888, "filePath": "a.dds"}]},
             "sel": {"totalCount": 2, "nodes": [{"modId": 888, "filePath": "A.esp"}]}},
            {"all": {"totalCount": 3, "nodes": [{"modId": 888, "filePath": "a.dds"}]},
             "sel": {"totalCount": 2, "nodes": [{"modId": 888, "filePath": "fomod/ModuleConfig.xml"}]}}]
        calls = []

        def fake(query, variables):
            calls.append((query, variables))
            return pages[len(calls) - 1]
        with mock.patch.object(modops, "nexus_query", side_effect=fake):
            found = addon.nexus_file_contents(888, 990, page=1)
        self.assertEqual(["A.esp", "fomod/ModuleConfig.xml"], [n["filePath"] for n in found])
        self.assertEqual([0, 1], [v["offset"] for _, v in calls])
        self.assertIn('fileExtensionExact:[{value:".esp"}', calls[0][0])
        manifest = addon.manifest_paths(found)
        self.assertTrue(manifest["known"] and manifest["fomod"])
        pluginless = {"all": {"totalCount": 5, "nodes": [{"modId": 888, "filePath": "t/x.dds"}]},
                      "sel": {"totalCount": 0, "nodes": []}}
        with mock.patch.object(modops, "nexus_query", return_value=pluginless):
            manifest = addon.manifest_paths(addon.nexus_file_contents(888, 990))
        self.assertTrue(manifest["known"])
        self.assertEqual([], manifest["plugins"])
        empty = {"all": {"totalCount": 0, "nodes": []}, "sel": {"totalCount": 0, "nodes": []}}
        other = {"all": {"totalCount": 1, "nodes": [{"modId": 7, "filePath": "x.esp"}]},
                 "sel": {"totalCount": 1, "nodes": [{"modId": 7, "filePath": "x.esp"}]}}
        for payload in (empty, other, {"sel": None}):
            with mock.patch.object(modops, "nexus_query", return_value=payload):
                self.assertIsNone(addon.nexus_file_contents(888, 990))
        with mock.patch.object(modops, "nexus_query",
                               side_effect=modops.ModopsError("schema")):
            self.assertIsNone(addon.nexus_file_contents(888, 990))


if __name__ == "__main__":
    unittest.main()
