"""T22: fixed QA spot, combat quiet before the save, DynDOLOD notification."""
import json
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402
import modops_worldqa as wq  # noqa: E402
import modops_translate as tr  # noqa: E402
import test_action_qa as aq  # noqa: E402


def at_spot(**changes):
    state = {"pos_x": wq.QA_SPOT["x"], "pos_y": wq.QA_SPOT["y"],
             "pos_z": wq.QA_SPOT["z"], "yaw": wq.QA_SPOT["yaw"]}
    state.update(changes)
    return state


class SpotPredicateTests(unittest.TestCase):
    def test_tolerances(self):
        self.assertTrue(wq.qa_at_spot(at_spot()))
        self.assertTrue(wq.qa_at_spot(at_spot(pos_x=wq.QA_SPOT["x"] + 100, pos_z=-250)))
        self.assertFalse(wq.qa_at_spot(at_spot(pos_x=wq.QA_SPOT["x"] + 200)))
        self.assertFalse(wq.qa_at_spot(at_spot(pos_z=200.0)))
        self.assertFalse(wq.qa_at_spot(at_spot(yaw=0.0)))
        self.assertTrue(wq.qa_at_spot(at_spot(yaw=0.0), check_yaw=False))
        self.assertTrue(wq.qa_at_spot(at_spot(yaw=wq.QA_SPOT["yaw"] + 6.283185307)))

    def test_missing_or_bad_values_fail_closed(self):
        self.assertFalse(wq.qa_at_spot({}))
        self.assertFalse(wq.qa_at_spot(None))
        for bad in (None, "1", True, float("nan"), float("inf")):
            with self.subTest(bad=bad):
                self.assertFalse(wq.qa_at_spot(at_spot(pos_y=bad)))

    def test_spot_matches_native_constants(self):
        source = (ROOT / "tools/qa_coc/ModOpsQACoc.cpp").read_text(encoding="utf-8")
        self.assertIn("kSpotX = %.1ff" % wq.QA_SPOT["x"], source)
        self.assertIn("kSpotY = %.1ff" % wq.QA_SPOT["y"], source)
        self.assertIn("kSpotZ = %.1ff" % wq.QA_SPOT["z"], source)
        self.assertIn("kSpotYaw = 1.5707964f", source)
        self.assertIn("spot", wq.NativeQAControl.COMMANDS)

    def test_catalog_pins_match_files(self):
        import hashlib
        block = json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))
        block = block["modops_qa_coc"] if "modops_qa_coc" in block else next(
            v for v in block.values() if isinstance(v, dict) and "modops_qa_coc" in v)["modops_qa_coc"]
        self.assertEqual(block["source_sha256"], hashlib.sha256(
            (ROOT / block["source"]).read_bytes()).hexdigest())
        self.assertEqual(block["dll_sha256"], hashlib.sha256(
            (ROOT / block["dll"]).read_bytes()).hexdigest())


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


