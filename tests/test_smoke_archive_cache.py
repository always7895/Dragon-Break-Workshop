"""Offline cache-first Nexus acquisition: cache hits, one grouped click page, quarantine."""
import os, re, time, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, ROOT, modops

class ArchiveCacheSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.store = self.base / "DBW-Cache"
        self.ctx.download_cache = self.store
        modops.check_download_cache_paths(self.ctx)
        p = mock.patch.object(modops.urllib.request, "urlopen", side_effect=AssertionError("no network"))
        p.start()
        self.addCleanup(p.stop)

    def archive(self, path, data=b"TES4"):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("Data/" + path.stem + ".esp", data)
        return path

    row = lambda self, name, modid, fileid, archive: self.entry(name, kind="nexus", modid=modid, fileid=fileid, archive=archive)
    page = lambda self: (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
    click_items = lambda self: re.findall(r"<li .*?</li>", self.page())
    index = lambda self, rows: modops._write_cache_index(self.store, {(self.store / r["archive"]).name: {"name": r["name"], "kind": "nexus", "size": (self.store / r["archive"]).stat().st_size, "sha256": modops.sha256(self.store / r["archive"]), "md5": modops.md5(self.store / r["archive"]), "modid": r["modid"], "fileid": r["fileid"]} for r in rows})

    def test_cache_hits_exclusions_and_grouped_click_page(self):
        rows = [self.row(f"Cached {i}", 100 + i, 200 + i, f"cached-{i}.zip") for i in range(3)]
        for i, r in enumerate(rows):
            self.archive(self.store / r["archive"], bytes([i]) * 8)
        self.index(rows)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("no API")):
            found = modops.resolve_nexus(self.ctx, rows, wait_seconds=0)
        self.assertTrue((set(found), self.click_items()) == ({r["name"] for r in rows}, []) and "href=" not in self.page() and "目前沒有需要你下載的檔案。" in self.page())
        for p in self.store.glob("cached-*.zip"):
            p.unlink()
        nexus = self.row("Cached Nexus", 42, 43, "nexus-cache.zip")
        wanted = self.archive(self.store / nexus["archive"])
        self.index([nexus])
        direct = self.archive(self.store / "direct-extra.zip", b"direct")
        unknown = self.archive(self.store / "unknown-extra.zip", b"unrelated")
        idx = modops.cache_index(self.store)
        idx[direct.name] = {"name": "Direct Extra", "kind": "direct", "size": direct.stat().st_size, "sha256": modops.sha256(direct), "md5": modops.md5(direct)}
        modops._write_cache_index(self.store, idx)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("no API")):
            res = modops.resolve_nexus(self.ctx, [nexus], wait_seconds=0)
        self.assertTrue((res["Cached Nexus"], self.click_items(), direct.is_file(), unknown.is_file()) == (wanted, [], True, True) and "目前沒有需要你下載的檔案。" in self.page())
        direct.unlink()
        unknown.unlink()
        self.index([nexus])
        missing = self.row("Missing Nexus", 54, 55, "not-cached.zip")
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("no API")), self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked"):
            modops.resolve_nexus(self.ctx, [nexus, missing], wait_seconds=0)
        self.assertTrue(len(self.click_items()) == 1 and "mods/42?tab=files" not in self.page() and "mods/54?tab=files" in self.page())
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("excluded")), self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked"):
            modops.resolve_nexus(self.ctx, [nexus], wait_seconds=0, excluded=[wanted])
        self.assertTrue(len(self.click_items()) == 1 and wanted.is_file())
        for p in self.store.iterdir():
            if p.is_file(): p.unlink()
        owner_row = self.row("Owner Cached", 300, 400, "owner.zip")
        owner_p = self.archive(self.store / "owner.zip")
        d_own = modops.md5(owner_p)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: ([{"modId": 300, "fileId": 400}] if d == d_own else []) for d in ds}):
            self.assertEqual((owner_p, []), (modops.resolve_nexus(self.ctx, [owner_row], wait_seconds=0)["Owner Cached"], self.click_items()))
        owner_p.unlink()
        present = [self.row(f"Present {i}", 10 + i, 20 + i, f"present-{i}.zip") for i in range(30)]
        miss = [self.row(f"Missing {i}", 50 + i, 60 + i, f"missing-{i}.zip") for i in range(27)]
        alias = self.row("Missing alias", 50, 60, "missing-0.zip")
        matches = {modops.md5(self.archive(self.ctx.downloads / r["archive"], bytes([i]) * 4)): [{"modId": r["modid"], "fileId": r["fileid"]}] for i, r in enumerate(present)}
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: matches.get(d, []) for d in ds}), self.assertRaisesRegex(modops.ModopsError, "waiting for 27 manually clicked"):
            modops.resolve_nexus(self.ctx, present + miss + [alias], wait_seconds=0)
        txt = self.page()
        self.assertEqual((27, 1), (len(self.click_items()), txt.count("<h1>")))
        self.assertTrue(all(txt.count(f"mods/{r['modid']}?tab=files&amp;file_id={r['fileid']}") == 1 for r in miss) and all(f"mods/{r['modid']}?tab=files" not in txt for r in present) and "還要下載 <b>27</b> 個檔案" in txt and "<h2>" in txt)

    def test_quarantine_partials_mismatches_and_direct_refetch(self):
        old = time.time() - 90000
        stale = self.ctx.downloads / "Mod-1-2.7z.crdownload"
        stale_c = self.store / "Other.zip.part"
        fresh = self.ctx.downloads / "Active.zip.part"
        foreign = self.base / "BrowserDownloads" / "Unconfirmed 1.crdownload"
        for p in (stale, stale_c, fresh, foreign):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"partial")
        for p in (stale, stale_c, foreign):
            os.utime(p, (old, old))
        with mock.patch.object(modops, "nexus_hash_batch", return_value={}), self.assertRaises(modops.ModopsError):
            modops.resolve_nexus(self.ctx, [self.row("Wanted", 1, 2, "Mod-1-2.7z")], wait_seconds=0)
        self.assertEqual({stale, stale_c}, set(modops.stale_partials(self.ctx)))  # a day old, and not the owner's own browser download
        corrupt = self.archive(self.ctx.downloads / "corrupt.zip", b"truncated")
        other = self.archive(self.ctx.downloads / "unrelated.zip", b"other")
        owner = self.archive(self.store / "owner-file.zip", b"owner")
        os.utime(corrupt, ((t := time.time()) - 120, t - 120))  # past the 60 s active-download guard
        kept = self.row("Kept", 9, 10, "kept.zip")
        kept_p = self.archive(self.store / "kept.zip", b"good")
        self.index([kept])
        kept_p.write_bytes(kept_p.read_bytes() + b"bitrot")
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [] for d in ds}), self.assertRaises(modops.ModopsError):
            modops.resolve_nexus(self.ctx, [self.row("Corrupt", 7, 8, "corrupt.zip"), kept], wait_seconds=0)
        self.assertEqual((False, True, True, True, False, True, False, 2),
                         (corrupt.exists(), (self.ctx.downloads / ".dbw-quarantine" / "corrupt.zip").is_file(), other.is_file(), owner.is_file(),
                          kept_p.exists(), (self.store / ".dbw-quarantine" / "kept.zip").is_file(), "kept.zip" in modops.cache_index(self.store), len(self.click_items())))
        good = self.archive(self.base / "good.zip", b"good")
        payload = good.read_bytes()
        bad = self.archive(self.ctx.downloads / "direct.zip", b"bad")
        d_row = self.entry("Direct", kind="direct", archive="direct.zip", url="https://github.com/o/r/releases/download/1/direct.zip", sha256=modops.sha256(good))
        chunks = [payload, b""]
        import modops_net
        with mock.patch.object(modops_net, "build_opener", return_value=mock.Mock(open=lambda req, timeout: mock.MagicMock(__enter__=lambda s: s, __exit__=lambda *a: False, read=lambda _n: chunks.pop(0)))):
            found = modops.acquire(self.ctx, [d_row], wait_seconds=0)
        self.assertEqual((bad, payload), (found["Direct"], bad.read_bytes()))
        self.assertNotEqual(payload, (self.ctx.downloads / ".dbw-quarantine" / "direct.zip").read_bytes())

    def test_an_installed_archive_goes_from_downloads_and_cache(self):
        for folder in (self.ctx.downloads, self.store):
            row = self.row("Mod in " + folder.name, 77, 88, "mod.zip")
            path = self.archive(folder / "mod.zip", folder.name.encode())
            facts = (path.stat().st_size, modops.sha256(path), modops.md5(path))
            with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [{"modId": 77, "fileId": 88}] for d in ds}):
                modops.acquire(self.ctx, [row], wait_seconds=0, on_ready=lambda e, a: modops.install_one(self.ctx, e, a))
            led = next(r for r in modops.provenance_rows(modops.prov_path(self.ctx)) if r["name"] == row["name"])
            self.assertEqual((False, facts, "archive_pruned", 77, 88), (path.exists(), (led["size_bytes"], led["sha256"], led["md5"]), led["status"], led["modid"], led["fileid"]))
            self.assertTrue((self.mo2 / "mods" / row["name"] / "mod.esp").is_file())

