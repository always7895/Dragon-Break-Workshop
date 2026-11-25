"""A2: an unchanged go must not install, retire or prune the same mods every run."""
import json
import unittest

from fixture import FakeMO2, ROOT, modops
import modops_first_run as first_run

CATALOGUE = ROOT / "config" / "modlist-catalog.json"
RULES = ROOT / "config" / "modops-rules.json"
PATCH = "Environs - Hroggar's House - Patch Collection 2.0.6"
LUX_ORBIS = "Environs - Hroggars House - Lux Orbis Patch.esp"
LUX = "Environs - Hroggars House - Lux Patch.esp"
MORTHAL = "Environs - Hroggars House - Spaghettis Morthal Patch.esp"
# TES4 masters read once, read-only, from the 2026-11-25 install snapshot (RESULT-A2).
LUX_ORBIS_MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm",
                     "Dragonborn.esm", "Environs Master Plugin.esp", "Lux - Resources.esp",
                     "Lux Orbis.esp", "Environs - Hroggars House.esp"]
LUX_MASTERS = ["Skyrim.esm", "Environs Master Plugin.esp", "Environs - Hroggars House.esp",
               "Lux.esp"]
EXPECTED_MASTERS = {"Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm",
                    "Dragonborn.esm", "Environs Master Plugin.esp", "Lux - Resources.esp",
                    "Lux Orbis.esp", "Environs - Hroggars House.esp", "Lux.esp"}


def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class FirstRunSteadyState(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry("Kept Mod")])
        self.folder = self.mo2 / "mods" / first_run.MOD_NAME

    def test_prune_keeps_the_managed_first_run_component(self):
        self.assertEqual("INSTALLED", first_run.install(self.ctx)["status"])
        entries = [{"name": "Kept Mod", "kind": "nexus"}]
        _keep, _archives, victims = modops._prune_plan(self.ctx, entries, False)
        self.assertNotIn(first_run.MOD_NAME, [p.name for p in victims["mods"]])
        self.assertEqual("EXACT", first_run.install(self.ctx)["status"])

    def test_prune_still_removes_unlisted_unowned_folders(self):
        put(self.mo2 / "mods" / "Leftover Mod" / "plugin.esp")
        entries = [{"name": "Kept Mod", "kind": "nexus"}]
        _keep, _archives, victims = modops._prune_plan(self.ctx, entries, False)
        self.assertIn("Leftover Mod", [p.name for p in victims["mods"]])


class EnvironsPatchSteadyState(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.catalogue = CATALOGUE
        self.rules = json.loads(RULES.read_text(encoding="utf-8"))
        self.ctx.rules = self.rules
        self.catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))

    def test_no_keep_disabled_block_for_the_patch(self):
        self.assertNotIn("Patch Collection", json.dumps(self.rules.get("keep_disabled", [])))

    def test_patch_installs_only_the_lux_and_lux_orbis_plugins(self):
        self.assertEqual([LUX_ORBIS, LUX], self.rules["fomod_plugins"][PATCH])
        row = next(e for e in self.catalogue["entries"] if e["name"] == PATCH)
        self.assertEqual([LUX_ORBIS, LUX], row["plugins"])
        self.assertNotIn(MORTHAL, json.dumps(self.rules))

    def test_patch_is_selected_by_the_catalogue(self):
        names = [entry["name"] for entry in modops.read_catalogue(self.ctx)]
        self.assertIn(PATCH, names)

    def test_chosen_choice_is_exactly_the_two_lux_plugins_with_expected_masters(self):
        choice = self.rules["fomod_plugins"][PATCH]
        row = next(e for e in self.catalogue["entries"] if e["name"] == PATCH)
        self.assertEqual({LUX_ORBIS, LUX}, set(choice))
        self.assertEqual({LUX_ORBIS, LUX}, set(row["plugins"]))
        masters = {LUX_ORBIS: LUX_ORBIS_MASTERS, LUX: LUX_MASTERS}
        for plugin in (LUX_ORBIS, LUX):
            self.assertTrue(set(masters[plugin]) <= EXPECTED_MASTERS, plugin)
        self.assertNotIn(MORTHAL, json.dumps(choice))
        self.assertNotIn(MORTHAL, json.dumps(row["plugins"]))

    def test_installed_patch_is_kept_by_prune_and_not_retired(self):
        folder = self.mo2 / "mods" / PATCH
        put(folder / LUX)
        put(folder / ".modops-install.json", b"{}")
        selected = [{"name": e["name"], "kind": e.get("kind", "nexus")}
                    for e in modops.read_catalogue(self.ctx)]
        self.assertIn(PATCH, [e["name"] for e in selected])
        _keep, _archives, victims = modops._prune_plan(self.ctx, selected, False)
        self.assertNotIn(PATCH, [p.name for p in victims["mods"]])
        self.assertEqual([], [p for p in modops.stale_owned_mods(self.ctx, selected)
                              if p.name == PATCH])


if __name__ == "__main__":
    unittest.main()
