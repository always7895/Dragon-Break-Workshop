from modops_shared import use_shared
use_shared(globals())
from modops_worldqa import _qa_step_guard, _try_or
_CT = load_consts(globals(), 'combat_qa')
globals().update({'_' + k.upper(): tuple(v) if is_list(v) else v for k, v in vit(_CT, 'meta')})
POSES = {k: (q, {**TPOSE_CHOICES, **ec}) for k, (q, ec) in vit(_CT, 'poses')}
_NEED_DUMMY = frozenset(_QT5)

class CombatBudgetError(RuntimeError):
    pass

def _num(v):
    return type(v) in _T_IF and math.isfinite(v)

def flag(name, want=True):
    return lambda s: s.get(name) is want

def _T(s, *ks):
    return all(gis(s, k) for k in ks)

def _ok(s):
    return _T(s, 'ok')

def _must_rt(ok, code):
    chk(ok, code, RuntimeError)

def _is_2h(s):
    return gin(s, 'right_weapon_type', WEAPON_TWO_HANDED)

def run_combat(sender, native, capture, *, health_check, window_state, clock=mono, sleep=time.sleep, budget_s=COMBAT_BUDGET_S, perf_pause=None):
    from modops_worldqa import qa_at_spot, qa_input_ready
    started = clock()
    pause = perf_pause or contextlib.nullcontext
    _sk = sender.key
    _sb = sender.button
    dummy = False
    last = None

    def ck(k, f='key'):
        return sub2(COMBAT_KEYS, k, f)

    def dd(s):
        return _T(s, 'dummy_dead')
    result = mk('status reason groups budget_s keys frames faces', 'UNVERIFIED', 'NOT_STARTED', [], budget_s, COMBAT_KEYS, [], [])

    def checked():
        return _qa_step_guard(sender, started, budget_s, FOCUS_WAIT_S, health_check, window_state, clock, sleep,
            lambda: CombatBudgetError('COMBAT_ACTION_BUDGET'))

    def verdict(ok, good, bad, ks='', *vs, **kw):
        return mku(kw, 'status reason ' + ks, 'PASS' if ok else 'FAIL', good if ok else bad, *vs)

    def req(c, **kw):
        return native.request(c, guard=sender.guard, **kw)

    def ask(cmd, must_ok=True):
        checked()
        _must_rt(is_dict((r := req(cmd))) and _T(r, 'ready'), 'NATIVE_STATE_UNVERIFIED')
        _must_rt(_T(r, 'protected'), 'QA_PROTECTION_LOST')
        _must_rt(not must_ok or _ok(r), 'NATIVE_%s_REFUSED' % cmd.upper())
        if (calmed := r.get('ambient_aggressors')):
            result['ambient_aggressors'] = calmed
        return r

    def ask0(c):
        return ask(c, False)

    def state():
        return ask('state')

    def quiet():
        return ask0('combat_quiet') if _T((r := state()), 'in_combat') else r

    def until(pred, timeout, command='state', must_ok=True, interval=0.15):
        nonlocal last
        end = min(started + budget_s, clock() + timeout)
        while True:
            if (ok := bool(pred((last := ask(command, must_ok))))) or clock() >= end:
                return ok
            sleep(interval)

    def wait_f(k, t, w=True, *a):
        return until(flag(k, w), t, *a)

    def settle_input():
        if not until(qa_input_ready, 6.0):
            sleep(0.5)
            _must_rt(until(qa_input_ready, 3.0), 'PLAYER_NOT_READY_FOR_INPUT')
        return last

    def ensure_drawn():
        if wait_f('weapon_drawn', 2.5):
            return last
        for _ in range(3):
            if _T((r := state()), 'weapon_drawn'):
                return r
            _must_rt(wait_f('ready_weapon_input_enabled', 3.5), 'READY_WEAPON_PERMISSION_UNVERIFIED')
            settle_input()
            _sk(ck('ready_weapon'))
            if wait_f('weapon_drawn', 5.0):
                return last
        for _ in range(2 if (c := quiet().get('in_combat')) is True else 0):
            sleep(0.4)
            if (c := quiet().get('in_combat')) is False:
                break
        if c is False and _ok(ask0('draw')) and wait_f('weapon_drawn', 2.5):
            return last
        push(result, 'draw_stuck', pick_g(state(), _DRAW_STUCK_KEYS))
        raise RuntimeError('WEAPON_NOT_DRAWN')

    def equip(cmd, pred):
        with pause():
            ask(cmd)
            if not (ok := until(pred, 4.0)) and cmd == 'combat_weapon_unarmed':
                settle_input()
                sleep(1.5)
                ask(cmd)
                ok = until(pred, 4.0)
        _must_rt(ok, 'WEAPON_EQUIP_UNVERIFIED')
        return last

    def eq1h():
        return equip('combat_weapon_1h', flag('right_is_sword'))

    def swing(hold_ms=300, first_ms=120, on_tick=None):
        out = []
        _sb('left', hold_ms, during=lambda: out.append((s := state()).get('attack_state')) or (on_tick and on_tick(s)), first_ms=first_ms)
        return out

    def spawn_ready(s, far=DUMMY_REACH[1]):
        return _T(s, *_SPAWN_FLAGS) and _num((d := s.get('dummy_distance'))) and DUMMY_REACH[0] <= d <= far and gfl(s, 'dummy_dead')

    def spw(p):
        return until(p, FACE_LOADED_WAIT_S, 'combat_spawn', False, 0.3)

    def dh(s):
        return s.get('dummy_health')

    def rm_wait(k=None, settle=False):
        with pause():
            if settle:
                settle_input()
                sleep(0.35)
            ask('combat_remove')
            return wait_f(k, 4.0, False) if k else spw(spawn_ready)

    def heal(fresh=False):
        if not fresh and _ok(ask0('combat_heal')):
            return
        _must_rt(rm_wait(None, True), 'DUMMY_RESPAWN_UNVERIFIED')
        ask('combat_heal')

    def hold_dummy(far=DUMMY_REACH[1], allow_dead=False):
        if not allow_dead and dd(state()):
            heal(1)
        for _ in range(3):
            ask('combat_engage')
            with pause():
                spw(lambda s: spawn_ready(s, far) or _T(s, 'dummy_loaded', 'dummy_ai_held'))
            if spawn_ready((r := last), far) or (allow_dead and dd(r)):
                return r
            if not (_T(r, 'dummy_ai_held') or dd(r)):
                break
            if not allow_dead:
                heal(1)
        raise RuntimeError('DUMMY_HOLD_UNVERIFIED')

    def frame(label, name=None):
        checked()
        if (path := og(capture('combat-' + (name or label)), 'path')):
            vapp(result, 'frames', {'label': label, 'path': path})
        return path

    def at_spot():
        with pause():
            if not _ok((r := ask0('spot'))):
                push(result, 'spot_misses', {'refused': True, **pick_g(r, _SPOT_KEYS + _SPOT_REFUSED_EXTRA)})
                return st_r('FAIL', 'QA_SPOT_REFUSED')
            if not (ok := until(qa_at_spot, 4.0)):
                push(result, 'spot_misses', pick_g(last, _SPOT_KEYS))
            return verdict(ok, 'QA_SPOT_READ_BACK', 'QA_SPOT_UNVERIFIED')

    def recenter_spot():
        if vne(at_spot(), 'status', 'PASS'):
            at_spot()
        ask0('camera_frame')

    def engage(tries, act, pred, timeout, far=DUMMY_REACH[1]):
        for _ in range(tries):
            hold_dummy(far)
            settle_input()
            act()
            if until(pred, timeout):
                return True
        return False

    def face_framed(s):
        return _T(s, *_FACE_FLAGS) and gfl(s, 'weapon_drawn') and _num((d := s.get('face_distance'))) and 60.0 <= d <= 160.0

    def hurt(s, h0):
        return _num((h := dh(s))) and h < h0 - 0.01

    def shot_angle(label, extra=False):
        if (n := 1 + cnt_veq(result['frames'], 'label', label)) >= 2 or not extra:
            with pause():
                if extra:
                    ask0('yaw_step')
                return frame(label, label if n == 1 else '{}-{}'.format(label, n))

    def _run_row(name):
        nonlocal dummy
        if name == 'spot':
            return at_spot()
        if name == 'dummy_spawn':
            with pause():
                return verdict((dummy := spw(spawn_ready)), 'DUMMY_SPAWNED_AI_HELD', 'DUMMY_NOT_READY', 'factions_isolated',
                    last.get('dummy_factions_ok'), **pick_g(last, _QT101))
        if name == 'shout_arm':
            with pause():
                for _ in range(3):
                    quiet()
                    if (ok := wait_f('shout_equipped', 4.0, True, 'shout', False)) or not _T(last, 'in_combat'):
                        break
            return verdict(ok, 'SHOUT_UNLOCKED_AND_EQUIPPED', 'SHOUT_NOT_EQUIPPED')
        if name in ('light_attack', 'power_attack'):
            is_l = name == 'light_attack'
            recenter_spot()
            samples = []
            steps = []
            if is_l:
                if _T(state(), 'shield_worn'):
                    equip('combat_weapon_2h', _is_2h)
                    ensure_drawn()
                eq1h()
                ensure_drawn()
            for retry in (_QT4 if is_l else _QT102):
                if retry:
                    recenter_spot()
                    hold_dummy(DUMMY_MELEE_REACH)
                    steps.clear()
                heal()
                _must_rt(_num((h0 := dh((before := state())))) and h0 > 1.0, 'DUMMY_HEALTH_UNVERIFIED')
                if (ok := engage(4 if is_l else 3, (lambda: (steps and _sk('W', min(180, 60 + 40 * len(steps))), steps.append(1),
                    samples.__iadd__(swing()))) if is_l else lambda: _sb('left', 1400, during=lambda: state() and shot_angle('midswing'), first_ms=500),
                    lambda s: dd(s) or hurt(s, h0), 1.8 if is_l else 3.0, DUMMY_MELEE_REACH) and (not is_l or hurt(last, h0))):
                    break
            if ok and not is_l:
                shot_angle('midswing', 1)
            return verdict(ok, *(
                ('LIGHT_ATTACK_TARGET_HEALTH_DROPPED', 'LIGHT_ATTACK_NO_HEALTH_DROP', 'health_before health_after attack_states dummy_distance',
                h0, dh(last), samples, last.get('dummy_distance')) if is_l else
                ('POWER_ATTACK_TARGET_STAGGERED_OR_HIT', 'POWER_ATTACK_NO_STAGGER', 'dummy_staggered health_before health_after stagger_events',
                last.get('dummy_staggered'), h0, dh(last), gnum(last, 'dummy_stagger_events') - gnum(before, 'dummy_stagger_events'))))
        if name == 'tdm_lock_on':
            settle_input()
            heal()
            ask('combat_engage')
            released = None
            btn = ck('tdm_lock_on', 'button')
            sig = 'graph variable TDM_TargetLock on the player'

            def tap(t, w=False):
                _sb(btn, 80)
                return wait_f('tdm_target_lock', t, w)
            for attempt in range(2):
                if attempt:
                    hold_dummy()
                if not _T((first := settle_input()), 'tdm_lock_known'):
                    return _unverified('TDM_GRAPH_VARIABLE_UNREADABLE', signal=sig)
                if _T(first, 'tdm_target_lock'):
                    tap(2.0)
                if (locked := tap(4.0, True)):
                    released = tap(2.0)
                    break
            return verdict(locked, 'TDM_LOCK_ON_GRAPH_VARIABLE_TRUE', 'TDM_LOCK_ON_NOT_OBSERVED', 'signal released', sig, released)
        if name == 'tk_dodge':
            for attempt in range(3):
                if attempt:
                    sleep(0.5)
                    ensure_drawn()
                st0 = (before := settle_input()).get('stamina_current')
                ev0 = gnum(before, 'tk_dodge_events')
                pos0 = gg(before, 'pos_x pos_y')
                accepted = _ok((sent := ask0('combat_dodge'))) and geq(sent, 'dodge_notify', 1)
                dodg = False
                mst = st0
                mvd = 0.0

                def watch(r):
                    nonlocal dodg, mst, mvd
                    dodg |= _T(r, 'tk_dodging')
                    if _num((st := r.get('stamina_current'))):
                        mst = min(mst, st)
                    if allm(_num, (*pos0, *(p := gg(r, 'pos_x pos_y')))):
                        mvd = max(mvd, math.dist(p, pos0))
                watch(sent)
                if (ok := (ev := until(lambda s: watch(s) or gnum(s, 'tk_dodge_events') > ev0 or dodg, 2.0)) and accepted):
                    break
            return verdict(ok, 'TK_DODGE_EVENT_ACCEPTED_AND_ANIMATION', 'TK_DODGE_EVENT_REFUSED' if not accepted else 'TK_DODGE_ANIMATION_NOT_OBSERVED',
                'event_accepted animation_observed moved_units graph_events stamina_before stamina_min stamina_dropped last_graph_event',
                accepted, ev, r1(mvd), gnum(last, 'tk_dodge_events') - ev0, st0, mst,
                _num(st0) and _num(mst) and mst < st0 - 0.5, last.get('last_graph_event'))
        if name == 'shout_cast':
            _must_rt(_T(state(), 'shout_equipped'), 'NATIVE_SHOUT_NOT_EQUIPPED')
            until(lambda s: not _T(s, 'tk_dodging'), 2.5)
            recenter_spot()
            heal()
            ev0 = gnum((before := state()), 'dummy_stagger_events')

            def cast_of(s):
                return _num((v := s.get('shout_recovery'))) and v > 0.0

            def stag_of(s):
                return any(gis(s, k) for k in _QT3) or gnum(s, 'dummy_stagger_events') > ev0
            ev = engage(3, lambda: _sk(ck('shout'), 1200, during=lambda: state() and shot_angle('shout')), lambda s: cast_of(s) or stag_of(s), 1.5)
            shot_angle('shout', 1)
            return verdict(ev, 'SHOUT_CAST_EVIDENCE_COOLDOWN_OR_STAGGER', 'SHOUT_NOT_CAST_NO_EVIDENCE',
                'cooldown_before cooldown_after cooldown_set target_staggered', before.get('shout_recovery'),
                (r := last).get('shout_recovery'), cast_of(r), stag_of(r))
        if name == 'kill':
            eq1h()
            ensure_drawn()
            heal()
            km0 = gnum(ask('combat_killmove_prep'), 'killmove_events')
            km_shot = None
            km_seen = False

            def check_km(s):
                nonlocal km_shot, km_seen
                if _T(s, 'player_in_killmove') or gnum(s, 'killmove_events') > km0:
                    km_seen = True
                    if not km_shot:
                        if (rem := KILLMOVE_CAPTURE_DELAY_S - (age / 1000.0 if _num((age := s.get('killmove_age_ms'))) and age >= 0 else 0.0)) > 0:
                            sleep(rem)
                        km_shot = frame('killmove')

            def after_km(s, cond):
                return not check_km(s) and cond and not _T(s, 'player_in_killmove')

            def killed(s):
                return after_km(s, dd(s))

            def engage_dead():
                return ask0('combat_engage') and until(killed, 4.0)

            def ksw(n):
                return swing(*(_QT105 if n & 1 else _QT104), check_km)
            try:
                ref = r = low = None
                swings = 0
                samples = []
                stuck = False
                for _ in range(KILL_SWINGS * 3):
                    if swings == KILL_SWINGS or (swings and killed((r := state()))):
                        break
                    if dd((held := hold_dummy(DUMMY_MELEE_REACH, swings))):
                        check_km(held)
                        r = last if _T(held, 'player_in_killmove') and (engage_dead() or True) else held
                        break
                    settle_input()
                    if nany(_ok((low := ask0('combat_hp1'))) and _num((lh := dh(low))) and lh <= DUMMY_ONE_HEALTH_MAX for _ in range(3)):
                        return _unverified('DUMMY_ONE_HEALTH_UNVERIFIED', health_after=dh(low))
                    if not (ref := ref or held.get('dummy_ref')):
                        return _unverified('DUMMY_REF_UNVERIFIED')
                    if gne(held, 'dummy_ref', ref) or gne(low, 'dummy_ref', ref):
                        return st_r('FAIL', 'DUMMY_ACTOR_CHANGED', dummy_ref=ref, dummy_ref_now=low.get('dummy_ref'))
                    if _num((ld := low.get('dummy_distance'))) and ld <= DUMMY_MELEE_REACH:
                        samples = ksw(swings)
                        swings += 1
                        if not (dead := until(killed, 3.5)):
                            until(lambda s: after_km(s, dd(s) or geq(s, 'attack_state', 0) and _T(s, 'third_person')), 8.0)
                            dead = dd(last) or engage_dead()
                        r = last
                        if dead:
                            break
                        if _num((rh := dh(r))) and rh > 0:
                            stuck = True
                            break
                if stuck:
                    heal(1)
                    if not (ref := state().get('dummy_ref')):
                        return _unverified('DUMMY_REF_UNVERIFIED')
                    for hit in range(KILL_DAMAGE_SWINGS):
                        h0 = dh(state())
                        engage(1, lambda: ksw(hit), lambda s: after_km(s, dd(s) or hurt(s, h0)), 3.0)
                        swings += 1
                        if dd((r := last)) or (_num((rh := dh(r))) and rh <= 0):
                            break
                    if not dd(r):
                        engage_dead()
                        r = last
                return verdict((dead := dd((rr := r or {}))) and geq(rr, 'dummy_ref', ref), 'DUMMY_KILLED_SAME_ACTOR',
                    'DUMMY_ACTOR_CHANGED' if dead else 'DUMMY_NOT_DEAD',
                    'dummy_ref health_start health_after swings attack_states fresh_dummy killmove_observed killmove_screenshot',
                    ref, og(low, 'dummy_health'), dh(rr), swings, samples, stuck, km_seen, km_shot, **pick_g(rr, _QT2))
            finally:
                _try_or(lambda: req('combat_killmove_restore'), None, Exception)
        if name == 'dummy_removed':
            dummy = False
            return verdict(rm_wait('dummy_present', True), 'DUMMY_REMOVED', 'DUMMY_STILL_PRESENT')
        if name == 'mount_dismount':
            _must_rt(any(until(lambda s: geq(s, 'attack_state', 0) and gfl(s, 'staggered'), 3.0) is not None and veq(at_spot(), 'status',
                'PASS') for _ in range(3)), 'QA_SPOT_UNVERIFIED')
            lz = []
            until(lambda s: not lz.append((z := s.get('pos_z'))) and lgt(lz, 1) and _num(z) and abs(z - lz[-2]) < 0.5, 4.0, 'state', True, 0.3)
            mounted = dismounted = False
            if gfl((pre := quiet()), 'sitting') and _T(pre, 'weapon_drawn'):
                settle_input()
                _sk(ck('ready_weapon'))
                wait_f('weapon_drawn', 2.5, False)
            for placement in range(2):
                with pause():
                    if placement:
                        ask('combat_remove')
                        wait_f('horse_present', 4.0, False)
                    ask('combat_horse')
                    if not until(lambda s: _T(s, 'horse_present', 'horse_loaded'), FACE_LOADED_WAIT_S, 'combat_horse', True, 0.3):
                        return _unverified('HORSE_NOT_LOADED')
                for _ in range(1 + placement):
                    if _ok(ask0('combat_mount')):
                        sleep(0.5)
                        frame('mounting')
                        if (mounted := wait_f('mounted', 2.2)):
                            break
                    else:
                        sleep(0.25)
                if mounted:
                    break
            tpose_path = None
            if mounted:
                until(lambda s: not gfl(s, 'sitting'), 2.5)
                sleep(0.8)
                tpose_path = frame('mounted')
                if (mouse := m if callable((m := ga(sender, 'mouse'))) else None):
                    for n in _QT106:
                        mouse(900, 0)
                        sleep(0.25)
                        frame('mounted', f'mounted-{n}')
                for n in range(5):
                    if (dismounted := gfl(quiet(), 'mounted')):
                        break
                    if n:
                        if n == 3 and mouse:
                            mouse(900, 0)
                        if n == 4:
                            _sk('Space', 150)
                            sleep(0.9)
                        _sk('S' if n == 2 else 'W', 850 if n == 3 else 750)
                        sleep(0.45)
                    settle_input()
                    _sk(ck('activate'), 360 if n else 120)
                    if (dismounted := wait_f('mounted', 3.5, False)):
                        break
            return verdict((gone := rm_wait('horse_present')) and mounted and dismounted, 'MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED',
                'MOUNT_NOT_OBSERVED' if not mounted else 'DISMOUNT_NOT_OBSERVED' if not dismounted else 'HORSE_STILL_PRESENT',
                'mounted dismounted horse_removed screenshot', mounted, dismounted, gone, tpose_path)
        if name.startswith('face_'):
            if name == 'face_dummy' and not dummy:
                return _unverified('SKIPPED_NO_DUMMY')
            subj = name[5:]
            if _T(state(), 'mounted'):
                return _unverified('FACE_SKIPPED_MOUNTED', subject=subj)
            with pause():
                for _ in range(2 - (off := subj == 'khajiit')):
                    ok = until(face_framed, 4.5 if off else FACE_LOADED_WAIT_S, name, False, 0.4)
                    r = last
                    end = clock() + FACE_SETTLE_S
                    while ok and clock() < end:
                        sleep(0.25)
                        ok = face_framed((r := ask0(name)))
                    if ok:
                        break
                paths = []
                for i in range(FACE_SHOTS * ok):
                    if i and not face_framed(ask0(name)):
                        break
                    paths.append(frame(f'face-{subj}' + (f'-{i + 1}' if i else '')))
                still = ok and face_framed(ask0(name))
                ask('face_end')
                _must_rt(wait_f('third_person', 3.0), 'FACE_CAMERA_NOT_RESTORED')
                ask0('camera_frame')
                if (path := paths[0] if paths else None) and still:
                    vapp(result, 'faces', mk('subject path paths', subj, path, lflt(None, paths)))
                return verdict(still and path, 'FACE_FRAMED_SCREENSHOT', 'FACE_NOT_FRAMED',
                    'subject face_distance screenshot', subj, r.get('face_distance'), path)
        cmd, ok_code, bad_code = _WEAPONS[name]
        pred = _is_2h if name == 'two_handed' else flag('right_empty')
        heal()
        settle_input()
        r = equip(cmd, pred)
        try:
            ensure_drawn()
        except RuntimeError as exc:
            if cmd != 'combat_weapon_unarmed' or str(exc) != 'WEAPON_NOT_DRAWN':
                raise
            eq1h()
            ensure_drawn()
            r = equip(cmd, pred)
            ensure_drawn()
        samples = []
        for attempt in range(3):
            if attempt:
                sleep(0.35)
                ensure_drawn()
            ev0 = gnum(settle_input(), 'attack_events')
            samples += (cur := swing())
            ev = until(lambda s: gnum(s, 'attack_events') > ev0, 1.5)
            if (swung := any(is_int(v) and v > 0 for v in cur) or gnum(last, 'attack_events') - ev0 >= 2):
                break
        return verdict(swung, ok_code, bad_code, 'weapon_type attack_states attack_event_seen attack_events', r.get('right_weapon_type'), samples,
            ev, (ev0, gnum(last, 'attack_events')), **pick_g(last, _QT103))
    try:
        for name in _ROW_ORDER:
            vapp(result, 'groups', (row := {'name': name, 'status': 'UNVERIFIED', 'reason': 'NOT_RUN'}))
            t0 = clock()
            fatal = False
            for attempt in range(2):
                try:
                    _must_rt(dummy or name not in _NEED_DUMMY, 'SKIPPED_NO_DUMMY')
                    row |= _run_row(name)
                    if attempt:
                        row['native_retry'] = True
                    break
                except Exception as exc:
                    em = str(exc)
                    if not attempt and em == 'NATIVE_REPLY_TIMEOUT' and _try_or(lambda: is_dict(req('state', timeout=10.0)), False, Exception):
                        continue
                    row |= _unverified(em if (bud := isinstance(exc, CombatBudgetError)) else '{}:{}'.format(ename(exc), em[:90]))
                    fatal = bud or em in FATAL_REASONS
                    break
            row['elapsed_s'] = g_sec(clock, t0)
            if (stuck := result.pop('draw_stuck', None)):
                upd_k(row, 'draw_stuck draw_recovered', stuck, veq(row, 'status', 'PASS'))
            if fatal:
                break
            if name in REPORT_ONLY_ROWS:
                row['report_only'] = True
    finally:
        cleanup = {}

        def do_cleanup():
            for c in _CLEANUP_CMDS:
                if c not in cleanup:
                    try:
                        r = req(c)
                        if c == 'combat_remove' and is_dict(r) and _T(r, 'mounted'):
                            _sk(ck('activate'), 360)
                            cleanup['dismount'] = any(not sleep(0.3) and gfl(req('state'), 'mounted') for _ in range(12))
                            r = req(c)
                        cleanup[c] = is_dict(r) and _ok(r)
                    except Exception as exc:
                        cleanup[c] = ename(exc)
        try:
            with pause():
                do_cleanup()
        except Exception:
            do_cleanup()
        upd_k(result, 'cleanup elapsed_s', cleanup, g_sec(clock, started))
        add_up(result)
    return result

