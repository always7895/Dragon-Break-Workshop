"""Independent, loopback-only MO2 bridge protocol and TEMP installer tests."""
import copy
import hashlib
import http.server
import json
import os
from pathlib import Path
import socket
import stat
import tempfile
import threading
import unittest
from unittest import mock
import urllib.parse
import zipfile

from fixture import modops
import modops_mo2 as bridge


TOKEN = "0123456789abcdef0123456789abcdef"
RISK = "yes-I-read-the-docs-and-accept-irreversible-changes"


class BridgeState:
    """An independent model of upstream JSON, not a mock of the client."""

    def __init__(self):
        self.boot = "boot-one"
        self.instance = "test-instance"
        self.profile = "Smoke"
        self.mods = [
            {"mod": "Base", "active": True, "essential": True, "priority": 0},
            {"mod": "Optional", "active": False, "essential": False, "priority": 1},
            {"mod": "Patch", "active": True, "essential": False, "priority": 2},
        ]
        self.plugins = [
            {"plugin": "Base.esm", "active": True, "priority": 0, "loadOrder": 0,
             "origin": "Base", "master": True, "esl": False, "empty": False, "masters": []},
            {"plugin": "Optional.esp", "active": False, "priority": 1, "loadOrder": -1,
             "origin": "Optional", "master": False, "esl": False, "empty": False, "masters": ["Base.esm"]},
            {"plugin": "Patch.esp", "active": True, "priority": 2, "loadOrder": 1,
             "origin": "Patch", "master": False, "esl": False, "empty": False, "masters": ["Base.esm"]},
        ]
        self.requests = []
        self.posts = []
        self.records = {}
        self.keys = {}
        self.procs = []
        self.launches = 0
        self.executions = 0
        self.async_route = None
        self.never_finish = False
        self.drop_route = None
        self.refusal = None
        self.result_override = None
        self.after_apply = None
        self.on_get = None
        self.poll_override = None
        self.replies = {}
        self.polls = 0
        self.operation_wait = 0.03
        self.operation_delay = 0.0
        self.async_delay = 0.1
        self.stopping = threading.Event()
        self.workers = []
        self.post_reply = None

    def plugins_json(self):
        # Upstream serializes active loadOrder, not the complete priority order.
        ordered = sorted(self.plugins, key=lambda p: (not p["active"], p["loadOrder"]))
        return {"count": len(ordered), "plugins": copy.deepcopy(ordered)}

    def get(self, route, query):
        if self.on_get:
            self.on_get(route)
        if route == "/session":
            return 200, {"serverBootId": self.boot, "instanceId": self.instance,
                         "mo2Pid": 123, "bridgeVersion": "2.3.6", "profilesPath": "C:/fake/profiles"}
        if route == "/profiles":
            return 200, {"current": self.profile, "profiles": ["Smoke", "Other"], "path": "C:/fake/profiles"}
        if route == "/mods":
            return 200, {"count": len(self.mods), "mods": copy.deepcopy(self.mods)}
        if route == "/plugins":
            return 200, self.plugins_json()
        if route == "/procs":
            return 200, {"procs": copy.deepcopy(self.procs), "running": len(self.procs),
                         "launchedByMO2": [], "busy": False, "serverBootId": self.boot}
        if route == "/operations":
            self.polls += 1
            identifier = query.get("id", [""])[0]
            record = self.records.get(identifier)
            if record is None:
                return 400, {"error": "no such operation"}
            # Completion is owned by the worker, not triggered by a poll.
            record["polls"] += 1
            result = self.snapshot(record)
            if self.poll_override:
                result.update(self.poll_override)
            return 200, dict(result, serverBootId=self.boot)
        return 404, {"error": "unknown route"}

    @staticmethod
    def snapshot(record):
        result = {key: copy.deepcopy(record[key]) for key in
                  ("id", "route", "state", "callerRunId", "operationId", "terminal")}
        if record["terminal"]:
            result.update(httpStatus=record["httpStatus"], result=copy.deepcopy(record["result"]))
        return result

    def apply(self, route, body):
        self.executions += 1
        if self.refusal:
            return dict(self.refusal)
        if route in ("/run", "/mods/priority") and body.get("iUnderstandTheRisk") != RISK:
            return {"applied": False, "op": route[1:], "reason": "danger"}
        # These three upstream workers omit the main-thread identity check.
        if route not in ("/toggle", "/mods/priority", "/refresh"):
            if body.get("expectedInstance") != self.instance or body.get("expectedProfile") != self.profile:
                return {"applied": False, "reason": "identity"}
        result = {"applied": True, "op": route[1:]}
        if route == "/toggle":
            item = next(m for m in self.mods if m["mod"] == body["mod"])
            item["active"] = body["active"]
            result.update(mod=item["mod"], active=item["active"])
        elif route == "/plugins/state":
            if body.get("apply") is not True or not isinstance(body.get("set"), dict):
                return {"applied": False, "reason": "bad state request"}
            for item in self.plugins:
                if item["plugin"] in body["set"]:
                    item["active"] = body["set"][item["plugin"]]
        elif route == "/plugins/order":
            order = body.get("order", [])
            if body.get("apply") is not True or sorted(order) != sorted(p["plugin"] for p in self.plugins):
                return {"applied": False, "reason": "incomplete order"}
            for item in self.plugins:
                item["priority"] = order.index(item["plugin"])
        elif route == "/mods/priority":
            ordered = sorted(self.mods, key=lambda m: m["priority"])
            item = next(m for m in ordered if m["mod"] == body["mod"])
            ordered.remove(item)
            ordered.insert(body["priority"], item)
            for index, item in enumerate(ordered):
                item["priority"] = index
            self.mods = ordered
        elif route == "/refresh":
            result["refreshed"] = True
        elif route == "/run":
            self.launches += 1
            key, pid = self.boot + ":p" + str(self.launches), 7000 + self.launches
            proc = {"key": key, "pid": pid, "what": body["binary"], "alive": True,
                    "exit": None, "process": None, "gameChildren": [], "gameAlive": None}
            self.procs.append(proc)
            result = {"applied": True, "op": "run", "key": key, "pid": pid,
                      "binary": body["binary"], "argv": body["argv"],
                      "args": [], "started": True, "serverBootId": self.boot,
                      "processHandleOwned": True, "process": None, "gameChildren": [], "gameAlive": None}
            if body["wait"]:
                result.update(exit=None, waitedBy="WaitForSingleObject")
        else:
            return {"applied": False, "reason": "unknown route"}
        if self.result_override:
            result.update(self.result_override)
        if self.after_apply:
            self.after_apply(route)
        return result

    def finish(self, record):
        result = self.apply(record["route"], record["body"])
        failed = bool(result.get("failed"))
        record.update(terminal=True, result=result, httpStatus=500 if failed else 200,
                      state="failed" if failed else "refused" if result.get("applied") is False else "succeeded")
        record["done"].set()

    def work(self, record):
        delay = self.async_delay if record["route"] == self.async_route else self.operation_delay
        if self.stopping.wait(delay):
            return
        if self.never_finish:
            self.stopping.wait()
            return
        self.finish(record)

    def post(self, route, body):
        self.posts.append((route, copy.deepcopy(body)))
        for name in ("expectedServerBootId", "expectedInstance", "expectedProfile", "callerRunId", "operationId"):
            if not isinstance(body.get(name), str) or not body[name]:
                return 400, {"error": "missing identity or operation field"}
        if body["expectedServerBootId"] != self.boot:
            return 400, {"error": "boot mismatch"}
        key = route, body["operationId"]
        if key in self.keys:
            record = self.keys[key]
            if record["body"] != body:
                return 400, {"error": "operation conflict"}
        else:
            identifier = self.boot + ":" + ("%032x" % (len(self.records) + 1))
            record = {"id": identifier, "route": route, "state": "running", "terminal": False,
                      "callerRunId": body["callerRunId"], "operationId": body["operationId"],
                      "body": copy.deepcopy(body), "polls": 0, "done": threading.Event()}
            self.keys[key] = record
            self.records[identifier] = record
            worker = threading.Thread(target=self.work, args=(record,), daemon=True)
            self.workers.append(worker)
            worker.start()
        # Upstream invoke holds the POST open until completion or its configured wait.
        record["done"].wait(self.operation_wait)
        if not record["terminal"]:
            return 202, {"pending": True, "operation": self.snapshot(record), "serverBootId": self.boot}
        return record["httpStatus"], dict(record["result"], operation=self.snapshot(record), serverBootId=self.boot)


class BridgeHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def handle_request(self, post):
        state = self.server.state
        parsed = urllib.parse.urlsplit(self.path)
        state.requests.append((self.command, parsed.path, dict(self.headers)))
        if self.headers.get("X-Token") != TOKEN:
            self.send_payload(401, {"error": "unauthorized"})
            return
        faults = state.replies.get(parsed.path)
        if faults:
            code, payload, headers = faults.pop(0)
            self.send_payload(code, payload, headers)
            return
        if post:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            code, payload = state.post(parsed.path, body)
            if state.drop_route == parsed.path:
                state.drop_route = None
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            if state.post_reply is not None:
                code, payload, headers = state.post_reply
                self.send_payload(code, payload, headers)
                return
        else:
            code, payload = state.get(parsed.path, urllib.parse.parse_qs(parsed.query))
        self.send_payload(code, payload)

    def send_payload(self, code, payload, headers=None):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        outgoing = {"Content-Length": str(len(raw))}
        outgoing.update(headers or {})
        for name, value in outgoing.items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):
        self.handle_request(False)

    def do_POST(self):
        self.handle_request(True)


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
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        self.client = self.new_client()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.state.stopping.set()
        for worker in self.state.workers:
            worker.join(timeout=2)

    def new_client(self, **overrides):
        options = {"expected_instance": "test-instance", "expected_profile": "Smoke",
                   "base_url": self.url, "timeout": 0.5, "operation_timeout": 1.0,
                   "poll_interval": 0.001, "caller_run_id": "durable-test-run"}
        options.update(overrides)
        return bridge.MO2Bridge(self.token, **options)

    def invoke(self, method, operation_id="test-operation", client=None):
        client = client or self.client
        if method == "toggle":
            return client.toggle("Optional", True, operation_id=operation_id)
        if method == "plugin_state":
            return client.plugin_state({"Optional.esp": True}, operation_id=operation_id)
        if method == "plugin_order":
            return client.plugin_order(["Base.esm", "Patch.esp", "Optional.esp"], operation_id=operation_id)
        if method == "mod_priority":
            return client.mod_priority("Optional", 2, operation_id=operation_id, allow_destructive=True)
        if method == "refresh":
            return client.refresh(operation_id=operation_id)
        return client.run("Registered Tool", ["space argument", 'quote"argument', ""],
                          operation_id=operation_id, allow_destructive=True, cwd="C:/fake/work", process_timeout=7.5)

    def test_reads_authenticate_and_pin_identity(self):
        self.assertEqual(self.client.session()["serverBootId"], "boot-one")
        self.assertEqual(self.client.mods()["count"], 3)
        self.assertEqual(self.client.plugins()["count"], 3)
        self.assertEqual(self.client.profiles()["current"], "Smoke")
        for _, _, headers in self.state.requests:
            self.assertEqual(headers.get("X-Token"), TOKEN)
        self.state.boot = "boot-two"
        with self.assertRaises(bridge.BridgeError):
            self.client.session()

    def test_invalid_token_fails_without_post_or_secret(self):
        for value in ("", TOKEN[:-1], TOKEN + "extra", "z" * 32):
            with self.subTest(value_length=len(value)):
                self.token.write_text(value, encoding="ascii")
                with self.assertRaises(bridge.BridgeError) as error:
                    self.new_client().session()
                if value:
                    self.assertNotIn(value, str(error.exception))
        self.assertEqual(self.state.posts, [])

    def test_non_loopback_or_ambiguous_urls_are_refused(self):
        for url in ("https://127.0.0.1:8930", "http://localhost:8930", "http://192.0.2.1:8930",
                    "http://user:pass@127.0.0.1:8930", self.url + "/path", self.url + "?x=1", self.url + "#fragment"):
            with self.subTest(url=url), self.assertRaises(bridge.BridgeError):
                self.new_client(base_url=url).session()
        self.assertEqual(self.state.requests, [])

    def test_invalid_timeouts_are_refused(self):
        for name in ("timeout", "operation_timeout"):
            for value in (0, -1, float("inf"), float("nan")):
                with self.subTest(name=name, value=value), self.assertRaises(bridge.BridgeError):
                    self.new_client(**{name: value}).session()
        self.assertEqual(self.state.requests, [])

    def test_environment_proxy_is_not_used(self):
        with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1",
                                          "NO_PROXY": "", "no_proxy": ""}):
            self.assertEqual(self.new_client().session()["instanceId"], "test-instance")

    def test_mutations_preserve_unrelated_choices_and_report_started_process(self):
        original_mods = copy.deepcopy(self.state.mods)
        self.invoke("toggle", "enable-optional")
        self.assertEqual({m["mod"]: m["active"] for m in self.state.mods},
                         {"Base": True, "Optional": True, "Patch": True})
        self.assertEqual([m["mod"] for m in self.state.mods],
                         [m["mod"] for m in original_mods])
        original_plugins = copy.deepcopy(self.state.plugins)
        self.invoke("plugin_state", "enable-plugin")
        self.assertEqual({p["plugin"]: p["active"] for p in self.state.plugins},
                         {"Base.esm": True, "Optional.esp": True, "Patch.esp": True})
        self.assertEqual([p["priority"] for p in self.state.plugins],
                         [p["priority"] for p in original_plugins])
        self.invoke("mod_priority", "move-optional")
        self.assertEqual([m["mod"] for m in self.state.mods], ["Base", "Patch", "Optional"])
        self.assertTrue(all(m["active"] for m in self.state.mods))
        result = self.invoke("run", "launch-tool")
        self.assertTrue(result["started"])
        self.assertEqual((result["key"], result["pid"]),
                         (self.state.procs[0]["key"], self.state.procs[0]["pid"]))
        self.assertEqual(self.state.launches, 1)

    def test_plugin_order_uses_priority_and_keeps_inactive_plugins(self):
        self.assertEqual([p["plugin"] for p in self.client.plugins()["plugins"]],
                         ["Base.esm", "Patch.esp", "Optional.esp"])
        wanted = ["Base.esm", "Optional.esp", "Patch.esp"]
        before = {p["plugin"]: p["active"] for p in self.state.plugins}
        result = self.client.plugin_order(wanted, operation_id="full-order")
        self.assertIn("readback", result)
        self.assertEqual(self.state.posts[-1][1]["order"], wanted)
        self.assertEqual({p["plugin"]: p["active"] for p in self.state.plugins}, before)
        self.assertEqual([p["plugin"] for p in sorted(self.state.plugins, key=lambda p: p["priority"])], wanted)

    def test_plugin_order_rejects_incomplete_or_duplicate_lists(self):
        for order in (["Base.esm", "Patch.esp"], ["Base.esm", "Patch.esp", "Patch.esp"]):
            with self.subTest(order=order), self.assertRaises(bridge.BridgeError):
                self.client.plugin_order(order, operation_id="invalid-order")
        self.assertEqual(self.state.executions, 0)

    def test_danger_opt_in_is_required_before_post(self):
        for call in (lambda: self.client.mod_priority("Optional", 2, operation_id="danger-priority"),
                     lambda: self.client.run("Registered Tool", operation_id="danger-run")):
            with self.assertRaises(bridge.BridgeError):
                call()
        self.assertEqual(self.state.posts, [])
        self.assertEqual(self.state.launches, 0)

    def test_wrong_identity_prevents_every_post(self):
        for field, value in (("instance", "different"), ("profile", "Other"), ("boot", "boot-two")):
            for method in ("toggle", "plugin_state", "plugin_order", "mod_priority", "refresh", "run"):
                with self.subTest(field=field, method=method):
                    client = self.new_client(expected_boot_id="boot-one")
                    old = getattr(self.state, field)
                    setattr(self.state, field, value)
                    try:
                        with self.assertRaises(bridge.BridgeError):
                            self.invoke(method, client=client)
                    finally:
                        setattr(self.state, field, old)
        self.assertEqual(self.state.posts, [])

    def test_profile_change_during_read_is_detected(self):
        def change(route):
            if route == "/mods":
                self.state.profile = "Other"
        self.state.on_get = change
        with self.assertRaises(bridge.BridgeError):
            self.client.mods()

    def test_profile_change_during_native_toggle_is_detected(self):
        self.state.after_apply = lambda route: setattr(self.state, "profile", "Other")
        with self.assertRaises(bridge.BridgeError):
            self.invoke("toggle")
        self.assertEqual(self.state.executions, 1)

    def test_pending_operation_is_polled_to_terminal(self):
        self.state.async_route = "/toggle"
        result = self.invoke("toggle", "async-toggle")
        self.assertIn("readback", result)
        self.assertGreaterEqual(self.state.polls, 2)
        self.assertEqual(self.state.executions, 1)
        self.assertEqual(len(self.state.posts), 1)
        identifier = next(iter(self.state.records))
        status = self.client.operations(identifier)
        self.assertTrue(status["terminal"])
        self.assertEqual(status["operationId"], "async-toggle")

    def test_pending_deadline_never_replays_or_reports_success(self):
        self.state.operation_wait = 0.01
        self.state.async_route = "/run"
        self.state.never_finish = True
        client = self.new_client(operation_timeout=0.25, poll_interval=0.005)
        with self.assertRaises(bridge.BridgeUncertain) as error:
            self.invoke("run", "recover-pending", client)
        self.assertEqual(error.exception.operation_id, "recover-pending")
        self.assertEqual(error.exception.caller_run_id, "durable-test-run")
        self.assertEqual(len(self.state.posts), 1)
        self.assertEqual(self.state.launches, 0)

    def test_restart_during_poll_does_not_rebind_or_replay(self):
        self.state.async_route = "/run"
        self.state.never_finish = True
        def restart(route):
            if route == "/operations":
                self.state.boot = "boot-two"
        self.state.on_get = restart
        with self.assertRaises(bridge.BridgeError):
            self.invoke("run", "restart-run")
        with self.assertRaises(bridge.BridgeError):
            self.client.session()
        self.assertEqual(len(self.state.posts), 1)
        self.assertEqual(self.state.launches, 0)

    def test_poll_requires_operation_correlation(self):
        self.state.async_route = "/toggle"
        self.state.never_finish = True
        for override in ({"route": "/run"}, {"operationId": "somebody-else"},
                         {"callerRunId": "somebody-else"}, {"id": "boot-one:unrelated"}):
            with self.subTest(override=override):
                self.state.poll_override = override
                with self.assertRaises(bridge.BridgeError):
                    self.invoke("toggle", "correlation-" + next(iter(override)))
        self.assertEqual(self.state.executions, 0)

    def test_socket_timeout_after_launch_never_resends_post(self):
        release = threading.Event()
        self.state.after_apply = lambda route: release.wait(2)
        self.state.operation_wait = 2.0
        client = self.new_client(timeout=0.25, operation_timeout=1.0)
        try:
            with self.assertRaises(bridge.BridgeUncertain) as error:
                self.invoke("run", "socket-timeout", client)
            self.assertEqual(error.exception.operation_id, "socket-timeout")
            self.assertEqual(self.state.launches, 1)
            self.assertEqual(len(self.state.posts), 1)
        finally:
            release.set()

    def test_dropped_launch_can_be_recovered_with_same_durable_id_once(self):
        self.state.drop_route = "/run"
        with self.assertRaises(bridge.BridgeUncertain) as error:
            self.invoke("run", "lost-launch")
        self.assertEqual(error.exception.operation_id, "lost-launch")
        self.assertEqual(self.state.launches, 1)
        self.assertEqual(len(self.state.posts), 1)
        recovered = self.invoke("run", "lost-launch", self.new_client(expected_boot_id="boot-one"))
        self.assertTrue(recovered["started"])
        self.assertIn("readback", recovered)
        self.assertEqual(self.state.launches, 1)
        self.assertEqual(len(self.state.posts), 2)
        self.assertEqual(self.state.posts[0], self.state.posts[1])

    def test_same_operation_id_with_changed_body_is_rejected(self):
        self.invoke("run", "durable-launch")
        with self.assertRaises(bridge.BridgeError):
            self.client.run("Different Tool", operation_id="durable-launch", allow_destructive=True)
        # Conflict enforcement must also survive a new client process/session.
        with self.assertRaises(bridge.BridgeError):
            self.new_client().run("Different Tool", operation_id="durable-launch", allow_destructive=True)
        self.assertEqual(self.state.launches, 1)

    def test_busy_and_terminal_failure_results_are_not_success(self):
        for result in ({"applied": False, "reason": "busy"}, {"applied": False, "reason": "danger"},
                       {"failed": True}, {"partial": True}, {"reconciliationRequired": True}):
            with self.subTest(result=result):
                self.state.refusal = result if result.get("applied") is False else None
                self.state.result_override = None if self.state.refusal else result
                with self.assertRaises(bridge.BridgeError):
                    self.invoke("toggle", "refusal-" + next(iter(result)) + str(len(self.state.posts)))
        self.assertEqual(len(self.state.posts), 5)

    def test_toggle_rejects_wrong_target_and_unrelated_changes(self):
        for target, field, value in ((1, "active", False), (0, "active", False), (0, "priority", 9)):
            with self.subTest(target=target, field=field):
                original = copy.deepcopy(self.state.mods)
                self.state.after_apply = lambda route, i=target, k=field, v=value: self.state.mods[i].__setitem__(k, v)
                try:
                    with self.assertRaises(bridge.BridgeError):
                        self.invoke("toggle", "tamper-toggle-%d-%s" % (target, field))
                finally:
                    self.state.mods = original

    def test_plugin_state_rejects_unrequested_flags_and_order_changes(self):
        for index, field, value in ((1, "active", False), (0, "active", False), (0, "priority", 9)):
            with self.subTest(index=index, field=field):
                original = copy.deepcopy(self.state.plugins)
                self.state.after_apply = lambda route, i=index, k=field, v=value: self.state.plugins[i].__setitem__(k, v)
                try:
                    with self.assertRaises(bridge.BridgeError):
                        self.invoke("plugin_state", "tamper-state-%d-%s" % (index, field))
                finally:
                    self.state.plugins = original

    def test_plugin_order_rejects_wrong_sequence_or_changed_activation(self):
        for field, value in (("priority", 7), ("active", False)):
            with self.subTest(field=field):
                original = copy.deepcopy(self.state.plugins)
                self.state.after_apply = lambda route, k=field, v=value: self.state.plugins[0].__setitem__(k, v)
                try:
                    with self.assertRaises(bridge.BridgeError):
                        self.invoke("plugin_order", "tamper-order-" + field)
                finally:
                    self.state.plugins = original

    def test_priority_rejects_wrong_target_or_changed_unrelated_relative_order(self):
        def wrong_target(route):
            next(m for m in self.state.mods if m["mod"] == "Optional")["priority"] = 1
        def reorder_others(route):
            self.state.mods[0]["priority"], self.state.mods[1]["priority"] = 1, 0
        def deactivate(route):
            self.state.mods[0]["active"] = False
        for index, tamper in enumerate((wrong_target, reorder_others, deactivate)):
            with self.subTest(tamper=index):
                original = copy.deepcopy(self.state.mods)
                self.state.after_apply = tamper
                try:
                    with self.assertRaises(bridge.BridgeError):
                        self.invoke("mod_priority", "tamper-priority-" + str(index))
                finally:
                    self.state.mods = original

    def test_refresh_accepts_real_rescan_changes_and_reads_both_lists(self):
        def rescan(route):
            self.state.mods.append({"mod": "New Mod", "active": False, "essential": False, "priority": 3})
            self.state.plugins.pop()
        self.state.after_apply = rescan
        result = self.invoke("refresh")
        observed = result["readback"]
        self.assertEqual({m["mod"]: m["active"] for m in observed["mods"]["mods"]},
                         {"Base": True, "Optional": False, "Patch": True, "New Mod": False})
        self.assertEqual({p["plugin"] for p in observed["plugins"]["plugins"]},
                         {"Base.esm", "Optional.esp"})

    def test_run_requires_real_started_pid_and_boot_scoped_process(self):
        for index, invalid in enumerate(({"started": False}, {"pid": 0}, {"key": "other-boot:p1"})):
            with self.subTest(invalid=invalid):
                self.state.result_override = invalid
                with self.assertRaises(bridge.BridgeError):
                    self.invoke("run", "invalid-launch-" + str(index))

    def test_run_readback_requires_same_pid_and_key(self):
        for field, value in (("pid", 99999), ("key", "boot-one:unrelated")):
            with self.subTest(field=field):
                self.state.procs = []
                self.state.after_apply = lambda route, k=field, v=value: self.state.procs[-1].__setitem__(k, v)
                with self.assertRaises(bridge.BridgeError):
                    self.invoke("run", "tamper-proc-" + field)

    def test_wait_without_exit_is_not_claimed_as_completed(self):
        result = self.client.run("Registered Tool", wait=True, process_timeout=0.01,
                                 operation_id="wait-running", allow_destructive=True)
        self.assertIsNone(result["exit"])
        self.assertFalse(result["readback"]["completed"])
        self.assertEqual(self.state.launches, 1)
        self.assertTrue(self.state.posts[-1][1]["wait"])

    def test_wait_preserves_nonzero_process_exit_in_readback(self):
        self.state.result_override = {"exit": 17}

        def exited(route):
            self.state.procs[-1].update(alive=False, exit=17)

        self.state.after_apply = exited
        result = self.client.run("Registered Tool", wait=True, operation_id="failed-tool",
                                 allow_destructive=True)
        self.assertEqual(result["exit"], 17)
        self.assertEqual(result["readback"]["procs"]["procs"][0]["exit"], 17)
        self.assertTrue(result["readback"]["completed"])

    def test_untrusted_http_replies_do_not_leak_credentials_or_body(self):
        marker = "private-server-trace-DO-NOT-EXPOSE"
        faults = [(200, b"not-json " + TOKEN.encode() + marker.encode(), {}),
                  (200, ["not", "an", "object"], {}),
                  (500, {"error": TOKEN + marker, "trace": marker}, {"X-Private": TOKEN}),
                  (401, {"error": TOKEN + marker}, {}),
                  (200, b'{"padding":"' + b"x" * (12 * 1024 * 1024) + b'"}', {})]
        for fault in faults:
            with self.subTest(status=fault[0], kind=type(fault[1]).__name__):
                self.state.replies["/mods"] = [fault]
                with self.assertRaises(bridge.BridgeError) as error:
                    self.client.mods()
                self.assertNotIn(TOKEN, str(error.exception))
                self.assertNotIn(marker, str(error.exception))

    def test_redirect_is_not_followed(self):
        self.state.replies["/mods"] = [(302, {"error": TOKEN}, {"Location": self.url + "/redirect-target"})]
        with self.assertRaises(bridge.BridgeError) as error:
            self.client.mods()
        self.assertNotIn(TOKEN, str(error.exception))
        self.assertNotIn("/redirect-target", [path for _, path, _ in self.state.requests])

    def test_missing_operation_record_does_not_launch_again(self):
        self.invoke("run", "once-only")
        self.state.records.clear()
        with self.assertRaises(bridge.BridgeError):
            self.client.operations("boot-one:missing")
        self.assertEqual(self.state.launches, 1)
        self.assertEqual(len(self.state.posts), 1)

    def test_post_can_outlast_get_timeout_within_operation_budget(self):
        self.state.operation_wait = 1.0
        self.state.operation_delay = 0.15
        client = self.new_client(timeout=0.05, operation_timeout=1.0)
        result = self.invoke("toggle", "slow-native-operation", client)
        self.assertTrue(result["readback"]["mods"]["mods"][1]["active"])
        self.assertEqual(self.state.polls, 0)
        self.assertEqual(self.state.executions, 1)
        self.assertEqual(len(self.state.posts), 1)

    def test_waiting_run_derives_budget_from_process_timeout(self):
        self.state.operation_wait = 1.0
        self.state.operation_delay = 0.15
        client = self.new_client(timeout=0.05, operation_timeout=0.08)
        result = client.run("Registered Tool", wait=True, process_timeout=0.2,
                            operation_id="longer-process-budget", allow_destructive=True)
        self.assertTrue(result["started"])
        self.assertFalse(result["readback"]["completed"])
        self.assertEqual(self.state.launches, 1)
        self.assertEqual(len(self.state.posts), 1)

    def test_poll_does_not_queue_profile_reads_before_terminal(self):
        self.state.async_route = "/toggle"
        def main_thread_busy(route):
            if route == "/profiles" and any(not r["terminal"] for r in self.state.records.values()):
                raise AssertionError("profile read queued while native operation was pending")
        self.state.on_get = main_thread_busy
        result = self.invoke("toggle", "native-main-thread")
        self.assertTrue(result["readback"]["mods"]["mods"][1]["active"])
        methods = [(method, path) for method, path, _ in self.state.requests]
        post = methods.index(("POST", "/toggle"))
        first_poll = methods.index(("GET", "/operations"), post)
        last_poll = len(methods) - 1 - methods[::-1].index(("GET", "/operations"))
        self.assertEqual(methods[post + 1:first_poll], [])
        self.assertTrue(all(path == "/operations" for _, path in methods[first_poll:last_poll + 1]))
        self.assertIn(("GET", "/profiles"), methods[last_poll + 1:])

    def test_invalid_post_replies_preserve_recovery_id_after_application(self):
        for operation_id, reply in (
            ("truncated-applied", (200, b'{"applied":true}', {"Content-Length": "500"})),
            ("malformed-applied", (200, b"not-json", {})),
            ("unstructured-failure", (500, {"error": TOKEN}, {})),
        ):
            self.state.post_reply = reply
            self.state.mods[1]["active"] = False
            before = self.state.executions
            with self.subTest(operation_id=operation_id), self.assertRaises(bridge.BridgeUncertain) as error:
                self.invoke("toggle", operation_id)
            outcome = error.exception
            self.assertEqual(outcome.operation_id, operation_id)
            self.assertEqual(outcome.caller_run_id, "durable-test-run")
            self.assertIsNone(outcome.identifier)
            self.assertIsNone(outcome.record)
            self.assertNotIn(TOKEN, str(outcome))
            self.assertTrue(self.state.mods[1]["active"])
            self.assertEqual(self.state.executions, before + 1)
        self.assertEqual(len(self.state.posts), 3)

    def test_terminal_500_partial_failure_carries_correlated_record(self):
        self.state.result_override = {"failed": True, "partial": True}
        with self.assertRaises(bridge.BridgeFailed) as error:
            self.invoke("toggle", "partial-native-work")
        outcome = error.exception
        self.assertEqual(outcome.operation_id, "partial-native-work")
        self.assertEqual(outcome.caller_run_id, "durable-test-run")
        self.assertEqual(outcome.identifier, outcome.record["id"])
        self.assertEqual(outcome.record["httpStatus"], 500)
        self.assertEqual(outcome.record["state"], "failed")
        self.assertTrue(outcome.record["result"]["partial"])
        self.assertTrue(self.state.mods[1]["active"])
        self.assertEqual(self.state.executions, 1)
        self.assertEqual(len(self.state.posts), 1)

    def test_readback_mismatch_retains_successful_terminal_record(self):
        self.state.after_apply = lambda route: self.state.mods[0].update(active=False)
        with self.assertRaises(bridge.BridgeFailed) as error:
            self.invoke("toggle", "readback-diverged")
        self.assertEqual(error.exception.operation_id, "readback-diverged")
        self.assertEqual(error.exception.identifier, error.exception.record["id"])
        self.assertEqual(error.exception.record["state"], "succeeded")
        self.assertTrue(self.state.mods[1]["active"])
        self.assertFalse(self.state.mods[0]["active"])
        self.assertEqual(self.state.executions, 1)
        self.assertEqual(len(self.state.posts), 1)

    def test_get_202_job_is_not_a_state_snapshot(self):
        job = {"pending": True, "job": {"id": "boot-one:job:1", "state": "running", "terminal": False}}
        self.state.replies["/mods"] = [(202, job, {})]
        with self.assertRaises(bridge.BridgeError):
            self.client.mods()
        self.assertEqual(self.state.posts, [])

    def test_readback_202_retains_mutation_journal_without_replaying(self):
        def pending_read(route):
            self.state.replies["/mods"] = [
                (202, {"pending": True, "job": {"id": "boot-one:job:1", "terminal": False}}, {})]
        self.state.after_apply = pending_read
        with self.assertRaises(bridge.BridgeUncertain) as error:
            self.invoke("toggle", "readback-unavailable")
        self.assertEqual(error.exception.operation_id, "readback-unavailable")
        self.assertEqual(error.exception.identifier, error.exception.record["id"])
        self.assertEqual(error.exception.record["state"], "succeeded")
        self.assertEqual(self.state.executions, 1)
        self.assertEqual(len(self.state.posts), 1)


class BridgeInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="bridge-installer-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()  # CI TEMP is an 8.3 alias
        self.mo2 = self.base / "MO2"
        self.mo2.mkdir()
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"not executable")
        self.archive = self.base / "bridge.zip"
        self.contents = {"mo2aibridge/__init__.py": b"raise RuntimeError('must never execute')\n",
                         "mo2aibridge/LICENSE": b"synthetic license\n",
                         "mo2aibridge/README.md": b"synthetic readme\n",
                         "mo2aibridge/locale/en.json": b'{"hello":"Hello"}\n'}
        self.make_archive(self.contents)

    def make_archive(self, members):
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, content in members.items():
                archive.writestr(name, content)

    def pinned(self):
        return mock.patch.object(bridge, "BRIDGE_SHA256", hashlib.sha256(self.archive.read_bytes()).hexdigest())

    def tree(self):
        return sorted(str(path.relative_to(self.mo2)) for path in self.mo2.rglob("*"))

    def test_plan_is_read_only_and_install_preserves_all_shipped_files(self):
        before = self.tree()
        with self.pinned():
            plan = bridge.bridge_install_plan(self.archive, self.mo2)
            self.assertEqual(self.tree(), before)
            expected = sorted(str((self.mo2 / "plugins" / name).resolve()) for name in self.contents)
            self.assertEqual(sorted(plan), expected)
            self.assertTrue(all(isinstance(path, str) and Path(path).is_absolute() for path in plan))
            installed = bridge.install_bridge(self.archive, self.mo2)
        self.assertEqual(sorted(installed), expected)
        for name, content in self.contents.items():
            self.assertEqual((self.mo2 / "plugins" / name).read_bytes(), content)
        self.assertEqual(sorted(str(p.resolve()) for p in (self.mo2 / "plugins").rglob("*") if p.is_file()), expected)

    def test_hash_mismatch_refuses_before_filesystem_changes(self):
        before = self.tree()
        with mock.patch.object(bridge, "BRIDGE_SHA256", "0" * 64):
            for method in (bridge.bridge_install_plan, bridge.install_bridge):
                with self.subTest(method=method.__name__), self.assertRaises(bridge.BridgeError):
                    method(self.archive, self.mo2)
                self.assertEqual(self.tree(), before)

    def test_existing_destination_is_never_overwritten(self):
        package = self.mo2 / "plugins" / "mo2aibridge"
        package.mkdir(parents=True)
        marker = package / "keep.txt"
        marker.write_bytes(b"owner content")
        before = self.tree()
        with self.pinned():
            for method in (bridge.bridge_install_plan, bridge.install_bridge):
                with self.subTest(method=method.__name__), self.assertRaises(bridge.BridgeError):
                    method(self.archive, self.mo2)
        self.assertEqual(marker.read_bytes(), b"owner content")
        self.assertEqual(self.tree(), before)

    def test_unsafe_archive_members_are_refused_before_publish(self):
        names = ("../escaped.txt", "mo2aibridge/../../escaped.txt", "/absolute.txt", "C:/escaped.txt",
                 "mo2aibridge/..\\escaped.txt", "mo2aibridge\\..\\escaped.txt", "otherpackage/file.py")
        for name in names:
            with self.subTest(member=name):
                self.make_archive(dict(self.contents, **{name: b"unsafe"}))
                before = self.tree()
                with self.pinned():
                    with self.assertRaises(bridge.BridgeError):
                        bridge.install_bridge(self.archive, self.mo2)
                self.assertEqual(self.tree(), before)
                self.assertFalse((self.base / "escaped.txt").exists())

    def test_archive_symlink_is_not_extracted(self):
        with zipfile.ZipFile(self.archive, "a") as archive:
            link = zipfile.ZipInfo("mo2aibridge/link")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "../../outside")
        before = self.tree()
        with self.pinned(), self.assertRaises(bridge.BridgeError):
            bridge.install_bridge(self.archive, self.mo2)
        self.assertEqual(self.tree(), before)

    def test_corrupt_payload_does_not_publish_partial_package(self):
        data = self.archive.read_bytes()
        self.assertIn(b"synthetic license", data)
        self.archive.write_bytes(data.replace(b"synthetic license", b"corrupted license", 1))
        with self.pinned(), self.assertRaises(bridge.BridgeError):
            bridge.install_bridge(self.archive, self.mo2)
        self.assertFalse((self.mo2 / "plugins" / "mo2aibridge").exists())
        plugins = self.mo2 / "plugins"
        if plugins.exists():
            self.assertEqual(list(plugins.iterdir()), [])

    def redirect_directory(self, link, target):
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)

    def test_redirected_plugin_parent_cannot_redirect_install(self):
        outside = self.base / "outside"
        outside.mkdir()
        marker = outside / "keep.txt"
        marker.write_bytes(b"untouched")
        self.redirect_directory(self.mo2 / "plugins", outside)
        with self.pinned():
            for method in (bridge.bridge_install_plan, bridge.install_bridge):
                with self.subTest(method=method.__name__), self.assertRaises(bridge.BridgeError):
                    method(self.archive, self.mo2)
        self.assertEqual(list(outside.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"untouched")

    def test_redirected_mo2_root_cannot_redirect_install(self):
        alias = self.base / "MO2-alias"
        self.redirect_directory(alias, self.mo2)
        before = self.tree()
        with self.pinned():
            for method in (bridge.bridge_install_plan, bridge.install_bridge):
                with self.subTest(method=method.__name__), self.assertRaises(bridge.BridgeError):
                    method(self.archive, alias)
        self.assertEqual(self.tree(), before)

    def test_cleanup_failure_does_not_hide_published_install(self):
        with self.pinned(), mock.patch.object(bridge.os, "rmdir", side_effect=PermissionError("locked")):
            installed = bridge.install_bridge(self.archive, self.mo2)
        for name, content in self.contents.items():
            self.assertIn(str(self.mo2 / "plugins" / name), installed)
            self.assertEqual((self.mo2 / "plugins" / name).read_bytes(), content)

    def test_cleanup_failure_preserves_original_install_error(self):
        original = bridge.BridgeError("publication refused")
        with self.pinned(), mock.patch.object(bridge.os, "rmdir", side_effect=PermissionError("locked")), \
                mock.patch.object(bridge, "_publish_new", side_effect=original):
            with self.assertRaises(bridge.BridgeError) as error:
                bridge.install_bridge(self.archive, self.mo2)
        self.assertIs(error.exception, original)
        self.assertFalse((self.mo2 / "plugins" / "mo2aibridge").exists())

    def test_verified_archive_does_not_reclassify_caller_exceptions(self):
        for original in (OSError("caller I/O"), ValueError("caller value"), RuntimeError("caller runtime")):
            with self.subTest(kind=type(original).__name__), self.pinned():
                with self.assertRaises(type(original)) as error:
                    with bridge._verified_archive(self.archive):
                        raise original
                self.assertIs(error.exception, original)


if __name__ == "__main__":
    unittest.main()
