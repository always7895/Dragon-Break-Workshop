"""v1.8.0 offline tests: launchers, System One nodes and vision budgets."""
from __future__ import annotations
import functools, json, os, tempfile, time, unittest
from pathlib import Path
from unittest import mock
from fixture import modops
import modops_models as models, modops_systemone as systemone



class CliTemp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dbw-v180-cli-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {k: str(self.root / k) for k in ("LOCALAPPDATA", "APPDATA", "USERPROFILE")})
        env.start()
        self.addCleanup(env.stop)

    def put(self, *parts):
        path = self.root.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("@echo off\n", encoding="utf-8")
        return path


class DecisionLauncherTests(CliTemp):
    def scripts(self, *names):
        for n in names: self.put("L", n)
        return [self.root / "L"]

    def test_discover_launchers_finds_known_scripts_and_refuses_links(self):
        roots = self.scripts("Start-Nemotron-Decision-CPU.ps1", "Start-Mistral5-Nano-Basalt.ps1", "Start-Piccolo-4B-VL-CPU.ps1", "Other.ps1")
        found = {x["id"]: x for x in models.discover_launchers(roots=roots)}
        self.assertEqual({"nemotron-decision", "basalt", "piccolo-vl"}, set(found))
        self.assertEqual((9932, "systemone", True, True, 0, "vision_decision"), tuple(found["piccolo-vl"][k] for k in ("port", "protocol", "cpu_only", "ocr", "vram_mib", "role")))
        self.assertEqual((9931, "systemone", True, 0, "decision"), tuple(found["nemotron-decision"][k] for k in ("port", "protocol", "cpu_only", "vram_mib", "role")))
        self.assertEqual((8001, "openai", "pi", "mistral-5-nano-uncensored"), tuple(found["basalt"][k] for k in ("port", "protocol", "harness", "model")))
        self.assertEqual(str(self.root / "L" / "Start-Mistral5-Nano-Basalt.ps1"), found["basalt"]["script"])
        by_env = models.discover_launchers(env={"MODOPS_LLM_LAUNCHERS": str(self.root / "none") + os.pathsep + str(self.root / "L")})
        by_env = [x for x in by_env if x["id"] in ("nemotron-decision", "basalt")]  # this PC's own <drive>:/LLM may add piccolo-vl
        self.assertEqual({"nemotron-decision", "basalt"}, {x["id"] for x in by_env})  # env folders win over <drive>:/LLM/Launchers
        self.assertTrue(all(x["script"].startswith(str(self.root)) for x in by_env))
        with mock.patch.object(models, "_no_link_chain", side_effect=lambda p: Path(p).parent.name != "L"):
            self.assertEqual([], models.discover_launchers(roots=roots))
        link = self.root / "J" / "Start-Nemotron-Decision-CPU.ps1"
        link.parent.mkdir()
        try: link.symlink_to(self.root / "L" / "Start-Nemotron-Decision-CPU.ps1")
        except OSError: return
        self.assertEqual([], models.discover_launchers(roots=[self.root / "J"]))

    def test_locked_root_is_skipped_and_next_root_still_found(self):
        roots, real = [self.root / "X", *self.scripts("Start-Nemotron-Decision-CPU.ps1")], Path.is_file
        def is_file(p):
            if p.parent.name == "X": raise PermissionError("locked drive")
            return real(p)
        with mock.patch.object(Path, "is_file", is_file):
            self.assertEqual(["nemotron-decision"], [x["id"] for x in models.discover_launchers(roots=roots)])

    def test_ready_health_and_cjk_payload_fit(self):
        kw = dict(launcher_roots=[self.root / "none"], port_probe=lambda p: True, http_get=lambda u: {"status": "ready"})
        r = systemone.ensure_decision_server(env={}, **kw)
        self.assertEqual((True, False), (r["ok"], r["started"]))
        names = [chr(0x4E00 + i) * 65 for i in range(10)]
        post = lambda url, payload, timeout: {"model": models.NEMOTRON_DECISION_MODEL, "answers": {"q": {"type": "choice", "choice": "c3", "confidence": 0.9, "probabilities": {k: float(k == "c3") for k in payload["questions"]["q"]["criteria"]}}}}
        decide = functools.partial(systemone.decide, http_post=post, port_probe=lambda p: p == 9931)
        with mock.patch.object(systemone, "decide", decide), mock.patch.object(systemone, "_OFF", set()), mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0", "LOCALAPPDATA": str(self.root)}):
            self.assertEqual(names[3], systemone.ask("same_function", {"mod": "中文模組"}, choices=names)["choice"])

    def test_ensure_decision_server_gates_and_starts(self):
        roots, calls, health = self.scripts("Start-Nemotron-Decision-CPU.ps1"), [], {"status": "loading"}
        kw = dict(launcher_roots=roots, port_probe=lambda p: True, http_get=lambda u: health, starter=lambda cmd, to: calls.append(cmd))
        self.assertEqual({"ok": False, "reason": "AUTO_START_DISABLED"}, systemone.ensure_decision_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw))
        self.assertEqual([], calls)
        self.assertEqual("LAUNCHER_NOT_FOUND", systemone.ensure_decision_server(env={}, **{**kw, "launcher_roots": [self.root / "none"]})["reason"])
        self.assertEqual("NOT_HEALTHY_AFTER_START", systemone.ensure_decision_server(env={}, **kw)["reason"])
        self.assertEqual(["-File", str(roots[0] / "Start-Nemotron-Decision-CPU.ps1"), "-Port", "9931"], calls[0][-4:])
        kw["starter"] = lambda cmd, to: health.update(status="ok")
        self.assertEqual({"ok": True, "url": models.NEMOTRON_DECISION_URL, "model": models.NEMOTRON_DECISION_MODEL, "started": True}, systemone.ensure_decision_server(env={}, **kw))
        self.assertFalse(systemone.ensure_decision_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw)["started"])
        self.assertEqual("NOT_HEALTHY_AFTER_START", systemone.ensure_decision_server(env={}, **{**kw, "port_probe": lambda p: False})["reason"])
        roots, calls = self.scripts("Start-Piccolo-4B-VL-CPU.ps1"), []
        r = systemone.ensure_decision_server("piccolo-vl", env={}, launcher_roots=roots, port_probe=lambda p: bool(calls), http_get=lambda u: {"status": "ok"}, starter=lambda cmd, to: calls.append(cmd))
        self.assertEqual((True, models.PICCOLO_VL_URL, ["-Port", "9932"]), (r["ok"], r["url"], calls[0][-2:]))


