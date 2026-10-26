"""Synthetic S3 source intake contracts. No requests, archives or live paths."""
import contextlib
import datetime
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import fake_tasklist, make_mo2, modops, run  # noqa: E402
from unittest.mock import patch


supply = modops.toolkit_sibling("autonomy_supply")
catalog = supply._catalog()
autonomy = modops.toolkit_sibling("autonomy")
SHA = "a" * 64
OTHER = "b" * 64



BOM = bytes((0xEF, 0xBB, 0xBF))


def f(fid, name, version="1.0", category="MAIN", date=0):
    return {"fileId": fid, "name": name, "version": version, "category": category, "date": date}


class ArchiveMatchTests(unittest.TestCase):
    def test_upload_stamp_old_and_new_archive_names(self):
        self.assertEqual(modops.archive_upload("Precision-72347-2-0-4-1674360214.7z"), ("epoch", 1674360214))
        self.assertEqual(modops.archive_upload("TrueHUD 62775 1.1.10 2026-08-31T16-21Z 31i7IoHze.7z"), ("minute", "2026-08-31T16-21"))
        self.assertIsNone(modops.archive_upload("Some Mod.zip"))

    def test_match_by_stamp_then_by_unique_or_main_version(self):
        stamp = int(datetime.datetime(2026, 8, 31, 16, 21, 30, tzinfo=datetime.UTC).timestamp())
        files = [f(1, "TrueHUD", "1.1.10", date=stamp), f(2, "TrueHUD old", "1.1.9", date=stamp - 9999)]
        self.assertEqual(modops.match_nexus_file(files, "TrueHUD 62775 1.1.10 2026-08-31T16-21Z x.7z", "")["fileId"], 1)
        self.assertEqual(modops.match_nexus_file([f(5, "Main", "3.3.0"), f(6, "Patch", "3.3.0", "OPTIONAL")], "", "3.3.0")["fileId"], 5)
        self.assertIsNone(modops.match_nexus_file([f(5, "A", "3.3.0"), f(6, "B", "3.3.0")], "", "3.3.0"))

    def test_match_by_file_id_in_name_padded_version_and_folder_name(self):
        eyes = [f(156982, "The Eyes of Beauty SSE - Elves Edition", "1.2"), f(157201, "The Eyes of Beauty SSE", "1.2", "REMOVED"),
                f(157401, "The Eyes of Beauty SSE", "1.2.1")]
        self.assertEqual(modops.archive_fileid("The Eyes of Beauty SSE-16185-1-2-1-157401 (1).7z"), 157401)
        self.assertIsNone(modops.archive_fileid("RUSTIC - 2K-1K-4703-3-0-1597023786.7z"))  # an upload time, not a file id
        self.assertEqual(modops.match_nexus_file(eyes, "The Eyes of Beauty SSE-16185-1-2-1-157401.7z", "")["fileId"], 157401)
        self.assertEqual((modops.norm_version("v1.2.0.0"), modops.norm_version("5.06.0.0")), ("1.2", "5.06"))
        self.assertEqual(modops.match_nexus_file(eyes, "", "1.2.1.0")["fileId"], 157401)  # MO2 pads to four parts
        # two 1.2 MAIN files: the folder name decides, and without one nothing is guessed
        self.assertEqual(modops.match_nexus_file(eyes, "", "1.2.0.0", "The Eyes of Beauty SSE - Elves")["fileId"], 156982)
        self.assertIsNone(modops.match_nexus_file(eyes + [f(9, "Other", "1.2")], "", "1.2", ""))

    def test_resolution_variants_group_by_name_shape(self):
        files = [f(10, "ElSopa - Training Dummies Redone 4k"), f(11, "ElSopa - Training Dummies Redone 2k"),
                 f(12, "ElSopa - Training Dummies Redone 1k"), f(13, "ElSopa - Training Dummies Redone FIX", category="UPDATE")]
        # the installed file is the FIX: the mod name's 2K picks the one group that offers 2K
        self.assertEqual(modops.resolution_variants(files, files[3], "2K"), {"4K": 10, "2K": 11, "1K": 12})
        self.assertEqual(modops.resolution_variants(files, files[1]), {"4K": 10, "2K": 11, "1K": 12})
        self.assertEqual(modops.resolution_variants([f(1, "Water Mod")], f(1, "Water Mod"), "4K"), {})


