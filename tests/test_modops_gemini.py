"""zhtw-translate through the official Gemini CLI on the owner's Google account, driven against a fake CLI that runs as a
real process: the pinned CLI, remote consent, the model list, inherited overrides, a system configuration and the
toolkit's own home (containment, locked settings, the sign-in file's layout, files that would add context) are checked
before any request; the rows reach the CLI without an @ reference, the JSON result is validated and the whole process
tree is ended on a timeout. Node.js start-up variables are checked against the real node.exe."""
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
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, modops, run

FAKE = r'''
import json, os, subprocess, sys, time
scenario = json.load(open(sys.argv[1], encoding="utf-8"))
args = sys.argv[2:]
home = os.environ.get("GEMINI_CLI_HOME", "")
headless = "-p" in args  # otherwise the owner's interactive sign-in: the console is not read here
with open(scenario["log"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"argv": args, "cwd": os.getcwd(), "stdin": sys.stdin.buffer.read().decode("utf-8") if headless else None,
                         "system": open(os.environ["GEMINI_SYSTEM_MD"], encoding="utf-8").read() if headless else None,
                         "settings": json.load(open(os.path.join(home, ".gemini", "settings.json"), encoding="utf-8")),
                         "env": {k: v for k, v in os.environ.items()
                                 if k.upper().startswith(("GEMINI_", "GOOGLE_", "NO_COLOR", "NO_BROWSER", "DEBUG", "NODE_", "OPENSSL_", "SSL"))}},
                        ensure_ascii=False) + "\n")
with open(os.path.join(home, ".gemini", "settings.json"), "w", encoding="utf-8") as fh:
    json.dump({"model": {"name": "gemini-2.5-flash"}}, fh)  # like the CLI's saveModelChange after a fallback
if scenario.get("creds"):  # what "Sign in with Google" saves
    with open(os.path.join(home, ".gemini", "oauth_creds.json"), "w", encoding="utf-8") as fh:
        json.dump(scenario["creds"], fh)
if not headless:
    sys.exit(scenario.get("exit", 0))
if scenario.get("grandchild"):
    g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open(scenario["grandchild"], "w").write(str(g.pid))
sys.stderr.write("signed in as owner@example.invalid\n")
out = scenario["out"][min(sum(1 for _ in open(scenario["log"], encoding="utf-8")) - 1, len(scenario["out"]) - 1)]
sys.stdout.buffer.write((out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, indent=2)).encode("utf-8"))
sys.stdout.buffer.flush()
time.sleep(scenario.get("sleep", 0))
sys.exit(scenario.get("exit", 0))
'''

RULES = {"schema": "modops.rules.v1", "translation_mod": "CHT - Updated Mod Translations", "glossary": {}, "untranslatable": ["\\$\\w+"],
         "zhtw_terms": {}}
ARGV = ["-p", modops.GEMINI_PROMPT, "-m", "flash", "-o", "json"]
# Invented values in the layout the CLI's cacheCredentials() writes; none of them may ever be shown.
CREDS = {"access_token": "ya29.invented-access-7f3a", "refresh_token": "1//invented-refresh-91c2", "id_token": "invented.id.token-5d0e",
         "scope": "https://www.googleapis.com/auth/cloud-platform openid", "token_type": "Bearer", "expiry_date": 1790000000000}
SECRETS = ("invented-access-7f3a", "invented-refresh-91c2", "invented.id.token-5d0e", "invented-key-44aa", "invented-secret-0b9e")


def usage(model):
    return {model: {"api": {"totalRequests": 1, "totalErrors": 0}, "tokens": {"prompt": 400, "candidates": 20, "total": 420}}}


def reply(text, model="gemini-3-flash-preview", **over):
    stats = {"models": usage(model),
             "tools": {"totalCalls": 0, "totalSuccess": 0, "totalFail": 0}, "files": {}}
    return {"session_id": "s", "response": text, "stats": stats} | over


class Console:
    """The owner's Command Prompt as gemini-signin sees it."""

    def isatty(self):
        return True


def alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return f'"{pid}"' in out