class ExecutorAutoStartTests(CliTemp):
    def test_ensure_executor_server_ready_spawn_and_gates(self):
        self.put("L", "Start-Mistral5-Nano-Basalt.ps1")
        roots = [self.root / "L"]
        spawned = []
        listing = {"data": [{"id": "mistral-5-nano-uncensored"}]}
        kw = dict(launcher_roots=roots, port_probe=lambda p: p == 8001, http_get=lambda u: listing, spawner=spawned.append, timeout=0, sleep=lambda s: None)
        up = {"ok": True, "id": "basalt", "url": "http://127.0.0.1:8001/v1", "model": "mistral-5-nano-uncensored", "started": False}
        self.assertEqual(up, models.ensure_executor_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw))  # already up: no start needed
        self.assertEqual({"ok": False, "reason": "UNKNOWN_EXECUTOR"}, models.ensure_executor_server("nemotron-decision", env={}, **kw))
        listing["data"] = []
        self.assertEqual({"ok": False, "reason": "AUTO_START_DISABLED"}, models.ensure_executor_server(env={"MODOPS_NO_MODEL_CONFIG": "1"}, **kw))
        self.assertEqual({"ok": False, "reason": "LAUNCHER_NOT_FOUND"}, models.ensure_executor_server(env={}, **{**kw, "launcher_roots": [self.root / "none"]}))
        self.assertEqual([], spawned)
        self.assertEqual({"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}, models.ensure_executor_server(env={}, **kw))
        self.assertEqual(["powershell.exe", "-File", str(roots[0] / "Start-Mistral5-Nano-Basalt.ps1"), "-Port", "8001"], spawned[0][:1] + spawned[0][-4:])
        polls = []
        sleeps = []
        def get(u):
            polls.append(u)
            return {"data": [{"id": "mistral-5-nano-uncensored"}] if len(polls) > 3 else []}
        r = models.ensure_executor_server(env={}, **{**kw, "http_get": get, "timeout": 45, "sleep": sleeps.append})
        self.assertEqual(({**up, "started": True}, [0.5, 0.5]), (r, sleeps))
        kw["spawner"] = lambda a: listing.update(data=[{"id": "mistral-5-nano-uncensored"}])  # timeout=0 still checks once after the spawn
        self.assertEqual({**up, "started": True}, models.ensure_executor_server(env={}, **kw))

    def test_default_spawner_is_detached_and_never_waited(self):
        self.put("L", "Start-Mistral5-Nano-Basalt.ps1")
        with mock.patch.object(models.subprocess, "Popen") as popen, mock.patch.object(models, "run_hidden") as blocking:
            r = models.ensure_executor_server(env={}, launcher_roots=[self.root / "L"], port_probe=lambda p: False, timeout=0, sleep=lambda s: None)
        self.assertEqual("NOT_HEALTHY_AFTER_START", r["reason"])
        blocking.assert_not_called()
        opts = popen.call_args.kwargs
        self.assertEqual((models.subprocess.DEVNULL,) * 3 + (True,), (opts["stdin"], opts["stdout"], opts["stderr"], opts["close_fds"]))
        hidden = models.NO_WINDOW | getattr(models.subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        self.assertEqual((hidden, 0), (opts["creationflags"] & hidden, opts["creationflags"] & getattr(models.subprocess, "DETACHED_PROCESS", 0)))


class BasaltResumeTests(unittest.TestCase):
    def setUp(self):
        import modops_hostlock as hostlock
        tmp = tempfile.TemporaryDirectory(prefix="dbw-v180-resume-")
        self.addCleanup(tmp.cleanup)
        self.h, self.root = hostlock, Path(tmp.name)
        env = mock.patch.dict(os.environ, {"MODOPS_HOST_LOCK": str(self.root / "host.lock")})
        env.start()
        self.addCleanup(env.stop)
        live = mock.patch.object(hostlock, "skyrim_live", return_value=False)
        self.live = live.start()
        self.addCleanup(live.stop)

    def stop(self, listing, cpu=()):
        with mock.patch.object(self.h, "_tasklist_csv", return_value=listing), mock.patch.object(self.h, "_cpu_only_llm_pids", return_value=set(cpu)), mock.patch.object(self.h, "terminate_tree") as term:
            return self.h.stop_llm_servers(), [c.args[0] for c in term.call_args_list]

    def test_stop_writes_marker_and_resume_consumes_it_once(self):
        marker = self.h.basalt_resume_path()
        self.assertEqual(self.root / "resume-basalt.json", marker)
        self.assertEqual(([4242], [4242]), self.stop('"basalt.exe","4242"\r\n"llama-server.exe","77"\r\n', cpu=[77]))
        self.assertEqual([4242], json.loads(marker.read_text(encoding="utf-8"))["pids"])
        self.assertEqual(([], []), self.stop('"llama-server.exe","77"\r\n', cpu=[77]))  # no Basalt now: the pending marker stays
        self.assertEqual([4242], json.loads(marker.read_text(encoding="utf-8"))["pids"])
        calls, starter = [], lambda: calls.append(1) or {"ok": True, "started": True}
        for env in ({"MODOPS_AUTO_RESUME_BASALT": "0"}, {"MODOPS_NO_MODEL_CONFIG": "1"}):
            self.assertEqual({"ok": False, "reason": "RESUME_GATED"}, self.h.resume_llm_servers(env=env, starter=starter))
        self.live.return_value = True  # PLAY detached: Skyrim keeps the VRAM and the marker waits
        self.assertEqual({"ok": False, "reason": "RESUME_GATED"}, self.h.resume_llm_servers(env={}, starter=starter, force=True))
        self.live.return_value = False
        self.assertTrue(marker.exists())
        self.assertEqual({"ok": True, "started": True}, self.h.resume_llm_servers(env={}, starter=starter))
        self.assertFalse(marker.exists())
        self.assertEqual({"ok": False, "reason": "NO_MARKER"}, self.h.resume_llm_servers(env={}, starter=starter))
        self.assertEqual([1], calls)
        marker.write_text(json.dumps({"stopped_at": time.time() - 7 * 3600, "pids": [1]}), encoding="utf-8")
        self.assertEqual({"ok": False, "reason": "NO_MARKER"}, self.h.resume_llm_servers(env={}, starter=starter))
        self.assertFalse(marker.exists())
        self.assertEqual({"ok": True, "started": True}, self.h.resume_llm_servers(env={}, starter=starter, force=True))
        self.assertEqual([1, 1], calls)
        self.stop('"basalt.exe","5"\r\n')
        with mock.patch.object(self.h, "_tasklist_csv", return_value=""), mock.patch.object(models, "ensure_executor_server", return_value={"ok": True}) as ensure:
            self.assertEqual({"ok": True}, self.h.resume_llm_servers(env={}))
        self.assertEqual((("basalt",), {"env": {}}), (ensure.call_args.args, ensure.call_args.kwargs))

    def test_every_lock_holder_resumes_a_pending_marker_outside_unittest(self):
        import sys
        with mock.patch.object(self.h, "resume_llm_servers", side_effect=OSError("no launcher")) as resume, mock.patch.dict(sys.modules):
            for marked, unittest_loaded, want in ((True, True, 0), (True, False, 1), (False, False, 1)):
                self.h.basalt_resume_path().write_text("{}", encoding="utf-8") if marked else self.h.basalt_resume_path().unlink()
                if not unittest_loaded: sys.modules.pop("unittest", None)
                with self.h.held("modops go"): pass  # a failing resume never breaks the release
                self.assertEqual((want, False), (resume.call_count, (self.root / "host.lock").exists()))


class MultiSystemOneTests(CliTemp):
    Q = {"pick": {"type": "choice", "instructions": "Pick", "criteria": {"a": "A", "b": "B"}}}
    ACT = {"action": {"type": "choice", "instructions": "Next?", "criteria": {"none": "N", "wait": "W"}}, "render_defect": {"type": "noul", "instructions": "Defect?"}}

    def fake(self, live, answers, sent):
        """port_probe and http_post for nodes on the given ports; answers maps port -> answers dict."""
        def post(url, *, payload, timeout):
            port = int(url.split(":")[2].split("/")[0])
            sent.append((port, payload))
            return {"model": {9931: models.NEMOTRON_DECISION_MODEL, 9932: models.PICCOLO_VL_MODEL}.get(port, "x"), "answers": answers[port]}
        return dict(port_probe=lambda p: p in live, http_post=post)

    @staticmethod
    def choice(p_a, key="pick"): return {key: {"type": "choice", "choice": "a" if p_a >= 0.5 else "b", "probabilities": {"a": p_a, "b": round(1 - p_a, 6)}, "confidence": max(p_a, 1 - p_a)}}

    def test_failover_and_standalone(self):
        sent = []
        res = systemone.decide({}, self.Q, auto_start=False, **self.fake({9932}, {9932: self.choice(0.9)}, sent))  # Nemotron absent: Piccolo answers
        self.assertEqual((True, models.PICCOLO_VL_MODEL, [9932]), (res["ok"], res["model"], [p for p, _ in sent]))
        sent.clear()
        res = systemone.decide({}, self.Q, media=["shot.png"], auto_start=False, **self.fake({9931, 9932}, {9932: self.choice(0.95)}, sent))  # media skips Nemotron
        self.assertEqual(([9932], ["shot.png"]), ([p for p, _ in sent], sent[0][1]["media"]))
        self.assertEqual({"ok": False, "reason": "LOCAL_CPU_SERVICE_DOWN", "answers": {}}, systemone.decide({}, self.Q, auto_start=False, **self.fake(set(), {}, sent)))
        self.assertEqual("LAUNCHER_NOT_FOUND", systemone.decide({}, self.Q, env={}, launcher_roots=[self.root / "none"], port_probe=lambda p: False)["reason"])  # no node, no launcher
        sent.clear()
        vl = dict(env={"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7002"}, http_get=lambda u: {"status": "ok", "model": "custom-vl", "ocr": True})
        res = systemone.decide({}, self.Q, media=["/img.png"], auto_start=False, **vl, **self.fake({7002}, {7002: self.choice(0.9)}, sent))  # custom VL extra serves media
        self.assertEqual((True, [7002], ["/img.png"]), (res["ok"], [p for p, _ in sent], sent[0][1]["media"]))

    def test_discovery_extra_urls_run_and_client_arbitration(self):
        env = {"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7001; https://example.com:1,http://localhost:9931"}
        health = {9932: {"status": "ok", "model": "piccolo-4b-vl", "device": "cpu", "ocr": True}, 7001: {"status": "ready", "model": "qwen-vl", "device": "cuda"}}
        nodes = systemone.discover_systemone_nodes(env=env, port_probe=lambda p: p in health, http_get=lambda u: health[int(u.split(":")[2].split("/")[0])])
        self.assertEqual(["nemotron-decision", "piccolo-vl", "systemone", "systemone:7001"], [n["id"] for n in nodes])
        pic = nodes[1]
        ext = nodes[3]
        self.assertEqual((True, True, True, True), (pic["reachable"], pic["ocr"], pic["supports_vision"], pic["ready"]))
        self.assertEqual((True, False, False), (ext["supports_vision"], ext["cpu_only"], ext["ready"]))
        good = {"model": models.PICCOLO_VL_MODEL, "answers": {"answer": {"type": "choice", "choice": "yes", "probabilities": {"yes": 0.9, "no": 0.1}}}}
        listing = {"backends": [{"name": "piccolo-vl", "status": "AVAILABLE", "reason": "LOCAL_CPU_READY", "models": [models.PICCOLO_VL_MODEL]}], "jobs": {}}
        r = models.run("choice", "yes?", backend="piccolo-vl", listing=listing, settings=self.root / "none.json", http_post=lambda url, payload, timeout: good)
        self.assertEqual((True, "yes", models.PICCOLO_VL_MODEL), (r["ok"], r["answer"]["choice"], r["model"]))
        sent = []
        answers = {9932: {**self.choice(0.7, "action"), "render_defect": {"type": "noul", "noul": 0.1}}, 9931: self.choice(0.1, "action")}
        answers[9932]["action"]["probabilities"] = {"none": 0.7, "wait": 0.3}
        answers[9932]["action"]["choice"], answers[9931]["action"] = "none", {"type": "choice", "choice": "wait", "probabilities": {"none": 0.1, "wait": 0.9}, "confidence": 0.9}
        client = systemone.systemone_client(**self.fake({9931, 9932}, answers, sent))
        self.assertEqual("ready", client.state())
        got = client.evaluate({"stage": "walk"}, self.ACT, ["shot.png"])
        self.assertEqual(([9932, 9931], "wait", 0.6, models.NEMOTRON_DECISION_MODEL), ([p for p, _ in sent], got["action"]["choice"], round(got["action"]["probabilities"]["wait"], 6), got["action"]["arbiter_model"]))
        self.assertIn("vision_action", sent[1][1]["state"])
        sent.clear()
        alone = systemone.systemone_client(**self.fake({9932}, answers, sent)).evaluate({}, self.ACT, ["shot.png"])
        self.assertEqual(([9932], "none"), ([p for p, _ in sent], alone["action"]["choice"]))
        self.assertEqual(("down", {}), (systemone.systemone_client(port_probe=lambda p: False).state(), systemone.systemone_client(port_probe=lambda p: False).evaluate({}, self.ACT, ["s.png"])))

    def test_systemone_client_two_stage_live_advisor_gate(self):
        import modops_worldqa as wq
        crit = list(wq.ADVISOR_QUESTIONS["screen"]["criteria"])
        def screen(c, p): return {"type": "choice", "choice": c, "probabilities": {k: p if k == c else round((1 - p) / (len(crit) - 1), 6) for k in crit}, "confidence": p}
        rest = {"render_defect": {"type": "noul", "noul": 0.1}, "error_text": {"type": "noul", "noul": 0.7},
                "action": {"type": "choice", "choice": wq.ENTER_ACTION, "probabilities": {"none": 0.2, "wait": 0.2, wq.ENTER_ACTION: 0.6}, "confidence": 0.6}}
        nem = {"action": {"type": "choice", "choice": wq.ENTER_ACTION, "probabilities": {"none": 0.05, "wait": 0.05, wq.ENTER_ACTION: 0.9}, "confidence": 0.9}}
        def run(choice, p, signal):
            sent = []
            def post(url, *, payload, timeout):
                port = int(url.split(":")[2].split("/")[0])
                sent.append((port, set(payload["questions"])))
                return {"model": "m", "answers": nem if port == 9931 else {"screen": screen(choice, p)} if set(payload["questions"]) == {"screen"} else rest}
            got = systemone.systemone_client(port_probe=lambda q: q in (9931, 9932), http_post=post).evaluate({"controller_signal": signal}, wq.ADVISOR_QUESTIONS, ["s1-x.png"])
            return got, sent
        for choice, p, signal, act in (("in_world", 0.92, "walk_start", "none"), ("loading_screen", 0.90, "menu_settled", "wait")):
            got, sent = run(choice, p, signal)
            self.assertEqual(([(9932, {"screen"})], act, 0.0, 0.0, 1.0), (sent, got["action"]["choice"], got["render_defect"]["noul"], got["error_text"]["noul"], got["action"]["probabilities"][act]))
            self.assertEqual((act, False), (wq._parse_answers(got)[0]["action"]["choice"], wq._parse_answers(got)[1]))
        for choice, p, signal in (("in_world", 0.92, "world_signal"), ("message_box", 0.91, "walk_start"), ("black_or_frozen", 0.88, "idle_end"), ("in_world", 0.72, "walk_start")):
            got, sent = run(choice, p, signal)
            self.assertEqual([(9932, {"screen"}), (9932, {"render_defect", "error_text", "action"}), (9931, {"action"})], sent, (choice, signal))
            self.assertEqual((choice, 0.7, "m"), (got["screen"]["choice"], got["error_text"]["noul"], got["action"]["arbiter_model"]))
        bad = lambda url, *, payload, timeout: {"model": "m", "answers": {"screen": screen("message_box", 0.9)} if set(payload["questions"]) == {"screen"} else {}}
        self.assertEqual({}, systemone.systemone_client(port_probe=lambda q: q == 9932, http_post=bad).evaluate({}, wq.ADVISOR_QUESTIONS, ["s.png"]))
        self.assertEqual({}, systemone.systemone_client(port_probe=lambda q: q == 9932, http_post=lambda url, *, payload, timeout: {"model": "m", "answers": {}}).evaluate({}, wq.ADVISOR_QUESTIONS, ["s.png"]))
        seen = []
        client = type("C", (), {"state": lambda self: "ready", "evaluate": lambda self, st, q, media: seen.append(media) or {}})()
        with tempfile.TemporaryDirectory() as d:
            full, small, late = (Path(d) / n for n in ("walk.png", "s1-walk.png", "s1-late.png"))
            for f in (full, small, late): f.write_bytes(b"png")
            adv = wq.LiveAdvisor(client)
            adv.start()
            self.assertTrue(adv.submit(full, {"stage": "walk"}, media_path=small))
            for _ in range(200):
                if adv.completed: break
                time.sleep(0.01)
            adv.stop()
            adv.join(5)
            self.assertEqual(([[str(small)]], False, True, False, False), (seen, small.exists(), full.exists(), adv.submit(full, {}, media_path=late), late.exists()))
            self.assertEqual(str(full), adv.evidence()["calls"][0]["screenshot"])

    def test_vision_timeout_defaults_and_caps(self):
        tos = []
        def fake(live, answers):
            def post(url, *, payload, timeout):
                tos.append((int(url.split(":")[2].split("/")[0]), timeout))
                return {"model": "m", "answers": answers[tos[-1][0]]}
            return dict(port_probe=lambda p: p in live, http_post=post)
        for kw, want in (({"media": ["shot.png"]}, 75.0), ({"media": ["shot.png"], "timeout": 9.5}, 9.5), ({"media": ["shot.png"], "timeout": 15.0}, 15.0), ({}, 15.0)):
            tos.clear()
            systemone.decide({}, self.Q, auto_start=False, **kw, **fake({9931, 9932}, {9931: self.choice(0.9), 9932: self.choice(0.9)}))
            self.assertEqual([want], [t for _, t in tos], kw)
        for dev, want in (("cuda", []), ("cpu", [(7002, 75.0)])):  # ready=False GPU vision extras are skipped
            tos.clear()
            systemone.decide({}, self.Q, media=["shot.png"], auto_start=False, env={"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7002"},
                          http_get=lambda u, d=dev: {"status": "ok", "model": "x-vl", "device": d}, **fake({7002}, {7002: self.choice(0.9)}))
            self.assertEqual(want, tos, dev)
        answers = {9932: {**self.choice(0.6, "action"), "render_defect": {"type": "noul", "noul": 0.1}}, 9931: self.choice(0.9, "action")}
        for p in (9931, 9932): answers[p]["action"].update(choice="none", probabilities={"none": 0.6, "wait": 0.4})
        for kw, want in (({"timeout": 12.0}, [(9932, 12.0), (9931, 12.0)]), ({"timeout": 25.0}, [(9932, 25.0), (9931, 15.0)]), ({}, [(9932, 75.0), (9931, 15.0)])):
            tos.clear()
            systemone.systemone_client(**kw, **fake({9931, 9932}, answers)).evaluate({}, self.ACT, ["shot.png"])
            self.assertEqual(want, tos, kw)
        import modops_vision as vision
        (img := self.root / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 120)
        real, tos[:] = systemone.systemone_client, []
        listing = {"backends": [{"name": "piccolo-vl", "status": "AVAILABLE"}], "jobs": {"vision": ["piccolo-vl"]}}
        with mock.patch.object(systemone, "systemone_client", lambda **k: real(**k, **fake({9932}, {9932: {"answer": {"type": "choice", "choice": "a", "probabilities": {"a": 0.9, "b": 0.1}, "confidence": 0.9}}}))):
            vision.judge(img, "Q?", {"a": "A", "b": "B"}, "a", listing=listing, timeout=21.0)
        self.assertEqual(1, len(tos))
        self.assertTrue(0 < tos[0][1] <= 21.0 and tos[0][1] != 75.0, tos)

    def test_vision_auto_starts_only_an_installed_stopped_piccolo(self):
        import modops_vision as vision
        (img := self.root / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 120)
        self.addCleanup(vision.reset_tripped_backends)
        installed = [{"id": "piccolo-vl", "script": "x.ps1"}]
        down = "LOCAL_CPU_SERVICE_DOWN"
        for reason, found, env, starts in ((down, installed, "0", 1), ("NOT_INSTALLED", installed, "0", 0), (down, [], "0", 0), (down, installed, "1", 0)):
            vision.reset_tripped_backends()
            listing = {"backends": [{"name": "piccolo-vl", "status": "UNAVAILABLE", "reason": reason}], "jobs": {"vision": ["piccolo-vl"]}}
            with self.subTest(reason=reason, found=found, env=env), mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": env}), \
                    mock.patch.object(models, "discover_launchers", return_value=found), mock.patch.object(systemone, "systemone_client") as client:
                client.return_value.state.return_value = "down"
                runs = [vision.judge(img, "Q?", {"a": "A", "b": "B"}, "a", listing=listing)["attempts"] for _ in range(2)]
                self.assertEqual([True] * starts, [c.kwargs["auto_start"] for c in client.call_args_list])  # a failed start is not repeated
                self.assertEqual({"backend": "piccolo-vl", "status": "UNAVAILABLE"}, runs[1][0])


class SecurityRegressionTests(unittest.TestCase):
    def test_r1_security_and_resilience_regressions(self):
        # Shared multi-wave cache & 429 rate-limit cache persistence + graceful click-page flush
        import modops_sources as src
        with tempfile.TemporaryDirectory(prefix="dbw-r1-429-") as d:
            base = Path(d)
            cat_p = base / "cat.json"
            slots_p = base / "slots.json"
            cdir = base / "cache"
            page = base / "click.html"
            cat_p.write_text(json.dumps({"schema": "modops.catalog.v1", "entries": [{"name": f"Base{i}", "kind": "nexus", "modid": i + 1, "fileid": i + 10, "tier": 1000, "plugins": [], "enabled": True} for i in range(1500)]}), encoding="utf-8")
            slots_p.write_text(json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [], "tier_expansion_categories": [{"category": "Core", "nexus_category": "Bug Fixes", "quota": 1}]}), encoding="utf-8")
            from types import SimpleNamespace
            ctx = SimpleNamespace(catalogue=cat_p, mo2=base / "mo2", profile_dir=base / "prof", downloads=base / "dl", download_cache=base / "dlc", game=None, rules={})
            calls_seen = [0]
            def q_429(q, _v=None):
                calls_seen[0] += 1
                if calls_seen[0] == 1:
                    return {"mods": {"nodes": [{"modId": 5001, "name": "CachedMod", "summary": "SE", "version": "1.0"}]}}
                raise modops.ModopsError("Nexus metadata API rate limited (Retry-After 3600s); resume later with --cache")
            rep = src.curate_to_tier(ctx, 2500, step_budget=2, max_calls_per_wave=10, click_output=page, apply=True, cache_dir=cdir, global_first=False, slots_path=slots_p, query_fn=q_429)
            self.assertIn("rate limited", (rep.get("rate_limited") or "").lower())
            self.assertFalse(rep["all_grow_ok"])
            shared = cdir / "curate-auto-shared.cache.json"
            self.assertTrue(shared.is_file())
            self.assertIn("5001", json.loads(shared.read_text(encoding="utf-8"))["mods"])