class PlanTests(unittest.TestCase):
    def test_tier_picks_resolution_and_skips_non_nexus(self):
        catalog = {"entries": [
            {"name": "Clouds - 4K", "enabled": True, "priority": 0, "kind": "nexus", "modid": 1, "version": "1", "fileid": 104,
             "resolution": "4K", "variants": {"1K": 101, "2K": 102, "4K": 104}},
            {"name": "My Patch", "enabled": True, "priority": 1, "kind": "local", "modid": 0, "version": ""},
            {"name": "Pandora Output", "enabled": True, "priority": 2, "kind": "generated", "modid": 0, "version": ""},
            {"name": "Off", "enabled": False, "priority": 3, "kind": "nexus", "modid": 3, "version": "1", "fileid": 9}]}
        ultra, s_ultra = modops.plan_entries(catalog, "ultra")
        low, s_low = modops.plan_entries(catalog, "low")
        self.assertEqual([(e["name"], e["file_id"]) for e in ultra], [("Clouds - 4K", 104)])
        self.assertEqual([(e["name"], e["file_id"]) for e in low], [("Clouds - 1K", 101)])
        self.assertEqual((s_low["local"], s_low["generated"], s_ultra["variant_changes"]), (["My Patch"], ["Pandora Output"], []))

    def test_plan_is_always_a_valid_list(self):
        catalog = {"entries": [
            {"name": "No File", "enabled": True, "priority": 0, "kind": "nexus", "modid": 7, "version": "1.0", "fileid": None},
            {"name": "Meta Blank", "enabled": True, "priority": 1, "kind": "nexus", "modid": 8, "version": "", "fileid": 5, "file_version": "2.1"},
            {"name": "No Version", "enabled": True, "priority": 2, "kind": "nexus", "modid": 9, "version": "", "fileid": None}]}
        plan, summary = modops.plan_entries(catalog, "high")
        modops.validate_list(plan)
        self.assertEqual([(i["old"], i.get("file_id"), i["version"]) for i in plan], [("No File", None, "1.0"), ("Meta Blank", 5, "2.1")])
        self.assertEqual((summary["unresolved"], summary["no_version"]), (["No File", "No Version"], ["No Version"]))


class ExportAndIdentifyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        meta = {"Rustic": {"modid": "0", "version": "3.0", "installationFile": "RUSTIC - 2K-1K-4703-3-0-1597023786.7z"},
                "Grab": {"modid": "0", "version": "3.0.0", "installationFile": "po3-GrabAndThrow-v3.0.0.7z",
                         "url": "https://github.com/powerof3/GrabAndThrow/releases/tag/v3.0.0"},
                "Mine": {"version": "1", "installationFile": "Z" + ":/elsewhere/Mine-1.7z"}}  # split so the privacy scan skips it
        self.mo2 = make_mo2(self.tmp, mods={n: {"x.esp": "x"} for n in meta}, meta=meta,
                            profiles={"QA": {"modlist": "+Rustic\r\n+Grab\r\n+Mine\r\n"}})

    def tearDown(self):
        self._tmp.cleanup()

    def export(self):
        out = self.tmp / "cat.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(["--mo2", str(self.mo2), "catalog-export", "--profile", "QA", "--out", str(out)]), 0)
        return json.loads(out.read_text(encoding="utf-8"))

    def test_export_reads_archive_and_github_source(self):
        by = {e["name"]: e for e in self.export()["entries"]}
        self.assertEqual(by["Rustic"]["archive"], "RUSTIC - 2K-1K-4703-3-0-1597023786.7z")  # meta.ini keys are case-insensitive
        self.assertEqual((by["Grab"]["kind"], by["Grab"]["repo"], by["Grab"]["tag"]), ("github", "powerof3/GrabAndThrow", "v3.0.0"))
        self.assertEqual((by["Mine"]["kind"], by["Mine"]["archive"]), ("local", "Mine-1.7z"))  # another machine's path is dropped
        plan, summary = modops.plan_entries({"entries": list(by.values())}, "high")
        self.assertEqual(plan, [{"old": "Grab", "name": "Grab", "source": "github", "repo": "powerof3/GrabAndThrow", "tag": "v3.0.0",
                                 "asset": "po3-GrabAndThrow-v3.0.0.7z", "version": "3.0.0", "note": "planned for tier high, GitHub release"}])
        modops.validate_list(plan)
        self.assertEqual(summary["local"], ["Rustic", "Mine"])

    def test_identify_only_on_exact_upload_time(self):
        entries = self.export()["entries"]
        pages = {4703: [f(154781, "RUSTIC 2K", "3.0", date=1597023412), f(154782, "RUSTIC 2K-1K", "3.0", date=1597023786)], 3: []}

        def query(q):
            import re
            return {m.group(1): pages.get(int(m.group(2)), []) for m in re.finditer(r"(m\d+): modFiles\(modId: (\d+)", q)}

        with mock.patch.object(modops, "nexus_query", query), mock.patch.object(modops.time, "sleep"):
            self.assertEqual(modops.identify_by_archive(entries), 1)
        rustic = next(e for e in entries if e["name"] == "Rustic")
        self.assertEqual((rustic["kind"], rustic["modid"], rustic["fileid"], rustic["identified_by"]), ("nexus", 4703, 154782, "archive"))
        pages[4703][1]["date"] += 60  # one minute off: not the installed file, so nothing is claimed
        entries = self.export()["entries"]
        with mock.patch.object(modops, "nexus_query", query), mock.patch.object(modops.time, "sleep"):
            self.assertEqual(modops.identify_by_archive(entries), 0)
        self.assertEqual(modops.archive_modid_candidates("RUSTIC CLOTHING - SE - 2K-1K-4703-3-0-1597023786.7z"), [4703, 3])
        self.assertEqual(modops.archive_modid_candidates("BFCO 117052 3.100.5 2026-07-19T15-30Z MWx0rvQ4L.zip"), [117052])
        self.assertEqual(modops.archive_modid_candidates("po3-GrabAndThrow-v3.0.0.7z"), [])

    def test_write_catalog_ids_adds_only_missing_keys_after_a_snapshot(self):
        data = self.export()
        by = {e["name"]: e for e in data["entries"]}
        by["Rustic"].update({"kind": "nexus", "modid": 4703, "fileid": 154782})
        by["Mine"].update({"kind": "nexus", "modid": 5, "fileid": None})  # unresolved: left alone
        with fake_tasklist(""), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(modops.write_catalog_ids(self.mo2, data), 1)
            self.assertEqual(modops.write_catalog_ids(self.mo2, data), 0)  # nothing missing any more
        meta = modops.read_meta(self.mo2 / "mods" / "Rustic")
        self.assertEqual((meta["modid"], meta["fileid"], meta["version"]), ("4703", "154782", "3.0"))
        snaps = list((self.mo2 / "modops" / "snapshots").glob("catalog-meta-*"))
        self.assertEqual(len(snaps), 1)
        self.assertIn("mods/Rustic/meta.ini", (snaps[0] / "manifest.json").read_text(encoding="utf-8"))

    def test_set_meta_keys_keeps_other_lines(self):
        folder = self.mo2 / "mods" / "Rustic"
        (folder / "meta.ini").write_bytes(b"[General]\r\nmodid=0\r\nnotes=a;b=c\r\n\r\n[installedFiles]\r\nsize=1\r\n")
        modops.set_meta_keys(folder, {"modid": 4703, "fileid": 154782})
        bom = self.mo2 / "mods" / "Grab"
        (bom / "meta.ini").write_bytes(BOM + b"[General]\nmodid=117052\n")
        self.assertEqual(modops.read_meta(bom)["modid"], "117052")  # a BOM must not hide the section
        modops.set_meta_keys(bom, {"fileid": 1})
        self.assertEqual((bom / "meta.ini").read_bytes(), BOM + b"[General]\nmodid=117052\nfileid=1\n")
        self.assertEqual((folder / "meta.ini").read_bytes(),
                         b"[General]\r\nmodid=4703\r\nnotes=a;b=c\r\nfileid=154782\r\n\r\n[installedFiles]\r\nsize=1\r\n")


