import unittest
from fixture import FakeMO2, modops

class SnapshotSmoke(FakeMO2, unittest.TestCase):
    def test_snapshot_restore_profile_ini_and_game_root(self):
        profile, mod = self.mo2 / "profiles" / "Smoke", self.mo2 / "mods" / "Replace"
        profile.mkdir()
        mod.mkdir()
        (profile / "plugins.txt").write_text("*Old.esp\n", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("before\n", encoding="utf-8")
        (self.game / "skse64_loader.exe").write_bytes(b"old")
        (mod / "old.txt").write_text("original", encoding="utf-8")
        snap = modops.snapshot(self.ctx, mods=["Replace", "Added"], game_files=["skse64_loader.exe", "new_skse.dll"])
        (profile / "plugins.txt").write_text("replaced", encoding="utf-8")
        (self.ini / "Skyrim.ini").write_text("changed", encoding="utf-8")
        (self.game / "skse64_loader.exe").write_bytes(b"new")
        (self.game / "new_skse.dll").write_bytes(b"added")
        (mod / "old.txt").write_text("changed", encoding="utf-8")
        (self.mo2 / "mods" / "Added").mkdir()
        self.assertGreaterEqual(modops.restore(snap), 6)
        self.assertEqual(("*Old.esp\n", "before\n", b"old", False, False, "original"),
                         ((profile / "plugins.txt").read_text(encoding="utf-8"), (self.ini / "Skyrim.ini").read_text(encoding="utf-8"),
                          (self.game / "skse64_loader.exe").read_bytes(), (self.game / "new_skse.dll").exists(), (self.mo2 / "mods" / "Added").exists(), (mod / "old.txt").read_text(encoding="utf-8")))

if __name__ == "__main__":
    unittest.main()
