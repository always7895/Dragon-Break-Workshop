"""Offline go --acquire-only inventory: no installs, no game or profile writes."""
import contextlib, io, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_requirements

class AcquireOnlySmoke(FakeMO2, unittest.TestCase):
    def row(self, name, modid, fileid, archive):
        return self.entry(name, kind="nexus", modid=modid, fileid=fileid, archive=archive, plugins=[name.replace(" ", "") + ".esp"])

    def cli(self, *extra):
        return ["go", "--acquire-only", "--profile", "Smoke", "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2), "--game-root", str(self.game),
                "--ini-dir", str(self.ini), "--downloads", str(self.ctx.downloads), "--backup-dir", str(self.ctx.backup), "--tools-dir", str(self.ctx.tools), *extra]

    def archive(self, where, text=b"sample verified archive"):
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_bytes(b"PK" + text)
        return where

    def file_snapshot(self, directory):
        return {str(p.relative_to(directory)): p.read_bytes() for p in directory.rglob("*") if p.is_file()}

    def execute(self, rows, matches=None, *, cli_extra=()):
        self.catalog(rows)
        outputs, calls = io.StringIO(), []
        audit = lambda ctx: (calls.append("audit"), (modops.read_catalogue(ctx), {"summary": {"satisfied": len(rows), "auto_added": 0, "waiting_for_download": 0, "blocked": 0}, "parents": [], "fallback": False}))[-1]
        blocked = ("install_one", "ensure_7zip", "ensure_pandora", "ensure_skse", "ensure_engine_part2", "snapshot", "write_profile", "launch", "go_loot")
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(modops_requirements, "audit", side_effect=audit))
            stack.enter_context(mock.patch.object(modops_requirements, "print_summary", return_value="[requirements] audited"))
            stack.enter_context(mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: (matches or {}).get(d, []) for d in ds}))
            stacks = [stack.enter_context(mock.patch.object(modops, n, side_effect=AssertionError(n + " forbidden"))) for n in blocked]
            stack.enter_context(mock.patch.object(modops, "download_verified", side_effect=getattr(self, "download_effect", None) or modops.ModopsError("offline test fetch")))
            breakaway = stack.enter_context(mock.patch.object(modops, "require_job_breakaway", side_effect=AssertionError("no game job check")))
            moved = stack.enter_context(mock.patch.object(modops.shutil, "move", side_effect=AssertionError("no file move")))
            budget = stack.enter_context(mock.patch.object(modops, "enforce_install_budget", wraps=modops.enforce_install_budget))
            acquired = stack.enter_context(mock.patch.object(modops, "acquire", wraps=modops.acquire))
            stack.enter_context(contextlib.redirect_stdout(outputs))
            exit_code = modops.main(self.cli(*cli_extra))
        self.assertEqual((["audit"], 2, 1, None, True, 0, 0), (calls, budget.call_count, acquired.call_count, acquired.call_args.kwargs["on_ready"], acquired.call_args.kwargs["inventory_only"], breakaway.call_count, moved.call_count))
        for item in stacks:
            item.assert_not_called()
        self.assertFalse((self.ctx.profile_dir / "modops-verify.json").exists())
        self.assertEqual(([".modops-minimal-profile.json"], {"schema": "modops.minimal-profile.v1", "profile": "Smoke"}),
                         ([p.name for p in self.ctx.profile_dir.iterdir() if p.name != "modops-lean.json"], modops.load_json(self.ctx.profile_dir / ".modops-minimal-profile.json")))
        return exit_code, outputs.getvalue(), acquired.call_args.kwargs

    def test_mixed_nexus_click_page_found_and_missing_exit_3(self):
        present, absent = self.row("Found Nexus", 101, 202, "found.zip"), self.row("Missing Nexus", 303, 404, "missing.zip")
        archive, before_game = self.archive(self.ctx.downloads / "found.zip"), self.file_snapshot(self.game)
        code, output, arguments = self.execute([present, absent], {modops.md5(archive): [{"modId": 101, "fileId": 202}]})
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertEqual((3, 0, before_game, [], True), (code, arguments["wait_seconds"], self.file_snapshot(self.game), list((self.mo2 / "mods").iterdir()), (self.ctx.profile_dir / ".modops-minimal-profile.json").is_file()))
        for s in ("[acquire-only] FOUND entry=Found Nexus archive=found.zip source=downloads", "path=" + str(archive), "[acquire-only] MISSING 303:404 file=missing.zip", "entry=Missing Nexus", "[acquire-only] found 1, missing 1; exit 3"):
            self.assertIn(s, output)
        for s in ("mods/303?tab=files&amp;file_id=404", "arrived (MD5 verified)", "click Files / Slow Download"):
            self.assertIn(s, page)

    def test_all_nexus_verified_cache_and_downloads_exit_0(self):
        cache = self.base / "SharedCache"
        cached, downloaded = self.archive(cache / "cached.zip", b"cache bytes"), self.archive(self.ctx.downloads / "local.zip", b"downloads bytes")
        (cache / "user-note.txt").write_bytes(b"keep")
        before_cache = self.file_snapshot(cache)
        code, output, _ = self.execute([self.row("Cached Nexus", 111, 222, "cached.zip"), self.row("Downloaded Nexus", 333, 444, "local.zip")],
                                       {modops.md5(cached): [{"modId": 111, "fileId": 222}], modops.md5(downloaded): [{"modId": 333, "fileId": 444}]}, cli_extra=("--download-cache", str(cache)))
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertEqual((0, before_cache, False, True), (code, self.file_snapshot(cache), (self.ctx.downloads / "cached.zip").exists(), (self.ctx.profile_dir / ".modops-minimal-profile.json").is_file()))
        self.assertTrue(all(s in output for s in ("source=cache path=" + str(cached), "source=downloads path=" + str(downloaded), "[acquire-only] found 2, missing 0; exit 0")))
        self.assertTrue("2 archive(s) arrived (MD5 verified)" in page and "<li>" not in page and "Slow Download</" not in page)

    def test_browser_download_not_moved_and_renamed_nexus_claimed(self):
        row = self.row("Browser Only", 501, 502, "browser.zip")
        browser = self.base / "BrowserDownloads"
        archive = self.archive(browser / "browser.zip")
        before = self.file_snapshot(browser)
        with mock.patch.object(modops.time, "sleep", side_effect=AssertionError("default inventory must not wait")):
            code, output, _ = self.execute([row], {modops.md5(archive): [{"modId": 501, "fileId": 502}]})
        self.assertEqual((3, True, before, False), (code, "MISSING 501:502" in output, self.file_snapshot(browser), (self.ctx.downloads / "browser.zip").exists()))
        renamed = self.archive(self.ctx.downloads / "Browser Name 555 1.0 xyz.zip", b"renamed bytes")
        code2, out2, _ = self.execute([self.row("Renamed Nexus", 555, 666, "catalogue-name.zip"), self.row("Wrong Id Nexus", 555, 667, "wrong-id.zip")],
                                      {modops.md5(renamed): [{"modId": 555, "fileId": 666}]})
        self.assertEqual((3, True, True), (code2, "FOUND entry=Renamed Nexus archive=catalogue-name.zip source=downloads" in out2, "MISSING 555:667" in out2))

    def test_only_existing_verified_direct_and_github_archives_are_counted(self):
        cache = self.base / "SharedCache"
        valid_direct, valid_github, bad = self.archive(self.ctx.downloads / "direct.zip", b"verified direct"), self.archive(cache / "github.zip", b"verified github"), self.archive(self.ctx.downloads / "bad.zip", b"not pinned")
        good = self.entry("Direct Good", kind="direct", archive="direct.zip", url="https://example.invalid/direct.zip", sha256=modops.sha256(valid_direct))
        github = self.entry("GitHub Cache", kind="github", archive="github.zip", repo="owner/repo", tag="v1", sha256=modops.sha256(valid_github))
        missing = self.entry("Direct Invalid", kind="https", archive="bad.zip", url="https://example.invalid/bad.zip", sha256="0" * 64)
        before_cache, before_bad = self.file_snapshot(cache), bad.read_bytes()
        with mock.patch.object(modops, "github_asset", side_effect=AssertionError("pinned GitHub must not query")):
            code, output, _ = self.execute([good, github, missing], {}, cli_extra=("--download-cache", str(cache)))
        self.assertEqual((3, before_cache, before_bad, False), (code, self.file_snapshot(cache), bad.read_bytes(), (self.ctx.downloads / "modops-nexus-click.html").exists()))
        for s in ("FOUND entry=Direct Good archive=direct.zip source=downloads", "FOUND entry=GitHub Cache archive=github.zip source=cache", "MISSING -:- file=bad.zip archive=bad.zip entry=Direct Invalid", "found 2, missing 1; exit 3"):
            self.assertIn(s, output)

    def test_github_and_direct_fetch_and_unverifiable_github(self):
        payload = b"github release bytes"
        digest = modops.hashlib.sha256(payload).hexdigest()
        github = self.entry("GitHub Fetch", kind="github", archive="fetch.zip", repo="owner/repo", tag="v1")
        direct = self.entry("Direct Fetch", kind="direct", archive="direct-fetch.zip", url="https://example.invalid/direct-fetch.zip", sha256=digest)
        wrong = self.entry("Direct Wrong", kind="direct", archive="wrong.zip", url="https://example.invalid/wrong.zip", sha256="0" * 64)
        def fake_download(url, path, expected):
            path.write_bytes(payload)
            try:
                modops.check_hash(path, expected)
            except modops.ModopsError:
                path.unlink()
                raise
            return path
        self.download_effect = fake_download
        with mock.patch.object(modops, "github_asset", return_value={"url": "https://github.com/owner/repo/releases/download/v1/fetch.zip", "sha256": digest, "name": "fetch.zip", "version": "v1"}):
            code, output, _ = self.execute([github, direct, wrong], {})
        self.assertEqual((3, payload, []), (code, (self.ctx.downloads / "fetch.zip").read_bytes(), list((self.mo2 / "mods").iterdir())))
        self.assertTrue(all(s in output for s in ("FETCH-FAILED entry=Direct Wrong", "FOUND entry=GitHub Fetch archive=fetch.zip source=downloads", "FOUND entry=Direct Fetch archive=direct-fetch.zip source=downloads")))
        self.download_effect = None
        no_dig = self.entry("GitHub No Digest", kind="github", archive="nodigest.zip", repo="owner/repo", tag="v1")
        with mock.patch.object(modops, "github_asset", side_effect=modops.ModopsError("missing publisher SHA256")):
            code2, out2, _ = self.execute([no_dig], {})
        self.assertEqual((3, True, True), (code2, "FETCH-FAILED entry=GitHub No Digest" in out2, "found 0, missing 1; exit 3" in out2))

    def test_installed_receipt_flags_wait_callbacks_and_incomplete_folder(self):
        row = self.row("Already Installed", 777, 888, "absent.zip")
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        (folder / "AlreadyInstalled.esp").write_bytes(b"TES4")
        before = self.file_snapshot(folder)
        code, output, _ = self.execute([row], {})
        self.assertEqual((0, before, False), (code, self.file_snapshot(folder), (self.ctx.downloads / "modops-nexus-click.html").exists()))
        self.assertTrue("inspecting 0 required archive(s)" in output and "found 0, missing 0; exit 0" in output)
        with mock.patch.object(modops, "run_go", side_effect=AssertionError("go must not run")) as run:
            for option in ("--dry-run", "--play", "--compact"):
                with self.subTest(option=option), contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as raised:
                    modops.main(self.cli(option))
                self.assertEqual((2, True), (raised.exception.code, "--acquire-only cannot be combined" in errors.getvalue()))
            run.assert_not_called()
        timed = self.row("Timed Missing", 1011, 1012, "timed.zip")
        self.catalog([timed])
        out = io.StringIO()
        with mock.patch.object(modops, "acquire", return_value={}) as scanned, contextlib.redirect_stdout(out):
            c_wait = modops.run_acquire_only_inventory(self.ctx, [timed], wait_seconds=7)
        kw = scanned.call_args.kwargs
        self.assertEqual((3, 7, True, None, True, True), (c_wait, kw["wait_seconds"], kw["inventory_only"], kw["on_ready"], kw["force"], "wait up to 7s" in out.getvalue()))
        clock, sleeps = [0.0], []
        with mock.patch.object(modops.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(modops.time, "sleep", side_effect=lambda s: (sleeps.append(s), clock.__setitem__(0, clock[0] + s))), \
             mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("empty folder must not query")):
            found = modops.resolve_nexus(self.ctx, [self.row("Timed Nexus", 2011, 2012, "timed.zip")], wait_seconds=3, inventory_only=True)
        self.assertEqual(({}, [3], 3, True), (found, sleeps, clock[0], (self.ctx.downloads / "modops-nexus-click.html").exists()))
        ni = self.row("No Install", 7001, 7002, "no-install.zip")
        for fn in (modops.acquire, modops.resolve_nexus):
            with self.assertRaisesRegex(modops.ModopsError, "install callback"):
                fn(self.ctx, [ni], inventory_only=True, on_ready=mock.Mock())
        loose = self.entry("Loose DLL", kind="nexus", modid=110, fileid=111, archive="dll.zip", plugins=[])
        l_dir = self.mo2 / "mods" / loose["name"]
        l_dir.mkdir()
        (l_dir / "runtime.dll").write_bytes(b"root skse plugin")
        b_loose = self.file_snapshot(l_dir)
        self.ctx.acquire_only = True
        modops.requires_install(self.ctx, loose)
        self.assertEqual((b_loose, False), (self.file_snapshot(l_dir), (l_dir / "SKSE").exists()))

    def test_pinned_github_skips_api_when_rate_limited(self):
        self.ctx.acquire_only = False
        local = self.archive(self.ctx.downloads / "local-gh.zip", b"local gh")
        e_local = self.entry("GH Local", kind="github", repo="owner/repo", tag="v1.0", archive="local-gh.zip", sha256=modops.sha256(local))
        rem_bytes = b"PKremote gh"
        rem_sha = modops.hashlib.sha256(rem_bytes).hexdigest()
        e_rem = self.entry("GH Remote", kind="github", repo="owner/repo", tag="v2.0", archive="rem-gh.zip", sha256=rem_sha)
        seen_urls = []
        def fake_dl(url, path, expected):
            seen_urls.append(url)
            path.write_bytes(rem_bytes)
            modops.check_hash(path, expected)
            return path
        with mock.patch.object(modops, "github_asset", side_effect=AssertionError("rate-limited api.github.com must not be called")), \
             mock.patch.object(modops, "download_verified", side_effect=fake_dl):
            got = modops.acquire(self.ctx, [e_local, e_rem], force=True)
        self.assertEqual((local, self.ctx.downloads / "rem-gh.zip", ["https://github.com/owner/repo/releases/download/v2.0/rem-gh.zip"]),
                         (got["GH Local"], got["GH Remote"], seen_urls))
