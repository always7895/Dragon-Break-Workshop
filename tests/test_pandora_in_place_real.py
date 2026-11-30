import os
import sys
import unittest
import zipfile
from pathlib import Path

from fixture import FakeMO2, modops

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_pandora as pandora

REL = "meshes/actors/character/_1stperson/behaviors/1hm_behavior.hkx"
OLD = "meshes/actors/character/behaviors/older.hkx"


def listing(output, rels):
    (output / "Pandora_Engine").mkdir(parents=True, exist_ok=True)
    (output / "Pandora_Engine" / "PreviousOutput.txt").write_text(
        "\n".join("E:\\G\\Data\\" + r.replace("/", "\\") for r in rels), encoding="utf-8")


def fingerprint(root):
    out = {}
    for p in sorted(root.rglob("*")):
        st = p.stat()
        out[p.relative_to(root).as_posix()] = (
            st.st_size, st.st_mtime_ns, p.read_bytes() if p.is_file() else None)
    return out


class RealInstallOneIsolation(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.cache = self.base / "cache"
        self.cache.mkdir()
        self.ctx.download_cache = self.cache
        archive = self.cache / "orig.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Data/" + REL, b"archive original")
            z.writestr("Data/" + OLD, b"archive older")
        self.row = self.entry("Pandora Src", archive="orig.zip")
        self.assertTrue(modops.install_one(self.ctx, self.row, archive))
        self.folder = self.mo2 / "mods" / "Pandora Src"

    def test_real_install_one_reads_only_and_writes_only_the_sandbox(self):
        (self.folder / REL).write_bytes(b"BFCO generated")  # newer than the receipt
        newer = (self.folder / ".modops-install.json").stat().st_mtime_ns + 10**9  # same-tick write raced the receipt
        os.utime(self.folder / REL, ns=(newer, newer))
        output = self.mo2 / "mods" / "Pandora Output"
        listing(output, [REL])
        before = (fingerprint(self.mo2), fingerprint(self.cache))
        orig = pandora.ArchiveOriginals(self.ctx, modops, {"Pandora Src": self.row})
        try:
            rep = pandora.find_leaked(self.mo2 / "mods", ["Pandora Src"], output, orig)
            self.assertEqual([REL], [r for _m, r, _w, _n in rep["leaked"]])
            self.assertEqual([], rep["unknown"])
            self.assertEqual(b"archive original", orig("Pandora Src", [REL])[REL].read_bytes())
            self.assertEqual(before, (fingerprint(self.mo2), fingerprint(self.cache)))
            kept = orig.tmp
        finally:
            orig.close()
        self.assertFalse(kept.exists())
        self.assertEqual(before, (fingerprint(self.mo2), fingerprint(self.cache)))

    def test_file_older_than_receipt_is_unknown_not_leaked(self):
        receipt = (self.folder / ".modops-install.json").stat().st_mtime_ns
        (self.folder / REL).write_bytes(b"BFCO generated")  # newer: a real leak candidate
        os.utime(self.folder / REL, ns=(receipt + 10**9, receipt + 10**9))
        (self.folder / OLD).write_bytes(b"different variant")
        os.utime(self.folder / OLD, ns=(receipt - 10**9, receipt - 10**9))
        output = self.mo2 / "mods" / "Pandora Output"
        listing(output, [REL, OLD])
        orig = pandora.ArchiveOriginals(self.ctx, modops, {"Pandora Src": self.row})
        try:
            rep = pandora.find_leaked(self.mo2 / "mods", ["Pandora Src"], output, orig)
        finally:
            orig.close()
        self.assertEqual([REL], [r for _m, r, _w, _n in rep["leaked"]])
        self.assertEqual([OLD], [r for _m, r, _why in rep["unknown"]])
        with self.assertRaises(pandora.PandoraInPlaceError):
            pandora.recover_leaked(rep, self.mo2 / "mods", output, None, dry=False)

    def test_all_files_older_than_receipt_skips_reinstall(self):
        receipt = (self.folder / ".modops-install.json").stat().st_mtime_ns
        os.utime(self.folder / REL, ns=(receipt - 10**9, receipt - 10**9))
        output = self.mo2 / "mods" / "Pandora Output"
        listing(output, [REL])

        def boom(mod, rels):
            raise AssertionError("must not reinstall")
        rep = pandora.find_leaked(self.mo2 / "mods", ["Pandora Src"], output, boom)
        self.assertEqual({"leaked": [], "unknown": []}, rep)


if __name__ == "__main__":
    unittest.main()
