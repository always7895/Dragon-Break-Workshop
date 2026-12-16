"""T38: EasyNPC completeness gate, rollback of crashing outputs and the UIA failure tree."""
import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import facegeom, make_bsa, make_plugin  # noqa: E402
from fixture import FakeMO2, ROOT  # noqa: E402
from test_t35_no_manual import FakeClock, FakeProc, make_hooks  # noqa: E402
import modops, modops_autodebug as autodebug, modops_autogen as ag, modops_easynpc_check as chk, modops_gui_run as gr, modops_stability as st  # noqa: E402
FAIL_LOG = ("2026-11-24 13:49:19.833 +08:00 [19] [ERR] Analysis failed for Unofficial Skyrim Modders Patch.esp\n" "System.ArgumentException: String in Strings File format had unexpected length: 13 != 4\n" "2026-11-24 13:49:20.109 +08:00 [19] [ERR] Analysis failed for AlternatePerspective.esp\n" "2026-11-24 13:49:20.131 +08:00 [09] [ERR] Analysis failed for AI Overhaul.esp\n" "2026-11-24 13:49:22.773 +08:00 [01] [INF] Cleanup succeeded, build has ended.\n" "2026-11-24 13:49:22.771 +08:00 [01] [INF] All tasks completed\n")
MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "AI Overhaul.esp"]
class AssessmentTests(FakeMO2, unittest.TestCase):
    def output(self, masters, forms, facegen=(), name="out"):
        folder = self.base / name
        make_plugin(folder / chk.ESP_NAME, masters, forms)
        if facegen:
            make_bsa(folder / "NPC Appearances Merged.bsa", [facegeom(*f) for f in facegen])
        return folder
    def test_completeness_facegen_loose_and_missing_plugin(self):
        forms = [0x100 + i for i in range(745)] + [0x03000001, 0x03000002, 0x03000003]
        v = chk.assess_output(self.output(MASTERS, forms, [("Skyrim.esm", 0x100), ("Skyrim.esm", 0x101), ("Skyrim.esm", 0x102)]), FAIL_LOG)
        self.assertTrue((v["complete"], v["overrides"], v["failed_masters"], v["facegen"]) == (False, 748, ["AI Overhaul.esp"], 3) and v["problems"][0].startswith("ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER"))
        log = FAIL_LOG.replace("AI Overhaul.esp", "Other.esp")
        v2 = chk.assess_output(self.output(MASTERS, [0x100, 0x101], [("Skyrim.esm", 0x100)], name="part"), log)
        self.assertTrue(not v2["complete"] and "FACEGEN_MISSING: 1 of 2" in v2["problems"][0] and chk.assess_output(self.output(MASTERS, [0x100, 0x101], [("Skyrim.esm", 0x100), ("Skyrim.esm", 0x101)], name="full"), log)["complete"])
        loose_dir = self.output(MASTERS, [0x100], name="loose")
        lp = loose_dir / "meshes/actors/character/facegendata/facegeom/skyrim.esm/00000100.nif"
        lp.parent.mkdir(parents=True)
        lp.write_bytes(b"n")
        self.assertTrue(chk.assess_output(loose_dir, log)["complete"] and chk.assess_output(self.output(MASTERS, [0x100], name="clean"), "")["complete"])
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
        self.clock, self.starts = FakeClock(), 0
    def run_easynpc(self, log, masters=MASTERS, forms=(0x100,)):
        hooks, lf = make_hooks(self.clock, logs=(logs_ref := {})), self.appdata / "Log_20261124_134855_1.txt"
        def launch(exe, args):
            self.starts += 1
            lf.write_text("x", encoding="utf-8")
            logs_ref[str(lf)] = log
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-24"
            merge.mkdir(exist_ok=True)
            make_plugin(merge / chk.ESP_NAME, masters, forms)
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)
        hooks.launch = launch
        return ag.autogen_easynpc(self.ctx, dict(self.SPEC, local_appdata=str(self.appdata)), hooks, snapshot=lambda ctx, mods=(): self.base / "snap", restore=lambda s: None)
    def test_incomplete_quarantine_complete_assessment_and_derived_exclusions(self):
        res = self.run_easynpc(FAIL_LOG)
        self.assertTrue(res["status"] == "FAILED" and res["error"].startswith("OUTPUT_INCOMPLETE") and not (self.mo2 / "mods" / "EasyNPC Output").exists() and not (self.mo2 / "mods" / "NPC Merge 2026-11-24").exists() and (self.run_easynpc(FAIL_LOG)["status"], self.starts) == ("REJECTED", 1))
        (self.mo2 / "mods" / "Lux" / "Lux2.esp").write_bytes(b"y")
        self.run_easynpc(FAIL_LOG)
        self.assertEqual(2, self.starts)
        self.setUp()
        old = self.mo2 / "mods" / "EasyNPC Output"
        old.mkdir()
        make_plugin(old / chk.ESP_NAME, MASTERS, [0x100])
        (old / ".modops-autogen.json").write_text('{"files": {}}', encoding="utf-8")
        (self.profile / "modlist.txt").write_text("+EasyNPC Output\n+Lux\n", encoding="utf-8")
        r2 = self.run_easynpc(FAIL_LOG)
        q = json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))
        self.assertTrue((r2["status"], r2["disabled"], (self.profile / "modlist.txt").read_text(encoding="utf-8"), q["EasyNPC Output"]) == ("FAILED", True, "-EasyNPC Output\n+Lux\n", ag.quarantine_digest(old)) and q["EasyNPC Output"] != "")
        self.setUp()
        r3 = self.run_easynpc("2026-11-24 [INF] All tasks completed\n")
        rec = json.loads((self.mo2 / "mods" / "EasyNPC Output" / ".modops-autogen.json").read_text(encoding="utf-8"))
        self.assertEqual(("CURRENT", True, True, ["EasyNPC Output"], "CURRENT", 1), (r3["status"], r3["assessment"]["complete"], rec["assessment"]["complete"], [r["mod"] for r in self.ctx._autogen_fresh], self.run_easynpc("")["status"], self.starts))
        sp = self.profile / "modops-easynpc-auto.json"
        state = json.loads(sp.read_text(encoding="utf-8"))
        del state["assessment"]
        sp.write_text(json.dumps(state), encoding="utf-8")
        self.run_easynpc("2026-11-24 [INF] All tasks completed\n")
        self.assertEqual(2, self.starts)
        self.setUp()
        before = ag.easynpc_fingerprint(self.ctx)
        for mod, plugin in (("ModOps - CHT Fill", "ModOps - CHT Fill - NPC Appearances Merged.esp"), ("ModOps - Conflict Patch", "ModOps - Conflict Patch.esp"), ("ModOps - Face Forward", "ModOps - Face Forward.esp")):
            f = self.mo2 / "mods" / mod
            f.mkdir()
            (f / plugin).write_bytes(b"p")
        (self.profile / "modlist.txt").write_text("+ModOps - CHT Fill\n+ModOps - Face Forward\n+ModOps - Conflict Patch\n+Lux\n", encoding="utf-8")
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
        (self.profile / "modlist.txt").write_text("+EasyNPC Output\n+DynDOLOD Output - E115\n+Lux\n", encoding="utf-8")
        self.easy_state, self.lod_state = self.profile / "modops-easynpc-auto.json", self.profile / "modops-lod-auto.json"
        self.easy_state.write_text('{"status": "CURRENT", "input_fingerprint": "f1"}', encoding="utf-8")
        self.lod_state.write_text('{"status": "CURRENT", "input_fingerprint": "f2"}', encoding="utf-8")
        ag.register_fresh_output(self.ctx, "EasyNPC Output", "easynpc", self.easy_state, "f1")
        ag.register_fresh_output(self.ctx, "DynDOLOD Output - E115", "lod", self.lod_state, "f2")
    def test_rollback_quarantine_digest_and_go_gate(self):
        report, world = {"save_check": {"status": "FAIL", "reason": "GAME_HEALTH_FAILED_DURING_LOAD"}}, {"status": "CRASH", "reason": "PROCESS_EXIT"}
        rows = modops.rollback_fresh_autogen(self.ctx, report, world)
        es, q = json.loads(self.easy_state.read_text(encoding="utf-8")), json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))
        self.assertTrue(({r["mod"] for r in rows}, (self.profile / "modlist.txt").read_text(encoding="utf-8"), es["status"], q["EasyNPC Output"], report["autogen_rollback"], self.ctx._autogen_fresh, modops.rollback_fresh_autogen(self.ctx, report, world)) == ({"EasyNPC Output", "DynDOLOD Output - E115"}, "-EasyNPC Output\n-DynDOLOD Output - E115\n+Lux\n", "ROLLED_BACK", ag.quarantine_digest(self.mo2 / "mods" / "EasyNPC Output"), rows, [], []) and "GAME_HEALTH_FAILED_DURING_LOAD" in es["reason"])
        tools = self.mo2 / "tools" / "EasyNPC"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        es["input_fingerprint"] = ag.easynpc_fingerprint(self.ctx)
        self.easy_state.write_text(json.dumps(es), encoding="utf-8")
        hooks = make_hooks(FakeClock())
        hooks.launch = None
        self.assertEqual("REJECTED", ag.autogen_easynpc(self.ctx, {"enabled": True}, hooks, snapshot=None, restore=None)["status"])
        rec = self.mo2 / "mods" / "EasyNPC Output" / ".modops-autogen.json"
        rec.write_text('{"v":2}', encoding="utf-8")
        self.assertNotEqual(q["EasyNPC Output"], ag.quarantine_digest(rec.parent))
        self.setUp()
        st._quarantine(self.ctx, ["EasyNPC Output"])
        self.assertEqual((ag.quarantine_digest(self.mo2 / "mods" / "EasyNPC Output"), (True, "AUTOGEN_OUTPUT"), (False, "NOT_A_CATALOGUE_MOD")), (json.loads((self.profile / "modops-quarantine.json").read_text(encoding="utf-8"))["EasyNPC Output"], autodebug.can_quarantine(self.ctx, "EasyNPC Output", []), autodebug.can_quarantine(self.ctx, "Lux", [])))
        src = (ROOT / "tools/modops.py").read_text(encoding="utf-8")
        gate = src[src.index("def run_one_game_stage"):]
        self.assertTrue(gate.index("rollback_fresh_autogen(ctx, report, world)") < gate.index("raise ModopsError(modops_worldqa.crash_message(world))") and 'report["save_check"].get("status") == "FAIL"' in gate)
    def provider(self, mod, dll, extra=""):
        (self.mo2 / "mods" / mod / "SKSE" / "Plugins").mkdir(parents=True)
        (self.mo2 / "mods" / mod / "SKSE" / "Plugins" / dll).write_bytes(b"x")
        (self.profile / "modlist.txt").write_text(f"+EasyNPC Output\n+DynDOLOD Output - E115\n{extra}+Lux\n+{mod}\n", encoding="utf-8")
    def test_dll_dialog_keeps_unimplicated_outputs(self):
        self.provider("SCAR AE Support", "SCAR.dll")
        ag.write_pending_lod(self.ctx, self.ctx._autogen_fresh)
        world = {"status": "CRASH", "reason": "DLL_DIALOG", "dlls": ["SCAR"]}
        self.assertEqual([], modops.rollback_fresh_autogen(self.ctx, {"save_check": {}}, world))
        self.assertEqual(("+EasyNPC Output\n+DynDOLOD Output - E115\n+Lux\n+SCAR AE Support\n", "CURRENT", "CURRENT", ["EasyNPC Output", "DynDOLOD Output - E115"], False, True),
                         ((self.profile / "modlist.txt").read_text(encoding="utf-8"), json.loads(self.easy_state.read_text(encoding="utf-8"))["status"], json.loads(self.lod_state.read_text(encoding="utf-8"))["status"],
                          [r["mod"] for r in self.ctx._autogen_fresh], (self.profile / "modops-quarantine.json").exists(), (self.profile / ag.PENDING_LOD_FILE).exists()))
        self.setUp()
        (self.mo2 / "mods" / "TexGen Output").mkdir()
        (tex := self.profile / "modops-texgen-auto.json").write_text('{"status": "CURRENT"}', encoding="utf-8")
        ag.register_fresh_output(self.ctx, "TexGen Output", "lod", tex, "f3")
        self.provider("DynDOLOD DLL NG", "DynDOLOD.dll", extra="+TexGen Output\n")
        ag.write_pending_lod(self.ctx, self.ctx._autogen_fresh)
        rows = modops.rollback_fresh_autogen(self.ctx, {"save_check": {}}, {"status": "CRASH", "reason": "DLL_DIALOG", "dlls": ["DynDOLOD"]})
        self.assertEqual(({"DynDOLOD Output - E115", "TexGen Output"}, ["EasyNPC Output"], False, "CURRENT", "ROLLED_BACK"),
                         ({r["mod"] for r in rows}, [r["mod"] for r in self.ctx._autogen_fresh], (self.profile / ag.PENDING_LOD_FILE).exists(), json.loads(self.easy_state.read_text(encoding="utf-8"))["status"], json.loads(tex.read_text(encoding="utf-8"))["status"]))
        for dlls, save, dll in ((["Ghost"], {}, "SCAR.dll"), (["ucrtbase.dll"], {}, "ucrtbase.dll"), ([], {}, "SCAR.dll"), (["SCAR"], {"status": "FAIL", "reason": "X"}, "SCAR.dll")):
            self.setUp()
            self.provider("SCAR AE Support", dll)
            rows = modops.rollback_fresh_autogen(self.ctx, {"save_check": save}, {"status": "CRASH", "reason": "DLL_DIALOG", "dlls": dlls})
            self.assertEqual(({"EasyNPC Output", "DynDOLOD Output - E115"}, []), ({r["mod"] for r in rows}, self.ctx._autogen_fresh), dlls)
