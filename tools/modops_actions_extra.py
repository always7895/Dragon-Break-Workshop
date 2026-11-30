"""Native-backed samples beyond sword/Flames, without unsafe invented PASS claims."""
from __future__ import annotations

import math
import time

EXTRA_BUDGET_S = 95
FOCUS_WAIT_S = 20
HEALING_ATTEMPTS = 3
HEALING_SAMPLES = 4


def run_extra(sender, native, capture, *, health_check, window_state,
              clock=time.monotonic, sleep=time.sleep, trace=None):
    """Run only a short bounded sample; preserve native QA protection and full restore."""
    started = clock()
    result = {"status": "UNVERIFIED", "groups": [], "budget_s": EXTRA_BUDGET_S,
              "reason": "NOT_STARTED"}

    def _guard_with_focus_wait():
        # A foreign window (terminal, toast) can briefly own the foreground; the
        # focus guardian returns it. Wait a bounded time instead of failing every group.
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
        if clock()-started > EXTRA_BUDGET_S:
            raise TimeoutError("EXTRA_ACTION_BUDGET")
        _guard_with_focus_wait()
        if health_check():
            raise RuntimeError("GAME_HEALTH_FAILED")
        if window_state().get("hung") is not False:
            raise RuntimeError("GAME_WINDOW_HUNG")

    def state(command="state"):
        checked()
        reply = native.request(command, guard=sender.guard)
        if command != "state" and isinstance(reply, dict) and reply.get("ok") is not True and reply.get("in_combat") is True:
            # L1 r28: equipment commands are refused in combat and a far bandit re-engages the player
            # right after any earlier quiet: quiet immediately before the retry (as flames does).
            native.request("combat_quiet", guard=sender.guard)
            reply = native.request(command, guard=sender.guard)
        if not isinstance(reply, dict) or reply.get("ok") is not True or reply.get("ready") is not True:
            raise RuntimeError("NATIVE_STATE_UNVERIFIED")
        return reply

    def record(name, fn):
        group = {"name": name, "status": "UNVERIFIED", "reason": "NOT_RUN"}
        result["groups"].append(group)
        try:
            detail = fn()
            group.update(detail)
            group.setdefault("status", "UNVERIFIED")
        except Exception as exc:
            group.update(status="UNVERIFIED", reason=type(exc).__name__ + ":" + str(exc)[:90])
        return group

    def view(name):
        checked()
        row = capture("action-" + name)
        return row.get("path") if isinstance(row, dict) else None

    def restore_pitch(target, limit=32):
        """Same bounded feedback/overshoot recovery as proven core Action QA.

        Each move is followed by independent native pitch evidence; return
        only when the level target is actually recovered, never on a key count.
        """
        if type(target) not in (int, float) or not math.isfinite(target):
            raise RuntimeError("PITCH_TARGET_UNKNOWN")
        sample = state()
        pixels = 1500
        for _ in range(limit):
            pitch = sample.get("pitch")
            if type(pitch) not in (int, float) or not math.isfinite(pitch):
                raise RuntimeError("PITCH_UNKNOWN")
            err = target - pitch
            if abs(err) <= .13:
                return sample
            step = pixels if err > 0 else -pixels
            sender.mouse(0, step, steps=2)
            update = state()
            after = update.get("pitch")
            if type(after) not in (int, float) or not math.isfinite(after):
                raise RuntimeError("PITCH_UNKNOWN")
            if abs(target-after) >= abs(err):
                sender.mouse(0, -2 * step, steps=2)
                update = state()
                after = update.get("pitch")
                if type(after) not in (int, float) or not math.isfinite(after):
                    raise RuntimeError("PITCH_UNKNOWN")
            if abs(target-after) >= abs(err):
                pixels = max(2, pixels // 2)
            sample = update
        raise RuntimeError("PITCH_NOT_LEVEL")

    def await_native(command, required, *, timeout_s=3.5):
        """A successful request only initiates equipment changes. A later
        fresh native reply must prove all expected fields before game input."""
        current = state(command)
        until = min(started + EXTRA_BUDGET_S, clock() + timeout_s)
        while clock() < until:
            if all(current.get(name) is True for name in required):
                return current
            sleep(.18)
            current = state()
        return current

    def bow():
        beginning = state()
        target = beginning.get("pitch")
        equipped = await_native("bow", ("bow_right", "arrow_current"))
        if equipped.get("bow_right") is not True or equipped.get("arrow_current") is not True:
            return {"status": "UNVERIFIED", "reason": "NATIVE_BOW_EQUIPMENT_UNVERIFIED"}
        if beginning.get("weapon_drawn") is False:
            permissions = await_native("state", ("ready_weapon_input_enabled",))
            if permissions.get("ready_weapon_input_enabled") is not True:
                return {"status": "UNVERIFIED", "reason": "BOW_READY_WEAPON_PERMISSION_UNVERIFIED"}
            sender.key("R")
        armed = await_native("state", ("weapon_drawn",))
        if armed.get("weapon_drawn") is not True:
            return {"status": "UNVERIFIED", "reason": "BOW_NOT_DRAWN"}
        for _ in range(5):
            current = state()
            # Keep the pitch where it is when the native crosshair proof already shows no
            # actor in the line of fire; only otherwise look away (and re-level afterwards).
            if (current.get("pitch") is not None and
                    current.get("aim_actor") is False and current.get("aim_known") is True):
                break
            sender.mouse(0, -1500, steps=8)
        else:
            return {"status": "UNVERIFIED", "reason": "SAFE_BOW_AIM_UNVERIFIED"}
        observations = []
        def during():
            observations.append(state())
        try:
            sender.button("left", 1400, during=during)
        finally:
            restore_pitch(target)
        screen = view("bow_shot")
        exercised = bool(observations and type(observations[0].get("attack_state")) is int
                         and observations[0]["attack_state"] > 0)
        return {"status": "PASS" if exercised and screen else "UNVERIFIED",
                "reason": "BOW_STATE_AND_FRAME" if exercised and screen else
                          "NATIVE_BOW_RELEASE_UNVERIFIED",
                "observed": observations, "screenshot": screen}

    def healing():
        equipped = await_native("healing", ("healing_left",))
        if equipped.get("healing_left") is not True:
            return {"status": "UNVERIFIED", "reason": "NATIVE_HEALING_EQUIPMENT_UNVERIFIED"}
        # A fire-and-forget spell is "casting" only for a short window after the press, so
        # sample natively right after the press (not at 600 ms) and keep sampling a few
        # times; retry the cast a bounded number of times. Proof is the native cast flag.
        observations = []
        cast = False
        for attempt in range(HEALING_ATTEMPTS):
            if attempt:
                again = await_native("healing", ("healing_left",))
                if again.get("healing_left") is not True:
                    break
                sleep(.3)
            def sample():
                nonlocal cast
                for _ in range(HEALING_SAMPLES):
                    reading = state()
                    observations.append(reading)
                    if reading.get("casting_healing") is True:
                        cast = True
                        return
                    sleep(.05)
            sender.button("right", 1400, during=sample, first_ms=120)
            if cast:
                break
        screen = view("healing")
        return {"status": "PASS" if cast and screen else "UNVERIFIED",
                "reason": "HEALING_NATIVE_CAST" if cast and screen else "HEALING_CAST_UNVERIFIED",
                "attempts": attempt + 1, "observed": observations[-HEALING_SAMPLES * 2:],
                "screenshot": screen}

    def sneak():
        before = state()
        if before.get("sneaking") is not False:
            return {"status": "UNVERIFIED", "reason": "SNEAK_INITIAL_STATE_UNVERIFIED"}
        try:
            sender.key("LCtrl")
            active = state()
            screenshot = view("sneak")
        finally:
            sender.key("LCtrl")
        restored = state()
        success = active.get("sneaking") is True and restored.get("sneaking") is False and screenshot
        return {"status": "PASS" if success else "UNVERIFIED",
                "reason": "SNEAK_TRUE_FALSE_NATIVE" if success else "SNEAK_STATE_UNVERIFIED",
                "active": active.get("sneaking"), "restored": restored.get("sneaking"),
                "screenshot": screenshot}

    def shout():
        # Teach and equip a shout in the QA state; the readback is native. The restore
        # command later removes the taught shout and verifies the original selection.
        reply = await_native("shout", ("shout_equipped",))
        if reply.get("shout_equipped") is not True:
            return {"status": "UNVERIFIED", "reason": "NATIVE_SHOUT_NOT_EQUIPPED"}
        return {"status": "PASS", "reason": "SHOUT_TAUGHT_AND_EQUIPPED_NATIVE",
                "shout_equipped": True}

    def activate():
        # Native activation of the nearest free, unlocked container; the menu is then
        # proven open and proven closed again with native readbacks.
        checked()
        reply = native.request("activate", guard=sender.guard)
        if not isinstance(reply, dict) or reply.get("ready") is not True:
            raise RuntimeError("NATIVE_STATE_UNVERIFIED")
        if reply.get("ok") is not True:
            return {"status": "UNVERIFIED", "reason": "NATIVE_DOOR_OR_CONTAINER_NOT_TARGETED"}
        opened = False
        for _ in range(16):
            sleep(.25)
            if state().get("container_menu_open") is True:
                opened = True
                break
        if not opened:
            return {"status": "UNVERIFIED", "reason": "ACTIVATE_MENU_NOT_OPEN"}
        sleep(.3)
        screen = view("activate")
        closed = False
        for _ in range(4):
            sender.key("Escape")
            sleep(.3)
            now = state()
            if now.get("container_menu_open") is False and now.get("menu_blocked") is False:
                closed = True
                break
        if not closed:
            raise RuntimeError("ACTIVATE_CLOSE_UNVERIFIED")
        return {"status": "PASS" if screen else "UNVERIFIED",
                "reason": "ACTIVATE_CONTAINER_OPENED_AND_CLOSED_NATIVE" if screen else
                          "ACTIVATE_SCREENSHOT_MISSING",
                "screenshot": screen}

    def equip():
        reply = await_native("equip", ("shield_worn",))
        worn = reply.get("shield_worn") is True
        return {"status": "PASS" if worn else "UNVERIFIED",
                "reason": "EQUIP_SHIELD_NATIVE_READBACK" if worn else
                          "NATIVE_INVENTORY_SELECTION_NOT_PROVEN",
                "shield_worn": reply.get("shield_worn")}

    record("bow_shot", bow)
    record("restoration_healing", healing)
    record("sneak", sneak)
    record("shout", shout)
    record("activate_door_or_container", activate)
    record("equip_from_inventory", equip)
    def book_prep():
        ready = await_native("book", ("book_available",))
        verified = ready.get("book_available") is True
        return {"status": "PASS" if verified else "UNVERIFIED",
                "reason": "BOOK_READY_IN_INVENTORY" if verified else "NATIVE_BOOK_NOT_AVAILABLE"}
    record("book_prep", book_prep)
    result["elapsed_s"] = round(clock()-started, 3)
    # Only specifically documented native/environment unavailability is an
    # exception authorized by the owner: never label a missing state probe or
    # an executed-but-unverified action as PASS.
    allowed = {
        "shout": {"NATIVE_SHOUT_NOT_EQUIPPED", "NATIVE_SAFE_SHOUT_TARGET_UNVERIFIED"},
        "activate_door_or_container": {"NATIVE_DOOR_OR_CONTAINER_NOT_TARGETED"},
        "equip_from_inventory": {"NATIVE_INVENTORY_SELECTION_NOT_PROVEN"},
    }
    result["exceptions"] = []
    for group in result["groups"]:
        if group["name"] in allowed and group["status"] == "UNVERIFIED" and (
                group["reason"] in allowed[group["name"]]):
            group["status"] = "NATIVE_UNAVAILABLE"
            group["native_reason"] = group["reason"]
            result["exceptions"].append({"name": group["name"],
                                         "native_reason": group["reason"]})
    required = [r for r in result["groups"] if r["name"] != "book_prep"]
    if all(g["status"] in ("PASS", "NATIVE_UNAVAILABLE") for g in required):
        result["status"] = ("PASS_WITH_NATIVE_EXCEPTIONS" if result["exceptions"] else "PASS")
        result["reason"] = ("DOCUMENTED_NATIVE_LIMITATIONS" if result["exceptions"] else
                            "ALL_EXTRA_SAMPLES_NATIVE_PASS")
    else:
        result["status"] = "UNVERIFIED"
        result["reason"] = "EXTRA_CATEGORY_UNVERIFIED"
    return result
