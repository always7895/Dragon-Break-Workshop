import json
from fixture import pn, put, md, ae, at, ain
import concurrent.futures, os, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture
import modops_loggates as gates, modops_uiqa as uiqa, modops_worldqa as wq
import test_t20_qa as _flow
from modops_shared import gv, sub2
_f0 = wq.NATIVE_TAIL_S
_f1 = uiqa.run_ui_checks
_f2 = wq.native_session_end
_f3 = wq.console_cost_s
_f4 = wq.native_session_expiry_restore

def _jt(s):
    return tuple(_jl(s))
_jl = json.loads
QA_LOG = '[2026-11-27 03:38:05.162] [tid=50916] [info] event=QA_PREPARE_VERIFIED tid=50916\n[2026-11-27 03:42:57.266] [tid=38424] [info] event=QA_CONTROL_REQUEST_SEEN request=c1b8a611c3934359a21537fa97a2f949 command=state tid=38424\n[2026-11-27 03:42:57.266] [tid=38424] [info] event=QA_CONTROL_TASK_QUEUED request=c1b8a611c3934359a21537fa97a2f949 seen_to_queue_ms=0 tid=38424\n[2026-11-27 03:42:57.268] [tid=15532] [info] event=QA_CONTROL_TASK_RUN request=c1b8a611c3934359a21537fa97a2f949 queue_to_run_ms=2 tid=15532\n[2026-11-27 03:42:57.369] [tid=38424] [info] event=QA_CONTROL_REPLY request=c1b8a611c3934359a21537fa97a2f949 command=state ok=true tid=38424 run_to_publish_ms=100\n[2026-11-27 03:52:00.264] [tid=10464] [info] event=QA_COMBAT_ACTORS_REMOVED tid=10464\n[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_EQUIPMENT_RESTORED_VERIFIED tid=10464\n[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_NATIVE_STATE_RESTORED_VERIFIED tid=10464\n[2026-11-27 03:52:00.266] [tid=10464] [info] event=QA_NATIVE_SESSION_EXPIRED tid=10464\n'
TDM_LOG = '[03:33:15.118] [58916] [W] Failed to obtain Dodge Framework API\n[03:33:15.118] [58916] [E] Failed to register messaging listener for SmoothCam\n[03:33:15.118] [58916] [W] SmoothCamAPI::RegisterInterfaceLoaderCallback reported an error\n[03:33:15.118] [58916] [W] Failed to dispatch message to SmoothCam\n[03:33:15.118] [58916] [W] SmoothCamAPI::RequestInterface reported an error\n[03:33:15.118] [58916] [I] Obtained TrueHUD API - 7ffc879a0d88\n[03:33:15.118] [58916] [W] Failed to obtain IDRC API\n[03:33:15.118] [58916] [I] Obtained OAR Functions API - 7ffdaa08e290\n'
SKSE_AUTOSAVE = 'save name is Autosave2_00000000_0_E59B9AE78AAF_Tamriel_000016_20261126194955_1_1\ncreating co-save\nSaving plugin list:\n\t[00]\tSkyrim.esm\n\t[FE:919]\tModOps - Face Forward.esp\nSaving SKSEDelayFunctorManager data...\ncleared save path\n'
ARMED = '[2026-11-27 03:37:00.227] [tid=73228] [info] event=QA_DATA_LOADED_ARMED tid=73228'
MENU_KEYS = _jl('{"I":"inventory_menu_open","P":"magic_menu_open","M":"map_menu_open","J":"journal_menu_open"}')
capture_stub = lambda label: {'path': f'fake/{label}.png'}
passing = lambda expected: {'status': 'PASS', 'backend': 'fake', 'answer': {'choice': expected, 'confidence': 0.97}}

class PausingNative(_flow.FakeNative):

    def __init__(self, stuck=False, escape_opens_pause=False):
        super().__init__()
        self.open_flag, self.stuck, self.escape_opens_pause = (None, stuck, escape_opens_pause)

    def request(self, command, **kw):
        reply = super().request(command, **kw)
        if 'menu_blocked' in reply:
            reply = {**reply, **{n: reply.get(n) or self.open_flag == n for n in MENU_KEYS.values()},
                'menu_blocked': bool(reply.get('menu_blocked') or self.open_flag)}
        return reply

    @property
    def blocked(self):
        return self.request('state')['menu_blocked']

