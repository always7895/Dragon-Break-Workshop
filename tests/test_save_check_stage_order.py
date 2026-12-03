"""Regression guard for the documented VERIFY stage order."""
import ast
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "modops_worldqa.py"
_name = lambda n: isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id


def _assert_stage_order(test, source):
    run = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "_run")
    action = [n for n in ast.walk(run) if _name(n) == "run_action_qa"]
    save = [n for n in ast.walk(run) if _name(n) == "run_save_load_check"]
    test.assertEqual((1, 1), (len(action), len(save)), "Expected one action-QA and one save-check invocation")
    test.assertLess(action[0].lineno, save[0].lineno, "The passing path must not have pre-action save/load")
    matches = lambda n, expr: ast.dump(n, include_attributes=False) == ast.dump(
        ast.parse(expr, mode="eval").body, include_attributes=False)
    guards = [n for n in ast.walk(run) if isinstance(n, ast.If)
              and matches(n.test, 'save_check and res["status"] == "PASS"') and any(k is save[0] for k in ast.walk(n))]
    test.assertEqual(1, len(guards), "Save-check must require world PASS")
    early = [n for n in ast.walk(run) if isinstance(n, ast.If)
             and (matches(n.test, 'actions["status"] != "PASS"')
                  or matches(n.test, 'actions["status"] not in ("PASS", "SKIPPED")'))
             and any(isinstance(k, ast.Return) for k in ast.walk(n))]
    test.assertEqual(1, len(early), "Failure must return before save-check")
    test.assertTrue(action[0].lineno < early[0].lineno < guards[0].lineno)


class SaveCheckStageOrder(unittest.TestCase):
    def test_current_and_historical_stage_order(self):
        _assert_stage_order(self, SOURCE.read_text(encoding="utf-8-sig"))
        for rev, label in (("3994f084", "PASS"), ("6a31dffc", "FAIL")):
            with self.subTest(rev=rev, label=label):
                try:
                    source = subprocess.check_output(
                        ["git", "-C", str(ROOT), "show", f"{rev}:tools/modops_worldqa.py"],
                        stderr=subprocess.DEVNULL).decode("utf-8-sig")
                except (OSError, subprocess.CalledProcessError):
                    self.skipTest(f"historical {label} commit unavailable")
                _assert_stage_order(self, source)


if __name__ == "__main__":
    unittest.main()
