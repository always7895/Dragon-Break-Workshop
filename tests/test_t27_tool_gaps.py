"""T27 offline tool gaps: Pandora patch activation, hotkey registry, owner-run generators."""
import json, os, unittest
from unittest import mock
from fixture import FakeMO2, ROOT, modops
import modops_lod, modops_pandora as pandora

CATALOG = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
PRESETS = json.loads((ROOT / "config" / "mcm-presets.json").read_text(encoding="utf-8"))
HOTKEYS = json.loads((ROOT / "config" / "hotkey-defaults.json").read_text(encoding="utf-8"))

def make_patch(mods, mod, engine, code, auto="", graphs=("0_master",)):
    folder = mods / mod / engine / "mod" / code
    folder.mkdir(parents=True)
    (folder / "info.ini").write_text(f"name={code}\nauthor=x\nauto={auto}", encoding="utf-8")
    for g in graphs: (folder / g).mkdir()
    return folder

class PandoraPlanTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mods, self.output, self.names = self.mo2 / "mods", self.mo2 / "mods" / "Pandora Output", ["BFCO", "Giant", "Pandora Behaviour Engine v5"]
        make_patch(self.mods, "BFCO", "Nemesis_Engine", "bfco", "BFCO.esp", ("1hm_behavior",))
        make_patch(self.mods, "Giant", "Nemesis_Engine", "giant", "", ("giantbehavior",))
        for code, auto in (("hmce", "Horse.esp"), ("amco", "null"), ("tkuc", "Ultimate.esp")):
            make_patch(self.mods, "Pandora Behaviour Engine v5", "Nemesis_Engine", code, auto)
        (self.output / "Pandora_Engine").mkdir(parents=True)

    write_active = lambda self, rows: (self.output / "Pandora_Engine" / "ActiveMods.json").write_text(json.dumps(rows), encoding="utf-8")

    def test_pandora_plan_verify_and_catalogue(self):
        self.write_active([{"code": c, "active": False, "priority": i + 1} for i, c in enumerate(("bfco", "giant", "hmce", "amco", "tkuc"))])
        p1 = pandora.prepare_active_mods(self.output, self.mods, self.names, {"horse.esp"}, {})
        saved = json.loads((self.output / "Pandora_Engine" / "ActiveMods.json").read_text())
        self.assertEqual((["bfco", "giant", "hmce"], ["bfco", "giant", "hmce"], True, False),
                         (p1["active"], [r["code"] for r in saved if r["active"]], p1["changed"], pandora.prepare_active_mods(self.output, self.mods, self.names, {"horse.esp"}, {})["changed"]))
        (self.output / "Pandora_Engine" / "ActiveMods.json").unlink()
        self.assertEqual(["amco", "bfco"], pandora.prepare_active_mods(self.output, self.mods, self.names, set(), {"activate": ["amco"], "deactivate": ["giant"]})["active"])
        plan = pandora.prepare_active_mods(self.output, self.mods, self.names, set(), {})
        spec = {"verify": {"bfco": {"key_strings": ["BFCO_"], "graphs": ["1hm_behavior"]}, "giant": {"graphs": ["giantbehavior"]}}}
        graphs = self.output / "meshes" / "actors" / "character" / "behaviors"
        graphs.mkdir(parents=True)
        (graphs / "1hm_behavior.hkx").write_bytes(b"xx BFCO_ADTF xx")
        with self.assertRaisesRegex(RuntimeError, "PANDORA_PATCH_MISSING.*giant"): pandora.verify_output(self.output, plan, spec)
        giant = self.output / "meshes" / "actors" / "giant" / "behaviors"
        giant.mkdir(parents=True)
        (giant / "giantbehavior.hkx").write_bytes(b"g")
        self.assertEqual(["bfco", "giant"], pandora.verify_output(self.output, plan, spec))
        (graphs / "1hm_behavior.hkx").write_bytes(b"no marker")
        with self.assertRaisesRegex(RuntimeError, "key string BFCO_"): pandora.verify_output(self.output, plan, spec)
        self.write_active([{"code": "bfco", "active": False, "priority": 1}])
        with self.assertRaisesRegex(RuntimeError, "not active in ActiveMods.json"): pandora.verify_output(self.output, plan, {})
        cs = CATALOG["pandora_patches"]
        self.assertTrue("BFCO_" in cs["verify"]["bfco"]["key_strings"] and "giantbehavior" in cs["verify"]["giant"]["graphs"])

