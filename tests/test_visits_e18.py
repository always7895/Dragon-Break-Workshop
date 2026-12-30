from fixture import po, rtxt, ae, af, at
import json, unittest
from pathlib import Path
from unittest import mock
import fixture
import modops_visits as mv, modops_worldqa as wq, test_save_load_check as _slc
from modops_shared import gv, mk, sub2
_f0 = mv.evaluate_visit
_f1 = wq.native_world_sample
_f2 = mv.observe
_f3 = wq._console_open_proof
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
WHITERUN, DUNGEON = mv.VISITS
SENT = _jl('{"status":"SENT","reason":"COMMAND_SUBMITTED","keys":20}')

def loaded(cell_id, *, exterior, worldspace_id=None, name='', t=None):
    cell = mk('formId name isExterior isInterior', f'{cell_id:08X}', name, exterior, not exterior)
    if exterior:
        cell.update(worldspaceFormId=f'{worldspace_id:08X}', worldspace='Whiterun' if worldspace_id == 107119 else 'Tamriel')
    obs = _f2({'loaded': True, 'cell': cell, 'position': _jl('{"x":1.0,"y":2.0,"z":3.0}')})
    return obs if t is None else dict(obs, t=t)
RIVERWOOD = loaded(42689, exterior=True, worldspace_id=60)
in_whiterun = lambda t: loaded(107135, exterior=True, worldspace_id=107119, t=t)
in_dungeon = lambda t: loaded(225758, exterior=False, name='Bleak Falls Barrow', t=t)
loading = lambda t: dict(_f2(_jl('{"loaded":false,"reason":"loading"}')), t=t)

class Evaluate(unittest.TestCase):
    series = lambda self, make: [loading(1.0), loading(2.0)] + [make(float(t)) for t in range(3, 13)]

    def test_evaluate_visit_cases(self):
        _s0 = self.series
        _eq(('coc whiterunorigin', 'coc bleakfallsbarrow01'), 107135, 225758, mv.VISIT_COMMANDS, WHITERUN['form_id'], DUNGEON['form_id'])
        _eq(_jt('["PASS","ARRIVED_STABLE",null,"0001A27F","T",true]'), _jt('["PASS","Bleak Falls Barrow",false,true]'),
            _jt('["FAIL","WRONG_CELL","WRONG_CELL"]'), _jt('["FAIL","NEW_CRASH_LOG","C:/x/crash-1.log"]'),
            ((rec := _f0(WHITERUN, RIVERWOOD, _s0(in_whiterun), alive=True, console=SENT, when='T'))['status'], *gv(rec, 'reason crash_log'),
            sub2(rec, 'cell', 'cell_form_id'), rec['time'], rec['stable_s'] >= mv.STABLE_S),
            ((d_rec := _f0(DUNGEON, RIVERWOOD, _s0(in_dungeon), alive=True, when='W'))['status'], *gv(d_rec['cell'], 'cell_name exterior'),
            {'status', 'reason', 'cell', 'time', 'crash_log', 'command', 'editor_id', 'expected_form_id'} <= set(d_rec)),
            ((wrong_d := _f0(DUNGEON, RIVERWOOD, _s0(lambda t: loaded(225759, exterior=False, t=t)), alive=True))['status'], wrong_d['reason'],
            _f0(WHITERUN, RIVERWOOD, _s0(lambda t: loaded(107135, exterior=True, worldspace_id=60, t=t)), alive=True)['reason']),
            ((c_rec := _f0(WHITERUN, RIVERWOOD, _s0(in_whiterun), alive=True, crash='C:/x/crash-1.log'))['status'], *gv(c_rec, 'reason crash_log')))
        for reason, args in (('PROCESS_EXIT', (RIVERWOOD, _s0(in_whiterun), False)),
            ('LOADING_NOT_FINISHED', (RIVERWOOD, [loading(float(t)) for t in range(5)], True)), ('NO_SAMPLES', (RIVERWOOD, [], True)),
            ('WINDOW_TOO_SHORT', (RIVERWOOD, [loading(1.0), in_whiterun(2.0), in_whiterun(5.0)], True)),
            ('ALREADY_AT_TARGET', (in_whiterun(0.0), _s0(in_whiterun), True)), ('LEFT_CELL',
            (RIVERWOOD, [in_whiterun(float(t)) for t in range(1, 6)] + [dict(RIVERWOOD, t=float(t)) for t in range(6, 10)], True)),
            ('UNRESPONSIVE', (RIVERWOOD, [in_whiterun(float(t)) for t in range(1, 6)] + [loading(float(t)) for t in range(6, 12)], True))):
            ae(reason, _f0(WHITERUN, args[0], args[1], alive=args[2])['reason'])
        ae('PASS', _f0(WHITERUN, RIVERWOOD, [in_whiterun(float(t)) for t in range(1, 6)] + [dict(RIVERWOOD,
            t=6.0)] + [in_whiterun(float(t)) for t in range(7, 12)], alive=True)['status'])

