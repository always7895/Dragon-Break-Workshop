import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_pandora as pandora
CATALOGUE = Path(__file__).resolve().parents[1] / "config" / "modlist-catalog.json"
LIVE_ACTIVE = ["bfco", "colis", "evfmgo", "giant", "nemesis", "patckf", "tdmh", "tdmlen", "tdmv", "xpmse"]
class PandoraGiantReality(unittest.TestCase):
    def spec(self):
        return json.loads(CATALOGUE.read_text(encoding="utf-8"))["pandora_patches"]
    def test_vfs_outputs_adopted_and_missing_giant_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            giant = root / "overwrite" / "meshes" / "actors" / "giant" / "Behaviors"
            giant.mkdir(parents=True)
            (giant / "GiantBehavior.hkx").write_bytes(b"hkx")
            (root / "overwrite" / "meshes" / "other.txt").write_text("x")
            output = root / "out"
            self.assertEqual(["meshes/actors/giant/Behaviors/GiantBehavior.hkx"], pandora.adopt_overwrite_outputs(root / "overwrite", output))
            self.assertTrue((output / "meshes/actors/giant/Behaviors/GiantBehavior.hkx").is_file())
            self.assertFalse((root / "overwrite" / "meshes" / "actors").exists())
            self.assertEqual(["giant"], pandora.verify_output(output, {"active": ["giant"]}, {"verify": {"giant": {"graphs": ["giantbehavior"]}}}))
            self.assertRaises(pandora.PandoraPatchMissing, lambda: pandora.verify_output(root / "empty", {"active": ["giant"]}, {"verify": {"giant": {"graphs": ["giantbehavior"]}}}))
    def test_live_active_set_and_check_spec_validation(self):
        rules = {k.casefold(): v for k, v in self.spec()["verify"].items()}
        for code in LIVE_ACTIVE:
            self.assertIn(code, rules, code)
            self.assertTrue(rules[code].get("graphs") or rules[code].get("key_strings") or rules[code].get("no_check"), code)
        self.assertIn("1hm_behavior", rules["bfco"]["graphs"])
        self.assertIn("BFCO_", rules["bfco"]["key_strings"])
        plan = {"active": ["giant", "patckf"], "patches": {"giant": {"graphs": ["giantbehavior"]}, "patckf": {"graphs": []}}}
        self.assertEqual(([], []), pandora.check_spec(plan, self.spec()))
        errors, _ = pandora.check_spec(plan, {"verify": {"giant": {"graphs": ["wrongbehavior"]}}})
        self.assertTrue(errors and "wrongbehavior" in errors[0])
        self.assertEqual(["giant", "patckf"], pandora.check_spec(plan, {"verify": {}})[1])
if __name__ == "__main__":
    unittest.main()
