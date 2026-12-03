"""P3-T12e: the residual conflict report (modops_conflict_report) on synthetic analysis results."""
import json, tempfile, unittest
from pathlib import Path
import fixture  # noqa: F401
import modops_conflict_report as RP, modops_conflict_rules as R

rec = lambda label, rtype, cls, reasons=(), forwards=0, winner="Winner.esp": {"label": label, "type": rtype, "class": cls, "forwards": forwards, "winner": winner, "reasons": [list(r) for r in reasons]}
written_rec = lambda label, rtype: ("rec", {"type": rtype, "rk": (label.split(" ", 1)[1].split(":")[0], int(label.split(":", 1)[1], 16), rtype.encode())})

def result(records, *, classes=None, errors=(), conflict_records=None, parts=(), items=None, skipped=(), skip_reasons=None, group_notes=(), no_change=()):
    if classes is None:
        classes = {}
        for r in records: classes[r["class"]] = classes.get(r["class"], 0) + 1
    total = sum(classes.values()) + len(errors)
    return {"analysis": {"records": list(records), "classes": dict(classes), "errors": list(errors), "conflict_records": total if conflict_records is None else conflict_records},
            "items": list(items or []), "parts": [list(p) for p in parts], "skipped": list(skipped), "skip_reasons": dict(skip_reasons or {}), "group_notes": list(group_notes), "no_change": list(no_change)}

class Invariant(unittest.TestCase):
    def test_invariants_errors_and_uncategorised(self):
        rep = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.RESOLVED, [(R.RESOLVED, "WINNER_OR_LATER_PLUGIN_MASTERS_ALL", "")]),
                                      rec("ARMO a.esp:000101", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")]), rec("ARMO a.esp:000102", "ARMO", R.NEEDS_PATCH, [(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")])]))
        self.assertEqual(({"RESOLVED": 1, "FORWARD_TAGGED": 0, "FORWARD_A": 0, "KEPT": 1, "NEEDS_PATCH": 1}, 3, True, 0, True),
                         (rep["totals"]["classes"], rep["totals"]["classes_sum"], rep["totals"]["invariant"], rep["classification"]["unclassified"], rep["classification"]["ok"]))
        rep_err = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")])], conflict_records=2, errors=["(x): ValueError: bad"]))
        self.assertEqual((False, 1, 1, False), (rep_err["totals"]["invariant"], rep_err["classification"]["unclassified"], rep_err["classification"]["errors"], rep_err["classification"]["ok"]))
        rep_unc = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.KEPT, reasons=())]))
        self.assertEqual((1, ["ARMO a.esp:000100"], False), (rep_unc["classification"]["unclassified"], rep_unc["classification"]["uncategorised_labels"], rep_unc["classification"]["ok"]))

class Classification(unittest.TestCase):
    def test_partitioning_drops_leveled_and_residual(self):
        records = [rec("ARMO a.esp:000100", "ARMO", R.FORWARD_A, forwards=1), rec("WEAP a.esp:000200", "WEAP", R.FORWARD_TAGGED, forwards=1), rec("ARMO a.esp:000300", "ARMO", R.FORWARD_TAGGED, forwards=1),
                   rec("NPC_ a.esp:000400", "NPC_", R.NEEDS_PATCH, forwards=1, reasons=[(R.FORWARD_TAGGED, "TAG", "SPLO"), (R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                   rec("MGEF a.esp:000500", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")])]
        items = [written_rec("ARMO a.esp:000100", "ARMO")]
        c = RP.build_report(result(records, items=items, parts=[items], skipped=[{"record": "WEAP a.esp:000200", "winner": "W.esp", "reason": "UNSUPPORTED_TYPE WEAP"}],
                                   skip_reasons={"NO_CHANGE": 2, "UNSUPPORTED_TYPE": 1}, no_change=["ARMO a.esp:000300", "NPC_ a.esp:000400"]))["classification"]
        self.assertEqual((1, 1, 2, 1, 0, True, 2, True), (c["patched"], c["skipped"], c["no_change"], c["reason_class"], c["unclassified"], c["no_change_matches_build"], c["no_change_build"], c["ok"]))
        c_drop = RP.build_report(result([rec("ARMO a.esp:000300", "ARMO", R.FORWARD_TAGGED, forwards=1)], skip_reasons={}))["classification"]
        self.assertEqual((1, ["ARMO a.esp:000300"], 1, 0, False), (c_drop["dropped_by_build"], c_drop["dropped_by_build_labels"], c_drop["unclassified"], c_drop["no_change"], c_drop["ok"]))
        c_lvl = RP.build_report(result([rec("LVLN skyrim.esm:039D71", "LVLN", R.NEEDS_PATCH, forwards=1, reasons=[(R.FORWARD_A, "SINGLE_LOSER", "LLCT")]),
                                        rec("LVLI skyrim.esm:101069", "LVLI", R.FORWARD_A, forwards=1, reasons=[(R.FORWARD_A, "SINGLE_LOSER", "LVLF")])], skip_reasons={"NO_CHANGE": 0}))["classification"]
        self.assertEqual((0, 2, True, False), (c_lvl["no_change"], c_lvl["dropped_by_build"], c_lvl["no_change_matches_build"], c_lvl["ok"]))
        c_bad = RP.build_report(result([rec("LVLI skyrim.esm:101069", "LVLI", R.FORWARD_A, forwards=1)], skip_reasons={"NO_CHANGE": 1}, no_change=["LVLI skyrim.esm:101069"]))["classification"]
        self.assertEqual((False, False), (c_bad["no_change_matches_build"], c_bad["ok"]))
        items2 = [written_rec("ARMO a.esp:000100", "ARMO"), written_rec("ARMO a.esp:000101", "ARMO")]
        c_res = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.NEEDS_PATCH, forwards=1, reasons=[(R.FORWARD_A, "SINGLE_LOSER", "KWDA"), (R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                                        rec("ARMO a.esp:000101", "ARMO", R.FORWARD_A, forwards=1)], items=items2, parts=[items2]))["classification"]
        self.assertEqual((2, 1), (c_res["patched"], c_res["patched_with_residual_needs_patch"]))
        rep_part = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.FORWARD_A, forwards=1)], items=[written_rec("ARMO a.esp:000100", "ARMO")], parts=[], skipped=[{"record": "ARMO a.esp:000100", "winner": "W.esp", "reason": "UNKNOWN_MASTER Gone.esp"}]))
        self.assertEqual((0, 1, 1), (rep_part["classification"]["patched"], rep_part["classification"]["skipped"], rep_part["written"]["dropped_by_partition"]))

