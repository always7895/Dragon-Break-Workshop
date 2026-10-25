"""S5a-1: the shared audit launch predicate (the Autonomy amendment (e) in docs/AUTONOMY-AMENDMENT.md, owner decision S5a-OD4) and the seeded-INI launch binding
(ASTRA-9), with their PowerShell mirrors. Synthetic folders only.

Nothing here launches MO2 or the game, enables a code path, writes consent or a marker, or touches a real instance, formal save, baseline
or %APPDATA%/%LOCALAPPDATA% toolkit folder. The functions under test are pure checks; nothing calls them yet (S5a-4b wires Table A).
"""
import ast
import contextlib
import copy
import functools
import itertools
import json
import os
import re
import shutil
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import private_only
from mo2fixture import modops
import test_modops_autopilot as apt

ROOT = Path(__file__).resolve().parents[1]
ap = apt.ap
SCRIPT = ROOT / "scripts/runtime/Invoke-QaLaunch.ps1"
REAL_RUN = subprocess.run  # the trial fixtures replace subprocess.run for the length of each test; the PowerShell probes need the real one
POWERSHELL = Path(os.environ.get("WINDIR", "C:\\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
SEVEN = ("AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", "AUDIT_RECORD_ORDER_UNQUALIFIED", "AUDIT_RECORD_ORIGIN_GAPS", "AUDIT_RECORDS_NOT_ANALYSED",
         "AUDIT_CONTAINERS_NOT_PARSED", "AUDIT_CONTAINER_ORDER_UNQUALIFIED", "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED")

# The closed census of the audit: every code that audit-new-trial can emit other than as an error finding, by how it is emitted, and
# whether it may be present on a launched trial profile. A new warn, info or human code fails test_every_emitted_code_is_classified
# until it is classified here, and the table drives the gate corpus below. "human" = notes.human (a warn finding plus one human action);
# "warn" / "info" = a lone finding; "needs_human" = a raised ModopsError(..., "NEEDS_HUMAN") (a lone human action).
CODES = {
    **{code: ("human", True) for code in SEVEN},
    "AUDIT_OVERWRITE_ACTIVE": ("human", False), "AUDIT_MO2_PATHS_CUSTOM": ("human", False),
    "AUDIT_LOOSE_FILE_FOLDER_CLASH": ("human", False), "AUDIT_LOOSE_DIFFERS": ("human", False), "AUDIT_META_REWRITTEN": ("human", False),
    "AUDIT_PROFILE_UNMANAGED": ("human", False), "AUDIT_PROFILE_UNKNOWN_ENTRY": ("human", False),
    "AUDIT_CONTAINER_LIMIT": ("human", False), "AUDIT_CONTAINER_INI_UNREADABLE": ("human", False),
    "AUDIT_CONTAINER_DIFFERS": ("human", False), "AUDIT_CONTAINER_NOT_COMPARED": ("human", False),
    "AUDIT_CONTAINER_UNRESOLVED": ("human", False), "AUDIT_CONTAINER_AMBIGUOUS": ("human", False),
    "AUDIT_CONTAINER_UNSUPPORTED": ("human", False), "AUDIT_CONTAINER_NAME_CLASH": ("human", False),
    "AUDIT_FOREIGN_SUFFIX": ("warn", False), "AUDIT_OVERLAPS_TRUNCATED": ("warn", False), "AUDIT_STATE_UNKNOWN_ENTRY": ("warn", False),
    "AUDIT_JOURNAL_TORN": ("warn", False), "AUDIT_RECOVERY_UNREFERENCED": ("warn", False), "AUDIT_FACTS_DIFFER": ("warn", False),
    "AUDIT_CONTAINER_ENTRIES_TRUNCATED": ("warn", False), "AUDIT_FINDINGS_TRUNCATED": ("warn", False),
    "AUDIT_COMMIT_UNRECORDED": ("info", False), "AUDIT_ATTEMPT_ABANDONED": ("info", False),
    "AUTONOMY_DISABLED": ("needs_human", False),
}


def derive(findings, humans):
    """StageReport.status from its rows."""
    escalated = {row.get("escalate") for row in findings}
    return ("ROLLBACK_FAILED" if "ROLLBACK_FAILED" in escalated else "FAIL" if any(r["severity"] == "error" for r in findings)
            else "DEFER" if "DEFER" in escalated else "NEEDS_HUMAN" if humans else "PASS")


def finding(code, severity="warn", **extra):
    return {"code": code, "severity": severity, "subject": "subject", "detail": "detail", "rule": None, **extra}


def action(code):
    return {"code": code, "text": f"1 case(s); first: {code}"}


def build(findings=(), humans=(), *, status=None, nested=None):
    """(stage report, its exit code) as audit-new-trial writes them: the status derived from the rows, the nested audit named by it."""
    findings = [finding(f) if isinstance(f, str) else f for f in findings]
    humans = [action(h) if isinstance(h, str) else h for h in humans]
    status = status or derive(findings, humans)
    audit = {"schema": modops.AUDIT_SCHEMA, "result": status, "accepted": False, "runtime_ready": False, "authorizes_write": False,
             "statuses": {"input_integrity": "PASS", "global_conflict_analysis": "INCOMPLETE", "runtime": "NOT_QUALIFIED"}, "gaps": ["a gap"]}
    report = {"schema": "modops.stage-report.v1", "stage": "audit-new-trial", "status": status, "started": "2026-10-09T00:00:00+00:00",
              "finished": "2026-10-09T00:00:01+00:00", "inputs": {"C:\\x\\receipt.json": "0" * 64}, "outputs": {}, "findings": findings,
              "human_actions": humans, "rollback": {}, "audit": audit if nested is None else nested}
    return report, modops.EXIT_CODES.get(status, 1)


def wire(report):
    """What a reader of the report file sees: the same document through JSON."""
    return json.loads(json.dumps(report))


def report_for(code):
    kind = CODES[code][0]
    if kind == "human":
        return build([code], [code])
    if kind in ("warn", "info"):
        return build([finding(code, kind)])
    return build([], [code])


def oracle(findings, humans):
    """An independent restatement of the predicate for well-formed rows (kept apart from the code under test)."""
    passable = set(SEVEN)
    if any(f["code"] not in passable or f["severity"] != "warn" or f.get("escalate") is not None for f in findings):
        return "BLOCKED"
    if any(h["code"] not in passable for h in humans):
        return "BLOCKED"
    if not findings and not humans:
        return "LAUNCHABLE_PASS"
    if humans and {h["code"] for h in humans} == {f["code"] for f in findings}:
        return "LAUNCHABLE_INCOMPLETE"
    return "BLOCKED"


# ------------------------------------------------------------------------------------------------ the shared constant
class PassableSetTests(unittest.TestCase):
    def test_the_set_is_exactly_the_seven_names_of_amendment_item_e(self):
        amendment = modops.toolkit_sibling("autonomy").AMENDMENT_PATH  # the file the binding reads, not a copy of its name
        private_only.require(amendment)
        text = (ROOT / amendment).read_text(encoding="utf-8")
        if "- **(e) Audit incomplete analysis.**" in text:   # the 2026-10-08 wording lists the seven classes in the amendment: the set is tied to the text
            item = text[text.index("- **(e) Audit incomplete analysis.**"):text.index("- **(f) Dependency basis.**")]
            lines = [line for line in item.splitlines() if "The listed classes are exactly" in line]
            self.assertEqual(len(lines), 1)
            names = re.findall(r"`(AUDIT_[A-Z_]+)`", lines[0])
            self.assertEqual(len(names), 7)
            self.assertEqual(set(names), set(modops.AUDIT_LAUNCH_PASSABLE))
        else:
            # AUTO-S0 (2026-10-24): the reviewed r2 section words item (e) as "Audit and conflict analysis" and lists no class, so the tie to the text cannot hold. The set stays pinned
            # to SEVEN here as a tripwire. Review S0-1 D5 binds the reading instead: the seven classes are INCOMPLETE results of the plugin_records_order and archive_precedence
            # layers (test_the_seven_classes_are_incomplete_layer_results_and_a_promotion_refuses_them), and the amendment says that an incomplete layer is never PASS.
            self.assertIn("- **(e) Audit and conflict analysis.**", text)
            self.assertIn("Incomplete is never PASS and blocks promotion.", text)
            self.assertNotIn("The listed classes are exactly", text)
        self.assertEqual(len(SEVEN), 7)
        self.assertEqual(set(SEVEN), set(modops.AUDIT_LAUNCH_PASSABLE))

    def test_the_seven_classes_are_incomplete_layer_results_and_a_promotion_refuses_them(self):
        """Review S0-1 D5: the launch behaviour is unchanged (the seven classes alone still give LAUNCHABLE_INCOMPLETE, which may be launched for observation); what is bound is
        the reading. Under item (e) of the r2 amendment each class is an INCOMPLETE result of the layer it names, LAUNCHABLE_INCOMPLETE is never PASS, and a promotion entry
        refuses it. The constant pin stays as a tripwire: a class added to or dropped from AUDIT_LAUNCH_PASSABLE breaks this test until the layer table is revised."""
        autonomy = modops.toolkit_sibling("autonomy")
        self.assertEqual(set(autonomy.AUDIT_CLASS_LAYER), set(modops.AUDIT_LAUNCH_PASSABLE))
        self.assertEqual(autonomy.AUDIT_INCOMPLETE_CLASSES, frozenset(SEVEN))
        self.assertEqual(set(autonomy.AUDIT_CLASS_LAYER.values()), {"plugin_records_order", "archive_precedence"})
        for code in SEVEN:   # by the name of the class, independently of the table: a record class is the records layer, a container class the archive layer
            self.assertEqual(autonomy.AUDIT_CLASS_LAYER[code], "archive_precedence" if "CONTAINER" in code else "plugin_records_order", code)
        self.assertTrue(set(autonomy.AUDIT_CLASS_LAYER.values()) <= set(autonomy.CONFLICT_LAYERS))
        for code in SEVEN:
            with self.subTest(code=code):
                report, exit_code = build([finding(code)], [code])
                self.assertEqual(modops.audit_launch_gate(report, exit_code), ("LAUNCHABLE_INCOMPLETE", ()), "the launch gate is unchanged")
                audit = autonomy.audit_layers([code])
                self.assertEqual(audit[autonomy.AUDIT_CLASS_LAYER[code]], "INCOMPLETE")
                self.assertEqual(set(audit), {"plugin_records_order", "archive_precedence"}, "the audit states no layer that is not its own")
                layers = {**dict.fromkeys(autonomy.CONFLICT_LAYERS, "COMPLETE"), **audit}
                self.assertEqual(autonomy.layers_problem(layers), "LAYER_INCOMPLETE")
                snapshot = {"code_paths": {"local_promotion": {"configured": True, "honoured": True, "reason": "ENABLED"}}}
                decision = autonomy.entry_decision("promotion", "local_promotion", snapshot, activity=lambda: False, formal_save=lambda: "UNCHANGED", stop=lambda: False, layers=layers)
                self.assertEqual((decision.kind, decision.reason), ("HARD_STOP", "LAYER_INCOMPLETE"), "LAUNCHABLE_INCOMPLETE is never PASS: a promotion refuses it")
                # the audit alone never makes a promotion: it states two of the seven layers
                alone = autonomy.entry_decision("promotion", "local_promotion", snapshot, activity=lambda: False, formal_save=lambda: "UNCHANGED", stop=lambda: False, layers=audit)
                self.assertEqual((alone.kind, alone.reason), ("HARD_STOP", "LAYER_EVIDENCE_MISSING"))
        clean = autonomy.audit_layers([])
        self.assertEqual(clean, {"plugin_records_order": "COMPLETE", "archive_precedence": "COMPLETE"})
        self.assertEqual(autonomy.audit_layers(["AUDIT_LOOSE_DIFFERS", None, 5, ["AUDIT_RECORDS_NOT_ANALYSED"]]), clean, "only the seven classes name a layer")
        # the reading is named once in the audit document, citing item (e)
        private_only.require("docs/NEW-MODLIST-AUDIT.md")
        document = (ROOT / "docs" / "NEW-MODLIST-AUDIT.md").read_text(encoding="utf-8")
        lines = [line for line in document.splitlines() if "Amendment item (e) reading" in line]
        self.assertEqual(len(lines), 1)
        for phrase in ("`AUDIT_LAUNCH_PASSABLE`", "`INCOMPLETE`", "`plugin_records_order`", "`archive_precedence`", "`LAUNCHABLE_INCOMPLETE`", "never PASS", "promotion entry refuses it"):
            self.assertIn(phrase, lines[0])

    def test_autopilot_shares_the_very_object_and_it_is_immutable(self):
        self.assertIs(ap.AUDIT_INCOMPLETE_CODES, modops.AUDIT_LAUNCH_PASSABLE)
        self.assertIs(type(modops.AUDIT_LAUNCH_PASSABLE), frozenset)
        self.assertEqual(len(modops.AUDIT_LAUNCH_PASSABLE), 7)
        self.assertTrue(all(modops.AUDIT_GATE_CODE.fullmatch(code) for code in modops.AUDIT_LAUNCH_PASSABLE))

    def test_the_powershell_literal_list_is_the_same_set(self):
        text = SCRIPT.read_text(encoding="utf-8-sig")
        match = re.search(r"\$script:QaAuditLaunchPassable = @\(\n(.*?)\n\)\n", text, re.S)
        self.assertIsNotNone(match)
        names = re.findall(r"'([^']*)'", match.group(1))
        self.assertEqual(len(names), 7)
        self.assertEqual(set(names), set(modops.AUDIT_LAUNCH_PASSABLE))
        self.assertEqual(len(text.split("$script:QaAuditLaunchPassable =")), 2)  # assigned once

    def test_the_passable_classes_are_the_ones_the_audit_can_emit(self):
        self.assertEqual({code for code, (_, passable) in CODES.items() if passable}, set(modops.AUDIT_LAUNCH_PASSABLE))


# ------------------------------------------------------------------------------------------------ the gate (Python)
class GateTests(unittest.TestCase):
    def verdict(self, findings=(), humans=(), **kw):
        report, code = build(findings, humans, **kw)
        return modops.audit_launch_gate(report, code)

    def test_a_clean_pass_is_launchable(self):
        self.assertEqual(self.verdict(), ("LAUNCHABLE_PASS", ()))

    def test_each_of_the_seven_and_all_of_them_are_launchable_but_incomplete(self):
        for code in SEVEN:
            with self.subTest(code=code):
                self.assertEqual(self.verdict([code], [code]), ("LAUNCHABLE_INCOMPLETE", ()))
        self.assertEqual(self.verdict(list(SEVEN), list(SEVEN)), ("LAUNCHABLE_INCOMPLETE", ()))
        self.assertEqual(self.verdict([finding(c) for c in SEVEN] * 2, list(SEVEN)), ("LAUNCHABLE_INCOMPLETE", ()))  # a code listed twice is one class
        self.assertEqual(self.verdict(list(SEVEN), list(SEVEN))[1], ())

    def test_every_other_code_blocks_by_how_it_is_emitted(self):
        for code, (kind, passable) in CODES.items():
            with self.subTest(code=code, kind=kind):
                report, exit_code = report_for(code)
                expected = ("LAUNCHABLE_INCOMPLETE", ()) if passable else ("BLOCKED", (code,))
                self.assertEqual(modops.audit_launch_gate(report, exit_code), expected)

    def test_seven_plus_one_other_human_code_blocks_with_exactly_that_code(self):
        for code in (c for c, (kind, passable) in CODES.items() if kind == "human" and not passable):
            with self.subTest(code=code):
                self.assertEqual(self.verdict([*SEVEN, code], [*SEVEN, code]), ("BLOCKED", (code,)))
        self.assertEqual(self.verdict([*SEVEN, "AUDIT_X", "AUDIT_B"], [*SEVEN, "AUDIT_X", "AUDIT_B"]), ("BLOCKED", ("AUDIT_B", "AUDIT_X")))

    def test_an_info_finding_blocks_even_with_a_passable_code(self):
        self.assertEqual(self.verdict([finding("AUDIT_RECORDS_NOT_ANALYSED", "info")]), ("BLOCKED", ("AUDIT_RECORDS_NOT_ANALYSED",)))
        self.assertEqual(self.verdict([finding("AUDIT_COMMIT_UNRECORDED", "info")]), ("BLOCKED", ("AUDIT_COMMIT_UNRECORDED",)))
        report, exit_code = build([finding("AUDIT_RECORDS_NOT_ANALYSED")] + [finding("AUDIT_ATTEMPT_ABANDONED", "info")],
                                  ["AUDIT_RECORDS_NOT_ANALYSED"])
        self.assertEqual(modops.audit_launch_gate(report, exit_code), ("BLOCKED", ("AUDIT_ATTEMPT_ABANDONED",)))

    def test_an_error_finding_blocks_even_with_a_passable_code(self):
        verdict = self.verdict([finding("AUDIT_RECORDS_NOT_ANALYSED", "error")])
        self.assertEqual(verdict, ("BLOCKED", ("AUDIT_RECORDS_NOT_ANALYSED",)))

    def test_an_escalation_blocks_but_none_is_no_escalation(self):
        for escalate, status in (("DEFER", "DEFER"), ("ROLLBACK_FAILED", "ROLLBACK_FAILED")):
            with self.subTest(escalate=escalate):
                report, exit_code = build([finding("AUDIT_RECORDS_NOT_ANALYSED", escalate=escalate)])
                self.assertEqual(report["status"], status)
                self.assertEqual(modops.audit_launch_gate(report, exit_code), ("BLOCKED", ("AUDIT_RECORDS_NOT_ANALYSED",)))
        report, exit_code = build([finding("AUDIT_RECORDS_NOT_ANALYSED", escalate=None)], ["AUDIT_RECORDS_NOT_ANALYSED"])
        self.assertEqual(modops.audit_launch_gate(report, exit_code), ("LAUNCHABLE_INCOMPLETE", ()))

    def test_human_actions_and_findings_must_name_the_same_codes(self):
        mismatch = ("BLOCKED", ("HUMAN_FINDING_MISMATCH",))
        self.assertEqual(self.verdict([], ["AUDIT_RECORDS_NOT_ANALYSED"]), mismatch)
        self.assertEqual(self.verdict(["AUDIT_RECORDS_NOT_ANALYSED"], []), mismatch)  # a lone warn finding of a passable class
        self.assertEqual(self.verdict(["AUDIT_RECORDS_NOT_ANALYSED", "AUDIT_RECORD_ORIGIN_GAPS"], ["AUDIT_RECORDS_NOT_ANALYSED"]), mismatch)
        self.assertEqual(self.verdict(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORDS_NOT_ANALYSED", "AUDIT_RECORD_ORIGIN_GAPS"]), mismatch)
        self.assertEqual(self.verdict(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORD_ORIGIN_GAPS"]), mismatch)

    def test_every_status_needs_its_own_exit_and_a_real_integer(self):
        report, _ = build()
        for exit_code in (1, 3, 4, 5, -1, 2, 256, True, False, 0.0, "0", None, [0], (0,), b"0"):
            with self.subTest(exit_code=exit_code):
                self.assertEqual(modops.audit_launch_gate(report, exit_code), modops.AUDIT_GATE_STRUCTURE)
        self.assertEqual(modops.audit_launch_gate(report, 0), ("LAUNCHABLE_PASS", ()))
        report, _ = build(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORDS_NOT_ANALYSED"])
        for exit_code in (0, 1, 4, 5, True, 3.0, "3"):
            with self.subTest(exit_code=exit_code):
                self.assertEqual(modops.audit_launch_gate(report, exit_code), modops.AUDIT_GATE_STRUCTURE)
        for status, exit_code in (("FAIL", 1), ("DEFER", 4), ("ROLLBACK_FAILED", 5)):
            with self.subTest(status=status):
                self.assertEqual(modops.audit_launch_gate(build(status=status)[0], exit_code), modops.AUDIT_GATE_STRUCTURE)  # no rows give it

    def test_the_status_is_derived_again_from_the_rows(self):
        structure = modops.AUDIT_GATE_STRUCTURE
        report, _ = build(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORDS_NOT_ANALYSED"])
        for status, code in (("PASS", 0), ("FAIL", 1), ("DEFER", 4), ("ROLLBACK_FAILED", 5), ("SKIPPED", 0), ("OTHER", 3), ("", 3), (None, 3), (3, 3)):
            with self.subTest(status=status):
                value = copy.deepcopy(report)
                value["status"] = value["audit"]["result"] = status
                self.assertEqual(modops.audit_launch_gate(value, code), structure)
        clean, _ = build()
        clean["status"] = clean["audit"]["result"] = "NEEDS_HUMAN"
        self.assertEqual(modops.audit_launch_gate(clean, 3), structure)

    def test_the_nested_audit_is_bound_to_the_report(self):
        structure = modops.AUDIT_GATE_STRUCTURE
        good, code = build()
        self.assertEqual(modops.audit_launch_gate(good, code), ("LAUNCHABLE_PASS", ()))
        edits = {
            "missing": lambda r: r.pop("audit"), "none": lambda r: r.update(audit=None), "list": lambda r: r.update(audit=[]),
            "schema": lambda r: r["audit"].update(schema="modops.new-trial-audit.v2"), "schema removed": lambda r: r["audit"].pop("schema"),
            "result": lambda r: r["audit"].update(result="NEEDS_HUMAN"), "stopped": lambda r: r["audit"].update(result="STOPPED"),
            "result removed": lambda r: r["audit"].pop("result"), "result int": lambda r: r["audit"].update(result=0),
        }
        for flag in ("accepted", "runtime_ready", "authorizes_write"):
            edits[flag + " true"] = lambda r, flag=flag: r["audit"].update({flag: True})
            edits[flag + " zero"] = lambda r, flag=flag: r["audit"].update({flag: 0})
            edits[flag + " none"] = lambda r, flag=flag: r["audit"].update({flag: None})
            edits[flag + " removed"] = lambda r, flag=flag: r["audit"].pop(flag)
        for name, edit in edits.items():
            with self.subTest(edit=name):
                value = copy.deepcopy(good)
                edit(value)
                self.assertEqual(modops.audit_launch_gate(value, code), structure)

    def test_the_report_shape_is_closed(self):
        structure = modops.AUDIT_GATE_STRUCTURE
        good, code = build(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORDS_NOT_ANALYSED"])
        self.assertEqual(modops.audit_launch_gate(good, code), ("LAUNCHABLE_INCOMPLETE", ()))
        edits = {
            "extra key": lambda r: r.update(extra=1), "schema": lambda r: r.update(schema="modops.stage-report.v2"),
            "stage": lambda r: r.update(stage="audit"), "started empty": lambda r: r.update(started=""),
            "finished int": lambda r: r.update(finished=1), "inputs list": lambda r: r.update(inputs=[]),
            "outputs none": lambda r: r.update(outputs=None), "rollback str": lambda r: r.update(rollback=""),
            "findings dict": lambda r: r.update(findings={}), "findings tuple": lambda r: r.update(findings=()),
            "human_actions none": lambda r: r.update(human_actions=None),
            "finding not a dict": lambda r: r["findings"].append("x"), "finding extra key": lambda r: r["findings"][0].update(extra=1),
            "finding key removed": lambda r: r["findings"][0].pop("rule"), "finding code lower": lambda r: r["findings"][0].update(code="audit_x"),
            "finding code newline": lambda r: r["findings"][0].update(code="AUDIT_RECORDS_NOT_ANALYSED\n"),
            "finding code long": lambda r: r["findings"][0].update(code="A" * 65), "finding code empty": lambda r: r["findings"][0].update(code=""),
            "finding code int": lambda r: r["findings"][0].update(code=7), "finding severity": lambda r: r["findings"][0].update(severity="note"),
            "finding severity case": lambda r: r["findings"][0].update(severity="WARN"),
            "finding subject int": lambda r: r["findings"][0].update(subject=1), "finding detail none": lambda r: r["findings"][0].update(detail=None),
            "finding rule int": lambda r: r["findings"][0].update(rule=3), "finding escalate other": lambda r: r["findings"][0].update(escalate="HALT"),
            "finding escalate int": lambda r: r["findings"][0].update(escalate=1),
            "action not a dict": lambda r: r["human_actions"].append(3), "action extra key": lambda r: r["human_actions"][0].update(extra=1),
            "action text removed": lambda r: r["human_actions"][0].pop("text"), "action code lower": lambda r: r["human_actions"][0].update(code="x"),
            "action text int": lambda r: r["human_actions"][0].update(text=1), "action url int": lambda r: r["human_actions"][0].update(url=1),
        }
        for name, edit in edits.items():
            with self.subTest(edit=name):
                value = copy.deepcopy(good)
                edit(value)
                self.assertEqual(modops.audit_launch_gate(value, code), structure)
        value = copy.deepcopy(good)
        value["human_actions"][0]["url"] = "https://example.invalid/"  # the optional url
        self.assertEqual(modops.audit_launch_gate(value, code), ("LAUNCHABLE_INCOMPLETE", ()))

    def test_garbage_is_structure_and_never_raises(self):
        for value in (None, [], "report", 5, True, {}, {"audit": {}}, [{"audit": {}}], object()):
            with self.subTest(value=repr(value)[:30]):
                self.assertEqual(modops.audit_launch_gate(value, 0), modops.AUDIT_GATE_STRUCTURE)

    def test_the_nested_statuses_and_gaps_are_never_read(self):
        report, code = build(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORDS_NOT_ANALYSED"])
        expected = modops.audit_launch_gate(report, code)
        for statuses, gaps in (({}, []), ({"profile": "FAIL", "input_integrity": "FAIL"}, ["NOT_A_GAP"] * 3), (None, None), ("x", 5)):
            with self.subTest(statuses=statuses):
                value = copy.deepcopy(report)
                value["audit"].update(statuses=statuses, gaps=gaps)
                self.assertEqual(modops.audit_launch_gate(value, code), expected)
        for key in ("statuses", "gaps"):
            value = copy.deepcopy(report)
            value["audit"].pop(key)
            self.assertEqual(modops.audit_launch_gate(value, code), expected)
        blocked, blocked_code = build([finding("AUDIT_JOURNAL_TORN")])
        blocked["audit"]["statuses"] = {k: "PASS" for k in ("input_integrity", "profile", "content_integrity")}
        blocked["audit"]["gaps"] = []
        self.assertEqual(modops.audit_launch_gate(blocked, blocked_code), ("BLOCKED", ("AUDIT_JOURNAL_TORN",)))  # good statuses do not rescue it

    def test_the_input_is_not_changed_and_the_result_is_immutable_and_sorted(self):
        report, code = build([finding("AUDIT_Z", "info"), finding("AUDIT_A", "error"), finding("AUDIT_M", "warn")], ["AUDIT_M"])
        before = copy.deepcopy(report)
        verdict, blocking = modops.audit_launch_gate(report, code)
        self.assertEqual(report, before)
        self.assertEqual(verdict, "BLOCKED")
        self.assertIs(type(blocking), tuple)
        self.assertEqual(blocking, ("AUDIT_A", "AUDIT_M", "AUDIT_Z"))
        self.assertEqual(blocking, tuple(sorted(blocking)))

    def test_every_combination_of_a_small_menu_agrees_with_an_independent_oracle(self):
        menu = [finding("AUDIT_RECORDS_NOT_ANALYSED"), finding("AUDIT_CONTAINERS_NOT_PARSED"), finding("AUDIT_FACTS_DIFFER"),
                finding("AUDIT_COMMIT_UNRECORDED", "info"), finding("AUDIT_RECORD_ORIGIN_GAPS", "info"),
                finding("AUDIT_RECORD_ORDER_UNQUALIFIED", "error"), finding("AUDIT_RECORDS_NOT_ANALYSED", escalate="DEFER"),
                finding("AUDIT_CONTAINERS_NOT_PARSED", escalate=None)]
        actions = [action("AUDIT_RECORDS_NOT_ANALYSED"), action("AUDIT_CONTAINERS_NOT_PARSED"), action("AUDIT_LOOSE_DIFFERS"),
                   action("AUDIT_RECORD_ORIGIN_GAPS")]
        count = {"LAUNCHABLE_PASS": 0, "LAUNCHABLE_INCOMPLETE": 0, "BLOCKED": 0}
        for n in range(4):
            for rows in itertools.combinations(menu, n):
                for m in range(3):
                    for humans in itertools.combinations(actions, m):
                        report, code = build(list(rows), list(humans))
                        verdict, blocking = modops.audit_launch_gate(report, code)
                        self.assertEqual(verdict, oracle(list(rows), list(humans)), (rows, humans))
                        self.assertEqual(bool(blocking), verdict == "BLOCKED")
                        count[verdict] += 1
        self.assertTrue(all(count.values()), count)


# ------------------------------------------------------------------------------------------------ the census of audit codes (d)
@functools.lru_cache(maxsize=None)
def parsed(rel):
    return ast.parse((ROOT / rel).read_text(encoding="utf-8"))


def reachable_nodes():
    """The top-level functions and classes of tools/modops.py that audit_run reaches by name (an over-approximation: any loaded name)."""
    tree = parsed("tools/modops.py")
    nodes = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    seen, todo = {"audit_run"}, ["audit_run"]
    while todo:
        for node in ast.walk(nodes[todo.pop()]):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in nodes and node.id not in seen:
                seen.add(node.id)
                todo.append(node.id)
    return {name: nodes[name] for name in sorted(seen)}


def constant(node):
    return node.value if isinstance(node, ast.Constant) else None


def emissions():
    """({code: {kind}}, {(top-level name, kind, argument source)} of the call sites whose code is not a literal) found in the audit's call graph."""
    found, dynamic = {}, set()

    def record(owner, kind, code_node):
        if isinstance(constant(code_node), str):
            found.setdefault(constant(code_node), set()).add(kind)
        else:
            dynamic.add((owner, kind, ast.unparse(code_node)))
    for owner, root in reachable_nodes().items():
        for call in (n for n in ast.walk(root) if isinstance(n, ast.Call)):
            name = call.func.attr if isinstance(call.func, ast.Attribute) else call.func.id if isinstance(call.func, ast.Name) else None
            if name == "human" and call.args:
                record(owner, "human", call.args[0])
            elif name == "add" and len(call.args) >= 2:
                severity = constant(call.args[1])
                if severity in ("warn", "info"):
                    record(owner, severity, call.args[0])
                elif severity != "error":
                    dynamic.add((owner, "add severity", ast.unparse(call.args[1])))
            elif name in ("ni_fail", "ModopsError") and call.args:
                status = call.args[2] if len(call.args) >= 3 else next((k.value for k in call.keywords if k.arg == "status"), None)
                if status is not None and constant(status) in ("NEEDS_HUMAN", "DEFER"):
                    record(owner, constant(status).lower(), call.args[0])
                elif status is not None and constant(status) != "FAIL":
                    dynamic.add((owner, "status", ast.unparse(status)))
    for node in parsed("tools/container_layer.py").body:  # the container layer's notes reach notes.human through one variable in audit_run
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.startswith("NOTE_") and isinstance(constant(node.value), str) and constant(node.value).startswith("AUDIT_")):
            found.setdefault(constant(node.value), set()).add("human")
    return found, dynamic


class CensusTests(unittest.TestCase):
    def test_every_emitted_code_is_classified(self):
        found, _ = emissions()
        self.assertEqual(sorted(found), sorted(CODES))
        for code, kinds in found.items():
            with self.subTest(code=code):
                self.assertEqual(kinds, {CODES[code][0]}, "a code emitted in two ways, or classified as the wrong kind")

    def test_the_only_codes_passed_through_a_variable_are_the_known_forwarders(self):
        _, dynamic = emissions()
        self.assertEqual(dynamic, {
            ("_AuditNotes", "warn", "code"), ("_AuditNotes", "human", "code"),  # human(): the finding; close(): the action
            ("audit_profile", "human", "code"),  # its inner human(code, detail), called with literal codes
            ("audit_run", "human", "code"),  # the container layer's notes, whose codes are the NOTE_* constants counted above
            ("StageReport", "human", "exc.code"), ("StageReport", "warn", "exc.code"),  # record_error: a raised NEEDS_HUMAN or DEFER error
            ("ni_fail", "status", "status"),  # ni_fail itself; its callers' literal NEEDS_HUMAN / DEFER statuses are counted above
        })

    def test_the_table_drives_the_passable_set(self):
        self.assertEqual({c for c, (_, passable) in CODES.items() if passable}, set(modops.AUDIT_LAUNCH_PASSABLE))
        self.assertTrue(all(kind in ("human", "warn", "info", "needs_human") for kind, _ in CODES.values()))


# ------------------------------------------------------------------------------------------------ realistic reports, seeded INIs (e)
@contextlib.contextmanager
def exclusive(path):
    """A handle on the file that allows no other open (share mode 0): the file stays listed and sized but cannot be read."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "cannot hold the file exclusively")
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


def junction(case, link, target):
    done = REAL_RUN(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
    if done.returncode != 0:
        case.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
    case.addCleanup(lambda: os.rmdir(link) if os.path.lexists(link) else None)


class RealTrialTests(apt.ProtectionFixture):
    """Two real offline trials (acquire, install, audit; nothing mocked but the network and the owner's folders): one with the game's
    default INI seeded and a packed archive, whose audit is NEEDS_HUMAN with passable codes only; one without INIs, whose audit passes."""
    states = {}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in ("seeded", "plain"):
            f = cls()
            f.class_fixture = True
            f.setUp()
            try:
                if name == "seeded":
                    (f.game_data.parent / "Skyrim_Default.ini").write_bytes(apt.S34N_INI)
                    f.add(1, members={"One.esp": apt.plugin(), "One.bsa": apt.s34n_bsa()})
                    rows = f.intake()
                    facts = [f.inspect(row) for row in rows]
                    planned = f.plan_downloads(facts, {r["intake"]["id"]: r["requirements"] for r in rows})
                    f.trial = ap.TrialStages(f.store, planned["plan_path"], "hardware.json", f.mo2, "GateTrial", f.policy,
                                            before_mutation=f.before, owner_active=f.active)
                else:
                    planned = f.prepare_trial()
                f.acquired = f.trial.acquire("gate/acquire")
                f.installed = f.trial.install_trial(f.acquired["manifest_path"], "gate/install")
                f.audited = f.audit_trial(f.installed["receipt_path"], "gate/audit")
                outcome = json.loads(f.store.read(f.audited["outcome"]))
                cls.states[name] = types_state(f, json.loads(f.store.read(outcome["report"])), outcome["exit"])
            finally:
                if not f.doCleanups():
                    raise AssertionError("prepared fixture cleanup failed")

    def setUp(self):
        super().setUp()
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.copies = 0

    def state(self, name="seeded"):
        s = self.states[name]
        return copy.deepcopy(s.receipt), copy.deepcopy(s.report), s.exit

    def profile_copy(self, name="seeded"):
        """A private copy of the audited trial profile folder (the fixture's own is shared by the class)."""
        self.copies += 1
        target = self.work / f"profile-{self.copies}"
        shutil.copytree(self.states[name].profile, target)
        return target

    # -- the gate on real reports
    def test_the_seeded_packed_trial_is_launchable_but_incomplete_and_matches_the_autopilot_terminal(self):
        _, report, exit_code = self.state()
        self.assertEqual(exit_code, 3)
        self.assertEqual(modops.audit_launch_gate(report, exit_code), ("LAUNCHABLE_INCOMPLETE", ()))
        self.assertEqual(self.states["seeded"].terminal, "TRIAL_INSTALLED_AUDIT_INCOMPLETE")
        self.assertLessEqual({f["code"] for f in report["findings"]}, set(modops.AUDIT_LAUNCH_PASSABLE))
        self.assertEqual({f["code"] for f in report["findings"]}, {h["code"] for h in report["human_actions"]})
        self.assertIn("AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED", {f["code"] for f in report["findings"]})
        self.assertTrue(all(f["severity"] == "warn" and "escalate" not in f for f in report["findings"]))

    def test_the_plain_trial_is_a_clean_pass(self):
        _, report, exit_code = self.state("plain")
        self.assertEqual((exit_code, report["status"], report["findings"], report["human_actions"]), (0, "PASS", [], []))
        self.assertEqual(modops.audit_launch_gate(report, exit_code), ("LAUNCHABLE_PASS", ()))
        self.assertEqual(self.states["plain"].terminal, "TRIAL_INSTALLED_AUDITED")

    def test_real_reports_changed_by_one_row_block(self):
        _, report, exit_code = self.state()
        extra = copy.deepcopy(report)
        extra["findings"].append(finding("AUDIT_ATTEMPT_ABANDONED", "info", subject="attempt-x", detail="stopped before its journal began"))
        self.assertEqual(modops.audit_launch_gate(extra, exit_code), ("BLOCKED", ("AUDIT_ATTEMPT_ABANDONED",)))
        extra = copy.deepcopy(report)
        extra["findings"].append(finding("AUDIT_LOOSE_DIFFERS"))
        extra["human_actions"].append(action("AUDIT_LOOSE_DIFFERS"))
        self.assertEqual(modops.audit_launch_gate(extra, exit_code), ("BLOCKED", ("AUDIT_LOOSE_DIFFERS",)))
        extra = copy.deepcopy(report)
        extra["human_actions"].pop()
        self.assertEqual(modops.audit_launch_gate(extra, exit_code), ("BLOCKED", ("HUMAN_FINDING_MISMATCH",)))
        extra = copy.deepcopy(report)
        extra["audit"]["runtime_ready"] = True
        self.assertEqual(modops.audit_launch_gate(extra, exit_code), modops.AUDIT_GATE_STRUCTURE)
        _, plain, plain_exit = self.state("plain")
        plain["findings"].append(finding("AUDIT_STATE_UNKNOWN_ENTRY"))
        self.assertEqual(modops.audit_launch_gate(plain, plain_exit), ("BLOCKED", ("AUDIT_STATE_UNKNOWN_ENTRY",)))

    # -- the seeded INIs (ASTRA-9)
    def test_the_seeded_trial_binds_both_files_including_the_empty_skyrimcustom(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()
        self.assertEqual([(e["name"], e["bytes"]) for e in receipt["profile"]["ini_files"]], [("Skyrim.ini", len(apt.S34N_INI)), ("SkyrimCustom.ini", 0), ("SkyrimPrefs.ini", len(apt.S5A_PREFS))])
        self.assertEqual(report["audit"]["profile"]["ini_files"],
                         {"Skyrim.ini": "SEEDED_UNCHANGED", "SkyrimCustom.ini": "SEEDED_UNCHANGED", "SkyrimPrefs.ini": "SEEDED_UNCHANGED"})
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], str(profile)))
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], self.states["seeded"].profile))  # the profile as installed

    def test_an_unseeded_trial_refuses(self):
        receipt, report, _ = self.state("plain")
        self.assertEqual(receipt["profile"]["ini_files"], [])
        self.assertEqual(report["audit"]["profile"]["ini_files"], {})
        self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], self.profile_copy("plain")), "SKYRIM_INI_UNSEEDED")
        receipt, report, _ = self.state()
        receipt["profile"]["ini_files"] = [e for e in receipt["profile"]["ini_files"] if e["name"] == "Skyrim.ini"]
        self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], self.profile_copy()), "SKYRIM_CUSTOM_INI_UNSEEDED")
        receipt["profile"]["ini_files"] = [e for e in self.state()[0]["profile"]["ini_files"] if e["name"] == "SkyrimCustom.ini"]
        self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], self.profile_copy()), "SKYRIM_INI_UNSEEDED")

    def test_a_missing_changed_or_replaced_file_refuses_whatever_the_audit_said_before(self):
        receipt, report, _ = self.state()
        audit = report["audit"]  # a stale audit: it still says SEEDED_UNCHANGED, with good statuses and no gaps
        audit["statuses"], audit["gaps"] = {"profile": "PASS", "input_integrity": "PASS"}, []
        for name, token in modops.AUDIT_SEED_INIS:
            original = self.states["seeded"].profile / name
            size = original.stat().st_size
            same_size = bytes(b ^ 1 for b in original.read_bytes()) if size else None
            cases = {
                "missing": ("MISSING", lambda p: p.unlink()),
                "bytes changed": ("CHANGED", lambda p: p.write_bytes(same_size)) if size else None,
                "appended": ("CHANGED", lambda p: p.write_bytes(p.read_bytes() + b"x")),
                "truncated": ("CHANGED", lambda p: p.write_bytes(p.read_bytes()[:-1])) if size else None,
                "emptied": ("CHANGED", lambda p: p.write_bytes(b"")) if size else None,
                "a directory": ("UNREADABLE", lambda p: (p.unlink(), p.mkdir())),
            }
            for label, case in cases.items():
                if case is None:
                    continue
                with self.subTest(file=name, case=label):
                    profile = self.profile_copy()
                    case[1](profile / name)
                    self.assertEqual(modops.seed_ini_launch_problem(receipt, audit, profile), f"{token}_{case[0]}")
        profile = self.profile_copy()  # the other file is checked too, after the first one passes
        (profile / "SkyrimCustom.ini").write_bytes(b";")
        self.assertEqual(modops.seed_ini_launch_problem(receipt, audit, profile), "SKYRIM_CUSTOM_INI_CHANGED")

    def test_a_file_of_another_size_is_refused_without_being_read(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()
        (profile / "Skyrim.ini").write_bytes(b"short")
        with mock.patch.object(modops, "audit_read", side_effect=AssertionError("a file of the wrong size must not be read")):
            self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], profile), "SKYRIM_INI_CHANGED")

    def test_drift_between_the_initial_audit_and_the_producer_pre_audit(self):
        receipt, report, _ = self.state()
        initial = report["audit"]  # the audit that made the launch plan: both files SEEDED_UNCHANGED
        profile = self.profile_copy()
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, initial, profile))
        original = (profile / "Skyrim.ini").read_bytes()
        (profile / "Skyrim.ini").write_bytes(original.replace(b"ENGLISH", b"FRENCH_"))  # same size, other bytes, after the initial audit
        self.assertEqual(len(original), (profile / "Skyrim.ini").stat().st_size)
        pre_audit = copy.deepcopy(initial)  # what the producer pre-audit then reports
        pre_audit["profile"]["ini_files"]["Skyrim.ini"] = "SEEDED_CHANGED"
        self.assertEqual(modops.seed_ini_launch_problem(receipt, pre_audit, profile), "SKYRIM_INI_AUDIT_STATUS")
        self.assertEqual(modops.seed_ini_launch_problem(receipt, initial, profile), "SKYRIM_INI_CHANGED")  # the stale audit rescues nothing
        (profile / "Skyrim.ini").write_bytes(original)  # the file matches again, but the pre-audit saw it changed
        self.assertEqual(modops.seed_ini_launch_problem(receipt, pre_audit, profile), "SKYRIM_INI_AUDIT_STATUS")
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, initial, profile))
        (profile / "SkyrimCustom.ini").write_bytes(b"; added after the audit\n")  # and again between the pre-audit and Start-QaGame
        self.assertEqual(modops.seed_ini_launch_problem(receipt, initial, profile), "SKYRIM_CUSTOM_INI_CHANGED")

    def test_a_case_variant_spelling_is_not_the_file(self):
        receipt, report, _ = self.state()
        for name, token in modops.AUDIT_SEED_INIS:
            profile = self.profile_copy()
            (profile / name).rename(profile / (name.lower() + ".tmp"))
            (profile / (name.lower() + ".tmp")).rename(profile / name.lower())
            self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], profile), f"{token}_SPELLING", name)

    def test_the_audit_status_must_be_seeded_unchanged_whatever_the_bytes_say(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()
        for status in ("SEEDED_CHANGED", "CREATED_AFTER_INSTALL", "SEEDED_MISSING", "", "seeded_unchanged", "SEEDED_UNCHANGED ", None, 1, True, ["SEEDED_UNCHANGED"]):
            for name, token in modops.AUDIT_SEED_INIS:
                with self.subTest(status=status, file=name):
                    audit = copy.deepcopy(report["audit"])
                    audit["profile"]["ini_files"][name] = status
                    expected = "AUDIT_INVALID" if type(status) is not str else f"{token}_AUDIT_STATUS"
                    self.assertEqual(modops.seed_ini_launch_problem(receipt, audit, profile), expected)  # the bytes match again: still refused
        audit = copy.deepcopy(report["audit"])
        del audit["profile"]["ini_files"]["Skyrim.ini"]
        self.assertEqual(modops.seed_ini_launch_problem(receipt, audit, profile), "SKYRIM_INI_AUDIT_STATUS")
        audit = copy.deepcopy(report["audit"])
        audit["profile"]["ini_files"] = {"skyrim.ini": "SEEDED_UNCHANGED", "SkyrimCustom.ini": "SEEDED_UNCHANGED"}
        self.assertEqual(modops.seed_ini_launch_problem(receipt, audit, profile), "SKYRIM_INI_AUDIT_STATUS")  # the audit key is compared by its exact spelling

    def test_a_malformed_receipt_or_audit_refuses_before_any_file_is_read(self):
        receipt, report, _ = self.state()
        profile = self.work / "not-a-folder-at-all"  # never reached
        entries = lambda r: r["profile"]["ini_files"]
        receipt_edits = {
            "not a dict": lambda r: None, "no profile": lambda r: r.pop("profile"), "profile list": lambda r: r.update(profile=[]),
            "no ini_files": lambda r: r["profile"].pop("ini_files"), "ini_files dict": lambda r: r["profile"].update(ini_files={}),
            "entry not a dict": lambda r: entries(r).append("x"), "entry extra key": lambda r: entries(r)[0].update(extra=1),
            "entry key removed": lambda r: entries(r)[0].pop("source"), "unknown name": lambda r: entries(r)[0].update(name="Other.ini"),
            "name case": lambda r: entries(r)[0].update(name="skyrim.ini"), "name int": lambda r: entries(r)[0].update(name=1),
            "duplicate name": lambda r: entries(r).append(copy.deepcopy(entries(r)[0])), "source int": lambda r: entries(r)[0].update(source=2),
            "bytes bool": lambda r: entries(r)[0].update(bytes=True), "bytes float": lambda r: entries(r)[0].update(bytes=137.0),
            "bytes str": lambda r: entries(r)[0].update(bytes="137"), "bytes negative": lambda r: entries(r)[0].update(bytes=-1),
            "bytes over a MiB": lambda r: entries(r)[0].update(bytes=(1 << 20) + 1), "sha upper": lambda r: entries(r)[0].update(sha256="A" * 64),
            "sha short": lambda r: entries(r)[0].update(sha256="a" * 63), "sha newline": lambda r: entries(r)[0].update(sha256="a" * 64 + "\n"),
            "sha none": lambda r: entries(r)[0].update(sha256=None),
        }
        for label, edit in receipt_edits.items():
            with self.subTest(receipt=label):
                value = copy.deepcopy(receipt)
                edit(value)
                self.assertEqual(modops.seed_ini_launch_problem(None if label == "not a dict" else value, report["audit"], profile), "RECEIPT_INVALID")
        for value in (None, [], "r", 3):
            self.assertEqual(modops.seed_ini_launch_problem(value, report["audit"], profile), "RECEIPT_INVALID")
        audit_edits = {
            "not a dict": None, "wrong schema": lambda a: a.update(schema="modops.new-trial-audit.v0"), "no schema": lambda a: a.pop("schema"),
            "no profile": lambda a: a.pop("profile"), "profile list": lambda a: a.update(profile=[]),
            "no ini_files": lambda a: a["profile"].pop("ini_files"), "ini_files list": lambda a: a["profile"].update(ini_files=[]),
            "status int": lambda a: a["profile"]["ini_files"].update(**{"SkyrimPrefs.ini": 3}),
        }
        for label, edit in audit_edits.items():
            with self.subTest(audit=label):
                value = copy.deepcopy(report["audit"]) if edit is not None else "audit"
                if edit is not None:
                    edit(value)
                self.assertEqual(modops.seed_ini_launch_problem(receipt, value, profile), "AUDIT_INVALID")

    def test_skyrimprefs_is_the_games_and_does_not_matter(self):
        # Under the v2 seed the receipt already carries a SkyrimPrefs.ini row: a changed file never blocks the launch.
        receipt, report, _ = self.state()
        self.assertIn("SkyrimPrefs.ini", [e["name"] for e in receipt["profile"]["ini_files"]])
        report["audit"]["profile"]["ini_files"]["SkyrimPrefs.ini"] = "SEEDED_CHANGED"
        profile = self.profile_copy()
        (profile / "SkyrimPrefs.ini").write_bytes(b"the game rewrote me")
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))
        # The appended-row shape (a receipt without a seeded prefs row) stays covered.
        receipt, report, _ = self.state()
        receipt["profile"]["ini_files"] = [e for e in receipt["profile"]["ini_files"] if e["name"] != "SkyrimPrefs.ini"]
        prefs = {"name": "SkyrimPrefs.ini", "source": "SkyrimPrefs.ini", "bytes": 3, "sha256": "a" * 64}
        receipt["profile"]["ini_files"] = sorted([*receipt["profile"]["ini_files"], prefs], key=lambda e: e["name"])
        report["audit"]["profile"]["ini_files"]["SkyrimPrefs.ini"] = "SEEDED_CHANGED"
        profile = self.profile_copy()
        (profile / "SkyrimPrefs.ini").write_bytes(b"the game rewrote me")
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))

    def test_an_unreadable_file_refuses(self):
        if os.name != "nt":
            self.skipTest("share modes are Windows")
        receipt, report, _ = self.state()
        for name, token in modops.AUDIT_SEED_INIS:
            profile = self.profile_copy()
            with exclusive(profile / name):
                self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], profile), f"{token}_UNREADABLE")
            self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))  # released

    def test_a_link_in_place_of_a_file_or_of_the_folder_refuses(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()
        (profile / "Skyrim.ini").unlink()
        junction(self, profile / "Skyrim.ini", self.work)
        self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], profile), "SKYRIM_INI_UNREADABLE")
        profile = self.profile_copy()
        link = self.work / "profile-link"
        junction(self, link, profile)
        self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], link), "PROFILE_NOT_PLAIN")
        self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))

    def test_the_profile_folder_must_be_a_plain_local_folder(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()
        for value in (self.work / "absent", profile / "Skyrim.ini", "relative\\path", "", None, 5, b"C:\\x", "\\\\server\\share\\x", "\\\\?\\" + str(profile),
                      str(profile)[2:], "C:profile", "\x00"):
            with self.subTest(profile=repr(value)):
                self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], value), "PROFILE_NOT_PLAIN")
        with mock.patch.object(modops, "AUDIT_SEED_LISTING", 3):
            self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], profile), "PROFILE_LISTING_LIMIT")
        with mock.patch.object(modops, "AUDIT_SEED_LISTING", len(os.listdir(profile))):
            self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))

    def test_the_check_reads_exactly_the_seeded_size_and_writes_nothing(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()
        before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes()) for p in profile.iterdir() if p.is_file()}
        with mock.patch.object(modops.os, "replace", side_effect=AssertionError("no write")), \
                mock.patch.object(modops.shutil, "copyfile", side_effect=AssertionError("no write")):
            self.assertIsNone(modops.seed_ini_launch_problem(receipt, report["audit"], profile))
        after = {p.name: (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes()) for p in profile.iterdir() if p.is_file()}
        self.assertEqual(before, after)
        with mock.patch.object(modops, "audit_read", wraps=modops.audit_read) as read:
            modops.seed_ini_launch_problem(receipt, report["audit"], profile)
        self.assertEqual([call.args[2] for call in read.call_args_list], [modops.NI_INI_LIMIT, modops.NI_INI_LIMIT])

    def test_a_file_that_changes_while_it_is_read_refuses(self):
        receipt, report, _ = self.state()
        profile = self.profile_copy()

        def changed(path, *args, **kwargs):
            raise modops._AuditChanged("changed while it was read")
        with mock.patch.object(modops, "audit_read", side_effect=changed):
            self.assertEqual(modops.seed_ini_launch_problem(receipt, report["audit"], profile), "SKYRIM_INI_UNREADABLE")

    # -- the same cases through the PowerShell mirror
    @unittest.skipUnless(os.name == "nt" and POWERSHELL.is_file(), "Windows PowerShell 5.1")
    def test_the_powershell_seed_binding_agrees_with_python_on_every_case(self):
        receipt, report, _ = self.state()
        plain_receipt, plain_report, _ = self.state("plain")
        cases = []

        def add(label, receipt_value, audit_value, profile):
            cases.append((label, copy.deepcopy(receipt_value), copy.deepcopy(audit_value), str(profile)))
        base = self.profile_copy()
        add("baseline", receipt, report["audit"], base)
        add("baseline as installed", receipt, report["audit"], self.states["seeded"].profile)
        add("unseeded", plain_receipt, plain_report["audit"], self.profile_copy("plain"))
        only_custom = copy.deepcopy(receipt)
        only_custom["profile"]["ini_files"] = [e for e in only_custom["profile"]["ini_files"] if e["name"] == "SkyrimCustom.ini"]
        add("only custom seeded", only_custom, report["audit"], base)
        for name, token in modops.AUDIT_SEED_INIS:
            for label, edit in (("missing", lambda p: p.unlink()), ("appended", lambda p: p.write_bytes(p.read_bytes() + b"x")),
                                ("flipped", lambda p: p.write_bytes(bytes(b ^ 1 for b in p.read_bytes()) or b"x")),
                                ("directory", lambda p: (p.unlink(), p.mkdir())),
                                ("lowercase", lambda p: (p.rename(p.with_name("tmp.tmp")), p.with_name("tmp.tmp").rename(p.with_name(p.name.lower()))))):
                profile = self.profile_copy()
                edit(profile / name)
                add(f"{name} {label}", receipt, report["audit"], profile)
            for status in ("SEEDED_CHANGED", "CREATED_AFTER_INSTALL", "SEEDED_MISSING", "seeded_unchanged"):
                audit = copy.deepcopy(report["audit"])
                audit["profile"]["ini_files"][name] = status
                add(f"{name} audit {status}", receipt, audit, base)
            audit = copy.deepcopy(report["audit"])
            del audit["profile"]["ini_files"][name]
            add(f"{name} audit absent", receipt, audit, base)
            audit = copy.deepcopy(report["audit"])
            audit["profile"]["ini_files"][name] = 7
            add(f"{name} audit int", receipt, audit, base)
        for label, edit in (("entry key removed", lambda r: r["profile"]["ini_files"][0].pop("source")), ("bytes bool", lambda r: r["profile"]["ini_files"][0].update(bytes=True)),
                            ("bytes negative", lambda r: r["profile"]["ini_files"][0].update(bytes=-1)), ("sha upper", lambda r: r["profile"]["ini_files"][0].update(sha256="A" * 64)),
                            ("unknown name", lambda r: r["profile"]["ini_files"][0].update(name="Other.ini")), ("name case", lambda r: r["profile"]["ini_files"][0].update(name="skyrim.ini")),
                            ("duplicate", lambda r: r["profile"]["ini_files"].append(copy.deepcopy(r["profile"]["ini_files"][0]))),
                            ("ini_files dict", lambda r: r["profile"].update(ini_files={})), ("no profile", lambda r: r.pop("profile")),
                            ("extra key", lambda r: r["profile"]["ini_files"][1].update(extra=1)), ("sha newline", lambda r: r["profile"]["ini_files"][0].update(sha256="a" * 64 + "\n"))):
            value = copy.deepcopy(receipt)
            edit(value)
            add("receipt " + label, value, report["audit"], base)
        for label, edit in (("wrong schema", lambda a: a.update(schema="x")), ("no profile", lambda a: a.pop("profile")),
                            ("ini_files list", lambda a: a["profile"].update(ini_files=[])), ("prefs status int", lambda a: a["profile"]["ini_files"].update(**{"SkyrimPrefs.ini": 3}))):
            value = copy.deepcopy(report["audit"])
            edit(value)
            add("audit " + label, receipt, value, base)
        for label, value in (("absent folder", self.work / "absent"), ("a file", base / "Skyrim.ini"), ("relative", "relative\\path"), ("unc", "\\\\server\\share\\x"),
                             ("empty", ""), ("drive relative", str(base)[2:])):
            add("folder " + label, receipt, report["audit"], value)
        link_parent = self.profile_copy()
        (link_parent / "Skyrim.ini").unlink()
        junction(self, link_parent / "Skyrim.ini", self.work)
        add("junction as file", receipt, report["audit"], link_parent)
        folder_link = self.work / "folder-link"
        junction(self, folder_link, base)
        add("junction as folder", receipt, report["audit"], folder_link)
        crowded = self.profile_copy()
        for n in range(1001):
            (crowded / f"filler-{n}.txt").write_bytes(b"")
        add("crowded folder", receipt, report["audit"], crowded)
        locked = {}
        for name in ("Skyrim.ini", "SkyrimCustom.ini"):
            locked[name] = self.profile_copy()
            add("locked " + name, receipt, report["audit"], locked[name])
        with contextlib.ExitStack() as held:  # the files stay listed and sized but cannot be opened, while Python and PowerShell both look
            for name, folder in locked.items():
                held.enter_context(exclusive(folder / name))
            expected = [(label, modops.seed_ini_launch_problem(r, a, p)) for label, r, a, p in cases]
            lines = ps_run(self, ("Test-QaTrialSeedIniBinding",), "  $r = Test-QaTrialSeedIniBinding $case.receipt $case.audit ([string]$case.profile)\n"
                           "  \"$i|$(if ($null -eq $r) { 'NONE' } else { $r })\"", [{"receipt": r, "audit": a, "profile": p} for _, r, a, p in cases])
        self.assertEqual(len(lines), len(cases))
        got = [(label, None if line.split("|", 1)[1] == "NONE" else line.split("|", 1)[1]) for (label, *_), line in zip(cases, lines)]
        self.assertEqual([item for item in got if item not in expected], [])
        self.assertEqual(got, expected)
        by_label = dict(expected)
        self.assertIsNone(by_label["baseline"])
        self.assertEqual(by_label["unseeded"], "SKYRIM_INI_UNSEEDED")
        self.assertEqual(by_label["Skyrim.ini missing"], "SKYRIM_INI_MISSING")
        self.assertEqual(by_label["SkyrimCustom.ini appended"], "SKYRIM_CUSTOM_INI_CHANGED")
        self.assertEqual(by_label["Skyrim.ini lowercase"], "SKYRIM_INI_SPELLING")
        self.assertEqual(by_label["crowded folder"], "PROFILE_LISTING_LIMIT")
        self.assertEqual(by_label["junction as file"], "SKYRIM_INI_UNREADABLE")
        self.assertEqual(by_label["junction as folder"], "PROFILE_NOT_PLAIN")
        self.assertEqual(by_label["locked Skyrim.ini"], "SKYRIM_INI_UNREADABLE")
        self.assertEqual(by_label["locked SkyrimCustom.ini"], "SKYRIM_CUSTOM_INI_UNREADABLE")
        self.assertGreater(len({reason for _, reason in expected}), 12)


