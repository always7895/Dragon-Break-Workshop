import base64, contextlib, datetime as dt, io, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase as TC, mock
from unittest.mock import Mock as M
from fixture import modops, pn, po, put, rbytes, md, ae, af, at
import modops_autodebug as ad, modops_stability as stability, modops_worldqa as wq
_jl, _NS = json.loads, SimpleNamespace
_no = lambda *a, **k: None
_c = lambda v: (lambda *a, **k: dict(v) if isinstance(v, dict) else v)
_EXPECTED_KEYS = ['Grave'] + ['Space' if c == ' ' else c.upper() for c in 'coc riverwood'] + ['Enter']
_FRAMES = _jl((
    '{"plain":["menu-stall-120","iX6HycStenSVxca/wrixqJWLdFBqaFhNXnqBipGWnGxZTEZLX1xlV1haXG54jJxhEDZSaXlkaHh2bXuDdI5RXAgLKEN2YHN9gnJuVDlXLUQJBAwXWWZtb0kxRDYlDQgxCAUDAgMTExwZIFx4NwsHAgMDAgICAhkeGhouGwcGAwIAAgMCAQEDEBAaFAUEBAMC",73.63,62.79],'
    '"news":["menu-stall-300","b2hznZaJZmR2lpWUmJKKfXRvY0xfXVJLV2hqdoaaf1xSS0VJWFVaUlRUVmBmcXhYETJQXmVaXWZlYGhYTl9AMgUJJ0dgVWBna2JgRzpHLj0HAQsPNz8+PS4hKh0UBAIcAQAAAAADAwQEBQ0QBgECAwIAAAAAAAMEBAQIAwEAAQIEAgAAAAAAAgMEAwAAAAAA",56.87,54.01],'
    '"news151":["menu-stall-151","b2h0npaJZmV2lpWUl5KKfXRuY01fXVJMV2hqdYWaflxVS0RIWFVaUVRUVmBmcXdZETNPXmVaXmVlYWhYTl9CMwUJJkZhVWBna2JgSDlGKkAHAQsQNT8+PS4gKRwUBQIZAQAAAAADAwQEBQ0QBwECAwIAAAAAAAQEBAQIAwEAAQIEAgAAAAAAAgIEAwAAAAAA",56.87,54.04]}'
))

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def _mk_ctx(tmp, **extra):
    r = Path(tmp)
    ctx = _NS(mo2=r / 'MO2', game=r / 'game', ini=r / 'ini', profile='Smoke', profile_dir=r / 'profile', backup=r / 'backups', **extra)
    for k in 'mo2 game ini profile_dir backup'.split():
        md(getattr(ctx, k))
    return ctx

def live_menu_frame(kind='plain'):
    label, encoded, mean, spread = _FRAMES.get(kind, _FRAMES['plain'])
    cells = list(base64.b64decode(encoded))
    assert len(cells) == 144
    return {'path': f'offline-fixture/{label}.png', 'image': {'mean_luma': mean, 'spread_luma': spread, 'grid_size': [16, 9], 'grid': cells}}

def loading_frame():
    return {'path': 'offline-fixture/loading.png', 'image': {'mean_luma': 79.0, 'spread_luma': 40.0, 'grid_size': [16, 9],
        'grid': [15 + i * 71 % 145 for i in range(144)]}}

def console_shaded(frame):
    grid = [max(0, v - 35) if i >= 80 else v * 0.75 for i, v in enumerate(frame['image']['grid'])]
    frame['image']['grid'], frame['image']['mean_luma'] = grid, sum(grid) / len(grid)
    return frame

