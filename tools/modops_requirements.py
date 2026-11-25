"""Fail-closed pre-acquire requirement closure for Dragon Break Workshop.

Nexus metadata uses only the official helpers in modops_add, cached per Nexus
modid/fileid/version for seven days. New candidates pass modops_add.screen_one
and its offline provenance checks; no separate acceptance rules are invented.
This report is an audit of declared requirements, not proof of runtime health.
"""
from __future__ import annotations

import copy
import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import time
from pathlib import Path

import modops
import modops_add as add
from modops_sources import (
    NexusGithubAdapter, RequirementsSchemaError, requirement_modid)
from modops_size import selected_size, tier_of, size_policy, selected_entry, SMOKE

SCHEMA = "modops.requirements.v1"
CACHE_SCHEMA = "modops.requirements-cache.v2"  # v1 includes schema-poisoned negative rows
CACHE_TTL = dt.timedelta(days=7)
NEGATIVE_TTL = dt.timedelta(days=1)
MAX_DEPTH = 3
DEFAULT_CALL_BUDGET = 400
DEFAULT_TIME_BUDGET = 600


def _time(value=None):
    if value is None:
        return dt.datetime.now(dt.timezone.utc)
    if value.tzinfo is None:
        raise ValueError("audit clock must be timezone-aware")
    return value.astimezone(dt.timezone.utc)


def _loaded_cache(path):
    """Damaged or stale profile cache is never a reason to disable a mod."""
    if not path.is_file():
        return {}
    try:
        value = modops.load_json(path)
        if (isinstance(value, dict) and value.get("schema") == CACHE_SCHEMA
                and isinstance(value.get("items"), dict)):
            return value["items"]
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _loaded_cursor(path, field="cursor"):
    """Durable regular/full cursor; callers never overwrite the other."""
    try:
        value = modops.load_json(path)
        if isinstance(value, dict) and value.get("schema") == CACHE_SCHEMA:
            cursor = value.get(field, 0)
            if type(cursor) is int and cursor >= 0:
                return cursor
    except (OSError, ValueError, TypeError):
        pass
    return 0


def _cache_key(modid, fileid, version):
    return json.dumps([modid, fileid, version], ensure_ascii=False,
                      separators=(",", ":"))


def _transport_failure(exc):
    """Distinguish service failure from a single poisoned GraphQL alias."""
    import http.client
    import urllib.error
    if isinstance(exc, RequirementsSchemaError):
        return True
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or exc.code >= 500
    if isinstance(exc, (urllib.error.URLError, OSError,
                        TimeoutError, ConnectionError, http.client.IncompleteRead)):
        return True
    message = str(exc).casefold()
    # modops.nexus_query unwraps GraphQL errors into this distinct message.
    # Individual synthetic/removed-mod errors without this marker still
    # bisect, preserving unrelated verified aliases.
    if "never downloading from website" in message or "undefinedfield" in message:
        return True
    return any(token in message for token in (
        "quota", "rate limit", "429", "http 5", "timeout", "timed out",
        "connection", "dns", "network", "service down",
        "outage", "metadata unavailable", "daily api"))


def _budgets(ctx):
    """Profile override or local-settings integer limits, never negative."""
    try:
        settings = modops.load_json(Path(os.environ.get(
            "MODOPS_LOCAL_SETTINGS",
            modops.ROOT / "config" / "local-settings.json")))
    except (OSError, ValueError, TypeError):
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    values = []
    for attr, default, minimum, maximum in (
            ("requirements_call_budget", DEFAULT_CALL_BUDGET, 0, 400),
            ("requirements_time_budget_seconds", DEFAULT_TIME_BUDGET, 0, 600)):
        value = getattr(ctx, attr, settings.get(attr, default))
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(attr + " must be an integer in range " +
                             str(minimum) + ".." + str(maximum))
        values.append(value)
    return tuple(values)


def _backup_catalogue(ctx, catalogue):
    """Keep at most five requirement audit backups, never under config/."""
    folder = Path(ctx.backup) / "requirements"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
        raise modops.ModopsError("requirements backup folder is linked")
    dest = folder / ("modlist-catalog-" + modops.now() + "-" +
                     os.urandom(4).hex() + ".json")
    shutil.copy2(ctx.catalogue, dest)
    try:
        modops.write_catalogue(ctx.catalogue, catalogue)
    except BaseException:
        shutil.copy2(dest, ctx.catalogue)
        raise
    # Delete only previously produced requirement backups, not user backups.
    for older in sorted(folder.glob("modlist-catalog-*.json"),
                        key=lambda path: path.stat().st_mtime_ns, reverse=True)[5:]:
        try: older.unlink()
        except OSError: pass
    return str(dest)


def curated_only(ctx, entries):
    """Existing non-network requires/patch_for plan filter, applied transitively."""
    chosen = list(entries)
    while True:
        active = {e["name"].casefold() for e in chosen}
        keep = [e for e in chosen if all(
            str(dep).casefold() in active
            for field in ("requires", "patch_for") for dep in e.get(field, ()))]
        if len(keep) == len(chosen):
            return keep
        chosen = keep


def _eligible(entry, selected, ctx):
    if entry.get("keep_disabled"):
        return "keep_disabled"
    quarantine_path = Path(ctx.profile_dir) / "modops-quarantine.json"
    if quarantine_path.is_file():
        try:
            quarantine = modops.load_json(quarantine_path)
            if not isinstance(quarantine, dict):
                return "quarantine inventory unverified"
            name = str(entry.get("name") or "")
            if name in quarantine:
                receipt = Path(ctx.mo2) / "mods" / name / ".modops-install.json"
                stamp = modops.sha256(receipt) if receipt.is_file() else ""
                if stamp == quarantine[name]:
                    return "quarantined by startup isolation"
        except (OSError, ValueError, TypeError):
            return "quarantine inventory unverified"
    if not selected_entry(entry, {}, selected):
        return "above selected size"
    if entry.get("enabled") is False:
        return "disabled"
    if any(fnmatch.fnmatch(str(entry["name"]).casefold(), str(rule.get("mod_glob", "")).casefold())
           for rule in ctx.rules.get("keep_disabled", []) if isinstance(rule, dict)
           and rule.get("mod_glob")):
        return "keep_disabled by policy"
    return None


def _game_master_present(ctx, name):
    """The named master must exist; do not assume missing DLC is installed."""
    if not getattr(ctx, "game", None):
        return False
    game_data = Path(ctx.game) / "Data"
    if not game_data.is_dir():
        return False
    key = name.casefold()
    try:
        return any(file.is_file() and file.name.casefold() == key
                   for file in game_data.iterdir())
    except OSError:
        return False


def _dlc_master(ctx, requirement):
    text = " ".join(str(requirement.get(key) or "")
                    for key in ("name", "dlcName", "modName")).casefold()
    for master in modops.BASE_MASTERS:
        if master.casefold() in text or master[:-4].casefold() in text:
            return master
    return None


def _find_header(ctx, entry, plugin):
    folder = Path(ctx.mo2) / "mods" / entry["name"]
    if not folder.is_dir() or folder.is_symlink():
        return None
    try:
        return next((f for f in folder.iterdir()
                     if f.is_file() and not f.is_symlink() and
                     f.name.casefold() == plugin.casefold()), None)
    except OSError:
        return None


def _verified_masters(path):
    """Bound the TES4 header and reject malformed MAST subrecord evidence."""
    from modops_conflicts import read_tes4
    with Path(path).open("rb") as stream:
        header = stream.read(24)
        if len(header) != 24 or header[:4] != b"TES4":
            raise ValueError("not an SSE TES4 header")
        length = int.from_bytes(header[4:8], "little")
        size = Path(path).stat().st_size
        if length > 8 * 1024 * 1024 or size < length + 24:
            raise ValueError("TES4 header size is unverified")
        return read_tes4(stream, size)["masters"]


def _disabled_plugin_names(entry):
    values = entry.get("disabled_plugins") or ()
    if isinstance(values, str):
        values = (values,)
    return {str(value).casefold() for value in values}


