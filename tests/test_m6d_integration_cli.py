from __future__ import annotations
import argparse, contextlib, inspect, io, json, os, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, ModelSettings, modops, po, put, wjson, md, ae, at
import modops_models as models
PI_EVENTS=b'\n'.join((json.dumps(e).encode() for e in ({'type': 'message_end', 'message': {'role': 'user', 'content': [{'type': 'text', 'text': '{"user":true}'}]}}, {'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'thinking', 'thinking': 'hmm'}, {'type': 'text', 'text': '<think>plan</think>\n```json\n{"ok": true}\n```'}]}}, {'type': 'agent_end', 'messages': []})))
def run_main(argv):
    with contextlib.redirect_stdout((buf := io.StringIO())):
        code=modops.main(argv)
    return code, buf.getvalue()

class TempSettings(ModelSettings, unittest.TestCase):
    def doc(self):
        return super().doc()["models"]

    def pi_install(self, launcher=True):
        folder = self.root / "bin"
        md(folder)
        for name in ('pi.cmd', 'pi.ps1', 'other.cmd', 'node.exe'):
            put(folder / name, '"%node%" "%~dp0pi-launcher.js" %*\n' if name == "pi.cmd" else "@echo off\n")
        if launcher:
            put(folder / "pi-launcher.js", "// launcher\n")
        found = {"pi": folder / "pi.cmd", "node": folder / "node.exe"}
        return folder, lambda name: str(found[name]) if name in found else (name if Path(name).is_file() else None)

class PiHarnessTests(TempSettings):
    @unittest.skipUnless(os.name == "nt", "pi.cmd wrappers exist on Windows only")
    def test_pi_wrapper_unwraps_to_node_and_launcher(self):
        folder, find = self.pi_install()
        with po(models, '_find', se=find):
            for wrapper in ('pi.cmd', 'pi.ps1'):
                ae((str(folder / "node.exe"), str(folder / "pi-launcher.js")), models._direct_executable(str(folder / wrapper)))
            self.assertIsNone(models._direct_executable(str(folder / "other.cmd")))
        (folder / "pi-launcher.js").unlink()
        with po(models, '_find', se=find):
            self.assertIsNone(models._direct_executable(str(folder / "pi.cmd")))

    def test_empty_model_flag_is_dropped(self):
        ae((['-p', '@f'], ['-p'], ['--model', 'x']),
            (models._drop_empty_model(['-p', '--model', '{model}', '@f']), models._drop_empty_model(['-p', '--model={model}', '--model', '']),
            models._drop_empty_model(['--model', 'x'])))

    def test_pi_json_stream_skips_user_text_and_strips_think_and_fence(self):
        ae({"ok": True}, models._parse_answer(PI_EVENTS, "harness:pi", mode="pi-json"))
        with self.assertRaises(ValueError):
            models._parse_answer(b'{"type":"message_end","message":{"role":"user","content":[{"type":"text","text":"{}"}]}}', "harness:pi", mode="pi-json")

    @unittest.skipUnless(os.name == "nt", "pi.cmd wrappers exist on Windows only")
    def test_run_pi_harness_executes_node_launcher_directly(self):
        folder, find = self.pi_install()
        calls = []
        def runner(args, **kw):
            calls.append((list(args), kw))
            return {"status": "OK", "stdout": PI_EVENTS, "stderr": b""}
        with po(models, '_find', se=find):
            listing = {"backends": [{"name": "pi", "status": "AVAILABLE", "reason": "", "models": []}], "jobs": {}}
            res = models.run("translate", "hello", backend="harness:pi", settings=self.cfg, listing=listing, runner=runner)
            ae((True, {"ok": True}), (res["ok"], res["answer"]))
            args, kw = calls[0]
            at(
                ([str(folder / "node.exe"), str(folder / "pi-launcher.js"), "-p"]) == (args[:3])
                and (('--model' not in args) and (args[-1].startswith('@') and args[-1].endswith('prompt.txt'))) and ("") == (kw["prompt"])
            )
            models.run("translate", "hello", backend="harness:pi", model="openai/gpt-x:high", settings=self.cfg, listing=listing, runner=runner)
            ae(["--model", "openai/gpt-x:high"], calls[1][0][-3:-1])

class LocalEngineTests(TempSettings):
    def test_reasoning_engine_output_is_extracted(self):
        seen = []
        def post(url, payload=None, headers=None, timeout=None):
            seen.append(url)
            text = '<think>\nweigh it\n</think>\n```json\n{"choice": "yes"}\n```'
            return {"message": {"content": text}} if url.endswith("/api/chat") else {"choices": [{"message": {"content": text}}]}
        for proto, base in (('ollama', 'http://127.0.0.1:11434'), ('openai', 'http://127.0.0.1:8095/v1')):
            entry = {"protocol": proto, "base_url": base, "models": ["m"], "cpu_only": True}
            ae({"choice": "yes"}, models.call_provider(entry, "q", http_post=post))
        ae(["http://127.0.0.1:11434/api/chat", "http://127.0.0.1:8095/v1/chat/completions"], seen)
        for bad in ('no json here', '<think>x</think> plain', '```json\n[1]\n```'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models.call_provider(entry, "q", http_post=lambda *a, **k: {"choices": [{"message": {"content": bad}}]})

class ModelsCliTests(TempSettings):
    def test_other_commands_still_reject_unknown_flags(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            modops.main(["doctor", "--bogus"])
class ModopsWiringTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        wjson(self.base / "catalog.json", {"entries": []})
        self.cli = self.cli_args()
    def test_grow_plan_github_repo_message(self):
        with self.assertRaisesRegex(modops.ModopsError, 'GitHub repo required'):
            modops.grow_plan({"entries": []}, {"entries": [{"name": "Broken", "kind": "github"}]})
    def test_tier_expand_plan_ceiling(self):
        import modops_size
        rep = {'current_tier': 1500, 'safe_auto_max_tier': 3500, 'binding_limit': 'full_plugins', 'full': 120, 'full_cap': 244, 'light': 900, 'light_cap': 3800, 'ref_handles': None, 'ref_handles_cap': 800000, 'hardware_recommended_max_tier': 4000}
        with po(modops_size, 'scale_ceiling_report', rep) as fn:
            code, out = run_main(["tier-expand", "--plan-ceiling", "--json", *self.cli])
            ae((0, 3500), (code, json.loads(out)["safe_auto_max_tier"]))
            code, out = run_main(["tier-expand", "--plan-ceiling", *self.cli])
        at((2) == (fn.call_count) and ("safe auto max 3500 (binding full_plugins)") in (out))
    def test_update_detects_mirror_releases_without_nexus(self):
        import modops_vfs_engine as vfs_ln, modops_sources
        row = {"name": "Mod", "kind": "nexus", "modid": 7, "fileid": 9, "version": "1.0"}
        mirror = {'name': 'Mod', 'source': 'nexus', 'installed': '1.0', 'available': '1.2', 'tag': '1.2', 'entry': row, 'mirror': {'kind': 'direct', 'platform': 'github', 'url': 'https://github.com/a/b/x.7z', 'tag': '1.2'}}
        with po(modops, 'read_catalogue', [row]), po(vfs_ln, 'lean_run'), po(modops, 'detect_updates', []) as nexus, po(modops_sources,
            'check_mirror_updates', [mirror]):
            with contextlib.redirect_stdout((buf := io.StringIO())):
                ae(0, modops.run_update(self.args))
        at(
            (('Mod: 1.0 -> 1.2 via verified non-Nexus mirror github' in buf.getvalue()) and ('1 mod updates' in buf.getvalue()))
            and (1) == (nexus.call_count)
        )
    def test_update_resolves_only_nexus_changes_fresh(self):
        import modops_vfs_engine as vfs_ln, modops_sources
        row = {"name": "Mod", "kind": "nexus", "modid": 7, "version": "1.0"}
        nx = {"name": "Nx", "kind": "nexus", "modid": 8, "version": "1.0"}
        mirror = {'name': 'Mod', 'source': 'github', 'installed': '1.0', 'available': '1.2', 'tag': '1.2', 'entry': row, 'mirror': {'kind': 'github', 'platform': 'github', 'url': 'https://github.com/a/b/releases/download/1.2/x.7z', 'tag': '1.2'}}
        change = {"name": "Nx", "source": "nexus", "installed": "1.0", "available": "1.1", "entry": nx}
        with po(modops, 'read_catalogue', [row, nx]), po(vfs_ln, 'lean_run'), po(modops, 'detect_updates', [change]), po(modops_sources,
            'check_mirror_updates', [mirror]), po(modops_sources, 'resolve_preferred_source', {'kind': 'nexus'}) as rps:
            with contextlib.redirect_stdout((buf := io.StringIO())):
                ae(0, modops.run_update(self.args))
        rps.assert_called_once_with(nx, prefer_fresh=True)
        at(('preferred over Nexus' not in buf.getvalue()) and ('2 mod updates' in buf.getvalue()))
    def test_optimize_latch_exhausted_fails_and_forwards_game_root(self):
        import modops_elevate as el, modops_hardware as hw
        audit = {"schema": "modops.os-optimize.v1", "checks": {}, "summary": {}}
        with po(el, 'is_admin', False), po(el, 'can_elevate', True), po(el, 'elevate_os_optimize', (22, {'status': 'ELEVATION_ALREADY_USED',
            'exit_code': 22})) as eo, po(hw, 'audit_os_optimization', audit):
            code, out = run_main(["optimize", "--elevate", "--os-only", *self.cli])
        at(((1, self.ctx.game)) == ((code, eo.call_args.kwargs["game_root"])) and ("[optimize] elevation ELEVATION_ALREADY_USED") in (out))
    def test_optimize_result_file_checks_every_ancestor(self):
        import modops_elevate as el, modops_hardware as hw
        (d := self.base / 'res/deep').mkdir(parents=True)
        args = argparse.Namespace(no_elevate=True, elevate=False, restore_os=None, apply=False, include_mpo=False, os_only=True, result_file=d / "r.json")
        with po(hw, 'audit_os_optimization', {'checks': {}, 'summary': {}}):
            with po(modops, '_is_link', se=lambda p: Path(p) == self.base / 'res'):
                with self.assertRaisesRegex(modops.ModopsError, "symlink"): modops._run_optimize(args, self.ctx)
            with po(el, 'verify_safe_result_path', False) as safe:
                with self.assertRaisesRegex(modops.ModopsError, "unsafe"): modops._run_optimize(args, self.ctx)
            safe.assert_called_once_with((d / "r.json").absolute())
            modops._run_optimize(args, self.ctx)
        at((d / "r.json").is_file())
    def test_verify_crash_diagnosis_marks_stale_logs(self):
        import modops_audit, modops_loggates, modops_stability
        with po(modops_stability, 'latest_crash', {'log': 'crash-0.log'}), po(modops_loggates, 'diagnose_crash_log', {'status': 'DIAGNOSED',
            'stale': True}) as diag, po(modops_audit, '_last_clean_run', 77.0):
            with contextlib.redirect_stdout((buf := io.StringIO())):
                modops.verify_crash_diagnosis(self.ctx, {}, since=123.0)
                modops.verify_crash_diagnosis(self.ctx, {})
        at(
            ([mock.call("crash-0.log", since=123.0), mock.call("crash-0.log", since=77.0)]) == (diag.call_args_list)
            and (all(line.startswith("[crash-diagnosis] [stale] DIAGNOSED") for line in buf.getvalue().splitlines()))
        )
        src = inspect.getsource(modops.run_one_game_stage)
        self.assertLess(src.index("launch_ts = "), src.index("modops_worldqa.world_qa("))
    def test_verify_crash_diagnosis_hook(self):
        import modops_loggates, modops_stability
        dx = {"status": "DIAGNOSED", "faulting": "skse_plugin", "module": "bad.dll", "plugins": ["X.esp"], "assets": [], "formids": ["0001ABCD"], "hints": [{"code": "SKSE_PLUGIN_DLL"}]}
        report = {}
        with po(modops_stability, 'latest_crash', {'log': 'crash-1.log'}), po(modops_loggates, 'diagnose_crash_log', dx) as diag:
            with contextlib.redirect_stdout((buf := io.StringIO())):
                modops.verify_crash_diagnosis(self.ctx, report)
        diag.assert_called_once_with("crash-1.log", since=None)
        self.assertIs(dx, report["crash_diagnosis"])
        self.assertIn("skse_plugin bad.dll; plugins X.esp; formids 0001ABCD", buf.getvalue())
        with po(modops_stability, 'latest_crash', se=RuntimeError('x')), contextlib.redirect_stdout(io.StringIO()):
            ae("ERROR", modops.verify_crash_diagnosis(self.ctx, report)["status"])
        src = inspect.getsource(modops.run_one_game_stage)
        self.assertLess(src.index("name_crash(ctx, report, world, launch_ts)"), src.index("raise ModopsError(modops_worldqa.crash_message(world))"))
