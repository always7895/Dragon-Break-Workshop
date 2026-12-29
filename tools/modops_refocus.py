import time
from modops_shared import use_shared
use_shared(globals())
from modops_stability import _unsafe_fg
MAX_TRIES, MAX_EVENTS, OWNER_INPUT_WINDOW_MS, SETTLE_S, POLL_S = 3, 20, 1500, 1.5, 0.1
def make_refocus(pid, stability, *, sender=None, events=None, tries=MAX_TRIES, sleep=time.sleep):
    ledger = nn(events, [])
    def is_front(): return bool((h := stability._skyrim_hwnd(pid)) and stability._foreground_hwnd() == h)
    def owner_typing():
        try: last, now = stability._last_input_tick(), stability._tick_ms()
        except Exception: return True
        return True if None in (last, now) else ((now - last) & 0xFFFFFFFF) <= OWNER_INPUT_WINDOW_MS and last != ga(sender, "_last_injected_tick")
    def refocus():
        if is_front(): return True
        try: thief = stability._foreground_window_info()
        except Exception: thief = {}
        event = mk('thief_exe thief_title thief_class thief_pid tries regained reason activation_input', thief.get("exe"), thief.get("title"), thief.get("class"), thief.get("pid"), 0, False, None, [])
        try:
            if isinstance(thief.get("pid"), int): event["thief_owner"] = stability.process_ancestry(thief["pid"])
        except Exception as exc: event["thief_owner"] = {"error": ename(exc)}
        ledger.append(event)
        del ledger[:-MAX_EVENTS]
        if (u := _unsafe_fg(thief, pid, getattr(stability, "FOCUS_UNSAFE_EXES", ()))) or owner_typing():
            event["reason"] = "unsafe_foreground" if u else "owner_input"
            return False
        for attempt in range(1, tries + 1):
            event["tries"] = attempt
            trace = {}
            try: accepted, error = stability._foreground_skyrim(pid, trace=trace, allow_alt=(attempt == tries))
            except Exception as exc: accepted, error = False, ename(exc)
            vapp(event, "activation_input", trace.get("activation_input", "none"))
            waited = 0.0
            while not is_front():
                if (accepted is not True and waited >= POLL_S * 3) or waited >= SETTLE_S: break
                sleep(POLL_S)
                waited += POLL_S
            if is_front():
                event.update(regained=True, reason=None)
                return True
            event["reason"] = error or "activation_refused"
            if error == "desktop_lease_lost": break
        return False
    refocus.events = ledger
    return refocus
class RefocusSender:
    def __init__(self, sender, refocus): self._sender, self._refocus = sender, refocus
    def guard(self):
        try: return self._sender.guard()
        except Exception as exc:
            if ename(exc) != "ForegroundLost" or not (self._refocus and self._refocus()): raise
            return self._sender.guard()
    def regain_focus(self): return bool(self._refocus and self._refocus())
    def __getattr__(self, name):
        attr = getattr(self._sender, name)
        if name == "guard" or name.startswith("_") or not callable(attr): return attr
        def guarded(*args, **kwargs):
            self.guard()
            return attr(*args, **kwargs)
        return guarded