class Driver(unittest.TestCase):
    CELLS = _jl('{"riverwood":{"loaded":true,"cell":{"formId":"0000A6C1","name":"","isExterior":true,"isInterior":false,"worldspaceFormId":"0000003C","worlds'
        'pace":"Tamriel"}},"loading":{"loaded":false,"reason":"loading"},"whiterun":{"loaded":true,"cell":{"formId":"0001A27F","name":"","isExterior"'
        ':true,"isInterior":false,"worldspaceFormId":"0001A26F","worldspace":"Whiterun"}},"dungeon":{"loaded":true,"cell":{"formId":"000371DE","name"'
        ':"Bleak Falls Barrow","isExterior":false,"isInterior":true}}}')

    def make(self, script):
        clock = {'t': 0.0}
        steps = list(script)
        last = {'kind': 'riverwood'}
        sample = lambda: (last.__setitem__('kind', steps.pop(0)) if steps else None, self.CELLS[last['kind']])[-1]
        tick = lambda seconds: (clock.__setitem__('t', clock['t'] + seconds), False)[-1]
        return (clock, sample, tick)

    def test_driver_flows_and_failures(self):
        _t0 = self.make
        clock, sample, tick = _t0(_jl('["riverwood","loading","whiterun"]') + ['whiterun'] * 9 + ['loading', 'dungeon'] + ['dungeon'] * 12)
        sent = []
        visits, failure, aborted = mv.run_visits(send_for=lambda c, b: sent.append(c) or dict(SENT), sample=sample, tick=tick, alive=lambda: True,
            crash_probe=lambda: None, clock=lambda: clock['t'], when='NOW')
        ae(_jt('[null,false,["coc whiterunorigin","coc bleakfallsbarrow01"],["PASS","PASS"]]'),
            (failure, aborted, sent, [sub2(visits, 'whiterun', 'status'), sub2(visits, 'dungeon', 'status')]))
        on_disk = _jl(json.dumps(visits))
        ae(visits, on_disk)
        at(all((sub2(on_disk, k, 'status') == 'PASS' and sub2(on_disk, k, 'crash_log') is None and sub2(on_disk, k, 'time')
            and sub2(on_disk, k, 'cell')['cell_form_id'] for k in ('whiterun', 'dungeon'))))
        clock, sample, tick = _t0(['riverwood'] + ['loading'] * 200)
        visits, failure, _ = mv.run_visits(send_for=lambda c, b: dict(SENT), sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: None,
            clock=lambda: clock['t'], arrival_timeout=5.0)
        _eq(('whiterun', 'LOADING_NOT_FINISHED'), 'NOT_RUN', 'VISIT_WHITERUN_LOADING_NOT_FINISHED', failure, sub2(visits, 'dungeon', 'status'),
            mv.failure_reason(failure))
        clock, sample, tick = _t0(['riverwood'])
        ae(('FAIL', 'CONSOLE_CONSOLE_NOT_OPEN'), (lambda r: gv(r, 'status reason'))(mv.run_visit(WHITERUN,
            send=lambda b: _jl('{"status":"REFUSED","reason":"CONSOLE_NOT_OPEN"}'), sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: None,
            clock=lambda: clock['t'])[0]))
        rec, aborted = mv.run_visit(WHITERUN, send=lambda b: self.fail('no send'), sample=lambda: _jl('{"loaded":false,"reason":"menu open"}'),
            tick=lambda s: False, alive=lambda: True, crash_probe=lambda: None, clock=lambda: 0.0)
        ae(_jt('["FAIL","PRE_STATE_UNVERIFIED",false]'), (*gv(rec, 'status reason'), aborted))
        clock, sample, tick = _t0(['riverwood', 'loading'])
        crashes = iter(_jl('[null,null,null]') + ['C:/crash/crash-9.log'] * 10)
        rec, _ = mv.run_visit(WHITERUN, send=lambda b: dict(SENT), sample=sample, tick=tick, alive=lambda: True, crash_probe=lambda: next(crashes),
            clock=lambda: clock['t'])
        ae(_jt('["FAIL","NEW_CRASH_LOG","C:/crash/crash-9.log"]'), gv(rec, 'status reason crash_log'))
        clock, sample, _ = _t0(['riverwood'])
        rec, aborted = mv.run_visit(WHITERUN, send=lambda b: dict(SENT), sample=sample, tick=lambda s: True, alive=lambda: True, crash_probe=lambda: None,
            clock=lambda: clock['t'])
        _eq(True, 'FAIL', aborted, rec['status'])

