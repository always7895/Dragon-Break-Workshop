"""M6-D1 offline tests: pi harness, custom local engines, the shared models CLI and the modops.py wiring."""
from __future__ import annotations
import argparse, contextlib, inspect, io, json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_models as models

PI_EVENTS = b"\n".join(json.dumps(e).encode() for e in (
    {"type": "message_end", "message": {"role": "user", "content": [{"type": "text", "text": '{"user":true}'}]}},
    {"type": "message_end", "message": {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "hmm"},
        {"type": "text", "text": '<think>plan</think>\n```json\n{"ok": true}\n```'}]}},
    {"type": "agent_end", "messages": []}))


def run_main(argv):
    with contextlib.redirect_stdout(buf := io.StringIO()):
        code = modops.main(argv)
    return code, buf.getvalue()


class TempSettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dbw-m6d-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = self.root / "local-settings.json"
        self.cfg.write_text(json.dumps({"models": {}}), encoding="utf-8")
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local")})
        env.start()
        self.addCleanup(env.stop)
        for name in ("MODOPS_ALLOW_PAID_API", "OPENAI_API_KEY"):
            os.environ.pop(name, None)

    def doc(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))["models"]

    def pi_install(self, launcher=True):
        folder = self.root / "bin"
        folder.mkdir(exist_ok=True)
        for name in ("pi.cmd", "pi.ps1", "other.cmd", "node.exe"):
            (folder / name).write_text("@echo off\n", encoding="utf-8")
        if launcher:
            (folder / "pi-launcher.js").write_text("// launcher\n", encoding="utf-8")
        found = {"pi": folder / "pi.cmd", "node": folder / "node.exe"}
        return folder, lambda name: str(found[name]) if name in found else (name if Path(name).is_file() else None)


class PiHarnessTests(TempSettings):
    def test_pi_preset_is_first_class_read_only(self):
        self.assertNotIn("pi", models.BUILT_IN_HARNESS_HINTS)
        res = models.configure_harness(self.cfg, name="pi", preset="pi", verify_exists=False)
        entry = self.doc()["harnesses"][0]
        self.assertEqual(("harness:pi", "none", "pi-json", True, True), (res["backend"], entry["stdin"], entry["output"], entry["supports_vision"], entry["context_disabled"]))
        for flag in ("-p", "--no-tools", "--no-mcp", "--no-context-files", "--no-approve", "@{prompt_file}"):
            self.assertIn(flag, entry["argv"])
        self.assertEqual(["--model", "{model}"], entry["argv"][-3:-1])
        self.assertIsNone(models.harness_tools_disabled(entry, entry["argv"]))
        models.configure_harness(self.cfg, name="pi2", preset="pi", supports_vision=False, verify_exists=False)
        self.assertFalse(self.doc()["harnesses"][1]["supports_vision"])

    @unittest.skipUnless(os.name == "nt", "pi.cmd wrappers exist on Windows only")
    def test_pi_wrapper_unwraps_to_node_and_launcher(self):
        folder, find = self.pi_install()
        with mock.patch.object(models, "_find", side_effect=find):
            for wrapper in ("pi.cmd", "pi.ps1"):
                self.assertEqual((str(folder / "node.exe"), str(folder / "pi-launcher.js")), models._direct_executable(str(folder / wrapper)))
            self.assertEqual(str(folder / "pi.cmd"), models._checked_executable(str(folder / "pi.cmd")))
            self.assertIsNone(models._direct_executable(str(folder / "other.cmd")))
            with self.assertRaisesRegex(ValueError, "wrappers run through a shell"):
                models._checked_executable(str(folder / "other.cmd"))
        (folder / "pi-launcher.js").unlink()
        with mock.patch.object(models, "_find", side_effect=find):
            self.assertIsNone(models._direct_executable(str(folder / "pi.cmd")))
            with self.assertRaises(ValueError):
                models._checked_executable(str(folder / "pi.cmd"))

    def test_empty_model_flag_is_dropped(self):
        self.assertEqual(["-p", "@f"], models._drop_empty_model(["-p", "--model", "{model}", "@f"]))
        self.assertEqual(["-p"], models._drop_empty_model(["-p", "--model={model}", "--model", ""]))
        self.assertEqual(["--model", "x"], models._drop_empty_model(["--model", "x"]))

    def test_pi_json_stream_skips_user_text_and_strips_think_and_fence(self):
        self.assertEqual({"ok": True}, models._parse_answer(PI_EVENTS, "harness:pi", mode="pi-json"))
        with self.assertRaises(ValueError):
            models._parse_answer(b'{"type":"message_end","message":{"role":"user","content":[{"type":"text","text":"{}"}]}}', "harness:pi", mode="pi-json")

    @unittest.skipUnless(os.name == "nt", "pi.cmd wrappers exist on Windows only")
    def test_run_pi_harness_executes_node_launcher_directly(self):
        folder, find = self.pi_install()
        models.configure_harness(self.cfg, name="pi", preset="pi", verify_exists=False)
        calls = []
        def runner(args, **kw):
            calls.append((list(args), kw))
            return {"status": "OK", "stdout": PI_EVENTS, "stderr": b""}
        with mock.patch.object(models, "_find", side_effect=find):
            listing = {"backends": models._harness_entries(models._settings(self.cfg)), "jobs": {}}
            self.assertEqual("AVAILABLE", listing["backends"][0]["status"])
            res = models.run("translate", "hello", backend="harness:pi", settings=self.cfg, listing=listing, runner=runner)
            self.assertEqual((True, {"ok": True}), (res["ok"], res["answer"]))
            args, kw = calls[0]
            self.assertEqual([str(folder / "node.exe"), str(folder / "pi-launcher.js"), "-p"], args[:3])
            self.assertNotIn("--model", args)
            self.assertTrue(args[-1].startswith("@") and args[-1].endswith("prompt.txt"))
            self.assertEqual("", kw["prompt"])
            models.run("translate", "hello", backend="harness:pi", model="openai/gpt-x:high", settings=self.cfg, listing=listing, runner=runner)
            self.assertEqual(["--model", "openai/gpt-x:high"], calls[1][0][-3:-1])


