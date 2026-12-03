"""Offline archive cache (immutable payloads, updateable verified index) and regressions."""
import contextlib, os, shutil, unittest, zipfile
from unittest import mock
from xml.etree import ElementTree as ET
from fixture import FakeMO2, modops
import modops_requirements, modops_stability, modops_worldqa

class ReadonlyCacheSmoke(FakeMO2, unittest.TestCase):
    def cache(self):
        folder = self.base / "shared-cache"
        folder.mkdir(exist_ok=True)
        self.ctx.download_cache = folder
        modops.check_download_cache_paths(self.ctx)
        return folder

    def archive(self, path, data=b"TES4"):
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("Data/Shared.esp", data)
        return path

    snapshot = lambda self, folder, *, include_index=True: {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file() and (include_index or p.name != modops.CACHE_INDEX)}

    def test_precedence_overlap_refusals_and_direct_github_cache_hits(self):
        self.assertIsNone(self.ctx.download_cache)
        row, path = self.entry("Default", kind="direct", archive="default.zip", url="https://example.test/default.zip"), self.archive(self.ctx.downloads / "default.zip")
        row["sha256"] = modops.sha256(path)
        with mock.patch.object(modops.urllib.request, "urlopen", side_effect=AssertionError("no network")):
            self.assertEqual(path, modops.acquire(self.ctx, [row], wait_seconds=0)["Default"])
        cfg_c, env_c, cli_c, settings = self.base / "configured-cache", self.base / "env-cache", self.base / "cli-cache", self.base / "read-only-settings.json"
        modops.write_json(settings, {"download_cache_dir": str(cfg_c)})
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings), "MODOPS_DOWNLOAD_CACHE": ""}):
            self.assertEqual(cfg_c, modops.Context(self.args).download_cache)
            with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": str(env_c)}):
                self.assertEqual(env_c, modops.Context(self.args).download_cache)
                self.args.download_cache = str(cli_c)
                self.assertEqual(cli_c, modops.Context(self.args).download_cache)
                del self.args.download_cache
        with mock.patch.object(modops, "run_plan", return_value=0) as rp:
            self.assertEqual(0, modops.main(["plan", "--download-cache", str(cli_c)]))
        self.assertEqual(str(cli_c), rp.call_args.args[0].download_cache)
        for unsafe in (self.ctx.downloads, self.ctx.downloads / "child", self.ctx.downloads.parent, self.mo2, self.base):
            with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": str(unsafe), "MODOPS_LOCAL_SETTINGS": str(self.base / "absent.json")}), self.assertRaisesRegex(modops.ModopsError, "download_cache_dir overlaps writable"):
                modops.Context(self.args)
        prot = self.archive(self.ctx.downloads / "protected.zip")
        orig, self.ctx.download_cache, r_prot = prot.read_bytes(), self.ctx.downloads, self.entry("Protected", kind="nexus", modid=5, fileid=6)
        for act in (lambda: modops.acquire(self.ctx, [r_prot], wait_seconds=0), lambda: modops.resolve_nexus(self.ctx, [r_prot], wait_seconds=0), lambda: modops.prune(self.ctx, [], archives=True)):
            with self.assertRaisesRegex(modops.ModopsError, "overlaps writable"):
                act()
            self.assertEqual(orig, prot.read_bytes())
        cache = self.cache()
        dpath = self.archive(cache / "direct.zip")
        (cache / "direct.zip.meta").write_bytes(b"keep")
        before = self.snapshot(cache)
        drow = self.entry("Direct Cache", kind="direct", archive="direct.zip", url="https://example.test/direct.zip", sha256=modops.sha256(dpath))
        with mock.patch.object(modops, "download_verified", side_effect=AssertionError("no download")):
            found = modops.acquire(self.ctx, [drow], wait_seconds=0)
        self.assertTrue(found[drow["name"]] == dpath and modops.install_one(self.ctx, drow, found[drow["name"]]) and not (self.ctx.downloads / dpath.name).exists() and (self.mo2 / "mods" / drow["name"] / "Shared.esp").is_file())
        self.ctx.profile_dir.mkdir(parents=True)
        modops.prune(self.ctx, [drow], archives=True)
        idx = modops.cache_index(cache)[dpath.name]
        self.assertEqual((before, drow["name"], "direct", drow["sha256"], False), (self.snapshot(cache, include_index=False), idx["name"], idx["kind"], idx["sha256"], (cache / ".modops-nexus-cache.json").exists()))
        valid, bad = self.archive(self.ctx.downloads / "local.zip", b"valid"), self.archive(cache / "local.zip", b"wrong")
        bad_b, frow = bad.read_bytes(), self.entry("Direct fallback", kind="https", archive="local.zip", url="https://example.test/local.zip", sha256=modops.sha256(valid))
        with mock.patch.object(modops.urllib.request, "urlopen", side_effect=AssertionError("no network")):
            self.assertEqual(valid, modops.acquire(self.ctx, [frow])["Direct fallback"])
            bad.unlink()
            self.assertEqual(valid, modops.acquire(self.ctx, [frow])["Direct fallback"])
        self.assertTrue(not bad.exists() and zipfile.ZipFile(valid).read("Data/Shared.esp") == b"valid" and bad_b != valid.read_bytes())
        gh_p = self.archive(cache / "release.zip")
        gh_r = self.entry("Github Cache", kind="github", repo="owner/repo", tag="v1.0", archive="release.zip", sha256=modops.sha256(gh_p))
        with mock.patch.object(modops, "github_asset", side_effect=AssertionError("offline")), mock.patch.object(modops, "download_verified", side_effect=AssertionError("no download")):
            self.assertEqual(gh_p, modops.acquire(self.ctx, [gh_r])["Github Cache"])
        self.assertEqual(gh_p.read_bytes(), (cache / "release.zip").read_bytes())

    def test_nexus_cache_resolution_fallbacks_and_nested_browser_downloads(self):
        cache = self.cache()
        path = self.archive(cache / "manual.zip")
        (cache / "manual.zip.meta").write_bytes(b"owner metadata")
        before, row = self.snapshot(cache), self.entry("Manual Cache", kind="nexus", modid=101, fileid=202, archive=path.name)
        digest, installed = modops.md5(path), []
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda vs: {d: ([{"modId": 101, "fileId": 202}] if d == digest else []) for d in vs}), \
             mock.patch.object(modops.shutil, "move", side_effect=AssertionError("cache must not be moved")):
            found = modops.acquire(self.ctx, [row], wait_seconds=0, on_ready=lambda e, a: installed.append(a) or self.assertTrue(modops.install_one(self.ctx, e, a)))
        idx = modops.cache_index(cache)[path.name]
        self.assertEqual((path, [path], digest, before, (digest, 101, 202, modops.sha256(path))),
                         (found[row["name"]], installed, self.ctx.verified_nexus_md5[row["name"]], self.snapshot(cache, include_index=False), (idx["md5"], idx["modid"], idx["fileid"], idx["sha256"])))
        self.assertTrue((self.ctx.downloads / ".modops-nexus-cache.json").is_file() and (self.ctx.downloads / "modops-nexus-click.html").is_file()
                        and not (cache / "modops-nexus-click.html").exists() and not (self.ctx.downloads / path.name).exists())
        self.ctx.profile_dir.mkdir(parents=True)
        modops.prune(self.ctx, [row], archives=True)
        self.assertEqual((before, idx), (self.snapshot(cache, include_index=False), modops.cache_index(cache)[path.name]))
        bad, good = self.archive(cache / "m2.zip", b"unmatched"), self.archive(self.ctx.downloads / "m2.zip", b"matching")
        b2, r2, d2 = self.snapshot(cache), self.entry("Nexus fallback", kind="nexus", modid=201, fileid=301, archive=good.name), modops.md5(good)
        with mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda vs: {d: ([{"modId": 201, "fileId": 301}] if d == d2 else []) for d in vs}):
            f2 = modops.resolve_nexus(self.ctx, [r2], wait_seconds=0)
        self.assertEqual((good, b2, b"unmatched"), (f2[r2["name"]], self.snapshot(cache), zipfile.ZipFile(bad).read("Data/Shared.esp")))

    def test_nested_browser_downloads_in_cache(self):
        cache = self.cache()
        browser = cache / "browser"
        browser.mkdir()
        bp = self.archive(browser / "m3.zip")
        b3, r3, d3 = self.snapshot(cache), self.entry("Nested Browser", kind="nexus", modid=401, fileid=402, archive=bp.name), modops.md5(bp)
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": str(browser)}), \
             mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda vs: {d: ([{"modId": 401, "fileId": 402}] if d == d3 else []) for d in vs}), \
             mock.patch.object(modops.shutil, "move", side_effect=AssertionError("nested cache must not be moved")):
            f3 = modops.resolve_nexus(self.ctx, [r3], wait_seconds=0)
        self.assertEqual((bp, b3), (f3[r3["name"]], self.snapshot(cache)))

