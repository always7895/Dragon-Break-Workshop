"""TEMP-only Synthesis controller tests; provisioning and execution are mocked."""
import contextlib, struct, unittest
from unittest import mock
from fixture import FakeMO2, modops
import modops_compat, modops_mcm, modops_stability as stability, modops_synthesis as synthesis

plugin_bytes = lambda: struct.pack("<4sIIIIHH", b"TES4", 18, 0, 0, 0, 44, 0) + b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800)

class SynthesisControllerSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.entries = [self.entry("Base", plugins=["Base.esp", "Disabled.esp"], disabled_plugins=["Disabled.esp"])]
        for mod, plugins in (("Base", ("Base.esp", "Disabled.esp")), ("Unmanaged", ("Unmanaged.esp",)), ("Dormant", ("Dormant.esp",)), ("Synthesis Output", ("Synthesis.esp",))):
            (self.mo2 / "mods" / mod).mkdir()
            for n in plugins:
                (self.mo2 / "mods" / mod / n).write_bytes(plugin_bytes())
        self.output = self.mo2 / "mods/Synthesis Output/Synthesis.esp"
        self.config = {"enabled": True, "output_mod": "Synthesis Output", "outputs": ["Synthesis.esp"], "max_masters": 200, "patchers": {"Example": {}}}
        self.cli = {"root": str(self.base / "cli"), "manifest": str(self.base / "manifest.json"), "sha256": "a" * 64}
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": self.entries, "synthesis": self.config})
        modops.write_json(self.output.parent / synthesis.RECEIPT, {"schema": "modops.synthesis-receipt.v1", "plugins": ["Synthesis.esp"], "files": synthesis._tree(self.output.parent, exclude=(synthesis.RECEIPT,))})
        self.reset_profile()
        for name in ("run_mo2_generator", "download_verified"):
            p = mock.patch.object(modops, name, side_effect=AssertionError(name))
            p.start()
            self.addCleanup(p.stop)

    def reset_profile(self, output="disabled"):
        mod = {"disabled": "-Synthesis Output\n", "plugin_disabled": "+Synthesis Output\n", "fresh": "", "active": "+Synthesis Output\n"}[output]
        plug = {"disabled": "Synthesis.esp\n", "plugin_disabled": "Synthesis.esp\n", "fresh": "", "active": "*Synthesis.esp\n"}[output]
        (self.ctx.profile_dir / "modlist.txt").write_text("+Unmanaged\n-Dormant\n+Base\n" + mod, encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Base.esp\nDisabled.esp\n*Unmanaged.esp\n" + plug, encoding="utf-8")
        (self.ctx.profile_dir / "loadorder.txt").write_text("Base.esp\nDisabled.esp\nUnmanaged.esp\n" + ("" if output == "fresh" else "Synthesis.esp\n"), encoding="utf-8")

    profile = lambda self: {n: (self.ctx.profile_dir / n).read_bytes() for n in ("modlist.txt", "plugins.txt", "loadorder.txt")}
    lines = lambda self, name: (self.ctx.profile_dir / name).read_text(encoding="utf-8-sig").splitlines()
    result = lambda self, status: {"status": status, "output_mod": "Synthesis Output", "plugins": ["Synthesis.esp"], "release": "0.36.6"}

    @contextlib.contextmanager
    def _go_patches(self, *extra):
        base = [
            mock.patch.object(modops, "build_identity", return_value="fixture"), mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"), mock.patch.object(modops, "require_job_breakaway"), mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"), mock.patch.object(modops, "ensure_skse"), mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]), mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(modops, "go_loot", return_value={"status": "SKIPPED"}), mock.patch.object(modops, "run_conflicts", side_effect=lambda ctx, entries, **kw: (entries, {})),
            mock.patch.object(modops, "generate", return_value=False), mock.patch.object(modops, "run_one_game_stage", return_value=0), mock.patch.object(modops, "prune"),
            mock.patch.object(modops_mcm, "apply", return_value={"blockers": []}), mock.patch.object(modops_compat, "compat", return_value={}),
            mock.patch.object(modops_compat, "summary", return_value="compat"), mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}), mock.patch.object(stability, "tune", return_value={}),
            mock.patch.object(stability, "skse_scan", return_value={}), mock.patch.object(stability, "grass_precache", return_value={"status": "SKIPPED"}),
            mock.patch.object(stability, "baseline_status", return_value={"ready": True, "blockers": [], "unverified": []}),
            mock.patch.object(stability, "soak", return_value={"status": "PASS"}), *extra]
        with contextlib.ExitStack() as s:
            for p in base:
                s.enter_context(p)
            yield

    def test_disabled_activation_retention_and_rollback(self):
        for cfg in ({"enabled": False, "patchers": {"Example": {}}}, {"enabled": True, "patchers": {}}):
            before = self.profile()
            with mock.patch.object(modops, "ensure_synthesis_bundle") as prov, mock.patch.object(modops, "run_synthesis") as run:
                entries, res = modops.apply_synthesis(self.ctx, self.entries, cfg)
            self.assertEqual((0, 0, self.entries, before), (prov.call_count, run.call_count, entries, self.profile()))
            self.assertTrue(res.get("status") not in ("GENERATED", "CURRENT") and "-Synthesis Output" in self.lines("modlist.txt") and "*Synthesis.esp" not in self.lines("plugins.txt"))
        for status in ("GENERATED", "CURRENT"):
            self.reset_profile("fresh")
            with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli) as prov, mock.patch.object(modops, "run_synthesis", side_effect=[self.result(status), self.result("CURRENT")]) as run:
                entries, res = modops.apply_synthesis(self.ctx, self.entries, self.config)
            mods, plugs, order = self.lines("modlist.txt"), self.lines("plugins.txt"), self.lines("loadorder.txt")
            self.assertTrue(res["status"] in ("GENERATED", "CURRENT") and prov.call_count == 1 and run.call_count >= 1 and all(c.args[1]["cli"] == self.cli for c in run.call_args_list)
                            and any(r["name"] == "Synthesis Output" for r in entries) and {"+Synthesis Output", "+Base", "+Unmanaged", "-Dormant"} <= set(mods)
                            and {"*Synthesis.esp", "*Base.esp", "Disabled.esp", "*Unmanaged.esp"} <= set(plugs) and "*Disabled.esp" not in plugs and {"Synthesis.esp", "Unmanaged.esp"} <= set(order))
        for state in ("disabled", "plugin_disabled"):
            for status in ("GENERATED", "CURRENT"):
                self.reset_profile(state)
                with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), mock.patch.object(modops, "run_synthesis", side_effect=[self.result(status), self.result("CURRENT")]):
                    modops.apply_synthesis(self.ctx, self.entries, self.config)
                mods, plugs = self.lines("modlist.txt"), self.lines("plugins.txt")
                self.assertTrue((("-" if state == "disabled" else "+") + "Synthesis Output") in mods and "Synthesis.esp" in plugs and "*Synthesis.esp" not in plugs
                                and "+Unmanaged" in mods and "-Dormant" in mods and "Disabled.esp" in plugs and "*Disabled.esp" not in plugs)
        for state in ("disabled", "plugin_disabled", "active"):
            self.reset_profile(state)
            modops.write_profile(self.ctx, self.entries)
            mods, plugs = self.lines("modlist.txt"), self.lines("plugins.txt")
            self.assertTrue((("-" if state == "disabled" else "+") + "Synthesis Output") in mods and (("*" if state == "active" else "") + "Synthesis.esp") in plugs
                            and (state == "active" or "*Synthesis.esp" not in plugs) and "Synthesis.esp" in self.lines("loadorder.txt"))
        self.reset_profile("fresh")
        src = self.mo2 / "mods/Base/Base.esp"
        orig, calls = src.read_bytes(), []
        def run_chk(ctx, cfg):
            calls.append(src.read_bytes())
            if calls[-1] != orig:
                raise ValueError("changed input; old output is stale")
            return self.result("GENERATED" if len(calls) == 1 else "CURRENT")
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), mock.patch.object(modops, "run_synthesis", side_effect=run_chk) as runner:
            entries, res = modops.apply_synthesis(self.ctx, self.entries, self.config)
            self.assertIn(res["status"], ("GENERATED", "CURRENT"))
            modops.write_profile(self.ctx, entries)
            self.assertTrue("+Synthesis Output" in self.lines("modlist.txt") and "*Synthesis.esp" in self.lines("plugins.txt"))
            src.write_bytes(orig + b"changed input")
            before = self.profile()
            with self.assertRaises(ValueError):
                modops.apply_synthesis(self.ctx, entries, self.config)
            self.assertEqual(before, self.profile())
        self.assertTrue(runner.call_count >= 2 and calls[0] == orig and calls[-1] == orig + b"changed input")
        src.write_bytes(orig)
        self.reset_profile("disabled")
        before, out_before = self.profile(), self.output.read_bytes()
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), mock.patch.object(modops, "run_synthesis", side_effect=ValueError("runner failed")) as r_f, self.assertRaises(ValueError):
            modops.apply_synthesis(self.ctx, self.entries, self.config)
        self.assertEqual((1, before, out_before), (r_f.call_count, self.profile(), self.output.read_bytes()))
        self.reset_profile("fresh")
        before2 = self.profile()
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), mock.patch.object(modops, "run_synthesis", side_effect=[self.result("GENERATED"), ValueError("recheck failed")]) as r_f2, self.assertRaises(ValueError):
            modops.apply_synthesis(self.ctx, self.entries, self.config)
        self.assertEqual((2, before2, out_before), (r_f2.call_count, self.profile(), self.output.read_bytes()))

    def test_go_stage_ordering_and_two_run_preservation(self):
        self.args.soak_minutes, self.args.qa_save, events = 1, None, []
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": [], "synthesis": self.config})
        stage = lambda n, v: (lambda *a, **k: events.append(n) or v)
        with self._go_patches(
            mock.patch.object(modops, "localize", side_effect=stage("localize", None)), mock.patch.object(modops, "go_cht_fill", side_effect=stage("cht", {})),
            mock.patch.object(modops, "apply_synthesis", side_effect=lambda ctx, ent, cfg: (self.assertEqual(self.config, cfg) or events.append("synthesis") or (ent, {"status": "CURRENT"}))),
            mock.patch.object(modops, "ensure_synthesis_bundle", side_effect=AssertionError("provision")), mock.patch.object(modops, "run_synthesis", side_effect=AssertionError("runner")),
            mock.patch.object(modops, "run_xedit_checks", side_effect=stage("xedit", {"status": "NO_TARGETS", "targets": [], "disabled": []})),
            mock.patch.object(modops, "repair_active_masters", return_value=[]), mock.patch.object(stability, "capacity", return_value={"over_capacity": False}),
        ):
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual(["localize", "cht", "synthesis", "xedit"], events)
        self.reset_profile("active")
        before, real_cap, calls, ev2 = self.output.read_bytes(), stability.capacity, [], []
        def chk_cap(ctx, **kw):
            r = real_cap(ctx, **kw)
            if kw.get("fix"):
                calls.append(r["flagged"])
                ev2.append("capacity")
            return r
        def chk_run(ctx, cfg):
            ev2.append("runner")
            self.assertEqual(modops.load_json(self.output.parent / synthesis.RECEIPT)["files"], synthesis._tree(self.output.parent, exclude=(synthesis.RECEIPT,)))
            return self.result("CURRENT")
        with self._go_patches(mock.patch.object(modops, "localize"), mock.patch.object(modops, "go_cht_fill", return_value={}),
                              mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), mock.patch.object(modops, "run_synthesis", side_effect=chk_run),
                              mock.patch.object(modops, "run_xedit_checks", return_value={"status": "NO_TARGETS", "targets": [], "disabled": []}), mock.patch.object(stability, "capacity", side_effect=chk_cap)):
            self.assertEqual((0, 0), (modops.run_go(self.args), modops.run_go(self.args)))
        later_cap = ev2.index("capacity", ev2.index("runner") + 1)
        self.assertTrue(len(calls) >= 2 and all("Synthesis.esp" not in fl for fl in calls) and "runner" in ev2[later_cap + 1:]
                        and before == self.output.read_bytes() and modops._retained_synthesis(self.ctx) is not None)

if __name__ == "__main__":
    unittest.main()
