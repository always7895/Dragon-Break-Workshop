"""Compatibility patch report from the pinned LOOT masterlist (T12c-1).

Recomputed on every go from the active set. Reports which masterlist "patch available",
"incompatible" and "requires" messages apply, which installed patches no longer have a reason
to stay (report only, nothing is removed) and which patches are still missing. Missing patches
become candidates for the existing add path and the existing owner click page; this module never
touches the Nexus website. Version conditions read the PE VS_FIXEDFILEINFO resource of the game
executable, so they are never UNKNOWN for a readable exe.
"""
from __future__ import annotations

import hashlib
import json
import re
import zlib
from pathlib import Path

import modops_bashtags as B
from modops_bashtags import UNKNOWN

SCHEMA = 1
REPORT_NAME = "modops-compat-patches.json"
NEXUS_MOD_URL = "https://www.nexusmods.com/skyrimspecialedition/mods/{}"

# message classes, tested in this order
_OBSOLETE = re.compile(
    r"^\s*(obsolete|delete\b|remove\b)|no longer (needed|required|necessary)|already included"
    r"|is (now )?obsolete|can (now )?be (deleted|removed)|not (needed|required) (any ?more|with)",
    re.I)
_INCOMPATIBLE = re.compile(r"incompatib", re.I)
_PATCHISH = re.compile(r"patch|compatib", re.I)
_SKIP_TEXT = ("It is recommended that you read",)
_ACTIVE = re.compile(r'(not\s+)?active\("([^"]+)"\)', re.I)
_EXE_SUFFIX = (".exe", ".dll")


# ---------------------------------------------------------------- version resource

def pe_version(path):
    """VS_FIXEDFILEINFO file version ("1.5.97.0") of an exe or dll, or None when unreadable."""
    from modops_compat import dll_file_version
    try:
        value = dll_file_version(Path(path))
    except OSError:
        return None
    return value or None


def pe_product_version(path):
    """StringFileInfo ProductVersion of an exe or dll (what LOOT reads), else the fixed file
    version, else None."""
    path = Path(path)
    try:
        if path.stat().st_size <= 128 * 1024 * 1024:
            data = path.read_bytes()
            key = "ProductVersion".encode("utf-16-le") + b"\0\0"
            at = data.find(key)
            if at >= 0:
                pos = at + len(key)
                while pos < len(data) and data[pos] == 0 and pos - at - len(key) < 4:
                    pos += 1
                end = pos
                while end + 1 < len(data) and data[end:end + 2] != b"\0\0" and end - pos < 128:
                    end += 2
                text = data[pos:end].decode("utf-16-le", "ignore").strip()
                if re.fullmatch(r"\d+(?:[.,]\s*\d+){1,3}[A-Za-z0-9._-]*", text):
                    return re.sub(r"[,]\s*", ".", text)
    except OSError:
        return None
    return pe_version(path)


def make_versions(visible, facts, game_root):
    """`version()` and `product_version()` sources: a plugin reads its description version, an
    exe or dll reads the PE version resource (the game folder is addressed as "../")."""
    def real_path(path):
        norm = str(path).replace("\\", "/")
        if norm.startswith("../"):
            return Path(game_root) / norm[3:] if game_root else None
        if facts is not None:
            facts.files(norm)  # builds the index
            found = (facts.index or {}).get(norm.casefold())
            return Path(found) if found else None
        return None

    def versions(path):
        item = visible.get(str(path).casefold())
        if item is not None:
            try:
                # LOOT: a plugin without a version string compares lower than any version
                return B.description_version(item["path"]) or ""
            except (OSError, ValueError, zlib.error):
                return None
        norm = str(path).replace("\\", "/")
        if not norm.casefold().endswith(_EXE_SUFFIX):
            return None
        real = real_path(norm)
        return pe_version(real) if real is not None and real.is_file() else None

    def product_versions(path):
        norm = str(path).replace("\\", "/")
        if not norm.casefold().endswith(_EXE_SUFFIX):
            return None
        real = real_path(norm)
        return pe_product_version(real) if real is not None and real.is_file() else None

    return versions, product_versions


def make_context(order, visible, facts, game_root):
    from modops_conflicts import is_master_plugin

    def is_master(name):
        item = visible.get(str(name).casefold())
        # LOOT: a plugin that is not installed is not a master
        return bool(is_master_plugin(name, item["path"])) if item else False

    versions, product_versions = make_versions(visible, facts, game_root)
    return B.ConditionContext(
        active=order, files=facts.files if facts else None,
        list_dir=facts.list_dir if facts else None,
        checksums=facts.checksums if facts else None, is_master=is_master,
        versions=versions, product_versions=product_versions)


# ---------------------------------------------------------------- catalogue lookup

_OVERLAY = re.compile(r"\bCHT\b|Traditional Chinese|^zz\b|^ModOps - ", re.I)


def is_overlay(entry):
    """A translation, generated or ModOps mod: never the owner of a plugin for `patch_for`."""
    return (entry.get("kind") in ("translation", "generated")
            or bool(_OVERLAY.search(str(entry.get("name", "")))))


