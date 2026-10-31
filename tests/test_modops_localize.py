"""G4a (DESIGN-G4 r5 4-8): zh-TW localization in the automatic run, build only.

Rows T1, T2, T11, T12-T27, T29, T30, T37 and the carried rows L0F0, L0F1 (exports), L1F0, L1F1, L1F2. Everything is synthetic: a fake loopback sidecar
(tests/system_one_fake.py), a real OwnedSession and DownloadsDriver over a synthetic MO2 target, a patched process census and clock, temporary folders.
No real model server, MO2 instance, game, save, policy, amendment or consent is touched; the amendment digest that the code pins in these tests is a fixture.
"""
import copy
import hashlib
import http.client
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_modops_autopilot as base
from mo2fixture import modops
from system_one_fake import FakeLlama
from test_modops_autonomy_synth import plugin
from test_modops_localize_rights import CONSENT, NEW_SECTION, pinned

ap = base.ap
pipeline = base.pipeline
autonomy = modops.toolkit_sibling("autonomy")
localization = modops.toolkit_sibling("trial_localization")
sysone = modops.toolkit_sibling("system_one_client")
tree = base.tree
ROOT = Path(__file__).resolve().parents[1]
BUSY = '"ModOrganizer.exe","888","Console","1","100 K"\n'
GAME = '"SkyrimSE.exe","889","Console","1","900 K"\n'
IDLE = '"synthetic.exe","1","Console","1","0"\n'
FONT = {"schema": "modops.font-selection.v1", "config": "Interface/fontconfig_en.txt", "aliases": ["$ConsoleFont"]}


