from modops_shared import use_shared
use_shared(globals())
from modops_worldqa import _qa_step_guard, _try_or
_CT = load_consts(globals(), "combat_qa")
globals().update({"_" + k.upper(): tuple(v) if is_list(v) else v for k, v in vit(_CT, "meta")})
POSES = {k: (q, {**TPOSE_CHOICES, **ec}) for k, (q, ec) in vit(_CT, "poses")}
_NEED_DUMMY = frozenset(_QT5)
class _CombatStop(Exception): pass
class CombatBudgetError(RuntimeError): pass
def _num(v): return type(v) in (int, float) and math.isfinite(v)
def flag(name, want=True): return lambda s: s.get(name) is want
def _T(s, *ks): return all(gis(s, k) for k in ks)
def _must_rt(ok, code): chk(ok, code, RuntimeError)
def run_combat(sender, native, capture, *, health_check, window_state, clock=time.monotonic,
               sleep=time.sleep, budget_s=COMBAT_BUDGET_S, perf_pause=None):
    from modops_worldqa import qa_at_spot, qa_input_ready
    started = clock()
    pause = perf_pause or contextlib.nullcontext
    dummy = False
    def ck(k, f='key'): return sub2(COMBAT_KEYS, k, f)
    def dd(s): return _T(s, 'dummy_dead')
    result = _unverified("NOT_STARTED", groups=[], budget_s=budget_s, keys=COMBAT_KEYS, frames=[], faces=[])
    def checked():
        return _qa_step_guard(sender, started, budget_s, FOCUS_WAIT_S, health_check, window_state, clock, sleep,
                lambda: CombatBudgetError('COMBAT_ACTION_BUDGET'))
    def verdict(ok, g, b, **kw): return {**kw, 'status': "PASS" if ok else "FAIL", 'reason': g if ok else b}
    def req(c, **kw): return native.request(c, guard=sender.guard, **kw)
    def ask(cmd, *, must_ok=True):
        checked()
        _must_rt(is_dict((r := req(cmd))) and _T(r, "ready"), "NATIVE_STATE_UNVERIFIED")
        _must_rt(_T(r, "protected"), "QA_PROTECTION_LOST")
        _must_rt(not must_ok or _T(r, "ok"), 'NATIVE_%s_REFUSED' % cmd.upper())
        if calmed := r.get("ambient_aggressors"): result["ambient_aggressors"] = calmed
        return r
    def ask0(c): return ask(c, must_ok=False)
    def state(): return ask("state")
    def quiet(): return ask0("combat_quiet") if _T(r := state(), "in_combat") else r
    def until(pred, timeout, *, command="state", interval=0.15, must_ok=True):
        end = min(started + budget_s, clock() + timeout)
        while True:
            if pred((r := ask(command, must_ok=must_ok))): return r, True
            if clock() >= end: return r, False
            sleep(interval)
    def wait_f(k, t, w=True, **kw): return until(flag(k, w), t, **kw)
    def wdr(t, w=True): return wait_f("weapon_drawn", t, w)
    def settle_input():
        r, ok = until(qa_input_ready, 6.0)
        if not ok:
            sleep(0.5)
            r, ok = until(qa_input_ready, 3.0)
        _must_rt(ok, "PLAYER_NOT_READY_FOR_INPUT")
        return r
    def ensure_drawn():
        if (d := wdr(2.5))[1]: return d[0]
        for _ in range(3):
            if _T(r := state(), "weapon_drawn"): return r
            _must_rt(wait_f("ready_weapon_input_enabled", 3.5)[1], "READY_WEAPON_PERMISSION_UNVERIFIED")
            settle_input()
            sender.key(ck("ready_weapon"))
            if (d := wdr(5.0))[1]: return d[0]
        c = quiet().get("in_combat")
        for _ in range(2 if c is True else 0):
            sleep(0.4)
            if (c := quiet().get("in_combat")) is False: break
        if c is False and _T(ask0("draw"), "ok") and (d := wdr(2.5))[1]: return d[0]
        push(result, "draw_stuck", pick_g(state(), _DRAW_STUCK_KEYS))
        raise RuntimeError("WEAPON_NOT_DRAWN")
    def equip(cmd, pred):
        with pause():
            ask(cmd)
            r, ok = until(pred, 4.0)
            if not ok and cmd == "combat_weapon_unarmed":
                settle_input()
                sleep(1.5)
                ask(cmd)
                r, ok = until(pred, 4.0)
        _must_rt(ok, "WEAPON_EQUIP_UNVERIFIED")
        return r
    def eq1h(): return equip('combat_weapon_1h', flag('right_is_sword'))
    def swing(hold_ms=300, first_ms=120, on_tick=None):
        out = []
        sender.button("left", hold_ms, during=lambda: (out.append((s := state()).get("attack_state")), on_tick and on_tick(s)), first_ms=first_ms)
        return out
    def spawn_ready(s, far=DUMMY_REACH[1]):
        return _T(s, *_SPAWN_FLAGS) and _num(d := s.get("dummy_distance")) and DUMMY_REACH[0] <= d <= far and gfl(s, "dummy_dead")
    def spw(p): return until(p, FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
    def dh(s): return s.get("dummy_health")
    def heal(fresh=False):
        if not fresh and _T(ask0("combat_heal"), "ok"): return
        with pause():
            settle_input()
            sleep(0.35)
            ask("combat_remove")
            _must_rt(spw(spawn_ready)[1], "DUMMY_RESPAWN_UNVERIFIED")
        ask("combat_heal")
    def hold_dummy(far=DUMMY_REACH[1], allow_dead=False):
        if not allow_dead and dd(state()): heal(fresh=True)
        for _ in range(3):
            ask("combat_engage")
            with pause(): r, _ = spw(lambda s: spawn_ready(s, far) or _T(s, "dummy_loaded", "dummy_ai_held"))
            if spawn_ready(r, far) or (allow_dead and dd(r)): return r
            if not _T(r, "dummy_ai_held") and not dd(r): break
            if not allow_dead: heal(fresh=True)
        raise RuntimeError("DUMMY_HOLD_UNVERIFIED")
    def frame(label, name=None):
        checked()
        if path := og(capture("combat-" + (name or label)), "path"): vapp(result, "frames", {"label": label, "path": path})
        return path
    def at_spot():
        with pause():
            if not _T(r := ask0("spot"), "ok"):
                push(result, "spot_misses", {"refused": True, **pick_g(r, _SPOT_KEYS + _SPOT_REFUSED_EXTRA)})
                return verdict(False, "", "QA_SPOT_REFUSED")
            r, ok = until(qa_at_spot, 4.0)
            if not ok: push(result, "spot_misses", pick_g(r, _SPOT_KEYS))
            return verdict(ok, "QA_SPOT_READ_BACK", "QA_SPOT_UNVERIFIED")
    def recenter_spot():
        if vne(at_spot(), "status", "PASS"): at_spot()
        ask0("camera_frame")
    def engage(tries, act, pred, timeout, far=DUMMY_REACH[1]):
        res = _QT100
        for _ in range(tries):
            hold_dummy(far)
            settle_input()
            act()
            if (res := until(pred, timeout))[1]: break
        return res
    def face_framed(s): return _T(s, *_FACE_FLAGS) and gfl(s, "weapon_drawn") and _num(d := s.get("face_distance")) and 60.0 <= d <= 160.0
    def face(name, cmd):
        if _T(state(), "mounted"): return _unverified("FACE_SKIPPED_MOUNTED", subject=name)
        off = name == "khajiit"
        with pause():
            for _ in range(1 if off else 2):
                r, ok = until(face_framed, 4.5 if off else FACE_LOADED_WAIT_S, command=cmd, interval=0.4, must_ok=False)
                end = clock() + FACE_SETTLE_S
                while ok and clock() < end:
                    sleep(0.25)
                    ok = face_framed(r := ask0(cmd))
                if ok: break
            paths = []
            for i in range(FACE_SHOTS if ok else 0):
                if i and not face_framed(ask0(cmd)): break
                paths.append(frame("face-" + name + (f"-{i + 1}" if i else "")))
            path = paths[0] if paths else None
            after = ask0(cmd) if ok else r
            still = bool(ok and face_framed(after))
            ask("face_end")
            _must_rt(wait_f("third_person", 3.0)[1], "FACE_CAMERA_NOT_RESTORED")
            ask0("camera_frame")
            if passed := bool(ok and still and path): vapp(result, "faces", {"subject": name, "path": path, "paths": lflt(None, paths)})
            return verdict(passed, "FACE_FRAMED_SCREENSHOT", "FACE_NOT_FRAMED", subject=name, face_distance=r.get("face_distance"), screenshot=path)
    def hurt(s, h0): return _num(h := dh(s)) and h < h0 - 0.01
    def damage_probe(tries, act, timeout):
        heal()
        h0 = dh(before := state())
        _must_rt(_num(h0) and h0 > 1.0, "DUMMY_HEALTH_UNVERIFIED")
        return (before, h0, *engage(tries, act, lambda s: dd(s) or hurt(s, h0), timeout, DUMMY_MELEE_REACH))
    def shot_angle(label, *, extra=False):
        n = 1 + cnt_veq(result["frames"], "label", label)
        if extra and n < 2: return
        with pause():
            if extra: ask0("yaw_step")
            return frame(label, label if n == 1 else f"{label}-{n}")
    def _run_row(name):
        nonlocal dummy
        if name == "spot": return at_spot()
        if name == "dummy_spawn":
            with pause():
                r, ok = spw(spawn_ready)
                dummy = ok
                return verdict(ok, "DUMMY_SPAWNED_AI_HELD", "DUMMY_NOT_READY",
                               **pick_g(r, _QT101), factions_isolated=r.get("dummy_factions_ok"))
        if name == "shout_arm":
            with pause():
                for _ in range(3):
                    quiet()
                    r, ok = wait_f("shout_equipped", 4.0, command="shout", must_ok=False)
                    if ok or not _T(r, "in_combat"): break
            return verdict(ok, "SHOUT_UNLOCKED_AND_EQUIPPED", "SHOUT_NOT_EQUIPPED")
        if name == "light_attack":
            recenter_spot()
            if _T(state(), "shield_worn"):
                equip("combat_weapon_2h", lambda s: gin(s, "right_weapon_type", WEAPON_TWO_HANDED))
                ensure_drawn()
            eq1h()
            ensure_drawn()
            samples = []
            steps = []
            for retry in _QT4:
                if retry:
                    recenter_spot()
                    hold_dummy(DUMMY_MELEE_REACH)
                    steps.clear()
                _, h0, r, _ = damage_probe(
                    4, lambda: (steps and sender.key("W", min(180, 60 + 40 * len(steps))), steps.append(1), samples.extend(swing())), 1.8,
                )
                if dropped := hurt(r, h0): break
            return verdict(dropped, "LIGHT_ATTACK_TARGET_HEALTH_DROPPED", "LIGHT_ATTACK_NO_HEALTH_DROP",
                           health_before=h0, health_after=dh(r), attack_states=samples, dummy_distance=r.get("dummy_distance"))
        if name == "power_attack":
            recenter_spot()
            for retry in _QT102:
                if retry:
                    recenter_spot()
                    hold_dummy(DUMMY_MELEE_REACH)
                before, h0, r, landed = damage_probe(
                    3, lambda: sender.button("left", 1400, during=lambda: (state(), shot_angle("midswing")), first_ms=500), 3.0,
                )
                if landed: break
            if landed: shot_angle("midswing", extra=True)
            return verdict(landed, "POWER_ATTACK_TARGET_STAGGERED_OR_HIT", "POWER_ATTACK_NO_STAGGER",
                           dummy_staggered=r.get("dummy_staggered"), health_before=h0, health_after=dh(r),
                           stagger_events=gnum(r, "dummy_stagger_events") - gnum(before, "dummy_stagger_events"))
        if name == "tdm_lock_on":
            settle_input()
            heal()
            ask("combat_engage")
            locked = False
            released = None
            btn = ck("tdm_lock_on", "button")
            sig = "graph variable TDM_TargetLock on the player"
            for attempt in range(2):
                if attempt: hold_dummy()
                if not _T(first := settle_input(), "tdm_lock_known"): return _unverified("TDM_GRAPH_VARIABLE_UNREADABLE", signal=sig)
                if _T(first, "tdm_target_lock"):
                    sender.button(btn, 80)
                    wait_f("tdm_target_lock", 2.0, False)
                sender.button(btn, 80)
                if locked := wait_f("tdm_target_lock", 4.0)[1]:
                    sender.button(btn, 80)
                    released = wait_f("tdm_target_lock", 2.0, False)[1]
                    break
            return verdict(locked, "TDM_LOCK_ON_GRAPH_VARIABLE_TRUE", "TDM_LOCK_ON_NOT_OBSERVED", signal=sig, released=released)
        if name == "tk_dodge":
            for attempt in range(3):
                if attempt:
                    sleep(0.5)
                    ensure_drawn()
                before = settle_input()
                st0 = before.get("stamina_current")
                ev0 = gnum(before, "tk_dodge_events")
                pos0 = gg(before, 'pos_x pos_y')
                accepted = _T((sent := ask0("combat_dodge")), "ok") and geq(sent, "dodge_notify", 1)
                dodg = False
                mst = st0
                mvd = 0.0
                def watch(r):
                    nonlocal dodg, mst, mvd
                    dodg |= _T(r, "tk_dodging")
                    if _num(st := r.get("stamina_current")): mst = min(mst, st)
                    x, y = gg(r, 'pos_x pos_y')
                    if allm(_num, (*pos0, x, y)): mvd = max(mvd, math.hypot(x - pos0[0], y - pos0[1]))
                watch(sent)
                r, ev = until(lambda s: watch(s) or gnum(s, "tk_dodge_events") > ev0 or _T(s, "tk_dodging") or dodg, 2.0)
                anim = bool(ev or dodg)
                drop = bool(_num(st0) and _num(mst) and mst < st0 - 0.5)
                if accepted and anim: break
            return verdict(
                accepted and anim, "TK_DODGE_EVENT_ACCEPTED_AND_ANIMATION",
                "TK_DODGE_EVENT_REFUSED" if not accepted else "TK_DODGE_ANIMATION_NOT_OBSERVED",
                **mk('event_accepted animation_observed moved_units graph_events stamina_before stamina_min stamina_dropped last_graph_event',
                     accepted, anim, r1(mvd), gnum(r, "tk_dodge_events") - ev0, st0, mst, drop, r.get("last_graph_event")),
            )
        if name == "shout_cast":
            _must_rt(_T(state(), "shout_equipped"), "NATIVE_SHOUT_NOT_EQUIPPED")
            until(lambda s: not _T(s, "tk_dodging"), 2.5)
            recenter_spot()
            heal()
            ev0 = gnum(before := state(), "dummy_stagger_events")
            cd0 = before.get("shout_recovery")
            def cast_of(s): return _num(v := s.get("shout_recovery")) and v > 0.0
            def stag_of(s): return any(_T(s, k) for k in _QT3) or gnum(s, "dummy_stagger_events") > ev0
            r, ev = engage(3, lambda: sender.key(ck("shout"), 1200, during=lambda: (state(), shot_angle("shout"))),
                           lambda s: cast_of(s) or stag_of(s), 1.5)
            shot_angle("shout", extra=True)
            return verdict(ev, "SHOUT_CAST_EVIDENCE_COOLDOWN_OR_STAGGER", "SHOUT_NOT_CAST_NO_EVIDENCE",
                           cooldown_before=cd0, cooldown_after=r.get("shout_recovery"), cooldown_set=bool(cast_of(r)), target_staggered=bool(stag_of(r)))
        if name == "kill":
            eq1h()
            ensure_drawn()
            heal()
            km0 = gnum(ask("combat_killmove_prep"), "killmove_events")
            km_shot = None
            km_seen = False
            def check_km(s):
                nonlocal km_shot, km_seen
                if not (_T(s, "player_in_killmove") or gnum(s, "killmove_events") > km0): return
                km_seen = True
                if km_shot: return
                if (rem := max(0.0, KILLMOVE_CAPTURE_DELAY_S - (age / 1000.0 if _num((age := s.get("killmove_age_ms"))) and age >= 0 else 0.0))) > 0:
                    sleep(rem)
                km_shot = frame("killmove")
            def ksw(i): return swing(*_QT104 if i % 2 == 0 else _QT105, on_tick=check_km)
            def after_km(s, cond): return (check_km(s), cond and not _T(s, "player_in_killmove"))[1]
            def killed(s): return after_km(s, dd(s))
            def engage_dead(): return (ask0("combat_engage"), until(killed, 4.0))[1]
            try:
                ref = r = low = None
                swings = 0
                samples = []
                stuck = False
                for _ in range(KILL_SWINGS * 3):
                    if swings == KILL_SWINGS or (swings and killed(r := state())): break
                    if dd(held := hold_dummy(DUMMY_MELEE_REACH, allow_dead=bool(swings))):
                        check_km(held)
                        r = engage_dead()[0] if _T(held, "player_in_killmove") else held
                        break
                    settle_input()
                    for _ in range(3):
                        if _T(low := ask0("combat_hp1"), "ok") and _num(lh := dh(low)) and lh <= DUMMY_ONE_HEALTH_MAX: break
                    else: return _unverified("DUMMY_ONE_HEALTH_UNVERIFIED", health_after=dh(low))
                    if not (ref := ref or held.get("dummy_ref")): return _unverified("DUMMY_REF_UNVERIFIED")
                    if gne(held, "dummy_ref", ref) or gne(low, "dummy_ref", ref):
                        return verdict(False, "", "DUMMY_ACTOR_CHANGED", dummy_ref=ref, dummy_ref_now=low.get("dummy_ref"))
                    if not (_num(ld := low.get("dummy_distance")) and ld <= DUMMY_MELEE_REACH): continue
                    samples = ksw(swings)
                    swings += 1
                    r, dead = until(killed, 3.5)
                    if not dead:
                        r, _ = until(lambda s: after_km(s, dd(s) or (geq(s, "attack_state", 0) and _T(s, "third_person"))), 8.0)
                        dead = dd(r)
                    if not dead: r, dead = engage_dead()
                    if dead: break
                    if _num(rh := dh(r)) and rh > 0:
                        stuck = True
                        break
                if stuck:
                    heal(fresh=True)
                    if not (ref := state().get("dummy_ref")): return _unverified("DUMMY_REF_UNVERIFIED")
                    for hit in range(KILL_DAMAGE_SWINGS):
                        h0 = dh(state())
                        r, _ = engage(1, lambda h=hit: ksw(h), lambda s: after_km(s, dd(s) or hurt(s, h0)), 3.0)
                        swings += 1
                        if dd(r) or (_num(rh := dh(r)) and rh <= 0): break
                    if not dd(r): r, _ = engage_dead()
                rr = r or {}
                same = r is not None and geq(rr, "dummy_ref", ref)
                dead = r is not None and dd(rr)
                return verdict(
                    dead and same, "DUMMY_KILLED_SAME_ACTOR", "DUMMY_ACTOR_CHANGED" if dead else "DUMMY_NOT_DEAD",
                    **pick_g(rr, _QT2), **mk('dummy_ref health_start health_after swings attack_states fresh_dummy killmove_observed killmove_screenshot',
                                             ref, dh(low) if low else None, dh(rr), swings, samples, stuck, km_seen, km_shot),
                )
            finally: _try_or(lambda: req("combat_killmove_restore"), None, Exception)
        if name == "dummy_removed":
            with pause():
                settle_input()
                sleep(0.35)
                ask("combat_remove")
                _, gone = wait_f("dummy_present", 4.0, False)
                dummy = False
                return verdict(gone, "DUMMY_REMOVED", "DUMMY_STILL_PRESENT")
        if name == "mount_dismount":
            _must_rt(any((until(lambda s: geq(s, "attack_state", 0) and gfl(s, "staggered"), 3.0), veq(at_spot(), "status", "PASS"))[1] for _ in range(3)),
                     "QA_SPOT_UNVERIFIED")
            last_z = []
            def landed(s):
                z = s.get("pos_z")
                still = bool(last_z) and _num(z) and abs(z - last_z[-1]) < 0.5
                last_z.append(z)
                return still
            until(landed, 4.0, interval=0.3)
            mounted = False
            if gfl(pre := quiet(), "sitting") and _T(pre, "weapon_drawn"):
                settle_input()
                sender.key(ck("ready_weapon"))
                wdr(2.5, False)
            for placement in range(2):
                with pause():
                    if placement:
                        ask("combat_remove")
                        wait_f("horse_present", 4.0, False)
                    ask("combat_horse")
                    if nv(until(lambda s: _T(s, "horse_present", "horse_loaded"), FACE_LOADED_WAIT_S, command="combat_horse", interval=0.3), 1):
                        return _unverified("HORSE_NOT_LOADED")
                for _ in range(2 if placement else 1):
                    if _T(ask0("combat_mount"), "ok"):
                        sleep(0.5)
                        frame("mounting")
                        if mounted := wait_f("mounted", 2.2)[1]: break
                    else: sleep(0.25)
                if mounted: break
            tpose_path = None
            if mounted:
                until(lambda s: not gfl(s, "sitting"), 2.5)
                sleep(0.8)
                tpose_path = frame("mounted")
                if callable(ga(sender, "mouse")):
                    for n in _QT106:
                        sender.mouse(900, 0)
                        sleep(0.25)
                        frame("mounted", f"mounted-{n}")
            dismounted = False
            for n in range(5 if mounted else 0):
                if gfl(quiet(), "mounted"):
                    dismounted = True
                    break
                if n:
                    if n == 3 and callable(ga(sender, "mouse")): sender.mouse(900, 0)
                    if n == 4:
                        sender.key("Space", 150)
                        sleep(0.9)
                    sender.key("S" if n == 2 else "W", 850 if n == 3 else 750)
                    sleep(0.45)
                settle_input()
                sender.key(ck("activate"), 360 if n else 120)
                if wait_f("mounted", 3.5, False)[1]:
                    dismounted = True
                    break
            with pause():
                ask("combat_remove")
                _, gone = wait_f("horse_present", 4.0, False)
            return verdict(bool(mounted and dismounted and gone), 'MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED',
                    'MOUNT_NOT_OBSERVED' if not mounted else 'DISMOUNT_NOT_OBSERVED' if not dismounted else 'HORSE_STILL_PRESENT', mounted=mounted,
                    dismounted=dismounted, horse_removed=gone, screenshot=tpose_path)
        if name == "face_dummy": return face("dummy", "face_dummy") if dummy else _unverified("SKIPPED_NO_DUMMY")
        if name.startswith("face_"): return face(name[5:], name)
        cmd, ok_code, bad_code = _WEAPONS[name]
        pred = (lambda s: gin(s, "right_weapon_type", WEAPON_TWO_HANDED)) if name == "two_handed" else flag("right_empty")
        heal()
        settle_input()
        r = equip(cmd, pred)
        try: ensure_drawn()
        except RuntimeError as exc:
            if cmd != "combat_weapon_unarmed" or str(exc) != "WEAPON_NOT_DRAWN": raise
            eq1h()
            ensure_drawn()
            r = equip(cmd, pred)
            ensure_drawn()
        samples = []
        after = r
        ev0 = 0
        ev = swung = False
        for attempt in range(3):
            if attempt:
                sleep(0.35)
                ensure_drawn()
            ev0 = gnum(settle_input(), "attack_events")
            samples.extend(cur := swing())
            after, ev = until(lambda s: gnum(s, "attack_events") > ev0, 1.5)
            if swung := any(is_int(v) and v > 0 for v in cur) or gnum(after, "attack_events") - ev0 >= 2: break
        return verdict(swung, ok_code, bad_code, weapon_type=r.get("right_weapon_type"), attack_states=samples,
                       **pick_g(after, _QT103), attack_event_seen=bool(ev), attack_events=(ev0, gnum(after, "attack_events")))
    try:
        for name in _ROW_ORDER:
            vapp(result, "groups", (row := {"name": name, "status": "UNVERIFIED", "reason": "NOT_RUN"}))
            t0 = clock()
            fatal = False
            for attempt in range(2):
                try:
                    if name in _NEED_DUMMY: _must_rt(dummy, "SKIPPED_NO_DUMMY")
                    row.update(_run_row(name))
                    if attempt: row["native_retry"] = True
                    break
                except CombatBudgetError as exc:
                    row.update(_unverified(str(exc)))
                    fatal = True
                    break
                except Exception as exc:
                    em = str(exc)
                    if attempt == 0 and em == "NATIVE_REPLY_TIMEOUT" and _try_or(lambda: is_dict(req("state", timeout=10.0)), False, Exception):
                        continue
                    row.update(_unverified(f"{ename(exc)}:{em[:90]}"))
                    fatal = em in FATAL_REASONS
                    break
            row["elapsed_s"] = g_sec(clock, t0)
            if stuck := result.pop("draw_stuck", None): upd_k(row, "draw_stuck draw_recovered", stuck, veq(row, "status", "PASS"))
            if fatal: raise _CombatStop
            if name in REPORT_ONLY_ROWS: row["report_only"] = True
    except _CombatStop: pass
    finally:
        cleanup = {}
        def do_cleanup():
            for c in _CLEANUP_CMDS:
                if c in cleanup: continue
                try:
                    r = req(c)
                    if c == "combat_remove" and is_dict(r) and _T(r, "mounted"):
                        sender.key(ck("activate"), 360)
                        cleanup["dismount"] = any((sleep(0.3), gfl(req("state"), "mounted"))[1] for _ in range(12))
                        r = req(c)
                    cleanup[c] = is_dict(r) and _T(r, "ok")
                except Exception as exc: cleanup[c] = ename(exc)
        try:
            with pause(): do_cleanup()
        except Exception: do_cleanup()
        upd_k(result, 'cleanup elapsed_s', cleanup, g_sec(clock, started))
        add_up(result)
    return result
def _frame_verdict(path, question, choices, expected, judge, profile_dir):
    if not path: return _unverified("SCREENSHOT_MISSING")
    return out if is_dict((out := _try_or( lambda: judge(path, question, choices, expected, profile_dir=profile_dir), None, Exception,
            lambda exc: _unverified("JUDGE_" + ename(exc)), ))) else _unverified("JUDGE_BAD_RESULT")
def _shots(path): return path if is_seq(path) else [path]
def _clear_verdict(*args):
    return {**out, 'status': "UNVERIFIED", 'reason': "NOT_IN_VIEW"} if g2((out := _frame_verdict(*args)), "answer", "choice") == "unclear" else out
def judge_face(path, judge, profile_dir=None):
    first = None
    for one in _shots(path):
        if geq(out := _clear_verdict(one, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir), "status", "PASS"): return out
        first = first or out
    return first or _frame_verdict(None, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)
def judge_face_detail(path, judge, profile_dir=None):
    return {**_clear_verdict(_shots(path)[0], FACE_DETAIL_QUESTION, FACE_DETAIL_CHOICES, "ok", judge, profile_dir), 'report_only': True}
def judge_tpose(path, judge, profile_dir=None, label=""):
    outs = []
    ask = (*POSES.get(label, (TPOSE_QUESTION, TPOSE_CHOICES)), "normal", judge, profile_dir)
    for one in _shots(path) or [None]:
        outs.append(_clear_verdict(one, *ask))
        if label != "mounted" and gne(outs[-1], "status", "UNVERIFIED"): break
    return min(outs, key=lambda o: _QT0.index(o["status"]) if gin(o, "status", _QT0) else 2)
def tpose_frames(frames):
    groups = {}
    for i in frames or ():
        if gin(i, "label", _TPOSE_LABELS): push(groups, i["label"], i["path"])
    return {k: v if lgt(v, 1) else v[0] for k, v in groups.items()}
def face_fix_check(profile_dir):
    if ndict(scan := read_json_or(Path(profile_dir, "modops-skse-scan.json"), encoding="utf-8")):
        return _unverified("SKSE_SCAN_MISSING", dll=FACE_FIX_DLL)
    for item in gseq(scan, "dlls"):
        if is_dict(item) and gs_o(item, "dll").lower() == FACE_FIX_DLL:
            return {"status": "PASS" if (eff := _T(item, "effective")) else "FAIL", "reason": "FACE_FIX_DLL_EFFECTIVE" if eff else "FACE_FIX_DLL_NOT_EFFECTIVE",
                    **pick_g(item, _QT107), "effective": eff, "log_status": g2(item, "log_evidence", "status")}
    return {"status": "FAIL", "reason": "FACE_FIX_DLL_MISSING", "dll": FACE_FIX_DLL}
def nvidia_smi_used_mib(run=subprocess.run):
    try:
        vals = [int(ln.strip()) for ln in out.stdout.splitlines() if ln.strip().isdigit()] if (out := run(_NVIDIA_CMD, capture_output=True, text=True,
                timeout=10)).returncode == 0 else []
        return max(vals) if vals else None
    except Exception: return
def dxgi_used_mib():
    try:
        import modops_hardware as hw
        return int(used >> 20) if (used :=
                hw.pdh_dedicated_vram_bytes(hw.select_primary_gpu(hw.probe_dxgi_adapters()).get("luid"))) is not None else None
    except Exception: return
def gpu_vram_used_mib(run=subprocess.run):
    return v if (v := nvidia_smi_used_mib(run) if run is not subprocess.run else dxgi_used_mib()) is not None else (
        dxgi_used_mib() if run is not subprocess.run else nvidia_smi_used_mib(run)
    )
class VramMonitor:
    def __init__(self, query=gpu_vram_used_mib, *, interval_s=3.0, sleep=time.sleep):
        upd_k(self.__dict__, 'query interval_s sleep baseline_mib peak_mib _thread samples _stop',
              query, interval_s, sleep, None, None, None, 0, threading.Event())
    def take_baseline(self):
        self.baseline_mib = self.query()
        return self.baseline_mib
    def sample(self):
        if (val := self.query()) is not None:
            self.samples += 1
            self.peak_mib = val if self.peak_mib is None else max(self.peak_mib, val)
        return val
    def start(self):
        if self._thread is not None: return
        self._stop.clear()
        def loop():
            while not self._stop.is_set():
                self.sample()
                self._stop.wait(self.interval_s)
        self._thread = threading.Thread(target=loop, name="vram-monitor", daemon=True)
        self._thread.start()
    def stop(self):
        if self._thread is not None:
            self._stop.set()
            self._thread.join(timeout=5)
            self._thread = None
            self.sample()
def native_perf(reply):
    return {k[5:]: reply[k] for k in _PERF_KEYS} if is_dict(reply) and _T(reply, "ok") and all(_num(reply.get(k)) for k in _PERF_KEYS) else None
def perf_floors(fg): return (PERF_FG_MEDIAN_FPS_MIN, PERF_FG_P1_LOW_FPS_MIN) if fg is True else (PERF_MEDIAN_FPS_MIN, PERF_P1_LOW_FPS_MIN)
def _frame_failure(frames, median, fg, *, avg=None):
    mmin, lmin = perf_floors(fg)
    if median < mmin: return f"PERF_MEDIAN_FPS_BELOW_{int(mmin)}"
    return None if _num((avg := (avg if _num(avg) else frames.get('avg_fps')))) and avg > mmin else f'PERF_P1_LOW_FPS_BELOW_{int(lmin)}' if vlt(frames,
            'p1_low_fps', lmin) else 'PERF_HITCH_ABOVE_%sMS' % int(PERF_HITCH_MAX_MS) if vgt(frames, 'max_frame_ms',
            PERF_HITCH_MAX_MS) else f'PERF_MEDIAN_FPS_BELOW_{int(mmin)}' if _num(avg) and avg < mmin else None
def _spike_exempt(frames, failure, fg):
    return not failure and (vlt(frames, "p1_low_fps", perf_floors(fg)[1]) or vgt(frames, "max_frame_ms", PERF_HITCH_MAX_MS))
def evaluate_perf(frames, monitor, active=None, frame_generation=None, *, vram_total_mib=None):
    mmin, lmin = perf_floors(frame_generation)
    vram_cap = max(4096, min(PERF_VRAM_DELTA_MAX_MIB, int(vram_total_mib * 0.85))) if _num(vram_total_mib) and vram_total_mib > 0 else PERF_VRAM_DELTA_MAX_MIB
    out = _unverified(
        "PERF_NOT_RUN", target_seconds=PERF_SECONDS_TARGET, frame_generation=frame_generation,
        gates=mk('median_fps_min p1_low_fps_min max_frame_ms vram_delta_max_mib', mmin, lmin, PERF_HITCH_MAX_MS, vram_cap),
    )
    if frames is None or ng(frames, "frames"): return {**out, 'reason': "PERF_SAMPLE_UNAVAILABLE"}
    peak = monitor.peak_mib
    delta = (peak - base) if (base := monitor.baseline_mib) is not None and peak is not None else None
    upd_k(out, 'frame_time vram', dict(frames), mk('baseline_mib peak_mib samples delta_mib', base, peak, monitor.samples, delta))
    if g0(frames, "seconds") < PERF_MIN_SECONDS: return {**out, 'reason': "PERF_SAMPLE_TOO_SHORT"}
    median = frames["median_fps"]
    avg = frames.get("avg_fps")
    if og(active, "frames"):
        if _num(a := active.get("avg_fps")): avg = min(avg, a) if _num(avg) else a
        if _num(m := active.get("median_fps")):
            out["median_fps_active"] = m
            median = min(median, m)
    out["median_fps_gated"] = median
    if _num(avg): out["avg_fps_gated"] = avg
    if _spike_exempt(frames, (failure := _frame_failure(frames, median, frame_generation, avg=avg)), frame_generation): out["spike_exempted"] = True
    if failure: upd_k(out, 'status reason', "FAIL", failure)
    elif delta is None: out["reason"] = "PERF_VRAM_UNAVAILABLE"
    elif delta >= vram_cap:
        upd_k(out, 'status reason', "FAIL", "PERF_VRAM_DELTA_ABOVE_27GB" if vram_cap == PERF_VRAM_DELTA_MAX_MIB
                else ('PERF_VRAM_DELTA_ABOVE_%sMIB' % vram_cap))
    else: upd_k(out, 'status reason', "PASS", "PERF_GATES_MET")
    return out
def evaluate_vista_perf(frames, locked, frame_generation=None):
    out = _unverified("PERF_VISTA_NOT_RUN", frame_generation=frame_generation)
    if ndict(locked) or not _T(locked, "ok", "vista_locked"): return {**out, 'reason': "PERF_VISTA_LOCK_UNCONFIRMED"}
    upd_k(out, 'weather game_hour', locked.get('vista_weather'), locked.get('vista_hour'))
    if frames is None or ng(frames, "frames"): return {**out, 'reason': "PERF_VISTA_SAMPLE_UNAVAILABLE"}
    out["frame_time"] = dict(frames)
    if g0(frames, "seconds") < PERF_VISTA_MIN_SECONDS: return {**out, 'reason': "PERF_VISTA_SAMPLE_TOO_SHORT"}
    if _spike_exempt(frames, (failure := _frame_failure(frames, frames["median_fps"], frame_generation)), frame_generation): out["spike_exempted"] = True
    upd_k(out, 'status reason', 'FAIL' if failure else 'PASS', failure.replace('PERF_', 'PERF_VISTA_', 1) if failure else 'PERF_VISTA_GATES_MET')
    return out
def merge_vista(perf, vista):
    perf["vista"] = vista
    if geq(perf, "status", "PASS") and gne(vista, "status", "PASS"): upd_k(perf, 'status reason', vista['status'], vista['reason'])
    return perf
def add_up(result):
    failed = [r for r in result["groups"] if vne(r, "status", "PASS") and ng(r, "report_only")]
    result["rows"] = {r["name"]: r["status"] for r in result["groups"]}
    if nv(result, "groups"): result.update(_unverified("NOT_STARTED"))
    elif failed: result.update(_unverified('COMBAT_ROW_{}_{}'.format(sub2(failed, 0, 'name').upper(), vget(failed, 0, 'reason'))))
    else:
        upd_k(result, 'status reason', 'PASS',
                'COMBAT_PASS_EXCEPT_REPORT_ONLY_' + '_'.join(open_rows).upper() if (open_rows := [r['name'] for r in result['groups'] if vne(r, 'status',
                'PASS')]) else 'ALL_COMBAT_ROWS_NATIVE_PASS')
def face_dark_ratio(png_path, head_xy, neck_xy):
    w, h, bpp, rows = __import__("modops_uiqa")._decode_png_rgb(Path(png_path), min_w=1, min_h=1)
    if not rows: return
    def _sm(pt):
        cx, cy = (min(l - 1, max(0, int(v * (l - 1)) if isinstance(v, float) and 0 <= v <= 1 else int(v))) for v, l in zip(pt, (w, h)))
        pts = [rows[y][x * bpp:x * bpp + 3] for y in range(max(0, cy - 2), min(h, cy + 3)) for x in range(max(0, cx - 2), min(w, cx + 3))]
        rgb = [((v / 255 + 0.055) / 1.055) ** 2.4 if v > 10.31475 else v / 3294.6 for v in (sum(c) / len(pts) for c in zip(*pts))]
        fx, fy, fz = (t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
                      for t in (sum(a * b for a, b in zip(rgb, rw)) for rw in (
                          (0.43395, 0.37621, 0.18984), (0.21267, 0.71515, 0.07218), (0.01776, 0.10947, 0.87277))))
        return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)
    de = math.dist((hl := _sm(head_xy)), (nl := _sm(neck_xy)))
    return mk('dark_face delta_e luma_ratio head_l neck_l', (rat := hl[0] / max(nl[0], 1.0)) < 0.55 or (de >= 22 and vlt(hl, 0, nl[0] - 18)), r2(de),
            r2(rat), r2(hl[0]), r2(nl[0]))