def catalogue_index(catalogue):
    """({plugin: owning entry}, {modid: name}); translation overlays never own a plugin."""
    entries = [e for e in (catalogue or {}).get("entries", []) if isinstance(e, dict)]
    by_plugin, by_modid = {}, {}
    for entry in sorted(entries, key=lambda e: (is_overlay(e), e.get("kind") != "nexus")):
        if is_overlay(entry):
            continue
        name = entry.get("name", "")
        modid = entry.get("modid")
        if isinstance(modid, int) and modid > 0:
            by_modid.setdefault(modid, name)
        plugins = list(entry.get("plugins") or [])
        for item in entry.get("archive_plugin_inventory") or []:
            plugins.append(item if isinstance(item, str) else (item or {}).get("name", ""))
        for plugin in plugins:
            if plugin:
                by_plugin.setdefault(str(plugin).casefold(), entry)
    return by_plugin, by_modid


def _classify(text):
    if any(text.startswith(skip) for skip in _SKIP_TEXT):
        return None
    if _OBSOLETE.search(text):
        return "OBSOLETE"
    if _INCOMPATIBLE.search(text):
        return "INCOMPATIBLE"
    if _PATCHISH.search(text):
        return "PATCH_AVAILABLE"
    return None


def _state_name(state):
    return "UNKNOWN" if state is UNKNOWN else ("TRUE" if state else "FALSE")


def _squash(text):
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- report

def build_report(masterlist, order, visible, ctx, catalogue=None, enabled_mods=None):
    """Pure report over the active set `order` (plugin names, load order).

    `ctx` is a ConditionContext (see make_context). `catalogue` supplies Nexus ids and plugin
    names; `enabled_mods` (mod folder names) lets the report flag patches whose target mod is
    gone. Nothing is read from or written to the network.
    """
    by_plugin, by_modid = catalogue_index(catalogue)
    active_keys = {str(n).casefold() for n in order}
    rows, unknown_rows, removals = [], [], []
    seen_pairs = set()
    unknown_total = 0

    def note_unknown(plugin, kind, label, condition):
        nonlocal unknown_total
        unknown_total += 1
        unknown_rows.append({"plugin": plugin, "kind": kind, "label": label,
                             "condition": condition})

    by_name = {str(e.get("name", "")).casefold(): e
               for e in (catalogue or {}).get("entries", []) if isinstance(e, dict)}

    def provider(name):
        return (visible.get(str(name).casefold()) or {}).get("provider")

    for name in order:
        # the visible provider owns the plugin, not the first catalogue entry that lists it
        shown = provider(name)
        owner = by_name.get(str(shown).casefold()) if shown else None
        owner = owner or by_plugin.get(str(name).casefold())
        shown = shown or (owner or {}).get("name")
        for entry in masterlist.entries_for(name):
            for tag in entry.tags:
                if B.evaluate(tag.condition, ctx) is UNKNOWN:
                    note_unknown(name, "tag", tag.name, tag.condition)
            for message in entry.messages:
                state = B.evaluate(message.condition, ctx)
                if state is False:
                    continue
                text = _squash(message.text)
                if state is UNKNOWN:
                    note_unknown(name, "message", text[:120], message.condition)
                cls = _classify(text)
                if cls is None:
                    continue
                key = (name.casefold(), cls, text, message.condition or "")
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                condition = message.condition or ""
                urls = B.message_urls(message.text)
                wanted = _patch_names(condition, text, urls, by_plugin, by_name, name)
                targets = [m.group(2) for m in _ACTIVE.finditer(condition) if not m.group(1)]
                row = {"plugin": name, "mod": shown, "class": cls,
                       "state": _state_name(state), "kind": message.kind, "text": text,
                       "condition": condition, "target_plugins": targets,
                       "patch_plugins": wanted, "urls": urls}
                rows.append(row)
                if cls == "OBSOLETE" and state is True:
                    removals.append({"plugin": name, "mod": shown,
                                     "reason": "MASTERLIST_OBSOLETE", "text": text,
                                     "action": "REMOVE_REVIEW"})
            for inc in entry.inc:
                state = B.evaluate(inc["condition"], ctx)
                if state is UNKNOWN:
                    note_unknown(name, "inc", inc["name"], inc["condition"])
                    continue
                if state is False:
                    continue
                present = inc["name"].casefold() in active_keys or ctx.exists(inc["name"]) is True
                if present:
                    rows.append({"plugin": name, "mod": shown,
                                 "class": "INCOMPATIBLE", "state": "TRUE", "kind": "inc",
                                 "text": f"{name} is incompatible with {inc['name']}",
                                 "condition": inc["condition"] or "", "target_plugins": [],
                                 "patch_plugins": [], "urls": [],
                                 "incompatible_with": inc["name"],
                                 "both_active": inc["name"].casefold() in active_keys,
                                 "display": inc["display"]})
            for req in entry.req:
                state = B.evaluate(req["condition"], ctx)
                if state is UNKNOWN:
                    note_unknown(name, "req", req["name"], req["condition"])
                    continue
                if state is False:
                    continue
                present = req["name"].casefold() in active_keys or ctx.exists(req["name"]) is True
                if not present:
                    rows.append({"plugin": name, "mod": shown,
                                 "class": "MISSING_REQUIREMENT", "state": "TRUE", "kind": "req",
                                 "text": f"{name} requires {req['name']}",
                                 "condition": req["condition"] or "", "target_plugins": [],
                                 "patch_plugins": [req["name"]], "urls": [],
                                 "display": req["display"]})
                    if _looks_like_patch(name, owner):
                        removals.append({"plugin": name, "mod": shown,
                                         "reason": "REQUIREMENT_MISSING",
                                         "text": f"requires {req['name']}",
                                         "action": "REMOVE_REVIEW"})
    # an installed patch is stale when one of its TES4 masters is not active
    patch_set = set()
    for entry in masterlist.plugins:
        for message in entry.messages:
            text = _squash(message.text)
            if _classify(text) == "PATCH_AVAILABLE" and message.condition:
                patch_set.update(n.casefold() for n in _patch_names(
                    message.condition, text, B.message_urls(message.text), by_plugin, by_name, entry.name))
    for name in order:
        item = visible.get(str(name).casefold())
        owner = by_name.get(str(provider(name)).casefold()) or by_plugin.get(str(name).casefold())
        if item is None or not (name.casefold() in patch_set or _looks_like_patch(name, owner)):
            continue
        for master in _masters(item["path"]):
            if master.casefold() not in active_keys:
                removals.append({"plugin": name, "mod": provider(name) or (owner or {}).get("name"),
                                 "reason": "MASTER_INACTIVE", "master": master,
                                 "text": f"master {master} is not active", "action": "REMOVE_REVIEW"})
    removals.extend(_target_gone(catalogue, enabled_mods))
    removals = _dedupe(removals)
    candidates = _candidates(rows, by_plugin, by_modid, active_keys)
    counts = {"by_class": _tally(rows, "class"), "by_state": _tally(rows, "state"),
              "removals": len(removals), "candidates": len(candidates),
              "unknown": unknown_total}
    return {"schema": SCHEMA, "masterlist_sha256": getattr(masterlist, "sha256", None),
            "active_plugins": len(order), "counts": counts, "rows": rows,
            "candidates": candidates, "removals": removals, "unknown": unknown_rows}


