"""T35: unattended LOD, EasyNPC, HIMBO, grass, new game, classic MCM and patch-hub rules."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from easynpc_fixture import make_plugin  # noqa: E402
from fixture import FakeMO2, ROOT  # noqa: E402
import modops, modops_autogen as ag, modops_build_pipeline as bp, modops_gui_run as gr, modops_newgame as ng, modops_size, modops_uia as uia  # noqa: E402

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
        self.pid, self.exits_at, self.clock = pid, exits_at, clock
    def poll(self):
        return 0 if self.exits_at is not None and self.clock.now() >= self.exits_at else None

class FakeUia:
    def __init__(self, fail_on=None):
        self.specs, self.fail_on = [], fail_on
    def run(self, spec):
        self.specs.append(spec)
        steps = [{"op": s["op"], "name": s.get("name", ""), "ok": self.fail_on is None or s.get("name") != self.fail_on,
                  "error": "element not found: " + str(s.get("name"))} for s in spec["steps"]]
        return {"ok": all(s["ok"] for s in steps), "steps": steps}

def make_hooks(clock, *, logs=None, queue=None, uia_driver=None, proc=None, lease=None):
    logs = logs if logs is not None else {}
    terminated = []
    hooks = gr.Hooks(now=clock.now, sleep=clock.sleep,
                     fetch_json=lambda u: queue() if callable(queue) else (queue or {"queue_running": [], "queue_pending": []}),
                     lease=lease or (lambda ctx: None), launch=lambda exe, args: proc or FakeProc(clock=clock),
                     uia=uia_driver or FakeUia(), terminate=terminated.append, read_text=lambda p: logs.get(str(p), ""))
    hooks.terminated = terminated
    return hooks

class UiaGuardAndGuiToolTests(unittest.TestCase):
    def tool(self, **kw):
        return {"label": "texgen", "exe": "T.exe", "args": ["-sse"], "process": "TexGen64", "title_regex": "TexGen",
                "setup_steps": [{"op": "check", "name": "Tamriel", "state": True}], "start_steps": [{"op": "click", "name": "Start"}],
                "finish_steps": [{"op": "click", "name": "Exit"}], "log_path": "log.txt", "success_regex": r"(?m)^Done$",
                "failure_regex": r"(?m)^FATAL", "timeout_seconds": 600, "poll_seconds": 5, **kw}
    def test_uia_guard_and_gui_runner(self):
        data = uia.SCRIPT.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data and b"Invoke-Expression" not in data and b"System.Windows.Automation" in data)
        for bad in ({"steps": [{"op": "drag", "name": "x"}]}, {"steps": [{"op": "click"}]}, {"steps": [{"op": "wait_window"}]}):
            with self.assertRaises(ValueError):
                uia.validate_spec(bad)
        uia.validate_spec({"process": "TexGen64", "steps": [{"op": "wait_window"}, {"op": "click", "name": "Start"}]})
        seen = {}
        res = uia.UiaPowerShell(runner=lambda cmd, **kw: seen.setdefault("cmd", cmd) and subprocess.CompletedProcess(cmd, 0, stdout='noise\n{"ok":true,"steps":[]}\n')).run({"process": "P", "steps": [{"op": "wait_window"}]})
        self.assertTrue(res == {"ok": True, "steps": []} and "-NonInteractive" in seen["cmd"])
        self.assertFalse(uia.UiaPowerShell(runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2, stdout="boom")).run({"process": "P", "steps": [{"op": "wait_window"}]})["ok"])
        self.assertEqual((True, False, False, True, False),
                         (gr.comfy_idle(lambda u: {"queue_running": [], "queue_pending": []})[0],
                          gr.comfy_idle(lambda u: {"queue_running": [1], "queue_pending": []})[0],
                          gr.comfy_idle(lambda u: {"queue_running": [], "queue_pending": [1]})[0],
                          gr.comfy_idle(lambda u: (_ for _ in ()).throw(OSError("refused")))[0],
                          gr.comfy_idle(lambda u: [])[0]))
        clock, states = FakeClock(), iter([{"queue_running": [1]}, {"queue_running": [1]}, {"queue_running": []}])
        self.assertTrue("empty" in gr.guard(make_hooks(clock, queue=lambda: next(states)), "dyndolod", idle_wait_seconds=100, poll_seconds=15) and clock.t == 30)
        with self.assertRaisesRegex(gr.AutogenError, "GPU_BUSY"):
            gr.guard(make_hooks(FakeClock(), queue={"queue_running": [1]}), "dyndolod", idle_wait_seconds=20, poll_seconds=15)
        with self.assertRaises(RuntimeError):
            gr.guard(make_hooks(FakeClock(), lease=lambda _: (_ for _ in ()).throw(RuntimeError("DESKTOP_LEASE_LOST"))), "x")
        c_ok, driver = FakeClock(), FakeUia()
        hooks = make_hooks(c_ok, logs={"log.txt": "work\nDone\n"}, uia_driver=driver)
        with tempfile.TemporaryDirectory() as folder:
            ev_path = Path(folder) / "e.json"
            ev = gr.run_gui_tool(hooks, self.tool(), evidence_path=ev_path)
            self.assertEqual(("SUCCESS", "SUCCESS", ["wait_window", "check", "click"], "Exit", []),
                             (ev["status"], json.loads(ev_path.read_text())["status"], [s["op"] for s in driver.specs[0]["steps"]],
                              driver.specs[1]["steps"][0]["name"], hooks.terminated))
            for h_err, rx, kw in ((make_hooks(FakeClock(), logs={"log.txt": "FATAL boom\n"}), "GENERATION_FAILURE", {}),
                                  (make_hooks(t_clock := FakeClock(), logs={"log.txt": "still working\n"}), "GENERATION_TIMEOUT", {"timeout_seconds": 60}),
                                  (make_hooks(FakeClock(), uia_driver=FakeUia(fail_on="Start")), "UI_STEP_FAILED", {})):
                with self.assertRaisesRegex(gr.AutogenError, rx):
                    gr.run_gui_tool(h_err, self.tool(**kw), evidence_path=ev_path)
                self.assertEqual([4242], h_err.terminated)
            self.assertTrue(json.loads(ev_path.read_text())["status"] == "FAILED" and t_clock.t >= 60)
            launched, h_gpu = [], make_hooks(FakeClock(), queue={"queue_pending": [1]})
            h_gpu.launch = lambda exe, args: launched.append(exe)
            with self.assertRaisesRegex(gr.AutogenError, "GPU_BUSY"):
                gr.run_gui_tool(h_gpu, self.tool(), evidence_path=ev_path)
            self.assertEqual([], launched)
            e_clock = FakeClock()
            with self.assertRaisesRegex(gr.AutogenError, "GENERATION_EXITED"):
                gr.run_gui_tool(make_hooks(e_clock, logs={"log.txt": "nothing\n"}, proc=FakeProc(exits_at=5, clock=e_clock)), self.tool(), evidence_path=ev_path)

class InstallOutputTests(FakeMO2, unittest.TestCase):
    def test_replace_empty_and_restore(self):
        snaps, restored, produced = [], [], self.base / "produced"
        (produced / "meshes").mkdir(parents=True)
        (produced / "meshes/a.nif").write_bytes(b"new")
        snap_fn = lambda ctx, mods=(): (snaps.append(list(mods)), self.base / "snap")[1]
        old = self.mo2 / "mods/DynDOLOD Output"
        old.mkdir()
        (old / "stale.txt").write_text("old")
        res = gr.install_output(self.ctx, snap_fn, restored.append, produced, "DynDOLOD Output", schema="s", fingerprint="fp")
        receipt = json.loads((old / ".modops-autogen.json").read_text())
        self.assertEqual((1, False, "fp", True, [["DynDOLOD Output"]], False),
                         (res["files"], (old / "stale.txt").exists(), receipt["input_fingerprint"], "meshes/a.nif" in receipt["files"],
                          snaps, (self.mo2 / "mods/DynDOLOD Output.modops-old").exists()))
        snaps.clear()
        empty = self.base / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(gr.AutogenError, "OUTPUT_EMPTY"):
            gr.install_output(self.ctx, snap_fn, restored.append, empty, "X", schema="s", fingerprint="f")
        self.assertEqual([], snaps)
        (self.mo2 / "mods/TexGen Output").mkdir()
        with mock.patch.object(gr.os, "replace", side_effect=OSError("locked")), self.assertRaises(OSError):
            gr.install_output(self.ctx, snap_fn, restored.append, produced, "TexGen Output", schema="s", fingerprint="f")
        self.assertEqual([self.base / "snap"], restored)

class LodAutomationTests(FakeMO2, unittest.TestCase):
    SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        self.add_mod("Lux", plugin="Lux.esp")
        (self.profile / "modlist.txt").write_text("+Lux\n+DynDOLOD Output\n", encoding="utf-8")
        self.clock, self.restores = FakeClock(), []
    def add_mod(self, name, plugin=None, files=()):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        if plugin:
            (folder / plugin).write_bytes(b"P" * 10)
        for rel in files:
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_bytes(b"x")
        return folder
    def snapshot(self, ctx, mods=()):
        return self.base / "snap"
    def tools_installed(self):
        self.add_mod("DynDOLOD 3 Standalone", files=["DynDOLOD.exe", "TexGen.exe"])
    def ensure_xedit(self, ctx):
        exe = Path(ctx.tools) / "xEdit/SSEEdit64.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"xedit")
        return exe
    def hooks_for_success(self):
        logs, started = {}, []
        hooks = make_hooks(self.clock, logs=logs)
        def launch(exe, args):
            started.append(Path(exe).name)
            out = Path(args[1][3:].rstrip("\\"))
            out.mkdir(parents=True, exist_ok=True)
            (out / "out.bin").write_bytes(Path(exe).name.encode())
            logs[str(Path(exe).parent / ag.DEFAULT_TOOLS[Path(exe).stem.lower()]["log"])] = LOD_LOG_OK
            return FakeProc(clock=self.clock)
        hooks.launch, hooks.started = launch, started
        return hooks
    def run_lod(self, hooks, **kw):
        return ag.autogen_lod(self.ctx, self.SPEC, hooks, snapshot=self.snapshot, restore=self.restores.append, ensure_xedit=self.ensure_xedit, **kw)
    def test_lod_clears_dyndolod_cache_before_launch(self):
        self.tools_installed()
        (cache := Path(self.ctx.tools) / ag.STAGED_TOOL_DIR / "Edit Scripts/DynDOLOD/Cache").mkdir(parents=True)
        (cache / "a.refcache").write_bytes(b"x")
        hooks, seen = self.hooks_for_success(), []
        real, hooks.launch = hooks.launch, lambda exe, args: seen.append((Path(exe).stem, cache.exists())) or real(exe, args)
        self.run_lod(hooks)
        self.assertEqual([("DynDOLOD", False)], [x for x in seen if x[0] == "DynDOLOD"])
    def test_lod_lifecycle_fingerprints_and_ui_flow(self):
        self.assertEqual("DISABLED", ag.autogen_lod(self.ctx, {"mode": "owner-run"}, make_hooks(self.clock), snapshot=self.snapshot, restore=None, ensure_xedit=self.ensure_xedit)["status"])
        w_res = self.run_lod(make_hooks(self.clock))
        self.assertTrue(w_res["status"] == "WAITING_FOR_NEXUS_CLICK" and "TexGen.exe" in w_res["missing"])
        self.add_mod("DynDOLOD Output - E115", plugin="DynDOLOD.esm")
        self.assertEqual(("DynDOLOD Output - E115", "TexGen Output", ("Medium", "High", "Medium", "Medium")),
                         (ag.resolve_output_mod(self.mo2 / "mods", "DynDOLOD Output"), ag.resolve_output_mod(self.mo2 / "mods", "TexGen Output"),
                          (ag.choose_preset({}, 8), ag.choose_preset({}, 64), ag.choose_preset({"preset": "Medium"}, 64), ag.choose_preset({}, None))))
        import shutil
        shutil.rmtree(self.mo2 / "mods/DynDOLOD Output - E115")
        before = ag.lod_fingerprint(self.ctx)
        self.add_mod("DynDOLOD Output", plugin="DynDOLOD.esm")
        self.assertEqual(before, ag.lod_fingerprint(self.ctx))
        shutil.rmtree(self.mo2 / "mods/DynDOLOD Output")
        self.tools_installed()
        h0 = self.hooks_for_success()
        self.assertEqual(("NEEDS_GENERATION", []), (self.run_lod(h0, execute=False)["status"], h0.started))
        h_fail = self.hooks_for_success()
        h_fail.uia = FakeUia(fail_on="Start")
        self.assertEqual(("FAILED", "FAILED"), (self.run_lod(h_fail)["status"], json.loads((self.profile / "modops-lod-auto.json").read_text())["status"]))
        h1 = self.hooks_for_success()
        r1 = self.run_lod(h1, free_ram_gb=64)
        self.assertEqual(("CURRENT", "High", ["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], True),
                         (r1["status"], r1["preset"], h1.started, (Path(self.ctx.tools) / "xlodgen/xLODGen.exe").is_file()))
        self.assertTrue(all((self.mo2 / "mods" / m / ".modops-autogen.json").is_file() for m in ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output")))
        h2 = self.hooks_for_success()
        self.assertEqual(("CURRENT", []), (self.run_lod(h2)["status"], h2.started))
        self.add_mod("Newmod", plugin="New.esp")
        (self.profile / "modlist.txt").write_text("+Newmod\n+Lux\n+DynDOLOD Output\n", encoding="utf-8")
        self.assertNotEqual(before, ag.lod_fingerprint(self.ctx))
        h3 = self.hooks_for_success()
        self.assertEqual(("CURRENT", 3), (self.run_lod(h3)["status"], len(h3.started)))
        flow = ag.ui_steps("dyndolod", "High", ["Tamriel", "DLC2SolstheimWorld"])
        steps = flow["setup_steps"]
        names = [(s["op"], s["name"]) for s in steps]
        self.assertEqual((("btnOK", "Module Selection"), [{"op": "click", "id": "ButtonHigh", "name": "High", "window": "DynDOLOD Wizard", "timeout": 600}], ("Save and Exit", False, True)),
                         ((steps[0]["id"], steps[0]["window"]), flow["start_steps"], (flow["finish_steps"][0]["name"], bool(steps[1].get("optional")), steps[2]["optional"])))
        self.assertTrue(("check", "Tamriel") in names and ("check", "DLC2SolstheimWorld") in names)
        for tool in ag.build_lod_tools(self.ctx, self.SPEC["automation"], {k: Path("C:/t") / (k + ".exe") for k in ag.LOD_TOOL_ORDER}, Path("C:/w"), "Medium"):
            self.assertEqual("-sse", tool["args"][0])
            for arg in tool["args"][1:]:
                self.assertRegex(arg, r"^-[ot]:.+\\$")

class EasyNpcTests(LodAutomationTests):
    def test_disabled_missing_tool_and_run(self):
        spec = {"enabled": True, "idle_wait_seconds": 0}
        self.assertEqual(("DISABLED", "TOOL_MISSING"),
                         (ag.autogen_easynpc(self.ctx, {}, make_hooks(self.clock), snapshot=self.snapshot, restore=None)["status"],
                          ag.autogen_easynpc(self.ctx, spec, make_hooks(self.clock), snapshot=self.snapshot, restore=None)["status"]))
        tools = self.mo2 / "tools/EasyNPC"
        tools.mkdir(parents=True)
        (tools / "EasyNPC.exe").write_bytes(b"x")
        hooks, started = make_hooks(self.clock, logs={str(tools / "EasyNPC.log"): "Build complete\n"}), []
        def launch(exe, args):
            started.append((exe, list(args)))
            merge = self.mo2 / "mods/NPC Merge 2026-11-24"
            merge.mkdir(parents=True, exist_ok=True)
            make_plugin(merge / "NPC Appearances Merged.esp", ["Skyrim.esm"])
            (merge / "build_info.json").write_text("{}", encoding="utf-8")
            return FakeProc(clock=self.clock)
        hooks.launch = launch
        res = ag.autogen_easynpc(self.ctx, spec, hooks, snapshot=self.snapshot, restore=None)
        self.assertEqual(("CURRENT", [], True, False, ("CURRENT", 1)),
                         (res["status"], started[0][1], (self.mo2 / "mods/EasyNPC Output/NPC Appearances Merged.esp").is_file(),
                          (self.mo2 / "mods/NPC Merge 2026-11-24").exists(),
                          (ag.autogen_easynpc(self.ctx, spec, hooks, snapshot=self.snapshot, restore=None)["status"], len(started))))
        self.add_mod("NewNpcMod", plugin="Npc.esp")
        (self.profile / "modlist.txt").write_text("+NewNpcMod\n+Lux\n", encoding="utf-8")
        ag.autogen_easynpc(self.ctx, spec, hooks, snapshot=self.snapshot, restore=None)
        self.assertEqual(2, len(started))

class HimboGrassAndNewGameTests(FakeMO2, unittest.TestCase):
    BODY = {"enabled": True, "merge_missing": True, "trimorphs": True, "tool_mod": "BodySlide Tool", "tool_sha256": "0" * 64,
            "source_mods": ["CBBE", "HIMBO"], "preset": "CBBE Curvy", "groups": ["CBBE 3BA - Welkynar Hussar"], "output_mod": "BodySlide Output"}
    def test_himbo_grass_newgame_and_go_hooks(self):
        himbo = self.mo2 / "mods/HIMBO/CalienteTools/BodySlide"
        (himbo / "SliderPresets").mkdir(parents=True)
        (himbo / "SliderGroups").mkdir(parents=True)
        (himbo / "SliderPresets/HIMBO.xml").write_text("<SliderPresets><Preset name='HIMBO Default'/><Preset name='HIMBO Muscular'/></SliderPresets>", encoding="utf-8")
        (himbo / "SliderGroups/HIMBO.xml").write_text("<SliderGroups><Group name='HIMBO - KSA Male Sets'/><Group name='Other'/></SliderGroups>", encoding="utf-8")
        tool = self.mo2 / "mods/BodySlide Tool/CalienteTools/BodySlide"
        tool.mkdir(parents=True)
        picked = ag.resolve_himbo(self.ctx, self.BODY, {"preset_preferences": ["HIMBO Default"]})
        self.assertEqual(("OK", "HIMBO Default", "documented-default", ["HIMBO - KSA Male Sets"]),
                         (picked["status"], picked["preset"], picked["source"], picked["groups"]))
        out = self.mo2 / "mods/BodySlide Output"
        out.mkdir()
        (out / ".modops-bodyslide-additions.json").write_text(json.dumps({"preset": "HIMBO Muscular"}))
        self.assertEqual(("HIMBO Muscular", "output-metadata"), tuple(ag.resolve_himbo(self.ctx, self.BODY, {"preset_preferences": ["HIMBO Default"]})[k] for k in ("preset", "source")))
        (tool / "Config.xml").write_text("<Config><LastPreset>HIMBO Muscular</LastPreset></Config>", encoding="utf-8")
        self.assertEqual(("HIMBO Muscular", "config"), tuple(ag.resolve_himbo(self.ctx, self.BODY, {"preset_preferences": ["HIMBO Default"]})[k] for k in ("preset", "source")))
        (tool / "Config.xml").unlink()
        (out / ".modops-bodyslide-additions.json").unlink()
        seen = {}
        rh = ag.run_himbo(self.ctx, self.BODY, {"enabled": True, "preset_preferences": ["HIMBO Default"], "receipt": ".modops-bodyslide-additions-himbo.json"},
                          run_bodyslide=lambda ctx, cfg, **kw: seen.setdefault("cfg", cfg) and {"status": "GENERATED", "added_count": 8, "mesh_count": 16})
        self.assertEqual(("GENERATED", True, "HIMBO Default", ".modops-bodyslide-additions-himbo.json", "CBBE Curvy", "DISABLED"),
                         (rh["status"], seen["cfg"]["merge_missing"], seen["cfg"]["preset"], seen["cfg"]["receipt"], self.BODY["preset"],
                          ag.run_himbo(self.ctx, self.BODY, {}, run_bodyslide=None)["status"]))
        self.assertIsNotNone(bp._body_config(dict(self.BODY, receipt=".modops-bodyslide-additions-himbo.json")))
        for bad in ("../x.json", "other.json", ".modops-bodyslide-additions-x.txt"):
            with self.assertRaises(ValueError):
                bp._body_config(dict(self.BODY, receipt=bad))
        for f in himbo.rglob("*.xml"):
            f.unlink()
        hcalls = []
        self.assertEqual(("UNVERIFIED", []), (ag.run_himbo(self.ctx, self.BODY, {"enabled": True}, run_bodyslide=lambda *a, **k: hcalls.append(a))["status"], hcalls))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        ghooks, g1, g2, g3, gst = make_hooks(FakeClock()), [], [], [], iter(["NEEDS_PRECACHE", "ALREADY_DONE"])
        self.assertEqual(("CURRENT", [False]),
                         (ag.grass_after_verify(self.ctx, {"grass_precache": True}, ghooks, grass_precache=lambda ctx, execute=False, timeout_seconds=None: g1.append(execute) or {"status": "PASS"}, fingerprint="a")["status"], g1))
        self.assertEqual(("DONE", [(False, None), (True, 777)]),
                         (ag.grass_after_verify(self.ctx, {"grass_precache": True, "grass_timeout_seconds": 777}, ghooks,
                          grass_precache=lambda ctx, execute=False, timeout_seconds=None: g2.append((execute, timeout_seconds)) or {"status": next(gst)}, fingerprint="fp1")["status"], g2))
        busy = ag.grass_after_verify(self.ctx, {"grass_precache": True, "grass_idle_wait_seconds": 0}, make_hooks(FakeClock(), queue={"queue_running": [1]}),
                                     grass_precache=lambda ctx, execute=False, timeout_seconds=None: g3.append(execute) or {"status": "NEEDS_PRECACHE"}, fingerprint="fp2")
        self.assertTrue((busy["status"], g3) == ("FAILED", [False]) and "GPU_BUSY" in busy["error"])
        fail_pc = lambda ctx, execute=False, timeout_seconds=None: (_ for _ in ()).throw(OSError("helper failed")) if execute else {"status": "NEEDS_PRECACHE"}
        self.assertEqual(("FAILED", "ALREADY_TRIED", "FAILED", "DISABLED", "SKIPPED"),
                         (ag.grass_after_verify(self.ctx, {"grass_precache": True}, ghooks, grass_precache=fail_pc, fingerprint="fp3")["status"],
                          ag.grass_after_verify(self.ctx, {"grass_precache": True}, ghooks, grass_precache=fail_pc, fingerprint="fp3")["status"],
                          ag.grass_after_verify(self.ctx, {"grass_precache": True}, ghooks, grass_precache=fail_pc, fingerprint="fp4")["status"],
                          ag.grass_after_verify(self.ctx, {}, ghooks, grass_precache=None, fingerprint="")["status"],
                          ag.grass_after_verify(self.ctx, {"grass_precache": True}, ghooks, grass_precache=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")), fingerprint="")["status"]))
        snaps = []
        snap_fn = lambda ctx, mods=(): (snaps.append(mods), self.base / "snap")[1]
        r_ng = ng.apply_defaults(self.ctx, {"classic_mcm": [{"name": "Simple Taxes", "mode": "defaults"}, {"name": "MCM Recorder profile", "mode": "recording", "json": {"a": 1}}]},
                                 snapshot=snap_fn, restore=None, installed_names=["Lux"])
        self.assertEqual((0, ["DEFAULTS_INTENDED", "DEFAULTS_INTENDED"], []), (r_ng["files"], [c["status"] for c in r_ng["classic"]], snaps))
        rec_s = {"classic_mcm": [{"name": "Profile", "mode": "recording", "json": {"a": 1}, "target": "McmRecorder/Profile.json"}]}
        self.assertEqual(("WRITTEN", {"a": 1}, "CURRENT", 1),
                         (ng.apply_defaults(self.ctx, rec_s, snapshot=snap_fn, restore=None, installed_names=["MCM Recorder 1.0.7"])["status"],
                          json.loads((self.mo2 / "mods" / ng.DEFAULTS_MOD / "McmRecorder/Profile.json").read_text()),
                          ng.apply_defaults(self.ctx, rec_s, snapshot=snap_fn, restore=None, installed_names=["MCM Recorder 1.0.7"])["status"], len(snaps)))
        ng.apply_defaults(self.ctx, {"files": {"MCM/Settings/x.ini": {"ini": {"Main": {"bOn": "1"}}}, "SKSE/Plugins/StorageUtilData/y.json": {"json": {"k": 2}}, "z.txt": {"text": "hi"}}}, snapshot=snap_fn, restore=None)
        self.assertIn("bOn=1", (self.mo2 / "mods" / ng.DEFAULTS_MOD / "MCM/Settings/x.ini").read_text())
        for bad in ("../x", "/abs", "C:/x", "a/../b"):
            with self.assertRaises(ng.NewGameError):
                ng.plan({"files": {bad: {"text": "x"}}}, set())
        rest = []
        with mock.patch.object(Path, "write_bytes", side_effect=OSError("disk")), self.assertRaises(OSError):
            ng.apply_defaults(self.ctx, {"files": {"a2.txt": {"text": "x"}}}, snapshot=snap_fn, restore=rest.append)
        self.assertEqual([self.base / "snap"], rest)
        saves = self.base / "Saves"
        saves.mkdir()
        down = lambda: next(s for s in ng.resolve_steps({}, saves_dir=saves) if s.get("key") == "down")["repeat"]
        self.assertEqual(0, down())
        (saves / "Save1.ess").write_bytes(b"x")
        self.assertEqual(1, down())
        sent, nc = [], FakeClock()
        ev1 = ng.drive_new_game(self.ctx, {"steps": [{"wait": 1}, {"key": "up", "repeat": 2}, {"key": "enter"}]}, 99,
                                sender=mock.Mock(send=lambda pid, key: sent.append((pid, key))), sleep=nc.sleep, now=nc.now, saves_dir=self.base / "nosaves")
        noop = mock.Mock(send=lambda pid, key: None)
        ev2 = ng.drive_new_game(self.ctx, {"steps": [{"key": "enter"}], "ready_log": {"file": "p.log", "pattern": "READY"}}, 1,
                                sender=noop, sleep=nc.sleep, now=nc.now, read_text=lambda p: "x\nREADY\n", saves_dir=self.base)
        self.assertEqual((("SENT", "UNVERIFIED", [(99, "up"), (99, "up"), (99, "enter")]), "CONFIRMED"), ((ev1["status"], ev1["landed"], sent), ev2["landed"]))
        for bspec in ({"steps": [{"key": "f13"}]}, {"timeout_seconds": 5, "steps": [{"wait": 10}, {"key": "enter"}]}):
            c = FakeClock()
            self.assertEqual("FAILED", ng.drive_new_game(self.ctx, bspec, 1, sender=noop, sleep=c.sleep, now=c.now, saves_dir=self.base)["status"])
        self.ctx.dry = True
        self.assertFalse(modops.run_autogen(self.ctx, [], []))
        self.ctx.dry = False
        with mock.patch.object(ag, "default_hooks", return_value=make_hooks(FakeClock())):
            self.assertEqual("CURRENT", modops._post_verify_grass(self.ctx, {"grass_precache": True}, lambda ctx, execute=False, timeout_seconds=None: {"status": "PASS"})["status"])
        self.ctx.catalogue = self.base / "catalog.json"
        modops.write_json(self.ctx.catalogue, {"schema": "x", "entries": [], "new_game": {"enabled": False}})
        self.assertIsNone(modops._start_new_game_driver(self.ctx, 1))
        modops.write_json(self.ctx.catalogue, {"schema": "x", "entries": [], "new_game": {"enabled": True, "steps": []}})
        (self.ini / "Saves").mkdir(parents=True, exist_ok=True)
        (self.ini / "Saves/Save1.ess").write_bytes(b"x")
        self.assertIsNone(modops._start_new_game_driver(self.ctx, 1))
        (self.ini / "Saves/Save1.ess").unlink()
        started_bg = {}
        with mock.patch.object(ng, "start_in_background", side_effect=lambda *a, **k: started_bg.setdefault("args", a) or "t"):
            modops._start_new_game_driver(self.ctx, 7)
        self.assertEqual(7, started_bg["args"][2])

class CatalogueAndSubsetTests(FakeMO2, unittest.TestCase):
    def test_catalogue_invariants_and_subset_assembly(self):
        cat = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))
        rules = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))
        entries = {e["name"]: e for e in cat["entries"]}
        expected = {(114169, 695720): 11, (113002, 810478): 1, (82410, 532991): 1, (72981, 592438): 2,
                    (78477, 528102): 2, (88024, 478165): 1, (83457, 530410): 2, (85141, 502275): 2, (76261, 364142): 1}
        found, known = {}, {x["name"] for e in cat["entries"] for x in e.get("compatibility_patches") or []}
        for name, plugins in rules["fomod_plugins"].items():
            e = entries[name]
            self.assertTrue((e["plugins"], e["kind"]) == (plugins, "nexus") and set(plugins) <= known)
            found[(e["modid"], e["fileid"])] = len(plugins)
        self.assertEqual((expected, 23), (found, sum(found.values())))
        for name, ids in (("DynDOLOD 3 Standalone Alpha-221.1", (68518, 841042)), ("DynDOLOD Resources SE Alpha-60", (52897, 840833))):
            self.assertEqual(("nexus", ids), (entries[name]["kind"], (entries[name]["modid"], entries[name]["fileid"])))
        rows = [entries[n] for n in [*rules["fomod_plugins"], "DynDOLOD 3 Standalone Alpha-221.1", "DynDOLOD Resources SE Alpha-60"]]
        self.assertTrue(all(modops_size.selected_entry(r, cat, 1000) for r in rows))
        page = self.base / "click.html"
        modops.nexus_click_page(rows, page)
        html = page.read_text(encoding="utf-8")
        self.assertTrue(all(f"{m}" in html and f"{f}" in html for m, f in ((114169, 695720), (113002, 810478), (68518, 841042), (52897, 840833), (82410, 532991), (76261, 364142))))
        blk = cat["lod_generation"]
        self.assertTrue(blk["mode"] == "automated" and blk["automation"]["enabled"] and "Nexus-only" in blk["automation"]["acquisition"]
                        and cat["easynpc_generation"]["enabled"] and cat["build_pipeline"]["himbo"]["enabled"] and cat["new_game"]["enabled"]
                        and entries["EasyNPC Output"]["generation_policy"]["mode"] == "automated")
        for fn in ("modops_autogen.py", "modops_gui_run.py", "modops_newgame.py", "modops_uia.py"):
            txt = (ROOT / "tools" / fn).read_text(encoding="utf-8")
            self.assertTrue("nexusmods.com" not in txt and "nexus_link" not in txt)
        src, target = self.base / "fomod-src", self.base / "out"
        target.mkdir()
        for fld, plug in (("A", "Hub - Moon and Star.esp"), ("B", "Hub - Wyrmstooth.esp"), ("C", "Hub - Unwanted.esp")):
            (src / fld).mkdir(parents=True)
            (src / fld / plug).write_bytes(b"x")
        (src / "fomod").mkdir()
        (src / "fomod/ModuleConfig.xml").write_text(
            "<config><installSteps><installStep name='Patches'><optionalFileGroups><group name='Followers' type='SelectAny'><plugins>"
            "<plugin name='Moon'><files><folder source='A' destination=''/></files></plugin>"
            "<plugin name='Wyrm'><files><folder source='B' destination=''/></files></plugin>"
            "<plugin name='Other'><files><folder source='C' destination=''/></files></plugin>"
            "</plugins></group></optionalFileGroups></installStep></installSteps></config>", encoding="utf-8")
        ent = lambda n: self.entry(n, kind="nexus", modid=1, fileid=2)
        ans = modops.assemble_fomod(src, target, {"fomod_plugins": {"Hub Patches": ["hub - moon and star.esp", "Hub - Wyrmstooth.esp"]}}, ent("Hub Patches"))
        self.assertEqual(({"Hub - Moon and Star.esp", "Hub - Wyrmstooth.esp"}, 2, {"fomod_plugins": ["a.esp"]}, {}),
                         ({p.name for p in target.iterdir()}, len(ans), modops.install_rule_inputs({"fomod_plugins": {"A": ["a.esp"]}}, ent("A")),
                          modops.install_rule_inputs({"fomod_plugins": {"A": ["a.esp"]}}, ent("B"))))
        psrc, pout = self.base / "plain-src", self.base / "plain-out"
        (psrc / "Data").mkdir(parents=True)
        pout.mkdir()
        for plug in ("Env - Lux Patch.esp", "Env - Lux Orbis Patch.esp", "Env - 3DNPCs Patch.esp"):
            (psrc / "Data" / plug).write_bytes(b"x")
        (psrc / "Data/readme.txt").write_text("r")
        modops.assemble_fomod(psrc, pout, {"fomod_plugins": {"Env": ["Env - Lux Patch.esp"]}}, ent("Env"))
        self.assertEqual({"Env - Lux Patch.esp", "readme.txt"}, {p.name for p in pout.iterdir()})
