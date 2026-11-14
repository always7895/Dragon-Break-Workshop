"""TEMP-only Synthesis controller tests; provisioning and execution are mocked."""
import contextlib
import struct
import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_compat
import modops_mcm
import modops_stability as stability
import modops_synthesis as synthesis


def plugin_bytes():
    body = b"HEDR" + struct.pack("<HfII", 12, 1.71, 0, 0x800)
    return struct.pack("<4sIIIIHH", b"TES4", len(body), 0, 0, 0, 44, 0) + body


class SynthesisControllerSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.entries = [self.entry("Base", plugins=["Base.esp", "Disabled.esp"],
                                   disabled_plugins=["Disabled.esp"])]
        for mod, plugins in (("Base", ("Base.esp", "Disabled.esp")),
                             ("Unmanaged", ("Unmanaged.esp",)),
                             ("Dormant", ("Dormant.esp",)),
                             ("Synthesis Output", ("Synthesis.esp",))):
            folder = self.mo2 / "mods" / mod
            folder.mkdir()
            for name in plugins:
                (folder / name).write_bytes(plugin_bytes())
        self.output = self.mo2 / "mods" / "Synthesis Output" / "Synthesis.esp"
        self.config = {"enabled": True, "output_mod": "Synthesis Output",
                       "outputs": ["Synthesis.esp"], "max_masters": 200,
                       "patchers": {"Example": {}}}
        self.cli = {"root": str(self.base / "cli"),
                    "manifest": str(self.base / "manifest.json"), "sha256": "a" * 64}
        modops.write_json(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": self.entries,
            "synthesis": self.config,
        })
        modops.write_json(self.output.parent / synthesis.RECEIPT, {
            "schema": "modops.synthesis-receipt.v1",
            "plugins": ["Synthesis.esp"],
            "files": synthesis._tree(self.output.parent, exclude=(synthesis.RECEIPT,)),
        })
        self.reset_profile()
        # An unexpected call must never launch MO2 or fetch a tool.
        for name in ("run_mo2_generator", "download_verified"):
            patch = mock.patch.object(modops, name, side_effect=AssertionError(name))
            patch.start()
            self.addCleanup(patch.stop)

    def reset_profile(self, output="disabled"):
        mod = {"disabled": "-Synthesis Output\n", "plugin_disabled": "+Synthesis Output\n",
               "fresh": "", "active": "+Synthesis Output\n"}[output]
        plugin = {"disabled": "Synthesis.esp\n", "plugin_disabled": "Synthesis.esp\n",
                  "fresh": "", "active": "*Synthesis.esp\n"}[output]
        order = "" if output == "fresh" else "Synthesis.esp\n"
        self.put_profile("modlist.txt", "+Unmanaged\n-Dormant\n+Base\n" + mod)
        self.put_profile("plugins.txt", "*Base.esp\nDisabled.esp\n*Unmanaged.esp\n" + plugin)
        self.put_profile("loadorder.txt", "Base.esp\nDisabled.esp\nUnmanaged.esp\n" + order)

    def put_profile(self, name, text):
        (self.ctx.profile_dir / name).write_text(text, encoding="utf-8")

    def profile(self):
        return {name: (self.ctx.profile_dir / name).read_bytes() for name in
                ("modlist.txt", "plugins.txt", "loadorder.txt")}

    def lines(self, name):
        return (self.ctx.profile_dir / name).read_text(encoding="utf-8-sig").splitlines()

    def result(self, status):
        return {"status": status, "output_mod": "Synthesis Output",
                "plugins": ["Synthesis.esp"], "release": "0.36.6"}

    def test_disabled_or_empty_patchers_do_not_provision_or_activate(self):
        for config in ({"enabled": False, "patchers": {"Example": {}}},
                       {"enabled": True, "patchers": {}}):
            with self.subTest(config=config):
                before = self.profile()
                with mock.patch.object(modops, "ensure_synthesis_bundle") as provision, \
                     mock.patch.object(modops, "run_synthesis") as runner:
                    entries, result = modops.apply_synthesis(self.ctx, self.entries, config)
                provision.assert_not_called()
                runner.assert_not_called()
                self.assertEqual(self.entries, entries)
                self.assertNotIn(result.get("status"), ("GENERATED", "CURRENT"))
                self.assertEqual(before, self.profile())
                self.assertIn("-Synthesis Output", self.lines("modlist.txt"))
                self.assertNotIn("*Synthesis.esp", self.lines("plugins.txt"))

    def test_generated_and_current_activate_without_dropping_profile_state(self):
        for status in ("GENERATED", "CURRENT"):
            with self.subTest(status=status):
                self.reset_profile("fresh")
                with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli) as provision, \
                     mock.patch.object(modops, "run_synthesis", side_effect=[
                         self.result(status), self.result("CURRENT")]) as runner:
                    entries, result = modops.apply_synthesis(self.ctx, self.entries, self.config)
                self.assertIn(result["status"], ("GENERATED", "CURRENT"))
                provision.assert_called_once()
                self.assertGreaterEqual(runner.call_count, 1)
                for call in runner.call_args_list:
                    self.assertEqual(self.cli, call.args[1]["cli"])
                self.assertTrue(any(row["name"] == "Synthesis Output" for row in entries))
                mods = self.lines("modlist.txt")
                plugins = self.lines("plugins.txt")
                order = self.lines("loadorder.txt")
                self.assertIn("+Synthesis Output", mods)
                self.assertIn("+Base", mods)
                self.assertIn("+Unmanaged", mods)
                self.assertIn("-Dormant", mods)
                self.assertIn("*Synthesis.esp", plugins)
                self.assertIn("*Base.esp", plugins)
                self.assertIn("Disabled.esp", plugins)
                self.assertNotIn("*Disabled.esp", plugins)
                self.assertIn("*Unmanaged.esp", plugins)
                self.assertIn("Synthesis.esp", order)
                self.assertIn("Unmanaged.esp", order)

    def test_existing_disabled_output_states_are_preserved(self):
        for state in ("disabled", "plugin_disabled"):
            for status in ("GENERATED", "CURRENT"):
                with self.subTest(state=state, status=status):
                    self.reset_profile(state)
                    with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), \
                         mock.patch.object(modops, "run_synthesis", side_effect=[
                             self.result(status), self.result("CURRENT")]):
                        modops.apply_synthesis(self.ctx, self.entries, self.config)
                    mods = self.lines("modlist.txt")
                    plugins = self.lines("plugins.txt")
                    self.assertIn(("-" if state == "disabled" else "+") + "Synthesis Output", mods)
                    self.assertIn("Synthesis.esp", plugins)
                    self.assertNotIn("*Synthesis.esp", plugins)
                    self.assertIn("+Unmanaged", mods)
                    self.assertIn("-Dormant", mods)
                    self.assertIn("Disabled.esp", plugins)
                    self.assertNotIn("*Disabled.esp", plugins)

    def test_profile_rewrite_retains_receipted_output_and_disabled_state(self):
        for state in ("disabled", "plugin_disabled", "active"):
            with self.subTest(state=state):
                self.reset_profile(state)
                modops.write_profile(self.ctx, self.entries)
                mods = self.lines("modlist.txt")
                plugins = self.lines("plugins.txt")
                self.assertIn(("-" if state == "disabled" else "+") + "Synthesis Output", mods)
                self.assertIn(("*" if state == "active" else "") + "Synthesis.esp", plugins)
                if state != "active":
                    self.assertNotIn("*Synthesis.esp", plugins)
                self.assertIn("Synthesis.esp", self.lines("loadorder.txt"))

    def test_rewrite_and_changed_input_rechecks_runner_instead_of_accepting_stale(self):
        self.reset_profile("fresh")
        source = self.mo2 / "mods" / "Base" / "Base.esp"
        original = source.read_bytes()
        calls = []

        def run(ctx, config):
            calls.append(source.read_bytes())
            if calls[-1] != original:
                raise ValueError("changed input; old output is stale")
            return self.result("GENERATED" if len(calls) == 1 else "CURRENT")

        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), \
             mock.patch.object(modops, "run_synthesis", side_effect=run) as runner:
            entries, result = modops.apply_synthesis(self.ctx, self.entries, self.config)
            self.assertIn(result["status"], ("GENERATED", "CURRENT"))
            modops.write_profile(self.ctx, entries)
            self.assertIn("+Synthesis Output", self.lines("modlist.txt"))
            self.assertIn("*Synthesis.esp", self.lines("plugins.txt"))
            source.write_bytes(original + b"changed input")
            before = self.profile()
            with self.assertRaises(ValueError):
                modops.apply_synthesis(self.ctx, entries, self.config)
            self.assertEqual(before, self.profile())
        self.assertGreaterEqual(runner.call_count, 2)
        self.assertEqual(original, calls[0])
        self.assertEqual(original + b"changed input", calls[-1])

    def test_runner_failure_restores_profile_and_existing_output(self):
        before = self.profile()
        output_before = self.output.read_bytes()
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), \
             mock.patch.object(modops, "run_synthesis", side_effect=ValueError("runner failed")) as runner:
            with self.assertRaises(ValueError):
                modops.apply_synthesis(self.ctx, self.entries, self.config)
        runner.assert_called_once()
        self.assertEqual(before, self.profile())
        self.assertEqual(output_before, self.output.read_bytes())

    def test_failed_post_activation_recheck_rolls_back_profile(self):
        self.reset_profile("fresh")
        before = self.profile()
        output_before = self.output.read_bytes()
        with mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli), \
             mock.patch.object(modops, "run_synthesis", side_effect=[
                 self.result("GENERATED"), ValueError("recheck failed")]) as runner:
            with self.assertRaises(ValueError):
                modops.apply_synthesis(self.ctx, self.entries, self.config)
        self.assertEqual(2, runner.call_count)
        self.assertEqual(before, self.profile())
        self.assertEqual(output_before, self.output.read_bytes())

    def test_go_runs_synthesis_after_localization_and_cht_before_xedit(self):
        self.args.soak_minutes = 1
        self.args.qa_save = None
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1",
                                                "entries": [], "synthesis": self.config})
        events = []

        def stage(name, value):
            def call(*args, **kwargs):
                events.append(name)
                return value
            return call

        def apply(ctx, entries, config):
            events.append("synthesis")
            self.assertEqual(self.config, config)
            return entries, {"status": "CURRENT"}

        patches = [
            mock.patch.object(modops, "build_identity", return_value="fixture"),
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(modops, "go_loot", return_value={"status": "SKIPPED"}),
            mock.patch.object(modops, "run_conflicts", side_effect=lambda ctx, entries, **kw: (entries, {})),
            mock.patch.object(modops, "generate", return_value=False),
            mock.patch.object(modops, "localize", side_effect=stage("localize", None)),
            mock.patch.object(modops, "go_cht_fill", side_effect=stage("cht", {})),
            mock.patch.object(modops, "apply_synthesis", side_effect=apply),
            mock.patch.object(modops, "ensure_synthesis_bundle", side_effect=AssertionError("provision")),
            mock.patch.object(modops, "run_synthesis", side_effect=AssertionError("runner")),
            mock.patch.object(modops, "run_xedit_checks", side_effect=stage(
                "xedit", {"status": "NO_TARGETS", "targets": [], "disabled": []})),
            mock.patch.object(modops, "repair_active_masters", return_value=[]),
            mock.patch.object(modops, "run_one_game_stage", return_value=0),
            mock.patch.object(modops, "prune"),
            mock.patch.object(modops_mcm, "apply", return_value={"blockers": []}),
            mock.patch.object(modops_compat, "compat", return_value={}),
            mock.patch.object(modops_compat, "summary", return_value="compat"),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(stability, "capacity", return_value={"over_capacity": False}),
            mock.patch.object(stability, "tune", return_value={}),
            mock.patch.object(stability, "skse_scan", return_value={}),
            mock.patch.object(stability, "grass_precache", return_value={"status": "SKIPPED"}),
            mock.patch.object(stability, "baseline_status",
                              return_value={"ready": True, "blockers": [], "unverified": []}),
            mock.patch.object(stability, "soak", return_value={"status": "PASS"}),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            self.assertEqual(0, modops.run_go(self.args))
        self.assertEqual(["localize", "cht", "synthesis", "xedit"], events)

    def test_two_go_runs_preserve_synthesis_through_real_capacity(self):
        self.args.soak_minutes = 1
        self.args.qa_save = None
        self.reset_profile("active")
        before = self.output.read_bytes()
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1",
                                                "entries": [], "synthesis": self.config})
        real_capacity = stability.capacity
        calls, events = [], []

        def checked_capacity(ctx, **kwargs):
            result = real_capacity(ctx, **kwargs)
            if kwargs.get("fix"):
                calls.append(result["flagged"])
                events.append("capacity")
            return result

        def checked_runner(ctx, config):
            events.append("runner")
            receipt = modops.load_json(self.output.parent / synthesis.RECEIPT)
            self.assertEqual(receipt["files"], synthesis._tree(
                self.output.parent, exclude=(synthesis.RECEIPT,)))
            return self.result("CURRENT")

        patches = [
            mock.patch.object(modops, "build_identity", return_value="fixture"),
            mock.patch.object(modops.Context, "validate_live"),
            mock.patch.object(modops, "require_owned_profile"),
            mock.patch.object(modops, "require_job_breakaway"),
            mock.patch.object(modops, "repair_mod_acls"),
            mock.patch.object(modops, "ensure_7zip", return_value=self.base / "7za.exe"),
            mock.patch.object(modops, "ensure_skse"),
            mock.patch.object(modops, "ensure_engine_part2"),
            mock.patch.object(modops, "check_skse_sources", return_value=[]),
            mock.patch.object(modops, "acquire", return_value={}),
            mock.patch.object(modops, "go_loot", return_value={"status": "SKIPPED"}),
            mock.patch.object(modops, "run_conflicts", side_effect=lambda ctx, entries, **kw: (entries, {})),
            mock.patch.object(modops, "generate", return_value=False),
            mock.patch.object(modops, "localize"),
            mock.patch.object(modops, "go_cht_fill", return_value={}),
            mock.patch.object(modops, "ensure_synthesis_bundle", return_value=self.cli),
            mock.patch.object(modops, "run_synthesis", side_effect=checked_runner),
            mock.patch.object(modops, "run_xedit_checks", return_value={
                "status": "NO_TARGETS", "targets": [], "disabled": []}),
            mock.patch.object(modops, "run_one_game_stage", return_value=0),
            mock.patch.object(modops, "prune"),
            mock.patch.object(modops_mcm, "apply", return_value={"blockers": []}),
            mock.patch.object(modops_compat, "compat", return_value={}),
            mock.patch.object(modops_compat, "summary", return_value="compat"),
            mock.patch.object(stability, "hardware_report", return_value={}),
            mock.patch.object(stability, "disk_preflight", return_value={"warnings": []}),
            mock.patch.object(stability, "capacity", side_effect=checked_capacity),
            mock.patch.object(stability, "tune", return_value={}),
            mock.patch.object(stability, "skse_scan", return_value={}),
            mock.patch.object(stability, "grass_precache", return_value={"status": "SKIPPED"}),
            mock.patch.object(stability, "baseline_status",
                              return_value={"ready": True, "blockers": [], "unverified": []}),
            mock.patch.object(stability, "soak", return_value={"status": "PASS"}),
        ]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            self.assertEqual(0, modops.run_go(self.args))
            self.assertEqual(0, modops.run_go(self.args))
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(all("Synthesis.esp" not in flagged for flagged in calls))
        first_runner = events.index("runner")
        later_capacity = events.index("capacity", first_runner + 1)
        self.assertIn("runner", events[later_capacity + 1:])
        self.assertEqual(before, self.output.read_bytes())
        self.assertIsNotNone(modops._retained_synthesis(self.ctx))


if __name__ == "__main__":
    unittest.main()
