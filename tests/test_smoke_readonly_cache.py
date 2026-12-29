import contextlib, os, shutil, unittest, zipfile
from unittest import mock
from xml.etree import ElementTree as ET
from fixture import FakeMO2, modops, po, put, rbytes, md, ae, at
import modops_requirements, modops_stability

class ReadonlyCacheSmoke(FakeMO2, unittest.TestCase):
    def cache(self):
        folder = self.base / "shared-cache"
        md(folder)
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
        row = self.entry("Default", kind="direct", archive="default.zip", url="https://example.test/default.zip")
        path = self.archive(self.ctx.downloads / "default.zip")
        row["sha256"] = modops.sha256(path)
        with po(modops.urllib.request, "urlopen", se=AssertionError("no network")):
            ae(path, modops.acquire(self.ctx, [row], wait_seconds=0)["Default"])
        cfg_c = self.base / "configured-cache"
        env_c = self.base / "env-cache"
        cli_c = self.base / "cli-cache"
        settings = self.base / "read-only-settings.json"
        modops.write_json(settings, {"download_cache_dir": str(cfg_c)})
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(settings), "MODOPS_DOWNLOAD_CACHE": ""}):
            ae(cfg_c, modops.Context(self.args).download_cache)
            with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": str(env_c)}):
                ae(env_c, modops.Context(self.args).download_cache)
                self.args.download_cache = str(cli_c)
                ae(cli_c, modops.Context(self.args).download_cache)
                del self.args.download_cache
        with po(modops, "run_plan", 0) as rp:
            ae(0, modops.main(["plan", "--download-cache", str(cli_c)]))
        ae(str(cli_c), rp.call_args.args[0].download_cache)
        for unsafe in (self.ctx.downloads, self.ctx.downloads / "child", self.ctx.downloads.parent, self.mo2, self.base):
            with mock.patch.dict(os.environ, {"MODOPS_DOWNLOAD_CACHE": str(unsafe), "MODOPS_LOCAL_SETTINGS": str(self.base / "absent.json")}), self.assertRaisesRegex(modops.ModopsError, "download_cache_dir overlaps writable"):
                modops.Context(self.args)
        prot = self.archive(self.ctx.downloads / "protected.zip")
        orig, self.ctx.download_cache, r_prot = rbytes(prot), self.ctx.downloads, self.entry("Protected", kind="nexus", modid=5, fileid=6)
        for act in (lambda: modops.acquire(self.ctx, [r_prot], wait_seconds=0), lambda: modops.resolve_nexus(self.ctx, [r_prot], wait_seconds=0), lambda: modops.prune(self.ctx, [], archives=True)):
            with self.assertRaisesRegex(modops.ModopsError, "overlaps writable"):
                act()
            ae(orig, rbytes(prot))
        cache = self.cache()
        dpath = self.archive(cache / "direct.zip")
        put(cache / "direct.zip.meta", b"keep")
        before = self.snapshot(cache)
        drow = self.entry("Direct Cache", kind="direct", archive="direct.zip", url="https://example.test/direct.zip", sha256=modops.sha256(dpath))
        with po(modops, "download_verified", se=AssertionError("no download")):
            found = modops.acquire(self.ctx, [drow], wait_seconds=0)
        at(found[drow["name"]] == dpath and modops.install_one(self.ctx, drow,
            found[drow["name"]]) and not (self.ctx.downloads / dpath.name).exists() and (self.mp(drow["name"]) / "Shared.esp").is_file())
        md(self.ctx.profile_dir)
        modops.prune(self.ctx, [drow], archives=True)
        ae((before, False), (self.snapshot(cache, include_index=False), (cache / ".modops-nexus-cache.json").exists()))  # seconds old: maybe still written
        valid = self.archive(self.ctx.downloads / "local.zip", b"valid")
        bad = self.archive(cache / "local.zip", b"wrong")
        bad_b = rbytes(bad)
        frow = self.entry("Direct fallback", kind="https", archive="local.zip", url="https://example.test/local.zip", sha256=modops.sha256(valid))
        with po(modops.urllib.request, "urlopen", se=AssertionError("no network")):
            ae(valid, modops.acquire(self.ctx, [frow])["Direct fallback"])
            bad.unlink()
            ae(valid, modops.acquire(self.ctx, [frow])["Direct fallback"])
        at(not bad.exists() and zipfile.ZipFile(valid).read("Data/Shared.esp") == b"valid" and bad_b != rbytes(valid))
        gh_p = self.archive(cache / "release.zip")
        gh_r = self.entry("Github Cache", kind="github", repo="owner/repo", tag="v1.0", archive="release.zip", sha256=modops.sha256(gh_p))
        with po(modops, "github_asset", se=AssertionError("offline")), po(modops, "download_verified", se=AssertionError("no download")):
            ae(gh_p, modops.acquire(self.ctx, [gh_r])["Github Cache"])
        ae(rbytes(gh_p), rbytes(cache / "release.zip"))

    def test_nexus_cache_resolution_fallbacks_and_nested_browser_downloads(self):
        cache = self.cache()
        path = self.archive(cache / "manual.zip")
        put(cache / "manual.zip.meta", b"owner metadata")
        row = self.entry("Manual Cache", kind="nexus", modid=101, fileid=202, archive=path.name)
        digest, installed = modops.md5(path), []
        with po(modops, "nexus_hash_batch", se=lambda vs: {d: ([{"modId": 101, "fileId": 202}] if d == digest else []) for d in vs}), \
             po(modops.shutil, "move", se=AssertionError("cache must not be moved")):
            found = modops.acquire(self.ctx, [row], wait_seconds=0, on_ready=lambda e, a: installed.append(a) or at(modops.install_one(self.ctx, e, a)))
        ae((path, [path], digest, False), (found[row["name"]], installed, self.ctx.verified_nexus_md5[row["name"]], path.exists()))
        at((self.ctx.downloads / ".modops-nexus-cache.json").is_file() and (self.ctx.downloads / "modops-nexus-click.html").is_file()
                        and not (cache / "modops-nexus-click.html").exists() and not (self.ctx.downloads / path.name).exists())
        bad = self.archive(cache / "m2.zip", b"unmatched")
        good = self.archive(self.ctx.downloads / "m2.zip", b"matching")
        b2, r2, d2 = self.snapshot(cache), self.entry("Nexus fallback", kind="nexus", modid=201, fileid=301, archive=good.name), modops.md5(good)
        with po(modops, "nexus_hash_batch", se=lambda vs: {d: ([{"modId": 201, "fileId": 301}] if d == d2 else []) for d in vs}):
            f2 = modops.resolve_nexus(self.ctx, [r2], wait_seconds=0)
        ae((good, b2, b"unmatched"), (f2[r2["name"]], self.snapshot(cache), zipfile.ZipFile(bad).read("Data/Shared.esp")))

    def test_nested_browser_downloads_in_cache(self):
        cache = self.cache()
        browser = cache / "browser"
        browser.mkdir()
        bp = self.archive(browser / "m3.zip")
        b3, r3, d3 = self.snapshot(cache), self.entry("Nested Browser", kind="nexus", modid=401, fileid=402, archive=bp.name), modops.md5(bp)
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": str(browser)}), \
             po(modops, "nexus_hash_batch", se=lambda vs: {d: ([{"modId": 401, "fileId": 402}] if d == d3 else []) for d in vs}), \
             po(modops.shutil, "move", se=AssertionError("nested cache must not be moved")):
            f3 = modops.resolve_nexus(self.ctx, [r3], wait_seconds=0)
        ae((bp, b3), (f3[r3["name"]], self.snapshot(cache)))

