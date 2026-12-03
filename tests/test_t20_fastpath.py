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
        self.mod, self.profile, self.game = base / "MO2", base / "profile", base / "game"
        for p in (self.profile, self.game, self.mod / "mods" / "TestMod"):
            p.mkdir(parents=True)
        (self.mod / "mods" / "TestMod" / ".modops-install.json").write_text('{"sha256":"a"}', encoding="utf-8")
        (self.game / "SkyrimSE.exe").write_bytes(b"test exe")
        (self.profile / "modlist.txt").write_text("+TestMod\n")
        self.ctx = SimpleNamespace(mo2=self.mod, profile_dir=self.profile, game=self.game)
        self.entries = [{"name": "TestMod"}]

    def current(self, fail=False):
        return fp.current(self.ctx, self.entries, requires_install=lambda ctx, row: fail)

    def test_miss_hit_mutations_and_symlink_guard(self):
        self.assertFalse(self.current())
        fp.seal(self.ctx, self.entries)
        self.assertTrue(self.current())
        self.assertFalse(self.current(fail=True))

        def tamper_receipt():
            p = self.profile / fp.RECEIPT
            rec = json.loads(p.read_text())
            rec["prelaunch_complete"] = False
            p.write_text(json.dumps(rec))

        mutations = (
            ("profile", lambda: (self.profile / "modlist.txt").write_bytes(b"+TestMod\na")),
            ("mod_receipt", lambda: (self.mod / "mods" / "TestMod" / ".modops-install.json").write_text('{"sha256":"b"}')),
            ("new_mod", lambda: (self.mod / "mods" / "Unexpected").mkdir()),
            ("tampered_receipt", tamper_receipt),
            ("modified_engine", lambda: (self.game / "SkyrimSE.exe").write_bytes(b"other exe")),
        )
        for name, mutator in mutations:
            with self.subTest(name=name):
                self.setUp()
                fp.seal(self.ctx, self.entries)
                mutator()
                self.assertFalse(self.current())

        self.setUp()
        fp.seal(self.ctx, self.entries)
        receipt = self.mod / "mods" / "TestMod" / ".modops-install.json"
        moved = receipt.with_name("safe")
        receipt.rename(moved)
        try:
            receipt.symlink_to(moved)
        except (OSError, NotImplementedError):
            return
        self.assertFalse(self.current())


class C1CoverageTests(T20HashFastpath):
    def test_manifest_and_owner_terms_invalidation(self):
        files = fp.manifest(self.ctx, self.entries)["files"]
        root = Path(fp.__file__).resolve().parents[1]
        for path in sorted((root / "config").glob("*.json")):
            self.assertIn("config/" + path.name, files, path.name)
        for name in ("cht-owner-terms.json", "cht-japanese-source.json", "cht-glossary-overrides.json",
                     "cht-taiwan-terms.json", "cht-s2t-ambiguous.json"):
            self.assertIn("config/" + name, files)
            self.assertIn(name, fp.CONFIG_FILES)
        for name in ("modops_closure.py", "modops_owner_terms.py", "modops_translate.py"):
            self.assertIn("tools/" + name, files)

        fp.seal(self.ctx, self.entries)
        self.assertTrue(self.current())
        real, target, calls = fp.digest, "cht-owner-terms.json", []

        def changed(path):
            calls.append(Path(path).name)
            return "changed" if Path(path).name == target else real(path)

        fp.digest = changed
        try:
            self.assertFalse(self.current())
        finally:
            fp.digest = real
        self.assertIn(target, calls)


if __name__ == "__main__":
    unittest.main()
