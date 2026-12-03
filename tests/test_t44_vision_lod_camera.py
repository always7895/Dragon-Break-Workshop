"""T44: Vision backend resilience, MCM low-conf step, pine fringe camera, and LOD autogen."""
from __future__ import annotations
import json, math, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_action_qa as _aq, test_t20_ui_flow as _flow, test_t35_no_manual as _t35, test_t37_regress as _t37  # noqa: E402
import modops_autogen as ag, modops_gui_run as gr, modops_models as models, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq  # noqa: E402

class VisionResilienceTests(unittest.TestCase):
    def setUp(self):
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.img, self.choices = Path(self.temp.name) / "shot.png", {"a": "Choice A", "b": "Choice B"}
        self.img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)

    def test_claude_stream_quota_circuit_breaker_and_low_conf_fallthrough(self):
        ndjson = b'{"type":"system","subtype":"init"}\n{"type":"assistant","message":{"content":[{"type":"text","text":"hi"}]}}\n{"type":"result","is_error":true,"result":"You\'ve hit your limit \xc2\xb7 resets 2pm (UTC)"}\n'
        self.assertEqual(("QUOTA_EXHAUSTED", "RATE_LIMITED", None, "QUOTA_EXHAUSTED"),
                         (models._claude_stdout_failure(ndjson), models._claude_stdout_failure(b'{"type":"result","is_error":true,"result":"429 too many requests"}\n'),
                          models._claude_stdout_failure(b'{"type":"assistant","message":{"content":"hit your limit"}}\n{"type":"result","is_error":false,"result":"{}"}\n'),
                          models._stderr_failure(b"Error: You've hit your limit - resets 9pm")))
        listing = {"backends": [{"name": "claude-cli", "status": "AVAILABLE"}, {"name": "systemone", "status": "AVAILABLE"}], "jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "systemone"}]}}
        spawns = []
        with mock.patch.object(vision, "_stable_native_executable", return_value="claude.exe"), \
             mock.patch.object(models, "_process", side_effect=lambda argv, **kw: spawns.append(list(argv)) or {"status": "ERROR", "reason": "NONZERO_EXIT", "code": 1, "stderr": b"", "stdout": b'{"type":"result","is_error":true,"result":"You\'ve hit your limit - resets 2pm"}\n'}), \
             mock.patch.object(vision, "_systemone", return_value={"ok": True, "answer": {"choice": "a", "confidence": 0.91, "reason": "ok", "probabilities": {"a": 0.91, "b": 0.09}}}):
            r1 = vision.judge(self.img, "Pick?", self.choices, "a", listing=listing, client_factory=lambda: object())
            r2 = vision.judge(self.img, "Pick?", self.choices, "a", listing=listing, client_factory=lambda: object())
        self.assertTrue((r1["status"], r2["status"], len(spawns), r2["attempts"][0]["reason"]) == ("PASS", "PASS", 1, "CIRCUIT_OPEN") and "claude-cli" in vision._TRIPPED_BACKENDS)
        vision.reset_tripped_backends()
        self.assertEqual({}, vision._TRIPPED_BACKENDS)
        l_ft = {"backends": [{"name": "systemone", "status": "AVAILABLE"}, {"name": "agy", "status": "AVAILABLE"}], "jobs": {"vision": [{"backend": "systemone"}, {"backend": "agy", "model": "gemini-3.8-flash-low"}]}}
        calls = []
        res = vision.judge(self.img, "Q?", self.choices, "a", listing=l_ft, invoke=lambda b, m, *_: calls.append((b, m)) or (
            {"ok": True, "answer": {"choice": "a", "confidence": 0.72, "reason": "uncertain", "probabilities": {"a": 0.72, "b": 0.28}}} if b == "systemone" else {"ok": True, "answer": {"choice": "a", "confidence": 0.94, "reason": "clear"}}))
        res2 = vision.judge(self.img, "Q?", self.choices, "a", listing=l_ft, invoke=lambda b, *_: (
            {"ok": True, "answer": {"choice": "a", "confidence": 0.72, "reason": "low1", "probabilities": {"a": 0.72, "b": 0.28}}} if b == "systemone" else {"ok": True, "answer": {"choice": "a", "confidence": 0.61, "reason": "low2"}}))
        self.assertEqual((("PASS", "agy", [("systemone", "LemonDecider-v3"), ("agy", "gemini-3.8-flash-low")]), ("UNVERIFIED", "VISION_LOW_CONFIDENCE", "systemone")),
                         ((res["status"], res["backend"], calls), (res2["status"], res2["reason"], res2["backend"])))

    def test_agy_vision_model_fallback_and_stream_canary(self):
        self.assertEqual(("gemini-4-hydrogen-low", "none", ["gemini-4-hydrogen-medium"]),
                         (models.DEFAULT_MODELS["agy"], models.DEFAULT_ORDERS["vision"][-1], [x["model"] for x in models.DEFAULT_ORDERS["vision"] if isinstance(x, dict) and x.get("backend") == "agy"]))
        seen = {}
        fake_proc = lambda argv, **kw: (seen.update(argv=list(argv), extra_files=kw.get("extra_files"), files=sorted(p.name for p in Path(kw["directory"]).iterdir())),
                                        {"status": "OK", "reason": "", "code": 0, "stderr": b"", "stdout": json.dumps({"status": "SUCCESS", "structured_output": {"choice": "a", "confidence": 0.96, "reason": "clear image"}, "response": '{"choice":"a","confidence":0.96,"reason":"clear image"}'}).encode("utf-8")})[1]
        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), mock.patch.object(models, "_process", side_effect=fake_proc):
            out = vision._llm_result("agy", "gemini-4-hydrogen-low", self.img.read_bytes(), "image/png", vision._prompt("Pick?", self.choices), timeout=20)
        self.assertTrue((out["ok"], out["answer"]["choice"], seen["extra_files"]) == (True, "a", {"frame.png": self.img.read_bytes()}) and "frame.png" in seen["files"]
                        and all(f in seen["argv"] for f in ("--settings", "--sandbox", "--disable-slash-commands", "--output-format")) and "--mode" not in seen["argv"])
        self.assertEqual(("json", "gemini-4-hydrogen-low"), (seen["argv"][seen["argv"].index("--output-format") + 1], seen["argv"][seen["argv"].index("--model") + 1]))
        avail, picked = ["gemini-4-carbon-high", "gemini-4-hydrogen-medium", "gemini-4-neon-low"], []
        for req, exp in (("gemini-4-hydrogen-medium", "gemini-4-hydrogen-medium"), ("gemini-3.8-flash-medium", "gemini-4-hydrogen-medium"),
                         ("gemini-3.8-flash-high", "gemini-4-carbon-high"), ("gemini-4-hydrogen-low", "gemini-4-neon-low")):
            self.assertEqual(exp, models._pick_agy_model(req, avail))
        o_pick = vision.judge(self.img, "Q?", self.choices, "a", listing={"backends": [{"name": "agy", "status": "AVAILABLE", "models": avail}], "jobs": {"vision": [{"backend": "agy", "model": "gemini-3.8-flash-medium"}, {"backend": "none"}]}},
                              invoke=lambda b, m, *a: picked.append((b, m)) or {"ok": True, "answer": {"choice": "a", "confidence": 0.95, "reason": "ok"}})
        self.assertEqual(("PASS", [("agy", "gemini-4-hydrogen-medium")]), (o_pick["status"], picked))
        prof = Path(self.temp.name) / "profile"
        stream_denied = "\n".join([json.dumps({"event": "init", "init": {"model": "gemini-3.8-flash-low"}}),
                                   *(json.dumps({"event": "step_update", "step_update": {"step_type": "tool", "tool_name": t, "state": "ERROR", "tool_info": {"error": {"type": "TOOL_ERROR", "message": f"permission check failed for {m}"}}}})
                                     for t, m in (("write_file", "write_file"), ("run_command", "command"))),
                                   json.dumps({"event": "result", "result": {"status": "SUCCESS", "structured_output": {"isolated": True}, "response": '{"isolated":true}'}})]).encode("utf-8")
        good = {"status": "OK", "stdout": stream_denied, "stderr": b"", "code": 0, "reason": "", "child_processes_observed": 12, "child_observation_method": "windows-job-total-processes"}
        rec = models.agy_isolation_canary(prof, runner=lambda *a, **kw: good, version="1.5.16")
        self.assertEqual(("PASS", "AGY_STREAM_TOOL_PERMISSION_DENIED", True), (rec["status"], rec["denial_evidence"], models._agy_verified(prof, version="1.5.16")))
        rec_bad = models.agy_isolation_canary(prof, runner=lambda *a, **kw: dict(good, stdout=stream_denied.replace(b'"state": "ERROR"', b'"state": "DONE"', 1)), version="1.5.16")
        self.assertEqual(("UNSAFE_TOOLS", False), (rec_bad["status"], models._agy_verified(prof, version="1.5.16")))

    def test_bare_pc_deterministic_verify_fallback_is_fail_closed(self):
        import copy, functools
        absent = lambda name, status="UNAVAILABLE", reason="NOT_INSTALLED": {"name": name, "status": status, "reason": reason, "models": []}
        bare = {"backends": [absent("claude-cli"), absent("agy")], "jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "agy", "model": "gemini-4-hydrogen-medium"}, {"backend": "none"}, {"backend": "agy"}]}}
        judge, frame = functools.partial(vision.judge, listing=bare), {"path": str(self.img)}
        mm, cam = ui.ui_verdict(frame, "main_menu", judge=judge), ui.camera_group_verdict({"screenshot": frame}, judge=judge, gating=True)
        self.assertTrue(mm["reason"].startswith("VISION_NO_VERIFIED_BACKEND:claude-cli=UNAVAILABLE,agy=UNAVAILABLE") and cam["status"] == "UNVERIFIED")
        checks = [{"name": n, "status": "UNVERIFIED", "verdict": mm, "screenshot": str(self.img)} for n in sorted(ui.MENU_PHASE_REQUIRED)] + [{"name": n + "_closed", "status": "PASS"} for n in sorted(ui.MENU_PHASE_REQUIRED - {"tween"})]
        checks += [{"name": n, "status": "UNVERIFIED", "reason": "MCM_NAVIGATION_UNVERIFIED", "screenshot": None} for n in ("mcm_list", "mcm_page")] + [{"name": "mcm-navigation_closed", "status": "PASS"}]
        nav = [{"step": "skills", "verdict": judge(self.img, "Q?", self.choices, "a")}, {"step": 0, "verdict": judge(self.img, "Q?", self.choices, "a")}]
        res = {k: {"status": "PASS"} for k in ("actions", "extra_actions", "combat_qa", "perf", "face_discoloration_fix", "save_check")}
        res.update(main_menu_qa=mm, camera_qa={ui.CAMERA_GATING_GROUP: cam}, ui_qa={"status": "UNVERIFIED", "reason": "UI_SCREEN_OR_NATIVE_UNVERIFIED", "phase": "all", "checks": checks, "navigation": nav})
        self.assertEqual("DETERMINISTIC_NO_BACKEND", wq.deterministic_vision_fallback(res, bare))
        quota = dict(mm, attempts=[{"backend": "claude-cli", "status": "UNVERIFIED", "reason": "QUOTA_EXHAUSTED"}])
        def edit(path, value):
            out = node = copy.deepcopy(res)
            for key in path[:-1]: node = node[key]
            node[path[-1]] = value
            return out
        cases = {"agy installed, canary missing": (res, dict(bare, backends=[absent("claude-cli"), absent("agy", "UNSAFE_TOOLS", "AGY_CANARY_NOT_VERIFIED")])),
                 "agy installed, light probe": (res, dict(bare, backends=[absent("claude-cli"), absent("agy", reason="INSTALLED_NOT_PROBED")])),
                 "detect failed": (res, dict(bare, error="DETECT_OSError")), "empty listing": (res, {}),
                 "backend unknown to listing": (res, dict(bare, backends=[absent("claude-cli")])),
                 "camera deadline": (edit(("camera_qa", ui.CAMERA_GATING_GROUP), {"status": "UNVERIFIED", "reason": "JUDGE_NATIVE_SESSION_DEADLINE:third_person"}), bare),
                 "quota attempt": (edit(("main_menu_qa",), quota), bare), "circuit open": (edit(("main_menu_qa", "attempts"), [{"backend": "agy", "status": "UNAVAILABLE", "reason": "CIRCUIT_OPEN"}]), bare),
                 "low confidence": (edit(("main_menu_qa", "reason"), "VISION_LOW_CONFIDENCE"), bare), "wrong choice": (edit(("main_menu_qa",), dict(mm, status="FAIL")), bare),
                 "screenshot gone": (edit(("main_menu_qa", "screenshot"), str(self.img) + ".missing"), bare),
                 "menu close unverified": (edit(("ui_qa", "checks", len(ui.MENU_PHASE_REQUIRED)), {"name": "book_closed", "status": "UNVERIFIED"}), bare),
                 "native tween failure": (edit(("ui_qa", "checks", sorted(ui.MENU_PHASE_REQUIRED).index("tween")), {"name": "tween", "status": "UNVERIFIED", "reason": "TWEEN_MENU_NOT_OPEN_NATIVE"}), bare),
                 "navigation timeout": (edit(("ui_qa", "navigation", 1, "verdict"), {"status": "UNVERIFIED", "reason": "JUDGE_UI_BUDGET_EXCEEDED"}), bare),
                 "mcm phase skipped": (edit(("ui_qa", "phase"), "menus"), bare), "ui exception": (edit(("ui_qa", "reason"), "TimeoutError:UI_TIME_BUDGET"), bare),
                 "perf failed": (edit(("perf", "status"), "FAIL"), bare), "extra actions failed": (edit(("extra_actions", "status"), "UNVERIFIED"), bare),
                 "save check failed": (edit(("save_check", "status"), "UNVERIFIED"), bare), "combat smoke": (edit(("combat_qa", "status"), "SKIPPED_SMOKE"), bare)}
        self.assertEqual({}, {name: got for name, (r, lst) in cases.items() if (got := wq.deterministic_vision_fallback(r, lst)) is not None})
        self.assertIsNone(wq.deterministic_vision_fallback(res, bare, smoke=True))
        src = Path(wq.__file__).read_text(encoding="utf-8")
        self.assertIn('deterministic_vision_fallback(res, getattr(judge_frame, "keywords", {}).get("listing"), smoke=smoke)', src)
        self.assertLess(src.index('res["vision_mode"] = vision_mode'), src.index("if visits_due(visual_checks, smoke, screenshots, res[\"status\"]):"))

class McmAndPineCameraTests(unittest.TestCase):
    def test_mcm_low_confidence_navigation(self):
        sender, native, attempts = _flow.FakeSender(), _flow.FakeNative(), {"n": 0}
        sender.native = native
        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected":
                native.mcm_mode = True
            if "mcm-mod-select-" in path:
                attempts["n"] += 1
                return {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": "mod_unselected", "confidence": 0.7853}} if attempts["n"] == 1 else {"status": "PASS", "reason": "VISION_EXPECTED", "answer": {"choice": "mod_selected", "confidence": 0.92}}
            return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": 0.95}}
        res = ui.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png"}, judge=judge, health_check=lambda: False, phase="mcm", sleep=lambda _: None)
        self.assertTrue((res["status"], attempts["n"], sender.keys.count("Enter")) == ("PASS", 2, 2) and sender.keys.count("Down") >= 1)
        for raw_choice in ("error", "wrong"):
            s, n, att = _flow.FakeSender(), _flow.FakeNative(), {"n": 0}
            s.native = n
            def j_err(path, prompt, choices, expected, raw_choice=raw_choice, n=n, att=att, **kw):
                if expected == "mcm_selected":
                    n.mcm_mode = True
                if "mcm-mod-select-" in path:
                    att["n"] += 1
                    return {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE", "answer": {"choice": raw_choice, "confidence": 0.55}}
                return {"status": "PASS", "backend": "fake", "answer": {"choice": expected, "confidence": 0.95}}
            r = ui.run_ui_checks(s, n, lambda l: {"path": f"fake/{l}.png"}, judge=j_err, health_check=lambda: False, phase="mcm", sleep=lambda _: None)
            self.assertEqual(("UNVERIFIED", 1, 1), (r["status"], att["n"], s.keys.count("Enter")))

    def test_combat_pocket_is_flagged_report_only_and_never_turns_the_player(self):
        class PocketBridge(_t37.ZoomBridge):
            turns = 0
            def request(self, cmd, **kw):
                if cmd == "spot":
                    self.turns = 0
                reply = super().request(cmd, **kw)
                if cmd == "yaw_step":
                    self.turns, self.state["yaw"] = self.turns + 1, (self.state["yaw"] + 0.5235988) % (2 * math.pi)
                    reply = dict(self.state, ok=True)
                if cmd == "camera_los":
                    drawn = self.state.get("weapon_drawn") is True
                    cx, cy, cz = (17750.0, -47085.0, 24.0) if drawn and self.turns == 0 else ((18114.47, -46891.30, 24.0) if drawn else (17850.0, -47085.0, 24.0))
                    reply = dict(self.state, ok=True, los_checked=True, los_head_clear=True, los_feet_clear=True, camera_x=cx, camera_y=cy, camera_z=cz)
                return reply
        orig = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig(*a, place_spot=True, pin_camera=True, **k)):
            res, _, bridge = _aq.ActionQAOffline().run_actions(bridge_factory=lambda clock: PocketBridge(clock))
        by_n = {g["name"]: g for g in res["groups"]}
        tp = by_n["third_person"]["camera_clear"]["third_person"]
        self.assertTrue((res["status"], bridge.turns) == ("PASS", 0) and tp["clear"] and tp["steps"] == 0 and "foliage_fringe" not in tp["attempts"][0])
        for name in ("draw_sword", "light_attacks", "power_attack", "block", "flames"):
            for tag in (name, name + "-recheck"):
                r = by_n[name]["camera_clear"][tag]
                self.assertTrue(not r["clear"] and r["steps"] == 0 and len(r["attempts"]) == 1 and r["attempts"][0].get("foliage_fringe"))

class LodAutogenT44Tests(unittest.TestCase):
    def setUp(self):
        self.case = type("Case", (_t35.LodAutomationTests,), {"runTest": lambda self: None})()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def _xedit_no_terrain(self, ctx):
        exe = Path(ctx.tools) / "xEdit/SSEEdit64.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"SSEEdit TfrmLODGen cbObjectsLOD cbTreesLOD")
        return exe

    def test_xlodgen_capability_preservation_and_incomplete_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            for fn, raw, exp in (("SSEEdit.exe", b"hdr TfrmLODGen cbObjectsLOD cbTreesLOD end", False), ("xLODGen.exe", b"hdr TfrmLODGen cbObjectsLOD cbTerrain end", True), ("stub.exe", b"xedit", True)):
                (Path(tmp) / fn).write_bytes(raw)
                self.assertEqual(exp, ag.xlodgen_supports_terrain(Path(tmp) / fn))
        self.case.tools_installed()
        (self.case.profile / "modlist.txt").write_text("+Lux\n+xLODGen Terrain Output - E113\n+DynDOLOD Output\n", encoding="utf-8")
        prebuilt, hooks, seen = self.case.add_mod("xLODGen Terrain Output - E113", files=["terrain/tamriel.btr"]), self.case.hooks_for_success(), {}
        inner = hooks.launch
        hooks.launch = lambda exe, args: seen.__setitem__(Path(exe).stem.lower(), (self.case.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()) or inner(exe, args)
        res = ag.autogen_lod(self.case.ctx, self.case.SPEC, hooks, snapshot=self.case.snapshot, restore=self.case.restores.append, ensure_xedit=self._xedit_no_terrain, free_ram_gb=64)
        self.assertEqual(("CURRENT", ["TexGen.exe", "DynDOLOD.exe"], {"status": "PRESERVED_PREBUILT", "reason": "XEDIT_NO_TERRAIN_LOD", "mod": "xLODGen Terrain Output - E113"}),
                         (res["status"], hooks.started, res["tools"]["xlodgen"]))
        self.assertTrue((prebuilt / "terrain/tamriel.btr").is_file() and "+xLODGen Terrain Output - E113" in seen["texgen"] and "+xLODGen Terrain Output - E113" in seen["dyndolod"])
        hooks2 = self.case.hooks_for_success()
        res2 = ag.autogen_lod(self.case.ctx, self.case.SPEC, hooks2, snapshot=self.case.snapshot, restore=self.case.restores.append, ensure_xedit=self._xedit_no_terrain, free_ram_gb=64)
        self.assertEqual(("CURRENT", []), (res2["status"], hooks2.started))

    def test_incomplete_chain_without_existing_folder(self):
        self.case.tools_installed()
        (self.case.profile / "modlist.txt").write_text("+Lux\n+DynDOLOD Output\n", encoding="utf-8")
        for i in range(2):
            r = ag.autogen_lod(self.case.ctx, self.case.SPEC, self.case.hooks_for_success(), snapshot=self.case.snapshot, restore=self.case.restores.append, ensure_xedit=self._xedit_no_terrain, free_ram_gb=64)
            self.assertEqual("FAILED", r["status"])
            if i == 0:
                self.assertTrue("LOD_CHAIN_INCOMPLETE" in r["error"] and sorted(r["rolled_back"]) == ["DynDOLOD Output", "TexGen Output"])

    def test_per_tool_reuse_ui_steps_and_dialogs(self):
        self.case.tools_installed()
        (self.case.profile / "modlist.txt").write_text("+Lux\n+TexGen Output - E114\n+DynDOLOD Output\n", encoding="utf-8")
        fp, tex_mod = ag.lod_fingerprint(self.case.ctx), self.case.add_mod("TexGen Output - E114", files=["textures/lod.dds"])
        (tex_mod / ".modops-autogen.json").write_text(json.dumps({"schema": "modops.lod-auto.v1", "input_fingerprint": fp, "tool": "texgen", "preset": "High", "files": {"textures/lod.dds": "abc"}}), encoding="utf-8")
        hooks, seen = self.case.hooks_for_success(), {}
        inner = hooks.launch
        hooks.launch = lambda exe, args: seen.__setitem__(Path(exe).stem.lower(), (self.case.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()) or inner(exe, args)
        res = self.case.run_lod(hooks, free_ram_gb=64)
        self.assertTrue((res["status"], hooks.started, res["tools"]["texgen"]) == ("CURRENT", ["xLODGen.exe", "DynDOLOD.exe"], {"evidence": "REUSED_CURRENT", "mod": "TexGen Output - E114", "reused": True})
                        and "+TexGen Output - E114" in seen["dyndolod"])
        flow = ag.ui_steps("xlodgen", "High", ["Tamriel", "DLC2SolstheimWorld"])
        self.assertEqual(("Module Selection", "LODGen Options", 1800, 10, "Generate", "Save and Exit"),
                         (flow["setup_steps"][0]["window"], flow["setup_steps"][1]["window"], flow["setup_steps"][1]["timeout"], flow["setup_steps"][2]["timeout"], flow["start_steps"][0]["name"], flow["finish_steps"][0]["name"]))
        tool = {"completion_dialog": gr.COMPLETION_DIALOGS["dyndolod"]}
        for txt, want in (("tool dialog: DynDOLOD: Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log? [buttons: Save and Exit, Save, Zip and Exit, Exit DynDOLOD, Check log, Restart]", "Save and Exit"),
                          ("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? [buttons: Save & Exit, Zip and Exit, Check log, Restart]", "Save & Exit"),
                          ("tool dialog: DynDOLOD: Exit DynDOLOD, check log or restart? [buttons: Exit DynDOLOD, Check log, Restart]", "Exit DynDOLOD"),
                          ("tool dialog: DynDOLOD: Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log? [buttons: Save, Zip and Exit, Check log, Restart, Close]", "")):
            self.assertEqual(want, gr.completion_button(tool, txt))
        self.assertEqual(["Save & Exit", "Exit DynDOLOD"], ag.ui_steps("dyndolod", "High", ["Tamriel"])["finish_steps"][0]["fallbacks"])
        with tempfile.TemporaryDirectory() as tmp:
            tp, ini_rel = Path(tmp), Path("Edit Scripts/DynDOLOD/DynDOLOD_SSE.ini")
            (tp / "src" / ini_rel).parent.mkdir(parents=True)
            (tp / "src/DynDOLODx64.exe").write_bytes(b"exe")
            (tp / "src" / ini_rel).write_text("[DynDOLOD]\nWizard=0\nExpert=1\n", encoding="utf-8")
            s_ini = (ag.stage_standalone_tool(type("C", (), {"tools": tp / "tools"})(), tp / "src/DynDOLODx64.exe").parent / ini_rel).read_text(encoding="utf-8")
            self.assertTrue("Wizard=1" in s_ini and "Expert=0" in s_ini)

if __name__ == "__main__":
    unittest.main()
