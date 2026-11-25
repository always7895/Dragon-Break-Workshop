"""P3-T12e: the residual conflict report, written as modops-conflict-report.json.

Input is the result of modops_conflict_patch.run (its analysis, written items, skips and verified
no-change labels) plus the existing evidence reports (SKSE scan, conflicts report, T4 black-face
list). Nothing is parsed here and nothing is changed: the patch, the profile and the human sign-off
stay as they are.
"""
import collections
import json
from pathlib import Path

import modops_conflict_patch as P
import modops_conflict_rules as R
from modops_shared import atomic_replace_bytes

SCHEMA = "modops.conflict-report.v1"
VERSION = 2
REPORT_NAME = "modops-conflict-report.json"
CLASSES = (R.RESOLVED, R.FORWARD_TAGGED, R.FORWARD_A, R.KEPT, R.NEEDS_PATCH)
REASON_CLASS_CLASSES = frozenset({R.RESOLVED, R.KEPT, R.NEEDS_PATCH})
GAMEPLAY_CRITICAL = frozenset({"NPC_", "CELL", "LVLI", "LVLN", "CONT", "FACT", "RACE"})
LVL_TYPES = frozenset(t.decode() for t in P.LVL_TYPES)
PLACED_TYPES = frozenset({"REFR", "ACHR", "ACRE", "PGRE", "PMIS", "PARW", "PBAR", "PBEA", "PCON",
                          "PFLA", "PHZD"})
NAVM_TYPES = frozenset({"NAVM", "NAVI"})
# NEEDS_PATCH reason -> reason class of the report (the placed and NAVM classes come from the type).
REASON_CATEGORY = {
    "VMAD_REPORT_ONLY": "vmad_scripts",
    "TAG_GROUP_DEFERRED": "deferred_tags",
    "B_BOTH_CHANGED": "untagged_both_changed",
    "A_GROUP_NOT_WHITELISTED": "untagged_not_whitelisted",
}
WINNER_MASTERS_LOSER = "WINNER_MASTERS_LOSER"  # a KEPT row reason, reported beside the NEEDS_PATCH causes


def label_of(rtype, origin, object_id):
    """The record label the analysis and the skip lists share: "TYPE origin:FORMID6"."""
    return f"{rtype} {origin}:{object_id:06X}"


def written_labels(parts):
    """Labels of every record or leveled row in the written plugins (`parts`; items the partition
    dropped are not written and appear in the skips instead)."""
    labels = set()
    for kind, item in (entry for part in parts for entry in part):
        if kind == "rec":
            labels.add(label_of(item["type"], item["rk"][0], item["rk"][1]))
        elif kind == "lvl":
            labels.add(label_of(item["type"], item["key"][0], item["key"][1]))
    return labels


def reason_class(reason):
    """"UNSUPPORTED_TYPE ALCH" -> "UNSUPPORTED_TYPE"; free text stays whole."""
    token = str(reason).split(" ", 1)[0]
    return token if token == token.upper() else str(reason)


def _record_type(label):
    return label.split(" ", 1)[0]


def skip_table(skipped):
    """Every skipped record by type and reason class; gameplay-critical types flagged."""
    by_type = collections.defaultdict(lambda: {"count": 0, "by_reason": collections.Counter()})
    by_reason, detail = collections.Counter(), collections.Counter()
    for row in skipped:
        rtype = _record_type(row["record"])
        rclass = reason_class(row["reason"])
        by_type[rtype]["count"] += 1
        by_type[rtype]["by_reason"][rclass] += 1
        by_reason[rclass] += 1
        detail[row["reason"]] += 1
    types = {}
    for rtype in sorted(by_type):
        info = by_type[rtype]
        types[rtype] = {"count": info["count"], "gameplay_critical": rtype in GAMEPLAY_CRITICAL,
                        "by_reason": dict(sorted(info["by_reason"].items()))}
    # only the UNSUPPORTED_TYPE skips of each type, so a type with other reasons is not overcounted
    unsupported = {t: v["by_reason"]["UNSUPPORTED_TYPE"] for t, v in types.items()
                   if "UNSUPPORTED_TYPE" in v["by_reason"]}
    return {"total": len(skipped), "by_type": types, "by_reason": dict(sorted(by_reason.items())),
            "by_reason_detail": dict(sorted(detail.items())),
            "unsupported_type_by_type": dict(sorted(unsupported.items())),
            "unsupported_type_total": sum(unsupported.values()),
            "gameplay_critical_total": sum(v["count"] for v in types.values() if v["gameplay_critical"])}


