"""Offline state/transport/action regressions; never launch or inject into Skyrim."""
import json, os, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT
import modops_worldqa as wq, test_save_load_check as helpers

def ready(**changes):
    d = dict(ok=True, ready=True, protected=True, tutorials_disabled=True, bindings_standard=True, jump_input_enabled=True, sprint_input_enabled=True, ready_weapon_input_enabled=True, in_combat=False, menu_blocked=False, sword_right=True, left_empty=True, flames_left=False, first_person=True, third_person=False, weapon_drawn=False, sprinting=False, sprint_scan=0x38, blocking=False, casting_flames=False, attack_state=0, staggered=False, pitch=0., aim_known=True, aim_actor=False, equipment_restored=False, zoom_valid=True, zoom_target=1.0, zoom_current=1.0, zoom_framed_by_qa=False)
    d.update(changes)
    return d

class Bridge:
    def __init__(self, clock, *, pitch_per_pixel=.001, pitch_floor=-1.5, **initial_state):
        self.state, self.calls, self.clock = ready(**initial_state), [], clock
        self.pitch_per_pixel, self.pitch_floor, self.trace, self.latencies_s = pitch_per_pixel, pitch_floor, [], []
    def request(self, command, *, guard=None, timeout=3):
        if guard: guard()
        self.calls.append(command)
        updates = {"flames": dict(flames_left=True, left_empty=False), "equipment_restore": dict(equipment_restored=True), "camera_frame": dict(zoom_target=1.0, zoom_current=1.0, zoom_framed_by_qa=True), "camera_unframe": dict(zoom_framed_by_qa=False)}
        if command in updates: self.state.update(updates[command])
        self.trace.append((command, self.state["pitch"]))
        return dict(self.state)
    def await_state(self, reply, predicate, **kwargs):
        if not predicate(reply): raise wq.NativeQAError("NATIVE_STATE_UNVERIFIED")
        return reply

class BlockWakesBystanderBridge(Bridge):
    woke = False
    def request(self, command, **kwargs):
        if command == "combat_quiet": self.woke = self.state["in_combat"] = False
        elif self.state["blocking"]: self.woke = True
        elif self.woke: self.state["in_combat"] = True
        if command == "flames" and self.state["in_combat"]:
            self.calls.append(command)
            return dict(self.state, ok=False)
        return super().request(command, **kwargs)

class ActorInLineBridge(Bridge):
    def request(self, command, **kwargs):
        self.state["aim_actor"] = self.state["pitch"] > -1.1
        return super().request(command, **kwargs)

class PollingBridge(Bridge):
    def await_state(self, reply, predicate, **kwargs): return wq.NativeQAControl.await_state(SimpleNamespace(clock=self.clock.monotonic, sleep=self.clock.sleep, request=self.request), reply, predicate, **kwargs)

class PollingBlockWakesBridge(BlockWakesBystanderBridge, PollingBridge): pass

class LocomotionBridge(PollingBridge):
    def __init__(self, clock, **scenarios):
        super().__init__(clock)
        self.scenarios, self.phase_starts = scenarios, {}
    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if command == "state" and reply["third_person"]:
            last = self.last_input
            phase = "jump" if last == "F" else "sprint" if last == "Space" else "held" if isinstance(last, list) else None
            if phase in self.scenarios:
                now = self.clock.monotonic()
                self.scenarios[phase](now - self.phase_starts.setdefault(phase, now), reply)
                self.trace.append((phase, reply))
        return reply

class WeaponBridge(PollingBridge):
    def __init__(self, clock, **scenarios):
        super().__init__(clock)
        self.scenarios, self.phase, self.phase_starts = scenarios, None, {}
    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if reply["sprinting"]: self.phase = "draw"
        elif reply["casting_flames"]: self.phase = "sheathe"
        elif command in ("state", "draw") and self.phase in self.scenarios:
            now = self.clock.monotonic()
            del reply["ready_weapon_input_enabled"]
            reply.update(self.scenarios[self.phase](now - self.phase_starts.setdefault(self.phase, now), reply))
            self.trace.append((self.phase, reply))
        return reply

class Sender:
    def __init__(self, bridge, clock, fault="none"):
        self.bridge, self.clock, self.fault, self.sent, self.events = bridge, clock, fault, 0, []
        self.bridge.last_input = None
    def guard(self):
        if (self.fault == "focus" and self.sent) or (self.fault == "focus_after_mouse" and self.events and isinstance(self.events[-1], tuple)): raise wq.ForegroundLost("focus")
    def action(self, event, ms, during=None):
        self.guard()
        self.events.append(event)
        self.bridge.last_input = event
        self.bridge.trace.append(("input", event))
        self.sent += 1
        self.clock.sleep(ms / 1000)
        if during: during()
    def key(self, name, ms=80, *, during=None):
        s = self.bridge.state
        if name == "F":
            s["first_person"] = not s["first_person"]
            s["third_person"] = not s["first_person"]
        if name == "R" and self.fault != ("ignored_sheathe" if s["weapon_drawn"] else "ignored_draw"): s["weapon_drawn"] = not s["weapon_drawn"]
        self.action(name, ms, during)
    def sprint(self, sprint_scan, ms, *, during=None, until=None):
        chord = ["W", "LAlt" if sprint_scan == 0x38 else sprint_scan]
        def send(scan, up):
            if scan == sprint_scan:
                self.bridge.state["sprinting"] = not up and self.fault != "unconfirmed_sprint"
                if not up:
                    self.events.append(chord)
                    self.bridge.last_input = chord
                    self.bridge.trace.append(("input", chord))
        sender = wq.InputSender(4242, foreground_pid=lambda: self.guard() or 4242, send_scan=send, sleep=self.clock.sleep, clock=self.clock.monotonic, epoch=self.clock.epoch)
        try: sender.sprint(sprint_scan, ms, during=during, until=until)
        finally: self.key_events, self.sent = sender.key_events, self.sent + sender.sent
    def button(self, name, ms, *, during=None):
        s = self.bridge.state
        s["attack_state"] = 1 if name == "left" and self.fault != "unconfirmed_attack" else 0
        s["blocking"] = name == "right" and s["left_empty"] and self.fault != "unconfirmed_block"
        s["casting_flames"] = name == "right" and s["flames_left"] and self.fault != "unconfirmed_cast"
        try: self.action(name, ms, during)
        finally: s.update(attack_state=0, blocking=False, casting_flames=False)
    def mouse(self, dx, dy, steps=10):
        self.action((dx, dy), 100)
        self.bridge.state["pitch"] = max(self.bridge.pitch_floor, min(1.5, self.bridge.state["pitch"] + dy * self.bridge.pitch_per_pixel))

