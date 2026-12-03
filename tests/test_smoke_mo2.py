"""Independent, loopback-only MO2 bridge protocol and TEMP installer tests."""
import copy, hashlib, http.server, json, os, socket, stat, tempfile, threading, unittest, urllib.parse, zipfile
from pathlib import Path
from unittest import mock
import modops_mo2 as bridge

TOKEN, RISK = "0123456789abcdef0123456789abcdef", "yes-I-read-the-docs-and-accept-irreversible-changes"

class BridgeState:
    """An independent model of upstream JSON, not a mock of the client."""
    def __init__(self):
        self.boot, self.instance, self.profile = "boot-one", "test-instance", "Smoke"
        self.mods = [{"mod": "Base", "active": True, "essential": True, "priority": 0}, {"mod": "Optional", "active": False, "essential": False, "priority": 1}, {"mod": "Patch", "active": True, "essential": False, "priority": 2}]
        self.plugins = [{"plugin": "Base.esm", "active": True, "priority": 0, "loadOrder": 0, "origin": "Base", "master": True, "esl": False, "empty": False, "masters": []},
                        {"plugin": "Optional.esp", "active": False, "priority": 1, "loadOrder": -1, "origin": "Optional", "master": False, "esl": False, "empty": False, "masters": ["Base.esm"]},
                        {"plugin": "Patch.esp", "active": True, "priority": 2, "loadOrder": 1, "origin": "Patch", "master": False, "esl": False, "empty": False, "masters": ["Base.esm"]}]
        self.requests, self.posts, self.records, self.keys, self.procs, self.replies, self.workers = [], [], {}, {}, [], {}, []
        self.launches = self.executions = self.polls = 0
        self.async_route = self.drop_route = self.refusal = self.result_override = self.after_apply = self.on_get = self.poll_override = self.post_reply = None
        self.never_finish, self.operation_wait, self.operation_delay, self.async_delay = False, 0.03, 0.0, 0.1
        self.stopping = threading.Event()

    def get(self, route, query):
        if self.on_get: self.on_get(route)
        if route == "/session": return 200, {"serverBootId": self.boot, "instanceId": self.instance, "mo2Pid": 123, "bridgeVersion": "2.3.6", "profilesPath": "C:/fake/profiles"}
        if route == "/profiles": return 200, {"current": self.profile, "profiles": ["Smoke", "Other"], "path": "C:/fake/profiles"}
        if route == "/mods": return 200, {"count": len(self.mods), "mods": copy.deepcopy(self.mods)}
        if route == "/plugins":
            ordered = sorted(self.plugins, key=lambda p: (not p["active"], p["loadOrder"]))
            return 200, {"count": len(ordered), "plugins": copy.deepcopy(ordered)}
        if route == "/procs": return 200, {"procs": copy.deepcopy(self.procs), "running": len(self.procs), "launchedByMO2": [], "busy": False, "serverBootId": self.boot}
        if route == "/operations":
            self.polls += 1
            rec = self.records.get(query.get("id", [""])[0])
            if rec is None: return 400, {"error": "no such operation"}
            rec["polls"] += 1
            return 200, self.snapshot(rec) | (self.poll_override or {}) | {"serverBootId": self.boot}
        return 404, {"error": "unknown route"}

    @staticmethod
    def snapshot(rec):
        res = {k: copy.deepcopy(rec[k]) for k in ("id", "route", "state", "callerRunId", "operationId", "terminal")}
        return res | ({"httpStatus": rec["httpStatus"], "result": copy.deepcopy(rec["result"])} if rec["terminal"] else {})

    def apply(self, route, body):
        self.executions += 1
        if self.refusal: return dict(self.refusal)
        if route in ("/run", "/mods/priority") and body.get("iUnderstandTheRisk") != RISK: return {"applied": False, "op": route[1:], "reason": "danger"}
        if route not in ("/toggle", "/mods/priority", "/refresh") and (body.get("expectedInstance") != self.instance or body.get("expectedProfile") != self.profile): return {"applied": False, "reason": "identity"}
        result = {"applied": True, "op": route[1:]}
        if route == "/toggle":
            item = next(m for m in self.mods if m["mod"] == body["mod"])
            item["active"] = body["active"]
            result.update(mod=item["mod"], active=item["active"])
        elif route == "/plugins/state":
            if body.get("apply") is not True or not isinstance(body.get("set"), dict): return {"applied": False, "reason": "bad state request"}
            for item in self.plugins:
                if item["plugin"] in body["set"]: item["active"] = body["set"][item["plugin"]]
        elif route == "/plugins/order":
            order = body.get("order", [])
            if body.get("apply") is not True or sorted(order) != sorted(p["plugin"] for p in self.plugins): return {"applied": False, "reason": "incomplete order"}
            for item in self.plugins: item["priority"] = order.index(item["plugin"])
        elif route == "/mods/priority":
            ordered = sorted(self.mods, key=lambda m: m["priority"])
            item = next(m for m in ordered if m["mod"] == body["mod"])
            ordered.remove(item)
            ordered.insert(body["priority"], item)
            for idx, m in enumerate(ordered): m["priority"] = idx
            self.mods = ordered
        elif route == "/refresh": result["refreshed"] = True
        elif route == "/run":
            self.launches += 1
            key, pid = f"{self.boot}:p{self.launches}", 7000 + self.launches
            self.procs.append({"key": key, "pid": pid, "what": body["binary"], "alive": True, "exit": None, "process": None, "gameChildren": [], "gameAlive": None})
            result = {"applied": True, "op": "run", "key": key, "pid": pid, "binary": body["binary"], "argv": body["argv"],
                      "args": [], "started": True, "serverBootId": self.boot, "processHandleOwned": True, "process": None, "gameChildren": [], "gameAlive": None}
            if body["wait"]: result.update(exit=None, waitedBy="WaitForSingleObject")
        else: return {"applied": False, "reason": "unknown route"}
        if self.result_override: result.update(self.result_override)
        if self.after_apply: self.after_apply(route)
        return result

    def work(self, rec):
        if self.stopping.wait(self.async_delay if rec["route"] == self.async_route else self.operation_delay): return
        if self.never_finish: return self.stopping.wait()
        res = self.apply(rec["route"], rec["body"])
        failed = bool(res.get("failed"))
        rec.update(terminal=True, result=res, httpStatus=500 if failed else 200, state="failed" if failed else "refused" if res.get("applied") is False else "succeeded")
        rec["done"].set()

    def post(self, route, body):
        self.posts.append((route, copy.deepcopy(body)))
        if any(not isinstance(body.get(n), str) or not body[n] for n in ("expectedServerBootId", "expectedInstance", "expectedProfile", "callerRunId", "operationId")):
            return 400, {"error": "missing identity or operation field"}
        if body["expectedServerBootId"] != self.boot: return 400, {"error": "boot mismatch"}
        key = (route, body["operationId"])
        if key in self.keys:
            rec = self.keys[key]
            if rec["body"] != body: return 400, {"error": "operation conflict"}
        else:
            ident = f"{self.boot}:%032x" % (len(self.records) + 1)
            rec = {"id": ident, "route": route, "state": "running", "terminal": False, "callerRunId": body["callerRunId"],
                   "operationId": body["operationId"], "body": copy.deepcopy(body), "polls": 0, "done": threading.Event()}
            self.keys[key] = self.records[ident] = rec
            w = threading.Thread(target=self.work, args=(rec,), daemon=True)
            self.workers.append(w)
            w.start()
        rec["done"].wait(self.operation_wait)
        if not rec["terminal"]: return 202, {"pending": True, "operation": self.snapshot(rec), "serverBootId": self.boot}
        return rec["httpStatus"], dict(rec["result"], operation=self.snapshot(rec), serverBootId=self.boot)

class BridgeHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *args): pass

    def handle_request(self, post):
        state, parsed = self.server.state, urllib.parse.urlsplit(self.path)
        state.requests.append((self.command, parsed.path, dict(self.headers)))
        if self.headers.get("X-Token") != TOKEN: return self.send_payload(401, {"error": "unauthorized"})
        if state.replies.get(parsed.path): return self.send_payload(*state.replies[parsed.path].pop(0))
        if post:
            code, payload = state.post(parsed.path, json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0")))))
            if state.drop_route == parsed.path:
                state.drop_route, self.close_connection = None, True
                self.connection.shutdown(socket.SHUT_RDWR)
                return self.connection.close()
            if state.post_reply is not None: return self.send_payload(*state.post_reply)
        else: code, payload = state.get(parsed.path, urllib.parse.parse_qs(parsed.query))
        self.send_payload(code, payload)

    def send_payload(self, code, payload, headers=None):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in ({"Content-Length": str(len(raw))} | (headers or {})).items(): self.send_header(k, v)
        self.end_headers()
        try: self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError): pass

    do_GET = lambda self: self.handle_request(False)
    do_POST = lambda self: self.handle_request(True)

class BridgeProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bridge-protocol-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.token = self.base / "token"
        self.token.write_text(" \n" + TOKEN + "\n", encoding="ascii")
        self.state = BridgeState()
        self.server = http.server.HTTPServer(("127.0.0.1", 0), BridgeHandler)
        self.server.state = self.state
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.client = self.new_client()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.state.stopping.set()
        for w in self.state.workers: w.join(timeout=2)

    new_client = lambda self, **ov: bridge.MO2Bridge(self.token, **({"expected_instance": "test-instance", "expected_profile": "Smoke", "base_url": self.url,
                                                                    "timeout": 0.5, "operation_timeout": 1.0, "poll_interval": 0.001, "caller_run_id": "durable-test-run"} | ov))

    def invoke(self, method, operation_id="test-operation", client=None):
        c = client or self.client
        return {"toggle": lambda: c.toggle("Optional", True, operation_id=operation_id),
                "plugin_state": lambda: c.plugin_state({"Optional.esp": True}, operation_id=operation_id),
                "plugin_order": lambda: c.plugin_order(["Base.esm", "Patch.esp", "Optional.esp"], operation_id=operation_id),
                "mod_priority": lambda: c.mod_priority("Optional", 2, operation_id=operation_id, allow_destructive=True),
                "refresh": lambda: c.refresh(operation_id=operation_id)}.get(method, lambda: c.run("Registered Tool", ["space argument", 'quote"argument', ""], operation_id=operation_id, allow_destructive=True, cwd="C:/fake/work", process_timeout=7.5))()

    def test_reads_auth_proxy_and_validation_refusals(self):
        self.assertTrue((self.client.session()["serverBootId"], self.client.mods()["count"], self.client.plugins()["count"], self.client.profiles()["current"]) == ("boot-one", 3, 3, "Smoke")
                        and all(h.get("X-Token") == TOKEN for _, _, h in self.state.requests))
        self.state.boot = "boot-two"
        with self.assertRaises(bridge.BridgeError): self.client.session()
        self.state.boot = "boot-one"
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1", "NO_PROXY": "", "no_proxy": ""}):
            self.assertEqual(self.new_client().session()["instanceId"], "test-instance")
        for value in ("", TOKEN[:-1], TOKEN + "extra", "z" * 32):
            with self.subTest(value_length=len(value)):
                self.token.write_text(value, encoding="ascii")
                with self.assertRaises(bridge.BridgeError) as err: self.new_client().session()
                if value: self.assertNotIn(value, str(err.exception))
        self.token.write_text(TOKEN, encoding="ascii")
        self.state.requests.clear()
        for url in ("https://127.0.0.1:8930", "http://localhost:8930", "http://192.0.2.1:8930", "http://user:pass@127.0.0.1:8930", self.url + "/path", self.url + "?x=1", self.url + "#fragment"):
            with self.subTest(url=url), self.assertRaises(bridge.BridgeError): self.new_client(base_url=url).session()
        for name in ("timeout", "operation_timeout"):
            for val in (0, -1, float("inf"), float("nan")):
                with self.subTest(name=name, value=val), self.assertRaises(bridge.BridgeError): self.new_client(**{name: val}).session()
        self.assertEqual((self.state.posts, self.state.requests), ([], []))

    def test_mutations_and_plugin_order_and_danger_opt_in(self):
        for call in (lambda: self.client.mod_priority("Optional", 2, operation_id="danger-priority"), lambda: self.client.run("Registered Tool", operation_id="danger-run")):
            with self.assertRaises(bridge.BridgeError): call()
        self.assertEqual((self.state.posts, self.state.launches), ([], 0))
        for order in (["Base.esm", "Patch.esp"], ["Base.esm", "Patch.esp", "Patch.esp"]):
            with self.subTest(order=order), self.assertRaises(bridge.BridgeError): self.client.plugin_order(order, operation_id="invalid-order")
        self.assertEqual(self.state.executions, 0)
        orig_mods, orig_plugins = copy.deepcopy(self.state.mods), copy.deepcopy(self.state.plugins)
        self.invoke("toggle", "enable-optional")
        self.assertEqual(({m["mod"]: m["active"] for m in self.state.mods}, [m["mod"] for m in self.state.mods]), ({"Base": True, "Optional": True, "Patch": True}, [m["mod"] for m in orig_mods]))
        self.invoke("plugin_state", "enable-plugin")
        self.assertEqual(({p["plugin"]: p["active"] for p in self.state.plugins}, [p["priority"] for p in self.state.plugins]), ({"Base.esm": True, "Optional.esp": True, "Patch.esp": True}, [p["priority"] for p in orig_plugins]))
        self.invoke("mod_priority", "move-optional")
        self.assertTrue([m["mod"] for m in self.state.mods] == ["Base", "Patch", "Optional"] and all(m["active"] for m in self.state.mods))
        res = self.invoke("run", "launch-tool")
        self.assertTrue(res["started"] and (res["key"], res["pid"], self.state.launches) == (self.state.procs[0]["key"], self.state.procs[0]["pid"], 1))
        wanted, before = ["Base.esm", "Optional.esp", "Patch.esp"], {p["plugin"]: p["active"] for p in self.state.plugins}
        r_ord = self.client.plugin_order(wanted, operation_id="full-order")
        self.assertTrue("readback" in r_ord and (self.state.posts[-1][1]["order"], {p["plugin"]: p["active"] for p in self.state.plugins}, [p["plugin"] for p in sorted(self.state.plugins, key=lambda p: p["priority"])]) == (wanted, before, wanted))

    def test_identity_and_profile_change_guards(self):
        for field, value in (("instance", "different"), ("profile", "Other"), ("boot", "boot-two")):
            for method in ("toggle", "plugin_state", "plugin_order", "mod_priority", "refresh", "run"):
                with self.subTest(field=field, method=method):
                    client, old = self.new_client(expected_boot_id="boot-one"), getattr(self.state, field)
                    setattr(self.state, field, value)
                    try:
                        with self.assertRaises(bridge.BridgeError): self.invoke(method, client=client)
                    finally: setattr(self.state, field, old)
        self.assertEqual(self.state.posts, [])
        self.state.on_get = lambda r: setattr(self.state, "profile", "Other") if r == "/mods" else None
        with self.assertRaises(bridge.BridgeError): self.client.mods()
        self.state.on_get, self.state.profile, self.state.after_apply = None, "Smoke", lambda r: setattr(self.state, "profile", "Other")
        with self.assertRaises(bridge.BridgeError): self.invoke("toggle")
        self.assertEqual(self.state.executions, 1)

    def test_pending_poll_deadline_restart_and_correlation(self):
        self.state.async_route = "/toggle"
        res = self.invoke("toggle", "async-toggle")
        st = self.client.operations(next(iter(self.state.records)))
        self.assertTrue("readback" in res and self.state.polls >= 2 and (self.state.executions, len(self.state.posts), st["terminal"], st["operationId"]) == (1, 1, True, "async-toggle"))
        self.setUp()
        self.state.operation_wait, self.state.async_route, self.state.never_finish = 0.01, "/run", True
        with self.assertRaises(bridge.BridgeUncertain) as err: self.invoke("run", "recover-pending", self.new_client(operation_timeout=0.25, poll_interval=0.005))
        self.assertEqual((err.exception.operation_id, err.exception.caller_run_id, len(self.state.posts), self.state.launches), ("recover-pending", "durable-test-run", 1, 0))
        self.setUp()
        self.state.async_route, self.state.never_finish, self.state.on_get = "/run", True, lambda r: setattr(self.state, "boot", "boot-two") if r == "/operations" else None
        with self.assertRaises(bridge.BridgeError): self.invoke("run", "restart-run")
        with self.assertRaises(bridge.BridgeError): self.client.session()
        self.assertEqual((len(self.state.posts), self.state.launches), (1, 0))
        self.setUp()
        self.state.async_route, self.state.never_finish = "/toggle", True
        for override in ({"route": "/run"}, {"operationId": "somebody-else"}, {"callerRunId": "somebody-else"}, {"id": "boot-one:unrelated"}):
            with self.subTest(override=override):
                self.state.poll_override = override
                with self.assertRaises(bridge.BridgeError): self.invoke("toggle", "correlation-" + next(iter(override)))
        self.assertEqual(self.state.executions, 0)

    def test_timeout_drop_recovery_and_conflict(self):
        release = threading.Event()
        self.state.after_apply, self.state.operation_wait = lambda r: release.wait(2), 2.0
        try:
            with self.assertRaises(bridge.BridgeUncertain) as err: self.invoke("run", "socket-timeout", self.new_client(timeout=0.25, operation_timeout=1.0))
            self.assertEqual((err.exception.operation_id, self.state.launches, len(self.state.posts)), ("socket-timeout", 1, 1))
        finally: release.set()
        self.setUp()
        self.state.drop_route = "/run"
        with self.assertRaises(bridge.BridgeUncertain) as err2: self.invoke("run", "lost-launch")
        self.assertEqual((err2.exception.operation_id, self.state.launches, len(self.state.posts)), ("lost-launch", 1, 1))
        rec = self.invoke("run", "lost-launch", self.new_client(expected_boot_id="boot-one"))
        self.assertTrue(rec["started"] and "readback" in rec and (self.state.launches, len(self.state.posts), self.state.posts[0]) == (1, 2, self.state.posts[1]))
        self.setUp()
        self.invoke("run", "durable-launch")
        for c in (self.client, self.new_client()):
            with self.assertRaises(bridge.BridgeError): c.run("Different Tool", operation_id="durable-launch", allow_destructive=True)
        self.assertEqual(self.state.launches, 1)

    def _tamper(self, attr, fn, method, op_id):
        orig = copy.deepcopy(getattr(self.state, attr))
        self.state.after_apply = fn
        try:
            with self.assertRaises(bridge.BridgeError): self.invoke(method, op_id)
        finally: setattr(self.state, attr, orig)

    def test_tamper_refusal_and_readback_guards(self):
        for res in ({"applied": False, "reason": "busy"}, {"applied": False, "reason": "danger"}, {"failed": True}, {"partial": True}, {"reconciliationRequired": True}):
            with self.subTest(result=res):
                self.state.refusal = res if res.get("applied") is False else None
                self.state.result_override = None if self.state.refusal else res
                with self.assertRaises(bridge.BridgeError): self.invoke("toggle", "refusal-" + next(iter(res)) + str(len(self.state.posts)))
        self.assertEqual(len(self.state.posts), 5)
        self.state.refusal = self.state.result_override = None
        for idx, field, val in ((1, "active", False), (0, "active", False), (0, "priority", 9)):
            with self.subTest(target=idx, field=field): self._tamper("mods", lambda r, i=idx, k=field, v=val: self.state.mods[i].__setitem__(k, v), "toggle", f"tamper-toggle-{idx}-{field}")
            with self.subTest(index=idx, field=field): self._tamper("plugins", lambda r, i=idx, k=field, v=val: self.state.plugins[i].__setitem__(k, v), "plugin_state", f"tamper-state-{idx}-{field}")
        for field, val in (("priority", 7), ("active", False)):
            with self.subTest(field=field): self._tamper("plugins", lambda r, k=field, v=val: self.state.plugins[0].__setitem__(k, v), "plugin_order", "tamper-order-" + field)
        for idx, tamper in enumerate((lambda r: next(m for m in self.state.mods if m["mod"] == "Optional").__setitem__("priority", 1),
                                      lambda r: self.state.mods[0].__setitem__("priority", 1) or self.state.mods[1].__setitem__("priority", 0), lambda r: self.state.mods[0].__setitem__("active", False))):
            with self.subTest(tamper=idx): self._tamper("mods", tamper, "mod_priority", f"tamper-priority-{idx}")
    def test_refresh_run_wait_and_http_faults(self):
        self.state.after_apply = lambda r: (self.state.mods.append({"mod": "New Mod", "active": False, "essential": False, "priority": 3}), self.state.plugins.pop())
        obs = self.invoke("refresh")["readback"]
        self.assertEqual(({m["mod"]: m["active"] for m in obs["mods"]["mods"]}, {p["plugin"] for p in obs["plugins"]["plugins"]}), ({"Base": True, "Optional": False, "Patch": True, "New Mod": False}, {"Base.esm", "Optional.esp"}))
        self.state.after_apply = None
        for idx, inv in enumerate(({"started": False}, {"pid": 0}, {"key": "other-boot:p1"})):
            with self.subTest(invalid=inv):
                self.state.result_override = inv
                with self.assertRaises(bridge.BridgeError): self.invoke("run", f"invalid-launch-{idx}")
        self.state.result_override = None
        for field, val in (("pid", 99999), ("key", "boot-one:unrelated")):
            with self.subTest(field=field):
                self.state.procs = []
                self.state.after_apply = lambda r, k=field, v=val: self.state.procs[-1].__setitem__(k, v)
                with self.assertRaises(bridge.BridgeError): self.invoke("run", "tamper-proc-" + field)
        self.state.after_apply = None
        w1 = self.client.run("Registered Tool", wait=True, process_timeout=0.01, operation_id="wait-running", allow_destructive=True)
        self.assertEqual((None, False, True), (w1["exit"], w1["readback"]["completed"], self.state.posts[-1][1]["wait"]))
        self.state.procs, self.state.result_override, self.state.after_apply = [], {"exit": 17}, lambda r: self.state.procs[-1].update(alive=False, exit=17)
        w2 = self.client.run("Registered Tool", wait=True, operation_id="failed-tool", allow_destructive=True)
        self.assertEqual((17, 17, True), (w2["exit"], w2["readback"]["procs"]["procs"][0]["exit"], w2["readback"]["completed"]))
        self.state.result_override = self.state.after_apply = None
        marker = "private-server-trace-DO-NOT-EXPOSE"
        for fault in ((200, b"not-json " + TOKEN.encode() + marker.encode(), {}), (200, ["not", "an", "object"], {}), (500, {"error": TOKEN + marker, "trace": marker}, {"X-Private": TOKEN}),
                      (401, {"error": TOKEN + marker}, {}), (200, b'{"padding":"' + b"x" * (12 * 1024 * 1024) + b'"}', {}), (302, {"error": TOKEN}, {"Location": self.url + "/redirect-target"})):
            with self.subTest(status=fault[0], kind=type(fault[1]).__name__):
                self.state.replies["/mods"] = [fault]
                with self.assertRaises(bridge.BridgeError) as err: self.client.mods()
                self.assertTrue(TOKEN not in str(err.exception) and marker not in str(err.exception))
        self.assertNotIn("/redirect-target", [p for _, p, _ in self.state.requests])

    def test_missing_op_timeout_budget_and_post_readback_failures(self):
        self.invoke("run", "once-only")
        self.state.records.clear()
        with self.assertRaises(bridge.BridgeError): self.client.operations("boot-one:missing")
        self.assertEqual((self.state.launches, len(self.state.posts)), (1, 1))
        self.setUp()
        self.state.operation_wait, self.state.operation_delay = 1.0, 0.15
        res = self.invoke("toggle", "slow-native-operation", self.new_client(timeout=0.05, operation_timeout=1.0))
        self.assertTrue(res["readback"]["mods"]["mods"][1]["active"] and (self.state.polls, self.state.executions, len(self.state.posts)) == (0, 1, 1))
        r2 = self.new_client(timeout=0.05, operation_timeout=0.08).run("Registered Tool", wait=True, process_timeout=0.2, operation_id="longer-process-budget", allow_destructive=True)
        self.assertTrue(r2["started"] and not r2["readback"]["completed"] and (self.state.launches, len(self.state.posts)) == (1, 2))
        self.setUp()
        self.state.async_route = "/toggle"
        self.state.on_get = lambda r: (_ for _ in ()).throw(AssertionError("profile read queued while native operation was pending")) if r == "/profiles" and any(not x["terminal"] for x in self.state.records.values()) else None
        self.assertTrue(self.invoke("toggle", "native-main-thread")["readback"]["mods"]["mods"][1]["active"])
        methods = [(m, p) for m, p, _ in self.state.requests]
        post, first_p, last_p = methods.index(("POST", "/toggle")), methods.index(("GET", "/operations")), len(methods) - 1 - methods[::-1].index(("GET", "/operations"))
        self.assertTrue(methods[post + 1:first_p] == [] and all(p == "/operations" for _, p in methods[first_p:last_p + 1]) and ("GET", "/profiles") in methods[last_p + 1:])
        self.setUp()
        for op_id, reply in (("truncated-applied", (200, b'{"applied":true}', {"Content-Length": "500"})),
                             ("malformed-applied", (200, b"not-json", {})), ("unstructured-failure", (500, {"error": TOKEN}, {}))):
            self.state.post_reply, self.state.mods[1]["active"], before = reply, False, self.state.executions
            with self.subTest(operation_id=op_id), self.assertRaises(bridge.BridgeUncertain) as err: self.invoke("toggle", op_id)
            out = err.exception
            self.assertTrue((out.operation_id, out.caller_run_id, out.identifier, out.record, True, before + 1) == (op_id, "durable-test-run", None, None, self.state.mods[1]["active"], self.state.executions) and TOKEN not in str(out))
        self.assertEqual(len(self.state.posts), 3)
        self.setUp()
        self.state.result_override = {"failed": True, "partial": True}
        with self.assertRaises(bridge.BridgeFailed) as err: self.invoke("toggle", "partial-native-work")
        out = err.exception
        self.assertEqual((out.operation_id, out.caller_run_id, out.identifier, out.record["httpStatus"], out.record["state"], out.record["result"]["partial"], self.state.mods[1]["active"], self.state.executions, len(self.state.posts)),
                         ("partial-native-work", "durable-test-run", out.record["id"], 500, "failed", True, True, 1, 1))
        self.setUp()
        self.state.after_apply = lambda r: self.state.mods[0].update(active=False)
        with self.assertRaises(bridge.BridgeFailed) as err2: self.invoke("toggle", "readback-diverged")
        self.assertEqual((err2.exception.operation_id, err2.exception.identifier, err2.exception.record["state"], self.state.mods[1]["active"], self.state.mods[0]["active"], self.state.executions, len(self.state.posts)),
                         ("readback-diverged", err2.exception.record["id"], "succeeded", True, False, 1, 1))
        self.setUp()
        self.state.replies["/mods"] = [(202, {"pending": True, "job": {"id": "boot-one:job:1", "state": "running", "terminal": False}}, {})]
        with self.assertRaises(bridge.BridgeError): self.client.mods()
        self.assertEqual(self.state.posts, [])
        self.state.after_apply = lambda r: self.state.replies.__setitem__("/mods", [(202, {"pending": True, "job": {"id": "boot-one:job:1", "terminal": False}}, {})])
        with self.assertRaises(bridge.BridgeUncertain) as err3: self.invoke("toggle", "readback-unavailable")
        self.assertEqual((err3.exception.operation_id, err3.exception.identifier, err3.exception.record["state"], self.state.executions, len(self.state.posts)),
                         ("readback-unavailable", err3.exception.record["id"], "succeeded", 1, 1))

class BridgeInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bridge-installer-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.mo2, self.archive = self.base / "MO2", self.base / "bridge.zip"
        self.mo2.mkdir()
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"not executable")
        self.contents = {"mo2aibridge/__init__.py": b"raise RuntimeError('must never execute')\n", "mo2aibridge/LICENSE": b"synthetic license\n",
                         "mo2aibridge/README.md": b"synthetic readme\n", "mo2aibridge/locale/en.json": b'{"hello":"Hello"}\n'}
        self.make_archive(self.contents)

    def make_archive(self, members):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_STORED) as z:
            for name, content in members.items(): z.writestr(name, content)

    pinned = lambda self: mock.patch.object(bridge, "BRIDGE_SHA256", hashlib.sha256(self.archive.read_bytes()).hexdigest())
    tree = lambda self: sorted(str(p.relative_to(self.mo2)) for p in self.mo2.rglob("*"))

    def redirect_directory(self, link, target):
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else: link.symlink_to(target, target_is_directory=True)

    def _expect_err(self, case, target):
        for m in (bridge.bridge_install_plan, bridge.install_bridge):
            with self.subTest(case=case, method=m.__name__), self.assertRaises(bridge.BridgeError): m(self.archive, target)

    def test_plan_and_install_preserves_shipped_files(self):
        before = self.tree()
        with self.pinned():
            plan, expected = bridge.bridge_install_plan(self.archive, self.mo2), sorted(str((self.mo2 / "plugins" / n).resolve()) for n in self.contents)
            self.assertTrue(self.tree() == before and sorted(plan) == expected and all(isinstance(p, str) and Path(p).is_absolute() for p in plan))
            installed = bridge.install_bridge(self.archive, self.mo2)
        self.assertTrue(sorted(installed) == expected and all((self.mo2 / "plugins" / n).read_bytes() == c for n, c in self.contents.items()) and sorted(str(p.resolve()) for p in (self.mo2 / "plugins").rglob("*") if p.is_file()) == expected)
    def test_installer_refusal_and_safety_guards(self):
        before = self.tree()
        with mock.patch.object(bridge, "BRIDGE_SHA256", "0" * 64): self._expect_err("hash", self.mo2)
        self.assertEqual(self.tree(), before)
        pkg = self.mo2 / "plugins" / "mo2aibridge"
        pkg.mkdir(parents=True)
        marker = pkg / "keep.txt"
        marker.write_bytes(b"owner content")
        before_pkg = self.tree()
        with self.pinned(): self._expect_err("existing", self.mo2)
        self.assertEqual((marker.read_bytes(), self.tree()), (b"owner content", before_pkg))
        self.setUp()
        for name in ("../escaped.txt", "mo2aibridge/../../escaped.txt", "/absolute.txt", "C:/escaped.txt", "mo2aibridge/..\\escaped.txt", "mo2aibridge\\..\\escaped.txt", "otherpackage/file.py"):
            with self.subTest(member=name):
                self.make_archive(self.contents | {name: b"unsafe"})
                b4 = self.tree()
                with self.pinned(), self.assertRaises(bridge.BridgeError): bridge.install_bridge(self.archive, self.mo2)
                self.assertTrue(self.tree() == b4 and not (self.base / "escaped.txt").exists())
        self.setUp()
        with zipfile.ZipFile(self.archive, "a") as z:
            link = zipfile.ZipInfo("mo2aibridge/link")
            link.create_system, link.external_attr = 3, (stat.S_IFLNK | 0o777) << 16
            z.writestr(link, "../../outside")
        with self.pinned(), self.assertRaises(bridge.BridgeError): bridge.install_bridge(self.archive, self.mo2)
        self.assertEqual(self.tree(), before)
        self.setUp()
        data = self.archive.read_bytes()
        self.assertIn(b"synthetic license", data)
        self.archive.write_bytes(data.replace(b"synthetic license", b"corrupted license", 1))
        with self.pinned(), self.assertRaises(bridge.BridgeError): bridge.install_bridge(self.archive, self.mo2)
        self.assertFalse((self.mo2 / "plugins" / "mo2aibridge").exists())
    def test_redirected_paths_cleanup_failures_and_caller_exceptions(self):
        outside = self.base / "outside"
        outside.mkdir()
        marker = outside / "keep.txt"
        marker.write_bytes(b"untouched")
        self.redirect_directory(self.mo2 / "plugins", outside)
        with self.pinned(): self._expect_err("plugins", self.mo2)
        self.assertEqual((list(outside.iterdir()), marker.read_bytes()), ([marker], b"untouched"))
        self.setUp()
        alias = self.base / "MO2-alias"
        self.redirect_directory(alias, self.mo2)
        before = self.tree()
        with self.pinned(): self._expect_err("mo2_root", alias)
        self.assertEqual(self.tree(), before)
        self.setUp()
        with self.pinned(), mock.patch.object(bridge.os, "rmdir", side_effect=PermissionError("locked")): installed = bridge.install_bridge(self.archive, self.mo2)
        self.assertTrue(all(str(self.mo2 / "plugins" / n) in installed and (self.mo2 / "plugins" / n).read_bytes() == c for n, c in self.contents.items()))
        self.setUp()
        orig = bridge.BridgeError("publication refused")
        with self.pinned(), mock.patch.object(bridge.os, "rmdir", side_effect=PermissionError("locked")), mock.patch.object(bridge, "_publish_new", side_effect=orig), self.assertRaises(bridge.BridgeError) as err: bridge.install_bridge(self.archive, self.mo2)
        self.assertTrue(err.exception is orig and not (self.mo2 / "plugins" / "mo2aibridge").exists())
        for exc in (OSError("caller I/O"), ValueError("caller value"), RuntimeError("caller runtime")):
            with self.subTest(kind=type(exc).__name__), self.pinned(), self.assertRaises(type(exc)) as e2, bridge._verified_archive(self.archive): raise exc
            self.assertIs(e2.exception, exc)

if __name__ == "__main__":
    unittest.main()
