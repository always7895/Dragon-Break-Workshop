"""Offline archive cache (immutable payloads, updateable verified index) and regressions."""
import hashlib
import os
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

from fixture import FakeMO2, modops


class ReadonlyCacheSmoke(FakeMO2, unittest.TestCase):
    def cache(self):
        folder = self.base / "shared-cache"
        folder.mkdir(exist_ok=True)
        self.ctx.download_cache = folder
        modops.check_download_cache_paths(self.ctx)
        return folder

    def archive(self, path, data=b"TES4"):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("Data/Shared.esp", data)
        return path

    def snapshot(self, folder, *, include_index=True):
        return {p.relative_to(folder).as_posix(): p.read_bytes()
                for p in folder.rglob("*") if p.is_file()
                and (include_index or p.name != modops.CACHE_INDEX)}

    def test_unset_setting_retains_existing_downloads_behavior(self):
        self.assertIsNone(self.ctx.download_cache)
        row = self.entry("Default", kind="direct", archive="default.zip",
                         url="https://example.test/default.zip")
        path = self.archive(self.ctx.downloads / "default.zip")
        row["sha256"] = modops.sha256(path)
        with mock.patch.object(modops.urllib.request, "urlopen",
                               side_effect=AssertionError("no network")):
            files = modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertEqual(path, files["Default"])

    def test_cache_setting_environment_and_cli_precedence(self):
        cache = self.base / "configured-cache"
        override = self.base / "env-cache"
        from_cli = self.base / "cli-cache"
        settings = self.base / "read-only-settings.json"
        modops.write_json(settings, {"download_cache_dir": str(cache)})
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings),
                                          "MODOPS_DOWNLOAD_CACHE": ""}):
            self.assertEqual(cache, modops.Context(self.args).download_cache)
            with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": str(override)}):
                self.assertEqual(override, modops.Context(self.args).download_cache)
                self.args.download_cache = str(from_cli)
                self.assertEqual(from_cli, modops.Context(self.args).download_cache)
                del self.args.download_cache
        with mock.patch.object(modops, "run_plan", return_value=0) as run_plan:
            self.assertEqual(0, modops.main(["plan", "--download-cache", str(from_cli)]))
        self.assertEqual(str(from_cli), run_plan.call_args.args[0].download_cache)

    def test_overlapping_cache_and_writable_paths_refused(self):
        for unsafe in (self.ctx.downloads, self.ctx.downloads / "child",
                       self.ctx.downloads.parent, self.mo2, self.base):
            with self.subTest(unsafe=unsafe), mock.patch.dict(
                    os.environ, {"MODOPS_DOWNLOAD_CACHE": str(unsafe),
                                 "MODOPS_LOCAL_SETTINGS": str(self.base / "absent.json")}):
                with self.assertRaisesRegex(modops.ModopsError,
                                            "download_cache_dir overlaps writable"):
                    modops.Context(self.args)

    def test_rechecks_refuse_unsafe_context_before_acquire_resolve_prune(self):
        archive = self.archive(self.ctx.downloads / "protected.zip")
        original = archive.read_bytes()
        self.ctx.download_cache = self.ctx.downloads
        row = self.entry("Protected", kind="nexus", modid=5, fileid=6)
        for action in (lambda: modops.acquire(self.ctx, [row], wait_seconds=0),
                       lambda: modops.resolve_nexus(self.ctx, [row], wait_seconds=0),
                       lambda: modops.prune(self.ctx, [], archives=True)):
            with self.assertRaisesRegex(modops.ModopsError, "overlaps writable"):
                action()
            self.assertEqual(original, archive.read_bytes())

    def test_direct_cache_hit_installs_without_copy_and_survives_prune(self):
        cache = self.cache()
        path = self.archive(cache / "direct.zip")
        (cache / "direct.zip.meta").write_bytes(b"keep")
        before = self.snapshot(cache)
        row = self.entry("Direct Cache", kind="direct", archive="direct.zip",
                         url="https://example.test/direct.zip", sha256=modops.sha256(path))
        with mock.patch.object(modops, "download_verified",
                               side_effect=AssertionError("cache hit must not download")):
            found = modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertEqual(path, found[row["name"]])
        self.assertTrue(modops.install_one(self.ctx, row, found[row["name"]]))
        self.assertFalse((self.ctx.downloads / path.name).exists())
        self.assertTrue((self.mo2 / "mods" / row["name"] / "Shared.esp").is_file())
        self.ctx.profile_dir.mkdir(parents=True)
        modops.prune(self.ctx, [row], archives=True)
        self.assertEqual(before, self.snapshot(cache, include_index=False))
        indexed = modops.cache_index(cache)[path.name]
        self.assertEqual((row["name"], "direct", row["sha256"]),
                         (indexed["name"], indexed["kind"], indexed["sha256"]))
        self.assertFalse((cache / ".modops-nexus-cache.json").exists())

    def test_invalid_or_missing_direct_cache_uses_writable_downloads(self):
        cache = self.cache()
        valid = self.archive(self.ctx.downloads / "local.zip", b"valid")
        bad = self.archive(cache / "local.zip", b"wrong")
        bad_bytes = bad.read_bytes()
        row = self.entry("Direct fallback", kind="https", archive="local.zip",
                         url="https://example.test/local.zip", sha256=modops.sha256(valid))
        with mock.patch.object(modops.urllib.request, "urlopen",
                               side_effect=AssertionError("no network")):
            self.assertEqual(valid, modops.acquire(self.ctx, [row])["Direct fallback"])
            bad.unlink()
            self.assertEqual(valid, modops.acquire(self.ctx, [row])["Direct fallback"])
        self.assertFalse(bad.exists())
        self.assertEqual(b"valid",
                         zipfile.ZipFile(valid).read("Data/Shared.esp"))
        self.assertNotEqual(bad_bytes, valid.read_bytes())

    def test_github_pinned_cache_hit_avoids_metadata_request(self):
        cache = self.cache()
        path = self.archive(cache / "release.zip")
        row = self.entry("Github Cache", kind="github", repo="owner/repo", tag="v1.0",
                         archive="release.zip", sha256=modops.sha256(path))
        with mock.patch.object(modops, "github_asset",
                               side_effect=AssertionError("offline cache hit")), \
             mock.patch.object(modops, "download_verified",
                               side_effect=AssertionError("no download")):
            self.assertEqual(path, modops.acquire(self.ctx, [row])["Github Cache"])
        self.assertEqual(path.read_bytes(), (cache / "release.zip").read_bytes())

    def test_nexus_cache_resolves_installs_and_prunes_without_mutating_source(self):
        cache = self.cache()
        path = self.archive(cache / "manual.zip")
        (cache / "manual.zip.meta").write_bytes(b"owner metadata")
        before = self.snapshot(cache)
        row = self.entry("Manual Cache", kind="nexus", modid=101, fileid=202,
                         archive=path.name)
        digest = modops.md5(path)
        installed = []
        def arrived(entry, archive):
            installed.append(archive)
            self.assertTrue(modops.install_one(self.ctx, entry, archive))
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=lambda values: {
                                   d: ([{"modId": 101, "fileId": 202}] if d == digest else [])
                                   for d in values}), \
             mock.patch.object(modops.shutil, "move",
                               side_effect=AssertionError("cache must not be moved")):
            found = modops.acquire(self.ctx, [row], wait_seconds=0, on_ready=arrived)
        self.assertEqual(path, found[row["name"]])
        self.assertEqual([path], installed)
        self.assertEqual(digest, self.ctx.verified_nexus_md5[row["name"]])
        self.assertEqual(before, self.snapshot(cache, include_index=False))
        indexed = modops.cache_index(cache)[path.name]
        self.assertEqual((digest, 101, 202),
                         (indexed["md5"], indexed["modid"], indexed["fileid"]))
        self.assertEqual(modops.sha256(path), indexed["sha256"])
        self.assertTrue((self.ctx.downloads / ".modops-nexus-cache.json").is_file())
        self.assertTrue((self.ctx.downloads / "modops-nexus-click.html").is_file())
        self.assertFalse((cache / "modops-nexus-click.html").exists())
        self.assertFalse((self.ctx.downloads / path.name).exists())
        self.ctx.profile_dir.mkdir(parents=True)
        modops.prune(self.ctx, [row], archives=True)
        self.assertEqual(before, self.snapshot(cache, include_index=False))
        self.assertEqual(indexed, modops.cache_index(cache)[path.name])

    def test_nexus_bad_cache_archive_falls_back_to_writable_downloads(self):
        cache = self.cache()
        bad = self.archive(cache / "manual.zip", b"unmatched")
        good = self.archive(self.ctx.downloads / "manual.zip", b"matching")
        before = self.snapshot(cache)
        row = self.entry("Nexus fallback", kind="nexus", modid=201, fileid=301,
                         archive=good.name)
        digest = modops.md5(good)
        with mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=lambda values: {
                                   d: ([{"modId": 201, "fileId": 301}] if d == digest else [])
                                   for d in values}):
            found = modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertEqual(good, found[row["name"]])
        self.assertEqual(before, self.snapshot(cache))
        self.assertEqual(b"unmatched", zipfile.ZipFile(bad).read("Data/Shared.esp"))

    def test_nested_browser_download_inside_cache_is_never_moved(self):
        cache = self.cache()
        browser = cache / "browser"
        browser.mkdir()
        path = self.archive(browser / "manual.zip")
        before = self.snapshot(cache)
        row = self.entry("Nested Browser", kind="nexus", modid=401, fileid=402,
                         archive=path.name)
        digest = modops.md5(path)
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": str(browser)}), \
             mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=lambda ds: {
                                   d: ([{"modId": 401, "fileId": 402}] if d == digest else [])
                                   for d in ds}), \
             mock.patch.object(modops.shutil, "move",
                               side_effect=AssertionError("nested cache must not be moved")):
            found = modops.resolve_nexus(self.ctx, [row], wait_seconds=0)
        self.assertEqual(path, found[row["name"]])
        self.assertEqual(before, self.snapshot(cache))


