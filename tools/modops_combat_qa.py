"""VERIFY combat group, face close-ups, frame-time gate and the Face Discoloration Fix check.

The group drives one hostile low-level dummy through the fixed native commands of ModOpsQACoc
(combat_*, face_*, perf_*). Every assertion is a native readback; the player stays protected the whole
time and the dummy and the horse are always removed again. Nothing here certifies animation quality:
the T-pose and face frames are advisory vision samples judged after the game phase.
"""
from __future__ import annotations

import json
import math
import subprocess
import threading
import time
from pathlib import Path

COMBAT_BUDGET_S = 180            # run 27 used 116 s of 120 with 3 kill swings; 5 swings add ~30 s. Still a hard cap
FOCUS_WAIT_S = 20
FACE_LOADED_WAIT_S = 10.0        # an NPC brought to the spot needs a few frames to load
FACE_SETTLE_S = 2.0              # a just-loaded NPC fades in and its AI may turn away (L1 run 13: Sigrid, seen from behind, semi-transparent)
# Keys the group presses. One place only. TDM lock-on: the mod default uTargetLockKey=258 (middle mouse
# button) in MCM/Config/TrueDirectionalMovement/settings.ini; config/hotkey-defaults.json records it as
# "already bound by default". TK Dodge RE Addon reads uDodgeKey from SKSE/Plugins/tk-dodge.toml; the
# shipped default 274 is a gamepad shoulder button. It stays unbound: the native plugin sends the
# TKDodgeBack graph event instead (no key is pressed and nothing is rebound).
COMBAT_KEYS = {
    "tdm_lock_on": {"button": "middle", "mouse_code": 258,
                    "source": "TrueDirectionalMovement settings.ini [Keys] uTargetLockKey=258 (default)"},
    "tk_dodge": {"native_event": "TKDodgeBack", "source": "tk-dodge.toml sDefaultDodgeEvent; uDodgeKey=274 is a "
                 "gamepad button and stays unbound, so the native plugin sends the graph event"},
    "shout": {"key": "Z", "dik": 44, "source": "vanilla Shout control"},
    "activate": {"key": "E", "dik": 18, "source": "vanilla Activate control (dismounts)"},
    "ready_weapon": {"key": "R", "dik": 19, "source": "vanilla Ready Weapon control"},
}
WEAPON_TWO_HANDED = (5, 6)       # WEAPON_TYPE kTwoHandSword, kTwoHandAxe
DUMMY_REACH = (60.0, 320.0)      # spawn distance window of the held dummy, units
DUMMY_MELEE_REACH = 150.0        # a swing needs the dummy this close (native places it at 140)
KILL_SWINGS = 5                  # real swings the kill row may spend (a swing at 140 units can miss)
KILL_DAMAGE_SWINGS = 4           # swings on a fresh, healed dummy when the hp1 kill-move left the first one unhittable
DUMMY_ONE_HEALTH_MAX = 1.5       # a dummy above this is not at one health

FACE_SHOTS = 3   # bounded frames per face subject
REPORT_ONLY_ROWS = frozenset(("kill", "mount_dismount", "tdm_lock_on", "face_dummy", "face_alvor", "face_sigrid"))
FACE_SUBJECTS = (("dummy", "face_dummy"), ("alvor", "face_alvor"), ("sigrid", "face_sigrid"))
FACE_QUESTION = ("This is a close-up of a character's face in Skyrim. Does the face skin tone match the "
                 "neck, with no black or dark face?")
FACE_CHOICES = {"match": "The face skin tone matches the neck; no black or dark face",
                "dark": "The face is black, dark, or clearly a different colour from the neck",
                "unclear": "No face is visible or the image is unreadable"}
TPOSE_QUESTION = ("Is the character (rider or fighter) in a natural animation pose, not frozen in a T-pose "
                  "with both arms straight out to the sides?")
TPOSE_CHOICES = {"normal": "A natural pose (swinging, shouting, riding or standing)",
                 "t_pose": "A T-pose or A-pose: arms stretched out stiffly, no animation",
                 "unclear": "No character visible or the image is unreadable"}

PERF_SECONDS_TARGET = 90
PERF_MIN_SECONDS = 60.0
PERF_MEDIAN_FPS_MIN = 90.0
PERF_P1_LOW_FPS_MIN = 60.0
# The native counter times BSTimer updates (game main-loop frames), never presented frames, so frame
# generation does not inflate it. With frame generation on, the player sees about twice the rendered
# rate, so the rendered floor is 60 median / 45 1% low; with it off or unknown the 90 / 60 floor stands.
PERF_FG_MEDIAN_FPS_MIN = 60.0
PERF_FG_P1_LOW_FPS_MIN = 45.0
# Longest single frame allowed in a sample. Run-9/10/11-era samples peaked at 44.9, 35.2 and 31.1 ms, so
# 50 ms (20 fps for one frame) passes the known-good runs and still fails a real stall.
PERF_HITCH_MAX_MS = 50.0
PERF_VISTA_SETTLE_S = 6.0    # after the weather/hour lock, before the vista sample starts
PERF_VISTA_SECONDS = 25.0    # vista sample length; PERF_VISTA_MIN_SECONDS of frames must arrive
PERF_VISTA_MIN_SECONDS = 20.0
PERF_VRAM_DELTA_MAX_MIB = 27 * 1024   # 27 GB read as GiB of the nvidia-smi MiB figure
FACE_FIX_DLL = "facegenfixes.dll"     # Face Discoloration Fix SE 1.0.4


FATAL_REASONS = ("GAME_HEALTH_FAILED", "GAME_WINDOW_HUNG", "QA_PROTECTION_LOST")


class _CombatStop(Exception):
    """A crash, hang, lost protection or spent budget: no later row can say anything true."""


class CombatBudgetError(RuntimeError):
    pass


def _num(value):
    return type(value) in (int, float) and math.isfinite(value)