def _installed_master_index(ctx, entries, selected):
    """Actual enabled, eligible MO2 root plugin files; never modify or infer files.

    An installed FOMOD choice may be missing from catalogue['plugins'].
    Index only deployed root ESP/ESM/ESL files, not unselected FOMOD options,
    symlinks, or disabled/above-tier catalogue entries.
    """
    index = {}
    for entry in entries:
        if not isinstance(entry, dict) or _eligible(entry, selected, ctx) is not None:
            continue
        folder = Path(ctx.mo2) / "mods" / str(entry["name"])
        if (not folder.is_dir() or folder.is_symlink() or
                getattr(folder, "is_junction", lambda: False)()):
            continue
        try:
            disabled_plugins = _disabled_plugin_names(entry)
            for file in folder.iterdir():
                if (file.suffix.casefold() not in (".esp", ".esm", ".esl")
                        or not file.is_file() or file.is_symlink() or
                        file.name.casefold() in disabled_plugins):
                    continue
                index.setdefault(file.name.casefold(), []).append((entry, file))
        except OSError:
            # Lack of an inspectable file never proves a master is installed.
            continue
    return index


def _generated_output(entry):
    """An owned generator product is regenerated; stale masters are advisory."""
    name = str(entry.get("name") or "").casefold()
    return (entry.get("kind") == "generated" or any(
        name.startswith(prefix) for prefix in (
            "pgpatcher output", "dyndolod output", "easynpc output",
            "bodyslide output", "nemesis output", "pandora output")))


def _master_providers(entries, plugin, selected, ctx, *, consumer=None,
                      installed=None):
    """Source before CHT overlay; installed index supersedes catalogue hints."""
    candidates = []
    if installed is not None:
        iterator = (entry for entry, _ in installed.get(str(plugin).casefold(), ()))
    else:
        # Compatibility for direct callers; this is only a catalogue hint.
        iterator = (entry for entry in entries if isinstance(entry, dict) and
                    str(plugin).casefold() not in _disabled_plugin_names(entry) and
                    any(str(name).casefold() == str(plugin).casefold()
                        for name in entry.get("plugins", ())))
    for index, entry in enumerate(iterator):
        if (str(entry.get("name", "")).casefold() ==
                str(consumer or "").casefold() or
                _eligible(entry, selected, ctx) is not None):
            continue
        name = str(entry["name"]).casefold()
        is_overlay = (entry.get("kind") == "translation" or
                      name.startswith("cht -") or
                      "cht overlay" in name or
                      "traditional chinese" in name or
                      "translation overlay" in name)
        candidates.append((is_overlay, index, entry))
    return [item for _, _, item in sorted(candidates, key=lambda row: (row[0], row[1]))]


# Verified cross-provider identities of catalogue-local releases. These are
# explicit aliases, not fuzzy name matches or inferred Nexus downloads.
_NEXUS_ALIASES = {
    266: ("Unofficial Skyrim Special Edition Patch - USSEP",),
    120946: ("PGPatcher 2.4.0",),
    43158: ("Lux",),
    56095: ("Lux Orbis 4.5",),
    37085: ("Embers XD",),
}
# Explicitly interchangeable tools. User-supplied exclusive_groups are also
# consulted, but broad regex/category hints are not proof of interchangeability.
_KNOWN_ALTERNATIVES = (
    {"modids": [33746, 92109],
     "mod_names": ["Dynamic Animation Replacer", "Open Animation Replacer"]},
    {"modids": [3038, 60033],
     "mod_names": ["FNIS SE", "Fores New Idles in Skyrim SE - FNIS SE",
                   "Nemesis Unlimited Behavior Engine", "Nemesis",
                   "Pandora Behaviour Engine"]},
    {"modids": [32444],
     "mod_names": ["Address Library for SKSE Plugins",
                   "Address Library for SKSE Plugins VR", "VR Address Library"]},
)


def _alias_name_matches(value, canonical):
    """Exact name or an unambiguous version suffix (not an arbitrary prefix)."""
    value, canonical = str(value or "").casefold().strip(), str(canonical or "").casefold().strip()
    if not value or not canonical:
        return False
    if value == canonical:
        return True
    if value.startswith(canonical + " "):
        suffix = value[len(canonical) + 1:]
        return bool(re.match(r"v?\d", suffix))
    return False


def _declared_group_member(entry, group):
    modids = {str(mid) for mid in group.get("modids", ())
              if type(mid) is int or (isinstance(mid, str) and mid.isascii()
                                      and mid.isdecimal())}
    if str(entry.get("modid")) in modids:
        return True
    return any(_alias_name_matches(entry.get("name"), name)
               for name in group.get("mod_names", ()) if isinstance(name, str))


def _requirement_in_group(modid, label, group):
    if modid is not None and any(str(modid) == str(mid)
                                 for mid in group.get("modids", ())):
        return True
    return any(_alias_name_matches(label, name)
               for name in group.get("mod_names", ()) if isinstance(name, str))


def _different_runtime(label):
    """Incompatible VR/LE author-declarations must not trigger AE installs."""
    return bool(re.search(
        r"\b(?:sksevr|skyrim\s+vr|vr[- ]only|vr\s+edition|"
        r"legendary\s+edition|skyrim\s+le|oldrim|le[- ]only|vr)\b",
        str(label or ""), re.IGNORECASE))


def _reason(detail, state, *, evidence, action, reason=None, name=None, modid=None):
    detail.append({"name": name, "modid": modid, "state": state,
                   "evidence": evidence, "action": action,
                   "reason": reason})


