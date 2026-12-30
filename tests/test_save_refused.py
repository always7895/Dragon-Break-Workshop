from fixture import pn, rjson, ae, at, af
import copy, hashlib, json, struct, unittest, zlib
from pathlib import Path
from unittest import mock
import test_save_load_check as helpers, modops_worldqa as wq
from modops_shared import gv, mk, sub2
_f0 = wq.save_refusal_proof
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
FIXTURE = Path(__file__).parent / 'fixtures/save_refused/run24-after-enter.json'
refused_frame = lambda: rjson(FIXTURE)

def clear_frame(label, **kwargs):
    frame = helpers.sample_frame(label, **kwargs)
    frame['image']['qa_menu_regions'] = mk('modal notification modal_dark_fraction modal_light_fraction modal_contrast', [60] * 384, [60] * 240, 0, 1, 0)
    return frame

class SaveRefusedOffline(unittest.TestCase):

    def setUp(self):
        self.case = helpers.SaveLoadOffline()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def recovery_capture(self, *, persistent=False, refuse_after_enter=False):
        c = self.case
        modal = {'active': not refuse_after_enter, 'dismissed': False}
        orig_key = c.sender.key

        def key(name, hold_ms=80):
            if name == 'Escape':
                c.sender.guard()
                c.sender.sent += 1
                c.sender.keys.append(name)
                c.sender.in_console = False
            elif name == 'Enter' and (not c.sender.in_console) and modal['active']:
                c.sender.guard()
                c.sender.sent += 1
                c.sender.keys.append(name)
                modal['dismissed'], modal['active'] = (True, persistent)
            else:
                orig_key(name, hold_ms)
                if name == 'Enter' and refuse_after_enter and (not modal['dismissed']):
                    modal['active'] = True
        c.sender.key = key

        def capture(label):
            if label == 'save-check-before-load':
                c.sender.ready_for_load = True
            frame = clear_frame(label.removeprefix('retry-'), console=c.sender.in_console)
            if modal['active']:
                frame['image']['qa_menu_regions'] = copy.deepcopy(sub2(refused_frame(), 'image', 'qa_menu_regions'))
            return frame
        return capture

    def test_fixtures_and_pre_save_state_guards(self):
        ae((frame := refused_frame())['preview_sha256'], hashlib.sha256(FIXTURE.with_name('run24-after-enter.png').read_bytes()).hexdigest())
        at((proof := _f0(frame))['known_modal'] and proof['cannot_save_notification'] and proof['blocked'] and (not _f0(clear_frame('clean'))['blocked']))
        data = FIXTURE.with_name('run24-after-enter.png').read_bytes()
        pos = 8
        comp = b''
        while pos < len(data):
            body = data[pos + 8:pos + 8 + (size := struct.unpack_from('>I', data, pos)[0])]
            if (tag := data[pos + 4:pos + 8]) == b'IHDR':
                w, h, d, col, *_ = struct.unpack('>IIBBBBB', body)
                _eq(8, 2, d, col)
            if tag == b'IDAT':
                comp += body
            pos += size + 12
        raw = zlib.decompress(comp)
        stride = w * 3 + 1
        at(all((raw[y * stride] == 0 for y in range(h))))
        rgb = b''.join((raw[y * stride + 1:(y + 1) * stride] for y in range(h)))
        at(_f0({'path': str(FIXTURE.with_suffix('.png')), 'image': wq.frame_metrics(w, h, rgb)})['modal']
            and ((tp := _f0(_jl(FIXTURE.with_name('run24-typed.json').read_text())))['known_modal'] and (not tp['cannot_save_notification'])))
        from test_action_qa import ready
        for key in ('in_combat', 'equipment_restored'):
            with self.subTest(key=key):
                st = dict(ready(), equipment_restored=True)
                st[key] = key == 'in_combat'
                ae(_jt('["PRE_SAVE_STATE_UNVERIFIED",[],[]]'), (self.case.run_check(pre_save_state=lambda: st)['reason'], self.case.sender.commands,
                    self.case.sender.keys))
        ae(_jt('["UNVERIFIED","PRE_SAVE_STATE_UNVERIFIED",[]]'),
            ((res_to := self.case.run_check(pre_save_state=lambda: (_ for _ in ()).throw(wq.NativeQAError('NATIVE_REPLY_TIMEOUT'))))['status'],
            res_to['reason'], self.case.sender.commands))
        restored = dict(ready(), restored=True, equipment_restored=True, protected=False, original_protected=False, tutorials_disabled=False,
            original_tutorials=True)
        for field, val in _jl('[["restored",false],["equipment_restored",false],["protected",true],["original_protected",null],["tutorials_disabled",true],["original_t'
            'utorials",null],["in_combat",true],["menu_blocked",true],["bindings_standard",false]]'):
            with self.subTest(field=field):
                _eq('PRE_SAVE_STATE_UNVERIFIED', [], self.case.run_check(pre_save_state=lambda: dict(restored, **{field: val}),
                    pre_save_restored=True)['reason'], self.case.sender.commands)
        ae(('PASS', 'SAVE_RELOAD_VERIFIED'), (lambda o: gv(o, 'status reason'))(self.case.run_check(pre_save_state=lambda: restored,
            pre_save_restored=True)))
        self.setUp()
        self.case.capture, calls = (self.recovery_capture(), [])
        ae(_jt('["PRE_SAVE_STATE_UNVERIFIED",2,1,[]]'), ((res_c := self.case.run_check(pre_save_state=lambda: (calls.append(1),
            dict(ready(), equipment_restored=True, in_combat=len(calls) > 1))[1]))['reason'], len(calls), len(sub2(res_c, 'commands', 'save_attempts')),
            self.case.sender.commands))

    def test_console_pair_escape_and_dismissal_boundaries(self):
        _0 = self.recovery_capture
        frames = _jl(FIXTURE.with_name('run24-console.json').read_text())
        c = self.case
        for entered in (False, True):
            with self.subTest(after_enter=entered):
                closed = frames['closed'] if entered else frames['before']
                af(wq._postload_console_panel_proof(closed)['closed'])
                cmd = mk('enter_sent refusal_frame save_refusal after_enter_console_proof console_reference', entered, (before := frames['before']),
                    _f0(before), {'open': True}, {'before': before['image'], 'open': sub2(frames, 'open', 'image')})
                clear = copy.deepcopy(closed)
                clear['image']['qa_menu_regions'] = sub2(clear_frame('clear'), 'image', 'qa_menu_regions')
                _eq(True, ['Escape', 'Enter'] if entered else ['Enter'], True,
                    (res := wq.dismiss_save_refusal(c.sender, cmd,
                    lambda l: copy.deepcopy(frames['open'] if l.endswith('before-console-close') else closed if l.endswith('before-dismiss') else clear),
                    c.clock.sleep, dict(c.closed_world_reference(), frame=before)))['closed'], res['keys'],
                    sub2(res, 'console_closed_before_dismissal', 'closed'))
        cmd2 = mk('enter_sent refusal_frame save_refusal after_enter_console_proof console_reference', True, frames['before'], _f0(frames['before']),
            {'open': True}, {'before': sub2(frames, 'before', 'image'), 'open': sub2(frames, 'open', 'image')})
        for fkey, exp_keys in _jl('[["open",["Escape"]],["closed",[]]]'):
            r = wq.dismiss_save_refusal(c.sender, cmd2, lambda _: copy.deepcopy(frames[fkey]), c.clock.sleep)
            ae((False, exp_keys), gv(r, 'closed keys'))
        self.setUp()
        c = self.case
        _eq('SAVE_REFUSED_BY_GAME', [], wq.send_guarded_console_command(c.sender, 'save ' + wq.QA_SAVE_NAME, capture=lambda _: refused_frame(),
            closed_world_reference=c.closed_world_reference(), sleep=c.clock.sleep)['reason'], c.sender.keys)
        with pn(wq.time, 'sleep', c.clock.sleep):
            p = wq.protect_qa_player(c.sender, clear_frame('arrival'), lambda l: clear_frame(l, console=c.sender.in_console))
        ae(_jt('["REFUSED",[],false,[]]'), (p['status'], c.sender.commands, c.sender.in_console, c.sender.keys))
        self.assertRaises(ValueError, lambda: wq.send_guarded_console_command(c.sender, 'tgm', capture=lambda l: clear_frame(l),
            closed_world_reference=c.closed_world_reference(), sleep=c.clock.sleep))
        ae([], c.sender.keys)
        codes = []
        names = {v: k for k, v in wq.SCAN.items()}
        sender = wq.InputSender(4242, foreground_pid=lambda: 4242, send_scan=lambda code,
            up: (codes.append((code, up)), None if up else c.sender.key(names[code]))[0], sleep=c.clock.sleep)
        with pn(wq.time, 'sleep', c.clock.sleep):
            out = wq.protect_qa_player(sender, clear_frame('arrival'), lambda l: clear_frame(l, console=c.sender.in_console))
        ae(_jt('["REFUSED",[],[]]'), (out['status'], c.sender.commands, codes))
        sender.key('Escape')
        ae((1, True), codes[-1])
        for label, setup, check_fn in (('empty_ref', lambda: setattr(self.case, 'capture', _0()),
            lambda: ae(('SAVE_REFUSED_BY_GAME', []), (lambda r: (r['reason'], self.case.sender.keys))(self.case.run_check(closed_world_reference={})))),
            ('pass_retry', lambda: setattr(self.case, 'capture', _0()), lambda: ae(('PASS', True, ['Enter'], 2,
            ['save ' + wq.QA_SAVE_NAME, 'load ' + wq.QA_SAVE_NAME]), (lambda r: (r['status'], *gv(r['save_refusal_dismissal'], 'closed keys'),
            len(sub2(r, 'commands', 'save_attempts')), self.case.sender.commands))(self.case.run_check()))),
            ('budget_ask', lambda: setattr(self.case, 'capture', _0()), lambda: ae(('UNVERIFIED', wq.NATIVE_SESSION_BUDGET, [1], [], 1),
            (lambda a: (lambda r: (*gv(r, 'status reason'), a, self.case.sender.commands,
            len(sub2(r, 'commands', 'save_attempts'))))(self.case.run_check(second_attempt_fits=lambda: a.append(1) or False)))([]))),
            ('budget_ok', lambda: setattr(self.case, 'capture', _0()), lambda: ae(('PASS', 2),
            (lambda r: (r['status'], len(sub2(r, 'commands', 'save_attempts'))))(self.case.run_check(second_attempt_fits=lambda: True)))),
            ('persistent', lambda: setattr(self.case, 'capture', _0(persistent=True)),
            lambda: ae(_jt('["UNVERIFIED","SAVE_REFUSED_BY_GAME",[],["Enter"]]'), (lambda r: (*gv(r, 'status reason'), self.case.sender.commands,
            self.case.sender.keys))(self.case.run_check()))), ('no_signal', lambda: setattr(self.case, 'capture', _0()),
            lambda: at((lambda r: r['status'] != 'PASS' and len(sub2(r, 'commands', 'save_attempts')) == 2)(self.case.run_check(signal=False))))):
            with self.subTest(case=label):
                self.setUp()
                setup()
                check_fn()
        self.setUp()
        c = self.case
        c.sender.make_save = False
        cap4 = _0(refuse_after_enter=True)
        c.capture = lambda l: (setattr(c.sender, 'make_save', True) if l == 'save-refusal-closed-confirmed' else None, cap4(l))[1]
        ae(_jt('["PASS",["Escape","Enter"],2]'), ((r4 := c.run_check())['status'], sub2(r4, 'save_refusal_dismissal', 'keys'),
            c.sender.commands.count('save ' + wq.QA_SAVE_NAME)))
        self.setUp()
        c = self.case
        cap7 = _0()
        c.capture = lambda l: (setattr(c.sender, 'lose_at', 'after_open') if l == 'save-refusal-closed-confirmed' else None, cap7(l))[1]
        ae(_jt('["UNVERIFIED","SAVE_REFUSED_BY_GAME",[],2]'), ((r7 := c.run_check())['status'], r7['reason'], c.sender.commands,
            len(sub2(r7, 'commands', 'save_attempts'))))
        self.setUp()
        c = self.case
        nf = clear_frame('notification')
        sub2(nf, 'image', 'qa_menu_regions')['notification'] = sub2(refused_frame(), 'image', 'qa_menu_regions')['notification']
        c.capture = lambda l: nf
        _eq('SAVE_REFUSED_BY_GAME', [], c.run_check()['reason'], c.sender.keys)
        uf = clear_frame('unknown-menu')
        sub2(uf, 'image', 'qa_menu_regions').update(modal=[1] * 384, modal_dark_fraction=1, modal_light_fraction=0.05, modal_contrast=30)
        c.capture = lambda l: uf
        _eq('SAVE_REFUSED_BY_GAME', [], c.run_check()['reason'], c.sender.keys)
        for bad_mode in ('empty_modal', 'rev_grid'):
            self.setUp()
            c = self.case
            cap = _0()

            def wrap(l, _cap=cap, _m=bad_mode):
                f = _cap(l)
                if l.startswith('save-refusal-closed'):
                    if _m == 'empty_modal':
                        f['image']['qa_menu_regions'] = {'modal': []}
                    else:
                        f['image']['grid'] = list(reversed(sub2(f, 'image', 'grid')))
                return f
            c.capture = wrap
            r = c.run_check()
            _eq('SAVE_REFUSED_BY_GAME', [], r['reason'], c.sender.commands)
            if bad_mode == 'empty_modal':
                ae(['Enter'], c.sender.keys)

    def test_c14_pre_save_redraw_restores_equipment_or_fails_closed(self):
        import inspect, textwrap, time as _time
        from test_action_qa import ready
        ae(90.0, inspect.signature(wq.await_go_skyrim_close).parameters['timeout_s'].default)
        lines = inspect.getsource(wq).split('\n')
        pad = len(lines[(start := next((i for i, l in enumerate(lines) if l.strip() == 'def read_pre_save_state():')))]) - len(lines[start].lstrip())
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= pad))
        for restorable in (True, False):
            with self.subTest(restorable=restorable):
                self.setUp()
                game = dict(ready(), equipment_restored=False, weapon_drawn=True)
                sent = []

                def await_state(reply, pred, guard=None):
                    if not restorable:
                        raise wq.NativeQAError('NATIVE_STATE_TIMEOUT')
                    game.update(equipment_restored=True, weapon_drawn=False)
                    at(pred(dict(game, ok=True)))
                    return dict(game, ok=True)
                native = type('N', (), {'request': lambda self_, cmd, guard=None: sent.append(cmd) or {'ok': True}, 'await_state': lambda self_, *a,
                    **k: await_state(*a, **k)})()
                ns = mk('read_save_check_state native res ui_sender _native_poll_guard time NativeQAError', lambda: dict(game), native, (res := {}),
                    type('U', (), {'guard': None})(), lambda g: g, _time, wq.NativeQAError)
                exec(textwrap.dedent('\n'.join(lines[start:end])), ns)
                out = self.case.run_check(pre_save_state=ns['read_pre_save_state'])
                at('equipment_restore' == sent[0] and sub2(res, 'save_check_equipment_restore', 'before_drawn') is True)
                if restorable:
                    ae(_jt('["PASS","SAVE_RELOAD_VERIFIED",true]'), (*gv(out, 'status reason'),
                        sub2(res, 'save_check_equipment_restore', 'state')['equipment_restored']))
                else:
                    ae(_jt('["UNVERIFIED","PRE_SAVE_STATE_UNVERIFIED","NATIVE_STATE_TIMEOUT",[]]'),
                        (*gv(out, 'status reason'), sub2(res, 'save_check_equipment_restore', 'error'), self.case.sender.commands))
