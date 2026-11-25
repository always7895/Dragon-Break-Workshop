"""P3-T12b-0: pure rules that decide how one conflict group is resolved.

No file access and no plugin parsing here: callers pass already normalised values and master sets.
T12b-3 (the forwarding rules) must use exactly these functions, so the measurement and the build
cannot drift apart.

Vocabulary
- A conflict record has a defining master, then overriders in load order. `holders` is that list of
  plugin keys (lower-case names) in load order, defining master first.
- The winner is the last non-generated holder.
- The base of a plugin is the latest earlier holder inside that plugin's own direct master set (the
  last of its masters, in load order, that holds the record). The defining master is the fallback.
- A group is one subrecord tag of one record (or the header flags).
- Untagged (a): the winner's group equals the winner's base. The winner carried an old value.
- Untagged (b): the winner changed the group too (both changed).
"""
from __future__ import annotations

import collections
import operator

import modops_bashtags as bashtags

# Row classes. A record takes the first class (in this order) that any of its rows has.
NEEDS_PATCH = "NEEDS_PATCH"
FORWARD_TAGGED = "FORWARD_TAGGED"
FORWARD_A = "FORWARD_A"
KEPT = "KEPT"
RESOLVED = "RESOLVED"
VMAD_FIX = "VMAD_FIX"  # E15: a record written only to add missing VMAD Object properties (config/vmad-fixes.json)
RECORD_CLASS_ORDER = (NEEDS_PATCH, FORWARD_TAGGED, FORWARD_A, KEPT)

# Phase 1 whitelist: built from TAG_FACTS, never written by hand. A Wrye Bash tag is on it when it
# is named in PHASE1_TAGS and its verified verdict is SAFE or SAFE_IF (C.Water is UNSAFE, so it is
# out; C.Light is verified SAFE, so it is in).
WHITELIST_TAGS = tuple(sorted({
    real for names in bashtags.PHASE1_TAGS.values() for real in names
    if bashtags.TAG_FACTS.get(real, {}).get("phase1") in ("SAFE", "SAFE_IF")}))
# A tag with partial_subrecord True copies only some fields or one flag of a covered subrecord.
# Only the subrecords listed here are carried whole by such a tag (C.Climate: the XCCM FormID).
PARTIAL_TAG_WHOLE_SUBRECORDS = {"C.Climate": frozenset({"XCCM"})}
# Never forwarded whole, whatever tag covers it: CELL DATA holds unrelated flag bits (interior,
# public, can't travel, water, sky) that several tags own one bit of.
NEVER_WHOLE = frozenset({("CELL", "DATA")})
# Arrays whose order does not matter and whose items may be added without touching the rest.
SET_SUBRECORDS = frozenset({"CNTO", "COED", "XCLR", "KWDA", "SPLO", "PKID", "PRKR", "PRKZ", "LVLO", "SNAM"})
NAMES_TEXT = frozenset({"FULL", "DESC"})
SCRIPTS = frozenset({"VMAD"})


def whitelisted(record_type, subrecord, tag_names=None):
    """True when a whitelisted tag (optionally limited to `tag_names`) carries this whole group.

    A subrecord that any partial_subrecord tag carries only in part is never whitelisted, unless
    PARTIAL_TAG_WHOLE_SUBRECORDS names it for that tag. Header flags are never forwarded.
    """
    rtype = record_type.decode() if isinstance(record_type, bytes) else str(record_type)
    sub = subrecord.decode() if isinstance(subrecord, bytes) else str(subrecord)
    if sub.startswith("~") or (rtype, sub) in NEVER_WHOLE:
        return False
    wanted = WHITELIST_TAGS if tag_names is None else [
        t for t in WHITELIST_TAGS if t in {x for n in tag_names for x in bashtags.TAG_ALIASES.get(n, [n])}]
    for tag in bashtags.tags_covering(rtype, sub, wanted):
        if bashtags.TAG_FACTS[tag]["partial_subrecord"] and sub not in PARTIAL_TAG_WHOLE_SUBRECORDS.get(tag, ()):
            continue
        # another partial tag carrying part of the same subrecord would make a whole copy wrong
        blocked = any(bashtags.TAG_FACTS[other]["partial_subrecord"]
                      and sub not in PARTIAL_TAG_WHOLE_SUBRECORDS.get(other, ())
                      for other in bashtags.tags_covering(rtype, sub, list(bashtags.TAG_COVERAGE))
                      if other in bashtags.TAG_FACTS)
        if not blocked:
            return True
    return False


def base_plugin(plugin, holders, masters, position):
    """Base of `plugin`: the latest earlier holder it masters, else the defining master (holders[0])."""
    own = masters.get(plugin, frozenset())
    earlier = [p for p in holders if p != plugin and p in own and position[p] < position[plugin]]
    if earlier:
        return max(earlier, key=position.__getitem__)
    return holders[0]


def untagged_kind(winner_value, winner_base_value, equal=operator.eq):
    """'A' when the winner's group equals its base (old value carried), else 'B' (both changed)."""
    return "A" if equal(winner_value, winner_base_value) else "B"


def pure_addition(loser_items, loser_base_items, winner_items):
    """True when the loser only added set items its base lacked, and the winner still lacks one."""
    loser, base, winner = set(loser_items), set(loser_base_items), set(winner_items)
    return loser > base and not (base - loser) and bool((loser - base) - winner)


