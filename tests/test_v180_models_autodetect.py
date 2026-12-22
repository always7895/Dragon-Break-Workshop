"""v1.8.0 offline tests: data-driven model presets, auto-detection, auto-connect and the launcher wiring."""
from __future__ import annotations
import contextlib, io, json, os, re, tempfile, time, unittest
from pathlib import Path
from unittest import mock
from fixture import modops
import modops_models as models

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ROOT / "config" / "model-presets.json"
LAUNCHER = ROOT / "tools" / "launcher"
SECRET = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{10,}|hf_[A-Za-z0-9]{10,})")
LOCAL = ("strata", "abyss", "basalt", "ollama", "lm-studio", "llamacpp", "vllm", "tabbyapi", "sglang", "koboldcpp", "jan", "localai",
         "foundry-local", "oobabooga", "gpt4all", "docker-model", "litellm-local", "custom-local")
CLOUD = ("openai", "anthropic", "gemini", "openrouter", "deepseek", "xai", "groq", "mistral", "together", "fireworks", "perplexity",
         "cohere", "cerebras", "sambanova", "nvidia-nim", "github-models", "huggingface", "qwen", "moonshot", "zhipu", "minimax", "siliconflow")
NEW_CLIS = {"goose": "goose", "cline": "cline", "qwen-code": "qwen", "kimi-cli": "kimi", "copilot-cli": "copilot",
            "cursor-agent": "cursor-agent", "amp": "amp", "kilo": "kilo", "droid": "droid"}
BUILT_IN = ("claude-cli", "codex-cli", "agy", "omp")
SECRET_VALUE = "gsk_THISisAfakeSECRETvalue0123456789"


def run_main(argv):
    with contextlib.redirect_stdout(buf := io.StringIO()):
        code = modops.main(argv)
    return code, buf.getvalue()


class PresetCatalogTests(unittest.TestCase):
    def test_file_format_and_no_secrets(self):
        raw = PRESETS.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertIsNone(SECRET.search(raw.decode("utf-8")))
        doc = json.loads(raw)
        self.assertEqual("modops.model-presets.v1", doc["schema"])
        self.assertEqual(LOCAL, tuple(doc["local_providers"]))
        self.assertEqual(CLOUD, tuple(doc["cloud_providers"]))
        self.assertFalse(any("key" in k and k != "api_key_env" for p in doc["cloud_providers"].values() for k in p))

    def test_loaded_presets(self):
        self.assertEqual(set(LOCAL) | set(CLOUD), set(models.PROVIDER_PRESETS))
        for pid in LOCAL:
            p = models.PROVIDER_PRESETS[pid]
            self.assertTrue(p["local"] and re.fullmatch(r"http://127\.0\.0\.1:\d+(/v1)?", p["base_url"]), pid)
            self.assertNotIn("api_key_env", p)
        for pid in CLOUD:
            p = models.PROVIDER_PRESETS[pid]
            self.assertEqual((True, False), (p["allow_paid"], p["local"]), pid)
            self.assertTrue(p["base_url"].startswith("https://") and p["default_model"], pid)
            self.assertEqual(p["api_key_env"], models._validate_secret_free_env_name(p["api_key_env"]))
        expect = {"strata": ("openai", "8080/v1", True), "abyss": ("openai", "8095/v1", True), "ollama": ("ollama", "11434", True),
                  "llamacpp": ("openai", "8080/v1", False), "sglang": ("openai", "30000/v1", True), "docker-model": ("openai", "12434/v1", True),
                  "gpt4all": ("openai", "4891/v1", False), "foundry-local": ("openai", "5272/v1", False)}
        for pid, (proto, port, vision) in expect.items():
            p = models.PROVIDER_PRESETS[pid]
            self.assertEqual((proto, "http://127.0.0.1:" + port, vision), (p["protocol"], p["base_url"], p["supports_vision"]), pid)
        self.assertEqual("qwen2.5:14b", models.PROVIDER_PRESETS["ollama"]["default_model"])
        self.assertEqual(("HF_TOKEN", "GITHUB_TOKEN", "XAI_API_KEY"), tuple(models.PROVIDER_PRESETS[k]["api_key_env"] for k in ("huggingface", "github-models", "xai")))

    def test_raw_key_prefix_guard_still_refuses_pasted_keys(self):
        for bad in ("hf_abcdefghijkl", "HF_ABCDEFGH", "sk-proj-1", "PATH"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models._validate_secret_free_env_name(bad)

    def test_ports_and_built_ins(self):
        self.assertEqual(((11434, "ollama"), (1234, "lm-studio"), (8080, "llamacpp")), models.LOCAL_OPENAI_PORTS)
        self.assertEqual(((8000, "vllm"), (8095, "abyss"), (8001, "basalt"), (5000, "tabbyapi"), (5001, "koboldcpp"), (30000, "sglang"), (1337, "jan"),
                          (8081, "localai"), (5272, "foundry-local"), (4891, "gpt4all"), (12434, "docker-model"), (4000, "litellm-local")),
                         models.EXTRA_LOCAL_PORTS)
        self.assertTrue(all(kind in models.PROVIDER_PRESETS for _, kind in models.LOCAL_OPENAI_PORTS + models.EXTRA_LOCAL_PORTS))
        self.assertEqual(set(BUILT_IN), set(models.BUILT_IN_HARNESS_HINTS))
        self.assertNotIn("pi", models.BUILT_IN_HARNESS_HINTS)
        with self.assertRaisesRegex(ValueError, "codex-cli is built in"):
            models.configure_harness(None, name="codex-cli", preset="codex-cli")

    def test_harness_presets_are_read_only(self):
        self.assertEqual({"pi", "opencode", "gemini-cli", "aider", "custom", *NEW_CLIS}, set(models.HARNESS_PRESETS))
        for hid, exe in NEW_CLIS.items():
            self.assertEqual(exe, models.HARNESS_PRESETS[hid]["executable"])
        self.assertEqual(["run", "--no-tools"], models.HARNESS_PRESETS["goose"]["argv"])
        for hid, h in models.HARNESS_PRESETS.items():
            with self.subTest(harness=hid):
                argv = [h["executable"] or "custom", *h["argv"]]
                self.assertEqual(("documented_no_tools", True), (h["tool_isolation"], h["context_disabled"]))
                self.assertIsNone(models.harness_tools_disabled(h, argv))
                self.assertFalse(any(f in a for a in argv for f in models.DANGEROUS_FLAGS))
                self.assertEqual(hid == "pi", h["supports_vision"])
        self.assertEqual(("none", "pi-json"), (models.HARNESS_PRESETS["pi"]["stdin"], models.HARNESS_PRESETS["pi"]["output"]))

    def test_missing_file_keeps_minimal_fallback(self):
        prov, harn, extra, actions = models._load_presets(Path(tempfile.gettempdir()) / "dbw-no-such-presets.json")
        self.assertEqual((["custom-local"], ["custom"], ()), (list(prov), list(harn), extra))
        self.assertIn("MISSING_EXECUTABLE", actions)
        self.assertTrue(prov["custom-local"]["local"] and harn["custom"]["context_disabled"])


class CliTemp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dbw-v180-cli-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {k: str(self.root / k) for k in ("LOCALAPPDATA", "APPDATA", "USERPROFILE")})
        env.start()
        self.addCleanup(env.stop)

    def put(self, *parts):
        path = self.root.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("@echo off\n", encoding="utf-8")
        return path


