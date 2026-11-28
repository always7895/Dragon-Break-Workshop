"""Offline cache-first Nexus acquisition: cache hits, one grouped click page, quarantine."""
import os
import re
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops


def no_network(*_args, **_kwargs):
    raise AssertionError("no network in cache tests")


class ArchiveCacheSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.store = self.base / "DBW-Cache"
        self.ctx.download_cache = self.store
        modops.check_download_cache_paths(self.ctx)
        self.net = mock.patch.object(modops.urllib.request, "urlopen", side_effect=no_network)
        self.net.start()
        self.addCleanup(self.net.stop)

    def archive(self, path, data=b"TES4"):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("Data/" + path.stem + ".esp", data)
        return path

    def row(self, name, modid, fileid, archive):
        return self.entry(name, kind="nexus", modid=modid, fileid=fileid, archive=archive)

    def page(self):
        return (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")

    def click_items(self):
        return re.findall(r"<li>.*?</li>", self.page())

    def index(self, rows):
        archives = {}
        for row in rows:
            path = self.store / row["archive"]
            archives[path.name] = {"name": row["name"], "kind": "nexus",
                                   "size": path.stat().st_size, "sha256": modops.sha256(path),
                                   "md5": modops.md5(path), "modid": row["modid"],
                                   "fileid": row["fileid"]}
        modops._write_cache_index(self.store, archives)

    def test_full_cache_hit_gives_zero_click_entries_and_no_metadata_call(self):
        rows = [self.row(f"Cached {i}", 100 + i, 200 + i, f"cached-{i}.zip") for i in range(3)]
        for i, row in enumerate(rows):
            self.archive(self.store / row["archive"], bytes([i]) * 8)
        self.index(rows)
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("index makes metadata unnecessary")):
            found = modops.resolve_nexus(self.ctx, rows, wait_seconds=0)
        self.assertEqual({r["name"] for r in rows}, set(found))
        self.assertEqual([], self.click_items())
        self.assertNotIn("href=", self.page())
        self.assertIn("Overall: 3/3 done; 0 needed", self.page())
        self.assertIn("Nothing to click", self.page())

    def test_offline_mixed_cache_complete_hit_skips_all_unrelated_metadata(self):
        nexus = self.row("Cached Nexus", 42, 43, "nexus-cache.zip")
        wanted = self.archive(self.store / nexus["archive"])
        self.index([nexus])
        direct = self.archive(self.store / "direct-extra.zip", b"direct")
        unknown = self.archive(self.store / "unknown-extra.zip", b"unrelated")
        rows = modops.cache_index(self.store)
        rows[direct.name] = {"name": "Direct Extra", "kind": "direct",
                             "size": direct.stat().st_size,
                             "sha256": modops.sha256(direct)}
        modops._write_cache_index(self.store, rows)
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("offline mixed-cache hit needs no API")):
            result = modops.resolve_nexus(self.ctx, [nexus], wait_seconds=0)
        self.assertEqual(wanted, result["Cached Nexus"])
        self.assertTrue(direct.is_file())
        self.assertTrue(unknown.is_file())
        self.assertEqual([], self.click_items())
        self.assertIn("Overall: 1/1 done; 0 needed", self.page())

    def test_partial_cache_hit_skips_known_direct_source_during_nexus_lookup(self):
        present = self.row("Cached Nexus", 52, 53, "nexus-cache.zip")
        missing = self.row("Missing Nexus", 54, 55, "not-cached.zip")
        self.archive(self.store / present["archive"])
        self.index([present])
        direct = self.archive(self.store / "direct-extra.zip", b"direct")
        rows = modops.cache_index(self.store)
        rows[direct.name] = {"name": "Direct Extra", "kind": "direct",
                             "size": direct.stat().st_size,
                             "sha256": modops.sha256(direct), "md5": modops.md5(direct)}
        modops._write_cache_index(self.store, rows)
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("direct cache is not Nexus metadata")):
            with self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked"):
                modops.resolve_nexus(self.ctx, [present, missing], wait_seconds=0)
        self.assertEqual(1, len(self.click_items()))
        self.assertNotIn("mods/52?tab=files", self.page())
        self.assertIn("mods/54?tab=files", self.page())
        self.assertTrue(direct.is_file())

    def test_excluded_indexed_cache_source_cannot_satisfy_nexus(self):
        row = self.row("Excluded", 91, 92, "excluded.zip")
        archive = self.archive(self.store / row["archive"])
        self.index([row])
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("excluded path is ignored")):
            with self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked"):
                modops.resolve_nexus(self.ctx, [row], wait_seconds=0, excluded=[archive])
        self.assertEqual(1, len(self.click_items()))
        self.assertTrue(archive.is_file())

    def test_full_cache_hit_by_metadata_also_gives_zero_click_entries(self):
        rows = [self.row("Owner Cached", 300, 400, "owner.zip")]
        path = self.archive(self.store / "owner.zip")
        digest = modops.md5(path)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {
                d: ([{"modId": 300, "fileId": 400}] if d == digest else []) for d in ds}):
            found = modops.resolve_nexus(self.ctx, rows, wait_seconds=0)
        self.assertEqual(path, found["Owner Cached"])
        self.assertEqual([], self.click_items())

    def test_missing_subset_is_listed_once_on_one_grouped_page(self):
        present = [self.row(f"Present {i}", 10 + i, 20 + i, f"present-{i}.zip") for i in range(30)]
        missing = [self.row(f"Missing {i}", 50 + i, 60 + i, f"missing-{i}.zip") for i in range(27)]
        alias = self.row("Missing alias", 50, 60, "missing-0.zip")
        matches = {}
        for i, row in enumerate(present):
            path = self.archive(self.ctx.downloads / row["archive"], bytes([i]) * 4)
            matches[modops.md5(path)] = [{"modId": row["modid"], "fileId": row["fileid"]}]
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=lambda ds: {d: matches.get(d, []) for d in ds}):
            with self.assertRaisesRegex(modops.ModopsError, "waiting for 27 manually clicked"):
                modops.resolve_nexus(self.ctx, present + missing + [alias], wait_seconds=0)
        text = self.page()
        self.assertEqual(27, len(self.click_items()))
        for row in missing:
            link = f"mods/{row['modid']}?tab=files&amp;file_id={row['fileid']}"
            self.assertEqual(1, text.count(link), link)
        for row in present:
            self.assertNotIn(f"mods/{row['modid']}?tab=files", text)
        self.assertIn("Overall: 30/57 done; 27 needed", text)
        self.assertIn("<h2>", text)
        self.assertEqual(1, text.count("<h1>"))

    def test_stale_partials_are_quarantined_fresh_and_browser_ones_left(self):
        old = time.time() - modops.PARTIAL_STALE_SECONDS - 60
        stale = self.ctx.downloads / "Mod-1-2.7z.crdownload"
        stale_cache = self.store / "Other.zip.part"
        fresh = self.ctx.downloads / "Active.zip.part"
        browser = self.base / "BrowserDownloads"
        browser.mkdir()
        foreign = browser / "Unconfirmed 1.crdownload"
        for path in (stale, stale_cache, fresh, foreign):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"partial")
        for path in (stale, stale_cache, foreign):
            os.utime(path, (old, old))
        row = self.row("Wanted", 1, 2, "Mod-1-2.7z")
        with mock.patch.object(modops, "nexus_hash_batch", return_value={}), \
             self.assertRaises(modops.ModopsError):
            modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertFalse(stale.exists())
        self.assertTrue((self.ctx.downloads / ".dbw-quarantine" / stale.name).is_file())
        self.assertTrue((self.store / ".dbw-quarantine" / stale_cache.name).is_file())
        log = modops.load_json(self.ctx.downloads / ".dbw-quarantine" / "quarantine.json")
        self.assertEqual("stale partial download", log[0]["reason"])
        self.assertTrue(fresh.is_file())
        self.assertTrue(foreign.is_file())

    def test_hash_mismatches_are_quarantined_owner_cache_files_untouched(self):
        row = self.row("Corrupt", 7, 8, "corrupt.zip")
        corrupt = self.archive(self.ctx.downloads / "corrupt.zip", b"truncated")
        other = self.archive(self.ctx.downloads / "unrelated.zip", b"other")
        owner = self.archive(self.store / "owner-file.zip", b"owner")
        kept = self.row("Kept", 9, 10, "kept.zip")
        kept_path = self.archive(self.store / "kept.zip", b"good")
        self.index([kept])
        kept_path.write_bytes(kept_path.read_bytes() + b"bitrot")
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=lambda ds: {d: [] for d in ds}), \
             self.assertRaises(modops.ModopsError):
            modops.resolve_nexus(self.ctx, [row, kept], wait_seconds=0)
        self.assertFalse(corrupt.exists())
        self.assertTrue((self.ctx.downloads / ".dbw-quarantine" / "corrupt.zip").is_file())
        self.assertTrue(other.is_file(), "files without a catalogue name stay")
        self.assertTrue(owner.is_file(), "owner cache files are never moved")
        self.assertFalse(kept_path.exists())
        self.assertTrue((self.store / ".dbw-quarantine" / "kept.zip").is_file())
        self.assertNotIn("kept.zip", modops.cache_index(self.store))
        self.assertEqual(2, len(self.click_items()))

    def test_direct_download_mismatch_is_quarantined_then_fetched(self):
        good = self.archive(self.base / "good.zip", b"good")
        payload = good.read_bytes()
        row = self.entry("Direct", kind="direct", archive="direct.zip",
                         url="https://example.test/direct.zip", sha256=modops.sha256(good))
        bad = self.archive(self.ctx.downloads / "direct.zip", b"bad")

        class Response:
            def __init__(self):
                self.data = [payload, b""]
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def read(self, _size):
                return self.data.pop(0)
        with mock.patch.object(modops.urllib.request, "urlopen", return_value=Response()):
            found = modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertEqual(bad, found["Direct"])
        self.assertEqual(payload, bad.read_bytes())
        moved = self.ctx.downloads / ".dbw-quarantine" / "direct.zip"
        self.assertNotEqual(payload, moved.read_bytes())

    def test_installed_archive_is_kept_and_reinstall_needs_no_click(self):
        row = self.row("Kept Mod", 77, 88, "kept-mod.zip")
        path = self.archive(self.ctx.downloads / "kept-mod.zip")
        digest = modops.md5(path)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {
                d: ([{"modId": 77, "fileId": 88}] if d == digest else []) for d in ds}):
            found = modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertTrue(modops.install_one(self.ctx, row, found["Kept Mod"]))
        cached = self.store / "kept-mod.zip"
        self.assertEqual(path.read_bytes(), cached.read_bytes())
        entry = modops.cache_index(self.store)["kept-mod.zip"]
        self.assertEqual((digest, 77, 88), (entry["md5"], entry["modid"], entry["fileid"]))
        # Windows reinstall: MO2 downloads and its metadata cache are gone.
        for item in self.ctx.downloads.iterdir():
            item.unlink()
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("offline from cache index")):
            again = modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertEqual(cached, again["Kept Mod"])
        self.assertEqual([], self.click_items())

    def test_owner_populated_cache_is_indexed_after_install_for_offline_reinstall(self):
        row = self.row("Owner Provided", 122, 133, "owner-supplied.zip")
        archive = self.archive(self.store / row["archive"], b"owner bytes")
        original = archive.read_bytes()
        original_mtime = archive.stat().st_mtime_ns
        digest = modops.md5(archive)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {
                d: ([{"modId": 122, "fileId": 133}] if d == digest else []) for d in ds}):
            found = modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertEqual(archive, found["Owner Provided"])
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        indexed = modops.cache_index(self.store)[archive.name]
        self.assertEqual((digest, 122, 133),
                         (indexed["md5"], indexed["modid"], indexed["fileid"]))
        self.assertEqual(modops.sha256(archive), indexed["sha256"])
        self.assertEqual(original, archive.read_bytes(), "owner archive bytes must stay untouched")
        self.assertEqual(original_mtime, archive.stat().st_mtime_ns)
        self.assertEqual([archive], list(self.store.glob("*.zip")),
                         "cache-origin install must not create a renamed copy")
        for item in self.ctx.downloads.iterdir():
            item.unlink()
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("offline reinstall needs no API")):
            again = modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertEqual(archive, again["Owner Provided"])
        self.assertEqual([], self.click_items())

    def test_cache_source_wrong_sha_is_never_reindexed_or_replaced(self):
        row = self.row("Owner", 12, 13, "manual.zip")
        archive = self.archive(self.store / row["archive"])
        before = archive.read_bytes()
        self.assertIsNone(modops.retain_in_cache(self.ctx, row, archive, "0" * 64))
        self.assertEqual(before, archive.read_bytes())
        self.assertEqual({}, modops.cache_index(self.store))
        self.assertEqual([archive], list(self.store.glob("*.zip")))

    def test_keep_respects_free_space_and_never_fails_install(self):
        row = self.entry("Big", kind="direct", archive="big.zip",
                         url="https://example.test/big.zip")
        path = self.archive(self.ctx.downloads / "big.zip")
        row["sha256"] = modops.sha256(path)
        usage = mock.Mock(free=1)
        with mock.patch.object(modops.os, "link", side_effect=OSError("cross-volume")), \
             mock.patch.object(modops.shutil, "disk_usage", return_value=usage):
            self.assertTrue(modops.install_one(self.ctx, row, path))
        self.assertFalse((self.store / "big.zip").exists())
        self.assertTrue((self.mo2 / "mods" / "Big" / "big.esp").is_file())
        with mock.patch.object(modops.os, "link", side_effect=OSError("cross-volume")):
            self.assertEqual(self.store / "big.zip",
                             modops.retain_in_cache(self.ctx, row, path, row["sha256"]))
        self.assertEqual(path.read_bytes(), (self.store / "big.zip").read_bytes())
        self.assertFalse((self.store / "big.zip.dbw-tmp").exists())

    def test_acquire_only_never_quarantines_or_keeps(self):
        self.ctx.acquire_only = True
        row = self.row("Inspect", 5, 6, "inspect.zip")
        bad = self.archive(self.ctx.downloads / "inspect.zip", b"bad")
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=lambda ds: {d: [] for d in ds}):
            modops.resolve_nexus(self.ctx, [row], wait_seconds=0, inventory_only=True)
        self.assertTrue(bad.is_file())
        self.assertIsNone(modops.retain_in_cache(self.ctx, row, bad, "0" * 64))


