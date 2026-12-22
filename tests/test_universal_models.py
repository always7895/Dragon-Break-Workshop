"""Offline unit tests for universal cloud/local/harness model connector and Track 2 fixes."""
from __future__ import annotations
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import modops  # noqa: F401
import modops_add as add, modops_models as models, modops_translate as tr, modops_vision as vision

_TINY_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 128

class UniversalModelsTests(unittest.TestCase):
    def setUp(self):
        vision.reset_tripped_backends()
        self.tmp = tempfile.TemporaryDirectory(prefix="dbw-umod-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.settings, self.img = self.root / "local-settings.json", self.root / "frame.png"
        self.img.write_bytes(_TINY_PNG)

    _write_cfg = lambda self, models_cfg: (self.settings.write_text(json.dumps({"models": models_cfg}), encoding="utf-8"), self.settings)[-1]

    def test_cloud_blocks_missing_env_and_ssrf(self):
        cfg = self._write_cfg({"providers": [{"id": "openai-cloud", "protocol": "openai", "base_url": "https://api.openai.com", "models": ["gpt-5"]},
                                             {"id": "claude-cloud", "protocol": "anthropic", "base_url": "https://api.anthropic.com", "models": ["claude-sonnet-5"]},
                                             {"id": "gemini-cloud", "protocol": "gemini", "base_url": "https://generativelanguage.googleapis.com", "models": ["gemini-4-neon"]}]})
        listing = models.detect(settings=cfg, include_models=False)
        by_name = {r["name"]: r for r in listing["backends"]}
        for pid in ("provider:openai-cloud", "provider:claude-cloud", "provider:gemini-cloud"):
            seen = []
            res = models.run("screen", '{"a":1}', backend=pid, settings=cfg, listing=listing, http_post=lambda *a, **kw: seen.append((a, kw)))
            self.assertEqual(("PAID_API_BLOCKED", "PAID_API_PROVIDER_NO_OWNER_APPROVAL", False, "PAID_API_BLOCKED", []), (by_name[pid]["status"], by_name[pid]["reason"], res["ok"], res["status"], seen))
        cfg2 = self._write_cfg({"providers": [{"id": "openai-cloud", "protocol": "openai", "base_url": "https://api.openai.com", "models": ["gpt-5"], "allow_paid": True, "api_key_env": "DBW_NONEXISTENT_API_KEY"}]})
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DBW_NONEXISTENT_API_KEY", None)
            l2 = models.detect(settings=cfg2, include_models=False)
            row, res2 = next(r for r in l2["backends"] if r["name"] == "provider:openai-cloud"), models.run("screen", '{"a":1}', backend="provider:openai-cloud", settings=cfg2, listing=l2)
            self.assertEqual(("UNAVAILABLE", "API_KEY_ENV_MISSING", False, "UNAVAILABLE", "API_KEY_ENV_MISSING"), (row["status"], row["reason"], res2["ok"], res2["status"], res2["error"]))
        for bad in ("http://api.openai.com/v1", "https://169.254.169.254/latest/meta-data", "https://10.0.0.1/v1", "https://user:pw@api.openai.com/v1", "https://api.openai.com/v1?key=leak", "https://metadata.internal/v1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError): models.provider_url(bad, allow_remote=True)
        with mock.patch.object(models.socket, "getaddrinfo", return_value=[(2, 1, 0, "", ("169.254.169.254", 443))]), self.assertRaisesRegex(ValueError, "private or link-local"):
            models._http_json("https://evil.example/v1", allow_remote=True)

    def test_protocol_adapters_vision_and_redaction(self):
        secret, calls, ans = "sk-test-secret-never-log-987654321", [], json.dumps({"choice": "ok", "confidence": 0.98, "reason": "menu sharp"})
        cfg = self._write_cfg({"allow_paid": True, "providers": [{"id": "oai", "protocol": "openai", "base_url": "https://api.openai.com/v1", "models": ["gpt-5"], "allow_paid": True, "api_key_env": "DBW_TEST_KEY"},
                                             {"id": "ant", "protocol": "anthropic", "base_url": "https://api.anthropic.com", "models": ["claude-sonnet-5"], "allow_paid": True, "api_key_env": "DBW_TEST_KEY"},
                                             {"id": "gem", "protocol": "gemini", "base_url": "https://generativelanguage.googleapis.com", "models": ["gemini-4-neon"], "allow_paid": True, "api_key_env": "DBW_TEST_KEY"},
                                             {"id": "oll", "protocol": "ollama", "base_url": "http://127.0.0.1:11434", "models": ["qwen3-vl"], "supports_vision": True}],
                               "jobs": {"vision": [{"backend": "provider:gem", "model": "gemini-4-neon"}]}})
        def fake_http(url, *, payload=None, headers=None, timeout=15):
            calls.append((url, payload, headers))
            if url.endswith("/chat/completions"): return {"choices": [{"message": {"content": ans}}]}
            if url.endswith("/v1/messages"): return {"content": [{"type": "text", "text": ans}]}
            if ":generateContent" in url: return {"candidates": [{"content": {"parts": [{"text": ans}]}}]}
            if url.endswith("/api/chat"): return {"message": {"content": ans}}
            raise AssertionError(f"unexpected URL {url}")
        with mock.patch.dict(os.environ, {"DBW_TEST_KEY": secret, "MODOPS_ALLOW_PAID_API": "1"}):  # both paid gates on
            listing, profile = models.detect(settings=cfg, include_models=False, port_probe=lambda p: p == 11434), self.root / "profile"
            for pid, tail, hdr in (("provider:oai", "/v1/chat/completions", "Authorization"), ("provider:ant", "/v1/messages", "x-api-key"),
                                   ("provider:gem", "/v1beta/models/gemini-4-neon:generateContent", "x-goog-api-key"), ("provider:oll", "/api/chat", None)):
                res = models.run("screen", "check json", backend=pid, settings=cfg, profile_dir=profile, listing=listing, http_post=fake_http)
                url, _, hdrs = calls[-1]
                vis = vision.judge(self.img, "Menu legible?", {"ok": "Yes", "bad": "No"}, "ok", settings=cfg, listing={**listing, "jobs": {**listing["jobs"], "vision": [{"backend": pid}]}}, http_post=fake_http)
                self.assertTrue(res["ok"] and res["answer"]["choice"] == "ok" and url.endswith(tail) and secret not in url and (not hdr or secret in hdrs[hdr]) and (vis["status"], vis["backend"]) == ("PASS", pid))
            self.assertNotIn(secret, (profile / "modops-models.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(1, len([p for u, p, _ in calls if ":generateContent" in u and "inlineData" in json.dumps(p)]))

    def test_custom_harness_local_ports_click_page_and_dict_cache(self):
        fake_exe = self.root / "custom_cli.exe"
        fake_exe.write_bytes(b"MZ")
        cfg = self._write_cfg({"executables": {"my-safe": str(fake_exe)}, "harnesses": [{"name": "my-unsafe", "executable": str(fake_exe), "argv": [str(fake_exe), "--print"]},
                               {"name": "my-safe", "executable": "my-safe", "tool_isolation": "documented_no_tools", "context_disabled": True, "supports_vision": False, "argv": ["my-safe", "--no-tools", "@{prompt_file}"], "models": ["m1"]}]})
        listing = models.detect(settings=cfg, include_models=False)
        by_name = {r["name"]: r for r in listing["backends"]}
        res = models.run("screen", "hello", backend="harness:my-safe", settings=cfg, listing=listing, runner=lambda argv, **kw: {"status": "OK", "stdout": b'{"ok":true}', "stderr": b""})
        vis = vision.judge(self.img, "Menu?", {"ok": "Yes", "bad": "No"}, "ok", settings=cfg, listing={**listing, "jobs": {"vision": [{"backend": "harness:my-safe", "model": "m1"}]}})
        self.assertEqual(("UNSAFE_TOOLS", "AVAILABLE", True, {"ok": True}, "UNVERIFIED", True), (by_name["harness:my-unsafe"]["status"], by_name["harness:my-safe"]["status"], res["ok"], res["answer"], vis["status"], "VISION_ATTACHMENT_UNSUPPORTED" in vis["reason"]))
        names_def = {r["name"] for r in models.detect(settings=self._write_cfg({}), include_models=False, port_probe=lambda _p: False)["backends"]}
        names_ext = {r["name"] for r in models.detect(settings=self._write_cfg({"probe_extra_local_ports": True}), include_models=False, port_probe=lambda p: p == 8095)["backends"]}
        self.assertTrue("openai-compatible:8095" not in names_def and {"openai-compatible:8095", "openai-compatible:8000", "openai-compatible:5000"} <= names_ext)
        page = self.root / "modops-nexus-click.html"
        li = lambda attr, mid, fid, title: f'<li{attr}><a href="https://www.nexusmods.com/skyrimspecialedition/mods/{mid}?tab=files&amp;file_id={fid}">{title}</a> \u2014 click Files / Slow Download</li>\n'
        page.write_text("<!doctype html><ol>\n" + li(' data-group="4k"', 4974, 10639, "Dragon Priest by Kajuan 2K (1.2)") + li(' data-group="compat"', 100, 200, "Patch (1.0)") + "</ol>\n", encoding="utf-8")
        self.assertEqual([], add.pending_nexus_click_entries(page))
        page.write_text("<!doctype html><ol>\n" + li("", 50, 70, "Required (1.0)") + li(' data-group="compat"', 100, 200, "Patch (1.0)") + "</ol>\n", encoding="utf-8")
        self.assertEqual([(50, 70)], [(r["modid"], r["fileid"]) for r in add.pending_nexus_click_entries(page)])
        dic = self.root / "cht-dictionary.json"
        dic.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}), encoding="utf-8")
        first = tr.load_dictionary(dic)
        self.assertEqual({"Iron Sword": "鐵劍"}, first)
        first["Iron Sword"] = "MUTATED"
        with mock.patch.object(Path, "read_text", side_effect=AssertionError("should hit cache")):
            self.assertEqual({"Iron Sword": "鐵劍"}, tr.load_dictionary(dic))
        dic.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}), encoding="utf-8")
        self.assertEqual({"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}, tr.load_dictionary(dic))

    def test_env_engine_and_detected_harnesses_connect(self):
        cfg, exe = self._write_cfg({}), self.img.replace(self.root / "opencode.exe")
        env = {"MODOPS_LOCAL_LLM_URLS": "http://127.0.0.1:9123, http://10.0.0.5:9124,https://evil.example/v1", "OLLAMA_HOST": "0.0.0.0:9125"}
        get = lambda url: {"http://127.0.0.1:9123/v1/models": {"data": [{"id": "new-b"}, {"id": "new-a"}]}, "http://127.0.0.1:9125/api/tags": {"models": [{"name": "q:8b"}]}}[url]
        kw = dict(port_probe=lambda p: 9100 < p < 9200, http_get=get, env=env, which_fn=lambda n: str(exe) if n in ("opencode", "omp") else None)
        with mock.patch.object(models, "_CLI_DIRS", ()):
            for text, item in ((b"--no-tools-x", []), (b"  --no-tools  off", ["harness:opencode"])):
                res = models.auto_connect_detected(cfg, runner=lambda argv, **k: {"status": "OK", "stdout": text, "stderr": b""}, **kw)
                self.assertEqual(item, [c["item"] for c in res["connected"] if c["item"].startswith("harness:")], res["skipped"])
        self.assertEqual((True, "omp"), ({"item": "omp", "reason": "READY_ON_PATH"} in res["skipped"], models.set_primary_backend(cfg, backend="harness:omp")["backend"]))
        self.assertEqual({"local-9123": ["new-a", "new-b"], "local-9125": ["q:8b"]}, {p["id"]: p["models"] for p in json.loads(cfg.read_text(encoding="utf-8"))["models"]["providers"]})
