import base64
import hashlib
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mo2fixture  # noqa: E402,F401  (puts tools/ on sys.path)

import chatgpt_review  # noqa: E402

# Stands in for chatgpt-web-mcp: newline JSON-RPC, tier selection and send per FAKE_CHATGPT, tool calls logged to FAKE_CHATGPT_LOG.
FAKE = r'''
import json, os, sys
mode = json.loads(os.environ["FAKE_CHATGPT"])
log = open(os.environ["FAKE_CHATGPT_LOG"], "a", encoding="utf-8")
def reply(mid, result): sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}) + "\n"); sys.stdout.flush()
def text(value, err=False): return {"isError": err, "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
sys.stdout.write("not json: server banner\n"); sys.stdout.flush()
for raw in sys.stdin:
    msg = json.loads(raw)
    if "id" not in msg: continue
    if msg["method"] == "initialize":
        log.write(json.dumps({"tool": "<env>", "args": {k: v for k, v in os.environ.items() if k.startswith("CHATGPT_WEB_")}}) + "\n")
        reply(msg["id"], {"protocolVersion": "2025-06-18", "capabilities": {}}); continue
    name, args = msg["params"]["name"], msg["params"]["arguments"]
    log.write(json.dumps({"tool": name, "args": args}, ensure_ascii=False) + "\n"); log.flush()
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}) + "\n")
    if name == "chatgpt_select_answer_tier":
        err = mode["select"].get(args["answerTier"])
        reply(msg["id"], text(err, True) if err else text({"selected": args["answerTier"]}))
    elif name == "chatgpt_send_message":
        reply(msg["id"], text({"sent": mode.get("sent", True), "conversationId": None}))
'''
CLEAN = "No issues.\nREVIEW_VERDICT=NO_ACTIONABLE_FINDINGS"
NO_PRO = {"error": "能力档位没有切换到 Pro，因此未发送提示词。", "details": {"observed": {"current": "极高", "now": 3, "max": 3}}}
URL = "https://chatgpt.com/c/6ab7f8f8-b390-83ee-bdf0"


def page(answer=CLEAN, url=URL, mine=True, stop=False, delay=0, verdict_line=None):
    """A read of the review page as PAGE_JS reports it."""
    lines = [line for line in answer.splitlines() if line.strip()]
    return {"url": url, "mine": mine, "answer": answer if mine else "", "stop": stop, "delay": delay,
            "verdict_line": verdict_line if verdict_line is not None else (lines[-1] if lines and mine else None)}


class ChatgptReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        (self.tmp / "srv" / "src").mkdir(parents=True)
        self.fake = self.tmp / "srv" / "src" / "fake_server.py"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.log = self.tmp / "calls.jsonl"
        self.diff = self.tmp / "diff.patch"
        self.diff.write_bytes(b"--- a/x\n+++ b/x\n+print('hi')\n")
        self.real_ensure = chatgpt_review.ensure_browser
        self.real_server_command = chatgpt_review.server_command
        self.home = self.tmp / "review-home"
        (self.home / "chrome-profile" / "Default").mkdir(parents=True)
        for patch in (mock.patch.object(chatgpt_review, "EVIDENCE", self.tmp / "evidence"),
                      mock.patch.object(chatgpt_review, "HOME", self.home),
                      mock.patch.object(chatgpt_review, "ensure_browser", lambda: 5883),
                      mock.patch.object(chatgpt_review, "server_command", lambda: [sys.executable, "-B", str(self.fake)]),
                      mock.patch.dict(os.environ, {"FAKE_CHATGPT_LOG": str(self.log)})):
            patch.start()
            self.addCleanup(patch.stop)

    def run_review(self, pages, select=None, timeout_min=120, **mode):
        os.environ["FAKE_CHATGPT"] = json.dumps({"select": select or {}} | mode)
        reads = []

        def reader(left):
            p = dict(pages[min(len(reads), len(pages) - 1)])
            reads.append(left)
            time.sleep(p.pop("delay"))
            return p

        summary = chatgpt_review.review(self.diff, out=io.BytesIO(), poll_s=0, timeout_min=timeout_min, reader=reader)
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []
        if self.log.exists():
            self.log.unlink()
        shutil.rmtree(self.tmp / "evidence", ignore_errors=True)
        self.server_env = next((c["args"] for c in calls if c["tool"] == "<env>"), None)
        self.reads = reads
        return summary, [c for c in calls if c["tool"] != "<env>"]

    def sends(self, calls):
        return [c["args"] for c in calls if c["tool"] == "chatgpt_send_message"]

    def test_pro_one_prompt_then_reads_until_the_verdict_is_final_and_stable(self):
        summary, calls = self.run_review([page("Thinking", stop=True, verdict_line=""), page("No issues.", stop=True), page(), page()])
        self.assertEqual((summary["tier"], summary["verdict"], summary["conversation"]), ("Pro", "NO_ACTIONABLE_FINDINGS", "6ab7f8f8-b390-83ee-bdf0"))
        self.assertEqual([c["tool"] for c in calls], ["chatgpt_select_answer_tier", "chatgpt_send_message"])
        (send,) = self.sends(calls)
        self.assertEqual((send["answerTier"], send["newChat"], send["wait"]), ("Pro", True, False))
        self.assertIn(self.diff.read_text(encoding="utf-8"), send["prompt"])
        self.assertIn(summary["token"], send["prompt"][:400])  # the token sits where PAGE_JS looks for it (first 4000 chars)

    def test_the_server_runs_on_its_own_profile_and_state(self):
        # 2026-09-26: another project's review drove the same chatgpt-web-mcp page and both kept failing
        self.run_review([page(), page()])
        env = self.server_env
        for key in ("CHATGPT_WEB_PROFILE", "CHATGPT_WEB_BROWSER_STATE", "CHATGPT_WEB_RUNTIME_STATE", "CHATGPT_WEB_OPERATION_LOCK",
                    "CHATGPT_WEB_NETWORK_LOG", "CHATGPT_WEB_CONTEXT_ARCHIVE_DIR"):
            self.assertTrue(Path(env[key]).is_absolute() and Path(env[key]).is_relative_to(self.home.resolve()), key)
        self.assertEqual((env["CHATGPT_WEB_PROBE_ENABLED"], env["CHATGPT_WEB_LANE"]), ("false", ""))
        self.assertNotIn("CHATGPT_WEB_SHARED_BREAKER", env)  # one account: a rate limit anywhere stops this driver too
        shutil.rmtree(self.home / "chrome-profile")
        summary, calls = self.run_review([page()])
        self.assertEqual((summary["verdict"], calls), (None, []))
        self.assertIn("profile is missing", summary["error"])

    def test_a_relative_home_is_resolved_once(self):
        # Pro review 3 finding 6: a relative CHATGPT_REVIEW_HOME meant different directories to the driver and the server
        cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            env = chatgpt_review.isolated_env(Path("review-home"))
        finally:
            os.chdir(cwd)
        self.assertEqual(Path(env["CHATGPT_WEB_PROFILE"]), (self.tmp / "review-home" / "chrome-profile").resolve())

    def test_extra_high_only_when_the_page_offers_no_pro(self):
        summary, calls = self.run_review([page(), page()], select={"Pro": NO_PRO})
        self.assertEqual(summary["tier"], "极高")
        self.assertEqual([s["answerTier"] for s in self.sends(calls)], ["极高"])

    def test_any_other_selection_failure_sends_nothing(self):
        # Pro review 1 finding 3 and review 2 finding 3: a timeout, or diagnostics quoting the refusal, prove nothing
        for err in ({"error": "browser selector timed out"}, NO_PRO | {"details": {"observed": {"now": 2, "max": 4}}},
                    {"error": "browser selector timed out; expected failure text: 没有切换到 Pro", "details": {"observed": {"now": 3, "max": 3}}},
                    NO_PRO | {"details": {"observed": {"current": "Pro", "now": 4, "max": 4}}}):
            summary, calls = self.run_review([page()], select={"Pro": err})
            self.assertEqual((summary["verdict"], self.sends(calls)), (None, []), err)
            self.assertIn("nothing was sent", summary["error"])
        summary, calls = self.run_review([page()], select={"Pro": NO_PRO, "极高": {"error": "gone"}})
        self.assertEqual((self.sends(calls), summary["verdict"]), ([], None))

    def test_never_a_second_prompt_whatever_the_answer_says(self):
        # Pro review 1 finding 2: a short real finding that mentions a limit was taken for a Pro quota notice
        short = "HIGH x.py:87: The timeout limit is not enforced. Try again.\nREVIEW_VERDICT=FINDINGS 1"
        summary, calls = self.run_review([page(short), page(short)])
        self.assertEqual((summary["verdict"], len(self.sends(calls))), ("FINDINGS 1", 1))

    def test_only_a_well_formed_verdict_line_counts(self):
        v = chatgpt_review.page_verdict
        self.assertEqual(v(page()), "NO_ACTIONABLE_FINDINGS")
        self.assertEqual(v(page("x\nREVIEW_VERDICT=FINDINGS 3")), "FINDINGS 3")
        for bad in (page(stop=True), page(mine=False), page(verdict_line="REVIEW_VERDICT=FINDINGS 0"),
                    page(verdict_line="REVIEW_VERDICT=FINDINGS"), page(verdict_line='"REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS"'),
                    page(verdict_line="REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS trailing"), page(verdict_line="")):
            self.assertIsNone(v(bad), bad)

    def test_bad_timeouts_send_nothing(self):
        # Pro review 4 finding 8: nan or inf removed every deadline
        for bad in (float("nan"), float("inf"), 0, -1):
            self.assertRaises(chatgpt_review.ReviewError, chatgpt_review.review, self.diff, timeout_min=bad, out=io.BytesIO())
        self.assertEqual(chatgpt_review.main(["review", str(self.diff), "--timeout-min", "nan"]), 2)
        self.assertFalse(self.log.exists())

    def test_only_this_attempts_chat_is_accepted(self):
        # Pro review 3 finding 2: an old review of the same diff, or someone else's question, was accepted
        summary, _ = self.run_review([page(mine=False)], timeout_min=1 / 60)
        self.assertEqual(summary["verdict"], None)
        self.assertIn("never showed up", summary["error"])
        summary, _ = self.run_review([page(), page(url="https://chatgpt.com/c/another")])
        self.assertIn("no longer shows this attempt's chat", summary["error"])
        summary, _ = self.run_review([page(), page(mine=False)])
        self.assertIn("no longer shows this attempt's chat", summary["error"])

    def test_the_submission_grace_bounds_every_read(self):
        # Pro review 3 finding 5: a confirmation after the grace period was still accepted
        with mock.patch.object(chatgpt_review, "SUBMIT_GRACE_S", 0.3):
            summary, _ = self.run_review([page(delay=0.5), page()])
        self.assertEqual(summary["verdict"], None)
        self.assertIn("never showed up", summary["error"])
        self.assertTrue(all(left <= 0.3 + 1e-6 for left in self.reads), self.reads)  # Windows clock granularity

    def test_only_a_finished_answer_is_accepted(self):
        # Pro review 2 finding 2: two equal reads of a stalled answer were taken as the end
        stalled = page(stop=True)
        final = "Correction: HIGH x.py:1: A defect remains.\nREVIEW_VERDICT=FINDINGS 1"
        summary, _ = self.run_review([stalled, stalled, page(final), page(final)])
        self.assertEqual(summary["verdict"], "FINDINGS 1")

    def test_an_answer_read_after_the_deadline_is_not_accepted(self):
        # Pro review 2 finding 4
        summary, _ = self.run_review([page(), page(delay=2)], timeout_min=1 / 60)
        self.assertEqual(summary["verdict"], None)

    def test_an_unsent_prompt_is_reported(self):
        summary, calls = self.run_review([page()], sent=False)
        self.assertEqual((summary["verdict"], len(self.sends(calls))), (None, 1))
        self.assertIn("not confirmed as sent", summary["error"])

    def test_only_the_two_review_tools_can_be_called(self):
        client = chatgpt_review.McpClient.__new__(chatgpt_review.McpClient)
        for name in ("chatgpt_probe_pro_identity", "chatgpt_route_new_chat", "chatgpt_close_browser", "chatgpt_submit_prompt",
                     "chatgpt_get_latest_response"):
            self.assertRaises(chatgpt_review.ReviewError, client.call, name, {}, 1)

    def test_bad_diffs_send_nothing(self):
        for data in (b"", b"\xff\xfe", b"x" * (chatgpt_review.MAX_DIFF + 1)):
            self.diff.write_bytes(data)
            self.assertRaises(chatgpt_review.ReviewError, chatgpt_review.review, self.diff, out=io.BytesIO())
        self.assertRaises(chatgpt_review.ReviewError, chatgpt_review.read_diff, self.tmp)  # not a regular file
        big = self.tmp / "big.patch"
        with big.open("wb") as fh:  # review 1 finding 9: only MAX_DIFF + 1 bytes are read
            fh.truncate(1 << 30)
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("unbounded read")):
            self.assertRaises(chatgpt_review.ReviewError, chatgpt_review.read_diff, big)
        self.assertFalse(self.log.exists())
        self.assertEqual(chatgpt_review.main(["review", str(self.tmp / "missing.patch")]), 2)

    def test_relative_server_override_is_resolved(self):
        # review 1 finding 8; review 2 finding 6: call the real implementation, not the setUp stand-in
        cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            with mock.patch.object(chatgpt_review, "ENTRY", "srv/src/fake_server.py"), \
                    mock.patch.object(chatgpt_review.shutil, "which", lambda name: sys.executable):
                argv = self.real_server_command()
        finally:
            os.chdir(cwd)
        self.assertEqual(argv[-1], str(self.fake.resolve()))

    def test_the_review_browser_is_reused_only_when_it_is_ours(self):
        # 2026-09-27: started from an elevated shell, Chrome relaunched itself de-elevated and chatgpt-web-mcp gave up;
        # Pro review 3 finding 3: any HTTP 200 on the recorded port was taken for the review browser
        ensure = self.real_ensure
        (self.home / "browser-state.json").write_text(json.dumps({"port": 1111}), encoding="utf-8")
        launched = []
        ours = lambda port, profile: port == 1111  # noqa: E731
        self.assertEqual(ensure(self.home, launch=launched.append, owns=ours, running=lambda p: []), 1111)
        self.assertEqual(ensure(self.home, launch=launched.append, owns=lambda port, profile: port == 2222, running=lambda p: [2222]), 2222)
        self.assertEqual(json.loads((self.home / "browser-state.json").read_text(encoding="utf-8"))["port"], 2222)
        self.assertEqual(launched, [])  # our running Chrome is reused, never started twice
        self.assertRaises(chatgpt_review.ReviewError, ensure, self.home, 1, launched.append, lambda port, profile: False,
                          lambda p: [3333])  # ours is running without a usable port: no second start
        # Astra review 2026-09-27: a Chrome on the profile without any debugging port was taken for no Chrome at all.
        # The real discovery parses the process list: ours without a port, a renderer of ours, and a foreign Chrome.
        profile = self.home.resolve() / "chrome-profile"
        listing = "\n".join([subprocess.list2cmdline(["chrome.exe", f"--user-data-dir={profile}", "--new-window"]),
                              subprocess.list2cmdline(["chrome.exe", "--type=renderer", f"--user-data-dir={profile}", "--remote-debugging-port=9"]),
                              subprocess.list2cmdline(["chrome.exe", f"--user-data-dir={profile} other", "--remote-debugging-port=4444"])])
        with mock.patch.object(chatgpt_review.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, listing, "")):
            self.assertEqual(chatgpt_review.running_profile_ports(profile), [None])
            self.assertRaises(chatgpt_review.ReviewError, ensure, self.home, 1, launched.append, lambda port, profile: False)
        self.assertEqual(launched, [])  # refused before any launch
        alive = set()

        def launch(argv):
            launched.append(argv)
            alive.add(int(next(a for a in argv if a.startswith("--remote-debugging-port=")).split("=")[1]))

        with mock.patch.object(chatgpt_review, "chrome_path", lambda: Path("chrome.exe")):
            port = ensure(self.home, launch=launch, owns=lambda p, profile: p in alive, running=lambda p: [])
            self.assertIn(f"--user-data-dir={self.home.resolve() / 'chrome-profile'}", launched[0])
            self.assertEqual(json.loads((self.home / "browser-state.json").read_text(encoding="utf-8"))["port"], port)
            self.assertRaises(chatgpt_review.ReviewError, ensure, self.home, 0.5, lambda argv: None,
                              lambda p, profile: False, lambda p: [])

    def test_owns_profile_needs_chrome_on_this_profile(self):
        with mock.patch.object(chatgpt_review, "http_get", lambda port, path: b"NOTCHROME"):
            self.assertFalse(chatgpt_review.owns_profile(1, self.home / "chrome-profile"))
        version = json.dumps({"Browser": "Chrome/153", "webSocketDebuggerUrl": "ws://127.0.0.1:1/devtools/browser/x"}).encode()
        for cmd, want in ((f'chrome.exe --user-data-dir="{self.home / "chrome-profile"}" --remote-debugging-port=1', True),
                          (f'chrome.exe --user-data-dir="{self.tmp / "other"}" --remote-debugging-port=1', False), ("", False)):
            with mock.patch.object(chatgpt_review, "http_get", lambda port, path: version), \
                    mock.patch.object(chatgpt_review, "listening_pid", lambda port: 42), \
                    mock.patch.object(chatgpt_review, "process_command_line", lambda pid: cmd):
                self.assertEqual(chatgpt_review.owns_profile(1, self.home / "chrome-profile"), want, cmd)


