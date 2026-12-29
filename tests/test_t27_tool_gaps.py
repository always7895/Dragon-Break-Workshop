import json, unittest
from unittest import mock
from fixture import FakeMO2, ROOT, modops, po, put, rjson, rtxt, md, ae, ain, at
import modops_pandora as pandora

CATALOG = rjson(ROOT / 'config/modlist-catalog.json')
PRESETS = rjson(ROOT / 'config/mcm-presets.json')
HOTKEYS = rjson(ROOT / 'config/hotkey-defaults.json')

def make_patch(mods, mod, engine, code, auto="", graphs=("0_master",)):
    folder = mods / mod / engine / "mod" / code
    md(folder)
    put(folder / "info.ini", f"name={code}\nauthor=x\nauto={auto}")
    for g in graphs: (folder / g).mkdir()
    return folder

class PandoraPlanTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mods, self.output, self.names = self.mo2 / "mods", self.mp('Pandora Output'), ["BFCO", "Giant", "Pandora Behaviour Engine v5"]
        make_patch(self.mods, "BFCO", "Nemesis_Engine", "bfco", "BFCO.esp", ("1hm_behavior",))
        make_patch(self.mods, "Giant", "Nemesis_Engine", "giant", "", ("giantbehavior",))
        for code, auto in (("hmce", "Horse.esp"), ("amco", "null"), ("tkuc", "Ultimate.esp")):
            make_patch(self.mods, "Pandora Behaviour Engine v5", "Nemesis_Engine", code, auto)
        md(self.output / "Pandora_Engine")

    write_active = lambda self, rows: (self.output / 'Pandora_Engine/ActiveMods.json').write_text(json.dumps(rows), "utf-8")

    def test_pandora_plan_verify_and_catalogue(self):
        self.write_active([{"code": c, "active": False, "priority": i + 1} for i, c in enumerate(("bfco", "giant", "hmce", "amco", "tkuc"))])
        p1 = pandora.prepare_active_mods(self.output, self.mods, self.names, {"horse.esp"}, {})
        saved = rjson(self.output / 'Pandora_Engine/ActiveMods.json')
        ae((["bfco", "giant", "hmce"], ["bfco", "giant", "hmce"], True, False),
                         (p1["active"], [r["code"] for r in saved if r["active"]], p1["changed"], pandora.prepare_active_mods(self.output, self.mods, self.names, {"horse.esp"}, {})["changed"]))
        (self.output / 'Pandora_Engine/ActiveMods.json').unlink()
        ae(["amco", "bfco"], pandora.prepare_active_mods(self.output, self.mods, self.names, set(), {"activate": ["amco"], "deactivate": ["giant"]})["active"])
        plan = pandora.prepare_active_mods(self.output, self.mods, self.names, set(), {})
        spec = {"verify": {"bfco": {"key_strings": ["BFCO_"], "graphs": ["1hm_behavior"]}, "giant": {"graphs": ["giantbehavior"]}}}
        graphs = self.output / 'meshes/actors/character/behaviors'
        md(graphs)
        put(graphs / "1hm_behavior.hkx", b"xx BFCO_ADTF xx")
        with self.assertRaisesRegex(RuntimeError, "PANDORA_PATCH_MISSING.*giant"): pandora.verify_output(self.output, plan, spec)
        giant = self.output / 'meshes/actors/giant/behaviors'
        md(giant)
        put(giant / "giantbehavior.hkx", b"g")
        ae(["bfco", "giant"], pandora.verify_output(self.output, plan, spec))
        put(graphs / "1hm_behavior.hkx", b"no marker")
        with self.assertRaisesRegex(RuntimeError, "key string BFCO_"): pandora.verify_output(self.output, plan, spec)
        self.write_active([{"code": "bfco", "active": False, "priority": 1}])
        with self.assertRaisesRegex(RuntimeError, "not active in ActiveMods.json"): pandora.verify_output(self.output, plan, {})
        cs = CATALOG["pandora_patches"]
        at("BFCO_" in cs["verify"]["bfco"]["key_strings"] and "giantbehavior" in cs["verify"]["giant"]["graphs"])

