"""Bounded foreground recovery for VERIFY UI and action QA.

A foreign window (a terminal, a toast, a browser opened by a model client) can
take the foreground while a slow screenshot judge is running. The QA input
sender refuses to type into a foreign window, which is correct, but one brief
focus theft must not fail the whole world proof. This module gives the QA a
bounded answer: record who took the focus (process, title, class), try to give
it back at most three times (the last try may use the one documented Alt tap of
the focus-recovery helper), and fail only when focus cannot be regained.

It never kills, minimises or resizes another process, never acts while the owner
is typing, and never touches a dialog or a protected system window.
"""
from __future__ import annotations

import time

MAX_TRIES = 3
MAX_EVENTS = 20
OWNER_INPUT_WINDOW_MS = 1500
SETTLE_S = 1.5
POLL_S = 0.1


def make_refocus(pid, stability, *, sender=None, events=None, tries=MAX_TRIES,
                 sleep=time.sleep):
    """Return refocus() -> bool; each call appends one evidence event."""
    ledger = events if events is not None else []

    def is_front():
        hwnd = stability._skyrim_hwnd(pid)
        return bool(hwnd and stability._foreground_hwnd() == hwnd)

    def owner_typing():
        try:
            last, now = stability._last_input_tick(), stability._tick_ms()
        except Exception:
            return True
        if last is None or now is None:
            return True
        injected = getattr(sender, "_last_injected_tick", None)
        age = (now - last) & 0xFFFFFFFF
        return age <= OWNER_INPUT_WINDOW_MS and last != injected

    def refocus():
        if is_front():
            return True
        try:
            thief = stability._foreground_window_info()
        except Exception:
            thief = {}
        event = {"thief_exe": thief.get("exe"), "thief_title": thief.get("title"),
                 "thief_class": thief.get("class"), "thief_pid": thief.get("pid"),
                 "tries": 0, "regained": False, "reason": None, "activation_input": []}
        try:  # who owns the window: pid, parent pid, parent exe and descendants (read-only)
            if isinstance(thief.get("pid"), int):
                event["thief_owner"] = stability.process_ancestry(thief["pid"])
        except Exception as exc:
            event["thief_owner"] = {"error": type(exc).__name__}
        ledger.append(event)
        del ledger[:-MAX_EVENTS]
        unsafe = (not thief.get("hwnd") or not thief.get("exe") or not thief.get("class")
                  or thief.get("class") == "#32770" or thief.get("pid") == pid
                  or thief["exe"].casefold() in getattr(stability, "FOCUS_UNSAFE_EXES", ()))
        if unsafe:
            event["reason"] = "unsafe_foreground"
            return False
        if owner_typing():
            event["reason"] = "owner_input"
            return False
        for attempt in range(1, tries + 1):
            event["tries"] = attempt
            trace = {}
            try:
                accepted, error = stability._foreground_skyrim(
                    pid, trace=trace, allow_alt=(attempt == tries))
            except Exception as exc:
                accepted, error = False, type(exc).__name__
            event["activation_input"].append(trace.get("activation_input", "none"))
            regained = False
            waited = 0.0
            while True:
                if is_front():
                    regained = True
                    break
                if accepted is not True and waited >= POLL_S * 3:
                    break  # refused outright: a short look, then the next try
                if waited >= SETTLE_S:
                    break
                sleep(POLL_S)
                waited += POLL_S
            if regained:
                event.update(regained=True, reason=None)
                return True
            event["reason"] = error or "activation_refused"
            if error == "desktop_lease_lost":
                break
        return False

    refocus.events = ledger
    return refocus


class RefocusSender:
    """Same interface as InputSender; every guard first tries a bounded refocus."""

    def __init__(self, sender, refocus):
        self._sender = sender
        self._refocus = refocus

    def guard(self):
        try:
            return self._sender.guard()
        except Exception as exc:
            if type(exc).__name__ != "ForegroundLost" or self._refocus is None:
                raise
            if not self._refocus():
                raise
            return self._sender.guard()

    def regain_focus(self):
        """Bounded refocus after the raw sender lost the foreground mid-hold (keys already up)."""
        return bool(self._refocus is not None and self._refocus())

    def __getattr__(self, name):
        attr = getattr(self._sender, name)
        if name == "guard" or name.startswith("_") or not callable(attr):
            return attr

        def guarded(*args, **kwargs):
            self.guard()
            return attr(*args, **kwargs)
        return guarded
