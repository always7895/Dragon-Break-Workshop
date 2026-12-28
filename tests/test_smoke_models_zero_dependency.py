"""Models stay an optional enhancement: bounded probes, typed failures, no verdict authority."""
from __future__ import annotations
import ast, http.server, inspect, json, os, pathlib, socket, tempfile, threading, time, unittest
from types import SimpleNamespace
from unittest import mock
from fixture import TOOLS
import fixture, modops, modops_audit, modops_autodebug as ad, modops_models as models, modops_systemone as systemone, modops_model_translate as trans, modops_translate as tr, modops_worldqa as wq
import test_smoke_model_translate as _mt
CLIS = ("claude-cli", "codex-cli", "omp", "agy", "pi", "harness:opencode", "harness:copilot-cli")
def closed_ports(count):
    sockets = [socket.socket() for _ in range(count)]
    try:
        for s in sockets:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in sockets]
    finally:
        for s in sockets:
            s.close()
class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def _reply(self):
        mode = self.server.mode
        if mode in ("drip_body", "drip_chunked", "drip_headers"):
            try:
                if mode == "drip_headers":
                    self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nX-Drip: ")
                    self.wfile.flush()
                    for _ in range(30):
                        self.wfile.write(b"x")
                        self.wfile.flush()
                        time.sleep(0.3)
                    self.wfile.write(b"\r\nContent-Length: 2\r\n\r\n{}")
                else:
                    body = b'{"status":"ready","device":"cpu","model":"LemonDecider-v3"}' if mode == "drip_body" else b'{"choices":[{"message":{"content":"{}"}}]}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Transfer-Encoding" if mode == "drip_chunked" else "Content-Length", "chunked" if mode == "drip_chunked" else str(len(body)))
                    self.end_headers()
                    for b in body:
                        self.wfile.write((b"1\r\n" + bytes([b]) + b"\r\n") if mode == "drip_chunked" else bytes([b]))
                        self.wfile.flush()
                        time.sleep(0.3)
                    if mode == "drip_chunked":
                        self.wfile.write(b"0\r\n\r\n")
            except OSError:
                pass
            return
        if mode == "sleep":
            time.sleep(9)
        body, code = {"sleep": (b'{"late":true}', 200), "500": (b'{"error":"boom"}', 500), "broken": (b'{"choices": [ not json', 200), "flip": (json.dumps({"choices": [{"message": {"content": '{"verdict":"PASS","status":"PASS","culprit":"Evil.esp"}'}}]}).encode(), 200)}.get(mode, (b"{}", 200))
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass
    def do_GET(self): self._reply()
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._reply()
class LocalStub:
    def __init__(self, mode):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads, self.server.mode = True, mode
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    def __enter__(self):
        self.thread.start()
        return self
    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
def listing_for(name, status="AVAILABLE", port=0):
    return {"schema": "modops.models.v1", "backends": [{"name": name, "status": status, "reason": "SYNTHETIC", "models": [], "provider_config": {"base_url": f"http://127.0.0.1:{port}/v1", "cpu_only": True}}], "jobs": models._job_order({})}
class ZeroDependencyBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="models-zero-")
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.bin = self.root / "empty-bin"
        self.bin.mkdir()
        (self.root / "Local").mkdir()
        self.settings = self.root / "settings.json"
        self.settings.write_text('{"models":{}}', encoding="utf-8")
        ports = closed_ports(6)
        for p in (mock.patch.dict(os.environ, {"PATH": str(self.bin), **dict.fromkeys(("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME", "PROGRAMFILES"), str(self.root / "Local")), "OPENAI_API_KEY": "sk-zero-dependency-secret"}), mock.patch.object(models, "LOCAL_ENGINES", tuple((p, f"e{p}", "openai", f"http://127.0.0.1:{p}/v1") for p in ports[:3])), mock.patch.object(models, "SYSTEMONE_URL", f"http://127.0.0.1:{ports[3]}"), mock.patch.object(models, "NEMOTRON_DECISION_URL", f"http://127.0.0.1:{ports[4]}"), mock.patch.object(models, "PICCOLO_VL_URL", f"http://127.0.0.1:{ports[5]}"), mock.patch.object(models, "LOCAL_SETTINGS", self.settings)):
            p.start()
            self.addCleanup(p.stop)
        self.down_port = ports[3]
