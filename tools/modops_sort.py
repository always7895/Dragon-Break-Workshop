"""Deterministic topological MO2 load ordering with the Python standard library."""

import re
import struct
import zlib


def _promotion_shape(path):
    """Conservative complete binary view of all record types and groups."""
    from modops_conflicts import iter_records, iter_subrecords, read_tes4
    from modops_translate import _open_plugin

    def walk(mm, size):
        header = read_tes4(mm, size)
        masters = tuple(name.casefold() for name in header["masters"])
        if len(set(masters)) != len(masters):
            raise ValueError("duplicate masters")
        # Header metadata and localized flag must match exactly.
        result = [("TES4", bytes(mm[:header["start"]]))]
        records = {record[0]: record for record in iter_records(mm, size, header["start"])}
        pos, ends = header["start"], []
        while pos < size:
            while ends and pos == ends[-1]:
                ends.pop()
                result.append(("END",))
            if mm[pos:pos + 4] == b"GRUP":
                length = struct.unpack_from("<I", mm, pos + 4)[0]
                ends.append(pos + length)
                result.append(("GRUP", bytes(mm[pos + 8:pos + 24])))
                pos += 24
                continue
            if pos not in records:
                raise ValueError("record walk did not cover file")
            _, kind, flags, form_id, end, _ = records[pos]
            if form_id and form_id >> 24 > len(masters):
                raise ValueError("unresolved record master index")
            body = bytes(mm[pos + 24:end])
            if flags & 0x40000:
                if len(body) < 4:
                    raise ValueError("truncated compressed record")
                expected = struct.unpack_from("<I", body)[0]
                decoder = zlib.decompressobj()
                body = decoder.decompress(body[4:]) + decoder.flush()
                if not decoder.eof or decoder.unused_data or len(body) != expected:
                    raise ValueError("invalid compressed record")
            subs = tuple(iter_subrecords(body))
            result.append(("record", kind, flags & ~0x40000, form_id,
                           bytes(mm[pos + 16:pos + 24]), subs))
            pos = end
        while ends and pos == ends[-1]:
            ends.pop()
            result.append(("END",))
        if ends:
            raise ValueError("unclosed group")
        return masters, header["flags"], result
    return _open_plugin(path, walk)


def _promotion_proof(base, translation):
    """Fail closed except for known type-specific inline text subrecords.

    Unlisted fields, localized IDs, and non-UTF-8 inline text require a
    schema-aware translator API before their differences can be proven safe.
    """
    from modops_translate import RECORD_SUBRECORDS

    unambiguous = frozenset(("FULL", "DESC", "SHRT", "ITXT"))
    text_fields = {kind.encode(): frozenset(tag.encode() for tag in tags if tag in unambiguous)
                   for kind, tags in RECORD_SUBRECORDS.items()}
    for kind in (b"ENCH", b"AVIF", b"LSCR", b"RACE", b"CLAS"):
        text_fields[kind] = frozenset((b"FULL", b"DESC"))
    try:
        masters_a, flags_a, a = _promotion_shape(base)
        masters_b, flags_b, b = _promotion_shape(translation)
        if masters_a != masters_b:
            return "master ordering differs; binary references cannot be compared safely"
        if flags_a != flags_b or len(a) != len(b):
            return "plugin headers or record/group structure differ"
        for left, right in zip(a, b):
            if left == right:
                continue
            if left[0] != "record" or right[0] != "record" or left[:-1] != right[:-1]:
                return "record headers or group structure differ"
            subs_a, subs_b = left[-1], right[-1]
            if len(subs_a) != len(subs_b):
                return "record subrecord structure differs"
            for (tag_a, value_a), (tag_b, value_b) in zip(subs_a, subs_b):
                if (tag_a, value_a) == (tag_b, value_b):
                    continue
                if (tag_a != tag_b or tag_a not in text_fields.get(left[1], ())
                        or flags_a & 0x80):
                    return "non-text or ambiguous subrecord differs"
                for value in (value_a, value_b):
                    if not value.endswith(b"\0") or b"\0" in value[:-1]:
                        return "ambiguous inline text payload"
                    text = value[:-1].decode("utf-8")
                    if any(ord(char) < 32 and char not in "\t\r\n" for char in text):
                        return "ambiguous inline text control characters"
        return None
    except (OSError, ValueError, struct.error, zlib.error) as exc:
        return f"binary safety proof failed: {type(exc).__name__}: {exc}"


