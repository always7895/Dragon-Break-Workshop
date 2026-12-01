"""Offline state/transport/action regressions; never launch or inject into Skyrim."""
import copy
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT
import modops_worldqa as wq
import test_save_load_check as helpers


def ready(**changes):
    return dict(ok=True, ready=True, protected=True, tutorials_disabled=True,
                bindings_standard=True, jump_input_enabled=True, sprint_input_enabled=True,
                ready_weapon_input_enabled=True, in_combat=False, menu_blocked=False,
                sword_right=True, left_empty=True, flames_left=False,
                first_person=True, third_person=False, weapon_drawn=False,
                sprinting=False, sprint_scan=0x38, blocking=False, casting_flames=False,
                attack_state=0, staggered=False, pitch=0., aim_known=True, aim_actor=False,
                equipment_restored=False, zoom_valid=True, zoom_target=1.0, zoom_current=1.0,
                zoom_framed_by_qa=False, **changes)


class Bridge:
    def __init__(self, clock, *, pitch_per_pixel=.001, pitch_floor=-1.5, **initial_state):
        self.state, self.calls, self.clock = ready(), [], clock
        self.state.update(initial_state)
        self.pitch_per_pixel, self.pitch_floor = pitch_per_pixel, pitch_floor
        self.trace = []  # native pitch samples interleaved with delivered inputs
        self.latencies_s = []

    def request(self, command, *, guard=None, timeout=3):
        if guard:
            guard()
        self.calls.append(command)
        if command == "flames":
            self.state.update(flames_left=True, left_empty=False)
        if command == "equipment_restore":
            self.state.update(equipment_restored=True)
        if command == "camera_frame":
            self.state.update(zoom_target=1.0, zoom_current=1.0, zoom_framed_by_qa=True)
        if command == "camera_unframe":
            self.state.update(zoom_framed_by_qa=False)
        self.trace.append((command, self.state["pitch"]))
        return dict(self.state)

    def await_state(self, reply, predicate, **kwargs):
        if not predicate(reply):
            raise wq.NativeQAError("NATIVE_STATE_UNVERIFIED")
        return reply


class BlockWakesBystanderBridge(Bridge):
    """Combat opens after the block row; like the native command, flames is refused in combat."""
    woke = False
    def request(self, command, **kwargs):
        if command == "combat_quiet":
            self.woke = False
            self.state["in_combat"] = False
        elif self.state["blocking"]:
            self.woke = True
        elif self.woke:
            self.state["in_combat"] = True
        if command == "flames" and self.state["in_combat"]:
            self.calls.append(command)
            return dict(self.state, ok=False)
        return super().request(command, **kwargs)


class ActorInLineBridge(Bridge):
    """An actor stands in the crosshair until the camera looks away (pitch <= -1.1)."""
    def request(self, command, **kwargs):
        self.state["aim_actor"] = self.state["pitch"] > -1.1
        return super().request(command, **kwargs)


class PollingBridge(Bridge):
    def await_state(self, reply, predicate, **kwargs):
        from types import SimpleNamespace
        adapter = SimpleNamespace(clock=self.clock.monotonic, sleep=self.clock.sleep, request=self.request)
        return wq.NativeQAControl.await_state(adapter, reply, predicate, **kwargs)


class PollingBlockWakesBridge(BlockWakesBystanderBridge, PollingBridge):
    """Real await_state: the refused flames read settles on a later in-combat state (L1 run 26)."""


class LocomotionBridge(PollingBridge):
    """Replay time-varying native replies, switching phases only on actual inputs."""
    def __init__(self, clock, **scenarios):
        super().__init__(clock)
        self.scenarios, self.phase_starts = scenarios, {}

    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if command == "state" and reply["third_person"]:
            last = self.last_input
            phase = ("jump" if last == "F" else "sprint" if last == "Space" else
                     "held" if isinstance(last, list) else None)
            if phase in self.scenarios:
                now = self.clock.monotonic()
                self.scenarios[phase](now - self.phase_starts.setdefault(phase, now), reply)
                self.trace.append((phase, reply))
        return reply


class WeaponBridge(PollingBridge):
    """Replay native samples on fake time after sprint/cast release, not by poll count."""
    def __init__(self, clock, **scenarios):
        super().__init__(clock)
        self.scenarios = scenarios
        self.phase, self.phase_starts = None, {}

    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if reply["sprinting"]:
            self.phase = "draw"
        elif reply["casting_flames"]:
            self.phase = "sheathe"
        elif command == "state" and self.phase in self.scenarios:
            now = self.clock.monotonic()
            start = self.phase_starts.setdefault(self.phase, now)
            # A scenario returning no mask represents a missing native field.
            del reply["ready_weapon_input_enabled"]
            reply.update(self.scenarios[self.phase](now - start, reply))
            self.trace.append((self.phase, reply))
        return reply


class Sender:
    def __init__(self, bridge, clock, fault="none"):
        self.bridge, self.clock, self.fault = bridge, clock, fault
        self.sent, self.events = 0, []
        self.bridge.last_input = None

    def guard(self):
        if self.fault == "focus" and self.sent:
            raise wq.ForegroundLost("focus")
        if self.fault == "focus_after_mouse" and self.events and isinstance(self.events[-1], tuple):
            raise wq.ForegroundLost("focus")

    def action(self, event, ms, during=None):
        self.guard()
        self.events.append(event)
        self.bridge.last_input = event
        self.bridge.trace.append(("input", event))
        self.sent += 1
        self.clock.sleep(ms/1000)
        if during:
            during()

    def key(self, name, ms=80, *, during=None):
        state = self.bridge.state
        if name == "F":
            state["first_person"] = not state["first_person"]
            state["third_person"] = not state["first_person"]
        if name == "R" and self.fault != ("ignored_sheathe" if state["weapon_drawn"] else "ignored_draw"):
            state["weapon_drawn"] = not state["weapon_drawn"]
        self.action(name, ms, during)

    def sprint(self, sprint_scan, ms, *, during=None, until=None):
        # Use the production key sequence and clock; only OS input is replaced.
        chord = ["W", "LAlt" if sprint_scan == 0x38 else sprint_scan]
        def send(scan, up):
            if scan == sprint_scan:
                self.bridge.state["sprinting"] = not up and self.fault != "unconfirmed_sprint"
                if not up:
                    self.events.append(chord)
                    self.bridge.last_input = chord
                    self.bridge.trace.append(("input", chord))
        sender = wq.InputSender(4242, foreground_pid=lambda: self.guard() or 4242,
                                send_scan=send, sleep=self.clock.sleep,
                                clock=self.clock.monotonic, epoch=self.clock.epoch)
        try:
            sender.sprint(sprint_scan, ms, during=during, until=until)
        finally:
            self.key_events = sender.key_events
            self.sent += sender.sent

    def button(self, name, ms, *, during=None):
        state = self.bridge.state
        state["attack_state"] = 1 if name == "left" and self.fault != "unconfirmed_attack" else 0
        state["blocking"] = name == "right" and state["left_empty"] and self.fault != "unconfirmed_block"
        state["casting_flames"] = name == "right" and state["flames_left"] and self.fault != "unconfirmed_cast"
        try:
            self.action(name, ms, during)
        finally:
            state.update(attack_state=0, blocking=False, casting_flames=False)

    def mouse(self, dx, dy, steps=10):
        self.action((dx, dy), 100)
        pitch = self.bridge.state["pitch"] + dy * self.bridge.pitch_per_pixel
        self.bridge.state["pitch"] = max(self.bridge.pitch_floor, min(1.5, pitch))


