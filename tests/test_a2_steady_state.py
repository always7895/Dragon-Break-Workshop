"""A2: an unchanged go must not install, retire or prune the same mods every run."""
import json
import tempfile
import unittest
from pathlib import Path
from fixture import FakeMO2, ROOT, modops
import modops_first_run as first_run
CATALOGUE, RULES = ROOT / "config" / "modlist-catalog.json", ROOT / "config" / "modops-rules.json"
PATCH = "Environs - Hroggar's House - Patch Collection 2.0.6"
LUX_ORBIS, LUX = "Environs - Hroggars House - Lux Orbis Patch.esp", "Environs - Hroggars House - Lux Patch.esp"
MORTHAL = "Environs - Hroggars House - Spaghettis Morthal Patch.esp"
EXPECTED_MASTERS = {"Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm", "Environs Master Plugin.esp", "Lux - Resources.esp", "Lux Orbis.esp", "Environs - Hroggars House.esp", "Lux.esp"}
DENIZENS, DENIZENS_FOLDER = "Environs - Hroggars House - Denizens of Morthal Patch.esp", "Environs - Hroggars House - Denizens of Morthal Patch"
ARCHIVE_CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<config><moduleName>Environs - Hroggar's House - Patch Collection</moduleName><installSteps order="Explicit">
<installStep name="Patches"><optionalFileGroups order="Explicit">
<group name="Lux Patches" type="SelectAny"><plugins order="Explicit"><plugin name="Lux Patch">
<files><file source="LUX" destination="LUX" priority="0" /></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin></plugins></group>
<group name="Lux Orbis Patches" type="SelectAny"><plugins order="Explicit"><plugin name="Lux Orbis Patch">
<files><file source="LUX_ORBIS" destination="LUX_ORBIS" priority="0" /></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin></plugins></group>
<group name="Morthal" type="SelectAny"><plugins order="Explicit"><plugin name="Denizens of Morthal Patch">
<files><file source="DENIZENS_FOLDER\\DENIZENS" destination="DENIZENS" priority="0" /><folder source="DENIZENS_FOLDER\\Scripts" destination="Scripts" priority="0" /></files>
<typeDescriptor><type name="Optional"/></typeDescriptor></plugin></plugins></group>
</optionalFileGroups></installStep></installSteps></config>
"""
def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
class FirstRunSteadyState(FakeMO2, unittest.TestCase):
    def test_prune_keeps_first_run_and_removes_leftover(self):
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("Kept Mod")])
        self.assertEqual("INSTALLED", first_run.install(self.ctx)["status"])
        put(self.mo2 / "mods" / "Leftover Mod" / "plugin.esp")
        _, _, victims = modops._prune_plan(self.ctx, [{"name": "Kept Mod", "kind": "nexus"}], False)
        names = [p.name for p in victims["mods"]]
        self.assertTrue(first_run.MOD_NAME not in names and "Leftover Mod" in names and first_run.install(self.ctx)["status"] == "EXACT")
class EnvironsPatchSteadyState(FakeMO2, unittest.TestCase):
    def test_patch_rules_selection_masters_and_prune(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.catalogue, self.ctx.rules = CATALOGUE, json.loads(RULES.read_text(encoding="utf-8"))
        cat = json.loads(CATALOGUE.read_text(encoding="utf-8"))
        self.assertNotIn("Patch Collection", json.dumps(self.ctx.rules.get("keep_disabled", [])))
        row = next(e for e in cat["entries"] if e["name"] == PATCH)
        self.assertEqual(([LUX_ORBIS, LUX], [LUX_ORBIS, LUX]), (self.ctx.rules["fomod_plugins"][PATCH], row["plugins"]))
        self.assertTrue(MORTHAL not in json.dumps(self.ctx.rules) and PATCH in [e["name"] for e in modops.read_catalogue(self.ctx)])
        self.assertTrue(set(["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm", "Environs Master Plugin.esp", "Lux - Resources.esp", "Lux Orbis.esp", "Environs - Hroggars House.esp"]) <= EXPECTED_MASTERS)
        self.assertTrue({"Skyrim.esm", "Environs Master Plugin.esp", "Environs - Hroggars House.esp", "Lux.esp"} <= EXPECTED_MASTERS)
        folder = self.mo2 / "mods" / PATCH
        put(folder / LUX)
        put(folder / ".modops-install.json", b"{}")
        selected = [{"name": e["name"], "kind": e.get("kind", "nexus")} for e in modops.read_catalogue(self.ctx)]
        _, _, victims = modops._prune_plan(self.ctx, selected, False)
        self.assertTrue(PATCH in [e["name"] for e in selected] and PATCH not in [p.name for p in victims["mods"]] and [p for p in modops.stale_owned_mods(self.ctx, selected) if p.name == PATCH] == [])
class EnvironsStrayRootPlugin(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.catalogue, self.rules = CATALOGUE, json.loads(RULES.read_text(encoding="utf-8"))
        self.ctx.rules = self.rules
        self.row = next(e for e in json.loads(CATALOGUE.read_text(encoding="utf-8"))["entries"] if e["name"] == PATCH)
        self.src = Path(tempfile.mkdtemp(prefix="a4-archive-", dir=self.base))
        put(self.src / "fomod" / "ModuleConfig.xml", ARCHIVE_CONFIG.replace("DENIZENS_FOLDER", DENIZENS_FOLDER).replace("DENIZENS", DENIZENS).replace("LUX_ORBIS", LUX_ORBIS).replace("LUX", LUX).encode("utf-8"))
        for name in (LUX, LUX_ORBIS, DENIZENS):
            put(self.src / name, b"plugin")
        put(self.src / DENIZENS_FOLDER / DENIZENS, b"plugin")
        put(self.src / DENIZENS_FOLDER / "Scripts" / "stub.pex", b"script")
    def assemble(self, rules, tag):
        target = self.base / f"staged-{tag}"
        target.mkdir()
        return modops.assemble_fomod(self.src, target, rules, self.row), {p.name for p in target.rglob("*") if p.is_file()}
    def test_stray_root_subset_and_reinstall_marker(self):
        _, inst_no_rule = self.assemble({}, "none")
        self.assertIn(DENIZENS, inst_no_rule)
        ans, inst = self.assemble(self.rules, "rules")
        self.assertEqual({"Lux Patches / Lux Patch", "Lux Orbis Patches / Lux Orbis Patch"}, set(ans))
        self.assertTrue(LUX in inst and LUX_ORBIS in inst and DENIZENS not in inst and "stub.pex" not in inst)
        folder = self.mo2 / "mods" / PATCH
        for n in (LUX, LUX_ORBIS, DENIZENS):
            put(folder / n)
        rec = {"name": PATCH, "kind": "nexus", "modid": 83457, "fileid": 530410, "version": "2.0.6", "archive": self.row["archive"], "fomod": ["Lux Patches / Lux Patch", "Lux Orbis Patches / Lux Orbis Patch"], "excluded": [], "install_transform": None, "transformed": [], "reinstall": None, "install_rule_inputs": modops.install_rule_inputs(self.rules, self.row)}
        modops.write_json(folder / ".modops-install.json", rec)
        self.assertTrue(modops.requires_install(self.ctx, self.row))
        rec["reinstall"] = self.row["reinstall"]
        modops.write_json(folder / ".modops-install.json", rec)
        self.assertFalse(modops.requires_install(self.ctx, self.row))
if __name__ == "__main__":
    unittest.main()
