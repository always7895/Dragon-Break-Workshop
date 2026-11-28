"""P8 V1: vision routing (agy Gemini Flash hidden, then claude-cli), quota-out UNVERIFIED,
hidden-window flag and the 30 s verdict budget."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_models as models  # noqa: E402
import modops_vision as vision  # noqa: E402

CHOICES = {"a": "A", "b": "B"}
LISTING = {"jobs": {"vision": [{"backend": "claude-cli"},
                               {"backend": "agy", "model": "gemini-3.8-flash-medium"}, {"backend": "none"}]},
           "backends": [{"name": "agy", "status": "AVAILABLE"},
                        {"name": "claude-cli", "status": "AVAILABLE"}]}
GOOD = {"ok": True, "answer": {"choice": "a", "confidence": .95, "reason": "ok"}}
QUOTA = {"ok": False, "status": "QUOTA_EXHAUSTED", "error": "QUOTA_EXHAUSTED"}


class VisionRouteTests(unittest.TestCase):
    def setUp(self):
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.img = Path(tmp.name) / "shot.png"
        self.img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 200)

    def judge(self, invoke, **kw):
        return vision.judge(self.img, "q", CHOICES, "a", listing=LISTING, invoke=invoke, **kw)

    def test_claude_first_and_answers(self):
        calls = []
        out = self.judge(lambda b, m, *a: calls.append((b, m)) or GOOD)
        self.assertEqual(["claude-cli"], [b for b, _ in calls])
        self.assertEqual(("PASS", "claude-cli"), (out["status"], out["backend"]))

    def test_claude_quota_falls_to_agy_then_both_out_is_unverified_naming_both(self):
        self.assertEqual("agy", self.judge(lambda b, *a: GOOD if b == "agy" else QUOTA)["backend"])
        vision.reset_tripped_backends()
        out = self.judge(lambda b, *a: QUOTA)
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertIn("claude-cli=", out["reason"])
        self.assertIn("agy=", out["reason"])

    def test_verdict_budget_reserves_time_for_agy_and_stops_when_spent(self):
        seen = {}
        clock = [0.0]
        with mock.patch.object(vision.time, "monotonic", side_effect=lambda: clock[0]):
            def invoke(b, *a):
                seen[b] = vision.VERDICT_BUDGET - clock[0]
                clock[0] += 28  # claude used 28 s of the 30 s budget
                return QUOTA
            out = self.judge(invoke)
        self.assertEqual(["claude-cli"], list(seen))
        self.assertEqual("UNVERIFIED", out["status"])
        self.assertIn("agy=VERDICT_BUDGET_SPENT", out["reason"])

    def test_first_attempt_timeout_leaves_agy_reserve(self):
        got = {}
        with mock.patch.object(vision, "_llm_result",
                               side_effect=lambda b, m, d, mime, p, *, timeout: got.setdefault(b, timeout) and QUOTA):
            vision.judge(self.img, "q", CHOICES, "a", listing=LISTING)
        self.assertAlmostEqual(vision.VERDICT_BUDGET - vision.LATER_RESERVE_S, got["claude-cli"], delta=0.5)  # real clock ticks
        self.assertLessEqual(vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET)

    @unittest.skipUnless(os.name == "nt", "CREATE_NO_WINDOW is Windows only")
    def test_child_is_hidden_so_it_never_takes_foreground(self):
        with mock.patch.object(models.subprocess, "Popen", side_effect=OSError("stop")) as popen:
            models._process([sys.executable, "-c", "pass"], timeout=2)
        self.assertTrue(popen.call_args.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW)

    def test_agy_command_has_no_schema_flag_and_uses_model(self):
        seen = {}
        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), \
             mock.patch.object(models, "_process", side_effect=lambda argv, **k: seen.update(argv=argv, kw=k) or {
                 "status": "OK", "stdout": b'{"response":"{\\"choice\\":\\"a\\",\\"confidence\\":0.9,\\"reason\\":\\"x\\"}"}',
                 "stderr": b"", "code": 0}):
            out = vision._llm_result("agy", "gemini-3.8-flash-high", self.img.read_bytes(), "image/png",
                                     vision._prompt("q", CHOICES), timeout=22)
        self.assertEqual("a", out["answer"]["choice"])
        self.assertNotIn("--json-schema", seen["argv"])
        self.assertEqual(22, seen["kw"]["timeout"])
        self.assertEqual("22s", seen["argv"][seen["argv"].index("--print-timeout") + 1])


if __name__ == "__main__":
    unittest.main()