def serve(handler):
    """A one-connection loopback server running handler(conn); returns its port."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run():
        conn, _ = srv.accept()
        with conn:
            try:
                handler(conn)
            except OSError:
                pass
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1]


FIXTURE = """
<div data-chatgpt-search-unit-key="t:0:user">{old_user}</div>
<div data-markdown-text-style="assistant-message">{old_answer}</div>
<div data-chatgpt-search-unit-key="t:1:user">Review token TOKEN1234. Review only the diff</div>
{answer}
{button}
"""
DIV = '<div data-markdown-text-style="assistant-message">{}</div>'


@unittest.skipUnless(os.name == "nt", "the review browser is Chrome on Windows")
class PageScriptTests(unittest.TestCase):
    """PAGE_JS run by a real headless Chrome on HTML fixtures (Pro review 4 findings 1, 2, 4, 5)."""

    @classmethod
    def setUpClass(cls):
        # Not tempfile.mkdtemp: its owner-only ACL, set from an elevated shell, locks out the de-elevated Chrome.
        cls.profile = Path(tempfile.gettempdir()) / f"modops-page-test-{os.getpid()}-{time.monotonic_ns()}"
        cls.profile.mkdir()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        # From an elevated shell Chrome relaunches itself de-elevated; the process started here may exit at once.
        subprocess.Popen([str(chatgpt_review.chrome_path()), "--headless=new", f"--user-data-dir={cls.profile}",
                          f"--remote-debugging-port={cls.port}", "--no-first-run", "about:blank"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not cls.pages():
            time.sleep(0.5)
        if not cls.pages():
            cls.tearDownClass()
            raise AssertionError("headless Chrome did not open its DevTools port")  # a failure, never a silent skip

    @classmethod
    def pages(cls):
        body = chatgpt_review.http_get(cls.port, "/json/list")
        return [p for p in json.loads(body) if p.get("type") == "page"] if body else []

    @classmethod
    def tearDownClass(cls):
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                              "Where-Object { $_.CommandLine -notmatch '--type=' } | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        for line in out.splitlines():
            pid, _, cmd = line.partition("\t")
            if chatgpt_review.same_path(chatgpt_review.arg_value(cmd, "--user-data-dir"), cls.profile):
                subprocess.run(["taskkill", "/T", "/F", "/PID", pid], capture_output=True)
        time.sleep(1.5)
        shutil.rmtree(cls.profile, ignore_errors=True)

    def run_js(self, answer="", button="", old_user="Earlier question", old_answer="<p>REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</p>"):
        dt = chatgpt_review.DevTools(self.pages()[0]["webSocketDebuggerUrl"], 20)
        try:
            html = FIXTURE.format(old_user=old_user, old_answer=old_answer, answer=answer, button=button)
            dt.evaluate(f"document.body.innerHTML = {json.dumps(html)}")
            return chatgpt_review.page_verdict(json.loads(dt.evaluate(f"({chatgpt_review.PAGE_JS})('TOKEN1234')")))
        finally:
            dt.close()

    def test_a_plain_final_paragraph_is_the_verdict(self):
        self.assertEqual(self.run_js(DIV.format("<p>Finding one.</p><p><span>REVIEW_VERDICT=FINDINGS 2</span></p>")), "FINDINGS 2")
        # a soft break inside the last paragraph still leaves the verdict on its own last line
        self.assertEqual(self.run_js(DIV.format("<p>No issues.<br>REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</p>")), "NO_ACTIONABLE_FINDINGS")

    def test_quoted_verdicts_are_not_verdicts(self):
        for answer in ("<p>HIGH x.py:1:</p><p><code>REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</code></p>",
                       "<p>Example:</p><pre><code>REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</code></pre>",
                       "<p>No issues. REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</p>"):
            self.assertIsNone(self.run_js(DIV.format(answer)), answer)

    def test_an_earlier_answer_is_never_this_attempts_answer(self):
        self.assertIsNone(self.run_js(""))  # the token's turn has no answer yet; the old clean answer above it does not count
        later = '<div data-chatgpt-search-unit-key="t:3:user">someone else</div>' + DIV.format("<p>REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</p>")
        self.assertEqual(self.run_js(DIV.format("<p>REVIEW_VERDICT=FINDINGS 1</p>") + later), "FINDINGS 1")

    def test_a_visible_stop_button_holds_the_verdict(self):
        answer = DIV.format("<p>REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS</p>")
        for button in ('<button aria-label="Stop generating">Stop</button>',
                       '<button aria-label="Stop generating" style="position:fixed;top:0;left:0">Stop</button>'):
            self.assertIsNone(self.run_js(answer, button), button)
        self.assertEqual(self.run_js(answer, '<button aria-label="Stop generating" style="display:none">Stop</button>'),
                         "NO_ACTIONABLE_FINDINGS")


class BrowserProtocolTests(unittest.TestCase):
    def test_http_probe_ends_at_its_deadline(self):
        # Pro review 3 finding 4: a peer sending endless 100 Continue kept the probe alive
        def continues(conn):
            conn.recv(4096)
            for _ in range(200):
                conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
                time.sleep(0.03)

        start = time.monotonic()
        self.assertIsNone(chatgpt_review.http_get(serve(continues), "/json/version", 0.5))
        self.assertLess(time.monotonic() - start, 2)

    def test_http_probe_reads_a_kept_alive_response(self):
        def chrome(conn):
            conn.recv(4096)
            conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\n{"a": true}')
            time.sleep(3)  # Chrome keeps the connection open

        start = time.monotonic()
        self.assertEqual(chatgpt_review.http_get(serve(chrome), "/json/version", 5), b'{"a": true}')
        self.assertLess(time.monotonic() - start, 2)

    def test_http_probe_refuses_a_reply_without_a_length(self):
        # Pro review 4 finding 7: chunked replies were decoded outside the deadline and the failure handler
        def chunked(conn):
            conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + b"1\r\nx\r\n" * 1000 + b"Z\r\n0\r\n\r\n")

        self.assertIsNone(chatgpt_review.http_get(serve(chunked), "/json/version", 1))

    def test_read_page_keeps_one_deadline(self):
        # Pro review 4 finding 6: target discovery and the WebSocket each got their own full timeout
        def slow_list(conn):
            conn.recv(4096)
            time.sleep(0.15)
            body = json.dumps([{"type": "page", "url": "https://chatgpt.com/", "webSocketDebuggerUrl": f"ws://127.0.0.1:{stall}/x"}]).encode()
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)

        stall = serve(lambda conn: time.sleep(3))  # accepts the WebSocket but never answers the handshake
        start = time.monotonic()
        self.assertRaises(chatgpt_review.ReviewError, chatgpt_review.read_page, serve(slow_list), 0.4, "t")
        self.assertLess(time.monotonic() - start, 0.9)

    def test_windows_quoting_decides_the_profile(self):
        # Pro review 4 finding 3: a regex stopped at the space in "--user-data-dir=C:\\Review\\chrome-profile other"
        profile = Path(self.id()).parent if False else Path(tempfile.gettempdir()) / "Review" / "chrome-profile"
        foreign = subprocess.list2cmdline(["chrome.exe", f"--user-data-dir={profile} other", "--remote-debugging-port=1111"])
        spaced = subprocess.list2cmdline(["chrome.exe", f"--user-data-dir={profile.parent / 'a b' / 'chrome-profile'}"])
        self.assertFalse(chatgpt_review.same_path(chatgpt_review.arg_value(foreign, "--user-data-dir"), profile))
        self.assertTrue(chatgpt_review.same_path(chatgpt_review.arg_value(spaced, "--user-data-dir"), profile.parent / "a b" / "chrome-profile"))
        self.assertEqual(chatgpt_review.arg_value(foreign, "--remote-debugging-port"), "1111")

    def test_devtools_evaluate_over_a_websocket(self):
        def devtools(conn):
            head = b""
            while b"\r\n\r\n" not in head:
                head += conn.recv(1)
            key = next(line.split(b": ")[1] for line in head.split(b"\r\n") if line.lower().startswith(b"sec-websocket-key"))
            accept = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
            b0, b1 = conn.recv(2)
            n = b1 & 0x7F
            n = struct.unpack(">H", conn.recv(2))[0] if n == 126 else n
            mask = conn.recv(4)
            body = b""
            while len(body) < n:
                body += conn.recv(n - len(body))
            msg = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
            conn.sendall(b"\x89\x00")  # a ping first
            reply = json.dumps({"id": msg["id"], "result": {"result": {"type": "string", "value": "x" * 70000}}}).encode()
            half = len(reply) // 2  # fragmented, and longer than 65535 bytes
            conn.sendall(b"\x01\x7f" + struct.pack(">Q", half) + reply[:half])
            conn.sendall(b"\x80\x7f" + struct.pack(">Q", len(reply) - half) + reply[half:])
            time.sleep(0.5)

        port = serve(devtools)
        dt = chatgpt_review.DevTools(f"ws://127.0.0.1:{port}/devtools/page/1", 5)
        try:
            self.assertEqual(dt.evaluate("1"), "x" * 70000)
        finally:
            dt.close()
        self.assertRaises(chatgpt_review.ReviewError, chatgpt_review.DevTools, "ws://example.com:1/x", 1)


NOISY = r'''
import sys, time
while True:
    sys.stdout.write('{"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}\n'); sys.stdout.flush(); time.sleep(0.01)
'''
DEAF = "import time\ntime.sleep(60)\n"  # never reads its stdin
UNTERMINATED = "import os, time\ntime.sleep(0.5)\nwhile True:\n    os.write(1, b'x' * 65536)\n"
FLOOD = "import os, time\ntime.sleep(0.5)\nwhile True:\n    os.write(1, b'{}\\n' * 1000)\n"


class ClientBoundsTests(unittest.TestCase):
    def client(self, source):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "src" / "peer.py"
        script.parent.mkdir()
        script.write_text(source, encoding="utf-8")
        client = chatgpt_review.McpClient([sys.executable, "-B", str(script)], Path(tmp.name) / "err.txt")
        self.addCleanup(client.close)
        return client

    def test_a_noisy_peer_cannot_outlast_the_deadline(self):
        # review 1 finding 4: notifications every 10 ms kept the request alive forever
        client = self.client(NOISY)
        start = time.monotonic()
        self.assertRaises(chatgpt_review.ReviewError, client.request, "tools/call", {}, 0.5)
        self.assertLess(time.monotonic() - start, 5)

    def test_a_peer_that_stops_reading_cannot_block_the_write(self):
        # review 1 finding 5: a 200 KB prompt blocked stdin.write before any deadline existed
        client = self.client(DEAF)
        start = time.monotonic()
        self.assertRaises(chatgpt_review.ReviewError, client.request, "tools/call", {"p": "x" * 2_000_000}, 1)
        self.assertLess(time.monotonic() - start, 20)
        self.assertIsNotNone(client.proc.poll())

    def test_close_is_bounded(self):
        # review 1 finding 6: closing stdout could block while the reader held it
        client = self.client(DEAF)
        done = threading.Event()
        threading.Thread(target=lambda: (client.close(), done.set()), daemon=True).start()
        self.assertTrue(done.wait(30))
        self.assertIsNotNone(client.proc.poll())

    def test_output_beyond_the_limits_ends_the_server(self):
        # review 2 finding 5: an unterminated line or a flood could fill memory before any deadline
        for source, patch in ((UNTERMINATED, {"MAX_FRAME": 100_000}), (FLOOD, {"MAX_PENDING": 50})):
            with mock.patch.multiple(chatgpt_review, **patch):
                client = self.client(source)
                with self.assertRaises(chatgpt_review.ReviewError) as ctx:
                    client.request("tools/call", {}, 20)
                self.assertIn("more output than allowed", str(ctx.exception))
                client.proc.wait(10)

    def test_a_failed_start_leaves_no_server_running(self):
        # review 1 finding 7: a thread that could not start left the server process behind
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "src" / "peer.py"
        script.parent.mkdir()
        script.write_text(DEAF, encoding="utf-8")
        started = []
        real = subprocess.Popen

        def popen(*a, **k):
            started.append(real(*a, **k))
            return started[-1]

        with mock.patch.object(chatgpt_review.subprocess, "Popen", popen), \
                mock.patch.object(chatgpt_review.threading.Thread, "start", side_effect=RuntimeError("cannot start new thread")):
            self.assertRaises(RuntimeError, chatgpt_review.McpClient, [sys.executable, "-B", str(script)], Path(tmp.name) / "err.txt")
        self.assertIsNotNone(started[0].poll())


if __name__ == "__main__":
    unittest.main()
