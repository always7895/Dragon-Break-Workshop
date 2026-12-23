import json
import re
import time
import unittest
from pathlib import Path
import fixture  # noqa: F401  a quiet PC

CFG = Path(__file__).resolve().parents[1] / "config" / "renewal-slots.json"


class RenewalExcludes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = CFG.read_bytes()
        assert b"\r\n" not in raw, "renewal-slots.json must use LF"
        cls.pats = [re.compile(p, re.I) for p in json.loads(raw.decode("utf-8"))["exclude_patterns"]]

    def hit(self, s):
        # same match as modops_sources: name + " " + summary, any pattern, case-insensitive
        return any(p.search(s) for p in self.pats)

    def test_positive_exclusions(self):
        for s in ("Dodge - MCO (DMCO)", "Combat Pathing Revolution VR", "Valhalla Combat - Spanish (S)",
                  "(SGC) SkySA - Combat Behavior Compulsion", "Complete Widescreen Fix for Vanilla and SkyUI",
                  "Dynamic Animation Replacer", "Nemesis Unlimited Behavior Engine", "SSEEdit",
                  "Sovngarde - A Nordic Font", "VRIK Player Avatar", "MCO Attack Moveset", ".NET Script Framework",
                  "Ultrawide UI Patch", "Traducao PT-BR", "Some Mod German translation",
                  # name + "\n" summary: modops_sources matches without re.S
                  "Combat Pathing Revolution\nVR edition only", "Elden Rim Moveset\nRequires Attack - MCO-DXP",
                  "Sovngarde\nA Nordic Font", "SkyUI - Traduzione Italiana", "SkyUI - Traduction Française",
                  "USSEP - Traducción al Español", "SkyUI - Deutsche Übersetzung", "SkyUI - Dutch vertaal",
                  "SkyUI - Dutch vertaling"):
            self.assertTrue(self.hit(s), s)

    def test_negative_counterexamples(self):
        for s in ("For Honor in Skyrim (MCO I SCAR I BFCO)", "Moveset (MCO | SCAR | BFCO)",
                  "Combat Pathing Revolution SE/AE/VR", "Crash Logger SSE AE VR - PDB support",
                  "NORDIC UI - Interface Overhaul - CHT Translation", "SkyUI", "Open Animation Replacer",
                  "Pandora Behaviour Engine", "Community Shaders", "SSE Engine Fixes", "Widescreen Scale Removed",
                  "Nemesis Creature Behaviour Compatibility", "Scaleform Translation Plus Plus NG",
                  # modern 1.7.104 mods whose summary names a legacy tool or variant
                  "Open Animation Replacer Modern replacement for Dynamic Animation Replacer.",
                  "Pandora Behaviour Engine+ Fast replacement for Nemesis Unlimited Behavior Engine.",
                  "SSE Engine Fixes Supersedes SSE Fixes and DLL Plugin Loader.",
                  "Crash Logger SSE AE VR Port of .NET Script Framework crash logger.",
                  "Example Quest Mod Cleaned with SSEEdit. For 1.5.97 install Backported Extended ESL Support.",
                  "Valhalla Combat Compatible with MCO and SkySA.",
                  "Untarnished UI Supports 16:9 and 21:9 ultrawide monitors.",
                  "MCM Helper Includes English, French, German, and Spanish translations.",
                  "Spell Wheel Redux Works in VR and flatrim.",
                  "CHT Font Overhaul Traditional Chinese font pack. Replaces Sovngarde font.",
                  "Combat Pathing VR\nSupports SE and AE", "For Honor MCO\nIncludes official BFCO conversion",
                  "Animated Armoury icons. Unfortunately, Animated Armoury conflicts with MCO, and the",
                  "Vanargand Sneak Thrust Attacks. Standard version and SkySA version."):
            self.assertFalse(self.hit(s), s)

    def test_no_redos(self):
        evil = ["a " * 5000 + "VR", "MCO " * 3000, "Sovngarde " * 3000, ("x" * 20000) + " 21:9", "Font " * 3000 + "Sovngarde",
                "a" * 50000, "Sovngarde. " * 4000 + "Font", "includes " * 5000 + "German translation",
                "Port of " * 6000 + ".NET Script Framework", "replaces " * 5000 + "DMCO", "a\n" * 20000 + "VR"]
        t = time.process_time()
        for s in evil:
            for p in self.pats:
                p.search(s)
        self.assertLess(time.process_time() - t, 1.5)

    def test_run29d_scar_ae_support_orphan_dll(self):
        import sys
        sys.path.insert(0, str(CFG.parents[1] / "tools"))
        import modops_sources
        blocked = modops_sources.blocked_fn()
        self.assertTrue(blocked({"modid": 77285, "name": "SCAR AE Support"}) and self.hit("SCAR AE Support"))
        for s in ("BFCO - elden rim moveset collection (SCAR)", "For Honor in Skyrim (MCO I SCAR I BFCO)"):
            self.assertFalse(self.hit(s) or blocked({"modid": 1, "name": s}), s)

    def test_run29e_dtry_plugin_updates_orphan_hitstop_dll(self):
        import sys
        sys.path.insert(0, str(CFG.parents[1] / "tools"))
        import modops_sources
        blocked = modops_sources.blocked_fn()
        self.assertTrue(blocked({"modid": 85740, "name": "dTry Plugin Updates"}) and self.hit("dTry Plugin Updates"))
        for s in ("Precision", "BFCO - Attack Behavior Framework", "dTry Key Utils"):
            self.assertFalse(self.hit(s) or blocked({"modid": 1, "name": s}), s)


if __name__ == "__main__":
    unittest.main()
