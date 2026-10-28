"""G4a (DESIGN-G4 r5 4-5, repair 1): the four localization stages driven one by one over a real artifact store, a real fake loopback sidecar and a stubbed command.

The stage methods of ap.LocalizeStages are called directly: the export and build commands are replaced by a stand-in that writes the files a command would write, so
every sidecar, game, STOP, clock and evidence behaviour of a stage is exercised without a full pipeline (the pipeline rows are in test_modops_localize.py). No real
model server, MO2 instance, game, save, policy, amendment or consent is touched.
"""
import ast
import contextlib
import hashlib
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
from test_modops_localize_rights import NEW_SECTION

ap = base.ap
localization = modops.toolkit_sibling("trial_localization")
sysone = modops.toolkit_sibling("system_one_client")
ROOT = Path(__file__).resolve().parents[1]
FONT = {"schema": "modops.font-selection.v1", "config": "Interface/fontconfig_en.txt", "aliases": ["$ConsoleFont"]}
TABLE = "Interface/Translations/Mod_english.txt"
FULL_FONT = {"aliases": 1, "aliases_evaluated": 1, "aliases_not_evaluated": 0, "aliases_with_dependency_gaps": 0, "static_table_membership_all_present": True}


def rid(i, file=TABLE):
    return hashlib.sha1(f"{file.lower()}|$Key{i}".encode()).hexdigest()


def queue_row(i, source=None, file=TABLE):
    return {"id": rid(i, file), "profile": "Trial", "mod": "Mod One", "file": file, "file_sha256": "a" * 64, "key": f"$Key{i}",
            "source": source or f"Hello adventurer number {i}", "target": "", "issues": ["NO_CJK"]}