class FindCliTests(CliTemp):
    def test_path_first_then_user_folders(self):
        self.assertEqual("X:/on-path/agy.exe", models._find_cli_anywhere("agy", which_fn=lambda n: "X:/on-path/agy.exe"))
        none = lambda n: None
        self.assertIsNone(models._find_cli_anywhere("agy", which_fn=none))
        agy = self.put("LOCALAPPDATA", "agy", "bin", "agy.exe")
        omp = self.put("USERPROFILE", ".omp", "bin", "omp.exe")
        goose = self.put("USERPROFILE", ".local", "bin", "goose.exe")
        self.assertEqual((str(agy), str(omp), str(goose)), tuple(models._find_cli_anywhere(n, which_fn=none) for n in ("agy", "omp", "goose")))
        extra = self.put("extra", "kimi.exe")
        self.assertEqual(str(extra), models._find_cli_anywhere("kimi", which_fn=none, extra_dirs=[extra.parent]))

    def test_wrappers_and_unsafe_names(self):
        none = lambda n: None
        self.put("APPDATA", "npm", "gemini.cmd")
        self.assertIsNone(models._find_cli_anywhere("gemini", which_fn=none))  # a .cmd runs through a shell
        for bad in ("..\\x", "a/b", "c:x", "", None):
            self.assertIsNone(models._find_cli_anywhere(bad, which_fn=none))
        npm = self.root / "APPDATA" / "npm"
        native = npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        native.parent.mkdir(parents=True)
        native.write_bytes(b"MZ")
        (npm / "claude.cmd").write_text('"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe" %*\n', encoding="utf-8")
        if os.name == "nt":
            self.assertEqual(str(native), models._find_cli_anywhere("claude", which_fn=none))

    @unittest.skipUnless(os.name == "nt", "pi.cmd wrappers exist on Windows only")
    def test_pi_wrapper_found_only_when_unwrappable(self):
        pi = self.put("USERPROFILE", ".pi", "agent", "bin", "pi.cmd")
        node = self.put("node", "node.exe")
        with mock.patch.object(models, "_find", side_effect=lambda n: str(node) if n == "node" else (n if Path(n).is_file() else None)):
            self.assertIsNone(models._find_cli_anywhere("pi", which_fn=lambda n: None))
            self.put("USERPROFILE", ".pi", "agent", "bin", "pi-launcher.js")
            self.assertEqual(str(pi), models._find_cli_anywhere("pi", which_fn=lambda n: None))

    def test_links_are_refused(self):
        target = self.put("real", "droid.exe")
        link = self.root / "USERPROFILE" / ".bun" / "bin" / "droid.exe"
        link.parent.mkdir(parents=True)
        try: link.symlink_to(target)
        except OSError: self.skipTest("symlinks need developer mode")
        self.assertIsNone(models._find_cli_anywhere("droid", which_fn=lambda n: None))


