"""Tiered ModOps size-unit contracts. All fixtures are temp-only."""
import contextlib, inspect, io, json, subprocess, sys, unittest
from pathlib import Path
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, modops
from fixture_ess import make_sse_save
import modops_compact
from modops_size import (assign_batch_tiers, assign_tier, commit_go_size, counts, describe_go_resize,
                         future_size_entries, profile_size, selected_size, size_policy, sizes_json, tier_budget_table, validate_tier)

class SizeUnitsSmoke(FakeMO2, unittest.TestCase):
    def catalogue(self, rows, **scale):
        value = {"schema": "modops.modlist-catalog.v1", "entries": rows,
                 "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 5000,
                           "plugin_budget": {"soft_full": 200, "hard_full": 254, "reserve_full": 10, "light": 3800}, **scale}}
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, value)
        return value
    def candidate(self, name, **kw):
        return {"name": name, "kind": "nexus", "modid": kw.pop("modid", 55), "fileid": kw.pop("fileid", 75), "version": "1", "file_name": "Main",
                "file_version": "1", "plugins": [], "light": None, "category": "2 UI, HUD, QoL", "requires": kw.pop("requires", []),
                "cht": None, "runtime_evidence": "unverified", "why": "tier test", **kw}

    def test_default_tier_cascade_and_serialization(self):
        rows = [self.entry("Base", priority=0), self.entry("Later", tier=1500, priority=1), self.entry("Depends", requires=["Later"], priority=2),
                self.entry("Patch", patch_for=["Depends"], priority=3), self.entry("Independent", priority=4)]
        val = self.catalogue(rows)
        self.assertEqual(["Base", "Independent"], [x["name"] for x in modops.read_catalogue(self.ctx)])
        self.ctx.size = 1500
        self.assertEqual(({"Base", "Later", "Depends", "Patch", "Independent"}, 1500),
                         ({x["name"] for x in modops.read_catalogue(self.ctx)}, selected_size(self.ctx, modops.load_json(self.ctx.catalogue))))
        before = list(val["entries"])
        modops.write_catalogue(self.ctx.catalogue, val)
        self.assertEqual((before, "1000", 3800), (modops.load_json(self.ctx.catalogue)["entries"], next(iter(counts(val))), modops.plugin_budget_policy(val)["light"]))

    def test_size_policy_cli_and_tier_status(self):
        for scale in ({"size": 999}, {"size": 1250}, {"size_max": 500}, {"size_unit": 1000}, {"size": True}, {"size_max": 9501}):
            with self.subTest(scale=scale), self.assertRaises(modops.ModopsError): size_policy({"scale": dict({"size": 1000}, **scale)})
        policy = size_policy({"scale": {"size": 1000}})
        for value in (999, 1250, 5500, True):
            with self.subTest(value=value), self.assertRaises(modops.ModopsError): validate_tier(value, policy)
        self.assertEqual((5000, 5000, 5000), (validate_tier(5000, policy), *(size_policy({"scale": {"size": 10000, "size_max": 10000}})[k] for k in ("size", "size_max"))))  # a list of an older version
        self.catalogue([self.entry("A"), self.entry("B", tier=2000)])
        before = self.ctx.catalogue.read_bytes()
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve().parents[1] / "tools" / "modops.py"), "plan", "--sizes-json", "--catalog", str(self.ctx.catalogue)], capture_output=True, text=True, timeout=CHILD_LIMIT)
        self.assertEqual((0, {"size": 1000, "unit": 500, "max": 5000, "tiers": {"1000": 1, "2000": 1}, "verified_max": 1500, "unverified": [2000]}, before, 1500),
                         (proc.returncode, json.loads(proc.stdout), self.ctx.catalogue.read_bytes(), sizes_json(modops.load_json(self.ctx.catalogue), 1500)["size"]), proc.stderr)
        v2 = self.catalogue([self.entry("A"), self.entry("B", tier=1500)], tier_status={"1500": "UNVERIFIED"})
        self.assertEqual({"1500": "UNVERIFIED"}, sizes_json(v2)["status"])
        self.assertNotIn("status", sizes_json(self.catalogue([self.entry("A")])))
        for bad in ({"1500": "PASS"}, {"1250": "UNVERIFIED"}, {"x": "VERIFIED"}, []):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError): sizes_json(self.catalogue([self.entry("A")], tier_status=bad))
        v3 = self.catalogue([self.entry("Current"), self.entry("DisabledFuture", tier=1500, enabled=False)])
        self.assertEqual(({"1000": 1}, {"1000": 1}), (counts(v3), sizes_json(v3)["tiers"]))

    def test_grow_tiers_batch_and_topological_order(self):
        policy = size_policy({"scale": {}})
        existing = [self.entry(f"E{i:04d}") for i in range(1057)]
        self.assertEqual((1500, 1500, 2000, 4500, 5000), (assign_tier(existing, [], {"name": "First"}, {}, policy),
                         assign_tier(existing, [self.entry(f"N{i}", tier=1500) for i in range(442)], {"name": "Continue"}, {}, policy),
                         assign_tier(existing, [self.entry(f"N{i}", tier=1500) for i in range(443)], {"name": "NextUnit"}, {}, policy),
                         assign_tier(existing, [], {"name": "User", "tier": 4500}, {}, policy), assign_tier(existing, [], {"name": "Batch"}, {"tier": 5000}, policy)))
        self.catalogue([self.entry("Base", category="2 UI, HUD, QoL")])
        out, adds, _, _ = modops.grow_plan(modops.load_json(self.ctx.catalogue), {"entries": [self.candidate("Candidate")]}, ctx=self.ctx)
        self.assertEqual((1000, 2), (adds[0]["tier"], len(out["entries"])))
        self.assertNotIn("tier", next(e for e in out["entries"] if e["name"] == "Base"))
        base = [self.entry(f"B{i:04d}") for i in range(1499)]
        for batch in ({"entries": [{"name": "Child", "requires": ["Target"]}, {"name": "Target"}]}, {"entries": [{"name": "Target"}, {"name": "Child", "requires": ["Target"]}]}):
            assigned = assign_batch_tiers(base, batch, policy)
            m = {r["name"]: assigned[i] for i, r in enumerate(batch["entries"])}
            self.assertEqual((1500, 2000), (m["Target"], m["Child"]))
        out_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf): tiers = assign_batch_tiers([], {"entries": [{"name": "Dependent", "requires": ["Foundation"], "tier": 1500}, {"name": "Foundation", "tier": 2000}]}, policy)
        self.assertTrue(tiers[0] == 2000 and "raised tier" in out_buf.getvalue())
        with self.assertRaisesRegex(modops.ModopsError, "baseline"): assign_batch_tiers([], {"entries": [{"name": "Foundation", "tier": 1500}]}, policy, baseline=[{"name": "Foundation"}])
        with self.assertRaisesRegex(modops.ModopsError, "size-1000 dependency"): assign_batch_tiers([self.entry("Base", requires=["Foundation"])], {"entries": [{"name": "Foundation", "tier": 1500}]}, policy)
        self.catalogue([self.entry("Legacy", category="2 UI, HUD, QoL")])
        _, adds2, _, _ = modops.grow_plan(modops.load_json(self.ctx.catalogue), {"entries": [self.candidate("Child", modid=1000, fileid=2000, requires=["Target"], tier=1500),
                                                                                             self.candidate("Target", modid=1001, fileid=2001, tier=2000)]}, ctx=self.ctx)
        self.assertEqual({"Child": 2000, "Target": 2000}, {r["name"]: r["tier"] for r in adds2})

    def test_budgets_and_compact_projection(self):
        large = self.entry("Large", tier=1500, plugins=[f"Full{i}.esp" for i in range(240)], light=False, priority=1)
        data = self.catalogue([self.entry("Small", plugins=[], priority=0), large])
        t1 = tier_budget_table(data, ctx=None, max_size=1000)
        t2 = tier_budget_table(data, ctx=None, max_size=2000)
        self.assertEqual(([1000], False, [1000, 1500, 2000], t2[1]["full"]), ([r["size"] for r in t1], t1[0]["over"], [r["size"] for r in t2], t2[2]["full"]))
        self.ctx.command, self.ctx.size = "go", 1000
        self.assertIsInstance(modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx)), dict)
        self.ctx.size = 1500
        with self.assertRaisesRegex(modops.ModopsError, "size 1500 plugin budget exceeded: full 245/244"): modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx))
        self.ctx.compact = True
        with mock.patch.object(modops_compact, "budget_compaction_projection", return_value=["Full0.esp"]):
            self.assertEqual(["Full0.esp"], modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx))["proven_compaction"])

    def test_profile_write_prune_and_separator_placement(self):
        val = self.catalogue([self.entry("Current", category="2 UI, HUD, QoL", priority=0), self.entry("Future", category="2 UI, HUD, QoL", tier=1500, priority=1),
                              self.entry("Disabled", enabled=False, category="2 UI, HUD, QoL"), self.entry("BadRuntime", tier=1500, supported_runtimes=["1.5.97"], category="2 UI, HUD, QoL")])
        for name in ("Current", "Future", "Disabled", "BadRuntime"): modops.write_json(self.mo2 / "mods" / name / ".modops-install.json", {})
        self.ctx.command, self.ctx.size = "go", 1000
        self.assertEqual(["Future"], [e["name"] for e in future_size_entries(self.ctx, val)])
        selected = modops.read_catalogue(self.ctx)
        modops.write_profile(self.ctx, selected)
        lines = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8").splitlines()
        seps = [i for i, l in enumerate(lines) if "_separator" in l]
        self.assertTrue("+Current" in lines and "-Future" in lines and seps and lines.index("+Current") < lines.index("-Future") < seps[0])
        modops.prune(self.ctx, selected, archives=False)
        self.assertTrue((self.mo2 / "mods" / "Future").exists() and (self.mo2 / "mods" / "Current").exists()
                        and not (self.mo2 / "mods" / "Disabled").exists() and not (self.mo2 / "mods" / "BadRuntime").exists())

    def test_profile_state_precedence_and_resize_guards(self):
        cat = self.catalogue([self.entry("Base", priority=0), self.entry("Future", tier=1500, priority=1, plugins=["Future.esp"])])
        self.assertEqual(1000, selected_size(self.ctx, cat))
        self.ctx.command, self.ctx.size = "go", 1500
        self.assertEqual(1500, selected_size(self.ctx, cat))
        state = commit_go_size(self.ctx, cat)
        self.assertEqual(("modops.size.v1", 1500, 1500), (modops.load_json(state)["schema"], modops.load_json(state)["size"], profile_size(self.ctx, size_policy(cat))))
        recorded = state.read_bytes()
        for cmd in ("update", "conflicts", "compat", "capacity"):
            self.ctx.command, self.ctx.size = cmd, None
            self.assertEqual(1500, selected_size(self.ctx, cat))
            self.ctx.size = 1000
            with self.subTest(cmd=cmd), self.assertRaisesRegex(modops.ModopsError, "use go --size 1000"): modops.read_catalogue(self.ctx)
            self.assertEqual(recorded, state.read_bytes())
        self.ctx.command, self.ctx.size = "go", 1000
        self.assertEqual((1000, 1500), (selected_size(self.ctx, cat), modops.load_json(state)["size"]))
        selected = modops.read_catalogue(self.ctx)
        (self.ctx.profile_dir / "plugins.txt").write_text("*Some.esp\n*Future.esp\n", encoding="utf-8")  # the set the save was made with
        for folder in (self.ctx.profile_dir / "saves",):  # tune keeps LocalSaves on
            with self.subTest(folder=str(folder)):
                folder.mkdir(parents=True, exist_ok=True)
                f = folder / "Newest.ess"
                f.write_bytes(make_sse_save(full=["Some.esp"], light=["Future.esp"]))
                vars(self.ctx).pop("_playthrough", None)  # one answer per run
                try:
                    with self.assertRaisesRegex(modops.ModopsError, "size 1000 would disable save plugins: future.esp"): describe_go_resize(self.ctx, cat, selected)
                    self.assertEqual((["Future"], 1500), (describe_go_resize(self.ctx, cat, selected, allow_save_loss=True)["disabled"], modops.load_json(state)["size"]))
                finally: f.unlink()
        src = inspect.getsource(modops.go_profile)
        self.assertLess(src.index("write_profile(ctx, go.entries)"), src.index("commit_go_size(ctx,"))
