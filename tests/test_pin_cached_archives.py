"""Offline negative and acceptance tests for 1000-tier cache pinning."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from fixture import modops  # noqa: F401
import modops_pin_cache as pin

class PinCachedArchivesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.catalogue, self.output = self.root / "catalogue.json", self.root / "evidence.json"
    @staticmethod
    def nexus(name, archive="", fileid=200, **kw):
        return {"name": name, "kind": "nexus", "enabled": True, "modid": 100, "fileid": fileid, "archive": archive, **kw}
    @staticmethod
    def digest(data):
        return hashlib.md5(data, usedforsecurity=False).hexdigest()
    def file(self, name, data=b"verified archive data", meta=None):
        p = self.cache / name
        p.write_bytes(data)
        if meta is not None:
            p.with_name(p.name + ".meta").write_text(meta, encoding="utf-8")
        return p
    def build(self, entries):
        self.catalogue.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    def execute(self, *, write=False, matches=None, github=None):
        return pin.execute(self.catalogue, [self.cache], self.output, write=write,
                           entries=json.loads(self.catalogue.read_text())["entries"],
                           nexus_lookup=lambda batch: {m: (matches or {}).get(m, []) for m in batch}, github_request=github)
    def cat_entries(self):
        return json.loads(self.catalogue.read_text())["entries"]

    def test_nexus_pinning_meta_conflicts_and_duplicates(self):
        path = self.file("found.7z", b"safe")
        self.build([self.nexus("Example")])
        before = self.catalogue.read_bytes()
        r_dry = self.execute(matches={self.digest(b"safe"): [{"modId": 100, "fileId": 200}]})
        self.assertEqual((before, b"safe", 1, "nexus_official_filehash_md5", "DRY_RUN"),
                         (self.catalogue.read_bytes(), path.read_bytes(), r_dry["counts"]["new_pins_proven"], r_dry["accepted"][0]["identity_source"], r_dry["mode"]))
        path.unlink()
        d1 = b"actual data" * 10
        self.file("MO2 downloaded name.zip", d1)
        r_api = self.execute(write=True, matches={self.digest(d1): [{"modId": 100, "fileId": 200}]})
        e0 = self.cat_entries()[0]
        self.assertEqual(("MO2 downloaded name.zip", hashlib.sha256(d1).hexdigest(), len(d1), ["Example"]),
                         (e0["archive"], e0["sha256"], e0["archive_size_bytes"], r_api["newly_pinned_names"]))
        (self.cache / "MO2 downloaded name.zip").unlink()
        d2 = b"browser renamed bytes" * 4
        self.file("Browser Name 100 1.0 2026-09-01T00-00Z abc.rar", d2)
        self.build([self.nexus("Example", "catalogue-name.zip")])
        r_ren = self.execute(write=True, matches={self.digest(d2): [{"modId": 100, "fileId": 200}]})
        self.assertEqual(("Browser Name 100 1.0 2026-09-01T00-00Z abc.rar", "catalogue-name.zip", "nexus_official_filehash_md5"),
                         (self.cat_entries()[0]["archive"], r_ren["accepted"][0]["catalogue_archive_before"], r_ren["accepted"][0]["identity_source"]))
        (self.cache / "Browser Name 100 1.0 2026-09-01T00-00Z abc.rar").unlink()
        self.file("renamed other.7z", b"other")
        self.file("renamed unknown.7z", b"unk")
        self.build([self.nexus("Example", "catalogue-name.zip")])
        r_no = self.execute(write=True, matches={self.digest(b"other"): [{"modId": 100, "fileId": 201}], self.digest(b"unk"): []})
        self.assertEqual((None, "catalogue-name.zip", 0), (self.cat_entries()[0].get("sha256"), self.cat_entries()[0]["archive"], r_no["counts"]["new_pins_proven"]))
        for p in self.cache.iterdir():
            p.unlink()
        self.file("catalogue-name.zip", b"same")
        self.file("copy (1).zip", b"same")
        self.execute(write=True, matches={self.digest(b"same"): [{"modId": 100, "fileId": 200}]})
        self.assertEqual("catalogue-name.zip", self.cat_entries()[0]["archive"])
        for p in self.cache.iterdir():
            p.unlink()
        self.file("expected.7z", b"wrong", meta="[General]\nmodID=100\nfileID=200\nmd5=" + "0" * 32 + "\n")
        self.build([self.nexus("Example", "expected.7z")])
        ev_w = self.execute(write=True, matches={self.digest(b"wrong"): []})
        self.assertTrue(not self.cat_entries()[0].get("sha256") and ev_w["counts"]["new_pins_proven"] == 0 and ev_w["conflicts"])
        self.file("expected.7z", b"otherf", meta=f"[General]\nmodID=100\nfileID=200\nmd5={self.digest(b'otherf')}\nurl=https://sensitive-signed-url-should-not-leak.example?token=secret\n")
        ev_id = self.execute(write=True, matches={self.digest(b"otherf"): [{"modId": 100, "fileId": 201}]})
        self.assertTrue(ev_id["counts"]["new_pins_proven"] == 0 and ev_id["conflicts"] and "sensitive-signed-url" not in self.output.read_text(encoding="utf-8"))
        for p in self.cache.iterdir():
            p.unlink()
        self.file("expected.zip", b"metaok", meta=f"[General]\nmodID=100\nfileID=200\nmd5={self.digest(b'metaok')}\n")
        self.build([self.nexus("Example", "expected.zip")])
        self.assertEqual("mo2_meta_ids_md5", self.execute(write=True)["accepted"][0]["identity_source"])
        self.assertTrue(self.cat_entries()[0]["sha256"])
        self.build([self.nexus("Example", "expected.zip", sha256="f" * 64)])
        r_cf = self.execute(write=True, matches={self.digest(b"metaok"): [{"modId": 100, "fileId": 200}]})
        self.assertTrue(self.cat_entries()[0]["sha256"] == "f" * 64 and any("SHA256 conflicts" in c["reason"] for c in r_cf["conflicts"]))
        for p in self.cache.iterdir():
            p.unlink()
        self.file("one.zip", b"one")
        self.file("two.zip", b"two")
        self.build([self.nexus("Example")])
        ev_m = self.execute(write=True, matches={self.digest(b"one"): [{"modId": 100, "fileId": 200}], self.digest(b"two"): [{"modId": 100, "fileId": 200}]})
        self.assertTrue(ev_m["counts"]["new_pins_proven"] == 0 and any("multiple proven byte versions" in c["reason"] for c in ev_m["conflicts"]))
        (self.cache / "two.zip").unlink()
        self.build([self.nexus("Example"), self.nexus("Copy")])
        r_dup = self.execute(write=True, matches={self.digest(b"one"): [{"modId": 100, "fileId": 200}]})
        self.assertEqual((1, ["Example", "Copy"], self.cat_entries()[0]["sha256"]),
                         (r_dup["counts"]["new_pins_proven"], r_dup["newly_pinned_names"], self.cat_entries()[1]["sha256"]))

    def test_github_releases_and_write_safety(self):
        gh_ent = {"name": "GH", "kind": "github", "repo": "example/repo", "tag": "v1", "archive": "release.zip"}
        data = b"official github release asset"
        self.file("release.zip", data)
        self.build([gh_ent])
        r1 = self.execute(write=True, github=lambda u: {"tag_name": "v1", "assets": [{"name": "release.zip", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]} if "/releases/tags/v1" in u else {})
        self.assertEqual((1, "github_release_asset_sha256"), (r1["counts"]["proven_github"], r1["accepted"][0]["identity_source"]))
        self.build([dict(gh_ent)])
        self.assertEqual("github_release_asset_size_and_name", self.execute(github=lambda u: {"tag_name": "v1", "assets": [{"name": "release.zip", "size": len(data)}]})["accepted"][0]["identity_source"])
        r_bad = self.execute(write=True, github=lambda u: {"tag_name": "v1", "assets": [{"name": "release.zip", "size": len(data), "digest": "sha256:" + "f" * 64}]})
        self.assertTrue(r_bad["counts"]["new_pins_proven"] == 0 and r_bad["conflicts"])
        with self.assertRaisesRegex(ValueError, "read-only cache"):
            pin.execute(self.catalogue, [self.cache], self.cache / "forbidden.json", entries=[], nexus_lookup=lambda b: {})
        self.file("expected.zip", b"real")
        self.build([self.nexus("Example", "expected.zip")])
        with self.assertRaisesRegex(ValueError, "changed before write"):
            pin.execute(self.catalogue, [self.cache], self.output, write=True, entries=[self.nexus("Example", "expected.zip")],
                        hash_scanner=lambda _: ([{**pin.file_hashes(self.cache / "expected.zip"), "sha256": "0" * 64}], []),
                        nexus_lookup=lambda b: {x: [{"modId": 100, "fileId": 200}] for x in b})
        self.assertFalse(self.cat_entries()[0].get("sha256"))

if __name__ == "__main__":
    unittest.main()