class ActionQAOffline(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process handle semantics")
    def test_fast_pid_probe_and_fallback_preserve_identity_and_exit_checks(self):
        Fn = type("Fn", (), {"__init__": lambda s, f: setattr(s, "f", f), "__call__": lambda s, *a: s.f(*a)})
        for name, statuses, open_ok, query_ok, fallback, expected in (("SkyrimSE.exe", [0x102, 0x102], True, True, set(), True), ("other.exe", [0x102, 0x102], True, True, {42}, False), ("SkyrimSE.exe", [0], True, True, {42}, False), ("SkyrimSE.exe", [0x102, 0], True, True, {42}, False), ("", [], False, True, {42}, True), ("", [0x102], True, False, set(), False)):
            vals = iter(statuses)
            kernel = SimpleNamespace(OpenProcess=Fn(lambda *_: 42 if open_ok else 0), WaitForSingleObject=Fn(lambda *_: next(vals)), QueryFullProcessImageNameW=Fn(lambda _h, _f, out, _s, n=name, q=query_ok: (setattr(out, "value", "C:\\Games\\" + n) if q else None, q)[1]), CloseHandle=Fn(lambda *_: True))
            with self.subTest(name=name, statuses=statuses), mock.patch.object(wq.ctypes, "WinDLL", return_value=kernel): self.assertEqual(expected, wq._skyrim_pid_alive(42, lambda: fallback))
    def run_actions(self, fault="none", *, bridge_factory=None, slow_health=False, logs=None):
        clock, n = helpers.FakeClock(), [0]
        bridge = bridge_factory(clock) if bridge_factory else Bridge(clock)
        sender = Sender(bridge, clock, fault)
        if fault in ("combat", "actor_target"): bridge.state["in_combat" if fault == "combat" else "aim_actor"] = True
        if fault == "nonstandard_keys": bridge.state["bindings_standard"] = False
        def capture(label):
            n[0] += 1
            frame = helpers.sample_frame(label)
            if fault == "unreadable" and n[0] > 1: return {"error": "missing"}
            if fault != "static": frame["image"]["grid"] = [v + n[0] for v in frame["image"]["grid"]]
            if fault == "deadline" and n[0] > 1: clock.sleep(wq.ACTION_QA_BUDGET_S + 1)
            return frame
        return wq.run_action_qa(sender, bridge, capture=capture, health_check=lambda: (clock.sleep(2) if slow_health else None, fault == "crash" and sender.sent > 0)[1], process_alive=lambda: True, window_state=lambda: {"window_found": fault != "unknown_window", "hung": fault == "hung"}, logs=logs or (lambda: {"status": "FAIL" if fault == "log_error" else "UNVERIFIED" if fault == "missing_log" else "PASS"}), clock=clock.monotonic, sleep=clock.sleep), sender, bridge
    def run_locomotion(self, fault="none", *, logs=None, **scenarios): return self.run_actions(fault, logs=logs, bridge_factory=lambda clock: LocomotionBridge(clock, **scenarios))
    def predrawn_run(self, drawn_for_count):
        holder = []
        return self.run_actions(bridge_factory=lambda clock: (holder.append(WeaponBridge(clock, draw=lambda age, reply: (lambda v: {"ready_weapon_input_enabled": v[1] if isinstance(v, tuple) else True, "weapon_drawn": v[0] if isinstance(v, tuple) else v})(drawn_for_count(sum(1 for k, s in holder[0].trace if (k, s) == ("input", "R")))))), holder[-1])[1])
    def test_locomotion_permissions_budgets_and_fixtures(self):
        result, sender, bridge = self.run_locomotion(jump=lambda a, r: r.update(jump_input_enabled=a >= 1, sprint_input_enabled=True, ready_weapon_input_enabled=False), sprint=lambda a, r: r.update(jump_input_enabled=False, sprint_input_enabled=a >= 3, ready_weapon_input_enabled=False, sprint_scan=0x2A if a >= 3 else 0x38))
        timing, chord = result["groups"][1]["input"][-1], ["W", 0x2A]
        self.assertTrue((result["status"], timing["forward_lead_ms"], timing["hold_ms"], sender.events[:3], sender.events.count("Space"), [e for e in sender.events if isinstance(e, list)], result["groups"][1]["during"]["sprinting"]) == ("PASS", 300, 2000, ["F", "Space", chord], 1, [chord], True) and result["limit_s"] <= 300 and timing["observe_limit_ms"] <= 9500)
        for phase, flag, event in (("jump", "jump_input_enabled", "Space"), ("sprint", "sprint_input_enabled", chord)):
            before = [s for kind, s in bridge.trace[:bridge.trace.index(("input", event))] if kind == phase]
            self.assertEqual((False, True, False), (before[0][flag], before[-1][flag], before[-1]["ready_weapon_input_enabled"]))
        for phase, field, allowed in (("jump", "jump_input_enabled", ["F"]), ("sprint", "sprint_input_enabled", ["F", "Space"])):
            for mask in ({}, {field: False}, {field: None}, {field: 1}, {field: "true"}):
                with self.subTest(phase=phase, mask=mask):
                    res, snd, br = self.run_locomotion(**{phase: lambda a, r, f=field, m=mask: (r.pop(f, None), r.update(m))})
                    self.assertTrue((res["status"], res["failed_group"], snd.events) == ("UNVERIFIED", "jump_sprint", allowed) and res["elapsed_s"] - br.phase_starts[phase] <= 9.85, res.get("reason"))
            with self.subTest(budget_phase=phase), mock.patch.object(wq, "ACTION_QA_BUDGET_S", 4):
                res, snd, _ = self.run_locomotion(**{phase: lambda a, r, field=field: r.update({field: a >= 6})})
                self.assertTrue((res["status"], res["failed_group"], snd.events) == ("UNVERIFIED", "jump_sprint", allowed) and res["elapsed_s"] <= 4.15, res.get("reason"))
            with self.subTest(unsafe_phase=phase):
                interrupted = [False]
                res, snd, br = self.run_locomotion(**{phase: lambda age, r, f=field, i=interrupted: (r.__setitem__(f, i[0]), (r.__setitem__("menu_blocked", True), i.__setitem__(0, True)) if age >= .3 and not i[0] else None)})
                self.assertEqual(("UNVERIFIED", "jump_sprint", allowed, True, True), (res["status"], res["failed_group"], snd.events, interrupted[0], [s for k, s in br.trace if k == phase][-1]["menu_blocked"]), res.get("reason"))
        res, snd, _ = self.run_locomotion(jump=lambda a, r: r.update(jump_input_enabled=a >= 4), sprint=lambda a, r: r.update(sprint_input_enabled=a >= 7))
        self.assertTrue((res["status"], res["failed_group"], snd.events) == ("UNVERIFIED", "jump_sprint", ["F", "Space"]) and res["groups"][-1]["ended_s"] - res["groups"][-1]["started_s"] <= 10.8)
        orig = LocomotionBridge.request
        for label, sleep_s, jump_at, exp in (("slow", 3, 8, ("UNVERIFIED", None, ["F", "Space"])), ("late", .45, 8.7, ("UNVERIFIED", "SPRINT_OBSERVATION_DEADLINE", ["F", "Space", ["W", "LAlt"]]))):
            seen = []
            with mock.patch.object(LocomotionBridge, "request", lambda br, cmd, _lbl=label, _s=sleep_s, _seen=seen, **kw: ((_seen.append(kw["timeout"]), br.clock.sleep(_s)) if cmd == "state" and ((br.last_input == "Space") if _lbl == "slow" else br.state["sprinting"]) and not _seen else None, orig(br, cmd, **kw))[1]): res, snd, _ = self.run_locomotion(jump=lambda a, r, ja=jump_at: r.update(jump_input_enabled=a >= ja))
            self.assertTrue((res["status"], snd.events, len(seen)) == (exp[0], exp[2], 1) and seen[0] < (3 if label == "slow" else .41))
            if exp[1]: self.assertEqual(exp[1], res["reason"])
            if label == "late": self.assertGreater(res["groups"][-1]["input"][-1]["observe_limit_ms"], 450)
        lines = []
        res, snd, _ = self.run_locomotion("unconfirmed_sprint", jump=lambda a, r: r.update(jump_input_enabled=a >= 2), sprint=lambda a, r: r.update(sprint_input_enabled=a >= 2), held=lambda age, r: (r.__setitem__("running", True), lines.append("event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[] value=1 held_duration=0") if not lines else None, lines.append("event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[Sprint] value=1 held_duration=3") if age >= 3 and len(lines) == 1 else None, r.__setitem__("sprinting", 1) if age >= 3.5 else None), logs=lambda: {"status": "PASS", "input_trace": {"lines": list(lines)}})
        row = res["groups"][-1]
        self.assertTrue((res["status"], res["failed_group"], snd.events, row["failing_criterion"], len(row["runtime_logs"]["input_trace"]["lines"])) == ("UNVERIFIED", "jump_sprint", ["F", "Space", ["W", "LAlt"]], "sprinting_true", 2) and any(s["running"] is True and s["sprinting"] is False for s in row["state_samples"]) and not any(s["sprinting"] is True for s in row["state_samples"]) and row["ended_s"] - row["started_s"] <= 10.8)
        for case in json.loads((ROOT / "tests/fixtures/action_qa/cases.json").read_text())["cases"]:
            with self.subTest(fault=case["fault"]):
                res, _, _ = self.run_actions(case["fault"])
                self.assertEqual((case["status"], "REVIEW_REQUIRED"), (res["status"], res["animation_review"]), res.get("reason"))
                if case["fault"] != "deadline": self.assertLess(res["elapsed_s"], 90)
    def test_sprint_timeouts_bindings_and_keys(self):
        orig = Bridge.request
        for persistent in (False, True):
            missed = []
            def req(br, cmd, *, guard=None, timeout=3, persistent=persistent, missed=missed):
                if cmd == "state" and br.state["sprinting"] and (persistent or not missed):
                    missed.append(timeout)
                    br.clock.sleep(timeout)
                    raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
                return orig(br, cmd, guard=guard, timeout=timeout)
            with mock.patch.object(Bridge, "request", req), mock.patch.object(Bridge, "await_state", PollingBridge.await_state): res, snd, _ = self.run_actions()
            self.assertEqual(("UNVERIFIED", "NATIVE_STATE_UNVERIFIED", 2, 1) if persistent else ("PASS", [wq.NATIVE_REQUEST_TIMEOUT_S], 1, True), (res["status"], res["reason"], len(missed), snd.events.count(["W", "LAlt"])) if persistent else (res["status"], missed, snd.events.count(["W", "LAlt"]), res["groups"][1]["during"]["sprinting"]))
        for seconds in (3.0, 5.0):
            with self.subTest(seconds=seconds), mock.patch.object(Bridge, "request", lambda br, cmd, *, guard=None, timeout=3, sec=seconds: (self.assertGreaterEqual(round(timeout * 1e9), round(sec * 1e9)), br.clock.sleep(min(sec, timeout)), br.latencies_s.append(sec), orig(br, cmd, guard=guard, timeout=timeout))[3]):
                res, _, _ = self.run_actions()
                self.assertTrue((res["status"], res["native_latency"]["max_s"], res["native_latency"]["p50_s"], res["groups"][1]["during"]["sprinting"]) == ("PASS", seconds, seconds, True) and res["elapsed_s"] > 70 and res["native_latency"]["count"] >= 30)
        orig_run, checks = wq.run_action_qa, []
        with mock.patch.object(wq, "run_action_qa", lambda s, b, **kw: orig_run(s, b, **{**kw, "health_check": lambda: (checks.append(("health", b.state["sprinting"])), b.clock.sleep(4.2), False)[2], "process_alive": lambda: (checks.append(("alive", b.state["sprinting"])), b.clock.sleep(1.5), True)[2]})): res, _, _ = self.run_actions()
        self.assertTrue(res["status"] == "PASS" and any(s["sprinting"] is True for s in res["groups"][1]["state_samples"]) and checks and res["within_budget"] and not any(h for _, h in checks))
        tid, rid = "a" * 32, "b" * 32
        def nonce_req(br, cmd, *, guard=None, timeout=3):
            if not hasattr(br, "stage_timings"): br.stage_timings = []
            if cmd == "state" and br.state["sprinting"] and not getattr(br, "missed", False):
                br.missed, start = True, br.clock.monotonic()
                br.clock.sleep(timeout)
                br.stage_timings.append({"command": cmd, "request_id": tid, "result": "TIMEOUT", "started_monotonic_s": start, "elapsed_s": timeout})
                raise wq.NativeQAError("NATIVE_REPLY_TIMEOUT")
            return dict(orig(br, cmd, guard=guard, timeout=timeout), request_id=rid, command=cmd)
        with mock.patch.object(Bridge, "request", nonce_req), mock.patch.object(Bridge, "await_state", PollingBridge.await_state): res, _, _ = self.run_actions()
        samples = res["groups"][1]["state_samples"]
        self.assertTrue((res["status"], sorted(s["t_s"] for s in samples)) == ("PASS", [s["t_s"] for s in samples]) and any(s["result"] == "TIMEOUT" and s["request_id"] == tid for s in samples) and any(s["sprinting"] is True and s["request_id"] == rid for s in samples) and all("t_s" in s and "airborne" in s and "position" in s for s in samples))
        res, _, _ = self.run_actions("unconfirmed_sprint")
        self.assertTrue((res["status"], res["groups"][1]["failing_criterion"], [e["direction"] for e in res["groups"][1]["key_events"]]) == ("UNVERIFIED", "sprinting_true", ["down", "down", "up", "up"]) and any(s["sprinting"] is False for s in res["groups"][1]["state_samples"]))
        for scan in (0x38, 0x2A):
            res, snd, _ = self.run_actions(bridge_factory=lambda c, scan=scan: Bridge(c, sprint_scan=scan))
            row = res["groups"][1]
            self.assertTrue((res["status"], row["input"][-1]["sprint_scan"]) == ("PASS", scan) and (["W", "LAlt"] if scan == 0x38 else ["W", scan]) in snd.events and any(s["sprinting"] is True and s["sprint_scan"] == scan for s in row["state_samples"]))
        for scan in (None, True, 0, 0xFF, 0xFFFFFFFF, 0x11, 0x39):
            res, snd, _ = self.run_actions(bridge_factory=lambda c, scan=scan: Bridge(c, sprint_scan=scan))
            self.assertTrue((res["status"], res["reason"]) == ("UNVERIFIED", "SPRINT_BINDING_UNVERIFIED") and not any(isinstance(e, list) for e in snd.events))
        clock, events, held = helpers.FakeClock(), [], set()
        snd = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=lambda sc, up: (events.append((sc, up, clock.monotonic())), held.discard(sc) if up else held.add(sc)), sleep=clock.sleep, clock=clock.monotonic, epoch=clock.epoch)
        snd.sprint(0x2A, 2000, during=lambda: (self.assertEqual({0x11, 0x2A}, held), events.append(("observe", False, clock.monotonic())), clock.sleep(9.5)))
        self.assertTrue((events[0][:2], events[1][:2], events[2][0], [e[:2] for e in events[-2:]], bool(held), [e["direction"] for e in snd.key_events]) == ((0x11, False), (0x2A, False), "observe", [(0x2A, True), (0x11, True)], False, ["down", "down", "up", "up"]) and events[1][2] - events[0][2] >= .3 and snd.key_events[2]["monotonic_s"] - snd.key_events[1]["monotonic_s"] > 9.5 and all(e["result"] == "SENT" and "epoch_s" in e for e in snd.key_events))
        for remaining, expected in ((.2, []), (.4, [(0x11, False), (0x11, True)])):
            c2, edges = helpers.FakeClock(), []
            s2 = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=lambda sc, up: edges.append((sc, up)), sleep=lambda s: c2.sleep(s + .2), clock=c2.monotonic, epoch=c2.epoch)
            with self.assertRaisesRegex(wq.ActionQAError, "SPRINT_OBSERVATION_DEADLINE"): s2.sprint(0x38, 2000, until=c2.monotonic() + remaining)
            self.assertEqual(expected, edges)
        ev_err = []
        s3 = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=lambda sc, up: (ev_err.append((sc, up)), (_ for _ in ()).throw(OSError("injection rejected")) if sc == 0x38 and not up else None), sleep=lambda _: None)
        with self.assertRaisesRegex(OSError, "injection rejected"): s3.sprint(0x38, 2000, during=lambda: None)
        self.assertEqual(([(0x11, False), (0x38, False), (0x38, True), (0x11, True)], ["SENT", "ERROR", "SENT", "SENT"]), (ev_err, [e["result"] for e in s3.key_events]))
        res, _, _ = self.run_actions()
        grp = res["groups"][1]
        smp = next(s for s in grp["state_samples"] if s["sprinting"] is True)
        self.assertTrue((res["status"], [e["direction"] for e in grp["key_events"]], grp["key_events_dropped"]) == ("PASS", ["down", "down", "up", "up"], 0) and grp["key_events"][1]["t_s"] <= smp["t_s"] <= grp["key_events"][2]["t_s"])
        res, _, _ = self.run_actions(bridge_factory=lambda c: Bridge(c, stamina_valid=True, stamina_current=73.0, stamina_max=100.0, moving_forward=True, walking=False, sneaking=False, swimming=False, sitting=False, staggered=False, control_map_present=True, movement_controls_enabled=True))
        s = next(x for x in res["groups"][1]["state_samples"] if x["sprinting"] is True)
        self.assertTrue((res["status"], s["stamina_current"], s["stamina_max"], s["movement_controls_disabled"], s["stamina_depleted"]) == ("PASS", 73.0, 100.0, False, False) and s["stamina_valid"] and s["movement_controls_enabled"] and s["moving_forward"])
        res, _, _ = self.run_actions(bridge_factory=lambda c: Bridge(c, stamina_valid=False, stamina_current=0.0, control_map_present=False, movement_controls_enabled=False))
        s = next(x for x in res["groups"][1]["state_samples"] if x["sprinting"] is True)
        self.assertEqual((None, None), (s["movement_controls_disabled"], s["stamina_depleted"]))
    @unittest.skipUnless(os.name == "nt", "Windows SendInput structure")
    def test_failed_sendinput_is_not_silently_accepted(self):
        lib = mock.Mock()
        lib.SendInput.return_value = 0
        with mock.patch.object(wq.ctypes, "WinDLL", return_value=lib), self.assertRaisesRegex(OSError, "SendInput scan code failed"): wq._send_scan(0x38, False)
        ev = lib.SendInput.call_args.args
        self.assertEqual((1, (0, 0x38, 0x8)), (ev[0], (ev[1]._obj.ki.wVk, ev[1]._obj.ki.wScan, ev[1]._obj.ki.dwFlags)))
    def test_health_combat_and_action_order(self):
        orig_run, orig_req, snaps = wq.run_action_qa, Bridge.request, []
        dup = lambda: (_ for _ in ()).throw(AssertionError("separate process/health enumeration"))
        with mock.patch.object(wq, "run_action_qa", lambda s, b, **kw: orig_run(s, b, **{**kw, "health_and_process": lambda: (snaps.append({4242}), (False, 4242 in snaps[-1]))[1], "health_check": dup, "process_alive": dup})): res, _, _ = self.run_actions()
        self.assertEqual(("PASS", len(snaps)), (res["status"], res["native_latency"]["guard_components"]["health_and_process"]["count"]))
        with mock.patch.object(wq, "run_action_qa", lambda s, b, **kw: orig_run(s, b, **{**kw, "health_and_process": lambda: (False, not b.state.get("exit_after_health", False))})), \
             mock.patch.object(Bridge, "request", lambda br, cmd, **kw: (reply := orig_req(br, cmd, **kw), br.state.__setitem__("exit_after_health", True) if cmd == "equipment_restore" else None, reply)[2]): res, _, _ = self.run_actions()
        self.assertEqual(("FAIL", "GAME_HEALTH_FAILED"), (res["status"], res["reason"]))
        for bf, check_idx in ((BlockWakesBystanderBridge, True), (PollingBlockWakesBridge, False)):
            res, _, br = self.run_actions(bridge_factory=bf)
            self.assertTrue(res["status"] == "PASS" and "combat_quiet" in br.calls and (not check_idx or br.calls.index("combat_quiet") < len(br.calls) - 1 - br.calls[::-1].index("flames")))
        res, _, br = self.run_actions()
        groups = res["groups"]
        self.assertTrue((res["status"], [r["name"] for r in groups], len(res["frame_sequence"]), br.calls[-1], res["claim"], groups[-1]["after"]["weapon_drawn"]) == ("PASS", ["third_person", "jump_sprint", "draw_sword", "light_attacks", "power_attack", "block", "flames", "sheathe_first_person"], 9, "equipment_restore", "exercised_actions_observed_stability", False) and groups[5]["during"]["left_empty"] and groups[5]["during"]["blocking"] and groups[6]["during"]["casting_flames"] and groups[-1]["after"]["first_person"] and all((r["aim_mode"], r["aim"]["aim_actor"], r["camera_during"]["third_person"]) == ("level_clear", False, True) and r["aim"]["pitch"] > -1.1 and abs(r["camera_during"]["pitch"] - r["camera_during"]["target_pitch"]) <= .35 for r in groups[3:7]))
    def test_weapon_transitions_and_predrawn(self):
        masked = {"ready_weapon_input_enabled": False}
        delayed = lambda init: (lambda age, _: init if age < .75 else {"ready_weapon_input_enabled": True})
        for draw, sheathe in ((masked, {}), ({}, masked)):
            res, snd, br = self.run_actions(bridge_factory=lambda c, d=draw, s=sheathe: WeaponBridge(c, draw=delayed(d), sheathe=delayed(s)))
            toggles = [i for i, e in enumerate(br.trace) if e == ("input", "R")]
            self.assertEqual(("PASS", 2), (res["status"], len(toggles)), snd.events)
            for i, phase, source in zip(toggles, ("draw", "sheathe"), (False, True)):
                before = [s for kind, s in br.trace[:i] if kind == phase]
                self.assertTrue(any(s.get("ready_weapon_input_enabled") is not True for s in before) and (before[-1].get("ready_weapon_input_enabled"), before[-1]["weapon_drawn"]) == (True, source))
        for mask in ({}, {"ready_weapon_input_enabled": False}, {"ready_weapon_input_enabled": None}, {"ready_weapon_input_enabled": 1}, {"ready_weapon_input_enabled": "true"}):
            res, snd, _ = self.run_actions(bridge_factory=lambda c, m=mask: WeaponBridge(c, draw=lambda a, r: m))
            self.assertTrue((res["status"], res["failed_group"]) == ("UNVERIFIED", "draw_sword") and "R" not in snd.events and res["elapsed_s"] - res["groups"][-1]["started_s"] <= 12.15)
        for phase, group, count in (("draw", "draw_sword", 1), ("sheathe", "sheathe_first_person", 3)):  # C15: sheathe retries an ignored R inside the same 12 s deadline
            res, snd, _ = self.run_actions("ignored_" + phase, bridge_factory=lambda c, ph=phase: WeaponBridge(c, **{ph: lambda a, _: {"ready_weapon_input_enabled": a >= 5}}))
            self.assertTrue((res["status"], res["failed_group"], snd.events.count("R"), snd.events[-1]) == ("UNVERIFIED", group, count, "R") and res["elapsed_s"] - res["groups"][-1]["started_s"] <= 12.15)
        with mock.patch.object(wq, "ACTION_QA_BUDGET_S", 8): res, snd, _ = self.run_actions(bridge_factory=lambda c: WeaponBridge(c, draw=lambda a, r: {"ready_weapon_input_enabled": a >= 6}))
        self.assertTrue((res["status"], res["failed_group"]) == ("UNVERIFIED", "draw_sword") and "R" not in snd.events and res["elapsed_s"] <= 8.15)
        for phase, group, count, invalid in (("draw", "draw_sword", 0, {"weapon_drawn": None}), ("draw", "draw_sword", 0, {"left_empty": False}), ("sheathe", "sheathe_first_person", 1, {"weapon_drawn": False}), ("sheathe", "sheathe_first_person", 1, {"sword_right": False}), ("sheathe", "sheathe_first_person", 1, {"flames_left": False})):
            res, snd, _ = self.run_actions(bridge_factory=lambda c, ph=phase, inv=invalid: WeaponBridge(c, **{ph: lambda age, _: {"ready_weapon_input_enabled": False} if age < .25 else dict(inv, ready_weapon_input_enabled=True)}))
            self.assertEqual(("UNVERIFIED", group, count), (res["status"], res["failed_group"], snd.events.count("R")))
        res, _, _ = self.predrawn_run(lambda n: n != 1)
        g = res["groups"][2]
        self.assertEqual(("PASS", "draw_sword", 2, {"t_s", "request_id"}, True), (res["status"], g["name"], sum(1 for i in g["input"] if i.get("key") == "R"), set(g["predrawn"]), g["after"]["weapon_drawn"]))
        seen = {"after_r": 0}
        res, snd, _ = self.predrawn_run(lambda n: True if n == 0 else (seen.__setitem__("after_r", seen["after_r"] + 1), (False, False) if seen["after_r"] == 1 else (True, True))[1])
        self.assertEqual(("UNVERIFIED", "draw_sword", "WEAPON_TOGGLE_SOURCE_UNVERIFIED", 1), (res["status"], res["failed_group"], res["groups"][-1]["reason"], snd.events.count("R")))
        res, snd, _ = self.predrawn_run(lambda n: True)
        self.assertEqual(("UNVERIFIED", "draw_sword", 1), (res["status"], res["failed_group"], snd.events.count("R")))
        res, _, _ = self.run_actions()
        self.assertTrue((res["status"], sum(1 for i in res["groups"][2]["input"] if i.get("key") == "R")) == ("PASS", 1) and "predrawn" not in res["groups"][2])
        res, snd, _ = self.run_actions(bridge_factory=lambda c: WeaponBridge(c, sheathe=lambda a, r: {"weapon_drawn": False, "ready_weapon_input_enabled": True}))
        self.assertTrue((res["status"], res["failed_group"], res["groups"][-1].get("weapon_state_at_start"), snd.events.count("R")) == ("UNVERIFIED", "sheathe_first_person", "sheathed", 4) and res["groups"][-1]["reason"] != "WEAPON_TOGGLE_SOURCE_UNVERIFIED")
        Responsive = type("Responsive", (WeaponBridge,), {"request": lambda self, cmd, **kw: (reply := WeaponBridge.request(self, cmd, **kw), self.state.__setitem__("weapon_drawn", False) if reply["casting_flames"] else None, reply)[2]})
        res, snd, _ = self.run_actions(bridge_factory=Responsive)
        self.assertEqual(("sheathe_first_person", "sheathed", 2), (res["groups"][-1]["name"], res["groups"][-1].get("weapon_state_at_start"), snd.events.count("R") - 1))
        for after_toggle in (False, True):
            was_unsafe = [False]
            def interrupted(age, reply, at=after_toggle, wu=was_unsafe):
                if at and not reply["weapon_drawn"]: return {"ready_weapon_input_enabled": True}
                if not at and age < .25: return {"ready_weapon_input_enabled": False}
                if not wu[0]:
                    wu[0] = True
                    return {"menu_blocked": True, "weapon_drawn": False, "ready_weapon_input_enabled": False}
                return {"ready_weapon_input_enabled": True}
            res, snd, br = self.run_actions(bridge_factory=lambda c, fn=interrupted: WeaponBridge(c, draw=fn))
            blocked = next(i for i, (kind, s) in enumerate(br.trace) if kind == "draw" and s["menu_blocked"])
            self.assertTrue((res["status"], res["failed_group"], snd.events.count("R")) == ("UNVERIFIED", "draw_sword", int(after_toggle)) and not any(kind == "input" for kind, _ in br.trace[blocked + 1:]))
    def test_camera_and_aim_controls(self):
        res, snd, _ = self.run_actions(bridge_factory=lambda c: Bridge(c, first_person=False, third_person=True))
        g0 = res["groups"][0]
        self.assertTrue((res["status"], g0["input"], g0["inputs_sent"], snd.events.count("F"), g0["after"]["third_person"]) == ("PASS", [], 0, 1, True) and all("first_person" in s and "third_person" in s for s in g0["state_samples"]))
        res, snd, _ = self.run_actions("static", bridge_factory=lambda c: Bridge(c, first_person=False, third_person=True))
        self.assertTrue((res["status"], res["reason"]) == ("UNVERIFIED", "ACTION_FRAME_UNCHANGED") and "F" not in snd.events)
        UnknownCamera = type("UnknownCamera", (Bridge,), {"request": lambda self, cmd, **kw: (r := Bridge.request(self, cmd, **kw), r.update(first_person=False, third_person=False) if len(self.calls) == 2 else None, r)[2]})
        res, snd, _ = self.run_actions(bridge_factory=UnknownCamera)
        self.assertTrue((res["status"], res["reason"]) == ("UNVERIFIED", "CAMERA_STATE_UNVERIFIED") and "F" not in snd.events)
        orig_key = Sender.key
        with mock.patch.object(Sender, "key", lambda s, n, ms=80, *, during=None: s.action(n, ms, during) if n == "F" else orig_key(s, n, ms, during=during)): res, snd, _ = self.run_actions()
        self.assertEqual(("UNVERIFIED", 2, "third_person_true"), (res["status"], snd.events.count("F"), res["groups"][0]["failing_criterion"]))
        holder, at_press = [], []
        class LoadingBridge(PollingBridge):
            loading = 0
            def request(self, cmd, **kw):
                if cmd == "state" and not self.calls.count("state"): self.loading = 25
                if cmd == "state" and self.loading:
                    self.loading -= 1
                    self.state.update(jump_input_enabled=False, ready_weapon_input_enabled=False)
                elif cmd == "state": self.state.update(jump_input_enabled=True, ready_weapon_input_enabled=True)
                return super().request(cmd, **kw)
        with mock.patch.object(Sender, "key", lambda s, n, ms=80, *, during=None: (at_press.append(holder[0].state["jump_input_enabled"]) if n == "F" else None, orig_key(s, n, ms, during=during))[1]): res, _, _ = self.run_actions(bridge_factory=lambda c: (holder.append(LoadingBridge(c)) or holder[0]))
        self.assertTrue(res["status"] == "PASS" and at_press and all(at_press))
        class OutageBridge(PollingBridge):
            loading = 0
            def request(self, cmd, **kw):
                if cmd == "state" and not self.calls.count("state"): self.loading = 8
                if cmd == "state" and self.loading:
                    self.loading -= 1
                    self.state.update(jump_input_enabled=False)
                    if not self.loading: self.state.update(jump_input_enabled=True, first_person=False, third_person=True)
                return super().request(cmd, **kw)
        res, snd, _ = self.run_actions(bridge_factory=OutageBridge)
        self.assertEqual(("PASS", 1), (res["status"], snd.events.count("F")))
        res, snd, _ = self.run_actions(bridge_factory=type("StuckBridge", (PollingBridge,), {"request": lambda self, cmd, **kw: (self.state.update(ready_weapon_input_enabled=False), PollingBridge.request(self, cmd, **kw))[1]}))
        self.assertTrue(res["status"] == "UNVERIFIED" and "F" not in snd.events)
        ignored = []
        with mock.patch.object(Sender, "key", lambda s, n, ms=80, *, during=None: (ignored.append(True), s.action(n, ms, during))[1] if n == "F" and not ignored else orig_key(s, n, ms, during=during)), mock.patch.object(Bridge, "await_state", PollingBridge.await_state): res, snd, _ = self.run_actions()
        self.assertTrue((res["status"], snd.events.count("F")) == ("PASS", 3) and "failing_criterion" not in res["groups"][0] and any(s["third_person"] is False for s in res["groups"][0]["state_samples"]) and any(s["third_person"] is True for s in res["groups"][0]["state_samples"]))
        res, snd, _ = self.run_actions()
        self.assertTrue((res["status"], len(res["frame_sequence"])) == ("PASS", 9) and not any(isinstance(e, tuple) for e in snd.events) and all((g["name"] == "sheathe_first_person" or (g.get("camera_level") is not None and g["camera_level"]["third_person"] is True and abs(g["camera_level"]["pitch"] - g["camera_level"]["target_pitch"]) <= .13)) and (g["name"] not in ("light_attacks", "power_attack", "block", "flames") or (g["aim_mode"] == "level_clear" and g["screenshot"] is not None)) for g in res["groups"]))
        start, step = .1984052, 1.1999999
        for orientation, expected_pitches in ((1, [-1.0015947, -1.5]), (-1, [1.3984051, start, -1.0015947, -1.5])):
            res, _, br = self.run_actions(bridge_factory=lambda c, o=orientation: ActorInLineBridge(c, pitch=start, pitch_per_pixel=o * step / 1600))
            light = next(g for g in res["groups"] if g["name"] == "light_attacks")
            before = br.trace[:br.trace.index(("input", "left"))]
            moves = [i for i, (k, e) in enumerate(before) if k == "input" and isinstance(e, tuple)]
            self.assertEqual(("PASS", len(expected_pitches), ("state", start), (before[-1][1], True, False)), (light["status"], len(moves), before[moves[0] - 1], (light["aim"]["pitch"], light["aim"]["aim_known"], light["aim"]["aim_actor"])))
            for i, exp in zip(moves, expected_pitches):
                self.assertEqual("state", before[i + 1][0])
                self.assertAlmostEqual(exp, before[i + 1][1])
        res, _, _ = self.run_actions(bridge_factory=type("Drift", (Bridge,), {"request": lambda self, cmd, **kw: (self.state.__setitem__("pitch", 1.2) if self.state["attack_state"] > 0 else None, Bridge.request(self, cmd, **kw))[1]}))
        self.assertEqual(("UNVERIFIED", "CAMERA_NOT_LEVEL_DURING_ACTION", "light_attacks"), (res["status"], res["reason"], res["failed_group"]))
        res, snd, _ = self.run_actions(bridge_factory=lambda c: Bridge(c, pitch=-1.1))
        self.assertTrue(res["status"] == "PASS" and "left" in snd.events and not any(isinstance(e, tuple) for e in snd.events))
        for opts in ({"pitch_floor": -1.09, "aim_actor": True}, {"pitch": -1.2, "aim_known": False}):
            res, snd, br = self.run_actions(bridge_factory=lambda c, opts=opts: Bridge(c, **opts))
            self.assertTrue((res["status"], res["failed_group"], res["reason"]) == ("UNVERIFIED", "light_attacks", "AIM_AWAY_FROM_NPCS_UNVERIFIED") and len([e for e in snd.events if isinstance(e, tuple)]) <= 4 and "left" not in snd.events and "right" not in snd.events)
            if "pitch_floor" in opts: self.assertIn(("state", opts["pitch_floor"]), br.trace)
        res, snd, br = self.run_actions("focus_after_mouse", bridge_factory=ActorInLineBridge)
        self.assertTrue((res["status"], res["failed_group"], res["reason"]) == ("UNVERIFIED", "light_attacks", "focus") and br.state["pitch"] <= -1.1 and "left" not in snd.events and "right" not in snd.events)
        for fault in ("actor_target", "combat"):
            res, snd, _ = self.run_actions(fault)
            self.assertTrue(res["status"] != "PASS" and "left" not in snd.events and "right" not in snd.events)
        for exc in (wq.ForegroundLost("lost"), KeyboardInterrupt()):
            sent, front = [], [4242]
            s = wq.InputSender(4242, foreground_pid=lambda front=front: front[0], send_button=lambda n, up, sent=sent: sent.append((n, up)), sleep=lambda _, exc=exc, front=front: (front.__setitem__(0, 999), (_ for _ in ()).throw(exc) if isinstance(exc, KeyboardInterrupt) else None))
            with self.assertRaises(type(exc)): s.button("right", 1000)
            self.assertEqual([("right", False), ("right", True)], sent)
        sent2 = []
        with self.assertRaises(wq.ForegroundLost): wq.InputSender(4242, foreground_pid=lambda: 999, send_button=lambda *a: sent2.append(a)).button("left")
        self.assertEqual([], sent2)
    def test_block_retries_once_when_first_hold_drops(self):
        orig_button, dropped = Sender.button, [False]
        def drop_first_block(sender, name, ms, *, during=None):
            if name == "right" and sender.bridge.state["left_empty"] and not dropped[0]:
                dropped[0] = True
                try: sender.action(name, ms, during)
                finally: sender.bridge.state.update(attack_state=0, blocking=False, casting_flames=False)
                return
            return orig_button(sender, name, ms, during=during)
        with mock.patch.object(Sender, "button", drop_first_block): res, _, _ = self.run_actions(bridge_factory=PollingBridge)
        blk = next(g for g in res["groups"] if g["name"] == "block")
        self.assertEqual(("PASS", True, True, False, ["right", "R", "R", "right"]), (res["status"], dropped[0], blk["during"]["blocking"], "failing_criterion" in blk, [i.get("key") or i.get("button") for i in blk["input"]]))
        res_fail, _, _ = self.run_actions("unconfirmed_block", bridge_factory=PollingBridge)
        blk_fail = res_fail["groups"][-1]
        self.assertEqual(("UNVERIFIED", "block", "NATIVE_STATE_UNVERIFIED", "block_active", 4), (res_fail["status"], res_fail["failed_group"], res_fail["reason"], blk_fail["failing_criterion"], len(blk_fail["input"])))
    def test_drawn_control_outage_recycles_stance_before_next_button(self):
        orig_btn, orig_key, armed, pa_blocked, r_seen = Sender.button, Sender.key, [0], [False], []
        class OutageBridge(PollingBridge):
            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if cmd == "state" and rep["weapon_drawn"] and armed[0] >= 2 and not pa_blocked[0]:
                    pa_blocked[0] = True
                    rep.update(ready_weapon_input_enabled=False, jump_input_enabled=False, last_graph_event="Collision_SRecoil_End_FailSafe")
                return rep
        def key_hook(sender, name, ms=80, *, during=None):
            res = orig_key(sender, name, ms, during=during)
            if name == "R" and pa_blocked[0]: r_seen.append(sender.bridge.state["weapon_drawn"])
            return res
        def btn_hook(sender, name, ms, *, during=None):
            if name == "left": armed[0] += 1
            if name == "left" and ms == 1400 and r_seen[:2] != [False, True]:
                try: sender.action(name, ms, during)
                finally: sender.bridge.state.update(attack_state=0, blocking=False, casting_flames=False)
                return
            return orig_btn(sender, name, ms, during=during)
        with mock.patch.object(Sender, "button", btn_hook), mock.patch.object(Sender, "key", key_hook): res, _, _ = self.run_actions(bridge_factory=OutageBridge)
        pa = next(g for g in res["groups"] if g["name"] == "power_attack")
        self.assertEqual(("PASS", True, [False, True], ["R", "R", "left"]), (res["status"], pa_blocked[0], r_seen[:2], [i.get("key") or i.get("button") for i in pa["input"]]))
    def test_sheathe_retries_r_after_spot_control_outage(self):
        orig_key, sheathe_r, outage_done = Sender.key, [0], [False]
        class SheatheOutageBridge(PollingBridge):
            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if cmd == "spot":
                    self.state.update(pos_x=wq.QA_SPOT["x"], pos_y=wq.QA_SPOT["y"], pos_z=wq.QA_SPOT["z"], yaw=wq.QA_SPOT["yaw"])
                    rep.update(pos_x=wq.QA_SPOT["x"], pos_y=wq.QA_SPOT["y"], pos_z=wq.QA_SPOT["z"], yaw=wq.QA_SPOT["yaw"])
                    if self.state.get("flames_left") and not outage_done[0] and not hasattr(self, "_outage_end"): self._outage_end = self.clock.monotonic() + 9.0
                if hasattr(self, "_outage_end"):
                    if self.clock.monotonic() < self._outage_end: rep["ready_weapon_input_enabled"] = False
                    else: outage_done[0] = True
                return rep
        def key_hook(sender, name, ms=80, *, during=None):
            if name == "R" and outage_done[0]:
                sheathe_r[0] += 1
                if sheathe_r[0] == 1:
                    sender.sent += 1
                    sender.events.append("R")
                    sender.clock.sleep(ms / 1000.0)
                    return
            return orig_key(sender, name, ms, during=during)
        orig_run = wq.run_action_qa
        with mock.patch.object(Sender, "key", key_hook), mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig_run(*a, **{**k, "place_spot": True})): res, _, _ = self.run_actions(bridge_factory=SheatheOutageBridge)
        sfp = next(g for g in res["groups"] if g["name"] == "sheathe_first_person")
        self.assertEqual(("PASS", True, 2), (res["status"], outage_done[0], sheathe_r[0]))
        self.assertEqual(2, sum(1 for i in sfp["input"] if i.get("key") == "R"))
    def test_block_recycle_stance_retries_r_after_control_outage(self):
        orig_btn, orig_key, r_cnt, outage_done = Sender.button, Sender.key, [0], [False]
        class BlockOutageBridge(PollingBridge):
            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if hasattr(self, "_outage_end"):
                    if self.clock.monotonic() < self._outage_end: rep.update(ready_weapon_input_enabled=False, jump_input_enabled=False, sprint_input_enabled=False, blocking=False)
                    else: outage_done[0] = True
                return rep
        def btn_hook(sender, name, ms, *, during=None):
            if name == "right" and sender.bridge.state["left_empty"] and not hasattr(sender.bridge, "_outage_end"):
                sender.bridge._outage_end = sender.clock.monotonic() + 9.0
                try: sender.action(name, ms, during)
                finally: sender.bridge.state.update(attack_state=0, blocking=False, casting_flames=False)
                return
            return orig_btn(sender, name, ms, during=during)
        def key_hook(sender, name, ms=80, *, during=None):
            if name == "R" and outage_done[0]:
                r_cnt[0] += 1
                if r_cnt[0] == 1:
                    sender.sent += 1
                    sender.events.append("R")
                    sender.clock.sleep(ms / 1000.0)
                    return
            return orig_key(sender, name, ms, during=during)
        with mock.patch.object(Sender, "button", btn_hook), mock.patch.object(Sender, "key", key_hook): res, _, _ = self.run_actions(bridge_factory=BlockOutageBridge)
        blk = next(g for g in res["groups"] if g["name"] == "block")
        self.assertEqual(("PASS", True, 4), (res["status"], outage_done[0], r_cnt[0]))
        self.assertEqual(["right", "R", "R", "R", "right"], [i.get("key") or i.get("button") for i in blk["input"]])
    def test_flames_draws_before_casting_when_equip_sheathes_hands(self):
        orig_btn, orig_key = Sender.button, Sender.key
        class FlamesDropBridge(PollingBridge):
            def __init__(self, clock, *, outage_in_block=False):
                super().__init__(clock); self.outage_in_block = outage_in_block
            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if cmd == "state" and self.outage_in_block and self.state["blocking"]:
                    self.outage_in_block = False
                    rep["ready_weapon_input_enabled"] = False
                elif cmd == "flames":
                    self.state.update(weapon_drawn=False, attack_state=1, busy=3)
                    rep["weapon_drawn"] = False
                elif cmd == "state" and self.state.get("busy"): self.state.update(busy=self.state["busy"] - 1, attack_state=int(self.state["busy"] > 1))
                return rep
        def btn_require_drawn(sender, name, ms, *, during=None):
            if name == "right" and sender.bridge.state["flames_left"] and not sender.bridge.state["weapon_drawn"]:
                try: sender.action(name, ms, during)
                finally: sender.bridge.state.update(attack_state=0, blocking=False, casting_flames=False)
                return
            return orig_btn(sender, name, ms, during=during)
        for drop_r, outage_in_block, exp in ((1, False, ("PASS", True, ["R", "R", "right"])), (0, True, ("PASS", True, ["R", "right"])), (3, False, ("PASS", True, ["R", "R", "R", "R", "right"])), (9, False, ("UNVERIFIED", "flames", ["R"] * 6))):
            seen_r = [0]
            def key_hook(sender, name, ms=80, *, during=None, dr=drop_r, sr=seen_r):
                if name == "R" and sender.bridge.state["flames_left"] and not sender.bridge.state["weapon_drawn"]:
                    sr[0] += 1
                    if sr[0] <= dr or sender.bridge.state["attack_state"]: return sender.action(name, ms, during)  # R ignored mid equip animation
                return orig_key(sender, name, ms, during=during)
            with mock.patch.object(Sender, "button", btn_require_drawn), mock.patch.object(Sender, "key", key_hook): res, _, _ = self.run_actions(bridge_factory=lambda c, ob=outage_in_block: FlamesDropBridge(c, outage_in_block=ob))
            flm = next(g for g in res["groups"] if g["name"] == "flames")
            seq = [i.get("key") or i.get("button") for i in flm["input"]]
            if exp[0] == "PASS": self.assertEqual(exp, (res["status"], (flm.get("during") or {}).get("casting_flames"), seq))
            else: self.assertEqual((exp[0], exp[1], "NATIVE_STATE_UNVERIFIED", exp[2]), (res["status"], res["failed_group"], res["reason"], seq))
    def test_flames_settles_sbf_ready_start_before_polling_or_r(self):
        class ReadyStartBridge(PollingBridge):  # polls restart the ready animation; only an unpolled gap lets it finish
            late = False
            at = polled = None
            def request(self, cmd, **kw):
                now = self.clock.monotonic()
                if cmd == "flames": self.at = self.polled = now
                elif self.at is not None and cmd == "state":
                    if now - self.polled >= 0.7: self.at = self.state["last_graph_event"] = None
                    self.polled = now
                if self.at is not None: self.state.update(last_graph_event="SBF_ReadyStart", weapon_drawn=self.late and now - self.at < 0.06)
                elif self.polled == now: self.state["weapon_drawn"] = True
                return super().request(cmd, **kw)
        orig_key = Sender.key
        for late in (False, True):
            with self.subTest(late=late), mock.patch.object(ReadyStartBridge, "late", late), mock.patch.object(Sender, "key", lambda s, name, ms=80, *, during=None: s.action(name, ms, during) if name == "R" and s.bridge.at is not None else orig_key(s, name, ms, during=during)):
                res, _, _ = self.run_actions(bridge_factory=ReadyStartBridge)
                flm = next(g for g in res["groups"] if g["name"] == "flames")
                self.assertEqual(("PASS", ["right"], True), (res["status"], [i.get("key") or i.get("button") for i in flm["input"]], flm["during"]["weapon_drawn"]))
    def test_pre_save_combat_is_quieted_once_then_polled_or_fails_closed(self):
        import inspect, textwrap
        lines = inspect.getsource(wq).split("\n")
        start = next(i for i, l in enumerate(lines) if l.strip() == "def read_pre_save_state():")
        pad = len(lines[start]) - len(lines[start].lstrip())
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= pad)
        # combat flag per state read, equipment restored at start, combat flag of the restore reply, commands, usable for the save
        for reads, restored, restore_combat, commands, usable, slept in (
                ([False], True, False, [], True, 0), ([True, True, False], True, False, ["combat_quiet"], True, 2),
                ([True] * 4, True, False, ["combat_quiet"], False, 3), ([True] * 4, False, True, ["combat_quiet", "equipment_restore"], False, 3), ([True] * 4, False, False, ["combat_quiet", "equipment_restore"], True, 3),
                ([False, True, False], False, True, ["equipment_restore", "combat_quiet"], True, 2),
                ([True, False], False, True, ["combat_quiet", "equipment_restore"], False, 1)):
            with self.subTest(reads=reads, restored=restored, restore_combat=restore_combat):
                clock, sent, game, left = helpers.FakeClock(), [], ready(equipment_restored=restored), list(reads)
                def await_state(reply, pred, guard=None):
                    game.update(equipment_restored=True)
                    return dict(game, in_combat=restore_combat)
                ns = {"read_save_check_state": lambda: dict(game, in_combat=left.pop(0)), "res": {}, "ui_sender": SimpleNamespace(guard=None), "_native_poll_guard": lambda g: g, "time": clock, "NativeQAError": wq.NativeQAError,
                      "native": SimpleNamespace(request=lambda cmd, guard=None: sent.append(cmd) or {"ok": True}, await_state=await_state)}
                exec(textwrap.dedent("\n".join(lines[start:end])), ns)
                out = ns["read_pre_save_state"]()
                self.assertEqual((commands, usable, slept, []), (sent, wq.qa_native_ready(out) and out["equipment_restored"], clock.now, left))
        def refuse(cmd, guard=None): raise wq.NativeQAError("NATIVE_REFUSED")
        ns.update(read_save_check_state=lambda: ready(in_combat=True), native=SimpleNamespace(request=refuse), res={})
        self.assertTrue(ns["read_pre_save_state"]()["in_combat"] is True and list(ns["res"]) == ["save_check_combat_quiet"])  # quiet refused: no restore, no save
    def test_console_close_rechecks_scene_drift_once_with_the_strict_proof(self):
        for drifting, status, reason in ((("closed",), "PASS", "SAVE_RELOAD_VERIFIED"), (("closed", "closed-recheck"), "UNVERIFIED", "SAVE_INPUT_CONSOLE_LEFT_OPEN")):
            with self.subTest(drifting=drifting):
                case = helpers.SaveLoadOffline()
                self.addCleanup(case.doCleanups)
                labels = ["save-check-save-console-" + d for d in drifting]
                res = case._fresh(lambda l, o: helpers._mod_grid(o(l), lambda i, v: v + 10.0 if i >= 80 else v) if l in labels else o(l))
                cmd = res["commands"]["save"]
                first = cmd["console_close_first_proof"]
                self.assertTrue(first["closed"] is False and first["required_rebound"] < first["baseline_error"] < first["open_error"], first)
                self.assertEqual((status, reason, status == "PASS", 1), (res["status"], res["reason"], cmd["console_close_proof"]["closed"], case.frames.count("save-check-save-console-closed-recheck")))
        case = helpers.SaveLoadOffline()
        self.addCleanup(case.doCleanups)
        res = case._fresh(setup=lambda: setattr(case.sender, "close_blocked", True))
        self.assertEqual(("SAVE_INPUT_CONSOLE_LEFT_OPEN", False), (res["reason"], "save-check-save-console-closed-recheck" in case.frames))  # really open: no second chance
    def test_sheathe_first_person_retries_r_after_sheathed_start(self):
        orig_key = Sender.key
        SheathedEnd = type("SheathedEnd", (PollingBridge,), {"request": lambda self, cmd, **kw: (rep := PollingBridge.request(self, cmd, **kw), self.state.__setitem__("weapon_drawn", False) if rep["casting_flames"] else None, rep)[2]})
        for drop_sheathe, exp in ((1, ("PASS", "sheathed", None, 3)), (9, ("UNVERIFIED", "sheathed", "sheathe_first_person", 4))):
            dropped = [0]
            def key_hook(sender, name, ms=80, *, during=None, ds=drop_sheathe, dr=dropped):
                if name == "R" and sender.bridge.state["flames_left"] and sender.bridge.state["weapon_drawn"]:
                    dr[0] += 1
                    if dr[0] <= ds:
                        sender.action(name, ms, during)
                        return
                return orig_key(sender, name, ms, during=during)
            with mock.patch.object(Sender, "key", key_hook): res, _, _ = self.run_actions(bridge_factory=lambda c: SheathedEnd(c))
            sfp = next(g for g in res["groups"] if g["name"] == "sheathe_first_person")
            r_cnt = sum(1 for i in sfp["input"] if i.get("key") == "R")
            self.assertEqual(exp, (res["status"], sfp.get("weapon_state_at_start"), res.get("failed_group"), r_cnt))
            if exp[0] != "PASS": self.assertEqual("NATIVE_STATE_UNVERIFIED", res["reason"])
    def test_sheathe_settle_pause_gates_the_native_draw(self):
        class SettleBridge(PollingBridge):  # a draw sent within 0.59 s of the last poll is swallowed and R stays dead
            last_poll, lost = 0.0, False
            def request(self, command, **kw):
                if command == "draw": self.lost, self.state["weapon_drawn"] = self.clock.monotonic() - self.last_poll < 0.59, True
                elif command == "state": self.last_poll = self.clock.monotonic()
                if self.lost: self.state["weapon_drawn"] = False
                rep = super().request(command, **kw)
                if rep["casting_flames"]: self.state["weapon_drawn"] = False
                return rep
        for skip, exp in ((None, ("PASS", None)), (0.6, ("UNVERIFIED", "sheathe_first_person"))):
            def factory(clock, real=helpers.FakeClock.sleep, skip=skip):
                clock.sleep = lambda s: real(clock, 0 if s == skip else s)
                return SettleBridge(clock)
            res, _, br = self.run_actions(bridge_factory=factory)
            self.assertEqual((*exp, skip is not None), (res["status"], res.get("failed_group"), br.lost), skip)
    def test_sheathe_first_person_retries_r_after_drawn_flames_end(self):
        orig_key = Sender.key
        for drop_sheathe, exp in ((1, ("PASS", None, None, 2)), (9, ("UNVERIFIED", None, "sheathe_first_person", 3))):
            dropped = [0]
            def key_hook(sender, name, ms=80, *, during=None, ds=drop_sheathe, dr=dropped):
                if name == "R" and sender.bridge.state["flames_left"] and sender.bridge.state["weapon_drawn"]:
                    dr[0] += 1
                    if dr[0] <= ds:
                        sender.action(name, ms, during)
                        return
                return orig_key(sender, name, ms, during=during)
            with mock.patch.object(Sender, "key", key_hook): res, _, _ = self.run_actions(bridge_factory=lambda c: PollingBridge(c))
            sfp = next(g for g in res["groups"] if g["name"] == "sheathe_first_person")
            r_cnt = sum(1 for i in sfp["input"] if i.get("key") == "R")
            self.assertEqual(exp, (res["status"], sfp.get("weapon_state_at_start"), res.get("failed_group"), r_cnt))
            if exp[0] != "PASS": self.assertEqual("NATIVE_STATE_UNVERIFIED", res["reason"])
    def test_flames_equip_waits_for_delayed_sheathe_before_cast(self):
        class DelayedSheatheBridge(PollingBridge):
            flames_at, dropped = None, False
            def request(self, command, **kw):
                if command == "flames": self.flames_at = self.clock.monotonic()
                elif not self.dropped and self.flames_at is not None and self.clock.monotonic() - self.flames_at >= 0.28:
                    self.dropped, self.state["weapon_drawn"] = True, False
                return super().request(command, **kw)
        for skip, want_drawn in ((None, True), (0.4, False)):
            def factory(clock, real=helpers.FakeClock.sleep, skip=skip):
                clock.sleep = lambda s: real(clock, 0 if s == skip else s)
                return DelayedSheatheBridge(clock)
            res, _, _ = self.run_actions(bridge_factory=factory)
            fl = next(g for g in res["groups"] if g["name"] == "flames")
            self.assertEqual(("PASS", want_drawn), (res["status"], fl["during"]["weapon_drawn"]), skip)

