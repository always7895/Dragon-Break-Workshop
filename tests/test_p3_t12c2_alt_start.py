"""T12c-2: Alternate Perspective against Live Another Life (LOOT masterlist inc).

Owner decision: keep Alternate Perspective - Alternate Start, disable Live Another Life and
New Beginnings, keep their folders installed and list them disabled. Offline, synthetic.
"""
import json
import struct
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as add
import modops_translate as tr
from test_smoke_translate import group, plugin_bytes, record, sub, z

ROOT = Path(__file__).resolve().parents[1]
LAL = "Alternate Start - Live Another Life - SSE 4.2.6a"
NB = "New Beginnings - Live Another Life Extension SSE 1.3"
AP = "Alternate Perspective - Alternate Start"
EBQO = "Even Better Quest Objectives SE - EBQO SE 1.11.1"
LAL_PLUGINS = ("alternate start - live another life.esp", "alternate start -- new beginnings.esp")


def load(name):
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


class RealCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load("modlist-catalog.json")
        cls.rules = load("modops-rules.json")
        cls.rows = {e["name"]: e for e in cls.catalog["entries"]}

    def test_alternate_perspective_stays_and_lal_family_is_disabled_but_kept(self):
        self.assertTrue(self.rows[AP]["enabled"])
        for name in (LAL, NB):
            row = self.rows[name]
            self.assertIs(False, row["enabled"], name)
            self.assertIs(True, row["keep_installed"], name)
            self.assertIn("inc", row["disabled_reason"])
            self.assertIn("Alternate Perspective", row["disabled_reason"])

    def test_nothing_enabled_requires_or_patches_the_disabled_pair(self):
        off = {LAL.casefold(), NB.casefold()}
        for row in self.catalog["entries"]:
            if not row.get("enabled", True):
                continue
            for key in ("requires", "dependencies", "patch_for"):
                self.assertFalse(off & {str(x).casefold() for x in row.get(key, ())},
                                 (row["name"], key))

    def test_ebqo_alternate_start_patch_is_left_inactive(self):
        self.assertIn("BetterQuestObjectives-AlternateStartPatch.esp",
                      self.rows[EBQO]["disabled_plugins"])
        self.assertTrue(self.rows[EBQO]["enabled"])

    def test_no_enabled_entry_declares_a_lal_plugin(self):
        for row in self.catalog["entries"]:
            if row.get("enabled", True):
                self.assertFalse({p.casefold() for p in row.get("plugins", ())} & set(LAL_PLUGINS),
                                 row["name"])

    def test_real_catalogue_has_no_hard_exclusive_conflict(self):
        self.assertEqual([], add.exclusive_conflicts(self.rules, self.catalog["entries"]))

    def test_enabling_lal_next_to_ap_is_a_conflict(self):
        rows = [dict(e) for e in self.catalog["entries"]]
        for row in rows:
            if row["name"] == LAL:
                row["enabled"] = True
        found = add.exclusive_conflicts(self.rules, rows)
        self.assertEqual(["alternate-start"], [g for g, _, _ in found])
        self.assertIn(LAL, found[0][2])
        self.assertIn(AP, found[0][2])
        self.assertIn("inc", found[0][1])

    def test_ap_fixes_and_new_beginnings_alone_do_not_conflict(self):
        rows = [{"name": "AP fixes", "modid": 112709, "enabled": True},
                {"name": "NB", "modid": 4939, "enabled": True}]
        self.assertEqual([], add.exclusive_conflicts(self.rules, rows))
        rows.append({"name": "AP", "modid": 50307, "enabled": True})
        self.assertEqual(1, len(add.exclusive_conflicts(self.rules, rows)))

    def test_add_path_matches_lal_against_installed_alternate_perspective(self):
        group_name, present = add._exclusive(self.catalog, self.rules, 272,
                                             name="Alternate Start - Live Another Life")
        self.assertEqual("alternate-start", group_name)
        self.assertEqual([AP], present)
        self.assertTrue(add._exclusive_hard(self.rules, "alternate-start", 272))
        self.assertFalse(add._exclusive_hard(self.rules, "weather", 272))
        # The disabled copy is not "present" when Alternate Perspective is the candidate.
        group_name, present = add._exclusive(self.catalog, self.rules, 50307, name=AP)
        self.assertIsNone(group_name)
        self.assertEqual([], present)

    def test_new_beginnings_extension_name_is_not_matched_by_words(self):
        group_name, _present = add._exclusive(
            {"entries": [{"name": AP, "modid": 50307, "enabled": True}]}, self.rules, 4939,
            name="New Beginnings - Live Another Life Extension SSE")
        self.assertIsNone(group_name)


