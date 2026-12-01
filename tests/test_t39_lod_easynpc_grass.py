"""T39: QA grass off, staged DynDOLOD/TexGen, persisted UI tree, tree-wide UIA, EasyNPC cause."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_t35_no_manual as _t35  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_easynpc_check as chk  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_worldqa as wq  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CHT_NAME = "寒霜\0".encode("utf-8")


def _sub(tag, payload):
    return tag + struct.pack("<H", len(payload)) + payload


def _plugin(path, localized, full_payloads, compress=False):
    records = b""
    for index, payload in enumerate(full_payloads):
        body = _sub(b"EDID", b"N%d\0" % index) + _sub(b"FULL", payload)
        flags = 0
        if compress:
            body = struct.pack("<I", len(body)) + zlib.compress(body)
            flags = 0x40000
        records += b"NPC_" + struct.pack("<IIIIHH", len(body), flags, 0x800 + index, 0, 0, 0) + body
    group = b"GRUP" + struct.pack("<I", 24 + len(records)) + b"NPC_" + b"\0" * 12 + records
    head = _sub(b"HEDR", struct.pack("<fII", 1.7, 1, 0x800))
    tes4 = b"TES4" + struct.pack("<IIIIHH", len(head), 0x80 if localized else 0, 0, 0, 0, 0) + head
    Path(path).write_bytes(tes4 + group)


def _lod_case():
    class Case(_t35.LodAutomationTests):
        def runTest(self):
            pass
    case = Case()
    case.setUp()
    return case


class QaGrassTests(unittest.TestCase):
    def test_grass_is_off_only_in_the_restored_qa_prefs(self):
        overrides = wq.ini_overrides()
        prefs = overrides["SkyrimPrefs.ini"]
        self.assertEqual("0", prefs[("Grass", "bAllowCreateGrass")])
        self.assertEqual("0", prefs[("Grass", "bAllowLoadGrass")])
        self.assertFalse(any(k[0] == "Grass" for k in overrides["Skyrim.ini"]))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SkyrimPrefs.ini"
            original = b"[Grass]\r\nbAllowCreateGrass=1\r\n"
            path.write_bytes(original)
            with wq.ProfileIni(path, prefs):
                self.assertIn("bAllowCreateGrass = 0", path.read_text(encoding="utf-8"))
            self.assertEqual(original, path.read_bytes())

    def test_only_the_qa_launch_uses_the_overrides(self):
        source = (ROOT / "tools" / "modops_worldqa.py").read_text(encoding="utf-8")
        self.assertEqual(1, source.count("ini_overrides().items()"))


class StagedToolTests(unittest.TestCase):
    def test_tool_folder_is_copied_outside_the_mod_and_keeps_local_ini(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "mods" / "DynDOLOD Standalone" / "DynDOLOD"
            (src / "Edit Scripts").mkdir(parents=True)
            (src / "TexGenx64.exe").write_bytes(b"exe")
            (src / "Edit Scripts" / "a.pas").write_bytes(b"script")
            (src / "Logs").mkdir()
            (src / "Logs" / "old.txt").write_bytes(b"log")
            ctx = type("C", (), {"tools": tmp / "tools"})()
            staged = ag.stage_standalone_tool(ctx, src / "TexGenx64.exe")
            self.assertEqual(ctx.tools / ag.STAGED_TOOL_DIR / "TexGenx64.exe", staged)
            self.assertTrue((staged.parent / "Edit Scripts" / "a.pas").is_file())
            self.assertFalse((staged.parent / "Logs").exists())
            (staged.parent / "TexGen.ini").write_text("mine")
            (src / "TexGen.ini").write_text("shipped!")
            ag.stage_standalone_tool(ctx, src / "TexGenx64.exe")
            self.assertEqual("mine", (staged.parent / "TexGen.ini").read_text())

    def test_lod_runs_tools_from_the_staged_folder(self):
        case = _lod_case()
        try:
            case.tools_installed()
            hooks = case.hooks_for_success()
            seen = []
            inner = hooks.launch

            def launch(exe, args):
                seen.append(Path(exe))
                return inner(exe, args)
            hooks.launch = launch
            self.assertEqual("CURRENT", case.run_lod(hooks)["status"])
            staged = [p for p in seen if p.name in ("TexGen.exe", "DynDOLOD.exe")]
            self.assertEqual(2, len(staged))
            for path in staged:
                self.assertEqual(Path(case.ctx.tools) / ag.STAGED_TOOL_DIR, path.parent)
        finally:
            case.doCleanups()


class UiTreePersistenceTests(unittest.TestCase):
    def test_failed_lod_step_keeps_ui_tree_in_the_state_file(self):
        case = _lod_case()
        try:
            case.tools_installed()
            tree = [{"depth": 0, "name": "TexGen"},
                    {"depth": 1, "id": "MainInstruction", "name": "Installation path not allowed."}]

            class Uia:
                def run(self, spec):
                    return {"ok": False, "steps": [{"op": "click", "ok": False, "error": "x"}], "tree": tree}
            hooks = case.hooks_for_success()
            hooks.uia = Uia()
            result = case.run_lod(hooks)
            self.assertEqual("FAILED", result["status"])
            state = json.loads((case.profile / "modops-lod-auto.json").read_text(encoding="utf-8"))
            self.assertEqual(tree, state["ui_tree"])
        finally:
            case.doCleanups()

    def test_launched_pid_reaches_the_uia_spec(self):
        clock = _t35.FakeClock()
        driver = _t35.FakeUia()
        hooks = _t35.make_hooks(clock, logs={"log": "Done"}, uia_driver=driver,
                                proc=_t35.FakeProc(pid=777, clock=clock))
        with tempfile.TemporaryDirectory() as tmp:
            gr.run_gui_tool(hooks, {"label": "t", "exe": "t.exe", "process": "T", "log_path": "log",
                                    "success_regex": "Done", "failure_regex": None},
                            evidence_path=Path(tmp) / "e.json")
        self.assertTrue(driver.specs)
        self.assertTrue(all(s.get("root_pid") == 777 for s in driver.specs))

    def test_script_covers_the_process_tree_and_fails_fast_on_tool_dialogs(self):
        text = (ROOT / "tools" / "uia" / "Drive-Window.ps1").read_text(encoding="utf-8-sig")
        for needle in ("Win32_Process", "root_pid", "MainInstruction", "tool dialog:"):
            self.assertIn(needle, text)

    def test_world_list_rows_match_by_editor_id_prefix(self):
        # Live run 31: rows read "Tamriel (FULL name) - Skyrim.esm [Seasons]", never the bare EditorID.
        text = (ROOT / "tools" / "uia" / "Drive-Window.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('$have.StartsWith($w + " (")', text)


class EasyNpcCauseTests(unittest.TestCase):
    def test_inline_names_in_a_localized_plugin_are_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            _plugin(tmp / "bad.esp", True, [struct.pack("<I", 5), CHT_NAME])
            _plugin(tmp / "badz.esp", True, [CHT_NAME], True)
            _plugin(tmp / "good.esp", True, [struct.pack("<I", 5)])
            _plugin(tmp / "inline.esp", False, [b"abc\0"])
            self.assertEqual(1, chk.localized_inline_npc_names(tmp / "bad.esp"))
            self.assertEqual(1, chk.localized_inline_npc_names(tmp / "badz.esp"))
            self.assertEqual(0, chk.localized_inline_npc_names(tmp / "good.esp"))
            self.assertEqual(0, chk.localized_inline_npc_names(tmp / "inline.esp"))

    def test_malformed_sources_names_the_mod_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            mods = Path(tmp)
            (mods / "Overlay").mkdir()
            (mods / "Clean").mkdir()
            _plugin(mods / "Overlay" / "Patch.esp", True, [CHT_NAME])
            _plugin(mods / "Clean" / "Patch.esp", True, [struct.pack("<I", 1)])
            self.assertEqual({"patch.esp": [("Overlay", 1)]},
                             chk.malformed_sources(mods, ["Patch.esp", "Absent.esp"]))


if __name__ == "__main__":
    unittest.main()
