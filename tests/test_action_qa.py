import contextlib, io, json, os, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, pn, po, put, rjson, rtxt, md, ae, ain, at
import modops_worldqa as wq, test_save_load_check as helpers
from modops_shared import gv, mk, plk, sub2
_f0 = wq.NativeQAError
_f1 = helpers.FakeClock
_f2 = wq.InputSender
_f3 = wq.action_log_baseline
_f4 = helpers.sample_frame

def _bx(s):

    def f(x):
        if isinstance(x, str):
            return x[2:].encode('latin-1') if x.startswith('\x01B') else x
        if isinstance(x, list):
            return tuple(map(f, x[1:])) if x and x[0] == '\x01T' else [*map(f, x)]
        return {k: f(v) for k, v in x.items()} if isinstance(x, dict) else x
    return f(_jl(s))
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

def ready(**changes):
    d = {'ok': True, 'ready': True, 'protected': True, 'tutorials_disabled': True, 'bindings_standard': True, 'jump_input_enabled': True,
        'sprint_input_enabled': True, 'ready_weapon_input_enabled': True, 'in_combat': False, 'menu_blocked': False, 'sword_right': True,
        'left_empty': True, 'flames_left': False, 'first_person': True, 'third_person': False, 'weapon_drawn': False, 'sprinting': False, 'sprint_scan': 56,
        'blocking': False, 'casting_flames': False, 'attack_state': 0, 'staggered': False, 'pitch': 0.0, 'aim_known': True, 'aim_actor': False,
        'equipment_restored': False, 'zoom_valid': True, 'zoom_target': 1.0, 'zoom_current': 1.0, 'zoom_framed_by_qa': False}
    d.update(changes)
    return d

class Bridge:

    def __init__(self, clock, *, pitch_per_pixel=0.001, pitch_floor=-1.5, **initial_state):
        self.state, self.calls, self.clock = (ready(**initial_state), [], clock)
        self.pitch_per_pixel, self.pitch_floor, self.trace, self.latencies_s = (pitch_per_pixel, pitch_floor, [], [])

    def request(self, command, *, guard=None, timeout=3):
        if guard:
            guard()
        self.calls.append(command)
        updates = mk('flames equipment_restore camera_frame camera_unframe', {'flames_left': True, 'left_empty': False}, {'equipment_restored': True},
            {'zoom_target': 1.0, 'zoom_current': 1.0, 'zoom_framed_by_qa': True}, {'zoom_framed_by_qa': False})
        if command in updates:
            self.state.update(updates[command])
        self.trace.append((command, self.state['pitch']))
        return dict(self.state)

    def await_state(self, reply, predicate, **kwargs):
        if not predicate(reply) and (not predicate((reply := dict(self.state)))):
            raise _f0('NATIVE_STATE_UNVERIFIED')
        return reply

class BlockWakesBystanderBridge(Bridge):
    woke = False

    def request(self, command, **kwargs):
        _v0 = self.state
        if command == 'combat_quiet':
            self.woke = _v0['in_combat'] = False
        elif _v0['blocking']:
            self.woke = True
        elif self.woke:
            _v0['in_combat'] = True
        if command == 'flames' and _v0['in_combat']:
            self.calls.append(command)
            return dict(_v0, ok=False)
        return super().request(command, **kwargs)

class ActorInLineBridge(Bridge):

    def request(self, command, **kwargs):
        self.state['aim_actor'] = self.state['pitch'] > -1.1
        return super().request(command, **kwargs)

class PollingBridge(Bridge):

    def await_state(self, reply, predicate, **kwargs):
        return wq.NativeQAControl.await_state(SimpleNamespace(clock=self.clock.monotonic, sleep=self.clock.sleep, request=self.request), reply, predicate,
            **kwargs)

class PollingBlockWakesBridge(BlockWakesBystanderBridge, PollingBridge):
    pass

class LocomotionBridge(PollingBridge):

    def __init__(self, clock, **scenarios):
        super().__init__(clock)
        self.scenarios, self.phase_starts = (scenarios, {})

    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if command == 'state' and reply['third_person']:
            last = self.last_input
            phase = 'jump' if last == 'F' else 'sprint' if last == 'Space' else 'held' if isinstance(last, list) else None
            if phase in self.scenarios:
                now = self.clock.monotonic()
                self.scenarios[phase](now - self.phase_starts.setdefault(phase, now), reply)
                self.trace.append((phase, reply))
        return reply

class WeaponBridge(PollingBridge):

    def __init__(self, clock, **scenarios):
        super().__init__(clock)
        self.scenarios, self.phase, self.phase_starts = (scenarios, None, {})

    def request(self, command, **kwargs):
        reply = super().request(command, **kwargs)
        if reply['sprinting']:
            self.phase = 'draw'
        elif reply['casting_flames']:
            self.phase = 'sheathe'
        elif command in {'state', 'draw'} and self.phase in self.scenarios:
            now = self.clock.monotonic()
            del reply['ready_weapon_input_enabled']
            reply.update(self.scenarios[self.phase](now - self.phase_starts.setdefault(self.phase, now), reply))
            self.trace.append((self.phase, reply))
        return reply

class Sender:

    def __init__(self, bridge, clock, fault='none'):
        self.bridge, self.clock, self.fault, self.sent, self.events = (bridge, clock, fault, 0, [])
        self.bridge.last_input = None

    def guard(self):
        if self.fault == 'focus' and self.sent or (self.fault == 'focus_after_mouse' and self.events and isinstance(self.events[-1], tuple)):
            raise wq.ForegroundLost('focus')

    def action(self, event, ms, during=None):
        self.guard()
        self.events.append(event)
        self.bridge.last_input = event
        self.bridge.trace.append(('input', event))
        self.sent += 1
        self.clock.sleep(ms / 1000)
        if during:
            during()

    def key(self, name, ms=80, *, during=None):
        s = self.bridge.state
        if name == 'Space' and self.fault != 'stuck_jump':
            s['jump_events'] = s.get('jump_events', 0) + 1
        if name == 'F':
            s['first_person'] = not s['first_person']
            s['third_person'] = not s['first_person']
        if name == 'R' and self.fault != ('ignored_sheathe' if s['weapon_drawn'] else 'ignored_draw'):
            s['weapon_drawn'] = not s['weapon_drawn']
        self.action(name, ms, during)

    def sprint(self, sprint_scan, ms, *, during=None, until=None):
        chord = ['W', 'LAlt' if sprint_scan == 56 else sprint_scan]

        def send(scan, up):
            if scan == sprint_scan:
                self.bridge.state['sprinting'] = not up and self.fault != 'unconfirmed_sprint'
                if not up:
                    self.events.append(chord)
                    self.bridge.last_input = chord
                    self.bridge.trace.append(('input', chord))
        sender = _f2(4242, foreground_pid=lambda: self.guard() or 4242, send_scan=send, sleep=self.clock.sleep, clock=self.clock.monotonic,
            epoch=self.clock.epoch)
        try:
            sender.sprint(sprint_scan, ms, during=during, until=until)
        finally:
            self.key_events, self.sent = (sender.key_events, self.sent + sender.sent)

    def button(self, name, ms, *, during=None):
        s = self.bridge.state
        s['attack_state'] = 1 if name == 'left' and self.fault != 'unconfirmed_attack' else 0
        s['blocking'] = name == 'right' and s['left_empty'] and (self.fault != 'unconfirmed_block')
        s['casting_flames'] = name == 'right' and s['flames_left'] and (self.fault != 'unconfirmed_cast')
        try:
            self.action(name, ms, during)
        finally:
            s.update(attack_state=0, blocking=False, casting_flames=False)

    def mouse(self, dx, dy, steps=10):
        self.action((dx, dy), 100)
        self.bridge.state['pitch'] = max(self.bridge.pitch_floor, min(1.5, self.bridge.state['pitch'] + dy * self.bridge.pitch_per_pixel))

def drop_hold(sender, name, ms, during):
    try:
        sender.action(name, ms, during)
    finally:
        sender.bridge.state.update(attack_state=0, blocking=False, casting_flames=False)

def swallow_first_r(orig_key, armed, count):

    def key_hook(sender, name, ms=80, *, during=None):
        if name == 'R' and armed[0]:
            count[0] += 1
            if count[0] == 1:
                sender.sent += 1
                sender.events.append('R')
                sender.clock.sleep(ms / 1000.0)
                return
        return orig_key(sender, name, ms, during=during)
    return key_hook

