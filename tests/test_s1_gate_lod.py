import contextlib, io, json, shutil, types, unittest
from unittest import mock
from fixture import FakeLod, FakeMO2, modops, put, pm, pn, po, rbytes, rjson, rtxt, wjson, ae, af, ain, at  # noqa: E402
import test_action_qa as _aq, test_t22_qa_spot as _t22, test_t37_regress as _t37  # noqa: E402
import modops_autogen as ag, modops_build_pipeline as bp, modops_uiqa as ui, modops_worldqa as wq  # noqa: E402
SPEC = {"automation": {"enabled": True, "idle_wait_seconds": 0, "worldspaces": ["Tamriel", "DLC2SolstheimWorld"]}}
BASES = ("TexGen Output", "xLODGen Terrain Output", "DynDOLOD Output")
SOFT_GROUPS = ("jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames")
FP = "f" * 64
def lod_entries():
    return [{"name": "Lux", "kind": "local", "plugins": ["Lux.esp"]}, *({"name": b, "kind": "generated", "generated_output": True, "enabled": True, "plugins": []} for b in BASES)]
class LodChainTests(FakeLod, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tools_installed()
        self.profile_files(modlist="+Lux\n", plugins="*Lux.esp\n")
        put(self.profile / ".modops-minimal-profile.json", "{}")
        modops.write_json(self.ctx.catalogue, {"entries": [], "lod_generation": SPEC})
    def add_output(self, base, fingerprint=FP, *, receipt=True):
        folder = self.add_mod(base, files=["x.bin"])
        if receipt:
            wjson(folder / ".modops-autogen.json", {"schema": "modops.lod-auto.v1", "input_fingerprint": fingerprint, "tool": base.split()[0].lower()})
        return folder
    def run_lod(self, hooks, offline=False):
        with po(ag, "default_hooks", hooks), po(ag, "ensure_xlodgen", self.ctx.tools / "xlodgen/x/xLODGenx64.exe",
            se=OSError("offline") if offline else None), pm("modops_stability.hardware_report", {"free_ram_gb": 64}):
            return modops.run_lod_chain(self.ctx, [])
    def outputs_on_disk(self):
        return sorted(p.name for p in (self.mo2 / "mods").iterdir() if p.name in BASES)
    def modlist(self):
        return rtxt(self.profile / "modlist.txt")
    def plugins(self):
        return rtxt(self.profile / "plugins.txt")
    def test_go_hooks_cli_gating_and_command_locks(self):
        with po(ag, "autogen_lod", se=AssertionError("LOD in go")):
            modops.run_autogen(self.ctx, [])
        fake = types.SimpleNamespace(profile_dir=self.profile, profile="X", mo2=self.mo2)
        for st, code in (("CURRENT", 0), ("DISABLED", 0), ("PARTIAL_DISABLED", 1), ("FAILED", 1), ("WAITING_FOR_NEXUS_CLICK", 1)):
            with po(modops, "Context", fake), po(modops, "require_owned_profile"), po(modops, "run_lod_command",
                {"status": st}) as cmd, contextlib.redirect_stdout(io.StringIO()):
                ae(code, modops.main(["lod", "--profile", "X"]))
                cmd.assert_called_once_with(fake)
        with po(modops, "run_lod_chain") as chain, po(modops, "read_catalogue", []):
            for sky, mo2 in ((True, False), (False, True)):
                with po(modops, "skyrim_running", sky), pm("modops_worldqa.mo2_running", mo2), self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            with po(modops, "skyrim_running", False), pm("modops_worldqa.mo2_running", False), modops._translate_profile_lock(self.ctx) as held:
                at(held)
                with self.assertRaises(modops.ModopsError):
                    modops.run_lod_command(self.ctx)
            chain.assert_not_called()
        with po(modops, "run_lod_chain", {"status": "CURRENT"}) as chain, po(modops, "read_catalogue", ["entries"]), po(modops, "skyrim_running",
            False), pm("modops_worldqa.mo2_running", False):
            ae({"status": "CURRENT"}, modops.run_lod_command(self.ctx))
        chain.assert_called_once_with(self.ctx, ["entries"])
    def test_chain_rollbacks_kept_terrain_and_quarantine(self):
        ae(("FAILED", []), (self.run_lod(self.hooks_for_success(fail_exe="TexGen.exe"))["status"], self.outputs_on_disk()))
        hooks = self.hooks_for_success(fail_exe="DynDOLOD.exe")
        res = self.run_lod(hooks)
        ae(("FAILED", ["TexGen.exe", "xLODGenx64.exe", "DynDOLOD.exe"], [], sorted(BASES[:2]), False, "+Lux\n", "FAILED", False),
            (res["status"], hooks.started, self.outputs_on_disk(), sorted(res["rolled_back"]), "enabled" in res, self.modlist(),
            rjson(self.profile / "modops-lod-auto.json")["status"], (self.profile / ag.PENDING_LOD_FILE).exists()))
        self.assertNotIn("dyndolod", self.plugins().casefold())
        hooks_ok = self.hooks_for_success()
        ok = self.run_lod(hooks_ok)
        pending = rjson(self.profile / ag.PENDING_LOD_FILE)
        self.assertEqual(("CURRENT", ["TexGen.exe", "xLODGenx64.exe", "DynDOLOD.exe"], sorted(BASES), sorted(BASES), False, ("+Lux\n", "*Lux.esp\n"), sorted(BASES), "CURRENT", True), (ok["status"], hooks_ok.started, self.outputs_on_disk(), sorted(ok["pending"]), "enabled" in ok, (self.modlist(), self.plugins()), sorted(r["mod"] for r in pending["rows"]), json.loads((self.profile / "modops-lod-run.json").read_text())["status"], ag.lod_chain_state(self.ctx)["complete"]))
        at(all(r["kind"] == "lod" and r["fingerprint"] for r in pending["rows"]))
        old = {b: rbytes(self.mp(b) / "out.bin") for b in BASES}
        self.add_mod("Newmod", plugin="New.esp")
        self.profile_files(modlist="+Newmod\n+Lux\n", plugins="*New.esp\n*Lux.esp\n")
        ae(("FAILED", sorted(BASES), old), (self.run_lod(self.hooks_for_success(fail_exe="DynDOLOD.exe"))["status"], self.outputs_on_disk(),
            {b: rbytes(self.mp(b) / "out.bin") for b in BASES}))
    def test_kept_terrain_and_quarantine(self):
        h_nt = self.hooks_for_success()
        r_nt = self.run_lod(h_nt, offline=True)
        kept = ["DynDOLOD Output", "TexGen Output"]
        ae((["TexGen.exe", "DynDOLOD.exe"], "CURRENT", False, kept, 0, "CURRENT"), (h_nt.started, r_nt["status"], "rolled_back" in r_nt,
            self.outputs_on_disk(), modops.lod_exit_code(r_nt), rjson(self.profile / "modops-lod-auto.json")["status"]))
        ain("遠處地形 LOD 維持原狀", r_nt["reason"])
        for b in kept: shutil.rmtree(self.mp(b))
        (self.profile / "modops-lod-auto.json").unlink()
        modops.write_profile(self.ctx, lod_entries())
        at(all(b not in self.modlist() for b in BASES))
        for receipt in (False, True):
            fld = self.add_output("xLODGen Terrain Output - E113", fingerprint="old", receipt=receipt)
            r2 = self.run_lod(self.hooks_for_success(), offline=True)
            ae(("CURRENT", "KEPT", True, 0), (r2["status"], r2["tools"]["xlodgen"]["status"], ag.lod_chain_state(self.ctx)["complete"],
                modops.lod_exit_code(r2)))
            for b in ("TexGen Output", "DynDOLOD Output"):
                shutil.rmtree(self.mp(b))
            shutil.rmtree(fld)
            (self.profile / "modops-lod-auto.json").unlink(missing_ok=True)
        ae([], ag.disable_partial_lod_chain(self.ctx))
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", receipt=False)
        self.add_output("DynDOLOD Output", receipt=False)
        st = ag.lod_chain_state(self.ctx)
        put(self.profile / "modlist.txt", "+TexGen Output\n+Lux\n")
        ae(((False, True), [], False), ((st["mixed"], st["complete"]), ag.disable_partial_lod_chain(self.ctx),
            (self.profile / "modops-quarantine.json").exists()))
        shutil.rmtree(self.mp('xLODGen Terrain Output'))
        put(self.mp('DynDOLOD Output/DynDOLOD.esm'), b"P" * 10)
        wjson(self.mp('DynDOLOD Output/.modops-autogen.json'), {"schema": "modops.lod-auto.v1", "input_fingerprint": FP, "tool": "dyndolod"})
        wjson(self.mp('TexGen Output/.modops-autogen.json'), {"schema": "modops.lod-auto.v1", "input_fingerprint": FP, "tool": "texgen"})
        self.profile_files(modlist="+TexGen Output\n+DynDOLOD Output\n+Lux\n", plugins="*Lux.esp\n*DynDOLOD.esm\n")
        with po(ag, "autogen_lod", {"status": "CURRENT"}), pm("modops_vfs_engine.gate"), po(modops, "repair_active_masters"):
            rp = modops.run_lod_chain(self.ctx, [])
        ae(("PARTIAL_DISABLED", 1, "-TexGen Output\n-DynDOLOD Output\n+Lux\n", "*Lux.esp\n", {"TexGen Output", "DynDOLOD Output"}),
            (rp["status"], modops.lod_exit_code(rp), self.modlist(), self.plugins(), set(rjson(self.profile / "modops-quarantine.json"))))
        ents = lod_entries()
        ents[3]["plugins"] = ["DynDOLOD.esm"]
        for _ in range(2):
            modops.write_profile(self.ctx, ents)
            at("-TexGen Output" in self.modlist() and "+DynDOLOD Output" not in self.modlist() and "DynDOLOD.esm" not in self.plugins())
    def test_mixed_killed_pending_lifecycle_and_absent_outputs(self):
        self.add_output("TexGen Output", fingerprint="a" * 64)
        self.add_output("xLODGen Terrain Output", fingerprint="a" * 64)
        self.add_output("DynDOLOD Output", fingerprint="b" * 64)
        ae((True, False), (ag.lod_chain_state(self.ctx)["mixed"], ag.lod_chain_state(self.ctx)["complete"]))
        put(self.profile / "modlist.txt", "+TexGen Output\n+xLODGen Terrain Output\n+DynDOLOD Output\n+Lux\n")
        ae([], ag.recover_killed_lod(self.ctx))
        wjson(self.profile / "modops-lod-auto.json", {"status": "RUNNING", "input_fingerprint": "a" * 64})
        ae((sorted(BASES), False, "INTERRUPTED", []), (sorted(ag.recover_killed_lod(self.ctx)), "+DynDOLOD Output" in self.modlist(),
            rjson(self.profile / "modops-lod-auto.json")["status"], ag.recover_killed_lod(self.ctx)))
        (self.profile / "modops-quarantine.json").unlink(missing_ok=True)
        seen, hooks = [], self.hooks_for_success()
        inner = hooks.launch
        hooks.launch = lambda exe, args: seen.append(rjson(self.profile / "modops-lod-auto.json")["status"]) or inner(exe, args)
        ae(("CURRENT", {"RUNNING"}), (self.run_lod(hooks)["status"], set(seen)))
        rec = self.mp('DynDOLOD Output/.modops-autogen.json')
        wjson(rec, {**rjson(rec), "input_fingerprint": "older"})
        at(ag.lod_chain_state(self.ctx)["mixed"])
        h2 = self.hooks_for_success()
        ae(("CURRENT", [], True), (self.run_lod(h2)["status"], h2.started, ag.lod_chain_state(self.ctx)["complete"]))
    def test_pending_lifecycle_and_absent_outputs(self):
        ae("CURRENT", self.run_lod(self.hooks_for_success())["status"])
        self.ctx._autogen_fresh = []
        ae(3, len(ag.load_pending_lod(self.ctx)))
        ag.clear_pending_lod(self.ctx)
        ae([], [r for r in self.ctx._autogen_fresh if r.get("kind") == "lod"])
        h0 = self.hooks_for_success()
        r0 = self.run_lod(h0)
        at((r0["status"], h0.started) == ("CURRENT", []) and "pending" not in r0 and not (self.profile / ag.PENDING_LOD_FILE).exists())
        self.ctx._autogen_fresh = [{"mod": b, "kind": "lod", "state_path": "", "fingerprint": "x"} for b in BASES]
        self.run_lod(self.hooks_for_success())
        af((self.profile / ag.PENDING_LOD_FILE).exists())
        for b in BASES:
            shutil.rmtree(self.mp(b))
        (self.profile / "modops-lod-auto.json").unlink()
        ae("CURRENT", self.run_lod(self.hooks_for_success())["status"])
        shutil.rmtree(self.mp('DynDOLOD Output'))
        self.ctx._autogen_fresh = []
        ae(([], False), (ag.load_pending_lod(self.ctx), (self.profile / ag.PENDING_LOD_FILE).exists()))
        for b in ("TexGen Output", "xLODGen Terrain Output"):
            shutil.rmtree(self.mp(b))
        (self.profile / "modops-lod-auto.json").unlink()
        (self.profile / "modops-quarantine.json").unlink(missing_ok=True)
        ae("CURRENT", self.run_lod(self.hooks_for_success())["status"])
        entries = lod_entries()
        self.ctx._autogen_fresh = []
        ae(sorted(BASES), sorted(r["mod"] for r in ag.load_pending_lod(self.ctx)))
        modops.write_profile(self.ctx, entries)
        at(all("+" + b in self.modlist() for b in BASES))
        rolled = modops.rollback_fresh_autogen(self.ctx, {"save_check": {}}, {"status": "CRASH", "reason": "CTD"})
        ae((sorted(BASES), "ROLLED_BACK", False), (sorted(r["mod"] for r in rolled), rjson(self.profile / "modops-lod-auto.json")["status"],
            (self.profile / ag.PENDING_LOD_FILE).exists()))
        at(all("-" + b in self.modlist() for b in BASES))
        modops.write_profile(self.ctx, entries)
        at(all("+" + b not in self.modlist() for b in BASES))
        h_rej = self.hooks_for_success()
        ae(("REJECTED", []), (self.run_lod(h_rej)["status"], h_rej.started))
        for b in BASES:
            shutil.rmtree(self.mp(b), ignore_errors=True)
        (self.profile / "modops-quarantine.json").unlink(missing_ok=True)
        self.add_output("TexGen Output")
        with po(ag, "autogen_lod", {"status": "FAILED"}), pm("modops_vfs_engine.gate") as gate, po(modops, "repair_active_masters") as repair:
            rf = modops.run_lod_chain(self.ctx, [])
        at(rf["partial_chain_disabled"] == ["TexGen Output"] and gate.called and gate.call_args.kwargs.get("fix"))
        repair.assert_called_once_with(self.ctx)
        shutil.rmtree(self.mp('TexGen Output'))
        modops.write_profile(self.ctx, [{"name": "Lux", "kind": "local", "plugins": ["Lux.esp"]}, {"name": "DynDOLOD Output - E115", "kind": "generated", "generated_output": True, "enabled": True, "plugins": ["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp"]}, {"name": "TexGen Output - E114", "kind": "generated", "generated_output": True, "enabled": True, "plugins": []}])
        self.assertTrue("DynDOLOD" not in self.modlist() and "TexGen" not in self.modlist() and "*Lux.esp" in self.plugins() and all(n not in self.plugins() for n in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp")))
class BodyslideCameraAndActionGateTests(FakeMO2, unittest.TestCase):
    def run_pinned(self, bridge_factory, fault="none"):
        orig = wq.run_action_qa
        with pn(wq, "run_action_qa", lambda *a, **k: orig(*a, place_spot=True, pin_camera=True, **k)):
            return _aq.ActionQAOffline().run_actions(fault, bridge_factory=bridge_factory)
    def test_bodyslide_camera_action_and_native_gates(self):
        ev = self.mo2 / "modops/bodyslide-merge-failed.json"
        bp._write_body_failure_evidence(self.ctx, {"output_mod": "BS", "preset": "P"}, "X", "d")
        at(ev.is_file())
        bp._clear_body_failure_evidence(self.ctx)
        af(ev.exists())
        bp._clear_body_failure_evidence(self.ctx)
        vd = lambda **ov: {**{n: {"status": "PASS"} for n in wq.CAMERA_JUDGED_GROUPS}, **ov}
        blk, warn = ui.camera_gate(vd(draw_sword={"status": "FAIL", "reason": "VISION_WRONG_CHOICE"}, block={"status": "UNVERIFIED", "reason": "VISION_LOW_CONFIDENCE"}))
        self.assertEqual(([], {"draw_sword", "block"}, (["third_person"], []), (["third_person"], []), ["third_person"], ["third_person"]), (blk, {w["group"] for w in warn}, ui.camera_gate(vd(third_person={"status": "FAIL"})), ui.camera_gate(vd(third_person={"status": "UNVERIFIED"})), ui.camera_gate({})[0], ui.camera_gate(None)[0]))
        asked = []
        seen = []
        judge = lambda path, prompt, choices, expected, **kw: asked.append((prompt, expected)) or {"status": "PASS", "backend": "x", "answer": {"choice": expected, "confidence": .95}}
        at((ui.camera_verdict({"path": "a.png"}, judge=judge, gating=True)["status"], len(asked)) == ("PASS",
            1) and "rendered, opaque and present" in asked[0][0] and "head to" not in asked[0][0])
        asked.clear()
        ae(("PASS", 2), (ui.camera_verdict({"path": "a.png"}, judge=judge)["status"], len(asked)))
        ui.camera_group_verdict({"screenshot": {"path": "a.png"}}, judge=lambda p, q, ch, ex, **kw: seen.append(ex) or {"status": "PASS", "answer": {"choice": ex, "confidence": .95}}, gating=True)
        ae(["present"], seen)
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
        ae(("PASS", 0), (res["status"], br.calls.count("yaw_step")))
        for n in SOFT_GROUPS:
            row = grp(res, n)
            ae(("PASS", "CAMERA_FRAME_UNVERIFIED", "SKIPPED", False), (row["status"], row["camera_report"]["frame_camera"]["reason"],
                row["camera_report"]["shot"]["status"], "screenshot" in row))
        self.assertTrue(grp(res, "jump_sprint")["during"]["sprinting"] and grp(res, "draw_sword")["after"]["weapon_drawn"] and grp(res, "light_attacks")["during"]["attack_state"] > 0 and grp(res, "block")["during"]["blocking"] and grp(res, "flames")["during"]["casting_flames"] and "screenshot" in grp(res, "third_person") and "camera_report" not in grp(res, "third_person"))
        vds = {g["name"]: ui.camera_group_verdict(g, judge=lambda p, q, ch, ex, **k: {"status": "PASS", "answer": {"choice": ex, "confidence": .95}}, gating=g["name"] == ui.CAMERA_GATING_GROUP) for g in res["groups"] if g["name"] in wq.CAMERA_JUDGED_GROUPS}
        b_v, w_v = ui.camera_gate(vds)
        ae(([], set(SOFT_GROUPS)), (b_v, {w["group"] for w in w_v}))
        r_drift, *_ = self.run_pinned(lambda c: LateSpotDriftBridge(c, drift=False))
        ae(("UNVERIFIED", "QA_SPOT_UNVERIFIED", "sheathe_first_person"), (r_drift["status"], r_drift["reason"], r_drift["failed_group"]))
        for n in SOFT_GROUPS:
            cr = grp(r_drift, n)["camera_report"]
            ae(("PASS", "QA_SPOT_UNVERIFIED", "SKIPPED", "SKIPPED"), (grp(r_drift, n)["status"], cr["place_at_spot"]["reason"], cr["level"]["status"],
                cr["shot"]["status"]))
        r_tilt, *_ = self.run_pinned(lambda c: TiltBridge(c))
        at(r_tilt["status"] == "PASS" and "camera_report" not in grp(r_tilt, "third_person"))
        for n in ("light_attacks", "power_attack", "block", "flames"):
            cr = grp(r_tilt, n)["camera_report"]
            ae(("CAMERA_NOT_LEVEL_DURING_ACTION", "SKIPPED"), (cr["level_during_action"]["reason"], cr["shot"]["status"]))
        r_tp, *_ = self.run_pinned(lambda c: _t37.ZoomBridge(c, refuse_frame=True))
        ae(("UNVERIFIED", "CAMERA_FRAME_UNVERIFIED", "third_person"), (r_tp["status"], r_tp["reason"], r_tp["failed_group"]))
        for fault, rsn, gname in (("unconfirmed_attack", "ATTACK_STATE_UNVERIFIED", "light_attacks"), ("unconfirmed_block", "BLOCK_STATE_UNVERIFIED", "block"), ("unconfirmed_cast", "CAST_STATE_UNVERIFIED", "flames"), ("unconfirmed_sprint", None, "jump_sprint")):
            r_f, *_ = self.run_pinned(lambda c: LateFrameRefusalBridge(c), fault=fault)
            ae(("UNVERIFIED", gname), (r_f["status"], r_f["failed_group"]))
            if rsn:
                ain(r_f["reason"], (rsn, "NATIVE_STATE_UNVERIFIED"))
        r_los, *_ = self.run_pinned(lambda c: LosTimeoutBridge(c))
        rec_l = grp(r_los, "light_attacks")["camera_clear"]["light_attacks"]
        r_ok, _, br_ok = self.run_pinned(lambda c: _t37.ZoomBridge(c))
        r_sp, *_ = _t22.SpotActionTests().run_with_spot(drift=True)
        ae((("PASS", True, False), ("PASS", 0, False), ("UNVERIFIED", "QA_SPOT_UNVERIFIED")), ((r_los["status"], rec_l["unavailable"], rec_l["clear"]),
            (r_ok["status"], br_ok.calls.count("yaw_step"), hasattr(wq, "CAMERA_CLEAR_MAX_STEPS")), (r_sp["status"], r_sp["reason"])))
