"""T37: camera framing readback, TexGen/DynDOLOD control names and the EasyNPC log verdict."""
import re, sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeEasyNpc, ROOT  # noqa: E402
import test_action_qa as _aq, test_t22_qa_spot as _t22  # noqa: E402
import modops_autogen as ag, modops_uia as uia, modops_worldqa as wq  # noqa: E402

framed = lambda **changes: {"third_person": True, "first_person": False, "pitch": 0.0, "zoom_valid": True, "zoom_target": 1.0, "zoom_current": 1.0, "zoom_framed_by_qa": True} | changes

class CameraFramingPredicateTests(unittest.TestCase):
    def test_predicate_and_native_zoom_surface(self):
        self.assertTrue(wq.qa_camera_framed(framed()) and wq.qa_camera_framed(framed(pitch=0.2, zoom_current=0.99)))
        for bad in (framed(zoom_current=0.8), framed(zoom_target=0.5, zoom_current=0.5), framed(zoom_framed_by_qa=False), framed(zoom_valid=False),
                    framed(pitch=-0.4), framed(pitch=0.9), framed(pitch=None), framed(zoom_target=float("nan")), framed(zoom_current="1"), framed(third_person=False), {}, None):
            with self.subTest(bad=bad): self.assertFalse(wq.qa_camera_framed(bad))
        src = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        for needle in ('command == "camera_frame"', 'command == "camera_unframe"', '"zoom_target":{}', '"zoom_current":{}', "targetZoomOffset", "currentZoomOffset", 'command != "camera_frame" && command != "camera_unframe"'):
            self.assertIn(needle, src)
        self.assertTrue("camera_frame" in wq.NativeQAControl.COMMANDS and "camera_unframe" in wq.NativeQAControl.COMMANDS)

class ZoomBridge(_t22.SpotBridge):
    """Native zoom model: pinned by camera_frame, restored by camera_unframe."""
    def __init__(self, clock, *, refuse_frame=False, **kwargs):
        super().__init__(clock, **kwargs)
        self.refuse_frame, self.original = refuse_frame, (0.4, 0.4)
        self.state.update(zoom_valid=True, zoom_target=0.4, zoom_current=0.4, zoom_framed_by_qa=False)

    def request(self, command, **kwargs):
        if command == "camera_frame" and not self.refuse_frame:
            if not self.state["zoom_framed_by_qa"]: self.original = (self.state["zoom_target"], self.state["zoom_current"])
            self.state.update(zoom_target=1.0, zoom_current=1.0, zoom_framed_by_qa=True)
        reply = super().request(command, **kwargs)
        if command == "camera_frame" and self.refuse_frame:
            self.state.update(zoom_target=0.4, zoom_current=0.4, zoom_framed_by_qa=False)
            reply = dict(self.state, ok=False)
        if command == "camera_unframe":
            self.state.update(zoom_target=self.original[0], zoom_current=self.original[1], zoom_framed_by_qa=False)
            reply = dict(self.state)
        return reply

