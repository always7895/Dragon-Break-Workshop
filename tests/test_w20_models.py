"""W20: every AI on the PC is found by itself, used through its harness, and never costs money while something free can answer."""
import contextlib, io, itertools, json, os, random, re, sys, unittest
from pathlib import Path
from unittest import mock
from fixture import ModelSettings, modops, put
import modops_models as models, modops_ready
OK, ANSWER = {"status": "OK", "reason": "", "stderr": b""}, b'{"ok": true}'
class Pc(ModelSettings, unittest.TestCase):
    """An empty PC in a folder with a space and Chinese characters; install() puts a program on it."""
    def setUp(self):
        super().setUp()
        home = self.home = self.root / "使 用者"
        self.enterContext(mock.patch.dict(os.environ, {**dict.fromkeys(("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME", "PROGRAMFILES"), str(home)), "PATH": str(put(home / "bin/node.exe", b"MZ").parent)}))
        for key in ("OLLAMA_HOST", "OPENAI_BASE_URL", "MODOPS_LOCAL_LLM_URLS", "MODOPS_SYSTEMONE_URLS", "MODOPS_NO_MODEL_CONFIG"): os.environ.pop(key, None)
        models._shared_folders.cache_clear()
        self.said, self.calls, self.ports = {}, [], {}
        for name, fn in (("_process", self.process), ("_port_open", lambda p, *a, **k: p in self.ports), ("_own_port_engines", dict), ("skyrim_live", lambda: False),
                         ("_http_json", lambda url, **k: self.ports[int(url.split(":")[2].split("/")[0])])):
            self.enterContext(mock.patch.object(models, name, fn))
    def install(self, exe): return put(self.home / f"bin/{exe}.exe", b"MZ")
    def process(self, argv, **kw):
        self.calls.append((list(argv), kw))
        out = self.said.get((Path(argv[0]).stem, "status" in argv), ANSWER)
        return out if isinstance(out, dict) else {**OK, "stdout": out}
    def rows(self): return {r["name"]: r for r in models.detect(settings=self.cfg)["backends"]}
class Detection(Pc):
    def test_sign_in_words_of_the_real_programs(self):  # observed with Claude Code 2.1.357 and Codex 0.180.0
        for exe, name, text, want in (("claude", "claude-cli", b'{"loggedIn": true, "authMethod": "claude.ai"}', ("AVAILABLE", "subscription")), ("claude", "claude-cli", b'{"loggedIn": false, "authMethod": "none"}', ("UNAVAILABLE", "subscription")),
                ("claude", "claude-cli", b'{"loggedIn": true, "authMethod": "api_key"}', ("AVAILABLE", "paid")), ("codex", "codex-cli", b"Logged in using ChatGPT", ("AVAILABLE", "subscription")),
                ("codex", "codex-cli", b"Not logged in", ("UNAVAILABLE", "subscription")), ("codex", "codex-cli", b"Logged in using an API key", ("AVAILABLE", "paid")), ("codex", "codex-cli", b"something new", ("AVAILABLE", "paid"))):
            self.install(exe), self.said.update({(exe, True): text}), models._state(dict.clear)
            with self.subTest(text=text): self.assertEqual(want, ((row := self.rows()[name])["status"], row["billing"]))
    def test_empty_and_odd_pcs(self):
        seen = lambda: (view := models.overview(self.cfg)) and (view["zh"], [r["name"] for r in view["ready"]], [p["name"] for p in view["problems"]])
        self.assertEqual(("AI：未找到（可以不用，部分文字會少一些翻譯）", [], ["NONE"]), seen())
        self.ports[11434] = {"models": [{"name": "nomic-embed-text"}, {"name": "qwen3:8b"}]}
        self.assertEqual(("AI：自動（本機 1 個）", ["provider:ollama"], []), seen())
        self.install("claude"), self.said.update({("claude", True): b'{"loggedIn": false}'})
        self.assertEqual(("AI：自動（本機 1 個）", ["provider:ollama"], ["claude-cli"]), seen())
        self.install("codex"), self.said.update({("codex", True): b"Logged in using ChatGPT"})
        self.assertEqual(("AI：自動（Codex、本機 1 個）", ["codex-cli", "provider:ollama"], ["claude-cli"]), seen())
        self.assertEqual("harness:claude-local", next(i for i in models.detect(settings=self.cfg)["jobs"]["translate"] if "qwen3:8b" in str(i))["backend"])  # a harness carries the local model first
    @unittest.skipUnless(os.name == "nt", "npm .cmd files exist on Windows only")
    def test_npm_wrappers_start_their_program_without_a_shell(self):
        for style, target in itertools.product(('"%_prog%"  "%dp0%\\{}" %*', '@"%~dp0\\{}"  %*', '"%node%" "%~dp0{}" %*'), ("node_modules/@x/codex/bin/codex.js", "../lib/codex.exe", "run.mjs")):
            with self.subTest(style=style, target=target):
                cmd = put(self.home / "npm/codex.cmd", ('IF EXIST "%dp0%\\node.exe" (\n' + style.format(target.replace("/", "\\"))).encode())
                real = put(self.home / "npm" / target, b"MZ")
                got = models._direct_executable("codex")
                self.assertEqual(real.resolve(), Path(got if target.endswith(".exe") else got[1]).resolve())
                real.unlink()
                self.assertIsNone(models._direct_executable("codex"))
                self.install("codex")  # a broken wrapper does not hide a good program
                self.assertTrue(models._direct_executable("codex").casefold().endswith("codex.exe"))
                (self.home / "bin/codex.exe").unlink(), cmd.unlink()
    def test_one_broken_program_costs_only_itself(self):
        self.install("claude"), self.said.update({("claude", True): b'{"authMethod": "claude.ai"}'})
        real = models._harness_row
        with mock.patch.object(models, "_harness_row", lambda name, *a, **k: real(name, *a, **k) if name != "omp" else os.stat("no such file")): rows = self.rows()
        self.assertEqual(("AVAILABLE", "DETECT_FileNotFoundError"), (rows["claude-cli"]["status"], rows["omp"]["reason"]))
