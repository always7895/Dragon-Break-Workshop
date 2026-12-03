"""T22: fixed QA spot, combat quiet before the save, DynDOLOD notification."""
import hashlib, json, struct, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import modops_translate as tr, modops_worldqa as wq, test_action_qa as aq  # noqa: E402

at_spot = lambda **changes: {"pos_x": wq.QA_SPOT["x"], "pos_y": wq.QA_SPOT["y"], "pos_z": wq.QA_SPOT["z"], "yaw": wq.QA_SPOT["yaw"], **changes}

class SpotBridge(aq.Bridge):
    def __init__(self, clock, *, refuse=False, drift=False, **kwargs):
        super().__init__(clock, **kwargs)
        self.refuse, self.drift = refuse, drift
        self.state.update(pos_x=17000.0, pos_y=-46000.0, pos_z=-100.0, yaw=0.0)

    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if command == "spot":
            if self.refuse:
                reply["ok"] = False
            elif not self.drift:
                self.state.update(at_spot())
                reply = dict(self.state)
        return reply

class SpotPredicateAndWiringTests(unittest.TestCase):
    def test_tolerances_pins_pre_save_quiet_and_dyndolod_pex(self):
        self.assertTrue(wq.qa_at_spot(at_spot()) and wq.qa_at_spot(at_spot(pos_x=wq.QA_SPOT["x"] + 100, pos_z=-250))
                        and wq.qa_at_spot(at_spot(yaw=0.0), check_yaw=False) and wq.qa_at_spot(at_spot(yaw=wq.QA_SPOT["yaw"] + 6.283185307)))
        self.assertFalse(any(wq.qa_at_spot(b) for b in (at_spot(pos_x=wq.QA_SPOT["x"] + 200), at_spot(pos_z=200.0), at_spot(yaw=0.0), {}, None,
                                                        *(at_spot(pos_y=x) for x in (None, "1", True, float("nan"), float("inf"))))))
        cpp = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertTrue(all(s in cpp for s in (f"kSpotX = {wq.QA_SPOT['x']:.1f}f", f"kSpotY = {wq.QA_SPOT['y']:.1f}f", f"kSpotZ = {wq.QA_SPOT['z']:.1f}f", "kSpotYaw = 1.5707964f"))
                        and "spot" in wq.NativeQAControl.COMMANDS)
        cat = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))
        blk = cat["modops_qa_coc"] if "modops_qa_coc" in cat else next(v for v in cat.values() if isinstance(v, dict) and "modops_qa_coc" in v)["modops_qa_coc"]
        self.assertEqual((blk["source_sha256"], blk["dll_sha256"]),
                         (hashlib.sha256((ROOT / blk["source"]).read_bytes()).hexdigest(), hashlib.sha256((ROOT / blk["dll"]).read_bytes()).hexdigest()))
        w_src = (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        body, tail_idx = w_src[w_src.index("def read_pre_save_state"):w_src.index("checks = (evidence.get(")], w_src.index("# Full native restore after the save-check")
        self.assertTrue("pre_save_state=read_pre_save_state, pre_save_restored=False" in w_src
                        and '"combat_quiet", guard=_native_poll_guard' in body and body.index("combat_quiet") < body.index("after = read_save_check_state()")
                        and w_src.index('state["phase"] = "walk"') < tail_idx and w_src.index('state["phase"] = "mcm_ui"') < tail_idx)
        enc = lambda t: struct.pack(">H", len(r := t.encode("utf-8"))) + r
        pex = lambda *ss: bytes((0xFA, 0x57, 0xC0, 0xDE)) + b"\x03\x01\x00\x01" + b"\x00" * 8 + b"".join(enc(x) for x in ("a.psc", "u", "c")) + struct.pack(">H", len(ss)) + b"".join(enc(x) for x in ss) + b"tail"
        dic = json.loads((ROOT / "config/cht-dictionary.json").read_text(encoding="utf-8"))["entries"]
        for script in ("SHESON_DynDOLOD_Quest", "SHESON_DynDOLOD_Master"):
            out, chg = tr.fill_pex_notifications(pex("x", "DynDOLOD successfully initialized", "DynDOLOD error"), script, dic)
            self.assertTrue(chg == {"DynDOLOD successfully initialized": "DynDOLOD 已成功初始化"} and b"successfully" not in out and b"DynDOLOD error" in out)

class SpotActionTests(unittest.TestCase):
    def run_with_spot(self, bridge_factory=None, **bridge_kwargs):
        orig, factory = wq.run_action_qa, bridge_factory or (lambda clock: SpotBridge(clock, **bridge_kwargs))
        with mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig(*a, place_spot=True, **k)):
            return aq.ActionQAOffline().run_actions(bridge_factory=factory)

    def test_placement_pitch_default_refusal_drift_and_outage_recovery(self):
        res, _, bridge = self.run_with_spot()
        self.assertTrue((res["status"], bridge.calls.count("spot")) == ("PASS", len(res["groups"])) and all(wq.qa_at_spot(g["qa_spot"]) for g in res["groups"]))
        class PitchBridge(SpotBridge):
            def request(self, cmd, **kw):
                if cmd == "spot":
                    self.state["pitch"] = 0.0
                return super().request(cmd, **kw)
        self.assertEqual(("PASS", 0, ("UNVERIFIED", "QA_SPOT_REFUSED"), ("UNVERIFIED", "QA_SPOT_UNVERIFIED")),
                         (self.run_with_spot(bridge_factory=lambda clock: PitchBridge(clock, pitch=0.2058))[0]["status"],
                          aq.ActionQAOffline().run_actions(bridge_factory=lambda clock: SpotBridge(clock))[2].calls.count("spot"),
                          (lambda r: (r["status"], r["reason"]))(self.run_with_spot(refuse=True)[0]),
                          (lambda r: (r["status"], r["reason"]))(self.run_with_spot(drift=True)[0])))
        off_flags = dict(jump_input_enabled=False, ready_weapon_input_enabled=False, sprint_input_enabled=False)
        on_flags = dict(jump_input_enabled=True, ready_weapon_input_enabled=True, sprint_input_enabled=True)
        class OutageSpotBridge(SpotBridge, aq.PollingBridge):
            outage_until, spot_count = None, 0
            def request(self, cmd, **kw):
                if cmd == "spot":
                    self.spot_count += 1
                reply = super().request(cmd, **kw)
                if cmd == "spot" and self.spot_count == 1:
                    self.outage_until = self.clock.monotonic() + 9.0
                    self.state.update(yaw=5.88, **off_flags)
                    reply = dict(self.state)
                elif cmd == "state" and self.outage_until is not None:
                    self.state.update(**(dict(yaw=5.88, **off_flags) if self.clock.monotonic() < self.outage_until else on_flags))
                    if self.clock.monotonic() >= self.outage_until:
                        self.outage_until = None
                    reply = dict(self.state)
                return reply
        ro, _, bo = self.run_with_spot(bridge_factory=OutageSpotBridge)
        self.assertEqual(("PASS", len(ro["groups"]) + 1, True), (ro["status"], bo.spot_count, wq.qa_at_spot(ro["groups"][0]["qa_spot"])))
        class StuckSpotBridge(SpotBridge, aq.PollingBridge):
            def request(self, cmd, **kw):
                reply = super().request(cmd, **kw)
                if cmd in ("spot", "state") and "spot" in self.calls:
                    self.state.update(yaw=5.88, **off_flags)
                    reply = dict(self.state)
                return reply
        rs, _, bs = self.run_with_spot(bridge_factory=StuckSpotBridge)
        self.assertEqual(("UNVERIFIED", "QA_SPOT_UNVERIFIED", "at_qa_spot", 1), (rs["status"], rs["reason"], rs["groups"][0]["failing_criterion"], bs.calls.count("spot")))
        class LateOutageBridge(SpotBridge, aq.PollingBridge):
            outage_polls, triggered = 0, False
            def request(self, cmd, **kw):
                reply = super().request(cmd, **kw)
                if cmd == "state" and not self.triggered and self.last_input == "F":
                    self.triggered, self.outage_polls = True, 2
                    self.state.update(yaw=0.756, **off_flags)
                    reply = dict(self.state)
                elif cmd == "state" and self.outage_polls > 0:
                    self.outage_polls -= 1
                    if self.outage_polls == 0:
                        self.state.update(**on_flags)
                    reply = dict(self.state)
                return reply
        rl, _, bl = self.run_with_spot(bridge_factory=LateOutageBridge)
        self.assertTrue(rl["status"] == "PASS" and bl.calls.count("spot") >= len(rl["groups"]) + 1 and wq.qa_at_spot(rl["groups"][0]["qa_spot"]))
        import test_save_load_check as helpers
        clock, crashed = helpers.FakeClock(), [False]
        class CrashingOutageBridge(StuckSpotBridge):
            waits = 0
            def await_state(self, reply, predicate, **kw):
                self.waits += 1
                try:
                    return super().await_state(reply, predicate, **kw)
                finally:
                    if self.waits == 1:
                        crashed[0] = True
        cb = CrashingOutageBridge(clock)
        rc = wq.run_action_qa(aq.Sender(cb, clock), cb, capture=helpers.sample_frame, health_check=lambda: crashed[0], process_alive=lambda: not crashed[0],
                              window_state=lambda: {"window_found": True, "hung": False}, logs=lambda: {"status": "PASS"}, clock=clock.monotonic, sleep=clock.sleep, place_spot=True)
        self.assertEqual(("FAIL", "GAME_HEALTH_FAILED", 1), (rc["status"], rc["reason"], cb.waits))

if __name__ == "__main__":
    unittest.main()
