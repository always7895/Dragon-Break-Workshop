"""Autonomy S1: offline synthetic fixtures only; no consent or live-data mutation."""
import contextlib
import copy
from dataclasses import FrozenInstanceError, replace
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import private_only
from mo2fixture import modops, run
import autonomy as a

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = (ROOT / a.POLICY_PATH).read_bytes()
# PLAN-R3 (autonomy-s1b-20261007): v2 replaces v1; retain the authoritative literal comparison and CI pin.
# Owner approval of the S0 amendment (2026-10-08, autonomy-programme-20261006/OWNER-APPROVAL-S0.md) binds
# owner_amendment.sha256 to the committed amendment section (in AGENTS.md then, in docs/AUTONOMY-AMENDMENT.md since 2026-10-18, the same bytes); nothing else in the literal changes.
# S5a-0b (private-evidence/reviews/autonomy-s5a-20261009/PLAN-S5a-R4.md 0b.3): schema v3 changes that literal in exactly two places, the schema
# string and the new top-level key observed_launch_exemption_rule_sha256, which stays null until the owner binds exemption rule v1 (QS4).
# QS4 (owner delegation 2026-10-18, items 1 and 2 of 「1~9都授權你進行」; triage private-evidence/reviews/delegation-20261018/QS4-TRIAGE.md): the committed
# policy enables autopilot, automated_review, network_capture and observed_launch, leaves localization_admission off (until the G4a enable, below), and binds exemption rule v1
# (observed_launch_exemption_rule_sha256 = modops.EXEMPTION_RULE_SHA256). D4 (owner decision 2026-10-18, 「開放GitHub 來源、各大網站的MOD都開放權限」):
# acquisition.routes gains owner_supplied and owner_amendment.sha256 is re-bound to the amendment section that adds the owner-supplied archive rules.
# Owner delegation (2026-10-19, 「AGENTS.md 規定中只能由我做的全部改成自動化」): owner_amendment.sha256 is re-bound to the section whose consent clause admits
# the launcher's delegated route; nothing else in the literal changes.
# G4a enable (2026-10-20, owner personal-use clause): owner_amendment.sha256 is re-bound to the section that adds the clause, code_paths.localization_admission is on,
# and rights gains personal_use_translation: true (its first key); tools/autonomy.py pins the same section digest in PERSONAL_USE_AMENDMENT_SHA256.
# G4FA enable (2026-10-20, owner-rule commit): owner_amendment.sha256 is re-bound to the section that adds the font item, acquisition gains font_swf_allowlist (the main library's
# row) and the policy gains the localization_font key; tools/autonomy.py pins the section in FONT_ROUTE_AMENDMENT_SHA256 and beside the G4a section in PERSONAL_USE_AMENDMENT_SHA256.
# DEFAULT_SHA256 below is the sha256 of config/autonomy-policy.json with exactly those edits. Before 2026-10-18 it was
# 967a9f25a4b2b3fe4c390f8663d0946ee75487041beafaecd2088501e65a072c; before 2026-10-19 it was
# 086e3345bfaef597f691ba4604180cb784b0d4ab8ad97f8c7eb0ae4e0955c669; before the G4a enable it was
# 031b4954b1e26bb9101eaf0c055eb858779eec75a50af0feaa9163e9a254c4fc; before the G4FA enable it was
# bbc6a32674b611ac66dc95d3ed8158db6904b7e87e51d072db02f623d399eede; before the owner_delegation enable (ROUTE-1 "Enabling commit") it was
# e457c50d7922e693ab34cdf334bee80089f1843e9d72c3f65ffb6bfa8b7c9616.
# AUTO-S0 (2026-10-24, owner decision 10 and the reviewed r2 amendment): owner_amendment.sha256 is re-bound to the r2 section and code_paths gains the thirteen capability paths, all false;
# nothing else in the literal changes. Before that DEFAULT_SHA256 was fe6d4adf1564a7682ae79e6cb4528b411e852b07599ef2280e1077d950fdfc40.
# OWNER-DECISION-14 (2026-10-26): only the amendment digest changes in the policy.
DEFAULT_SHA256 = "4b946a62e1a6b0f246bf41674a7cdff09440446f01d71839e111fdb036d50e73"
V3_SCHEMA_EDIT = (b'"schema": "modops.autonomy-policy.v2",', b'"schema": "modops.autonomy-policy.v3",')
V3_KEY_ANCHOR = b'                 "observed_launch": false, "localization_admission": false},\n'
V3_KEY_LINE = b'  "observed_launch_exemption_rule_sha256": null,\n'
AMENDMENT_SHA256_S0 = "aff47abdfdb6d35b9f3814c9c06e70791901f38c4c3d2f75a9006cfd442a85b5"  # 2026-10-08 binding of the AGENTS.md section; the derivation starts here
# 2026-10-18 binding of docs/AUTONOMY-AMENDMENT.md (items E1 to E4): d1c49f62fb308e8107712719dfee45eea477f2e22037c2e825318eac83324be2
# 2026-10-19 binding (owner delegation: the consent clause admits the launcher's delegated route): a97e04e1dae51415c78ada5c359777535e1ce4a8ec019d428abd495510486a87
# owner_delegation enable (ROUTE-1 "Enabling commit", DESIGN-ROUTE.r16): the policy gains the top-level key owner_delegation: true, directly after owner_pins (the owner's own edit of 2026-10-24, byte for byte, including the space before its comma); nothing else in the literal changes,
# and owner_amendment.sha256 stays the G4FA binding. The key is outside CODE_CONSENTS: it needs no consent, only a valid policy and a bound amendment (status owner_delegation.honoured).
G4A_AMENDMENT_SHA256 = "cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e"   # the section that holds the personal-use clause (G4a enable, 2026-10-20)
G4FA_AMENDMENT_SHA256 = "85e20a9646f05c2bd789078258ad5025f67dac288f8f36cd7243fd0d7b35c935"  # 2026-10-20 binding (G4FA: the font item of the personal-use clause)
AMEND2_SHA256 = "0f33895c7a2844196d75c684d881273203aaa2557a7506498b41001ac26f2ee7"  # OWNER-DECISION-14 including its Scope addition
AMENDMENT_SHA256 = "aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"  # OWNER-DECISION-24 AMEND-3
EXEMPTION_RULE_V1 = "230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6"
QS4_EDITS = (
    (b'"code_paths": {"autopilot": false, "automated_review": false, "network_capture": false,\n                 "observed_launch": false, "localization_admission": false},',
     b'"code_paths": {"autopilot": true, "automated_review": true, "network_capture": true,\n                 "observed_launch": true, "localization_admission": true},'),
    (b'"observed_launch_exemption_rule_sha256": null,', b'"observed_launch_exemption_rule_sha256": "' + EXEMPTION_RULE_V1.encode() + b'",'),
    (b'"sha256": "' + AMENDMENT_SHA256_S0.encode() + b'"}', b'"sha256": "' + G4FA_AMENDMENT_SHA256.encode() + b'"}'),
    (b'"routes": ["github_digest", "nexus_present"],', b'"routes": ["github_digest", "nexus_present", "owner_supplied"],'),
    (b'  "rights": {\n    "spdx": {', b'  "rights": {\n    "personal_use_translation": true,\n    "spdx": {'),  # G4a enable: the first key of rights
    (b'    "scan": "required"\n  },\n  "owner_pins": {},',
     b'    "scan": "required",\n    "font_swf_allowlist": [\n      {"kind": "local", "id": "cht-university-base", "label": "CHT - Base Game and Official Content",\n       "folder": "CHT - Base Game and Official Content", "entries": ["owner_archive"],\n       "fontconfig": {"path": "Interface/fontconfig.txt", "sha256": "e3d17737293034ed25d06dc9249d6496695be5a7d933e9b30eccffa2b32c76fc"},\n       "members": {\n         "Interface/DX_Futura Condensed & WenQuanYi Micro Hei (Incl Bold).swf": {\n           "sha256": "35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2",\n           "header_sha256": "b6d1921ab8c8dc64613f5713579171c17096e978555e98c947a335c550b46731", "tags_total": 16,\n           "pinned_tags": [\n             {"index": 0, "code": 69, "length": 4, "long_form": false, "sha256": "0623ccb9b1619bd388284a438034d8cb6431964ba727d8b1c450303105735488"},\n             {"index": 2, "code": 65, "length": 4, "long_form": false, "sha256": "1fd6f3f462ab087f59033a9831ed96c8cae01b3b3f83959f81578f0e2ae4514b"},\n             {"index": 4, "code": 41, "length": 26, "long_form": false, "sha256": "8c79ba29a403027c8ea94c214cfa711d337dca739a75f95ddf1c3e95d540dec4"},\n             {"index": 5, "code": 43, "length": 12, "long_form": false, "sha256": "55f7e70e0241db31eefb481f7088c6b35b6356261b0126953af4992233b7654c"},\n             {"index": 10, "code": 82, "length": 942, "long_form": true, "sha256": "294a06a8f3f5e7a53839d68ac67a6d96ac2b16db46ba1c661ed94b4645bf51c2"},\n             {"index": 11, "code": 76, "length": 66, "long_form": true, "sha256": "0843b2b3dc4f10bb8a1b50c38d47a4ca44a0a15975f0395339f7e2c563967585"}]},\n         "Interface/DX_SkyrimBooks_Gaelic & FZLiBian (Bold).swf": {\n           "sha256": "3982e64f7700ba8942b0190039e70da16537ff41bef803241ef9ad3aba1a6e70",\n           "header_sha256": "12002d72c8b6588ab31abfa352ea97496ca099cb7a9c37ae218351865c5b4ccb", "tags_total": 12,\n           "pinned_tags": [\n             {"index": 6, "code": 37, "length": 460, "long_form": true, "sha256": "a47f9f7bd583d7c53a6c9b43323a82d7b04476ffb6cf88681ec6374c9b8db752"}]},\n         "Interface/DX_SkyrimBooks_Handwritten_Bold & SentyZHAO.swf": {\n           "sha256": "787f419241366287d75abc3f45ae2c20aa8713ed748d7c2773d4234c1daac8f0",\n           "header_sha256": "1126d86357649631ecf665126109eb16e1cf250bfb02217af6dfd8fa47b8858f", "tags_total": 12,\n           "pinned_tags": [\n             {"index": 6, "code": 37, "length": 469, "long_form": true, "sha256": "f644e9df455fbc6792dc369758842a7e313843b63690897f4cd200a9eec3dd58"}]}}}\n    ]\n  },\n  "localization_font": {"schema": "modops.font-selection.v1", "config": "Interface/fontconfig.txt",\n                        "aliases": ["$EverywhereFont", "$DialogueFont", "$ConsoleFont"]},\n  "owner_pins": {},'),  # G4FA enable: the font row and the localization_font key (the controller's owner-rule edit)
    (b'  "owner_pins": {},', b'  "owner_pins": {},\n  "owner_delegation": true ,'),  # ROUTE-1 enable: the delegated launcher route (outside the code paths)
    # AUTO-S0: the r2 section binding and the thirteen capability paths, all false (a later reviewed commit enables one; the policy never enables a path by itself)
    (b'"sha256": "' + G4FA_AMENDMENT_SHA256.encode() + b'"}', b'"sha256": "' + AMEND2_SHA256.encode() + b'"}'),
    (b'"observed_launch": true, "localization_admission": true},',
     b'"observed_launch": true, "localization_admission": true,\n                 "fixed_baseline": false, "source_adapters": false, "hardware_selection": false,\n                 "selected_tools": false, "automated_acquisition": false, "install_categorize_sort": false,\n'
     b'                 "conflict_analysis": false, "patch_generation": false, "native_tools": false,\n                 "integrated_localization": false, "integrated_runtime_qa": false, "local_promotion": false,\n                 "minimized_launcher": false},'),
    (b'"sha256": "' + AMEND2_SHA256.encode() + b'"}', b'"sha256": "' + AMENDMENT_SHA256.encode() + b'"}'),  # AMEND-3 D2 -> D3
)
ENABLED_PATHS = {"autopilot": True, "automated_review": True, "network_capture": True, "observed_launch": True, "localization_admission": True}
CAPABILITY_PATHS_OFF = dict.fromkeys(a.CAPABILITY_PATHS, False)   # AUTO-S0: the thirteen new paths are false in the committed policy
ALL_PATHS = {**ENABLED_PATHS, **CAPABILITY_PATHS_OFF}
# The literal consent statements of PLAN-R5 P3-5 (S1 code review P3-2); an edit makes recorded consents stale.
STATEMENT_SHA256 = {
    # autonomy-s1b-20261007/PLAN-R3.md P3-h supersedes the R5 and R2 autopilot literals. Changed 2026-10-18 (review b-1, B1-1; D4): the statement discloses the
    # owner-supplied route (archives the user puts into the downloads folder from any mod site, identified only by their SHA256).
    "autopilot": "1f0dae46af7c922c8eaa1b32335ab5e2b0b3f525b5b67b81e85a5cc22ada9c63",
    "network_capture": "c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e",
    # S5a-5 (LAUNCH-3, PLAN-S5a-R4 section S5a-5 with PLAN-S5a-3m drafts 2 to 5): the restore, termination, webcache, SKSE-folder and trial-profile-rewrite sentences; rule v1 is inside it.
    # Changed 2026-10-18 (review b-1, B1-1; D5): the statement disclosed the wait for 10 minutes without input before the launch. Changed again 2026-10-18 (owner decision, IR-1):
    # the launch starts right after the install and audit and does not wait for the owner to be away; input during the observation defers an otherwise clean run.
    "observed_launch": "9741e5f725f29fd05014c07c4bbdd3addc4d33459674041ff9432f9782d8bd48",
    # G4a (r5 3.5, owner decision 2026-10-19): machine translations made only by the local loopback model, for personal use. G4FA (DESIGN-G4FA r5 3.1,
    # 2026-10-20): the statement also names the font-library SWF files of the policy rows; the G4a text (fca23bb8...) moved to EARLIER_STATEMENT_SHA256.
    "localization_admission": "0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e",
}
# The statements before the current ones. A consent recorded under any of them must read CONSENT_STATEMENT_CHANGED now. For observed_launch the earlier text is the D5
# text of 2026-10-18 (the owner-away wait, which the owner may already have granted); the text before D5 is in OLDER_STATEMENT_SHA256.
EARLIER_STATEMENT_SHA256 = {
    "localization_admission": "fca23bb8eff75760f106d484a78c94fbbd41729df7717c0e4f7d7fc601e4b9a3",
    "autopilot": "be17b967f5e30338bea59f818c89c6dccf8a20942dc546f0f0af440d2726607d",
    "observed_launch": "cde209a4de32340f95d598837dd8e8cbcf49b42ad47c23f24e0062447087c7a1",
}
# AMEND-3 hashes immediately preceding OWNER-DECISION-24, distinct from G4a/D5 earlier pins.
AMEND3_EARLIER_STATEMENT_SHA256 = {
    "autopilot": "8cf9391e64c5ba7baa0a31da5b3e87a6410edf1a08995011fa6903d58595bb6d",
    "observed_launch": "e7d47d5a350c7c47b6ee776297ec5c1e91b61164ae0287cae99430eb4ba534d3",
    "localization_admission": "ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210",
}
OLDER_STATEMENT_SHA256 = {"observed_launch": "a3eacd612645013a3745343b6f7090c7137424df94cfbf22ac6433e45ae545d1", "localization_admission": "37cca36d8296c58939fb113a8433ca65419b0997eb2c2414797c0638adb3b37e"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def policy():
    return json.loads(DEFAULT)


SYNTHETIC_SECTION_SHA256 = sha(b"## Autonomy amendment\nApproved.\n")   # the section of the disposable fixture repository (DeveloperTests.checkout)


def consent(amendment=SYNTHETIC_SECTION_SHA256, revision=None):
    """A complete grant. AUTO-S0 repair D4: every row is bound to the amendment section it was given under and to the consent revision."""
    bound = {} if amendment is False else {"amendment_sha256": amendment, "revision": a.CONSENT_REVISION if revision is None else revision}
    return {"schema": a.CONSENT_SCHEMA, "consents": {
        name: {"granted": True, "statement_sha256": sha(text.encode("utf-8")), "at": "2026-10-07", **bound}
        for name, text in a.CONSENT_STATEMENTS.items()}}


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "input.json"

    def put(self, doc, path=None):
        path = path or self.path
        path.write_bytes(canonical(doc))
        return path


class PolicyTests(TempCase):
    def refuse(self, p):
        self.put(p)
        with self.assertRaises(a.AutonomyPolicyError) as caught:
            a.load_policy(self.path)
        self.assertEqual(caught.exception.code, "POLICY_INVALID")

    def test_shipped_literal_and_defaults(self):
        # Compare the authoritative fenced literal, including whitespace and final LF.
        # PLAN-R3 moves, rather than removes, this byte-for-byte regression.
        plan = ROOT / "private-evidence/reviews/autonomy-s1b-20261007/PLAN-R3.md"
        if plan.is_file():
            literal = plan.read_bytes().split(b"```json\n", 1)[1].split(b"```", 1)[0]
            unset = b'"owner_amendment": {"heading": "## Autonomy amendment", "sha256": null}'
            self.assertEqual(literal.count(unset), 1)
            bound = unset.replace(b"null", b'"' + AMENDMENT_SHA256_S0.encode() + b'"')
            v2 = literal.replace(unset, bound)
            for old in (V3_SCHEMA_EDIT[0], V3_KEY_ANCHOR):
                self.assertEqual(v2.count(old), 1)
            v3 = v2.replace(*V3_SCHEMA_EDIT).replace(V3_KEY_ANCHOR, V3_KEY_ANCHOR + V3_KEY_LINE)
            # then exactly the QS4 and D4 edits of 2026-10-18, each applied once
            final = v3
            for old, new in QS4_EDITS:
                self.assertEqual(final.count(old), 1, old)
                final = final.replace(old, new)
            self.assertEqual(DEFAULT, final)
        self.assertEqual(sha(DEFAULT), DEFAULT_SHA256)
        self.assertNotIn(b"\r", DEFAULT)
        self.assertFalse(DEFAULT.startswith(b"\xef\xbb\xbf"))
        self.assertTrue(DEFAULT.endswith(b"\n"))
        raw, p = a.load_policy(ROOT / a.POLICY_PATH)
        self.assertEqual(raw, DEFAULT)
        self.assertEqual(p["code_paths"], ALL_PATHS)  # the four QS4 paths and, since the G4a enable, localization_admission; the thirteen AUTO-S0 capability paths are all false
        self.assertIs(p["owner_delegation"], True)  # the ROUTE-1 enable; it is not a code path (see test_the_committed_policy_honours_owner_delegation)
        self.assertTrue(p["code_paths"]["localization_admission"])
        self.assertIs(p["rights"]["personal_use_translation"], True)
        # both approved sections stay pinned: the G4a section (personal use) and the section that adds the font item, which is the one the policy binds
        self.assertEqual(a.PERSONAL_USE_AMENDMENT_SHA256, frozenset({G4A_AMENDMENT_SHA256, G4FA_AMENDMENT_SHA256, AMEND2_SHA256, AMENDMENT_SHA256}))
        self.assertEqual(a.FONT_ROUTE_AMENDMENT_SHA256, frozenset({AMENDMENT_SHA256}))
        self.assertEqual(p["owner_amendment"]["sha256"], AMENDMENT_SHA256)
        self.assertEqual(p["schema"], "modops.autonomy-policy.v3")
        self.assertIn("observed_launch_exemption_rule_sha256", p)
        # rule v1 is bound: the key equals the toolkit's own digest and the sha256 of the shipped rule document
        self.assertEqual(p["observed_launch_exemption_rule_sha256"], EXEMPTION_RULE_V1)
        self.assertEqual(p["observed_launch_exemption_rule_sha256"], modops.EXEMPTION_RULE_SHA256)
        self.assertEqual(sha((ROOT / "docs/development/dedicated-instance-exemption.md").read_bytes()), EXEMPTION_RULE_V1)
        self.assertEqual(p["acquisition"]["routes"], ["github_digest", "nexus_present", "owner_supplied"])
        self.assertIn("owner_supplied", a.ACQUISITION_ROUTES)
        # The amendment section is hashed from its heading to the end of the file. In the private repository the file must exist (a missing file
        # fails here); the public export ships the policy but not the amendment text, so only there is the hash check skipped.
        if private_only.private_repository():
            private_only.require(a.AMENDMENT_PATH)
        amendment = ROOT / a.AMENDMENT_PATH
        if amendment.is_file():
            # Same section rule as autonomy.developer_layer, over the working-tree file.
            lines = amendment.read_bytes().split(b"\n")
            if lines[-1] == b"":
                lines.pop()
            starts = [i for i, line in enumerate(lines) if line == p["owner_amendment"]["heading"].encode()]
            self.assertEqual(len(starts), 1)
            end = next((i for i in range(starts[0] + 1, len(lines)) if lines[i].startswith(b"## ")), len(lines))
            self.assertEqual(sha(b"".join(line + b"\n" for line in lines[starts[0]:end])), AMENDMENT_SHA256)
        self.assertEqual(p["owner_pins"], {})
        for name in ("nexus_allowlist", "github_allowlist"):
            self.assertEqual(p["rights"][name], [])
        self.assertEqual(p["acquisition"]["native_code_allowlist"], [])
        self.assertNotIn("redistribute", p["rights"])

    def test_unknown_and_missing_keys_at_every_fixed_level(self):
        for path in ((), ("owner_amendment",), ("code_paths",), ("rights",), ("acquisition",), ("caps",)):
            for operation in ("add", "remove", "wrong_type"):
                with self.subTest(path=path, operation=operation):
                    p = policy()
                    node = p
                    for key in path:
                        node = node[key]
                    if operation == "add":
                        node["unexpected"] = False
                    elif operation == "remove":
                        # a required key, named explicitly: the optional G4a keys (personal_use_translation, localization_font) may sit anywhere in the committed file
                        del node[next(k for k in node if k not in ("personal_use_translation", "localization_font"))]
                    elif path:
                        p[path[0]] = []
                    else:
                        p = []
                    self.refuse(p)
        for group, field, row in (("rights", "nexus_allowlist", {"mod_id": 1}),
                                  ("acquisition", "native_code_allowlist", {"source": "github", "id": "a/b"})):
            for value in (None, row | {"extra": 1}, {}):
                p = policy()
                p[group][field] = [value]
                self.refuse(p)

    def test_each_field_family_refusals(self):
        cases = {
            # PLAN-R3: the never-enabled v1 is now superseded; S5a-0b: v2 is superseded too, v3 is the only accepted schema.
            ("schema",): [None, "modops.autonomy-policy.v1", "modops.autonomy-policy.v2"],
            ("observed_launch_exemption_rule_sha256",): [True, False, 0, 1, "", "A" * 64, "a" * 63, "a" * 65, "a" * 64 + "\n", [], {}, "g" * 64],
            ("owner_amendment", "heading"): [None, "## ", "## " + "x" * 118, "## x\n", "## x\r", "# x"],
            ("owner_amendment", "sha256"): [True, "A" * 64, "a" * 63, "a" * 64 + "\n"],
            ("rights", "spdx"): [[], {"MIT": "EXCLUDE"}, {"MIT": True}, {"": "ALLOW"},
                                  {"MIT\n": "ALLOW"}, {"a" * 65: "ALLOW"}, {str(i): "ALLOW" for i in range(201)}],
            ("rights", "nexus_allowlist"): [{}, [{"mod_id": v} for v in range(1, 1002)],
                                            [{"mod_id": 1}, {"mod_id": 1}]],
            ("rights", "github_allowlist"): [{}, ["a/b"] * 1001, ["A/B", "a/b"], [None], ["a/b\n"],
                                              ["a" * 40 + "/b"], ["a/" + "b" * 101], ["a/b/c"]],
            ("acquisition", "routes"): [[], {}, [None], ["unknown"], ["github_digest", "github_digest"]],
            ("acquisition", "data_extensions"): [[], {}, [None], ["ESP"], ["esp\n"], ["x" * 11], ["esp", "esp"],
                                                 [str(i) for i in range(101)]],
            ("acquisition", "native_code_allowlist"): [{}, [{"source": "nexus", "id": str(i)} for i in range(1001)],
                                                       [{"source": "github", "id": "a"}] * 2],
            ("acquisition", "scan"): [None, "optional"],
            ("owner_pins",): [[], {"": "x"}, {"x" * 65: "a"}, {"x": ""}, {"x": True},
                              {"x": "a" * 141}, {str(i): "x" for i in range(201)}],
        }
        for keys, values in cases.items():
            for value in values:
                with self.subTest(keys=keys, value=str(value)[:100]):
                    p = policy()
                    node = p
                    for key in keys[:-1]:
                        node = node[key]
                    node[keys[-1]] = value
                    self.refuse(p)
        for name in a.CODE_CONSENTS:
            for value in (0, 1, "true", None):
                p = policy()
                p["code_paths"][name] = value
                self.refuse(p)
        for ext in "dll exe com cmd bat ps1 vbs js py jar msi scr pex psc swf gfx 7z zip rar".split():
            p = policy()
            p["acquisition"]["data_extensions"] = [ext]
            self.refuse(p)
        for value in (True, False, 0, 10**9 + 1, 1.0, "1"):
            p = policy()
            p["rights"]["nexus_allowlist"] = [{"mod_id": value}]
            self.refuse(p)
        for row in ({"source": "other", "id": "a"}, {"source": [], "id": "a"},
                    {"source": "github", "id": ""}, {"source": "nexus", "id": "a" * 141},
                    {"source": "nexus", "id": 1}):
            p = policy()
            p["acquisition"]["native_code_allowlist"] = [row]
            self.refuse(p)

    def test_caps_and_valid_boundaries(self):
        for key, (low, high) in a.CAP_RANGES.items():
            for value in (True, False, low - 1, high + 1, float(low), str(low), None):
                with self.subTest(key=key, value=value):
                    p = policy()
                    p["caps"][key] = value
                    self.refuse(p)
            for value in (low, high):
                p = policy()
                p["caps"][key] = value
                # PLAN-R3: paired totals rise with sub-cap maxima; new total minima lower their sub-cap.
                for sub, total in (("download_bytes", "network_bytes"), ("nexus_requests", "network_requests")):
                    if key == sub and value == high:
                        p["caps"][total] = a.CAP_RANGES[total][1]
                    if key == total and value == low:
                        p["caps"][sub] = a.CAP_RANGES[sub][0]
                a.load_policy(self.put(p))
        p = policy()
        p["owner_amendment"] = {"heading": "## " + "x" * 117, "sha256": "a" * 64}
        p["rights"] = {"spdx": {}, "nexus_allowlist": [{"mod_id": 1}, {"mod_id": 10**9}],
                       "github_allowlist": ["A" * 39 + "/" + "b" * 100]}
        # PLAN-R3: scan=not_performed_accepted is no longer an accepted boundary.
        p["acquisition"].update(routes=["nexus_premium"], scan="required",
                                # S2 PLAN-R3 P3-6 replaces unconstrained ids with exact source identities.
                                native_code_allowlist=[{"source": "github", "id": "a" * 39 + "/" + "b" * 100},
                                                       {"source": "nexus", "id": "mod:9999999999"}])
        p["owner_pins"] = {"a" * 64: "b" * 140}
        a.load_policy(self.put(p))
        p["acquisition"]["scan"] = "not_performed_accepted"
        self.refuse(p)
        for sub, total in (("download_bytes", "network_bytes"), ("nexus_requests", "network_requests")):
            p = policy()
            p["caps"][sub] = p["caps"][total] = 100
            a.load_policy(self.put(p))
            p["caps"][sub] += 1
            self.refuse(p)

    def test_native_code_id_formats_and_case_insensitive_duplicates(self):
        for source, ids in (("github", ["a" * 140, "a", "a/b/c", "a/b\n", "a" * 40 + "/b", "a/" + "b" * 101, "a/K"]),
                            ("nexus", ["1", "mod:0", "mod:01", "mod:-1", "mod:10000000000", "mod:1\n", "MOD:1"])):
            for identity in ids:
                with self.subTest(source=source, identity=identity):
                    p = policy()
                    p["acquisition"]["native_code_allowlist"] = [{"source": source, "id": identity}]
                    self.refuse(p)
        for source, identities in (("github", ["A/B", "a/b"]), ("nexus", ["mod:1", "mod:1"])):
            p = policy()
            p["acquisition"]["native_code_allowlist"] = [{"source": source, "id": identity} for identity in identities]
            self.refuse(p)
        p = policy()
        p["acquisition"]["native_code_allowlist"] = [{"source": "github", "id": "Owner/Repo.x_-"}, {"source": "nexus", "id": "mod:1"}]
        a.load_policy(self.put(p))

    def test_v3_exemption_rule_key_is_required_closed_and_null_or_lowercase_hex(self):
        p = policy()
        self.assertEqual(p["observed_launch_exemption_rule_sha256"], EXEMPTION_RULE_V1)  # bound at QS4 (2026-10-18)
        a.load_policy(self.put(p))
        p["observed_launch_exemption_rule_sha256"] = None  # and a null key is still a valid document (Table P row P1 refuses it at run time)
        a.load_policy(self.put(p))
        p["observed_launch_exemption_rule_sha256"] = "a" * 64
        a.load_policy(self.put(p))
        p = policy()
        del p["observed_launch_exemption_rule_sha256"]
        self.refuse(p)  # a v2-shaped document is never accepted as v3
        p["schema"] = "modops.autonomy-policy.v2"
        with self.assertRaisesRegex(a.AutonomyPolicyError, "schema v2 superseded"):
            a.load_policy(self.put(p))
        p = policy()
        p["schema"] = "modops.autonomy-policy.v2"
        with self.assertRaisesRegex(a.AutonomyPolicyError, "schema v2 superseded"):
            a.load_policy(self.put(p))
        self.assertEqual(a.POLICY_SCHEMA, "modops.autonomy-policy.v3")
        for name in a.CODE_CONSENTS:  # the shipped policy enables the four QS4 paths and localization_admission; the key alone enables nothing without the user's consent
            self.assertEqual(policy()["code_paths"][name], ALL_PATHS[name], name)

    def test_owner_delegation_is_an_optional_boolean_outside_the_code_paths(self):
        """route-1 (owner decision 2026-10-19): the optional top-level key owner_delegation is absent (false), true or false; anything else is invalid. The committed policy carries it as true
        since the ROUTE-1 enabling commit, and a policy without the key stays valid."""
        self.assertIs(policy()["owner_delegation"], True)
        without = policy()
        del without["owner_delegation"]
        self.put(without)
        self.assertNotIn("owner_delegation", a.load_policy(self.path)[1])
        self.assertNotIn("owner_delegation", a.CODE_CONSENTS)
        for value in (True, False):
            with self.subTest(value=value):
                p = policy()
                p["owner_delegation"] = value
                self.put(p)
                raw, loaded = a.load_policy(self.path)
                self.assertIs(loaded["owner_delegation"], value)
        for value in (None, "true", 1, 0, [], {}, [True], {"enabled": True}):
            with self.subTest(value=value):
                p = policy()
                p["owner_delegation"] = value
                self.refuse(p)
        p = policy()
        p["code_paths"]["owner_delegation"] = True
        self.refuse(p)

    def test_the_consent_limit_names_the_launcher_and_its_delegated_route(self):
        self.assertEqual(a.LIMITS["consent"], "Consent is a procedural record of the user's decision, not a defence against a process with the user's write access. "
                         "Only the launcher writes consent: the user's two clicks on the consent page, or the delegated route on the owner's word. No CLI command writes it.")
        self.assertNotIn("No agent", a.LIMITS["consent"])

    def test_v1_superseded_message_and_required_scan(self):
        p = policy()
        p["schema"] = "modops.autonomy-policy.v1"
        with self.assertRaisesRegex(a.AutonomyPolicyError, "schema v1 superseded"):
            a.load_policy(self.put(p))
        self.assertEqual(policy()["acquisition"]["scan"], "required")
        for scan in (True, False, 0, 1, "", [], {}, "not_performed_accepted"):
            p = policy()
            p["acquisition"]["scan"] = scan
            self.refuse(p)

    def test_bytes_duplicates_size_missing_unreadable(self):
        for raw in (b'{}', b'{"schema":1,"schema":2}', DEFAULT.replace(b'"attempts": 10', b'"attempts": 10, "attempts": 11'),
                    b"\xef\xbb\xbf" + DEFAULT, b"\xff", b"[" * 1500, b"NaN", b'"\\ud800"', DEFAULT + b" " * (256 << 10)):
            self.path.write_bytes(raw)
            with self.assertRaises(a.AutonomyPolicyError) as caught:
                a.load_policy(self.path)
            self.assertEqual(caught.exception.code, "POLICY_INVALID")
        self.path.write_bytes(DEFAULT + b" " * ((256 << 10) - len(DEFAULT)))
        a.load_policy(self.path)
        with self.assertRaises(a.AutonomyPolicyError) as caught:
            a.load_policy(self.root / "missing")
        self.assertEqual(caught.exception.code, "POLICY_MISSING")
        with mock.patch.object(Path, "open", side_effect=PermissionError("private path")):
            with self.assertRaises(a.AutonomyPolicyError) as caught:
                a.load_policy(self.path)
        self.assertEqual(caught.exception.code, "POLICY_UNREADABLE")
        self.assertNotIn("private path", str(caught.exception))


class SystemOnePolicyTests(TempCase):
    """S3a: the optional top-level key system_one holds the gates of the System-One questions; the schema stays v3 and a policy without it means no gates."""
    DEFECT = {"kind": "defect", "decision_threshold": 0.5, "min_precision": 0.9, "min_recall": 0.8, "max_false_negative_rate": 0.05, "min_frames_per_class": 20}
    POSITIVE = {"kind": "positive", "decision_threshold": 0.25, "min_precision": 0.0, "min_recall": 1, "max_false_negative_rate": None, "min_frames_per_class": 100000}

    def refuse(self, p):
        self.put(p)
        with self.assertRaises(a.AutonomyPolicyError) as caught:
            a.load_policy(self.path)
        self.assertEqual(caught.exception.code, "POLICY_INVALID")

    def with_gates(self, questions):
        p = policy()
        p["system_one"] = {"questions": questions}
        return p

    def test_a_policy_without_the_key_is_valid_and_has_no_gates(self):
        raw, p = a.load_policy(ROOT / a.POLICY_PATH)
        self.assertEqual(raw, DEFAULT)
        self.assertEqual(sha(raw), DEFAULT_SHA256)  # the shipped policy is byte-identical
        self.assertNotIn(b"system_one", DEFAULT)
        self.assertNotIn("system_one", p)
        self.assertEqual(a.system_one_gates(p), {"questions": {}})
        empty = self.with_gates({})
        a.load_policy(self.put(empty))
        self.assertEqual(a.gates_sha256(empty), a.gates_sha256(p))  # present but empty is the same as absent
        self.assertEqual(a.gates_sha256(p), sha(canonical({"questions": {}})))

    def test_valid_gates_of_both_kinds_and_their_bounds(self):
        p = self.with_gates({"health_bar": self.DEFECT, "main_menu": self.POSITIVE})
        raw, loaded = a.load_policy(self.put(p))
        self.assertEqual(loaded["system_one"], p["system_one"])
        self.assertEqual(a.gates_sha256(loaded), sha(canonical(p["system_one"])))
        self.assertNotEqual(a.gates_sha256(loaded), a.gates_sha256(policy()))
        for field, values in (("decision_threshold", [0.000001, 0.5, 0.999999]), ("min_precision", [0, 1, 0.0, 1.0, 0.5]), ("min_recall", [0, 1, 0.0, 1.0, 0.5]),
                              ("max_false_negative_rate", [0, 1, 0.0, 1.0, 0.5]), ("min_frames_per_class", [20, 100000])):
            for value in values:
                with self.subTest(field=field, value=value):
                    gate = dict(self.DEFECT, **{field: value})
                    a.load_policy(self.put(self.with_gates({"q": gate})))
        for key in ("a", "a" * 40, "q_1", "a0_"):
            a.load_policy(self.put(self.with_gates({key: self.DEFECT})))
        a.load_policy(self.put(self.with_gates({f"q{i}": self.DEFECT for i in range(32)})))

    def test_each_gate_field_refusal(self):
        cases = {
            "kind": [None, "", "Defect", "other", True, 1, ["defect"], {"defect": 1}],
            "decision_threshold": [0, 1, 0.0, 1.0, -0.1, 1.1, True, False, "0.5", None, [], float("nan"), float("inf"), -1e-9],
            "min_precision": [-0.1, 1.1, 2, -1, True, False, "0.5", None, [], float("nan")],
            "min_recall": [-0.1, 1.1, 2, -1, True, False, "0.5", None, [], float("nan")],
            "max_false_negative_rate": [None, -0.1, 1.1, 2, True, False, "0.1", [], float("nan")],
            "min_frames_per_class": [19, 0, -1, 100001, True, False, 20.0, 20.5, "20", None, []],
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=str(value)):
                    self.refuse(self.with_gates({"q": dict(self.DEFECT, **{field: value})}))
        for value in (0.1, 0, 1, False, True, "0.1", []):  # a positive gate has no false-negative limit
            with self.subTest(positive_limit=value):
                self.refuse(self.with_gates({"q": dict(self.POSITIVE, max_false_negative_rate=value)}))
        # an invalid kind on a gate that no other rule refuses (its false-negative limit is null, as a positive gate's is): only the kind rule can reject it
        a.load_policy(self.put(self.with_gates({"q": self.POSITIVE})))  # the control: the same gate with a valid kind loads
        for value in ("other", "", "Defect", None, 1, True, ["defect"]):
            with self.subTest(kind_only=value):
                self.put(self.with_gates({"q": dict(self.POSITIVE, kind=value)}))
                with self.assertRaises(a.AutonomyPolicyError) as caught:
                    a.load_policy(self.path)
                self.assertEqual(caught.exception.code, "POLICY_INVALID")
                self.assertIn("system_one gate kind", caught.exception.detail)  # the kind refusal itself, not another rule's
        for field in self.DEFECT:
            gate = dict(self.DEFECT)
            del gate[field]
            with self.subTest(missing=field):
                self.refuse(self.with_gates({"q": gate}))
        self.refuse(self.with_gates({"q": dict(self.DEFECT, extra=1)}))
        for gate in (None, [], "defect", 1, {}):
            self.refuse(self.with_gates({"q": gate}))

    def test_section_shape_count_and_key_refusals(self):
        for section in (None, [], "x", 1, {}, {"questions": []}, {"questions": None}, {"questions": "x"}, {"questions": {}, "extra": 1}, {"extra": {}}):
            with self.subTest(section=str(section)):
                p = policy()
                p["system_one"] = section
                self.refuse(p)
        self.refuse(self.with_gates({f"q{i}": self.DEFECT for i in range(33)}))
        for key in ("", "Q", "1q", "q-1", "q 1", "q\n", "a" * 41, "é"):
            with self.subTest(key=key):
                self.refuse(self.with_gates({key: self.DEFECT}))
        p = policy()
        p["system_one"] = {"questions": {"q": self.DEFECT}}
        p["system_two"] = {}
        self.refuse(p)  # the top level stays closed: system_one is the only optional key

    def test_the_gate_section_is_validated_by_the_helpers_too(self):
        with self.assertRaises(ValueError):
            a.system_one_gates({"system_one": {"questions": {"q": {}}}})
        with self.assertRaises(ValueError):
            a.gates_sha256({"system_one": []})
        self.assertEqual((a.MAX_GATES, a.GATE_KINDS), (32, ("defect", "positive")))


class DeveloperTests(TempCase):
    def git(self, *args):
        # Test writes are confined to this disposable repository, never the checkout.
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, timeout=20,
                              shell=False, env={k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}).stdout

    def checkout(self, blob=b"# Contract\n## Autonomy amendment\nApproved.\n", expected=None, flags=False, path=None, delegation=None):
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        (self.root / "config").mkdir(exist_ok=True)
        p = policy()
        p["owner_amendment"]["sha256"] = expected or sha(b"## Autonomy amendment\nApproved.\n")
        p["code_paths"] = dict.fromkeys(a.CODE_CONSENTS, flags)
        p.pop("owner_delegation", None)  # the committed policy carries the key now: delegation=None means a policy without it
        if delegation is not None:
            p["owner_delegation"] = delegation
        raw = canonical(p)
        (self.root / a.POLICY_PATH).write_bytes(raw)
        path = path or a.AMENDMENT_PATH
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_bytes(blob)
        self.git("add", "--", path, a.POLICY_PATH)
        self.git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false",
                 "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "--allow-empty", "-m", "synthetic fixture")
        return raw, p

    def test_heading_hash_all_pinned_cases(self):
        cases = [
            (b"# Contract\n## Autonomy amendment\nApproved.\n", "AMENDMENT_BOUND"),
            (b"# Contract\n## Autonomy amendment\nApproved.", "AMENDMENT_BOUND"),
            (b"## Autonomy amendment\nApproved.\n## Later\nNot hashed.\n", "AMENDMENT_BOUND"),
            (b"# Contract\n", "AMENDMENT_HEADING_MISSING"),
            (b"## Autonomy amendment\nApproved.\n## Autonomy amendment\n", "AMENDMENT_HEADING_DUPLICATED"),
            (b"## Autonomy amendment\r\nApproved.\r\n", "AMENDMENT_HEADING_MISSING"),
        ]
        for blob, reason in cases:
            with self.subTest(blob=blob):
                raw, p = self.checkout(blob)
                result = a.developer_layer(self.root, raw, p)
                self.assertEqual(result["mode"], "checkout")
                self.assertEqual(result["amendment_reason"], reason)
                self.assertEqual(result["amendment_bound"], reason == "AMENDMENT_BOUND")
                self.assertEqual(result["amendment_section_sha256"], p["owner_amendment"]["sha256"] if reason == "AMENDMENT_BOUND" else None)

    def test_a_section_committed_only_in_agents_md_is_not_bound(self):
        # Since 2026-10-18 the amendment lives in docs/AUTONOMY-AMENDMENT.md; the same section in AGENTS.md binds nothing.
        self.assertEqual(a.AMENDMENT_PATH, "docs/AUTONOMY-AMENDMENT.md")
        raw, p = self.checkout(path="AGENTS.md")
        result = a.developer_layer(self.root, raw, p)
        self.assertEqual(result["mode"], "checkout")
        self.assertEqual(result["amendment_reason"], "HEAD_AMENDMENT_UNREADABLE")
        self.assertFalse(result["amendment_bound"])
        self.assertIsNone(result["amendment_section_sha256"])

    def test_mismatch_and_bundle(self):
        raw, p = self.checkout()
        result = a.developer_layer(self.root, raw + b"\n", p)
        self.assertEqual(result["amendment_reason"], "HEAD_POLICY_MISMATCH")
        self.assertFalse(result["amendment_bound"])
        raw, p = self.checkout(expected="0" * 64)
        self.assertEqual(a.developer_layer(self.root, raw, p)["amendment_reason"], "AMENDMENT_SHA256_MISMATCH")
        nested = self.root / "nested"
        nested.mkdir()
        self.assertEqual(a.developer_layer(nested, raw, p)["mode"], "bundle")
        # S1b PLAN/R2 replaces the unimplemented-stamp refusal with an actual missing-stamp refusal.
        self.assertEqual(a.developer_layer(nested, raw, p)["amendment_reason"], "BUNDLE_STAMP_MISSING")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(a.developer_layer(tmp, raw, p)["amendment_reason"], "BUNDLE_STAMP_MISSING")
        # Working-copy amendment changes do not replace the HEAD section.
        (self.root / a.AMENDMENT_PATH).write_bytes(b"uncommitted")
        self.assertEqual(a.developer_layer(self.root, raw, p)["amendment_section_sha256"], sha(b"## Autonomy amendment\nApproved.\n"))

    def test_the_committed_policy_paths_are_enabled_but_every_one_still_needs_the_users_consent(self):  # D2 item 4
        """QS4 (2026-10-18): the shipped policy and amendment, committed to a synthetic repository, bind; with an empty consent store the four
        enabled paths (all five since the G4a enable) are configured but refuse for the missing consent (layer two). Nothing reads %APPDATA%."""
        private_only.require(a.AMENDMENT_PATH)
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        for rel in (a.POLICY_PATH, a.AMENDMENT_PATH):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_bytes((ROOT / rel).read_bytes())
        self.git("add", "--", a.AMENDMENT_PATH, a.POLICY_PATH)
        self.git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false",
                 "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "synthetic committed policy")
        empty = self.root / "empty-consent-store" / "autonomy-consent.json"  # absent: the user has granted nothing
        result = a.status(root=self.root, consent_path=empty)
        self.assertEqual((result["mode"], result["amendment_reason"], result["amendment_bound"]), ("checkout", "AMENDMENT_BOUND", True))
        self.assertEqual(result["amendment_section_sha256"], AMENDMENT_SHA256)
        for flag, row in result["code_paths"].items():
            with self.subTest(flag=flag):
                self.assertEqual((row["configured"], row["honoured"], row["reason"]),
                                 (True, False, "CONSENT_ABSENT") if ALL_PATHS[flag] else (False, False, "CODE_PATH_DISABLED"))
                self.assertFalse(a.enabled(flag, root=self.root, consent_path=empty))
        self.assertEqual(result["autonomy"], "DISABLED")
        # the user's consent, and only that, honours a path: autopilot's consent also covers automated_review; observed_launch is a separate grant
        doc = consent(AMENDMENT_SHA256)
        for name in doc["consents"]:
            doc["consents"][name]["granted"] = name == "autopilot"
        granted = self.put(doc)
        result = a.status(root=self.root, consent_path=granted)
        self.assertEqual({k: v["honoured"] for k, v in result["code_paths"].items()},
                         {"autopilot": True, "automated_review": True, "network_capture": False, "observed_launch": False, "localization_admission": False, **CAPABILITY_PATHS_OFF})
        self.assertEqual(result["code_paths"]["observed_launch"]["reason"], "CONSENT_NOT_GRANTED")
        self.assertEqual(result["autonomy"], "PARTIAL")

    def test_a_grant_recorded_under_an_earlier_autopilot_or_observed_launch_statement_honours_nothing(self):
        """B1-1 (review b-1): the autopilot statement now discloses the owner-supplied route. The observed_launch statement disclosed the wait before the launch (D5) and,
        by the owner decision of 2026-10-18, no longer does. A consent file recorded under either earlier text (for observed_launch: the D5 text or the one before it)
        reads CONSENT_STATEMENT_CHANGED, so autopilot (and with it automated_review and the owner-supplied route) and
        observed_launch are not honoured until the user grants again on the launcher consent page; the grants that did not change stay honoured."""
        self.checkout(flags=True)
        fresh = a.status(root=self.root, consent_path=self.put(consent()))
        self.assertEqual({k: v["honoured"] for k, v in fresh["code_paths"].items() if k in a.LEGACY_CODE_PATHS},   # AUTO-S0: the capability paths have no recorded consent here
                         {"autopilot": True, "automated_review": True, "network_capture": True, "observed_launch": True, "localization_admission": True})
        for names, earlier in ((("autopilot",), EARLIER_STATEMENT_SHA256), (("observed_launch",), EARLIER_STATEMENT_SHA256), (("observed_launch",), OLDER_STATEMENT_SHA256),
                               (("autopilot", "observed_launch"), EARLIER_STATEMENT_SHA256)):
            with self.subTest(names=names, earlier=earlier[names[0]][:8]):
                doc = consent()
                for name in names:
                    doc["consents"][name]["statement_sha256"] = earlier[name]
                path = self.put(doc)
                loaded = a.load_consent(path)["consents"]
                for name in names:
                    self.assertEqual(loaded[name], {"granted": False, "reason": "CONSENT_STATEMENT_CHANGED"})
                result = a.status(root=self.root, consent_path=path)
                honoured = {k: v["honoured"] for k, v in result["code_paths"].items() if k in a.LEGACY_CODE_PATHS}
                self.assertEqual(honoured, {"autopilot": "autopilot" not in names, "automated_review": "autopilot" not in names, "network_capture": True,
                                            "observed_launch": "observed_launch" not in names, "localization_admission": True})
                for flag in ("autopilot", "automated_review") if "autopilot" in names else ():
                    self.assertEqual(result["code_paths"][flag]["reason"], "CONSENT_STATEMENT_CHANGED")
                    self.assertFalse(a.enabled(flag, root=self.root, consent_path=path))
                if "observed_launch" in names:
                    self.assertEqual(result["code_paths"]["observed_launch"]["reason"], "CONSENT_STATEMENT_CHANGED")
                    self.assertFalse(a.enabled("observed_launch", root=self.root, consent_path=path))

    def test_a_g4a_localization_admission_grant_is_stale_and_keeps_the_font_gate_closed(self):
        """L2F3 (G4FA-FINAL-1 review): a localization_admission consent recorded under the G4a text (fca23bb8) reads CONSENT_STATEMENT_CHANGED, is not granted, and the
        font gate stays closed for that snapshot, while the same checkout with a current grant opens it."""
        self.checkout(flags=True)
        raw = (self.root / a.POLICY_PATH).read_bytes()
        _, policy = a.load_policy(ROOT / a.POLICY_PATH)   # the committed policy: personal-use right and the font row
        fresh = a.status(root=self.root, consent_path=self.put(consent()))
        section = {fresh["amendment_section_sha256"]}   # the synthetic fixture's section stands for the pinned one
        with mock.patch.object(a, "PERSONAL_USE_AMENDMENT_SHA256", frozenset(section)), mock.patch.object(a, "FONT_ROUTE_AMENDMENT_SHA256", frozenset(section)):
            self.assertTrue(a.font_gate_open(fresh, raw, policy), "control: a current grant opens the gate")
        doc = consent()
        doc["consents"]["localization_admission"]["statement_sha256"] = EARLIER_STATEMENT_SHA256["localization_admission"]
        self.assertEqual(EARLIER_STATEMENT_SHA256["localization_admission"][:8], "fca23bb8")
        path = self.put(doc)
        self.assertEqual(a.load_consent(path)["consents"]["localization_admission"], {"granted": False, "reason": "CONSENT_STATEMENT_CHANGED"})
        stale = a.status(root=self.root, consent_path=path)
        self.assertFalse(stale["code_paths"]["localization_admission"]["honoured"])
        self.assertEqual(stale["code_paths"]["localization_admission"]["reason"], "CONSENT_STATEMENT_CHANGED")
        with mock.patch.object(a, "PERSONAL_USE_AMENDMENT_SHA256", frozenset(section)), mock.patch.object(a, "FONT_ROUTE_AMENDMENT_SHA256", frozenset(section)):
            self.assertFalse(a.font_gate_open(stale, raw, policy))

    def test_a_grant_is_bound_to_the_amendment_section_and_the_consent_revision(self):
        """AUTO-S0 repair D4 (review S0-1): the same statement text under a changed and rebound amendment, or under another consent revision, does not honour an old grant;
        a grant given again under the current section and revision does. The binding is checked by status(), not by the launcher."""
        v1 = b"## Autonomy amendment\nApproved.\n"
        v2 = b"## Autonomy amendment\nApproved again, in other words.\n"
        self.checkout(blob=b"# Contract\n" + v1, expected=sha(v1), flags=True)
        old_grant = self.put(consent(sha(v1)))
        first = a.status(root=self.root, consent_path=old_grant)
        self.assertEqual((first["amendment_bound"], first["amendment_section_sha256"], first["consent_revision"]), (True, sha(v1), a.CONSENT_REVISION))
        self.assertTrue(all(row["granted"] for name, row in first["consents"].items() if name in a.CONSENT_STATEMENTS))
        self.assertEqual(first["autonomy"], "ENABLED")
        # the amendment is changed and rebound (policy digest and committed section both move); the statements are byte for byte the same
        self.checkout(blob=b"# Contract\n" + v2, expected=sha(v2), flags=True)
        stale = a.status(root=self.root, consent_path=old_grant)
        self.assertEqual((stale["amendment_bound"], stale["amendment_section_sha256"]), (True, sha(v2)))
        self.assertEqual(a.load_consent(old_grant)["consents"]["autopilot"], {"granted": True, "reason": "CONSENT_GRANTED"}, "control: the statement itself is unchanged")
        for name in a.CONSENT_STATEMENTS:
            self.assertEqual(stale["consents"][name], {"granted": False, "reason": "CONSENT_AMENDMENT_CHANGED"})
        self.assertEqual({k: v["honoured"] for k, v in stale["code_paths"].items()}, {k: False for k in stale["code_paths"]})
        self.assertEqual(stale["autonomy"], "DISABLED")
        self.assertFalse(a.enabled("autopilot", root=self.root, consent_path=old_grant))
        self.assertTrue(all(v["reason"] == "CONSENT_AMENDMENT_CHANGED" for k, v in stale["code_paths"].items() if k in a.LEGACY_CODE_PATHS))
        fresh = a.status(root=self.root, consent_path=self.put(consent(sha(v2))))
        self.assertEqual(fresh["autonomy"], "ENABLED")
        self.assertTrue(a.enabled("autopilot", root=self.root, consent_path=self.path))

    def test_a_grant_without_the_binding_or_under_another_revision_is_not_granted(self):
        self.checkout(flags=True)
        for label, doc, reason in (("no binding fields at all (every grant before the repair)", consent(False), "CONSENT_REVISION_CHANGED"),
                                   ("an earlier revision", consent(revision=a.CONSENT_REVISION - 1), "CONSENT_REVISION_CHANGED"),
                                   ("a later revision", consent(revision=a.CONSENT_REVISION + 1), "CONSENT_REVISION_CHANGED"),
                                   ("a null revision", consent(revision=0), "CONSENT_REVISION_CHANGED"),
                                   ("another section", consent("f" * 64), "CONSENT_AMENDMENT_CHANGED")):
            with self.subTest(label):
                if label == "a null revision":
                    for row in doc["consents"].values():
                        row["revision"] = None
                path = self.put(doc)
                result = a.status(root=self.root, consent_path=path)
                for name in a.CONSENT_STATEMENTS:
                    self.assertEqual(result["consents"][name], {"granted": False, "reason": reason}, name)
                self.assertEqual(result["autonomy"], "DISABLED")
                self.assertFalse(a.enabled("autopilot", root=self.root, consent_path=path))
        # a binding with an invalid shape makes the whole record malformed
        for field, value in (("amendment_sha256", "short"), ("amendment_sha256", 5), ("revision", "2"), ("revision", True), ("revision", -1)):
            with self.subTest(field=field, value=value):
                doc = consent()
                doc["consents"]["autopilot"][field] = value
                path = self.put(doc)
                self.assertEqual(a.load_consent(path)["consent_reason"], "CONSENT_MALFORMED")
        doc = consent()
        doc["consents"]["autopilot"]["extra"] = 1
        self.assertEqual(a.load_consent(self.put(doc))["consent_reason"], "CONSENT_MALFORMED")
        # the capability statements stay outside the four-statement reader, bound or not
        self.assertEqual(set(a.CONSENT_STATEMENTS), {"autopilot", "network_capture", "observed_launch", "localization_admission"})

    def test_status_reports_owner_delegation_as_policy_valid_bound_and_configured(self):
        """route-1: owner_delegation = {configured, honoured, reason}; honoured only when the policy is valid, the amendment binds and the key is true. code_paths and autonomy are unchanged."""
        cp = self.put(consent())
        expected = {None: (False, False, "OWNER_DELEGATION_DISABLED"), False: (False, False, "OWNER_DELEGATION_DISABLED"), True: (True, True, "ENABLED")}
        for delegation, (configured, honoured, reason) in expected.items():
            with self.subTest(delegation=delegation):
                self.checkout(flags=True, delegation=delegation)
                result = a.status(root=self.root, consent_path=cp)
                self.assertEqual(result["owner_delegation"], {"configured": configured, "honoured": honoured, "reason": reason})
                self.assertEqual(list(result["code_paths"]), list(a.CODE_CONSENTS))
                self.assertEqual(result["autonomy"], "ENABLED")
                self.assertFalse(a.enabled("owner_delegation", root=self.root, consent_path=cp))
        # without the consent file the route is still honoured by the policy alone: the route's consent is the owner's word, not a code path
        self.checkout(flags=False, delegation=True)
        off = a.status(root=self.root, consent_path=self.root / "absent-consent.json")
        self.assertEqual(off["autonomy"], "DISABLED")
        self.assertEqual(off["owner_delegation"], {"configured": True, "honoured": True, "reason": "ENABLED"})
        # the amendment does not bind: configured but not honoured, with the binding reason
        self.checkout(expected="0" * 64, delegation=True)
        unbound = a.status(root=self.root, consent_path=cp)
        self.assertEqual(unbound["owner_delegation"], {"configured": True, "honoured": False, "reason": "AMENDMENT_SHA256_MISMATCH"})
        # a bundle without a stamp
        nested = self.root / "nested"
        nested.mkdir(exist_ok=True)
        (nested / "config").mkdir(exist_ok=True)
        (nested / a.POLICY_PATH).write_bytes((self.root / a.POLICY_PATH).read_bytes())
        bundle = a.status(root=nested, consent_path=cp)
        self.assertEqual(bundle["owner_delegation"], {"configured": True, "honoured": False, "reason": "BUNDLE_STAMP_MISSING"})
        # an invalid policy
        (self.root / a.POLICY_PATH).write_bytes(b"{}")
        invalid = a.status(root=self.root, consent_path=cp)
        self.assertEqual(invalid["owner_delegation"], {"configured": False, "honoured": False, "reason": "POLICY_INVALID"})
        # a non-boolean key makes the whole policy invalid
        self.checkout(flags=True, delegation=True)
        p = json.loads((self.root / a.POLICY_PATH).read_bytes())
        p["owner_delegation"] = "true"
        (self.root / a.POLICY_PATH).write_bytes(canonical(p))
        broken = a.status(root=self.root, consent_path=cp)
        self.assertEqual(broken["owner_delegation"], {"configured": False, "honoured": False, "reason": "POLICY_INVALID"})
        self.assertEqual(broken["autonomy"], "DISABLED")

    def test_the_committed_policy_honours_owner_delegation(self):
        """The ROUTE-1 enabling commit: the committed policy and amendment bytes, committed to a disposable repository, make the status honour owner_delegation (valid policy, bound amendment,
        key true) with no consent file, because the route's consent is the owner's word and the key is not a code path. The same policy without the key is not honoured."""
        private_only.require("docs/AUTONOMY-AMENDMENT.md")
        raw, loaded = a.load_policy(ROOT / a.POLICY_PATH)
        self.assertIs(loaded["owner_delegation"], True)
        self.assertNotIn("owner_delegation", a.CODE_CONSENTS)
        self.assertNotIn("owner_delegation", loaded["code_paths"])
        amendment = (ROOT / a.AMENDMENT_PATH).read_bytes()
        for label, policy_bytes, expected in (("committed", raw, {"configured": True, "honoured": True, "reason": "ENABLED"}),
                                              ("without the key", canonical({k: v for k, v in loaded.items() if k != "owner_delegation"}),
                                               {"configured": False, "honoured": False, "reason": "OWNER_DELEGATION_DISABLED"})):
            with self.subTest(label):
                root = self.root / label.replace(" ", "-")
                root.mkdir()
                git = lambda *args: subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, timeout=20, shell=False,
                                                   env={k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}).stdout
                git("init", "--quiet")
                git("config", "core.autocrlf", "false")
                (root / "config").mkdir()
                (root / "docs").mkdir()
                (root / a.POLICY_PATH).write_bytes(policy_bytes)
                (root / a.AMENDMENT_PATH).write_bytes(amendment)
                git("add", "--", a.AMENDMENT_PATH, a.POLICY_PATH)
                git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                    "commit", "--quiet", "-m", "synthetic fixture")
                result = a.status(root=root, consent_path=self.root / "absent-consent.json")
                self.assertTrue(result["amendment_bound"], result["amendment_reason"])
                self.assertEqual(result["owner_delegation"], expected)
                self.assertEqual(result["autonomy"], "DISABLED")  # no consent file: every code path stays off, the route is a separate gate

    def test_bounded_git_environment_and_failures(self):
        raw, p = self.checkout()
        real = subprocess.run
        with mock.patch.dict(os.environ, {"GIT_DIR": "bad", "git_work_tree": "bad"}), mock.patch.object(a.subprocess, "run", wraps=real) as call:
            self.assertTrue(a.developer_layer(self.root, raw, p)["amendment_bound"])
            for item in call.call_args_list:
                self.assertIsInstance(item.args[0], list)
                self.assertFalse(item.kwargs["shell"])
                self.assertEqual(item.kwargs["timeout"], 20)
                self.assertFalse(any(k.upper().startswith("GIT_") for k in item.kwargs["env"]))
        for exc in (FileNotFoundError(), subprocess.TimeoutExpired("git", 20), subprocess.CalledProcessError(1, "git")):
            with mock.patch.object(a, "_git", side_effect=exc):
                self.assertFalse(a.developer_layer(self.root, raw, p)["amendment_bound"])
        for index, reason in ((1, "HEAD_POLICY_UNREADABLE"), (2, "HEAD_AMENDMENT_UNREADABLE")):
            outputs = [str(self.root).encode(), raw, b"irrelevant"]
            outputs[index] = subprocess.CalledProcessError(1, "git")
            with mock.patch.object(a, "_git", side_effect=outputs):
                self.assertEqual(a.developer_layer(self.root, raw, p)["amendment_reason"], reason)

    def test_enabled_mapping_status_and_read_once(self):
        raw, p = self.checkout(flags=True)
        cp = self.put(consent())
        real_open = Path.open
        policy_reads = []
        def opening(path, *args, **kwargs):
            if path == self.root / a.POLICY_PATH:
                policy_reads.append(path)
            return real_open(path, *args, **kwargs)
        with mock.patch.object(Path, "open", opening):
            full = a.status(root=self.root, consent_path=cp)
        self.assertEqual(len(policy_reads), 1)
        self.assertEqual(full["autonomy"], "ENABLED")
        self.assertEqual(full["policy_path"], a.POLICY_PATH)
        self.assertEqual(full["policy_sha256"], sha(raw))
        self.assertEqual(list(full["consent_statements"]), list(a.CONSENT_STATEMENTS))
        self.assertEqual(full["consent_statements"], {name: {"text": text, "sha256": STATEMENT_SHA256[name]}
                                                    for name, text in a.CONSENT_STATEMENTS.items()})
        for consent_name in a.CONSENT_STATEMENTS:
            doc = consent()
            doc["consents"][consent_name]["granted"] = False
            self.put(doc)
            result = a.status(root=self.root, consent_path=cp)
            self.assertEqual(result["autonomy"], "PARTIAL")
            for flag, required in a.CODE_CONSENTS.items():
                expected = required != consent_name and flag in a.LEGACY_CODE_PATHS   # AUTO-S0: a capability path has no recorded consent here, so it is never honoured
                self.assertEqual(result["code_paths"][flag]["honoured"], expected)
                self.assertEqual(a.enabled(flag, root=self.root, consent_path=cp), expected)
        self.assertFalse(a.enabled("unknown"))
        self.assertFalse(a.enabled([]))
        self.assertEqual(a.code_path_status("unknown", full)["reason"], "UNKNOWN_CODE_PATH")
        self.checkout(flags=False)
        self.put(consent())
        off = a.status(root=self.root, consent_path=cp)
        self.assertEqual(off["autonomy"], "DISABLED")
        self.assertTrue(all(v["reason"] == "CODE_PATH_DISABLED" for v in off["code_paths"].values()))
        (self.root / a.POLICY_PATH).write_bytes(b"{}")
        self.assertEqual(a.status(root=self.root, consent_path=cp)["autonomy"], "DISABLED")
        self.assertFalse(a.enabled("autopilot", root=self.root, consent_path=cp))