class ActionQAOffline(unittest.TestCase):

    def ra(self, bf, **kw):
        return self.run_actions(bridge_factory=bf, **kw)

    @unittest.skipUnless(os.name == 'nt', 'Windows process handle semantics')
    def test_fast_pid_probe_and_fallback_preserve_identity_and_exit_checks(self):
        Fn = type('Fn', (), {'__init__': lambda s, f: setattr(s, 'f', f), '__call__': lambda s, *a: s.f(*a)})
        for name, statuses, open_ok, query_ok, fallback, expected in (('SkyrimSE.exe', [258, 258], True, True, set(), True),
            ('other.exe', [258, 258], True, True, {42}, False), ('SkyrimSE.exe', [0], True, True, {42}, False),
            ('SkyrimSE.exe', [258, 0], True, True, {42}, False), ('', [], False, True, {42}, True), ('', [258], True, False, set(), False)):
            vals = iter(statuses)
            kernel = SimpleNamespace(OpenProcess=Fn(lambda *_: 42 if open_ok else 0), WaitForSingleObject=Fn(lambda *_: next(vals)),
                QueryFullProcessImageNameW=Fn(lambda _h, _f, out, _s, n=name, q=query_ok: (setattr(out, 'value', 'C:\\Games\\' + n) if q else None, q)[1]),
                CloseHandle=Fn(lambda *_: True))
            with self.subTest(name=name, statuses=statuses), po(wq.ctypes, 'WinDLL', kernel):
                ae(expected, wq._skyrim_pid_alive(42, lambda: fallback))

    def run_actions(self, fault='none', *, bridge_factory=None, slow_health=False, logs=None):
        clock = _f1()
        n = [0]
        bridge = bridge_factory(clock) if bridge_factory else Bridge(clock)
        sender = Sender(bridge, clock, fault)
        if fault in {'combat', 'actor_target'}:
            bridge.state['in_combat' if fault == 'combat' else 'aim_actor'] = True
        if fault == 'nonstandard_keys':
            bridge.state['bindings_standard'] = False

        def capture(label):
            n[0] += 1
            frame = _f4(label)
            if fault == 'unreadable' and n[0] > 1:
                return {'error': 'missing'}
            if fault != 'static':
                frame['image']['grid'] = [v + n[0] for v in sub2(frame, 'image', 'grid')]
            if fault == 'deadline' and n[0] > 1:
                clock.sleep(wq.ACTION_QA_BUDGET_S + 1)
            return frame
        return (wq.run_action_qa(sender, bridge, capture=capture, health_check=lambda: (clock.sleep(2) if slow_health else None, fault == 'crash'
            and sender.sent > 0)[1], process_alive=lambda: True, window_state=lambda: {'window_found': fault != 'unknown_window', 'hung': fault == 'hung'},
            logs=logs or (lambda: {'status': 'FAIL' if fault == 'log_error' else 'UNVERIFIED' if fault == 'missing_log' else 'PASS'}),
            clock=clock.monotonic, sleep=clock.sleep), sender, bridge)

    def run_locomotion(self, fault='none', *, logs=None, **scenarios):
        return self.run_actions(fault, logs=logs, bridge_factory=lambda clock: LocomotionBridge(clock, **scenarios))

    def predrawn_run(self, drawn_for_count):
        holder = []
        return self.ra(lambda clock: (holder.append(WeaponBridge(clock, draw=lambda age,
            reply: (lambda v: {'ready_weapon_input_enabled': v[1] if isinstance(v, tuple) else True,
            'weapon_drawn': v[0] if isinstance(v, tuple) else v})(drawn_for_count(sum((1 for k, s in holder[0].trace if (k, s) == ('input', 'R'))))))),
            holder[-1])[1])

    def test_locomotion_permissions_budgets_and_fixtures(self):
        _s0 = self.run_locomotion
        result, sender, bridge = _s0(jump=lambda a, r: r.update(jump_input_enabled=a >= 1, sprint_input_enabled=True, ready_weapon_input_enabled=False),
            sprint=lambda a, r: r.update(jump_input_enabled=False, sprint_input_enabled=a >= 3, ready_weapon_input_enabled=False,
            sprint_scan=42 if a >= 3 else 56))
        at((result['status'], (timing := sub2(sub2(result, 'groups', 1), 'input', -1))['forward_lead_ms'], timing['hold_ms'], sender.events[:3],
            sender.events.count('Space'), [e for e in sender.events if isinstance(e, list)],
            sub2(sub2(result, 'groups', 1), 'during', 'sprinting')) == ('PASS', 300, 2000, ['F', 'Space', (chord := ['W', 42])], 1, [chord], True)
            and result['limit_s'] <= 300 and (timing['observe_limit_ms'] <= 9500))
        for phase, flag, event in (_jt('["jump","jump_input_enabled","Space"]'), ('sprint', 'sprint_input_enabled', chord)):
            ae(_jt('[false,true,false]'), (sub2((before := [s for kind, s in bridge.trace[:bridge.trace.index(('input', event))] if kind == phase]), 0,
                flag), sub2(before, -1, flag), sub2(before, -1, 'ready_weapon_input_enabled')))
        for phase, field, allowed in _jl('[["jump","jump_input_enabled",["F"]],["sprint","sprint_input_enabled",["F","Space"]]]'):
            for mask in ({}, {field: False}, {field: None}, {field: 1}, {field: 'true'}):
                with self.subTest(phase=phase, mask=mask):
                    res, snd, br = _s0(**{phase: lambda a, r, f=field, m=mask: (r.pop(f, None), r.update(m))})
                    at((*gv(res, 'status failed_group'), snd.events) == ('UNVERIFIED', 'jump_sprint', allowed)
                        and res['elapsed_s'] - br.phase_starts[phase] <= 9.85, res.get('reason'))
            with self.subTest(budget_phase=phase), pn(wq, 'ACTION_QA_BUDGET_S', 4):
                res, snd, _ = _s0(**{phase: lambda a, r, field=field: r.update({field: a >= 6})})
                at((*gv(res, 'status failed_group'), snd.events) == ('UNVERIFIED', 'jump_sprint', allowed) and res['elapsed_s'] <= 4.15, res.get('reason'))
            with self.subTest(unsafe_phase=phase):
                interrupted = [False]
                res, snd, br = _s0(**{phase: lambda age, r, f=field, i=interrupted: (r.__setitem__(f, i[0]),
                    (r.__setitem__('menu_blocked', True), i.__setitem__(0, True)) if age >= 0.3 and (not i[0]) else None)})
                ae(('UNVERIFIED', 'jump_sprint', allowed, True, True), (*gv(res, 'status failed_group'), snd.events, interrupted[0],
                    sub2([s for k, s in br.trace if k == phase], -1, 'menu_blocked')), res.get('reason'))
        res, snd, _ = _s0(jump=lambda a, r: r.update(jump_input_enabled=a >= 4), sprint=lambda a, r: r.update(sprint_input_enabled=a >= 7))
        at((*gv(res, 'status failed_group'), snd.events) == _jt('["UNVERIFIED","jump_sprint",["F","Space"]]')
            and sub2(res, 'groups', -1)['ended_s'] - sub2(res, 'groups', -1)['started_s'] <= 10.8)
        orig = LocomotionBridge.request
        for label, sleep_s, jump_at, exp in _bx('["\\u0001T",["\\u0001T","slow",3,8,["\\u0001T","UNVERIFIED",null,["F","Space"]]],["\\u0001T","late",0.45,8.7,["\\u0001T","UNVERIFIED","S'
            'PRINT_OBSERVATION_DEADLINE",["F","Space",["W","LAlt"]]]]]'):
            seen = []
            with pn(LocomotionBridge, 'request', lambda br, cmd, _lbl=label, _s=sleep_s, _seen=seen,
                **kw: ((_seen.append(kw['timeout']), br.clock.sleep(_s)) if cmd == 'state'
                and (br.last_input == 'Space' if _lbl == 'slow' else br.state['sprinting']) and (not _seen) else None, orig(br, cmd, **kw))[1]):
                res, snd, _ = _s0(jump=lambda a, r, ja=jump_at: r.update(jump_input_enabled=a >= ja))
            at((res['status'], snd.events, len(seen)) == (exp[0], exp[2], 1) and seen[0] < (3 if label == 'slow' else 0.41))
            if exp[1]:
                ae(exp[1], res['reason'])
            if label == 'late':
                at(sub2(sub2(res, 'groups', -1), 'input', -1)['observe_limit_ms'] > 450)
        lines = []
        res, snd, _ = _s0('unconfirmed_sprint', jump=lambda a, r: r.update(jump_input_enabled=a >= 2), sprint=lambda a,
            r: r.update(sprint_input_enabled=a >= 2), held=lambda age, r: (r.__setitem__('running', True),
            lines.append('event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[] value=1 held_duration=0') if not lines else None,
            lines.append('event=QA_INPUT_EVENT device=keyboard id_code=56 user_event=[Sprint] value=1 held_duration=3') if age >= 3
            and len(lines) == 1 else None, r.__setitem__('sprinting', 1) if age >= 3.5 else None),
            logs=lambda: {'status': 'PASS', 'input_trace': {'lines': list(lines)}})
        at((*gv(res, 'status failed_group'), snd.events, (row := sub2(res, 'groups', -1))['failing_criterion'],
            len(sub2(row, 'runtime_logs', 'input_trace')['lines'])) == _jt('["UNVERIFIED","jump_sprint",["F","Space",["W","LAlt"]],"sprinting_true",2]')
            and any((s['running'] is True and s['sprinting'] is False for s in row['state_samples']))
            and (not any((s['sprinting'] is True for s in row['state_samples']))) and (row['ended_s'] - row['started_s'] <= 10.8))
        for case in rjson(ROOT / 'tests/fixtures/action_qa/cases.json')['cases']:
            with self.subTest(fault=case['fault']):
                res, _, _ = self.run_actions(case['fault'])
                ae((case['status'], 'REVIEW_REQUIRED'), gv(res, 'status animation_review'), res.get('reason'))
                if case['fault'] != 'deadline':
                    at(res['elapsed_s'] < 90)

    def test_sprint_timeouts_bindings_and_keys(self):
        _t0 = self.run_actions
        orig = Bridge.request
        for persistent in (False, True):
            missed = []

            def req(br, cmd, *, guard=None, timeout=3, persistent=persistent, missed=missed):
                if cmd == 'state' and br.state['sprinting'] and (persistent or not missed):
                    missed.append(timeout)
                    br.clock.sleep(timeout)
                    raise _f0('NATIVE_REPLY_TIMEOUT')
                return orig(br, cmd, guard=guard, timeout=timeout)
            with pn(Bridge, 'request', req), pn(Bridge, 'await_state', PollingBridge.await_state):
                res, snd, _ = _t0()
            ae(_jt('["UNVERIFIED","NATIVE_STATE_UNVERIFIED",2,1]') if persistent else ('PASS', [wq.NATIVE_REQUEST_TIMEOUT_S], 1, True),
                (*gv(res, 'status reason'), len(missed), snd.events.count(['W', 'LAlt'])) if persistent else (res['status'], missed,
                snd.events.count(['W', 'LAlt']), sub2(sub2(res, 'groups', 1), 'during', 'sprinting')))
        for seconds in (3.0, 5.0):
            with self.subTest(seconds=seconds), pn(Bridge, 'request', lambda br, cmd, *, guard=None, timeout=3,
                sec=seconds: (at(round(timeout * 1000000000.0) >= round(sec * 1000000000.0)), br.clock.sleep(min(sec, timeout)), br.latencies_s.append(sec),
                orig(br, cmd, guard=guard, timeout=timeout))[3]):
                res, _, _ = _t0()
                at((res['status'], *gv(res['native_latency'], 'max_s p50_s'), sub2(sub2(res, 'groups', 1), 'during', 'sprinting')) == ('PASS', seconds,
                    seconds, True) and res['elapsed_s'] > 70 and (sub2(res, 'native_latency', 'count') >= 30))
        orig_run = wq.run_action_qa
        checks = []
        with pn(wq, 'run_action_qa', lambda s, b, **kw: orig_run(s, b, **{**kw,
            'health_check': lambda: (checks.append(('health', b.state['sprinting'])), b.clock.sleep(4.2), False)[2],
            'process_alive': lambda: (checks.append(('alive', b.state['sprinting'])), b.clock.sleep(1.5), True)[2]})):
            res, _, _ = _t0()
        at(res['status'] == 'PASS' and any((s['sprinting'] is True for s in sub2(res, 'groups', 1)['state_samples'])) and checks and res['within_budget']
            and (not any((h for _, h in checks))))
        tid = 'a' * 32
        rid = 'b' * 32

        def nonce_req(br, cmd, *, guard=None, timeout=3):
            if not hasattr(br, 'stage_timings'):
                br.stage_timings = []
            if cmd == 'state' and br.state['sprinting'] and (not getattr(br, 'missed', False)):
                br.missed, start = (True, br.clock.monotonic())
                br.clock.sleep(timeout)
                br.stage_timings.append(mk('command request_id result started_monotonic_s elapsed_s', cmd, tid, 'TIMEOUT', start, timeout))
                raise _f0('NATIVE_REPLY_TIMEOUT')
            return dict(orig(br, cmd, guard=guard, timeout=timeout), request_id=rid, command=cmd)
        with pn(Bridge, 'request', nonce_req), pn(Bridge, 'await_state', PollingBridge.await_state):
            res, _, _ = _t0()
        samples = sub2(res, 'groups', 1)['state_samples']
        at((res['status'], sorted((s['t_s'] for s in samples))) == ('PASS', plk(samples, 't_s'))
            and any((s['result'] == 'TIMEOUT' and s['request_id'] == tid for s in samples))
            and any((s['sprinting'] is True and s['request_id'] == rid for s in samples))
            and all(('t_s' in s and 'airborne' in s and ('position' in s) for s in samples)))
        res, _, _ = _t0('unconfirmed_sprint')
        at((res['status'], sub2(res, 'groups', 1)['failing_criterion'], plk(sub2(res, 'groups', 1)['key_events'],
            'direction')) == _jt('["UNVERIFIED","sprinting_true",["down","down","up","up"]]')
            and any((s['sprinting'] is False for s in sub2(res, 'groups', 1)['state_samples'])))
        for scan in (56, 42):
            res, snd, _ = self.ra(lambda c, scan=scan: Bridge(c, sprint_scan=scan))
            at((res['status'], sub2((row := sub2(res, 'groups', 1)), 'input', -1)['sprint_scan']) == ('PASS', scan)
                and (['W', 'LAlt'] if scan == 56 else ['W', scan]) in snd.events and any((s['sprinting'] is True
                and s['sprint_scan'] == scan for s in row['state_samples'])))
        for scan in _jl('[null,true,0,255,4294967295,17,57]'):
            res, snd, _ = self.ra(lambda c, scan=scan: Bridge(c, sprint_scan=scan))
            at(gv(res, 'status reason') == ('UNVERIFIED', 'SPRINT_BINDING_UNVERIFIED') and (not any((isinstance(e, list) for e in snd.events))))
        clock = _f1()
        events = []
        held = set()
        snd = _f2(4242, foreground_pid=lambda: 4242, send_scan=lambda sc, up: (events.append((sc, up, clock.monotonic())),
            held.discard(sc) if up else held.add(sc)), sleep=clock.sleep, clock=clock.monotonic, epoch=clock.epoch)
        snd.sprint(42, 2000, during=lambda: (ae({17, 42}, held), events.append(('observe', False, clock.monotonic())), clock.sleep(9.5)))
        at((events[0][:2], events[1][:2], sub2(events, 2, 0), [e[:2] for e in events[-2:]], bool(held),
            plk(snd.key_events,
            'direction')) == _bx('["\\u0001T",["\\u0001T",17,false],["\\u0001T",42,false],"observe",[["\\u0001T",42,true],["\\u0001T",17,true]],false,["down","down","up",'
            '"up"]]') and sub2(events, 1, 2) - sub2(events, 0, 2) >= 0.3 and (sub2(snd.key_events, 2, 'monotonic_s') - sub2(snd.key_events, 1, 'monotonic_s') > 9.5) and all((e['result'] == 'SENT' and 'epoch_s' in e for e in snd.key_events)))
        for remaining, expected in _bx('["\\u0001T",["\\u0001T",0.2,[]],["\\u0001T",0.4,[["\\u0001T",17,false],["\\u0001T",17,true]]]]'):
            c2 = _f1()
            edges = []
            s2 = _f2(4242, foreground_pid=lambda: 4242, send_scan=lambda sc, up: edges.append((sc, up)), sleep=lambda s: c2.sleep(s + 0.2),
                clock=c2.monotonic, epoch=c2.epoch)
            with self.assertRaisesRegex(wq.ActionQAError, 'SPRINT_OBSERVATION_DEADLINE'):
                s2.sprint(56, 2000, until=c2.monotonic() + remaining)
            ae(expected, edges)
        ev_err = []
        s3 = _f2(4242, foreground_pid=lambda: 4242, send_scan=lambda sc, up: (ev_err.append((sc, up)),
            (_ for _ in ()).throw(OSError('injection rejected')) if sc == 56 and (not up) else None), sleep=lambda _: None)
        with self.assertRaisesRegex(OSError, 'injection rejected'):
            s3.sprint(56, 2000, during=lambda: None)
        _eq(_bx('[["\\u0001T",17,false],["\\u0001T",56,false],["\\u0001T",56,true],["\\u0001T",17,true]]'), _jl('["SENT","ERROR","SENT","SENT"]'), ev_err,
            plk(s3.key_events, 'result'))
        res, _, _ = _t0()
        grp = sub2(res, 'groups', 1)
        smp = next((s for s in grp['state_samples'] if s['sprinting'] is True))
        at((res['status'], plk(grp['key_events'], 'direction'), grp['key_events_dropped']) == _jt('["PASS",["down","down","up","up"],0]')
            and sub2(grp, 'key_events', 1)['t_s'] <= smp['t_s'] <= sub2(grp, 'key_events', 2)['t_s'])
        res, _, _ = self.ra(lambda c: Bridge(c, stamina_valid=True, stamina_current=73.0, stamina_max=100.0, moving_forward=True, walking=False,
            sneaking=False, swimming=False, sitting=False, staggered=False, control_map_present=True, movement_controls_enabled=True))
        s = next((x for x in sub2(res, 'groups', 1)['state_samples'] if x['sprinting'] is True))
        at((res['status'], *gv(s, 'stamina_current stamina_max movement_controls_disabled stamina_depleted')) == _jt('["PASS",73.0,100.0,false,false]')
            and s['stamina_valid'] and s['movement_controls_enabled'] and s['moving_forward'])
        res, _, _ = self.ra(lambda c: Bridge(c, stamina_valid=False, stamina_current=0.0, control_map_present=False, movement_controls_enabled=False))
        s = next((x for x in sub2(res, 'groups', 1)['state_samples'] if x['sprinting'] is True))
        ae((None, None), gv(s, 'movement_controls_disabled stamina_depleted'))

    @unittest.skipUnless(os.name == 'nt', 'Windows SendInput structure')
    def test_failed_sendinput_is_not_silently_accepted(self):
        lib = mock.Mock()
        lib.SendInput.return_value = 0
        with po(wq.ctypes, 'WinDLL', lib), self.assertRaisesRegex(OSError, 'SendInput scan code failed'):
            wq._send_scan(56, False)
        _eq(1, _jt('[0,56,8]'), (ev := lib.SendInput.call_args.args)[0], (ev[1]._obj.ki.wVk, ev[1]._obj.ki.wScan, ev[1]._obj.ki.dwFlags))

    def test_health_combat_and_action_order(self):
        orig_run = wq.run_action_qa
        orig_req = Bridge.request
        snaps = []
        dup = lambda: (_ for _ in ()).throw(AssertionError('separate process/health enumeration'))
        with pn(wq, 'run_action_qa', lambda s, b, **kw: orig_run(s, b, **{**kw,
            'health_and_process': lambda: (snaps.append({4242}), (False, 4242 in snaps[-1]))[1], 'health_check': dup, 'process_alive': dup})):
            res, _, _ = self.run_actions()
        _eq('PASS', len(snaps), res['status'], sub2(sub2(res, 'native_latency', 'guard_components'), 'health_and_process', 'count'))
        with pn(wq, 'run_action_qa', lambda s, b, **kw: orig_run(s, b, **{**kw,
            'health_and_process': lambda: (False, not b.state.get('exit_after_health', False))})), pn(Bridge, 'request', lambda br, cmd,
            **kw: ((reply := orig_req(br, cmd, **kw)), br.state.__setitem__('exit_after_health', True) if cmd == 'equipment_restore' else None, reply)[2]):
            res, _, _ = self.run_actions()
        ae(('FAIL', 'GAME_HEALTH_FAILED'), gv(res, 'status reason'))
        for bf, check_idx in ((BlockWakesBystanderBridge, True), (PollingBlockWakesBridge, False)):
            res, _, br = self.ra(bf)
            at(res['status'] == 'PASS' and 'combat_quiet' in br.calls and (not check_idx
                or br.calls.index('combat_quiet') < len(br.calls) - 1 - br.calls[::-1].index('flames')))
        res, _, br = self.run_actions()
        at((res['status'], plk((groups := res['groups']), 'name'), len(res['frame_sequence']), br.calls[-1], res['claim'],
            sub2(groups, -1,
            'after')['weapon_drawn']) == _jt('["PASS",["third_person","jump_sprint","draw_sword","light_attacks","power_attack","block","flames","sheathe_first_person"],9,"equipment_'
            'restore","exercised_actions_observed_stability",false]') and sub2(groups, 5, 'during')['left_empty'] and sub2(groups, 5, 'during')['blocking'] and sub2(groups, 6, 'during')['casting_flames'] and sub2(groups, -1, 'after')['first_person'] and all(((r['aim_mode'], sub2(r, 'aim', 'aim_actor'), sub2(r, 'camera_during', 'third_person')) == _jt('["level_clear",false,true]') and sub2(r, 'aim', 'pitch') > -1.1 and (abs(sub2(r, 'camera_during', 'pitch') - sub2(r, 'camera_during', 'target_pitch')) <= 0.35) for r in groups[3:7])))

    def test_weapon_transitions_and_predrawn(self):
        _s0 = self.ra
        delayed = lambda init: lambda age, _: init if age < 0.75 else {'ready_weapon_input_enabled': True}
        for draw, sheathe in (((masked := {'ready_weapon_input_enabled': False}), {}), ({}, masked)):
            res, snd, br = _s0(lambda c, d=draw, s=sheathe: WeaponBridge(c, draw=delayed(d), sheathe=delayed(s)))
            ae(('PASS', 2), (res['status'], len((toggles := [i for i, e in enumerate(br.trace) if e == ('input', 'R')]))), snd.events)
            for i, phase, source in zip(toggles, ('draw', 'sheathe'), (False, True)):
                before = [s for kind, s in br.trace[:i] if kind == phase]
                at(any((s.get('ready_weapon_input_enabled') is not True for s in before))
                    and (before[-1].get('ready_weapon_input_enabled'), sub2(before, -1, 'weapon_drawn')) == (True, source))
        for mask in _jl('[{},{"ready_weapon_input_enabled":false},{"ready_weapon_input_enabled":null},{"ready_weapon_input_enabled":1},{"ready_weapon_input_enabl'
            'ed":"true"}]'):
            res, snd, _ = _s0(lambda c, m=mask: WeaponBridge(c, draw=lambda a, r: m))
            at(gv(res, 'status failed_group') == ('UNVERIFIED', 'draw_sword') and 'R' not in snd.events
                and (res['elapsed_s'] - sub2(res, 'groups', -1)['started_s'] <= 12.15))
        for phase, group, count in _jl('[["draw","draw_sword",1],["sheathe","sheathe_first_person",3]]'):
            res, snd, _ = self.run_actions('ignored_' + phase, bridge_factory=lambda c,
                ph=phase: WeaponBridge(c, **{ph: lambda a, _: {'ready_weapon_input_enabled': a >= 5}}))
            at((*gv(res, 'status failed_group'), snd.events.count('R'), snd.events[-1]) == ('UNVERIFIED', group, count, 'R')
                and res['elapsed_s'] - sub2(res, 'groups', -1)['started_s'] <= 12.15)
        with pn(wq, 'ACTION_QA_BUDGET_S', 8):
            res, snd, _ = _s0(lambda c: WeaponBridge(c, draw=lambda a, r: {'ready_weapon_input_enabled': a >= 6}))
        at(gv(res, 'status failed_group') == ('UNVERIFIED', 'draw_sword') and 'R' not in snd.events and (res['elapsed_s'] <= 8.15))
        for phase, group, count, invalid in _jl('[["draw","draw_sword",0,{"weapon_drawn":null}],["draw","draw_sword",0,{"left_empty":false}],["sheathe","sheathe_first_person",1,{"weapon'
            '_drawn":false}],["sheathe","sheathe_first_person",1,{"sword_right":false}],["sheathe","sheathe_first_person",1,{"flames_left":false}]]'):
            res, snd, _ = _s0(lambda c, ph=phase, inv=invalid: WeaponBridge(c,
                **{ph: lambda age, _: {'ready_weapon_input_enabled': False} if age < 0.25 else dict(inv, ready_weapon_input_enabled=True)}))
            ae(('UNVERIFIED', group, count), (*gv(res, 'status failed_group'), snd.events.count('R')))
        res, _, _ = self.predrawn_run(lambda n: n != 1)
        _eq('PASS', 'draw_sword', 2, {'t_s', 'request_id'}, True, res['status'], (g := sub2(res, 'groups', 2))['name'],
            sum((1 for i in g['input'] if i.get('key') == 'R')), set(g['predrawn']), sub2(g, 'after', 'weapon_drawn'))
        seen = {'after_r': 0}
        res, snd, _ = self.predrawn_run(lambda n: True if n == 0 else (seen.__setitem__('after_r', seen['after_r'] + 1),
            (False, False) if seen['after_r'] == 1 else (True, True))[1])
        ae(_jt('["UNVERIFIED","draw_sword","WEAPON_TOGGLE_SOURCE_UNVERIFIED",1]'),
            (*gv(res, 'status failed_group'), sub2(res, 'groups', -1)['reason'], snd.events.count('R')))
        res, snd, _ = self.predrawn_run(lambda n: True)
        ae(_jt('["UNVERIFIED","draw_sword",1]'), (*gv(res, 'status failed_group'), snd.events.count('R')))
        res, _, _ = self.run_actions()
        at((res['status'], sum((1 for i in sub2(res, 'groups', 2)['input'] if i.get('key') == 'R'))) == ('PASS', 1)
            and 'predrawn' not in sub2(res, 'groups', 2))
        res, snd, _ = _s0(lambda c: WeaponBridge(c, sheathe=lambda a, r: _jl('{"weapon_drawn":false,"ready_weapon_input_enabled":true}')))
        at((*gv(res, 'status failed_group'), sub2(res, 'groups', -1).get('weapon_state_at_start'),
            snd.events.count('R')) == _jt('["UNVERIFIED","sheathe_first_person","sheathed",4]')
            and sub2(res, 'groups', -1)['reason'] != 'WEAPON_TOGGLE_SOURCE_UNVERIFIED')
        Responsive = type('Responsive', (WeaponBridge,), {'request': lambda self, cmd,
            **kw: ((reply := WeaponBridge.request(self, cmd, **kw)), self.state.__setitem__('weapon_drawn', False) if reply['casting_flames'] else None,
            reply)[2]})
        res, snd, _ = _s0(Responsive)
        ae(_jt('["sheathe_first_person","sheathed",2]'), (sub2(res, 'groups', -1)['name'], sub2(res, 'groups', -1).get('weapon_state_at_start'),
            snd.events.count('R') - 1))
        for after_toggle in (False, True):
            was_unsafe = [False]

            def interrupted(age, reply, at=after_toggle, wu=was_unsafe):
                if at and (not reply['weapon_drawn']):
                    return {'ready_weapon_input_enabled': True}
                if not at and age < 0.25:
                    return {'ready_weapon_input_enabled': False}
                if not wu[0]:
                    wu[0] = True
                    return _jl('{"menu_blocked":true,"weapon_drawn":false,"ready_weapon_input_enabled":false}')
                return {'ready_weapon_input_enabled': True}
            res, snd, br = _s0(lambda c, fn=interrupted: WeaponBridge(c, draw=fn))
            blocked = next((i for i, (kind, s) in enumerate(br.trace) if kind == 'draw' and s['menu_blocked']))
            at((*gv(res, 'status failed_group'), snd.events.count('R')) == ('UNVERIFIED', 'draw_sword', int(after_toggle))
                and (not any((kind == 'input' for kind, _ in br.trace[blocked + 1:]))))

    def test_camera_and_aim_controls(self):
        _t0 = self.run_actions
        res, snd, _ = (_0 := self.ra)(lambda c: Bridge(c, first_person=False, third_person=True))
        at((res['status'], *gv((g0 := sub2(res, 'groups', 0)), 'input inputs_sent'), snd.events.count('F'),
            sub2(g0, 'after', 'third_person')) == _jt('["PASS",[],0,1,true]') and all(('first_person' in s
            and 'third_person' in s for s in g0['state_samples'])))
        res, snd, _ = _t0('static', bridge_factory=lambda c: Bridge(c, first_person=False, third_person=True))
        at(gv(res, 'status reason') == ('UNVERIFIED', 'ACTION_FRAME_UNCHANGED') and 'F' not in snd.events)
        UnknownCamera = type('UnknownCamera', (Bridge,), {'request': lambda self, cmd,
            **kw: ((r := Bridge.request(self, cmd, **kw)), r.update(first_person=False, third_person=False) if len(self.calls) == 2 else None, r)[2]})
        res, snd, _ = _0(UnknownCamera)
        at(gv(res, 'status reason') == ('UNVERIFIED', 'CAMERA_STATE_UNVERIFIED') and 'F' not in snd.events)
        orig_key = Sender.key
        with pn(Sender, 'key', lambda s, n, ms=80, *, during=None: s.action(n, ms, during) if n == 'F' else orig_key(s, n, ms, during=during)):
            res, snd, _ = _t0()
        ae(_jt('["UNVERIFIED",2,"third_person_true"]'), (res['status'], snd.events.count('F'), sub2(res, 'groups', 0)['failing_criterion']))
        holder = []
        at_press = []

        class LoadingBridge(PollingBridge):
            loading = 0

            def request(self, cmd, **kw):
                if cmd == 'state' and (not self.calls.count('state')):
                    self.loading = 25
                if cmd == 'state' and self.loading:
                    self.loading -= 1
                    self.state.update(jump_input_enabled=False, ready_weapon_input_enabled=False)
                elif cmd == 'state':
                    self.state.update(jump_input_enabled=True, ready_weapon_input_enabled=True)
                return super().request(cmd, **kw)
        with pn(Sender, 'key', lambda s, n, ms=80, *, during=None: (at_press.append(holder[0].state['jump_input_enabled']) if n == 'F' else None,
            orig_key(s, n, ms, during=during))[1]):
            res, _, _ = _0(lambda c: holder.append(LoadingBridge(c)) or holder[0])
        at(res['status'] == 'PASS' and at_press and all(at_press))

        class OutageBridge(PollingBridge):
            loading = 0

            def request(self, cmd, **kw):
                if cmd == 'state' and (not self.calls.count('state')):
                    self.loading = 8
                if cmd == 'state' and self.loading:
                    self.loading -= 1
                    self.state.update(jump_input_enabled=False)
                    if not self.loading:
                        self.state.update(jump_input_enabled=True, first_person=False, third_person=True)
                return super().request(cmd, **kw)
        res, snd, _ = _0(OutageBridge)
        _eq('PASS', 1, res['status'], snd.events.count('F'))
        res, snd, _ = _0(type('StuckBridge', (PollingBridge,), {'request': lambda self, cmd,
            **kw: (self.state.update(ready_weapon_input_enabled=False), PollingBridge.request(self, cmd, **kw))[1]}))
        at(res['status'] == 'UNVERIFIED' and 'F' not in snd.events)
        ignored = []
        with pn(Sender, 'key', lambda s, n, ms=80, *, during=None: (ignored.append(True), s.action(n, ms, during))[1] if n == 'F'
            and (not ignored) else orig_key(s, n, ms, during=during)), pn(Bridge, 'await_state', PollingBridge.await_state):
            res, snd, _ = _t0()
        at((res['status'], snd.events.count('F')) == ('PASS', 3) and 'failing_criterion' not in sub2(res, 'groups', 0)
            and any((s['third_person'] is False for s in sub2(res, 'groups', 0)['state_samples']))
            and any((s['third_person'] is True for s in sub2(res, 'groups', 0)['state_samples'])))
        res, snd, _ = _t0()
        at((res['status'], len(res['frame_sequence'])) == ('PASS', 9) and (not any((isinstance(e, tuple) for e in snd.events)))
            and all(((g['name'] == 'sheathe_first_person' or (g.get('camera_level') is not None and sub2(g, 'camera_level', 'third_person') is True
            and (abs(sub2(g, 'camera_level', 'pitch') - sub2(g, 'camera_level', 'target_pitch')) <= 0.13)))
            and (g['name'] not in {'light_attacks', 'power_attack', 'block', 'flames'}
            or (g['aim_mode'] == 'level_clear' and g['screenshot'] is not None)) for g in res['groups'])))
        start = 0.1984052
        step = 1.1999999
        for orientation, expected_pitches in (_jt('[1,[-1.0015947,-1.5]]'), (-1, [1.3984051, start, -1.0015947, -1.5])):
            res, _, br = _0(lambda c, o=orientation: ActorInLineBridge(c, pitch=start, pitch_per_pixel=o * step / 1600))
            light = next((g for g in res['groups'] if g['name'] == 'light_attacks'))
            before = br.trace[:br.trace.index(('input', 'left'))]
            moves = [i for i, (k, e) in enumerate(before) if k == 'input' and isinstance(e, tuple)]
            ae(('PASS', len(expected_pitches), ('state', start), sub2(before, -1, 1), True, False),
                (light['status'], len(moves), before[moves[0] - 1], *gv(light['aim'], 'pitch aim_known aim_actor')))
            for i, exp in zip(moves, expected_pitches):
                ae('state', sub2(before, i + 1, 0))
                self.assertAlmostEqual(exp, sub2(before, i + 1, 1))
        res, _, _ = _0(type('Drift', (Bridge,), {'request': lambda self, cmd, **kw: (self.state.__setitem__('pitch',
            1.2) if self.state['attack_state'] > 0 else None, Bridge.request(self, cmd, **kw))[1]}))
        ae(_jt('["UNVERIFIED","CAMERA_NOT_LEVEL_DURING_ACTION","light_attacks"]'), gv(res, 'status reason failed_group'))
        res, snd, _ = _0(lambda c: Bridge(c, pitch=-1.1))
        at(res['status'] == 'PASS' and 'left' in snd.events and (not any((isinstance(e, tuple) for e in snd.events))))
        for opts in _jt('[{"pitch_floor":-1.09,"aim_actor":true},{"pitch":-1.2,"aim_known":false}]'):
            res, snd, br = _0(lambda c, opts=opts: Bridge(c, **opts))
            at(gv(res, 'status failed_group reason') == _jt('["UNVERIFIED","light_attacks","AIM_AWAY_FROM_NPCS_UNVERIFIED"]')
                and len([e for e in snd.events if isinstance(e, tuple)]) <= 4 and ('left' not in snd.events) and ('right' not in snd.events))
            if 'pitch_floor' in opts:
                ain(('state', opts['pitch_floor']), br.trace)
        res, snd, br = _t0('focus_after_mouse', bridge_factory=ActorInLineBridge)
        at(gv(res, 'status failed_group reason') == _jt('["UNVERIFIED","light_attacks","focus"]') and br.state['pitch'] <= -1.1
            and ('left' not in snd.events) and ('right' not in snd.events))
        for fault in ('actor_target', 'combat'):
            res, snd, _ = _t0(fault)
            at(res['status'] != 'PASS' and 'left' not in snd.events and ('right' not in snd.events))
        for exc in (wq.ForegroundLost('lost'), KeyboardInterrupt()):
            sent = []
            front = [4242]
            s = _f2(4242, foreground_pid=lambda front=front: front[0], send_button=lambda n, up, sent=sent: sent.append((n, up)), sleep=lambda _, exc=exc,
                front=front: (front.__setitem__(0, 999), (_ for _ in ()).throw(exc) if isinstance(exc, KeyboardInterrupt) else None))
            self.assertRaises(type(exc), s.button, 'right', 1000)
            ae(_bx('[["\\u0001T","right",false],["\\u0001T","right",true]]'), sent)
        sent2 = []
        with self.assertRaises(wq.ForegroundLost):
            _f2(4242, foreground_pid=lambda: 999, send_button=lambda *a: sent2.append(a)).button('left')
        ae([], sent2)

    def test_block_retries_once_when_first_hold_drops(self):
        orig_button = Sender.button
        dropped = [False]

        def drop_first_block(sender, name, ms, *, during=None):
            if name == 'right' and sender.bridge.state['left_empty'] and (not dropped[0]):
                dropped[0] = True
                return drop_hold(sender, name, ms, during)
            return orig_button(sender, name, ms, during=during)
        with pn(Sender, 'button', drop_first_block):
            res, _, _ = self.ra(PollingBridge)
        ae(_jt('["PASS",true,true,false,["right","R","R","right"]]'), (res['status'], dropped[0],
            sub2((blk := next((g for g in res['groups'] if g['name'] == 'block'))), 'during', 'blocking'), 'failing_criterion' in blk,
            [i.get('key') or i.get('button') for i in blk['input']]))
        res_fail, _, _ = self.run_actions('unconfirmed_block', bridge_factory=PollingBridge)
        ae(_jt('["UNVERIFIED","block","NATIVE_STATE_UNVERIFIED","block_active",4]'),
            (*gv(res_fail, 'status failed_group reason'), (blk_fail := sub2(res_fail, 'groups', -1))['failing_criterion'], len(blk_fail['input'])))

    def test_drawn_control_outage_recycles_stance_before_next_button(self):
        orig_btn = Sender.button
        orig_key = Sender.key
        armed = [0]
        pa_blocked = [False]
        r_seen = []

        class OutageBridge(PollingBridge):

            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if cmd == 'state' and rep['weapon_drawn'] and (armed[0] >= 2) and (not pa_blocked[0]):
                    pa_blocked[0] = True
                    rep.update(ready_weapon_input_enabled=False, jump_input_enabled=False, last_graph_event='Collision_SRecoil_End_FailSafe')
                return rep

        def key_hook(sender, name, ms=80, *, during=None):
            res = orig_key(sender, name, ms, during=during)
            if name == 'R' and pa_blocked[0]:
                r_seen.append(sender.bridge.state['weapon_drawn'])
            return res

        def btn_hook(sender, name, ms, *, during=None):
            if name == 'left':
                armed[0] += 1
            return drop_hold(sender, name, ms, during) if name == 'left' and ms == 1400 and (r_seen[:2] != [False, True]) else orig_btn(sender, name, ms,
                during=during)
        with pn(Sender, 'button', btn_hook), pn(Sender, 'key', key_hook):
            res, _, _ = self.ra(OutageBridge)
        pa = next((g for g in res['groups'] if g['name'] == 'power_attack'))
        ae(_jt('["PASS",true,[false,true],["R","R","left"]]'), (res['status'], pa_blocked[0], r_seen[:2],
            [i.get('key') or i.get('button') for i in pa['input']]))

    def test_sheathe_retries_r_after_spot_control_outage(self):
        _0 = wq.QA_SPOT
        outage_done = [False]

        class SheatheOutageBridge(PollingBridge):

            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if cmd == 'spot':
                    self.state.update(pos_x=_0['x'], pos_y=_0['y'], pos_z=_0['z'], yaw=_0['yaw'])
                    rep.update(pos_x=_0['x'], pos_y=_0['y'], pos_z=_0['z'], yaw=_0['yaw'])
                    if self.state.get('flames_left') and (not outage_done[0]) and (not hasattr(self, '_outage_end')):
                        self._outage_end = self.clock.monotonic() + 9.0
                if hasattr(self, '_outage_end'):
                    if self.clock.monotonic() < self._outage_end:
                        rep['ready_weapon_input_enabled'] = False
                    else:
                        outage_done[0] = True
                return rep
        key_hook = swallow_first_r(Sender.key, outage_done, (sheathe_r := [0]))
        orig_run = wq.run_action_qa
        with pn(Sender, 'key', key_hook), pn(wq, 'run_action_qa', lambda *a, **k: orig_run(*a, **{**k, 'place_spot': True})):
            res, _, _ = self.ra(SheatheOutageBridge)
        sfp = next((g for g in res['groups'] if g['name'] == 'sheathe_first_person'))
        _eq(_jt('["PASS",true,2]'), 2, (res['status'], outage_done[0], sheathe_r[0]), sum((1 for i in sfp['input'] if i.get('key') == 'R')))

    def test_block_recycle_stance_retries_r_after_control_outage(self):
        orig_btn = Sender.button
        outage_done = [False]

        class BlockOutageBridge(PollingBridge):

            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                if hasattr(self, '_outage_end'):
                    if self.clock.monotonic() < self._outage_end:
                        rep.update(ready_weapon_input_enabled=False, jump_input_enabled=False, sprint_input_enabled=False, blocking=False)
                    else:
                        outage_done[0] = True
                return rep

        def btn_hook(sender, name, ms, *, during=None):
            if name == 'right' and sender.bridge.state['left_empty'] and (not hasattr(sender.bridge, '_outage_end')):
                sender.bridge._outage_end = sender.clock.monotonic() + 9.0
                return drop_hold(sender, name, ms, during)
            return orig_btn(sender, name, ms, during=during)
        key_hook = swallow_first_r(Sender.key, outage_done, (r_cnt := [0]))
        with pn(Sender, 'button', btn_hook), pn(Sender, 'key', key_hook):
            res, _, _ = self.ra(BlockOutageBridge)
        blk = next((g for g in res['groups'] if g['name'] == 'block'))
        _eq(_jt('["PASS",true,4]'), _jl('["right","R","R","R","right"]'), (res['status'], outage_done[0], r_cnt[0]),
            [i.get('key') or i.get('button') for i in blk['input']])

    def test_flames_draws_before_casting_when_equip_sheathes_hands(self):
        orig_btn = Sender.button
        orig_key = Sender.key

        class FlamesDropBridge(PollingBridge):

            def __init__(self, clock, *, outage_in_block=False):
                super().__init__(clock)
                self.outage_in_block = outage_in_block

            def request(self, cmd, **kw):
                rep = super().request(cmd, **kw)
                _v0 = self.state
                if cmd == 'state' and self.outage_in_block and _v0['blocking']:
                    self.outage_in_block = False
                    rep['ready_weapon_input_enabled'] = False
                elif cmd == 'flames':
                    _v0.update(weapon_drawn=False, attack_state=1, busy=3)
                    rep['weapon_drawn'] = False
                elif cmd == 'state' and _v0.get('busy'):
                    _v0.update(busy=_v0['busy'] - 1, attack_state=int(_v0['busy'] > 1))
                return rep

        def btn_require_drawn(sender, name, ms, *, during=None):
            return drop_hold(sender, name, ms,
                during) if name == 'right' and sender.bridge.state['flames_left'] and (not sender.bridge.state['weapon_drawn']) else orig_btn(sender, name,
                ms, during=during)
        for drop_r, outage_in_block, exp in (_bx('["\\u0001T",1,false,["\\u0001T","PASS",true,["R","R","right"]]]'),
            _bx('["\\u0001T",0,true,["\\u0001T","PASS",true,["R","right"]]]'),
            _bx('["\\u0001T",3,false,["\\u0001T","PASS",true,["R","R","R","R","right"]]]'), (9, False, ('UNVERIFIED', 'flames', ['R'] * 6))):
            seen_r = [0]

            def key_hook(sender, name, ms=80, *, during=None, dr=drop_r, sr=seen_r):
                if name == 'R' and sender.bridge.state['flames_left'] and (not sender.bridge.state['weapon_drawn']):
                    sr[0] += 1
                    if sr[0] <= dr or sender.bridge.state['attack_state']:
                        return sender.action(name, ms, during)
                return orig_key(sender, name, ms, during=during)
            with pn(Sender, 'button', btn_require_drawn), pn(Sender, 'key', key_hook):
                res, _, _ = self.ra(lambda c, ob=outage_in_block: FlamesDropBridge(c, outage_in_block=ob))
            flm = next((g for g in res['groups'] if g['name'] == 'flames'))
            seq = [i.get('key') or i.get('button') for i in flm['input']]
            if exp[0] == 'PASS':
                ae(exp, (res['status'], (flm.get('during') or {}).get('casting_flames'), seq))
            else:
                ae((exp[0], exp[1], 'NATIVE_STATE_UNVERIFIED', exp[2]), (*gv(res, 'status failed_group reason'), seq))

    def test_flames_settles_sbf_ready_start_before_polling_or_r(self):

        class ReadyStartBridge(PollingBridge):
            late = False
            at = polled = None

            def request(self, cmd, **kw):
                now = self.clock.monotonic()
                if cmd == 'flames':
                    self.at = self.polled = now
                elif self.at is not None and cmd == 'state':
                    if now - self.polled >= 0.7:
                        self.at = self.state['last_graph_event'] = None
                    self.polled = now
                if self.at is not None:
                    self.state.update(last_graph_event='SBF_ReadyStart', weapon_drawn=self.late and now - self.at < 0.06)
                elif self.polled == now:
                    self.state['weapon_drawn'] = True
                return super().request(cmd, **kw)
        orig_key = Sender.key
        for late in (False, True):
            with self.subTest(late=late), pn(ReadyStartBridge, 'late', late), pn(Sender, 'key', lambda s, name, ms=80, *,
                during=None: s.action(name, ms, during) if name == 'R' and s.bridge.at is not None else orig_key(s, name, ms, during=during)):
                res, _, _ = self.ra(ReadyStartBridge)
                flm = next((g for g in res['groups'] if g['name'] == 'flames'))
                ae(_jt('["PASS",["right"],true]'), (res['status'], [i.get('key') or i.get('button') for i in flm['input']],
                    sub2(flm, 'during', 'weapon_drawn')))

    def test_pre_save_combat_is_quieted_once_then_polled_or_fails_closed(self):
        import inspect, textwrap
        lines = inspect.getsource(wq).split('\n')
        pad = len(lines[(start := next((i for i, l in enumerate(lines) if l.strip() == 'def read_pre_save_state():')))]) - len(lines[start].lstrip())
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= pad))
        for reads, restored, restore_combat, commands, usable, slept in (_jt('[[false],true,false,[],true,0]'),
            _jt('[[true,true,false],true,false,["combat_quiet"],true,2]'), ([True] * 4, True, False, ['combat_quiet'], False, 3),
            ([True] * 4, False, True, ['combat_quiet', 'equipment_restore'], False, 3),
            ([True] * 4, False, False, ['combat_quiet', 'equipment_restore'], True, 3),
            _jt('[[false,true,false],false,true,["equipment_restore","combat_quiet"],true,2]'),
            _jt('[[true,false],false,true,["combat_quiet","equipment_restore"],false,1]')):
            with self.subTest(reads=reads, restored=restored, restore_combat=restore_combat):
                clock = _f1()
                sent = []
                game = ready(equipment_restored=restored)
                left = list(reads)

                def await_state(reply, pred, guard=None):
                    game.update(equipment_restored=True)
                    return dict(game, in_combat=restore_combat)
                ns = mk('read_save_check_state res ui_sender _native_poll_guard time NativeQAError native', lambda: dict(game, in_combat=left.pop(0)), {},
                    SimpleNamespace(guard=None), lambda g: g, clock, _f0, SimpleNamespace(request=lambda cmd, guard=None: sent.append(cmd) or {'ok': True},
                    await_state=await_state))
                exec(textwrap.dedent('\n'.join(lines[start:end])), ns)
                _eq(commands, usable, slept, [], sent, wq.qa_native_ready((out := ns['read_pre_save_state']())) and out['equipment_restored'], clock.now,
                    left)

        def refuse(cmd, guard=None):
            raise _f0('NATIVE_REFUSED')
        ns.update(read_save_check_state=lambda: ready(in_combat=True), native=SimpleNamespace(request=refuse), res={})
        at(ns['read_pre_save_state']()['in_combat'] is True and list(ns['res']) == ['save_check_combat_quiet'])

    def test_console_close_rechecks_scene_drift_once_with_the_strict_proof(self):
        for drifting, status, reason in _bx('["\\u0001T",["\\u0001T",["\\u0001T","closed"],"PASS","SAVE_RELOAD_VERIFIED"],["\\u0001T",["\\u0001T","closed","closed-recheck"],"UNVERIF'
            'IED","SAVE_INPUT_CONSOLE_LEFT_OPEN"]]'):
            with self.subTest(drifting=drifting):
                case = helpers.SaveLoadOffline()
                self.addCleanup(case.doCleanups)
                labels = ['save-check-save-console-' + d for d in drifting]
                res = case._fresh(lambda l, o: helpers._mod_grid(o(l), lambda i, v: v + 10.0 if i >= 80 else v) if l in labels else o(l))
                first = (cmd := sub2(res, 'commands', 'save'))['console_close_first_proof']
                at(first['closed'] is False and first['required_rebound'] < first['baseline_error'] < first['open_error'], first)
                ae((status, reason, status == 'PASS', 1), (*gv(res, 'status reason'), sub2(cmd, 'console_close_proof', 'closed'),
                    case.frames.count('save-check-save-console-closed-recheck')))
        case = helpers.SaveLoadOffline()
        self.addCleanup(case.doCleanups)
        res = case._fresh(setup=lambda: setattr(case.sender, 'close_blocked', True))
        _eq('SAVE_INPUT_CONSOLE_LEFT_OPEN', False, res['reason'], 'save-check-save-console-closed-recheck' in case.frames)

    def check_sheathe_retries(self, bridge, start, cases):
        orig_key = Sender.key
        for drop_sheathe, exp in cases:
            dropped = [0]

            def key_hook(sender, name, ms=80, *, during=None, ds=drop_sheathe, dr=dropped):
                if name == 'R' and sender.bridge.state['flames_left'] and sender.bridge.state['weapon_drawn']:
                    dr[0] += 1
                    if dr[0] <= ds:
                        sender.action(name, ms, during)
                        return
                return orig_key(sender, name, ms, during=during)
            with pn(Sender, 'key', key_hook):
                res, _, _ = self.ra(bridge)
            sfp = next((g for g in res['groups'] if g['name'] == 'sheathe_first_person'))
            r_cnt = sum((1 for i in sfp['input'] if i.get('key') == 'R'))
            ae((exp[0], start, *exp[1:]), (res['status'], sfp.get('weapon_state_at_start'), res.get('failed_group'), r_cnt))
            if exp[0] != 'PASS':
                ae('NATIVE_STATE_UNVERIFIED', res['reason'])

    def test_sheathe_first_person_retries_r_after_sheathed_start(self):
        SheathedEnd = type('SheathedEnd', (PollingBridge,), {'request': lambda self, cmd,
            **kw: ((rep := PollingBridge.request(self, cmd, **kw)), self.state.__setitem__('weapon_drawn', False) if rep['casting_flames'] else None,
            rep)[2]})
        self.check_sheathe_retries(SheathedEnd, 'sheathed',
            _bx('["\\u0001T",["\\u0001T",1,["\\u0001T","PASS",null,3]],["\\u0001T",9,["\\u0001T","UNVERIFIED","sheathe_first_person",4]]]'))

    def test_sheathe_settle_pause_gates_the_native_draw(self):

        class SettleBridge(PollingBridge):
            last_poll = 0.0
            lost = False

            def request(self, command, **kw):
                if command == 'draw':
                    self.lost, self.state['weapon_drawn'] = (self.clock.monotonic() - self.last_poll < 0.59, True)
                elif command == 'state':
                    self.last_poll = self.clock.monotonic()
                if self.lost:
                    self.state['weapon_drawn'] = False
                rep = super().request(command, **kw)
                if rep['casting_flames']:
                    self.state['weapon_drawn'] = False
                return rep
        for skip, exp in _bx('["\\u0001T",["\\u0001T",null,["\\u0001T","PASS",null]],["\\u0001T",0.6,["\\u0001T","UNVERIFIED","sheathe_first_person"]]]'):

            def factory(clock, real=_f1.sleep, skip=skip):
                clock.sleep = lambda s: real(clock, 0 if s == skip else s)
                return SettleBridge(clock)
            res, _, br = self.ra(factory)
            ae((*exp, skip is not None), (res['status'], res.get('failed_group'), br.lost), skip)

    def test_sheathe_first_person_retries_r_after_drawn_flames_end(self):
        self.check_sheathe_retries(PollingBridge, None,
            _bx('["\\u0001T",["\\u0001T",1,["\\u0001T","PASS",null,2]],["\\u0001T",9,["\\u0001T","UNVERIFIED","sheathe_first_person",3]]]'))

    def test_flames_equip_waits_for_delayed_sheathe_before_cast(self):

        class DelayedSheatheBridge(PollingBridge):
            flames_at = None
            dropped = False

            def request(self, command, **kw):
                if command == 'flames':
                    self.flames_at = self.clock.monotonic()
                elif not self.dropped and self.flames_at is not None and (self.clock.monotonic() - self.flames_at >= 0.28):
                    self.dropped, self.state['weapon_drawn'] = (True, False)
                return super().request(command, **kw)
        for skip, want_drawn in _jl('[[null,true],[0.4,false]]'):

            def factory(clock, real=_f1.sleep, skip=skip):
                clock.sleep = lambda s: real(clock, 0 if s == skip else s)
                return DelayedSheatheBridge(clock)
            res, _, _ = self.ra(factory)
            ae(('PASS', want_drawn), (res['status'], sub2(next((g for g in res['groups'] if g['name'] == 'flames')), 'during', 'weapon_drawn')), skip)