# The numbered names are the candidate-file categories in PLAN-1000 §15.
CATEGORIES = (
    "Core",
    "1 Fixes, engine and SKSE frameworks",
    "2 UI, HUD, QoL",
    "3 Textures: landscape, architecture, clutter",
    "4 Lighting, weather, water, sky",
    "5 Flora, trees, grass",
    "6 NPC and creature appearance, AI, behaviour",
    "7 Animation, combat, movement (OAR/BFCO-compatible)",
    "8 Gameplay: perks, magic, economy, survival, alchemy, smithing",
    "9 Quests, new lands, dungeons, followers",
    "10 Audio, music, immersion",
    "11 Armour, weapons, items (distributed by SPID/KID)",
    "Translation", "Generated", "Patches",
)

# Ordered, deliberately conservative name rules for the existing catalogue.
# Specific matches precede broader terms; unmatched entries remain Core.
_CATEGORY_RULES = (
    (1, r"\b(?:skse|address library|engine fixes|bug fixes|bug fix|sse fixes|scrambled bugs|"
        r"powerofthree.s tweaks|papyrus extender|library|framework)\b"),
    (2, r"\b(?:skyui|nordic ui|truehud|skyhud|hud|user interface|interface|"
        r"quickloot|compass|map markers|widescreen|menu|widget)\b"),
    (4, r"\b(?:weather|lighting|light sources|water|skies|sky mesh|clouds|"
        r"community shaders|enb light)\b"),
    (5, r"\b(?:flora|trees?|grass|forests?|plants?|flowers?)\b"),
    (6, r"\b(?:npc|npcs|follower appearance|facegen|facial|hairdos|hair|brows|"
        r"eyes of beauty|skin|creatures?|animals?|beasts?|body replacer|cbbe|himbo)\b"),
    (7, r"\b(?:animation|animations|animator|behavior|behaviour|pandora|bfco|"
        r"combat|dodge|movement|precision|attack|payload interpreter)\b"),
    (8, r"\b(?:perk|perks|magic|spells?|alchemy|alchemist|smithing|survival|"
        r"economy|standing stone|race overhaul|adamant|mysticism|apothecary|"
        r"aetherius|encounter zone)\b"),
    (9, r"\b(?:quests?|dungeons?|followers?|new lands|forgotten city|missives|"
        r"headhunter|encounters|dialogue)\b"),
    (10, r"\b(?:audio|sounds?|music|immersive sounds|jingles)\b"),
    (11, r"\b(?:armou?r|weapons?|swords?|shields?|bows?|arrows?|equipment|"
         r"artifacts?|artificer|spid|kid)\b"),
    (3, r"\b(?:textures?|meshes?|landscape|architecture|clutter|parallax|"
        r"rustic|high poly|retexture|reworked|4k|2k)\b"),
)
_COMPILED_CATEGORY_RULES = tuple((CATEGORIES[index], re.compile(pattern, re.I))
                                 for index, pattern in _CATEGORY_RULES)
_CATEGORY_ALIASES = {}
for _category in CATEGORIES:
    _CATEGORY_ALIASES[_category.casefold()] = _category
    _CATEGORY_ALIASES[re.sub(r"^\d+\s+", "", _category).casefold()] = _category