class BundleTests(TempCase):
    def test_reasons_in_order_and_bound(self):
        p = policy()
        p["owner_amendment"]["sha256"] = None  # the shipped policy is bound since S0; this walk starts unset
        raw = canonical(p)
        stamp_path = self.root / a.BUILD_PATH
        stamp_path.parent.mkdir()
        stamp = {"schema": a.BUILD_SCHEMA, "policy_sha256": sha(raw),
                 "amendment_section_sha256": "a" * 64, "source_head": "b" * 40}
        def check(reason):
            result = a.developer_layer(self.root, raw, p)
            self.assertEqual(result["mode"], "bundle")
            self.assertEqual(result["amendment_reason"], reason)
            self.assertEqual(result["amendment_bound"], reason == "AMENDMENT_BOUND")
            self.assertEqual(result["amendment_section_sha256"], "a" * 64 if reason == "AMENDMENT_BOUND" else None)
        check("BUNDLE_STAMP_MISSING")
        malformed = [b"{}", b"\xff", b"[" * 1500, b"x" * 4097, b"\xef\xbb\xbf" + canonical(stamp),
                     canonical(stamp).replace(b'"schema":', b'"schema":0,"schema":'),
                     canonical(stamp | {"extra": 1}), canonical(stamp | {"schema": "wrong"})]
        for field in ("policy_sha256", "amendment_section_sha256", "source_head"):
            for value in (None, "A" * 64, "b" * 41, "b" * 64 + "\n"):
                malformed.append(canonical(stamp | {field: value}))
        for bad in malformed:
            stamp_path.write_bytes(bad)
            check("BUNDLE_STAMP_INVALID")
        with mock.patch.object(Path, "open", side_effect=PermissionError()):
            check("BUNDLE_STAMP_INVALID")
        self.put(stamp | {"policy_sha256": "0" * 64}, stamp_path)
        check("BUNDLE_STAMP_POLICY_MISMATCH")
        self.put(stamp, stamp_path)
        check("AMENDMENT_SHA256_UNSET")
        p["owner_amendment"]["sha256"] = "c" * 64
        raw = canonical(p)
        stamp["policy_sha256"] = sha(raw)
        self.put(stamp, stamp_path)
        check("BUNDLE_STAMP_AMENDMENT_MISMATCH")
        p["owner_amendment"]["sha256"] = "a" * 64
        raw = canonical(p)
        stamp["policy_sha256"] = sha(raw)
        for head in ("b" * 40, "b" * 64):
            self.put(stamp | {"source_head": head}, stamp_path)
            check("AMENDMENT_BOUND")


