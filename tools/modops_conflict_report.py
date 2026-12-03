"""P3-T12e: the residual conflict report, written as modops-conflict-report.json."""
import collections
from pathlib import Path
import modops_conflict_patch as P
import modops_conflict_rules as R
from modops_shared import read_json_or, write_json
SCHEMA, VERSION, REPORT_NAME = "modops.conflict-report.v1", 2, "modops-conflict-report.json"
CLASSES = (R.RESOLVED, R.FORWARD_TAGGED, R.FORWARD_A, R.KEPT, R.NEEDS_PATCH)
REASON_CLASS_CLASSES = frozenset({R.RESOLVED, R.KEPT, R.NEEDS_PATCH})
GAMEPLAY_CRITICAL = frozenset({"NPC_", "CELL", "LVLI", "LVLN", "CONT", "FACT", "RACE"})
LVL_TYPES = frozenset(t.decode() for t in P.LVL_TYPES)
PLACED_TYPES = frozenset({"REFR", "ACHR", "ACRE", "PGRE", "PMIS", "PARW", "PBAR", "PBEA", "PCON", "PFLA", "PHZD"})
NAVM_TYPES = frozenset({"NAVM", "NAVI"})
REASON_CATEGORY = {"VMAD_REPORT_ONLY": "vmad_scripts", "TAG_GROUP_DEFERRED": "deferred_tags", "B_BOTH_CHANGED": "untagged_both_changed", "A_GROUP_NOT_WHITELISTED": "untagged_not_whitelisted"}
WINNER_MASTERS_LOSER = "WINNER_MASTERS_LOSER"
def label_of(rtype, origin, object_id): return f"{rtype} {origin}:{object_id:06X}"
def _record_type(label): return label.split(" ", 1)[0]
def written_labels(parts): return {label_of(it["type"], *(it["rk"][:2] if k == "rec" else it["key"])) for part in parts for k, it in part if k in ("rec", "lvl")}
def reason_class(reason): return token if (token := str(reason).split(" ", 1)[0]) == token.upper() else str(reason)
def skip_table(skipped):
    by_type = collections.defaultdict(lambda: {"count": 0, "by_reason": collections.Counter()})
    by_reason, detail = collections.Counter(), collections.Counter()
    for row in skipped:
        rt, rc = _record_type(row["record"]), reason_class(row["reason"])
        by_type[rt]["count"] += 1
        by_type[rt]["by_reason"][rc] += 1
        by_reason[rc] += 1
        detail[row["reason"]] += 1
    types = {rt: {"count": i["count"], "gameplay_critical": rt in GAMEPLAY_CRITICAL, "by_reason": dict(sorted(i["by_reason"].items()))} for rt, i in sorted(by_type.items())}
    unsup = {t: v["by_reason"]["UNSUPPORTED_TYPE"] for t, v in types.items() if "UNSUPPORTED_TYPE" in v["by_reason"]}
    return {"total": len(skipped), "by_type": types, "by_reason": dict(sorted(by_reason.items())), "by_reason_detail": dict(sorted(detail.items())), "unsupported_type_by_type": dict(sorted(unsup.items())), "unsupported_type_total": sum(unsup.values()), "gameplay_critical_total": sum(v["count"] for v in types.values() if v["gameplay_critical"])}
def needs_patch_table(records, group_notes):
    needs = [r for r in records if r["class"] == R.NEEDS_PATCH]
    by_type, by_cat, by_row, by_sub, co_kept = (collections.Counter() for _ in range(5))
    for rec in needs:
        rt, cats = rec["type"], set()
        by_type[rt] += 1
        if rt in NAVM_TYPES: cats.add("navm")
        if rt in PLACED_TYPES: cats.add("placed_references")
        if any(reason == WINNER_MASTERS_LOSER for _c, reason, _s in rec["reasons"]): co_kept[WINNER_MASTERS_LOSER] += 1
        for cls, reason, sub in rec["reasons"]:
            by_row[f"{cls}|{reason}"] += 1
            if cls == R.NEEDS_PATCH:
                if reason in REASON_CATEGORY: cats.add(REASON_CATEGORY[reason])
                if reason in ("TAG_GROUP_DEFERRED", "VMAD_REPORT_ONLY"): by_sub[f"{reason}|{sub}"] += 1
        for c in cats: by_cat[c] += 1
    return {"records": len(needs), "by_type": dict(sorted(by_type.items())), "by_reason_class": dict(sorted(by_cat.items())), "co_occurring_kept_reasons": dict(sorted(co_kept.items())), "rows_in_needs_patch_records": dict(sorted(by_row.items())), "by_subrecord": dict(sorted(by_sub.items())), "group_notes": dict(sorted(collections.Counter(n["reason"] for n in group_notes).items()))}
def classify_records(records, written, skipped_labels, no_change_labels):
    counts, buckets, residual = collections.Counter(), collections.defaultdict(list), 0
    for rec in records:
        lbl = rec["label"]
        if lbl in written:
            bucket = "PATCHED"
            residual += rec["class"] == R.NEEDS_PATCH
        elif lbl in skipped_labels: bucket = "SKIPPED"
        elif lbl in no_change_labels: bucket = "NO_CHANGE"
        elif rec["forwards"]: bucket = "DROPPED_BY_BUILD"
        elif rec["class"] in REASON_CLASS_CLASSES and rec["reasons"]: bucket = "REASON_CLASS"
        else: bucket = "UNCLASSIFIED"
        counts[bucket] += 1
        if bucket in ("DROPPED_BY_BUILD", "UNCLASSIFIED"): buckets[bucket].append(lbl)
    return counts, {k: sorted(v) for k, v in buckets.items()}, residual
