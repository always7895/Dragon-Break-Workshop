"""A1: TexGen/DynDOLOD success lines, stale-log isolation and the post-verify LOD trigger."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_t35_no_manual as _t35  # noqa: E402
import test_t43_camera_los_texgen_complete as _t43  # noqa: E402

import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_gui_run as gr  # noqa: E402

TAIL = (Path(__file__).resolve().parent / "fixtures" / "a1-texgen-log-tail.txt").read_text(encoding="utf-8")


class SuccessLineTests(unittest.TestCase):
    def test_real_texgen_log_tail_matches_and_old_done_does_not(self):
        regex = ag.DEFAULT_TOOLS["texgen"]["success_regex"]
        self.assertIn("TexGen completed successfully", TAIL)
        self.assertTrue(re.search(regex, TAIL, re.M))
        self.assertIsNone(re.search(regex, "[01:06] Waiting for Texconv\nDone\n", re.M))
        self.assertIsNone(re.search(ag.DEFAULT_TOOLS["texgen"]["failure_regex"], TAIL, re.M))

    def test_dyndolod_line_matches_only_its_own_name(self):
        regex = ag.DEFAULT_TOOLS["dyndolod"]["success_regex"]
        self.assertTrue(re.search(regex, "[03:10] DynDOLOD completed successfully\n", re.M))
        self.assertIsNone(re.search(regex, TAIL, re.M))


class RealDialogTests(unittest.TestCase):
    def tool(self, log_path, key="texgen"):
        return {"label": key, "exe": key + ".exe", "args": [], "process": key, "title_regex": key,
                "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": str(log_path),
                "success_regex": ag.DEFAULT_TOOLS[key]["success_regex"],
                "failure_regex": ag.DEFAULT_TOOLS[key]["failure_regex"], "timeout_seconds": 3600,
                "completion_dialog": gr.COMPLETION_DIALOGS[key]}

    def run_tool(self, tool, *, write_on_launch=None):
        clock = _t35.FakeClock()

        class Driver(_t35.FakeUia):
            def dialog(self, spec):
                return _t43.PROBE

        driver = Driver()
        hooks = _t35.make_hooks(clock, uia_driver=driver)
        hooks.read_text = lambda p: Path(p).read_text(encoding="utf-8") if Path(p).is_file() else ""
        inner = hooks.launch

        def launch(exe, args):
            if write_on_launch is not None:
                Path(tool["log_path"]).write_text(write_on_launch, encoding="utf-8")
            return inner(exe, args) if inner else _t35.FakeProc(clock=clock)

        hooks.launch = launch
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        try:
            evidence = gr.run_gui_tool(hooks, tool, evidence_path=Path(folder.name) / "e.json")
        except gr.AutogenError as exc:
            return exc, driver
        return evidence, driver

    def clicks(self, driver):
        return [s["name"] for spec in driver.specs for s in spec["steps"] if s["op"] == "click"]

    def test_real_dialog_with_real_log_tail_clicks_only_exit_texgen(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            evidence, driver = self.run_tool(self.tool(log), write_on_launch=TAIL)
        self.assertEqual("SUCCESS", evidence["status"], evidence)
        self.assertEqual(["Start", "Exit TexGen"], self.clicks(driver))

    def test_stale_successful_log_does_not_confirm_a_new_run(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            log.write_text(TAIL, encoding="utf-8")  # previous session
            # The new run writes nothing but shows the completion prompt: must fail, not click.
            evidence, driver = self.run_tool(self.tool(log))
            self.assertIsInstance(evidence, gr.AutogenError)
            self.assertIn("TOOL_DIALOG", str(evidence))
            self.assertEqual(["Start"], self.clicks(driver))
            self.assertFalse(log.exists())
            self.assertEqual(["TexGen_SSE_log.prev.txt"], sorted(p.name for p in Path(folder).iterdir()))

    def test_failed_rename_with_old_log_remaining_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            log.write_text(TAIL, encoding="utf-8")
            with mock.patch("modops_gui_run.os.replace", side_effect=PermissionError("locked")):
                with self.assertRaises(gr.AutogenError) as caught:
                    gr.set_aside_old_log(log)
            self.assertIn("LOG_NOT_SET_ASIDE", str(caught.exception))
            self.assertTrue(log.exists())

    def test_failed_rename_stops_the_run_before_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            log.write_text(TAIL, encoding="utf-8")
            with mock.patch("modops_gui_run.os.replace", side_effect=PermissionError("locked")):
                evidence, driver = self.run_tool(self.tool(log))
        self.assertIn("LOG_NOT_SET_ASIDE", str(evidence))
        self.assertEqual([], self.clicks(driver))

    def test_only_newest_aside_log_remains_and_names_never_collide(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            (Path(folder) / "TexGen_SSE_log.prev-123.txt").write_text("legacy", encoding="utf-8")
            for text in ("first\n", "second\n"):
                log.write_text(text, encoding="utf-8")
                gr.set_aside_old_log(log)
            self.assertEqual(["TexGen_SSE_log.prev.txt"], sorted(p.name for p in Path(folder).iterdir()))
            self.assertEqual("second\n", (Path(folder) / "TexGen_SSE_log.prev.txt").read_text(encoding="utf-8"))

    def test_locked_older_aside_log_does_not_block_the_current_rename(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            old = Path(folder) / "TexGen_SSE_log.prev-123.txt"
            old.write_text("legacy", encoding="utf-8")
            log.write_text("current\n", encoding="utf-8")
            with mock.patch.object(Path, "unlink", side_effect=PermissionError("locked")):
                aside = gr.set_aside_old_log(log)
            self.assertEqual(str(Path(folder) / "TexGen_SSE_log.prev.txt"), aside)
            self.assertFalse(log.exists())
            self.assertEqual("current\n", Path(aside).read_text(encoding="utf-8"))
            self.assertTrue(old.exists())

    def test_set_aside_ignores_missing_and_callable_logs(self):
        self.assertEqual("", gr.set_aside_old_log("no-such-dir/none.txt"))
        self.assertEqual("", gr.set_aside_old_log(lambda: "x"))
        self.assertEqual("", gr.set_aside_old_log(None))


class TriggerTests(unittest.TestCase):
    def ctx(self, settings=None, closed=True):
        return types.SimpleNamespace(_go_report={"mode": "VERIFY", "game_closed": closed},
                                     local_settings=settings or {})

    def test_default_go_with_closed_passed_verify_runs_lod(self):
        self.assertTrue(modops._lod_after_verify_due(self.ctx(), 0))

    def test_lod_after_verify_false_is_the_blocker_and_is_named(self):
        ctx = self.ctx({"lod_after_verify": False})
        self.assertFalse(modops._lod_after_verify_due(ctx, 0))
        self.assertIn("lod_after_verify", modops._lod_skip_reason(ctx, 0))
        self.assertIn("passed VERIFY", modops._lod_skip_reason(self.ctx(), 1))
        self.assertIn("not proven closed", modops._lod_skip_reason(self.ctx(closed=None), 0))

    def test_prebuilt_terrain_is_printed_in_run_lod_chain(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            catalogue = profile / "cat.json"
            catalogue.write_text(json.dumps({"lod_generation": {"automation": {"enabled": True}}}),
                                 encoding="utf-8")
            ctx = types.SimpleNamespace(dry=False, catalogue=catalogue, profile_dir=profile)
            result = {"status": "CURRENT", "tools": {"xlodgen": {
                "status": "PRESERVED_PREBUILT", "reason": "XEDIT_NO_TERRAIN_LOD",
                "mod": "xLODGen Terrain Output"}}}
            out = io.StringIO()
            with mock.patch("modops_autogen.autogen_lod", return_value=result), \
                    mock.patch("modops_autogen.default_hooks"), \
                    mock.patch("modops_autogen.lod_chain_state", return_value={"complete": False, "present": []}), \
                    mock.patch("modops_autogen.disable_partial_lod_chain", return_value=[]), \
                    mock.patch("modops_worldqa.restore_stale_overrides"), \
                    mock.patch.object(modops, "hide_stale_generator_copies") as hide, \
                    mock.patch("modops_stability.hardware_report", return_value={}), \
                    contextlib.redirect_stdout(out):
                modops.run_lod_chain(ctx, [])
            hide.assert_called_once_with(ctx)  # run30: stale DynDOLOD.esp copies hidden before the chain
        self.assertIn("[lod] xlodgen: PRESERVED_PREBUILT (XEDIT_NO_TERRAIN_LOD)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
