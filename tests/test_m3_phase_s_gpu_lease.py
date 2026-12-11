"""M3 Phase S guards (paid-API dual gate, header/harness/YAML/env) and the GPU lease + Ollama handoff."""
import http.server, json, os, socket, sys, tempfile, threading, unittest, urllib.error, uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops_hostlock as hl
import modops_models as models
from modops_shared import owner_record

GIB = hl.GIB


def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ReExports(unittest.TestCase):
    def test_hostlock_owns_and_models_reexports(self):
        for name in ("GpuLease", "handoff_gpu_to_skyrim", "grant_gpu_stage", "vram_floor_ok", "ModelGuardError", "NoRedirect"):
            self.assertIs(getattr(hl, name), getattr(models, name), name)
        self.assertTrue(hasattr(models.socket, "getaddrinfo") and hasattr(models.urllib.request, "build_opener"))


class PaidApiGateTests(unittest.TestCase):
    ENV = {"MODOPS_ALLOW_PAID_API": "1", "ACME_API_KEY": "sk-secret-123"}

    def gate(self, url="https://api.acme.test/v1", **kw):
        return models.enforce_paid_api_dual_gate(url, **{"allow_paid": True, "api_key_env": "ACME_API_KEY", "global_allow_paid": True, "env_map": dict(self.ENV), **kw})

    def blocked(self, reason, fn, *a, **kw):
        with self.assertRaises(models.ModelGuardError) as cm:
            fn(*a, **kw)
        self.assertEqual(reason, cm.exception.reason)
        self.assertNotIn("sk-secret", f"{cm.exception} {cm.exception.status}")
        return cm.exception

    def test_vector1_both_gates_required(self):
        self.assertEqual(("https://api.acme.test/v1", False, "ACME_API_KEY"), self.gate())
        for kw in ({"global_allow_paid": False}, {"allow_paid": False}, {"allow_paid": 1}, {"env_map": {"ACME_API_KEY": "k"}},
                   {"env_map": {"MODOPS_ALLOW_PAID_API": "1"}}, {"env_map": dict(self.ENV, ACME_API_KEY="")},
                   {"api_key_env": "PATH", "env_map": dict(self.ENV, PATH="x")}, {"api_key_env": "acme_key"},
                   {"runtime_opt_in": False}, {"api_key_env": None}):
            with self.subTest(kw):
                self.assertEqual("PAID_API_BLOCKED", self.blocked("PAID_API_DUAL_GATE_BLOCKED", self.gate, **kw).status)
        self.blocked("PAID_API_DUAL_GATE_BLOCKED", self.gate, "http://api.acme.test/v1")
        self.assertNotIn("sk-secret", repr(self.gate()))

    def test_vector2_loopback_key_egress(self):
        for host in ("127.0.0.1:11434", "localhost:8000", "[::1]:8000"):
            url = f"http://{host}/v1"
            with self.subTest(host):
                self.blocked("LOOPBACK_API_KEY_EGRESS_BLOCKED", self.gate, url, global_allow_paid=False)
                self.assertEqual((url, True, ""), self.gate(url, api_key_env=""))
                self.assertEqual((url, True, "ACME_API_KEY"), self.gate(url))
        hdrs = models.safe_request_headers({"Authorization": "Bearer sk-secret", "x-api-key": "k", "X-Goog-Api-Key": "g"}, "127.0.0.1:11434")
        self.assertFalse({"authorization", "x-api-key", "x-goog-api-key"} & {k.casefold() for k in hdrs})
        self.assertIn("Authorization", models.safe_request_headers({"Authorization": "Bearer x"}, "h", keep_auth=True))

    def test_provider_auth_keeps_ssrf_checks_and_positional_contract(self):
        self.assertEqual("PAID_API_BLOCKED", self.blocked("PAID_API_PROVIDER_NO_OWNER_APPROVAL", models._provider_auth, "https://api.example.com/v1", False, "").status)
        for bad in ("https://169.254.169.254/v1", "https://10.0.0.1/v1", "http://api.acme.test/v1", "https://u:p@api.acme.test/v1", "http://127.0.0.2:8080/v1"):
            with self.subTest(bad), self.assertRaises(ValueError):
                models._provider_auth(bad, True, "ACME_API_KEY", global_allow_paid=True)
        with mock.patch.dict(os.environ, self.ENV):
            self.blocked("PAID_API_DUAL_GATE_BLOCKED", models._provider_auth, "https://api.acme.test/v1", True, "ACME_API_KEY")
            self.blocked("LOOPBACK_API_KEY_EGRESS_BLOCKED", models._provider_auth, "http://127.0.0.1:11434", False, "ACME_API_KEY")
            self.assertEqual(("https://api.acme.test/v1", False, "sk-secret-123"), models._provider_auth("https://api.acme.test/v1", True, "ACME_API_KEY", global_allow_paid=True))
            self.assertEqual(("http://127.0.0.1:11434", True, ""), models._provider_auth("http://127.0.0.1:11434"))

    def test_call_provider_sends_key_only_through_both_gates(self):
        entry, calls = {"protocol": "openai", "base_url": "https://api.acme.test/v1", "model": "m", "allow_paid": True, "api_key_env": "ACME_API_KEY"}, []
        post = lambda url, **kw: calls.append(kw["headers"]) or {"choices": [{"message": {"content": '{"ok": true}'}}]}  # noqa: E731
        with mock.patch.dict(os.environ, self.ENV):
            self.blocked("PAID_API_DUAL_GATE_BLOCKED", models.call_provider, entry, "x", http_post=post)
            self.assertEqual([], calls)
            self.assertEqual({"ok": True}, models.call_provider({**entry, "global_allow_paid": True}, "x", http_post=post))
        self.assertEqual("Bearer sk-secret-123", calls[-1]["Authorization"])
        rows = models._provider_entries({"allow_paid": True, "providers": [dict(entry, id="acme")]})
        self.assertTrue(rows[0]["provider_config"]["global_allow_paid"])

    def test_vector3_header_smuggling_blocked_in_http_json(self):
        for hdrs in ({"Host": "evil"}, {"host": "evil"}, {"Transfer-Encoding": "chunked"}, {"CONTENT-LENGTH": "0"}, {"Connection": "keep-alive"},
                     {"X-A": "1", "x-a": "2"}, {"X-A": "1\r\nHost: evil"}, {"Proxy-Authorization": "x"}, {"Upgrade": "h2c"}):
            with self.subTest(hdrs):
                self.blocked("HEADER_SMUGGLING_BLOCKED", models.safe_request_headers, hdrs, "api.test")
                with mock.patch.object(models.http.client, "HTTPConnection", side_effect=AssertionError("connected")):
                    self.blocked("HEADER_SMUGGLING_BLOCKED", models._http_json, f"http://127.0.0.1:{closed_port()}/v1", payload={}, headers=hdrs, timeout=1)
        got = models.safe_request_headers({"content-type": "text/plain", "Accept": "*/*", "X-Trace": "1"}, "api.test:443")
        self.assertEqual(["X-Trace", "Host", "Content-Type", "Accept", "Connection"], list(got))
        self.assertEqual("application/json", got["Content-Type"])

    def test_vector4_harness_needs_isolation_and_a_real_no_tools_flag(self):
        unsafe, ok = ("UNSAFE_TOOLS", "TOOLS_NOT_DISABLED"), {"tool_isolation": "documented_no_tools"}
        self.assertEqual(unsafe, models.harness_tools_disabled({"allow_custom_harness": True}, ["agent", "--no-tools"]))
        self.assertEqual(unsafe, models.harness_tools_disabled({**ok, "allow_custom_harness": True}, ["agent"]))
        for argv in (["agent", "--tools=bash"], ["agent", "--sandbox"], ["agent", "--sandbox", "danger-full-access"], ["agent", "read-only", "--sandbox"],
                     ["agent", "--sandbox=danger-full-access"]):
            self.assertEqual(unsafe, models.harness_tools_disabled(ok, argv), argv)
        for argv in (["agent", "--no-tools"], ["agent", "--tools="], ["agent", "--sandbox=read-only"], ["agent", "--sandbox", "read-only", "-p"]):
            self.assertIsNone(models.harness_tools_disabled(ok, argv), argv)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp, "agent.exe")
            exe.write_bytes(b"MZ")
            rows = {r["name"]: r for r in models._harness_entries({"harnesses": [
                {"name": "custom", "executable": str(exe), "argv": [str(exe), "--no-tools"], "allow_custom_harness": True},
                {"name": "bare", "executable": str(exe), "argv": [str(exe), "--sandbox", "danger-full-access"], **ok},
                {"name": "safe", "executable": str(exe), "argv": [str(exe), "--sandbox", "read-only"], **ok}]})}
        self.assertEqual(("UNSAFE_TOOLS", "UNSAFE_TOOLS", "AVAILABLE"), tuple(rows[f"harness:{n}"]["status"] for n in ("custom", "bare", "safe")))

    def test_vector5_child_env_keeps_oauth_profile_and_drops_secrets(self):
        env = {"PATH": "p", "USERPROFILE": "u", "APPDATA": "a", "LOCALAPPDATA": "l", "HOME": "h", "ANTHROPIC_API_KEY": "s1",
               "OPENAI_BASE_URL": "s2", "GH_TOKEN": "s3", "MODOPS_ALLOW_PAID_API": "1", "GEMINI_API_KEY": "s4", "OPENROUTER_KEY": "s5"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual({"PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME", "PYTHONDONTWRITEBYTECODE", "NO_COLOR"}, set(models._safe_environment()))

    def test_vector6_yaml_subset_and_seed_wiring(self):
        ok = ["providers:", "  ollama-local:", "    baseUrl: http://127.0.0.1:11434/v1", "    api: openai-chat", "    models:",
              "      - id: qwen3", "        input:", "          - text", "  vllm-local:", "    baseUrl: http://127.0.0.1:8000/v1", "# c"]
        self.assertIsNone(models.yaml_subset_guard(ok))
        self.assertIsNone(models.yaml_subset_guard(["providers:", "  {}"]))
        quoted = ok[:3] + ['    host: "[http://[::1]:11434]"', "    alt: '[::1] # not a comment'", "    tags: []", "    extra: {}"]
        self.assertIsNone(models.yaml_subset_guard(quoted))
        for bad in ("models: {a: 1}", "  models: [a, b]", "  url: \"open", "  - [a]", "  key: [] x", "  key: |", "  key: >-", "  url: &anchor http://x", "  url: *anchor",
                    "  url: !!python/object x", "\tbaseUrl: x", "  baseUrl: x\r", "&a key: 1"):
            with self.subTest(bad):
                self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models.yaml_subset_guard, ["providers:", "  p-local:", "    " + bad.lstrip(" \t")]
                             if not bad.startswith("\t") else ["providers:", bad])
        self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models.yaml_subset_guard, ok + ["  ollama-local:"])
        with tempfile.TemporaryDirectory() as tmp:
            yml = Path(tmp, "models.yml")
            yml.write_text("providers:\n  ollama-local:\n    baseUrl: http://127.0.0.1:11434/v1\n    models: {a: 1}\n", encoding="utf-8")
            self.blocked("LOCAL_PROVIDER_YAML_UNSAFE", models._local_provider_seed, yml)
            yml.write_text(models._local_provider_seed(Path(tmp, "missing.yml")), encoding="utf-8")
            self.assertEqual("providers:\n  {}\n", models._local_provider_seed(yml))


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {"/api/tags": {"models": [{"name": "qwen3:8b"}, {"name": "bad name;rm"}]}, "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 0}]}}

    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://93.184.216.34/api/tags")
            self.end_headers()
            return
        body = json.dumps(self.routes.get(self.path, {})).encode()
        self.send_response(200 if self.path in self.routes else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(case):
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(server.server_close)
    case.addCleanup(server.shutdown)
    return server


class LocalHealthTests(unittest.TestCase):
    def fake(self, routes):
        calls = []

        def get(url):
            calls.append(url)
            if isinstance(routes, Exception):
                raise routes
            return routes["/" + url.split("/", 3)[3]]
        return get, calls

    def test_ollama_gate(self):
        busy = {"/api/tags": {"models": [{"name": "qwen3:8b"}]}, "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 6 << 30}]}}
        idle = {"/api/tags": busy["/api/tags"], "/api/ps": {"models": [{"name": "qwen3:8b", "size_vram": 0}]}}
        cfg, probe = {"model": "qwen3:8b", "cpu_only_models": ["qwen3:8b"]}, models.probe_local_llm_health
        get, calls = self.fake(busy)
        self.assertEqual("GPU_RESERVED_VRAM_ACTIVE", probe(11434, "ollama", config=cfg, skyrim_active=True, http_get=get)["reason"])
        self.assertTrue(all(u.startswith("http://127.0.0.1:11434/") for u in calls))
        self.assertEqual("AVAILABLE", probe(11434, "ollama", config=cfg, skyrim_active=True, http_get=self.fake(idle)[0])["status"])
        self.assertEqual("GPU_RESERVED_VRAM_ACTIVE", probe(11434, "ollama", config={"model": "qwen3:8b"}, http_get=self.fake(idle)[0])["reason"])
        offline = dict(cfg, allow_offline_local_gpu=True, cpu_only_models=[])
        self.assertEqual("LOCAL_OLLAMA_HEALTHY", probe(11434, "ollama", config=offline, http_get=self.fake(busy)[0])["reason"])
        self.assertEqual("GPU_RESERVED_VRAM_ACTIVE", probe(11434, "ollama", config=offline, skyrim_active=True, http_get=self.fake(busy)[0])["reason"])
        self.assertEqual("LOCAL_MODEL_MISSING", probe(11434, "ollama", config=offline, model="llama", http_get=self.fake(busy)[0])["reason"])

    def test_vllm_and_failures(self):
        routes, probe = {"/health": {}, "/v1/models": {"data": [{"id": "qwen"}]}}, models.probe_local_llm_health
        self.assertEqual("GPU_RESERVED_CPU_ONLY_UNVERIFIED", probe(8000, "vllm", config={"model": "qwen"}, http_get=self.fake(routes)[0])["reason"])
        self.assertEqual("LOCAL_VLLM_HEALTHY", probe(8000, "vllm", config={"model": "qwen", "allow_offline_local_gpu": True}, http_get=self.fake(routes)[0])["reason"])
        self.assertEqual("LOCAL_LLM_UNREACHABLE", probe(8000, "vllm", http_get=self.fake(OSError("refused"))[0])["reason"])
        self.assertEqual("LOCAL_LLM_KIND_UNKNOWN", probe(1, "llamafile")["reason"])
        with self.assertRaises(models.ModelGuardError):
            hl._loopback_json("http://localhost:11434/api/tags")  # names can rebind; only the literal loopback IP is used
        self.assertEqual(0.8, hl.PROBE_TIMEOUT_S)

    def test_real_loopback_server_no_redirect_proxy_and_selector_filter(self):
        server = serve(self)
        port = server.server_address[1]
        got = models.probe_local_llm_health(port, "ollama", config={"allow_offline_local_gpu": True})
        self.assertEqual(("AVAILABLE", ["qwen3:8b"]), (got["status"], got["models"]))
        with self.assertRaises(OSError):
            hl._loopback_json(f"http://127.0.0.1:{port}/redirect")
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://10.255.255.1:9", "http_proxy": "http://10.255.255.1:9", "NO_PROXY": "", "no_proxy": ""}):
            self.assertEqual(["qwen3:8b"], [m["name"] for m in hl._loopback_json(f"http://127.0.0.1:{port}/api/ps")["models"]])

    def test_evict_sends_keep_alive_zero(self):
        post = mock.Mock()
        hl.evict_ollama(11434, ["qwen3:8b", "gemma"], http_post=post)
        self.assertEqual([mock.call("http://127.0.0.1:11434/api/generate", {"model": "qwen3:8b", "keep_alive": 0}),
                          mock.call("http://127.0.0.1:11434/api/generate", {"model": "gemma", "keep_alive": 0})], post.call_args_list)


class GpuLeaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.mutex = Path(tmp.name), f"Local\\DBW_GpuLeaseTest_{uuid.uuid4().hex}"
        self.lock = self.root / "modops" / "gpu_lease.lock"
        self.assertEqual("Local\\DBW_GPU_MUTEX_v1", hl.GPU_MUTEX)

    def holder(self): return json.loads(self.lock.read_text(encoding="utf-8"))

    def abandon(self):
        """A thread takes the named mutex and exits without releasing it: WAIT_ABANDONED for the next waiter."""
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype, k32.CreateMutexW.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        k32.WaitForSingleObject.argtypes, k32.CloseHandle.argtypes = (ctypes.c_void_p, ctypes.c_uint32), (ctypes.c_void_p,)
        k32.OpenThread.restype, k32.OpenThread.argtypes, dead = ctypes.c_void_p, (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32), []

        def grab():
            h = k32.CreateMutexW(None, False, self.mutex)
            self.assertEqual(0, k32.WaitForSingleObject(h, 0))
            k32.CloseHandle(h)  # the name lives on through the test's own handle below
            dead.append(k32.OpenThread(0x00100000, False, k32.GetCurrentThreadId()))  # SYNCHRONIZE handle: 3.12 join() returns before the OS thread ends
            self.addCleanup(k32.CloseHandle, dead[0])
        keep = k32.CreateMutexW(None, False, self.mutex)
        self.addCleanup(k32.CloseHandle, keep)
        t = threading.Thread(target=grab)
        t.start()
        t.join()
        self.assertEqual(0, k32.WaitForSingleObject(dead[0], 10_000))  # the mutex is abandoned only once the OS thread is gone; under load that lags join()

    def test_zero_overlap_and_owner_record(self):
        with hl.GpuLease(self.root, "ollama", mutex_name=self.mutex):
            self.assertEqual({"holder": "ollama", **owner_record()}, self.holder())
            with self.assertRaises(hl.ModelGuardError) as cm:
                hl.GpuLease(self.root, "DynDOLODx64.exe", mutex_name=self.mutex).__enter__()
            self.assertEqual("GPU_LEASE_BUSY", cm.exception.status)
            self.assertEqual("ollama", self.holder()["holder"])
        self.assertFalse(self.lock.exists())
        with hl.GpuLease(self.root, "SkyrimSE.exe", mutex_name=self.mutex):
            self.assertEqual("SkyrimSE.exe", self.holder()["holder"])

    def test_concurrent_threads_never_overlap(self):
        active, peak, guard = [0], [0], threading.Lock()

        def worker():
            for _ in range(20):
                try:
                    with hl.GpuLease(self.root, threading.current_thread().name, mutex_name=self.mutex):
                        with guard:
                            active[0] += 1
                            peak[0] = max(peak[0], active[0])
                        with guard:
                            active[0] -= 1
                except hl.ModelGuardError:
                    pass
        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(1, peak[0])

    def test_live_owner_file_is_never_deleted(self):
        """Session-0 runner and desktop take different Local mutexes: only a gone owner's file may be removed."""
        self.lock.parent.mkdir(parents=True)
        for record in ({"holder": "desktop", **owner_record()}, {"holder": "legacy, no pid"}):
            self.lock.write_text(json.dumps(record), encoding="utf-8")
            with self.subTest(record), self.assertRaises(hl.ModelGuardError) as cm:
                hl.GpuLease(self.root, "runner", mutex_name=self.mutex).__enter__()
            self.assertEqual(("GPU_LEASE_BUSY", record), (cm.exception.status, self.holder()))
        with mock.patch.object(hl, "owner_gone", return_value=True) as gone, hl.GpuLease(self.root, "fresh", mutex_name=self.mutex):
            self.assertEqual("fresh", self.holder()["holder"])
        gone.assert_called_once_with({"holder": "legacy, no pid"})

    @unittest.skipUnless(os.name == "nt", "named mutexes are Windows-only")
    def test_abandoned_mutex_evicts_and_clears_even_a_live_owner_file(self):
        self.lock.parent.mkdir(parents=True)
        self.lock.write_text(json.dumps({"holder": "crashed DynDOLOD", **owner_record()}), encoding="utf-8")
        evicted = []
        self.abandon()
        with hl.GpuLease(self.root, "fresh", mutex_name=self.mutex, on_abandoned=lambda: evicted.append(1)) as lease:
            self.assertTrue(lease.abandoned)
            self.assertEqual("fresh", self.holder()["holder"])
        self.assertEqual([1], evicted)
        with hl.GpuLease(self.root, "next", mutex_name=self.mutex) as again:  # released, not abandoned twice
            self.assertFalse(again.abandoned)

    @unittest.skipUnless(os.name == "nt", "named mutexes are Windows-only")
    def test_dirty_eviction_failure_still_releases_mutex(self):
        self.abandon()

        def boom():
            raise hl.ModelGuardError("UNAVAILABLE", "EVICT_FAILED")
        with self.assertRaisesRegex(hl.ModelGuardError, "EVICT_FAILED"):
            hl.GpuLease(self.root, "x", mutex_name=self.mutex, on_abandoned=boom).__enter__()
        with hl.GpuLease(self.root, "after", mutex_name=self.mutex):
            pass
        self.assertEqual(0x80, hl.WAIT_ABANDONED)

    def test_dead_owner_file_counts_as_dirty_gpu(self):
        self.lock.parent.mkdir(parents=True)
        self.lock.write_text(json.dumps({"holder": "crashed TexGen", "pid": 1}), encoding="utf-8")
        evicted = []
        with mock.patch.object(hl, "owner_gone", return_value=True), \
                hl.GpuLease(self.root, "fresh", mutex_name=self.mutex, on_abandoned=lambda: evicted.append(1)) as lease:
            self.assertEqual((True, "fresh"), (lease.abandoned, self.holder()["holder"]))
        self.assertEqual([1], evicted)
        with mock.patch.object(hl, "owner_gone", side_effect=AssertionError("no file, no owner check")), \
                hl.GpuLease(self.root, "clean", mutex_name=self.mutex, on_abandoned=lambda: evicted.append(2)) as lease:
            self.assertFalse(lease.abandoned)
        self.assertEqual([1], evicted)

    def test_exit_releases_even_when_the_lock_file_cannot_be_removed(self):
        lease = hl.GpuLease(self.root, "x", mutex_name=self.mutex).__enter__()
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("locked")), self.assertRaises(PermissionError):
            lease.__exit__(None, None, None)
        self.assertNotIn(self.mutex, hl._HELD)
        self.assertIsNone(lease._h)
        self.lock.unlink()
        with hl.GpuLease(self.root, "after", mutex_name=self.mutex):
            pass

    def test_grant_evicts_first_then_checks_vram_floor(self):
        order, total, stage_min = [], 24 * GIB, 8 * GIB
        floor = stage_min + int(0.15 * total)
        query = lambda free: lambda: (order.append("query"), (free, total))[1]  # noqa: E731
        lease = hl.grant_gpu_stage(self.root, "TexGenx64.exe", stage_min, vram_query=query(floor), evict=lambda: order.append("evict"), mutex_name=self.mutex)
        self.assertEqual(["evict", "query"], order)
        lease.__exit__(None, None, None)
        for vram, reason in ((query(floor - 1), "VRAM_FLOOR"), (lambda: None, "VRAM_UNVERIFIED")):
            with self.assertRaises(hl.ModelGuardError) as cm:
                hl.grant_gpu_stage(self.root, "TexGenx64.exe", stage_min, vram_query=vram, mutex_name=self.mutex)
            self.assertEqual(reason, cm.exception.reason)
        with hl.GpuLease(self.root, "next", mutex_name=self.mutex):  # the refused grant released its lease
            pass
        self.assertTrue(hl.vram_floor_ok(4 * GIB, 8 * GIB, 2 * GIB))
        self.assertFalse(hl.vram_floor_ok(4 * GIB - 1, 8 * GIB, 2 * GIB))

    @unittest.skipUnless(os.name == "nt", "named mutexes are Windows-only")
    def test_grant_passes_evict_as_on_abandoned_and_evicts_once(self):
        self.abandon()
        evicted = []
        lease = hl.grant_gpu_stage(self.root, "DynDOLODx64.exe", 0, vram_query=lambda: (20 * GIB, 24 * GIB), evict=lambda: evicted.append(1), mutex_name=self.mutex)
        self.assertTrue(lease.abandoned and lease.on_abandoned is not None)
        lease.__exit__(None, None, None)
        self.assertEqual([1], evicted)


class HandoffTests(unittest.TestCase):
    def handoff(self, ps_rows, vram, timeout_s=6.0, **kw):
        now, posts, rows, use = [0.0], [], iter(ps_rows), iter(vram)

        def get(url):
            row = next(rows)
            if isinstance(row, Exception):
                raise row
            return {"models": row}
        got = hl.handoff_gpu_to_skyrim(11434, vram_usage=lambda: next(use), http_get=get, http_post=lambda url, body: posts.append(body),
                                       timeout_s=timeout_s, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s), **kw)
        return got, posts, now[0]

    def test_waits_for_empty_ps_then_floor_ignoring_desktop_churn(self):
        loaded, ok = [{"name": "qwen3:8b"}], (12 * GIB, 24 * GIB)
        got, posts, waited = self.handoff([loaded, loaded, [], []], [(3 * GIB, 24 * GIB), (10 * GIB, 24 * GIB)])
        self.assertEqual(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": ["qwen3:8b"]}, [{"model": "qwen3:8b", "keep_alive": 0}]), (got, posts))
        self.assertEqual(2 * hl.HANDOFF_POLL_S, waited)
        self.assertEqual("GPU_HANDED_OFF", self.handoff([loaded, []], [ok])[0]["status"])  # free VRAM below a pre-handoff level is irrelevant
        self.assertEqual("GPU_HANDED_OFF", self.handoff([[], []], [])[0]["status"])  # nothing resident: no VRAM probe
        self.assertEqual("GPU_HANDED_OFF", self.handoff([loaded, []], [None])[0]["status"])  # DXGI unavailable: /api/ps decides
        with self.assertRaisesRegex(hl.ModelGuardError, "OLLAMA_EVICT_TIMEOUT"):
            self.handoff([loaded] + [[]] * 100, [ok] * 100, stage_min=20 * GIB)

    def test_timeouts(self):
        loaded = [{"name": "qwen3:8b"}]
        with self.assertRaisesRegex(hl.ModelGuardError, "OLLAMA_EVICT_TIMEOUT"):
            self.handoff([loaded] + [[]] * 100, [(GIB, 24 * GIB)] * 100)
        with self.assertRaisesRegex(hl.ModelGuardError, "OLLAMA_EVICT_TIMEOUT"):
            self.handoff([loaded] * 100, [(20 * GIB, 24 * GIB)] * 100)  # VRAM free but /api/ps still lists a model
        for bad in (4.9, 8.1):
            with self.assertRaisesRegex(ValueError, "HANDOFF_TIMEOUT_OUT_OF_RANGE"):
                self.handoff([[]], [], timeout_s=bad)
        self.assertTrue(5.0 <= hl.HANDOFF_TIMEOUT_S <= 8.0)

    def test_ollama_not_running_counts_as_evicted(self):
        for exc in (ConnectionRefusedError(), urllib.error.URLError(ConnectionRefusedError()), urllib.error.URLError(TimeoutError("timed out"))):
            with self.subTest(exc=exc):
                self.assertEqual(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, []), self.handoff([exc, exc], [])[:2])
        for exc in (TimeoutError("read stalled"), urllib.error.URLError("unknown url type")):
            with self.subTest(exc=exc), self.assertRaises(OSError):
                self.handoff([exc], [])
        self.assertEqual({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, hl.handoff_gpu_to_skyrim(closed_port(), vram_usage=lambda: 1 / 0))

    def test_malformed_ps_refuses_and_empty_ps_returns_at_once(self):
        for body in ({"models": [{"model": "x"}]}, [], {"models": 5}, {"models": [None]}):
            with self.subTest(body=body), self.assertRaises(hl.ModelGuardError) as cm:
                hl.handoff_gpu_to_skyrim(1, vram_usage=lambda: 1 / 0, http_get=lambda url, b=body: b, http_post=lambda *a: 1 / 0)
            self.assertEqual(("GPU_LEASE_REFUSED", "OLLAMA_PS_MALFORMED"), (cm.exception.status, cm.exception.reason))
        calls = []
        got = hl.handoff_gpu_to_skyrim(1, vram_usage=lambda: 1 / 0, http_get=lambda url: calls.append(url) or {"models": []},
                                       http_post=lambda *a: 1 / 0, clock=lambda: 1 / 0)
        self.assertEqual(({"ok": True, "status": "GPU_HANDED_OFF", "evicted": []}, 1), (got, len(calls)))

    def test_default_vram_probe_is_dxgi(self):
        with mock.patch.object(hl, "query_dxgi_vram_usage", return_value=(20 * GIB, 24 * GIB)) as dxgi, tempfile.TemporaryDirectory() as tmp:
            rows = iter([[{"name": "m"}], []])
            hl.handoff_gpu_to_skyrim(1, http_get=lambda url: {"models": next(rows)}, http_post=lambda *a: None)
            hl.grant_gpu_stage(tmp, "x", 0, mutex_name=f"Local\\DBW_GpuLeaseTest_{uuid.uuid4().hex}").__exit__(None, None, None)
        self.assertEqual(2, dxgi.call_count)


if __name__ == "__main__":
    unittest.main()