def audit(ctx, *, adapter=None, now=None, offline=False, persist=True,
          cache_only=False, full=False):
    """Return (selected enabled entries, report); mutate only the owned catalogue.

    Failures are surfaced as typed BLOCKED rows. A cold offline audit never
    contacts a provider and never changes either the cache or catalogue.
    """
    adapter = adapter or NexusGithubAdapter()
    instant = _time(now)
    original = modops.load_json(ctx.catalogue)
    if not isinstance(original, dict) or not isinstance(original.get("entries"), list):
        raise modops.ModopsError("invalid requirement audit catalogue")
    working = copy.deepcopy(original)
    migration = []
    for item in working["entries"]:
        if not isinstance(item, dict) or not item.get("requirement_blocked"):
            continue
        # Only the former audit could have created this marker. Preserve
        # explicit owner keep_disabled and unrelated disabled catalogue rows.
        if item.get("enabled") is False and not item.get("keep_disabled"):
            item["enabled"] = True
            migration.append(item["name"])
            print("[requirements] restored legacy requirement-blocked " + item["name"])
        item.pop("requirement_blocked", None)
    chosen = selected_size(ctx, working)
    cache_path = Path(ctx.profile_dir) / "modops-requirements-cache.json"
    previous = _loaded_cache(cache_path)
    go_cursor = _loaded_cursor(cache_path)
    full_cursor = _loaded_cursor(cache_path, field="full_cursor")
    cache_cursor = full_cursor if full else go_cursor
    next_cursor = cache_cursor
    cache = dict(previous)
    metadata_cache = {}
    report_rows, memo, stack = {}, {}, []
    auto_added, reenables, blocked_names, deferred_names = [], [], set(), set()
    fetched, cache_hits, failed_calls = 0, 0, 0
    total_satisfied = 0
    evidence_pending = []
    call_budget, time_budget = _budgets(ctx)
    if full:
        # Explicit owner full preview is not constrained to a 400-call/600-s
        # window. Nexus rate-limit headers and early quota stop still apply.
        call_budget, time_budget = 1_000_000, 86_400
    started = time.monotonic()
    exhausted = False
    parent_requirements = {}
    fetch_failures = {}

    def enough_budget(cost):
        nonlocal exhausted
        # Stop before the next throttled Nexus call if it would violate the
        # deadline. No sleeping or daily-limit retries in this audit layer.
        next_call = getattr(modops, "_nexus_next_call", 0.0)
        if (offline or cost > call_budget - fetched or
                time.monotonic() - started >= time_budget or
                (adapter.__class__ is NexusGithubAdapter and
                 adapter._nexus is None and
                 (next_call - time.monotonic() > 5 or
                  next_call > started + time_budget))):
            exhausted = True
            return False
        return True

    def cached_value(entry):
        key = _cache_key(entry["modid"], entry.get("fileid"),
                         str(entry.get("version") or ""))
        item = cache.get(key)
        data = item.get("data") if isinstance(item, dict) else None
        if not isinstance(data, dict):
            return None, False
        try:
            observed = dt.datetime.fromisoformat(item["checked_utc"].replace("Z", "+00:00"))
            if observed.tzinfo is None:
                return data, False
            ttl = NEGATIVE_TTL if data.get("requirements_unverified") else CACHE_TTL
            fresh = dt.timedelta(0) <= instant - observed.astimezone(
                dt.timezone.utc) <= ttl
        except (TypeError, KeyError, ValueError):
            fresh = False
        return data, fresh

    def requirements_for(entry):
        key = _cache_key(entry["modid"], entry.get("fileid"),
                         str(entry.get("version") or ""))
        if key in parent_requirements:
            return parent_requirements[key]
        stale, _ = cached_value(entry)
        return stale

    def prefetch_parent_requirements():
        """Rolling stale-while-revalidate, bounded by calls and clock."""
        nonlocal fetched, cache_hits, failed_calls, next_cursor
        waiting = []
        for entry in working["entries"]:
            if (not isinstance(entry, dict) or
                    entry.get("kind") != "nexus" or
                    type(entry.get("modid")) is not int or
                    not entry.get("enabled", True) or
                    not selected_entry(entry, working, chosen)):
                continue
            key = _cache_key(entry["modid"], entry.get("fileid"),
                             str(entry.get("version") or ""))
            data, fresh = cached_value(entry)
            if fresh or offline:
                if data is not None:
                    parent_requirements[key] = data
                    cache_hits += 1
            else:
                waiting.append(entry)
        width = getattr(adapter, "requirements_batch_size", 1)
        if type(width) is not int or not 1 <= width <= 12:
            width = 1
        # Shift the starting batch when previous cache coverage changes; no
        # persistent poison alias can own the first page forever.
        if waiting:
            rotation = cache_cursor % len(waiting)
            next_cursor = cache_cursor + width
            waiting = waiting[rotation:] + waiting[:rotation]
        stopped = False

        def save(entry, value):
            key = _cache_key(entry["modid"], entry.get("fileid"),
                             str(entry.get("version") or ""))
            if not isinstance(value, dict):
                value = {"requirements_unverified": True, "requirements": []}
            parent_requirements[key] = value
            cache[key] = {"checked_utc": instant.isoformat(), "data": value}

        def fetch_batch(batch):
            nonlocal fetched, failed_calls, stopped
            if stopped or not batch:
                return
            unique = list(dict.fromkeys(entry["modid"] for entry in batch))
            cost = len(unique) if getattr(adapter, "_nexus", None) is not None else 1
            if not enough_budget(cost):
                stopped = True
                return
            # Charge even unsuccessful requests to the budget. A poison alias
            # must not cause unbounded recursive probes or repeated quota hits.
            fetched += cost
            try:
                if callable(getattr(adapter, "requirements_batch", None)):
                    result = adapter.requirements_batch(unique)
                else:
                    result = {mid: adapter.metadata(
                        {"kind": "nexus", "modid": mid}) for mid in unique}
                if not isinstance(result, dict):
                    raise ValueError("requirements batch returned no mapping")
            except Exception as exc:
                failed_calls += 1
                if _transport_failure(exc):
                    # Transport/HTTP5xx/quota failures halt this run's network
                    # fetches; never cache them as an individual bad modid.
                    stopped = True
                    for entry in batch:
                        fetch_failures[entry["modid"]] = type(exc).__name__
                    return
                if len(unique) == 1:
                    # An individual hidden/removed/moderated ID is negative
                    # for one day, allowing all later IDs to make progress.
                    for entry in batch:
                        save(entry, {"requirements_unverified": True,
                                     "requirements": [],
                                     "failure": type(exc).__name__})
                        fetch_failures[entry["modid"]] = type(exc).__name__
                    return
                middle = len(batch) // 2
                fetch_batch(batch[:middle])
                fetch_batch(batch[middle:])
                return
            for entry in batch:
                save(entry, result.get(entry["modid"]))

        for index in range(0, len(waiting), width):
            fetch_batch(waiting[index:index + width])
            if stopped:
                break

    prefetch_parent_requirements()
    installed_masters = _installed_master_index(ctx, working["entries"], chosen)

    def lookup_by_name(name):
        return next((entry for entry in working["entries"]
                     if isinstance(entry, dict) and
                     str(entry.get("name", "")).casefold() == name.casefold()), None)

    def lookup_by_modid(modid):
        return next((entry for entry in working["entries"]
                     if isinstance(entry, dict) and entry.get("modid") == modid
                     and type(entry.get("modid")) is int), None)

    # Index eligible catalogue identities once. Nexus declarations are soft:
    # do not recurse through hundreds of installed parents or re-enable an
    # explicitly disabled provider merely because a Nexus author listed it.
    soft_entries, soft_ids, soft_names, soft_alias_ids = [], {}, {}, {}

    def index_soft(entry):
        if not isinstance(entry, dict) or _eligible(entry, chosen, ctx) is not None:
            return
        if entry in soft_entries:
            return
        soft_entries.append(entry)
        name = str(entry.get("name") or "").casefold().strip()
        soft_names.setdefault(name, entry)
        mid = entry.get("modid")
        if type(mid) is int and mid > 0:
            soft_ids.setdefault(mid, entry)
        for alias_id, names in _NEXUS_ALIASES.items():
            if any(_alias_name_matches(entry.get("name"), alias)
                   for alias in names):
                soft_alias_ids.setdefault(alias_id, entry)
        declared = entry.get("aliases") or ()
        if isinstance(declared, (str, int)):
            declared = [declared]
        for alias in declared:
            key = requirement_modid({"modId": alias})
            if key is not None:
                soft_alias_ids.setdefault(key, entry)
            elif isinstance(alias, str):
                soft_names.setdefault(alias.casefold().strip(), entry)
        # Catalogue aliases require explicit positive integer identities.
        # Do not accept booleans/strings here (live Nexus nodes are separate).
        for alias in entry.get("nexus_alias_modids", ()) or ():
            if type(alias) is int and alias > 0:
                soft_alias_ids.setdefault(alias, entry)

    for initial in working["entries"]:
        index_soft(initial)

    def soft_provider(req_id, label):
        if req_id is not None and req_id in soft_ids:
            return soft_ids[req_id], "CATALOGUE_MODID"
        entry = soft_names.get(str(label).casefold().strip())
        if entry is not None:
            return entry, "CATALOGUE_NAME"
        if req_id is not None and req_id in soft_alias_ids:
            return soft_alias_ids[req_id], "CATALOGUE_ALIAS"
        groups = list(_KNOWN_ALTERNATIVES)
        groups.extend(rule for rule in ctx.rules.get("exclusive_groups", ())
                      if isinstance(rule, dict))
        for group in groups:
            if _requirement_in_group(req_id, label, group):
                for item in soft_entries:
                    if _declared_group_member(item, group):
                        return item, "ACTIVE_ALTERNATIVE"
        return None, None

    def metadata(item):
        """Full screened metadata is reserved for new prerequisites only."""
        nonlocal fetched, cache_hits, failed_calls
        kind = item.get("kind")
        if kind == "nexus":
            modid = item.get("modid")
            if type(modid) is not int or modid < 1:
                raise modops.ModopsError("Nexus requirement lacks exact modid")
            key = _cache_key(modid, item.get("fileid"),
                             str(item.get("version") or ""))
            if key in metadata_cache:
                return metadata_cache[key]
            data, fresh = cached_value(item)
            if fresh and isinstance(data.get("files"), list):
                metadata_cache[key] = data
                cache_hits += 1
                return data
        else:
            key = None
            data = None
        cost = 1
        if (kind == "nexus" and isinstance(adapter, NexusGithubAdapter)
                and adapter._nexus is None):
            cost = 5  # modFiles, mod, requirements, translations and contents
        if not enough_budget(cost):
            return data if data is not None and isinstance(data.get("files"), list) else None
        try:
            info = adapter.metadata(item)
            if not isinstance(info, dict):
                raise ValueError("metadata response not an object")
        except Exception as exc:
            failed_calls += 1
            fetch_failures[str(key)] = type(exc).__name__
            return data if data is not None and isinstance(data.get("files"), list) else None
        fetched += cost
        if key is not None:
            metadata_cache[key] = info
            cache[key] = {"checked_utc": instant.isoformat(), "data": info}
        return info

    def report(entry):
        name = str(entry["name"])
        return report_rows.setdefault(name.casefold(), {
            "name": name, "state": "SATISFIED", "requirements": [],
            "evidence": [], "action": "KEEP"})

    def block(entry, reason):
        name = str(entry["name"])
        rec = report(entry)
        rec["state"] = "BLOCKED"
        rec["action"] = "SKIP_THIS_RUN"
        rec.setdefault("blocking", [])
        if reason not in rec["blocking"]:
            rec["blocking"].append(reason)
        blocked_names.add(name.casefold())
        return False

    def hold(entry, reason):
        rec = report(entry)
        if rec["state"] != "BLOCKED":
            rec["state"] = "REQUIREMENTS_UNVERIFIED_THIS_RUN"
            rec["action"] = "SKIP_THIS_RUN"
        rec.setdefault("evidence", []).append("METADATA_FAILURE: " + reason)
        deferred_names.add(str(entry["name"]).casefold())
        return False

    def warn(entry, label, modid, reason, *, evidence="NEXUS_API",
             action="WARN"):
        """Review-only evidence cannot disable an installed curated baseline."""
        detail = report(entry)
        if detail["state"] == "SATISFIED":
            detail["state"] = "REVIEW"
            detail["action"] = "WARN"
        _reason(detail["requirements"], "REVIEW", evidence=evidence,
                action=action, name=label, modid=modid, reason=str(reason))
        return True

    def reenable(entry, parent):
        if entry.get("enabled", True):
            return True
        if entry.get("keep_installed") is True:
            return False  # owner decision: stays disabled, installed
        unavailable = _eligible(entry, chosen, ctx)
        if unavailable not in ("disabled", None):
            return False
        if type(entry.get("modid")) is int and entry.get("modid") > 0:
            group, present = add._exclusive(
                working, ctx.rules, entry.get("modid"),
                name=str(entry.get("name") or ""), category=entry.get("category") or "")
            if present:
                return False
            if add.exclusive_conflicts(ctx.rules, [
                    *(r for r in working["entries"] if r is not entry),
                    {**entry, "enabled": True}]):
                return False
        entry["enabled"] = True
        index_soft(entry)
        for plugin, providers in _installed_master_index(
                ctx, [entry], chosen).items():
            installed_masters.setdefault(plugin, []).extend(providers)
        reenables.append({"name": entry["name"], "required_by": parent})
        print("[requirements] re-enabled owner-disabled prerequisite " +
              entry["name"] + " for " + parent)
        return True

    def candidate(entry, parent, depth):
        """Resolve one absent Nexus/GitHub provider and stage only ACCEPT."""
        parsed = entry
        key = ("staged", parsed["kind"], parsed.get("modid")
               if parsed["kind"] == "nexus" else parsed["repo"].casefold())
        if key in stack:
            return None, "requirement cycle"
        if depth > MAX_DEPTH:
            return None, "requirement recursion beyond 3 levels"
        if parsed["kind"] == "github" and not parsed.get("tag"):
            return None, "GitHub requirement release tag is not pinned"
        try:
            first = metadata(parsed)
            if first is None:
                return None, "METADATA_FAILURE: requirements metadata unavailable"
            if parsed["kind"] == "nexus":
                chosen_file, message = add.choose_file(first.get("files", ()), parsed.get("fileid"))
                if chosen_file is None:
                    return None, "Nexus requirement file ambiguous: " + ", ".join(message)
                identity = dict(parsed, fileid=chosen_file["fileId"],
                                version=str(chosen_file.get("version") or first.get("version") or ""))
                # Reuse the first full response when the pinned fileId is
                # already represented, avoiding a duplicate Nexus fetch.
                info = (first if first.get("contents") is not None or
                        parsed.get("fileid") == identity["fileid"]
                        else metadata(identity))
                if info is None:
                    return None, "METADATA_FAILURE: requirements metadata unavailable"
                name = str(info.get("name") or "Nexus " + str(parsed["modid"]))
                version = str(chosen_file.get("version") or info.get("version") or "")
                if version and version not in name:
                    name += " " + version
            else:
                info = first
                name = str(info.get("name") or parsed["repo"])
                version = str(info.get("version") or "")
                if version and version not in name:
                    name += " " + version
                identity = dict(parsed, version=version)
            if lookup_by_name(name) is not None:
                return None, "duplicate requirement mod name " + name
            stub = {"name": name, "kind": parsed["kind"],
                    "requires": [], "plugins": [], "tier": chosen, "enabled": True,
                    "version": version}
            if parsed["kind"] == "nexus":
                stub.update(modid=parsed["modid"], fileid=identity["fileid"])
            else:
                stub.update(repo=parsed["repo"], tag=parsed.get("tag"))
            if not walk(stub, depth, supplied_info=info):
                return None, "nested requirement of " + name + " is not accepted"
            if parsed["kind"] == "nexus":
                url = ("https://www.nexusmods.com/skyrimspecialedition/mods/" +
                       str(parsed["modid"]))
                row = add.screen_one(
                    url, working, ctx=ctx, rules=ctx.rules,
                    file_id=identity["fileid"], nexus=lambda _id: info)
            else:
                url = ("https://github.com/" + parsed["repo"] +
                       "/releases/tag/" + parsed["tag"])
                row = add.screen_one(
                    url, working, ctx=ctx, rules=ctx.rules,
                    github=lambda *_: info)
            if row["verdict"] != "ACCEPT":
                return None, ("screened " + row["verdict"] + ": " +
                              "; ".join(row.get("blocking") or row.get("reasons") or []))
            add._verify_offline_selection(row)
            accepted = add._selected_entry(row)
            if accepted["name"] != name:
                return None, "screened requirement identity drift"
            # Declarations are soft here: keep only the hard edges this walk
            # staged, never a back-edge to an existing parent (no cycles).
            accepted["requires"] = [req for req in accepted.get("requires", [])
                                    if req in stub.get("requires", [])]
            if chosen == SMOKE:
                return None, "requirement is outside the fixed smoke tier"
            accepted["tier"] = chosen
            accepted["enabled"] = True
            accepted["why"] = "auto-added requirement of " + parent
            accepted["auto_requirement_of"] = [parent]
            # A single validated grow ensures all staged candidates, dependencies,
            # duplicate plugins and fixed capacity are checked together.
            proposal, _, _, _ = modops.grow_plan(
                working, {"entries": [accepted]}, ctx=ctx)
            if lookup_by_name(name) is not None:
                return None, "candidate identity already exists"
            inserted = next((e for e in proposal["entries"]
                             if e["name"].casefold() == name.casefold()), None)
            if inserted is None or inserted.get("tier", chosen) > chosen:
                return None, "candidate exceeds selected size"
            # Preserve references to all existing entries: the caller may be
            # auditing an existing parent while its prerequisites are staged.
            working["entries"].append(inserted)
            index_soft(inserted)
            auto_added.append({"name": name, "required_by": parent, "kind": parsed["kind"],
                               "modid": parsed.get("modid"), "source": url})
            return inserted, None
        except Exception as exc:
            return None, "METADATA_FAILURE: " + type(exc).__name__ + ": " + str(exc)

    def walk(entry, depth, supplied_info=None):
        nonlocal total_satisfied
        name = str(entry["name"])
        # Every existing catalogue row has its own audit identity. A deep
        # reference to that row is NOT a newly staged requirement, and a
        # catalogue cycle must not poison memo or disable the whole graph.
        staged = supplied_info is not None
        key = (("staged", entry.get("kind"),
                entry.get("modid") if entry.get("kind") == "nexus" else
                str(entry.get("repo") or "").casefold()) if staged else
               ("catalogue", name.casefold()))
        if key in stack:
            return False if staged else True
        if staged and depth > MAX_DEPTH:
            return False
        if key in memo:
            return memo[key]
        stack.append(key)
        detail = report(entry)
        accepted = True
        parent_installed = (Path(ctx.mo2) / "mods" / name).is_dir()
        soft_declaration_count = 0

        def need(provider, *, source, description, req_id=None):
            nonlocal accepted, total_satisfied
            # Local/translation fixture entries commonly have modid=0;
            # that is not a Nexus identity. Resolve such master providers
            # by the chosen catalogue name, never the first modid=0 entry.
            existing = (lookup_by_modid(req_id)
                        if type(req_id) is int and req_id > 0
                        else lookup_by_name(description))
            if existing is not None:
                blocked = _eligible(existing, chosen, ctx)
                if blocked == "disabled" and reenable(existing, name):
                    blocked = None
                if blocked is None:
                    if existing["name"].casefold() != name.casefold() and walk(
                            existing, depth):
                        # TES4 MAST names can have multiple legal source
                        # and CHT providers. Never bind a consumer to one
                        # arbitrary owner via persisted catalogue requires;
                        # the installed-master group gate checks availability.
                        if source != "TES4_HEADER" and existing["name"] not in entry.setdefault("requires", []):
                            entry["requires"].append(existing["name"])
                        if isinstance(existing.get("auto_requirement_of"), list):
                            parents = existing["auto_requirement_of"]
                            if name not in parents:
                                parents.append(name)
                        _reason(detail["requirements"], "SATISFIED", evidence=source,
                                action="CATALOGUE", name=existing["name"], modid=req_id)
                        total_satisfied += 1
                        return True
                    blocked = "dependency unavailable or cyclic"
                accepted = False
                transient = existing["name"].casefold() in deferred_names
                _reason(detail["requirements"],
                        "METADATA_FAILURE" if transient else "UNRESOLVABLE",
                        evidence=source, action="SKIP_THIS_RUN",
                        name=description, modid=req_id, reason=blocked)
                return False
            parsed = provider
            if parsed is None:
                accepted = False
                _reason(detail["requirements"], "UNRESOLVABLE", evidence=source,
                        action="BLOCK", name=description, modid=req_id,
                        reason="no approved source adapter or catalogue provider")
                return False
            resolved, failure = candidate(parsed, name, depth + 1)
            if resolved is None:
                accepted = False
                transient = str(failure).startswith("METADATA_FAILURE")
                _reason(detail["requirements"],
                        "METADATA_FAILURE" if transient else "UNRESOLVABLE",
                        evidence=source, action="SKIP_THIS_RUN",
                        name=description, modid=req_id, reason=failure)
                return False
            if resolved["name"] not in entry.setdefault("requires", []):
                entry["requires"].append(resolved["name"])
            _reason(detail["requirements"], "RESOLVABLE", evidence=source,
                    action="AUTO_ADDED", name=resolved["name"], modid=req_id)
            return True

        def soft_need(req, label):
            nonlocal total_satisfied
            req_id = requirement_modid(req)
            existing, evidence = soft_provider(req_id, label)
            if existing is not None:
                # Never turn a Nexus author's suggestion into a persisted
                # hard requires edge on an already-installed working parent.
                provenance = existing.get("auto_requirement_of")
                if (not parent_installed and isinstance(provenance, list)
                        and name not in provenance):
                    provenance.append(name)
                _reason(detail["requirements"], "SATISFIED",
                        evidence="NEXUS_API", action=evidence,
                        name=existing["name"], modid=req_id)
                total_satisfied += 1
                return True
            if req_id == 30379:
                root = getattr(ctx, "game", None)
                if root and (Path(root) / "skse64_loader.exe").is_file():
                    _reason(detail["requirements"], "SATISFIED",
                            evidence="NEXUS_API", action="GAME_ROOT_SKSE",
                            name="SKSE64", modid=req_id)
                    total_satisfied += 1
                    return True
                return warn(entry, label, req_id,
                            "SKSE64 game-root installation not verified")
            if _different_runtime(label):
                return warn(entry, label, req_id,
                            "other-runtime (VR/LE) declaration is not an AE prerequisite")
            # An author-declared Nexus suggestion must never stage an install
            # for an existing working parent. Patch hubs and large alternative
            # menus are also advisory, even for newly selected parents.
            patch_hub = (bool(entry.get("patch_for")) or
                         soft_declaration_count > 5 or
                         "patch hub" in name.casefold() or
                         "patch page" in name.casefold())
            if parent_installed or patch_hub:
                suggestion = ("suggested " + label + " (Nexus " +
                              (str(req_id) if req_id is not None else "unverified") + ")")
                return warn(entry, label, req_id,
                            suggestion + ("; installed parent, REVIEW only"
                                          if parent_installed else
                                          "; patch hub, REVIEW only"))
            unavailable = (lookup_by_modid(req_id) if req_id is not None else None)
            unavailable = unavailable or lookup_by_name(label)
            if unavailable is not None:
                return warn(entry, label, req_id, "catalogue provider ineligible: " +
                            str(_eligible(unavailable, chosen, ctx) or "unverified"))
            try:
                parsed = adapter.resolve(req)
            except Exception as exc:
                return warn(entry, label, req_id,
                            "source resolution failed: " + type(exc).__name__)
            if parsed is None:
                return warn(entry, label, req_id,
                            "no approved source adapter or catalogue provider")
            result, failure = candidate(parsed, name, depth + 1)
            if result is None:
                return warn(entry, label, req_id, failure)
            # Only a NEW parent may acquire a staged dependency as a hard
            # ordering edge. Existing parents remain active while new Nexus
            # suggestions wait for manual download.
            if not (Path(ctx.mo2) / "mods" / name).is_dir():
                if result["name"] not in entry.setdefault("requires", []):
                    entry["requires"].append(result["name"])
            _reason(detail["requirements"], "RESOLVABLE",
                    evidence="NEXUS_API", action="AUTO_ADDED",
                    name=result["name"], modid=req_id)
            return True

        try:
            curated = list(entry.get("requires") or [])
            for required in curated:
                provider = lookup_by_name(str(required))
                if provider is None:
                    accepted = False
                    _reason(detail["requirements"], "UNRESOLVABLE", evidence="CURATED",
                            action="BLOCK", name=str(required),
                            reason="named catalogue requirement missing")
                else:
                    need(None, source="CURATED", description=str(required))

            if entry.get("kind") == "nexus" and type(entry.get("modid")) is int:
                try:
                    info = (supplied_info if supplied_info is not None else
                            requirements_for(entry))
                except Exception as exc:
                    info = None
                    fetch_failures[entry["modid"]] = type(exc).__name__
                if (not isinstance(info, dict) or
                        info.get("requirements_unverified") or
                        not isinstance(info.get("requirements"), list)):
                    detail["evidence"].append("METADATA_FAILURE")
                    if curated:
                        detail["evidence"].append("curated requires fallback")
                    elif (Path(ctx.mo2) / "mods" / name).is_dir():
                        # Already installed: never deactivate the owner's
                        # baseline just because Nexus is unavailable.
                        detail["state"] = "METADATA_FAILURE"
                        detail["action"] = "KEEP_LAST_GOOD"
                    else:
                        accepted = False
                        _reason(detail["requirements"], "METADATA_FAILURE",
                                evidence="NEXUS_API", action="SKIP_THIS_RUN", name=name,
                                reason="requirements metadata unavailable")
                else:
                    detail["evidence"].append("NEXUS_API")
                    # A known DLC expansion is hard; every other author
                    # declaration is soft. Determine patch-hub admission
                    # before processing individual Nexus suggestions.
                    soft_declaration_count = sum(
                        isinstance(req, dict) and
                        not (req.get("externalRequirement") and _dlc_master(ctx, req))
                        for req in info["requirements"])
                    for req in info["requirements"]:
                        if not isinstance(req, dict):
                            warn(entry, "malformed requirement row", None,
                                 "malformed author-declared Nexus requirement")
                            continue
                        label = str(req.get("modName") or req.get("name") or
                                    req.get("dlcName") or req.get("url") or "unknown")
                        if req.get("externalRequirement"):
                            master = _dlc_master(ctx, req)
                            if master:
                                if _game_master_present(ctx, master):
                                    _reason(detail["requirements"], "SATISFIED",
                                            evidence="DLC", action="GAME_DATA", name=master)
                                    total_satisfied += 1
                                else:
                                    accepted = False
                                    _reason(detail["requirements"], "UNRESOLVABLE",
                                            evidence="DLC", action="BLOCK", name=master,
                                            reason="missing required DLC master")
                                continue
                        soft_need(req, label)

            # TES4 installed headers override incomplete public archive manifests.
            # When an archive has not arrived, leave verification pending until
            # the installed-header guard following acquisition.
            for plugin in entry.get("plugins") or []:
                if str(plugin).casefold() in _disabled_plugin_names(entry):
                    continue
                file = _find_header(ctx, entry, str(plugin))
                if file is None:
                    evidence_pending.append({"mod": name, "plugin": plugin,
                                             "state": "PENDING_ARCHIVE"})
                    if _generated_output(entry):
                        warn(entry, str(plugin), None,
                             "regenerate: generated output plugin not installed",
                             evidence="GENERATED_TES4", action="REGENERATE")
                    continue
                try:
                    masters = _verified_masters(file)
                except (OSError, ValueError) as exc:
                    if _generated_output(entry):
                        warn(entry, str(plugin), None,
                             "regenerate: generated TES4 header unavailable: " + str(exc),
                             evidence="GENERATED_TES4", action="REGENERATE")
                    else:
                        accepted = False
                        _reason(detail["requirements"],
                                "METADATA_FAILURE" if isinstance(exc, OSError)
                                else "UNRESOLVABLE",
                                evidence="TES4_HEADER", action="SKIP_THIS_RUN",
                                name=plugin, reason="unverified master header: " + str(exc))
                    continue
                for master in masters:
                    if _game_master_present(ctx, master):
                        _reason(detail["requirements"], "SATISFIED",
                                evidence="TES4_HEADER", action="GAME_DATA", name=master)
                        total_satisfied += 1
                        continue
                    # Deployed FOMOD selections and generated files are more
                    # authoritative than a possibly incomplete catalogue list.
                    # An existing cyclic/pending provider is already installed:
                    # do not recurse through its unrelated dependencies here.
                    owners = installed_masters.get(str(master).casefold(), ())
                    if any(owner["name"].casefold() == name.casefold()
                           for owner, _ in owners):
                        _reason(detail["requirements"], "SATISFIED",
                                evidence="TES4_HEADER", action="INSTALLED_SELF",
                                name=master)
                        total_satisfied += 1
                        continue
                    providers = _master_providers(
                        working["entries"], master, chosen, ctx, consumer=name,
                        installed=installed_masters)
                    if providers:
                        provider = providers[0]
                        _reason(detail["requirements"], "SATISFIED",
                                evidence="TES4_HEADER", action="INSTALLED_OWNER",
                                name=provider["name"])
                        total_satisfied += 1
                    elif _generated_output(entry):
                        warn(entry, str(master), None,
                             "regenerate: missing generated-output master " + str(master),
                             evidence="GENERATED_TES4", action="REGENERATE")
                    else:
                        accepted = False
                        _reason(detail["requirements"], "UNRESOLVABLE",
                                evidence="TES4_HEADER", action="BLOCK", name=master,
                                reason="missing master with no enabled eligible provider")
            for required in entry.get("patch_for") or []:
                provider = lookup_by_name(str(required))
                if provider is None or _eligible(provider, chosen, ctx) is not None:
                    accepted = False
                    _reason(detail["requirements"], "UNRESOLVABLE",
                            evidence="CATALOGUE_PATCH", action="BLOCK", name=str(required),
                            reason="patch parent not enabled at selected size")
            if not accepted:
                states = {row["state"] for row in detail["requirements"]}
                if "METADATA_FAILURE" in states and "UNRESOLVABLE" not in states:
                    hold(entry, "upstream requirements unavailable")
                else:
                    block(entry, "one or more requirements unavailable")
            memo[key] = accepted
            return accepted
        finally:
            stack.pop()

    # Audit all initially enabled entries, including those the existing named
    # requirement cascade would silently skip. New prerequisites recurse first.
    originals = [e for e in list(working["entries"]) if isinstance(e, dict)
                 and e.get("enabled", True) and
                 selected_entry(e, working, chosen)]
    for row in originals:
        walk(row, 0)

    # Any failed provider disables dependents and patches transitively.
    while True:
        active = {entry["name"].casefold() for entry in working["entries"]
                  if isinstance(entry, dict) and entry.get("enabled", True)
                  and selected_entry(entry, working, chosen)
                  and entry["name"].casefold() not in blocked_names | deferred_names}
        new_blocked = []
        for row in working["entries"]:
            if (not isinstance(row, dict) or not row.get("enabled", True) or
                    not selected_entry(row, working, chosen) or
                    row["name"].casefold() in blocked_names | deferred_names):
                continue
            missing = [name for key in ("requires", "patch_for")
                       for name in row.get(key, ()) if name.casefold() not in active]
            if missing:
                new_blocked.append((row, missing))
        if not new_blocked:
            break
        for row, missing in new_blocked:
            if any(str(name).casefold() in deferred_names for name in missing):
                hold(row, "dependent requirements unavailable: " + ", ".join(missing))
            else:
                block(row, "dependency cascade: " + ", ".join(missing))
    # No requirement verdict is ever written into the catalogue's enabled
    # field. Both proven and uncertain holds are run-only report decisions.

    # A prerequisite staged for a parent that later fails is not a reason to
    # install the prerequisite by itself. Retain shared prerequisites required
    # by any other active parent, pruning bottom-up for nested chains.
    for item in reversed(list(auto_added)):
        key = item["name"].casefold()
        staged_row = lookup_by_name(item["name"])
        soft_parents = {str(parent).casefold()
                        for parent in (staged_row or {}).get("auto_requirement_of", ())}
        needed = any(
            row.get("enabled", True) and
            row["name"].casefold() not in blocked_names | deferred_names and
            row["name"].casefold() != key and
            (row["name"].casefold() in soft_parents or
             any(str(req).casefold() == key for req in row.get("requires", ())))
            for row in working["entries"] if isinstance(row, dict))
        if needed:
            continue
        working["entries"] = [row for row in working["entries"]
                              if not (isinstance(row, dict) and
                                      row["name"].casefold() == key)]
        auto_added.remove(item)
        dropped = report_rows.get(key)
        if dropped:
            dropped["state"] = "DISCARDED"
            dropped["action"] = "ORPHAN_NOT_ADDED"

    # Re-enable a disabled catalogue row only if an accepted dependent still
    # needs it; otherwise leave the owner's original disabled state intact.
    for item in list(reenables):
        key = item["name"].casefold()
        needed = any(
            row.get("enabled", True) and
            row["name"].casefold() not in blocked_names | deferred_names and
            row["name"].casefold() != key and
            any(str(req).casefold() == key for req in row.get("requires", ()))
            for row in working["entries"] if isinstance(row, dict))
        if not needed:
            restored = lookup_by_name(item["name"])
            if restored is not None:
                restored["enabled"] = False
            reenables.remove(item)

    # A failed/uncertain parent must not persist a requires link to an
    # orphan that was just pruned. Doing so would let read_catalogue silently
    # disable that parent on every subsequent run.
    original_by_name = {
        item["name"].casefold(): item for item in original["entries"]
        if isinstance(item, dict) and isinstance(item.get("name"), str)}
    for row in working["entries"]:
        if (not isinstance(row, dict) or
                row["name"].casefold() not in blocked_names | deferred_names):
            continue
        old = original_by_name.get(row["name"].casefold())
        if old is None:
            continue
        if "requires" in old:
            row["requires"] = copy.deepcopy(old["requires"])
        else:
            row.pop("requires", None)

    # Warning totals are by affected parent; reasons count individual Nexus
    # declarations and remain visible without weakening hard safety gates.
    warning_reasons = {}
    for rec in report_rows.values():
        for requirement in rec["requirements"]:
            if requirement["state"] == "REVIEW":
                reason = str(requirement.get("reason") or "unknown")
                warning_reasons[reason] = warning_reasons.get(reason, 0) + 1

    # Count unique added/blocked providers rather than repeated assertions.
    output = {
        "schema": SCHEMA, "audited_utc": instant.isoformat(),
        "size": chosen, "parents": [report_rows[key] for key in sorted(report_rows)],
        "summary": {
            "satisfied": total_satisfied, "auto_added": len(auto_added),
            "waiting_for_download": sum(not (Path(ctx.mo2) / "mods" / item["name"]).is_dir()
                                        for item in auto_added),
            "blocked": sum(row["state"] == "BLOCKED"
                           for row in report_rows.values()),
            "unverified_this_run": sum(
                row["state"] == "REQUIREMENTS_UNVERIFIED_THIS_RUN"
                for row in report_rows.values()),
            "warned": sum(row["state"] == "REVIEW"
                          for row in report_rows.values()),
            "keep_last_good": sum(
                row.get("action") == "KEEP_LAST_GOOD"
                for row in report_rows.values()),
            "reenabled": len(reenables)},
        "auto_added": auto_added, "reenabled": reenables,
        "warning_reasons": dict(sorted(warning_reasons.items())),
        "metadata_failures": failed_calls, "call_budget": call_budget,
        "time_budget_seconds": time_budget, "budget_exhausted": exhausted,
        "legacy_restored": migration,
        "pending_master_evidence": evidence_pending,
        "cached": cache_hits, "fetched": fetched, "offline": offline,
        "full_audit": full,
    }
    cache_document = {"schema": CACHE_SCHEMA, "items": cache,
                      "cursor": go_cursor if full else next_cursor,
                      "full_cursor": next_cursor if full else full_cursor}
    if persist and not offline:
        Path(ctx.profile_dir).mkdir(parents=True, exist_ok=True)
        # Only auto-added candidates, dependency links, owner re-enables and
        # legacy marker migration may change catalogue bytes.
        if working != original:
            output["catalogue_backup"] = _backup_catalogue(ctx, working)
        if cache != previous or next_cursor != cache_cursor:
            modops.write_json(cache_path, cache_document)
        modops.write_json(Path(ctx.profile_dir) / "modops-requirements.json", output)
    elif cache_only and not offline and (cache != previous or next_cursor != cache_cursor):
        # Dry-run may retain only fetched metadata. No catalogue, backup,
        # modlist/plugins, or report writes are allowed.
        Path(ctx.profile_dir).mkdir(parents=True, exist_ok=True)
        modops.write_json(cache_path, cache_document)
    selected = (modops.read_catalogue(ctx) if persist and not offline else
                [dict(row) for row in working["entries"]
                 if isinstance(row, dict) and row.get("enabled", True) and
                 selected_entry(row, working, chosen)])
    selected = [row for row in selected if
                row["name"].casefold() not in blocked_names | deferred_names]
    # Presentation belongs to run_requirements_dry_run, not the audit
    # library; one CLI summary must agree exactly with report["summary"].
    return curated_only(ctx, selected), output





