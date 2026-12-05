"""W-M2-4 WN-13: 4-state WASAPI classifier and caller-STA safety."""
import ctypes, os, sys, threading, unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_audio as au


def fake(**info):
    return lambda: info


class Classifier(unittest.TestCase):
    def test_four_states(self):
        cases = [({"rate": 48000, "name": "Speakers (Realtek)"}, False, "PASS"),
                 ({"rate": 44100, "name": "Headphones"}, True, "PASS"),
                 ({"rate": 48000, "name": "Remote Audio"}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 48000, "name": "CABLE Input (VB-Audio Virtual Cable)"}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 48000, "name": "Speakers", "remote": True}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 32000, "name": "Speakers"}, True, "WARN_VIRTUAL_OR_RDP"),
                 ({"rate": 96000, "name": "Speakers"}, False, "FAIL_UNSAFE_SAMPLE_RATE"),
                 ({"rate": 192000, "name": "Remote Audio", "remote": True}, True, "FAIL_UNSAFE_SAMPLE_RATE"),
                 ({"hr": 0x80070490}, False, "WARN_VIRTUAL_OR_RDP"),
                 ({"hr": 0x80070490}, True, "FAIL_NO_RENDER_ENDPOINT"),
                 ({"hr": 0x88890004}, True, "FAIL_NO_RENDER_ENDPOINT")]
        for info, live, want in cases:
            got = au.probe_default_audio_format(backend=fake(**info), live_launch=live)
            self.assertEqual(want, got["state"], (info, live))
            self.assertIn(got["state"], au.AUDIO_STATES)
        self.assertEqual("AUDIO_SAMPLE_RATE_ABOVE_48KHZ", au.probe_default_audio_format(backend=fake(rate=384000))["code"])
        self.assertEqual("AUDIO_NO_RENDER_ENDPOINT", au.probe_default_audio_format(backend=fake(hr=1), live_launch=True)["code"])


@unittest.skipUnless(os.name == "nt", "WASAPI is Windows-only")
class LiveWasapi(unittest.TestCase):
    def test_live_probe_returns_a_state(self):
        self.assertIn(au.probe_default_audio_format()["state"], au.AUDIO_STATES)

    def test_caller_sta_survives_rpc_e_changed_mode(self):
        ole, out = ctypes.WinDLL("ole32"), {}
        ole.CoInitializeEx.argtypes, ole.CoInitializeEx.restype = [ctypes.c_void_p, ctypes.c_uint32], ctypes.c_long
        ole.CoUninitialize.argtypes, ole.CoUninitialize.restype = [], None

        def worker():
            out["sta"] = ole.CoInitializeEx(None, 2) & 0xFFFFFFFF
            out["info"] = au._wasapi()
            out["again"] = ole.CoInitializeEx(None, 2) & 0xFFFFFFFF
            for _ in range(2):
                ole.CoUninitialize()
        t = threading.Thread(target=worker)
        t.start()
        t.join(30)
        self.assertEqual(0, out["sta"])
        self.assertIn("rate", out["info"])
        self.assertEqual(1, out["again"], "the caller's STA must still be initialized (S_FALSE)")


def fake_ole(init, create=0x80070490):
    calls = []

    def fn(name, result=0):
        def f(*args):
            calls.append(name)
            return result
        return f
    ole = SimpleNamespace(CoInitializeEx=fn("init", init), CoCreateInstance=fn("create", create), CoUninitialize=fn("uninit"),
                          CoTaskMemFree=fn("free"), PropVariantClear=fn("clear"))
    return ole, calls


class ComLifetime(unittest.TestCase):
    """Fake ole32: CoCreateInstance fails, so no vtable is ever touched; only the init/uninit pairing is checked."""
    def run_with(self, init, create=0x80070490):
        ole, calls = fake_ole(init, create)
        return au._wasapi(ole=ole, user32=SimpleNamespace(GetSystemMetrics=lambda i: 0)), calls

    def test_s_ok_and_s_false_are_uninitialized(self):
        for init in (au.S_OK, au.S_FALSE):
            info, calls = self.run_with(init)
            self.assertEqual((["init", "create", "uninit"], "NO_DEFAULT_ENDPOINT"), (calls, info["endpoint"]))

    def test_changed_mode_never_uninitializes(self):
        info, calls = self.run_with(au.RPC_E_CHANGED_MODE)
        self.assertEqual(["init", "create"], calls)
        self.assertEqual(au.E_NOTFOUND, info["hr"])

    def test_com_failure_returns_before_any_call(self):
        info, calls = self.run_with(0x8000FFFF)
        self.assertEqual((["init"], "COM_UNAVAILABLE"), (calls, info["endpoint"]))

    def test_invalidated_hdmi_endpoint_is_named(self):
        info, calls = self.run_with(au.S_OK, au.AUDCLNT_E_DEVICE_INVALIDATED)
        self.assertEqual(("ENDPOINT_INVALIDATED", "uninit"), (info["endpoint"], calls[-1]))
        got = au.probe_default_audio_format(backend=lambda: info, live_launch=True)
        self.assertEqual(("FAIL_NO_RENDER_ENDPOINT", "ENDPOINT_INVALIDATED"), (got["state"], got["reason"]))
        old = au.probe_default_audio_format(backend=fake(hr=au.E_NOTFOUND))
        self.assertEqual(("WARN_VIRTUAL_OR_RDP", "NO_DEFAULT_ENDPOINT"), (old["state"], old["reason"]))
        self.assertIsNone(au.probe_default_audio_format(backend=fake(rate=48000, name="Speakers"))["reason"])


if __name__ == "__main__":
    unittest.main()
