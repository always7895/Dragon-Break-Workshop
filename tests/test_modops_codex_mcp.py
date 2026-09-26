import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mo2fixture  # noqa: E402,F401  (puts tools/ on sys.path)

import codex_mcp  # noqa: E402

TOOL = Path(__file__).resolve().parents[1] / "tools" / "codex_mcp.py"
# Stands in for codex.exe: behaves per model as FAKE_CODEX says and logs every argv and prompt to FAKE_CODEX_LOG.
FAKE = r'''
import json, os, sys, time
argv = sys.argv[1:]
model, out = argv[argv.index("-m") + 1], argv[argv.index("-o") + 1]
prompt = sys.stdin.buffer.read().decode("utf-8")
with open(os.environ["FAKE_CODEX_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"argv": argv, "prompt": prompt}) + "\n")
mode = json.loads(os.environ["FAKE_CODEX"]).get(model, "boom")
print(json.dumps({"type": "thread.started", "thread_id": "t"}))
if mode == "quota":
    print(json.dumps({"type": "error", "message": "You\u2019ve hit your usage limit. Upgrade to Pro"}))
    print(json.dumps({"type": "turn.failed", "error": {"message": "You\u2019ve hit your usage limit."}}))
    sys.exit(1)
if mode == "nomodel":
    print(json.dumps({"type": "turn.failed", "error": {"message": "The 'x' model is not supported when using Codex with a ChatGPT account."}}))
    sys.exit(1)
if mode == "boom":
    sys.stderr.write(prompt)  # an echoed diff that mentions quota must not count as Codex running out of it
    print(json.dumps({"type": "turn.failed", "error": {"message": "stream disconnected before completion"}}))
    sys.exit(1)
if mode == "slow":
    time.sleep(3)
print(json.dumps({"type": "error", "message": "Reconnecting... 1/5"}))
with open(out, "w", encoding="utf-8") as fh:
    fh.write("tools/x.py:3 crashes on empty input.\nREVIEW_VERDICT=FINDINGS 1\n")
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}}))
'''


def call(name, args=None):
    answer = codex_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
    result = answer["result"]
    text = result["content"][0]["text"]
    return result.get("isError", False), (text if result.get("isError") else json.loads(text))


class CodexReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        fake = self.tmp / "fake_codex.py"
        fake.write_text(FAKE, encoding="utf-8")
        self.log = self.tmp / "calls.jsonl"
        self.diff = self.tmp / "diff.patch"
        self.diff.write_text("--- a/x\n+++ b/x\n+# handle the usage limit and 429 quota errors\n", encoding="utf-8")
        for patch in (mock.patch.object(codex_mcp, "EVIDENCE", self.tmp / "evidence"),
                      mock.patch.object(codex_mcp, "codex_command", lambda: [sys.executable, "-B", str(fake)]),
                      mock.patch.dict(codex_mcp.JOBS, clear=True),
                      mock.patch.dict(os.environ, {"FAKE_CODEX_LOG": str(self.log)})):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ["CODEX_REVIEW_CHAIN"] = "gpt-6-pro,gpt-6-sol@xhigh"  # two models, to exercise the fallback

    def run_review(self, modes, **args):
        os.environ["FAKE_CODEX"] = json.dumps(modes)
        error, started = call("codex_review_start", {"diff_path": str(self.diff)} | args)
        self.assertFalse(error, started)
        self.assertEqual((started["state"], started["chain"]), ("running", ["gpt-6-pro", "gpt-6-sol@xhigh"]))
        error, result = call("codex_review_result", {"job": started["job"], "wait_seconds": 50})
        self.assertFalse(error, result)
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return result, calls

    def test_pro_first_then_xhigh_only_when_pro_has_no_quota(self):
        result, calls = self.run_review({"gpt-6-pro": "quota", "gpt-6-sol": "ok"})
        self.assertEqual((result["state"], result["model"], result["effort"], result["verdict"]), ("done", "gpt-6-sol", "xhigh", "FINDINGS"))
        self.assertEqual([(a["model"], a["outcome"]) for a in result["attempts"]], [("gpt-6-pro", "out_of_quota"), ("gpt-6-sol", "ok")])
        self.assertEqual(result["usage"], {"input_tokens": 10, "output_tokens": 5})
        pro, sol = (c["argv"] for c in calls)
        self.assertNotIn("model_reasoning_effort", " ".join(pro))
        self.assertIn('model_reasoning_effort="xhigh"', sol)
        for argv in (pro, sol):
            self.assertEqual(argv[argv.index("-s") + 1], "read-only")
            self.assertIn("--ignore-user-config", argv)
        digest, diff = result["diff_sha256"], self.diff.read_bytes().decode("utf-8")
        self.assertEqual(digest, hashlib.sha256(self.diff.read_bytes()).hexdigest())
        self.assertTrue(all(digest in c["prompt"] and diff in c["prompt"] for c in calls))
        self.assertEqual((Path(result["evidence"]) / "prompt.md").read_bytes().decode("utf-8"), calls[0]["prompt"])
        saved = json.loads((Path(result["evidence"]) / "job.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["state"], saved["verdict"]), ("done", "FINDINGS"))

    def test_pro_alone_when_it_has_quota(self):
        result, calls = self.run_review({"gpt-6-pro": "ok"})
        self.assertEqual((result["model"], result.get("effort"), len(calls)), ("gpt-6-pro", None, 1))
        self.assertIn("REVIEW_VERDICT=FINDINGS 1", result["review"])

    def test_model_this_login_cannot_use_falls_back_and_is_not_asked_again(self):
        modes = {"gpt-6-pro": "nomodel", "gpt-6-sol": "ok"}
        result, calls = self.run_review(modes)
        self.assertEqual(([a["outcome"] for a in result["attempts"]], len(calls)), (["model_unavailable", "ok"], 2))
        result, calls = self.run_review(modes)
        self.assertEqual(([a["outcome"] for a in result["attempts"]], len(calls)), (["skipped", "ok"], 3))
        record = self.tmp / "evidence" / "models-unavailable.json"
        seen = json.loads(record.read_text(encoding="utf-8"))
        self.assertIn("not supported", seen["gpt-6-pro"]["error"])
        for change in ({"codex": "an older codex.exe"}, {"at": "2026-09-01T00:00:00+00:00"}, {"at": "garbage"}):
            record.write_text(json.dumps({"gpt-6-pro": seen["gpt-6-pro"] | change}), encoding="utf-8")
            result, _ = self.run_review(modes)
            self.assertEqual(result["attempts"][0]["outcome"], "model_unavailable", change)
        record.write_text("[broken", encoding="utf-8")
        self.assertEqual(self.run_review(modes)[0]["attempts"][0]["outcome"], "model_unavailable")

    def test_other_failures_never_try_the_next_model(self):
        result, calls = self.run_review({"gpt-6-pro": "boom", "gpt-6-sol": "ok"})
        self.assertEqual((result["state"], len(calls), result["attempts"][0]["outcome"]), ("failed", 1, "failed"))
        self.assertNotIn("verdict", result)
        result, calls = self.run_review({"gpt-6-pro": "quota", "gpt-6-sol": "quota"})
        self.assertEqual((result["state"], len(calls)), ("failed", 3))
        self.assertIn("out of quota", result["error"])
        self.assertIn("gpt-6-sol: You’ve hit your usage limit", result["error"])  # carries when to try again

    def test_one_review_at_a_time_and_lost_jobs(self):
        os.environ["FAKE_CODEX"] = json.dumps({"gpt-6-pro": "slow"})
        _, first = call("codex_review_start", {"diff_path": str(self.diff)})
        busy, text = call("codex_review_start", {"diff_path": str(self.diff)})
        self.assertTrue(busy)
        self.assertIn(first["job"], text)
        self.assertEqual(call("codex_review_result", {"job": first["job"], "wait_seconds": 0})[1]["state"], "running")
        self.assertEqual(call("codex_review_result", {"job": first["job"], "wait_seconds": 50})[1]["state"], "done")
        codex_mcp.JOBS.clear()  # a restarted server finds the job only on disk
        self.assertEqual(call("codex_review_result", {"job": first["job"], "wait_seconds": 0})[1]["state"], "done")
        stale = self.tmp / "evidence" / "20260926T000000000Z-0badc0de"
        stale.mkdir(parents=True)
        (stale / "job.json").write_text(json.dumps({"job": stale.name, "state": "running"}), encoding="utf-8")
        self.assertEqual(call("codex_review_result", {"job": stale.name, "wait_seconds": 0})[1]["state"], "lost")

    def test_arguments_and_chain_fail_closed(self):
        empty = self.tmp / "empty.patch"
        empty.write_bytes(b"")
        binary = self.tmp / "binary.patch"
        binary.write_bytes(b"\xff\xfe\x00")
        for name, args in [("codex_review_start", {}), ("codex_review_start", {"diff_path": str(self.tmp / "missing")}),
                           ("codex_review_start", {"diff_path": str(empty)}), ("codex_review_start", {"diff_path": str(binary)}),
                           ("codex_review_start", {"diff_path": str(self.diff), "timeout_minutes": 1}),
                           ("codex_review_start", {"diff_path": str(self.diff), "extra": 1}),
                           ("codex_review_result", {"job": "../x"}), ("codex_review_result", {"job": "20260926T000000000Z-00000000"}),
                           ("codex_review_result", {"job": "20260926T000000000Z-00000000", "wait_seconds": 51}), ("nope", {})]:
            self.assertTrue(call(name, args)[0], (name, args))
        self.assertFalse(self.log.exists())
        with mock.patch.dict(os.environ, {"CODEX_REVIEW_CHAIN": "gpt-6-sol@xhigh, gpt-5.6-sol@max"}):
            self.assertEqual(codex_mcp.review_chain(), [("gpt-6-sol", "xhigh"), ("gpt-5.6-sol", "max")])
        os.environ.pop("CODEX_REVIEW_CHAIN")
        self.assertEqual(codex_mcp.review_chain(), [("gpt-6-astra", "xhigh")])  # the owner's reviewer since 2026-09-27
        for bad in ("gpt-6-pro@pro", "gpt 6", "", "a,b,c,d,e"):
            with mock.patch.dict(os.environ, {"CODEX_REVIEW_CHAIN": bad}):
                self.assertRaises(codex_mcp.ToolError, codex_mcp.review_chain)

    def test_shell_review_waits_for_the_end(self):
        os.environ["FAKE_CODEX"] = json.dumps({"gpt-6-pro": "slow"})
        out = io.BytesIO()
        self.assertEqual(codex_mcp.review_cli(str(self.diff), out), 0)
        result = json.loads(out.getvalue().decode("utf-8"))
        self.assertEqual((result["state"], result["verdict"]), ("done", "FINDINGS"))
        os.environ["FAKE_CODEX"] = json.dumps({"gpt-6-pro": "boom"})
        self.assertEqual(codex_mcp.review_cli(str(self.diff), io.BytesIO()), 1)
        self.assertEqual(codex_mcp.review_cli(str(self.tmp / "missing"), io.BytesIO()), 2)

    def test_stdio_round_trip(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
        stdin = "".join(json.dumps(m) + "\n" for m in lines) + "{broken\n"
        proc = subprocess.run([sys.executable, "-B", str(TOOL)], input=stdin.encode("utf-8"), capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        answers = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines()]
        self.assertEqual([a.get("id") for a in answers], [1, 2, None])
        self.assertEqual({t["name"] for t in answers[1]["result"]["tools"]}, set(codex_mcp.TOOLS))
        self.assertEqual(answers[2]["error"]["code"], -32700)


if __name__ == "__main__":
    unittest.main()
