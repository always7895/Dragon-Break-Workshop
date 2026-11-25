"""T29: runtime-incompatible DLL guard and LOD output advisory."""
import json
import os
import types
import unittest

from fixture import FakeMO2, modops, ROOT
import modops_lod
from test_smoke_compat import CompatFixture

CATALOG = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
BASE = "TK Dodge SE 3.18"


class TkDodgeCatalogueTests(unittest.TestCase):
    def entry(self):
        return next(e for e in CATALOG["entries"] if e["name"] == BASE)

    def test_old_dll_excluded_and_marked(self):
        entry = self.entry()
        self.assertEqual(["SKSE/Plugins/TKPlugin.dll"], entry["exclude_files"])
        self.assertEqual(entry["exclude_files"], entry["runtime_incompatible_dlls"])
        self.assertEqual(["SKSE/Plugins/TKPlugin.dll"], modops.normalized_exclusions(entry))

    def test_dll_exclusion_needs_incompatible_marker(self):
        entry = {"name": "X", "exclude_files": ["SKSE/Plugins/a.dll"]}
        with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"):
            modops.normalized_exclusions(entry)
        entry["runtime_incompatible_dlls"] = ["SKSE/Plugins/a.dll"]
        self.assertEqual(["SKSE/Plugins/a.dll"], modops.normalized_exclusions(entry))
        entry["exclude_files"] = ["SKSE/Plugins/b.dll"]
        with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"):
            modops.normalized_exclusions(entry)


class IncompatibleDllBlockerTests(CompatFixture, unittest.TestCase):
    def test_marked_dll_blocks_launch(self):
        self.dll("Old Mod", "TKPlugin.dll")
        self.profile(["+Old Mod"])
        row = self.entry("Old Mod")
        row["runtime_incompatible_dlls"] = ["SKSE/Plugins/TKPlugin.dll"]
        report = self.report([row])
        self.assertEqual(["TKPlugin.dll"], [b["plugin"] for b in report["launch_blockers"]])
        with self.assertRaisesRegex(modops.ModopsError, "launch blocked.*TKPlugin"):
            modops.require_compatible_plugins(report)

    def test_legacy_query_dll_blocks_launch(self):
        self.dll("Legacy Mod", "legacy.dll", export="SKSEPlugin_Query")
        self.profile(["+Legacy Mod"])
        report = self.report([self.entry("Legacy Mod")])
        self.assertEqual(1, len(report["launch_blockers"]))
        self.assertIn("RUNTIME_INCOMPATIBLE_DLL", report["launch_blockers"][0]["reason"])

    def test_unmarked_compatible_dll_does_not_block(self):
        self.dll("Good Mod", "good.dll")
        self.profile(["+Good Mod"])
        self.assertEqual([], self.report([self.entry("Good Mod")])["launch_blockers"])

    def test_marker_ignored_once_dll_is_absent(self):
        (self.mo2 / "mods" / "Old Mod").mkdir(parents=True)
        self.profile(["+Old Mod"])
        row = self.entry("Old Mod")
        row["runtime_incompatible_dlls"] = ["SKSE/Plugins/TKPlugin.dll"]
        self.assertEqual([], self.report([row])["launch_blockers"])


class LodAdvisoryTests(FakeMO2, unittest.TestCase):
    SPEC = {"outputs": ["DynDOLOD Output", "TexGen Output", "xLODGen Terrain Output"]}

    def build(self):
        mods = self.mo2 / "mods"
        dyn = mods / "DynDOLOD Output - E115"
        dyn.mkdir(parents=True)
        (dyn / "DynDOLOD.esm").write_bytes(b"x")
        tex = mods / "TexGen Output - E114" / "textures"
        tex.mkdir(parents=True)
        (tex / "a.dds").write_bytes(b"x")
        (mods / "xLODGen Terrain Output - E113" / "meshes").mkdir(parents=True)
        (mods / "Mod A").mkdir()
        return mods

    def test_suffixed_outputs_are_current_then_stale(self):
        mods = self.build()
        for p in mods.rglob("*"):
            if p.is_file():
                os.utime(p, (1000, 1000))
        plug = mods / "Mod A" / "a.esp"
        plug.write_bytes(b"x")
        os.utime(plug, (500, 500))
        enabled = ["Mod A", "DynDOLOD Output - E115", "TexGen Output - E114"]
        status = modops_lod.lod_status(mods, enabled, self.SPEC)
        self.assertEqual("CURRENT", status["status"])
        self.assertEqual(3, len(status["outputs"]))
        os.utime(plug, (2000, 2000))
        status = modops_lod.lod_status(mods, enabled, self.SPEC)
        self.assertEqual(("STALE", ["Mod A"]), (status["status"], status["newer"]))

    def test_no_outputs_is_missing(self):
        (self.mo2 / "mods" / "Mod A").mkdir()
        self.assertEqual("MISSING", modops_lod.lod_status(self.mo2 / "mods", ["Mod A"],
                                                          self.SPEC)["status"])

    def test_outputs_reenabled_after_pgpatcher_hiding(self):
        self.build()
        profile = self.mo2 / "profiles" / "T29"
        profile.mkdir(parents=True)
        text = "+Mod A\n+DynDOLOD Output - E115\n+TexGen Output - E114\n"
        (profile / "modlist.txt").write_text(text, encoding="utf-8")
        (profile / "plugins.txt").write_text("*DynDOLOD.esm\n", encoding="utf-8")
        ctx = types.SimpleNamespace(profile_dir=profile, mo2=self.mo2)
        with modops.lod_outputs_disabled(ctx):
            self.assertIn("-DynDOLOD Output - E115", (profile / "modlist.txt").read_text())
        self.assertEqual(text, (profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual("*DynDOLOD.esm\n", (profile / "plugins.txt").read_text(encoding="utf-8"))
        with self.assertRaises(RuntimeError):
            with modops.lod_outputs_disabled(ctx):
                raise RuntimeError("boom")
        self.assertEqual(text, (profile / "modlist.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