class GoPlan(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.rules = load("modops-rules.json")
        self.ctx.rules = self.rules

    def catalogue(self, rows):
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": rows,
            "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 10000,
                      "plugin_budget": {"soft_full": 200, "hard_full": 254,
                                        "reserve_full": 10, "light": 3800}}})

    def plugin(self, mod, name, masters=()):
        path = self.mo2 / "mods" / mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plugin_bytes([], masters=masters))
        return path

    def test_go_plan_rejects_ap_and_lal_enabled_together(self):
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"),
                        self.entry(LAL, modid=272, kind="nexus")])
        self.ctx.command, self.ctx.size = "go", 1000
        with self.assertRaisesRegex(modops.ModopsError, "exclusive group alternate-start"):
            modops.read_catalogue(self.ctx)

    def test_go_plan_accepts_ap_with_lal_disabled(self):
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"),
                        self.entry(LAL, modid=272, kind="nexus", enabled=False,
                                   keep_installed=True)])
        self.ctx.command, self.ctx.size = "go", 1000
        self.assertEqual([AP], [e["name"] for e in modops.read_catalogue(self.ctx)])

    def test_disabled_mod_is_listed_off_kept_and_its_plugins_inactive(self):
        rows = [self.entry("Base", plugins=["Base.esp"], category="2 UI, HUD, QoL", priority=0),
                self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True,
                           plugins=[LAL_PLUGINS[0]], category="2 UI, HUD, QoL", priority=1)]
        self.catalogue(rows)
        self.plugin("Base", "Base.esp")
        lal = self.plugin(LAL, LAL_PLUGINS[0])
        receipt = lal.parent / ".modops-install.json"
        receipt.write_text("{}", encoding="utf-8")
        # An old generated fill and a patch both master the disabled plugin.
        self.plugin("ModOps - CHT Fill", "ModOps - CHT Fill - alternate start - live another life.esp",
                    masters=(LAL_PLUGINS[0],))
        self.plugin("Base", "Needs LAL.esp", masters=(LAL_PLUGINS[0],))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+Base\n+" + LAL + "\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Base.esp\n*" + LAL_PLUGINS[0] + "\n*Needs LAL.esp\n", encoding="utf-8")
        self.ctx.command, self.ctx.size = "go", 1000
        selected = modops.read_catalogue(self.ctx)
        self.assertEqual(["Base"], [e["name"] for e in selected])
        # Prune and retire never delete the kept disabled folder.
        _keep, _archives, victims = modops._prune_plan(self.ctx, selected, False)
        self.assertNotIn(LAL, [p.name for p in victims["mods"]])
        self.assertEqual([], [p for p in modops.stale_owned_mods(self.ctx, selected)
                              if p.name == LAL])
        modops.write_profile(self.ctx, selected)
        modlist = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("-" + LAL, modlist)
        self.assertNotIn("+" + LAL, modlist)
        plugins = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertNotIn("*" + LAL_PLUGINS[0], plugins)
        # The patch that masters the disabled plugin is deactivated, not left with a missing master.
        self.assertNotIn("*Needs LAL.esp", plugins)
        self.assertTrue(lal.is_file() and receipt.is_file())

    def test_plain_disabled_entry_keeps_the_original_prune(self):
        self.catalogue([self.entry("Base"), self.entry("Gone", enabled=False)])
        for name in ("Base", "Gone"):
            (self.mo2 / "mods" / name).mkdir()
        self.ctx.command, self.ctx.size = "go", 1000
        _keep, _archives, victims = modops._prune_plan(
            self.ctx, modops.read_catalogue(self.ctx), False)
        self.assertEqual(["Gone"], [p.name for p in victims["mods"]])

    def test_go_snapshots_profile_and_mods_before_any_profile_write(self):
        text = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        go = text[text.index("def run_go("):]
        snap = go.index("snap=snapshot(ctx,mods=touched")
        self.assertLess(snap, go.index("write_profile(ctx,entries)"))
        self.assertLess(snap, go.index("retire_stale_owned_mods(ctx, stale_owned)"))
        self.assertIn("include_profile=True", text[text.index("def snapshot("):][:120])