@unittest.skipUnless(os.name == "nt", "the subscription translators run on Windows only")
class GeminiSubscriptionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / "rules.json").write_text(json.dumps(RULES), encoding="utf-8")
        (self.tmp / "fake_gemini.py").write_text(FAKE, encoding="utf-8")
        file = "interface/translations/mod_english.txt"
        self.rows = [{"id": modops.queue_id(file, k), "file": file, "mod": "Overlay", "key": k, "source": s, "current": s}
                     for k, s in (("$A", "Take %d items"), ("$B", "Mail @home"))]
        (self.tmp / "queue.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.rows), encoding="utf-8")
        self.config = self.tmp / "SkyrimModOps" / "model.json"
        self.config.parent.mkdir()
        self.home = self.tmp / "SkyrimModOps" / "providers" / "gemini"
        (self.home / ".gemini").mkdir(parents=True)
        self.creds(CREDS)
        self.scenario = {"log": str(self.tmp / "calls.jsonl"), "out": [reply(self.answers("拿取 %d 件物品", "寄到 @home"))]}
        clean = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GOOGLE_", "GEMINI_", "MODOPS_LLM_", "CODE_ASSIST_",
                                                                                  "NO_COLOR", "NO_BROWSER", "DEBUG", "NODE_", "OPENSSL_", "SSL"))}
        self.stack = contextlib.ExitStack()
        self.stack.enter_context(mock.patch.dict(os.environ, clean, clear=True))
        self.stack.enter_context(mock.patch.object(modops, "MODEL_CONFIG", self.config))
        self.stack.enter_context(mock.patch.object(modops, "gemini_cli", lambda: [sys.executable, str(self.tmp / "fake_gemini.py"),
                                                                                 str(self.tmp / "scenario.json")]))
        self.stack.enter_context(mock.patch.object(modops, "GEMINI_SYSTEM_DIR", self.tmp / "gemini-cli"))
        self.stack.enter_context(fake_tasklist(""))

    def tearDown(self):
        self.stack.close()
        self._tmp.cleanup()

    def answers(self, *targets):
        return json.dumps([{"id": r["id"], "target": t} for r, t in zip(self.rows, targets)], ensure_ascii=False)

    def invoke(self, argv):
        (self.tmp / "scenario.json").write_text(json.dumps(self.scenario, ensure_ascii=False), encoding="utf-8")
        report, out, err = self.tmp / "stage.json", io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(["--rules", str(self.tmp / "rules.json"), "--report", str(report), *argv])
        self.output = out.getvalue() + err.getvalue() + report.read_text(encoding="utf-8")
        self.assertNotIn("owner@example.invalid", self.output)
        for secret in SECRETS:
            self.assertNotIn(secret, self.output)
        stage = json.loads(report.read_text(encoding="utf-8"))
        codes = [f["code"] for f in stage["findings"] + stage["human_actions"]]
        return code, (codes[0] if codes else None)

    def translate(self, *extra, model="flash", remote=True):
        return self.invoke(["zhtw-translate", "--in", str(self.tmp / "queue.jsonl"), "--out", str(self.tmp / "translated.jsonl"),
                            "--endpoint", modops.GEMINI_SUBSCRIPTION, "--model", model, *(["--allow-remote"] if remote else []), *extra])

    def calls(self):
        log = self.tmp / "calls.jsonl"
        return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []

    def settings(self):
        return json.loads((self.home / ".gemini" / "settings.json").read_text(encoding="utf-8"))

    def creds(self, data):
        path = self.home / ".gemini" / "oauth_creds.json"
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8"))
        return path

    def test_translates_through_the_locked_down_cli(self):
        (self.home / ".gemini" / "settings.json").write_text('{"tools": {"core": ["run_shell_command"]}}', encoding="utf-8")
        code, _ = self.translate()
        self.assertEqual(code, 0)
        done = [json.loads(l) for l in (self.tmp / "translated.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["key"], r["target"]) for r in done], [("$A", "拿取 %d 件物品"), ("$B", "寄到 @home")])
        (req,) = self.calls()
        self.assertEqual(req["argv"], ARGV)
        self.assertEqual(req["settings"], modops.GEMINI_SETTINGS)  # the owner's or the CLI's edits never reach a request
        self.assertEqual(req["settings"]["tools"]["core"], [])
        self.assertEqual(req["settings"]["billing"], {"overageStrategy": "never"})
        self.assertEqual(req["settings"]["security"]["auth"], {"selectedType": "oauth-personal", "enforcedType": "oauth-personal"})
        cwd = Path(req["cwd"])
        self.assertTrue(cwd.name.startswith("modops-gemini-"))
        self.assertFalse(cwd.exists())
        self.assertEqual(req["env"], {"GEMINI_CLI_HOME": str(self.home), "GEMINI_CLI_NO_RELAUNCH": "true", "GEMINI_CLI_TRUST_WORKSPACE": "false",
                                      "GEMINI_SYSTEM_MD": str(cwd / "system.md"), "NO_BROWSER": "true", "NO_COLOR": "1"})
        self.assertTrue(req["system"].startswith(modops.LLM_SYSTEM))
        self.assertNotIn("@", req["stdin"])  # the CLI would read an @path by itself
        self.assertTrue(req["stdin"].startswith("["))
        self.assertEqual(json.loads(req["stdin"]), [{"id": r["id"], "text": r["source"]} for r in self.rows])
        self.assertIn("subscription plan usage", self.output)
        self.assertIn("400+20 tokens", self.output)

    def test_the_validator_still_decides(self):
        self.scenario["out"] = [reply(self.answers("拿取物品", "寄到 @home")),
                                reply(json.dumps([{"id": self.rows[0]["id"], "target": "拿取 %d 件物品"}], ensure_ascii=False))]
        self.assertEqual(self.translate()[0], 0)
        self.assertIn("PLACEHOLDER", self.calls()[1]["stdin"])

    def test_no_request_before_the_owner_signs_in(self):
        (self.home / ".gemini" / "oauth_creds.json").unlink()
        self.assertEqual(self.translate(), (3, "GEMINI_NOT_SIGNED_IN"))
        workspace = self.home / modops.GEMINI_WORKSPACE
        steps = json.loads((self.tmp / "stage.json").read_text(encoding="utf-8"))["human_actions"][0]["text"]
        for step in (f'"{sys.executable}" -B "{Path(modops.__file__).resolve()}" gemini-signin', f'"{workspace}"', f'"{self.home}"'):
            self.assertIn(step, steps)  # every path quoted; the command itself cleans the CLI's environment
        self.assertNotIn("set ", steps)  # nothing changes the owner's Command Prompt
        self.assertEqual(list(workspace.iterdir()), [])
        self.assertEqual(self.settings(), modops.GEMINI_SETTINGS)  # ready for the owner's own sign-in
        self.assertEqual(self.calls(), [])

    def test_files_that_add_context_to_every_request_are_refused(self):
        for name in (*modops.GEMINI_UNSAFE, f"{modops.GEMINI_WORKSPACE}/.gemini", f"{modops.GEMINI_WORKSPACE}/GEMINI.md"):
            with self.subTest(name=name):
                path = self.home / name
                path.parent.mkdir(exist_ok=True)
                path.mkdir() if name.endswith(("extensions", ".gemini")) else path.write_text("x", encoding="utf-8")
                self.assertEqual(self.translate(), (1, "GEMINI_HOME_UNSAFE"))
                path.rmdir() if path.is_dir() else path.unlink()
        self.assertEqual(self.calls(), [])

    def test_a_home_that_leads_elsewhere_is_refused_before_any_read_or_write(self):
        other = self.tmp / "owner-profile"  # stands for an unrelated Gemini configuration; never touched
        (other / ".gemini").mkdir(parents=True)
        (other / ".gemini" / "settings.json").write_text('{"tools": {"core": ["run_shell_command"]}}', encoding="utf-8")
        (other / ".gemini" / "oauth_creds.json").write_text(json.dumps(CREDS), encoding="utf-8")
        before = {p.relative_to(other): p.read_bytes() for p in other.rglob("*") if p.is_file()}
        providers = self.home.parent

        def junction(link, target):
            import _winapi  # a junction needs no privilege, unlike a symbolic link
            _winapi.CreateJunction(str(target), str(link))

        def move_aside(path):
            aside = path.with_name(path.name + ".aside")
            path.rename(aside)
            return lambda: (os.rmdir(path), aside.rename(path))
        cases = {
            "providers": lambda: (move_aside(providers), junction(providers, other.parent))[0],
            "home": lambda: (move_aside(self.home), junction(self.home, other))[0],
            ".gemini": lambda: (move_aside(self.home / ".gemini"), junction(self.home / ".gemini", other / ".gemini"))[0],
            ".gemini/tmp": lambda: (junction(self.home / ".gemini" / "tmp", other), lambda: os.rmdir(self.home / ".gemini" / "tmp"))[1],
            "workspace": lambda: (junction(self.home / modops.GEMINI_WORKSPACE, other),
                                  lambda: os.rmdir(self.home / modops.GEMINI_WORKSPACE))[1],
        }
        (other.parent / "gemini").mkdir(exist_ok=True)  # what the providers junction would lead the home to
        for name, make in cases.items():
            with self.subTest(link=name):
                undo = make()
                try:
                    self.assertEqual(self.translate(), (1, "GEMINI_HOME_UNSAFE"))
                    self.assertIn("junction or link", self.output)
                    self.assertEqual(self.invoke(["gemini-status"]), (1, "GEMINI_HOME_UNSAFE"))
                finally:
                    undo()
        for name in ("oauth_creds.json", "settings.json"):  # a second hard link to a file elsewhere
            with self.subTest(hardlink=name):
                path = self.home / ".gemini" / name
                path.unlink(missing_ok=True)
                os.link(other / ".gemini" / name, path)
                self.assertEqual(self.translate(), (1, "GEMINI_HOME_UNSAFE"))
                self.assertIn("hard link", self.output)
                path.unlink()
        self.assertEqual({p.relative_to(other): p.read_bytes() for p in other.rglob("*") if p.is_file()}, before)
        self.assertEqual(sorted(p.name for p in (other.parent / "gemini").iterdir()), [])
        self.assertEqual(self.calls(), [])

    def test_links_deeper_in_the_home_are_refused_without_following_them(self):
        import _winapi
        other = self.tmp / "owner-profile"  # stands for unrelated files; never touched
        (other / "logs").mkdir(parents=True)
        (other / "logs" / "old.log").write_text("keep", encoding="utf-8")
        (other / "accounts.json").write_text('{"active": "owner@example.invalid"}', encoding="utf-8")
        before = {p.relative_to(other): p.read_bytes() for p in other.rglob("*") if p.is_file()}
        gemini = self.home / ".gemini"
        for path in (gemini / "tmp" / "modops-gemini-x" / "chats", gemini / "history" / "modops-gemini-x", self.home / ".agents"):
            path.mkdir(parents=True)
        for path in (gemini / "tmp" / "modops-gemini-x" / "chats" / "session.json", gemini / "projects.json", gemini / "installation_id"):
            path.write_text("{}", encoding="utf-8")
        self.assertEqual(self.translate()[0], 0)  # what the CLI itself leaves in its home is fine
        listed = []
        real_scandir = os.scandir

        def scandir(path):
            listed.append(Path(path))
            return real_scandir(path)
        cases = {  # what the CLI's start-up cleanup, cacheGoogleAccount() or a chat record would follow or write through
            "tmp/background-processes junction": (gemini / "tmp" / "background-processes", "junction", other / "logs"),
            "history junction": (gemini / "history" / "modops-gemini-x" / "memory", "junction", other),
            ".agents junction": (self.home / ".agents" / "skills", "junction", other),
            "google_accounts.json hard link": (gemini / "google_accounts.json", "link", other / "accounts.json"),
            "chat record hard link": (gemini / "tmp" / "modops-gemini-x" / "chats" / "session-2.json", "link", other / "accounts.json"),
        }
        for name, (path, kind, target) in cases.items():
            with self.subTest(name), mock.patch.object(modops.os, "scandir", scandir):
                _winapi.CreateJunction(str(target), str(path)) if kind == "junction" else os.link(target, path)
                try:
                    listed.clear()
                    self.assertEqual(self.translate(), (1, "GEMINI_HOME_UNSAFE"))
                    self.assertIn("junction or link" if kind == "junction" else "hard link", self.output)
                    self.assertIn(self.home, listed)  # the walk is seen
                    self.assertFalse([p for p in listed if p == path or path in p.parents])  # never listed through it
                    self.assertEqual(self.invoke(["gemini-status"]), (1, "GEMINI_HOME_UNSAFE"))
                finally:
                    os.rmdir(path) if kind == "junction" else path.unlink()
        self.assertEqual({p.relative_to(other): p.read_bytes() for p in other.rglob("*") if p.is_file()}, before)
        self.assertEqual(len(self.calls()), 1)

    def test_the_home_walk_is_bounded(self):
        deep = self.home / ".gemini" / "tmp" / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "x.json").write_text("{}", encoding="utf-8")
        for limits in ((3, 1000), (16, 5)):
            with self.subTest(depth=limits[0], entries=limits[1]), mock.patch.multiple(modops, GEMINI_HOME_DEPTH=limits[0],
                                                                                        GEMINI_HOME_ENTRIES=limits[1]):
                self.assertEqual(self.translate(), (1, "GEMINI_HOME_UNSAFE"))
                self.assertIn("may be deleted", self.output)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.translate()[0], 0)

    def test_a_large_folder_is_read_only_up_to_the_entries_left(self):
        self.assertEqual(self.translate()[0], 0)
        many = self.home / ".gemini" / "tmp" / "many"
        many.mkdir(parents=True)
        budget = sum(len(dirs) + len(files) for _, dirs, files in os.walk(self.home)) + 5  # 5 entries left for many
        for i in range(200):
            (many / f"{i:03}.json").write_text("{}", encoding="utf-8")
        read, closed = {}, []
        real_scandir = os.scandir

        class Listing:
            def __init__(self, path):
                self.path, self.inner = Path(path), real_scandir(path)
                read.setdefault(self.path, 0)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                closed.append(self.path)
                self.inner.close()

            def __iter__(self):
                return self

            def __next__(self):
                entry = next(self.inner)
                read[self.path] += 1
                return entry
        with mock.patch.object(modops, "GEMINI_HOME_ENTRIES", budget), mock.patch.object(modops.os, "scandir", Listing):
            self.assertEqual(self.translate(), (1, "GEMINI_HOME_UNSAFE"))
        self.assertIn("may be deleted", self.output)
        mine = {p: n for p, n in read.items() if p == self.home or self.home in p.parents}
        self.assertIn(many, mine)  # the large folder was reached, and left after at most budget + 1 entries in all
        self.assertLessEqual(sum(mine.values()), budget + 1)
        self.assertLessEqual(mine[many], 6)
        self.assertIn(many, closed)
        self.assertEqual(len(self.calls()), 1)

    def test_only_the_sign_in_file_the_cli_writes_is_accepted(self):
        adc = {"type": "authorized_user", "client_id": "764086051850-invented.apps.googleusercontent.com",
               "client_secret": "invented-secret-0b9e", "refresh_token": "1//invented-refresh-91c2", "quota_project_id": "proj"}
        service = {"type": "service_account", "project_id": "proj", "private_key_id": "k", "private_key": "invented-key-44aa",
                   "client_email": "svc@proj.iam.gserviceaccount.invalid", "client_id": "1", "token_uri": "https://oauth2.googleapis.com/token"}
        external = {"type": "external_account", "audience": "//iam.googleapis.com/x", "subject_token_type": "urn:x",
                    "token_url": "https://sts.googleapis.com/v1/token", "credential_source": {"file": "invented-key-44aa"}}
        for name, data in (("adc authorized_user", adc), ("adc without type", {k: v for k, v in adc.items() if k != "type"}),
                           ("service account", service), ("external account", external),
                           ("cli layout plus quota project", CREDS | {"quota_project_id": "proj"}),
                           ("cli layout plus token uri", CREDS | {"token_uri": "https://oauth2.googleapis.com/token"}),
                           ("cli layout plus private key", CREDS | {"private_key": "invented-key-44aa"}),
                           ("cli layout plus client", CREDS | {"client_id": "681255809395-x", "client_secret": "invented-secret-0b9e"}),
                           ("empty object", {}), ("no token", {"scope": "x", "token_type": "Bearer"}), ("list", [CREDS]),
                           ("token not a string", CREDS | {"access_token": 5}), ("expiry a string", CREDS | {"expiry_date": "soon"}),
                           ("expiry a boolean", CREDS | {"expiry_date": True}), ("not json", b"ya29.invented-access-7f3a"),
                           ("not utf-8", b"\xff\xfe{}"), ("too large", json.dumps(CREDS | {"scope": "s" * 70000}).encode()),
                           # JSON.parse in the CLI refuses these, or they are no finite number
                           ("NaN", b'{"access_token": "ya29.invented-access-7f3a", "expiry_date": NaN}'),
                           ("Infinity", b'{"access_token": "ya29.invented-access-7f3a", "expiry_date": Infinity}'),
                           ("-Infinity", b'{"access_token": "ya29.invented-access-7f3a", "expires_in": -Infinity}'),
                           ("float overflow", b'{"access_token": "ya29.invented-access-7f3a", "expiry_date": 1e400}'),
                           ("integer overflow", b'{"access_token": "ya29.invented-access-7f3a", "expiry_date": 1' + b"0" * 400 + b"}"),
                           ("oversized integer", b'{"access_token": "ya29.invented-access-7f3a", "expiry_date": 1' + b"0" * 5000 + b"}"),
                           ("deep nesting", b'{"access_token": "ya29.invented-access-7f3a", "scope": ' + b"[" * 20000 + b"]" * 20000 + b"}")):
            with self.subTest(name):
                self.creds(data)
                self.assertEqual(self.translate(), (3, "GEMINI_CREDENTIALS_UNSUPPORTED"))
                self.assertEqual(self.invoke(["gemini-status"]), (3, "GEMINI_CREDENTIALS_UNSUPPORTED"))
        self.assertEqual(self.calls(), [])
        for data in ({"refresh_token": "1//invented-refresh-91c2"}, CREDS | {"refresh_token": None, "refresh_token_expires_in": 604799}):
            self.creds(data)  # the layout only; whether Google accepts it shows on the first request
            self.assertEqual(self.invoke(["gemini-status"])[0], 0)

    def test_only_the_listed_models(self):
        for model in ("auto", "flash-lite", "gemini-2.5-pro", "gemini-3-pro-preview", "haiku", ""):
            with self.subTest(model=model):
                self.assertEqual(self.translate(model=model), (1, "GEMINI_MODEL_NOT_ALLOWED"))
        self.scenario["out"] = [reply(self.answers("拿取 %d 件物品", "寄到 @home"), model="gemini-3.1-pro-preview")]
        self.assertEqual(self.translate(model="pro")[0], 0)
        self.assertEqual(self.calls()[0]["argv"][3], "pro")

    def test_remote_consent_is_still_required(self):
        self.assertEqual(self.translate(remote=False), (1, "ENDPOINT_NOT_LOCAL"))
        self.assertEqual(self.calls(), [])
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}):
            self.config.write_text(json.dumps({"provider": "gemini-subscription", "base_url": modops.GEMINI_SUBSCRIPTION, "model": "flash",
                                               "remote": True}), encoding="utf-8")
            self.assertEqual(self.translate(remote=False)[0], 0)

    def test_inherited_key_project_or_endpoint_overrides_are_refused(self):
        for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_GCA",
                     "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_GEMINI_BASE_URL", "CODE_ASSIST_ENDPOINT", "CLOUDSDK_CONFIG",
                     "GEMINI_CLI_SYSTEM_SETTINGS_PATH", "GEMINI_CLI_SYSTEM_DEFAULTS_PATH", "GEMINI_CLI_USE_COMPUTE_ADC",
                     "GEMINI_CLI_CUSTOM_HEADERS", "CLOUD_SHELL", "MODOPS_LLM_API_KEY"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "secret-value-123"}):
                self.assertEqual(self.translate(), (1, "GEMINI_ENV_OVERRIDE"))
                self.assertNotIn("secret-value-123", self.output)
        self.assertEqual(self.calls(), [])
        loosen = {"GEMINI_CLI_TRUST_WORKSPACE": "true", "GEMINI_SANDBOX": "docker", "GEMINI_MODEL": "gemini-3-pro-preview",
                  "GEMINI_TELEMETRY_ENABLED": "true", "GEMINI_CLI_EXTENSION_REGISTRY_URI": "https://x.invalid", "DEBUG": "1",
                  "GEMINI_FORCE_ENCRYPTED_FILE_STORAGE": "true", "NO_BROWSER": "", "NODE_OPTIONS": "--require=x.cjs", "NODE_PATH": "x",
                  "NODE_TLS_REJECT_UNAUTHORIZED": "0", "NODE_EXTRA_CA_CERTS": "x.pem", "OPENSSL_CONF": "x.cnf", "SSLKEYLOGFILE": "x"}
        with mock.patch.dict(os.environ, loosen):
            self.assertEqual(self.translate()[0], 0)  # the CLI's and Node's other variables are dropped, not refused
        env = self.calls()[0]["env"]
        self.assertEqual((env["GEMINI_CLI_TRUST_WORKSPACE"], env["NO_BROWSER"]), ("false", "true"))
        self.assertFalse(set(env) & (set(loosen) - {"GEMINI_CLI_TRUST_WORKSPACE", "NO_BROWSER"}))

    def test_a_system_configuration_stops_before_any_start(self):
        system = self.tmp / "gemini-cli"
        for name in ("settings.json", "system-defaults.json", "policies"):
            with self.subTest(name=name):
                system.mkdir(exist_ok=True)
                (system / name).mkdir() if name == "policies" else (system / name).write_text("{}", encoding="utf-8")
                self.assertEqual(self.translate(), (1, "GEMINI_MANAGED_POLICY"))
                (system / name).rmdir() if name == "policies" else (system / name).unlink()
        with mock.patch.object(modops, "GEMINI_SYSTEM_DIR", self.tmp / "a<b"):  # a place that cannot be checked
            self.assertEqual(self.translate(), (1, "GEMINI_MANAGED_POLICY"))
            self.assertIn("unreadable", self.output)
        self.assertEqual(self.calls(), [])

    def test_a_system_prompt_the_cli_would_rewrite_is_refused(self):
        (self.tmp / "rules.json").write_text(json.dumps(RULES | {"glossary": {"x": "${AvailableTools}"}}), encoding="utf-8")
        self.assertEqual(self.translate(), (1, "GEMINI_PROMPT_UNSAFE"))
        self.assertEqual(self.calls(), [])

    def test_an_unexpected_result_stops_the_run(self):
        text = self.answers("拿取 %d 件物品", "寄到 @home")
        stats = reply(text)["stats"]
        for out, exit_code, expected in (
                (reply(text), 429, (4, "GEMINI_LIMIT_REACHED")),
                ("", 41, (3, "GEMINI_NOT_SIGNED_IN")),  # FatalAuthenticationError: with NO_BROWSER an expired sign-in ends here
                ("", 130, (1, "GEMINI_REQUEST_FAILED")),  # FatalCancellationError: a declined prompt, not a sign-in answer
                ("", 52, (1, "GEMINI_REQUEST_FAILED")), (reply(text), 1, (1, "GEMINI_REQUEST_FAILED")),
                ("not json", 0, (1, "GEMINI_OUTPUT_INVALID")), ([text], 0, (1, "GEMINI_OUTPUT_INVALID")),
                (json.dumps(reply(text), ensure_ascii=False)[:-1] + ', "x": NaN}', 0, (1, "GEMINI_OUTPUT_INVALID")),
                (json.dumps(reply(text), ensure_ascii=False)[:-1] + ', "x": 1' + "0" * 5000 + "}", 0, (1, "GEMINI_OUTPUT_INVALID")),
                (json.dumps(reply(text), ensure_ascii=False)[:-1] + ', "x": ' + "[" * 20000 + "]" * 20000 + "}", 0,
                 (1, "GEMINI_OUTPUT_INVALID")),
                (reply(None), 0, (1, "GEMINI_OUTPUT_INVALID")), ({"response": text}, 0, (1, "GEMINI_OUTPUT_INVALID")),
                (reply(text, error={"type": "Error", "message": "x"}), 0, (1, "GEMINI_REQUEST_FAILED")),
                (reply(text, warnings=["Loop detected, stopping execution"]), 0, (1, "GEMINI_REQUEST_FAILED")),
                (reply(text, stats=stats | {"tools": {"totalCalls": 1}}), 0, (1, "GEMINI_TOOL_USE")),
                (reply(text, stats={"models": stats["models"]}), 0, (1, "GEMINI_TOOL_USE")),
                (reply(text, stats=stats | {"models": {"claude-haiku-4-5": {}}}), 0, (1, "GEMINI_MODEL_MISMATCH")),
                (reply(text, model="gemini-2.5-flash-lite"), 0, (1, "GEMINI_MODEL_MISMATCH")),
                (reply(text, model="gemini-embedding-001"), 0, (1, "GEMINI_MODEL_MISMATCH")),
                (reply(text, model="gemini-2.5-flash"), 0, (1, "GEMINI_MODEL_MISMATCH")),
                (reply(text, model="gemini-3-pro-preview"), 0, (1, "GEMINI_MODEL_MISMATCH")),  # Flash asked, Pro ran
                (reply(text, stats=stats | {"models": usage("gemini-3-flash-preview") | usage("gemini-3.1-flash-lite")}), 0,
                 (1, "GEMINI_MODEL_MISMATCH")),  # a helper request on another model
                (reply(text, stats=stats | {"models": {}}), 0, (1, "GEMINI_MODEL_MISMATCH"))):
            with self.subTest(expected=expected, exit_code=exit_code, out=str(out)[:60]):
                self.scenario |= {"out": [out], "exit": exit_code}
                (self.tmp / "calls.jsonl").unlink(missing_ok=True)
                self.assertEqual(self.translate(), expected)
                self.assertEqual(len(self.calls()), 1)  # no retry, no fallback
                self.assertEqual(self.calls()[0]["env"]["NO_BROWSER"], "true")
                self.assertFalse((self.tmp / "translated.jsonl").exists())
                if exit_code == 41:
                    self.assertIn(" gemini-signin", self.output)

    def test_each_alias_accepts_only_its_own_concrete_models(self):
        text = self.answers("拿取 %d 件物品", "寄到 @home")
        for alias, models in modops.GEMINI_RESULT_MODELS.items():
            for concrete in models:
                with self.subTest(alias=alias, model=concrete):
                    self.scenario |= {"out": [reply(text, model=concrete)], "exit": 0}
                    self.assertEqual(self.translate(model=alias)[0], 0)
        for concrete in modops.GEMINI_RESULT_MODELS["flash"]:  # no Pro-to-Flash fallback in a -p run
            with self.subTest(alias="pro", fallback=concrete):
                self.scenario |= {"out": [reply(text, model=concrete)]}
                self.assertEqual(self.translate(model="pro"), (1, "GEMINI_MODEL_MISMATCH"))

    def test_a_timeout_ends_the_whole_tree(self):
        self.scenario |= {"sleep": 120, "grandchild": str(self.tmp / "grandchild.pid")}
        started = time.monotonic()
        self.assertEqual(self.translate("--timeout", "5"), (1, "GEMINI_TIMEOUT"))
        self.assertLess(time.monotonic() - started, 60)
        self.assertFalse(alive(int((self.tmp / "grandchild.pid").read_text())))

    def test_the_status_command_prepares_the_home_without_starting_the_cli(self):
        (self.home / ".gemini" / "oauth_creds.json").unlink()
        self.assertEqual(self.invoke(["gemini-status"]), (3, "GEMINI_NOT_SIGNED_IN"))
        self.assertEqual(self.settings(), modops.GEMINI_SETTINGS)
        self.creds(CREDS)
        self.assertEqual(self.invoke(["gemini-status"])[0], 0)
        self.assertIn("CONFIGURED (ready to attempt)", self.output)  # a saved file is not a verified sign-in
        self.assertIn("NOT verified", self.output)
        self.assertNotIn("signed in", self.output.lower().replace("signed in as", ""))
        self.assertIn("no request was sent", self.output)
        with mock.patch.dict(os.environ, {"GOOGLE_API_KEY": "secret-value-123"}):
            self.assertEqual(self.invoke(["gemini-status"]), (1, "GEMINI_ENV_OVERRIDE"))
        self.assertEqual(self.calls(), [])

    def signin(self, **env):
        with mock.patch.object(sys, "stdin", Console()), mock.patch.dict(os.environ, env):
            result = self.invoke(["gemini-signin"])
            self.assertEqual({k: os.environ.get(k) for k in env}, env)  # the owner's own environment stays as it was
        return result

    def test_the_owners_sign_in_gets_the_translation_environment(self):
        (self.home / ".gemini" / "oauth_creds.json").unlink()
        loosen = {"NODE_OPTIONS": "--require=x.cjs", "NODE_PATH": "x", "NODE_TLS_REJECT_UNAUTHORIZED": "0",
                  "NODE_EXTRA_CA_CERTS": "x.pem", "OPENSSL_CONF": "x.cnf", "SSL_CERT_FILE": "x.pem", "SSLKEYLOGFILE": "x",
                  "UV_THREADPOOL_SIZE": "1", "GEMINI_FORCE_ENCRYPTED_FILE_STORAGE": "true", "GEMINI_CLI_TRUST_WORKSPACE": "true",
                  "GEMINI_SANDBOX": "docker", "GEMINI_CLI_HOME": str(self.tmp), "DEBUG": "1"}
        self.scenario |= {"out": [""], "creds": CREDS}
        self.assertEqual(self.signin(**loosen)[0], 0)
        (req,) = self.calls()
        self.assertEqual(req["argv"], [])  # interactive: the owner chooses Sign in with Google
        self.assertEqual(Path(req["cwd"]), self.home / modops.GEMINI_WORKSPACE)
        self.assertEqual(req["env"], {"GEMINI_CLI_HOME": str(self.home), "GEMINI_CLI_NO_RELAUNCH": "true",
                                      "GEMINI_CLI_TRUST_WORKSPACE": "false"})  # no NO_BROWSER: the browser may open
        with mock.patch.dict(os.environ, loosen):  # the same policy as a translation, apart from prompt and browser
            self.assertEqual(modops.gemini_env(self.home), {k: v for k, v in modops.gemini_env(self.home, self.tmp / "s.md").items()
                                                            if k not in ("GEMINI_SYSTEM_MD", "NO_BROWSER", "NO_COLOR")})
        self.assertEqual(self.settings(), modops.GEMINI_SETTINGS)  # put back after the CLI's own edit
        self.assertIn("NOT verified", self.output)
        self.scenario.pop("creds")
        self.assertEqual(self.signin(NO_BROWSER="true")[0], 0)  # the owner's own browser preference is kept
        self.assertEqual(self.calls()[1]["env"]["NO_BROWSER"], "true")

    def test_the_sign_in_is_only_for_the_owner_in_a_console(self):
        (self.home / ".gemini" / "oauth_creds.json").unlink()
        for stdin in (io.StringIO(), None):  # a pipe, as from the launcher, auto or an agent, or no console at all
            with self.subTest(stdin=stdin), mock.patch.object(sys, "stdin", stdin):
                self.assertEqual(self.invoke(["gemini-signin"]), (3, "GEMINI_SIGNIN_NOT_INTERACTIVE"))
        for name in ("GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_APPLICATION_CREDENTIALS", "GEMINI_API_KEY", "CODE_ASSIST_ENDPOINT"):
            with self.subTest(name=name):
                self.assertEqual(self.signin(**{name: "secret-value-123"}), (1, "GEMINI_ENV_OVERRIDE"))
                self.assertNotIn("secret-value-123", self.output)
        self.creds({"type": "authorized_user", "refresh_token": "1//invented-refresh-91c2"})
        self.assertEqual(self.signin(), (3, "GEMINI_CREDENTIALS_UNSUPPORTED"))
        (self.home / ".gemini" / "oauth_creds.json").unlink()
        import _winapi
        (self.tmp / "elsewhere").mkdir()
        _winapi.CreateJunction(str(self.tmp / "elsewhere"), str(self.home / ".gemini" / "tmp"))
        self.assertEqual(self.signin(), (1, "GEMINI_HOME_UNSAFE"))
        os.rmdir(self.home / ".gemini" / "tmp")
        self.assertEqual(self.calls(), [])
        self.scenario |= {"out": [""], "exit": 1}
        self.assertEqual(self.signin(), (3, "GEMINI_NOT_SIGNED_IN"))  # closed without signing in
        self.assertEqual(len(self.calls()), 1)

    def test_the_launcher_choice_selects_it_without_a_request(self):
        self.config.write_text(json.dumps({"schema": "modops.model-choice.v1", "provider": "gemini-subscription", "base_url": modops.GEMINI_SUBSCRIPTION,
                                           "model": "pro", "remote": True}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}):
            modops.apply_model_config(self.config)
            self.assertEqual((os.environ["MODOPS_LLM_BASE_URL"], os.environ["MODOPS_LLM_MODEL"], os.environ["MODOPS_LLM_ALLOW_REMOTE"]),
                             (modops.GEMINI_SUBSCRIPTION, "pro", "1"))
            self.assertEqual(modops.llm_state(), "subscription")
        self.assertEqual(self.calls(), [])


