import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_pandora as pandora

REL = "meshes/actors/character/_1stperson/behaviors/1hm_behavior.hkx"
OTHER = "meshes/actors/character/behaviors/other.hkx"


def fake_pandora_run(mods, mod, rels, payload=b"BFCO generated"):
    """Fake Pandora: writes through the VFS, i.e. in place in the winning mod."""
    for rel in rels:
        (mods / mod / rel).write_bytes(payload + rel.encode())


class InPlaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mods = self.root / "mods"
        self.output = self.mods / "Pandora Output"
        self.archive = self.root / "archive"
        for rel in (REL, OTHER):
            for base in (self.mods / "TK", self.archive):
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_bytes(b"orig " + rel.encode())
        self.output.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def originals(self, mod, rels):
        return {r: self.archive / r for r in rels}

    def test_in_place_write_moved_and_restored(self):
        snap = pandora.snapshot_meshes(self.mods, ["TK", "Pandora Output"])
        self.assertEqual({("TK", REL), ("TK", OTHER)}, set(snap))
        fake_pandora_run(self.mods, "TK", [REL])
        moved = pandora.relocate_in_place(snap, self.mods, self.output, self.originals)
        self.assertEqual([REL], [m["path"] for m in moved])
        self.assertEqual(b"orig " + REL.encode(), (self.mods / "TK" / REL).read_bytes())
        self.assertEqual(b"BFCO generated" + REL.encode(), (self.output / REL).read_bytes())
        self.assertEqual(b"orig " + OTHER.encode(), (self.mods / "TK" / OTHER).read_bytes())
        self.assertFalse((self.output / OTHER).exists())

    def test_untouched_run_moves_nothing(self):
        snap = pandora.snapshot_meshes(self.mods, ["TK"])
        self.assertEqual([], pandora.relocate_in_place(snap, self.mods, self.output,
                                                       self.originals))

    def test_unrestorable_fails_closed_without_touching_files(self):
        snap = pandora.snapshot_meshes(self.mods, ["TK"])
        fake_pandora_run(self.mods, "TK", [REL])
        for bad in (lambda m, r: {}, lambda m, r: (_ for _ in ()).throw(OSError("no archive"))):
            with self.assertRaises(pandora.PandoraInPlaceError):
                pandora.relocate_in_place(snap, self.mods, self.output, bad)
        self.assertFalse((self.output / REL).exists())
        self.assertTrue((self.mods / "TK" / REL).read_bytes().startswith(b"BFCO"))

    def test_wrong_archive_original_fails_closed(self):
        snap = pandora.snapshot_meshes(self.mods, ["TK"])
        fake_pandora_run(self.mods, "TK", [REL])
        (self.archive / REL).write_bytes(b"different")
        with self.assertRaises(pandora.PandoraInPlaceError):
            pandora.relocate_in_place(snap, self.mods, self.output, self.originals)
        self.assertFalse((self.output / REL).exists())

    def test_live_recovery_dry_then_apply(self):
        fake_pandora_run(self.mods, "TK", [REL])
        prev = self.output / "Pandora_Engine" / "PreviousOutput.txt"
        prev.parent.mkdir()
        prev.write_text("E:\\Game\\Data\\" + REL.replace("/", "\\") + "\n"
                        "E:\\Game\\Data\\" + OTHER.replace("/", "\\") + "\n", encoding="utf-8")
        report = pandora.find_leaked(self.mods, ["TK", "Pandora Output"], self.output,
                                     self.originals)
        self.assertEqual([REL], [r for _m, r, _w, _n in report["leaked"]])
        self.assertEqual([], report["unknown"])
        dry = pandora.recover_leaked(report, self.mods, self.output, self.originals, dry=True)
        self.assertEqual(1, len(dry))
        self.assertTrue((self.mods / "TK" / REL).read_bytes().startswith(b"BFCO"))
        done = pandora.recover_leaked(report, self.mods, self.output, self.originals, dry=False)
        self.assertEqual(dry, done)
        self.assertEqual(b"orig " + REL.encode(), (self.mods / "TK" / REL).read_bytes())
        self.assertTrue((self.output / REL).read_bytes().startswith(b"BFCO"))

    def test_live_recovery_unknown_original_blocks_apply(self):
        fake_pandora_run(self.mods, "TK", [REL])
        prev = self.output / "Pandora_Engine" / "PreviousOutput.txt"
        prev.parent.mkdir()
        prev.write_text("D:\\x\\Data\\" + REL.replace("/", "\\") + "\n", encoding="utf-8")

        def boom(mod, rels):
            raise OSError("archive missing")
        report = pandora.find_leaked(self.mods, ["TK"], self.output, boom)
        self.assertEqual(1, len(report["unknown"]))
        with self.assertRaises(pandora.PandoraInPlaceError):
            pandora.recover_leaked(report, self.mods, self.output, boom, dry=False)