class _ChannelBridge(Bridge):

    def __init__(self, clock, ctx, *, on_respond=None, slow_guard_s=0):
        super().__init__(clock)
        self.channel = wq.NativeQAControl(ctx, 4242, clock=clock.monotonic, sleep=clock.sleep)
        self.latencies_s, self.stage_timings, self.seen, self.published, self.lost, self.in_request, self._slow_guard_s = (self.channel.latencies_s,
            self.channel.stage_timings, {}, set(), None, False, slow_guard_s)

        def respond():
            path = self.channel.request_path
            if not path.exists():
                return
            ident, cmd = rtxt(path).split()
            new_req = ident not in self.seen
            first = self.seen.setdefault(ident, clock.monotonic())
            if on_respond and on_respond(self, ident, cmd, first, new_req) is False or clock.monotonic() - first < 0.1:
                return
            self.channel.reply_for(ident).write_text(json.dumps(dict(schema='modops.qa-control.v1', pid=4242, request_id=ident, command=cmd, **self.state)),
                'utf-8')
            self.published.add(ident)
        clock.on_advance = respond

    @property
    def reply_timeouts(self):
        return self.channel.reply_timeouts

    def request(self, command, *, guard=None, timeout=3):
        self.calls.append(command)
        if command == 'flames':
            self.state.update(flames_left=True, left_empty=False)
        elif command == 'equipment_restore':
            self.state.update(equipment_restored=True)
        self.in_request = True
        try:
            return self.channel.request(command, guard=(lambda: (guard() if guard else None,
                self.clock.sleep(self._slow_guard_s) if self._slow_guard_s else None)) if guard or self._slow_guard_s else None, timeout=timeout)
        finally:
            self.in_request = False

    def await_state(self, reply, predicate, **kwargs):
        return self.channel.await_state(reply, predicate, **kwargs)

