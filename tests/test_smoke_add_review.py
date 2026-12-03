"""Review-owned add-by-URL fixes: no network, no launcher or game."""
import contextlib, copy, io, unittest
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
        return {"name": "Base Asset", "author": "Test Author", "version": "1.2", "updated": "2026-11-10", "adult": False,
                "metadata_complete": True, "description": "An unrelated page body",
                "files": [{"fileId": 990, "category": "MAIN", "name": "Base Asset 1.2", "version": "1.2"}],
                "contents": ["Data/Base Asset.esp", "Textures/example.dds"], "requirements": [], "translations": [], **kw}

    def screen(self, **kw):
        dataset = kw.pop("dataset", self.info())
        return add.screen_one(self.url, modops.load_json(self.ctx.catalogue), ctx=self.ctx, nexus=lambda _: dataset, rules=kw.pop("rules", {}), **kw)

    def test_url_parsing_cli_refusals_and_exclusives(self):
        for url in ("https://github.com/../..", "https://github.com/a/../releases/tag/v1", "https://github.com/a/b/releases/tag/..",
                    self.url + "?file_id=1&file_id=2", "--apply", 'https://github.com/a/b\\" --apply'):
            self.assertEqual("UNSUPPORTED_SOURCE", add.parse_url(url)["verdict"])
        args = SimpleNamespace(urls=[self.url, self.url], file_id=990, apply=False, from_report=None, select=[], lang="en", include_review=False)
        with mock.patch.object(modops, "Context", return_value=self.ctx):
            with self.assertRaisesRegex(modops.ModopsError, "--file-id requires exactly one URL"):
                add.run_add(args)
            args.apply, args.urls = True, ["--apply"]
            with self.assertRaisesRegex(modops.ModopsError, "option-like positional URLs"):
                add.run_add(args)
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])
        rules = modops.load_json(Path(__file__).resolve().parents[1] / "config/modops-rules.json")
        cat = {"entries": [self.entry("Azurite Weathers III", modid=0), self.entry("Community Shaders", modid=86492), self.entry("XP32 Maximum Skeleton", modid=1988)]}
        self.assertEqual(("weather", "enb-cs"), (add._exclusive(cat, rules, 998, name="New Weathers Overhaul")[0], add._exclusive(cat, rules, 999, name="Photorealistic ENB")[0]))
        self.assertTrue(all(add._exclusive(cat, rules, 999, name=n) == (None, []) for n in ("Weathered Rocks", "Glenbrook ENBbridge", "New Weathers Addon", "Ultra Weathers Skin")))

    def test_screening_fomod_runtime_translations_and_reason_caps(self):
        fomod = ["fomod/ModuleConfig.xml", "Data/Some.esp"]
        self.assertEqual(("REVIEW", "REVIEW", "REVIEW", "ACCEPT"),
                         (self.screen(dataset=self.info(requirements_unverified=True))["verdict"], self.screen(dataset=self.info(contents=[]))["verdict"],
                          self.screen(dataset=self.info(contents=fomod))["verdict"], self.screen(dataset=self.info(contents=fomod), rules={"fomod_choices": {"888:990": ["Fixed choice"]}})["verdict"]))
        self.assertEqual(("REVIEW", "ACCEPT"),
                         (self.screen(dataset=self.info(contents=["SKSE/Plugins/Foo.dll"], description="Requires Address Library", files=[{"fileId": 990, "name": "Unknown.zip", "category": "MAIN", "version": "1.2"}]))["verdict"],
                          self.screen(dataset=self.info(contents=["SKSE/Plugins/Foo.dll"], files=[{"fileId": 990, "name": "NG AE 1.6.1170+", "category": "MAIN", "version": "1.2"}]))["verdict"]))
        for fname, exp in (("Supports SE 1.5.97 and AE 1.6.1170+", "ACCEPT"), ("SE 1.5.97 only and AE 1.6.1170+", "REVIEW"), ("For personal use only", "REVIEW")):
            self.assertEqual(exp, self.screen(dataset=self.info(contents=["SKSE/Plugins/Foo.dll"], files=[{"fileId": 990, "name": fname, "category": "MAIN", "version": "1.2"}]))["verdict"])
        self.assertFalse(add.BAD_RUNTIME.search("For personal use only"))
        tr_row = {"modId": 891, "fileId": 991, "name": "Traditional Chinese for Base Asset", "version": "1.1", "contents": ["Translate.esp"], "files": [{"fileId": 991, "name": "Translate.esp", "version": "1.1"}]}
        row = self.screen(dataset=self.info(translations=[tr_row]))
        trans = row["translation_row"]
        self.assertTrue((trans["verdict"], trans["file_id"], trans["tier"]) == ("REVIEW", 991, 1000) and bool(trans["files"]))
        self.assertEqual([add.selection_key(row), add.selection_key(trans)], [r["selection_key"] for r in add.screened_rows([row])])
        tr_row["version"] = "1.2"
        self.assertEqual("ACCEPT", self.screen(dataset=self.info(translations=[tr_row]))["translation_row"]["verdict"])
        tr_row["name"] = "Mandarin for Base Asset"
        self.assertIsNone(self.screen(dataset=self.info(translations=[tr_row]))["translation_row"])
        rcap = {"reasons": [f"minor-{n}" for n in range(5)], "verdict": "REVIEW"}
        add._reason(rcap, "capacity exceeded and this is the reason", "REJECT")
        self.assertTrue(rcap["verdict"] == "REJECT" and len(rcap["reasons"]) == 5 and "capacity exceeded" in rcap["reasons"][-1])
        vis2 = add.screened_rows(add.screen_urls([self.url + "?file_id=990"], modops.load_json(self.ctx.catalogue), ctx=self.ctx,
                                                 nexus=lambda _: self.info(translations=[{"modId": 891, "fileId": 991, "name": "Traditional Chinese", "version": "1.2", "contents": ["Textures/trans.dds"]}])))
        parent, t2 = next(r for r in vis2 if r["entry"]["modid"] == 888), next(r for r in vis2 if r["entry"]["modid"] == 891)
        self.assertEqual((self.url, parent["selection_key"]), (parent["url"], t2["parent_key"]))

    def test_dependencies_waivers_and_tier_checks(self):
        base = self.info(requirements=[{"modId": 889}], translations=[{"modId": 891, "fileId": 991, "version": "1.2", "name": "Traditional Chinese", "contents": ["Textures/CHT.dds"]}])
        child = self.info(name="Dependency", contents=["Meshes/dep.nif"], files=[{"fileId": 992, "category": "MAIN", "name": "Dependency v1", "version": "1.2"}])
        cat = modops.load_json(self.ctx.catalogue)
        rows = [add.screen_one(self.url, cat, ctx=self.ctx, nexus=lambda m: {888: base, 889: child}[m])]
        doc = add.make_report(self.ctx, rows)
        self.assertEqual(["mod", "mod", "translation"], [r["kind"] for r in doc["screened"]])
        with self.assertRaisesRegex(modops.ModopsError, "dependency"):
            add.apply_selected(self.ctx, cat, rows, selected_keys=[add.selection_key(rows[0])])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])
        applied = add.apply_selected(self.ctx, cat, rows, selected_keys=[r["selection_key"] for r in doc["screened"] if r["kind"] != "translation"])
        self.assertEqual((2, {888, 889}), (len(applied["applied"]), {r["modid"] for r in modops.load_json(self.ctx.catalogue)["entries"]}))
        self.catalog([])
        cat = modops.load_json(self.ctx.catalogue)
        p_many = self.info(metadata_complete=False, requirements_unverified=True, adult=True, requirements=[{"modId": 889}], contents=["fomod/ModuleConfig.xml", "SKSE/Plugins/Unknown.dll"])
        c_man = self.info(name="Mandatory framework", contents=None, files=[{"fileId": 992, "category": "MAIN", "name": "Mandatory framework", "version": "1.2"}])
        rec = add.screen_one(self.url, cat, ctx=self.ctx, nexus=lambda m: {888: p_many, 889: c_man}[m])
        self.assertTrue((rec["verdict"], rec["requires_modids"], len(rec["reasons"])) == ("REVIEW", [889], 5) and "required Nexus mod 889 not accepted" in rec["blocking"])
        doc2 = add.make_report(self.ctx, [rec])
        rpath, rrow = self.ctx.profile_dir / "modops-add-report.json", next(i for i in doc2["screened"] if i.get("file_id") == 990)
        with self.assertRaisesRegex(modops.ModopsError, "required Nexus dependency modid"):
            add.apply_from_report(self.ctx, cat, rpath, [rrow["selection_key"]], include_review=True, report_sha256=doc2["screened_sha256"])
        out = add.apply_from_report(self.ctx, cat, rpath, [rrow["selection_key"]], include_review=True, allow_missing_requirements=[889, 888], report_sha256=doc2["screened_sha256"])
        self.assertTrue(len(out["applied"]) == 1 and "owner waived requirement 889" in modops.load_json(self.ctx.catalogue)["entries"][0]["why"])
        self.catalog([self.entry("Installed framework", modid=889)])
        cat_ok = modops.load_json(self.ctx.catalogue)
        r_ok = add.screen_one(self.url, cat_ok, ctx=self.ctx, nexus=lambda _: self.info(requirements=[{"modId": 889}]))
        self.assertEqual(([889], 1), (r_ok["requires_modids"], len(add.apply_selected(self.ctx, cat_ok, [r_ok])["applied"])))
        for ov, reason in (({"enabled": False}, "disabled"), ({"keep_disabled": True}, "disabled"), ({"tier": 1500}, "above the selected size")):
            self.catalog([self.entry("Existing framework", modid=889, **ov)])
            c_sub, r_sub = modops.load_json(self.ctx.catalogue), self.screen(dataset=self.info(requirements=[{"modId": 889}]))
            self.assertTrue((r_sub["verdict"], r_sub["requires_modids"], r_sub["entry"]["requires"]) == ("REVIEW", [889], [])
                            and "required Nexus mod 889 is in the catalogue but " + reason in r_sub["blocking"])
            with self.assertRaisesRegex(modops.ModopsError, "required Nexus dependency"):
                add.apply_selected(self.ctx, c_sub, [r_sub], include_review=True, selected_keys=[add.selection_key(r_sub)])
            self.assertEqual(1, len(add.apply_selected(self.ctx, c_sub, [r_sub], include_review=True, selected_keys=[add.selection_key(r_sub)], allow_missing_requirements=[889])["applied"]))
        self.catalog([])
        c_unk, r_unk = modops.load_json(self.ctx.catalogue), self.screen(dataset=self.info(requirements_unverified=True))
        self.assertIn("requirements metadata unavailable; cannot prove masters", r_unk["blocking"])
        with self.assertRaisesRegex(modops.ModopsError, "allow-missing-requirement"):
            add.apply_selected(self.ctx, c_unk, [r_unk], include_review=True, selected_keys=[add.selection_key(r_unk)])
        self.assertEqual(1, len(add.apply_selected(self.ctx, c_unk, [r_unk], include_review=True, selected_keys=[add.selection_key(r_unk)], allow_missing_requirements=[888])["applied"]))
        self.assertIn("owner waived unknown requirements", modops.load_json(self.ctx.catalogue)["entries"][0]["why"])

    def test_report_hash_binding_tamper_guards_and_sanitization(self):
        self.catalog([])
        cat, buf = modops.load_json(self.ctx.catalogue), io.StringIO()
        with contextlib.redirect_stdout(buf):
            doc = add.make_report(self.ctx, [self.screen()])
        sha, path, key = doc["screened_sha256"], self.ctx.profile_dir / "modops-add-report.json", doc["screened"][0]["selection_key"]
        self.assertTrue(len(sha) == 64 and sha in buf.getvalue())
        with mock.patch.object(modops, "Context", return_value=self.ctx), self.assertRaisesRegex(modops.ModopsError, "--report-sha256"):
            add.run_add(SimpleNamespace(urls=[], file_id=None, apply=True, from_report=path, select=[key], include_review=False, report_sha256=None, allow_missing_requirement=[], lang="en"))
        with self.assertRaisesRegex(modops.ModopsError, "--report-sha256"):
            add.apply_from_report(self.ctx, cat, path, [key])
        for field in ("verdict", "name", "extra", "source"):
            tampered = copy.deepcopy(doc)
            r = tampered["screened"][0]
            if field == "verdict":
                r["verdict"] = "REVIEW"
            elif field == "name":
                r["entry"]["name"] = "Renamed malicious mod"
            elif field == "extra":
                r["entry"]["install"] = "run hidden program"
            else:
                r["url"] = "https://www.nexusmods.com/skyrimspecialedition/mods/999"
                r["selection_key"], r["entry"]["modid"], r["entry"]["sources"] = r["url"] + "#990", 999, [r["url"], r["url"] + "?tab=files&file_id=990"]
            modops.write_json(path, tampered)
            with self.assertRaises(modops.ModopsError):
                add.apply_from_report(self.ctx, cat, path, [r["selection_key"]], include_review=True, report_sha256=sha)
        rehashed = copy.deepcopy(doc)
        rehashed["screened"][0]["name"] = "Locally rewritten"
        rehashed["screened_sha256"] = add._screened_sha256(rehashed["screened"])
        modops.write_json(path, rehashed)
        with self.assertRaisesRegex(modops.ModopsError, "SHA256 changed"):
            add.apply_from_report(self.ctx, cat, path, [key], report_sha256=sha)
        modops.write_json(path, doc)
        with self.assertRaisesRegex(modops.ModopsError, "SHA256"):
            add.apply_from_report(self.ctx, cat, path, [key], report_sha256="0" * 64)
        with mock.patch.object(add, "nexus_metadata", side_effect=AssertionError("no metadata")):
            self.assertEqual(1, len(add.apply_from_report(self.ctx, cat, path, [key], report_sha256=sha)["applied"]))
        with self.assertRaisesRegex(modops.ModopsError, "catalogue changed"):
            add.apply_from_report(self.ctx, modops.load_json(self.ctx.catalogue), path, [key], report_sha256=sha)
        self.catalog([])
        cat, doc_rev = modops.load_json(self.ctx.catalogue), add.make_report(self.ctx, [self.screen(dataset=self.info(contents=None))])
        k_rev = doc_rev["screened"][0]["selection_key"]
        with self.assertRaisesRegex(modops.ModopsError, "include-review"):
            add.apply_from_report(self.ctx, cat, path, [k_rev], report_sha256=doc_rev["screened_sha256"])
        t_fid = modops.load_json(path)
        t_fid["screened"][0]["file_id"] = 992
        modops.write_json(path, t_fid)
        with self.assertRaisesRegex(modops.ModopsError, "file ID"):
            add.apply_from_report(self.ctx, cat, path, [k_rev], include_review=True, report_sha256=doc_rev["screened_sha256"])
        leg = self.screen(dataset=self.info(contents=["SKSE/Plugins/Legacy.dll"], files=[{"fileId": 990, "category": "MAIN", "name": "SE 1.5.97 only", "version": "1.2"}]))
        self.assertEqual("REJECT", leg["verdict"])
        chg = copy.deepcopy(add.make_report(self.ctx, [leg]))
        chg["screened"][0]["verdict"] = "ACCEPT"
        chg["screened_sha256"] = add._screened_sha256(chg["screened"])
        modops.write_json(path, chg)
        with self.assertRaisesRegex(modops.ModopsError, "legacy-only DLL"):
            add.apply_from_report(self.ctx, cat, path, [chg["screened"][0]["selection_key"]], report_sha256=chg["screened_sha256"])
        mod_p = copy.deepcopy(add.make_report(self.ctx, [self.screen()]))
        mod_p["screened"][0]["entry"]["plugins"] = []
        mod_p["screened_sha256"] = add._screened_sha256(mod_p["screened"])
        modops.write_json(path, mod_p)
        with self.assertRaisesRegex(modops.ModopsError, "selected plugin list"):
            add.apply_from_report(self.ctx, cat, path, [mod_p["screened"][0]["selection_key"]], report_sha256=mod_p["screened_sha256"])
        cand = copy.deepcopy(self.screen())
        cand["entry"]["install"] = "untrusted control"
        self.assertEqual(1, len(add.apply_selected(self.ctx, cat, [cand])["applied"]))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertTrue("install" not in saved and saved["modid"] == 888)

    def test_github_urls_batching_real_catalogue_click_page_and_graphql(self):
        self.catalog([])
        cat, gh_url = modops.load_json(self.ctx.catalogue), "https://github.com/a/tool/releases/tag/v1"
        gh_row = add.screen_one(gh_url, cat, ctx=self.ctx, github=lambda *_: {
            "name": "Tool", "version": "v1", "metadata_complete": True, "contents": ["Textures/test.dds"],
            "files": [{"name": "tool.zip", "digest": "sha256:" + "a" * 64, "browser_download_url": "https://github.com/a/tool/releases/download/v1/tool.zip"}]})
        self.assertEqual("ACCEPT", gh_row["verdict"])
        for bad_u in ("https://evil.example/tool.zip", "https://github.com/unrelated/repo/releases/download/v1/tool.zip", "https://objects.githubusercontent.com/any/other.zip",
                      "https://github.com/a/tool/releases/download/v2/tool.zip", "https://github.com/a/tool/releases/download/v1/other.zip",
                      "https://github.com/a/tool/releases/download/v1/tool.zip?other=1", "https://github.com/a/tool/releases/download/v1/tool.zip/extra"):
            m = copy.deepcopy(gh_row)
            m["entry"]["url"] = bad_u
            with self.assertRaisesRegex(modops.ModopsError, "GitHub archive"):
                add.apply_selected(self.ctx, cat, [m], selected_keys=[add.selection_key(m)])
        no_sha = add.screen_one(gh_url, cat, ctx=self.ctx, github=lambda *_: {"name": "Tool", "version": "v1", "contents": ["Textures/test.dds"],
                                                                              "files": [{"name": "tool.zip", "browser_download_url": "https://github.com/a/tool/releases/download/v1/tool.zip"}]})
        self.assertTrue(no_sha["verdict"] == "REVIEW" and "cannot be added until the release publishes a SHA256" in " ".join(no_sha["reasons"]))
        import modops_size
        with mock.patch.object(modops_size, "tier_budget_table", return_value=[{"size": 1000, "entries": 244, "full": 244, "light": 0, "full_limit": 244, "light_limit": 3800, "over": False}]):
            r_a4 = add.screen_one(self.url, cat, ctx=self.ctx, nexus=lambda _: self.info(contents=None))
        self.assertTrue(r_a4["verdict"] == "REJECT" and "plugin count unknown; budget assumes 1 full" in r_a4["blocking"] and "full 245/244" in " ".join(r_a4["reasons"]))
        calls, base_d = [], self.info(requirements=[{"modId": 889}], contents=["A.esp"])
        dep_d = self.info(name="Support", contents=["B.esp"], files=[{"fileId": 992, "category": "MAIN", "name": "Support", "version": "1.2"}])
        with mock.patch.object(modops, "grow_plan", wraps=modops.grow_plan) as grown:
            r_u = add.screen_urls([self.url, self.url], cat, ctx=self.ctx, nexus=lambda m: calls.append(m) or {888: base_d, 889: dep_d}[m])
        self.assertEqual(([888, 889], 1, 1), (calls, grown.call_count, len(r_u)))
        seen = []
        fetch = lambda m: seen.append(m) or {888: self.info(), 889: self.info(name="Unrelated", contents=["Textures/example.dds"], files=[{"fileId": 992, "category": "MAIN", "name": "Unrelated", "version": "1.2"}])}[m]
        r_dup = add.screen_urls([self.url, self.url + "?file_id=990"], cat, ctx=self.ctx, nexus=fetch)
        self.assertEqual((1, [888], self.url + "#990"), (len(r_dup), seen, add.selection_key(r_dup[0])))
        with mock.patch.object(modops, "grow_plan", side_effect=modops.ModopsError("duplicate Nexus modid/fileid 888:990")):
            r_err = add.screen_urls([self.url, "https://www.nexusmods.com/skyrimspecialedition/mods/889"], cat, ctx=self.ctx, nexus=fetch)
        self.assertTrue([r["verdict"] for r in r_err] == ["REVIEW", "ACCEPT"] and "duplicate Nexus" in r_err[0]["reasons"][-1] and "duplicate Nexus" not in " ".join(r_err[1]["reasons"]))
        page = self.ctx.downloads / "modops-nexus-click.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        modops.nexus_click_page([{"name": "Earlier pending", "modid": 777, "fileid": 666}], page)
        ptxt = Path(add.apply_selected(self.ctx, cat, [self.screen()])["manual_page"]).read_text(encoding="utf-8")
        self.assertTrue("Earlier pending" in ptxt and "Base Asset" in ptxt)
        orig = modops.load_json(Path(__file__).resolve().parents[1] / "config/modlist-catalog.json")
        self.assertEqual((1572, 1072), (len(orig["entries"]), sum(e.get("tier", 1000) == 1000 for e in orig["entries"])))
        modops.write_catalogue(self.ctx.catalogue, orig)
        self.ctx.size = 1000
        new = add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/999997", orig, ctx=self.ctx, nexus=lambda _: self.info(contents=["Textures/option.dds"]))
        self.assertTrue((new["entry"]["tier"], new["verdict"], len(modops.load_json(self.ctx.catalogue)["entries"])) == (1000, "REJECT", 1572) and "capacity exceeded at selected size 1000" in " ".join(new["reasons"]))
        queries = []
        def fake_nq(q, _v):
            queries.append(q)
            if "modRequirements" in q:
                self.assertTrue("dlcRequirements{gameExpansion{name}}" in q and "dlcName" not in q)
                return {"mod": {"modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": [{"gameExpansion": {"name": "Dawnguard"}}, {"gameExpansion": {"name": "Dragonborn"}}]}}}
            return {"mod": {"translations": []}} if "translations" in q else {"mod": {"name": "Synthetic", "adultContent": False}}
        with mock.patch.object(modops, "nexus_files", return_value=[]), mock.patch.object(modops, "nexus_query", side_effect=fake_nq):
            meta = add.nexus_metadata(888)
        self.assertTrue([r["name"] for r in meta["requirements"]] == ["Dawnguard", "Dragonborn"] and all(r["externalRequirement"] for r in meta["requirements"]) and not meta.get("requirements_unverified") and len(queries) == 3)

if __name__ == "__main__":
    unittest.main()