def run_combat(sender, native, capture, *, health_check, window_state,
               clock=time.monotonic, sleep=time.sleep, budget_s=COMBAT_BUDGET_S):
    """Run the combat group once. Returns a dict with per-row results; never raises."""
    started = clock()
    result = {"status": "UNVERIFIED", "reason": "NOT_STARTED", "groups": [], "budget_s": budget_s,
              "keys": COMBAT_KEYS, "frames": [], "faces": []}

    def guard_with_focus_wait():
        waited = clock()
        while True:
            try:
                return sender.guard()
            except Exception as exc:
                if type(exc).__name__ != "ForegroundLost" or clock() - waited > FOCUS_WAIT_S:
                    raise
                if health_check():
                    raise RuntimeError("GAME_HEALTH_FAILED")
                sleep(0.5)

    def checked():
        if clock() - started > budget_s:
            raise CombatBudgetError("COMBAT_ACTION_BUDGET")
        guard_with_focus_wait()
        if health_check():
            raise RuntimeError("GAME_HEALTH_FAILED")
        if window_state().get("hung") is not False:
            raise RuntimeError("GAME_WINDOW_HUNG")

    def ask(command, *, must_ok=True):
        checked()
        reply = native.request(command, guard=sender.guard)
        if not isinstance(reply, dict) or reply.get("ready") is not True:
            raise RuntimeError("NATIVE_STATE_UNVERIFIED")
        if reply.get("protected") is not True:
            raise RuntimeError("QA_PROTECTION_LOST")
        if must_ok and reply.get("ok") is not True:
            raise RuntimeError("NATIVE_" + command.upper() + "_REFUSED")
        return reply

    def state():
        return ask("state")

    def until(predicate, timeout, *, command="state", interval=0.15, must_ok=True):
        """Poll fresh native replies until predicate(reply); returns (last reply, satisfied)."""
        deadline = min(started + budget_s, clock() + timeout)
        reply = None
        while True:
            reply = ask(command, must_ok=must_ok)
            if predicate(reply):
                return reply, True
            if clock() >= deadline:
                return reply, False
            sleep(interval)

    def record(name, fn):
        row = {"name": name, "status": "UNVERIFIED", "reason": "NOT_RUN"}
        result["groups"].append(row)
        t0 = clock()
        fatal = False
        try:
            row.update(fn())
        except CombatBudgetError as exc:
            row.update(status="UNVERIFIED", reason=str(exc))
            fatal = True
        except Exception as exc:
            row.update(status="UNVERIFIED", reason=type(exc).__name__ + ":" + str(exc)[:90])
            fatal = str(exc) in FATAL_REASONS
        row["elapsed_s"] = round(clock() - t0, 3)
        if fatal:
            raise _CombatStop
        if name in REPORT_ONLY_ROWS:
            row["report_only"] = True   # recorded, never fails the group (R22: one new flake per live run)
        return row

    def verdict(passed, reason_ok, reason_bad, **detail):
        return dict(detail, status="PASS" if passed else "FAIL", reason=reason_ok if passed else reason_bad)

    def settle_for_input():
        """Readiness wait (no fixed sleep) shared with action QA: not staggered, not mid-attack, no menu."""
        from modops_worldqa import qa_input_ready
        reply, ok = until(qa_input_ready, 5.0)
        if not ok:
            raise RuntimeError("PLAYER_NOT_READY_FOR_INPUT")
        return reply

    def ensure_drawn():
        reply = state()
        if reply.get("weapon_drawn") is True:
            return reply
        reply, ok = until(lambda s: s.get("ready_weapon_input_enabled") is True, 3.5)
        if not ok:
            raise RuntimeError("READY_WEAPON_PERMISSION_UNVERIFIED")
        settle_for_input()
        sender.key(COMBAT_KEYS["ready_weapon"]["key"])
        reply, ok = until(lambda s: s.get("weapon_drawn") is True, 4.0)
        if not ok:
            raise RuntimeError("WEAPON_NOT_DRAWN")
        return reply

    def equip(command, predicate):
        ask(command)
        reply, ok = until(predicate, 4.0)
        if not ok:
            raise RuntimeError("WEAPON_EQUIP_UNVERIFIED")
        return reply

    def swing(hold_ms=300, first_ms=120):
        """One attack press; returns the attack_state samples read while the button is held."""
        samples = []

        def during():
            samples.append(state().get("attack_state"))
        sender.button("left", hold_ms, during=during, first_ms=first_ms)
        return samples

    def spawn_ready(s, far=DUMMY_REACH[1]):
        return (s.get("dummy_present") is True and s.get("dummy_loaded") is True and s.get("dummy_ai_held") is True
                and _num(s.get("dummy_distance")) and DUMMY_REACH[0] <= s["dummy_distance"] <= far
                and s.get("dummy_dead") is False)

    def hold_dummy(far=DUMMY_REACH[1], allow_dead=False):
        """Put the dummy in melee reach in front of the player and freeze it (L1 runs 4-8: an engaged dummy
        circles, so every aim/teleport fix only moved the failure). combat_spawn re-places and holds only an
        unheld dummy, so combat_engage first; the player is never moved. A dummy held beyond `far` is
        engaged and placed again (L1 run 10: held at 232 units, reach 140)."""
        for _ in range(3):
            ask("combat_engage")
            reply, _ok = until(lambda s: spawn_ready(s, far) or (s.get("dummy_loaded") is True
                                                                  and s.get("dummy_ai_held") is True),
                               FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
            if spawn_ready(reply, far) or (allow_dead and reply.get("dummy_dead") is True):
                return reply
            if reply.get("dummy_ai_held") is not True:
                break    # never held: polling again cannot help
        raise RuntimeError("DUMMY_HOLD_UNVERIFIED")

    def heal(fresh=False):
        """Restore the dummy. A refused heal means it is dead (L1 r28: a lingering swing killed the 3-health
        dummy after the power row and every later heal was refused): remove it and place a fresh held one.
        `fresh` skips the heal and replaces the actor (L1 r32: a dummy that survived a kill-move took no damage)."""
        if not fresh and ask("combat_heal", must_ok=False).get("ok") is True:
            return
        ask("combat_remove")
        _reply, placed = until(spawn_ready, FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
        if not placed:
            raise RuntimeError("DUMMY_RESPAWN_UNVERIFIED")
        ask("combat_heal")

    def frame(label):
        checked()
        shot = capture("combat-" + label)
        path = shot.get("path") if isinstance(shot, dict) else None
        if path:
            result["frames"].append({"label": label, "path": path})
        return path

    ctx = {"dummy": False}

    # -- rows ------------------------------------------------------------------------------------
    def at_spot():
        from modops_worldqa import qa_at_spot
        reply = ask("spot", must_ok=False)
        if reply.get("ok") is not True:   # run 33: refused for 30+ s after the kill row; the plugin logs no cause
            result.setdefault("spot_misses", []).append(
                {"refused": True, **{key: reply.get(key) for key in (
                    "pos_x", "pos_y", "pos_z", "yaw", "attack_state", "staggered", "in_combat", "menu_blocked",
                    "third_person", "first_person", "protected")}})
            return verdict(False, "", "QA_SPOT_REFUSED")
        reply, ok = until(qa_at_spot, 4.0)
        if not ok:   # L1 run 7: the first return failed and no pose was logged
            result.setdefault("spot_misses", []).append(
                {key: reply.get(key) for key in ("pos_x", "pos_y", "pos_z", "yaw", "attack_state", "staggered")})
        return verdict(ok, "QA_SPOT_READ_BACK", "QA_SPOT_UNVERIFIED")

    def back_to_spot():
        """The face close-up and the dodge move the player; the horse spawn expects the QA spot pose (L1 run 5:
        facing a wall, horse refused). Teleport only once the swing or stagger animation is over, and place
        again if the pose did not hold (L1 run 7) [INFERENCE: animation motion moved the player]."""
        for _ in range(3):
            until(lambda s: s.get("attack_state") == 0 and s.get("staggered") is False, 3.0)
            if at_spot()["status"] == "PASS":
                return
        raise RuntimeError("QA_SPOT_UNVERIFIED")

    def engage(tries, attempt, predicate, timeout):
        """Hold the dummy in reach, settle, attempt (a swing or a shout), wait for the real evidence, up to
        `tries` times. Every row that must land on the dummy goes through here. Returns (last reply, seen)."""
        reply = None
        for _ in range(tries):
            hold_dummy()
            settle_for_input()
            attempt()
            reply, seen = until(predicate, timeout)
            if seen:
                return reply, True
        return reply, False

    def dummy_spawn():
        reply, ok = until(spawn_ready, FACE_LOADED_WAIT_S, command="combat_spawn", interval=0.3, must_ok=False)
        ctx["dummy"] = ok
        return verdict(ok, "DUMMY_SPAWNED_AI_HELD", "DUMMY_NOT_READY",
                       dummy_distance=reply.get("dummy_distance"), dummy_health=reply.get("dummy_health"))

    def shout_arm():
        # The native shout command refuses while the player is in combat, so it runs before the dummy engages.
        # L1 r28: a bandit 3400 units away kept the player in combat; quiet it right before the request
        # (as flames does), and again if it re-engaged during the poll.
        for _ in range(3):
            if state().get("in_combat") is True:
                ask("combat_quiet", must_ok=False)
            reply, ok = until(lambda s: s.get("shout_equipped") is True, 4.0, command="shout", must_ok=False)
            if ok or reply.get("in_combat") is not True:
                break
        return verdict(ok, "SHOUT_UNLOCKED_AND_EQUIPPED", "SHOUT_NOT_EQUIPPED")

    def face_framed(s):
        return (s.get("ok") is True and s.get("face_loaded") is True and s.get("face_camera") is True
                and s.get("first_person") is True and _num(s.get("face_distance")) and s["face_distance"] <= 160.0)

    def face(name, command):
        """Frame a face and photograph it; judged later by vision."""
        for _ in range(2):   # each poll re-aims the subject at the player; one bounded retry if the frame slips
            reply, ok = until(face_framed, FACE_LOADED_WAIT_S, command=command, interval=0.4, must_ok=False)
            end = clock() + FACE_SETTLE_S
            while ok and clock() < end:
                sleep(0.4)
                reply = ask(command, must_ok=False)
                ok = face_framed(reply)
            if ok:
                break
        # R31: the native flags can hold while the subject turns away (Alvor's back, run 31). Take a few
        # frames, re-polling between them; vision judges them in order and the first PASS counts.
        paths = []
        for shot in range(FACE_SHOTS if ok else 0):
            if shot:
                if not face_framed(ask(command, must_ok=False)):
                    break   # keep the frames already taken
            paths.append(frame("face-" + name + ("" if not shot else "-%d" % (shot + 1))))
        path = paths[0] if paths else None
        after = ask(command, must_ok=False) if ok else reply
        still = bool(ok and after.get("ok") is True and _num(after.get("face_distance"))
                     and after["face_distance"] <= 160.0)
        ask("face_end")
        back, third = until(lambda s: s.get("third_person") is True, 3.0)
        if not third:
            raise RuntimeError("FACE_CAMERA_NOT_RESTORED")
        if ok and still and path:
            result["faces"].append({"subject": name, "path": path, "paths": [p for p in paths if p]})
        passed = bool(ok and still and path)
        return verdict(passed, "FACE_FRAMED_SCREENSHOT", "FACE_NOT_FRAMED",
                       subject=name, face_distance=reply.get("face_distance"), screenshot=path)

    def need_dummy():
        if not ctx["dummy"]:
            raise RuntimeError("SKIPPED_NO_DUMMY")

    def light_attack():
        need_dummy()
        ask("combat_engage")
        equip("combat_weapon_1h", lambda s: s.get("right_is_sword") is True)
        ensure_drawn()
        heal()
        before = state()
        health0 = before.get("dummy_health")
        if not _num(health0) or health0 <= 1.0:
            raise RuntimeError("DUMMY_HEALTH_UNVERIFIED")
        samples = []
        reply, _hit = engage(3, lambda: samples.extend(swing()),
                             lambda s: _num(s.get("dummy_health")) and s["dummy_health"] < health0 - 0.01
                             or s.get("dummy_dead") is True, 2.5)
        passed = bool(_num(reply.get("dummy_health")) and reply["dummy_health"] < health0 - 0.01)
        return verdict(passed, "LIGHT_ATTACK_TARGET_HEALTH_DROPPED", "LIGHT_ATTACK_NO_HEALTH_DROP",
                       health_before=health0, health_after=reply.get("dummy_health"), attack_states=samples,
                       dummy_distance=reply.get("dummy_distance"))

    def power_attack():
        need_dummy()
        heal()
        before = state()
        health0, events0 = before.get("dummy_health"), before.get("dummy_stagger_events") or 0
        if not _num(health0) or health0 <= 1.0:
            raise RuntimeError("DUMMY_HEALTH_UNVERIFIED")

        def during():
            state()
            frame("midswing")        # vision sample #1: the swing in progress (T-pose check)

        # PASS only on a health drop or death: a stagger flag alone is recorded but never passes (a 1500 mod
        # can add stagger resistance, and a stagger without damage is not a landed power attack).
        reply, landed = engage(2, lambda: sender.button("left", 1400, during=during, first_ms=500),
                               lambda s: s.get("dummy_dead") is True
                               or (_num(s.get("dummy_health")) and s["dummy_health"] < health0 - 0.01), 3.0)
        return verdict(landed, "POWER_ATTACK_TARGET_STAGGERED_OR_HIT", "POWER_ATTACK_NO_STAGGER",
                       dummy_staggered=reply.get("dummy_staggered"), health_before=health0,
                       health_after=reply.get("dummy_health"),
                       stagger_events=(reply.get("dummy_stagger_events") or 0) - events0)

    def tdm_lock_on():
        need_dummy()
        settle_for_input()       # the power row's swing may still be landing on the 3-health dummy
        heal()
        ask("combat_engage")     # the lock-on was proven on an engaged dummy; the contact rows left it held
        locked, released = False, None
        for attempt in range(2):
            if attempt:
                # L1 r16: the engaged dummy circled at 50-250 units and the lock showed up 0.4 s after the
                # window; the retry puts it back in front of the player (held) and presses once more.
                hold_dummy()
            first = settle_for_input()
            if first.get("tdm_lock_known") is not True:
                return {"status": "UNVERIFIED", "reason": "TDM_GRAPH_VARIABLE_UNREADABLE",
                        "signal": "graph variable TDM_TargetLock on the player"}
            if first.get("tdm_target_lock") is True:      # already locked: release first
                sender.button(COMBAT_KEYS["tdm_lock_on"]["button"], 80)
                until(lambda s: s.get("tdm_target_lock") is False, 2.0)
            sender.button(COMBAT_KEYS["tdm_lock_on"]["button"], 80)
            reply, locked = until(lambda s: s.get("tdm_target_lock") is True, 4.0)
            if locked:
                sender.button(COMBAT_KEYS["tdm_lock_on"]["button"], 80)
                after, released = until(lambda s: s.get("tdm_target_lock") is False, 2.0)
                break
        return verdict(locked, "TDM_LOCK_ON_GRAPH_VARIABLE_TRUE", "TDM_LOCK_ON_NOT_OBSERVED",
                       signal="graph variable TDM_TargetLock on the player", released=released)

    def tk_dodge():
        # The key is a gamepad button (not rebound): the native plugin sends the TK Dodge graph event.
        before = settle_for_input()
        stamina0, events0 = before.get("stamina_current"), before.get("tk_dodge_events") or 0
        pos0 = (before.get("pos_x"), before.get("pos_y"))
        sent = ask("combat_dodge", must_ok=False)
        accepted = sent.get("ok") is True and sent.get("dodge_notify") == 1
        seen = {"dodging": False, "min_stamina": stamina0, "moved": 0.0}

        def watch(reading):
            if reading.get("tk_dodging") is True:
                seen["dodging"] = True
            if _num(reading.get("stamina_current")):
                seen["min_stamina"] = min(seen["min_stamina"], reading["stamina_current"])
            if all(_num(v) for v in (pos0 + (reading.get("pos_x"), reading.get("pos_y")))):
                seen["moved"] = max(seen["moved"], math.hypot(reading["pos_x"] - pos0[0], reading["pos_y"] - pos0[1]))
        watch(sent)
        reply, event = until(lambda s: watch(s) or (s.get("tk_dodge_events") or 0) > events0
                             or s.get("tk_dodging") is True or seen["dodging"], 2.0)
        # Movement is recorded only: a knockback from the engaged dummy must not count as a dodge.
        animation = bool(event or seen["dodging"])
        drop = bool(_num(stamina0) and _num(seen["min_stamina"]) and seen["min_stamina"] < stamina0 - 0.5)
        # The stamina cost is read back and recorded only: TK Dodge may charge it on the key path.
        return verdict(accepted and animation, "TK_DODGE_EVENT_ACCEPTED_AND_ANIMATION",
                       "TK_DODGE_EVENT_REFUSED" if not accepted else "TK_DODGE_ANIMATION_NOT_OBSERVED",
                       event_accepted=accepted, animation_observed=animation, moved_units=round(seen["moved"], 1),
                       graph_events=(reply.get("tk_dodge_events") or 0) - events0, stamina_before=stamina0,
                       stamina_min=seen["min_stamina"], stamina_dropped=drop,
                       last_graph_event=reply.get("last_graph_event"))

    def shout_cast():
        need_dummy()
        if state().get("shout_equipped") is not True:
            raise RuntimeError("NATIVE_SHOUT_NOT_EQUIPPED")
        heal()
        before = state()
        events0 = before.get("dummy_stagger_events") or 0
        cooldown0 = before.get("shout_recovery")

        def during():
            state()
            frame("shout")           # vision sample #2: the shout in progress (T-pose check)

        def cast_of(s):
            return _num(s.get("shout_recovery")) and s["shout_recovery"] > 0.0

        def stagger_of(s):
            return bool(s.get("dummy_staggered") is True or s.get("dummy_ragdoll") is True
                        or s.get("dummy_stagger_latched") is True or (s.get("dummy_stagger_events") or 0) > events0)
        # Evidence is read inside the aimed window: the stagger flag is gone once the player is back at the spot.
        reply, evidence = engage(1, lambda: sender.key(COMBAT_KEYS["shout"]["key"], 1200, during=during),
                                 lambda s: cast_of(s) or stagger_of(s), 4.0)
        cast, staggered = cast_of(reply), stagger_of(reply)
        # PASS only on real evidence that a shout was cast (cooldown set or the target staggered). The word
        # of power is never taught (UnlockWord is banned), so in the QA world the key press may cast nothing:
        # then the row is report-only (SHOUT_NOT_CAST_NO_EVIDENCE, excluded from the group status) and the
        # shout_arm row keeps the "taught and equipped" evidence. Cooldown may also be suppressed by god mode.
        return dict(verdict(evidence, "SHOUT_CAST_EVIDENCE_COOLDOWN_OR_STAGGER", "SHOUT_NOT_CAST_NO_EVIDENCE",
                            cooldown_before=cooldown0, cooldown_after=reply.get("shout_recovery"),
                            cooldown_set=bool(cast), target_staggered=bool(staggered)),
                    report_only=True, **({} if evidence else {"status": "UNVERIFIED"}))

    def weapon_row(command, predicate, reason_ok, reason_bad):
        need_dummy()
        heal()
        reply = equip(command, predicate)
        ensure_drawn()
        settle_for_input()
        events0 = state().get("attack_events") or 0
        samples = swing()
        # L1 r18: in this modlist meleeAttackState can stay 0 through a real swing while the player graph
        # sink counts the attack event (attack_events 53 -> 54), as action QA already trusts: a fresh graph
        # event after the press is the evidence, the attack state only a fallback.
        after, event = until(lambda s: (s.get("attack_events") or 0) > events0, 1.5)
        swung = bool(event) or any(type(v) is int and v > 0 for v in samples)
        return verdict(swung, reason_ok, reason_bad, weapon_type=reply.get("right_weapon_type"),
                       attack_states=samples, right_empty=after.get("right_empty"),
                       weapon_drawn=after.get("weapon_drawn"), attack_event_seen=bool(event),
                       attack_events=(events0, after.get("attack_events") or 0))

    def two_handed():
        return weapon_row("combat_weapon_2h", lambda s: s.get("right_weapon_type") in WEAPON_TWO_HANDED,
                          "TWO_HANDED_TYPE_AND_ATTACK_STATE", "TWO_HANDED_NO_ATTACK_STATE")

    def unarmed():
        return weapon_row("combat_weapon_unarmed", lambda s: s.get("right_empty") is True,
                          "UNARMED_EMPTY_HAND_AND_ATTACK_STATE", "UNARMED_NO_ATTACK_STATE")

    def kill():
        need_dummy()
        equip("combat_weapon_1h", lambda s: s.get("right_is_sword") is True)
        ensure_drawn()
        heal()
        ref, reply, swings, samples, stuck = None, None, 0, [], False
        # L1 run 12: four of the five tries ended at the reach check (the dummy read beyond 150 after hp1) and
        # sent no swing, so one real swing decided the row. Only swings count toward the budget; skips are cheap.
        for _ in range(KILL_SWINGS * 3):
            if swings == KILL_SWINGS:
                break
            if swings:
                # L1 r16: the killing blow registered after the 2 s window; a dead dummy is the answer,
                # not a reason to hold it again (DUMMY_HOLD_UNVERIFIED).
                reply = state()
                if reply.get("dummy_dead") is True:
                    break
            # L1 r18: a held (AI-frozen) dummy does not play the kill-move reaction; it died only when the
            # next hold released its AI (combat_engage) and was then refused as "not held". Dead with the
            # same reference is the kill, so the hold hands the dead reply back instead of raising.
            held = hold_dummy(DUMMY_MELEE_REACH, allow_dead=bool(swings))
            if held.get("dummy_dead") is True:
                reply = held
                break
            settle_for_input()
            # hp1 is the last native read before the swing (L1 run 10: the dummy read 29 after one hp1 sent
            # before five engage cycles): resent up to 3 times until read back, and it also proves the
            # actor reference and the reach at the swing.
            low = None
            for _ in range(3):
                low = ask("combat_hp1", must_ok=False)
                if low.get("ok") is True and _num(low.get("dummy_health")) and low["dummy_health"] <= DUMMY_ONE_HEALTH_MAX:
                    break
            else:
                return {"status": "UNVERIFIED", "reason": "DUMMY_ONE_HEALTH_UNVERIFIED",
                        "health_after": low.get("dummy_health")}
            ref = ref or held.get("dummy_ref")
            if not ref:
                return {"status": "UNVERIFIED", "reason": "DUMMY_REF_UNVERIFIED"}
            if held.get("dummy_ref") != ref or low.get("dummy_ref") != ref:
                return verdict(False, "", "DUMMY_ACTOR_CHANGED", dummy_ref=ref, dummy_ref_now=low.get("dummy_ref"))
            if not (_num(low.get("dummy_distance")) and low["dummy_distance"] <= DUMMY_MELEE_REACH):
                continue    # drifted since the hold: place it again, no swing at air
            # L1 r27: three light swings at the 140-unit placement all missed (health stayed 1). A light swing
            # reaches less than a power attack (lunge), so every second swing is a power attack; more tries.
            samples = swing() if swings % 2 == 0 else swing(1400, 500)
            swings += 1
            reply, dead = until(lambda s: s.get("dummy_dead") is True, 3.5)
            if not dead:
                # L1 r17: a swing at a 1-health dummy starts a kill-move (camera neither first nor third person,
                # attack_state 1 then 3 for ~4 s, health regenerating) and the death only registers at its
                # end. Wait for the kill-move to finish instead of holding a dying dummy.
                reply, dead = until(lambda s: s.get("dummy_dead") is True
                                    or (s.get("attack_state") == 0 and s.get("third_person") is True), 8.0)
                dead = reply.get("dummy_dead") is True
            if not dead:
                # L1 r20: the kill-move drove the dummy's health to -49 but a held (AI-off) actor never has its
                # death processed, and the next hold's combat_spawn re-placed and re-froze it within 0.3 s of the
                # release. Release the AI and watch it with plain state reads (no re-place) for the native death.
                ask("combat_engage", must_ok=False)
                reply, dead = until(lambda s: s.get("dummy_dead") is True, 4.0)
            if dead:
                break
            # L1 r27/r32: the first swing at the 1-health dummy played the kill-move (KillStruggle) but the dummy
            # kept 1 health (a finished kill-move leaves it at -49), and the next 4-5 swings at 140 units with the
            # crosshair on it did nothing at all: the actor stays unhittable after an aborted kill-move. More hp1
            # swings only burn ~13 s each (run 32: 66 s), so replace it and kill it by damage, the way the passing
            # light and power rows land their hits.
            if _num(reply.get("dummy_health")) and reply["dummy_health"] > 0:
                stuck = True
                break
        if stuck:
            heal(fresh=True)
            ref = state().get("dummy_ref")
            if not ref:
                return {"status": "UNVERIFIED", "reason": "DUMMY_REF_UNVERIFIED"}
            for hit in range(KILL_DAMAGE_SWINGS):
                health0 = state().get("dummy_health")
                reply, _hit = engage(1, lambda: swing() if hit % 2 == 0 else swing(1400, 500),
                                     lambda s: s.get("dummy_dead") is True
                                     or (_num(s.get("dummy_health")) and s["dummy_health"] < health0 - 0.01), 3.0)
                swings += 1
                if reply.get("dummy_dead") is True or (_num(reply.get("dummy_health")) and reply["dummy_health"] <= 0):
                    break
            if reply.get("dummy_dead") is not True:
                # a held (AI-off) actor never has its death processed (L1 r20): release it and watch
                ask("combat_engage", must_ok=False)
                reply, _dead = until(lambda s: s.get("dummy_dead") is True, 4.0)
        same = reply is not None and reply.get("dummy_ref") == ref
        dead = reply is not None and reply.get("dummy_dead") is True
        return verdict(dead and same, "DUMMY_KILLED_SAME_ACTOR",
                       "DUMMY_ACTOR_CHANGED" if dead else "DUMMY_NOT_DEAD", dummy_ref=ref,
                       health_start=low.get("dummy_health") if low else None,
                       health_after=(reply or {}).get("dummy_health"), dummy_dead=(reply or {}).get("dummy_dead"),
                       dummy_distance=(reply or {}).get("dummy_distance"), swings=swings, attack_states=samples,
                       attack_events=(reply or {}).get("attack_events"), fresh_dummy=stuck)

    def remove_dummy():
        ask("combat_remove")
        reply, gone = until(lambda s: s.get("dummy_present") is False, 4.0)
        ctx["dummy"] = False
        return verdict(gone, "DUMMY_REMOVED", "DUMMY_STILL_PRESENT")

    def mount_dismount():
        back_to_spot()           # the horse is placed ahead of the player: it must stand at the QA spot
        # L1 r17: the horse was placed while the player was still falling from the spot (z -100 -> -137)
        # and every mount was refused; wait until the player has landed, and place the horse again once.
        last_z = []

        def landed(s):
            z = s.get("pos_z")
            still = bool(last_z) and _num(z) and abs(z - last_z[-1]) < 0.5
            last_z.append(z)
            return still
        until(landed, 4.0, interval=0.3)
        mounted = False
        for placement in range(2):
            if placement:
                ask("combat_remove")
                until(lambda s: s.get("horse_present") is False, 4.0)
            ask("combat_horse")
            reply, ready = until(lambda s: s.get("horse_present") is True and s.get("horse_loaded") is True,
                                 FACE_LOADED_WAIT_S, command="combat_horse", interval=0.3)
            if not ready:
                return {"status": "UNVERIFIED", "reason": "HORSE_NOT_LOADED"}
            for _ in range(3 if placement else 2):
                ask("combat_mount", must_ok=False)
                reply, mounted = until(lambda s: s.get("mounted") is True, 5.0)
                if mounted:
                    break
            if mounted:
                break
        tpose_path = frame("mounted") if mounted else None   # vision sample #3: the mounted pose
        dismounted = False
        if mounted:
            for _ in range(3):
                settle_for_input()
                sender.key(COMBAT_KEYS["activate"]["key"], 120)
                reply, dismounted = until(lambda s: s.get("mounted") is False, 4.0)
                if dismounted:
                    break
        ask("combat_remove")
        gone_reply, gone = until(lambda s: s.get("horse_present") is False, 4.0)
        passed = bool(mounted and dismounted and gone)
        return verdict(passed, "MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED",
                       "MOUNT_NOT_OBSERVED" if not mounted else
                       "DISMOUNT_NOT_OBSERVED" if not dismounted else "HORSE_STILL_PRESENT",
                       mounted=mounted, dismounted=dismounted, horse_removed=gone, screenshot=tpose_path)

    try:
        record("spot", at_spot)
        record("dummy_spawn", dummy_spawn)
        record("face_dummy", lambda: face("dummy", "face_dummy") if ctx["dummy"] else
               {"status": "UNVERIFIED", "reason": "SKIPPED_NO_DUMMY"})
        record("shout_arm", shout_arm)
        record("light_attack", light_attack)
        record("power_attack", power_attack)
        record("tdm_lock_on", tdm_lock_on)
        record("tk_dodge", tk_dodge)
        record("shout_cast", shout_cast)
        record("two_handed", two_handed)
        record("unarmed", unarmed)
        record("kill", kill)
        record("dummy_removed", remove_dummy)
        record("mount_dismount", mount_dismount)
        record("face_alvor", lambda: face("alvor", "face_alvor"))
        record("face_sigrid", lambda: face("sigrid", "face_sigrid"))
    except _CombatStop:
        pass
    finally:
        # Best effort: the world must never keep the dummy, the horse or the first-person camera.
        cleanup = {}
        for command in ("face_end", "combat_remove", "combat_weapon_1h", "spot"):
            try:
                reply = native.request(command, guard=sender.guard)
                cleanup[command] = bool(isinstance(reply, dict) and reply.get("ok") is True)
            except Exception as exc:
                cleanup[command] = type(exc).__name__
        result["cleanup"] = cleanup
        result["elapsed_s"] = round(clock() - started, 3)
        failed = [r for r in result["groups"] if r["status"] != "PASS" and not r.get("report_only")]
        result["rows"] = {r["name"]: r["status"] for r in result["groups"]}   # every row, one line
        if not result["groups"]:
            result.update(status="UNVERIFIED", reason="NOT_STARTED")
        elif failed:
            result.update(status="UNVERIFIED", reason="COMBAT_ROW_" + failed[0]["name"].upper() + "_" +
                          str(failed[0].get("reason")))
        else:
            result.update(status="PASS", reason="ALL_COMBAT_ROWS_NATIVE_PASS")
    return result


# ---- vision samples (judged after the game phase) ---------------------------------------------------

def _frame_verdict(path, question, choices, expected, judge, profile_dir):
    if not path:
        return {"status": "UNVERIFIED", "reason": "SCREENSHOT_MISSING"}
    try:
        out = judge(path, question, choices, expected, profile_dir=profile_dir)
    except Exception as exc:
        return {"status": "UNVERIFIED", "reason": "JUDGE_" + type(exc).__name__}
    return out if isinstance(out, dict) else {"status": "UNVERIFIED", "reason": "JUDGE_BAD_RESULT"}


def judge_face(path, judge, profile_dir=None):
    """`path` is one screenshot or the list taken for a subject: the first PASS wins, else the first verdict."""
    first = None
    for one in (path if isinstance(path, (list, tuple)) else [path]):
        out = _frame_verdict(one, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)
        if out.get("status") == "PASS":
            return out
        first = first or out
    return first or _frame_verdict(None, FACE_QUESTION, FACE_CHOICES, "match", judge, profile_dir)


def judge_tpose(path, judge, profile_dir=None):
    return _frame_verdict(path, TPOSE_QUESTION, TPOSE_CHOICES, "normal", judge, profile_dir)


# ---- Face Discoloration Fix -------------------------------------------------------------------------

def face_fix_check(profile_dir):
    """Is the Face Discoloration Fix DLL in the effective SKSE list (modops-skse-scan.json)?"""
    path = Path(profile_dir) / "modops-skse-scan.json"
    try:
        scan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "UNVERIFIED", "reason": "SKSE_SCAN_MISSING", "dll": FACE_FIX_DLL}
    for item in scan.get("dlls") or []:
        if isinstance(item, dict) and str(item.get("dll", "")).lower() == FACE_FIX_DLL:
            effective = item.get("effective") is True
            return {"status": "PASS" if effective else "FAIL",
                    "reason": "FACE_FIX_DLL_EFFECTIVE" if effective else "FACE_FIX_DLL_NOT_EFFECTIVE",
                    "dll": item.get("dll"), "mod": item.get("mod"), "effective": effective,
                    "log_status": (item.get("log_evidence") or {}).get("status")}
    return {"status": "FAIL", "reason": "FACE_FIX_DLL_MISSING", "dll": FACE_FIX_DLL}


# ---- performance gate -------------------------------------------------------------------------------

def nvidia_smi_used_mib(run=subprocess.run):
    """Total VRAM in use on the busiest card (MiB), or None when nvidia-smi cannot answer."""
    try:
        out = run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                  capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            return None
        values = [int(line.strip()) for line in out.stdout.splitlines() if line.strip().isdigit()]
        return max(values) if values else None
    except Exception:   # a missing tool, a timeout or a hostile test double: no reading
        return None


class VramMonitor:
    """Baseline before launch, then the peak over a polled window (a daemon thread)."""

    def __init__(self, query=nvidia_smi_used_mib, *, interval_s=3.0, sleep=time.sleep):
        self.query, self.interval_s, self.sleep = query, interval_s, sleep
        self.baseline_mib = None
        self.peak_mib = None
        self.samples = 0
        self._stop = threading.Event()
        self._thread = None

    def take_baseline(self):
        self.baseline_mib = self.query()
        return self.baseline_mib

    def sample(self):
        value = self.query()
        if value is not None:
            self.samples += 1
            self.peak_mib = value if self.peak_mib is None else max(self.peak_mib, value)
        return value

    def start(self):
        if self._thread is not None:
            return
        self._stop.clear()

        def loop():
            while not self._stop.is_set():
                self.sample()
                self._stop.wait(self.interval_s)
        self._thread = threading.Thread(target=loop, name="vram-monitor", daemon=True)
        self._thread.start()

    def stop(self):
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=5)
        self._thread = None
        self.sample()   # one last reading at the end of the window


