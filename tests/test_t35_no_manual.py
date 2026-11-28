"""T35: unattended LOD, EasyNPC, HIMBO, grass, new game, classic MCM and patch-hub rules.

Every GUI, process, network and game side effect is a seam; nothing here starts a tool.
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import make_plugin  # noqa: E402
from fixture import FakeMO2, ROOT  # noqa: E402

import modops  # noqa: E402
import modops_autogen as ag  # noqa: E402
import modops_gui_run as gr  # noqa: E402
import modops_newgame as ng  # noqa: E402
import modops_uia as uia  # noqa: E402

# A finished TexGen/DynDOLOD log: the documented end lines (F5 final log gate).
LOD_LOG_OK = ("Done\nTexGen completed successfully\nDynDOLOD plugins generated successfully\n"
              + "".join(f"LODGen generated object LOD for {w} successfully\n" for w in ag.DEFAULT_WORLDSPACES))


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class FakeProc:
    def __init__(self, pid=4242, exits_at=None, clock=None):
        self.pid = pid
        self.exits_at = exits_at
        self.clock = clock

    def poll(self):
        if self.exits_at is not None and self.clock.now() >= self.exits_at:
            return 0
        return None


class FakeUia:
    def __init__(self, fail_on=None):
        self.specs = []
        self.fail_on = fail_on

    def run(self, spec):
        self.specs.append(spec)
        steps = [{"op": s["op"], "name": s.get("name", ""), "ok": self.fail_on is None or s.get("name") != self.fail_on,
                  "error": "element not found: " + str(s.get("name"))} for s in spec["steps"]]
        return {"ok": all(s["ok"] for s in steps), "steps": steps}


def make_hooks(clock, *, logs=None, queue=None, uia_driver=None, proc=None, lease=None):
    logs = logs if logs is not None else {}
    terminated = []
    hooks = gr.Hooks(
        now=clock.now, sleep=clock.sleep,
        fetch_json=(lambda url: queue() if callable(queue) else (queue or {"queue_running": [], "queue_pending": []})),
        lease=lease or (lambda ctx: None),
        launch=lambda exe, args: proc or FakeProc(clock=clock),
        uia=uia_driver or FakeUia(),
        terminate=terminated.append,
        read_text=lambda path: logs.get(str(path), ""))
    hooks.terminated = terminated
    return hooks


class UiaSeamTests(unittest.TestCase):
    def test_script_is_bom_ps51_and_has_no_invoke_expression(self):
        data = uia.SCRIPT.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r\n", data)
        self.assertNotIn(b"Invoke-Expression", data)
        self.assertIn(b"System.Windows.Automation", data)

    def test_validate_spec_rejects_unknown_op_and_missing_name(self):
        with self.assertRaises(ValueError):
            uia.validate_spec({"steps": [{"op": "drag", "name": "x"}]})
        with self.assertRaises(ValueError):
            uia.validate_spec({"steps": [{"op": "click"}]})
        with self.assertRaises(ValueError):  # no target window named
            uia.validate_spec({"steps": [{"op": "wait_window"}]})
        uia.validate_spec({"process": "TexGen64",
                           "steps": [{"op": "wait_window"}, {"op": "click", "name": "Start"}]})

    def test_powershell_runner_parses_last_json_line(self):
        seen = {}

        def runner(command, **kw):
            seen["command"] = command
            return subprocess.CompletedProcess(command, 0, stdout='noise\n{"ok":true,"steps":[]}\n')

        result = uia.UiaPowerShell(runner=runner).run({"process": "P", "steps": [{"op": "wait_window"}]})
        self.assertEqual({"ok": True, "steps": []}, result)
        self.assertIn("-NonInteractive", seen["command"])

    def test_powershell_runner_unreadable_output_fails_closed(self):
        runner = lambda command, **kw: subprocess.CompletedProcess(command, 2, stdout="boom")  # noqa: E731
        result = uia.UiaPowerShell(runner=runner).run({"process": "P", "steps": [{"op": "wait_window"}]})
        self.assertFalse(result["ok"])


class GuardTests(unittest.TestCase):
    def test_comfy_idle_states(self):
        self.assertTrue(gr.comfy_idle(lambda url: {"queue_running": [], "queue_pending": []})[0])
        self.assertFalse(gr.comfy_idle(lambda url: {"queue_running": [1], "queue_pending": []})[0])
        self.assertFalse(gr.comfy_idle(lambda url: {"queue_running": [], "queue_pending": [1]})[0])

        def down(url):
            raise OSError("refused")

        self.assertTrue(gr.comfy_idle(down)[0])
        self.assertFalse(gr.comfy_idle(lambda url: [])[0])

    def test_guard_waits_for_idle_then_proceeds(self):
        clock = FakeClock()
        states = iter([{"queue_running": [1]}, {"queue_running": [1]}, {"queue_running": []}])
        hooks = make_hooks(clock, queue=lambda: next(states))
        reason = gr.guard(hooks, "dyndolod", idle_wait_seconds=100, poll_seconds=15)
        self.assertIn("empty", reason)
        self.assertEqual(30, clock.t)

    def test_guard_fails_closed_when_busy_past_budget(self):
        clock = FakeClock()
        hooks = make_hooks(clock, queue={"queue_running": [1]})
        with self.assertRaisesRegex(gr.AutogenError, "GPU_BUSY"):
            gr.guard(hooks, "dyndolod", idle_wait_seconds=20, poll_seconds=15)

    def test_lease_error_propagates(self):
        def lost(context):
            raise RuntimeError("DESKTOP_LEASE_LOST")

        hooks = make_hooks(FakeClock(), lease=lost)
        with self.assertRaises(RuntimeError):
            gr.guard(hooks, "x")


class RunGuiToolTests(unittest.TestCase):
    def tool(self, **kw):
        base = {"label": "texgen", "exe": "T.exe", "args": ["-sse"], "process": "TexGen64",
                "title_regex": "TexGen", "setup_steps": [{"op": "check", "name": "Tamriel", "state": True}],
                "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": "log.txt",
                "success_regex": r"(?m)^Done$", "failure_regex": r"(?m)^FATAL", "timeout_seconds": 600,
                "poll_seconds": 5}
        base.update(kw)
        return base

    def test_success_runs_start_then_finish_steps(self):
        clock = FakeClock()
        driver = FakeUia()
        hooks = make_hooks(clock, logs={"log.txt": "work\nDone\n"}, uia_driver=driver)
        with self.subTest("evidence"):
            import tempfile
            with tempfile.TemporaryDirectory() as folder:
                evidence = gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
                self.assertEqual("SUCCESS", evidence["status"])
                self.assertEqual("SUCCESS", json.loads((Path(folder) / "e.json").read_text())["status"])
        self.assertEqual(["wait_window", "check", "click"], [s["op"] for s in driver.specs[0]["steps"]])
        self.assertEqual("Exit", driver.specs[1]["steps"][0]["name"])
        self.assertEqual([], hooks.terminated)

    def test_failure_pattern_terminates_only_the_launched_process(self):
        clock = FakeClock()
        hooks = make_hooks(clock, logs={"log.txt": "FATAL boom\n"})
        import tempfile
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(gr.AutogenError, "GENERATION_FAILURE"):
            gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
        self.assertEqual([4242], hooks.terminated)

    def test_time_budget_fails_closed_with_evidence(self):
        clock = FakeClock()
        hooks = make_hooks(clock, logs={"log.txt": "still working\n"})
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "e.json"
            with self.assertRaisesRegex(gr.AutogenError, "GENERATION_TIMEOUT"):
                gr.run_gui_tool(hooks, self.tool(timeout_seconds=60), evidence_path=path)
            evidence = json.loads(path.read_text())
        self.assertEqual("FAILED", evidence["status"])
        self.assertGreaterEqual(clock.t, 60)
        self.assertEqual([4242], hooks.terminated)

    def test_ui_step_failure_stops_before_waiting(self):
        clock = FakeClock()
        hooks = make_hooks(clock, uia_driver=FakeUia(fail_on="Start"))
        import tempfile
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(gr.AutogenError, "UI_STEP_FAILED"):
            gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
        self.assertEqual([4242], hooks.terminated)

    def test_busy_gpu_never_launches(self):
        clock = FakeClock()
        launched = []
        hooks = make_hooks(clock, queue={"queue_pending": [1]})
        hooks.launch = lambda exe, args: launched.append(exe)
        import tempfile
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(gr.AutogenError, "GPU_BUSY"):
            gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")
        self.assertEqual([], launched)

    def test_process_exit_without_success_is_a_failure(self):
        clock = FakeClock()
        proc = FakeProc(exits_at=5, clock=clock)
        hooks = make_hooks(clock, logs={"log.txt": "nothing\n"}, proc=proc)
        import tempfile
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(gr.AutogenError, "GENERATION_EXITED"):
            gr.run_gui_tool(hooks, self.tool(), evidence_path=Path(folder) / "e.json")


class InstallOutputTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.snaps = []
        self.restored = []
        self.produced = self.base / "produced"
        (self.produced / "meshes").mkdir(parents=True)
        (self.produced / "meshes" / "a.nif").write_bytes(b"new")

    def snapshot(self, ctx, mods=()):
        self.snaps.append(list(mods))
        return self.base / "snap"

    def test_replaces_old_output_and_writes_hashed_receipt(self):
        old = self.mo2 / "mods" / "DynDOLOD Output"
        old.mkdir()
        (old / "stale.txt").write_text("old")
        result = gr.install_output(self.ctx, self.snapshot, self.restored.append, self.produced,
                                   "DynDOLOD Output", schema="s", fingerprint="fp")
        self.assertEqual(1, result["files"])
        self.assertFalse((old / "stale.txt").exists())
        receipt = json.loads((old / ".modops-autogen.json").read_text())
        self.assertEqual("fp", receipt["input_fingerprint"])
        self.assertIn("meshes/a.nif", receipt["files"])
        self.assertEqual([["DynDOLOD Output"]], self.snaps)
        self.assertFalse((self.mo2 / "mods" / "DynDOLOD Output.modops-old").exists())

    def test_empty_output_is_rejected_before_any_snapshot(self):
        empty = self.base / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(gr.AutogenError, "OUTPUT_EMPTY"):
            gr.install_output(self.ctx, self.snapshot, self.restored.append, empty, "X", schema="s",
                              fingerprint="f")
        self.assertEqual([], self.snaps)

    def test_failure_restores_the_snapshot(self):
        target = self.mo2 / "mods" / "TexGen Output"
        target.mkdir()
        with mock.patch.object(gr.os, "replace", side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                gr.install_output(self.ctx, self.snapshot, self.restored.append, self.produced,
                                  "TexGen Output", schema="s", fingerprint="f")
        self.assertEqual([self.base / "snap"], self.restored)


class LodAutomationTests(FakeMO2, unittest.TestCase):
    SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}

    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        self.add_mod("Lux", plugin="Lux.esp")
        (self.profile / "modlist.txt").write_text("+Lux\n+DynDOLOD Output\n", encoding="utf-8")
        self.clock = FakeClock()
        self.restores = []

    def add_mod(self, name, plugin=None, files=()):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        if plugin:
            (folder / plugin).write_bytes(b"P" * 10)
        for rel in files:
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        return folder

    def snapshot(self, ctx, mods=()):
        return self.base / "snap"

    def tools_installed(self):
        self.add_mod("DynDOLOD 3 Standalone", files=["DynDOLOD.exe", "TexGen.exe"])

    def ensure_xedit(self, ctx):
        exe = Path(ctx.tools) / "xEdit" / "SSEEdit64.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"xedit")
        return exe

    def hooks_for_success(self):
        """Fake launcher that makes each tool write output and its success log line."""
        logs = {}
        hooks = make_hooks(self.clock, logs=logs)
        started = []

        def launch(exe, args):
            started.append(Path(exe).name)
            out = Path(args[1][3:].rstrip("\\"))
            out.mkdir(parents=True, exist_ok=True)
            (out / "out.bin").write_bytes(Path(exe).name.encode())
            logs[str(Path(exe).parent / (ag.DEFAULT_TOOLS[Path(exe).stem.lower()]["log"]))] = LOD_LOG_OK
            return FakeProc(clock=self.clock)

        hooks.launch = launch
        hooks.started = started
        return hooks

    def run_lod(self, hooks, **kw):
        return ag.autogen_lod(self.ctx, self.SPEC, hooks, snapshot=self.snapshot,
                              restore=self.restores.append, ensure_xedit=self.ensure_xedit, **kw)

    def test_disabled_without_automation(self):
        self.assertEqual("DISABLED", ag.autogen_lod(
            self.ctx, {"mode": "owner-run"}, make_hooks(self.clock), snapshot=self.snapshot,
            restore=None, ensure_xedit=self.ensure_xedit)["status"])

    def test_waits_for_the_nexus_click_when_standalone_missing(self):
        result = self.run_lod(make_hooks(self.clock))
        self.assertEqual("WAITING_FOR_NEXUS_CLICK", result["status"])
        self.assertIn("TexGen.exe", result["missing"])

    def test_full_generation_runs_three_tools_in_order_and_installs_outputs(self):
        self.tools_installed()
        hooks = self.hooks_for_success()
        result = self.run_lod(hooks, free_ram_gb=64)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual("High", result["preset"])
        self.assertEqual(["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], hooks.started)
        for mod in ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output"):
            self.assertTrue((self.mo2 / "mods" / mod / ".modops-autogen.json").is_file(), mod)
        self.assertTrue((Path(self.ctx.tools) / "xlodgen" / "xLODGen.exe").is_file())

    def test_second_run_with_same_fingerprint_does_nothing(self):
        self.tools_installed()
        self.run_lod(self.hooks_for_success())
        hooks = self.hooks_for_success()
        self.assertEqual("CURRENT", self.run_lod(hooks)["status"])
        self.assertEqual([], hooks.started)

    def test_output_plugins_do_not_change_the_fingerprint_but_new_plugins_do(self):
        before = ag.lod_fingerprint(self.ctx)
        self.add_mod("DynDOLOD Output", plugin="DynDOLOD.esm")
        self.assertEqual(before, ag.lod_fingerprint(self.ctx))
        self.add_mod("Newmod", plugin="New.esp")
        (self.profile / "modlist.txt").write_text("+Newmod\n+Lux\n+DynDOLOD Output\n", encoding="utf-8")
        self.assertNotEqual(before, ag.lod_fingerprint(self.ctx))

    def test_changed_load_order_reruns(self):
        self.tools_installed()
        self.run_lod(self.hooks_for_success())
        self.add_mod("Newmod", plugin="New.esp")
        (self.profile / "modlist.txt").write_text("+Newmod\n+Lux\n+DynDOLOD Output\n", encoding="utf-8")
        hooks = self.hooks_for_success()
        self.assertEqual("CURRENT", self.run_lod(hooks)["status"])
        self.assertEqual(3, len(hooks.started))

    def test_failure_is_recorded_and_not_current(self):
        self.tools_installed()
        hooks = self.hooks_for_success()
        hooks.uia = FakeUia(fail_on="Start")
        result = self.run_lod(hooks)
        self.assertEqual("FAILED", result["status"])
        state = json.loads((self.profile / "modops-lod-auto.json").read_text())
        self.assertEqual("FAILED", state["status"])
        # a failed state never counts as current
        hooks2 = self.hooks_for_success()
        self.assertEqual("CURRENT", self.run_lod(hooks2)["status"])
        self.assertTrue(hooks2.started)

    def test_dry_style_call_without_execute_starts_nothing(self):
        self.tools_installed()
        hooks = self.hooks_for_success()
        self.assertEqual("NEEDS_GENERATION", self.run_lod(hooks, execute=False)["status"])
        self.assertEqual([], hooks.started)

    def test_existing_suffixed_output_folder_is_reused(self):
        self.add_mod("DynDOLOD Output - E115", plugin="DynDOLOD.esm")
        self.assertEqual("DynDOLOD Output - E115", ag.resolve_output_mod(self.mo2 / "mods", "DynDOLOD Output"))
        self.assertEqual("TexGen Output", ag.resolve_output_mod(self.mo2 / "mods", "TexGen Output"))

    def test_preset_follows_hardware_unless_forced(self):
        self.assertEqual("Medium", ag.choose_preset({}, 8))
        self.assertEqual("High", ag.choose_preset({}, 64))
        self.assertEqual("Medium", ag.choose_preset({"preset": "Medium"}, 64))
        self.assertEqual("Medium", ag.choose_preset({}, None))

    def test_ui_flow_selects_worldspaces_preset_and_saves(self):
        flow = ag.ui_steps("dyndolod", "High", ["Tamriel", "DLC2SolstheimWorld"])
        steps = flow["setup_steps"]
        self.assertEqual(("btnOK", "Module Selection"), (steps[0]["id"], steps[0]["window"]))
        names = [(s["op"], s["name"]) for s in steps]
        self.assertIn(("check", "Tamriel"), names)
        self.assertIn(("check", "DLC2SolstheimWorld"), names)
        # ButtonLow/Medium/High of the DynDOLOD Wizard start the generation.
        self.assertEqual([{"op": "click", "id": "ButtonHigh", "name": "High",
                           "window": "DynDOLOD Wizard", "timeout": 600}], flow["start_steps"])
        self.assertEqual("Save and Exit", flow["finish_steps"][0]["name"])
        self.assertFalse(steps[1].get("optional"))
        self.assertTrue(steps[2]["optional"])

    def test_tool_args_use_only_documented_switches(self):
        paths = {k: Path("C:/t") / (k + ".exe") for k in ag.LOD_TOOL_ORDER}
        tools = ag.build_lod_tools(self.ctx, self.SPEC["automation"], paths, Path("C:/w"), "Medium")
        for tool in tools:
            self.assertEqual("-sse", tool["args"][0])
            for arg in tool["args"][1:]:
                self.assertRegex(arg, r"^-[ot]:.+\\$")


class EasyNpcTests(LodAutomationTests):
    def test_disabled_missing_tool_and_run(self):
        self.assertEqual("DISABLED", ag.autogen_easynpc(self.ctx, {}, make_hooks(self.clock),
                                                        snapshot=self.snapshot, restore=None)["status"])
        spec = {"enabled": True, "idle_wait_seconds": 0}
        self.assertEqual("TOOL_MISSING", ag.autogen_easynpc(
            self.ctx, spec, make_hooks(self.clock), snapshot=self.snapshot, restore=None)["status"])
        tools = self.mo2 / "tools" / "EasyNPC"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        logs = {str(tools / "EasyNPC.log"): "Build complete\n"}
        hooks = make_hooks(self.clock, logs=logs)
        started = []

        def launch(exe, args):
            started.append((exe, list(args)))
            merge = self.mo2 / "mods" / "NPC Merge 2026-11-24"
            merge.mkdir(parents=True, exist_ok=True)
            make_plugin(merge / "NPC Appearances Merged.esp", ["Skyrim.esm"])
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)

        hooks.launch = launch
        result = ag.autogen_easynpc(self.ctx, spec, hooks, snapshot=self.snapshot, restore=None)
        self.assertEqual("CURRENT", result["status"], result)
        self.assertEqual([], started[0][1])
        self.assertTrue((self.mo2 / "mods" / "EasyNPC Output" / "NPC Appearances Merged.esp").is_file())
        self.assertFalse((self.mo2 / "mods" / "NPC Merge 2026-11-24").exists())
        # same inputs: nothing runs again
        again = ag.autogen_easynpc(self.ctx, spec, hooks, snapshot=self.snapshot, restore=None)
        self.assertEqual("CURRENT", again["status"])
        self.assertEqual(1, len(started))
        # changed inputs: runs again
        self.add_mod("NewNpcMod", plugin="Npc.esp")
        (self.profile / "modlist.txt").write_text("+NewNpcMod\n+Lux\n", encoding="utf-8")
        ag.autogen_easynpc(self.ctx, spec, hooks, snapshot=self.snapshot, restore=None)
        self.assertEqual(2, len(started))


class HimboTests(FakeMO2, unittest.TestCase):
    BODY = {"enabled": True, "merge_missing": True, "trimorphs": True, "tool_mod": "BodySlide Tool",
            "tool_sha256": "0" * 64, "source_mods": ["CBBE", "HIMBO"], "preset": "CBBE Curvy",
            "groups": ["CBBE 3BA - Welkynar Hussar"], "output_mod": "BodySlide Output"}

    def setUp(self):
        super().setUp()
        himbo = self.mo2 / "mods" / "HIMBO" / "CalienteTools" / "BodySlide"
        (himbo / "SliderPresets").mkdir(parents=True)
        (himbo / "SliderGroups").mkdir(parents=True)
        (himbo / "SliderPresets" / "HIMBO.xml").write_text(
            "<SliderPresets><Preset name='HIMBO Default'/><Preset name='HIMBO Muscular'/></SliderPresets>",
            encoding="utf-8")
        (himbo / "SliderGroups" / "HIMBO.xml").write_text(
            "<SliderGroups><Group name='HIMBO - KSA Male Sets'/><Group name='Other'/></SliderGroups>",
            encoding="utf-8")
        tool = self.mo2 / "mods" / "BodySlide Tool" / "CalienteTools" / "BodySlide"
        tool.mkdir(parents=True)
        self.tool = tool

    def test_documented_default_when_nothing_recorded(self):
        picked = ag.resolve_himbo(self.ctx, self.BODY, {"preset_preferences": ["HIMBO Default"]})
        self.assertEqual("OK", picked["status"])
        self.assertEqual("HIMBO Default", picked["preset"])
        self.assertEqual("documented-default", picked["source"])
        self.assertEqual(["HIMBO - KSA Male Sets"], picked["groups"])

    def test_preset_recorded_in_bodyslide_config_wins(self):
        (self.tool / "Config.xml").write_text("<Config><LastPreset>HIMBO Muscular</LastPreset></Config>",
                                              encoding="utf-8")
        picked = ag.resolve_himbo(self.ctx, self.BODY, {"preset_preferences": ["HIMBO Default"]})
        self.assertEqual(("HIMBO Muscular", "config"), (picked["preset"], picked["source"]))

    def test_preset_in_output_metadata_is_used(self):
        out = self.mo2 / "mods" / "BodySlide Output"
        out.mkdir()
        (out / ".modops-bodyslide-additions.json").write_text(json.dumps({"preset": "HIMBO Muscular"}))
        picked = ag.resolve_himbo(self.ctx, self.BODY, {"preset_preferences": ["HIMBO Default"]})
        self.assertEqual(("HIMBO Muscular", "output-metadata"), (picked["preset"], picked["source"]))

    def test_unresolved_is_unverified_and_runs_nothing(self):
        for part in ("SliderPresets", "SliderGroups"):
            for file in (self.mo2 / "mods" / "HIMBO" / "CalienteTools" / "BodySlide" / part).glob("*.xml"):
                file.unlink()
        calls = []
        result = ag.run_himbo(self.ctx, self.BODY, {"enabled": True},
                              run_bodyslide=lambda *a, **k: calls.append(a))
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual([], calls)

    def test_run_builds_through_merge_missing_with_its_own_receipt(self):
        seen = {}

        def fake(ctx, config, **kw):
            seen["config"] = config
            return {"status": "GENERATED", "added_count": 8, "mesh_count": 16}

        result = ag.run_himbo(self.ctx, self.BODY, {"enabled": True, "preset_preferences": ["HIMBO Default"],
                                                    "receipt": ".modops-bodyslide-additions-himbo.json"},
                              run_bodyslide=fake)
        self.assertEqual("GENERATED", result["status"])
        self.assertTrue(seen["config"]["merge_missing"])
        self.assertEqual("HIMBO Default", seen["config"]["preset"])
        self.assertEqual(".modops-bodyslide-additions-himbo.json", seen["config"]["receipt"])
        self.assertEqual("CBBE Curvy", self.BODY["preset"])  # base config untouched

    def test_disabled_does_nothing(self):
        self.assertEqual("DISABLED", ag.run_himbo(self.ctx, self.BODY, {}, run_bodyslide=None)["status"])

    def test_build_pipeline_accepts_only_safe_receipt_names(self):
        import modops_build_pipeline as bp
        good = dict(self.BODY, receipt=".modops-bodyslide-additions-himbo.json")
        self.assertIsNotNone(bp._body_config(good))
        for bad in ("../x.json", "other.json", ".modops-bodyslide-additions-x.txt"):
            with self.assertRaises(ValueError):
                bp._body_config(dict(self.BODY, receipt=bad))


class GrassAfterVerifyTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        self.hooks = make_hooks(FakeClock())

    def test_ready_cache_runs_nothing(self):
        calls = []

        def precache(ctx, execute, timeout_seconds=None):
            calls.append(execute)
            return {"status": "PASS"}

        result = ag.grass_after_verify(self.ctx, {"grass_precache": True}, self.hooks,
                                       grass_precache=precache, fingerprint="a")
        self.assertEqual("CURRENT", result["status"])
        self.assertEqual([False], calls)

    def test_missing_cache_runs_once_with_budget_and_guard(self):
        calls = []
        statuses = iter(["NEEDS_PRECACHE", "ALREADY_DONE"])

        def precache(ctx, execute, timeout_seconds=None):
            calls.append((execute, timeout_seconds))
            return {"status": next(statuses)}

        result = ag.grass_after_verify(self.ctx, {"grass_precache": True, "grass_timeout_seconds": 777},
                                       self.hooks, grass_precache=precache, fingerprint="fp1")
        self.assertEqual("DONE", result["status"])
        self.assertEqual([(False, None), (True, 777)], calls)

    def test_busy_comfy_skips_generation_without_blocking(self):
        calls = []
        hooks = make_hooks(FakeClock(), queue={"queue_running": [1]})

        def precache(ctx, execute, timeout_seconds=None):
            calls.append(execute)
            return {"status": "NEEDS_PRECACHE"}

        result = ag.grass_after_verify(self.ctx, {"grass_precache": True, "grass_idle_wait_seconds": 0},
                                       hooks, grass_precache=precache, fingerprint="fp1")
        self.assertEqual("FAILED", result["status"])
        self.assertIn("GPU_BUSY", result["error"])
        self.assertEqual([False], calls)

    def test_same_fingerprint_is_tried_only_once(self):
        def precache(ctx, execute, timeout_seconds=None):
            if execute:
                raise OSError("helper failed")
            return {"status": "NEEDS_PRECACHE"}

        first = ag.grass_after_verify(self.ctx, {"grass_precache": True}, self.hooks,
                                      grass_precache=precache, fingerprint="fp1")
        self.assertEqual("FAILED", first["status"])
        second = ag.grass_after_verify(self.ctx, {"grass_precache": True}, self.hooks,
                                       grass_precache=precache, fingerprint="fp1")
        self.assertEqual("ALREADY_TRIED", second["status"])
        stale = ag.grass_after_verify(self.ctx, {"grass_precache": True}, self.hooks,
                                      grass_precache=precache, fingerprint="fp2")
        self.assertEqual("FAILED", stale["status"])  # new fingerprint: tried again

    def test_disabled_or_erroring_precache_never_raises(self):
        self.assertEqual("DISABLED", ag.grass_after_verify(self.ctx, {}, self.hooks, grass_precache=None,
                                                           fingerprint="")["status"])

        def boom(ctx, execute, timeout_seconds=None):
            raise RuntimeError("x")

        self.assertEqual("SKIPPED", ag.grass_after_verify(self.ctx, {"grass_precache": True}, self.hooks,
                                                          grass_precache=boom, fingerprint="")["status"])


class NewGameTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.snaps = []

    def snapshot(self, ctx, mods=()):
        self.snaps.append(mods)
        return self.base / "snap"

    def test_defaults_and_classic_mcm_are_recorded_without_files(self):
        spec = {"classic_mcm": [{"name": "Simple Taxes", "mode": "defaults"},
                                {"name": "MCM Recorder profile", "mode": "recording", "json": {"a": 1}}]}
        result = ng.apply_defaults(self.ctx, spec, snapshot=self.snapshot, restore=None,
                                   installed_names=["Lux"])
        self.assertEqual(0, result["files"])
        self.assertEqual("DEFAULTS_INTENDED", result["classic"][0]["status"])
        self.assertEqual("DEFAULTS_INTENDED", result["classic"][1]["status"])  # recorder missing
        self.assertEqual([], self.snaps)

    def test_recording_is_written_when_mcm_recorder_is_installed(self):
        spec = {"classic_mcm": [{"name": "Profile", "mode": "recording", "json": {"a": 1},
                                 "target": "McmRecorder/Profile.json"}]}
        result = ng.apply_defaults(self.ctx, spec, snapshot=self.snapshot, restore=None,
                                   installed_names=["MCM Recorder 1.0.7"])
        self.assertEqual("WRITTEN", result["status"])
        path = self.mo2 / "mods" / ng.DEFAULTS_MOD / "McmRecorder" / "Profile.json"
        self.assertEqual({"a": 1}, json.loads(path.read_text()))
        again = ng.apply_defaults(self.ctx, spec, snapshot=self.snapshot, restore=None,
                                  installed_names=["MCM Recorder 1.0.7"])
        self.assertEqual("CURRENT", again["status"])
        self.assertEqual(1, len(self.snaps))

    def test_first_load_files_json_ini_text_and_path_safety(self):
        spec = {"files": {"MCM/Settings/x.ini": {"ini": {"Main": {"bOn": "1"}}},
                          "SKSE/Plugins/StorageUtilData/y.json": {"json": {"k": 2}},
                          "z.txt": {"text": "hi"}}}
        ng.apply_defaults(self.ctx, spec, snapshot=self.snapshot, restore=None)
        base = self.mo2 / "mods" / ng.DEFAULTS_MOD
        self.assertIn("bOn=1", (base / "MCM/Settings/x.ini").read_text())
        for bad in ("../x", "/abs", "C:/x", "a/../b"):
            with self.assertRaises(ng.NewGameError):
                ng.plan({"files": {bad: {"text": "x"}}}, set())

    def test_failure_restores_snapshot(self):
        restored = []
        spec = {"files": {"a.txt": {"text": "x"}}}
        with mock.patch.object(Path, "write_bytes", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                ng.apply_defaults(self.ctx, spec, snapshot=self.snapshot, restore=restored.append)
        self.assertEqual([self.base / "snap"], restored)

    def test_default_steps_skip_continue_only_when_saves_exist(self):
        saves = self.base / "Saves"
        saves.mkdir()
        down = lambda: next(s for s in ng.resolve_steps({}, saves_dir=saves) if s.get("key") == "down")  # noqa: E731
        self.assertEqual(0, down()["repeat"])
        (saves / "Save1.ess").write_bytes(b"x")
        self.assertEqual(1, down()["repeat"])

    def test_drive_sends_the_key_sequence_and_stays_unverified_without_signal(self):
        sent = []
        sender = mock.Mock(send=lambda pid, key: sent.append((pid, key)))
        clock = FakeClock()
        evidence = ng.drive_new_game(self.ctx, {"steps": [{"wait": 1}, {"key": "up", "repeat": 2},
                                                          {"key": "enter"}]}, 99, sender=sender,
                                     sleep=clock.sleep, now=clock.now, saves_dir=self.base / "nosaves")
        self.assertEqual("SENT", evidence["status"])
        self.assertEqual("UNVERIFIED", evidence["landed"])
        self.assertEqual([(99, "up"), (99, "up"), (99, "enter")], sent)

    def test_ready_log_confirms_landing(self):
        clock = FakeClock()
        sender = mock.Mock(send=lambda pid, key: None)
        evidence = ng.drive_new_game(
            self.ctx, {"steps": [{"key": "enter"}], "ready_log": {"file": "p.log", "pattern": "READY"}},
            1, sender=sender, sleep=clock.sleep, now=clock.now,
            read_text=lambda path: "x\nREADY\n", saves_dir=self.base)
        self.assertEqual("CONFIRMED", evidence["landed"])

    def test_unknown_key_and_time_budget_fail_without_raising(self):
        clock = FakeClock()
        sender = mock.Mock(send=lambda pid, key: None)
        bad = ng.drive_new_game(self.ctx, {"steps": [{"key": "f13"}]}, 1, sender=sender,
                                sleep=clock.sleep, now=clock.now, saves_dir=self.base)
        self.assertEqual("FAILED", bad["status"])
        slow = ng.drive_new_game(self.ctx, {"timeout_seconds": 5, "steps": [{"wait": 10}, {"key": "enter"}]},
                                 1, sender=sender, sleep=clock.sleep, now=clock.now, saves_dir=self.base)
        self.assertEqual("FAILED", slow["status"])


class CatalogueAndRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads((ROOT / "config" / "modlist-catalog.json").read_text(encoding="utf-8"))
        cls.rules = json.loads((ROOT / "config" / "modops-rules.json").read_text(encoding="utf-8"))
        cls.entries = {e["name"]: e for e in cls.catalogue["entries"]}

    def test_patch_entries_carry_verified_ids_and_exact_plugins(self):
        expected = {
            (114169, 695720): 11, (113002, 810478): 1, (82410, 532991): 1, (72981, 592438): 2,
            (78477, 528102): 2, (88024, 478165): 1, (83457, 530410): 2, (85141, 502275): 2,
            (76261, 364142): 1}
        found = {}
        for name, plugins in self.rules["fomod_plugins"].items():
            entry = self.entries[name]
            self.assertEqual(plugins, entry["plugins"])
            self.assertEqual("nexus", entry["kind"])
            found[(entry["modid"], entry["fileid"])] = len(plugins)
        self.assertEqual(expected, found)
        self.assertEqual(23, sum(found.values()))

    def test_every_new_patch_plugin_is_a_known_catalogue_compat_row(self):
        known = {x["name"] for e in self.catalogue["entries"] for x in e.get("compatibility_patches") or []}
        for plugins in self.rules["fomod_plugins"].values():
            for plugin in plugins:
                self.assertIn(plugin, known)

    def test_dyndolod_tools_are_nexus_click_entries_only(self):
        for name, ids in (("DynDOLOD 3 Standalone Alpha-221.1", (68518, 841042)),
                          ("DynDOLOD Resources SE Alpha-60", (52897, 840833))):
            entry = self.entries[name]
            self.assertEqual("nexus", entry["kind"])
            self.assertEqual(ids, (entry["modid"], entry["fileid"]))

    def test_patch_and_tool_entries_are_selected_and_reach_the_click_page(self):
        import tempfile
        import modops_size
        names = list(self.rules["fomod_plugins"]) + ["DynDOLOD 3 Standalone Alpha-221.1",
                                                     "DynDOLOD Resources SE Alpha-60"]
        rows = [self.entries[n] for n in names]
        for row in rows:
            self.assertTrue(modops_size.selected_entry(row, self.catalogue, 1000), row["name"])
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "click.html"
            modops.nexus_click_page(rows, page)
            html = page.read_text(encoding="utf-8")
        for modid, fileid in ((114169, 695720), (113002, 810478), (68518, 841042), (52897, 840833),
                              (82410, 532991), (76261, 364142)):
            self.assertIn(f"{modid}", html)
            self.assertIn(f"{fileid}", html)

    def test_lod_block_is_automated_and_names_the_nexus_exception(self):
        block = self.catalogue["lod_generation"]
        self.assertEqual("automated", block["mode"])
        self.assertTrue(block["automation"]["enabled"])
        self.assertIn("Nexus-only", block["automation"]["acquisition"])
        self.assertTrue(self.catalogue["easynpc_generation"]["enabled"])
        self.assertEqual("automated", self.entries["EasyNPC Output"]["generation_policy"]["mode"])
        self.assertTrue(self.catalogue["build_pipeline"]["himbo"]["enabled"])
        self.assertTrue(self.catalogue["new_game"]["enabled"])

    def test_no_automation_module_touches_nexus_downloads(self):
        for name in ("modops_autogen.py", "modops_gui_run.py", "modops_newgame.py", "modops_uia.py"):
            text = (ROOT / "tools" / name).read_text(encoding="utf-8")
            self.assertNotIn("nexusmods.com", text, name)
            self.assertNotIn("nexus_link", text, name)


class PluginSubsetInstallTests(FakeMO2, unittest.TestCase):
    def entry_for(self, name):
        return self.entry(name, kind="nexus", modid=1, fileid=2)

    def test_fomod_options_chosen_by_plugin_name(self):
        src = self.base / "fomod-src"
        for folder, plugin in (("A", "Hub - Moon and Star.esp"), ("B", "Hub - Wyrmstooth.esp"),
                               ("C", "Hub - Unwanted.esp")):
            (src / folder).mkdir(parents=True)
            (src / folder / plugin).write_bytes(b"x")
        (src / "fomod").mkdir()
        (src / "fomod" / "ModuleConfig.xml").write_text(
            "<config><installSteps><installStep name='Patches'><optionalFileGroups>"
            "<group name='Followers' type='SelectAny'><plugins>"
            "<plugin name='Moon'><files><folder source='A' destination=''/></files></plugin>"
            "<plugin name='Wyrm'><files><folder source='B' destination=''/></files></plugin>"
            "<plugin name='Other'><files><folder source='C' destination=''/></files></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps></config>",
            encoding="utf-8")
        target = self.base / "out"
        target.mkdir()
        rules = {"fomod_plugins": {"Hub Patches": ["hub - moon and star.esp", "Hub - Wyrmstooth.esp"]}}
        answers = modops.assemble_fomod(src, target, rules, self.entry_for("Hub Patches"))
        self.assertEqual({"Hub - Moon and Star.esp", "Hub - Wyrmstooth.esp"},
                         {p.name for p in target.iterdir()})
        self.assertEqual(2, len(answers))

    def test_rule_is_keyed_by_entry_name_and_enters_the_receipt_inputs(self):
        rules = {"fomod_plugins": {"A": ["a.esp"]}}
        self.assertEqual({"fomod_plugins": ["a.esp"]}, modops.install_rule_inputs(rules, self.entry_for("A")))
        self.assertEqual({}, modops.install_rule_inputs(rules, self.entry_for("B")))

    def test_plain_archive_keeps_only_the_wanted_root_plugins(self):
        src = self.base / "plain-src"
        (src / "Data").mkdir(parents=True)
        for plugin in ("Env - Lux Patch.esp", "Env - Lux Orbis Patch.esp", "Env - 3DNPCs Patch.esp"):
            (src / "Data" / plugin).write_bytes(b"x")
        (src / "Data" / "readme.txt").write_text("r")
        target = self.base / "plain-out"
        target.mkdir()
        rules = {"fomod_plugins": {"Env": ["Env - Lux Patch.esp"]}}
        modops.assemble_fomod(src, target, rules, self.entry_for("Env"))
        names = {p.name for p in target.iterdir()}
        self.assertIn("Env - Lux Patch.esp", names)
        self.assertNotIn("Env - Lux Orbis Patch.esp", names)
        self.assertNotIn("Env - 3DNPCs Patch.esp", names)
        self.assertIn("readme.txt", names)


class GoHookTests(FakeMO2, unittest.TestCase):
    def test_run_autogen_is_a_noop_for_dry_runs(self):
        self.ctx.dry = True
        self.assertFalse(modops.run_autogen(self.ctx, [], []))

    def test_post_verify_grass_uses_the_guarded_helper(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        calls = []

        def precache(ctx, execute=False, timeout_seconds=None):
            calls.append(execute)
            return {"status": "PASS"}

        with mock.patch.object(ag, "default_hooks", return_value=make_hooks(FakeClock())):
            result = modops._post_verify_grass(self.ctx, {"grass_precache": True}, precache)
        self.assertEqual("CURRENT", result["status"])

    def test_new_game_driver_only_starts_when_enabled(self):
        self.ctx.catalogue = self.base / "catalog.json"
        modops.write_json(self.ctx.catalogue, {"schema": "x", "entries": [], "new_game": {"enabled": False}})
        self.assertIsNone(modops._start_new_game_driver(self.ctx, 1))
        modops.write_json(self.ctx.catalogue, {"schema": "x", "entries": [],
                                               "new_game": {"enabled": True, "steps": []}})
        (self.ini / "Saves").mkdir(parents=True, exist_ok=True)
        (self.ini / "Saves" / "Save1.ess").write_bytes(b"x")
        self.assertIsNone(modops._start_new_game_driver(self.ctx, 1))  # saves exist: owner continues
        (self.ini / "Saves" / "Save1.ess").unlink()
        started = {}
        with mock.patch.object(ng, "start_in_background",
                               side_effect=lambda *a, **k: started.setdefault("args", a) or "t"):
            modops._start_new_game_driver(self.ctx, 7)
        self.assertEqual(7, started["args"][2])


if __name__ == "__main__":
    unittest.main()
