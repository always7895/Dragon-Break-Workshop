"""S1: LOD leaves the go and verify gate; the QA gate rests on native facts and one camera shot."""
import inspect
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops  # noqa: E402
import test_t35_no_manual as _t35  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_uiqa as ui  # noqa: E402
import modops_worldqa as wq  # noqa: E402

SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0,
                       "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}
BASES = ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output")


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
                logs[str(Path(exe).parent / ag.DEFAULT_TOOLS[key]["log"])] = "Done\n"
            return _t35.FakeProc(clock=self.clock)

        hooks.launch = launch
        hooks.started = started
        return hooks

    def ensure_xedit(self, ctx):
        exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"xedit")
        return exe

    def run_lod(self, hooks):
        with mock.patch.object(ag, "default_hooks", return_value=hooks), \
                mock.patch("modops_xedit.ensure_xedit", self.ensure_xedit), \
                mock.patch("modops_stability.hardware_report", return_value={"free_ram_gb": 64}):
            return modops.run_lod_chain(self.ctx, [])

    def outputs_on_disk(self):
        return sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.name in BASES)

    # go and verify never run LOD -------------------------------------------------------
    def test_go_generate_never_invokes_the_lod_tools(self):
        with mock.patch.object(ag, "autogen_lod", side_effect=AssertionError("LOD in go")):
            modops.run_autogen(self.ctx, [], [])

    def test_only_run_lod_chain_calls_autogen_lod(self):
        text = inspect.getsource(modops)
        self.assertEqual(1, text.count("autogen_lod("))
        self.assertIn("autogen_lod(", inspect.getsource(modops.run_lod_chain))
        self.assertNotIn("autogen_lod", inspect.getsource(modops.run_autogen))
        self.assertNotIn("autogen_lod", inspect.getsource(modops.run_one_game_stage))
        self.assertNotIn("run_lod_chain", inspect.getsource(modops.run_one_game_stage))

    def test_lod_runs_after_a_passing_verify_only(self):
        source = inspect.getsource(modops.run_go)
        grass = source.index("_post_verify_grass(")
        call = source.index("_post_verify_lod(")
        self.assertGreater(call, grass)
        window = source[source.rindex("if outcome == 0", 0, call):call]
        self.assertIn('["mode"] == "VERIFY"', window)

    def test_post_verify_lod_never_raises_or_changes_the_outcome(self):
        with mock.patch.object(modops, "run_lod_chain", side_effect=RuntimeError("boom")):
            out = modops._post_verify_lod(self.ctx, [])
        self.assertEqual("SKIPPED", out["status"])
        with mock.patch.object(modops, "run_lod_chain", side_effect=modops.DesktopLeaseError("lost")):
            self.assertEqual("SKIPPED", modops._post_verify_lod(self.ctx, [])["status"])

    def test_lod_subcommand_is_registered(self):
        parser_source = inspect.getsource(modops.main)
        self.assertIn('"lod"', parser_source)
        self.assertIn("run_lod_chain(ctx", parser_source)

    # a partial chain is never enabled ------------------------------------------------
    def test_complete_chain_is_installed_and_enabled(self):
        hooks = self.hooks()
        result = self.run_lod(hooks)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual(["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual(sorted(BASES), self.outputs_on_disk())
        self.assertEqual(sorted(BASES), sorted(result["enabled"]))
        self.assertTrue(json.loads((self.profile / "modops-lod-run.json").read_text())["enabled"])

    def test_failure_of_the_last_tool_rolls_back_the_whole_chain(self):
        hooks = self.hooks(fail_exe="DynDOLOD.exe")
        before = (self.profile / "modlist.txt").read_text(encoding="utf-8")
        result = self.run_lod(hooks)
        self.assertEqual("FAILED", result["status"], result)
        self.assertEqual(["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual([], self.outputs_on_disk())  # neither TexGen nor xLODGen output stays
        self.assertEqual(sorted(BASES[:2]), sorted(result["rolled_back"]))
        self.assertNotIn("enabled", result)
        self.assertEqual(before, (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertNotIn("dyndolod", (self.profile / "plugins.txt").read_text(encoding="utf-8").casefold())
        state = json.loads((self.profile / "modops-lod-auto.json").read_text())
        self.assertEqual("FAILED", state["status"])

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

    def test_leftover_partial_chain_is_disabled_with_its_plugins(self):
        self.add_mod("TexGen Output", files=["textures/a.dds"])
        self.add_mod("DynDOLOD Output", plugin="DynDOLOD.esm")
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text("*Lux.esp\n*DynDOLOD.esm\n", encoding="utf-8")
        disabled = ag.disable_partial_lod_chain(self.ctx)
        self.assertEqual(["TexGen Output", "DynDOLOD Output"], disabled)
        self.assertEqual("-TexGen Output\n-DynDOLOD Output\n+Lux\n",
                         (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual("*Lux.esp\n", (self.profile / "plugins.txt").read_text(encoding="utf-8"))

    def test_complete_or_absent_chain_is_left_alone(self):
        self.assertEqual([], ag.disable_partial_lod_chain(self.ctx))
        for base in BASES:
            self.add_mod(base, files=["x.bin"])
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+Lux\n", encoding="utf-8")
        self.assertEqual([], ag.disable_partial_lod_chain(self.ctx))
        self.assertIn("+TexGen Output", (self.profile / "modlist.txt").read_text(encoding="utf-8"))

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
        modlist = (self.profile / "modlist.txt").read_text(encoding="utf-8")
        plugins = (self.profile / "plugins.txt").read_text(encoding="utf-8")
        self.assertNotIn("DynDOLOD", modlist)
        self.assertNotIn("TexGen", modlist)
        for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"):
            self.assertNotIn(name, plugins)
        self.assertIn("*Lux.esp", plugins)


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

    def test_world_gate_uses_the_helper_and_only_third_person(self):
        source = inspect.getsource(wq)
        self.assertIn("modops_uiqa.camera_gate(res.get(\"camera_qa\"))", source)
        self.assertNotIn("*(res.get(\"camera_qa\") or {}).values()", source)
        self.assertIn("gating=(label == modops_uiqa.CAMERA_GATING_GROUP)", source)

    def test_yaw_step_is_never_requested_by_the_action_qa(self):
        run = inspect.getsource(wq.run_action_qa)
        self.assertNotIn("yaw_step", run)
        self.assertFalse(hasattr(wq, "CAMERA_CLEAR_MAX_STEPS"))


class NativeGateTests(unittest.TestCase):
    def test_spot_not_read_back_is_still_unverified(self):
        import test_t22_qa_spot as t22
        case = t22.SpotActionTests()
        result, _sender, _bridge = case.run_with_spot(drift=True)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("QA_SPOT_UNVERIFIED", result["reason"])

    def test_native_camera_frame_unverified_is_not_a_pass(self):
        # Every camera group keeps its native frame proof; only the vision verdict is report-only.
        run = inspect.getsource(wq.run_action_qa)
        for needle in ("CAMERA_FRAME_UNVERIFIED", "CAMERA_FRAME_LOST_DURING_ACTION"):
            self.assertIn(needle, run)


if __name__ == "__main__":
    unittest.main()