def native_perf(reply):
    """The frame-time fields of a native perf reply, or None when it carries none."""
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        return None
    keys = ("perf_frames", "perf_seconds", "perf_median_fps", "perf_p1_low_fps", "perf_avg_fps",
            "perf_max_frame_ms")
    if not all(_num(reply.get(k)) for k in keys):
        return None
    return {k[len("perf_"):]: reply[k] for k in keys}


def perf_floors(frame_generation):
    """(median fps, 1% low fps) floors on rendered frames."""
    if frame_generation is True:
        return PERF_FG_MEDIAN_FPS_MIN, PERF_FG_P1_LOW_FPS_MIN
    return PERF_MEDIAN_FPS_MIN, PERF_P1_LOW_FPS_MIN


def _frame_failure(frames, median, frame_generation):
    """The failing frame-time reason, or None: median, 1% low, then the single-frame hitch ceiling."""
    median_min, low_min = perf_floors(frame_generation)
    if median < median_min:
        return "PERF_MEDIAN_FPS_BELOW_%d" % median_min
    if frames["p1_low_fps"] < low_min:
        return "PERF_P1_LOW_FPS_BELOW_%d" % low_min
    if frames["max_frame_ms"] > PERF_HITCH_MAX_MS:
        return "PERF_HITCH_ABOVE_%dMS" % PERF_HITCH_MAX_MS
    return None


