from fixture import po, put, rbytes, rtxt, md, ae, ain, at
import contextlib, io, re, struct, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock
import fixture
import test_t35_no_manual as _t35  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_uia as uia  # noqa: E402
import modops_worldqa as wq  # noqa: E402

DIALOG = "TexGen: Found stitched object LOD textures from earlier TexGen generation installed in game folder. [buttons: Ignore, Exit TexGen]"
MODLIST = "+Lux\n+DynDOLOD Output - E115\n+TexGen Output - E114\n+xLODGen Terrain Output - E113\n-Other Output\n"

class HideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.profile = Path(self.tmp.name)
        put(self.profile / "modlist.txt", MODLIST.encode())
        put(self.profile / "plugins.txt", b"*DynDOLOD.esp\r\n")

    def test_hiding_restoring_and_self_heal(self):
        with ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["texgen", "xlodgen", "dyndolod"])) as hidden:
            text = rtxt(self.profile / "modlist.txt")
            for line in ("-DynDOLOD Output - E115\n", "-TexGen Output - E114\n", "-xLODGen Terrain Output - E113\n", "+Lux\n"): ain(line, text)
            ae(3, len(hidden.hidden))
        ae((MODLIST.encode(), []), (rbytes(self.profile / "modlist.txt"), list(self.profile.glob("*.modops-worldqa*"))))
        with ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["dyndolod"])):
            text2 = rtxt(self.profile / "modlist.txt")
            at("-DynDOLOD Output - E115\n" in text2 and "+TexGen Output - E114\n" in text2 and "+xLODGen Terrain Output - E113\n" in text2)
        with self.assertRaises(RuntimeError), ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["dyndolod"])): raise RuntimeError("boom")
        ae(MODLIST.encode(), rbytes(self.profile / "modlist.txt"))
        ag.LodOutputsHidden(self.profile, ag.hidden_outputs(["texgen"])).__enter__()
        at(
            (MODLIST.encode()) != (rbytes(self.profile / "modlist.txt")) and ("modlist.txt") in (wq.restore_stale_overrides(self.profile))
            and ((MODLIST.encode(), b"*DynDOLOD.esp\r\n")) == ((rbytes(self.profile / "modlist.txt"), rbytes(self.profile / "plugins.txt")))
        )

    def test_dependent_plugins_and_stale_hidden_copies(self):
        orig = b"*DynDOLOD.esp\r\n*ModOps - CHT Fill - X.esp\r\n*Other.esp\r\n"
        put(self.profile / "plugins.txt", orig)
        with ag.LodOutputsHidden(self.profile, [], ["ModOps - CHT Fill - X.esp"]):
            ae(b"*DynDOLOD.esp\r\nModOps - CHT Fill - X.esp\r\n*Other.esp\r\n", rbytes(self.profile / "plugins.txt"))
        ae(orig, rbytes(self.profile / "plugins.txt"))
        mod = self.profile / 'mods/Fill'
        md(mod)
        plugin = mod / "ModOps - CHT Fill - X.esp"
        put(plugin, b"P")
        put(self.profile / "plugins.txt", b"*ModOps - CHT Fill - X.esp\r\n")
        with self.assertRaises(RuntimeError), ag.LodOutputsHidden(self.profile, [], [plugin]):
            at(not plugin.exists() and plugin.with_name(plugin.name + ".mohidden").is_file())
            raise RuntimeError("tool failed")
        at((b"P") == (rbytes(plugin)) and not (plugin.with_name(plugin.name + ".mohidden").exists()))
        mo2 = self.profile / "mo2"
        md(mo2 / 'mods/Fill')
        put(self.profile / "modlist.txt", b"+Fill\n")
        sub = b"MAST" + struct.pack("<H", 13) + b"DynDOLOD.esp\0"
        a = mo2 / 'mods/Fill/A.esp'
        put(a, b"TES4" + struct.pack("<IIII", len(sub), 0, 0, 0) + struct.pack("<I", 0) + sub)
        ctx = type("C", (), {"mo2": mo2, "profile_dir": self.profile})()
        ae([a], ag.lod_output_dependents(ctx))
        a.rename(a.with_name("A.esp.mohidden"))
        ae(([a], True), (ag.lod_output_dependents(ctx), a.is_file()))
        folder = mo2 / 'mods/Overlay'
        md(folder)
        put(self.profile / "modlist.txt", b"+Overlay\n")
        sub2 = b"MAST" + struct.pack("<H", 13) + b"DynDOLOD.esm\0"
        stale = folder / "DynDOLOD.esp.mohidden"
        put(stale, b"TES4" + struct.pack("<IIII", len(sub2), 0, 0, 0) + struct.pack("<I", 0) + sub2)
        ae(([], True), (ag.lod_output_dependents(ctx), stale.is_file() and not (folder / "DynDOLOD.esp").exists()))

    def test_error_pane_and_modal_regex(self):
        tool, specs = DialogTests().tool(), []
        tool["error_pane"] = "Exit DynDOLOD"
        ae("Exit DynDOLOD", ag.DEFAULT_TOOLS["dyndolod"]["error_pane"])
        class Driver(_t35.FakeUia):
            def run(self, spec):
                specs.append(spec)
                return {"ok": False, "steps": [{"op": "click", "ok": False, "error": "tool dialog: DynDOLOD: Found X.esp. It contains DynDOLOD.esp as a master."}]}
        hooks = _t35.make_hooks(_t35.FakeClock(), uia_driver=Driver())
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(gr.AutogenError, "UI_STEP_FAILED: texgen start: tool dialog: .*Found X"):
            gr.run_gui_tool(hooks, tool, evidence_path=Path(folder) / "e.json")
        at(
            (("Exit DynDOLOD", [4242])) == ((specs[0]["error_pane"], hooks.terminated)) and ("Get-ErrorPaneText") in (uia.SCRIPT.read_text("utf-8-sig"))
        )
        bad = re.compile(ag.DEFAULT_TOOLS["dyndolod"]["failure_regex"])
        at(
            (bad.search("[00:05] Error: Found X.esp. It contains DynDOLOD.esp as a master.") and bad.search("Error: Found X.esp. Remove it."))
            and not (bad.search("[01:03] <Error: File not found textures/a.dds. Used by b.nif>") or bad.search("Error: File not found textures/a.dds"))
        )

