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
            result = add.apply_from_report(
                self.ctx, cat, path, [key],
                report_sha256=doc["screened_sha256"])
        self.assertEqual(1, len(result["applied"]))
        # The old report is tied to the prior catalogue and is no longer usable.
        with self.assertRaisesRegex(modops.ModopsError, "catalogue changed"):
            add.apply_from_report(self.ctx, modops.load_json(self.ctx.catalogue),
                                  path, [key], report_sha256=doc["screened_sha256"])
        self.assertEqual(1, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_au9_report_fileid_and_review_optin(self):
        cat = modops.load_json(self.ctx.catalogue)
        row = self.screen(dataset=self.info(contents=None))
        self.assertEqual("REVIEW", row["verdict"])
        doc = add.make_report(self.ctx, [row])
        path = self.ctx.profile_dir / "modops-add-report.json"
        key = doc["screened"][0]["selection_key"]
        with self.assertRaisesRegex(modops.ModopsError, "include-review"):
            add.apply_from_report(
                self.ctx, cat, path, [key],
                report_sha256=doc["screened_sha256"])
        tampered = modops.load_json(path)
        tampered["screened"][0]["file_id"] = 992
        modops.write_json(path, tampered)
        with self.assertRaisesRegex(modops.ModopsError, "file ID"):
            add.apply_from_report(
                self.ctx, cat, path, [key], include_review=True,
                report_sha256=doc["screened_sha256"])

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
        self.assertEqual(1, len(rows))  # identical source/file identities are collapsed

    def test_au2_new_in_real_catalogue_installs_at_selected_1000(self):
        original = modops.load_json(
            Path(__file__).resolve().parents[1] / "config" / "modlist-catalog.json")
        self.assertEqual(1562, len(original["entries"]))
        self.assertEqual(1062, sum(
            e.get("tier", 1000) == 1000 for e in original["entries"]))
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
        self.assertEqual(1562, len(modops.load_json(self.ctx.catalogue)["entries"]))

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

    def test_a1_review_dependency_is_mandatory_even_with_five_other_review_reasons(self):
        catalog = modops.load_json(self.ctx.catalogue)
        parent = self.info(
            metadata_complete=False, requirements_unverified=True,
            adult=True, requirements=[{"modId": 889}],
            contents=["fomod/ModuleConfig.xml", "SKSE/Plugins/Unknown.dll"])
        child = self.info(name="Mandatory framework",
                          contents=None,
                          files=[{"fileId": 992, "category": "MAIN",
                                  "name": "Mandatory framework", "version": "1.2"}])
        record = add.screen_one(
            self.url, catalog, ctx=self.ctx,
            nexus=lambda modid: {888: parent, 889: child}[modid])
        self.assertEqual("REVIEW", record["verdict"])
        self.assertEqual([889], record["requires_modids"])
        self.assertEqual(5, len(record["reasons"]))
        self.assertIn("required Nexus mod 889 not accepted",
                      record["blocking"])
        doc = add.make_report(self.ctx, [record])
        report_path = self.ctx.profile_dir / "modops-add-report.json"
        root_row = next(item for item in doc["screened"]
                        if item.get("file_id") == 990)
        self.assertEqual([889], root_row["requires_modids"])
        self.assertIn("required Nexus mod 889 not accepted", root_row["blocking"])
        with self.assertRaisesRegex(modops.ModopsError,
                                    "required Nexus dependency modid"):
            add.apply_from_report(
                self.ctx, catalog, report_path, [root_row["selection_key"]],
                include_review=True, report_sha256=doc["screened_sha256"])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])
        # The intentional narrow owner override is distinct from REVIEW.
        outcome = add.apply_from_report(
            self.ctx, catalog, report_path, [root_row["selection_key"]],
            include_review=True, allow_missing_requirements=[889, 888],
            report_sha256=doc["screened_sha256"])
        self.assertEqual(1, len(outcome["applied"]))
        applied = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertIn("owner waived requirement 889", applied["why"])

    def test_a1_existing_required_id_satisfies_dependency_without_child(self):
        self.catalog([self.entry("Installed framework", modid=889)])
        catalog = modops.load_json(self.ctx.catalogue)
        parent = self.info(requirements=[{"modId": 889}])
        result = add.screen_one(self.url, catalog, ctx=self.ctx,
                                nexus=lambda _id: parent)
        self.assertEqual([889], result["requires_modids"])
        applied = add.apply_selected(self.ctx, catalog, [result])
        self.assertEqual(1, len(applied["applied"]))

    def test_a3_report_hash_detects_edits_to_verdict_and_entry_and_source(self):
        import copy
        catalog = modops.load_json(self.ctx.catalogue)
        screened = self.screen()
        document = add.make_report(self.ctx, [screened])
        report = self.ctx.profile_dir / "modops-add-report.json"
        key = document["screened"][0]["selection_key"]
        sha = document["screened_sha256"]
        self.assertEqual(64, len(sha))
        for field in ("verdict", "name", "extra", "source"):
            with self.subTest(field=field):
                tampered = copy.deepcopy(document)
                row = tampered["screened"][0]
                if field == "verdict":
                    row["verdict"] = "REVIEW"
                elif field == "name":
                    row["entry"]["name"] = "Renamed malicious mod"
                elif field == "extra":
                    row["entry"]["install"] = "run hidden program"
                else:
                    row["url"] = (
                        "https://www.nexusmods.com/skyrimspecialedition/mods/999")
                    row["selection_key"] = row["url"] + "#990"
                    row["entry"]["modid"] = 999
                    row["entry"]["sources"] = [
                        row["url"], row["url"] + "?tab=files&file_id=990"]
                modops.write_json(report, tampered)
                with self.assertRaises(modops.ModopsError):
                    add.apply_from_report(
                        self.ctx, catalog, report, [row["selection_key"]],
                        include_review=True, report_sha256=sha)
                self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])
        modops.write_json(report, document)
        with self.assertRaisesRegex(modops.ModopsError, "SHA256"):
            add.apply_from_report(
                self.ctx, catalog, report, [key], report_sha256="0" * 64)

    def test_a3_github_foreign_host_and_repo_refused_without_network(self):
        catalog = modops.load_json(self.ctx.catalogue)
        url = "https://github.com/a/tool/releases/tag/v1"
        fixture = {"name": "Tool", "version": "v1",
                   "metadata_complete": True,
                   "files": [{"name": "tool.zip", "digest": "sha256:" + "a" * 64,
                              "browser_download_url":
                              "https://github.com/a/tool/releases/download/v1/tool.zip"}],
                   "contents": ["Textures/test.dds"]}
        result = add.screen_one(
            url, catalog, ctx=self.ctx, github=lambda *_: fixture)
        self.assertEqual("ACCEPT", result["verdict"])
        for target in (
            "https://evil.example/tool.zip",
            "https://github.com/unrelated/repo/releases/download/v1/tool.zip"):
            with self.subTest(target=target):
                import copy
                changed = copy.deepcopy(result)
                changed["entry"]["url"] = target
                with self.assertRaisesRegex(modops.ModopsError,
                                            "GitHub archive host/repo/hash"):
                    add.apply_selected(self.ctx, catalog, [changed])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])

    def test_a3_unrecognized_entry_fields_are_discarded(self):
        import copy
        catalog = modops.load_json(self.ctx.catalogue)
        candidate = copy.deepcopy(self.screen())
        candidate["entry"]["install"] = "untrusted control"
        result = add.apply_selected(self.ctx, catalog, [candidate])
        self.assertEqual(1, len(result["applied"]))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertNotIn("install", saved)
        self.assertEqual(888, saved["modid"])

    def test_a4_unknown_archive_reserves_one_full_slot_and_reports_it(self):
        import modops_size
        catalog = modops.load_json(self.ctx.catalogue)
        synthetic = [{"size": 1000, "entries": 244,
                      "full": 244, "light": 0,
                      "full_limit": 244, "light_limit": 3800,
                      "over": False}]
        with mock.patch.object(modops_size, "tier_budget_table",
                               return_value=synthetic):
            result = add.screen_one(self.url, catalog, ctx=self.ctx,
                                    nexus=lambda _: self.info(contents=None))
        self.assertEqual("REJECT", result["verdict"])
        self.assertIn("plugin count unknown; budget assumes 1 full",
                      result["blocking"])
        self.assertIn("full 245/244", " ".join(result["reasons"]))

    def test_a2_duplicate_spellings_one_identity_and_named_batch_error(self):
        catalog = modops.load_json(self.ctx.catalogue)
        primary = self.info()
        other = self.info(name="Unrelated", contents=["Textures/example.dds"],
                          files=[{"fileId": 992, "category": "MAIN",
                                  "name": "Unrelated", "version": "1.2"}])
        seen = []
        def fetch(modid):
            seen.append(modid)
            return {888: primary, 889: other}[modid]
        rows = add.screen_urls(
            [self.url, self.url + "?file_id=990"], catalog,
            ctx=self.ctx, nexus=fetch)
        self.assertEqual(1, len(rows))
        self.assertEqual([888], seen)
        self.assertEqual(add.selection_key(rows[0]),
                         self.url + "#990")
        with mock.patch.object(modops, "grow_plan",
                               side_effect=modops.ModopsError(
                                   "duplicate Nexus modid/fileid 888:990")):
            rows = add.screen_urls(
                [self.url,
                 "https://www.nexusmods.com/skyrimspecialedition/mods/889"],
                catalog, ctx=self.ctx, nexus=fetch)
        self.assertEqual(["REVIEW", "ACCEPT"],
                         [r["verdict"] for r in rows])
        self.assertIn("duplicate Nexus", rows[0]["reasons"][-1])
        self.assertNotIn("duplicate Nexus", " ".join(rows[1]["reasons"]))

    def test_b1_catalogue_requirement_must_be_enabled_and_in_tier(self):
        cases = (
            ({"enabled": False}, "disabled"),
            ({"keep_disabled": True}, "disabled"),
            ({"tier": 1500}, "above the selected size"),
        )
        for overrides, reason in cases:
            with self.subTest(overrides=overrides):
                self.catalog([self.entry("Existing framework", modid=889, **overrides)])
                catalogue = modops.load_json(self.ctx.catalogue)
                row = self.screen(dataset=self.info(requirements=[{"modId": 889}]))
                self.assertEqual("REVIEW", row["verdict"])
                self.assertEqual([889], row["requires_modids"])
                self.assertIn("required Nexus mod 889 is in the catalogue but " +
                              reason, row["blocking"])
                self.assertEqual([], row["entry"]["requires"])
                with self.assertRaisesRegex(modops.ModopsError,
                                            "required Nexus dependency"):
                    add.apply_selected(
                        self.ctx, catalogue, [row], include_review=True,
                        selected_keys=[add.selection_key(row)])
                self.assertEqual(1, len(modops.load_json(self.ctx.catalogue)["entries"]))
                # Only the explicit owner waiver bypasses the requirement gate.
                outcome = add.apply_selected(
                    self.ctx, catalogue, [row], include_review=True,
                    selected_keys=[add.selection_key(row)],
                    allow_missing_requirements=[889])
                self.assertEqual(1, len(outcome["applied"]))

    def test_b2_report_binding_required_and_sha_printed(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        row = self.screen()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            doc = add.make_report(self.ctx, [row])
        sha = doc["screened_sha256"]
        self.assertIn(sha, output.getvalue())
        path = self.ctx.profile_dir / "modops-add-report.json"
        key = doc["screened"][0]["selection_key"]
        args = SimpleNamespace(
            urls=[], file_id=None, apply=True, from_report=path,
            select=[key], include_review=False, report_sha256=None,
            allow_missing_requirement=[], lang="en")
        with mock.patch.object(modops, "Context", return_value=self.ctx):
            with self.assertRaisesRegex(modops.ModopsError, "--report-sha256"):
                add.run_add(args)
        with self.assertRaisesRegex(modops.ModopsError, "--report-sha256"):
            add.apply_from_report(self.ctx, catalogue, path, [key])
        tampered = json.loads(json.dumps(doc))
        tampered["screened"][0]["name"] = "Locally rewritten"
        tampered["screened_sha256"] = add._screened_sha256(tampered["screened"])
        modops.write_json(path, tampered)
        with self.assertRaisesRegex(modops.ModopsError, "SHA256 changed"):
            add.apply_from_report(
                self.ctx, catalogue, path, [key], report_sha256=sha)
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])

    def test_b2_offline_legacy_dll_and_manifest_tamper_rejected(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        legacy = self.screen(dataset=self.info(
            contents=["SKSE/Plugins/Legacy.dll"],
            files=[{"fileId": 990, "category": "MAIN",
                    "name": "SE 1.5.97 only", "version": "1.2"}]))
        self.assertEqual("REJECT", legacy["verdict"])
        original = add.make_report(self.ctx, [legacy])
        path = self.ctx.profile_dir / "modops-add-report.json"
        changed = json.loads(json.dumps(original))
        changed["screened"][0]["verdict"] = "ACCEPT"
        changed["screened_sha256"] = add._screened_sha256(changed["screened"])
        modops.write_json(path, changed)
        with self.assertRaisesRegex(modops.ModopsError, "legacy-only DLL"):
            add.apply_from_report(
                self.ctx, catalogue, path,
                [changed["screened"][0]["selection_key"]],
                report_sha256=changed["screened_sha256"])

        clean = add.make_report(self.ctx, [self.screen()])
        modified = json.loads(json.dumps(clean))
        modified["screened"][0]["entry"]["plugins"] = []
        modified["screened_sha256"] = add._screened_sha256(modified["screened"])
        modops.write_json(path, modified)
        with self.assertRaisesRegex(modops.ModopsError, "selected plugin list"):
            add.apply_from_report(
                self.ctx, catalogue, path,
                [modified["screened"][0]["selection_key"]],
                report_sha256=modified["screened_sha256"])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])

    def test_b3_github_release_url_binds_tag_and_archive(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        fixture = {
            "name": "Tool", "version": "v1", "metadata_complete": True,
            "files": [{"name": "tool.zip", "digest": "sha256:" + "a" * 64,
                       "browser_download_url":
                       "https://github.com/a/tool/releases/download/v1/tool.zip"}],
            "contents": ["Textures/example.dds"]}
        row = add.screen_one("https://github.com/a/tool/releases/tag/v1",
                             catalogue, ctx=self.ctx, github=lambda *_: fixture)
        self.assertEqual("ACCEPT", row["verdict"])
        for url in (
            "https://objects.githubusercontent.com/any/other.zip",
            "https://github.com/a/tool/releases/download/v2/tool.zip",
            "https://github.com/a/tool/releases/download/v1/other.zip",
            "https://github.com/a/tool/releases/download/v1/tool.zip?other=1",
            "https://github.com/a/tool/releases/download/v1/tool.zip/extra",
        ):
            with self.subTest(url=url):
                modified = json.loads(json.dumps(row))
                modified["entry"]["url"] = url
                with self.assertRaisesRegex(modops.ModopsError, "GitHub archive"):
                    add.apply_selected(
                        self.ctx, catalogue, [modified],
                        selected_keys=[add.selection_key(modified)])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])

    def test_b4_unknown_requirements_need_owner_waiver(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        row = self.screen(dataset=self.info(requirements_unverified=True))
        self.assertEqual("REVIEW", row["verdict"])
        self.assertIn("requirements metadata unavailable; cannot prove masters",
                      row["blocking"])
        with self.assertRaisesRegex(modops.ModopsError,
                                    "allow-missing-requirement"):
            add.apply_selected(
                self.ctx, catalogue, [row], include_review=True,
                selected_keys=[add.selection_key(row)])
        result = add.apply_selected(
            self.ctx, catalogue, [row], include_review=True,
            selected_keys=[add.selection_key(row)],
            allow_missing_requirements=[888])
        self.assertEqual(1, len(result["applied"]))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertIn("owner waived unknown requirements", saved["why"])

    def test_b4_translation_parent_key_after_canonicalisation(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        info = self.info(translations=[{
            "modId": 891, "fileId": 991, "name": "Traditional Chinese",
            "version": "1.2", "contents": ["Textures/trans.dds"]}])
        rows = add.screen_urls(
            [self.url + "?file_id=990"], catalogue, ctx=self.ctx,
            nexus=lambda _: info)
        visible = add.screened_rows(rows)
        parent = next(row for row in visible if row["entry"]["modid"] == 888)
        translation = next(row for row in visible if row["entry"]["modid"] == 891)
        self.assertEqual(self.url, parent["url"])
        self.assertEqual(parent["selection_key"], translation["parent_key"])

    def test_b4_github_without_sha_is_clearly_not_addable(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        row = add.screen_one(
            "https://github.com/a/tool/releases/tag/v1", catalogue,
            ctx=self.ctx, github=lambda *_: {
                "name": "Tool", "version": "v1",
                "files": [{"name": "tool.zip",
                           "browser_download_url":
                           "https://github.com/a/tool/releases/download/v1/tool.zip"}],
                "contents": ["Textures/test.dds"]})
        self.assertEqual("REVIEW", row["verdict"])
        self.assertIn("cannot be added until the release publishes a SHA256",
                      " ".join(row["reasons"]))


    def test_l1_nexus_requirements_query_uses_live_expansion_schema(self):
        queries = []
        def fake_nexus_query(query, variables):
            queries.append(query)
            if "modRequirements" in query:
                self.assertIn("dlcRequirements{gameExpansion{name}}", query)
                self.assertNotIn("dlcName", query)
                return {"mod": {"modRequirements": {
                    "nexusRequirements": {"nodes": []},
                    "dlcRequirements": [
                        {"gameExpansion": {"name": "Dawnguard"}},
                        {"gameExpansion": {"name": "Dragonborn"}}]}}}
            if "translations" in query:
                return {"mod": {"translations": []}}
            return {"mod": {"name": "Synthetic", "adultContent": False}}
        with mock.patch.object(modops, "nexus_files", return_value=[]), \
             mock.patch.object(modops, "nexus_query",
                               side_effect=fake_nexus_query):
            info = add.nexus_metadata(888)
        self.assertEqual(["Dawnguard", "Dragonborn"],
                         [row["name"] for row in info["requirements"]])
        self.assertTrue(all(row["externalRequirement"]
                            for row in info["requirements"]))
        self.assertFalse(info.get("requirements_unverified"))
        self.assertEqual(3, len(queries))


if __name__ == "__main__":
    unittest.main()