def needs_patch_table(records, group_notes):
    """NEEDS_PATCH records by record type and reason class (a record counts once per class it has)."""
    needs = [r for r in records if r["class"] == R.NEEDS_PATCH]
    by_type, by_category, by_row, by_sub, co_kept = (collections.Counter(), collections.Counter(),
                                                     collections.Counter(), collections.Counter(),
                                                     collections.Counter())
    for rec in needs:
        rtype = rec["type"]
        by_type[rtype] += 1
        categories = set()
        if rtype in NAVM_TYPES:
            categories.add("navm")
        if rtype in PLACED_TYPES:
            categories.add("placed_references")
        if any(reason == WINNER_MASTERS_LOSER for _c, reason, _s in rec["reasons"]):
            co_kept[WINNER_MASTERS_LOSER] += 1  # per record, like the other counts
        for cls, reason, sub in rec["reasons"]:
            by_row[f"{cls}|{reason}"] += 1
            if cls == R.NEEDS_PATCH:
                if reason in REASON_CATEGORY:
                    categories.add(REASON_CATEGORY[reason])
                if reason == "TAG_GROUP_DEFERRED" or reason == "VMAD_REPORT_ONLY":
                    by_sub[f"{reason}|{sub}"] += 1
        for cat in categories:
            by_category[cat] += 1
    return {"records": len(needs), "by_type": dict(sorted(by_type.items())),
            "by_reason_class": dict(sorted(by_category.items())),
            "co_occurring_kept_reasons": dict(sorted(co_kept.items())),
            "rows_in_needs_patch_records": dict(sorted(by_row.items())),
            "by_subrecord": dict(sorted(by_sub.items())),
            "group_notes": dict(sorted(collections.Counter(n["reason"] for n in group_notes).items()))}


def classify_records(records, written, skipped_labels, no_change_labels):
    """Each conflict record is exactly one of:
    PATCHED (written), SKIPPED (a build skip with a reason), NO_CHANGE (the build verified its
    forwards equal the winner), REASON_CLASS (no forward; a class with reasons),
    DROPPED_BY_BUILD (forwarded, but neither written, skipped nor verified: unclassified) or
    UNCLASSIFIED. Returns (counts, labels by bucket, patched records that keep NEEDS_PATCH rows)."""
    counts = collections.Counter()
    buckets = collections.defaultdict(list)
    residual = 0
    for rec in records:
        label = rec["label"]
        if label in written:
            bucket = "PATCHED"
            if rec["class"] == R.NEEDS_PATCH:
                residual += 1
        elif label in skipped_labels:
            bucket = "SKIPPED"
        elif label in no_change_labels:
            bucket = "NO_CHANGE"
        elif rec["forwards"]:
            bucket = "DROPPED_BY_BUILD"
        elif rec["class"] in REASON_CLASS_CLASSES and rec["reasons"]:
            bucket = "REASON_CLASS"
        else:
            bucket = "UNCLASSIFIED"
        counts[bucket] += 1
        if bucket in ("DROPPED_BY_BUILD", "UNCLASSIFIED"):
            buckets[bucket].append(label)
    return counts, {k: sorted(v) for k, v in buckets.items()}, residual


def evidence(paths):
    """Other evidence from existing reports. A missing or unreadable file is NOT_PRESENT, never a pass;
    a file whose fields have the wrong type is MALFORMED."""
    paths = paths or {}
    out = {}
    out["skse"] = _skse(_load_json(paths.get("skse")))
    out["priority_inversions"] = _inversions(_load_json(paths.get("conflicts")))
    out["black_face"] = _black_face(_load_json(paths.get("black_face")))
    return out


def _load_json(path):
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _field_list(data, key):
    """(ok, list): a missing field is an empty list; a field of another type is not ok."""
    value = data.get(key)
    if value is None:
        return True, []
    return (True, value) if isinstance(value, list) else (False, None)


def _skse(data):
    if not isinstance(data, dict):
        return {"status": "NOT_PRESENT"}
    fields = {}
    for key in ("incompatible", "duplicates", "would_disable"):
        ok, value = _field_list(data, key)
        if not ok:
            return {"status": "MALFORMED", "field": key}
        fields[key] = value
    rows = [{k: row.get(k) for k in ("mod", "dll", "status", "reason")}
            for row in fields["incompatible"] if isinstance(row, dict)]
    return {"status": "PRESENT", "schema": data.get("schema"), "dll_conflicts": len(rows),
            "dll_conflict_rows": rows[:50], "duplicates": len(fields["duplicates"]),
            "would_disable": len(fields["would_disable"])}


