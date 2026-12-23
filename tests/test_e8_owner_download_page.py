"""Offline checks for the single owner download page (E8): merge, dedupe, cache removal,"""
import hashlib, json, os, re, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import modops
import modops_add, modops_owner_click as owner

_nexus = lambda name, modid, fileid, archive: {"name": name, "kind": "nexus", "modid": modid, "fileid": fileid, "archive": archive}

class OwnerDownloadPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache, self.downloads = self.root / "cache", self.root / "downloads"
        self.cache.mkdir()
        self.downloads.mkdir()
        for target in ("urllib.request.urlopen", "modops.nexus_query", "modops.nexus_files"):
            p = mock.patch(target, side_effect=AssertionError("network used: " + target))
            p.start()
            self.addCleanup(p.stop)

    def cache_archive(self, name, modid, fileid, data):
        p, ip = self.cache / name, self.cache / modops.CACHE_INDEX
        p.write_bytes(data)
        rows = json.loads(ip.read_text(encoding="utf-8"))["archives"] if ip.is_file() else {}
        rows[name] = {"kind": "nexus", "modid": modid, "fileid": fileid, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "md5": hashlib.md5(data).hexdigest()}
        ip.write_text(json.dumps({"schema": "dbw.archive-cache.v1", "archives": rows}), encoding="utf-8")
        return p

    def test_merge_cache_arrived_url_only_pin_and_non_nexus(self):
        opt = [{"name": "Alpha 4K", "modid": 50, "fileid": 70, "archive": "alpha-4k.7z"}, {"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        compat = [{"status": "PENDING_OWNER_CLICK", "nexus_modid": 52, "file_id": 72, "file_name": "Gamma Patch.7z", "file_check": "MATCH",
                   "patch_plugins": ["Gamma Patch.esp"], "patch_for": ["Gamma Mod"], "trigger_plugin": "Gamma.esp"}]
        plan = owner.owner_click_plan(required=[_nexus("Alpha", 50, 70, "alpha.7z")], optional_4k=opt, compat_candidates=compat, cache_roots=[self.cache])
        c, a = plan["counts"], plan["groups"]["required"][0]
        self.assertEqual((1, 1, 1, 3, 1, (50, 70), ["required", "4K"], "https://www.nexusmods.com/skyrimspecialedition/mods/52?tab=files&file_id=72",
                          "compatibility patch for Gamma Mod", "Gamma Patch.esp", 3),
                         (c["groups"]["required"], c["groups"]["compat"], c["groups"]["4k"], c["download_rows"], c["merged_duplicates"],
                          (a["modid"], a["fileid"]), a["reasons"], plan["groups"]["compat"][0]["url"], plan["groups"]["compat"][0]["reasons"][0],
                          plan["groups"]["compat"][0]["mod_name"], sum(c["sources"].values()) - c["merged_duplicates"]))
        self.cache_archive("good.7z", 60, 80, b"good bytes")
        bad = self.cache_archive("bad.7z", 61, 81, b"expected bytes")
        bad.write_bytes(b"tampered bytes")
        p2 = owner.owner_click_plan(required=[_nexus("Good", 60, 80, "good.7z"), _nexus("Bad", 61, 81, "bad.7z"), _nexus("Owed", 62, 82, "owed.7z")], cache_roots=[self.cache])
        self.assertEqual(([(61, 81), (62, 82)], 1, b"tampered bytes", True),
                         ([(r["modid"], r["fileid"]) for r in p2["groups"]["required"]], p2["counts"]["cached_removed"]["required"], bad.read_bytes(), (self.cache / "good.7z").is_file()))
        p3 = owner.owner_click_plan(required=[_nexus("Alpha", 50, 70, "a.7z"), _nexus("Beta", 51, 71, "b.7z")], arrived=[(50, 70)], cache_roots=[])
        self.assertEqual([(51, 71)], [(r["modid"], r["fileid"]) for r in p3["groups"]["required"]])
        p4 = owner.owner_click_plan(required=[{"name": "No File Id", "kind": "nexus", "modid": 90, "fileid": None, "archive": ""}],
                                    compat_candidates=[{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 91, "file_id": None, "trigger_plugin": "Url.esp",
                                                        "url_text": ["https://www.nexusmods.com/skyrimspecialedition/mods/91"], "patch_for": [], "patch_plugins": []}], cache_roots=[])
        pg4 = owner.render_owner_download_html(p4)
        self.assertEqual((0, 2, []), (p4["counts"]["download_rows"], p4["counts"]["url_only_rows"], modops_add.pending_nexus_click_entries(self._write(pg4))))
        self.assertTrue("<code>https://www.nexusmods.com/skyrimspecialedition/mods/90?tab=files</code>" in pg4 and "mods/91" in pg4 and '<li><a href="https://www.nexusmods.com/skyrimspecialedition/mods/91' not in pg4)
        p5 = owner.owner_click_plan(compat_candidates=[{"status": "PENDING_OWNER_CLICK", "nexus_modid": 70, "file_id": 700, "file_name": "Pinned.7z", "file_check": "MATCH",
                                                        "patch_plugins": ["Pinned.esp"], "patch_for": ["Base"], "trigger_plugin": "Base.esp"}],
                                    needs_fomod_pin=[{"modid": 70, "fileid": 700, "name": "Pinned.7z"}], cache_roots=[])
        pg5 = owner.render_owner_download_html(p5)
        self.assertTrue((p5["counts"]["groups"]["compat"], p5["counts"]["needs_fomod_pin_info"]) == (0, 1) and "mods/70?tab=files&amp;file_id=700" not in pg5.split("Info only")[0] and "not a download" in pg5)
        p6 = owner.owner_click_plan(required=[{"name": "Gh", "kind": "github", "repo": "a/b", "tag": "v1", "archive": "x.zip"}, _nexus("Alpha", 50, 70, "a.7z")], cache_roots=[])
        self.assertEqual((1, 1), (p6["counts"]["non_nexus_skipped"], p6["counts"]["groups"]["required"]))

    def test_write_atomic_legacy_validation_and_compat_confirmation(self):
        opt = [{"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        plan = owner.write_owner_page(self.downloads / owner.OWNER_CLICK_PAGE, required=[_nexus("Alpha", 50, 70, "a.7z")], optional_4k=opt, cache_roots=[self.cache], legacy=True)
        page = self.downloads / "modops-nexus-click.html"
        text, stub = page.read_text(encoding="utf-8"), (self.downloads / "modops-nexus-click-4k.html").read_text(encoding="utf-8")
        self.assertEqual((str(page), {"modops-nexus-click-4k.html", "modops-nexus-click-4k-part2.html"}, [], {(50, 70)}),
                         (plan["page"], {Path(p).name for p in plan["legacy"]}, [p for p in self.downloads.iterdir() if p.name.endswith(".modops-tmp")], {(e["modid"], e["fileid"]) for e in modops_add.pending_nexus_click_entries(page)}))
        self.assertTrue("Overall: 0/1 done; 1 needed." in text and "optional 4K upgrades" in text and "Compatibility patches" not in text and '<li data-group="4k">' in text and 'content="0; url=modops-nexus-click.html"' in stub and "click Files" not in stub)
        (self.downloads / "modops-nexus-click-4k.html").write_text("old", encoding="utf-8")
        p2 = owner.write_owner_page(self.downloads / owner.OWNER_CLICK_PAGE, required=[_nexus("A", 1, 2, "a.7z")], cache_roots=[], legacy=False)
        self.assertEqual(([], "old"), (p2["legacy"], (self.downloads / "modops-nexus-click-4k.html").read_text(encoding="utf-8")))
        for kw, pat in (({"required": [{"name": "X", "kind": "nexus", "modid": None, "fileid": 3}]}, "lacks modid"), ({"needs_fomod_pin": [{"modid": 1, "fileid": None, "name": "Z"}]}, "exact modid/fileid")):
            with self.assertRaisesRegex(ValueError, pat): owner.owner_click_plan(cache_roots=[], **kw)
        item = lambda check, fid, **ex: {"status": "PENDING_OWNER_CLICK", "nexus_modid": 80, "file_id": fid, "file_name": "P.7z", "file_check": check,
                                         "patch_plugins": ["P.esp"], "patch_for": ["Base"], "trigger_plugin": "Base.esp", "url_text": []} | ex
        p3 = owner.owner_click_plan(compat_candidates=[item("MATCH", 800), item("NAME_ONLY", 801), item("MATCH", 803, patch_check="MISMATCH"), item("MATCH", 806, needs_pin=True), item(None, 810)], cache_roots=[])
        t3 = owner.render_owner_download_html(p3)
        self.assertEqual(([800], 4), ([r["fileid"] for r in p3["groups"]["compat"]], p3["counts"]["compat_unconfirmed"]))
        self.assertTrue("file not confirmed: NAME_ONLY" in t3 and "file not confirmed: MATCH/MISMATCH" in t3 and all(f"file_id={fid}" not in t3 for fid in (801, 803, 806, 810)))

    def test_progress_escaping_single_builder_and_4k_state(self):
        req = [_nexus(f"Mod {i:02d}", 100 + i, 200 + i, f"m{i:02d}.7z") for i in range(30)]
        t1 = owner.render_owner_download_html(owner.owner_click_plan(required=req, arrived=[(100 + i, 200 + i) for i in range(5)], cache_roots=[]))
        t2 = owner.render_owner_download_html(owner.owner_click_plan(required=req[:3], cache_roots=[]))
        t3 = owner.render_owner_download_html(owner.owner_click_plan(required=req[:3], arrived=[(100 + i, 200 + i) for i in range(3)], cache_roots=[]))
        self.assertTrue("Overall: 5/30 done; 25 needed. 5 archive(s) arrived (MD5 verified)" in t1 and '<meta http-equiv="refresh" content="30">' in t1 and all(k in t1 for k in ("ol a:visited", "ol a:link", "點擊狀態提示"))
                        and "refresh" not in t2 and "Overall: 0/3 done; 3 needed." in t2 and "Nothing to click" in t3 and "<li" not in t3)
        esc = owner.render_owner_download_html(owner.owner_click_plan(
            required=[{"name": "<script>alert(1)</script>", "kind": "nexus", "modid": 5, "fileid": 6, "archive": '"><img src=x onerror=alert(2)>'}],
            compat_candidates=[{"status": "MASTERLIST_URL_ONLY", "nexus_modid": 7, "trigger_plugin": "<b>X</b>.esp", "url_text": ["javascript:alert(3)", '"><svg onload=alert(4)>'], "patch_for": ['"><i>'], "patch_plugins": []}],
            needs_fomod_pin=[{"modid": 8, "fileid": 9, "name": "<u onclick=alert(5)>"}], cache_roots=[]))
        self.assertTrue(re.search(r"ol a:link,ol a:visited,\.todo\{[^}]*background:#0b57d0", t1) and re.search(r"ol li\.done a:link,ol li\.done a:visited,\.done\{[^}]*background:#e6f4ea", t1)
                        and all(k in t1 for k in ('"dbw-owner-click-v2"', 'id="dbw-reset"', 'id="dbw-hide"', 'id="dbw-q"', '<script id="dbw-click">', 'class="unmark"', "auxclick")) and "dbw-click" not in t3 and 'id="dbw-bar"' not in t3)
        self.assertEqual([(100 + i, 200 + i) for i in range(5, 30)], [(e["modid"], e["fileid"]) for e in modops_add.pending_nexus_click_entries(self._write(t1))])
        self.assertTrue(all(n not in esc for n in ("<script>", "<img", "<svg", "<b>", "<i>", "<u ", 'href="javascript')) and "&lt;script&gt;" in esc)
        self.assertTrue(all(h.startswith("https://www.nexusmods.com/skyrimspecialedition/mods/") for h in re.findall(r'href="([^"]+)"', esc)))
        opt = [{"name": "Beta 4K", "modid": 53, "fileid": 73, "archive": "beta-4k.7z"}]
        direct = self.downloads / "direct.html"
        modops.nexus_click_page([_nexus("Alpha", 50, 70, "a.7z")], direct, optional=opt)
        built = owner.write_owner_page(self.downloads / owner.OWNER_CLICK_PAGE, required=[_nexus("Alpha", 50, 70, "a.7z")], optional_4k=opt, legacy=False)
        self.assertEqual((direct.read_text(encoding="utf-8"), "modops-nexus-click.html"), ((self.downloads / "modops-nexus-click.html").read_text(encoding="utf-8"), Path(built["page"]).name))
        class Ctx:
            downloads, download_cache = self.downloads, None
        ctx = Ctx()
        owner.write_page_with_state(ctx, [_nexus("Alpha", 50, 70, "a.7z")], optional=opt)
        page = self.downloads / "modops-nexus-click.html"
        pending = modops_add.pending_nexus_click_entries(page)
        self.assertEqual([(50, 70)], [(e["modid"], e["fileid"]) for e in pending])
        owner.write_page_with_state(ctx, pending + [_nexus("Gamma", 51, 71, "g.7z")])
        txt = page.read_text(encoding="utf-8")
        self.assertTrue("Overall: 0/2 done; 2 needed." in txt and '<li data-group="4k"><a href=' in txt)
        self.assertEqual({(50, 70), (51, 71)}, {(e["modid"], e["fileid"]) for e in modops_add.pending_nexus_click_entries(page)})
        owner.write_page_with_state(ctx, [], optional=[])
        self.assertNotIn("optional 4K", page.read_text(encoding="utf-8"))

    def test_extensionless_browser_archive_magic_bytes_moved_with_type(self):
        browser = self.root / "browser"
        browser.mkdir()
        z, s, note, part = browser / "3f2a-uuid", browser / "9b1c-uuid", browser / "note", browser / "x.7z.crdownload"
        for p, data in ((z, b"PK\x03\x04zip body"), (s, b"7z\xbc\xaf\x27\x1c7z body"), (note, b"plain"), (part, b"7z\xbc\xaf\x27\x1c")): p.write_bytes(data)
        self.assertEqual([".zip", ".7z", "", "", ".rar", ""], [modops._archive_ext(p) for p in (z, s, note, part, browser / "a.RAR", browser / "missing")])
        hits = {modops.md5(z): [{"modId": 11, "fileId": 21}], modops.md5(s): [{"modId": 12, "fileId": 22}]}
        class Ctx:
            downloads, download_cache, mo2 = self.downloads, None, self.root / "mo2"
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": str(browser)}), mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda vs: {d: hits.get(d, []) for d in vs}):
            got = modops.resolve_nexus(Ctx(), [_nexus("Zed", 11, 21, "zed.zip"), _nexus("Sev", 12, 22, "sev.7z")], wait_seconds=0)
        self.assertEqual(({"Zed": self.downloads / "3f2a-uuid.zip", "Sev": self.downloads / "9b1c-uuid.7z"}, False, False, True),
                         (got, z.exists(), s.exists(), note.exists()))
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": ""}):  # a TEMP downloads dir never scans host drives
            self.assertEqual([Path.home() / "Downloads"], modops._browser_download_dirs(Ctx()))
        locked, acl, real_is_dir, real_iterdir = Path("L:/locked"), Path(str(browser)), Path.is_dir, Path.iterdir
        is_dir = lambda p: (_ for _ in ()).throw(PermissionError("BitLocker locked")) if p == locked else real_is_dir(p)
        iterdir = lambda p: (_ for _ in ()).throw(PermissionError("ACL denied")) if p == acl else real_iterdir(p)
        (self.downloads / "ok.7z").write_bytes(b"7z")
        with mock.patch.object(modops, "_browser_download_dirs", return_value=[locked, acl]), mock.patch.object(Path, "is_dir", is_dir), mock.patch.object(Path, "iterdir", iterdir):
            self.assertEqual([self.downloads, acl], modops._watch_folders(Ctx()))
            self.assertIn(self.downloads / "ok.7z", list(modops._nexus_watch_files(Ctx())))

    def _write(self, text):
        p = self.downloads / "probe-page.html"
        p.write_text(text, encoding="utf-8")
        return p