class FillFollowsActiveSources(FakeMO2, unittest.TestCase):
    """The CHT fill is built from the active plugins only, so a fill for LAL is never regenerated."""

    def mod(self, mod, name, text):
        path = self.mo2 / "mods" / mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [
            sub("EDID", z("E" + name[:3])), sub("FULL", z(text))]))]))

    def test_inactive_source_plugin_gets_no_fill(self):
        self.mod("Active Mod", "Active.esp", "Iron Sword")
        self.mod("Disabled Start", LAL_PLUGINS[0], "Start Sword")
        self.mod("Other Mod", "Other.esp", "Steel Sword")
        profile = self.ctx.profile_dir
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "modlist.txt").write_text(
            "+Other Mod\n+Active Mod\n-Disabled Start\n", encoding="utf-8")
        (profile / "plugins.txt").write_text("*Active.esp\n*Other.esp\n", encoding="utf-8")
        scan = tr.scan_profile(self.ctx)
        result = tr.build_cht_fill(
            self.ctx, {"Iron Sword": "鐵劍", "Start Sword": "起始劍", "Steel Sword": "鋼劍"},
            self.base / "scratch" / tr.FILL_NAME, scan=scan)
        names = sorted(Path(f["path"]).name.casefold() for f in result["files"])
        self.assertEqual(2, len(names), names)
        self.assertFalse([n for n in names if "live another life" in n], names)
        self.assertTrue(any("active" in n for n in names))
        self.assertTrue(any("other" in n for n in names))


class RequirementsAndAdd(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.ctx.command = "go"
        self.rules = load("modops-rules.json")
        self.ctx.rules = self.rules

    def audit(self, rows):
        import modops_requirements as requirements
        self.catalog(rows)
        return requirements.audit(self.ctx, adapter=mock.Mock()), modops.load_json(
            self.ctx.catalogue)["entries"]

    def test_consumer_of_nb_cannot_reenable_a_keep_installed_row(self):
        ap = self.entry(AP, kind="local", modid=50307)
        nb = self.entry(NB, kind="local", modid=4939, enabled=False, keep_installed=True)
        consumer = self.entry("NB Consumer", kind="local", requires=[NB])
        rows, report = self.audit([ap, nb, consumer])[0]
        self.assertEqual(0, report["summary"]["reenabled"], report)
        self.assertNotIn("NB Consumer", [r["name"] for r in rows])
        stored = {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}
        self.assertIs(False, stored[NB]["enabled"])

    def test_reenable_honours_hard_sides_without_keep_installed(self):
        ap = self.entry(AP, kind="local", modid=50307)
        nb = self.entry(NB, kind="local", modid=4939, enabled=False)
        consumer = self.entry("NB Consumer", kind="local", requires=[NB])
        rows, report = self.audit([ap, nb, consumer])[0]
        self.assertEqual(0, report["summary"]["reenabled"], report)
        self.assertNotIn("NB Consumer", [r["name"] for r in rows])
        # Control: without Alternate Perspective the same row may be re-enabled.
        (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
        rows, report = self.audit([dict(nb), dict(consumer)])[0]
        self.assertEqual(1, report["summary"]["reenabled"], report)

    def test_nb_folder_is_never_pruned_by_the_real_catalogue(self):
        self.ctx.catalogue = ROOT / "config" / "modlist-catalog.json"
        for name in (NB, LAL):
            folder = self.mo2 / "mods" / name
            folder.mkdir(parents=True)
            (folder / ".modops-install.json").write_text("{}", encoding="utf-8")
        _keep, _archives, victims = modops._prune_plan(self.ctx, [], False)
        self.assertEqual([], [p.name for p in victims["mods"] if p.name in (NB, LAL)])
        self.assertEqual([], [p.name for p in modops.stale_owned_mods(self.ctx, [])
                              if p.name in (NB, LAL)])

    def test_add_rejects_candidate_on_the_opposite_hard_side(self):
        self.catalog([self.entry(AP, kind="nexus", modid=50307)])
        catalogue = modops.load_json(self.ctx.catalogue)
        info = {"name": "New Beginnings - Live Another Life Extension SSE", "author": "A",
                "version": "1.3", "updated": "2026-11-10", "adult": False,
                "metadata_complete": True, "description": "start extension",
                "files": [{"fileId": 1, "category": "MAIN", "name": "NB 1.3", "version": "1.3"}],
                "contents": ["Data/Alternate Start -- New Beginnings.esp"],
                "requirements": [], "translations": []}
        row = add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/4939",
                             catalogue, ctx=self.ctx, nexus=lambda _: info, rules=self.rules)
        self.assertEqual("REJECT", row["verdict"])
        self.assertIn("alternate-start", " ".join(row["reasons"]))
        self.assertIn(AP, " ".join(row["reasons"]))
        group_name, names = add.hard_opposite(self.rules, catalogue["entries"], 4939)
        self.assertEqual(("alternate-start", [AP]), (group_name, names))
        self.assertEqual((None, []), add.hard_opposite(self.rules, catalogue["entries"], 50307))


if __name__ == "__main__":
    unittest.main()
