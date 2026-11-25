"""S1/S2: LOD leaves the go and verify gate; the QA gate rests on native facts and one camera shot."""
import contextlib
import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops  # noqa: E402
import test_action_qa as _aq  # noqa: E402
import test_t35_no_manual as _t35  # noqa: E402
import test_t37_regress as _t37  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_uiqa as ui  # noqa: E402
import modops_worldqa as wq  # noqa: E402

SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0,
                       "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}
BASES = ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output")
FP = "f" * 64


def lod_entries():
    rows = [{"name": "Lux", "kind": "local", "plugins": ["Lux.esp"]}]
    for base in BASES:
        rows.append({"name": base, "kind": "generated", "generated_output": True,
                     "enabled": True, "plugins": []})
    return rows


def no_terrain_xedit(ctx):
    exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"SSEEdit TfrmLODGen cbObjectsLOD")
    return exe


class LodChainTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        self.add_mod("Lux", plugin="Lux.esp")
        self.add_mod("DynDOLOD 3 Standalone", files=["DynDOLOD.exe", "TexGen.exe"])
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text("*Lux.esp\n", encoding="utf-8")
        (self.profile / ".modops-minimal-profile.json").write_text("{}", encoding="utf-8")
        modops.write_json(self.ctx.catalogue, {"entries": [], "lod_generation": SPEC})
        self.clock = _t35.FakeClock()

    def add_mod(self, name, plugin=None, files=()):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        if plugin:
            (folder / plugin).write_bytes(b"P" * 10)
        for rel in files:
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        return folder

    def add_output(self, base, fingerprint=FP, *, receipt=True):
        folder = self.add_mod(base, files=["x.bin"])
        if receipt:
            (folder / ".modops-autogen.json").write_text(json.dumps({
                "schema": "modops.lod-auto.v1", "input_fingerprint": fingerprint,
                "tool": base.split()[0].lower()}), encoding="utf-8")
        return folder

    def hooks(self, *, fail_exe=None):
        logs = {}
        hooks = _t35.make_hooks(self.clock, logs=logs)
        started = []

        def launch(exe, args):
            name = Path(exe).name
            started.append(name)
            if name != fail_exe:
                out = Path(args[1][3:].rstrip("\\"))
                out.mkdir(parents=True, exist_ok=True)
                (out / "out.bin").write_bytes(name.encode())
                key = Path(exe).stem.lower()
                logs[str(Path(exe).parent / ag.DEFAULT_TOOLS[key]["log"])] = "Done\nTexGen completed successfully\nDynDOLOD completed successfully\n"
            return _t35.FakeProc(clock=self.clock)

        hooks.launch = launch
        hooks.started = started
        return hooks

    def ensure_xedit(self, ctx):
        exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"xedit")
        return exe

    def run_lod(self, hooks, ensure_xedit=None):
        with mock.patch.object(ag, "default_hooks", return_value=hooks), \
                mock.patch("modops_xedit.ensure_xedit", ensure_xedit or self.ensure_xedit), \
                mock.patch("modops_stability.hardware_report", return_value={"free_ram_gb": 64}):
            return modops.run_lod_chain(self.ctx, [])

    def outputs_on_disk(self):
        return sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.name in BASES)

    def modlist(self):
        return (self.profile / "modlist.txt").read_text(encoding="utf-8")

    def plugins(self):
        return (self.profile / "plugins.txt").read_text(encoding="utf-8")

    # go and verify never run LOD -------------------------------------------------------
    def test_go_generate_never_invokes_the_lod_tools(self):
        with mock.patch.object(ag, "autogen_lod", side_effect=AssertionError("LOD in go")):
            modops.run_autogen(self.ctx, [], [])

    def test_post_verify_lod_never_raises_or_changes_the_outcome(self):
        with mock.patch.object(modops, "run_lod_chain", side_effect=RuntimeError("boom")):
            out = modops._post_verify_lod(self.ctx, [])
        self.assertEqual("SKIPPED", out["status"])
        with mock.patch.object(modops, "run_lod_chain", side_effect=modops.DesktopLeaseError("lost")):
            self.assertEqual("SKIPPED", modops._post_verify_lod(self.ctx, [])["status"])

    def test_post_verify_lod_is_due_only_for_a_closed_passed_verify_with_the_setting_on(self):
        def ctx(mode="VERIFY", closed=True, settings=None):
            return types.SimpleNamespace(_go_report={"mode": mode, "game_closed": closed},
                                         local_settings=settings or {})
        self.assertTrue(modops._lod_after_verify_due(ctx(), 0))
        self.assertTrue(modops._lod_after_verify_due(ctx(settings={"lod_after_verify": True}), 0))
        self.assertFalse(modops._lod_after_verify_due(ctx(settings={"lod_after_verify": False}), 0))
        self.assertFalse(modops._lod_after_verify_due(ctx(), 1))
        self.assertFalse(modops._lod_after_verify_due(ctx(closed=None), 0))
        self.assertFalse(modops._lod_after_verify_due(ctx(closed=False), 0))
        for mode in ("PLAY", "BOOT_ONLY"):
            self.assertFalse(modops._lod_after_verify_due(ctx(mode=mode), 0))

    def test_final_verify_result_is_printed_and_persisted_before_lod(self):
        report = {"result": "VERIFY_PASS", "mode": "VERIFY", "game_closed": True}
        budget = types.SimpleNamespace(backup=None, record=lambda: {"launch_attempts": 1})
        ctx = types.SimpleNamespace(_go_report=report, _go_launch_budget=budget,
                                    _go_report_writable=True, profile_dir=self.profile)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            modops._announce_final_verify(ctx)
        self.assertIn("VERIFY_PASS", out.getvalue())
        saved = json.loads((self.profile / "modops-verify.json").read_text(encoding="utf-8"))
        self.assertEqual("VERIFY_PASS", saved["result"])
        self.assertEqual(1, saved["launch_attempts"])

    # lod command and its guard ---------------------------------------------------------
    def test_lod_subcommand_runs_the_guarded_command_and_maps_the_exit_code(self):
        fake = types.SimpleNamespace(profile_dir=self.profile, profile="X")
        for status, code in (("CURRENT", 0), ("DISABLED", 0), ("PARTIAL_DISABLED", 1),
                             ("FAILED", 1), ("WAITING_FOR_NEXUS_CLICK", 1)):
            with self.subTest(status=status):
                with mock.patch.object(modops, "Context", return_value=fake), \
                        mock.patch.object(modops, "require_owned_profile"), \
                        mock.patch.object(modops, "run_lod_command",
                                          return_value={"status": status}) as command, \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(code, modops.main(["lod", "--profile", "X"]))
                command.assert_called_once_with(fake)

    def test_lod_command_refuses_while_skyrim_or_mo2_runs(self):
        with mock.patch.object(modops, "run_lod_chain") as chain, \
                mock.patch.object(modops, "read_catalogue", return_value=[]):
            with mock.patch.object(modops, "skyrim_running", return_value=True), \
                    mock.patch("modops_worldqa.mo2_running", return_value=False):
                with self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            with mock.patch.object(modops, "skyrim_running", return_value=False), \
                    mock.patch("modops_worldqa.mo2_running", return_value=True):
                with self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            chain.assert_not_called()

    def test_lod_command_refuses_while_another_go_holds_the_profile_lock(self):
        with mock.patch.object(modops, "run_lod_chain") as chain, \
                mock.patch.object(modops, "read_catalogue", return_value=[]), \
                mock.patch.object(modops, "skyrim_running", return_value=False), \
                mock.patch("modops_worldqa.mo2_running", return_value=False):
            with modops._translate_profile_lock(self.ctx) as held:
                self.assertTrue(held)
                with self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            chain.assert_not_called()

    def test_lod_command_runs_the_chain_when_idle(self):
        with mock.patch.object(modops, "run_lod_chain", return_value={"status": "CURRENT"}) as chain, \
                mock.patch.object(modops, "read_catalogue", return_value=["entries"]), \
                mock.patch.object(modops, "skyrim_running", return_value=False), \
                mock.patch("modops_worldqa.mo2_running", return_value=False):
            self.assertEqual({"status": "CURRENT"}, modops.run_lod_command(self.ctx))
        chain.assert_called_once_with(self.ctx, ["entries"])

    # a chain is complete only with all three outputs, and is never enabled in its own run ---
    def test_complete_chain_is_installed_but_only_recorded_as_pending(self):
        hooks = self.hooks()
        result = self.run_lod(hooks)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual(["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual(sorted(BASES), self.outputs_on_disk())
        self.assertNotIn("enabled", result)
        self.assertEqual("+Lux\n", self.modlist())
        self.assertEqual("*Lux.esp\n", self.plugins())
        self.assertEqual(sorted(BASES), sorted(result["pending"]))
        pending = json.loads((self.profile / ag.PENDING_LOD_FILE).read_text(encoding="utf-8"))
        self.assertEqual(sorted(BASES), sorted(row["mod"] for row in pending["rows"]))
        self.assertTrue(all(row["kind"] == "lod" and row["fingerprint"] for row in pending["rows"]))
        saved = json.loads((self.profile / "modops-lod-run.json").read_text(encoding="utf-8"))
        self.assertEqual("CURRENT", saved["status"])
        self.assertTrue(ag.lod_chain_state(self.ctx)["complete"])

    def test_failure_of_the_last_tool_rolls_back_the_whole_chain(self):
        hooks = self.hooks(fail_exe="DynDOLOD.exe")
        before = self.modlist()
        result = self.run_lod(hooks)
        self.assertEqual("FAILED", result["status"], result)
        self.assertEqual(["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual([], self.outputs_on_disk())  # neither TexGen nor xLODGen output stays
        self.assertEqual(sorted(BASES[:2]), sorted(result["rolled_back"]))
        self.assertNotIn("enabled", result)
        self.assertEqual(before, self.modlist())
        self.assertNotIn("dyndolod", self.plugins().casefold())
        state = json.loads((self.profile / "modops-lod-auto.json").read_text())
        self.assertEqual("FAILED", state["status"])
        self.assertFalse((self.profile / ag.PENDING_LOD_FILE).exists())

    def test_failure_of_the_first_tool_installs_nothing(self):
        result = self.run_lod(self.hooks(fail_exe="TexGen.exe"))
        self.assertEqual("FAILED", result["status"])
        self.assertEqual([], self.outputs_on_disk())

    def test_failed_rerun_keeps_the_previous_complete_chain(self):
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        old = {b: (self.mo2 / "mods" / b / "out.bin").read_bytes() for b in BASES}
        self.add_mod("Newmod", plugin="New.esp")
        (self.profile / "modlist.txt").write_text("+Newmod\n+Lux\n", encoding="utf-8")
        result = self.run_lod(self.hooks(fail_exe="DynDOLOD.exe"))
        self.assertEqual("FAILED", result["status"])
        self.assertEqual(sorted(BASES), self.outputs_on_disk())
        for base in BASES:
            self.assertEqual(old[base], (self.mo2 / "mods" / base / "out.bin").read_bytes())

    def test_prebuilt_xlodgen_without_a_folder_is_an_incomplete_chain(self):
        # Cold install: the pinned xEdit has no Terrain LOD and no prebuilt output folder exists.
        hooks = self.hooks()
        result = self.run_lod(hooks, ensure_xedit=no_terrain_xedit)
        self.assertEqual(["TexGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual("FAILED", result["status"], result)
        self.assertIn("LOD_CHAIN_INCOMPLETE", result["error"])
        self.assertEqual(sorted(("TexGen Output", "DynDOLOD Output")), sorted(result["rolled_back"]))
        self.assertEqual([], self.outputs_on_disk())  # the outputs installed in this run are gone
        self.assertEqual(1, modops.lod_exit_code(result))
        self.assertEqual("+Lux\n", self.modlist())
        state = json.loads((self.profile / "modops-lod-auto.json").read_text())
        self.assertNotEqual("CURRENT", state["status"])
        # a later write_profile enables no LOD row
        modops.write_profile(self.ctx, lod_entries())
        for base in BASES:
            self.assertNotIn(base, self.modlist())

    def test_prebuilt_xlodgen_folder_with_or_without_receipt_completes_the_chain(self):
        for receipt in (False, True):
            with self.subTest(receipt=receipt):
                folder = self.add_output("xLODGen Terrain Output - E113", fingerprint="old",
                                         receipt=receipt)
                result = self.run_lod(self.hooks(), ensure_xedit=no_terrain_xedit)
                self.assertEqual("CURRENT", result["status"], result)
                self.assertEqual("PRESERVED_PREBUILT", result["tools"]["xlodgen"]["status"])
                self.assertTrue(ag.lod_chain_state(self.ctx)["complete"])
                self.assertEqual(0, modops.lod_exit_code(result))
                for base in ("TexGen Output", "DynDOLOD Output"):
                    import shutil
                    shutil.rmtree(self.mo2 / "mods" / base)
                shutil.rmtree(folder)
                (self.profile / "modops-lod-auto.json").unlink(missing_ok=True)

    def test_current_state_over_a_mixed_chain_is_not_trusted(self):
        # A killed run left a new TexGen output beside an older DynDOLOD output.
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        receipt = self.mo2 / "mods" / "DynDOLOD Output" / ".modops-autogen.json"
        data = json.loads(receipt.read_text(encoding="utf-8"))
        data["input_fingerprint"] = "older"
        receipt.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(ag.lod_chain_state(self.ctx)["mixed"])
        hooks = self.hooks()
        result = self.run_lod(hooks)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual(["DynDOLOD.exe"], hooks.started)  # only the stale link is regenerated
        self.assertTrue(ag.lod_chain_state(self.ctx)["complete"])

    def test_partial_chain_reported_current_is_partial_disabled_and_quarantined(self):
        self.add_output("TexGen Output")
        self.add_output("DynDOLOD Output")
        (self.profile / "modlist.txt").write_text(
            "+TexGen Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        with mock.patch.object(ag, "autogen_lod", return_value={"status": "CURRENT"}), \
                mock.patch("modops_plugincheck.gate"), \
                mock.patch.object(modops, "repair_active_masters"):
            result = modops.run_lod_chain(self.ctx, [])
        self.assertEqual("PARTIAL_DISABLED", result["status"])
        self.assertEqual(1, modops.lod_exit_code(result))
        self.assertEqual("-TexGen Output\n-DynDOLOD Output\n+Lux\n", self.modlist())

    def test_leftover_partial_chain_is_disabled_with_its_plugins(self):
        self.add_mod("TexGen Output", files=["textures/a.dds"])
        self.add_mod("DynDOLOD Output", plugin="DynDOLOD.esm")
        (self.profile / "modlist.txt").write_text(
            "+TexGen Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text("*Lux.esp\n*DynDOLOD.esm\n", encoding="utf-8")
        disabled = ag.disable_partial_lod_chain(self.ctx)
        self.assertEqual(["TexGen Output", "DynDOLOD Output"], disabled)
        self.assertEqual("-TexGen Output\n-DynDOLOD Output\n+Lux\n", self.modlist())
        self.assertEqual("*Lux.esp\n", self.plugins())
        quarantine = json.loads((self.profile / "modops-quarantine.json").read_text())
        self.assertEqual({"TexGen Output", "DynDOLOD Output"}, set(quarantine))

    def test_write_profile_after_a_partial_disable_keeps_the_rows_off(self):
        self.add_output("TexGen Output")
        self.add_mod("DynDOLOD Output", plugin="DynDOLOD.esm", files=["x.bin"])
        (self.mo2 / "mods" / "DynDOLOD Output" / ".modops-autogen.json").write_text(json.dumps({
            "schema": "modops.lod-auto.v1", "input_fingerprint": FP, "tool": "dyndolod"}),
            encoding="utf-8")
        (self.profile / "modlist.txt").write_text(
            "+TexGen Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        entries = lod_entries()
        entries[3]["plugins"] = ["DynDOLOD.esm"]
        self.assertEqual(["TexGen Output", "DynDOLOD Output"], ag.disable_partial_lod_chain(self.ctx))
        modops.write_profile(self.ctx, entries)
        modlist = self.modlist()
        self.assertIn("-TexGen Output", modlist)
        self.assertIn("-DynDOLOD Output", modlist)
        self.assertNotIn("+TexGen Output", modlist)
        self.assertNotIn("+DynDOLOD Output", modlist)
        self.assertNotIn("DynDOLOD.esm", self.plugins())
        # the next go does the same: the rows stay off
        modops.write_profile(self.ctx, entries)
        self.assertNotIn("+DynDOLOD Output", self.modlist())

    def test_complete_or_absent_chain_is_left_alone(self):
        self.assertEqual([], ag.disable_partial_lod_chain(self.ctx))
        for base in BASES:
            self.add_output(base)
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+Lux\n", encoding="utf-8")
        self.assertEqual([], ag.disable_partial_lod_chain(self.ctx))
        self.assertIn("+TexGen Output", self.modlist())

    def test_chain_with_different_fingerprints_is_mixed_and_disabled(self):
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", fingerprint="a" * 64)
        self.add_output("DynDOLOD Output", fingerprint="b" * 64)
        state = ag.lod_chain_state(self.ctx)
        self.assertTrue(state["mixed"])
        self.assertFalse(state["complete"])
        (self.profile / "modlist.txt").write_text(
            "+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        self.assertEqual(sorted(BASES), sorted(ag.disable_partial_lod_chain(self.ctx)))
        self.assertEqual("-TexGen Output\n-xLODGen Terrain Output\n-DynDOLOD Output\n+Lux\n",
                         self.modlist())

    # a new chain is enabled by the next go and rolled back when that verify fails -----------
    def test_pending_chain_is_enabled_by_the_next_go_and_rolled_back_on_a_crash(self):
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        entries = lod_entries()
        # a new process: nothing in memory, only the profile file
        self.ctx._autogen_fresh = []
        rows = ag.load_pending_lod(self.ctx)
        self.assertEqual(sorted(BASES), sorted(r["mod"] for r in rows))
        self.assertEqual(sorted(BASES), sorted(r["mod"] for r in self.ctx._autogen_fresh))
        modops.write_profile(self.ctx, entries)
        for base in BASES:
            self.assertIn("+" + base, self.modlist())
        report = {"save_check": {}}
        rolled = modops.rollback_fresh_autogen(self.ctx, report, {"status": "CRASH", "reason": "CTD"})
        self.assertEqual(sorted(BASES), sorted(r["mod"] for r in rolled))
        for base in BASES:
            self.assertIn("-" + base, self.modlist())
        state = json.loads((self.profile / "modops-lod-auto.json").read_text())
        self.assertEqual("ROLLED_BACK", state["status"])
        self.assertFalse((self.profile / ag.PENDING_LOD_FILE).exists())
        modops.write_profile(self.ctx, entries)  # the quarantine holds across later profile writes
        for base in BASES:
            self.assertNotIn("+" + base, self.modlist())
        # the same inputs are not generated again in a loop
        hooks = self.hooks()
        again = self.run_lod(hooks)
        self.assertEqual("REJECTED", again["status"])
        self.assertEqual([], hooks.started)

    def test_pending_chain_that_lost_a_link_is_disabled_instead_of_enabled(self):
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        import shutil
        shutil.rmtree(self.mo2 / "mods" / "DynDOLOD Output")
        self.ctx._autogen_fresh = []
        self.assertEqual([], ag.load_pending_lod(self.ctx))
        self.assertFalse((self.profile / ag.PENDING_LOD_FILE).exists())
        modops.write_profile(self.ctx, lod_entries())
        for base in BASES:
            self.assertNotIn("+" + base, self.modlist())

    def test_verified_pending_chain_is_not_marked_pending_again_by_the_post_verify_run(self):
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        self.ctx._autogen_fresh = []
        self.assertEqual(3, len(ag.load_pending_lod(self.ctx)))
        ag.clear_pending_lod(self.ctx)  # VERIFY passed
        self.assertEqual([], [r for r in self.ctx._autogen_fresh if r.get("kind") == "lod"])
        hooks = self.hooks()
        result = self.run_lod(hooks)  # post-verify: unchanged inputs, early CURRENT
        self.assertEqual("CURRENT", result["status"])
        self.assertEqual([], hooks.started)
        self.assertNotIn("pending", result)
        self.assertFalse((self.profile / ag.PENDING_LOD_FILE).exists())

    def test_early_current_return_without_tools_writes_no_pending_file(self):
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        (self.profile / ag.PENDING_LOD_FILE).unlink()
        self.ctx._autogen_fresh = [{"mod": b, "kind": "lod", "state_path": "", "fingerprint": "x"}
                                   for b in BASES]
        self.run_lod(self.hooks())
        self.assertFalse((self.profile / ag.PENDING_LOD_FILE).exists())

    def test_killed_run_state_disables_a_mixed_chain_at_go_start(self):
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", fingerprint="a" * 64)
        self.add_output("DynDOLOD Output", fingerprint="b" * 64)
        (self.profile / "modlist.txt").write_text(
            "+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        # receipts disagree but no run was killed: nothing is touched
        self.assertEqual([], ag.recover_killed_lod(self.ctx))
        self.assertIn("+DynDOLOD Output", self.modlist())
        (self.profile / "modops-lod-auto.json").write_text(
            json.dumps({"status": "RUNNING", "input_fingerprint": "a" * 64}), encoding="utf-8")
        self.assertEqual(sorted(BASES), sorted(ag.recover_killed_lod(self.ctx)))
        self.assertNotIn("+DynDOLOD Output", self.modlist())
        state = json.loads((self.profile / "modops-lod-auto.json").read_text())
        self.assertEqual("INTERRUPTED", state["status"])
        self.assertEqual([], ag.recover_killed_lod(self.ctx))

    def test_generation_marks_the_state_running_until_it_finishes(self):
        seen = []
        hooks = self.hooks()
        inner = hooks.launch

        def launch(exe, args):
            seen.append(json.loads((self.profile / "modops-lod-auto.json").read_text())["status"])
            return inner(exe, args)

        hooks.launch = launch
        self.assertEqual("CURRENT", self.run_lod(hooks)["status"])
        self.assertEqual({"RUNNING"}, set(seen))

    def test_legacy_outputs_without_receipts_are_compatible_not_mixed(self):
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", receipt=False)
        self.add_output("DynDOLOD Output", receipt=False)
        state = ag.lod_chain_state(self.ctx)
        self.assertFalse(state["mixed"])
        self.assertTrue(state["complete"])
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+Lux\n", encoding="utf-8")
        self.assertEqual([], ag.disable_partial_lod_chain(self.ctx))
        self.assertFalse((self.profile / "modops-quarantine.json").exists())

    def test_lod_profile_rewrites_run_the_plugin_gate_and_master_repair(self):
        self.add_output("TexGen Output")
        with mock.patch.object(ag, "autogen_lod", return_value={"status": "FAILED"}), \
                mock.patch("modops_plugincheck.gate") as gate, \
                mock.patch.object(modops, "repair_active_masters") as repair:
            result = modops.run_lod_chain(self.ctx, [])
        self.assertEqual(["TexGen Output"], result["partial_chain_disabled"])
        gate.assert_called_once()
        self.assertTrue(gate.call_args.kwargs.get("fix"))
        repair.assert_called_once_with(self.ctx)

    # load order valid without any LOD output ------------------------------------------
    def test_profile_has_no_lod_rows_or_dangling_plugins_without_output(self):
        entries = [
            {"name": "Lux", "kind": "local", "plugins": ["Lux.esp"]},
            {"name": "DynDOLOD Output - E115", "kind": "generated", "generated_output": True,
             "enabled": True, "plugins": ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"]},
            {"name": "TexGen Output - E114", "kind": "generated", "generated_output": True,
             "enabled": True, "plugins": []},
        ]
        modops.write_profile(self.ctx, entries)
        self.assertNotIn("DynDOLOD", self.modlist())
        self.assertNotIn("TexGen", self.modlist())
        for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
            self.assertNotIn(name, self.plugins())
        self.assertIn("*Lux.esp", self.plugins())


class BodyslideEvidenceTests(FakeMO2, unittest.TestCase):
    def test_failure_evidence_is_removed_after_a_successful_merge(self):
        import modops_build_pipeline as bp
        evidence = self.mo2 / "modops" / "bodyslide-merge-failed.json"
        bp._write_body_failure_evidence(self.ctx, {"output_mod": "BS", "preset": "P"}, "X", "d")
        self.assertTrue(evidence.is_file())
        bp._clear_body_failure_evidence(self.ctx)
        self.assertFalse(evidence.exists())
        bp._clear_body_failure_evidence(self.ctx)  # idempotent


class CameraGateTests(unittest.TestCase):
    def verdicts(self, **overrides):
        rows = {name: {"status": "PASS"} for name in wq.CAMERA_JUDGED_GROUPS}
        rows.update(overrides)
        return rows

    def test_report_only_failures_warn_and_never_block(self):
        rows = self.verdicts(draw_sword={"status": "FAIL", "reason": "VISION_WRONG_CHOICE"},
                             block={"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE"})
        blockers, warnings = ui.camera_gate(rows)
        self.assertEqual([], blockers)
        self.assertEqual({"draw_sword", "block"}, {w["group"] for w in warnings})

    def test_only_third_person_blocks(self):
        for status in ("FAIL", "UNVERIFIED"):
            blockers, warnings = ui.camera_gate(self.verdicts(third_person={"status": status}))
            self.assertEqual(["third_person"], blockers)
            self.assertEqual([], warnings)
        self.assertEqual(["third_person"], ui.camera_gate({})[0])
        self.assertEqual(["third_person"], ui.camera_gate(None)[0])

    def test_gating_question_is_presence_not_head_to_feet(self):
        asked = []

        def judge(path, prompt, choices, expected, **kw):
            asked.append((prompt, expected))
            return {"status": "PASS", "backend": "x", "answer": {"choice": expected, "confidence": .95}}

        gating = ui.camera_verdict({"path": "a.png"}, judge=judge, gating=True)
        self.assertEqual("PASS", gating["status"])
        self.assertEqual(1, len(asked))
        self.assertIn("rendered, opaque and present", asked[0][0])
        self.assertNotIn("head to", asked[0][0])
        asked.clear()
        strict = ui.camera_verdict({"path": "a.png"}, judge=judge)
        self.assertEqual(2, len(asked))
        self.assertEqual("PASS", strict["status"])

    def test_group_verdict_passes_the_gating_flag(self):
        seen = []

        def judge(path, prompt, choices, expected, **kw):
            seen.append(expected)
            return {"status": "PASS", "answer": {"choice": expected, "confidence": .95}}

        ui.camera_group_verdict({"screenshot": {"path": "a.png"}}, judge=judge, gating=True)
        self.assertEqual(["present"], seen)


class LateFrameRefusalBridge(_t37.ZoomBridge):
    """camera_frame is refused from the second group on: third_person keeps its framing."""

    def __init__(self, clock, **kwargs):
        super().__init__(clock, **kwargs)
        self.spots = 0

    def request(self, command, **kwargs):
        if command == "spot":
            self.spots += 1
        self.refuse_frame = self.spots >= 2
        return super().request(command, **kwargs)


class LateSpotDriftBridge(_t37.ZoomBridge):
    """The spot is not read back from the second group on (the run 191834 failure class)."""

    def __init__(self, clock, **kwargs):
        super().__init__(clock, **kwargs)
        self.spots = 0

    def request(self, command, **kwargs):
        if command == "spot":
            self.spots += 1
            self.drift = self.spots >= 2
            if self.drift:
                self.state.update(pos_x=17000.0, pos_y=-46000.0, pos_z=-100.0, yaw=0.0)
        return super().request(command, **kwargs)


class LosTimeoutBridge(_t37.ZoomBridge):
    def request(self, command, **kwargs):
        if command == "camera_los":
            raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
        return super().request(command, **kwargs)


SOFT_GROUPS = ("jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames")


class ActionGateTests(unittest.TestCase):
    def run_pinned(self, bridge_factory, fault="none"):
        case = _aq.ActionQAOffline()
        original = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa",
                               lambda *a, **k: original(*a, place_spot=True, pin_camera=True, **k)):
            return case.run_actions(fault, bridge_factory=bridge_factory)

    @staticmethod
    def group(result, name):
        return next(g for g in result["groups"] if g["name"] == name)

    def test_report_only_group_failing_framing_still_passes_while_every_native_fact_passes(self):
        result, _sender, bridge = self.run_pinned(lambda clock: LateFrameRefusalBridge(clock))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(0, bridge.calls.count("yaw_step"))
        for name in SOFT_GROUPS:
            row = self.group(result, name)
            self.assertEqual("PASS", row["status"], name)
            self.assertEqual("CAMERA_FRAME_UNVERIFIED", row["camera_report"]["frame_camera"]["reason"], name)
            self.assertEqual("SKIPPED", row["camera_report"]["shot"]["status"], name)
            self.assertNotIn("screenshot", row, name)
        # the native action facts are still recorded and checked
        self.assertTrue(self.group(result, "jump_sprint")["during"]["sprinting"])
        self.assertTrue(self.group(result, "draw_sword")["after"]["weapon_drawn"])
        self.assertGreater(self.group(result, "light_attacks")["during"]["attack_state"], 0)
        self.assertTrue(self.group(result, "block")["during"]["blocking"])
        self.assertTrue(self.group(result, "flames")["during"]["casting_flames"])
        third = self.group(result, "third_person")
        self.assertIn("screenshot", third)
        self.assertNotIn("camera_report", third)
        # the verdict side: report-only warnings, the gating group alone decides
        def judge(path, prompt, choices, expected, **kw):
            return {"status": "PASS", "answer": {"choice": expected, "confidence": .95}}
        verdicts = {g["name"]: ui.camera_group_verdict(g, judge=judge,
                                                       gating=g["name"] == ui.CAMERA_GATING_GROUP)
                    for g in result["groups"] if g["name"] in wq.CAMERA_JUDGED_GROUPS}
        blockers, warnings = ui.camera_gate(verdicts)
        self.assertEqual([], blockers)
        self.assertEqual(set(SOFT_GROUPS), {w["group"] for w in warnings})

    def test_report_only_group_failing_its_replace_is_recorded_not_raised(self):
        result, _sender, _bridge = self.run_pinned(lambda clock: LateSpotDriftBridge(clock, drift=False))
        # sheathe_first_person is not camera judged: its re-place still gates
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("QA_SPOT_UNVERIFIED", result["reason"])
        self.assertEqual("sheathe_first_person", result["failed_group"])
        for name in SOFT_GROUPS:
            row = self.group(result, name)
            self.assertEqual("PASS", row["status"], name)
            self.assertEqual("QA_SPOT_UNVERIFIED", row["camera_report"]["place_at_spot"]["reason"], name)
            self.assertEqual("SKIPPED", row["camera_report"]["level"]["status"], name)
            self.assertEqual("SKIPPED", row["camera_report"]["shot"]["status"], name)

    def test_report_only_level_check_is_recorded_and_third_person_keeps_it_hard(self):
        class TiltBridge(_t37.ZoomBridge):
            tilt_from = 2

            def __init__(self, clock, **kwargs):
                super().__init__(clock, **kwargs)
                self.spots = 0

            def request(self, command, **kwargs):
                if command == "spot":
                    self.spots += 1
                reply = super().request(command, **kwargs)
                if self.spots >= self.tilt_from and (reply.get("attack_state") or reply.get("blocking")
                                                     or reply.get("casting_flames")):
                    reply = dict(reply, pitch=1.2)
                return reply

        result, _sender, _bridge = self.run_pinned(lambda clock: TiltBridge(clock))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for name in ("light_attacks", "power_attack", "block", "flames"):
            report = self.group(result, name)["camera_report"]
            self.assertEqual("CAMERA_NOT_LEVEL_DURING_ACTION", report["level_during_action"]["reason"])
            self.assertEqual("SKIPPED", report["shot"]["status"])
        # third_person keeps the hard check: a tilted camera during its own group still raises
        self.assertNotIn("camera_report", self.group(result, "third_person"))

    def test_third_person_keeps_the_full_framing_chain(self):
        result, _sender, _bridge = self.run_pinned(
            lambda clock: _t37.ZoomBridge(clock, refuse_frame=True))
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("CAMERA_FRAME_UNVERIFIED", result["reason"])
        self.assertEqual("third_person", result["failed_group"])

    def test_native_attack_fact_failing_still_blocks_with_framing_refused(self):
        result, _sender, _bridge = self.run_pinned(
            lambda clock: LateFrameRefusalBridge(clock), fault="unconfirmed_attack")
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("light_attacks", result["failed_group"])
        self.assertIn(result["reason"], ("ATTACK_STATE_UNVERIFIED", "NATIVE_STATE_UNVERIFIED"))

    def test_native_block_and_cast_facts_still_block(self):
        for fault, reason, group in (("unconfirmed_block", "BLOCK_STATE_UNVERIFIED", "block"),
                                     ("unconfirmed_cast", "CAST_STATE_UNVERIFIED", "flames"),
                                     ("unconfirmed_sprint", None, "jump_sprint")):
            with self.subTest(fault=fault):
                result, _sender, _bridge = self.run_pinned(
                    lambda clock: LateFrameRefusalBridge(clock), fault=fault)
                self.assertEqual("UNVERIFIED", result["status"])
                self.assertEqual(group, result["failed_group"])
                if reason:
                    self.assertIn(result["reason"], (reason, "NATIVE_STATE_UNVERIFIED"))

    def test_unavailable_camera_los_probe_never_blocks_the_run(self):
        result, _sender, _bridge = self.run_pinned(lambda clock: LosTimeoutBridge(clock))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        record = self.group(result, "light_attacks")["camera_clear"]["light_attacks"]
        self.assertTrue(record["unavailable"])
        self.assertFalse(record["clear"])

    def test_yaw_step_is_never_requested_by_the_action_qa(self):
        result, _sender, bridge = self.run_pinned(lambda clock: _t37.ZoomBridge(clock))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(0, bridge.calls.count("yaw_step"))
        self.assertFalse(hasattr(wq, "CAMERA_CLEAR_MAX_STEPS"))


class NativeGateTests(unittest.TestCase):
    def test_spot_not_read_back_is_still_unverified(self):
        import test_t22_qa_spot as t22
        case = t22.SpotActionTests()
        result, _sender, _bridge = case.run_with_spot(drift=True)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("QA_SPOT_UNVERIFIED", result["reason"])


if __name__ == "__main__":
    unittest.main()