class GuardedConsole(unittest.TestCase):
    setUp = _slc.SaveLoadOffline.setUp
    capture = _slc.SaveLoadOffline.capture
    closed_world_reference = _slc.SaveLoadOffline.closed_world_reference

    def send(self, command, **kw):
        kw.setdefault('visit_world_closed', {'verified': True})
        return wq.send_guarded_console_command(self.sender, command, capture=self.capture, epoch=self.clock.epoch, clock=self.clock.monotonic,
            sleep=self.clock.sleep, **kw)

    def test_console_commands_allowlist_and_world_proof(self):
        _t0 = self.sender
        _v0 = self.send
        for cmd in mv.VISIT_COMMANDS:
            at(all((('Space' if ch == ' ' else ch.upper()) in wq.SCAN for ch in cmd)))
            _t0.commands.clear()
            out = _v0(cmd)
            _eq('SENT', [cmd], 'load_auto_close_verify_after_world', 'NATIVE_LOADED_WORLD', out['status'], _t0.commands, out['close_strategy'],
                sub2(out, 'before_world_proof', 'reason'))
            _t0.in_console = False
        ae('Enter', _t0.keys[-1])
        _t0.sent = 0
        for call, pat in ((lambda: _v0(mv.VISIT_COMMANDS[0], visit_world_closed=None, closed_world_reference=self.closed_world_reference()),
            'fixed QA save/load commands'), (lambda: _v0('coc riverwood'), 'fixed QA save/load commands'),
            (lambda: _v0('coc bleak_falls'), 'modifier-required')):
            with self.assertRaisesRegex(ValueError, pat):
                call()
        out = _v0(mv.VISIT_COMMANDS[0], visit_world_closed=_jl('{"verified":false,"source":"x"}'))
        _eq('REFUSED', 0, out['status'], _t0.sent)

