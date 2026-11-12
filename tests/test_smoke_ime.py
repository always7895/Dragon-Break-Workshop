"""T1 window-local IME only: all Win32 calls are fake and no game launches."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import modops_ime as ime


class Backend:
    def __init__(self):
        self.owners = {100: 4242, 200: 4242}
        self.context = 300
        self.open = True
        self.set_ok = True
        self.release_ok = True
        self.default = None
        self.timeout = False
        self.calls = []

    def pid_of(self, hwnd):
        self.calls.append(("pid", hwnd))
        return self.owners.get(hwnd)

    def get_context(self, hwnd):
        self.calls.append(("get_context", hwnd))
        return self.context

    def get_open(self, context):
        self.calls.append(("get_open", context))
        return self.open

    def set_closed(self, context):
        self.calls.append(("set_closed", context))
        if self.set_ok:
            self.open = False
        return self.set_ok

    def release(self, hwnd, context):
        self.calls.append(("release", hwnd, context))
        return self.release_ok

    def default_ime_hwnd(self, hwnd):
        self.calls.append(("default", hwnd))
        return self.default

    def message(self, hwnd, command, value=0, timeout_ms=300):
        self.calls.append(("timeout_message", hwnd, command, timeout_ms))
        if self.timeout:
            raise TimeoutError("fake Win32 IME timeout")
        if command == 6:
            self.open = False
            return 1
        return int(self.open)


class ImeSmoke(unittest.TestCase):
    def run_close(self, backend=None, *, hwnd=100, main=100, pid=4242):
        backend = backend or Backend()
        return ime.close_window_ime(
            pid, hwnd, backend=backend, main_hwnd=lambda _pid: main), backend

    def test_imm32_closes_and_reads_back_only_owned_main_hwnd(self):
        out, backend = self.run_close()
        self.assertEqual("IME_CLOSED", out["status"])
        self.assertEqual("IMM32", out["method"])
        self.assertEqual((True, False), (out["before"], out["after"]))
        self.assertIn(("release", 100, 300), backend.calls)
        self.assertNotIn(("default", 100), backend.calls)
        self.assertTrue(all(c[0] != "timeout_message" for c in backend.calls))

    def test_already_closed_still_verified_and_no_set(self):
        backend = Backend()
        backend.open = False
        out, _ = self.run_close(backend)
        self.assertEqual("IME_CLOSED", out["status"])
        self.assertNotIn(("set_closed", 300), backend.calls)

    def test_reject_invalid_hwnd_and_pid_without_touching_backend(self):
        for pid, hwnd in ((0, 100), (4242, None), (-1, 100)):
            backend = Backend()
            out, _ = self.run_close(backend, hwnd=hwnd, pid=pid)
            self.assertEqual(("IME_UNVERIFIED", "INVALID_TARGET"),
                             (out["status"], out["error"]))
            self.assertEqual([], backend.calls)

    def test_reject_foreign_pid_and_same_pid_other_hwnd(self):
        for owners, main in (({100: 9999}, 100), ({100: 4242}, 200)):
            backend = Backend()
            backend.owners = owners
            out, _ = self.run_close(backend, main=main)
            self.assertEqual("NOT_OWNED_MAIN_HWND", out["error"])
            self.assertFalse(any(c[0] == "get_context" for c in backend.calls))

    def test_no_context_is_unverified_without_fallback(self):
        backend = Backend()
        backend.context = None
        out, _ = self.run_close(backend)
        self.assertEqual(("IME_UNVERIFIED", "NO_IMM_CONTEXT"),
                         (out["status"], out["error"]))

    def test_same_pid_default_ime_window_bounded_fallback(self):
        backend = Backend()
        backend.context = None
        backend.default = 200
        out, _ = self.run_close(backend)
        self.assertEqual(("IME_CLOSED", "WM_IME_CONTROL_TIMEOUT"),
                         (out["status"], out["method"]))
        self.assertTrue(all(c[-1] <= 300 for c in backend.calls if c[0] == "timeout_message"))

    def test_ime_fallback_already_closed_is_verified_without_set_message(self):
        backend = Backend()
        backend.context = None
        backend.default = 200
        backend.open = False
        out, _ = self.run_close(backend)
        self.assertEqual("IME_CLOSED", out["status"])
        self.assertEqual((False, False, False),
                         (out["before"], out["after"], out["changed"]))
        self.assertEqual([5, 5],
                         [c[2] for c in backend.calls if c[0] == "timeout_message"])

    def test_ime_fallback_missing_or_still_open_readback_is_unverified(self):
        for unreadable, still_open in ((True, False), (False, True)):
            with self.subTest(unreadable=unreadable, still_open=still_open):
                backend = Backend()
                backend.context = None
                backend.default = 200
                def message(hwnd, command, value=0, timeout_ms=300):
                    if unreadable and command == 5:
                        return None
                    if command == 6:
                        return 1
                    return 1 if still_open else 0
                backend.message = message
                out, _ = self.run_close(backend)
                self.assertEqual("IME_UNVERIFIED", out["status"])
                self.assertIsNotNone(out["error"])

    def test_foreign_default_ime_window_is_never_messaged(self):
        backend = Backend()
        backend.context = None
        backend.default = 200
        backend.owners[200] = 9999
        out, _ = self.run_close(backend)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertFalse(any(c[0] == "timeout_message" for c in backend.calls))

    def test_timeout_is_unverified(self):
        backend = Backend()
        backend.context = None
        backend.default = 200
        backend.timeout = True
        out, _ = self.run_close(backend)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("TimeoutError", out["error"])

    def test_failed_set_and_release_never_claim_success(self):
        backend = Backend()
        backend.set_ok = False
        out, _ = self.run_close(backend)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        backend = Backend()
        backend.release_ok = False
        out, _ = self.run_close(backend)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertEqual("IMM32_RELEASE_FAILED", out["error"])

    def test_api_error_is_unverified_and_no_global_language_action(self):
        backend = Backend()
        def raised(_context):
            raise OSError("IMM32 unavailable")
        backend.set_closed = raised
        out, _ = self.run_close(backend)
        self.assertEqual("IME_UNVERIFIED", out["status"])
        self.assertIn("OSError", out["error"])
        self.assertFalse(any(c[0] in ("SetKeyboardLayout", "registry", "language")
                             for c in backend.calls))

    def test_once_per_main_hwnd_then_once_for_a_new_main_hwnd(self):
        backend = Backend()
        state = {"hwnd": None}
        guard = ime.GameImeGuard(4242, backend=backend, main_hwnd=lambda _pid: state["hwnd"])
        self.assertEqual("GAME_HWND_NOT_READY", guard.ensure()["error"])
        state["hwnd"] = 100
        self.assertEqual("IME_CLOSED", guard.ensure()["status"])
        count = len(backend.calls)
        guard.ensure()
        self.assertEqual(count, len(backend.calls))
        state["hwnd"] = 200
        backend.open = True
        self.assertEqual(100, guard.ensure()["hwnd"])  # cached: no enumeration
        self.assertEqual(count, len(backend.calls))
        self.assertEqual("IME_CLOSED", guard.ensure(refresh=True)["status"])
        self.assertEqual(200, guard.last["hwnd"])
        self.assertGreater(len(backend.calls), count)


    def test_guard_cached_health_checks_do_not_enumerate_windows(self):
        backend = Backend()
        state = {"hwnd": 100, "enumerations": 0}
        def main(_pid):
            state["enumerations"] += 1
            return state["hwnd"]
        guard = ime.GameImeGuard(4242, backend=backend, main_hwnd=main)
        self.assertEqual("IME_CLOSED", guard.ensure()["status"])
        before_enumerations = state["enumerations"]
        before_calls = len(backend.calls)
        for _ in range(100):
            self.assertEqual("IME_CLOSED", guard.ensure()["status"])
        self.assertEqual(before_enumerations, state["enumerations"])
        self.assertEqual(before_calls, len(backend.calls))
        # worldqa provides a main HWND already selected for its focus tracker
        for _ in range(100):
            self.assertEqual("IME_CLOSED", guard.ensure(hwnd=100)["status"])
        self.assertEqual(before_enumerations, state["enumerations"])
        state["hwnd"] = 200
        backend.open = True
        self.assertEqual("IME_CLOSED", guard.ensure(hwnd=200)["status"])
        self.assertEqual(200, guard.last["hwnd"])
        self.assertEqual(before_enumerations + 1, state["enumerations"])

    def test_loading_timeout_then_responsive_retry_verifies_closed_readback(self):
        backend = Backend()
        backend.context = None  # cross-process IMM32 unavailable
        backend.default = 200    # owned window-local WM_IME_CONTROL fallback
        original_message = backend.message
        failures = {"remaining": 1}

        def first_timeout_then_reply(*args, **kwargs):
            if failures["remaining"]:
                failures["remaining"] -= 1
                raise TimeoutError("main game message pump loading")
            return original_message(*args, **kwargs)

        backend.message = first_timeout_then_reply
        guard = ime.GameImeGuard(4242, backend=backend, main_hwnd=lambda _pid: 100)
        first = guard.ensure(hwnd=100, phase="loading")
        self.assertEqual("IME_UNVERIFIED", first["status"])
        self.assertEqual(1, first["attempt_count"])
        self.assertIn("TimeoutError", first["attempts"][0]["error"])
        call_count = len(backend.calls)
        guard.ensure(hwnd=100)  # health checks never retry while loading
        self.assertEqual(call_count, len(backend.calls))

        second = guard.ensure(hwnd=100, retry=True, phase="menu_settled")
        self.assertEqual("IME_CLOSED", second["status"])
        self.assertEqual(2, second["attempt_count"])
        self.assertEqual(["loading", "menu_settled"],
                         [r["phase"] for r in second["attempts"]])
        self.assertEqual(["IME_UNVERIFIED", "IME_CLOSED"],
                         [r["status"] for r in second["attempts"]])
        self.assertEqual(False, second["after"])
        before = len(backend.calls)
        guard.ensure(hwnd=100, retry=True, phase="arrival")
        self.assertEqual(before, len(backend.calls))  # already verified

    def test_three_failed_window_local_attempts_remain_unverified(self):
        backend = Backend()
        backend.context = None
        backend.default = 200
        backend.timeout = True
        guard = ime.GameImeGuard(4242, backend=backend, main_hwnd=lambda _pid: 100)
        for phase in ("loading", "menu_settled", "arrival"):
            outcome = guard.ensure(hwnd=100, retry=True, phase=phase)
            self.assertEqual("IME_UNVERIFIED", outcome["status"])
        self.assertEqual(3, outcome["attempt_count"])
        self.assertTrue(all("TimeoutError" in a["error"]
                            for a in outcome["attempts"]))
        self.assertEqual(["loading", "menu_settled", "arrival"],
                         [a["phase"] for a in outcome["attempts"]])
        count = len(backend.calls)
        guard.ensure(hwnd=100, retry=True, phase="idle")
        self.assertEqual(count, len(backend.calls))
        self.assertEqual(3, guard.last["attempt_count"])

    def test_retries_never_message_foreign_default_ime_hwnd(self):
        backend = Backend()
        backend.context = None
        backend.default = 200
        backend.owners[200] = 9999
        guard = ime.GameImeGuard(4242, backend=backend, main_hwnd=lambda _pid: 100)
        for phase in ("loading", "menu_settled", "arrival"):
            self.assertEqual("IME_UNVERIFIED",
                             guard.ensure(hwnd=100, retry=True, phase=phase)["status"])
        self.assertFalse(any(c[0] == "timeout_message" for c in backend.calls))
        self.assertEqual(3, guard.last["attempt_count"])


if __name__ == "__main__":
    unittest.main()
