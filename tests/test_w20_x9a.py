"""W20 X9a: rules any shipped catalogue and its rules file must keep."""
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops
ROWS = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["entries"]
RULES = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))
ON = [e for e in ROWS if e.get("enabled", True)]
SIZES = ("512", "1K", "2K", "4K", "8K")

class CatalogueRules(unittest.TestCase):
    def test_enabled_rows_need_only_enabled_rows_of_their_size(self):
        tier = {e["name"].casefold(): e.get("tier", 1000) for e in ON}
        bad = [(e["name"], n) for e in ON for k in ("requires", "patch_for", "dependencies") for n in e.get(k) or ()
               if tier.get(n.casefold(), 10 ** 6) > e.get("tier", 1000)]
        self.assertEqual([], bad)
        self.assertEqual([], [e["name"] for e in ROWS if e not in ON and not (e.get("exclude_reason") or e.get("disabled_reason"))])
        self.assertEqual(set(), {v.casefold() for v in RULES["provided_requirements"].values()} - set(tier) - {"bootstrap", "runtime"})

    def test_no_lock_takes_the_smaller_of_two_texture_sizes(self):
        bad = []
        for key, locks in RULES["fomod_locks"].items():
            for group, lock in locks.items():
                for name in lock["choice"]:
                    for small, big in ((a, b) for i, a in enumerate(SIZES) for b in SIZES[i + 1:]):
                        other = re.sub(rf"(?i)\b{small}\b", lambda m, b=big: b.lower() if m[0].islower() else b, name)
                        if other != name and hashlib.sha256("\n".join(sorted((name, other))).encode()).hexdigest() == lock["candidates_sha256"]:
                            bad.append((key, group, name, other))
        self.assertEqual([], bad)

    def test_an_update_from_the_same_page_wins_over_its_base(self):
        order = {n: i for i, n in enumerate(modops.sort_mods(ON))}  # top of the list wins
        fixes = [(f["name"], n) for f in ON if re.search(r"\b(?:Update|Fix)$", f["name"]) for n in f.get("requires") or ()]
        self.assertGreaterEqual(len(fixes), 2)
        self.assertEqual([], [p for p in fixes if order[p[0]] > order[p[1]]])