def _lod_case():
    case = type("Case", (_t35.LodAutomationTests,), {"runTest": lambda self: None})()
    case.setUp()
    put(case.profile / "modlist.txt", "+Lux\n+DynDOLOD Output\n+TexGen Output\n+xLODGen Terrain Output\n")
    for name in ("DynDOLOD Output", "TexGen Output", "xLODGen Terrain Output"): case.add_mod(name, files=["old.bin"])
    case.tools_installed()
    return case

class LodRunTests(unittest.TestCase):
    def setUp(self):
        self.case = _lod_case()
        self.addCleanup(self.case.doCleanups)
    def test_each_tool_sees_only_fresh_outputs_and_failure_restores(self):
        case = self.case
        hooks = case.hooks_for_success()
        seen = {}
        inner = hooks.launch
        hooks.launch = lambda exe, args: (seen.__setitem__(Path(exe).stem.lower(), rtxt(case.profile / "modlist.txt").splitlines()), inner(exe, args))[1]
        original = rbytes(case.profile / "modlist.txt")
        result = case.run_lod(hooks)
        ae(("CURRENT", ["+Lux", "-DynDOLOD Output", "-TexGen Output", "-xLODGen Terrain Output"],
                          ["+Lux", "-DynDOLOD Output", "+TexGen Output", "-xLODGen Terrain Output"],
                          ["+Lux", "-DynDOLOD Output", "+TexGen Output", "+xLODGen Terrain Output"], original, 3),
                         (result["status"], seen["texgen"], seen["xlodgenx64"], seen["dyndolod"], rbytes(case.profile / "modlist.txt"),
                             len(result["tools"])), result)
        case2 = _lod_case()
        self.addCleanup(case2.doCleanups)
        hooks2 = case2.hooks_for_success()
        hooks2.uia = _t35.FakeUia(fail_on="Start")
        res2 = case2.run_lod(hooks2)
        ae(("FAILED", original, True), (res2["status"], rbytes(case2.profile / "modlist.txt"),
            (case2.mo2 / 'mods/TexGen Output/old.bin').is_file()))

class DialogUia(_t35.FakeUia):
    def __init__(self):
        super().__init__()
        self.dialogs = 0
    def dialog(self, spec):
        self.dialogs += 1
        return DIALOG if self.dialogs >= 2 else ""