class NothingInstalledSmoke(ZeroDependencyBase):
    def test_unavailable_within_3s_jobs_degrade_and_light_status(self):
        t0 = time.perf_counter()
        listing = models.detect(profile_dir=self.root / "Profile")
        self.assertTrue(time.perf_counter() - t0 <= 3.0 and "error" not in listing)
        rows = {r["name"]: r for r in listing["backends"]}
        for name in CLIS:
            self.assertEqual(("UNAVAILABLE", "NOT_INSTALLED"), (rows[name]["status"], rows[name]["reason"]), name)
        self.assertTrue((rows["systemone"]["status"], rows["systemone"]["reason"]) == ("UNAVAILABLE", "LOCAL_CPU_SERVICE_DOWN") and not any(r["status"] == "AVAILABLE" for r in rows.values()))
        t1 = time.perf_counter()
        line = models.go_status_line(self.root / "Profile")
        self.assertTrue(time.perf_counter() - t1 <= 3.0 and line.startswith("[models] optional backends available: none;") and "systemone" in line and "sk-zero" not in line and len(line.splitlines()) == 1)
        for job in models.MODEL_JOBS:
            with self.subTest(job=job):
                res = models.run(job, "Return a verdict", listing=listing, settings=self.settings, profile_dir=self.root / "Profile", runner=lambda *a, **k: self.fail("runner called"), http_post=lambda *a, **k: self.fail("http called"))
                self.assertEqual((False, "UNAVAILABLE", None), (res["ok"], res["status"], res["answer"]))
        profile = self.root / "Profile"
        profile.mkdir(exist_ok=True)
        ctx = SimpleNamespace(profile_dir=profile, game=self.root, catalogue=self.root / "absent.json", profile="P")
        with mock.patch.object(tr, "scan_profile", side_effect=AssertionError("scanned")):
            tres = trans.go_model_translation(ctx, report=[].append)
        self.assertEqual(("OFF", "NO_SAFE_BACKEND", 0), (tres["status"], tres["reason"], tres["calls"]))
        for name in ("claude.exe", "omp.exe", "agy.exe", "codex.exe"):
            (self.bin / name).write_bytes(b"MZ")
        (profile / "modops-agy-isolation.json").write_text("{}", encoding="utf-8")
        with LocalStub("ok") as stub, mock.patch.object(models, "SYSTEMONE_URL", f"http://127.0.0.1:{stub.port}"),  mock.patch.object(models, "_process", side_effect=AssertionError("spawned")), mock.patch.object(models.subprocess, "run", side_effect=AssertionError("spawned")),  mock.patch.object(models, "_http_json", side_effect=AssertionError("http")), mock.patch.object(models, "_ensure_omp_profile", side_effect=AssertionError("profile write")):
            line2 = models.go_status_line(profile)
        self.assertTrue(("available: claude-cli, codex-cli;" in line2 and "checked on use: omp, systemone;" in line2 and "agy" in line2.split("unavailable:")[1]) and ("print(modops_models.go_status_line(ctx.profile_dir))") in (inspect.getsource(modops.go_plan)))