class PausingSender(_flow.FakeSender):

    def key(self, name, hold_ms=80):
        super().key(name, hold_ms)
        _v0 = self.native
        if name in MENU_KEYS:
            _v0.open_flag = MENU_KEYS[name]
        elif name == 'Escape':
            if _v0.open_flag is None and _v0.escape_opens_pause:
                _v0.open_flag = 'journal_menu_open'
            elif not (_v0.stuck and _v0.open_flag == 'journal_menu_open'):
                _v0.open_flag = None

def fixture(stuck=False, escape_opens_pause=False):
    native = PausingNative(stuck=stuck, escape_opens_pause=escape_opens_pause)
    sender = PausingSender()
    sender.native = native
    return (sender, native)

class ExpiryAndRestoreTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ini = Path(self.tmp.name)
        (self.ini / 'SKSE').mkdir()
        self.log, self.launched = (self.ini / 'SKSE' / wq.COC_LOG, time.time() - 100)

    def control(self):
        native = wq.NativeQAControl(SimpleNamespace(ini=str(self.ini)), 19904, launched_at=self.launched)
        native.started, native.request = (True, mock.Mock(side_effect=wq.NativeQAError('NATIVE_REPLY_TIMEOUT')))
        return native

    def test_expiry_proof_and_restore_from_log(self):
        lines = QA_LOG.splitlines()
        older = [l.replace('03:52:00.266', '03:45:00.000') for l in lines[6:8]]
        ae((lines[-3:], None, None, lines[-3:], None), (_f4(lines), _f4(QA_LOG.replace('QA_NATIVE_STATE_RESTORED_VERIFIED',
            'QA_NATIVE_STATE_RESTORE_UNVERIFIED').splitlines()), _f4(lines[:5] + older + [lines[5], lines[8]]),
            _f4(lines[:7] + ['[2026-11-27 03:52:00.266] [tid=38424] [info] event=QA_CONTROL_REQUEST_SEEN request=x command=state tid=38424'] + lines[7:]),
            _f4(lines[:-1])))
        put(self.log, QA_LOG)
        at(((out := self.control().restore(alive=lambda: True))['status'], out['source']) == ('VERIFIED', 'NATIVE_SESSION_EXPIRY_RESTORE')
            and 'QA_NATIVE_SESSION_EXPIRED' in sub2(out, 'evidence', -1))
        put(self.log, '\n'.join(lines[:-1]))
        ae(_jl('{"status":"UNVERIFIED","error":"NATIVE_REPLY_TIMEOUT"}'), self.control().restore(alive=lambda: True))
        put(self.log, QA_LOG)
        os.utime(self.log, (self.launched - 1000, self.launched - 1000))
        ae('UNVERIFIED', self.control().restore(alive=lambda: True)['status'])