def entry_category(entry):
    """Return a canonical category; an explicit category overrides all rules.

    Numbered candidate categories and their unnumbered labels are accepted
    case-insensitively. Unknown explicit categories are rejected.
    """
    override = entry.get("category")
    if override is not None:
        if not isinstance(override, str):
            raise ValueError("category must be a string")
        key = re.sub(r"^(\d+)[.)]\s*", r"\1 ", override.strip()).casefold()
        category = _CATEGORY_ALIASES.get(key)
        if category is None:
            raise ValueError(f"unknown category: {override}")
        return category
    kind = str(entry.get("kind", "")).casefold()
    if kind == "translation":
        return "Translation"
    if kind == "generated":
        return "Generated"
    name = str(entry.get("name", ""))
    if re.search(r"\b(?:cht|traditional chinese|taiwan.*(?:translation|overlay|localization))\b",
                 name, re.I):
        return "Translation"
    if entry.get("patch_for") or re.search(r"\bpatch(?:es)?\b", name, re.I):
        return "Patches"
    for category, pattern in _COMPILED_CATEGORY_RULES:
        if pattern.search(name):
            return category
    return "Core"


def category_counts(entries):
    """Count entries by canonical category in CATEGORIES order."""
    counts = dict.fromkeys(CATEGORIES, 0)
    for entry in entries:
        counts[entry_category(entry)] += 1
    return counts


def topological(nodes, predecessors, rank=None):
    """Return every node after its predecessors, or raise on a cycle."""
    nodes = list(nodes)
    if len(nodes) != len(set(nodes)):
        raise ValueError("duplicate entries")
    available = set(nodes)
    dep = {node: set(predecessors.get(node, ())) for node in nodes}
    if any(node in sources or not sources <= available for node, sources in dep.items()):
        raise ValueError("invalid dependency reference")
    positions = {n: i for i, n in enumerate(nodes)}
    rank = rank or {}
    ordered = []
    while dep:
        ready = [n for n, requirements in dep.items() if not requirements]
        if not ready:
            raise ValueError("dependency cycle")
        picked = min(ready, key=lambda n: (rank.get(n, positions[n]), positions[n], str(n).casefold()))
        ordered.append(picked)
        del dep[picked]
        for requirements in dep.values():
            requirements.discard(picked)
    return ordered


def sort_mod_priority(selected, dependencies, rules=(), *, sealed_rules=None, name_key=str.casefold):
    """Highest-first MO2 asset priority: dependents precede their dependencies."""
    selected = list(selected)
    deps = {node: list(dependencies.get(node, ())) for node in selected}
    # Validate the dependency graph for cycles in its normal direction first.
    topological(selected, deps)
    reverse = {node: [] for node in selected}
    for node, parents in deps.items():
        for parent in parents:
            reverse[parent].append(node)
    for rule in rules:
        if rule.get("kind") == "mod_after":
            reverse[rule["dependency"]].append(rule["mod"])
    return topological(selected, reverse)


def pgpatcher_priority(names):
    """Highest-first order of the generated outputs that must beat ordinary mods.

    Tiers, highest first:
    1. (only when PGPatcher Output is listed) outputs that must still win over
       it, in their existing relative order: the CHT fill and lstring repair,
       MCM presets, First Run, EasyNPC Output and the DynDOLOD, TexGen and
       xLODGen outputs;
    2. PGPatcher Output: its parallax/PBR patched NIFs are copies of winning
       meshes, so any mod above it silently reverts them;
    3. BodySlide Output and Pandora Output, directly below PGPatcher (its input
       is the BodySlide build) and above every ordinary mod: a source mod above
       them would shadow the rebuilt body meshes or the merged behaviours.
    Returns a new list; a list without any of these outputs is unchanged.
    """
    names = list(names)
    pg = [n for n in names if n.casefold() == "pgpatcher output"]
    built = [n for n in names if n.casefold() in ("bodyslide output", "pandora output")]
    if not pg and not built:
        return names
    top = []
    if pg:
        keep = re.compile(
            r"(?:modops - cht fill|modops - cht lstring repair|modops - mcm presets|"
            r"modops - first run|easynpc output|(?:dyndolod|texgen|xlodgen terrain) output"
            r"(?: - e\d+)?)\Z")
        top = [n for n in names if keep.match(n.casefold())]
    rest = [n for n in names if n not in top and n not in pg and n not in built]
    return top + pg + built + rest