class BuildStampTests(TempCase):
    # Reuse only the synthetic Git helpers, without rerunning inherited developer tests.
    git = DeveloperTests.git
    checkout = DeveloperTests.checkout

    def fixture(self):
        raw, p = self.checkout()
        (self.root / "tools").mkdir()
        (self.root / "tools/autonomy.py").write_bytes(b"# synthetic payload\n")
        (self.root / "config/modops-rules.json").write_bytes(b'{"qa_profile":"private"}\n')
        self.git("add", "--", "tools", "config")
        self.git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false",
                 "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "synthetic payload")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name)
        self.paths = [a.POLICY_PATH, "config/modops-rules.json", "tools/autonomy.py"]
        for path in self.paths:
            target = self.stage / path
            target.parent.mkdir(exist_ok=True)
            target.write_bytes((self.root / path).read_bytes())
        (self.stage / "config/modops-rules.json").write_bytes(b'{"qa_profile":""}\n')
        self.list = self.stage / "payload-list.txt"
        self.list.write_bytes(("#paths config\ttools/autonomy.py\n" + "\n".join(self.paths) + "\n").encode())
        self.out = self.stage / "stamp.json"
        return raw, p

    def command(self):
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/autonomy.py"), "build-stamp",
                               "--root", str(self.root), "--stage", str(self.stage), "--payload-list", str(self.list),
                               "--out", str(self.out)], capture_output=True, timeout=120, shell=False)
        self.assertEqual(done.stderr, b"")
        self.assertEqual(len(done.stdout.splitlines()), 1)
        if done.returncode != 0:
            self.assertFalse(self.out.exists())
        self.assertFalse(Path(str(self.out) + ".tmp").exists())
        return done.returncode, done.stdout.decode().strip()

    def test_clean_exact_bytes_and_no_checkout_writes(self):
        raw, p = self.fixture()
        before = self.git("status", "--porcelain=v1", "--untracked-files=all")
        self.assertEqual(self.command(), (0, "BOUND " + sha(raw)))
        expected = {"schema": a.BUILD_SCHEMA, "policy_sha256": sha(raw),
                    "amendment_section_sha256": p["owner_amendment"]["sha256"],
                    "source_head": self.git("rev-parse", "HEAD").decode().strip()}
        self.assertEqual(self.out.read_bytes(), json.dumps(expected, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n")
        self.assertEqual(self.git("status", "--porcelain=v1", "--untracked-files=all"), before)

    def test_staged_dirty_bytes_and_rules_exception(self):
        self.fixture()
        target = self.stage / "tools/autonomy.py"
        original = target.read_bytes()
        for changed in (original + b"# changed\n", original.replace(b"\n", b"\r\n")):
            target.write_bytes(changed)
            self.assertEqual(self.command(), (3, "NOT_BOUND PAYLOAD_NOT_HEAD"))
        target.write_bytes(original)
        # Even if the checkout reverted after staging, staged bytes are authoritative above.
        (self.root / "config/modops-rules.json").write_bytes(b"changed checkout rules")
        self.assertEqual(self.command(), (3, "NOT_BOUND PAYLOAD_NOT_HEAD"))

    def test_payload_set_exact_and_missing_file(self):
        self.fixture()
        original = self.list.read_bytes()
        self.list.write_bytes(original.replace(b"config/modops-rules.json\n", b""))
        self.assertEqual(self.command(), (3, "NOT_BOUND PAYLOAD_NOT_HEAD"))
        self.list.write_bytes(original + b"tools/extra.py\n")
        self.assertEqual(self.command(), (3, "NOT_BOUND PAYLOAD_NOT_HEAD"))
        self.list.write_bytes(original)
        (self.stage / "tools/autonomy.py").unlink()
        self.assertEqual(self.command(), (3, "NOT_BOUND PAYLOAD_NOT_HEAD"))

    def test_invalid_lists_error_without_output(self):
        self.fixture()
        original = self.list.read_bytes()
        for bad in (b"", b"\xef\xbb\xbf" + original, original.replace(b"\n", b"\r\n"),
                    original + b"tools/autonomy.py\n", original.replace(b"#paths ", b"#wrong "),
                    original.replace(b"config/autonomy-policy.json\n", b"")):
            self.list.write_bytes(bad)
            self.assertEqual(self.command(), (2, "ERROR ValueError"))
        for bad in (b"../escape", b"/rooted", b"\\rooted", b"C:drive", b"a/../b", b"a\\b", b"a//b"):
            self.list.write_bytes(original + bad + b"\n")
            self.assertEqual(self.command(), (2, "ERROR ValueError"))

    def test_not_bound_no_checkout_and_invalid_policy(self):
        self.fixture()
        (self.root / a.POLICY_PATH).write_bytes((self.root / a.POLICY_PATH).read_bytes() + b"\n")
        self.assertEqual(self.command(), (3, "NOT_BOUND HEAD_POLICY_MISMATCH"))
        (self.root / a.POLICY_PATH).write_bytes(b"{}")
        self.assertEqual(self.command(), (2, "ERROR AutonomyPolicyError"))
        self.root = self.stage  # no Git here; even a forged existing bundle stamp is never consulted
        self.put({"schema": a.BUILD_SCHEMA}, self.root / a.BUILD_PATH)
        # Output outside the root is required even for refusals.
        self.out = self.path
        self.assertEqual(self.command(), (3, "NOT_BOUND NOT_A_CHECKOUT"))

    def test_nested_checkout_never_reads_a_bundle_stamp(self):
        self.fixture()
        nested = self.root / "nested"
        nested.mkdir()
        # No policy is needed to diagnose NOT_A_CHECKOUT, and no existing stamp may be consulted.
        with mock.patch.object(a, "_bundle_layer", side_effect=AssertionError("stamp consulted")):
            self.assertEqual(a.build_stamp(nested, self.stage, self.list, self.out), (3, "NOT_BOUND NOT_A_CHECKOUT"))
        self.assertFalse(self.out.exists())

    def test_unapproved_amendment_and_argument_error(self):
        self.fixture()
        p = json.loads((self.root / a.POLICY_PATH).read_bytes())
        p["owner_amendment"]["sha256"] = None
        self.put(p, self.root / a.POLICY_PATH)
        self.git("add", "--", a.POLICY_PATH)
        self.git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false",
                 "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "synthetic unapproved amendment")
        self.assertEqual(self.command(), (3, "NOT_BOUND AMENDMENT_SHA256_UNSET"))
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            self.assertEqual(a.main(["build-stamp"]), 2)
        self.assertEqual(captured.getvalue(), "ERROR invalid arguments\n")

    def test_head_moved_and_atomic_error(self):
        self.fixture()
        real = a._git
        count = 0
        def moving(root, *args):
            nonlocal count
            result = real(root, *args)
            if args == ("rev-parse", "HEAD"):
                count += 1
                if count == 2:
                    return b"0" * 40 + b"\n"
            return result
        with mock.patch.object(a, "_git", side_effect=moving):
            self.assertEqual(a.build_stamp(self.root, self.stage, self.list, self.out), (2, "ERROR HEAD_MOVED"))
        self.assertFalse(self.out.exists())
        with mock.patch.object(a.os, "replace", side_effect=OSError()):
            self.assertEqual(a.build_stamp(self.root, self.stage, self.list, self.out), (2, "ERROR OSError"))
        self.assertFalse(self.out.exists())
        self.assertFalse(Path(str(self.out) + ".tmp").exists())
        data = b"synthetic sha256 repository blob\n"
        self.path.write_bytes(data)
        self.assertEqual(a._blob_id(self.path, "a" * 64), hashlib.sha256(b"blob %d\0" % len(data) + data).hexdigest())


class ConsentTests(TempCase):
    def test_shared_csharp_literal(self):
        # S1b PLAN-R2 P2-4: exactly the same document is parsed and compared by CoreTests.
        # AUTO-S0 repair D4: the row carries the amendment section digest and the consent revision the launcher bound it to (the C# literal has the same two fields).
        section = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        raw = (b'{"schema":"modops.autonomy-consent.v1","consents":{"network_capture":{"granted":true,"statement_sha256":"c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e",'
               b'"at":"2026-10-07T00:00:00Z","amendment_sha256":"' + section.encode() + b'","revision":3}}}')
        self.path.write_bytes(raw)
        loaded = a.load_consent(self.path)
        result = loaded["consents"]
        for name, row in result.items():
            self.assertEqual(row, {"granted": name == "network_capture", "reason": "CONSENT_GRANTED" if name == "network_capture" else "CONSENT_ABSENT"})
        self.assertEqual(loaded["consent_bindings"]["network_capture"], {"amendment_sha256": section, "revision": 3})
        self.assertEqual(a.CONSENT_REVISION, 3)
        self.put({"schema": a.CONSENT_SCHEMA, "consents": {}})
        self.assertTrue(all(row["reason"] == "CONSENT_ABSENT" for row in a.load_consent(self.path)["consents"].values()))

    def test_absent_unresolved_unreadable_and_valid(self):
        result = a.load_consent(self.path)
        self.assertEqual(result["consent_reason"], "CONSENT_ABSENT")
        self.assertTrue(result["consent_path_resolved"])
        with mock.patch.object(a, "_consent_path", return_value=None):
            self.assertEqual(a.load_consent(None)["consent_reason"], "CONSENT_PATH_UNRESOLVED")
        with mock.patch.object(Path, "open", side_effect=PermissionError()):
            self.assertEqual(a.load_consent(self.path)["consent_reason"], "CONSENT_UNREADABLE")
        self.put(consent())
        result = a.load_consent(self.path)
        self.assertEqual(result["consent_sha256"], sha(self.path.read_bytes()))
        self.assertTrue(all(result["consents"][name]["granted"] for name in a.CONSENT_STATEMENTS))
        # AUTO-S0: the thirteen capability statements are reported too, and read as absent where the file holds no row for them
        self.assertEqual({name: row["reason"] for name, row in result["consents"].items() if name not in a.CONSENT_STATEMENTS},
                         dict.fromkeys(a.CAPABILITY_PATHS, "CONSENT_ABSENT"))
        self.assertNotIn(str(self.path), json.dumps(result))

    def test_stale_false_and_absent_entries(self):
        doc = consent()
        doc["consents"]["autopilot"]["statement_sha256"] = "0" * 64
        doc["consents"]["network_capture"]["granted"] = False
        del doc["consents"]["observed_launch"]
        result = a.load_consent(self.put(doc))["consents"]
        self.assertEqual(result["autopilot"], {"granted": False, "reason": "CONSENT_STATEMENT_CHANGED"})
        self.assertEqual(result["network_capture"]["reason"], "CONSENT_NOT_GRANTED")
        self.assertEqual(result["observed_launch"]["reason"], "CONSENT_ABSENT")
        self.assertTrue(result["localization_admission"]["granted"])

    def test_whole_file_malformed(self):
        mutations = [lambda d: d.update(extra=1), lambda d: d.pop("schema"), lambda d: d.update(schema="wrong"),
                     lambda d: d.update(consents=[]), lambda d: d["consents"].update(automated_review=d["consents"]["autopilot"])]
        for field, values in {"granted": [1, "true", None], "at": ["", "x" * 65, None],
                              "statement_sha256": ["A" * 64, "0" * 63, "0" * 64 + "\n", None]}.items():
            for value in values:
                mutations.append(lambda d, field=field, value=value: d["consents"]["autopilot"].update({field: value}))
        mutations += [lambda d: d["consents"]["autopilot"].update(extra=1),
                      lambda d: d["consents"]["autopilot"].pop("at")]
        for mutation in mutations:
            doc = consent()
            mutation(doc)
            result = a.load_consent(self.put(doc))
            self.assertEqual(result["consent_reason"], "CONSENT_MALFORMED")
            self.assertFalse(any(v["granted"] for v in result["consents"].values()))
        for raw in (b"\xef\xbb\xbf" + canonical(consent()), b"\xff", b"x" * ((64 << 10) + 1),
                    b'{"schema":1,"schema":2}', canonical(consent()).replace(b'"granted":true', b'"granted":true,"granted":true', 1)):
            self.path.write_bytes(raw)
            self.assertEqual(a.load_consent(self.path)["consent_reason"], "CONSENT_MALFORMED")

    def test_known_folder_not_environment_and_non_windows(self):
        with mock.patch.object(a.os, "name", "posix"), mock.patch.dict(os.environ, {"APPDATA": str(self.root)}):
            self.assertIsNone(a._consent_path())
        if os.name == "nt":
            with mock.patch.dict(os.environ, {"APPDATA": str(self.root)}):
                resolved = a._consent_path()
            self.assertIsNotNone(resolved)
            self.assertNotEqual(resolved, self.root / "SkyrimModOps/autonomy-consent.json")


class KnownFolderTests(TempCase):
    @unittest.skipUnless(os.name == "nt", "Windows known-folder ABI")
    def test_s33d_guid_bytes_flags_free_and_consent_share_one_resolver(self):
        import ctypes
        import uuid
        self.assertEqual(a.FOLDERID_LocalAppData, "F1B32785-6FBA-4FCF-9D55-7B8E7F157091")
        self.assertEqual(a.FOLDERID_RoamingAppData, "3EB685DB-65F9-4CF6-A03A-E3EF65729F3D")
        buffer = ctypes.create_unicode_buffer(str(self.root))
        ids, frees = [], []
        def get(folder, flags, token, out):
            ids.append(ctypes.string_at(folder, 16))
            self.assertEqual(flags, 0x4000)  # KF_FLAG_DONT_VERIFY, never CREATE
            self.assertIsNone(token)
            ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p)).contents.value = ctypes.addressof(buffer)
            return 0
        shell = mock.Mock(SHGetKnownFolderPath=mock.Mock(side_effect=get))
        ole = mock.Mock(CoTaskMemFree=mock.Mock(side_effect=lambda pointer: frees.append(pointer.value)))
        with mock.patch.object(ctypes, "WinDLL", side_effect=lambda name, **kw: {"shell32": shell, "ole32": ole}[name]):
            self.assertEqual(a._local_appdata(), self.root)
            self.assertEqual(a._roaming_appdata(), self.root)
            self.assertEqual(a._consent_path(), self.root / "SkyrimModOps/autonomy-consent.json")
        self.assertEqual(ids, [uuid.UUID(guid).bytes_le for guid in
                              (a.FOLDERID_LocalAppData, a.FOLDERID_RoamingAppData, a.FOLDERID_RoamingAppData)])
        self.assertEqual(frees, [ctypes.addressof(buffer)] * 3)
        with mock.patch.object(a, "_known_folder", return_value=None):
            self.assertIsNone(a._consent_path())
            self.assertIsNone(a._local_appdata())

    @unittest.skipUnless(os.name == "nt", "Windows paths only; no real folder/file is opened")
    def test_s33d_real_local_resolver_matches_csidl_and_not_roaming(self):
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        shell = ctypes.WinDLL("shell32", use_last_error=True)
        get = shell.SHGetFolderPathW
        get.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p]
        get.restype = ctypes.c_long
        self.assertEqual(get(None, 0x1C, None, 0, buffer), 0)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root), "APPDATA": str(self.root)}):
            local, roaming = a._local_appdata(), a._roaming_appdata()
        self.assertIsNotNone(local)
        self.assertIsNotNone(roaming)
        self.assertEqual(os.path.normcase(str(local)), os.path.normcase(buffer.value))
        self.assertNotEqual(os.path.normcase(str(local)), os.path.normcase(str(roaming)))
        self.assertNotEqual(local, self.root)


