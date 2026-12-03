"""Add-by-URL is fully offline in this suite: metadata is recorded fixture data."""
import unittest
from pathlib import Path
from fixture import FakeMO2, modops
import modops_add as addon

class AddURLSmoke(FakeMO2, unittest.TestCase):
    url = "https://www.nexusmods.com/skyrimspecialedition/mods/888"
    def info(self, ident=888, **overrides):
        return {"name": "Clean Modular Content", "author": "Example author", "version": "1.2", "updated": "2026-11-09",
                "adult": False, "metadata_complete": True, "description": "Anniversary Edition",
                "files": [{"fileId": 990, "category": "MAIN", "name": "Clean Modular Content", "version": "1.2"}],
                "contents": ["Data/Clean.esp", "Data/Textures/blank.dds"], "requirements": [], "translations": [], **overrides}
    def catalogue(self, entries=()):
        self.catalog(list(entries))
        return modops.load_json(self.ctx.catalogue)
    def screen(self, entries=(), info=None, *, url=None, rules=None, file_id=None):
        return addon.screen_one(url or self.url, self.catalogue(entries), nexus=lambda i: info or self.info(i),
                                github=lambda r, t: {}, rules=rules or {}, file_id=file_id, ctx=self.ctx)

    def test_url_file_choice_and_screening_verdicts(self):
        self.assertEqual((888, 990, "REJECT", "github"),
                         (addon.parse_url(self.url + "?tab=files&file_id=990")["modid"],
                          addon.parse_url(self.url + "?file_id=990")["fileid"],
                          addon.parse_url("https://www.nexusmods.com/skyrim/mods/888")["verdict"],
                          addon.parse_url("https://github.com/myorg/tool/releases/tag/v1.3")["kind"]))
        for u in ("http://www.nexusmods.com/skyrimspecialedition/mods/888", "https://evil.example/mods/1",
                  "https://user:pass@github.com/x/y", "https://github.com/x/y/issues/1"):
            self.assertEqual("UNSUPPORTED_SOURCE", addon.parse_url(u)["verdict"])
        files = [{"fileId": 1, "category": "MAIN", "name": "SE 1.5.97 only"}, {"fileId": 2, "category": "MAIN", "name": "AE 1.6.1170+"}]
        self.assertEqual((2, None, 1, ["file ID 19 is not available"]),
                         (addon.choose_file(files)[0]["fileId"], addon.choose_file([dict(x, name="Universal") for x in files])[0],
                          addon.choose_file(files, 1)[0]["fileId"], addon.choose_file(files, 19)[1]))
        row = self.screen()
        self.assertEqual(("ACCEPT", "Clean.esp", 990, "Example author", True),
                         (row["verdict"], row["entry"]["plugins"][0], row["entry"]["fileid"], row["author"], row["manifest"]["known"]))
        item = self.entry("Already", modid=888, fileid=990, plugins=[])
        self.assertEqual("ALREADY_INSTALLED", self.screen([item])["verdict"])
        item["fileid"] = 900
        self.assertEqual("UPDATE_AVAILABLE", self.screen([item])["verdict"])
        unver = self.screen(info=self.info(contents=None))
        self.assertEqual("REVIEW", unver["verdict"])
        self.assertIn("archive contents unverified", " ".join(unver["reasons"]))
        self.assertEqual("ACCEPT", self.screen(info=self.info(contents=["SKSE/Plugins/Test.dll"],
            files=[{"fileId": 990, "category": "MAIN", "name": "NG AE 1.6.1170+ build", "version": "1.2"}]))["verdict"])
        self.assertEqual("REVIEW", self.screen(info=self.info(contents=["SKSE/Plugins/Test.dll"], description="Untested build", name="Unknown DLL"))["verdict"])
        self.assertEqual("REJECT", self.screen(info=self.info(contents=["SKSE/Plugins/Test.dll"],
            files=[{"fileId": 990, "category": "MAIN", "name": "SE 1.5.97 only", "version": "1.2"}]))["verdict"])
        existing = self.entry("Installed", modid=14, plugins=["Clean.esp"])
        self.assertEqual("REJECT", self.screen([existing])["verdict"])
        existing["plugins"] = []
        self.assertEqual("REVIEW", self.screen([existing], rules={"exclusive_groups": [{"group": "ui-skin", "modids": [14, 888]}]})["verdict"])
        cap = self.screen([self.entry("Mass", plugins=[f"P{i}.esp" for i in range(244)], light=False)])
        self.assertEqual("REJECT", cap["verdict"])
        self.assertIn("capacity exceeded", " ".join(cap["reasons"]))

    def test_requirements_github_and_apply_flows(self):
        mapping = {888: self.info(requirements=[{"modId": 889}], translations=[{"modId": 890, "fileId": 101, "name": "Traditional Chinese"}]),
                   889: self.info(name="Requirement One", contents=["Scripts/Requirement.pex"], files=[{"fileId": 991, "category": "MAIN", "name": "Requirement archive"}])}
        res = addon.screen_one(self.url, self.catalogue(), nexus=lambda i: mapping[i], ctx=self.ctx)
        self.assertEqual(("ACCEPT", "Requirement One", res["also_needed"][0]["entry"]["name"], "Translation"),
                         (res["verdict"], res["also_needed"][0]["name"], res["entry"]["requires"][0], res["translation"]["category"]))
        mapping[889], mapping[890] = self.info(requirements=[{"modId": 890}]), self.info(requirements=[{"modId": 891}])
        deep = addon.screen_one(self.url, self.catalogue(), nexus=lambda i: mapping[i], ctx=self.ctx)
        self.assertEqual(("REVIEW", "REVIEW"), (deep["verdict"], deep["also_needed"][0]["also_needed"][0]["verdict"]))
        cat = self.catalogue()
        acc = self.screen(info=self.info(contents=["Textures/example.dds"]))
        rev = self.screen(info=self.info(name="Unverified", contents=None), url="https://www.nexusmods.com/skyrimspecialedition/mods/889")
        rev["entry"].update(modid=889, name="Unverified")
        rej = self.screen(info=self.info(contents=["SKSE/Plugins/A.dll"], description="VR only",
            files=[{"fileId": 990, "category": "MAIN", "name": "VR only", "version": "1.2"}]), url="https://www.nexusmods.com/skyrimspecialedition/mods/890")
        out = addon.apply_selected(self.ctx, cat, [acc, rev, rej])
        saved = modops.load_json(self.ctx.catalogue)
        self.assertEqual((1, [888], True, True), (len(out["applied"]), [e["modid"] for e in saved["entries"]], Path(out["backup"]).is_file(), Path(out["manual_page"]).is_file()))
        doc = addon.make_report(self.ctx, [acc, rev, rej], applied=out, lang="zh")
        self.assertEqual(("modops.add-report.v1", 3, "REJECT", ["Clean Modular Content 1.2"]),
                         (doc["schema"], len(doc["screened"]), doc["screened"][2]["verdict"], doc["applied"]))
        self.assertIn('"entries": [', self.ctx.catalogue.read_text(encoding="utf-8"))
        gh = {"name": "Tool", "author": "a", "version": "v1", "updated": "", "adult": False, "metadata_complete": True,
              "description": "General assets", "contents": ["Textures/tool.dds"],
              "files": [{"name": "tool.zip", "digest": "sha256:" + "a" * 64, "browser_download_url": "https://github.com/a/tool/releases/download/v1/tool.zip"}]}
        gh_url = "https://github.com/a/tool/releases/tag/v1"
        r_gh = addon.screen_one(gh_url, self.catalogue(), github=lambda *x: gh, ctx=self.ctx)
        self.assertEqual(("ACCEPT", "a/tool"), (r_gh["verdict"], r_gh["entry"]["repo"]))
        gh["files"][0]["digest"] = None
        self.assertEqual("REVIEW", addon.screen_one(gh_url, self.catalogue(), github=lambda *x: gh, ctx=self.ctx)["verdict"])
        cat2 = self.catalogue()
        parent = self.screen(info=self.info(contents=["Textures/example.dds"], translations=[{"modId": 891, "fileId": 991, "name": "Traditional Chinese"}]))
        rev2 = self.screen(info=self.info(name="Needs Review", contents=None), url="https://www.nexusmods.com/skyrimspecialedition/mods/893")
        rev2["entry"]["name"] = "Needs Review 1.2"
        res2 = addon.apply_selected(self.ctx, cat2, [parent, rev2], include_review=True,
                                    selected_keys=[addon.selection_key(parent), addon.selection_key(rev2), addon.selection_key(parent["translation_row"])])
        ents = modops.load_json(self.ctx.catalogue)["entries"]
        tr_row = next(e for e in ents if e["modid"] == 891)
        self.assertEqual((3, {888, 891, 893}, "Translation", [parent["entry"]["name"]]),
                         (len(res2["applied"]), {e["modid"] for e in ents}, tr_row["category"], tr_row["patch_for"]))
        cat3 = self.catalogue()
        denied = self.screen(info=self.info(contents=["SKSE/Plugins/Bad.dll"], description="VR only"))
        self.assertEqual(([], []), (addon.apply_selected(self.ctx, cat3, [denied])["applied"], modops.load_json(self.ctx.catalogue)["entries"]))

if __name__ == "__main__":
    unittest.main()
