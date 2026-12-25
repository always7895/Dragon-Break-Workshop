"""VERIFY combat group, face close-ups, frame-time gate and the Face Discoloration Fix check."""
import contextlib, math, subprocess, threading, time
from pathlib import Path
from modops_shared import _unverified, read_json_or
from modops_worldqa import _qa_step_guard, _try_or
COMBAT_BUDGET_S, FOCUS_WAIT_S, FACE_LOADED_WAIT_S, FACE_SETTLE_S = 420, 20, 10.0, 0.5
COMBAT_KEYS = {"tdm_lock_on": {"button": "middle", "mouse_code": 258, "source": "TrueDirectionalMovement settings.ini [Keys] uTargetLockKey=258 (default)"},
    "tk_dodge": {"native_event": "TKDodgeBack", "source": "tk-dodge.toml sDefaultDodgeEvent; uDodgeKey=274 is a gamepad button and stays unbound, so the native plugin sends the graph event"}, "shout": {"key": "Z", "dik": 44, "source": "vanilla Shout control"},
    "activate": {"key": "E", "dik": 18, "source": "vanilla Activate control (dismounts)"}, "ready_weapon": {"key": "R", "dik": 19, "source": "vanilla Ready Weapon control"},}
WEAPON_TWO_HANDED, DUMMY_REACH, DUMMY_MELEE_REACH = (5, 6), (60.0, 320.0), 150.0
KILL_SWINGS, KILL_DAMAGE_SWINGS, DUMMY_ONE_HEALTH_MAX, FACE_SHOTS, KILLMOVE_CAPTURE_DELAY_S = 5, 4, 1.5, 1, 0.45
REPORT_ONLY_ROWS = frozenset(("kill", "mount_dismount", "tdm_lock_on", "face_dummy", "face_alvor", "face_sigrid", "face_khajiit"))
FACE_QUESTION = "This is a close-up of a character's face in Skyrim. Does the face skin tone match the neck, with no black or dark face?"
FACE_CHOICES = {"match": "The face skin tone matches the neck; no black or dark face", "dark": "The face is black, dark, or clearly a different colour from the neck", "unclear": "No face is visible or the image is unreadable"}
FACE_DETAIL_QUESTION = "Close-up of a character's face in Skyrim. Ignoring skin colour, are the hair, the eyes and the mouth all rendered correctly?"
FACE_DETAIL_CHOICES = {"ok": "Hair sits on the scalp, both eyes show an iris, and the mouth is intact", "hair": "Hair is missing, floating or spiked outward", "eyes": "An eye is missing, blank, black or out of its socket",
    "mouth": "The mouth is torn, or teeth poke through the lips", "unclear": "No face is visible or the image is unreadable"}
TPOSE_QUESTION = "Is the character (rider or fighter) in a natural animation pose, not frozen in a T-pose with both arms straight out to the sides?"
TPOSE_CHOICES = {"normal": "A natural pose (swinging, shouting, riding or standing)", "t_pose": "A T-pose or A-pose: arms stretched out stiffly, no animation", "unclear": "No character visible or the image is unreadable"}
POSES = {"mounted": ("This is a rider on a horse. Does the rider sit astride, one leg on each side of the horse, in a natural pose? If you cannot see where the legs hang, choose unclear.", {**TPOSE_CHOICES, "normal": "Astride: one leg on each side, natural pose", "side_saddle": "Side-saddle: both legs on the same side, or the rider sits sideways"}),
    "mounting": ("A player is getting on a horse. Is the movement natural?", {**TPOSE_CHOICES, "normal": "Climbing on or just seated, natural pose", "broken_mount": "The body floats, stands inside the horse or lies across it"})}
PERF_SECONDS_TARGET, PERF_MIN_SECONDS = 45, 35.0
PERF_MEDIAN_FPS_MIN, PERF_P1_LOW_FPS_MIN = 30.0, 30.0
PERF_FG_MEDIAN_FPS_MIN, PERF_FG_P1_LOW_FPS_MIN = 30.0, 30.0
PERF_HITCH_MAX_MS, PERF_VISTA_SETTLE_S, PERF_VISTA_SECONDS, PERF_VISTA_MIN_SECONDS = 100.0, 2.0, 12.0, 9.0
PERF_VRAM_DELTA_MAX_MIB, FACE_FIX_DLL = 27 * 1024, "facegenfixes.dll"
FATAL_REASONS = ("GAME_HEALTH_FAILED", "GAME_WINDOW_HUNG", "QA_PROTECTION_LOST")
class _CombatStop(Exception): pass
class CombatBudgetError(RuntimeError): pass
def _num(value): return type(value) in (int, float) and math.isfinite(value)
def flag(name, want=True): return lambda state: state.get(name) is want
def _must_rt(ok, code):
    if not ok: raise RuntimeError(code)