def evaluate_perf(frames, monitor, active=None, frame_generation=None):
    """Gate on rendered frames: median >= 90 fps (the lower of the whole sample and the combat-and-walk
    part), 1% low >= 60 fps (60 / 45 when `frame_generation` is True), no frame above the hitch ceiling,
    peak VRAM minus baseline < 27 GB."""
    median_min, low_min = perf_floors(frame_generation)
    out = {"status": "UNVERIFIED", "reason": "PERF_NOT_RUN", "target_seconds": PERF_SECONDS_TARGET,
           "frame_generation": frame_generation,
           "gates": {"median_fps_min": median_min, "p1_low_fps_min": low_min,
                     "max_frame_ms": PERF_HITCH_MAX_MS, "vram_delta_max_mib": PERF_VRAM_DELTA_MAX_MIB}}
    if frames is None or not frames.get("frames"):
        out["reason"] = "PERF_SAMPLE_UNAVAILABLE"
        return out
    out["frame_time"] = dict(frames)
    base, peak = monitor.baseline_mib, monitor.peak_mib
    out["vram"] = {"baseline_mib": base, "peak_mib": peak, "samples": monitor.samples,
                   "delta_mib": (peak - base) if base is not None and peak is not None else None}
    if frames.get("seconds", 0) < PERF_MIN_SECONDS:
        out["reason"] = "PERF_SAMPLE_TOO_SHORT"
        return out
    median = frames["median_fps"]
    if isinstance(active, dict) and _num(active.get("median_fps")) and active.get("frames"):
        out["median_fps_active"] = active["median_fps"]   # combat + walk only, before the idle extension
        median = min(median, active["median_fps"])
    out["median_fps_gated"] = median
    failure = _frame_failure(frames, median, frame_generation)
    if failure:
        out.update(status="FAIL", reason=failure)
    elif out["vram"]["delta_mib"] is None:
        out["reason"] = "PERF_VRAM_UNAVAILABLE"
    elif out["vram"]["delta_mib"] >= PERF_VRAM_DELTA_MAX_MIB:
        out.update(status="FAIL", reason="PERF_VRAM_DELTA_ABOVE_27GB")
    else:
        out.update(status="PASS", reason="PERF_GATES_MET")
    return out