class FaultInjectionSmoke(ZeroDependencyBase):
    def setUp(self):
        super().setUp()
        fake = mock.patch.object(models, "_direct_executable", return_value=str(self.bin / "claude.exe"))
        fake.start()
        self.addCleanup(fake.stop)
    def local_run(self, port, **kw):
        return models.run("screen", "classify", backend="provider:e", model="cpu-model", listing=listing_for("provider:e", port=port), settings=self.settings, **kw)
    def assert_degraded(self, result):
        self.assertTrue(not result["ok"] and result["status"] in ("ERROR", "UNAVAILABLE") and result["answer"] is None, result)
    def test_faults_and_slow_drip(self):
        t0 = time.perf_counter()
        self.assert_degraded(self.local_run(self.down_port, timeout=1))
        self.assertLess(time.perf_counter() - t0, 8.0)  # every answer below would take nine seconds or more: a busy PC is no failure
        self.assert_degraded(models.run("choice", "yes?", backend="systemone", listing=listing_for("systemone"), settings=self.settings, timeout=1))
        for mode in ("500", "broken"):
            with LocalStub(mode) as stub:
                self.assert_degraded(self.local_run(stub.port))
                with mock.patch.object(models, "SYSTEMONE_URL", f"http://127.0.0.1:{stub.port}"):
                    rows = {r["name"]: r for r in models.detect(model_catalog=[], profile_dir=self.root)["backends"]}
                    self.assertEqual(("UNAVAILABLE", "HEALTH_QUERY_FAILED"), (rows["systemone"]["status"], rows["systemone"]["reason"]))
                    if mode == "500":
                        self.assert_degraded(models.run("choice", "yes?", backend="systemone", listing=listing_for("systemone"), settings=self.settings))
        with LocalStub("sleep") as stub:
            t1 = time.perf_counter()
            self.assert_degraded(self.local_run(stub.port, timeout=0.25))
            self.assertLess(time.perf_counter() - t1, 6.0)
        timed = models.run("translate", "x", backend="claude-cli", listing=listing_for("claude-cli"), settings=self.settings, runner=lambda *a, **k: {"status": "ERROR", "reason": "TIMEOUT_TREE_TERMINATED"})
        self.assert_degraded(timed)
        self.assertEqual("TIMEOUT_TREE_TERMINATED", timed["error"])
        for stdout in (b"{broken", b"PASS", b'{"result":"PASS"}', b"[]", b""):
            with self.subTest(stdout=stdout):
                broken = models.run("triage", "x", backend="claude-cli", listing=listing_for("claude-cli"), settings=self.settings, runner=lambda *a, **k: {"status": "OK", "stdout": stdout, "stderr": b""})
                self.assert_degraded(broken)
                self.assertEqual("ERROR", broken["status"])
        for mode in ("drip_body", "drip_chunked", "drip_headers"):
            with self.subTest(mode=mode), LocalStub(mode) as stub:
                t0 = time.perf_counter()
                res = self.local_run(stub.port, timeout=0.18)
                self.assertLess(time.perf_counter() - t0, 6.0)
                self.assert_degraded(res)
        for mode in ("drip_body", "drip_headers"):
            with self.subTest(health_mode=mode), LocalStub(mode) as stub, mock.patch.object(models, "SYSTEMONE_URL", f"http://127.0.0.1:{stub.port}"):
                t0 = time.perf_counter()
                listing = models.detect(include_models=False, model_catalog=[], profile_dir=self.root, port_probe=lambda p: p == stub.port)
                self.assertTrue(time.perf_counter() - t0 < 6 and "error" not in listing)
                row = next(i for i in listing["backends"] if i["name"] == "systemone")
                self.assertEqual(("UNAVAILABLE", "HEALTH_QUERY_FAILED"), (row["status"], row["reason"]))