def _shots(path):
    return path if is_seq(path) else [path]

def _clear_verdict(path, question, choices, expected, judge, profile_dir):
    return {**out, 'status': 'UNVERIFIED', 'reason': 'NOT_IN_VIEW'} if g2((out := (_unverified('SCREENSHOT_MISSING') if not path else res
        if is_dict((res := _try_or(lambda: judge(path, question, choices, expected, profile_dir=profile_dir), None, Exception,
        lambda exc: _unverified('JUDGE_' + ename(exc))))) else _unverified('JUDGE_BAD_RESULT'))), 'answer', 'choice') == 'unclear' else out

def judge_face(path, judge, profile_dir=None):
    first = None
    for one in _shots(path):
        if geq((out := _clear_verdict(one, FACE_QUESTION, FACE_CHOICES, 'match', judge, profile_dir)), 'status', 'PASS'):
            return out
        first = first or out
    return first or _unverified('SCREENSHOT_MISSING')

def judge_face_detail(path, judge, profile_dir=None):
    return {**_clear_verdict(_shots(path)[0], FACE_DETAIL_QUESTION, FACE_DETAIL_CHOICES, 'ok', judge, profile_dir), 'report_only': True}

def judge_tpose(path, judge, profile_dir=None, label=''):
    outs = []
    ask = (*POSES.get(label, (TPOSE_QUESTION, TPOSE_CHOICES)), 'normal', judge, profile_dir)
    for one in _shots(path) or [None]:
        outs.append(_clear_verdict(one, *ask))
        if label != 'mounted' and gne(outs[-1], 'status', 'UNVERIFIED'):
            break
    return min(outs, key=lambda o: (*_QT0, (s := o.get('status'))).index(s))

