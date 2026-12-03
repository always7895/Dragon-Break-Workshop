"""T39: QA grass off, staged DynDOLOD/TexGen, persisted UI tree, tree-wide UIA, EasyNPC cause."""
import json, struct, sys, tempfile, unittest, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops_autogen as ag, modops_easynpc_check as chk, modops_gui_run as gr, modops_worldqa as wq, test_t35_no_manual as _t35  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CHT_NAME = "寒霜\0".encode("utf-8")
_sub = lambda tag, payload: tag + struct.pack("<H", len(payload)) + payload

def _plugin(path, localized, full_payloads, compress=False):
    records = b""
    for index, payload in enumerate(full_payloads):
        body, flags = _sub(b"EDID", b"N%d\0" % index) + _sub(b"FULL", payload), 0
        if compress:
            body, flags = struct.pack("<I", len(body)) + zlib.compress(body), 0x40000
        records += b"NPC_" + struct.pack("<IIIIHH", len(body), flags, 0x800 + index, 0, 0, 0) + body
    group = b"GRUP" + struct.pack("<I", 24 + len(records)) + b"NPC_" + b"\0" * 12 + records
    head = _sub(b"HEDR", struct.pack("<fII", 1.7, 1, 0x800))
    Path(path).write_bytes(b"TES4" + struct.pack("<IIIIHH", len(head), 0x80 if localized else 0, 0, 0, 0, 0) + head + group)

def _lod_case():
    class Case(_t35.LodAutomationTests):
        runTest = lambda self: None
    case = Case()
    case.setUp()
    return case

class T39Tests(unittest.TestCase):
    def test_qa_grass_and_staged_tools(self):
        overrides = wq.ini_overrides()
        prefs = overrides["SkyrimPrefs.ini"]
        self.assertEqual(("0", "0", False, 1), (prefs[("Grass", "bAllowCreateGrass")], prefs[("Grass", "bAllowLoadGrass")], any(k[0] == "Grass" for k in overrides["Skyrim.ini"]), (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8").count("ini_overrides().items()")))
        with tempfile.TemporaryDirectory() as tmp:
            p, orig = Path(tmp) / "SkyrimPrefs.ini", b"[Grass]\r\nbAllowCreateGrass=1\r\n"
            p.write_bytes(orig)
            with wq.ProfileIni(p, prefs):
                self.assertIn("bAllowCreateGrass = 0", p.read_text(encoding="utf-8"))
            self.assertEqual(orig, p.read_bytes())

            src = Path(tmp) / "mods" / "DynDOLOD Standalone" / "DynDOLOD"
            (src / "Edit Scripts").mkdir(parents=True)
            (src / "TexGenx64.exe").write_bytes(b"exe")
            (src / "Edit Scripts" / "a.pas").write_bytes(b"script")
            (src / "Logs").mkdir()
            (src / "Logs" / "old.txt").write_bytes(b"log")
            ctx = type("C", (), {"tools": Path(tmp) / "tools"})()
            staged = ag.stage_standalone_tool(ctx, src / "TexGenx64.exe")
            self.assertEqual((ctx.tools / ag.STAGED_TOOL_DIR / "TexGenx64.exe", True, False), (staged, (staged.parent / "Edit Scripts" / "a.pas").is_file(), (staged.parent / "Logs").exists()))
            (staged.parent / "TexGen.ini").write_text("mine")
            (src / "TexGen.ini").write_text("shipped!")
            ag.stage_standalone_tool(ctx, src / "TexGenx64.exe")
            self.assertEqual("mine", (staged.parent / "TexGen.ini").read_text())

        case = _lod_case()
        try:
            case.tools_installed()
            hooks, seen = case.hooks_for_success(), []
            inner = hooks.launch
            hooks.launch = lambda exe, args: (seen.append(Path(exe)), inner(exe, args))[-1]
            self.assertEqual("CURRENT", case.run_lod(hooks)["status"])
            st_exes = [p for p in seen if p.name in ("TexGen.exe", "DynDOLOD.exe")]
            self.assertEqual((2, {Path(case.ctx.tools) / ag.STAGED_TOOL_DIR}), (len(st_exes), {p.parent for p in st_exes}))
        finally:
            case.doCleanups()

    def test_ui_tree_persistence_uia_script_and_easynpc_cause(self):
        case = _lod_case()
        try:
            case.tools_installed()
            tree = [{"depth": 0, "name": "TexGen"}, {"depth": 1, "id": "MainInstruction", "name": "Installation path not allowed."}]
            hooks = case.hooks_for_success()
            hooks.uia = type("Uia", (), {"run": lambda s, sp: {"ok": False, "steps": [{"op": "click", "ok": False, "error": "x"}], "tree": tree}})()
            self.assertEqual("FAILED", case.run_lod(hooks)["status"])
            self.assertEqual(tree, json.loads((case.profile / "modops-lod-auto.json").read_text(encoding="utf-8"))["ui_tree"])
        finally:
            case.doCleanups()

        clock, driver = _t35.FakeClock(), _t35.FakeUia()
        hooks = _t35.make_hooks(clock, logs={"log": "Done"}, uia_driver=driver, proc=_t35.FakeProc(pid=777, clock=clock))
        with tempfile.TemporaryDirectory() as tmp:
            gr.run_gui_tool(hooks, {"label": "t", "exe": "t.exe", "process": "T", "log_path": "log", "success_regex": "Done", "failure_regex": None}, evidence_path=Path(tmp) / "e.json")
            p = Path(tmp)
            _plugin(p / "bad.esp", True, [struct.pack("<I", 5), CHT_NAME])
            _plugin(p / "badz.esp", True, [CHT_NAME], True)
            _plugin(p / "good.esp", True, [struct.pack("<I", 5)])
            _plugin(p / "inline.esp", False, [b"abc\0"])
            self.assertEqual((1, 1, 0, 0), tuple(chk.localized_inline_npc_names(p / n) for n in ("bad.esp", "badz.esp", "good.esp", "inline.esp")))
            for m in ("Overlay", "Clean"):
                (p / m).mkdir()
            _plugin(p / "Overlay" / "Patch.esp", True, [CHT_NAME])
            _plugin(p / "Clean" / "Patch.esp", True, [struct.pack("<I", 1)])
            self.assertEqual({"patch.esp": [("Overlay", 1)]}, chk.malformed_sources(p, ["Patch.esp", "Absent.esp"]))
        self.assertTrue(driver.specs and all(s.get("root_pid") == 777 for s in driver.specs))
        ps = (ROOT / "tools" / "uia" / "Drive-Window.ps1").read_text(encoding="utf-8-sig")
        for needle in ("Win32_Process", "root_pid", "MainInstruction", "tool dialog:", '$have.StartsWith($w + " (")'):
            self.assertIn(needle, ps)

if __name__ == "__main__":
    unittest.main()