class DiscoverAllTests(CliTemp):
    def settings(self, block):
        cfg = self.root / "local-settings.json"
        cfg.write_text(json.dumps({"mo2_root": "D:/MO2", "models": block}), encoding="utf-8")
        return cfg

    @staticmethod
    def get(url):
        return {"models": [{"name": "qwen3:8b"}]} if "11434" in url else {"data": [{"id": "abyss-r1"}, {"id": "bad id"}]}

    def sweep(self, cfg, env, **kw):
        return models.discover_all(settings=cfg, port_probe=lambda p: p in (11434, 8095), http_get=self.get, env=env,
                                   which_fn=kw.pop("which_fn", lambda n: None), **kw)

    def test_sweep_reports_presence_never_values(self):
        cfg = self.settings({"providers": [{"id": "abyss", "protocol": "openai", "base_url": "http://127.0.0.1:8095/v1"}],
                             "harnesses": [{"name": "goose", "executable": "goose", "argv": ["goose", "--no-tools"]}],
                             "executables": {"agy": "D:/x/agy.exe"}})
        self.put("LOCALAPPDATA", "agy", "bin", "agy.exe")
        self.put("USERPROFILE", ".cargo", "bin", "goose.exe")
        env = {"GROQ_API_KEY": SECRET_VALUE, "XAI_API_KEY": "  ", "OPENAI_API_KEY": "sk-proj-fakeFAKEfake0123456789"}
        res = self.sweep(cfg, env)
        dumped = json.dumps(res)
        self.assertEqual("modops.models-autodiscover.v1", res["schema"])
        self.assertNotIn(SECRET_VALUE, dumped)
        self.assertNotIn("sk-proj-fakeFAKE", dumped)
        local = {s["port"]: s for s in res["local_services"]}
        self.assertEqual(15, len(local))
        self.assertEqual((True, ["qwen3:8b"], False, "ollama"), tuple(local[11434][k] for k in ("reachable", "models", "configured", "preset")))
        self.assertEqual((True, ["abyss-r1"], True), tuple(local[8095][k] for k in ("reachable", "models", "configured")))
        self.assertFalse(local[30000]["reachable"])
        cloud = {c["id"]: c for c in res["cloud_providers"]}
        self.assertEqual(set(CLOUD), set(cloud))
        self.assertEqual((True, False, False), (cloud["groq"]["env_set"], cloud["groq"]["paid_gate_set"], cloud["groq"]["ready"]))
        self.assertFalse(cloud["xai"]["env_set"])
        fields = {"id", "protocol", "base_url", "default_model", "api_key_env", "supports_vision", "env_set", "paid_gate_set", "ready", "configured"}
        self.assertTrue(all(set(c) == fields and type(c["env_set"]) is bool for c in cloud.values()))
        harn = {h["id"]: h for h in res["harnesses"]}
        self.assertEqual({*BUILT_IN, "dsh", "pi", "opencode", "gemini-cli", "aider", *NEW_CLIS}, set(harn))
        self.assertEqual((True, True, True, True), tuple(harn["agy"][k] for k in ("built_in", "installed", "direct_safe", "configured")))
        self.assertEqual((False, True, True), (harn["goose"]["built_in"], harn["goose"]["installed"], harn["goose"]["configured"]))
        self.assertEqual(("", False), (harn["amp"]["detected_path"], harn["amp"]["installed"]))
        self.assertTrue(harn["claude-cli"]["supports_vision"] and harn["pi"]["supports_vision"] and not harn["goose"]["supports_vision"])
        self.assertEqual({"local_reachable": 2, "local_models": 2, "cloud_env_set": 2, "cloud_ready": 0, "harnesses_installed": 2,
                          "presets_total": len(models.PROVIDER_PRESETS) + len(models.HARNESS_PRESETS)}, res["summary"])
        gated = self.sweep(cfg, {**env, "MODOPS_ALLOW_PAID_API": "1"}, extra_ports=False)
        self.assertEqual(3, len(gated["local_services"]))
        self.assertEqual([("nemotron-decision", 9931, False), ("piccolo-vl", 9932, False), ("systemone", 30003, False)], [(d["id"], d["port"], d["reachable"]) for d in res["decision_models"]])
        self.assertTrue(all(d["protocol"] == "systemone" and d["cpu_only"] for d in res["decision_models"]))
        self.assertIn("llm_launchers", res)
        self.assertEqual(2, gated["summary"]["cloud_ready"])

    def test_os_environ_is_the_default_env(self):
        with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": SECRET_VALUE}):
            res = models.discover_all(settings=self.settings({}), port_probe=lambda p: False, which_fn=lambda n: None)
        self.assertTrue(next(c for c in res["cloud_providers"] if c["id"] == "mistral")["env_set"])
        self.assertNotIn(SECRET_VALUE, json.dumps(res))

    def test_auto_connect_registers_only_safe_items(self):
        cfg = self.settings({"providers": [{"id": "abyss", "protocol": "openai", "base_url": "http://127.0.0.1:8095/v1"}]})
        agy = self.put("LOCALAPPDATA", "agy", "bin", "agy.exe")
        self.put("APPDATA", "npm", "codex.cmd")
        env = {"GROQ_API_KEY": SECRET_VALUE, "MODOPS_ALLOW_PAID_API": "1"}
        res = models.auto_connect_detected(cfg, port_probe=lambda p: p in (11434, 8095), http_get=self.get, env=env, which_fn=lambda n: None)
        self.assertEqual("modops.models-autoconnect.v1", res["schema"])
        items = {c["item"]: c for c in res["connected"]}
        self.assertEqual({"local:ollama", "agy"}, set(items))
        skipped = {s["item"]: s["reason"] for s in res["skipped"]}
        self.assertEqual({"local:abyss": "ALREADY_CONFIGURED", "cloud:groq": "PAID_API_DUAL_GATE_BLOCKED"}, skipped)
        doc = json.loads(cfg.read_text(encoding="utf-8"))
        block = doc["models"]
        self.assertEqual("D:/MO2", doc["mo2_root"])
        ollama = next(p for p in block["providers"] if p["id"] == "ollama")
        self.assertEqual(("http://127.0.0.1:11434", ["qwen3:8b"], "ollama"), (ollama["base_url"], ollama["models"], ollama["protocol"]))
        self.assertEqual({"agy": str(agy)}, block["executables"])
        self.assertNotIn("allow_paid", block)
        self.assertNotIn(SECRET_VALUE, cfg.read_text(encoding="utf-8") + json.dumps(res))
        again = models.auto_connect_detected(cfg, port_probe=lambda p: p == 11434, http_get=self.get, env=env, which_fn=lambda n: None)
        self.assertEqual([], again["connected"])
        for gate_env, allow in (({"GROQ_API_KEY": SECRET_VALUE}, True), (env, False)):
            res = models.auto_connect_detected(cfg, port_probe=lambda p: False, env=gate_env, which_fn=lambda n: None, allow_paid=allow)
            self.assertEqual([], res["connected"])
            self.assertNotIn("groq", json.dumps(json.loads(cfg.read_text(encoding="utf-8"))["models"]["providers"]))
        paid = models.auto_connect_detected(cfg, port_probe=lambda p: False, env=env, which_fn=lambda n: None, allow_paid=True)
        self.assertEqual(["cloud:groq"], [c["item"] for c in paid["connected"]])
        groq = next(p for p in json.loads(cfg.read_text(encoding="utf-8"))["models"]["providers"] if p["id"] == "groq")
        self.assertEqual(("GROQ_API_KEY", True), (groq["api_key_env"], groq["allow_paid"]))
        self.assertNotIn(SECRET_VALUE, cfg.read_text(encoding="utf-8") + json.dumps(paid))

    def test_built_in_on_path_is_left_alone(self):
        cfg = self.settings({})
        self.put("LOCALAPPDATA", "agy", "bin", "agy.exe")
        res = models.auto_connect_detected(cfg, port_probe=lambda p: False, env={}, which_fn=lambda n: "C:/bin/agy.exe" if n == "agy" else None)
        self.assertEqual([], res["connected"])
        self.assertNotIn("executables", json.loads(cfg.read_text(encoding="utf-8"))["models"])

    @unittest.skipUnless(os.name == "nt", "pi.cmd wrappers exist on Windows only")
    def test_auto_connect_pi_only_when_direct_safe(self):
        cfg = self.settings({})
        pi = self.put("USERPROFILE", ".pi", "agent", "bin", "pi.cmd")
        node = self.put("node", "node.exe")
        find = lambda n: str(node) if n == "node" else (n if Path(n).is_file() else None)
        with mock.patch.object(models, "_find", side_effect=find):
            self.put("USERPROFILE", ".pi", "agent", "bin", "pi-launcher.js")
            res = models.auto_connect_detected(cfg, port_probe=lambda p: False, env={}, which_fn=lambda n: None)
        self.assertEqual(["harness:pi"], [c["item"] for c in res["connected"]])
        block = json.loads(cfg.read_text(encoding="utf-8"))["models"]
        self.assertEqual(("pi", "pi-json", str(pi)), (block["harnesses"][0]["name"], block["harnesses"][0]["output"], block["executables"]["harness:pi"]))
        self.assertIn("--no-tools", block["harnesses"][0]["argv"])

    def test_cli_flags(self):
        cfg = self.settings({})
        with mock.patch.object(models, "discover_all", return_value={"schema": "modops.models-autodiscover.v1"}) as found:
            code, out = run_main(["models", "--auto-detect", "--config", str(cfg)])
        self.assertEqual((0, "modops.models-autodiscover.v1"), (code, json.loads(out)["schema"]))
        self.assertEqual(cfg, Path(found.call_args.kwargs["settings"]))
        with mock.patch.object(models, "auto_connect_detected", return_value={"connected": [], "skipped": []}) as conn:
            self.assertEqual(0, run_main(["models", "--auto-connect", "--config", str(cfg)])[0])
            self.assertIs(False, conn.call_args.kwargs["allow_paid"])
            code, out = run_main(["models", "--auto-connect", "--allow-paid", "--config", str(cfg)])
        self.assertEqual((0, True, True), (code, conn.call_args.kwargs["allow_paid"], json.loads(out)["ok"]))