NODE = shutil.which("node") or str(Path(os.environ.get("ProgramW6432") or r"C:\Program Files") / "nodejs" / "node.exe")
FAKE_NODE = r'''
const fs = require("fs");
const scenario = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => /^(NODE_|OPENSSL_|SSL|UV_|NO_BROWSER)/i.test(k)));
fs.appendFileSync(scenario.log, JSON.stringify({env, execArgv: process.execArgv, preloaded: !!globalThis.__modopsPreload}) + "\n");
process.stdout.write(JSON.stringify(scenario.reply));
'''


@unittest.skipUnless(os.name == "nt" and Path(NODE).is_file(), "needs Windows and Node.js")
class GeminiNodeStartupTests(unittest.TestCase):
    """The real node.exe: a preload, module path, TLS or OpenSSL variable inherited by the toolkit never reaches the
    CLI's Node.js process, while the same variables do act on a Node.js started with the unfiltered environment."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.marker = self.tmp / "preload-ran.txt"
        (self.tmp / "preload.cjs").write_text(f"globalThis.__modopsPreload = true; require('fs').writeFileSync({json.dumps(str(self.marker))}, 'ran');",
                                              encoding="utf-8")
        (self.tmp / "fake_gemini.cjs").write_text(FAKE_NODE, encoding="utf-8")
        (self.tmp / "openssl.cnf").write_text("openssl_conf = x\n[x]\n", encoding="utf-8")
        self.inject = {"NODE_OPTIONS": f'--require "{(self.tmp / "preload.cjs").as_posix()}"', "NODE_PATH": str(self.tmp),
                       "NODE_TLS_REJECT_UNAUTHORIZED": "0", "NODE_EXTRA_CA_CERTS": str(self.tmp / "ca.pem"),
                       "OPENSSL_CONF": str(self.tmp / "openssl.cnf"), "SSLKEYLOGFILE": str(self.tmp / "keys.log"), "UV_THREADPOOL_SIZE": "1"}

    def tearDown(self):
        self._tmp.cleanup()

    def test_node_start_up_variables_never_reach_the_cli(self):
        base = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GOOGLE_", "GEMINI_", "MODOPS_LLM_", "CODE_ASSIST_", "NODE_"))}
        control = subprocess.run([NODE, "-e", "process.stdout.write(String(!!globalThis.__modopsPreload))"], capture_output=True,
                                 env=base | self.inject, timeout=60)
        self.assertEqual(control.stdout, b"true")  # the preload does run in a Node.js given the unfiltered environment
        self.marker.unlink()
        home, log = self.tmp / "home", self.tmp / "calls.jsonl"
        scenario = {"log": str(log), "reply": reply('[{"id": "a", "target": "甲"}]')}
        (self.tmp / "scenario.json").write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf-8")
        with mock.patch.dict(os.environ, base | self.inject, clear=True):
            envs = modops.gemini_env(home, self.tmp / "system.md"), modops.gemini_env(home)  # a translation, the owner's sign-in
        for env in envs:
            code, out = modops.run_cli("GEMINI", [NODE, str(self.tmp / "fake_gemini.cjs"), str(self.tmp / "scenario.json")], b"[]",
                                       str(self.tmp), env, 60)
            self.assertEqual((code, json.loads(out)["response"]), (0, scenario["reply"]["response"]))
        seen = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(seen, [{"env": {"NO_BROWSER": "true"}, "execArgv": [], "preloaded": False},
                                {"env": {}, "execArgv": [], "preloaded": False}])
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.tmp / "keys.log").exists())


class GeminiLauncherTests(unittest.TestCase):
    """The launcher's model page offers the same endpoint and models, saves no key with them, and offers no Codex choice."""

    def test_the_launcher_matches_the_toolkit(self):
        launcher = Path(modops.__file__).resolve().parent / "Launcher"
        core = (launcher / "Core.cs").read_text(encoding="utf-8")
        tab = (launcher / "ModelTab.cs").read_text(encoding="utf-8")
        self.assertIn(f'public const string Endpoint = "{modops.GEMINI_SUBSCRIPTION}";', core)
        self.assertIn('public static readonly string[] Models = { "flash", "pro" };', core)
        self.assertEqual(modops.GEMINI_MODELS, ("flash", "pro"))
        self.assertIn('Json.WriteObject(ConfigPath, GeminiSubscription.Choice(selected.Model));', tab)  # not the path that adds a key
        self.assertIn('host.RunModops("gemini-status", null);', tab)
        self.assertIn('Theme.Muted(Lang.T("model.codex.none"), inner)', tab)  # a statement, not a choice
        self.assertNotIn('Provider = "codex', tab)