class NemotronDecisionSmoke(ZeroDependencyBase):
    Q = {"q1": {"type": "choice", "instructions": "Pick", "criteria": {"k1": "A", "k2": "B"}}, "q2": {"type": "noul", "instructions": "Odd?"}}
    GOOD = {"q1": {"type": "choice", "choice": "k1", "probabilities": {"k1": 0.94, "k2": 0.06}, "confidence": 0.88}, "q2": {"type": "noul", "noul": 0.98}}
    def post(self, answers, sent=None):
        return lambda url, *, payload, timeout: (sent.append((url, payload)) if sent is not None else None) or {"model": models.NEMOTRON_DECISION_MODEL, "answers": answers}
    def test_health_decide_validation_payload_guard_and_fomod_fail_closed(self):
        rows = {r["name"]: r for r in models.detect(model_catalog=[], profile_dir=self.root)["backends"]}
        self.assertEqual(("UNAVAILABLE", "LOCAL_CPU_SERVICE_DOWN"), (rows["nemotron-decision"]["status"], rows["nemotron-decision"]["reason"]))
        for body, want in ((b'{"status": "ok"}', ("AVAILABLE", "LOCAL_CPU_READY")), (b'{"status": "loading"}', ("UNAVAILABLE", "NOT_READY_CPU_MODEL"))):
            with mock.patch.object(models, "_http_json", return_value=json.loads(body)):
                row = next(r for r in models.detect(model_catalog=[], profile_dir=self.root, port_probe=lambda p: p == models._nemotron_port())["backends"] if r["name"] == "nemotron-decision")
            self.assertEqual(want, (row["status"], row["reason"]))
        self.assertEqual(('LOCAL_CPU_SERVICE_DOWN', 'AUTO_START_DISABLED'),
            (systemone.decide({}, self.Q, port_probe=lambda p: False, http_post=self.post(self.GOOD))['reason'],
            systemone.decide({}, self.Q, env={'MODOPS_NO_MODEL_CONFIG': '1'})['reason']))
        sent = []
        res = systemone.decide({"mod": "x" * 5000, **{f"f{i}": "y" * 900 for i in range(5)}, "note": "/home/" + "someone/a.txt", "n": 3}, self.Q, http_post=self.post(self.GOOD, sent))
        self.assertEqual((True, models.NEMOTRON_DECISION_MODEL, self.GOOD), (res["ok"], res["model"], res["answers"]))
        url, payload = sent[0]
        self.assertTrue(
            (url.endswith('/v1/systemone') and payload['model'] == 'nemotron-3.5-decision' and (payload['state']['n'] == 3))
            and (len(json.dumps(payload, ensure_ascii=False).encode('utf-8')) <= 1600 and 'someone' not in json.dumps(payload))
        )
        big = {"q": {"type": "noul", "instructions": "y" * 2000}}
        self.assertEqual("PAYLOAD_TOO_LARGE", systemone.decide({}, big, http_post=self.post({"q": {"type": "noul", "noul": 0.5}}))["reason"])
        bad = ({"q1": {**self.GOOD["q1"], "probabilities": {"k1": 0.5, "k2": 0.2}}}, {"q1": {**self.GOOD["q1"], "choice": "k9"}}, {"q1": {**self.GOOD["q1"], "confidence": 1.5}},
               {"q1": {**self.GOOD["q1"], "probabilities": {"k1": 1.0}}}, {"q2": {"type": "noul", "noul": -0.1}}, {"q2": {"type": "choice", "choice": "k1"}})
        for answers in bad:
            with self.subTest(answers=answers):
                res = systemone.decide({}, self.Q, http_post=self.post({**self.GOOD, **answers}))
                self.assertEqual((False, "INVALID_ANSWER", {}), (res["ok"], res["reason"], res["answers"]))
        self.assertEqual("NO_QUESTIONS", systemone.decide({}, {})["reason"])
        self.assertFalse(systemone.decide({}, self.Q, http_post=lambda *a, **k: (_ for _ in ()).throw(OSError("down")))["ok"])
        entry = {"name": "Some Mod"}
        esc = {"step": "Main", "group_name": "Textures", "group_type": "SelectExactlyOne", "candidates": [{"name": "Red"}, {"name": "Green"}, {"name": "Blue"}]}
        with mock.patch.object(systemone, "ask", side_effect=lambda topic, state, choices: {"choice": choices[1]} if state["mod"] == "Some Mod" else None) as ask:
            self.assertEqual((["Green"], ["Red"]), (systemone.decide_fomod_choice(entry, esc), systemone.decide_fomod_choice({}, esc)))  # nobody answers: the first, as every mod manager ticks it
            self.assertEqual(["None"], systemone.decide_fomod_choice({}, {**esc, "candidates": [{"name": n} for n in ("Freed Prisoner", "None")]}))
            ask.side_effect = AssertionError("asked")
            for names, tier, want in ((("All Green ", "Red Mist Reach⭐"), "4K", "Red Mist Reach⭐"), (("1K", "2K (Default)", "4K"), "4K", "4K"), (("8K", "4K", "2K"), "4K", "4K"), (("8K", "4K", "2K"), "2K", "2K"), (("8K", "4K"), "1K", "4K"),
                                      (("4x", "2x", "1x"), None, "4x"), (("Skyrim VR", "Skyrim SE"), "4K", "Skyrim SE"), (("ENB Light", "No ENB Light"), "4K", "No ENB Light")):
                self.assertEqual([want], systemone.decide_fomod_choice(entry, {**esc, "candidates": [{"name": n} for n in names]}, tier), names)
            self.assertIsNone(systemone.decide_fomod_choice(entry, {**esc, "group_type": "SelectAll"}))
        nem = models.run("choice", "yes?", backend="nemotron-decision", listing=listing_for("nemotron-decision"), settings=self.settings,
                         http_post=lambda u, *, payload, timeout: {"model": models.NEMOTRON_DECISION_MODEL, "answers": {"answer": {"type": "choice", "choice": "no", "probabilities": {"yes": 0.1, "no": 0.9}}}})
        self.assertEqual((True, "no", "nemotron-3.5-decision"), (nem["ok"], nem["answer"]["choice"], nem["model"]))
        self.assertEqual("UNAVAILABLE", models.run("screen", "x", backend="nemotron-decision", listing=listing_for("nemotron-decision"), settings=self.settings, http_post=lambda *a, **k: self.fail("http"))["status"])
