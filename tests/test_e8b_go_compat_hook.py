"""E8b: the compatibility patch flow inside go."""
import inspect, json, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_add as addon, modops_bashtags as bt, modops_compat_patches as cpp
import test_p3_t12c1_compat_patches as _base

YAML = "plugins:\n  - name: 'Target.esp'\n    msg:\n      - type: say\n        content: 'Patch for {0}: {1}'\n" \
       "        subs: [ 'Target', '[Target - Other Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)' ]\n" \
       "        condition: 'active(\"Other.esp\") and not active(\"Target - Other Patch.esp\")'\n"
LUCIEN_YAML = "plugins:\n  - name: 'Lucien.esp'\n    msg:\n      - type: say\n        content: 'Patch for {0}: {1}'\n" \
              "        subs: [ 'Lucien', '[Lucien - Moon and Star Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)' ]\n" \
              "        condition: 'active(\"MoonAndStar.esp\") and not active(\"Target - Other Patch.esp\")'\n"
FILES = [{"fileId": 11, "name": "Main file", "category": "MAIN", "version": "1.0", "date": 5},
         {"fileId": 12, "name": "Target - Other Patch", "category": "OPTIONAL", "version": "1.0", "date": 6}]
INDEX = {11: ["Data/Target.esp"], 12: ["Data/Target - Other Patch.esp"]}

class _Fixtures(FakeMO2):
    YAML, ORDER = YAML, ["Target.esp", "Other.esp"]
    def setUp(self):
        super().setUp()
        self.target = self.entry("Target Mod 1.0", kind="nexus", modid=4000, fileid=1, plugins=["Target.esp"], version="1.0", archive="t.zip")
        self.other = self.entry("Other Mod 1.0", kind="nexus", modid=4001, fileid=1, plugins=["Other.esp"], version="1.0", archive="o.zip")
        self.catalog([self.target, self.other])
        self.ctx.size = 1500
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.entries, self.api_calls = [self.target, self.other], []

    def report_fn(self, ctx):
        order, visible = list(self.ORDER), {}
        for name in order:
            _base.plugin(self.base / name)
            visible[name.casefold()] = {"name": name, "path": self.base / name, "provider": None}
        game = self.base / "Game"
        game.mkdir(exist_ok=True)
        (game / "SkyrimSE.exe").write_bytes(_base._smoke.pe_dll(file_version=(1, 5, 97, 0)))
        return cpp.build_report(bt.Masterlist(bt.parse_yaml(self.YAML), "abc"), order, visible,
                                cpp.make_context(order, visible, _base.Facts((), game), game),
                                modops.load_json(ctx.catalogue), [e["name"] for e in self.entries])

    def files(self, modid):
        self.api_calls.append(("files", modid))
        return FILES

    def resolve(self, report):
        return cpp.resolve_files(report, files=self.files, contents=lambda _m, f: INDEX.get(f))

    def screen(self, urls, catalogue, **kw):
        meta = {"name": "Target - Other Patch", "author": "a", "version": "1.0", "updated": "2026-01-01", "adult": False,
                "metadata_complete": True, "description": "Anniversary Edition", "files": FILES, "contents": INDEX[12], "requirements": [], "translations": []}
        return addon.screen_urls(urls, catalogue, nexus=lambda _: meta, github=lambda *_: {}, rules={}, **kw)

    def run_stage(self, **kw):
        return cpp.go_stage(self.ctx, self.entries, **{"report_fn": self.report_fn, "resolve": self.resolve, "screen": self.screen, **kw})

    def page(self):
        p = self.ctx.downloads / "modops-nexus-click.html"
        return p.read_text(encoding="utf-8") if p.is_file() else ""

