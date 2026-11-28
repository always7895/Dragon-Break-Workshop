"""Offline owner-click-list regression checks: strict inventory, cache, and CLI."""
import contextlib
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops
import modops_owner_click as owner
import modops_owner_click_probe as probe


class OwnerClickListSmoke(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / "cache"
        self.downloads = self.root / "downloads"
        self.cache.mkdir()
        self.downloads.mkdir()

    def entry(self, name, kind, archive="", **fields):
        return {"name": name, "kind": kind, "archive": archive,
                "enabled": True, **fields}

    def evidence(self, entries, rows=None):
        archives = [e for e in entries if e["kind"] in owner.ARCHIVE_KINDS]
        locals_ = [e for e in entries if e["kind"] in owner.LOCAL_KINDS]
        rows = rows if rows is not None else [{"group": "SOURCE", "name": e["name"]}
                                               for e in archives]
        report = {
            "entries": len(entries), "size": 1000,
            "owner_local_entries": len(locals_),
            "sections": {
                "fomod": {"archive_entries": len(archives),
                          "classifications": [{"name": e["name"]} for e in archives]},
                "masters": {"fresh_downloadable_entries": len(archives),
                            "fresh_manifest": [{"name": e["name"]} for e in entries],
                            "absent_owner_local_entries": [e["name"] for e in locals_]},
            },
        }
        summary = {"archive_entries": len(archives),
                   "owner_local_entries_absent": len(locals_),
                   "row_count": len(rows),
                   "counts": dict(__import__("collections").Counter(
                       row["group"] for row in rows))}
        return report, summary, rows

    def build(self, entries, *, candidates=None, roots=None):
        report, summary, blockers = self.evidence(entries)
        with mock.patch.object(modops, "nexus_query",
                               side_effect=AssertionError("no Nexus HTTP")), \
             mock.patch.object(modops, "download_verified",
                               side_effect=AssertionError("no downloads")), \
             mock.patch.object(modops, "quarantine_file",
                               side_effect=AssertionError("no cache mutations")):
            return owner.build_inventory(
                entries, report, summary, blockers,
                roots if roots is not None else [self.cache, self.downloads],
                candidates=candidates)

    def test_exact_sha_cache_first_and_duplicate_nexus_dedup(self):
        pinned_nexus = self.cache / "nexus.7z"
        pinned_github = self.downloads / "github.zip"
        pinned_nexus.write_bytes(b"mod-byte-content")
        pinned_github.write_bytes(b"GH-verified")
        sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        rows = [
            self.entry("Nexus A", "nexus", "nexus.7z", modid=50, fileid=70,
                       sha256=sha(pinned_nexus)),
            self.entry("Nexus A copy", "nexus", "nexus.7z", modid=50, fileid=70),
            self.entry("Nexus B", "nexus", "missing.zip", modid=52, fileid=72),
            self.entry("Github pinned", "github", "github.zip", repo="author/repo",
                       tag="v1", sha256=sha(pinned_github)),
            self.entry("Github unpinned", "github", "unknown.zip",
                       repo="author/repo", tag="v2"),
            self.entry("Local", "local"),
            self.entry("Generated", "generated"),
        ]
        before = {p: p.read_bytes() for p in (pinned_nexus, pinned_github)}
        plan = self.build(rows, candidates={"Local": {
            "modid": 321, "candidate_name": "Local replacement", "version": "1.2",
            "source": "nexus_graphql_public_mods_name"}})
        self.assertEqual(7, plan["counts"]["catalogue_tier_entries"])
        self.assertEqual(5, plan["counts"]["archive_catalogue_entries"])
        self.assertEqual(4, plan["counts"]["unique_archive_identities"])
        self.assertEqual(1, plan["counts"]["duplicate_archive_uses"])
        self.assertEqual(2, plan["counts"]["sha256_verified"])
        self.assertEqual(1, plan["counts"]["manual_nexus_clicks"])
        self.assertEqual(1, plan["counts"]["github_release_assets"])
        self.assertEqual(2, plan["counts"]["archive_rows_to_obtain"])
        self.assertEqual(1, plan["counts"]["owner_local_nexus_candidates"])
        self.assertTrue(all(plan["source_audit"]["reconciliation"].values()))
        self.assertEqual("https://www.nexusmods.com/skyrimspecialedition/mods/52?tab=files&file_id=72",
                         plan["missing"]["nexus"][0]["url"])
        self.assertEqual(set(before), {p for p in self.root.rglob("*") if p.is_file()})
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        html = owner.render_html(plan)
        self.assertEqual(1, html.count("mods/52?tab=files&amp;file_id=72"))
        self.assertNotIn("mods/50?tab=files", html)
        self.assertIn("Local replacement", html)
        self.assertIn("GitHub", html)
        self.assertNotIn("<script", html.lower())

    def test_corrupt_cache_is_not_quarantined_or_matched(self):
        bad = self.cache / "github.zip"
        bad.write_bytes(b"incorrect bytes")
        expect = hashlib.sha256(b"expected bytes").hexdigest()
        row = self.entry("Pinned", "github", "github.zip",
                         repo="owner/repo", tag="v1", sha256=expect)
        plan = self.build([row])
        self.assertEqual(0, plan["counts"]["sha256_verified"])
        self.assertEqual("PINNED_BYTES_NOT_FOUND",
                         plan["missing"]["github"][0]["cache_status"])
        self.assertEqual(b"incorrect bytes", bad.read_bytes())
        self.assertEqual(["github.zip"], [x.name for x in self.cache.iterdir()])

    def test_missing_nexus_fileid_remains_visible_not_replaced(self):
        entry = self.entry("Missing exact file id", "nexus",
                           "missing.zip", modid=76493, fileid=None)
        plan = self.build([entry])
        self.assertEqual(1, plan["counts"]["nexus_unresolved_file_ids"])
        self.assertIn("nexus:76493:UNRESOLVED:", plan["missing"]["nexus"][0]["key"])
        self.assertTrue(plan["missing"]["nexus"][0]["url"].endswith("?tab=files"))
        self.assertIn("FILE_ID_UNRESOLVED", owner.render_html(plan))
        with mock.patch.object(modops, "nexus_files",
                               side_effect=AssertionError("never pick newest file")):
            self.assertEqual(1, self.build([entry])["counts"]["manual_nexus_clicks"])

    def test_html_escape_local_and_no_public_source(self):
        row = self.entry("<script>private</script>", "local")
        plan = self.build([row])
        rendered = owner.render_html(plan)
        self.assertIn("&lt;script&gt;private&lt;/script&gt;", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("NO_PUBLIC_SOURCE", rendered)
        self.assertEqual(1, plan["counts"]["owner_local_no_public_source"])

    def test_reject_audit_drift_or_unknown_candidates(self):
        entries = [self.entry("Nexus", "nexus", "a.zip", modid=9, fileid=11)]
        report, summary, blockers = self.evidence(entries)
        summary["row_count"] = 100
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            owner.build_inventory(entries, report, summary, blockers, [self.cache])
        with self.assertRaisesRegex(ValueError, "unknown owner-local"):
            self.build(entries, candidates={"not-in-audit": {"modid": 90}})

    def test_reject_conflicting_pins_for_shared_identity(self):
        rows = [self.entry("A", "nexus", "a.zip", modid=50, fileid=70,
                           sha256="a" * 64),
                self.entry("B", "nexus", "b.zip", modid=50, fileid=70,
                           sha256="b" * 64)]
        with self.assertRaisesRegex(ValueError, "conflicting SHA256"):
            self.build(rows)

    def test_cli_dispatches_readonly_report(self):
        with mock.patch.object(owner, "generate",
                               return_value={"counts": {"ok": 1}}) as generated, \
             contextlib.redirect_stdout(io.StringIO()):
            result = modops.main([
                "owner-click-list", "--catalog", "catalog.json",
                "--audit", "audit.json", "--audit-summary", "summary.json",
                "--audit-csv", "blockers.csv", "--cache-root", "cache",
                "--output", "page.html", "--json-output", "page.json", "--size", "2000"])
        self.assertEqual(0, result)
        self.assertEqual(["cache"], generated.call_args.kwargs["roots"])
        self.assertEqual("page.json", generated.call_args.kwargs["output_json"])
        self.assertEqual(2000, generated.call_args.kwargs["size"])

    def test_size_must_match_audit_tier(self):
        entries = [self.entry("A", "nexus", "a.zip", modid=1, fileid=2)]
        report, summary, blockers = self.evidence(entries)  # audit report is tier 1000
        with self.assertRaisesRegex(ValueError, "tier_matches_size"):
            owner.build_inventory(entries, report, summary, blockers, [self.cache], size=2000)


class OwnerLocalMetadataSmoke(unittest.TestCase):
    def test_search_terms_conservative(self):
        self.assertIsNone(probe.search_term("CHT - Custom Translation"))
        self.assertIsNone(probe.search_term("zz - V68 Local Overlay"))
        self.assertEqual("RUSTIC Daedra SSE",
                         probe.search_term("RUSTIC Daedra SSE 2K 2.0"))
        self.assertEqual("RUSTIC Daedra", probe.shorter_term("RUSTIC Daedra SSE"))
        self.assertIsNone(probe.shorter_term("RUSTIC Daedra"))

    def test_nexus_candidates_metadata_only_and_not_wrong_patch(self):
        queried = [
            {"modId": 123, "name": "RUSTIC DAEDRA - Special Edition",
             "version": "2.0"},
            {"modId": 124, "name": "RUSTIC DAEDRA - Special Edition - French Translation",
             "version": "2.0"},
        ]
        chosen = probe._candidate("RUSTIC Daedra SSE 2K", "RUSTIC Daedra",
                                  queried, exact=False)
        self.assertEqual(123, chosen["modid"])
        wrong = probe._candidate("Local UI Skin", "Local UI Skin",
                                 [{"modId": 321, "name": "Local UI"}], exact=False)
        self.assertIsNone(wrong)


if __name__ == "__main__":
    unittest.main()