class GenerateWiringTests(FakeMO2, unittest.TestCase):
    def test_generate_writes_active_set_runs_and_verifies(self):
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+BFCO\n")
        put(self.pf("plugins.txt"), "*BFCO.esp\n")
        mods = self.mo2 / "mods"
        out = self.mp('Pandora Output')
        seen = {}
        make_patch(mods, "BFCO", "Nemesis_Engine", "bfco", "BFCO.esp", ("1hm_behavior",))
        self.ctx.pandora = self.base / "pandora.exe"
        put(self.ctx.pandora, b"p")
        modops.write_json(self.base / "catalog.json", {"pandora_patches": {"verify": {"bfco": {"key_strings": ["BFCO_"]}}}})
        def run(ctx, exe, args, label, done_file=None):
            seen["active"] = rjson(out / 'Pandora_Engine/ActiveMods.json')
            g = out / 'meshes/actors/character/behaviors'
            md(g)
            put(g / "1hm_behavior.hkx", seen.get("blob", b"BFCO_x"))
        entries = [self.entry("Pandora Engine")]
        with po(modops, "run_mo2_generator", se=run) as gen, po(modops, "write_profile"):
            at(
                (modops.generate(self.ctx, entries)) and ([{"code": "bfco", "active": True, "priority": 1}]) == (seen["active"])
                and not (modops.generate(self.ctx, entries))
            )
            make_patch(mods, "BFCO", "Nemesis_Engine", "extra", "", ("0_master",))
            at(modops.generate(self.ctx, entries) and gen.call_count == 2)
            seen["blob"] = b"missing"
            make_patch(mods, "BFCO", "Nemesis_Engine", "more", "", ("0_master",))
            with self.assertRaisesRegex(modops.ModopsError, "PANDORA_PATCH_MISSING"): modops.generate(self.ctx, entries)

class RegistryCatalogueAndLodTests(FakeMO2, unittest.TestCase):
    def test_hotkeys_presets_readme_catalogue_and_lod(self):
        import modops_mcm
        values = {}
        vanilla = {int(k) for k in HOTKEYS["vanilla_controls"]}
        modkeys = {r["dik"] for r in HOTKEYS["mod_keys"]}
        readme = rtxt(ROOT / "README.md")
        modops_mcm._validate(PRESETS)
        ain("## Controls", readme)
        for row in HOTKEYS["assignments"]:
            val = PRESETS[row["preset"]][row["section"]][row["key"]]
            at(isinstance(val, int) and val not in values and val not in vanilla and val not in modkeys and 0 < val < 0xDE, row["feature"])
            values[val] = row["feature"]
            at(row["label"] in readme and str(val) in readme)
        keys = {(r["preset"], r["key"]) for r in HOTKEYS["assignments"]}
        for need in (("PhotoMode", "iOpenPhotoModeKey"), ("PhotoMode", "iOpenGalleryKey"), ("Follower Stats", "iHotkey"),
                     ("TrueDirectionalMovement", "uSwitchTargetLeftKey"), ("TrueDirectionalMovement", "uSwitchTargetRightKey"), ("TrueDirectionalMovement", "uTargetLockBehindTargetKey")):
            ain(need, keys)
        by = {e["name"]: e for e in CATALOG["entries"]}
        ae(["SKSE/Plugins/SkyPatcher/leveledList/Darenii Integration/Necrotic Integration.ini"],
            modops.normalized_exclusions(by["Natural Darenii Spells Integration - SkyPatcher 1.01"]))
        for name, (mod, fid) in {"TK Dodge RE - Script Free v0.55-rc3": (56956, 402680), "Dylbill's Papyrus Functions DbMiscFunctions 10.16": (65410, 835780)}.items():
            ae((mod, fid), (by[name]["modid"], by[name]["fileid"]))
        at("Dylbill's Papyrus Functions DbMiscFunctions 10.16" in by["Dynamic Crafting Animations 1.2.2"]["requires"]
                        and all(n in by for r in CATALOG["runtime_unsupported"] for n in r["dependants"])
                        and by["EasyNPC Output"]["generation_policy"]["mode"] == "automated" and CATALOG["lod_generation"]["mode"] == "automated" and CATALOG["lod_generation"]["steps"])