class MenuStallFlow(TC):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = _mk_ctx(self.tmp.name, _go_launch_budget=None)
        import modops_hostlock
        for name in ('guard_game_launch', 'handoff_gpu_to_skyrim'):
            p = pn(modops_hostlock, name, _no)
            p.start()
            self.addCleanup(p.stop)

    def simulate(self, screen='menu', *, signal=False, native_arrival=None):
        clock = _NS(now=0.0)
        clock.monotonic, clock.time, clock.sleep = lambda: clock.now, lambda: 1762000000.0 + clock.now, lambda s: setattr(clock, 'now', clock.now + s)
        game, sent, shots, cpu = _jl('{"started":false,"console_open":false,"typed":[]}'), [], [], {'value': 0}

        class Sender:
            sent, _last_injected_tick = 0, None
            __init__ = guard = _no

            def key(self, name):
                self.sent += 1
                sent.append(name)
                if name == 'Grave':
                    game['console_open'] = not game['console_open']
                elif name == 'Enter':
                    if game['console_open'] and ''.join(game['typed']) == 'coc riverwood':
                        game['resend'], game['console_open'] = True, False
                elif game['console_open']:
                    game['typed'].append(' ' if name == 'Space' else name.lower())

        def screenshot(pid, path, **kw):
            if screen == 'slow_capture' and path.name.startswith('menu-resend-'):
                clock.sleep(1.5)
            put(path, b'offline-fake')
            shots.append(path)
            frame = loading_frame() if screen in ('command_loading', 'papyrus_loading') else live_menu_frame(
                'news' if screen in ('news', 'news_then_console') else 'plain')
            return {**(console_shaded(frame) if game['console_open'] else frame), 'path': str(path)}

        def activity(ctx, since, *, coc_at=None, include_coc_second=False):
            if native_arrival is not None and include_coc_second and clock.now >= 35:
                cmd = 1762000005.0
                return {'signal': 'papyrus_activity', 'verified': False, 'coc_at': cmd, 'burst_at': cmd, 'burst_lines': 568,
                        'followup_at': cmd + 30, 'followup_delay': 30}
            if signal and game.get('resend') and clock.now >= 150:
                return {'signal': 'papyrus_activity', 'verified': False, 'coc_at': coc_at, 'burst_at': coc_at + 3, 'burst_lines': 40,
                        'followup_at': coc_at + 25, 'followup_delay': 22}
            return None

        def coc_lines(*a):
            if screen == 'command_loading':
                return ['[2026-11-16 04:15:11] event=COC_SUBMITTED command[coc riverwood] execute[true]']
            ev = ['[2026-11-16 04:15:11] event=QA_DATA_LOADED_ARMED'] if screen == 'menu_coc_logged' else []
            if clock.now >= 180 and screen not in ('hung', 'papyrus_loading'):
                ev.append('[2026-11-16 04:18:11] event=QA_MENU_NOT_READY timeout_180s')
            if screen == 'late_command' and game.get('walked'):
                ev.append(f'[{dt.datetime.fromtimestamp(1762000000 + clock.now - 1):%Y-%m-%d %H:%M:%S}] event=COC_SUBMITTED command[coc riverwood] execute[true]')
            return ev
        st = M(latest_crash=M(return_value=None), skyrim_dll_dialog=M(return_value=None),
            _data_loaded=M(return_value=True), MENU_TIMEOUT=5, MENU_SETTLE=0)
        st.skyrim_pids.side_effect = lambda: {4242} if game['started'] else set()
        st._process_cpu_seconds.side_effect = lambda *a: cpu.update(value=cpu['value'] + 4) or float(cpu['value'])
        st.FocusRecovery.return_value = _NS(events=[], is_front=lambda: True)
        res = wq._base_result()
        walk = lambda *a, **kw: ((clock.sleep(8), game.__setitem__('walked', True)) if screen == 'late_command' else None, _jl(
            '{"seconds":8.0,"actions":10,"refused":false,"status":"DONE","log":[],"interruptions":[],"failure":false}'))[-1]
        native = M(cleanup=M(return_value=[]), restore=M(return_value={'status': 'VERIFIED'}))
        native.request.return_value = _jl((
            '{"pid":4242,"schema":"modops.qa-control.v1","command":"state","ok":true,"control_map_present":true,'
            '"movement_controls_enabled":true,"menu_blocked":false,"first_person":false,"third_person":true}'
        )) | {'request_id': 'a' * 32, 'ready': native_arrival is True}
        wq_vals = {
            'time': clock, 'SignalWatch': lambda *a: _NS(done=False, poll=lambda: False, evidence=lambda: _jl('{"done":false,"events":[]}')),
            'InputSender': Sender, 'NativeQAControl': M(return_value=native),
            'coc_command_failure': lambda *a: next((l for l in coc_lines() if 'event=QA_MENU_NOT_READY' in l), None),
            '_papyrus_marker': lambda *a: (100, 1) if screen == 'papyrus_loading' and clock.now >= 30 else None,
            '_coc_log_lines': coc_lines,
            'owned_skyrim_window_hung': lambda *a: {'source': 'IsHungAppWindow', 'window_found': True, 'hung': screen == 'hung'},
            'capture_window': screenshot, 'papyrus_activity_signal': activity, 'walk_phase': walk,
            'recover_after_walk_occlusion': lambda *a, **kw: ({'triggered': False}, False),
            **_jl('{"WORLD_TIMEOUT":240,"WORLD_SETTLE":0,"SAMPLE_EVERY":9999,"CHECK_EVERY":3}')}
        for k, v in _jl((
            '{"run_action_qa":{"status":"PASS"},"protect_qa_player":{"status":"SENT","command":"prepare"},"coc_plugin_evidence":{"loaded":true},'
            '"_foreground_pid":4242,"_foreground_hwnd":1234,"_skyrim_hwnd":1234,"evaluate_world_calibration":{"status":"PASS","reason":"WORLD_PASS","checks":{}}}'
        )).items():
            wq_vals[k] = _c(v)
        with contextlib.ExitStack() as stack:
            for k, v in wq_vals.items():
                stack.enter_context(pn(wq, k, v))
            stack.enter_context(pn(modops, 'skyrim_running', lambda: game['started']))
            stack.enter_context(pn(wq.subprocess, 'Popen', lambda *a, **kw: game.update(started=True) or M(poll=M(return_value=0))))
            stack.enter_context(mock.patch('modops_ime.GameImeGuard',
                lambda pid: _NS(last={'status': 'IME_CLOSED', 'pid': pid}, ensure=lambda **kw: {'status': 'IME_CLOSED', 'pid': pid})))
            stack.enter_context(mock.patch('modops_worldqa_startup.await_action_startup_quiet', _c({'status': 'PASS'})))
            wq._run(self.ctx, st, res, walk_seconds=8, idle_seconds=5, screenshots=True, run_dir=self.ctx.profile_dir)
        if native_arrival is not None:
            native.request.assert_any_call('state', timeout=1.0)
            native.cleanup.assert_called_once_with()
            if not native_arrival:
                native.restore.assert_not_called()
        return (res, sent, shots, clock)

    def staged_resend(self, *, news_stage=None):
        keys, captures = [], []
        sender = _NS(sent=0, guard=_no)
        sender.key = lambda name: (setattr(sender, 'sent', sender.sent + 1), keys.append(name))

        def capture(label):
            captures.append(label)
            st = label.removeprefix('menu-resend-')
            return live_menu_frame('plain') if st == 'before' else live_menu_frame('news') if st == news_stage else console_shaded(live_menu_frame('plain'))
        res = wq.resend_coc_from_menu(sender, menu_frame=live_menu_frame('plain'), capture=capture, sleep=_no)
        ae(sender.sent, len(keys))
        return (res, keys, captures)

    def manual_world_fixture(self):
        from test_smoke_worldqa import WorldCalibrationSmoke
        world = WorldCalibrationSmoke().world_fixture()
        launch = dt.datetime.fromisoformat(world['evidence']['launched_at']).timestamp()
        proof = world['evidence']
        proof['timeline'] = _jl((
            '[{"t":12,"event":"data_loaded"},{"t":13,"event":"menu_settled"},{"t":170,"event":"world_signal"},'
            '{"t":190,"event":"walk_start"},{"t":230,"event":"walk_end"},{"t":270,"event":"idle_end"}]'
        ))
        proof['coc_on_load'].update(command_at=None, log_tail=[])
        proof['papyrus_activity'].update(coc_at=launch + 133, burst_at=launch + 137, followup_at=launch + 159)
        for row, new_t in zip(proof['calibration']['samples'], (232, 250, 270)):
            row['t'] = new_t
        proof['menu_stall_samples'] = _jl((
            '[{"t":133,"since_menu_s":120,"screen_state":"MAIN_MENU","window":{"source":"IsHungAppWindow","window_found":true,"hung":false}}]'
        ))
        proof['coc_resend'] = {'t': 133, 'command_at': launch + 133, 'reason': 'STILL_AT_MENU after 120 s',
            'result': {'status': 'SENT', 'command': 'coc riverwood', 'keys': len('coc riverwood') + 2},
            'coc_log_at_idle_end': _jl('{"checked":true,"commands":[],"late_line":null}')}
        return world

    def test_resend_flows_and_non_resend_stalls(self):
        out, sent, shots, clock = self.simulate(signal=True)
        resend, rows = out['evidence']['coc_resend'], out['evidence']['menu_stall_samples']
        _ck(out, 'status reason evidence.coc_resend.result.status', '["PASS","WORLD_PASS","SENT"]')
        ae((_EXPECTED_KEYS, _jl('[30,60,90,120]')), (sent, [round(r['since_menu_s']) for r in rows[:4]]))
        at(resend['t'] - next(r['t'] for r in out['evidence']['timeline'] if r['event'] == 'menu_settled') >= 120
           and all(not r['window']['hung'] and r['cpu_delta_s'] is not None and r['coc_last_line'] is None
               and r['screen_state'] == 'MAIN_MENU' and r['menu_visual']['unobscured'] and Path(r['screenshot']['path']).is_file() for r in rows[:4])
           and all(r.get('resend_deferred') == 'QA_COC_STILL_ARMED' for r in rows[3:5])
           and 'QA_MENU_NOT_READY' in rows[-1]['coc_last_line'] and shots and clock.now >= 150)
        out, sent, shots, _ = self.simulate('menu_coc_logged', signal=True)
        rows = out['evidence']['menu_stall_samples']
        _ck(out, 'status reason evidence.coc_resend.result.status evidence.coc_resend.result.reason evidence.coc_resend.result.keys '
            'evidence.coc_resend.result.console_open_proof.reason evidence.coc_resend.result.typed_console_proof.open',
            ['PASS', 'WORLD_PASS', 'SENT', 'COC_SUBMITTED', len('coc riverwood') + 2, 'OPEN_PROOF', True])
        ae((1, 1), (sent.count('Grave'), sent.count('Enter')))
        at(all(r['screen_state'] == 'MAIN_MENU' and 'COC_SUBMITTED' not in (r['coc_last_line'] or '') for r in rows)
           and any('QA_MENU_NOT_READY' in (r['coc_last_line'] or '') for r in rows) and any(p.name == 'menu-resend-typed.png' for p in shots))
        out, sent, _, _ = self.simulate('slow_capture', signal=True)
        resend = out['evidence']['coc_resend']
        _ck(out, 'status reason evidence.coc_resend.result.status', '["PASS","WORLD_PASS","SENT"]')
        ae((out['evidence']['menu_stall_samples'][5]['t'], 1), (resend['t'], sent.count('Enter')))
        at(resend['finished_at'] - resend['t'] > 4)
        out, sent, _, _ = self.simulate('late_command', signal=True)
        resend = out['evidence']['coc_resend']
        at((log := resend['coc_log_at_idle_end'])['checked'] and len(log['commands']) == 1
           and 'command[coc riverwood]' in resend['late_command_line'] and log['commands'][0]['line'] == log['late_line']
           and log['commands'][0]['at'] > resend['command_at'] + 1.5 and 'Enter' in sent)
        out, sent, _, clock = self.simulate('news')
        rows = out['evidence']['menu_stall_samples']
        _ck(out, 'status reason evidence.coc_resend.result.status evidence.coc_resend.result.reason evidence.coc_resend.result.keys '
            'evidence.coc_resend.result.partial evidence.menu_stall_final.screen_state',
            '["UNVERIFIED","MAIN_MENU_NEWS_BLOCKING","REFUSED","MAIN_MENU_NEWS_BLOCKING",0,0,"MAIN_MENU"]')
        at(sent == [] and rows and all(r['screen_state'] == 'MAIN_MENU' and r['menu_visual']['overlay_blocking'] for r in rows) and clock.now < 200)
        for screen, exp_reason in _jl('[["hung","MENU_HUNG"],["command_loading","LOADING_STALL"],["papyrus_loading","LOADING_STALL"]]'):
            out, sent, _, _ = self.simulate(screen)
            _ck(out, 'status reason evidence.coc_resend!', ['UNVERIFIED', exp_reason, False])
            ae([], sent)
            if screen == 'command_loading':
                at(any(r['coc_last_line'] for r in out['evidence']['menu_stall_samples']))
        for ready in (False, True):
            out, sent, _, _ = self.simulate('command_loading', native_arrival=ready)
            ae(([], False), (sent, 'coc_resend' in out['evidence']))
            if ready:
                _ck(out, 'status reason evidence.papyrus_activity.native_state.pid walk.status', '["PASS","WORLD_PASS",4242,"DONE"]')
            else:
                _ck(out, 'status reason evidence.papyrus_activity!', '["UNVERIFIED","LOADING_STALL",false]')

    def test_visual_classification_and_staged_resend_guards(self):
        plain, news, shaded, load = live_menu_frame('plain'), live_menu_frame('news'), console_shaded(live_menu_frame('plain')), loading_frame()
        normal, blocked, proof = wq.menu_stall_visual_proof(plain), wq.menu_stall_visual_proof(news), wq.menu_stall_visual_proof(shaded)
        _ck(normal, 'state unobscured', '["MAIN_MENU",true]')
        _ck(blocked, 'state unobscured overlay_blocking', '["MAIN_MENU",false,true]')
        _ck(proof, 'state overlay_blocking unobscured', '["MAIN_MENU",true,false]')
        at(blocked['grid_delta'] > 16 and 0.96 < blocked['correlation'] < 0.97 and proof['correlation'] > 0.94 and proof['grid_delta'] > 1.0)
        self.assertAlmostEqual(0, normal['grid_delta'], delta=0.5)
        win = {'window_found': True, 'hung': False}
        with po(wq, '_coc_log_lines', ['command[coc riverwood] execute[true]']), po(wq, '_papyrus_marker', (100, 100)):
            for f in (plain, news, shaded):
                ae('MAIN_MENU', wq.classify_menu_stall(self.ctx, 1, None, win, frame=f))
        at('MAIN_MENU' != wq.menu_stall_visual_proof(load)['state'])
        with po(wq, '_coc_log_lines', ['event=COC_SUBMITTED command[coc riverwood] execute[true]']), po(wq, '_papyrus_marker', None):
            ae('LOADING_SCREEN', wq.classify_menu_stall(self.ctx, 1, None, win, frame=load))
        ae('UNKNOWN', wq.classify_menu_stall(self.ctx, 1, None, {'window_found': False, 'hung': None}, frame=plain))
        for kind in ('news151', 'news'):
            p = wq.menu_stall_news_overlay_proof(live_menu_frame(kind))
            at(p['matched'] and p['correlation'] >= 0.98 and p['grid_delta'] <= 3.0 and p['source'] == 'pinned_20261116_menu_news_300')
        res, keys, _ = self.staged_resend(news_stage=None)
        _ck(res, 'status reason console_open_proof.reason typed_console_proof.open', '["SENT","COC_SUBMITTED","OPEN_PROOF",true]')
        ae((_EXPECTED_KEYS, {'open', 'open-paused', 'typed'}), (keys, set(res['news_overlay_checks'])))
        at(all(not r['matched'] and r['correlation'] is not None and r['grid_delta'] is not None for r in res['news_overlay_checks'].values()))
        for stage, exp_caps in _jl((
            '[["open",["menu-resend-before","menu-resend-open"]],["open-paused",["menu-resend-before","menu-resend-open","menu-resend-open-paused"]]]'
        )):
            res, keys, caps = self.staged_resend(news_stage=stage)
            p = res['news_overlay_checks'][stage]
            _ck(res, 'status reason keys command_at', '["REFUSED","MAIN_MENU_NEWS_BLOCKING",1,null]')
            ae((['Grave'], exp_caps), (keys, caps))
            at(p['matched'] and p['correlation'] >= 0.98 and p['grid_delta'] <= 3.0)
        res, keys, caps = self.staged_resend(news_stage='typed')
        _ck(res, 'status reason command_at keys', ['REFUSED', 'MAIN_MENU_NEWS_BLOCKING', None, len('coc riverwood') + 1])
        ae((_EXPECTED_KEYS[:-1], _jl('["menu-resend-before","menu-resend-open","menu-resend-open-paused","menu-resend-typed"]')), (keys, caps))
        _ck(res['news_overlay_checks'], 'typed.matched open.matched open-paused.matched', '[true,false,false]')
        seen, sender = [], _NS(sent=0, guard=_no, key=_no)
        _ck(wq.resend_coc_from_menu(sender, menu_frame=plain, capture=lambda l: seen.append(l) or news),
            'status reason', '["REFUSED","MAIN_MENU_NEWS_BLOCKING"]')
        ae((['menu-resend-before'], 0), (seen, sender.sent))
        for frame in (None, load, {'error': 'SCREENSHOT_BLANK'}):
            _ck(wq.resend_coc_from_menu(sender, menu_frame=frame, capture=lambda _: plain), 'status reason', '["REFUSED","MAIN_MENU_NOT_PROVEN"]')
            ae(0, sender.sent)

    def test_manual_coc_provenance_and_delayed_reload(self):
        world = self.manual_world_fixture()
        dec = wq.evaluate_world_calibration(world)
        _ck(dec, 'status reason checks.coc_current_launch.actual.command_source', '["PASS","WORLD_PASS","foreground_guarded_console"]')
        at(all(r['passed'] for r in dec['checks'].values()))
        world['walk']['actions'] = 0
        at((w0 := wq.evaluate_world_calibration(world))['status'] != 'PASS' and not w0['checks']['walk_completed']['passed'])
        world['walk']['actions'] = 32
        world['evidence']['menu_stall_samples'][0]['window']['hung'] = True
        af(wq.evaluate_world_calibration(world)['checks']['coc_current_launch']['passed'])
        world = self.manual_world_fixture()
        delayed = dt.datetime.fromisoformat(world['evidence']['launched_at']).timestamp() + 210
        line = f'[{dt.datetime.fromtimestamp(delayed):%Y-%m-%d %H:%M:%S}] command[coc riverwood] execute[true]'
        (resend := world['evidence']['coc_resend'])['coc_log_at_idle_end'].update(commands=[{'at': delayed, 'line': line}], late_line=line)
        resend['late_command_line'] = line
        _ck(wq.evaluate_world_calibration(world), 'status reason checks.no_second_coc.passed checks.no_second_coc.actual.late_command_line',
            ['UNVERIFIED', 'WORLD_CHECK_NO_SECOND_COC', False, line])
        resend.pop('coc_log_at_idle_end')
        af(wq.evaluate_world_calibration(world)['checks']['no_second_coc']['passed'])
        stamp_line = f'[{dt.datetime.fromtimestamp(1700000210):%Y-%m-%d %H:%M:%S}] event=COC_SUBMITTED command[coc riverwood] execute[true]'
        with po(wq, '_coc_log_lines', ['plugin initialized', stamp_line]):
            ae([{'line': stamp_line, 'at': 1700000210.0}], wq.coc_command_rows(self.ctx, 1700000000))