def tpose_frames(frames):
    groups = {}
    for i in frames or ():
        if gin(i, 'label', _TPOSE_LABELS):
            push(groups, i['label'], i['path'])
    return {k: v if lgt(v, 1) else v[0] for k, v in groups.items()}

def face_fix_check(profile_dir):
    if ndict((scan := read_json_or(Path(profile_dir, 'modops-skse-scan.json'), encoding='utf-8'))):
        return _unverified('SKSE_SCAN_MISSING', dll=FACE_FIX_DLL)
    for item in gseq(scan, 'dlls'):
        if is_dict(item) and gs_o(item, 'dll').lower() == FACE_FIX_DLL:
            return mku(pick_g(item, _QT107), 'status reason effective log_status', 'PASS' if (eff := _T(item, 'effective')) else 'FAIL',
                'FACE_FIX_DLL_EFFECTIVE' if eff else 'FACE_FIX_DLL_NOT_EFFECTIVE', eff, g2(item, 'log_evidence', 'status'))
    return {'status': 'FAIL', 'reason': 'FACE_FIX_DLL_MISSING', 'dll': FACE_FIX_DLL}

def nvidia_smi_used_mib(run=subprocess.run):
    try:
        return max((int(s) for s in map(str.strip, out.stdout.splitlines()) if s.isdigit()), default=None) if (out := run(_NVIDIA_CMD,
            capture_output=True, text=True, timeout=10)).returncode == 0 else None
    except Exception:
        return