class LocalizeFixture(base.ProtectionFixture):
    """A synthetic trial whose one mod ships a loose Interface/Translations table, the personal-use clause admitted (fixture digest), a fake sidecar."""
    ROWS = 3

    def table(self, count=None, prefix="Hello adventurer number"):
        text = "".join(f"$Key{i}\t{prefix} {i}\r\n" for i in range(self.ROWS if count is None else count))
        return b"\xff\xfe" + text.encode("utf-16-le")

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(pipeline.autonomy, "load_consent", side_effect=lambda path: {"consent_sha256": self.consent}),
                      mock.patch.dict(os.environ), pinned(NEW_SECTION),
                      mock.patch.object(ap.time, "monotonic", side_effect=lambda: self.real_clock() + self.skew[0])):
            self.real_clock, self.skew = time.monotonic, [0.0]
            patch.start()
            self.addCleanup(patch.stop)
        for name in [n for n in os.environ if n.upper().startswith("MODOPS_LLM_") or n.upper() in ("MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR")]:
            os.environ.pop(name)
        self.consent = CONSENT
        self.admitted = True
        self.policy["rights"]["personal_use_translation"] = True
        self.policy["code_paths"]["localization_admission"] = True
        self.policy["localization_font"] = copy.deepcopy(FONT)
        def snapshot():
            paths = {k: {"configured": True, "honoured": True, "reason": "ENABLED"} for k in ("autopilot", "automated_review", "network_capture", "selected_tools", "automated_acquisition")}
            paths["localization_admission"] = {"configured": True, "honoured": self.admitted, "reason": "ENABLED" if self.admitted else "CONSENT_NOT_GRANTED"}
            return {"policy_sha256": ap.digest(ap.canonical(self.policy)), "consent_sha256": self.consent, "amendment_bound": True,
                    "amendment_section_sha256": NEW_SECTION, "code_paths": paths}
        pipeline.autonomy.status.side_effect = snapshot
        self.configure_baseline()
        # the fake sidecar, reached only through the launcher's settings file (the model environment is scrubbed)
        self.xor = self.root / "xor"
        (self.xor / "models").mkdir(parents=True)
        (self.xor / "models" / "weights.gguf").write_bytes(b"synthetic weights")
        self.fake = FakeLlama(model_path=str(self.xor / "models" / "weights.gguf")).start()
        self.addCleanup(self.fake.stop)
        self.settings = self.root / "local-settings.json"
        self.settings.write_text(json.dumps({"system_one_url": self.fake.url, "system_one_dir": str(self.xor)}), encoding="utf-8")
        self.rules = self.root / "rules.json"
        self.rules.write_bytes(b'{"schema": "modops.rules.v1"}')
        for patch in (mock.patch.object(modops, "LOCAL_SETTINGS", self.settings), mock.patch.object(modops, "RULES_FILE", str(self.rules))):
            patch.start()
            self.addCleanup(patch.stop)
        self.process.return_value.stdout = IDLE
        self.commands = []
        # The run-root guard walks every ancestor of every root on every check; that walk is not under test here (tests/test_modops_autopilot.py covers it) and is the largest
        # share of the cost of a full run, so the pipeline rows skip it.
        patch = mock.patch.object(ap.DownloadsPreflight, "root_check", lambda preflight: None)
        patch.start()
        self.addCleanup(patch.stop)

    # ---- running
    def mod(self, count=None, **kwargs):
        return self.add(1, members={"Interface/Translations/Mod_english.txt": self.table(count, **kwargs)})

    def go(self, **seams):
        from test_modops_autonomy_supply import runner
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        inner = seams.pop("main", None) or modops.main
        def main(argv):
            self.commands.append(argv[argv.index("--report") + 2] if "--report" in argv else argv[0])
            return inner(argv)
        return ap.run_downloads(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", query_once=self.durable_wire, wait=self.wait,
                                runner=runner(), main=main, **seams)

    def journal(self):
        return json.loads((self.run / "run.json").read_bytes())

    def rows(self, stage=None):
        rows = self.journal()["outcomes"]
        return rows if stage is None else [r for r in rows if r["stage"] == stage]

    def docs(self, stage):
        return [json.loads((self.run / r["evidence"]).read_bytes()) for r in self.rows(stage) if r["evidence"]]

    def stages(self):
        return [r["stage"] for r in self.rows()]

    def report(self):
        return json.loads((self.run / "report.json").read_bytes())

    def owner(self, text):
        self.process.return_value.stdout = text

    def chat(self, handler):
        self.fake.chat = handler

    def default_reply(self, rows, targets=None, **over):
        content = json.dumps([{"id": r["id"], "target": (targets or {}).get(r["id"], "測試" + r["source"])} for r in rows], ensure_ascii=False)
        choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}
        choice["message"].update(over.pop("message", {}))
        choice.update(over)
        return 200, {"choices": [choice], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


class PossibleTests(unittest.TestCase):
    """r5 4.1: DownloadsDriver.localize_possible, branch by branch (L0F4 e)."""

    def driver(self, *, localize=True, schema=None, bootstrap=True):
        driver = object.__new__(ap.DownloadsDriver)
        driver.bootstrap = SimpleNamespace(localize=localize, p=SimpleNamespace(toolkit=ROOT)) if bootstrap else None
        driver.j = SimpleNamespace(state={"schema": schema or ap.RUN_SCHEMA, "policy_sha256": "a" * 64, "consent_sha256": "b" * 64})
        return driver

    PLAN = {"acquisition": [{"id": "x"}]}

    def test_every_condition_is_necessary(self):
        with mock.patch.object(ap.DownloadsDriver, "localize_gate_problem", return_value=None):
            self.assertTrue(self.driver().localize_possible(self.PLAN))
            self.assertFalse(self.driver(schema=ap.RUN_SCHEMA_V3).localize_possible(self.PLAN), "a launch request never localizes")
            self.assertFalse(self.driver().localize_possible({"acquisition": []}), "no planned item")
            self.assertFalse(self.driver().localize_possible({}), "no planned item")
            self.assertFalse(self.driver(localize=False).localize_possible(self.PLAN), "not admitted at run start")
            self.assertFalse(self.driver(bootstrap=False).localize_possible(self.PLAN), "no session")
        for problem in ("POLICY_OR_CONSENT_CHANGED", "CONSENT_NOT_GRANTED", "STATUS_UNREADABLE"):
            with mock.patch.object(ap.DownloadsDriver, "localize_gate_problem", return_value=problem):
                self.assertFalse(self.driver().localize_possible(self.PLAN), problem)


class StageNameTests(unittest.TestCase):
    """T23 (names), T29 (closed evidence), and the carried closure rows."""

    def test_t23_exactly_four_localize_names_and_commands_unchanged(self):
        added = {"localize-queue", "localize-translate", "localize-build", "localize-close"}
        self.assertEqual({n for n in ap.INTERNAL_CODES if n.startswith("localize-")}, added)
        self.assertEqual({n for n in ap.RUN_STAGES if n.startswith("localize")}, added)
        self.assertEqual(set(ap.COMMANDS), {"hardware", "plan", "acquire", "install", "install-probe", "audit"})
        self.assertEqual(ap.LOCALIZE_STAGES, ("localize-queue", "localize-translate", "localize-build", "localize-close"))

    def blank(self, stage, **over):
        stages = object.__new__(ap.LocalizeStages)
        fields = dict(audit_terminal="TRIAL_INSTALLED_AUDITED", gaps=["LOCALIZATION_NOT_ADMITTED:GAME_RUNNING"]) if stage == "localize-close" else {}
        if stage == "localize-translate":
            fields["table"] = 1
        state = over.pop("state", "NOT_ADMITTED")
        fields.update(over)
        return stages.blank(stage, state, "GAME_RUNNING" if state == "NOT_ADMITTED" else None, **fields)

    def test_t29_evidence_key_sets_are_closed_and_values_are_checked(self):
        for stage in ap.LOCALIZE_STAGES:
            doc = self.blank(stage)
            with self.subTest(stage):
                self.assertIsNone(ap.localize_document_problem(stage, doc))
                self.assertIsNotNone(ap.localize_document_problem(stage, dict(doc, extra=1)))
                for key in list(doc):
                    self.assertIsNotNone(ap.localize_document_problem(stage, {k: v for k, v in doc.items() if k != key}), key)
                self.assertIsNotNone(ap.localize_document_problem(stage, dict(doc, schema="modops.autopilot-localize-other.v1")))
                self.assertIsNotNone(ap.localize_document_problem(stage, dict(doc, state="ADMITTED")))
                self.assertIsNotNone(ap.localize_document_problem(stage, dict(doc, reason="NOT_A_REASON")))
        self.assertIsNone(ap.localize_document_problem("localize-close", self.blank("localize-close", state="BUILT_NOT_INSTALLED", gaps=["LOCALIZATION_BUILT_NOT_INSTALLED:QUALITY_UNVERIFIED"])))
        self.assertIsNotNone(ap.localize_document_problem("localize-close", dict(self.blank("localize-close", state="BUILT_NOT_INSTALLED", gaps=[]), reason="GAME_RUNNING")), "a built state has no reason")

    def test_t21_close_states_never_say_admitted(self):
        self.assertEqual(ap.LOCALIZE_STATES["localize-close"], ("BUILT_NOT_INSTALLED", "NOT_ADMITTED", "NOT_APPLICABLE"))
        for states in ap.LOCALIZE_STATES.values():
            self.assertNotIn("ADMITTED", states)

    def test_l1f1_the_owner_active_closure_code_is_not_a_stage_level_defer_code(self):
        source = (ROOT / "tools/autopilot.py").read_text("utf-8")
        failure = source[source.index("    def _failure(self, exc, evidence, completion_check, input_check=None):"):source.index("    def perform(self, stage")]
        self.assertNotIn("LOCALIZE_OWNER_ACTIVE", failure)
        self.assertIn("LOCALIZE_OWNER_ACTIVE", ap.SUMMARY_CODES)
        self.assertEqual(ap.LOCALIZE_OWNER_ACTIVE, "LOCALIZE_OWNER_ACTIVE")
        retry = (ROOT / "tools/Launcher/AutopilotRun.cs").read_text("utf-8-sig")
        self.assertNotIn("LOCALIZE_OWNER_ACTIVE", retry[retry.index("SERIES_RETRYABLE ="):].split("\n", 1)[0], "the launcher starts no retry for it")
        self.assertIn("LOCALIZE_OWNER_ACTIVE", retry)

    def test_l1f0_run_closure_validate_allows_the_code_only_as_a_closure_defer(self):
        previous = {"terminal": "TRIAL_INSTALLED_AUDITED", "exit": 0, "code": "TRIAL_INSTALLED_AUDITED", "classification": {"kind": "PASS", "reason": "EXIT_0"}}
        result = ap.RunClosure.outcome(previous, ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4), localize_busy=True)
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("DEFER", 4, "LOCALIZE_OWNER_ACTIVE"))
        plain = ap.RunClosure.outcome(previous, ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4))
        self.assertEqual(plain["code"], "NO_OBSERVATION_OWNER_ACTIVE")
        launched = ap.RunClosure.outcome(previous, ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4), localize_busy=True, launched=True)
        self.assertNotEqual(launched["code"], "LOCALIZE_OWNER_ACTIVE")
        driver = ap.RunClosure.outcome(previous, ap.Stop("NO_OBSERVATION_OWNER_ACTIVE", "DEFER", 4), localize_busy=True, driver=True)
        self.assertEqual(driver["code"], "NO_OBSERVATION_OWNER_ACTIVE", "the driver's own refusal is never converted")
        other = ap.RunClosure.outcome(previous, ap.Stop("STOPPED", "STOPPED", 3), localize_busy=True)
        self.assertEqual(other["code"], "STOPPED")


