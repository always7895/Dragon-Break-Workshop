import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_pandora as pandora

CATALOGUE = Path(__file__).resolve().parents[1] / "config" / "modlist-catalog.json"
LIVE_ACTIVE = ["bfco", "colis", "evfmgo", "giant", "nemesis", "patckf",
               "tdmh", "tdmlen", "tdmv", "xpmse"]


class PandoraGiantReality(unittest.TestCase):
    def spec(self):
        return json.loads(CATALOGUE.read_text(encoding="utf-8"))["pandora_patches"]

    def test_vfs_outputs_are_adopted_into_the_output_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            giant = root / "overwrite" / "meshes" / "actors" / "giant" / "Behaviors"
            giant.mkdir(parents=True)
            (giant / "GiantBehavior.hkx").write_bytes(b"hkx")
            (root / "overwrite" / "meshes" / "other.txt").write_text("x")
            output = root / "out"
            moved = pandora.adopt_overwrite_outputs(root / "overwrite", output)
            self.assertEqual(["meshes/actors/giant/Behaviors/GiantBehavior.hkx"], moved)
            self.assertTrue((output / "meshes/actors/giant/Behaviors/GiantBehavior.hkx").is_file())
            self.assertFalse((root / "overwrite" / "meshes" / "actors").exists())
            plan = {"active": ["giant"]}
            spec = {"verify": {"giant": {"graphs": ["giantbehavior"]}}}
            self.assertEqual(["giant"], pandora.verify_output(output, plan, spec))

    def test_giant_without_output_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(pandora.PandoraPatchMissing):
                pandora.verify_output(Path(tmp), {"active": ["giant"]},
                                      {"verify": {"giant": {"graphs": ["giantbehavior"]}}})

    def test_live_active_set_has_a_check_or_explicit_no_check(self):
        rules = {k.casefold(): v for k, v in self.spec()["verify"].items()}
        for code in LIVE_ACTIVE:
            self.assertIn(code, rules, code)
            rule = rules[code]
            self.assertTrue(rule.get("graphs") or rule.get("key_strings")
                            or rule.get("no_check"), code)
        self.assertIn("1hm_behavior", rules["bfco"]["graphs"])
        self.assertIn("BFCO_", rules["bfco"]["key_strings"])

    def test_check_spec_rejects_graph_the_patch_does_not_have(self):
        plan = {"active": ["giant", "patckf"],
                "patches": {"giant": {"graphs": ["giantbehavior"]},
                            "patckf": {"graphs": []}}}
        errors, unchecked = pandora.check_spec(plan, self.spec())
        self.assertEqual([], errors)
        self.assertEqual([], unchecked)
        bad = {"verify": {"giant": {"graphs": ["wrongbehavior"]}}}
        errors, _ = pandora.check_spec(plan, bad)
        self.assertTrue(errors and "wrongbehavior" in errors[0])
        _, unchecked = pandora.check_spec(plan, {"verify": {}})
        self.assertEqual(["giant", "patckf"], unchecked)


if __name__ == "__main__":
    unittest.main()
