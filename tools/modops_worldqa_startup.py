"""Guarded, fail-closed startup settle gate before native Skyrim action QA.

This does not issue game input or change the mandatory sprinting_true predicate.
The gate waits for both a quiet Papyrus log and prompt/consistent native control replies.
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
):
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    started = clock()
    prior_stamp = None
    quiet_since = None
    consecutive = 0
    samples = []
    last_error = None
    status = "UNVERIFIED"
    reason = "STARTUP_QUIET_DEADLINE"

    while clock() - started < max_wait_s:
        try:
            if health_check():
                reason = "GAME_HEALTH_FAILED"
                break
            guard()
        except Exception as exc:
            reason = "HEALTH_OR_FOREGROUND_UNVERIFIED"
            last_error = type(exc).__name__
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
        if prior_stamp != stamp:
            prior_stamp = stamp
            quiet_since = clock()
            consecutive = 0
        response_start = clock()
        try:
            reply = probe_state()
            latency = clock() - response_start
            allowed = bool(valid_state(reply)) and math.isfinite(latency) and latency <= max_reply_s
        except Exception as exc:
            latency = clock() - response_start
            allowed = False
            last_error = type(exc).__name__
            # Never continue probing after a lost foreground or hard health error.
            if last_error in ("ForegroundLost", "ActionQAError"):
                reason = "NATIVE_PREFLIGHT_ABORTED"
                break
        consecutive = consecutive + 1 if allowed else 0
        elapsed = clock() - started
        quiet_elapsed = max(0.0, clock() - quiet_since) if quiet_since is not None else 0.0
        samples.append({
            "t_s": round(elapsed, 3), "latency_s": round(latency, 3),
            "native_fast_ready": allowed,
            "quiet_s": round(quiet_elapsed, 3),
            "consecutive_fast": consecutive,
        })
        if (elapsed >= min_settle_s and quiet_elapsed >= quiet_s
                and consecutive >= fast_samples):
            status = "PASS"
            reason = "PAPYRUS_QUIET_AND_NATIVE_FAST_READY"
            break
        remaining = max_wait_s - (clock() - started)
        if remaining > 0:
            sleep(min(sample_interval_s, remaining))
    return {
        "status": status, "reason": reason, "elapsed_s": round(clock() - started, 3),
        "requirements": {
            "min_settle_s": min_settle_s, "quiet_s": quiet_s,
            "max_wait_s": max_wait_s, "max_reply_s": max_reply_s,
            "fast_samples": fast_samples,
        },
        "last_error": last_error, "samples": samples[-80:],
        "sample_count": len(samples),
    }
