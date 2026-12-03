import os
import sys
import unittest
import zipfile
from pathlib import Path

from fixture import FakeMO2, modops
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_pandora as pandora  # noqa: E402

REL = "meshes/actors/character/_1stperson/behaviors/1hm_behavior.hkx"
OLD = "meshes/actors/character/behaviors/older.hkx"

def listing(output, rels):
    (output / "Pandora_Engine").mkdir(parents=True, exist_ok=True)
    (output / "Pandora_Engine/PreviousOutput.txt").write_text("\n".join("E:\\G\\Data\\" + r.replace("/", "\\") for r in rels), encoding="utf-8")

def fingerprint(root):
    return {p.relative_to(root).as_posix(): ((st := p.stat()).st_size, st.st_mtime_ns, p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}

class RealInstallOneIsolation(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.cache = self.base / "cache"
        self.cache.mkdir()
        self.ctx.download_cache = self.cache
        arc = self.cache / "orig.zip"
        with zipfile.ZipFile(arc, "w") as z:
            z.writestr("Data/" + REL, b"archive original")
            z.writestr("Data/" + OLD, b"archive older")
        self.row = self.entry("Pandora Src", archive="orig.zip")
        self.assertTrue(modops.install_one(self.ctx, self.row, arc))
        self.folder = self.mo2 / "mods/Pandora Src"

    def test_sandbox_isolation_older_unknown_and_skip_reinstall(self):
        rec_ns = (self.folder / ".modops-install.json").stat().st_mtime_ns
        (self.folder / REL).write_bytes(b"BFCO generated")
        os.utime(self.folder / REL, ns=(rec_ns + 10**9, rec_ns + 10**9))
        output = self.mo2 / "mods/Pandora Output"
        listing(output, [REL])
        before = (fingerprint(self.mo2), fingerprint(self.cache))
        orig = pandora.ArchiveOriginals(self.ctx, modops, {"Pandora Src": self.row})
        try:
            rep = pandora.find_leaked(self.mo2 / "mods", ["Pandora Src"], output, orig)
            self.assertEqual(([REL], [], b"archive original", before),
                             ([r for _m, r, _w, _n in rep["leaked"]], rep["unknown"], orig("Pandora Src", [REL])[REL].read_bytes(),
                              (fingerprint(self.mo2), fingerprint(self.cache))))
            kept = orig.tmp
        finally:
            orig.close()
        self.assertEqual((False, before), (kept.exists(), (fingerprint(self.mo2), fingerprint(self.cache))))
        (self.folder / OLD).write_bytes(b"different variant")
        os.utime(self.folder / OLD, ns=(rec_ns - 10**9, rec_ns - 10**9))
        listing(output, [REL, OLD])
        orig2 = pandora.ArchiveOriginals(self.ctx, modops, {"Pandora Src": self.row})
        try:
            rep2 = pandora.find_leaked(self.mo2 / "mods", ["Pandora Src"], output, orig2)
        finally:
            orig2.close()
        self.assertEqual(([REL], [OLD]), ([r for _m, r, _w, _n in rep2["leaked"]], [r for _m, r, _why in rep2["unknown"]]))
        with self.assertRaises(pandora.PandoraInPlaceError):
            pandora.recover_leaked(rep2, self.mo2 / "mods", output, None, dry=False)
        os.utime(self.folder / REL, ns=(rec_ns - 10**9, rec_ns - 10**9))
        listing(output, [REL])
        self.assertEqual({"leaked": [], "unknown": []}, pandora.find_leaked(
            self.mo2 / "mods", ["Pandora Src"], output, lambda m, r: (_ for _ in ()).throw(AssertionError("must not reinstall"))))

if __name__ == "__main__":
    unittest.main()