class ProfileIsolationSmoke(FakeMO2, unittest.TestCase):
    def test_new_profile_initializes_local_settings_and_saves(self):
        settings = self.ctx.profile_dir / "settings.ini"
        self.assertFalse(self.ctx.profile_dir.exists())
        modops.write_profile(self.ctx, [])
        self.assertEqual(b"[General]\nLocalSettings=true\nLocalSaves=true\n",
                         settings.read_bytes())
        before = settings.read_bytes()
        modops.write_profile(self.ctx, [])
        self.assertEqual(before, settings.read_bytes())

    def test_existing_profile_is_never_modified(self):
        self.ctx.profile_dir.mkdir(parents=True)
        settings = self.ctx.profile_dir / "settings.ini"
        prior = b"[General]\r\nLocalSettings=false\r\nLocalSaves=false\r\n"
        settings.write_bytes(prior)
        modops.write_profile(self.ctx, [])
        self.assertEqual(prior, settings.read_bytes())

    def test_existing_profile_without_settings_is_initialized_once(self):
        self.ctx.profile_dir.mkdir(parents=True)
        settings = self.ctx.profile_dir / "settings.ini"
        modops.write_profile(self.ctx, [])
        expected = b"[General]\nLocalSettings=true\nLocalSaves=true\n"
        self.assertEqual(expected, settings.read_bytes())
        modops.write_profile(self.ctx, [])
        self.assertEqual(expected, settings.read_bytes())

    def test_go_marker_precedes_requirements_audit_and_profile_settings(self):
        import contextlib
        import modops_requirements
        import modops_stability
        import modops_worldqa

        class StopAfterProfile(Exception):
            pass

        self.catalog([])
        self.assertFalse(self.ctx.profile_dir.exists())
        events = []
        real_audit = modops_requirements.audit
        real_profile = modops.write_profile

        def audit_in_real_order(ctx, **kwargs):
            self.assertTrue(ctx.profile_dir.is_dir())
            self.assertEqual({"schema": "modops.minimal-profile.v1",
                              "profile": ctx.profile},
                             modops.load_json(ctx.profile_dir /
                                             ".modops-minimal-profile.json"))
            self.assertEqual([".modops-minimal-profile.json"],
                             [p.name for p in ctx.profile_dir.iterdir()])
            selected, report = real_audit(ctx, **kwargs)
            self.assertTrue((ctx.profile_dir / "modops-requirements.json").is_file())
            self.assertFalse((ctx.profile_dir / "settings.ini").exists())
            events.append("requirements")
            return selected, report

        def profile_in_real_order(ctx, entries):
            self.assertEqual(["requirements"], events)
            self.assertTrue((ctx.profile_dir / "modops-requirements.json").is_file())
            self.assertFalse((ctx.profile_dir / "settings.ini").exists())
            real_profile(ctx, entries)
            self.assertEqual(b"[General]\nLocalSettings=true\nLocalSaves=true\n",
                             (ctx.profile_dir / "settings.ini").read_bytes())
            events.append("profile")
            raise StopAfterProfile

        patches = [
            mock.patch.object(modops_requirements, "audit", side_effect=audit_in_real_order),
            mock.patch.object(modops, "write_profile", side_effect=profile_in_real_order),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "fake-7za.exe"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "snapshot", return_value=self.base / "fake-snapshot"),
            mock.patch.object(modops, "restore_go_failure"),
            mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(modops_stability, "hardware_report", return_value={}),
            mock.patch.object(modops_stability, "disk_preflight",
                              return_value={"warnings": []}),
            mock.patch.object(modops_worldqa, "skylink_profile_warning",
                              return_value=[]),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with self.assertRaises(StopAfterProfile):
                modops.run_go(self.args)
        self.assertEqual(["requirements", "profile"], events)
        self.assertEqual(b"[General]\nLocalSettings=true\nLocalSaves=true\n",
                         (self.ctx.profile_dir / "settings.ini").read_bytes())


class FomodDestinationSmoke(FakeMO2, unittest.TestCase):
    def test_missing_file_destination_preserves_source_path_but_empty_is_root(self):
        root = self.base / "source"
        target = self.base / "installed"
        for rel, data in (("nested/keep.txt", b"keep"),
                          ("other/flatten.txt", b"flat"),
                          ("third/dir.txt", b"directory")):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        target.mkdir()
        files = ET.fromstring(
            '<files><file source="nested/keep.txt"/>'
            '<file source="other/flatten.txt" destination=""/>'
            '<file source="third/dir.txt" destination="dest/"/></files>')
        modops.install_sources(files, root, target)
        self.assertEqual(b"keep", (target / "nested/keep.txt").read_bytes())
        self.assertEqual(b"flat", (target / "flatten.txt").read_bytes())
        self.assertEqual(b"directory", (target / "dest/dir.txt").read_bytes())
        self.assertFalse((target / "keep.txt").exists())
        self.assertFalse((target / "other").exists())


if __name__ == "__main__":
    unittest.main()
