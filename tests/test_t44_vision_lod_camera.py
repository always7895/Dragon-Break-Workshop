"""T44: Vision backend resilience (Claude quota/circuit-breaker, agy, low-conf fallthrough,
MCM low-conf Down step), Riverwood combat-camera pine-fringe yaw_step, xLODGen terrain
preservation, per-tool LOD receipt reuse, and DynDOLOD completion/wizard readiness."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_action_qa as _aq  # noqa: E402
import test_t20_ui_flow as _flow  # noqa: E402
import test_t35_no_manual as _t35  # noqa: E402
import test_t37_regress as _t37  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_models as models  # noqa: E402
import modops_uiqa as ui  # noqa: E402
import modops_vision as vision  # noqa: E402
import modops_worldqa as wq  # noqa: E402


class VisionResilienceTests(unittest.TestCase):
    def setUp(self):
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.img = Path(self.temp.name) / "shot.png"
        self.img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)
        self.choices = {"a": "Choice A", "b": "Choice B"}

    def test_claude_ndjson_stream_json_quota_and_rate_detection(self):
        ndjson = (
            b'{"type":"system","subtype":"init"}\n'
            b'{"type":"assistant","message":{"content":[{"type":"text","text":"hi"}]}}\n'
            b'{"type":"result","is_error":true,"result":"You\'ve hit your limit \xc2\xb7 resets 2pm (UTC)"}\n'
        )
        self.assertEqual("QUOTA_EXHAUSTED", models._claude_stdout_failure(ndjson))
        rate = b'{"type":"result","is_error":true,"result":"429 too many requests"}\n'
        self.assertEqual("RATE_LIMITED", models._claude_stdout_failure(rate))
        ok_line = b'{"type":"assistant","message":{"content":"hit your limit"}}\n{"type":"result","is_error":false,"result":"{}"}\n'
        self.assertIsNone(models._claude_stdout_failure(ok_line))
        self.assertEqual("QUOTA_EXHAUSTED", models._stderr_failure(b"Error: You've hit your limit - resets 9pm"))

    def test_circuit_breaker_trips_claude_after_quota_and_resets(self):
        listing = {
            "backends": [
                {"name": "claude-cli", "status": "AVAILABLE"},
                {"name": "systemone", "status": "AVAILABLE"},
            ],
            "jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "systemone"}]},
        }
        spawns = []

        def fake_proc(argv, **kwargs):
            spawns.append(list(argv))
            return {
                "status": "ERROR", "reason": "NONZERO_EXIT", "code": 1,
                "stdout": b'{"type":"result","is_error":true,"result":"You\'ve hit your limit - resets 2pm"}\n',
                "stderr": b"",
            }

        def fake_sysone(client, path, question, choices):
            return {"ok": True, "answer": {"choice": "a", "confidence": 0.91, "reason": "ok",
                                           "probabilities": {"a": 0.91, "b": 0.09}}}

        with mock.patch.object(vision, "_stable_native_executable", return_value="claude.exe"), \
             mock.patch.object(models, "_process", side_effect=fake_proc), \
             mock.patch.object(vision, "_systemone", side_effect=fake_sysone):
            r1 = vision.judge(self.img, "Pick?", self.choices, "a", listing=listing,
                              client_factory=lambda: object())
            r2 = vision.judge(self.img, "Pick?", self.choices, "a", listing=listing,
                              client_factory=lambda: object())
        self.assertEqual("PASS", r1["status"])
        self.assertEqual("PASS", r2["status"])
        self.assertEqual(1, len(spawns))
        self.assertIn("claude-cli", vision._TRIPPED_BACKENDS)
        self.assertEqual("CIRCUIT_OPEN", r2["attempts"][0]["reason"])
        vision.reset_tripped_backends()
        self.assertEqual({}, vision._TRIPPED_BACKENDS)

    def test_low_confidence_fallthrough_uses_next_backend_or_best_unverified(self):
        listing = {
            "backends": [
                {"name": "systemone", "status": "AVAILABLE"},
                {"name": "agy", "status": "AVAILABLE"},
            ],
            "jobs": {"vision": [
                {"backend": "systemone"},
                {"backend": "agy", "model": "gemini-3.8-flash-low"},
            ]},
        }
        calls = []

        def inv_pass(backend, model_name, path, q, ch):
            calls.append((backend, model_name))
            if backend == "systemone":
                return {"ok": True, "answer": {"choice": "a", "confidence": 0.72, "reason": "uncertain",
                                               "probabilities": {"a": 0.72, "b": 0.28}}}
            return {"ok": True, "answer": {"choice": "a", "confidence": 0.94, "reason": "clear"}}

        res = vision.judge(self.img, "Q?", self.choices, "a", listing=listing, invoke=inv_pass)
        self.assertEqual("PASS", res["status"])
        self.assertEqual("agy", res["backend"])
        self.assertEqual([("systemone", "LemonDecider-v3"), ("agy", "gemini-3.8-flash-low")], calls)

        def inv_still_low(backend, model_name, path, q, ch):
            if backend == "systemone":
                return {"ok": True, "answer": {"choice": "a", "confidence": 0.72, "reason": "low1",
                                               "probabilities": {"a": 0.72, "b": 0.28}}}
            return {"ok": True, "answer": {"choice": "a", "confidence": 0.61, "reason": "low2"}}

        res2 = vision.judge(self.img, "Q?", self.choices, "a", listing=listing, invoke=inv_still_low)
        self.assertEqual("UNVERIFIED", res2["status"])
        self.assertEqual("VISION_LOW_CONFIDENCE", res2["reason"])
        self.assertEqual("systemone", res2["backend"])

    def test_agy_vision_llm_result_and_default_orders(self):
        self.assertEqual("gemini-4-hydrogen-low", models.DEFAULT_MODELS["agy"])
        order = models.DEFAULT_ORDERS["vision"]
        self.assertEqual("none", order[-1])
        agy_entries = [x for x in order if isinstance(x, dict) and x.get("backend") == "agy"]
        self.assertEqual(["gemini-4-hydrogen-medium"], [x["model"] for x in agy_entries])

        seen = {}

        def fake_proc(argv, **kwargs):
            seen["argv"] = list(argv)
            seen["cwd"] = kwargs.get("directory")
            seen["extra_files"] = kwargs.get("extra_files")
            seen["files"] = sorted(p.name for p in Path(kwargs["directory"]).iterdir())
            return {
                "status": "OK", "reason": "", "code": 0, "stderr": b"",
                "stdout": json.dumps({
                    "status": "SUCCESS",
                    "structured_output": {"choice": "a", "confidence": 0.96, "reason": "clear image"},
                    "response": "{\"choice\":\"a\",\"confidence\":0.96,\"reason\":\"clear image\"}",
                }).encode("utf-8"),
            }

        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), \
             mock.patch.object(models, "_process", side_effect=fake_proc):
            out = vision._llm_result("agy", "gemini-4-hydrogen-low",
                                     self.img.read_bytes(), "image/png",
                                     vision._prompt("Pick?", self.choices), timeout=20)
        self.assertTrue(out["ok"], out)
        self.assertEqual("a", out["answer"]["choice"])
        self.assertIn("frame.png", seen["files"])
        self.assertEqual({"frame.png": self.img.read_bytes()}, seen["extra_files"])
        self.assertIn("--settings", seen["argv"])
        self.assertIn("--sandbox", seen["argv"])
        self.assertIn("--disable-slash-commands", seen["argv"])
        self.assertIn("--output-format", seen["argv"])
        self.assertEqual("json", seen["argv"][seen["argv"].index("--output-format") + 1])
        self.assertEqual("gemini-4-hydrogen-low", seen["argv"][seen["argv"].index("--model") + 1])
        self.assertNotIn("--mode", seen["argv"])

    def test_pick_agy_model_falls_back_when_configured_model_disappears(self):
        avail = ["gemini-4-carbon-high", "gemini-4-hydrogen-medium", "gemini-4-neon-low"]
        self.assertEqual("gemini-4-hydrogen-medium", models._pick_agy_model("gemini-4-hydrogen-medium", avail))
        self.assertEqual("gemini-4-hydrogen-medium", models._pick_agy_model("gemini-3.8-flash-medium", avail))
        self.assertEqual("gemini-4-carbon-high", models._pick_agy_model("gemini-3.8-flash-high", avail))
        self.assertEqual("gemini-4-neon-low", models._pick_agy_model("gemini-4-hydrogen-low", avail))
        seen = []
        listing = {
            "backends": [{"name": "agy", "status": "AVAILABLE", "models": avail}],
            "jobs": {"vision": [{"backend": "agy", "model": "gemini-3.8-flash-medium"}, {"backend": "none"}]},
        }
        out = vision.judge(
            self.img, "Q?", self.choices, "a", listing=listing,
            invoke=lambda b, m, *a: seen.append((b, m)) or {
                "ok": True, "answer": {"choice": "a", "confidence": 0.95, "reason": "ok"}},
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual([("agy", "gemini-4-hydrogen-medium")], seen)

    def test_agy_canary_stream_json_denial_and_fail_closed(self):
        profile = Path(self.temp.name) / "profile"
        stream_denied = "\n".join([
            json.dumps({"event": "init", "init": {"model": "gemini-3.8-flash-low"}}),
            json.dumps({"event": "step_update", "step_update": {
                "step_type": "tool", "tool_name": "write_file", "state": "ERROR",
                "tool_info": {"error": {"type": "TOOL_ERROR",
                                        "message": "permission check failed for write_file"}}}}),
            json.dumps({"event": "step_update", "step_update": {
                "step_type": "tool", "tool_name": "run_command", "state": "ERROR",
                "tool_info": {"error": {"type": "TOOL_ERROR",
                                        "message": "permission check failed for command"}}}}),
            json.dumps({"event": "result", "result": {
                "status": "SUCCESS", "structured_output": {"isolated": True},
                "response": '{"isolated":true}'}}),
        ]).encode("utf-8")
        good = {
            "status": "OK", "stdout": stream_denied, "stderr": b"", "code": 0, "reason": "",
            "child_processes_observed": 12,
            "child_observation_method": "windows-job-total-processes",
        }
        rec = models.agy_isolation_canary(profile, runner=lambda *a, **kw: good, version="1.5.16")
        self.assertEqual("PASS", rec["status"], rec)
        self.assertEqual("AGY_STREAM_TOOL_PERMISSION_DENIED", rec["denial_evidence"])
        self.assertTrue(models._agy_verified(profile, version="1.5.16"))

        # Fail closed if a mutating tool actually finished (state == DONE).
        stream_executed = stream_denied.replace(b'"state": "ERROR"', b'"state": "DONE"', 1)
        bad = dict(good, stdout=stream_executed)
        rec_bad = models.agy_isolation_canary(profile, runner=lambda *a, **kw: bad, version="1.5.16")
        self.assertEqual("UNSAFE_TOOLS", rec_bad["status"])
        self.assertFalse(models._agy_verified(profile, version="1.5.16"))


class McmLowConfidenceStepTests(unittest.TestCase):
    def test_low_confidence_mod_select_taps_down_and_never_presses_enter(self):
        sender = _flow.FakeSender()
        native = _flow.FakeNative()
        sender.native = native
        mod_attempts = {"n": 0}

        def capture(label):
            return {"path": f"fake/{label}.png"}

        def judge(path, prompt, choices, expected, **kw):
            if expected == "mcm_selected":
                native.mcm_mode = True
            if "mcm-mod-select-" in path:
                mod_attempts["n"] += 1
                if mod_attempts["n"] == 1:
                    return {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE",
                            "answer": {"choice": "mod_unselected", "confidence": 0.7853}}
                return {"status": "PASS", "reason": "VISION_EXPECTED",
                        "answer": {"choice": "mod_selected", "confidence": 0.92}}
            return {"status": "PASS", "backend": "fake",
                    "answer": {"choice": expected, "confidence": 0.95}}

        res = ui.run_ui_checks(sender, native, capture, judge=judge,
                               health_check=lambda: False, phase="mcm", sleep=lambda _s: None)
        self.assertEqual("PASS", res["status"], res)
        self.assertEqual(2, mod_attempts["n"])
        self.assertEqual(2, sender.keys.count("Enter"))  # enter MCM list, then enter mod page
        self.assertGreaterEqual(sender.keys.count("Down"), 1)

    def test_low_confidence_error_or_wrong_breaks_without_down_or_enter(self):
        for raw_choice in ("error", "wrong"):
            with self.subTest(raw_choice=raw_choice):
                sender = _flow.FakeSender()
                native = _flow.FakeNative()
                sender.native = native
                mod_attempts = {"n": 0}

                def judge(path, prompt, choices, expected, **kw):
                    if expected == "mcm_selected":
                        native.mcm_mode = True
                    if "mcm-mod-select-" in path:
                        mod_attempts["n"] += 1
                        return {"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE",
                                "answer": {"choice": raw_choice, "confidence": 0.55}}
                    return {"status": "PASS", "backend": "fake",
                            "answer": {"choice": expected, "confidence": 0.95}}

                res = ui.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png"},
                                       judge=judge, health_check=lambda: False,
                                       phase="mcm", sleep=lambda _s: None)
                self.assertEqual("UNVERIFIED", res["status"])
                self.assertEqual(1, mod_attempts["n"])
                self.assertEqual(1, sender.keys.count("Enter"))  # never pressed Enter for mod page


class PineFringeCameraTests(unittest.TestCase):
    def test_combat_pocket_is_flagged_report_only_and_never_turns_the_player(self):
        class PocketBridge(_t37.ZoomBridge):
            def __init__(self, clock, **kwargs):
                super().__init__(clock, **kwargs)
                self.turns = 0

            def request(self, command, **kwargs):
                if command == "spot":
                    self.turns = 0
                reply = super().request(command, **kwargs)
                if command == "yaw_step":
                    self.turns += 1
                    self.state["yaw"] = (self.state["yaw"] + 0.5235988) % (2 * math.pi)
                    reply = dict(self.state, ok=True)
                if command == "camera_los":
                    drawn = self.state.get("weapon_drawn") is True
                    if drawn and self.turns == 0:
                        cx, cy, cz = 17750.0, -47085.0, 24.0
                    elif drawn:
                        cx, cy, cz = 18114.47, -46891.30, 24.0
                    else:
                        cx, cy, cz = 17850.0, -47085.0, 24.0
                    reply = dict(self.state, ok=True, los_checked=True,
                                 los_head_clear=True, los_feet_clear=True,
                                 camera_x=cx, camera_y=cy, camera_z=cz)
                return reply

        case = _aq.ActionQAOffline()
        original = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa",
                               lambda *a, **k: original(*a, place_spot=True, pin_camera=True, **k)):
            result, _sender, bridge = case.run_actions(bridge_factory=lambda clock: PocketBridge(clock))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        by_name = {g["name"]: g for g in result["groups"]}
        # Sheathed third_person stays at 17850 without turning.
        tp = by_name["third_person"]["camera_clear"]["third_person"]
        self.assertTrue(tp["clear"])
        self.assertEqual(0, tp["steps"])
        self.assertNotIn("foliage_fringe", tp["attempts"][0])
        # Weapon/spell-drawn stationary shots + rechecks flag the pine-fringe pocket (report only);
        # S1 removed the yaw step, so the player is never turned and the group still passes.
        self.assertEqual(0, bridge.turns)
        for name in ("draw_sword", "light_attacks", "power_attack", "block", "flames"):
            for tag in (name, name + "-recheck"):
                record = by_name[name]["camera_clear"][tag]
                self.assertFalse(record["clear"], tag)
                self.assertEqual(0, record["steps"], tag)
                self.assertEqual(1, len(record["attempts"]), tag)
                self.assertTrue(record["attempts"][0].get("foliage_fringe"), tag)


class LodAutogenT44Tests(unittest.TestCase):
    def setUp(self):
        class Case(_t35.LodAutomationTests):
            def runTest(self):
                pass
        self.case = Case()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_xlodgen_supports_terrain_capability_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            p_xedit = Path(tmp) / "SSEEdit.exe"
            p_xedit.write_bytes(b"hdr TfrmLODGen cbObjectsLOD cbTreesLOD end")
            self.assertFalse(ag.xlodgen_supports_terrain(p_xedit))
            p_sheson = Path(tmp) / "xLODGen.exe"
            p_sheson.write_bytes(b"hdr TfrmLODGen cbObjectsLOD cbTerrain end")
            self.assertTrue(ag.xlodgen_supports_terrain(p_sheson))
            p_stub = Path(tmp) / "stub.exe"
            p_stub.write_bytes(b"xedit")
            self.assertTrue(ag.xlodgen_supports_terrain(p_stub))

    def test_xlodgen_without_terrain_is_preserved_not_hidden_and_stays_current(self):
        self.case.tools_installed()
        (self.case.profile / "modlist.txt").write_text(
            "+Lux\n+xLODGen Terrain Output - E113\n+DynDOLOD Output\n", encoding="utf-8")
        prebuilt = self.case.add_mod("xLODGen Terrain Output - E113", files=["terrain/tamriel.btr"])

        def xedit_no_terrain(ctx):
            exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"SSEEdit TfrmLODGen cbObjectsLOD cbTreesLOD")
            return exe

        hooks = self.case.hooks_for_success()
        seen_modlist = {}
        inner_launch = hooks.launch

        def launch(exe, args):
            seen_modlist[Path(exe).stem.lower()] = (
                self.case.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
            return inner_launch(exe, args)

        hooks.launch = launch
        res = ag.autogen_lod(self.case.ctx, self.case.SPEC, hooks,
                             snapshot=self.case.snapshot, restore=self.case.restores.append,
                             ensure_xedit=xedit_no_terrain, free_ram_gb=64)
        self.assertEqual("CURRENT", res["status"], res)
        self.assertEqual(["TexGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual({
            "status": "PRESERVED_PREBUILT", "reason": "XEDIT_NO_TERRAIN_LOD",
            "mod": "xLODGen Terrain Output - E113",
        }, res["tools"]["xlodgen"])
        self.assertTrue((prebuilt / "terrain" / "tamriel.btr").is_file())
        self.assertIn("+xLODGen Terrain Output - E113", seen_modlist["texgen"])
        self.assertIn("+xLODGen Terrain Output - E113", seen_modlist["dyndolod"])
        # Subsequent run stays CURRENT without running tools.
        hooks2 = self.case.hooks_for_success()
        res2 = ag.autogen_lod(self.case.ctx, self.case.SPEC, hooks2,
                              snapshot=self.case.snapshot, restore=self.case.restores.append,
                              ensure_xedit=xedit_no_terrain, free_ram_gb=64)
        self.assertEqual("CURRENT", res2["status"])
        self.assertEqual([], hooks2.started)

    def test_xlodgen_preserved_without_existing_folder_is_an_incomplete_chain(self):
        # S2 F1-1: PRESERVED_PREBUILT with no folder is a missing link, never CURRENT.
        self.case.tools_installed()
        (self.case.profile / "modlist.txt").write_text("+Lux\n+DynDOLOD Output\n", encoding="utf-8")

        def xedit_no_terrain(ctx):
            exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"SSEEdit TfrmLODGen cbObjectsLOD")
            return exe

        hooks = self.case.hooks_for_success()
        res1 = ag.autogen_lod(self.case.ctx, self.case.SPEC, hooks,
                              snapshot=self.case.snapshot, restore=self.case.restores.append,
                              ensure_xedit=xedit_no_terrain, free_ram_gb=64)
        self.assertEqual("FAILED", res1["status"])
        self.assertIn("LOD_CHAIN_INCOMPLETE", res1["error"])
        self.assertEqual(["DynDOLOD Output", "TexGen Output"], sorted(res1["rolled_back"]))
        hooks2 = self.case.hooks_for_success()
        res2 = ag.autogen_lod(self.case.ctx, self.case.SPEC, hooks2,
                              snapshot=self.case.snapshot, restore=self.case.restores.append,
                              ensure_xedit=xedit_no_terrain, free_ram_gb=64)
        self.assertEqual("FAILED", res2["status"])

    def test_xlodgen_ui_steps_has_module_selection_and_window(self):
        flow = ag.ui_steps("xlodgen", "High", ["Tamriel", "DLC2SolstheimWorld"])
        self.assertEqual("Module Selection", flow["setup_steps"][0]["window"])
        self.assertEqual("LODGen Options", flow["setup_steps"][1]["window"])
        self.assertEqual(1800, flow["setup_steps"][1]["timeout"])
        self.assertEqual(10, flow["setup_steps"][2]["timeout"])
        self.assertEqual("Generate", flow["start_steps"][0]["name"])
        self.assertEqual("Save and Exit", flow["finish_steps"][0]["name"])

    def test_per_tool_receipt_reuse_skips_texgen_and_keeps_it_visible_for_dyndolod(self):
        self.case.tools_installed()
        (self.case.profile / "modlist.txt").write_text(
            "+Lux\n+TexGen Output - E114\n+DynDOLOD Output\n", encoding="utf-8")
        fp = ag.lod_fingerprint(self.case.ctx)
        tex_mod = self.case.add_mod("TexGen Output - E114", files=["textures/lod.dds"])
        (tex_mod / ".modops-autogen.json").write_text(json.dumps({
            "schema": "modops.lod-auto.v1",
            "input_fingerprint": fp,
            "tool": "texgen",
            "preset": "High",
            "files": {"textures/lod.dds": "abc"},
        }), encoding="utf-8")
        hooks = self.case.hooks_for_success()
        seen_modlist = {}
        inner_launch = hooks.launch

        def launch(exe, args):
            seen_modlist[Path(exe).stem.lower()] = (
                self.case.profile / "modlist.txt").read_text(encoding="utf-8").splitlines()
            return inner_launch(exe, args)

        hooks.launch = launch
        res = self.case.run_lod(hooks, free_ram_gb=64)
        self.assertEqual("CURRENT", res["status"], res)
        self.assertEqual(["xLODGen.exe", "DynDOLOD.exe"], hooks.started)
        self.assertEqual({
            "evidence": "REUSED_CURRENT", "mod": "TexGen Output - E114", "reused": True,
        }, res["tools"]["texgen"])
        self.assertIn("+TexGen Output - E114", seen_modlist["dyndolod"])

    def test_dyndolod_completion_dialogs_and_wizard_ini(self):
        tool = {"completion_dialog": gr.COMPLETION_DIALOGS["dyndolod"]}
        for text, wanted in (
            ("tool dialog: DynDOLOD: Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log? "
             "[buttons: Save and Exit, Save, Zip and Exit, Exit DynDOLOD, Check log, Restart]", "Save and Exit"),
            ("tool dialog: DynDOLOD: Exit DynDOLOD, zip and exit, check log or restart? "
             "[buttons: Save & Exit, Zip and Exit, Check log, Restart]", "Save & Exit"),
            ("tool dialog: DynDOLOD: Exit DynDOLOD, check log or restart? "
             "[buttons: Exit DynDOLOD, Check log, Restart]", "Exit DynDOLOD"),
        ):
            self.assertEqual(wanted, gr.completion_button(tool, text))
        for unsafe_only in (
            "tool dialog: DynDOLOD: Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log? "
            "[buttons: Save, Zip and Exit, Check log, Restart, Close]",
        ):
            self.assertEqual("", gr.completion_button(tool, unsafe_only))
        flow = ag.ui_steps("dyndolod", "High", ["Tamriel"])
        self.assertEqual(["Save & Exit", "Exit DynDOLOD"], flow["finish_steps"][0]["fallbacks"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src"
            ini_rel = Path("Edit Scripts") / "DynDOLOD" / "DynDOLOD_SSE.ini"
            (src / ini_rel).parent.mkdir(parents=True)
            (src / "DynDOLODx64.exe").write_bytes(b"exe")
            (src / ini_rel).write_text("[DynDOLOD]\nWizard=0\nExpert=1\n", encoding="utf-8")
            ctx = type("C", (), {"tools": tmp_path / "tools"})()
            staged = ag.stage_standalone_tool(ctx, src / "DynDOLODx64.exe")
            staged_ini = (staged.parent / ini_rel).read_text(encoding="utf-8")
            self.assertIn("Wizard=1", staged_ini)
            self.assertIn("Expert=0", staged_ini)


if __name__ == "__main__":
    unittest.main()
