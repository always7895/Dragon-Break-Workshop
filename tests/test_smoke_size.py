import contextlib, inspect, io, json, subprocess, sys, unittest
from pathlib import Path
from unittest import mock
from fixture import CHILD_LIMIT, FakeMO2, modops, po, put, rbytes, rtxt, md, ae, at
from fixture_ess import make_sse_save
import modops_compact
from modops_size import (assign_batch_tiers, assign_tier, commit_go_size, counts, describe_go_resize,
                         future_size_entries, profile_size, selected_size, size_policy, sizes_json, tier_budget_table, validate_tier)
_jl = json.loads

class SizeUnitsSmoke(FakeMO2, unittest.TestCase):
    def catalogue(self, rows, **scale):
        value = {"schema": "modops.modlist-catalog.v1", "entries": rows,
                 "scale": {"size": 1000, "size_unit": 500, "size_base": 1000, "size_max": 5000,
                           "plugin_budget": _jl('{"soft_full":200,"hard_full":254,"reserve_full":10,"light":3800}'), **scale}}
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
        ae(["Base", "Independent"], [x["name"] for x in modops.read_catalogue(self.ctx)])
        self.ctx.size = 1500
        ae(({"Base", "Later", "Depends", "Patch", "Independent"}, 1500),
                         ({x["name"] for x in modops.read_catalogue(self.ctx)}, selected_size(self.ctx, modops.load_json(self.ctx.catalogue))))
        before = list(val["entries"])
        modops.write_catalogue(self.ctx.catalogue, val)
        ae((before, "1000", 3800), (modops.load_json(self.ctx.catalogue)["entries"], next(iter(counts(val))), modops.plugin_budget_policy(val)["light"]))

    def test_size_policy_cli_and_tier_status(self):
        for scale in _jl('[{"size":999},{"size":1250},{"size_max":500},{"size_unit":1000},{"size":true},{"size_max":9501}]'):
            with self.subTest(scale=scale), self.assertRaises(modops.ModopsError): size_policy({"scale": dict({"size": 1000}, **scale)})
        policy = size_policy({"scale": {"size": 1000}})
        for value in (999, 1250, 10500, True):
            with self.subTest(value=value), self.assertRaises(modops.ModopsError): validate_tier(value, policy)
        ae((10000, 10000, 10000), (validate_tier(10000, policy), *(size_policy({"scale": {"size": 10000, "size_max": 10000}})[k] for k in ("size",
            "size_max"))))  # a list of an older version
        self.catalogue([self.entry("A"), self.entry("B", tier=2000)])
        before = rbytes(self.ctx.catalogue)
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve().parents[1] / 'tools/modops.py'), "plan", "--sizes-json", "--catalog",
            str(self.ctx.catalogue)], capture_output=True, text=True, timeout=CHILD_LIMIT)
        ae((0, _jl('{"size":1000,"unit":500,"max":5000,"tiers":{"1000":1,"2000":1},"verified_max":1500,"unverified":[2000]}'), before, 1500),
                         (proc.returncode, json.loads(proc.stdout), rbytes(self.ctx.catalogue), sizes_json(modops.load_json(self.ctx.catalogue),
                             1500)["size"]), proc.stderr)
        v2 = self.catalogue([self.entry("A"), self.entry("B", tier=1500)], tier_status={"1500": "UNVERIFIED"})
        at(({"1500": "UNVERIFIED"}) == (sizes_json(v2)["status"]) and ("status") not in (sizes_json(self.catalogue([self.entry("A")]))))
        for bad in _jl('[{"1500":"PASS"},{"1250":"UNVERIFIED"},{"x":"VERIFIED"},[]]'):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError): sizes_json(self.catalogue([self.entry("A")], tier_status=bad))
        v3 = self.catalogue([self.entry("Current"), self.entry("DisabledFuture", tier=1500, enabled=False)])
        ae(({"1000": 1}, {"1000": 1}), (counts(v3), sizes_json(v3)["tiers"]))

    def test_grow_tiers_batch_and_topological_order(self):
        policy = size_policy({"scale": {}})
        existing = [self.entry(f"E{i:04d}") for i in range(1057)]
        ae((1500, 1500, 2000, 4500, 5000), (assign_tier(existing, [], {"name": "First"}, {}, policy),
                         assign_tier(existing, [self.entry(f"N{i}", tier=1500) for i in range(442)], {"name": "Continue"}, {}, policy),
                         assign_tier(existing, [self.entry(f"N{i}", tier=1500) for i in range(443)], {"name": "NextUnit"}, {}, policy),
                         assign_tier(existing, [], {"name": "User", "tier": 4500}, {}, policy), assign_tier(existing, [], {"name": "Batch"}, {"tier": 5000}, policy)))
        self.catalogue([self.entry("Base", category="2 UI, HUD, QoL")])
        out, adds, _, _ = modops.grow_plan(modops.load_json(self.ctx.catalogue), {"entries": [self.candidate("Candidate")]}, ctx=self.ctx)
        at(
            ((1000, 2)) == ((adds[0]["tier"], len(out["entries"]))) and ("tier") not in (next(e for e in out["entries"] if e["name"] == "Base"))
        )
        base = [self.entry(f"B{i:04d}") for i in range(1499)]
        for batch in ({"entries": [{"name": "Child", "requires": ["Target"]}, {"name": "Target"}]}, {"entries": [{"name": "Target"}, {"name": "Child", "requires": ["Target"]}]}):
            assigned = assign_batch_tiers(base, batch, policy)
            m = {r["name"]: assigned[i] for i, r in enumerate(batch["entries"])}
            ae((1500, 2000), (m["Target"], m["Child"]))
        out_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf): tiers = assign_batch_tiers([], {"entries": [_jl(
            '{"name":"Dependent","requires":["Foundation"],"tier":1500}'
        ), {"name": "Foundation", "tier": 2000}]}, policy)
        at(tiers[0] == 2000 and "raised tier" in out_buf.getvalue())
        with self.assertRaisesRegex(modops.ModopsError, "baseline"): assign_batch_tiers([], {"entries": [{"name": "Foundation", "tier": 1500}]}, policy, baseline=[{"name": "Foundation"}])
        with self.assertRaisesRegex(modops.ModopsError, "size-1000 dependency"): assign_batch_tiers([self.entry("Base", requires=["Foundation"])], {"entries": [{"name": "Foundation", "tier": 1500}]}, policy)
        self.catalogue([self.entry("Legacy", category="2 UI, HUD, QoL")])
        _, adds2, _, _ = modops.grow_plan(modops.load_json(self.ctx.catalogue), {"entries": [self.candidate("Child", modid=1000, fileid=2000, requires=["Target"], tier=1500),
                                                                                             self.candidate("Target", modid=1001, fileid=2001, tier=2000)]}, ctx=self.ctx)
        ae({"Child": 2000, "Target": 2000}, {r["name"]: r["tier"] for r in adds2})

    def test_budgets_and_compact_projection(self):
        large = self.entry("Large", tier=1500, plugins=[f"Full{i}.esp" for i in range(240)], light=False, priority=1)
        data = self.catalogue([self.entry("Small", plugins=[], priority=0), large])
        t1 = tier_budget_table(data, ctx=None, max_size=1000)
        t2 = tier_budget_table(data, ctx=None, max_size=2000)
        ae(([1000], False, [1000, 1500, 2000], t2[1]["full"]), ([r["size"] for r in t1], t1[0]["over"], [r["size"] for r in t2], t2[2]["full"]))
        self.ctx.command, self.ctx.size = "go", 1000
        self.assertIsInstance(modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx)), dict)
        self.ctx.size = 1500
        with self.assertRaisesRegex(modops.ModopsError, "size 1500 plugin budget exceeded: full 245/244"): modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx))
        self.ctx.compact = True
        with po(modops_compact, "budget_compaction_projection", ["Full0.esp"]):
            ae(["Full0.esp"], modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx))["proven_compaction"])

    def test_profile_write_prune_and_separator_placement(self):
        val = self.catalogue([self.entry("Current", category="2 UI, HUD, QoL", priority=0), self.entry("Future", category="2 UI, HUD, QoL", tier=1500, priority=1),
                              self.entry("Disabled", enabled=False, category="2 UI, HUD, QoL"), self.entry("BadRuntime", tier=1500, supported_runtimes=["1.5.97"], category="2 UI, HUD, QoL")])
        for name in ("Current", "Future", "Disabled", "BadRuntime"): modops.write_json(self.mp(name) / ".modops-install.json", {})
        self.ctx.command, self.ctx.size = "go", 1000
        ae(["Future"], [e["name"] for e in future_size_entries(self.ctx, val)])
        selected = modops.read_catalogue(self.ctx)
        modops.write_profile(self.ctx, selected)
        lines = rtxt(self.pf("modlist.txt")).splitlines()
        seps = [i for i, l in enumerate(lines) if "_separator" in l]
        at("+Current" in lines and "-Future" in lines and seps and lines.index("+Current") < lines.index("-Future") < seps[0])
        modops.prune(self.ctx, selected, archives=False)
        at((self.mp('Future')).exists() and (self.mp('Current')).exists()
                        and not (self.mp('Disabled')).exists() and not (self.mp('BadRuntime')).exists())

    def test_profile_state_precedence_and_resize_guards(self):
        cat = self.catalogue([self.entry("Base", priority=0), self.entry("Future", tier=1500, priority=1, plugins=["Future.esp"])])
        ae(1000, selected_size(self.ctx, cat))
        self.ctx.command, self.ctx.size = "go", 1500
        ae(1500, selected_size(self.ctx, cat))
        state = commit_go_size(self.ctx, cat)
        ae(("modops.size.v1", 1500, 1500), (modops.load_json(state)["schema"], modops.load_json(state)["size"], profile_size(self.ctx, size_policy(cat))))
        recorded = rbytes(state)
        for cmd in ("update", "conflicts", "compat", "capacity"):
            self.ctx.command, self.ctx.size = cmd, None
            ae(1500, selected_size(self.ctx, cat))
            self.ctx.size = 1000
            with self.subTest(cmd=cmd), self.assertRaisesRegex(modops.ModopsError, "use go --size 1000"): modops.read_catalogue(self.ctx)
            ae(recorded, rbytes(state))
        self.ctx.command, self.ctx.size = "go", 1000
        ae((1000, 1500), (selected_size(self.ctx, cat), modops.load_json(state)["size"]))
        selected = modops.read_catalogue(self.ctx)
        put(self.pf("plugins.txt"), "*Some.esp\n*Future.esp\n")  # the set the save was made with
        for folder in (self.pf("saves"),):  # tune keeps LocalSaves on
            with self.subTest(folder=str(folder)):
                md(folder)
                f = folder / "Newest.ess"
                put(f, make_sse_save(full=["Some.esp"], light=["Future.esp"]))
                vars(self.ctx).pop("_playthrough", None)  # one answer per run
                try:
                    with self.assertRaisesRegex(modops.ModopsError, "size 1000 would disable save plugins: future.esp"): describe_go_resize(self.ctx, cat, selected)
                    ae((["Future"], 1500), (describe_go_resize(self.ctx, cat, selected, allow_save_loss=True)["disabled"], modops.load_json(state)["size"]))
                finally: f.unlink()
        src = inspect.getsource(modops.go_profile)
        self.assertLess(src.index("write_profile(ctx, go.entries)"), src.index("commit_go_size(ctx,"))
