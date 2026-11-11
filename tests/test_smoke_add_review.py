"""Review-owned add-by-URL fixes: no network, no launcher or game."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as add


class AddReviewSmoke(FakeMO2, unittest.TestCase):
    url = "https://www.nexusmods.com/skyrimspecialedition/mods/888"

    def setUp(self):
        super().setUp()
        self.catalog([])
        self.ctx.command = "add"

    def info(self, **kw):
        data = {"name": "Base Asset", "author": "Test Author",
                "version": "1.2", "updated": "2026-11-10", "adult": False,
                "metadata_complete": True, "description": "An unrelated page body",
                "files": [{"fileId": 990, "category": "MAIN",
                           "name": "Base Asset 1.2", "version": "1.2"}],
                "contents": ["Data/Base Asset.esp", "Textures/example.dds"],
                "requirements": [], "translations": []}
        data.update(kw)
        return data

    def screen(self, **kw):
        dataset = kw.pop("dataset", self.info())
        catalogue = modops.load_json(self.ctx.catalogue)
        return add.screen_one(self.url, catalogue, ctx=self.ctx,
                              nexus=lambda _: dataset, rules=kw.pop("rules", {}),
                              **kw)

    def test_au7_url_dot_segments_repeated_fileid_and_option_paste(self):
        for url in ("https://github.com/../..",
                    "https://github.com/a/../releases/tag/v1",
                    "https://github.com/a/b/releases/tag/..",
                    self.url + "?file_id=1&file_id=2",
                    "--apply", "https://github.com/a/b\\\" --apply"):
            with self.subTest(url=url):
                self.assertEqual("UNSUPPORTED_SOURCE", add.parse_url(url)["verdict"])

    def test_au3_requirement_content_fomod_and_file_only_runtime(self):
        self.assertEqual("REVIEW", self.screen(dataset=self.info(
            requirements_unverified=True))["verdict"])
        self.assertEqual("REVIEW", self.screen(dataset=self.info(
            contents=[]))["verdict"])
        contents = ["fomod/ModuleConfig.xml", "Data/Some.esp"]
        self.assertEqual("REVIEW", self.screen(dataset=self.info(
            contents=contents))["verdict"])
        self.assertEqual("ACCEPT", self.screen(
            dataset=self.info(contents=contents),
            rules={"fomod_choices": {"888:990": ["Fixed choice"]}})["verdict"])
        self.assertEqual("REVIEW", self.screen(dataset=self.info(
            contents=["SKSE/Plugins/Foo.dll"], description="Requires Address Library",
            files=[{"fileId": 990, "name": "Unknown.zip",
                    "category": "MAIN", "version": "1.2"}]))["verdict"])
        self.assertEqual("ACCEPT", self.screen(dataset=self.info(
            contents=["SKSE/Plugins/Foo.dll"],
            files=[{"fileId": 990, "name": "NG AE 1.6.1170+",
                    "category": "MAIN", "version": "1.2"}]))["verdict"])

    def test_au4_legacy_regex_both_and_permission_text(self):
        data = self.info(contents=["SKSE/Plugins/Foo.dll"],
                         files=[{"fileId": 990, "name":
                                 "Supports SE 1.5.97 and AE 1.6.1170+",
                                 "category": "MAIN", "version": "1.2"}])
        self.assertEqual("ACCEPT", self.screen(dataset=data)["verdict"])
        data["files"][0]["name"] = "SE 1.5.97 only and AE 1.6.1170+"
        self.assertEqual("REVIEW", self.screen(dataset=data)["verdict"])
        data["files"][0]["name"] = "For personal use only"
        self.assertEqual("REVIEW", self.screen(dataset=data)["verdict"])
        self.assertFalse(add.BAD_RUNTIME.search("For personal use only"))

    def test_au5_translation_own_choice_version_and_mandarin(self):
        translation = {"modId": 891, "fileId": 991,
                       "name": "Traditional Chinese for Base Asset",
                       "version": "1.1", "contents": ["Translate.esp"],
                       "files": [{"fileId": 991, "name": "Translate.esp", "version": "1.1"}]}
        row = self.screen(dataset=self.info(translations=[translation]))
        self.assertIsNotNone(row["translation_row"])
        trans = row["translation_row"]
        self.assertEqual("REVIEW", trans["verdict"])
        self.assertEqual(991, trans["file_id"])
        self.assertTrue(trans["files"])
        self.assertEqual(1000, trans["tier"])
        visible = add.screened_rows([row])
        self.assertEqual(2, len(visible))
        self.assertEqual([add.selection_key(row), add.selection_key(trans)],
                         [r["selection_key"] for r in visible])
        translation["version"] = "1.2"
        self.assertEqual("ACCEPT", self.screen(
            dataset=self.info(translations=[translation]))["translation_row"]["verdict"])
        translation["name"] = "Mandarin for Base Asset"
        self.assertIsNone(self.screen(
            dataset=self.info(translations=[translation]))["translation_row"])

    def test_au5_translations_and_requirements_cannot_be_silently_added(self):
        depurl = "https://www.nexusmods.com/skyrimspecialedition/mods/889"
        base = self.info(requirements=[{"modId": 889}],
                         translations=[{"modId": 891, "fileId": 991,
                                        "version": "1.2", "name": "Traditional Chinese",
                                        "contents": ["Textures/CHT.dds"]}])
        child = self.info(name="Dependency", contents=["Meshes/dep.nif"],
                          files=[{"fileId": 992, "category": "MAIN",
                                  "name": "Dependency v1", "version": "1.2"}])
        catalog = modops.load_json(self.ctx.catalogue)
        rows = [add.screen_one(self.url, catalog, ctx=self.ctx,
                               nexus=lambda modid: {888: base, 889: child}[modid])]
        doc = add.make_report(self.ctx, rows)
        names = [r["kind"] for r in doc["screened"]]
        self.assertEqual(["mod", "mod", "translation"], names)
        self.assertEqual(3, len(doc["screened"]))
        selected = [add.selection_key(rows[0])]
        with self.assertRaisesRegex(modops.ModopsError, "dependency"):
            add.apply_selected(self.ctx, catalog, rows, selected_keys=selected)
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])
        selected = [r["selection_key"] for r in doc["screened"]
                    if r["kind"] != "translation"]
        applied = add.apply_selected(self.ctx, catalog, rows, selected_keys=selected)
        self.assertEqual(2, len(applied["applied"]))
        self.assertEqual({888, 889},
                         {r["modid"] for r in modops.load_json(self.ctx.catalogue)["entries"]})

    def test_au9_from_report_exact_selection_and_stale_rejection(self):
        cat = modops.load_json(self.ctx.catalogue)
        row = self.screen()
        doc = add.make_report(self.ctx, [row])
        path = self.ctx.profile_dir / "modops-add-report.json"
        key = doc["screened"][0]["selection_key"]
        with mock.patch.object(add, "nexus_metadata",
                               side_effect=AssertionError("no metadata requests")):
            result = add.apply_from_report(self.ctx, cat, path, [key])
        self.assertEqual(1, len(result["applied"]))
        # The old report is tied to the prior catalogue and is no longer usable.
        with self.assertRaisesRegex(modops.ModopsError, "catalogue changed"):
            add.apply_from_report(self.ctx, modops.load_json(self.ctx.catalogue),
                                  path, [key])
        self.assertEqual(1, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_au9_report_fileid_and_review_optin(self):
        cat = modops.load_json(self.ctx.catalogue)
        row = self.screen(dataset=self.info(contents=None))
        self.assertEqual("REVIEW", row["verdict"])
        doc = add.make_report(self.ctx, [row])
        path = self.ctx.profile_dir / "modops-add-report.json"
        key = doc["screened"][0]["selection_key"]
        with self.assertRaisesRegex(modops.ModopsError, "include-review"):
            add.apply_from_report(self.ctx, cat, path, [key])
        tampered = modops.load_json(path)
        tampered["screened"][0]["file_id"] = 992
        modops.write_json(path, tampered)
        with self.assertRaisesRegex(modops.ModopsError, "file ID"):
            add.apply_from_report(self.ctx, cat, path, [key], include_review=True)

    def test_au8_one_grow_plan_per_multi_url_and_cached_requirements(self):
        catalog = modops.load_json(self.ctx.catalogue)
        base = self.info(requirements=[{"modId": 889}], contents=["A.esp"])
        dependent = self.info(name="Support", contents=["B.esp"],
                              files=[{"fileId": 992, "category": "MAIN",
                                      "name": "Support", "version": "1.2"}])
        calls = []
        def metadata(modid):
            calls.append(modid)
            return {888: base, 889: dependent}[modid]
        with mock.patch.object(modops, "grow_plan", wraps=modops.grow_plan) as grown:
            rows = add.screen_urls([self.url, self.url], catalog, ctx=self.ctx,
                                   nexus=metadata)
        self.assertEqual([888, 889], calls)
        self.assertEqual(1, grown.call_count)
        self.assertEqual(2, len(rows))

    def test_au2_new_in_real_1057_rows_installs_at_selected_1000(self):
        original = modops.load_json(
            Path(__file__).resolve().parents[1] / "config" / "modlist-catalog.json")
        self.assertEqual(1057, len(original["entries"]))
        modops.write_catalogue(self.ctx.catalogue, original)
        self.ctx.size = 1000
        url = "https://www.nexusmods.com/skyrimspecialedition/mods/999997"
        info = self.info(contents=["Textures/option.dds"])
        new = add.screen_one(url, original, ctx=self.ctx,
                             nexus=lambda _: info)
        self.assertEqual(1000, new["entry"]["tier"])
        # Without the owner's installed headers, the real catalogue is
        # conservatively over full-plugin capacity, so fail closed.
        self.assertEqual("REJECT", new["verdict"])
        self.assertIn("capacity exceeded at selected size 1000",
                      " ".join(new["reasons"]))
        self.assertEqual(1057, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_au8_pending_click_page_survives_new_accepted_row(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        page = self.ctx.downloads / "modops-nexus-click.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        modops.nexus_click_page(
            [{"name": "Earlier pending", "modid": 777, "fileid": 666}],
            page)
        row = self.screen()
        outcome = add.apply_selected(self.ctx, catalogue, [row])
        self.assertTrue(Path(outcome["manual_page"]).is_file())
        names = Path(outcome["manual_page"]).read_text(encoding="utf-8")
        self.assertIn("Earlier pending", names)
        self.assertIn("Base Asset", names)


    def test_au6_functional_exclusives_and_word_boundaries(self):
        rules = modops.load_json(
            Path(__file__).resolve().parents[1] / "config" / "modops-rules.json")
        members = [self.entry("Azurite Weathers III", modid=0),
                   self.entry("Community Shaders", modid=86492),
                   self.entry("XP32 Maximum Skeleton", modid=1988)]
        catalogue = {"entries": members}
        self.assertEqual("weather", add._exclusive(
            catalogue, rules, 998, name="New Weathers Overhaul")[0])
        self.assertEqual("enb-cs", add._exclusive(
            catalogue, rules, 999, name="Photorealistic ENB")[0])
        for name in ("Weathered Rocks", "Glenbrook ENBbridge",
                     "New Weathers Addon", "Ultra Weathers Skin"):
            with self.subTest(name=name):
                self.assertEqual((None, []), add._exclusive(
                    catalogue, rules, 999, name=name))

    def test_au7_multi_url_file_id_and_option_positional_refused(self):
        from types import SimpleNamespace
        import unittest.mock as mock
        args = SimpleNamespace(urls=[self.url, self.url], file_id=990,
                               apply=False, from_report=None, select=[],
                               lang="en", include_review=False)
        with mock.patch.object(modops, "Context", return_value=self.ctx):
            with self.assertRaisesRegex(modops.ModopsError,
                                        "--file-id requires exactly one URL"):
                add.run_add(args)
        args.apply = True
        args.urls = ["--apply"]
        with mock.patch.object(modops, "Context", return_value=self.ctx):
            with self.assertRaisesRegex(modops.ModopsError,
                                        "option-like positional URLs"):
                add.run_add(args)
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])

    def test_au8_five_reason_cap_preserves_severe_rejection(self):
        row = {"reasons": ["minor-" + str(n) for n in range(5)],
               "verdict": "REVIEW"}
        add._reason(row, "capacity exceeded and this is the reason", "REJECT")
        self.assertEqual("REJECT", row["verdict"])
        self.assertEqual(5, len(row["reasons"]))
        self.assertIn("capacity exceeded", row["reasons"][-1])

if __name__ == "__main__":
    unittest.main()