class Choosing(Pc):
    def test_paid_is_never_before_free_in_any_mix(self):
        rng, kinds = random.Random(20), ("subscription", "local", "http", "paid")
        for _ in range(300):
            rows = [{"name": n, "status": rng.choice(("AVAILABLE", "UNAVAILABLE")), "billing": rng.choice(kinds), "models": [rng.choice("abc")] * rng.randint(0, 1)} for n in ("claude-cli", "agy", "codex-cli", "harness:x", "provider:y", "pi")]
            rows.append({"name": "omp", "status": "AVAILABLE", "billing": "subscription", "models": [{"id": f"{b}/m", "billing": b, "status": "AVAILABLE"} for b in rng.sample(kinds, 2)]})
            billing = {r["name"]: r["billing"] for r in rows}
            for job, order in models._job_order({}, rows).items():
                paid = [(i.get("model") or "").startswith("paid") if i["backend"] == "omp" else billing.get(i["backend"]) == "paid" for i in order if i["backend"] != "none"]
                self.assertEqual(sorted(paid), paid, (job, order))
            self.assertEqual("codex-cli", models._job_order({"first": "codex-cli"}, [{**r, "status": "AVAILABLE"} for r in rows])["translate"][0]["backend"])
    def test_model_names_follow_what_exists(self):
        self.assertEqual("x/claude-opus-6-1", models._best(["x/gpt-6-mini", "x/claude-opus-5-6", "x/claude-opus-6-1", "x/claude-sonnet-7"]))
        self.assertEqual(["q-32b", "q:8b", "plain", "big-120b"], models._local_order(["plain", "big-120b", "q:8b", "bge-m3", "q-32b", "text-embed-1", "nemotron-3.5-decision"]))
        self.assertEqual("gemini-5-carbon-high", models._pick_agy_model("gemini-4-carbon-high", ["gemini-5-carbon-high", "gemini-4.5-hydrogen-high", "gemini-5-hydrogen-low"]))