def run_combat(sender, native, capture, *, health_check, window_state, clock=time.monotonic, sleep=time.sleep, budget_s=COMBAT_BUDGET_S, perf_pause=None):
    from modops_worldqa import qa_at_spot
    (started := clock(), result := _unverified('NOT_STARTED', groups=[], budget_s=budget_s, keys=COMBAT_KEYS, frames=[], faces=[]), checked := lambda: _qa_step_guard(sender, started, budget_s, FOCUS_WAIT_S, health_check, window_state, clock, sleep, lambda: CombatBudgetError('COMBAT_ACTION_BUDGET')), verdict := lambda passed, ok, bad, **detail: dict(detail, status='PASS' if passed else 'FAIL', reason=ok if passed else bad))
    def ask(command, *, must_ok=True):
        (checked(), reply := native.request(command, guard=sender.guard), _must_rt(isinstance(reply, dict) and reply.get('ready') is True, 'NATIVE_STATE_UNVERIFIED'), _must_rt(reply.get('protected') is True, 'QA_PROTECTION_LOST'), _must_rt(not must_ok or reply.get('ok') is True, f'NATIVE_{command.upper()}_REFUSED'))
        if calmed := reply.get("ambient_aggressors"): result["ambient_aggressors"] = calmed
        return reply
    state, quiet = lambda: ask("state"), lambda: r if (r := state()).get("in_combat") is not True else ask("combat_quiet", must_ok=False)
    def until(predicate, timeout, *, command="state", interval=0.15, must_ok=True):
        deadline = min(started + budget_s, clock() + timeout)
        while True:
            reply = ask(command, must_ok=must_ok)
            if predicate(reply): return reply, True
            if clock() >= deadline: return reply, False
            sleep(interval)
    def settle_for_input():
        from modops_worldqa import qa_input_ready
        reply, ok = until(qa_input_ready, 5.0)
        _must_rt(ok, "PLAYER_NOT_READY_FOR_INPUT")
        return reply
    def ensure_drawn():
        if (drawn := until(flag("weapon_drawn"), 1.8))[1]: return drawn[0]
        for _ in range(3):  # bow/shield swaps auto-redraw 1-2 s late; R during that cancels the draw
            if (reply := state()).get("weapon_drawn") is True: return reply
            (_must_rt(until(flag("ready_weapon_input_enabled"), 3.5)[1], 'READY_WEAPON_PERMISSION_UNVERIFIED'), settle_for_input(), sender.key(COMBAT_KEYS['ready_weapon']['key']))
            if (drawn := until(flag("weapon_drawn"), 5.0))[1]: return drawn[0]
        c = quiet().get("in_combat")
        for _ in range(2 if c is True else 0):
            if (sleep(0.4), c := quiet().get("in_combat"))[1] is False: break
        if c is False and ask("draw", must_ok=False).get("ok") is True and (drawn := until(flag("weapon_drawn"), 2.5))[1]: return drawn[0]
        result.setdefault("draw_stuck", []).append({k: v for k, v in state().items() if k in ("weapon_state", "attack_state", "staggered", "in_combat")})
        raise RuntimeError("WEAPON_NOT_DRAWN")
    def equip(command, predicate):
        with pause():  # AddItem/EquipItem weapon NIF and texture loads are QA setup
            ask(command)
            reply, ok = until(predicate, 4.0)
        _must_rt(ok, "WEAPON_EQUIP_UNVERIFIED")
        return reply
    def swing(hold_ms=300, first_ms=120): return (samples := [], sender.button('left', hold_ms, during=lambda: samples.append(state().get('attack_state')), first_ms=first_ms))[0]
    spawn_ready = lambda s, far=DUMMY_REACH[1]: (all(s.get(k) is True for k in ("dummy_present", "dummy_loaded", "dummy_ai_held")) and _num(s.get("dummy_distance")) and DUMMY_REACH[0] <= s["dummy_distance"] <= far and s.get("dummy_dead") is False)
    pause = perf_pause or contextlib.nullcontext  # spawn, teleport and PrintWindow stalls are QA harness setup, not gameplay frames
    def hold_dummy(far=DUMMY_REACH[1], allow_dead=False):
        if not allow_dead and state().get("dummy_dead") is True: heal(fresh=True)
        for _ in range(3):
            ask("combat_engage")
            with pause(): reply, _ = until(lambda s: spawn_ready(s, far) or (s.get("dummy_loaded") is True and s.get("dummy_ai_held") is True), FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
            if spawn_ready(reply, far) or (allow_dead and reply.get("dummy_dead") is True): return reply
            if reply.get("dummy_ai_held") is not True and reply.get("dummy_dead") is not True: break
            if not allow_dead: heal(fresh=True)
        raise RuntimeError("DUMMY_HOLD_UNVERIFIED")
    def heal(fresh=False):
        if not fresh and ask("combat_heal", must_ok=False).get("ok") is True: return
        with pause(): (settle_for_input(), sleep(0.35), ask('combat_remove'), _must_rt(until(spawn_ready, FACE_LOADED_WAIT_S, command='combat_spawn', interval=0.3, must_ok=False)[1], 'DUMMY_RESPAWN_UNVERIFIED'))
        ask("combat_heal")
    def frame(label, name=None):
        (checked(), shot := capture('combat-' + (name or label)))
        if path := shot.get("path") if isinstance(shot, dict) else None: result["frames"].append({"label": label, "path": path})
        return path
    (ctx := {'dummy': False}, need_dummy := lambda: _must_rt(ctx['dummy'], 'SKIPPED_NO_DUMMY'))
    def at_spot():
        with pause():
            if (reply := ask("spot", must_ok=False)).get("ok") is not True:
                (keys := ('pos_x', 'pos_y', 'pos_z', 'yaw', 'attack_state', 'staggered', 'in_combat', 'menu_blocked', 'third_person', 'first_person', 'protected'), result.setdefault('spot_misses', []).append({'refused': True, **{k: reply.get(k) for k in keys}}))
                return verdict(False, "", "QA_SPOT_REFUSED")
            reply, ok = until(qa_at_spot, 4.0)
            if not ok: result.setdefault("spot_misses", []).append({k: reply.get(k) for k in ("pos_x", "pos_y", "pos_z", "yaw", "attack_state", "staggered")})
            return verdict(ok, "QA_SPOT_READ_BACK", "QA_SPOT_UNVERIFIED")
    def engage(tries, attempt, predicate, timeout, far=DUMMY_REACH[1]):
        res = (None, False)
        for _ in range(tries):
            (hold_dummy(far), settle_for_input(), attempt())
            if (res := until(predicate, timeout))[1]: break
        return res
    def dummy_spawn():
        with pause():
            reply, ok = until(spawn_ready, FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
            ctx["dummy"] = ok
            return verdict(ok, "DUMMY_SPAWNED_AI_HELD", "DUMMY_NOT_READY", dummy_distance=reply.get("dummy_distance"), dummy_health=reply.get("dummy_health"), factions_isolated=reply.get("dummy_factions_ok"))
    def shout_arm():
        with pause():  # TeachWord/UnlockWord/EquipShout setup
            for _ in range(3):
                quiet()
                reply, ok = until(flag("shout_equipped"), 4.0, command="shout", must_ok=False)
                if ok or reply.get("in_combat") is not True: break
        return verdict(ok, "SHOUT_UNLOCKED_AND_EQUIPPED", "SHOUT_NOT_EQUIPPED")
    face_framed = lambda s: (s.get("ok") is True and s.get("face_loaded") is True and s.get("face_camera") is True and s.get("first_person") is True and s.get("weapon_drawn") is False and _num(s.get("face_distance")) and 60.0 <= s["face_distance"] <= 160.0)
    def face(name, command):
        if state().get("mounted") is True: return _unverified("FACE_SKIPPED_MOUNTED", subject=name)  # a mounted teleport freezes the game
        with pause():
            for _ in range(2):
                reply, ok = until(face_framed, FACE_LOADED_WAIT_S, command=command, interval=0.4, must_ok=False)
                end = clock() + FACE_SETTLE_S
                while ok and clock() < end: (sleep(0.25), reply := ask(command, must_ok=False), ok := face_framed(reply))
                if ok: break
            paths = []
            for shot in range(FACE_SHOTS if ok else 0):
                if shot and not face_framed(ask(command, must_ok=False)): break
                paths.append(frame("face-" + name + ("" if not shot else f"-{shot + 1}")))
            path, after = paths[0] if paths else None, ask(command, must_ok=False) if ok else reply
            (still := bool(ok and face_framed(after)), ask('face_end'), _must_rt(until(flag("third_person"), 3.0)[1], 'FACE_CAMERA_NOT_RESTORED'), ask('camera_frame', must_ok=False))
            if passed := bool(ok and still and path): result["faces"].append({"subject": name, "path": path, "paths": [p for p in paths if p]})
            return verdict(passed, "FACE_FRAMED_SCREENSHOT", "FACE_NOT_FRAMED", subject=name, face_distance=reply.get("face_distance"), screenshot=path)
    def hurt(s, health0): return bool(_num(s.get("dummy_health")) and s["dummy_health"] < health0 - 0.01)
    def damage_probe(tries, act, timeout):
        (heal(), before := state(), health0 := before.get('dummy_health'), _must_rt(_num(health0) and health0 > 1.0, 'DUMMY_HEALTH_UNVERIFIED'))
        return (before, health0, *engage(tries, act, lambda s: s.get("dummy_dead") is True or hurt(s, health0), timeout, DUMMY_MELEE_REACH))
    def light_attack():
        (need_dummy(), recenter_spot(), state().get('shield_worn') is True and (equip('combat_weapon_2h', lambda s: s.get('right_weapon_type') in WEAPON_TWO_HANDED), ensure_drawn()), equip('combat_weapon_1h', flag("right_is_sword")), ensure_drawn())
        samples, steps = [], []
        for retry in (0, 1, 2):  # recentred retries before failing; the health-drop verdict stays strict
            if retry: (recenter_spot(), hold_dummy(DUMMY_MELEE_REACH), steps.clear())
            _, health0, reply, _ = damage_probe(4, lambda: (steps and sender.key("W", min(180, 60 + 40 * len(steps))), steps.append(1), samples.extend(swing())), 1.8)
            if (dropped := hurt(reply, health0)): break
        return verdict(dropped, "LIGHT_ATTACK_TARGET_HEALTH_DROPPED", "LIGHT_ATTACK_NO_HEALTH_DROP", health_before=health0, health_after=reply.get("dummy_health"), attack_states=samples, dummy_distance=reply.get("dummy_distance"))
    def recenter_spot():  # always reset QA_SPOT so sub-150u face_dummy/W/tk_dodge drift never leaks
        if at_spot()["status"] != "PASS": at_spot()
        ask("camera_frame", must_ok=False)
    def shot_angle(label, *, extra=False):
        n = 1 + sum(f["label"] == label for f in result["frames"])
        if extra and n < 2: return None  # a second angle only after one or more (retried) frames
        with pause():
            if extra: ask("yaw_step", must_ok=False)
            return frame(label, label if n == 1 else f"{label}-{n}")
    def power_attack():
        (need_dummy(), recenter_spot())
        for retry in (0, 1):  # one recentred retry before failing; the stagger-or-hit verdict stays strict
            if retry: (recenter_spot(), hold_dummy(DUMMY_MELEE_REACH))
            before, health0, reply, landed = damage_probe(3, lambda: sender.button("left", 1400, during=lambda: (state(), shot_angle("midswing")), first_ms=500), 3.0)
            if landed: break
        if landed: shot_angle("midswing", extra=True)
        return verdict(landed, "POWER_ATTACK_TARGET_STAGGERED_OR_HIT", "POWER_ATTACK_NO_STAGGER", dummy_staggered=reply.get("dummy_staggered"), health_before=health0, health_after=reply.get("dummy_health"), stagger_events=(reply.get("dummy_stagger_events") or 0) - (before.get("dummy_stagger_events") or 0))
    def tdm_lock_on():
        (need_dummy(), settle_for_input(), heal(), ask('combat_engage'))
        locked, released, btn = False, None, COMBAT_KEYS["tdm_lock_on"]["button"]
        for attempt in range(2):
            if attempt: hold_dummy()
            first = settle_for_input()
            if first.get("tdm_lock_known") is not True: return _unverified("TDM_GRAPH_VARIABLE_UNREADABLE", signal="graph variable TDM_TargetLock on the player")
            if first.get("tdm_target_lock") is True: (sender.button(btn, 80), until(flag("tdm_target_lock", False), 2.0))
            (sender.button(btn, 80), locked := until(flag("tdm_target_lock"), 4.0)[1])
            if locked:
                (sender.button(btn, 80), released := until(flag("tdm_target_lock", False), 2.0)[1])
                break
        return verdict(locked, "TDM_LOCK_ON_GRAPH_VARIABLE_TRUE", "TDM_LOCK_ON_NOT_OBSERVED", signal="graph variable TDM_TargetLock on the player", released=released)
    def tk_dodge():
        for attempt in range(3):
            if attempt: (sleep(0.5), ensure_drawn())
            before = settle_for_input()
            stamina0, events0, pos0 = before.get("stamina_current"), before.get("tk_dodge_events") or 0, (before.get("pos_x"), before.get("pos_y"))
            sent = ask("combat_dodge", must_ok=False)
            accepted, seen = sent.get("ok") is True and sent.get("dodge_notify") == 1, {"dodging": False, "min_stamina": stamina0, "moved": 0.0}
            def watch(r):
                seen["dodging"] = seen["dodging"] or (r.get("tk_dodging") is True)
                if _num(r.get("stamina_current")): seen["min_stamina"] = min(seen["min_stamina"], r["stamina_current"])
                if all(_num(v) for v in pos0 + (r.get("pos_x"), r.get("pos_y"))): seen["moved"] = max(seen["moved"], math.hypot(r["pos_x"] - pos0[0], r["pos_y"] - pos0[1]))
            watch(sent)
            reply, event = until(lambda s: watch(s) or (s.get("tk_dodge_events") or 0) > events0 or s.get("tk_dodging") is True or seen["dodging"], 2.0)
            animation, drop = bool(event or seen["dodging"]), bool(_num(stamina0) and _num(seen["min_stamina"]) and seen["min_stamina"] < stamina0 - 0.5)
            if accepted and animation: break
        return verdict(accepted and animation, "TK_DODGE_EVENT_ACCEPTED_AND_ANIMATION", "TK_DODGE_EVENT_REFUSED" if not accepted else "TK_DODGE_ANIMATION_NOT_OBSERVED", event_accepted=accepted, animation_observed=animation, moved_units=round(seen["moved"], 1), graph_events=(reply.get("tk_dodge_events") or 0) - events0, stamina_before=stamina0, stamina_min=seen["min_stamina"], stamina_dropped=drop, last_graph_event=reply.get("last_graph_event"))
    def shout_cast():
        (need_dummy(), _must_rt(state().get('shout_equipped') is True, 'NATIVE_SHOUT_NOT_EQUIPPED'), until(lambda s: s.get('tk_dodging') is not True, 2.5), recenter_spot(), heal(), before := state(), events0 := before.get("dummy_stagger_events") or 0, cooldown0 := before.get("shout_recovery"))
        (cast_of := lambda s: _num(s.get('shout_recovery')) and s['shout_recovery'] > 0.0, stagger_of := lambda s: bool(s.get('dummy_staggered') is True or s.get('dummy_ragdoll') is True or s.get('dummy_stagger_latched') is True or ((s.get('dummy_stagger_events') or 0) > events0)))
        reply, evidence = engage(3, lambda: sender.key(COMBAT_KEYS["shout"]["key"], 1200, during=lambda: (state(), shot_angle("shout"))), lambda s: cast_of(s) or stagger_of(s), 1.5)
        (shot_angle('shout', extra=True), out := verdict(evidence, 'SHOUT_CAST_EVIDENCE_COOLDOWN_OR_STAGGER', 'SHOUT_NOT_CAST_NO_EVIDENCE', cooldown_before=cooldown0, cooldown_after=reply.get('shout_recovery'), cooldown_set=bool(cast_of(reply)), target_staggered=bool(stagger_of(reply))))
        return out
    def weapon_row(command, predicate, reason_ok, reason_bad):
        (need_dummy(), heal(), settle_for_input(), reply := equip(command, predicate))
        try: ensure_drawn()
        except RuntimeError as exc:
            if command != "combat_weapon_unarmed" or str(exc) != "WEAPON_NOT_DRAWN": raise
            (equip("combat_weapon_1h", flag("right_is_sword")), ensure_drawn(), reply := equip(command, predicate), ensure_drawn())
        samples, after, events0, event, swung = [], reply, 0, False, False
        for attempt in range(3):
            if attempt: (sleep(0.35), ensure_drawn())
            (events0 := settle_for_input().get('attack_events') or 0, cur := swing(), samples.extend(cur))
            after, event = until(lambda s: (s.get("attack_events") or 0) > events0, 1.5)
            if swung := any(type(v) is int and v > 0 for v in cur) or (after.get("attack_events") or 0) - events0 >= 2: break  # one lone event is an attackStop
        return verdict(swung, reason_ok, reason_bad, weapon_type=reply.get("right_weapon_type"), attack_states=samples, right_empty=after.get("right_empty"), weapon_drawn=after.get("weapon_drawn"), attack_event_seen=bool(event), attack_events=(events0, after.get("attack_events") or 0))
    def kill():
        (need_dummy(), equip('combat_weapon_1h', flag("right_is_sword")), ensure_drawn(), heal(), prep := ask('combat_killmove_prep'))
        km0, km_shot, km_seen = prep.get("killmove_events") or 0, [None], [False]
        def check_km(s):
            if not (s.get("player_in_killmove") is True or (s.get("killmove_events") or 0) > km0): return
            km_seen[0] = True
            if km_shot[0]: return
            age = s.get("killmove_age_ms")
            if (rem := max(0.0, KILLMOVE_CAPTURE_DELAY_S - (age / 1000.0 if _num(age) and age >= 0 else 0.0))) > 0: sleep(rem)
            km_shot[0] = frame("killmove")
        def kill_swing(hold_ms=300, first_ms=120): return (samples := [], sender.button('left', hold_ms, during=lambda: ((s := state()), samples.append(s.get('attack_state')), check_km(s)), first_ms=first_ms))[0]
        try:
            ref, reply, low, swings, samples, stuck = None, None, None, 0, [], False
            def killed(s): return (check_km(s), s.get("dummy_dead") is True and s.get("player_in_killmove") is not True)[1]
            def engage_dead():
                ask("combat_engage", must_ok=False)
                return until(killed, 4.0)
            for _ in range(KILL_SWINGS * 3):
                if swings == KILL_SWINGS: break
                if swings:
                    (reply := state(), check_km(reply))
                    if reply.get("dummy_dead") is True and reply.get("player_in_killmove") is not True: break
                if (held := hold_dummy(DUMMY_MELEE_REACH, allow_dead=bool(swings))).get("dummy_dead") is True:
                    (check_km(held), reply := engage_dead()[0] if held.get('player_in_killmove') is True else held)
                    break
                settle_for_input()
                for _ in range(3):
                    if (low := ask("combat_hp1", must_ok=False)).get("ok") is True and _num(low.get("dummy_health")) and low["dummy_health"] <= DUMMY_ONE_HEALTH_MAX: break
                else: return _unverified("DUMMY_ONE_HEALTH_UNVERIFIED", health_after=low.get("dummy_health"))
                if not (ref := ref or held.get("dummy_ref")): return _unverified("DUMMY_REF_UNVERIFIED")
                if held.get("dummy_ref") != ref or low.get("dummy_ref") != ref: return verdict(False, "", "DUMMY_ACTOR_CHANGED", dummy_ref=ref, dummy_ref_now=low.get("dummy_ref"))
                if not (_num(low.get("dummy_distance")) and low["dummy_distance"] <= DUMMY_MELEE_REACH): continue
                (samples := kill_swing() if swings % 2 == 0 else kill_swing(1400, 500), swings := swings + 1)
                reply, dead = until(killed, 3.5)
                if not dead:
                    reply, _ = until(lambda s: (check_km(s), (s.get("dummy_dead") is True or (s.get("attack_state") == 0 and s.get("third_person") is True)) and s.get("player_in_killmove") is not True)[1], 8.0)
                    dead = reply.get("dummy_dead") is True
                if not dead: reply, dead = engage_dead()
                if dead: break
                if _num(reply.get("dummy_health")) and reply["dummy_health"] > 0:
                    stuck = True
                    break
            if stuck:
                heal(fresh=True)
                if not (ref := state().get("dummy_ref")): return _unverified("DUMMY_REF_UNVERIFIED")
                for hit in range(KILL_DAMAGE_SWINGS):
                    health0 = state().get("dummy_health")
                    reply, _ = engage(1, lambda h=hit: kill_swing() if h % 2 == 0 else kill_swing(1400, 500), lambda s: (check_km(s), (s.get("dummy_dead") is True or hurt(s, health0)) and s.get("player_in_killmove") is not True)[1], 3.0)
                    swings += 1
                    if reply.get("dummy_dead") is True or (_num(reply.get("dummy_health")) and reply["dummy_health"] <= 0): break
                if reply.get("dummy_dead") is not True: reply, _ = engage_dead()
            same, dead = reply is not None and reply.get("dummy_ref") == ref, reply is not None and reply.get("dummy_dead") is True
            return verdict(dead and same, "DUMMY_KILLED_SAME_ACTOR", "DUMMY_ACTOR_CHANGED" if dead else "DUMMY_NOT_DEAD", dummy_ref=ref, health_start=low.get("dummy_health") if low else None, health_after=(reply or {}).get("dummy_health"), dummy_dead=(reply or {}).get("dummy_dead"), dummy_distance=(reply or {}).get("dummy_distance"), swings=swings, attack_states=samples, attack_events=(reply or {}).get("attack_events"), fresh_dummy=stuck, killmove_observed=km_seen[0], killmove_screenshot=km_shot[0])
        finally: _try_or(lambda: native.request("combat_killmove_restore", guard=sender.guard), None, Exception)
    def remove_dummy():
        with pause():
            settle_for_input()
            sleep(0.35)
            ask("combat_remove")
            _, gone = until(flag("dummy_present", False), 4.0)
            ctx["dummy"] = False
            return verdict(gone, "DUMMY_REMOVED", "DUMMY_STILL_PRESENT")
    def mount_dismount():
        (_must_rt(any(((until(lambda s: s.get('attack_state') == 0 and s.get('staggered') is False, 3.0), at_spot()['status'] == 'PASS')[1] for _ in range(3))), 'QA_SPOT_UNVERIFIED'), last_z := [])
        def landed(s):
            (z := s.get('pos_z'), still := bool(last_z) and _num(z) and (abs(z - last_z[-1]) < 0.5), last_z.append(z))
            return still
        (until(landed, 4.0, interval=0.3), mounted := False)
        if (pre := quiet()).get("sitting") is False and pre.get("weapon_drawn") is True: (settle_for_input(), sender.key(COMBAT_KEYS["ready_weapon"]["key"]), until(flag("weapon_drawn", False), 2.5))
        for placement in range(2):
            with pause():
                if placement: (ask('combat_remove'), until(flag("horse_present", False), 4.0))
                ask("combat_horse")
                if not until(lambda s: s.get("horse_present") is True and s.get("horse_loaded") is True, FACE_LOADED_WAIT_S, command="combat_horse", interval=0.3)[1]: return _unverified("HORSE_NOT_LOADED")
            mounted = any(((r := ask("combat_mount", must_ok=False)).get("ok") is True and (sleep(0.6), frame("mounting"), until(flag("mounted"), 3.0))[2][1]) or (r.get("ok") is not True and (sleep(0.3), False)[1]) for _ in range(3 if placement else 2))
            if mounted: break
        tpose_path = None
        if mounted:
            until(lambda s: s.get("sitting") is not False, 2.5)
            sleep(0.8)
            tpose_path = frame("mounted")
            if callable(getattr(sender, "mouse", None)):
                for n in (2, 3):  # orbit mounted camera across 3 angles so roadside boulders never mask the rider
                    sender.mouse(900, 0)
                    sleep(0.25)
                    frame("mounted", f"mounted-{n}")
        def unmount(n):
            if quiet().get("mounted") is False: return True
            if n: (n == 3 and callable(getattr(sender, "mouse", None)) and sender.mouse(900, 0), n == 4 and (sender.key("Space", 150), sleep(0.9)), sender.key("S" if n == 2 else "W", 850 if n == 3 else 750), sleep(0.45))
            return (settle_for_input(), sender.key(COMBAT_KEYS["activate"]["key"], 360 if n else 120), until(flag("mounted", False), 3.5)[1])[2]
        dismounted = bool(mounted and any(unmount(n) for n in range(5)))
        with pause():
            ask("combat_remove")
            _, gone = until(flag("horse_present", False), 4.0)
        return verdict(bool(mounted and dismounted and gone), "MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED", "MOUNT_NOT_OBSERVED" if not mounted else ("DISMOUNT_NOT_OBSERVED" if not dismounted else "HORSE_STILL_PRESENT"), mounted=mounted, dismounted=dismounted, horse_removed=gone, screenshot=tpose_path)
    rows = (("spot", at_spot), ("dummy_spawn", dummy_spawn), ("face_dummy", lambda: face("dummy", "face_dummy") if ctx["dummy"] else _unverified("SKIPPED_NO_DUMMY")), ("shout_arm", shout_arm), ("light_attack", light_attack), ("power_attack", power_attack),
        ("tdm_lock_on", tdm_lock_on), ("tk_dodge", tk_dodge), ("shout_cast", shout_cast), ("two_handed", lambda: weapon_row("combat_weapon_2h", lambda s: s.get("right_weapon_type") in WEAPON_TWO_HANDED, "TWO_HANDED_TYPE_AND_ATTACK_STATE", "TWO_HANDED_NO_ATTACK_STATE")),
        ("unarmed", lambda: weapon_row("combat_weapon_unarmed", flag("right_empty"), "UNARMED_EMPTY_HAND_AND_ATTACK_STATE", "UNARMED_NO_ATTACK_STATE")), ("kill", kill), ("dummy_removed", remove_dummy),
        ("face_alvor", lambda: face("alvor", "face_alvor")), ("face_sigrid", lambda: face("sigrid", "face_sigrid")), ("face_khajiit", lambda: face("khajiit", "face_khajiit")), ("mount_dismount", mount_dismount),)  # last: only the cleanup follows a failed dismount
    try:
        for name, fn in rows:
            row = {"name": name, "status": "UNVERIFIED", "reason": "NOT_RUN"}
            result["groups"].append(row)
            t0, fatal = clock(), False
            for attempt in range(2):
                try:
                    row.update(fn())
                    if attempt: row["native_retry"] = True
                    break
                except CombatBudgetError as exc:
                    row.update(_unverified(str(exc)))
                    fatal = True
                    break
                except Exception as exc:
                    if attempt == 0 and str(exc) == "NATIVE_REPLY_TIMEOUT" and _try_or(lambda: isinstance(native.request("state", guard=sender.guard, timeout=10.0), dict), False, Exception): continue
                    row.update(_unverified(f"{type(exc).__name__}:{str(exc)[:90]}"))
                    fatal = str(exc) in FATAL_REASONS
                    break
            row["elapsed_s"] = round(clock() - t0, 3)
            if stuck := result.pop("draw_stuck", None): row.update(draw_stuck=stuck, draw_recovered=row["status"] == "PASS")
            if fatal: raise _CombatStop
            if name in REPORT_ONLY_ROWS: row["report_only"] = True
    except _CombatStop: pass
    finally:
        cmds = ("combat_killmove_restore", "face_end", "camera_unframe", "combat_remove", "combat_weapon_1h", "spot")
        cleanup = {}
        def send(c):
            r = native.request(c, guard=sender.guard)
            if c == "combat_remove" and isinstance(r, dict) and r.get("mounted") is True:  # the horse stays while ridden; raw requests still work after the combat budget
                (sender.key(COMBAT_KEYS["activate"]["key"], 360), cleanup.update(dismount=any((sleep(0.3), native.request("state", guard=sender.guard).get("mounted") is False)[1] for _ in range(12))), r := native.request(c, guard=sender.guard))
            return bool(isinstance(r, dict) and r.get("ok") is True)
        def do_cleanup():
            for c in cmds:
                if c not in cleanup: cleanup[c] = _try_or(lambda cmd=c: send(cmd), None, Exception, lambda exc: type(exc).__name__)
        try:
            with pause(): do_cleanup()
        except Exception: do_cleanup()
        result["cleanup"], result["elapsed_s"] = cleanup, round(clock() - started, 3)
        add_up(result)
    return result
def _frame_verdict(path, question, choices, expected, judge, profile_dir):
    if not path: return _unverified("SCREENSHOT_MISSING")
    out = _try_or(lambda: judge(path, question, choices, expected, profile_dir=profile_dir), None, Exception, lambda exc: _unverified("JUDGE_" + type(exc).__name__))
    return out if isinstance(out, dict) else _unverified("JUDGE_BAD_RESULT")
def _shots(path): return path if isinstance(path, (list, tuple)) else [path]
def _clear_verdict(*args):  # an unclear picture proves nothing
    out = _frame_verdict(*args)
    return dict(out, status="UNVERIFIED", reason="NOT_IN_VIEW") if (out.get("answer") or {}).get("choice") == "unclear" else out
def judge_face(path, judge, profile_dir=None):
    first = None
    for one in _shots(path):
        if (out := _clear_verdict(one, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)).get("status") == "PASS": return out
        first = first or out
    return first or _frame_verdict(None, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)
def judge_face_detail(path, judge, profile_dir=None): return dict(_clear_verdict(_shots(path)[0], FACE_DETAIL_QUESTION, FACE_DETAIL_CHOICES, "ok", judge, profile_dir), report_only=True)
def judge_tpose(path, judge, profile_dir=None, label=""):
    """The first clear verdict; a rider is judged from every side and one bad frame decides."""
    outs, ask = [], (*POSES.get(label, (TPOSE_QUESTION, TPOSE_CHOICES)), "normal", judge, profile_dir)
    for one in _shots(path) or [None]:
        outs.append(_clear_verdict(one, *ask))
        if label != "mounted" and outs[-1].get("status") != "UNVERIFIED": break
    return min(outs, key=lambda out: ("FAIL", "PASS").index(out["status"]) if out.get("status") in ("FAIL", "PASS") else 2)
def tpose_frames(frames):
    groups = {}
    for i in frames or []:
        if i.get("label") in ("midswing", "shout", "mounting", "mounted"): groups.setdefault(i["label"], []).append(i["path"])
    return {k: v if len(v) > 1 else v[0] for k, v in groups.items()}
def face_fix_check(profile_dir):
    scan = read_json_or(Path(profile_dir) / "modops-skse-scan.json", encoding="utf-8")
    if not isinstance(scan, dict): return _unverified("SKSE_SCAN_MISSING", dll=FACE_FIX_DLL)
    for item in scan.get("dlls") or []:
        if isinstance(item, dict) and str(item.get("dll", "")).lower() == FACE_FIX_DLL:
            eff = item.get("effective") is True
            return {"status": "PASS" if eff else "FAIL", "reason": "FACE_FIX_DLL_EFFECTIVE" if eff else "FACE_FIX_DLL_NOT_EFFECTIVE", "dll": item.get("dll"), "mod": item.get("mod"), "effective": eff, "log_status": (item.get("log_evidence") or {}).get("status")}
    return {"status": "FAIL", "reason": "FACE_FIX_DLL_MISSING", "dll": FACE_FIX_DLL}
def nvidia_smi_used_mib(run=subprocess.run):
    def _q():
        out = run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
        vals = [int(ln.strip()) for ln in out.stdout.splitlines() if ln.strip().isdigit()] if out.returncode == 0 else []
        return max(vals) if vals else None
    return _try_or(_q, None, Exception)
def dxgi_used_mib():
    """Live local VRAM usage in MiB via DXGI IDXGIAdapter3::QueryVideoMemoryInfo (works on NVIDIA, AMD, and Intel)."""
    def _q():
        import ctypes, modops_hardware as hw
        class _VMI(ctypes.Structure): _fields_ = [("budget", ctypes.c_uint64), ("usage", ctypes.c_uint64), ("avail", ctypes.c_uint64), ("res", ctypes.c_uint64)]
        best, b = None, hw.DxgiDisplayBackend()
        for _, ad in b._adapters():
            d, a3 = hw.ADAPTER_DESC3(), ctypes.c_void_p()
            if hw._com(ad, 18, ctypes.POINTER(hw.ADAPTER_DESC3))(ad, ctypes.byref(d)) < 0 or d.vendor == hw.SOFTWARE_VENDOR or d.flags & hw.FLAG3_SOFTWARE: continue
            if hw._com(ad, 0, ctypes.POINTER(hw.GUID), ctypes.POINTER(ctypes.c_void_p))(ad, ctypes.byref(hw._guid("{645967A4-1392-4310-A798-8053CE3E93FD}")), ctypes.byref(a3)) >= 0:
                try:
                    info = _VMI()
                    if hw._com(a3, 14, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(_VMI))(a3, 0, 0, ctypes.byref(info)) >= 0:
                        mib = int(info.usage // (1024 * 1024))
                        best = mib if best is None else max(best, mib)
                finally: hw._release(a3)
        return best
    return _try_or(_q, None, Exception)
def gpu_vram_used_mib(run=subprocess.run): return v if (v := nvidia_smi_used_mib(run)) is not None else dxgi_used_mib()
class VramMonitor:
    def __init__(self, query=gpu_vram_used_mib, *, interval_s=3.0, sleep=time.sleep):
        self.query, self.interval_s, self.sleep = query, interval_s, sleep
        self.baseline_mib = self.peak_mib = self._thread = None
        self.samples, self._stop = 0, threading.Event()
    def take_baseline(self):
        self.baseline_mib = self.query()
        return self.baseline_mib
    def sample(self):
        if (value := self.query()) is not None:
            self.samples += 1
            self.peak_mib = value if self.peak_mib is None else max(self.peak_mib, value)
        return value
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
    keys = ("perf_frames", "perf_seconds", "perf_median_fps", "perf_p1_low_fps", "perf_avg_fps", "perf_max_frame_ms")
    return {k[5:]: reply[k] for k in keys} if isinstance(reply, dict) and reply.get("ok") is True and all(_num(reply.get(k)) for k in keys) else None
def perf_floors(frame_generation): return (PERF_FG_MEDIAN_FPS_MIN, PERF_FG_P1_LOW_FPS_MIN) if frame_generation is True else (PERF_MEDIAN_FPS_MIN, PERF_P1_LOW_FPS_MIN)
def _frame_failure(frames, median, frame_generation, *, avg=None):
    median_min, low_min = perf_floors(frame_generation)
    if median < median_min: return "PERF_MEDIAN_FPS_BELOW_%d" % median_min
    if _num(avg := avg if _num(avg) else frames.get("avg_fps")) and avg > median_min: return None  # sustained average: isolated loading spikes are report-only
    if frames["p1_low_fps"] < low_min: return "PERF_P1_LOW_FPS_BELOW_%d" % low_min
    return ("PERF_HITCH_ABOVE_%dMS" % PERF_HITCH_MAX_MS) if frames["max_frame_ms"] > PERF_HITCH_MAX_MS else ("PERF_MEDIAN_FPS_BELOW_%d" % median_min) if _num(avg) and avg < median_min else None
def evaluate_perf(frames, monitor, active=None, frame_generation=None):
    median_min, low_min = perf_floors(frame_generation)
    out = _unverified("PERF_NOT_RUN", target_seconds=PERF_SECONDS_TARGET, frame_generation=frame_generation, gates={"median_fps_min": median_min, "p1_low_fps_min": low_min, "max_frame_ms": PERF_HITCH_MAX_MS, "vram_delta_max_mib": PERF_VRAM_DELTA_MAX_MIB})
    if frames is None or not frames.get("frames"): return dict(out, reason="PERF_SAMPLE_UNAVAILABLE")
    base, peak = monitor.baseline_mib, monitor.peak_mib
    out.update(frame_time=dict(frames), vram={"baseline_mib": base, "peak_mib": peak, "samples": monitor.samples, "delta_mib": (peak - base) if base is not None and peak is not None else None})
    if frames.get("seconds", 0) < PERF_MIN_SECONDS: return dict(out, reason="PERF_SAMPLE_TOO_SHORT")
    median, avg = frames["median_fps"], frames.get("avg_fps")
    if isinstance(active, dict) and _num(active.get("avg_fps")) and active.get("frames"): avg = min(avg, active["avg_fps"]) if _num(avg) else active["avg_fps"]
    if isinstance(active, dict) and _num(active.get("median_fps")) and active.get("frames"):
        out["median_fps_active"] = active["median_fps"]
        median = min(median, active["median_fps"])
    out.update(median_fps_gated=median, **({"avg_fps_gated": avg} if _num(avg) else {}))
    failure, delta = _frame_failure(frames, median, frame_generation, avg=avg), out["vram"]["delta_mib"]
    if not failure and (frames["p1_low_fps"] < low_min or frames["max_frame_ms"] > PERF_HITCH_MAX_MS): out["spike_exempted"] = True
    if failure: out.update(status="FAIL", reason=failure)
    elif delta is None: out["reason"] = "PERF_VRAM_UNAVAILABLE"
    elif delta >= PERF_VRAM_DELTA_MAX_MIB: out.update(status="FAIL", reason="PERF_VRAM_DELTA_ABOVE_27GB")
    else: out.update(status="PASS", reason="PERF_GATES_MET")
    return out
def evaluate_vista_perf(frames, locked, frame_generation=None):
    out = _unverified("PERF_VISTA_NOT_RUN", frame_generation=frame_generation)
    if not isinstance(locked, dict) or locked.get("ok") is not True or locked.get("vista_locked") is not True: return dict(out, reason="PERF_VISTA_LOCK_UNCONFIRMED")
    out.update(weather=locked.get("vista_weather"), game_hour=locked.get("vista_hour"))
    if frames is None or not frames.get("frames"): return dict(out, reason="PERF_VISTA_SAMPLE_UNAVAILABLE")
    out["frame_time"] = dict(frames)
    if frames.get("seconds", 0) < PERF_VISTA_MIN_SECONDS: return dict(out, reason="PERF_VISTA_SAMPLE_TOO_SHORT")
    if not (failure := _frame_failure(frames, frames["median_fps"], frame_generation)) and (frames["p1_low_fps"] < perf_floors(frame_generation)[1] or frames["max_frame_ms"] > PERF_HITCH_MAX_MS): out["spike_exempted"] = True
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
        result.update(status="PASS", reason="COMBAT_PASS_EXCEPT_REPORT_ONLY_" + "_".join(open_rows).upper() if open_rows else "ALL_COMBAT_ROWS_NATIVE_PASS")
def world_gate(res, *, combat_vision=None):
    reasons, combat, perf, fix = [], res.get("combat_qa"), res.get("perf"), res.get("face_discoloration_fix")
    if not isinstance(combat, dict) or combat.get("status") != "PASS": reasons.append("COMBAT_QA_" + str((combat or {}).get("reason") or "MISSING"))
    if not isinstance(perf, dict): reasons.append("PERF_MISSING")
    elif perf.get("status") != "PASS": reasons.append(str(perf.get("reason") or "PERF_MISSING"))
    if not isinstance(fix, dict) or fix.get("status") != "PASS": reasons.append("FACE_FIX_" + str((fix or {}).get("reason") or "MISSING"))
    vision = combat_vision if isinstance(combat_vision, dict) else res.get("combat_vision") or {}
    reasons += [f"COMBAT_{((v.get('answer') or {}).get('choice') or 't_pose').upper()}_DETECTED_{k[6:].upper()}" for k, v in vision.items() if k.startswith("tpose-") and (v or {}).get("status") == "FAIL"]
    return ";".join(reasons) or None
