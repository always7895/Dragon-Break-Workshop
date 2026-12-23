import os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_pandora as pandora

REL, OTHER = "meshes/actors/character/_1stperson/behaviors/1hm_behavior.hkx", "meshes/actors/character/behaviors/other.hkx"

class InPlaceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mods, self.store, self.output = self.root / "mods", self.root / "store", self.root / "mods" / "Pandora Output"
        for rel in (REL, OTHER, "meshes/actors/readme.txt"): self.write("TK", rel, b"orig " + rel.encode())
        self.write("Pandora Output", REL, b"last output")
    def write(self, mod, rel, data):
        (p := self.mods / mod / rel).parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    def live(self, rel, mod="TK"): return (self.mods / mod / rel).read_bytes()
    def keep(self): pandora.keep_originals(self.mods, ["TK", "Gone", "Pandora Output"], self.store)
    def back(self): return [(m["mod"], m["path"]) for m in pandora.put_originals_back(self.mods, self.output, self.store)]

    def test_a_file_written_in_place_moves_to_the_output_without_any_archive(self):
        self.keep()
        self.assertEqual(sorted((REL, OTHER)), sorted(p.relative_to(self.store / "TK").as_posix() for p in self.store.rglob("*") if p.is_file()))
        self.write("TK", REL, b"generated"), os.utime(self.mods / "TK" / OTHER, (1, 1))
        self.assertEqual(([("TK", REL)], b"orig " + REL.encode(), b"generated", b"orig " + OTHER.encode(), False), (self.back(), self.live(REL), self.live(REL, "Pandora Output"), self.live(OTHER), self.store.exists()))
        self.assertEqual([], self.back())  # nothing kept, nothing to do

    def test_a_killed_run_is_finished_later_but_never_over_a_newer_install(self):
        self.keep()
        self.write("TK", REL, b"generated")
        with mock.patch.object(pandora, "_copy_atomic", side_effect=OSError("locked")), self.assertRaises(pandora.PandoraInPlaceError): self.back()
        self.assertTrue(self.store.is_dir() and self.live(REL) == b"generated")  # the copies outlive the failure
        self.assertEqual(([("TK", REL)], b"orig " + REL.encode()), (self.back(), self.live(REL)))
        self.keep()
        self.write("TK", REL, b"new version"), self.write("TK", ".modops-install.json", b"{}")
        os.utime(self.mods / "TK" / ".modops-install.json", (9e9, 9e9))
        self.assertEqual(([], b"new version"), (self.back(), self.live(REL)))

class MergeActiveMods(unittest.TestCase):
    def test_case_variants_follow_their_code_and_bad_priority_is_skipped(self):
        rows = pandora.merge_active_mods([{"code": "Foo", "active": True, "priority": "x"}, {"code": "foo", "active": True, "priority": None}], {"bar"}, off={"FOO"})
        self.assertEqual([False, False, True, 1], [r["active"] for r in rows] + [rows[2]["priority"]])
        self.assertTrue(all(r["active"] for r in pandora.merge_active_mods(rows, {"FOO"})[:2]))
