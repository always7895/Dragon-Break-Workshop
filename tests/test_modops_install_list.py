"""install-list v2, fetch-github and fileId-based nexus-check (M03)."""
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run, tree_hashes

AMR = {"old": "Animation Motion Revolution", "name": "Animation Motion Revolution 1.5.4 (1.7.104)", "mod_id": 191697,
       "file_id": 805238, "version": "1", "note": "unofficial port"}
ALF = {"old": "Actor Limit Fix", "name": "Actor Limit Fix Anniversary (1.7.99.0 And Later)", "mod_id": 32349, "file_id": 795423,
       "version": "9", "note": ""}
TRUEHUD = {"old": "TrueHUD", "name": "TrueHUD 1.1.10 (MAIN, Nexus file 1)", "mod_id": 62775, "file_id": 111, "version": "1.1.10", "note": ""}


def zip_archive(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for rel, data in files.items():
            z.writestr(rel, data)
    return path


class ContentVersionTests(unittest.TestCase):
    def test_content_version_rules(self):
        self.assertEqual(modops.content_version(AMR), ("1.5.4", True))
        self.assertEqual(modops.content_version(ALF), ("9", False))
        self.assertEqual(modops.content_version(TRUEHUD), ("1.1.10", False))
        self.assertEqual(modops.content_version({"name": "SmoothCam Unofficial 1.7.104.0 Patch", "version": "1"}), ("1", False))
        self.assertEqual(modops.content_version(ALF | {"content_version": "9.1"}), ("9.1", True))

    def test_list_validation_fails_closed(self):
        for bad in ([AMR | {"surprise": 1}], [AMR | {"source": "ftp"}], [{"name": "x", "version": "1"}], [AMR | {"lineage": "maybe"}],
                    [{"name": "x", "version": "1", "source": "github", "repo": "not a repo", "asset": "*.zip"}], {"not": "a list"}):
            with self.assertRaises(modops.ModopsError, msg=bad):
                modops.validate_list(bad)
        modops.validate_list([AMR, ALF, {"old": "", "name": "Tool 2.0", "version": "2.0", "source": "github", "repo": "o/r", "asset": "*.7z"}])

    def test_content_version_cannot_leave_the_mods_folder(self):
        for bad in ("..\\..\\evil", "../x", "1.0/..", ".1", "1..2", "1.0 "):
            with self.assertRaises(modops.ModopsError, msg=bad):
                modops.validate_list([ALF | {"content_version": bad}])
        modops.validate_list([ALF | {"content_version": "9.1.0-beta+2"}])


class DownloadPickTests(unittest.TestCase):
    # Better Jumping NG: one page, one version, an SE and an AE build
    SE = "Better Jumping NG SE 18967 1.9.5 2026-09-20T10-00Z aaa.7z"
    AE = "Better Jumping NG AE 18967 1.9.5 2026-09-20T10-01Z bbb.7z"
    FILES = [{"fileId": 1, "version": "1.9.5", "file_name": SE}, {"fileId": 2, "version": "1.9.5", "file_name": AE}]
    ITEM = {"name": "Better Jumping NG SE", "mod_id": 18967, "file_id": 1, "version": "1.9.5"}

    def pick(self, names, item=None, files=FILES):
        with tempfile.TemporaryDirectory() as tmp:
            for n in names:
                (Path(tmp) / n).write_bytes(b"x")
            found, others = modops.pick_download([Path(tmp)], item or self.ITEM, files)
            return found and found.name, others

    def test_the_listed_archive_wins_and_a_sibling_file_never_counts(self):
        self.assertEqual(self.pick([self.SE, self.AE]), (self.SE, []))
        self.assertEqual(self.pick([self.AE]), (None, [self.AE]))  # the AE build is not the listed SE file
        copy = self.SE.replace(".7z", " (1).7z")
        self.assertEqual(self.pick([copy]), (copy, []))  # a browser's second download of the same file
        self.assertEqual(self.pick([self.AE], self.ITEM | {"archive": self.SE}, None), (None, [self.AE]))  # the list names it
        self.assertEqual(self.pick([self.SE], self.ITEM | {"archive": self.SE}, None), (self.SE, []))

    def test_without_a_listed_name_only_unambiguous_candidates_count(self):
        renamed = "Better Jumping 18967 1.9.5 2026-09-20T10-00Z ccc.7z"
        only_se = [dict(self.FILES[0], file_name=None)]
        self.assertEqual(self.pick([renamed], files=only_se), (renamed, []))  # the mod's only file of 1.9.5 is the listed one
        no_id = {k: v for k, v in self.ITEM.items() if k != "file_id"}
        self.assertEqual(self.pick([renamed], item=no_id, files=only_se), (renamed, []))  # no file id, but only one file fits
        self.assertEqual(self.pick([renamed]), (None, [renamed]))  # the AE file also has 1.9.5
        self.assertEqual(self.pick([self.AE], files=self.FILES[1:]), (None, [self.AE]))  # the listed file is not on the list
        self.assertEqual(self.pick([self.AE], files=[]), (None, [self.AE]))  # Nexus lists nothing: nothing is assumed
        self.assertEqual(self.pick([self.AE], files=None), (None, [self.AE]))  # offline: nothing is assumed
        self.assertEqual(self.pick(["Better Jumping NG SE 18967 1.9.4 2026-09-01T10-00Z d.7z"]), (None, []))  # older version

    def test_archive_field_is_a_plain_file_name(self):
        ok = {"name": "x", "mod_id": 1, "version": "1"}
        modops.validate_list([ok | {"archive": self.SE}])
        for bad in ("../x.7z", "a/b.zip", "a\\b.zip", "x.exe", " x.7z", "C:x.7z", "", 7):
            with self.assertRaises(modops.ModopsError, msg=bad):
                modops.validate_list([ok | {"archive": bad}])
        with self.assertRaises(modops.ModopsError):
            modops.validate_list([{"name": "t", "version": "1", "source": "github", "repo": "o/r", "asset": "*.7z", "archive": "t.7z"}])

    def test_nexus_files_come_from_v1_with_a_key_else_v2(self):
        items = [{"name": "x", "mod_id": 18967, "version": "1.9.5"}, {"name": "g", "version": "1", "source": "github", "repo": "o/r", "asset": "*"}]
        v1 = {"files": [{"file_id": 1, "version": "1.9.5", "file_name": self.SE, "category_name": "MAIN"}], "file_updates": []}
        v2 = {"m0": [{"fileId": 1, "version": "1.9.5", "uri": "cb/53/00/cb530099-ac55"}, {"fileId": 2, "version": "1.0", "uri": "Old-18967-1-0.7z"}]}
        with mock.patch.dict(modops.os.environ, {"MODOPS_NEXUS_OFFLINE": ""}):
            with mock.patch.object(modops, "nexus_api_key", lambda: "k" * 20), mock.patch.object(modops, "nexus_v1", lambda p, k: v1):
                self.assertEqual(modops.nexus_files_of(items), {18967: [{"fileId": 1, "version": "1.9.5", "file_name": self.SE}]})
            with mock.patch.object(modops, "nexus_api_key", lambda: None), mock.patch.object(modops, "nexus_query", lambda q: v2):
                self.assertEqual(modops.nexus_files_of(items)[18967], [{"fileId": 1, "version": "1.9.5", "file_name": None},  # a storage path
                                                                        {"fileId": 2, "version": "1.0", "file_name": "Old-18967-1-0.7z"}])
            with mock.patch.object(modops, "nexus_api_key", lambda: None), mock.patch.object(modops, "nexus_query", lambda q: {"m0": None}):
                self.assertEqual(modops.nexus_files_of(items), {})  # no answer for the mod: it stays unknown, never "no files"
            with mock.patch.object(modops, "nexus_api_key", lambda: "k" * 20), mock.patch.object(modops, "nexus_v1", lambda p, k: {}):
                self.assertEqual(modops.nexus_files_of(items), {})

            def down(q):
                raise urllib.error.URLError("offline")
            with mock.patch.object(modops, "nexus_api_key", lambda: None), mock.patch.object(modops, "nexus_query", down):
                self.assertIsNone(modops.nexus_files_of(items))
        self.assertIsNone(modops.nexus_files_of(items))  # tests are offline


class RulesPostInstallTests(unittest.TestCase):
    def test_clear_paths_only_inside_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.json"
            for bad in ("mods", "profiles/QA", "overwrite", "../overwrite/x"):
                path.write_text(json.dumps({"schema": "modops.rules.v1", "post_install": {"clear_paths": [
                    {"mod_glob": "Community Shaders*", "path": bad}]}}), encoding="utf-8")
                with self.assertRaises(modops.ModopsError, msg=bad) as ctx:
                    modops.load_rules(path)
                self.assertEqual(ctx.exception.code, "RULES_INVALID")
        self.assertEqual(modops.load_rules()["post_install"]["clear_paths"][0]["path"], "overwrite/ShaderCache")


class InstallListTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.mo2 = make_mo2(self.tmp, mods={"Animation Motion Revolution": {"SKSE/Plugins/AMR.ini": "old"}, "TrueHUD": {"TrueHUD.esp": "old"}},
                            profiles={"QA": {"modlist": "# h\n+Animation Motion Revolution\n+TrueHUD\n", "plugins": "", "loadorder": ""},
                                      "Formal": {"modlist": "# h\n+TrueHUD\n", "plugins": "", "loadorder": ""}})
        self.downloads = self.tmp / "downloads"
        self.downloads.mkdir()
        self.amr = zip_archive(self.downloads / "AnimationMotionRevolution 1.5.4 Skyrim 1.7.104 191697 1 2026-09-20T10-00Z.zip",
                               {"SKSE/Plugins/AMR.ini": "new"})
        self.list = self.tmp / "list.json"
        self.rules = self.tmp / "rules.json"
        self.set_rules({})
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def set_rules(self, post):
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "post_install": post}), encoding="utf-8")

    def run_list(self, items, *extra, files=None, report="install-report.json"):
        """files: the Nexus file lists install-list sees; by default each mod lists exactly the entry's file."""
        self.list.write_text(json.dumps(items), encoding="utf-8")
        out = self.tmp / report
        listed = files if files is not None else {i["mod_id"]: [{"fileId": i.get("file_id"), "version": i["version"], "file_name": None}]
                                                    for i in items if i.get("source", "nexus") == "nexus"}
        with mock.patch.object(modops, "nexus_files_of", lambda entries: listed):
            code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(self.tmp / "stage.json"), "install-list",
                        str(self.list), "--profile", "QA", "Formal", "--downloads", str(self.downloads), "--install-report", str(out), *extra])
        return code, json.loads(out.read_text(encoding="utf-8")), json.loads((self.tmp / "stage.json").read_text(encoding="utf-8"))

    def test_amr_uses_content_version_and_replaces_per_profile(self):
        code, rep, stage = self.run_list([AMR])
        self.assertEqual(code, 0)
        entry = rep["entries"][0]
        self.assertEqual((entry["folder"], entry["status"], entry["replaced"]), ("Animation Motion Revolution 1.5.4", "PASS",
                                                                                 {"QA": "Animation Motion Revolution"}))
        self.assertEqual(entry["archive_sha256"], hashlib.sha256(self.amr.read_bytes()).hexdigest())
        self.assertEqual(modops.read_meta(self.mo2 / "mods" / "Animation Motion Revolution 1.5.4")["version"], "1.5.4")
        self.assertEqual(modops.read_meta(self.mo2 / "mods" / "Animation Motion Revolution 1.5.4")["nexusfileversion"], "1")
        self.assertIn("VERSION_FIELD_OVERRIDDEN", [f["code"] for f in stage["findings"]])
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_text(encoding="utf-8"),
                         "# h\n+Animation Motion Revolution 1.5.4\n-Animation Motion Revolution\n+TrueHUD\n")
        self.assertEqual((self.mo2 / "profiles" / "Formal" / "modlist.txt").read_text(encoding="utf-8"),
                         "# h\n+Animation Motion Revolution 1.5.4\n+TrueHUD\n")
        self.assertEqual((self.mo2 / "profiles" / "QA" / "plugins.txt").read_text(encoding="utf-8"), "")  # plugins are not forced active

    def test_an_update_of_a_held_mod_is_not_installed(self):
        # Review 2026-09-27: an update list passed to install-list could install the successor of an owner-held mod.
        self.rules.write_text(json.dumps({"schema": "modops.rules.v1", "keep_disabled": [
            {"mod_glob": "Animation Motion*", "reason": "owner holds it"}]}), encoding="utf-8")
        before = (self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes()
        code, rep, stage = self.run_list([AMR])
        self.assertEqual((code, rep["entries"][0]["status"]), (0, "HELD"))
        self.assertIn("held by rules.keep_disabled", rep["entries"][0]["detail"])
        # Not an installed replacement for reconcile, cleanup-mods or overlay-sync (second review: cleanup could delete the held mod).
        self.assertEqual(modops.load_install_report(self.tmp / "install-report.json"), [])
        self.assertFalse((self.mo2 / "mods" / "Animation Motion Revolution 1.5.4").exists())
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_bytes(), before)
        self.assertIn("KEEP_DISABLED_HELD", [f["code"] for f in stage["findings"]])

    def test_old_mod_lookup_ignores_case_and_warns_when_absent(self):
        code, rep, stage = self.run_list([AMR | {"old": "animation motion REVOLUTION"}])
        self.assertEqual((code, rep["entries"][0]["replaced"]), (0, {"QA": "Animation Motion Revolution"}))
        self.assertEqual((self.mo2 / "profiles" / "QA" / "modlist.txt").read_text(encoding="utf-8"),
                         "# h\n+Animation Motion Revolution 1.5.4\n-Animation Motion Revolution\n+TrueHUD\n")
        self.assertNotIn("OLD_MOD_NOT_FOUND", [f["code"] for f in stage["findings"]])
        zip_archive(self.downloads / "TrueHUD-62775-1-1-10-1788000000.zip", {"TrueHUD.esp": "new"})
        code, rep, stage = self.run_list([TRUEHUD | {"old": "TrueHUD Typo"}])
        self.assertEqual((code, rep["entries"][0]["replaced"]), (0, {}))
        self.assertIn("OLD_MOD_NOT_FOUND", [f["code"] for f in stage["findings"]])

    def test_missing_archive_needs_human_and_others_install(self):
        code, rep, stage = self.run_list([ALF, AMR])
        self.assertEqual(code, 3)
        self.assertEqual([e["status"] for e in rep["entries"]], ["NEEDS_HUMAN", "PASS"])
        self.assertEqual(stage["human_actions"][0]["url"],
                         "https://www.nexusmods.com/skyrimspecialedition/mods/32349?tab=files&file_id=795423")
        self.assertEqual(stage["status"], "NEEDS_HUMAN")

    def test_another_build_of_the_same_version_is_never_installed(self):
        wrong = zip_archive(self.downloads / "TrueHUD AE 62775 1.1.10 2026-08-31T16-22Z b.zip", {"TrueHUD.esp": "ae"})
        files = {62775: [{"fileId": 111, "version": "1.1.10", "file_name": "TrueHUD SE 62775 1.1.10 2026-08-31T16-21Z a.zip"},
                         {"fileId": 112, "version": "1.1.10", "file_name": wrong.name}]}
        code, rep, stage = self.run_list([TRUEHUD], files=files)
        self.assertEqual((code, rep["entries"][0]["status"], stage["human_actions"][0]["code"]), (3, "NEEDS_HUMAN", "ARCHIVE_UNCONFIRMED"))
        self.assertIn(wrong.name, stage["human_actions"][0]["text"])
        self.assertFalse((self.mo2 / "mods" / "TrueHUD 1.1.10").exists())
        right = zip_archive(self.downloads / "TrueHUD SE 62775 1.1.10 2026-08-31T16-21Z a.zip", {"TrueHUD.esp": "se"})
        code, rep, _ = self.run_list([TRUEHUD], files=files)
        self.assertEqual((code, rep["entries"][0]["status"], rep["entries"][0]["archive"]), (0, "PASS", str(right)))

    def test_partial_failure_exits_nonzero_and_keeps_failed_archive(self):
        zip_archive(self.downloads / "TrueHUD-62775-1-1-10-1788000000.zip", {"readme/": ""})  # nothing to install
        self.set_rules({"delete_archive": True})
        code, rep, _ = self.run_list([TRUEHUD, AMR])
        self.assertEqual(code, 1)
        self.assertEqual([e["status"] for e in rep["entries"]], ["FAIL", "PASS"])
        self.assertFalse(self.amr.exists())  # deleted after its install PASS
        self.assertTrue((self.downloads / "TrueHUD-62775-1-1-10-1788000000.zip").exists())

    def test_rerun_writes_nothing_and_foreign_folder_needs_human(self):
        self.assertEqual(self.run_list([AMR])[0], 0)
        before = tree_hashes(self.mo2)
        code, rep, _ = self.run_list([AMR])  # the same cycle's report: its install stays on record
        self.assertEqual((code, rep["entries"][0]["status"], rep["entries"][0]["replaced"]), (0, "PASS", {"QA": "Animation Motion Revolution"}))
        self.assertEqual(tree_hashes(self.mo2), before)
        code, rep, _ = self.run_list([AMR], report="other-cycle.json")  # another cycle did not install it
        self.assertEqual((code, rep["entries"][0]["status"]), (0, "SKIPPED"))
        self.assertEqual(tree_hashes(self.mo2), before)
        zip_archive(self.amr, {"SKSE/Plugins/AMR.ini": "rebuilt"})
        code, rep, stage = self.run_list([AMR])
        self.assertEqual((code, rep["entries"][0]["status"], stage["human_actions"][0]["code"]), (3, "NEEDS_HUMAN", "INSTALLED_DIFFERENT"))
        self.assertEqual(tree_hashes(self.mo2), before)

    def test_rerun_after_the_archive_was_deleted_keeps_the_install_on_record(self):
        # A resumed cycle reran install-list after post_install deleted the archives, and every row turned SKIPPED
        # without its replaced mods, FOMOD picks or DLL gate (2026-09-26).
        self.set_rules({"delete_archive": True})
        code, first, _ = self.run_list([AMR])
        self.assertEqual((code, first["entries"][0]["status"], self.amr.exists()), (0, "PASS", False))
        before = tree_hashes(self.mo2)
        code, rep, stage = self.run_list([AMR])
        row = rep["entries"][0]
        self.assertEqual((code, row["status"], row["detail"]), (0, "PASS", "installed earlier in this cycle"))
        self.assertEqual({k: row[k] for k in ("folder", "replaced", "archive_sha256", "gate", "fomod_picks")},
                         {k: first["entries"][0][k] for k in ("folder", "replaced", "archive_sha256", "gate", "fomod_picks")})
        self.assertIn("INSTALL_KEPT", [f["code"] for f in stage["findings"]])
        self.assertNotIn(str(self.tmp / "install-report.json"), stage["inputs"])  # its own output is no input
        self.assertEqual(tree_hashes(self.mo2), before)
        # a folder that no longer matches the recorded archive is not vouched for
        meta = self.mo2 / "mods" / "Animation Motion Revolution 1.5.4" / "meta.ini"
        meta.write_text(meta.read_text(encoding="utf-8").replace(first["entries"][0]["archive_sha256"], "0" * 64), encoding="utf-8")
        self.assertEqual(self.run_list([AMR])[1]["entries"][0]["status"], "SKIPPED")
        # an unreadable or dry-run report is ignored
        (self.tmp / "install-report.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.run_list([AMR])[1]["entries"][0]["status"], "SKIPPED")

    def test_dry_run_leaves_tree_unchanged(self):
        before = tree_hashes(self.mo2)
        with fake_tasklist('"ModOrganizer.exe","1","Console","1","1 K"\r\n'):  # dry runs do not need the tools closed
            code, rep, _ = self.run_list([AMR], "--dry-run")
        self.assertEqual((code, rep["entries"][0]["status"]), (0, "SKIPPED"))
        self.assertEqual(tree_hashes(self.mo2), before)
        self.assertTrue(self.amr.exists())

    def test_a_pinned_github_asset_already_installed_is_not_fetched_again(self):
        # A resumed cycle downloaded Light Placer and Skyrim Souls RE again and left them in Downloads (2026-09-26).
        self.set_rules({"delete_archive": True})
        asset = zip_archive(self.downloads / "tool-2.0.zip", {"SKSE/Plugins/tool.ini": "x"})
        tool = {"old": "", "name": "Tool", "version": "2.0", "source": "github", "repo": "owner/tool", "asset": "tool-*.zip",
                "sha256": hashlib.sha256(asset.read_bytes()).hexdigest()}
        with mock.patch.object(modops, "fetch_github", lambda *a: asset):
            code, rep, _ = self.run_list([tool])
        self.assertEqual((code, rep["entries"][0]["status"], asset.exists()), (0, "PASS", False))
        with mock.patch.object(modops, "fetch_github", side_effect=AssertionError("fetched again")):
            code, rep, _ = self.run_list([tool])
        self.assertEqual((code, rep["entries"][0]["status"], rep["entries"][0]["detail"]), (0, "PASS", "installed earlier in this cycle"))
        self.assertEqual(list(self.downloads.glob("tool-*")), [])
        with mock.patch.object(modops, "fetch_github", lambda *a: zip_archive(self.downloads / "tool-2.0.zip", {"a": "b"})):
            code, rep, stage = self.run_list([tool | {"sha256": "0" * 64}])  # another pin: fetched and compared as before
        self.assertEqual(rep["entries"][0]["status"], "NEEDS_HUMAN")

    def test_github_rate_limit_defers_the_list(self):
        tool = {"old": "", "name": "Tool 2.0", "version": "2.0", "source": "github", "repo": "owner/tool", "asset": "tool-*.7z"}
        with mock.patch.object(modops, "http_open", FakeHttp({}, rate_limited=True)):
            code, rep, stage = self.run_list([tool, AMR])
        self.assertEqual((code, stage["status"]), (4, "DEFER"))
        self.assertEqual([e["status"] for e in rep["entries"]], ["DEFER", "PASS"])
        self.assertEqual([f["code"] for f in stage["findings"] if f.get("escalate")], ["RATE_LIMIT"])

    def test_rollback_failure_stops_the_list(self):
        def broken(ns):
            raise modops.ModopsError("ROLLBACK_FAILED", "old folder could not be put back", "ROLLBACK_FAILED")

        zip_archive(self.downloads / "TrueHUD-62775-1-1-10-1788000000.zip", {"TrueHUD.esp": "new"})
        with mock.patch.object(modops, "cmd_install", broken):
            code, rep, stage = self.run_list([AMR, TRUEHUD])
        self.assertEqual((code, stage["status"]), (5, "ROLLBACK_FAILED"))
        self.assertEqual([e["status"] for e in rep["entries"]], ["ROLLBACK_FAILED", "NOT_ATTEMPTED"])
        self.assertTrue(self.amr.exists())

    def test_clear_paths_runs_only_for_the_changed_mod(self):
        cache = self.mo2 / "overwrite" / "ShaderCache"
        cache.mkdir(parents=True)
        (cache / "a.bin").write_bytes(b"x")
        self.set_rules({"clear_paths": [{"mod_glob": "Community Shaders*", "path": "overwrite/ShaderCache"}]})
        self.run_list([AMR])
        self.assertTrue(cache.exists())
        zip_archive(self.downloads / "Community Shaders 86492 1.9.1 2026-09-20T10-00Z.zip", {"SKSE/Plugins/cs.ini": "x"})
        code, rep, _ = self.run_list([{"old": "", "name": "Community Shaders 1.9.1", "mod_id": 86492, "version": "1.9.1"}])
        self.assertEqual((code, rep["entries"][0]["status"]), (0, "PASS"))
        self.assertFalse(cache.exists())


class FakeHttp:
    """Serves a GitHub release JSON and asset bytes; records requested URLs."""

    def __init__(self, assets, rate_limited=False):
        self.assets, self.rate_limited, self.urls = assets, rate_limited, []

    def __call__(self, request, timeout=None):
        url = request.full_url
        self.urls.append(url)
        if self.rate_limited:
            raise urllib.error.HTTPError(url, 403, "rate limited", {"X-RateLimit-Remaining": "0"}, io.BytesIO())
        if url.startswith("https://api.github.com/"):
            return io.BytesIO(json.dumps({"tag_name": "v2", "assets": [
                {"name": n, "browser_download_url": f"https://dl.example/{n}"} | ({"digest": d} if d else {})
                for n, (_, d) in self.assets.items()]}).encode())
        return io.BytesIO(self.assets[url.rsplit("/", 1)[1]][0])


class FetchGithubTests(unittest.TestCase):
    DATA = b"release bytes"
    GOOD = hashlib.sha256(DATA).hexdigest()

    def fetch(self, assets, sha=None, rate_limited=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        with mock.patch.object(modops, "http_open", FakeHttp(assets, rate_limited)):
            code = run(["fetch-github", "--repo", "owner/tool", "--asset", "tool-*.7z", "--out", str(out)] + (["--sha256", sha] if sha else []))
        return code, sorted(p.name for p in out.iterdir())

    def test_digest_match(self):
        self.assertEqual(self.fetch({"tool-2.7z": (self.DATA, "sha256:" + self.GOOD), "notes.txt": (b"", None)}), (0, ["tool-2.7z"]))

    def test_digest_mismatch_leaves_no_file(self):
        self.assertEqual(self.fetch({"tool-2.7z": (b"tampered", "sha256:" + self.GOOD)}), (1, []))

    def test_no_digest_and_no_pin_needs_human(self):
        self.assertEqual(self.fetch({"tool-2.7z": (self.DATA, None)}), (3, []))

    def test_pin_match_and_pin_disagreeing_with_digest(self):
        self.assertEqual(self.fetch({"tool-2.7z": (self.DATA, None)}, sha=self.GOOD), (0, ["tool-2.7z"]))
        self.assertEqual(self.fetch({"tool-2.7z": (self.DATA, "sha256:" + "0" * 64)}, sha=self.GOOD), (1, []))

    def test_two_matching_assets_fail(self):
        self.assertEqual(self.fetch({"tool-2.7z": (self.DATA, None), "tool-2-debug.7z": (self.DATA, None)}, sha=self.GOOD), (1, []))

    def test_rate_limit_defers(self):
        self.assertEqual(self.fetch({}, rate_limited=True), (4, []))

    def test_token_goes_only_to_the_api_host(self):
        fake = FakeHttp({"tool-2.7z": (self.DATA, "sha256:" + self.GOOD)})
        sent = []

        def recording(request, timeout=None):
            sent.append((request.full_url, request.get_header("Authorization")))
            return fake(request, timeout)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(modops, "http_open", recording), \
                mock.patch.dict(modops.os.environ, {"GITHUB_TOKEN": "test-token"}):
            self.assertEqual(run(["fetch-github", "--repo", "owner/tool", "--asset", "tool-*.7z", "--out", tmp]), 0)
        self.assertEqual(sent, [("https://api.github.com/repos/owner/tool/releases/latest", "Bearer test-token"),
                                ("https://dl.example/tool-2.7z", None)])


class NexusCheckTests(unittest.TestCase):
    def test_newer_is_decided_by_installed_file_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, meta={"AMR 1.5.4": {"modid": 191697, "version": "1.5.4", "fileid": 100},
                                      "Old Style": {"modid": 5, "version": "1.0"}})
            files = {191697: [{"fileId": 100, "name": "AMR", "version": "1", "date": 1000, "category": "MAIN", "description": ""},
                              {"fileId": 101, "name": "AMR", "version": "1", "date": 2000, "category": "MAIN", "description": ""}],
                     5: [{"fileId": 7, "name": "Old", "version": "1.1", "date": 5, "category": "MAIN", "description": ""}]}

            def fake_query(query):
                ids = [int(x) for x in __import__("re").findall(r"modId: (\d+)", query)]
                return {f"m{j}": files[mid] for j, mid in enumerate(ids)}

            out = Path(tmp) / "rows.json"
            with mock.patch.object(modops, "nexus_query", fake_query), mock.patch.object(modops.time, "sleep"):
                self.assertEqual(run(["--mo2", str(mo2), "nexus-check", "--json", str(out)]), 0)
            rows = {r["mod"]: r for r in json.loads(out.read_text(encoding="utf-8"))}
            self.assertEqual((rows["AMR 1.5.4"]["newer"], rows["AMR 1.5.4"]["basis"]), (True, "fileid"))  # "1" < "1.5.4" by version text
            self.assertEqual((rows["Old Style"]["newer"], rows["Old Style"]["basis"]), (True, "version"))
            files[191697].pop()
            with mock.patch.object(modops, "nexus_query", fake_query), mock.patch.object(modops.time, "sleep"):
                run(["--mo2", str(mo2), "nexus-check", "--json", str(out)])
            self.assertFalse({r["mod"]: r for r in json.loads(out.read_text(encoding="utf-8"))}["AMR 1.5.4"]["newer"])


if __name__ == "__main__":
    unittest.main()
