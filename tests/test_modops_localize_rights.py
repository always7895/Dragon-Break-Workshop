"""G4a (DESIGN-G4 r5 3): the owner's personal-use basis for machine translation.

Rows T3, T3a-c, T3d, T4, T5, T6, T9, T10 and T33 of the design, plus the carried rows L0F0 (the assembly of the translated rows) and L0F2 (tables skipped as gaps).
Everything is synthetic: invented policies, snapshots, amendment digests and translation tables in temporary folders. The real
docs/AUTONOMY-AMENDMENT.md and config/autonomy-policy.json are never edited or copied here. The committed policy is only read (committed_policy() goes through the real
load_policy), and the amendment is only read by the one test that pins the clause bytes to CLAUSE_SHA256; every other test uses a stand-in clause text."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import private_only
from mo2fixture import modops

autonomy = modops.toolkit_sibling("autonomy")
localization = modops.toolkit_sibling("trial_localization")
ROOT = Path(__file__).resolve().parents[1]

# AUTO-S0 (2026-10-24): the clause block as worded in the reviewed r2 section (AMENDMENT-DRAFT.r2.md, review-2 PASS): one line per numbered condition, a blank line before the next
# top-level bullet. The conditions are the same; the bytes are not (the G4a text was 2184 bytes, 17c37fb3...).
CLAUSE_SHA256 = "f9afea678f54bf25b278ef4eaedfe218dad611012af00e34a403f515d75293ba"   # the expected hash of the reviewed clause bytes; the bytes are not here
CLAUSE_LENGTH = 2135
FIXTURE_CLAUSE = "  - **Personal-use machine translation** (fixture text, not the reviewed clause)\n"
NEW_SECTION = hashlib.sha256(b"## Autonomy amendment\n" + FIXTURE_CLAUSE.encode()).hexdigest()      # a fixture section digest the code pins in these tests
OLD_SECTION = hashlib.sha256(b"## Autonomy amendment\n").hexdigest()                                   # the committed (clause-free) section
LATER_SECTION = hashlib.sha256(b"## Autonomy amendment\n" + FIXTURE_CLAUSE.encode() + b"  - a later edit\n").hexdigest()
CONSENT = "c" * 64


_REAL_LOAD_POLICY = autonomy.load_policy   # the tests below patch autonomy.load_policy; the committed file is always read through the real one


def committed_policy():
    raw, policy = _REAL_LOAD_POLICY(ROOT / autonomy.POLICY_PATH)
    return raw, copy.deepcopy(policy)


def personal_policy(**rights):
    _, policy = committed_policy()
    policy["rights"]["personal_use_translation"] = True
    policy["rights"].update(rights)
    return policy


def encode(policy):
    return json.dumps(policy, sort_keys=True, separators=(",", ":")).encode("utf-8")


def snapshot(policy_raw, *, section=NEW_SECTION, bound=True, honoured=True, reason="ENABLED"):
    return {"policy_sha256": hashlib.sha256(policy_raw).hexdigest(), "consent_sha256": CONSENT, "amendment_bound": bound,
            "amendment_section_sha256": section,
            "code_paths": {"localization_admission": {"configured": honoured, "honoured": honoured, "reason": reason}}}


def pinned(*sections):
    return mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset(sections))


def assert_committed_state_is_consistent(test, raw, policy):
    """The committed files are in one of two coherent states and both pass: INERT (nothing pinned, no flag, admission off: the state of G4a before the owner's patch) or
    APPLIED (the owner's step 5 of r5 3.6: the pinned set is exactly the digest the policy binds, the flag is literally true and the code path is enabled). Nothing here
    fails only because the clause was applied."""
    flag = policy["rights"].get("personal_use_translation")
    pinned_now = autonomy.PERSONAL_USE_AMENDMENT_SHA256
    if not pinned_now:
        test.assertIsNone(flag)
        test.assertFalse(policy["code_paths"]["localization_admission"])
        test.assertNotIn("localization_font", policy)
    else:
        bound = policy["owner_amendment"]["sha256"]
        if autonomy.FONT_ROUTE_AMENDMENT_SHA256:   # after the G4FA owner commit the G4a section stays approved beside the font-route section the policy binds
            test.assertEqual(autonomy.FONT_ROUTE_AMENDMENT_SHA256, frozenset({bound}))
            test.assertLessEqual(autonomy.FONT_ROUTE_AMENDMENT_SHA256, pinned_now)
            test.assertEqual(len(pinned_now), 4)   # AMEND-3: G4a, G4FA and OD-14 remain historical beside current D3; clause bytes stay pinned
        else:
            test.assertEqual(pinned_now, frozenset({bound}))
        test.assertIs(flag, True)
        test.assertIs(policy["code_paths"]["localization_admission"], True)
    return "INERT" if not pinned_now else "APPLIED"


class PredicateTests(unittest.TestCase):
    """T3: the predicate itself carries every condition."""

    def admitted(self, policy, snap=None, raw=None):
        raw = raw if raw is not None else encode(policy)
        return autonomy.personal_use_admitted(snap if snap is not None else snapshot(raw), raw, policy)

    def test_t3_all_conditions_admit(self):
        policy = personal_policy()
        with pinned(NEW_SECTION):
            self.assertTrue(self.admitted(policy))

    def test_t3_the_committed_policy_and_old_amendment_admit_nothing(self):
        raw, policy = committed_policy()
        assert_committed_state_is_consistent(self, raw, policy)
        without_flag = copy.deepcopy(policy)
        without_flag["rights"].pop("personal_use_translation", None)
        without_flag_raw = encode(without_flag)
        for section in (NEW_SECTION, OLD_SECTION):
            with self.subTest(section=section[:8]), pinned(NEW_SECTION):
                self.assertFalse(autonomy.personal_use_admitted(snapshot(without_flag_raw, section=section), without_flag_raw, without_flag), "a policy without the flag admits nothing")
        with pinned(NEW_SECTION):
            self.assertFalse(autonomy.personal_use_admitted(snapshot(raw, section=OLD_SECTION), raw, policy), "the old amendment hash admits nothing")

    def test_t3_old_amendment_hash_with_the_flag_admits_nothing(self):
        policy = personal_policy()
        with pinned(NEW_SECTION):
            self.assertFalse(self.admitted(policy, snapshot(encode(policy), section=OLD_SECTION)))

    def test_t3_new_amendment_without_the_flag_admits_nothing(self):
        _, policy = committed_policy()
        policy["rights"].pop("personal_use_translation", None)   # whatever state the committed file is in
        policy["code_paths"]["localization_admission"] = True
        with pinned(NEW_SECTION):
            self.assertFalse(self.admitted(policy))

    def test_t3_a_later_clause_free_or_edited_section_admits_nothing(self):
        policy = personal_policy()
        with pinned(NEW_SECTION):
            self.assertFalse(self.admitted(policy, snapshot(encode(policy), section=LATER_SECTION)))

    def test_t3_each_other_condition_is_necessary(self):
        policy = personal_policy()
        raw = encode(policy)
        with pinned(NEW_SECTION):
            self.assertTrue(self.admitted(policy))
            for label, snap in (("not bound", snapshot(raw, bound=False)), ("not honoured", snapshot(raw, honoured=False, reason="CONSENT_ABSENT")),
                                ("other policy bytes", dict(snapshot(raw), policy_sha256="d" * 64)), ("no section", snapshot(raw, section=None))):
                with self.subTest(label):
                    self.assertFalse(self.admitted(policy, snap, raw))
            self.assertFalse(autonomy.personal_use_admitted(snapshot(raw), b"other bytes", policy))
            self.assertFalse(autonomy.personal_use_admitted(None, raw, policy))
            self.assertFalse(autonomy.personal_use_admitted({}, raw, policy))
            self.assertFalse(autonomy.personal_use_admitted(snapshot(raw), raw, {"rights": {}}))

    def test_t3_flag_values_other_than_literal_true_are_refused_by_the_policy_schema(self):
        for value in (1, "true", None, False, 0, "yes"):
            with self.subTest(value=value):
                policy = personal_policy()
                policy["rights"]["personal_use_translation"] = value
                with self.assertRaises(ValueError):
                    autonomy._validate_policy(policy)
        autonomy._validate_policy(personal_policy())
        # and never admitted even if a caller skipped the schema
        policy = personal_policy()
        policy["rights"]["personal_use_translation"] = 1
        with pinned(NEW_SECTION):
            self.assertFalse(self.admitted(policy))

    def test_t33_localization_font_is_optional_and_strictly_validated(self):
        good = {"schema": "modops.font-selection.v1", "config": "Interface/fontconfig_en.txt", "aliases": ["$ConsoleFont", "$SkyrimBooks"]}
        policy = personal_policy()
        policy["localization_font"] = copy.deepcopy(good)
        autonomy._validate_policy(policy)
        for label, change in (("schema", {"schema": "modops.font-selection.v2"}), ("config not txt", {"config": "Interface/fontconfig.swf"}),
                              ("config outside Interface", {"config": "Data/fontconfig_en.txt"}), ("config with backslash", {"config": "Interface\\fontconfig_en.txt"}),
                              ("config traversal", {"config": "Interface/../fontconfig_en.txt"}), ("no aliases", {"aliases": []}),
                              ("duplicate alias", {"aliases": ["$A", "$a"]}), ("quoted alias", {"aliases": ['"x"']}), ("padded alias", {"aliases": [" x"]}),
                              ("extra key", {"extra": 1}), ("evidence not strings", {"evidence": [1]})):
            with self.subTest(label):
                bad = personal_policy()
                bad["localization_font"] = dict(good, **change)
                with self.assertRaises(ValueError):
                    autonomy._validate_policy(bad)
        bad = personal_policy()
        bad["localization_font"] = "Interface/fontconfig_en.txt"
        with self.assertRaises(ValueError):
            autonomy._validate_policy(bad)

    def test_l2f7_the_font_policy_names_are_the_names_font_coverage_accepts(self):
        """The policy validator applies the rule of font_coverage._interface_parts through modops._pv_file_name, for a corpus of path components."""
        cases = ["fonts_en.txt", ".fonts.txt", "fonts.txt.", "a:b.txt", 'a"b.txt', "a|b.txt", "a?b.txt", "a*b.txt", "a<b.txt", "con.txt", "NUL", "com1.txt", "lpt¹.txt",
                 "x" * 117 + ".txt", "x" * 116 + ".txt", " lead.txt", "trail .txt", "ok name.txt", "a\x7fb.txt", "a\ud800b.txt", "\x7f.txt", "tab	name.txt"]
        for name in cases:
            config = "Interface/" + name
            policy = personal_policy()
            policy["localization_font"] = {"schema": "modops.font-selection.v1", "config": config, "aliases": ["$A"]}
            try:
                autonomy._validate_policy(policy)
                accepted = True
            except ValueError:
                accepted = False
            try:
                localization_font = modops.toolkit_sibling("font_coverage")
                localization_font.parse_selection(modops, json.dumps({"schema": "modops.font-selection.v1", "config": config, "aliases": ["$A"]}).encode("utf-8"), Path("selection.json"))
                parsed = True
            except Exception:
                parsed = False
            self.assertEqual(accepted, parsed, name)
        for evidence in (["x" * 513], [""], ["a\u2028b"], ["ok"] * 17, ["bad\x7f"]):
            policy = personal_policy()
            policy["localization_font"] = {"schema": "modops.font-selection.v1", "config": "Interface/f.txt", "aliases": ["$A"], "evidence": evidence}
            with self.assertRaises(ValueError):
                autonomy._validate_policy(policy)

    def test_t33_swf_and_gfx_are_refused_in_data_extensions_and_are_code(self):
        self.assertIn("gfx", autonomy.CODE_EXTENSIONS)
        self.assertIn("swf", autonomy.CODE_EXTENSIONS)
        for ext in ("swf", "gfx"):
            with self.subTest(ext):
                policy = personal_policy()
                policy["acquisition"]["data_extensions"] = [ext]
                with self.assertRaises(ValueError):
                    autonomy._validate_policy(policy)
        for name in ("autonomy_supply", "autonomy_synth"):
            self.assertIn("gfx", modops.toolkit_sibling(name).CODE, name)

    def test_the_committed_clause_bytes_are_the_reviewed_ones(self):
        """The clause block of docs/AUTONOMY-AMENDMENT.md (from the Personal-use bullet to the next top-level bullet) is exactly the reviewed text: a later edit of the
        clause cannot be re-pinned silently (the section digest in the policy follows whatever the file holds, this hash does not)."""
        private_only.require("docs/AUTONOMY-AMENDMENT.md")
        lines = (ROOT / "docs/AUTONOMY-AMENDMENT.md").read_bytes().split(b"\n")
        start = next(i for i, line in enumerate(lines) if line.startswith(b"  - **Personal-use machine translation**"))
        end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith(b"- "))
        block = b"\n".join(lines[start:end]) + b"\n"
        self.assertEqual((len(block), hashlib.sha256(block).hexdigest()), (CLAUSE_LENGTH, CLAUSE_SHA256))

    def test_the_clause_hash_constant_is_the_reviewed_one(self):
        self.assertEqual((len(CLAUSE_SHA256), CLAUSE_LENGTH), (64, 2135))
        self.assertNotEqual(hashlib.sha256(FIXTURE_CLAUSE.encode()).hexdigest(), CLAUSE_SHA256, "the fixture is a stand-in, never the reviewed clause")


# ---------------------------------------------------------------- the basis inside trial_localization

def token(parts=(), translated=b"", **over):
    value = {"run": "2026-10-19T00:00:00+00:00", "policy_sha256": "", "consent_sha256": CONSENT,
             "sidecar": {"weights_sha256": "1" * 64, "model_path": "models/m.gguf", "build_info": "b1", "chat_config_sha256": "2" * 64},
             "parts": list(parts), "translated_sha256": hashlib.sha256(translated).hexdigest() if translated is not None else None}
    value.update(over)
    return value


def part(raw, name="p"):
    return {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "lines": len(raw.splitlines())}


class BasisFixture(unittest.TestCase):
    """personal_context with a patched autonomy: no real policy, consent or amendment is read."""

    def setUp(self):
        self.policy = personal_policy()
        self.raw = encode(self.policy)
        self.snap = snapshot(self.raw)
        self.args = SimpleNamespace(cmd="export-trial-localization", facts="facts.json", package=False)
        for patch in (mock.patch.object(autonomy, "status", side_effect=lambda: copy.deepcopy(self.snap)),
                      mock.patch.object(autonomy, "load_policy", side_effect=lambda path: (self.raw, copy.deepcopy(self.policy))),
                      pinned(NEW_SECTION)):
            patch.start()
            self.addCleanup(patch.stop)
        self.token = token(policy_sha256=self.snap["policy_sha256"])

    def context(self, tok="default", options=None, **over):
        for key, value in over.items():
            setattr(self.args, key, value)
        with localization.localize_token(self.token if tok == "default" else tok):
            return localization.personal_context(modops, self.args, options)


class BasisTests(BasisFixture):
    def test_t3a_no_token_means_no_basis_on_any_direct_command_line(self):
        self.assertIsNotNone(self.context())
        for command in ("export-trial-localization", "build-trial-localization"):
            with self.subTest(command):
                self.assertIsNone(self.context(tok=None, cmd=command))
        # outside the adapter's call the ContextVar is unset: nothing on the argument object can set it
        self.assertIsNone(localization.personal_context(modops, self.args, None))
        for field in ("personal_basis", "personal", "token", "basis"):
            self.args.__dict__[field] = True
            self.assertIsNone(localization.personal_context(modops, self.args, None), field)

    def test_t3b_flag_absent_old_hash_or_admission_off_gives_no_basis(self):
        committed_raw, committed = committed_policy()
        committed["rights"].pop("personal_use_translation", None)   # the flag-absent policy, whatever state the committed file is in
        for label, policy, section in (("flag absent", committed, NEW_SECTION), ("old amendment", personal_policy(), OLD_SECTION)):
            with self.subTest(label):
                self.policy, self.raw = policy, encode(policy)
                self.snap = snapshot(self.raw, section=section)
                self.assertIsNone(self.context())
        self.policy, self.raw = personal_policy(), encode(personal_policy())
        self.snap = snapshot(self.raw, honoured=False, reason="CONSENT_ABSENT")
        self.assertIsNone(self.context())

    def test_t3c_the_token_must_name_this_policy_and_consent(self):
        self.assertIsNotNone(self.context())
        self.assertIsNone(self.context(tok=dict(self.token, policy_sha256="e" * 64)))
        self.assertIsNone(self.context(tok=dict(self.token, consent_sha256="f" * 64)))
        for broken in ({"run": ""}, {"sidecar": []}, {"parts": "x"}, {"translated_sha256": "zz"}, {"extra": 1}):
            with self.subTest(broken):
                self.assertIsNone(self.context(tok=dict(self.token, **broken)))
        self.assertIsNone(self.context(tok={k: v for k, v in self.token.items() if k != "run"}))

    def test_t3d_the_in_process_token_is_reset_on_every_exit_path(self):
        with self.assertRaises(RuntimeError):
            with localization.localize_token(self.token):
                raise RuntimeError("boom")
        self.assertIsNone(localization._TOKEN.get())
        with localization.localize_token(self.token):
            self.assertIsNotNone(localization._TOKEN.get())
        self.assertIsNone(localization._TOKEN.get())

    def test_t3d_no_environment_variable_or_file_can_grant_the_basis(self):
        with mock.patch.dict("os.environ", {"MODOPS_LOCALIZE_TOKEN": json.dumps(self.token), "MODOPS_PERSONAL_BASIS": "1", "MODOPS_LLM_BASE_URL": "http://127.0.0.1:1/v1"}):
            self.assertIsNone(self.context(tok=None))
        source = (ROOT / "tools/trial_localization.py").read_text("utf-8")
        for needle in ("os.environ.get(\"MODOPS_LOCALIZE", "getenv(\"MODOPS_LOCALIZE", "args.personal", "getattr(args, \"personal"):
            self.assertNotIn(needle, source)

    def test_t5_each_non_v1_mode_gives_no_basis(self):
        base = dict(binary_strings=False, string_source_encoding=None, packed_precedence=False, packed_interface=False, inline_plugin_text=False,
                    inline_plugins=None, package=False, font_selection=None)
        self.assertIsNotNone(self.context(options=localization.run_options(modops, SimpleNamespace(**base))))
        for label, change in (("--binary-strings", dict(binary_strings=True, string_source_encoding="utf-8")), ("--inline-plugin-text", dict(inline_plugin_text=True, string_source_encoding="utf-8")),
                              ("--packed-interface", dict(packed_interface=True)), ("--packed-precedence", dict(binary_strings=True, packed_precedence=True, string_source_encoding="utf-8"))):
            with self.subTest(label):
                options = localization.run_options(modops, SimpleNamespace(**dict(base, **change)))
                self.assertIsNotNone(options)
                self.assertIsNone(self.context(options=options))
        self.assertIsNone(self.context(package=True))

    def test_t3d_the_build_recomputes_the_assembly_of_the_recorded_parts(self):
        one, two = b'{"id":"a"}\n{"id":"b"}\n', b'{"id":"c"}\n'
        translated = one + two
        good = token([part(one, "p1"), part(two, "p2")], translated, policy_sha256=self.snap["policy_sha256"])
        localization.check_assembly(modops, good, translated)
        for label, tok, data in (
                ("assembly digest of another file", token([part(one, "p1"), part(two, "p2")], b"another assembly", policy_sha256=self.snap["policy_sha256"]), translated),
                ("lines no recorded part has", token([part(one, "p1")], translated, policy_sha256=self.snap["policy_sha256"]), translated),
                ("hand-made translated file", good, b'{"id":"a"}\n{"id":"b"}\n{"id":"x"}\n'),
                ("a part edited after the translate stage", good, one.replace(b'"b"', b'"B"') + two),
                ("a part dropped", token([part(one, "p1")], one, policy_sha256=self.snap["policy_sha256"]), translated),
                ("recorded hash of a changed part", token([dict(part(one, "p1"), sha256="9" * 64), part(two, "p2")], translated), translated),
                ("parts reordered", token([part(two, "p2"), part(one, "p1")], translated), translated),
                ("line counts wrong", token([dict(part(one, "p1"), lines=1), dict(part(two, "p2"), lines=2)], translated), translated)):
            with self.subTest(label), self.assertRaises(modops.ModopsError) as raised:
                localization.check_assembly(modops, tok, data)
            self.assertEqual(raised.exception.code, "TRIAL_LOCALIZATION_TRANSLATION_RIGHTS_UNRESOLVED")

    def test_t5_a_manual_export_with_the_flag_set_queues_as_before(self):
        """No token, so no basis, whatever the policy says: allowed rights queue, unknown rights do not (the rows of an export that predates G4a)."""
        self.assertIsNone(self.context(tok=None))
        for rights, expected in ((("allowed", "allowed", ["permission"]), 1), (("unknown", "unknown", []), 0), (("restricted", "restricted", []), 0)):
            context = {"declared": {"candidates": {"c1": {"rights": {"translate": rights[0], "modify": rights[1], "evidence": rights[2]}}}}, "receipt": {"profile": {"name": "T"}}}
            rows, entry, _ = localization.translation_source(modops, context, {"untranslatable": [], "glossary": {}, "zhtw_terms": {}}, {"id": "c1", "folder": "M"},
                                                          "Interface/Translations/A_english.txt", 10, "a" * 64, [("$A", "Hello")], 0, None, None)
            self.assertEqual(len(rows), expected, rights)
            self.assertNotIn("basis", entry)

    def test_t4_the_three_hashes_and_the_flag_go_into_the_queue_inputs_and_any_change_differs(self):
        context = {"receipt_sha256": "r" * 64, "doc": {"auditor": {"sha256": "a" * 64}}}
        first = self.context()
        inputs = localization.source_inputs(modops, context, "b" * 64, None, None, first)
        self.assertEqual(inputs["personal_use"], {"basis": "OWNER_PERSONAL_USE", "flag": True, "policy_sha256": self.snap["policy_sha256"],
                                                  "consent_sha256": CONSENT, "amendment_section_sha256": NEW_SECTION})
        plain = localization.source_inputs(modops, context, "b" * 64, None, None, None)
        self.assertNotIn("personal_use", plain)
        self.assertNotEqual(inputs, plain)
        for change in (dict(consent_sha256="9" * 64), dict(amendment_section_sha256="8" * 64), dict(policy_sha256="7" * 64)):
            other = copy.deepcopy(first)
            other["inputs"].update(change)
            self.assertNotEqual(localization.source_inputs(modops, context, "b" * 64, None, None, other), inputs, change)


class SourceTests(unittest.TestCase):
    """T6 and L0F2: the rights projection and the skipped tables, on a minimal receipt-shaped context."""
    RULES = {"untranslatable": [], "glossary": {}, "zhtw_terms": {}}

    def context(self, translate="unknown", modify="unknown", evidence=()):
        return {"declared": {"candidates": {"c1": {"rights": {"translate": translate, "modify": modify, "evidence": list(evidence)}}}},
                "receipt": {"profile": {"name": "Trial"}}}

    def source(self, context, table, personal, used=0):
        mod = {"id": "c1", "folder": "Mod One"}
        return localization.translation_source(modops, context, self.RULES, mod, "Interface/Translations/A_english.txt", 100, "a" * 64, table, used, None, personal)

    PERSONAL = {"inputs": {}, "token": {}}

    def test_t6_restricted_is_never_queued_unknown_and_owner_supplied_are(self):
        table = [("$A", "Hello"), ("$B", "World")]
        for translate, modify, expected in (("restricted", "unknown", 0), ("unknown", "restricted", 0), ("restricted", "restricted", 0), ("unknown", "unknown", 2),
                                            ("allowed", "unknown", 2), ("unknown", "allowed", 2)):
            with self.subTest(translate=translate, modify=modify):
                rows, entry, gaps = self.source(self.context(translate, modify), table, self.PERSONAL)
                self.assertEqual(len(rows), expected)
                if expected:
                    self.assertEqual(entry["basis"], "OWNER_PERSONAL_USE")
                    self.assertEqual(entry["state"], "QUEUED")
                else:
                    self.assertNotIn("basis", entry)
                    self.assertEqual([g["code"] for g in gaps], ["TRANSLATION_RIGHTS_UNRESOLVED"])

    def test_t3a_without_the_basis_unknown_rights_queue_nothing(self):
        rows, entry, gaps = self.source(self.context(), [("$A", "Hello")], None)
        self.assertEqual((rows, entry["state"], [g["code"] for g in gaps]), ([], "RIGHTS_UNRESOLVED", ["TRANSLATION_RIGHTS_UNRESOLVED"]))

    def test_catalogue_allowed_rights_keep_their_own_basis(self):
        rows, entry, _ = self.source(self.context("allowed", "allowed", ["permission page"]), [("$A", "Hello")], self.PERSONAL)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("basis", entry)

    def test_l0f2_string_shape_and_row_limit_are_skipped_under_the_basis_and_fail_without_it(self):
        long = [("$A", "x" * 9000)]
        with self.assertRaises(localization.TableRefused) as refused:
            self.source(self.context(), long, self.PERSONAL)
        self.assertEqual(refused.exception.code, "STRING_SHAPE")
        with self.assertRaises(modops.ModopsError) as failed:
            self.source(self.context("allowed", "allowed", ["p"]), long, None)
        self.assertEqual(failed.exception.code, "TRIAL_LOCALIZATION_STRING_SHAPE")
        with self.assertRaises(localization.TableRefused) as limit:
            self.source(self.context(), [("$A", "Hello")], self.PERSONAL, used=localization.MAX_ROWS)
        self.assertEqual(limit.exception.code, "ROW_LIMIT")
        with self.assertRaises(modops.ModopsError) as hard:
            self.source(self.context("allowed", "allowed", ["p"]), [("$A", "Hello")], None, used=localization.MAX_ROWS)
        self.assertEqual(hard.exception.code, "TRIAL_LOCALIZATION_LIMIT")

    def test_l0f2_decode_refusals_are_the_skippable_codes(self):
        self.assertEqual(set(localization.SKIPPABLE_TABLE_CODES), {"ENCODING", "TABLE_SHAPE", "TABLE_KEY"})
        for raw, code in ((b"\xff\xfeA\x00\x00\x00", "TRIAL_LOCALIZATION_ENCODING"), (b"\x80\x81 not utf8", "TRIAL_LOCALIZATION_ENCODING"),
                          (b"no tab here\n", "TRIAL_LOCALIZATION_TABLE_SHAPE"), (b"$A\tx\n$a\ty\n", "TRIAL_LOCALIZATION_TABLE_KEY")):
            with self.subTest(code=code), self.assertRaises(modops.ModopsError) as raised:
                localization.decode_table(modops, raw, "t")
            self.assertEqual(raised.exception.code, code)


class StatementTests(unittest.TestCase):
    """T9 and T10: the consent statement and the inert committed state."""

    def test_t9_the_new_statement_and_an_old_grant(self):
        statement = autonomy.CONSENT_STATEMENTS["localization_admission"]
        self.assertIn("made only by the local loopback model", statement)
        self.assertIn("personal non-commercial use", statement)
        self.assertIn("QUALITY_UNVERIFIED", statement)
        old = "I allow Skyrim-ModOps to add machine translations that pass its deterministic checks into the disposable trial profile only, labelled QUALITY_UNVERIFIED. They are not linguistically reviewed."
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "consent.json"
            for text, expected in ((old, "CONSENT_STATEMENT_CHANGED"), (statement, "CONSENT_GRANTED")):
                path.write_bytes(json.dumps({"schema": autonomy.CONSENT_SCHEMA, "consents": {
                    "localization_admission": {"granted": True, "statement_sha256": hashlib.sha256(text.encode()).hexdigest(), "at": "2026-10-19T00:00:00Z"}}}).encode())
                state = autonomy.load_consent(path)["consents"]["localization_admission"]
                self.assertEqual((state["reason"], state["granted"]), (expected, expected == "CONSENT_GRANTED"), text[:20])

    def test_t10_the_committed_policy_leaves_the_feature_inert(self):
        raw, policy = committed_policy()
        state = assert_committed_state_is_consistent(self, raw, policy)
        # a fixture section digest is never in the real pinned set, in either state
        self.assertFalse(autonomy.personal_use_admitted(snapshot(raw, section=NEW_SECTION), raw, policy))
        self.assertFalse(autonomy.personal_use_admitted(snapshot(raw, section=OLD_SECTION), raw, policy))
        self.assertIn(state, ("INERT", "APPLIED"))


if __name__ == "__main__":
    unittest.main()