def world_gate(res, *, combat_vision=None):
    combat, perf, fix = gg(res, 'combat_qa perf face_discoloration_fix')
    vision = combat_vision if is_dict(combat_vision) else gmap(res, "combat_vision")
    reasons = ([*(("COMBAT_QA_" + str(og(combat, "reason") or "MISSING"),) * (ndict(combat) or gne(combat, "status", "PASS"))),
                *(("PERF_MISSING",) if ndict(perf) else (str(gor(perf, "reason", "PERF_MISSING")),) if gne(perf, "status", "PASS") else ()),
                *(("FACE_FIX_" + str(og(fix, "reason") or "MISSING"),) * (ndict(fix) or gne(fix, "status", "PASS"))),
                *('COMBAT_{}_DETECTED_{}'.format((g2(v, 'answer', 'choice') or 't_pose').upper(), k[6:].upper())
                  for k, v in vision.items() if k.startswith("tpose-") and geq(v or {}, "status", "FAIL"))])
    if (f_rows := [v for k, v in vision.items() if k.startswith("face-") and is_dict(v)]) and all(
            geq(v, "reason", "NOT_IN_VIEW") or g2(v, "answer", "choice") == "not_in_view" for v in f_rows):
        reasons.append("FACE_ALL_NOT_IN_VIEW")
    return ";".join(reasons) or None