def types_state(fixture, report, exit_code):
    receipt = fixture.installed["document"]
    return types.SimpleNamespace(report=report, exit=exit_code, receipt=receipt, terminal=fixture.audited["terminal"],
                                 profile=fixture.mo2 / "profiles" / receipt["profile"]["name"])


# ------------------------------------------------------------------------------------------------ PowerShell mirrors
PROBE = """$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$null)
$wanted = @(%(names)s)
foreach ($f in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $wanted -contains $n.Name }, $true)) { . ([scriptblock]::Create($f.Extent.Text)) }
foreach ($a in $ast.FindAll({ param($n) $n -is [Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -eq '$script:QaAuditLaunchPassable' }, $true)) { . ([scriptblock]::Create($a.Extent.Text)) }
$corpus = ConvertFrom-QaTrialJson ([IO.File]::ReadAllBytes($args[1])) 'corpus'
$i = 0
foreach ($case in $corpus.cases) {
%(body)s
  $i++
}
"""
HELPERS = ("Test-QaTrialString", "ConvertFrom-QaTrialJson", "Assert-QaTrialPlainPath", "Read-QaTrialFile", "Get-QaTrialSha256")


def ps_run(case, names, body, cases):
    """Evaluate `body` for every case in ONE Windows PowerShell 5.1 process, with the named functions (and the constant) taken from the
    script's own text by its parser, never by running the script. Returns the output lines."""
    work = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, work, ignore_errors=True)
    probe, corpus = work / "probe.ps1", work / "corpus.json"
    probe.write_bytes(b"\xef\xbb\xbf" + (PROBE % {"names": ", ".join(f"'{n}'" for n in (*HELPERS, *names)), "body": body}).encode("utf-8"))
    corpus.write_bytes(json.dumps({"cases": cases}).encode("ascii"))
    env = dict(os.environ, PSModulePath=str(POWERSHELL.parent / "Modules"))
    done = REAL_RUN([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe), str(SCRIPT), str(corpus)],
                          env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    case.assertEqual(done.returncode, 0, done.stdout[-1500:] + done.stderr[-1500:])
    return [line for line in done.stdout.splitlines() if line.strip()]


