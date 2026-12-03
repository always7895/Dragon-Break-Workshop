"""T12c-2: Alternate Perspective against Live Another Life (LOOT masterlist inc)."""
import json
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
import modops_add as add
import modops_requirements as requirements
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
        cls.catalog, cls.rules = load("modlist-catalog.json"), load("modops-rules.json")
        cls.rows = {e["name"]: e for e in cls.catalog["entries"]}
    def test_catalogue_exclusivity_and_matching(self):
        self.assertTrue(self.rows[AP]["enabled"] and self.rows[EBQO]["enabled"])
        self.assertIn("BetterQuestObjectives-AlternateStartPatch.esp", self.rows[EBQO]["disabled_plugins"])
        for name in (LAL, NB):
            r = self.rows[name]
            self.assertTrue(r["enabled"] is False and r["keep_installed"] is True and "inc" in r["disabled_reason"] and "Alternate Perspective" in r["disabled_reason"])
        off = {LAL.casefold(), NB.casefold()}
        for row in self.catalog["entries"]:
            if row.get("enabled", True):
                self.assertFalse({p.casefold() for p in row.get("plugins", ())} & set(LAL_PLUGINS), row["name"])
                for key in ("requires", "dependencies", "patch_for"):
                    self.assertFalse(off & {str(x).casefold() for x in row.get(key, ())}, (row["name"], key))
        self.assertEqual([], add.exclusive_conflicts(self.rules, self.catalog["entries"]))
        rows = [dict(e, **({"enabled": True} if e["name"] == LAL else {})) for e in self.catalog["entries"]]
        found = add.exclusive_conflicts(self.rules, rows)
        self.assertTrue([g for g, _, _ in found] == ["alternate-start"] and LAL in found[0][2] and AP in found[0][2] and "inc" in found[0][1])
        pair = [{"name": "AP fixes", "modid": 112709, "enabled": True}, {"name": "NB", "modid": 4939, "enabled": True}]
        self.assertEqual(([], 1), (add.exclusive_conflicts(self.rules, pair), len(add.exclusive_conflicts(self.rules, [*pair, {"name": "AP", "modid": 50307, "enabled": True}]))))
        self.assertEqual(("alternate-start", [AP]), add._exclusive(self.catalog, self.rules, 272, name="Alternate Start - Live Another Life"))
        self.assertTrue(add._exclusive_hard(self.rules, "alternate-start", 272) and not add._exclusive_hard(self.rules, "weather", 272))
        self.assertEqual((None, []), add._exclusive(self.catalog, self.rules, 50307, name=AP))
        self.assertIsNone(add._exclusive({"entries": [{"name": AP, "modid": 50307, "enabled": True}]}, self.rules, 4939, name="New Beginnings - Live Another Life Extension SSE")[0])