class _ChannelBridge(Bridge):
    def __init__(self, clock, ctx, *, on_respond=None, slow_guard_s=0):
        super().__init__(clock)
        self.channel = wq.NativeQAControl(ctx, 4242, clock=clock.monotonic, sleep=clock.sleep)
        self.latencies_s, self.stage_timings, self.seen, self.published, self.lost, self.in_request, self._slow_guard_s = self.channel.latencies_s, self.channel.stage_timings, {}, set(), None, False, slow_guard_s
        def respond():
            path = self.channel.request_path
            if not path.exists(): return
            ident, cmd = path.read_text().split()
            new_req, first = ident not in self.seen, self.seen.setdefault(ident, clock.monotonic())
            if (on_respond and on_respond(self, ident, cmd, first, new_req) is False) or clock.monotonic() - first < .1: return
            self.channel.reply_for(ident).write_text(json.dumps(dict(schema="modops.qa-control.v1", pid=4242, request_id=ident, command=cmd, **self.state)), encoding="utf-8")
            self.published.add(ident)
        clock.on_advance = respond
    @property
    def reply_timeouts(self): return self.channel.reply_timeouts
    def request(self, command, *, guard=None, timeout=3):
        self.calls.append(command)
        if command == "flames": self.state.update(flames_left=True, left_empty=False)
        elif command == "equipment_restore": self.state.update(equipment_restored=True)
        self.in_request = True
        try: return self.channel.request(command, guard=(lambda: (guard() if guard else None, self.clock.sleep(self._slow_guard_s) if self._slow_guard_s else None)) if (guard or self._slow_guard_s) else None, timeout=timeout)
        finally: self.in_request = False
    def await_state(self, reply, predicate, **kwargs): return self.channel.await_state(reply, predicate, **kwargs)