class ActionQAOffline(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process handle semantics")
    def test_fast_pid_probe_and_fallback_preserve_identity_and_exit_checks(self):
        class Fn:
            def __init__(self, func): self.func = func
            def __call__(self, *args): return self.func(*args)
        def kernel_for(name, statuses, *, open_ok=True, query_ok=True):
            class Kernel: pass
            kernel = Kernel()
            kernel.OpenProcess = Fn(lambda *_: 42 if open_ok else 0)
            values = iter(statuses)
            kernel.WaitForSingleObject = Fn(lambda *_: next(values))
            def query(_handle, _flags, output, _size):
                if query_ok: output.value = "C:\\Games\\" + name
                return query_ok
            kernel.QueryFullProcessImageNameW = Fn(query)
            kernel.CloseHandle = Fn(lambda *_: True)
            return kernel
        for name, statuses, open_ok, query_ok, fallback, expected in (
                ("SkyrimSE.exe", [0x102, 0x102], True, True, set(), True),
                ("other.exe", [0x102, 0x102], True, True, {42}, False),
                ("SkyrimSE.exe", [0], True, True, {42}, False),
                ("SkyrimSE.exe", [0x102, 0], True, True, {42}, False),
                ("", [], False, True, {42}, True),
                ("", [0x102], True, False, set(), False)):
            with self.subTest(name=name, statuses=statuses, open_ok=open_ok, query_ok=query_ok):
                kernel = kernel_for(name, statuses, open_ok=open_ok, query_ok=query_ok)
                with mock.patch.object(wq.ctypes, "WinDLL", return_value=kernel):
                    self.assertEqual(expected, wq._skyrim_pid_alive(42, lambda: fallback))

    def run_actions(self, fault="none", *, bridge_factory=None, slow_health=False, logs=None):
        clock = helpers.FakeClock()
        bridge = bridge_factory(clock) if bridge_factory else Bridge(clock)
        sender = Sender(bridge, clock, fault)
        if fault == "combat":
            bridge.state["in_combat"] = True
        if fault == "actor_target":
            bridge.state["aim_actor"] = True
        if fault == "nonstandard_keys":
            bridge.state["bindings_standard"] = False
        n = [0]
        def capture(label):
            n[0] += 1
            frame = helpers.sample_frame(label)
            if fault == "unreadable" and n[0] > 1:
                return {"error": "missing"}
            if fault != "static":
                frame["image"]["grid"] = [v+n[0] for v in frame["image"]["grid"]]
            if fault == "deadline" and n[0] > 1:
                clock.sleep(wq.ACTION_QA_BUDGET_S + 1)
            return frame
        def health():
            if slow_health:
                clock.sleep(2)
            return fault == "crash" and sender.sent > 0
        result = wq.run_action_qa(sender, bridge, capture=capture,
            health_check=health,
            process_alive=lambda: True,
            window_state=lambda: {"window_found": fault != "unknown_window",
                                  "hung": fault == "hung"},
            logs=logs or (lambda: {"status": "FAIL" if fault == "log_error" else
                                   "UNVERIFIED" if fault == "missing_log" else "PASS"}),
            clock=clock.monotonic, sleep=clock.sleep)
        return result, sender, bridge

    def run_locomotion(self, fault="none", *, logs=None, **scenarios):
        return self.run_actions(fault, logs=logs,
                                bridge_factory=lambda clock: LocomotionBridge(clock, **scenarios))

    def test_jump_and_sprint_use_fresh_independent_permissions_before_keydown(self):
        def jump(age, reply):
            reply.update(jump_input_enabled=age >= 1, sprint_input_enabled=True,
                         ready_weapon_input_enabled=False)
        def sprint(age, reply):
            reply.update(jump_input_enabled=False, sprint_input_enabled=age >= 3,
                         ready_weapon_input_enabled=False, sprint_scan=0x2A if age >= 3 else 0x38)
        result, sender, bridge = self.run_locomotion(jump=jump, sprint=sprint)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertLessEqual(result["limit_s"], 300)
        timing = result["groups"][1]["input"][-1]
        self.assertEqual((300, 2000), (timing["forward_lead_ms"], timing["hold_ms"]))
        self.assertLessEqual(timing["observe_limit_ms"], 9500)
        chord = ["W", 0x2A]
        self.assertEqual(["F", "Space", chord], sender.events[:3])
        self.assertEqual(1, sender.events.count("Space"))
        self.assertEqual([chord], [e for e in sender.events if isinstance(e, list)])
        for phase, flag, event in (("jump", "jump_input_enabled", "Space"),
                                   ("sprint", "sprint_input_enabled", chord)):
            down = bridge.trace.index(("input", event))
            before = [s for kind, s in bridge.trace[:down] if kind == phase]
            self.assertIs(before[0][flag], False)
            self.assertIs(before[-1][flag], True)
            self.assertIs(before[-1]["ready_weapon_input_enabled"], False)
        self.assertIs(result["groups"][1]["during"]["sprinting"], True)

    def test_missing_malformed_or_disabled_permission_never_delivers_disallowed_key(self):
        for phase, field, allowed in (("jump", "jump_input_enabled", ["F"]),
                                      ("sprint", "sprint_input_enabled", ["F", "Space"])):
            for mask in ({}, {field: False}, {field: None}, {field: 1}, {field: "true"}):
                with self.subTest(phase=phase, mask=mask):
                    def blocked(age, reply):
                        del reply[field]
                        reply.update(mask)
                    result, sender, bridge = self.run_locomotion(**{phase: blocked})
                    self.assertEqual("UNVERIFIED", result["status"], result.get("reason"))
                    self.assertEqual("jump_sprint", result["failed_group"])
                    self.assertEqual(allowed, sender.events)
                    # No widening the original 9.5 s observation window (poll granularity .1 s).
                    # The fake bridge starts the phase clock at the first state read, which is
                    # inside third_person; its post-group extra frame (.2 s) precedes jump_sprint.
                    self.assertLessEqual(result["elapsed_s"] - bridge.phase_starts[phase], 9.85)

    def test_locomotion_gates_share_one_observation_allowance(self):
        result, sender, _ = self.run_locomotion(
            jump=lambda age, r: r.update(jump_input_enabled=age >= 4),
            sprint=lambda age, r: r.update(sprint_input_enabled=age >= 7))
        self.assertEqual("UNVERIFIED", result["status"], result.get("reason"))
        self.assertEqual("jump_sprint", result["failed_group"])
        self.assertEqual(["F", "Space"], sender.events)
        row = result["groups"][-1]
        # Only the 150 ms Space and one second of landing time are outside the gate waits.
        self.assertLessEqual(row["ended_s"] - row["started_s"], .15 + 1 + 9.5 + .15)

    def test_slow_binding_read_after_jump_cannot_extend_permission_budget(self):
        original = LocomotionBridge.request
        budgets = []

        def slow_binding(bridge, command, **kwargs):
            if command == "state" and bridge.last_input == "Space" and not budgets:
                budgets.append(kwargs["timeout"])
                bridge.clock.sleep(3)
            return original(bridge, command, **kwargs)

        with mock.patch.object(LocomotionBridge, "request", slow_binding):
            result, sender, _ = self.run_locomotion(
                jump=lambda age, reply: reply.update(jump_input_enabled=age >= 8))
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(["F", "Space"], sender.events)
        self.assertEqual(1, len(budgets))
        self.assertLess(budgets[0], 3)

    def test_late_successful_native_reply_cannot_prove_sprint_within_remaining_window(self):
        original = LocomotionBridge.request
        deadlines = []

        def late(bridge, command, **kwargs):
            if command == "state" and bridge.state["sprinting"] and not deadlines:
                deadlines.append(kwargs["timeout"])
                # Between the original deadline and one restarted after the
                # real 300 ms W lead and 200 ms pre-observation hold.
                bridge.clock.sleep(.45)
            return original(bridge, command, **kwargs)

        with mock.patch.object(LocomotionBridge, "request", late):
            result, sender, _ = self.run_locomotion(
                jump=lambda age, reply: reply.update(jump_input_enabled=age >= 8.7))
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("SPRINT_OBSERVATION_DEADLINE", result["reason"])
        self.assertEqual(["F", "Space", ["W", "LAlt"]], sender.events)
        self.assertEqual(1, len(deadlines))
        self.assertLess(deadlines[0], .41)  # remaining window, not restarted (~.5)
        self.assertGreater(result["groups"][-1]["input"][-1]["observe_limit_ms"], 450)

    def test_locomotion_permission_waits_cannot_outlast_global_budget(self):
        for phase, field, allowed in (("jump", "jump_input_enabled", ["F"]),
                                      ("sprint", "sprint_input_enabled", ["F", "Space"])):
            with self.subTest(phase=phase), mock.patch.object(wq, "ACTION_QA_BUDGET_S", 4):
                result, sender, _ = self.run_locomotion(**{phase: lambda age, r: r.update({field: age >= 6})})
                self.assertEqual("UNVERIFIED", result["status"], result.get("reason"))
                self.assertEqual("jump_sprint", result["failed_group"])
                self.assertEqual(allowed, sender.events)
                self.assertLessEqual(result["elapsed_s"], 4.15)

    def test_unsafe_reply_while_waiting_aborts_even_if_next_sample_would_be_safe(self):
        for phase, field, allowed in (("jump", "jump_input_enabled", ["F"]),
                                      ("sprint", "sprint_input_enabled", ["F", "Space"])):
            for unsafe in ("menu_blocked",):  # combat opened mid-run is allowed (A1b), see test_a1_input_ready
                with self.subTest(phase=phase, unsafe=unsafe):
                    interrupted = False
                    def replay(age, reply):
                        nonlocal interrupted
                        reply[field] = interrupted
                        if age >= .3 and not interrupted:
                            reply[unsafe] = True
                            interrupted = True
                    result, sender, bridge = self.run_locomotion(**{phase: replay})
                    self.assertEqual("UNVERIFIED", result["status"], result.get("reason"))
                    self.assertEqual("jump_sprint", result["failed_group"])
                    self.assertEqual(allowed, sender.events)
                    self.assertTrue(interrupted)
                    samples = [s for kind, s in bridge.trace if kind == phase]
                    self.assertIs(samples[-1][unsafe], True)

    def test_running_and_late_named_held_event_do_not_prove_sprinting_or_retry_chord(self):
        # Engine trace lines are diagnostics, not state replies or additional key-downs.
        lines = []
        def held(age, reply):
            reply["running"] = True
            if not lines:
                lines.append("event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[] value=1 held_duration=0")
            if age >= 3 and len(lines) == 1:
                lines.append("event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[Sprint] value=1 held_duration=3")
            if age >= 3.5:
                reply["sprinting"] = 1  # truthy but not the native boolean true
        result, sender, _ = self.run_locomotion("unconfirmed_sprint",
            jump=lambda age, r: r.update(jump_input_enabled=age >= 2),
            sprint=lambda age, r: r.update(sprint_input_enabled=age >= 2),
            held=held, logs=lambda: {"status": "PASS", "input_trace": {"lines": list(lines)}})
        self.assertEqual("UNVERIFIED", result["status"], result.get("reason"))
        self.assertEqual("jump_sprint", result["failed_group"])
        self.assertEqual(["F", "Space", ["W", "LAlt"]], sender.events)
        row = result["groups"][-1]
        self.assertEqual("sprinting_true", row["failing_criterion"])
        self.assertEqual(2, len(row["runtime_logs"]["input_trace"]["lines"]))
        self.assertTrue(any(s["running"] is True and s["sprinting"] is False for s in row["state_samples"]))
        self.assertFalse(any(s["sprinting"] is True for s in row["state_samples"]))
        # Pre-input permission waits debit the held observation, not a fresh 9.5 s each.
        self.assertLessEqual(row["ended_s"] - row["started_s"], .15 + 1 + 9.5 + .15)

    def test_fixture_judgements_and_no_unearned_pass(self):
        cases = json.loads((ROOT/"tests/fixtures/action_qa/cases.json").read_text())["cases"]
        for case in cases:
            with self.subTest(fault=case["fault"]):
                result, sender, bridge = self.run_actions(case["fault"])
                self.assertEqual(case["status"], result["status"], result.get("reason"))
                self.assertEqual("REVIEW_REQUIRED", result["animation_review"])
                if case["fault"] != "deadline":
                    self.assertLess(result["elapsed_s"], 90)

    def test_sprint_timeout_reissues_while_keys_are_held(self):
        from types import SimpleNamespace
        real_request = Bridge.request
        missed = []
        def request(bridge, command, *, guard=None, timeout=3):
            if command == "state" and bridge.state["sprinting"] and not missed:
                missed.append(timeout)
                bridge.clock.sleep(timeout)
                raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            return real_request(bridge, command, guard=guard, timeout=timeout)
        def await_state(bridge, reply, predicate, **kwargs):
            adapter = SimpleNamespace(clock=bridge.clock.monotonic, sleep=bridge.clock.sleep,
                                      request=bridge.request)
            return wq.NativeQAControl.await_state(adapter, reply, predicate, **kwargs)
        with mock.patch.object(Bridge, "request", request), mock.patch.object(Bridge, "await_state", await_state):
            result, sender, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual([wq.NATIVE_REQUEST_TIMEOUT_S], missed)
        self.assertEqual(1, sender.events.count(["W", "LAlt"]))
        self.assertIs(result["groups"][1]["during"]["sprinting"], True)

    def test_three_to_five_second_replies_pass_all_action_groups_with_latency_evidence(self):
        real_request = Bridge.request
        for seconds in (3.0, 5.0):
            with self.subTest(seconds=seconds):
                def request(bridge, command, *, guard=None, timeout=3):
                    # Repeated 50 ms key slices are binary floats. Compare at
                    # nanosecond resolution and never outlive the given budget.
                    self.assertGreaterEqual(round(timeout * 1e9), round(seconds * 1e9))
                    bridge.clock.sleep(min(seconds, timeout))
                    reply = real_request(bridge, command, guard=guard, timeout=timeout)
                    bridge.latencies_s.append(seconds)
                    return reply
                with mock.patch.object(Bridge, "request", request):
                    result, _, _ = self.run_actions()
                self.assertEqual("PASS", result["status"], result)
                self.assertGreater(result["elapsed_s"], 70)
                self.assertGreaterEqual(result["native_latency"]["count"], 30)
                self.assertEqual(seconds, result["native_latency"]["max_s"])
                self.assertEqual(seconds, result["native_latency"]["p50_s"])
                self.assertIs(result["groups"][1]["during"]["sprinting"], True)

    def test_sprint_persistent_timeout_stays_unverified(self):
        from types import SimpleNamespace
        real_request = Bridge.request
        missed = []
        def request(bridge, command, *, guard=None, timeout=3):
            if command == "state" and bridge.state["sprinting"]:
                missed.append(timeout)
                bridge.clock.sleep(timeout)
                raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            return real_request(bridge, command, guard=guard, timeout=timeout)
        def await_state(bridge, reply, predicate, **kwargs):
            adapter = SimpleNamespace(clock=bridge.clock.monotonic, sleep=bridge.clock.sleep,
                                      request=bridge.request)
            return wq.NativeQAControl.await_state(adapter, reply, predicate, **kwargs)
        with mock.patch.object(Bridge, "request", request), mock.patch.object(Bridge, "await_state", await_state):
            result, sender, _ = self.run_actions()
        self.assertEqual("UNVERIFIED", result["status"], result)
        self.assertEqual("NATIVE_STATE_UNVERIFIED", result["reason"])
        self.assertEqual(2, len(missed))
        self.assertEqual(1, sender.events.count(["W", "LAlt"]))

    def test_sprint_samples_before_slow_health_and_verifies_after_release(self):
        original_run = wq.run_action_qa
        checks = []
        def run(sender, bridge, **kwargs):
            def health():
                checks.append(("health", bridge.state["sprinting"]))
                bridge.clock.sleep(4.2)
                return False
            def alive():
                checks.append(("alive", bridge.state["sprinting"]))
                bridge.clock.sleep(1.5)
                return True
            kwargs.update(health_check=health, process_alive=alive)
            return original_run(sender, bridge, **kwargs)
        with mock.patch.object(wq, "run_action_qa", run):
            result, _, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        sprint = result["groups"][1]
        self.assertTrue(any(s["sprinting"] is True for s in sprint["state_samples"]))
        self.assertTrue(checks)
        self.assertFalse(any(held for _, held in checks), checks)
        self.assertTrue(result["within_budget"])

    def test_sprint_timeout_retry_records_nonce_and_state_without_weakening_predicate(self):
        from types import SimpleNamespace
        original_request = Bridge.request
        timeout_id, reply_id = "a" * 32, "b" * 32
        def request(bridge, command, *, guard=None, timeout=3):
            if not hasattr(bridge, "stage_timings"):
                bridge.stage_timings = []
            if command == "state" and bridge.state["sprinting"] and not getattr(bridge, "missed", False):
                bridge.missed = True
                start = bridge.clock.monotonic()
                bridge.clock.sleep(timeout)
                bridge.stage_timings.append({"command": command, "request_id": timeout_id, "result": "TIMEOUT",
                                             "started_monotonic_s": start, "elapsed_s": timeout})
                raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            reply = original_request(bridge, command, guard=guard, timeout=timeout)
            reply.update(request_id=reply_id, command=command)
            return reply
        def await_state(bridge, reply, predicate, **kwargs):
            adapter = SimpleNamespace(clock=bridge.clock.monotonic, sleep=bridge.clock.sleep,
                                      request=bridge.request)
            return wq.NativeQAControl.await_state(adapter, reply, predicate, **kwargs)
        with mock.patch.object(Bridge, "request", request), mock.patch.object(Bridge, "await_state", await_state):
            result, _, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        samples = result["groups"][1]["state_samples"]
        self.assertTrue(any(s["result"] == "TIMEOUT" and s["request_id"] == timeout_id for s in samples))
        self.assertTrue(any(s["sprinting"] is True and s["request_id"] == reply_id for s in samples))
        self.assertTrue(all("t_s" in s and "airborne" in s and "position" in s for s in samples))
        self.assertEqual(sorted(s["t_s"] for s in samples), [s["t_s"] for s in samples])

    def test_sprint_false_keeps_criterion_and_samples(self):
        result, _, _ = self.run_actions("unconfirmed_sprint")
        self.assertEqual("UNVERIFIED", result["status"])
        sprint = result["groups"][1]
        self.assertEqual("sprinting_true", sprint["failing_criterion"])
        self.assertTrue(any(s["sprinting"] is False for s in sprint["state_samples"]))

    def test_sprint_uses_runtime_mapping_and_rejects_invalid_binding(self):
        for scan in (0x38, 0x2A):
            with self.subTest(scan=scan):
                def factory(clock):
                    bridge = Bridge(clock)
                    bridge.state["sprint_scan"] = scan
                    return bridge
                result, sender, _ = self.run_actions(bridge_factory=factory)
                self.assertEqual("PASS", result["status"], result)
                row = result["groups"][1]
                self.assertEqual(scan, row["input"][-1]["sprint_scan"])
                self.assertIn(["W", "LAlt"] if scan == 0x38 else ["W", scan], sender.events)
                self.assertTrue(any(s["sprinting"] is True and s["sprint_scan"] == scan for s in row["state_samples"]))
        for scan in (None, True, 0, 0xFF, 0xFFFFFFFF, 0x11, 0x39):
            with self.subTest(invalid=scan):
                def factory(clock):
                    bridge = Bridge(clock)
                    bridge.state["sprint_scan"] = scan
                    return bridge
                result, sender, _ = self.run_actions(bridge_factory=factory)
                self.assertEqual("UNVERIFIED", result["status"], result)
                self.assertEqual("SPRINT_BINDING_UNVERIFIED", result["reason"])
                self.assertFalse(any(isinstance(event, list) for event in sender.events))

    def test_sprint_leads_forward_and_observes_before_releasing_keys(self):
        clock = helpers.FakeClock()
        events, held = [], set()
        def send(scan, up):
            events.append((scan, up, clock.monotonic()))
            if up: held.discard(scan)
            else: held.add(scan)
        sender = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=send, sleep=clock.sleep,
                                clock=clock.monotonic, epoch=clock.epoch)
        def observe():
            self.assertEqual({0x11, 0x2A}, held)
            events.append(("observe", False, clock.monotonic()))
            clock.sleep(9.5)
        sender.sprint(0x2A, 2000, during=observe)
        self.assertEqual((0x11, False), events[0][:2])
        self.assertEqual((0x2A, False), events[1][:2])
        self.assertGreaterEqual(events[1][2] - events[0][2], .3)
        self.assertEqual("observe", events[2][0])
        self.assertEqual([(0x2A, True), (0x11, True)], [e[:2] for e in events[-2:]])
        self.assertFalse(held)
        self.assertEqual(["down", "down", "up", "up"], [e["direction"] for e in sender.key_events])
        self.assertGreater(sender.key_events[2]["monotonic_s"]-sender.key_events[1]["monotonic_s"], 9.5)
        self.assertTrue(all(e["result"] == "SENT" and "epoch_s" in e for e in sender.key_events))

    def test_sprint_deadline_refuses_short_lead_and_releases_forward_after_oversleep(self):
        for remaining, expected in ((.2, []), (.4, [(0x11, False), (0x11, True)])):
            with self.subTest(remaining=remaining):
                clock = helpers.FakeClock()
                edges = []
                def oversleep(seconds):
                    clock.sleep(seconds + .2)
                sender = wq.InputSender(4242, foreground_pid=lambda: 4242,
                    send_scan=lambda scan, up: edges.append((scan, up)), sleep=oversleep,
                    clock=clock.monotonic, epoch=clock.epoch)
                with self.assertRaisesRegex(wq.ActionQAError, "SPRINT_OBSERVATION_DEADLINE"):
                    sender.sprint(0x38, 2000, until=clock.monotonic() + remaining)
                self.assertEqual(expected, edges)

    def test_sprint_releases_forward_if_mapped_key_delivery_fails(self):
        events = []
        def send(scan, up):
            events.append((scan, up))
            if scan == 0x38 and not up:
                raise OSError("injection rejected")
        sender = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=send, sleep=lambda _: None)
        with self.assertRaisesRegex(OSError, "injection rejected"):
            sender.sprint(0x38, 2000, during=lambda: None)
        self.assertEqual([(0x11, False), (0x38, False), (0x38, True), (0x11, True)], events)
        self.assertEqual(["SENT", "ERROR", "SENT", "SENT"], [e["result"] for e in sender.key_events])

    def test_group_records_key_times_next_to_sprint_samples(self):
        result, _, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        group = result["groups"][1]
        self.assertEqual(["down", "down", "up", "up"], [e["direction"] for e in group["key_events"]])
        sample = next(s for s in group["state_samples"] if s["sprinting"] is True)
        self.assertLessEqual(group["key_events"][1]["t_s"], sample["t_s"])
        self.assertGreaterEqual(group["key_events"][2]["t_s"], sample["t_s"])
        self.assertEqual(0, group["key_events_dropped"])

    def test_failed_sprint_preserves_key_release_evidence(self):
        result, _, _ = self.run_actions("unconfirmed_sprint")
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(["down", "down", "up", "up"],
                         [e["direction"] for e in result["groups"][1]["key_events"]])

    def test_sprint_samples_preserve_stamina_and_movement_diagnostics(self):
        def factory(clock):
            bridge = Bridge(clock)
            bridge.state.update(stamina_valid=True, stamina_current=73.0, stamina_max=100.0,
                                moving_forward=True, walking=False, sneaking=False, swimming=False,
                                sitting=False, staggered=False, control_map_present=True,
                                movement_controls_enabled=True)
            return bridge
        result, _, _ = self.run_actions(bridge_factory=factory)
        self.assertEqual("PASS", result["status"], result)
        sample = next(s for s in result["groups"][1]["state_samples"] if s["sprinting"] is True)
        self.assertEqual((73.0, 100.0), (sample["stamina_current"], sample["stamina_max"]))
        self.assertTrue(sample["stamina_valid"] and sample["movement_controls_enabled"] and sample["moving_forward"])
        self.assertIs(sample["movement_controls_disabled"], False)
        self.assertIs(sample["stamina_depleted"], False)
        def unavailable(clock):
            bridge = Bridge(clock)
            bridge.state.update(stamina_valid=False, stamina_current=0.0, control_map_present=False,
                                movement_controls_enabled=False)
            return bridge
        result, _, _ = self.run_actions(bridge_factory=unavailable)
        sample = next(s for s in result["groups"][1]["state_samples"] if s["sprinting"] is True)
        self.assertIsNone(sample["movement_controls_disabled"])
        self.assertIsNone(sample["stamina_depleted"])

    @unittest.skipUnless(os.name == "nt", "Windows SendInput structure")
    def test_failed_sendinput_is_not_silently_accepted(self):
        library = mock.Mock()
        library.SendInput.return_value = 0
        with mock.patch.object(wq.ctypes, "WinDLL", return_value=library):
            with self.assertRaisesRegex(OSError, "SendInput scan code failed"):
                wq._send_scan(0x38, False)
        event = library.SendInput.call_args.args
        self.assertEqual(1, event[0])
        data = event[1]._obj
        self.assertEqual((0, 0x38, 0x8), (data.ki.wVk, data.ki.wScan, data.ki.dwFlags))

    def test_combined_health_and_process_uses_one_snapshot_per_check(self):
        original_run = wq.run_action_qa
        snapshots = []
        def run(sender, bridge, **kwargs):
            def combined():
                snapshots.append({4242})
                return False, 4242 in snapshots[-1]
            def duplicate():
                raise AssertionError("separate process/health enumeration")
            kwargs.update(health_and_process=combined, health_check=duplicate, process_alive=duplicate)
            return original_run(sender, bridge, **kwargs)
        with mock.patch.object(wq, "run_action_qa", run):
            result, _, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        self.assertTrue(snapshots)
        self.assertEqual(len(snapshots), result["native_latency"]["guard_components"]["health_and_process"]["count"])

    def test_combined_check_does_not_pass_after_process_exits_during_health_check(self):
        original_run = wq.run_action_qa
        def run(sender, bridge, **kwargs):
            def combined():
                return False, not bridge.state.get("exit_after_health", False)
            kwargs["health_and_process"] = combined
            return original_run(sender, bridge, **kwargs)
        original_request = Bridge.request
        def request(bridge, command, **kwargs):
            reply = original_request(bridge, command, **kwargs)
            if command == "equipment_restore":
                bridge.state["exit_after_health"] = True
            return reply
        with mock.patch.object(wq, "run_action_qa", run), mock.patch.object(Bridge, "request", request):
            result, _, _ = self.run_actions()
        self.assertEqual("FAIL", result["status"], result)
        self.assertEqual("GAME_HEALTH_FAILED", result["reason"])

    def test_flames_quiets_combat_opened_by_a_bystander(self):
        result, _, bridge = self.run_actions(bridge_factory=BlockWakesBystanderBridge)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertLess(bridge.calls.index("combat_quiet"), len(bridge.calls) - 1 - bridge.calls[::-1].index("flames"))

    def test_flames_quiets_lingering_combat_with_polling_reads(self):
        result, _, bridge = self.run_actions(bridge_factory=PollingBlockWakesBridge)
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertIn("combat_quiet", bridge.calls)

    def test_order_empty_left_block_then_flames_and_final_restore(self):
        result, sender, bridge = self.run_actions()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        groups = result["groups"]
        self.assertEqual(["third_person", "jump_sprint", "draw_sword", "light_attacks",
                          "power_attack", "block", "flames", "sheathe_first_person"],
                         [r["name"] for r in groups])
        self.assertTrue(groups[5]["during"]["left_empty"])
        self.assertTrue(groups[5]["during"]["blocking"])
        self.assertTrue(groups[6]["during"]["casting_flames"])
        self.assertTrue(groups[-1]["after"]["first_person"])
        self.assertFalse(groups[-1]["after"]["weapon_drawn"])
        self.assertEqual(9, len(result["frame_sequence"]))
        self.assertEqual("equipment_restore", bridge.calls[-1])
        self.assertEqual("exercised_actions_observed_stability", result["claim"])
        for r in groups[3:7]:
            # A natively proven clear crosshair keeps the camera level (no look-away).
            self.assertEqual("level_clear", r["aim_mode"])
            self.assertGreater(r["aim"]["pitch"], -1.1)
            self.assertFalse(r["aim"]["aim_actor"])
            self.assertLessEqual(abs(r["camera_during"]["pitch"] - r["camera_during"]["target_pitch"]), .35)
            self.assertIs(r["camera_during"]["third_person"], True)

    def test_weapon_transitions_wait_for_positive_native_mask(self):
        masked = {"ready_weapon_input_enabled": False}
        def delayed(initial):
            return lambda age, reply: initial if age < .75 else {"ready_weapon_input_enabled": True}
        for draw, sheathe in ((masked, {}), ({}, masked)):
            with self.subTest(draw_mask=draw, sheathe_mask=sheathe):
                result, sender, bridge = self.run_actions(bridge_factory=lambda clock:
                    WeaponBridge(clock, draw=delayed(draw), sheathe=delayed(sheathe)))
                self.assertEqual("PASS", result["status"], result)
                toggles = [i for i, entry in enumerate(bridge.trace) if entry == ("input", "R")]
                self.assertEqual(2, len(toggles), sender.events)
                for i, phase, source in zip(toggles, ("draw", "sheathe"), (False, True)):
                    before = [s for kind, s in bridge.trace[:i] if kind == phase]
                    self.assertTrue(any(s.get("ready_weapon_input_enabled") is not True for s in before))
                    self.assertIs(before[-1].get("ready_weapon_input_enabled"), True)
                    self.assertIs(before[-1]["weapon_drawn"], source)

    def test_missing_disabled_or_malformed_weapon_mask_never_sends_toggle(self):
        for mask in ({}, {"ready_weapon_input_enabled": False}, {"ready_weapon_input_enabled": None},
                     {"ready_weapon_input_enabled": 1}, {"ready_weapon_input_enabled": "true"}):
            with self.subTest(mask=mask):
                result, sender, _ = self.run_actions(bridge_factory=lambda clock:
                    WeaponBridge(clock, draw=lambda age, reply: mask))
                self.assertEqual("UNVERIFIED", result["status"], result)
                self.assertEqual("draw_sword", result["failed_group"])
                self.assertNotIn("R", sender.events)
                self.assertLessEqual(result["elapsed_s"] - result["groups"][-1]["started_s"], 12.15)

    def test_delivered_but_ignored_toggle_stops_within_same_observation_window(self):
        for phase, group, count in (("draw", "draw_sword", 1), ("sheathe", "sheathe_first_person", 2)):
            with self.subTest(phase=phase):
                # Spend part of the 12-second window waiting for permission.
                # A delivered input must not buy a new window or a second attempt.
                def delayed(age, _reply):
                    return {"ready_weapon_input_enabled": age >= 5}
                result, sender, _ = self.run_actions("ignored_" + phase, bridge_factory=lambda clock:
                    WeaponBridge(clock, **{phase: delayed}))
                self.assertEqual("UNVERIFIED", result["status"], result)
                self.assertEqual(group, result["failed_group"])
                self.assertEqual(count, sender.events.count("R"))
                self.assertEqual("R", sender.events[-1])
                self.assertLessEqual(result["elapsed_s"] - result["groups"][-1]["started_s"], 12.15)

    def test_weapon_permission_cannot_outlast_action_budget(self):
        # Earlier groups leave less than one observation window before the cap.
        with mock.patch.object(wq, "ACTION_QA_BUDGET_S", 8):
            result, sender, _ = self.run_actions(bridge_factory=lambda clock:
                WeaponBridge(clock, draw=lambda age, reply: {"ready_weapon_input_enabled": age >= 6}))
        self.assertEqual("UNVERIFIED", result["status"], result)
        self.assertEqual("draw_sword", result["failed_group"])
        self.assertNotIn("R", sender.events)
        self.assertLessEqual(result["elapsed_s"], 8.15)

    def test_changed_or_unknown_weapon_source_or_equipment_never_toggles(self):
        for phase, group, count, invalid in (
                ("draw", "draw_sword", 0, {"weapon_drawn": None}),
                ("draw", "draw_sword", 0, {"left_empty": False}),
                ("sheathe", "sheathe_first_person", 1, {"weapon_drawn": False}),
                ("sheathe", "sheathe_first_person", 1, {"sword_right": False}),
                ("sheathe", "sheathe_first_person", 1, {"flames_left": False})):
            with self.subTest(phase=phase, invalid=invalid):
                def changed(age, _reply):
                    if age < .25:
                        return {"ready_weapon_input_enabled": False}
                    return dict(invalid, ready_weapon_input_enabled=True)
                result, sender, _ = self.run_actions(bridge_factory=lambda clock:
                    WeaponBridge(clock, **{phase: changed}))
                self.assertEqual("UNVERIFIED", result["status"], result)
                self.assertEqual(group, result["failed_group"])
                self.assertEqual(count, sender.events.count("R"))

    def predrawn_run(self, drawn_for_count):
        """Draw-phase scenario: weapon_drawn is decided by how many R inputs arrived."""
        holder = []
        def factory(clock):
            def sample(age, reply):
                n = sum(1 for k, s in holder[0].trace if (k, s) == ("input", "R"))
                value = drawn_for_count(n)
                drawn, mask = value if isinstance(value, tuple) else (value, True)
                return {"ready_weapon_input_enabled": mask, "weapon_drawn": drawn}
            bridge = WeaponBridge(clock, draw=sample)
            holder.append(bridge)
            return bridge
        return self.run_actions(bridge_factory=factory)

    def test_predrawn_weapon_before_any_input_is_sheathed_once_then_drawn_by_r(self):
        result, sender, _ = self.predrawn_run(lambda n: n != 1)
        self.assertEqual("PASS", result["status"], result)
        group = result["groups"][2]
        self.assertEqual("draw_sword", group["name"])
        self.assertEqual(2, sum(1 for i in group["input"] if i.get("key") == "R"))
        self.assertEqual({"t_s", "request_id"}, set(group["predrawn"]))
        self.assertTrue(group["after"]["weapon_drawn"])

    def test_predrawn_weapon_reappearing_after_sheathe_without_r_is_unverified(self):
        # The sheathe is observed but the mask is closed; the next sample shows the
        # weapon drawn again although no second R was sent.
        seen = {"after_r": 0}
        def drawn(n):
            if n == 0:
                return True
            seen["after_r"] += 1
            return (False, False) if seen["after_r"] == 1 else (True, True)
        result, sender, _ = self.predrawn_run(drawn)
        self.assertEqual("UNVERIFIED", result["status"], result)
        self.assertEqual("draw_sword", result["failed_group"])
        self.assertEqual("WEAPON_TOGGLE_SOURCE_UNVERIFIED", result["groups"][-1]["reason"])
        self.assertEqual(1, sender.events.count("R"))

    def test_predrawn_weapon_never_sheathed_is_not_pass(self):
        result, sender, _ = self.predrawn_run(lambda n: True)
        self.assertEqual("UNVERIFIED", result["status"], result)
        self.assertEqual("draw_sword", result["failed_group"])
        self.assertEqual(1, sender.events.count("R"))

    def test_sheathed_start_draws_with_one_r_and_records_no_predrawn(self):
        result, sender, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        group = result["groups"][2]
        self.assertNotIn("predrawn", group)
        self.assertEqual(1, sum(1 for i in group["input"] if i.get("key") == "R"))

    def test_mod_sheathed_weapon_after_flames_is_drawn_then_sheathed_with_r(self):
        # BFCO-style behavior: casting Flames sheathes the weapon. The sheathe
        # group reads the real state, observes R draw once and R sheathe once.
        def mod_sheathes(age, reply):
            return {"weapon_drawn": False, "ready_weapon_input_enabled": True}
        result, sender, bridge = self.run_actions(bridge_factory=lambda clock:
            WeaponBridge(clock, sheathe=mod_sheathes))
        # The scenario keeps the weapon sheathed, so the draw R is never
        # observed and the group must stay UNVERIFIED instead of passing.
        self.assertEqual("UNVERIFIED", result["status"], result)
        self.assertEqual("sheathe_first_person", result["failed_group"])
        group = result["groups"][-1]
        self.assertEqual("sheathed", group.get("weapon_state_at_start"))
        self.assertEqual(2, sender.events.count("R"))
        self.assertNotEqual("WEAPON_TOGGLE_SOURCE_UNVERIFIED", group["reason"])

    def test_mod_sheathed_weapon_toggles_both_ways_when_r_works(self):
        class Responsive(WeaponBridge):
            def __init__(self, clock):
                super().__init__(clock)
                self.after_flames = False
            def request(self, command, **kwargs):
                reply = super().request(command, **kwargs)
                if reply["casting_flames"]:
                    self.after_flames = True
                    self.state["weapon_drawn"] = False
                return reply
        result, sender, bridge = self.run_actions(bridge_factory=Responsive)
        group = result["groups"][-1]
        self.assertEqual("sheathe_first_person", group["name"])
        self.assertEqual("sheathed", group.get("weapon_state_at_start"), group)
        self.assertEqual(2, sender.events.count("R") - 1, result)

    def test_unsafe_sample_during_weapon_wait_stops_all_further_controls(self):
        for after_toggle in (False, True):
            with self.subTest(after_toggle=after_toggle):
                was_unsafe = False
                def interrupted(age, reply):
                    nonlocal was_unsafe
                    if after_toggle and not reply["weapon_drawn"]:
                        return {"ready_weapon_input_enabled": True}
                    if not after_toggle and age < .25:
                        return {"ready_weapon_input_enabled": False}
                    if not was_unsafe:
                        was_unsafe = True
                        # The next reply would be safe and satisfy the predicate.
                        return {"menu_blocked": True, "weapon_drawn": False, "ready_weapon_input_enabled": False}
                    return {"ready_weapon_input_enabled": True}
                result, sender, bridge = self.run_actions(bridge_factory=lambda clock:
                    WeaponBridge(clock, draw=interrupted))
                self.assertEqual("UNVERIFIED", result["status"], result)
                self.assertEqual("draw_sword", result["failed_group"])
                self.assertEqual(int(after_toggle), sender.events.count("R"))
                blocked = next(i for i, (kind, s) in enumerate(bridge.trace) if kind == "draw" and s["menu_blocked"])
                self.assertFalse(any(kind == "input" for kind, _ in bridge.trace[blocked + 1:]))

    def test_camera_already_third_person_does_not_toggle_away(self):
        def factory(clock):
            bridge = Bridge(clock)
            bridge.state.update(first_person=False, third_person=True)
            return bridge
        result, sender, _ = self.run_actions(bridge_factory=factory)
        self.assertEqual("PASS", result["status"], result)
        group = result["groups"][0]
        self.assertEqual([], group["input"])
        self.assertEqual(0, group["inputs_sent"])
        self.assertIs(group["after"]["third_person"], True)
        self.assertTrue(all("first_person" in s and "third_person" in s for s in group["state_samples"]))
        self.assertEqual(1, sender.events.count("F"))  # final first-person restoration only

    def test_already_third_person_does_not_bypass_frame_check(self):
        def factory(clock):
            bridge = Bridge(clock)
            bridge.state.update(first_person=False, third_person=True)
            return bridge
        result, sender, _ = self.run_actions("static", bridge_factory=factory)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("ACTION_FRAME_UNCHANGED", result["reason"])
        self.assertNotIn("F", sender.events)

    def test_unknown_camera_state_never_sends_camera_toggle(self):
        def factory(clock):
            class UnknownCamera(Bridge):
                def request(bridge, command, **kwargs):
                    reply = super(UnknownCamera, bridge).request(command, **kwargs)
                    if len(bridge.calls) == 2:
                        reply.update(first_person=False, third_person=False)
                    return reply
            return UnknownCamera(clock)
        result, sender, _ = self.run_actions(bridge_factory=factory)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("CAMERA_STATE_UNVERIFIED", result["reason"])
        self.assertNotIn("F", sender.events)

    def test_camera_toggle_retry_is_bounded_when_target_never_arrives(self):
        original = Sender.key
        def key(sender, name, ms=80, *, during=None):
            if name == "F":
                return sender.action(name, ms, during)
            return original(sender, name, ms, during=during)
        with mock.patch.object(Sender, "key", key):
            result, sender, _ = self.run_actions()
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual(2, sender.events.count("F"))
        self.assertEqual("third_person_true", result["groups"][0]["failing_criterion"])

    def test_inputs_wait_for_jump_ready_weapon_and_sprint_controls_after_the_spot(self):
        # L1 run 35: ~10 s after the spot jump, ready-weapon and sprint input were off (movement on);
        # both F presses fell into that window and the group failed NATIVE_STATE_UNVERIFIED.
        holder, at_press = [], []
        class LoadingBridge(PollingBridge):
            loading = 0
            def request(bridge, command, **kwargs):
                if command == "state" and not bridge.calls.count("state"):
                    bridge.loading = 25  # the spot load starts just before the camera group
                if command == "state" and bridge.loading:
                    bridge.loading -= 1
                    bridge.state.update(jump_input_enabled=False, ready_weapon_input_enabled=False)
                elif command == "state":
                    bridge.state.update(jump_input_enabled=True, ready_weapon_input_enabled=True)
                return super().request(command, **kwargs)
        def factory(clock):
            holder.append(LoadingBridge(clock))
            return holder[0]
        original = Sender.key
        def key(sender, name, ms=80, *, during=None):
            if name == "F":
                at_press.append(holder[0].state["jump_input_enabled"])
            return original(sender, name, ms, during=during)
        with mock.patch.object(Sender, "key", key):
            result, sender, _ = self.run_actions(bridge_factory=factory)
        self.assertEqual("PASS", result["status"], result)
        self.assertTrue(at_press and all(at_press), at_press)

    def test_camera_already_at_target_after_the_outage_wait_sends_no_toggle(self):
        class OutageBridge(PollingBridge):
            loading = 0
            def request(bridge, command, **kwargs):
                if command == "state" and not bridge.calls.count("state"):
                    bridge.loading = 8
                if command == "state" and bridge.loading:
                    bridge.loading -= 1
                    bridge.state.update(jump_input_enabled=False)
                    if not bridge.loading:  # the camera ends up third person on its own
                        bridge.state.update(jump_input_enabled=True, first_person=False, third_person=True)
                return super().request(command, **kwargs)
        result, sender, _ = self.run_actions(bridge_factory=OutageBridge)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(1, sender.events.count("F"))  # only the final first-person restoration

    def test_no_camera_toggle_when_controls_never_return(self):
        class StuckBridge(PollingBridge):
            def request(bridge, command, **kwargs):
                bridge.state.update(ready_weapon_input_enabled=False)
                return super().request(command, **kwargs)
        result, sender, _ = self.run_actions(bridge_factory=StuckBridge)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertNotIn("F", sender.events)

    def test_camera_retries_once_after_verified_ignored_toggle(self):
        from types import SimpleNamespace
        original = Sender.key
        ignored = []
        def key(sender, name, ms=80, *, during=None):
            if name == "F" and not ignored:
                ignored.append(True)
                return sender.action(name, ms, during)
            return original(sender, name, ms, during=during)
        def await_state(bridge, reply, predicate, **kwargs):
            adapter = SimpleNamespace(clock=bridge.clock.monotonic, sleep=bridge.clock.sleep,
                                      request=bridge.request)
            return wq.NativeQAControl.await_state(adapter, reply, predicate, **kwargs)
        with mock.patch.object(Sender, "key", key), mock.patch.object(Bridge, "await_state", await_state):
            result, sender, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(3, sender.events.count("F"))  # two to enter, one to restore
        group = result["groups"][0]
        self.assertNotIn("failing_criterion", group)
        self.assertTrue(any(s["third_person"] is False for s in group["state_samples"]))
        self.assertTrue(any(s["third_person"] is True for s in group["state_samples"]))

    def test_every_third_person_capture_resets_native_pitch(self):
        result, sender, bridge = self.run_actions()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        for group in result["groups"]:
            if group["name"] == "sheathe_first_person":
                continue
            observed = group.get("camera_level")
            self.assertIsNotNone(observed, group["name"])
            self.assertIs(observed["third_person"], True)
            self.assertLessEqual(abs(observed["pitch"] - observed["target_pitch"]), .13,
                                 group["name"])

    def test_recorded_pitch_feedback_in_both_mouse_orientations(self):
        start, step = .1984052, 1.1999999
        # The first improving move reproduces RC15. Later pitch changes,
        # including the fourth (last permitted) inverted move, are simulated.
        for orientation, expected_pitches in (
                (1, [-1.0015947, -1.5]),
                (-1, [1.3984051, start, -1.0015947, -1.5])):
            with self.subTest(orientation=orientation):
                result, _, bridge = self.run_actions(bridge_factory=lambda clock: ActorInLineBridge(
                    clock, pitch=start, pitch_per_pixel=orientation * step / 1600))
                light = next(g for g in result["groups"] if g["name"] == "light_attacks")
                self.assertEqual("PASS", light["status"], light.get("reason"))
                before_attack = bridge.trace[:bridge.trace.index(("input", "left"))]
                moves = [i for i, (kind, event) in enumerate(before_attack)
                         if kind == "input" and isinstance(event, tuple)]
                self.assertEqual(len(expected_pitches), len(moves))
                self.assertEqual(("state", start), before_attack[moves[0] - 1])
                for i, expected in zip(moves, expected_pitches):
                    kind, pitch = before_attack[i + 1]
                    self.assertEqual("state", kind, "each move needs a fresh native readback")
                    self.assertAlmostEqual(expected, pitch)
                self.assertEqual(light["aim"]["pitch"], before_attack[-1][1])
                self.assertIs(light["aim"]["aim_known"], True)
                self.assertIs(light["aim"]["aim_actor"], False)

    def test_clear_native_aim_keeps_level_camera_and_one_midaction_capture(self):
        result, sender, _ = self.run_actions()
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertFalse(any(isinstance(event, tuple) for event in sender.events),
                         "level pitch is set once; no mouse feedback moves")
        for group in result["groups"]:
            if group["name"] in ("light_attacks", "power_attack", "block", "flames"):
                self.assertEqual("level_clear", group["aim_mode"])
                self.assertIsNotNone(group["screenshot"])
        self.assertEqual(9, len(result["frame_sequence"]))

    def test_camera_far_from_level_during_attack_is_refused(self):
        class Drift(Bridge):
            def request(self, command, **kwargs):
                if self.state["attack_state"] > 0:
                    self.state["pitch"] = 1.2   # camera dragged far from the level pitch
                return super().request(command, **kwargs)
        result, sender, _ = self.run_actions(bridge_factory=Drift)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("CAMERA_NOT_LEVEL_DURING_ACTION", result["reason"])
        self.assertEqual("light_attacks", result["failed_group"])

    def test_verified_initial_aim_needs_no_mouse_movement(self):
        result, sender, _ = self.run_actions(bridge_factory=lambda clock: Bridge(clock, pitch=-1.1))
        self.assertEqual("PASS", result["status"], result.get("reason"))
        self.assertIn("left", sender.events)
        self.assertFalse(any(isinstance(event, tuple) for event in sender.events))

    def test_clamped_or_unknown_aim_never_sends_button_down(self):
        for options in ({"pitch_floor": -1.09, "aim_actor": True}, {"pitch": -1.2, "aim_known": False}):
            with self.subTest(options=options):
                result, sender, bridge = self.run_actions(
                    bridge_factory=lambda clock: Bridge(clock, **options))
                self.assertEqual("UNVERIFIED", result["status"])
                self.assertEqual("light_attacks", result["failed_group"])
                self.assertEqual("AIM_AWAY_FROM_NPCS_UNVERIFIED", result["reason"])
                moves = [event for event in sender.events if isinstance(event, tuple)]
                self.assertLessEqual(len(moves), 4)
                if "pitch_floor" in options:
                    self.assertIn(("state", options["pitch_floor"]), bridge.trace)
                self.assertNotIn("left", sender.events)
                self.assertNotIn("right", sender.events)

    def test_focus_lost_after_aim_move_never_sends_button_down(self):
        result, sender, bridge = self.run_actions("focus_after_mouse", bridge_factory=ActorInLineBridge)
        self.assertEqual("UNVERIFIED", result["status"])
        self.assertEqual("light_attacks", result["failed_group"])
        self.assertEqual("focus", result["reason"])
        self.assertLessEqual(bridge.state["pitch"], -1.1)
        self.assertNotIn("left", sender.events)
        self.assertNotIn("right", sender.events)

    def test_no_damaging_input_without_safe_aim_or_combat_proof(self):
        for fault in ("actor_target", "combat"):
            result, sender, _ = self.run_actions(fault)
            self.assertNotEqual("PASS", result["status"])
            self.assertNotIn("left", sender.events)
            self.assertNotIn("right", sender.events)

    def test_mouse_hold_releases_on_focus_loss_and_interrupt(self):
        for exception in (wq.ForegroundLost("lost"), KeyboardInterrupt()):
            sent = []
            front = [4242]
            def sleep(_):
                front[0] = 999
                if isinstance(exception, KeyboardInterrupt):
                    raise exception
            sender = wq.InputSender(4242, foreground_pid=lambda: front[0],
                send_button=lambda name, up: sent.append((name, up)), sleep=sleep)
            with self.assertRaises(type(exception)):
                sender.button("right", 1000)
            self.assertEqual([("right", False), ("right", True)], sent)

    def test_no_button_down_when_foreign_window_already_has_focus(self):
        sent = []
        sender = wq.InputSender(4242, foreground_pid=lambda: 999,
                               send_button=lambda *a: sent.append(a))
        with self.assertRaises(wq.ForegroundLost):
            sender.button("left")
        self.assertEqual([], sent)


