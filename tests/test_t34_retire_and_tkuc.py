"""T34: stale receipt-owned mods are retired after the snapshot; tkuc is active exactly once."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from fixture import FakeMO2

import modops
import modops_pandora as pandora

CATALOGUE = ROOT / "config" / "modlist-catalog.json"


def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class RetireStaleOwned(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.mods = self.mo2 / "mods"
        for name, receipt in (("AVG 2.3.6.0", True), ("PEPE 2.3.7.0", True),
                              ("Hand Installed", False), ("Kept Mod", True)):
            put(self.mods / name / "plugin.dll")
            if receipt:
                put(self.mods / name / ".modops-install.json", b"{}")
        self.modlist = self.ctx.profile_dir / "modlist.txt"
        self.modlist.write_text("-AVG 2.3.6.0\n+Kept Mod\n-PEPE 2.3.7.0\n-Hand Installed\n",
                                encoding="utf-8")
        self.entries = [{"name": "Kept Mod", "kind": "nexus"}]

    def test_only_receipt_owned_unselected_mods_are_victims(self):
        names = sorted(p.name for p in modops.stale_owned_mods(self.ctx, self.entries))
        self.assertEqual(["AVG 2.3.6.0", "PEPE 2.3.7.0"], names)

    def test_retire_deletes_folders_and_modlist_rows(self):
        victims = modops.stale_owned_mods(self.ctx, self.entries)
        modops.retire_stale_owned_mods(self.ctx, victims)
        self.assertFalse((self.mods / "AVG 2.3.6.0").exists())
        self.assertFalse((self.mods / "PEPE 2.3.7.0").exists())
        self.assertTrue((self.mods / "Kept Mod").exists())
        self.assertTrue((self.mods / "Hand Installed" / "plugin.dll").exists())
        self.assertEqual(["+Kept Mod", "-Hand Installed"],
                         self.modlist.read_text(encoding="utf-8").splitlines())

    def test_dry_run_changes_nothing(self):
        self.ctx.dry = True
        victims = modops.stale_owned_mods(self.ctx, self.entries)
        self.assertEqual([], modops.retire_stale_owned_mods(self.ctx, victims))
        self.assertTrue((self.mods / "AVG 2.3.6.0").exists())
        self.assertIn("-AVG 2.3.6.0", self.modlist.read_text(encoding="utf-8"))

    def test_go_snapshots_the_stale_mods_before_retiring_them(self):
        text = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        go = text[text.index("def run_go("):]
        self.assertLess(go.index("touched.extend(p.name for p in stale_owned)"),
                        go.index("snap=snapshot(ctx,mods=touched"))
        self.assertLess(go.index("snap=snapshot(ctx,mods=touched"),
                        go.index("retire_stale_owned_mods(ctx, stale_owned)"))


class TkucOnce(unittest.TestCase):
    def build(self, root, builtin_first):
        mods = Path(root)
        for mod, auto in (("Pandora Behaviour Engine v5.0.0-beta", "UltimateCombat.esp"),
                          ("TK Dodge RE - Script Free", "")):
            folder = mods / mod / "Nemesis_Engine" / "mod" / "tkuc"
            put(folder / "info.ini", ("name=x\nauto=" + auto + "\n").encode())
            put(folder / "1hm_behavior" / "#0085.txt")
        order = ["Pandora Behaviour Engine v5.0.0-beta", "TK Dodge RE - Script Free"]
        return mods, order if builtin_first else order[::-1]

    def test_shipped_tkuc_wins_in_either_mod_order(self):
        for builtin_first in (True, False):
            with tempfile.TemporaryDirectory() as root:
                mods, order = self.build(root, builtin_first)
                patches = pandora.discover_patches(mods, order)
                self.assertEqual(1, len(patches))
                self.assertFalse(patches["tkuc"]["builtin"])
                chosen, _ = pandora.desired_active(patches, {}, [], lambda rel: False)
                self.assertEqual(["tkuc"], sorted(chosen))

    def test_active_mods_json_has_tkuc_active_once(self):
        with tempfile.TemporaryDirectory() as root:
            mods, order = self.build(Path(root) / "mods", True)
            output = Path(root) / "out"
            plan = pandora.prepare_active_mods(output, mods, order, [], {})
            self.assertEqual(["tkuc"], plan["active"])
            rows = json.loads((output / pandora.ACTIVE_FILE).read_text(encoding="utf-8"))
            self.assertEqual(1, [r["code"] for r in rows].count("tkuc"))

    def test_catalogue_requires_tkdodge_events_in_the_output(self):
        spec = json.loads(CATALOGUE.read_text(encoding="utf-8"))["pandora_patches"]
        rule = spec["verify"]["tkuc"]
        self.assertIn("TKDodge", rule["key_strings"])
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            put(out / "meshes" / "actors" / "character" / "behaviors" / "1hm_behavior.hkx",
                b"vanilla DodgeBack only")
            plan = {"active": ["tkuc"]}
            with self.assertRaises(pandora.PandoraPatchMissing) as ctx:
                pandora.verify_output(out, plan, spec)
            self.assertIn("PANDORA_PATCH_MISSING", str(ctx.exception))
            put(out / "meshes" / "actors" / "character" / "behaviors" / "1hm_behavior.hkx",
                b"... TKDodgeBack ... TKDR_DodgeStart ...")
            self.assertEqual(["tkuc"], pandora.verify_output(out, plan, spec))


if __name__ == "__main__":
    unittest.main()