class PlayCrashSafety(TC):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = _mk_ctx(self.tmp.name, catalogue=Path(self.tmp.name) / 'catalog.json', _go_report={'mode': 'VERIFY'})

    def test_verify_quarantine_vs_system_faults_and_play_report_only(self):
        triage = _jl('{"faulting_module":"Bad.dll+0x15","stack_hits":[]}')
        with po(ad, '_providers', {'bad.dll': 'BadMod'}), po(ad, '_active_plugin_names', []):
            ae('BadMod', ad.select_evidence_culprit(self.ctx, triage))
            for fault in ('ntdll.dll+0x42', 'ucrtbase.dll+0x42'):
                t_sys = {'faulting_module': fault, 'stack_hits': ['Bad.dll+0x15']}
                ae(('unknown', (False, 'NO_EVIDENCE')),
                   (ad.select_evidence_culprit(self.ctx, t_sys), ad.can_quarantine(self.ctx, t_sys['probable_mod'], [])))
            ae('unknown', ad.select_evidence_culprit(self.ctx, _jl('{"faulting_module":"ucrtbase.dll+0x42","stack_hits":[]}'),
                crash_mapping=_jl('{"mapping":{"probable_mod":"BadMod","stack_source":null,"via":"plugin:Bad.esp"}}')))
        output, snap = io.StringIO(), self.ctx.backup / 'snapshot-before-quarantine'
        with po(ad, '_active_plugin_masters', (False, 'NO_ACTIVE_PLUGIN_DEPENDENT')), po(stability, '_enabled_mod_names', ['BadMod', 'Other']), \
             po(stability, '_quarantine') as mark_dis, po(stability, '_set_mods') as set_mods, po(stability, '_sync_active_plugins_after_isolation'), \
             po(modops, 'repair_active_masters'), po(modops, 'snapshot', snap), po(ad, '_active_plugin_names', []), contextlib.redirect_stdout(output):
            res = ad.quarantine(self.ctx, triage['probable_mod'], _jl('[{"name":"BadMod","plugins":["Bad.esp"]}]'))
        ae('QUARANTINED', res['status'])
        mark_dis.assert_called_once_with(self.ctx, ['BadMod'])
        set_mods.assert_called_once_with(self.ctx, ['Other'])
        at(all(s in output.getvalue() for s in (str(snap), 'restore --snapshot', 'BadMod')))

    def test_plain_launch_qa_guards_and_go_pass_log(self):
        modlist = put(self.ctx.profile_dir / 'modlist.txt', f'\ufeff+{wq.COC_MOD}\n+NormalMod\n+{wq.LEGACY_COC_MOD}\n-Other\n'.encode('utf-8'))
        put(self.ctx.mo2 / 'mods' / wq.COC_MOD / wq.COC_DLL, b'fixture only')
        snapshot = self.ctx.backup / 'qa-before-play'
        with po(modops, 'snapshot', snapshot) as snap, po(wq, 'ensure_qa_mod', se=AssertionError('forbidden')):
            res = wq.prepare_plain_launch_qa(self.ctx)
        snap.assert_called_once_with(self.ctx)
        text = modlist.read_text('utf-8-sig')
        at(rbytes(modlist).startswith(b'\xef\xbb\xbf') and str(snapshot) in res['restore_command']
           and all(s in text for s in ('+NormalMod', '-' + wq.COC_MOD, '-' + wq.LEGACY_COC_MOD)))
        self.assertCountEqual([wq.COC_MOD, wq.LEGACY_COC_MOD], res['disabled'])
        put(modlist, '+NormalMod\n+' + wq.COC_MOD + '\n')
        put(self.ctx.mo2 / 'overwrite' / wq.COC_DLL, b'not a real dll')
        before = rbytes(modlist)
        with po(modops, 'snapshot', se=AssertionError('no snapshot')), self.assertRaisesRegex(modops.ModopsError, 'outside owned QA mods'):
            wq.prepare_plain_launch_qa(self.ctx)
        ae(before, rbytes(modlist))
        with po(wq, 'restore_stale_overrides'), po(wq, 'prepare_plain_launch_qa', se=modops.ModopsError('QA file found')) as gate, \
             po(modops, 'game_save_backup', se=AssertionError('no backup')), po(modops.subprocess, 'Popen', se=AssertionError('no launch')), \
             self.assertRaisesRegex(modops.ModopsError, 'QA file found'):
            modops.launch(self.ctx, keep_open=True)
        gate.assert_called_once_with(self.ctx)
        self.ctx._go_report = _jl('{"mode":"VERIFY","result":"PRELAUNCH","prune":{"ran":false}}')
        self.ctx._go_launch_budget = _NS(launch_attempts=1, game_pids={4242}, wer_clones=[])
        output = io.StringIO()
        with po(wq, 'advisor_wanted', False), po(wq, 'world_qa', _jl((
            '{"status":"PASS","reason":"WORLD_PASS","startup":{"status":"PASS"},"profile_restored":true,"game_closed":true,'
            '"ime":{"status":"IME_CLOSED"},"evidence":{"coc_resend":{"result":{"status":"SENT"},"t":133}},"attempts":[]}'
        ))), po(modops, 'prune'), contextlib.redirect_stdout(output):
            code = modops.run_one_game_stage(self.ctx, _NS(), [])
        ae((0, 'VERIFY_PASS', 133), (code, self.ctx._go_report['result'], self.ctx._go_report['coc_resend']['t']))
        at('[world] PASS WORLD_PASS (coc resend: menu stall classified as QA trigger artifact)' in output.getvalue())
