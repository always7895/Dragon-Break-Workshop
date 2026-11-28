"""Tiered ModOps size-unit contracts. All fixtures are temp-only."""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from fixture import FakeMO2, modops
from modops_size import (assign_tier, counts, enforce_tier_budgets, selected_size,
                         size_policy, sizes_json, tier_budget_table, validate_tier)


class SizeUnitsSmoke(FakeMO2, unittest.TestCase):
    def catalogue(self, rows, **scale):
        value = {"schema": "modops.modlist-catalog.v1",
                 "entries": rows, "scale": {"size": 1000, "size_unit": 500,
                                           "size_base": 1000, "size_max": 10000,
                                           "plugin_budget": {
                                               "soft_full": 200, "hard_full": 254,
                                               "reserve_full": 10, "light": 3800}}}
        value["scale"].update(scale)
        self.catalog(rows)
        modops.write_catalogue(self.ctx.catalogue, value)
        return value

    def test_default_tier_and_cascade_requirements(self):
        rows = [self.entry("Base", priority=0),
                self.entry("Later", tier=1500, priority=1),
                self.entry("Depends", requires=["Later"], priority=2),
                self.entry("Patch", patch_for=["Depends"], priority=3),
                self.entry("Independent", priority=4)]
        self.catalogue(rows)
        self.assertEqual(["Base", "Independent"],
                         [x["name"] for x in modops.read_catalogue(self.ctx)])
        self.ctx.size = 1500
        self.assertEqual(set(x["name"] for x in modops.read_catalogue(self.ctx)),
                         {"Base", "Later", "Depends", "Patch", "Independent"})
        self.assertEqual(1500, selected_size(self.ctx, modops.load_json(self.ctx.catalogue)))

    def test_size_policy_invalid_unit_multiples_and_ranges(self):
        for scale in ({"size": 999}, {"size": 1250}, {"size": 10500},
                      {"size_max": 10500}, {"size_unit": 1000},
                      {"size": True}, {"size_max": 9501}):
            with self.subTest(scale=scale), self.assertRaises(modops.ModopsError):
                size_policy({"scale": dict({"size": 1000}, **scale)})
        policy = size_policy({"scale": {"size": 1000}})
        for value in (999, 1250, 10500, True):
            with self.subTest(value=value), self.assertRaises(modops.ModopsError):
                validate_tier(value, policy)
        self.assertEqual(10000, validate_tier(10000, policy))

    def test_cli_sizes_json_is_read_only_no_mo2_required(self):
        self.catalogue([self.entry("A"), self.entry("B", tier=2000)])
        before = self.ctx.catalogue.read_bytes()
        process = subprocess.run([sys.executable, "-B", str(
            Path(__file__).resolve().parents[1] / "tools" / "modops.py"),
            "plan", "--sizes-json", "--catalog", str(self.ctx.catalogue)],
            capture_output=True, text=True, timeout=20)
        self.assertEqual(0, process.returncode, process.stderr)
        self.assertEqual({"size": 1000, "unit": 500, "max": 10000,
                          "tiers": {"1000": 1, "2000": 1},
                          "verified_max": 1500, "unverified": [2000]},
                         json.loads(process.stdout))
        self.assertEqual(before, self.ctx.catalogue.read_bytes())
        self.assertEqual(1500, sizes_json(
            modops.load_json(self.ctx.catalogue), 1500)["size"])

    def test_grow_assigns_boundary_and_explicit_overrides(self):
        policy = size_policy({"scale": {}})
        existing = [self.entry(f"E{i:04d}") for i in range(1057)]
        self.assertEqual(1500, assign_tier(existing, [],
                                         {"name": "First"}, {}, policy))
        self.assertEqual(1500, assign_tier(existing, [self.entry(
            f"Next{i:03d}", tier=1500) for i in range(442)],
            {"name": "Continue"}, {}, policy))
        self.assertEqual(2000, assign_tier(existing, [self.entry(
            f"Next{i:03d}", tier=1500) for i in range(443)],
            {"name": "NextUnit"}, {}, policy))
        self.assertEqual(7500, assign_tier(existing, [],
                         {"name": "User", "tier": 7500}, {}, policy))
        self.assertEqual(5000, assign_tier(existing, [],
                         {"name": "Batch"}, {"tier": 5000}, policy))

    def test_growth_writes_tier_without_editing_existing_rows(self):
        rows = [self.entry("Base", category="2 UI, HUD, QoL")]
        self.catalogue(rows)
        candidates = [
            {"name": "Candidate", "kind": "nexus", "modid": 55, "fileid": 75,
             "version": "1", "file_name": "Main", "file_version": "1",
             "plugins": [], "light": None, "category": "2 UI, HUD, QoL",
             "requires": [], "cht": None, "runtime_evidence": "unverified",
             "why": "size test"}]
        output, additions, _, _ = modops.grow_plan(
            modops.load_json(self.ctx.catalogue), {"entries": candidates}, ctx=self.ctx)
        self.assertEqual(1000, additions[0]["tier"])
        self.assertNotIn("tier", next(entry for entry in output["entries"]
                                      if entry["name"] == "Base"))
        self.assertEqual(len(output["entries"]), 2)

    def test_budget_refused_at_size_with_fixed_engine_limits(self):
        large = [self.entry("Large", tier=1500,
                            plugins=[f"Full{i}.esp" for i in range(240)],
                            light=False)]
        self.catalogue([self.entry("Base"), *large])
        with self.assertRaisesRegex(modops.ModopsError, "size 1500.*full 245/244"):
            enforce_tier_budgets(modops.load_json(self.ctx.catalogue), ctx=None)

    def test_smaller_profile_disables_future_installed_mod_without_deleting(self):
        self.catalogue([self.entry("Keep", priority=0),
                        self.entry("Future", tier=1500, priority=1)])
        for name in ("Keep", "Future"):
            (self.mo2 / "mods" / name).mkdir()
        self.ctx.profile_dir.mkdir(parents=True)
        modops.write_text(self.ctx.profile_dir / "modlist.txt",
                          "+Keep\n+Future\n")
        selected = modops.read_catalogue(self.ctx)
        modops.write_profile(self.ctx, selected)
        listing = (self.ctx.profile_dir / "modlist.txt").read_text(encoding="utf-8")
        self.assertIn("+Keep\n", listing)
        self.assertIn("-Future\n", listing)
        self.assertTrue((self.mo2 / "mods" / "Future").is_dir())
        # Only synthetic folders in a temp directory are touched.
        modops.prune(self.ctx, selected, archives=False)
        self.assertTrue((self.mo2 / "mods" / "Future").is_dir())

    def test_catalogue_serialization_retains_entry_values(self):
        value = self.catalogue([self.entry("Base"), self.entry("Other")])
        before = list(value["entries"])
        modops.write_catalogue(self.ctx.catalogue, value)
        self.assertEqual(before, modops.load_json(self.ctx.catalogue)["entries"])
        self.assertEqual("1000", next(iter(counts(value))))
        self.assertEqual(3800, modops.plugin_budget_policy(value)["light"])


    def test_profile_state_precedence_and_only_go_resizes(self):
        from modops_size import profile_size, commit_go_size
        catalogue=self.catalogue([self.entry("Base"),self.entry("Future",tier=1500)])
        self.assertEqual(1000,selected_size(self.ctx,catalogue))
        self.ctx.size=1500
        self.ctx.command="go"
        self.assertEqual(1500,selected_size(self.ctx,catalogue))
        state=commit_go_size(self.ctx,catalogue)
        self.assertEqual("modops.size.v1",modops.load_json(state)["schema"])
        self.assertEqual(1500,modops.load_json(state)["size"])
        self.assertEqual(1500,profile_size(self.ctx,size_policy(catalogue)))
        self.ctx.size=None
        self.ctx.command="update"
        self.assertEqual(1500,selected_size(self.ctx,catalogue))
        for command in ("update","conflicts","compat","capacity"):
            self.ctx.command=command
            self.ctx.size=1000
            with self.subTest(command=command), self.assertRaisesRegex(
                    modops.ModopsError,"use go --size 1000"):
                selected_size(self.ctx,catalogue)
            self.assertEqual(1500,modops.load_json(state)["size"])
        self.ctx.command="go"
        self.assertEqual(1000,selected_size(self.ctx,catalogue))
        self.assertEqual(1500,modops.load_json(state)["size"])  # read-only selection



    def test_downsize_checks_both_save_roots_and_requires_explicit_override(self):
        from modops_size import commit_go_size, describe_go_resize
        import struct
        catalogue=self.catalogue([
            self.entry("Base",priority=0),
            self.entry("Future",tier=1500,plugins=["Future.esp"],priority=1)])
        self.ctx.command="go"
        self.ctx.size=1500
        commit_go_size(self.ctx,catalogue)
        self.ctx.size=1000
        selected=modops.read_catalogue(self.ctx)
        for folder in (self.ini/"Saves",self.ctx.profile_dir/"saves"):
            with self.subTest(folder=str(folder)):
                folder.mkdir(parents=True,exist_ok=True)
                from fixture_ess import make_sse_save
                file=folder/"Newest.ess"
                file.write_bytes(make_sse_save(
                    full=["Some.esp"], light=["Future.esp"]))
                try:
                    with self.assertRaisesRegex(modops.ModopsError,
                        "size 1000 would disable save plugins: future.esp"):
                        describe_go_resize(self.ctx,catalogue,selected)
                    ok=describe_go_resize(self.ctx,catalogue,selected,
                                          allow_save_loss=True)
                    self.assertEqual(["Future"],ok["disabled"])
                    self.assertEqual(1500,modops.load_json(
                        self.ctx.profile_dir/"modops-size.json")["size"])
                finally:
                    file.unlink()



    def test_batch_tiers_dependency_order_both_boundary_orders(self):
        from modops_size import assign_batch_tiers
        policy=size_policy({"scale":{}})
        base=[self.entry(f"B{i:04d}") for i in range(1499)]
        for batch in (
            {"entries":[{"name":"Child","requires":["Target"]},
                        {"name":"Target"}]},
            {"entries":[{"name":"Target"},
                        {"name":"Child","requires":["Target"]}]}):
            with self.subTest(names=[e["name"] for e in batch["entries"]]):
                assigned=assign_batch_tiers(base,batch,policy)
                mapping={row["name"]:assigned[i] for i,row in enumerate(batch["entries"])}
                self.assertEqual(1500,mapping["Target"])
                self.assertEqual(2000,mapping["Child"])
                self.assertGreaterEqual(mapping["Child"],mapping["Target"])

    def test_explicit_lower_tier_raised_and_baseline_forbidden(self):
        from modops_size import assign_batch_tiers
        policy=size_policy({"scale":{}})
        rows={"entries":[{"name":"Dependent","requires":["Foundation"],"tier":1500},
                         {"name":"Foundation","tier":2000}]}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            tiers=assign_batch_tiers([],rows,policy)
        self.assertEqual(2000,tiers[0])
        self.assertIn("raised tier",output.getvalue())
        with self.assertRaisesRegex(modops.ModopsError,"baseline"):
            assign_batch_tiers([],{"entries":[{"name":"Foundation","tier":1500}]},
                               policy,baseline=[{"name":"Foundation"}])
        with self.assertRaisesRegex(modops.ModopsError,"size-1000 dependency"):
            assign_batch_tiers([self.entry("Base",requires=["Foundation"])],
                               {"entries":[{"name":"Foundation","tier":1500}]},policy)

    def test_grow_plan_integrates_topological_tier_for_out_of_order_input(self):
        self.catalogue([self.entry("Legacy",category="2 UI, HUD, QoL")])
        def candidate(name, **kw):
            return {"name":name,"kind":"nexus","modid":1000 if name=="Child" else 1001,
                    "fileid":2000 if name=="Child" else 2001,
                    "version":"1","file_name":"Main","file_version":"1",
                    "plugins":[],"light":None,"category":"2 UI, HUD, QoL",
                    "requires":kw.pop("requires",[]),"cht":None,
                    "runtime_evidence":"unverified","why":"tier test",**kw}
        rows=[candidate("Child",requires=["Target"],tier=1500),
              candidate("Target",tier=2000)]
        out,additions,_,_=modops.grow_plan(modops.load_json(self.ctx.catalogue),
                                           {"entries":rows},ctx=self.ctx)
        tiers={row["name"]:row["tier"] for row in additions}
        self.assertEqual(2000,tiers["Child"])
        self.assertEqual(2000,tiers["Target"])



    def test_only_chosen_size_is_budgeted_and_compact_projection_is_opt_in(self):
        from unittest import mock
        from modops_compact import budget_compaction_projection
        import modops_compact
        data=self.catalogue([self.entry("Small",plugins=[],priority=0),
                             self.entry("Large",tier=1500,
                                        plugins=[f"P{i}.esp" for i in range(240)],
                                        priority=1,light=False)])
        table=tier_budget_table(data,ctx=None,max_size=1000)
        self.assertEqual([1000],[r["size"] for r in table])
        self.assertFalse(table[0]["over"])
        # shortcut: no catalogue tier-2000 key exists yet; the requested size still gets its own row
        table=tier_budget_table(data,ctx=None,max_size=2000)
        self.assertEqual([1000,1500,2000],[r["size"] for r in table])
        self.assertEqual(table[1]["full"],table[2]["full"])
        self.ctx.command="go"
        self.ctx.size=1000
        self.assertIsInstance(modops.enforce_install_budget(self.ctx,
            modops.read_catalogue(self.ctx)),dict)
        self.ctx.size=1500
        with self.assertRaisesRegex(modops.ModopsError,"size 1500 plugin budget exceeded: full 245/244"):
            modops.enforce_install_budget(self.ctx,modops.read_catalogue(self.ctx))
        self.ctx.compact=True
        with mock.patch.object(modops_compact,"budget_compaction_projection",
                               return_value=["P0.esp"]):
            budget=modops.enforce_install_budget(self.ctx,
                                                 modops.read_catalogue(self.ctx))
        self.assertEqual(["P0.esp"],budget["proven_compaction"])



    def test_prune_preserves_only_valid_future_tier_mods(self):
        from modops_size import future_size_entries
        value=self.catalogue([
            self.entry("Current",category="2 UI, HUD, QoL"),
            self.entry("Future",tier=1500,category="2 UI, HUD, QoL"),
            self.entry("Disabled",enabled=False,category="2 UI, HUD, QoL"),
            self.entry("BadRuntime",tier=1500,
                       supported_runtimes=["1.5.97"],category="2 UI, HUD, QoL")])
        for name in ("Current","Future","Disabled","BadRuntime"):
            (self.mo2/"mods"/name).mkdir()
        self.ctx.command="go"
        self.ctx.size=1000
        self.assertEqual(["Future"],
            [e["name"] for e in future_size_entries(self.ctx,value)])
        modops.prune(self.ctx,modops.read_catalogue(self.ctx),archives=False)
        self.assertTrue((self.mo2/"mods"/"Future").exists())
        self.assertTrue((self.mo2/"mods"/"Current").exists())
        self.assertFalse((self.mo2/"mods"/"Disabled").exists())
        self.assertFalse((self.mo2/"mods"/"BadRuntime").exists())



    def test_tier_status_labels_unverified_tiers(self):
        value = self.catalogue([self.entry("A"), self.entry("B", tier=1500)],
                               tier_status={"1500": "UNVERIFIED"})
        self.assertEqual({"1500": "UNVERIFIED"}, sizes_json(value)["status"])
        self.assertNotIn("status", sizes_json(self.catalogue([self.entry("A")])))
        for bad in ({"1500": "PASS"}, {"1250": "UNVERIFIED"}, {"x": "VERIFIED"}, []):
            with self.subTest(bad=bad), self.assertRaises(modops.ModopsError):
                sizes_json(self.catalogue([self.entry("A")], tier_status=bad))

    def test_disabled_rows_do_not_advertise_a_built_size(self):
        value=self.catalogue([self.entry("Current"),
            self.entry("DisabledFuture",tier=1500,enabled=False)])
        self.assertEqual({"1000":1},counts(value))
        self.assertEqual({"1000":1},sizes_json(value)["tiers"])

    def test_future_tier_disabled_mod_stays_under_category_separator(self):
        self.catalogue([self.entry("Current",category="2 UI, HUD, QoL",priority=0),
                        self.entry("Future",category="2 UI, HUD, QoL",
                                   tier=1500,priority=1)])
        for name in ("Current","Future"):
            (self.mo2/"mods"/name).mkdir()
        self.ctx.command="go"
        self.ctx.size=1000
        selected=modops.read_catalogue(self.ctx)
        modops.write_profile(self.ctx,selected)
        lines=(self.ctx.profile_dir/"modlist.txt").read_text(encoding="utf-8").splitlines()
        pos=lines.index("-Future")
        separators=[i for i,line in enumerate(lines) if "_separator" in line]
        self.assertTrue(separators)
        self.assertLess(pos,separators[0],lines)
        self.assertLess(lines.index("+Current"),pos)

    def test_profile_state_unchanged_for_update_conflicts_and_compat(self):
        from modops_size import commit_go_size
        value=self.catalogue([self.entry("Base"),
                              self.entry("Higher",tier=1500)])
        self.ctx.command="go"
        self.ctx.size=1500
        marker=commit_go_size(self.ctx,value)
        recorded=marker.read_bytes()
        for command in ("update","conflicts","compat"):
            with self.subTest(command=command):
                self.ctx.command=command
                self.ctx.size=1000
                with self.assertRaisesRegex(modops.ModopsError,
                    "use go --size 1000"):
                    modops.read_catalogue(self.ctx)
                self.assertEqual(recorded,marker.read_bytes())
        self.ctx.size=None
        self.ctx.command="update"
        self.assertEqual(1500,selected_size(self.ctx,value))
        self.assertEqual(recorded,marker.read_bytes())



    def test_upsize_profile_state_committed_before_late_failure_and_guarded(self):
        from modops_size import commit_go_size, describe_go_resize
        from fixture_ess import make_sse_save
        import inspect
        value = self.catalogue([
            self.entry("Base", priority=0),
            self.entry("Future", tier=1500, priority=1,
                       plugins=["Future.esp"])])
        self.ctx.command = "go"
        self.ctx.size = 1000
        commit_go_size(self.ctx, value)
        self.ctx.size = 1500
        selected = modops.read_catalogue(self.ctx)
        modops.write_profile(self.ctx, selected)
        commit_go_size(self.ctx, value)  # installation succeeded, later QA fails
        self.assertEqual(1500, modops.load_json(
            self.ctx.profile_dir / "modops-size.json")["size"])
        source = inspect.getsource(modops.run_go)
        self.assertIn("write_profile(ctx,entries)\n        from modops_size import commit_go_size",
                      source)
        self.assertLess(source.index("commit_go_size(ctx,"),
                        source.index("cap=capacity(ctx,fix=True)"))
        self.ctx.size = None  # next go without --size retains 1500
        self.assertEqual(1500, selected_size(self.ctx, value))
        self.assertEqual(2, len(modops.read_catalogue(self.ctx)))
        save_folder = self.ini / "Saves"
        save_folder.mkdir(parents=True)
        (save_folder / "later.ess").write_bytes(make_sse_save(
            full=["Future.esp"], light=["Later.esl"]))
        self.ctx.size = 1000
        smaller = modops.read_catalogue(self.ctx)
        with self.assertRaisesRegex(modops.ModopsError, "future.esp"):
            describe_go_resize(self.ctx, value, smaller)
        self.assertEqual(1500, modops.load_json(
            self.ctx.profile_dir / "modops-size.json")["size"])



if __name__ == "__main__":
    unittest.main()
