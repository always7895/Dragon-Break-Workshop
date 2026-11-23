"""T30: Actor Value Generator dialog (missing LexiconSKSE.dll) and dialog body capture."""
import json
import unittest

from fixture import ROOT, modops
import modops_stability

CATALOG = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
BY = {e["name"]: e for e in CATALOG["entries"]}
AVG = "Actor Value Generator 2.3.6.0"
PEPE = "Perk Entry Point Extender 2.3.7.0"
ADDON = "TK Dodge RE Addon v3.3.0"
BASE = "TK Dodge RE - Script Free v0.55-rc3"


class LexiconCatalogueTests(unittest.TestCase):
    def test_avg_and_pepe_removed_from_catalogue(self):
        for name in (AVG, PEPE):
            self.assertNotIn(name, BY)

    def test_nothing_enabled_requires_disabled_lexicon_mods(self):
        for entry in CATALOG["entries"]:
            if entry.get("enabled", True):
                for name in (AVG, PEPE):
                    self.assertNotIn(name, entry.get("requires", []), entry["name"])
                    self.assertNotIn(name, entry.get("dependencies", []), entry["name"])

    def test_addon_stays_and_legacy_base_dll_is_excluded(self):
        self.assertTrue(BY[ADDON].get("enabled", True))
        entry = BY[BASE]
        self.assertEqual(["SKSE/Plugins/TK_Dodge_RE.dll"], entry["exclude_files"])
        self.assertEqual(entry["exclude_files"], entry["runtime_incompatible_dlls"])
        self.assertEqual(["SKSE/Plugins/TK_Dodge_RE.dll"], modops.normalized_exclusions(entry))

    def test_runtime_unsupported_row_lists_dependants(self):
        row = next(r for r in CATALOG["runtime_unsupported"] if "Lexicon" in r["name"])
        self.assertEqual([ADDON], row["dependants"])


class DialogBodyTests(unittest.TestCase):
    def test_body_text_from_static_and_edit_children(self):
        children = [("Static", ""), ("Static", "LexiconSKSE.dll is missing.\n  Please load with it."),
                    ("Button", "OK"), ("Edit", "detail line")]
        self.assertEqual("LexiconSKSE.dll is missing. Please load with it.\ndetail line",
                         modops_stability.dialog_text_from_children(children))

    def test_no_children_gives_empty_text(self):
        self.assertEqual("", modops_stability.dialog_text_from_children([("Button", "OK")]))


if __name__ == "__main__":
    unittest.main()
