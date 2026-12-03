"""T30: Actor Value Generator dialog (missing LexiconSKSE.dll) and dialog body capture."""
import json, unittest
from fixture import ROOT, modops
import modops_stability

CATALOG = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))
BY = {e["name"]: e for e in CATALOG["entries"]}
AVG, PEPE = "Actor Value Generator 2.3.6.0", "Perk Entry Point Extender 2.3.7.0"
ADDON, BASE = "TK Dodge RE Addon v3.3.0", "TK Dodge RE - Script Free v0.55-rc3"


class LexiconAndDialogTests(unittest.TestCase):
    def test_catalogue_exclusions_and_dialog_body_capture(self):
        self.assertTrue(AVG not in BY and PEPE not in BY and BY[ADDON].get("enabled", True))
        for e in CATALOG["entries"]:
            if e.get("enabled", True):
                self.assertTrue(all(n not in e.get("requires", []) and n not in e.get("dependencies", []) for n in (AVG, PEPE)), e["name"])
        ent = BY[BASE]
        self.assertEqual((["SKSE/Plugins/TK_Dodge_RE.dll"],) * 3,
                         (ent["exclude_files"], ent["runtime_incompatible_dlls"], modops.normalized_exclusions(ent)))
        self.assertEqual([ADDON], next(r for r in CATALOG["runtime_unsupported"] if "Lexicon" in r["name"])["dependants"])
        kids = [("Static", ""), ("Static", "LexiconSKSE.dll is missing.\n  Please load with it."), ("Button", "OK"), ("Edit", "detail line")]
        self.assertEqual(("LexiconSKSE.dll is missing. Please load with it.\ndetail line", ""),
                         (modops_stability.dialog_text_from_children(kids), modops_stability.dialog_text_from_children([("Button", "OK")])))


if __name__ == "__main__":
    unittest.main()
