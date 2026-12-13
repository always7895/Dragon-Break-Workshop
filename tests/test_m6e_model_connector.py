"""Offline tests for the M6-E model connector: presets, local discovery and safe settings edits."""
from __future__ import annotations
import contextlib, io, json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import modops  # noqa: F401
import modops_models as models

_NO_PROBE = {"include_models": False, "light": True, "port_probe": lambda _p: False}


class ModelConnectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dbw-m6e-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = self.root / "local-settings.json"
        self.cfg.write_text(json.dumps({
            "mo2_root": "D:/MO2", "service": {"profile": "ModOps-Main"},
            "models": {"cpu_only_models": ["x"], "jobs": {"translate": [{"backend": "agy"}]}}}), encoding="utf-8")
        self.exe = self.root / "mycli.exe"
        self.exe.write_bytes(b"MZ")
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "MODOPS_ALLOW_PAID_API"):
            os.environ.pop(name, None)

    def doc(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))

    def test_presets_are_safe(self):
        for name, p in models.PROVIDER_PRESETS.items():
            with self.subTest(provider=name):
                url = models.provider_url(p["base_url"], allow_remote=True)
                self.assertIn(p["protocol"], models.PROTOCOL_ADAPTERS)
                self.assertEqual(p["local"], url.startswith("http://127.0.0.1:"))
                self.assertFalse(any("key" in k and k != "api_key_env" for k in p))
                if not p["local"]:
                    self.assertTrue(p["allow_paid"])
                    models._validate_secret_free_env_name(p["api_key_env"])
        for name, h in models.HARNESS_PRESETS.items():
            with self.subTest(harness=name):
                argv = [h["executable"] or "custom", *h["argv"]]
                self.assertIsNone(models.harness_tools_disabled(h, argv))
                self.assertFalse(any(f in a for a in argv for f in models.DANGEROUS_FLAGS))
                self.assertNotIn(h["executable"], models.SHELLS)
                self.assertTrue(h["context_disabled"])

    def test_probe_local_models(self):
        seen = []
        def get(url):
            seen.append(url)
            if url.endswith("/api/tags"):
                return {"models": [{"name": "qwen2.5:14b"}, {"name": "bad name"}, {"name": "qwen2.5:14b"}, "x"]}
            return {"data": [{"id": "phi-4"}, {"id": "--yolo"}, {"id": "a;b"}, {"id": "llava"}]}
        self.assertEqual(["qwen2.5:14b"], models.probe_local_models("http://127.0.0.1:11434", "ollama", http_get=get))
        self.assertEqual(["llava", "phi-4"], models.probe_local_models("http://127.0.0.1:1234/v1", http_get=get))
        models.probe_local_models("http://127.0.0.1:8080", http_get=get)
        self.assertEqual(["http://127.0.0.1:11434/api/tags", "http://127.0.0.1:1234/v1/models",
                          "http://127.0.0.1:8080/v1/models"], seen)
        for bad in ("http://10.0.0.5:11434", "https://api.openai.com/v1", "http://127.0.0.1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models.probe_local_models(bad, http_get=get)
        def down(_url):
            raise OSError("refused")
        self.assertEqual([], models.probe_local_models("http://127.0.0.1:1234/v1", http_get=down))

    def test_discover_local_services(self):
        asked = []
        def get(url):
            asked.append(url)
            return {"models": [{"name": "qwen2.5:14b"}]} if "11434" in url else {"data": [{"id": "gemma"}]}
        rows = models.discover_local_services(port_probe=lambda p: p in (11434, 1234), http_get=get, extra_ports=False)
        by_port = {r["port"]: r for r in rows}
        self.assertEqual({11434, 1234, 8080}, set(by_port))
        self.assertEqual(("ollama", "http://127.0.0.1:11434", True, ["qwen2.5:14b"]),
                         tuple(by_port[11434][k] for k in ("protocol", "base_url", "reachable", "models")))
        self.assertEqual(("openai", ["gemma"]), (by_port[1234]["protocol"], by_port[1234]["models"]))
        self.assertEqual((False, []), (by_port[8080]["reachable"], by_port[8080]["models"]))
        self.assertEqual(2, len(asked))
        extra = models.discover_local_services(port_probe=lambda p: False, http_get=get)
        self.assertIn(8000, {r["port"] for r in extra})

    def test_local_provider_preserves_settings_and_dedups_jobs(self):
        for _ in range(2):
            res = models.configure_provider(self.cfg, pid="ollama", preset="ollama", set_jobs=["translate", "vision"])
        doc = self.doc()
        self.assertEqual(("D:/MO2", {"profile": "ModOps-Main"}, ["x"]),
                         (doc["mo2_root"], doc["service"], doc["models"]["cpu_only_models"]))
        self.assertEqual(("provider:ollama", True, "AVAILABLE"), (res["backend"], res["is_local"], res["status"]))
        self.assertNotIn("paid_dual_gate_hint", res)
        self.assertEqual(1, len(doc["models"]["providers"]))
        translate = doc["models"]["jobs"]["translate"]
        self.assertEqual([{"backend": "provider:ollama", "model": "qwen2.5:14b"}, {"backend": "agy"}], translate)
        self.assertEqual(1, [i["backend"] for i in doc["models"]["jobs"]["vision"]].count("provider:ollama"))
        models.configure_provider(self.cfg, pid="lms", preset="lm-studio", api_key_env="LMS_KEY", models=["m1", "m1"])
        lms = next(p for p in self.doc()["models"]["providers"] if p["id"] == "lms")
        self.assertEqual((["m1"], None, None), (lms["models"], lms.get("api_key_env"), lms.get("allow_paid")))
        self.assertNotIn("allow_paid", self.doc()["models"])

    def test_cloud_providers_keep_dual_gate(self):
        res = models.configure_provider(self.cfg, pid="openai", preset="openai", set_jobs="screen")
        self.assertEqual(("UNAVAILABLE", "API_KEY_ENV_MISSING", False), (res["status"], res["reason"], res["is_local"]))
        self.assertIn("MODOPS_ALLOW_PAID_API=1", res["paid_dual_gate_hint"])
        self.assertIn("OPENAI_API_KEY", res["paid_dual_gate_hint"])
        for preset in ("anthropic", "gemini"):
            models.configure_provider(self.cfg, pid=preset, preset=preset)
        block = self.doc()["models"]
        self.assertTrue(block["allow_paid"])
        stored = {p["id"]: (p["protocol"], p["api_key_env"], p["allow_paid"]) for p in block["providers"]}
        self.assertEqual({"openai": ("openai", "OPENAI_API_KEY", True), "anthropic": ("anthropic", "ANTHROPIC_API_KEY", True),
                          "gemini": ("gemini", "GEMINI_API_KEY", True)}, stored)
        row = lambda: next(r for r in models.detect(settings=self.cfg, **_NO_PROBE)["backends"] if r["name"] == "provider:openai")
        os.environ["OPENAI_API_KEY"] = "sk-test-not-real"
        self.assertEqual(("PAID_API_BLOCKED", "PAID_API_DUAL_GATE_BLOCKED"), (row()["status"], row()["reason"]))
        os.environ["MODOPS_ALLOW_PAID_API"] = "1"
        self.assertEqual("AVAILABLE", row()["status"])
        self.assertNotIn("sk-test-not-real", self.cfg.read_text(encoding="utf-8"))
        custom = models.configure_provider(self.cfg, pid="corp", protocol="openai", base_url="https://llm.example.com/v1",
                                           models="m", api_key_env="CORP_KEY", allow_paid=False)
        self.assertNotEqual("AVAILABLE", custom["status"])  # CORP_KEY is not set

    def test_provider_rejections_leave_file_untouched(self):
        before = self.cfg.read_bytes()
        bad_calls = [
            {"pid": "openai", "preset": "openai", "api_key_env": "sk-12345"},
            {"pid": "gemini", "preset": "gemini", "api_key_env": "AIzaSyDUMMYDUMMY"},
            {"pid": "groq", "preset": "openai", "api_key_env": "gsk_abc"},
            {"pid": "openai", "preset": "openai", "api_key_env": "PATH"},
            {"pid": "openai", "preset": "openai", "api_key_env": "openai_api_key"},
            {"pid": "corp", "protocol": "openai", "base_url": "https://llm.example.com/v1"},
            {"pid": "corp", "protocol": "soap", "base_url": "http://127.0.0.1:9000"},
            {"pid": "a/b", "preset": "ollama"}, {"pid": "x y", "preset": "ollama"}, {"pid": "provider:x", "preset": "ollama"},
            {"pid": "x", "preset": "nope"}, {"pid": "x", "preset": "ollama", "models": ["--yolo"]},
            {"pid": "x", "preset": "ollama", "set_jobs": ["paint"]},
        ] + [{"pid": "x", "protocol": "openai", "base_url": u, "api_key_env": "X_KEY"} for u in (
            "http://api.openai.com/v1", "https://169.254.169.254/latest", "https://10.0.0.1/v1",
            "https://u:p@api.openai.com/v1", "https://api.openai.com/v1?key=leak", "https://metadata.internal/v1")]
        for kwargs in bad_calls:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError) as ctx:
                models.configure_provider(self.cfg, **kwargs)
            self.assertNotIn("sk-12345", str(ctx.exception))
        self.assertEqual(before, self.cfg.read_bytes())
        with mock.patch.object(models.Path, "is_symlink", return_value=True), self.assertRaisesRegex(ValueError, "symlink"):
            models.configure_provider(self.cfg, pid="ollama", preset="ollama")
        self.cfg.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            models.configure_provider(self.cfg, pid="ollama", preset="ollama")
        self.assertEqual("{broken", self.cfg.read_text(encoding="utf-8"))

    def test_dict_shaped_providers_become_a_list(self):
        self.cfg.write_text(json.dumps({"models": {"endpoints": {"old": {"protocol": "ollama", "base_url": "http://127.0.0.1:11434"}}}}),
                            encoding="utf-8")
        models.configure_provider(self.cfg, pid="lms", preset="lm-studio")
        block = self.doc()["models"]
        self.assertEqual(["old", "lms"], [p["id"] for p in block["providers"]])
        self.assertNotIn("endpoints", block)

    def test_harness_setup_detect_and_run(self):
        res = models.configure_harness(self.cfg, name="safe", preset="custom", executable=str(self.exe),
                                       models=["m1"], set_jobs=["screen"])
        self.assertEqual(("harness:safe", "AVAILABLE", "DOCUMENTED_NO_TOOLS"), (res["backend"], res["status"], res["reason"]))
        block = self.doc()["models"]
        self.assertEqual(["mycli.exe", "--no-tools"], block["harnesses"][0]["argv"])
        self.assertEqual(str(self.exe), block["executables"]["harness:safe"])
        self.assertEqual({"backend": "harness:safe", "model": "m1"}, block["jobs"]["screen"][0])
        listing = models.detect(settings=self.cfg, **_NO_PROBE)
        self.assertEqual("AVAILABLE", next(r for r in listing["backends"] if r["name"] == "harness:safe")["status"])
        calls = []
        def runner(argv, **kw):
            calls.append((argv, kw))
            return {"status": "OK", "stdout": b'{"ok":true}', "stderr": b""}
        out = models.run("screen", "hello", backend="harness:safe", settings=self.cfg, listing=listing, runner=runner)
        self.assertEqual((True, {"ok": True}), (out["ok"], out["answer"]))
        self.assertEqual((str(self.exe), "--no-tools"), (calls[0][0][0], calls[0][0][1]))
        self.assertIn("hello", calls[0][1]["prompt"])

    def test_harness_rejections(self):
        before = self.cfg.read_bytes()
        exe = str(self.exe)
        for kwargs in ({"executable": "cmd.exe", "argv": ["--no-tools"]}, {"executable": "powershell", "argv": ["--no-tools"]},
                       {"executable": exe, "argv": ["--print"]}, {"executable": exe, "argv": ["--no-tools", "--yolo"]},
                       {"executable": exe, "argv": ["--no-tools", "--dangerously-skip-permissions"]},
                       {"executable": exe, "argv": ["--sandbox"]}, {"executable": exe, "argv": "--no-tools"},
                       {"executable": "bin/tool", "argv": ["--no-tools"]}, {"executable": str(self.root / "gone.exe"), "argv": ["--no-tools"]},
                       {"executable": str(self.root / "tool.cmd"), "argv": ["--no-tools"], "verify_exists": False},
                       {"executable": exe, "argv": ["--no-tools"], "stdin": "file"}, {"preset": "claude-cli"},
                       {"preset": "agy"}, {"executable": exe, "preset": "unknown"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                models.configure_harness(self.cfg, name="h", **kwargs)
        with self.assertRaisesRegex(ValueError, "agy-canary"):
            models.configure_harness(self.cfg, name="h", preset="agy")
        self.assertEqual(before, self.cfg.read_bytes())
        ok = models.configure_harness(self.cfg, name="ro", executable=exe, argv=["--sandbox", "read-only"])
        self.assertEqual("AVAILABLE", ok["status"])

    def test_executables_job_order_and_remove(self):
        self.assertEqual({"backend": "claude-cli", "executable": str(self.exe)},
                         models.set_cli_executable(self.cfg, backend="claude-cli", executable=str(self.exe)))
        self.assertEqual("harness:mytool", models.set_cli_executable(self.cfg, backend="mytool", executable=str(self.exe))["backend"])
        for kwargs in ({"backend": "agy", "executable": "C:/Windows/System32/cmd.exe"}, {"backend": "agy", "executable": "agy"},
                       {"backend": "omp", "executable": str(self.root / "missing.exe")}, {"backend": "a b", "executable": str(self.exe)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                models.set_cli_executable(self.cfg, **kwargs)
        res = models.set_job_order(self.cfg, job="choice", entries=["systemone", {"backend": "claude-cli", "model": "claude-sonnet-5-5", "thinking": "low"}])
        self.assertEqual([{"backend": "systemone"}, {"backend": "claude-cli", "model": "claude-sonnet-5-5", "thinking": "low"}], res["order"])
        for kwargs in ({"job": "paint", "entries": []}, {"job": "choice", "entries": [{"backend": "x", "thinking": "huge"}]},
                       {"job": "choice", "entries": [{"backend": "x", "model": "a b"}]}, {"job": "choice", "entries": [{"backend": "x", "extra": 1}]},
                       {"job": "choice", "entries": "systemone"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                models.set_job_order(self.cfg, **kwargs)
        models.configure_provider(self.cfg, pid="ollama", preset="ollama", set_jobs=["vision", "translate"])
        models.configure_harness(self.cfg, name="safe", preset="custom", executable=str(self.exe), set_jobs=["screen"])
        models.set_job_order(self.cfg, job="triage", entries=["harness:safe"])
        models.remove_backend(self.cfg, target="provider:ollama")
        models.remove_backend(self.cfg, target="harness:safe")
        block = self.doc()["models"]
        self.assertEqual(([], []), (block["providers"], block["harnesses"]))
        self.assertNotIn("harness:safe", block["executables"])
        self.assertEqual([{"backend": "agy"}], block["jobs"]["translate"])
        self.assertNotIn("triage", block["jobs"])  # emptied: back to the default order
        self.assertFalse(any(i["backend"] in ("provider:ollama", "harness:safe") for order in block["jobs"].values() for i in order))
        self.assertEqual("claude-cli", models.remove_backend(self.cfg, target="claude-cli")["removed"])
        self.assertNotIn("claude-cli", self.doc()["models"]["executables"])
        with self.assertRaises(ValueError):
            models.remove_backend(self.cfg, target="provider:ghost")

    def test_diagnose_setup(self):
        listing = {"backends": [
            {"name": "provider:openai", "status": "PAID_API_BLOCKED", "reason": "PAID_API_DUAL_GATE_BLOCKED",
             "provider_config": {"api_key_env": "OPENAI_API_KEY"}},
            {"name": "provider:gemini", "status": "UNAVAILABLE", "reason": "API_KEY_ENV_MISSING",
             "provider_config": {"api_key_env": "GEMINI_API_KEY"}},
            {"name": "agy", "status": "UNSAFE_TOOLS", "reason": "AGY_CANARY_NOT_VERIFIED"},
            {"name": "omp", "status": "UNAVAILABLE", "reason": "ISOLATED_NO_AUTH"},
            {"name": "openai-compatible:1234", "status": "UNAVAILABLE", "reason": "LOCAL_PORT_CLOSED"},
            {"name": "openai-compatible:8080", "status": "UNAVAILABLE", "reason": "GPU_RESERVED_CPU_ONLY_UNVERIFIED"},
            {"name": "claude-cli", "status": "AVAILABLE", "reason": "FOUND_ON_PATH"},
            {"name": "pi", "status": "UNSAFE_TOOLS", "reason": "SOMETHING_ELSE"}]}
        actions = {r["backend"]: r["action"] for r in models.diagnose_setup(listing)}
        self.assertEqual({"provider:openai", "provider:gemini", "agy", "omp", "openai-compatible:1234", "openai-compatible:8080"}, set(actions))
        self.assertTrue("OPENAI_API_KEY" in actions["provider:openai"] and "MODOPS_ALLOW_PAID_API=1" in actions["provider:openai"])
        self.assertIn("GEMINI_API_KEY", actions["provider:gemini"])
        self.assertIn("--agy-canary --profile-dir <MO2 profile path>", actions["agy"])
        doc = (Path(__file__).resolve().parents[1] / "docs" / "MODELS.md").read_text(encoding="utf-8")
        self.assertTrue("--agy-canary --profile-dir <MO2 profile path>" in doc and "`--no-allow-paid`" in doc)
        self.assertIn("omp --profile=modops login openai-codex", actions["omp"])
        self.assertIn("local model server", actions["openai-compatible:1234"])
        self.assertTrue("provider:<id>" in actions["openai-compatible:8080"] and "cpu_only_models" in actions["openai-compatible:8080"])
        self.assertEqual([], models.diagnose_setup({}))

    def test_cli_setup_flags(self):
        def cli(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = models.main(["--config", str(self.cfg), *argv])
            return code, buf.getvalue()
        code, out = cli("--add-provider", "ollama", "--jobs", "translate")
        self.assertEqual((0, "provider:ollama"), (code, json.loads(out)["backend"]))
        code, out = cli("--add-provider", "openai", "--api-key-env", "sk-live-secret-123")
        self.assertEqual(2, code)
        self.assertNotIn("sk-live-secret-123", out)
        code, out = cli("--add-harness", "custom", "--name", "ro", "--executable", str(self.exe))
        self.assertEqual((0, "harness:ro"), (code, json.loads(out)["backend"]))
        self.assertEqual(0, cli("--remove", "harness:ro")[0])
        self.assertEqual(2, cli("--add-harness", "omp")[0])


    def test_paid_approval_is_never_implied(self):
        cloud = {"protocol": "openai", "base_url": "https://llm.example.com/v1", "api_key_env": "CORP_KEY"}
        models.configure_provider(self.cfg, pid="corp", allow_paid=False, **cloud)
        block = self.doc()["models"]
        self.assertEqual((False, "CORP_KEY"), (block["providers"][0]["allow_paid"], block["providers"][0]["api_key_env"]))
        self.assertNotIn("allow_paid", block)
        os.environ.update(CORP_KEY="k", MODOPS_ALLOW_PAID_API="1")
        row = next(r for r in models.detect(settings=self.cfg, **_NO_PROBE)["backends"] if r["name"] == "provider:corp")
        self.assertNotEqual("AVAILABLE", row["status"])
        models.configure_provider(self.cfg, pid="corp2", allow_paid=True, **cloud)
        self.assertTrue(self.doc()["models"]["allow_paid"])
        models.configure_provider(self.cfg, pid="corp2", allow_paid=False, **cloud)
        self.assertNotIn("allow_paid", self.doc()["models"], "re-adding without approval clears gate 1")
        models.configure_provider(self.cfg, pid="openai", preset="openai")
        models.configure_provider(self.cfg, pid="ollama", preset="ollama")
        self.assertTrue(self.doc()["models"]["allow_paid"])
        models.remove_backend(self.cfg, target="provider:openai")
        self.assertNotIn("allow_paid", self.doc()["models"], "no stale top-level approval after the last paid provider goes")

    def test_cli_allow_paid_and_no_allow_paid(self):
        def add(*flags):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, models.main(["--config", str(self.cfg), "--add-provider", "openai", *flags]))
            return self.doc()["models"]
        block = add("--no-allow-paid")
        self.assertEqual((False, False), (block["providers"][0]["allow_paid"], "allow_paid" in block))
        self.assertTrue(add("--allow-paid")["allow_paid"])
        self.assertTrue(add()["providers"][0]["allow_paid"], "the cloud preset default still applies")
        self.assertNotIn("allow_paid", add("--no-allow-paid"))

    def test_lenient_json_prefilled_think_and_fence_case(self):
        for raw in ('reasoning about it\n</think>\n{"ok":true}', '<THINK>x</THINK>{"ok":true}', '  <think>a\nb</think>\n```JSON\n{"ok":true}\n```',
                    b'step one</think>```json\n{"ok":true}```', '{"ok":true}'):
            with self.subTest(raw=raw):
                self.assertEqual({"ok": True}, models._lenient_json(raw))
        with self.assertRaises(ValueError):
            models._lenient_json("no json here")

    @unittest.skipUnless(os.name == "nt", "the pi.cmd wrapper and .ps1 refusal are Windows only")
    def test_pi_wrapper_and_ps1_hardening(self):
        npm, nodejs = self.root / "npm", self.root / "nodejs"
        for d in (npm, nodejs): d.mkdir()
        (npm / "pi.cmd").write_text("@node pi-launcher.js %*", encoding="utf-8")
        (npm / "pi-launcher.js").write_text("", encoding="utf-8")
        (npm / "tool.ps1").write_text("", encoding="utf-8")
        node_exe, node_cmd = str(nodejs / "node.exe"), str(nodejs / "node.cmd")
        pi = str(npm / "pi.cmd")
        def unwrap(node, linked=()):
            real = Path.is_symlink
            with mock.patch.object(models, "_find", lambda n: node if n == "node" else None), \
                    mock.patch.object(Path, "is_symlink", lambda p: str(p) in linked or real(p)):
                return models._unwrap_pi_wrapper(pi)
        self.assertEqual((node_exe, str(npm / "pi-launcher.js")), unwrap(node_exe))
        self.assertIsNone(unwrap(node_cmd))
        self.assertIsNone(unwrap(str(nodejs / "node")))
        for linked in (pi, str(npm), str(npm / "pi-launcher.js"), node_exe, str(nodejs)):
            with self.subTest(linked=linked):
                self.assertIsNone(unwrap(node_exe, (linked,)))
        with mock.patch.object(models, "_is_reparse", lambda p: Path(p) == nodejs):
            self.assertIsNone(unwrap(node_exe))
        self.assertIsNone(models._direct_executable(str(npm / "tool.ps1")))


if __name__ == "__main__":
    unittest.main()