class GenerateWiringTests(FakeMO2, unittest.TestCase):
    def test_generate_writes_active_set_runs_and_verifies(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+BFCO\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*BFCO.esp\n", encoding="utf-8")
        mods, out, seen = self.mo2 / "mods", self.mo2 / "mods" / "Pandora Output", {}
        make_patch(mods, "BFCO", "Nemesis_Engine", "bfco", "BFCO.esp", ("1hm_behavior",))
        self.ctx.pandora = self.base / "pandora.exe"
        self.ctx.pandora.write_bytes(b"p")
        modops.write_json(self.base / "catalog.json", {"pandora_patches": {"verify": {"bfco": {"key_strings": ["BFCO_"]}}}})
        def run(ctx, exe, args, label, done_file=None):
            seen["active"] = json.loads((out / "Pandora_Engine" / "ActiveMods.json").read_text())
            g = out / "meshes" / "actors" / "character" / "behaviors"
            g.mkdir(parents=True, exist_ok=True)
            (g / "1hm_behavior.hkx").write_bytes(seen.get("blob", b"BFCO_x"))
        entries = [self.entry("Pandora Engine")]
        with mock.patch.object(modops, "run_mo2_generator", side_effect=run) as gen, mock.patch.object(modops, "write_profile"):
            self.assertTrue(modops.generate(self.ctx, entries))
            self.assertEqual([{"code": "bfco", "active": True, "priority": 1}], seen["active"])
            self.assertFalse(modops.generate(self.ctx, entries))
            make_patch(mods, "BFCO", "Nemesis_Engine", "extra", "", ("0_master",))
            self.assertTrue(modops.generate(self.ctx, entries) and gen.call_count == 2)
            seen["blob"] = b"missing"
            make_patch(mods, "BFCO", "Nemesis_Engine", "more", "", ("0_master",))
            with self.assertRaisesRegex(modops.ModopsError, "PANDORA_PATCH_MISSING"): modops.generate(self.ctx, entries)

class RegistryCatalogueAndLodTests(FakeMO2, unittest.TestCase):
    def test_hotkeys_presets_readme_catalogue_and_lod(self):
        import modops_mcm
        values, vanilla, modkeys = {}, {int(k) for k in HOTKEYS["vanilla_controls"]}, {r["dik"] for r in HOTKEYS["mod_keys"]}
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        modops_mcm._validate(PRESETS)
        self.assertIn("## Controls", readme)
        for row in HOTKEYS["assignments"]:
            val = PRESETS[row["preset"]][row["section"]][row["key"]]
            self.assertTrue(isinstance(val, int) and val not in values and val not in vanilla and val not in modkeys and 0 < val < 0xDE, row["feature"])
            values[val] = row["feature"]
            self.assertTrue(row["label"] in readme and str(val) in readme)
        keys = {(r["preset"], r["key"]) for r in HOTKEYS["assignments"]}
        for need in (("PhotoMode", "iOpenPhotoModeKey"), ("PhotoMode", "iOpenGalleryKey"), ("Follower Stats", "iHotkey"),
                     ("TrueDirectionalMovement", "uSwitchTargetLeftKey"), ("TrueDirectionalMovement", "uSwitchTargetRightKey"), ("TrueDirectionalMovement", "uTargetLockBehindTargetKey")):
            self.assertIn(need, keys)
        by = {e["name"]: e for e in CATALOG["entries"]}
        self.assertEqual(["SKSE/Plugins/SkyPatcher/leveledList/Darenii Integration/Necrotic Integration.ini"], modops.normalized_exclusions(by["Natural Darenii Spells Integration - SkyPatcher 1.01"]))
        for name, (mod, fid) in {"TK Dodge RE - Script Free v0.55-rc3": (56956, 402680), "Dylbill's Papyrus Functions DbMiscFunctions 10.16": (65410, 835780)}.items():
            self.assertEqual((mod, fid, False), (by[name]["modid"], by[name]["fileid"], "tier" in by[name]))
        self.assertTrue("Dylbill's Papyrus Functions DbMiscFunctions 10.16" in by["Dynamic Crafting Animations 1.2.2"]["requires"]
                        and all(n in by for r in CATALOG["runtime_unsupported"] for n in r["dependants"])
                        and by["EasyNPC Output"]["generation_policy"]["mode"] == "automated" and CATALOG["lod_generation"]["mode"] == "automated" and CATALOG["lod_generation"]["steps"])
        mods, spec = self.mo2 / "mods", {"outputs": ["DynDOLOD Output"], "steps": ["a"], "mode": "owner-run"}
        (mods / "Mod A").mkdir()
        plug = mods / "Mod A" / "a.esp"
        plug.write_bytes(b"x")
        self.assertEqual("MISSING", modops_lod.lod_status(mods, ["Mod A"], spec)["status"])
        (mods / "DynDOLOD Output").mkdir()
        out = mods / "DynDOLOD Output" / "DynDOLOD.esp"
        out.write_bytes(b"x")
        os.utime(out, (1000, 1000))
        os.utime(plug, (2000, 2000))
        st = modops_lod.lod_status(mods, ["Mod A", "DynDOLOD Output"], spec)
        self.assertEqual(("STALE", ["Mod A"]), (st["status"], st["newer"]))
        os.utime(plug, (500, 500))
        self.assertEqual("CURRENT", modops_lod.lod_status(mods, ["Mod A"], spec)["status"])

if __name__ == "__main__":
    unittest.main()
