"""P3-T12b-0: pure rules that decide how one conflict group is resolved."""
from __future__ import annotations
import collections, operator
import modops_bashtags as bashtags
NEEDS_PATCH, FORWARD_TAGGED, FORWARD_A, KEPT, RESOLVED, VMAD_FIX = "NEEDS_PATCH", "FORWARD_TAGGED", "FORWARD_A", "KEPT", "RESOLVED", "VMAD_FIX"
RECORD_CLASS_ORDER = (NEEDS_PATCH, FORWARD_TAGGED, FORWARD_A, KEPT)
WHITELIST_TAGS = tuple(sorted({real for names in bashtags.PHASE1_TAGS.values() for real in names if bashtags.TAG_FACTS.get(real, {}).get("phase1") in ("SAFE", "SAFE_IF")}))
PARTIAL_TAG_WHOLE_SUBRECORDS = {"C.Climate": frozenset({"XCCM"})}
NEVER_WHOLE = frozenset({("CELL", "DATA")})
SET_SUBRECORDS = frozenset({"CNTO", "COED", "XCLR", "KWDA", "SPLO", "PKID", "PRKR", "PRKZ", "LVLO", "SNAM"})
NAMES_TEXT, SCRIPTS = frozenset({"FULL", "DESC"}), frozenset({"VMAD"})
def whitelisted(record_type, subrecord, tag_names=None):
    rtype = record_type.decode() if isinstance(record_type, bytes) else str(record_type)
    sub = subrecord.decode() if isinstance(subrecord, bytes) else str(subrecord)
    if sub.startswith("~") or (rtype, sub) in NEVER_WHOLE: return False
    wanted = WHITELIST_TAGS if tag_names is None else [t for t in WHITELIST_TAGS if t in {x for n in tag_names for x in bashtags.TAG_ALIASES.get(n, [n])}]
    for tag in bashtags.tags_covering(rtype, sub, wanted):
        if bashtags.TAG_FACTS[tag]["partial_subrecord"] and sub not in PARTIAL_TAG_WHOLE_SUBRECORDS.get(tag, ()): continue
        if not any(bashtags.TAG_FACTS[o]["partial_subrecord"] and sub not in PARTIAL_TAG_WHOLE_SUBRECORDS.get(o, ()) for o in bashtags.tags_covering(rtype, sub, list(bashtags.TAG_COVERAGE)) if o in bashtags.TAG_FACTS):
            return True
    return False
def base_plugin(plugin, holders, masters, position):
    own = masters.get(plugin, frozenset())
    earlier = [p for p in holders if p != plugin and p in own and position[p] < position[plugin]]
    return max(earlier, key=position.__getitem__) if earlier else holders[0]
def untagged_kind(winner_value, winner_base_value, equal=operator.eq): return "A" if equal(winner_value, winner_base_value) else "B"
def pure_addition(loser_items, loser_base_items, winner_items):
    loser, base, winner = set(loser_items), set(loser_base_items), set(winner_items)
    return loser > base and not (base - loser) and bool((loser - base) - winner)
class Resolution(collections.namedtuple("Resolution", "loser reason logged skipped superseded")): __slots__ = ()
def resolve_a(winner, differing, masters, position, values=None):
    own = masters.get(winner, frozenset())
    skipped = tuple(sorted((p for p in differing if p in own), key=position.__getitem__))
    if not (pool := [p for p in differing if p not in own]): return Resolution(None, "WINNER_MASTERS_ALL", False, skipped, ())
    superseded = {p for p in pool if any(p != q and p in masters.get(q, frozenset()) for q in pool)}
    pool = [p for p in pool if p not in superseded]
    pick = max(pool, key=position.__getitem__)
    logged = (len(pool) if values is None else len({values.get(p) for p in pool})) > 1
    reason = "UNRELATED_LAST_IN_LOAD_ORDER" if logged else ("MASTERING_LOSER_WINS" if superseded else ("SINGLE_LOSER" if len(pool) == 1 else "SAME_VALUE_LAST_IN_LOAD_ORDER"))
    dropped = tuple(sorted((p for p in pool if p != pick), key=position.__getitem__)) + tuple(sorted(superseded, key=position.__getitem__))
    return Resolution(pick, reason, logged, skipped, dropped)
def classify_group(record_type, subrecord, winner, kind, rows, masters, position, group_whitelisted=None):
    if group_whitelisted is None: group_whitelisted = whitelisted(record_type, subrecord)
    own, out, untagged_a = masters.get(winner, frozenset()), {}, []
    for loser, row in rows.items():
        if loser in own: out[loser] = (KEPT, "WINNER_MASTERS_LOSER")
        elif subrecord in SCRIPTS: out[loser] = (NEEDS_PATCH, "VMAD_REPORT_ONLY")
        elif row["tagged"]: out[loser] = (FORWARD_TAGGED, "TAG") if row.get("tag_whitelisted", False) else (NEEDS_PATCH, "TAG_GROUP_DEFERRED")
        elif subrecord in NAMES_TEXT: out[loser] = (KEPT, "NAMES_TEXT_WITHOUT_TAG")
        elif kind == "A": untagged_a.append(loser)
        elif group_whitelisted and subrecord in SET_SUBRECORDS and row.get("pure_add"): out[loser] = (FORWARD_A, "B_PURE_ADDITION")
        else: out[loser] = (NEEDS_PATCH, "B_BOTH_CHANGED")
    if untagged_a:
        if not group_whitelisted:
            for loser in untagged_a: out[loser] = (NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED")
        else:
            vals = {L: rows[L].get("value") for L in untagged_a} if any("value" in rows[L] for L in untagged_a) else None
            res = resolve_a(winner, untagged_a, masters, position, vals)
            for loser in untagged_a: out[loser] = (FORWARD_A, res.reason) if loser == res.loser else (KEPT, "SUPERSEDED_BY_OTHER_LOSER")
    return out
def record_class(row_classes):
    present = set(row_classes)
    return next((n for n in RECORD_CLASS_ORDER if n in present), KEPT)
def deletion_status(holders, masters, position):
    ordered = sorted(holders, key=lambda h: position[h[0]])
    winner, winner_deleted = ordered[-1]
    if winner_deleted: return "FINAL", []
    if not (deleters := [p for p, deleted in ordered if deleted]): return "NONE", []
    return ("MASKED_REORDERABLE" if [p for p in deleters if p not in masters.get(winner, frozenset())] else "MASKED_STABLE"), deleters
