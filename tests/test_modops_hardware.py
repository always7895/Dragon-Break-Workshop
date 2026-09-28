import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import fake_tasklist, make_mo2, modops, run  # noqa: E402

GIB = 1024 ** 3


def profile(vram_gib, ram_gib=32, refresh=60):
    return modops.hardware_profile([{"name": "GPU", "vram_bytes": int(vram_gib * GIB)}], {"width": 2560, "height": 1440, "refresh_hz": refresh},
                                   int(ram_gib * GIB), {"name": "CPU", "logical_cores": 8}, {})


class HardwareTierTests(unittest.TestCase):
    def test_tiers_follow_vram(self):
        self.assertEqual([profile(v)["tier"] for v in (32, 20, 16, 12, 10, 8, 6, 2)],
                         ["ultra", "ultra", "high", "high", "medium", "medium", "low", "low"])

    def test_low_ram_caps_the_tier(self):
        hw = profile(24, ram_gib=12)
        self.assertEqual(hw["tier"], "medium")
        self.assertTrue(hw["notes"])

    def test_frame_cap_follows_refresh(self):
        self.assertEqual([profile(12, refresh=r)["recommended"]["frame_cap"] for r in (240, 144, 120, 75, 60)], [237, 141, 117, 75, 60])

    def test_discrete_gpu_first(self):
        hw = modops.hardware_profile(sorted([{"name": "iGPU", "vram_bytes": GIB // 2}, {"name": "dGPU", "vram_bytes": 16 * GIB}],
                                            key=lambda g: -g["vram_bytes"]), {"refresh_hz": 144}, 32 * GIB, {}, {})
        self.assertEqual((hw["gpu"]["name"], hw["other_gpus"], hw["tier"]), ("dGPU", ["iGPU"], "high"))


class SettingsCheckTests(unittest.TestCase):
    def check(self, mods, apply=False):
        self.tmp = tempfile.TemporaryDirectory()
        hw = Path(self.tmp.name, "hw.json")
        hw.write_text(json.dumps(profile(32, refresh=240)))
        order = "".join(f"+{m}\r\n" for m in mods)
        mo2 = make_mo2(self.tmp.name, mods=mods, profiles={"QA": {"modlist": "# h\r\n" + order}})
        argv = ["--mo2", str(mo2), "settings-check", "--profile", "QA", "--hardware", str(hw)] + (["--apply"] if apply else [])
        data = Path(self.tmp.name, "Data")  # the game's Data folder is the lowest VFS layer; never read the real one
        data.mkdir()
        with fake_tasklist(), mock.patch.object(modops, "GAME_DATA", str(data)):
            code = run(argv)
        return code, mo2

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_generated_settings_when_owner_has_none(self):
        code, mo2 = self.check({"SSE Display Tweaks": {"SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\r\nFramerateLimit=144\r\n"}}, apply=True)
        self.assertEqual(code, 0)
        text = (mo2 / "mods" / "ModOps Generated Settings" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini").read_text()
        self.assertIn("FramerateLimit=237", text)
        self.assertIn("+ModOps Generated Settings", (mo2 / "profiles" / "QA" / "modlist.txt").read_text())

    def test_never_rewrites_the_owners_custom_ini(self):
        owner = "[Render]\r\nFramerateLimit=165\r\n"
        code, mo2 = self.check({"Owner Display": {"SKSE/Plugins/SSEDisplayTweaks_Custom.ini": owner},
                                "SSE Display Tweaks": {"SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\r\nFramerateLimit=144\r\n"}}, apply=True)
        self.assertEqual(code, 0)
        self.assertEqual((mo2 / "mods" / "Owner Display" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini").read_bytes(), owner.encode())
        self.assertFalse((mo2 / "mods" / "ModOps Generated Settings").exists())


if __name__ == "__main__":
    unittest.main()


class ModelConfigTests(unittest.TestCase):
    def setUp(self):
        import os
        self.saved = {k: os.environ.get(k) for k in ("MODOPS_LLM_BASE_URL", "MODOPS_LLM_MODEL", "MODOPS_LLM_API_KEY",
                                                     "MODOPS_LLM_ALLOW_REMOTE", "MODOPS_NO_MODEL_CONFIG")}
        for k in self.saved:
            os.environ.pop(k, None)

    def tearDown(self):
        import os
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    @staticmethod
    def protect(data: bytes) -> bytes:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
        src = BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
        out = BLOB()
        assert ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out))
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)

    @unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
    def test_cloud_choice_fills_environment_with_decrypted_key(self):
        import base64
        import os
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp, "model.json")
            cfg.write_text(json.dumps({"base_url": "https://api.example.com/v1", "model": "some-model", "remote": True,
                                       "api_key_dpapi": base64.b64encode(self.protect(b"sk-test")).decode()}))
            modops.apply_model_config(cfg)
        self.assertEqual((os.environ["MODOPS_LLM_BASE_URL"], os.environ["MODOPS_LLM_MODEL"], os.environ["MODOPS_LLM_API_KEY"],
                          os.environ["MODOPS_LLM_ALLOW_REMOTE"]), ("https://api.example.com/v1", "some-model", "sk-test", "1"))

    def test_environment_wins_and_opt_out_is_honoured(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp, "model.json")
            cfg.write_text(json.dumps({"base_url": "http://127.0.0.1:5000/v1", "model": "local"}))
            os.environ["MODOPS_NO_MODEL_CONFIG"] = "1"
            modops.apply_model_config(cfg)
            self.assertNotIn("MODOPS_LLM_BASE_URL", os.environ)
            os.environ.pop("MODOPS_NO_MODEL_CONFIG")
            os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:1234/v1"
            modops.apply_model_config(cfg)
            self.assertEqual(os.environ["MODOPS_LLM_BASE_URL"], "http://127.0.0.1:1234/v1")