class ClassificationTests(unittest.TestCase):
    def test_full_table_and_frozen_types(self):
        base = a.Outcome("stage", 0, None, (), frozenset())
        self.assertEqual(a.EXCLUDABLE, frozenset())
        for code, kind, reason in ((0, "PASS", "EXIT_0"), (4, "DEFER", "EXIT_4"), (5, "HARD_STOP", "EXIT_5"),
                                   (3, "FAIL", "NOT_EXCLUDABLE"), (-1, "HARD_STOP", "EXIT_OTHER"), (2, "HARD_STOP", "EXIT_OTHER")):
            for mods in ((), ("mod",), ("a", "b")):
                result = a.classify(replace(base, exit_code=code, mods=mods))
                self.assertEqual(result, a.Verdict(kind, None, reason))
        with mock.patch.object(a, "EXCLUDABLE", frozenset({("stage", "ALLOW")})):
            self.assertEqual(a.classify(replace(base, exit_code=3, code="ALLOW", mods=("mod",))),
                             a.Verdict("EXCLUDE", "mod", "EXCLUDABLE"))
            for mods in ((), ("a", "b")):
                self.assertEqual(a.classify(replace(base, exit_code=3, code="ALLOW", mods=mods)).reason, "NOT_EXCLUDABLE")
        for fact in a.FACTS:
            for code in (0, 3, 4, 5, 99):
                self.assertEqual(a.classify(replace(base, exit_code=code, facts=frozenset({fact}))),
                                 a.Verdict("HARD_STOP", None, "FACT:" + fact))
        self.assertEqual(a.classify(replace(base, facts=a.FACTS)).reason, "FACT:" + sorted(a.FACTS)[0])
        self.assertEqual(a.classify(replace(base, facts=a.FACTS | {"unknown"})).reason, "UNKNOWN_FACT")
        for obj in (base, a.classify(base)):
            with self.assertRaises(FrozenInstanceError):
                obj.reason = "changed"

    def test_type_violations_first(self):
        base = a.Outcome("stage", 0, None, (), frozenset())
        for value in (None, {}, "outcome", ("stage", 0)):
            self.assertEqual(a.classify(value), a.Verdict("HARD_STOP", None, "TYPE_VIOLATION"))
        cases = {"stage": [None, "", "x" * 65, 1], "exit_code": [True, False, 0.0, "0", None],
                 "code": [True, "x" * 65, {}], "mods": [[], ("",), (1,), "mod"],
                 "facts": [set(), [], frozenset({1})]}
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.assertEqual(a.classify(replace(base, **{field: value})).reason, "TYPE_VIOLATION")
        self.assertEqual(a.classify(replace(base, code="", stage="x" * 64)).kind, "PASS")