class SpotActionTests(unittest.TestCase):
    def run_with_spot(self, bridge_factory=None, **bridge_kwargs):
        case = aq.ActionQAOffline()
        original = wq.run_action_qa

        def with_spot(*args, **kwargs):
            return original(*args, place_spot=True, **kwargs)
        factory = bridge_factory or (lambda clock: SpotBridge(clock, **bridge_kwargs))
        with mock.patch.object(wq, "run_action_qa", with_spot):
            return case.run_actions(bridge_factory=factory)

    def test_every_group_is_placed_and_verified(self):
        result, _sender, bridge = self.run_with_spot()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(len(result["groups"]), bridge.calls.count("spot"))
        for group in result["groups"]:
            self.assertTrue(wq.qa_at_spot(group["qa_spot"]), group["name"])

    def test_camera_level_target_is_the_pitch_at_the_spot(self):
        class PitchBridge(SpotBridge):
            def request(self, command, **kwargs):
                if command == "spot":
                    self.state["pitch"] = 0.0  # native SetAngle(0, 0, yaw)
                return super().request(command, **kwargs)
        case = aq.ActionQAOffline()
        original = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa",
                               lambda *a, **k: original(*a, place_spot=True, **k)):
            result, _sender, _bridge = case.run_actions(
                bridge_factory=lambda clock: PitchBridge(clock, pitch=0.2058))
        self.assertEqual("PASS", result["status"], result.get("reason"))

    def test_spot_is_off_by_default(self):
        result, _sender, bridge = aq.ActionQAOffline().run_actions(
            bridge_factory=lambda clock: SpotBridge(clock))
        self.assertEqual(0, bridge.calls.count("spot"))

    def test_refused_spot_is_unverified(self):
        result, _sender, _bridge = self.run_with_spot(refuse=True)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("QA_SPOT_REFUSED", result["reason"])

    def test_position_not_read_back_is_unverified(self):
        result, _sender, _bridge = self.run_with_spot(drift=True)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("QA_SPOT_UNVERIFIED", result["reason"])

    def test_spot_recovers_after_transient_control_outage(self):
        class OutageSpotBridge(SpotBridge, aq.PollingBridge):
            def __init__(self, clock):
                super().__init__(clock)
                self.outage_until = None
                self.spot_count = 0

            def request(self, command, **kwargs):
                if command == "spot":
                    self.spot_count += 1
                reply = super().request(command, **kwargs)
                if command == "spot" and self.spot_count == 1:
                    self.outage_until = self.clock.monotonic() + 9.0
                    self.state.update(yaw=5.88, jump_input_enabled=False,
                                      ready_weapon_input_enabled=False, sprint_input_enabled=False)
                    reply = dict(self.state)
                elif command == "state" and self.outage_until is not None:
                    if self.clock.monotonic() < self.outage_until:
                        self.state.update(yaw=5.88, jump_input_enabled=False,
                                          ready_weapon_input_enabled=False, sprint_input_enabled=False)
                    else:
                        self.outage_until = None
                        self.state.update(jump_input_enabled=True,
                                          ready_weapon_input_enabled=True, sprint_input_enabled=True)
                    reply = dict(self.state)
                return reply

        result, _sender, bridge = self.run_with_spot(bridge_factory=OutageSpotBridge)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertEqual(len(result["groups"]) + 1, bridge.spot_count)
        self.assertTrue(wq.qa_at_spot(result["groups"][0]["qa_spot"]))

    def test_spot_fails_closed_when_control_outage_never_clears(self):
        class StuckSpotBridge(SpotBridge, aq.PollingBridge):
            def request(self, command, **kwargs):
                reply = super().request(command, **kwargs)
                if command in ("spot", "state") and "spot" in self.calls:
                    self.state.update(yaw=5.88, jump_input_enabled=False,
                                      ready_weapon_input_enabled=False, sprint_input_enabled=False)
                    reply = dict(self.state)
                return reply

        result, _sender, bridge = self.run_with_spot(bridge_factory=StuckSpotBridge)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("QA_SPOT_UNVERIFIED", result["reason"])
        self.assertEqual("at_qa_spot", result["groups"][0]["failing_criterion"])
        self.assertEqual(1, bridge.calls.count("spot"))

    def test_third_person_replaces_at_spot_if_outage_rotates_yaw_during_camera_toggle(self):
        class LateOutageBridge(SpotBridge, aq.PollingBridge):
            def __init__(self, clock):
                super().__init__(clock)
                self.outage_polls = 0
                self.triggered = False

            def request(self, command, **kwargs):
                reply = super().request(command, **kwargs)
                if command == "state" and not self.triggered and self.last_input == "F":
                    self.triggered = True
                    self.outage_polls = 2
                    self.state.update(yaw=0.756, jump_input_enabled=False,
                                      ready_weapon_input_enabled=False, sprint_input_enabled=False)
                    reply = dict(self.state)
                elif command == "state" and self.outage_polls > 0:
                    self.outage_polls -= 1
                    if self.outage_polls == 0:
                        self.state.update(jump_input_enabled=True,
                                          ready_weapon_input_enabled=True, sprint_input_enabled=True)
                    reply = dict(self.state)
                return reply

        result, _sender, bridge = self.run_with_spot(bridge_factory=LateOutageBridge)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertGreaterEqual(bridge.calls.count("spot"), len(result["groups"]) + 1)
        self.assertTrue(wq.qa_at_spot(result["groups"][0]["qa_spot"]))

    def test_spot_outage_wait_propagates_health_failure(self):
        import test_save_load_check as helpers

        clock = helpers.FakeClock()
        crashed = [False]

        class CrashingOutageBridge(SpotBridge, aq.PollingBridge):
            def __init__(self, clk):
                super().__init__(clk)
                self.waits = 0

            def request(self, command, **kwargs):
                reply = super().request(command, **kwargs)
                if command in ("spot", "state") and "spot" in self.calls:
                    self.state.update(yaw=5.88, jump_input_enabled=False,
                                      ready_weapon_input_enabled=False, sprint_input_enabled=False)
                    reply = dict(self.state)
                return reply

            def await_state(self, reply, predicate, **kwargs):
                self.waits += 1
                try:
                    return super().await_state(reply, predicate, **kwargs)
                finally:
                    if self.waits == 1:
                        crashed[0] = True

        bridge = CrashingOutageBridge(clock)
        sender = aq.Sender(bridge, clock)
        result = wq.run_action_qa(
            sender, bridge,
            capture=lambda label: helpers.sample_frame(label),
            health_check=lambda: crashed[0],
            process_alive=lambda: not crashed[0],
            window_state=lambda: {"window_found": True, "hung": False},
            logs=lambda: {"status": "PASS"},
            clock=clock.monotonic, sleep=clock.sleep, place_spot=True)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual("GAME_HEALTH_FAILED", result["reason"])
        self.assertEqual(1, bridge.waits)


