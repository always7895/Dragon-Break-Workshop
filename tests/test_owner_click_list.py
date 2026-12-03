"""Offline owner-click-list regression checks: strict inventory, cache, and CLI."""
import collections, contextlib, hashlib, io, tempfile, unittest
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
        self.cache, self.downloads = self.root / "cache", self.root / "downloads"
        self.cache.mkdir()
        self.downloads.mkdir()
    def entry(self, name, kind, archive="", **fields): return {"name": name, "kind": kind, "archive": archive, "enabled": True, **fields}
    def evidence(self, entries, rows=None):
        archives, locals_ = [e for e in entries if e["kind"] in owner.ARCHIVE_KINDS], [e for e in entries if e["kind"] in owner.LOCAL_KINDS]
        rows = rows if rows is not None else [{"group": "SOURCE", "name": e["name"]} for e in archives]
        report = {"entries": len(entries), "size": 1000, "owner_local_entries": len(locals_),
                  "sections": {"fomod": {"archive_entries": len(archives), "classifications": [{"name": e["name"]} for e in archives]},
                               "masters": {"fresh_downloadable_entries": len(archives), "fresh_manifest": [{"name": e["name"]} for e in entries], "absent_owner_local_entries": [e["name"] for e in locals_]}}}
        return report, {"archive_entries": len(archives), "owner_local_entries_absent": len(locals_), "row_count": len(rows), "counts": dict(collections.Counter(r["group"] for r in rows))}, rows
    def build(self, entries, *, candidates=None, roots=None):
        report, summary, blockers = self.evidence(entries)
        with mock.patch.object(modops, "nexus_query", side_effect=AssertionError("no Nexus HTTP")), mock.patch.object(modops, "download_verified", side_effect=AssertionError("no downloads")), mock.patch.object(modops, "quarantine_file", side_effect=AssertionError("no cache mutations")):
            return owner.build_inventory(entries, report, summary, blockers, roots if roots is not None else [self.cache, self.downloads], candidates=candidates)

    def test_exact_sha_cache_first_and_duplicate_nexus_dedup(self):
        pn, pg = self.cache / "nexus.7z", self.downloads / "github.zip"
        pn.write_bytes(b"mod-byte-content")
        pg.write_bytes(b"GH-verified")
        sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        rows = [self.entry("Nexus A", "nexus", "nexus.7z", modid=50, fileid=70, sha256=sha(pn)), self.entry("Nexus A copy", "nexus", "nexus.7z", modid=50, fileid=70),
                self.entry("Nexus B", "nexus", "missing.zip", modid=52, fileid=72), self.entry("Github pinned", "github", "github.zip", repo="author/repo", tag="v1", sha256=sha(pg)),
                self.entry("Github unpinned", "github", "unknown.zip", repo="author/repo", tag="v2"), self.entry("Local", "local"), self.entry("Generated", "generated")]
        before = {p: p.read_bytes() for p in (pn, pg)}
        plan = self.build(rows, candidates={"Local": {"modid": 321, "candidate_name": "Local replacement", "version": "1.2", "source": "nexus_graphql_public_mods_name"}})
        for k, v in {"catalogue_tier_entries": 7, "archive_catalogue_entries": 5, "unique_archive_identities": 4, "duplicate_archive_uses": 1,
                     "sha256_verified": 2, "manual_nexus_clicks": 1, "github_release_assets": 1, "archive_rows_to_obtain": 2, "owner_local_nexus_candidates": 1}.items():
            self.assertEqual(v, plan["counts"][k], k)
        self.assertTrue(all(plan["source_audit"]["reconciliation"].values()))
        self.assertEqual(("https://www.nexusmods.com/skyrimspecialedition/mods/52?tab=files&file_id=72", set(before), before),
                         (plan["missing"]["nexus"][0]["url"], {p for p in self.root.rglob("*") if p.is_file()}, {p: p.read_bytes() for p in before}))
        html = owner.render_html(plan)
        self.assertTrue(html.count("mods/52?tab=files&amp;file_id=72") == 1 and "mods/50?tab=files" not in html
                        and "Local replacement" in html and "GitHub" in html and "<script" not in html.lower())

    def test_corrupt_cache_missing_fileid_and_html_escape(self):
        bad = self.cache / "github.zip"
        bad.write_bytes(b"incorrect bytes")
        plan = self.build([self.entry("Pinned", "github", "github.zip", repo="owner/repo", tag="v1", sha256=hashlib.sha256(b"expected bytes").hexdigest())])
        self.assertEqual((0, "PINNED_BYTES_NOT_FOUND", b"incorrect bytes", ["github.zip"]),
                         (plan["counts"]["sha256_verified"], plan["missing"]["github"][0]["cache_status"], bad.read_bytes(), [x.name for x in self.cache.iterdir()]))
        entry = self.entry("Missing exact file id", "nexus", "missing.zip", modid=76493, fileid=None)
        plan2 = self.build([entry])
        self.assertTrue(plan2["counts"]["nexus_unresolved_file_ids"] == 1 and "nexus:76493:UNRESOLVED:" in plan2["missing"]["nexus"][0]["key"]
                        and plan2["missing"]["nexus"][0]["url"].endswith("?tab=files") and "FILE_ID_UNRESOLVED" in owner.render_html(plan2))
        with mock.patch.object(modops, "nexus_files", side_effect=AssertionError("never pick newest file")):
            self.assertEqual(1, self.build([entry])["counts"]["manual_nexus_clicks"])
        plan3 = self.build([self.entry("<script>private</script>", "local")])
        rendered = owner.render_html(plan3)
        self.assertTrue("&lt;script&gt;private&lt;/script&gt;" in rendered and "<script>" not in rendered
                        and "NO_PUBLIC_SOURCE" in rendered and plan3["counts"]["owner_local_no_public_source"] == 1)

    def test_rejections_and_cli_dispatch(self):
        entries = [self.entry("Nexus", "nexus", "a.zip", modid=9, fileid=11)]
        report, summary, blockers = self.evidence(entries)
        summary["row_count"] = 100
        with self.assertRaisesRegex(ValueError, "reconciliation"): owner.build_inventory(entries, report, summary, blockers, [self.cache])
        with self.assertRaisesRegex(ValueError, "unknown owner-local"): self.build(entries, candidates={"not-in-audit": {"modid": 90}})
        with self.assertRaisesRegex(ValueError, "conflicting SHA256"):
            self.build([self.entry("A", "nexus", "a.zip", modid=50, fileid=70, sha256="a" * 64), self.entry("B", "nexus", "b.zip", modid=50, fileid=70, sha256="b" * 64)])
        e2 = [self.entry("A", "nexus", "a.zip", modid=1, fileid=2)]
        r2, s2, b2 = self.evidence(e2)
        with self.assertRaisesRegex(ValueError, "tier_matches_size"): owner.build_inventory(e2, r2, s2, b2, [self.cache], size=2000)
        with mock.patch.object(owner, "generate", return_value={"counts": {"ok": 1}}) as gen, contextlib.redirect_stdout(io.StringIO()):
            res = modops.main(["owner-click-list", "--catalog", "catalog.json", "--audit", "audit.json", "--audit-summary", "summary.json",
                               "--audit-csv", "blockers.csv", "--cache-root", "cache", "--output", "page.html", "--json-output", "page.json", "--size", "2000"])
        self.assertEqual((0, ["cache"], "page.json", 2000), (res, gen.call_args.kwargs["roots"], gen.call_args.kwargs["output_json"], gen.call_args.kwargs["size"]))

class OwnerLocalMetadataSmoke(unittest.TestCase):
    def test_search_terms_and_candidates(self):
        queried = [{"modId": 123, "name": "RUSTIC DAEDRA - Special Edition", "version": "2.0"},
                   {"modId": 124, "name": "RUSTIC DAEDRA - Special Edition - French Translation", "version": "2.0"}]
        self.assertEqual((None, None, "RUSTIC Daedra SSE", "RUSTIC Daedra", None, 123, None),
                         (probe.search_term("CHT - Custom Translation"), probe.search_term("zz - V68 Local Overlay"),
                          probe.search_term("RUSTIC Daedra SSE 2K 2.0"), probe.shorter_term("RUSTIC Daedra SSE"), probe.shorter_term("RUSTIC Daedra"),
                          probe._candidate("RUSTIC Daedra SSE 2K", "RUSTIC Daedra", queried, exact=False)["modid"],
                          probe._candidate("Local UI Skin", "Local UI Skin", [{"modId": 321, "name": "Local UI"}], exact=False)))

if __name__ == "__main__":
    unittest.main()