class UiBudgetAndMenuCloseTests(unittest.TestCase):

    def run_blocked(self, phase, blocked_label, deadline_s=1.5):
        release = threading.Event()
        reached = threading.Event()
        self.addCleanup(release.set)
        sender, native = fixture(escape_opens_pause=phase == 'mcm')

        def judge(path, prompt, choices, expected, **kw):
            if blocked_label in path:
                reached.set()
                release.wait(30)
            return passing(expected)
        begin = time.monotonic()
        res = _f1(sender, native, capture_stub, judge=judge, health_check=lambda: False, sleep=lambda _: None, phase=phase, deadline_s=deadline_s)
        return (res, sender, native, reached, time.monotonic() - begin)

    def test_slow_judge_and_session_deadline_cap_ui_budget(self):
        release = threading.Event()
        started = threading.Event()
        seen = []
        self.addCleanup(release.set)
        sender = _flow.FakeSender()
        sender.native = (native := _flow.FakeNative())
        capture = lambda lbl: (seen.append(lbl) if lbl.startswith('ui-inventory') else started.wait(5) if seen else None) or capture_stub(lbl)
        judge = lambda path, prompt, choices, exp, **kw: (started.set(), release.wait(30)) and passing(exp) if 'inventory' in path else passing(exp)
        begin = time.monotonic()
        res = _f1(sender, native, capture, judge=judge, health_check=lambda: False, clock=lambda: 1000.0 if started.is_set() else 0.0, sleep=lambda _: None,
            phase='menus')
        at(time.monotonic() - begin < 10 and res['status'] == 'UNVERIFIED' and (sub2(next((r for r in res['checks'] if r['name'] == 'inventory')),
            'verdict', 'reason') == 'JUDGE_UI_BUDGET_EXCEEDED'))
        s2 = _flow.FakeSender()
        n2 = _flow.FakeNative()
        ticks = iter(range(0, 10000))
        s2.native = n2
        at((r2 := _f1(s2, n2, capture_stub, judge=lambda *a, **k: {'status': 'PASS'}, health_check=lambda: False, clock=lambda: float(next(ticks)),
            sleep=lambda _: None, phase='mcm', deadline_s=2.5))['budget_s'] == 1.5 and r2['status'] == 'UNVERIFIED' and ('UI_TIME_BUDGET' in r2['reason']))

    def test_navigation_judges_and_rechecks_are_bounded(self):
        res, sender, native, reached, took = self.run_blocked('menus', 'skills-nav')
        tween = next((c for c in res['checks'] if c['name'] == 'tween'))
        at(reached.is_set() and took < 8 and (res['status'] == 'UNVERIFIED') and (not native.blocked)
            and (sub2(tween, 'verdict', 'reason') == 'JUDGE_UI_BUDGET_EXCEEDED'))
        rm, sm, nm, r_m, t_m = self.run_blocked('mcm', 'mcm-nav-0')
        at(r_m.is_set() and t_m < 8 and (rm['status'] == 'UNVERIFIED') and (not nm.blocked) and ('CLOSE_UNVERIFIED' not in rm['reason']))
        ae(('JUDGE_UI_BUDGET_EXCEEDED', _jl('["Escape","Down","Down","Down","Down","Down","Escape"]'), {'MCM_NAVIGATION_UNVERIFIED'}),
            (sub2(sub2(rm, 'navigation', 0), 'verdict', 'reason'), sm.keys, {c.get('reason') for c in rm['checks'] if c['name'].startswith('mcm_')
            and (not c['name'].endswith('_closed'))}))
        calls = []
        now = [0.0]
        s_sf, n_sf = fixture()
        r_sf = _f1(s_sf, n_sf, capture_stub, judge=lambda p, q, c, exp, **k: (calls.append(p),
            (now.__setitem__(0, 1000.0),
            _jl('{"status":"UNVERIFIED","reason":"VISION_LOW_CONFIDENCE","answer":{"choice":"other","confidence":0.4}}'))[1] if 'inventory-recheck' not in p else passing(exp))[1],
            health_check=lambda: False, clock=lambda: now[0], sleep=lambda _: None, phase='menus')
        time.sleep(0.5)
        at(calls and (not [c for c in calls if 'recheck' in c]) and (next((r for r in r_sf['checks'] if r['name'] == 'inventory'))['status'] != 'PASS')
            and (r_sf['status'] == 'UNVERIFIED'))
        c_cam = []
        left = [100.0]
        c_rc = []
        c_late = []
        ae((_jt('["UNVERIFIED","JUDGE_NATIVE_SESSION_DEADLINE",[]]'), ('UNVERIFIED', 'JUDGE_NATIVE_SESSION_DEADLINE'),
            _jt('["UNVERIFIED","JUDGE_NATIVE_SESSION_DEADLINE",[]]'), {'status': 'PASS'}),
            (((o_cam := uiqa.camera_group_verdict((grp := _jl('{"screenshot":{"path":"a.png"},"camera_extra_screenshot":{"path":"b.png"}}')),
            judge=lambda *a, **k: c_cam.append(a) or passing('present'), time_left=lambda: 0.0))['status'], o_cam['reason'], c_cam),
            ((o_rc := uiqa.camera_group_verdict(grp, judge=lambda p, *a, **k: (c_rc.append(p), left.__setitem__(0, 0.0),
            _jl('{"status":"UNVERIFIED","reason":"VISION_LOW_CONFIDENCE","answer":{"choice":"other","confidence":0.4}}'))[2],
            time_left=lambda: left[0]))['status'], o_rc['recheck_skipped']), ((o_late := wq.before_native_deadline(100.0, lambda: c_late.append(1),
            clock=lambda: 100.0))['status'], o_late['reason'], c_late), wq.before_native_deadline(100.0, lambda: {'status': 'PASS'}, clock=lambda: 99.0)))
        at(c_rc and all((p == 'a.png' for p in c_rc)))

    def test_menu_closed_on_budget_expiry(self):
        for stuck in (False, True):
            s, n = fixture(stuck=stuck)
            r = _f1(s, n, capture_stub, judge=lambda p, q, c, e, **k: passing(e), health_check=lambda: False, sleep=lambda _: None, phase='menus',
                clock=lambda s=s: 1000.0 if 'J' in s.keys else 0.0)
            if not stuck:
                at((r['reason'], s.keys[-1], n.blocked) == ('TimeoutError:UI_TIME_BUDGET', 'Escape', False)
                    and ('cleanup_closed', 'PASS') in [gv(c, 'name status') for c in r['checks']])
            else:
                at('CLOSE_UNVERIFIED' in r['reason'] and r['status'] == 'UNVERIFIED')
        now, (s3, n3), (s4, n4), ticks = ([0.0], fixture(), fixture(), iter(range(0, 10000)))
        r3 = _f1(s3, n3, lambda lbl: (now.__setitem__(0, 1000.0) if lbl == 'ui-journal' else None) or capture_stub(lbl), judge=lambda p, q, c, e,
            **k: passing(e), health_check=lambda: False, sleep=lambda _: None, phase='menus', clock=lambda: now[0])
        r4 = _f1(s4, n4, capture_stub, judge=lambda *a, **k: {'status': 'PASS'}, health_check=lambda: False, clock=lambda: float(next(ticks)),
            sleep=lambda _: None, phase='mcm', deadline_s=2.5)
        at(('journal_closed', 'PASS') in [gv(c, 'name status') for c in r3['checks']] and (not n3.blocked) and ('CLOSE_UNVERIFIED' not in r3['reason'])
            and (s4.keys[:1] == ['Escape']) and (r4['budget_s'] == 1.5) and ('UI_TIME_BUDGET' in r4['reason']))

