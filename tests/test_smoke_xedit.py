import hashlib, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, po, put, rbytes, md, ae, at
import modops_xedit as xedit

FAKE_EXE = "synthetic program"
digest = lambda data: hashlib.sha256(data).hexdigest()

class XeditConsumerSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.tools = self.base.resolve() / "tools with spaces"
        self.exe_bytes, self.archive = FAKE_EXE.encode("utf-8"), self.base / "synthetic package.zip"
        with zipfile.ZipFile(self.archive, "w") as pkg:
            pkg.writestr("xTESEdit64.exe", self.exe_bytes)
            pkg.writestr("LICENSE.txt", b"synthetic distribution notice\n")
            pkg.writestr("Edit Scripts/Other.pas", b"other packaged asset\n")
        for p in (mock.patch.dict(xedit.PIN, {"asset": "synthetic package.zip", "sha256": modops.sha256(self.archive), "exe_sha256": digest(self.exe_bytes)}),
                  po(modops, "download_verified", se=self._download),
                  po(modops, "ensure_7zip", self.base / "unused 7za.exe")):
            p.start()
            self.addCleanup(p.stop)
        self.downloads = []
    def _download(self, url, path, expected):
        path = Path(path)
        self.downloads.append(path)
        if not path.exists():
            put(path, rbytes(self.archive))
        modops.check_hash(path, expected)
        return path
    def test_installation_and_refusals(self):
        exe = xedit.ensure_xedit(self.ctx)
        at((exe, rbytes(exe), rbytes(exe.parent / "LICENSE.txt"), rbytes(exe.parent / 'Edit Scripts/Other.pas'), xedit.ensure_xedit(self.ctx))
                        == (self.ctx.tools / xedit.PIN["path"], self.exe_bytes, b"synthetic distribution notice\n", b"other packaged asset\n", exe) and all(p.is_relative_to(self.ctx.tools / "downloads") for p in self.downloads))
        cache = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        put(cache, b"tampered cached package")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        ae(self.exe_bytes, rbytes(exe))
        put(exe, b"tampered native executable")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        ae(b"tampered native executable", rbytes(exe))
        self.setUp()
        cache2 = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        md(cache2.parent)
        put(cache2, b"corrupt cache")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        at(not (self.ctx.tools / xedit.PIN["path"]).exists() and rbytes(cache2) == b"corrupt cache")
        self.setUp()
        with zipfile.ZipFile(self.archive, "w") as pkg: pkg.writestr("xTESEdit64.exe", b"wrong executable")
        with mock.patch.dict(xedit.PIN, {"sha256": modops.sha256(self.archive)}):
            with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())