class LedgerTests(TempCase):
    def ledger(self, **over):
        kwargs = {"dependents": {"root": frozenset({"z", "b"}), "z": frozenset({"a"}), "b": frozenset({"a"})},
                  "category_of": dict.fromkeys(("root", "a", "b", "z"), "needed") | {"spare": "other"},
                  "required_categories": frozenset({"needed"}), "cap": 5}
        kwargs.update(over)
        return a.ExclusionLedger(self.path, **kwargs)

    def test_sorted_transitive_diamond_missing_digest_and_reexclude(self):
        ledger = self.ledger()
        self.assertFalse(self.path.exists())
        inputs = {"category_of": dict.fromkeys(("root", "a", "b", "z"), "needed") | {"spare": "other"},
                  "dependents": {"root": ["b", "z"], "z": ["a"], "b": ["a"]}, "required_categories": ["needed"]}
        self.assertEqual(ledger.inputs_sha256, sha(canonical(inputs)))
        empty = {"schema": a.LEDGER_SCHEMA, "inputs_sha256": sha(canonical(inputs)), "entries": []}
        self.assertEqual(ledger.ledger_digest(), (sha(canonical(empty)), 0))
        self.assertEqual(ledger.status(), "OK")
        self.assertEqual(ledger.exclude("root", "unavailable"), ["root", "a", "b", "z"])
        doc = json.loads(self.path.read_bytes())
        self.assertEqual([r["seq"] for r in doc["entries"]], list(range(4)))
        for row in doc["entries"][1:]:
            self.assertEqual((row["reason"], row["cascaded_from"]), ("cascade:root", "root"))
        self.assertEqual(ledger.ledger_digest(), (doc["self_sha256"], 4))
        self.assertEqual(self.ledger().ledger_digest(), ledger.ledger_digest())
        self.assertEqual(ledger.status(), "COVERAGE_LOST")
        for mod in ("root", "a"):
            with self.assertRaises(ValueError):
                ledger.exclude(mod, "again")
        ledger.exclude("spare", "last")
        self.assertEqual(ledger.status(), "NOTHING_ELIGIBLE")

    def test_skip_prior_cascade_cycles_and_status_precedence(self):
        ledger = self.ledger()
        ledger.exclude("a", "first")
        self.assertEqual(ledger.exclude("root", "next"), ["root", "b", "z"])
        self.assertEqual(self.ledger().ledger_digest(), ledger.ledger_digest())
        other = self.root / "cycle.json"
        cyclic = a.ExclusionLedger(other, dependents={"a": frozenset({"b"}), "b": frozenset({"a"})},
                                   category_of={"a": "cat", "b": "cat"}, required_categories=frozenset({"cat"}), cap=2)
        self.assertEqual(cyclic.exclude("b", "root"), ["b", "a"])
        self.assertEqual(cyclic.status(), "NOTHING_ELIGIBLE")
        self.assertEqual(a.ExclusionLedger(self.root / "empty", dependents={}, category_of={},
                         required_categories=frozenset(), cap=1).status(), "NOTHING_ELIGIBLE")

    def test_cap_records_nothing_and_write_failure_keeps_memory(self):
        ledger = self.ledger(cap=3)
        before = ledger.ledger_digest()
        with self.assertRaises(a.CapReached):
            ledger.exclude("root", "too many")
        self.assertFalse(self.path.exists())
        self.assertEqual(ledger.ledger_digest(), before)
        ledger.exclude("spare", "one")
        before, raw = ledger.ledger_digest(), self.path.read_bytes()
        with self.assertRaises(a.CapReached):
            ledger.exclude("root", "still too many")
        self.assertEqual((ledger.ledger_digest(), self.path.read_bytes()), (before, raw))
        for target in ("fsync", "replace"):
            with mock.patch.object(a.os, target, side_effect=OSError("write failure")):
                with self.assertRaises(OSError):
                    ledger.exclude("a", "failed")
            self.assertEqual((ledger.ledger_digest(), self.path.read_bytes()), (before, raw))
        ledger.exclude("a", "successful retry")
        self.assertEqual(self.ledger(cap=3).ledger_digest(), ledger.ledger_digest())

    def test_invalid_inputs_and_exclude(self):
        for kwargs in ({"dependents": {"foreign": frozenset()}}, {"dependents": {"root": frozenset({"foreign"})}},
                       {"required_categories": frozenset({"foreign"})}, {"cap": True}, {"cap": 0}, {"cap": 501},
                       {"category_of": []}, {"dependents": {"root": []}}, {"required_categories": set()}):
            with self.assertRaises(ValueError):
                self.ledger(**kwargs)
        ledger = self.ledger()
        for mod, reason in (("foreign", "x"), ([], "x"), ("root", ""), ("root", "x" * 501), ("root", 1)):
            with self.assertRaises(ValueError):
                ledger.exclude(mod, reason)
        self.assertEqual(ledger.ledger_digest()[1], 0)

    def test_every_load_invariant_even_with_recomputed_checksum(self):
        self.ledger().exclude("root", "why")
        valid = json.loads(self.path.read_bytes())
        mutations = [lambda d: d.update(extra=1), lambda d: d.pop("entries"), lambda d: d.update(schema="wrong"),
                     lambda d: d.update(entries={}), lambda d: d["entries"][0].update(extra=1),
                     lambda d: d["entries"][0].pop("mod"), lambda d: d["entries"][0].update(mod="foreign"),
                     lambda d: d["entries"][1].update(mod="root"), lambda d: d["entries"][0].update(mod=[]),
                     lambda d: d["entries"][0].update(reason=""), lambda d: d["entries"][0].update(reason="x" * 501),
                     lambda d: d["entries"][0].update(reason=1), lambda d: d["entries"][1].update(reason="wrong cascade"),
                     lambda d: d["entries"][0].update(cascaded_from="root"),
                     lambda d: d["entries"][0].update(cascaded_from="z"),
                     lambda d: d["entries"][2].update(cascaded_from="a", reason="cascade:a"),
                     lambda d: d["entries"][1].update(cascaded_from=[]),
                     lambda d: d["entries"][0].update(seq=True), lambda d: d["entries"][0].update(seq=1),
                     lambda d: d["entries"][0].update(seq=0.0), lambda d: d["entries"].pop(),
                     lambda d: d.update(inputs_sha256="0" * 64)]
        for i, mutation in enumerate(mutations):
            with self.subTest(i=i):
                doc = copy.deepcopy(valid)
                mutation(doc)
                doc["self_sha256"] = sha(canonical({k: v for k, v in doc.items() if k != "self_sha256"}))
                self.put(doc)
                with self.assertRaises(a.LedgerCorrupt):
                    self.ledger()
        self.put(valid)
        with self.assertRaises(a.LedgerCorrupt):
            self.ledger(cap=3)
        with self.assertRaises(a.LedgerCorrupt):
            self.ledger(required_categories=frozenset())
        for raw in (b"\xef\xbb\xbf" + canonical(valid), b"\xff", b" " * ((4 << 20) + 1), b"[" * 1500,
                    canonical(valid).replace(b'"seq":0', b'"seq":0,"seq":0'),
                    canonical(valid | {"self_sha256": "0" * 64}), canonical(valid | {"self_sha256": True})):
            self.path.write_bytes(raw)
            with self.assertRaises(a.LedgerCorrupt):
                self.ledger()
        with mock.patch.object(Path, "open", side_effect=PermissionError()):
            with self.assertRaises(a.LedgerCorrupt):
                self.ledger()