class LocalEngineTests(TempSettings):
    def test_custom_engine_presets_and_protocols(self):
        ports = {"strata": 8080, "abyss": 8095, "tabbyapi": 5000, "custom-local": 8080}
        for name, port in ports.items():
            with self.subTest(preset=name):
                p = models.PROVIDER_PRESETS[name]
                self.assertEqual(("openai", f"http://127.0.0.1:{port}/v1", True), (p["protocol"], p["base_url"], p["local"]))
        models.configure_provider(self.cfg, pid="strata", preset="strata", models=["qwen3"])
        models.configure_provider(self.cfg, pid="strata-a", preset="strata", protocol="anthropic", base_url="http://127.0.0.1:8080")
        models.configure_provider(self.cfg, pid="mine", preset="custom-local", base_url="http://127.0.0.1:9123/v1")
        rows = {r["name"]: r for r in models._provider_entries(self.doc())}
        self.assertEqual(("anthropic", "http://127.0.0.1:8080"), (rows["provider:strata-a"]["protocol"], rows["provider:strata-a"]["provider_config"]["base_url"]))
        self.assertEqual("http://127.0.0.1:9123/v1", rows["provider:mine"]["provider_config"]["base_url"])
        self.assertTrue(all(r["status"] == "AVAILABLE" and "api_key_env" not in self.doc()["providers"][0] for r in rows.values()))

    def test_reasoning_engine_output_is_extracted(self):
        seen = []
        def post(url, payload=None, headers=None, timeout=None):
            seen.append(url)
            text = '<think>\nweigh it\n</think>\n```json\n{"choice": "yes"}\n```'
            return {"content": [{"type": "text", "text": text}]} if url.endswith("/messages") else {"choices": [{"message": {"content": text}}]}
        for proto, base in (("anthropic", "http://127.0.0.1:8080"), ("openai", "http://127.0.0.1:8095/v1")):
            entry = {"protocol": proto, "base_url": base, "model": "m"}
            self.assertEqual({"choice": "yes"}, models.call_provider(entry, "q", http_post=post))
        self.assertEqual(["http://127.0.0.1:8080/v1/messages", "http://127.0.0.1:8095/v1/chat/completions"], seen)
        for bad in ("no json here", "<think>x</think> plain", "```json\n[1]\n```"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models._extract_provider_json("openai", {"choices": [{"message": {"content": bad}}]})

    def test_probe_anthropic_and_openai_engines(self):
        seen = []
        def get(url):
            seen.append(url)
            return {"data": [{"id": "strata-q"}]}
        self.assertEqual(["strata-q"], models.probe_local_models("http://127.0.0.1:8080", "anthropic", http_get=get))
        self.assertEqual(["strata-q"], models.probe_local_models("http://127.0.0.1:8095/v1", "openai", http_get=get))
        self.assertEqual(["http://127.0.0.1:8080/v1/models", "http://127.0.0.1:8095/v1/models"], seen)
        self.assertEqual([], models.probe_local_models("http://127.0.0.1:8080", "anthropic", http_get=mock.Mock(side_effect=OSError)))


class ModelsCliTests(TempSettings):
    def test_setup_flags_write_only_the_models_section(self):
        base = ["models", "--config", str(self.cfg)]
        self.assertEqual(0, run_main(base + ["--add-provider", "strata", "--model", "qwen3", "--jobs", "translate", "--no-vision"])[0])
        self.assertEqual((False, "provider:strata"), (self.doc()["providers"][0]["supports_vision"], self.doc()["jobs"]["translate"][0]["backend"]))
        code, out = run_main(base + ["--add-harness", "pi", "--argv-json", '["-p", "--no-tools", "--model", "{model}"]'])
        self.assertEqual((0, "harness:pi"), (code, json.loads(out)["backend"]))
        self.assertEqual(["pi", "-p", "--no-tools", "--model", "{model}"], self.doc()["harnesses"][0]["argv"])
        self.assertEqual(2, run_main(base + ["--add-harness", "pi", "--argv-json", "[not json"])[0])
        self.assertEqual(0, run_main(base + ["--set-job", "screen", "--backends", "harness:pi,provider:strata", "omp"])[0])
        self.assertEqual(["harness:pi", "provider:strata", "omp"], [i["backend"] for i in self.doc()["jobs"]["screen"]])
        self.assertEqual(0, run_main(base + ["--remove", "harness:pi"])[0])
        self.assertEqual([], self.doc()["harnesses"])
        self.assertEqual(2, run_main(base + ["--remove", "harness:pi"])[0])

    def test_discover_probe_and_diagnose(self):
        with mock.patch.object(models, "discover_local_services", return_value=[{"port": 8095}]):
            self.assertEqual([{"port": 8095}], json.loads(run_main(["models", "--discover"])[1]))
        with mock.patch.object(models, "_http_json", return_value={"data": [{"id": "abyss-1"}]}):
            code, out = run_main(["models", "--probe-url", "http://127.0.0.1:8095", "--protocol", "anthropic"])
        self.assertEqual((0, ["abyss-1"], "anthropic"), (code, json.loads(out)["models"], json.loads(out)["protocol"]))
        self.assertEqual(2, run_main(["models", "--probe-url", "http://10.0.0.5:8095"])[0])
        listing = {"backends": [{"name": "pi", "status": "UNSAFE_TOOLS", "reason": "NO_VERIFIED_NO_TOOLS_MODE", "models": []}], "jobs": {}}
        with mock.patch.object(models, "detect", return_value=listing):
            code, out = run_main(["models", "--diagnose", "--config", str(self.cfg)])
        self.assertIn("--add-harness pi", json.loads(out)[0]["action"])

    def test_models_test_covers_providers_harnesses_and_one_backend(self):
        listing = {"jobs": {}, "backends": [
            {"name": "provider:strata", "status": "AVAILABLE", "models": ["qwen3"]},
            {"name": "harness:pi", "status": "AVAILABLE", "models": []},
            {"name": "harness:off", "status": "UNAVAILABLE", "models": []},
            {"name": "codex-cli", "status": "AVAILABLE", "models": []}]}
        ran = []
        def fake_run(job, prompt, **kw):
            ran.append((kw["backend"], kw["model"], kw["settings"]))
            return {"status": "OK", "seconds": 0.1, "error": None}
        with mock.patch.object(models, "detect", return_value=listing), mock.patch.object(models, "run", side_effect=fake_run):
            code, out = run_main(["models", "--test", "--json", "--config", str(self.cfg)])
            self.assertEqual((0, [("provider:strata", "qwen3", self.cfg), ("harness:pi", None, self.cfg)]), (code, ran))
            self.assertEqual(["provider:strata", "harness:pi"], [t["backend"] for t in json.loads(out)["tests"]])
            ran.clear()
            code, out = run_main(["models", "--test", "--json", "--backend", "harness:off", "--model", "m1"])
            self.assertEqual([("harness:off", "m1", None)], ran)
            self.assertEqual("harness:off", json.loads(out)["tests"][0]["backend"])

    def test_models_profile_name_resolves_profile_dir(self):
        with mock.patch.object(models, "detect", return_value={"backends": []}) as det, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, modops.main(["models", "--profile", "Alt", "--json"]))
        prof = det.call_args.kwargs["profile_dir"]
        self.assertEqual(("Alt", "profiles"), (prof.name, prof.parent.name))

    def test_models_test_never_sends_an_empty_provider_model(self):
        cfg = lambda url: {"base_url": url, "protocol": "openai"}
        listing = {"jobs": {}, "backends": [
            {"name": "provider:local", "status": "AVAILABLE", "models": [], "provider_config": cfg("http://127.0.0.1:8095/v1")},
            {"name": "provider:cloud", "status": "AVAILABLE", "models": [], "provider_config": cfg("https://api.example.com/v1")},
            {"name": "provider:dict", "status": "AVAILABLE", "models": [{"id": "m-d"}]}]}
        def probe(url, proto):
            if "127.0.0.1" not in url: raise ValueError("only canonical localhost HTTP endpoints are permitted")
            return ["live-1"]
        ran = []
        with mock.patch.object(models, "detect", return_value=listing), mock.patch.object(models, "probe_local_models", side_effect=probe), \
                mock.patch.object(models, "run", side_effect=lambda job, prompt, **kw: ran.append((kw["backend"], kw["model"])) or {"status": "OK"}):
            code, out = run_main(["models", "--test", "--json"])
        self.assertEqual((1, [("provider:local", "live-1"), ("provider:dict", "m-d")]), (code, ran))
        cloud = next(t for t in json.loads(out)["tests"] if t["backend"] == "provider:cloud")
        self.assertEqual((None, "UNAVAILABLE", "NO_MODEL_CONFIGURED"), (cloud["model"], cloud["status"], cloud["reason"]))

    def test_other_commands_still_reject_unknown_flags(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            modops.main(["doctor", "--bogus"])


class ModopsWiringTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (self.base / "catalog.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
        self.cli = ["--mo2", str(self.mo2), "--profile", "Smoke", "--catalog", str(self.base / "catalog.json"), "--game-root", str(self.game)]

    def test_grow_plan_github_repo_message(self):
        with self.assertRaisesRegex(modops.ModopsError, "GitHub repo required"):
            modops.grow_plan({"entries": []}, {"entries": [{"name": "Broken", "kind": "github"}]})

    def test_tier_expand_plan_ceiling(self):
        import modops_size
        rep = {"current_tier": 1500, "safe_auto_max_tier": 3500, "binding_limit": "full_plugins", "full": 120, "full_cap": 244,
               "light": 900, "light_cap": 3800, "ref_handles": None, "ref_handles_cap": 800000, "hardware_recommended_max_tier": 4000}
        with mock.patch.object(modops_size, "scale_ceiling_report", return_value=rep) as fn:
            code, out = run_main(["tier-expand", "--plan-ceiling", "--json", *self.cli])
            self.assertEqual((0, 3500), (code, json.loads(out)["safe_auto_max_tier"]))
            code, out = run_main(["tier-expand", "--plan-ceiling", *self.cli])
        self.assertEqual(2, fn.call_count)
        self.assertIn("safe auto max 3500 (binding full_plugins)", out)

    def compact_setup(self):
        prof = self.mo2 / "profiles" / "Smoke"
        prof.mkdir(parents=True)
        (prof / ".modops-minimal-profile.json").write_text(json.dumps({"schema": "modops.minimal-profile.v1", "profile": "Smoke"}), encoding="utf-8")
        (prof / "modlist.txt").write_text("+ModB\n+ModA\n", encoding="utf-8")
        for mod, plugin in (("ModA", "A.esp"), ("ModB", "A.esp"), ("ModA", "C.esp")):
            (self.mo2 / "mods" / mod).mkdir(parents=True, exist_ok=True)
            (self.mo2 / "mods" / mod / plugin).write_bytes(b"TES4")
        return {"compactable": ["A.esp", "C.esp", "Gone.esp"], "full_active": 3, "direct_esl_safe": 0, "compactable_esl": 3, "potential_slots_freed": 3, "reasons": {}}

    def test_compact_esl_apply_gates_and_snapshots_first(self):
        import modops_saverefs, modops_tool_engine, modops_compact
        audit, order = self.compact_setup(), []
        blocker = lambda ctx, name, owner_override=False, **kw: None if owner_override or name != "C.esp" else "SAVE_REFERENCES_PLUGIN"
        with mock.patch.object(modops_tool_engine, "require_idle", side_effect=ValueError("close MO2 and Skyrim")), \
                mock.patch.object(modops_compact, "compact_one") as one, mock.patch.object(modops, "snapshot") as snap:
            with self.assertRaisesRegex(ValueError, "close MO2"):
                modops.compact_esl_apply(self.ctx, audit)
            self.assertEqual((0, 0), (one.call_count, snap.call_count))
        with mock.patch.object(modops_tool_engine, "require_idle"), mock.patch.object(modops_saverefs, "save_blocker", side_effect=blocker), \
                mock.patch.object(modops_compact, "compact_one", side_effect=lambda ctx, n, provider: order.append(("compact", n, provider)) or {"plugin": n, "status": "COMPACTED"}), \
                mock.patch.object(modops, "snapshot", side_effect=lambda ctx, mod_files: order.append(("snapshot", sorted(mod_files))) or self.base / "snap"):
            res = modops.compact_esl_apply(self.ctx, audit)
            self.assertEqual([("snapshot", [self.mo2 / "mods" / "ModB" / "A.esp"]), ("compact", "A.esp", "ModB")], order)
            self.assertEqual({"C.esp": "SAVE_REFERENCES_PLUGIN", "Gone.esp": "PROVIDER_NOT_FOUND"}, {r["plugin"]: r["reason"] for r in res["skipped"]})
            self.assertEqual((1, False, ()), (res["compacted"], res["read_only"], self.ctx.compact_plugins))
            order.clear()
            res = modops.compact_esl_apply(self.ctx, audit, allow_save_loss=True)
            self.assertEqual([("compact", "A.esp", "ModB"), ("compact", "C.esp", "ModA")], order[1:])
            self.assertEqual(("A.esp", "C.esp"), self.ctx.compact_plugins)
        with mock.patch.object(modops_tool_engine, "require_idle"), mock.patch.object(modops_saverefs, "save_blocker", return_value=None), \
                mock.patch.object(modops_compact, "compact_one", side_effect=OSError("disk")), \
                mock.patch.object(modops, "snapshot", return_value=self.base / "snap"), mock.patch.object(modops, "restore") as restore:
            with self.assertRaises(OSError):
                modops.compact_esl_apply(self.ctx, audit)
            restore.assert_called_once_with(self.base / "snap")

    def test_compact_esl_apply_stops_at_the_light_plugin_cap(self):
        import modops_saverefs, modops_tool_engine, modops_compact
        audit = {**self.compact_setup(), "light_active": modops.PLUGINS_LIGHT_MAX - 1}
        with mock.patch.object(modops_tool_engine, "require_idle"), mock.patch.object(modops_saverefs, "save_blocker", return_value=None), \
                mock.patch.object(modops_compact, "compact_one", side_effect=lambda ctx, n, provider: {"plugin": n, "status": "COMPACTED"}) as one, \
                mock.patch.object(modops, "snapshot", return_value=self.base / "snap"):
            res = modops.compact_esl_apply(self.ctx, audit)
            self.assertEqual((1, {"C.esp": "LIGHT_PLUGIN_CAP_REACHED", "Gone.esp": "PROVIDER_NOT_FOUND"}),
                             (one.call_count, {r["plugin"]: r["reason"] for r in res["skipped"]}))
            self.assertEqual(0, modops.compact_esl_apply(self.ctx, {**audit, "light_active": 5000})["compacted"])

    def test_compact_esl_cli_apply_flag(self):
        import modops_audit
        with mock.patch.object(modops_audit, "audit_esl_compact_candidates", return_value={"compactable": []}), \
                mock.patch.object(modops, "compact_esl_apply", return_value={"applied": [], "skipped": [], "compacted": 0, "snapshot": None}) as apply:
            code, out = run_main(["compact-esl", "--apply", "--allow-save-loss", "--json", *self.cli])
        self.assertEqual((0, True), (code, apply.call_args.kwargs["allow_save_loss"]))

    def test_update_detects_mirror_releases_without_nexus(self):
        import modops_lean, modops_sources
        row = {"name": "Mod", "kind": "nexus", "modid": 7, "fileid": 9, "version": "1.0"}
        mirror = {"name": "Mod", "source": "nexus", "installed": "1.0", "available": "1.2", "tag": "1.2", "entry": row,
                  "mirror": {"kind": "direct", "platform": "github", "url": "https://github.com/a/b/x.7z", "tag": "1.2"}}
        with mock.patch.object(modops, "read_catalogue", return_value=[row]), mock.patch.object(modops_lean, "run"), \
                mock.patch.object(modops, "detect_updates", return_value=[]) as nexus, \
                mock.patch.object(modops_sources, "check_mirror_updates", return_value=[mirror]):
            with contextlib.redirect_stdout(buf := io.StringIO()):
                self.assertEqual(0, modops.run_update(self.args))
        self.assertIn("Mod: 1.0 -> 1.2 via verified non-Nexus mirror github", buf.getvalue())
        self.assertIn("1 mod updates", buf.getvalue())
        self.assertEqual(1, nexus.call_count)

    def test_update_resolves_only_nexus_changes_fresh(self):
        import modops_lean, modops_sources
        row, nx = {"name": "Mod", "kind": "nexus", "modid": 7, "version": "1.0"}, {"name": "Nx", "kind": "nexus", "modid": 8, "version": "1.0"}
        mirror = {"name": "Mod", "source": "github", "installed": "1.0", "available": "1.2", "tag": "1.2", "entry": row,
                  "mirror": {"kind": "github", "platform": "github", "url": "https://github.com/a/b/releases/download/1.2/x.7z", "tag": "1.2"}}
        change = {"name": "Nx", "source": "nexus", "installed": "1.0", "available": "1.1", "entry": nx}
        with mock.patch.object(modops, "read_catalogue", return_value=[row, nx]), mock.patch.object(modops_lean, "run"), \
                mock.patch.object(modops, "detect_updates", return_value=[change]), \
                mock.patch.object(modops_sources, "check_mirror_updates", return_value=[mirror]), \
                mock.patch.object(modops_sources, "resolve_preferred_source", return_value={"kind": "nexus"}) as rps:
            with contextlib.redirect_stdout(buf := io.StringIO()):
                self.assertEqual(0, modops.run_update(self.args))
        rps.assert_called_once_with(nx, prefer_fresh=True)
        self.assertNotIn("preferred over Nexus", buf.getvalue())
        self.assertIn("2 mod updates", buf.getvalue())

    def test_optimize_latch_exhausted_fails_and_forwards_game_root(self):
        import modops_elevate as el, modops_hardware as hw
        audit = {"schema": "modops.os-optimize.v1", "checks": {}, "summary": {}}
        with mock.patch.object(el, "is_admin", return_value=False), mock.patch.object(el, "can_elevate", return_value=True), \
                mock.patch.object(el, "elevate_os_optimize", return_value=(22, {"status": "ELEVATION_ALREADY_USED", "exit_code": 22})) as eo, \
                mock.patch.object(hw, "audit_os_optimization", return_value=audit):
            code, out = run_main(["optimize", "--elevate", "--os-only", *self.cli])
        self.assertEqual((1, self.ctx.game), (code, eo.call_args.kwargs["game_root"]))
        self.assertIn("[optimize] elevation ELEVATION_ALREADY_USED", out)

    def test_optimize_result_file_checks_every_ancestor(self):
        import modops_elevate as el, modops_hardware as hw
        (d := self.base / "res" / "deep").mkdir(parents=True)
        args = argparse.Namespace(no_elevate=True, elevate=False, restore_os=None, apply=False, include_mpo=False, os_only=True, result_file=d / "r.json")
        with mock.patch.object(hw, "audit_os_optimization", return_value={"checks": {}, "summary": {}}):
            with mock.patch.object(modops, "_is_link", side_effect=lambda p: Path(p) == self.base / "res"):
                with self.assertRaisesRegex(modops.ModopsError, "symlink"): modops._run_optimize(args, self.ctx)
            with mock.patch.object(el, "verify_safe_result_path", return_value=False) as safe:
                with self.assertRaisesRegex(modops.ModopsError, "unsafe"): modops._run_optimize(args, self.ctx)
            safe.assert_called_once_with((d / "r.json").absolute())
            modops._run_optimize(args, self.ctx)
        self.assertTrue((d / "r.json").is_file())

    def test_verify_crash_diagnosis_marks_stale_logs(self):
        import modops_audit, modops_loggates, modops_stability
        with mock.patch.object(modops_stability, "latest_crash", return_value={"log": "crash-0.log"}), \
                mock.patch.object(modops_loggates, "diagnose_crash_log", return_value={"status": "DIAGNOSED", "stale": True}) as diag, \
                mock.patch.object(modops_audit, "_last_clean_run", return_value=77.0):
            with contextlib.redirect_stdout(buf := io.StringIO()):
                modops.verify_crash_diagnosis(self.ctx, {}, since=123.0)
                modops.verify_crash_diagnosis(self.ctx, {})
        self.assertEqual([mock.call("crash-0.log", since=123.0), mock.call("crash-0.log", since=77.0)], diag.call_args_list)
        self.assertTrue(all(line.startswith("[crash-diagnosis] [stale] DIAGNOSED") for line in buf.getvalue().splitlines()))
        src = inspect.getsource(modops.run_one_game_stage)
        self.assertLess(src.index("launch_ts = "), src.index("modops_worldqa.world_qa("))

    def test_verify_crash_diagnosis_hook(self):
        import modops_loggates, modops_stability
        dx = {"status": "DIAGNOSED", "faulting": "skse_plugin", "module": "bad.dll", "plugins": ["X.esp"], "assets": [], "formids": ["0001ABCD"], "hints": [{"code": "SKSE_PLUGIN_DLL"}]}
        report = {}
        with mock.patch.object(modops_stability, "latest_crash", return_value={"log": "crash-1.log"}), \
                mock.patch.object(modops_loggates, "diagnose_crash_log", return_value=dx) as diag:
            with contextlib.redirect_stdout(buf := io.StringIO()):
                modops.verify_crash_diagnosis(self.ctx, report)
        diag.assert_called_once_with("crash-1.log", since=None)
        self.assertIs(dx, report["crash_diagnosis"])
        self.assertIn("skse_plugin bad.dll; plugins X.esp; formids 0001ABCD", buf.getvalue())
        with mock.patch.object(modops_stability, "latest_crash", side_effect=RuntimeError("x")), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual("ERROR", modops.verify_crash_diagnosis(self.ctx, report)["status"])
        src = inspect.getsource(modops.run_one_game_stage)
        self.assertLess(src.index("verify_crash_diagnosis(ctx, report, since=launch_ts)"), src.index("raise ModopsError(modops_worldqa.crash_message(world))"))



class EslAuditLightCount(FakeMO2, unittest.TestCase):
    def test_light_active_counts_flagged_and_esl_plugins(self):
        import modops_audit, test_m5c_scale_renewal_desc as m5c
        (prof := self.ctx.profile_dir).mkdir(parents=True)
        plugins = {"Flag.esp": m5c.esp([0x01000800], flags=0x200), "Real.esl": m5c.esp([0x01000801]), "Full.esp": m5c.esp([0x01000802]),
                   "Off.esl": m5c.esp([0x01000803])}
        (mod := self.mo2 / "mods" / "Pack").mkdir()
        for name, data in plugins.items(): (mod / name).write_bytes(data)
        (prof / "modlist.txt").write_text("+Pack\n", encoding="utf-8")
        (prof / "plugins.txt").write_text("*Flag.esp\n*Real.esl\n*Full.esp\n", encoding="utf-8")
        self.assertEqual((2, 1), (lambda r: (r["light_active"], r["full_active"]))(modops_audit.audit_esl_compact_candidates(self.ctx)))


if __name__ == "__main__":
    unittest.main()
