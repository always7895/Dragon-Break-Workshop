"""Review-owned add-by-URL fixes: no network, no launcher or game."""
import copy, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, click_page, modops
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
        rcap = {"reasons": [f"minor-{n}" for n in range(5)], "verdict": "REVIEW"}
        add._reason(rcap, "capacity exceeded and this is the reason", "REJECT")
        self.assertTrue(rcap["verdict"] == "REJECT" and len(rcap["reasons"]) == 5 and "capacity exceeded" in rcap["reasons"][-1])
        vis2 = add.screened_rows(add.screen_urls([self.url + "?file_id=990"], modops.load_json(self.ctx.catalogue), ctx=self.ctx,
                                                 nexus=lambda _: self.info()))
        self.assertEqual([self.url], [r["url"] for r in vis2])

    def test_dependencies_waivers_and_tier_checks(self):
        base = self.info(requirements=[{"modId": 889}])
        child = self.info(name="Dependency", contents=["Meshes/dep.nif"], files=[{"fileId": 992, "category": "MAIN", "name": "Dependency v1", "version": "1.2"}])
        cat = modops.load_json(self.ctx.catalogue)
        rows = [add.screen_one(self.url, cat, ctx=self.ctx, nexus=lambda m: {888: base, 889: child}[m])]
        visible = add.screened_rows(rows)
        self.assertEqual(["mod", "mod"], [r["kind"] for r in visible])
        with self.assertRaisesRegex(modops.ModopsError, "dependency"):
            add.apply_selected(self.ctx, cat, rows, selected_keys=[add.selection_key(rows[0])])
        self.assertEqual([], modops.load_json(self.ctx.catalogue)["entries"])
        applied = add.apply_selected(self.ctx, cat, rows, selected_keys=[r["selection_key"] for r in visible])
        self.assertEqual((2, {888, 889}), (len(applied["applied"]), {r["modid"] for r in modops.load_json(self.ctx.catalogue)["entries"]}))
        self.catalog([])
        cat = modops.load_json(self.ctx.catalogue)
        p_many = self.info(metadata_complete=False, requirements_unverified=True, adult=True, requirements=[{"modId": 889}], contents=["fomod/ModuleConfig.xml", "SKSE/Plugins/Unknown.dll"])
        c_man = self.info(name="Mandatory framework", contents=None, files=[{"fileId": 992, "category": "MAIN", "name": "Mandatory framework", "version": "1.2"}])
        rec = add.screen_one(self.url, cat, ctx=self.ctx, nexus=lambda m: {888: p_many, 889: c_man}[m])
        self.assertTrue((rec["verdict"], rec["requires_modids"], len(rec["reasons"])) == ("REVIEW", [889], 5) and "required Nexus mod 889 not accepted" in rec["blocking"])
        with self.assertRaisesRegex(modops.ModopsError, "required Nexus dependency modid"):
            add.apply_selected(self.ctx, cat, [rec], include_review=True, selected_keys=[add.selection_key(rec)])
        self.catalog([self.entry("Installed framework", modid=889)])
        cat_ok = modops.load_json(self.ctx.catalogue)
        r_ok = add.screen_one(self.url, cat_ok, ctx=self.ctx, nexus=lambda _: self.info(requirements=[{"modId": 889}]))
        self.assertEqual(([889], 1), (r_ok["requires_modids"], len(add.apply_selected(self.ctx, cat_ok, [r_ok])["applied"])))
        for ov, reason in (({"enabled": False}, "disabled"), ({"keep_disabled": True}, "disabled"), ({"tier": 1500}, "above the selected size")):
            self.catalog([self.entry("Existing framework", modid=889, **ov)])
            c_sub = modops.load_json(self.ctx.catalogue)
            r_sub = self.screen(dataset=self.info(requirements=[{"modId": 889}]))
            self.assertTrue((r_sub["verdict"], r_sub["requires_modids"], r_sub["entry"]["requires"]) == ("REVIEW", [889], [])
                            and "required Nexus mod 889 is in the catalogue but " + reason in r_sub["blocking"])
            with self.assertRaisesRegex(modops.ModopsError, "required Nexus dependency"):
                add.apply_selected(self.ctx, c_sub, [r_sub], include_review=True, selected_keys=[add.selection_key(r_sub)])
        self.catalog([])
        c_unk = modops.load_json(self.ctx.catalogue)
        r_unk = self.screen(dataset=self.info(requirements_unverified=True))
        self.assertIn("requirements metadata unavailable; cannot prove masters", r_unk["blocking"])
        with self.assertRaisesRegex(modops.ModopsError, "requirements metadata unavailable"):
            add.apply_selected(self.ctx, c_unk, [r_unk], include_review=True, selected_keys=[add.selection_key(r_unk)])

    def test_apply_refuses_rows_that_no_longer_match_their_evidence(self):
        cat = modops.load_json(self.ctx.catalogue)
        k = add.selection_key
        rev = self.screen(dataset=self.info(contents=None))
        with self.assertRaisesRegex(modops.ModopsError, "include-review"): add.apply_selected(self.ctx, cat, [rev], selected_keys=[k(rev)])
        leg = self.screen(dataset=self.info(contents=["SKSE/Plugins/Legacy.dll"], files=[{"fileId": 990, "category": "MAIN", "name": "SE 1.5.97 only", "version": "1.2"}]))
        self.assertEqual("REJECT", leg["verdict"])
        for change, reason in ((lambda r: r.update(file_id=992), "file ID|no longer exists"), (lambda r: r["entry"].update(modid=999), "source identity changed")):
            row = copy.deepcopy(self.screen())
            change(row)
            with self.assertRaisesRegex(modops.ModopsError, reason): add.apply_selected(self.ctx, cat, [row], selected_keys=[k(row)])
        with self.assertRaisesRegex(modops.ModopsError, "not eligible"): add.apply_selected(self.ctx, cat, [leg], include_review=True, selected_keys=[k(leg)])
        cand = copy.deepcopy(self.screen())
        cand["entry"]["install"] = "untrusted control"
        self.assertEqual(1, len(add.apply_selected(self.ctx, cat, [cand])["applied"]))
        saved = modops.load_json(self.ctx.catalogue)["entries"][0]
        self.assertTrue("install" not in saved and saved["modid"] == 888)

    def test_github_urls_batching_real_catalogue_click_page_and_graphql(self):
        self.catalog([])
        cat = modops.load_json(self.ctx.catalogue)
        gh_url = "https://github.com/a/tool/releases/tag/v1"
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
        with mock.patch.object(modops, "grow_plan", side_effect=AssertionError("the plan is made when rows are applied")):
            r_u = add.screen_urls([self.url, self.url], cat, ctx=self.ctx, nexus=lambda m: calls.append(m) or {888: base_d, 889: dep_d}[m])
        self.assertEqual(([888, 889], 1), (calls, len(r_u)))
        seen = []
        fetch = lambda m: seen.append(m) or {888: self.info(), 889: self.info(name="Unrelated", contents=["Textures/example.dds"], files=[{"fileId": 992, "category": "MAIN", "name": "Unrelated", "version": "1.2"}])}[m]
        r_dup = add.screen_urls([self.url, self.url + "?file_id=990"], cat, ctx=self.ctx, nexus=fetch)
        self.assertEqual((1, [888], self.url + "#990"), (len(r_dup), seen, add.selection_key(r_dup[0])))
        page = self.ctx.downloads / "modops-nexus-click.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        click_page([{"name": n, "modid": m, "fileid": 666} for n, m in (("Earlier pending", 777), ("No longer wanted", 778))], page)
        cat = self.catalog([self.entry("Earlier pending", kind="nexus", modid=777, fileid=666), self.entry("No longer wanted", kind="nexus", modid=778, fileid=666, enabled=False)]) or modops.load_json(self.ctx.catalogue)
        ptxt = Path(add.apply_selected(self.ctx, cat, [self.screen()])["manual_page"]).read_text(encoding="utf-8")
        self.assertEqual((True, True, False), tuple(n in ptxt for n in ("Earlier pending", "Base Asset", "No longer wanted")))  # the catalogue decides what is still wanted
        orig = modops.load_json(Path(__file__).resolve().parents[1] / "config/modlist-catalog.json")
        self.assertGreaterEqual(sum(e.get("enabled", True) and e.get("tier", 1000) == 1000 for e in orig["entries"]), 1000)
        orig["scale"]["plugin_budget"] = {"soft_full": 20, "hard_full": 30, "reserve_full": 10, "light": 3800}  # a list that is full
        modops.write_catalogue(self.ctx.catalogue, orig)
        self.ctx.size = 1000
        new = add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/999997", orig, ctx=self.ctx, nexus=lambda _: self.info(contents=["Textures/option.dds"]))
        self.assertTrue((new["entry"]["tier"], new["verdict"], len(modops.load_json(self.ctx.catalogue)["entries"])) == (1000, "REJECT", len(orig["entries"])) and "capacity exceeded at selected size 1000" in " ".join(new["reasons"]))
        queries = []
        def fake_nq(q, _v):
            queries.append(q)
            if "modRequirements" in q:
                self.assertTrue("dlcRequirements{gameExpansion{name}}" in q and "dlcName" not in q)
                return {"mod": {"name": "Synthetic", "adultContent": False, "tags": [{"name": "Translation"}], "modRequirements": {"nexusRequirements": {"nodes": []}, "dlcRequirements": [{"gameExpansion": {"name": "Dawnguard"}}, {"gameExpansion": {"name": "Dragonborn"}}]}}}
        with mock.patch.object(modops, "nexus_files", return_value=[]), mock.patch.object(modops, "nexus_query", side_effect=fake_nq):
            meta = add.nexus_metadata(888)
        self.assertTrue([r["name"] for r in meta["requirements"]] == ["Dawnguard", "Dragonborn"] and all(r["externalRequirement"] for r in meta["requirements"]) and not meta.get("requirements_unverified") and len(queries) == 1 and add.foreign_page(meta))
