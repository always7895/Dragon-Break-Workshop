"""T27 offline tool gaps: Pandora patch activation, hotkey registry, owner-run generators."""
import json
import os
import unittest
from unittest import mock

from fixture import FakeMO2, modops, ROOT
import modops_lod
import modops_pandora as pandora

CATALOG = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
PRESETS = json.loads((ROOT / "config" / "mcm-presets.json").read_text(encoding="utf-8"))
HOTKEYS = json.loads((ROOT / "config" / "hotkey-defaults.json").read_text(encoding="utf-8"))


def make_patch(mods, mod, engine, code, auto="", graphs=("0_master",)):
    folder = mods / mod / engine / "mod" / code
    folder.mkdir(parents=True)
    (folder / "info.ini").write_text(f"name={code}\nauthor=x\nauto={auto}", encoding="utf-8")
    for graph in graphs:
        (folder / graph).mkdir()
    return folder


class PandoraPlanTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mods = self.mo2 / "mods"
        make_patch(self.mods, "BFCO", "Nemesis_Engine", "bfco", "BFCO.esp", ("1hm_behavior",))
        make_patch(self.mods, "Giant", "Nemesis_Engine", "giant", "", ("giantbehavior",))
        base = "Pandora Behaviour Engine v5"
        make_patch(self.mods, base, "Nemesis_Engine", "hmce", "Horse.esp")
        make_patch(self.mods, base, "Nemesis_Engine", "amco", "null")
        make_patch(self.mods, base, "Nemesis_Engine", "tkuc", "Ultimate.esp")
        self.output = self.mods / "Pandora Output"
        (self.output / "Pandora_Engine").mkdir(parents=True)
        self.names = ["BFCO", "Giant", base]

    def write_active(self, rows):
        (self.output / "Pandora_Engine" / "ActiveMods.json").write_text(json.dumps(rows), encoding="utf-8")

    def test_shipped_patches_activate_and_builtin_follow_auto(self):
        self.write_active([{"code": c, "active": False, "priority": i + 1}
                           for i, c in enumerate(["bfco", "giant", "hmce", "amco", "tkuc"])])
        plan = pandora.prepare_active_mods(self.output, self.mods, self.names, {"horse.esp"}, {})
        self.assertEqual(["bfco", "giant", "hmce"], plan["active"])
        saved = json.loads((self.output / "Pandora_Engine" / "ActiveMods.json").read_text())
        self.assertEqual(["bfco", "giant", "hmce"], [r["code"] for r in saved if r["active"]])
        self.assertTrue(plan["changed"])
        again = pandora.prepare_active_mods(self.output, self.mods, self.names, {"horse.esp"}, {})
        self.assertFalse(again["changed"])

    def test_missing_file_creates_rows_and_deactivate_wins(self):
        spec = {"activate": ["amco"], "deactivate": ["giant"]}
        plan = pandora.prepare_active_mods(self.output, self.mods, self.names, set(), spec)
        self.assertEqual(["amco", "bfco"], plan["active"])

    def test_verify_passes_with_key_strings_and_fails_without(self):
        plan = pandora.prepare_active_mods(self.output, self.mods, self.names, set(), {})
        spec = {"verify": {"bfco": {"key_strings": ["BFCO_"], "graphs": ["1hm_behavior"]},
                           "giant": {"graphs": ["giantbehavior"]}}}
        graphs = self.output / "meshes" / "actors" / "character" / "behaviors"
        graphs.mkdir(parents=True)
        (graphs / "1hm_behavior.hkx").write_bytes(b"xx BFCO_ADTF xx")
        with self.assertRaisesRegex(RuntimeError, "PANDORA_PATCH_MISSING.*giant"):
            pandora.verify_output(self.output, plan, spec)
        giant = self.output / "meshes" / "actors" / "giant" / "behaviors"
        giant.mkdir(parents=True)
        (giant / "giantbehavior.hkx").write_bytes(b"g")
        self.assertEqual(["bfco", "giant"], pandora.verify_output(self.output, plan, spec))
        (graphs / "1hm_behavior.hkx").write_bytes(b"no marker")
        with self.assertRaisesRegex(RuntimeError, "key string BFCO_"):
            pandora.verify_output(self.output, plan, spec)

    def test_verify_flags_patch_dropped_from_active_file(self):
        plan = pandora.prepare_active_mods(self.output, self.mods, self.names, set(), {})
        self.write_active([{"code": "bfco", "active": False, "priority": 1}])
        with self.assertRaisesRegex(RuntimeError, "not active in ActiveMods.json"):
            pandora.verify_output(self.output, plan, {})

    def test_catalogue_spec_names_real_checks(self):
        spec = CATALOG["pandora_patches"]
        self.assertIn("BFCO_", spec["verify"]["bfco"]["key_strings"])
        self.assertIn("giantbehavior", spec["verify"]["giant"]["graphs"])


