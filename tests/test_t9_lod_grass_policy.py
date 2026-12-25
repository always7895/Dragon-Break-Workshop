"""P3-T9: the TexGen exit prompt and the grass consumption policy."""
import json, sys, tempfile, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops  # noqa: E402
import modops_uiqa  # noqa: E402
import modops_stability as stability  # noqa: E402





class GrassPolicy(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.ini = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"
        self.ini.parent.mkdir(parents=True)
    def values(self): return stability._grass_ini_values(self.ini.read_text(encoding="utf-8"))
    def test_policy_keys_and_fade_follow_cache_status(self):
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\nExtend-grass-distance = false\nOnly-load-from-cache = false\n", encoding="utf-8")
        self.assertTrue(stability.grass_apply_policy(self.ctx, {"status": "PASS"})["applied"])
        got = self.values()
        for k in ("use-grass-cache", "extend-grass-distance", "only-load-from-cache"): self.assertEqual("true", got[("grassconfig", k)])
        self.assertNotIn("ballowloadgrass", self.ini.read_text(encoding="utf-8").casefold())
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = true\nExtend-grass-distance = false\nOnly-load-from-cache = true\n", encoding="utf-8")
        self.assertTrue(stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})["applied"])
        got2 = self.values()
        self.assertEqual(("false", "true", "false"), (got2[("grassconfig", "only-load-from-cache")], got2[("grassconfig", "use-grass-cache")], got2[("grassconfig", "extend-grass-distance")]))
        prefs, skyrim = self.ctx.profile_dir / "SkyrimPrefs.ini", self.ctx.profile_dir / "Skyrim.ini"
        prefs.write_text("[Grass]\nfGrassStartFadeDistance = 7000\n", encoding="utf-8")
        skyrim.write_text("[Grass]\nfGrassMaxStartFadeDistance = 7000\n", encoding="utf-8")
        self.ini.write_text("[GrassConfig]\nUse-grass-cache = false\n", encoding="utf-8")
        stability.grass_apply_policy(self.ctx, {"status": "PASS"})
        self.assertEqual((2, True), (prefs.read_text(encoding="utf-8").count("12000"), "12000" in skyrim.read_text(encoding="utf-8")))
        stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})
        self.assertTrue("7000" in prefs.read_text(encoding="utf-8") and "7000" in skyrim.read_text(encoding="utf-8"))
        self.assertEqual({"Use-grass-cache", "Extend-grass-distance", "Only-load-from-cache"}, {k for _, k, _ in stability.GRASS_POLICY_KEYS})
