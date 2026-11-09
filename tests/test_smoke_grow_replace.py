import contextlib
import copy
import json
import io
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops


class GrowReplacementSmoke(FakeMO2, unittest.TestCase):
    def candidate(self, name, ident, **fields):
        row = {"name": name, "kind": "nexus", "modid": ident, "fileid": ident,
               "version": "1", "file_name": "main", "file_version": "1",
               "plugins": ["Shared.esp"], "light": False, "category": "Core",
               "requires": [], "cht": None, "runtime_evidence": "none", "why": "test"}
        row.update(fields)
        return row

    def plan(self, rows, existing=()):
        return modops.grow_plan({"entries": list(existing)}, {"entries": rows})

    def test_existing_replacement_and_unique_budget(self):
        base = self.entry("Base", plugins=["shared.ESP"], priority=0)
        patch = self.candidate("Patch", 10, patch_for=["bASE"])
        result, _, _, budget = self.plan([patch], [base])
        positions = {r["name"]: r["priority"] for r in result["entries"]}
        self.assertLess(positions["Patch"], positions["Base"])
        _, _, _, baseline = self.plan([self.candidate("Other", 11, plugins=[])], [base])
        self.assertEqual(baseline["full"], budget["full"])

    def test_three_owners_and_reversed_batch(self):
        base = self.entry("Base", plugins=["Shared.esp"], priority=0)
        middle = self.candidate("Middle", 10, patch_for=["base"])
        top = self.candidate("Top", 11, patch_for=["BASE", "middle"])
        for batch in ([middle, top], [top, middle]):
            result, _, _, _ = self.plan(batch, [base])
            positions = {r["name"]: r["priority"] for r in result["entries"]}
            self.assertLess(positions["Top"], positions["Middle"])
            self.assertLess(positions["Middle"], positions["Base"])

    def test_missing_owner_and_unrelated_duplicate(self):
        base = self.entry("Base", plugins=["Shared.esp"], priority=0)
        middle = self.candidate("Middle", 10, patch_for=["Base"])
        top = self.candidate("Top", 11, patch_for=["Middle"])
        with self.assertRaisesRegex(modops.ModopsError, "duplicate plugin"):
            self.plan([middle, top], [base])
        with self.assertRaisesRegex(modops.ModopsError, "duplicate plugin"):
            self.plan([self.candidate("Other", 12)], [base])

    def test_aggregates_independent_errors_without_mutation(self):
        rows = [self.candidate("One", 1, requires=["Missing"], patch_for=["Two"]),
                self.candidate("Two", 2, patch_for=["One"], plugins=[]),
                self.candidate("one", 1, plugins=[], light="bad", version=None),
                {"name": "Broken", "kind": "github", "plugins": 42}, None]
        catalogue = {"entries": []}
        batch = {"entries": rows}
        before = copy.deepcopy((catalogue, batch))
        with self.assertRaises(modops.ModopsError) as caught:
            modops.grow_plan(catalogue, batch)
        message = str(caught.exception)
        for text in ("duplicate mod name", "duplicate Nexus", "missing requires target",
                     "cyclic dependencies", "light must", "version must", "plugins must",
                     "GitHub repo required", "entry must be an object"):
            self.assertIn(text, message)
        self.assertEqual(before, (catalogue, batch))

    def test_budget_error_is_aggregated_with_independent_errors(self):
        row = self.candidate("Large", 10, plugins=[f"Plugin{i}.esp" for i in range(245)],
                             requires=["Missing"], light=False)
        with self.assertRaises(modops.ModopsError) as caught:
            self.plan([row, None])
        for text in ("plugin budget exceeded", "partial invalid input",
                     "missing requires target", "entry must be an object"):
            self.assertIn(text, str(caught.exception))

    def test_partial_report_uses_configured_limits_and_provisionals(self):
        catalog = self.base / "catalog.json"
        batch = self.base / "batch.json"
        policy = {"soft_full": 5, "hard_full": 7, "reserve_full": 1, "light": 2}
        catalog.write_text(json.dumps({"entries": [], "scale": {"plugin_budget": policy}}),
                           encoding="utf-8")
        batch.write_text(json.dumps({"entries": [self.candidate(
            "Bad", 1, requires=["Missing"], light=None,
            plugins=["UnknownA.esp", "UnknownB.esp"])]}), encoding="utf-8")
        before = catalog.read_bytes()
        args = SimpleNamespace(catalog=str(catalog), add=str(batch), dry_run=True)
        output = io.StringIO()
        with mock.patch.object(modops, "Context", return_value=None), contextlib.redirect_stdout(output):
            with self.assertRaises(modops.ModopsError):
                modops.run_grow(args)
        report = output.getvalue()
        budget = re.search(r"\bfull\s+(\d+)/(\d+),\s+light\s+(\d+)/(\d+)", report)
        self.assertIsNotNone(budget)
        self.assertEqual((7, 6, 0, 2), tuple(map(int, budget.groups())))
        provisional = {line.partition("PROVISIONAL:")[2].strip()
                       for line in report.splitlines() if "PROVISIONAL:" in line}
        self.assertEqual({"UnknownA.esp", "UnknownB.esp"}, provisional)
        self.assertEqual(before, catalog.read_bytes())

    def test_invalid_run_never_writes_even_dry_run(self):
        catalog = self.base / "catalog.json"
        batch = self.base / "batch.json"
        catalog.write_text(json.dumps({"entries": []}), encoding="utf-8")
        batch.write_text(json.dumps({"entries": [self.candidate("Bad", 1, requires=["Missing"])]}),
                         encoding="utf-8")
        before = catalog.read_bytes()
        for dry_run in (True, False):
            args = SimpleNamespace(catalog=str(catalog), add=str(batch), dry_run=dry_run)
            with mock.patch.object(modops, "Context", return_value=None), \
                 mock.patch.object(modops.shutil, "copy2") as backup, \
                 mock.patch.object(modops, "write_text") as write:
                with self.assertRaises(modops.ModopsError):
                    modops.run_grow(args)
                backup.assert_not_called()
                write.assert_not_called()
            self.assertEqual(before, catalog.read_bytes())


if __name__ == "__main__":
    unittest.main()