# ------------------------------------------------------------------------------------------------ PowerShell mirrors, structure
class PowerShellMirrorTests(unittest.TestCase):
    def test_the_script_keeps_its_bom_lf_and_the_conventions_and_defines_each_mirror_once(self):
        raw = SCRIPT.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertNotIn(b"Invoke-Expression", raw)
        text = raw.decode("utf-8-sig")
        for name in ("Test-QaTrialAuditLaunchGate", "Test-QaTrialSeedIniBinding"):
            self.assertEqual(text.count("function " + name + "("), 1, name)

    @unittest.skipUnless(os.name == "nt" and POWERSHELL.is_file(), "Windows PowerShell 5.1")
    def test_the_script_parses_with_the_51_parser(self):
        code = ("$e = $null; $t = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + str(SCRIPT).replace("'", "''")
                + "', [ref]$t, [ref]$e); if ($e.Count) { $e | ForEach-Object { $_.ToString() }; exit 1 }; 'PARSED'")
        done = subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=120)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "PARSED"), done.stdout + done.stderr)

    @unittest.skipUnless(os.name == "nt" and POWERSHELL.is_file(), "Windows PowerShell 5.1")
    def test_the_powershell_gate_agrees_with_python_on_the_whole_corpus(self):
        cases = []

        def add(label, report, exit_code):
            cases.append((label, wire(report), exit_code))
        for code in CODES:
            add("code " + code, *report_for(code))
        add("clean", *build())
        add("seven", *build(list(SEVEN), list(SEVEN)))
        for code in SEVEN:
            add("only " + code, *build([code], [code]))
        for code in (c for c, (kind, passable) in CODES.items() if kind == "human" and not passable):
            add("seven plus " + code, *build([*SEVEN, code], [*SEVEN, code]))
        for code in SEVEN:
            add("passable info " + code, *build([finding(code, "info")]))
            add("passable error " + code, *build([finding(code, "error")]))
            add("passable defer " + code, *build([finding(code, escalate="DEFER")]))
            add("passable rollback " + code, *build([finding(code, escalate="ROLLBACK_FAILED")]))
            add("passable lone warn " + code, *build([finding(code)]))
            add("passable lone human " + code, *build([], [code]))
        add("escalate none", *build([finding("AUDIT_RECORDS_NOT_ANALYSED", escalate=None)], ["AUDIT_RECORDS_NOT_ANALYSED"]))
        add("two codes one action", *build(["AUDIT_RECORDS_NOT_ANALYSED", "AUDIT_RECORD_ORIGIN_GAPS"], ["AUDIT_RECORDS_NOT_ANALYSED"]))
        add("sorted blocking", *build([finding("AUDIT_Z", "info"), finding("AUDIT_A", "error"), finding("AUDIT_M")], ["AUDIT_M"]))
        good, good_exit = build(["AUDIT_RECORDS_NOT_ANALYSED"], ["AUDIT_RECORDS_NOT_ANALYSED"])
        for exit_code in (0, 1, 3, 4, 5, -1, True, False, 3.0, "3", None, [3], 1 << 40):
            add(f"exit {exit_code!r}", good, exit_code)
        clean, _ = build()
        for exit_code in (0, 1, True, 0.0, "0", None):
            add(f"clean exit {exit_code!r}", clean, exit_code)
        for status, code in (("PASS", 0), ("FAIL", 1), ("DEFER", 4), ("ROLLBACK_FAILED", 5), ("SKIPPED", 0), ("pass", 0), ("", 3), (None, 3), (3, 3)):
            value = copy.deepcopy(good)
            value["status"] = value["audit"]["result"] = status
            add(f"status {status!r}", value, code)
        nested = {
            "missing": lambda r: r.pop("audit"), "none": lambda r: r.update(audit=None), "list": lambda r: r.update(audit=[]),
            "schema": lambda r: r["audit"].update(schema="x"), "result": lambda r: r["audit"].update(result="PASS"),
            "result int": lambda r: r["audit"].update(result=3), "stopped": lambda r: r["audit"].update(result="STOPPED"),
            "statuses never read": lambda r: r["audit"].update(statuses=None, gaps=None),
            "statuses removed": lambda r: (r["audit"].pop("statuses"), r["audit"].pop("gaps")),
        }
        for flag in ("accepted", "runtime_ready", "authorizes_write"):
            for label, v in (("true", True), ("zero", 0), ("none", None), ("str", "false")):
                nested[f"{flag} {label}"] = lambda r, flag=flag, v=v: r["audit"].update({flag: v})
            nested[f"{flag} removed"] = lambda r, flag=flag: r["audit"].pop(flag)
        shape = {
            "extra key": lambda r: r.update(extra=1), "key removed": lambda r: r.pop("rollback"), "schema": lambda r: r.update(schema="v2"),
            "stage": lambda r: r.update(stage="audit"), "started empty": lambda r: r.update(started=""), "finished int": lambda r: r.update(finished=1),
            "inputs list": lambda r: r.update(inputs=[]), "outputs none": lambda r: r.update(outputs=None), "rollback str": lambda r: r.update(rollback=""),
            "findings dict": lambda r: r.update(findings={}), "findings none": lambda r: r.update(findings=None), "actions none": lambda r: r.update(human_actions=None),
            "actions str": lambda r: r.update(human_actions="x"), "row not a dict": lambda r: r["findings"].append("x"),
            "row extra": lambda r: r["findings"][0].update(extra=1), "row key removed": lambda r: r["findings"][0].pop("rule"),
            "code lower": lambda r: r["findings"][0].update(code="audit_x"), "code newline": lambda r: r["findings"][0].update(code="AUDIT_X\n"),
            "code long": lambda r: r["findings"][0].update(code="A" * 65), "code max": lambda r: r["findings"][0].update(code="A" * 64),
            "code int": lambda r: r["findings"][0].update(code=7), "severity": lambda r: r["findings"][0].update(severity="note"),
            "severity case": lambda r: r["findings"][0].update(severity="WARN"), "subject int": lambda r: r["findings"][0].update(subject=1),
            "detail none": lambda r: r["findings"][0].update(detail=None), "rule int": lambda r: r["findings"][0].update(rule=3),
            "rule text": lambda r: r["findings"][0].update(rule="a rule"), "escalate other": lambda r: r["findings"][0].update(escalate="HALT"),
            "escalate int": lambda r: r["findings"][0].update(escalate=1), "escalate case": lambda r: r["findings"][0].update(escalate="defer"),
            "action not a dict": lambda r: r["human_actions"].append(3), "action extra": lambda r: r["human_actions"][0].update(extra=1),
            "action text removed": lambda r: r["human_actions"][0].pop("text"), "action code lower": lambda r: r["human_actions"][0].update(code="x"),
            "action text int": lambda r: r["human_actions"][0].update(text=1), "action url int": lambda r: r["human_actions"][0].update(url=1),
            "action url text": lambda r: r["human_actions"][0].update(url="https://example.invalid/"), "key case": lambda r: r.update(Status=r.pop("status")),
            "audit key case": lambda r: r.update(Audit=r.pop("audit")),
        }
        for label, edit in {**{"nested " + k: v for k, v in nested.items()}, **{"shape " + k: v for k, v in shape.items()}}.items():
            value = copy.deepcopy(good)
            edit(value)
            add(label, value, good_exit)
        menu = [finding("AUDIT_RECORDS_NOT_ANALYSED"), finding("AUDIT_CONTAINERS_NOT_PARSED"), finding("AUDIT_FACTS_DIFFER"),
                finding("AUDIT_COMMIT_UNRECORDED", "info"), finding("AUDIT_RECORD_ORDER_UNQUALIFIED", "error"),
                finding("AUDIT_RECORDS_NOT_ANALYSED", escalate="DEFER")]
        actions = [action("AUDIT_RECORDS_NOT_ANALYSED"), action("AUDIT_CONTAINERS_NOT_PARSED"), action("AUDIT_LOOSE_DIFFERS")]
        for n in range(3):
            for rows in itertools.combinations(menu, n):
                for m in range(3):
                    for humans in itertools.combinations(actions, m):
                        add(f"menu {len(cases)}", *build(list(rows), list(humans)))
        expected = [modops.audit_launch_gate(r, e) for _, r, e in cases]
        lines = ps_run(self, ("Test-QaTrialAuditLaunchGate",), "  $r = Test-QaTrialAuditLaunchGate $case.report $case.exit\n"
                       "  \"$i|$($r.verdict)|$(@($r.blocking) -join ',')\"", [{"report": r, "exit": e} for _, r, e in cases])
        self.assertEqual(len(lines), len(cases))
        got = [(line.split("|")[1], tuple(filter(None, line.split("|", 2)[2].split(",")))) for line in lines]
        mismatches = [(label, want, have) for (label, _, _), want, have in zip(cases, expected, got) if want != have]
        self.assertEqual(mismatches, [])
        verdicts = {v for v, _ in expected}
        self.assertEqual(verdicts, {"LAUNCHABLE_PASS", "LAUNCHABLE_INCOMPLETE", "BLOCKED"})
        self.assertIn(("BLOCKED", ("STRUCTURE",)), expected)
        self.assertIn(("BLOCKED", ("HUMAN_FINDING_MISMATCH",)), expected)
        self.assertGreater(len(cases), 250)


if __name__ == "__main__":
    unittest.main()