class Resolution(collections.namedtuple("Resolution", "loser reason logged skipped superseded")):
    """Outcome of rule (a) for one group. `loser` is the plugin whose value is forwarded, or None."""
    __slots__ = ()


def resolve_a(winner, differing, masters, position, values=None):
    """Rule (a): pick the loser whose value replaces the winner's old value.

    `differing` are the losers whose group changed relative to their own base and differs from the
    winner's value. A loser the winner masters is skipped (the winner's author saw it). Among the
    rest a loser that another remaining loser masters is dropped (the mastering one wins), then the
    last in load order wins; `logged` is true when the remaining candidates hold more than one
    distinct value (`values`: loser -> hashable value; candidates with the same value as the pick
    do not compete). Without `values` every candidate counts as distinct.
    """
    own = masters.get(winner, frozenset())
    skipped = tuple(sorted((p for p in differing if p in own), key=position.__getitem__))
    pool = [p for p in differing if p not in own]
    if not pool:
        return Resolution(None, "WINNER_MASTERS_ALL", False, skipped, ())
    superseded = {p for p in pool if any(p != q and p in masters.get(q, frozenset()) for q in pool)}
    pool = [p for p in pool if p not in superseded]
    pick = max(pool, key=position.__getitem__)
    if values is None:
        distinct = len(pool)
    else:
        distinct = len({values.get(p) for p in pool})
    logged = distinct > 1
    if logged:
        reason = "UNRELATED_LAST_IN_LOAD_ORDER"
    elif superseded:
        reason = "MASTERING_LOSER_WINS"
    else:
        reason = "SINGLE_LOSER" if len(pool) == 1 else "SAME_VALUE_LAST_IN_LOAD_ORDER"
    dropped = tuple(sorted((p for p in pool if p != pick), key=position.__getitem__)) + tuple(
        sorted(superseded, key=position.__getitem__))
    return Resolution(pick, reason, logged, skipped, dropped)


def classify_group(record_type, subrecord, winner, kind, rows, masters, position, group_whitelisted=None):
    """Class and reason of every lost row of one (record, group).

    `kind` is 'A' or 'B' from `untagged_kind`. `rows` maps loser -> dict(tagged=bool,
    tag_whitelisted=bool, pure_add=bool); rows hold only losers whose group differs from the
    winner's and from their own base. `group_whitelisted` defaults to `whitelisted(...)` and applies
    to untagged rows. Returns {loser: (class, reason)}.
    """
    if group_whitelisted is None:
        group_whitelisted = whitelisted(record_type, subrecord)
    own = masters.get(winner, frozenset())
    out = {}
    untagged_a = []
    for loser, row in rows.items():
        if loser in own:
            out[loser] = (KEPT, "WINNER_MASTERS_LOSER")
        elif subrecord in SCRIPTS:
            out[loser] = (NEEDS_PATCH, "VMAD_REPORT_ONLY")
        elif row["tagged"]:
            if row.get("tag_whitelisted", False):
                out[loser] = (FORWARD_TAGGED, "TAG")
            else:
                out[loser] = (NEEDS_PATCH, "TAG_GROUP_DEFERRED")
        elif subrecord in NAMES_TEXT:
            out[loser] = (KEPT, "NAMES_TEXT_WITHOUT_TAG")
        elif kind == "A":
            untagged_a.append(loser)
        elif group_whitelisted and subrecord in SET_SUBRECORDS and row.get("pure_add"):
            out[loser] = (FORWARD_A, "B_PURE_ADDITION")
        else:
            out[loser] = (NEEDS_PATCH, "B_BOTH_CHANGED")
    if untagged_a:
        if not group_whitelisted:
            for loser in untagged_a:
                out[loser] = (NEEDS_PATCH, "A_GROUP_NOT_WHITELISTED")
        else:
            vals = {L: rows[L].get("value") for L in untagged_a} if any("value" in rows[L] for L in untagged_a) else None
            res = resolve_a(winner, untagged_a, masters, position, vals)
            for loser in untagged_a:
                if loser == res.loser:
                    out[loser] = (FORWARD_A, res.reason)
                else:
                    out[loser] = (KEPT, "SUPERSEDED_BY_OTHER_LOSER")
    return out


def record_class(row_classes):
    """One class per conflict record from its row classes (empty means no lost row: KEPT)."""
    present = set(row_classes)
    for name in RECORD_CLASS_ORDER:
        if name in present:
            return name
    return KEPT


def deletion_status(holders, masters, position):
    """Is a deleted record the final winner? `holders` is [(plugin, deleted)] for one record.

    FINAL: the last holder deletes it. Otherwise each deleting plugin is MASKED_STABLE when the
    winner masters it (the winner always loads after it), or MASKED_REORDERABLE when it does not
    (a re-sort could put the deletion last). Returns (status, deleting plugins that are not final).
    """
    ordered = sorted(holders, key=lambda h: position[h[0]])
    winner, winner_deleted = ordered[-1]
    if winner_deleted:
        return "FINAL", []
    deleters = [p for p, deleted in ordered if deleted]
    if not deleters:
        return "NONE", []
    reorderable = [p for p in deleters if p not in masters.get(winner, frozenset())]
    return ("MASKED_REORDERABLE" if reorderable else "MASKED_STABLE"), deleters