class GoPlanAndRequirements(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.rules = load("modops-rules.json")
        self.ctx.rules = self.rules
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    def catalogue(self, rows):
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": rows,
            "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 10000,
                      "plugin_budget": {"soft_full": 200, "hard_full": 254, "reserve_full": 10, "light": 3800}}})
    def plugin_file(self, mod, name, masters=(), text=None):
        path = self.mo2 / "mods" / mod / name
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E" + name[:3])), sub("FULL", z(text))]))] if text else []
        path.write_bytes(plugin_bytes(payload, masters=masters))
        return path

    def test_go_plan_pruning_snapshots_and_inactive_fill(self):
        self.ctx.command, self.ctx.size = "go", 1000
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"), self.entry(LAL, modid=272, kind="nexus")])
        with self.assertRaisesRegex(modops.ModopsError, "exclusive group alternate-start"):
            modops.read_catalogue(self.ctx)
        self.catalogue([self.entry(AP, modid=50307, kind="nexus"), self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True)])
        self.assertEqual([AP], [e["name"] for e in modops.read_catalogue(self.ctx)])
        self.catalogue([self.entry("Base", plugins=["Base.esp"], category="2 UI, HUD, QoL", priority=0),
                        self.entry(LAL, modid=272, kind="nexus", enabled=False, keep_installed=True, plugins=[LAL_PLUGINS[0]], category="2 UI, HUD, QoL", priority=1)])
        self.plugin_file("Base", "Base.esp")
        lal = self.plugin_file(LAL, LAL_PLUGINS[0])
        receipt = lal.parent / ".modops-install.json"
        receipt.write_text("{}", encoding="utf-8")
        self.plugin_file("ModOps - CHT Fill", "ModOps - CHT Fill - alternate start - live another life.esp", masters=(LAL_PLUGINS[0],))
        self.plugin_file("Base", "Needs LAL.esp", masters=(LAL_PLUGINS[0],))
        (self.ctx.profile_dir / "modlist.txt").write_text(f"+Base\n+{LAL}\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text(f"*Base.esp\n*{LAL_PLUGINS[0]}\n*Needs LAL.esp\n", encoding="utf-8")
        sel = modops.read_catalogue(self.ctx)
        self.assertEqual(["Base"], [e["name"] for e in sel])
        self.assertNotIn(LAL, [p.name for p in modops._prune_plan(self.ctx, sel, False)[2]["mods"]])
        self.assertEqual([], [p for p in modops.stale_owned_mods(self.ctx, sel) if p.name == LAL])
        modops.write_profile(self.ctx, sel)
        ml = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        pl = (self.ctx.profile_dir / "plugins.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue("-" + LAL in ml and "+" + LAL not in ml and "*" + LAL_PLUGINS[0] not in pl and "*Needs LAL.esp" not in pl and lal.is_file() and receipt.is_file())
        import shutil
        shutil.rmtree(self.mo2 / "mods" / LAL)
        self.catalogue([self.entry("Base"), self.entry("Gone", enabled=False)])
        (self.mo2 / "mods/Gone").mkdir()
        self.assertEqual(["Gone"], [p.name for p in modops._prune_plan(self.ctx, modops.read_catalogue(self.ctx), False)[2]["mods"]])
        txt = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        go = txt[txt.index("def run_go("):]
        snap = go.index("snap=snapshot(ctx,mods=touched")
        self.assertTrue(snap < go.index("write_profile(ctx,entries)") and snap < go.index("retire_stale_owned_mods(ctx, stale_owned)"))
        self.assertIn("include_profile=True", txt[txt.index("def snapshot("):][:120])
        self.plugin_file("Active Mod", "Active.esp", text="Iron Sword")
        self.plugin_file("Disabled Start", LAL_PLUGINS[0], text="Start Sword")
        self.plugin_file("Other Mod", "Other.esp", text="Steel Sword")
        (self.ctx.profile_dir / "modlist.txt").write_text("+Other Mod\n+Active Mod\n-Disabled Start\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Active.esp\n*Other.esp\n", encoding="utf-8")
        res = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Start Sword": "起始劍", "Steel Sword": "鋼劍"},
                                self.base / "scratch" / tr.FILL_NAME, scan=tr.scan_profile(self.ctx))
        fnames = sorted(Path(f["path"]).name.casefold() for f in res["files"])
        self.assertTrue(len(fnames) == 2 and not any("live another life" in n for n in fnames) and any("active" in n for n in fnames) and any("other" in n for n in fnames))

    def test_requirements_audit_and_add_screening(self):
        self.ctx.command = "go"
        ap = self.entry(AP, kind="local", modid=50307)
        consumer = self.entry("NB Consumer", kind="local", requires=[NB])
        for keep in (True, False):
            (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
            nb = self.entry(NB, kind="local", modid=4939, enabled=False, **({"keep_installed": True} if keep else {}))
            self.catalog([ap, nb, consumer])
            rows, rep = requirements.audit(self.ctx, adapter=mock.Mock())
            self.assertEqual(0, rep["summary"]["reenabled"])
            self.assertNotIn("NB Consumer", [r["name"] for r in rows])
            if keep:
                self.assertIs(False, {e["name"]: e for e in modops.load_json(self.ctx.catalogue)["entries"]}[NB]["enabled"])
        (self.ctx.profile_dir / "modops-requirements-cache.json").unlink(missing_ok=True)
        self.catalog([self.entry(NB, kind="local", modid=4939, enabled=False), consumer])
        self.assertEqual(1, requirements.audit(self.ctx, adapter=mock.Mock())[1]["summary"]["reenabled"])
        self.catalog([self.entry(AP, kind="nexus", modid=50307)])
        cat = modops.load_json(self.ctx.catalogue)
        info = {"name": "New Beginnings - Live Another Life Extension SSE", "author": "A", "version": "1.3", "updated": "2026-11-10",
                "adult": False, "metadata_complete": True, "description": "start extension",
                "files": [{"fileId": 1, "category": "MAIN", "name": "NB 1.3", "version": "1.3"}],
                "contents": ["Data/Alternate Start -- New Beginnings.esp"], "requirements": [], "translations": []}
        row = add.screen_one("https://www.nexusmods.com/skyrimspecialedition/mods/4939", cat, ctx=self.ctx, nexus=lambda _: info, rules=self.rules)
        self.assertEqual("REJECT", row["verdict"])
        self.assertTrue("alternate-start" in " ".join(row["reasons"]) and AP in " ".join(row["reasons"]))
        self.assertEqual((("alternate-start", [AP]), (None, [])),
                         (add.hard_opposite(self.rules, cat["entries"], 4939), add.hard_opposite(self.rules, cat["entries"], 50307)))
        self.ctx.catalogue = ROOT / "config/modlist-catalog.json"
        for name in (NB, LAL):
            (self.mo2 / "mods" / name).mkdir(parents=True, exist_ok=True)
            (self.mo2 / "mods" / name / ".modops-install.json").write_text("{}", encoding="utf-8")
        self.assertEqual(([], []), ([p.name for p in modops._prune_plan(self.ctx, [], False)[2]["mods"] if p.name in (NB, LAL)],
                                    [p.name for p in modops.stale_owned_mods(self.ctx, []) if p.name in (NB, LAL)]))

if __name__ == "__main__":
    unittest.main()
