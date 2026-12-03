"""T34: stale receipt-owned mods are retired after the snapshot; tkuc is active exactly once."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from fixture import FakeMO2  # noqa: E402
import modops  # noqa: E402
import modops_pandora as pandora  # noqa: E402

def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

class RetireStaleOwned(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.mods = self.mo2 / "mods"
        for name, rec in (("AVG 2.3.6.0", True), ("PEPE 2.3.7.0", True), ("Hand Installed", False), ("Kept Mod", True)):
            put(self.mods / name / "plugin.dll")
            if rec:
                put(self.mods / name / ".modops-install.json", b"{}")
        self.modlist = self.ctx.profile_dir / "modlist.txt"
        self.modlist.write_text("-AVG 2.3.6.0\n+Kept Mod\n-PEPE 2.3.7.0\n-Hand Installed\n", encoding="utf-8")
        self.entries = [{"name": "Kept Mod", "kind": "nexus"}]

    def test_stale_owned_selection_dry_run_retire_and_go_order(self):
        victims = modops.stale_owned_mods(self.ctx, self.entries)
        self.assertEqual(["AVG 2.3.6.0", "PEPE 2.3.7.0"], sorted(p.name for p in victims))
        self.ctx.dry = True
        self.assertEqual([], modops.retire_stale_owned_mods(self.ctx, victims))
        self.assertTrue((self.mods / "AVG 2.3.6.0").exists() and "-AVG 2.3.6.0" in self.modlist.read_text(encoding="utf-8"))
        self.ctx.dry = False
        modops.retire_stale_owned_mods(self.ctx, victims)
        self.assertTrue(not (self.mods / "AVG 2.3.6.0").exists() and not (self.mods / "PEPE 2.3.7.0").exists()
                        and (self.mods / "Kept Mod").exists() and (self.mods / "Hand Installed/plugin.dll").exists())
        self.assertEqual(["+Kept Mod", "-Hand Installed"], self.modlist.read_text(encoding="utf-8").splitlines())
        go = (ROOT / "tools/modops.py").read_text(encoding="utf-8").split("def run_go(", 1)[1]
        self.assertTrue(go.index("touched.extend(p.name for p in stale_owned)") < go.index("snap=snapshot(ctx,mods=touched")
                        < go.index("retire_stale_owned_mods(ctx, stale_owned)"))

class TkucOnce(unittest.TestCase):
    def build(self, root, builtin_first):
        mods = Path(root)
        for mod, auto in (("Pandora Behaviour Engine v5.0.0-beta", "UltimateCombat.esp"), ("TK Dodge RE - Script Free", "")):
            folder = mods / mod / "Nemesis_Engine/mod/tkuc"
            put(folder / "info.ini", f"name=x\nauto={auto}\n".encode())
            put(folder / "1hm_behavior/#0085.txt")
        order = ["Pandora Behaviour Engine v5.0.0-beta", "TK Dodge RE - Script Free"]
        return mods, order if builtin_first else order[::-1]

    def test_tkuc_precedence_active_mods_and_catalogue_verify(self):
        with tempfile.TemporaryDirectory() as root:
            for i, bf in enumerate((True, False)):
                mods, order = self.build(Path(root) / f"c{i}", bf)
                patches = pandora.discover_patches(mods, order)
                self.assertEqual((1, False, ["tkuc"]), (len(patches), patches["tkuc"]["builtin"], sorted(pandora.desired_active(patches, {}, [], lambda r: False)[0])))
            mods, order = self.build(Path(root) / "mods", True)
            out = Path(root) / "out"
            plan = pandora.prepare_active_mods(out, mods, order, [], {})
            rows = json.loads((out / pandora.ACTIVE_FILE).read_text(encoding="utf-8"))
            self.assertEqual((["tkuc"], 1), (plan["active"], [r["code"] for r in rows].count("tkuc")))
            spec = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["pandora_patches"]
            self.assertIn("TKDodge", spec["verify"]["tkuc"]["key_strings"])
            vout = Path(root) / "vout"
            put(vout / "meshes/actors/character/behaviors/1hm_behavior.hkx", b"vanilla DodgeBack only")
            with self.assertRaisesRegex(pandora.PandoraPatchMissing, "PANDORA_PATCH_MISSING"):
                pandora.verify_output(vout, {"active": ["tkuc"]}, spec)
            put(vout / "meshes/actors/character/behaviors/1hm_behavior.hkx", b"... TKDodgeBack ... TKDR_DodgeStart ...")
            self.assertEqual(["tkuc"], pandora.verify_output(vout, {"active": ["tkuc"]}, spec))

if __name__ == "__main__":
    unittest.main()
