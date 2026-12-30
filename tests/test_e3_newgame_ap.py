from fixture import po, put, rbytes, md, ae, af, at, ain, pm, pn
import os, struct, sys, tempfile, time, types, unittest
from pathlib import Path
from unittest import mock
import fixture
import modops_newgame as ng
from fixture_ess import make_sse_save
import json
_jl = json.loads
ACTIVE = ['Skyrim.esm', 'Update.esm', 'AlternatePerspective.esp']

class Sender:

    def __init__(self):
        self.keys = []

    def send(self, pid, key):
        self.keys.append(key)

    def typed(self):
        out = []
        line = ''
        for k in self.keys:
            if k == 'enter':
                out, line = ([*out, line], '')
            elif k != 'grave':
                line += ' ' if k == 'space' else '.' if k == 'period' else k if len(k) == 1 else f'<{k}>'
        return out
subrec = lambda tag, p: tag + struct.pack('<H', len(p)) + p
record = lambda kind, fid, body, flags=0: kind + struct.pack('<IIIIHH', len(body), flags, fid, 0, 44, 0) + body
group = lambda lbl, items: (lambda b: b'GRUP' + struct.pack('<I', 24 + len(b)) + lbl + struct.pack('<IIHH', 0, 0, 0, 0) + b)(b''.join(items))
vmad = lambda s: struct.pack('<HHH', 5, 2, 1) + struct.pack('<H', len(s.encode())) + s.encode() + b'\x00\x00\x00'

def make_ap_plugin(path):
    own = 1 << 24
    tes4 = record(b'TES4', 0, subrec(b'HEDR', struct.pack('<fII', 1.7, 3, 2048)) + subrec(b'MAST', b'Skyrim.esm\x00') + subrec(b'DATA', b'\x00' * 8))
    acti = record(b'ACTI', own | 2048, subrec(b'EDID', b'APMenuBase\x00') + subrec(b'VMAD', vmad('APOpenStartMenu')))
    menu = record(b'REFR', own | 2049, subrec(b'NAME', struct.pack('<I', own | 2048)))
    trig = record(b'REFR', own | 2050, subrec(b'NAME', struct.pack('<I', 16)) + subrec(b'VMAD', vmad('APEnterGameTrigger')))
    cell = record(b'CELL', own | 2047, subrec(b'FULL', b'???\x00'))
    put(path, tes4 + group(b'ACTI', [acti]) + group(b'CELL', [cell, menu, trig]))

