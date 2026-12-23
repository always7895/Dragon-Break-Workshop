"""System One: two local models answer what code cannot settle; a real HTTP server stands in for both."""
import ast, copy, http.server, itertools, json, os, subprocess, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

from fixture import ROOT
import modops_model_translate as mt, modops_models as models, modops_sources as src, modops_systemone as s1, modops_vision as vision

ROWS = json.loads((ROOT / "config" / "decisions.json").read_text(encoding="utf-8"))["topics"]


class SystemOneTests(unittest.TestCase):
    def setUp(self):
        self.asked, self.answer, test = [], {}, self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.asked.append((body["model"], body))
                keys, (pick, p) = list(body["questions"]["q"]["criteria"]), test.answer[body["model"]]
                pick = keys[pick] if type(pick) is int else pick
                probs = {k: p if k == pick else (1 - p) / (len(keys) - 1) for k in keys}
                raw = json.dumps({"model": body["model"], "answers": {"q": {"type": "choice", "choice": pick, "confidence": p, "probabilities": probs}}}).encode()
                self.send_response(200), self.send_header("Content-Length", str(len(raw))), self.end_headers(), self.wfile.write(raw)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close), self.addCleanup(server.shutdown)
        self.url, self.dir = f"http://127.0.0.1:{server.server_port}", Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = {"MODOPS_NO_MODEL_CONFIG": "0", "LOCALAPPDATA": str(self.dir)}
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(models, "NEMOTRON_DECISION_URL", self.url), mock.patch.object(models, "PICCOLO_VL_URL", self.url),
                  mock.patch.object(models, "discover_launchers", return_value=[]), mock.patch.object(s1, "_OFF", set()), mock.patch.object(s1, "_SPENT", [0.0]),
                  mock.patch.object(s1, "_listing", lambda: {})): self.enterContext(p)
        self.claude = self.enterContext(mock.patch.object(models, "run", return_value={"ok": False}))

    def says(self, nemotron, piccolo): self.answer = {"nemotron-3.5-decision": nemotron, "piccolo-4b-vl": piccolo}

    def test_only_a_clear_agreed_vote_acts_and_doubt_goes_to_claude(self):
        def decide(state, questions, *, prefer, **_):  # the other tests go through the real server
            pick, p = self.answer["nemotron-3.5-decision" if prefer == "nemotron-decision" else "piccolo-4b-vl"]
            return {"ok": True, "model": prefer, "answers": {"q": {"choice": list(questions["q"]["criteria"])[pick], "probabilities": {"x": p}}}}
        self.enterContext(mock.patch.object(s1, "decide", decide)), self.enterContext(mock.patch.object(models, "_port_open", return_value=True))
        for n, (a, b, pa, topic) in enumerate(itertools.product((0, 1), (0, 1), (0.95, 0.6), ("same_function", "translation_ok"))):
            row, pb, clear = ROWS[topic], 0.9, a == b and pa >= ROWS[topic]["threshold"]
            for reply in (None,) if clear else (None, {"choice": list(row["choices"])[1], "confidence": 0.9}, {"choice": "invented", "confidence": 0.9}, {"choice": list(row["choices"])[0], "confidence": 0.3}):
                self.says((a, pa), (b, pb))
                self.claude.reset_mock(), setattr(self.claude, "return_value", {"ok": reply is not None, "answer": reply, "backend": "claude-cli"})
                got = s1.ask(topic, {"case": f"{n}{reply}"})
                with self.subTest(a=a, b=b, pa=pa, pb=pb, topic=topic, reply=reply):
                    self.assertEqual(int(not clear and row["doubt"] == "claude"), self.claude.call_count)
                    if clear: self.assertEqual((list(row["choices"])[a], True), (got["choice"], got["agree"]))
                    elif row["doubt"] == "claude" and reply and reply["confidence"] == 0.9 and reply["choice"] in row["choices"]: self.assertEqual((reply["choice"], "claude-cli"), (got["choice"], got["by"]))
                    else: self.assertIsNone(got)

    def test_unproven_topics_never_ask_system_one(self):
        self.says((0, 0.99), (0, 0.99))
        self.claude.return_value = {"ok": True, "answer": {"choice": "c1", "confidence": 0.9}, "backend": "claude-cli"}
        for topic in (t for t, r in ROWS.items() if not r["on"] and "question" in r):
            self.assertEqual("4K", s1.ask(topic, {"mod": "A"}, choices=["2K", "4K"])["choice"])
        self.assertEqual([], self.asked)

    def test_the_same_question_is_asked_once_and_the_budget_ends_the_waiting(self):
        self.says((0, 0.95), (0, 0.95))
        first = [s1.ask("same_function", {"new": "A", "installed": x}) for x in "BC"]
        self.assertEqual(4, len(self.asked))
        self.says((1, 0.95), (1, 0.95))
        self.assertEqual((first, 4), ([s1.ask("same_function", {"installed": x, "new": "A"}) for x in "BC"], len(self.asked)))
        s1._SPENT[0] = 1e9
        self.assertEqual((first[0], None, 4), (s1.ask("same_function", {"new": "A", "installed": "B"}), s1.ask("same_function", {"new": "Z", "installed": "B"}), len(self.asked)))

    def test_a_dead_server_is_tried_once_and_the_default_stays(self):
        with mock.patch.object(models, "NEMOTRON_DECISION_URL", "http://127.0.0.1:9"), mock.patch.object(models, "PICCOLO_VL_URL", "http://127.0.0.1:9"), \
                mock.patch.object(s1, "decide", wraps=s1.decide) as decide:
            self.assertEqual([None] * 5, [s1.ask("translation_ok", {"english": str(i), "chinese": "一"}) for i in range(5)])
        self.assertEqual(1, decide.call_count)

    def test_a_started_server_runs_below_normal_and_is_stopped_when_idle(self):
        up, stopped = [], []
        with mock.patch.object(models, "discover_launchers", return_value=[{"id": "nemotron-decision", "script": "x.ps1"}]), mock.patch.object(s1, "IDLE_S", 0.05), \
                mock.patch.object(subprocess, "run", side_effect=lambda argv, **kw: up.append(kw["creationflags"])), mock.patch.object(s1.atexit, "register"), \
                mock.patch.object(s1, "run_hidden", return_value=mock.Mock(stdout=f"  TCP    127.0.0.1:{self.url.rpartition(':')[2]}    0.0.0.0:0    LISTENING    4711\n")), \
                mock.patch.object(s1, "terminate_tree", side_effect=stopped.append):
            s1._keep("nemotron-decision")  # somebody else's server: never touched
            r = s1.ensure_decision_server(port_probe=lambda p: bool(up), http_get=lambda u: {"status": "ok"})
            (timer := s1._TIMERS["nemotron-decision"]).join(5)
        self.assertEqual((True, True, [4711], {}), (r["started"], bool(up[0] & subprocess.BELOW_NORMAL_PRIORITY_CLASS), stopped, s1._TIMERS))

    def test_a_doubted_translation_gets_one_new_try_and_never_stays_english(self):
        texts = [t for t in (f"The old road number leads north, traveller {chr(97 + i)}." for i in range(26)) if s1.sha256_bytes(t.encode())[0] in "01"]
        self.assertTrue(texts)
        self.says((1, 0.99), (1, 0.99))  # both models call every translation wrong
        run = mock.Mock(side_effect=lambda job, prompt, **kw: {"ok": True, "answer": {t: "那條古老的道路通往北方，旅人。" for t in texts}})
        ok, bad, calls, stop = mt._translate_batch([{"en": t} for t in texts], choices=[("claude-cli", "m", None)], deadline=1e12, runner=run, settings=None, listing={}, profile=None, taiwan=(), ambiguous=(), fixed={})
        self.assertEqual((set(texts), {}, 2), (set(ok), bad, calls))

    def test_every_topic_has_a_row_and_every_row_a_caller(self):
        calls = {n.args[0].value for p in (ROOT / "tools").glob("*.py") for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
                 if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("ask", "_says") and n.args and isinstance(n.args[0], ast.Constant) and "_" in str(n.args[0].value)}
        self.assertEqual(set(ROWS), calls & set(ROWS))
        for topic, row in ROWS.items():
            self.assertEqual((True, True), (0.7 <= row["threshold"] <= 1 and row["doubt"] in ("claude", "default"), row["on"] or row["doubt"] == "claude" or topic == "picture_ok"), topic)

    def test_a_first_look_only_passes_a_picture_and_never_fails_one(self):
        (img := self.dir / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(120))
        strong = {"backends": [{"name": "claude-cli", "status": "AVAILABLE"}], "jobs": {"vision": ["claude-cli"]}}
        rows = copy.deepcopy(ROWS)
        for on, pick, p, by in ((False, 0, 0.99, "claude-cli"), (True, 0, 0.99, "piccolo-vl"), (True, 0, 0.7, "claude-cli"), (True, 1, 0.99, "claude-cli")):
            rows["picture_ok"]["on"] = on
            self.says((0, 0.99), (pick, p))
            invoke = mock.Mock(return_value={"ok": True, "answer": {"choice": "a", "confidence": 0.95, "reason": "r"}})
            with self.subTest(on=on, pick=pick, p=p), mock.patch.object(s1, "read_json", return_value={"budget_s": 99, "topics": rows}):
                got = vision.judge(img, f"Q{on}{pick}{p}?", {"a": "A", "b": "B"}, "a", listing=strong, invoke=invoke)
                self.assertEqual(("PASS", by, int(by == "claude-cli")), (got["status"], got["backend"], invoke.call_count))

    def test_a_model_only_adds_doubt_to_a_renewal(self):
        self.says((1, 0.95), (1, 0.95))
        self.assertEqual("no", src._says("same_function", {"new": "A", "installed": "B"}))
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}): self.assertIsNone(src._says("same_function", {"new": "A", "installed": "B"}))


if __name__ == "__main__": unittest.main()
