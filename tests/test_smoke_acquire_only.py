"""Offline go --acquire-only inventory: no installs, no game or profile writes."""
import contextlib
import io
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_requirements


class AcquireOnlySmoke(FakeMO2, unittest.TestCase):
    def row(self, name, modid, fileid, archive):
        return self.entry(name, kind="nexus", modid=modid, fileid=fileid,
                          archive=archive, plugins=[name.replace(" ", "") + ".esp"])

    def cli(self, *extra):
        return ["go", "--acquire-only", "--profile", "Smoke",
                "--catalog", str(self.ctx.catalogue), "--mo2", str(self.mo2),
                "--game-root", str(self.game), "--ini-dir", str(self.ini),
                "--downloads", str(self.ctx.downloads),
                "--backup-dir", str(self.ctx.backup),
                "--tools-dir", str(self.ctx.tools), *extra]

    def archive(self, where, text=b"sample verified archive"):
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_bytes(b"PK" + text)
        return where

    def file_snapshot(self, directory):
        return {str(p.relative_to(directory)): p.read_bytes()
                for p in directory.rglob("*") if p.is_file()}

    def execute(self, rows, matches=None, *, cli_extra=()):
        self.catalog(rows)
        outputs = io.StringIO()
        calls = []
        def audit(ctx):
            calls.append("audit")
            return modops.read_catalogue(ctx), {
                "summary": {"satisfied": len(rows), "auto_added": 0,
                            "waiting_for_download": 0, "blocked": 0},
                "parents": [], "fallback": False}
        def lookup(digests):
            return {digest: matches.get(digest, []) for digest in digests}
        blocked = ["install_one", "ensure_7zip", "ensure_pandora", "ensure_skse",
                   "ensure_engine_part2", "snapshot", "write_profile",
                   "launch", "go_loot"]
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(modops_requirements, "audit",
                                                  side_effect=audit))
            stack.enter_context(mock.patch.object(modops_requirements, "print_summary",
                                                  return_value="[requirements] audited"))
            stack.enter_context(mock.patch.object(modops, "nexus_hash_batch",
                                                  side_effect=lookup))
            stacks = [stack.enter_context(mock.patch.object(
                modops, name, side_effect=AssertionError(name + " forbidden")))
                for name in blocked]
            stack.enter_context(mock.patch.object(
                modops, "download_verified",
                side_effect=getattr(self, "download_effect", None)
                or modops.ModopsError("offline test fetch")))
            breakaway = stack.enter_context(mock.patch.object(
                modops, "require_job_breakaway",
                side_effect=AssertionError("no game job check")))
            moved = stack.enter_context(mock.patch.object(
                modops.shutil, "move", side_effect=AssertionError("no file move")))
            budget = stack.enter_context(mock.patch.object(
                modops, "enforce_install_budget",
                wraps=modops.enforce_install_budget))
            acquired = stack.enter_context(mock.patch.object(
                modops, "acquire", wraps=modops.acquire))
            stack.enter_context(contextlib.redirect_stdout(outputs))
            exit_code = modops.main(self.cli(*cli_extra))
        self.assertEqual(["audit"], calls)
        self.assertEqual(2, budget.call_count)
        self.assertEqual(1, acquired.call_count)
        self.assertIsNone(acquired.call_args.kwargs["on_ready"])
        self.assertTrue(acquired.call_args.kwargs["inventory_only"])
        breakaway.assert_not_called()
        moved.assert_not_called()
        for item in stacks:
            item.assert_not_called()
        self.assertFalse((self.ctx.profile_dir / "modops-verify.json").exists())
        self.assertEqual([".modops-minimal-profile.json"],
                         [p.name for p in self.ctx.profile_dir.iterdir()])
        self.assertEqual({"schema": "modops.minimal-profile.v1", "profile": "Smoke"},
                         modops.load_json(self.ctx.profile_dir /
                                         ".modops-minimal-profile.json"))
        return exit_code, outputs.getvalue(), acquired.call_args.kwargs

    def test_mixed_nexus_click_page_found_and_missing_exit_3(self):
        present = self.row("Found Nexus", 101, 202, "found.zip")
        absent = self.row("Missing Nexus", 303, 404, "missing.zip")
        archive = self.archive(self.ctx.downloads / "found.zip")
        before_game = self.file_snapshot(self.game)
        md5 = modops.md5(archive)
        code, output, arguments = self.execute(
            [present, absent], {md5: [{"modId": 101, "fileId": 202}]})
        self.assertEqual(3, code)
        self.assertEqual(0, arguments["wait_seconds"])
        self.assertIn("[acquire-only] FOUND entry=Found Nexus archive=found.zip source=downloads", output)
        self.assertIn("path=" + str(archive), output)
        self.assertIn("[acquire-only] MISSING 303:404 file=missing.zip", output)
        self.assertIn("entry=Missing Nexus", output)
        self.assertIn("[acquire-only] found 1, missing 1; exit 3", output)
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertIn("mods/303?tab=files&amp;file_id=404", page)
        self.assertIn("arrived (MD5 verified)", page)
        self.assertIn("click Files / Slow Download", page)
        self.assertEqual(before_game, self.file_snapshot(self.game))
        self.assertEqual([], list((self.mo2 / "mods").iterdir()))
        self.assertTrue((self.ctx.profile_dir / ".modops-minimal-profile.json").is_file())

    def test_all_nexus_verified_cache_and_downloads_exit_0(self):
        cache = self.base / "SharedCache"
        cache.mkdir()
        cached_row = self.row("Cached Nexus", 111, 222, "cached.zip")
        local_row = self.row("Downloaded Nexus", 333, 444, "local.zip")
        cached = self.archive(cache / "cached.zip", b"cache bytes")
        downloaded = self.archive(self.ctx.downloads / "local.zip", b"downloads bytes")
        (cache / "user-note.txt").write_bytes(b"keep")
        before_cache = self.file_snapshot(cache)
        matches = {modops.md5(cached): [{"modId": 111, "fileId": 222}],
                   modops.md5(downloaded): [{"modId": 333, "fileId": 444}]}
        code, output, _ = self.execute([cached_row, local_row], matches,
                                       cli_extra=("--download-cache", str(cache)))
        self.assertEqual(0, code)
        self.assertIn("source=cache path=" + str(cached), output)
        self.assertIn("source=downloads path=" + str(downloaded), output)
        self.assertIn("[acquire-only] found 2, missing 0; exit 0", output)
        self.assertEqual(before_cache, self.file_snapshot(cache))
        self.assertFalse((self.ctx.downloads / "cached.zip").exists())
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertIn("2 archive(s) arrived (MD5 verified)", page)
        self.assertNotIn("<li>", page)  # full hit: zero click entries
        self.assertNotIn("Slow Download</", page)
        self.assertTrue((self.ctx.profile_dir / ".modops-minimal-profile.json").is_file())

    def test_browser_download_is_not_moved_and_default_wait_is_one_scan(self):
        row = self.row("Browser Only", 501, 502, "browser.zip")
        browser = self.base / "BrowserDownloads"
        browser.mkdir()
        archive = self.archive(browser / "browser.zip")
        before = self.file_snapshot(browser)
        with mock.patch.object(modops.time, "sleep",
                               side_effect=AssertionError("default inventory must not wait")):
            code, output, _ = self.execute(
                [row], {modops.md5(archive): [{"modId": 501, "fileId": 502}]})
        self.assertEqual(3, code)
        self.assertIn("MISSING 501:502", output)
        self.assertEqual(before, self.file_snapshot(browser))
        self.assertFalse((self.ctx.downloads / "browser.zip").exists())

    def test_only_existing_verified_direct_and_github_archives_are_counted(self):
        cache = self.base / "SharedCache"
        cache.mkdir()
        valid_direct = self.archive(self.ctx.downloads / "direct.zip", b"verified direct")
        valid_github = self.archive(cache / "github.zip", b"verified github")
        bad = self.archive(self.ctx.downloads / "bad.zip", b"not pinned")
        good = self.entry("Direct Good", kind="direct", archive="direct.zip",
                          url="https://example.invalid/direct.zip",
                          sha256=modops.sha256(valid_direct))
        github = self.entry("GitHub Cache", kind="github", archive="github.zip",
                            repo="owner/repo", tag="v1", sha256=modops.sha256(valid_github))
        missing = self.entry("Direct Invalid", kind="https", archive="bad.zip",
                             url="https://example.invalid/bad.zip",
                             sha256="0" * 64)
        before_cache = self.file_snapshot(cache)
        before_bad = bad.read_bytes()
        with mock.patch.object(modops, "github_asset",
                               side_effect=AssertionError("pinned GitHub must not query")):
            code, output, _ = self.execute([good, github, missing], {},
                                          cli_extra=("--download-cache", str(cache)))
        self.assertEqual(3, code)
        self.assertIn("FOUND entry=Direct Good archive=direct.zip source=downloads", output)
        self.assertIn("FOUND entry=GitHub Cache archive=github.zip source=cache", output)
        self.assertIn("MISSING -:- file=bad.zip archive=bad.zip entry=Direct Invalid", output)
        self.assertIn("found 2, missing 1; exit 3", output)
        self.assertEqual(before_cache, self.file_snapshot(cache))
        self.assertEqual(before_bad, bad.read_bytes())
        self.assertFalse((self.ctx.downloads / "modops-nexus-click.html").exists())

    def test_github_and_direct_assets_are_fetched_unattended_and_verified(self):
        payload = b"github release bytes"
        digest = modops.hashlib.sha256(payload).hexdigest()
        github = self.entry("GitHub Fetch", kind="github", archive="fetch.zip",
                            repo="owner/repo", tag="v1")
        direct = self.entry("Direct Fetch", kind="direct", archive="direct-fetch.zip",
                            url="https://example.invalid/direct-fetch.zip", sha256=digest)
        wrong = self.entry("Direct Wrong", kind="direct", archive="wrong.zip",
                           url="https://example.invalid/wrong.zip", sha256="0" * 64)
        asset = {"url": "https://github.com/owner/repo/releases/download/v1/fetch.zip",
                 "sha256": digest, "name": "fetch.zip", "version": "v1"}

        def fake_download(url, path, expected):
            path.write_bytes(payload)
            try:
                modops.check_hash(path, expected)
            except modops.ModopsError:
                path.unlink()
                raise
            return path

        self.download_effect = fake_download
        with mock.patch.object(modops, "github_asset", return_value=asset):
            code, output, _ = self.execute([github, direct, wrong], {})
        self.assertEqual(3, code)
        self.assertIn("FETCH-FAILED entry=Direct Wrong", output)
        self.assertIn("FOUND entry=GitHub Fetch archive=fetch.zip source=downloads", output)
        self.assertIn("FOUND entry=Direct Fetch archive=direct-fetch.zip source=downloads", output)
        self.assertEqual(payload, (self.ctx.downloads / "fetch.zip").read_bytes())
        self.assertEqual([], list((self.mo2 / "mods").iterdir()))

    def test_unverifiable_github_asset_is_reported_not_fatal(self):
        github = self.entry("GitHub No Digest", kind="github", archive="nodigest.zip",
                            repo="owner/repo", tag="v1")
        with mock.patch.object(modops, "github_asset",
                               side_effect=modops.ModopsError("missing publisher SHA256")):
            code, output, _ = self.execute([github], {})
        self.assertEqual(3, code)
        self.assertIn("FETCH-FAILED entry=GitHub No Digest", output)
        self.assertIn("found 0, missing 1; exit 3", output)

    def test_nexus_archive_is_claimed_by_md5_regardless_of_filename(self):
        row = self.row("Renamed Nexus", 555, 666, "catalogue-name.zip")
        other = self.row("Wrong Id Nexus", 555, 667, "wrong-id.zip")
        renamed = self.archive(self.ctx.downloads / "Browser Name 555 1.0 xyz.zip", b"renamed bytes")
        matches = {modops.md5(renamed): [{"modId": 555, "fileId": 666}]}
        code, output, _ = self.execute([row, other], matches)
        self.assertEqual(3, code)
        self.assertIn("FOUND entry=Renamed Nexus archive=catalogue-name.zip source=downloads", output)
        self.assertIn("MISSING 555:667", output)

    def test_existing_installed_receipt_is_not_reacquired(self):
        row = self.row("Already Installed", 777, 888, "absent.zip")
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        (folder / "AlreadyInstalled.esp").write_bytes(b"TES4")
        before = self.file_snapshot(folder)
        code, output, _ = self.execute([row], {})
        self.assertEqual(0, code)
        self.assertIn("inspecting 0 required archive(s)", output)
        self.assertIn("found 0, missing 0; exit 0", output)
        self.assertEqual(before, self.file_snapshot(folder))
        self.assertFalse((self.ctx.downloads / "modops-nexus-click.html").exists())

    def test_flags_rejected_with_argparse_exit_2_before_go(self):
        with mock.patch.object(modops, "run_go",
                               side_effect=AssertionError("go must not run")) as run:
            for option in ("--dry-run", "--play", "--compact"):
                with self.subTest(option=option), \
                     contextlib.redirect_stderr(io.StringIO()) as errors, \
                     self.assertRaises(SystemExit) as raised:
                    modops.main(self.cli(option))
                self.assertEqual(2, raised.exception.code)
                self.assertIn("--acquire-only cannot be combined", errors.getvalue())
            run.assert_not_called()

    def test_wait_budget_is_forwarded_without_install_callback(self):
        row = self.row("Timed Missing", 1011, 1012, "timed.zip")
        self.catalog([row])
        output = io.StringIO()
        with mock.patch.object(modops, "acquire", return_value={}) as scanned, \
             contextlib.redirect_stdout(output):
            code = modops.run_acquire_only_inventory(self.ctx, [row], wait_seconds=7)
        self.assertEqual(3, code)
        self.assertEqual(7, scanned.call_args.kwargs["wait_seconds"])
        self.assertTrue(scanned.call_args.kwargs["inventory_only"])
        self.assertIsNone(scanned.call_args.kwargs["on_ready"])
        self.assertTrue(scanned.call_args.kwargs["force"])
        self.assertIn("wait up to 7s", output.getvalue())

    def test_nexus_wait_never_exceeds_deadline_and_returns_partial(self):
        row = self.row("Timed Nexus", 2011, 2012, "timed.zip")
        clock = [0.0]
        sleeps = []
        def advance(seconds):
            sleeps.append(seconds)
            clock[0] += seconds
        with mock.patch.object(modops.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(modops.time, "sleep", side_effect=advance), \
             mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("empty folder must not query")):
            found = modops.resolve_nexus(self.ctx, [row], wait_seconds=3,
                                         inventory_only=True)
        self.assertEqual({}, found)
        self.assertEqual([3], sleeps)
        self.assertEqual(3, clock[0])
        self.assertTrue((self.ctx.downloads / "modops-nexus-click.html").exists())

    def test_inventory_cannot_accept_install_callbacks(self):
        row = self.row("No Install", 7001, 7002, "no-install.zip")
        with self.assertRaisesRegex(modops.ModopsError, "install callback"):
            modops.acquire(self.ctx, [row], inventory_only=True,
                           on_ready=mock.Mock())
        with self.assertRaisesRegex(modops.ModopsError, "install callback"):
            modops.resolve_nexus(self.ctx, [row], inventory_only=True,
                                 on_ready=mock.Mock())

    def test_incomplete_flattened_folder_is_not_repaired_during_inventory(self):
        row = self.entry("Loose DLL", kind="nexus", modid=110, fileid=111,
                         archive="dll.zip", plugins=[])
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        (folder / "runtime.dll").write_bytes(b"root skse plugin")
        before = self.file_snapshot(folder)
        self.ctx.acquire_only = True
        modops.requires_install(self.ctx, row)
        self.assertEqual(before, self.file_snapshot(folder))
        self.assertFalse((folder / "SKSE").exists())


if __name__ == "__main__":
    unittest.main()