class NativeTransportOffline(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.clock = _f1()
        self.client = wq.NativeQAControl(self.ctx, 4242, clock=self.clock.monotonic, sleep=self.clock.sleep)
        md(self.client.request_path.parent)

    def reply(self, **changes):
        ident, cmd = rtxt(self.client.request_path).split()
        self.client.reply_for(ident).write_text(json.dumps(dict(schema='modops.qa-control.v1', pid=4242, request_id=ident, command=cmd,
            **ready(**changes))), 'utf-8')

    def _setup_oar(self, enabled=True, installed=True, skse_log='SKSE64 runtime: initialize\n', coc_log='event=QA_PREPARE_VERIFIED\n'):
        skse = Path(self.ctx.ini, 'SKSE')
        if skse_log is not None:
            put(skse / 'skse64.log', skse_log)
        if coc_log is not None:
            put(skse / wq.COC_LOG, coc_log)
        md(self.ctx.profile_dir)
        put(self.pf('modlist.txt'), '+OAR\n' if enabled else '-OAR\n')
        if installed:
            plugin = self.ctx.mo2 / 'mods/OAR/SKSE/Plugins/OpenAnimationReplacer.dll'
            put(plugin, b'fixture')
        return skse

    def test_transport_lost_camera_and_guard_timing(self):
        _0 = self.setUp
        self.clock.on_advance = self.reply
        ae(_jt('[4242,1,[],false]'), (self.client.request('prepare')['pid'], len(self.client.receipts), self.client.cleanup(),
            self.client.request_path.exists()))
        with self.assertRaises(_f0):
            self.client.request('tgm')
        for seconds in (3.0, 5.0):
            _0()
            self.clock.on_advance = lambda s=seconds: self.reply() if self.clock.monotonic() >= s else None
            self.client.request('state')
            _eq(1, [], len(self.client.latencies_s), self.client.cleanup())
            self.assertAlmostEqual(seconds, self.client.latencies_s[0], delta=0.051)
        _0()
        with self.assertRaisesRegex(_f0, 'NATIVE_REPLY_TIMEOUT'):
            self.client.request('state', timeout=0.2)
        _eq(1, [], self.client.reply_timeouts, self.client.latencies_s)
        _0()
        put(self.client.request_path, 'owner data')
        with self.assertRaises(_f0):
            self.client.request('prepare')
        ae('owner data', rtxt(self.client.request_path))
        _0()
        orig = wq.run_action_qa
        with pn(wq, 'run_action_qa', lambda s, b, **kw: orig(s, b, **{**kw, **{n: lambda fn=kw[n],
            name=n: (_ for _ in ()).throw(AssertionError(name + ' ran during native request')) if b.in_request else fn() for n in _jt('["health_check","process_alive","window_state"]')}})):
            res, snd, br = ActionQAOffline().run_actions(bridge_factory=lambda c: _ChannelBridge(c, self.ctx, on_respond=lambda b, ident, cmd, first,
                new_req: (setattr(b, 'lost', ident) if new_req and cmd == 'state' and b.state['third_person'] and (b.lost is None) else None,
                ident != b.lost)[1]))
        at((res['status'], (g0 := sub2(res, 'groups', 0))['status'], snd.events.count('F'), br.channel.reply_timeouts,
            br.channel.cleanup()) == _jt('["PASS","PASS",2,1,[]]') and any((s['result'] == 'TIMEOUT'
            and s['request_id'] == br.lost for s in g0['state_samples'])) and any((s['result'] == 'REPLY' and s['third_person'] is True
            and (s['request_id'] != br.lost) for s in g0['state_samples'])))
        _0()
        calls = []
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 2.1 else None
        res = self.client.request('state', guard=lambda: (calls.append(self.clock.monotonic()), self.clock.sleep(2)))
        st = self.client.stage_timings[-1]
        at(res['ok'] and all((st[k] is not None for k in _jt('["write_s","first_read_s","reply_read_s"]'))) and (self.client.latencies_s[0] < 0.2)
            and ((len(calls), *gv(st, 'guard_total_s result request_id')) == (1, 2, 'REPLY', res['request_id'])))
        _0()
        snd = mock.Mock()
        snd.guard.side_effect = lambda: self.clock.sleep(2)
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 4.1 else None
        res = wq.protect_qa_player(snd, _f4('arrival'), None, native=self.client)
        at((res['status'], sub2(self.client.stage_timings, -1, 'guard_total_s')) == ('SENT', 2) and self.client.latencies_s[-1] < 0.2)
        _0()
        calls = []
        self.clock.on_advance = lambda: self.reply() if self.clock.monotonic() >= 1.1 else None
        at(self.client.request('state', guard=wq._native_poll_guard(lambda: (calls.append(self.clock.monotonic()),
            (self.clock.sleep(0.1), self.clock.sleep(1.9)) if len(calls) == 2 else None)), timeout=1.5)['ok'] and len(calls) == 2
            and (self.clock.monotonic() > 1.5))
        _0()
        real_read = wq._read_native_reply
        published = []

        def read_desched(path):
            try:
                return real_read(path)
            except FileNotFoundError:
                self.clock.sleep(0.5)
                self.reply()
                published.append(self.clock.monotonic())
                self.clock.sleep(0.51)
                raise
        with pn(wq, '_read_native_reply', read_desched):
            at(self.client.request('state', timeout=1)['ok'])
        ae((published, sub2(self.client.stage_timings, -1, 'result')), _jt('[[0.5],"REPLY"]'))
        self.assertAlmostEqual(1.01, self.clock.monotonic())
        _0()
        heavy_calls = []
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 5.1 else None
        at(self.client.request('state', guard=lambda: (heavy_calls.append((self.clock.monotonic(), self.client.request_path.exists())),
            self.clock.sleep(3.594)), timeout=2)['ok'] and (heavy_calls, sub2(self.client.stage_timings, -1,
            'result')) == _bx('["\\u0001T",[["\\u0001T",0.0,false]],"REPLY"]'))
        _0()
        self.clock.on_advance = lambda: self.reply() if self.client.request_path.exists() and self.clock.monotonic() >= 3.696 else None
        at(self.client.request('state', guard=lambda: self.clock.sleep(3.594), timeout=2)['ok']
            and (sub2(self.client.stage_timings, -1, 'guard_total_s'), sub2(self.client.stage_timings, -1, 'result')) == (3.594, 'REPLY')
            and (sub2(self.client.stage_timings, -1, 'reply_observed_s') < 0.2))
        _0()
        with self.assertRaisesRegex(_f0, 'NATIVE_REPLY_TIMEOUT'):
            self.client.request('state', guard=lambda: self.clock.sleep(2), timeout=3)
        ae(_jt('["TIMEOUT",32,1]'), (sub2(self.client.stage_timings, -1, 'result'), len(sub2(self.client.stage_timings, -1, 'request_id')),
            self.client.reply_timeouts))
        _0()
        res, _, br = ActionQAOffline().run_actions(bridge_factory=lambda c: _ChannelBridge(c, self.ctx, slow_guard_s=2), slow_health=True)
        at((res['status'], plk(res['groups'][:2], 'status'), br.channel.cleanup()) == _jt('["PASS",["PASS","PASS"],[]]') and res['within_budget']
            and sub2(res, 'native_latency', 'stages') and all((i['guard_total_s'] >= 2 for i in sub2(res, 'native_latency', 'stages')))
            and (sub2(sub2(res, 'native_latency', 'guard_components'), 'health_check', 'total_s') > 0))

    def test_safety_transitions_sharing_reply_and_logs(self):
        _t2 = self._setup_oar
        _0 = wq.action_runtime_logs
        orig_run = wq.run_action_qa
        orig_guard = Sender.guard
        for stage in ('group', 'restore'):
            for fault in _jl('["focus","process_exit","crash","hung"]'):
                flags = _jl('{"triggered":false,"focus":true,"alive":true,"crash":false,"hung":false,"sender":null,"states":0}')

                def on_resp(b, ident, cmd, first, _new_req, flags=flags, stage=stage, fault=fault):
                    if b.clock.monotonic() - first < 0.1 or ident in b.published:
                        return False
                    b.channel.reply_for(ident).write_text(json.dumps(dict(schema='modops.qa-control.v1', pid=4242, request_id=ident, command=cmd,
                        **b.state)), 'utf-8')
                    b.published.add(ident)
                    if cmd == 'state' and flags['sender'] and (flags['sender'].sent == 1):
                        flags['states'] += 1
                    if not flags['triggered'] and (stage == 'restore' and cmd == 'equipment_restore'
                        or (stage == 'group' and cmd == 'state' and (flags['states'] == 2))):
                        flags['triggered'] = True
                        flags[_jl('{"focus":"focus","process_exit":"alive"}').get(fault, fault)] = fault not in {'focus', 'process_exit'}
                    return False

                def focus_guard(sender, flags=flags):
                    flags['sender'] = sender
                    if not flags['focus']:
                        raise wq.ForegroundLost('focus lost during reply')
                    return orig_guard(sender)
                with pn(Sender, 'guard', focus_guard), pn(wq, 'run_action_qa', lambda *a,
                    **kw: orig_run(*a, **{**kw, 'health_check': lambda: flags['crash'], 'process_alive': lambda: flags['alive'],
                    'window_state': lambda: {'window_found': True, 'hung': flags['hung']}})):
                    res, _, br = ActionQAOffline().run_actions(bridge_factory=lambda c: _ChannelBridge(c, self.ctx, on_respond=on_resp))
                at(flags['triggered'] and (*gv(res, 'status reason'), br.channel.cleanup()) == ('UNVERIFIED' if fault == 'focus' else 'FAIL',
                    _jl('{"focus":"focus lost during reply","process_exit":"GAME_HEALTH_FAILED","crash":"GAME_HEALTH_FAILED","hung":"ACTION_WINDOW_HUNG"}')[fault],
                    []))
                if stage == 'group':
                    at('PASS' != sub2(res, 'groups', 0)['status'], res)
        (_1 := self.setUp)()
        orig_rep = wq.atomic_replace_bytes
        attempts = []

        def publish(*args, **kw):
            attempts.append(1)
            if len(attempts) < 3:
                err = PermissionError('sharing conflict')
                err.winerror = 32
                raise err
            orig_rep(*args, **kw)
            self.clock.on_advance = self.reply
        with po(wq, 'atomic_replace_bytes', se=publish):
            at(self.client.request('state', timeout=1)['ok'] and len(attempts) == 3)
        real_unlink = Path.unlink
        perm_left = [2]

        def flaky_unlink(p, *a, **kw):
            if p == self.client.request_path and perm_left[0] > 0:
                perm_left[0] -= 1
                raise PermissionError(13, 'sharing violation')
            return real_unlink(p, *a, **kw)
        with pn(Path, 'unlink', flaky_unlink):
            ae(_jt('[[],false,0]'), (self.client.cleanup(), self.client.request_path.exists(), perm_left[0]))
        _1()
        t_attempts = []
        with po(self.client, 'request', se=lambda *a, timeout, **kw: (t_attempts.append(timeout), self.clock.sleep(timeout),
            (_ for _ in ()).throw(_f0('NATIVE_REPLY_TIMEOUT')))), self.assertRaisesRegex(_f0, 'NATIVE_STATE_UNVERIFIED'):
            self.client.await_state({}, lambda s: s.get('sprinting') is True, timeout=4.5, retry_timeouts=True)
        at(len(t_attempts) == 1 and self.clock.monotonic() <= 4.6)
        if os.name == 'nt':
            path = self.client.reply_path
            rep = self.client.reply_path.with_suffix('.replacement')
            put(path, 'old')
            put(rep, 'new')
            fdopen = os.fdopen
            next_reply = self.client.reply_for('a' * 32)
            with po(os, 'fdopen', se=lambda *a, **k: (os.replace(rep, next_reply), fdopen(*a, **k))[1]):
                ae('old', wq._read_native_reply(path))
            ae('new', rtxt(next_reply))
        for change in ({'pid': 999}, {'request_id': 'a' * 32}, {'ok': 1}):
            self.client.cleanup()
            self.clock.on_advance = lambda ch=change: self.reply(**ch)
            with self.assertRaises(_f0):
                self.client.request('state', timeout=0.2)
        self.clock.on_advance = lambda: self.client.reply_for(rtxt(self.client.request_path).split()[0]).write_text('[]')
        with self.assertRaises(_f0):
            self.client.request('state', timeout=0.2)
        _1()
        self.clock.on_advance = lambda: self.reply(restored=True, equipment_restored=True, protected=False, tutorials_disabled=False,
            original_protected=False, original_tutorials=True)
        self.client.started = True
        _eq('VERIFIED', 'PROCESS_GONE', self.client.restore(alive=lambda: True)['status'], self.client.restore(alive=lambda: False)['status'])
        self.clock.on_advance = lambda: self.reply(restored=True, equipment_restored=True, protected=True, original_protected=False,
            original_tutorials=True)
        ae('UNVERIFIED', self.client.restore(alive=lambda: True)['status'])
        snd = mock.Mock()
        br = Bridge(self.clock)
        _eq('SENT', ['prepare'], wq.protect_qa_player(snd, _f4('arrival'), None, native=br)['status'], br.calls)
        snd.key.assert_not_called()
        br.state['protected'] = False
        ae('REFUSED', wq.protect_qa_player(snd, _f4('arrival'), None, native=br)['status'])
        br = Bridge(self.clock)
        shots = []
        br.sleep, br.state['menu_blocked'] = (lambda _s: None, True)
        snd.key.side_effect = lambda _k: br.state.update(menu_blocked=snd.key.call_count < 2)
        with contextlib.redirect_stdout(io.StringIO()):
            got = wq.protect_qa_player(snd, _f4('arrival'), shots.append, native=br)
        ae(('SENT', 2, ['message-box-1', 'message-box-2'], [mock.call('Enter')] * 2), (*gv(got, 'status message_boxes'), shots, snd.key.call_args_list))
        _1()
        skse = Path(self.ctx.ini, 'SKSE')
        for f in ('skse64.log', wq.COC_LOG):
            put(skse / f, 'old ERROR\n')
        baseline = _f3(self.ctx)
        since = time.time() - 1
        with (skse / 'skse64.log').open('a') as s:
            s.write('SKSE64 runtime: initialize\nloaded correctly\n')
        with (skse / wq.COC_LOG).open('a') as s:
            s.write('event=QA_PREPARE_VERIFIED\n')
        res = _0(self.ctx, since, baseline)
        ae(('PASS', 'N/A'), (res['status'], sub2(res, 'components', 'OpenAnimationReplacer')['status']), res)
        _t2(enabled=True, installed=True, skse_log=None, coc_log=None)
        ae('UNVERIFIED', _0(self.ctx, since, baseline)['status'])
        put(skse / 'OpenAnimationReplacer.log', 'new FATAL\n')
        ae('FAIL', _0(self.ctx, since, baseline)['status'])
        _1()
        skse = Path(self.ctx.ini, 'SKSE')
        oar = skse / 'OpenAnimationReplacer.log'
        put(oar, 'old FATAL\n')
        os.utime(oar, (1, 1))
        read_bytes = Path.read_bytes
        since = time.time() - 1
        for installed in (False, True):
            _t2(enabled=False, installed=installed, skse_log='SKSE64 runtime: initialize\nloaded correctly\n', coc_log='event=QA_PREPARE_VERIFIED\n')
            for error in (PermissionError('stale OAR denied'), OSError('stale OAR I/O error')):
                reads = []
                with pn(Path, 'read_bytes', lambda path, e=error, r=reads: (r.append(path), (_ for _ in ()).throw(e)) if path == oar else read_bytes(path)):
                    res = _0(self.ctx, since, _f3(self.ctx))
                row = sub2(res, 'components', 'OpenAnimationReplacer')
                ae(('PASS', 'N/A', 'not_enabled', str(error), type(error).__name__, str(oar), [oar], []),
                    (res['status'], *gv(row, 'status reason'), *gv(row['baseline_error'], 'error type path'), reads, res['missing']))
        _1()
        skse = _t2(enabled=True, installed=True)
        for component, filename in (filenames := {'SKSE': 'skse64.log', 'ModOpsQACoc': wq.COC_LOG,
            'OpenAnimationReplacer': 'OpenAnimationReplacer.log'}).items():
            for stays in (False, True):
                for name in filenames.values():
                    put(skse / name, 'SKSE64 runtime: initialize\ncurrent launch ready\n')
                blocked = [True]
                with pn(Path, 'read_bytes', lambda path, fn=filename,
                    blk=blocked: (_ for _ in ()).throw(PermissionError('required log denied')) if path == skse / fn and blk[0] else read_bytes(path)):
                    bl = _f3(self.ctx)
                    blocked[0] = stays
                    res = _0(self.ctx, time.time() - 1, bl)
                row = sub2(res, 'components', component)
                ae(('UNVERIFIED', [component], 'UNVERIFIED', 'required log denied', 'required log denied' if stays else 'LOG_BASELINE_UNVERIFIED'),
                    (*gv(res, 'status missing'), row['status'], sub2(row, 'baseline_error', 'error'), row['error']))
        _1()
        skse = _t2(skse_log='SKSE64 runtime: initialize\n[E] startup error\n')
        since = time.time() - 1
        oar = skse / 'OpenAnimationReplacer.log'
        warning = '[03:24:08.037] [W] Failed to dispatch message to MergeMapper'
        put(oar, warning + '\n[E] startup error\n')
        bl = _f3(self.ctx)
        with oar.open('a') as s:
            s.write(warning + '\n')
        ae(('PASS', [warning]), (lambda r: (r['status'], sub2(r, 'components', 'OpenAnimationReplacer')['warnings']))(_0(self.ctx, since, bl)))
        with oar.open('a') as s:
            s.write('[E] action-time failure\n')
        ae('FAIL', _0(self.ctx, since, bl)['status'])
        with oar.open('a') as s:
            s.write('[critical] action-time critical event\n')
        ae(('FAIL', 2), (lambda r: (r['status'], len(sub2(r, 'components', 'OpenAnimationReplacer')['errors'])))(_0(self.ctx, since, bl)))
        put(oar, '[E] rewritten after baseline\n')
        ae(('UNVERIFIED', 'ACTION_LOG_CHANGED_SINCE_BASELINE'), (lambda r: (r['status'],
            sub2(r, 'components', 'OpenAnimationReplacer')['error']))(_0(self.ctx, since, bl)))
        for hdr_line, tail1, tail2, exp_st, exp_val in (_jt('["[E] old complete error\\n[12:00:00.001] [E]"," animation state corrupted\\n",null,"FAIL",["[12:00:00.001] [E] animation state corrupte'
            'd"]]'), ('[E] old complete error\n[03:24:08.037] [W]', ' Failed to dispatch message to MergeMapper', '\n', 'PASS', [warning])):
            put(oar, hdr_line)
            bl = _f3(self.ctx)
            if tail2 is None:
                ae('UNVERIFIED', _0(self.ctx, since, bl)['status'])
            with oar.open('a', encoding='utf-8') as s:
                s.write(tail1)
            if tail2 is not None:
                ae('UNVERIFIED', _0(self.ctx, since, bl)['status'])
                with oar.open('a', encoding='utf-8') as s:
                    s.write(tail2)
            _eq(exp_st, exp_val, (r_t := _0(self.ctx, since, bl))['status'], sub2(r_t, 'components',
                'OpenAnimationReplacer')['warnings' if exp_st == 'PASS' else 'errors'])
        _1()
        oar = _t2() / 'OpenAnimationReplacer.log'
        put(oar, b'startup complete\n[12:00:00.001] [E]')
        bl = _f3(self.ctx)
        launched = time.time() - 1
        orig_act = Sender.action
        orig_run = wq.run_action_qa
        completed = []

        def act_comp(sender, event, ms, during=None):
            if not completed:
                with oar.open('ab') as s:
                    s.write(b' animation state corrupted\n')
                completed.append(event)
            return orig_act(sender, event, ms, during)
        with pn(Sender, 'action', act_comp), pn(wq, 'run_action_qa', lambda *a, **k: orig_run(*a, **{**k, 'logs': lambda: _0(self.ctx, launched, bl)})):
            res, _, _ = ActionQAOffline().run_actions()
        at(completed and (res['status'], sub2(res, 'groups', 0)['reason']) == ('FAIL', 'ACTION_RUNTIME_LOGS_FAIL'))