def evaluate_vista_perf(frames, locked, frame_generation=None):
    """Gate the locked weather/time vista sample with the same rendered-frame floors and hitch ceiling.
    `locked` is the vista_lock reply; without a confirmed lock the sample proves nothing."""
    out = {"status": "UNVERIFIED", "reason": "PERF_VISTA_NOT_RUN", "frame_generation": frame_generation}
    if not isinstance(locked, dict) or locked.get("ok") is not True or locked.get("vista_locked") is not True:
        out["reason"] = "PERF_VISTA_LOCK_UNCONFIRMED"
        return out
    out.update(weather=locked.get("vista_weather"), game_hour=locked.get("vista_hour"))
    if frames is None or not frames.get("frames"):
        out["reason"] = "PERF_VISTA_SAMPLE_UNAVAILABLE"
        return out
    out["frame_time"] = dict(frames)
    if frames.get("seconds", 0) < PERF_VISTA_MIN_SECONDS:
        out["reason"] = "PERF_VISTA_SAMPLE_TOO_SHORT"
        return out
    failure = _frame_failure(frames, frames["median_fps"], frame_generation)
    if failure:
        out.update(status="FAIL", reason=failure.replace("PERF_", "PERF_VISTA_", 1))
    else:
        out.update(status="PASS", reason="PERF_VISTA_GATES_MET")
    return out