class GuardUnitTests(unittest.TestCase):
    """The guard's own STOP check and the adapter's pre-request order, without the pipeline around them (T15b)."""

    def guard(self, folder):
        run = Path(folder)
        (run / "run.json").write_bytes(b"head")
        owned = SimpleNamespace(run_lease=SimpleNamespace(verify=lambda: None), lease=None, p=SimpleNamespace(run=run, launcher_stop=run / "launcher.stop"),
                                j=SimpleNamespace(root=run, _head=b"head", _deadline=None))
        return ap.LocalizeGuard(owned), run

    def test_t15b_the_guard_raises_stopped_for_a_stop_file_and_for_an_uninspectable_control(self):
        with tempfile.TemporaryDirectory() as folder:
            guard, run = self.guard(folder)
            guard.verify()
            (run / "STOP").write_bytes(b"")
            with self.assertRaises(ap.Stop) as raised:
                guard.verify()
            self.assertEqual((raised.exception.code, raised.exception.terminal), ("STOPPED", "STOPPED"))
            (run / "STOP").unlink()
            (run / "launcher.stop").write_bytes(b"")
            with self.assertRaises(ap.Stop) as raised:
                guard.verify()
            self.assertEqual(raised.exception.code, "STOPPED")
            (run / "launcher.stop").unlink()
            with mock.patch.object(ap, "check_stops", side_effect=ap.Stop("AUTOPILOT_STOP_UNREADABLE")):
                with self.assertRaises(ap.Stop) as raised:
                    guard.verify()
            self.assertEqual(raised.exception.code, "AUTOPILOT_STOP_UNREADABLE")

    def test_t15b_the_guard_does_not_raise_for_owner_activity_or_the_deadline(self):
        with tempfile.TemporaryDirectory() as folder:
            guard, _ = self.guard(folder)
            guard.o.j._deadline = time.monotonic() - 1
            guard.verify()
            self.assertTrue(guard.facts["deadline_exceeded"], "the deadline is a recorded fact, mapped to TIME_CAP by the stage")

    def test_t15b_the_stop_check_comes_before_the_game_observation_in_every_request(self):
        stages = object.__new__(ap.LocalizeStages)
        order = []
        def verify():
            order.append("guard")
            raise ap.Stop("STOPPED", "STOPPED", 3)
        stages.o = SimpleNamespace(guard=SimpleNamespace(verify=verify))
        stages.p = SimpleNamespace(owner_active=lambda: order.append("owner") or True)
        stages.j = SimpleNamespace(_deadline=None)
        with self.assertRaises(ap.Stop):
            stages.pre_request()
        self.assertEqual(order, ["guard"], "a STOP together with owner activity ends STOPPED: the owner observation is never reached")


class EnvironmentTests(unittest.TestCase):
    """T37 (the scrub) and T12 (a model variable at a stage)."""

    def test_t37_the_scrub_removes_only_the_model_variables_and_keeps_the_settings_route(self):
        with mock.patch.dict(os.environ, {"MODOPS_LLM_BASE_URL": "http://x", "MODOPS_LLM_API_KEY": "k", "MODOPS_LLM_MODEL": "m", "MODOPS_SYSTEM_ONE_URL": "http://127.0.0.1:1",
                                         "MODOPS_SYSTEM_ONE_DIR": "d", "MODOPS_LOCAL_SETTINGS": "s.json", "MODOPS_RULES": "r.json", "UNRELATED": "u"}):
            os.environ.pop("MODOPS_NO_MODEL_CONFIG", None)
            previous = ap.scrub_model_environment()
            self.assertEqual(ap.model_environment_names(), [])
            self.assertEqual(os.environ["MODOPS_NO_MODEL_CONFIG"], "1")
            for kept in ("MODOPS_LOCAL_SETTINGS", "MODOPS_RULES", "UNRELATED"):
                self.assertIn(kept, os.environ)
            ap.restore_model_environment(previous)
            self.assertEqual(os.environ["MODOPS_LLM_BASE_URL"], "http://x")
            self.assertNotIn("MODOPS_NO_MODEL_CONFIG", os.environ)


class ScrubInSessionTests(LocalizeFixture):
    def session(self):
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        return ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")

    def test_t37_admitted_not_launch_scrubs_at_run_start_even_with_no_plan_item_and_restores(self):
        os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
        os.environ["MODOPS_SYSTEM_ONE_URL"] = "http://127.0.0.1:9"
        os.environ["MODOPS_LOCAL_SETTINGS"] = str(self.settings)
        os.environ.pop("MODOPS_NO_MODEL_CONFIG", None)
        owned = self.session()
        self.assertTrue(owned.localize)
        self.assertEqual(ap.model_environment_names(), [])
        self.assertEqual(os.environ["MODOPS_NO_MODEL_CONFIG"], "1")
        self.assertEqual(os.environ["MODOPS_LOCAL_SETTINGS"], str(self.settings))
        # no plan item (an empty downloads folder): the run stops before any stage; no request was made
        self.assertEqual(self.fake.chat_requests, [])
        owned.close()   # never entered: close restores the environment
        self.assertEqual(os.environ["MODOPS_LLM_BASE_URL"], "http://127.0.0.1:9/v1")
        self.assertNotIn("MODOPS_NO_MODEL_CONFIG", os.environ)

    def test_t37_not_admitted_leaves_the_environment_unchanged(self):
        self.admitted = False
        os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
        before = dict(os.environ)
        owned = self.session()
        self.assertFalse(owned.localize)
        self.assertEqual(dict(os.environ), before)




def model_env():
    return {k: v for k, v in os.environ.items() if k.upper().startswith("MODOPS_")}


