"""AUTO-S0: the capability contract, the entry-point deferral, the closed result schemas and Stop ownership (autonomy.py, the committed policy and amendment).

Synthetic fixtures only: temporary Git repositories hold the policy and amendment of the gate cases, the observers are plain callables, and no consent, MO2, game or network
is touched. The pipeline half (tools/autopilot.py stage table, guarded production boundaries, carried budgets) is in test_modops_autopilot.py (StageTableTests, JournalS0Tests,
BoundaryGuardTests); the launcher half is in tools/Launcher/tests/CoreTests.cs.
"""
import ast
import codecs
import copy
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock

import private_only
from mo2fixture import modops  # noqa: F401  (puts tools/ on the path)
import autonomy as a

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "tools" / "Launcher" / "DelegatedRoute.cs"

# The thirteen consent statements of the capability paths, pinned: an edit makes every recorded grant read CONSENT_STATEMENT_CHANGED.
CAPABILITY_STATEMENT_SHA256 = {
    "fixed_baseline": "8756582a1202173f0afb5c487e44061573d523b93d5b84a0189a95c54e53d695",
    "source_adapters": "f3bff833c842b5ee16b56ca24e8e34939f87232802d162ee16a273a0b097654a",
    "hardware_selection": "8182698a63b0b6ca3772f7b4c1204081be2d76e3cf8ae8a0be5247af91da2009",
    "selected_tools": "457a3782420f71f2df3b737036dafc96ba1bc929860cffce34f38450dcb890e2",
    "automated_acquisition": "33bc310f79e786ab87782988dd5aba8a6c23311a9bab66c840082f8258c8e70a",
    "install_categorize_sort": "068e0daa14769bebf4d9b2700f6fa21912de354ae50bfb5cbefbd62e7d47a068",
    "conflict_analysis": "d7b6e69d11f40d76d79711cafd2a9287f00359dbf633a6d00a5c7683a4ff58d3",
    "patch_generation": "59fb2b3d3b5c9705704125f5cdf814f8c69ffd4d47494a602ea9bffc2419e3c8",
    "native_tools": "39b40502c8d3d6d0d133b9be3821a69e3998c7c8a9188e18e9c25abd4e971ec6",
    "integrated_localization": "2f3bf5ffb0167f92613d1a2997709a630fc809f1f1126b1b0bed285bb4655609",
    "integrated_runtime_qa": "d057c3effb7683c5fec0fec41bd89aba58d3e85137fab21b9d32b48f568d961a",
    "local_promotion": "9567c31b5f18eda7f74c386548beb64e6bbd2095eab0977323a7b744c50a3ab1",
    "minimized_launcher": "da10f694beae59390a8cccbafd8146889dcd8f9c6edcc88f09005305184f22cd",
}
# Review S0-1 D10: the shipped code and this test hold the SHA256 of the owner's decision-11 words only. The tests use words of their own and inject their digest.
DECISION_11_QUOTE_SHA256 = "b465990a412407ef69ddd160248bd100e25e21c948c1b377dfe398129f751494"
SYNTHETIC_WORDS = "synthetic standing evidence words, not the owner's"
RUN = "run-20261024T000000000Z-aaaaaaaa"
# the nine entry points the design lists for the deferral cases, and the one more (S5) that provisions a selected tool
LISTED_ENTRIES = ("baseline_provisioning", "acquisition_cache_write", "install_publish", "patch_write", "generator_write", "localization_write", "launch", "rollback", "promotion")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def code_paths(honoured=()):
    """A status-shaped code_paths table: the named paths honoured, every other path disabled."""
    return {"code_paths": {name: ({"configured": True, "honoured": True, "reason": "ENABLED"} if name in honoured
                                  else {"configured": False, "honoured": False, "reason": "CODE_PATH_DISABLED"}) for name in a.CODE_CONSENTS}}


def all_honoured():
    return code_paths(tuple(a.CODE_CONSENTS))


COMPLETE_LAYERS = dict.fromkeys(a.CONFLICT_LAYERS, "COMPLETE")


def receipt_for(capability, run=RUN, evidence="b" * 64):
    """The receipt of the owned operation that a rollback of `capability` undoes (a launch for the launch paths, a promotion for local_promotion)."""
    return a.entry_receipt(a.ROLLBACK_OF[capability], capability, run, evidence)


def evidence(entry, capability, over):
    """The evidence an entry needs, valid by default (a rollback: the receipt of the owned operation it undoes, in RUN; a promotion: every layer COMPLETE). `over` replaces it."""
    given = {}
    if entry == "rollback" and capability in a.ROLLBACK_OF:
        given = {"run_id": RUN, "receipt": receipt_for(capability)}
    elif entry == "promotion":
        given = {"layers": dict(COMPLETE_LAYERS)}
    given.update(over)
    return given


class Probe:
    """The three observers of one decision, with a call log. Each answer may be a value or an exception instance (raised)."""

    def __init__(self, activity=False, formal_save="UNCHANGED", stop=False):
        self.answers = {"activity": activity, "formal_save": formal_save, "stop": stop}
        self.calls = []

    def _ask(self, name):
        self.calls.append(name)
        value = self.answers[name]
        if isinstance(value, BaseException):
            raise value
        return value

    def activity(self):
        return self._ask("activity")

    def formal_save(self):
        return self._ask("formal_save")

    def stop(self):
        return self._ask("stop")

    def decide(self, entry, capability, snapshot, **over):
        return a.entry_decision(entry, capability, snapshot, activity=self.activity, formal_save=self.formal_save, stop=self.stop, **evidence(entry, capability, over))

    def guard(self, entry, capability, snapshot, dispatch, **over):
        return a.guarded_entry(entry, capability, snapshot, dispatch, activity=self.activity, formal_save=self.formal_save, stop=self.stop, **evidence(entry, capability, over))


def pairs():
    return [(entry, capability) for entry, capabilities in a.ENTRY_POINTS.items() for capability in sorted(capabilities)]


def inventory(root):
    """Every file under root with its size and SHA256: the unrelated inventory a deferral must leave as it was."""
    rows = {}
    for path in sorted(Path(root).rglob("*")):
        rows[path.relative_to(root).as_posix()] = (path.stat().st_size, sha(path.read_bytes())) if path.is_file() else None
    return rows


# ---------------------------------------------------------------- the capability surface and the committed policy
class CapabilitySurfaceTests(unittest.TestCase):
    def test_the_thirteen_capability_paths_have_their_own_consent_statements(self):
        self.assertEqual(len(a.CAPABILITY_PATHS), 13)
        self.assertEqual(len(set(a.CAPABILITY_PATHS)), 13)
        self.assertEqual(tuple(a.CAPABILITY_CONSENT_STATEMENTS), a.CAPABILITY_PATHS)
        self.assertEqual({name: sha(text.encode("utf-8")) for name, text in a.CAPABILITY_CONSENT_STATEMENTS.items()}, CAPABILITY_STATEMENT_SHA256)
        self.assertEqual(len(set(CAPABILITY_STATEMENT_SHA256.values())), 13, "no two paths share a statement")
        for name, text in a.CAPABILITY_CONSENT_STATEMENTS.items():
            with self.subTest(path=name):
                self.assertTrue(text.isascii() and text.isprintable() and 100 <= len(text) <= 1200)
                self.assertEqual(a.CODE_CONSENTS[name], name, "a capability path is consented by its own statement")
                self.assertNotIn(name, a.LEGACY_CODE_PATHS)
        self.assertEqual(a.LEGACY_CODE_PATHS, ("autopilot", "automated_review", "network_capture", "observed_launch", "localization_admission"))
        self.assertEqual(list(a.CODE_CONSENTS), list(a.LEGACY_CODE_PATHS) + list(a.CAPABILITY_PATHS))
        self.assertEqual(a.ALL_CONSENT_STATEMENTS, {**a.CONSENT_STATEMENTS, **a.CAPABILITY_CONSENT_STATEMENTS})
        self.assertEqual(set(a.CONSENT_STATEMENTS), {"autopilot", "network_capture", "observed_launch", "localization_admission"})

    def test_the_launcher_reads_four_statements_and_the_capability_ones_are_reported_apart(self):
        status = a.status(root=ROOT / "no-such-checkout", consent_path=ROOT / "no-such-consent.json")
        self.assertEqual(set(status["consent_statements"]), {"autopilot", "network_capture", "observed_launch", "localization_admission"})
        self.assertEqual(status["capability_consent_sha256"], CAPABILITY_STATEMENT_SHA256, "by digest only: autonomy-status prints no statement text")
        self.assertNotIn("capability_consent_statements", status)
        self.assertEqual(set(status["consents"]), set(a.ALL_CONSENT_STATEMENTS))
        self.assertEqual(set(status["code_paths"]), set(a.CODE_CONSENTS))
        self.assertEqual(status["capability_paths"], {"total": 13, "honoured": 0})

    def test_the_committed_policy_holds_every_capability_path_false(self):
        raw, policy = a.load_policy(ROOT / a.POLICY_PATH)
        self.assertEqual(list(policy["code_paths"]), list(a.CODE_CONSENTS))
        for name in a.CAPABILITY_PATHS:
            with self.subTest(path=name):
                self.assertIs(policy["code_paths"][name], False)
        for name in a.LEGACY_CODE_PATHS:
            self.assertIs(policy["code_paths"][name], True, name)

    def test_the_policy_refuses_a_missing_extra_or_non_boolean_capability_path(self):
        _, policy = a.load_policy(ROOT / a.POLICY_PATH)

        def refused(doc):
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "policy.json"
                path.write_bytes(canonical(doc))
                with self.assertRaises(a.AutonomyPolicyError) as caught:
                    a.load_policy(path)
                self.assertEqual(caught.exception.code, "POLICY_INVALID")
        for name in a.CAPABILITY_PATHS:
            doc = copy.deepcopy(policy)
            del doc["code_paths"][name]
            refused(doc)
            for value in (0, 1, "false", None):
                doc = copy.deepcopy(policy)
                doc["code_paths"][name] = value
                refused(doc)
        doc = copy.deepcopy(policy)
        doc["code_paths"]["unknown_capability"] = False
        refused(doc)

    def test_the_old_aggregate_ignores_the_capability_paths(self):
        """status()["autonomy"] is that of the five paths of the 2026-10-08 amendment: thirteen disabled capability paths do not pin it at PARTIAL."""
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "repo").mkdir()
            repo = Repo(Path(temp) / "repo")
            repo.commit(amendment=repo.AMENDMENT, flags={name: True for name in a.LEGACY_CODE_PATHS})
            consent = repo.consent_file(a.CONSENT_STATEMENTS)
            status = a.status(root=repo.root, consent_path=consent)
            self.assertEqual(status["autonomy"], "ENABLED")
            self.assertEqual(status["capability_paths"], {"total": 13, "honoured": 0})
            for name in a.CAPABILITY_PATHS:
                self.assertEqual(status["code_paths"][name], {"configured": False, "honoured": False, "reason": "CODE_PATH_DISABLED"})


# ---------------------------------------------------------------- a disposable Git repository holding a policy and an amendment
class Repo:
    AMENDMENT = b"# Contract\n## Autonomy amendment\nApproved.\n"

    def __init__(self, root):
        self.root = root
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, timeout=30, shell=False,
                              env={k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}).stdout

    @staticmethod
    def section_sha(blob):
        lines = blob.split(b"\n")
        if lines[-1] == b"":
            lines.pop()
        start = lines.index(b"## Autonomy amendment")
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(b"## ")), len(lines))
        return sha(b"".join(line + b"\n" for line in lines[start:end]))

    def commit(self, *, amendment, flags, bound="match"):
        """Commit the shipped policy with the given code_paths overrides (every other path false) and an owner_amendment.sha256 that
        matches the committed section ("match"), differs from it ("other") or is unset (None)."""
        _, policy = a.load_policy(ROOT / a.POLICY_PATH)
        policy["code_paths"] = {name: bool(flags.get(name, False)) for name in a.CODE_CONSENTS}
        policy.pop("owner_delegation", None)
        policy["owner_amendment"]["sha256"] = {"match": self.section_sha(amendment), "other": "0" * 64, None: None}[bound]
        (self.root / "config").mkdir(exist_ok=True)
        (self.root / a.POLICY_PATH).write_bytes(canonical(policy))
        (self.root / a.AMENDMENT_PATH).parent.mkdir(parents=True, exist_ok=True)
        (self.root / a.AMENDMENT_PATH).write_bytes(amendment)
        self.git("add", "--", a.AMENDMENT_PATH, a.POLICY_PATH)
        self.git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false",
                 "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "--allow-empty", "-m", "synthetic fixture")

    def consent_file(self, statements, *, granted=True, current=True, name="consent.json", bound=None):
        """A consent record for the given statements: granted or not, under the current statement text or under an earlier one, bound (review S0-1 D4) to the section of
        AMENDMENT and the consent revision unless `bound` names another binding (a dict of the two fields)."""
        binding = {"amendment_sha256": self.section_sha(self.AMENDMENT), "revision": a.CONSENT_REVISION} if bound is None else bound
        rows = {n: {"granted": granted, "statement_sha256": sha((text if current else text + " (earlier text)").encode("utf-8")), "at": "2026-10-24T00:00:00Z", **binding}
                for n, text in statements.items()}
        path = self.root.parent / (self.root.name + "-" + name)
        path.write_bytes(canonical({"schema": a.CONSENT_SCHEMA, "consents": rows}))
        return path


