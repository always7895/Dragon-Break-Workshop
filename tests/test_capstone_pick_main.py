import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_sources as src


def mains(*rows):
    return [{"fileId": i, "name": n, "category": "MAIN"} for i, n in rows]


class PickMainSupplements(unittest.TestCase):
    def pick(self, files, tier=None):
        return src._pick_main(files, tier)["fileId"]

    def test_base_beats_newer_supplement(self):
        for rows in (((100, "Main v1.0"), (250, "Missing Meshes Fix (DOWNLOAD AFTER MAIN FILE)")),
                     ((100, "Main 4.6"), (150, "4.7 Update")),
                     ((100, "Skyrim 202X Part 1"), (300, "Skyrim 202X Other PART 3")),
                     ((100, "Pelts o Plenty Main"), (200, "Pelts o Plenty - Resources")),
                     ((100, "Draugr Weaponry"), (200, "Draugr Weaponry Replacer Add-on"))):
            self.assertEqual(100, self.pick(mains(*rows)), rows)

    def test_lone_or_all_supplement_mains_still_pick_newest(self):
        self.assertEqual(7, self.pick(mains((7, "Scrambled Bugs - Hotfix"))))
        self.assertEqual(8, self.pick(mains((8, "Foo Compatibility Patch"))))
        self.assertEqual(20, self.pick(mains((10, "Foo Patch 1.0"), (20, "Foo Patch 1.1"))))
        self.assertIsNone(src._pick_main([]))

    def test_description_never_demotes_a_real_main(self):
        files = [{"fileId": 50, "name": "Mod", "category": "MAIN", "description": ""},
                 {"fileId": 100, "name": "Mod", "category": "MAIN", "description": "Includes optional bug fixes; download Part 2 for 4K"},
                 {"fileId": 200, "name": "Mod Part 2", "category": "MAIN", "description": ""}]
        self.assertEqual(100, self.pick(files))

    def test_texture_tier_still_wins(self):
        files = mains((1, "Trees 1K"), (2, "Trees 2K"), (3, "Trees 4K"))
        self.assertEqual([1, 2, 3], [self.pick(files, t) for t in ("1K", "2K", "4K")])
        self.assertEqual(3, self.pick(files))


    def test_4k_rejects_reduced_and_low_res_variants(self):
        for low in ("Trees Reduced", "Trees with low-res-textures", "Trees Mid Quality Pack", "Trees x1024", "Trees 512", "Trees FPS Boost", "Trees Downscaled 1K"):
            self.assertEqual(2, self.pick(mains((1, low), (2, "Trees Main")), "4K"), low)
        self.assertEqual(3, self.pick(mains((3, "Trees 4K Cubemaps"), (4, "Trees Lite")), "4K"))
        self.assertTrue(all(src._LOW_4K.search(n) for n in ("Skyrim with low res", "Low_Res_Textures", "Mid-Quality-Pack", "FPS-Boost", "x1024")))
        self.assertFalse(any(src._LOW_4K.search(n) for n in ("Lowres Rocks", "Trees 4K", "Version 5120", "Cubemaps")))


if __name__ == "__main__":
    unittest.main()