def _inversions(data):
    if not isinstance(data, dict):
        return {"status": "NOT_PRESENT"}
    ok, overrides = _field_list(data, "file_overrides")
    if not ok:
        return {"status": "MALFORMED", "field": "file_overrides"}
    flagged = [f for f in overrides if isinstance(f, dict) and f.get("unexpected")]
    return {"status": "PRESENT", "priority_inversions": len(flagged),
            "reported_unexpected_file_wins": data.get("unexpected_file_wins"),
            "rows": [{"file": f.get("file"), "winner": f.get("winner"),
                      "expected_winner": f.get("expected_winner")} for f in flagged[:50]]}


def _black_face(data):
    if not isinstance(data, list):
        return {"status": "NOT_PRESENT"}
    rows = [{"edid": r.get("edid"), "form": r.get("form"), "winner": r.get("winner")}
            for r in data if isinstance(r, dict)]
    return {"status": "PRESENT", "black_face_candidates": len(rows), "rows": rows[:50]}


def build_report(result, *, paths=None):
    """The report dict for a modops_conflict_patch.run result. `paths` maps "skse", "conflicts"
    and "black_face" to the existing evidence files (absent keys are NOT_PRESENT)."""
    analysis = result["analysis"]
    records, errors = analysis["records"], analysis["errors"]
    classes = {cls: int(analysis["classes"].get(cls, 0)) for cls in CLASSES}
    classes_sum = sum(classes.values())
    invariant = not errors and classes_sum == analysis["conflict_records"] == len(records)
    written = written_labels(result["parts"])
    skipped = result["skipped"]
    skipped_labels = {row["record"] for row in skipped}
    no_change = set(result.get("no_change", []))
    counts, buckets, residual = classify_records(records, written, skipped_labels, no_change)
    fixes = collections.Counter(row["status"] for row in result.get("vmad_fixes", []))
    vmad_fix = {"configured": len(result.get("vmad_fixes", [])), "statuses": dict(sorted(fixes.items())),
                "applied_records": sorted(row["record"] for row in result.get("vmad_fixes", [])
                                          if row["status"] == P.FIX_APPLIED),
                "skipped": [{"record": row["record"], "reason": row.get("reason", "")}
                            for row in result.get("vmad_fixes", []) if row["status"] == P.FIX_SKIPPED]}
    vmad_fix["invariant"] = sum(fixes.values()) == vmad_fix["configured"] and not vmad_fix["skipped"]
    vmad_fix["reason"] = "" if vmad_fix["invariant"] else (
        "VMAD_FIX_SKIPPED: " + "; ".join(f"{r['record']} {r['reason']}" for r in vmad_fix["skipped"])
        if vmad_fix["skipped"] else "VMAD_FIX_STATUS_COUNT_MISMATCH")
    unclassified = counts["UNCLASSIFIED"] + counts["DROPPED_BY_BUILD"] + len(errors)
    no_change_build = int(result["skip_reasons"].get("NO_CHANGE", 0))
    no_change_leveled = sum(1 for label in no_change if _record_type(label) in LVL_TYPES)
    no_change_matches = (len(no_change) == no_change_build == counts["NO_CHANGE"]
                         and no_change_leveled == 0)
    skips = skip_table(skipped)
    report = {
        "schema": SCHEMA, "version": VERSION,
        "totals": {"conflict_records": analysis["conflict_records"], "classes": classes,
                   "classes_sum": classes_sum, "invariant": invariant,
                   R.VMAD_FIX: vmad_fix},
        "classification": {"unclassified": unclassified, "patched": counts["PATCHED"],
                           "patched_with_residual_needs_patch": residual,
                           "skipped": counts["SKIPPED"], "reason_class": counts["REASON_CLASS"],
                           "no_change": counts["NO_CHANGE"], "no_change_build": no_change_build,
                           "no_change_matches_build": no_change_matches,
                           "dropped_by_build": counts["DROPPED_BY_BUILD"],
                           "dropped_by_build_labels": buckets.get("DROPPED_BY_BUILD", []),
                           "uncategorised_labels": buckets.get("UNCLASSIFIED", []),
                           "errors": len(errors),
                           "ok": invariant and unclassified == 0 and no_change_matches and vmad_fix["invariant"]},
        "needs_patch": needs_patch_table(records, result["group_notes"]),
        "skips": skips,
        "evidence": evidence(paths),
        "written": {"records": len(written), "plugins": len(result["parts"]),
                    "dropped_by_partition": sum(
                        1 for s in skipped if s["reason"].startswith(("UNKNOWN_MASTER", "MORE_THAN")))},
    }
    return report


def write_report(path, report):
    """Write the report atomically as sorted, indented UTF-8 JSON."""
    data = json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n"
    atomic_replace_bytes(Path(path), data, make_parents=True)
    return Path(path)