def _tally(rows, field):
    out = {}
    for row in rows:
        out[row[field]] = out.get(row[field], 0) + 1
    return dict(sorted(out.items()))


def _masters(path):
    import struct
    from modops_conflicts import read_tes4
    try:
        with open(path, "rb") as stream:
            return list(read_tes4(stream, Path(path).stat().st_size)["masters"])
    except (OSError, ValueError, struct.error):
        return []


def _stem(name):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\.es[pml]$", "", str(name).casefold()))


_MAIN_HINT = re.compile(r"update|anniversary|edition|overhaul|remastered", re.I)


def _shares_stem(name, trigger):
    """Same leading name as the triggering plugin (imp_helm_legend, imp_helm_USSEP): at least 8
    shared characters that end on a word boundary or cover the whole trigger name, and the name
    does not read like a new release of the mod itself."""
    if _MAIN_HINT.search(name):
        return False
    a = re.sub(r"\.es[pml]$", "", str(name).casefold())
    b = re.sub(r"\.es[pml]$", "", str(trigger).casefold())
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    if n < 8:
        return False
    if n >= len(a):
        return True
    return n == len(b) or not a[n - 1].isalnum() or not a[n].isalnum()


def _patch_names(condition, text, urls, by_plugin, by_name, trigger=""):
    """Negated active() names that are patches. A negated main mod is an alternative that picks
    another message, so a name counts only when it looks like a patch, is mentioned in the
    message, is a catalogue patch_for entry or is provided by the mod the message links."""
    link_ids = {u["nexus_mod_id"] for u in urls if u.get("nexus_mod_id")}
    negated = [m.group(2) for m in _ACTIVE.finditer(condition or "") if m.group(1)]
    names = []
    for name in negated:
        owner = by_plugin.get(name.casefold())
        # a lone negated name is the patch the message asks for; among several, the others
        # are alternatives (other mods that provide the same fix)
        if (len(set(n.casefold() for n in negated)) == 1 or _looks_like_patch(name, owner)
                or name.casefold() in text.casefold() or _shares_stem(name, trigger)
                or (owner and link_ids and owner.get("modid") in link_ids)):
            if name not in names:
                names.append(name)
    return names


def _looks_like_patch(name, owner):
    if re.search(r"patch|compat", name, re.I):
        return True
    return bool(owner and (owner.get("patch_for") or owner.get("category") == "patch"))


def _dedupe(rows):
    seen, out = set(), []
    for row in rows:
        key = (row["plugin"].casefold(), row["reason"])
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


def _target_gone(catalogue, enabled_mods):
    """Catalogue patches (`patch_for`) that are enabled while none of their targets is."""
    if enabled_mods is None:
        return []
    enabled = {str(m).casefold() for m in enabled_mods}
    entries = [e for e in (catalogue or {}).get("entries", []) if isinstance(e, dict)]
    out = []
    for entry in entries:
        targets = entry.get("patch_for")
        if isinstance(targets, str):
            targets = [targets]
        if not targets or str(entry.get("name", "")).casefold() not in enabled:
            continue
        if not any(str(t).casefold() in enabled for t in targets):
            out.append({"plugin": entry.get("name", ""), "mod": entry.get("name"),
                        "reason": "TARGET_NOT_ENABLED", "text": "patch_for " + ", ".join(map(str, targets)),
                        "action": "REMOVE_REVIEW"})
    return out


def _patch_for(row, by_plugin):
    """Catalogue entries that own the target plugins (else the trigger plugin). Empty when no
    catalogue entry owns them: a guessed name would break the plan and the add path."""
    for group in (row["target_plugins"], [row["plugin"]]):
        names = []
        for plugin in group:
            owner = by_plugin.get(plugin.casefold())
            if owner and owner.get("name") and owner["name"] not in names:
                names.append(owner["name"])
        if names:
            return names
    return []


def _master_owners(row, by_plugin):
    """{plugin: owning catalogue entry name or None} for every plugin the patch masters: the
    trigger plugin and each positive active() target of the message."""
    out = {}
    for plugin in [row["plugin"], *row["target_plugins"]]:
        owner = by_plugin.get(plugin.casefold())
        out.setdefault(plugin, (owner or {}).get("name"))
    return out