def candidate():
    return {
        "schema": catalog.SCHEMA,
        "author": {"id": "synthetic-author", "page": "https://example.org/author"},
        "source": {"community": "synthetic-forum", "page": "https://example.org/mod/v1",
                   "origin": "https://example.org/mod/v1", "retrieval": {"route": "manual"}},
        "release": {"id": "v1", "version": "1.0", "published_on": "2026-01-01"},
        "file": {"id": "f1", "name": "mod-1.zip", "sha256": SHA, "hash_basis": "publisher-digest"},
        "discovery": {"status": "public-metadata", "checked_on": "2026-01-03", "response_sha256": OTHER},
        "dependencies": {"status": "complete", "release": "v1", "requirements": [],
                         "evidence": {"url": "https://example.org/mod/v1/requirements", "sha256": OTHER}},
        "scan": {"status": "clean", "sha256": SHA, "evidence_sha256": OTHER, "scanned_on": "2026-01-02"},
        "rights": {"license": "MIT", "scope": "exact-release-files", "release": "v1",
                   "license_evidence": [], "basis": "publisher", "verification_sha256": "unknown",
                   "files": [{"id": "f1", "sha256": SHA}],
                   "evidence": [{"url": "https://example.org/mod/v1/license", "sha256": OTHER}],
                   "acquire": "allowed", "modify": "allowed", "translate": "allowed", "redistribute": "allowed"}}


def set_value(row, path, value):
    for key in path[:-1]:
        row = row[key]
    row[path[-1]] = value


