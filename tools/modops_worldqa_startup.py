"""Guarded, fail-closed startup settle gate before native Skyrim action QA.

A quiet startup-script burst (not unrelated low-rate Papyrus background logging)
and several prompt, valid native control replies are mandatory. Foreground may
return passively after a transient OS focus change; never inject input or steal
focus in this gate, and never treat an owner-driven focus change as recoverable.
"""
from __future__ import annotations

import math
import time


def await_action_startup_quiet(
    *,
    read_log_stamp,
    probe_state,
    valid_state,
    guard,
    health_check,
    clock=None,
    sleep=None,
    min_settle_s=25.0,
    quiet_s=10.0,
    max_wait_s=155.0,
    max_reply_s=0.9,
    fast_samples=4,
    sample_interval_s=1.0,
    background_log_rate_bps=2048.0,
    passive_focus_return_s=0.0,
    recover_combat=None,
    combat_recovery_after_s=12.0,
    combat_recovery_cooldown_s=25.0,
    max_combat_recoveries=3,
):
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    started = clock()
    prior_stamp = None
    prior_change_at = None
    quiet_since = None
    consecutive = 0
    samples = []
    focus_pauses = []
    combat_recoveries = []
    combat_streak = 0
    last_combat_recovery_at = None
    last_reply = None
    last_error = None
    status = "UNVERIFIED"
    reason = "STARTUP_QUIET_DEADLINE"

    def recover_focus(exc):
        """Wait for natural return only; fail closed on owner input or timeout."""
        nonlocal last_error, reason, consecutive, quiet_since
        if (passive_focus_return_s <= 0 or
                type(exc).__name__ != "ForegroundLost" or
                getattr(exc, "owner_input_at_loss", None) is not False):
            return False
        from_t = clock()
        until = min(started + max_wait_s, from_t + passive_focus_return_s)
        consecutive = 0
        while clock() < until:
            if health_check():
                reason = "GAME_HEALTH_FAILED"
                return False
            try:
                guard()
            except Exception as again:
                if type(again).__name__ != "ForegroundLost":
                    last_error = type(again).__name__
                    reason = "HEALTH_OR_FOREGROUND_UNVERIFIED"
                    return False
            else:
                quiet_since = clock()  # require a fresh full quiet window
                focus_pauses.append({"from_s": round(from_t - started, 3),
                                     "duration_s": round(clock() - from_t, 3),
                                     "result": "PASSIVE_RETURN"})
                return True
            sleep(min(0.25, until - clock()))
        reason = "FOREGROUND_NOT_RESTORED"
        focus_pauses.append({"from_s": round(from_t - started, 3),
                             "duration_s": round(clock() - from_t, 3),
                             "result": reason})
        return False

    while clock() - started < max_wait_s:
        try:
            if health_check():
                reason = "GAME_HEALTH_FAILED"
                break
            guard()
        except Exception as exc:
            last_error = type(exc).__name__
            if recover_focus(exc):
                continue
            if reason not in ("FOREGROUND_NOT_RESTORED", "GAME_HEALTH_FAILED"):
                reason = ("OWNER_FOREGROUND_INPUT" if
                          type(exc).__name__ == "ForegroundLost" and
                          getattr(exc, "owner_input_at_loss", None) is True
                          else "HEALTH_OR_FOREGROUND_UNVERIFIED")
            break

        try:
            stamp = read_log_stamp()
        except (OSError, ValueError) as exc:
            reason = "PAPYRUS_LOG_UNAVAILABLE"
            last_error = type(exc).__name__
            break
        if stamp is None:
            reason = "PAPYRUS_LOG_UNAVAILABLE"
            break

        log_bps = None
        log_burst = False
        if prior_stamp != stamp:
            now = clock()
            log_burst = True
            if (isinstance(stamp, (tuple, list)) and
                    isinstance(prior_stamp, (tuple, list)) and
                    len(stamp) >= 2 and len(prior_stamp) >= 2 and
                    type(stamp[1]) is int and type(prior_stamp[1]) is int and
                    prior_change_at is not None):
                delta = stamp[1] - prior_stamp[1]
                seconds = max(0.001, now - prior_change_at)
                log_bps = round(delta / seconds, 1)
                # Truncation/rotation and sustained startup bursts reset quiet.
                # Low-rate continuous background Papyrus logging is not a
                # startup-script burst, provided the native channel is healthy.
                log_burst = delta < 0 or log_bps > background_log_rate_bps
            prior_stamp = stamp
            prior_change_at = now
            if log_burst:
                quiet_since = now
                consecutive = 0
        response_start = clock()
        reply = None
        try:
            reply = probe_state()
            latency = clock() - response_start
            allowed = (bool(valid_state(reply)) and math.isfinite(latency)
                       and latency <= max_reply_s)
        except Exception as exc:
            latency = clock() - response_start
            allowed = False
            last_error = type(exc).__name__
            if type(exc).__name__ == "ForegroundLost":
                if recover_focus(exc):
                    continue
                if reason not in ("FOREGROUND_NOT_RESTORED", "GAME_HEALTH_FAILED"):
                    reason = ("OWNER_FOREGROUND_INPUT" if
                              getattr(exc, "owner_input_at_loss", None) is True
                              else "NATIVE_PREFLIGHT_ABORTED")
                break
            if last_error == "ActionQAError":
                reason = "NATIVE_PREFLIGHT_ABORTED"
                break
        last_reply = reply
        consecutive = consecutive + 1 if allowed else 0
        elapsed = clock() - started
        quiet_elapsed = max(0.0, clock() - quiet_since) if quiet_since is not None else 0.0
        samples.append({
            "t_s": round(elapsed, 3), "latency_s": round(latency, 3),
            "native_fast_ready": allowed, "quiet_s": round(quiet_elapsed, 3),
            "consecutive_fast": consecutive, "papyrus_rate_bytes_s": log_bps,
            "papyrus_startup_burst": log_burst,
        })
        # The protected COC player can be placed in combat by a nearby
        # scripted encounter. Do not weaken ready: issue a bounded native
        # stop-combat request ONLY for a verified protected, in-world player.
        # The command is never proof of recovery. Subsequent fresh state
        # samples must show native in_combat=false, a valid camera and all
        # existing readiness flags for the full settle/quiet window.
        if isinstance(reply, dict) and reply.get("in_combat") is True:
            combat_streak += 1
        else:
            combat_streak = 0
        if (recover_combat is not None and combat_streak >= 3
                and elapsed >= combat_recovery_after_s
                and len(combat_recoveries) < max_combat_recoveries
                and (last_combat_recovery_at is None or
                     clock() - last_combat_recovery_at >= combat_recovery_cooldown_s)
                and isinstance(reply, dict)
                and reply.get("ok") is True and reply.get("ready") is True
                and reply.get("protected") is True
                and reply.get("menu_blocked") is False):
            last_combat_recovery_at = clock()
            try:
                guard()
                recovery_reply = recover_combat()
                accepted = (isinstance(recovery_reply, dict)
                            and recovery_reply.get("command") == "combat_quiet"
                            and recovery_reply.get("ok") is True
                            and recovery_reply.get("ready") is True
                            and recovery_reply.get("protected") is True)
                combat_recoveries.append({
                    "t_s": round(clock() - started, 3), "accepted": accepted,
                    "in_combat_after_request": (
                        recovery_reply.get("in_combat") if isinstance(recovery_reply, dict)
                        else None)})
                if not accepted:
                    reason = "COMBAT_QUIET_REFUSED"
                    break
                consecutive = 0
                combat_streak = 0
                quiet_since = clock()
            except Exception as exc:
                last_error = type(exc).__name__
                reason = "COMBAT_QUIET_TRANSPORT_UNVERIFIED"
                break
        if (elapsed >= min_settle_s and quiet_elapsed >= quiet_s and
                consecutive >= fast_samples):
            status = "PASS"
            reason = "STARTUP_BURST_QUIET_AND_NATIVE_FAST_READY"
            break
        remaining = max_wait_s - (clock() - started)
        if remaining > 0:
            sleep(min(sample_interval_s, remaining))
    if (status != "PASS" and reason == "STARTUP_QUIET_DEADLINE"
            and combat_recoveries):
        reason = ("COMBAT_QUIET_NOT_VERIFIED" if isinstance(last_reply, dict)
                  and last_reply.get("in_combat") is True
                  else "POST_COMBAT_NATIVE_STATE_UNVERIFIED")
    return {
        "status": status, "reason": reason, "elapsed_s": round(clock() - started, 3),
        "requirements": {
            "min_settle_s": min_settle_s, "quiet_s": quiet_s,
            "max_wait_s": max_wait_s, "max_reply_s": max_reply_s,
            "fast_samples": fast_samples,
            "background_log_rate_bps": background_log_rate_bps,
            "passive_focus_return_s": passive_focus_return_s,
        },
        "last_error": last_error, "samples": samples[-80:],
        "sample_count": len(samples), "focus_pauses": focus_pauses,
        "combat_recoveries": combat_recoveries,
    }