def _candidates(rows, by_plugin, by_modid, active_keys):
    """One candidate per missing patch (TRUE or UNKNOWN patch message, patch not active)."""
    out, seen = [], set()
    for row in rows:
        if row["class"] != "PATCH_AVAILABLE":
            continue
        patch_names = [p for p in row["patch_plugins"] if p.casefold() not in active_keys]
        if row["patch_plugins"] and not patch_names:
            continue
        nexus = [u for u in row["urls"] if u["nexus_mod_id"] and u["nexus_game"] == "skyrimspecialedition"]
        modid, source = None, None
        if nexus:
            modid, source = nexus[0]["nexus_mod_id"], "masterlist"
        else:
            owner = by_plugin.get(row["plugin"].casefold())
            if owner and isinstance(owner.get("modid"), int) and owner["modid"] > 0 \
                    and re.search(r"mod page|page of|on the .* page", row["text"], re.I):
                modid, source = owner["modid"], "catalogue:" + str(owner.get("name"))
        in_catalogue = [by_plugin[p.casefold()].get("name") for p in patch_names
                        if p.casefold() in by_plugin]
        if modid and source == "masterlist" and not patch_names and by_modid.get(modid):
            in_catalogue.append(by_modid[modid])
        in_catalogue = sorted(set(in_catalogue))
        key = (tuple(p.casefold() for p in patch_names), modid, row["plugin"].casefold(), row["text"])
        if key in seen:
            continue
        seen.add(key)
        candidate = {
            "id": hashlib.sha256(repr(key).encode("utf-8")).hexdigest()[:12],
            "trigger_plugin": row["plugin"], "target_plugins": row["target_plugins"],
            "patch_plugins": patch_names, "state": row["state"],
            "nexus_modid": modid, "modid_source": source,
            "nexus_url": NEXUS_MOD_URL.format(modid) if modid else None,
            "file_hint": patch_names[0] if patch_names else None,
            "file_id": None, "file_name": None, "file_check": None,
            "url_text": [u["url"] for u in row["urls"]],
            "catalogue_entries": in_catalogue,
            # NEEDS_FILE becomes PENDING_OWNER_CLICK once resolve_files picked an exact file
            "status": "COVERED_BY_CATALOGUE" if in_catalogue else (
                "NEEDS_FILE" if modid and patch_names else
                "MASTERLIST_URL_ONLY" if modid else "MASTERLIST_TEXT_ONLY"),
            "patch_for": _patch_for(row, by_plugin),
            "master_owners": _master_owners(row, by_plugin),
            "masterlist_text": row["text"]}
        out.append(candidate)
    return out


# ---------------------------------------------------------------- add path and click page

_TOKEN = re.compile(r"[a-z0-9]+")
_NOISE = {"esp", "esm", "esl", "patch", "patches", "compatibility", "compat", "for", "the", "and", "a"}
_OLD = {"ARCHIVED", "OLD_VERSION", "DELETED"}


def _tokens(text):
    return {t for t in _TOKEN.findall(str(text).casefold()) if t not in _NOISE}


def _name_score(name, hints):
    """How much of a file name is spelled in the hint plugin names (words of 3+ letters found
    inside the compact hint count by length), so "Moon and Star Patch" finds MoonandStar."""
    compact = "".join(re.sub(r"[^a-z0-9]", "", h.casefold()) for h in hints)
    words = _tokens(name)
    return sum(len(w) for w in words if len(w) >= 3 and w in compact)


def choose_patch_file(modid, hints, files, contents, *, limit=10):
    """Pick the file of a mod page that holds one of the patch plugins `hints`.

    `files` is the official Nexus file list (fileId, name, category, version, date) and
    `contents(modid, fileid)` the official archive index (plugin paths) or None when unknown.
    Files are tried by name overlap with the hints, newest first; the first whose archive index
    lists a hint wins (MATCH). When no index is available the best name match is returned as
    NAME_ONLY (checked again by patch_check after screening). Returns (file or None, check)."""
    import modops_add
    wanted = {h.casefold() for h in hints}
    words = set()
    for hint in hints:
        words |= _tokens(hint)
    rows = [f for f in files or [] if isinstance(f, dict) and type(f.get("fileId")) is int
            and str(f.get("category", "")).upper() not in _OLD]
    rows.sort(key=lambda f: (-_name_score(f.get("name", ""), hints), -int(f.get("date") or 0)))
    known_any, tried = False, rows[:limit]
    for row in tried:
        index = contents(modid, row["fileId"])
        if index is None:
            continue
        known_any = True
        plugins = {p.casefold() for p in modops_add.manifest_paths(index)["plugins"]}
        if plugins & wanted:
            return row, "MATCH"
    if not known_any and tried and _name_score(tried[0].get("name", ""), hints):
        return tried[0], "NAME_ONLY"
    return None, "NO_MATCH"


