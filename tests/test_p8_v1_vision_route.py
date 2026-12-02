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

    def test_listing_without_jobs_uses_the_default_order(self):
        listing = {"backends": LISTING["backends"]}
        out = vision.judge(self.img, "q", CHOICES, "a", listing=listing, invoke=lambda b, *a: GOOD)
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
        self.assertAlmostEqual(22, seen["kw"]["timeout"], delta=0.5)  # minus the (near zero) queue wait
        self.assertEqual("22s", seen["argv"][seen["argv"].index("--print-timeout") + 1])

    def test_claude_full_slot_still_leaves_agy_at_least_13s(self):
        clock, got = [0.0], {}

        def fake(b, m, d, mime, p, *, timeout):
            got[b] = timeout
            clock[0] += timeout  # each attempt burns its whole slot
            return QUOTA
        with mock.patch.object(vision.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(vision, "_llm_result", side_effect=fake):
            vision.judge(self.img, "q", CHOICES, "a", listing=LISTING)
        self.assertAlmostEqual(14, got["claude-cli"], delta=0.01)
        self.assertGreaterEqual(got["agy"], 13)

    def test_unavailable_later_backend_takes_no_reserve(self):
        listing = {"jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "agy"}, {"backend": "none"}]},
                   "backends": [{"name": "claude-cli", "status": "AVAILABLE"},
                                {"name": "agy", "status": "UNAVAILABLE"}]}
        got = {}
        with mock.patch.object(vision, "_llm_result",
                               side_effect=lambda b, m, d, mime, p, *, timeout: got.setdefault(b, timeout) and QUOTA):
            vision.judge(self.img, "q", CHOICES, "a", listing=listing)
        self.assertAlmostEqual(vision.MODEL_TIMEOUT, got["claude-cli"], delta=0.5)

    def test_agy_without_model_uses_vision_flash_medium(self):
        listing = {"jobs": {"vision": [{"backend": "agy"}]}, "backends": [{"name": "agy", "status": "AVAILABLE"}]}
        seen = []
        vision.judge(self.img, "q", CHOICES, "a", listing=listing,
                     invoke=lambda b, m, *a: seen.append(m) or GOOD)
        self.assertEqual(["gemini-4-hydrogen-medium"], seen)

    def test_agy_queue_wait_is_bounded_by_its_timeout(self):
        held = [vision._AGY_SEMAPHORE.acquire() for _ in range(4)]  # saturate the 4-slot pool
        self.addCleanup(lambda: [vision._AGY_SEMAPHORE.release() for _ in held])
        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), \
             mock.patch.object(models, "_process") as proc:
            out = vision._llm_result("agy", "gemini-3.8-flash-medium", self.img.read_bytes(), "image/png",
                                     vision._prompt("q", CHOICES), timeout=0.2)
        self.assertEqual("AGY_BUSY", out["error"])
        proc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
