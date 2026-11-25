"""P3-T12e: the residual conflict report (modops_conflict_report) on synthetic analysis results.

The synthetic cases build the analysis, items, parts, skips and verified no-change labels the patch
run would return. The last class runs the real analyse() on the T12 fixture plugins.
"""
import json
import tempfile
import unittest
from pathlib import Path

import fixture  # noqa: F401  (puts tools/ on sys.path)
import modops_conflict_report as RP
import modops_conflict_rules as R


def rec(label, rtype, cls, reasons=(), forwards=0, winner="Winner.esp"):
    return {"label": label, "type": rtype, "class": cls, "forwards": forwards, "winner": winner,
            "reasons": [list(r) for r in reasons]}


def written_rec(label, rtype):
    """A written entry of the run's `parts` (the same tuple shape the run uses)."""
    origin, fid = label.split(" ", 1)[1].split(":")
    return ("rec", {"type": rtype, "rk": (origin, int(fid, 16), rtype.encode())})


def result(records, *, classes=None, errors=(), conflict_records=None, parts=(), items=None,
           skipped=(), skip_reasons=None, group_notes=(), no_change=()):
    if classes is None:
        classes = {}
        for r in records:
            classes[r["class"]] = classes.get(r["class"], 0) + 1
    total = sum(classes.values()) + len(errors)
    return {"analysis": {"records": list(records), "classes": dict(classes), "errors": list(errors),
                         "conflict_records": total if conflict_records is None else conflict_records},
            "items": list(items if items is not None else []), "parts": [list(p) for p in parts],
            "skipped": list(skipped), "skip_reasons": dict(skip_reasons or {}),
            "group_notes": list(group_notes), "no_change": list(no_change)}


