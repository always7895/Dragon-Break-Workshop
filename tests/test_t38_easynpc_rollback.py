"""T38: EasyNPC completeness gate, rollback of crashing outputs and the UIA failure tree."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import facegeom, make_bsa, make_plugin  # noqa: E402
from fixture import FakeMO2, ROOT  # noqa: E402
from test_t35_no_manual import FakeClock, FakeProc, FakeUia, make_hooks  # noqa: E402

import modops  # noqa: E402
import modops_autodebug as autodebug  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_easynpc_check as chk  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_stability as st  # noqa: E402

FAIL_LOG = (
    "2026-11-24 13:49:19.833 +08:00 [19] [ERR] Analysis failed for Unofficial Skyrim Modders Patch.esp\n"
    "System.ArgumentException: String in Strings File format had unexpected length: 13 != 4\n"
    "2026-11-24 13:49:20.109 +08:00 [19] [ERR] Analysis failed for AlternatePerspective.esp\n"
    "2026-11-24 13:49:20.131 +08:00 [09] [ERR] Analysis failed for AI Overhaul.esp\n"
    "2026-11-24 13:49:22.773 +08:00 [01] [INF] Cleanup succeeded, build has ended.\n"
    "2026-11-24 13:49:22.771 +08:00 [01] [INF] All tasks completed\n")
MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "AI Overhaul.esp"]


class AssessmentTests(FakeMO2, unittest.TestCase):
    def output(self, masters, forms, facegen=(), name="out"):
        folder = self.base / name
        make_plugin(folder / chk.ESP_NAME, masters, forms)
        if facegen:
            make_bsa(folder / "NPC Appearances Merged.bsa", [facegeom(*f) for f in facegen])
        return folder

    def test_run_20261124_135303_shape_is_incomplete(self):
        # 748 overrides, 3 facegen files, AI Overhaul.esp is a master and failed analysis.
        forms = [0x00000100 + i for i in range(745)] + [0x03000001, 0x03000002, 0x03000003]
        folder = self.output(MASTERS, forms, [("Skyrim.esm", 0x100), ("Skyrim.esm", 0x101), ("Skyrim.esm", 0x102)])
        verdict = chk.assess_output(folder, FAIL_LOG)
        self.assertFalse(verdict["complete"])
        self.assertEqual(748, verdict["overrides"])
        self.assertEqual(["AI Overhaul.esp"], verdict["failed_masters"])
        self.assertTrue(verdict["problems"][0].startswith("ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER"))
        self.assertEqual(3, verdict["facegen"])

    def test_failed_non_master_needs_facegen_for_every_override(self):
        log = FAIL_LOG.replace("AI Overhaul.esp", "Other.esp")
        forms = [0x00000100, 0x00000101]
        folder = self.output(MASTERS, forms, [("Skyrim.esm", 0x100)])
        verdict = chk.assess_output(folder, log)
        self.assertFalse(verdict["complete"])
        self.assertIn("FACEGEN_MISSING: 1 of 2", verdict["problems"][0])
        full = self.output(MASTERS, forms, [("Skyrim.esm", 0x100), ("Skyrim.esm", 0x101)], name="full")
        self.assertTrue(chk.assess_output(full, log)["complete"])

    def test_loose_facegen_counts_and_clean_log_needs_none(self):
        log = FAIL_LOG.replace("AI Overhaul.esp", "Other.esp")
        folder = self.output(MASTERS, [0x00000100])
        loose = folder / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00000100.nif"
        loose.parent.mkdir(parents=True)
        loose.write_bytes(b"n")
        self.assertTrue(chk.assess_output(folder, log)["complete"])
        self.assertTrue(chk.assess_output(self.output(MASTERS, [0x100], name="clean"), "")["complete"])

    def test_missing_or_unreadable_plugin_is_incomplete(self):
        empty = self.base / "empty"
        empty.mkdir()
        self.assertEqual(["MERGED_PLUGIN_MISSING"], chk.assess_output(empty, "")["problems"])
        (empty / chk.ESP_NAME).write_bytes(b"junk")
        self.assertTrue(chk.assess_output(empty, "")["problems"][0].startswith("MERGED_PLUGIN_UNREADABLE"))


class GenerationGateTests(FakeMO2, unittest.TestCase):
    SPEC = {"enabled": True, "idle_wait_seconds": 0}

    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / "Lux").mkdir(parents=True)
        (self.mo2 / "mods" / "Lux" / "Lux.esp").write_bytes(b"x")
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        tools = self.mo2 / "tools" / "EasyNPC-0.9.6"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        self.appdata = self.base / "localappdata" / "EasyNPC"
        self.appdata.mkdir(parents=True)
        self.clock = FakeClock()
        self.starts = 0

    def run_easynpc(self, log, masters=MASTERS, forms=(0x100,)):
        logs = {}
        hooks = make_hooks(self.clock, logs=logs)
        log_file = self.appdata / "Log_20261124_134855_1.txt"

        def launch(exe, args):
            self.starts += 1
            log_file.write_text("x", encoding="utf-8")
            logs[str(log_file)] = log
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-24"
            merge.mkdir(exist_ok=True)
            make_plugin(merge / chk.ESP_NAME, masters, forms)
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)
        hooks.launch = launch
        return ag.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks,
                                  snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)

    def test_incomplete_output_is_never_installed_and_not_repeated(self):
        result = self.run_easynpc(FAIL_LOG)
        self.assertEqual("FAILED", result["status"], result)
        self.assertTrue(result["error"].startswith("OUTPUT_INCOMPLETE"))
        self.assertFalse((self.mo2 / "mods" / "EasyNPC Output").exists())
        self.assertFalse((self.mo2 / "mods" / "NPC Merge 2026-11-24").exists())
        again = self.run_easynpc(FAIL_LOG)
        self.assertEqual("REJECTED", again["status"])
        self.assertEqual(1, self.starts)
        # a changed plugin set is a new input: EasyNPC runs again
        (self.mo2 / "mods" / "Lux" / "Lux2.esp").write_bytes(b"y")
        self.run_easynpc(FAIL_LOG)
        self.assertEqual(2, self.starts)

    def test_earlier_unproven_output_is_switched_off_and_quarantined(self):
        old = self.mo2 / "mods" / "EasyNPC Output"
        old.mkdir()
        make_plugin(old / chk.ESP_NAME, MASTERS, [0x100])
        (old / ".modops-autogen.json").write_text('{"files": {}}', encoding="utf-8")
        (self.profile / "modlist.txt").write_text("+EasyNPC Output\n+Lux\n", encoding="utf-8")
        result = self.run_easynpc(FAIL_LOG)
        self.assertEqual("FAILED", result["status"])
        self.assertTrue(result["disabled"])
        self.assertEqual("-EasyNPC Output\n+Lux\n", (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        quarantine = json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))
        self.assertEqual(ag.quarantine_digest(old), quarantine["EasyNPC Output"])
        self.assertNotEqual("", quarantine["EasyNPC Output"])

    def test_complete_output_keeps_its_assessment_and_is_registered_fresh(self):
        result = self.run_easynpc("2026-11-24 [INF] All tasks completed\n")
        self.assertEqual("CURRENT", result["status"], result)
        self.assertTrue(result["assessment"]["complete"])
        receipt = json.loads((self.mo2 / "mods" / "EasyNPC Output" / ".modops-autogen.json").read_text(encoding="utf-8"))
        self.assertTrue(receipt["assessment"]["complete"])
        self.assertEqual(["EasyNPC Output"], [r["mod"] for r in self.ctx._autogen_fresh])
        self.assertEqual("CURRENT", self.run_easynpc("")["status"])
        self.assertEqual(1, self.starts)

    def test_state_without_assessment_is_not_trusted(self):
        self.run_easynpc("2026-11-24 [INF] All tasks completed\n")
        state_path = self.profile / "modops-easynpc-auto.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        del state["assessment"]
        state_path.write_text(json.dumps(state), encoding="utf-8")
        self.run_easynpc("2026-11-24 [INF] All tasks completed\n")
        self.assertEqual(2, self.starts)

    def test_cht_fill_is_derived_and_not_an_easynpc_input(self):
        before = ag.easynpc_fingerprint(self.ctx)
        fill = self.mo2 / "mods" / "ModOps - CHT Fill"
        fill.mkdir()
        (fill / "ModOps - CHT Fill - NPC Appearances Merged.esp").write_bytes(b"f")
        (self.profile / "modlist.txt").write_text("+ModOps - CHT Fill\n+Lux\n", encoding="utf-8")
        self.assertEqual(before, ag.easynpc_fingerprint(self.ctx))

    def test_post_loot_conflict_patch_and_face_forward_are_not_easynpc_inputs(self):
        before = ag.easynpc_fingerprint(self.ctx)
        for mod, plugin in (("ModOps - Conflict Patch", "ModOps - Conflict Patch.esp"),
                            ("ModOps - Face Forward", "ModOps - Face Forward.esp")):
            folder = self.mo2 / "mods" / mod
            folder.mkdir()
            (folder / plugin).write_bytes(b"p")
        (self.profile / "modlist.txt").write_text(
            "+ModOps - Face Forward\n+ModOps - Conflict Patch\n+Lux\n", encoding="utf-8")
        self.assertEqual(before, ag.easynpc_fingerprint(self.ctx))


class RollbackTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        for name in ("EasyNPC Output", "DynDOLOD Output - E115", "Lux"):
            (self.mo2 / "mods" / name).mkdir(parents=True)
        for name in ("EasyNPC Output", "DynDOLOD Output - E115"):
            (self.mo2 / "mods" / name / ".modops-autogen.json").write_text('{"v":1}', encoding="utf-8")
        (self.profile / "modlist.txt").write_text(
            "+EasyNPC Output\n+DynDOLOD Output - E115\n+Lux\n", encoding="utf-8")
        self.easy_state = self.profile / "modops-easynpc-auto.json"
        self.lod_state = self.profile / "modops-lod-auto.json"
        self.easy_state.write_text('{"status": "CURRENT", "input_fingerprint": "f1"}', encoding="utf-8")
        self.lod_state.write_text('{"status": "CURRENT", "input_fingerprint": "f2"}', encoding="utf-8")
        ag.register_fresh_output(self.ctx, "EasyNPC Output", "easynpc", self.easy_state, "f1")
        ag.register_fresh_output(self.ctx, "DynDOLOD Output - E115", "lod", self.lod_state, "f2")

    def test_crash_in_load_rolls_back_fresh_outputs(self):
        report = {"save_check": {"status": "FAIL", "reason": "GAME_HEALTH_FAILED_DURING_LOAD"}}
        world = {"status": "CRASH", "reason": "PROCESS_EXIT"}
        rows = modops.rollback_fresh_autogen(self.ctx, report, world)
        self.assertEqual({"EasyNPC Output", "DynDOLOD Output - E115"}, {r["mod"] for r in rows})
        self.assertEqual("-EasyNPC Output\n-DynDOLOD Output - E115\n+Lux\n",
                         (self.profile / "modlist.txt").read_text(encoding="utf-8"))
        self.assertEqual("ROLLED_BACK", json.loads(self.easy_state.read_text(encoding="utf-8"))["status"])
        self.assertIn("GAME_HEALTH_FAILED_DURING_LOAD", json.loads(self.easy_state.read_text(encoding="utf-8"))["reason"])
        quarantine = json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))
        self.assertEqual(ag.quarantine_digest(self.mo2 / "mods" / "EasyNPC Output"), quarantine["EasyNPC Output"])
        self.assertEqual(rows, report["autogen_rollback"])
        self.assertEqual([], self.ctx._autogen_fresh)
        self.assertEqual([], modops.rollback_fresh_autogen(self.ctx, report, world))

    def test_rolled_back_state_stops_regeneration_until_inputs_change(self):
        modops.rollback_fresh_autogen(self.ctx, {}, {"status": "CRASH"})
        tools = self.mo2 / "tools" / "EasyNPC"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        # fingerprint differs from "f1" so it would run; align it with the recorded one
        state = json.loads(self.easy_state.read_text(encoding="utf-8"))
        state["input_fingerprint"] = ag.easynpc_fingerprint(self.ctx)
        self.easy_state.write_text(json.dumps(state), encoding="utf-8")
        hooks = make_hooks(FakeClock())
        hooks.launch = None  # must not be reached
        result = ag.autogen_easynpc(self.ctx, {"enabled": True}, hooks, snapshot=None, restore=None)
        self.assertEqual("REJECTED", result["status"])

    def test_changed_receipt_releases_the_quarantine(self):
        modops.rollback_fresh_autogen(self.ctx, {}, {"status": "CRASH"})
        quarantine = json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))
        receipt = self.mo2 / "mods" / "EasyNPC Output" / ".modops-autogen.json"
        receipt.write_text('{"v":2}', encoding="utf-8")
        self.assertNotEqual(quarantine["EasyNPC Output"], ag.quarantine_digest(receipt.parent))

    def test_stability_quarantine_uses_the_same_digest(self):
        st._quarantine(self.ctx, ["EasyNPC Output"])
        quarantine = json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))
        self.assertEqual(ag.quarantine_digest(self.mo2 / "mods" / "EasyNPC Output"), quarantine["EasyNPC Output"])

    def test_autogen_outputs_may_be_quarantined_despite_dependents(self):
        self.assertEqual((True, "AUTOGEN_OUTPUT"), autodebug.can_quarantine(self.ctx, "EasyNPC Output", []))
        self.assertEqual((False, "NOT_A_CATALOGUE_MOD"), autodebug.can_quarantine(self.ctx, "Lux", []))

    def test_go_verify_gate_calls_the_rollback_before_raising(self):
        source = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        gate = source[source.index("def run_one_game_stage"):]
        self.assertLess(gate.index("rollback_fresh_autogen(ctx, report, world)"),
                        gate.index("raise ModopsError(modops_worldqa.crash_message(world))"))
        self.assertIn('report["save_check"].get("status") == "FAIL"', gate)


class UiTreeEvidenceTests(unittest.TestCase):
    TREE = [{"depth": 0, "name": "Module Selection", "id": "", "type": "ControlType.Window", "class": "TfrmModuleSelect"},
            {"depth": 1, "name": "OK", "id": "1", "type": "ControlType.Button", "class": "TButton", "enabled": False}]

    class TreeUia:
        def __init__(self, tree):
            self.tree = tree

        def run(self, spec):
            return {"ok": False, "steps": [{"op": "click", "name": "Start", "ok": False,
                                            "error": "element not found: Start"}], "tree": self.tree}

    def test_failed_ui_step_carries_the_window_tree(self):
        hooks = make_hooks(FakeClock(), uia_driver=self.TreeUia([self.TREE]))  # one wrapping level
        with self.assertRaises(gr.AutogenError) as caught:
            gr.run_ui(hooks, {"steps": []}, "texgen start")
        self.assertEqual(self.TREE, caught.exception.ui_tree)
        self.assertIn("element not found: Start", str(caught.exception))

    def test_evidence_records_names_ids_and_control_types(self):
        clock = FakeClock()
        hooks = make_hooks(clock, uia_driver=self.TreeUia(self.TREE))
        evidence = Path(__import__("tempfile").mkdtemp()) / "texgen-evidence.json"
        tool = {"label": "texgen", "exe": "TexGen.exe", "process": "TexGenx64", "title_regex": "TexGen",
                "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}], "log_path": "x",
                "success_regex": "Done", "failure_regex": None, "timeout_seconds": 10}
        with self.assertRaises(gr.AutogenError):
            gr.run_gui_tool(hooks, tool, evidence_path=evidence)
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual("FAILED", data["status"])
        self.assertEqual("ControlType.Button", data["ui_tree"][1]["type"])
        self.assertEqual("TButton", data["ui_tree"][1]["class"])

    def test_normalize_caps_and_ignores_junk(self):
        rows = gr.normalize_ui_tree([[{"name": str(i)} for i in range(900)], "junk", None], limit=500)
        self.assertEqual(500, len(rows))
        self.assertEqual([], gr.normalize_ui_tree(None))

    def test_powershell_driver_dumps_the_tree_and_matches_accelerator_names(self):
        raw = (ROOT / "tools/uia/Drive-Window.ps1").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8-sig")
        for needle in ("function Get-UiTree", "function Normalize-UiName", "ControlType.ProgrammaticName",
                       "AutomationId", "$report.tree = @(Get-UiTree", '-replace "&", ""'):
            self.assertIn(needle, text)
        self.assertLess(text.index("function Normalize-UiName"), text.index("$spec = Get-Content"))

    def test_texgen_start_names_come_from_the_delphi_form(self):
        # frmTexGen: Caption "TexGen Options", TButton Start (Caption "Start") in TexGenx64.exe.
        start = ag.ui_steps("texgen", "High", ["Tamriel"])["start_steps"][0]
        self.assertEqual("TexGen Options", start["window"])
        self.assertIn("&Start", start["fallbacks"])


if __name__ == "__main__":
    unittest.main()