class DefaultCacheSmoke(FakeMO2, unittest.TestCase):
    def test_off_disables_and_unset_uses_safe_default(self):
        self.assertIsNone(modops.Context(self.args).download_cache)
        store = self.base / "E-Cache"
        with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": ""}), \
             mock.patch.object(modops, "default_download_cache", return_value=store):
            self.assertEqual(store, modops.Context(self.args).download_cache)
        with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": ""}), \
             mock.patch.object(modops, "default_download_cache", return_value=self.mo2):
            self.assertIsNone(modops.Context(self.args).download_cache,
                              "an overlapping default is dropped, not fatal")

    def test_default_is_never_the_system_drive(self):
        with mock.patch.object(modops.os, "name", "nt"), \
             mock.patch.dict(os.environ, {"SystemDrive": "E:"}):
            self.assertIsNone(modops.default_download_cache(Path("E:/Games/MO2")))

    def test_default_follows_the_mo2_drive(self):
        drive = Path(os.path.abspath(self.mo2)).drive
        with mock.patch.object(modops.os, "name", "nt"), \
             mock.patch.dict(os.environ, {"SystemDrive": "Q:" if drive.upper() != "Q:" else "R:"}):
            self.assertEqual(Path(drive + "\\") / "DBW-Cache", modops.default_download_cache(self.mo2))


class NoNexusDownloadAutomation(unittest.TestCase):
    def test_tools_never_request_nexus_download_links(self):
        for path in sorted((ROOT / "tools").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                self.assertNotIn("download_link", text)
                self.assertNotRegex(text, r"nxm://")
                self.assertNotRegex(text, r"files/\d+/download")


if __name__ == "__main__":
    unittest.main()
