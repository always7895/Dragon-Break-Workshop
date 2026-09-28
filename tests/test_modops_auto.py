import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import make_mo2, modops, run  # noqa: E402


def f(fid, name, version, date, category="MAIN"):
    return {"fileId": fid, "name": name, "version": version, "date": date, "category": category}


class PickUpdateTests(unittest.TestCase):
    def test_same_file_line_wins_over_newer_other_lines(self):
        every = [f(1, "Mod 4K", "1.0", 10), f(2, "Mod 2K", "1.1", 30), f(3, "Mod 4K", "1.1", 20), f(4, "Mod Patch", "1", 40, "OPTIONAL")]
        self.assertEqual(modops.pick_update(every, "1", "1.0")[0]["fileId"], 3)

    def test_installed_file_archived_still_found(self):
        every = [f(1, "Mod v1.0", "1.0", 10, "OLD_VERSION"), f(5, "Mod v1.2", "1.2", 50)]
        self.assertEqual(modops.pick_update(every, "1", "1.0"), (every[1], "same file line"))

    def test_known_file_without_same_line_successor(self):
        every = [f(1, "Mod SE", "1.0", 10), f(2, "Mod AE Edition", "1.1", 20)]
        # the installed file is still listed as current: a new edition beside it is not an update of it
        self.assertEqual(modops.pick_update(every, "1", "1.0"), (None, "current"))
        every[0]["category"] = "OLD_VERSION"  # retired by the author: its successor has another name
        self.assertEqual(modops.pick_update(every, "1", "1.0"), (None, "ambiguous"))
        self.assertEqual(modops.pick_update([f(1, "Mod", "1.0", 10)], "1", "1.0"), (None, "current"))

    def test_numbers_that_name_a_product_keep_file_lines_apart(self):
        saves = [f(1, "10 min. between saves", "4", 10, "OPTIONAL"), f(2, "15 min. between saves", "ANY", 20, "OPTIONAL")]
        self.assertEqual(modops.pick_update(saves, "1", "4"), (None, "current"))
        styles = [f(1, "Nordic UI bars Style 2", "1.1", 10, "OPTIONAL"), f(2, "Nordic UI bars Style 1", "1.1", 20, "OPTIONAL")]
        self.assertEqual(modops.pick_update(styles, "1", "1.1"), (None, "current"))

    def test_unknown_file_follows_the_folder_name(self):
        # the page's newest MAIN file is a different product than the installed edition or config
        eyes = [f(1, "The Eyes of Beauty SSE - Elves Edition", "1.2", 10), f(2, "The Eyes of Beauty SSE", "1.2.1", 20)]
        self.assertEqual(modops.pick_update(eyes, "", "1.2.0.0", "The Eyes of Beauty SSE - Elves"), (None, "ambiguous"))
        ppcgt = [f(1, "PPCGT - No Crime Teleport RE Config", "1.0.8", 10, "OPTIONAL"), f(2, "PlayerPayCrimeGold Tweak", "1.0.8", 20)]
        self.assertEqual(modops.pick_update(ppcgt, "", "1.0.5", "PPCGT No Crime Teleport RE Config 1.0.5")[0]["fileId"], 1)
        comap = [f(1, "CoMAP", "4.5.0", 10)]
        self.assertEqual(modops.pick_update(comap, "", "2.2.2", "MapMarkerFramework 2.2.2 (CoMAP DLL)"), (None, "ambiguous"))
        # words written together in the folder still match ("LeveledList" in "Leveled List")
        llcf = [f(1, "Leveled List Crash Fix", "2.0.0", 10, "OLD_VERSION"), f(2, "Leveled List Crash Fix", "2.0.1", 20)]
        self.assertEqual(modops.pick_update(llcf, "", "2.0.0", "LeveledList Crash Fix 2.0.0"), (llcf[1], "folder name file line"))
        self.assertEqual(modops.pick_update(llcf, "", "", "LeveledList Crash Fix")[1], "current")  # no version, no file: never guess

    def test_tied_lines_are_ambiguous(self):
        every = [f(1, "Better Jumping NG SE", "1.9.5", 10), f(2, "Better Jumping NG AE", "1.9.5", 20)]
        self.assertEqual(modops.pick_update(every, "", "1.9.3", "Better Jumping NG 1.9.3"), (None, "ambiguous"))

    def test_update_list_rows(self):
        rows = [{"mod": "Mod 1.0", "nexus_id": 7, "installed": "1.0", "update_basis": "same file line",
                 "update": {"fileId": 2, "name": "Mod", "version": "1.2", "category": "MAIN"}},
                {"mod": "Other", "nexus_id": 8, "installed": "1", "update_basis": "ambiguous", "update": None}]
        items = modops.update_list(rows)
        self.assertEqual([(i["old"], i["mod_id"], i["file_id"], i["version"]) for i in items], [("Mod 1.0", 7, 2, "1.2")])
        modops.validate_list(items)
        twice = rows[:1] + [dict(rows[0], mod="Mod copy")]
        self.assertEqual(modops.update_list(twice), [])  # two mods picking one file: neither is guessed


