"""T29: runtime-incompatible DLL guard and LOD output advisory."""
import json, os, types, unittest
from fixture import FakeMO2, modops, ROOT
import modops_lod
from test_smoke_compat import CompatFixture
CATALOG = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
class TkDodgeCatalogueTests(unittest.TestCase):
    def test_old_dll_excluded_and_marker_required(self):
        entry = next(e for e in CATALOG["entries"] if e["name"] == "TK Dodge SE 3.18")
        self.assertEqual(["SKSE/Plugins/TKPlugin.dll"], entry["exclude_files"])
        self.assertEqual(entry["exclude_files"], entry["runtime_incompatible_dlls"])
        self.assertEqual(["SKSE/Plugins/TKPlugin.dll"], modops.normalized_exclusions(entry))
        bad = {"name": "X", "exclude_files": ["SKSE/Plugins/a.dll"]}
        self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES", lambda: modops.normalized_exclusions(bad))
        bad["runtime_incompatible_dlls"] = ["SKSE/Plugins/a.dll"]
        self.assertEqual(["SKSE/Plugins/a.dll"], modops.normalized_exclusions(bad))
        bad["exclude_files"] = ["SKSE/Plugins/b.dll"]
        self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES", lambda: modops.normalized_exclusions(bad))
class IncompatibleDllBlockerTests(CompatFixture, unittest.TestCase):
    def test_incompatible_dll_blocking_rules(self):
        self.dll("Old Mod", "TKPlugin.dll")
        self.profile(["+Old Mod"])
        row = self.entry("Old Mod", runtime_incompatible_dlls=["SKSE/Plugins/TKPlugin.dll"])
        report = self.report([row])
        self.assertEqual(["TKPlugin.dll"], [b["plugin"] for b in report["launch_blockers"]])
        self.assertRaisesRegex(modops.ModopsError, "launch blocked.*TKPlugin", lambda: modops.require_compatible_plugins(report))
        self.setUp()
        self.dll("Legacy Mod", "legacy.dll", export="SKSEPlugin_Query")
        self.profile(["+Legacy Mod"])
        blockers = self.report([self.entry("Legacy Mod")])["launch_blockers"]
        self.assertEqual(1, len(blockers))
        self.assertIn("RUNTIME_INCOMPATIBLE_DLL", blockers[0]["reason"])
        self.setUp()
        self.dll("Good Mod", "good.dll")
        self.profile(["+Good Mod"])
        self.assertEqual([], self.report([self.entry("Good Mod")])["launch_blockers"])
        self.setUp()
        (self.mo2 / "mods" / "Old Mod").mkdir(parents=True)
        self.profile(["+Old Mod"])
        self.assertEqual([], self.report([self.entry("Old Mod", runtime_incompatible_dlls=["SKSE/Plugins/TKPlugin.dll"])])["launch_blockers"])
class LodAdvisoryTests(FakeMO2, unittest.TestCase):
    SPEC = {"outputs": ["DynDOLOD Output", "TexGen Output", "xLODGen Terrain Output"]}
    def build(self):
        mods = self.mo2 / "mods"
        for rel, data in (("DynDOLOD Output - E115/DynDOLOD.esm", b"x"), ("TexGen Output - E114/textures/a.dds", b"x")):
            p = mods / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        (mods / "xLODGen Terrain Output - E113/meshes").mkdir(parents=True)
        (mods / "Mod A").mkdir()
        return mods
    def test_lod_status_and_pgpatcher_hiding(self):
        mods = self.build()
        for p in mods.rglob("*"):
            if p.is_file():
                os.utime(p, (1000, 1000))
        plug = mods / "Mod A" / "a.esp"
        plug.write_bytes(b"x")
        os.utime(plug, (500, 500))
        enabled = ["Mod A", "DynDOLOD Output - E115", "TexGen Output - E114"]
        status = modops_lod.lod_status(mods, enabled, self.SPEC)
        self.assertEqual(("CURRENT", 3), (status["status"], len(status["outputs"])))
        os.utime(plug, (2000, 2000))
        status = modops_lod.lod_status(mods, enabled, self.SPEC)
        self.assertEqual(("STALE", ["Mod A"]), (status["status"], status["newer"]))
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
        self.setUp()
        (self.mo2 / "mods" / "Mod A").mkdir()
        self.assertEqual("MISSING", modops_lod.lod_status(self.mo2 / "mods", ["Mod A"], self.SPEC)["status"])
if __name__ == "__main__":
    unittest.main()
