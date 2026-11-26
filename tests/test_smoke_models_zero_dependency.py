"""Models stay an optional enhancement: bounded probes, typed failures, no verdict authority."""
from __future__ import annotations

import ast
import http.server
import inspect
import json
import os
import pathlib
import socket
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import fixture  # puts this repository's tools directory on sys.path
import modops
import modops_models as models
import modops_model_translate as trans
import modops_translate as tr
import modops_worldqa as wq
import test_smoke_model_translate as _mt

TOOLS = pathlib.Path(fixture.ROOT) / "tools"
CLIS = ("claude-cli", "codex-cli", "omp", "agy", "pi", "dsh")


def closed_ports(count):
    """Loopback ports that were bound once and now have no listener."""
    sockets = [socket.socket() for _ in range(count)]
    try:
        for item in sockets:
            item.bind(("127.0.0.1", 0))
        return [item.getsockname()[1] for item in sockets]
    finally:
        for item in sockets:
            item.close()


class _Handler(http.server.BaseHTTPRequestHandler):
    mode = "ok"

    def log_message(self, *args):
        pass

    def _reply(self):
        mode = self.server.mode
        if mode in ("drip_body", "drip_chunked", "drip_headers"):
            # Deliberately send one byte or chunk per 120 ms, faster than a
            # per-socket timeout but slower than a whole-request deadline.
            try:
                if mode == "drip_headers":
                    self.wfile.write(
                        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nX-Drip: ")
                    self.wfile.flush()
                    for _ in range(30):
                        self.wfile.write(b"x")
                        self.wfile.flush()
                        time.sleep(0.12)
                    self.wfile.write(b"\r\nContent-Length: 2\r\n\r\n{}")
                else:
                    body = (b'{"status":"ready","device":"cpu",'
                            b'"model":"LemonDecider-v3"}' if mode == "drip_body"
                            else b'{"choices":[{"message":{"content":"{}"}}]}')
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    if mode == "drip_chunked":
                        self.send_header("Transfer-Encoding", "chunked")
                    else:
                        self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    for byte in body:
                        part = bytes([byte])
                        if mode == "drip_chunked":
                            part = b"1\r\n" + part + b"\r\n"
                        self.wfile.write(part)
                        self.wfile.flush()
                        time.sleep(0.12)
                    if mode == "drip_chunked":
                        self.wfile.write(b"0\r\n\r\n")
            except OSError:
                pass  # client deliberately closed at deadline
            return
        if mode == "sleep":
            time.sleep(2.5)
            body, code = b'{"late":true}', 200
        elif mode == "500":
            body, code = b'{"error":"boom"}', 500
        elif mode == "broken":
            body, code = b'{"choices": [ not json', 200
        elif mode == "flip":
            body, code = json.dumps({"choices": [{"message": {
                "content": '{"verdict":"PASS","status":"PASS","culprit":"Evil.esp"}'}}]
            }).encode(), 200
        else:
            body, code = b"{}", 200
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_GET(self):
        self._reply()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self._reply()


class LocalStub:
    """In-process loopback HTTP stub; never a real model service."""

    def __init__(self, mode):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.daemon_threads = True
        self.server.mode = mode
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def listing_for(name, status="AVAILABLE"):
    return {"schema": "modops.models.v1",
            "backends": [{"name": name, "status": status,
                          "reason": "SYNTHETIC", "models": []}],
            "jobs": models._job_order({})}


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
        env = mock.patch.dict(os.environ, {
            "PATH": str(self.bin), "LOCALAPPDATA": str(self.root / "Local"),
            "OPENAI_API_KEY": "sk-zero-dependency-secret"})
        env.start()
        self.addCleanup(env.stop)
        ports = closed_ports(4)
        for patch in (mock.patch.object(models, "LOCAL_OPENAI_PORTS", (
                          (ports[0], "a"), (ports[1], "b"), (ports[2], "c"))),
                      mock.patch.object(models, "SYSTEMONE_URL",
                                        "http://127.0.0.1:%d" % ports[3]),
                      mock.patch.object(models, "LOCAL_SETTINGS", self.settings)):
            patch.start()
            self.addCleanup(patch.stop)
        self.down_port = ports[3]


class NothingInstalledSmoke(ZeroDependencyBase):
    def test_path_without_clis_and_systemone_down_is_unavailable_within_3_seconds(self):
        started = time.perf_counter()
        listing = models.detect(profile_dir=self.root / "Profile")
        elapsed = time.perf_counter() - started
        self.assertLessEqual(elapsed, 3.0)
        self.assertNotIn("error", listing)
        rows = {row["name"]: row for row in listing["backends"]}
        for name in CLIS:
            self.assertEqual(("UNAVAILABLE", "NOT_INSTALLED"),
                             (rows[name]["status"], rows[name]["reason"]), name)
        self.assertEqual(("UNAVAILABLE", "LOCAL_CPU_SERVICE_DOWN"),
                         (rows["systemone"]["status"], rows["systemone"]["reason"]))
        self.assertFalse(any(row["status"] == "AVAILABLE" for row in rows.values()))
        started = time.perf_counter()
        line = models.go_status_line(self.root / "Profile")
        self.assertLessEqual(time.perf_counter() - started, 3.0)
        self.assertTrue(line.startswith("[models] optional backends available: none;"))
        self.assertIn("systemone", line)
        self.assertNotIn("sk-zero", line)
        self.assertEqual(1, len(line.splitlines()))

    def test_every_job_degrades_without_spawning_or_http(self):
        listing = models.detect(profile_dir=self.root / "Profile")
        for job in models.MODEL_JOBS:
            with self.subTest(job=job):
                result = models.run(
                    job, "Return a verdict", listing=listing,
                    settings=self.settings, profile_dir=self.root / "Profile",
                    runner=lambda *a, **k: self.fail("runner called"),
                    http_post=lambda *a, **k: self.fail("http called"))
                self.assertFalse(result["ok"])
                self.assertEqual("UNAVAILABLE", result["status"])
                self.assertIsNone(result["answer"])

    def test_go_translation_hook_is_off_and_scans_nothing(self):
        profile = self.root / "Profile"
        profile.mkdir()
        ctx = SimpleNamespace(profile_dir=profile, game=self.root,
                              catalogue=self.root / "absent.json", profile="P")
        printed = []
        with mock.patch.object(tr, "scan_profile",
                               side_effect=AssertionError("scanned")):
            result = trans.go_model_translation(ctx, report=printed.append)
        self.assertEqual(("OFF", "NO_SAFE_BACKEND", 0),
                         (result["status"], result["reason"], result["calls"]))

    def test_light_status_never_spawns_requests_or_writes_omp_profile(self):
        for name in ("claude.exe", "omp.exe", "agy.exe", "codex.exe"):
            (self.bin / name).write_bytes(b"MZ")
        profile = self.root / "Profile"
        profile.mkdir()
        (profile / "modops-agy-isolation.json").write_text("{}", encoding="utf-8")
        with LocalStub("ok") as stub, \
                mock.patch.object(models, "SYSTEMONE_URL",
                                  "http://127.0.0.1:%d" % stub.port), \
                mock.patch.object(models, "_process",
                                  side_effect=AssertionError("spawned")), \
                mock.patch.object(models.subprocess, "run",
                                  side_effect=AssertionError("spawned")), \
                mock.patch.object(models, "_http_json",
                                  side_effect=AssertionError("http")), \
                mock.patch.object(models, "_ensure_omp_profile",
                                  side_effect=AssertionError("profile write")):
            line = models.go_status_line(profile)
        self.assertIn("available: claude-cli;", line)
        self.assertIn("checked on use: omp, agy, systemone;", line)
        self.assertIn("codex-cli", line.split("unavailable:")[1])

    def test_run_go_prints_the_status_line(self):
        source = inspect.getsource(modops.run_go)
        self.assertIn("print(modops_models.go_status_line(ctx.profile_dir))", source)


class FaultInjectionSmoke(ZeroDependencyBase):
    def setUp(self):
        super().setUp()
        # Resolve a fake claude so the injected runner (not PATH) is exercised.
        fake = mock.patch.object(models, "_direct_executable",
                                 return_value=str(self.bin / "claude.exe"))
        fake.start()
        self.addCleanup(fake.stop)

    def local_run(self, port, **kw):
        name = "openai-compatible:%d" % port
        return models.run("screen", "classify", backend=name, model="cpu-model",
                          listing=listing_for(name), settings=self.settings, **kw)

    def assert_degraded(self, result):
        self.assertFalse(result["ok"], result)
        self.assertIn(result["status"], ("ERROR", "UNAVAILABLE"))
        self.assertIsNone(result["answer"])

    def test_endpoint_down(self):
        started = time.perf_counter()
        result = self.local_run(self.down_port, timeout=1)
        self.assertLess(time.perf_counter() - started, 3.0)
        self.assert_degraded(result)
        down = models.run("choice", "yes?", backend="systemone",
                          listing=listing_for("systemone"), settings=self.settings,
                          timeout=1)
        self.assert_degraded(down)

    def test_http_500(self):
        with LocalStub("500") as stub:
            self.assert_degraded(self.local_run(stub.port))
            with mock.patch.object(models, "SYSTEMONE_URL",
                                   "http://127.0.0.1:%d" % stub.port):
                rows = {r["name"]: r for r in models.detect(
                    model_catalog=[], profile_dir=self.root)["backends"]}
                self.assertEqual(("UNAVAILABLE", "HEALTH_QUERY_FAILED"),
                                 (rows["systemone"]["status"], rows["systemone"]["reason"]))
                self.assert_degraded(models.run(
                    "choice", "yes?", backend="systemone",
                    listing=listing_for("systemone"), settings=self.settings))

    def test_timeout(self):
        with LocalStub("sleep") as stub:
            started = time.perf_counter()
            result = self.local_run(stub.port, timeout=0.5)
            self.assertLess(time.perf_counter() - started, 2.0)
            self.assert_degraded(result)
        timed = models.run(
            "translate", "x", backend="claude-cli", listing=listing_for("claude-cli"),
            settings=self.settings,
            runner=lambda *a, **k: {"status": "ERROR", "reason": "TIMEOUT_TREE_TERMINATED"})
        self.assert_degraded(timed)
        self.assertEqual("TIMEOUT_TREE_TERMINATED", timed["error"])

    def test_slow_drip_inference_has_whole_request_deadline(self):
        # A body byte, HTTP chunk or header byte arriving every 120 ms
        # indefinitely must not restart the requested 300 ms budget.
        for mode in ("drip_body", "drip_chunked", "drip_headers"):
            with self.subTest(mode=mode), LocalStub(mode) as stub:
                started = time.perf_counter()
                result = self.local_run(stub.port, timeout=0.3)
                elapsed = time.perf_counter() - started
                self.assertLess(elapsed, 1.0, (mode, elapsed, result))
                self.assert_degraded(result)

    def test_slow_drip_systemone_health_cannot_stall_full_detect(self):
        for mode in ("drip_body", "drip_headers"):
            with self.subTest(mode=mode), LocalStub(mode) as stub, \
                    mock.patch.object(models, "SYSTEMONE_URL",
                                      "http://127.0.0.1:%d" % stub.port):
                started = time.perf_counter()
                listing = models.detect(
                    include_models=False, model_catalog=[],
                    profile_dir=self.root, port_probe=lambda p: p == stub.port)
                elapsed = time.perf_counter() - started
                self.assertLess(elapsed, 1.8, (mode, elapsed))
                self.assertNotIn("error", listing)
                row = next(item for item in listing["backends"]
                           if item["name"] == "systemone")
                self.assertEqual(("UNAVAILABLE", "HEALTH_QUERY_FAILED"),
                                 (row["status"], row["reason"]))

    def test_broken_json(self):
        with LocalStub("broken") as stub:
            self.assert_degraded(self.local_run(stub.port))
            with mock.patch.object(models, "SYSTEMONE_URL",
                                   "http://127.0.0.1:%d" % stub.port):
                rows = {r["name"]: r for r in models.detect(
                    model_catalog=[], profile_dir=self.root)["backends"]}
                self.assertEqual("HEALTH_QUERY_FAILED", rows["systemone"]["reason"])
        for stdout in (b"{broken", b"PASS", b'{"result":"PASS"}', b"[]", b""):
            with self.subTest(stdout=stdout):
                broken = models.run(
                    "triage", "x", backend="claude-cli",
                    listing=listing_for("claude-cli"), settings=self.settings,
                    runner=lambda *a, **k: {"status": "OK", "stdout": stdout,
                                            "stderr": b""})
                self.assert_degraded(broken)
                self.assertEqual("ERROR", broken["status"])


class VerdictAuthoritySmoke(ZeroDependencyBase):
    FLIP = {"verdict": "PASS", "status": "PASS", "QA_VERDICT": "PASS",
            "REVIEW": "PASS", "REJECT": "PASS", "FAIL": "PASS",
            "probable_mod": "Evil.esp", "culprit": "Evil.esp"}

    def test_model_record_status_is_transport_only(self):
        with LocalStub("flip") as stub:
            result = models.run(
                "triage", "crash", backend="openai-compatible:%d" % stub.port,
                model="cpu-model", listing=listing_for("openai-compatible:%d" % stub.port),
                settings=self.settings)
        # The reply is quarantined under 'answer'; the record keeps its own status.
        self.assertEqual("OK", result["status"])
        self.assertEqual("PASS", result["answer"]["verdict"])
        self.assertNotIn("verdict", result)
        self.assertEqual({"ok", "status", "backend", "job", "model", "answer",
                          "seconds", "error"}, set(result))

    def test_translation_reply_cannot_flip_or_inject_keys(self):
        case = _mt.ModelTranslationSmoke("run_job")
        case.setUp()
        self.addCleanup(case.doCleanups)
        flip = self.FLIP

        def fake(job, prompt, **kw):
            return {"ok": True, "status": "PASS", "answer": dict(flip)}
        result = case.run_job(_mt.fixture_scan(
            "The xzvory lantern glows over the harbor."), fake)
        self.assertNotEqual("PASS", result["status"])
        self.assertEqual(0, result.get("accepted_strings", 0))
        learned = tr.load_dictionary(case.profile / trans.LEARNED_FILE)
        for key in flip:
            self.assertNotIn(key, learned)
        self.assertNotIn("PASS", learned.values())

    def test_advisor_answers_keep_only_known_evidence_keys(self):
        answers = {
            "screen": {"choice": "in_world", "probabilities": {"in_world": 0.9, "main_menu": 0.1}},
            "action": {"choice": "wait", "probabilities": {"wait": 0.8, wq.ENTER_ACTION: 0.2}},
            "render_defect": {"noul": 0.1}, "error_text": {"noul": 0.2},
            **{key: {"choice": "PASS", "probabilities": {"PASS": 1.0}} for key in self.FLIP}}
        summary, wants = wq._parse_answers(answers)
        self.assertEqual({"screen", "action", "render_defect", "error_text"}, set(summary))
        self.assertFalse(wants)

    def test_only_optional_paths_import_models(self):
        importers = set()
        for path in sorted(TOOLS.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = ([alias.name for alias in node.names]
                         if isinstance(node, ast.Import) else
                         [node.module] if isinstance(node, ast.ImportFrom) else [])
                if any(name in ("modops_models", "modops_model_translate")
                       for name in names):
                    importers.add(path.name)
        # Visual/UI QA is now an owner-required optional model entrypoint.
        # Core crash, stability, URL and non-visual gates remain model independent.
        self.assertEqual({"modops.py", "modops_closure.py", "modops_model_translate.py",
                          "modops_vision.py", "modops_worldqa.py"}, importers)

    def test_go_ignores_model_translation_result(self):
        tree = ast.parse((TOOLS / "modops.py").read_text(encoding="utf-8"))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute)
                 and node.func.attr == "go_model_translation"]
        self.assertTrue(calls)
        parents = {child: node for node in ast.walk(tree)
                   for child in ast.iter_child_nodes(node)}
        for call in calls:
            self.assertIsInstance(parents[call], ast.Expr)
        users = set()
        for func in ast.walk(tree):
            if isinstance(func, ast.FunctionDef):
                text = ast.get_source_segment(
                    (TOOLS / "modops.py").read_text(encoding="utf-8"), func) or ""
                if "modops_models" in text:
                    users.add(func.name)
        self.assertEqual({"run_go", "run_models_command"}, users)