# ---------------------------------------------------------------- AUTO-S0 exact tests: the gate and the consent
class GateTests(unittest.TestCase):
    def test_new_path_disabled_without_committed_amendment_hash(self):
        """A capability path whose policy value is true is still not honoured when the amendment section is not bound to the policy: unset hash, a different hash or a
        changed committed section. Each of the thirteen stays disabled in the committed policy; the gate does not depend on the consent alone."""
        everything = {name: True for name in a.CODE_CONSENTS}
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "repo").mkdir()
            repo = Repo(Path(temp) / "repo")
            consent = repo.consent_file(a.ALL_CONSENT_STATEMENTS)
            for label, amendment, bound, reason in (("hash unset", Repo.AMENDMENT, None, "AMENDMENT_SHA256_UNSET"),
                                                    ("other hash", Repo.AMENDMENT, "other", "AMENDMENT_SHA256_MISMATCH")):
                with self.subTest(case=label):
                    repo.commit(amendment=amendment, flags=everything, bound=bound)
                    status = a.status(root=repo.root, consent_path=consent)
                    self.assertFalse(status["amendment_bound"])
                    for name in a.CAPABILITY_PATHS:
                        self.assertEqual(status["code_paths"][name], {"configured": True, "honoured": False, "reason": reason})
                        self.assertFalse(a.enabled(name, root=repo.root, consent_path=consent))
                    for entry, capability in pairs():
                        if entry not in a.PROTECTIVE_ENTRIES:
                            decision = Probe().decide(entry, capability, status)
                            self.assertEqual((decision.kind, decision.reason), ("AUTONOMY_DISABLED", reason), (entry, capability))
            # the section is edited after the policy bound it: the HEAD text differs from the bound digest
            repo.commit(amendment=Repo.AMENDMENT.replace(b"Approved.", b"Approved, and more."), flags=everything, bound="match")
            policy = json.loads((repo.root / a.POLICY_PATH).read_bytes())
            policy["owner_amendment"]["sha256"] = Repo.section_sha(Repo.AMENDMENT)   # the digest of the earlier section
            (repo.root / a.POLICY_PATH).write_bytes(canonical(policy))
            repo.git("add", "--", a.POLICY_PATH)
            repo.git("-c", "user.name=Autonomy Test", "-c", "user.email=autonomy-test@local.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                     "commit", "--quiet", "-m", "stale digest")
            status = a.status(root=repo.root, consent_path=consent)
            self.assertEqual({row["reason"] for row in status["code_paths"].values()}, {"AMENDMENT_SHA256_MISMATCH"})
            # control: the bound section, every flag true and every consent current honours all eighteen paths
            repo.commit(amendment=Repo.AMENDMENT, flags=everything)
            status = a.status(root=repo.root, consent_path=consent)
            self.assertTrue(status["amendment_bound"])
            self.assertEqual({name for name, row in status["code_paths"].items() if row["honoured"]}, set(a.CODE_CONSENTS))
            self.assertEqual(status["capability_paths"], {"total": 13, "honoured": 13})
        # the committed pair: the policy binds the committed section and every capability path is false
        private_only.require(a.AMENDMENT_PATH)
        raw, policy = a.load_policy(ROOT / a.POLICY_PATH)
        blob = (ROOT / a.AMENDMENT_PATH).read_bytes()
        self.assertEqual(policy["owner_amendment"]["sha256"], Repo.section_sha(blob))
        self.assertTrue(all(policy["code_paths"][name] is False for name in a.CAPABILITY_PATHS))
        self.assertTrue(a.FONT_ROUTE_AMENDMENT_SHA256 <= a.PERSONAL_USE_AMENDMENT_SHA256)
        self.assertIn(policy["owner_amendment"]["sha256"], a.FONT_ROUTE_AMENDMENT_SHA256)

    def test_each_mutation_requires_matching_fresh_consent(self):
        """Every mutation, launch and promotion entry point proceeds only for a path whose own consent is granted under the current statement text. Absent, withdrawn
        and earlier-text consents refuse with their own reason, a grant for one path honours no other path, and a protective rollback needs no honoured path."""
        everything = {name: True for name in a.CODE_CONSENTS}
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "repo").mkdir()
            repo = Repo(Path(temp) / "repo")
            repo.commit(amendment=Repo.AMENDMENT, flags=everything)
            absent = Path(temp) / "no-consent.json"
            variants = (("absent", absent, "CONSENT_ABSENT"),
                        ("withdrawn", repo.consent_file(a.ALL_CONSENT_STATEMENTS, granted=False, name="withdrawn.json"), "CONSENT_NOT_GRANTED"),
                        ("earlier text", repo.consent_file(a.ALL_CONSENT_STATEMENTS, current=False, name="earlier.json"), "CONSENT_STATEMENT_CHANGED"))
            for label, consent, reason in variants:
                status = a.status(root=repo.root, consent_path=consent)
                for entry, capability in pairs():
                    with self.subTest(consent=label, entry=entry, capability=capability):
                        probe = Probe()
                        decision = probe.decide(entry, capability, status)
                        if entry in a.PROTECTIVE_ENTRIES:
                            self.assertEqual(decision.kind, "PROCEED")
                        else:
                            self.assertEqual((decision.kind, decision.reason, decision.entry, decision.capability), ("AUTONOMY_DISABLED", reason, entry, capability))
                            self.assertEqual(probe.calls, [], "a disabled path is refused before any observation")
            granted = a.status(root=repo.root, consent_path=repo.consent_file(a.ALL_CONSENT_STATEMENTS, name="granted.json"))
            for entry, capability in pairs():
                with self.subTest(consent="granted", entry=entry, capability=capability):
                    self.assertEqual(Probe().decide(entry, capability, granted).kind, "PROCEED")
            # matching: the grant of one capability path honours that path and no other
            for chosen in a.CAPABILITY_PATHS:
                only = a.status(root=repo.root, consent_path=repo.consent_file({chosen: a.ALL_CONSENT_STATEMENTS[chosen]}, name="one.json"))
                for entry, capability in pairs():
                    if entry in a.PROTECTIVE_ENTRIES or capability not in a.CAPABILITY_PATHS:
                        continue
                    with self.subTest(granted=chosen, entry=entry, capability=capability):
                        expected = "PROCEED" if capability == chosen else "AUTONOMY_DISABLED"
                        self.assertEqual(Probe().decide(entry, capability, only).kind, expected)

    def test_the_committed_amendment_carries_the_contract_sentences(self):
        """The text the code stands on (r2 section): the deferral, its entry points, the Stop rule and the per-capability enablement."""
        private_only.require(a.AMENDMENT_PATH)
        text = (ROOT / a.AMENDMENT_PATH).read_text(encoding="utf-8")
        lines = text.split("\n")
        self.assertEqual(lines.count("## Autonomy amendment"), 1)
        self.assertEqual(lines[0], "# Autonomy amendment")
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"), "nothing is added after the section")
        for phrase in ("Owner-activity deferral applies before every mutation, launch and rollback.",
                       "active owner/modlist activity returns a non-mutating DEFER: no write, child process, launch, or rollback begins.",
                       "No idle-wait timer, sleep-until-idle loop, hidden retry, or automatic replay is added.",
                       "a pending or ambiguous durable intent is a HARD_STOP, not a resume.",
                       "Each capability has its own code path. A path runs only when both are true:",
                       "A Stop the owner pressed is never cleared by the controller.",
                       "A Stop the controller pressed under abort A may be cleared only under the recorded owner word in OWNER-DECISION-11",
                       "Unknown combinations are HARD_STOP regardless of exit code.",
                       "Spent counters persist across fresh runs.",
                       "A fresh run never bypasses a stop condition."):
            with self.subTest(phrase=phrase):
                self.assertEqual(text.count(phrase), 1)


