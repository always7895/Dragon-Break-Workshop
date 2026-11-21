"""Offline negative and acceptance tests for 1000-tier cache pinning."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops
import modops_pin_cache as pin


class PinCachedArchivesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.catalogue = self.root / "catalogue.json"
        self.output = self.root / "evidence.json"

    @staticmethod
    def nexus(name, archive="", fileid=200):
        return {"name": name, "kind": "nexus", "enabled": True,
                "modid": 100, "fileid": fileid, "archive": archive}

    @staticmethod
    def digest(data):
        return hashlib.md5(data, usedforsecurity=False).hexdigest()

    def file(self, name, data=b"verified archive data", meta=None):
        archive = self.cache / name
        archive.write_bytes(data)
        if meta is not None:
            archive.with_name(archive.name + ".meta").write_text(meta, encoding="utf-8")
        return archive

    def build(self, entries):
        self.catalogue.write_text(json.dumps({"entries": entries}), encoding="utf-8")

    def execute(self, *, write=False, matches=None, github=None):
        def nexus_lookup(batch):
            return {md5: (matches or {}).get(md5, []) for md5 in batch}
        return pin.execute(
            self.catalogue, [self.cache], self.output, write=write,
            entries=json.loads(self.catalogue.read_text())["entries"],
            nexus_lookup=nexus_lookup, github_request=github)

    def test_dry_run_does_not_mutate_cache_or_catalogue(self):
        data = b"safe"
        path = self.file("found.7z", data)
        self.build([self.nexus("Example")])
        before = self.catalogue.read_bytes()
        result = self.execute(matches={self.digest(data): [{"modId": 100, "fileId": 200}]})
        self.assertEqual(before, self.catalogue.read_bytes())
        self.assertEqual(data, path.read_bytes())
        self.assertEqual(1, result["counts"]["new_pins_proven"])
        self.assertEqual("nexus_official_filehash_md5", result["accepted"][0]["identity_source"])
        self.assertEqual("", json.loads(before)["entries"][0]["archive"])
        self.assertEqual("DRY_RUN", result["mode"])

    def test_api_file_id_proof_updates_missing_filename_and_size(self):
        data = b"actual data" * 10
        path = self.file("MO2 downloaded name.zip", data)
        self.build([self.nexus("Example")])
        result = self.execute(write=True,
            matches={self.digest(data): [{"modId": 100, "fileId": 200}]})
        entry = json.loads(self.catalogue.read_text())["entries"][0]
        self.assertEqual(path.name, entry["archive"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
        self.assertEqual(len(data), entry["archive_size_bytes"])
        self.assertEqual(["Example"], result["newly_pinned_names"])

    def test_renamed_file_with_exact_ids_is_pinned_and_filename_recorded(self):
        data = b"browser renamed bytes" * 4
        self.file("Browser Name 100 1.0 2026-09-01T00-00Z abc.rar", data)
        self.build([self.nexus("Example", "catalogue-name.zip")])
        result = self.execute(write=True,
            matches={self.digest(data): [{"modId": 100, "fileId": 200}]})
        entry = json.loads(self.catalogue.read_text())["entries"][0]
        self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
        self.assertEqual("Browser Name 100 1.0 2026-09-01T00-00Z abc.rar", entry["archive"])
        self.assertEqual("catalogue-name.zip",
                         result["accepted"][0]["catalogue_archive_before"])
        self.assertEqual("nexus_official_filehash_md5", result["accepted"][0]["identity_source"])
        self.assertEqual(["Example"], result["newly_pinned_names"])

    def test_renamed_file_with_other_file_id_or_unknown_md5_not_pinned(self):
        other, unknown = b"other file id", b"unknown md5"
        self.file("renamed other.7z", other)
        self.file("renamed unknown.7z", unknown)
        self.build([self.nexus("Example", "catalogue-name.zip")])
        result = self.execute(write=True, matches={
            self.digest(other): [{"modId": 100, "fileId": 201}],
            self.digest(unknown): []})
        entry = json.loads(self.catalogue.read_text())["entries"][0]
        self.assertFalse(entry.get("sha256"))
        self.assertEqual("catalogue-name.zip", entry["archive"])
        self.assertEqual(0, result["counts"]["new_pins_proven"])

    def test_same_name_wins_over_renamed_duplicate_bytes(self):
        data = b"same bytes twice"
        self.file("catalogue-name.zip", data)
        self.file("copy (1).zip", data)
        self.build([self.nexus("Example", "catalogue-name.zip")])
        self.execute(write=True, matches={self.digest(data): [{"modId": 100, "fileId": 200}]})
        entry = json.loads(self.catalogue.read_text())["entries"][0]
        self.assertEqual("catalogue-name.zip", entry["archive"])

    def test_same_name_wrong_md5_not_pinned(self):
        data = b"wrong bytes"
        self.file("expected.7z", data,
                  meta="[General]\nmodID=100\nfileID=200\nmd5=" + "0" * 32 + "\n")
        self.build([self.nexus("Example", "expected.7z")])
        evidence = self.execute(write=True, matches={self.digest(data): []})
        self.assertFalse(json.loads(self.catalogue.read_text())["entries"][0].get("sha256"))
        self.assertEqual(0, evidence["counts"]["new_pins_proven"])
        self.assertTrue(evidence["conflicts"])

    def test_same_name_wrong_file_id_not_pinned_even_with_meta(self):
        data = b"other nexus file"
        meta = ("[General]\nmodID=100\nfileID=200\nmd5=" + self.digest(data) +
                "\nurl=https://sensitive-signed-url-should-not-leak.example?token=secret\n")
        self.file("expected.7z", data, meta=meta)
        self.build([self.nexus("Example", "expected.7z")])
        evidence = self.execute(write=True, matches={
            self.digest(data): [{"modId": 100, "fileId": 201}]})
        self.assertFalse(json.loads(self.catalogue.read_text())["entries"][0].get("sha256"))
        self.assertEqual(0, evidence["counts"]["new_pins_proven"])
        self.assertNotIn("sensitive-signed-url", self.output.read_text(encoding="utf-8"))
        self.assertTrue(evidence["conflicts"])

    def test_meta_proof_requires_both_ids_and_actual_md5(self):
        data = b"MO2 meta proof"
        self.file("expected.zip", data,
                  meta="[General]\nmodID=100\nfileID=200\nmd5=" + self.digest(data) + "\n")
        self.build([self.nexus("Example", "expected.zip")])
        proof = self.execute(write=True)
        self.assertEqual("mo2_meta_ids_md5", proof["accepted"][0]["identity_source"])
        self.assertTrue(json.loads(self.catalogue.read_text())["entries"][0]["sha256"])

    def test_no_pin_when_sha_already_conflicts(self):
        data = b"good"
        self.file("expected.zip", data)
        entry = self.nexus("Example", "expected.zip")
        entry["sha256"] = "f" * 64
        self.build([entry])
        result = self.execute(write=True, matches={
            self.digest(data): [{"modId": 100, "fileId": 200}]})
        self.assertEqual("f" * 64, json.loads(self.catalogue.read_text())["entries"][0]["sha256"])
        self.assertTrue(any("SHA256 conflicts" in c["reason"] for c in result["conflicts"]))

    def test_same_id_multiple_byte_versions_refused(self):
        self.file("one.zip", b"one")
        self.file("two.zip", b"two")
        self.build([self.nexus("Example")])
        proof = {self.digest(b"one"): [{"modId": 100, "fileId": 200}],
                 self.digest(b"two"): [{"modId": 100, "fileId": 200}]}
        evidence = self.execute(write=True, matches=proof)
        self.assertEqual(0, evidence["counts"]["new_pins_proven"])
        self.assertTrue(any("multiple proven byte versions" in c["reason"]
                            for c in evidence["conflicts"]))

    def test_duplicate_identity_pins_both_rows(self):
        data = b"shared"
        self.file("one.zip", data)
        self.build([self.nexus("Example"), self.nexus("Copy")])
        result = self.execute(write=True, matches={
            self.digest(data): [{"modId": 100, "fileId": 200}]})
        self.assertEqual(1, result["counts"]["new_pins_proven"])
        entries = json.loads(self.catalogue.read_text())["entries"]
        self.assertEqual(entries[0]["sha256"], entries[1]["sha256"])
        self.assertEqual(["Example", "Copy"], result["newly_pinned_names"])

    def test_github_release_digest_and_size(self):
        data = b"official github release asset"
        self.file("release.zip", data)
        entry = {"name": "GH", "kind": "github", "repo": "example/repo",
                 "tag": "v1", "archive": "release.zip"}
        self.build([entry])
        def publisher(url):
            self.assertIn("/releases/tags/v1", url)
            return {"tag_name": "v1", "assets": [{
                "name": "release.zip", "size": len(data),
                "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]}
        result = self.execute(write=True, github=publisher)
        self.assertEqual(1, result["counts"]["proven_github"])
        self.assertEqual("github_release_asset_sha256", result["accepted"][0]["identity_source"])

    def test_github_size_name_fallback_when_digest_absent(self):
        data = b"official-sized github release"
        self.file("release.zip", data)
        self.build([{"name": "GH", "kind": "github", "repo": "example/repo",
                     "tag": "v1", "archive": "release.zip"}])
        result = self.execute(github=lambda url: {"tag_name": "v1",
                  "assets": [{"name": "release.zip", "size": len(data)}]})
        self.assertEqual("github_release_asset_size_and_name",
                         result["accepted"][0]["identity_source"])

    def test_github_digest_mismatch_refused_even_if_size_matches(self):
        data = b"local fake same size"
        self.file("release.zip", data)
        self.build([{"name": "GH", "kind": "github", "repo": "example/repo",
                     "tag": "v1", "archive": "release.zip"}])
        result = self.execute(write=True, github=lambda url: {"tag_name": "v1",
                  "assets": [{"name": "release.zip", "size": len(data),
                              "digest": "sha256:" + "f" * 64}]})
        self.assertEqual(0, result["counts"]["new_pins_proven"])
        self.assertTrue(result["conflicts"])

    def test_destinations_cannot_touch_cache(self):
        self.build([self.nexus("Example")])
        with self.assertRaisesRegex(ValueError, "read-only cache"):
            pin.execute(self.catalogue, [self.cache], self.cache / "forbidden.json",
                        entries=[], nexus_lookup=lambda batch: {})

    def test_write_rechecks_candidate_bytes(self):
        self.file("expected.zip", b"real")
        self.build([self.nexus("Example", "expected.zip")])
        def forged(_):
            record = pin.file_hashes(self.cache / "expected.zip")
            record["sha256"] = "0" * 64
            return [record], []
        with self.assertRaisesRegex(ValueError, "changed before write"):
            pin.execute(self.catalogue, [self.cache], self.output, write=True,
                        entries=[self.nexus("Example", "expected.zip")],
                        hash_scanner=forged,
                        nexus_lookup=lambda batch: {x: [{"modId": 100, "fileId": 200}]
                                                    for x in batch})
        self.assertFalse(json.loads(self.catalogue.read_text())["entries"][0].get("sha256"))


if __name__ == "__main__":
    unittest.main()