def sort_plugin_order(plugins, masters, rank=None):
    """Earliest-first plugin load order, preserving observed TES4 MAST dependencies."""
    return topological(plugins, masters, rank)


def cht_safe_priority(ctx, ordered, entries, disabled=()):
    """Promote fitting translated plugin copies without changing other VFS winners.

    ``ordered`` is highest-first, including disabled mods; the returned list is
    independent of the input. The report retains fit_table's evidence and adds
    status, reason and changed_paths. Only enabled mods contribute file evidence.
    This is a read-only proposal, not a profile update.
    Archive contents are not included in collateral VFS winner checks; BSA
    resource winner safety is not established by this proposal.
    """
    from modops_conflicts import scan_files
    from modops_translate import (Scan, _Strings, _decoded_copy, fit_table,
                                  plugin_copies, resource_providers, translation_fit)

    result = list(ordered)
    entries = tuple(entries)
    names = {name.casefold(): name for name in result}
    if len(names) != len(result):
        raise ValueError("duplicate modlist names")
    disabled_keys = {name.casefold() for name in disabled}
    enabled = [name for name in reversed(result) if name.casefold() not in disabled_keys]

    # fit_table needs a view of plugin copies and localized string providers,
    # not scan_profile's disk-backed modlist or its active plugin list.
    sc = Scan()
    sc.ctx = ctx
    sc.enabled = enabled
    sc.priority = {name: i for i, name in enumerate(enabled)}
    sc.providers = resource_providers(ctx.mo2, enabled)
    sc.strings = _Strings(sc.providers)
    sc.cache = {}
    fits = fit_table(sc)

    # fit_table uses visible CHT counts to infer translation copies. Some
    # catalogue-identified translations contain no classifiable text at all;
    # retain those copies as candidates and as potential existing winners.
    translations = {str(entry["name"]).casefold() for entry in entries
                    if entry.get("name") and entry_category(entry) == "Translation"}
    reported = {(row["plugin"].casefold(), row["translation_mod"].casefold())
                for row in fits}
    for key, chain in sorted(plugin_copies(sc).items()):
        copies = [_decoded_copy(sc, copy) for copy in chain]
        base = min(copies, key=lambda copy: (copy["cht"], copy["priority"]))
        top = max(copy["priority"] for copy in copies)
        for copy in copies:
            identity = (key, copy["mod"].casefold())
            if copy["priority"] < 0 or copy["mod"].casefold() not in translations or identity in reported:
                continue
            # If a zero-text translation itself is the lowest-priority copy,
            # compare it to the least-CHT *other* copy, never to itself.
            reference = base if base is not copy else min(
                (other for other in copies if other is not copy),
                key=lambda other: (other["cht"], other["priority"]))
            fit = translation_fit(reference["path"], copy["path"])
            fits.append({"plugin": reference["name"], "base_mod": reference["mod"],
                         "base_priority": reference["priority"], "base_cht": reference["cht"],
                         "base_en": reference["en"], "translation_mod": copy["mod"],
                         "translation_priority": copy["priority"], "translation_cht": copy["cht"],
                         "translation_en": copy["en"], "wins": copy["priority"] == top,
                         "winner": next(item["mod"] for item in copies if item["priority"] == top),
                         "fit": fit["fit"], "reasons": fit["reasons"][:6]})
            reported.add(identity)
    fits.sort(key=lambda row: (row["plugin"].casefold(), row["translation_priority"]))

    # Skeleton MATCH is not proof that references or other payloads agree.
    copies_by_key = plugin_copies(sc)
    for row in fits:
        row["skeleton_fit"] = row["fit"]
        if row["fit"] != "MATCH":
            continue
        chain = copies_by_key[row["plugin"].casefold()]
        base = next(copy for copy in chain if copy["priority"] == row["base_priority"])
        translated = next(copy for copy in chain if copy["priority"] == row["translation_priority"])
        reason = _promotion_proof(base["path"], translated["path"])
        if reason:
            row["fit"] = "UNKNOWN"
            row["reasons"] = [reason]

    # The conflict scanner already indexes every mod-to-mod collision. Owners
    # are invariant under reordering, so use its index for all proposed moves.
    collisions = {}
    for collision in scan_files(ctx.mo2 / "mods", enabled):
        path = collision["file"].replace("\\", "/").casefold()
        # MO2 does not expose its own metadata or hidden files through the VFS.
        if path in ("meta.ini", ".modops-install.json", ".modops-generate.json") or path.endswith(".mohidden"):
            continue
        collisions[path] = (*collision["losers"], collision["winner"])

    # Edges are (higher-priority mod, lower-priority mod). A move must not
    # break an edge that is currently satisfied, including disabled entries.
    edges = set()
    for entry in entries:
        target = names.get(str(entry.get("name", "")).casefold())
        if target is None:
            continue
        for field in ("requires", "dependencies", "patch_for", "after", "before"):
            refs = entry.get(field) or ()
            if isinstance(refs, str):
                refs = (refs,)
            for ref in refs:
                other = names.get(str(ref).casefold())
                if other is not None and other != target:
                    edges.add((other, target) if field == "before" else (target, other))

    def position(order):
        return {name: i for i, name in enumerate(order)}

    def plugin_winners(order):
        rank = position(order)
        return {key: min(chain, key=lambda copy: rank.get(copy["mod"], len(rank))
                         if copy["priority"] >= 0 else len(rank))["mod"]
                for key, chain in sc.cache["copies"].items()}

    def conflict_winners(order):
        rank = position(order)
        return {path: min(owners, key=rank.__getitem__) for path, owners in collisions.items()}

    # Process the strongest candidates first, but never replace an existing
    # matching translation winner merely to choose a different translation.
    priority = sorted(range(len(fits)), key=lambda i: (
        fits[i]["plugin"].casefold(), -fits[i]["translation_cht"],
        -fits[i]["translation_priority"]))
    rows = [dict(row, status="", reason="", changed_paths=[]) for row in fits]
    def consider(i):
        nonlocal result
        row = rows[i]
        row["changed_paths"] = []
        plugin = row["plugin"].casefold()
        provider = (names.get(row["translation_mod"].casefold())
                    if row["translation_priority"] >= 0 else None)
        visible = plugin_winners(result)
        winner = visible.get(plugin)
        if re.fullmatch(r"(?:dyndolod|occlusion)\.(?:esp|esm|esl)", plugin):
            row["status"], row["reason"] = "blocked", "load-order-generated plugin is not promotable"
            return False
        if row["fit"] != "MATCH":
            row["status"] = row["fit"].lower()
            row["reason"] = "; ".join(row["reasons"]) or "translation fit is not MATCH"
            return False
        if provider is None:
            row["status"], row["reason"] = "blocked", "game Data cannot be moved"
            return False
        if winner == provider:
            if row["status"] != "promoted":
                row["status"], row["reason"] = "already_wins", "matching translation already wins"
            return False
        if any(other["plugin"].casefold() == plugin and other["skeleton_fit"] == "MATCH"
               and other["translation_mod"] == winner for other in fits):
            row["status"], row["reason"] = "existing_match_wins", "another matching translation already wins"
            return False
        if winner is None:
            row["status"], row["reason"] = "blocked", "winning provider cannot be moved above"
            return False
        chain = copies_by_key[plugin]
        winner_copy = next(copy for copy in chain if copy["mod"] == winner)
        candidate = next(copy for copy in chain
                         if copy["priority"] == row["translation_priority"])
        reason = _promotion_proof(winner_copy["path"], candidate["path"])
        if reason:
            row["fit"], row["status"] = "UNKNOWN", "unknown"
            row["reasons"], row["reason"] = [reason], reason
            return False

        proposed = result.copy()
        proposed.remove(provider)
        proposed.insert(proposed.index(winner), provider)
        old_pos, new_pos = position(result), position(proposed)
        broken = sorted((high, low) for high, low in edges
                        if old_pos[high] < old_pos[low] and new_pos[high] > new_pos[low])
        before_files = conflict_winners(result)
        after_files = conflict_winners(proposed)
        changed = {path for path in before_files if before_files[path] != after_files[path]}
        new_visible = plugin_winners(proposed)
        changed.update(key for key in visible if visible[key] != new_visible[key])
        changed.discard(plugin)
        if broken or changed:
            row["status"] = "blocked"
            row["changed_paths"] = sorted(changed)
            reasons = []
            if broken:
                reasons.append("priority constraints: " + ", ".join(f"{a} above {b}" for a, b in broken))
            if changed:
                reasons.append("other VFS winners would change")
            row["reason"] = "; ".join(reasons)
            return False
        result = proposed
        row["status"], row["reason"] = ("promoted",
            "binary-equivalent translation promoted; BSA resource winners are not checked")
        return True

    # A safe promotion may remove a constraint or collateral-winner blocker
    # for an earlier candidate. Retry until a full pass makes no change; a
    # matching winner is never displaced, so each plugin can advance only once.
    while True:
        moved = False
        for i in priority:
            moved = consider(i) or moved
        if not moved:
            break
    return result, rows