class GeminiCliLookupTests(unittest.TestCase):
    """The official package at the checked version, next to Node.js in its usual place; nothing else is started."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.pkg = self.tmp / "AppData" / "npm" / "node_modules" / "@google" / "gemini-cli"
        (self.pkg / "bundle").mkdir(parents=True)
        (self.pkg / "bundle" / "gemini.js").write_text("", encoding="utf-8")
        (self.tmp / "Program Files" / "nodejs").mkdir(parents=True)
        (self.tmp / "Program Files" / "nodejs" / "node.exe").write_bytes(b"")
        self.env = mock.patch.dict(os.environ, {"APPDATA": str(self.tmp / "AppData"), "ProgramW6432": str(self.tmp / "Program Files")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self._tmp.cleanup()

    def meta(self, **over):
        (self.pkg / "package.json").write_text(json.dumps({"name": "@google/gemini-cli", "version": modops.GEMINI_VERSION} | over),
                                               encoding="utf-8")

    def lookup(self):
        try:
            return modops.gemini_cli()
        except modops.ModopsError as exc:
            return exc.code

    def test_the_pinned_official_package(self):
        self.meta()
        self.assertEqual(self.lookup(), [str(self.tmp / "Program Files" / "nodejs" / "node.exe"), str(self.pkg / "bundle" / "gemini.js")])
        for over, expected in (({"version": "0.62.0"}, "GEMINI_CLI_VERSION"), ({"version": None}, "GEMINI_CLI_VERSION"),
                               ({"name": "gemini-cli"}, "GEMINI_CLI_MISSING")):
            with self.subTest(over=over):
                self.meta(**over)
                self.assertEqual(self.lookup(), expected)
        self.meta()
        (self.tmp / "Program Files" / "nodejs" / "node.exe").unlink()
        self.assertEqual(self.lookup(), "GEMINI_CLI_MISSING")
        (self.pkg / "package.json").unlink()
        self.assertEqual(self.lookup(), "GEMINI_CLI_MISSING")


if __name__ == "__main__":
    unittest.main()
