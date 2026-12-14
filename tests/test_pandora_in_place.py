import json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_pandora as pandora

REL, OTHER = "meshes/actors/character/_1stperson/behaviors/1hm_behavior.hkx", "meshes/actors/character/behaviors/other.hkx"
def fake_pandora_run(mods, mod, rels, payload=b"BFCO generated"):
    for rel in rels: (mods / mod / rel).write_bytes(payload + rel.encode())

class InPlaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.mods, self.archive, self.output = self.root / "mods", self.root / "archive", self.root / "mods" / "Pandora Output"
        for rel in (REL, OTHER):
            for base in (self.mods / "TK", self.archive):
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_bytes(b"orig " + rel.encode())
        self.output.mkdir(parents=True)
    def originals(self, mod, rels): return {r: self.archive / r for r in rels}

    def test_in_place_write_moved_restored_and_untouched(self):
        snap = pandora.snapshot_meshes(self.mods, ["TK", "Pandora Output"])
        self.assertEqual(({("TK", REL), ("TK", OTHER)}, []), (set(snap), pandora.relocate_in_place(snap, self.mods, self.output, self.originals)))
        fake_pandora_run(self.mods, "TK", [REL])
        moved = pandora.relocate_in_place(snap, self.mods, self.output, self.originals)
        self.assertEqual(([REL], b"orig " + REL.encode(), b"BFCO generated" + REL.encode(), b"orig " + OTHER.encode(), False),
                         ([m["path"] for m in moved], (self.mods / "TK" / REL).read_bytes(), (self.output / REL).read_bytes(),
                          (self.mods / "TK" / OTHER).read_bytes(), (self.output / OTHER).exists()))

    def test_unrestorable_or_wrong_archive_fails_closed(self):
        snap = pandora.snapshot_meshes(self.mods, ["TK"])
        fake_pandora_run(self.mods, "TK", [REL])
        for bad in (lambda m, r: {}, lambda m, r: (_ for _ in ()).throw(OSError("no archive"))):
            with self.assertRaises(pandora.PandoraInPlaceError): pandora.relocate_in_place(snap, self.mods, self.output, bad)
        (self.archive / REL).write_bytes(b"different")
        with self.assertRaises(pandora.PandoraInPlaceError): pandora.relocate_in_place(snap, self.mods, self.output, self.originals)
        self.assertTrue(not (self.output / REL).exists() and (self.mods / "TK" / REL).read_bytes().startswith(b"BFCO"))

    def test_live_recovery_dry_apply_and_unknown_original(self):
        fake_pandora_run(self.mods, "TK", [REL])
        prev = self.output / "Pandora_Engine" / "PreviousOutput.txt"
        prev.parent.mkdir()
        prev.write_text(f"E:\\Game\\Data\\{REL.replace('/', '\\')}\nE:\\Game\\Data\\{OTHER.replace('/', '\\')}\n", encoding="utf-8")
        report = pandora.find_leaked(self.mods, ["TK", "Pandora Output"], self.output, self.originals)
        self.assertEqual(([REL], []), ([r for _m, r, _w, _n in report["leaked"]], report["unknown"]))
        dry = pandora.recover_leaked(report, self.mods, self.output, self.originals, dry=True)
        self.assertTrue(len(dry) == 1 and (self.mods / "TK" / REL).read_bytes().startswith(b"BFCO"))
        done = pandora.recover_leaked(report, self.mods, self.output, self.originals, dry=False)
        self.assertTrue(dry == done and (self.mods / "TK" / REL).read_bytes() == b"orig " + REL.encode() and (self.output / REL).read_bytes().startswith(b"BFCO"))
        prev.write_text(f"D:\\x\\Data\\{REL.replace('/', '\\')}\n", encoding="utf-8")
        boom = lambda mod, rels: (_ for _ in ()).throw(OSError("archive missing"))
        report2 = pandora.find_leaked(self.mods, ["TK"], self.output, boom)
        self.assertEqual(1, len(report2["unknown"]))
        with self.assertRaises(pandora.PandoraInPlaceError): pandora.recover_leaked(report2, self.mods, self.output, boom, dry=False)