class SharedRuns(unittest.TestCase):
    """Two complete runs made once for the whole class (the cost of a run is the real install and audit, not the localization): one with the clause admitted and one
    with it off. The tests below only read what those runs left behind (rows T1, T12, T13, T21, T23, T24, T25, T29 and L0F0)."""

    @classmethod
    def shoot(cls, admitted):
        f = LocalizeFixture()
        f.class_fixture = True
        f.setUp()
        out = {"f": f}
        try:
            f.admitted = admitted
            f.add(1, members={"Interface/Translations/Good_english.txt": f.table(2),
                              "Interface/Translations/Alt_english.txt": f.table(2, prefix="Greetings traveller number"),
                              "Interface/Translations/Latin_english.txt": b"$A\t\x80\x81 broken utf8\n",
                              "Interface/Translations/Dup_english.txt": b"$A\tone\n$a\ttwo\n",
                              "Interface/Translations/Shape_english.txt": b"no tab in this line\n",
                              "Interface/Translations/Big_english.txt": b"$K\t" + b"x" * 900 + b"\n"})
            seen = []
            def spy(argv):
                if "build-trial-localization" in argv:
                    seen.append(Path(argv[argv.index("--translated") + 1]).read_bytes())
                return modops.main(argv)
            cloud = {"MODOPS_LLM_BASE_URL": "https://api.example.invalid/v1", "MODOPS_LLM_API_KEY": "secret-key-never-sent", "MODOPS_LLM_ALLOW_REMOTE": "1"}
            sent = {"requests": [], "headers": []}   # what THIS process sent over HTTP, recorded on the client side (the fake's own log can hold requests from another process, so it is not proof of what the run contacted)
            real_putrequest, real_putheader = http.client.HTTPConnection.putrequest, http.client.HTTPConnection.putheader
            def putrequest(connection, method, url, *args, **kwargs):
                sent["requests"].append((connection.host, connection.port, method, url))
                return real_putrequest(connection, method, url, *args, **kwargs)
            def putheader(connection, header, *values):
                sent["headers"].append(str(header).lower())
                return real_putheader(connection, header, *values)
            with (mock.patch.dict(os.environ, cloud),
                  mock.patch.object(localization, "FILE_LIMIT", 600),
                  mock.patch.object(http.client.HTTPConnection, "putrequest", putrequest),
                  mock.patch.object(http.client.HTTPConnection, "putheader", putheader)):
                out["env_before"] = model_env()
                before = []
                original = ap.LocalizeStages.run
                def run(stages):
                    before.append(tree(f.mo2))
                    try:
                        return original(stages)
                    finally:
                        before.append(tree(f.mo2))
                with mock.patch.object(ap.LocalizeStages, "run", run):
                    out["result"] = f.go(main=spy)
                out["env_after"] = model_env()
            out.update(trees=before, translated=seen, journal=f.journal(), rows=f.rows(), stages=f.stages(), report=f.report(),
                       requests=list(f.fake.chat_requests), headers=list(f.fake.header_log), sent=sent, fake_port=f.fake.server.server_address[1], commands=list(f.commands),
                       docs={s: f.docs(s) for s in ap.LOCALIZE_STAGES}, files=sorted(p.relative_to(f.run).as_posix() for p in f.run.rglob("*") if p.is_file()))
            out["secrets"] = [p.name for p in f.run.rglob("*") if p.is_file() and any(n in p.read_bytes().decode("utf-8", "ignore") for n in (
                "secret-key-never-sent", "Authorization", "api_key", "Bearer"))]
            out["parts"] = {r["path"]: (f.run / r["path"]).read_bytes() for r in out["journal"]["files"] if "localize-part-" in r["path"]}
        finally:
            try:
                f.known_folder_sentinel.assert_not_called()
            finally:
                if not f.doCleanups():
                    raise AssertionError("shared run fixture cleanup failed")
        return out

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        LocalizeFixture.archive_bytes = {}
        cls.dry = cls.shoot(True)
        cls.plain = cls.shoot(False)
        cls.addClassCleanup(lambda: [shutil.rmtree(r["f"].tmp.name, ignore_errors=True) for r in (cls.dry, cls.plain)])

    def test_the_dry_run_ends_as_the_audit_did_and_leaves_the_target_untouched_t24(self):
        dry = self.dry
        self.assertEqual((dry["result"]["terminal"], dry["result"]["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        self.assertEqual([s for s in dry["stages"] if s.startswith("localize-")], ["localize-queue", "localize-translate", "localize-translate", "localize-build", "localize-close"])
        self.assertEqual(dry["stages"][-1], "localize-close")
        audit = next(r for r in dry["rows"] if r["stage"] == "audit")
        self.assertEqual((audit["terminal"], audit["code"]), (None, "TRIAL_INSTALLED_AUDITED"))
        self.assertEqual(dry["rows"][-1]["terminal"], "TRIAL_INSTALLED_AUDITED")
        self.assertEqual(dry["trees"][0], dry["trees"][1], "the target tree is byte and listing identical before and after all stages")

    def test_the_queue_translate_build_and_close_evidence_t13_t23_t25(self):
        queue, (alt, good), build, close = (self.dry["docs"]["localize-queue"][0], self.dry["docs"]["localize-translate"], self.dry["docs"]["localize-build"][0],
                                            self.dry["docs"]["localize-close"][0])
        self.assertEqual((queue["state"], queue["rows"], queue["basis"], queue["flag"]), ("QUEUED", 4, "OWNER_PERSONAL_USE", True))
        self.assertEqual(set(queue["sidecar"]), set(ap.LOCALIZE_SIDECAR_KEYS))
        f = self.dry["f"]
        self.assertEqual(queue["sidecar"]["weights_sha256"], sysone.model_files_sha256(str(f.xor / "models")))
        self.assertEqual(queue["policy_sha256"], ap.digest(ap.canonical(f.policy)))
        self.assertEqual((queue["consent_sha256"], queue["amendment_section_sha256"]), (CONSENT, NEW_SECTION))
        self.assertEqual(set(queue["gaps"]), {"TABLE_REFUSED:ENCODING", "TABLE_REFUSED:TABLE_KEY", "TABLE_REFUSED:TABLE_SHAPE", "TABLE_REFUSED:FILE_LIMIT"},
                         "the bad third-party tables are skipped as recorded gaps and the rest queue")
        self.assertEqual([(t["file"].split("/")[-1], t["rows"]) for t in queue["tables"]], [("Alt_english.txt", 2), ("Good_english.txt", 2)])
        self.assertEqual((good["state"], good["validated"], good["remaining"]), ("TRANSLATED", 2, []))
        self.assertEqual((build["state"], build["reason"], build["label"]), ("NOT_ADMITTED", "FONT_NOT_QUALIFIED", "QUALITY_UNVERIFIED"))
        self.assertIs(build["font"]["static_table_membership_all_present"], False, "a trial without a font library is never qualified")
        self.assertEqual((close["state"], close["reason"], close["audit_terminal"]), ("NOT_ADMITTED", "FONT_NOT_QUALIFIED", "TRIAL_INSTALLED_AUDITED"))
        report = self.dry["report"]
        self.assertIn("LOCALIZATION_NOT_ADMITTED:FONT_NOT_QUALIFIED", report["gaps"])
        self.assertIn("TABLE_REFUSED:ENCODING", report["gaps"])
        self.assertNotIn("ADMITTED", json.dumps(report["result"]))

    def test_l0f0_the_translated_file_is_the_ordered_assembly_of_the_recorded_parts(self):
        parts = [self.dry["parts"][k] for k in sorted(self.dry["parts"])]
        self.assertEqual(len(parts), 2)
        self.assertEqual(self.dry["translated"][0], b"".join(parts))

    def test_t12_only_the_sidecar_was_contacted_with_the_bound_request_and_no_key_or_header(self):
        self.assertTrue(self.dry["requests"])
        for payload in self.dry["requests"]:
            self.assertEqual((payload["model"], payload["temperature"], payload["chat_template_kwargs"]), ("xor", 0, {"enable_thinking": False}))
            self.assertLessEqual(payload["max_tokens"], 4096)
        # What the run contacted is read from what this process sent: the fake's own log can hold requests from another process (e.g. /v1/models and /models on CI run 39272130923; sender not identified)
        sent = self.dry["sent"]
        self.assertEqual({(host, port) for host, port, _, _ in sent["requests"]}, {("127.0.0.1", self.dry["fake_port"])}, "only the sidecar's address was contacted")
        self.assertEqual({path for _, _, _, path in sent["requests"]}, {"/health", "/props", "/v1/chat/completions"})
        self.assertNotIn("authorization", sent["headers"])
        for path, headers in self.dry["headers"]:
            self.assertNotIn("authorization", headers)
        self.assertTrue({"/health", "/props", "/v1/chat/completions"} <= {path for path, _ in self.dry["headers"]}, "the fake really received the run's requests")
        self.assertEqual(self.dry["secrets"], [], "no key and no Authorization text in any run file")
        self.assertEqual(self.dry["env_after"], self.dry["env_before"], "the scrub is undone when the run ends")

    def test_t1_t21_the_plain_run_has_no_localization_and_the_same_report_keys(self):
        plain, dry = self.plain, self.dry
        self.assertEqual((plain["result"]["terminal"], plain["result"]["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        self.assertEqual(plain["requests"], [])
        self.assertFalse([s for s in plain["stages"] if s.startswith("localize-")])
        self.assertEqual(plain["rows"][-1]["stage"], "audit")
        self.assertNotIn("export-trial-localization", plain["commands"])
        self.assertEqual(plain["env_after"], plain["env_before"])
        self.assertEqual(set(plain["report"]), set(dry["report"]), "the report key set is unchanged by localization")
        self.assertEqual(set(dry["report"]["gaps"]) - set(plain["report"]["gaps"]),
                         {"LOCALIZATION_NOT_ADMITTED:FONT_NOT_QUALIFIED", "TABLE_REFUSED:ENCODING", "TABLE_REFUSED:TABLE_KEY", "TABLE_REFUSED:TABLE_SHAPE", "TABLE_REFUSED:FILE_LIMIT"})
        self.assertNotEqual(plain["f"].run, dry["f"].run)
        self.assertEqual(plain["report"]["result"]["terminal"], dry["report"]["result"]["terminal"])

    def test_t29_evidence_is_closed_and_listed(self):
        for stage, docs in self.dry["docs"].items():
            for doc in docs:
                self.assertIsNone(ap.localize_document_problem(stage, doc), stage)
        listed = {r["path"] for r in self.dry["journal"]["files"]}
        for name in self.dry["files"]:
            if name.startswith("stages/") and "/localize-" in name or "localize-part" in name:
                self.assertIn(name, listed, name + " is a listed artifact")


class RunVariantTests(LocalizeFixture):
    """One full run each: the rows that need a different pipeline outcome."""

    def test_t2_the_code_path_on_and_the_flag_absent_runs_no_stage(self):
        del self.policy["rights"]["personal_use_translation"]
        os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
        seen = []
        original = ap.OwnedSession.__init__
        def spy(owned, *args, **kwargs):
            original(owned, *args, **kwargs)
            seen.append((model_env(), owned.localize))
        self.mod()
        with mock.patch.object(ap.OwnedSession, "__init__", spy):
            self.go()
        self.assertEqual(self.rows()[-1]["stage"], "audit")
        self.assertEqual(self.fake.chat_requests, [])
        self.assertEqual(seen[0][1], False)
        self.assertEqual(seen[0][0].get("MODOPS_LLM_BASE_URL"), "http://127.0.0.1:9/v1", "no scrub ran: the code path alone, without the flag, changes nothing")

    def test_t22_an_audit_with_findings_stays_terminal_and_never_localizes(self):
        self.add(1, members={"One.esp": plugin(), "Interface/Translations/Mod_english.txt": self.table()})
        with mock.patch.object(ap, "AUDIT_INCOMPLETE_CODES", frozenset()):
            result = self.go()
        self.assertEqual(result["terminal"], "AUDIT_FINDINGS")
        self.assertEqual(self.rows()[-1]["stage"], "audit")
        self.assertEqual(self.rows()[-1]["terminal"], "AUDIT_FINDINGS")
        self.assertEqual(self.fake.chat_requests, [])

    def test_t22_an_incomplete_audit_goes_on_to_the_stages_and_keeps_its_terminal(self):
        self.add(1, members={"One.esp": plugin(), "Interface/Translations/Mod_english.txt": self.table()})
        result = self.go()
        self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDIT_INCOMPLETE", 3))
        self.assertEqual(self.stages()[-1], "localize-close")
        self.assertEqual(self.docs("localize-close")[0]["audit_terminal"], "TRIAL_INSTALLED_AUDIT_INCOMPLETE")

    def test_t22_a_launch_requested_session_is_inert_and_leaves_the_model_environment_alone(self):
        os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
        os.environ["MODOPS_SYSTEM_ONE_URL"] = "http://127.0.0.1:9"
        before = dict(os.environ)
        stub = SimpleNamespace(snapshot=pipeline.autonomy.status(), policy=(ap.canonical(self.policy), copy.deepcopy(self.policy)), run=self.run)
        with mock.patch.object(ap.DownloadsPreflight, "inspect", return_value=stub), mock.patch.object(ap, "RunOwnership", return_value=mock.Mock()), \
                mock.patch.object(ap, "observe_supported_machine", side_effect=AssertionError("an unentered session must not inspect the machine")) as observe:
            launch = ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170", runtime_request={"observed_launch": True})
            self.assertFalse(launch.localize)
            self.assertEqual(dict(os.environ), before, "a launch request changes no variable")
            plain = ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
            self.assertTrue(plain.localize)
            self.assertNotEqual(dict(os.environ), before, "the same session without the request scrubs")
            plain.close()
            observe.assert_not_called()
        self.assertEqual(dict(os.environ), before)
        self.assertEqual(self.fake.chat_requests, [])

    # ---- G4FA: the installed font-library set is re-checked after the install, after the audit and at every localization stage entry (T59)
    def test_g4fa_the_installed_font_set_is_checked_at_every_point_of_the_run(self):
        self.mod()
        real = ap.font_route_problem
        seen = []
        def spy(policy, receipt, target, **kwargs):
            seen.append(self.rows()[-1]["stage"])   # the stage row written last when the check ran
            return real(policy, receipt, target, **kwargs)
        with mock.patch.object(ap, "font_route_problem", spy):
            result = self.go()
        self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        self.assertEqual(seen, ["install", "audit", "audit", "localize-queue", "localize-translate", "localize-build"],
                         "after the install, after the audit, then once at the entry of each of the four localization stage operations (one table: one translate)")

    def font_mismatch_at(self, point):
        """The `point`-th check of the run (0 after the install, 1 after the audit, 2 and on at the localization stage entries) reports a mismatch."""
        self.mod()
        real = ap.font_route_problem
        count = []
        def spy(policy, receipt, target, **kwargs):
            count.append(1)
            return "DISK_HASH" if len(count) == point + 1 else real(policy, receipt, target, **kwargs)
        with mock.patch.object(ap, "font_route_problem", spy):
            result = self.go()
        self.assertEqual((result["terminal"], result["code"], result["finalized"]), ("HARD_STOP", "FONT_ROW_MISMATCH", True), repr(result)[:800])
        return [(r["stage"], r["code"]) for r in self.rows()]

    def test_g4fa_a_mismatch_after_the_install_stops_before_the_audit(self):
        rows = self.font_mismatch_at(0)
        self.assertEqual(rows[-2:], [("install", "INSTALL_COMPLETE"), ("guard", "FONT_ROW_MISMATCH")])
        self.assertNotIn("audit", [stage for stage, _ in rows])

    def test_g4fa_a_mismatch_after_the_audit_stops_before_any_localization_stage(self):
        rows = self.font_mismatch_at(1)
        self.assertEqual(rows[-2:], [("audit", "TRIAL_INSTALLED_AUDITED"), ("guard", "FONT_ROW_MISMATCH")])
        self.assertFalse([stage for stage, _ in rows if stage.startswith("localize-")])

    def test_g4fa_a_mismatch_at_the_first_localization_stage_entry_ends_that_stage_and_the_run(self):
        rows = self.font_mismatch_at(2)
        self.assertEqual(rows[-1], ("localize-queue", "FONT_ROW_MISMATCH"))
        self.assertNotIn("localize-translate", [stage for stage, _ in rows])

    def test_g4fa_a_mismatch_at_the_entry_of_the_close_stage_is_the_same_stop(self):
        rows = self.font_mismatch_at(5)
        self.assertEqual(rows[-1], ("localize-close", "FONT_ROW_MISMATCH"))
        self.assertIn("localize-build", [stage for stage, _ in rows])

    # ---- the game at the closure (T15c)
    def test_t15c_the_game_seen_by_a_stage_and_still_running_is_a_non_retryable_defer(self):
        self.mod(count=45)
        def flip(payload, rows):
            self.owner(GAME)
            return self.default_reply(rows)
        self.chat(flip)
        result = self.go()
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("DEFER", 4, "LOCALIZE_OWNER_ACTIVE"))
        self.assertEqual(self.docs("localize-translate")[0]["reason"], "GAME_RUNNING")
        close = self.docs("localize-close")[0]
        self.assertEqual((close["state"], close["reason"], close["audit_terminal"]), ("NOT_ADMITTED", "GAME_RUNNING", "TRIAL_INSTALLED_AUDITED"))
        self.assertFalse([r for r in self.rows() if r["terminal"] == "DEFER" or r["code"] == "NO_OBSERVATION_OWNER_ACTIVE"], "no DEFER row anywhere in run.json")
        self.assertIn("LOCALIZATION_NOT_ADMITTED:GAME_RUNNING", self.report()["gaps"])
        self.assertTrue((self.run / ap.RunClosure.RELEASE).exists())
        self.assertFalse((self.run / ap.RunOwnership.NAME).exists())
        self.assertFalse((self.mo2 / "modops/new-installs" / modops.NI_LOCK).exists(), "the target lock is released")

    def test_t15c_the_game_gone_at_the_closure_ends_with_the_audit_terminal_and_the_gap(self):
        self.mod()
        def flip(payload, rows):
            self.owner(GAME)
            return self.default_reply(rows)
        self.chat(flip)
        original = ap.LocalizeStages.run
        def run_then_leave(stages):
            try:
                return original(stages)
            finally:
                self.owner(IDLE)
        with mock.patch.object(ap.LocalizeStages, "run", run_then_leave):
            result = self.go()
        self.assertEqual((result["terminal"], result["exit"]), ("TRIAL_INSTALLED_AUDITED", 0))
        self.assertIn("LOCALIZATION_NOT_ADMITTED:GAME_RUNNING", self.report()["gaps"])

    def test_t15c_without_a_game_running_row_the_closure_keeps_the_retryable_code(self):
        self.mod()
        original = ap.LocalizeStages.run
        def run_then_busy(stages):
            try:
                return original(stages)
            finally:
                self.owner(BUSY)
        with mock.patch.object(ap.LocalizeStages, "run", run_then_busy):
            result = self.go()
        self.assertEqual((result["terminal"], result["code"]), ("DEFER", "NO_OBSERVATION_OWNER_ACTIVE"))

    def test_l2f2_owner_active_with_no_font_key_ends_a_retryable_defer_never_localize_owner_active(self):
        """Run-level effect of deciding the font policy before the owner observation: the game is running when localize-queue starts and no font key exists, so the stage
        records FONT_SELECTION_MISSING (not GAME_RUNNING) and the closure keeps the retryable DEFER NO_OBSERVATION_OWNER_ACTIVE; LOCALIZE_OWNER_ACTIVE needs a GAME_RUNNING row."""
        self.mod()
        self.policy.pop("localization_font")
        original = ap.LocalizeStages.run
        def run_with_game(stages):
            self.owner(GAME)
            return original(stages)
        with mock.patch.object(ap.LocalizeStages, "run", run_with_game):
            result = self.go()
        self.assertEqual((result["terminal"], result["exit"], result["code"]), ("DEFER", 4, "NO_OBSERVATION_OWNER_ACTIVE"))
        queue = self.docs("localize-queue")[0]
        self.assertEqual((queue["state"], queue["reason"]), ("NOT_ADMITTED", "FONT_SELECTION_MISSING"))
        self.assertEqual(self.fake.chat_requests, [])

    def test_t15_the_game_between_two_localize_stages_is_seen_by_the_next_one(self):
        self.mod()
        def appear(argv):
            try:
                return modops.main(argv)
            finally:
                if "export-trial-localization" in argv:
                    self.owner(GAME)
        self.go(main=appear)
        self.assertEqual(self.docs("localize-queue")[0]["state"], "QUEUED")
        translate = self.docs("localize-translate")[0]
        self.assertEqual((translate["state"], translate["reason"], translate["requests"]), ("NOT_ADMITTED", "GAME_RUNNING", 0))

    # ---- STOP (T15b)
    def test_t15b_a_stop_created_after_a_batch_ends_stopped_with_no_later_stage(self):
        self.mod(count=45)
        counts = []
        def stop(payload, rows):
            counts.append(len(rows))
            if len(counts) == 1:
                (self.run / "STOP").write_bytes(b"")
            return self.default_reply(rows)
        self.chat(stop)
        result = self.go()
        self.assertEqual(len(counts), 1, "no request after the STOP")
        self.assertEqual((result["terminal"], result["exit"]), ("STOPPED", 3))
        self.assertEqual(self.stages()[-1], "localize-translate")
        self.assertNotIn("localize-close", self.stages())

    def test_t15b_the_guard_is_cleared_after_close_and_after_an_exception(self):
        self.mod()
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        from test_modops_autonomy_supply import runner
        owned = ap.OwnedSession(self.run, self.downloads, self.mo2, "Synthetic", "1.6.1170")
        with owned:
            self.journal_obj, self.snapshot = owned.j, owned.p.snapshot
            result = owned.driver(query_once=self.durable_wire, wait=self.wait, runner=runner()).run()
            self.assertEqual(result["terminal"], "TRIAL_INSTALLED_AUDITED")
            self.assertIsNone(owned.guard)
            self.assertIsNone(owned.j.guard)

    # ---- consent and admission mid-run (T30)
    def test_t30_a_consent_change_mid_run_is_autonomy_disabled_before_the_next_stage(self):
        self.mod()
        def revoke(payload, rows):
            self.consent = "d" * 64
            return self.default_reply(rows)
        self.chat(revoke)
        self.go()
        last = self.rows()[-1]
        self.assertEqual((last["stage"], last["terminal"], last["code"]), ("localize-translate", "AUTONOMY_DISABLED", "AUTONOMY_DISABLED"))
        self.assertNotIn("localize-build", self.stages())

    def test_t30_the_guard_re_runs_the_policy_and_consent_comparison(self):
        owned = SimpleNamespace(j=SimpleNamespace(state={"policy_sha256": "a" * 64, "consent_sha256": "b" * 64}), p=SimpleNamespace(toolkit=ROOT))
        guard = ap.LocalizeGuard(owned)
        with mock.patch.object(ap.DownloadsDriver, "localize_gate_problem", return_value=None):
            guard.bindings()
        for problem in ("CONSENT_NOT_GRANTED", "POLICY_OR_CONSENT_CHANGED", "STATUS_UNREADABLE"):
            with mock.patch.object(ap.DownloadsDriver, "localize_gate_problem", return_value=problem):
                with self.assertRaises(ap.Stop) as raised:
                    guard.bindings()
                self.assertEqual((raised.exception.code, raised.exception.terminal), ("AUTONOMY_DISABLED", "AUTONOMY_DISABLED"))

    def test_t4_a_consent_change_between_export_and_build_is_queue_stale_and_a_hard_stop(self):
        self.mod()
        codes = []
        original = ap.LocalizeStages.classify
        def spy(stages, command, code, rep, info, refusals):
            codes.append((command, ap.LocalizeStages.codes(rep)))
            return original(stages, command, code, rep, info, refusals)
        def change(argv):
            if "build-trial-localization" in argv:
                self.consent = "e" * 64   # the fresh status no longer matches the queue's recorded hashes and the token
            return modops.main(argv)
        with mock.patch.object(ap.LocalizeStages, "classify", spy):
            self.go(main=change)
        build = self.rows("localize-build")[-1]
        self.assertEqual((build["terminal"], build["code"]), ("HARD_STOP", "AUTOPILOT_OUTCOME_UNLISTED"))
        self.assertTrue(any("TRIAL_LOCALIZATION_QUEUE_STALE" in c for command, c in codes if command == "build-trial-localization"), codes)
        self.assertNotIn("localize-close", self.stages())

    # ---- the formal baseline (T26)
    def test_t26_the_baseline_is_passed_explicitly_and_a_mismatch_is_a_listed_hard_stop_with_a_summary(self):
        self.mod()
        seen = []
        def wrong(argv):
            if "export-trial-localization" in argv:
                seen.append(list(argv))
                argv = list(argv)
                argv[argv.index("--formal-baseline-sha256") + 1] = "0" * 64
            return modops.main(argv)
        summary = self.root / "summary.json"
        env = {k: v for k, v in os.environ.items() if k.startswith("MODOPS_FORMAL")}
        result = self.go(main=wrong, report=summary)
        self.assertEqual(seen[0][seen[0].index("--formal-baseline-path") + 1], str(self.baseline))
        self.assertEqual({k: v for k, v in os.environ.items() if k.startswith("MODOPS_FORMAL")}, env, "no environment mutation")
        self.assertEqual(self.rows("localize-queue")[-1]["code"], "FORMAL_BASELINE_MISMATCH")
        self.assertIn(result["code"], ("FORMAL_BASELINE_MISMATCH",))
        written = json.loads(summary.read_bytes())
        self.assertEqual((written["terminal"], written["code"]), ("HARD_STOP", "FORMAL_BASELINE_MISMATCH"))
        self.assertNotIn("summary_error", result)

    # ---- the builder (T19)
    def test_t19_a_builder_produced_translated_invalid_for_validated_rows_is_a_hard_stop(self):
        self.mod()
        def invalid(argv):
            if "build-trial-localization" in argv:
                with mock.patch.object(modops, "validate_translation", return_value=["NO_CJK"]):
                    return modops.main(argv)
            return modops.main(argv)
        codes = []
        original = ap.LocalizeStages.classify
        def spy(stages, command, code, rep, info, refusals):
            codes.append((command, ap.LocalizeStages.codes(rep)))
            return original(stages, command, code, rep, info, refusals)
        with mock.patch.object(ap.LocalizeStages, "classify", spy):
            self.go(main=invalid)
        last = self.rows("localize-build")[-1]
        self.assertEqual((last["terminal"], last["code"]), ("HARD_STOP", "AUTOPILOT_OUTCOME_UNLISTED"))
        self.assertTrue(any("TRIAL_LOCALIZATION_TRANSLATED_INVALID" in c for command, c in codes if command == "build-trial-localization"), codes)

    def test_t19_a_part_edited_after_the_translate_stage_is_a_hard_stop(self):
        self.mod()
        def tamper(argv):
            if "build-trial-localization" in argv:
                translated = Path(argv[argv.index("--translated") + 1])
                lines = translated.read_bytes().decode("utf-8").splitlines()
                row = json.loads(lines[0])
                row["target"] = "已被改寫的目標文字"
                lines[0] = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                translated.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
            return modops.main(argv)
        self.go(main=tamper)
        last = self.rows("localize-build")[-1]
        self.assertEqual((last["terminal"], last["code"]), ("HARD_STOP", "AUTOPILOT_OUTCOME_UNLISTED"), "a tamper is never a not-admitted result")

    def test_l2f5_no_later_table_is_translated_once_one_is_left_incomplete(self):
        self.add(1, members={"Interface/Translations/Aa_english.txt": self.table(2), "Interface/Translations/Bb_english.txt": self.table(2, prefix="Greetings traveller number")})
        seen = []
        def fail_first(payload, rows):
            seen.append(rows[0]["source"])
            return self.default_reply(rows, message={"content": "no array"})
        self.chat(fail_first)
        self.go()
        self.assertEqual(len(self.docs("localize-translate")), 1, "the second table was never started")
        self.assertTrue(all(s.startswith("Hello") for s in seen), "no request carried a later table")
        self.assertNotIn("localize-build", self.stages())
        close = self.docs("localize-close")[0]
        self.assertEqual((close["state"], close["reason"]), ("NOT_ADMITTED", "TRANSLATION_INCOMPLETE"))
        self.assertNotIn("build-trial-localization", self.commands)

    def test_l1f1_a_stage_raising_the_closure_code_is_an_unlisted_outcome(self):
        self.mod()
        def raise_it(stages, prefix, number, table, queue):
            raise ap.Stop(ap.LOCALIZE_OWNER_ACTIVE, "DEFER", 4)
        with mock.patch.object(ap.LocalizeStages, "translate", raise_it):
            self.go()
        last = self.rows("localize-translate")[-1]
        self.assertEqual((last["terminal"], last["code"]), ("HARD_STOP", "AUTOPILOT_OUTCOME_UNLISTED"), "RunJournal._failure maps a closure-only code to an unlisted outcome")

    def test_t37_an_admitted_run_with_no_plan_item_scrubs_runs_no_stage_and_restores(self):
        os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
        before = model_env()
        seen = []
        original = ap.OwnedSession.__init__
        def spy(owned, *args, **kwargs):
            original(owned, *args, **kwargs)
            seen.append(model_env())
        with mock.patch.object(ap.OwnedSession, "__init__", spy):
            result = self.go()   # an empty downloads folder: nothing is eligible, no plan, no stage
        self.assertEqual(result["terminal"], "NOTHING_ELIGIBLE")
        self.assertFalse([s for s in self.stages() if s.startswith("localize-")])
        self.assertEqual(self.fake.chat_requests, [])
        self.assertNotIn("MODOPS_LLM_BASE_URL", seen[0])
        self.assertEqual(seen[0].get("MODOPS_NO_MODEL_CONFIG"), "1")
        self.assertEqual(model_env(), before)

    def test_t27_a_run_folder_inside_a_git_tree_is_refused_when_localization_is_admitted(self):
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)
        (self.root / "policy.json").write_bytes(ap.canonical(self.policy))
        with self.assertRaises(ap.Stop) as raised:
            ap.OwnedSession(repo / "run", self.downloads, self.mo2, "Synthetic", "1.6.1170")
        self.assertEqual(raised.exception.code, "AUTOPILOT_ROOT_OVERLAP")
        self.admitted = False
        ap.OwnedSession(repo / "run2", self.downloads, self.mo2, "Synthetic", "1.6.1170")   # inert while not admitted


import test_modops_localization_guard as guard_tests


class FormalBaselineArgsTests(guard_tests.GuardFixture):
    """T26: --formal-baseline-path and --formal-baseline-sha256 are read by the output guard, never from or into the environment."""

    def explicit(self, **over):
        raw = self.baseline.read_bytes()
        return dict(formal_baseline_path=str(self.baseline), formal_baseline_sha256=hashlib.sha256(raw).hexdigest(), **over)

    def test_t26_the_explicit_baseline_replaces_the_default_and_the_environment(self):
        other = self.tmp / "baseline-home" / "bound.json"
        other.write_bytes(json.dumps({"roots": [str(self.declared)]}).encode("utf-8"))
        with mock.patch.dict(os.environ):
            os.environ["MODOPS_FORMAL_SAVES_BASELINE"] = str(self.tmp / "absent.json")   # a default that would be a failure
            before = dict(os.environ)
            args = self.guard(formal_baseline_path=str(other), formal_baseline_sha256=hashlib.sha256(other.read_bytes()).hexdigest())
            self.assertEqual(dict(os.environ), before, "no environment mutation")
        self.assertTrue(args.audit_guarded)

    def test_t26_a_changed_digest_is_formal_baseline_mismatch(self):
        self.refused("TRIAL_LOCALIZATION_FORMAL_BASELINE_MISMATCH", formal_baseline_path=str(self.baseline), formal_baseline_sha256="0" * 64)

    def test_t26_an_unresolvable_path_or_half_a_pair_is_refused(self):
        self.refused("TRIAL_LOCALIZATION_FORMAL_BASELINE_UNCONFIGURED", formal_baseline_path=str(self.tmp / "nope.json"), formal_baseline_sha256="1" * 64)
        self.refused("TRIAL_LOCALIZATION_FORMAL_BASELINE_UNCONFIGURED", formal_baseline_path="relative.json", formal_baseline_sha256="1" * 64)
        self.refused("TRIAL_LOCALIZATION_FORMAL_BASELINE_ARGS", formal_baseline_path=str(self.baseline))
        self.refused("TRIAL_LOCALIZATION_FORMAL_BASELINE_ARGS", formal_baseline_sha256="1" * 64)
        self.refused("TRIAL_LOCALIZATION_FORMAL_BASELINE_ARGS", formal_baseline_path=str(self.baseline), formal_baseline_sha256="XYZ")

    def test_t27_an_automated_out_root_inside_a_git_tree_is_refused(self):
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        out = repo / "artifact"
        with mock.patch.object(modops, "automated_audit_context", return_value=([], [])):
            self.refused("TRIAL_LOCALIZATION_OUTPUT_IN_GIT_TREE", out_root=str(out), facts=str(self.inputs / "f.json"), sources=str(self.inputs), request=str(self.inputs / "r.json"))


class PrivacyGitTests(unittest.TestCase):
    """T27: r5 7.1 against real git directories, files and junctions."""

    def test_t27_run_roots_under_git_are_refused(self):
        guard = getattr(localization, "git_tree_problem", None)
        self.assertIsNotNone(guard, "tools/trial_localization.py must define git_tree_problem (r5 7.1)")
        with tempfile.TemporaryDirectory() as folder:
            base_dir = Path(folder).resolve()
            (base_dir / "repo" / ".git").mkdir(parents=True)
            (base_dir / "repo" / "deep" / "er").mkdir(parents=True)
            (base_dir / "worktree").mkdir()
            (base_dir / "worktree" / ".git").write_text("gitdir: ../repo/.git\n", encoding="utf-8")
            (base_dir / "clean").mkdir()
            self.assertIsNotNone(guard(base_dir / "repo" / "deep" / "er" / "out"))
            self.assertIsNotNone(guard(base_dir / "worktree" / "out"))
            self.assertIsNone(guard(base_dir / "clean" / "out"))
            self.assertIsNotNone(guard(ROOT / "private-evidence" / "out"), "the checkout itself")

    @staticmethod
    def link(link, target):
        import subprocess
        if os.name == "nt" and subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True).returncode == 0:
            return True
        try:
            os.symlink(target, link, target_is_directory=True)
            return True
        except (OSError, NotImplementedError):
            return False

    def test_t27_a_link_from_a_clean_folder_into_a_repository_subfolder_is_found_only_by_the_resolved_walk(self):
        with tempfile.TemporaryDirectory() as folder:
            base_dir = Path(folder).resolve()
            (base_dir / "repo" / ".git").mkdir(parents=True)
            (base_dir / "repo" / "deep").mkdir()
            (base_dir / "clean").mkdir()
            link = base_dir / "clean" / "link"
            if not self.link(link, base_dir / "repo" / "deep"):
                self.skipTest("no junction or symbolic link could be made here")
            self.assertFalse(os.path.lexists(link / "out" / ".git") or os.path.lexists(link / ".git"), "the spelled path has no .git entry of its own")
            self.assertEqual(localization.git_tree_problem(link / "out"), "GIT_ENTRY", "only the resolved walk sees the repository above the target")
            self.assertIsNone(localization.git_tree_problem(base_dir / "clean" / "out"))

    def test_t27_a_link_inside_a_repository_pointing_out_is_found_only_by_the_spelled_walk(self):
        with tempfile.TemporaryDirectory() as folder:
            base_dir = Path(folder).resolve()
            (base_dir / "repo" / ".git").mkdir(parents=True)
            (base_dir / "clean2").mkdir()
            link = base_dir / "repo" / "outlink"
            if not self.link(link, base_dir / "clean2"):
                self.skipTest("no junction or symbolic link could be made here")
            self.assertIsNone(localization.git_tree_problem(base_dir / "clean2" / "out"), "the resolved folder is clean")
            self.assertEqual(localization.git_tree_problem(link / "out"), "GIT_ENTRY", "only the spelled walk sees the repository above the link")


if __name__ == "__main__":
    unittest.main()
