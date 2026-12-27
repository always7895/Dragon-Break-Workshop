"""VERIFY combat group, face close-ups, frame-time gate and the Face Discoloration Fix check."""
import contextlib, math, subprocess, threading, time
from pathlib import Path
from modops_shared import _unverified, read_json, read_json_or
from modops_worldqa import _qa_step_guard, _try_or
_CT = read_json(Path(__file__).resolve().parents[1] / "config" / "qa-tables.json")["combat_qa"]
globals().update(_CT["consts"])
globals().update({k: tuple(v) for k, v in _CT["tuples"].items()})
globals().update({k: frozenset(v) for k, v in _CT["frozensets"].items()})
globals().update({"_" + k.upper(): tuple(v) if isinstance(v, list) else v for k, v in _CT["meta"].items()})
POSES = {k: (q, {**TPOSE_CHOICES, **ec}) for k, (q, ec) in _CT["poses"].items()}
_NEED_DUMMY = frozenset(("light_attack", "power_attack", "tdm_lock_on", "shout_cast", "two_handed", "unarmed", "kill"))
class _CombatStop(Exception): pass
class CombatBudgetError(RuntimeError): pass
def _num(v): return type(v) in (int, float) and math.isfinite(v)
def flag(name, want=True): return lambda s: s.get(name) is want
def _T(s, *ks): return all(s.get(k) is True for k in ks)
def _F(s, k): return s.get(k) is False
def _N(s, k): return s.get(k) or 0
def _must_rt(ok, code):
    if not ok: raise RuntimeError(code)
