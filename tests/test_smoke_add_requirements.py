import unittest
from unittest import mock

from fixture import FakeMO2, modops, po, ae, at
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
        at(
            (([889], 889)) == ((row["requires_modids"], row["also_needed"][0]["entry"]["modid"]))
            and (889 in seen and row["also_needed"][0]["entry"]["name"] in row["entry"]["requires"])
        )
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
        ae("ACCEPT", row["verdict"], row["reasons"])
        ae(([888], ["Local USSEP"], [30379, 266, 106441]),
                         (seen, row["entry"]["requires"], row["requires_modids"]))
        rules = {"provided_requirements": {"266": "Missing Entry"}}
        row, _ = self.screen([], [
            {"modId": "0", "modName": "Tool", "url": "https://example.invalid/", "externalRequirement": True},
            {"name": "Anniversary Edition", "dlcName": "Anniversary Edition", "externalRequirement": True},
        ], rules)
        at(("REVIEW") == (row["verdict"]) and ("off-site or DLC requirement") in (row["reasons"]))
        _, seen = self.screen([], [{"modId": "266", "modName": "USSEP", "url": "", "externalRequirement": False}], rules)
        self.assertIn(266, seen)

    def test_file_contents_paged_filtered_and_owner_checked(self):
        pages = [
            {"all": {"totalCount": 3, "nodes": [{"modId": 888, "filePath": "a.dds"}]},
             "sel": {"totalCount": 2, "nodes": [{"modId": 888, "filePath": p}]}}
            for p in ("A.esp", "fomod/ModuleConfig.xml")
        ]
        calls = []
        with po(modops, "nexus_query", se=lambda q, v: (calls.append((q, v)), pages[len(calls) - 1])[1]):
            found = addon.nexus_file_contents(888, 990, page=1)
        at(
            ((['A.esp', 'fomod/ModuleConfig.xml'], [0, 1])) == (([n['filePath'] for n in found], [v['offset'] for _, v in calls]))
            and ('fileExtensionExact:[{value:".esp"}') in (calls[0][0])
        )
        manifest = addon.manifest_paths(found)
        at(manifest["known"] and manifest["fomod"])
        pluginless = {"all": {"totalCount": 5, "nodes": [{"modId": 888, "filePath": "t/x.dds"}]},
                      "sel": {"totalCount": 0, "nodes": []}}
        with po(modops, "nexus_query", pluginless):
            manifest = addon.manifest_paths(addon.nexus_file_contents(888, 990))
        ae((True, []), (manifest["known"], manifest["plugins"]))
        empty = {"all": {"totalCount": 0, "nodes": []}, "sel": {"totalCount": 0, "nodes": []}}
        other = {"all": {"totalCount": 1, "nodes": [{"modId": 7, "filePath": "x.esp"}]},
                 "sel": {"totalCount": 1, "nodes": [{"modId": 7, "filePath": "x.esp"}]}}
        for payload in (empty, other, {"sel": None}):
            with po(modops, "nexus_query", payload):
                self.assertIsNone(addon.nexus_file_contents(888, 990))
        with po(modops, "nexus_query", se=modops.ModopsError("schema")):
            self.assertIsNone(addon.nexus_file_contents(888, 990))
