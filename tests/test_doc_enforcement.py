"""Executable enforcement for repo docs, ablation-pruned AGENTS.md, and recurring failure modes."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys
import unittest

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

import fixture
import modops_hardware as hw
import modops_models as models
import modops_refocus as refocus

ROOT = fixture.ROOT
AGENTS_BUDGET_BYTES = 320


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _unused_locals(tree: ast.AST) -> list[tuple[str, str, int]]:
    """Return (func_name, var_name, lineno) for simple local assignments never read in a function."""
    dead: list[tuple[str, str, int]] = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        stored: dict[str, int] = {}
        loaded: set[str] = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Name):
                if isinstance(node.ctx, ast.Load):
                    loaded.add(node.id)
                elif isinstance(node.ctx, ast.Store) and not node.id.startswith("_"):
                    stored.setdefault(node.id, node.lineno)
        for name, line in sorted(stored.items(), key=lambda kv: kv[1]):
            if name not in loaded:
                dead.append((fn.name, name, line))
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
        smoke_n = len(json.loads(_read("config/smoke-tier.json"))["entries"])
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
        for t in (2000, 2500, 3000, 3500, 4000):
            self.assertIn(t, pol["staged_targets"])
            self.assertIn(str(t), doc)
        for rel in ("README.md", "docs/SCALE-4000-GUIDE.md", "docs/MODELS.md", "AGENTS.md"):
            for m in re.finditer(r"tier-expand[^\n`]*--promote[^\n`]*", _read(rel)):
                self.assertIn("--size", m.group(0), f"{rel}: {m.group(0)}")

    def test_launcher_service_changelog_and_assets_parity(self):
        readme = _read("README.md")
        prog = _read("tools/launcher/Program.cs")
        svc = _read("tools/launcher/Service.cs")
        ex = json.loads(_read("config/local-settings.example.json"))["_notes"]
        for flag in ("--install-service", "--service"):
            self.assertTrue(flag in readme and flag in prog, flag)
        for key in ("service_autostart", "service.queue"):
            self.assertTrue(key in readme and key in ex, key)
        for tok in ('"request"', '"stop"', '"runner.log"', '"run-"', '".exit"'):
            self.assertIn(tok, svc)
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

    def test_ablation_pruned_root_budget_ci_and_recurring_failure_guards(self):
        agents = ROOT / "AGENTS.md"
        self.assertLessEqual(agents.stat().st_size, AGENTS_BUDGET_BYTES)
        for forbidden in (".pi", ".agents", ".claude", "CLAUDE.md", "GEMINI.md", "SKILL.md", "RULES.md"):
            self.assertFalse((ROOT / forbidden).exists(), forbidden)
        # Recurring ablation failure #1: Nexus click-page install must verify hash in code (not prose)
        modops_src = _read("tools/modops.py")
        self.assertIn("nexus_hash_batch", modops_src)
        self.assertIn("modops-nexus-click", modops_src)
        # Recurring ablation failure #2: develop/** + python -B enforced in CI (removed from AGENTS.md)
        ci = _read(".github/workflows/ci.yml")
        self.assertTrue("develop/**" in ci and "python -B" in ci)
        # Recurring ablation failure #4: dead local variable AST lint catches unused test locals
        bad = ast.parse("def f():\n    extras = [1, 2]\n    return 1\n")
        self.assertEqual([("f", "extras", 2)], _unused_locals(bad))
        self_tree = ast.parse((ROOT / "tests/test_doc_enforcement.py").read_text(encoding="utf-8"))
        self.assertEqual([], _unused_locals(self_tree))


if __name__ == "__main__":
    unittest.main()