class GoCompatHook(_Fixtures, unittest.TestCase):
    def test_end_to_end_and_caching(self):
        summ = self.run_stage()
        self.assertEqual(("OK", 1, [("files", 777)]), (summ["status"], summ["selected"], self.api_calls))
        patch = next(e for e in modops.load_json(self.ctx.catalogue)["entries"] if e.get("fileid") == 12)
        self.assertEqual((777, ["Other Mod 1.0"], ["Target - Other Patch.esp"]), (patch["modid"], patch["patch_for"], patch["plugins"]))
        self.assertTrue("mods/777?tab=files&amp;file_id=12" in self.page() and "Overall: 0/1 done; 1 needed." in self.page())
        self.assertEqual("PENDING_OWNER_CLICK", json.loads((self.ctx.profile_dir / "modops-compat-patches.json").read_text(encoding="utf-8"))["candidates"][0]["status"])
        self.api_calls.clear()
        again = self.run_stage()
        self.assertEqual(([], [], 1), (self.api_calls, again["applied"], sum(1 for e in modops.load_json(self.ctx.catalogue)["entries"] if e.get("fileid") == 12)))

    def test_offline_resolve(self):
        s_off = self.run_stage(resolve=mock.Mock(side_effect=modops.ModopsError("offline")))
        self.assertTrue(s_off["status"] == "UNVERIFIED" and "file list unavailable" in s_off["reason"] and len(modops.load_json(self.ctx.catalogue)["entries"]) == 2)

    def test_no_api_key(self):
        s_no = self.run_stage(resolve=lambda r: cpp.resolve_files(r, files=mock.Mock(side_effect=modops.ModopsError("no API key")), contents=lambda _m, f: INDEX.get(f)))
        self.assertTrue(s_no["status"] == "UNVERIFIED" and "Nexus file list unavailable" in s_no["reason"] and "Plain URL only" in self.page() and "file_id=" not in self.page())

    def test_name_only_unconfirmed(self):
        s_name = self.run_stage(resolve=lambda r: cpp.resolve_files(r, files=self.files, contents=lambda m, f: None), screen=lambda *a, **k: [])
        self.assertEqual(("OK", "NAME_ONLY"), (s_name["status"], json.loads((self.ctx.profile_dir / "modops-compat-patches.json").read_text(encoding="utf-8"))["candidates"][0]["file_check"]))
        self.assertTrue("file not confirmed: NAME_ONLY" in self.page() and 'file_id=12"' not in self.page())

    def test_refused_by_add_gate(self):
        s_ref = self.run_stage(apply_fn=mock.Mock(side_effect=modops.ModopsError("selected mods require size 2000; current size 1500")))
        self.assertEqual(("UNVERIFIED", "REFUSED_BY_GATE"), (s_ref["status"], json.loads((self.ctx.profile_dir / "modops-compat-patches.json").read_text(encoding="utf-8"))["candidates"][0]["status"]))
        self.assertTrue("refused by the add gate" in s_ref["reason"] and 'file_id=12"' not in self.page() and len(modops.load_json(self.ctx.catalogue)["entries"]) == 2)

    def test_per_row_fallback_switches_and_go_wiring(self):
        rep = self.report_fn(self.ctx)
        rep["candidates"][0].update(nexus_modid=777, file_id=12)
        rows = [{"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777", "verdict": "ACCEPT", "file_id": fid,
                 "manifest": {"known": True, "plugins": ["Target - Other Patch.esp"]},
                 "entry": {"name": f"Patch {fid}", "kind": "nexus", "modid": 777, "fileid": fid, "archive": f"p{fid}.zip", "patch_for": ["Other Mod 1.0"]}} for fid in (12, 13)]
        seen = []
        def apply_fn(ctx, cat, results, **kw):
            seen.append(len(kw["selected_keys"]))
            if len(kw["selected_keys"]) > 1 or kw["selected_keys"][0].endswith("#13"):
                raise modops.ModopsError("required Nexus dependency modid [824] not ticked")
            return {"applied": ["Patch 12"]}
        out = cpp.publish_candidates(self.ctx, modops.load_json(self.ctx.catalogue), rep, rows, apply_fn=apply_fn, per_row_fallback=True)
        self.assertTrue((seen, out["applied"]["applied"], len(out["refused"])) == ([2, 1, 1], ["Patch 12"], 1) and "824" in out["refused"][0]["reason"])
        with self.assertRaises(modops.ModopsError):
            cpp.publish_candidates(self.ctx, modops.load_json(self.ctx.catalogue), rep, rows, apply_fn=apply_fn)
        self.entries = [self.target]
        s_unsel = self.run_stage()
        self.assertEqual((1, 0, 2), (s_unsel["target_not_selected"], s_unsel["selected"], len(modops.load_json(self.ctx.catalogue)["entries"])))
        self.entries = [self.target, self.other]
        self.assertEqual("UNVERIFIED", self.run_stage(report_fn=lambda _: {"status": "NO_MASTERLIST"})["status"])
        cat = modops.load_json(self.ctx.catalogue)
        cat["scale"] = {"compat_patches": False}
        modops.write_json(self.ctx.catalogue, cat)
        self.assertEqual({"status": "DISABLED"}, self.run_stage())
        src = inspect.getsource(modops.run_go)
        self.assertTrue("go_compat_patches(ctx, entries)" in src and src.index("go_compat_patches(ctx, entries)") < src.index("incoming=acquire(") and src.index("go_compat_patches(ctx, entries)") < src.index("requirements_audit(ctx)"))
        with mock.patch.object(cpp, "go_stage", side_effect=AssertionError("must not run")):
            self.ctx.dry = True
            self.assertEqual("SKIPPED", modops.go_compat_patches(self.ctx, self.entries)["status"])
            self.ctx.dry, self.ctx.acquire_only = False, True
            self.assertEqual("SKIPPED", modops.go_compat_patches(self.ctx, self.entries)["status"])
        self.ctx.dry = self.ctx.acquire_only = False
        with mock.patch.object(cpp, "go_stage", side_effect=modops.ModopsError("boom")):
            self.assertEqual("UNVERIFIED", modops.go_compat_patches(self.ctx, self.entries)["status"])