def resolve_files(report, *, files=None, contents=None):
    """Pick the exact patch file of every NEEDS_FILE candidate through the official Nexus
    metadata helpers (public GraphQL, no site automation). Mutates and returns the report."""
    import modops
    import modops_add
    files = files or modops.nexus_files
    contents = contents or modops_add.nexus_file_contents
    cache = {}
    for item in report["candidates"]:
        if item["status"] != "NEEDS_FILE":
            continue
        modid = item["nexus_modid"]
        try:
            if modid not in cache:
                cache[modid] = files(modid)
            row, check = choose_patch_file(modid, item["patch_plugins"], cache[modid], contents)
        except (modops.ModopsError, OSError, ValueError):
            row, check = None, "API_UNAVAILABLE"
        item["file_check"] = check
        if row is not None:
            item.update(file_id=row["fileId"], file_name=str(row.get("name") or ""),
                        status="PENDING_OWNER_CLICK",
                        nexus_url=NEXUS_MOD_URL.format(modid) + "?tab=files&file_id=" + str(row["fileId"]))
    report["counts"]["candidates_by_status"] = _tally(report["candidates"], "status")
    return report


def add_urls(report):
    """File page URLs the add path should screen: candidates with an exact patch file."""
    seen, urls = set(), []
    for item in report["candidates"]:
        if item["status"] == "PENDING_OWNER_CLICK" and item["file_id"] and item["nexus_url"] not in seen:
            seen.add(item["nexus_url"])
            urls.append(item["nexus_url"])
    return urls


def url_only(report):
    """Candidates the masterlist names without a patch plugin: the URL text is all there is."""
    return [{"trigger_plugin": c["trigger_plugin"], "nexus_modid": c["nexus_modid"],
             "url_text": c["url_text"], "masterlist_text": c["masterlist_text"]}
            for c in report["candidates"] if c["status"] == "MASTERLIST_URL_ONLY"]


def screen_candidates(report, catalogue, *, screen, **kwargs):
    """Screen candidates through the add path (`screen` is modops_add.screen_urls, injected so
    the network stays optional). A patch file of an installed mod page is screened as an
    additional file. Returns the screened rows."""
    urls = add_urls(report)
    return screen(urls, catalogue, additional_file=True, **kwargs) if urls else []


def _items_for(report, modid, fileid=None):
    """Candidates of one mod page for one file: those that picked exactly this file; only when none
    did, the unresolved ones that are still in play (a candidate dropped for its masters, or
    refused, never lends its targets or hints to another file of the page)."""
    page = [i for i in report["candidates"] if i["nexus_modid"] == modid]
    if fileid is None:
        return page
    exact = [i for i in page if i["file_id"] == fileid]
    if exact:
        return exact
    return [i for i in page if i["file_id"] is None
            and i["status"] not in ("TARGET_NOT_SELECTED", "REFUSED_BY_GATE")]


def patch_check(items, row):
    """Does the screened file hold the patch plugin the masterlist asks for?

    MATCH (a patch plugin is in the archive index), MISMATCH (the index is known and holds none
    of them), UNVERIFIED (no archive index; the file name alone is not proof) or NO_HINT."""
    hints = [p for item in items for p in item["patch_plugins"]]
    if not hints:
        return "NO_HINT"
    manifest = row.get("manifest") or {}
    if manifest.get("known"):
        have = {str(p).casefold() for p in manifest.get("plugins", [])}
        return "MATCH" if any(h.casefold() in have for h in hints) else "MISMATCH"
    return "UNVERIFIED"


def needs_pin(row, rules=None):
    """A FOMOD archive without a pinned option set cannot be installed unattended."""
    entry = row.get("entry") or {}
    if not (row.get("manifest") or {}).get("fomod"):
        return False
    pins = (rules or {}).get("fomod_choices", {}) if isinstance(rules, dict) else {}
    return not pins.get(f"{entry.get('modid')}:{entry.get('fileid')}")


def prepare_rows(report, results, rules=None):
    """Copies of screened rows with `patch_for` carried into the entry, a `patch_check` and
    `needs_pin` (FOMOD archive without a pin: listed, never applied automatically)."""
    out = []
    for row in results or []:
        entry = row.get("entry")
        if not isinstance(entry, dict) or not isinstance(entry.get("modid"), int):
            out.append(row)
            continue
        related = _items_for(report, entry["modid"], entry.get("fileid"))
        patch_for = sorted({t for item in related for t in item["patch_for"]})
        owners = sorted({o for item in related for o in (item.get("master_owners") or {}).values() if o})
        entry = dict(entry)
        if patch_for:
            entry["patch_for"] = patch_for
        # every mod whose plugin the patch masters must be installed with it (same size tier)
        needs = [o for o in owners if o != entry.get("name")]
        if needs:
            entry["requires"] = list(dict.fromkeys([*entry.get("requires", ()), *needs]))
        out.append({**row, "entry": entry, "patch_check": patch_check(related, row),
                    "needs_pin": needs_pin(row, rules)})
    return out


def click_entries(report, results, rules=None):
    """Catalogue-shaped entries with an exact modid and fileid for the click page, from screened
    rows of verdict ACCEPT or REVIEW. A row without a chosen file, or whose archive index lacks
    the patch plugin (MISMATCH), stays off the page."""
    entries = []
    for row in prepare_rows(report, results, rules):
        entry = row.get("entry")
        if not entry or row.get("verdict") not in ("ACCEPT", "REVIEW") or row.get("needs_pin"):
            continue
        if not (isinstance(entry.get("modid"), int) and isinstance(entry.get("fileid"), int)):
            continue
        if row.get("patch_check") == "MISMATCH":
            continue
        entries.append(entry)
    return entries


def mismatches(report, results):
    """Screened rows whose chosen file does not contain the needed patch plugin."""
    return [{"url": row.get("url"), "modid": row["entry"]["modid"],
             "fileid": row["entry"].get("fileid"), "archive_plugins": (row.get("manifest") or {}).get("plugins", []),
             "wanted": sorted({p for i in _items_for(report, row["entry"]["modid"], row["entry"].get("fileid"))
                               for p in i["patch_plugins"]})}
            for row in prepare_rows(report, results) if row.get("patch_check") == "MISMATCH"]