def cht_new_unsafe_winners(ctx, proposed_high_first, disabled, fit_rows):
    """Report newly selected STALE/UNKNOWN translation copies, without writing.

    Compare the actual enabled profile to the proposed mod priority. ``fit_rows``
    must be fit_table evidence for that proposed enabled set. An absent previous
    plugin is distinct from a previous winner in game Data.
    """
    from modops_conflicts import ordered_mods, plugin_paths
    from modops_translate import GAME_LABEL

    disabled_keys = {name.casefold() for name in disabled}
    enabled = [name for name in reversed(list(proposed_high_first))
               if name.casefold() not in disabled_keys]
    old = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    proposed = plugin_paths(ctx.mo2, ctx.game, enabled)
    unsafe = []
    for row in fit_rows:
        if row["fit"] not in ("MATCH", "STALE", "UNKNOWN"):
            continue
        key = row["plugin"].casefold()
        winner = proposed.get(key)
        if winner is None:
            continue
        provider = winner["provider"]
        # Game Data is represented by None in plugin_paths and by GAME_LABEL
        # in fit_table; priority disambiguates a mod with that literal name.
        is_data = row.get("translation_priority") == -1
        if is_data:
            if provider is not None:
                continue
        elif provider is None or provider.casefold() != row["translation_mod"].casefold():
            continue
        previous = old.get(key)
        old_provider = previous["provider"] if previous is not None else None
        if previous is not None and ((old_provider is None and provider is None) or
                                     (old_provider is not None and provider is not None and
                                      old_provider.casefold() == provider.casefold())):
            continue
        fit, reasons = row["fit"], list(row["reasons"])
        if fit == "MATCH" and previous is not None:
            reason = _promotion_proof(previous["path"], winner["path"])
            if reason:
                fit, reasons = "UNKNOWN", [reason]
        if fit == "MATCH":
            continue
        unsafe.append({"plugin": row["plugin"],
                       "old_provider": (GAME_LABEL if previous is not None and old_provider is None
                                        else old_provider),
                       "new_provider": GAME_LABEL if provider is None else provider,
                       "translation_mod": None if is_data else row["translation_mod"],
                       "base_mod": row.get("base_mod"),
                       "fit": fit, "reasons": reasons})
    return unsafe


REPAIR_MOD = "EasyNPC Missing Asset Repair"


def repair_lowest_priority(names):
    """Highest-first order with the missing-asset repair below every other mod.

    The repair only fills files nobody else ships, so it must never win a conflict.
    Returns a new list; a list without the repair is unchanged.
    """
    names = list(names)
    repair = [n for n in names if n.casefold() == REPAIR_MOD.casefold()]
    return [n for n in names if n not in repair] + repair