class FakeModops:
    load_json = staticmethod(lambda p: json.loads(Path(p).read_text(encoding="utf-8")))
    def __init__(self, trees, fomod="A"): self.trees, self.fomod = trees, fomod
    def install_one(self, ctx, entry, archive, expected_sha256=None, replace=False):
        name = entry["name"]
        if name not in self.trees: raise RuntimeError("extract failed")
        folder = ctx.mo2 / "mods" / name
        for rel, data in self.trees[name].items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_bytes(data)
        (folder / ".modops-install.json").write_text(json.dumps({"sha256": expected_sha256, "fomod": [self.fomod], "excluded": []}))
        return True

def listed(root, rel):
    out = root / "Pandora Output"
    (out / "Pandora_Engine").mkdir(parents=True, exist_ok=True)
    (out / "Pandora_Engine" / "PreviousOutput.txt").write_text(f"E:\\G\\Data\\{rel.replace('/', '\\')}", encoding="utf-8")
    return out

class ArchiveOriginalsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ctx = type("Ctx", (), {"mo2": self.root / "mo2", "dry": False, "acquire_only": False, "download_cache": self.root / "cache"})()
        self.ctx.download_cache.mkdir()
        for mod in ("A", "B"):
            (self.ctx.mo2 / "mods" / mod).mkdir(parents=True)
            (self.ctx.mo2 / "mods" / mod / ".modops-install.json").write_text(json.dumps({"name": mod, "archive": mod + ".zip", "sha256": "abc", "fomod": ["A"], "excluded": []}))
            (self.ctx.download_cache / (mod + ".zip")).write_bytes(b"zip")
        self.before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))

    def test_originals_failure_isolation_and_receipt_mismatch(self):
        orig = pandora.ArchiveOriginals(self.ctx, FakeModops({"A": {REL: b"x"}}), {})
        try:
            got = orig("A", [REL])
            self.assertTrue(got[REL].read_bytes() == b"x" and not str(got[REL]).startswith(str(self.ctx.mo2)))
        finally: orig.close()
        self.assertEqual(self.before, sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")))
        orig2 = pandora.ArchiveOriginals(self.ctx, FakeModops({"B": {REL: b"y"}}), {})
        try:
            with self.assertRaisesRegex(pandora.PandoraInPlaceError, "reinstall failed"): orig2("A", [REL])
            self.assertEqual(b"y", orig2("B", [REL])[REL].read_bytes())
        finally: orig2.close()
        orig3 = pandora.ArchiveOriginals(self.ctx, FakeModops({"A": {REL: b"x"}}, fomod="Z"), {})
        try:
            mods = self.ctx.mo2 / "mods"
            (mods / "A" / REL).parent.mkdir(parents=True, exist_ok=True)
            (mods / "A" / REL).write_bytes(b"installed variant")
            stamp = (mods / "A" / ".modops-install.json").stat().st_mtime
            os.utime(mods / "A" / REL, (stamp + 10, stamp + 10))
            rep = pandora.find_leaked(mods, ["A"], listed(mods, REL), orig3)
            self.assertTrue(rep["leaked"] == [] and len(rep["unknown"]) == 1 and "differs" in rep["unknown"][0][2])
        finally: orig3.close()

    def test_missing_file_and_same_bytes_new_mtime(self):
        mods = self.root / "m"
        (mods / "A" / REL).parent.mkdir(parents=True)
        (mods / "A" / REL).write_bytes(b"z")
        rep = pandora.find_leaked(mods, ["A"], listed(mods, REL), lambda m, r: {r[0]: self.root / "nope"})
        self.assertEqual(([], 1), (rep["leaked"], len(rep["unknown"])))
        f = self.root / "m2" / "A" / REL
        f.parent.mkdir(parents=True)
        f.write_bytes(b"same")
        snap = pandora.snapshot_meshes(self.root / "m2", ["A"])
        os.utime(f, ns=(1, 1))
        self.assertEqual([], pandora.changed_in_place(snap, self.root / "m2"))


class MergeActiveMods(unittest.TestCase):
    def test_case_variants_follow_their_code_and_bad_priority_is_skipped(self):
        rows = pandora.merge_active_mods([{"code": "Foo", "active": True, "priority": "x"}, {"code": "foo", "active": True, "priority": None}], {"bar"}, off={"FOO"})
        self.assertEqual([False, False, True, 1], [r["active"] for r in rows] + [rows[2]["priority"]])
        self.assertTrue(all(r["active"] for r in pandora.merge_active_mods(rows, {"FOO"})[:2]))