def write_click_page(entries, page, ctx=None):
    """The one owner page builder (modops.nexus_click_page). Previously requested clicks that have
    not arrived stay. With a Context the saved 4K and compatibility rows are kept as well."""
    import modops
    import modops_add
    import modops_owner_click as owner_click
    page = Path(page)
    pending = modops_add.pending_nexus_click_entries(page)
    have = {(e["modid"], e["fileid"]) for e in entries}
    merged = list(entries) + [p for p in pending if (p["modid"], p["fileid"]) not in have]
    if not merged:
        return None
    if ctx is not None and getattr(ctx, "downloads", None) is not None \
            and Path(ctx.downloads) / owner_click.OWNER_CLICK_PAGE == page:
        owner_click.write_page_with_state(ctx, merged)
        return page
    return modops.nexus_click_page(merged, page)


def selection_key_of(row):
    import modops_add
    return modops_add.selection_key(row)


def _size_of(ctx, catalogue):
    try:
        from modops_size import selected_size
        return selected_size(ctx, catalogue)
    except Exception:  # a test context without a size is described without one
        return None


def publish_candidates(ctx, catalogue, report, results, *, apply_fn=None, page=None,
                       per_row_fallback=False):
    """Hand screened candidates to the add path and the click page as pending owner clicks.

    `apply_fn(ctx, catalogue, results, include_review=True, selected_keys=[...])` defaults to
    modops_add.apply_selected. Returns selected keys, applied result, page path and mismatches.
    """
    import modops_add
    rules = getattr(ctx, "rules", None)
    prepared = prepare_rows(report, results, rules)
    entries = click_entries(report, results, rules)
    keys = []
    for row in modops_add.screened_rows(prepared):
        key = row.get("selection_key")
        entry = row.get("entry") or {}
        if key and row.get("verdict") in ("ACCEPT", "REVIEW") and                 isinstance(entry.get("fileid"), int) and row.get("patch_check") != "MISMATCH" \
                and not row.get("needs_pin"):
            keys.append(key)
    pins = [{"modid": r["entry"]["modid"], "fileid": r["entry"].get("fileid"),
             "name": r["entry"].get("name")} for r in prepared if r.get("needs_pin")]
    # screening verdicts go back onto the candidates: the page lists only confirmed files
    for r in prepared:
        entry = r.get("entry") or {}
        if not entry.get("modid"):
            continue
        for item in _items_for(report, entry.get("modid"), entry.get("fileid")):
            if item["file_id"] == entry.get("fileid"):
                item["patch_check"], item["needs_pin"] = r.get("patch_check"), bool(r.get("needs_pin"))
    downloads = getattr(ctx, "downloads", None)
    if downloads is not None:
        import modops_owner_click as owner_click
        owner_click.save_state(downloads, compat_candidates=report["candidates"],
                               needs_fomod_pin=[p for p in pins if isinstance(p["fileid"], int)])
    applied, refused = None, []
    if keys:
        import modops
        apply = apply_fn or modops_add.apply_selected
        try:
            applied = apply(ctx, catalogue, prepared, include_review=True, selected_keys=keys)
        except modops.ModopsError as exc:
            if not per_row_fallback or "owner-click page" in str(exc):
                raise
            # one refused row (a requirement, a budget) must not block the others
            done = []
            for key in keys:
                try:
                    fresh = modops.load_json(ctx.catalogue)
                    out = apply(ctx, fresh, prepared, include_review=True, selected_keys=[key])
                    done += list((out or {}).get("applied") or [])
                except modops.ModopsError as one:
                    row = next((r for r in prepared if r.get("selection_key") == key
                                or (r.get("entry") and selection_key_of(r) == key)), None)
                    cause = explain_refusal(one, (row or {}).get("entry") or {}, fresh,
                                            _size_of(ctx, fresh))
                    refused.append({"key": key, "reason": cause[:400]})
            applied = {"applied": done}
    written = write_click_page(entries, page, ctx) if (page and entries) else None
    return {"selected": keys, "applied": applied, "page": str(written) if written else None,
            "mismatches": mismatches(report, results), "needs_fomod_pin": pins, "refused": refused}


# ---------------------------------------------------------------- go stage

FILE_CACHE = "modops-compat-file-cache.json"
FILE_CACHE_MISS_SECONDS = 24 * 3600


def _cache_key(item):
    return f"{item['nexus_modid']}|" + "|".join(sorted(p.casefold() for p in item["patch_plugins"]))


