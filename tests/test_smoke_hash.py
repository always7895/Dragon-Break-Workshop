import io, unittest, zipfile
from unittest import mock
from fixture import FakeMO2, modops

class FakeResponse(io.BytesIO):
    pass

class HashSmoke(FakeMO2, unittest.TestCase):
    def test_verified_download_and_traversal_guards(self):
        file = self.base / "incoming.zip"
        with mock.patch.object(modops.urllib.request, "urlopen", return_value=FakeResponse(b"archive")), self.assertRaisesRegex(modops.ModopsError, "SHA256 mismatch"):
            modops.download_verified("https://example.com/x.zip", file, "0" * 64)
        self.assertFalse(file.exists() or (self.base / "incoming.zip.part").exists())
        archive = self.base / "evil.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("../outside.txt", b"bad")
        with self.assertRaises(modops.ModopsError):
            modops.extract(archive, self.base / "extract")
        self.assertFalse((self.base / "outside.txt").exists())

if __name__ == "__main__":
    unittest.main()