class GenerateWiringTests(FakeMO2, unittest.TestCase):
    def test_generate_writes_active_set_runs_and_verifies(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+BFCO\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*BFCO.esp\n", encoding="utf-8")
        mods = self.mo2 / "mods"
        make_patch(mods, "BFCO", "Nemesis_Engine", "bfco", "BFCO.esp", ("1hm_behavior",))
        self.ctx.pandora = self.base / "pandora.exe"
        self.ctx.pandora.write_bytes(b"p")
        spec = {"pandora_patches": {"verify": {"bfco": {"key_strings": ["BFCO_"]}}}}
        modops.write_json(self.base / "catalog.json", spec)
        out = mods / "Pandora Output"
        seen = {}

        def run(ctx, exe, args, label, done_file=None):
            seen["active"] = json.loads((out / "Pandora_Engine" / "ActiveMods.json").read_text())
            graphs = out / "meshes" / "actors" / "character" / "behaviors"
            graphs.mkdir(parents=True, exist_ok=True)
            (graphs / "1hm_behavior.hkx").write_bytes(seen.get("blob", b"BFCO_x"))

        entries = [self.entry("Pandora Engine")]
        with mock.patch.object(modops, "run_mo2_generator", side_effect=run) as gen, \
             mock.patch.object(modops, "write_profile"):
            self.assertTrue(modops.generate(self.ctx, entries))
            self.assertEqual([{"code": "bfco", "active": True, "priority": 1}], seen["active"])
            self.assertFalse(modops.generate(self.ctx, entries))
            # a changed active set reruns Pandora
            make_patch(mods, "BFCO", "Nemesis_Engine", "extra", "", ("0_master",))
            self.assertTrue(modops.generate(self.ctx, entries))
            self.assertEqual(2, gen.call_count)
            seen["blob"] = b"missing"
            make_patch(mods, "BFCO", "Nemesis_Engine", "more", "", ("0_master",))
            with self.assertRaisesRegex(modops.ModopsError, "PANDORA_PATCH_MISSING"):
                modops.generate(self.ctx, entries)


class HotkeyRegistryTests(unittest.TestCase):
    def test_assigned_keys_match_presets_and_do_not_collide(self):
        values = {}
        for row in HOTKEYS["assignments"]:
            value = PRESETS[row["preset"]][row["section"]][row["key"]]
            self.assertIsInstance(value, int, row["feature"])
            self.assertNotIn(value, values, f"{row['feature']} collides with {values.get(value)}")
            values[value] = row["feature"]
        vanilla = {int(k) for k in HOTKEYS["vanilla_controls"]}
        modkeys = {r["dik"] for r in HOTKEYS["mod_keys"]}
        for value, feature in values.items():
            self.assertNotIn(value, vanilla, feature + " hits a vanilla control")
            self.assertNotIn(value, modkeys, feature + " hits a key another mod uses")
            self.assertTrue(0 < value < 0xDE, feature + " is not a keyboard scan code")

    def test_required_features_are_bound(self):
        keys = {(r["preset"], r["key"]) for r in HOTKEYS["assignments"]}
        for need in (("PhotoMode", "iOpenPhotoModeKey"), ("PhotoMode", "iOpenGalleryKey"),
                     ("Follower Stats", "iHotkey"), ("TrueDirectionalMovement", "uSwitchTargetLeftKey"),
                     ("TrueDirectionalMovement", "uSwitchTargetRightKey"),
                     ("TrueDirectionalMovement", "uTargetLockBehindTargetKey")):
            self.assertIn(need, keys)

    def test_presets_validate_and_readme_lists_every_key(self):
        import modops_mcm
        modops_mcm._validate(PRESETS)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("## Controls", readme)
        for row in HOTKEYS["assignments"]:
            self.assertIn(row["label"], readme)
            self.assertIn(str(PRESETS[row["preset"]][row["section"]][row["key"]]), readme)


class CatalogueGapTests(unittest.TestCase):
    def setUp(self):
        self.by = {e["name"]: e for e in CATALOG["entries"]}

    def test_necrotic_ini_excluded_through_catalogue(self):
        entry = self.by["Natural Darenii Spells Integration - SkyPatcher 1.01"]
        self.assertEqual(["SKSE/Plugins/SkyPatcher/leveledList/Darenii Integration/Necrotic Integration.ini"],
                         modops.normalized_exclusions(entry))

    def test_new_nexus_entries_are_pinned_and_dependants_require_them(self):
        pins = {"TK Dodge RE - Script Free v0.55-rc3": (56956, 402680),
                "Actor Value Generator 2.3.6.0": (84743, 801108),
                "Perk Entry Point Extender 2.3.7.0": (91192, 797627),
                "Dylbill's Papyrus Functions DbMiscFunctions 10.16": (65410, 835780)}
        for name, (mod, file) in pins.items():
            self.assertEqual((mod, file), (self.by[name]["modid"], self.by[name]["fileid"]))
            self.assertNotIn("tier", self.by[name])
            if not name.startswith("Dylbill"):
                self.assertIn(name, self.by["TK Dodge RE Addon v3.3.0"]["requires"])
        self.assertIn("Dylbill's Papyrus Functions DbMiscFunctions 10.16",
                      self.by["Dynamic Crafting Animations 1.2.2"]["requires"])

    def test_unsupported_runtime_lists_real_entries(self):
        for row in CATALOG["runtime_unsupported"]:
            for name in row["dependants"]:
                self.assertIn(name, self.by)

    def test_easynpc_and_lod_decisions_recorded(self):
        self.assertEqual("owner-run", self.by["EasyNPC Output"]["generation_policy"]["mode"])
        self.assertEqual("owner-run", CATALOG["lod_generation"]["mode"])
        self.assertTrue(CATALOG["lod_generation"]["steps"])


class LodStatusTests(FakeMO2, unittest.TestCase):
    def test_missing_stale_current(self):
        mods = self.mo2 / "mods"
        spec = {"outputs": ["DynDOLOD Output"], "steps": ["a"], "mode": "owner-run"}
        (mods / "Mod A").mkdir()
        plug = mods / "Mod A" / "a.esp"
        plug.write_bytes(b"x")
        self.assertEqual("MISSING", modops_lod.lod_status(mods, ["Mod A"], spec)["status"])
        (mods / "DynDOLOD Output").mkdir()
        out = mods / "DynDOLOD Output" / "DynDOLOD.esp"
        out.write_bytes(b"x")
        os.utime(out, (1000, 1000))
        os.utime(plug, (2000, 2000))
        status = modops_lod.lod_status(mods, ["Mod A", "DynDOLOD Output"], spec)
        self.assertEqual(("STALE", ["Mod A"]), (status["status"], status["newer"]))
        os.utime(plug, (500, 500))
        self.assertEqual("CURRENT", modops_lod.lod_status(mods, ["Mod A"], spec)["status"])


if __name__ == "__main__":
    unittest.main()