class ProfileIsolationAndFomodSmoke(FakeMO2, unittest.TestCase):
    def test_profile_settings_init_go_marker_ordering_and_fomod_dest(self):
        settings, exp, prior = self.ctx.profile_dir / "settings.ini", b"[General]\nLocalSettings=true\nLocalSaves=true\n", b"[General]\r\nLocalSettings=false\r\nLocalSaves=false\r\n"
        self.assertFalse(self.ctx.profile_dir.exists())
        for _ in range(2):
            modops.write_profile(self.ctx, [])
            self.assertEqual(exp, settings.read_bytes())
        settings.write_bytes(prior)
        modops.write_profile(self.ctx, [])
        self.assertEqual(prior, settings.read_bytes())
        settings.unlink()
        for _ in range(2):
            modops.write_profile(self.ctx, [])
            self.assertEqual(exp, settings.read_bytes())
        shutil.rmtree(self.ctx.profile_dir)
        self.catalog([])
        events, real_audit, real_prof = [], modops_requirements.audit, modops.write_profile
        class StopAfterProfile(Exception):
            pass
        def audit_ord(ctx, **kw):
            self.assertEqual(({"schema": "modops.minimal-profile.v1", "profile": ctx.profile}, [".modops-minimal-profile.json"]),
                             (modops.load_json(ctx.profile_dir / ".modops-minimal-profile.json"), [p.name for p in ctx.profile_dir.iterdir()]))
            sel, rep = real_audit(ctx, **kw)
            self.assertTrue((ctx.profile_dir / "modops-requirements.json").is_file() and not (ctx.profile_dir / "settings.ini").exists())
            events.append("requirements")
            return sel, rep
        def prof_ord(ctx, entries):
            self.assertTrue(events == ["requirements"] and (ctx.profile_dir / "modops-requirements.json").is_file() and not (ctx.profile_dir / "settings.ini").exists())
            real_prof(ctx, entries)
            self.assertEqual(exp, (ctx.profile_dir / "settings.ini").read_bytes())
            events.append("profile")
            raise StopAfterProfile
        with contextlib.ExitStack() as s:
            for p in (mock.patch.object(modops_requirements, "audit", side_effect=audit_ord), mock.patch.object(modops, "write_profile", side_effect=prof_ord),
                      mock.patch.object(modops, "ensure_7zip", return_value=self.base / "fake-7za.exe"), mock.patch.object(modops, "check_skse_sources", return_value=[]),
                      mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"), mock.patch.object(modops, "repair_mod_acls"),
                      mock.patch.object(modops, "snapshot", return_value=self.base / "fake-snapshot"), mock.patch.object(modops, "restore_go_failure"),
                      mock.patch.object(modops, "acquire", return_value={}), mock.patch.object(modops_stability, "hardware_report", return_value={}),
                      mock.patch.object(modops_stability, "disk_preflight", return_value={"warnings": []}), mock.patch.object(modops_worldqa, "skylink_profile_warning", return_value=[])):
                s.enter_context(p)
            with self.assertRaises(StopAfterProfile):
                modops.run_go(self.args)
        self.assertEqual((["requirements", "profile"], exp), (events, settings.read_bytes()))
        root, target = self.base / "source", self.base / "installed"
        for rel, data in (("nested/keep.txt", b"keep"), ("other/flatten.txt", b"flat"), ("third/dir.txt", b"directory")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        target.mkdir()
        modops.install_sources(ET.fromstring('<files><file source="nested/keep.txt"/><file source="other/flatten.txt" destination=""/><file source="third/dir.txt" destination="dest/"/></files>'), root, target)
        self.assertEqual((b"keep", b"flat", b"directory", False),
                         ((target / "nested/keep.txt").read_bytes(), (target / "flatten.txt").read_bytes(), (target / "dest/dir.txt").read_bytes(), (target / "keep.txt").exists() or (target / "other").exists()))

if __name__ == "__main__":
    unittest.main()
