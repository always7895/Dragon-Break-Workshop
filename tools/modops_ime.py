"""Best-effort Skyrim window-local IME close through its IME window: another process never gets an IMM32 context."""
import ctypes, os
from modops_shared import _err, _wapi
class WinImeApi:
    def __init__(self):
        if os.name != "nt": raise OSError("WINDOWS_ONLY")
        from ctypes import wintypes as w
        self.w = w
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.imm32 = ctypes.WinDLL("imm32", use_last_error=True)
        for dll, name, res, args in ((self.user32, "GetWindowThreadProcessId", w.DWORD, (w.HWND, ctypes.POINTER(w.DWORD))), (self.user32, "SendMessageTimeoutW", w.LPARAM, (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t))), (self.imm32, "ImmGetDefaultIMEWnd", w.HWND, (w.HWND,))): _wapi(dll, name, res, *args)
    def pid_of(self, hwnd):
        if not hwnd: return None
        pid = self.w.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) or None
    def default_ime_hwnd(self, hwnd): return self.imm32.ImmGetDefaultIMEWnd(hwnd) or None
    def message(self, hwnd, command, value=0, timeout_ms=300):
        reply = ctypes.c_size_t()
        if not self.user32.SendMessageTimeoutW(hwnd, 0x0283, command, value, 0x0002, timeout_ms, ctypes.byref(reply)): raise TimeoutError("SendMessageTimeoutW failed or timed out")
        return int(reply.value)
def close_window_ime(pid, hwnd, *, backend=None, main_hwnd=None):
    res = {"hwnd": hwnd, "pid": pid, "before": None, "after": None, "method": None, "status": "IME_UNVERIFIED", "error": None}
    if not isinstance(pid, int) or pid <= 0 or not hwnd:
        res["error"] = "INVALID_TARGET"
        return res
    try:
        backend = WinImeApi() if backend is None else backend
        if main_hwnd is None: from modops_stability import _skyrim_hwnd as main_hwnd
        if main_hwnd(pid) != hwnd or backend.pid_of(hwnd) != pid:
            res["error"] = "NOT_OWNED_MAIN_HWND"
            return res
        res["error"] = "NO_OWNED_IME_WINDOW"
        ime_hwnd = backend.default_ime_hwnd(hwnd)
        if not ime_hwnd or backend.pid_of(ime_hwnd) != pid: return res
        res["method"] = "WM_IME_CONTROL_TIMEOUT"
        prior = backend.message(ime_hwnd, 5)
        if not isinstance(prior, int):
            res["error"] = "IME_READBACK_MISSING"
            return res
        res.update(before=bool(prior), changed=bool(prior))
        if prior: backend.message(ime_hwnd, 6, 0)
        after = backend.message(ime_hwnd, 5)
        if not isinstance(after, int):
            res["error"] = "IME_READBACK_MISSING"
            return res
        res["after"] = bool(after)
        res.update(status="IME_CLOSED", error=None) if after == 0 else res.update(error="IME_READBACK_STILL_OPEN")
    except (OSError, RuntimeError, ValueError, AttributeError, TypeError, TimeoutError) as exc: res["error"] = _err(exc)
    return res
class GameImeGuard:
    MAX_ATTEMPTS = 3
    def __init__(self, pid, *, backend=None, main_hwnd=None):
        self.pid, self.backend, self.main_hwnd, self._attempted = pid, backend, main_hwnd, {}
        self.last = {"hwnd": None, "pid": pid, "before": None, "after": None, "method": None, "status": "IME_UNVERIFIED", "error": "GAME_HWND_NOT_READY"}
    def ensure(self, *, hwnd=None, refresh=False, retry=False, phase=None):
        if self._attempted and hwnd is None and not (refresh or retry): return dict(self.last)
        main = self.main_hwnd
        if main is None: from modops_stability import _skyrim_hwnd as main
        observed = main(self.pid) if hwnd is None else hwnd
        if not observed: return dict(self.last)
        prior = self._attempted.get(observed)
        history = prior.get("attempts", []) if prior else []
        if prior is None or (retry and prior["status"] != "IME_CLOSED" and len(history) < self.MAX_ATTEMPTS):
            attempt = close_window_ime(self.pid, observed, backend=self.backend, main_hwnd=main)
            rec = {k: attempt.get(k) for k in ("hwnd", "pid", "before", "after", "method", "status", "error", "changed")}
            rec.update(number=len(history) + 1, phase=phase or "first_seen")
            attempt["attempts"] = [*history, rec]
            attempt["attempt_count"] = len(attempt["attempts"])
            self._attempted[observed] = attempt
        self.last = self._attempted[observed]
        return dict(self.last)