class StageUnit(base.SourceFixture):
    """A LocalizeStages without a pipeline: real Artifacts, real sidecar client, patched clock, owner census and guard."""

    def setUp(self):
        super().setUp()
        self.skew, self.busy, self.stop, self.formal_calls = [0.0], False, [], []
        real = time.monotonic
        for patch in (mock.patch.dict(os.environ), mock.patch.object(ap.time, "monotonic", side_effect=lambda: real() + self.skew[0])):
            patch.start()
            self.addCleanup(patch.stop)
        for name in [n for n in os.environ if n.upper().startswith("MODOPS_LLM_") or n.upper() in ("MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR")]:
            os.environ.pop(name)
        self.xor = self.root / "xor"
        (self.xor / "models").mkdir(parents=True)
        self.gguf = self.xor / "models" / "weights.gguf"
        self.gguf.write_bytes(b"synthetic weights")
        self.fake = FakeLlama(model_path=str(self.gguf)).start()
        self.addCleanup(self.fake.stop)
        self.settings = self.root / "settings.json"
        self.use_settings({"system_one_url": self.fake.url, "system_one_dir": str(self.xor)})
        self.rules = self.root / "rules.json"
        self.rules.write_bytes(b'{"schema": "modops.rules.v1"}')
        for patch in (mock.patch.object(modops, "LOCAL_SETTINGS", self.settings), mock.patch.object(modops, "RULES_FILE", str(self.rules))):
            patch.start()
            self.addCleanup(patch.stop)
        self.guard = SimpleNamespace(verify=self.verify, facts={"deadline_exceeded": False})
        raw = ap.canonical({"x": 1})
        s = object.__new__(ap.LocalizeStages)
        s.a, s.tl, s.sysone = self.store, localization, sysone
        s.client = s.identity = s.models_stat = s.queue_rows = None
        s.docs = {}
        s.audit_terminal = "TRIAL_INSTALLED_AUDITED"
        # AUTO-S0 repair (D6): the localization stages ask the entry contract of tools/autonomy.py right before their dispatch, with the preflight's own observers: owner activity,
        # the run's STOP controls and the formal-save check. The fixture's preflight answers them the way an idle, unstopped run does.
        self.formal_answers = ["UNCHANGED"]
        s.p = SimpleNamespace(owner_active=self.owner_active, policy=(raw, {"localization_font": dict(FONT)}),
                              snapshot={"amendment_section_sha256": NEW_SECTION, "code_paths": {"localization_admission": {"configured": True, "honoured": True, "reason": "ENABLED"}}},
                              formal=SimpleNamespace(configured=True, path=self.root / "baseline.json", raw=b"baseline"),
                              run=self.root / "run", launcher_stop=self.root / "launcher-stop", _formal_verify=self.formal_verify)
        s.o = SimpleNamespace(guard=self.guard, p=s.p)
        s.j = SimpleNamespace(_deadline=time.monotonic() + 7200, state={"policy_sha256": "a" * 64, "consent_sha256": "b" * 64, "started": "2026-10-19T00:00:00+00:00"})
        s.common_args = lambda rules_path, selection_path: []
        self.s = s

    def use_settings(self, values):
        self.settings.write_text(json.dumps(values), encoding="utf-8")

    def verify(self):
        if self.stop:
            raise ap.Stop("STOPPED", "STOPPED", 3)
        if time.monotonic() > self.s.j._deadline:
            self.guard.facts["deadline_exceeded"] = True

    def formal_verify(self, *, final):
        self.formal_calls.append(final)
        if self.formal_answers[0] == "CHANGED":
            raise ap.Stop("FORMAL_SAVE_CHANGED")
        return self.formal_answers[0]

    def owner_active(self):
        if isinstance(self.busy, Exception):
            raise self.busy
        return self.busy

    def reply(self, rows, targets=None, **over):
        content = json.dumps([{"id": r["id"], "target": (targets or {}).get(r["id"], "測試" + r["source"])} for r in rows], ensure_ascii=False)
        choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}
        choice["message"].update(over.pop("message", {}))
        choice.update(over)
        return 200, {"choices": [choice], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

    def doc(self, rel):
        return json.loads(self.store.read(rel))

    # ---- a queue evidence and its files, as the queue stage leaves them
    def stage_queue_files(self, rows, table_rows=None, rules=None):
        raw = localization.jsonl(rows)
        self.store.put("q/queue.jsonl", raw, "localize-queue")
        self.store.put("q/queue-manifest.json", ap.canonical({"stub": True}), "localize-queue")
        self.store.put("q/translation-rules.json", rules if rules is not None else self.rules.read_bytes(), "localize-queue")
        self.store.put("q/font-selection.json", ap.canonical(FONT), "localize-queue")
        files = []
        for row in rows:
            if not files or files[-1]["file"] != row["file"]:
                files.append({"file": row["file"], "rows": 0})
            files[-1]["rows"] += 1
        self.queue = {"queue": "q/queue.jsonl", "manifest": "q/queue-manifest.json", "tables": files}
        return self.queue

    def bound(self):
        self.s.bind_sidecar()
        self.s.docs["sidecar"] = {k: "x" for k in ("url",)}

    def translate(self, rows=None, number=1, prefix="s/00002-localize-translate"):
        rows = rows if rows is not None else [queue_row(i) for i in range(3)]
        queue = self.stage_queue_files(rows)
        if self.s.client is None:
            self.bound()
        table = queue["tables"][0]
        rel = self.s.translate(prefix, number, table, queue)
        return self.doc(rel)


class TranslateTests(StageUnit):
    def test_a_clean_table_is_validated_and_written_as_one_part(self):
        doc = self.translate()
        self.assertEqual((doc["state"], doc["validated"], doc["remaining"], doc["rows"]), ("TRANSLATED", 3, [], 3))
        part = self.store.read(doc["part"]).decode("utf-8").splitlines()
        self.assertEqual([json.loads(line)["id"] for line in part], [rid(i) for i in range(3)])
        self.assertTrue(all(json.loads(line)["target"].startswith("測試") for line in part))
        self.assertEqual(doc["part_sha256"], self.store.record(doc["part"])["sha256"])

    # ---- T12: nothing leaves loopback, no key, no Authorization header, no redirect
    def test_t12_no_authorization_header_whatever_the_environment_or_a_cloud_model_file_says(self):
        os.environ["MODOPS_LLM_API_KEY"] = "secret-key-never-sent"
        os.environ["MODOPS_LLM_BASE_URL"] = "https://api.example.invalid/v1"
        os.environ["CLAUDE_CODE_SUBSCRIPTION_MARKER"] = "claude-code:subscription"
        model = self.root / "model.json"
        model.write_text(json.dumps({"base_url": "https://api.example.invalid/v1", "model": "cloud", "remote": True, "api_key_dpapi": "AAAA"}), encoding="utf-8")
        self.bound()
        with mock.patch.object(modops, "MODEL_CONFIG", model), mock.patch.object(self.s, "model_environment_present", return_value=False):
            doc = self.translate()
        self.assertEqual(doc["state"], "TRANSLATED")
        chats = [headers for path, headers in self.fake.header_log if path == "/v1/chat/completions"]
        self.assertTrue(chats)
        for headers in chats:
            self.assertNotIn("authorization", headers)
            self.assertNotIn("proxy-authorization", headers)
        self.assertEqual({path for path, _ in self.fake.header_log}, {"/health", "/props", "/v1/chat/completions"}, "only the sidecar's own endpoints")
        for payload in self.fake.chat_requests:
            self.assertNotIn("secret-key-never-sent", json.dumps(payload))

    def test_t13_a_redirect_is_not_followed(self):
        elsewhere = FakeLlama().start()
        self.addCleanup(elsewhere.stop)
        self.fake.chat = lambda payload, rows: (302, {}, [("Location", elsewhere.url + "/v1/chat/completions")])
        doc = self.translate()
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "SIDECAR_LOST"))
        self.assertEqual(elsewhere.requests, [], "the redirect target was never contacted")

    # ---- T14
    def test_t14_every_part_of_the_server_identity_is_checked_between_tables(self):
        for label, change in (("model_path", lambda: setattr(self.fake, "model_path", str(self.xor / "models" / "other.gguf"))),
                              ("build_info", lambda: setattr(self.fake, "build_info", "b9999-other")),
                              ("n_ctx", lambda: setattr(self.fake, "n_ctx", 4096)),
                              ("gguf replaced in place", lambda: self.gguf.write_bytes(b"synthetic weights, replaced in place"))):
            with self.subTest(label):
                self.fake.model_path, self.fake.build_info, self.fake.n_ctx = str(self.gguf), "b11632-fake", 8192
                self.gguf.write_bytes(b"synthetic weights")
                self.s.client = None
                self.bound()
                self.fake.chat = lambda payload, rows, change=change: (change(), self.reply(rows))[1]
                doc = self.translate()
                self.assertEqual((doc["state"], doc["reason"], doc["part"]), ("NOT_ADMITTED", "SERVER_CHANGED", None), label)
                self.assertFalse([f for f in self.store.files if "localize-part" in f["path"] and f["path"].startswith("s/00002")], "a discarded table leaves no part")
                self.store.files[:] = [f for f in self.store.files if not f["path"].startswith("s/")]
                shutil.rmtree(self.run / "s", ignore_errors=True)

    def test_t14_props_failing_between_tables_is_sidecar_lost(self):
        def broken(payload, rows):
            self.fake.health = (503, {"error": "loading"})
            return self.reply(rows)
        self.fake.chat = broken
        doc = self.translate()
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "SIDECAR_LOST"))

    def test_t12_a_model_variable_that_appears_later_is_sidecar_identity(self):
        self.bound()
        os.environ["MODOPS_LLM_BASE_URL"] = "https://api.example.invalid/v1"
        doc = self.translate()
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "SIDECAR_IDENTITY"))
        self.assertEqual(self.fake.chat_requests, [])

    # ---- T15
    def test_t15_the_game_before_the_stage_between_stages_and_a_failed_census(self):
        for label, busy in (("game before the stage", True), ("failed census", ap.Stop("AUTOPILOT_PROCESS_CHECK_FAILED"))):
            with self.subTest(label):
                self.busy = busy
                doc = self.translate(prefix="s/" + label.replace(" ", "-"))
                self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "GAME_RUNNING"), label)
                self.assertEqual(self.fake.chat_requests, [])

    def test_t15_the_game_after_a_batch_stops_the_next_request(self):
        rows = [queue_row(i) for i in range(45)]
        calls = []
        def flip(payload, rows_):
            calls.append(len(rows_))
            self.busy = True
            return self.reply(rows_)
        self.fake.chat = flip
        doc = self.translate(rows)
        self.assertEqual(calls, [20])
        self.assertEqual((doc["state"], doc["reason"], doc["part"], doc["requests"]), ("NOT_ADMITTED", "GAME_RUNNING", None, 1))

    def test_t15_the_game_appearing_after_a_failing_reply_is_seen_before_the_retry(self):
        calls = []
        def fail_then_busy(payload, rows):
            calls.append(1)
            self.busy = True
            return self.reply(rows, message={"content": "not json"})
        self.fake.chat = fail_then_busy
        doc = self.translate()
        self.assertEqual((len(calls), doc["state"], doc["reason"]), (1, "NOT_ADMITTED", "GAME_RUNNING"))

    def test_t15b_a_stop_raises_before_the_next_request_and_beats_owner_activity(self):
        rows = [queue_row(i) for i in range(45)]
        calls = []
        def stop(payload, rows_):
            calls.append(1)
            self.stop.append(1)
            self.busy = True
            return self.reply(rows_)
        self.fake.chat = stop
        with self.assertRaises(ap.Stop) as raised:
            self.translate(rows)
        self.assertEqual((raised.exception.code, len(calls)), ("STOPPED", 1))

    # ---- T16 and the stage-local deadline (L2F1)
    def test_t16_a_retry_that_would_cross_the_deadline_is_not_sent(self):
        calls = []
        def slow(payload, rows):
            calls.append(1)
            self.skew[0] += 7200 - 100
            return self.reply(rows, message={"content": "not json"})
        self.fake.chat = slow
        doc = self.translate()
        self.assertEqual((doc["state"], doc["reason"], len(calls)), ("NOT_ADMITTED", "TIME_CAP", 1))

    def test_l1f2_a_deadline_crossed_after_the_part_is_written_is_time_cap(self):
        original = self.store.put
        def put(rel, raw, stage):
            result = original(rel, raw, stage)
            if "localize-part-" in rel:
                self.skew[0] += 7300
            return result
        with mock.patch.object(self.store, "put", put):
            doc = self.translate()
        self.assertEqual((doc["state"], doc["reason"], doc["part"]), ("NOT_ADMITTED", "TIME_CAP", None))

    def test_l2f1_an_overrun_is_charged_to_the_stage_that_overran(self):
        self.guard.facts["deadline_exceeded"] = True   # left behind by a previous stage's last check
        doc = self.translate()
        self.assertEqual(doc["state"], "TRANSLATED", "the stage starts with a clean fact and its own deadline")
        self.assertFalse(self.guard.facts["deadline_exceeded"])

    def test_t16_run_level_seconds_are_summed_from_the_listed_translate_evidence_and_cap_the_run(self):
        doc = self.translate()
        rel = "stages/00005-localize-translate/localize-translate.json"
        self.store.json(rel, dict(doc, seconds=ap.LOCALIZE_RUN_SECONDS), "localize-translate")
        self.assertEqual(self.s.run_seconds(), float(ap.LOCALIZE_RUN_SECONDS))
        doc = self.translate(prefix="s/again")
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "TIME_CAP"))

    # ---- T17, T18, T18b
    def test_t17_http_503_is_lost_and_a_timeout_with_health_ready_is_a_batch_failure(self):
        self.fake.chat = lambda payload, rows: (503, {"error": "busy"})
        self.assertEqual(self.translate()["reason"], "SIDECAR_LOST")
        def slow(payload, rows):
            time.sleep(0.6)
            return self.reply(rows)
        self.fake.chat = slow
        with mock.patch.object(ap, "LOCALIZE_REQUEST_SECONDS", 0.2), mock.patch.object(ap, "LOCALIZE_MARGIN_SECONDS", 0):
            doc = self.translate(prefix="s2/t")
        self.assertEqual((doc["state"], len(doc["remaining"])), ("TRANSLATED", 3))

    def test_t17_http_400_splits_and_a_one_row_400_is_a_row_failure(self):
        calls = []
        def picky(payload, rows):
            calls.append(len(rows))
            if len(rows) > 1:
                return 400, {"error": {"message": "too long"}}
            if rows[0]["source"].endswith(" 3"):
                return 400, {"error": {"message": "refused row"}}
            return self.reply(rows)
        self.fake.chat = picky
        doc = self.translate([queue_row(i) for i in range(4)])
        self.assertEqual((calls[0], 1 in calls, doc["validated"], len(doc["remaining"])), (4, True, 3, 1))

    def test_t18_malformed_oversize_foreign_and_duplicate_replies_are_row_failures_with_one_retry(self):
        bad = {"malformed": lambda rows: self.reply(rows, message={"content": "not json at all"}),
               "foreign id": lambda rows: (200, {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps([{"id": "foreign", "target": "測試x"}])}}]}),
               "duplicate id": lambda rows: (200, {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(
                   [{"id": rows[0]["id"], "target": "測試a"}, {"id": rows[0]["id"], "target": "測試b"}])}}]}),
               "oversize": lambda rows: (200, {"choices": [{"finish_reason": "stop", "message": {"content": "x" * (5 << 20)}}]}),
               "other finish reason": lambda rows: self.reply(rows, finish_reason="content_filter")}
        for label, make in bad.items():
            with self.subTest(label):
                replies = []
                def once(payload, rows, make=make):
                    replies.append(1)
                    return make(rows) if len(replies) == 1 else self.reply(rows)
                self.fake.chat = once
                doc = self.translate(prefix="s/" + label.replace(" ", "-"))
                self.assertEqual((doc["requests"], doc["validated"], doc["remaining"]), (2, 3, []), label)

    def test_t18_a_reply_failing_twice_leaves_the_rows_remaining_and_no_part(self):
        self.fake.chat = lambda payload, rows: self.reply(rows, message={"content": "no array"})
        doc = self.translate()
        self.assertEqual((doc["state"], len(doc["remaining"]), doc["part"], doc["requests"]), ("TRANSLATED", 3, None, 2))

    def test_t18b_a_reasoning_reply_is_sidecar_identity_at_the_first(self):
        for label, make in (("think block", lambda rows: self.reply(rows, message={"content": "<think>x</think>[]"})),
                            ("reasoning_content", lambda rows: self.reply(rows, message={"reasoning_content": "I think"}))):
            with self.subTest(label):
                self.fake.chat_requests.clear()
                self.fake.chat = lambda payload, rows, make=make: make(rows)
                doc = self.translate(prefix="s/" + label.replace(" ", "-"))
                self.assertEqual((doc["state"], doc["reason"], len(self.fake.chat_requests)), ("NOT_ADMITTED", "SIDECAR_IDENTITY", 1), label)

    def test_l2f3_finish_reason_length_is_a_retryable_batch_outcome_not_an_identity_verdict(self):
        calls = []
        def short(payload, rows):
            calls.append(len(rows))
            return self.reply(rows, finish_reason="length") if len(rows) > 1 else self.reply(rows)
        self.fake.chat = short
        doc = self.translate()
        self.assertEqual((doc["state"], doc["validated"], doc["remaining"]), ("TRANSLATED", 3, []))
        self.assertEqual(calls[0], 3)
        self.assertIn(1, calls, "the batch was split")
        self.fake.chat = lambda payload, rows: self.reply(rows, finish_reason="length")
        doc = self.translate(prefix="s/never")
        self.assertEqual((doc["state"], len(doc["remaining"])), ("TRANSLATED", 3), "a row that never fits ends remaining, never SIDECAR_IDENTITY")

    def test_l2f3_the_chat_config_template_names_the_budget_the_request_uses(self):
        budget = self.s.template()["max_tokens"]
        self.assertEqual((budget["cap"], budget["per_row"], budget["per_char"], budget["base"]),
                         (ap.LOCALIZE_TOKEN_CAP, ap.LOCALIZE_TOKENS_PER_ROW, ap.LOCALIZE_TOKENS_PER_CHAR, ap.LOCALIZE_TOKEN_BASE))
        row = [queue_row(0, "q" * 100)]
        self.assertEqual(ap.LocalizeStages.output_tokens(row), budget["per_row"] * 1 + budget["per_char"] * 100 + budget["base"])
        before = sysone.chat_config_sha256("m", "b", 1, self.s.template())
        with mock.patch.object(ap, "LOCALIZE_TOKENS_PER_CHAR", 3):
            changed = sysone.chat_config_sha256("m", "b", 1, self.s.template())
        self.assertNotEqual(before, changed, "the digest follows the budget the request is sized with")

    def test_l2f3_the_output_budget_follows_the_batch_characters_and_batches_are_sized_to_it(self):
        rows = [queue_row(0, "x" * 900)]
        self.translate(rows)
        self.assertEqual(self.fake.chat_requests[-1]["max_tokens"], ap.LocalizeStages.output_tokens(rows))
        self.assertGreater(self.fake.chat_requests[-1]["max_tokens"], 80 * 1 + 256, "more than the old per-row rule for a long row")
        self.assertEqual(ap.LOCALIZE_TOKEN_CAP, 4096)
        self.assertLessEqual(ap.LocalizeStages.output_tokens([queue_row(0, "y" * 8000)]), 4096)
        many = [queue_row(i, "z" * 1500) for i in range(6)]
        batches = list(self.s.batches(many))
        self.assertGreater(len(batches), 1)
        for batch in batches:
            self.assertLess(ap.LocalizeStages.output_tokens(batch) if len(batch) > 1 else 0, ap.LOCALIZE_TOKEN_CAP)
        self.assertEqual(sum(len(b) for b in batches), 6)

    # ---- T20 and L2F2
    def test_t20_every_validator_rule_leaves_the_row_remaining(self):
        self.rules.write_bytes(json.dumps({"schema": "modops.rules.v1", "glossary": {"Sword": "劍"}, "untranslatable": ["\\$\\w+"], "zhtw_terms": {"默認": "預設"}}).encode("utf-8"))
        bad = {"PLACEHOLDER": "測試劍", "SIMPLIFIED": "测试 {0} 剑 软件", "NO_CJK": "plain english {0}", "MAINLAND": "默認 {0} 劍", "WHITESPACE": " 測試劍 {0} ",
               "LENGTH_RATIO": "{0}測", "RAW_CONTROL": "測試劍 {0}\n行", "EMPTY": "  ", "GLOSSARY": "測試 {0} 刀",
               "LINE SEPARATOR": "測試劍 {0}\u2028行", "PARAGRAPH SEPARATOR": "測試劍 {0}\u2029行", "VERTICAL TAB": "測試劍 {0}\x0b行", "FORM FEED": "測試劍 {0}\x0c行",
               "NEXT LINE": "測試劍 {0}\x85行", "FILE SEPARATOR": "測試劍 {0}\x1c行", "NUL": "測試劍 {0}\x00行",
               "LONE SURROGATE": "測試劍 {0}\ud83d行", "LONE LOW SURROGATE": "測試劍 {0}\udc00行",
               "SOH": "測試劍 {0}\x01行", "BACKSPACE": "測試劍 {0}\x08行", "SO": "測試劍 {0}\x0e行", "ESC": "測試劍 {0}\x1b行", "US": "測試劍 {0}\x1f行", "DEL": "測試劍 {0}\x7f行"}
        for code, target in bad.items():
            with self.subTest(code):
                self.fake.chat = lambda payload, rows, t=target: self.reply(rows, targets={r["id"]: t for r in rows})
                row = queue_row(0, "Sword for {0} number")
                doc = self.translate([row], prefix="s/case%d" % list(bad).index(code))
                self.assertEqual((len(doc["remaining"]), doc["part"]), (1, None), code)

    def test_l2f2_the_line_predicate_is_the_one_the_table_decoder_applies(self):
        samples = ["ok", "測試", "a\u2028b", "a\u2029b", "a\x0bb", "a\x0cb", "a\x1cb", "a\x1db", "a\x1eb", "a\x85b", "a\nb", "a\rb", "a\r\nb", "a\x00b", "a\tb", "", " lead", "trail ", "a\ud83db", "a\udfffb"]
        for text in samples:
            with self.subTest(text=repr(text)):
                try:
                    raw = ("$k\t" + text + "\r\n").encode("utf-16-le")
                    rows = localization.decode_table(modops, b"\xff\xfe" + raw, "t")
                    round_trips = rows == [("$k", text)]
                except (modops.ModopsError, UnicodeEncodeError):
                    round_trips = False
                self.assertEqual(localization.value_line_ok(text), round_trips)

    def test_l3f0_the_adapter_accepts_exactly_what_the_build_accepts(self):
        """The class test (round 3): for a corpus of characters, a target is kept by the adapter exactly when the build's translated-row parse and validator accept it
        and the table decoder reads it back as one line; the oracle below is written from the planner-input and table rules, not from the shared predicate."""
        rules = modops.load_rules(self.write_rules({"schema": "modops.rules.v1", "glossary": {}, "untranslatable": []}))
        row = queue_row(0, "Sword for {0} number")
        corpus = ["", "ok", "\u2028", "\u2029", "\x85", "\ufeff", "\x7f", "\x80", "\x9f", "\ud83d", "\udc00", "\U0001f600", "\u00a0", "\u3000", "\u200b"] + ["%c" % c for c in range(32)]
        for number, char in enumerate(corpus):
            target = "測試劍 {0}" + char + "行"
            with self.subTest(char=repr(char)):
                try:
                    line = json.dumps({**row, "target": target}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    modops.plan_input("t", "translated row", data=line)
                    build_ok = True
                except (modops.ModopsError, UnicodeEncodeError):
                    build_ok = False
                build_ok = build_ok and not modops.validate_translation(row["source"], target, rules) and localization.value_line_ok(target)
                adapter_ok = localization.translated_row_problem(modops, row, target, rules, False) is None and localization.value_line_ok(target)
                self.assertEqual(adapter_ok, build_ok)
                self.fake.chat = lambda payload, rows, t=target: self.reply(rows, targets={r["id"]: t for r in rows})
                doc = self.translate([row], prefix="s/parity%d" % number)
                self.assertEqual(doc["validated"] == 1, build_ok)

    def test_t20_untranslatable_changed_and_glossary_are_validator_codes(self):
        loaded = modops.load_rules(self.write_rules({"schema": "modops.rules.v1", "glossary": {"Sword": "劍"}, "untranslatable": ["\\$\\w+"]}))
        self.assertIn("UNTRANSLATABLE_CHANGED", modops.validate_translation("$KEY", "測試", loaded))
        self.assertIn("GLOSSARY:Sword", modops.validate_translation("A Sword", "一把武器", loaded))
        self.assertEqual(modops.validate_translation("A Sword", "一把劍", loaded), [])

    def write_rules(self, rules):
        path = self.root / "rules-direct.json"
        path.write_bytes(json.dumps(rules).encode("utf-8"))
        return path


class QueueTests(StageUnit):
    """localize-queue with a stand-in export command."""

    def export(self, rows=None, *, gaps=(), skew=0.0, files=None, report=None, code=0):
        rows = [queue_row(i) for i in range(3)] if rows is None else rows
        def run_command(command, args, scratch, token):
            self.commands.append((command, list(args), token))
            out = Path(args[args.index("--out-root") + 1])
            out.mkdir()
            raw = localization.jsonl(rows)
            (out / "queue.jsonl").write_bytes(raw)
            sources = files if files is not None else [{"path": TABLE, "queued": len(rows)}]
            manifest = {"schema": localization.QUEUE, "queue": {"sha256": hashlib.sha256(raw).hexdigest()}, "accepted": False, "runtime_ready": False,
                        "inputs": {"personal_use": {"policy_sha256": "a" * 64, "consent_sha256": "b" * 64, "amendment_section_sha256": NEW_SECTION}},
                        "source_files": sources, "gaps": [{"code": g} for g in gaps]}
            (out / "manifest.json").write_bytes(ap.canonical(manifest))
            self.skew[0] += skew
            return (report or (0, {"status": "PASS", "findings": [{"code": "TRIAL_LOCALIZATION_SCOPE", "severity": "info", "subject": "", "detail": "", "rule": None}],
                                  "human_actions": []}))[0:2] + ("", "") if report else (code, {"status": "PASS", "findings": [
                {"code": "TRIAL_LOCALIZATION_SCOPE", "severity": "info", "subject": "", "detail": "", "rule": None}], "human_actions": []}, "", "")
        self.commands = []
        return mock.patch.object(self.s, "run_command", side_effect=run_command)

    def queue(self, prefix="s/00001-localize-queue"):
        return self.doc(self.s.queue(prefix))

    def test_a_queue_is_recorded_with_its_hashes_sidecar_and_tables(self):
        with self.export():
            doc = self.queue()
        self.assertEqual((doc["state"], doc["rows"], doc["tables"], doc["gaps"]), ("QUEUED", 3, [{"file": TABLE, "rows": 3}], []))
        self.assertEqual((doc["policy_sha256"], doc["consent_sha256"], doc["amendment_section_sha256"]), ("a" * 64, "b" * 64, NEW_SECTION))
        self.assertEqual(set(doc["sidecar"]), set(ap.LOCALIZE_SIDECAR_KEYS))
        self.assertEqual(doc["sidecar"]["weights_sha256"], sysone.model_files_sha256(str(self.xor / "models")))
        self.assertEqual(self.commands[0][2]["sidecar"], doc["sidecar"], "the token carries the sidecar identity")
        self.assertEqual(self.commands[0][2]["parts"], [])

    def test_queue_refuses_changed_or_corrupt_bound_font_selection(self):
        from test_modops_font_route import config_for, local_row, policy_with
        store = modops.toolkit_sibling("font_store")
        first = local_row({"Interface/a.swf": "a" * 64}, config_for("a.swf"), ident="first")
        second = local_row({"Interface/b.swf": "b" * 64}, config_for("b.swf"), ident="second")
        policy = policy_with([first, second])
        policy["localization_font"] = dict(FONT)
        self.s.p.policy = (b"synthetic", policy)
        self.s.p.font_row = "first"
        self.s.p.bound_font_row = lambda: ap.DownloadsPreflight.bound_font_row(self.s.p)
        with mock.patch.object(store, "store_root", return_value=self.root), mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", None):
            store.select(policy, "second")
            with self.assertRaises(ap.Stop) as changed:
                self.s.queue("s/font-changed")
            self.assertEqual(changed.exception.code, "FONT_SELECTION_CHANGED")
            (self.root / store.SELECTION).write_bytes(b"{")
            with self.assertRaises(ap.Stop) as corrupt:
                self.s.queue("s/font-corrupt")
            self.assertEqual(corrupt.exception.code, "FONT_SELECTION_UNKNOWN")

    def test_l2f2_a_stop_comes_before_the_font_policy_check_and_the_check_before_the_owner_observation(self):
        self.s.p.policy = (b"{}", {})
        self.stop.append(1)
        self.busy = True
        with self.assertRaises(ap.Stop) as raised:
            self.s.queue("s/00001-localize-queue")
        self.assertEqual(raised.exception.code, "STOPPED")
        self.stop.clear()
        doc = self.doc(self.s.queue("s/00002-localize-queue"))
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "FONT_SELECTION_MISSING"))

    def test_l2f2_a_passed_deadline_is_time_cap_before_the_missing_font_key(self):
        self.s.p.policy = (b"{}", {})
        self.skew[0] += 7300
        doc = self.doc(self.s.queue("s/00001-localize-queue"))
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "TIME_CAP"))

    def test_the_refusals_before_the_export_never_run_it(self):
        cases = {}
        def case(label, reason, prepare):
            cases[label] = (reason, prepare)
        case("model variable", "SIDECAR_IDENTITY", lambda: os.environ.update(MODOPS_LLM_BASE_URL="https://api.example.invalid/v1"))
        case("rules missing", "RULES_UNAVAILABLE", lambda: self.rules.unlink())
        case("rules malformed", "RULES_UNAVAILABLE", lambda: self.rules.write_bytes(b'{"schema": "modops.rules.v1",}'))
        case("rules wrong schema", "RULES_UNAVAILABLE", lambda: self.rules.write_bytes(b'{"schema": "other"}'))
        case("rules unknown key", "RULES_UNAVAILABLE", lambda: self.rules.write_bytes(b'{"schema": "modops.rules.v1", "nope": 1}'))
        case("font selection missing", "FONT_SELECTION_MISSING", lambda: setattr(self.s.p, "policy", (b"{}", {})))
        case("font selection missing with the owner active", "FONT_SELECTION_MISSING",   # L2F2: the policy fact comes before the owner observation
             lambda: (setattr(self, "busy", True), setattr(self.s.p, "policy", (b"{}", {}))))
        case("formal baseline", "FORMAL_BASELINE_UNCONFIGURED", lambda: setattr(self.s.p.formal, "configured", False))
        case("game running", "GAME_RUNNING", lambda: setattr(self, "busy", True))
        case("no folder", "SIDECAR_IDENTITY", lambda: self.use_settings({"system_one_url": self.fake.url}))
        case("folder without models", "SIDECAR_IDENTITY", lambda: self.use_settings({"system_one_url": self.fake.url, "system_one_dir": str(self.root)}))
        case("localhost", "SIDECAR_IDENTITY", lambda: self.use_settings({"system_one_url": self.fake.url.replace("127.0.0.1", "localhost"), "system_one_dir": str(self.xor)}))
        case("lan", "SIDECAR_IDENTITY", lambda: self.use_settings({"system_one_url": "http://192.168.1.5:30001", "system_one_dir": str(self.xor)}))
        case("remote", "SIDECAR_IDENTITY", lambda: self.use_settings({"system_one_url": "http://example.com:30001", "system_one_dir": str(self.xor)}))
        case("unreachable", "SIDECAR_UNAVAILABLE", lambda: self.use_settings({"system_one_url": "http://127.0.0.1:9", "system_one_dir": str(self.xor)}))
        case("not ready", "SIDECAR_UNAVAILABLE", lambda: setattr(self.fake, "health", (503, {"status": "loading"})))
        case("model outside the folder", "SIDECAR_IDENTITY", lambda: setattr(self.fake, "model_path", "C:/elsewhere/other.gguf"))
        for label, (reason, prepare) in cases.items():
            with self.subTest(label):
                self.setUp()   # a fresh fixture per case
                prepare()
                with self.export():
                    doc = self.queue()
                self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", reason), label)
                self.assertEqual(self.commands, [], label)
                self.assertEqual(self.fake.chat_requests, [])

    def test_a_refused_export_row_is_build_refused(self):
        stub = self.export(report=(3, {"status": "NEEDS_HUMAN", "findings": [], "human_actions": [{"code": "TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED", "text": ""}]}))
        with stub:
            doc = self.queue()
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "BUILD_REFUSED"))

    def test_l2f4_queue_empty_keeps_the_table_refused_gaps(self):
        with self.export(rows=[], files=[{"path": TABLE, "queued": 0}], gaps=("TABLE_REFUSED:ENCODING", "TABLE_REFUSED:FILE_LIMIT")):
            doc = self.queue()
        self.assertEqual((doc["state"], doc["reason"], doc["gaps"]), ("NOT_ADMITTED", "QUEUE_EMPTY", ["TABLE_REFUSED:ENCODING", "TABLE_REFUSED:FILE_LIMIT"]))
        self.s.docs["queue"] = doc
        close = self.doc(self.s.close("s/00009-localize-close"))
        self.assertIn("TABLE_REFUSED:ENCODING", close["gaps"])
        self.assertIn("LOCALIZATION_NOT_ADMITTED:QUEUE_EMPTY", close["gaps"])

    def test_l2f1_the_clock_after_the_export_and_after_the_last_write_is_time_cap(self):
        with self.export(skew=7300):
            doc = self.queue()
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "TIME_CAP"))
        self.assertFalse([f for f in self.store.files if f["path"].endswith("queue.jsonl")], "an overrun during the export writes no queue file")
        self.setUp()
        original = self.store.put
        def put(rel, raw, stage):
            result = original(rel, raw, stage)
            if rel.endswith("queue-manifest.json"):
                self.skew[0] += 7300
            return result
        with self.export(), mock.patch.object(self.store, "put", put):
            doc = self.queue(prefix="s/late")
        self.assertEqual((doc["state"], doc["reason"], doc["queue"]), ("NOT_ADMITTED", "TIME_CAP", None))

    def test_l2f1_an_overrun_of_the_queue_does_not_turn_the_next_stage_into_time_cap(self):
        original = self.s.write
        def write(prefix, stage, doc):
            rel = original(prefix, stage, doc)
            if stage == "localize-queue":
                self.skew[0] += 9000   # perform's own post-operation check would record the overrun now
                self.verify()
            return rel
        with self.export(), mock.patch.object(self.s, "write", write):
            doc = self.queue()
        self.assertEqual(doc["state"], "QUEUED")
        self.assertTrue(self.guard.facts["deadline_exceeded"])
        self.s.j._deadline = time.monotonic() + 7200
        translated = self.translate_after(doc)
        self.assertEqual(translated["state"], "TRANSLATED")

    def translate_after(self, queue_doc):
        queue = {"queue": queue_doc["queue"], "manifest": queue_doc["manifest"], "tables": queue_doc["tables"]}
        self.s.client = None
        self.s.bind_sidecar()
        rel = self.s.translate("s/00002-localize-translate", 1, queue["tables"][0], queue)
        return self.doc(rel)