def _load_json(path): return read_json_or(Path(path)) if path else None
def _field_list(data, key): return (True, []) if (v := data.get(key)) is None else ((True, v) if isinstance(v, list) else (False, None))
def _skse(data):
    if not isinstance(data, dict): return {"status": "NOT_PRESENT"}
    fields = {}
    for k in ("incompatible", "duplicates", "would_disable"):
        if not (res := _field_list(data, k))[0]: return {"status": "MALFORMED", "field": k}
        fields[k] = res[1]
    rows = [{k: r.get(k) for k in ("mod", "dll", "status", "reason")} for r in fields["incompatible"] if isinstance(r, dict)]
    return {"status": "PRESENT", "schema": data.get("schema"), "dll_conflicts": len(rows), "dll_conflict_rows": rows[:50], "duplicates": len(fields["duplicates"]), "would_disable": len(fields["would_disable"])}
def _inversions(data):
    if not isinstance(data, dict): return {"status": "NOT_PRESENT"}
    if not (res := _field_list(data, "file_overrides"))[0]: return {"status": "MALFORMED", "field": "file_overrides"}
    flagged = [f for f in res[1] if isinstance(f, dict) and f.get("unexpected")]
    return {"status": "PRESENT", "priority_inversions": len(flagged), "reported_unexpected_file_wins": data.get("unexpected_file_wins"), "rows": [{k: f.get(k) for k in ("file", "winner", "expected_winner")} for f in flagged[:50]]}
def _black_face(data):
    if not isinstance(data, list): return {"status": "NOT_PRESENT"}
    rows = [{k: r.get(k) for k in ("edid", "form", "winner")} for r in data if isinstance(r, dict)]
    return {"status": "PRESENT", "black_face_candidates": len(rows), "rows": rows[:50]}
def evidence(paths): return {"skse": _skse(_load_json((paths or {}).get("skse"))), "priority_inversions": _inversions(_load_json((paths or {}).get("conflicts"))), "black_face": _black_face(_load_json((paths or {}).get("black_face")))}
def build_report(result, *, paths=None):
    a = result["analysis"]
    records, errors = a["records"], a["errors"]
    classes = {cls: int(a["classes"].get(cls, 0)) for cls in CLASSES}
    classes_sum = sum(classes.values())
    invariant = not errors and classes_sum == a["conflict_records"] == len(records)
    written, skipped, no_change = written_labels(result["parts"]), result["skipped"], set(result.get("no_change", []))
    counts, buckets, residual = classify_records(records, written, {r["record"] for r in skipped}, no_change)
    vrows = result.get("vmad_fixes", [])
    fixes = collections.Counter(r["status"] for r in vrows)
    vmad_fix = {"configured": len(vrows), "statuses": dict(sorted(fixes.items())), "applied_records": sorted(r["record"] for r in vrows if r["status"] == P.FIX_APPLIED), "skipped": [{"record": r["record"], "reason": r.get("reason", "")} for r in vrows if r["status"] == P.FIX_SKIPPED]}
    vmad_fix["invariant"] = sum(fixes.values()) == vmad_fix["configured"] and not vmad_fix["skipped"]
    vmad_fix["reason"] = "" if vmad_fix["invariant"] else ("VMAD_FIX_SKIPPED: " + "; ".join(f"{r['record']} {r['reason']}" for r in vmad_fix["skipped"]) if vmad_fix["skipped"] else "VMAD_FIX_STATUS_COUNT_MISMATCH")
    unclassified, no_change_build = counts["UNCLASSIFIED"] + counts["DROPPED_BY_BUILD"] + len(errors), int(result["skip_reasons"].get("NO_CHANGE", 0))
    no_change_matches = len(no_change) == no_change_build == counts["NO_CHANGE"] and not any(_record_type(l) in LVL_TYPES for l in no_change)
    return {"schema": SCHEMA, "version": VERSION, "totals": {"conflict_records": a["conflict_records"], "classes": classes, "classes_sum": classes_sum, "invariant": invariant, R.VMAD_FIX: vmad_fix},
            "classification": {"unclassified": unclassified, "patched": counts["PATCHED"], "patched_with_residual_needs_patch": residual, "skipped": counts["SKIPPED"], "reason_class": counts["REASON_CLASS"], "no_change": counts["NO_CHANGE"], "no_change_build": no_change_build, "no_change_matches_build": no_change_matches, "dropped_by_build": counts["DROPPED_BY_BUILD"], "dropped_by_build_labels": buckets.get("DROPPED_BY_BUILD", []), "uncategorised_labels": buckets.get("UNCLASSIFIED", []), "errors": len(errors), "ok": invariant and unclassified == 0 and no_change_matches and vmad_fix["invariant"]},
            "needs_patch": needs_patch_table(records, result["group_notes"]), "skips": skip_table(skipped), "evidence": evidence(paths),
            "written": {"records": len(written), "plugins": len(result["parts"]), "dropped_by_partition": sum(1 for s in skipped if s["reason"].startswith(("UNKNOWN_MASTER", "MORE_THAN")))}}
def write_report(path, report): return p if (write_json(p := Path(path), report, indent=1) or True) else p
