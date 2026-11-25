"""Offline checks for the single owner download page (E8): merge, dedupe, cache removal,
URL-only section, FOMOD info rows, atomic write and legacy redirects. No network."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops
import modops_owner_click as owner
import modops_add


def _nexus(name, modid, fileid, archive):
    return {"name": name, "kind": "nexus", "modid": modid, "fileid": fileid, "archive": archive}


class OwnerDownloadPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.downloads = self.root / "downloads"
        self.downloads.mkdir()
        # Any network use is a test failure.
        for target in ("urllib.request.urlopen", "modops.nexus_query", "modops.nexus_files"):
            patcher = mock.patch(target, side_effect=AssertionError("network used: " + target))
            patcher.start()
            self.addCleanup(patcher.stop)

    def cache_archive(self, name, modid, fileid, data):
        path = self.cache / name
        path.write_bytes(data)
        index_path = self.cache / modops.CACHE_INDEX
        rows = {}
        if index_path.is_file():
            rows = json.loads(index_path.read_text(encoding="utf-8"))["archives"]
        rows[name] = {"kind": "nexus", "modid": modid, "fileid": fileid, "size": len(data),
                      "sha256": hashlib.sha256(data).hexdigest(),
                      "md5": hashlib.md5(data).hexdigest()}
        index_path.write_text(json.dumps({"schema": "dbw.archive-cache.v1", "archives": rows}),
                              encoding="utf-8")
        return path

    def test_merge_three_sources_and_dedupe_by_modid_fileid(self):
        required = [_nexus("Alpha", 50, 70, "alpha.7z")]
        optional = [{"name": "Alpha 4K", "modid": 50, "fileid": 70, "archive": "alpha-4k.7z"},
                    {"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        compat = [{"status": "PENDING_OWNER_CLICK", "nexus_modid": 52, "file_id": 72,
                   "file_name": "Gamma Patch.7z", "file_check": "MATCH", "patch_plugins": ["Gamma Patch.esp"],
                   "patch_for": ["Gamma Mod"], "trigger_plugin": "Gamma.esp"}]
        plan = owner.owner_click_plan(required=required, optional_4k=optional,
                                      compat_candidates=compat, cache_roots=[self.cache])
        counts = plan["counts"]
        self.assertEqual(1, counts["groups"]["required"])
        self.assertEqual(1, counts["groups"]["compat"])
        self.assertEqual(1, counts["groups"]["4k"])
        self.assertEqual(3, counts["download_rows"])  # (50,70) merged once, so 2 4K sources become 1 row
        self.assertEqual(1, counts["merged_duplicates"])
        alpha = plan["groups"]["required"][0]
        self.assertEqual((50, 70), (alpha["modid"], alpha["fileid"]))
        self.assertEqual(["required", "4K"], alpha["reasons"])
        self.assertEqual("https://www.nexusmods.com/skyrimspecialedition/mods/52?tab=files&file_id=72",
                         plan["groups"]["compat"][0]["url"])
        self.assertEqual("compatibility patch for Gamma Mod", plan["groups"]["compat"][0]["reasons"][0])
        self.assertEqual("Gamma Patch.esp", plan["groups"]["compat"][0]["mod_name"])
        self.assertEqual(3, sum(counts["sources"].values()) - counts["merged_duplicates"])

    def test_cached_verified_rows_removed_corrupt_cache_kept(self):
        self.cache_archive("good.7z", 60, 80, b"good bytes")
        bad = self.cache_archive("bad.7z", 61, 81, b"expected bytes")
        bad.write_bytes(b"tampered bytes")  # same name, wrong content
        required = [_nexus("Good", 60, 80, "good.7z"), _nexus("Bad", 61, 81, "bad.7z"),
                    _nexus("Owed", 62, 82, "owed.7z")]
        plan = owner.owner_click_plan(required=required, cache_roots=[self.cache])
        self.assertEqual([(61, 81), (62, 82)], [(r["modid"], r["fileid"]) for r in plan["groups"]["required"]])
        self.assertEqual(1, plan["counts"]["cached_removed"]["required"])
        self.assertEqual(b"tampered bytes", bad.read_bytes())  # read only, never quarantined
        self.assertTrue((self.cache / "good.7z").is_file())

    def test_arrived_pairs_dropped_like_cached(self):
        required = [_nexus("Alpha", 50, 70, "a.7z"), _nexus("Beta", 51, 71, "b.7z")]
        plan = owner.owner_click_plan(required=required, arrived=[(50, 70)], cache_roots=[])
        self.assertEqual([(51, 71)], [(r["modid"], r["fileid"]) for r in plan["groups"]["required"]])

    def test_url_only_section_is_plain_text_and_not_a_download(self):
        required = [{"name": "No File Id", "kind": "nexus", "modid": 90, "fileid": None, "archive": ""}]
        compat = [{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 91, "file_id": None,
                   "trigger_plugin": "Url.esp", "url_text": ["https://www.nexusmods.com/skyrimspecialedition/mods/91"],
                   "patch_for": [], "patch_plugins": []}]
        plan = owner.owner_click_plan(required=required, compat_candidates=compat, cache_roots=[])
        self.assertEqual(0, plan["counts"]["download_rows"])
        self.assertEqual(2, plan["counts"]["url_only_rows"])
        page = owner.render_owner_download_html(plan)
        self.assertIn("<code>https://www.nexusmods.com/skyrimspecialedition/mods/90?tab=files</code>", page)
        self.assertIn("mods/91", page)
        self.assertNotIn('<li><a href="https://www.nexusmods.com/skyrimspecialedition/mods/91', page)
        self.assertEqual([], modops_add.pending_nexus_click_entries(self._write(page)))

    def test_needs_fomod_pin_is_info_only(self):
        compat = [{"status": "PENDING_OWNER_CLICK", "nexus_modid": 70, "file_id": 700,
                   "file_name": "Pinned.7z", "file_check": "MATCH", "patch_plugins": ["Pinned.esp"], "patch_for": ["Base"],
                   "trigger_plugin": "Base.esp"}]
        pins = [{"modid": 70, "fileid": 700, "name": "Pinned.7z"}]
        plan = owner.owner_click_plan(compat_candidates=compat, needs_fomod_pin=pins, cache_roots=[])
        self.assertEqual(0, plan["counts"]["groups"]["compat"])
        self.assertEqual(1, plan["counts"]["needs_fomod_pin_info"])
        page = owner.render_owner_download_html(plan)
        self.assertNotIn("mods/70?tab=files&amp;file_id=700", page.split("Info only")[0])
        self.assertIn("not a download", page)

    def test_non_nexus_assets_not_listed_on_owner_page(self):
        required = [{"name": "Gh", "kind": "github", "repo": "a/b", "tag": "v1", "archive": "x.zip"},
                    _nexus("Alpha", 50, 70, "a.7z")]
        plan = owner.owner_click_plan(required=required, cache_roots=[])
        self.assertEqual(1, plan["counts"]["non_nexus_skipped"])
        self.assertEqual(1, plan["counts"]["groups"]["required"])

    def test_write_is_atomic_and_legacy_4k_names_redirect(self):
        required = [_nexus("Alpha", 50, 70, "a.7z")]
        optional = [{"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        plan = owner.write_owner_download_page(self.downloads, required=required,
                                               optional_4k=optional, cache_roots=[self.cache])
        page = self.downloads / "modops-nexus-click.html"
        self.assertEqual(str(page), plan["page"])
        text = page.read_text(encoding="utf-8")
        self.assertIn("Overall: 0/1 done; 1 needed.", text)
        self.assertIn("optional 4K upgrades", text)
        self.assertNotIn("Compatibility patches", text)  # no compatibility rows, no empty heading
        self.assertEqual({"modops-nexus-click.html", "modops-nexus-click-4k.html",
                          "modops-nexus-click-4k-part2.html"} - {"modops-nexus-click.html"},
                         {Path(p).name for p in plan["legacy"]})
        stub = (self.downloads / "modops-nexus-click-4k.html").read_text(encoding="utf-8")
        self.assertIn('content="0; url=modops-nexus-click.html"', stub)
        self.assertNotIn("click Files", stub)
        self.assertEqual([], [p for p in self.downloads.iterdir() if p.name.endswith(".modops-tmp")])
        # the add path reads back required rows only: 4K and compatibility rows are marked
        entries = modops_add.pending_nexus_click_entries(page)
        self.assertEqual({(50, 70)}, {(e["modid"], e["fileid"]) for e in entries})
        self.assertIn('<li data-group="4k">', text)

    def test_write_without_legacy_leaves_old_names_alone(self):
        (self.downloads / "modops-nexus-click-4k.html").write_text("old", encoding="utf-8")
        plan = owner.write_owner_download_page(self.downloads, required=[_nexus("A", 1, 2, "a.7z")],
                                               cache_roots=[], write_legacy=False)
        self.assertEqual([], plan["legacy"])
        self.assertEqual("old", (self.downloads / "modops-nexus-click-4k.html").read_text(encoding="utf-8"))

    def test_rejects_invalid_ids_instead_of_guessing(self):
        with self.assertRaisesRegex(ValueError, "lacks modid"):
            owner.owner_click_plan(required=[{"name": "X", "kind": "nexus", "modid": None, "fileid": 3}],
                                   cache_roots=[])
        with self.assertRaisesRegex(ValueError, "exact modid/fileid"):
            owner.owner_click_plan(needs_fomod_pin=[{"modid": 1, "fileid": None, "name": "Z"}],
                                   cache_roots=[])

    def test_compat_rows_need_a_confirmed_file(self):
        def item(check, fid, **extra):
            row = {"status": "PENDING_OWNER_CLICK", "nexus_modid": 80, "file_id": fid,
                   "file_name": "P.7z", "file_check": check, "patch_plugins": ["P.esp"],
                   "patch_for": ["Base"], "trigger_plugin": "Base.esp", "url_text": []}
            row.update(extra)
            return row
        compat = [item("MATCH", 800), item("NAME_ONLY", 801),
                  item("MATCH", 803, patch_check="MISMATCH"), item("MATCH", 806, needs_pin=True),
                  item(None, 810)]
        plan = owner.owner_click_plan(compat_candidates=compat, cache_roots=[])
        self.assertEqual([800], [r["fileid"] for r in plan["groups"]["compat"]])
        self.assertEqual(4, plan["counts"]["compat_unconfirmed"])
        text = owner.render_owner_download_html(plan)
        self.assertIn("file not confirmed: NAME_ONLY", text)
        self.assertIn("file not confirmed: MATCH/MISMATCH", text)
        for fileid in (801, 803, 806, 810):
            self.assertNotIn("file_id=%d" % fileid, text)

    def test_page_keeps_overall_progress_and_auto_refresh(self):
        required = [_nexus("Mod %02d" % i, 100 + i, 200 + i, "m%02d.7z" % i) for i in range(30)]
        plan = owner.owner_click_plan(required=required, arrived=[(100 + i, 200 + i) for i in range(5)],
                                      cache_roots=[])
        text = owner.render_owner_download_html(plan)
        self.assertIn("Overall: 5/30 done; 25 needed. 5 archive(s) arrived (MD5 verified)", text)
        self.assertIn('<meta http-equiv="refresh" content="5">', text)
        small = owner.render_owner_download_html(owner.owner_click_plan(required=required[:3], cache_roots=[]))
        self.assertNotIn("refresh", small)
        self.assertIn("Overall: 0/3 done; 3 needed.", small)
        done = owner.render_owner_download_html(owner.owner_click_plan(
            required=required[:3], arrived=[(100 + i, 200 + i) for i in range(3)], cache_roots=[]))
        self.assertIn("Nothing to click", done)
        self.assertNotIn("<li", done)

    def test_every_value_is_escaped(self):
        required = [{"name": "<script>alert(1)</script>", "kind": "nexus", "modid": 5, "fileid": 6,
                     "archive": '"><img src=x onerror=alert(2)>'}]
        compat = [{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 7, "trigger_plugin": "<b>X</b>.esp",
                   "url_text": ["javascript:alert(3)", '"><svg onload=alert(4)>'], "patch_for": ['"><i>'],
                   "patch_plugins": []}]
        pins = [{"modid": 8, "fileid": 9, "name": "<u onclick=alert(5)>"}]
        text = owner.render_owner_download_html(owner.owner_click_plan(
            required=required, compat_candidates=compat, needs_fomod_pin=pins, cache_roots=[]))
        for needle in ("<script>", "<img", "<svg", "<b>", "<i>", "<u ", 'href="javascript'):
            self.assertNotIn(needle, text)
        self.assertIn("&lt;script&gt;", text)
        hrefs = __import__("re").findall(r'href="([^"]+)"', text)
        self.assertTrue(all(h.startswith("https://www.nexusmods.com/skyrimspecialedition/mods/") for h in hrefs))

    def test_one_builder_for_every_writer(self):
        """nexus_click_page, the add path and the compat page all give the same page."""
        required = [_nexus("Alpha", 50, 70, "a.7z")]
        optional = [{"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        direct = self.downloads / "direct.html"
        modops.nexus_click_page(required, direct, optional=optional)
        built = owner.write_owner_download_page(self.downloads, required=required, optional_4k=optional,
                                                write_legacy=False)
        self.assertEqual(direct.read_text(encoding="utf-8"),
                         (self.downloads / "modops-nexus-click.html").read_text(encoding="utf-8"))
        self.assertEqual("modops-nexus-click.html", Path(built["page"]).name)

    def test_four_k_rows_stay_optional_after_an_add(self):
        """A writer that knows only the required list (the add path) keeps the saved 4K rows as 4K
        rows and never turns them into required downloads."""
        class Ctx:
            downloads = self.downloads
            download_cache = None
        ctx = Ctx()
        optional = [{"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        owner.write_page_with_state(ctx, [_nexus("Alpha", 50, 70, "a.7z")], optional=optional)
        page = self.downloads / "modops-nexus-click.html"
        pending = modops_add.pending_nexus_click_entries(page)
        self.assertEqual([(50, 70)], [(e["modid"], e["fileid"]) for e in pending])
        owner.write_page_with_state(ctx, pending + [_nexus("Gamma", 51, 71, "g.7z")])  # as apply_selected does
        text = page.read_text(encoding="utf-8")
        self.assertIn("Overall: 0/2 done; 2 needed.", text)
        self.assertIn('<li data-group="4k"><a href=', text)
        self.assertEqual({(50, 70), (51, 71)},
                         {(e["modid"], e["fileid"]) for e in modops_add.pending_nexus_click_entries(page)})
        # an acquire pass that has the 4K list of its run replaces the saved list
        owner.write_page_with_state(ctx, [], optional=[])
        self.assertNotIn("optional 4K", page.read_text(encoding="utf-8"))

    def _write(self, text):
        path = self.downloads / "probe-page.html"
        path.write_text(text, encoding="utf-8")
        return path


if __name__ == "__main__":
    unittest.main()
