"""A1: TexGen/DynDOLOD success lines, stale-log isolation and the post-verify LOD trigger."""
import contextlib, io, json, re, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops, modops_autogen as ag, modops_gui_run as gr, test_t35_no_manual as _t35, test_t43_camera_los_texgen_complete as _t43  # noqa: E402

TAIL = (Path(__file__).resolve().parent / "fixtures" / "a1-texgen-log-tail.txt").read_text(encoding="utf-8")

class SuccessLineAndTriggerTests(unittest.TestCase):
    def test_regexes_and_lod_triggers(self):
        tx, dy = ag.DEFAULT_TOOLS["texgen"]["success_regex"], ag.DEFAULT_TOOLS["dyndolod"]["success_regex"]
        self.assertTrue("TexGen completed successfully" in TAIL and re.search(tx, TAIL, re.M) and re.search(dy, "[03:10] DynDOLOD completed successfully\n", re.M))
        self.assertIsNone(re.search(tx, "[01:06] Waiting for Texconv\nDone\n", re.M) or re.search(ag.DEFAULT_TOOLS["texgen"]["failure_regex"], TAIL, re.M) or re.search(dy, TAIL, re.M))
        mk = lambda s=None, closed=True: types.SimpleNamespace(_go_report={"mode": "VERIFY", "game_closed": closed}, local_settings=s or {})
        c_false = mk({"lod_after_verify": False})
        self.assertTrue((modops._lod_after_verify_due(mk(), 0), modops._lod_after_verify_due(c_false, 0)) == (True, False)
                        and "lod_after_verify" in modops._lod_skip_reason(c_false, 0) and "passed VERIFY" in modops._lod_skip_reason(mk(), 1) and "not proven closed" in modops._lod_skip_reason(mk(closed=None), 0))
        with tempfile.TemporaryDirectory() as folder:
            profile, out = Path(folder), io.StringIO()
            (cat := profile / "cat.json").write_text(json.dumps({"lod_generation": {"automation": {"enabled": True}}}), encoding="utf-8")
            ctx = types.SimpleNamespace(dry=False, catalogue=cat, profile_dir=profile)
            res = {"status": "CURRENT", "tools": {"xlodgen": {"status": "PRESERVED_PREBUILT", "reason": "XEDIT_NO_TERRAIN_LOD", "mod": "xLODGen Terrain Output"}}}
            with mock.patch("modops_autogen.autogen_lod", return_value=res), mock.patch("modops_autogen.default_hooks"), \
                 mock.patch("modops_autogen.lod_chain_state", return_value={"complete": False, "present": []}), mock.patch("modops_autogen.disable_partial_lod_chain", return_value=[]), \
                 mock.patch("modops_worldqa.restore_stale_overrides"), mock.patch.object(modops, "hide_stale_generator_copies") as hide, \
                 mock.patch("modops_stability.hardware_report", return_value={}), contextlib.redirect_stdout(out):
                modops.run_lod_chain(ctx, [])
            hide.assert_called_once_with(ctx)
        self.assertIn("[lod] xlodgen: PRESERVED_PREBUILT (XEDIT_NO_TERRAIN_LOD)", out.getvalue())

class RealDialogTests(unittest.TestCase):
    tool = lambda self, log_path, key="texgen": {"label": key, "exe": key + ".exe", "args": [], "process": key, "title_regex": key, "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
                                                 "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": str(log_path), "success_regex": ag.DEFAULT_TOOLS[key]["success_regex"],
                                                 "failure_regex": ag.DEFAULT_TOOLS[key]["failure_regex"], "timeout_seconds": 3600, "completion_dialog": gr.COMPLETION_DIALOGS[key]}

    def run_tool(self, tool, *, write_on_launch=None):
        clock, driver = _t35.FakeClock(), type("Driver", (_t35.FakeUia,), {"dialog": lambda self, spec: _t43.PROBE})()
        hooks = _t35.make_hooks(clock, uia_driver=driver)
        hooks.read_text = lambda p: Path(p).read_text(encoding="utf-8") if Path(p).is_file() else ""
        inner = hooks.launch
        hooks.launch = lambda exe, args: (Path(tool["log_path"]).write_text(write_on_launch, encoding="utf-8") if write_on_launch is not None else None, inner(exe, args) if inner else _t35.FakeProc(clock=clock))[-1]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        try: return gr.run_gui_tool(hooks, tool, evidence_path=Path(folder.name) / "e.json"), driver
        except gr.AutogenError as exc: return exc, driver

    clicks = staticmethod(lambda driver: [s["name"] for spec in driver.specs for s in spec["steps"] if s["op"] == "click"])

    def test_dialog_and_log_aside_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            ev, drv = self.run_tool(self.tool(Path(folder) / "TexGen_SSE_log.txt"), write_on_launch=TAIL)
        self.assertEqual(("SUCCESS", ["Start", "Exit TexGen"]), (ev["status"], self.clicks(drv)))
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            log.write_text(TAIL, encoding="utf-8")
            ev, drv = self.run_tool(self.tool(log))
            self.assertEqual((True, True, ["Start"], False, ["TexGen_SSE_log.prev.txt"]), (isinstance(ev, gr.AutogenError), "TOOL_DIALOG" in str(ev), self.clicks(drv), log.exists(), sorted(p.name for p in Path(folder).iterdir())))
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            log.write_text(TAIL, encoding="utf-8")
            with mock.patch("modops_gui_run.os.replace", side_effect=PermissionError("locked")):
                with self.assertRaises(gr.AutogenError) as caught: gr.set_aside_old_log(log)
                ev2, drv2 = self.run_tool(self.tool(log))
            self.assertTrue("LOG_NOT_SET_ASIDE" in str(caught.exception) and log.exists() and "LOG_NOT_SET_ASIDE" in str(ev2) and self.clicks(drv2) == [])
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "TexGen_SSE_log.txt"
            (Path(folder) / "TexGen_SSE_log.prev-123.txt").write_text("legacy", encoding="utf-8")
            for text in ("first\n", "second\n"):
                log.write_text(text, encoding="utf-8")
                gr.set_aside_old_log(log)
            self.assertEqual((["TexGen_SSE_log.prev.txt"], "second\n"), (sorted(p.name for p in Path(folder).iterdir()), (Path(folder) / "TexGen_SSE_log.prev.txt").read_text(encoding="utf-8")))
        with tempfile.TemporaryDirectory() as folder:
            log, old = Path(folder) / "TexGen_SSE_log.txt", Path(folder) / "TexGen_SSE_log.prev-123.txt"
            old.write_text("legacy", encoding="utf-8")
            log.write_text("current\n", encoding="utf-8")
            with mock.patch.object(Path, "unlink", side_effect=PermissionError("locked")): aside = gr.set_aside_old_log(log)
            self.assertEqual((str(Path(folder) / "TexGen_SSE_log.prev.txt"), False, "current\n", True), (aside, log.exists(), Path(aside).read_text(encoding="utf-8"), old.exists()))
        self.assertEqual(("", "", ""), (gr.set_aside_old_log("no-such-dir/none.txt"), gr.set_aside_old_log(lambda: "x"), gr.set_aside_old_log(None)))

if __name__ == "__main__":
    unittest.main()
