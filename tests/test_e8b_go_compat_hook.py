"""E8b: the compatibility patch flow inside go (masterlist message -> exact Nexus file ->
catalogue entry with patch_for -> owner click row), with fakes for the Nexus API."""
import inspect
import json
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as addon
import modops_bashtags as bt
import modops_compat_patches as cpp
import modops_owner_click as owner
import test_p3_t12c1_compat_patches as _base

YAML = """\
plugins:
  - name: 'Target.esp'
    msg:
      - type: say
        content: 'Patch for {0}: {1}'
        subs: [ 'Target', '[Target - Other Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)' ]
        condition: 'active("Other.esp") and not active("Target - Other Patch.esp")'
"""
FILES = [{"fileId": 11, "name": "Main file", "category": "MAIN", "version": "1.0", "date": 5},
         {"fileId": 12, "name": "Target - Other Patch", "category": "OPTIONAL", "version": "1.0", "date": 6}]
INDEX = {11: ["Data/Target.esp"], 12: ["Data/Target - Other Patch.esp"]}


class _Fixtures(FakeMO2):
    def setUp(self):
        super().setUp()
        self.target = self.entry("Target Mod 1.0", kind="nexus", modid=4000, fileid=1,
                                 plugins=["Target.esp"], version="1.0", archive="t.zip")
        self.other = self.entry("Other Mod 1.0", kind="nexus", modid=4001, fileid=1,
                                plugins=["Other.esp"], version="1.0", archive="o.zip")
        self.catalog([self.target, self.other])
        self.ctx.size = 1500
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.entries = [self.target, self.other]
        self.api_calls = []

    # fakes -------------------------------------------------------------
    YAML = YAML
    ORDER = ["Target.esp", "Other.esp"]

    def report_fn(self, ctx):
        order = list(self.ORDER)
        visible = {}
        for name in order:
            path = self.base / name
            _base.plugin(path)
            visible[name.casefold()] = {"name": name, "path": path, "provider": None}
        catalogue = modops.load_json(ctx.catalogue)
        game = self.base / "Game"
        game.mkdir(exist_ok=True)
        (game / "SkyrimSE.exe").write_bytes(_base._smoke.pe_dll(file_version=(1, 5, 97, 0)))
        context = cpp.make_context(order, visible, _base.Facts((), game), game)
        masterlist = bt.Masterlist(bt.parse_yaml(self.YAML), "abc")
        return cpp.build_report(masterlist, order, visible, context, catalogue,
                                [e["name"] for e in self.entries])

    def files(self, modid):
        self.api_calls.append(("files", modid))
        return FILES

    def contents(self, modid, fileid):
        return INDEX.get(fileid)

    def resolve(self, report):
        return cpp.resolve_files(report, files=self.files, contents=self.contents)

    def screen(self, urls, catalogue, **kw):
        meta = {"name": "Target - Other Patch", "author": "a", "version": "1.0", "updated": "2026-01-01",
                "adult": False, "metadata_complete": True, "description": "Anniversary Edition",
                "files": FILES, "contents": INDEX[12], "requirements": [], "translations": []}
        return addon.screen_urls(urls, catalogue, nexus=lambda m: meta, github=lambda *a: {}, rules={}, **kw)

    def run_stage(self, **kw):
        kw.setdefault("report_fn", self.report_fn)
        kw.setdefault("resolve", self.resolve)
        kw.setdefault("screen", self.screen)
        return cpp.go_stage(self.ctx, self.entries, **kw)

    def page(self):
        return (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")


class GoCompatHook(_Fixtures, unittest.TestCase):
    def test_candidate_goes_from_the_masterlist_to_the_catalogue_to_the_click_row(self):
        summary = self.run_stage()
        self.assertEqual("OK", summary["status"], summary)
        self.assertEqual(1, summary["selected"])
        catalogue = modops.load_json(self.ctx.catalogue)
        patch = next(e for e in catalogue["entries"] if e.get("fileid") == 12)
        self.assertEqual(777, patch["modid"])
        self.assertEqual(["Other Mod 1.0"], patch["patch_for"])  # owner of the active target Other.esp
        self.assertEqual(["Target - Other Patch.esp"], patch["plugins"])
        self.assertEqual([("files", 777)], self.api_calls)
        # the page lists it as a required download with its exact file id
        page = self.page()
        self.assertIn("mods/777?tab=files&amp;file_id=12", page)
        self.assertIn("Overall: 0/1 done; 1 needed.", page)
        # the report is in the profile and acquire sees the entry as missing
        report = json.loads((self.ctx.profile_dir / "modops-compat-patches.json").read_text(encoding="utf-8"))
        self.assertEqual("PENDING_OWNER_CLICK", report["candidates"][0]["status"])
        entries = [e for e in catalogue["entries"] if e.get("kind") == "nexus"]
        self.assertIn(12, [e["fileid"] for e in entries])

    def test_second_go_reuses_the_cached_file_and_adds_nothing(self):
        self.run_stage()
        self.api_calls.clear()
        again = self.run_stage()
        self.assertEqual([], self.api_calls)  # the file choice is cached in the profile
        self.assertEqual([], again["applied"])
        entries = modops.load_json(self.ctx.catalogue)["entries"]
        self.assertEqual(1, sum(1 for e in entries if e.get("fileid") == 12))

    def test_offline_gives_unverified_not_a_failure(self):
        def offline(report):
            raise modops.ModopsError("offline")
        summary = self.run_stage(resolve=offline)
        self.assertEqual("UNVERIFIED", summary["status"])
        self.assertIn("file list unavailable", summary["reason"])
        self.assertEqual(2, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_missing_api_access_is_unverified_and_listed_as_text(self):
        def files(modid):
            raise modops.ModopsError("no API key")
        summary = self.run_stage(resolve=lambda r: cpp.resolve_files(r, files=files, contents=self.contents))
        self.assertEqual("UNVERIFIED", summary["status"])
        self.assertIn("Nexus file list unavailable", summary["reason"])
        self.assertEqual(2, len(modops.load_json(self.ctx.catalogue)["entries"]))
        # no file id: the owner page shows the masterlist link text, not a download
        text = self.page()
        self.assertIn("Plain URL only", text)
        self.assertNotIn("file_id=", text)

    def test_unconfirmed_name_only_file_is_never_a_download(self):
        summary = self.run_stage(resolve=lambda r: cpp.resolve_files(r, files=self.files, contents=lambda m, f: None),
                                 screen=lambda urls, cat, **kw: [])
        item = json.loads((self.ctx.profile_dir / "modops-compat-patches.json").read_text(encoding="utf-8"))["candidates"][0]
        self.assertEqual("NAME_ONLY", item["file_check"])
        self.assertEqual("OK", summary["status"])
        text = self.page()
        self.assertIn("file not confirmed: NAME_ONLY", text)
        self.assertNotIn('file_id=12"', text)
        self.assertEqual(2, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_refused_file_is_not_listed_as_a_download(self):
        def refuse(*a, **k):
            raise modops.ModopsError("selected mods require size 2000; current size 1500")
        summary = self.run_stage(apply_fn=refuse)
        self.assertEqual("UNVERIFIED", summary["status"])
        report = json.loads((self.ctx.profile_dir / "modops-compat-patches.json").read_text(encoding="utf-8"))
        self.assertEqual("REFUSED_BY_GATE", report["candidates"][0]["status"])
        self.assertNotIn('file_id=12"', self.page() if (self.ctx.downloads / "modops-nexus-click.html").is_file() else "")

    def test_add_gate_refusal_is_reported_not_raised(self):
        def refuse(*a, **k):
            raise modops.ModopsError("selected mods require size 2000; current size 1500")
        summary = self.run_stage(apply_fn=refuse)
        self.assertEqual("UNVERIFIED", summary["status"])
        self.assertIn("refused by the add gate", summary["reason"])
        self.assertEqual(2, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_one_refused_row_does_not_block_the_others(self):
        report = self.report_fn(self.ctx)
        item = report["candidates"][0]
        item["nexus_modid"] = 777
        rows = []
        for fid in (12, 13):
            rows.append({"url": "https://www.nexusmods.com/skyrimspecialedition/mods/777",
                         "verdict": "ACCEPT", "file_id": fid,
                         "manifest": {"known": True, "plugins": ["Target - Other Patch.esp"]},
                         "entry": {"name": f"Patch {fid}", "kind": "nexus", "modid": 777, "fileid": fid,
                                   "archive": f"p{fid}.zip", "patch_for": ["Other Mod 1.0"]}})
        item["file_id"] = 12
        seen = []

        def apply_fn(ctx, catalogue, results, **kw):
            seen.append(len(kw["selected_keys"]))
            if len(kw["selected_keys"]) > 1 or kw["selected_keys"][0].endswith("#13"):
                raise modops.ModopsError("required Nexus dependency modid [824] not ticked")
            return {"applied": ["Patch 12"]}
        out = cpp.publish_candidates(self.ctx, modops.load_json(self.ctx.catalogue), report, rows,
                                     apply_fn=apply_fn, per_row_fallback=True)
        self.assertEqual([2, 1, 1], seen)
        self.assertEqual(["Patch 12"], out["applied"]["applied"])
        self.assertEqual(1, len(out["refused"]))
        self.assertIn("824", out["refused"][0]["reason"])
        with self.assertRaises(modops.ModopsError):  # without the fallback the batch refusal propagates
            cpp.publish_candidates(self.ctx, modops.load_json(self.ctx.catalogue), report, rows, apply_fn=apply_fn)

    def test_patch_for_a_mod_outside_the_selection_is_not_published(self):
        self.entries = [self.target]  # Other Mod, the patch target, is not selected at this size
        summary = self.run_stage()
        self.assertEqual(1, summary["target_not_selected"])
        self.assertEqual(0, summary["selected"])
        self.assertEqual(2, len(modops.load_json(self.ctx.catalogue)["entries"]))

    def test_scale_switch_turns_the_stage_off(self):
        catalogue = modops.load_json(self.ctx.catalogue)
        catalogue["scale"] = {"compat_patches": False}
        modops.write_json(self.ctx.catalogue, catalogue)
        self.assertEqual({"status": "DISABLED"}, self.run_stage())

    def test_missing_masterlist_is_unverified(self):
        summary = self.run_stage(report_fn=lambda ctx: {"status": "NO_MASTERLIST"})
        self.assertEqual("UNVERIFIED", summary["status"])

    def test_go_hook_is_wired_before_acquire_and_skips_read_only_runs(self):
        source = inspect.getsource(modops.run_go)
        self.assertIn("go_compat_patches(ctx, entries)", source)
        self.assertLess(source.index("go_compat_patches(ctx, entries)"), source.index("incoming=acquire("))
        self.assertLess(source.index("go_compat_patches(ctx, entries)"), source.index("requirements_audit(ctx)"))
        with mock.patch.object(cpp, "go_stage", side_effect=AssertionError("must not run")):
            self.ctx.dry = True
            self.assertEqual("SKIPPED", modops.go_compat_patches(self.ctx, self.entries)["status"])
            self.ctx.dry, self.ctx.acquire_only = False, True
            self.assertEqual("SKIPPED", modops.go_compat_patches(self.ctx, self.entries)["status"])

    def test_go_hook_never_fails_go(self):
        self.ctx.dry = False
        self.ctx.acquire_only = False
        with mock.patch.object(cpp, "go_stage", side_effect=modops.ModopsError("boom")):
            summary = modops.go_compat_patches(self.ctx, self.entries)
        self.assertEqual("UNVERIFIED", summary["status"])


LUCIEN_YAML = """plugins:
  - name: 'Lucien.esp'
    msg:
      - type: say
        content: 'Patch for {0}: {1}'
        subs: [ 'Lucien', '[Lucien - Moon and Star Patch](https://www.nexusmods.com/skyrimspecialedition/mods/777/)' ]
        condition: 'active("MoonAndStar.esp") and not active("Target - Other Patch.esp")'
"""


class LucienShape(_Fixtures, unittest.TestCase):
    """The patch lives on the page of the trigger mod, which is a larger tier than the target."""
    YAML = LUCIEN_YAML
    ORDER = ["Lucien.esp", "MoonAndStar.esp"]

    def setUp(self):
        super().setUp()
        self.lucien = self.entry("Lucien 1.7.2", kind="nexus", modid=777, fileid=5, plugins=["Lucien.esp"],
                                 version="1.7.2", archive="l.zip", tier=1500)
        self.moon = self.entry("Moon and Star 3.2", kind="nexus", modid=4002, fileid=1,
                               plugins=["MoonAndStar.esp"], version="3.2", archive="m.zip")
        self.catalog([self.lucien, self.moon])
        self.ctx.size = 1000

    def test_patch_is_not_added_while_the_trigger_owner_is_not_selected(self):
        self.entries = [self.moon]  # Lucien is tier 1500: not part of size 1000
        summary = self.run_stage()
        self.assertEqual(1, summary["target_not_selected"])
        reason = summary["target_not_selected_reasons"][0]
        self.assertIn("trigger plugin Lucien.esp is owned by 'Lucien 1.7.2' (tier 1500)", reason)
        self.assertIn("not selected at size 1000", reason)
        self.assertEqual(0, summary["selected"])
        self.assertEqual(2, len(modops.load_json(self.ctx.catalogue)["entries"]))
        text = self.page() if (self.ctx.downloads / "modops-nexus-click.html").is_file() else ""
        self.assertNotIn("file_id=12", text)  # no click is asked for a patch whose master is not installed

    def test_with_both_owners_selected_the_patch_requires_them(self):
        self.ctx.size = 1500
        self.entries = [self.lucien, self.moon]
        summary = self.run_stage()
        self.assertEqual(1, summary["selected"], summary)
        patch = next(e for e in modops.load_json(self.ctx.catalogue)["entries"] if e.get("fileid") == 12)
        self.assertEqual({"Lucien 1.7.2", "Moon and Star 3.2"}, set(patch["requires"]))
        self.assertEqual(["Moon and Star 3.2"], patch["patch_for"])
        self.assertEqual(1500, patch["tier"])  # raised to the tier of the mod it masters

    def test_a_dropped_candidate_does_not_lend_its_targets_to_another_file_of_the_page(self):
        import modops_compat_patches as c
        report = {"candidates": [
            {"nexus_modid": 29194, "file_id": 146332, "status": "PENDING_OWNER_CLICK", "patch_for": ["AI Overhaul"],
             "patch_plugins": ["A.esp"], "master_owners": {"3DNPC.esp": "3DNPC", "AIO.esp": "AI Overhaul"}},
            {"nexus_modid": 29194, "file_id": None, "status": "TARGET_NOT_SELECTED", "patch_for": ["LAL"],
             "patch_plugins": ["B.esp"], "master_owners": {"LAL.esp": "LAL"}}]}
        row = {"verdict": "ACCEPT", "manifest": {"known": True, "plugins": ["A.esp"]},
               "entry": {"name": "P", "modid": 29194, "fileid": 146332}}
        entry = c.prepare_rows(report, [row])[0]["entry"]
        self.assertEqual(["AI Overhaul"], entry["patch_for"])
        self.assertEqual(["3DNPC", "AI Overhaul"], entry["requires"])

    def test_refusal_names_the_requirement_that_raised_the_tier(self):
        import modops_compat_patches as c
        catalogue = modops.load_json(self.ctx.catalogue)
        entry = {"name": "P", "requires": ["Lucien 1.7.2", "Moon and Star 3.2"], "patch_for": ["Moon and Star 3.2"]}
        text = c.explain_refusal(modops.ModopsError("selected mods require size 1500; current size 1000"),
                                 entry, catalogue, 1000)
        self.assertIn("requires 'Lucien 1.7.2' is tier 1500", text)
        self.assertNotIn("Moon and Star", text.split("(", 1)[1])
        other = c.explain_refusal(modops.ModopsError("selected mods require size 1500; current size 1000"),
                                  {"name": "Q", "requires": ["Moon and Star 3.2"]}, catalogue, 1000)
        self.assertIn("no requires/patch_for entry is above size 1000", other)
        self.assertEqual("plain gate text", c.explain_refusal(modops.ModopsError("plain gate text"), entry,
                                                              catalogue, 1000))


if __name__ == "__main__":
    unittest.main()
