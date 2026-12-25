"""T43: camera yaw restored with a native line-of-sight guard; TexGen/DynDOLOD completion prompts."""
import hashlib, json, math, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import test_action_qa as _aq, test_t35_no_manual as _t35, test_t37_regress as _t37  # noqa: E402
import modops_autogen as ag, modops_gui_run as gr, modops_uia as uia, modops_worldqa as wq  # noqa: E402

ROWS = json.loads((Path(__file__).resolve().parent / "fixtures/t43-texgen-complete-ui-tree.json").read_text(encoding="utf-8"))
PROBE = "tool dialog: " + uia.task_dialog_text(ROWS)
CPP = ROOT / "tools/qa_coc/ModOpsQACoc.cpp"

class LosBridge(_t37.ZoomBridge):
    def __init__(self, clock, *, blocked_steps=0, los_available=True, **kw):
        super().__init__(clock, **kw)
        self.blocked_steps, self.los_available, self.turns = blocked_steps, los_available, 0

    def request(self, command, **kw):
        if command == "spot":
            self.turns = 0
        reply = super().request(command, **kw)
        if command == "yaw_step":
            self.turns, self.state["yaw"] = self.turns + 1, (self.state["yaw"] + 0.5235988) % (2 * math.pi)
            reply = dict(self.state, ok=True)
        if command == "camera_los" and self.los_available:
            c = self.turns >= self.blocked_steps
            reply = dict(self.state, ok=True, los_checked=True, los_head_clear=c, los_feet_clear=c, camera_x=1.0, camera_y=2.0, camera_z=3.0)
        return reply

