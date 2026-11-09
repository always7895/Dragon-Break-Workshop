import unittest
from fixture import FakeMO2, modops


class SnapshotSmoke(FakeMO2, unittest.TestCase):
    def test_snapshot_restore_profile_ini_and_game_root(self):
        profile = self.mo2 / "profiles" / "Smoke"
        profile.mkdir()
        (profile / "plugins.txt").write_text("*Old.esp\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("before\n", encoding="utf-8")
        (self.game / "skse64_loader.exe").write_bytes(b"old")
        mod = self.mo2 / "mods" / "Replace"
        mod.mkdir()
        (mod / "old.txt").write_text("original", encoding="utf-8")
        snap = modops.snapshot(self.ctx, mods=["Replace","Added"],
                               game_files=["skse64_loader.exe", "new_skse.dll"])
        (profile / "plugins.txt").write_text("replaced", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("changed", encoding="utf-8")
        (self.game / "skse64_loader.exe").write_bytes(b"new")
        (self.game / "new_skse.dll").write_bytes(b"added")
        (mod / "old.txt").write_text("changed", encoding="utf-8")
        (self.mo2 / "mods" / "Added").mkdir()
        self.assertGreaterEqual(modops.restore(snap), 6)
        self.assertEqual("*Old.esp\n", (profile / "plugins.txt").read_text(encoding="utf-8"))
        self.assertEqual("before\n", (self.ini / "Skyrim.ini").read_text(encoding="utf-8"))
        self.assertEqual(b"old", (self.game / "skse64_loader.exe").read_bytes())
        self.assertFalse((self.game / "new_skse.dll").exists())
        self.assertFalse((self.mo2 / "mods" / "Added").exists())
        self.assertEqual("original", (mod / "old.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