class ProfileIsolationAndFomodSmoke(FakeMO2, unittest.TestCase):
    def test_profile_settings_init_go_marker_ordering_and_fomod_dest(self):
        settings = self.pf("settings.ini")
        exp = b"[General]\nLocalSettings=true\nLocalSaves=true\n"
        prior = b"[General]\r\nLocalSettings=false\r\nLocalSaves=false\r\n"
        self.assertFalse(self.ctx.profile_dir.exists())
        for _ in range(2):
            modops.write_profile(self.ctx, [])
            ae(exp, rbytes(settings))
        put(settings, prior)
        modops.write_profile(self.ctx, [])
        ae(prior, rbytes(settings))
        settings.unlink()
        for _ in range(2):
            modops.write_profile(self.ctx, [])
            ae(exp, rbytes(settings))
        shutil.rmtree(self.ctx.profile_dir)
        self.catalog([])
        events = []
        real_audit = modops_requirements.audit
        real_prof = modops.write_profile
        class StopAfterProfile(Exception):
            pass
        def audit_ord(ctx, **kw):
            ae(({"schema": "modops.minimal-profile.v1", "profile": ctx.profile}, {".modops-minimal-profile.json"}),
                             (modops.load_json(ctx.profile_dir / ".modops-minimal-profile.json"), {p.name for p in ctx.profile_dir.iterdir()} - {"modops-lean.json", "modops-program.json", "modops-timings.json"}))
            sel, rep = real_audit(ctx, **kw)
            at((ctx.profile_dir / "modops-requirements.json").is_file() and not (ctx.profile_dir / "settings.ini").exists())
            events.append("requirements")
            return sel, rep
        def prof_ord(ctx, entries):
            at(events == ["requirements"] and (ctx.profile_dir / "modops-requirements.json").is_file() and not (ctx.profile_dir / "settings.ini").exists())
            real_prof(ctx, entries)
            ae(exp, rbytes(ctx.profile_dir / "settings.ini"))
            events.append("profile")
            raise StopAfterProfile
        with contextlib.ExitStack() as s:
            for p in (po(modops_requirements, "audit", se=audit_ord), po(modops, "write_profile", se=prof_ord),
                      po(modops, "ensure_7zip", self.base / "fake-7za.exe"), po(modops, "check_skse_sources", []),
                      po(modops, "ensure_skse"), po(modops, "ensure_engine_part2"), po(modops, "repair_mod_acls"),
                      po(modops, "snapshot", self.base / "fake-snapshot"), po(modops, "restore_go_failure"),
                      po(modops, "acquire", {}), po(modops_stability, "hardware_report", {}),
                      po(modops_stability, "disk_preflight", {"warnings": []})):
                s.enter_context(p)
            with self.assertRaises(StopAfterProfile):
                modops.run_go(self.args)
        ae((["requirements", "profile"], exp), (events, rbytes(settings)))
        root = self.base / "source"
        target = self.base / "installed"
        for rel, data in (("nested/keep.txt", b"keep"), ("other/flatten.txt", b"flat"), ("third/dir.txt", b"directory")):
            put(root / rel, data)
        target.mkdir()
        modops.install_sources(ET.fromstring('<files><file source="nested/keep.txt"/><file source="other/flatten.txt" destination=""/><file source="third/dir.txt" destination="dest/"/></files>'), root, target)
        ae((b"keep", b"flat", b"directory", False),
                         (rbytes(target / "nested/keep.txt"), rbytes(target / "flatten.txt"), rbytes(target / "dest/dir.txt"),
                             (target / "keep.txt").exists() or (target / "other").exists()))
