"""A1: one readiness wait before every action input, fresh-request retries, unverified stays a failure."""
import unittest

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_worldqa as wq
import test_action_qa as aq


class StuckThenClearBridge(aq.PollingBridge):
    """Native replies are not ready (latched attack, combat) until `clear_at` seconds of fake time."""
    def __init__(self, clock, *, clear_at, **not_ready):
        super().__init__(clock)
        self.clear_at, self.not_ready, self.last = clear_at, not_ready, None

    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if self.clock.monotonic() < self.clear_at:
            reply.update(self.not_ready)
        self.last = reply
        return reply


class ReadySender(aq.Sender):
    lefts, latch_attack_at, combat_after = 0, None, None

    def action(self, event, ms, during=None):
        self.bridge.at_input = getattr(self.bridge, "at_input", []) + [dict(self.bridge.last)]
        super().action(event, ms, during)

    def button(self, name, ms, *, during=None):
        super().button(name, ms, during=during)
        self.lefts += name == "left"
        if name == "left" and self.lefts == self.latch_attack_at:
            self.bridge.state["attack_state"] = 1  # kDraw never advances (run 11)
        if name == "left" and self.lefts == self.combat_after:
            self.bridge.state["in_combat"] = True  # the power attack woke a bystander (run 11)


class InputReady(unittest.TestCase):
    def test_predicate(self):
        base = dict(attack_state=0, staggered=False, menu_blocked=False)
        self.assertTrue(wq.qa_input_ready(base))
        for change in (dict(attack_state=1), dict(attack_state=None), dict(staggered=True),
                       dict(staggered=None), dict(menu_blocked=True), dict(inventory_menu_open=True)):
            self.assertFalse(wq.qa_input_ready(dict(base, **change)), change)

    sender_cls = ReadySender

    def run_actions(self, latch_attack_at=None, combat_after=None, state0=None, **bridge_args):
        clock = aq.helpers.FakeClock()
        bridge = StuckThenClearBridge(clock, **bridge_args)
        bridge.state.update(state0 or {})
        sender = self.sender_cls(bridge, clock)
        sender.latch_attack_at, sender.combat_after = latch_attack_at, combat_after
        n = [0]

        def capture(label):
            n[0] += 1  # each frame must differ from the previous one (frame-delta gate)
            frame = aq.helpers.sample_frame(label)
            frame["image"]["grid"] = [v + n[0] for v in frame["image"]["grid"]]
            return frame
        result = wq.run_action_qa(sender, bridge, capture=capture,
                                  health_check=lambda: False, process_alive=lambda: True,
                                  window_state=lambda: {"window_found": True, "hung": False},
                                  logs=lambda: {"status": "PASS"}, clock=clock.monotonic, sleep=clock.sleep)
        return result, bridge, sender

    def test_not_ready_waits_then_inputs_only_on_a_ready_reply(self):
        result, bridge, sender = self.run_actions(clear_at=1.5, attack_state=1, menu_blocked=False)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertTrue(bridge.at_input)
        for seen in bridge.at_input:
            self.assertTrue(wq.qa_input_ready(seen), seen)

    def test_unready_bare_read_is_retried_with_fresh_requests(self):
        # in_combat clears after 1 s: the first bare read is not ready, a retried fresh read is.
        result, bridge, sender = self.run_actions(clear_at=1.0, in_combat=True)
        self.assertEqual("PASS", result["status"], result.get("reason"))

    def test_still_unready_after_the_retries_stays_a_failure(self):
        for stuck in (dict(in_combat=True), dict(staggered=True)):
            result, bridge, sender = self.run_actions(clear_at=1e9, **stuck)
            self.assertEqual("UNVERIFIED", result["status"], stuck)
            self.assertEqual("NATIVE_ACTION_STATE_UNVERIFIED", result["reason"], stuck)
            self.assertEqual(0, sender.sent, stuck)
            self.assertNotIn("PASS", [g["status"] for g in result["groups"]], stuck)

    def test_latched_attack_state_from_the_start_fails_only_the_attack_rows(self):
        result, bridge, sender = self.run_actions(clear_at=1e9, attack_state=1)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("ATTACK_STATE_STUCK", result["reason"])
        self.assertEqual("light_attacks", result["failed_group"])
        self.assertFalse(any(e.get("button") == "left" for g in result["groups"] for e in g.get("input", [])))

    def test_combat_opened_mid_run_is_not_a_readiness_failure(self):
        result, bridge, sender = self.run_actions(combat_after=3, clear_at=0)  # after power_attack
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertTrue(bridge.state["in_combat"])

    def test_latch_after_a_fresh_swing_does_not_block_other_inputs(self):
        # light_attacks proves 0 -> >0 itself, then the kDraw latches: power_attack must refuse (no fresh
        # transition possible) and nothing is pressed for it; every row before it still passed.
        result, bridge, sender = self.run_actions(latch_attack_at=2, clear_at=0)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("ATTACK_STATE_STUCK", result["reason"])
        self.assertEqual("power_attack", result["failed_group"])
        light = next(g for g in result["groups"] if g["name"] == "light_attacks")
        self.assertEqual("PASS", light["status"])
        self.assertTrue(light["attack_state_latched"])

    def test_latched_input_ready_needs_a_steady_value(self):
        base = dict(attack_state=1, staggered=False, menu_blocked=False)
        self.assertFalse(wq.qa_input_ready(base))
        self.assertTrue(wq.qa_input_ready(base, allow_latched=True))
        self.assertFalse(wq.qa_input_ready(dict(base, menu_blocked=True), allow_latched=True))
        self.assertFalse(wq.qa_input_ready(dict(base, staggered=True), allow_latched=True))

    def test_graph_events_judge_readiness_and_evidence(self):
        base = dict(attack_state=1, staggered=False, menu_blocked=False, attack_events=3, power_attack_events=1)
        self.assertFalse(wq.qa_input_ready(dict(base, attack_event_age_ms=300)))
        self.assertTrue(wq.qa_input_ready(dict(base, attack_event_age_ms=900)))  # stuck kDraw, swing over
        self.assertFalse(wq.qa_input_ready(dict(base, attack_events=0, attack_event_age_ms=-1)))  # no events: A1c rule
        idle = dict(attack_state=1, attack_events=3, power_attack_events=1)
        self.assertTrue(wq.qa_attack_evidence(False, idle, dict(idle, attack_events=4)))
        self.assertFalse(wq.qa_attack_evidence(True, idle, dict(idle, attack_events=4)))  # needs a power event
        self.assertTrue(wq.qa_attack_evidence(True, idle, dict(idle, attack_events=5, power_attack_events=2)))
        self.assertFalse(wq.qa_attack_evidence(False, idle, dict(idle)))  # stuck kDraw, no event
        self.assertTrue(wq.qa_attack_evidence(True, dict(idle, attack_state=0), dict(idle)))  # A1c 0 -> >0

    def test_fresh_graph_events_prove_swings_from_a_stuck_kdraw(self):
        class EventSender(ReadySender):
            def button(self, name, ms, *, during=None):
                super().button(name, ms, during=during)
                if name == "left":
                    st = self.bridge.state
                    st["attack_events"] += 1
                    st["power_attack_events"] += ms >= 1000
        self.sender_cls = EventSender
        result, bridge, sender = self.run_actions(clear_at=0, state0=dict(
            attack_state=1, attack_events=1, power_attack_events=0, attack_event_age_ms=5000))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        # the same stuck kDraw without any graph event stays unverified
        self.sender_cls = ReadySender
        result, bridge, sender = self.run_actions(clear_at=0, state0=dict(
            attack_state=1, attack_events=1, power_attack_events=0, attack_event_age_ms=5000))
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("light_attacks", result["failed_group"])

if __name__ == "__main__":
    unittest.main()
