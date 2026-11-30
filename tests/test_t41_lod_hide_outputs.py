"""T41: previous LOD outputs hidden from the VFS while generating; tool dialogs never answered."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_t35_no_manual as _t35  # noqa: E402

import modops_autogen as ag  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_uia as uia  # noqa: E402
import modops_worldqa as wq  # noqa: E402

DIALOG = ("TexGen: Found stitched object LOD textures from earlier TexGen generation installed "
          "in game folder. [buttons: Ignore, Exit TexGen]")
MODLIST = ("+Lux\n+DynDOLOD Output - E115\n+TexGen Output - E114\n"
           "+xLODGen Terrain Output - E113\n-Other Output\n")


class HideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name)
        (self.profile / "modlist.txt").write_bytes(MODLIST.encode())
        (self.profile / "plugins.txt").write_bytes(b"*DynDOLOD.esp\r\n")

    def test_hides_old_outputs_and_restores_bytes(self):
        bases = ag.hidden_outputs(["texgen", "xlodgen", "dyndolod"])
        with ag.LodOutputsHidden(self.profile, bases) as hidden:
            text = (self.profile / "modlist.txt").read_text()
            self.assertIn("-DynDOLOD Output - E115\n", text)
            self.assertIn("-TexGen Output - E114\n", text)
            self.assertIn("-xLODGen Terrain Output - E113\n", text)
            self.assertIn("+Lux\n", text)
            self.assertEqual(3, len(hidden.hidden))
        self.assertEqual(MODLIST.encode(), (self.profile / "modlist.txt").read_bytes())
        self.assertEqual([], list(self.profile.glob("*.modops-worldqa*")))

    def test_fresh_outputs_stay_visible_for_later_tools(self):
        with ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["dyndolod"])):
            text = (self.profile / "modlist.txt").read_text()
            self.assertIn("-DynDOLOD Output - E115\n", text)
            self.assertIn("+TexGen Output - E114\n", text)
            self.assertIn("+xLODGen Terrain Output - E113\n", text)

    def test_restores_after_error_and_self_heals_after_kill(self):
        with self.assertRaises(RuntimeError):
            with ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["dyndolod"])):
                raise RuntimeError("boom")
        self.assertEqual(MODLIST.encode(), (self.profile / "modlist.txt").read_bytes())
        hider = ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["texgen"]))
        hider.__enter__()  # simulated hard kill: __exit__ never runs
        self.assertNotEqual(MODLIST.encode(), (self.profile / "modlist.txt").read_bytes())
        self.assertIn("modlist.txt", wq.restore_stale_overrides(self.profile))
        self.assertEqual(MODLIST.encode(), (self.profile / "modlist.txt").read_bytes())
        self.assertEqual(b"*DynDOLOD.esp\r\n", (self.profile / "plugins.txt").read_bytes())

    def test_deactivates_plugins_that_master_lod_outputs_then_restores(self):
        orig = b"*DynDOLOD.esp\r\n*ModOps - CHT Fill - X.esp\r\n*Other.esp\r\n"
        (self.profile / "plugins.txt").write_bytes(orig)
        with ag.LodOutputsHidden(self.profile, [], ["ModOps - CHT Fill - X.esp"]):
            self.assertEqual(b"*DynDOLOD.esp\r\nModOps - CHT Fill - X.esp\r\n*Other.esp\r\n",
                             (self.profile / "plugins.txt").read_bytes())
        self.assertEqual(orig, (self.profile / "plugins.txt").read_bytes())

    def test_dependent_plugin_files_are_vfs_hidden_then_restored(self):
        mod = self.profile / "mods" / "Fill"
        mod.mkdir(parents=True)
        plugin = mod / "ModOps - CHT Fill - X.esp"
        plugin.write_bytes(b"P")
        (self.profile / "plugins.txt").write_bytes(b"*ModOps - CHT Fill - X.esp\r\n")
        with self.assertRaises(RuntimeError):
            with ag.LodOutputsHidden(self.profile, [], [plugin]):
                self.assertFalse(plugin.exists())
                self.assertTrue(plugin.with_name(plugin.name + ".mohidden").is_file())
                raise RuntimeError("tool failed")
        self.assertEqual(b"P", plugin.read_bytes())
        self.assertFalse(plugin.with_name(plugin.name + ".mohidden").exists())

    def test_dependents_are_returned_as_paths(self):
        import struct
        mo2 = self.profile / "mo2"
        (mo2 / "mods" / "Fill").mkdir(parents=True)
        (self.profile / "modlist.txt").write_bytes(b"+Fill\n")
        sub = b"MAST" + struct.pack("<H", 13) + b"DynDOLOD.esp\0"
        (mo2 / "mods" / "Fill" / "A.esp").write_bytes(b"TES4" + struct.pack("<IIII", len(sub), 0, 0, 0)
                                                     + struct.pack("<I", 0) + sub)
        ctx = type("C", (), {"mo2": mo2, "profile_dir": self.profile})()
        self.assertEqual([mo2 / "mods" / "Fill" / "A.esp"], ag.lod_output_dependents(ctx))
        # A go killed mid-LOD left the rename behind: the next scan restores it.
        a = mo2 / "mods" / "Fill" / "A.esp"
        a.rename(a.with_name("A.esp.mohidden"))
        self.assertEqual([a], ag.lod_output_dependents(ctx))
        self.assertTrue(a.is_file())

    def test_hidden_stale_generator_copy_is_not_restored_as_a_killed_run_leftover(self):
        import struct
        mo2 = self.profile / "mo2"
        folder = mo2 / "mods" / "Overlay"
        folder.mkdir(parents=True)
        (self.profile / "modlist.txt").write_bytes(b"+Overlay\n")
        sub = b"MAST" + struct.pack("<H", 13) + b"DynDOLOD.esm\0"
        stale = folder / "DynDOLOD.esp.mohidden"
        stale.write_bytes(b"TES4" + struct.pack("<IIII", len(sub), 0, 0, 0) + struct.pack("<I", 0) + sub)
        ctx = type("C", (), {"mo2": mo2, "profile_dir": self.profile})()
        self.assertEqual([], ag.lod_output_dependents(ctx))
        self.assertTrue(stale.is_file())
        self.assertFalse((folder / "DynDOLOD.esp").exists())

    def test_error_pane_reaches_the_driver_and_fails_the_start_step(self):
        tool = DialogTests().tool()
        tool["error_pane"] = "Exit DynDOLOD"
        self.assertEqual("Exit DynDOLOD", ag.DEFAULT_TOOLS["dyndolod"]["error_pane"])
        specs = []

        class Driver(_t35.FakeUia):
            def run(self, spec):
                specs.append(spec)
                return {"ok": False, "steps": [{"op": "click", "ok": False, "error":
                        "tool dialog: DynDOLOD: Found X.esp. It contains DynDOLOD.esp as a master."}]}

        hooks = _t35.make_hooks(_t35.FakeClock(), uia_driver=Driver())
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(gr.AutogenError, "UI_STEP_FAILED: texgen start: tool dialog: .*Found X"):
                gr.run_gui_tool(hooks, tool, evidence_path=Path(folder) / "e.json")
        self.assertEqual("Exit DynDOLOD", specs[0]["error_pane"])
        self.assertEqual([4242], hooks.terminated)
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIn("Get-ErrorPaneText", text)

    def test_modal_error_line_fails_fast_but_file_not_found_does_not(self):
        import re
        bad = re.compile(ag.DEFAULT_TOOLS["dyndolod"]["failure_regex"])
        self.assertTrue(bad.search("[00:05] Error: Found X.esp. It contains DynDOLOD.esp as a master."))
        self.assertTrue(bad.search("Error: Found X.esp. Remove it."))
        self.assertFalse(bad.search("[01:03] <Error: File not found textures/a.dds. Used by b.nif>"))
        self.assertFalse(bad.search("Error: File not found textures/a.dds"))

def _lod_case():
    class Case(_t35.LodAutomationTests):
        def runTest(self):
            pass

    case = Case()
    case.setUp()
    (case.profile / "modlist.txt").write_text(
        "\n".join(["+Lux", "+DynDOLOD Output", "+TexGen Output", "+xLODGen Terrain Output", ""]),
        encoding="utf-8")
    for name in ("DynDOLOD Output", "TexGen Output", "xLODGen Terrain Output"):
        case.add_mod(name, files=["old.bin"])
    case.tools_installed()
    return case


class LodRunTests(unittest.TestCase):
    def setUp(self):
        self.case = _lod_case()
        self.addCleanup(self.case.doCleanups)

    def test_each_tool_sees_only_fresh_outputs(self):
        case = self.case
        hooks = case.hooks_for_success()
        seen = {}
        inner = hooks.launch

        def launch(exe, args):
            rows = (case.profile / "modlist.txt").read_text().splitlines()
            seen[Path(exe).stem.lower()] = rows
            return inner(exe, args)

        hooks.launch = launch
        original = (case.profile / "modlist.txt").read_bytes()
        result = case.run_lod(hooks)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual(["+Lux", "-DynDOLOD Output", "-TexGen Output", "-xLODGen Terrain Output"],
                         seen["texgen"])
        self.assertEqual(["+Lux", "-DynDOLOD Output", "+TexGen Output", "-xLODGen Terrain Output"],
                         seen["xlodgen"])
        self.assertEqual(["+Lux", "-DynDOLOD Output", "+TexGen Output", "+xLODGen Terrain Output"],
                         seen["dyndolod"])
        self.assertEqual(original, (case.profile / "modlist.txt").read_bytes())
        self.assertEqual(3, len(result["tools"]))

    def test_failed_run_restores_modlist_and_records_failure(self):
        case = self.case
        hooks = case.hooks_for_success()
        original = (case.profile / "modlist.txt").read_bytes()
        hooks.uia = _t35.FakeUia(fail_on="Start")
        result = case.run_lod(hooks)
        self.assertEqual("FAILED", result["status"])
        self.assertEqual(original, (case.profile / "modlist.txt").read_bytes())
        self.assertTrue((case.mo2 / "mods" / "TexGen Output" / "old.bin").is_file())  # not deleted


class DialogUia(_t35.FakeUia):
    def __init__(self):
        super().__init__()
        self.dialogs = 0

    def dialog(self, spec):
        self.dialogs += 1
        return DIALOG if self.dialogs >= 2 else ""


class DialogTests(unittest.TestCase):
    def tool(self):
        return {"label": "texgen", "exe": "TexGen.exe", "args": [], "process": "TexGen64",
                "title_regex": "TexGen", "setup_steps": [],
                "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": "log.txt",
                "success_regex": r"Done", "failure_regex": r"fatal", "timeout_seconds": 3600}

    def test_dialog_is_failure_evidence_and_never_clicked(self):
        clock = _t35.FakeClock()
        driver = DialogUia()
        hooks = _t35.make_hooks(clock, logs={"log.txt": "working\n"}, uia_driver=driver)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(gr.AutogenError, "TOOL_DIALOG") as ctx:
                gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
            self.assertIn("Found stitched object LOD textures", str(ctx.exception))
            saved = (Path(folder) / "e.json").read_text()
            self.assertIn("Found stitched", saved)
            self.assertIn('"status": "FAILED"', saved)
        clicked = [s.get("name") for spec in driver.specs for s in spec["steps"] if s["op"] == "click"]
        self.assertNotIn("Ignore", clicked)
        self.assertEqual(["Start"], clicked)
        self.assertEqual([4242], hooks.terminated)

    def test_fake_without_dialog_probe_still_waits_for_log(self):
        clock = _t35.FakeClock()
        hooks = _t35.make_hooks(clock, logs={"log.txt": "Done\n"})
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual("SUCCESS", gr.run_gui_tool(
                hooks, self.tool(), evidence_path=Path(folder) / "e.json")["status"])

    def test_autogen_records_dialog_without_failing_go(self):
        case = _lod_case()
        self.addCleanup(case.doCleanups)
        hooks = _t35.make_hooks(case.clock, uia_driver=DialogUia())  # log never reaches Done
        result = case.run_lod(hooks)
        self.assertEqual("FAILED", result["status"])
        self.assertIn("TOOL_DIALOG", result["error"])

    def test_uia_dialog_op_is_valid_and_script_never_invokes_ignore(self):
        uia.validate_spec({"process": "TexGen64", "steps": [{"op": "dialog"}]})
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIn('"dialog"', text)
        self.assertNotIn('name = "Ignore"', text)

    def test_powershell_dialog_returns_scan_text(self):
        import subprocess

        def runner(command, **kw):
            payload = ('{"ok":false,"steps":[{"op":"dialog","ok":false,"error":"tool dialog: '
                       + DIALOG + '"}]}')
            return subprocess.CompletedProcess(command, 2, stdout=payload, stderr="")

        text = uia.UiaPowerShell(runner=runner).dialog({"process": "TexGen64"})
        self.assertIn("Found stitched", text)


class FixTests(unittest.TestCase):
    def runner(self, payload=None, exc=None):
        import subprocess

        def run(command, **kw):
            if exc:
                raise exc
            return subprocess.CompletedProcess(command, 2, stdout=payload, stderr="")
        return uia.UiaPowerShell(runner=run)

    def test_non_dialog_scan_error_is_not_a_dialog(self):
        payload = '{"ok":false,"steps":[{"op":"dialog","ok":false,"error":"Access is denied"}]}'
        self.assertEqual("", self.runner(payload).dialog({"process": "TexGen64"}))

    def test_scan_timeout_and_errors_return_empty(self):
        import subprocess
        for exc in (subprocess.TimeoutExpired("ps", 60), OSError("boom")):
            self.assertEqual("", self.runner(exc=exc).dialog({"process": "TexGen64"}))

    def test_closure_swallows_probe_exceptions(self):
        class Boom(_t35.FakeUia):
            def dialog(self, spec):
                raise RuntimeError("scan crashed")

        clock = _t35.FakeClock()
        hooks = _t35.make_hooks(clock, logs={"log.txt": "working"}, uia_driver=Boom())
        tool = DialogTests().tool()
        tool["success_regex"] = "never"
        tool["timeout_seconds"] = 40
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(gr.AutogenError, "GENERATION_TIMEOUT"):
                gr.run_gui_tool(hooks, tool, evidence_path=Path(folder) / "e.json")

    def test_hidden_outputs_honour_overridden_output_mod(self):
        built = [{"key": "texgen", "output_mod": "My TexGen"}]
        self.assertEqual(["My TexGen"], ag.hidden_outputs(built))

    def test_script_limits_dialogs_to_message_boxes_or_modal(self):
        text = uia.SCRIPT.read_text(encoding="utf-8-sig")
        self.assertIn("IsModal", text)
        self.assertIn("TMessageForm", text)
        self.assertNotIn("(@($buttons | Where-Object { $_ -match \"^&?(Ignore", text.split("$modal -and")[0])

    def test_failed_restore_warns_and_keeps_sidecar(self):
        import io
        import contextlib
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "modlist.txt").write_bytes(MODLIST.encode())
            hider = ag.LodOutputsHidden(profile, ag.hidden_outputs(["texgen"]))
            hider.__enter__()
            out = io.StringIO()
            with mock.patch.object(wq, "restore_stale", side_effect=PermissionError("locked")):
                with contextlib.redirect_stdout(out), self.assertRaises(OSError):
                    hider.__exit__(None, None, None)
            self.assertIn("WARNING", out.getvalue())
            self.assertIn("modlist.txt", out.getvalue())
            self.assertTrue(list(profile.glob("modlist.txt.modops-worldqa*")))
            wq.restore_stale_overrides(profile)

    def test_run_autogen_tolerates_stale_restore_error(self):
        import inspect
        import modops
        src = inspect.getsource(modops.run_autogen)
        head = src[:src.index("hooks = autogen.default_hooks")]
        self.assertIn("except OSError", head)
        self.assertIn("restore_stale_overrides", head)


if __name__ == "__main__":
    unittest.main()