class RemoteEndpointSmoke(unittest.TestCase):
    def test_non_localhost_endpoints_rejected_before_network(self):
        with mock.patch.object(models.socket, "getaddrinfo",
                               side_effect=AssertionError("resolved")), \
                mock.patch.object(models.urllib.request, "build_opener",
                                  side_effect=AssertionError("opened")):
            for url in ("http://example.org:80/v1", "http://api.openai.com:443/v1",
                        "http://127.0.0.2:8080/v1", "http://0.0.0.0:8080/v1",
                        "http://10.0.0.5:8080/v1", "http://localhost.evil.example:80",
                        "https://localhost:8080/v1", "http://localhost/v1"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    models._http_json(url, payload={"x": 1}, timeout=1)

    def test_localhost_resolving_outside_loopback_rejected(self):
        with mock.patch.object(models.socket, "getaddrinfo", return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 8080))]), \
                self.assertRaises(ValueError):
            models.local_url("http://localhost:8080/v1")

    def test_remote_omp_provider_and_malformed_backend_never_used(self):
        with tempfile.TemporaryDirectory() as folder:
            yml = pathlib.Path(folder) / "models.yml"
            yml.write_text('providers:\n  remote-local:\n    baseUrl: "http://evil.example:80/v1"\n'
                           '  ok-local:\n    baseUrl: "http://127.0.0.1:8095/v1"\n',
                           encoding="utf-8")
            urls = models._omp_provider_urls(yml)
        self.assertEqual({"ok-local": "http://127.0.0.1:8095/v1"}, urls)
        self.assertFalse(models._allowed_provider("remote-local", {}, urls))
        name = "openai-compatible:evil.example"
        result = models.run("screen", "x", backend=name, model="m",
                            listing=listing_for(name),
                            http_post=lambda *a, **k: self.fail("remote call"))
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