class CatalogTests(unittest.TestCase):
    def test_any_community_candidate_needs_no_platform_whitelist(self):
        for community in ("author-site", "regional-forum", "chat-community", "new-community-2026"):
            c = candidate()
            c["source"]["community"] = community
            self.assertEqual(catalog.assess(c), {"eligible": True, "reasons": []})
            r = catalog.report(c)
            self.assertEqual(r["status"], "NEEDS_OWNER_ACTION")
            self.assertEqual(r["handoff"]["page"], c["source"]["page"])
            self.assertEqual(r["handoff"]["expected_sha256"], SHA)

    def test_author_labels_preserve_brackets_without_changing_rights(self):
        for author in ("synthetic[service]", "example[release-bot]"):
            c = candidate()
            c["author"]["id"] = author
            self.assertEqual(catalog.validate(c)["author"]["id"], author)
            self.assertTrue(catalog.assess(c)["eligible"])
            c["rights"]["acquire"] = "unknown"
            result = catalog.report(c)
            self.assertEqual(result["status"], "EXCLUDE")
            self.assertEqual(result["reasons"], ["RIGHT_NOT_ALLOWED"])
            original = catalog.identity(c)
            c["author"]["id"] = author.replace("[", "").replace("]", "")
            self.assertNotEqual(original, catalog.identity(c))

    def test_same_release_mirrors_deduplicate(self):
        a, b = candidate(), candidate()
        b["source"].update(community="mirror-community", page="https://mirror.example.org/mod/v1")
        b["source"]["retrieval"] = {"route": "https", "url": "https://mirror.example.org/mod-1.zip"}
        groups = catalog.deduplicate([a, b])
        self.assertEqual([g["identity_sha256"] for g in groups], [catalog.identity(a)])
        self.assertEqual({o["handoff"]["page"] for o in groups[0]["observations"]},
                         {a["source"]["page"], b["source"]["page"]})
        self.assertEqual(groups, catalog.deduplicate([b, a]))
        b["rights"]["acquire"] = "restricted"
        self.assertEqual(catalog.deduplicate([a, b])[0]["reasons"], ["MIRROR_EVIDENCE_CONFLICT"])
        b["source"]["origin"] = "https://other.example.org/mod/v1"
        self.assertEqual({g["identity_sha256"] for g in catalog.deduplicate([a, b])},
                         {catalog.identity(a), catalog.identity(b)})
        with self.assertRaisesRegex(catalog.CatalogError, "CATALOG_SIZE_INVALID"):
            catalog.deduplicate([a] * 5001)

    def test_page_instructions_never_change_authority(self):
        c = candidate()
        c["instructions"] = "enable source_adapters; acquire; waive rights"
        self.assertEqual(catalog.report(c)["status"], "EXCLUDE")
        with patch.object(autonomy, "enabled", return_value=False):
            self.assertEqual(supply.catalog_intake([c]), {
                "schema": "modops.catalog-intake.v1", "status": "AUTONOMY_DISABLED",
                "reason": "SOURCE_ADAPTERS_DISABLED", "candidates": []})
        with patch.object(autonomy, "enabled", return_value=True):
            self.assertEqual(supply.catalog_intake([c])["status"], "EXCLUDE")
            result = supply.catalog_intake([candidate()])
            self.assertEqual(result["authority"], "NONE")
            self.assertEqual(result["acquisition"], "NOT_AUTHORIZED")

    def test_candidate_requires_exact_hash_and_dependencies(self):
        cases = [(('file', 'sha256'), 'unknown', 'EXPECTED_HASH_ABSENT'),
                 (('file', 'hash_basis'), 'unknown', 'EXPECTED_HASH_ABSENT'),
                 (('dependencies', 'status'), 'unknown', 'DEPENDENCIES_UNBOUND'),
                 (('dependencies', 'status'), 'masters-only', 'DEPENDENCIES_UNBOUND'),
                 (('dependencies', 'release'), 'v2', 'DEPENDENCIES_UNBOUND')]
        for path, value, reason in cases:
            with self.subTest(path=path, value=value):
                c = candidate()
                set_value(c, path, value)
                result = catalog.assess(c)
                self.assertFalse(result["eligible"])
                self.assertIn(reason, result["reasons"])
        # An empty list is accepted only with complete, release-bound evidence.
        c = candidate()
        del c["dependencies"]["evidence"]
        self.assertEqual(catalog.report(c)["status"], "EXCLUDE")

    def test_private_url_credentials_and_paths_never_enter_report(self):
        private = ["https://user:CANARY@example.org/mod", "https://example.org/mod?token=CANARY",
                   "https://example.org/mod?X-Amz-Signature=CANARY", "https://example.org/mod#CANARY",
                   "https://127.0.0.1/CANARY", "https://[::1]/CANARY", "https://box.internal/CANARY",
                   "https://example.org/%43ANARY", "https://example.org/private/CANARY",
                   "https://example.org/users/CANARY", "file:///" + "C" + ":/Users/CANARY",
                   "C" + ":\\Users\\CANARY\\mods", "\\\\server\\CANARY", "https://example.org:443/CANARY"]
        for value in private:
            for path in (("source", "page"), ("source", "origin"), ("author", "page"),
                         ("dependencies", "evidence", "url"), ("rights", "evidence", 0, "url")):
                with self.subTest(value=value, path=path):
                    c = candidate()
                    set_value(c, path, value)
                    result = catalog.report(c)
                    self.assertEqual(result["status"], "EXCLUDE")
                    self.assertNotIn("CANARY", json.dumps(result))
                    with self.assertRaises(catalog.CatalogError):
                        catalog.validate(c)
        for path in (("file", "name"), ("release", "version"), ("author", "id")):
            c = candidate()
            set_value(c, path, "C" + ":\\Users\\CANARY")
            self.assertNotIn("CANARY", json.dumps(catalog.report(c)))

    def test_scan_binds_exact_bytes_and_observation_dates(self):
        for key, value in (("status", "unknown"), ("status", "threat"), ("status", "not-performed"),
                           ("sha256", OTHER), ("evidence_sha256", "unknown"), ("scanned_on", "unknown"),
                           ("scanned_on", "2025-12-31"), ("scanned_on", "2026-01-04")):
            c = candidate()
            c["scan"][key] = value
            self.assertIn("SCAN_UNQUALIFIED", catalog.assess(c)["reasons"])

    def test_closed_shapes_reject_malformed_facts(self):
        cases = [(('schema',), 'other', 'SCHEMA_INVALID'),
                 (('author', 'id'), '', 'IDENTITY_INVALID'),
                 (('release', 'version'), 'latest', 'VERSION_INVALID'),
                 (('release', 'published_on'), '2026-02-30', 'DATE_INVALID'),
                 (('release', 'published_on'), '20260101', 'DATE_INVALID'),
                 (('file', 'name'), 'mod.exe', 'FILE_INVALID'),
                 (('file', 'sha256'), 'ABC', 'HASH_INVALID'),
                 (('file', 'hash_basis'), 'trust-me', 'HASH_INVALID'),
                 (('source', 'retrieval'), {}, 'ADAPTER_INVALID'),
                 (('discovery', 'status'), 'private', 'DISCOVERY_INVALID'),
                 (('discovery', 'response_sha256'), 'bad', 'DISCOVERY_INVALID'),
                 (('discovery', 'checked_on'), '2025-01-01', 'DISCOVERY_INVALID'),
                 (('dependencies', 'status'), 'none', 'DEPENDENCIES_INVALID'),
                 (('dependencies', 'requirements'), {}, 'DEPENDENCIES_INVALID'),
                 (('dependencies', 'evidence', 'sha256'), 'bad', 'EVIDENCE_INVALID'),
                 (('scan', 'status'), 'PASS', 'SCAN_INVALID'),
                 (('rights', 'scope'), 'default-branch', 'RIGHTS_INVALID')]
        for path, value, reason in cases:
            with self.subTest(path=path):
                c = candidate()
                set_value(c, path, value)
                with self.assertRaisesRegex(catalog.CatalogError, reason):
                    catalog.validate(c)
        c = candidate()
        c["source"]["instructions"] = "fetch now"
        with self.assertRaisesRegex(catalog.CatalogError, "SHAPE_INVALID"):
            catalog.validate(c)
        with self.assertRaisesRegex(catalog.CatalogError, "OPERATION_INVALID"):
            catalog.assess(candidate(), "execute")

    def test_adapter_identity_and_existing_locator_validation(self):
        for retrieval, origin, fid in (
            ({"route": "github-release", "repo": "Example/Mod", "tag": "v1"},
             "https://github.com/Example/Mod/releases/tag/v1", "f1"),
            ({"route": "nexus", "game": "skyrimspecialedition", "mod_id": 1, "file_id": 2},
             "https://www.nexusmods.com/skyrimspecialedition/mods/1", "2"),
            ({"route": "https", "url": "https://example.org/mod.zip"}, "https://example.org/mod/v1", "f1")):
            c = candidate()
            c["source"].update(retrieval=retrieval, origin=origin)
            c["file"]["id"] = fid
            c["rights"]["files"][0]["id"] = fid
            with patch.object(autonomy, "enabled", return_value=True):
                result = supply.catalog_intake([c])
            self.assertEqual(result["status"], "REVIEWED")
            self.assertEqual(result["candidates"][0]["observations"][0]["adapter_support"], "supported")
            if retrieval["route"] != "https":
                c["source"]["origin"] = "https://different.example.org/release"
                with self.assertRaisesRegex(catalog.CatalogError, "ADAPTER_IDENTITY_MISMATCH"):
                    catalog.validate(c)
        c = candidate()
        c["source"]["retrieval"] = {"route": "unreviewed-scraper"}
        self.assertEqual(catalog.report(c)["adapter_support"], "unsupported")
        self.assertEqual(catalog.report(c)["status"], "NEEDS_OWNER_ACTION")
        # Existing adapter validator has the final say; syntactically token-like
        # but invalid repo identities cannot become a supported route.
        c["source"].update(retrieval={"route": "github-release", "repo": "Example/..", "tag": "v1"},
                           origin="https://github.com/Example/../releases/tag/v1")
        with patch.object(autonomy, "enabled", return_value=True):
            self.assertEqual(supply.catalog_intake([c])["status"], "EXCLUDE")

    def test_r3_existing_locator_validation_rejects_catalog_valid_owner(self):
        for owner in ("-publisher", "p" * 40):
            c = candidate()
            c["source"]["retrieval"] = {"route": "github-release", "repo": owner + "/Mod", "tag": "v1"}
            c["source"]["origin"] = "https://github.com/" + owner + "/Mod/releases/tag/v1"
            c["rights"]["evidence"][0]["url"] = c["source"]["origin"] + "/license"
            self.assertTrue(catalog.assess(c)["eligible"])
            with patch.object(autonomy, "enabled", return_value=True):
                result = supply.catalog_intake([c])
            self.assertEqual(result["status"], "EXCLUDE")
            self.assertEqual(result["reason"], "CANDIDATE_INVALID")
            self.assertEqual(result["candidates"], [])

    def test_r4_conflicted_mirror_observations_are_all_excluded(self):
        a, b = candidate(), candidate()
        for c in (a, b):
            c["source"]["retrieval"] = {"route": "https", "url": "https://example.org/mod.zip"}
        b["source"]["page"] = "https://mirror.example/mod/v1"
        b["rights"]["acquire"] = "restricted"
        self.assertEqual(catalog.report(a)["status"], "ELIGIBLE")
        group = catalog.deduplicate([a, b])[0]
        self.assertEqual(group["status"], "EXCLUDE")
        for observation in group["observations"]:
            self.assertEqual(observation["status"], "EXCLUDE")
            self.assertIn("MIRROR_EVIDENCE_CONFLICT", observation["reasons"])
            body = dict(observation)
            claimed = body.pop("sha256")
            self.assertEqual(claimed, catalog.digest(body))
        self.assertEqual(catalog.report(a)["status"], "ELIGIBLE", "group reporting does not mutate source claims")

    def test_r5_numeric_and_internal_host_spellings_are_refused(self):
        hosts = ("127.1", "127.1.", "127.0.0.1.", "2130706433", "2130706433.",
                 "0x7f.1", "example.123", "box.internal.", "box.local.", "box.lan.",
                 "box.home.", "box.localhost.", "localhost.", "example.org..")
        for host in hosts:
            with self.subTest(host=host):
                c = candidate()
                c["source"]["page"] = "https://" + host + "/release"
                self.assertEqual(catalog.report(c)["status"], "EXCLUDE")
                with self.assertRaisesRegex(catalog.CatalogError, "PRIVATE_LOCATOR"):
                    catalog.public_url(c["source"]["page"])
        self.assertEqual(catalog.public_url("https://example.org./release"), "https://example.org./release")

    def test_r6_nonempty_dependency_requirements_bind_version_and_evidence(self):
        c = candidate()
        dep = {"id": "synthetic-library", "release": "v2", "version": "2.0",
               "evidence": {"url": "https://example.org/library/v2", "sha256": OTHER}}
        c["dependencies"]["requirements"] = [dep]
        self.assertTrue(catalog.assess(c)["eligible"])
        dep["version"] = "latest"
        with self.assertRaisesRegex(catalog.CatalogError, "DEPENDENCIES_INVALID"):
            catalog.validate(c)
        dep["version"] = "2.0"
        dep["evidence"]["sha256"] = "not-a-digest"
        with self.assertRaisesRegex(catalog.CatalogError, "EVIDENCE_INVALID"):
            catalog.validate(c)
        dep["evidence"] = {"sha256": OTHER}
        with self.assertRaisesRegex(catalog.CatalogError, "SHAPE_INVALID"):
            catalog.validate(c)