class NeedsPatchAndSkips(unittest.TestCase):
    def test_needs_patch_and_skips_grouping(self):
        records = [rec("MGEF a.esp:000001", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]), rec("MGEF a.esp:000002", "MGEF", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "VMAD_REPORT_ONLY", "VMAD")]),
                   rec("ARMO a.esp:000003", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "TAG_GROUP_DEFERRED", "FULL"), (R.KEPT, "WINNER_MASTERS_LOSER", "")]),
                   rec("ARMO a.esp:000004", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]), rec("ARMO a.esp:000005", "ARMO", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED", "XCLL")]),
                   rec("NAVM a.esp:000006", "NAVM", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]), rec("REFR a.esp:000007", "REFR", R.NEEDS_PATCH, reasons=[(R.NEEDS_PATCH, "B_BOTH_CHANGED", "DATA")]),
                   rec("KEPT a.esp:000008", "ARMO", R.KEPT, reasons=[(R.KEPT, "WINNER_MASTERS_LOSER", "")])]
        n = RP.build_report(result(records, group_notes=[{"record": "NPC_ x", "group": "Templated", "reason": "TEMPLATED_NPC_TRAIT"}]))["needs_patch"]
        cats = n["by_reason_class"]
        self.assertEqual((7, {"ARMO": 3, "MGEF": 2, "NAVM": 1, "REFR": 1}, (2, 1, 3, 1, 1, 1), False, {"WINNER_MASTERS_LOSER": 1}, 1, 2, {"TEMPLATED_NPC_TRAIT": 1}),
                         (n["records"], n["by_type"], (cats["vmad_scripts"], cats["deferred_tags"], cats["untagged_both_changed"], cats["untagged_not_whitelisted"], cats["navm"], cats["placed_references"]),
                          "winner_masters_loser" in cats, n["co_occurring_kept_reasons"], n["by_subrecord"]["TAG_GROUP_DEFERRED|FULL"], n["by_subrecord"]["VMAD_REPORT_ONLY|VMAD"], n["group_notes"]))
        skipped = [{"record": r, "winner": "W", "reason": rs} for r, rs in (("ALCH a.esp:000001", "UNSUPPORTED_TYPE ALCH"), ("ALCH a.esp:000002", "UNSUPPORTED_TYPE ALCH"), ("WEAP a.esp:000003", "UNSUPPORTED_TYPE WEAP"),
                                                                            ("NPC_ a.esp:000004", "UNKNOWN_LAYOUT NPC_.VMAD"), ("CELL a.esp:000005", "LOCALIZED_WINNER"),
                                                                            ("LVLI a.esp:000006", "merged list has 300 entries (limit 255)"), ("ACTI a.esp:000007", "UNSUPPORTED_TYPE ACTI"))]
        s = RP.build_report(result([], skipped=skipped))["skips"]
        self.assertEqual((7, 4, {"ACTI": 1, "ALCH": 2, "WEAP": 1}, 4, 1, 1, 1, 3, {"UNSUPPORTED_TYPE": 2}, (True, True, True, False)),
                         (s["total"], s["unsupported_type_total"], s["unsupported_type_by_type"], s["by_reason"]["UNSUPPORTED_TYPE"], s["by_reason"]["UNKNOWN_LAYOUT"],
                          s["by_reason"]["merged list has 300 entries (limit 255)"], s["by_reason_detail"]["UNKNOWN_LAYOUT NPC_.VMAD"], s["gameplay_critical_total"], s["by_type"]["ALCH"]["by_reason"],
                          tuple(s["by_type"][k]["gameplay_critical"] for k in ("NPC_", "CELL", "LVLI", "ALCH"))))
        s_mix = RP.build_report(result([], skipped=[{"record": "WEAP a.esp:000001", "winner": "W", "reason": "UNSUPPORTED_TYPE WEAP"},
                                                    {"record": "WEAP a.esp:000002", "winner": "W", "reason": "UNKNOWN_LAYOUT WEAP.EITM"}, {"record": "WEAP a.esp:000003", "winner": "W", "reason": "UNKNOWN_LAYOUT WEAP.EITM"}]))["skips"]
        self.assertEqual(({"WEAP": 1}, s_mix["by_reason"]["UNSUPPORTED_TYPE"], "UNSUPPORTED_TYPE", "UNKNOWN_MASTER", "merged list has 3 entries"),
                         (s_mix["unsupported_type_by_type"], s_mix["unsupported_type_total"], RP.reason_class("UNSUPPORTED_TYPE ALCH"), RP.reason_class("UNKNOWN_MASTER Gone.esp"), RP.reason_class("merged list has 3 entries")))