class Calls(Pc):
    def ask(self, name, model=None, **listing): return models.run("translate", "hello", backend=name, model=model, settings=self.cfg, listing=listing or models.detect(settings=self.cfg), http_post=models._http_json)
    def test_locks_and_the_retired_version_net(self):
        for exe, text in (("claude", b'{"authMethod": "claude.ai"}'), ("codex", b"Logged in using ChatGPT")): self.install(exe), self.said.update({(exe, True): text})
        for name, model, flags in (("claude-cli", "claude-opus-5-6", ["--fallback-model", "opus"]), ("codex-cli", None, ["--disable", "shell_tool"]), ("codex-cli", None, ["--disable", "multi_agent"]), ("codex-cli", None, ["-c", 'web_search="disabled"'])):
            with self.subTest(flags=flags):
                self.assertTrue(self.ask(name, model)["ok"])
                argv = self.calls[-1][0]
                self.assertIn(flags, [argv[i:i + 2] for i in range(len(argv))])
        self.assertFalse({"--dangerously-skip-permissions", "--yolo", "--auto"} & {a for h in models.HARNESSES.values() for a in h.get("argv", ())})
    def test_paid_calls_are_counted_and_bounded(self):
        self.install("codex"), self.said.update({("codex", True): b"Logged in using an API key"}), put(self.cfg, '{"models": {"paid_calls_per_day": 2}}')
        with mock.patch.object(models, "PAID_CALLS", [0]):
            self.assertEqual([(True, None), (True, None), (False, "PAID_CALL_LIMIT")], [((r := self.ask("codex-cli"))["ok"], r["error"]) for _ in range(3)])
            self.assertEqual("含付費 API，本次 2 次。", modops_ready.ai_note(None))
        view = models.overview(self.cfg, test=True)
        self.assertEqual(("AI：自動（Codex（付費 API））；含付費 API，今天 2 次", ["PAID_CALL_LIMIT"]), (view["zh"], [p["name"] for p in view["problems"]]))  # a test never spends
        models._state(lambda d: d.update(paid={"2020-01-01": 99}))
        self.assertTrue(self.ask("codex-cli")["ok"])
    def test_an_ended_sign_in_is_told_until_it_is_solved_and_never_for_an_unused_program(self):
        lack = lambda text: (self.said.update({("claude", True): text}), models._state(lambda d: [v.__setitem__(2, 0) for v in d.get("signed", {}).values()]), self.rows()) and models.lacking()
        self.install("claude")
        self.assertEqual([[], [], [("Claude", "SIGNED_OUT")], [("Claude", "SIGNED_OUT")], []], [lack(t) for t in (b'{"loggedIn": false}', b'{"authMethod": "claude.ai"}', b'{"loggedIn": false}', b'{"loggedIn": false}', b'{"authMethod": "claude.ai"}')])
        models._rest("claude-cli", "SIGNED_OUT")  # the service refused the call although the program says it is signed in
        self.assertEqual([("Claude", "SIGNED_OUT")], lack(b'{"authMethod": "claude.ai"}'))
        put(self.home / ".claude/.credentials.json", "{}")  # a new sign-in counts at once
        self.assertEqual([], lack(b'{"authMethod": "claude.ai"}'))
    def test_an_empty_quota_is_remembered_then_tried_again(self):
        self.install("codex"), self.said.update({("codex", True): b"Logged in using ChatGPT", ("codex", False): {"status": "ERROR", "reason": "NONZERO_EXIT", "stdout": b"", "stderr": b"You've hit your usage limit."}})
        self.assertEqual("QUOTA_EXHAUSTED", self.ask("codex-cli")["status"])
        self.install("claude"), self.said.update({("claude", True): b'{"authMethod": "claude.ai"}'}), models._state(lambda d: d.pop("rest"))
        self.assertEqual("claude-cli", models.run("screen", "x", settings=self.cfg, listing={"jobs": {"screen": [{"backend": "codex-cli"}]}, "backends": [self.rows()["codex-cli"]]})["backend"])  # the next one answers
        (self.home / "bin/claude.exe").unlink()
        self.assertEqual(("UNAVAILABLE", ["codex-cli", "NONE"]), (self.rows()["codex-cli"]["status"], [p["name"] for p in models.overview(self.cfg)["problems"]]))
        self.said.pop(("codex", False))
        with mock.patch.object(models.time, "time", return_value=models.time.time() + 3700): self.assertEqual("AVAILABLE", self.rows()["codex-cli"]["status"])
        self.assertEqual(["codex-cli"], [r["name"] for r in models.overview(self.cfg, test=True)["ready"]])
    def test_a_local_model_goes_through_the_harness_else_straight_to_its_server(self):
        self.install("claude"), self.said.update({("claude", True): b'{"loggedIn": false}', ("claude", False): b'{"result": "{\\"ok\\": true}"}'})
        self.ports[1234] = {"data": [{"id": "org/m-7b"}], "choices": [{"message": {"content": '{"plain": true}'}}]}
        self.assertEqual({"ok": True}, self.ask("harness:claude-local", "lm-studio/org/m-7b")["answer"])
        argv, kw = self.calls[-1]
        self.assertEqual(("http://127.0.0.1:1234", True, []), (kw["environment"]["ANTHROPIC_BASE_URL"], "--model=org/m-7b" in argv, re.findall(r"\{[a-z_]+\}", " ".join([*argv, *kw["environment"].values()]))))
        self.said[("claude", False)] = {"status": "ERROR", "reason": "NONZERO_EXIT", "stdout": b"", "stderr": b"404"}
        res = self.ask("harness:claude-local", "lm-studio/org/m-7b")
        self.assertEqual(("provider:lm-studio", {"plain": True}), (res["backend"], res["answer"]))
class Window(Pc):
    def test_the_command_always_gives_one_json_object(self):
        def cli(*argv):
            with contextlib.redirect_stdout(io.StringIO()) as out: code = modops.main(["models", *argv, "--config", str(self.cfg)])
            return code, json.loads(out.getvalue())
        self.install("codex"), self.said.update({("codex", True): b"Logged in using ChatGPT"})
        self.assertEqual({"schema", "zh", "ready", "problems"}, set(cli("--json")[1]))
        self.assertEqual((0, "AI：優先 Codex，其餘自動（Codex）", "codex-cli"), ((got := cli("--use-backend", "codex-cli", "--json"))[0], got[1]["zh"], self.doc()["models"]["first"]))
        self.assertEqual((0, {}), (cli("--use-backend", "auto", "--json")[0], self.doc()["models"]))
        self.assertEqual(2, cli("--use-backend", "nobody", "--json")[0])
        with mock.patch.object(models, "detect", side_effect=OSError("x")): self.assertEqual((0, "AI：無法偵測"), ((bad := cli("--json"))[0], bad[1]["zh"]))
if __name__ == "__main__": unittest.main()