class FakeModops:
    """Stands in for modops: install_one rebuilds a mod from a dict into ctx.mo2."""
    load_json = staticmethod(lambda p: json.loads(Path(p).read_text(encoding="utf-8")))

    def __init__(self, trees, fomod="A"):
        self.trees, self.fomod = trees, fomod

    def install_one(self, ctx, entry, archive, expected_sha256=None, replace=False):
        name = entry["name"]
        if name not in self.trees:
            raise RuntimeError("extract failed")
        folder = ctx.mo2 / "mods" / name
        for rel, data in self.trees[name].items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_bytes(data)
        (folder / ".modops-install.json").write_text(json.dumps(
            {"sha256": expected_sha256, "fomod": [self.fomod], "excluded": []}))
        return True


class Ctx:
    pass


def listed(root, rel):
    out = root / "Pandora Output"
    (out / "Pandora_Engine").mkdir(parents=True, exist_ok=True)
    (out / "Pandora_Engine" / "PreviousOutput.txt").write_text(
        "E:\\G\\Data\\" + rel.replace("/", "\\"), encoding="utf-8")
    return out


class ArchiveOriginalsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        self.ctx = Ctx()
        self.ctx.mo2, self.ctx.dry, self.ctx.acquire_only = root / "mo2", False, False
        self.ctx.download_cache = root / "cache"
        self.ctx.download_cache.mkdir()
        for mod in ("A", "B"):
            (self.ctx.mo2 / "mods" / mod).mkdir(parents=True)
            (self.ctx.mo2 / "mods" / mod / ".modops-install.json").write_text(json.dumps(
                {"name": mod, "archive": mod + ".zip", "sha256": "abc", "fomod": ["A"], "excluded": []}))
            (self.ctx.download_cache / (mod + ".zip")).write_bytes(b"zip")
        self.before = self.tree()

    def tree(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_originals_and_real_tree_untouched(self):
        orig = pandora.ArchiveOriginals(self.ctx, FakeModops({"A": {REL: b"x"}}), {})
        try:
            got = orig("A", [REL])
            self.assertEqual(b"x", got[REL].read_bytes())
            self.assertFalse(str(got[REL]).startswith(str(self.ctx.mo2)))
        finally:
            orig.close()
        self.assertEqual(self.before, self.tree())

    def test_failure_on_one_mod_does_not_break_the_next(self):
        orig = pandora.ArchiveOriginals(self.ctx, FakeModops({"B": {REL: b"y"}}), {})
        try:
            with self.assertRaises(pandora.PandoraInPlaceError) as cm:
                orig("A", [REL])
            self.assertIn("reinstall failed", str(cm.exception))
            self.assertEqual(b"y", orig("B", [REL])[REL].read_bytes())
        finally:
            orig.close()

    def test_receipt_mismatch_is_unknown_not_leaked(self):
        orig = pandora.ArchiveOriginals(self.ctx, FakeModops({"A": {REL: b"x"}}, fomod="Z"), {})
        try:
            mods = self.ctx.mo2 / "mods"
            (mods / "A" / REL).parent.mkdir(parents=True, exist_ok=True)
            (mods / "A" / REL).write_bytes(b"installed variant")
            # Newer than the receipt, so it is checked; never rely on the clock tick.
            stamp = (mods / "A" / ".modops-install.json").stat().st_mtime
            os.utime(mods / "A" / REL, (stamp + 10, stamp + 10))
            rep = pandora.find_leaked(mods, ["A"], listed(mods, REL), orig)
            self.assertEqual([], rep["leaked"])
            self.assertEqual(1, len(rep["unknown"]))
            self.assertIn("differs", rep["unknown"][0][2])
        finally:
            orig.close()

    def test_missing_file_in_reinstall_is_unknown(self):
        mods = self.root / "m"
        (mods / "A" / REL).parent.mkdir(parents=True)
        (mods / "A" / REL).write_bytes(b"z")
        rep = pandora.find_leaked(mods, ["A"], listed(mods, REL),
                                  lambda m, r: {r[0]: self.root / "nope"})
        self.assertEqual([], rep["leaked"])
        self.assertEqual(1, len(rep["unknown"]))

    def test_same_bytes_new_mtime_ignored(self):
        mods = self.root / "m2"
        f = mods / "A" / REL
        f.parent.mkdir(parents=True)
        f.write_bytes(b"same")
        snap = pandora.snapshot_meshes(mods, ["A"])
        os.utime(f, ns=(1, 1))
        self.assertEqual([], pandora.changed_in_place(snap, mods))


if __name__ == "__main__":
    unittest.main()
