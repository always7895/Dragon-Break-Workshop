"""Offline checks for the current Nexus GraphQL schema in add screening."""
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as addon


class AddRequirementSchema(FakeMO2, unittest.TestCase):
    url = "https://www.nexusmods.com/skyrimspecialedition/mods/888"

    def info(self, requirements, **overrides):
        result = {
            "name": "Clean Modular Content", "author": "Example author", "version": "1.2",
            "updated": "2026-11-09", "adult": False, "metadata_complete": True, "description": "",
            "files": [{"fileId": 990, "category": "MAIN", "name": "Clean Modular Content", "version": "1.2"}],
            "contents": ["Data/Textures/blank.dds"], "requirements": requirements, "translations": [],
        }
        result.update(overrides)
        return result

    def screen(self, entries, requirements, rules):
        self.catalog(list(entries))
        catalogue, seen = modops.load_json(self.ctx.catalogue), []
        nexus = lambda ident: (seen.append(ident), self.info(requirements if ident == 888 else []))[1]
        return addon.screen_one(self.url, catalogue, nexus=nexus, github=lambda _r, _t: {}, rules=rules, ctx=self.ctx), seen

    def test_requirement_screening_and_providers(self):
        row, seen = self.screen([], [{"modId": "889", "modName": "Dependency", "url": "", "externalRequirement": False}], {})
        self.assertEqual(([889], 889), (row["requires_modids"], row["also_needed"][0]["entry"]["modid"]))
        self.assertTrue(889 in seen and row["also_needed"][0]["entry"]["name"] in row["entry"]["requires"])

        local = self.entry("Local USSEP", kind="local", modid=0, plugins=[])
        rules = {"provided_requirements": {"host:silverlock.org": "bootstrap", "30379": "bootstrap",
                                           "106441": "runtime", "266": "Local USSEP"}}
        row, seen = self.screen([local], [
            {"modId": "0", "modName": "SKSE64", "url": "https://skse.silverlock.org/", "externalRequirement": True},
            {"modId": "30379", "modName": "SKSE", "url": "", "externalRequirement": False},
            {"modId": "266", "modName": "USSEP", "url": "", "externalRequirement": False},
            {"modId": "106441", "modName": "BEES", "url": "", "externalRequirement": False},
            {"name": "Dawnguard", "dlcName": "Dawnguard", "externalRequirement": True},
        ], rules)
        self.assertEqual("ACCEPT", row["verdict"], row["reasons"])
        self.assertEqual(([888], ["Local USSEP"], [30379, 266, 106441]),
                         (seen, row["entry"]["requires"], row["requires_modids"]))

        rules = {"provided_requirements": {"266": "Missing Entry"}}
        row, _ = self.screen([], [
            {"modId": "0", "modName": "Tool", "url": "https://example.invalid/", "externalRequirement": True},
            {"name": "Anniversary Edition", "dlcName": "Anniversary Edition", "externalRequirement": True},
        ], rules)
        self.assertEqual("REVIEW", row["verdict"])
        self.assertIn("off-site or DLC requirement", row["reasons"])
        _, seen = self.screen([], [{"modId": "266", "modName": "USSEP", "url": "", "externalRequirement": False}], rules)
        self.assertIn(266, seen)

    def test_file_contents_paged_filtered_and_owner_checked(self):
        pages = [
            {"all": {"totalCount": 3, "nodes": [{"modId": 888, "filePath": "a.dds"}]},
             "sel": {"totalCount": 2, "nodes": [{"modId": 888, "filePath": p}]}}
            for p in ("A.esp", "fomod/ModuleConfig.xml")
        ]
        calls = []
        with mock.patch.object(modops, "nexus_query",
                               side_effect=lambda q, v: (calls.append((q, v)), pages[len(calls) - 1])[1]):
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
        self.assertEqual((True, []), (manifest["known"], manifest["plugins"]))
        empty = {"all": {"totalCount": 0, "nodes": []}, "sel": {"totalCount": 0, "nodes": []}}
        other = {"all": {"totalCount": 1, "nodes": [{"modId": 7, "filePath": "x.esp"}]},
                 "sel": {"totalCount": 1, "nodes": [{"modId": 7, "filePath": "x.esp"}]}}
        for payload in (empty, other, {"sel": None}):
            with mock.patch.object(modops, "nexus_query", return_value=payload):
                self.assertIsNone(addon.nexus_file_contents(888, 990))
        with mock.patch.object(modops, "nexus_query", side_effect=modops.ModopsError("schema")):
            self.assertIsNone(addon.nexus_file_contents(888, 990))


if __name__ == "__main__":
    unittest.main()