class CameraYawAndGuardTests(unittest.TestCase):
    def run_los(self, **kw):
        orig = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig(*a, place_spot=True, pin_camera=True, **k)):
            return _aq.ActionQAOffline().run_actions(bridge_factory=lambda clock: LosBridge(clock, **kw))

    def test_spot_yaw_native_raycast_and_los_outcomes(self):
        self.assertAlmostEqual(math.pi / 2, wq.QA_SPOT["yaw"], places=5)
        self.assertEqual(set(wq.CAMERA_JUDGED_GROUPS), set(wq.CAMERA_RECHECK_GROUPS))
        src, pins = CPP.read_text(encoding="utf-8"), json.dumps(json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8")))
        self.assertTrue("kSpotYaw = 1.5707964f;" in src and "4.712389f" not in src and hashlib.sha256(CPP.read_bytes()).hexdigest() in pins
                        and hashlib.sha256((ROOT / "tools/qa_coc/dist/ModOpsQACoc.dll").read_bytes()).hexdigest() in pins
                        and all(n in src for n in ('command == "camera_los"', 'command == "yaw_step"', "RE::bhkPickData", "->PickObject(pick)", "RE::bhkWorld::GetWorldScale()",
                                                   "COL_LAYER::kLOS", "cameraRoot->world.translate", '"los_checked":{}', '"los_head_clear":{}', '"los_feet_clear":{}',
                                                   'command != "camera_los" && command != "yaw_step"'))
                        and {"camera_los", "yaw_step"} <= set(wq.NativeQAControl.COMMANDS))
        deps = Path(__import__("os").environ.get("MODOPS_COMMONLIB_RE", "__none__"))
        if deps.is_dir():
            bhk = (deps / "B/bhkWorld.h").read_text()
            self.assertTrue("virtual bool PickObject(bhkPickData& a_pickData)" in bhk and "static float GetWorldScale()" in bhk and "kLOS = kLineOfSight" in (deps / "C/CollisionLayers.h").read_text())
        r0, _, b0 = self.run_los(blocked_steps=0)
        tp = next(g for g in r0["groups"] if g["name"] == "third_person")
        self.assertTrue((r0["status"], b0.calls.count("yaw_step"), tp["camera_clear"]["third_person"]["clear"], tp["camera_clear"]["third_person"]["steps"]) == ("PASS", 0, True, 0) and "third_person-recheck" in tp["camera_clear"])
        r99, _, b99 = self.run_los(blocked_steps=99)
        ds = next(g for g in r99["groups"] if g["name"] == "draw_sword")
        rec = ds["camera_clear"]["draw_sword"]
        self.assertTrue((r99["status"], b99.calls.count("yaw_step"), rec["clear"], rec["steps"], len(rec["attempts"])) == ("PASS", 0, False, 0, 1) and "screenshot" in ds)
        self.assertAlmostEqual(wq.QA_SPOT["yaw"], rec["chosen_yaw"], places=5)
        ru, _, bu = self.run_los(los_available=False)
        self.assertEqual(("PASS", 0, True), (ru["status"], bu.calls.count("yaw_step"), next(g for g in ru["groups"] if g["name"] == "draw_sword")["camera_clear"]["draw_sword"]["unavailable"]))

class CompletionDialogTests(unittest.TestCase):
    def tool(self, key="texgen", **extra):
        return {"label": key, "exe": key + ".exe", "args": [], "process": key, "title_regex": key, "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": "log.txt", "success_regex": r"Done", "failure_regex": r"fatal",
                "timeout_seconds": 3600, "completion_dialog": gr.COMPLETION_DIALOGS[key], **extra}

    def run_tool(self, tool, logs, *, probe_text=PROBE, from_poll=2):
        class Driver(_t35.FakeUia):
            dialogs = 0
            def dialog(self, spec):
                self.dialogs += 1
                return probe_text if self.dialogs >= from_poll else ""
        driver = Driver()
        hooks = _t35.make_hooks(_t35.FakeClock(), logs=logs, uia_driver=driver)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        try:
            return gr.run_gui_tool(hooks, tool, evidence_path=Path(folder.name) / "e.json"), driver, hooks
        except gr.AutogenError as exc:
            return exc, driver, hooks

    clicks = lambda self, driver: [s["name"] for spec in driver.specs for s in spec["steps"] if s["op"] == "click"]

    def test_button_selection_uia_contracts_and_gui_flows(self):
        self.assertTrue(PROBE.startswith("tool dialog: TexGen: Exit TexGen, zip and exit, check log or restart?") and "[buttons: Exit TexGen, Zip and Exit, Check log, Restart, Close]" in PROBE)
        run29 = "tool dialog: Elapsed Time: 02:22, Total Elapsed Time: 02:22: Exit TexGen, zip and exit, check log or restart? The zip option will only pack the relevant files [buttons: Exit TexGen, Zip and Exit, Check log, Restart]"
        self.assertEqual(("Exit TexGen", "", "Exit TexGen", "", "Exit DynDOLOD"),
                         (gr.completion_button(self.tool(), PROBE), gr.completion_button(self.tool(), PROBE.replace("[buttons: Exit TexGen, ", "[buttons: ")),
                          gr.completion_button(self.tool(), run29), gr.completion_button(self.tool(), run29.split(" [buttons: ")[0]),
                          gr.completion_button(self.tool("dyndolod"), run29.replace("TexGen", "DynDOLOD", 3).replace("Zip and Exit, ", ""))))
        ps1 = (ROOT / "tools/uia/Drive-Window.ps1").read_text(encoding="utf-8-sig")
        self.assertTrue('" [buttons: "' in ps1[ps1.index("function Get-ErrorPaneText"):ps1.index("function Use-Pattern")] and "if ($label -ne [string]$spec.error_pane)" in ps1)
        found = "tool dialog: TexGen: Found stitched object LOD textures from earlier TexGen generation installed in game folder. [buttons: Ignore, Exit TexGen]"
        self.assertTrue(all(gr.completion_button(t, p) == "" for t, p in ((self.tool(), found), (self.tool(), ""), ({"label": "x"}, PROBE))))
        for txt, want in (("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? | zip option [buttons: Save and Exit, Save, Zip and Exit, Check log, Restart, Close]", "Save and Exit"),
                          ("tool dialog: DynDOLOD: Exit DynDOLOD, check log or restart? [buttons: Exit DynDOLOD, Check log, Restart]", "Exit DynDOLOD"),
                          ("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? [buttons: Save, Zip and Exit, Check log, Restart]", "")):
            self.assertEqual(want, gr.completion_button(self.tool("dyndolod"), txt))
        ev, drv, _ = self.run_tool(self.tool(), {"log.txt": "working\n"})
        self.assertTrue(isinstance(ev, gr.AutogenError) and "TOOL_DIALOG" in str(ev) and self.clicks(drv) == ["Start"])
        ev2, drv2, hk2 = self.run_tool(self.tool(), {"log.txt": "Done\n"}, from_poll=1)
        self.assertEqual(("SUCCESS", "Exit TexGen", ["Start", "Exit TexGen"], []), (ev2["status"], ev2["completion_dialog"]["clicked"], self.clicks(drv2), hk2.terminated))
        reads, drv3 = {"n": 0}, type("AlwaysProbe", (_t35.FakeUia,), {"dialog": lambda self, spec: PROBE})()
        hk3 = _t35.make_hooks(_t35.FakeClock(), uia_driver=drv3)
        hk3.read_text = lambda _: reads.__setitem__("n", reads["n"] + 1) or ("working\n" if reads["n"] <= 2 else "Done\n")
        with tempfile.TemporaryDirectory() as fd:
            ev3 = gr.run_gui_tool(hk3, self.tool(), evidence_path=Path(fd) / "e.json")
        self.assertEqual(("SUCCESS", ["Start", "Exit TexGen"]), (ev3["status"], self.clicks(drv3)))
        ev_fail, drv_f, _ = self.run_tool(self.tool(), {"log.txt": "fatal: out of memory\n"})
        self.assertTrue(isinstance(ev_fail, gr.AutogenError) and "Exit TexGen" not in self.clicks(drv_f))
        with tempfile.TemporaryDirectory() as out:
            r_emp, d_emp, _ = self.run_tool(self.tool(completion_ready=lambda: any(Path(out).iterdir())), {})
            self.assertTrue(isinstance(r_emp, gr.AutogenError) and self.clicks(d_emp) == ["Start"])
            (Path(out) / "textures").mkdir()
            (Path(out) / "textures/a.dds").write_bytes(b"x")
            r_rdy, d_rdy, _ = self.run_tool(self.tool(completion_ready=lambda: any(Path(out).iterdir())), {})
            self.assertEqual(("SUCCESS", ["Start", "Exit TexGen"]), (r_rdy["status"], self.clicks(d_rdy)))
        _, d_ok, _ = self.run_tool(self.tool(), {"log.txt": "Done\n"}, probe_text=found)
        r_oth, d_oth, _ = self.run_tool(self.tool(), {"log.txt": "working\n"}, probe_text=found)
        self.assertTrue(self.clicks(d_ok) == ["Start", "Exit"] and isinstance(r_oth, gr.AutogenError) and "TOOL_DIALOG" in str(r_oth) and self.clicks(d_oth) == ["Start"])
        dyn_done = "tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? | zip [buttons: Save and Exit, Save, Zip and Exit, Check log, Restart, Close]"
        r_dd, d_dd, _ = self.run_tool(self.tool("dyndolod"), {"log.txt": "Done\n"}, probe_text=dyn_done, from_poll=1)
        dyn_save = "tool dialog: Elapsed Time: 00:03: Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log? | zip [buttons: Save and Exit, Save, Zip and Exit, Exit DynDOLOD, Check log, Close]"
        r_ds, d_ds, _ = self.run_tool(self.tool("dyndolod", error_pane="Exit DynDOLOD"), {"log.txt": ""}, probe_text=dyn_save, from_poll=1)
        self.assertEqual((("SUCCESS", ["Start", "Save and Exit"]), ("SUCCESS", ["Start", "Save and Exit"], "Exit DynDOLOD", False)),
                         ((r_dd["status"], self.clicks(d_dd)), (r_ds["status"], self.clicks(d_ds), d_ds.specs[0].get("error_pane"), "error_pane" in d_ds.specs[1])))
        for bad_log in ("fatal: boom\n", "working\n"):
            rf, df, _ = self.run_tool(self.tool("dyndolod"), {"log.txt": bad_log}, probe_text=dyn_save, from_poll=1)
            self.assertTrue(isinstance(rf, gr.AutogenError) and "Save and Exit" not in self.clicks(df))
        with self.assertRaisesRegex(gr.AutogenError, "LOG_ERROR"):
            gr.check_final_log(_t35.make_hooks(_t35.FakeClock(), logs={"log.txt": "ok\nfatal: late\n"}), self.tool("dyndolod", final_log={"required": [], "errors": r"NOPE"}))
        tools = {t["key"]: t for t in ag.build_lod_tools(type("Ctx", (), {})(), {"enabled": True}, {k: Path("E:/tools") / f"{k}.exe" for k in ("texgen", "xlodgen", "dyndolod")}, Path("E:/work"), "High")}
        self.assertEqual((gr.COMPLETION_DIALOGS["texgen"], gr.COMPLETION_DIALOGS["dyndolod"], Path("E:/tools/TexGen_Output"), Path("E:/tools/DynDOLOD_Output"), 300),
                         (tools["texgen"]["completion_dialog"], tools["dyndolod"]["completion_dialog"], tools["texgen"]["native_output_dir"], tools["dyndolod"]["native_output_dir"], tools["dyndolod"]["exit_wait_seconds"]))
        self.assertTrue("xlodgen" not in gr.COMPLETION_DIALOGS and "completion_dialog" not in tools["xlodgen"] and "native_output_dir" not in tools["xlodgen"]
                        and tools["xlodgen"]["args"][-2:] == ["-autoload", "-autoexit"] and tools["xlodgen"]["worlds"] == ag.DEFAULT_WORLDSPACES
                        and isinstance(self.run_tool(tools["xlodgen"], {"log.txt": "working\n"}, probe_text="tool dialog: xLODGen: Something [buttons: OK]")[0], gr.AutogenError))
        lines = ["[09:04] DynDOLOD plugins generated successfully"] + [f"[09:04] LODGenx64Win10.exe generated object LOD for {w} successfully" for w in ag.DEFAULT_WORLDSPACES]
        self.assertEqual(len(lines), len(gr.check_final_log(_t35.make_hooks(_t35.FakeClock(), logs={tools["dyndolod"]["log_path"]: "\n".join(lines) + "\n"}), tools["dyndolod"])))
        with self.assertRaisesRegex(gr.AutogenError, "LOG_INCOMPLETE: dyndolod: .*DLC01FalmerValley"):
            gr.check_final_log(_t35.make_hooks(_t35.FakeClock(), logs={tools["dyndolod"]["log_path"]: "\n".join(lines[:-1]) + "\n"}), tools["dyndolod"])
        with tempfile.TemporaryDirectory() as fd:
            rt = Path(fd)
            t_out = {"output_dir": rt / "work/texgen", "native_output_dir": rt / "TexGen_Output"}
            t_out["output_dir"].mkdir(parents=True)
            self.assertEqual(t_out["output_dir"], ag.produced_output_dir(t_out))
            (rt / "TexGen_Output/textures").mkdir(parents=True)
            (rt / "TexGen_Output/textures/a.dds").write_bytes(b"x")
            self.assertEqual(rt / "TexGen_Output", ag.produced_output_dir(t_out))
            (t_out["output_dir"] / "b.dds").write_bytes(b"y")
            self.assertEqual(t_out["output_dir"], ag.produced_output_dir(t_out))
