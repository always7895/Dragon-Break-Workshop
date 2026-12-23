"""P3-T12b-0: pure rules that decide how one conflict group is resolved."""
import collections, operator
import modops_bashtags as bashtags
NEEDS_PATCH, FORWARD_TAGGED, FORWARD_A, KEPT, RESOLVED, VMAD_FIX = "NEEDS_PATCH", "FORWARD_TAGGED", "FORWARD_A", "KEPT", "RESOLVED", "VMAD_FIX"
RECORD_CLASS_ORDER = (NEEDS_PATCH, FORWARD_TAGGED, FORWARD_A, KEPT)
WHITELIST_TAGS = tuple(sorted({real for names in bashtags.PHASE1_TAGS.values() for real in names if bashtags.TAG_FACTS.get(real, {}).get("phase1") in ("SAFE", "SAFE_IF")}))
PARTIAL_TAG_WHOLE_SUBRECORDS = {"C.Climate": frozenset({"XCCM"})}
NEVER_WHOLE = frozenset({("CELL", "DATA")})
SET_SUBRECORDS = frozenset({"CNTO", "COED", "XCLR", "KWDA", "SPLO", "PKID", "PRKR", "PRKZ", "LVLO", "SNAM"})
NAMES_TEXT, SCRIPTS = frozenset({"FULL", "DESC", "EDID"}), frozenset({"VMAD"})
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
def resolve_a(winner, differing, masters, position):
    """(loser to forward or None, reason): the last one in load order; a loser that another loser builds on never comes last."""
    pool = [p for p in differing if p not in masters.get(winner, frozenset())]
    return max(pool, key=position.__getitem__, default=None), "LAST_IN_LOAD_ORDER" if len(pool) > 1 else "SINGLE_LOSER"
def classify_group(record_type, subrecord, winner, kind, rows, masters, position, group_whitelisted=None):
    if group_whitelisted is None: group_whitelisted = whitelisted(record_type, subrecord)
    own, out, untagged_a = masters.get(winner, frozenset()), {}, []
    for loser, row in rows.items():
        newer = row.get("newer")  # a master of the winner that loads after this loser set the winner's value
        if loser in own: out[loser] = (KEPT, "WINNER_MASTERS_LOSER")
        elif subrecord in SCRIPTS: out[loser] = (NEEDS_PATCH, "VMAD_REPORT_ONLY")
        elif row["tagged"] and row.get("tag_whitelisted", False) and not newer: out[loser] = (FORWARD_TAGGED, "TAG")
        elif subrecord in NAMES_TEXT: out[loser] = (NEEDS_PATCH, "TAG_GROUP_DEFERRED") if row["tagged"] else (KEPT, "NAMES_TEXT_WITHOUT_TAG")
        elif kind == "A" and not newer: untagged_a.append(loser)
        elif row["tagged"] and not newer: out[loser] = (NEEDS_PATCH, "TAG_GROUP_DEFERRED")
        elif group_whitelisted and subrecord in SET_SUBRECORDS and row.get("pure_add"): out[loser] = (FORWARD_A, "B_PURE_ADDITION")
        else: out[loser] = (NEEDS_PATCH, "B_BOTH_CHANGED")
    if untagged_a:
        if not group_whitelisted:
            for loser in untagged_a: out[loser] = (NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED")
        else:
            pick, reason = resolve_a(winner, untagged_a, masters, position)
            for loser in untagged_a: out[loser] = (FORWARD_A, reason) if loser == pick else (KEPT, "SUPERSEDED_BY_OTHER_LOSER")
    return out
def record_class(row_classes):
    present = set(row_classes)
    return next((n for n in RECORD_CLASS_ORDER if n in present), KEPT)
