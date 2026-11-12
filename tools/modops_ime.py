"""Best-effort Skyrim *window-local* IME close (Windows IMM32, stdlib only).

No layout installation, input-language switching, registry, TSF/global settings,
or control of unrelated HWNDs. A successful API readback is not proof that
Microsoft Bopomofo's top-left overlay vanished; live visual QA remains required.
"""
from __future__ import annotations

import ctypes
import os


class WinImeApi:
    """Thin Win32 boundary: injected fakes in tests never call the real APIs."""
    def __init__(self):
        if os.name != "nt":
            raise OSError("WINDOWS_ONLY")
        from ctypes import wintypes
        self.w = wintypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.imm32 = ctypes.WinDLL("imm32", use_last_error=True)
        u, i = self.user32, self.imm32
        u.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        i.ImmGetContext.argtypes = (wintypes.HWND,)
        i.ImmGetContext.restype = wintypes.HANDLE
        i.ImmGetOpenStatus.argtypes = (wintypes.HANDLE,)
        i.ImmGetOpenStatus.restype = wintypes.BOOL
        i.ImmSetOpenStatus.argtypes = (wintypes.HANDLE, wintypes.BOOL)
        i.ImmSetOpenStatus.restype = wintypes.BOOL
        i.ImmReleaseContext.argtypes = (wintypes.HWND, wintypes.HANDLE)
        i.ImmReleaseContext.restype = wintypes.BOOL
        i.ImmGetDefaultIMEWnd.argtypes = (wintypes.HWND,)
        i.ImmGetDefaultIMEWnd.restype = wintypes.HWND
        u.SendMessageTimeoutW.argtypes = (
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
        u.SendMessageTimeoutW.restype = wintypes.LPARAM

    def pid_of(self, hwnd):
        if not hwnd:
            return None
        pid = self.w.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) or None

    def get_context(self, hwnd):
        return self.imm32.ImmGetContext(hwnd) or None

    def get_open(self, context):
        return bool(self.imm32.ImmGetOpenStatus(context))

    def set_closed(self, context):
        return bool(self.imm32.ImmSetOpenStatus(context, False))

    def release(self, hwnd, context):
        return bool(self.imm32.ImmReleaseContext(hwnd, context))

    def default_ime_hwnd(self, hwnd):
        return self.imm32.ImmGetDefaultIMEWnd(hwnd) or None

    def message(self, hwnd, command, value=0, timeout_ms=300):
        # WM_IME_CONTROL = 0x0283; IMC_GETOPENSTATUS=5, SETOPENSTATUS=6.
        # Modern TSF-backed IMEs may refuse; failure is not a language toggle.
        reply = ctypes.c_size_t()
        ok = self.user32.SendMessageTimeoutW(
            hwnd, 0x0283, command, value, 0x0002, timeout_ms, ctypes.byref(reply))
        if not ok:
            raise TimeoutError("SendMessageTimeoutW failed or timed out")
        return int(reply.value)