def _cache_load(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _cache_apply(report, cache, now):
    """Reuse a file chosen on an earlier go (MATCH stays until the masterlist asks for something
    else; a miss is retried after a day), so the API is asked once per patch, not once per go."""
    for item in report["candidates"]:
        if item["status"] != "NEEDS_FILE":
            continue
        row = cache.get(_cache_key(item))
        if not isinstance(row, dict):
            continue
        if row.get("check") == "MATCH" and _exact(row.get("file_id")):
            item.update(file_id=row["file_id"], file_name=row.get("file_name") or "",
                        file_check="MATCH", status="PENDING_OWNER_CLICK",
                        nexus_url=NEXUS_MOD_URL.format(item["nexus_modid"]) + "?tab=files&file_id="
                        + str(row["file_id"]))
        elif now - float(row.get("at", 0) or 0) < FILE_CACHE_MISS_SECONDS:
            item["file_check"] = row.get("check")
            item["cached_miss"] = True
    return report


def _exact(value):
    return type(value) is int and value > 0


def _cache_store(report, cache, now, tried):
    for item in report["candidates"]:
        if item["id"] not in tried or item.get("cached_miss"):
            continue
        cache[_cache_key(item)] = {"check": item["file_check"], "file_id": item["file_id"],
                                   "file_name": item["file_name"], "at": now}
    return cache


def _tier_text(catalogue, name):
    from modops_size import size_policy, tier_of
    for e in (catalogue or {}).get("entries", ()):
        if isinstance(e, dict) and str(e.get("name", "")).casefold() == str(name).casefold():
            try:
                return f"tier {tier_of(e, size_policy(catalogue))}"
            except Exception:  # an entry without a tier is described without one
                return "tier unknown"
    return "not in the catalogue"


def not_selected_reason(item, selected, catalogue, size):
    """Why a candidate cannot go in at this size, or None. Every mod whose plugin the patch
    masters (the trigger plugin and the active() targets) must be selected; patch_for names the
    mods it patches and at least one of them must be selected."""
    parts = []
    for plugin, owner in (item.get("master_owners") or {}).items():
        if owner and owner.casefold() not in selected:
            role = "trigger" if plugin == item["trigger_plugin"] else "target"
            parts.append(f"{role} plugin {plugin} is owned by '{owner}' ({_tier_text(catalogue, owner)}), "
                         f"not selected at size {size}")
    targets = item["patch_for"]
    if targets and not any(t.casefold() in selected for t in targets) and not parts:
        parts.append("patch target " + ", ".join(f"'{t}' ({_tier_text(catalogue, t)})" for t in targets)
                     + f" not selected at size {size}")
    return "; ".join(parts) or None


def explain_refusal(exc, entry, catalogue, size):
    """Name the cause of an add-gate refusal: for a tier refusal the requires/patch_for entries
    above the selected size, else the gate's own text."""
    text = str(exc)
    if "require size" not in text:
        return text
    from modops_size import size_policy, tier_of
    policy, high = size_policy(catalogue), []
    names = {str(e.get("name", "")).casefold(): e for e in (catalogue or {}).get("entries", ())
             if isinstance(e, dict)}
    for field in ("requires", "patch_for"):
        for ref in entry.get(field, ()):
            owner = names.get(str(ref).casefold())
            try:
                tier = tier_of(owner, policy) if owner else None
            except Exception:
                tier = None
            if tier is not None and size is not None and tier > size:
                high.append(f"{field} '{ref}' is tier {tier}")
    cause = ", ".join(high) if high else (
        f"no requires/patch_for entry is above size {size}; the tier came from the plugin "
        "capacity of this batch or the page's own requirement list")
    return f"{text} ({cause})"


def go_stage(ctx, entries, *, report_fn=None, resolve=None, screen=None, apply_fn=None,
             clock=None):
    """The go stage. Returns a summary dict; raises only for programming errors.

    report_fn(ctx) -> report (default compat_patch_report), resolve(report) fills file ids
    (default resolve_files through the official Nexus helpers), screen(urls, catalogue, **kw)
    is modops_add.screen_urls, apply_fn the add path's apply_selected. All injectable for tests."""
    import time
    import modops
    import modops_add
    import modops_owner_click as owner_click
    clock = clock or time.time
    catalogue = modops.load_json(ctx.catalogue) if getattr(ctx, "catalogue", None) else {}
    scale = catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}
    if isinstance(scale, dict) and scale.get("compat_patches") is False:
        return {"status": "DISABLED"}
    report = (report_fn or compat_patch_report)(ctx)
    if report.get("status") == "NO_MASTERLIST" or "candidates" not in report:
        return {"status": "UNVERIFIED", "reason": "pinned masterlist not available"}
    selected = {str(e.get("name", "")).casefold() for e in entries or ()}
    from modops_size import selected_size, size_policy
    try:
        size = selected_size(ctx, catalogue) if catalogue else None
    except Exception:  # a context without a readable size is described without one
        size = None
    kept, dropped, reasons = [], 0, []
    for item in report["candidates"]:
        why = not_selected_reason(item, selected, catalogue, size)
        if why and item["status"] not in ("COVERED_BY_CATALOGUE",):
            dropped += 1  # a mod the patch masters is not part of this size or profile
            item["status"], item["not_selected_reason"] = "TARGET_NOT_SELECTED", why
            reasons.append(why)
        kept.append(item)
    report["candidates"] = kept
    summary = {"status": "OK", "candidates": len(kept), "target_not_selected": dropped,
               "target_not_selected_reasons": reasons}
    cache_path = Path(ctx.profile_dir) / FILE_CACHE
    cache = _cache_load(cache_path)
    now = clock()
    _cache_apply(report, cache, now)
    todo = [c for c in report["candidates"] if c["status"] == "NEEDS_FILE" and not c.get("cached_miss")]
    tried = {c["id"] for c in todo}
    if todo:
        try:
            (resolve or resolve_files)(report)
        except (modops.ModopsError, OSError, ValueError) as exc:
            summary["status"] = "UNVERIFIED"
            summary["reason"] = f"file list unavailable: {type(exc).__name__}"
        else:
            from modops_shared import atomic_replace_bytes
            try:
                atomic_replace_bytes(cache_path, (json.dumps(_cache_store(report, cache, now, tried),
                                     indent=1, sort_keys=True) + "\n").encode("utf-8"),
                                     make_parents=True)
            except OSError:
                pass
    unresolved = [c for c in report["candidates"] if c["status"] == "NEEDS_FILE"]
    if any(c.get("file_check") == "API_UNAVAILABLE" for c in unresolved):
        summary["status"] = "UNVERIFIED"
        summary["reason"] = "Nexus file list unavailable (offline or no API access)"
    write_report(ctx.profile_dir, report)
    results = []
    if add_urls(report):
        try:
            results = screen_candidates(report, catalogue, screen=screen or modops_add.screen_urls,
                                        ctx=ctx)
        except (modops.ModopsError, OSError, ValueError) as exc:
            summary["status"] = "UNVERIFIED"
            summary["reason"] = f"screening failed: {type(exc).__name__}: {exc}"
    try:
        published = publish_candidates(ctx, catalogue, report, results, apply_fn=apply_fn,
                                       per_row_fallback=True)
    except modops.ModopsError as exc:  # a gate (size, budget, requirements) refused the batch
        summary["status"] = "UNVERIFIED"
        summary["reason"] = f"add gate refused: {exc}"
        published = {"selected": [], "applied": None, "mismatches": [], "needs_fomod_pin": [],
                     "refused": []}
    applied = (published.get("applied") or {}).get("applied") or []
    if published.get("refused"):
        summary["status"] = "UNVERIFIED"
        summary["reason"] = f"{len(published['refused'])} row(s) refused by the add gate: "             + "; ".join(r["reason"] for r in published["refused"][:2])
        summary["refused"] = published["refused"]
        for refusal in published["refused"]:  # a refused file is not a download: nothing would install it
            try:
                fileid = int(str(refusal["key"]).rsplit("#", 1)[1])
            except (IndexError, ValueError):
                continue
            for item in report["candidates"]:
                if item["file_id"] == fileid:
                    item["status"], item["refused_reason"] = "REFUSED_BY_GATE", refusal["reason"]
        import modops_owner_click as owner_click
        owner_click.save_state(ctx.downloads, compat_candidates=report["candidates"])
    summary.update(applied=list(applied), selected=len(published["selected"]),
                   mismatches=len(published["mismatches"]),
                   needs_fomod_pin=len(published["needs_fomod_pin"]),
                   by_status=_tally(report["candidates"], "status"))
    write_report(ctx.profile_dir, report)
    # nothing may be pending for acquire (so resolve_nexus writes no page): show the rest anyway
    state = owner_click.load_state(ctx.downloads)
    if state.get("compat_candidates") or state.get("needs_fomod_pin"):
        pending = modops_add.pending_nexus_click_entries(Path(ctx.downloads) / owner_click.OWNER_CLICK_PAGE) \
            if (Path(ctx.downloads) / owner_click.OWNER_CLICK_PAGE).is_file() else []
        owner_click.write_page_with_state(ctx, pending)
    return summary