class EvidenceAndOutput(unittest.TestCase):
    def test_evidence_and_output_round_trip(self):
        with tempfile.TemporaryDirectory(prefix="t12e-") as raw:
            d = Path(raw)
            write = lambda n, obj: (p := d / n, p.write_text(json.dumps(obj), encoding="utf-8"))[0]
            rep0 = RP.build_report(result([]), paths={"skse": d / "absent.json"})
            self.assertTrue(all(rep0["evidence"][k] == {"status": "NOT_PRESENT"} for k in ("skse", "priority_inversions", "black_face")))
            ev_skse = RP.build_report(result([]), paths={"skse": write("skse.json", {"schema": "modops.skse-scan.v1", "incompatible": [{"mod": "M", "dll": "a.dll", "status": "X", "reason": "R", "extra": 1}], "duplicates": [{"dll": "b.dll"}, {"dll": "c.dll"}], "would_disable": []})})["evidence"]["skse"]
            self.assertEqual(("PRESENT", 1, [{"mod": "M", "dll": "a.dll", "status": "X", "reason": "R"}], 2), (ev_skse["status"], ev_skse["dll_conflicts"], ev_skse["dll_conflict_rows"], ev_skse["duplicates"]))
            self.assertEqual({"status": "MALFORMED", "field": "incompatible"}, RP.build_report(result([]), paths={"skse": write("bad_skse.json", {"incompatible": 5, "duplicates": [], "would_disable": []})})["evidence"]["skse"])
            ev_pi = RP.build_report(result([]), paths={"conflicts": write("conflicts.json", {"unexpected_file_wins": 1, "file_overrides": [{"file": "meshes/a.nif", "winner": "X", "expected_winner": "Y", "unexpected": True}, {"file": "meshes/b.nif", "winner": "X", "expected_winner": None, "unexpected": False}]})})["evidence"]["priority_inversions"]
            self.assertEqual((1, [{"file": "meshes/a.nif", "winner": "X", "expected_winner": "Y"}]), (ev_pi["priority_inversions"], ev_pi["rows"]))
            self.assertEqual({"status": "MALFORMED", "field": "file_overrides"}, RP.build_report(result([]), paths={"conflicts": write("bad_c.json", {"file_overrides": "none"})})["evidence"]["priority_inversions"])
            ev_bf = RP.build_report(result([]), paths={"black_face": write("t4.json", [{"edid": "A", "form": "x.esm:00000001", "winner": "W"}, {"edid": "B", "form": "x.esm:00000002", "winner": "W"}])})["evidence"]["black_face"]
            self.assertEqual({"status": "PRESENT", "black_face_candidates": 2, "rows": ev_bf["rows"]}, ev_bf)
            (d / "broken.json").write_text("{not json", encoding="utf-8")
            self.assertEqual({"status": "NOT_PRESENT"}, RP.build_report(result([]), paths={"skse": d / "broken.json"})["evidence"]["skse"])
            rep = RP.build_report(result([rec("ARMO a.esp:000100", "ARMO", R.KEPT, [(R.KEPT, "WINNER_EQUAL_ONLY", "")])]))
            text = RP.write_report(d / "nested" / RP.REPORT_NAME, rep).read_text(encoding="utf-8")
            self.assertEqual((json.loads(json.dumps(rep)), True, RP.SCHEMA, "ARMO skyrim.esm:0012AB"), (json.loads(text), text.endswith("\n"), json.loads(text)["schema"], RP.label_of("ARMO", "skyrim.esm", 0x12AB)))

if __name__ == "__main__":
    unittest.main()
