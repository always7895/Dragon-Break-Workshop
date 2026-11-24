"""T37: camera framing readback, TexGen/DynDOLOD control names and the EasyNPC log verdict."""
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import make_plugin  # noqa: E402
from fixture import FakeMO2, ROOT  # noqa: E402
import test_action_qa as _aq  # noqa: E402
import test_t35_no_manual as _t35  # noqa: E402
import test_t22_qa_spot as _t22  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_uia as uia  # noqa: E402
import modops_worldqa as wq  # noqa: E402


def framed(**changes):
    state = dict(third_person=True, first_person=False, pitch=0.0, zoom_valid=True, zoom_target=1.0,
                 zoom_current=1.0, zoom_framed_by_qa=True)
    state.update(changes)
    return state


class CameraFramingPredicateTests(unittest.TestCase):
    def test_settled_farthest_zoom_and_level_pitch_pass(self):
        self.assertTrue(wq.qa_camera_framed(framed()))
        self.assertTrue(wq.qa_camera_framed(framed(pitch=0.2, zoom_current=0.99)))

    def test_unsettled_near_unpinned_or_looking_up_fail_closed(self):
        for bad in (framed(zoom_current=0.8), framed(zoom_target=0.5, zoom_current=0.5),
                    framed(zoom_framed_by_qa=False), framed(zoom_valid=False),
                    framed(pitch=-0.4), framed(pitch=0.9), framed(pitch=None),
                    framed(zoom_target=float("nan")), framed(zoom_current="1"), framed(third_person=False),
                    {}, None):
            with self.subTest(bad=bad):
                self.assertFalse(wq.qa_camera_framed(bad))

    def test_native_source_exposes_zoom_commands_and_readback(self):
        source = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ('command == "camera_frame"', 'command == "camera_unframe"',
                       '"zoom_target":{}', '"zoom_current":{}', "targetZoomOffset", "currentZoomOffset",
                       'command != "camera_frame" && command != "camera_unframe"'):
            self.assertIn(needle, source)
        self.assertIn("camera_frame", wq.NativeQAControl.COMMANDS)
        self.assertIn("camera_unframe", wq.NativeQAControl.COMMANDS)


class ZoomBridge(_t22.SpotBridge):
    """Native zoom model: pinned by camera_frame, restored by camera_unframe."""
    def __init__(self, clock, *, refuse_frame=False, **kwargs):
        super().__init__(clock, **kwargs)
        self.refuse_frame = refuse_frame
        self.state.update(zoom_valid=True, zoom_target=0.4, zoom_current=0.4, zoom_framed_by_qa=False)
        self.original = (0.4, 0.4)

    def request(self, command, **kwargs):
        if command == "camera_frame" and not self.refuse_frame:
            if not self.state["zoom_framed_by_qa"]:
                self.original = (self.state["zoom_target"], self.state["zoom_current"])
            self.state.update(zoom_target=1.0, zoom_current=1.0, zoom_framed_by_qa=True)
        reply = super().request(command, **kwargs)
        if command == "camera_frame" and self.refuse_frame:
            self.state.update(zoom_target=0.4, zoom_current=0.4, zoom_framed_by_qa=False)
            reply = dict(self.state, ok=False)
        if command == "camera_unframe":
            self.state.update(zoom_target=self.original[0], zoom_current=self.original[1],
                              zoom_framed_by_qa=False)
            reply = dict(self.state)
        return reply