class PreSaveQuietWiringTests(unittest.TestCase):
    def test_pre_save_uses_protected_combat_quiet_then_rereads(self):
        source = (ROOT / "tools/modops_worldqa.py").read_text(encoding="utf-8")
        self.assertIn("pre_save_state=read_pre_save_state, pre_save_restored=False", source)
        body = source[source.index("def read_pre_save_state"):source.index("checks = (evidence.get(")]
        self.assertIn('"combat_quiet", guard=_native_poll_guard', body)
        self.assertLess(body.index("combat_quiet"), body.index("after = read_save_check_state()"))
        # the full restore comes after the save-check and MCM pages, not before the walk
        self.assertLess(source.index('state["phase"] = "walk"'),
                        source.index("# Full native restore after the save-check"))
        self.assertLess(source.index('state["phase"] = "mcm_ui"'),
                        source.index("# Full native restore after the save-check"))


class DynDolodNotificationTests(unittest.TestCase):
    @staticmethod
    def pex_with(*strings):
        def entry(text):
            raw = text.encode("utf-8")
            return struct.pack(">H", len(raw)) + raw
        head = bytes((0xFA, 0x57, 0xC0, 0xDE)) + b"\x03\x01\x00\x01" + b"\x00" * 8
        head += b"".join(entry(x) for x in ("a.psc", "u", "c"))
        return head + struct.pack(">H", len(strings)) + b"".join(entry(x) for x in strings) + b"tail"

    def test_both_dyndolod_scripts_are_filled(self):
        dictionary = json.loads((ROOT / "config/cht-dictionary.json").read_text(encoding="utf-8"))["entries"]
        for script in ("SHESON_DynDOLOD_Quest", "SHESON_DynDOLOD_Master"):
            with self.subTest(script=script):
                data = self.pex_with("x", "DynDOLOD successfully initialized", "DynDOLOD error")
                out, changed = tr.fill_pex_notifications(data, script, dictionary)
                self.assertEqual({"DynDOLOD successfully initialized": "DynDOLOD 已成功初始化"}, changed)
                self.assertNotIn(b"successfully", out)
                self.assertIn("DynDOLOD error".encode(), out)  # unlisted literal untouched


if __name__ == "__main__":
    unittest.main()
