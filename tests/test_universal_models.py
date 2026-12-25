"""Offline unit tests for universal cloud/local/harness model connector and Track 2 fixes."""
from __future__ import annotations
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import modops  # noqa: F401
import modops_models as models, modops_translate as tr, modops_vision as vision

_TINY_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 128

class UniversalModelsTests(unittest.TestCase):
    def setUp(self):
        vision.reset_tripped_backends()
        self.enterContext(mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}))
        self.tmp = tempfile.TemporaryDirectory(prefix="dbw-umod-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.settings, self.img = self.root / "local-settings.json", self.root / "frame.png"
        self.img.write_bytes(_TINY_PNG)

    _write_cfg = lambda self, models_cfg: (self.settings.write_text(json.dumps({"models": models_cfg}), encoding="utf-8"), self.settings)[-1]

    def test_local_protocols_and_vision(self):
        calls, ans = [], json.dumps({"choice": "ok", "confidence": 0.98, "reason": "menu sharp"})
        cfg = self._write_cfg({"providers": [{"id": "oai", "protocol": "openai", "base_url": "http://127.0.0.1:1234/v1", "models": ["m"], "supports_vision": True},
                                             {"id": "oll", "protocol": "ollama", "base_url": "http://127.0.0.1:11434", "models": ["qwen3-vl"], "supports_vision": True},
                                             {"id": "cloud", "protocol": "openai", "base_url": "https://api.openai.com/v1", "models": ["gpt-5"]}]})
        def fake_http(url, *, payload=None, timeout=15):
            calls.append((url, payload))
            return {"message": {"content": ans}} if url.endswith("/api/chat") else {"choices": [{"message": {"content": ans}}]}
        with mock.patch.object(models, "skyrim_live", return_value=False), mock.patch.object(models, "probe_local_models", return_value=[]):
            listing = models.detect(settings=cfg, include_models=False, port_probe=lambda p: p in (1234, 11434))
            for pid, tail, image in (("provider:oai", "/v1/chat/completions", "image_url"), ("provider:oll", "/api/chat", "images")):
                res = models.run("screen", "check json", backend=pid, settings=cfg, listing=listing, http_post=fake_http)
                vis = vision.judge(self.img, "Menu legible?", {"ok": "Yes", "bad": "No"}, "ok", settings=cfg, listing={**listing, "jobs": {**listing["jobs"], "vision": [{"backend": pid}]}}, http_post=fake_http)
                self.assertEqual((True, "ok", True, "PASS", pid, True), (res["ok"], res["answer"]["choice"], calls[-1][0].endswith(tail), vis["status"], vis["backend"], image in json.dumps(calls[-1][1])))
        cloud = next(r for r in listing["backends"] if r["name"] == "provider:cloud")  # a paid cloud is reached through a harness only
        self.assertEqual(("UNAVAILABLE", "UNSAFE_PROVIDER_URL"), (cloud["status"], cloud["reason"]))

    def test_custom_harness_and_dict_cache(self):
        fake_exe = self.root / "custom_cli.exe"
        fake_exe.write_bytes(b"MZ")
        cfg = self._write_cfg({"executables": {"my-safe": str(fake_exe)}, "harnesses": [{"name": "my-unsafe", "executable": str(fake_exe), "argv": [str(fake_exe), "--print"]},
                               {"name": "my-safe", "executable": "my-safe", "tool_isolation": "documented_no_tools", "context_disabled": True, "supports_vision": False, "argv": ["my-safe", "--no-tools", "@{prompt_file}"], "models": ["m1"]}]})
        listing = models.detect(settings=cfg, include_models=False)
        by_name = {r["name"]: r for r in listing["backends"]}
        res = models.run("screen", "hello", backend="harness:my-safe", settings=cfg, listing=listing, runner=lambda argv, **kw: {"status": "OK", "stdout": b'{"ok":true}', "stderr": b""})
        vis = vision.judge(self.img, "Menu?", {"ok": "Yes", "bad": "No"}, "ok", settings=cfg, listing={**listing, "jobs": {"vision": [{"backend": "harness:my-safe", "model": "m1"}]}})
        self.assertEqual(("UNSAFE_TOOLS", "AVAILABLE", True, {"ok": True}, "UNVERIFIED", True), (by_name["harness:my-unsafe"]["status"], by_name["harness:my-safe"]["status"], res["ok"], res["answer"], vis["status"], "VISION_ATTACHMENT_UNSUPPORTED" in vis["reason"]))
        dic = self.root / "cht-dictionary.json"
        dic.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}), encoding="utf-8")
        first = tr.load_dictionary(dic)
        self.assertEqual({"Iron Sword": "鐵劍"}, first)
        first["Iron Sword"] = "MUTATED"
        with mock.patch.object(Path, "read_text", side_effect=AssertionError("should hit cache")):
            self.assertEqual({"Iron Sword": "鐵劍"}, tr.load_dictionary(dic))
        dic.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}), encoding="utf-8")
        self.assertEqual({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}, tr.load_dictionary(dic))
