"""T20 fast-path content hash: offline exact replay/invalidation."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_fastpath as fp


class T20HashFastpath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="t20-cache-")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.mod = base / "MO2"
        self.profile = base / "profile"
        self.game = base / "game"
        for p in (self.profile, self.game, self.mod/"mods"/"TestMod"):
            p.mkdir(parents=True)
        (self.mod/"mods"/"TestMod"/".modops-install.json").write_text(
            '{"sha256":"a"}', encoding="utf-8")
        (self.game/"SkyrimSE.exe").write_bytes(b"test exe")
        (self.profile/"modlist.txt").write_text("+TestMod\n")
        self.ctx = SimpleNamespace(mo2=self.mod, profile_dir=self.profile, game=self.game)
        self.entries = [{"name": "TestMod"}]

    def current(self, fail=False):
        return fp.current(self.ctx, self.entries, requires_install=lambda ctx, row: fail)

    def test_missing_receipt_is_cache_miss(self):
        self.assertFalse(self.current())

    def test_exact_manifest_can_be_reused_after_success(self):
        fp.seal(self.ctx, self.entries)
        self.assertTrue(self.current())

    def test_profile_hash_mutation_invalidates(self):
        fp.seal(self.ctx, self.entries)
        with (self.profile/"modlist.txt").open("ab") as f: f.write(b"a")
        self.assertFalse(self.current())

    def test_mod_receipt_mutation_invalidates(self):
        fp.seal(self.ctx, self.entries)
        (self.mod/"mods"/"TestMod"/".modops-install.json").write_text('{"sha256":"b"}')
        self.assertFalse(self.current())

    def test_new_mod_membership_invalidates(self):
        fp.seal(self.ctx, self.entries)
        (self.mod/"mods"/"Unexpected").mkdir()
        self.assertFalse(self.current())

    def test_install_predicate_overrides_same_hash(self):
        fp.seal(self.ctx, self.entries)
        self.assertFalse(self.current(fail=True))

    def test_tampered_receipt_cannot_certify_pass(self):
        fp.seal(self.ctx, self.entries)
        p=self.profile/fp.RECEIPT
        record=json.loads(p.read_text())
        record["prelaunch_complete"]=False
        p.write_text(json.dumps(record))
        self.assertFalse(self.current())

    def test_modified_engine_never_hit(self):
        fp.seal(self.ctx, self.entries)
        (self.game/"SkyrimSE.exe").write_bytes(b"other exe")
        self.assertFalse(self.current())

    def test_linked_mod_receipt_refused(self):
        fp.seal(self.ctx, self.entries)
        receipt=self.mod/"mods"/"TestMod"/".modops-install.json"
        moved=receipt.with_name("safe")
        receipt.rename(moved)
        try:
            receipt.symlink_to(moved)
        except (OSError, NotImplementedError):
            self.skipTest("symlink not available")
        self.assertFalse(self.current())


if __name__ == "__main__":
    unittest.main()