def audit_installed_masters(ctx, entries, report):
    """Second, offline gate after verified archives are installed, before profile activation.

    This cannot infer a Nexus provider from an arbitrary missing master. Those
    parents are disabled; no unknown dependency is silently auto-selected.
    """
    original = modops.load_json(ctx.catalogue)
    catalogue = copy.deepcopy(original)
    chosen = selected_size(ctx, catalogue)
    rows = {row["name"].casefold(): row for row in report["parents"]}
    disabled = set()
    master_groups = {}
    installed = _installed_master_index(ctx, entries, chosen)
    # Use the same deployed-root inventory for *consumers* as for providers.
    # FOMOD-chosen plugins are frequently absent from catalogue["plugins"].
    installed_by_owner = {}
    for providers in installed.values():
        for owner, file in providers:
            installed_by_owner.setdefault(owner["name"].casefold(), []).append(file)

    def review_generated(item, master, reason):
        if item["state"] == "SATISFIED":
            item["state"], item["action"] = "REVIEW", "WARN"
        _reason(item["requirements"], "REVIEW", evidence="GENERATED_TES4",
                action="REGENERATE", name=str(master),
                reason="regenerate: " + str(reason))

    for entry in entries:
        name = entry["name"]
        item = rows.setdefault(name.casefold(), {
            "name": name, "state": "SATISFIED", "requirements": [],
            "evidence": [], "action": "KEEP"})
        deployed = installed_by_owner.get(name.casefold(), ())
        deployed_names = {file.name.casefold() for file in deployed}
        # Declared but not deployed outputs remain pending, and generated
        # outputs retain their regenerate advice. They are not proof of a
        # masterless plugin.
        for plugin in entry.get("plugins") or []:
            if str(plugin).casefold() in _disabled_plugin_names(entry):
                continue
            if str(plugin).casefold() not in deployed_names:
                item.setdefault("evidence", []).append(
                    "TES4_HEADER_PENDING_OR_NOT_INSTALLED: " + str(plugin))
                if _generated_output(entry):
                    review_generated(item, plugin, "generated output plugin not installed")
        for path in deployed:
            plugin = path.name
            try:
                masters = _verified_masters(path)
            except (OSError, ValueError) as exc:
                masters = None
                if _generated_output(entry):
                    review_generated(item, plugin,
                                     "generated TES4 header unavailable: " + str(exc))
                else:
                    _reason(item["requirements"], "UNRESOLVABLE",
                            evidence="TES4_HEADER", action="BLOCK", name=plugin,
                            reason="unverified master header: " + str(exc))
                    disabled.add(name.casefold())
            for master in masters or []:
                if _game_master_present(ctx, master):
                    _reason(item["requirements"], "SATISFIED",
                            evidence="INSTALLED_TES4", action="GAME_DATA", name=master)
                    report["summary"]["satisfied"] += 1
                else:
                    # Verify actual installed plugin bytes, including an
                    # unlisted FOMOD selection and the parent's own folder.
                    candidates = _master_providers(
                        entries, master, chosen, ctx, installed=installed)
                    verified_owners = set()
                    for provider in candidates:
                        source = _find_header(ctx, provider, master)
                        if source is None:
                            continue
                        try:
                            _verified_masters(source)
                        except (OSError, ValueError):
                            continue
                        verified_owners.add(provider["name"].casefold())
                    if verified_owners:
                        # A source/CHT group remains supplied while any
                        # verified enabled owner survives the cascade.
                        master_groups.setdefault(name.casefold(), []).append(
                            verified_owners)
                        _reason(item["requirements"], "SATISFIED",
                                evidence="INSTALLED_TES4", action="ENABLED_MOD",
                                name=master)
                        report["summary"]["satisfied"] += 1
                    elif _generated_output(entry):
                        review_generated(item, master,
                                         "missing generated-output master " + str(master))
                    else:
                        disabled.add(name.casefold())
                        _reason(item["requirements"], "UNRESOLVABLE",
                                evidence="INSTALLED_TES4", action="BLOCK", name=master,
                                reason=("required master has no verified enabled provider"
                                        if candidates else
                                        "missing master with no enabled provider"))

    while True:
        active = {e["name"].casefold() for e in entries} - disabled
        cascade = {e["name"].casefold() for e in entries
                   if any(str(dep).casefold() not in active for field in
                          ("requires", "patch_for") for dep in e.get(field, ())) or
                   any(not (owners & active) for owners in
                       master_groups.get(e["name"].casefold(), ()))}
        if not cascade - disabled:
            break
        for name in cascade - disabled:
            _reason(rows[name]["requirements"], "UNRESOLVABLE",
                    evidence="CATALOGUE", action="BLOCK",
                    name=rows[name]["name"], reason="dependency was blocked after archive inspection")
        disabled.update(cascade)

    if disabled:
        for name in disabled:
            target = rows[name]
            target["state"] = "BLOCKED"
            target["action"] = "SKIP_THIS_RUN"
        # Never disable an owner's catalogue entry even after a malformed
        # installed header or a temporary antivirus file lock. Only this run's
        # profile plan is filtered.
    report["summary"]["blocked"] = sum(row["state"] == "BLOCKED" for row in rows.values())
    report["summary"]["warned"] = sum(row["state"] == "REVIEW" for row in rows.values())
    warning_reasons = {}
    for rec in rows.values():
        for req in rec.get("requirements", ()):
            if req.get("state") == "REVIEW":
                reason = str(req.get("reason") or "unknown")
                warning_reasons[reason] = warning_reasons.get(reason, 0) + 1
    report["warning_reasons"] = dict(sorted(warning_reasons.items()))
    report["parents"] = [rows[key] for key in sorted(rows)]
    report["installed_master_checked"] = True
    modops.write_json(Path(ctx.profile_dir) / "modops-requirements.json", report)
    return curated_only(ctx, [
        row for row in entries if row["name"].casefold() not in disabled])

