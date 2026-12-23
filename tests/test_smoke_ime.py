"""T1 window-local IME only: all Win32 calls are fake and no game launches."""
import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_ime as ime

class Backend:
    def __init__(self):
        self.owners, self.open, self.default, self.timeout, self.calls = {100: 4242, 200: 4242, 300: 4242}, True, 300, False, []
    pid_of = lambda self, hwnd: (self.calls.append(("pid", hwnd)), self.owners.get(hwnd))[1]
    default_ime_hwnd = lambda self, hwnd: (self.calls.append(("default", hwnd)), self.default)[1]
    def message(self, hwnd, command, value=0, timeout_ms=300):
        self.calls.append(("timeout_message", hwnd, command, timeout_ms))
        if self.timeout: raise TimeoutError("fake Win32 IME timeout")
        if command == 6:
            self.open = False
            return 1
        return int(self.open)

class ImeSmoke(unittest.TestCase):
    run_close = lambda self, backend=None, *, hwnd=100, main=100, pid=4242: (ime.close_window_ime(pid, hwnd, backend=(b := backend or Backend()), main_hwnd=lambda _p: main), b)

    def test_ownership_and_default_ime_cases(self):
        out, b = self.run_close()
        self.assertEqual(("IME_CLOSED", "WM_IME_CONTROL_TIMEOUT", True, False), (out["status"], out["method"], out["before"], out["after"]))
        for pid, hwnd in ((0, 100), (4242, None), (-1, 100)):
            bt = Backend()
            ot, _ = self.run_close(bt, hwnd=hwnd, pid=pid)
            self.assertEqual(("IME_UNVERIFIED", "INVALID_TARGET", []), (ot["status"], ot["error"], bt.calls))
        for owners, main in (({100: 9999}, 100), ({100: 4242}, 200)):
            bf = Backend()
            bf.owners = owners
            of, _ = self.run_close(bf, main=main)
            self.assertTrue(of["error"] == "NOT_OWNED_MAIN_HWND" and not any(c[0] == "timeout_message" for c in bf.calls))
        bn = Backend()
        bn.default = None
        self.assertEqual("NO_OWNED_IME_WINDOW", self.run_close(bn)[0]["error"])
        b1 = Backend()
        o1, _ = self.run_close(b1)
        self.assertTrue((o1["status"], o1["method"]) == ("IME_CLOSED", "WM_IME_CONTROL_TIMEOUT") and all(c[-1] <= 300 for c in b1.calls if c[0] == "timeout_message"))
        b2 = Backend()
        b2.open = False
        o2, _ = self.run_close(b2)
        self.assertEqual(("IME_CLOSED", False, False, False, [5, 5]), (o2["status"], o2["before"], o2["after"], o2["changed"], [c[2] for c in b2.calls if c[0] == "timeout_message"]))
        for unreadable, still_open in ((True, False), (False, True)):
            with self.subTest(unreadable=unreadable, still_open=still_open):
                b3 = Backend()
                b3.message = lambda h, cmd, val=0, timeout_ms=300, u=unreadable, so=still_open: None if (u and cmd == 5) else (1 if cmd == 6 or so else 0)
                o3, _ = self.run_close(b3)
                self.assertTrue(o3["status"] == "IME_UNVERIFIED" and o3["error"] is not None)
        b4 = Backend()
        b4.owners[300] = 9999
        self.assertTrue(self.run_close(b4)[0]["status"] == "IME_UNVERIFIED" and not any(c[0] == "timeout_message" for c in b4.calls))
        b5 = Backend()
        b5.timeout = True
        o5, _ = self.run_close(b5)
        self.assertTrue(o5["status"] == "IME_UNVERIFIED" and "TimeoutError" in o5["error"])

    def test_game_ime_guard_caching_and_retries(self):
        b1, st1 = Backend(), {"hwnd": None}
        g1 = ime.GameImeGuard(4242, backend=b1, main_hwnd=lambda _p: st1["hwnd"])
        self.assertEqual("GAME_HWND_NOT_READY", g1.ensure()["error"])
        st1["hwnd"] = 100
        self.assertEqual("IME_CLOSED", g1.ensure()["status"])
        c1 = len(b1.calls)
        g1.ensure()
        self.assertEqual(c1, len(b1.calls))
        st1["hwnd"], b1.open = 200, True
        self.assertTrue((g1.ensure()["hwnd"], len(b1.calls), g1.ensure(refresh=True)["status"], g1.last["hwnd"]) == (100, c1, "IME_CLOSED", 200) and len(b1.calls) > c1)
        b2, st2 = Backend(), {"hwnd": 100, "enumerations": 0}
        g2 = ime.GameImeGuard(4242, backend=b2, main_hwnd=lambda _p: (st2.__setitem__("enumerations", st2["enumerations"] + 1), st2["hwnd"])[1])
        self.assertEqual("IME_CLOSED", g2.ensure()["status"])
        b_enum, b_calls = st2["enumerations"], len(b2.calls)
        for _ in range(100):
            self.assertEqual(("IME_CLOSED", "IME_CLOSED"), (g2.ensure()["status"], g2.ensure(hwnd=100)["status"]))
        self.assertEqual((b_enum, b_calls), (st2["enumerations"], len(b2.calls)))
        st2["hwnd"], b2.open = 200, True
        self.assertEqual(("IME_CLOSED", 200, b_enum + 1), (g2.ensure(hwnd=200)["status"], g2.last["hwnd"], st2["enumerations"]))
        b3 = Backend()
        orig_m, fails = b3.message, {"n": 1}
        b3.message = lambda *a, **kw: (fails.__setitem__("n", 0), (_ for _ in ()).throw(TimeoutError("main game message pump loading"))) if fails["n"] else orig_m(*a, **kw)
        g3 = ime.GameImeGuard(4242, backend=b3, main_hwnd=lambda _p: 100)
        f3 = g3.ensure(hwnd=100, phase="loading")
        self.assertTrue(f3["status"] == "IME_UNVERIFIED" and f3["attempt_count"] == 1 and "TimeoutError" in f3["attempts"][0]["error"])
        cc = len(b3.calls)
        g3.ensure(hwnd=100)
        self.assertEqual(cc, len(b3.calls))
        s3 = g3.ensure(hwnd=100, retry=True, phase="menu_settled")
        self.assertEqual(("IME_CLOSED", 2, ["loading", "menu_settled"], ["IME_UNVERIFIED", "IME_CLOSED"], False),
                         (s3["status"], s3["attempt_count"], [r["phase"] for r in s3["attempts"]], [r["status"] for r in s3["attempts"]], s3["after"]))
        b4_calls = len(b3.calls)
        g3.ensure(hwnd=100, retry=True, phase="arrival")
        self.assertEqual(b4_calls, len(b3.calls))
        for foreign in (False, True):
            b4 = Backend()
            if foreign: b4.owners[300] = 9999
            else: b4.timeout = True
            g4 = ime.GameImeGuard(4242, backend=b4, main_hwnd=lambda _p: 100)
            for ph in ("loading", "menu_settled", "arrival"):
                out4 = g4.ensure(hwnd=100, retry=True, phase=ph)
                self.assertEqual("IME_UNVERIFIED", out4["status"])
            self.assertEqual((3, ["loading", "menu_settled", "arrival"]), (out4["attempt_count"], [a["phase"] for a in out4["attempts"]]))
            if foreign: self.assertFalse(any(c[0] == "timeout_message" for c in b4.calls))
            else: self.assertTrue(all("TimeoutError" in a["error"] for a in out4["attempts"]))
            c4 = len(b4.calls)
            g4.ensure(hwnd=100, retry=True, phase="idle")
            self.assertEqual((c4, 3), (len(b4.calls), g4.last["attempt_count"]))