def summary_line(summary):
    if summary.get("status") in ("SKIPPED", "DISABLED"):
        return summary["status"]
    text = summary["status"]
    if summary.get("reason"):
        text += " (" + summary["reason"] + ")"
    if "by_status" in summary:
        text += f"; candidates {summary['candidates']}, " + ", ".join(
            f"{k} {v}" for k, v in summary["by_status"].items())
        text += f"; added to the catalogue {len(summary['applied'])}"
    return text


# ---------------------------------------------------------------- go hook

def write_report(profile_dir, report):
    from modops_shared import atomic_replace_bytes
    path = Path(profile_dir) / REPORT_NAME
    data = (json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    atomic_replace_bytes(path, data, make_parents=True)
    return path


def compat_patch_report(ctx, entries=None, *, masterlist_path=None):
    """Entry point for run_go: recompute from the active set and write the profile report.

    Reads only. Returns the report dict, or {"status": "NO_MASTERLIST"} when the pinned
    masterlist is missing or does not match its pin (nothing is written then).
    """
    import modops
    import modops_conflict_patch as cp
    import modops_conflicts as conflicts
    import modops_translate as tr
    from modops_stability import LOOT_MASTERLIST_PIN
    path = Path(masterlist_path) if masterlist_path else (
        ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml")
    try:
        masterlist = B.load_masterlist(path, LOOT_MASTERLIST_PIN["sha256"])
    except (B.MasterlistError, OSError, ValueError, KeyError):
        return {"status": "NO_MASTERLIST"}
    enabled = [m for m in conflicts.ordered_mods(ctx.profile_dir)]
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled)
    active = list(tr.active_plugins(ctx.profile_dir))
    names, seen = [], set()
    for plugin in [*modops.BASE_MASTERS, *active]:
        if plugin.casefold() not in seen:
            seen.add(plugin.casefold())
            names.append(plugin)
    order = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx))
             if p.casefold() in visible]
    game = getattr(ctx, "game", None)
    roots = ([Path(game) / "Data"] if game else []) + [ctx.mo2 / "mods" / m for m in enabled]
    facts = cp.FileFacts(roots, game)
    context = make_context(order, visible, facts, game)
    catalogue = None
    cat_path = getattr(ctx, "catalogue", None)
    if cat_path and Path(cat_path).is_file():
        try:
            catalogue = modops.load_json(cat_path)
        except (OSError, ValueError):
            catalogue = None
    report = build_report(masterlist, order, visible, context, catalogue, enabled)
    report["game_exe_version"] = pe_version(Path(game) / "SkyrimSE.exe") if game else None
    write_report(ctx.profile_dir, report)
    return report