def _version_identity(name):
    """Conservative same-mod identity for installed version-suffixed folders."""
    text = str(name).casefold().strip()
    # Bare Part 1/Part 2 are different components, not release revisions.
    # Only a dotted version group may be stripped without matching modid.
    return re.sub(r"(?:[\s_-]+v?\d+\.\d+(?:[._-]\d+)*)$", "", text)


def _installed_requirement_evidence(ctx, entries, pending=frozenset()):
    """Side-effect-free inventory: never call requires_install/repair helpers.

    pending: casefolded names of providers whose verified archive is present and
    scheduled for install in this run; they count as available.
    """
    root = Path(ctx.mo2) / "mods"
    folders, receipt_by_modid = {}, {}
    if root.is_dir():
        for folder in root.iterdir():
            if (folder.is_dir() and not folder.is_symlink() and
                    not getattr(folder, "is_junction", lambda: False)()):
                name = folder.name.casefold()
                folders[name] = folder
                receipt = folder / ".modops-install.json"
                if receipt.is_file() and not receipt.is_symlink():
                    try:
                        evidence = modops.load_json(receipt)
                        if not isinstance(evidence, dict):
                            continue
                        modid = evidence.get("modid")
                        fileid = evidence.get("fileid")
                        if type(modid) is int and modid > 0:
                            # A different fileId is still an installed prior
                            # release; never interpret an update as absence.
                            receipt_by_modid.setdefault(modid, []).append(
                                (name, fileid))
                    except (OSError, ValueError, TypeError):
                        pass
    active = set()
    modlist = Path(ctx.profile_dir) / "modlist.txt"
    if modlist.is_file():
        for line in modlist.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("+") and line[1:].strip():
                active.add(line[1:].strip().casefold())
    by_name = {entry["name"].casefold(): entry for entry in entries}
    try:
        catalogue = modops.load_json(ctx.catalogue)
    except (OSError, ValueError):
        catalogue = {}
    full = [item for item in catalogue.get("entries", [])
            if isinstance(item, dict) and isinstance(item.get("name"), str)]
    full.extend(entry for entry in entries if entry not in full)
    def available(requirement):
        key = str(requirement).casefold()
        target = by_name.get(key)
        aliases = {key}
        if (target is not None and type(target.get("modid")) is int
                and target["modid"] > 0):
            aliases.update(item["name"].casefold() for item in full
                           if type(item.get("modid")) is int and
                           item["modid"] == target["modid"])
            aliases.update(name for name, old_fileid in
                           receipt_by_modid.get(target["modid"], ()))
        if aliases & pending:
            return True
        version_keys = {_version_identity(name) for name in aliases}
        # Any installed prior release or already-active provider counts; a
        # changed fileId, receipt or incomplete payload is an update, not a
        # newly missing prerequisite.
        return any(name in folders or name in active for name in aliases) or any(
            _version_identity(name) in version_keys
            for name in folders.keys() | active)
    return folders, active, available


