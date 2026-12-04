"""Models stay an optional enhancement: bounded probes, typed failures, no verdict authority."""
from __future__ import annotations
import ast, http.server, inspect, json, os, pathlib, socket, tempfile, threading, time, unittest
from types import SimpleNamespace
from unittest import mock
import fixture, modops, modops_models as models, modops_model_translate as trans, modops_translate as tr, modops_worldqa as wq
import test_smoke_model_translate as _mt
TOOLS = pathlib.Path(fixture.ROOT) / "tools"
CLIS = ("claude-cli", "codex-cli", "omp", "agy", "pi", "dsh")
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
                        time.sleep(0.12)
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
                        time.sleep(0.12)
                    if mode == "drip_chunked":
                        self.wfile.write(b"0\r\n\r\n")
            except OSError:
                pass
            return
        if mode == "sleep":
            time.sleep(2.5)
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
def listing_for(name, status="AVAILABLE"):
    return {"schema": "modops.models.v1", "backends": [{"name": name, "status": status, "reason": "SYNTHETIC", "models": []}], "jobs": models._job_order({})}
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
        ports = closed_ports(4)
        for p in (mock.patch.dict(os.environ, {"PATH": str(self.bin), "LOCALAPPDATA": str(self.root / "Local"), "OPENAI_API_KEY": "sk-zero-dependency-secret"}), mock.patch.object(models, "LOCAL_OPENAI_PORTS", ((ports[0], "a"), (ports[1], "b"), (ports[2], "c"))), mock.patch.object(models, "SYSTEMONE_URL", f"http://127.0.0.1:{ports[3]}"), mock.patch.object(models, "LOCAL_SETTINGS", self.settings)):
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
        self.assertTrue(("available: claude-cli;" in line2 and "checked on use: omp, agy, systemone;" in line2 and "codex-cli" in line2.split("unavailable:")[1]) and ("print(modops_models.go_status_line(ctx.profile_dir))") in (inspect.getsource(modops.run_go)))
class FaultInjectionSmoke(ZeroDependencyBase):
    def setUp(self):
        super().setUp()
        fake = mock.patch.object(models, "_direct_executable", return_value=str(self.bin / "claude.exe"))
        fake.start()
        self.addCleanup(fake.stop)
    def local_run(self, port, **kw):
        name = f"openai-compatible:{port}"
        return models.run("screen", "classify", backend=name, model="cpu-model", listing=listing_for(name), settings=self.settings, **kw)
    def assert_degraded(self, result):
        self.assertTrue(not result["ok"] and result["status"] in ("ERROR", "UNAVAILABLE") and result["answer"] is None, result)
    def test_faults_and_slow_drip(self):
        t0 = time.perf_counter()
        self.assert_degraded(self.local_run(self.down_port, timeout=1))
        self.assertLess(time.perf_counter() - t0, 3.0)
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
            self.assert_degraded(self.local_run(stub.port, timeout=0.5))
            self.assertLess(time.perf_counter() - t1, 2.0)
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
                res = self.local_run(stub.port, timeout=0.3)
                self.assertLess(time.perf_counter() - t0, 1.0)
                self.assert_degraded(res)
        for mode in ("drip_body", "drip_headers"):
            with self.subTest(health_mode=mode), LocalStub(mode) as stub, mock.patch.object(models, "SYSTEMONE_URL", f"http://127.0.0.1:{stub.port}"):
                t0 = time.perf_counter()
                listing = models.detect(include_models=False, model_catalog=[], profile_dir=self.root, port_probe=lambda p: p == stub.port)
                self.assertTrue(time.perf_counter() - t0 < 1.8 and "error" not in listing)
                row = next(i for i in listing["backends"] if i["name"] == "systemone")
                self.assertEqual(("UNAVAILABLE", "HEALTH_QUERY_FAILED"), (row["status"], row["reason"]))
class VerdictAuthoritySmoke(ZeroDependencyBase):
    FLIP = {"verdict": "PASS", "status": "PASS", "QA_VERDICT": "PASS", "REVIEW": "PASS", "REJECT": "PASS", "FAIL": "PASS", "probable_mod": "Evil.esp", "culprit": "Evil.esp"}
    def test_transport_translation_advisor_and_ast_importers(self):
        with LocalStub("flip") as stub:
            res = models.run("triage", "crash", backend=f"openai-compatible:{stub.port}", model="cpu-model", listing=listing_for(f"openai-compatible:{stub.port}"), settings=self.settings)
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
        self.assertEqual({"modops.py", "modops_closure.py", "modops_model_translate.py", "modops_vision.py", "modops_worldqa.py"}, importers)
        modops_src = (TOOLS / "modops.py").read_text(encoding="utf-8")
        tree = ast.parse(modops_src)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "go_model_translation"]
        parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        self.assertTrue((calls and all(isinstance(parents[c], ast.Expr) for c in calls)) and ({"run_go", "run_models_command"}) == ({f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and "modops_models" in (ast.get_source_segment(modops_src, f) or "")}))
class RemoteEndpointSmoke(unittest.TestCase):
    def test_non_localhost_non_loopback_and_remote_omp_rejected(self):
        with mock.patch.object(models.socket, "getaddrinfo", side_effect=AssertionError("resolved")), mock.patch.object(models.urllib.request, "build_opener", side_effect=AssertionError("opened")):
            for url in ("http://example.org:80/v1", "http://api.openai.com:443/v1", "http://127.0.0.2:8080/v1", "http://0.0.0.0:8080/v1", "http://10.0.0.5:8080/v1", "http://localhost.evil.example:80", "https://localhost:8080/v1", "http://localhost/v1"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    models._http_json(url, payload={"x": 1}, timeout=1)
        with mock.patch.object(models.socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 8080))]), self.assertRaises(ValueError):
            models.local_url("http://localhost:8080/v1")
        with tempfile.TemporaryDirectory() as folder:
            yml = pathlib.Path(folder) / "models.yml"
            yml.write_text('providers:\n  remote-local:\n    baseUrl: "http://evil.example:80/v1"\n  ok-local:\n    baseUrl: "http://127.0.0.1:8095/v1"\n', encoding="utf-8")
            urls = models._omp_provider_urls(yml)
        self.assertTrue(urls == {"ok-local": "http://127.0.0.1:8095/v1"} and not models._allowed_provider("remote-local", {}, urls) and not models.run("screen", "x", backend="openai-compatible:evil.example", model="m", listing=listing_for("openai-compatible:evil.example"), http_post=lambda *a, **k: self.fail("remote call"))["ok"])
if __name__ == "__main__":
    unittest.main()