class DialogTests(unittest.TestCase):
    def tool(self):
        return {"label": "texgen", "exe": "TexGen.exe", "args": [], "process": "TexGen64", "title_regex": "TexGen",
                "setup_steps": [], "start_steps": [{"op": "click", "name": "Start"}], "finish_steps": [{"op": "click", "name": "Exit"}],
                "log_path": "log.txt", "success_regex": r"Done", "failure_regex": r"fatal", "timeout_seconds": 3600}
    def test_dialog_evidence_and_no_probe_pass(self):
        driver = DialogUia()
        hooks = _t35.make_hooks(_t35.FakeClock(), logs={"log.txt": "working\n"}, uia_driver=driver)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(gr.AutogenError, "TOOL_DIALOG") as ctx:
                gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
            saved = rtxt(Path(folder) / "e.json")
            at("Found stitched object LOD textures" in str(ctx.exception) and "Found stitched" in saved and '"status": "FAILED"' in saved)
        ae((["Start"], [4242]), ([s.get("name") for spec in driver.specs for s in spec["steps"] if s["op"] == "click"], hooks.terminated))
        hooks2 = _t35.make_hooks(_t35.FakeClock(), logs={"log.txt": "Done\n"})
        with tempfile.TemporaryDirectory() as folder:
            ae("SUCCESS", gr.run_gui_tool(hooks2, self.tool(), evidence_path=Path(folder) / "e.json")["status"])
        case = _lod_case()
        self.addCleanup(case.doCleanups)
        res = case.run_lod(_t35.make_hooks(case.clock, uia_driver=DialogUia()))
        at(res["status"] == "FAILED" and "TOOL_DIALOG" in res["error"])
    def test_uia_dialog_script_and_powershell_probe(self):
        uia.validate_spec({"process": "TexGen64", "steps": [{"op": "dialog"}]})
        text = uia.SCRIPT.read_text("utf-8-sig")
        at('"dialog"' in text and 'name = "Ignore"' not in text)
        runner = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2, stdout='{"ok":false,"steps":[{"op":"dialog","ok":false,"error":"tool dialog: ' + DIALOG + '"}]}', stderr="")
        ain("Found stitched", uia.UiaPowerShell(runner=runner).dialog({"process": "TexGen64"}))

class FixTests(unittest.TestCase):
    def runner(self, payload=None, exc=None):
        def run(cmd, **kw):
            if exc: raise exc
            return subprocess.CompletedProcess(cmd, 2, stdout=payload, stderr="")
        return uia.UiaPowerShell(runner=run)
    def test_probe_errors_and_guards(self):
        ae("", self.runner('{"ok":false,"steps":[{"op":"dialog","ok":false,"error":"Access is denied"}]}').dialog({"process": "TexGen64"}))
        for exc in (subprocess.TimeoutExpired("ps", 60), OSError("boom")): ae("", self.runner(exc=exc).dialog({"process": "TexGen64"}))
        class Boom(_t35.FakeUia):
            def dialog(self, spec): raise RuntimeError("scan crashed")
        tool = DialogTests().tool()
        tool.update(success_regex="never", timeout_seconds=40)
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(gr.AutogenError, "GENERATION_TIMEOUT"):
            gr.run_gui_tool(_t35.make_hooks(_t35.FakeClock(), logs={"log.txt": "working"}, uia_driver=Boom()), tool, evidence_path=Path(folder) / "e.json")
        ae(["My TexGen"], ag.hidden_outputs([{"key": "texgen", "output_mod": "My TexGen"}]))
        text = uia.SCRIPT.read_text("utf-8-sig")
        at(
            ('IsModal' in text and 'TMessageForm' in text) and ('(@($buttons | Where-Object { $_ -match "^&?(Ignore' not in text.split('$modal -and')[0])
        )
    def test_failed_restore_and_autogen_tolerance(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            put(profile / "modlist.txt", MODLIST.encode())
            hider = ag.LodOutputsHidden(profile, ag.hidden_outputs(["texgen"]))
            hider.__enter__()
            out = io.StringIO()
            with po(wq, "restore_stale", se=PermissionError("locked")), contextlib.redirect_stdout(out), self.assertRaises(OSError):
                hider.__exit__(None, None, None)
            at("WARNING" in out.getvalue() and "modlist.txt" in out.getvalue() and list(profile.glob("modlist.txt.modops-worldqa*")))
            wq.restore_stale_overrides(profile)
