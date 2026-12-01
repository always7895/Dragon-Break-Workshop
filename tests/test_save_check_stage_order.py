"""Regression guard for the documented VERIFY stage order.

The historical PASS did not save/load before jump_sprint. A failed action
cannot enter the post-world PASS save-check stage. This test prevents a
false causal diagnosis based on the presence of a save_check receipt.
"""
import ast
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "modops_worldqa.py"


def _name(node):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id


def _run_node(source):
    return next(n for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name == "_run")


def _assert_stage_order(test, source):
    run = _run_node(source)
    action = [n for n in ast.walk(run) if _name(n) == "run_action_qa"]
    save = [n for n in ast.walk(run) if _name(n) == "run_save_load_check"]
    test.assertEqual(len(action), 1, "Expected one action-QA invocation")
    test.assertEqual(len(save), 1, "Expected one save-check invocation")
    test.assertLess(action[0].lineno, save[0].lineno,
                    "The passing path must not have pre-action save/load")

    # Compare AST, not unparse() text (which normalizes quote styles).
    def matches(node, expression):
        return ast.dump(node, include_attributes=False) == ast.dump(
            ast.parse(expression, mode="eval").body, include_attributes=False)

    # Save-check is gated on the completed, independently passing world.
    guards = [n for n in ast.walk(run) if isinstance(n, ast.If)
              and matches(n.test, 'save_check and res["status"] == "PASS"')
              and any(k is save[0] for k in ast.walk(n))]
    test.assertEqual(len(guards), 1, "Save-check must require world PASS")

    # An action-QA failure returns before the later save-check guard.
    early = [n for n in ast.walk(run) if isinstance(n, ast.If)
             and (matches(n.test, 'actions["status"] != "PASS"')
                  # c1/l3 skip the action rows (SKIPPED), which is not a failure
                  or matches(n.test, 'actions["status"] not in ("PASS", "SKIPPED")'))
             and any(isinstance(k, ast.Return) for k in ast.walk(n))]
    test.assertEqual(len(early), 1, "Failure must return before save-check")
    test.assertLess(action[0].lineno, early[0].lineno)
    test.assertLess(early[0].lineno, guards[0].lineno)


class SaveCheckStageOrder(unittest.TestCase):
    def test_current_action_qa_precedes_world_pass_gated_save_load(self):
        _assert_stage_order(self, SOURCE.read_text(encoding="utf-8-sig"))

    def test_historical_passing_commit_has_same_phase_order(self):
        try:
            source = subprocess.check_output(
                ["git", "-C", str(ROOT), "show",
                 "3994f084:tools/modops_worldqa.py"],
                stderr=subprocess.DEVNULL).decode("utf-8-sig")
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("historical PASS commit unavailable")
        _assert_stage_order(self, source)

    def test_first_failing_commit_has_same_phase_order(self):
        try:
            source = subprocess.check_output(
                ["git", "-C", str(ROOT), "show",
                 "6a31dffc:tools/modops_worldqa.py"],
                stderr=subprocess.DEVNULL).decode("utf-8-sig")
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("historical FAIL commit unavailable")
        _assert_stage_order(self, source)


if __name__ == "__main__":
    unittest.main()