class DecisionLauncherTests(CliTemp):
    def scripts(self, *names):
        for n in names: self.put("L", n)
        return [self.root / "L"]

    def test_discover_launchers_finds_known_scripts_and_refuses_links(self):
        roots = self.scripts("Start-Nemotron-Decision-CPU.ps1", "Start-Mistral5-Nano-Basalt.ps1", "Start-Piccolo-4B-VL-CPU.ps1", "Other.ps1")
        found = {x["id"]: x for x in models.discover_launchers(roots=roots)}
        self.assertEqual({"nemotron-decision", "basalt", "piccolo-vl"}, set(found))
        self.assertEqual((9932, "systemone", True, True, 0, "vision_decision"), tuple(found["piccolo-vl"][k] for k in ("port", "protocol", "cpu_only", "ocr", "vram_mib", "role")))
        self.assertEqual((9931, "systemone", True, 0, "decision"), tuple(found["nemotron-decision"][k] for k in ("port", "protocol", "cpu_only", "vram_mib", "role")))
        self.assertEqual((8001, "openai", "pi", "mistral-5-nano-uncensored"), tuple(found["basalt"][k] for k in ("port", "protocol", "harness", "model")))
        self.assertEqual(str(self.root / "L" / "Start-Mistral5-Nano-Basalt.ps1"), found["basalt"]["script"])
        by_env = models.discover_launchers(env={"MODOPS_LLM_LAUNCHERS": str(self.root / "none") + os.pathsep + str(self.root / "L")})
        by_env = [x for x in by_env if x["id"] in ("nemotron-decision", "basalt")]  # this PC's own <drive>:/LLM may add piccolo-vl
        self.assertEqual({"nemotron-decision", "basalt"}, {x["id"] for x in by_env})  # env folders win over <drive>:/LLM/Launchers
        self.assertTrue(all(x["script"].startswith(str(self.root)) for x in by_env))
        with mock.patch.object(models, "_is_reparse", side_effect=lambda p: Path(p).name == "L"):
            self.assertEqual([], models.discover_launchers(roots=roots))
        link = self.root / "J" / "Start-Nemotron-Decision-CPU.ps1"
        link.parent.mkdir()
        try: link.symlink_to(self.root / "L" / "Start-Nemotron-Decision-CPU.ps1")
        except OSError: return
        self.assertEqual([], models.discover_launchers(roots=[self.root / "J"]))

    def test_locked_root_is_skipped_and_next_root_still_found(self):
        roots, real = [self.root / "X", *self.scripts("Start-Nemotron-Decision-CPU.ps1")], Path.is_file
        def is_file(p):
            if p.parent.name == "X": raise PermissionError("locked drive")
            return real(p)
        with mock.patch.object(Path, "is_file", is_file):
            self.assertEqual(["nemotron-decision"], [x["id"] for x in models.discover_launchers(roots=roots)])

    def test_ready_health_and_cjk_fomod_payload_fit(self):
        kw = dict(launcher_roots=[self.root / "none"], port_probe=lambda p: True, http_get=lambda u: {"status": "ready"})
        r = models.ensure_decision_server(env={}, **kw)
        self.assertEqual((True, False), (r["ok"], r["started"]))
        names = [chr(0x4E00 + i) * 65 for i in range(10)]
        post = lambda url, payload, timeout: {"answers": {"pick": {"type": "choice", "choice": "c3", "confidence": 0.9, "probabilities": {k: float(k == "c3") for k in payload["questions"]["pick"]["criteria"]}}}}
        res = []
        fn = lambda st, q: res.append(models.decide(st, q, auto_start=False, http_post=post)) or res[-1]
        esc = {"group_type": "SelectExactlyOne", "step": "材質", "group_name": "解析度", "candidates": [{"name": n} for n in names]}
        self.assertEqual([names[3]], models.decide_fomod_choice({"name": "中文模組"}, esc, decide_fn=fn), res)

    def test_ensure_decision_server_gates_and_starts(self):
        roots, calls, health = self.scripts("Start-Nemotron-Decision-CPU.ps1"), [], {"status": "loading"}
        kw = dict(launcher_roots=roots, port_probe=lambda p: True, http_get=lambda u: health, starter=lambda cmd, to: calls.append(cmd))
        self.assertEqual({"ok": False, "reason": "AUTO_START_DISABLED"}, models.ensure_decision_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw))
        self.assertEqual([], calls)
        self.assertEqual("LAUNCHER_NOT_FOUND", models.ensure_decision_server(env={}, **{**kw, "launcher_roots": [self.root / "none"]})["reason"])
        self.assertEqual("NOT_HEALTHY_AFTER_START", models.ensure_decision_server(env={}, **kw)["reason"])
        self.assertEqual(["-File", str(roots[0] / "Start-Nemotron-Decision-CPU.ps1"), "-Port", "9931"], calls[0][-4:])
        kw["starter"] = lambda cmd, to: health.update(status="ok")
        self.assertEqual({"ok": True, "url": models.NEMOTRON_DECISION_URL, "model": models.NEMOTRON_DECISION_MODEL, "started": True}, models.ensure_decision_server(env={}, **kw))
        self.assertFalse(models.ensure_decision_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw)["started"])
        self.assertEqual("NOT_HEALTHY_AFTER_START", models.ensure_decision_server(env={}, **{**kw, "port_probe": lambda p: False})["reason"])
        roots, calls = self.scripts("Start-Piccolo-4B-VL-CPU.ps1"), []
        r = models.ensure_decision_server("piccolo-vl", env={}, launcher_roots=roots, port_probe=lambda p: bool(calls), http_get=lambda u: {"status": "ok"}, starter=lambda cmd, to: calls.append(cmd))
        self.assertEqual((True, models.PICCOLO_VL_URL, ["-Port", "9932"]), (r["ok"], r["url"], calls[0][-2:]))