class CameraFramingActionTests(unittest.TestCase):
    def run_zoom(self, **bridge_kwargs):
        case = _aq.ActionQAOffline()
        original = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa", lambda *a, **k: original(*a, place_spot=True, pin_camera=True, **k)):
            return case.run_actions(bridge_factory=lambda clock: ZoomBridge(clock, **bridge_kwargs))

    def test_every_judged_group_pins_and_reads_back_zoom_then_restores_it(self):
        result, _sender, bridge = self.run_zoom()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for group in result["groups"]:
            if group["name"] in wq.CAMERA_JUDGED_GROUPS:
                self.assertEqual(1.0, group["camera_frame"]["zoom_target"], group["name"])
                self.assertEqual(1.0, group["camera_frame"]["zoom_current"], group["name"])
        third = next(g for g in result["groups"] if g["name"] == "third_person")
        self.assertIn("camera_frame_at_shot", third)
        last = next(g for g in result["groups"] if g["name"] == "sheathe_first_person")
        self.assertEqual(0.4, last["camera_unframed"]["zoom_target"])
        self.assertFalse(bridge.state["zoom_framed_by_qa"])
        self.assertGreaterEqual(bridge.calls.count("camera_frame"), len(wq.CAMERA_JUDGED_GROUPS))
        self.assertEqual(1, bridge.calls.count("camera_unframe"))

    def test_jump_sprint_recheck_replaces_at_spot_and_repins(self):
        result, _sender, bridge = self.run_zoom()
        row = next(g for g in result["groups"] if g["name"] == "jump_sprint")
        self.assertIn("-recheck", row["camera_extra_screenshot"]["path"])
        # One spot per group plus the extra re-placement before the jump_sprint recheck; each
        # judged group pins once and the recheck pins once more.
        # T42: every judged group is re-placed and re-pinned before its recheck frame.
        rechecked = [g for g in result["groups"] if g["name"] in wq.CAMERA_RECHECK_GROUPS]
        self.assertEqual(len(result["groups"]) + len(rechecked), bridge.calls.count("spot"))
        self.assertGreaterEqual(bridge.calls.count("camera_frame"), len(wq.CAMERA_JUDGED_GROUPS) + len(rechecked))

    def test_refused_native_frame_is_unverified_not_a_pass(self):
        result, _sender, _bridge = self.run_zoom(refuse_frame=True)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("CAMERA_FRAME_UNVERIFIED", result["reason"])

    def test_production_call_pins_the_camera(self):
        source = (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        self.assertIn("place_spot=True, pin_camera=True)", source)

    def test_camera_check_is_called_before_every_shot_in_source(self):
        source = (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        self.assertLess(source.index('criterion="camera_framed_at_shot"'),
                        source.index("frame = get_capture(pending or start_capture(name))"))
        import modops_vision
        self.assertEqual(0.80, modops_vision.THRESHOLD)


class TexGenDynDolodControlTests(unittest.TestCase):
    """Control names come from the Delphi forms in the DynDOLOD 3 Alpha-221 executables."""

    def test_texgen_confirms_module_selection_then_waits_for_the_start_button(self):
        flow = ag.ui_steps("texgen", "High", ["Tamriel"])
        ok = flow["setup_steps"][0]
        self.assertEqual(("click", "btnOK", "Module Selection", True),
                         (ok["op"], ok["id"], ok["window"], ok["optional"]))
        self.assertGreaterEqual(ok["timeout"], 120)
        start = flow["start_steps"][0]
        self.assertEqual(("Start", "Start", "TexGen Options"), (start["id"], start["name"], start["window"]))
        self.assertGreaterEqual(start["timeout"], 600)  # reference loading of a large load order
        uia.validate_spec({"process": "TexGenx64|TexGen64", "title_regex": "TexGen",
                           "steps": [{"op": "wait_window"}] + flow["setup_steps"] + flow["start_steps"]})

    def test_dyndolod_preset_buttons_start_generation(self):
        for preset in ("Medium", "High"):
            start = ag.ui_steps("dyndolod", preset, ["Tamriel"])["start_steps"][0]
            self.assertEqual(("Button" + preset, preset, "DynDOLOD Wizard"),
                             (start["id"], start["name"], start["window"]))

    def test_lod_tools_get_a_long_ui_timeout_and_documented_switches_only(self):
        automation = {"idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}
        paths = {k: Path("C:/t") / (k + ".exe") for k in ag.LOD_TOOL_ORDER}
        for tool in ag.build_lod_tools(mock.Mock(), automation, paths, Path("C:/w"), "Medium"):
            self.assertGreaterEqual(tool["ui_timeout_seconds"], 600)
            self.assertEqual("-sse", tool["args"][0])

    def test_uia_runner_timeout_covers_long_step_timeouts(self):
        seen = {}

        def runner(command, **kwargs):
            seen["timeout"] = kwargs["timeout"]
            return mock.Mock(stdout='{"ok": true, "steps": []}')
        driver = uia.UiaPowerShell(runner=runner)
        driver.run({"process": "P", "timeout": 600, "steps": [
            {"op": "wait_window"}, {"op": "click", "name": "A", "timeout": 1800}]})
        self.assertGreaterEqual(seen["timeout"], 2400)

    def test_window_scoped_step_uses_its_own_window(self):
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIn("$step.window", text)


REAL_ANALYSIS_ERRORS = (
    "2026-11-24 12:05:13.031 +08:00 [10] [ERR] Analysis failed for Unofficial Skyrim Modders Patch.esp\n"
    "System.ArgumentException: String in Strings File format had unexpected length: 13 != 4\n"
    "   at Mutagen.Bethesda.Plugins.Binary.Translations.StringBinaryTranslation.Parse(x)\n"
    "2026-11-24 12:05:13.295 +08:00 [10] [ERR] Analysis failed for AlternatePerspective.esp\n"
    "2026-11-24 12:05:13.330 +08:00 [19] [ERR] Analysis failed for AI Overhaul.esp\n")


class EasyNpcLogVerdictTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        (self.mo2 / "mods" / "Lux" / "Lux.esp").write_bytes(b"x")
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        self.clock = _t35.FakeClock()
        self.appdata = self.base / "localappdata" / "EasyNPC"
        self.appdata.mkdir(parents=True)

    def run_with_log(self, text):
        log_file = self.appdata / "Log_20261124_120448_6580054.txt"
        logs = {}
        hooks = _t35.make_hooks(self.clock, logs=logs)

        def launch(exe, args):
            log_file.write_text("x", encoding="utf-8")
            logs[str(log_file)] = text
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-24"
            merge.mkdir(exist_ok=True)
            make_plugin(merge / "NPC Appearances Merged.esp", ["Skyrim.esm"])
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return _t35.FakeProc(clock=self.clock)
        hooks.launch = launch
        return ag.autogen_easynpc(self.ctx, {"enabled": True, "idle_wait_seconds": 0,
                                             "local_appdata": str(self.appdata)},
                                  hooks, snapshot=lambda ctx, mods=(): self.base / "snap",
                                  restore=lambda s: None)

    def test_plugin_analysis_errors_are_not_a_build_failure(self):
        # Run 20261124-120448: Mutagen could not analyse 3 plugins; the old regex killed the build.
        self.assertIsNone(re.search(ag.EASYNPC_DEFAULTS["failure_regex"], REAL_ANALYSIS_ERRORS, re.M))
        result = self.run_with_log(REAL_ANALYSIS_ERRORS + "2026-11-24 [INF] All tasks completed\n")
        self.assertEqual("CURRENT", result["status"], result)

    def test_other_error_lines_still_fail_closed(self):
        for line in ("[ERR] Exception was not handled", "[ERR] Build failed", "[FTL] crash",
                     "Task 'Pack' ended with status \"Faulted\""):
            with self.subTest(line=line):
                self.assertTrue(re.search(ag.EASYNPC_DEFAULTS["failure_regex"],
                                          "2026-11-24 [10] " + line, re.M))
        result = self.run_with_log(REAL_ANALYSIS_ERRORS +
                                   "2026-11-24 [09] [ERR] Exception was not handled\n")
        self.assertEqual("FAILED", result["status"])


if __name__ == "__main__":
    unittest.main()
