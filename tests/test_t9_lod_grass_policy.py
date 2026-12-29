import unittest
from fixture import FakeMO2, modops, put, rtxt, md, ae, at  # noqa: E402
import modops_stability as stability  # noqa: E402

class GrassPolicy(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.ini = self.mo2 / 'overwrite/SKSE/Plugins/GrassControl.ini'
        md(self.ini.parent)
    def values(self): return stability._grass_ini_values(rtxt(self.ini))
    def test_policy_keys_and_fade_follow_cache_status(self):
        put(self.ini, "[GrassConfig]\nUse-grass-cache = false\nExtend-grass-distance = false\nOnly-load-from-cache = false\n")
        at(stability.grass_apply_policy(self.ctx, {"status": "PASS"})["applied"])
        got = self.values()
        for k in ("use-grass-cache", "extend-grass-distance", "only-load-from-cache"): ae("true", got[("grassconfig", k)])
        self.assertNotIn("ballowloadgrass", rtxt(self.ini).casefold())
        put(self.ini, "[GrassConfig]\nUse-grass-cache = true\nExtend-grass-distance = false\nOnly-load-from-cache = true\n")
        at(stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})["applied"])
        got2 = self.values()
        ae(("false", "true", "false"), (got2[("grassconfig", "only-load-from-cache")], got2[("grassconfig", "use-grass-cache")], got2[("grassconfig",
            "extend-grass-distance")]))
        prefs = self.pf("SkyrimPrefs.ini")
        skyrim = self.pf("Skyrim.ini")
        put(prefs, "[Grass]\nfGrassStartFadeDistance = 7000\n")
        put(skyrim, "[Grass]\nfGrassMaxStartFadeDistance = 7000\n")
        put(self.ini, "[GrassConfig]\nUse-grass-cache = false\n")
        stability.grass_apply_policy(self.ctx, {"status": "PASS"})
        ae((2, True), (rtxt(prefs).count("12000"), "12000" in rtxt(skyrim)))
        stability.grass_apply_policy(self.ctx, {"status": "NEEDS_PRECACHE"})
        at(
            ("7000" in rtxt(prefs) and "7000" in rtxt(skyrim))
            and ({"Use-grass-cache", "Extend-grass-distance", "Only-load-from-cache"}) == ({k for _, k, _ in stability.GRASS_POLICY_KEYS})
        )