class NativeStepCostAndSessionBudgetTests(unittest.TestCase):

    def test_step_cost_table_and_formulas(self):
        _0 = wq.native_step_cost_s
        import modops_visits as visits
        wp = (req := wq.NATIVE_REQUEST_TIMEOUT_S) + wq.NATIVE_OCCLUSION_RECOVERY_S + 5 * (cap := wq.CAPTURE_TIMEOUT_S)
        ae((req + 12, wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S, wp,
            wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * req + wq.PERF_EXTENSION_MAX_S + wp,
            wq.IDLE_SECONDS + wq.WALK_FOREGROUND_RETURN_S + cap, req + 2.0,
            (v_cost := (_f3('coc bleakfallsbarrow01') + wq.FOCUS_RETURN_S + visits.ARRIVAL_TIMEOUT_S + visits.STABLE_S + visits.POLL_S + 1.0)),
            len(visits.VISITS) * v_cost), (wq.NATIVE_RESTORE_S, _f0, _0('walk_perf') * 0 + _0('walk_post'), _0('walk_perf'), _0('idle'), _0('perf_yaw'),
            _0('visit'), _0('visits')))
        at(wq.NATIVE_RESERVE_S >= 20.0 and _0('save_check') >= wq.SAVE_CHECK_GATE_SAVE_S + wq.SAVE_CHECK_GATE_LOAD_S + wq.SAVE_CHECK_POST_SECONDS
            and (wq.SAVE_CHECK_GATE_SAVE_S <= wq.SAVE_CHECK_SAVE_TIMEOUT) and (wq.SAVE_CHECK_GATE_LOAD_S <= wq.SAVE_CHECK_LOAD_TIMEOUT))
        with pn(wq, 'PERF_EXTENSION_MAX_S', 0):
            ae(wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * req + wp, _0('walk_perf'))
        with pn(wq, 'WALK_MAX_INTERRUPTIONS', 0), pn(wq, 'WALK_FOREGROUND_RETURN_S', 0.0):
            ae(wq.WALK_SECONDS + 2 * req + wq.PERF_EXTENSION_MAX_S + wp, _0('walk_perf'))
        cmd = 'coc whiterunorigin'
        base = _f3(cmd)
        _v0 = self.assertAlmostEqual
        _v0(0.6 + 1.5 + 1.0 + 0.04 * (len(cmd) - 1) + 5 * cap, base)
        _v0(0.6 + cap, _f3('save x', save=True) - _f3('load x'))
        at(_f3('coc bleakfallsbarrow01') > 4.0)
        with pn(wq, 'CAPTURE_TIMEOUT_S', 10.0):
            _v0(base + 5 * (10.0 - cap), _f3(cmd))
        ae(4 * (0.2 + uiqa.CLOSE_POLLS * 0.25 + (1 + uiqa.CLOSE_POLLS) * (read := uiqa.CLOSE_READ_TIMEOUT_S)) + read, _0('menu_close'))
        with pn(uiqa, 'CLOSE_READ_TIMEOUT_S', 6.0):
            _v0(105.8, _0('menu_close'))
        end = 10000.0
        chain = sum((_0(s) for s in ('walk_perf', 'idle', 'save_check'))) + _f0
        _v0(end - sum((_0(s) for s in wq.MENUS_LATER_STEPS)) - _f0, wq.NativeSessionBudget(end).deadline_before(*wq.MENUS_LATER_STEPS))
        at('menu_close' in wq.MENUS_LATER_STEPS and _0('save_check') + wq.SAVE_CHECK_SAVE_TIMEOUT < 10000 and (chain < wq.NATIVE_SESSION_S)
            and (chain + _0('equipment_restore') + _0('menu_close') < wq.NATIVE_SESSION_S))

    def test_session_budget_gates_and_replays(self):
        now = [1000.0]
        b = (mk := (lambda: wq.NativeSessionBudget(1900.0, clock=lambda: now[0])))()
        ae((900.0, 650.0), (b.session_left(), b.session_left(1250.0)))
        now[0] += 400
        ae(500.0, b.session_left())
        b, now[0] = (mk(), 1900.0 - (_0 := wq.native_step_cost_s)('save_check') - _f0)
        at(b.fits('save_check'))
        now[0] += 0.5
        at(not b.fits('save_check') and sub2(b.skipped, -1, 'step') == 'save_check')
        b, now[0] = (mk(), 1900.0 - 410.7)
        at(b.fits('save_check') and b.skipped == [] and (_0('save_check') + _f0 < 310.7))
        b, now[0] = (mk(), 1243.0)
        now[0] += min(420.0, min(1900.0, b.deadline_before(*wq.MENUS_LATER_STEPS)) - now[0]) + _0('equipment_restore') + _0('menu_close')
        at(b.fits('walk_perf', extra=_0('idle')))
        now[0] += _0('walk_perf') + _0('idle')
        at(not b.fits('save_check') and now[0] + wq.NATIVE_RESTORE_S <= 1900.0 - wq.NATIVE_RESERVE_S + 1e-09)
        b = mk()
        now[0] = 1900.0 - (_0('walk_perf') + _0('idle')) - _f0
        at(b.fits('walk_perf', extra=_0('idle')))
        now[0] += wq.WALK_SECONDS + wq.WALK_MAX_INTERRUPTIONS * wq.WALK_FOREGROUND_RETURN_S + 2 * wq.NATIVE_REQUEST_TIMEOUT_S + wq.PERF_EXTENSION_MAX_S + wq.NATIVE_REQUEST_TIMEOUT_S + wq.NATIVE_OCCLUSION_RECOVERY_S + 5 * wq.CAPTURE_TIMEOUT_S + wq.IDLE_SECONDS + wq.WALK_FOREGROUND_RETURN_S + wq.CAPTURE_TIMEOUT_S
        at(not b.fits('save_check') and now[0] + wq.NATIVE_RESTORE_S + wq.NATIVE_RESERVE_S <= 1900.0 + 1e-09)
        b = mk()
        extra = _0('walk_post') + _0('idle')
        now[0] = 1900.0 - (_0('perf_yaw') + extra + _f0)
        at(b.fits('perf_yaw', extra=extra))
        now[0] += 0.5
        at(not b.fits('perf_yaw', extra=extra) and sub2(b.skipped, -1, 'step') == 'perf_yaw')
        b, now[0] = (mk(), 1349.0)
        at(b.fits('walk_perf', extra=_0('idle')))
        now[0] += 66
        at(b.fits('save_check'))
        now[0] += 45
        at(b.fits('mcm_min', extra=_0('visits') + _0('menu_close')))
        for _ in range(2):
            now[0] += 40
            at(b.fits('visit'))
        ae([], b.skipped)

    def test_session_deadlines_vision_jobs_tdm_and_skse_cosave(self):
        (_1 := self.assertAlmostEqual)((armed := wq.dt.datetime(2026, 11, 27, 3, 37, 0, 227000).timestamp()) + (_0 := wq.NATIVE_SESSION_S),
            _f2([ARMED], armed - 70))
        _1(armed + _0 - _f0, wq.native_session_deadline([ARMED], armed - 70))
        stamp = wq.dt.datetime.fromtimestamp((poster := (armed + 531.0))).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
        _1(poster + _0, _f2([ARMED, (started := f'[{stamp}] [tid=73228] [info] event=QA_CLOCK_POSTER_STARTED tid=73228')], armed - 70))
        _1(poster + _0, _f2([started, ARMED], armed - 70))
        _1(poster + _0, _f2([started], armed + 5))
        _1(armed + _0,
            _f2([(stale := f"[{wq.dt.datetime.fromtimestamp(armed - 100).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}] [tid=1] [info] event=QA_CLOCK_POSTER_STARTED tid=1"),
            ARMED], armed - 70))
        _1(poster + _0, _f2([stale, ARMED, started], armed - 70))
        for lines, launched in (([], armed - 70), ([ARMED], armed + 5), ([started], poster + 5)):
            _1(launched + _0, _f2(lines, launched))
            _1(launched + _0 - _f0, wq.native_session_deadline(lines, launched))
        done = concurrent.futures.Future()
        pending = concurrent.futures.Future()
        failed = concurrent.futures.Future()
        done.set_result({'status': 'PASS'})
        failed.set_exception(RuntimeError('backend'))
        b0 = time.monotonic()
        out = wq.settle_vision_jobs({'third_person': pending, 'first_person': done, 'skip': {'status': 'X'}}, deadline=100.0, clock=lambda: 101.0)
        at(time.monotonic() - b0 < 5 and pending.cancelled())
        ae(_jt('[{"status":"UNVERIFIED","reason":"JUDGE_NATIVE_SESSION_DEADLINE:third_person"},{"status":"PASS"},{"status":"X"},"JUDGE_RuntimeError:x"]'),
            (*gv(out, 'third_person first_person skip'), sub2(wq.settle_vision_jobs({'x': failed}, deadline=1000000000000.0), 'x', 'reason')))
        r_tdm = gates.gate_tdm(TDM_LOG, (al := gates.load_allowlists()), {'truedirectionalmovement.dll', 'tk_dodge_re.dll', 'truehud.dll'})
        r_unk = gates.gate_tdm(TDM_LOG, al, None)
        ae(_jt('["PASS","TDM_API_CLEAN",["[W] Failed to obtain Dodge Framework API"]]'),
            (*gv(r_tdm, 'status reason'), gates.gate_tdm(TDM_LOG, al, {'dodgeframework.dll'})['api_errors']))
        at(r_unk['status'] == 'REPORTED' and '[W] Failed to obtain IDRC API' in r_unk['api_errors'])
        with tempfile.TemporaryDirectory() as tmp:
            md((prof := Path(tmp, 'profiles/P')))
            put(prof / 'modlist.txt', '')
            md((root := Path(tmp)) / 'overwrite/SKSE/Plugins')
            put(root / 'overwrite/SKSE/Plugins/DodgeFramework.dll', b'')
            ain('dodgeframework.dll', gates.enabled_plugin_dlls(SimpleNamespace(profile_dir=prof, mo2=root, game=root / 'game')))
        ae(('UNVERIFIED', 'SKSE_PLUGIN_LIST_NOT_FOUND', 'no co-save was loaded in this run (1 co-save(s) written)'),
            ((cs := gates.gate_skse_cosave(SKSE_AUTOSAVE))['status'], *gv(cs, 'reason detail')))