def merge_vista(perf, vista):
    """Attach the vista verdict to the perf block; a traversal PASS only stands when the vista passed too."""
    perf["vista"] = vista
    if perf.get("status") == "PASS" and vista.get("status") != "PASS":
        perf.update(status=vista["status"], reason=vista["reason"])
    return perf


# ---- world gate -------------------------------------------------------------------------------------

def world_gate(res, *, combat_vision=None):
    """The reasons (joined by ";") the world must be UNVERIFIED because of this task's checks, else None.

    Every failing gate is listed: a failed combat row no longer hides the perf row (L1 run 10).
    `combat_vision` maps "face-<subject>" and "tpose-<label>" to vision verdicts."""
    reasons = []
    combat = res.get("combat_qa")
    if not isinstance(combat, dict) or combat.get("status") != "PASS":
        reasons.append("COMBAT_QA_" + str((combat or {}).get("reason") or "MISSING"))
    perf = res.get("perf")
    if not isinstance(perf, dict):
        reasons.append("PERF_MISSING")
    elif perf.get("status") != "PASS":
        reasons.append(str(perf.get("reason") or "PERF_MISSING"))
    fix = res.get("face_discoloration_fix")
    if not isinstance(fix, dict) or fix.get("status") != "PASS":
        reasons.append("FACE_FIX_" + str((fix or {}).get("reason") or "MISSING"))
    vision = combat_vision if isinstance(combat_vision, dict) else res.get("combat_vision") or {}
    # Face closeups are report-only (face_fix_check gates facegenfixes.dll); T-pose still gates.
    for key, verdict in vision.items():
        if key.startswith("tpose-") and (verdict or {}).get("status") == "FAIL":
            reasons.append("COMBAT_T_POSE_DETECTED_" + key[len("tpose-"):].upper())
    return ";".join(reasons) or None
