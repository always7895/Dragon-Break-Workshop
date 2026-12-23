"""A mod dropped at a higher tier stays installed at the lower one."""
import unittest
from fixture import FakeMO2, modops
class SmootherSkiesTierTests(FakeMO2, unittest.TestCase):
    def test_smoother_skies_is_dropped_at_1500_and_kept_installed_at_1000(self):
        self.ctx.catalogue, self.ctx.size = modops.ROOT / "config" / "modlist-catalog.json", 1500
        self.assertNotIn("Smoother Skies 1.0", [e["name"] for e in modops.read_catalogue(self.ctx)])
        entry = next(e for e in modops.load_json(self.ctx.catalogue)["entries"] if e["name"] == "Smoother Skies 1.0")
        self.assertTrue(entry.get("keep_installed") is True and (entry.get("disabled_reason") or entry.get("exclude_reason")))
        self.ctx.size = 1000
        self.assertIn("Smoother Skies 1.0", [e["name"] for e in modops._kept_disabled_entries(self.ctx)])
