"""T43: camera yaw restored with a native line-of-sight guard; TexGen/DynDOLOD completion prompts."""
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import test_action_qa as _aq  # noqa: E402
import test_t35_no_manual as _t35  # noqa: E402
import test_t37_regress as _t37  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_uia as uia  # noqa: E402
import modops_worldqa as wq  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "t43-texgen-complete-ui-tree.json"
ROWS = json.loads(FIXTURE.read_text(encoding="utf-8"))
PROBE = "tool dialog: " + uia.task_dialog_text(ROWS)
CPP = ROOT / "tools/qa_coc/ModOpsQACoc.cpp"


class LosBridge(_t37.ZoomBridge):
    """Native camera model: the view is blocked until the player has turned `blocked_steps` times."""
    def __init__(self, clock, *, blocked_steps=0, los_available=True, **kwargs):
        super().__init__(clock, **kwargs)
        self.blocked_steps, self.los_available, self.turns = blocked_steps, los_available, 0

    def request(self, command, **kwargs):
        if command == "spot":
            self.turns = 0
        reply = super().request(command, **kwargs)
        if command == "yaw_step":
            self.turns += 1
            self.state["yaw"] = (self.state["yaw"] + 0.5235988) % (2 * math.pi)
            reply = dict(self.state, ok=True)
        if command == "camera_los" and self.los_available:
            clear = self.turns >= self.blocked_steps
            reply = dict(self.state, ok=True, los_checked=True, los_head_clear=clear,
                         los_feet_clear=clear, camera_x=1.0, camera_y=2.0, camera_z=3.0)
        return reply


class CameraYawAndGuardTests(unittest.TestCase):
    def run_los(self, **bridge_kwargs):
        case = _aq.ActionQAOffline()
        original = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa",
                               lambda *a, **k: original(*a, place_spot=True, pin_camera=True, **k)):
            return case.run_actions(bridge_factory=lambda clock: LosBridge(clock, **bridge_kwargs))

    def test_spot_yaw_is_east_again_in_python_native_source_and_catalogue(self):
        self.assertAlmostEqual(math.pi / 2, wq.QA_SPOT["yaw"], places=5)
        source = CPP.read_text(encoding="utf-8")
        self.assertIn("kSpotYaw = 1.5707964f;", source)
        self.assertNotIn("4.712389f", source)
        catalogue = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))
        import hashlib
        pins = json.dumps(catalogue)
        self.assertIn(hashlib.sha256(CPP.read_bytes()).hexdigest(), pins)
        self.assertIn(hashlib.sha256((ROOT / "tools/qa_coc/dist/ModOpsQACoc.dll").read_bytes()).hexdigest(), pins)

    def test_recheck_per_judged_group_is_kept(self):
        self.assertEqual(set(wq.CAMERA_JUDGED_GROUPS), set(wq.CAMERA_RECHECK_GROUPS))

    def test_native_source_uses_only_pinned_commonlib_apis_for_the_ray_cast(self):
        source = CPP.read_text(encoding="utf-8")
        for needle in ('command == "camera_los"', 'command == "yaw_step"', "RE::bhkPickData",
                       "->PickObject(pick)", "RE::bhkWorld::GetWorldScale()", "COL_LAYER::kLOS",
                       "cameraRoot->world.translate", '"los_checked":{}', '"los_head_clear":{}',
                       '"los_feet_clear":{}', 'command != "camera_los" && command != "yaw_step"'):
            self.assertIn(needle, source)
        for command in ("camera_los", "yaw_step"):
            self.assertIn(command, wq.NativeQAControl.COMMANDS)
        deps = Path("D:/AI/temp/qa_coc_deps/commonlib-src-v16.5.0/include/RE")
        if deps.is_dir():  # the pinned headers declare every API used
            self.assertIn("virtual bool PickObject(bhkPickData& a_pickData)", (deps / "B/bhkWorld.h").read_text())
            self.assertIn("static float GetWorldScale()", (deps / "B/bhkWorld.h").read_text())
            self.assertIn("kLOS = kLineOfSight", (deps / "C/CollisionLayers.h").read_text())

    def test_clear_view_is_checked_without_turning(self):
        result, _sender, bridge = self.run_los(blocked_steps=0)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(0, bridge.calls.count("yaw_step"))
        row = next(g for g in result["groups"] if g["name"] == "third_person")
        record = row["camera_clear"]["third_person"]
        self.assertTrue(record["clear"])
        self.assertEqual(0, record["steps"])
        self.assertIn("third_person-recheck", row["camera_clear"])

    def test_blocked_view_is_recorded_and_never_turns_the_player(self):
        # S1: the yaw step is gone; a blocked view is report only and the shot is still taken.
        result, _sender, bridge = self.run_los(blocked_steps=99)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(0, bridge.calls.count("yaw_step"))
        row = next(g for g in result["groups"] if g["name"] == "draw_sword")
        record = row["camera_clear"]["draw_sword"]
        self.assertFalse(record["clear"])
        self.assertEqual(0, record["steps"])
        self.assertEqual(1, len(record["attempts"]))
        self.assertAlmostEqual(wq.QA_SPOT["yaw"], record["chosen_yaw"], places=5)
        self.assertIn("screenshot", row)

    def test_unavailable_probe_is_recorded_and_never_blocks_or_turns(self):
        result, _sender, bridge = self.run_los(los_available=False)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(0, bridge.calls.count("yaw_step"))
        row = next(g for g in result["groups"] if g["name"] == "draw_sword")
        self.assertTrue(row["camera_clear"]["draw_sword"]["unavailable"])


