"""Offline unit tests for universal cloud/local/harness model connector and Track 2 fixes."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import modops  # noqa: F401
import modops_add as add
import modops_models as models
import modops_translate as tr
import modops_vision as vision

_TINY_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 128


class UniversalModelsTests(unittest.TestCase):
    def setUp(self):
        vision.reset_tripped_backends()
        self.tmp = tempfile.TemporaryDirectory(prefix="dbw-umod-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.settings = self.root / "local-settings.json"
        self.img = self.root / "frame.png"
        self.img.write_bytes(_TINY_PNG)

    def _write_cfg(self, models_cfg):
        self.settings.write_text(json.dumps({"models": models_cfg}), encoding="utf-8")
        return self.settings

    def test_remote_cloud_providers_blocked_by_default(self):
        cfg = self._write_cfg({
            "providers": [
                {"id": "openai-cloud", "protocol": "openai", "base_url": "https://api.openai.com", "models": ["gpt-5"]},
                {"id": "claude-cloud", "protocol": "anthropic", "base_url": "https://api.anthropic.com", "models": ["claude-sonnet-5"]},
                {"id": "gemini-cloud", "protocol": "gemini", "base_url": "https://generativelanguage.googleapis.com", "models": ["gemini-4-neon"]},
            ],
        })
        listing = models.detect(settings=cfg, include_models=False)
        by_name = {row["name"]: row for row in listing["backends"]}
        for pid in ("provider:openai-cloud", "provider:claude-cloud", "provider:gemini-cloud"):
            self.assertEqual(by_name[pid]["status"], "PAID_API_BLOCKED")
            self.assertEqual(by_name[pid]["reason"], "PAID_API_PROVIDER_NO_OWNER_APPROVAL")
            seen = []
            res = models.run("screen", '{"a":1}', backend=pid, settings=cfg, listing=listing,
                             http_post=lambda *a, **kw: seen.append((a, kw)))
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "PAID_API_BLOCKED")
            self.assertEqual(seen, [])

    def test_missing_api_key_env_fails_closed(self):
        cfg = self._write_cfg({
            "providers": [
                {"id": "openai-cloud", "protocol": "openai", "base_url": "https://api.openai.com",
                 "models": ["gpt-5"], "allow_paid": True, "api_key_env": "DBW_NONEXISTENT_API_KEY"},
            ],
        })
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DBW_NONEXISTENT_API_KEY", None)
            listing = models.detect(settings=cfg, include_models=False)
            row = next(r for r in listing["backends"] if r["name"] == "provider:openai-cloud")
            self.assertEqual(row["status"], "UNAVAILABLE")
            self.assertEqual(row["reason"], "API_KEY_ENV_MISSING")
            res = models.run("screen", '{"a":1}', backend="provider:openai-cloud", settings=cfg, listing=listing)
            self.assertFalse(res["ok"])
            self.assertEqual(res["status"], "UNAVAILABLE")
            self.assertEqual(res["error"], "API_KEY_ENV_MISSING")

    def test_all_four_protocol_adapters_text_and_vision_and_secret_redaction(self):
        secret = "sk-test-secret-never-log-987654321"
        cfg = self._write_cfg({
            "providers": [
                {"id": "oai", "protocol": "openai", "base_url": "https://api.openai.com/v1",
                 "models": ["gpt-5"], "allow_paid": True, "api_key_env": "DBW_TEST_KEY"},
                {"id": "ant", "protocol": "anthropic", "base_url": "https://api.anthropic.com",
                 "models": ["claude-sonnet-5"], "allow_paid": True, "api_key_env": "DBW_TEST_KEY"},
                {"id": "gem", "protocol": "gemini", "base_url": "https://generativelanguage.googleapis.com",
                 "models": ["gemini-4-neon"], "allow_paid": True, "api_key_env": "DBW_TEST_KEY"},
                {"id": "oll", "protocol": "ollama", "base_url": "http://127.0.0.1:11434",
                 "models": ["qwen3-vl"], "supports_vision": True},
            ],
            "jobs": {"vision": [{"backend": "provider:gem", "model": "gemini-4-neon"}]},
        })
        calls = []

        def fake_http(url, *, payload=None, headers=None, timeout=15):
            calls.append((url, payload, headers))
            ans = json.dumps({"choice": "ok", "confidence": 0.98, "reason": "menu sharp"})
            if url.endswith("/chat/completions"):
                return {"choices": [{"message": {"content": ans}}]}
            if url.endswith("/v1/messages"):
                return {"content": [{"type": "text", "text": ans}]}
            if ":generateContent" in url:
                return {"candidates": [{"content": {"parts": [{"text": ans}]}}]}
            if url.endswith("/api/chat"):
                return {"message": {"content": ans}}
            raise AssertionError(f"unexpected URL {url}")

        with mock.patch.dict(os.environ, {"DBW_TEST_KEY": secret}):
            listing = models.detect(settings=cfg, include_models=False)
            profile = self.root / "profile"
            for pid, expected_url_tail, hdr_key in (
                ("provider:oai", "/v1/chat/completions", "Authorization"),
                ("provider:ant", "/v1/messages", "x-api-key"),
                ("provider:gem", "/v1beta/models/gemini-4-neon:generateContent", "x-goog-api-key"),
                ("provider:oll", "/api/chat", None),
            ):
                res = models.run("screen", "check json", backend=pid, settings=cfg, profile_dir=profile,
                                 listing=listing, http_post=fake_http)
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["answer"]["choice"], "ok")
                url, _payload, hdrs = calls[-1]
                self.assertTrue(url.endswith(expected_url_tail), url)
                self.assertNotIn(secret, url)
                if hdr_key:
                    self.assertIn(secret, hdrs[hdr_key])

                vis = vision.judge(
                    self.img, "Menu legible?", {"ok": "Yes", "bad": "No"}, "ok",
                    settings=cfg, listing={
                        **listing,
                        "jobs": {**listing["jobs"], "vision": [{"backend": pid}]},
                    },
                    http_post=fake_http,
                )
                self.assertEqual(vis["status"], "PASS", vis)
                self.assertEqual(vis["backend"], pid)

            log_text = (profile / "modops-models.jsonl").read_text(encoding="utf-8")
            self.assertNotIn(secret, log_text)
            gem_payload = [p for u, p, _ in calls if ":generateContent" in u and "inlineData" in json.dumps(p)]
            self.assertEqual(len(gem_payload), 1)

    def test_ssrf_and_provider_url_validation(self):
        for bad in (
            "http://api.openai.com/v1",
            "https://169.254.169.254/latest/meta-data",
            "https://10.0.0.1/v1",
            "https://user:pw@api.openai.com/v1",
            "https://api.openai.com/v1?key=leak",
            "https://metadata.internal/v1",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models.provider_url(bad, allow_remote=True)

        fake_addr = [(2, 1, 0, "", ("169.254.169.254", 443))]
        with mock.patch.object(models.socket, "getaddrinfo", return_value=fake_addr):
            with self.assertRaisesRegex(ValueError, "private or link-local"):
                models._http_json("https://evil.example/v1", allow_remote=True)

    def test_custom_harness_and_executables_override_and_isolation(self):
        fake_exe = self.root / "custom_cli.exe"
        fake_exe.write_bytes(b"MZ")
        cfg = self._write_cfg({
            "executables": {"my-safe": str(fake_exe)},
            "harnesses": [
                {"name": "my-unsafe", "executable": str(fake_exe), "argv": [str(fake_exe), "--print"]},
                {"name": "my-safe", "executable": "my-safe", "tool_isolation": "documented_no_tools",
                 "context_disabled": True, "supports_vision": False,
                 "argv": ["my-safe", "--no-tools", "@{prompt_file}"], "models": ["m1"]},
            ],
        })
        listing = models.detect(settings=cfg, include_models=False)
        by_name = {r["name"]: r for r in listing["backends"]}
        self.assertEqual(by_name["harness:my-unsafe"]["status"], "UNSAFE_TOOLS")
        self.assertEqual(by_name["harness:my-safe"]["status"], "AVAILABLE")
        res = models.run(
            "screen", "hello", backend="harness:my-safe", settings=cfg, listing=listing,
            runner=lambda argv, **kw: {"status": "OK", "stdout": b'{"ok":true}', "stderr": b""},
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["answer"], {"ok": True})
        vis = vision.judge(
            self.img, "Menu?", {"ok": "Yes", "bad": "No"}, "ok", settings=cfg,
            listing={**listing, "jobs": {"vision": [{"backend": "harness:my-safe", "model": "m1"}]}},
        )
        self.assertEqual(vis["status"], "UNVERIFIED")
        self.assertIn("VISION_ATTACHMENT_UNSUPPORTED", vis["reason"])

    def test_extra_local_ports_probed_only_when_opted_in(self):
        cfg_default = self._write_cfg({})
        listing_default = models.detect(settings=cfg_default, include_models=False, port_probe=lambda _p: False)
        names_default = {r["name"] for r in listing_default["backends"]}
        self.assertNotIn("openai-compatible:8095", names_default)
        cfg_extra = self._write_cfg({"probe_extra_local_ports": True})
        listing_extra = models.detect(settings=cfg_extra, include_models=False, port_probe=lambda p: p == 8095)
        names_extra = {r["name"]: r for r in listing_extra["backends"]}
        self.assertIn("openai-compatible:8095", names_extra)
        self.assertIn("openai-compatible:8000", names_extra)
        self.assertIn("openai-compatible:5000", names_extra)

    def test_pending_click_page_preserves_data_attributes(self):
        page = self.root / "modops-nexus-click.html"
        page.write_text(
            '<!doctype html><ol>\n'
            '<li data-group="4k"><a href="https://www.nexusmods.com/skyrimspecialedition/mods/4974'
            '?tab=files&amp;file_id=10639">Dragon Priest by Kajuan 2K (1.2)</a> \u2014 click Files / Slow Download</li>\n'
            '<li data-group="compat"><a href="https://www.nexusmods.com/skyrimspecialedition/mods/100'
            '?tab=files&amp;file_id=200">Patch (1.0)</a> \u2014 click Files / Slow Download</li>\n'
            '</ol>\n',
            encoding="utf-8",
        )
        self.assertEqual([], add.pending_nexus_click_entries(page))
        page.write_text(
            '<!doctype html><ol>\n'
            '<li><a href="https://www.nexusmods.com/skyrimspecialedition/mods/50'
            '?tab=files&amp;file_id=70">Required (1.0)</a> \u2014 click Files / Slow Download</li>\n'
            '<li data-group="compat"><a href="https://www.nexusmods.com/skyrimspecialedition/mods/100'
            '?tab=files&amp;file_id=200">Patch (1.0)</a> \u2014 click Files / Slow Download</li>\n'
            '</ol>\n',
            encoding="utf-8",
        )
        rows = add.pending_nexus_click_entries(page)
        self.assertEqual([(50, 70)], [(r["modid"], r["fileid"]) for r in rows])

    def test_load_dictionary_cache_is_safe_and_invalidates(self):
        dic = self.root / "cht-dictionary.json"
        dic.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}), encoding="utf-8")
        first = tr.load_dictionary(dic)
        self.assertEqual(first, {"Iron Sword": "鐵劍"})
        first["Iron Sword"] = "MUTATED"
        with mock.patch.object(Path, "read_text", side_effect=AssertionError("should hit cache")):
            second = tr.load_dictionary(dic)
        self.assertEqual(second, {"Iron Sword": "鐵劍"})
        dic.write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"}}), encoding="utf-8")
        third = tr.load_dictionary(dic)
        self.assertEqual(third, {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍"})


if __name__ == "__main__":
    unittest.main()