class Invariant(unittest.TestCase):
    def test_consistent_result_holds_the_invariant_and_is_fully_classified(self):
        records = [
            rec("ARMO a.esp:000100", "ARMO", R.RESOLVED, [(R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL", "")]),
            rec("ARMO a.esp:000101", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")]),
            rec("ARMO a.esp:000102", "ARMO", R.NEEDS_PATCH, [(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
        ]
        rep = RP.build_report(result(records))
        self.assertEqual(rep["totals"]["classes"], {"RESOLVED": 1, "FORWARD_TAGGED": 0, "FORWARD_A": 0,
                                                    "KEPT": 1, "NEEDS_PATCH": 1})
        self.assertEqual(rep["totals"]["classes_sum"], 3)
        self.assertTrue(rep["totals"]["invariant"])
        self.assertEqual(rep["classification"]["unclassified"], 0)
        self.assertTrue(rep["classification"]["ok"])

    def test_an_error_record_breaks_the_invariant_and_counts_as_unclassified(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")])]
        rep = RP.build_report(result(records, conflict_records=2, errors=["(x): ValueError: bad"]))
        self.assertFalse(rep["totals"]["invariant"])
        self.assertEqual(rep["classification"]["unclassified"], 1)
        self.assertEqual(rep["classification"]["errors"], 1)
        self.assertFalse(rep["classification"]["ok"])

    def test_a_record_with_no_class_and_no_reason_is_unclassified(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.KEPT, reasons=())]
        rep = RP.build_report(result(records))
        self.assertEqual(rep["classification"]["unclassified"], 1)
        self.assertEqual(rep["classification"]["uncategorised_labels"], ["ARMO a.esp:000100"])
        self.assertFalse(rep["classification"]["ok"])


class Classification(unittest.TestCase):
    def test_patched_skipped_no_change_and_reason_classes_partition_the_records(self):
        records = [
            rec("ARMO a.esp:000100", "ARMO", R.FORWARD_A, forwards=1),          # written
            rec("WEAP a.esp:000200", "WEAP", R.FORWARD_TAGGED, forwards=1),     # skipped
            rec("ARMO a.esp:000300", "ARMO", R.FORWARD_TAGGED, forwards=1),     # build: no change
            rec("NPC_ a.esp:000400", "NPC_", R.NEEDS_PATCH, forwards=1,
                reasons=[(R.FORWARD_TAGGED, "TAG", "SPLO"), (R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
            rec("MGEF a.esp:000500", "MGEF", R.NEEDS_PATCH,
                reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]),
        ]
        items = [written_rec("ARMO a.esp:000100", "ARMO")]
        skipped = [{"record": "WEAP a.esp:000200", "winner": "W.esp", "reason": "UNSUPPORTED_TYPE WEAP"}]
        rep = RP.build_report(result(records, items=items, parts=[items], skipped=skipped,
                                     skip_reasons={"NO_CHANGE": 2, "UNSUPPORTED_TYPE": 1},
                                     no_change=["ARMO a.esp:000300", "NPC_ a.esp:000400"]))
        c = rep["classification"]
        self.assertEqual((c["patched"], c["skipped"], c["no_change"]), (1, 1, 2))
        self.assertEqual(c["reason_class"], 1)
        self.assertEqual(c["unclassified"], 0)
        self.assertTrue(c["no_change_matches_build"])
        self.assertEqual(c["no_change_build"], 2)
        self.assertTrue(c["ok"])

    def test_a_forward_the_build_neither_wrote_nor_verified_is_dropped_and_unclassified(self):
        records = [rec("ARMO a.esp:000300", "ARMO", R.FORWARD_TAGGED, forwards=1)]
        rep = RP.build_report(result(records, skip_reasons={}))
        c = rep["classification"]
        self.assertEqual(c["dropped_by_build"], 1)
        self.assertEqual(c["dropped_by_build_labels"], ["ARMO a.esp:000300"])
        self.assertEqual(c["unclassified"], 1)
        self.assertEqual(c["no_change"], 0)
        self.assertFalse(c["ok"])

    def test_leveled_forward_not_applied_is_dropped_not_no_change(self):
        # the live case: LVLN/LVLI forwards the leveled build never applies (T12h owns the fix)
        records = [rec("LVLN skyrim.esm:039D71", "LVLN", R.NEEDS_PATCH, forwards=1,
                       reasons=[(R.FORWARD_A, "SINGLE_LOSER", "LLCT")]),
                   rec("LVLI skyrim.esm:101069", "LVLI", R.FORWARD_A, forwards=1,
                       reasons=[(R.FORWARD_A, "SINGLE_LOSER", "LVLF")])]
        rep = RP.build_report(result(records, skip_reasons={"NO_CHANGE": 0}))
        c = rep["classification"]
        self.assertEqual(c["no_change"], 0)
        self.assertEqual(c["dropped_by_build"], 2)
        self.assertTrue(c["no_change_matches_build"])
        self.assertFalse(c["ok"])

    def test_a_leveled_label_listed_as_verified_no_change_fails_the_check(self):
        records = [rec("LVLI skyrim.esm:101069", "LVLI", R.FORWARD_A, forwards=1)]
        rep = RP.build_report(result(records, skip_reasons={"NO_CHANGE": 1},
                                     no_change=["LVLI skyrim.esm:101069"]))
        self.assertFalse(rep["classification"]["no_change_matches_build"])
        self.assertFalse(rep["classification"]["ok"])

    def test_patched_record_that_keeps_needs_patch_rows_is_reported_separately(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.NEEDS_PATCH, forwards=1,
                       reasons=[(R.FORWARD_A, "SINGLE_LOSER", "KWDA"), (R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                   rec("ARMO a.esp:000101", "ARMO", R.FORWARD_A, forwards=1)]
        items = [written_rec("ARMO a.esp:000100", "ARMO"), written_rec("ARMO a.esp:000101", "ARMO")]
        rep = RP.build_report(result(records, items=items, parts=[items]))
        self.assertEqual(rep["classification"]["patched"], 2)
        self.assertEqual(rep["classification"]["patched_with_residual_needs_patch"], 1)

    def test_item_the_partition_dropped_is_not_counted_as_written(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.FORWARD_A, forwards=1)]
        items = [written_rec("ARMO a.esp:000100", "ARMO")]
        skipped = [{"record": "ARMO a.esp:000100", "winner": "W.esp", "reason": "UNKNOWN_MASTER Gone.esp"}]
        rep = RP.build_report(result(records, items=items, parts=[], skipped=skipped))
        self.assertEqual(rep["classification"]["patched"], 0)
        self.assertEqual(rep["classification"]["skipped"], 1)
        self.assertEqual(rep["written"]["dropped_by_partition"], 1)


class NeedsPatch(unittest.TestCase):
    def test_needs_patch_records_grouped_by_type_and_reason_class(self):
        records = [
            rec("MGEF a.esp:000001", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]),
            rec("MGEF a.esp:000002", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]),
            rec("ARMO a.esp:000003", "ARMO", R.NEEDS_PATCH,
                reasons=[(R.NEEDS_PATCH, "TAG_GROUP_DEFERRED", "FULL"), (R.KEPT, "WINNER_MASTERS_LOSER", "")]),
            rec("ARMO a.esp:000004", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
            rec("ARMO a.esp:000005", "ARMO", R.NEEDS_PATCH,
                reasons=[(R.NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED", "XCLL")]),
            rec("NAVM a.esp:000006", "NAVM", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
            rec("REFR a.esp:000007", "REFR", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
            rec("KEPT a.esp:000008", "ARMO", R.KEPT, reasons=[(R.KEPT, "WINNER_MASTERS_LOSER", "")]),
        ]
        rep = RP.build_report(result(records, group_notes=[{"record": "NPC_ x", "group": "Templated",
                                                            "reason": "TEMPLATED_NPC_TRAIT"}]))
        n = rep["needs_patch"]
        self.assertEqual(n["records"], 7)
        self.assertEqual(n["by_type"], {"ARMO": 3, "MGEF": 2, "NAVM": 1, "REFR": 1})
        cats = n["by_reason_class"]
        self.assertEqual(cats["vmad_scripts"], 2)
        self.assertEqual(cats["deferred_tags"], 1)
        self.assertEqual(cats["untagged_both_changed"], 3)
        self.assertEqual(cats["untagged_not_whitelisted"], 1)
        self.assertEqual(cats["navm"], 1)
        self.assertEqual(cats["placed_references"], 1)
        self.assertNotIn("winner_masters_loser", cats)  # a KEPT reason, not a NEEDS_PATCH cause
        self.assertEqual(n["co_occurring_kept_reasons"], {"WINNER_MASTERS_LOSER": 1})
        self.assertEqual(n["by_subrecord"]["TAG_GROUP_DEFERRED|FULL"], 1)
        self.assertEqual(n["by_subrecord"]["VMAD_REPORT_ONLY|VMAD"], 2)
        self.assertEqual(n["group_notes"], {"TEMPLATED_NPC_TRAIT": 1})


class Skips(unittest.TestCase):
    def test_skips_by_type_and_reason_with_gameplay_critical_flags(self):
        skipped = [
            {"record": "ALCH a.esp:000001", "winner": "W", "reason": "UNSUPPORTED_TYPE ALCH"},
            {"record": "ALCH a.esp:000002", "winner": "W", "reason": "UNSUPPORTED_TYPE ALCH"},
            {"record": "WEAP a.esp:000003", "winner": "W", "reason": "UNSUPPORTED_TYPE WEAP"},
            {"record": "NPC_ a.esp:000004", "winner": "W", "reason": "UNKNOWN_LAYOUT NPC_.VMAD"},
            {"record": "CELL a.esp:000005", "winner": "W", "reason": "LOCALIZED_WINNER"},
            {"record": "LVLI a.esp:000006", "winner": "W", "reason": "merged list has 300 entries (limit 255)"},
            {"record": "ACTI a.esp:000007", "winner": "W", "reason": "UNSUPPORTED_TYPE ACTI"},
        ]
        rep = RP.build_report(result([], skipped=skipped))
        s = rep["skips"]
        self.assertEqual(s["total"], 7)
        self.assertEqual(s["unsupported_type_total"], 4)
        self.assertEqual(s["unsupported_type_by_type"], {"ACTI": 1, "ALCH": 2, "WEAP": 1})
        self.assertEqual(s["by_reason"]["UNSUPPORTED_TYPE"], 4)
        self.assertEqual(s["by_reason"]["UNKNOWN_LAYOUT"], 1)
        self.assertEqual(s["by_reason"]["merged list has 300 entries (limit 255)"], 1)
        self.assertEqual(s["by_reason_detail"]["UNKNOWN_LAYOUT NPC_.VMAD"], 1)
        self.assertTrue(s["by_type"]["NPC_"]["gameplay_critical"])
        self.assertTrue(s["by_type"]["CELL"]["gameplay_critical"])
        self.assertTrue(s["by_type"]["LVLI"]["gameplay_critical"])
        self.assertFalse(s["by_type"]["ALCH"]["gameplay_critical"])
        self.assertEqual(s["gameplay_critical_total"], 3)
        self.assertEqual(s["by_type"]["ALCH"]["by_reason"], {"UNSUPPORTED_TYPE": 2})

    def test_unsupported_count_is_only_the_unsupported_skips_of_a_mixed_type(self):
        skipped = [
            {"record": "WEAP a.esp:000001", "winner": "W", "reason": "UNSUPPORTED_TYPE WEAP"},
            {"record": "WEAP a.esp:000002", "winner": "W", "reason": "UNKNOWN_LAYOUT WEAP.EITM"},
            {"record": "WEAP a.esp:000003", "winner": "W", "reason": "UNKNOWN_LAYOUT WEAP.EITM"},
        ]
        s = RP.build_report(result([], skipped=skipped))["skips"]
        self.assertEqual(s["unsupported_type_by_type"], {"WEAP": 1})
        self.assertEqual(s["unsupported_type_total"], s["by_reason"]["UNSUPPORTED_TYPE"])

    def test_reason_class_keeps_free_text_whole_and_takes_code_tokens(self):
        self.assertEqual(RP.reason_class("UNSUPPORTED_TYPE ALCH"), "UNSUPPORTED_TYPE")
        self.assertEqual(RP.reason_class("UNKNOWN_MASTER Gone.esp"), "UNKNOWN_MASTER")
        self.assertEqual(RP.reason_class("merged list has 3 entries"), "merged list has 3 entries")


class Evidence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="t12e-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_missing_evidence_is_not_present_never_a_pass(self):
        rep = RP.build_report(result([]), paths={"skse": self.dir / "absent.json"})
        for key in ("skse", "priority_inversions", "black_face"):
            self.assertEqual(rep["evidence"][key], {"status": "NOT_PRESENT"})

    def test_skse_dll_conflicts_are_read_from_the_scan(self):
        path = self.write("skse.json", {"schema": "modops.skse-scan.v1",
                                        "incompatible": [{"mod": "M", "dll": "a.dll", "status": "X",
                                                          "reason": "R", "extra": 1}],
                                        "duplicates": [{"dll": "b.dll"}, {"dll": "c.dll"}],
                                        "would_disable": []})
        ev = RP.build_report(result([]), paths={"skse": path})["evidence"]["skse"]
        self.assertEqual(ev["status"], "PRESENT")
        self.assertEqual(ev["dll_conflicts"], 1)
        self.assertEqual(ev["dll_conflict_rows"], [{"mod": "M", "dll": "a.dll", "status": "X", "reason": "R"}])
        self.assertEqual(ev["duplicates"], 2)

    def test_skse_field_of_the_wrong_type_is_malformed(self):
        path = self.write("skse.json", {"incompatible": 5, "duplicates": [], "would_disable": []})
        ev = RP.build_report(result([]), paths={"skse": path})["evidence"]["skse"]
        self.assertEqual(ev, {"status": "MALFORMED", "field": "incompatible"})

    def test_priority_inversions_are_the_unexpected_file_overrides(self):
        path = self.write("conflicts.json", {
            "unexpected_file_wins": 1,
            "file_overrides": [{"file": "meshes/a.nif", "winner": "X", "expected_winner": "Y", "unexpected": True},
                               {"file": "meshes/b.nif", "winner": "X", "expected_winner": None, "unexpected": False}]})
        ev = RP.build_report(result([]), paths={"conflicts": path})["evidence"]["priority_inversions"]
        self.assertEqual(ev["priority_inversions"], 1)
        self.assertEqual(ev["rows"], [{"file": "meshes/a.nif", "winner": "X", "expected_winner": "Y"}])

    def test_file_overrides_of_the_wrong_type_is_malformed(self):
        path = self.write("conflicts.json", {"file_overrides": "none"})
        ev = RP.build_report(result([]), paths={"conflicts": path})["evidence"]["priority_inversions"]
        self.assertEqual(ev, {"status": "MALFORMED", "field": "file_overrides"})

    def test_black_face_candidates_are_counted_from_the_t4_list(self):
        path = self.write("t4.json", [{"edid": "A", "form": "x.esm:00000001", "winner": "W"},
                                      {"edid": "B", "form": "x.esm:00000002", "winner": "W"}])
        ev = RP.build_report(result([]), paths={"black_face": path})["evidence"]["black_face"]
        self.assertEqual(ev, {"status": "PRESENT", "black_face_candidates": 2, "rows": ev["rows"]})

    def test_unreadable_json_is_not_present(self):
        path = self.dir / "broken.json"
        path.write_text("{not json", encoding="utf-8")
        rep = RP.build_report(result([]), paths={"skse": path})
        self.assertEqual(rep["evidence"]["skse"], {"status": "NOT_PRESENT"})


class Output(unittest.TestCase):
    def test_write_report_round_trips_as_sorted_utf8_json(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")])]
        rep = RP.build_report(result(records))
        with tempfile.TemporaryDirectory(prefix="t12e-out-") as tmp:
            path = RP.write_report(Path(tmp) / "nested" / RP.REPORT_NAME, rep)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(json.loads(text), json.loads(json.dumps(rep)))
            self.assertTrue(text.endswith("\n"))
            self.assertEqual(json.loads(text)["schema"], RP.SCHEMA)

    def test_label_matches_the_run_label_format(self):
        self.assertEqual(RP.label_of("ARMO", "skyrim.esm", 0x12AB), "ARMO skyrim.esm:0012AB")


if __name__ == "__main__":
    unittest.main()