# ---------------------------------------------------------------- AUTO-S0 exact tests: the entry-point contract
class EntryContractTests(unittest.TestCase):
    def test_the_entry_point_table_is_closed_and_names_only_known_paths(self):
        self.assertEqual(set(LISTED_ENTRIES) | {"tool_provisioning"}, set(a.ENTRY_POINTS))
        self.assertEqual(a.PROTECTIVE_ENTRIES, frozenset({"rollback"}))
        for entry, capabilities in a.ENTRY_POINTS.items():
            with self.subTest(entry=entry):
                self.assertIsInstance(capabilities, frozenset)
                self.assertTrue(capabilities and capabilities <= set(a.CODE_CONSENTS))
        self.assertEqual(a.ENTRY_POINTS["patch_write"], frozenset({"patch_generation"}))
        self.assertEqual(a.ENTRY_POINTS["promotion"], frozenset({"local_promotion"}))
        self.assertEqual(a.ENTRY_POINTS["launch"], frozenset({"observed_launch", "integrated_runtime_qa"}))

    def test_an_unlisted_entry_or_pair_is_a_hard_stop_before_any_observation(self):
        for entry, capability in (("nonexistent", "autopilot"), (None, "autopilot"), (7, "autopilot"), ("launch", "autopilot"), ("launch", None),
                                  ("patch_write", "fixed_baseline"), ("promotion", "observed_launch"), ("install_publish", "automated_review")):
            with self.subTest(entry=entry, capability=capability):
                probe = Probe()
                decision = probe.decide(entry, capability, all_honoured())
                self.assertEqual(decision.kind, "HARD_STOP")
                self.assertIn(decision.reason, ("UNKNOWN_ENTRY_POINT", "CAPABILITY_NOT_FOR_ENTRY"))
                self.assertEqual(probe.calls, [])
        decision = a.entry_decision("launch", "observed_launch", all_honoured(), activity=None, formal_save=lambda: "UNCHANGED", stop=lambda: False)
        self.assertEqual((decision.kind, decision.reason), ("HARD_STOP", "OBSERVER_MISSING"))

    def defer_case(self, entry):
        """An entry point, owner or modlist activity observed: the exact DEFER, no dispatch (no write, child process or action) and the unrelated inventory unchanged."""
        capability = sorted(a.ENTRY_POINTS[entry])[0]
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / "unrelated").mkdir()
            (work / "unrelated" / "keep.bin").write_bytes(b"unrelated bytes that stay")
            (work / "mods.txt").write_bytes(b"+Mod A\n")
            before = inventory(work)
            written, actions = [], []

            def dispatch():
                actions.append(entry)
                (work / (entry + ".out")).write_bytes(b"written by the dispatch")
                subprocess.run(["never-run"], check=False)
                return "DISPATCHED"
            probe = Probe(activity=True)
            with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a child process began")), \
                    mock.patch.object(subprocess, "run", side_effect=AssertionError("a child process began")), \
                    mock.patch.object(os, "replace", side_effect=AssertionError("a write began")):
                decision, result = probe.guard(entry, capability, all_honoured(), dispatch)
            self.assertEqual((decision.kind, decision.entry, decision.capability, decision.reason), ("DEFER", entry, capability, "OWNER_ACTIVE"))
            self.assertEqual(decision.record(), {"kind": "DEFER", "entry": entry, "capability": capability, "reason": "OWNER_ACTIVE"})
            self.assertIsNone(result)
            self.assertEqual((actions, written), ([], []))
            self.assertEqual(inventory(work), before)
            self.assertNotIn("formal_save", probe.calls, "an active owner is a deferral; the saves are not hashed")
            self.assertEqual(probe.calls.count("activity"), 1, "one observation, no retry")
            # control: the same entry point with no activity dispatches once and the inventory changes by exactly its one file
            probe = Probe(activity=False)
            with mock.patch.object(subprocess, "run", return_value=None):
                decision, result = probe.guard(entry, capability, all_honoured(), dispatch)
            self.assertEqual((decision.kind, result, actions), ("PROCEED", "DISPATCHED", [entry]))
            self.assertEqual(set(inventory(work)) - set(before), {entry + ".out"})

    def test_activity_defers_before_baseline_provisioning(self):
        self.defer_case("baseline_provisioning")

    def test_activity_defers_before_selected_tool_provisioning(self):
        self.defer_case("tool_provisioning")

    def test_activity_defers_before_acquisition_or_cache_write(self):
        self.defer_case("acquisition_cache_write")

    def test_activity_defers_before_install_or_publish(self):
        self.defer_case("install_publish")

    def test_activity_defers_before_patch_write(self):
        self.defer_case("patch_write")

    def test_activity_defers_before_generator_write(self):
        self.defer_case("generator_write")

    def test_activity_defers_before_localization_write(self):
        self.defer_case("localization_write")

    def test_activity_defers_before_launch(self):
        self.defer_case("launch")

    def test_activity_defers_before_rollback(self):
        self.defer_case("rollback")

    def test_activity_defers_before_promotion(self):
        self.defer_case("promotion")

    def test_every_listed_entry_point_has_a_deferral_case(self):
        names = {name for name in dir(self) if name.startswith("test_activity_defers_before_")}
        self.assertEqual(len(names), len(LISTED_ENTRIES) + 1)
        for entry in a.ENTRY_POINTS:
            for capability in a.ENTRY_POINTS[entry]:
                probe = Probe(activity=True)
                decision = probe.decide(entry, capability, all_honoured())
                self.assertEqual((decision.kind, decision.reason, decision.entry), ("DEFER", "OWNER_ACTIVE", entry), (entry, capability))

    def test_an_unknown_activity_observation_defers_and_never_reads_as_idle(self):
        for answer in (None, 0, 1, "False", RuntimeError("tasklist failed"), OSError("no process list")):
            with self.subTest(answer=repr(answer)):
                probe = Probe(activity=answer)
                decision = probe.decide("install_publish", "autopilot", all_honoured())
                self.assertEqual((decision.kind, decision.reason), ("DEFER", "ACTIVITY_UNKNOWN"))
                self.assertEqual(probe.calls, ["stop", "activity"])

    def test_formal_save_delta_hard_stops_before_write(self):
        """The save check runs last, once, right before the dispatch: a changed or unknowable baseline is a HARD_STOP and nothing is dispatched, rollback included."""
        for entry, capability in pairs():
            with self.subTest(entry=entry, capability=capability):
                dispatched = []
                for answer, reason in (("CHANGED", "FORMAL_SAVE_DELTA"), ("UNVERIFIED", "FORMAL_SAVE_UNKNOWN"), (None, "FORMAL_SAVE_UNKNOWN"), (True, "FORMAL_SAVE_UNKNOWN"),
                                       (RuntimeError("baseline unreadable"), "FORMAL_SAVE_UNKNOWN")):
                    probe = Probe(formal_save=answer)
                    decision, result = probe.guard(entry, capability, all_honoured(), lambda: dispatched.append(entry))
                    self.assertEqual((decision.kind, decision.reason, result), ("HARD_STOP", reason, None))
                    self.assertEqual(probe.calls.count("formal_save"), 1)
                self.assertEqual(dispatched, [])
        probe = Probe(activity=True, formal_save="CHANGED")
        self.assertEqual(probe.decide("promotion", "local_promotion", all_honoured()).kind, "DEFER", "the owner's own play is a deferral, not damage")

    def test_a_pending_or_unreadable_stop_refuses_everything_but_a_protective_rollback(self):
        for entry, capability in pairs():
            for answer, reason in ((True, "STOP_REQUESTED"), (None, "STOP_UNREADABLE"), ("yes", "STOP_UNREADABLE"), (OSError("stop entry"), "STOP_UNREADABLE")):
                with self.subTest(entry=entry, capability=capability, stop=repr(answer)):
                    probe = Probe(stop=answer)
                    decision = probe.decide(entry, capability, all_honoured())
                    if entry in a.PROTECTIVE_ENTRIES:
                        self.assertEqual(decision.kind, "PROCEED")
                        self.assertNotIn("stop", probe.calls)
                    else:
                        self.assertEqual((decision.kind, decision.reason), ("STOPPED", reason))
                        self.assertNotIn("activity", probe.calls)

    def test_a_disabled_or_malformed_snapshot_refuses_before_any_observation(self):
        for entry, capability in pairs():
            if entry in a.PROTECTIVE_ENTRIES:
                continue
            for label, snapshot in (("disabled", code_paths()), ("none", None), ("empty", {}), ("shape", {"code_paths": {capability: {"honoured": "yes"}}}),
                                    ("no row", {"code_paths": {}})):
                with self.subTest(entry=entry, capability=capability, snapshot=label):
                    probe = Probe()
                    decision = probe.decide(entry, capability, snapshot)
                    self.assertEqual(decision.kind, "AUTONOMY_DISABLED")
                    self.assertEqual(probe.calls, [])

    def test_owner_activity_deferral_has_no_idle_timer_or_sleep(self):
        """Activity is converted into one DEFER, never into a wait or a retry: no clock, sleep, timer or thread is reachable from the contract, no loop surrounds an
        observation, and each observer is asked at most once per decision."""
        for name in ("time", "threading", "sched", "asyncio", "signal"):
            self.assertFalse(hasattr(a, name), name)
        forbidden = {"sleep", "wait", "Timer", "Event", "Thread", "monotonic", "time", "perf_counter", "time_ns", "timeout", "retry", "poll", "select", "run_forever"}
        for function in (a.entry_decision, a.guarded_entry, a._observe, a.adjudicate_stage_result, a.stop_clear_decision):
            tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
            names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} | {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
            with self.subTest(function=function.__name__):
                self.assertEqual(names & forbidden, set())
                self.assertEqual([n for n in ast.walk(tree) if isinstance(n, (ast.While, ast.For, ast.AsyncFor))], [])
        with mock.patch.object(time, "sleep", side_effect=AssertionError("slept")), mock.patch.object(time, "monotonic", side_effect=AssertionError("clock")), \
                mock.patch.object(time, "time", side_effect=AssertionError("clock")), mock.patch.object(threading.Event, "wait", side_effect=AssertionError("waited")), \
                mock.patch.object(threading, "Timer", side_effect=AssertionError("timer")):
            for activity, expected in ((True, "DEFER"), (None, "DEFER"), (False, "PROCEED")):
                probe = Probe(activity=activity)
                decision = probe.decide("launch", "observed_launch", all_honoured())
                self.assertEqual(decision.kind, expected)
                self.assertEqual(probe.calls.count("activity"), 1)
                self.assertLessEqual(probe.calls.count("formal_save"), 1)
                self.assertLessEqual(probe.calls.count("stop"), 1)

    def test_the_dispatch_follows_only_a_proceed_and_its_errors_are_not_swallowed(self):
        calls = []
        probe = Probe()
        decision, result = a.guarded_entry("install_publish", "autopilot", all_honoured(), lambda: calls.append(1) or "done", activity=probe.activity,
                                           formal_save=probe.formal_save, stop=probe.stop)
        self.assertEqual((decision.kind, result, calls), ("PROCEED", "done", [1]))

        def failing():
            raise RuntimeError("dispatch failed")
        with self.assertRaises(RuntimeError):
            a.guarded_entry("install_publish", "autopilot", all_honoured(), failing, activity=probe.activity, formal_save=probe.formal_save, stop=probe.stop)


# ---------------------------------------------------------------- AUTO-S0 exact tests: the receipt of a rollback and the evidence of a promotion (review S0-1 D2, D5)
class RollbackReceiptTests(unittest.TestCase):
    def test_a_rollback_without_the_receipt_of_an_owned_operation_is_a_hard_stop(self):
        """D2: the rollback entry keeps its exemption from the capability and the Stop checks (a Stop or a withdrawn consent must still let a run undo what it did) but it is
        not an authorization: it needs the hash-bound receipt of a previously PROCEEDed, owned operation of the same capability and run. Without it the decision is HARD_STOP."""
        for capability in sorted(a.ENTRY_POINTS["rollback"]):
            with self.subTest(capability=capability):
                for label, over, reason in (
                        ("no receipt", {"receipt": None}, "ROLLBACK_WITHOUT_RECEIPT"),
                        ("no run", {"run_id": None}, "ROLLBACK_RECEIPT_MISMATCH"),
                        ("another run", {"run_id": RUN + "-other"}, "ROLLBACK_RECEIPT_MISMATCH"),
                        ("not a mapping", {"receipt": "receipt"}, "ROLLBACK_WITHOUT_RECEIPT"),
                        ("extra key", {"receipt": dict(receipt_for(capability), extra=1)}, "ROLLBACK_WITHOUT_RECEIPT"),
                        ("missing key", {"receipt": {k: v for k, v in receipt_for(capability).items() if k != "decision"}}, "ROLLBACK_WITHOUT_RECEIPT"),
                        ("tampered digest", {"receipt": dict(receipt_for(capability), sha256="0" * 64)}, "ROLLBACK_RECEIPT_INVALID"),
                        ("tampered evidence", {"receipt": dict(receipt_for(capability), evidence_sha256="c" * 64)}, "ROLLBACK_RECEIPT_INVALID"),
                        ("not a launch or promotion receipt", {"receipt": dict(receipt_for(capability), entry="install_publish")}, "ROLLBACK_RECEIPT_INVALID")):
                    probe = Probe()
                    decision = probe.decide("rollback", capability, all_honoured(), **over)
                    self.assertEqual((decision.kind, decision.reason), ("HARD_STOP", reason), label)
                    self.assertEqual(probe.calls, [], "a rollback with no receipt is refused before any observation: " + label)
                    dispatched = []
                    self.assertEqual(Probe().guard("rollback", capability, all_honoured(), lambda: dispatched.append(1), **over)[1], None)
                    self.assertEqual(dispatched, [], label)
        # a receipt of another capability's operation does not release this capability's rollback
        mine = receipt_for("observed_launch")
        for capability in ("integrated_runtime_qa", "local_promotion"):
            self.assertEqual(Probe().decide("rollback", capability, all_honoured(), receipt=mine).reason, "ROLLBACK_RECEIPT_MISMATCH", capability)
        self.assertEqual(Probe().decide("rollback", "observed_launch", all_honoured()).kind, "PROCEED", "control: the valid receipt of the same capability and run")

    def test_the_receipt_is_the_hash_bound_record_of_a_proceeded_operation(self):
        receipt = a.entry_receipt("launch", "observed_launch", RUN, "d" * 64)
        self.assertEqual(set(receipt), {"schema", "entry", "capability", "run_id", "evidence_sha256", "decision", "sha256"})
        self.assertEqual((receipt["schema"], receipt["decision"], a.RECEIPT_SCHEMA), (a.RECEIPT_SCHEMA, "PROCEED", "modops.entry-receipt.v1"))
        body = {k: v for k, v in receipt.items() if k != "sha256"}
        self.assertEqual(receipt["sha256"], sha(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")))
        self.assertIsNone(a.receipt_problem(receipt, "observed_launch", RUN))
        self.assertEqual(a.ROLLBACK_OF, {"observed_launch": "launch", "integrated_runtime_qa": "launch", "local_promotion": "promotion"})
        # a receipt exists only for an entry that can be undone and a capability that governs it
        for entry, capability, run, digest in (("rollback", "observed_launch", RUN, "d" * 64), ("nonexistent", "observed_launch", RUN, "d" * 64), ("launch", "autopilot", RUN, "d" * 64),
                                               ("launch", "observed_launch", "", "d" * 64), ("launch", "observed_launch", None, "d" * 64), ("launch", "observed_launch", RUN, "xyz"),
                                               ("launch", "observed_launch", RUN, None), (None, "observed_launch", RUN, "d" * 64)):
            self.assertIsNone(a.entry_receipt(entry, capability, run, digest), (entry, capability, run, digest))
        # a local_promotion rollback needs the receipt of the promotion it undoes, not of a launch
        promotion = a.entry_receipt("promotion", "local_promotion", RUN, "e" * 64)
        self.assertIsNone(a.receipt_problem(promotion, "local_promotion", RUN))
        self.assertEqual(a.receipt_problem(receipt, "local_promotion", RUN), "ROLLBACK_RECEIPT_MISMATCH")

    def test_the_rollback_keeps_the_activity_deferral_the_save_check_and_its_stop_exemption(self):
        for capability in sorted(a.ENTRY_POINTS["rollback"]):
            with self.subTest(capability=capability):
                probe = Probe(activity=True, formal_save="CHANGED")
                decision = probe.decide("rollback", capability, all_honoured())
                self.assertEqual((decision.kind, decision.reason), ("DEFER", "OWNER_ACTIVE"))
                self.assertNotIn("stop", probe.calls)
                probe = Probe(formal_save="CHANGED")
                self.assertEqual((probe.decide("rollback", capability, all_honoured()).kind, probe.decide("rollback", capability, all_honoured()).reason), ("HARD_STOP", "FORMAL_SAVE_DELTA"))
                # protective: a pending Stop and a withdrawn consent do not stop it
                self.assertEqual(Probe(stop=True).decide("rollback", capability, code_paths()).kind, "PROCEED")
                self.assertEqual(Probe(stop=OSError("stop entry")).decide("rollback", capability, code_paths()).kind, "PROCEED")


class PromotionLayerTests(unittest.TestCase):
    def test_a_promotion_needs_every_conflict_layer_complete(self):
        """D5: incomplete is never PASS and blocks promotion (amendment item (e)). Missing, unknown and non-COMPLETE layers all refuse, before any activity or save check."""
        self.assertEqual(a.CONFLICT_LAYERS, ("loose_assets", "archive_precedence", "plugin_records_order", "scripts", "dependencies", "patches", "generator_inputs"))
        self.assertEqual(a.LAYER_RESULTS, ("COMPLETE", "INCOMPLETE", "INVALIDATED"))
        self.assertEqual(Probe().decide("promotion", "local_promotion", all_honoured()).kind, "PROCEED")
        cases = [("missing layers", None, "LAYER_EVIDENCE_MISSING"), ("empty", {}, "LAYER_EVIDENCE_MISSING"), ("not a mapping", [("loose_assets", "COMPLETE")], "LAYER_EVIDENCE_MISSING"),
                 ("extra layer", dict(COMPLETE_LAYERS, extra="COMPLETE"), "LAYER_EVIDENCE_MISSING"),
                 ("one layer missing", {k: v for k, v in COMPLETE_LAYERS.items() if k != "scripts"}, "LAYER_EVIDENCE_MISSING")]
        for layer in a.CONFLICT_LAYERS:
            cases.append(("incomplete " + layer, dict(COMPLETE_LAYERS, **{layer: "INCOMPLETE"}), "LAYER_INCOMPLETE"))
            cases.append(("invalidated " + layer, dict(COMPLETE_LAYERS, **{layer: "INVALIDATED"}), "LAYER_INCOMPLETE"))
            cases.append(("unknown " + layer, dict(COMPLETE_LAYERS, **{layer: "PASS"}), "LAYER_RESULT_UNKNOWN"))
            cases.append(("non-text " + layer, dict(COMPLETE_LAYERS, **{layer: True}), "LAYER_RESULT_UNKNOWN"))
        for label, layers, reason in cases:
            with self.subTest(label):
                probe = Probe(activity=True, formal_save="CHANGED")
                decision = probe.decide("promotion", "local_promotion", all_honoured(), layers=layers)
                self.assertEqual((decision.kind, decision.reason), ("HARD_STOP", reason))
                self.assertNotIn("activity", probe.calls)
                self.assertNotIn("formal_save", probe.calls)
        # the evidence belongs to the promotion entry only
        self.assertEqual(Probe().decide("install_publish", "autopilot", all_honoured(), layers=None).kind, "PROCEED")

    def test_the_seven_audit_classes_are_incomplete_layer_results(self):
        self.assertEqual(a.AUDIT_CLASS_LAYER, {
            "AUDIT_RECORD_SEMANTICS_NOT_ANALYSED": "plugin_records_order", "AUDIT_RECORD_ORDER_UNQUALIFIED": "plugin_records_order",
            "AUDIT_RECORD_ORIGIN_GAPS": "plugin_records_order", "AUDIT_RECORDS_NOT_ANALYSED": "plugin_records_order",
            "AUDIT_CONTAINERS_NOT_PARSED": "archive_precedence", "AUDIT_CONTAINER_ORDER_UNQUALIFIED": "archive_precedence",
            "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED": "archive_precedence"}, "an independent copy of the table: the record classes name the records layer, the container classes the archive layer")
        self.assertEqual(len(a.AUDIT_CLASS_LAYER), 7)
        self.assertEqual(a.AUDIT_INCOMPLETE_CLASSES, frozenset(a.AUDIT_CLASS_LAYER))
        self.assertEqual(a.audit_layers(a.AUDIT_CLASS_LAYER), {"plugin_records_order": "INCOMPLETE", "archive_precedence": "INCOMPLETE"})
        for code, layer in a.AUDIT_CLASS_LAYER.items():
            self.assertEqual(a.audit_layers([code])[layer], "INCOMPLETE", code)
            self.assertIn(layer, a.CONFLICT_LAYERS)
        self.assertEqual(modops.AUDIT_LAUNCH_PASSABLE, a.AUDIT_INCOMPLETE_CLASSES, "tripwire: the launch-passable classes of the audit gate are the classes this table names")


# ---------------------------------------------------------------- AUTO-S0 exact tests: the closed lifecycle (review S0-1 D9)
class LifecycleTests(unittest.TestCase):
    def chain(self, count, run=RUN, status="COMPLETE"):
        receipts, previous = [], None
        for index in range(count):
            receipt = a.lifecycle_receipt(a.LIFECYCLE_STATES[index], run, previous, "%064x" % (index + 1), status)
            receipts.append(receipt)
            previous = receipt["sha256"]
        return receipts

    def test_the_states_and_the_terminals_are_closed(self):
        self.assertEqual(a.LIFECYCLE_STATES, ("PREFLIGHTED", "MACHINE_BOUND", "BASELINE_READY", "CANDIDATES_REVIEWED", "SELECTED_UNSEALED", "TOOLCHAIN_READY", "PLAN_SEALED", "ACQUIRED",
                                              "INSTALLED", "ANALYSED", "PATCHED", "GENERATED", "LOCALIZED", "RUNTIME_ACCEPTED", "PROMOTED"))
        self.assertEqual(a.LIFECYCLE_TERMINALS, ("NEEDS_OWNER_ACTION", "DEFER", "RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN", "HARD_STOP"))
        self.assertEqual(len(set(a.LIFECYCLE_STATES) | set(a.LIFECYCLE_TERMINALS)), 21)

    def test_a_state_is_entered_only_from_its_predecessor_and_a_terminal_has_no_successor(self):
        states = a.LIFECYCLE_STATES
        for index, current in enumerate(states):
            for target in states + a.LIFECYCLE_TERMINALS:
                expected = target in a.LIFECYCLE_TERMINALS or (index + 1 < len(states) and target == states[index + 1])
                self.assertIs(a.lifecycle_transition_allowed(current, target), expected, (current, target))
        for terminal in a.LIFECYCLE_TERMINALS:
            for target in states + a.LIFECYCLE_TERMINALS:
                self.assertFalse(a.lifecycle_transition_allowed(terminal, target), (terminal, target))
        for current, target in ((None, "PREFLIGHTED"), ("PREFLIGHTED", None), ("preflighted", "MACHINE_BOUND"), ("PREFLIGHTED", "machine_bound"), (3, 4), ("", ""), ("PROMOTED", "PREFLIGHTED")):
            self.assertFalse(a.lifecycle_transition_allowed(current, target), (current, target))
        self.assertFalse(a.lifecycle_transition_allowed("PREFLIGHTED", "BASELINE_READY"), "no skipped state")
        self.assertFalse(a.lifecycle_transition_allowed("INSTALLED", "ACQUIRED"), "no step back")
        for terminal in ("RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN"):  # S6b: each may end a run from any state, none has a successor inside it
            self.assertTrue(a.lifecycle_transition_allowed("PLAN_SEALED", terminal), terminal)
            self.assertFalse(a.lifecycle_transition_allowed(terminal, "ACQUIRED"), terminal)
            self.assertFalse(a.lifecycle_transition_allowed(terminal, "HARD_STOP"), terminal)

    def test_a_fresh_run_follows_only_a_deferral_or_an_owner_action(self):
        self.assertTrue(a.fresh_run_may_follow("DEFER"))
        self.assertTrue(a.fresh_run_may_follow("NEEDS_OWNER_ACTION"))
        for other in ("HARD_STOP", "PROMOTED", "PREFLIGHTED", "STOPPED", "AUTONOMY_DISABLED", "", None, 4, ["DEFER"], "defer"):
            self.assertFalse(a.fresh_run_may_follow(other), repr(other))
        # S6b: the other terminals reopen only on their own predicate; with none given they allow nothing
        for terminal in ("RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN"):
            self.assertFalse(a.fresh_run_may_follow(terminal), terminal)

    def limit(self, **over):
        return dict({"provider": "api.example.invalid", "status": 429, "reset_epoch": 2000, "recorded_epoch": 1000}, **over)

    def test_a_rate_limit_allows_a_fresh_run_only_after_the_recorded_reset(self):
        self.assertIsNone(a.rate_limit_reset_problem(self.limit(), 2000))
        self.assertTrue(a.fresh_run_may_follow("RATE_LIMITED", evidence=self.limit(), now=2000))
        self.assertTrue(a.fresh_run_may_follow("RATE_LIMITED", evidence=self.limit(), now=99999))
        self.assertEqual(a.rate_limit_reset_problem(self.limit(), 1999), "RATE_LIMIT_NOT_RESET")
        self.assertFalse(a.fresh_run_may_follow("RATE_LIMITED", evidence=self.limit(), now=1999))
        # a missing reset is never read as passed, whatever the clock says
        self.assertEqual(a.rate_limit_reset_problem(self.limit(reset_epoch=None), 10**9), "RATE_LIMIT_RESET_MISSING")
        self.assertFalse(a.fresh_run_may_follow("RATE_LIMITED", evidence=self.limit(reset_epoch=None), now=10**9))
        for bad in (None, {}, "reset", self.limit(provider=""), self.limit(status="429"), self.limit(reset_epoch=0), self.limit(reset_epoch=True), dict(self.limit(), extra=1),
                    {k: v for k, v in self.limit().items() if k != "recorded_epoch"}):
            self.assertIsNotNone(a.rate_limit_reset_problem(bad, 10**9), repr(bad))
            self.assertFalse(a.fresh_run_may_follow("RATE_LIMITED", evidence=bad, now=10**9), repr(bad))
        self.assertIsNotNone(a.rate_limit_reset_problem(self.limit(), None))

    def test_not_qualified_and_unknown_reopen_only_on_changed_evidence(self):
        old, new = "a" * 64, "b" * 64
        for terminal in ("NOT_QUALIFIED", "UNKNOWN"):
            self.assertTrue(a.fresh_run_may_follow(terminal, previous=old, current=new), terminal)
            self.assertFalse(a.fresh_run_may_follow(terminal, previous=old, current=old), terminal)
            self.assertFalse(a.fresh_run_may_follow(terminal, previous=None, current=new), terminal)
            self.assertFalse(a.fresh_run_may_follow(terminal, previous=old, current="xyz"), terminal)
        self.assertEqual(a.evidence_change_problem(old, old), "EVIDENCE_UNCHANGED")
        self.assertEqual(a.evidence_change_problem(old, "A" * 64), "EVIDENCE_DIGEST")
        self.assertFalse(a.fresh_run_may_follow("HARD_STOP", evidence=self.limit(), now=10**9, previous=old, current=new), "a hard stop never reopens")

    def test_a_same_run_retry_is_refused(self):
        self.assertIsNone(a.fresh_run_identity_problem("run-1", "trial-1", "run-2", "trial-2"))
        self.assertEqual(a.fresh_run_identity_problem("run-1", "trial-1", "run-1", "trial-2"), "SAME_RUN_RETRY")
        self.assertEqual(a.fresh_run_identity_problem("run-1", "trial-1", "run-2", "trial-1"), "SAME_RUN_RETRY")
        for bad in ("", None, 3):
            self.assertEqual(a.fresh_run_identity_problem(bad, "trial-1", "run-2", "trial-2"), "RUN_IDENTITY", repr(bad))

    def test_a_complete_chain_from_the_first_state_is_legal_and_may_end_anywhere(self):
        for count in range(1, len(a.LIFECYCLE_STATES) + 1):
            self.assertIsNone(a.lifecycle_problem(self.chain(count)), count)
        self.assertIsNone(a.lifecycle_problem(tuple(self.chain(5))))
        self.assertIsNone(a.lifecycle_problem(self.chain(3, status="NOT_REQUIRED")))

    def test_forbidden_transitions_and_missing_predecessor_evidence_are_refused(self):
        chain = self.chain(6)
        self.assertEqual(a.lifecycle_problem([]), "LIFECYCLE_EMPTY")
        self.assertEqual(a.lifecycle_problem(None), "LIFECYCLE_EMPTY")
        self.assertEqual(a.lifecycle_problem("chain"), "LIFECYCLE_EMPTY")
        # a skipped state: the third receipt follows the first
        skipped = [chain[0], chain[1], chain[3]]
        self.assertEqual(a.lifecycle_problem(skipped), "LIFECYCLE_ORDER")
        # a chain that does not start at the first state
        self.assertEqual(a.lifecycle_problem(chain[1:]), "LIFECYCLE_ORDER")
        # a step back and a repeat
        self.assertEqual(a.lifecycle_problem([chain[0], chain[1], chain[0]]), "LIFECYCLE_ORDER")
        self.assertEqual(a.lifecycle_problem([chain[0], chain[0]]), "LIFECYCLE_ORDER")
        # review S0-2 E8: the last state has no successor; a complete chain plus one more receipt (a duplicate of the last, a repeat of the first, a foreign one) is a deterministic
        # refusal, never an IndexError, and so is a chain of any longer length
        full = self.chain(len(a.LIFECYCLE_STATES))
        self.assertEqual(len(full), len(a.LIFECYCLE_STATES))
        self.assertIsNone(a.lifecycle_problem(full))
        for extra in (full[-1], full[0], dict(full[-1], sha256="0" * 64), {"state": "PROMOTED"}, "x", None):
            with self.subTest(extra=repr(extra)[:40]):
                self.assertEqual(a.lifecycle_problem(full + [extra]), "LIFECYCLE_ORDER")
                self.assertEqual(a.lifecycle_problem(tuple(full) + (extra,)), "LIFECYCLE_ORDER")
        self.assertEqual(a.lifecycle_problem(full * 3), "LIFECYCLE_ORDER")
        self.assertEqual(a.lifecycle_problem(full + full[:1] * 1000), "LIFECYCLE_ORDER")
        # missing predecessor evidence: the receipt names a digest that is not the previous receipt's
        orphan = a.lifecycle_receipt("MACHINE_BOUND", RUN, "f" * 64, "%064x" % 2)
        self.assertEqual(a.lifecycle_problem([chain[0], orphan]), "LIFECYCLE_PREDECESSOR")
        # a receipt of another run in the middle of the chain
        other = a.lifecycle_receipt("MACHINE_BOUND", RUN + "-other", chain[0]["sha256"], "%064x" % 2)
        self.assertEqual(a.lifecycle_problem([chain[0], other]), "LIFECYCLE_PREDECESSOR")
        # the first state has no predecessor, every other state needs one
        self.assertIsNone(a.lifecycle_receipt("PREFLIGHTED", RUN, "a" * 64, "b" * 64))
        self.assertIsNone(a.lifecycle_receipt("MACHINE_BOUND", RUN, None, "b" * 64))
        # a tampered receipt, a foreign key, an unknown state or status, a non-hash evidence
        tampered = dict(chain[1], evidence_sha256="9" * 64)
        self.assertEqual(a.lifecycle_problem([chain[0], tampered]), "LIFECYCLE_RECEIPT_INVALID")
        self.assertEqual(a.lifecycle_problem([chain[0], dict(chain[1], extra=1)]), "LIFECYCLE_RECEIPT_SHAPE")
        self.assertEqual(a.lifecycle_problem([chain[0], {k: v for k, v in chain[1].items() if k != "status"}]), "LIFECYCLE_RECEIPT_SHAPE")
        self.assertEqual(a.lifecycle_problem([chain[0], "receipt"]), "LIFECYCLE_RECEIPT_SHAPE")
        for state in ("DEFER", "HARD_STOP", "NEEDS_OWNER_ACTION", "UNKNOWN", None, 3):
            self.assertIsNone(a.lifecycle_receipt(state, RUN, None, "b" * 64), repr(state))
        for status in ("PASS", "SKIPPED", "", None, True):
            self.assertIsNone(a.lifecycle_receipt("PREFLIGHTED", RUN, None, "b" * 64, status), repr(status))
        for digest in ("xyz", "", None, "A" * 64, "a" * 63):
            self.assertIsNone(a.lifecycle_receipt("PREFLIGHTED", RUN, None, digest), repr(digest))
        self.assertIsNone(a.lifecycle_receipt("PREFLIGHTED", "", None, "b" * 64))
        self.assertIsNone(a.lifecycle_receipt("PREFLIGHTED", None, None, "b" * 64))
        self.assertEqual(a.lifecycle_problem([chain[0], dict(chain[1], state="DEFER")]), "LIFECYCLE_RECEIPT_INVALID")

    def test_the_receipt_schema_is_hash_bound(self):
        receipt = a.lifecycle_receipt("PREFLIGHTED", RUN, None, "b" * 64)
        self.assertEqual(set(receipt), {"schema", "state", "run_id", "predecessor_sha256", "evidence_sha256", "status", "sha256"})
        self.assertEqual((receipt["schema"], a.LIFECYCLE_RECEIPT_SCHEMA), ("modops.lifecycle-receipt.v1", "modops.lifecycle-receipt.v1"))
        body = {k: v for k, v in receipt.items() if k != "sha256"}
        self.assertEqual(receipt["sha256"], sha(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")))
        self.assertEqual(a.LIFECYCLE_STATUSES, ("COMPLETE", "NOT_REQUIRED"))

    def test_an_owner_action_names_the_exact_page_file_version_folder_and_typed_identity(self):
        good = {"page": "https://example.invalid/mod/1", "file": "Mod Main-1-0.7z", "version": "1.0", "folder": "downloads-folder",
                "expected": {"type": "SHA256", "value": "a" * 64}, "observed": "NOT_OBSERVED"}
        self.assertEqual(a.OWNER_ACTION_FIELDS, ("page", "file", "version", "folder", "expected", "observed"))
        self.assertIsNone(a.owner_action_problem(good))
        for field in a.OWNER_ACTION_FIELDS:
            self.assertEqual(a.owner_action_problem({k: v for k, v in good.items() if k != field}), "OWNER_ACTION_FIELDS", field)
        for field in a.OWNER_ACTION_FIELDS[:4]:
            self.assertEqual(a.owner_action_problem(dict(good, **{field: ""})), "OWNER_ACTION_VALUES", field)
            self.assertEqual(a.owner_action_problem(dict(good, **{field: None})), "OWNER_ACTION_VALUES", field)
        self.assertEqual(a.owner_action_problem(dict(good, extra="x")), "OWNER_ACTION_FIELDS")
        self.assertEqual(a.owner_action_problem(dict(good, expected={"type": "SHA256", "value": "xyz"})), "OWNER_ACTION_IDENTITY")
        self.assertEqual(a.owner_action_problem(dict(good, expected="NOT_OBSERVED")), "OWNER_ACTION_IDENTITY", "the expected identity is never optional")
        self.assertEqual(a.owner_action_problem(dict(good, expected=None)), "OWNER_ACTION_IDENTITY")
        self.assertEqual(a.owner_action_problem(dict(good, observed=None)), "OWNER_ACTION_IDENTITY")
        self.assertEqual(a.owner_action_problem(None), "OWNER_ACTION_FIELDS")
        self.assertEqual(a.owner_action_problem("do it"), "OWNER_ACTION_FIELDS")
        # the legacy five-field shape (a bare expected_sha256) is not an owner action any more
        legacy = {k: v for k, v in good.items() if k not in ("expected", "observed")} | {"expected_sha256": "a" * 64}
        self.assertEqual(a.owner_action_problem(legacy), "OWNER_ACTION_FIELDS")

    def test_a_nexus_md5_is_typed_and_never_a_sha256(self):
        good = {"page": "https://example.invalid/mod/1", "file": "Mod Main-1-0.7z", "version": "1.0", "folder": "downloads-folder",
                "expected": {"type": "NEXUS_MD5", "value": "c" * 32}, "observed": {"type": "NEXUS_MD5", "value": "c" * 32}}
        self.assertIsNone(a.owner_action_problem(good))
        for kind, value in (("SHA256", "c" * 32), ("PUBLISHER_DIGEST", "c" * 32), ("NEXUS_MD5", "c" * 64), ("NEXUS_MD5", "C" * 32), ("MD5", "c" * 32), ("sha256", "c" * 64)):
            self.assertEqual(a.owner_action_problem(dict(good, expected={"type": kind, "value": value})), "OWNER_ACTION_IDENTITY", (kind, len(value)))
            self.assertEqual(a.owner_action_problem(dict(good, observed={"type": kind, "value": value})), "OWNER_ACTION_IDENTITY", (kind, len(value)))
        self.assertEqual(a.owner_action_problem(dict(good, expected={"type": "NEXUS_MD5", "value": "c" * 32, "sha256": "c" * 64})), "OWNER_ACTION_IDENTITY")


def audit_human_producers(sources, root="cmd_audit_new_trial", notes_function=("container_layer.py", "_notes")):
    """Review S0-5 L3: the codes the audit command can emit as HUMAN ACTIONS, read from the sources (a dict of file name to text).

    A human action is made by a `.human(code, ...)` call (Report.human, _AuditNotes.human, the local wrapper of the profile audit) or by a ModopsError / ni_fail raised with the status
    NEEDS_HUMAN (Report.record_error turns it into one). The scan follows the calls of `root` through the module functions and the methods of the classes it instantiates, and takes
    the codes of the container layer's notes (which audit_run turns into human actions) from the named function. Returns (codes, dynamic) where `dynamic` is the set of functions that
    call `.human` with a code that is not a literal: they are known producers by construction (record_error, _AuditNotes.close, audit_run's loop over the container notes, the local
    wrapper) and a new one must be reviewed."""
    trees = {name: ast.parse(text) for name, text in sources.items()}
    funcs, classes, consts = {}, {}, {}
    for fname, tree in trees.items():
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                funcs.setdefault(node.name, []).append((fname, node))
            elif isinstance(node, ast.ClassDef):
                classes[node.name] = (fname, node)
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                consts[(fname, node.targets[0].id)] = node.value.value

    def literal(node, fname):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return consts.get((fname, node.id)) if isinstance(node, ast.Name) else None

    seen, order = set(), []

    def walk(fname, fn, owner=None):
        key = (fname, owner, fn.name, fn.lineno)
        if key in seen:
            return
        seen.add(key)
        order.append((fname, owner, fn))
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            if isinstance(f, ast.Name):
                for other in funcs.get(f.id, []):
                    walk(other[0], other[1])
                if f.id in classes:
                    cfile, cnode = classes[f.id]
                    for method in cnode.body:
                        if isinstance(method, ast.FunctionDef):
                            walk(cfile, method, f.id)
            elif isinstance(f, ast.Attribute):
                instantiated = {o[1] for o in order}
                for cname, (cfile, cnode) in classes.items():
                    if cname in instantiated:
                        for method in cnode.body:
                            if isinstance(method, ast.FunctionDef) and method.name == f.attr:
                                walk(cfile, method, cname)
                if isinstance(f.value, ast.Name):   # a call through a module alias reaches that module's function of the same name
                    for other in funcs.get(f.attr, []):
                        if other[0] != fname:
                            walk(other[0], other[1])

    for fname, fn in funcs[root]:
        walk(fname, fn)
    codes, dynamic = set(), set()
    for fname, owner, fn in order:
        for node in ast.walk(fn):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if name == "human" and node.args:
                code = literal(node.args[0], fname)
                if code is None:
                    dynamic.add(fn.name)
                else:
                    codes.add(code)
            elif name in ("ModopsError", "ni_fail") and node.args:
                status = node.args[2] if len(node.args) > 2 else next((kw.value for kw in node.keywords if kw.arg == "status"), None)
                if status is not None and literal(status, fname) == "NEEDS_HUMAN":
                    code = literal(node.args[0], fname)
                    assert code is not None, "a NEEDS_HUMAN raise with a code that is not a literal: " + ast.unparse(node)
                    codes.add(code)
    nfile, nname = notes_function
    if nfile in trees:
        for node in trees[nfile].body:
            if isinstance(node, ast.FunctionDef) and node.name == nname:
                codes.update(consts[(nfile, n.id)] for n in ast.walk(node) if isinstance(n, ast.Name) and (nfile, n.id) in consts and consts[(nfile, n.id)].startswith("AUDIT_"))
    return codes, dynamic


def audit_human_mismatch(producers, listed):
    """(codes a producer emits that the table does not list, listed codes that no producer emits): both must be empty."""
    return set(producers) - set(listed), set(listed) - set(producers)


# ---------------------------------------------------------------- AUTO-S0 exact tests: closed result schemas
class ResultSchemaTests(unittest.TestCase):
    def result(self, **over):
        return dict({"schema": "modops.s0-test-stage.v1", "exit_code": 0, "code": "STAGE_COMPLETE", "mods": (), "facts": frozenset()}, **over)

    def test_unknown_result_schema_is_hard_stop(self):
        table = {"s0-test-stage": frozenset({("modops.s0-test-stage.v1", 0, "STAGE_COMPLETE"), ("modops.s0-test-stage.v1", 4, "OWNER_ACTIVE")})}
        # D9: the stages of the 2026-10-08 pipeline register the one command-result schema; no stage of a later capability has a result schema yet, so every such result is a HARD_STOP
        self.assertEqual(set(a.STAGE_RESULT_CONTRACTS), set(a.COMMAND_STAGES))
        self.assertEqual(a.COMMAND_STAGES, ("hardware", "plan", "acquire", "install", "install-probe", "audit"))
        for stage in ("s0-test-stage", "baseline", "patch", "generator", "promotion"):
            with self.subTest(stage=stage, table="committed"):
                verdict = a.adjudicate_stage_result(stage, self.result())
                self.assertEqual((verdict.kind, verdict.reason), ("HARD_STOP", "UNKNOWN_RESULT_SCHEMA"))
        self.assertEqual(a.adjudicate_stage_result("s0-test-stage", self.result(), table).kind, "PASS", "a listed triple is classified")
        self.assertEqual(a.adjudicate_stage_result("s0-test-stage", self.result(exit_code=4, code="OWNER_ACTIVE"), table).kind, "DEFER")
        unknown = (self.result(schema="modops.s0-test-stage.v2"), self.result(code="OTHER"), self.result(exit_code=3), self.result(exit_code=0, code=None),
                   self.result(exit_code=True), self.result(exit_code="0"), self.result(schema=None), self.result(schema=7), self.result(code=5),
                   dict(self.result(), extra=1), {k: v for k, v in self.result().items() if k != "facts"}, "not a mapping", None, [])
        for index, result in enumerate(unknown):
            with self.subTest(result=index):
                verdict = a.adjudicate_stage_result("s0-test-stage", result, table)
                self.assertEqual((verdict.kind, verdict.reason), ("HARD_STOP", "UNKNOWN_RESULT_SCHEMA"), "an exit code of 0 is not a pass for an unlisted combination")
        for stage in (None, "", 5, "x" * 65, "other-stage"):
            self.assertEqual(a.adjudicate_stage_result(stage, self.result(), table).kind, "HARD_STOP")
        for bad_table in (None, [], {"s0-test-stage": [("modops.s0-test-stage.v1", 0, "STAGE_COMPLETE")]}, {"s0-test-stage": None}):
            self.assertEqual(a.adjudicate_stage_result("s0-test-stage", self.result(), bad_table if bad_table is not None else {}).kind, "HARD_STOP")
        with mock.patch.object(a, "classify", side_effect=AssertionError("classify ran for an unlisted result")):
            self.assertEqual(a.adjudicate_stage_result("s0-test-stage", self.result(schema="modops.other.v1"), table).kind, "HARD_STOP")
        # a listed triple still meets the safety facts and the type rules of classify
        self.assertEqual(a.adjudicate_stage_result("s0-test-stage", self.result(facts=frozenset({"formal_save_changed"})), table).kind, "HARD_STOP")
        self.assertEqual(a.adjudicate_stage_result("s0-test-stage", self.result(facts=frozenset({"made_up"})), table).reason, "UNKNOWN_FACT")

    def test_the_registered_command_stages_accept_only_their_own_rows(self):
        """Review S0-2 E7: no wildcard. Each command stage lists the exact (exit code, row label) rows that autopilot_outcome acts on, with the one command schema; every other
        combination, an unknown code beside valid success evidence included, is HARD_STOP before classify."""
        rows = {
            "hardware": {(0, "HARDWARE_COMPLETE")},
            "plan": {(0, "PLAN_SELECTED")},
            "acquire": {(0, "ACQUIRED"), (1, "TOOLS_RUNNING"), (4, "STAGE_DEFER")},
            "install": {(0, "INSTALL_COMPLETE"), (0, "INSTALL_ALREADY_COMPLETE"), (1, "INSTALL_PLAN_STALE"), (1, "INSTALL_TARGET_CHANGED"), (1, "TOOLS_RUNNING"), (4, "STAGE_DEFER"),
                        (5, "ROLLBACK_FAILED")},
            "install-probe": {(0, "INSTALL_ALREADY_COMPLETE")},
            "audit": {(0, "AUDIT_COMPLETE"), (3, "AUDIT_NEEDS_HUMAN")},
        }
        self.assertEqual({stage: set(value) for stage, value in a.COMMAND_STAGE_ROWS.items()}, rows)
        self.assertEqual(set(a.STAGE_RESULT_CONTRACTS), set(a.COMMAND_STAGES))
        self.assertEqual(a.COMMAND_STAGES, ("hardware", "plan", "acquire", "install", "install-probe", "audit"))
        every_label = {label for value in rows.values() for _, label in value}
        for stage in a.COMMAND_STAGES:
            self.assertEqual(a.STAGE_RESULT_CONTRACTS[stage], frozenset((a.COMMAND_RESULT_SCHEMA, code, label) for code, label in rows[stage]), stage)
            self.assertFalse(any(label == "*" for _, _, label in a.STAGE_RESULT_CONTRACTS[stage]), "no wildcard row")
            for exit_code in range(6):
                for label in sorted(every_label) + [None, "ANY_CODE", "*", "", "plan_selected"]:
                    verdict = a.adjudicate_stage_result(stage, self.result(schema=a.COMMAND_RESULT_SCHEMA, exit_code=exit_code, code=label))
                    with self.subTest(stage=stage, exit=exit_code, code=label):
                        if (exit_code, label) in rows[stage]:
                            self.assertNotEqual(verdict.reason, "UNKNOWN_RESULT_SCHEMA")
                            self.assertEqual(verdict.kind, {0: "PASS", 4: "DEFER", 5: "HARD_STOP", 3: "FAIL", 1: "HARD_STOP"}[exit_code])
                        else:
                            self.assertEqual((verdict.kind, verdict.reason), ("HARD_STOP", "UNKNOWN_RESULT_SCHEMA"))
            # an unknown code beside otherwise valid success evidence: the success row with another code, the code of another stage's success, and the wildcard text
            for exit_code, label in sorted(rows[stage]):
                for other in ("ANY_CODE", "*", label + "_X", None):
                    with self.subTest(stage=stage, success=label, other=other):
                        verdict = a.adjudicate_stage_result(stage, self.result(schema=a.COMMAND_RESULT_SCHEMA, exit_code=exit_code, code=other))
                        self.assertEqual((verdict.kind, verdict.reason), ("HARD_STOP", "UNKNOWN_RESULT_SCHEMA"))
            for label, bad in (("exit 6", self.result(schema=a.COMMAND_RESULT_SCHEMA, exit_code=6)), ("exit -1", self.result(schema=a.COMMAND_RESULT_SCHEMA, exit_code=-1)),
                               ("v2", self.result(schema="modops.autopilot-command.v2")), ("other schema", self.result()), ("bool exit", self.result(schema=a.COMMAND_RESULT_SCHEMA, exit_code=False)),
                               ("extra key", dict(self.result(schema=a.COMMAND_RESULT_SCHEMA), extra=1))):
                verdict = a.adjudicate_stage_result(stage, bad)
                self.assertEqual((verdict.kind, verdict.reason), ("HARD_STOP", "UNKNOWN_RESULT_SCHEMA"), (stage, label))
        # no stage outside the registered ones has a table entry
        self.assertEqual(a.adjudicate_stage_result("localize", self.result(schema=a.COMMAND_RESULT_SCHEMA)).reason, "UNKNOWN_RESULT_SCHEMA")

    def test_the_stage_diagnostics_cover_every_code_the_commands_can_add(self):
        """Review S0-3 H3: COMMAND_STAGE_DIAGNOSTICS is the closed output of tools/modops.py. A static scan of each command (the report().add calls of its function and of the module
        functions it calls, the open-gap strings of the plan and of the install receipt, the gap codes of the automated catalogue and the PASS results of the acquirer) must find no
        info or warn code that is not listed for its stage; a new code is a reviewed change of the table."""
        tree = ast.parse((ROOT / "tools" / "modops.py").read_text(encoding="utf-8"))
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        consts = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                  and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}
        code = re.compile(r"[A-Z][A-Z0-9_]{3,}")

        def literal(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            return consts.get(node.id) if isinstance(node, ast.Name) else None

        def scan(fn, seen, found):
            if fn.name in seen:
                return
            seen.add(fn.name)
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                if (isinstance(f, ast.Attribute) and f.attr == "add" and node.args and ast.unparse(f.value) in ("report()", "rep") and literal(node.args[0]) is not None):
                    escalated = any(kw.arg == "escalate" and not (isinstance(kw.value, ast.Constant) and kw.value.value is None) for kw in node.keywords)
                    severity = literal(node.args[1]) if len(node.args) > 1 else "info"
                    for kw in node.keywords:
                        if kw.arg == "severity":
                            severity = literal(kw.value)
                    if severity in ("info", "warn") and not escalated:
                        found.add(literal(node.args[0]))
                name = f.id if isinstance(f, ast.Name) else None
                if name in funcs:
                    scan(funcs[name], seen, found)

        def gap_codes(fn):
            """The leading CODE of every string that function puts in its `gaps` list: the list literal, gaps[i] = ..., gaps.append(...) and gaps.insert(i, ...)."""
            out = set()

            def lead(node):
                if isinstance(node, ast.BinOp):
                    return lead(node.left)
                text = node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else (
                    node.values[0].value if isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant) else None)
                if isinstance(node, ast.Tuple):
                    return lead(node.elts[0]) if node.elts else None
                m = re.match(r"([A-Z][A-Z0-9_]{3,}): ", text or "")
                return m.group(1) if m else None
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign) and any((isinstance(t, ast.Name) and t.id == "gaps") or (isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == "gaps") for t in n.targets):
                    for v in (n.value.elts if isinstance(n.value, ast.List) else [n.value]):
                        out.add(lead(v))
                elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "gaps" and n.args:
                    if n.func.attr in ("append", "insert"):
                        out.add(lead(n.args[-1]))
            out.discard(None)
            return out

        found = {}
        for command, stages in (("cmd_hardware", ("hardware",)), ("cmd_plan_new_modlist", ("plan",)), ("cmd_acquire_new_modlist", ("acquire",)),
                                ("cmd_install_new_modlist", ("install", "install-probe")), ("cmd_audit_new_trial", ("audit",))):
            codes = set()
            scan(funcs[command], set(), codes)
            for stage in stages:
                found.setdefault(stage, set()).update(codes)
        # S6a moved the plan document (its open-gap list and the codes it builds) out of plan_new_modlist into _plan_document so the legacy
        # planner and the sealed projection (project_selected_plan) share it: both functions together are the planner's scope.
        planner_scope = (funcs["plan_new_modlist"], funcs["_plan_document"])
        found["plan"] |= {c for fn in planner_scope for c in gap_codes(fn)} - {"PLAN_BLOCKED"}
        found["plan"] |= {n.value for fn in planner_scope for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str) and code.fullmatch(n.value)
                          and n.value in ("CATALOGUE_AUTOMATED_POLICY", "QUALITY_UNASSESSED", "RUNTIME_HEADER_CHECKED_ONLY", "RESOURCES_CONTENT_BYTES", "DEPENDENCIES_AUTHOR_DECLARED",
                                          "DEPENDENCIES_MASTERS_ONLY", "ROUTE_OWNER_SUPPLIED", "SOURCE_UNVERIFIED", "LOD_GRASS_UNMODELLED")}
        synth = ast.parse((ROOT / "tools" / "autonomy_synth.py").read_text(encoding="utf-8"))
        for n in ast.walk(synth):   # the catalogue's gap codes: the set literal assigned to `gaps`, gaps.add("X") and gaps.update(("A", "B"))
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "gaps" and isinstance(n.value, ast.Set):
                found["plan"] |= {e.value for e in n.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "gaps" and n.func.attr in ("add", "update"):
                found["plan"] |= {e.value for arg in n.args for e in ast.walk(arg) if isinstance(e, ast.Constant) and isinstance(e.value, str) and code.fullmatch(e.value)}
        found["install"] |= gap_codes(funcs["ni_gaps"])
        found["install-probe"] |= gap_codes(funcs["ni_gaps"])
        acquirer = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_Acquirer")
        for node in ast.walk(acquirer):
            if isinstance(node, ast.Dict):
                row = {k.value: v.value for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)}
                if row.get("status") == "PASS" and isinstance(row.get("code"), str):
                    found["acquire"].add(row["code"])
        for method in (m for m in acquirer.body if isinstance(m, ast.FunctionDef)):   # the warnings of the local-archive check are added by methods of the acquirer
            scan(method, set(), found["acquire"])
        notes_class = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_AuditNotes")
        for method in (m for m in notes_class.body if isinstance(m, ast.FunctionDef)):   # review S0-6 L4: the findings of the audit's notes are added by methods of _AuditNotes (close adds the truncation warning)
            scan(method, set(), found["audit"])
        for stage, expected in (("plan", {"PLAN_SELECTED", "CATALOGUE_AUTOMATED_POLICY", "ACQUISITION_NOT_AUTHORIZED", "TARGET_NAME_COLLISION", "LOD_GRASS_UNMODELLED", "SOURCE_UNVERIFIED"}),
                                ("acquire", {"ACQUIRED", "ACQUIRE_LOCAL_AVAILABLE", "ACQUIRE_WOULD_FETCH", "ACQUIRE_STALE_PARTIAL", "LOCAL_OVERSIZE", "LOCAL_HASH_MISMATCH"}),
                                ("install", {"INSTALL_COMPLETE", "INSTALL_ALREADY_COMPLETE", "INSTALL_WORK_LEFT", "SKSE_NOT_PROVEN", "PROFILE_INI_NOT_SEEDED", "RUNTIME_NOT_QUALIFIED"}),
                                ("audit", {"AUDIT_JOURNAL_TORN", "AUDIT_FACTS_DIFFER", "AUDIT_FINDINGS_TRUNCATED"})):
            self.assertLessEqual(expected, found[stage], "the scan must find the codes it is meant to guard (stage %s)" % stage)
        refused = {"install": {"INSTALL_CHECK_ONLY", "INSTALL_RECOVERY_PENDING"}, "install-probe": {"INSTALL_CHECK_ONLY", "INSTALL_RECOVERY_PENDING"}, "acquire": {"ACQUIRE_CHECK_ONLY"}}
        for stage, codes in found.items():
            with self.subTest(stage=stage):
                self.assertEqual(codes - a.COMMAND_STAGE_DIAGNOSTICS[stage] - refused.get(stage, set()), set(), "a code the command can add is not an explicit diagnostic of its stage")
                self.assertFalse(refused.get(stage, set()) & a.COMMAND_STAGE_DIAGNOSTICS[stage], "a code autopilot_outcome refuses on its own is not a diagnostic")
        self.assertEqual(set(found), set(a.COMMAND_STAGES))
        self.assertTrue(all(isinstance(v, frozenset) for v in a.COMMAND_STAGE_DIAGNOSTICS.values()))
        self.assertEqual(a.COMMAND_STAGE_DIAGNOSTICS["hardware"], frozenset())

    def test_the_row_contracts_are_the_closed_vocabulary_of_the_commands(self):
        """Review S0-4 K3: COMMAND_ROW_CAUSAL names, for every listed row, the causal codes (error findings, escalations, human actions) a report in that row may carry; the other
        codes of a report must be listed diagnostics of the stage. The audit's human vocabulary and the acquirer's deferrals are scanned from the sources, so a new code of a command is
        a reviewed change of the table and never an implicit pass."""
        self.assertEqual(set(a.COMMAND_ROW_CAUSAL), {(stage, label) for stage, rows in a.COMMAND_STAGE_ROWS.items() for _, label in rows})
        for key in (("hardware", "HARDWARE_COMPLETE"), ("plan", "PLAN_SELECTED"), ("acquire", "ACQUIRED"), ("install", "INSTALL_COMPLETE"), ("install", "INSTALL_ALREADY_COMPLETE"),
                    ("install-probe", "INSTALL_ALREADY_COMPLETE"), ("audit", "AUDIT_COMPLETE")):
            self.assertEqual(a.COMMAND_ROW_CAUSAL[key], frozenset(), key)   # a success report has no causal code by construction
        for key, code in ((("acquire", "TOOLS_RUNNING"), "TOOLS_RUNNING"), (("install", "TOOLS_RUNNING"), "TOOLS_RUNNING"), (("install", "INSTALL_PLAN_STALE"), "INSTALL_PLAN_STALE"),
                          (("install", "INSTALL_TARGET_CHANGED"), "INSTALL_TARGET_CHANGED")):
            self.assertEqual(a.COMMAND_ROW_CAUSAL[key], frozenset({code}), key)
        self.assertIsNone(a.COMMAND_ROW_CAUSAL[("install", "ROLLBACK_FAILED")])   # the stronger outcome: nothing here may downgrade it
        self.assertEqual([key for key, causal in a.COMMAND_ROW_CAUSAL.items() if causal is None], [("install", "ROLLBACK_FAILED")])
        # the audit row is the audit's human-action vocabulary; review S0-5 L3 replaced the earlier "every AUDIT_ literal of the sources" equality (which listed failure-only codes) by the
        # producer scan of test_the_audit_human_codes_are_exactly_the_human_action_producers_of_the_audit
        self.assertEqual(a.COMMAND_ROW_CAUSAL[("audit", "AUDIT_NEEDS_HUMAN")], a.AUDIT_HUMAN_CODES)
        # the acquirer's deferrals: every _AcqStop that ends DEFER, plus the one whose status is copied from an earlier refusal of the same provider
        defer, dynamic = set(), {}
        for node in ast.walk(ast.parse((ROOT / "tools" / "modops.py").read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_AcqStop" and len(node.args) > 3:
                self.assertTrue(isinstance(node.args[1], ast.Constant) or ast.unparse(node.args[1]) == "code", ast.unparse(node))
                status = node.args[3]
                if isinstance(status, ast.Constant):
                    if status.value == "DEFER":
                        defer.add(node.args[1].value)
                else:
                    dynamic[ast.unparse(status)] = ast.unparse(node.args[1])
        self.assertEqual(defer, {"ACQUIRE_DEADLINE", "ACQUIRE_DNS", "ACQUIRE_HTTP", "ACQUIRE_NETWORK", "ACQUIRE_RATE_LIMITED", "ACQUIRE_TRUNCATED"})
        self.assertEqual(dynamic, {"'DEFER' if code == 'ACQUIRE_TRUNCATED' else 'FAIL'": "code", "earlier.status": "'ACQUIRE_PROVIDER_HALTED'"})
        self.assertEqual(a.COMMAND_ROW_CAUSAL[("install", "STAGE_DEFER")], frozenset(defer))
        self.assertEqual(a.COMMAND_ROW_CAUSAL[("acquire", "STAGE_DEFER")], frozenset(defer) | {"ACQUIRE_PROVIDER_HALTED"})

    def test_the_audit_human_codes_are_exactly_the_human_action_producers_of_the_audit(self):
        """Review S0-5 L3: AUDIT_HUMAN_CODES is the set of codes the audit command emits as human actions (a `.human(code, ...)` call on its paths, or a ModopsError / ni_fail raised with
        the status NEEDS_HUMAN), read from tools/modops.py and tools/container_layer.py. The scan fails in both directions: a producer that emits a human code the table does not list,
        and a listed code that no producer emits. The audit's failure-only codes (status FAIL) and diagnostic-only codes are not human actions and are not listed."""
        sources = {name: (ROOT / "tools" / name).read_text(encoding="utf-8") for name in ("modops.py", "container_layer.py")}
        producers, dynamic = audit_human_producers(sources)
        missing, ghost = audit_human_mismatch(producers, a.AUDIT_HUMAN_CODES)
        self.assertEqual(missing, set(), "a producer on the audit's paths emits a human code that AUDIT_HUMAN_CODES does not list")
        self.assertEqual(ghost, set(), "AUDIT_HUMAN_CODES lists a code that no human-action producer of the audit emits")
        # the scan finds what it is meant to find: the seven incomplete classes, a loose-layer and a meta decision, the container notes and the automated-review gate
        self.assertLessEqual(set(modops.AUDIT_LAUNCH_PASSABLE), producers)
        self.assertLessEqual({"AUDIT_LOOSE_DIFFERS", "AUDIT_META_REWRITTEN", "AUDIT_OVERWRITE_ACTIVE", "AUDIT_MO2_PATHS_CUSTOM", "AUDIT_PROFILE_UNMANAGED", "AUDIT_PROFILE_UNKNOWN_ENTRY",
                              "AUDIT_CONTAINER_DIFFERS", "AUDIT_CONTAINER_UNSUPPORTED", "AUTONOMY_DISABLED", "AUTONOMY_POLICY_MISMATCH"}, producers)
        # and none of the failure-only or diagnostic-only codes: the integrity and input refusals of the audit make the report FAIL, never NEEDS_HUMAN
        for code in ("AUDIT_STATE_INVALID", "AUDIT_ATTEMPT_UNRESOLVED", "AUDIT_ASSET_ADDED", "AUDIT_ASSET_MISSING", "AUDIT_MISSING_MASTER", "AUDIT_RECEIPT_INVALID", "AUDIT_PLAN_MISMATCH",
                     "AUDIT_FINDINGS_TRUNCATED", "AUDIT_JOURNAL_TORN"):
            with self.subTest(code=code):
                self.assertNotIn(code, producers)
                self.assertNotIn(code, a.AUDIT_HUMAN_CODES)
        # the producers that name their code at run time are known by construction; a new one must be reviewed
        self.assertEqual(dynamic, {"record_error", "close", "audit_run", "audit_profile"})
        text = sources["modops.py"]
        for plumbing in (r'if exc\.status == "NEEDS_HUMAN":\s+self\.human\(exc\.code', r'report\(\)\.human\(code, f"\{n\} case\(s\); first: \{self\.first\[code\]\}"\)',
                         r'for code, subject, detail in layer\["notes"\]:\s+notes\.human\(code, subject or "container layer", detail\)',
                         r'def human\(code, detail\):\s+decisions\.append\(code\)\s+notes\.human\(code, subject, detail\)'):
            self.assertIsNotNone(re.search(plumbing, text), plumbing)
        # every AUDIT_ human or NEEDS_HUMAN literal of the whole sources is one the scan reached from the audit command (nothing is produced off the traced paths)
        wide = set()
        for body in sources.values():
            for node in ast.walk(ast.parse(body)):
                if isinstance(node, ast.Call):
                    f = node.func
                    name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                    if name == "human" and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        wide.add(node.args[0].value)
                    elif name in ("ModopsError", "ni_fail") and node.args and isinstance(node.args[0], ast.Constant) and (
                            (len(node.args) > 2 and isinstance(node.args[2], ast.Constant) and node.args[2].value == "NEEDS_HUMAN")
                            or any(kw.arg == "status" and isinstance(kw.value, ast.Constant) and kw.value.value == "NEEDS_HUMAN" for kw in node.keywords)):
                        wide.add(node.args[0].value)
        container_notes = {c for c in producers if c.startswith("AUDIT_CONTAINER_") and c not in wide}   # reached through the container layer's notes, not through a literal call
        self.assertEqual({c for c in wide if c.startswith("AUDIT_")}, {c for c in producers if c.startswith("AUDIT_")} - container_notes)
        # the comparison fails in both directions
        self.assertEqual(audit_human_mismatch(producers | {"AUDIT_BRAND_NEW_HUMAN"}, a.AUDIT_HUMAN_CODES), ({"AUDIT_BRAND_NEW_HUMAN"}, set()))
        self.assertEqual(audit_human_mismatch(producers, a.AUDIT_HUMAN_CODES | {"AUDIT_GHOST"}), (set(), {"AUDIT_GHOST"}))
        self.assertEqual(audit_human_mismatch(producers - {"AUDIT_LOOSE_DIFFERS"}, a.AUDIT_HUMAN_CODES), (set(), {"AUDIT_LOOSE_DIFFERS"}))

    def test_the_producer_scan_reads_human_calls_and_needs_human_raises_and_nothing_else(self):
        """Review S0-5 L3: the scan itself, on a synthetic source: it follows the calls of the audit command, takes `.human(literal)` and a NEEDS_HUMAN raise, and ignores a FAIL or DEFER
        raise, a warning finding and a function off the path."""
        text = textwrap.dedent('''
            def cmd_audit_new_trial(args):
                helper()
                notes = _Notes()
                notes.human("AUDIT_A_HUMAN", "s", "d")
                ni_fail("AUDIT_B_FAILS", "m")
                ni_fail("AUDIT_C_NEEDS", "m", "NEEDS_HUMAN")
                raise ModopsError("AUDIT_D_NEEDS", "m", status="NEEDS_HUMAN")
                raise ModopsError("AUDIT_E_DEFERS", "m", "DEFER")
                report().add("AUDIT_F_WARN", "warn", "s", "d")
            def helper():
                report().human("AUDIT_G_VIA_HELPER", "text")
            class _Notes:
                def human(self, code, subject, detail):
                    report().human(code, "x")
            def unrelated():
                report().human("AUDIT_H_OFF_THE_PATH", "text")
        ''')
        notes_source = "NOTE_X = 'AUDIT_CONTAINER_X'\nNOTE_Y = 'NOT_AN_AUDIT_CODE'\ndef _notes():\n    return [NOTE_X, NOTE_Y]\n"
        codes, dynamic = audit_human_producers({"modops.py": text, "container_layer.py": notes_source})
        self.assertEqual(codes, {"AUDIT_A_HUMAN", "AUDIT_C_NEEDS", "AUDIT_D_NEEDS", "AUDIT_G_VIA_HELPER", "AUDIT_CONTAINER_X"})
        self.assertEqual(dynamic, {"human"})
        with self.assertRaises(AssertionError):   # a NEEDS_HUMAN raise whose code is not a literal cannot be read: the scan refuses it instead of ignoring it
            audit_human_producers({"modops.py": "def cmd_audit_new_trial(args):\n    ni_fail(code, 'm', 'NEEDS_HUMAN')\n"})

    def test_command_report_problem_names_the_codes_outside_the_contract_of_the_row(self):
        """Review S0-4 K3: the adapter's one check. () within the contract, the sorted offending codes outside it, None where no contract applies."""
        problem = a.command_report_problem
        # within the contract: the causal codes of the row, any listed diagnostic of the stage beside them
        self.assertEqual(problem("acquire", "STAGE_DEFER", {"ACQUIRE_NETWORK"}, ["ACQUIRE_NETWORK"]), ())
        self.assertEqual(problem("acquire", "STAGE_DEFER", {"ACQUIRE_NETWORK", "ACQUIRE_DNS"}, ["ACQUIRE_NETWORK", "ACQUIRE_DNS", "ACQUIRE_STALE_PARTIAL"]), ())
        self.assertEqual(problem("acquire", "TOOLS_RUNNING", {"TOOLS_RUNNING"}, ["TOOLS_RUNNING", "LOCAL_OVERSIZE"]), ())
        self.assertEqual(problem("install", "INSTALL_PLAN_STALE", {"INSTALL_PLAN_STALE"}, ["INSTALL_PLAN_STALE", "INSTALL_ID"]), ())
        self.assertEqual(problem("audit", "AUDIT_NEEDS_HUMAN", {"AUDIT_LOOSE_DIFFERS"}, ["AUDIT_LOOSE_DIFFERS", "AUDIT_JOURNAL_TORN"]), ())
        self.assertEqual(problem("plan", "PLAN_SELECTED", set(), ["PLAN_SELECTED", "ACQUISITION_NOT_AUTHORIZED"]), ())
        # outside it: an unknown code, causal or not, beside any row
        self.assertEqual(problem("acquire", "TOOLS_RUNNING", {"TOOLS_RUNNING"}, ["TOOLS_RUNNING", "BRAND_NEW"]), ("BRAND_NEW",))
        self.assertEqual(problem("acquire", "STAGE_DEFER", {"BRAND_NEW_DEFER", "ACQUIRE_NETWORK"}, ["ACQUIRE_NETWORK", "BRAND_NEW_DEFER"]), ("BRAND_NEW_DEFER",))
        self.assertEqual(problem("install", "STAGE_DEFER", {"ACQUIRE_PROVIDER_HALTED"}, ["ACQUIRE_PROVIDER_HALTED"]), ("ACQUIRE_PROVIDER_HALTED",))
        self.assertEqual(problem("audit", "AUDIT_NEEDS_HUMAN", {"AUDIT_BRAND_NEW"}, ["AUDIT_BRAND_NEW"]), ("AUDIT_BRAND_NEW",))
        self.assertEqual(problem("audit", "AUDIT_NEEDS_HUMAN", {"AUDIT_LOOSE_DIFFERS"}, ["AUDIT_LOOSE_DIFFERS", "ACQUIRED"]), ("ACQUIRED",))
        # a failure-only code of the audit is no human action (review S0-5 L3)
        self.assertEqual(problem("audit", "AUDIT_NEEDS_HUMAN", {"AUDIT_STATE_INVALID"}, ["AUDIT_STATE_INVALID"]), ("AUDIT_STATE_INVALID",))
        self.assertEqual(problem("audit", "AUDIT_NEEDS_HUMAN", {"AUDIT_LOOSE_DIFFERS", "AUDIT_ATTEMPT_UNRESOLVED"}, ["AUDIT_LOOSE_DIFFERS", "AUDIT_ATTEMPT_UNRESOLVED"]), ("AUDIT_ATTEMPT_UNRESOLVED",))
        # a diagnostic never stands for the cause of a row, and a success carries no cause at all
        self.assertEqual(problem("acquire", "STAGE_DEFER", {"ACQUIRE_STALE_PARTIAL"}, ["ACQUIRE_STALE_PARTIAL"]), ("ACQUIRE_STALE_PARTIAL",))
        self.assertEqual(problem("acquire", "TOOLS_RUNNING", {"TOOLS_RUNNING", "ACQUIRE_NETWORK"}, ["TOOLS_RUNNING", "ACQUIRE_NETWORK"]), ("ACQUIRE_NETWORK",))
        self.assertEqual(problem("install", "INSTALL_PLAN_STALE", {"INSTALL_TARGET_CHANGED"}, ["INSTALL_TARGET_CHANGED"]), ("INSTALL_TARGET_CHANGED",))
        self.assertEqual(problem("hardware", "HARDWARE_COMPLETE", {"PLAN_SELECTED"}, ["PLAN_SELECTED"]), ("PLAN_SELECTED",))
        self.assertEqual(problem("plan", "PLAN_SELECTED", {"TARGET_NOT_INSPECTED"}, ["PLAN_SELECTED", "TARGET_NOT_INSPECTED"]), ("TARGET_NOT_INSPECTED",))
        # no contract: no row, a row of another stage, and the rollback failure (it keeps precedence)
        self.assertIsNone(problem("acquire", None, {"BRAND_NEW"}, ["BRAND_NEW"]))
        self.assertIsNone(problem("plan", "STAGE_DEFER", {"BRAND_NEW"}, ["BRAND_NEW"]))
        self.assertIsNone(problem("localize", "PLAN_SELECTED", set(), ["BRAND_NEW"]))
        self.assertIsNone(problem("install", "ROLLBACK_FAILED", {"BRAND_NEW"}, ["BRAND_NEW"]))

    def test_autopilot_outcome_derives_the_row_from_the_report(self):
        """Review S0-2 E7: autopilot_outcome's `_command_row` is what it hands the registry; every label it can return is registered for its stage, and a success without its
        required evidence is no row."""
        ap = modops.toolkit_sibling("autopilot")
        cases = [
            ("hardware", 0, "PASS", set(), []), ("plan", 0, "PASS", set(), ["PLAN_SELECTED"]), ("plan", 0, "PASS", set(), ["CATALOGUE_AUTOMATED_POLICY", "PLAN_SELECTED", "GAP"]),
            ("acquire", 0, "PASS", set(), ["ACQUIRED"]), ("acquire", 4, "DEFER", {"X"}, []), ("acquire", 1, "FAIL", {"TOOLS_RUNNING"}, []),
            ("install", 0, "PASS", set(), ["INSTALL_COMPLETE"]), ("install", 0, "PASS", set(), ["INSTALL_ALREADY_COMPLETE"]), ("install", 0, "PASS", set(), ["INSTALL_COMPLETE", "INSTALL_ALREADY_COMPLETE"]),
            ("install", 4, "DEFER", set(), []), ("install", 1, "FAIL", {"TOOLS_RUNNING"}, []), ("install", 1, "FAIL", {"INSTALL_PLAN_STALE"}, []), ("install", 1, "FAIL", {"INSTALL_TARGET_CHANGED"}, []),
            ("install", 5, "ROLLBACK_FAILED", {"INSTALL_ROLLBACK_FAILED"}, []), ("install-probe", 0, "SKIPPED", set(), ["INSTALL_ALREADY_COMPLETE"]),
            ("audit", 0, "PASS", set(), []), ("audit", 3, "NEEDS_HUMAN", {"AUDIT_X"}, []),
        ]
        for stage, exit_code, status, causal, codes in cases:
            label = ap._command_row(stage, exit_code, status, causal, codes)
            with self.subTest(stage=stage, exit=exit_code, status=status, causal=sorted(causal), codes=codes):
                self.assertIsNotNone(label)
                self.assertIn((exit_code, label), a.COMMAND_STAGE_ROWS[stage])
        # a success without the evidence it requires, and every unlisted combination, is no row
        for stage, exit_code, status, causal, codes in [
                ("plan", 0, "PASS", set(), []), ("plan", 0, "PASS", set(), ["ACQUIRED"]), ("acquire", 0, "PASS", set(), ["PLAN_SELECTED"]), ("install", 0, "PASS", set(), []),
                ("install", 0, "PASS", set(), ["INSTALL_CHECK_ONLY"]), ("install-probe", 0, "PASS", set(), ["INSTALL_ALREADY_COMPLETE"]), ("install-probe", 0, "SKIPPED", set(), []),
                ("hardware", 3, "NEEDS_HUMAN", set(), []), ("plan", 4, "DEFER", set(), []), ("audit", 1, "FAIL", {"X"}, []), ("acquire", 1, "FAIL", {"OTHER"}, []),
                ("acquire", 1, "FAIL", {"TOOLS_RUNNING", "OTHER"}, []), ("install", 1, "FAIL", {"INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"}, []), ("install", 5, "FAIL", set(), []),
                ("acquire", 5, "ROLLBACK_FAILED", set(), []), ("audit", 4, "DEFER", set(), []), ("audit", 0, "SKIPPED", set(), []), ("localize", 0, "PASS", set(), [])]:
            with self.subTest(unlisted=(stage, exit_code, status, sorted(causal), codes)):
                self.assertIsNone(ap._command_row(stage, exit_code, status, causal, codes))
        # nothing the function can return is outside the registry
        for stage in a.COMMAND_STAGES:
            for exit_code in range(6):
                for status in ("PASS", "FAIL", "DEFER", "NEEDS_HUMAN", "SKIPPED", "ROLLBACK_FAILED"):
                    for causal in (set(), {"TOOLS_RUNNING"}, {"INSTALL_PLAN_STALE"}, {"INSTALL_TARGET_CHANGED"}, {"OTHER"}):
                        for codes in ([], ["PLAN_SELECTED"], ["ACQUIRED"], ["INSTALL_COMPLETE"], ["INSTALL_ALREADY_COMPLETE"], ["INSTALL_COMPLETE", "INSTALL_ALREADY_COMPLETE"]):
                            label = ap._command_row(stage, exit_code, status, causal, codes)
                            if label is not None:
                                self.assertIn((exit_code, label), a.COMMAND_STAGE_ROWS[stage], (stage, exit_code, status, causal, codes))


# ---------------------------------------------------------------- AUTO-S0 exact tests: Stop ownership
def csharp_constant(name):
    text = CORE.read_text(encoding="utf-8")
    match = re.search(r"\b" + re.escape(name) + r' = "([^"\n]*)"', text)
    return match.group(1) if match else None


def csharp_number(name, path=CORE):
    match = re.search(r"\b" + re.escape(name) + r" = ([0-9]+)[;,]", path.read_text(encoding="utf-8"))
    return int(match.group(1)) if match else None


def shipped_files():
    """Every text file of the shipped trees (tools, scripts, config, docs, tests); build output, caches and the checkout metadata are skipped."""
    skipped = {".git", "__pycache__", "bin", "obj", "node_modules"}
    for top in ("tools", "scripts", "config", "docs", "tests"):
        for folder, names, files in os.walk(ROOT / top):
            names[:] = [n for n in names if n not in skipped]
            for name in files:
                if name.lower().endswith((".py", ".cs", ".ps1", ".psm1", ".md", ".json", ".txt", ".yml", ".yaml", ".toml", ".html", ".csv")):
                    yield Path(folder) / name


class StopOwnershipTests(unittest.TestCase):
    def evidence(self):
        """The decision-11 digest of these tests: the digest of words of their own (the shipped code holds the owner's digest only)."""
        return mock.patch.object(a, "DECISION_11_QUOTE_SHA256", sha(SYNTHETIC_WORDS.encode("utf-8")))

    def test_stop_cannot_clear_owner_origin_request(self):
        self.assertEqual(a.STOP_ORIGINS, ("owner",), "review S0-2 E1: the owner is the only origin of a Stop until a reviewed controller-action route exists")
        with self.evidence():
            for origins in ([], (), ["owner"], ["owner", "owner"], ["controller_abort_a"], ["controller_abort_a", "owner"], ["owner", "controller_abort_a"], ["unknown"], [None],
                            ["controller_abort_a", "x"], None, "owner", "controller_abort_a", 0):
                with self.subTest(origins=repr(origins)):
                    self.assertEqual(a.stop_clear_decision(origins, SYNTHETIC_WORDS), (False, "OWNER_ORIGIN_STOP"), "no evidence, not even the decision-11 words, clears an owner-origin Stop")
                    self.assertEqual(a.stop_clear_decision(origins, "the owner's fresh word in chat"), (False, "OWNER_ORIGIN_STOP"))

    def test_the_controller_never_clears_a_stop(self):
        """Review S0-2 E1: no origin, no evidence and no word clears a Stop on the controller's say-so; the launcher half is RouteStopOwnership (tools/Launcher/tests/CoreTests.cs)."""
        with self.evidence():
            for origins in (["controller_abort_a"], ("controller_abort_a",), ["owner"], [], None):
                for evidence in (SYNTHETIC_WORDS, SYNTHETIC_WORDS + " \r\n", None, "", "Yes, clear the stop entry.", SYNTHETIC_WORDS[:-1], 7, b"x"):
                    with self.subTest(origins=repr(origins), evidence=repr(evidence)):
                        self.assertEqual(a.stop_clear_decision(origins, evidence), (False, "OWNER_ORIGIN_STOP"))
        self.assertEqual(a.DECISION_11_ID, "OWNER-DECISION-11")
        self.assertEqual(a.DECISION_11_QUOTE_SHA256, DECISION_11_QUOTE_SHA256)
        self.assertFalse(hasattr(a, "DECISION_11_QUOTE"), "review S0-1 D10: the verbatim words are not in the shipped code")
        self.assertEqual(a.stop_clear_decision(["controller_abort_a"], SYNTHETIC_WORDS), (False, "OWNER_ORIGIN_STOP"))

    def test_the_owner_words_are_not_in_any_shipped_file(self):
        """D10, mechanically and without the words: no 15-character window of any shipped text (nor of its \\uXXXX-decoded form) hashes to the decision-11 digest."""
        escape = re.compile(r"\\u([0-9a-fA-F]{4})")
        seen = 0
        for path in shipped_files():
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            seen += 1
            for view in (text, escape.sub(lambda m: chr(int(m.group(1), 16)), text)):
                for start in range(len(view) - 14):
                    if "\u4e00" <= view[start] <= "\u9fff":
                        self.assertNotEqual(sha(view[start:start + 15].encode("utf-8", errors="replace")), DECISION_11_QUOTE_SHA256, str(path))
        self.assertGreater(seen, 100)

    def test_the_launcher_copy_of_the_stop_rule_equals_the_python_one(self):
        """DelegatedRoute.cs repeats the origin, the decision id and the digest of the words (never the words); this pins the two copies to each other."""
        self.assertEqual(csharp_constant("Decision11QuoteSha256"), a.DECISION_11_QUOTE_SHA256)
        self.assertIsNone(csharp_constant("Decision11Quote"), "no verbatim words in the launcher source")
        self.assertEqual(csharp_constant("Decision11Id"), a.DECISION_11_ID)
        self.assertEqual((csharp_constant("OriginOwner"),), a.STOP_ORIGINS)
        self.assertEqual(csharp_constant("PressSchema"), "modops.stop-press.v3")
        self.assertEqual(csharp_constant("PressSchemaV2"), "modops.stop-press.v2")
        # review S0-2 E1: no controller origin and no attestation exist in any launcher source, so no file can claim one
        for path in sorted((ROOT / "tools" / "Launcher").glob("*.cs")):
            source = path.read_text(encoding="utf-8")
            for gone in ("WriteAbortAttestation", "WriteAbortDeclaration", "ReadAttestation", "TryReadAttestations", "OriginControllerAbort", "controller_abort_a", "AbortSchema",
                         "AbortWindowSeconds", "ControllerAbortsFolder", "controller-abort", "StopClearRefusal", "AbortInfo"):
                self.assertNotIn(gone, source, path.name + " " + gone)
        source = CORE.read_text(encoding="utf-8")
        reader = source[source.index("public static bool TryStopOrigins"):]
        reader = reader[:reader.index("catch (Exception) { origins")]
        self.assertNotIn("Folder(", reader, "the origin reader looks at the press records only")
        self.assertNotIn("OriginControllerAbort", reader)
        clear = source[source.index("public static string ClearStopAction"):]
        clear = clear[:clear.index("// resume writes no file")]
        self.assertTrue(clear.rstrip().endswith('return "REFUSED:OWNER_ORIGIN_STOP";\n        }'), "ClearStopAction ends in the refusal")
        for forbidden in ("ClearStop(", "File.Delete", "Directory.Delete", "c.Intent", "c.Outcome", "BoundPresses"):
            self.assertNotIn(forbidden, clear, "the route's clear_stop deletes, audits and binds nothing: " + forbidden)
        # the digest is a field only so that the launcher tests can set the digest of synthetic words: nothing but its declaration assigns it in the shipped launcher sources
        assigned = [path.name for path in sorted((ROOT / "tools" / "Launcher").glob("*.cs")) for _ in re.findall(r"\bDecision11QuoteSha256\s*=(?!=)", path.read_text(encoding="utf-8"))]
        self.assertEqual(assigned, ["DelegatedRoute.cs"])


# ---------------------------------------------------------------- AUTO-S0 exact tests: the launcher and Python agree on the carried budget and the consent binding
class DriftPinTests(unittest.TestCase):
    def test_the_series_budget_items_are_the_same_in_python_and_in_the_launcher(self):
        ap = modops.toolkit_sibling("autopilot")
        run = (ROOT / "tools" / "Launcher" / "AutopilotRun.cs").read_text(encoding="utf-8")

        def array(name):
            match = re.search(r"\b" + name + r" = \{ ([^}]*) \};", run)
            return tuple(re.findall(r'"([a-z_]+)"', match.group(1))) if match else None
        self.assertEqual(array("SUMMARY_COUNTERS"), ap.SUMMARY_COUNTERS)
        self.assertEqual(array("SERIES_EXTRA"), ap.SERIES_EXTRA)
        self.assertEqual(modops.SERIES_SPENT_EXTRA, ap.SERIES_EXTRA)
        self.assertEqual(modops.SERIES_SPENT_KEYS, ap.SUMMARY_COUNTERS)
        self.assertEqual(ap.SERIES_REPORTED, ap.SERIES_EXTRA[:3])
        for name in ap.SERIES_EXTRA:
            self.assertIn("--series-spent-" + name.replace("_", "-"), run, name)
        match = re.search(r'ContinuationSchema = "([^"]+)"', run)
        self.assertEqual(match.group(1), "modops.autopilot-continuation.v2")
        self.assertEqual(re.search(r'TransferSchema = "([^"]+)"', run).group(1), "modops.autopilot-transfer.v2")

        def keys(method, argument):
            pattern = r"\b(?:static|public)\s+[^\n]*\b" + method + r"\(.*?\bKeys\(" + argument + r", ([^)]*)\)"
            match = re.search(pattern, run, re.DOTALL)
            self.assertIsNotNone(match, method)
            self.assertRegex(match.group(1), r'^"[a-z0-9_]+"(?:, "[a-z0-9_]+")*$')
            fields = re.findall(r'"([a-z0-9_]+)"', match.group(1))
            self.assertEqual(len(fields), len(set(fields)), method)
            return set(fields)
        self.assertEqual(keys("ReadBinding", "d"), {
            "schema", "target", "downloads", "series_run_id", "last_run_id", "last_trial_id",
            "last_terminal", "evidence_sha256", "spent", "ledger", "handoff_sha256"})
        self.assertEqual(keys("ReadTransfer", "d"), {
            "schema", "target", "downloads", "run_id", "series_run_id", "trial_id", "started_utc", "spent", "predecessor"})
        self.assertEqual(keys("ValidatePrior", "prior"), {
            "last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "ledger", "handoff_sha256"})
        self.assertEqual(keys("ReadLedger", "reference"), {"run_id", "series", "sha256", "index_sha256"})

    def test_the_consent_binding_literal_is_the_same_in_python_and_in_the_launcher_tests(self):
        private_only.require("tools/Launcher/tests/CoreTests.cs")
        core_tests = (ROOT / "tools" / "Launcher" / "tests" / "CoreTests.cs").read_text(encoding="utf-8")
        section = re.search(r'const string section = "([0-9a-f]{64})";', core_tests).group(1)
        python = (ROOT / "tests" / "test_modops_autonomy.py").read_text(encoding="utf-8")
        self.assertIn('section = "' + section + '"', python)
        self.assertIn('\\"revision\\":3}}}', core_tests)
        self.assertEqual(a.CONSENT_REVISION, 3)
        self.assertEqual((a.CONSENT_ROW_FIELDS, a.CONSENT_BINDING_FIELDS), (("granted", "statement_sha256", "at"), ("amendment_sha256", "revision")))
        core = (ROOT / "tools" / "Launcher" / "Core.cs").read_text(encoding="utf-8")
        self.assertIn('{ "amendment_sha256", boundAmendment }, { "revision", boundRevision > 0 ? (object)boundRevision : null }', core)



if __name__ == "__main__":
    unittest.main()
