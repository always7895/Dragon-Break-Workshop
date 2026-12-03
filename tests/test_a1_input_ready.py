"""A1: one readiness wait before every action input, fresh-request retries, unverified stays a failure."""
import unittest
import fixture  # noqa: F401
import modops_worldqa as wq, test_action_qa as aq

class StuckThenClearBridge(aq.PollingBridge):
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
            self.bridge.state["attack_state"] = 1
        if name == "left" and self.lefts == self.combat_after:
            self.bridge.state["in_combat"] = True

class InputReady(unittest.TestCase):
    sender_cls = ReadySender

    def run_actions(self, latch_attack_at=None, combat_after=None, state0=None, **bridge_args):
        clock = aq.helpers.FakeClock()
        bridge = StuckThenClearBridge(clock, **bridge_args)
        bridge.state.update(state0 or {})
        sender = self.sender_cls(bridge, clock)
        sender.latch_attack_at, sender.combat_after, n = latch_attack_at, combat_after, [0]
        def capture(label):
            n[0] += 1
            frame = aq.helpers.sample_frame(label)
            frame["image"]["grid"] = [v + n[0] for v in frame["image"]["grid"]]
            return frame
        res = wq.run_action_qa(sender, bridge, capture=capture, health_check=lambda: False, process_alive=lambda: True,
                               window_state=lambda: {"window_found": True, "hung": False}, logs=lambda: {"status": "PASS"}, clock=clock.monotonic, sleep=clock.sleep)
        return res, bridge, sender

    def test_predicates_and_graph_events(self):
        base = dict(attack_state=0, staggered=False, menu_blocked=False)
        self.assertTrue(wq.qa_input_ready(base))
        for change in (dict(attack_state=1), dict(attack_state=None), dict(staggered=True), dict(staggered=None), dict(menu_blocked=True), dict(inventory_menu_open=True)):
            self.assertFalse(wq.qa_input_ready({**base, **change}), change)

        lat = dict(attack_state=1, staggered=False, menu_blocked=False)
        self.assertEqual((False, True, False, False), (wq.qa_input_ready(lat), wq.qa_input_ready(lat, allow_latched=True), wq.qa_input_ready({**lat, "menu_blocked": True}, allow_latched=True), wq.qa_input_ready({**lat, "staggered": True}, allow_latched=True)))

        ev_base = {**lat, "attack_events": 3, "power_attack_events": 1}
        self.assertEqual((False, True, False), (wq.qa_input_ready({**ev_base, "attack_event_age_ms": 300}), wq.qa_input_ready({**ev_base, "attack_event_age_ms": 900}), wq.qa_input_ready({**ev_base, "attack_events": 0, "attack_event_age_ms": -1})))
        idle = dict(attack_state=1, attack_events=3, power_attack_events=1)
        self.assertEqual((True, False, True, False, True),
                         (wq.qa_attack_evidence(False, idle, {**idle, "attack_events": 4}), wq.qa_attack_evidence(True, idle, {**idle, "attack_events": 4}),
                          wq.qa_attack_evidence(True, idle, {**idle, "attack_events": 5, "power_attack_events": 2}), wq.qa_attack_evidence(False, idle, dict(idle)), wq.qa_attack_evidence(True, {**idle, "attack_state": 0}, dict(idle))))

    def test_readiness_retries_latches_combat_and_fresh_events(self):
        res, bridge, _ = self.run_actions(clear_at=1.5, attack_state=1, menu_blocked=False)
        self.assertTrue(res["status"] == "PASS" and bridge.at_input and all(wq.qa_input_ready(s) for s in bridge.at_input))
        self.assertEqual("PASS", self.run_actions(clear_at=1.0, in_combat=True)[0]["status"])

        for stuck in (dict(in_combat=True), dict(staggered=True)):
            r, _, s = self.run_actions(clear_at=1e9, **stuck)
            self.assertEqual(("UNVERIFIED", "NATIVE_ACTION_STATE_UNVERIFIED", 0, False), (r["status"], r["reason"], s.sent, "PASS" in [g["status"] for g in r["groups"]]))

        r_lat, _, _ = self.run_actions(clear_at=1e9, attack_state=1)
        self.assertEqual(("UNVERIFIED", "ATTACK_STATE_STUCK", "light_attacks", False),
                         (r_lat["status"], r_lat["reason"], r_lat["failed_group"], any(e.get("button") == "left" for g in r_lat["groups"] for e in g.get("input", []))))

        r_comb, b_comb, _ = self.run_actions(combat_after=3, clear_at=0)
        self.assertEqual(("PASS", True), (r_comb["status"], b_comb.state["in_combat"]))

        r_sw, _, _ = self.run_actions(latch_attack_at=2, clear_at=0)
        light = next(g for g in r_sw["groups"] if g["name"] == "light_attacks")
        self.assertEqual(("UNVERIFIED", "ATTACK_STATE_STUCK", "power_attack", "PASS", True), (r_sw["status"], r_sw["reason"], r_sw["failed_group"], light["status"], light["attack_state_latched"]))

        class EventSender(ReadySender):
            def button(self, name, ms, *, during=None):
                super().button(name, ms, during=during)
                if name == "left":
                    self.bridge.state["attack_events"] += 1
                    self.bridge.state["power_attack_events"] += ms >= 1000
        st0 = dict(attack_state=1, attack_events=1, power_attack_events=0, attack_event_age_ms=5000)
        self.sender_cls = EventSender
        self.assertEqual("PASS", self.run_actions(clear_at=0, state0=st0)[0]["status"])
        self.sender_cls = ReadySender
        r_fail = self.run_actions(clear_at=0, state0=st0)[0]
        self.assertEqual(("UNVERIFIED", "light_attacks"), (r_fail["status"], r_fail["failed_group"]))

if __name__ == "__main__":
    unittest.main()
