"""P8 V1: vision routing (agy Gemini Flash hidden, then claude-cli), quota-out UNVERIFIED."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fixture  # noqa: F401  a quiet PC
import modops_models as models  # noqa: E402
import modops_vision as vision  # noqa: E402

CHOICES = {"a": "A", "b": "B"}
LISTING = {"jobs": {"vision": [{"backend": "claude-cli"},
                               {"backend": "agy", "model": "gemini-3.8-flash-medium"}, {"backend": "none"}]},
           "backends": [{"name": "agy", "status": "AVAILABLE"}, {"name": "claude-cli", "status": "AVAILABLE"}]}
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

    def judge(self, invoke, listing=LISTING, **kw):
        return vision.judge(self.img, "q", CHOICES, "a", listing=listing, invoke=invoke, **kw)

    def test_an_answer_out_of_form_is_asked_for_once_more(self):
        good, bad = {"ok": True, "answer": {"choice": "a", "confidence": 0.95, "reason": "ok"}}, {"ok": True, "answer": {"choice": "maybe"}}
        for answers, status, asked in (([bad, good], "PASS", 2), ([bad, bad, good], "UNVERIFIED", 2)):
            calls = []
            res = vision.judge(self.img, "q", CHOICES, "a", listing={"backends": [{"name": "claude-cli", "status": "AVAILABLE"}], "jobs": {"vision": [{"backend": "claude-cli"}]}}, invoke=lambda *a: calls.append(a) or answers[len(calls) - 1])
            self.assertEqual((status, asked), (res["status"], len(calls)), res)
    def test_routing_order_and_quota_fallback(self):
        calls = []
        out = self.judge(lambda b, m, *a: calls.append((b, m)) or GOOD)
        self.assertEqual((["claude-cli"], "PASS", "claude-cli"), ([b for b, _ in calls], out["status"], out["backend"]))
        out2 = self.judge(lambda b, *a: GOOD, listing={"backends": LISTING["backends"]})
        self.assertEqual(("PASS", "claude-cli"), (out2["status"], out2["backend"]))
        self.assertEqual("agy", self.judge(lambda b, *a: GOOD if b == "agy" else QUOTA)["backend"])
        vision.reset_tripped_backends()
        out3 = self.judge(lambda b, *a: QUOTA)
        self.assertEqual("UNVERIFIED", out3["status"])
        self.assertTrue("claude-cli=" in out3["reason"] and "agy=" in out3["reason"])

    def test_verdict_budget_and_reserves(self):
        seen, clock = {}, [0.0]
        with mock.patch.object(vision.time, "monotonic", side_effect=lambda: clock[0]):
            out = self.judge(lambda b, *a: (seen.__setitem__(b, vision.VERDICT_BUDGET - clock[0]),
                                            clock.__setitem__(0, clock[0] + vision.VERDICT_BUDGET - 2), QUOTA)[2])
        self.assertEqual((["claude-cli"], "UNVERIFIED"), (list(seen), out["status"]))
        self.assertIn("agy=VERDICT_BUDGET_SPENT", out["reason"])
        def probe(listing=LISTING, clock_val=None):
            vision.reset_tripped_backends()
            got = {}
            def fake(b, m, d, mime, p, *, timeout):
                got[b] = timeout
                if clock_val is not None:
                    clock_val[0] += timeout
                return QUOTA
            ctx = [mock.patch.object(vision, "_llm_result", side_effect=fake)]
            if clock_val is not None:
                ctx.append(mock.patch.object(vision.time, "monotonic", side_effect=lambda: clock_val[0]))
            with ctx[0]:
                if len(ctx) > 1:
                    with ctx[1]:
                        vision.judge(self.img, "q", CHOICES, "a", listing=listing)
                else:
                    vision.judge(self.img, "q", CHOICES, "a", listing=listing)
            return got
        got = probe()
        self.assertAlmostEqual(min(vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET - vision.LATER_RESERVE_S), got["claude-cli"], delta=0.5)
        self.assertLessEqual(vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET)
        got2 = probe(clock_val=[0.0])
        self.assertAlmostEqual(35, got2["claude-cli"], delta=0.01)
        self.assertAlmostEqual(15, got2["agy"], delta=0.01)
        got3 = probe(listing={"jobs": {"vision": [{"backend": "claude-cli"}, {"backend": "agy"}, {"backend": "none"}]},
                              "backends": [{"name": "claude-cli", "status": "AVAILABLE"}, {"name": "agy", "status": "UNAVAILABLE"}]})
        self.assertAlmostEqual(vision.MODEL_TIMEOUT, got3["claude-cli"], delta=0.5)

    @unittest.skipUnless(os.name == "nt", "CREATE_NO_WINDOW is Windows only")
    def test_child_is_hidden_so_it_never_takes_foreground(self):
        with mock.patch.object(models.subprocess, "Popen", side_effect=OSError("stop")) as popen:
            models._process([sys.executable, "-c", "pass"], timeout=2)
        self.assertTrue(popen.call_args.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW)

    def test_agy_command_default_model_and_queue_wait(self):
        seen = {}
        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), \
             mock.patch.object(models, "_process", side_effect=lambda argv, **k: seen.update(argv=argv, kw=k) or {
                 "status": "OK", "stdout": b'{"response":"{\\"choice\\":\\"a\\",\\"confidence\\":0.9,\\"reason\\":\\"x\\"}"}',
                 "stderr": b"", "code": 0}):
            out = vision._llm_result("agy", "gemini-3.8-flash-high", self.img.read_bytes(), "image/png",
                                     vision._prompt("q", CHOICES), timeout=22)
        self.assertEqual("a", out["answer"]["choice"])
        self.assertNotIn("--json-schema", seen["argv"])
        self.assertAlmostEqual(22, seen["kw"]["timeout"], delta=0.5)
        self.assertEqual("22s", seen["argv"][seen["argv"].index("--print-timeout") + 1])
        seen_m = []
        self.judge(lambda b, m, *a: seen_m.append(m) or GOOD,
                   listing={"jobs": {"vision": [{"backend": "agy"}]}, "backends": [{"name": "agy", "status": "AVAILABLE"}]})
        self.assertEqual(["gemini-4-hydrogen-medium"], seen_m)
        held = [vision._AGY_SEMAPHORE.acquire() for _ in range(6)]
        self.addCleanup(lambda: [vision._AGY_SEMAPHORE.release() for _ in held])
        with mock.patch.object(vision, "_stable_native_executable", return_value="agy.exe"), \
             mock.patch.object(models, "_process") as proc:
            out2 = vision._llm_result("agy", "gemini-3.8-flash-medium", self.img.read_bytes(), "image/png",
                                      vision._prompt("q", CHOICES), timeout=0.2)
        self.assertEqual("AGY_BUSY", out2["error"])
        proc.assert_not_called()
