import contextlib, copy, io, json, re, unittest
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops


class GrowReplacementSmoke(FakeMO2, unittest.TestCase):
    def candidate(self, name, ident, **fields):
        return {"name": name, "kind": "nexus", "modid": ident, "fileid": ident, "version": "1",
                "file_name": "main", "file_version": "1", "plugins": ["Shared.esp"], "light": False,
                "category": "Core", "requires": [], "cht": None, "runtime_evidence": "none", "why": "test", **fields}

    def plan(self, rows, existing=()):
        return modops.grow_plan({"entries": list(existing)}, {"entries": rows})

    def test_replacement_ordering_duplicates_and_error_aggregation(self):
        base = self.entry("Base", plugins=["shared.ESP"], priority=0)
        res, _, _, bud = self.plan([self.candidate("Patch", 10, patch_for=["bASE"])], [base])
        pos = {r["name"]: r["priority"] for r in res["entries"]}
        self.assertLess(pos["Patch"], pos["Base"])
        self.assertEqual(self.plan([self.candidate("Other", 11, plugins=[])], [base])[3]["full"], bud["full"])

        b2 = self.entry("Base", plugins=["Shared.esp"], priority=0)
        mid, top = self.candidate("Middle", 10, patch_for=["base"]), self.candidate("Top", 11, patch_for=["BASE", "middle"])
        for batch in ([mid, top], [top, mid]):
            p2 = {r["name"]: r["priority"] for r in self.plan(batch, [b2])[0]["entries"]}
            self.assertTrue(p2["Top"] < p2["Middle"] < p2["Base"])
        for bad_batch in ([self.candidate("Middle", 10, patch_for=["Base"]), self.candidate("Top", 11, patch_for=["Middle"])],
                          [self.candidate("Other", 12)]):
            with self.assertRaisesRegex(modops.ModopsError, "duplicate plugin"):
                self.plan(bad_batch, [b2])

        cat, batch = {"entries": []}, {"entries": [
            self.candidate("One", 1, requires=["Missing"], patch_for=["Two"]),
            self.candidate("Two", 2, patch_for=["One"], plugins=[]),
            self.candidate("one", 1, plugins=[], light="bad", version=None),
            {"name": "Broken", "kind": "github", "plugins": 42}, None]}
        snap = copy.deepcopy((cat, batch))
        with self.assertRaises(modops.ModopsError) as c1:
            modops.grow_plan(cat, batch)
        for t in ("duplicate mod name", "duplicate Nexus", "missing requires target", "cyclic dependencies",
                  "light must", "version must", "plugins must", "GitHub repo required", "entry must be an object"):
            self.assertIn(t, str(c1.exception))
        self.assertEqual(snap, (cat, batch))

        with self.assertRaises(modops.ModopsError) as c2:
            self.plan([self.candidate("Large", 10, plugins=[f"Plugin{i}.esp" for i in range(245)], requires=["Missing"], light=False), None])
        for t in ("plugin budget exceeded", "partial invalid input", "missing requires target", "entry must be an object"):
            self.assertIn(t, str(c2.exception))

    def test_partial_report_and_no_writes_on_invalid_run(self):
        catalog, batch = self.base / "catalog.json", self.base / "batch.json"
        catalog.write_text(json.dumps({"entries": [], "scale": {"plugin_budget": {"soft_full": 5, "hard_full": 7, "reserve_full": 1, "light": 2}}}), encoding="utf-8")
        batch.write_text(json.dumps({"entries": [self.candidate("Bad", 1, requires=["Missing"], light=None, plugins=["UnknownA.esp", "UnknownB.esp"])]}), encoding="utf-8")
        before, out = catalog.read_bytes(), io.StringIO()
        with mock.patch.object(modops, "Context", return_value=None), contextlib.redirect_stdout(out):
            with self.assertRaises(modops.ModopsError):
                modops.run_grow(SimpleNamespace(catalog=str(catalog), add=str(batch), dry_run=True))
        rep = out.getvalue()
        self.assertEqual((7, 6, 0, 2), tuple(map(int, re.search(r"\bfull\s+(\d+)/(\d+),\s+light\s+(\d+)/(\d+)", rep).groups())))
        self.assertEqual({"UnknownA.esp", "UnknownB.esp"}, {l.partition("PROVISIONAL:")[2].strip() for l in rep.splitlines() if "PROVISIONAL:" in l})
        self.assertEqual(before, catalog.read_bytes())

        catalog.write_text(json.dumps({"entries": []}), encoding="utf-8")
        batch.write_text(json.dumps({"entries": [self.candidate("Bad", 1, requires=["Missing"])]}), encoding="utf-8")
        b_raw = catalog.read_bytes()
        for dry in (True, False):
            with mock.patch.object(modops, "Context", return_value=None), \
                 mock.patch.object(modops.shutil, "copy2") as bk, mock.patch.object(modops, "write_text") as wr:
                with self.assertRaises(modops.ModopsError):
                    modops.run_grow(SimpleNamespace(catalog=str(catalog), add=str(batch), dry_run=dry))
                self.assertEqual((0, 0, b_raw), (bk.call_count, wr.call_count, catalog.read_bytes()))


if __name__ == "__main__":
    unittest.main()