class AmendmentLocationTests(unittest.TestCase):
    """Since 2026-10-18 the Autonomy amendment lives in docs/AUTONOMY-AMENDMENT.md; AGENTS.md only points at it."""

    def test_the_heading_is_in_the_amendment_file_once_and_not_in_agents_md(self):
        private_only.require("AGENTS.md", a.AMENDMENT_PATH)
        heading = b"## Autonomy amendment"
        amendment = (ROOT / a.AMENDMENT_PATH).read_bytes().split(b"\n")
        agents = (ROOT / "AGENTS.md").read_bytes().split(b"\n")
        self.assertEqual(amendment.count(heading), 1)
        self.assertEqual(agents.count(heading), 0)
        # only the one section follows the heading in the amendment file, so its bytes to EOF are the bound bytes
        start = amendment.index(heading)
        self.assertEqual([line for line in amendment[start + 1:] if line.startswith(b"## ")], [])
        self.assertTrue(amendment[-1] == b"")  # a final newline

    def test_agents_md_points_at_the_amendment_file(self):
        private_only.require("AGENTS.md", a.AMENDMENT_PATH)
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`" + a.AMENDMENT_PATH + "`", text)
        self.assertNotIn('see "Autonomy amendment"', text)


class StatementPinTests(unittest.TestCase):
    def test_s33d_launcher_intro_names_the_autonomy_amendment(self):
        text = (ROOT / "tools/Launcher/Core.cs").read_text(encoding="utf-8-sig")
        line = next(line for line in text.splitlines() if '"autonomy.intro"' in line)
        self.assertIn("擁有者已核准自動化修正案", line)
        self.assertIn("the autonomy amendment", line)
        self.assertNotIn("S0", line)

    def test_consent_statements_are_the_pinned_r5_and_r3_literals(self):
        self.assertEqual({name: sha(text.encode("utf-8")) for name, text in a.CONSENT_STATEMENTS.items()}, STATEMENT_SHA256)

    def test_the_observed_launch_statement_carries_the_rule_and_the_disclosures_it_must(self):
        text = a.CONSENT_STATEMENTS["observed_launch"]
        self.assertTrue(text.isascii() and "\r" not in text and "\n" not in text and '"' not in text and "\\" not in text)
        self.assertEqual(len(text), 3612)
        self.assertEqual(text.count("SHA256 " + modops.EXEMPTION_RULE_SHA256 + ")"), 1, "exemption rule v1 is named once, by its digest")
        self.assertNotIn("<hex>", text)
        self.assertTrue(text.endswith("It reports code signals only, never a PASS."))
        for phrase in ("overwrite, logs, webcache and crash dumps", "my My Games SKSE folder", "bounded copies of the files written at that folder's top level",
                       "MO2 and the game rewrite its lists and INI files at each launch", "closing a restored or unknown-ownership session neither kills nor adopts it",
                       "If only the launcher is killed, the launch may continue in the background, and the restore refuses until it has ended.",
                       "After a crash, a regression, a protection failure, malformed evidence or an unknown outcome it restores and deletes nothing",
                       "while Steam is not running", "any Steam process started during the launch is closed with the game",
                       "MO2, Steam and the game may use the network outside the toolkit's network budget",
                       # owner decision 2026-10-18: no wait for the owner to be away, and the cases that still defer the run
                       "It starts the launch right after the install and audit, plus, when a font-library file is in use, one short local step that admits the machine translations built earlier under my localization consent, and does not wait for me to stop using the keyboard or mouse. "
                       "It does not start a launch while I am using Skyrim or MO2, while my session is locked or while Steam is not running; "
                       "in those cases it ends that run as deferred instead, does not reuse the install, and never starts Steam.",
                       "keyboard or mouse input during those minutes ends an otherwise clean run as deferred;"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        for gone in ("waits up to 30 minutes", "10 minutes without input", "restarts that wait", "while I am using my PC"):
            self.assertNotIn(gone, text, "the D5 wait is no longer in the statement")

    def test_the_autopilot_statement_discloses_the_owner_supplied_route(self):
        """D4 (review b-1, B1-1): the consent names what the committed owner_supplied route does, so a grant under the earlier text cannot cover it."""
        text = a.CONSENT_STATEMENTS["autopilot"]
        self.assertTrue(text.isascii() and "\r" not in text and "\n" not in text and '"' not in text and "\\" not in text)
        self.assertEqual(len(text), 1339)
        for phrase in ("or archives that I put into its downloads folder myself from any mod site",
                       "an archive I supplied myself is quarantined and identified only by its SHA256 (with the source named in its MO2 .meta file when there is one)",
                       "which proves neither who published it nor that it is genuine",
                       "it counts as downloaded by me for my personal use",
                       "Nexus files are quarantined, matched to the planned mod and file by Nexus (an identity check, not a cryptographic integrity proof) and hashed before use",
                       "Automated review never claims human review or measured quality.",
                       "never changes my formal profile or saves, never promotes, merges or releases, and never enters credentials."):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        self.assertNotIn("or Nexus files that are already downloaded", text, "the earlier, narrower list of sources")
        for name, earlier in EARLIER_STATEMENT_SHA256.items():
            self.assertNotEqual(sha(a.CONSENT_STATEMENTS[name].encode("utf-8")), earlier, name)

    def test_every_launcher_translation_is_keyed_by_a_current_statement_hash(self):
        """A stale or missing zh-TW translation fails here as well as in the launcher tests."""
        import re
        core = (ROOT / "tools/Launcher/Core.cs").read_text(encoding="utf-8-sig")
        block = core[core.index("static readonly Dictionary<string, string> Translations"):]
        block = block[:block.index("};")]
        self.assertEqual(set(re.findall(r'\{ "([0-9a-f]{64})", "', block)), set(STATEMENT_SHA256.values()))
        zh = re.search(r'\{ "' + STATEMENT_SHA256["observed_launch"] + r'", "([^"]*)" \}', block)[1]
        self.assertEqual(zh.count(modops.EXEMPTION_RULE_SHA256), 1)
        for phrase in ("webcache", "SKSE", "既不會強制結束也不會接管它", "在它結束之前還原會拒絕執行",
                       "不會等我停止使用鍵盤或滑鼠", "在這些情況下，該次執行改為延後結束", "這段期間若使用鍵盤或滑鼠，原本正常的執行會改為延後結束"):
            self.assertIn(phrase, zh)
        for gone in ("等待", "10 分鐘", "重新計時"):
            self.assertNotIn(gone, zh, "the D5 wait is no longer in the translation")
        zh_autopilot = re.search(r'\{ "' + STATEMENT_SHA256["autopilot"] + r'", "([^"]*)" \}', block)[1]
        for phrase in ("來自任何模組網站的壓縮檔", "僅以其 SHA256 識別", "MO2 .meta 檔", "這既不能證明發布者是誰，也不能證明它是真品", "視為我自己下載、僅供個人使用",
                       "透過 Nexus 核對規劃的模組與檔案身分（這是身分檢查，不是密碼學完整性證明）", "不升格、不合併、不發行，也不輸入憑證"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, zh_autopilot)
        for earlier in (*EARLIER_STATEMENT_SHA256.values(), *OLDER_STATEMENT_SHA256.values()):
            self.assertNotIn(earlier, block, "a translation keyed by an earlier statement hash is dead weight and would mislead")
        for earlier in AMEND3_EARLIER_STATEMENT_SHA256.values():
            self.assertNotIn(earlier, block, "pre-AMEND-3 hash cannot have a translation")


class CommandTests(TempCase):
    S = modops.toolkit_sibling("autonomy")  # the module instance the command actually uses

    def test_isolated_python_subprocess_loads_the_bundled_sibling(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        env["MODOPS_NO_MODEL_CONFIG"] = "1"
        # -I still proves sibling loading with no toolkit on sys.path, but the
        # child must not open the real user's known-folder consent file.
        bootstrap = ("import importlib.util,sys; "
                     "s=importlib.util.spec_from_file_location('isolated_modops',sys.argv[1]); "
                     "m=importlib.util.module_from_spec(s); sys.modules[s.name]=m; s.loader.exec_module(m); "
                     "a=m.toolkit_sibling('autonomy'); a._consent_path=lambda:None; "
                     "m.main(['autonomy-status'])")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", bootstrap, str(ROOT / "tools" / "modops.py")], cwd=str(self.root),
                              env=env, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertTrue(done.stdout.replace(b"\r\n", b"\n").endswith(b"AUTONOMY=DISABLED\n"))
    def cli(self, args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run(args)
        return code, out.getvalue()

    def test_default_cli_readonly_relative_path_digest_and_optional_json_report(self):
        with mock.patch.object(self.S, "_consent_path", return_value=None):
            code, text = self.cli(["autonomy-status"])
            self.assertEqual(code, 0)
            self.assertTrue(text.endswith("AUTONOMY=DISABLED\n"))
            doc = json.loads(text.rsplit("AUTONOMY=", 1)[0])
            self.assertEqual(doc["policy_path"], "config/autonomy-policy.json")
            self.assertIn("amendment_section_sha256", doc)
            # Since S0 (2026-10-08) a checkout whose HEAD policy is the shipped one binds; any other state does not.
            try:
                head_policy = self.S._git(ROOT, "cat-file", "blob", "HEAD:" + self.S.POLICY_PATH)
            except (OSError, subprocess.SubprocessError):
                head_policy = None
            try:
                self.S._git(ROOT, "cat-file", "blob", "HEAD:" + self.S.AMENDMENT_PATH)
                head_amendment = True
            except (OSError, subprocess.SubprocessError):
                head_amendment = False
            try:
                head_agents = self.S._git(ROOT, "cat-file", "blob", "HEAD:AGENTS.md").split(b"\n")
            except (OSError, subprocess.SubprocessError):
                head_agents = []
            # The one commit that may lack the amendment file is the base that still holds the heading in AGENTS.md (the commit before the section moved to
            # docs/AUTONOMY-AMENDMENT.md). A HEAD that holds the section in neither place is a defect, whatever its policy is: the developer layer reads the
            # amendment before it compares the policy, so such a HEAD is HEAD_AMENDMENT_UNREADABLE and the policy comparison never happens.
            pre_move = not head_amendment and b"## Autonomy amendment" in head_agents
            if doc["mode"] == "checkout" and not head_amendment:
                self.assertTrue(pre_move, "HEAD holds the amendment section in neither docs/AUTONOMY-AMENDMENT.md nor AGENTS.md")
                self.assertEqual(doc["amendment_reason"], "HEAD_AMENDMENT_UNREADABLE")
                self.assertFalse(doc["amendment_bound"])
            elif doc["mode"] == "checkout" and head_policy == DEFAULT:
                self.assertEqual(doc["amendment_reason"], "AMENDMENT_BOUND")
                self.assertTrue(doc["amendment_bound"])
                self.assertEqual(doc["amendment_section_sha256"], AMENDMENT_SHA256)
            else:
                self.assertFalse(doc["amendment_bound"])
                if doc["mode"] == "checkout":
                    self.assertEqual(doc["amendment_reason"], "HEAD_POLICY_MISMATCH")
                else:
                    self.assertEqual(doc["amendment_reason"], "BUNDLE_STAMP_MISSING")
            self.assertNotIn("consent_statements", doc)  # S1b PLAN-R2 P3-1: statements only in --json
            self.assertNotIn(self.S.CONSENT_STATEMENTS["autopilot"], text)
            self.assertNotIn(str(ROOT), text)
            self.assertIn("unsigned HEAD commit", text)
            self.assertIn("procedural record", text)
            report = self.root / "report.json"
            code, text = self.cli(["--report", str(report), "autonomy-status", "--json", str(self.path)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(self.path.read_bytes()), json.loads(report.read_bytes())["autonomy"])

    def test_invalid_missing_unreadable_policy_cli_exit_two(self):
        for error in ("POLICY_INVALID", "POLICY_MISSING", "POLICY_UNREADABLE"):
            with mock.patch.object(self.S, "load_policy", side_effect=self.S.AutonomyPolicyError(error, "test refusal")), \
                    mock.patch.object(self.S, "_consent_path", return_value=None):
                code, text = self.cli(["autonomy-status", "--json", str(self.path)])
            doc = json.loads(self.path.read_bytes())
            self.assertEqual(list(doc["consent_statements"]), list(a.CONSENT_STATEMENTS))
            self.assertEqual(doc["consent_statements"], {name: {"text": value, "sha256": STATEMENT_SHA256[name]}
                                                       for name, value in a.CONSENT_STATEMENTS.items()})
            self.assertEqual(code, 2)
            self.assertTrue(text.endswith("AUTONOMY=DISABLED\n"))
            self.assertIn(error, text)


if __name__ == "__main__":
    unittest.main()