class UiTreeEvidenceTests(unittest.TestCase):
    TREE = [{"depth": 0, "name": "Module Selection", "id": "", "type": "ControlType.Window", "class": "TfrmModuleSelect"}, {"depth": 1, "name": "OK", "id": "1", "type": "ControlType.Button", "class": "TButton", "enabled": False}]
    def test_ui_tree_evidence_normalize_and_ps1(self):
        class TreeUia:
            def __init__(self, tree): self.tree = tree
            def run(self, spec): return {"ok": False, "steps": [{"op": "click", "name": "Start", "ok": False, "error": "element not found: Start"}], "tree": self.tree}
        with self.assertRaises(gr.AutogenError) as caught:
            gr.run_ui(make_hooks(FakeClock(), uia_driver=TreeUia([self.TREE])), {"steps": []}, "texgen start")
        self.assertTrue(caught.exception.ui_tree == self.TREE and "element not found: Start" in str(caught.exception))
        with tempfile.TemporaryDirectory() as tmp:
            ev = Path(tmp) / "texgen-evidence.json"
            tool = {"label": "texgen", "exe": "TexGen.exe", "process": "TexGenx64", "title_regex": "TexGen", "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}], "log_path": "x", "success_regex": "Done", "failure_regex": None, "timeout_seconds": 10}
            self.assertRaises(gr.AutogenError, lambda: gr.run_gui_tool(make_hooks(FakeClock(), uia_driver=TreeUia(self.TREE)), tool, evidence_path=ev))
            data = json.loads(ev.read_text(encoding="utf-8"))
        self.assertEqual(("FAILED", "ControlType.Button", "TButton", 500, []), (data["status"], data["ui_tree"][1]["type"], data["ui_tree"][1]["class"], len(gr.normalize_ui_tree([[{"name": str(i)} for i in range(900)], "junk", None], limit=500)), gr.normalize_ui_tree(None)))
        raw = (ROOT / "tools/uia/Drive-Window.ps1").read_bytes()
        text = raw.decode("utf-8-sig")
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and all(n in text for n in ("function Get-UiTree", "function Find-StepScope", "function Invoke-ClickWithRetry", "function Normalize-UiName", "ControlType.ProgrammaticName", "ControlType.ListItem", "PostMessageW", "0x00F5", "AutomationId", "$report.tree = @(Get-UiTree", '-replace "&", ""')) and text.index("function Normalize-UiName") < text.index("$spec = Get-Content"))
        start = ag.ui_steps("texgen", "High", ["Tamriel"])["start_steps"][0]
        self.assertTrue(start["window"] == "TexGen Options" and "&Start" in start["fallbacks"])