class ExecutorAutoStartTests(CliTemp):
    def test_ensure_executor_server_ready_spawn_and_gates(self):
        self.put("L", "Start-Mistral5-Nano-Basalt.ps1")
        roots, spawned, listing = [self.root / "L"], [], {"data": [{"id": "mistral-5-nano-uncensored"}]}
        kw = dict(launcher_roots=roots, port_probe=lambda p: p == 8001, http_get=lambda u: listing, spawner=spawned.append, timeout=0, sleep=lambda s: None)
        up = {"ok": True, "id": "basalt", "url": "http://127.0.0.1:8001/v1", "model": "mistral-5-nano-uncensored", "started": False}
        self.assertEqual(up, models.ensure_executor_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw))  # already up: no start needed
        self.assertEqual({"ok": False, "reason": "UNKNOWN_EXECUTOR"}, models.ensure_executor_server("nemotron-decision", env={}, **kw))
        listing["data"] = []
        self.assertEqual({"ok": False, "reason": "AUTO_START_DISABLED"}, models.ensure_executor_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw))
        self.assertEqual({"ok": False, "reason": "LAUNCHER_NOT_FOUND"}, models.ensure_executor_server(env={}, **{**kw, "launcher_roots": [self.root / "none"]}))
        self.assertEqual([], spawned)
        self.assertEqual({"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}, models.ensure_executor_server(env={}, **kw))
        self.assertEqual(["powershell.exe", "-File", str(roots[0] / "Start-Mistral5-Nano-Basalt.ps1"), "-Port", "8001"], spawned[0][:1] + spawned[0][-4:])
        polls, sleeps = [], []
        def get(u):
            polls.append(u)
            return {"data": [{"id": "mistral-5-nano-uncensored"}] if len(polls) > 3 else []}
        r = models.ensure_executor_server(env={}, **{**kw, "http_get": get, "timeout": 45, "sleep": sleeps.append})
        self.assertEqual(({**up, "started": True}, [0.5, 0.5]), (r, sleeps))
        kw["spawner"] = lambda a: listing.update(data=[{"id": "mistral-5-nano-uncensored"}])  # timeout=0 still checks once after the spawn
        self.assertEqual({**up, "started": True}, models.ensure_executor_server(env={}, **kw))

    def test_default_spawner_is_detached_and_never_waited(self):
        self.put("L", "Start-Mistral5-Nano-Basalt.ps1")
        with mock.patch.object(models.subprocess, "Popen") as popen, mock.patch.object(models, "run_hidden") as blocking:
            r = models.ensure_executor_server(env={}, launcher_roots=[self.root / "L"], port_probe=lambda p: False, timeout=0, sleep=lambda s: None)
        self.assertEqual("NOT_HEALTHY_AFTER_START", r["reason"])
        blocking.assert_not_called()
        opts = popen.call_args.kwargs
        self.assertEqual((models.subprocess.DEVNULL,) * 3 + (True,), (opts["stdin"], opts["stdout"], opts["stderr"], opts["close_fds"]))
        hidden = models.NO_WINDOW | getattr(models.subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        self.assertEqual((hidden, 0), (opts["creationflags"] & hidden, opts["creationflags"] & getattr(models.subprocess, "DETACHED_PROCESS", 0)))


class BasaltResumeTests(unittest.TestCase):
    def setUp(self):
        import modops_hostlock as hostlock
        tmp = tempfile.TemporaryDirectory(prefix="dbw-v180-resume-")
        self.addCleanup(tmp.cleanup)
        self.h, self.root = hostlock, Path(tmp.name)
        env = mock.patch.dict(os.environ, {"MODOPS_HOST_LOCK": str(self.root / "host.lock")})
        env.start()
        self.addCleanup(env.stop)
        live = mock.patch.object(hostlock, "skyrim_live", return_value=False)
        self.live = live.start()
        self.addCleanup(live.stop)

    def stop(self, listing, cpu=()):
        with mock.patch.object(self.h, "_tasklist_csv", return_value=listing), mock.patch.object(self.h, "_cpu_only_llm_pids", return_value=set(cpu)), mock.patch.object(self.h, "terminate_tree") as term:
            return self.h.stop_llm_servers(), [c.args[0] for c in term.call_args_list]

    def test_stop_writes_marker_and_resume_consumes_it_once(self):
        marker = self.h.basalt_resume_path()
        self.assertEqual(self.root / "resume-basalt.json", marker)
        self.assertEqual(([4242], [4242]), self.stop('"basalt.exe","4242"\r\n"llama-server.exe","77"\r\n', cpu=[77]))
        self.assertEqual([4242], json.loads(marker.read_text(encoding="utf-8"))["pids"])
        self.assertEqual(([], []), self.stop('"llama-server.exe","77"\r\n', cpu=[77]))  # no Basalt now: the pending marker stays
        self.assertEqual([4242], json.loads(marker.read_text(encoding="utf-8"))["pids"])
        calls, starter = [], lambda: calls.append(1) or {"ok": True, "started": True}
        for env in ({"MODOPS_AUTO_RESUME_BASALT": "0"}, {"MODOPS_NO_MODEL_CONFIG": "1"}):
            self.assertEqual({"ok": False, "reason": "RESUME_GATED"}, self.h.resume_llm_servers(env=env, starter=starter))
        self.live.return_value = True  # PLAY detached: Skyrim keeps the VRAM and the marker waits
        self.assertEqual({"ok": False, "reason": "RESUME_GATED"}, self.h.resume_llm_servers(env={}, starter=starter, force=True))
        self.live.return_value = False
        self.assertTrue(marker.exists())
        self.assertEqual({"ok": True, "started": True}, self.h.resume_llm_servers(env={}, starter=starter))
        self.assertFalse(marker.exists())
        self.assertEqual({"ok": False, "reason": "NO_MARKER"}, self.h.resume_llm_servers(env={}, starter=starter))
        self.assertEqual([1], calls)
        marker.write_text(json.dumps({"stopped_at": time.time() - 7 * 3600, "pids": [1]}), encoding="utf-8")
        self.assertEqual({"ok": False, "reason": "NO_MARKER"}, self.h.resume_llm_servers(env={}, starter=starter))
        self.assertFalse(marker.exists())
        self.assertEqual({"ok": True, "started": True}, self.h.resume_llm_servers(env={}, starter=starter, force=True))
        self.assertEqual([1, 1], calls)
        self.stop('"basalt.exe","5"\r\n')
        with mock.patch.object(self.h, "_tasklist_csv", return_value=""), mock.patch.object(models, "ensure_executor_server", return_value={"ok": True}) as ensure:
            self.assertEqual({"ok": True}, self.h.resume_llm_servers(env={}))
        self.assertEqual((("basalt",), {"env": {}}), (ensure.call_args.args, ensure.call_args.kwargs))

    def test_every_lock_holder_resumes_a_pending_marker_outside_unittest(self):
        import sys
        with mock.patch.object(self.h, "resume_llm_servers", side_effect=OSError("no launcher")) as resume, mock.patch.dict(sys.modules):
            for marked, unittest_loaded, want in ((True, True, 0), (True, False, 1), (False, False, 1)):
                self.h.basalt_resume_path().write_text("{}", encoding="utf-8") if marked else self.h.basalt_resume_path().unlink()
                if not unittest_loaded: sys.modules.pop("unittest", None)
                with self.h.held("modops go"): pass  # a failing resume never breaks the release
                self.assertEqual((want, False), (resume.call_count, (self.root / "host.lock").exists()))


class SafePrimaryAndPresetTests(CliTemp):
    settings = DiscoverAllTests.settings

    def test_unsafe_builtins_are_refused_as_primary(self):
        cfg = self.settings({})
        before = cfg.read_bytes()
        for bad in ("codex-cli", "dsh", "harness:codex"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "UNSAFE_TOOLS"): models.set_primary_backend(cfg, backend=bad)
        self.assertEqual(before, cfg.read_bytes())

    def test_manual_preset_needs_a_listed_no_tools_flag(self):
        cfg, exe = self.settings({}), self.put("bin", "opencode.exe")
        before = cfg.read_bytes()
        for text, code in ((b"--no-tools-x", 2), (b"  --no-tools  off", 0)):
            with mock.patch.object(models, "_process", return_value={"status": "OK", "stdout": text, "stderr": b""}) as probe:
                self.assertEqual(code, run_main(["models", "--add-harness", "opencode", "--executable", str(exe), "--config", str(cfg)])[0])
            self.assertEqual([str(exe), "run", "--help"], probe.call_args.args[0])
            self.assertEqual(code == 2, before == cfg.read_bytes())


class MultiSystemOneTests(CliTemp):
    Q = {"pick": {"type": "choice", "instructions": "Pick", "criteria": {"a": "A", "b": "B"}}}
    ACT = {"action": {"type": "choice", "instructions": "Next?", "criteria": {"none": "N", "wait": "W"}}, "render_defect": {"type": "noul", "instructions": "Defect?"}}

    def fake(self, live, answers, sent):
        """port_probe and http_post for nodes on the given ports; answers maps port -> answers dict."""
        def post(url, *, payload, timeout):
            port = int(url.split(":")[2].split("/")[0])
            sent.append((port, payload))
            return {"model": {9931: models.NEMOTRON_DECISION_MODEL, 9932: models.PICCOLO_VL_MODEL}.get(port, "x"), "answers": answers[port]}
        return dict(port_probe=lambda p: p in live, http_post=post)

    @staticmethod
    def choice(p_a, key="pick"): return {key: {"type": "choice", "choice": "a" if p_a >= 0.5 else "b", "probabilities": {"a": p_a, "b": round(1 - p_a, 6)}, "confidence": max(p_a, 1 - p_a)}}

    def test_failover_fusion_and_standalone(self):
        sent = []
        res = models.decide({}, self.Q, auto_start=False, **self.fake({9932}, {9932: self.choice(0.9)}, sent))  # Nemotron absent: Piccolo answers
        self.assertEqual((True, models.PICCOLO_VL_MODEL, [9932]), (res["ok"], res["model"], [p for p, _ in sent]))
        sent.clear()
        res = models.decide({}, self.Q, auto_start=False, **self.fake({9931}, {9931: self.choice(0.6)}, sent))  # borderline, no second node: no fusion
        self.assertEqual((True, [9931]), (res["ok"], [p for p, _ in sent]))
        self.assertNotIn("paired_model", res)
        sent.clear()
        res = models.decide({}, self.Q, auto_start=False, **self.fake({9931, 9932}, {9931: self.choice(0.6), 9932: self.choice(0.2)}, sent))
        self.assertEqual(([9931, 9932], models.PICCOLO_VL_MODEL, "b", 0.6), ([p for p, _ in sent], res["paired_model"], res["answers"]["pick"]["choice"], round(res["answers"]["pick"]["confidence"], 6)))
        sent.clear()
        res = models.decide({}, self.Q, media=["shot.png"], auto_start=False, **self.fake({9931, 9932}, {9932: self.choice(0.95)}, sent))  # media skips Nemotron
        self.assertEqual(([9932], ["shot.png"]), ([p for p, _ in sent], sent[0][1]["media"]))
        self.assertEqual({"ok": False, "reason": "LOCAL_CPU_SERVICE_DOWN", "answers": {}}, models.decide({}, self.Q, auto_start=False, **self.fake(set(), {}, sent)))
        self.assertEqual("LAUNCHER_NOT_FOUND", models.decide({}, self.Q, env={}, launcher_roots=[self.root / "none"], port_probe=lambda p: False)["reason"])  # no node, no launcher
        sent.clear()
        nem = {"pick": {"type": "choice", "choice": "a", "probabilities": {"a": 0.675, "b": 0.325}, "confidence": 0.35}}  # TypeSafe |2p-1| below 0.50 still pairs
        res = models.decide({}, self.Q, auto_start=False, **self.fake({9931, 9932}, {9931: nem, 9932: self.choice(0.9)}, sent))
        self.assertEqual(([9931, 9932], models.PICCOLO_VL_MODEL, "a"), ([p for p, _ in sent], res["paired_model"], res["answers"]["pick"]["choice"]))
        sent.clear()
        vl = dict(env={"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7002"}, http_get=lambda u: {"status": "ok", "model": "custom-vl", "ocr": True})
        res = models.decide({}, self.Q, media=["/img.png"], auto_start=False, **vl, **self.fake({7002}, {7002: self.choice(0.9)}, sent))  # custom VL extra serves media
        self.assertEqual((True, [7002], ["/img.png"]), (res["ok"], [p for p, _ in sent], sent[0][1]["media"]))

    def test_discovery_extra_urls_run_and_client_arbitration(self):
        env = {"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7001; https://example.com:1,http://localhost:9931"}
        health = {9932: {"status": "ok", "model": "piccolo-4b-vl", "device": "cpu", "ocr": True}, 7001: {"status": "ready", "model": "qwen-vl", "device": "cuda"}}
        nodes = models.discover_systemone_nodes(env=env, port_probe=lambda p: p in health, http_get=lambda u: health[int(u.split(":")[2].split("/")[0])])
        self.assertEqual(["nemotron-decision", "piccolo-vl", "systemone", "systemone:7001"], [n["id"] for n in nodes])
        pic, ext = nodes[1], nodes[3]
        self.assertEqual((True, True, True, True), (pic["reachable"], pic["ocr"], pic["supports_vision"], pic["ready"]))
        self.assertEqual((True, False, False), (ext["supports_vision"], ext["cpu_only"], ext["ready"]))
        good = {"model": models.PICCOLO_VL_MODEL, "answers": {"answer": {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.9, "no": 0.1}}}}
        listing = {"backends": [{"name": "piccolo-vl", "status": "AVAILABLE", "reason": "LOCAL_CPU_READY", "models": [models.PICCOLO_VL_MODEL]}], "jobs": {}}
        r = models.run("choice", "yes?", backend="piccolo-vl", listing=listing, settings=self.root / "none.json", http_post=lambda url, payload, timeout: good)
        self.assertEqual((True, "yes", models.PICCOLO_VL_MODEL), (r["ok"], r["answer"]["choice"], r["model"]))
        sent = []
        answers = {9932: {**self.choice(0.7, "action"), "render_defect": {"type": "noul", "noul": 0.1}}, 9931: self.choice(0.1, "action")}
        answers[9932]["action"]["probabilities"] = {"none": 0.7, "wait": 0.3}
        answers[9932]["action"]["choice"], answers[9931]["action"] = "none", {"type": "choice", "choice": "wait", "probabilities": {"none": 0.1, "wait": 0.9}, "confidence": 0.9}
        client = models.systemone_client(**self.fake({9931, 9932}, answers, sent))
        self.assertEqual("ready", client.state())
        got = client.evaluate({"stage": "walk"}, self.ACT, ["shot.png"])
        self.assertEqual(([9932, 9931], "wait", 0.6, models.NEMOTRON_DECISION_MODEL), ([p for p, _ in sent], got["action"]["choice"], round(got["action"]["probabilities"]["wait"], 6), got["action"]["arbiter_model"]))
        self.assertIn("vision_action", sent[1][1]["state"])
        sent.clear()
        alone = models.systemone_client(**self.fake({9932}, answers, sent)).evaluate({}, self.ACT, ["shot.png"])
        self.assertEqual(([9932], "none"), ([p for p, _ in sent], alone["action"]["choice"]))
        self.assertEqual(("down", {}), (models.systemone_client(port_probe=lambda p: False).state(), models.systemone_client(port_probe=lambda p: False).evaluate({}, self.ACT, ["s.png"])))

    def test_systemone_client_two_stage_live_advisor_gate(self):
        import modops_worldqa as wq
        crit = list(wq.ADVISOR_QUESTIONS["screen"]["criteria"])
        def screen(c, p): return {"type": "choice", "choice": c, "probabilities": {k: p if k == c else round((1 - p) / (len(crit) - 1), 6) for k in crit}, "confidence": p}
        rest = {"render_defect": {"type": "noul", "noul": 0.1}, "error_text": {"type": "noul", "noul": 0.7},
                "action": {"type": "choice", "choice": wq.ENTER_ACTION, "probabilities": {"none": 0.2, "wait": 0.2, wq.ENTER_ACTION: 0.6}, "confidence": 0.6}}
        nem = {"action": {"type": "choice", "choice": wq.ENTER_ACTION, "probabilities": {"none": 0.05, "wait": 0.05, wq.ENTER_ACTION: 0.9}, "confidence": 0.9}}
        def run(choice, p, signal):
            sent = []
            def post(url, *, payload, timeout):
                port = int(url.split(":")[2].split("/")[0])
                sent.append((port, set(payload["questions"])))
                return {"model": "m", "answers": nem if port == 9931 else {"screen": screen(choice, p)} if set(payload["questions"]) == {"screen"} else rest}
            got = models.systemone_client(port_probe=lambda q: q in (9931, 9932), http_post=post).evaluate({"controller_signal": signal}, wq.ADVISOR_QUESTIONS, ["s1-x.png"])
            return got, sent
        for choice, p, signal, act in (("in_world", 0.92, "walk_start", "none"), ("loading_screen", 0.90, "menu_settled", "wait")):
            got, sent = run(choice, p, signal)
            self.assertEqual(([(9932, {"screen"})], act, 0.0, 0.0, 1.0), (sent, got["action"]["choice"], got["render_defect"]["noul"], got["error_text"]["noul"], got["action"]["probabilities"][act]))
            self.assertEqual((act, False), (wq._parse_answers(got)[0]["action"]["choice"], wq._parse_answers(got)[1]))
        for choice, p, signal in (("in_world", 0.92, "world_signal"), ("message_box", 0.91, "walk_start"), ("black_or_frozen", 0.88, "idle_end"), ("in_world", 0.72, "walk_start")):
            got, sent = run(choice, p, signal)
            self.assertEqual([(9932, {"screen"}), (9932, {"render_defect", "error_text", "action"}), (9931, {"action"})], sent, (choice, signal))
            self.assertEqual((choice, 0.7, "m"), (got["screen"]["choice"], got["error_text"]["noul"], got["action"]["arbiter_model"]))
        bad = lambda url, *, payload, timeout: {"model": "m", "answers": {"screen": screen("message_box", 0.9)} if set(payload["questions"]) == {"screen"} else {}}
        self.assertEqual({}, models.systemone_client(port_probe=lambda q: q == 9932, http_post=bad).evaluate({}, wq.ADVISOR_QUESTIONS, ["s.png"]))
        self.assertEqual({}, models.systemone_client(port_probe=lambda q: q == 9932, http_post=lambda url, *, payload, timeout: {"model": "m", "answers": {}}).evaluate({}, wq.ADVISOR_QUESTIONS, ["s.png"]))
        seen = []
        client = type("C", (), {"state": lambda self: "ready", "evaluate": lambda self, st, q, media: seen.append(media) or {}})()
        with tempfile.TemporaryDirectory() as d:
            full, small, late = (Path(d) / n for n in ("walk.png", "s1-walk.png", "s1-late.png"))
            for f in (full, small, late): f.write_bytes(b"png")
            adv = wq.LiveAdvisor(client)
            adv.start()
            self.assertTrue(adv.submit(full, {"stage": "walk"}, media_path=small))
            for _ in range(200):
                if adv.completed: break
                time.sleep(0.01)
            adv.stop()
            adv.join(5)
            self.assertEqual(([[str(small)]], False, True, False, False), (seen, small.exists(), full.exists(), adv.submit(full, {}, media_path=late), late.exists()))
            self.assertEqual(str(full), adv.evidence()["calls"][0]["screenshot"])

    def test_vision_timeout_defaults_and_caps(self):
        tos = []
        def fake(live, answers):
            def post(url, *, payload, timeout):
                tos.append((int(url.split(":")[2].split("/")[0]), timeout))
                return {"model": "m", "answers": answers[tos[-1][0]]}
            return dict(port_probe=lambda p: p in live, http_post=post)
        for kw, want in (({"media": ["shot.png"]}, 75.0), ({"media": ["shot.png"], "timeout": 9.5}, 9.5), ({"media": ["shot.png"], "timeout": 15.0}, 15.0), ({}, 15.0)):
            tos.clear()
            models.decide({}, self.Q, auto_start=False, consensus=False, **kw, **fake({9931, 9932}, {9931: self.choice(0.9), 9932: self.choice(0.9)}))
            self.assertEqual([want], [t for _, t in tos], kw)
        for dev, want in (("cuda", []), ("cpu", [(7002, 75.0)])):  # ready=False GPU vision extras are skipped
            tos.clear()
            models.decide({}, self.Q, media=["shot.png"], auto_start=False, consensus=False, env={"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7002"},
                          http_get=lambda u, d=dev: {"status": "ok", "model": "x-vl", "device": d}, **fake({7002}, {7002: self.choice(0.9)}))
            self.assertEqual(want, tos, dev)
        answers = {9932: {**self.choice(0.6, "action"), "render_defect": {"type": "noul", "noul": 0.1}}, 9931: self.choice(0.9, "action")}
        for p in (9931, 9932): answers[p]["action"].update(choice="none", probabilities={"none": 0.6, "wait": 0.4})
        for kw, want in (({"timeout": 12.0}, [(9932, 12.0), (9931, 12.0)]), ({"timeout": 25.0}, [(9932, 25.0), (9931, 15.0)]), ({}, [(9932, 75.0), (9931, 15.0)])):
            tos.clear()
            models.systemone_client(**kw, **fake({9931, 9932}, answers)).evaluate({}, self.ACT, ["shot.png"])
            self.assertEqual(want, tos, kw)
        import modops_vision as vision
        (img := self.root / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 120)
        real, tos[:] = models.systemone_client, []
        listing = {"backends": [{"name": "piccolo-vl", "status": "AVAILABLE"}], "jobs": {"vision": ["piccolo-vl"]}}
        with mock.patch.object(models, "systemone_client", lambda **k: real(**k, **fake({9932}, {9932: {"answer": {"type": "choice", "choice": "a", "probabilities": {"a": 0.9, "b": 0.1}, "confidence": 0.9}}}))):
            vision.judge(img, "Q?", {"a": "A", "b": "B"}, "a", listing=listing, timeout=21.0)
        self.assertEqual(1, len(tos))
        self.assertTrue(0 < tos[0][1] <= 21.0 and tos[0][1] != 75.0, tos)

    def test_local_vision_call_gets_only_the_time_left(self):
        import modops_vision as vision
        (img := self.root / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 120)
        listing = {"backends": [{"name": n, "status": "AVAILABLE", "models": ["m"]} for n in ("openai-compatible:1234", "claude-cli")], "jobs": {"vision": ["openai-compatible:1234", "claude-cli"]}}
        answer = {"ok": True, "answer": {"choice": "a", "confidence": 0.9, "reason": "r"}}
        with mock.patch.object(vision, "_local_llm", return_value=answer) as call: vision.judge(img, "Q?", {"a": "A", "b": "B"}, "a", listing=listing, timeout=60)
        self.assertLessEqual(call.call_args.kwargs["timeout"], vision.VERDICT_BUDGET - vision.LATER_RESERVE_S)

    def test_vision_auto_starts_only_an_installed_stopped_piccolo(self):
        import modops_vision as vision
        (img := self.root / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 120)
        self.addCleanup(vision.reset_tripped_backends)
        installed, down = [{"id": "piccolo-vl", "script": "x.ps1"}], "LOCAL_CPU_SERVICE_DOWN"
        for reason, found, env, starts in ((down, installed, "0", 1), ("NOT_INSTALLED", installed, "0", 0), (down, [], "0", 0), (down, installed, "1", 0)):
            vision.reset_tripped_backends()
            listing = {"backends": [{"name": "piccolo-vl", "status": "UNAVAILABLE", "reason": reason}], "jobs": {"vision": ["piccolo-vl"]}}
            with self.subTest(reason=reason, found=found, env=env), mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": env}), \
                    mock.patch.object(models, "discover_launchers", return_value=found), mock.patch.object(models, "systemone_client") as client:
                client.return_value.state.return_value = "down"
                runs = [vision.judge(img, "Q?", {"a": "A", "b": "B"}, "a", listing=listing)["attempts"] for _ in range(2)]
                self.assertEqual([True] * starts, [c.kwargs["auto_start"] for c in client.call_args_list])  # a failed start is not repeated
                self.assertEqual({"backend": "piccolo-vl", "status": "UNAVAILABLE"}, runs[1][0])


class LauncherSourceTests(unittest.TestCase):
    def setUp(self):
        self.src = (LAUNCHER / "ModelsUI.cs").read_text(encoding="utf-8")

    def test_presets_match_python(self):
        engines = re.findall(r'Engine\("([\w-]+)",\s*"[^"]*",\s*"(\w+)",\s*"([^"]*)",\s*"([^"]*)",\s*(true|false)\)', self.src)
        self.assertEqual(LOCAL, tuple(e[0] for e in engines))
        for pid, proto, url, model, vision in engines:
            p = models.PROVIDER_PRESETS[pid]
            self.assertEqual((p["protocol"], p["base_url"], p["default_model"], p["supports_vision"]), (proto, url, model, vision == "true"), pid)
        clouds = re.findall(r'Cloud\("([\w-]+)",\s*"[^"]*",\s*"(\w+)",\s*"([^"]*)",\s*"([^"]*)",\s*"(\w*)",\s*(true|false)\)', self.src)
        self.assertEqual((*CLOUD, "custom"), tuple(c[0] for c in clouds))
        for pid, proto, url, model, env, vision in clouds[:-1]:
            p = models.PROVIDER_PRESETS[pid]
            self.assertEqual((p["protocol"], p["base_url"], p["default_model"], p["api_key_env"], p["supports_vision"]),
                             (proto, url, model, env, vision == "true"), pid)
        harness = dict(re.findall(r'Harness\("([\w-]+)", "([\w-]*)", ', self.src))
        self.assertEqual({*BUILT_IN, *models.HARNESS_PRESETS}, set(harness))
        for hid, h in models.HARNESS_PRESETS.items():
            self.assertEqual(h["executable"], harness[hid], hid)
        self.assertIn('BuiltInHarnesses = { "claude-cli", "codex-cli", "agy", "omp" };', self.src)
        self.assertIn("foreach (ModelPreset p in CloudPresets) if (p.KeyEnv == value) return true;", self.src)

    def test_auto_detect_wiring(self):
        for tok in ('BuildAutoDetectArgs() { return new List<string> { "--auto-detect" }; }', 'if (allowPaid) a.Add("--allow-paid");',
                    '{"detect",new[]{"自動偵測全部","Auto-Detect All"}}', '{"connect",new[]{"一鍵接入偵測項目","Auto-Connect Detected"}}',
                    'Act(W("detect"), false, delegate { AutoDetect(); })', 'Act(W("connect"), false, delegate { AutoConnect(); })',
                    "if (detectPending) {", "AutoDetect(prefix);", "harnessExe.Text = DetectedExe(p.Id);",
                    "FillDetectedModels(); }", '"keyFound" : "keyMissing"', 'Tag = "detected"', 'if ("detected".Equals(list.SelectedItems[0].Tag))',
                    "ModelsUI.UnconfiguredCloudReadyCount(detected) > 0", "ModelsUI.SafeDetectedExe(detected, id)",
                    "MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes;", "BuildAutoConnectArgs(true)", "DetectedRows(found)"):
            self.assertIn(tok, self.src)
        detect = self.src[self.src.index("private void AutoDetect("):self.src.index("private void AddDetectedRows()")]
        self.assertIn("Run(ModelsUI.BuildAutoDetectArgs(), ", detect)  # Run queues on the ThreadPool
        self.assertIn("ThreadPool.QueueUserWorkItem", self.src[self.src.index("private void Run("):self.src.index("private void Report(")])
        self.assertNotIn("Environment.GetEnvironmentVariable", self.src)  # key presence comes from Python as booleans only

    def test_tier_expand_uses_curate_to(self):
        ui = (LAUNCHER / "UI.cs").read_text(encoding="utf-8")
        program = (LAUNCHER / "Program.cs").read_text(encoding="utf-8")
        self.assertIn("int target = size >= 2000 ? Math.Min(10000, size) : NextTier(size);", ui)
        self.assertIn('"tier-expand" + p + " --curate-to " + target + " --include-tier-upgrades --zero-full-slots --apply"', ui)
        for size in ("2000", "4000"):
            self.assertIn(f'--curate-to {size} --include-tier-upgrades --zero-full-slots --apply"', program)
        src = (ROOT / "tools" / "modops.py").read_text(encoding="utf-8")
        for flag in ('"--include-tier-upgrades", "--zero-full-slots"', 's.add_argument("--curate-to", type=int)'):
            self.assertIn(flag, src)


    def test_r1_security_and_resilience_regressions(self):
        # P1-1: unsafe names rejected before which_fn; PATH .cmd rejected and falls through to user .exe
        called = []
        for bad in (None, "", "../x", "a/b", "C:\\Windows\\System32\\cmd.exe", "c:x"):
            self.assertIsNone(models._find_cli_anywhere(bad, which_fn=lambda n: called.append(n) or "X:/bad.exe"))
        self.assertEqual([], called)
        with tempfile.TemporaryDirectory(prefix="dbw-r1-sec-") as d:
            root = Path(d)
            bad_cmd = root / "npm" / "codex.cmd"
            bad_cmd.parent.mkdir(parents=True)
            bad_cmd.write_text("@echo off\n", encoding="utf-8")
            good_exe = root / "LOCALAPPDATA" / "codex" / "bin" / "codex.exe"
            good_exe.parent.mkdir(parents=True)
            good_exe.write_bytes(b"MZ")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(root / "LOCALAPPDATA"), "APPDATA": str(root / "APPDATA"), "USERPROFILE": str(root / "USERPROFILE")}):
                if os.name == "nt":
                    self.assertEqual(str(good_exe), models._find_cli_anywhere("codex", which_fn=lambda n: str(bad_cmd) if n == "codex" else None))
                    # P1-2: intermediate ancestor reparse point blocks nested executable
                    mid = root / "LOCALAPPDATA" / "codex"
                    with mock.patch.object(models, "_is_reparse", side_effect=lambda p: Path(p) == mid):
                        self.assertIsNone(models._find_cli_anywhere("codex", which_fn=lambda n: None))
            # P2-3: structurally corrupt presets JSON falls back cleanly without crashing
            for raw in ("[]", '{"local_providers": null}', '{"extra_local_ports": [["bad", "vllm"]]}', '{"harnesses": 123}'):
                bad_json = root / "bad-presets.json"
                bad_json.write_text(raw, encoding="utf-8")
                prov, harn, extra, _ = models._load_presets(bad_json)
                self.assertEqual((["custom-local"], ["custom"], ()), (list(prov), list(harn), extra), raw)
            # Non-LLM open port (reachable, 0 models) is skipped instead of blindly registered
            cfg = root / "local-settings.json"
            cfg.write_text(json.dumps({"models": {}}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(root / "emptyL"), "APPDATA": str(root / "emptyA"), "USERPROFILE": str(root / "emptyU")}):
                res = models.auto_connect_detected(cfg, port_probe=lambda p: p == 5000, http_get=lambda _u: {}, env={}, which_fn=lambda n: None)
            self.assertEqual([], res["connected"])
            self.assertIn({"item": "local:tabbyapi", "reason": "NO_MODELS_REPORTED"}, res["skipped"])
        # Shared multi-wave cache & 429 rate-limit cache persistence + graceful click-page flush
        import modops_sources as src
        with tempfile.TemporaryDirectory(prefix="dbw-r1-429-") as d:
            base = Path(d)
            cat_p, slots_p, cdir, page = base / "cat.json", base / "slots.json", base / "cache", base / "click.html"
            cat_p.write_text(json.dumps({"schema": "modops.catalog.v1", "entries": [{"name": f"Base{i}", "kind": "nexus", "modid": i + 1, "fileid": i + 10, "tier": 1000, "plugins": [], "enabled": True} for i in range(1500)]}), encoding="utf-8")
            slots_p.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [], "tier_expansion_categories": [{"category": "Core", "nexus_category": "Bug Fixes", "quota": 1}]}), encoding="utf-8")
            from types import SimpleNamespace
            ctx = SimpleNamespace(catalogue=cat_p, mo2=base / "mo2", profile_dir=base / "prof", downloads=base / "dl", download_cache=base / "dlc", game=None, rules={})
            calls_seen = [0]
            def q_429(q, _v=None):
                calls_seen[0] += 1
                if calls_seen[0] == 1:
                    return {"mods": {"nodes": [{"modId": 5001, "name": "CachedMod", "summary": "SE", "version": "1.0"}]}}
                raise modops.ModopsError("Nexus metadata API rate limited (Retry-After 3600s); resume later with --cache")
            rep = src.curate_to_tier(ctx, 2500, step_budget=2, max_calls_per_wave=10, click_output=page, apply=True, cache_dir=cdir, global_first=False, slots_path=slots_p, query_fn=q_429)
            self.assertIn("rate limited", (rep.get("rate_limited") or "").lower())
            self.assertFalse(rep["all_grow_ok"])
            shared = cdir / "curate-auto-shared.cache.json"
            self.assertTrue(shared.is_file())
            self.assertIn("5001", json.loads(shared.read_text(encoding="utf-8"))["mods"])


if __name__ == "__main__":
    unittest.main()
