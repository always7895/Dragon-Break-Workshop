"""v1.9.0 offline tests: billing modes, one-click default agent (--use-backend), the minimal launcher view and the 4,000-mod guide."""
from __future__ import annotations
import contextlib, io, json, os, re, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import modops
import modops_models as models
ROOT = Path(__file__).resolve().parents[1]
LAUNCHER_SRC = (ROOT / "tools" / "launcher" / "ModelsUI.cs").read_text(encoding="utf-8")
GUIDE = ROOT / "docs" / "SCALE-4000-GUIDE.md"
MODES = {"OAUTH_SUBSCRIPTION", "LOCAL_FREE", "LOCAL_OR_SUBSCRIPTION", "PAID_API"}
ALL_JOBS = ["translate", "screen", "triage", "choice", "vision"]
def run_main(argv):
    with contextlib.redirect_stdout(buf := io.StringIO()):
        code = modops.main(argv)
    return code, buf.getvalue()
class Temp(unittest.TestCase):
    """A settings file plus empty per-user install folders, so no real CLI is found by accident."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dbw-v190-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {k: str(self.root / k) for k in ("LOCALAPPDATA", "APPDATA", "USERPROFILE")})
        env.start()
        self.addCleanup(env.stop)
        for k in ("MODOPS_ALLOW_PAID_API", "OPENAI_API_KEY"):
            os.environ.pop(k, None)
        self.cfg = self.root / "local-settings.json"
        self.cfg.write_text(json.dumps({"mo2_root": "X:/MO2", "models": {}}), encoding="utf-8")
    def jobs(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))["models"].get("jobs", {})
class BillingModeTests(Temp):
    def test_mapping(self):
        cases = {("claude-cli", None): "OAUTH_SUBSCRIPTION", ("agy", None): "OAUTH_SUBSCRIPTION", ("omp", None): "OAUTH_SUBSCRIPTION",
                 ("codex-cli", None): "OAUTH_SUBSCRIPTION", ("systemone", None): "LOCAL_FREE", ("openai-compatible:1234", None): "LOCAL_FREE",
                 ("provider:abyss", True): "LOCAL_FREE", ("local:ollama", True): "LOCAL_FREE", ("provider:openai", False): "PAID_API",
                 ("provider:openai", None): "LOCAL_OR_SUBSCRIPTION", ("pi", None): "LOCAL_OR_SUBSCRIPTION", ("harness:pi", None): "LOCAL_OR_SUBSCRIPTION",
                 ("harness:oc", None): "LOCAL_OR_SUBSCRIPTION", ("command:x", None): "LOCAL_OR_SUBSCRIPTION", ("dsh", None): "LOCAL_OR_SUBSCRIPTION"}
        for (name, local), want in cases.items():
            with self.subTest(name=name, local=local):
                self.assertEqual(want, models._billing_mode(name, is_local=local))
                self.assertEqual({"billing_mode": want, "oauth_subscription": want == "OAUTH_SUBSCRIPTION"}, models._billing(name, local))
    def test_safe_environment_never_carries_keys_or_tokens(self):
        keys = {"OPENAI_API_KEY": "x", "ANTHROPIC_API_KEY": "x", "GEMINI_API_KEY": "x", "HF_TOKEN": "x", "GITHUB_TOKEN": "x",
                "MODOPS_ALLOW_PAID_API": "1", "CLAUDE_CODE_OAUTH_TOKEN": "x"}
        with mock.patch.dict(os.environ, keys):
            env = models._safe_environment()
        self.assertEqual(set(), set(env) & set(keys))
        self.assertFalse([k for k in env if k.upper().endswith(("_API_KEY", "_TOKEN"))])
        self.assertTrue({k.upper() for k in env} <= models._ENV_ALLOWED | {"PYTHONDONTWRITEBYTECODE", "NO_COLOR"})
        for bad in ("OPENAI_API_KEY", "HF_TOKEN", "GITHUB_TOKEN"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models._safe_environment({bad: "x"})
    def test_discover_all_rows_carry_billing(self):
        found = models.discover_all(settings=self.cfg, port_probe=lambda p: p == 11434, http_get=lambda u: {"models": [{"name": "qwen3"}]},
                                    env={}, which_fn=lambda n: None, extra_ports=False)
        self.assertTrue(found["local_services"] and found["cloud_providers"] and found["harnesses"])
        for s in found["local_services"]:
            self.assertEqual(("LOCAL_FREE", False), (s["billing_mode"], s["oauth_subscription"]), s["kind"])
        for c in found["cloud_providers"]:  
            self.assertNotIn("billing_mode", c, c["id"])
        self.assertIn('Field(c, "default_model"), "PAID_API" }', LAUNCHER_SRC)
        for h in found["harnesses"]:
            want = "OAUTH_SUBSCRIPTION" if h["built_in"] else "LOCAL_OR_SUBSCRIPTION"
            self.assertEqual((want, h["built_in"]), (h["billing_mode"], h["oauth_subscription"]), h["id"])
        self.assertEqual({"claude-cli", "codex-cli", "agy", "omp"}, {h["id"] for h in found["harnesses"] if h["oauth_subscription"]})
    def test_detect_rows_carry_billing(self):
        self.cfg.write_text(json.dumps({"models": {"providers": [
            {"id": "abyss", "protocol": "openai", "base_url": "http://127.0.0.1:8095/v1", "models": ["m"]},
            {"id": "openai", "protocol": "openai", "base_url": "https://api.openai.com/v1", "models": ["gpt-5"], "api_key_env": "OPENAI_API_KEY", "allow_paid": True}],
            "harnesses": [{"name": "nope", "executable": "dbw-no-such-cli", "argv": ["dbw-no-such-cli", "--no-tools"], "tool_isolation": "documented_no_tools"}]}}), encoding="utf-8")
        rows = {r["name"]: r for r in models.detect(settings=self.cfg, model_catalog=[], port_probe=lambda p: False, light=True)["backends"]}
        want = {"claude-cli": "OAUTH_SUBSCRIPTION", "agy": "OAUTH_SUBSCRIPTION", "omp": "OAUTH_SUBSCRIPTION", "codex-cli": "OAUTH_SUBSCRIPTION",
                "systemone": "LOCAL_FREE", "openai-compatible:11434": "LOCAL_FREE", "provider:abyss": "LOCAL_FREE", "provider:openai": "PAID_API",
                "pi": "LOCAL_OR_SUBSCRIPTION", "dsh": "LOCAL_OR_SUBSCRIPTION", "harness:nope": "LOCAL_OR_SUBSCRIPTION"}
        for name, mode in want.items():
            self.assertEqual((mode, mode == "OAUTH_SUBSCRIPTION"), (rows[name]["billing_mode"], rows[name]["oauth_subscription"]), name)
        self.assertTrue(all(r["billing_mode"] in MODES for r in rows.values()))
class SetPrimaryBackendTests(Temp):
    def test_oauth_cli_goes_first_and_keeps_fallbacks(self):
        res = models.set_primary_backend(self.cfg, backend="claude-cli")
        self.assertEqual({"backend": "claude-cli", "billing_mode": "OAUTH_SUBSCRIPTION", "oauth_subscription": True,
                          "supports_vision": True, "jobs_updated": ALL_JOBS}, res)
        jobs = self.jobs()
        self.assertEqual(set(ALL_JOBS), set(jobs))
        for job in ALL_JOBS:
            self.assertEqual({"backend": "claude-cli"}, jobs[job][0], job)
            self.assertEqual(1, sum(e["backend"] == "claude-cli" for e in jobs[job]), job)
        self.assertEqual(["claude-cli", "nemotron-decision", "piccolo-vl", "systemone", "omp"], [e["backend"] for e in jobs["choice"]])
        self.assertEqual(["claude-cli", "agy", "agy"], [e["backend"] for e in jobs["translate"]])
        self.assertEqual("X:/MO2", json.loads(self.cfg.read_text(encoding="utf-8"))["mo2_root"])
        models.set_primary_backend(self.cfg, backend="agy", model="gemini-4-hydrogen-high")
        self.assertEqual([{"backend": "agy", "model": "gemini-4-hydrogen-high"}, {"backend": "claude-cli"}], self.jobs()["screen"][:2])
        self.assertEqual(["agy", "claude-cli"], [e["backend"] for e in models._job_order(json.loads(self.cfg.read_text(encoding="utf-8"))["models"])["vision"][:2]])
    def test_systemone_only_takes_choice(self):
        res = models.set_primary_backend(self.cfg, backend="systemone")
        self.assertEqual((["choice"], "LOCAL_FREE", False), (res["jobs_updated"], res["billing_mode"], res["supports_vision"]))
        self.assertEqual(["choice"], list(self.jobs()))
        res = models.set_primary_backend(self.cfg, backend="nemotron-decision"); self.assertEqual((["choice"], "LOCAL_FREE", False), (res["jobs_updated"], res["billing_mode"], res["supports_vision"]))
        res = models.set_primary_backend(self.cfg, backend="piccolo-vl"); self.assertEqual((["choice", "vision"], "LOCAL_FREE", True), (res["jobs_updated"], res["billing_mode"], res["supports_vision"]))
        self.assertEqual(("piccolo-vl", "piccolo-vl"), (self.jobs()["choice"][0]["backend"], self.jobs()["vision"][0]["backend"]))
        self.assertEqual(("LOCAL_FREE", "LOCAL_FREE"), (models._billing_mode("piccolo-vl"), models._billing_mode("systemone:7001")))
    def test_refuses_unsafe_or_unknown_names_without_writing(self):
        before = self.cfg.read_bytes()
        for bad in ("", "a b", "--model", "claud-cli", "cli:pi", None, 7):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models.set_primary_backend(self.cfg, backend=bad)
        with self.assertRaises(ValueError):
            models.set_primary_backend(self.cfg, backend="agy", model="x --yolo")
        with self.assertRaisesRegex(ValueError, "no configured backend named harness:nope"):
            models.set_primary_backend(self.cfg, backend="harness:nope")
        self.assertEqual(before, self.cfg.read_bytes())
    def test_pi_is_configured_on_the_spot(self):
        exe = self.root / "bin" / "pi.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"MZ")
        res = models.set_primary_backend(self.cfg, backend="pi", which_fn=lambda n: str(exe) if n == "pi" else None)
        self.assertEqual(("harness:pi", "LOCAL_OR_SUBSCRIPTION", True, ALL_JOBS),
                         (res["backend"], res["billing_mode"], res["supports_vision"], res["jobs_updated"]))
        block = json.loads(self.cfg.read_text(encoding="utf-8"))["models"]
        self.assertEqual(["pi"], [h["name"] for h in block["harnesses"]])
        self.assertEqual(str(exe), block["executables"]["harness:pi"])
        self.assertEqual({"backend": "harness:pi"}, block["jobs"]["vision"][0])
        models.set_primary_backend(self.cfg, backend="pi", which_fn=lambda n: None)
        self.assertEqual(1, len(json.loads(self.cfg.read_text(encoding="utf-8"))["models"]["harnesses"]))
    def test_missing_pi_is_refused(self):
        before = self.cfg.read_bytes()
        with self.assertRaisesRegex(ValueError, "pi is not installed or not direct-safe"):
            models.set_primary_backend(self.cfg, backend="pi", which_fn=lambda n: None)
        self.assertEqual(before, self.cfg.read_bytes())
    def test_cloud_provider_needs_both_paid_gates(self):
        models.configure_provider(self.cfg, pid="openai", preset="openai")
        before = self.cfg.read_bytes()
        for env in ({}, {"MODOPS_ALLOW_PAID_API": "1"}, {"OPENAI_API_KEY": "x"}, {"MODOPS_ALLOW_PAID_API": "0", "OPENAI_API_KEY": "x"}):
            with self.subTest(env=env), mock.patch.dict(os.environ, env), self.assertRaisesRegex(ValueError, "PAID_API_DUAL_GATE_BLOCKED"):
                models.set_primary_backend(self.cfg, backend="provider:openai")
        self.assertEqual(before, self.cfg.read_bytes())
        with mock.patch.dict(os.environ, {"MODOPS_ALLOW_PAID_API": "1", "OPENAI_API_KEY": "x"}):
            res = models.set_primary_backend(self.cfg, backend="provider:openai")
        self.assertEqual(("PAID_API", False, True), (res["billing_mode"], res["oauth_subscription"], res["supports_vision"]))
        models.configure_provider(self.cfg, pid="openai", preset="openai", allow_paid=False)
        with mock.patch.dict(os.environ, {"MODOPS_ALLOW_PAID_API": "1", "OPENAI_API_KEY": "x"}), self.assertRaisesRegex(ValueError, "PAID_API_DUAL_GATE_BLOCKED"):
            models.set_primary_backend(self.cfg, backend="provider:openai")
    def test_local_provider_and_running_engine(self):
        models.configure_provider(self.cfg, pid="abyss", preset="abyss")
        res = models.set_primary_backend(self.cfg, backend="provider:abyss")
        self.assertEqual(("LOCAL_FREE", True, ALL_JOBS), (res["billing_mode"], res["supports_vision"], res["jobs_updated"]))
        with self.assertRaisesRegex(ValueError, "provider:ollama is not configured"):
            models.set_primary_backend(self.cfg, backend="provider:ollama", port_probe=lambda p: False)
        res = models.set_primary_backend(self.cfg, backend="provider:ollama", port_probe=lambda p: p == 11434,
                                         http_get=lambda u: {"models": [{"name": "qwen3:8b"}]})
        self.assertEqual("LOCAL_FREE", res["billing_mode"])
        block = json.loads(self.cfg.read_text(encoding="utf-8"))["models"]
        self.assertEqual(["qwen3:8b"], next(p for p in block["providers"] if p["id"] == "ollama")["models"])
        self.assertEqual(["provider:ollama", "provider:abyss"], [e["backend"] for e in block["jobs"]["translate"][:2]])
    def test_harness_vision_comes_from_its_config(self):
        models.configure_harness(self.cfg, name="oc", preset="opencode")
        res = models.set_primary_backend(self.cfg, backend="harness:oc")
        self.assertEqual((False, ["translate", "screen", "triage", "choice"]), (res["supports_vision"], res["jobs_updated"]))
        self.assertNotIn("vision", self.jobs())
class CliTests(Temp):
    def test_use_backend_flag(self):
        code, out = run_main(["models", "--use-backend", "agy", "--config", str(self.cfg)])
        doc = json.loads(out)
        self.assertEqual((0, True, "agy", "OAUTH_SUBSCRIPTION", ALL_JOBS), (code, doc["ok"], doc["backend"], doc["billing_mode"], doc["jobs_updated"]))
        code, out = run_main(["models", "--use-backend", "omp", "--model", "openai-codex/gpt-6-astra", "--config", str(self.cfg)])
        self.assertEqual(0, code, out)
        self.assertEqual({"backend": "omp", "model": "openai-codex/gpt-6-astra"}, self.jobs()["triage"][0])
        models.configure_provider(self.cfg, pid="openai", preset="openai")
        code, out = run_main(["models", "--use-backend", "provider:openai", "--config", str(self.cfg)])
        self.assertEqual((2, False), (code, json.loads(out)["ok"]))
        import argparse
        self.assertEqual("claude-cli", models.add_cli_arguments(argparse.ArgumentParser()).parse_args(["--use-backend", "claude-cli"]).use_backend)
        self.assertIsNone(models.add_cli_arguments(argparse.ArgumentParser()).parse_args([]).use_backend)
class LauncherSourceTests(unittest.TestCase):
    src = LAUNCHER_SRC
    def body(self, start, end):
        return self.src[self.src.index(start):self.src.index(end)]
    def test_use_selected_and_billing_labels(self):
        for tok in ('new List<string> { "--use-backend", b }', 'b = "provider:" + b.Substring(6)', 'b = (IsBuiltIn(sub) || sub == "pi") ? sub : "harness:" + sub;',
                    '{"OAUTH_SUBSCRIPTION",new[]{"OAuth 訂閱額度","OAuth Subscription"}}', '{"LOCAL_FREE",new[]{"本機免費","Local Free"}}',
                    '{"LOCAL_OR_SUBSCRIPTION",new[]{"本機／訂閱","Local / Subscription"}}', '{"PAID_API",new[]{"付費 API","Paid API"}}',
                    '{"use",new[]{"設為預設 Agent","Use Selected"}}', '{"showAll",new[]{"顯示全部","Show All"}}',
                    '{"advanced",new[]{"進階自訂 ▸","Advanced ▸"}}', 'list.Columns.Add(W("billing"), 150);',
                    "Run(ModelsUI.BuildUseBackendArgs(name), ", "ModelsUI.BillingLabel(ModelsUI.Field(row, \"billing_mode\"), lang)",
                    "row[4] = ModelsUI.BillingLabel(row[4], lang);", 'Field(h, "billing_mode")',
                    "expandedTopHeight = top.Height;", "top.Height = expandedTopHeight;",
                    "modeBar.AutoSize = true; modeBar.AutoSizeMode = AutoSizeMode.GrowAndShrink;"):
            self.assertIn(tok, self.src)
        modes = set(re.findall(r'\{"([A-Z_]+)",new\[\]\{"[^"]+","[^"]+"\}\}', self.body("Dictionary<string, string[]> Billing", "internal static string BillingLabel")))
        self.assertEqual(MODES, modes)
    def test_minimal_default_view(self):
        self.assertIn("showAll = false, advancedOpen = false;", self.src)
        ctor = self.body("internal ModelsDialog(", "private void SetAdvanced(")
        self.assertIn("ShowPage(0); SetAdvanced(false);", ctor)
        self.assertNotIn("Size = new Size(1060, 860)", ctor)
        order = [ctor.index(f'Act(W("{k}")') for k in ("use", "test", "detect", "connect", "canary", "showAll", "advanced")]
        self.assertEqual(sorted(order), order)
        self.assertIn('Act(W("use"), true, delegate { UseSelected(); })', ctor)
        for k in ("refresh", "remove"):
            self.assertIn(f'modeBar.Controls.Add(Act(W("{k}")', ctor)
        adv = self.body("private void SetAdvanced(", "private string W(")
        for tok in ("modeBar.Visible = open; host.Visible = open;", "top.Dock = open ? DockStyle.Top : DockStyle.Fill;",
                    "new Size(820, 720) : new Size(820, 420)", "new Size(980, 860) : new Size(980, 470)"):
            self.assertIn(tok, adv)
        self.assertLess(adv.index("MinimumSize ="), adv.index(" Size = open"))  
        render = self.body("private void Render()", "private void AddDetectedRows()")
        self.assertIn("if (!showAll && !ModelsUI.IsEssentialRow(name, status, reason)) continue;", render)
        self.assertIn("if (!showAll && !ModelsUI.IsEssentialRow(row[0], row[1], row[2])) continue;", self.body("private void AddDetectedRows()", "private void UseSelected()"))
        self.assertIn('reason == "NOT_INSTALLED" || reason == "LOCAL_PORT_CLOSED" || reason == "LOCAL_CPU_SERVICE_DOWN"', self.src)
    def test_self_test_covers_new_helpers(self):
        st = self.body("internal static void SelfTest()", "private static ModelPreset Has(")
        for tok in ('"BuildUseBackendArgs"', '"BillingLabel"', '"IsEssentialRow"', '"use-backend needs a name"'):
            self.assertIn(tok, st)
class GuideTests(unittest.TestCase):
    def test_guide_format_and_coverage(self):
        raw = GUIDE.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8")
        self.assertLess(len(text.splitlines()), 150)
        for tok in ("--use-backend", "OAUTH_SUBSCRIPTION", "_safe_environment", "MODOPS_ALLOW_PAID_API", "PAID_API_DUAL_GATE_BLOCKED",
                    "GitHub", "GitLab", "Codeberg", "SourceForge", "ModDB", "Hugging Face", "CurseForge", "Google Drive", "SHA-256", "GraphQL",
                    "--curate-to 4000 --include-tier-upgrades --zero-full-slots --apply", "429", "%USERPROFILE%\\Downloads", "MD5", "DBW-Cache",
                    "1500 -> 2000 -> 2500 -> 3000 -> 3500 -> 4000", "skse-scan", "1.7.104", "loot", "Conflict Patch", "Synthesis", "Pandora",
                    "CHT Fill", "FinalScan", "optimize --profile ModOps-Main --apply --fix-autohdr", "doctor", "tier-expand --profile ModOps-Main --promote --execute"):
            self.assertIn(tok, text)
        self.assertIsNone(re.search(r"(?i)[a-z]:[\\/]users[\\/]|\bsk-[A-Za-z0-9]{8,}", text))
    def test_r1_regressions_backend_validation_and_contents_ttl(self):
        with tempfile.TemporaryDirectory(prefix="dbw-v190-r1-") as d:
            cfg = Path(d) / "local-settings.json"
            cfg.write_text(json.dumps({"models": {"commands": [{"name": "okcmd", "argv": ["okcmd", "--no-tools"], "tool_isolation": "documented_no_tools"}]}}), encoding="utf-8")
            for bad in ("command:", "command:nope", "openai-compatible:", "openai-compatible:bogus", "openai-compatible:0", "openai-compatible:70000"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    models.set_primary_backend(cfg, backend=bad)
            self.assertEqual("command:okcmd", models.set_primary_backend(cfg, backend="command:okcmd")["backend"])
            self.assertEqual("openai-compatible:11434", models.set_primary_backend(cfg, backend="openai-compatible:11434")["backend"])
            import modops_sources as src, time as _t
            from types import SimpleNamespace
            base = Path(d) / "cur"
            base.mkdir()
            cat_p, slots_p, cfile = base / "cat.json", base / "slots.json", base / "shared.cache.json"
            cat_p.write_text(json.dumps({"schema": "modops.catalog.v1", "entries": [{"name": f"B{i}", "kind": "nexus", "modid": i + 1, "fileid": i + 10, "tier": 1000, "plugins": [], "enabled": True} for i in range(1500)]}), encoding="utf-8")
            slots_p.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [], "tier_expansion_categories": [{"category": "Core", "nexus_category": "Bug Fixes", "quota": 1}]}), encoding="utf-8")
            ctx = SimpleNamespace(catalogue=cat_p, mo2=base / "mo2", profile_dir=base / "prof", downloads=base / "dl", download_cache=base / "dlc", game=None, rules={})
            c_calls = [0]
            def c_fn(m, f):
                c_calls[0] += 1
                return None if c_calls[0] == 1 else []
            q1 = lambda q, _v=None: {"mods": {"nodes": [{"modId": 9901, "name": "Unindexed", "summary": "SE", "version": "1.0"}]}}
            f1 = lambda m: [{"fileId": 99010, "name": "U.7z", "category": "MAIN", "version": "1.0"}]
            src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=10, global_first=False, slots_path=slots_p, cache_path=cfile, query_fn=q1, files_fn=f1, contents_fn=c_fn)
            cdoc = json.loads(cfile.read_text(encoding="utf-8"))
            self.assertEqual(("CONTENTS_UNAVAILABLE", 99010), (cdoc["mods"]["9901"]["rejected_reason"], cdoc["mods"]["9901"]["contents_unavailable_fid"]))
            src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=10, global_first=False, slots_path=slots_p, cache_path=cfile, query_fn=q1, files_fn=f1, contents_fn=c_fn)
            self.assertEqual(1, c_calls[0])
            cdoc["mods"]["9901"]["contents_unavailable_at"] = int(_t.time()) - 8 * 86400
            cfile.write_text(json.dumps(cdoc), encoding="utf-8")
            rep = src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=10, global_first=False, slots_path=slots_p, cache_path=cfile, query_fn=q1, files_fn=f1, contents_fn=c_fn)
            self.assertEqual((2, 1), (c_calls[0], rep["count"]))
if __name__ == "__main__":
    unittest.main()