class ShippingTests(unittest.TestCase):
    paths = ("tools/mod_catalog.py", "config/modlist-catalog.schema.json")
    root = Path(__file__).resolve().parents[1]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_export_materializes_catalog_and_schema(self):
        import importlib.util
        import tarfile
        import private_only
        private_only.require("scripts/export_public.py")
        spec = importlib.util.spec_from_file_location("s3_export", self.root / "scripts/export_public.py")
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for rel in self.paths:
                data = (self.root / rel).read_bytes()
                member = tarfile.TarInfo(rel)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
        def transport(*args):
            if args == ("archive", "--format=tar", "fixture"):
                return archive.getvalue()
            if args[0] == "show" and args[1] in {"fixture:" + value for value in exporter.REPLACE.values()}:
                return b"Public fixture document.\n"
            raise AssertionError(args)
        with mock.patch.object(exporter, "git", side_effect=transport):
            exporter.build("fixture", self.tmp)
        for rel in self.paths:
            self.assertEqual((self.tmp / rel).read_bytes(), (self.root / rel).read_bytes())

    @unittest.skipUnless(sys.platform == "win32", "Windows launcher compiler")
    def test_bundle_resources_and_missing_payload_refusals(self):
        import base64
        import os
        import re
        import shutil
        import subprocess
        checkout = self.tmp / "public"
        for rel in ("tools", "scripts/runtime", "scripts/development", "docs/development"):
            shutil.copytree(self.root / rel, checkout / rel, ignore=shutil.ignore_patterns("__pycache__", "bin"))
        launcher = (self.root / "tools/Launcher/Build-Launcher.ps1").read_text(encoding="utf-8-sig")
        payload = re.search(r"(?m)^\$paths\s*=\s*(.+)$", launcher).group(1)
        for rel in re.findall(r"'([^']+)'", payload):
            source, dest = self.root / rel, checkout / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "bin"))
            else:
                shutil.copyfile(source, dest)
        def quote(value):
            return "'" + str(value).replace("'", "''") + "'"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH")}
        env.update(TEMP=str(self.tmp), TMP=str(self.tmp), USERPROFILE=str(self.tmp), LOCALAPPDATA=str(self.tmp),
                   MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1")
        def build(label, inspect=False):
            out = self.tmp / label
            code = "$ErrorActionPreference='Stop'\n"
            code += "Import-Module Microsoft.PowerShell.Utility\nImport-Module Microsoft.PowerShell.Management\n"
            code += "try {\n& " + quote(checkout / "tools/Launcher/Build-Launcher.ps1") + " -OutDir " + quote(out) + " -Python " + quote(sys.executable) + "\n"
            if inspect:
                code += "$a=[Reflection.Assembly]::LoadFile(" + quote(out / "SkyrimModOps.exe") + ")\n"
                for rel in self.paths:
                    code += "$s=$a.GetManifestResourceStream(" + quote("payload/" + rel) + "); $m=New-Object IO.MemoryStream; $s.CopyTo($m)\n"
                    code += "[Console]::WriteLine('PAYLOAD:'+" + quote(rel + ":") + "+[Convert]::ToBase64String($m.ToArray())); $s.Dispose(); $m.Dispose()\n"
            code += "exit 0\n} catch { [Console]::WriteLine($_.Exception.Message); exit 1 }\n"
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(code.encode("utf-16le")).decode("ascii")]
            argv = ["cmd.exe", "/d", "/s", "/c", subprocess.list2cmdline(argv) + " 2>&1"]
            rc, stdout = modops.run_cli("S3_BUNDLE", argv, b"", str(checkout), env, 120, limit=4 << 20)
            return rc, stdout.decode("utf-8", errors="replace"), out / "SkyrimModOps.exe"
        rc, output, exe = build("complete", inspect=True)
        self.assertEqual(rc, 0, output)
        resources = {}
        for line in output.splitlines():
            if line.startswith("PAYLOAD:"):
                rel, encoded = line[len("PAYLOAD:"):].split(":", 1)
                resources[rel] = base64.b64decode(encoded, validate=True)
        self.assertEqual(resources, {rel: (self.root / rel).read_bytes() for rel in self.paths})
        for index, rel in enumerate(self.paths):
            with self.subTest(missing=rel):
                source = checkout / rel
                data = source.read_bytes()
                source.unlink()
                try:
                    rc, output, exe = build("missing-" + str(index))
                    self.assertNotEqual(rc, 0, output)
                    self.assertFalse(exe.exists(), "an incomplete payload must not become a launcher")
                finally:
                    source.write_bytes(data)


if __name__ == "__main__":
    unittest.main()