def dxgi_used_mib():
    try:
        import modops_hardware as hw
        return int(used >> 20) if (used := hw.pdh_dedicated_vram_bytes(hw.select_primary_gpu(hw.probe_dxgi_adapters()).get('luid'))) is not None else None
    except Exception:
        return

def gpu_vram_used_mib(run=subprocess.run):
    return v if (v := (nvidia_smi_used_mib(run) if (c := run is not subprocess.run) else dxgi_used_mib())) is not None else (
        dxgi_used_mib() if c else nvidia_smi_used_mib(run))

def evaluate_interior_luma(frame):
    img = gmap(as_dict(frame), 'image')
    lumas = sorted(float(x) for r in gseq(img, 'grid') for x in (r if is_seq(r) else (r,)) if _num(x))
    if not lumas and (p := og(frame, 'path')) and isinstance(p, (str, Path)) and isf(p) and (
            rows := _try_or(lambda: __import__('modops_uiqa')._decode_png_luma(Path(p))[2], None, Exception)):
        lumas = sorted(float(v) for rw in rows[::2] for v in rw[::2])
    if not lumas and not _num(img.get('mean_luma')):
        return mk('status reason p50 p50_luma clipped_pct', 'N/A', 'NO_FRAME_DATA', 0.0, 0.0, 0.0)
    p50 = lumas[len(lumas) // 2] if lumas else float(img['mean_luma'])
    clip = 100.0 * sum(x >= 245.0 for x in lumas) / len(lumas) if lumas else 0.0
    return mk('status reason p50 p50_luma clipped_pct', 'PASS' if (rsn := 'INTERIOR_LUMA_CRUSHED' if p50 < 28.0 else 'INTERIOR_HDR_CLIPPED'
        if p50 > 165.0 or clip >= 12.0 else 'INTERIOR_LUMA_OK') == 'INTERIOR_LUMA_OK' else 'FAIL', rsn, r2(p50), r2(p50), r2(clip))

_PDH_AD_C = tuple(_jl(r'["\\GPU Adapter Memory(*)\\Dedicated Usage","\\GPU Adapter Memory(*)\\Shared Usage"]'))

class VramMonitor:

    def __init__(self, query=gpu_vram_used_mib, *, interval_s=3.0, sleep=time.sleep, detail_query=None, pid=None, pid_fn=None):
        upd_k(self.__dict__, 'query detail_query interval_s sleep pid pid_fn baseline_mib peak_mib nonlocal_baseline_mib '
            'nonlocal_peak_mib local_budget_mib local_peak_mib _thread samples _stop',
            query, detail_query, interval_s, sleep, pid, pid_fn, None, None, None, None, None, None, None, 0, _Event())

    def _hi(self, k, v):
        sd = self.__dict__
        sd[k] = v if (c := sd[k]) is None else max(c, v)

    def _cur_pid(self):
        rp = self.pid if self.pid is not None else (_try_or(self.pid_fn, None, Exception) if callable(self.pid_fn) else None)
        return rp if is_int(rp) and rp > 0 else None

    def _pdh_detail(self, base=False):
        if not is_nt(): return
        w32 = __import__('modops_win32')
        dx = w32.dxgi_adapter_memory_detail() or {}
        luid, lb = dx.get('luid'), max(dx.get('local_budget_mib') or 0, int((dx.get('dedicated_mib') or 0) * 0.92)) or None
        p = self._cur_pid()
        if p or callable(self.pid_fn):
            pm = (w32.pdh_pid_vram_mib({p}, luid).get(p) or ((0, 0) if w32._LAST_PDH_OK else None)) if p else ((0, 0) if base else None)
        elif (rows := w32._pdh_collect(_PDH_AD_C)):
            tag = f"{lt}phys_" if (lt := w32._luid_tag(luid)) else ''
            pm = tuple(((sum(vs) if tag else max(vs)) >> 20 if (vs := [max(0, v) for nm, v in ps if not tag or tag in nm.lower()]) else None)
                for ps in rows)
        else: pm = None
        return mk('local_budget_mib local_usage_mib nonlocal_usage_mib', lb, *pm) if pm else ({'local_budget_mib': lb} if lb else None)

    def _detail(self, base=False):
        return _try_or(self.detail_query if callable(self.detail_query) else (lambda: self._pdh_detail(base)), None, Exception) if (
            callable(self.detail_query) or self.query is gpu_vram_used_mib) else None

    def _rec_detail(self, base=False):
        if is_dict((d := self._detail(base))):
            for sk, dk in _jl('[["nonlocal_peak_mib","nonlocal_usage_mib"],["local_peak_mib","local_usage_mib"]]'):
                if _num((v := d.get(dk))):
                    if base:
                        if sk[:1] == 'n': self.nonlocal_baseline_mib = v
                    else: self._hi(sk, v)
            if _num((lb := d.get('local_budget_mib'))) and lb > 0:
                self.local_budget_mib = lb
        if base and not callable(self.detail_query) and callable(self.pid_fn) and self._cur_pid() is None and self.nonlocal_baseline_mib is None:
            self.nonlocal_baseline_mib = 0

    def take_baseline(self):
        self.peak_mib = self.nonlocal_peak_mib = self.local_peak_mib = None
        self.baseline_mib = _try_or(self.query, None, Exception)
        self._rec_detail(1)
        return self.baseline_mib

    def sample(self):
        if (val := _try_or(self.query, None, Exception)) is not None:
            self.samples += 1
            self._hi('peak_mib', val)
        self._rec_detail()
        return val

    def start(self):
        if not self._thread:
            self._stop.clear()

            def loop():
                while not self._stop.is_set():
                    self.sample()
                    if not self._stop.is_set():
                        self._stop.wait(self.interval_s) if self.sleep is time.sleep else self.sleep(self.interval_s)
            t = self._thread = threading.Thread(target=loop, name='vram-monitor', daemon=True)
            t.start()

    def stop(self):
        if (t := self._thread):
            self._stop.set()
            t.join(timeout=5)
            if not t.is_alive():
                self._thread = None
                self.sample()

def native_perf(reply):
    return {k[5:]: reply[k] for k in _PERF_KEYS} if is_dict(reply) and _ok(reply) and all(_num(reply.get(k)) for k in _PERF_KEYS) else None

def perf_floors(fg):
    return (PERF_FG_MEDIAN_FPS_MIN, PERF_FG_P1_LOW_FPS_MIN) if fg is True else (PERF_MEDIAN_FPS_MIN, PERF_P1_LOW_FPS_MIN)

def _frame_failure(frames, median, fg, avg=None):
    mmin, lmin = perf_floors(fg)
    return (f'PERF_MEDIAN_FPS_BELOW_{int(mmin)}' if median < mmin
        else None if _num((avg := (avg if _num(avg) else frames.get('avg_fps')))) and avg > mmin
        else f'PERF_P1_LOW_FPS_BELOW_{int(lmin)}' if vlt(frames, 'p1_low_fps', lmin)
        else 'PERF_HITCH_ABOVE_%sMS' % int(PERF_HITCH_MAX_MS) if vgt(frames, 'max_frame_ms', PERF_HITCH_MAX_MS)
        else f'PERF_MEDIAN_FPS_BELOW_{int(mmin)}' if _num(avg) and avg < mmin else None)

def _spike_exempt(frames, failure, fg):
    return not failure and (vlt(frames, 'p1_low_fps', perf_floors(fg)[1]) or vgt(frames, 'max_frame_ms', PERF_HITCH_MAX_MS))

def evaluate_perf(frames, monitor, active=None, frame_generation=None, *, vram_total_mib=None):
    mmin, lmin = perf_floors(frame_generation)
    out = mk('status reason target_seconds frame_generation gates', 'UNVERIFIED', 'PERF_NOT_RUN', PERF_SECONDS_TARGET, frame_generation,
        mk('median_fps_min p1_low_fps_min max_frame_ms vram_delta_max_mib', mmin, lmin, PERF_HITCH_MAX_MS, (vram_cap := (max(4096,
        min(PERF_VRAM_DELTA_MAX_MIB, int(vram_total_mib * 0.85))) if _num(vram_total_mib) and vram_total_mib > 0 else PERF_VRAM_DELTA_MAX_MIB))))
    if not (frames and frames.get('frames')):
        return {**out, 'reason': 'PERF_SAMPLE_UNAVAILABLE'}
    base, peak, samples, nl_base, nl_peak, loc_bgt, loc_pk = (ga(monitor, k) for k in
        'baseline_mib peak_mib samples nonlocal_baseline_mib nonlocal_peak_mib local_budget_mib local_peak_mib'.split())
    delta = peak - base if base is not None and peak is not None else None
    vram_d = mk('baseline_mib peak_mib samples delta_mib', base, peak, samples, delta)
    if (nl_delta := nl_peak - nl_base if _num(nl_base) and _num(nl_peak) else None) is not None or _num(loc_bgt):
        upd_k(vram_d, 'nonlocal_baseline_mib nonlocal_peak_mib nonlocal_delta_mib local_budget_mib local_peak_mib', nl_base, nl_peak, nl_delta, loc_bgt, loc_pk)
    upd_k(out, 'frame_time vram', {**frames}, vram_d)
    if g0(frames, 'seconds') < PERF_MIN_SECONDS:
        return {**out, 'reason': 'PERF_SAMPLE_TOO_SHORT'}
    median = frames['median_fps']
    avg = frames.get('avg_fps')
    if og(active, 'frames'):
        if _num((a := active.get('avg_fps'))):
            avg = min(avg, a) if _num(avg) else a
        if _num((m := active.get('median_fps'))):
            out['median_fps_active'] = m
            median = min(median, m)
    out['median_fps_gated'] = median
    if _num(avg):
        out['avg_fps_gated'] = avg
    if _spike_exempt(frames, (failure := _frame_failure(frames, median, frame_generation, avg)), frame_generation):
        out['spike_exempted'] = True
    upd_k(out, 'bottleneck status reason', 'gpu' if (spill := (loc_r := (loc_pk / loc_bgt if _num(loc_bgt) and loc_bgt > 0 and _num(loc_pk) else 0)) >= 1
        or (nl_delta or 0) >= 1536) or (delta or 0) >= vram_cap * 0.8 or (nl_delta or 0) >= 512 or loc_r >= 0.92
        else 'cpu' if vgt(frames, 'max_frame_ms', PERF_HITCH_MAX_MS) or (median > 0 and gnum(frames, 'p1_low_fps') < median * 0.55) else 'balanced',
        'FAIL' if (fail_r := failure or ('PERF_VRAM_SHARED_SPILL' if spill else ('PERF_VRAM_DELTA_ABOVE_27GB' if vram_cap == PERF_VRAM_DELTA_MAX_MIB
        else 'PERF_VRAM_DELTA_ABOVE_%sMIB' % vram_cap) if (delta or 0) >= vram_cap else '')) else 'UNVERIFIED' if delta is None else 'PASS',
        fail_r or ('PERF_VRAM_UNAVAILABLE' if delta is None else 'PERF_GATES_MET'))
    return out

def evaluate_vista_perf(frames, locked, frame_generation=None):
    out = _unverified('PERF_VISTA_NOT_RUN', frame_generation=frame_generation)
    if ndict(locked) or not _T(locked, 'ok', 'vista_locked'):
        return {**out, 'reason': 'PERF_VISTA_LOCK_UNCONFIRMED'}
    upd_k(out, 'weather game_hour', locked.get('vista_weather'), locked.get('vista_hour'))
    if not (frames and frames.get('frames')):
        return {**out, 'reason': 'PERF_VISTA_SAMPLE_UNAVAILABLE'}
    out['frame_time'] = {**frames}
    if g0(frames, 'seconds') < PERF_VISTA_MIN_SECONDS:
        return {**out, 'reason': 'PERF_VISTA_SAMPLE_TOO_SHORT'}
    if _spike_exempt(frames, (failure := _frame_failure(frames, frames['median_fps'], frame_generation)), frame_generation):
        out['spike_exempted'] = True
    upd_k(out, 'status reason', 'FAIL' if failure else 'PASS', failure.replace('PERF_', 'PERF_VISTA_', 1) if failure else 'PERF_VISTA_GATES_MET')
    return out

def merge_vista(perf, vista):
    perf['vista'] = vista
    if geq(perf, 'status', 'PASS') and gne(vista, 'status', 'PASS'):
        upd_k(perf, 'status reason', vista['status'], vista['reason'])
    return perf

def add_up(result):
    gs = result['groups']
    result['rows'] = {r['name']: r['status'] for r in gs}
    upd_k(result, 'status reason', 'UNVERIFIED' if not gs or (failed := [r for r in gs if vne(r, 'status', 'PASS') and ng(r, 'report_only')]) else 'PASS',
        'NOT_STARTED' if not gs else 'COMBAT_ROW_{}_{}'.format(sub2(failed, 0, 'name').upper(), vget(failed, 0, 'reason')) if failed
        else 'COMBAT_PASS_EXCEPT_REPORT_ONLY_' + '_'.join(open_rows).upper() if (open_rows := [r['name'] for r in gs if vne(r, 'status', 'PASS')])
        else 'ALL_COMBAT_ROWS_NATIVE_PASS')

_LAB_MAT = _jl('[[0.43395,0.37621,0.18984],[0.21267,0.71515,0.07218],[0.01776,0.10947,0.87277]]')

def face_dark_ratio(png_path, head_xy, neck_xy):
    w, h, bpp, rows = __import__('modops_uiqa')._decode_png_rgb(Path(png_path), min_w=1, min_h=1)
    if not rows:
        return

    def _sm(pt):
        cx, cy = (min(l - 1, max(0, int(v * (l - 1) if isinstance(v, float) and 0 <= v <= 1 else v))) for v, l in zip(pt, (w, h)))
        pts = [rows[y][x * bpp:x * bpp + 3] for y in range(max(0, cy - 2), min(h, cy + 3)) for x in range(max(0, cx - 2), min(w, cx + 3))]
        fx, fy, fz = (t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116 for t in (math.sumprod(
            [((v / 255 + 0.055) / 1.055) ** 2.4 if v > 10.31475 else v / 3294.6 for v in (sum(c) / len(pts) for c in zip(*pts))], rw) for rw in _LAB_MAT))
        return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))
    de = math.dist((hl := _sm(head_xy)), (nl := _sm(neck_xy)))
    return mk('dark_face delta_e luma_ratio head_l neck_l', (rat := hl[0] / max((nl0 := nl[0]), 1.0)) < 0.55 or (de >= 22 and vlt(hl, 0, nl0 - 18)),
        *map(r2, (de, rat, hl[0], nl0)))

def world_gate(res, *, combat_vision=None):
    combat, perf, fix = gg(res, 'combat_qa perf face_discoloration_fix')
    vision = combat_vision if is_dict(combat_vision) else gmap(res, 'combat_vision')
    reasons = [*('PERF_MISSING' if (r := pfx + str(og(blk, 'reason') or 'MISSING')) == 'MISSING' else r for blk, pfx in ((combat, 'COMBAT_QA_'),
        (perf, ''), (fix, 'FACE_FIX_')) if ndict(blk) or gne(blk, 'status', 'PASS')),
        *('COMBAT_{}_DETECTED_{}'.format((g2(v, 'answer', 'choice') or 't_pose').upper(), k[6:].upper())
        for k, v in vision.items() if k.startswith('tpose-') and geq(v or {}, 'status', 'FAIL'))]
    if (f_rows := [v for k, v in vision.items() if k.startswith('face-') and is_dict(v)]) and all(geq(v, 'reason', 'NOT_IN_VIEW')
        or g2(v, 'answer', 'choice') == 'not_in_view' for v in f_rows):
        reasons.append('FACE_ALL_NOT_IN_VIEW')
    return ';'.join(reasons) or None