class NativeTransportOffline(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.clock = helpers.FakeClock()
        self.client = wq.NativeQAControl(self.ctx, 4242, clock=self.clock.monotonic, sleep=self.clock.sleep)
        self.client.request_path.parent.mkdir(parents=True, exist_ok=True)
    def reply(self, **changes):
        ident, cmd = self.client.request_path.read_text().split()
        self.client.reply_for(ident).write_text(json.dumps(dict(schema="modops.qa-control.v1", pid=4242, request_id=ident, command=cmd, **ready(**changes))), encoding="utf-8")
    def _setup_oar(self, enabled=True, installed=True, skse_log="SKSE64 runtime: initialize\n", coc_log="event=QA_PREPARE_VERIFIED\n"):
        skse = Path(self.ctx.ini) / "SKSE"
        if skse_log is not None: (skse / "skse64.log").write_text(skse_log, encoding="utf-8")
        if coc_log is not None: (skse / wq.COC_LOG).write_text(coc_log, encoding="utf-8")
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+OAR\n" if enabled else "-OAR\n")
        if installed:
            plugin = self.ctx.mo2 / "mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll"
            plugin.parent.mkdir(parents=True, exist_ok=True)
            plugin.write_bytes(b"fixture")
        return skse
    def test_transport_lost_camera_and_guard_timing(self):
        self.clock.on_advance = self.reply
        self.assertEqual((4242, 1, [], False), (self.client.request("prepare")["pid"], len(self.client.receipts), self.client.cleanup(), self.client.request_path.exists()))
        with self.assertRaises(wq.NativeQAError): self.client.request("tgm")
        for seconds in (3.0, 5.0):
            self.setUp()
            self.clock.on_advance = lambda s=seconds: self.reply() if self.clock.monotonic() >= s else None
            self.client.request("state")
            self.assertEqual((1, []), (len(self.client.latencies_s), self.client.cleanup()))
            self.assertAlmostEqual(seconds, self.client.latencies_s[0], delta=.051)
        self.setUp()
        with self.assertRaisesRegex(wq.NativeQAError, "NATIVE_REPLY_TIMEOUT"): self.client.request("state", timeout=.2)
        self.assertEqual((1, []), (self.client.reply_timeouts, self.client.latencies_s))
        self.setUp()
        self.client.request_path.write_text("owner data")
        with self.assertRaises(wq.NativeQAError): self.client.request("prepare")
        self.assertEqual("owner data", self.client.request_path.read_text())
        self.setUp()
        orig = wq.run_action_qa
        with mock.patch.object(wq, "run_action_qa", lambda s, b, **kw: orig(s, b, **{**kw, **{n: (lambda fn=kw[n], name=n: (_ for _ in ()).throw(AssertionError(name + " ran during native request")) if b.in_request else fn()) for n in ("health_check", "process_alive", "window_state")}})): res, snd, br = ActionQAOffline().run_actions(bridge_factory=lambda c: _ChannelBridge(c, self.ctx, on_respond=lambda b, ident, cmd, first, new_req: (setattr(b, "lost", ident) if new_req and cmd == "state" and b.state["third_person"] and b.lost is None else None, ident != b.lost)[1]))
        g0 = res["groups"][0]
        self.assertTrue((res["status"], g0["status"], snd.events.count("F"), br.channel.reply_timeouts, br.channel.cleanup()) == ("PASS", "PASS", 2, 1, []) and any(s["result"] == "TIMEOUT" and s["request_id"] == br.lost for s in g0["state_samples"]) and any(s["result"] == "REPLY" and s["third_person"] is True and s["request_id"] != br.lost for s in g0["state_samples"]))
        self.setUp()
        calls = []
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 2.1 else None
        res = self.client.request("state", guard=lambda: (calls.append(self.clock.monotonic()), self.clock.sleep(2)))
        st = self.client.stage_timings[-1]
        self.assertTrue(res["ok"] and all(st[k] is not None for k in ("write_s", "first_read_s", "reply_read_s")) and self.client.latencies_s[0] < .2 and (len(calls), st["guard_total_s"], st["result"], st["request_id"]) == (1, 2, "REPLY", res["request_id"]))
        self.setUp()
        snd = mock.Mock()
        snd.guard.side_effect = lambda: self.clock.sleep(2)
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 4.1 else None
        res = wq.protect_qa_player(snd, helpers.sample_frame("arrival"), None, native=self.client)
        self.assertTrue((res["status"], self.client.stage_timings[-1]["guard_total_s"]) == ("SENT", 2) and self.client.latencies_s[-1] < .2)
        self.setUp()
        calls = []
        self.clock.on_advance = lambda: self.reply() if self.clock.monotonic() >= 1.1 else None
        self.assertTrue(self.client.request("state", guard=wq._native_poll_guard(lambda: (calls.append(self.clock.monotonic()), (self.clock.sleep(.1), self.clock.sleep(1.9)) if len(calls) == 2 else None)), timeout=1.5)["ok"] and len(calls) == 2 and self.clock.monotonic() > 1.5)
        self.setUp()
        real_read, published = wq._read_native_reply, []
        def read_desched(path):
            try: return real_read(path)
            except FileNotFoundError:
                self.clock.sleep(.5)
                self.reply()
                published.append(self.clock.monotonic())
                self.clock.sleep(.51)
                raise
        with mock.patch.object(wq, "_read_native_reply", read_desched): self.assertTrue(self.client.request("state", timeout=1)["ok"])
        self.assertTrue((published, self.client.stage_timings[-1]["result"]) == ([.5], "REPLY"))
        self.assertAlmostEqual(1.01, self.clock.monotonic())
        self.setUp()
        heavy_calls = []
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 5.1 else None
        self.assertTrue(self.client.request("state", guard=lambda: (heavy_calls.append((self.clock.monotonic(), self.client.request_path.exists())), self.clock.sleep(3.594)), timeout=2)["ok"] and (heavy_calls, self.client.stage_timings[-1]["result"]) == ([(0.0, False)], "REPLY"))
        self.setUp()
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 3.696 else None
        self.assertTrue(self.client.request("state", guard=lambda: self.clock.sleep(3.594), timeout=2)["ok"] and (self.client.stage_timings[-1]["guard_total_s"], self.client.stage_timings[-1]["result"]) == (3.594, "REPLY") and self.client.stage_timings[-1]["reply_observed_s"] < .2)
        self.setUp()
        with self.assertRaisesRegex(wq.NativeQAError, "NATIVE_REPLY_TIMEOUT"): self.client.request("state", guard=lambda: self.clock.sleep(2), timeout=3)
        self.assertEqual(("TIMEOUT", 32, 1), (self.client.stage_timings[-1]["result"], len(self.client.stage_timings[-1]["request_id"]), self.client.reply_timeouts))
        self.setUp()
        res, _, br = ActionQAOffline().run_actions(bridge_factory=lambda c: _ChannelBridge(c, self.ctx, slow_guard_s=2), slow_health=True)
        self.assertTrue((res["status"], [g["status"] for g in res["groups"][:2]], br.channel.cleanup()) == ("PASS", ["PASS", "PASS"], []) and res["within_budget"] and res["native_latency"]["stages"] and all(i["guard_total_s"] >= 2 for i in res["native_latency"]["stages"]) and res["native_latency"]["guard_components"]["health_check"]["total_s"] > 0)
    def test_safety_transitions_sharing_reply_and_logs(self):
        orig_run, orig_guard = wq.run_action_qa, Sender.guard
        for stage in ("group", "restore"):
            for fault in ("focus", "process_exit", "crash", "hung"):
                flags = {"triggered": False, "focus": True, "alive": True, "crash": False, "hung": False, "sender": None, "states": 0}
                def on_resp(b, ident, cmd, first, _new_req, flags=flags, stage=stage, fault=fault):
                    if b.clock.monotonic() - first < .1 or ident in b.published: return False
                    b.channel.reply_for(ident).write_text(json.dumps(dict(schema="modops.qa-control.v1", pid=4242, request_id=ident, command=cmd, **b.state)), encoding="utf-8")
                    b.published.add(ident)
                    if cmd == "state" and flags["sender"] and flags["sender"].sent == 1: flags["states"] += 1
                    if not flags["triggered"] and ((stage == "restore" and cmd == "equipment_restore") or (stage == "group" and cmd == "state" and flags["states"] == 2)):
                        flags["triggered"] = True
                        flags[{"focus": "focus", "process_exit": "alive"}.get(fault, fault)] = fault not in ("focus", "process_exit")
                    return False
                def focus_guard(sender, flags=flags):
                    flags["sender"] = sender
                    if not flags["focus"]: raise wq.ForegroundLost("focus lost during reply")
                    return orig_guard(sender)
                with mock.patch.object(Sender, "guard", focus_guard), mock.patch.object(wq, "run_action_qa", lambda *a, **kw: orig_run(*a, **{**kw, "health_check": lambda: flags["crash"], "process_alive": lambda: flags["alive"], "window_state": lambda: {"window_found": True, "hung": flags["hung"]}})): res, _, br = ActionQAOffline().run_actions(bridge_factory=lambda c: _ChannelBridge(c, self.ctx, on_respond=on_resp))
                self.assertTrue(flags["triggered"] and (res["status"], res["reason"], br.channel.cleanup()) == ("UNVERIFIED" if fault == "focus" else "FAIL", {"focus": "focus lost during reply", "process_exit": "GAME_HEALTH_FAILED", "crash": "GAME_HEALTH_FAILED", "hung": "ACTION_WINDOW_HUNG"}[fault], []))
                if stage == "group": self.assertNotEqual("PASS", res["groups"][0]["status"], res)
        self.setUp()
        orig_rep, attempts = wq.atomic_replace_bytes, []
        def publish(*args, **kw):
            attempts.append(1)
            if len(attempts) < 3:
                err = PermissionError("sharing conflict")
                err.winerror = 32
                raise err
            orig_rep(*args, **kw)
            self.clock.on_advance = self.reply
        with mock.patch.object(wq, "atomic_replace_bytes", side_effect=publish): self.assertTrue(self.client.request("state", timeout=1)["ok"] and len(attempts) == 3)
        real_unlink, perm_left = Path.unlink, [2]
        def flaky_unlink(p, *a, **kw):
            if p == self.client.request_path and perm_left[0] > 0:
                perm_left[0] -= 1
                raise PermissionError(13, "sharing violation")
            return real_unlink(p, *a, **kw)
        with mock.patch.object(Path, "unlink", flaky_unlink): self.assertEqual(([], False, 0), (self.client.cleanup(), self.client.request_path.exists(), perm_left[0]))
        self.setUp()
        t_attempts = []
        with mock.patch.object(self.client, "request", side_effect=lambda *a, timeout, **kw: (t_attempts.append(timeout), self.clock.sleep(timeout), (_ for _ in ()).throw(wq.NativeQAError("NATIVE_REPLY_TIMEOUT")))), \
             self.assertRaisesRegex(wq.NativeQAError, "NATIVE_STATE_UNVERIFIED"): self.client.await_state({}, lambda s: s.get("sprinting") is True, timeout=4.5, retry_timeouts=True)
        self.assertTrue(len(t_attempts) == 1 and self.clock.monotonic() <= 4.6)
        if os.name == "nt":
            path, rep = self.client.reply_path, self.client.reply_path.with_suffix(".replacement")
            path.write_text("old", encoding="utf-8")
            rep.write_text("new", encoding="utf-8")
            fdopen, next_reply = os.fdopen, self.client.reply_for("a" * 32)
            with mock.patch.object(os, "fdopen", side_effect=lambda *a, **k: (os.replace(rep, next_reply), fdopen(*a, **k))[1]): self.assertEqual("old", wq._read_native_reply(path))
            self.assertEqual("new", next_reply.read_text(encoding="utf-8"))
        for change in ({"pid": 999}, {"request_id": "a" * 32}, {"ok": 1}):
            self.client.cleanup()
            self.clock.on_advance = lambda ch=change: self.reply(**ch)
            with self.assertRaises(wq.NativeQAError): self.client.request("state", timeout=.2)
        self.clock.on_advance = lambda: self.client.reply_for(self.client.request_path.read_text().split()[0]).write_text("[]")
        with self.assertRaises(wq.NativeQAError): self.client.request("state", timeout=.2)
        self.setUp()
        self.clock.on_advance = lambda: self.reply(restored=True, equipment_restored=True, protected=False, tutorials_disabled=False, original_protected=False, original_tutorials=True)
        self.client.started = True
        self.assertEqual(("VERIFIED", "PROCESS_GONE"), (self.client.restore(alive=lambda: True)["status"], self.client.restore(alive=lambda: False)["status"]))
        self.clock.on_advance = lambda: self.reply(restored=True, equipment_restored=True, protected=True, original_protected=False, original_tutorials=True)
        self.assertEqual("UNVERIFIED", self.client.restore(alive=lambda: True)["status"])
        snd, br = mock.Mock(), Bridge(self.clock)
        self.assertEqual(("SENT", ["prepare"]), (wq.protect_qa_player(snd, helpers.sample_frame("arrival"), None, native=br)["status"], br.calls))
        snd.key.assert_not_called()
        br.state["protected"] = False
        self.assertEqual("REFUSED", wq.protect_qa_player(snd, helpers.sample_frame("arrival"), None, native=br)["status"])
        self.setUp()
        skse = Path(self.ctx.ini) / "SKSE"
        for f in ("skse64.log", wq.COC_LOG): (skse / f).write_text("old ERROR\n", encoding="utf-8")
        baseline, since = wq.action_log_baseline(self.ctx), time.time() - 1
        with (skse / "skse64.log").open("a") as s: s.write("SKSE64 runtime: initialize\nloaded correctly\n")
        with (skse / wq.COC_LOG).open("a") as s: s.write("event=QA_PREPARE_VERIFIED\n")
        res = wq.action_runtime_logs(self.ctx, since, baseline)
        self.assertEqual(("PASS", "N/A"), (res["status"], res["components"]["OpenAnimationReplacer"]["status"]), res)
        self._setup_oar(enabled=True, installed=True, skse_log=None, coc_log=None)
        self.assertEqual("UNVERIFIED", wq.action_runtime_logs(self.ctx, since, baseline)["status"])
        (skse / "OpenAnimationReplacer.log").write_text("new FATAL\n")
        self.assertEqual("FAIL", wq.action_runtime_logs(self.ctx, since, baseline)["status"])
        self.setUp()
        skse = Path(self.ctx.ini) / "SKSE"
        oar = skse / "OpenAnimationReplacer.log"
        oar.write_text("old FATAL\n", encoding="utf-8")
        os.utime(oar, (1, 1))
        read_bytes = Path.read_bytes
        for installed in (False, True):
            self._setup_oar(enabled=False, installed=installed, skse_log="SKSE64 runtime: initialize\nloaded correctly\n", coc_log="event=QA_PREPARE_VERIFIED\n")
            for error in (PermissionError("stale OAR denied"), OSError("stale OAR I/O error")):
                reads = []
                with mock.patch.object(Path, "read_bytes", lambda path, e=error, r=reads: (r.append(path), (_ for _ in ()).throw(e)) if path == oar else read_bytes(path)): res = wq.action_runtime_logs(self.ctx, time.time() - 1, wq.action_log_baseline(self.ctx))
                row = res["components"]["OpenAnimationReplacer"]
                self.assertEqual(("PASS", "N/A", "not_enabled", str(error), type(error).__name__, str(oar), [oar], []), (res["status"], row["status"], row["reason"], row["baseline_error"]["error"], row["baseline_error"]["type"], row["baseline_error"]["path"], reads, res["missing"]))
        self.setUp()
        skse = self._setup_oar(enabled=True, installed=True)
        filenames = {"SKSE": "skse64.log", "ModOpsQACoc": wq.COC_LOG, "OpenAnimationReplacer": "OpenAnimationReplacer.log"}
        for component, filename in filenames.items():
            for stays in (False, True):
                for name in filenames.values(): (skse / name).write_text("SKSE64 runtime: initialize\ncurrent launch ready\n", encoding="utf-8")
                blocked = [True]
                with mock.patch.object(Path, "read_bytes", lambda path, fn=filename, blk=blocked: (_ for _ in ()).throw(PermissionError("required log denied")) if path == skse / fn and blk[0] else read_bytes(path)):
                    bl = wq.action_log_baseline(self.ctx)
                    blocked[0] = stays
                    res = wq.action_runtime_logs(self.ctx, time.time() - 1, bl)
                row = res["components"][component]
                self.assertEqual(("UNVERIFIED", [component], "UNVERIFIED", "required log denied", "required log denied" if stays else "LOG_BASELINE_UNVERIFIED"), (res["status"], res["missing"], row["status"], row["baseline_error"]["error"], row["error"]))
        self.setUp()
        skse = self._setup_oar(skse_log="SKSE64 runtime: initialize\n[E] startup error\n")
        oar = skse / "OpenAnimationReplacer.log"
        warning = "[03:24:08.037] [W] Failed to dispatch message to MergeMapper"
        oar.write_text(warning + "\n[E] startup error\n")
        bl = wq.action_log_baseline(self.ctx)
        with oar.open("a") as s: s.write(warning + "\n")
        self.assertEqual(("PASS", [warning]), (lambda r: (r["status"], r["components"]["OpenAnimationReplacer"]["warnings"]))(wq.action_runtime_logs(self.ctx, time.time() - 1, bl)))
        with oar.open("a") as s: s.write("[E] action-time failure\n")
        self.assertEqual("FAIL", wq.action_runtime_logs(self.ctx, time.time() - 1, bl)["status"])
        with oar.open("a") as s: s.write("[critical] action-time critical event\n")
        self.assertEqual(("FAIL", 2), (lambda r: (r["status"], len(r["components"]["OpenAnimationReplacer"]["errors"])))(wq.action_runtime_logs(self.ctx, time.time() - 1, bl)))
        oar.write_text("[E] rewritten after baseline\n")
        self.assertEqual(("UNVERIFIED", "ACTION_LOG_CHANGED_SINCE_BASELINE"), (lambda r: (r["status"], r["components"]["OpenAnimationReplacer"]["error"]))(wq.action_runtime_logs(self.ctx, time.time() - 1, bl)))
        for hdr_line, tail1, tail2, exp_st, exp_val in (("[E] old complete error\n[12:00:00.001] [E]", " animation state corrupted\n", None, "FAIL", ["[12:00:00.001] [E] animation state corrupted"]), ("[E] old complete error\n[03:24:08.037] [W]", " Failed to dispatch message to MergeMapper", "\n", "PASS", [warning]),):
            oar.write_text(hdr_line, encoding="utf-8")
            bl = wq.action_log_baseline(self.ctx)
            if tail2 is None: self.assertEqual("UNVERIFIED", wq.action_runtime_logs(self.ctx, time.time() - 1, bl)["status"])
            with oar.open("a", encoding="utf-8") as s: s.write(tail1)
            if tail2 is not None:
                self.assertEqual("UNVERIFIED", wq.action_runtime_logs(self.ctx, time.time() - 1, bl)["status"])
                with oar.open("a", encoding="utf-8") as s: s.write(tail2)
            r_t = wq.action_runtime_logs(self.ctx, time.time() - 1, bl)
            self.assertEqual((exp_st, exp_val), (r_t["status"], r_t["components"]["OpenAnimationReplacer"]["warnings" if exp_st == "PASS" else "errors"]))
        self.setUp()
        oar = self._setup_oar() / "OpenAnimationReplacer.log"
        oar.write_bytes(b"startup complete\n[12:00:00.001] [E]")
        bl, launched, orig_act, orig_run, completed = wq.action_log_baseline(self.ctx), time.time() - 1, Sender.action, wq.run_action_qa, []
        def act_comp(sender, event, ms, during=None):
            if not completed:
                with oar.open("ab") as s: s.write(b" animation state corrupted\n")
                completed.append(event)
            return orig_act(sender, event, ms, during)
        with mock.patch.object(Sender, "action", act_comp), mock.patch.object(wq, "run_action_qa", lambda *a, **k: orig_run(*a, **{**k, "logs": lambda: wq.action_runtime_logs(self.ctx, launched, bl)})): res, _, _ = ActionQAOffline().run_actions()
        self.assertTrue(completed and (res["status"], res["groups"][0]["reason"]) == ("FAIL", "ACTION_RUNTIME_LOGS_FAIL"))