class LucienShape(_Fixtures, unittest.TestCase):
    YAML, ORDER = LUCIEN_YAML, ["Lucien.esp", "MoonAndStar.esp"]
    def setUp(self):
        super().setUp()
        self.lucien = self.entry("Lucien 1.7.2", kind="nexus", modid=777, fileid=5, plugins=["Lucien.esp"], version="1.7.2", archive="l.zip", tier=1500)
        self.moon = self.entry("Moon and Star 3.2", kind="nexus", modid=4002, fileid=1, plugins=["MoonAndStar.esp"], version="3.2", archive="m.zip")
        self.catalog([self.lucien, self.moon])
        self.ctx.size = 1000

    def test_trigger_tier_selection_dropped_candidates_and_refusal_explanation(self):
        self.entries = [self.moon]
        s1 = self.run_stage()
        self.assertEqual((1, 0, 2), (s1["target_not_selected"], s1["selected"], len(modops.load_json(self.ctx.catalogue)["entries"])))
        r_txt = s1["target_not_selected_reasons"][0]
        self.assertTrue("trigger plugin Lucien.esp is owned by 'Lucien 1.7.2' (tier 1500)" in r_txt and "not selected at size 1000" in r_txt and "file_id=12" not in self.page())
        self.ctx.size, self.entries = 1500, [self.lucien, self.moon]
        self.assertEqual(1, self.run_stage()["selected"])
        patch = next(e for e in modops.load_json(self.ctx.catalogue)["entries"] if e.get("fileid") == 12)
        self.assertEqual(({"Lucien 1.7.2", "Moon and Star 3.2"}, ["Moon and Star 3.2"], 1500), (set(patch["requires"]), patch["patch_for"], patch["tier"]))
        rep = {"candidates": [{"nexus_modid": 29194, "file_id": 146332, "status": "PENDING_OWNER_CLICK", "patch_for": ["AI Overhaul"], "patch_plugins": ["A.esp"], "master_owners": {"3DNPC.esp": "3DNPC", "AIO.esp": "AI Overhaul"}},
                              {"nexus_modid": 29194, "file_id": None, "status": "TARGET_NOT_SELECTED", "patch_for": ["LAL"], "patch_plugins": ["B.esp"], "master_owners": {"LAL.esp": "LAL"}}]}
        ent = cpp.prepare_rows(rep, [{"verdict": "ACCEPT", "manifest": {"known": True, "plugins": ["A.esp"]}, "entry": {"name": "P", "modid": 29194, "fileid": 146332}}])[0]["entry"]
        self.assertEqual((["AI Overhaul"], ["3DNPC", "AI Overhaul"]), (ent["patch_for"], ent["requires"]))
        cat, e_p = modops.load_json(self.ctx.catalogue), {"name": "P", "requires": ["Lucien 1.7.2", "Moon and Star 3.2"], "patch_for": ["Moon and Star 3.2"]}
        txt = cpp.explain_refusal(modops.ModopsError("selected mods require size 1500; current size 1000"), e_p, cat, 1000)
        self.assertTrue("requires 'Lucien 1.7.2' is tier 1500" in txt and "Moon and Star" not in txt.split("(", 1)[1])
        self.assertIn("no requires/patch_for entry is above size 1000", cpp.explain_refusal(modops.ModopsError("selected mods require size 1500; current size 1000"), {"name": "Q", "requires": ["Moon and Star 3.2"]}, cat, 1000))
        self.assertEqual("plain gate text", cpp.explain_refusal(modops.ModopsError("plain gate text"), e_p, cat, 1000))

if __name__ == "__main__":
    unittest.main()