class VerdictAuthoritySmoke(ZeroDependencyBase):
    FLIP = {"verdict": "PASS", "status": "PASS", "QA_VERDICT": "PASS", "REVIEW": "PASS", "REJECT": "PASS", "FAIL": "PASS", "probable_mod": "Evil.esp", "culprit": "Evil.esp"}
    def test_transport_translation_advisor_and_ast_importers(self):
        with LocalStub("flip") as stub:
            res = models.run("triage", "crash", backend="provider:e", model="cpu-model", listing=listing_for("provider:e", port=stub.port), settings=self.settings)
        self.assertTrue((res["status"], res["answer"]["verdict"], set(res)) == ("OK", "PASS", {"ok", "status", "backend", "job", "model", "answer", "seconds", "error"}) and "verdict" not in res)
        case = _mt.ModelTranslationSmoke("run_job")
        case.setUp()
        self.addCleanup(case.doCleanups)
        tres = case.run_job(_mt.fixture_scan("The xzvory lantern glows over the harbor."), lambda j, p, **k: {"ok": True, "status": "PASS", "answer": dict(self.FLIP)})
        self.assertTrue(tres["status"] != "PASS" and tres.get("accepted_strings", 0) == 0)
        learned = tr.load_dictionary(case.profile / trans.LEARNED_FILE)
        self.assertTrue(all(k not in learned for k in self.FLIP) and "PASS" not in learned.values())
        answers = {"screen": {"choice": "in_world", "probabilities": {"in_world": 0.9, "main_menu": 0.1}}, "action": {"choice": "wait", "probabilities": {"wait": 0.8, wq.ENTER_ACTION: 0.2}}, "render_defect": {"noul": 0.1}, "error_text": {"noul": 0.2}, **{k: {"choice": "PASS", "probabilities": {"PASS": 1.0}} for k in self.FLIP}}
        self.assertEqual(({"screen", "action", "render_defect", "error_text"}, False), (set(wq._parse_answers(answers)[0]), wq._parse_answers(answers)[1]))
        importers = {path.name for path in sorted(TOOLS.glob("*.py")) for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if any(n in ("modops_models", "modops_model_translate") for n in ([a.name for a in node.names] if isinstance(node, ast.Import) else ([node.module] if isinstance(node, ast.ImportFrom) else [])))}
        self.assertEqual({"modops.py", "modops_add.py", "modops_closure.py", "modops_model_translate.py", "modops_ready.py", "modops_sort.py", "modops_systemone.py", "modops_tour.py", "modops_vision.py", "modops_worldqa.py"}, importers)
        prov = {"real.dll": "RealMod", "a.dll": "ModA", "b.dll": "ModB"}
        with mock.patch.object(ad, "_providers", return_value=prov), mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            for ans in ({"choice": "Evil.esp"}, None):
                with mock.patch.object(systemone, "ask", return_value=ans):
                    self.assertEqual(('RealMod', 'unknown'),
                        (ad.select_evidence_culprit(None, {'faulting_module': 'real.dll+0x10'}),
                        ad.select_evidence_culprit(None, {'faulting_module': 'a.dll'}, dialog_dlls=['b.dll'])))
        prof = self.root / "Profile"
        prof.mkdir()
        (prof / "modops-capacity.json").write_text('{"over_capacity": true}', encoding="utf-8")
        ctx = SimpleNamespace(profile_dir=prof, profile="P", mo2=self.root / "mo2", ini=self.root, game=None, catalogue=None)
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}):
            play = modops_audit.run_doctor(ctx)["ready_to_play"]
        self.assertTrue(play["ready"] is False and "INSTALL_HEALTH" in play["blockers"], play)
        modops_src = (TOOLS / "modops.py").read_text(encoding="utf-8")
        tree = ast.parse(modops_src)
        steps = [f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.name.startswith("go_")]
        calls = [n for f in steps for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "go_model_translation"]
        parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        self.assertTrue((calls and all(isinstance(parents[c], ast.Expr) for c in calls)) and ({"go_plan", "run_models_command"}) == ({f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and "modops_models" in (ast.get_source_segment(modops_src, f) or "")}))
class RemoteEndpointSmoke(unittest.TestCase):
    def test_non_localhost_non_loopback_and_remote_omp_rejected(self):
        with mock.patch.object(models.socket, "getaddrinfo", side_effect=AssertionError("resolved")):
            for url in ("http://example.org:80/v1", "http://api.openai.com:443/v1", "http://127.0.0.2:8080/v1", "http://0.0.0.0:8080/v1", "http://10.0.0.5:8080/v1", "http://localhost.evil.example:80", "https://localhost:8080/v1", "http://localhost/v1"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    models._http_json(url, payload={"x": 1}, timeout=1)
        with mock.patch.object(models.socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 8080))]), self.assertRaises(ValueError):
            models.local_url("http://localhost:8080/v1")
        with tempfile.TemporaryDirectory() as folder:
            yml = pathlib.Path(folder) / "models.yml"
            yml.write_text('providers:\n  remote-local:\n    baseUrl: "http://evil.example:80/v1"\n  ok-local:\n    baseUrl: "http://127.0.0.1:8095/v1"\n', encoding="utf-8")
            urls = models._omp_provider_urls(yml)
        self.assertTrue(urls == {"ok-local": "http://127.0.0.1:8095/v1"} and not models._allowed_provider("remote-local", {}, urls))
