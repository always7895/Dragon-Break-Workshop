"""zhtw-translate through the official Claude Code CLI on the owner's subscription, driven against a fake CLI that runs as
a real process: the owner's statement, remote consent, the model list, inherited overrides and the sign-in are checked
before any request; the stream is validated and the whole process tree is ended on a stop or timeout."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, modops, run

FAKE = r'''
import json, os, subprocess, sys, time
scenario = json.load(open(sys.argv[1], encoding="utf-8"))
args = sys.argv[2:]
with open(scenario["log"], "a+", encoding="utf-8") as fh:
    fh.seek(0)
    calls = sum(1 for line in fh if '"-p"' in line)
    rec = {"argv": args, "cwd": os.getcwd(), "env": sorted(k for k in os.environ if k.upper().startswith(("ANTHROPIC", "CLAUDE")))}
    if "-p" in args:
        rec["stdin"] = sys.stdin.buffer.read().decode("utf-8")
        rec["system"] = open(args[args.index("--system-prompt-file") + 1], encoding="utf-8").read()
    fh.write(json.dumps(rec) + "\n")
if args[:3] == ["auth", "status", "--json"]:
    # like CLI 2.1.283: without restricted and safe mode, a key in the user's settings replaces the subscription sign-in
    isolated = os.environ.get("CLAUDE_CODE_RESTRICTED") == "1" and os.environ.get("CLAUDE_CODE_SAFE_MODE") == "1"
    sys.stdout.write(json.dumps(scenario["auth"] if isolated else scenario["auth_user_settings"], indent=2))
    sys.stderr.write("signed in as owner@example.invalid\n")
    sys.exit(scenario.get("auth_exit", 0))
if scenario.get("grandchild"):
    g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open(scenario["grandchild"], "w").write(str(g.pid))
sys.stderr.write("account owner@example.invalid\n")
for line in scenario["calls"][min(calls, len(scenario["calls"]) - 1)]:  # UTF-8, as the CLI writes it
    sys.stdout.buffer.write(((line if isinstance(line, str) else json.dumps(line, ensure_ascii=False)) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()
time.sleep(scenario.get("sleep", 0))
sys.exit(scenario.get("exit", 0))
'''

HAIKU = "claude-haiku-4-5-20251001"
ENV = ["CLAUDE_CODE_DISABLE_FAST_MODE", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "CLAUDE_CODE_RESTRICTED", "CLAUDE_CODE_SAFE_MODE"]
AUTH = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "email": "owner@example.invalid",
        "orgId": "00000000-0000-0000-0000-000000000000", "orgName": "Example Org", "subscriptionType": "max"}
RULES = {"schema": "modops.rules.v1", "translation_mod": "CHT - Updated Mod Translations", "glossary": {}, "untranslatable": ["\\$\\w+"],
         "zhtw_terms": {}}
ARGV = ["-p", "--safe-mode", "--restricted", "--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*",
        "--disable-slash-commands", "--no-session-persistence", "--settings",
        '{"disableAllHooks":true,"enabledPlugins":{"agents-md@builtin":false}}', "--permission-mode", "dontAsk",
        "--permission-prompts", "none", "--system-prompt-file", "<system>", "--model", "haiku", "--output-format",
        "stream-json", "--verbose"]


def init(**over):
    return {"type": "system", "subtype": "init", "apiKeySource": "none", "tools": [], "mcp_servers": [], "plugins": [], "skills": [],
            "slash_commands": [], "agents": ["claude", "Explore", "general-purpose", "Plan"], "permissionMode": "dontAsk",
            "model": HAIKU, "session_id": "s"} | over


def assistant(text, model=HAIKU, blocks=None):
    return {"type": "assistant", "message": {"model": model, "content": blocks or [{"type": "text", "text": text}]}, "error": None}


def rate(overage=False, status="allowed"):
    info = {"status": status, "rateLimitType": "five_hour", "utilization": 0.1}
    if overage is not None:
        info["isUsingOverage"] = overage
    return {"type": "rate_limit_event", "rate_limit_info": info}


def result(text, **over):
    return {"type": "result", "subtype": "success", "is_error": False, "result": text, "num_turns": 1, "permission_denials": [],
            "total_cost_usd": 0.001, "modelUsage": {HAIKU: {"inputTokens": 400}},
            "usage": {"input_tokens": 400, "output_tokens": 20, "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
                      "speed": "standard"}} | over


def alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return f'"{pid}"' in out


@unittest.skipUnless(os.name == "nt", "the subscription translator runs on Windows only")
class ClaudeSubscriptionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / "rules.json").write_text(json.dumps(RULES), encoding="utf-8")
        (self.tmp / "fake_claude.py").write_text(FAKE, encoding="utf-8")
        file = "interface/translations/mod_english.txt"
        self.rows = [{"id": modops.queue_id(file, k), "file": file, "mod": "Overlay", "key": k, "source": s, "current": s}
                     for k, s in (("$A", "Take %d items"), ("$B", "Open"))]
        (self.tmp / "queue.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.rows), encoding="utf-8")
        self.config = self.tmp / "model.json"
        self.attest()
        self.scenario = {"log": str(self.tmp / "calls.jsonl"), "auth": AUTH, "calls": [self.ok(self.answers("拿取 %d 件物品", "開啟"))],
                         "auth_user_settings": AUTH | {"authMethod": "api_key", "subscriptionType": None}}
        self.policy_key = r"SOFTWARE\SkyrimModOpsTests" + "\\" + uuid.uuid4().hex
        clean = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC_", "MODOPS_LLM_", "CLAUDE"))}
        self.stack = contextlib.ExitStack()
        self.stack.enter_context(mock.patch.dict(os.environ, clean, clear=True))
        self.stack.enter_context(mock.patch.object(modops, "MODEL_CONFIG", self.config))
        self.stack.enter_context(mock.patch.object(modops, "claude_cli", lambda: [sys.executable, str(self.tmp / "fake_claude.py"),
                                                                                 str(self.tmp / "scenario.json")]))
        self.stack.enter_context(fake_tasklist(""))
        self.stack.enter_context(mock.patch.object(modops, "CLAUDE_POLICY_DIR", self.tmp / "ClaudeCode"))
        self.stack.enter_context(mock.patch.object(modops, "CLAUDE_POLICY_KEY", self.policy_key))

    def tearDown(self):
        self.stack.close()
        self._tmp.cleanup()

    def attest(self, **over):
        cfg = {"schema": "modops.model-choice.v1", "provider": "claude-subscription", "source": "Claude subscription (Claude Code)",
               "base_url": modops.CLAUDE_SUBSCRIPTION, "model": "haiku", "remote": True, "usage_credits_disabled_attested": True,
               "residual_risk_accepted": True, "attested_at": "2026-09-28T01:02:03Z"} | over
        self.config.write_text(json.dumps({k: v for k, v in cfg.items() if v is not None}), encoding="utf-8")

    def answers(self, *targets):
        return json.dumps([{"id": r["id"], "target": t} for r, t in zip(self.rows, targets)], ensure_ascii=False)

    def ok(self, text):
        return [init(), assistant(text), rate(), result(text)]

    def translate(self, *extra, model="haiku", remote=True):
        (self.tmp / "scenario.json").write_text(json.dumps(self.scenario, ensure_ascii=False), encoding="utf-8")
        report, out, err = self.tmp / "stage.json", io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(["--rules", str(self.tmp / "rules.json"), "--report", str(report), "zhtw-translate", "--in", str(self.tmp / "queue.jsonl"),
                        "--out", str(self.tmp / "translated.jsonl"), "--endpoint", modops.CLAUDE_SUBSCRIPTION, "--model", model,
                        *(["--allow-remote"] if remote else []), *extra])
        self.output = out.getvalue() + err.getvalue() + report.read_text(encoding="utf-8")
        self.assertNotIn("owner@example.invalid", self.output)
        self.assertNotIn("Example Org", self.output)
        stage = json.loads(report.read_text(encoding="utf-8"))
        codes = [f["code"] for f in stage["findings"] + stage["human_actions"]]
        return code, (codes[0] if codes else None)

    def calls(self):
        log = self.tmp / "calls.jsonl"
        return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []

    def requests(self):
        return [c for c in self.calls() if "-p" in c["argv"]]

    def test_translates_through_the_locked_down_cli(self):
        code, _ = self.translate()
        self.assertEqual(code, 0)
        done = [json.loads(l) for l in (self.tmp / "translated.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["key"], r["target"]) for r in done], [("$A", "拿取 %d 件物品"), ("$B", "開啟")])
        auth, req = self.calls()
        self.assertEqual(auth["argv"], ["auth", "status", "--json"])
        self.assertEqual(auth["env"], ENV)  # the same isolation as the request: user settings cannot swap the sign-in
        argv = list(req["argv"])
        argv[argv.index("--system-prompt-file") + 1] = "<system>"
        self.assertEqual(argv, ARGV)
        self.assertNotIn("--bare", req["argv"])
        self.assertEqual(req["env"], ENV)
        for call in (auth, req):  # an empty folder of its own, gone afterwards
            self.assertTrue(Path(call["cwd"]).name.startswith("modops-claude-"))
            self.assertFalse(Path(call["cwd"]).exists())
        self.assertTrue(req["system"].startswith(modops.LLM_SYSTEM))
        self.assertEqual([p["id"] for p in json.loads(req["stdin"])], [r["id"] for r in self.rows])
        self.assertIn("subscription plan usage", self.output)

    def test_the_validator_still_decides(self):
        self.scenario["calls"] = [self.ok(self.answers("拿取物品", "開啟")),
                                  self.ok(json.dumps([{"id": self.rows[0]["id"], "target": "拿取 %d 件物品"}], ensure_ascii=False))]
        self.assertEqual(self.translate()[0], 0)
        self.assertIn("PLACEHOLDER", self.requests()[1]["stdin"])
        self.scenario["calls"] = [self.ok(self.answers("拿取物品", "開啟"))]
        (self.tmp / "calls.jsonl").unlink()
        self.assertEqual(self.translate()[0], 3)
        left = [json.loads(l) for l in (self.tmp / "translated.remaining.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["key"] for r in left], ["$A"])

    def test_no_request_without_the_owner_statement(self):
        for over in ({"usage_credits_disabled_attested": False}, {"residual_risk_accepted": None}, {"attested_at": ""},
                     {"usage_credits_disabled_attested": "true"}, {"api_key_dpapi": "AAAA"}, {"provider": "Anthropic"},
                     {"base_url": "https://api.anthropic.com/v1"}):
            with self.subTest(over=over):
                self.attest(**over)
                self.assertEqual(self.translate(), (3, "CLAUDE_NOT_ATTESTED"))
        self.config.unlink()
        self.assertEqual(self.translate(), (3, "CLAUDE_NOT_ATTESTED"))
        self.assertEqual(self.calls(), [])

    def test_only_the_listed_models(self):
        for model in ("fable", "opus", "best", "default", "sonnet[1m]", "claude-fable-5-1", "claude-opus-5-5", "opusplan"):
            with self.subTest(model=model):
                self.assertEqual(self.translate(model=model), (1, "CLAUDE_MODEL_NOT_ALLOWED"))
        self.assertEqual(self.calls(), [])

    def test_remote_consent_is_still_required(self):
        self.assertEqual(self.translate(remote=False), (1, "ENDPOINT_NOT_LOCAL"))
        for remote in ("false", "true", 1, None, False):  # through the loader run() uses; only a literal true is consent
            with self.subTest(remote=remote), mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}):
                self.attest(remote=remote)
                self.assertEqual(self.translate(remote=False), (1, "ENDPOINT_NOT_LOCAL"))
        self.assertEqual(self.calls(), [])
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}):
            self.attest(remote=True)
            self.assertEqual(self.translate(remote=False)[0], 0)

    def test_a_managed_policy_stops_before_any_start(self):
        import winreg
        policy = self.tmp / "ClaudeCode"
        for name in ("managed-settings.json", "managed-settings.d", "managed-mcp.json"):
            with self.subTest(name=name):
                policy.mkdir(exist_ok=True)
                (policy / name).mkdir() if name.endswith(".d") else (policy / name).write_text("{}", encoding="utf-8")
                self.assertEqual(self.translate(), (1, "CLAUDE_MANAGED_POLICY"))
                shutil.rmtree(policy)
        winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.policy_key))
        try:
            self.assertEqual(self.translate(), (1, "CLAUDE_MANAGED_POLICY"))
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.policy_key)
        with mock.patch.object(modops, "CLAUDE_POLICY_DIR", self.tmp / "a<b"):  # a place that cannot be checked
            self.assertEqual(self.translate(), (1, "CLAUDE_MANAGED_POLICY"))
            self.assertIn("unreadable", self.output)
        with mock.patch("winreg.OpenKey", side_effect=PermissionError(5, "Access is denied")):
            self.assertEqual(self.translate(), (1, "CLAUDE_MANAGED_POLICY"))
            self.assertIn("unreadable", self.output)
        self.assertEqual(self.calls(), [])

    def test_inherited_api_or_provider_overrides_are_refused(self):
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_DEFAULT_HAIKU_MODEL", "CLAUDE_CODE_USE_BEDROCK",
                     "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_OAUTH_TOKEN", "MODOPS_LLM_API_KEY"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "secret-value-123"}):
                self.assertEqual(self.translate(), (1, "CLAUDE_ENV_OVERRIDE"))
                self.assertNotIn("secret-value-123", self.output)
        self.assertEqual(self.calls(), [])
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_AGENT_SDK_VERSION": "1"}):
            self.assertEqual(self.translate()[0], 0)  # Claude Code's own session variables are dropped, not refused
        self.assertEqual(self.requests()[0]["env"], ENV)

    def test_claude_code_session_variables_are_dropped_config_dir_kept(self):
        inherited = {"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_SESSION_ID": "x", "CLAUDE_EFFORT": "max",
                     "CLAUDE_PID": "123", "CLAUDE_FUTURE_SETTING": "1", "CLAUDE_CONFIG_DIR": str(self.tmp / "cfg")}
        with mock.patch.dict(os.environ, inherited):
            self.assertEqual(self.translate()[0], 0)  # session variables are dropped, not refused
        auth, req = self.calls()
        self.assertEqual(auth["env"], sorted(ENV + ["CLAUDE_CONFIG_DIR"]))  # only the sign-in location passes through
        self.assertEqual(req["env"], sorted(ENV + ["CLAUDE_CONFIG_DIR"]))

    def test_only_a_claude_ai_subscription_sign_in(self):
        for over, expected in (({"loggedIn": False}, (3, "CLAUDE_NOT_SIGNED_IN")), ({"loggedIn": "true"}, (3, "CLAUDE_NOT_SIGNED_IN")),
                               ({"authMethod": "console"}, (1, "CLAUDE_NOT_SUBSCRIPTION")),
                               ({"authMethod": "apiKeyHelper"}, (1, "CLAUDE_NOT_SUBSCRIPTION")),
                               ({"apiProvider": "bedrock"}, (1, "CLAUDE_NOT_SUBSCRIPTION")),
                               ({"subscriptionType": "enterprise"}, (1, "CLAUDE_NOT_SUBSCRIPTION")),
                               ({"subscriptionType": None}, (1, "CLAUDE_NOT_SUBSCRIPTION"))):
            with self.subTest(over=over):
                self.scenario["auth"] = AUTH | over
                self.assertEqual(self.translate(), expected)
        self.scenario |= {"auth": AUTH, "auth_exit": 1}  # valid fields but an unsuccessful exit
        self.assertEqual(self.translate(), (3, "CLAUDE_NOT_SIGNED_IN"))
        self.scenario.pop("auth_exit")
        self.scenario["auth"] = "not an object"
        self.assertEqual(self.translate(), (3, "CLAUDE_NOT_SIGNED_IN"))
        self.assertEqual(self.requests(), [])

    def test_a_session_that_is_not_locked_down_is_stopped(self):
        for over in ({"tools": ["Bash"]}, {"mcp_servers": [{"name": "x"}]}, {"plugins": [{"name": "agents-md"}]}, {"skills": ["s"]},
                     {"slash_commands": ["x"]}, {"apiKeySource": "ANTHROPIC_API_KEY"}, {"permissionMode": "bypassPermissions"},
                     {"fast_mode_state": "on"}, {"tools": None}):
            with self.subTest(over=over):
                self.scenario["calls"] = [[init(**over), assistant("[]"), rate(), result("[]")]]
                self.assertEqual(self.translate(), (1, "CLAUDE_UNSAFE_SESSION"))
        for model in ("claude-fable-5-1", "claude-opus-5-5", "claude-sonnet-5", HAIKU + "[1m]"):
            with self.subTest(model=model):
                self.scenario["calls"] = [[init(model=model), assistant("[]"), rate(), result("[]")]]
                self.assertEqual(self.translate(), (1, "CLAUDE_MODEL_MISMATCH"))
        self.scenario["calls"] = [[assistant("[]"), init(), rate(), result("[]")]]
        self.assertEqual(self.translate(), (1, "CLAUDE_OUTPUT_INVALID"))
        self.assertFalse((self.tmp / "translated.jsonl").exists())

    def test_hooks_and_unknown_system_events_are_stopped(self):
        text = self.answers("拿取 %d 件物品", "開啟")
        hook = {"type": "system", "subtype": "hook_started", "hook_event": "SessionStart"}
        for events, expected in (([hook, init()], "CLAUDE_UNSAFE_SESSION"),
                                 ([init(), hook, assistant(text), rate(), result(text)], "CLAUDE_UNSAFE_SESSION"),
                                 ([init(), hook | {"subtype": "hook_response"}, assistant(text), rate(), result(text)], "CLAUDE_UNSAFE_SESSION"),
                                 ([init(), {"type": "system", "subtype": "status"}, assistant(text), rate(), result(text)], "CLAUDE_OUTPUT_INVALID"),
                                 ([init(), {"type": "system"}, assistant(text), rate(), result(text)], "CLAUDE_OUTPUT_INVALID"),
                                 ([init(), {"type": "system", "subtype": "commands_changed", "commands": [{"name": "x"}]}], "CLAUDE_OUTPUT_INVALID")):
            with self.subTest(events=events[:2]):
                self.scenario["calls"] = [events]
                self.assertEqual(self.translate(), (1, expected))
        known = [{"type": "system", "subtype": s} for s in ("thinking_tokens", "api_retry")]
        self.scenario["calls"] = [[init(), {"type": "system", "subtype": "commands_changed", "commands": []}, *known, assistant(text), rate(),
                                   result(text)]]
        self.assertEqual(self.translate()[0], 0)

    def test_tool_use_or_extra_turns_are_stopped(self):
        text = self.answers("拿取 %d 件物品", "開啟")
        for events, expected in (
                ([init(), assistant("", blocks=[{"type": "tool_use", "name": "Bash", "input": {}}])], "CLAUDE_TOOL_USE"),
                ([init(), assistant("", blocks=[{"type": "server_tool_use", "name": "web_search"}])], "CLAUDE_TOOL_USE"),
                ([init(), {"type": "user", "message": {"content": [{"type": "tool_result"}]}}], "CLAUDE_OUTPUT_INVALID"),
                ([init(), assistant(text), rate(), result(text, num_turns=2)], "CLAUDE_TOOL_USE"),
                ([init(), assistant(text), rate(), result(text, permission_denials=[{"tool_name": "Bash"}])], "CLAUDE_TOOL_USE"),
                ([init(), assistant(text), rate(), result(text, modelUsage={"claude-fable-5-1": {}})], "CLAUDE_MODEL_MISMATCH"),
                ([init(), assistant(text, model="claude-fable-5-1")], "CLAUDE_MODEL_MISMATCH"),
                ([init(), assistant(text), rate(), result(text, is_error=True)], "CLAUDE_REQUEST_FAILED"),
                ([init(), "this is not json"], "CLAUDE_OUTPUT_INVALID"),
                ([init(), {"type": "stream_event"}], "CLAUDE_OUTPUT_INVALID")):
            with self.subTest(expected=expected, events=events[-1]):
                self.scenario["calls"] = [events]
                (self.tmp / "calls.jsonl").unlink(missing_ok=True)
                self.assertEqual(self.translate(), (1, expected))
                self.assertEqual(len(self.requests()), 1)  # no retry, no fallback

    def test_usage_credits_or_a_limit_stop_the_run(self):
        text = self.answers("拿取 %d 件物品", "開啟")
        for events, expected in (([init(), assistant(text), rate(overage=True), result(text)], (3, "CLAUDE_USAGE_CREDITS")),
                                 ([init(), assistant(text), rate(overage=None), result(text)], (3, "CLAUDE_USAGE_CREDITS")),
                                 ([init(), assistant(text), result(text)], (3, "CLAUDE_USAGE_CREDITS")),
                                 ([init(), assistant(text), rate(status="rejected"), result(text)], (4, "CLAUDE_LIMIT_REACHED"))):
            with self.subTest(expected=expected):
                self.scenario["calls"] = [events]
                (self.tmp / "calls.jsonl").unlink(missing_ok=True)
                self.assertEqual(self.translate(), expected)
                self.assertEqual(len(self.requests()), 1)
                self.assertFalse((self.tmp / "translated.jsonl").exists())

    def test_a_timeout_ends_the_whole_tree(self):
        self.scenario |= {"calls": [[init()]], "sleep": 120, "grandchild": str(self.tmp / "grandchild.pid")}
        started = time.monotonic()
        self.assertEqual(self.translate("--timeout", "5"), (1, "CLAUDE_TIMEOUT"))
        self.assertLess(time.monotonic() - started, 60)
        self.assertFalse(alive(int((self.tmp / "grandchild.pid").read_text())))

    def test_a_descendant_left_behind_is_ended(self):
        self.scenario |= {"calls": [[]], "grandchild": str(self.tmp / "grandchild.pid")}
        self.assertEqual(self.translate(), (1, "CLAUDE_REQUEST_FAILED"))
        self.assertFalse(alive(int((self.tmp / "grandchild.pid").read_text())))

    def test_the_launcher_choice_selects_it_without_a_request(self):
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}):
            modops.apply_model_config(self.config)
            self.assertEqual((os.environ["MODOPS_LLM_BASE_URL"], os.environ["MODOPS_LLM_MODEL"], os.environ["MODOPS_LLM_ALLOW_REMOTE"]),
                             (modops.CLAUDE_SUBSCRIPTION, "haiku", "1"))
            self.assertNotIn("MODOPS_LLM_API_KEY", os.environ)
            self.assertEqual(modops.llm_state(), "subscription")
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
