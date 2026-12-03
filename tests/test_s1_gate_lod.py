"""S1/S2: LOD leaves the go and verify gate; the QA gate rests on native facts and one camera shot."""
import contextlib, io, json, shutil, sys, types, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops  # noqa: E402
import test_action_qa as _aq, test_t22_qa_spot as _t22, test_t35_no_manual as _t35, test_t37_regress as _t37  # noqa: E402
import modops_autogen as ag, modops_build_pipeline as bp, modops_uiqa as ui, modops_worldqa as wq  # noqa: E402

SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}
BASES = ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output")
SOFT_GROUPS = ("jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames")
FP = "f" * 64

def lod_entries():
    return [{"name": "Lux", "kind": "local", "plugins": ["Lux.esp"]},
            *({"name": b, "kind": "generated", "generated_output": True, "enabled": True, "plugins": []} for b in BASES)]

def no_terrain_xedit(ctx):
    exe = Path(ctx.tools) / "xEdit/SSEEdit64.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"SSEEdit TfrmLODGen cbObjectsLOD")
    return exe

class LodChainTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.ctx.profile_dir
        self.profile.mkdir(parents=True, exist_ok=True)
        self.add_mod("Lux", plugin="Lux.esp")
        self.add_mod("DynDOLOD 3 Standalone", files=["DynDOLOD.exe", "TexGen.exe"])
        (self.profile / "modlist.txt").write_text("+Lux\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text("*Lux.esp\n", encoding="utf-8")
        (self.profile / ".modops-minimal-profile.json").write_text("{}", encoding="utf-8")
        modops.write_json(self.ctx.catalogue, {"entries": [], "lod_generation": SPEC})
        self.clock = _t35.FakeClock()
    def add_mod(self, name, plugin=None, files=()):
        folder = self.mo2 / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        if plugin:
            (folder / plugin).write_bytes(b"P" * 10)
        for rel in files:
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_bytes(b"x")
        return folder
    def add_output(self, base, fingerprint=FP, *, receipt=True):
        folder = self.add_mod(base, files=["x.bin"])
        if receipt:
            (folder / ".modops-autogen.json").write_text(json.dumps(
                {"schema": "modops.lod-auto.v1", "input_fingerprint": fingerprint, "tool": base.split()[0].lower()}), encoding="utf-8")
        return folder
    def hooks(self, *, fail_exe=None):
        logs, started = {}, []
        hooks = _t35.make_hooks(self.clock, logs=logs)
        def launch(exe, args):
            name = Path(exe).name
            started.append(name)
            if name != fail_exe:
                out = Path(args[1][3:].rstrip("\\"))
                out.mkdir(parents=True, exist_ok=True)
                (out / "out.bin").write_bytes(name.encode())
                logs[str(Path(exe).parent / ag.DEFAULT_TOOLS[Path(exe).stem.lower()]["log"])] = _t35.LOD_LOG_OK
            return _t35.FakeProc(clock=self.clock)
        hooks.launch, hooks.started = launch, started
        return hooks
    def ensure_xedit(self, ctx):
        exe = Path(ctx.tools) / "xEdit/SSEEdit64.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"xedit")
        return exe
    def run_lod(self, hooks, ensure_xedit=None):
        with mock.patch.object(ag, "default_hooks", return_value=hooks), \
             mock.patch("modops_xedit.ensure_xedit", ensure_xedit or self.ensure_xedit), \
             mock.patch("modops_stability.hardware_report", return_value={"free_ram_gb": 64}):
            return modops.run_lod_chain(self.ctx, [])
    def outputs_on_disk(self):
        return sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.name in BASES)
    def modlist(self):
        return (self.profile / "modlist.txt").read_text(encoding="utf-8")
    def plugins(self):
        return (self.profile / "plugins.txt").read_text(encoding="utf-8")

    def test_go_hooks_cli_gating_and_command_locks(self):
        with mock.patch.object(ag, "autogen_lod", side_effect=AssertionError("LOD in go")):
            modops.run_autogen(self.ctx, [], [])
        for err in (RuntimeError("boom"), modops.DesktopLeaseError("lost")):
            with mock.patch.object(modops, "run_lod_chain", side_effect=err):
                self.assertEqual("SKIPPED", modops._post_verify_lod(self.ctx, [])["status"])
        mk = lambda mode="VERIFY", closed=True, settings=None: types.SimpleNamespace(_go_report={"mode": mode, "game_closed": closed}, local_settings=settings or {})
        self.assertTrue(modops._lod_after_verify_due(mk(), 0) and modops._lod_after_verify_due(mk(settings={"lod_after_verify": True}), 0))
        self.assertFalse(any(modops._lod_after_verify_due(c, cd) for c, cd in (
            (mk(settings={"lod_after_verify": False}), 0), (mk(), 1), (mk(closed=None), 0), (mk(closed=False), 0), (mk(mode="PLAY"), 0), (mk(mode="BOOT_ONLY"), 0))))
        ctx = types.SimpleNamespace(_go_report={"result": "VERIFY_PASS", "mode": "VERIFY", "game_closed": True},
                                    _go_launch_budget=types.SimpleNamespace(backup=None, record=lambda: {"launch_attempts": 1}),
                                    _go_report_writable=True, profile_dir=self.profile)
        with contextlib.redirect_stdout(out := io.StringIO()):
            modops._announce_final_verify(ctx)
        saved = json.loads((self.profile / "modops-verify.json").read_text(encoding="utf-8"))
        self.assertTrue("VERIFY_PASS" in out.getvalue() and (saved["result"], saved["launch_attempts"]) == ("VERIFY_PASS", 1))
        fake = types.SimpleNamespace(profile_dir=self.profile, profile="X")
        for st, code in (("CURRENT", 0), ("DISABLED", 0), ("PARTIAL_DISABLED", 1), ("FAILED", 1), ("WAITING_FOR_NEXUS_CLICK", 1)):
            with mock.patch.object(modops, "Context", return_value=fake), mock.patch.object(modops, "require_owned_profile"), \
                 mock.patch.object(modops, "run_lod_command", return_value={"status": st}) as cmd, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(code, modops.main(["lod", "--profile", "X"]))
                cmd.assert_called_once_with(fake)
        with mock.patch.object(modops, "run_lod_chain") as chain, mock.patch.object(modops, "read_catalogue", return_value=[]):
            for sky, mo2 in ((True, False), (False, True)):
                with mock.patch.object(modops, "skyrim_running", return_value=sky), mock.patch("modops_worldqa.mo2_running", return_value=mo2), self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            with mock.patch.object(modops, "skyrim_running", return_value=False), mock.patch("modops_worldqa.mo2_running", return_value=False), modops._translate_profile_lock(self.ctx) as held:
                self.assertTrue(held)
                with self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            chain.assert_not_called()
        with mock.patch.object(modops, "run_lod_chain", return_value={"status": "CURRENT"}) as chain, mock.patch.object(modops, "read_catalogue", return_value=["entries"]), \
             mock.patch.object(modops, "skyrim_running", return_value=False), mock.patch("modops_worldqa.mo2_running", return_value=False):
            self.assertEqual({"status": "CURRENT"}, modops.run_lod_command(self.ctx))
        chain.assert_called_once_with(self.ctx, ["entries"])

    def test_chain_rollbacks_prebuilt_xlodgen_and_quarantine(self):
        self.assertEqual(("FAILED", []), (self.run_lod(self.hooks(fail_exe="TexGen.exe"))["status"], self.outputs_on_disk()))
        hooks = self.hooks(fail_exe="DynDOLOD.exe")
        res = self.run_lod(hooks)
        self.assertEqual(("FAILED", ["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], [], sorted(BASES[:2]), False, "+Lux\n", "FAILED", False),
                         (res["status"], hooks.started, self.outputs_on_disk(), sorted(res["rolled_back"]), "enabled" in res, self.modlist(),
                          json.loads((self.profile / "modops-lod-auto.json").read_text())["status"], (self.profile / ag.PENDING_LOD_FILE).exists()))
        self.assertNotIn("dyndolod", self.plugins().casefold())
        hooks_ok = self.hooks()
        ok = self.run_lod(hooks_ok)
        pending = json.loads((self.profile / ag.PENDING_LOD_FILE).read_text(encoding="utf-8"))
        self.assertEqual(("CURRENT", ["TexGen.exe", "xLODGen.exe", "DynDOLOD.exe"], sorted(BASES), sorted(BASES), False, ("+Lux\n", "*Lux.esp\n"),
                          sorted(BASES), "CURRENT", True),
                         (ok["status"], hooks_ok.started, self.outputs_on_disk(), sorted(ok["pending"]), "enabled" in ok, (self.modlist(), self.plugins()),
                          sorted(r["mod"] for r in pending["rows"]), json.loads((self.profile / "modops-lod-run.json").read_text())["status"], ag.lod_chain_state(self.ctx)["complete"]))
        self.assertTrue(all(r["kind"] == "lod" and r["fingerprint"] for r in pending["rows"]))
        old = {b: (self.mo2 / "mods" / b / "out.bin").read_bytes() for b in BASES}
        self.add_mod("Newmod", plugin="New.esp")
        (self.profile / "modlist.txt").write_text("+Newmod\n+Lux\n", encoding="utf-8")
        self.assertEqual(("FAILED", sorted(BASES), old),
                         (self.run_lod(self.hooks(fail_exe="DynDOLOD.exe"))["status"], self.outputs_on_disk(), {b: (self.mo2 / "mods" / b / "out.bin").read_bytes() for b in BASES}))

    def test_prebuilt_xlodgen_and_quarantine(self):
        h_nt = self.hooks()
        r_nt = self.run_lod(h_nt, ensure_xedit=no_terrain_xedit)
        self.assertTrue((h_nt.started, r_nt["status"], sorted(r_nt["rolled_back"]), self.outputs_on_disk(), modops.lod_exit_code(r_nt))
                        == (["TexGen.exe", "DynDOLOD.exe"], "FAILED", sorted(("TexGen Output", "DynDOLOD Output")), [], 1)
                        and "LOD_CHAIN_INCOMPLETE" in r_nt["error"] and json.loads((self.profile / "modops-lod-auto.json").read_text())["status"] != "CURRENT")
        modops.write_profile(self.ctx, lod_entries())
        self.assertTrue(all(b not in self.modlist() for b in BASES))
        for receipt in (False, True):
            fld = self.add_output("xLODGen Terrain Output - E113", fingerprint="old", receipt=receipt)
            r2 = self.run_lod(self.hooks(), ensure_xedit=no_terrain_xedit)
            self.assertEqual(("CURRENT", "PRESERVED_PREBUILT", True, 0),
                             (r2["status"], r2["tools"]["xlodgen"]["status"], ag.lod_chain_state(self.ctx)["complete"], modops.lod_exit_code(r2)))
            for b in ("TexGen Output", "DynDOLOD Output"):
                shutil.rmtree(self.mo2 / "mods" / b)
            shutil.rmtree(fld)
            (self.profile / "modops-lod-auto.json").unlink(missing_ok=True)
        self.assertEqual([], ag.disable_partial_lod_chain(self.ctx))
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", receipt=False)
        self.add_output("DynDOLOD Output", receipt=False)
        st = ag.lod_chain_state(self.ctx)
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+Lux\n", encoding="utf-8")
        self.assertEqual(((False, True), [], False), ((st["mixed"], st["complete"]), ag.disable_partial_lod_chain(self.ctx), (self.profile / "modops-quarantine.json").exists()))
        shutil.rmtree(self.mo2 / "mods/xLODGen Terrain Output")
        (self.mo2 / "mods/DynDOLOD Output/DynDOLOD.esm").write_bytes(b"P" * 10)
        (self.mo2 / "mods/DynDOLOD Output/.modops-autogen.json").write_text(json.dumps({"schema": "modops.lod-auto.v1", "input_fingerprint": FP, "tool": "dyndolod"}))
        (self.mo2 / "mods/TexGen Output/.modops-autogen.json").write_text(json.dumps({"schema": "modops.lod-auto.v1", "input_fingerprint": FP, "tool": "texgen"}))
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        (self.profile / "plugins.txt").write_text("*Lux.esp\n*DynDOLOD.esm\n", encoding="utf-8")
        with mock.patch.object(ag, "autogen_lod", return_value={"status": "CURRENT"}), mock.patch("modops_plugincheck.gate"), mock.patch.object(modops, "repair_active_masters"):
            rp = modops.run_lod_chain(self.ctx, [])
        self.assertEqual(("PARTIAL_DISABLED", 1, "-TexGen Output\n-DynDOLOD Output\n+Lux\n", "*Lux.esp\n", {"TexGen Output", "DynDOLOD Output"}),
                         (rp["status"], modops.lod_exit_code(rp), self.modlist(), self.plugins(), set(json.loads((self.profile / "modops-quarantine.json").read_text()))))
        ents = lod_entries()
        ents[3]["plugins"] = ["DynDOLOD.esm"]
        for _ in range(2):
            modops.write_profile(self.ctx, ents)
            self.assertTrue("-TexGen Output" in self.modlist() and "+DynDOLOD Output" not in self.modlist() and "DynDOLOD.esm" not in self.plugins())

    def test_mixed_killed_pending_lifecycle_and_absent_outputs(self):
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", fingerprint="a" * 64)
        self.add_output("DynDOLOD Output", fingerprint="b" * 64)
        self.assertEqual((True, False), (ag.lod_chain_state(self.ctx)["mixed"], ag.lod_chain_state(self.ctx)["complete"]))
        (self.profile / "modlist.txt").write_text("+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n+Lux\n", encoding="utf-8")
        self.assertEqual([], ag.recover_killed_lod(self.ctx))
        (self.profile / "modops-lod-auto.json").write_text(json.dumps({"status": "RUNNING", "input_fingerprint": "a" * 64}))
        self.assertEqual((sorted(BASES), False, "INTERRUPTED", []),
                         (sorted(ag.recover_killed_lod(self.ctx)), "+DynDOLOD Output" in self.modlist(),
                          json.loads((self.profile / "modops-lod-auto.json").read_text())["status"], ag.recover_killed_lod(self.ctx)))
        (self.profile / "modops-quarantine.json").unlink(missing_ok=True)
        seen, hooks = [], self.hooks()
        inner = hooks.launch
        hooks.launch = lambda exe, args: seen.append(json.loads((self.profile / "modops-lod-auto.json").read_text())["status"]) or inner(exe, args)
        self.assertEqual(("CURRENT", {"RUNNING"}), (self.run_lod(hooks)["status"], set(seen)))
        rec = self.mo2 / "mods/DynDOLOD Output/.modops-autogen.json"
        rec.write_text(json.dumps({**json.loads(rec.read_text()), "input_fingerprint": "older"}))
        self.assertTrue(ag.lod_chain_state(self.ctx)["mixed"])
        h2 = self.hooks()
        self.assertEqual(("CURRENT", ["DynDOLOD.exe"], True), (self.run_lod(h2)["status"], h2.started, ag.lod_chain_state(self.ctx)["complete"]))

    def test_pending_lifecycle_and_absent_outputs(self):
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        self.ctx._autogen_fresh = []
        self.assertEqual(3, len(ag.load_pending_lod(self.ctx)))
        ag.clear_pending_lod(self.ctx)
        self.assertEqual([], [r for r in self.ctx._autogen_fresh if r.get("kind") == "lod"])
        h0 = self.hooks()
        r0 = self.run_lod(h0)
        self.assertTrue((r0["status"], h0.started) == ("CURRENT", []) and "pending" not in r0 and not (self.profile / ag.PENDING_LOD_FILE).exists())
        self.ctx._autogen_fresh = [{"mod": b, "kind": "lod", "state_path": "", "fingerprint": "x"} for b in BASES]
        self.run_lod(self.hooks())
        self.assertFalse((self.profile / ag.PENDING_LOD_FILE).exists())
        for b in BASES:
            shutil.rmtree(self.mo2 / "mods" / b)
        (self.profile / "modops-lod-auto.json").unlink()
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        shutil.rmtree(self.mo2 / "mods/DynDOLOD Output")
        self.ctx._autogen_fresh = []
        self.assertEqual(([], False), (ag.load_pending_lod(self.ctx), (self.profile / ag.PENDING_LOD_FILE).exists()))
        for b in ("TexGen Output", "xLODGen Terrain Output"):
            shutil.rmtree(self.mo2 / "mods" / b)
        (self.profile / "modops-lod-auto.json").unlink()
        (self.profile / "modops-quarantine.json").unlink(missing_ok=True)
        self.assertEqual("CURRENT", self.run_lod(self.hooks())["status"])
        entries = lod_entries()
        self.ctx._autogen_fresh = []
        self.assertEqual(sorted(BASES), sorted(r["mod"] for r in ag.load_pending_lod(self.ctx)))
        modops.write_profile(self.ctx, entries)
        self.assertTrue(all("+" + b in self.modlist() for b in BASES))
        rolled = modops.rollback_fresh_autogen(self.ctx, {"save_check": {}}, {"status": "CRASH", "reason": "CTD"})
        self.assertEqual((sorted(BASES), "ROLLED_BACK", False),
                         (sorted(r["mod"] for r in rolled), json.loads((self.profile / "modops-lod-auto.json").read_text())["status"], (self.profile / ag.PENDING_LOD_FILE).exists()))
        self.assertTrue(all("-" + b in self.modlist() for b in BASES))
        modops.write_profile(self.ctx, entries)
        self.assertTrue(all("+" + b not in self.modlist() for b in BASES))
        h_rej = self.hooks()
        self.assertEqual(("REJECTED", []), (self.run_lod(h_rej)["status"], h_rej.started))
        for b in BASES:
            shutil.rmtree(self.mo2 / "mods" / b, ignore_errors=True)
        (self.profile / "modops-quarantine.json").unlink(missing_ok=True)
        self.add_output("TexGen Output")
        with mock.patch.object(ag, "autogen_lod", return_value={"status": "FAILED"}), \
             mock.patch("modops_plugincheck.gate") as gate, mock.patch.object(modops, "repair_active_masters") as repair:
            rf = modops.run_lod_chain(self.ctx, [])
        self.assertTrue(rf["partial_chain_disabled"] == ["TexGen Output"] and gate.called and gate.call_args.kwargs.get("fix"))
        repair.assert_called_once_with(self.ctx)
        shutil.rmtree(self.mo2 / "mods/TexGen Output")
        modops.write_profile(self.ctx, [{"name": "Lux", "kind": "local", "plugins": ["Lux.esp"]},
            {"name": "DynDOLOD Output - E115", "kind": "generated", "generated_output": True, "enabled": True, "plugins": ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"]},
            {"name": "TexGen Output - E114", "kind": "generated", "generated_output": True, "enabled": True, "plugins": []}])
        self.assertTrue("DynDOLOD" not in self.modlist() and "TexGen" not in self.modlist() and "*Lux.esp" in self.plugins()
                        and all(n not in self.plugins() for n in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp")))

class BodyslideCameraAndActionGateTests(FakeMO2, unittest.TestCase):
    def run_pinned(self, bridge_factory, fault="none"):
        orig = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig(*a, place_spot=True, pin_camera=True, **k)):
            return _aq.ActionQAOffline().run_actions(fault, bridge_factory=bridge_factory)
    def test_bodyslide_camera_action_and_native_gates(self):
        ev = self.mo2 / "modops/bodyslide-merge-failed.json"
        bp._write_body_failure_evidence(self.ctx, {"output_mod": "BS", "preset": "P"}, "X", "d")
        self.assertTrue(ev.is_file())
        bp._clear_body_failure_evidence(self.ctx)
        self.assertFalse(ev.exists())
        bp._clear_body_failure_evidence(self.ctx)
        vd = lambda **ov: {**{n: {"status": "PASS"} for n in wq.CAMERA_JUDGED_GROUPS}, **ov}
        blk, warn = ui.camera_gate(vd(draw_sword={"status": "FAIL", "reason": "VISION_WRONG_CHOICE"}, block={"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE"}))
        self.assertEqual(([], {"draw_sword", "block"}, (["third_person"], []), (["third_person"], []), ["third_person"], ["third_person"]),
                         (blk, {w["group"] for w in warn}, ui.camera_gate(vd(third_person={"status": "FAIL"})), ui.camera_gate(vd(third_person={"status": "UNVERIFIED"})),
                          ui.camera_gate({})[0], ui.camera_gate(None)[0]))
        asked, seen = [], []
        judge = lambda path, prompt, choices, expected, **kw: asked.append((prompt, expected)) or {"status": "PASS", "backend": "x", "answer": {"choice": expected, "confidence": .95}}
        self.assertTrue((ui.camera_verdict({"path": "a.png"}, judge=judge, gating=True)["status"], len(asked)) == ("PASS", 1)
                        and "rendered, opaque and present" in asked[0][0] and "head to" not in asked[0][0])
        asked.clear()
        self.assertEqual(("PASS", 2), (ui.camera_verdict({"path": "a.png"}, judge=judge)["status"], len(asked)))
        ui.camera_group_verdict({"screenshot": {"path": "a.png"}}, judge=lambda p, q, ch, ex, **kw: seen.append(ex) or {"status": "PASS", "answer": {"choice": ex, "confidence": .95}}, gating=True)
        self.assertEqual(["present"], seen)
        class LateFrameRefusalBridge(_t37.ZoomBridge):
            def __init__(self, clock, **kw):
                super().__init__(clock, **kw)
                self.spots = 0
            def request(self, cmd, **kw):
                self.spots += cmd == "spot"
                self.refuse_frame = self.spots >= 2
                return super().request(cmd, **kw)
        class LateSpotDriftBridge(_t37.ZoomBridge):
            def __init__(self, clock, **kw):
                super().__init__(clock, **kw)
                self.spots = 0
            def request(self, cmd, **kw):
                if cmd == "spot":
                    self.spots += 1
                    self.drift = self.spots >= 2
                    if self.drift:
                        self.state.update(pos_x=17000.0, pos_y=-46000.0, pos_z=-100.0, yaw=0.0)
                return super().request(cmd, **kw)
        class TiltBridge(_t37.ZoomBridge):
            def __init__(self, clock, **kw):
                super().__init__(clock, **kw)
                self.spots = 0
            def request(self, cmd, **kw):
                self.spots += cmd == "spot"
                rep = super().request(cmd, **kw)
                return dict(rep, pitch=1.2) if self.spots >= 2 and (rep.get("attack_state") or rep.get("blocking") or rep.get("casting_flames")) else rep
        class LosTimeoutBridge(_t37.ZoomBridge):
            def request(self, cmd, **kw):
                return (_ for _ in ()).throw(wq.NativeQAError("NATIVE_REPLY_TIMEOUT")) if cmd == "camera_los" else super().request(cmd, **kw)
        grp = lambda r, n: next(g for g in r["groups"] if g["name"] == n)
        res, _, br = self.run_pinned(lambda c: LateFrameRefusalBridge(c))
        self.assertEqual(("PASS", 0), (res["status"], br.calls.count("yaw_step")))
        for n in SOFT_GROUPS:
            row = grp(res, n)
            self.assertEqual(("PASS", "CAMERA_FRAME_UNVERIFIED", "SKIPPED", False),
                             (row["status"], row["camera_report"]["frame_camera"]["reason"], row["camera_report"]["shot"]["status"], "screenshot" in row))
        self.assertTrue(grp(res, "jump_sprint")["during"]["sprinting"] and grp(res, "draw_sword")["after"]["weapon_drawn"]
                        and grp(res, "light_attacks")["during"]["attack_state"] > 0 and grp(res, "block")["during"]["blocking"]
                        and grp(res, "flames")["during"]["casting_flames"] and "screenshot" in grp(res, "third_person") and "camera_report" not in grp(res, "third_person"))
        vds = {g["name"]: ui.camera_group_verdict(g, judge=lambda p, q, ch, ex, **k: {"status": "PASS", "answer": {"choice": ex, "confidence": .95}}, gating=g["name"] == ui.CAMERA_GATING_GROUP)
               for g in res["groups"] if g["name"] in wq.CAMERA_JUDGED_GROUPS}
        b_v, w_v = ui.camera_gate(vds)
        self.assertEqual(([], set(SOFT_GROUPS)), (b_v, {w["group"] for w in w_v}))
        r_drift, *_ = self.run_pinned(lambda c: LateSpotDriftBridge(c, drift=False))
        self.assertEqual(("UNVERIFIED", "QA_SPOT_UNVERIFIED", "sheathe_first_person"), (r_drift["status"], r_drift["reason"], r_drift["failed_group"]))
        for n in SOFT_GROUPS:
            cr = grp(r_drift, n)["camera_report"]
            self.assertEqual(("PASS", "QA_SPOT_UNVERIFIED", "SKIPPED", "SKIPPED"), (grp(r_drift, n)["status"], cr["place_at_spot"]["reason"], cr["level"]["status"], cr["shot"]["status"]))
        r_tilt, *_ = self.run_pinned(lambda c: TiltBridge(c))
        self.assertTrue(r_tilt["status"] == "PASS" and "camera_report" not in grp(r_tilt, "third_person"))
        for n in ("light_attacks", "power_attack", "block", "flames"):
            cr = grp(r_tilt, n)["camera_report"]
            self.assertEqual(("CAMERA_NOT_LEVEL_DURING_ACTION", "SKIPPED"), (cr["level_during_action"]["reason"], cr["shot"]["status"]))
        r_tp, *_ = self.run_pinned(lambda c: _t37.ZoomBridge(c, refuse_frame=True))
        self.assertEqual(("UNVERIFIED", "CAMERA_FRAME_UNVERIFIED", "third_person"), (r_tp["status"], r_tp["reason"], r_tp["failed_group"]))
        for fault, rsn, gname in (("unconfirmed_attack", "ATTACK_STATE_UNVERIFIED", "light_attacks"), ("unconfirmed_block", "BLOCK_STATE_UNVERIFIED", "block"),
                                  ("unconfirmed_cast", "CAST_STATE_UNVERIFIED", "flames"), ("unconfirmed_sprint", None, "jump_sprint")):
            r_f, *_ = self.run_pinned(lambda c: LateFrameRefusalBridge(c), fault=fault)
            self.assertEqual(("UNVERIFIED", gname), (r_f["status"], r_f["failed_group"]))
            if rsn:
                self.assertIn(r_f["reason"], (rsn, "NATIVE_STATE_UNVERIFIED"))
        r_los, *_ = self.run_pinned(lambda c: LosTimeoutBridge(c))
        rec_l = grp(r_los, "light_attacks")["camera_clear"]["light_attacks"]
        r_ok, _, br_ok = self.run_pinned(lambda c: _t37.ZoomBridge(c))
        r_sp, *_ = _t22.SpotActionTests().run_with_spot(drift=True)
        self.assertEqual((("PASS", True, False), ("PASS", 0, False), ("UNVERIFIED", "QA_SPOT_UNVERIFIED")),
                         ((r_los["status"], rec_l["unavailable"], rec_l["clear"]),
                          (r_ok["status"], br_ok.calls.count("yaw_step"), hasattr(wq, "CAMERA_CLEAR_MAX_STEPS")),
                          (r_sp["status"], r_sp["reason"])))

if __name__ == "__main__":
    unittest.main()