class BuildTests(StageUnit):
    def prepare(self, count=3, *, manifest=None, report=None, code=3, tamper=None, skew=0.0):
        rows = [queue_row(i) for i in range(count)]
        queue = self.stage_queue_files(rows)
        self.s.docs["queue"] = dict(queue, state="QUEUED")
        doc = self.translate(rows, prefix="s/00002-localize-translate")
        self.assertEqual(doc["state"], "TRANSLATED")
        self.parts = [doc]
        self.commands = []
        def run_command(command, args, scratch, token):
            self.commands.append((command, list(args), token))
            out = Path(args[args.index("--out-root") + 1])
            (out / "Interface" / "Translations").mkdir(parents=True)
            (out / "Interface" / "Translations" / "Mod_english.txt").write_bytes(b"merged")
            data = {"accepted": False, "runtime_ready": False, "label": "QUALITY_UNVERIFIED", "basis": "OWNER_PERSONAL_USE", "activated": False,
                    "status": "BUILT_UNVERIFIED", "font_target_coverage": {"summary": dict(FULL_FONT, static_table_membership_all_present=False)}}
            data.update(manifest or {})
            (out / "manifest.json").write_bytes(ap.canonical(data))
            self.skew[0] += skew
            if tamper:
                tamper(args)
            info = [{"code": "TRIAL_LOCALIZATION_SCOPE", "severity": "info", "subject": "", "detail": "", "rule": None}]
            return code, report or {"status": "NEEDS_HUMAN", "findings": info, "human_actions": [{"code": "TRIAL_LOCALIZATION_UNACCEPTED", "text": ""}]}, "", ""
        return mock.patch.object(self.s, "run_command", side_effect=run_command)

    def build(self, prefix="s/00003-localize-build"):
        return self.doc(self.s.build(prefix, self.s.docs["queue"], self.parts))

    def test_the_token_carries_the_recorded_parts_and_the_assembly(self):
        with self.prepare():
            doc = self.build()
        token = self.commands[0][2]
        part = self.parts[0]
        self.assertEqual(token["parts"], [{"name": part["part"], "sha256": part["part_sha256"], "lines": 3}])
        self.assertEqual(token["translated_sha256"], hashlib.sha256(self.store.read(part["part"])).hexdigest())
        self.assertEqual((doc["state"], doc["reason"], doc["label"]), ("NOT_ADMITTED", "FONT_NOT_QUALIFIED", "QUALITY_UNVERIFIED"))

    def test_t25_built_only_from_static_membership_and_a_clean_summary(self):
        for label, summary, state, reason in (("all present", FULL_FONT, "BUILT", None),
                                              ("missing code point", dict(FULL_FONT, static_table_membership_all_present=False), "NOT_ADMITTED", "FONT_NOT_QUALIFIED"),
                                              ("unresolved alias", dict(FULL_FONT, aliases_not_evaluated=1), "NOT_ADMITTED", "FONT_NOT_QUALIFIED"),
                                              ("dependency gap", dict(FULL_FONT, aliases_with_dependency_gaps=1), "NOT_ADMITTED", "FONT_NOT_QUALIFIED"),
                                              ("no summary", None, "NOT_ADMITTED", "FONT_NOT_QUALIFIED")):
            with self.subTest(label):
                self.setUp()
                with self.prepare(manifest={"font_target_coverage": {"summary": summary} if summary is not None else {}}):
                    doc = self.build()
                self.assertEqual((doc["state"], doc["reason"]), (state, reason), label)
                if state == "BUILT":
                    self.s.docs["queue"].update(gaps=[])
                    self.s.docs["build"] = doc
                    close = self.doc(self.s.close("s/00004-localize-close"))
                    self.assertEqual((close["state"], close["reason"]), ("BUILT_NOT_INSTALLED", None))
                    self.assertIn("LOCALIZATION_BUILT_NOT_INSTALLED:QUALITY_UNVERIFIED", close["gaps"])
                    self.assertTrue(any(f["path"].endswith("/artifact/manifest.json") for f in doc["files"]))

    def test_the_builder_rows_of_the_closed_table(self):
        info = [{"code": "TRIAL_LOCALIZATION_SCOPE", "severity": "info", "subject": "", "detail": "", "rule": None}]
        for label, report, code, outcome in (
                ("unqualified trial", {"status": "NEEDS_HUMAN", "findings": [], "human_actions": [{"code": "TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED", "text": ""}]}, 3, "BUILD_REFUSED"),
                ("file folder clash", {"status": "NEEDS_HUMAN", "findings": [], "human_actions": [{"code": "TRIAL_LOCALIZATION_FILE_FOLDER_CLASH", "text": ""}]}, 3, "BUILD_REFUSED"),
                ("translated invalid", {"status": "NEEDS_HUMAN", "findings": [], "human_actions": [{"code": "TRIAL_LOCALIZATION_TRANSLATED_INVALID", "text": ""}]}, 3, "HARD_STOP"),
                ("font corpus", {"status": "NEEDS_HUMAN", "findings": [], "human_actions": [{"code": "TRIAL_LOCALIZATION_FONT_CORPUS", "text": ""}]}, 3, "HARD_STOP"),
                ("translated changed", {"status": "FAIL", "findings": [{"code": "TRIAL_LOCALIZATION_TRANSLATED_CHANGED", "severity": "error", "subject": "", "detail": "", "rule": None}], "human_actions": []}, 1, "HARD_STOP"),
                ("incomplete with nothing remaining", {"status": "NEEDS_HUMAN", "findings": [], "human_actions": [{"code": "TRIAL_LOCALIZATION_TRANSLATION_INCOMPLETE", "text": ""}]}, 3, "HARD_STOP"),
                ("queue stale", {"status": "FAIL", "findings": [{"code": "TRIAL_LOCALIZATION_QUEUE_STALE", "severity": "error", "subject": "", "detail": "", "rule": None}], "human_actions": []}, 1, "HARD_STOP"),
                ("exit zero", {"status": "PASS", "findings": info, "human_actions": []}, 0, "HARD_STOP")):
            with self.subTest(label):
                self.setUp()
                with self.prepare(report=report, code=code):
                    if outcome == "HARD_STOP":
                        with self.assertRaises(ap.Stop) as raised:
                            self.build()
                        self.assertEqual((raised.exception.code, raised.exception.terminal), ("AUTOPILOT_OUTCOME_UNLISTED", "HARD_STOP"), label)
                    else:
                        self.assertEqual(self.build()["reason"], outcome)

    def test_a_part_edited_after_the_translate_stage_is_never_built(self):
        def tamper(args):
            pass
        with self.prepare(tamper=tamper):
            self.store.path(self.parts[0]["part"]).write_bytes(b"changed")
            with self.assertRaises(ap.Stop) as raised:
                self.build()
        self.assertEqual(raised.exception.code, "AUTOPILOT_FILE_CHANGED")
        self.assertEqual(self.commands, [])

    def test_translation_incomplete_never_runs_the_builder(self):
        with self.prepare():
            self.parts[0] = dict(self.parts[0], remaining=["x"], part=None, part_sha256=None)
            doc = self.build()
        self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "TRANSLATION_INCOMPLETE"))
        self.assertEqual(self.commands, [])

    def test_l2f1_the_clock_after_the_builder_and_after_the_artifact_copies_is_time_cap(self):
        with self.prepare(skew=7300):
            self.assertEqual(self.build()["reason"], "TIME_CAP")
        self.setUp()
        original = self.store.put
        def put(rel, raw, stage):
            result = original(rel, raw, stage)
            if "/artifact/" in rel:
                self.skew[0] += 7300
            return result
        with self.prepare(), mock.patch.object(self.store, "put", put):
            doc = self.build(prefix="s/late")
        self.assertEqual((doc["state"], doc["reason"], doc["files"]), ("NOT_ADMITTED", "TIME_CAP", []))

    def test_l2f1_the_close_stage_has_its_own_final_check(self):
        self.s.docs["queue"] = dict(state="QUEUED", reason=None, gaps=[])
        self.s.docs["build"] = dict(state="BUILT", reason=None)
        self.skew[0] += 0
        self.s.j._deadline = time.monotonic() - 1
        close = self.doc(self.s.close("s/00004-localize-close"))
        self.assertEqual((close["state"], close["reason"]), ("NOT_ADMITTED", "TIME_CAP"))
        self.assertIn("LOCALIZATION_NOT_ADMITTED:TIME_CAP", close["gaps"])