class CompletionDialogTests(unittest.TestCase):
    def tool(self, key="texgen", **extra):
        spec = {"label": key, "exe": key + ".exe", "args": [], "process": key, "title_regex": key,
                "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": "log.txt",
                "success_regex": r"Done", "failure_regex": r"fatal", "timeout_seconds": 3600,
                "completion_dialog": gr.COMPLETION_DIALOGS[key]}
        spec.update(extra)
        return spec

    def test_fixture_text_is_the_live_prompt(self):
        self.assertTrue(PROBE.startswith("tool dialog: TexGen: Exit TexGen, zip and exit, check log or restart?"))
        self.assertIn("[buttons: Exit TexGen, Zip and Exit, Check log, Restart, Close]", PROBE)

    def test_only_the_plain_exit_button_is_chosen_never_zip(self):
        self.assertEqual("Exit TexGen", gr.completion_button(self.tool(), PROBE))
        zip_only = PROBE.replace("[buttons: Exit TexGen, ", "[buttons: ")
        self.assertEqual("", gr.completion_button(self.tool(), zip_only))

    def test_run29_error_pane_text_with_buttons_is_the_completion_prompt(self):
        # The error-pane probe (no " | " part) once lacked the button list, so run 29 failed TOOL_DIALOG.
        text = ("tool dialog: Elapsed Time: 02:22, Total Elapsed Time: 02:22: Exit TexGen, zip and exit, check "
                "log or restart? The zip option will only pack the relevant files [buttons: Exit TexGen, "
                "Zip and Exit, Check log, Restart]")
        self.assertEqual("Exit TexGen", gr.completion_button(self.tool(), text))
        self.assertEqual("", gr.completion_button(self.tool(), text.split(" [buttons: ")[0]))
        self.assertEqual("Exit DynDOLOD", gr.completion_button(
            self.tool("dyndolod"), text.replace("TexGen", "DynDOLOD", 3).replace("Zip and Exit, ", "")))

    def test_driver_reports_pane_buttons_and_may_click_the_panes_own_button(self):
        ps1 = (ROOT / "tools/uia/Drive-Window.ps1").read_text(encoding="utf-8-sig")
        pane = ps1[ps1.index("function Get-ErrorPaneText"):ps1.index("function Use-Pattern")]
        self.assertIn('" [buttons: "', pane)
        self.assertIn("if ($label -ne [string]$spec.error_pane)", ps1)

    def test_other_dialogs_are_not_completion_prompts(self):
        found = ("tool dialog: TexGen: Found stitched object LOD textures from earlier TexGen generation "
                 "installed in game folder. [buttons: Ignore, Exit TexGen]")
        self.assertEqual("", gr.completion_button(self.tool(), found))
        self.assertEqual("", gr.completion_button(self.tool(), ""))
        self.assertEqual("", gr.completion_button({"label": "x"}, PROBE))

    def test_dyndolod_prompt_prefers_save_and_exit_then_exit_and_never_zip(self):
        text = ("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? | zip option "
                "[buttons: Save and Exit, Save, Zip and Exit, Check log, Restart, Close]")
        self.assertEqual("Save and Exit", gr.completion_button(self.tool("dyndolod"), text))
        plain = ("tool dialog: DynDOLOD: Exit DynDOLOD, check log or restart? "
                 "[buttons: Exit DynDOLOD, Check log, Restart]")
        self.assertEqual("Exit DynDOLOD", gr.completion_button(self.tool("dyndolod"), plain))
        only_zip = ("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? "
                    "[buttons: Save, Zip and Exit, Check log, Restart]")
        self.assertEqual("", gr.completion_button(self.tool("dyndolod"), only_zip))

    def run_tool(self, tool, logs, *, probe_text=PROBE, from_poll=2):
        clock = _t35.FakeClock()

        class Driver(_t35.FakeUia):
            def __init__(self):
                super().__init__()
                self.dialogs = 0

            def dialog(self, spec):
                self.dialogs += 1
                return probe_text if self.dialogs >= from_poll else ""

        driver = Driver()
        hooks = _t35.make_hooks(clock, logs=logs, uia_driver=driver)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        evidence_path = Path(folder.name) / "e.json"
        try:
            evidence = gr.run_gui_tool(hooks, tool, evidence_path=evidence_path)
        except gr.AutogenError as exc:
            return exc, driver, hooks, evidence_path
        return evidence, driver, hooks, evidence_path

    def clicks(self, driver):
        return [s["name"] for spec in driver.specs for s in spec["steps"] if s["op"] == "click"]

    def test_prompt_without_log_completion_fails_fast_and_clicks_nothing(self):
        evidence, driver, hooks, path = self.run_tool(self.tool(), {"log.txt": "working\n"},
                                                      probe_text=PROBE)
        self.assertIsInstance(evidence, gr.AutogenError)  # log shows no completion: fails fast
        self.assertIn("TOOL_DIALOG", str(evidence))
        self.assertEqual(["Start"], self.clicks(driver))

    def test_dialog_with_completed_log_clicks_only_exit_texgen_and_skips_finish_steps(self):
        logs = {"log.txt": "Done\n"}
        # Done is already in the log, so the SUCCESS path probes the prompt before the finish steps.
        evidence, driver, hooks, path = self.run_tool(self.tool(), logs, from_poll=1)
        self.assertEqual("SUCCESS", evidence["status"], evidence)
        self.assertEqual("Exit TexGen", evidence["completion_dialog"]["clicked"])
        self.assertEqual(["Start", "Exit TexGen"], self.clicks(driver))
        self.assertNotIn("Zip and Exit", self.clicks(driver))
        self.assertEqual([], hooks.terminated)

    def test_dialog_outcome_with_log_done_after_flush_is_confirmed(self):
        clock = _t35.FakeClock()
        reads = {"n": 0}

        class Driver(_t35.FakeUia):
            def dialog(self, spec):
                return PROBE

        driver = Driver()
        hooks = _t35.make_hooks(clock, uia_driver=driver)

        def read(path):
            reads["n"] += 1
            return "working\n" if reads["n"] <= 2 else "Done\n"  # first poll: no Done; flushed later
        hooks.read_text = read
        with tempfile.TemporaryDirectory() as folder:
            evidence = gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
        self.assertEqual("SUCCESS", evidence["status"])
        self.assertEqual(["Start", "Exit TexGen"], self.clicks(driver))

    def test_failure_in_the_log_blocks_the_completion_click(self):
        evidence, driver, hooks, path = self.run_tool(
            self.tool(), {"log.txt": "fatal: out of memory\n"})
        self.assertIsInstance(evidence, gr.AutogenError)
        self.assertNotIn("Exit TexGen", self.clicks(driver))

    def test_missing_log_is_confirmed_only_by_a_non_empty_output_folder(self):
        with tempfile.TemporaryDirectory() as out:
            empty = self.tool(completion_ready=lambda: any(Path(out).iterdir()))
            result, driver, _hooks, _path = self.run_tool(empty, {})
            self.assertIsInstance(result, gr.AutogenError)
            self.assertEqual(["Start"], self.clicks(driver))
            (Path(out) / "textures").mkdir()
            (Path(out) / "textures" / "a.dds").write_bytes(b"x")
            ready = self.tool(completion_ready=lambda: any(Path(out).iterdir()))
            result, driver, _hooks, _path = self.run_tool(ready, {})
            self.assertEqual("SUCCESS", result["status"])
            self.assertEqual(["Start", "Exit TexGen"], self.clicks(driver))

    def test_any_other_dialog_still_fails_fast_and_is_never_clicked(self):
        found = ("tool dialog: TexGen: Found stitched object LOD textures from earlier TexGen generation "
                 "installed in game folder. [buttons: Ignore, Exit TexGen]")
        result, driver, hooks, path = self.run_tool(self.tool(), {"log.txt": "Done\n"}, probe_text=found)
        # Done in the log goes to the finish steps; the unexpected dialog is not answered.
        self.assertEqual(["Start", "Exit"], self.clicks(driver))
        result, driver, hooks, path = self.run_tool(self.tool(), {"log.txt": "working\n"}, probe_text=found)
        self.assertIsInstance(result, gr.AutogenError)
        self.assertIn("TOOL_DIALOG", str(result))
        self.assertEqual(["Start"], self.clicks(driver))

    def test_dyndolod_completion_clicks_save_and_exit(self):
        text = ("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? | zip "
                "[buttons: Save and Exit, Save, Zip and Exit, Check log, Restart, Close]")
        result, driver, hooks, path = self.run_tool(self.tool("dyndolod"), {"log.txt": "Done\n"},
                                                    probe_text=text, from_poll=1)
        self.assertEqual("SUCCESS", result["status"])
        self.assertEqual(["Start", "Save and Exit"], self.clicks(driver))

    def test_dyndolod_save_plugins_prompt_proves_completion_before_its_log_exists(self):
        text = ("tool dialog: Elapsed Time: 00:03: Save DynDOLOD plugins, save plugins and zip output, exit "
                "DynDOLOD without saving, check the log? | zip [buttons: Save and Exit, Save, Zip and Exit, "
                "Exit DynDOLOD, Check log, Close]")
        result, driver, hooks, path = self.run_tool(self.tool("dyndolod"), {"log.txt": ""},
                                                    probe_text=text, from_poll=1)
        self.assertEqual("SUCCESS", result["status"], result)
        self.assertEqual(["Start", "Save and Exit"], self.clicks(driver))
        failed, driver, _h, _p = self.run_tool(self.tool("dyndolod"), {"log.txt": "fatal: boom\n"},
                                               probe_text=text, from_poll=1)
        self.assertIsInstance(failed, gr.AutogenError)
        self.assertNotIn("Save and Exit", self.clicks(driver))

    def test_prompt_proof_needs_an_empty_log_and_final_log_enforces_failure_lines(self):
        text = ("tool dialog: DynDOLOD: Save DynDOLOD plugins, save plugins and zip output, exit "
                "DynDOLOD without saving, check the log? | zip [buttons: Save and Exit, Exit DynDOLOD]")
        result, driver, _h, _p = self.run_tool(self.tool("dyndolod"), {"log.txt": "working\n"},
                                               probe_text=text, from_poll=1)
        self.assertIsInstance(result, gr.AutogenError)  # a non-empty log without success is not completion
        self.assertNotIn("Save and Exit", self.clicks(driver))
        hooks = _t35.make_hooks(_t35.FakeClock(), logs={"log.txt": "ok\nfatal: late\n"})
        tool = self.tool("dyndolod", final_log={"required": [], "errors": r"NOPE"})
        with self.assertRaisesRegex(gr.AutogenError, "LOG_ERROR"):
            gr.check_final_log(hooks, tool)

    def test_build_lod_tools_wires_prompts_and_native_output_folders(self):
        ctx = type("Ctx", (), {})()
        paths = {k: Path("E:/tools") / (k + ".exe") for k in ("texgen", "xlodgen", "dyndolod")}
        tools = {t["key"]: t for t in ag.build_lod_tools(ctx, {"enabled": True}, paths, Path("E:/work"), "High")}
        self.assertEqual(gr.COMPLETION_DIALOGS["texgen"], tools["texgen"]["completion_dialog"])
        self.assertEqual(gr.COMPLETION_DIALOGS["dyndolod"], tools["dyndolod"]["completion_dialog"])
        self.assertEqual(Path("E:/tools") / "TexGen_Output", tools["texgen"]["native_output_dir"])
        self.assertEqual(Path("E:/tools") / "DynDOLOD_Output", tools["dyndolod"]["native_output_dir"])
        self.assertEqual(300, tools["dyndolod"]["exit_wait_seconds"])

    def test_dyndolod_completion_click_omits_error_pane(self):
        text = ("tool dialog: Elapsed Time: 00:02: Save DynDOLOD plugins, save plugins and zip output, "
                "exit DynDOLOD without saving, check the log? [buttons: Save and Exit, Exit DynDOLOD]")
        result, driver, _h, _p = self.run_tool(
            self.tool("dyndolod", error_pane="Exit DynDOLOD"), {"log.txt": ""}, probe_text=text, from_poll=1)
        self.assertEqual("SUCCESS", result["status"], result)
        self.assertEqual(["Start", "Save and Exit"], self.clicks(driver))
        self.assertEqual("Exit DynDOLOD", driver.specs[0].get("error_pane"))
        self.assertNotIn("error_pane", driver.specs[1])

    def test_dyndolod_final_log_accepts_lodgen_exe_name_and_still_requires_every_worldspace(self):
        ctx = type("Ctx", (), {})()
        paths = {k: Path("E:/tools") / (k + ".exe") for k in ("texgen", "xlodgen", "dyndolod")}
        tool = next(t for t in ag.build_lod_tools(ctx, {"enabled": True}, paths, Path("E:/work"), "High")
                    if t["key"] == "dyndolod")
        lines = ["[09:04] DynDOLOD plugins generated successfully"] + [
            f"[09:04] LODGenx64Win10.exe generated object LOD for {w} successfully"
            for w in ag.DEFAULT_WORLDSPACES
        ]
        hooks = _t35.make_hooks(_t35.FakeClock(), logs={tool["log_path"]: "\n".join(lines) + "\n"})
        self.assertEqual(len(lines), len(gr.check_final_log(hooks, tool)))
        hooks_missing = _t35.make_hooks(_t35.FakeClock(), logs={tool["log_path"]: "\n".join(lines[:-1]) + "\n"})
        with self.assertRaisesRegex(gr.AutogenError, "LOG_INCOMPLETE: dyndolod: .*DLC01FalmerValley"):
            gr.check_final_log(hooks_missing, tool)

    def test_xlodgen_has_no_completion_prompt_and_keeps_the_log_flow(self):
        # The pinned xLODGen.exe (renamed xEdit) carries none of the "Exit %s, zip and exit" strings:
        # it finishes through the log line and the "Save and Exit" finish step, and a dialog fails fast.
        self.assertNotIn("xlodgen", gr.COMPLETION_DIALOGS)
        ctx = type("Ctx", (), {})()
        paths = {k: Path("E:/tools") / (k + ".exe") for k in ("texgen", "xlodgen", "dyndolod")}
        tool = next(t for t in ag.build_lod_tools(ctx, {"enabled": True}, paths, Path("E:/work"), "High")
                    if t["key"] == "xlodgen")
        self.assertNotIn("completion_dialog", tool)
        self.assertNotIn("native_output_dir", tool)
        self.assertEqual("Save and Exit", tool["finish_steps"][0]["name"])
        found = "tool dialog: xLODGen: Something [buttons: OK]"
        result, driver, _hooks, _path = self.run_tool(tool, {"log.txt": "working\n"}, probe_text=found)
        self.assertIsInstance(result, gr.AutogenError)

    def test_installs_the_tool_default_output_when_dash_o_was_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tool = {"output_dir": root / "work" / "texgen", "native_output_dir": root / "TexGen_Output"}
            tool["output_dir"].mkdir(parents=True)
            self.assertEqual(tool["output_dir"], ag.produced_output_dir(tool))
            (root / "TexGen_Output" / "textures").mkdir(parents=True)
            (root / "TexGen_Output" / "textures" / "a.dds").write_bytes(b"x")
            self.assertEqual(root / "TexGen_Output", ag.produced_output_dir(tool))
            (tool["output_dir"] / "b.dds").write_bytes(b"y")
            self.assertEqual(tool["output_dir"], ag.produced_output_dir(tool))


if __name__ == "__main__":
    unittest.main()