def deactivate_waiting_parents(ctx, entries, *, dry_run=False, pending_providers=frozenset()):
    """Disable currently installed parents whose newly required mods are absent.

    Only the owner profile modlist/plugins entries are changed; use the same
    atomic text writes and rollback discipline as deactivate_stale_cht_fill.
    The final go write_profile re-enables parents after verified arrivals.
    pending_providers: names of requirements whose verified archives are present
    and scheduled for install in the same run; they are not absent.
    """
    pending_providers = frozenset(str(n).casefold() for n in pending_providers)
    by_name = {str(row["name"]).casefold(): row for row in entries}
    folders, active, available = _installed_requirement_evidence(
        ctx, entries, pending_providers)
    waiting = {name for name, entry in by_name.items()
               if name in active and name in folders and
               any(not available(req) for req in entry.get("requires", ()))}
    if not waiting:
        return []

    # Read-only, complete graph before the first profile write. This includes
    # explicit requires/patch_for and TES4 masters of *installed* plugins.
    depends_on = {}
    master_groups = {}
    plugin_owners = {}
    for name, entry in by_name.items():
        if name not in active:
            continue
        depends_on[name] = {
            str(req).casefold()
            for key in ("requires", "patch_for")
            for req in entry.get(key, ())}
        disabled = _disabled_plugin_names(entry)
        for plugin in entry.get("plugins", ()):
            if str(plugin).casefold() not in disabled:  # a disabled plugin supplies no master
                plugin_owners.setdefault(str(plugin).casefold(), set()).add(name)
    for name, entry in by_name.items():
        if name not in active:
            continue
        for plugin in entry.get("plugins", ()):
            file = _find_header(ctx, entry, str(plugin))
            if file is None:
                continue
            try:
                masters = _verified_masters(file)
            except (OSError, ValueError) as exc:
                print("[requirements] BLOCKED unsafe deactivation: TES4 master "
                      "inventory unverified for " + entry["name"])
                raise modops.ModopsError(
                    "waiting-parent safety: TES4 master inventory unverified: " +
                    str(exc)) from exc
            for master in masters:
                owners = plugin_owners.get(str(master).casefold(), set())
                # The master remains available while ANY other active owner
                # survives. An affected CHT overlay cannot by itself cascade
                # to a dependent when the source owner remains active.
                other_owners = owners - {name}
                if other_owners:
                    master_groups.setdefault(name, []).append(other_owners)

    affected = set(waiting)
    while True:
        next_affected = affected | {
            name for name, dependencies in depends_on.items()
            if name in active and (
                dependencies & affected or
                any(owners <= affected for owners in master_groups.get(name, ())))}
        if next_affected == affected:
            break
        affected = next_affected
        if len(affected) > 25:
            break

    protected = {
        entry["name"].casefold() for entry in entries
        if (entry.get("protected") or entry.get("protected_framework") or
            entry.get("protected_master") or
            any(str(plugin).casefold() in {
                value.casefold() for value in modops.BASE_MASTERS}
                for plugin in entry.get("plugins", ())) or
            entry["name"].casefold() in ("skyrim", "skse scripts"))}
    if len(affected) > 25 or affected & protected:
        reason = ("more than 25 active mods" if len(affected) > 25 else
                  "protected framework/master " + ", ".join(
                      by_name[key]["name"] for key in sorted(affected & protected)))
        print("[requirements] BLOCKED unsafe waiting-parent deactivation: " + reason)
        failure = modops.ModopsError("waiting-parent safety: " + reason)
        failure.affected = frozenset(affected)
        raise failure

    plugins = set()
    for key in affected:
        for plugin in by_name[key].get("plugins", ()):
            owners = plugin_owners.get(str(plugin).casefold(), set())
            if owners & (active - affected):
                # The plugin stays active through the other enabled owner.
                # Disable only the waiting overlay's modlist row, not a
                # shared plugins.txt entry belonging to another provider.
                continue
            plugins.add(str(plugin).casefold())

    original, modified = {}, {}
    for filename in ("modlist.txt", "plugins.txt"):
        path = Path(ctx.profile_dir) / filename
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8-sig")
        original[filename] = content
        lines = content.splitlines(keepends=True)
        for i, line in enumerate(lines):
            content_line = line.lstrip("\ufeff")
            prefix = line[:len(line) - len(content_line)]
            if (filename == "modlist.txt" and content_line.startswith("+") and
                    content_line[1:].strip().casefold() in affected):
                lines[i] = prefix + "-" + content_line[1:]
            elif (filename == "plugins.txt" and content_line.startswith("*") and
                  content_line[1:].strip().casefold() in plugins):
                lines[i] = prefix + content_line[1:]
        modified[filename] = "".join(lines)
    changed = [name for name in modified if modified[name] != original[name]]
    if dry_run:
        return [by_name[key]["name"] for key in sorted(affected)]
    applied = []
    try:
        for name in changed:
            modops.write_text(Path(ctx.profile_dir) / name, modified[name])
            applied.append(name)
    except Exception:
        for name in reversed(applied):
            modops.write_text(Path(ctx.profile_dir) / name, original[name])
        raise
    if changed:
        print("[requirements] deactivated absent-provider chain: " +
              ", ".join(by_name[key]["name"] for key in sorted(affected)))
    return [by_name[key]["name"] for key in sorted(affected)]


def print_summary(report):
    stats = report["summary"]
    return ("[requirements] satisfied {satisfied}, auto-added {auto_added} "
            "(waiting for download {waiting_for_download}), blocked {blocked}").format(**stats)