class CameraFramingActionTests(unittest.TestCase):
    def run_zoom(self, **bridge_kwargs):
        case, orig = _aq.ActionQAOffline(), wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig(*a, place_spot=True, pin_camera=True, **k)):
            return case.run_actions(bridge_factory=lambda clock: ZoomBridge(clock, **bridge_kwargs))

    def test_camera_framing_and_recheck_and_refusal(self):
        res, _, bridge = self.run_zoom()
        self.assertEqual("PASS", res["status"], res.get("reason"))
        for g in res["groups"]:
            if g["name"] in wq.CAMERA_JUDGED_GROUPS:
                self.assertEqual((1.0, 1.0), (g["camera_frame"]["zoom_target"], g["camera_frame"]["zoom_current"]), g["name"])
        self.assertIn("camera_frame_at_shot", next(g for g in res["groups"] if g["name"] == "third_person"))
        self.assertEqual((0.4, False, 1), (next(g for g in res["groups"] if g["name"] == "sheathe_first_person")["camera_unframed"]["zoom_target"], bridge.state["zoom_framed_by_qa"], bridge.calls.count("camera_unframe")))
        row, rechecked = next(g for g in res["groups"] if g["name"] == "jump_sprint"), [g for g in res["groups"] if g["name"] in wq.CAMERA_RECHECK_GROUPS]
        self.assertTrue("-recheck" in row["camera_extra_screenshot"]["path"] and bridge.calls.count("spot") == len(res["groups"]) + len(rechecked) and bridge.calls.count("camera_frame") >= len(wq.CAMERA_JUDGED_GROUPS) + len(rechecked))
        r_ref, _, _ = self.run_zoom(refuse_frame=True)
        self.assertEqual(("UNVERIFIED", "CAMERA_FRAME_UNVERIFIED"), (r_ref["status"], r_ref["reason"]))
        src = (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        import modops_vision
        self.assertTrue("place_spot=True, pin_camera=True)" in src and src.index('criterion="camera_framed_at_shot"') < src.index("get_capture(pending or start_capture(name))") and modops_vision.THRESHOLD == 0.80)

class TexGenDynDolodControlTests(unittest.TestCase):
    def test_texgen_dyndolod_lod_tools_and_uia_timeouts(self):
        flow = ag.ui_steps("texgen", "High", ["Tamriel"])
        ok, start = flow["setup_steps"][0], flow["start_steps"][0]
        self.assertTrue((ok["op"], ok["id"], ok["window"], ok["optional"]) == ("click", "btnOK", "Module Selection", True)
                        and (start["id"], start["name"], start["window"]) == ("Start", "Start", "TexGen Options") and ok["timeout"] >= 120 and start["timeout"] >= 600)
        uia.validate_spec({"process": "TexGenx64|TexGen64", "title_regex": "TexGen", "steps": [{"op": "wait_window"}] + flow["setup_steps"] + flow["start_steps"]})
        for preset in ("Medium", "High"):
            st = ag.ui_steps("dyndolod", preset, ["Tamriel"])["start_steps"][0]
            self.assertEqual((f"Button{preset}", preset, "DynDOLOD Wizard"), (st["id"], st["name"], st["window"]))
        for tool in ag.build_lod_tools(mock.Mock(), {"idle_wait_seconds": 0, "worldspaces": ["Tamriel"]}, {k: Path("C:/t") / f"{k}.exe" for k in ag.LOD_TOOL_ORDER}, Path("C:/w"), "Medium"):
            self.assertTrue(tool["ui_timeout_seconds"] >= 600 and tool["args"][0] == "-sse")
        seen = {}
        uia.UiaPowerShell(runner=lambda cmd, **kw: (seen.__setitem__("timeout", kw["timeout"]), mock.Mock(stdout='{"ok": true, "steps": []}'))[1]).run(
            {"process": "P", "timeout": 600, "steps": [{"op": "wait_window"}, {"op": "click", "name": "A", "timeout": 1800}]})
        self.assertTrue(seen["timeout"] >= 2400 and "$step.window" in uia.SCRIPT.read_text(encoding="utf-8-sig"))

REAL_ANALYSIS_ERRORS = ("2026-11-24 12:05:13.031 +08:00 [10] [ERR] Analysis failed for Unofficial Skyrim Modders Patch.esp\n"
                        "System.ArgumentException: String in Strings File format had unexpected length: 13 != 4\n"
                        "   at Mutagen.Bethesda.Plugins.Binary.Translations.StringBinaryTranslation.Parse(x)\n"
                        "2026-11-24 12:05:13.295 +08:00 [10] [ERR] Analysis failed for AlternatePerspective.esp\n"
                        "2026-11-24 12:05:13.330 +08:00 [19] [ERR] Analysis failed for AI Overhaul.esp\n")

class EasyNpcLogVerdictTests(FakeEasyNpc, unittest.TestCase):
    def test_plugin_analysis_errors_and_fatal_lines(self):
        self.assertIsNone(re.search(ag.EASYNPC_DEFAULTS["failure_regex"], REAL_ANALYSIS_ERRORS, re.M))
        self.assertEqual("CURRENT", self.run_easynpc(REAL_ANALYSIS_ERRORS + "2026-11-24 [INF] All tasks completed\n")["status"])
        for line in ("[ERR] Exception was not handled", "[ERR] Build failed", "[FTL] crash", "Task 'Pack' ended with status \"Faulted\""):
            with self.subTest(line=line):
                self.assertTrue(re.search(ag.EASYNPC_DEFAULTS["failure_regex"], "2026-11-24 [10] " + line, re.M))
        self.setUp()
        self.assertEqual("FAILED", self.run_easynpc(REAL_ANALYSIS_ERRORS + "2026-11-24 [09] [ERR] Exception was not handled\n")["status"])
