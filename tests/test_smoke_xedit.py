"""The pinned xEdit is installed once and never trusted after a change."""
import hashlib, unittest, zipfile
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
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
                  mock.patch.object(modops, "download_verified", side_effect=self._download),
                  mock.patch.object(modops, "ensure_7zip", return_value=self.base / "unused 7za.exe")):
            p.start()
            self.addCleanup(p.stop)
        self.downloads = []
    def _download(self, url, path, expected):
        path = Path(path)
        self.downloads.append(path)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.archive.read_bytes())
        modops.check_hash(path, expected)
        return path
    def test_installation_and_refusals(self):
        exe = xedit.ensure_xedit(self.ctx)
        self.assertTrue((exe, exe.read_bytes(), (exe.parent / "LICENSE.txt").read_bytes(), (exe.parent / "Edit Scripts" / "Other.pas").read_bytes(), xedit.ensure_xedit(self.ctx))
                        == (self.ctx.tools / xedit.PIN["path"], self.exe_bytes, b"synthetic distribution notice\n", b"other packaged asset\n", exe) and all(p.is_relative_to(self.ctx.tools / "downloads") for p in self.downloads))
        cache = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        cache.write_bytes(b"tampered cached package")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertEqual(self.exe_bytes, exe.read_bytes())
        exe.write_bytes(b"tampered native executable")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertEqual(b"tampered native executable", exe.read_bytes())
        self.setUp()
        cache2 = self.ctx.tools / "downloads" / xedit.PIN["asset"]
        cache2.parent.mkdir(parents=True)
        cache2.write_bytes(b"corrupt cache")
        with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertTrue(not (self.ctx.tools / xedit.PIN["path"]).exists() and cache2.read_bytes() == b"corrupt cache")
        self.setUp()
        with zipfile.ZipFile(self.archive, "w") as pkg: pkg.writestr("xTESEdit64.exe", b"wrong executable")
        with mock.patch.dict(xedit.PIN, {"sha256": modops.sha256(self.archive)}):
            with self.assertRaises(modops.ModopsError): xedit.ensure_xedit(self.ctx)
        self.assertFalse((self.ctx.tools / xedit.PIN["path"]).exists())
