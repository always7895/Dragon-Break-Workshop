"""Executable enforcement for repo docs, local-settings defaults, CI checks, and AST hygiene."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import fixture
import modops_hardware as hw
import modops_models as models
import modops_refocus as refocus
import modops_size as size

ROOT = fixture.ROOT
AGENTS_BUDGET_BYTES = 320
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _arg_names(args: ast.arguments) -> set[str]:
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names


def _target_names(node: ast.AST) -> list[tuple[str, int]]:
    if isinstance(node, ast.Name):
        return [(node.id, node.lineno)]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [item for elt in node.elts for item in _target_names(elt)]
    if isinstance(node, ast.Starred):
        return _target_names(node.value)
    return []


def _analyze_scope(body_nodes, bound_init: set[str], *, report_dead: bool, fn_name: str = "") -> tuple[set[str], list[tuple[str, str, int]]]:
    """Return (free_reads, dead_locals) for a lexical scope without leaking nested bindings."""
    bound = set(bound_init)
    assigned: dict[str, int] = {}
    loaded: set[str] = set()
    nonlocal_or_global: set[str] = set()
    dead: list[tuple[str, str, int]] = []

    def visit_target(tgt: ast.AST, *, record: bool = True) -> None:
        if isinstance(tgt, ast.Name):
            bound.add(tgt.id)
            if record and not tgt.id.startswith("_"):
                assigned.setdefault(tgt.id, tgt.lineno)
        elif isinstance(tgt, (ast.Tuple, ast.List)):
            for elt in tgt.elts:
                visit_target(elt, record=record)
        elif isinstance(tgt, ast.Starred):
            visit_target(tgt.value, record=record)
        elif isinstance(tgt, ast.Subscript):
            visit(tgt.value)
            visit(tgt.slice)
        elif isinstance(tgt, ast.Attribute):
            visit(tgt.value)

    def visit(node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bound.add(node.name)
            for dec in node.decorator_list:
                visit(dec)
            for d in (*node.args.defaults, *(x for x in node.args.kw_defaults if x is not None)):
                visit(d)
            for ann in (node.returns, *(a.annotation for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs) if a.annotation)):
                if ann is not None:
                    visit(ann)
            child_free, child_dead = _analyze_scope(node.body, _arg_names(node.args), report_dead=True, fn_name=node.name)
            loaded.update(child_free)
            dead.extend(child_dead)
            return
        if isinstance(node, ast.ClassDef):
            bound.add(node.name)
            for expr in (*node.decorator_list, *node.bases, *(k.value for k in node.keywords)):
                visit(expr)
            child_free, child_dead = _analyze_scope(node.body, set(), report_dead=False)
            loaded.update(child_free)
            dead.extend(child_dead)
            return
        if isinstance(node, ast.Lambda):
            for d in (*node.args.defaults, *(x for x in node.args.kw_defaults if x is not None)):
                visit(d)
            child_free, child_dead = _analyze_scope([node.body], _arg_names(node.args), report_dead=False)
            loaded.update(child_free)
            dead.extend(child_dead)
            return
        if isinstance(node, _COMP_NODES):
            comp_bound: set[str] = set()
            comp_loaded: set[str] = set()
            for idx, gen in enumerate(node.generators):
                iter_free, iter_dead = _analyze_scope([gen.iter], comp_bound if idx else set(), report_dead=False)
                (comp_loaded if idx else loaded).update(iter_free)
                dead.extend(iter_dead)
                comp_bound.update(name for name, _ in _target_names(gen.target))
                for cond in gen.ifs:
                    c_free, c_dead = _analyze_scope([cond], comp_bound, report_dead=False)
                    comp_loaded.update(c_free)
                    dead.extend(c_dead)
            elts = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
            e_free, e_dead = _analyze_scope(elts, comp_bound, report_dead=False)
            comp_loaded.update(e_free)
            dead.extend(e_dead)
            loaded.update(comp_loaded - comp_bound)
            return
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            nonlocal_or_global.update(node.names)
            return
        if isinstance(node, ast.Assign):
            visit(node.value)
            for tgt in node.targets:
                visit_target(tgt)
            return
        if isinstance(node, ast.AugAssign):
            visit(node.value)
            if isinstance(node.target, ast.Name):
                loaded.add(node.target.id)
                bound.add(node.target.id)
            else:
                visit_target(node.target, record=False)
            return
        if isinstance(node, ast.AnnAssign):
            if node.annotation:
                visit(node.annotation)
            if node.value:
                visit(node.value)
                visit_target(node.target)
            return
        if isinstance(node, ast.NamedExpr):
            visit(node.value)
            visit_target(node.target, record=False)
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                loaded.add(node.id)
            elif isinstance(node.ctx, ast.Store):
                bound.add(node.id)
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    for stmt in body_nodes:
        visit(stmt)
    if report_dead:
        for name, line in sorted(assigned.items(), key=lambda kv: kv[1]):
            if name not in loaded and name not in nonlocal_or_global:
                dead.append((fn_name, name, line))
    return loaded - (bound - nonlocal_or_global), dead


def _unused_locals(tree: ast.AST) -> list[tuple[str, str, int]]:
    """Return (func_name, var_name, lineno) for lexically dead local assignments."""
    _, dead = _analyze_scope(getattr(tree, "body", [tree]), set(), report_dead=False)
    return dead


class DocEnforcementTests(unittest.TestCase):
    def test_runtime_hardware_smoke_and_focus_parity(self):
        readme = _read("README.md")
        runtime = fixture.modops.RUNTIME
        for rel in ("README.md", "docs/CHANGELOG.md", "tools/qa_coc/README.md"):
            self.assertIn(runtime, _read(rel), rel)
        self.assertEqual(runtime, json.loads(_read("config/first-run-policy.json"))["runtime"])
        rows = re.findall(r"(?m)^\| ([^|]+) \| (\d+) GB \| ([^|]+) \| (\d+) GB \|$", readme)
        self.assertEqual(len(hw.SIZE_LADDER), len(rows))
        for (tier, ram, vram, disk), (lbl, r_s, v_s, d_s) in zip(hw.SIZE_LADDER, rows):
            self.assertEqual((ram, disk), (int(r_s), int(d_s)), lbl)
            if tier:
                self.assertEqual((str(tier), f"{vram} GB"), (lbl.strip(), v_s.strip()))
            else:
                self.assertIn("base list", lbl.lower())
        cat = json.loads(_read("config/modlist-catalog.json"))
        smoke_n = len(size.smoke_names(cat))
        self.assertEqual(0, size.SMOKE)
        self.assertEqual(smoke_n, len(json.loads(_read("config/smoke-tier.json"))["entries"]))
        self.assertIn(f"{smoke_n}-entry base list", readme)
        self.assertIn(f"{smoke_n} 個基本清單", readme)
        self.assertEqual(3, refocus.MAX_TRIES)
        self.assertTrue("three times" in readme and "3 次" in readme)

    def test_models_doc_matches_presets_and_rank(self):
        doc = _read("docs/MODELS.md")
        presets = json.loads(_read("config/model-presets.json"))
        self.assertEqual(["subscription", "local", "http", "paid"], sorted(models._RANK, key=models._RANK.get))
        cap = presets["paid_calls_per_day"]
        self.assertTrue(f"at most {cap} calls a day" in doc and f"每日上限 {cap} 次" in doc)
        first_tr = models.DEFAULT_ORDERS["translate"][0]
        self.assertEqual("claude-cli", first_tr["backend"])
        self.assertIn("opus", first_tr["model"].lower())
        self.assertIn("Claude Opus", doc)
        engines = {row[2] for row in presets["local_engines"]}
        for name in ("Ollama", "LM Studio", "llama.cpp", "vLLM", "Jan"):
            self.assertIn(name, engines)
            self.assertIn(name, doc)
        self.assertTrue(all(isinstance(v, list) and len(v) == 3 and v[2] for v in presets["harnesses_out"].values()))

    def test_scale_guide_matches_tier_policy_and_safe_promote(self):
        doc = _read("docs/SCALE-4000-GUIDE.md")
        pol = json.loads(_read("config/tier-expansion.json"))
        self.assertIn(f"{max(pol['verified_tiers']):,}", doc)
        self.assertIn(str(pol["max_tier_step"]), doc)
        for t in pol["staged_targets"]:
            self.assertIn(str(t), doc)
        for rel in ("README.md", "docs/SCALE-4000-GUIDE.md", "docs/MODELS.md", "AGENTS.md"):
            for m in re.finditer(r"tier-expand[^\n`]*--promote[^\n`]*", _read(rel)):
                self.assertIn("--size", m.group(0), f"{rel}: {m.group(0)}")

    def test_launcher_service_local_settings_changelog_and_assets_parity(self):
        readme = _read("README.md")
        prog = _read("tools/launcher/Program.cs")
        svc = _read("tools/launcher/Service.cs")
        ex_doc = json.loads(_read("config/local-settings.example.json"))
        notes = ex_doc["_notes"]
        for flag in ("--install-service", "--service"):
            self.assertTrue(flag in readme and flag in prog, flag)
        for tok in ('"request"', '"stop"', '"runner.log"', '"run-"', '".exit"'):
            self.assertIn(tok, svc)
        self.assertEqual({"profile": "ModOps-Main", "wait_seconds": 900}, ex_doc["service"])
        self.assertTrue('Profile = "ModOps-Main"' in svc and "WaitSeconds = 900" in svc)
        self.assertTrue("DueSeconds = 300" in svc and "five minutes" in readme and "5 分鐘" in readme)
        su = _read("tools/modops_selfupdate.py")
        self.assertTrue("def defender_hit(" in su and "Windows Defender" in readme)
        self.assertTrue("def starts(" in su and "def undo(" in su and "trial-launch" in readme)
        self.assertIn("ModOps-Backups", notes["backup_dir"])
        self.assertIn("ModOps-Tools", notes["tools_dir"])
        self.assertIn("downloads", notes["downloads_dir"])
        self.assertIn(fixture.modops.DOWNLOAD_CACHE_NAME, notes["download_cache_dir"])
        self.assertIn("off", fixture.modops.CACHE_DISABLED)
        self.assertIn("Skyrim Special Edition", notes["ini_dir"])
        self.assertIn("DragonBreak\\runner", notes["service.queue"])
        self.assertIn("true (default)", notes["service_autostart"])
        cap = json.loads(_read("config/model-presets.json"))["paid_calls_per_day"]
        self.assertIn(f"Default {cap}", notes["models.paid_calls_per_day"])
        for job in models.DEFAULT_ORDERS:
            self.assertIn(job, notes["models.jobs"], job)
        self.assertTrue((ROOT / "uninstall.cmd").is_file() and "uninstall.cmd" in readme)
        changelog = _read("docs/CHANGELOG.md")
        self.assertRegex(changelog, r"(?m)^## \d+\.\d+\.\d+\b")
        ui = _read("tools/launcher/UI.cs")
        self.assertTrue("Add a mod" in changelog and '"Add a mod"' in ui)
        self.assertTrue((ROOT / "tools/qa_coc/build.ps1").is_file())
        for rel in ("README.md", "LICENSE-THIRD-PARTY.md", "docs/CHANGELOG.md", "docs/MODELS.md",
                    "docs/SCALE-4000-GUIDE.md", "tools/qa_coc/README.md"):
            text = _read(rel)
            targets = re.findall(r"(?:!?\[[^\]]*\]\(|src=\")([^)#\"]+)", text)
            for tgt in targets:
                if tgt.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (ROOT / rel).parent.joinpath(tgt).resolve()
                self.assertTrue(resolved.is_file() and resolved.stat().st_size > 0, f"{rel} -> {tgt}")

    def test_ci_workflow_steps_agent_budget_and_ast_unused_locals(self):
        agents = _read("AGENTS.md")
        self.assertLessEqual((ROOT / "AGENTS.md").stat().st_size, AGENTS_BUDGET_BYTES)
        self.assertIn("hash-verified", agents)
        for forbidden in (".pi", "GEMINI.md", "SKILL.md", "RULES.md"):
            self.assertFalse((ROOT / forbidden).exists(), forbidden)
        ci = _read(".github/workflows/ci.yml")
        push_branches = re.search(r"(?m)^\s*branches:\s*\[([^\]]+)\]", ci)
        self.assertIsNotNone(push_branches)
        self.assertIn("develop/**", push_branches.group(1))
        self.assertIn("main", push_branches.group(1))
        for step in ("python -B -m py_compile", "PYTHONDONTWRITEBYTECODE='1'", "run_parallel.py", "Invoke-Expression"):
            self.assertIn(step, ci, step)
        # CE-LIVE-8 lexical scope & comprehension accuracy tests
        self.assertEqual([("outer", "x", 2)], _unused_locals(ast.parse("def outer():\n    x = 123\n    def inner(x): return x\n    return inner(1)\n")))
        self.assertEqual([], _unused_locals(ast.parse("def outer():\n    x = 123\n    def inner(): return x\n    return inner()\n")))
        self.assertEqual([], _unused_locals(ast.parse("def comp():\n    return [1 for item in range(3)]\n")))
        self.assertEqual([], _unused_locals(ast.parse("def aug():\n    x = 1\n    x += 2\n    return x\n")))
        self.assertEqual([], _unused_locals(ast.parse("def sub():\n    new = {}\n    new[(h := next((idx for idx in range(3))))] = h\n    return new\n")))
        self.assertEqual([("f", "extras", 2)], _unused_locals(ast.parse("def f():\n    extras = [1, 2]\n    return 1\n")))
        self_tree = ast.parse((ROOT / "tests/test_doc_enforcement.py").read_text(encoding="utf-8"))
        self.assertEqual([], _unused_locals(self_tree))
        tool_dead = {
            p.name: hits
            for p in sorted((ROOT / "tools").glob("*.py"))
            if (hits := _unused_locals(ast.parse(p.read_text(encoding="utf-8-sig"))))
        }
        self.assertEqual({}, tool_dead)


class NexusHashBehaviorTests(fixture.FakeMO2, unittest.TestCase):
    def test_resolve_nexus_rejects_unverified_archive_and_writes_click_page(self):
        row = self.entry("VerifyHashMod", kind="nexus", modid=9201, fileid=9202, archive="verify-hash.zip", plugins=["VH.esp"])
        (self.ctx.downloads / "verify-hash.zip").write_bytes(b"tampered-bytes")
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}), \
             mock.patch.object(fixture.modops, "nexus_hash_batch", return_value={}):
            with self.assertRaises(fixture.modops.ModopsError):
                fixture.modops.resolve_nexus(self.ctx, [row], wait_seconds=0, write_page=True)
        self.assertEqual({}, self.ctx.verified_nexus_md5)
        self.assertTrue((self.ctx.downloads / "modops-nexus-click.html").is_file())


if __name__ == "__main__":
    unittest.main()