def _pick(d, ks): return {k: d.get(k) for k in ks}
def run_combat(sender, native, capture, *, health_check, window_state, clock=time.monotonic,
               sleep=time.sleep, budget_s=COMBAT_BUDGET_S, perf_pause=None):
    from modops_worldqa import qa_at_spot, qa_input_ready
    started, pause, ctx = clock(), perf_pause or contextlib.nullcontext, {"dummy": False}
    result = _unverified("NOT_STARTED", groups=[], budget_s=budget_s, keys=COMBAT_KEYS, frames=[], faces=[])
    checked = lambda: _qa_step_guard(
        sender, started, budget_s, FOCUS_WAIT_S, health_check, window_state, clock, sleep,
        lambda: CombatBudgetError("COMBAT_ACTION_BUDGET"),
    )
    verdict = lambda ok, g, b, **kw: dict(kw, status="PASS" if ok else "FAIL", reason=g if ok else b)
    req = lambda c, **kw: native.request(c, guard=sender.guard, **kw)
    def ask(cmd, *, must_ok=True):
        checked()
        r = req(cmd)
        _must_rt(isinstance(r, dict) and _T(r, "ready"), "NATIVE_STATE_UNVERIFIED")
        _must_rt(_T(r, "protected"), "QA_PROTECTION_LOST")
        _must_rt(not must_ok or _T(r, "ok"), f"NATIVE_{cmd.upper()}_REFUSED")
        if calmed := r.get("ambient_aggressors"): result["ambient_aggressors"] = calmed
        return r
    ask0 = lambda c: ask(c, must_ok=False)
    state = lambda: ask("state")
    quiet = lambda: ask0("combat_quiet") if _T(r := state(), "in_combat") else r
    def until(pred, timeout, *, command="state", interval=0.15, must_ok=True):
        end = min(started + budget_s, clock() + timeout)
        while True:
            r = ask(command, must_ok=must_ok)
            if pred(r): return r, True
            if clock() >= end: return r, False
            sleep(interval)
    wait_f = lambda k, t, w=True, **kw: until(flag(k, w), t, **kw)
    def settle_input():
        r, ok = until(qa_input_ready, 6.0)
        if not ok:
            sleep(0.5)
            r, ok = until(qa_input_ready, 3.0)
        _must_rt(ok, "PLAYER_NOT_READY_FOR_INPUT")
        return r
    def ensure_drawn():
        if (d := wait_f("weapon_drawn", 2.5))[1]: return d[0]
        for _ in range(3):
            if _T(r := state(), "weapon_drawn"): return r
            _must_rt(wait_f("ready_weapon_input_enabled", 3.5)[1], "READY_WEAPON_PERMISSION_UNVERIFIED")
            settle_input()
            sender.key(COMBAT_KEYS["ready_weapon"]["key"])
            if (d := wait_f("weapon_drawn", 5.0))[1]: return d[0]
        c = quiet().get("in_combat")
        for _ in range(2 if c is True else 0):
            sleep(0.4)
            if (c := quiet().get("in_combat")) is False: break
        if c is False and _T(ask0("draw"), "ok") and (d := wait_f("weapon_drawn", 2.5))[1]: return d[0]
        result.setdefault("draw_stuck", []).append(_pick(state(), _DRAW_STUCK_KEYS))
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
    def swing(hold_ms=300, first_ms=120, on_tick=None):
        out = []
        sender.button("left", hold_ms, during=lambda: (out.append((s := state()).get("attack_state")), on_tick and on_tick(s)), first_ms=first_ms)
        return out
    def spawn_ready(s, far=DUMMY_REACH[1]):
        return _T(s, *_SPAWN_FLAGS) and _num(d := s.get("dummy_distance")) and DUMMY_REACH[0] <= d <= far and _F(s, "dummy_dead")
    def heal(fresh=False):
        if not fresh and _T(ask0("combat_heal"), "ok"): return
        with pause():
            settle_input()
            sleep(0.35)
            ask("combat_remove")
            _must_rt(until(spawn_ready, FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)[1], "DUMMY_RESPAWN_UNVERIFIED")
        ask("combat_heal")
    def hold_dummy(far=DUMMY_REACH[1], allow_dead=False):
        if not allow_dead and _T(state(), "dummy_dead"): heal(fresh=True)
        for _ in range(3):
            ask("combat_engage")
            with pause():
                r, _ = until(lambda s: spawn_ready(s, far) or _T(s, "dummy_loaded", "dummy_ai_held"),
                             FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
            if spawn_ready(r, far) or (allow_dead and _T(r, "dummy_dead")): return r
            if not _T(r, "dummy_ai_held") and not _T(r, "dummy_dead"): break
            if not allow_dead: heal(fresh=True)
        raise RuntimeError("DUMMY_HOLD_UNVERIFIED")
    def frame(label, name=None):
        checked()
        shot = capture("combat-" + (name or label))
        if path := shot.get("path") if isinstance(shot, dict) else None: result["frames"].append({"label": label, "path": path})
        return path
    def at_spot():
        with pause():
            if not _T(r := ask0("spot"), "ok"):
                result.setdefault("spot_misses", []).append({"refused": True, **_pick(r, _SPOT_KEYS + _SPOT_REFUSED_EXTRA)})
                return verdict(False, "", "QA_SPOT_REFUSED")
            r, ok = until(qa_at_spot, 4.0)
            if not ok: result.setdefault("spot_misses", []).append(_pick(r, _SPOT_KEYS))
            return verdict(ok, "QA_SPOT_READ_BACK", "QA_SPOT_UNVERIFIED")
    def recenter_spot():
        if at_spot()["status"] != "PASS": at_spot()
        ask0("camera_frame")
    def engage(tries, act, pred, timeout, far=DUMMY_REACH[1]):
        res = (None, False)
        for _ in range(tries):
            hold_dummy(far)
            settle_input()
            act()
            if (res := until(pred, timeout))[1]: break
        return res
    def dummy_spawn():
        with pause():
            r, ok = until(spawn_ready, FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
            ctx["dummy"] = ok
            return verdict(ok, "DUMMY_SPAWNED_AI_HELD", "DUMMY_NOT_READY",
                           **_pick(r, ("dummy_distance", "dummy_health")), factions_isolated=r.get("dummy_factions_ok"))
    def shout_arm():
        with pause():
            for _ in range(3):
                quiet()
                r, ok = wait_f("shout_equipped", 4.0, command="shout", must_ok=False)
                if ok or not _T(r, "in_combat"): break
        return verdict(ok, "SHOUT_UNLOCKED_AND_EQUIPPED", "SHOUT_NOT_EQUIPPED")
    face_framed = lambda s: _T(s, *_FACE_FLAGS) and _F(s, "weapon_drawn") and _num(d := s.get("face_distance")) and 60.0 <= d <= 160.0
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
            path, after = paths[0] if paths else None, ask0(cmd) if ok else r
            still = bool(ok and face_framed(after))
            ask("face_end")
            _must_rt(wait_f("third_person", 3.0)[1], "FACE_CAMERA_NOT_RESTORED")
            ask0("camera_frame")
            if passed := bool(ok and still and path): result["faces"].append({"subject": name, "path": path, "paths": [p for p in paths if p]})
            return verdict(passed, "FACE_FRAMED_SCREENSHOT", "FACE_NOT_FRAMED", subject=name, face_distance=r.get("face_distance"), screenshot=path)
    hurt = lambda s, h0: _num(h := s.get("dummy_health")) and h < h0 - 0.01
    def damage_probe(tries, act, timeout):
        heal()
        h0 = (before := state()).get("dummy_health")
        _must_rt(_num(h0) and h0 > 1.0, "DUMMY_HEALTH_UNVERIFIED")
        return (before, h0, *engage(tries, act, lambda s: _T(s, "dummy_dead") or hurt(s, h0), timeout, DUMMY_MELEE_REACH))
    def shot_angle(label, *, extra=False):
        n = 1 + sum(f["label"] == label for f in result["frames"])
        if extra and n < 2: return None
        with pause():
            if extra: ask0("yaw_step")
            return frame(label, label if n == 1 else f"{label}-{n}")
    def light_attack():
        recenter_spot()
        if _T(state(), "shield_worn"):
            equip("combat_weapon_2h", lambda s: s.get("right_weapon_type") in WEAPON_TWO_HANDED)
            ensure_drawn()
        equip("combat_weapon_1h", flag("right_is_sword"))
        ensure_drawn()
        samples, steps = [], []
        def step():
            if steps: sender.key("W", min(180, 60 + 40 * len(steps)))
            steps.append(1)
            samples.extend(swing())
        for retry in (0, 1, 2):
            if retry:
                recenter_spot()
                hold_dummy(DUMMY_MELEE_REACH)
                steps.clear()
            _, h0, r, _ = damage_probe(4, step, 1.8)
            if dropped := hurt(r, h0): break
        return verdict(dropped, "LIGHT_ATTACK_TARGET_HEALTH_DROPPED", "LIGHT_ATTACK_NO_HEALTH_DROP",
                       health_before=h0, health_after=r.get("dummy_health"), attack_states=samples, dummy_distance=r.get("dummy_distance"))
    def power_attack():
        recenter_spot()
        for retry in (0, 1):
            if retry:
                recenter_spot()
                hold_dummy(DUMMY_MELEE_REACH)
            before, h0, r, landed = damage_probe(
                3, lambda: sender.button("left", 1400, during=lambda: (state(), shot_angle("midswing")), first_ms=500), 3.0,
            )
            if landed: break
        if landed: shot_angle("midswing", extra=True)
        return verdict(landed, "POWER_ATTACK_TARGET_STAGGERED_OR_HIT", "POWER_ATTACK_NO_STAGGER",
                       dummy_staggered=r.get("dummy_staggered"), health_before=h0, health_after=r.get("dummy_health"),
                       stagger_events=_N(r, "dummy_stagger_events") - _N(before, "dummy_stagger_events"))
    def tdm_lock_on():
        settle_input()
        heal()
        ask("combat_engage")
        locked, released, btn, sig = False, None, COMBAT_KEYS["tdm_lock_on"]["button"], "graph variable TDM_TargetLock on the player"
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
    def tk_dodge():
        for attempt in range(3):
            if attempt:
                sleep(0.5)
                ensure_drawn()
            before = settle_input()
            st0, ev0, pos0 = before.get("stamina_current"), _N(before, "tk_dodge_events"), (before.get("pos_x"), before.get("pos_y"))
            sent = ask0("combat_dodge")
            accepted, seen = _T(sent, "ok") and sent.get("dodge_notify") == 1, {"dodging": False, "min_stamina": st0, "moved": 0.0}
            def watch(r):
                seen["dodging"] |= _T(r, "tk_dodging")
                if _num(st := r.get("stamina_current")): seen["min_stamina"] = min(seen["min_stamina"], st)
                x, y = r.get("pos_x"), r.get("pos_y")
                if all(_num(v) for v in (*pos0, x, y)):
                    seen["moved"] = max(seen["moved"], math.hypot(x - pos0[0], y - pos0[1]))
            watch(sent)
            r, ev = until(lambda s: watch(s) or _N(s, "tk_dodge_events") > ev0 or _T(s, "tk_dodging") or seen["dodging"], 2.0)
            anim = bool(ev or seen["dodging"])
            drop = bool(_num(st0) and _num(seen["min_stamina"]) and seen["min_stamina"] < st0 - 0.5)
            if accepted and anim: break
        return verdict(
            accepted and anim, "TK_DODGE_EVENT_ACCEPTED_AND_ANIMATION",
            "TK_DODGE_EVENT_REFUSED" if not accepted else "TK_DODGE_ANIMATION_NOT_OBSERVED",
            event_accepted=accepted, animation_observed=anim, moved_units=round(seen["moved"], 1),
            graph_events=_N(r, "tk_dodge_events") - ev0, stamina_before=st0, stamina_min=seen["min_stamina"],
            stamina_dropped=drop, last_graph_event=r.get("last_graph_event"),
        )
    def shout_cast():
        _must_rt(_T(state(), "shout_equipped"), "NATIVE_SHOUT_NOT_EQUIPPED")
        until(lambda s: not _T(s, "tk_dodging"), 2.5)
        recenter_spot()
        heal()
        ev0, cd0 = _N(before := state(), "dummy_stagger_events"), before.get("shout_recovery")
        cast_of = lambda s: _num(v := s.get("shout_recovery")) and v > 0.0
        stag_of = lambda s: any(_T(s, k) for k in ("dummy_staggered", "dummy_ragdoll", "dummy_stagger_latched")) or _N(s, "dummy_stagger_events") > ev0
        r, ev = engage(3, lambda: sender.key(COMBAT_KEYS["shout"]["key"], 1200, during=lambda: (state(), shot_angle("shout"))),
                       lambda s: cast_of(s) or stag_of(s), 1.5)
        shot_angle("shout", extra=True)
        return verdict(ev, "SHOUT_CAST_EVIDENCE_COOLDOWN_OR_STAGGER", "SHOUT_NOT_CAST_NO_EVIDENCE",
                       cooldown_before=cd0, cooldown_after=r.get("shout_recovery"), cooldown_set=bool(cast_of(r)), target_staggered=bool(stag_of(r)))
    def weapon_row(cmd, pred, ok_code, bad_code):
        heal()
        settle_input()
        r = equip(cmd, pred)
        try: ensure_drawn()
        except RuntimeError as exc:
            if cmd != "combat_weapon_unarmed" or str(exc) != "WEAPON_NOT_DRAWN": raise
            equip("combat_weapon_1h", flag("right_is_sword"))
            ensure_drawn()
            r = equip(cmd, pred)
            ensure_drawn()
        samples, after, ev0, ev, swung = [], r, 0, False, False
        for attempt in range(3):
            if attempt:
                sleep(0.35)
                ensure_drawn()
            ev0 = _N(settle_input(), "attack_events")
            samples.extend(cur := swing())
            after, ev = until(lambda s: _N(s, "attack_events") > ev0, 1.5)
            if swung := any(type(v) is int and v > 0 for v in cur) or _N(after, "attack_events") - ev0 >= 2: break
        return verdict(swung, ok_code, bad_code, weapon_type=r.get("right_weapon_type"), attack_states=samples,
                       **_pick(after, ("right_empty", "weapon_drawn")), attack_event_seen=bool(ev), attack_events=(ev0, _N(after, "attack_events")))
    def kill():
        equip("combat_weapon_1h", flag("right_is_sword"))
        ensure_drawn()
        heal()
        km0, km_shot, km_seen = _N(ask("combat_killmove_prep"), "killmove_events"), [None], [False]
        def check_km(s):
            if not (_T(s, "player_in_killmove") or _N(s, "killmove_events") > km0): return
            km_seen[0] = True
            if km_shot[0]: return
            age = s.get("killmove_age_ms")
            if (rem := max(0.0, KILLMOVE_CAPTURE_DELAY_S - (age / 1000.0 if _num(age) and age >= 0 else 0.0))) > 0: sleep(rem)
            km_shot[0] = frame("killmove")
        ksw = lambda i: swing(*(300, 120) if i % 2 == 0 else (1400, 500), on_tick=check_km)
        after_km = lambda s, cond: (check_km(s), cond and not _T(s, "player_in_killmove"))[1]
        killed = lambda s: after_km(s, _T(s, "dummy_dead"))
        engage_dead = lambda: (ask0("combat_engage"), until(killed, 4.0))[1]
        try:
            ref = r = low = None
            swings, samples, stuck = 0, [], False
            for _ in range(KILL_SWINGS * 3):
                if swings == KILL_SWINGS or (swings and killed(r := state())): break
                if _T(held := hold_dummy(DUMMY_MELEE_REACH, allow_dead=bool(swings)), "dummy_dead"):
                    check_km(held)
                    r = engage_dead()[0] if _T(held, "player_in_killmove") else held
                    break
                settle_input()
                for _ in range(3):
                    if _T(low := ask0("combat_hp1"), "ok") and _num(lh := low.get("dummy_health")) and lh <= DUMMY_ONE_HEALTH_MAX: break
                else: return _unverified("DUMMY_ONE_HEALTH_UNVERIFIED", health_after=low.get("dummy_health"))
                if not (ref := ref or held.get("dummy_ref")): return _unverified("DUMMY_REF_UNVERIFIED")
                if held.get("dummy_ref") != ref or low.get("dummy_ref") != ref:
                    return verdict(False, "", "DUMMY_ACTOR_CHANGED", dummy_ref=ref, dummy_ref_now=low.get("dummy_ref"))
                if not (_num(ld := low.get("dummy_distance")) and ld <= DUMMY_MELEE_REACH): continue
                samples, swings = ksw(swings), swings + 1
                r, dead = until(killed, 3.5)
                if not dead:
                    r, _ = until(lambda s: after_km(s, _T(s, "dummy_dead") or (s.get("attack_state") == 0 and _T(s, "third_person"))), 8.0)
                    dead = _T(r, "dummy_dead")
                if not dead: r, dead = engage_dead()
                if dead: break
                if _num(rh := r.get("dummy_health")) and rh > 0:
                    stuck = True
                    break
            if stuck:
                heal(fresh=True)
                if not (ref := state().get("dummy_ref")): return _unverified("DUMMY_REF_UNVERIFIED")
                for hit in range(KILL_DAMAGE_SWINGS):
                    h0 = state().get("dummy_health")
                    r, _ = engage(1, lambda h=hit: ksw(h), lambda s: after_km(s, _T(s, "dummy_dead") or hurt(s, h0)), 3.0)
                    swings += 1
                    if _T(r, "dummy_dead") or (_num(rh := r.get("dummy_health")) and rh <= 0): break
                if not _T(r, "dummy_dead"): r, _ = engage_dead()
            rr = r or {}
            same, dead = r is not None and rr.get("dummy_ref") == ref, r is not None and _T(rr, "dummy_dead")
            return verdict(
                dead and same, "DUMMY_KILLED_SAME_ACTOR", "DUMMY_ACTOR_CHANGED" if dead else "DUMMY_NOT_DEAD",
                dummy_ref=ref, health_start=low.get("dummy_health") if low else None, health_after=rr.get("dummy_health"),
                **_pick(rr, ("dummy_dead", "dummy_distance", "attack_events")), swings=swings, attack_states=samples,
                fresh_dummy=stuck, killmove_observed=km_seen[0], killmove_screenshot=km_shot[0],
            )
        finally: _try_or(lambda: req("combat_killmove_restore"), None, Exception)
    def remove_dummy():
        with pause():
            settle_input()
            sleep(0.35)
            ask("combat_remove")
            _, gone = wait_f("dummy_present", 4.0, False)
            ctx["dummy"] = False
            return verdict(gone, "DUMMY_REMOVED", "DUMMY_STILL_PRESENT")
    def mount_dismount():
        _must_rt(any((until(lambda s: s.get("attack_state") == 0 and _F(s, "staggered"), 3.0), at_spot()["status"] == "PASS")[1] for _ in range(3)),
                 "QA_SPOT_UNVERIFIED")
        last_z = []
        def landed(s):
            z = s.get("pos_z")
            still = bool(last_z) and _num(z) and abs(z - last_z[-1]) < 0.5
            last_z.append(z)
            return still
        until(landed, 4.0, interval=0.3)
        mounted = False
        if _F(pre := quiet(), "sitting") and _T(pre, "weapon_drawn"):
            settle_input()
            sender.key(COMBAT_KEYS["ready_weapon"]["key"])
            wait_f("weapon_drawn", 2.5, False)
        for placement in range(2):
            with pause():
                if placement:
                    ask("combat_remove")
                    wait_f("horse_present", 4.0, False)
                ask("combat_horse")
                if not until(lambda s: _T(s, "horse_present", "horse_loaded"), FACE_LOADED_WAIT_S, command="combat_horse", interval=0.3)[1]:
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
            until(lambda s: not _F(s, "sitting"), 2.5)
            sleep(0.8)
            tpose_path = frame("mounted")
            if callable(getattr(sender, "mouse", None)):
                for n in (2, 3):
                    sender.mouse(900, 0)
                    sleep(0.25)
                    frame("mounted", f"mounted-{n}")
        def unmount(n):
            if _F(quiet(), "mounted"): return True
            if n:
                if n == 3 and callable(getattr(sender, "mouse", None)): sender.mouse(900, 0)
                if n == 4:
                    sender.key("Space", 150)
                    sleep(0.9)
                sender.key("S" if n == 2 else "W", 850 if n == 3 else 750)
                sleep(0.45)
            settle_input()
            sender.key(COMBAT_KEYS["activate"]["key"], 360 if n else 120)
            return wait_f("mounted", 3.5, False)[1]
        dismounted = bool(mounted and any(unmount(n) for n in range(5)))
        with pause():
            ask("combat_remove")
            _, gone = wait_f("horse_present", 4.0, False)
        bad = "MOUNT_NOT_OBSERVED" if not mounted else ("DISMOUNT_NOT_OBSERVED" if not dismounted else "HORSE_STILL_PRESENT")
        return verdict(bool(mounted and dismounted and gone), "MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED", bad,
                       mounted=mounted, dismounted=dismounted, horse_removed=gone, screenshot=tpose_path)
    w_preds = {"two_handed": lambda s: s.get("right_weapon_type") in WEAPON_TWO_HANDED, "unarmed": flag("right_empty")}
    dispatch = {
        "spot": at_spot, "dummy_spawn": dummy_spawn, "shout_arm": shout_arm, "light_attack": light_attack,
        "power_attack": power_attack, "tdm_lock_on": tdm_lock_on, "tk_dodge": tk_dodge, "shout_cast": shout_cast,
        "kill": kill, "dummy_removed": remove_dummy, "mount_dismount": mount_dismount,
        "face_dummy": lambda: face("dummy", "face_dummy") if ctx["dummy"] else _unverified("SKIPPED_NO_DUMMY"),
        **{f"face_{n}": (lambda n=n: face(n, "face_" + n)) for n in ("alvor", "sigrid", "khajiit")},
        **{k: (lambda c=v[0], p=w_preds[k], a=v[1], b=v[2]: weapon_row(c, p, a, b)) for k, v in _WEAPONS.items()},
    }
    try:
        for name in _ROW_ORDER:
            row = {"name": name, "status": "UNVERIFIED", "reason": "NOT_RUN"}
            result["groups"].append(row)
            t0, fatal = clock(), False
            for attempt in range(2):
                try:
                    if name in _NEED_DUMMY: _must_rt(ctx["dummy"], "SKIPPED_NO_DUMMY")
                    row.update(dispatch[name]())
                    if attempt: row["native_retry"] = True
                    break
                except CombatBudgetError as exc:
                    row.update(_unverified(str(exc)))
                    fatal = True
                    break
                except Exception as exc:
                    if attempt == 0 and str(exc) == "NATIVE_REPLY_TIMEOUT" and _try_or(lambda: isinstance(req("state", timeout=10.0), dict), False, Exception):
                        continue
                    row.update(_unverified(f"{type(exc).__name__}:{str(exc)[:90]}"))
                    fatal = str(exc) in FATAL_REASONS
                    break
            row["elapsed_s"] = round(clock() - t0, 3)
            if stuck := result.pop("draw_stuck", None): row.update(draw_stuck=stuck, draw_recovered=row["status"] == "PASS")
            if fatal: raise _CombatStop
            if name in REPORT_ONLY_ROWS: row["report_only"] = True
    except _CombatStop: pass
    finally:
        cleanup = {}
        def send(c):
            r = req(c)
            if c == "combat_remove" and isinstance(r, dict) and _T(r, "mounted"):
                sender.key(COMBAT_KEYS["activate"]["key"], 360)
                cleanup["dismount"] = any((sleep(0.3), _F(req("state"), "mounted"))[1] for _ in range(12))
                r = req(c)
            return isinstance(r, dict) and _T(r, "ok")
        def do_cleanup():
            for c in _CLEANUP_CMDS:
                if c not in cleanup: cleanup[c] = _try_or(lambda cmd=c: send(cmd), None, Exception, lambda exc: type(exc).__name__)
        try:
            with pause(): do_cleanup()
        except Exception: do_cleanup()
        result["cleanup"], result["elapsed_s"] = cleanup, round(clock() - started, 3)
        add_up(result)
    return result
def _frame_verdict(path, question, choices, expected, judge, profile_dir):
    if not path: return _unverified("SCREENSHOT_MISSING")
    out = _try_or(
        lambda: judge(path, question, choices, expected, profile_dir=profile_dir),
        None, Exception, lambda exc: _unverified("JUDGE_" + type(exc).__name__),
    )
    return out if isinstance(out, dict) else _unverified("JUDGE_BAD_RESULT")
def _shots(path): return path if isinstance(path, (list, tuple)) else [path]
def _clear_verdict(*args):
    out = _frame_verdict(*args)
    return dict(out, status="UNVERIFIED", reason="NOT_IN_VIEW") if (out.get("answer") or {}).get("choice") == "unclear" else out
def judge_face(path, judge, profile_dir=None):
    first = None
    for one in _shots(path):
        if (out := _clear_verdict(one, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)).get("status") == "PASS": return out
        first = first or out
    return first or _frame_verdict(None, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)
def judge_face_detail(path, judge, profile_dir=None):
    return dict(_clear_verdict(_shots(path)[0], FACE_DETAIL_QUESTION, FACE_DETAIL_CHOICES, "ok", judge, profile_dir), report_only=True)
def judge_tpose(path, judge, profile_dir=None, label=""):
    """The first clear verdict; a rider is judged from every side and one bad frame decides."""
    outs, ask = [], (*POSES.get(label, (TPOSE_QUESTION, TPOSE_CHOICES)), "normal", judge, profile_dir)
    for one in _shots(path) or [None]:
        outs.append(_clear_verdict(one, *ask))
        if label != "mounted" and outs[-1].get("status") != "UNVERIFIED": break
    return min(outs, key=lambda o: ("FAIL", "PASS").index(o["status"]) if o.get("status") in ("FAIL", "PASS") else 2)
def tpose_frames(frames):
    groups = {}
    for i in frames or ():
        if i.get("label") in _TPOSE_LABELS: groups.setdefault(i["label"], []).append(i["path"])
    return {k: v if len(v) > 1 else v[0] for k, v in groups.items()}
def face_fix_check(profile_dir):
    if not isinstance(scan := read_json_or(Path(profile_dir) / "modops-skse-scan.json", encoding="utf-8"), dict):
        return _unverified("SKSE_SCAN_MISSING", dll=FACE_FIX_DLL)
    for item in scan.get("dlls") or ():
        if isinstance(item, dict) and str(item.get("dll", "")).lower() == FACE_FIX_DLL:
            eff = _T(item, "effective")
            return {"status": "PASS" if eff else "FAIL", "reason": "FACE_FIX_DLL_EFFECTIVE" if eff else "FACE_FIX_DLL_NOT_EFFECTIVE",
                    **_pick(item, ("dll", "mod")), "effective": eff, "log_status": (item.get("log_evidence") or {}).get("status")}
    return {"status": "FAIL", "reason": "FACE_FIX_DLL_MISSING", "dll": FACE_FIX_DLL}
def nvidia_smi_used_mib(run=subprocess.run):
    def _q():
        out = run(_NVIDIA_CMD, capture_output=True, text=True, timeout=10)
        vals = [int(ln.strip()) for ln in out.stdout.splitlines() if ln.strip().isdigit()] if out.returncode == 0 else []
        return max(vals) if vals else None
    return _try_or(_q, None, Exception)
def dxgi_used_mib():
    """Live adapter-wide dedicated VRAM usage in MiB via DXGI primary LUID + Win32 PDH."""
    def _q():
        import modops_hardware as hw
        used = hw.pdh_dedicated_vram_bytes(hw.select_primary_gpu(hw.probe_dxgi_adapters()).get("luid"))
        return int(used // (1024 * 1024)) if used is not None else None
    return _try_or(_q, None, Exception)
def gpu_vram_used_mib(run=subprocess.run):
    return v if (v := nvidia_smi_used_mib(run) if run is not subprocess.run else dxgi_used_mib()) is not None else (
        dxgi_used_mib() if run is not subprocess.run else nvidia_smi_used_mib(run)
    )
class VramMonitor:
    def __init__(self, query=gpu_vram_used_mib, *, interval_s=3.0, sleep=time.sleep):
        self.query, self.interval_s, self.sleep = query, interval_s, sleep
        self.baseline_mib = self.peak_mib = self._thread = None
        self.samples, self._stop = 0, threading.Event()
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
    return {k[5:]: reply[k] for k in _PERF_KEYS} if isinstance(reply, dict) and _T(reply, "ok") and all(_num(reply.get(k)) for k in _PERF_KEYS) else None
def perf_floors(fg): return (PERF_FG_MEDIAN_FPS_MIN, PERF_FG_P1_LOW_FPS_MIN) if fg is True else (PERF_MEDIAN_FPS_MIN, PERF_P1_LOW_FPS_MIN)
def _frame_failure(frames, median, fg, *, avg=None):
    mmin, lmin = perf_floors(fg)
    if median < mmin: return f"PERF_MEDIAN_FPS_BELOW_{int(mmin)}"
    if _num(avg := avg if _num(avg) else frames.get("avg_fps")) and avg > mmin: return None
    if frames["p1_low_fps"] < lmin: return f"PERF_P1_LOW_FPS_BELOW_{int(lmin)}"
    if frames["max_frame_ms"] > PERF_HITCH_MAX_MS: return f"PERF_HITCH_ABOVE_{int(PERF_HITCH_MAX_MS)}MS"
    return f"PERF_MEDIAN_FPS_BELOW_{int(mmin)}" if _num(avg) and avg < mmin else None
def _spike_exempt(frames, failure, fg):
    return not failure and (frames["p1_low_fps"] < perf_floors(fg)[1] or frames["max_frame_ms"] > PERF_HITCH_MAX_MS)
def evaluate_perf(frames, monitor, active=None, frame_generation=None, *, vram_total_mib=None):
    mmin, lmin = perf_floors(frame_generation)
    vram_cap = max(4096, min(PERF_VRAM_DELTA_MAX_MIB, int(vram_total_mib * 0.85))) if _num(vram_total_mib) and vram_total_mib > 0 else PERF_VRAM_DELTA_MAX_MIB
    out = _unverified(
        "PERF_NOT_RUN", target_seconds=PERF_SECONDS_TARGET, frame_generation=frame_generation,
        gates={"median_fps_min": mmin, "p1_low_fps_min": lmin, "max_frame_ms": PERF_HITCH_MAX_MS, "vram_delta_max_mib": vram_cap},
    )
    if frames is None or not frames.get("frames"): return dict(out, reason="PERF_SAMPLE_UNAVAILABLE")
    base, peak = monitor.baseline_mib, monitor.peak_mib
    delta = (peak - base) if base is not None and peak is not None else None
    out.update(frame_time=dict(frames), vram={"baseline_mib": base, "peak_mib": peak, "samples": monitor.samples, "delta_mib": delta})
    if frames.get("seconds", 0) < PERF_MIN_SECONDS: return dict(out, reason="PERF_SAMPLE_TOO_SHORT")
    median, avg = frames["median_fps"], frames.get("avg_fps")
    if isinstance(active, dict) and active.get("frames"):
        if _num(a := active.get("avg_fps")): avg = min(avg, a) if _num(avg) else a
        if _num(m := active.get("median_fps")):
            out["median_fps_active"] = m
            median = min(median, m)
    out.update(median_fps_gated=median, **({"avg_fps_gated": avg} if _num(avg) else {}))
    failure = _frame_failure(frames, median, frame_generation, avg=avg)
    if _spike_exempt(frames, failure, frame_generation): out["spike_exempted"] = True
    if failure: out.update(status="FAIL", reason=failure)
    elif delta is None: out["reason"] = "PERF_VRAM_UNAVAILABLE"
    elif delta >= vram_cap:
        out.update(status="FAIL", reason="PERF_VRAM_DELTA_ABOVE_27GB" if vram_cap == PERF_VRAM_DELTA_MAX_MIB else f"PERF_VRAM_DELTA_ABOVE_{vram_cap}MIB")
    else: out.update(status="PASS", reason="PERF_GATES_MET")
    return out
def evaluate_vista_perf(frames, locked, frame_generation=None):
    out = _unverified("PERF_VISTA_NOT_RUN", frame_generation=frame_generation)
    if not isinstance(locked, dict) or not _T(locked, "ok", "vista_locked"): return dict(out, reason="PERF_VISTA_LOCK_UNCONFIRMED")
    out.update(weather=locked.get("vista_weather"), game_hour=locked.get("vista_hour"))
    if frames is None or not frames.get("frames"): return dict(out, reason="PERF_VISTA_SAMPLE_UNAVAILABLE")
    out["frame_time"] = dict(frames)
    if frames.get("seconds", 0) < PERF_VISTA_MIN_SECONDS: return dict(out, reason="PERF_VISTA_SAMPLE_TOO_SHORT")
    failure = _frame_failure(frames, frames["median_fps"], frame_generation)
    if _spike_exempt(frames, failure, frame_generation): out["spike_exempted"] = True
    out.update(status="FAIL" if failure else "PASS", reason=failure.replace("PERF_", "PERF_VISTA_", 1) if failure else "PERF_VISTA_GATES_MET")
    return out
def merge_vista(perf, vista):
    perf["vista"] = vista
    if perf.get("status") == "PASS" and vista.get("status") != "PASS": perf.update(status=vista["status"], reason=vista["reason"])
    return perf
def add_up(result):
    """The combat verdict from its rows."""
    failed = [r for r in result["groups"] if r["status"] != "PASS" and not r.get("report_only")]
    result["rows"] = {r["name"]: r["status"] for r in result["groups"]}
    if not result["groups"]: result.update(_unverified("NOT_STARTED"))
    elif failed: result.update(_unverified(f"COMBAT_ROW_{failed[0]['name'].upper()}_{failed[0].get('reason')}"))
    else:
        open_rows = [r["name"] for r in result["groups"] if r["status"] != "PASS"]
        reason = "COMBAT_PASS_EXCEPT_REPORT_ONLY_" + "_".join(open_rows).upper() if open_rows else "ALL_COMBAT_ROWS_NATIVE_PASS"
        result.update(status="PASS", reason=reason)
def world_gate(res, *, combat_vision=None):
    reasons, combat, perf, fix = [], res.get("combat_qa"), res.get("perf"), res.get("face_discoloration_fix")
    if not isinstance(combat, dict) or combat.get("status") != "PASS": reasons.append("COMBAT_QA_" + str((combat or {}).get("reason") or "MISSING"))
    if not isinstance(perf, dict): reasons.append("PERF_MISSING")
    elif perf.get("status") != "PASS": reasons.append(str(perf.get("reason") or "PERF_MISSING"))
    if not isinstance(fix, dict) or fix.get("status") != "PASS": reasons.append("FACE_FIX_" + str((fix or {}).get("reason") or "MISSING"))
    vision = combat_vision if isinstance(combat_vision, dict) else res.get("combat_vision") or {}
    reasons += [
        f"COMBAT_{((v.get('answer') or {}).get('choice') or 't_pose').upper()}_DETECTED_{k[6:].upper()}"
        for k, v in vision.items() if k.startswith("tpose-") and (v or {}).get("status") == "FAIL"
    ]
    return ";".join(reasons) or None