def u(old, new):
    return {"old_file_id": old, "new_file_id": new}


class UpdateChainTests(unittest.TestCase):
    # Accurate Projectile Collision: the installed 2.0.0 was retired and renamed "Latest Version" 2.0.1
    APC = [f(790842, "Accurate Projectile Collision - Version 1.0.1", "1.0.1", 10, "OLD_VERSION"),
           f(791424, "Accurate Projectile Collision - Version 2.0.0", "2.0.0", 20, "OLD_VERSION"),
           f(799399, "Accurate Projectile Collision - Latest Version", "2.0.1", 30)]
    APC_UPDATES = [u(790595, 790842), u(790842, 791424), u(791424, 799399)]

    def test_chain_follows_one_declared_line(self):
        self.assertEqual(modops.update_chain(self.APC_UPDATES, "790842"), [791424, 799399])
        self.assertEqual(modops.update_chain(self.APC_UPDATES, 799399), [])
        self.assertEqual(modops.update_chain([u(1, 2), u(2, 3), u(2, 4)], 1), [])  # a fork anywhere: nothing is declared
        self.assertEqual(modops.update_chain([u(1, 2), u(2, 1)], 1), [])  # a loop
        self.assertEqual(modops.update_chain([u("1", 2), None, u(1, True)], 1), [])  # malformed entries are ignored
        self.assertEqual(modops.update_chain({"1": 2}, 1), [])
        self.assertEqual(modops.update_chain(self.APC_UPDATES, "x"), [])

    def test_chain_successor_must_be_current_newer_and_not_lower(self):
        mine = self.APC[1]
        self.assertEqual(modops.chain_successor(self.APC, mine, self.APC_UPDATES), self.APC[2])
        archived = self.APC[:2] + [dict(self.APC[2], category="ARCHIVED")]
        self.assertIsNone(modops.chain_successor(archived, mine, self.APC_UPDATES))
        lower = self.APC[:2] + [dict(self.APC[2], version="1.9")]
        self.assertIsNone(modops.chain_successor(lower, mine, self.APC_UPDATES))
        self.assertIsNone(modops.chain_successor(self.APC[:2], mine, self.APC_UPDATES))  # the chain's end is not listed

    def nexus_check(self, key, v1, rules=None):
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = make_mo2(tmp, meta={"Accurate Projectile Collision 2.0.0": {"modid": 188551, "version": "2.0.0", "fileid": 791424}})
            files = [dict(x, description="") for x in self.APC]
            out, lst = Path(tmp) / "rows.json", Path(tmp) / "list.json"
            extra = []
            if rules is not None:
                (Path(tmp) / "rules.json").write_text(json.dumps(dict(rules, schema="modops.rules.v1")), encoding="utf-8")
                extra = ["--rules", str(Path(tmp) / "rules.json")]
            with mock.patch.object(modops, "nexus_query", lambda q: {"m0": files}), mock.patch.object(modops.time, "sleep"), \
                    mock.patch.object(modops, "nexus_api_key", lambda: key), mock.patch.object(modops, "nexus_v1", v1), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run(["--mo2", str(mo2), *extra, "nexus-check", "--json", str(out), "--list-out", str(lst)]), 0)
            return json.loads(out.read_text(encoding="utf-8"))[0], json.loads(lst.read_text(encoding="utf-8"))

    def test_a_mod_held_by_keep_disabled_stays_out_of_the_download_list(self):
        # Review 2026-09-27: without --enabled-only the list carried the owner-held Nordic UI Clean Start Menu update.
        v1 = lambda path, key: {"files": [], "file_updates": self.APC_UPDATES}
        held = {"keep_disabled": [{"mod_glob": "Accurate Projectile*", "reason": "owner holds it"}]}
        row, items = self.nexus_check("k" * 20, v1, held)
        self.assertEqual((row["update"]["fileId"], items), (799399, []))  # still reported, not listed
        dll_only = {"keep_disabled": [{"dll": "AccurateProjectileCollision.dll", "reason": "refused"}]}
        self.assertEqual(len(self.nexus_check("k" * 20, v1, dll_only)[1]), 1)  # a DLL rule does not hold the mod's updates

    def test_nexus_check_follows_the_chain_of_a_retired_file(self):
        calls = []

        def v1(path, key):
            calls.append((path, key))
            return {"files": [], "file_updates": self.APC_UPDATES}
        row, items = self.nexus_check("k" * 20, v1)
        self.assertEqual((row["update"]["fileId"], row["update_basis"]), (799399, "author update chain"))
        self.assertEqual([(i["old"], i["file_id"], i["version"]) for i in items], [("Accurate Projectile Collision 2.0.0", 799399, "2.0.1")])
        self.assertEqual(calls, [("games/skyrimspecialedition/mods/188551/files.json", "k" * 20)])

    def test_nexus_check_without_key_or_answer_stays_ambiguous(self):
        def never(path, key):
            raise AssertionError("no key, no request")
        row, items = self.nexus_check(None, never)
        self.assertEqual((row["update"], row["update_basis"], items), (None, "ambiguous", []))

        def failing(path, key):
            raise modops.ModopsError("NEXUS_V1_HTTP", f"{path}: HTTP 503")
        row, items = self.nexus_check("k" * 20, failing)
        self.assertEqual((row["update"], row["update_basis"], items), (None, "ambiguous", []))

    def test_api_key_sources(self):
        with mock.patch.dict(modops.os.environ, {"MODOPS_NO_NEXUS_KEY": "1", "NEXUS_API_KEY": "env-key"}):
            self.assertIsNone(modops.nexus_api_key())
        with mock.patch.dict(modops.os.environ, {"MODOPS_NO_NEXUS_KEY": "", "NEXUS_API_KEY": " env-key "}):
            self.assertEqual(modops.nexus_api_key(), "env-key")

    def test_v1_requests_never_follow_a_redirect(self):
        self.assertIsNone(modops._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/"))


class GithubCheckTests(unittest.TestCase):
    META = {"url": "https://github.com/powerof3/GrabAndThrow/releases/tag/v3.0.0", "installationfile": "po3-GrabAndThrow-v3.0.0.7z"}

    def release(self, tag, *names, digest=True):
        return {"tag_name": tag, "assets": [{"name": n, "digest": "sha256:" + "a" * 64 if digest else None} for n in names]}

    def test_newer_release_gives_a_verified_entry(self):
        entry, why = modops.github_update_entry("Grab And Throw 3.0.0 1.7.99+", self.META,
                                                self.release("v3.1.0", "po3-GrabAndThrow-v3.1.0.7z", "po3-GrabAndThrow-v3.1.0-pdb.7z"))
        self.assertEqual(why, "newer release")
        self.assertEqual((entry["name"], entry["tag"], entry["asset"], entry["version"]),
                         ("Grab And Throw 1.7.99+", "v3.1.0", "po3-GrabAndThrow-v3.1.0.7z", "3.1.0"))
        # a renamed release asset: the version becomes a wildcard, and it still has to match exactly one asset
        entry, _ = modops.github_update_entry("G", self.META, self.release("v3.1.0", "po3-GrabAndThrow-v3.1.0-final.7z"))
        self.assertEqual(entry["asset"], "po3-GrabAndThrow-v*.7z")
        modops.validate_list([entry])

    def test_unclear_releases_are_left_out(self):
        self.assertEqual(modops.github_update_entry("G", self.META, self.release("v3.0.0", "po3-GrabAndThrow-v3.0.0.7z")), (None, "current"))
        self.assertEqual(modops.github_update_entry("G", self.META, self.release("v2.9.0", "x.7z")), (None, "current"))
        entry, why = modops.github_update_entry("G", self.META, self.release("v3.1.0", "GrabAndThrow.zip"))
        self.assertEqual((entry, why), (None, "0 assets of v3.1.0 match po3-GrabAndThrow-v*.7z"))
        entry, why = modops.github_update_entry("G", self.META, self.release("v3.1.0", "po3-GrabAndThrow-v3.1.0.7z", digest=False))
        self.assertIsNone(entry)
        self.assertIn("no published digest", why)


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "auto"
        self.mo2 = self.tmp / "MO2"
        self.cycles = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def auto(self, updates, github=None, nexus_error=None, argv=()):
        def nexus_check(args):
            self.nexus_args = args
            if nexus_error:
                raise nexus_error
            Path(args.list_out).write_text(json.dumps(updates), encoding="utf-8")
            Path(args.json).write_text("[]", encoding="utf-8")

        hw = {"gpu": {"name": "GPU", "vram_gib": 24.0}, "ram_gib": 64.0, "display": {"width": 1, "height": 1, "refresh_hz": 240}, "tier": "ultra"}
        with mock.patch.object(modops, "hardware_profile", return_value=hw), mock.patch.object(modops, "read_gpus", return_value=[]), \
                mock.patch.object(modops, "read_display", return_value={}), mock.patch.object(modops, "read_memory_bytes", return_value=0), \
                mock.patch.object(modops, "read_cpu", return_value={}), mock.patch.object(modops, "cmd_settings_check"), \
                mock.patch.object(modops, "cmd_nexus_check", nexus_check), mock.patch.object(modops, "github_check", github or (lambda a: [])), \
                mock.patch.object(modops, "cmd_update_cycle", lambda a: self.cycles.append(a)), contextlib.redirect_stdout(io.StringIO()) as out:
            code = run([*argv, "--mo2", str(self.mo2), "auto", "--evidence", str(self.root), "--qa-profile", "QA", "--formal-profile", "Formal"])
        return code, out.getvalue()

    def test_auto_passes_its_rules_to_nexus_check(self):
        # Review 2026-09-27: nexus-check filters held mods with the rules; auto --rules must reach it.
        rules = self.tmp / "rules.json"
        rules.write_text(json.dumps({"schema": "modops.rules.v1"}), encoding="utf-8")
        self.auto([], argv=("--rules", str(rules)))
        self.assertEqual(self.nexus_args.rules, str(rules))

    def test_github_rate_limit_does_not_hold_back_nexus_updates(self):
        def limited(args):
            raise modops.ModopsError("RATE_LIMIT", "GitHub API rate limit reached", "DEFER")

        self.auto([{"old": "A", "name": "A", "mod_id": 1, "version": "2"}], github=limited)
        self.assertEqual(len(self.cycles), 1)
        self.assertEqual([i["old"] for i in json.loads(Path(self.cycles[0].list).read_text(encoding="utf-8"))], ["A"])

    def test_a_failed_check_leaves_no_run_folder(self):
        code, _ = self.auto([], nexus_error=modops.ModopsError("NEXUS_HTTP", "down"))
        self.assertEqual((code, self.cycles, list(self.root.iterdir())), (1, [], []))

    def test_up_to_date_leaves_nothing(self):
        code, out = self.auto([])
        self.assertEqual((code, self.cycles, list(self.root.iterdir())), (0, [], []))
        self.assertIn("UP_TO_DATE", out)

    def test_updates_start_a_cycle_then_resume_it(self):
        code, _ = self.auto([{"old": "A", "name": "A", "mod_id": 1, "version": "2"}])
        self.assertEqual(len(self.cycles), 1)
        started = self.cycles[0]
        self.assertEqual((started.qa_profile, started.formal_profile, started.resume), ("QA", "Formal", None))
        run_dir = Path(started.evidence)
        self.assertTrue((run_dir / "hardware.json").is_file() and Path(started.list).is_file())
        started_with = {"mo2": str(self.mo2), "qa_profile": "QA", "formal_profile": "Formal"}
        (run_dir / "cycle.json").write_text(json.dumps({"schema": "modops.update-cycle.v1", "overall": "NEEDS_HUMAN", "stages": [],
                                                        "args": started_with}), encoding="utf-8")
        self.auto([])
        self.assertEqual(self.cycles[1].resume, str(run_dir / "cycle.json"))
        (run_dir / "cycle.json").write_text(json.dumps({"schema": "modops.update-cycle.v1", "overall": "PASS", "stages": [], "args": {}}),
                                            encoding="utf-8")
        self.auto([])
        self.assertEqual(len(self.cycles), 2)  # finished run: a fresh check, which found nothing

    def test_a_cycle_of_another_instance_is_not_resumed(self):
        # Review 2026-09-28: after switching the MO2 instance or profiles, auto resumed the old cycle, which kept its own
        # MO2 root and profiles and so changed the other instance.
        run_dir = self.root / "20260928T000000Z"
        run_dir.mkdir(parents=True)
        for other in ({"mo2": str(self.tmp / "Other MO2"), "qa_profile": "QA", "formal_profile": "Formal"},
                      {"mo2": str(self.mo2), "qa_profile": "Other QA", "formal_profile": "Formal"}):
            (run_dir / "cycle.json").write_text(json.dumps({"schema": "modops.update-cycle.v1", "overall": "NEEDS_HUMAN", "stages": [],
                                                            "args": other}), encoding="utf-8")
            code, _ = self.auto([])
            self.assertEqual((code, self.cycles), (1, []), other)

    def test_open_downloads_opens_each_nexus_page_once(self):
        run_dir = self.root / "20260926T000000Z"
        run_dir.mkdir(parents=True)
        url = "https://www.nexusmods.com/skyrimspecialedition/mods/1?tab=files&file_id=2"
        human = [{"code": "NEXUS_DOWNLOAD", "url": url}, {"code": "NEXUS_DOWNLOAD", "url": url},
                 {"code": "NEXUS_DOWNLOAD", "url": "https://example.invalid/x"}, {"code": "CONFIG_CONFLICT", "text": "x"}]
        (run_dir / "cycle.json").write_text(json.dumps({"schema": "modops.update-cycle.v1", "overall": "NEEDS_HUMAN", "stages": [],
                                                        "args": {}, "human_actions": human}), encoding="utf-8")
        import webbrowser
        with mock.patch.object(webbrowser, "open") as opened, mock.patch.object(modops.time, "sleep"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(run(["open-downloads", "--evidence", str(self.root)]), 0)
        self.assertEqual([c.args[0] for c in opened.call_args_list], [url])  # never a non-Nexus address
        self.assertIn("1 download pages opened", out.getvalue())

    def test_open_downloads_skips_files_already_downloaded(self):
        run_dir = self.root / "20260926T000000Z"
        downloads = self.tmp / "Downloads"
        run_dir.mkdir(parents=True)
        downloads.mkdir()
        items = [{"old": "A 1.0", "name": "A", "source": "nexus", "mod_id": 11, "file_id": 101, "version": "1.1"},
                 {"old": "B 2.0", "name": "B", "source": "nexus", "mod_id": 22, "file_id": 202, "version": "2.1"}]
        (run_dir / "download-list.json").write_text(json.dumps(items), encoding="utf-8")
        (downloads / "A-11-1-1-1700000000.7z").write_bytes(b"x")
        (downloads / "B-22-2-0-1600000000.7z").write_bytes(b"x")  # an older download of B does not count
        urls = [modops.nexus_file_url(m, f) for m, f in ((11, 101), (22, 202))]
        (run_dir / "cycle.json").write_text(json.dumps({
            "schema": "modops.update-cycle.v1", "overall": "NEEDS_HUMAN", "stages": [],
            "args": {"list": str(run_dir / "download-list.json"), "downloads": [str(downloads)]},
            "human_actions": [{"code": "NEXUS_DOWNLOAD", "url": u} for u in urls]}), encoding="utf-8")
        import webbrowser
        listed = {11: [{"fileId": 101, "version": "1.1", "file_name": None}], 22: [{"fileId": 202, "version": "2.1", "file_name": None}]}

        def open_downloads():
            with mock.patch.object(webbrowser, "open") as opened, mock.patch.object(modops.time, "sleep"), \
                    mock.patch.object(modops, "nexus_files_of", lambda items: listed), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(run(["open-downloads", "--evidence", str(self.root)]), 0)
            return [c.args[0] for c in opened.call_args_list], out.getvalue()
        opened, out = open_downloads()
        self.assertEqual(opened, [urls[1]])
        self.assertIn("downloaded: A 1.1 (A-11-1-1-1700000000.7z)", out)
        (downloads / "B-22-2-1-1700000000.7z").write_bytes(b"x")
        opened, out = open_downloads()
        self.assertEqual(opened, [])
        self.assertIn("all 2 files are downloaded", out)
        (run_dir / "download-list.json").write_text("{broken", encoding="utf-8")  # a damaged list: a stated error, nothing opened
        with mock.patch.object(webbrowser, "open") as opened, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(run(["open-downloads", "--evidence", str(self.root)]), 0)
        self.assertEqual(opened.call_count, 0)

    def test_next_resumes_an_auto_cycle_with_auto(self):
        run_dir = self.root / "20260926T000000Z"
        run_dir.mkdir(parents=True)
        (run_dir / "cycle.json").write_text(json.dumps({"schema": "modops.update-cycle.v1", "overall": "DEFER", "stages": [], "args": {}}),
                                            encoding="utf-8")
        for evidence, want in ((self.root, " auto"), (self.tmp / "elsewhere", "update-cycle --resume")):
            with mock.patch.object(modops, "AUTO_EVIDENCE", evidence), contextlib.redirect_stdout(io.StringIO()) as out:
                run(["next", "--cycle", str(run_dir / "cycle.json")])
            self.assertIn(want, out.getvalue())

    def test_next_without_cycle_points_to_auto(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            run(["next"])
        self.assertIn(" auto", out.getvalue())


if __name__ == "__main__":
    unittest.main()