class Stage(unittest.TestCase):
    PASSING = _jl('["riverwood","loading","whiterun"]') + ['whiterun'] * 9 + ['loading', 'dungeon'] + ['dungeon'] * 12

    def reset_stage(self):
        self.res, self.evidence, self.finished, self.labels, self.t = _jt('[{"status":"PASS","reason":"ALIVE","evidence":{}},{},[],[],{"now":0.0}]')
    setUp = reset_stage

    def finish(self, reason, status=None, **extra):
        self.res.update(status=status or ('CRASH' if reason in wq.CRASH_REASONS else 'UNVERIFIED'), reason=reason, **extra)
        self.finished.append(reason)
        return True

    def sample_fn(self, script):
        steps = list(script)
        last = {'k': 'riverwood'}
        return lambda: (last.__setitem__('k', steps.pop(0)) if steps else None, Driver.CELLS[last['k']])[-1]

    def run_stage(self, sample, *, crash=None, alive=True, recover=None, sender_status='SENT', visit_fits=None, probe_open=False, unverify=(), panel=None):
        self.reset_stage()
        calls, (before, opened, probe) = ({'n': 0}, panel or (_slc.sample_frame('b'), _slc.sample_frame('o', console=True),
            _slc.sample_frame('retry-probe', console=probe_open)))

        def fake_send(sender, command, *, capture, visit_world_closed):
            calls['n'] += 1
            capture('before')
            if command in unverify:
                visit_world_closed['verified'] = False
            self.sent_proof = visit_world_closed
            st = sender_status[min(calls['n'] - 1, len(sender_status) - 1)] if isinstance(sender_status, list) else sender_status
            return mk('status reason keys console_reference', st, 'X', 0 if st == 'REFUSED_FOREGROUND' else 5,
                {'before': before['image'], 'open': opened['image']})
        orig = wq.send_guarded_console_command
        wq.send_guarded_console_command = fake_send
        try:
            return wq.run_visits_stage(self.res, self.evidence, sender=object(), capture=lambda l: self.labels.append(l)
                or (probe if l.endswith('retry-probe') else _slc.sample_frame(l)), wait=lambda s: self.t.update(now=self.t['now'] + s) or False,
                sample=sample, alive=lambda: alive, crash_probe=lambda: crash, finish=self.finish, mark=lambda e: None, since_launch=lambda: self.t['now'],
                latest_crash=lambda: {'log': crash} if crash else None, recover_focus=recover, clock=lambda: self.t['now'], visit_fits=visit_fits)
        finally:
            wq.send_guarded_console_command = orig

    def test_native_sample_gates_budgets_and_stage_outcomes(self):
        _0 = self.sample_fn
        _1 = self.run_stage
        at((wq.visits_due(True, False, True, True) and (not any((wq.visits_due(*a) for a in (_jt('[false,false,true,true]'), _jt('[true,true,true,true]'),
            _jt('[true,false,false,true]'), _jt('[true,false,true,false]'))))))
            and ('visits_failed = NATIVE_SESSION_BUDGET not in (res.get("reason"), *res.get("secondary_reasons", ()))' in (src := rtxt(Path(wq.__file__)))
            and 'and not visits_failed' in src[src.index('and res["reason"] not in ("IN_GAME_MESSAGE_BOX"'):][:200]))

        class Native:
            reply = {}

            def request(self, command, timeout=None):
                if isinstance(self.reply, Exception):
                    raise self.reply
                return self.reply
        nat = Native()
        nat.reply = _jl('{"ready":true,"cell_form_id":107135,"cell_exterior":true,"worldspace_form_id":107119,"pos_x":1.0,"pos_y":2.0,"pos_z":3.0}')
        _eq(True, False, mv.cell_matches(WHITERUN, _f2(_f1(nat))), mv.cell_matches(DUNGEON, _f2(_f1(nat))))
        nat.reply = _jl('{"ready":true,"cell_form_id":225758,"cell_exterior":false,"worldspace_form_id":0}')
        at(mv.cell_matches(DUNGEON, _f2(_f1(nat))))
        nat.reply = dict(nat.reply, ready=False)
        af(_f1(nat)['loaded'])
        nat.reply = {'ready': True}
        ae('NATIVE_NOT_READY', _f1(nat)['reason'])
        nat.reply = wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
        _v2 = self.PASSING
        af(_f1(nat)['loaded'] or _1(_0(_v2)))
        ae(_jt('[["PASS","PASS"],"PASS",["visit-whiterun-before","visit-dungeon-before","visit-dungeon-arrival","visit-dungeon-arrival-2"],true]'),
            ([sub2(self.res, 'visits', k)['status'] for k in ('whiterun', 'dungeon')], self.res['status'], self.labels, self.sent_proof['verified']))
        b1 = wq.NativeSessionBudget(wq.native_step_cost_s('visit') + wq.NATIVE_TAIL_S - 1, clock=lambda: self.t['now'])
        at(_1(_0(_v2), visit_fits=lambda s: b1.fits('visit')))
        ae(_jt('["UNVERIFIED","NATIVE_SESSION_BUDGET",[],["NOT_RUN","NOT_RUN"]]'),
            (*gv(self.res, 'status reason'), self.labels, [sub2(self.res, 'visits', k)['status'] for k in ('whiterun', 'dungeon')]))
        spent = {'n': 0}
        b2 = wq.NativeSessionBudget(wq.native_step_cost_s('visit') + wq.NATIVE_TAIL_S + 5, clock=lambda: self.t['now'])

        def fits_resend(spec):
            spent['n'] += 1
            if spent['n'] == 2:
                self.t['now'] += 30.0
            return b2.fits('visit')
        at(_1(_0(_v2), recover=lambda: True, sender_status=['REFUSED_FOREGROUND', 'SENT'], visit_fits=fits_resend))
        ae(_jt('["UNVERIFIED","NATIVE_SESSION_BUDGET",["NOT_RUN","NOT_RUN"],["visit-whiterun-before"]]'),
            (*gv(self.res, 'status reason'), [sub2(self.res, 'visits', k)['status'] for k in ('whiterun', 'dungeon')], self.labels))
        b3 = wq.NativeSessionBudget(wq.native_step_cost_s('visit') + wq.NATIVE_TAIL_S + 5, clock=lambda: self.t['now'])
        at(_1(_0(_v2), visit_fits=lambda s: b3.fits('visit')))
        ae(_jt('["PASS","NOT_RUN","NATIVE_SESSION_BUDGET","NATIVE_SESSION_BUDGET",["visit-whiterun-before"]]'),
            (sub2(self.res, 'visits', 'whiterun')['status'], sub2(self.res, 'visits', 'dungeon')['status'], sub2(self.res, 'visits', 'dungeon')['reason'], self.res['reason'],
            self.labels))
        b_ok = wq.NativeSessionBudget(900.0, clock=lambda: self.t['now'])
        af(_1(_0(_v2), visit_fits=lambda s: b_ok.fits('visit')))
        _eq('PASS', [], self.res['status'], b_ok.skipped)
        at(_1(_0(['riverwood'] * 121)))
        ae(_jt('["UNVERIFIED","VISIT_WHITERUN_WRONG_CELL","NOT_RUN"]'), (*gv(self.res, 'status reason'), sub2(self.res, 'visits', 'dungeon')['status']))
        at(_1(_0(['riverwood', 'loading']), crash='C:/c/crash-1.log'))
        ae(_jt('["CRASH","NEW_CRASH_LOG","C:/c/crash-1.log"]'), (*gv(self.res, 'status reason'), sub2(self.res, 'visits', 'whiterun')['crash_log']))
        at(_1(_0(['riverwood', 'loading']), alive=False))
        ae(_jt('["CRASH","PROCESS_EXIT"]'), gv(self.res, 'status reason'))
        at(_1(_0(['loading'] * 3)))
        _eq('VISIT_WHITERUN_PRE_STATE_UNVERIFIED', [], self.res['reason'], self.labels)
        recovered = []
        af(_1(_0(['riverwood'] + _v2), recover=lambda: recovered.append(1) or True, sender_status=_jl('["REFUSED_FOREGROUND","SENT","SENT"]')))
        ae(_jt('[1,true,5]'), (len(recovered), sub2(self.res, 'visits', 'whiterun')['console'] is not None, len(self.labels)))
        at(_1(_0(['riverwood', 'loading']), recover=lambda: True, sender_status='REFUSED_FOREGROUND'))
        _eq(1, False, len(self.labels), self.sent_proof['verified'])
        at(_1(_0(['riverwood']), recover=lambda: False, sender_status='REFUSED_FOREGROUND'))
        ae('VISIT_WHITERUN_CONSOLE_X', self.res['reason'])

    def test_stuck_coc_resends_once_then_arrives(self):
        af(self.run_stage(self.sample_fn(['riverwood', 'loading'] + ['whiterun'] * 30 + ['loading'] + ['dungeon'] * 12)))
        ae(_jt('["PASS","PASS",["visit-whiterun-before","visit-dungeon-before","visit-dungeon-retry-probe","visit-dungeon-retry-before","visit-dungeon-a'
            'rrival","visit-dungeon-arrival-2"],"SENT",false,false]'), (sub2(self.res, 'visits', 'whiterun')['status'], (dungeon := sub2(self.res, 'visits', 'dungeon'))['status'], self.labels, sub2(dungeon, 'coc_retry', 'status'), not sub2(dungeon, 'coc_retry', 'console_probe')['closed'], 'coc_retry' in sub2(self.res, 'visits', 'whiterun')))
        at(dungeon['arrival_s'] > 13.0 and self.run_stage(self.sample_fn(['riverwood', 'loading'] + ['whiterun'] * 200)))
        ae(_jt('["VISIT_DUNGEON_WRONG_CELL",1,1,"SENT"]'), (self.res['reason'], self.labels.count('visit-dungeon-before'),
            self.labels.count('visit-dungeon-retry-before'), sub2(sub2(self.res, 'visits', 'dungeon'), 'coc_retry', 'status')))
        af(self.run_stage(self.sample_fn(self.PASSING)))
        _eq(4, False, len(self.labels), any(('coc_retry' in v for v in self.res['visits'].values())))

    def test_arrival_lighting_gates_only_pitch_black(self):
        shot = lambda luma, *warn: {'path': f'{luma}.png', 'image': {'mean_luma': luma, 'visual_fidelity': {'warnings': list(warn)}}}
        for frames, want in (([shot(2.9), shot(1.0)], ('FAIL', 'PITCH_BLACK')),
            ([(blank := {'error': 'SCREENSHOT_BLANK'}), blank], ('FAIL', 'PITCH_BLACK')), ([shot(3.0)], ('PASS', 'LIGHTING_OK')),
            ([shot(1.0), shot(9.0)], ('PASS', 'LIGHTING_OK')), ([shot(240.0)], ('UNVERIFIED', 'HDR_CAPTURE_UNVERIFIED')),
            ([shot(120.0, 'SKY_WHITE_CLIPPED')], ('UNVERIFIED', 'HDR_CAPTURE_UNVERIFIED')),
            (_jl('[null,{"error":"capture timed out"}]'), ('UNVERIFIED', 'ARRIVAL_LUMA_MISSING'))):
            with self.subTest(want=want, frames=frames):
                ae(want, tuple((mv.lighting_report(frames)[k] for k in ('status', 'reason'))))
        real = _slc.sample_frame
        for luma, want in ((1.0, _jt('[true,"VISIT_DUNGEON_PITCH_BLACK","FAIL"]')), (250.0, _jt('[false,"ALIVE","PASS"]'))):
            with po(_slc, 'sample_frame', se=lambda l, **kw: shot(luma) if 'arrival' in l else real(l, **kw)):
                stopped = self.run_stage(self.sample_fn(self.PASSING))
            _eq(want, 'LIGHTING_OK', (bool(stopped), self.res['reason'], sub2(self.res, 'visits', 'dungeon')['status']),
                sub2(sub2(self.res, 'visits', 'whiterun'), 'lighting', 'reason'))

    def test_console_captures_stay_fresh(self):
        got = []

        def send(sender, command, *, capture, visit_world_closed):
            got.append([capture(l)['path'] for l in ('before', 'open')])
            return _jl('{"status":"SENT","reason":"X","keys":5}')
        with po(wq, 'send_guarded_console_command', se=send):
            self.reset_stage()
            wq.run_visits_stage(self.res, self.evidence, sender=object(), capture=lambda l: {'path': l},
                wait=lambda s: self.t.update(now=self.t['now'] + s) or False, sample=self.sample_fn(self.PASSING), alive=lambda: True,
                crash_probe=lambda: None, finish=self.finish, mark=lambda e: None, since_launch=lambda: 0.0, latest_crash=lambda: None,
                clock=lambda: self.t['now'])
        _eq(_jl('[["visit-whiterun-before","visit-whiterun-open"],["visit-dungeon-before","visit-dungeon-open"]]'), ['visit-dungeon-before'], got,
            sub2(sub2(self.res, 'visits', 'whiterun'), 'lighting', 'screenshots'))

    def test_retry_never_toggles_a_console_left_open(self):
        at(self.run_stage(self.sample_fn(['riverwood', 'loading'] + ['whiterun'] * 200), probe_open=True))
        ae(_jt('["REFUSED","CONSOLE_LEFT_OPEN",0,true,["visit-whiterun-before","visit-dungeon-before","visit-dungeon-retry-probe"]]'),
            ((retry := sub2(self.res, 'visits', 'dungeon')['coc_retry'])['status'], *gv(retry, 'reason keys'), not sub2(retry, 'console_probe', 'closed'),
            self.labels))
        f = _slc.sample_frame
        loaded = _jl('{"verified":true,"source":"native_loaded_world","reason":"NATIVE_LOADED_WORLD"}')
        night = lambda l, c: f(l, console=c, night=True, gray_panel=True)
        proofs = [_f3(a, b, b, loaded) for a, b in ((f('b', console=True), f('a')), (night('b', False), night('o', True)), (f('b'), f('o', console=True)))]
        ae([('brightening', 'CONSOLE_STATE_UNCERTAIN'), ('brightening', 'OPEN_PROOF'), ('darkening', 'OPEN_PROOF')],
            [gv(p, 'direction reason') for p in proofs])
        shadow = _slc._mod_grid(f('s'), lambda i, v: v - 10.0)
        menu = _jl('{"verified":true,"source":"unobscured_main_menu"}')
        ae([('darkening', 'CONSOLE_STATE_UNCERTAIN'), ('darkening', 'OPEN_PROOF')],
            [gv(p, 'direction reason') for p in (_f3(f('b'), shadow, shadow, w) for w in (loaded, menu))])
        mic = {'path': 'fake/m.png', 'image': mk('mean_luma spread_luma grid_size grid', 36.0, 18.0, [16, 9],
            [55.0] * 64 + [52.0] * 16 + [30.0] * 16 + [10.0] * 16 + [13.7] * 16 + [11.5] * 16)}
        ae(_jt('["darkening","OPEN_PROOF",false]'), (lambda q: (*gv(q, 'direction reason'),
            wq._postload_console_panel_proof(mic)['panel_detected']))(_f3(f('b'), mic, mic, loaded)))

    def test_mixed_shift_without_panel_is_not_open_proof(self):
        mixed = _slc._mod_grid((f := _slc.sample_frame)('m'), lambda i, v: v + 10.0 if i % 2 else v - 10.0)
        _eq(_jt('["mixed","CONSOLE_STATE_UNCERTAIN",true]'), ('mixed', 'CONSOLE_NOT_OPEN'),
            ((p := _f3(f('b'), mixed, mixed,
            (loaded := _jl('{"verified":true,"source":"native_loaded_world","reason":"NATIVE_LOADED_WORLD"}'))))['direction'], p['reason'],
            p['grid_delta'] > p['threshold']), (lambda q: gv(q, 'direction reason'))(_f3(f('b'), f('c'), f('c'), loaded)))

    def test_retry_refuses_a_drifting_or_shadowed_console(self):
        mkf = lambda v: {'path': 'fake/p.png', 'image': mk('mean_luma spread_luma grid_size grid', round((1600.0 + 64 * v) / 144, 2), 10.0, [16, 9],
            [20.0] * 80 + [float(v)] * 64)}
        for b, o, p in _jl('[[15,28,36],[100,40,5],[100,40,160]]'):
            at(self.run_stage(self.sample_fn(['riverwood', 'loading'] + ['whiterun'] * 200), panel=(mkf(b), mkf(o), mkf(p))))
            ae(_jt('["REFUSED","CONSOLE_LEFT_OPEN",0,false,false]'), ((retry := sub2(self.res, 'visits', 'dungeon')['coc_retry'])['status'],
                *gv(retry, 'reason keys'), sub2(retry, 'console_probe', 'closed'), 'visit-dungeon-retry-before' in self.labels), (b, o, p))
        af(wq._console_panel_state(mkf(15)['image'], mkf(28)['image'], mkf(36), want_open=True)['open'])

    def test_retry_state_is_per_visit_and_follows_the_focus_resend(self):
        at(self.run_stage(self.sample_fn(self.PASSING[:12] + ['whiterun'] + ['riverwood'] * 100), unverify=(DUNGEON['command'],))
            and _jt('[["visit-whiterun-before","visit-dungeon-before"],false]') == (self.labels,
            any(('coc_retry' in v for v in self.res['visits'].values()))))
        af(self.run_stage(self.sample_fn(['riverwood', 'dungeon'] + ['dungeon'] * 14 + ['loading'] + ['whiterun'] * 8 + ['loading'] + ['dungeon'] * 8),
            recover=lambda: True, sender_status=['REFUSED_FOREGROUND', 'SENT']))
        ae(_jt('["PASS","SENT",true]'), (sub2(self.res, 'visits', 'whiterun')['status'], sub2(sub2(self.res, 'visits', 'whiterun'), 'coc_retry', 'status'),
            'visit-whiterun-retry-before' in self.labels))
