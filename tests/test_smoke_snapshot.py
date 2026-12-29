import unittest
from fixture import FakeMO2, modops, put, rtxt

class SnapshotSmoke(FakeMO2, unittest.TestCase):
    def test_snapshot_restore_profile_ini_and_game_root(self):
        profile = self.mo2 / 'profiles/Smoke'
        mod = self.mp('Replace')
        profile.mkdir()
        mod.mkdir()
        put(profile / "plugins.txt", "*Old.esp\n")
        put(self.ini / "Skyrim.ini", "before\n")
        put(self.game / "skse64_loader.exe", b"old")
        put(mod / "old.txt", "original")
        snap = modops.snapshot(self.ctx, mods=["Replace", "Added"], game_files=["skse64_loader.exe", "new_skse.dll"])
        put(profile / "plugins.txt", "replaced")
        put(self.ini / "Skyrim.ini", "changed")
        put(self.game / "skse64_loader.exe", b"new")
        put(self.game / "new_skse.dll", b"added")
        put(mod / "old.txt", "changed")
        (self.mp('Added')).mkdir()
        self.assertGreaterEqual(modops.restore(snap), 6)
        self.assertEqual(("*Old.esp\n", "before\n", b"old", False, False, "original"),
                         (rtxt(profile / "plugins.txt"), rtxt(self.ini / "Skyrim.ini"),
                          (self.game / "skse64_loader.exe").read_bytes(), (self.game / "new_skse.dll").exists(), (self.mo2 / "mods" / "Added").exists(), (mod / "old.txt").read_text("utf-8")))