class ClassificationTests(unittest.TestCase):
    """T23: the closed (exit, code) tables, and L2F0: every HARD_STOP code the stages can raise is a listed summary code."""

    def rep(self, status, findings=(), human=()):
        return {"status": status, "findings": [{"code": c, "severity": "error" if c.startswith("E_") else "info", "subject": "", "detail": "", "rule": None} for c in findings],
                "human_actions": [{"code": c, "text": ""} for c in human]}

    def test_t23_the_export_table(self):
        stages = object.__new__(ap.LocalizeStages)
        info = {"TRIAL_LOCALIZATION_SCOPE", "TRIAL_LOCALIZATION_FONT_SCOPE"}
        refusals = {"TRIAL_LOCALIZATION_TRIAL_UNQUALIFIED": "BUILD_REFUSED", "TRIAL_LOCALIZATION_FILE_FOLDER_CLASH": "BUILD_REFUSED"}
        self.assertIsNone(stages.classify("export-trial-localization", 0, self.rep("PASS", ["TRIAL_LOCALIZATION_SCOPE"]), info, refusals))
        self.assertIsNone(stages.classify("export-trial-localization", 0, self.rep("PASS", ["TRIAL_LOCALIZATION_SCOPE", "TRIAL_LOCALIZATION_FONT_SCOPE"]), info, refusals))
        for code in refusals:
            self.assertEqual(stages.classify("export-trial-localization", 3, self.rep("NEEDS_HUMAN", human=[code]), info, refusals), "BUILD_REFUSED")
        for label, args in (("unlisted exit", (1, self.rep("FAIL", ["E_OTHER"]))), ("unlisted human", (3, self.rep("NEEDS_HUMAN", human=["TRIAL_LOCALIZATION_OTHER"]))),
                            ("unlisted finding", (0, self.rep("PASS", ["SOMETHING_ELSE"]))), ("two human", (3, self.rep("NEEDS_HUMAN", human=list(refusals))))):
            with self.subTest(label), self.assertRaises(ap.Stop) as raised:
                stages.classify("export-trial-localization", *args, info, refusals)
            self.assertEqual((raised.exception.code, raised.exception.terminal), ("AUTOPILOT_OUTCOME_UNLISTED", "HARD_STOP"))
        with self.assertRaises(ap.Stop) as mismatch:
            stages.classify("export-trial-localization", 1, self.rep("FAIL", ["TRIAL_LOCALIZATION_FORMAL_BASELINE_MISMATCH"]), info, refusals)
        self.assertEqual((mismatch.exception.code, mismatch.exception.terminal), ("FORMAL_BASELINE_MISMATCH", "HARD_STOP"))

    def test_t23_the_accepted_build_row(self):
        accepted = self.rep("NEEDS_HUMAN", ["TRIAL_LOCALIZATION_SCOPE", "TRIAL_LOCALIZATION_FONT_SCOPE", "TRIAL_LOCALIZATION_INLINE_SELECTION"], ["TRIAL_LOCALIZATION_UNACCEPTED"])
        self.assertIsNone(ap.LocalizeStages.accept_build(accepted))
        with self.assertRaises(ap.Stop):
            ap.LocalizeStages.accept_build(self.rep("NEEDS_HUMAN", ["TRIAL_LOCALIZATION_OTHER"], ["TRIAL_LOCALIZATION_UNACCEPTED"]))

    def test_l2f0_every_hard_stop_code_the_stages_raise_is_a_listed_summary_code(self):
        tree = ast.parse((ROOT / "tools/autopilot.py").read_text("utf-8"))
        raised = set()
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in ("LocalizeStages", "LocalizeGuard"):
                for call in ast.walk(node):
                    if isinstance(call, ast.Call) and getattr(call.func, "id", None) == "Stop" and call.args and isinstance(call.args[0], ast.Constant):
                        raised.add(call.args[0].value)
        self.assertTrue(raised)
        self.assertEqual(raised - ap.LOCALIZE_HARD_STOP_CODES - {"AUTONOMY_DISABLED"}, set(), "a code the stages raise is missing from LOCALIZE_HARD_STOP_CODES")
        self.assertEqual((ap.LOCALIZE_HARD_STOP_CODES | {"AUTONOMY_DISABLED"}) - set(ap.SUMMARY_CODES), set(), "and each is a summary code the run summary can carry")
        launcher = (ROOT / "tools/Launcher/AutopilotRun.cs").read_text("utf-8-sig")
        for code in ap.LOCALIZE_HARD_STOP_CODES:
            self.assertIn('"' + code + '"', launcher, code + " is mirrored in the launcher's list")

    def test_l1f0_the_bound_baseline_is_rehashed_before_each_command_and_a_change_is_its_own_code(self):
        """Round 4: common_args (used before the export and before the build) stops FORMAL_BASELINE_MISMATCH itself on a changed, malformed, missing or replaced baseline,
        so no other refusal of the command can hide it."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "b.json"
        good = b'{"roots": ["C:/x"]}'
        path.write_bytes(good)
        ticks = []
        formal = SimpleNamespace(configured=True, path=path, raw=good, check=lambda: ticks.append(1))
        fake = SimpleNamespace(trial=SimpleNamespace(args=lambda audit: ["--audit"], install={"path": "r"}), p=SimpleNamespace(formal=formal))
        with mock.patch.object(modops, "tf_read", wraps=modops.tf_read) as read:
            args = ap.LocalizeStages.common_args(fake, Path("rules.json"), Path("sel.json"))
        self.assertEqual([call.args[1:3] for call in read.call_args_list], [(path, modops.TF_JSON_LIMIT)], "the same bounded read as FormalSaves.verify")
        self.assertEqual(args[args.index("--formal-baseline-sha256") + 1], hashlib.sha256(good).hexdigest())
        self.assertTrue(ticks, "the read runs under the run's deadline tick, as FormalSaves.verify does")
        for label, change in (("changed", lambda: path.write_bytes(good + b" ")), ("not JSON", lambda: path.write_bytes(b"not json")),
                              ("empty roots", lambda: path.write_bytes(b'{"roots": []}')), ("missing", lambda: path.unlink()),
                              ("over the bounded read limit", lambda: path.write_bytes(b" " * (modops.TF_JSON_LIMIT + 1)))):
            with self.subTest(label):
                path.write_bytes(good)
                change()
                with self.assertRaises(ap.Stop) as stop:
                    ap.LocalizeStages.common_args(fake, Path("rules.json"), Path("sel.json"))
                self.assertEqual(stop.exception.code, "FORMAL_BASELINE_MISMATCH")
        # a stop raised by the run's tick during the read (the owner's Stop, a deadline) is the run's own verdict and is never turned into a baseline mismatch
        path.write_bytes(good)

        def stopped():
            raise ap.Stop("STOPPED", "STOPPED", 3)
        fake.p.formal.check = stopped
        with self.assertRaises(ap.Stop) as stop:
            ap.LocalizeStages.common_args(fake, Path("rules.json"), Path("sel.json"))
        self.assertEqual((stop.exception.code, stop.exception.terminal, stop.exception.exit_code), ("STOPPED", "STOPPED", 3))

    def test_l2f0_a_summary_document_carries_the_formal_baseline_mismatch_code(self):
        result = {"phase": "FINAL", "terminal": "HARD_STOP", "exit": 1, "code": "FORMAL_BASELINE_MISMATCH", "runtime": "NOT_RUN", "finalized": True, "run_reusable": False,
                  "formal_saves": {"status": "PASS"}, "formal_baseline_source": "checkout"}
        self.assertEqual(ap.summary_document(result)["code"], "FORMAL_BASELINE_MISMATCH")


class CollectTests(unittest.TestCase):
    """L2F4 / carried L0F2: the file-count and total-byte skips of the automated export, over a minimal receipt-shaped context."""

    def context(self, tmp, tables):
        mod = {"id": "c1", "folder": "M", "path": Path(tmp) / "M", "dirs": [], "inventory": {}}
        for name, body in tables.items():
            rel = f"Interface/Translations/{name}_english.txt"
            path = mod["path"].joinpath(*rel.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            mod["inventory"][rel] = (len(body), hashlib.sha256(body).hexdigest())
        return {"verified": [mod], "doc": {"profile": {"enabled": ["M"]}}, "receipt": {"modlist_priority": ["M"], "profile": {"name": "T"}}, "hashes": [1 << 30],
                "declared": {"candidates": {"c1": {"rights": {"translate": "unknown", "modify": "unknown", "evidence": []}}}}}

    def table(self, n, pad=0):
        return b"\xff\xfe" + (f"$K{n}\tHello number {n}\r\n" + ("; padding\r\n" * pad)).encode("utf-16-le")

    PERSONAL = {"inputs": {}, "token": {}}

    def collect(self, tables, **limits):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            for name, value in limits.items():
                stack.enter_context(mock.patch.object(localization, name, value))
            rows, files, _, gaps, _, _ = localization.collect(modops, self.context(tmp, tables), {"untranslatable": [], "glossary": {}, "zhtw_terms": {}}, None, self.PERSONAL)
        return rows, files, gaps

    def test_more_tables_than_the_file_limit_keep_the_first_and_record_one_gap(self):
        tables = {name: self.table(i) for i, name in enumerate(("Aa", "Bb", "Cc", "Dd"))}
        rows, files, gaps = self.collect(tables, MAX_FILES=2)
        self.assertEqual(sorted({r["file"].split("/")[-1] for r in rows}), ["Aa_english.txt", "Bb_english.txt"])
        self.assertEqual([g for g in gaps if g["code"].startswith("TABLE_REFUSED")], [{"code": "TABLE_REFUSED:FILE_COUNT", "strings": 2}])

    def test_tables_past_the_total_byte_limit_are_skipped_with_a_gap(self):
        tables = {name: self.table(i, pad=40) for i, name in enumerate(("Aa", "Bb", "Cc"))}
        size = len(self.table(0, 40))
        rows, files, gaps = self.collect(tables, LIMIT=size * 2 + 10)
        self.assertEqual(sorted(f["state"] for f in files), ["QUEUED", "QUEUED", "TABLE_REFUSED"])
        self.assertEqual([g["code"] for g in gaps], ["TABLE_REFUSED:LIMIT"])
        self.assertEqual(len(rows), 2)

    def test_a_table_over_the_file_size_limit_is_skipped_and_the_rest_queue(self):
        rows, files, gaps = self.collect({"Aa": self.table(1, pad=100), "Bb": self.table(2)}, FILE_LIMIT=300)
        self.assertEqual([g["code"] for g in gaps], ["TABLE_REFUSED:FILE_LIMIT"])
        self.assertEqual(len(rows), 1)

    def test_decode_refusals_are_skipped_as_gaps_and_the_rest_queue(self):
        tables = {"Aa": self.table(1), "Latin": b"$A\t\x80\x81 broken utf8\n", "Dup": b"$A\tone\n$a\ttwo\n", "Shape": b"no tab in this line\n"}
        rows, files, gaps = self.collect(tables)
        self.assertEqual(sorted(g["code"] for g in gaps), ["TABLE_REFUSED:ENCODING", "TABLE_REFUSED:TABLE_KEY", "TABLE_REFUSED:TABLE_SHAPE"])
        self.assertEqual(len(rows), 1)

    def test_without_the_basis_the_same_limits_still_fail(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(localization, MAX_FILES=1):
            with self.assertRaises(modops.ModopsError) as raised:
                localization.collect(modops, self.context(tmp, {"Aa": self.table(1), "Bb": self.table(2)}), {"untranslatable": []}, None, None)
        self.assertEqual(raised.exception.code, "TRIAL_LOCALIZATION_LIMIT")


class BoundaryTests(StageUnit):
    """AUTO-S0 repair D6 (review S0-1): the translate and build stages ask the localization_write entry of tools/autonomy.py right before their dispatch, with the preflight's own
    observers. A refusal leaves no request to the sidecar and no builder command."""
    prepare = BuildTests.prepare
    build = BuildTests.build

    def asked(self):
        entries = []
        real = ap.stage_decision

        def spy(owned, entry, **kwargs):
            entries.append(entry)
            return real(owned, entry, **kwargs)
        patch = mock.patch.object(ap, "stage_decision", spy)
        patch.start()
        self.addCleanup(patch.stop)
        return entries

    def only_the_contract_sees_the_owner(self):
        """The owner is active for the entry contract's own observer and idle for every other check of the stage: a guard that is missing or does not block lets the stage run."""
        import sys as _sys

        def visible():
            frame = _sys._getframe(1)
            while frame is not None:
                if frame.f_code.co_name == "stage_decision":
                    return True
                frame = frame.f_back
            return False
        self.s.p.owner_active = visible

    def test_translate_asks_the_entry_once_before_its_first_request(self):
        entries = self.asked()
        doc = self.translate()
        self.assertEqual((doc["state"], doc["validated"]), ("TRANSLATED", 3))
        self.assertEqual(entries, ["localization_write"])
        self.assertEqual(self.formal_calls, [False], "the formal saves are read once, immediately before the dispatch")

    def test_owner_activity_at_the_translate_boundary_ends_not_admitted_with_zero_requests(self):
        entries = self.asked()
        self.only_the_contract_sees_the_owner()
        doc = self.translate()
        self.assertEqual((doc["state"], doc["reason"], doc["part"], doc["requests"]), ("NOT_ADMITTED", "GAME_RUNNING", None, 0))
        self.assertEqual(self.fake.chat_requests, [])
        self.assertEqual(self.formal_calls, [], "an active owner is a deferral: the saves are not hashed")
        self.assertEqual(entries, ["localization_write"])

    def test_a_stop_a_withdrawn_path_and_a_changed_formal_save_refuse_before_any_request(self):
        for label, code, arrange in (("withdrawn", "AUTONOMY_DISABLED", lambda: self.s.p.snapshot["code_paths"]["localization_admission"].update(honoured=False, reason="CONSENT_NOT_GRANTED")),
                                     ("formal save", "FORMAL_SAVE_CHANGED", lambda: self.formal_answers.__setitem__(0, "CHANGED")),
                                     ("stop", "STOPPED", lambda: ((self.root / "run").mkdir(exist_ok=True), (self.root / "run" / "STOP").write_bytes(b"stop")))):
            with self.subTest(label):
                self.setUp()
                arrange()
                with self.assertRaises(ap.Stop) as raised:
                    self.translate()
                self.assertEqual(raised.exception.code, code)
                self.assertEqual(self.fake.chat_requests, [])

    def test_build_asks_the_entry_and_owner_activity_runs_no_builder(self):
        with self.prepare() as builder:
            entries = self.asked()
            self.only_the_contract_sees_the_owner()
            doc = self.build()
            self.assertEqual((doc["state"], doc["reason"]), ("NOT_ADMITTED", "GAME_RUNNING"))
            self.assertEqual(self.commands, [])
            self.assertEqual(entries, ["localization_write"])
            builder.assert_not_called()

    def test_build_with_no_activity_asks_the_entry_once_and_runs_the_builder(self):
        with self.prepare(manifest={"font_target_coverage": {"summary": FULL_FONT}}):
            entries = self.asked()
            doc = self.build()
            self.assertEqual(doc["state"], "BUILT")
            self.assertEqual(len(self.commands), 1)
            self.assertEqual(entries, ["localization_write"])


if __name__ == "__main__":
    unittest.main()