def close_window_ime(pid, hwnd, *, backend=None, main_hwnd=None):
    """Attempt one IME-close operation on exactly one owned main game HWND.

    An unsupported cross-process IMM context may be absent. The only fallback
    is bounded WM_IME_CONTROL on a default IME HWND belonging to the same PID.
    """
    result = {"hwnd": hwnd, "pid": pid, "before": None, "after": None,
              "method": None, "status": "IME_UNVERIFIED", "error": None}
    if not isinstance(pid, int) or pid <= 0 or not hwnd:
        result["error"] = "INVALID_TARGET"
        return result
    try:
        if backend is None:
            backend = WinImeApi()
        if main_hwnd is None:
            from modops_stability import _skyrim_hwnd
            main_hwnd = _skyrim_hwnd
        if main_hwnd(pid) != hwnd or backend.pid_of(hwnd) != pid:
            result["error"] = "NOT_OWNED_MAIN_HWND"
            return result
        context = backend.get_context(hwnd)
        if context:
            result["method"] = "IMM32"
            try:
                result["before"] = backend.get_open(context)
                changed = not result["before"] or backend.set_closed(context)
                result["after"] = backend.get_open(context)
                if changed and result["after"] is False:
                    result["status"] = "IME_CLOSED"
                    return result
                result["error"] = "IMM32_SET_OR_READBACK_FAILED"
            finally:
                if not backend.release(hwnd, context):
                    result["status"] = "IME_UNVERIFIED"
                    result["error"] = "IMM32_RELEASE_FAILED"
        else:
            result["error"] = "NO_IMM_CONTEXT"
        # Optional bounded compatibility fallback. A default IME window owned
        # by any different process is categorically out of scope.
        ime_hwnd = backend.default_ime_hwnd(hwnd)
        if not ime_hwnd or backend.pid_of(ime_hwnd) != pid:
            return result
        result["method"] = "WM_IME_CONTROL_TIMEOUT"
        prior = backend.message(ime_hwnd, 5)
        if not isinstance(prior, int):
            result["error"] = "IME_READBACK_MISSING"
            return result
        result["before"] = bool(prior)
        result["changed"] = bool(prior)
        if prior:
            backend.message(ime_hwnd, 6, 0)
        after = backend.message(ime_hwnd, 5)
        if not isinstance(after, int):
            result["error"] = "IME_READBACK_MISSING"
            return result
        result["after"] = bool(after)
        if after == 0:
            # Verified readback is closed, including an already-closed IME.
            # This does not prove the Bopomofo visual indicator disappeared.
            result["status"] = "IME_CLOSED"
            result["error"] = None
        else:
            result["error"] = "IME_READBACK_STILL_OPEN"
    except (OSError, RuntimeError, ValueError, AttributeError, TypeError, TimeoutError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


class GameImeGuard:
    """Cached window-local IME evidence, with explicit bounded retry at safe phases.

    Normal ensure() never retries or enumerates repeatedly; world QA may request
    a retry only after an independent window-responsive check. Every attempt
    revalidates exact owned main HWND and same-PID default IME window.
    """
    MAX_ATTEMPTS = 3

    def __init__(self, pid, *, backend=None, main_hwnd=None):
        self.pid = pid
        self.backend = backend
        self.main_hwnd = main_hwnd
        self._attempted = {}
        self.last = {"hwnd": None, "pid": pid, "before": None, "after": None,
                     "method": None, "status": "IME_UNVERIFIED",
                     "error": "GAME_HWND_NOT_READY"}

    def ensure(self, *, hwnd=None, refresh=False, retry=False, phase=None):
        """Return cached evidence unless an explicit, bounded retry is allowed.

        World QA supplies its already-selected HWND and calls retry=True only
        at settled, responsive phases. Normal health checks remain cache-only.
        A new HWND has an independent maximum of three bounded attempts.
        """
        if self._attempted and hwnd is None and not (refresh or retry):
            return dict(self.last)
        if self.main_hwnd is None:
            from modops_stability import _skyrim_hwnd
            main = _skyrim_hwnd
        else:
            main = self.main_hwnd
        observed = main(self.pid) if hwnd is None else hwnd
        if not observed:
            return dict(self.last)
        prior = self._attempted.get(observed)
        history = prior.get("attempts", []) if prior else []
        if prior is None or (retry and prior["status"] != "IME_CLOSED"
                              and len(history) < self.MAX_ATTEMPTS):
            attempt = close_window_ime(
                self.pid, observed, backend=self.backend, main_hwnd=main)
            record = {key: attempt.get(key) for key in
                      ("hwnd", "pid", "before", "after", "method",
                       "status", "error", "changed")}
            record.update(number=len(history) + 1, phase=phase or "first_seen")
            attempt["attempts"] = [*history, record]
            attempt["attempt_count"] = len(attempt["attempts"])
            self._attempted[observed] = attempt
        self.last = self._attempted[observed]
        return dict(self.last)