class DefaultCacheAndPolicySmoke(FakeMO2, unittest.TestCase):
    def test_defaults_and_no_nexus_automation(self):
        self.assertIsNone(modops.Context(self.args).download_cache)
        store = self.base / "E-Cache"
        for ret, exp in ((store, store), (self.mo2, None)):
            with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": ""}), mock.patch.object(modops, "default_download_cache", return_value=ret):
                self.assertEqual(exp, modops.Context(self.args).download_cache)
        drive = Path(os.path.abspath(self.mo2)).drive
        with mock.patch.object(modops.os, "name", "nt"), mock.patch.dict(os.environ, {"SystemDrive": "E:"}):
            self.assertIsNone(modops.default_download_cache(Path("E:/Games/MO2")))
        with mock.patch.object(modops.os, "name", "nt"), mock.patch.dict(os.environ, {"SystemDrive": "Q:" if drive.upper() != "Q:" else "R:"}):
            self.assertEqual(Path(drive + "\\") / "DBW-Cache", modops.default_download_cache(self.mo2))
        tools = sorted((ROOT / "tools").glob("*.py"))
        for path in tools:
            txt = path.read_text(encoding="utf-8")
            self.assertNotRegex(txt.replace(r"|nxm://([a-z0-9]+)/(mods)/(\d+)", "", path.name == "modops_add.py"), r"nxm://|files/\d+/download")  # a pasted link is only read for its mod number
            if path.name != "modops_nexus_api.py": self.assertNotIn("download_link", txt)  # only the gateway may ask, and only for a Premium account
        self.assertGreater(len(tools), 50)  # the exact limit is in ce10