class E3(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saves = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def ess(self, name='modopsng', location='Whiterun', plugins=None, skse=5):
        (self.saves / (name + '.ess')).write_bytes(make_sse_save(full=plugins or ACTIVE, location=location))
        if skse is not None:
            (self.saves / (name + '.skse')).write_bytes(b'x' * skse)
        self._tick = getattr(self, '_tick', 0) + 1
        stamp = time.time_ns() + self._tick * 10000000
        for p in self.saves.glob(name + '.*'):
            os.utime(p, ns=(stamp, stamp))

    def owner(self, name, size=7):
        put(self.saves / name, b'o' * size)

    def test_resolve_ap_refs_and_missing(self):
        make_ap_plugin((esp := (self.saves / 'AlternatePerspective.esp')))
        refs = ng.resolve_ap_refs(esp, (order := _jl('["Skyrim.esm","Update.esm","Other.esp","AlternatePerspective.esp"]')))
        ae((['03000801'], ['03000802'], 'FE000456', '02000801'), (refs['menu'], refs['trigger'], ng.runtime_formid(order, 'Other.esp', 1193046,
            lambda n: n == 'Other.esp'), ng.runtime_formid(order, 'AlternatePerspective.esp', 2049, lambda n: n == 'Other.esp')))
        put(esp, rbytes(esp).replace(b'APEnterGameTrigger', b'apentergametrigger'))
        ae((['02000802'], ['???']), ((refs2 := ng.resolve_ap_refs(esp, ACTIVE))['trigger'], refs2['start_cells']))
        import modops_lstring as _ls
        md((loc_dir := (self.saves / 'loc_ap')) / 'Strings')
        put(loc_dir / 'Strings/AlternatePerspective_English.STRINGS', _ls.build_table([(519, 'Localized Start'.encode('utf-8') + b'\x00')]))
        loc_esp = loc_dir / 'AlternatePerspective.esp'
        loc_data = bytearray(rbytes(esp))
        loc_data[8:12] = struct.pack('<I', 128)
        put(loc_esp, bytes(loc_data).replace(subrec(b'FULL', b'???\x00'), subrec(b'FULL', struct.pack('<I', 519))))
        ae(['Localized Start'], ng.resolve_ap_refs(loc_esp, ACTIVE)['start_cells'])
        put(esp, rbytes(esp).replace(b'apentergametrigger', b'APEnterGameTriggxx'))
        with self.assertRaises(ng.NewGameError):
            ng.resolve_ap_refs(esp, ACTIVE)

    def test_landing_from_ess_cases(self):
        self.ess()
        r = ng.landing_from_ess(self.saves / 'modopsng.ess', ACTIVE)
        ae(('PASS', 'Whiterun'), (r['status'], r['location']))
        for loc in ('', 'AP Start Cell', '???'):
            self.ess(location=loc)
            r = ng.landing_from_ess(self.saves / 'modopsng.ess', ACTIVE)
            ae(('UNVERIFIED', 'STILL_IN_START_CELL'), (r['status'], r['reason']))
        self.ess(location='Hall of Beginnings')
        ae('STILL_IN_START_CELL', ng.landing_from_ess(self.saves / 'modopsng.ess', ACTIVE, exact=['Hall of Beginnings'])['reason'])
        self.ess(plugins=ACTIVE + ['Gone.esp'])
        ae(('FAIL', ['Gone.esp']), ((r2 := ng.landing_from_ess(self.saves / 'modopsng.ess', ACTIVE))['status'], r2['missing_masters']))
        self.ess(plugins=['Skyrim.esm'])
        ae('AP_NOT_IN_PLUGIN_TABLE', ng.landing_from_ess(self.saves / 'modopsng.ess', ACTIVE)['reason'])
        put(self.saves / 'modopsng.ess', b'junk')
        ae('UNVERIFIED', ng.landing_from_ess(self.saves / 'modopsng.ess', ACTIVE)['status'])

    def test_drive_console_and_prove_landing(self):
        sender, hooks = (Sender(), [])
        ng.drive_ap(sender, 1, _jl('{"menu":["03000801"],"trigger":["03000802"]}'), sleep=lambda _s: None, on_hook=lambda tag, p: hooks.append((tag,
            p)))
        ae(((['prid 03000801', 'activate player'], '<down>'), [('before_ap_menu', 1), ('ap_menu', 1), ('after_moveto', 1)]),
            (((lines := sender.typed())[:2], lines[2]), hooks))
        at(lines.index('prid 03000801') < lines.index('player.moveto 03000802'))
        chargen = ng.MENU_STEPS[(r_idx := next((i for i, s in enumerate(ng.MENU_STEPS) if s.get('key') == 'r'))):]
        at(any((s.get('hook') == 'before_chargen' for s in ng.MENU_STEPS[:r_idx]))
            and _jl('["r","left","enter","p","enter","left","enter"]') == [s['key'] for s in chargen if 'key' in s])
        ae(self.saves / 'docs/Saves', ng.resolve_saves_dir((ctx_local := types.SimpleNamespace(ini=self.saves / 'docs',
            profile_dir=self.saves / 'prof'))))
        (self.saves / 'prof').mkdir()
        put(self.saves / 'prof/settings.ini', b'\xef\xbb\xbf[General]\nname=%s@ByteArray(\\x00)\nLocalSaves=true ; enabled\n')
        ae(self.saves / 'prof/saves', ng.resolve_saves_dir(ctx_local))
        put(self.saves / 'prof/settings.ini', 'local_saves = 1 # comment\n')
        ae(self.saves / 'prof/saves', ng.resolve_saves_dir(ctx_local))
        put(self.saves / 'prof/settings.ini', 'LocalSaves=false\n')
        ae(self.saves / 'docs/Saves', ng.resolve_saves_dir(ctx_local))
        with self.assertRaises(ng.NewGameError):
            ng.drive_ap(Sender(), 1, _jl('{"menu":["1"],"trigger":["2"]}'), judge=lambda _s: False, sleep=lambda _s: None)
        ng.console_save((s2 := Sender()), 1, sleep=lambda _s: None)
        ng.console_load(s2, 1, sleep=lambda _s: None)
        ae(['save modopsng', 'load modopsng'], s2.typed())
        with self.assertRaises(ng.NewGameError):
            ng.console_save(s2, 1, '../x')
        s3, clock, locs, seen = (Sender(), [0], ['AP Start Cell', 'AP Start Cell', 'Whiterun'], [0])

        def sleep(sec):
            clock[0] += sec
            saves = [l for l in s3.typed() if l == 'save modopsng']
            while seen[0] < len(saves):
                self.ess(location=locs[min(seen[0], 2)])
                seen[0] += 1
        ae(('PASS', 3), (ng.prove_landing(s3, 1, saves_dir=self.saves, active=ACTIVE, deadline=1000, sleep=sleep, now=lambda: clock[0])['status'],
            seen[0]))
        for p in self.saves.glob('modopsng.*'):
            p.unlink()
        s4, c4, con_open, buf, closes, stray = (Sender(), [0], [True], [[]], [0], [])
        orig_send = s4.send
        s4.closes = lambda: closes[0]

        def parity_send(pid, key):
            orig_send(pid, key)
            if key == 'grave':
                closes[0] += con_open[0]
                con_open[0] = not con_open[0]
                buf[0].clear()
            elif not con_open[0]:
                stray.append(key)
            elif con_open[0]:
                if key == 'enter':
                    if ''.join(buf[0]) == 'save modopsng':
                        self.ess(location='Helgen Inn')
                    buf[0].clear()
                else:
                    buf[0].append(' ' if key == 'space' else '.' if key == 'period' else key)
        s4.send = parity_send
        ae(('PASS', 'Helgen Inn', [], False), ((res4 := ng.prove_landing(s4, 1, saves_dir=self.saves, active=ACTIVE, deadline=1000,
            sleep=lambda s: c4.__setitem__(0, c4[0] + s), now=lambda: c4[0]))['status'], res4['location'], stray, con_open[0]))
        for p in self.saves.glob('modopsng.*'):
            p.unlink()
        c2 = [0]
        ae(('UNVERIFIED', True, 30), (ng.prove_landing(Sender(), 1, saves_dir=self.saves, active=ACTIVE, deadline=30, sleep=lambda s: c2.__setitem__(0,
            c2[0] + s), now=lambda: c2[0])['status'], all((0 <= code <= 127 for code, _ in ng.SCANCODES.values())), (ng.SCANCODES['up'],
            ng.SCANCODES['down'], ng.SCANCODES['left'], ng.SCANCODES['right']) == ((72, True), (80, True), (75, True), (77, True)) and 30))
        import ctypes
        calls = []
        sent = []

        class U32:
            IsIconic = staticmethod(lambda h: calls.append(('iconic', h)) or True)
            ShowWindow = staticmethod(lambda h, n: calls.append(('show', h, n)) or True)
            SetForegroundWindow = staticmethod(lambda h: calls.append(('fg', h)) or True)
            SendInput = staticmethod(lambda n, p, sz: sent.append((p._obj.ki.wVk, p._obj.ki.wScan, p._obj.ki.dwFlags)) or 1)
        with po(ctypes, 'WinDLL', U32), po(ng.time, 'sleep'):
            ng.KeySender(lambda _pid: 777).send(1, 'up')
        ae(([('iconic', 777), ('show', 777, 9), ('fg', 777)], [(0, 72, 9), (0, 72, 11)]), (calls, sent))

    def test_saves_cosave_ini_and_close_on_error(self):
        self.owner('owner1.ess')
        self.owner('Autosave1.ess')
        at(ng.saves_exist(self.saves))
        before = ng.snapshot_saves(self.saves)
        self.ess()
        at(ng.owner_saves_untouched(before, ng.snapshot_saves(self.saves)))
        self.owner('Save1_X.ess')
        put(self.saves / 'Save1_X.skse', b'c')
        ae(['Save1_X.ess', 'Save1_X.skse'], ng.new_cycle_saves(before, ng.snapshot_saves(self.saves)))
        self.owner('Autosave1.ess', 9)
        af(ng.owner_saves_untouched(before, ng.snapshot_saves(self.saves)))
        for p in self.saves.glob('modopsng.*'):
            p.unlink()
        self.ess(skse=None)
        ae('COSAVE_MISSING', ng.cosave_status(self.saves)['reason'])
        self.ess(skse=0)
        ae('COSAVE_ZERO_BYTES', ng.cosave_status(self.saves)['reason'])
        self.ess(skse=5)
        ae('PASS', ng.cosave_status(self.saves)['status'])
        with mock.patch.dict(sys.modules, {'modops_loggates': (stub := types.ModuleType('modops_loggates'))}):
            ae('UNVERIFIED', ng.cosave_log_gate('')['status'])
        stub.skse_cosave_problems = lambda text: [l for l in text.splitlines() if 'cosave' in l]
        with mock.patch.dict(sys.modules, {'modops_loggates': stub}):
            ae(('PASS', 'FAIL'), (ng.cosave_log_gate('ok')['status'], ng.cosave_log_gate('bad cosave')['status']))
        ae(('0', '9999'), ((ini := ng.ini_overrides()['SkyrimPrefs.ini'])['MAIN', 'bSaveOnTravel'], ini['SaveGame', 'fAutosaveEveryXMins']))
        closed = []
        closed2 = []
        r1 = ng.run_ap_cycle({'timeout_seconds': 60}, saves_dir=self.saves, active=ACTIVE, refs=_jl('{"menu":["1"],"trigger":["2"]}'),
            launch=lambda: 7, close=closed.append, sender=Sender(), read_skse_log=lambda: '', judge=lambda _s: False, sleep=lambda _s: None)
        boom = type('Boom', (Sender,), {'send': lambda _s, _p, _k: (_ for _ in ()).throw(RuntimeError('boom'))})()
        ae(('FAIL', [7], 'FAIL', [3]), (r1['status'], closed, ng.run_ap_cycle({}, saves_dir=self.saves, active=ACTIVE,
            refs=_jl('{"menu":["1"],"trigger":["2"]}'), launch=lambda: 3, close=closed2.append, sender=boom, read_skse_log=lambda: '', sleep=lambda _s: None)['status'], closed2))

    def run_cycle(self, *, skse_after=5, location='Whiterun', gate='ok', touch_owner=False, ap_save=False, hooks=None, autosave=5):
        sender, clock, launches, seen = (Sender(), [0], [], [0])
        self.owner('owner1.ess')

        def sleep(seconds):
            clock[0] += seconds
            saves = [l for l in sender.typed() if l == 'save modopsng']
            if autosave is not None and len(launches) == 2 and (sender.keys[-2:] == ['t',
                'enter']) and (not (self.saves / 'Autosave1_NEW.ess').exists()):
                self.owner('Autosave1_NEW.ess')
                put(self.saves / 'Autosave1_NEW.skse', b'c' * autosave)
            while seen[0] < len(saves):
                seen[0] += 1
                self.ess(location=location, skse=5 if len(launches) < 2 else skse_after)
                if touch_owner:
                    self.owner('owner1.ess', 99)
                if ap_save:
                    self.owner('Save1_X.ess')
                    put(self.saves / 'Save1_X.skse', b'c')
        stub = types.ModuleType('modops_loggates')
        if gate == 'ok':
            stub.skse_cosave_problems = lambda _t: []
        with mock.patch.dict(sys.modules, {'modops_loggates': stub}):
            res = ng.run_ap_cycle({'timeout_seconds': 60}, saves_dir=self.saves, active=ACTIVE, refs=_jl('{"menu":["1"],"trigger":["2"]}'),
                launch=lambda: launches.append(1) or len(launches), close=lambda _p: None, sender=sender, read_skse_log=lambda: '', sleep=sleep, now=lambda: clock[0], on_hook=None if hooks is None else lambda tag, _p: tag in ('reload_menu', 'after_load') and hooks.append((tag, sender.typed()[-1:])))
        return (res, launches)

    def test_newgame_data_loaded_wait_floor_is_menu_timeout(self):
        import inspect, modops, modops_stability as st
        at('max(MENU_TIMEOUT, int(spec.get("launch_timeout", 180)))' in (src := inspect.getsource(modops.go_ap_cycle)) and 'max(180,' not in src
            and ('launch(ctx, timeout=int(spec.get("launch_timeout", 180))' in src))
        ae(900, st.MENU_TIMEOUT)

    def test_cycle_outcomes(self):
        r_ap, _ = self.run_cycle(ap_save=True)
        ae(('PASS', _jl('["Autosave1_NEW.ess","Autosave1_NEW.skse","Save1_X.ess","Save1_X.skse"]'), False, True), (r_ap['status'], r_ap['cycle_saves'],
            (self.saves / 'Save1_X.ess').exists() or (self.saves / 'Save1_X.skse').exists(), (self.saves / 'owner1.ess').exists()))
        r_ok, l_ok = self.run_cycle(hooks=(hooks := []))
        ae(((('PASS', 2, True, 'Autosave1_NEW'), ['owner1.ess']), [('reload_menu', ['save modopsng']), ('after_load', ['load modopsng'])]),
            (((r_ok['status'], len(l_ok), r_ok['owner_saves_untouched'], r_ok['autosave']['save']), sorted((p.name for p in self.saves.iterdir()))),
            hooks))
        for name, kw, exp_status, exp_launches in _jl((
            '[["zero_cosave",{"skse_after":0},"FAIL",null],["owner_touch",{"touch_owner":true},"FAIL",n'
            'ull],["missing_gate",{"gate":"missing"},"UNVERIFIED",null],["never_landed",{"location":"AP'
            ' Start Cell"},"UNVERIFIED",1],["no_autosave",{"autosave":null},"UNVERIFIED",2],["broken_au'
            'tosave",{"autosave":0},"FAIL",2]]'
        )):
            with self.subTest(name=name):
                res, launches = self.run_cycle(**kw)
                ae(exp_status, res['status'])
                if kw.get('touch_owner'):
                    af(res['owner_saves_untouched'])
                if exp_launches is not None:
                    ae(exp_launches, len(launches))

class TeardownAndRetryTests(unittest.TestCase):

    def setUp(self):
        import fixture as _fx
        self._fx = type('_Case', (_fx.FakeMO2, unittest.TestCase), {'runTest': lambda _s: None})()
        self._fx.setUp()
        self.addCleanup(self._fx.doCleanups)

    def test_mo2_teardown_and_ap_cycle_retry_contract(self):
        import argparse, subprocess
        import modops
        import modops_stability as st
        import modops_worldqa as wq
        (case := self._fx).catalog([])
        md(case.ctx.profile_dir)
        t = [0.0]

        def advance(dt):
            t[0] += dt
        seq1 = iter(_jl('[["ModOrganizer.exe","usvfs_proxy_x64.exe"],["usvfs_proxy_x64.exe"],[]]'))
        sleeps1 = []
        with po(modops, 'terminate_tree') as kill_fn:
            res1 = modops._wait_mo2_teardown(888, 1234, timeout=5.0, processes=lambda: next(seq1, []), start_fn=lambda _p: 1234,
                sleep=lambda s: (sleeps1.append(s), advance(s)), monotonic=lambda: t[0])
        ae(([], [0.5, 0.5]), (res1, sleeps1))
        kill_fn.assert_not_called()
        t[0] = 0.0
        killed = [False]
        with po(modops, 'terminate_tree', se=lambda *_a, **_kw: killed.__setitem__(0, True)) as kill_fn:
            res2 = modops._wait_mo2_teardown(888, 1234, timeout=1.0, processes=lambda: [] if killed[0] else ['ModOrganizer.exe'],
                start_fn=lambda _p: 1234, sleep=advance, monotonic=lambda: t[0])
        ae([], res2)
        kill_fn.assert_called_once_with(888, timeout=15)
        for label, st_val, fn_val, procs in (('pid_reuse', 1234, 9999, lambda: ['ModOrganizer.exe']), ('none_start', None, 1234,
            lambda: ['ModOrganizer.exe']), ('unknown_start', 'unknown', 'unknown', lambda: ['ModOrganizer.exe']), ('no_mo2', 1234, 1234,
            lambda: ['usvfs_proxy_x64.exe'])):
            with self.subTest(case=label), po(modops, 'terminate_tree') as kill_fn:
                t[0] = 0.0
                res = modops._wait_mo2_teardown(888, st_val, timeout=0.5, processes=procs, start_fn=lambda _p, v=fn_val: v, sleep=advance,
                    monotonic=lambda: t[0])
                at(res)
                kill_fn.assert_not_called()
        t[0] = 0.0
        with po(modops, 'terminate_tree') as kill_fn:
            ae(['process_probe_error'], modops._wait_mo2_teardown(888, 1234, timeout=0.5, processes=lambda: (_ for _ in ()).throw(OSError('busy')),
                start_fn=lambda _p: 1234, sleep=advance, monotonic=lambda: t[0]))
        kill_fn.assert_not_called()
        for exc in (OSError('denied'), subprocess.TimeoutExpired('taskkill', 15)):
            t[0] = 0.0
            with self.subTest(exc=type(exc).__name__), po(modops, 'terminate_tree', se=exc) as kill_fn:
                res = modops._wait_mo2_teardown(888, 1234, timeout=0.5, processes=lambda: ['ModOrganizer.exe'], start_fn=lambda _p: 1234,
                    sleep=advance, monotonic=lambda: t[0])
                ae(['modorganizer.exe'], res)
                kill_fn.assert_called_once_with(888, timeout=15)
        ctx = case.ctx
        b_e3 = ctx.backup / 'saves-e3'
        md(b_e3)
        put(b_e3 / 'manifest.json', '{"schema": "modops.minimal-save-backup.v1", "count": 0}')
        verify_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget = verify_budget
        ctx._go_report = modops._go_verify_record(argparse.Namespace(play=False, no_world_qa=False))
        cat_spec = {'enabled': True, 'launch_timeout': 10}
        put(ctx.profile_dir / 'SkyrimPrefs.ini', '[MAIN]\nbSaveOnPause=1\n')
        ap = case.base / 'AlternatePerspective.esp'
        put(ap, b'')
        wait_calls = []
        close_order = []
        wait_seq = [[]]

        def fake_wait(mo2_pid=None, mo2_start=None, *, timeout=30.0, **_kw):
            wait_calls.append((mo2_pid, mo2_start, timeout))
            close_order.append(('wait', mo2_pid, mo2_start))
            return wait_seq.pop(0) if wait_seq else []

        def fake_stop(orig):
            close_order.append(('stop', orig))
            return []
        cycle_calls = [0]

        def launch_two_stage(c, **_kw):
            cycle_calls[0] += 1
            n = cycle_calls[0]
            c._go_launch_budget.backup = b_e3
            c._go_launch_budget.claim()
            if n == 1:
                c._last_game_launch = _jl('{"mo2_pid":701,"mo2_start":101,"booted":true,"game_pids":[901]}')
                c._go_launch_budget.observe({901})
                return True
            if n == 2:
                c._last_game_launch = _jl('{"mo2_pid":702,"mo2_start":null,"booted":false,"game_pids":[]}')
                raise modops.ModopsError('[launch] SkyrimSE.exe not observed; crash: none')
            c._last_game_launch = _jl('{"mo2_pid":703,"mo2_start":103,"booted":true,"game_pids":[902]}')
            c._go_launch_budget.observe({902})
            return True

        def two_stage_cycle(spec, *, launch, close, **_kw):
            try:
                close(launch())
                close(launch())
                return {'status': 'PASS'}
            except Exception as exc:
                return {'status': 'FAIL', 'error': f'{type(exc).__name__}: {exc}'}
        import contextlib
        _ap_refs = _jl('{"menu":["1"],"trigger":["2"],"start_cells":[]}')
        def _rep(): return {k: v for k, v in ctx._go_report['new_game_e3_launch'].items() if k != 'session_saves'}
        def _gl(mp, ms, boot, pids): return {'mo2_pid': mp, 'mo2_start': ms, 'booted': boot, 'game_pids': pids}
        def _run_ap(launch_fn, *, cycle=two_stage_cycle, wait_fn=fake_wait, stop_fn=None, pids=None, dl=False, crash=None,
                    restore=None, ime=False, sleep_m=True, raises=None):
            with contextlib.ExitStack() as stk:
                stk.enter_context(pn(modops, '_esl_lookup', lambda _c: (lambda _n: False, {'alternateperspective.esp': (ap, 'AP')})))
                stk.enter_context(pm('modops_newgame.resolve_ap_refs', _ap_refs))
                stk.enter_context(po(modops, '_wait_mo2_teardown', se=wait_fn))
                if stop_fn is not None: stk.enter_context(po(st, 'stop_owned_skyrim', se=stop_fn))
                if pids is not None: stk.enter_context(po(st, 'skyrim_pids', se=pids))
                if dl: stk.enter_context(po(st, '_data_loaded', True))
                if crash is not False: stk.enter_context(po(st, 'latest_crash', crash))
                if restore is not None: stk.enter_context(po(wq, 'restore_stale', se=restore))
                if ime:
                    stk.enter_context(pm('modops_ime.GameImeGuard')).return_value.ensure.return_value = {'status': 'IME_CLOSED'}
                lm = stk.enter_context(po(modops, 'launch', se=launch_fn))
                sm = stk.enter_context(po(modops.time, 'sleep')) if sleep_m else None
                if raises:
                    with self.assertRaises(raises): modops.go_ap_cycle(ctx, cycle=cycle, spec=cat_spec)
                    return None, lm, sm
                return modops.go_ap_cycle(ctx, cycle=cycle, spec=cat_spec), lm, sm

        ev, launch_mock, sleep_fn = _run_ap(launch_two_stage, stop_fn=fake_stop, pids=[{901}, {902}], dl=True, ime=True)
        ae(('PASS', 3), (ev['status'], launch_mock.call_count))
        at(ctx._go_launch_budget is verify_budget)
        ae((_jl('{"launch_attempts":3,"game_pids":[901,902],"retries":1}'), [('wait', None, None), ('stop', set()),
            ('wait', 701, 101), ('wait', None, None), ('wait', 702, None), ('stop', set()), ('wait', 703, 103)]), (_rep(), close_order))
        ain(mock.call(3.0), sleep_fn.call_args_list)

        for mp, ms, gp, msg, cr, blk in (
            (703, None, [903], '[launch] SkyrimSE.exe exited during 60 s boot check: crash', None, False),
            (704, None, [], '[launch] SkyrimSE.exe not observed; crash: recent.log', {'log': 'recent.log'}, False),
            (705, 105, [], '[launch] SkyrimSE.exe not observed; crash: none', None, True),
        ):
            (ctx.profile_dir / 'modops-newgame-e3.json').unlink(missing_ok=True)
            wait_calls.clear()
            wait_seq[:] = _jl('[[],["usvfs_proxy_x64.exe"]]') if blk else []
            def _f(c, _mp=mp, _ms=ms, _gp=gp, _m=msg, **_kw):
                c._last_game_launch = _gl(_mp, _ms, False, _gp)
                raise modops.ModopsError(_m)
            res, lm, _ = _run_ap(_f, crash=cr)
            ae(('FAIL', 1), (res['status'], lm.call_count))
            at(ctx._go_launch_budget is verify_budget)

        wait_calls.clear()
        wait_seq.clear()
        miss_n = [0]
        def launch_always_missed(c, **_kw):
            miss_n[0] += 1
            c._go_launch_budget.backup = b_e3
            c._go_launch_budget.claim()
            c._last_game_launch = _gl(710 + miss_n[0], None, False, [])
            raise modops.ModopsError('[launch] SkyrimSE.exe not observed; crash: none')
        ev_miss, lm_miss, _ = _run_ap(launch_always_missed)
        ae(('FAIL', 2, _jl('{"launch_attempts":2,"game_pids":[],"retries":1}')), (ev_miss['status'], lm_miss.call_count, _rep()))
        at((711, None, 30.0) in wait_calls and (712, None, 30.0) in wait_calls)

        pre_n = [0]
        def launch_claim_then_preclaim_fail(c, **_kw):
            pre_n[0] += 1
            if pre_n[0] == 1:
                c._go_launch_budget.backup = b_e3
                c._go_launch_budget.claim()
                c._last_game_launch = _gl(720, None, False, [])
                raise modops.ModopsError('[launch] SkyrimSE.exe not observed; crash: none')
            raise modops.ModopsError('[launch] SkyrimSE.exe already running; refusing second launch')
        _run_ap(launch_claim_then_preclaim_fail)
        ae(_jl('{"launch_attempts":1,"game_pids":[],"retries":1}'), _rep())

        events, orig_restore = [], wq.restore_stale
        def watch_restore(path):
            if (r := orig_restore(path)): events.append(('restore', Path(path).name))
            return r
        def wait_record(mo2_pid=None, mo2_start=None, *, timeout=30.0, **_kw):
            events.append(('drain', mo2_pid, mo2_start))
            return []
        def stop_record(orig):
            events.append(('stop', orig))
            return []
        def _ridx(): return next(i for i, e in enumerate(events) if e[0] == 'restore')
        def _set_gl(mp, ms, boot, pids, err=None):
            def _fn(c, **_kw):
                c._last_game_launch = _gl(mp, ms, boot, pids)
                if err: raise err
                return True
            return _fn

        _run_ap(_set_gl(730, 600, False, [], modops.DesktopLeaseError('lease lost')), cycle=lambda _s, *, launch, **_kw: launch(),
                wait_fn=wait_record, crash=False, restore=watch_restore, sleep_m=False, raises=modops.DesktopLeaseError)
        at(ctx._go_launch_budget is verify_budget and ('drain', 730, 600) in events and events.index(('drain', 730, 600)) < _ridx())
        events.clear()

        _run_ap(_set_gl(740, 700, True, [940]), cycle=lambda _s, *, launch, **_kw: launch(), wait_fn=wait_record, stop_fn=stop_record,
                pids=ValueError('snapshot fail'), crash=False, restore=watch_restore, sleep_m=False, raises=ValueError)
        at(ctx._go_launch_budget is verify_budget and events.index(('stop', set())) < events.index(('drain', 740, 700)) < _ridx())
        events.clear()

        def post_launch_raise(_s, *, launch, **_kw):
            launch()
            raise modops.DesktopLeaseError('post-launch')
        _run_ap(_set_gl(741, 701, True, [941]), cycle=post_launch_raise, wait_fn=wait_record, stop_fn=stop_record, pids=[{941}],
                dl=True, crash=False, restore=watch_restore, ime=True, raises=modops.DesktopLeaseError)
        at(ctx._go_launch_budget is verify_budget and events.index(('stop', set())) < events.index(('drain', 741, 701)) < _ridx())
        events.clear()

        stop_attempts = [0]
        def flaky_stop(orig):
            stop_attempts[0] += 1
            events.append(('stop', orig, stop_attempts[0]))
            if stop_attempts[0] == 1: raise ValueError('tasklist hiccup')
            return []
        _run_ap(_set_gl(742, 702, True, [942]), cycle=lambda _s, *, launch, close, **_kw: close(launch()), wait_fn=wait_record,
                stop_fn=flaky_stop, pids=[{942}], dl=True, crash=False, restore=watch_restore, ime=True, raises=ValueError)
        ae(2, stop_attempts[0])
        at(ctx._go_launch_budget is verify_budget and events.index(('stop', set(), 2)) < events.index(('drain', 742, 702)) < _ridx())
        events.clear()

        reenter_n = [0]
        def launch_reenter(c, **_kw):
            reenter_n[0] += 1
            events.append(('launch_call', reenter_n[0]))
            p = 743 if reenter_n[0] == 1 else 745
            c._last_game_launch = _gl(p, p - 40, True, [p + 200])
            return True
        ev_reenter, _, _ = _run_ap(launch_reenter, cycle=lambda _s, *, launch, close, **_kw: (launch(), close(launch()), {'status': 'PASS'})[2],
                                   wait_fn=wait_record, stop_fn=stop_record, pids=[{943}, {945}], dl=True, crash=False, ime=True)
        ae('PASS', ev_reenter['status'])
        at(events.index(('launch_call', 1)) < events.index(('stop', set())) < events.index(('drain', 743, 703)) < events.index(('launch_call',
            2)) < events.index(('drain', 745, 705)))
        events.clear()
        wait_n = [0]
        (ctx.profile_dir / 'modops-newgame-e3.json').unlink(missing_ok=True)
        def interrupt_wait(mo2_pid=None, mo2_start=None, *, timeout=30.0, **_kw):
            wait_n[0] += 1
            events.append(('drain', mo2_pid, mo2_start, wait_n[0]))
            if wait_n[0] == 2: raise KeyboardInterrupt()
            return []
        _run_ap(_set_gl(744, 704, True, [944]), cycle=lambda _s, *, launch, close, **_kw: close(launch()), wait_fn=interrupt_wait,
                stop_fn=stop_record, pids=[{944}], dl=True, crash=False, restore=watch_restore, ime=True, raises=KeyboardInterrupt)
        at(ctx._go_launch_budget is verify_budget and events.index(('drain', 744, 704, 2)) < events.index(('drain', 744, 704, 3)) < _ridx())

        clock = [0.0]
        def tick():
            clock[0] += 6.0
            return clock[0]
        def _launch_miss(proc, pstart, term_se=None):
            ctx._go_launch_budget = modops.GameLaunchBudget()
            ctx._go_launch_budget.backup = b_e3
            clock[0] = 0.0
            with po(wq, 'restore_stale_overrides'), po(wq, 'prepare_plain_launch_qa', {'status': 'OK'}), po(modops, 'skyrim_running', False), po(st,
                'skyrim_pids', set()), po(modops, 'game_save_backup'), po(modops, 'require_desktop_lease', None), po(modops, 'process_start',
                pstart), po(modops.subprocess, 'Popen', proc), po(modops, 'terminate_tree', **({'se': term_se} if term_se else {})) as km, po(modops.time,
                'monotonic', se=tick), po(modops.time, 'sleep'), self.assertRaisesRegex(modops.ModopsError, 'SkyrimSE\\.exe not observed'):
                modops.launch(ctx, timeout=5, keep_open=True, keep_profile_overrides=True)
            return km
        for pid, pstart, poll_cfg, wait_err, term_err, exp_start, killed_exp in (
            (4321, 9988, ('se', _jl('[null,null,1,1]')), None, OSError('tree locked'), None, True),
            (4324, 9991, ('rv', None), subprocess.TimeoutExpired('mo2', 10), OSError('tree locked'), 9991, True),
            (4322, 9989, ('rv', 0), None, None, 9989, False),
        ):
            pm_ = mock.Mock(pid=pid)
            if poll_cfg[0] == 'se': pm_.poll.side_effect = poll_cfg[1]
            else: pm_.poll.return_value = poll_cfg[1]
            if wait_err: pm_.wait.side_effect = wait_err
            km = _launch_miss(pm_, pstart, term_err)
            if killed_exp:
                km.assert_called_once_with(pid, timeout=15)
                pm_.kill.assert_called_once_with()
                pm_.wait.assert_called_once_with(timeout=10)
                ae(exp_start, ctx._last_game_launch['mo2_start'])
            else:
                km.assert_not_called()
                pm_.kill.assert_not_called()
        ctx._go_launch_budget = modops.GameLaunchBudget()
        ctx._go_launch_budget.backup = b_e3