class NativeTransportOffline(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.clock = helpers.FakeClock()
        self.client = wq.NativeQAControl(self.ctx, 4242, clock=self.clock.monotonic, sleep=self.clock.sleep)
        self.client.request_path.parent.mkdir(parents=True, exist_ok=True)

    def reply(self, **changes):
        ident, cmd = self.client.request_path.read_text().split()
        body = dict(schema="modops.qa-control.v1", pid=4242, request_id=ident, command=cmd, **ready())
        body.update(changes)
        self.client.reply_for(ident).write_text(json.dumps(body), encoding="utf-8")

    def test_correlated_transport_cleanup_and_fixed_command_whitelist(self):
        self.clock.on_advance = self.reply
        reply = self.client.request("prepare")
        self.assertEqual(4242, reply["pid"])
        self.assertEqual(1, len(self.client.receipts))
        self.assertEqual([], self.client.cleanup())
        self.assertFalse(self.client.request_path.exists())
        with self.assertRaises(wq.NativeQAError):
            self.client.request("tgm")

    def test_reply_latency_is_measured_after_publish_until_correlated_read(self):
        for seconds in (3.0, 5.0):
            with self.subTest(seconds=seconds):
                self.clock = helpers.FakeClock()
                self.client = wq.NativeQAControl(self.ctx, 4242, clock=self.clock.monotonic, sleep=self.clock.sleep)
                self.clock.on_advance = lambda: self.reply() if self.clock.monotonic() >= seconds else None
                self.client.request("state")
                self.assertEqual(1, len(self.client.latencies_s))
                self.assertAlmostEqual(seconds, self.client.latencies_s[0], delta=.051)
                self.assertEqual([], self.client.cleanup())

    def test_missing_reply_is_counted_and_never_certified(self):
        with self.assertRaisesRegex(wq.NativeQAError, "NATIVE_REPLY_TIMEOUT"):
            self.client.request("state", timeout=.2)
        self.assertEqual(1, self.client.reply_timeouts)
        self.assertEqual([], self.client.latencies_s)

    def test_lost_camera_request_retries_without_repeating_toggle(self):
        ctx = self.ctx
        class TransportBridge(Bridge):
            def __init__(bridge, clock):
                super().__init__(clock)
                bridge.channel = wq.NativeQAControl(ctx, 4242, clock=clock.monotonic, sleep=clock.sleep)
                bridge.latencies_s = bridge.channel.latencies_s
                bridge.stage_timings = bridge.channel.stage_timings
                bridge.seen, bridge.lost = {}, None
                bridge.in_request = False
                def respond():
                    path = bridge.channel.request_path
                    if not path.exists():
                        return
                    ident, command = path.read_text().split()
                    new_request = ident not in bridge.seen
                    first = bridge.seen.setdefault(ident, clock.monotonic())
                    if new_request and command == "state" and bridge.state["third_person"] and bridge.lost is None:
                        bridge.lost = ident
                    if ident == bridge.lost or clock.monotonic()-first < .1:
                        return
                    body = dict(schema="modops.qa-control.v1", pid=4242, request_id=ident,
                                command=command, **bridge.state)
                    bridge.channel.reply_for(ident).write_text(json.dumps(body), encoding="utf-8")
                clock.on_advance = respond
            @property
            def reply_timeouts(bridge): return bridge.channel.reply_timeouts
            def request(bridge, command, *, guard=None, timeout=3):
                bridge.calls.append(command)
                if command == "flames": bridge.state.update(flames_left=True, left_empty=False)
                if command == "equipment_restore": bridge.state.update(equipment_restored=True)
                bridge.in_request = True
                try:
                    return bridge.channel.request(command, guard=guard, timeout=timeout)
                finally:
                    bridge.in_request = False
            def await_state(bridge, reply, predicate, **kwargs):
                return bridge.channel.await_state(reply, predicate, **kwargs)
        original_run = wq.run_action_qa
        def run(sender, bridge, **kwargs):
            for name in ("health_check", "process_alive", "window_state"):
                original = kwargs[name]
                def checked(original=original, name=name):
                    if bridge.in_request:
                        raise AssertionError(name + " ran during native request")
                    return original()
                kwargs[name] = checked
            return original_run(sender, bridge, **kwargs)
        with mock.patch.object(wq, "run_action_qa", run):
            result, sender, bridge = ActionQAOffline().run_actions(bridge_factory=TransportBridge)
        self.assertEqual("PASS", result["status"], result)
        group = result["groups"][0]
        self.assertEqual("PASS", group["status"])
        self.assertEqual(2, sender.events.count("F"))  # one toggle each direction
        self.assertEqual(1, bridge.channel.reply_timeouts)
        self.assertTrue(any(s["result"] == "TIMEOUT" and s["request_id"] == bridge.lost
                            for s in group["state_samples"]))
        self.assertTrue(any(s["result"] == "REPLY" and s["third_person"] is True and
                            s["request_id"] != bridge.lost for s in group["state_samples"]))
        self.assertEqual([], bridge.channel.cleanup())

    def test_slow_guard_does_not_delay_fast_reply_and_reports_stages(self):
        calls = []
        def guard():
            calls.append(self.clock.monotonic())
            self.clock.sleep(2)
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 2.1 else None
        result = self.client.request("state", guard=guard)
        self.assertTrue(result["ok"])
        self.assertEqual(1, len(calls))
        self.assertLess(self.client.latencies_s[0], .2)
        stages = self.client.stage_timings[-1]
        self.assertEqual(2, stages["guard_total_s"])
        self.assertEqual("REPLY", stages["result"])
        self.assertEqual(result["request_id"], stages["request_id"])
        for key in ("write_s", "first_read_s", "reply_read_s"):
            self.assertIsNotNone(stages[key])

    def test_slow_guard_fast_reply_completes_native_prepare(self):
        sender = mock.Mock()
        sender.guard.side_effect = lambda: self.clock.sleep(2)
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 4.1 else None
        result = wq.protect_qa_player(sender, helpers.sample_frame("arrival"), None, native=self.client)
        self.assertEqual("SENT", result["status"], result)
        self.assertLess(self.client.latencies_s[-1], .2)
        self.assertEqual(2, self.client.stage_timings[-1]["guard_total_s"])

    def test_reply_is_read_after_guard_crosses_deadline(self):
        calls = []
        def guard():
            calls.append(self.clock.monotonic())
            if len(calls) == 2:
                self.clock.sleep(.1)  # Reply appears before the deadline.
                self.clock.sleep(1.9)  # Guard returns after the deadline.
        self.clock.on_advance = lambda: self.reply() if self.clock.monotonic() >= 1.1 else None
        self.assertTrue(self.client.request("state", guard=wq._native_poll_guard(guard), timeout=1.5)["ok"])
        self.assertEqual(2, len(calls))
        self.assertGreater(self.clock.monotonic(), 1.5)

    def test_last_read_after_descheduling_finds_published_reply(self):
        real_read = wq._read_native_reply
        published = []
        def read(path):
            try:
                return real_read(path)
            except FileNotFoundError:
                self.clock.sleep(.5)
                self.reply()
                published.append(self.clock.monotonic())
                self.clock.sleep(.51)
                raise
        with mock.patch.object(wq, "_read_native_reply", read):
            reply = self.client.request("state", timeout=1)
        self.assertTrue(reply["ok"])
        self.assertEqual([.5], published)
        self.assertAlmostEqual(1.01, self.clock.monotonic())
        self.assertEqual("REPLY", self.client.stage_timings[-1]["result"])

    def test_heavy_guard_runs_before_publish_not_while_pending(self):
        calls = []
        def heavy_guard():
            calls.append((self.clock.monotonic(), self.client.request_path.exists()))
            self.clock.sleep(3.594)
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 5.1 else None
        self.assertTrue(self.client.request("state", guard=heavy_guard, timeout=2)["ok"])
        self.assertEqual([(0.0, False)], calls)
        self.assertEqual("REPLY", self.client.stage_timings[-1]["result"])

    def test_run34_guard_delay_does_not_consume_native_reply_timeout(self):
        def heavy_guard():
            self.clock.sleep(3.594)
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 3.696 else None
        self.assertTrue(self.client.request("state", guard=heavy_guard, timeout=2)["ok"])
        stage = self.client.stage_timings[-1]
        self.assertEqual(3.594, stage["guard_total_s"])
        self.assertLess(stage["reply_observed_s"], .2)
        self.assertEqual("REPLY", stage["result"])

    def test_slow_guard_with_missing_reply_still_times_out(self):
        def guard():
            self.clock.sleep(2)
        with self.assertRaisesRegex(wq.NativeQAError, "NATIVE_REPLY_TIMEOUT"):
            self.client.request("state", guard=guard, timeout=3)
        self.assertEqual("TIMEOUT", self.client.stage_timings[-1]["result"])
        self.assertEqual(32, len(self.client.stage_timings[-1]["request_id"]))
        self.assertEqual(1, self.client.reply_timeouts)

    def test_slow_guard_fast_native_action_groups_pass(self):
        ctx = self.ctx
        class RealTransportBridge(Bridge):
            def __init__(bridge, clock):
                super().__init__(clock)
                bridge.channel = wq.NativeQAControl(ctx, 4242, clock=clock.monotonic, sleep=clock.sleep)
                bridge.latencies_s = bridge.channel.latencies_s
                bridge.stage_timings = bridge.channel.stage_timings
                bridge.reply_timeouts = 0
                bridge.seen = {}
                def respond():
                    path = bridge.channel.request_path
                    if not path.exists():
                        return
                    ident, command = path.read_text().split()
                    first = bridge.seen.setdefault(ident, clock.monotonic())
                    if clock.monotonic() - first >= .1:
                        body = dict(schema="modops.qa-control.v1", pid=4242,
                                    request_id=ident, command=command, **bridge.state)
                        bridge.channel.reply_for(ident).write_text(json.dumps(body), encoding="utf-8")
                clock.on_advance = respond

            def request(bridge, command, *, guard=None, timeout=3):
                bridge.calls.append(command)
                if command == "flames":
                    bridge.state.update(flames_left=True, left_empty=False)
                if command == "equipment_restore":
                    bridge.state.update(equipment_restored=True)
                def slow_guard():
                    if guard:
                        guard()
                    bridge.clock.sleep(2)
                return bridge.channel.request(command, guard=slow_guard, timeout=timeout)

        action_case = ActionQAOffline()
        result, _, bridge = action_case.run_actions(bridge_factory=RealTransportBridge, slow_health=True)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(["PASS", "PASS"], [g["status"] for g in result["groups"][:2]])
        self.assertTrue(result["within_budget"])
        self.assertGreater(result["native_latency"]["guard_components"]["health_check"]["total_s"], 0)
        self.assertTrue(result["native_latency"]["stages"])
        self.assertTrue(all(item["guard_total_s"] >= 2 for item in result["native_latency"]["stages"]))
        self.assertEqual([], bridge.channel.cleanup())

    def test_safety_transitions_during_final_replies_never_pass(self):
        original_run, original_guard = wq.run_action_qa, Sender.guard
        for stage in ("group", "restore"):
            for fault in ("focus", "process_exit", "crash", "hung"):
                with self.subTest(stage=stage, fault=fault):
                    flags = {"triggered": False, "focus": True, "alive": True,
                             "crash": False, "hung": False, "sender": None, "states": 0}
                    ctx = self.ctx
                    class TransportBridge(Bridge):
                        def __init__(bridge, clock):
                            super().__init__(clock)
                            bridge.channel = wq.NativeQAControl(ctx, 4242, clock=clock.monotonic, sleep=clock.sleep)
                            bridge.latencies_s = bridge.channel.latencies_s
                            bridge.stage_timings = bridge.channel.stage_timings
                            bridge.seen, bridge.published = {}, set()
                            def respond():
                                path = bridge.channel.request_path
                                if not path.exists():
                                    return
                                ident, command = path.read_text().split()
                                first = bridge.seen.setdefault(ident, clock.monotonic())
                                if clock.monotonic() - first < .1 or ident in bridge.published:
                                    return
                                body = dict(schema="modops.qa-control.v1", pid=4242,
                                            request_id=ident, command=command, **bridge.state)
                                bridge.channel.reply_for(ident).write_text(json.dumps(body), encoding="utf-8")
                                bridge.published.add(ident)
                                if command == "state" and flags["sender"] and flags["sender"].sent == 1:
                                    flags["states"] += 1
                                trigger = (stage == "restore" and command == "equipment_restore") or (
                                    stage == "group" and command == "state" and flags["states"] == 2)
                                if trigger and not flags["triggered"]:
                                    flags["triggered"] = True
                                    if fault == "focus": flags["focus"] = False
                                    elif fault == "process_exit": flags["alive"] = False
                                    else: flags[fault] = True
                            clock.on_advance = respond

                        def request(bridge, command, *, guard=None, timeout=3):
                            bridge.calls.append(command)
                            if command == "flames": bridge.state.update(flames_left=True, left_empty=False)
                            if command == "equipment_restore": bridge.state.update(equipment_restored=True)
                            return bridge.channel.request(command, guard=guard, timeout=timeout)

                    def focus_guard(sender):
                        flags["sender"] = sender
                        if not flags["focus"]:
                            raise wq.ForegroundLost("focus lost during reply")
                        return original_guard(sender)
                    def run(*args, **kwargs):
                        kwargs.update(health_check=lambda: flags["crash"], process_alive=lambda: flags["alive"],
                                      window_state=lambda: {"window_found": True, "hung": flags["hung"]})
                        return original_run(*args, **kwargs)
                    with mock.patch.object(Sender, "guard", focus_guard), mock.patch.object(wq, "run_action_qa", run):
                        result, _, bridge = ActionQAOffline().run_actions(bridge_factory=TransportBridge)
                    self.assertTrue(flags["triggered"], result)
                    self.assertEqual("UNVERIFIED" if fault == "focus" else "FAIL", result["status"], result)
                    self.assertEqual({"focus": "focus lost during reply", "process_exit": "GAME_HEALTH_FAILED",
                                      "crash": "GAME_HEALTH_FAILED", "hung": "ACTION_WINDOW_HUNG"}[fault],
                                     result["reason"])
                    if stage == "group":
                        self.assertNotEqual("PASS", result["groups"][0]["status"], result)
                    self.assertEqual([], bridge.channel.cleanup())

    def test_request_publish_retries_transient_sharing_failure(self):
        original = wq.atomic_replace_bytes
        attempts = []
        def publish(*args, **kwargs):
            attempts.append(1)
            if len(attempts) < 3:
                error = PermissionError("sharing conflict")
                error.winerror = 32
                raise error
            original(*args, **kwargs)
            self.clock.on_advance = self.reply
        with mock.patch.object(wq, "atomic_replace_bytes", side_effect=publish):
            result = self.client.request("state", timeout=1)
        self.assertEqual(3, len(attempts))
        self.assertTrue(result["ok"])

    def test_sprint_observation_timeout_stays_bounded_and_unverified(self):
        attempts = []
        def missing(*args, timeout, **kwargs):
            attempts.append(timeout)
            self.clock.sleep(timeout)
            raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
        with mock.patch.object(self.client, "request", side_effect=missing):
            with self.assertRaisesRegex(wq.NativeQAError, "NATIVE_STATE_UNVERIFIED"):
                self.client.await_state({}, lambda state: state.get("sprinting") is True,
                                        timeout=4.5, retry_timeouts=True)
        self.assertEqual(1, len(attempts))
        self.assertLessEqual(self.clock.monotonic(), 4.6)

    @unittest.skipUnless(os.name == "nt", "Windows file-sharing semantics")
    def test_new_reply_can_be_published_while_old_reply_reader_is_open(self):
        path = self.client.reply_path
        path.write_text("old", encoding="utf-8")
        replacement = path.with_suffix(".replacement")
        replacement.write_text("new", encoding="utf-8")
        fdopen = os.fdopen
        next_reply = self.client.reply_for("a" * 32)
        def replace_while_open(*args, **kwargs):
            os.replace(replacement, next_reply)
            return fdopen(*args, **kwargs)
        with mock.patch.object(os, "fdopen", side_effect=replace_while_open):
            self.assertEqual("old", wq._read_native_reply(path))
        self.assertEqual("new", next_reply.read_text(encoding="utf-8"))

    def test_stale_nonce_wrong_pid_and_malformed_reply_cannot_pass(self):
        for change in ({"pid": 999}, {"request_id": "a"*32}, {"ok": 1}):
            with self.subTest(change=change):
                self.client.cleanup()
                self.clock.on_advance = lambda: self.reply(**change)
                with self.assertRaises(wq.NativeQAError):
                    self.client.request("state", timeout=.2)
        self.clock.on_advance = lambda: self.client.reply_for(
            self.client.request_path.read_text().split()[0]).write_text("[]")
        with self.assertRaises(wq.NativeQAError):
            self.client.request("state", timeout=.2)

    def test_restore_verifies_original_values_and_dead_process_is_explicit(self):
        self.clock.on_advance = lambda: self.reply(restored=True, equipment_restored=True,
            protected=False, tutorials_disabled=False, original_protected=False, original_tutorials=True)
        self.client.started = True
        restored = self.client.restore(alive=lambda: True)
        self.assertEqual("VERIFIED", restored["status"])
        self.assertEqual("PROCESS_GONE", self.client.restore(alive=lambda: False)["status"])
        self.clock.on_advance = lambda: self.reply(restored=True, equipment_restored=True,
            protected=True, original_protected=False, original_tutorials=True)
        self.assertEqual("UNVERIFIED", self.client.restore(alive=lambda: True)["status"])

    def test_foreign_channel_is_preserved_without_writing(self):
        self.client.request_path.write_text("owner data")
        with self.assertRaises(wq.NativeQAError):
            self.client.request("prepare")
        self.assertEqual("owner data", self.client.request_path.read_text())

    def test_prepare_readback_required_no_console_or_toggle(self):
        sender = mock.Mock()
        bridge = Bridge(self.clock)
        result = wq.protect_qa_player(sender, helpers.sample_frame("arrival"), None, native=bridge)
        self.assertEqual("SENT", result["status"])
        self.assertEqual(["prepare"], bridge.calls)
        sender.key.assert_not_called()
        bridge.state["protected"] = False
        result = wq.protect_qa_player(sender, helpers.sample_frame("arrival"), None, native=bridge)
        self.assertEqual("REFUSED", result["status"])

    def test_enabled_logs_only_and_append_baseline_excludes_previous_errors(self):
        skse = Path(self.ctx.ini)/"SKSE"
        (skse/"skse64.log").write_text("old ERROR\n", encoding="utf-8")
        (skse/wq.COC_LOG).write_text("old ERROR\n", encoding="utf-8")
        baseline = wq.action_log_baseline(self.ctx)
        since = time.time()-1
        with (skse/"skse64.log").open("a") as stream:
            stream.write("SKSE64 runtime: initialize\nloaded correctly\n")
        with (skse/wq.COC_LOG).open("a") as stream:
            stream.write("event=QA_PREPARE_VERIFIED\n")
        result = wq.action_runtime_logs(self.ctx, since, baseline)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual("N/A", result["components"]["OpenAnimationReplacer"]["status"])
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir/"modlist.txt").write_text("+OAR\n")
        plugin = self.ctx.mo2/"mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.write_bytes(b"fixture")
        result = wq.action_runtime_logs(self.ctx, since, baseline)
        self.assertEqual("UNVERIFIED", result["status"])
        (skse/"OpenAnimationReplacer.log").write_text("new FATAL\n")
        result = wq.action_runtime_logs(self.ctx, since, baseline)
        self.assertEqual("FAIL", result["status"])

    def test_unreadable_stale_oar_baseline_is_diagnostic_when_absent_or_disabled(self):
        skse = Path(self.ctx.ini)/"SKSE"
        oar = skse/"OpenAnimationReplacer.log"
        oar.write_text("old FATAL\n", encoding="utf-8")
        os.utime(oar, (1, 1))
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir/"modlist.txt").write_text("-OAR\n")
        plugin = self.ctx.mo2/"mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
        read_bytes = Path.read_bytes
        for installed in (False, True):
            if installed:
                plugin.parent.mkdir(parents=True, exist_ok=True)
                plugin.write_bytes(b"fixture")
            for error in (PermissionError("stale OAR denied"), OSError("stale OAR I/O error")):
                with self.subTest(installed_but_disabled=installed, error=type(error).__name__):
                    (skse/"skse64.log").write_text("SKSE64 runtime: initialize\nloaded correctly\n")
                    (skse/wq.COC_LOG).write_text("event=QA_PREPARE_VERIFIED\n")
                    reads = []
                    def read(path):
                        if path == oar:
                            reads.append(path)
                            raise error
                        return read_bytes(path)
                    with mock.patch.object(Path, "read_bytes", read):
                        baseline = wq.action_log_baseline(self.ctx)
                        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
                    self.assertEqual("PASS", result["status"], result)
                    row = result["components"]["OpenAnimationReplacer"]
                    self.assertEqual("N/A", row["status"])
                    self.assertEqual("not_enabled", row["reason"])
                    self.assertEqual(str(error), row["baseline_error"]["error"])
                    self.assertEqual(type(error).__name__, row["baseline_error"]["type"])
                    self.assertEqual(str(oar), row["baseline_error"]["path"])
                    self.assertEqual([oar], reads)  # no runtime read for a non-required component
                    self.assertEqual([], result["missing"])

    def test_unreadable_required_baseline_cannot_pass_even_if_log_becomes_readable(self):
        skse = Path(self.ctx.ini)/"SKSE"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir/"modlist.txt").write_text("+OAR\n")
        plugin = self.ctx.mo2/"mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.write_bytes(b"fixture")
        filenames = {"SKSE": "skse64.log", "ModOpsQACoc": wq.COC_LOG,
                     "OpenAnimationReplacer": "OpenAnimationReplacer.log"}
        read_bytes = Path.read_bytes
        for component, filename in filenames.items():
            for stays_unreadable in (False, True):
                with self.subTest(component=component, stays_unreadable=stays_unreadable):
                    for name in filenames.values():
                        (skse/name).write_text("SKSE64 runtime: initialize\ncurrent launch ready\n", encoding="utf-8")
                    blocked = [True]
                    def read(path):
                        if path == skse/filename and blocked[0]:
                            raise PermissionError("required log denied")
                        return read_bytes(path)
                    with mock.patch.object(Path, "read_bytes", read):
                        baseline = wq.action_log_baseline(self.ctx)
                        blocked[0] = stays_unreadable
                        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
                    self.assertEqual("UNVERIFIED", result["status"], result)
                    self.assertEqual([component], result["missing"])
                    row = result["components"][component]
                    self.assertEqual("UNVERIFIED", row["status"])
                    self.assertEqual("required log denied", row["baseline_error"]["error"])
                    self.assertEqual("required log denied" if stays_unreadable else
                                     "LOG_BASELINE_UNVERIFIED", row["error"])

    def test_action_baseline_excludes_startup_errors_and_keeps_warnings_diagnostic(self):
        skse = Path(self.ctx.ini)/"SKSE"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir/"modlist.txt").write_text("+OAR\n")
        plugin = self.ctx.mo2/"mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.write_bytes(b"fixture")
        (skse/"skse64.log").write_text("SKSE64 runtime: initialize\n[E] startup error\n")
        (skse/wq.COC_LOG).write_text("event=QA_PREPARE_VERIFIED\n")
        oar = skse/"OpenAnimationReplacer.log"
        oar.write_text("old log that is rewritten at launch\n")
        oar.write_text("[03:24:08.037] [W] Failed to dispatch message to MergeMapper\n[E] startup error\n")
        baseline = wq.action_log_baseline(self.ctx)
        warning = "[03:24:08.037] [W] Failed to dispatch message to MergeMapper"
        with oar.open("a") as stream:
            stream.write(warning + "\n")
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual([warning], result["components"]["OpenAnimationReplacer"]["warnings"])
        with oar.open("a") as stream:
            stream.write("[E] action-time failure\n")
        self.assertEqual("FAIL", wq.action_runtime_logs(self.ctx, time.time()-1, baseline)["status"])
        with oar.open("a") as stream:
            stream.write("[critical] action-time critical event\n")
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(2, len(result["components"]["OpenAnimationReplacer"]["errors"]))
        oar.write_text("[E] rewritten after baseline\n")
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("UNVERIFIED", result["status"], result)
        self.assertEqual("ACTION_LOG_CHANGED_SINCE_BASELINE", result["components"]["OpenAnimationReplacer"]["error"])

    def test_action_baseline_preserves_incomplete_severity_line(self):
        skse = Path(self.ctx.ini)/"SKSE"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir/"modlist.txt").write_text("+OAR\n")
        plugin = self.ctx.mo2/"mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.write_bytes(b"fixture")
        (skse/"skse64.log").write_text("SKSE64 runtime: initialize\n[E] old error\n")
        (skse/wq.COC_LOG).write_text("event=QA_PREPARE_VERIFIED\n")
        oar = skse/"OpenAnimationReplacer.log"
        oar.write_text("[E] old complete error\n[12:00:00.001] [E]", encoding="utf-8")
        baseline = wq.action_log_baseline(self.ctx)
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("UNVERIFIED", result["status"], result)
        with oar.open("a", encoding="utf-8") as stream:
            stream.write(" animation state corrupted\n")
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("FAIL", result["status"], result)
        self.assertEqual(["[12:00:00.001] [E] animation state corrupted"],
                         result["components"]["OpenAnimationReplacer"]["errors"])

        oar.write_text("[E] old complete error\n[03:24:08.037] [W]", encoding="utf-8")
        baseline = wq.action_log_baseline(self.ctx)
        with oar.open("a", encoding="utf-8") as stream:
            stream.write(" Failed to dispatch message to MergeMapper")
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("UNVERIFIED", result["status"], result)
        with oar.open("a", encoding="utf-8") as stream:
            stream.write("\n")
        result = wq.action_runtime_logs(self.ctx, time.time()-1, baseline)
        self.assertEqual("PASS", result["status"], result)
        self.assertEqual(["[03:24:08.037] [W] Failed to dispatch message to MergeMapper"],
                         result["components"]["OpenAnimationReplacer"]["warnings"])

    def test_incomplete_error_completed_during_action_fails_action_runner(self):
        skse = Path(self.ctx.ini)/"SKSE"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir/"modlist.txt").write_text("+OAR\n")
        plugin = self.ctx.mo2/"mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.write_bytes(b"fixture")
        (skse/"skse64.log").write_text("SKSE64 runtime: initialize\n")
        (skse/wq.COC_LOG).write_text("event=QA_PREPARE_VERIFIED\n")
        oar = skse/"OpenAnimationReplacer.log"
        oar.write_bytes(b"startup complete\n[12:00:00.001] [E]")
        baseline = wq.action_log_baseline(self.ctx)
        launched = time.time()-1
        original_action, original_run = Sender.action, wq.run_action_qa
        completed = []
        def action(sender, event, ms, during=None):
            if not completed:
                with oar.open("ab") as stream:
                    stream.write(b" animation state corrupted\n")
                completed.append(event)
            return original_action(sender, event, ms, during)
        def run(*args, **kwargs):
            kwargs["logs"] = lambda: wq.action_runtime_logs(self.ctx, launched, baseline)
            return original_run(*args, **kwargs)
        with mock.patch.object(Sender, "action", action), mock.patch.object(wq, "run_action_qa", run):
            result, _, _ = ActionQAOffline().run_actions()
        self.assertTrue(completed)
        self.assertEqual("FAIL", result["status"], result)
        self.assertEqual("ACTION_RUNTIME_LOGS_FAIL", result["groups"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
