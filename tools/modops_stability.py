"""Dragon Break Workshop minimal scale and stability checks (Python standard library only).

All filesystem operations are parameterized by a synthetic/test MO2 Context.
The module never reads Windows registry or changes system settings.
"""
from __future__ import annotations

import configparser
import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import struct
import subprocess
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # console children never open a window
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

from modops_shared import (
    DesktopLeaseError,
    atomic_replace_bytes,
    game_launch_env,
    hash_file,
    inherited_temp_dir,
    require_desktop_lease,
    terminate_tree,
)
import modops_toolpins as toolpins

FULL_LIMIT = 254
LIGHT_LIMIT = 4096
LIGHT_FLAG = 0x200
RUNTIME = (1, 7, 104, 0)
LOOT_PIN = {
    "repo": "loot/loot", "tag": "0.29.2",
    "asset": "loot_0.29.2-win64.7z",
    "sha256": "10685b03a43a77a7644b5c417eb757f6b405425f3c4d9abeaab4faaa967fb6e0",
    "url": "https://github.com/loot/loot/releases/download/0.29.2/loot_0.29.2-win64.7z",
}
# Immutable GitHub commit IDs resolved from the v0.29 refs on 2026-11-12.
# The SHA256 values are from the raw content at those exact commits.
LOOT_MASTERLIST_PIN = {
    "commit": "86055b8651fe6b17ef10e641172f6a75434a4d60",
    "pinned": "2026-11-12",
    "sha256": "143506305430371d0ae8ed9694884a772dc7a7056bf78b0aec8b653f084bae94",
    "url": "https://raw.githubusercontent.com/loot/skyrimse/86055b8651fe6b17ef10e641172f6a75434a4d60/masterlist.yaml",
}
LOOT_PRELUDE_PIN = {
    "commit": "3ae09f060500468d937f38bf23ffc40b2c950d13",
    "sha256": "d766b2d98565c2147bfeedf8df8385aae1c32731fc0b14b1bdb1ee54d1729711",
    "url": "https://raw.githubusercontent.com/loot/prelude/3ae09f060500468d937f38bf23ffc40b2c950d13/prelude.yaml",
}
# 863 active plugins over MO2 USVFS took longer than 150 seconds in prior runs.
LOOT_TIMEOUT_SECONDS = 1800  # plugin-only view outside USVFS; 600 s timed out at 1,053 plugins
LOOT_POLL_SECONDS = 2  # poll the isolated log and owned windows while GUI is alive
LOOT_CANCEL_TEXT = "auto-sort has been cancelled"
LOOT_LOAD_MARKER = "parsing the prelude and masterlist"
LOOT_LOG_HEAD_BYTES = 256 * 1024
LOOT_LOG_TAIL_BYTES = 512 * 1024
# No unobserved debug-log text is accepted as proof of an unchanged sort.
# Populate only after a separately authorised live run confirms exact markers.
LOOT_SORT_COMPLETE_MARKERS = ()


def _modops():
    import modops
    return modops


def _plugin_list(profile: Path):
    path = profile / "plugins.txt"
    if not path.is_file():
        return []
    return [line[1:].strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("*") and line[1:].strip()]


def _read_header(path: Path):
    from modops_conflicts import read_tes4
    with path.open("rb") as f:
        header = read_tes4(f, path.stat().st_size)
    return header["start"] - 24, header["flags"]


def scan_formids(path: Path):
    """Read only record headers, count new FormIDs, ignore compressed payloads."""
    from modops_conflicts import iter_records, read_tes4
    formids, total_records = [], 0
    with path.open("rb") as f:
        size = path.stat().st_size
        header = read_tes4(f, size)
        masters = header["masters"]
        for pos, _kind, _flags, formid, _end, _dial in iter_records(f, size, header["start"]):
            if not formid:
                continue
            index = formid >> 24
            if index > len(masters):
                raise ValueError(f"cannot safely flag {path.name}: "
                                 f"unresolved FormID master index {index} at offset {pos}")
            total_records += 1
            if index == len(masters):
                formids.append(formid & 0x00ffffff)
    return {"flags": header["flags"], "masters": masters, "new_records": len(formids),
            "new_ids": formids, "all_records": total_records}


def eligibility(info: dict):
    if info.get("flags", 0) & 1:
        return False, "ESM_MASTER"
    if info.get("flags", 0) & LIGHT_FLAG:
        return False, "ALREADY_LIGHT"
    if info["new_records"] >= 4096:
        return False, "TOO_MANY_NEW_RECORDS"
    if any(not 0x000 <= formid <= 0xfff for formid in info["new_ids"]):
        return False, "NEW_FORMID_OUT_OF_RANGE"
    return True, "ELIGIBLE"


PLUGIN_LIGHT_RULE_FIELDS = ("clear_esl_flags", "variant_subdir",
                            "fomod_choices", "fomod_preferences")
PLUGIN_LIGHT_SUFFIXES = (".esp", ".esm", ".esl")


def plugin_owner_id(entry):
    """Bind a catalogue entry to its exact archive, even without Nexus IDs."""
    modid, fileid = entry.get("modid"), entry.get("fileid")
    if modid is not None and fileid is not None:
        return f"{modid}:{fileid}"
    return (f"name:{entry.get('name') or ''}|archive:{entry.get('archive') or ''}|"
            f"sha256:{entry.get('sha256') or ''}")


def plugin_light_rules_hash(rules, entries):
    """Hash only install-byte rule inputs applicable to the plugin's owners."""
    keyed = defaultdict(list)
    for entry in entries:
        scoped = _modops().install_rule_inputs(rules, {"name": "", **entry})
        values = {name: scoped[name] for name in PLUGIN_LIGHT_RULE_FIELDS if name in scoped}
        if values:
            keyed[plugin_owner_id(entry)].append(values)
    canonical = {}
    for owner, values in keyed.items():
        ordered = sorted(values, key=lambda value: json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
        canonical[owner] = ordered[0] if len(ordered) == 1 else ordered
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def plugin_light_path():
    return Path(os.environ.get("MODOPS_PLUGIN_LIGHT") or
                _modops().ROOT / "config" / "plugin-light.json")


def _plugin_light_name(name):
    return (isinstance(name, str) and bool(name) and "/" not in name and
            chr(92) not in name and Path(name).suffix.casefold() in PLUGIN_LIGHT_SUFFIXES)


def load_plugin_light_table(path=None):
    """An absent, malformed, or ambiguous optional class table is never trusted."""
    try:
        data = json.loads(Path(path or plugin_light_path()).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError, TypeError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), dict):
        return {}
    rows = data["plugins"]
    occurrences = defaultdict(int)
    for name in rows:
        if _plugin_light_name(name):
            occurrences[name.casefold()] += 1
    accepted = {}
    for name, value in rows.items():
        if not _plugin_light_name(name) or occurrences[name.casefold()] != 1:
            continue
        if (not isinstance(value, dict) or type(value.get("light")) is not bool or
                not isinstance(value.get("owners"), list) or
                any(not isinstance(owner, str) for owner in value["owners"]) or
                not isinstance(value.get("rules"), str)):
            continue
        accepted[name.casefold()] = {"name": name, "light": value["light"],
                                     "owners": list(value["owners"]),
                                     "rules": value["rules"]}
    return accepted


def installed_plugin_sources(ctx, entries):
    """Visible winner first; otherwise an installed-but-inactive owner file."""
    from modops_conflicts import ordered_mods, plugin_paths
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    observations = []
    for row in entries:
        if not row.get("enabled", True) or not isinstance(row.get("name"), str):
            continue
        folder = ctx.mo2 / "mods" / row["name"]
        if not folder.is_dir():
            continue
        present = {p.name.casefold(): p for p in folder.iterdir()
                   if p.is_file() and p.suffix.casefold() in PLUGIN_LIGHT_SUFFIXES}
        for plugin in row.get("plugins", []):
            if not isinstance(plugin, str):
                continue
            found = present.get(plugin.casefold())
            if found is None:
                continue
            observations.append((plugin, row["name"], found))
            visible.setdefault(plugin.casefold(),
                               {"name": found.name, "path": found, "provider": row["name"]})
    overwrite = ctx.mo2 / "overwrite"
    if overwrite.is_dir():
        for path in sorted(overwrite.iterdir()):
            if path.is_file() and path.suffix.lower() in PLUGIN_LIGHT_SUFFIXES:
                visible[path.name.casefold()] = {
                    "name": path.name, "path": path, "provider": "<overwrite>"}
    return visible, observations


def _plugin_light_commit():
    """Read HEAD without consulting or changing the Git index."""
    try:
        done = subprocess.run(["git", "-C", str(_modops().ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=5, check=False, creationflags=NO_WINDOW)
        head = done.stdout.strip()
        if done.returncode == 0 and re.fullmatch(r"[0-9a-fA-F]{40}", head):
            return head.lower()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def plugin_light_inventory(ctx, entries):
    """Read installed catalogue-plugin headers; exclude ambiguous owner classes."""
    visible, observations = installed_plugin_sources(ctx, entries)
    owners, names, installed = defaultdict(list), {}, defaultdict(list)
    for row in entries:
        if not isinstance(row, dict) or not row.get("enabled", True):
            continue
        for name in row.get("plugins", []):
            if not _plugin_light_name(name):
                continue
            key = name.casefold()
            owners[key].append(row)
            names.setdefault(key, name)
    for name, provider, path in observations:
        installed[name.casefold()].append(path)
    counts = {"light": 0, "full": 0, "not_found": 0,
              "unreadable": 0, "left_out": 0}
    plugins = {}
    pending_owners = {}

    def pending_owner(row):
        identity = id(row)
        if identity not in pending_owners:
            name = row.get("name")
            pending = not isinstance(name, str)
            if not pending:
                folder = ctx.mo2 / "mods" / name
                if folder.is_dir():
                    try:
                        receipt = folder / ".modops-install.json"
                        if receipt.is_file():
                            meta = _modops().load_json(receipt)
                            if not isinstance(meta, dict):
                                raise ValueError("invalid install receipt")
                            pending = (meta.get("install_rule_inputs", {}) !=
                                       _modops().install_rule_inputs(ctx.rules, row))
                        if not pending:
                            pending = _modops().requires_install(ctx, row)
                    except (OSError, ValueError):
                        pending = True
            pending_owners[identity] = pending
        return pending_owners[identity]

    for key in sorted(names):
        winner = visible.get(key)
        if winner is None:
            counts["not_found"] += 1
            continue
        if any(pending_owner(row) for row in owners[key]):
            counts["left_out"] += 1
            continue
        inspected = {}
        for path in [winner["path"]] + installed[key]:
            inspected.setdefault(str(path.resolve()).casefold(), path)
        classes = set()
        unreadable = False
        for path in inspected.values():
            try:
                _, flags = _read_header(path)
            except (OSError, ValueError, struct.error):
                unreadable = True
                break
            classes.add(path.suffix.lower() == ".esl" or bool(flags & LIGHT_FLAG))
        if unreadable or not classes:
            counts["unreadable"] += 1
            continue
        if len(classes) != 1:
            counts["left_out"] += 1
            continue
        light = next(iter(classes))
        plugins[names[key]] = {
            "light": light,
            "owners": sorted(plugin_owner_id(row) for row in owners[key]),
            "rules": plugin_light_rules_hash(ctx.rules, owners[key])}
        counts["light" if light else "full"] += 1
    return {"__policy__": {"generated_by": "modops.py plugin-light",
                            "commit": _plugin_light_commit(), "profile": ctx.profile},
            "plugins": plugins}, counts


def measure_plugin_budget(ctx, entries):
    """Measure winning headers for selected plugins without changing any files.

    Missing plugins use conservative catalogue assumptions; malformed installed
    headers count as full. Only successfully scanned, eligible MO2 ESPs are
    included in the projected safe flags.
    """
    identities = {name.casefold(): {"name": name, "light": False, "unknown": False}
                  for name in _modops().BASE_MASTERS}
    owners = defaultdict(list)
    pending_replacements = set()
    for row in entries:
        if not row.get("enabled", True):
            continue
        metadata_light = row.get("light")
        if ctx is not None and row.get("kind") in ("nexus", "github", "https", "direct"):
            try:
                if _modops().requires_install(ctx, row):
                    pending_replacements.add(str(row.get("name", "")).casefold())
            except (OSError, ValueError):
                pending_replacements.add(str(row.get("name", "")).casefold())
        for name in row.get("plugins", []):
            key = name.casefold()
            owners[key].append(row)
            if key in identities:
                identities[key]["light"] &= metadata_light is True
                identities[key]["unknown"] |= metadata_light is None
            else:
                identities[key] = {"name": name, "light": metadata_light is True,
                                   "unknown": metadata_light is None}

    visible, installed_observations = {}, []
    if ctx is not None:
        for name in _modops().implicit_game_plugins(ctx):
            identities.setdefault(name.casefold(),
                                  {"name": name, "light": False, "unknown": False})
        visible, installed_observations = installed_plugin_sources(ctx, entries)
        # Even a manual active plugin outside the catalogue uses an engine
        # slot; a missing header is conservatively assumed full.
        list_file = ctx.profile_dir / "plugins.txt"
        if list_file.is_file():
            for line in list_file.read_text(encoding="utf-8-sig").splitlines():
                if line.startswith("*") and line[1:].strip():
                    name = line[1:].strip()
                    identities.setdefault(name.casefold(), {
                        "name": name, "light": False, "unknown": True})

    recorded_table = load_plugin_light_table() if ctx is not None else {}
    result = {"full": 0, "light": 0, "measured": 0, "recorded": 0, "assumed": 0,
              "measured_full": 0, "measured_light": 0,
              "recorded_full": 0, "recorded_light": 0,
              "assumed_full": 0, "assumed_light": 0,
              "installed_headers_observed": [], "measured_plugin_classes": [],
              "unreadable": 0, "safe_esl_candidates": 0, "scan_failures": [],
              "unreadable_headers": [], "safe_esl_plugins": [],
              "provisional_plugins": []}
    for plugin, provider, path in installed_observations:
        try:
            _, flags = _read_header(path)
            result["installed_headers_observed"].append({
                "plugin": plugin, "provider": provider,
                "light": path.suffix.lower() == ".esl" or bool(flags & LIGHT_FLAG)})
        except (OSError, ValueError, struct.error) as exc:
            result["installed_headers_observed"].append({
                "plugin": plugin, "provider": provider,
                "unreadable": type(exc).__name__})
    def owner_name(row):
        name = row.get("name")
        return name.casefold() if isinstance(name, str) else ""

    def patch_targets(row):
        targets = row.get("patch_for", [])
        return {target.casefold() for target in targets if isinstance(target, str)} \
            if isinstance(targets, list) else set()

    for key, identity in identities.items():
        item = visible.get(key)
        pending = []
        if item is not None and item["provider"]:
            provider = item["provider"].casefold()
            candidates = owners[key]
            reached = {provider}
            while True:
                descendants = {
                    owner_name(row) for row in candidates
                    if owner_name(row) and owner_name(row) not in reached
                    and patch_targets(row) & reached
                }
                if not descendants:
                    break
                reached.update(descendants)
            pending = [row for row in candidates
                       if owner_name(row) in reached - {provider}
                       and not any(owner_name(row) in patch_targets(other)
                                   for other in candidates if owner_name(other) in reached)]
        if pending or any(owner_name(row) in pending_replacements
                          for row in owners[key]):
            item = None
            if not pending:
                pending = owners[key]
        record = None
        if item is None:
            # Explicit catalogue full classifications always override a record.
            explicit_full = any(row.get("light") is False for row in owners[key])
            if owners[key] and not explicit_full:
                candidate = recorded_table.get(key)
                if (candidate is not None and
                        candidate["owners"] == sorted(plugin_owner_id(row) for row in owners[key]) and
                        candidate["rules"] == plugin_light_rules_hash(ctx.rules, owners[key])):
                    record = candidate
            if record is not None:
                result["recorded"] += 1
                light = record["light"]
            else:
                result["assumed"] += 1
                light = (not explicit_full and
                         (all(row.get("light") is True for row in pending)
                          if pending else identity["light"]))
                if (any(row.get("light") is None for row in pending)
                        if pending else identity["unknown"]):
                    result["provisional_plugins"].append(identity["name"])
        else:
            path = item["path"]
            try:
                _, flags = _read_header(path)
            except (OSError, ValueError, struct.error) as exc:
                result["unreadable"] += 1
                result["unreadable_headers"].append(
                    {"plugin": identity["name"], "detail": str(exc)})
                light = False
            else:
                result["measured"] += 1
                light = path.suffix.lower() == ".esl" or bool(flags & LIGHT_FLAG)
                result["measured_plugin_classes"].append(
                    {"plugin": identity["name"], "light": light})
                if (not light and not flags & 1 and path.suffix.lower() == ".esp" and item["provider"]
                        and not _capacity_generated_provider(ctx, item["provider"])):
                    try:
                        info = scan_formids(path)
                        safe, _ = eligibility(info)
                    except (OSError, ValueError, struct.error, KeyError, IndexError) as exc:
                        result["scan_failures"].append(
                            {"plugin": identity["name"], "detail": str(exc)})
                    else:
                        if safe:
                            result["safe_esl_candidates"] += 1
                            result["safe_esl_plugins"].append(identity["name"])
        result["light" if light else "full"] += 1
        if item is None:
            if record is None:
                result["assumed_light" if light else "assumed_full"] += 1
            else:
                result["recorded_light" if light else "recorded_full"] += 1
        elif "light" in locals():
            # Header-invalid installed plugins are conservative full, but are
            # neither a successful measurement nor an assumed missing file.
            if not any(x["plugin"].casefold() == key for x in result["unreadable_headers"]):
                result["measured_light" if light else "measured_full"] += 1
    result["projected_full"] = result["full"] - result["safe_esl_candidates"]
    result["projected_light"] = result["light"] + result["safe_esl_candidates"]
    return result


def plugin_light_mismatches(measurement):
    """Compare recorded classes to an existing capacity measurement, without rescanning."""
    if (not isinstance(measurement, dict) or
            not isinstance(measurement.get("measured_plugin_classes"), list)):
        raise ValueError("plugin budget measurement unavailable")
    table = load_plugin_light_table()
    if not table:
        return []
    measured = measurement["measured_plugin_classes"]
    differences = []
    for row in measured:
        saved = table.get(row["plugin"].casefold())
        if saved is not None and saved["light"] != row["light"]:
            differences.append({
                "plugin": row["plugin"],
                "recorded": "light" if saved["light"] else "full",
                "measured": "light" if row["light"] else "full"})
    return sorted(differences, key=lambda row: row["plugin"].casefold())


def _capacity_generated_provider(ctx, provider):
    """Preserve receipt-bearing output trees, including damaged or foreign trees.

    Receipts bind the whole generated tree, not just a particular plugin name.
    A marker is enough to withhold writes: malformed or stale evidence must not
    turn an output into a writable ordinary mod. Provider locality prevents a
    same-named plugin in another mod from being mistaken for generated output.
    Autogen/generate receipts hash every output file: an ESL flag written by
    capacity(fix=True) into EasyNPC Output or Pandora/PGPatcher output made
    the final generator ownership check fail with "differs from its receipt hash".
    """
    root = ctx.mo2 / "mods" / provider
    for name in (".modops-synthesis.json", ".modops-cht-fill.json",
                 ".modops-grass.json", ".modops-autogen.json", ".modops-generate.json"):
        marker = root / name
        if marker.exists() or marker.is_symlink():
            return True
    return False


def capacity(ctx, *, fix=False, snapshot_fn=None):
    """Count full/light plugins, flag only already-eligible ESPs, with file backup."""
    from modops_conflicts import ordered_mods, plugin_paths, read_tes4
    active = _plugin_list(ctx.profile_dir)
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    dependencies = defaultdict(set)
    details = {}
    problems = []
    notes = []
    for name in active:
        item = visible.get(name.casefold())
        if not item:
            problems.append({"plugin": name, "reason": "ACTIVE_PLUGIN_MISSING"})
            continue
        candidate = item["path"].suffix.lower() == ".esp" and bool(item["provider"])
        try:
            scanned = None
            if candidate:
                try:
                    scanned = scan_formids(item["path"])
                except ValueError as exc:
                    # A plugin the record scan cannot prove safe is simply never
                    # flagged; it still loads and still counts.
                    notes.append({"plugin": name, "reason": "FORMID_SCAN_FAILED", "detail": str(exc)})
            if scanned is not None:
                info = scanned
            else:
                # Only flag candidates need a full record scan; masters and
                # base-game files just need header flags and master names.
                path = item["path"]
                with path.open("rb") as f:
                    header = read_tes4(f, path.stat().st_size)
                info = {"flags": header["flags"], "masters": header["masters"],
                        "new_records": 0, "new_ids": [], "all_records": 0,
                        "unscannable": candidate}
        except (OSError, ValueError) as exc:
            problems.append({"plugin": name, "reason": "HEADER_INVALID", "detail": str(exc)})
            continue
        for master in info["masters"]:
            dependencies[master.casefold()].add(name)
        light = item["path"].suffix.lower() == ".esl" or bool(info["flags"] & LIGHT_FLAG)
        details[name] = {"name": name, "path": item["path"], "provider": item["provider"],
                         "light": light, "info": info}
    # PC5: inactive/disabled TES4 masters and future catalogue dependencies.
    # For every requested compaction, unreadable inventories fail closed.
    from modops_compact import all_dependents, CompactSkip
    dependency_scan_failed = False
    try:
        catalog_rows = (_modops().load_json(ctx.catalogue).get("entries", [])
                        if ctx.catalogue.is_file() else [])
        expanded_dependencies = all_dependents(ctx, catalog_rows)
        for parent, dependents in expanded_dependencies.items():
            dependencies[parent].update(dependents)
    except (CompactSkip, OSError, ValueError):
        dependency_scan_failed = True
    totals = {
        "full": sum(not d["light"] for d in details.values()),
        "light": sum(d["light"] for d in details.values()),
    }
    candidates = []
    generated = {}
    for name, d in details.items():
        ok, reason = eligibility(d["info"])
        if d["path"].suffix.lower() != ".esp" or not d["provider"]:
            continue
        provider = d["provider"]
        if provider not in generated:
            generated[provider] = _capacity_generated_provider(ctx, provider)
        if generated[provider]:
            ok, reason = False, "GENERATED_OUTPUT"
        elif d["info"].get("unscannable"):
            ok, reason = False, "FORMID_SCAN_FAILED"
        if reason == "NEW_FORMID_OUT_OF_RANGE" and dependency_scan_failed:
            reason = "DEPENDENCY_SCAN_UNVERIFIED"
        if not d["light"]:
            candidates.append({"plugin": name, "mod": d["provider"], "eligible": ok,
                               "reason": reason, "dependents": sorted(dependencies.get(name.casefold(), ())),
                               "new_records": d["info"]["new_records"]})
    wanted = [c for c in candidates if c["eligible"]]
    projected = {"full": totals["full"] - len(wanted), "light": totals["light"] + len(wanted)}
    merge = [c["plugin"] for c in candidates if not c["eligible"]
             and c["reason"] not in ("GENERATED_OUTPUT", "FORMID_SCAN_FAILED")
             and not c["dependents"] and c["new_records"] < 4096]
    result = {"schema": "modops.capacity.v1", "limit_full": FULL_LIMIT,
              "limit_light": LIGHT_LIMIT, "counts": totals, "projected_after_fix": projected,
              "candidates": candidates, "merge_candidates": merge,
              "issues": problems, "not_flaggable": notes, "flagged": [],
              "compacted": [], "skipped": [], "snapshot": None,
              "archive_blocks": [], "symlink_blocks": [], "path_name_blocks": [],
              "unreadable_blocks": []}
    if ctx.catalogue.is_file():
        try:
            result["budget_measurement"] = measure_plugin_budget(ctx, _modops().read_catalogue(ctx))
            m = result["budget_measurement"]
            result["measured"] = {"total": m["measured"], "full": m["measured_full"],
                                  "light": m["measured_light"]}
            result["assumed"] = {"total": m["assumed"], "full": m["assumed_full"],
                                 "light": m["assumed_light"]}
            result["recorded"] = {"total": m["recorded"], "full": m["recorded_full"],
                                  "light": m["recorded_light"]}
        except (OSError, ValueError) as exc:
            result["budget_measurement_error"] = f"{type(exc).__name__}: {exc}"

    if fix:
        if problems:
            raise ValueError("cannot modify malformed/missing plugins: " + str(problems[:5]))
        from modops_compact import preview_one, compact_capacity
        allow = bool(getattr(ctx, "compact", False))
        potential = [c for c in candidates if c["reason"] == "NEW_FORMID_OUT_OF_RANGE"]
        proven, preflight_skipped = [], []
        reference_index = None
        if allow and potential:
            from modops_reference_index import build_reference_index
            reference_index = build_reference_index(ctx, potential)
            result["reference_index"] = {
                "candidates": reference_index["candidate_count"],
                "files": reference_index["scanned_files"],
                "archives": reference_index["scanned_archives"]}
            result["symlink_blocks"] = reference_index["symlink_blocks"]
            result["path_name_blocks"] = reference_index["path_name_blocks"]
            result["archive_blocks"] = reference_index["archive_blocks"]
            result["unreadable_blocks"] = reference_index["unreadable_blocks"]
        if allow:
            for c in potential:
                if not c.get("mod"):
                    continue
                eligible, reason = preview_one(
                    ctx, c["plugin"], provider=c["mod"],
                    dependents=c.get("dependents") or (),
                    reference_index=reference_index)
                if eligible:
                    proven.append(c)
                else:
                    preflight_skipped.append({"plugin": c["plugin"], "mod": c["mod"],
                                              "status": "SKIPPED", "reason": reason})
        forecast = {"full": totals["full"] - len(wanted) - len(proven),
                    "light": totals["light"] + len(wanted) + len(proven)}
        result["preflight"] = {"allow_compact": allow,
                               "verified": [c["plugin"] for c in proven],
                               "forecast": forecast}
        # Final projected limits are checked before a single flag or FormID is changed.
        if forecast["full"] > FULL_LIMIT or forecast["light"] > LIGHT_LIMIT:
            raise ValueError("plugin capacity still over limits BEFORE writes; "
                             f"projected full={forecast['full']}, "
                             f"light={forecast['light']}; merge candidates={merge[:25]}")
        files = [ctx.mo2 / "mods" / c["mod"] / c["plugin"] for c in wanted+proven]
        # The snapshot also captures the prior receipt directory (or its absence).
        files += [ctx.mo2 / "mods" / c["mod"] / ".modops-compact" for c in proven]
        snap = None
        if files:
            backup_fn = snapshot_fn or (lambda paths: _modops().snapshot(ctx, mod_files=paths))
            snap = backup_fn(files)
            result["snapshot"] = str(snap)
            if proven:
                result["compact_snapshot"] = str(snap)
            ctx._extra_snapshots = list(getattr(ctx, "_extra_snapshots", ()))
            ctx._extra_snapshots.append(str(snap))
        try:
            for c in wanted:
                file = ctx.mo2 / "mods" / c["mod"] / c["plugin"]
                with file.open("r+b") as f:
                    f.seek(8)
                    old = struct.unpack("<I", f.read(4))[0]
                    f.seek(8)
                    f.write(struct.pack("<I", old | LIGHT_FLAG))
                result["flagged"].append(c["plugin"])
            # Only preflight-proven candidates are eligible for mutation and snapshot.
            result["compacted"], result["skipped"] = compact_capacity(
                ctx, proven, allow=allow, reference_index=reference_index)
            if not allow:
                result["skipped"].extend({"plugin": c["plugin"], "mod": c.get("mod"),
                                           "status": "SKIPPED",
                                           "reason": "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"}
                                          for c in potential)
            result["skipped"].extend(row for row in preflight_skipped
                                     if row["plugin"] not in {
                                         x["plugin"] for x in result["skipped"]})
            actual = sum(x["status"] == "COMPACTED" for x in result["compacted"])
            result["counts"] = {"full": totals["full"] - len(wanted) - actual,
                                "light": totals["light"] + len(wanted) + actual}
            if (result["counts"]["full"] > FULL_LIMIT or
                    result["counts"]["light"] > LIGHT_LIMIT):
                raise ValueError("post-write plugin budget differs from preflight")
        except BaseException:
            if snap is not None:
                _modops().restore(Path(snap))
                ctx._extra_snapshots = [v for v in ctx._extra_snapshots
                                        if str(v) != str(snap)]
            raise
    result["projected_after_compaction"] = dict(result["counts"])
    result["remaining_full"] = sorted(
        [{"plugin": name, "new_records": d["info"].get("new_records", 0)}
         for name, d in details.items() if not d["light"]
         and name not in result["flagged"]
         and name not in {x["plugin"] for x in result["compacted"] if x["status"] == "COMPACTED"}],
        key=lambda row: (-row["new_records"], row["plugin"].casefold()))
    result["over_capacity"] = (result["counts"]["full"] > FULL_LIMIT or
                               result["counts"]["light"] > LIGHT_LIMIT)
    return result


def _installed_version(folder: Path):
    meta = folder / ".modops-install.json"
    if meta.is_file():
        try:
            return str(json.loads(meta.read_text(encoding="utf-8")).get("version") or "")
        except (OSError, ValueError, TypeError):
            return ""
    meta = folder / "meta.ini"
    if meta.is_file():
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(meta, encoding="utf-8-sig")
            return cp.get("General", "version", fallback="")
        except (ValueError, configparser.Error):
            pass
    return ""


def baseline_status(ctx, entries):
    """Verify every required baseline component is selected and physically installed.

    Unverified publisher compatibility remains visible in result, not represented as
    a proven compatible build. Missing or incorrect installed versions block launch.
    """
    from modops_conflicts import ordered_mods
    catalog = json.loads(ctx.catalogue.read_text(encoding="utf-8-sig"))
    rows = catalog.get("stability_baseline", [])
    installed = {n.casefold() for n in ordered_mods(ctx.profile_dir)}
    selected = {e["name"].casefold(): e for e in entries}
    results = []
    for item in rows:
        name = item["name"]
        status = "READY"
        problem = ""
        if item["install_kind"] == "root":
            missing = [f for f in item.get("root_files", [])
                       if not ctx.game or not (ctx.game / f).is_file()]
            if missing:
                status, problem = "MISSING", "game-root files: " + ", ".join(missing)
        else:
            entry = selected.get(name.casefold())
            folder = ctx.mo2 / "mods" / name
            if entry is None:
                status, problem = "MISSING", "not an enabled catalogue entry"
            elif not folder.is_dir() or name.casefold() not in installed:
                status, problem = "MISSING", "not an installed/enabled MO2 mod"
            else:
                observed = _installed_version(folder)
                expected = str(item["version"])
                if observed and observed != expected:
                    status, problem = "VERSION_MISMATCH", f"installed {observed}, required {expected}"
                elif not observed:
                    status, problem = "UNVERIFIED_INSTALLED_VERSION", "no install receipt/meta.ini version"
        results.append({"name": name, "version": item["version"],
                        "source_page": item["source_page"],
                        "verification": item.get("verification", "UNVERIFIED"),
                        "status": status, "detail": problem})
    # Only a missing component blocks; version drift is reported, not fatal.
    blockers = [r for r in results if r["status"] == "MISSING"]
    return {"schema": "modops.stability-baseline.v1", "items": results,
            "ready": not bool(blockers), "blockers": blockers,
            "unverified": [r["name"] for r in results
                           if r["verification"] in ("UNVERIFIED", "EXPERIMENTAL")
                           or r["status"] in ("UNVERIFIED_INSTALLED_VERSION", "VERSION_MISMATCH")]}




def _section_values(text, settings):
    """Upsert owned INI/TOML keys without changing unrelated text or line endings."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    wanted = {(s.casefold(), k.casefold()): (s, k, str(v))
              for (s, k), v in settings.items()}
    found = set()
    section = ""
    out = []
    for line in lines:
        header = re.match(r"^\s*\[([^]]+)\]\s*(?:[;#].*)?(?:\r?\n)?$", line)
        if header:
            section = header.group(1).strip().casefold()
        match = re.match(r"^(\s*)([A-Za-z][A-Za-z0-9_ -]*?)\s*=\s*(.*?)(\r?\n)?$", line)
        identity = (section, match.group(2).strip().casefold()) if match else None
        if identity not in wanted:
            out.append(line)
            continue
        _, key, value = wanted[identity]
        comment = re.search(r"(\s+[;#].*)$", match.group(3))
        suffix = comment.group(1) if comment else ""
        old = match.group(3)[:comment.start()].strip() if comment else match.group(3).strip()
        if identity in found:
            if suffix:
                out.append(match.group(1) + suffix.lstrip() + (match.group(4) or newline))
            continue
        found.add(identity)
        if old == value:
            out.append(line)
        else:
            out.append(f"{match.group(1)}{key} = {value}{suffix}{match.group(4) or newline}")
    text = "".join(out)
    for identity, (sec, key, value) in wanted.items():
        if identity in found:
            continue
        lines = text.splitlines(keepends=True)
        marker = next ((
            i for i, line in enumerate(lines)
            if re.match(r"^\s*\[" + re.escape(sec) + r"\]\s*(?:[;#].*)?$",
                        line.rstrip("\r\n"), re.I)), None)
        if marker is None:
            if text and not text.endswith(("\n", "\r")):
                text += newline
            text += (newline if text else "") + f"[{sec}]{newline}{key} = {value}{newline}"
        else:
            end = marker + 1
            while end < len(lines) and not re.match(r"^\s*\[", lines[end]):
                end += 1
            if end and not lines[end - 1].endswith(("\n", "\r")):
                lines[end - 1] += newline
            lines.insert(end, f"{key} = {value}{newline}")
            text = "".join(lines)
    return text


def _tune_text(path):
    if not path.is_file():
        return "", "utf-8", b""
    data = path.read_bytes()
    for bom, encoding in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"),
                          (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom):
            return data[len(bom):].decode(encoding), encoding, bom
    try:
        return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        encoding = "mbcs" if os.name == "nt" else "latin-1"
        return data.decode(encoding), encoding, b""


def _tune_values(text):
    result = {}
    section = ""
    for line in text.splitlines():
        header = re.match(r"^\s*\[([^]]+)\]", line)
        if header:
            section = header.group(1).strip().casefold()
        match = re.match(r"^\s*([A-Za-z][A-Za-z0-9_ -]*?)\s*=\s*(.*)$", line)
        if match:
            value = re.split(r"\s+[;#]", match.group(2), maxsplit=1)[0].strip()
            result.setdefault((section, match.group(1).strip().casefold()), []).append(value)
    return result


def _find_config(ctx, relative):
    """Resolve the exact virtual path: overwrite first, then enabled mods high-first."""
    from modops_conflicts import profile_mods
    relative = Path(relative)
    roots = [ctx.mo2 / "overwrite"]
    roots += [ctx.mo2 / "mods" / name for name, enabled in profile_mods(ctx.profile_dir) if enabled]
    for root in roots:
        path = root / relative
        if path.is_file():
            return path
    return None


def _tune_hardware():
    """Read the primary display and GPU; unknown VRR stays unknown."""
    facts = {"width": None, "height": None, "refresh_hz": None, "vrr": None,
             "gpu": None, "vram_mib": None}
    if os.name != "nt":
        return facts
    from ctypes import wintypes
    class DisplayDevice(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("name", wintypes.WCHAR * 32),
                    ("description", wintypes.WCHAR * 128), ("flags", wintypes.DWORD),
                    ("device_id", wintypes.WCHAR * 128), ("device_key", wintypes.WCHAR * 128)]
    class DevMode(ctypes.Structure):
        _fields_ = [("device", wintypes.WCHAR * 32), ("spec", wintypes.WORD),
                    ("driver", wintypes.WORD), ("size", wintypes.WORD),
                    ("extra", wintypes.WORD), ("fields", wintypes.DWORD),
                    ("union", ctypes.c_byte * 16), ("color", wintypes.SHORT),
                    ("duplex", wintypes.SHORT), ("yres", wintypes.SHORT),
                    ("tt", wintypes.SHORT), ("collate", wintypes.SHORT),
                    ("form", wintypes.WCHAR * 32), ("logpixels", wintypes.WORD),
                    ("bpp", wintypes.DWORD), ("width", wintypes.DWORD),
                    ("height", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("frequency", wintypes.DWORD), ("icm", wintypes.DWORD),
                    ("intent", wintypes.DWORD), ("media", wintypes.DWORD),
                    ("dither", wintypes.DWORD), ("reserved1", wintypes.DWORD),
                    ("reserved2", wintypes.DWORD), ("panwidth", wintypes.DWORD),
                    ("panheight", wintypes.DWORD)]
    try:
        device = DisplayDevice()
        device.cb = ctypes.sizeof(device)
        user32 = ctypes.windll.user32
        index = 0
        while user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            if device.flags & 4:
                mode = DevMode()
                mode.size = ctypes.sizeof(mode)
                if user32.EnumDisplaySettingsW(device.name, -1, ctypes.byref(mode)):
                    facts.update(width=int(mode.width), height=int(mode.height),
                                 refresh_hz=int(mode.frequency), gpu=device.description)
                break
            index += 1
            device = DisplayDevice()
            device.cb = ctypes.sizeof(device)
    except (AttributeError, OSError):
        pass
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            result = subprocess.run([smi, "--query-gpu=name,memory.total",
                                     "--format=csv,noheader,nounits"],
                                    capture_output=True, text=True, timeout=8, check=False, creationflags=NO_WINDOW)
            if result.returncode == 0:
                for row in result.stdout.splitlines():
                    name, memory = row.rsplit(",", 1)
                    if facts["gpu"] and name.strip().casefold() == facts["gpu"].strip().casefold():
                        facts["vram_mib"] = int(memory.strip())
                        break
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return facts


def planning_hardware(ctx):
    """Read hardware capacity for planning; unavailable or ambiguous facts stay unknown."""
    facts = dict.fromkeys(("cpu_name", "cpu_cores", "ram_bytes", "gpu_name",
                           "vram_bytes", "display_width", "display_height",
                           "refresh_hz", "mo2_free_bytes"))
    try:
        display = _tune_hardware()
        facts.update(gpu_name=display.get("gpu"), display_width=display.get("width"),
                     display_height=display.get("height"),
                     refresh_hz=display.get("refresh_hz"))
    except (AttributeError, OSError, ValueError):
        pass
    try:
        facts["mo2_free_bytes"] = shutil.disk_usage(ctx.mo2).free
    except (AttributeError, OSError, TypeError, ValueError):
        pass
    if os.name != "nt":
        return facts

    from ctypes import wintypes
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            if isinstance(name, str) and name.strip():
                facts["cpu_name"] = name.strip()
    except (ImportError, OSError):
        pass

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    ("total_phys", ctypes.c_uint64), ("avail_phys", ctypes.c_uint64),
                    ("total_page", ctypes.c_uint64), ("avail_page", ctypes.c_uint64),
                    ("total_virtual", ctypes.c_uint64), ("avail_virtual", ctypes.c_uint64),
                    ("avail_extended", ctypes.c_uint64)]

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if kernel.GlobalMemoryStatusEx(ctypes.byref(status)) and status.total_phys:
            facts["ram_bytes"] = int(status.total_phys)

        # RelationProcessorCore records count physical cores, not logical threads.
        size = wintypes.DWORD(0)
        kernel.GetLogicalProcessorInformationEx(0, None, ctypes.byref(size))
        if size.value:
            buffer = ctypes.create_string_buffer(size.value)
            if kernel.GetLogicalProcessorInformationEx(0, buffer, ctypes.byref(size)):
                offset = count = 0
                while offset + 8 <= size.value:
                    relation, record_size = struct.unpack_from("<II", buffer, offset)
                    if record_size < 8 or offset + record_size > size.value:
                        count = 0
                        break
                    if relation == 0:
                        count += 1
                    offset += record_size
                if count and offset == size.value:
                    facts["cpu_cores"] = count
    except (AttributeError, OSError, ValueError, OverflowError):
        pass

    gpu = facts["gpu_name"]
    if not gpu:
        return facts
    executables = [shutil.which("nvidia-smi")]
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    if system_root:
        executables.append(str(Path(system_root) / "System32" / "nvidia-smi.exe"))
    for executable in dict.fromkeys(exe for exe in executables if exe):
        try:
            result = subprocess.run([executable, "--query-gpu=name,memory.total",
                                     "--format=csv,noheader,nounits"],
                                    capture_output=True, text=True, timeout=8, check=False, creationflags=NO_WINDOW)
            if result.returncode != 0:
                continue
            matches = set()
            for row in result.stdout.splitlines():
                name, separator, memory = row.rpartition(",")
                if separator and name.strip().casefold() == gpu.strip().casefold():
                    try:
                        value = int(memory.strip())
                        if value > 0:
                            matches.add(value * 1024 * 1024)
                    except ValueError:
                        pass
            if len(matches) == 1:
                facts["vram_bytes"] = matches.pop()
                return facts
        except (OSError, subprocess.SubprocessError):
            pass

    # The display device's registry key identifies the active adapter itself.
    class DisplayDevice(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("name", wintypes.WCHAR * 32),
                    ("description", wintypes.WCHAR * 128), ("flags", wintypes.DWORD),
                    ("device_id", wintypes.WCHAR * 128), ("device_key", wintypes.WCHAR * 128)]

    try:
        import winreg
        user32 = ctypes.windll.user32
        index = 0
        while True:
            device = DisplayDevice()
            device.cb = ctypes.sizeof(device)
            if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
                break
            if device.flags & 4:
                prefix = "\\Registry\\Machine\\"
                if (device.description.strip().casefold() == gpu.strip().casefold()
                        and device.device_key.casefold().startswith(prefix.casefold())):
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                        device.device_key[len(prefix):]) as key:
                        value, _ = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
                    if isinstance(value, bytes) and len(value) == 8:
                        value = int.from_bytes(value, "little")
                    if isinstance(value, int) and value > 0:
                        facts["vram_bytes"] = value
                break
            index += 1
    except (ImportError, AttributeError, OSError, ValueError):
        pass
    return facts


# Community Shaders SettingsUser.json values tune owns besides Upscaling.
CS_FEATURE_SETTINGS = {("Image Based Lighting", "EnableIBL"): 1,
                       ("Extended Materials", "EnableTerrain"): 1,
                       ("Screen Space Shadows", "SampleCount"): 3}

# DXGI/D3D proxies that can sit in front of Community Shaders' swap chain and fight its frame generation.
PROXY_DLL_NAMES = ("d3d9.dll", "d3d10.dll", "d3d10_1.dll", "d3d11.dll", "d3d12.dll", "dxgi.dll")
# Mod folder names (casefolded) allowed to ship one of those proxies, each with its reason.
# Empty: no proxy is pre-approved, so any proxy found makes tune FAIL.
PROXY_ALLOWLIST = {}


def dxgi_proxy_report(ctx, allowlist=None, root_receipt=None):
    """Read-only DXGI/D3D proxy scan. Only game-root copies can FAIL.

    The game root is what Skyrim loads, so only a game-root proxy is unknown unless its sha256
    matches a file of an allowlisted enabled mod or an entry in root_receipt ({name: sha256}
    from a root deployment receipt, which modops itself wrote). Mod and overwrite copies are
    reported only: they are not loaded from the game root.
    """
    from modops_conflicts import profile_mods
    allowed = {name.casefold() for name in (PROXY_ALLOWLIST if allowlist is None else allowlist)}
    enabled = [name for name, on in profile_mods(ctx.profile_dir) if on]  # highest priority first
    rows = []
    for proxy in PROXY_DLL_NAMES:
        for owner, root in [("overwrite", ctx.mo2 / "overwrite")] + [(n, ctx.mo2 / "mods" / n) for n in enabled]:
            path = root / proxy
            if path.is_file():
                rows.append({"proxy": proxy, "location": "overwrite" if owner == "overwrite" else "mods",
                             "owner": owner, "path": str(path), "report_only": True,
                             "allowed": owner.casefold() in allowed})
        if ctx.game and (ctx.game / proxy).is_file():
            path = ctx.game / proxy
            digest = _modops().sha256(path)
            owner = None
            for name in enabled:
                candidate = ctx.mo2 / "mods" / name / proxy
                if candidate.is_file() and _modops().sha256(candidate) == digest:
                    owner = name
                    break
            if owner is None and root_receipt and root_receipt.get(proxy) == digest:
                owner = "root-receipt"
            allowed_row = owner is not None and (owner == "root-receipt" or owner.casefold() in allowed)
            rows.append({"proxy": proxy, "location": "game_root", "owner": owner, "path": str(path),
                         "sha256": digest, "report_only": False, "allowed": allowed_row})
    unknown = [row for row in rows if not row["report_only"] and not row["allowed"]]
    return {"schema": "modops.dxgi-proxy.v2", "found": rows, "unknown": unknown,
            "status": "FAIL" if unknown else "PASS"}


def _tune_snapshot(ctx, changed, snapshot_fn):
    if snapshot_fn is not None:
        return snapshot_fn(changed)
    mods_root = (ctx.mo2 / "mods").resolve()
    mod_files = [p for p in changed if p.resolve().is_relative_to(mods_root)]
    snap = _modops().snapshot(ctx, mod_files=mod_files)
    overwrite_root = (ctx.mo2 / "overwrite").resolve()
    overwrite = [p for p in changed if p.resolve().is_relative_to(overwrite_root)]
    if overwrite:
        manifest_path = snap / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["roots"]["mods"] = str(ctx.mo2.resolve())
        for record in manifest["records"]:
            if record["root"] == "mods":
                record["rel"] = "mods/" + record["rel"]
        for path in overwrite:
            payload = snap / "payload" / str(len(manifest["records"]))
            payload.parent.mkdir(exist_ok=True)
            exists = path.is_file()
            record = {"root": "mods", "rel": path.resolve().relative_to(ctx.mo2.resolve()).as_posix(),
                      "exists": exists, "directory": False}
            if exists:
                shutil.copy2(path, payload)
                record["sha256"] = _modops().sha256(payload)
            manifest["records"].append(record)
        _modops().write_json(manifest_path, manifest)
    return snap


def _norm(value):
    """Compare key for a readback: true/false and 1/0 are one value, numbers compare as floats
    (1.2 == 1.200000, 1 == True), text ignores case and outer spaces (the game and mods rewrite those)."""
    text = str(int(value) if isinstance(value, bool) else value).strip().casefold()
    text = {"true": "1", "false": "0"}.get(text, text)
    try:
        return float(text)
    except ValueError:
        return text


def readback(ctx, presets=None, *, hardware=None):
    """After the game exits: FAIL if any value tune() or the MCM presets set was overwritten.

    Reuses tune(dry_run=True), which plans against the effective files (overwrite first, then
    enabled mods by modlist priority; profile INIs where tune wrote them), so any planned change is
    a value the game or a mod replaced. modops_mcm.verify_applied does the same for MCM Helper INIs.
    Returns {"status": PASS|FAIL|UNVERIFIED, "differences": [...]}; UNVERIFIED means a check could not run."""
    diffs = []
    try:
        plan = tune(ctx, dry_run=True, hardware=hardware)
        for entry in plan["files"]:
            for row in entry["settings"]:
                old = row["old"] if isinstance(row["old"], list) else [row["old"]]
                if not old or any(_norm(v) != _norm(row["new"]) for v in old):
                    diffs.append(f"{entry['path']} [{row['section']}] {row['key']}: "
                                 f"expected {row['new']!r}, got {row['old']!r}")
        import modops_mcm
        mcm = modops_mcm.verify_applied(ctx, presets)
        diffs += [d for d in mcm["differences"] if d != "no applicable preset to verify"]
    except Exception as exc:  # noqa: BLE001 - an unreadable check is UNVERIFIED, never a hidden PASS
        return {"status": "UNVERIFIED", "differences": diffs, "error": f"{type(exc).__name__}: {exc}"}
    return {"status": "FAIL" if diffs else "PASS", "differences": diffs}


def c1_winner_preset(ctx):
    """The kept C1 quality preset (modops-c1.json winner), or {} when none was chosen or the file is unreadable."""
    try:
        data = json.loads((ctx.profile_dir / "modops-c1.json").read_text(encoding="utf-8"))
        return (data.get("winner") or {}).get("preset") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def tune(ctx, *, fps=None, vrr=None, snapshot_fn=None, dry_run=False, hardware=None, preset=None):
    """Plan or apply game-local settings to the effective MO2 files.

    `preset` ({"ini": {file: {section: {key: v}}}, "cs": {section: {key: v}}}) overrides tune's own values;
    None means the kept C1 winner, so a readback judges the winner."""
    preset = c1_winner_preset(ctx) if preset is None else preset
    hardware = dict(_tune_hardware() if hardware is None else hardware)
    scale = (_modops().load_json(ctx.catalogue).get("scale", {})
             if ctx.catalogue.is_file() else {})
    if fps is None:
        fps = scale.get("frame_limit", "auto")
    if fps == "auto":
        fps = None
    if fps is not None and not 30 <= int(fps) <= 1000:
        raise ValueError("frame limit must be between 30 and 1000 fps")
    if vrr is not None:
        if vrr not in ("on", "off", "unknown"):
            raise ValueError("vrr must be on, off, or unknown")
        vrr_value, vrr_source = {"on": True, "off": False, "unknown": None}[vrr], "cli"
    elif "vrr" in scale:
        vrr_value, vrr_source = scale["vrr"], "catalogue"
        if vrr_value is not None and type(vrr_value) is not bool:
            raise ValueError("catalogue scale.vrr must be true, false, or null")
    else:
        vrr_value, vrr_source = hardware.get("vrr"), "probe"
    refresh = hardware.get("refresh_hz")
    refresh = int(refresh) if refresh and int(refresh) > 1 else None
    nvidia_rtx = bool(re.search(r"\bRTX\b", str(hardware.get("gpu") or ""), re.I)
                      and "nvidia" in str(hardware.get("gpu") or "").casefold())
    engine = _find_config(ctx, "SKSE/Plugins/EngineFixes.toml")
    base = _find_config(ctx, "SKSE/Plugins/SSEDisplayTweaks.ini")
    custom = _find_config(ctx, "SKSE/Plugins/SSEDisplayTweaks_Custom.ini")
    cs = _find_config(ctx, "SKSE/Plugins/CommunityShaders/SettingsUser.json")
    if not engine or not base:
        raise ValueError("tune requires installed EngineFixes.toml and SSEDisplayTweaks.ini")
    proxies = dxgi_proxy_report(ctx)
    if proxies["unknown"]:
        raise ValueError("; ".join(
            f"game-root DXGI/D3D proxy {row['path']} (sha256 {row['sha256'][:12]}, not owned by an "
            "allowlisted mod) would fight Community Shaders frame generation. Fix: delete that file from the "
            "game root, or if a mod owns it, add the mod's folder name to PROXY_ALLOWLIST in "
            "tools/modops_stability.py with a reason"
            for row in proxies["unknown"]))
    notes = []
    cs_text, cs_encoding, cs_bom = _tune_text(cs) if cs else ("", "utf-8", b"")
    cs_data = json.loads(cs_text) if cs else {}
    upscale = cs_data.get("Upscaling") if isinstance(cs_data, dict) else None
    if upscale is not None and not isinstance(upscale, dict):
        raise ValueError("Community Shaders Upscaling settings are not an object")
    fg = (bool(refresh >= 200 and upscale and "frameGenerationMode" in upscale)
          if refresh else None)
    if not cs:
        notes.append("Community Shaders SettingsUser.json not found; upscaling and frame generation skipped")
    elif not upscale:
        notes.append("Community Shaders Upscaling settings missing or empty; skipped")
    if not refresh:
        notes.append("display refresh unknown; frame limit and Community Shaders upscaling skipped")
    elif 120 <= refresh < 200:
        notes.append("frame generation disabled below 200 Hz")
    frame_limit = (None if not refresh else int(fps) if fps is not None else
                   max(1, refresh // 2 - 3) if fg and vrr_value is True else
                   refresh // 2 if fg else
                   max(1, refresh - 3) if vrr_value is True else refresh)
    render = {("Main", "LogLevel"): "message",  # shipped debug level; "message" is in the ini's own level list
              ("Render", "Fullscreen"): "false", ("Render", "Borderless"): "true",
              ("Render", "BorderlessUpscale"): "false", ("Render", "EnableVSync"): "true",
              ("Render", "VSyncPresentInterval"): "1", ("Render", "EnableTearing"): "false",
              ("Render", "SwapEffect"): "flip_discard", ("Render", "SwapBufferCount"): "3",
              ("Render", "MaxFrameLatency"): "1", ("Render", "FramerateLimitMode"): "0"}
    if frame_limit:
        render[("Render", "FramerateLimit")] = str(frame_limit)
    if refresh:
        render[("Render", "MaximumRefreshRate")] = str(refresh)
    width, height = hardware.get("width"), hardware.get("height")
    if width and height:
        render[("Render", "Resolution")] = f"{int(width)}x{int(height)}"
    else:
        notes.append("display resolution unknown; existing resolution retained")
    for key in ("UIFramerateLimit", "UIFramerateLimitMap", "UIFramerateLimitInventory"):
        render[("Render", key)] = "120"
    render.update({("Render", "UIFramerateLimitMain"): "60",
                   ("Render", "LoadingScreenFramerateLimit"): "60",
                   ("HAVOK", "Enabled"): "true", ("HAVOK", "DynamicMaxTimeScaling"): "true",
                   ("HAVOK", "MinimumFramerate"): "40", ("HAVOK", "PhysicsDamagePatch"): "true",
                   ("HAVOK", "PerformanceMode"): "false"})
    if refresh:
        render[("HAVOK", "MaximumFramerate")] = str(refresh)
    engine_values = {("Patches", "bFormCaching"): "true", ("Patches", "bTreeLodReferenceCaching"): "true",
                     ("Patches", "bINISettingCollection"): "true", ("Patches", "bMaxStdIO"): "true",
                     ("Patches", "iSaveGameMaxSize"): "128", ("Patches", "bRegularQuicksaves"): "true",
                     **{("MemoryManager", key): "true" for key in (
                         "bOverrideMemoryManager", "bOverrideScrapHeap", "bOverrideScaleformAllocator",
                         "bOverrideRenderPassCache", "bOverrideHavokMemorySystem", "bReplaceImports")},
                     ("Debug", "bDisableTBB"): "false"}
    # Unattended launches can stall or pause while Skyrim is unfocused.
    ini_settings = {
        "settings.ini": {("General", "LocalSettings"): "true", ("General", "LocalSaves"): "true"},
        "Skyrim.ini": {("General", "bUseCombinedObjects"): "1", ("General", "bAlwaysActive"): "1",
                       ("General", "uGridsToLoad"): "5", ("General", "uExterior Cell Buffer"): "36",
                       ("Display", "iShadowMapResolutionPrimary"): "4096",
                       ("Decals", "uMaxSkinDecalPerActor"): "100",
                       ("Papyrus", "fUpdateBudgetMS"): "1.2", ("Papyrus", "fExtraTaskletBudgetMS"): "1.2",
                       ("Papyrus", "fPostLoadUpdateTimeMS"): "500", ("Papyrus", "bEnableLogging"): "0",
                       ("Papyrus", "bEnableTrace"): "0"},
        "SkyrimPrefs.ini": {("Display", "bFull Screen"): "0", ("Display", "bBorderless"): "1",
                            ("Display", "iVSyncPresentInterval"): "0",
                            ("Display", "iShadowMapResolution"): "4096", ("Display", "fShadowDistance"): "10000",
                            ("Display", "bDrawLandShadows"): "1",
                            ("Display", "iReflectionResolutionDivider"): "1",
                            ("Particles", "iMaxDesired"): "2000", ("Decals", "uMaxDecals"): "2000",
                            ("Display", "fInteriorShadowDistance"): "3000", ("Display", "bFXAAEnabled"): "0",
                            # Ultra.ini of the game install sets these four to 1; the profile still has 0
                            ("Display", "bUsePrecipitationOcclusion"): "1", ("Display", "bEnableImprovedSnow"): "1",
                            ("Display", "bEnableProjecteUVDiffuseNormals"): "1", ("Display", "bToggleSparkles"): "1",
                            ("Display", "bUseTAA"): "0", ("Display", "bSAOEnable"): "0",
                            ("Display", "bScreenSpaceReflectionEnabled"): "0",
                            ("LOD", "fLODFadeOutMultObjects"): "15", ("LOD", "fLODFadeOutMultItems"): "10",
                            ("LOD", "fLODFadeOutMultActors"): "10"}}
    if width and height:
        ini_settings["SkyrimPrefs.ini"].update({("Display", "iSize W"): str(int(width)),
                                                ("Display", "iSize H"): str(int(height))})
    for filename, sections in (preset.get("ini") or {}).items():
        for section, keys in sections.items():
            for key, value in keys.items():
                ini_settings.setdefault(filename, {})[(section, key)] = str(value)
    preset_cs = {(section, key): value for section, keys in (preset.get("cs") or {}).items()
                 for key, value in keys.items()}
    updates = defaultdict(dict)
    # NGIO generates this INI only on first launch. Seed its first-run question
    # marker through the normal snapshotted INI path, retaining existing owner
    # values and the independent RayCastConfig/Ray-cast-error-message preference.
    if _find_config(ctx, "SKSE/Plugins/NGIO-NG.dll"):
        ngio = (_find_config(ctx, "SKSE/Plugins/GrassControl.ini") or
                ctx.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini")
        # This flag acknowledges NGIO's first-run question, not the owner's
        # independent RayCastConfig preference. Explicit false is unsafe on
        # normal GO/PLAY; snapshot it and force true on every run.
        updates[ngio][("Debug", "Asked-Enable-Raycast-Warning")] = "true"
    # Normal GO must set effective first-run UI defaults in the fresh-installed
    # owner of each INI. The existing snapshot protects owner-edited values.
    # A local translation overlay cannot be relied on for a fresh machine.
    for dll, relative, section, key, value in (
        ("ImmersiveEquipmentDisplays.dll", "ImmersiveEquipmentDisplays.ini",
         "GUI", "DisableIntroBanner", "true"),
        ("OpenAnimationReplacer.dll", "OpenAnimationReplacer.ini",
         "UI", "bShowWelcomeBanner", "false"),
        # Values taken from each plugin's own files (AUDIT-ingame.md): IED's DLL default next to the
        # LogLevel key is "message" (shipped ini says debug); Animation Motion Revolution's ini comment
        # lists 2 = info; CBPC's ini comments say "decrease SkipFramesPelvis for smoother animation"
        # and "I suggest leaving ActorBounceDistance at 4096".
        ("ImmersiveEquipmentDisplays.dll", "ImmersiveEquipmentDisplays.ini", "General", "LogLevel", "message"),
        ("AnimationMotionRevolution.dll", "AnimationMotionRevolution.ini", "Debug", "uLogLevel", "2"),
        ("CBPCSystem.ini", "CBPCSystem.ini", "", "SkipFramesPelvis", "0"),
        ("CBPCSystem.ini", "CBPCSystem.ini", "", "ActorBounceDistance", "4096"),
    ):
        plugin = "SKSE/Plugins/" + dll
        ini = "SKSE/Plugins/" + relative
        if _find_config(ctx, plugin) or _find_config(ctx, ini):
            target = (_find_config(ctx, ini) or
                      ctx.mo2 / "overwrite" / "SKSE" / "Plugins" / relative)
            # CBPCSystem.ini has no [section]: rewrite only a key that exists, never add a "[]" header.
            if not section and ("", key.casefold()) not in _tune_values(_tune_text(target)[0]):
                continue
            updates[target][(section, key)] = value
    engine_text, _, _ = _tune_text(engine)
    existing_engine = _tune_values(engine_text)
    updates[engine].update({key: value for key, value in engine_values.items()
                            if (key[0].casefold(), key[1].casefold()) in existing_engine})
    custom_values = _tune_values(_tune_text(custom)[0]) if custom else {}
    for key, value in render.items():
        identity = (key[0].casefold(), key[1].casefold())
        updates[custom if custom and identity in custom_values else base][key] = value
    profile_custom = ctx.profile_dir / "SkyrimCustom.ini"
    custom_ini_values = _tune_values(_tune_text(profile_custom)[0])
    for filename, values in ini_settings.items():
        for key, value in values.items():
            identity = (key[0].casefold(), key[1].casefold())
            target = profile_custom if filename != "settings.ini" and identity in custom_ini_values else ctx.profile_dir / filename
            updates[target][key] = value
    if not profile_custom.is_file():
        updates.setdefault(profile_custom, {})
    outputs, changes, files = {}, [], []
    for path, values in updates.items():
        source = path
        if not path.is_file() and path.parent == ctx.profile_dir and path.name != "settings.ini":
            source = ctx.ini / path.name
        text, encoding, bom = _tune_text(source)
        old = _tune_values(text)
        updated = _section_values(text, values)
        content = bom + updated.encode(encoding)
        original = path.read_bytes() if path.is_file() else None
        if original != content:
            outputs[path] = content
        entries = []
        for (section, key), value in values.items():
            row = {"section": section, "key": key,
                   "old": old.get((section.casefold(), key.casefold()), []), "new": value}
            entries.append(row)
            if row["old"] != [value]:
                changes.append({"file": str(path), **row})
        files.append({"path": str(path), "settings": entries, "changed": path in outputs})
    # QuickLoot IE ships trace logging that flushes every line; "info" is the DLL's own default level.
    # The edited copy goes to overwrite so the source mod folder stays untouched.
    quickloot = _find_config(ctx, "SKSE/Plugins/QuickLootIE.json")
    if quickloot:
        target = ctx.mo2 / "overwrite" / "SKSE" / "Plugins" / "QuickLootIE.json"
        text, encoding, bom = _tune_text(quickloot)
        rows = []
        for key in ("logLevel", "logFlush"):
            text, count = re.subn(rf'("{key}"\s*:\s*)"trace"', r'\1"info"', text)
            if count:
                rows.append({"section": "", "key": key, "old": ["trace"], "new": "info"})
        if rows:
            outputs[target] = bom + text.encode(encoding)
            changes += [{"file": str(target), **row} for row in rows]
            files.append({"path": str(target), "settings": rows, "changed": True})
    cs_entries = []
    if cs and upscale and refresh:
        desired = {"frameGenerationMode": int(fg), "frameGenerationForceEnable": 0,
                   "frameGenerationAllowInMenus": False, "frameLimitMode": 0,
                   "reflexLowLatencyBoost": False, "reflexUseFPSLimit": False,
                   "presetDLSS": 0, "sharpnessEnabledDLSS": False}
        if nvidia_rtx:
            # DLAA is DLSS with qualityMode 0. Verified against doodlum/skyrim-community-shaders
            # at dd2677fc4020db1da91b39cebef3dbfbe8913983 (HEAD checked 2026-11-26). No v1.9.1 tag
            # exists upstream (latest tag v1.8.3); the enum lines below are identical at v1.8.3
            # (2f2919a71bed6132b125e41781304c8f6f73d002), but its preset lines are 240/252-253, so
            # the cpp line numbers are HEAD-specific:
            # src/Features/Upscaling.h:43-49 UpscaleMethod {kNONE=0, kTAA=1, kFSR=2, kDLSS=3};
            # src/Features/Upscaling.cpp:232-237 DLSS preset list ends with "DLAA" (index 4);
            # Upscaling.cpp:249-250 presetIndex = 4 - qualityMode, so qualityMode 0 selects DLAA.
            desired.update(upscaleMethod=3, qualityMode=0)
        desired["reflexLowLatencyMode"] = False if fg else nvidia_rtx
        desired.update({key: value for (section, key), value in preset_cs.items() if section == "Upscaling"})
        missing = [key for key in desired if key not in upscale]
        if missing:
            raise ValueError("Community Shaders Upscaling keys missing from SettingsUser.json, "
                             "tune cannot set owned keys: " + ", ".join(missing))
        for key, value in desired.items():
            old = upscale[key]
            cs_entries.append({"section": "Upscaling", "key": key, "old": old, "new": value})
            if old != value or type(old) is not type(value):
                upscale[key] = value
    # Visual features the owner wants on. A missing owned key raises (no silent skip),
    # and the stored type (0/1 integer or boolean) is kept. Upscaling, HDR, UnifiedWater and
    # Exponential Height Fog are deliberately absent so they stay as they are.
    if cs and isinstance(cs_data, dict):
        for (section, key), value in {**CS_FEATURE_SETTINGS, **{
                k: v for k, v in preset_cs.items() if k[0] != "Upscaling"}}.items():
            block = cs_data.get(section)
            if not isinstance(block, dict) or key not in block:
                raise ValueError(f"Community Shaders {section}/{key} missing from SettingsUser.json; "
                                 "tune cannot set owned keys")
            old = block[key]
            new = bool(value) if isinstance(old, bool) else value
            cs_entries.append({"section": section, "key": key, "old": old, "new": new})
            if old != new or type(old) is not type(new):
                block[key] = new
        # Effects11 reads enbseries\enbeffect.fx even without an ENB preset and logs [E] errors.
        # CS 1.9.1 keys a boot-disabled feature by its short name under "Disable at Boot"
        # (src/State.cpp:423-428, Effects11.h GetShortName "Effects11"), so set that bool true.
        boot = cs_data.get("Disable at Boot", {})
        if not isinstance(boot, dict):
            raise ValueError("Community Shaders 'Disable at Boot' is not an object in SettingsUser.json")
        old = boot.get("Effects11")
        cs_entries.append({"section": "Disable at Boot", "key": "Effects11", "old": old, "new": True})
        if old is not True:
            boot["Effects11"] = True
            cs_data["Disable at Boot"] = boot
    if cs_entries:
        if any(entry["old"] != entry["new"] or type(entry["old"]) is not type(entry["new"])
               for entry in cs_entries):
            for entry in cs_entries:
                if entry["old"] != entry["new"] or type(entry["old"]) is not type(entry["new"]):
                    changes.append({"file": str(cs), **entry})
            newline = "\r\n" if "\r\n" in cs_text else "\n"
            updated = json.dumps(cs_data, indent=1, ensure_ascii=False).replace("\n", newline)
            if cs_text.endswith(("\n", "\r")):
                updated += newline
            outputs[cs] = cs_bom + updated.encode(cs_encoding)
        files.append({"path": str(cs), "settings": cs_entries, "changed": cs in outputs})
    result = {"schema": "modops.tune.v2", "hardware": hardware,
              "policy": {"vrr": vrr_value, "vrr_source": vrr_source,
                         "fps_override": int(fps) if fps is not None else None},
              "frame_generation": fg, "framerate_limit": frame_limit, "files": files,
              "changes": changes, "notes": notes, "dry_run": dry_run, "snapshot": None}
    if dry_run:
        return result
    receipt = ctx.profile_dir / "modops-tune.json"
    if not outputs and receipt.is_file():
        previous = _modops().load_json(receipt)
        if previous.get("hardware") == hardware and previous.get("policy") == result["policy"]:
            return result
    snap = _tune_snapshot(ctx, list(outputs), snapshot_fn)
    result["snapshot"] = str(snap)
    try:
        for path, content in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_replace_bytes(path, content)
        _modops().write_json(ctx.profile_dir / "modops-tune.json", result)
    except Exception:
        if snapshot_fn is None:
            _modops().restore(snap)
        raise
    return result


def hardware_report(ctx, *, execute=None, nvidia=None):
    """Report only: no registry write, pagefile change or OS tune."""
    execute = execute or subprocess.run
    mem = {"free_ram_gb": None, "free_vram_gb": None}
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        ("total_physical", ctypes.c_ulonglong),
                        ("avail_physical", ctypes.c_ulonglong),
                        ("total_pagefile", ctypes.c_ulonglong),
                        ("avail_pagefile", ctypes.c_ulonglong),
                        ("total_virtual", ctypes.c_ulonglong),
                        ("avail_virtual", ctypes.c_ulonglong),
                        ("avail_extended_virtual", ctypes.c_ulonglong)]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                mem["free_ram_gb"] = round(status.avail_physical / 2**30, 2)
        except (AttributeError, OSError):
            pass
    gpu_exe = nvidia or shutil.which("nvidia-smi")
    if gpu_exe:
        try:
            r = execute([gpu_exe, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                        capture_output=True, text=True, timeout=8, check=False, creationflags=NO_WINDOW)
            if r.returncode == 0:
                mem["free_vram_gb"] = [round(int(x.strip()) / 1024, 2) for x in
                                        r.stdout.splitlines() if x.strip().isdigit()]
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    disks = {}
    for key, path in (("mo2", ctx.mo2), ("game", ctx.game)):
        if path is None:
            continue
        try:
            stat = shutil.disk_usage(path)
            disks[key] = {"free_gb": round(stat.free / 2**30, 2), "ssd": "UNKNOWN"}
        except OSError:
            disks[key] = {"free_gb": None, "ssd": "UNKNOWN"}
    if os.name == "nt":
        for key, path in (("mo2", ctx.mo2), ("game", ctx.game)):
            if path is None or key not in disks:
                continue
            drive = str(path.drive).rstrip(":\\").upper()
            if not re.fullmatch(r"[A-Z]", drive):
                continue
            media_query = (
                f"$d=Get-Partition -DriveLetter '{drive}' -ErrorAction Stop | Get-Disk;"
                "$p=Get-PhysicalDisk | Where-Object {$_.FriendlyName -eq $d.FriendlyName} | Select-Object -First 1;"
                "@{BusType=([string]$d.BusType);MediaType=([string]$p.MediaType)} | ConvertTo-Json -Compress")
            try:
                r = execute(["powershell.exe", "-NoProfile", "-NonInteractive",
                             "-Command", media_query], capture_output=True,
                            text=True, timeout=12, check=False, creationflags=NO_WINDOW)
                if r.returncode == 0:
                    data = json.loads(r.stdout)
                    medium = str(data.get("MediaType", "")).casefold()
                    bus = str(data.get("BusType", "")).casefold()
                    if medium == "ssd" or bus == "nvme":
                        disks[key]["ssd"] = True
                    elif medium == "hdd":
                        disks[key]["ssd"] = False
                    disks[key]["bus"] = data.get("BusType")
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    pagefile = {"allocated_gb": None, "system_managed": None,
                "warning": "PAGEFILE_UNKNOWN"}
    if os.name == "nt":
        # CIM read-only query, not registry writing or automatic pagefile adjustment.
        query = ("$a=Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue;"
                 "$b=Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue;"
                 "@{AllocatedMB=(@($a|Measure-Object AllocatedBaseSize -Sum)[0].Sum);"
                 "Managed=$b.AutomaticManagedPagefile}|ConvertTo-Json -Compress")
        try:
            r = execute(["powershell.exe", "-NoProfile", "-NonInteractive",
                         "-Command", query], capture_output=True, text=True, timeout=12, creationflags=NO_WINDOW)
            if r.returncode == 0:
                data = json.loads(r.stdout)
                allocated = data.get("AllocatedMB")
                pagefile["allocated_gb"] = round(float(allocated)/1024,2) if allocated is not None else None
                pagefile["system_managed"] = data.get("Managed")
                if pagefile["allocated_gb"] is not None:
                    pagefile["warning"] = ("BELOW_40GB" if pagefile["allocated_gb"] < 40
                                           else "NONE")
                if pagefile["system_managed"] and any(
                        x.get("free_gb") is not None and x["free_gb"] < 40
                        for x in disks.values()):
                    pagefile["warning"] = "SYSTEM_MANAGED_ON_LOW_FREE_DISK"
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if os.name == "nt":
        # Physical disk read-only media type; unknown mapping is not guessed.
        try:
            r = execute(["powershell.exe", "-NoProfile", "-NonInteractive",
                         "-Command", "Get-PhysicalDisk | Select-Object FriendlyName,MediaType | ConvertTo-Json -Compress"],
                        capture_output=True, text=True, timeout=12, creationflags=NO_WINDOW)
            if r.returncode == 0:
                disks["physical_media"] = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return {"schema": "modops.hardware-report.v1", **mem,
            "disks": disks, "pagefile": pagefile,
            "windows_settings_changed": False}


def _wer_localdumps():
    """Values of WER LocalDumps\\SkyrimSE.exe (HKCU first, then HKLM); None when absent or not Windows."""
    if os.name != "nt":
        return None
    import winreg
    key = r"Software\Microsoft\Windows\Windows Error Reporting\LocalDumps\SkyrimSE.exe"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as handle:
                values = {}
                for name in ("DumpFolder", "DumpType", "DumpCount"):
                    try:
                        values[name] = winreg.QueryValueEx(handle, name)[0]
                    except OSError:
                        pass
                return values
        except OSError:
            continue
    return None


def crash_capture_preflight(ctx, *, wer_reader=None):
    """Report only (WARN never blocks): can a SkyrimSE.exe crash be captured for diagnosis?
    Each problem string is the fix text. The load line is CrashLogger.dll in SKSE logs (SSE build)."""
    problems = []
    wer = (wer_reader or _wer_localdumps)() or {}
    if not wer:
        problems.append(r"WER LocalDumps\SkyrimSE.exe not set: add HKCU\Software\Microsoft\Windows\Windows "
                        r"Error Reporting\LocalDumps\SkyrimSE.exe with DumpFolder, DumpType=1, DumpCount=5")
    else:
        folder = os.path.expandvars(str(wer.get("DumpFolder") or ""))
        if not folder or not os.path.isdir(folder) or not os.access(folder, os.W_OK):
            problems.append("WER DumpFolder missing or not writable: create the folder and point DumpFolder at it")
        if int(wer.get("DumpType") or 0) < 1:
            problems.append("WER DumpType must be 1 or 2: set DumpType=1")
        if int(wer.get("DumpCount") or 0) < 1:
            problems.append("WER DumpCount must be at least 1: set DumpCount=5")
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    lines = [line for line in (log.read_text(encoding="utf-8", errors="replace") if log.is_file() else "")
             .splitlines() if "crashlogger" in line.lower()]
    if not any(re.search(r"plugin CrashLogger(SSE)?\.dll .*loaded correctly", line, re.I) for line in lines):
        problems.append("CrashLogger load line missing in skse64.log: install CrashLogger and start the game once")
    errors = [line for line in lines if re.search(r"error|fail", line, re.I)]
    if errors:
        problems.append("CrashLogger init error in skse64.log: " + errors[-1][:200])
    return {"status": "WARN" if problems else "PASS", "problems": problems}


def disk_preflight(ctx, entries, *, size_lookup=None):
    """Never treat an unknown archive size as zero."""
    size_lookup = size_lookup or (lambda e: e.get("archive_size_bytes"))
    missing, total = 0, 0
    for entry in entries:
        if (ctx.mo2 / "mods" / entry["name"]).is_dir():
            continue
        if entry.get("kind") not in ("nexus", "github", "https", "direct"):
            continue
        size = size_lookup(entry)
        if isinstance(size, int) and size >= 0:
            total += size
        else:
            missing += 1
    free = None
    try:
        free = shutil.disk_usage(ctx.mo2).free
    except OSError:
        pass
    required = int(total * 2.5)
    warnings = []
    if missing:
        warnings.append(f"UNKNOWN_ARCHIVE_SIZES:{missing}")
    if free is not None and free < required:
        warnings.append("FREE_SPACE_BELOW_ARCHIVES_2_5X")
    return {"known_archive_bytes": total, "unknown_archives": missing,
            "required_free_bytes_at_2_5x": required, "free_bytes": free,
            "warnings": warnings}




def _rva_location(data, rva, sections, headers_end):
    if rva < headers_end:
        return rva
    for virtual, extent, raw, raw_size in sections:
        if virtual <= rva < virtual + max(extent, raw_size):
            delta = rva - virtual
            if delta < raw_size:
                return raw + delta
            break
    raise ValueError("PE RVA does not resolve to on-disk data")


def _pe_export(path, name=b"SKSEPlugin_Version"):
    """Resolve a 64-bit Windows PE named exported DATA symbol without executing DLLs."""
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("SKSE DLL too large to inspect")
    data = path.read_bytes()
    if len(data) < 512 or data[:2] != b"MZ":
        raise ValueError("not a PE executable")
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("PE signature missing")
    sections_count = struct.unpack_from("<H", data, pe + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    if opt + opt_size > len(data) or struct.unpack_from("<H", data, opt)[0] != 0x20b:
        raise ValueError("not a PE32+ DLL")
    if opt_size < 120:
        raise ValueError("PE optional header too small")
    headers_end = struct.unpack_from("<I", data, opt + 60)[0]
    exports_rva, exports_size = struct.unpack_from("<II", data, opt + 112)
    if not exports_rva or not exports_size:
        raise ValueError(f"{name.decode('ascii')} export absent")
    sections = []
    for i in range(sections_count):
        off = opt + opt_size + i * 40
        if off + 40 > len(data):
            raise ValueError("truncated PE section table")
        virtual_size, virtual, raw_size, raw = struct.unpack_from("<IIII", data, off + 8)
        sections.append((virtual, virtual_size, raw, raw_size))
    translate = lambda addr: _rva_location(data, addr, sections, headers_end)
    exp = translate(exports_rva)
    if exp + 40 > len(data):
        raise ValueError("truncated PE export directory")
    functions, names = struct.unpack_from("<II", data, exp + 20)
    if not 0 < names < 65536 or not 0 < functions < 65536:
        raise ValueError("invalid export counts")
    funcs_rva, names_rva, ords_rva = struct.unpack_from("<III", data, exp + 28)
    funcs, names_at, ords = translate(funcs_rva), translate(names_rva), translate(ords_rva)
    for index in range(names):
        if names_at + index * 4 + 4 > len(data):
            break
        name_rva = struct.unpack_from("<I", data, names_at + index * 4)[0]
        start = translate(name_rva)
        end = data.find(b"\x00", start, min(len(data), start + 100))
        if end < 0 or data[start:end] != name:
            continue
        ordinal = struct.unpack_from("<H", data, ords + 2 * index)[0]
        if ordinal >= functions:
            raise ValueError("invalid exported ordinal")
        export_rva = struct.unpack_from("<I", data, funcs + 4 * ordinal)[0]
        if exports_rva <= export_rva < exports_rva + exports_size:
            raise ValueError(f"forwarded {name.decode('ascii')} export")
        return data, translate(export_rva)
    raise ValueError(f"{name.decode('ascii')} export absent")


def parse_skse_version(path: Path, runtime=RUNTIME):
    """Read official PluginVersionData without executing the plugin.

    PluginAPI.h uses 252 support-email bytes: extended flags are at 772,
    ordinary flags at 776, 16 zero-terminated versions at 780, and the
    minimum SKSE version at 844 (848 bytes total). HEADER_OK describes
    runtime declarations, not a successful load or an installed SKSE check.
    """
    path = Path(path)
    info = {"name": path.stem, "plugin_version": None, "runtime_versions": [],
            "address_library_independent": False, "signature_independent": False,
            "exact_runtime_match": False, "skse_required": None,
            "compatible": None, "status": "UNKNOWN", "source": str(path)}
    if runtime is None:
        info["reason"] = "installed game runtime is unavailable"
        return info
    try:
        data, offset = _pe_export(path)
    except PermissionError as exc:
        info.update(status="UNREADABLE", reason=f"{type(exc).__name__}: {exc}")
        return info
    except (OSError, ValueError, struct.error) as exc:
        info["reason"] = str(exc)
        if str(exc) == "SKSEPlugin_Version export absent":
            try:
                _pe_export(path, b"SKSEPlugin_Query")
            except PermissionError as denied:
                info.update(status="UNREADABLE", reason=f"{type(denied).__name__}: {denied}")
            except (OSError, ValueError, struct.error) as query_error:
                if str(query_error) == "SKSEPlugin_Query export absent":
                    info["skse_exports_absent"] = True
            else:
                info.update(status="LEGACY_QUERY",
                            reason="not loadable by SKSE64 2.x (no SKSEPlugin_Version)")
        return info
    if offset + 848 > len(data):
        info["reason"] = "SKSEPlugin_Version truncated"
        return info
    version, plugin_version = struct.unpack_from("<II", data, offset)
    info["data_version"] = version
    if version != 1:
        info["reason"] = "unsupported SKSEPlugin_Version data version"
        return info
    name = data[offset + 8:offset + 264].split(b"\0", 1)[0].decode("ascii", "replace")
    independence_ex, independence = struct.unpack_from("<II", data, offset + 772)
    versions = []
    for value in struct.unpack_from("<16I", data, offset + 780):
        if value == 0:
            break
        versions.append(value)
    skse_required = struct.unpack_from("<I", data, offset + 844)[0]
    packed_runtime = ((runtime[0] << 24) | (runtime[1] << 16) |
                      (runtime[2] << 4) | (runtime[3] if len(runtime) > 3 else 0))
    exact = packed_runtime in versions
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    build_time = struct.unpack_from("<I", data, pe + 8)[0]
    info.update(name=name, plugin_version=plugin_version,
                runtime_versions=[f"0x{x:08X}" for x in versions],
                version_independence_ex=independence_ex,
                version_independence=independence, build_timestamp=build_time,
                exact_runtime_match=exact, skse_required=skse_required)
    if not name or independence & ~7:
        info["reason"] = ("SKSEPlugin_Version has no plugin name" if not name else
                          "unknown version independence flags")
        return info

    # Match PluginManager::CheckPluginCompatibility: old address-library
    # builds lose their independence claim, but may still list this runtime.
    independent = bool(independence & 3)  # Address Library or signatures
    address_encoding_bad = (
        bool(independence & 1) and tuple(runtime[:3]) >= (1, 7, 99)
        and not (independence_ex & 2)
        and 520128000 <= build_time < 1748217600
    )
    if address_encoding_bad:
        independent = False
    structures_bad = (
        independent and tuple(runtime[:3]) >= (1, 6, 629)
        and not (independence & 4 or independence_ex & 1)
    )
    info["address_library_independent"] = bool(
        independent and independence & 1 and not structures_bad)
    info["signature_independent"] = bool(
        independent and independence & 2 and not structures_bad)
    if structures_bad:
        info.update(status="HEADER_BAD", compatible=False,
                    reason="independence flags only support pre-1.6.629 structures")
    elif exact or independent:
        info.update(status="HEADER_OK", compatible=True,
                    reason=("exact runtime listed" if exact else
                            "valid runtime independence declaration"))
    elif versions or address_encoding_bad:
        info.update(status="HEADER_BAD", compatible=False,
                    reason=("declared runtimes exclude the installed runtime" if versions else
                            "old Address Library encoding excludes this runtime"))
    else:
        info["reason"] = "no declared runtimes or valid independence evidence"
    return info


def skse_scan(ctx, *, fix=False, snapshot_fn=None, parser=None, exempt_mods=()):
    """Report shared compatibility evidence; isolate only effective log rejections.

    exempt_mods remains accepted for existing callers, but cannot override an
    observed rejection. Header doubts and shadowed DLLs never disable a mod.
    """
    from modops_compat import disable_mods, inspect_dlls
    inspection = inspect_dlls(ctx, parser=parser)
    unreadable = inspection["unreadable"]
    denied_mods = set(inspection["unreadable_mods"])
    shared_denial = any(e["mod"] == "<profile evidence>" for e in unreadable)
    problems = [
        {"mod": row["mod"], "dll": row["dll"], "status": row["status"],
         "reason": row["reason"]}
        for row in inspection["dlls"]
        if row["effective"] and row["status"] in {"HEADER_BAD", "REJECTED"}
    ]
    to_disable = sorted({
        row["mod"] for row in problems
        if row["status"] == "REJECTED" and not row["mod"].startswith("<")
        and row["mod"] not in denied_mods and not shared_denial
    })
    report = {"schema": "modops.skse-scan.v1", "runtime": inspection["runtime"],
              "dlls": inspection["dlls"], "incompatible": problems,
              "duplicates": inspection["duplicates"], "disabled": [],
              "would_disable": to_disable, "unreadable": unreadable,
              "unreadable_count": len(unreadable),
              "counts": {"UNVERIFIED_UNREADABLE": len(denied_mods)},
              "unreadable_mods": [
                  {"name": name, "verdict": "UNVERIFIED_UNREADABLE",
                   "reason": "; ".join(e["reason"] for e in unreadable if e["mod"] == name)}
                  for name in sorted(denied_mods)]}
    if fix and to_disable:
        snap = disable_mods(ctx, to_disable, snapshot_fn=snapshot_fn)
        if snap is not None:
            report["snapshot"] = str(snap)
        report["disabled"] = to_disable
    return report


def ensure_loot(ctx):
    """Pinned LOOT v0.29.2 portable archive verified by its publisher SHA256."""
    env = toolpins.env_override("loot")
    if env:
        return env
    root = ctx.tools / "loot"
    # The archive unpacks into a versioned subfolder; reuse it when present.
    found = list(root.rglob("LOOT.exe")) if root.is_dir() else []
    if len(found) == 1:
        return toolpins.require("loot", found[0])
    if not ctx.seven_zip:
        ctx.seven_zip = _modops().ensure_7zip(ctx)
    raw = ctx.tools / "downloads" / LOOT_PIN["asset"]
    _modops().download_verified(LOOT_PIN["url"], raw, LOOT_PIN["sha256"])
    _modops().extract(raw, root, ctx.seven_zip)
    matches = list(root.rglob("LOOT.exe"))
    if len(matches) != 1:
        raise ValueError("pinned LOOT archive missing unique LOOT.exe")
    return toolpins.require("loot", matches[0])


def ensure_loot_data(ctx, game_path=None, local_path=None):
    """Isolated LOOT state with immutable, SHA256-checked masterlist and prelude.

    game_path and local_path point LOOT at a plugin-only view and its own
    plugins.txt directory (settings.toml keys path and local_path).
    """
    if ctx.game is None or not (ctx.game / "SkyrimSE.exe").is_file():
        raise ValueError("LOOT requires a configured Skyrim Special Edition game path")
    data = ctx.tools / "loot-data"
    for pin, relative in (
        (LOOT_MASTERLIST_PIN, Path("games/Skyrim Special Edition/masterlist.yaml")),
        (LOOT_PRELUDE_PIN, Path("prelude/prelude.yaml")),
    ):
        target = data / relative
        _modops().download_verified(pin["url"], target, pin["sha256"])
        if not target.is_file() or hash_file(target) != pin["sha256"]:
            raise ValueError(f"LOOT pinned {relative.name}: SHA256 mismatch; refusing launch")
    settings = (
        "enableDebugLogging = true\n"
        "enableLootUpdateCheck = false\n"
        "game = 'Skyrim Special Edition'\n"
        "language = 'en'\n"
        f"lastVersion = {json.dumps(LOOT_PIN['tag'])}\n"
        f"preludeSource = {json.dumps(LOOT_PRELUDE_PIN['url'])}\n"
        "updateMasterlist = false\n"
        "useNoSortingChangesDialog = false\n"
        "\n[[games]]\n"
        "folder = 'Skyrim Special Edition'\n"
        "gameId = 'Skyrim Special Edition'\n"
        "master = 'Skyrim.esm'\n"
        f"masterlistSource = {json.dumps(LOOT_MASTERLIST_PIN['url'])}\n"
        "minimumHeaderVersion = 1.7\n"
        "name = 'TES V: Skyrim Special Edition'\n"
        f"path = {json.dumps(str(game_path or ctx.game), ensure_ascii=False)}\n"
        + (f"local_path = {json.dumps(str(local_path), ensure_ascii=False)}\n"
           if local_path else "")
    ).encode("utf-8")
    settings_file = data / "settings.toml"
    if not settings_file.is_file() or settings_file.read_bytes() != settings:
        atomic_replace_bytes(settings_file, settings, make_parents=True, durable=True)
    return data


def _loot_log_evidence(data):
    """Bounded evidence from isolated LOOT state, not the owner's global log."""
    log = data / "LOOTDebugLog.txt"
    if not log.is_file():
        return {"log_tail": [], "log_errors": []}
    try:
        with log.open("rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - 256 * 1024))
            lines = handle.read().decode("utf-8-sig", "replace").splitlines()
    except OSError as exc:
        return {"log_tail": [f"LOOT log unreadable: {type(exc).__name__}"], "log_errors": []}
    return {"log_tail": lines[-60:],
            "log_errors": [line for line in lines if "[error]" in line.casefold()][-60:]}


def _loot_qt_dialog(win):
    """A visible secondary LOOT.exe Qt top-level window blocks auto-sort.

    Qt QMessageBox windows (e.g. First-Time Tips) use Qt*QWindow* rather
    than Win32 #32770 and may not expose a Win32 modal flag.
    """
    title = str(win.get("title", "")).strip()
    klass = str(win.get("class", "")).casefold()
    return (win.get("visible") is True and title and title.casefold() != "loot"
            and str(win.get("exe", "")).casefold() == "loot.exe"
            and klass.startswith("qt") and "qwindow" in klass)


def _loot_log_errors(data):
    """(log size, [error] lines logged after masterlist loading began).

    LOOT cancels --auto-sort when any error message is displayed and then stays
    open without logging again; its own start-up errors (theme style sheet) come
    before the masterlist is parsed and are ignored.
    """
    log = data / "LOOTDebugLog.txt"
    marker_bytes = LOOT_LOAD_MARKER.encode("ascii")
    try:
        if not log.is_file():
            return 0, []
        with log.open("rb") as stream:
            stream.seek(0, 2)
            size = stream.tell()
            # The log is truncated before launch, so the marker sits near the start;
            # a long trace must not push it out of the tail window.
            stream.seek(0)
            head = stream.read(LOOT_LOG_HEAD_BYTES)
            index = head.lower().find(marker_bytes)
            tail_start = max(0, size - LOOT_LOG_TAIL_BYTES)
            if index < 0:
                stream.seek(tail_start)
                index = stream.read().lower().find(marker_bytes)
                if index < 0:
                    return size, []
                index += tail_start
            start = max(index, tail_start)
            stream.seek(start)
            text = stream.read().decode("utf-8-sig", "replace")
    except OSError:
        return 0, []
    lines = text.splitlines()
    if start > index:
        lines = lines[1:]  # first line of a mid-file window may be partial
    return size, [line[:500] for line in lines if "[error]" in line.casefold()]


def _loot_stop_signal(data, windows, state=None):
    """Fail closed on fresh cancellation text, logged errors or a blocking window.

    With a state dict, an [error] line after masterlist loading stops the run
    once the log has not grown for one more poll (auto-sort is then cancelled).
    """
    log = data / "LOOTDebugLog.txt"
    try:
        if log.is_file():
            with log.open("rb") as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - 512 * 1024))
                lines = stream.read().decode("utf-8-sig", "replace").splitlines()
            for line in reversed(lines):
                if LOOT_CANCEL_TEXT in line.casefold():
                    return {"source": "log", "message": line[:500]}
    except OSError:
        pass  # Log reading is diagnostic; the normal deadline still applies.
    for win in windows:
        title = str(win.get("title", ""))
        if LOOT_CANCEL_TEXT in title.casefold():
            return {"source": "window", "message": title[:500]}
        if win.get("visible") and (win.get("modal") or _loot_qt_dialog(win)):
            return {"source": "blocking_modal", "message": title[:500],
                    "pid": win.get("pid"), "class": win.get("class")}
    if state is not None:
        size, errors = _loot_log_errors(data)
        key = (size, len(errors)) if errors else None
        settled = key is not None and state.get("log_key") == key
        state["log_key"] = key
        if settled:
            return {"source": "log_error", "message": errors[0],
                    "errors": errors[:10], "error_count": len(errors)}
    return None


def _loot_order_digest(path):
    return hash_file(path) if path.is_file() else None


def _loot_windows(mo2_pid):
    """Read-only top-level windows for the owned MO2/LOOT process tree."""
    if os.name != "nt":
        return []
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        user = ctypes.WinDLL("user32", use_last_error=True)
        kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateToolhelp32Snapshot(0x00000002, 0)
        if handle == ctypes.c_void_p(-1).value:
            return []
        processes = {}
        try:
            item = PROCESSENTRY32W()
            item.dwSize = ctypes.sizeof(item)
            ok = kernel.Process32FirstW(handle, ctypes.byref(item))
            while ok:
                processes[int(item.th32ProcessID)] = (
                    int(item.th32ParentProcessID), str(item.szExeFile))
                ok = kernel.Process32NextW(handle, ctypes.byref(item))
        finally:
            kernel.CloseHandle(handle)

        owned = {int(mo2_pid)}
        for _ in range(len(processes)):
            new = {pid for pid, (parent, _) in processes.items() if parent in owned}
            if new <= owned:
                break
            owned.update(new)
        watched = {pid for pid in owned if
                   pid == int(mo2_pid) or
                   processes.get(pid, (0, ""))[1].casefold() == "loot.exe"}
        result = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.IsWindowVisible.argtypes = [wintypes.HWND]

        @callback_type
        def visit(hwnd, _param):
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in watched:
                title = ctypes.create_unicode_buffer(512)
                klass = ctypes.create_unicode_buffer(128)
                user.GetWindowTextW(hwnd, title, len(title))
                user.GetClassNameW(hwnd, klass, len(klass))
                if title.value or klass.value == "#32770":
                    window = {
                        "pid": pid.value, "exe": processes.get(pid.value, (0, ""))[1],
                        "title": title.value[:300], "class": klass.value,
                        "modal": klass.value == "#32770",
                        "visible": bool(user.IsWindowVisible(hwnd)),
                    }
                    window["modal"] = window["modal"] or _loot_qt_dialog(window)
                    result.append(window)
            return True

        user.EnumWindows(visit, 0)
        return result[:60]
    except (OSError, AttributeError, ValueError) as exc:
        return [{"inspection_error": type(exc).__name__}]


class LootCleanupError(RuntimeError):
    """An owned LOOT/MO2 process was not verifiably stopped; abort the go transaction."""


def _loot_cleanup_owned(proc):
    """Preserve strict owned-tree cleanup; never silently continue if uncertain."""
    if proc is None:
        return
    try:
        if proc.poll() is None:
            killed = terminate_tree(proc.pid, runner=subprocess.run)
            if killed.returncode:
                raise LootCleanupError(
                    f"LOOT owned tree kill failed (exit {killed.returncode}); aborting go")
            proc.wait(timeout=20)
        if proc.poll() is None:
            raise LootCleanupError("LOOT process still alive after cleanup; aborting go")
    except (OSError, subprocess.SubprocessError) as exc:
        raise LootCleanupError(
            f"LOOT owned process cleanup unverified: {type(exc).__name__}; aborting go") from exc


def _loot_view_root(ctx):
    return ctx.tools / "loot-view"


def _loot_plugin_lines(path, encoding="utf-8-sig"):
    """(active, name) rows of a plugins.txt style file; comments skipped."""
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding=encoding).splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            rows.append((text.startswith("*"), text.lstrip("*").strip()))
    return rows


def _loot_remove_view(root):
    """Remove the view; hardlinks drop only the extra directory entries."""
    if root.exists():
        _modops()._rmtree(root)


def _loot_link(source, target):
    """Hardlink a writable regular file; copy symlinks and read-only files.

    The read-only attribute lives on the shared NTFS file record: a hardlink to a
    read-only file cannot be unlinked, and clearing it during cleanup would strip
    the attribute from the real game or mod file.
    """
    try:
        mode = os.lstat(source).st_mode
        if not stat.S_ISLNK(mode) and mode & stat.S_IWRITE:
            os.link(source, target)
            return 0
    except OSError:
        pass
    shutil.copy2(source, target)  # read-only, symlink or other volume: a private copy
    os.chmod(target, stat.S_IREAD | stat.S_IWRITE)
    return 1


def _loot_link_requirement_files(ctx, game, data):
    """Link the non-plugin files LOOT masterlist conditions test.

    A missing SKSE DLL or ../skse64_loader.exe raises an error message, and
    LOOT cancels --auto-sort while any error message is displayed. Game-root
    files and the winning SKSE/Plugins DLL/INI files are linked (no BSAs);
    symlinks are skipped.
    """
    from modops_conflicts import ordered_mods

    def plain(path):
        return path.is_file() and not path.is_symlink()

    copied = 0
    if ctx.game and ctx.game.is_dir():
        for path in sorted(ctx.game.iterdir()):
            if plain(path) and not (game / path.name).exists():
                copied += _loot_link(path, game / path.name)
    sources = [ctx.game / "Data" / "SKSE" / "Plugins"] if ctx.game else []
    sources += [ctx.mo2 / "mods" / name / "SKSE" / "Plugins"
                for name in ordered_mods(ctx.profile_dir)]
    sources.append(ctx.mo2 / "overwrite" / "SKSE" / "Plugins")  # highest priority
    target = data / "SKSE" / "Plugins"
    for folder in sources:  # lowest priority first; later mods replace earlier links
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if plain(path) and path.suffix.lower() in (".dll", ".ini"):
                target.mkdir(parents=True, exist_ok=True)
                dest = target / path.name
                if dest.exists() or dest.is_symlink():
                    try:
                        dest.unlink()
                    except PermissionError:
                        os.chmod(dest, stat.S_IREAD | stat.S_IWRITE)
                        dest.unlink()
                copied += _loot_link(path, dest)
    return copied


def _loot_seed(ctx):
    """(visible, active, implicit, names): the winning plugins LOOT is seeded with, in seed order.

    Post-LOOT ModOps - * outputs stay at the tail outside LOOT.
    """
    from modops_conflicts import ordered_mods, plugin_paths
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    listed = _loot_plugin_lines(ctx.profile_dir / "plugins.txt")
    active = {name.casefold() for on, name in listed if on}
    order = [name for _on, name in _loot_plugin_lines(ctx.profile_dir / "loadorder.txt")]
    order += [name for _on, name in listed]
    implicit = [n for n in _modops().implicit_game_plugins(ctx) if n.casefold() in visible]
    seen, names = {n.casefold() for n in implicit}, []
    for name in order:
        key = name.casefold()
        if key in visible and key not in seen and not key.startswith("modops - "):
            seen.add(key)
            names.append(visible[key]["name"])
    return visible, active, implicit, names


def _loot_build_view(ctx, root):
    """Plugin-only game view outside USVFS: Data holds hardlinks to the winning
    plugins, appdata holds the seeded plugins.txt. Besides game-root files and SKSE
    DLL/INI files nothing else is linked, so LOOT sees no BSAs (asset-overlap edges from archives are not available)."""
    _loot_remove_view(root)  # a view left by a crashed run is never reused
    game, data, appdata = root / "game", root / "game" / "Data", root / "appdata"
    data.mkdir(parents=True)
    appdata.mkdir(parents=True)
    visible, active, implicit, names = _loot_seed(ctx)
    copied = 0
    for name in [*implicit, *names]:
        found = visible[name.casefold()]
        copied += _loot_link(found["path"], data / found["name"])
    exe = ctx.game / "SkyrimSE.exe" if ctx.game else None
    if exe is not None and exe.is_file():
        _loot_link(exe, game / "SkyrimSE.exe")
    ccc = ctx.game / "Skyrim.ccc" if ctx.game else None
    if ccc is not None and ccc.is_file():
        _loot_link(ccc, game / "Skyrim.ccc")  # keeps creations at their fixed early slots
    copied += _loot_link_requirement_files(ctx, game, data)
    # Skyrim SE plugins.txt omits the implicit plugins, as the game writes it.
    seed = "".join(("*" if n.casefold() in active else "") + n + "\r\n"
                   for n in names).encode("cp1252", "replace")
    (appdata / "plugins.txt").write_bytes(seed)
    return {"root": root, "game": game, "appdata": appdata, "names": names, "seed": seed,
            "implicit": implicit, "copied_instead_of_linked": copied}


def _loot_apply_order(ctx, view):
    """Read LOOT's plugins.txt back and write the profile order; raises on any
    mismatch with the seeded plugin set so a partial result is never applied."""
    implicit = {n.casefold() for n in view["implicit"]}
    result = [name for _on, name in
              _loot_plugin_lines(view["appdata"] / "plugins.txt", "cp1252")
              if name.casefold() not in implicit]
    expected = {n.casefold() for n in view["names"]}
    if len(result) != len(view["names"]) or {n.casefold() for n in result} != expected:
        raise ValueError("LOOT plugins.txt readback does not match the seeded plugin set")
    return _loot_write_order(ctx, *_loot_order_texts(ctx, view["implicit"], result))


def _loot_order_texts(ctx, implicit_names, result):
    """(plugins.txt, loadorder.txt) text for a LOOT order, composed over the current profile rows."""
    implicit = {n.casefold() for n in implicit_names}
    profile = ctx.profile_dir
    rows = _loot_plugin_lines(profile / "plugins.txt")
    flags = {name.casefold(): on for on, name in rows}
    placed = {n.casefold() for n in result} | implicit
    rest = [(on, name) for on, name in rows if name.casefold() not in placed]
    old = [name for _on, name in _loot_plugin_lines(profile / "loadorder.txt")]
    tail = [n for n in old if n.casefold() not in placed]
    plugins_text = "# Generated by Dragon Break Workshop\n" + "".join(
        ("*" if flags.get(n.casefold(), True) else "") + n + "\n" for n in implicit_names
    ) + "".join(
        ("*" if flags.get(n.casefold()) else "") + n + "\n" for n in result) + "".join(
        ("*" if on else "") + n + "\n" for on, n in rest)
    order_text = "".join(n + "\n" for n in [*implicit_names, *result, *tail])
    return plugins_text, order_text


def _loot_write_order(ctx, plugins_text, order_text):
    """Write the pair; False when loadorder.txt already holds this order."""
    profile = ctx.profile_dir
    order_file = profile / "loadorder.txt"
    if order_file.is_file() and order_file.read_bytes() == order_text.encode("utf-8"):
        return False  # LOOT left the order as it was: write nothing
    plugins_file = profile / "plugins.txt"
    before = plugins_file.read_bytes() if plugins_file.is_file() else None
    _modops().write_text(plugins_file, plugins_text)
    try:
        _modops().write_text(profile / "loadorder.txt", order_text)
    except OSError:
        # The two files are a pair: put the first one back before reporting.
        if before is None:
            plugins_file.unlink(missing_ok=True)
        else:
            atomic_replace_bytes(plugins_file, before)
        raise
    return True


def _loot_real_plugins_file():
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "Skyrim Special Edition" / "plugins.txt" if local else None


def _loot_restore_real(real_file, real_before):
    """Undo any change to the real game AppData plugins.txt; True if one was made."""
    if real_file is None:
        return False
    exists = real_file.is_file()
    if real_before is None:
        if exists:
            real_file.unlink()
            return True
        return False
    if not exists or real_file.read_bytes() != real_before:
        atomic_replace_bytes(real_file, real_before, durable=True)
        return True
    return False


LOOT_RECEIPT = "modops-loot-receipt.json"
LOOT_RECEIPT_SCHEMA = "modops.loot-receipt.v1"
LOOT_RECEIPT_KEEP = 4  # the first and the final LOOT run of a go each keep an entry
_GAME_ROOT_LOOT_EXTS = frozenset((".exe", ".dll", ".ccc", ".esm", ".esp", ".esl", ".ini", ".bsa"))


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _loot_inputs(ctx):
    """(parts, implicit, names): one digest per input class a pinned LOOT run reads.

    seed = the seeded order and active flags; plugins = every winning plugin's sha256 (stat-keyed
    cache, so an unchanged tree costs no re-read); files = game-root and SKSE DLL/INI identities the
    masterlist conditions test; pins = LOOT, masterlist and prelude hashes."""
    import modops_leveled as lv
    visible, active, implicit, names = _loot_seed(ctx)
    cache_file = ctx.profile_dir / "modops-loot-hashes.json"
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    cache = cache if isinstance(cache, dict) else {}
    before = json.dumps(cache, sort_keys=True)
    rows = [[n, lv._plugin_sha(visible[n.casefold()]["path"], cache)] for n in [*implicit, *names]]
    used = {str(visible[n.casefold()]["path"]) for n in [*implicit, *names]}
    from modops_conflicts import ordered_mods
    folders = [ctx.game / "Data" / "SKSE" / "Plugins"] if ctx.game else []
    folders += [ctx.mo2 / "mods" / m / "SKSE" / "Plugins" for m in ordered_mods(ctx.profile_dir)]
    folders.append(ctx.mo2 / "overwrite" / "SKSE" / "Plugins")
    found = [ctx.game] if ctx.game else []
    identity = []
    for folder in found + folders:
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            ext = path.suffix.lower()
            if folder in found:
                if ext not in _GAME_ROOT_LOOT_EXTS:
                    continue
            elif ext not in (".dll", ".ini"):
                continue
            if ext == ".ini":
                used.add(str(path))
                identity.append([str(path), lv._plugin_sha(path, cache)])
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            identity.append([str(path), info.st_size, info.st_mtime_ns])
    for stale in [k for k in cache if k not in used]:
        del cache[stale]
    if json.dumps(cache, sort_keys=True) != before:
        _modops().write_json(cache_file, cache)
    parts = {"seed": _digest([[n, n.casefold() in active] for n in [*implicit, *names]]),
             "plugins": _digest(rows), "files": _digest(identity),
             "pins": _digest([LOOT_PIN["sha256"], LOOT_MASTERLIST_PIN["sha256"],
                              LOOT_PRELUDE_PIN["sha256"], LOOT_RECEIPT_SCHEMA])}
    return parts, implicit, names


def _loot_receipt_entries(ctx):
    try:
        data = json.loads((ctx.profile_dir / LOOT_RECEIPT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    ok = isinstance(data, dict) and data.get("schema") == LOOT_RECEIPT_SCHEMA and isinstance(data.get("entries"), dict)
    return data["entries"] if ok else {}


def loot_reuse(ctx):
    """(result, state): the stored PASS applied again when every LOOT input is unchanged and the
    stored order still composes to the receipted profile files; else (None, state) and LOOT runs.
    state["reason"] says which input class changed."""
    parts, implicit, names = _loot_inputs(ctx)
    state = {"fingerprint": _digest(parts), "parts": parts, "names": {n.casefold() for n in names}}
    entries = _loot_receipt_entries(ctx)
    entry = entries.get(state["fingerprint"])
    if not isinstance(entry, dict):
        last = next(reversed(entries.values()), None) if entries else None
        old = last.get("parts") if isinstance(last, dict) and isinstance(last.get("parts"), dict) else {}
        state["reason"] = ("changed: " + ", ".join(k for k in parts if parts[k] != old.get(k))
                           if old else "no receipt")
        return None, state
    order = entry.get("order")
    if (not isinstance(order, list) or not isinstance(entry.get("result"), dict)
            or len(order) != len(names) or {str(n).casefold() for n in order} != state["names"]):
        state["reason"] = "receipt order does not fit the plugin set"
        return None, state
    plugins_text, order_text = _loot_order_texts(ctx, implicit, order)
    if (hashlib.sha256(plugins_text.encode("utf-8")).hexdigest() != entry.get("plugins_sha256")
            or hashlib.sha256(order_text.encode("utf-8")).hexdigest() != entry.get("loadorder_sha256")):
        state["reason"] = "profile rows differ from the receipted output"
        return None, state
    _loot_write_order(ctx, plugins_text, order_text)
    return {**entry["result"], "status": "PASS", "reused_receipt": state["fingerprint"]}, state


def loot_remember(ctx, state, result):
    """Store a verified PASS (after success only). A receipt that cannot be written is never fatal."""
    profile = ctx.profile_dir
    try:
        order = [n for _on, n in _loot_plugin_lines(profile / "loadorder.txt") if n.casefold() in state["names"]]
        if len(order) != len(state["names"]):
            return
        entries = _loot_receipt_entries(ctx)
        entries.pop(state["fingerprint"], None)
        entries[state["fingerprint"]] = {
            "parts": state["parts"], "order": order,
            "plugins_sha256": hash_file(profile / "plugins.txt"),
            "loadorder_sha256": hash_file(profile / "loadorder.txt"),
            "result": {k: v for k, v in result.items() if k != "reused_receipt"}}
        keep = dict(list(entries.items())[-LOOT_RECEIPT_KEEP:])
        _modops().write_json(profile / LOOT_RECEIPT, {"schema": LOOT_RECEIPT_SCHEMA, "entries": keep})
    except (OSError, ValueError):
        pass


def loot_sort(ctx, *, exe=None, runner=None, provision=True, order_digest=None,
              clock=None):
    """Run pinned-data LOOT on a plugin-only hardlinked view, outside MO2/USVFS.

    PASS needs completed-sort evidence; the view is always removed afterwards.
    """
    if exe is None:
        if not provision:
            return {"status": "UNAVAILABLE", "reason": "LOOT executable not provisioned"}
        exe = ensure_loot(ctx)
    root = _loot_view_root(ctx)
    real_file = _loot_real_plugins_file()
    real_before = real_file.read_bytes() if real_file is not None and real_file.is_file() else None
    try:
        return _loot_sort_in_view(ctx, exe, runner, order_digest, clock, root,
                                  real_file, real_before)
    finally:
        try:
            _loot_restore_real(real_file, real_before)  # also on LootCleanupError
        except OSError as exc:
            print(f"[loot] real AppData restore failed ({type(exc).__name__}): {real_file}")
        try:
            _loot_remove_view(root)
        except OSError as exc:
            print(f"[loot] view cleanup failed ({type(exc).__name__}): {root}")


def _loot_sort_in_view(ctx, exe, runner, order_digest, clock, root, real_file, real_before):
    view = _loot_build_view(ctx, root)
    # Verification is mandatory even with an injected executable/runner.
    data = ensure_loot_data(ctx, game_path=view["game"], local_path=view["appdata"])
    command = [str(exe), "--loot-data-path=" + str(data),
               "--game-path=" + str(view["game"]),
               "--game", "Skyrim Special Edition", "--auto-sort"]
    digest = order_digest or _loot_order_digest
    order_file = ctx.profile_dir / "loadorder.txt"
    before = digest(order_file)
    hint = ("LOOT cancels auto-sort on any error message "
            "(masterlist, missing master, plugin check, missing required file); "
            "inspect isolated LOOT log")
    meta = {
        "version": LOOT_PIN["tag"], "args": command,
        "timeout_seconds": LOOT_TIMEOUT_SECONDS,
        "view": {"plugins": len(view["names"]) + len(view["implicit"]),
                 "copied_instead_of_linked": view["copied_instead_of_linked"]},
        "masterlist": {"commit": LOOT_MASTERLIST_PIN["commit"],
                       "sha256": LOOT_MASTERLIST_PIN["sha256"]},
        "prelude": {"commit": LOOT_PRELUDE_PIN["commit"],
                    "sha256": LOOT_PRELUDE_PIN["sha256"]},
        "loadorder_sha256_before": before,
        "dirty_plugins": [], "missing_requirements": [],
        "diagnostics_available": False,
    }
    proc, windows, stdout, stderr, failure = None, [], "", "", None
    signal, poll_state = None, {}
    # Never let yesterday's cancellation message trigger a new run.
    atomic_replace_bytes(data / "LOOTDebugLog.txt", b"", make_parents=True, durable=True)
    monotonic = clock or time.monotonic
    require_desktop_lease("loot_launch")
    try:
        proc = (runner or subprocess.Popen)(
            command, cwd=view["root"], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, creationflags=NO_WINDOW)
        deadline = monotonic() + LOOT_TIMEOUT_SECONDS
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0:
                windows = _loot_windows(proc.pid)
                _loot_cleanup_owned(proc)
                failure = f"LOOT TimeoutExpired after {LOOT_TIMEOUT_SECONDS}s; {hint}"
                break
            try:
                stdout, stderr = proc.communicate(timeout=min(LOOT_POLL_SECONDS, remaining))
                break
            except subprocess.TimeoutExpired:
                windows = _loot_windows(proc.pid)
                signal = _loot_stop_signal(data, windows, poll_state)
                if signal:
                    # This branch cannot return PASS even if the load order changed.
                    _loot_cleanup_owned(proc)
                    failure = f"LOOT stopped early ({signal['source']}): {signal['message']}; {hint}"
                    break
    except (OSError, subprocess.SubprocessError) as exc:
        windows = _loot_windows(proc.pid) if proc is not None else []
        _loot_cleanup_owned(proc)
        failure = f"LOOT failed: {type(exc).__name__}; {hint}"

    evidence = _loot_log_evidence(data)
    if signal is None:
        signal = _loot_stop_signal(data, windows)
    if signal and not failure:
        failure = f"LOOT auto-sort completion cancelled/blocked ({signal['source']}): {signal['message']}"
    result = {**meta, **evidence, "windows": windows,
              "stdout_tail": (stdout or "")[-1000:],
              "stderr_tail": (stderr or "")[-1000:]}
    if signal:
        result["stop_signal"] = signal
    # The real game AppData must stay untouched; undo any write that leaked out.
    if _loot_restore_real(real_file, real_before):
        result["real_appdata_plugins_restored"] = True
        failure = failure or "LOOT wrote the real AppData plugins.txt (restored); local_path not honoured"
    if failure:
        return {**result, "status": "FALLBACK", "reason": failure}
    if proc.returncode != 0:
        return {**result, "status": "FALLBACK",
                "reason": f"LOOT exited {proc.returncode}; {hint}"}
    out_file = view["appdata"] / "plugins.txt"
    if not out_file.is_file() or out_file.read_bytes() == view["seed"]:
        # libloadorder writes LF/cp1252, the seed is CRLF: identical bytes mean no LOOT write.
        return {**result, "status": "FALLBACK", "reason_code": "UNCHANGED_UNVERIFIED",
                "reason": "LOOT exited 0: load order unchanged (view plugins.txt unchanged or missing); "
                          "LOOT completion unverified"}
    try:
        applied = _loot_apply_order(ctx, view)
    except (ValueError, OSError) as exc:
        return {**result, "status": "FALLBACK", "reason": str(exc)}
    if not applied:
        return {**result, "status": "FALLBACK", "reason_code": "UNCHANGED_UNVERIFIED",
                "reason": "LOOT exited 0: load order unchanged (profile left as it was); "
                          "LOOT completion unverified"}
    after = digest(order_file)
    result["loadorder_sha256_after"] = after
    # A legitimate no-change sort needs a marker observed in a later live run.
    # The marker set stays empty until that exact LOOT version's text is verified.
    markers = [m for m in LOOT_SORT_COMPLETE_MARKERS
               if any(m in line for line in evidence["log_tail"])]
    if before is not None and after is not None and before != after:
        result["completion_evidence"] = "loadorder_sha256_changed"
    elif markers:
        result["completion_evidence"] = "verified_loot_debug_marker"
    else:
        return {**result, "status": "FALLBACK",
                "reason_code": "UNCHANGED_UNVERIFIED",
                "reason": "LOOT exited 0: load order unchanged (or missing); "
                          "LOOT completion unverified without a confirmed sort marker"}
    return {**result, "status": "PASS"}


class GrassSafetyError(OSError):
    """A grass backup or publication rollback failed; manual recovery may be needed."""


def _grass_config(ctx):
    """Only the qualified external CLI contract; no downloaded source is imported."""
    config = _modops().load_json(ctx.catalogue).get("grass_generator", {})
    if config.get("backend") != "fasterngio" or config.get("version") != "1.6":
        raise ValueError("grass_generator requires the pinned FasterNGIO 1.6 contract")
    for key in ("sha256", "exe_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", config.get(key, "")):
            raise ValueError(f"grass_generator requires {key}")
    if (config.get("url") !=
            "https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip"):
        raise ValueError("grass_generator requires the qualified GitHub release URL")
    if (config.get("output_mod") != "Grass Cache" or config.get("reject") != "cpu"
            or config.get("placement") != "vanilla" or config.get("empty_cells") != "write"
            or config.get("seasons") not in ("auto", "on", "off")):
        raise ValueError("grass_generator requires Grass Cache, CPU, vanilla and explicit empty/season policy")
    worlds = config.get("worlds")
    if not isinstance(worlds, list) or not worlds or (worlds != ["all"] and (
            any(not isinstance(w, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,8}", w) for w in worlds)
            or len({int(w, 16) for w in worlds}) != len(worlds))):
        raise ValueError("grass_generator worlds must be ['all'] or unique hex FormIDs")
    return config


def _grass_roots(ctx, *, replacement=None):
    from modops_conflicts import ordered_mods
    roots = [("<game>", ctx.game / "Data")]
    roots.extend((name, ctx.mo2 / "mods" / name) for name in ordered_mods(ctx.profile_dir)
                 if replacement is None or name.casefold() != "grass cache")
    if replacement is not None:
        roots.append(("Grass Cache", replacement))
    roots.append(("<overwrite>", ctx.mo2 / "overwrite"))
    return roots


# Content hashing is limited to small files (INIs, small plugins and meshes); larger
# winners are identified by provider path, size and mtime_ns. Ordinary play touches
# none of the inputs below, so it never invalidates a cache.
GRASS_HASH_MAX = 64 * 1024
# Outputs go regenerates with identical bytes and a new mtime: content, not mtime, is their identity.
GRASS_ALWAYS_HASH = ("pgpatcher output", "easynpc output", "modops - conflict patch",
                     "modops - cht fill", "modops - face forward")
_GRASS_HASH_CACHE = {}  # path -> (stamp, sha256); one entry per path, bounds the rehash of large outputs
GRASS_CONSUMER = ("GrassConfig", "Use-grass-cache")
# Consumer-side switches the cache does not depend on: never fingerprint inputs, so applying the
# policy below cannot invalidate the cache it was applied for.
GRASS_POLICY_KEYS = (("GrassConfig", "Use-grass-cache", "true"),
                     ("GrassConfig", "Extend-grass-distance", "true"),
                     ("GrassConfig", "Only-load-from-cache", "true"))
GRASS_FADE = "12000"
GRASS_CONSUMER_EDIT = "[GrassConfig] Use-grass-cache = true in SKSE/Plugins/GrassControl.ini"
_GRASS_CONFIG_REL = "skse/plugins/grasscontrol.ini"
_GRASS_SKSE_FILES = {_GRASS_CONFIG_REL, "skse/plugins/po3_seasonsofskyrim.ini",
                     "skse/plugins/po3_seasonsofskyrim.dll", "skse/plugins/po3_tweaks.dll",
                     "skse/plugins/ngio-ng.dll"}


def _grass_ini_values(text):
    """(section, key) -> value, casefolded identities, last duplicate wins.

    Keys may contain hyphens (NGIO). A value ends at whitespace plus ; or #, so
    `;`-separated form lists stay intact.
    """
    result, section = {}, ""
    for line in text.splitlines():
        header = re.match(r"^\s*\[([^]]+)\]", line)
        if header:
            section = header.group(1).strip().casefold()
            continue
        match = re.match(r"^\s*([^=;#\[\s][^=;#\[]*?)\s*=\s*(.*)$", line)
        if match:
            value = re.split(r"\s+[;#]", match.group(2), maxsplit=1)[0].strip()
            result[(section, match.group(1).strip().casefold())] = value
    return result


def _grass_set_flag(text, section, key, value):
    """Upsert one INI key in place (hyphenated names, comments and line endings kept)."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    found, current, last_in_section, section_start = False, "", None, None
    for index, line in enumerate(lines):
        header = re.match(r"^\s*\[([^]]+)\]", line)
        if header:
            current = header.group(1).strip().casefold()
            if current == section.casefold() and section_start is None:
                section_start = index
            continue
        if current != section.casefold():
            continue
        if line.strip():
            last_in_section = index
        match = re.match(r"^([ \t]*)([^=;#\[\s][^=;#\[]*?)([ \t]*=[ \t]*)(.*?)(\r?\n)?$", line)
        if match and match.group(2).strip().casefold() == key.casefold():
            comment = re.search(r"(\s+[;#].*)$", match.group(4))
            lines[index] = (f"{match.group(1)}{match.group(2)}{match.group(3)}{value}"
                            f"{comment.group(1) if comment else ''}{match.group(5) or newline}")
            found = True
    if found:
        return "".join(lines)
    if section_start is None:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        lines += [f"[{section}]{newline}", f"{key} = {value}{newline}"]
    else:
        at = (last_in_section if last_in_section is not None else section_start)
        if not lines[at].endswith(("\n", "\r")):
            lines[at] += newline
        lines.insert(at + 1, f"{key} = {value}{newline}")
    return "".join(lines)


def _grass_winner(ctx, relative):
    """Virtual winner: Overwrite, enabled mods high-first, then the game's Data."""
    path = _find_config(ctx, relative)
    if path is None and ctx.game is not None and (ctx.game / "Data" / relative).is_file():
        path = ctx.game / "Data" / relative
    return path


def _grass_consumer(ctx):
    """Effective NGIO consumer switch. NGIO installs its hooks only when it is true."""
    section, key = GRASS_CONSUMER
    path = _grass_winner(ctx, "SKSE/Plugins/GrassControl.ini")
    value = None
    if path is not None:
        value = _grass_ini_values(_tune_text(path)[0]).get((section.casefold(), key.casefold()))
    return {"file": str(path) if path else None,
            "target": str(path or ctx.mo2 / "overwrite" / "SKSE" / "Plugins" / "GrassControl.ini"),
            "key": GRASS_CONSUMER_EDIT, "value": value,
            "enabled": value is not None and value.casefold() in ("true", "1", "yes", "on")}


def _grass_enable_consumer(ctx, consumer):
    """Set Use-grass-cache=true in the winning file through a snapshot-backed atomic write.

    Returns (path, original bytes or None) for rollback. A winner that lives in the
    game's own Data is never edited; Overwrite would shadow all of its other keys.
    """
    path = Path(consumer["target"])
    if ctx.game is not None and path.resolve().is_relative_to((ctx.game / "Data").resolve()):
        raise ValueError(f"NGIO cache loading is off; edit by hand ({GRASS_CONSUMER_EDIT}): {path}")
    text, encoding, bom = _tune_text(path)
    content = bom + _grass_set_flag(text, *GRASS_CONSUMER, "true").encode(encoding)
    original = path.read_bytes() if path.is_file() else None
    _tune_snapshot(ctx, [path], None)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_replace_bytes(path, content)
    return path, original


GRASS_FADE_KEYS = (("SkyrimPrefs.ini", "Grass", "fGrassStartFadeDistance"),
                   ("SkyrimPrefs.ini", "Grass", "fGrassMaxStartFadeDistance"),  # Prefs is read after Skyrim.ini
                   ("Skyrim.ini", "Grass", "fGrassMaxStartFadeDistance"))


def _grass_apply_fade(ctx, value):
    """Write the grass fade distance into the profile INIs; returns the files changed."""
    changed = []
    for name, section, key in GRASS_FADE_KEYS:
        path = ctx.profile_dir / name
        source = path if path.is_file() else ctx.ini / name
        text, encoding, bom = _tune_text(source)
        if _tune_values(text).get((section.casefold(), key.casefold())) == [value]:
            continue
        _tune_snapshot(ctx, [path], None)
        atomic_replace_bytes(path, bom + _section_values(text, {(section, key): value}).encode(encoding))
        changed.append(name)
    return changed


def grass_apply_policy(ctx, status):
    """D3: consume the NGIO cache only when it is current; never raises.

    `status` is a grass_precache report. A current cache (receipt fingerprint and zero-missing-cell
    completeness already proven by grass_precache) sets Use-grass-cache, Extend-grass-distance and
    Only-load-from-cache to true. Anything else forces Only-load-from-cache=false and leaves
    Use-grass-cache and Extend-grass-distance as they are. The grass fade is 12000 only with a ready
    cache, else 7000. bAllowLoadGrass is never touched."""
    ready = (status or {}).get("status") in ("PASS", "ALREADY_DONE", "PREGENERATED",
                                             "NEEDS_CONSUMER_CONFIG")
    wanted = (list(GRASS_POLICY_KEYS) if ready
              else [("GrassConfig", "Only-load-from-cache", "false")])
    try:
        path = Path(_grass_consumer(ctx)["target"])
        if ctx.game is not None and path.resolve().is_relative_to((ctx.game / "Data").resolve()):
            return {"applied": False, "reason": "GrassControl.ini lives in game Data"}
        text, encoding, bom = _tune_text(path)
        have = _grass_ini_values(text)
        fade = _grass_apply_fade(ctx, GRASS_FADE if ready else "7000")
        todo = [(sec, key, val) for sec, key, val in wanted
                if (have.get((sec.casefold(), key.casefold())) or "").casefold() != val]
        if not todo:
            return {"applied": True, "ready": ready, "changed": [], "fade": fade}
        for sec, key, val in todo:
            text = _grass_set_flag(text, sec, key, val)
        _tune_snapshot(ctx, [path], None)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_replace_bytes(path, bom + text.encode(encoding))
        return {"applied": True, "ready": ready, "changed": [key for _, key, _ in todo], "fade": fade}
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        return {"applied": False, "reason": f"{type(exc).__name__}: {exc}"[:200]}


def _grass_restore_consumer(path, original):
    if original is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(original)


def _grass_consumer_gate(ctx, execute, report):
    """A current cache is not PASS while NGIO would not load it.

    Status calls never write. `grass --execute` sets the key through the snapshot-backed
    writer; `go` only reports it, so it must treat this status like NEEDS_PRECACHE.
    """
    consumer = _grass_consumer(ctx)
    if not consumer["enabled"]:
        if not execute:
            return {"status": "NEEDS_CONSUMER_CONFIG", "cache_status": report["status"],
                    "receipt": report["receipt"], "cgid_count": report["cgid_count"],
                    "consumer_config": consumer, "runtime_evidence": "UNVERIFIED",
                    "note": f"NGIO ignores the cache until {GRASS_CONSUMER_EDIT}; "
                            "run grass --execute to set it"}
        _grass_idle(ctx)
        _grass_enable_consumer(ctx, consumer)
        consumer = _grass_consumer(ctx)
        if not consumer["enabled"]:
            raise ValueError(f"could not enable NGIO cache loading ({GRASS_CONSUMER_EDIT})")
    report["consumer_config"] = consumer
    return report


def _grass_walk(root):
    """Relevant (Data-relative, casefolded) files only; never enter textures, sound, ..."""
    for folder, dirs, files in os.walk(root, followlinks=False):
        here = tuple(p.casefold() for p in Path(folder).relative_to(root).parts)
        if not here:
            keep = {"meshes", "seasons", "skse"}
        elif here == ("skse",):
            keep = {"plugins"}
        elif here[0] in ("meshes", "seasons"):
            keep = None
        else:
            keep = set()
        dirs[:] = [d for d in dirs if keep is None or d.casefold() in keep]
        for name in dirs:
            path = Path(folder) / name
            if path.is_symlink() or path.is_junction():
                raise ValueError(f"linked grass input directory is not supported: {path}")
        for name in files:
            path = Path(folder) / name
            parts = here + (name.casefold(),)
            relative, suffix = "/".join(parts), path.suffix.casefold()
            if len(parts) == 1:
                wanted = suffix in (".esp", ".esm", ".esl", ".bsa", ".ini")
            elif parts[0] == "meshes":
                wanted = suffix == ".nif"
            elif parts[0] == "seasons":
                wanted = suffix == ".ini"
            else:
                wanted = relative in _GRASS_SKSE_FILES or relative.endswith("_ngio.ini")
            if wanted:
                yield relative, path


def _grass_text_sha256(path: Path, *, strip_comments: bool = False, ini: bool = False, drop=()):
    """Hash raw bytes of a profile/INI text file after normalizing line endings (and optional comments).

    MO2 normalizes plugins.txt/loadorder.txt/modlist.txt to CRLF and may rewrite
    header comments when launching a child process via `ModOrganizer.exe run`.
    drop: casefolded plugin names ignored in the strip_comments form (MO2 rewrites plugins.txt
    without the implicit base masters and Skyrim.ccc creations; run 29 saw that as a change).
    """
    if not path.is_file():
        return None
    raw = path.read_bytes()
    if ini:  # MO2's `run` rewrites INI formatting; identity is the parsed [Grass] values and uGridsToLoad
        text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", "replace")
        fades = {key.casefold() for _, _, key in GRASS_FADE_KEYS}  # grass_apply_policy rewrites these after the pass
        values = sorted([list(k), v] for k, v in _grass_ini_values(text).items()
                        if (k[0] == "grass" and k[1] not in fades) or k == ("general", "ugridstoload"))
        if not values:  # a file MO2 just created (SkyrimCustom.ini) equals an absent one
            return None
        return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raw = raw.replace(b"\r\x00\n\x00", b"\n\x00").replace(b"\x00\r\x00\n", b"\x00\n")
        return hashlib.sha256(raw).hexdigest()
    raw = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if strip_comments:
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        # only active "*" rows are inputs; MO2 rewrites case and drops unstarred or missing rows
        lines = [line.strip().decode("utf-8", "replace").casefold().encode() for line in raw.split(b"\n")
                 if line.strip().startswith(b"*")
                 and line.strip().lstrip(b"*").decode("utf-8", "replace").casefold() not in drop]
        raw = b"\n".join(lines) + (b"\n" if lines else b"")
    return hashlib.sha256(raw).hexdigest()


def _grass_modlist_rows(path: Path):
    """Enabled "+" modlist rows (raw bytes, in order) excluding Grass Cache; None when absent.

    Disabled "-" rows are not inputs (files and the enabled mod list are fingerprinted
    separately) and other stages toggle them, e.g. DynDOLOD Output, so they never count.
    "*" rows (DLC, Creation Club, Unmanaged) are MO2's view of the game Data folder, which `run`
    rewrites on exit; the Data folder itself and Skyrim.ccc are inputs, so the rows are not.
    """
    if not path.is_file():
        return None
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    rows = [line.strip() for line in raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")]
    return [r for r in rows if r[:1] == b"+" and r[1:].strip().lower() != b"grass cache"]


def _grass_modlist_diff(before, after):
    """Short added/removed row summary for the "inputs changed" error."""
    old, new = set(before or ()), set(after or ())
    parts = [sign + row.decode("utf-8", "replace") for sign, rows in
             (("added ", [r for r in (after or ()) if r not in old]), ("removed ", [r for r in (before or ()) if r not in new]))
             for row in rows[:5]]
    return "; modlist rows " + ", ".join(f"[{p}]" for p in parts) if parts else ""


def _grass_inputs(ctx, config):
    """Cheap identity of the files FasterNGIO reads, resolved to VFS winners.

    Plugins, BSAs, meshes (.nif), the plugin INIs, NGIO/Seasons configuration and the
    two Seasons/tweaks DLLs, plus load order and the game INIs. Textures, LOD, unrelated
    INIs (MCM settings, shader cache) and SkyrimPrefs.ini are not inputs. Files up to
    GRASS_HASH_MAX are content-hashed; larger ones record provider, size and mtime_ns (content-hashed when go regenerates them).
    Whole BSAs invalidate even when a changed member is shadowed. Output caches are
    never inputs. GrassControl.ini contributes its parsed values except the consumer
    switch, which the cache does not depend on.
    """
    from modops_conflicts import ordered_mods
    if ctx.game is None or not (ctx.game / "Data").is_dir():
        raise ValueError("grass precache requires game Data")
    for name in ("modlist.txt", "plugins.txt"):
        if not (ctx.profile_dir / name).is_file():
            raise ValueError(f"grass precache requires profile {name}")
    visible = {}
    for owner, root in _grass_roots(ctx):
        if owner.casefold() == "grass cache":
            continue
        if not root.is_dir():
            if not owner.startswith("<"):
                raise ValueError(f"enabled grass input mod is missing: {owner}")
            continue
        for relative, path in _grass_walk(root):
            if path.is_symlink():
                raise ValueError(f"linked grass input file is not supported: {path}")
            visible[relative] = (owner, path)
    plugins = {k.rsplit(".", 1)[0] for k in visible
               if "/" not in k and k.endswith((".esp", ".esm", ".esl"))}
    files = {}
    for relative, (owner, path) in sorted(visible.items()):
        if "/" not in relative and relative.endswith(".ini") and not (
                relative[:-4] in plugins or relative.endswith("_ngio.ini")):
            continue
        if relative == _GRASS_CONFIG_REL:
            consumer_keys = {(sec.casefold(), key.casefold()) for sec, key, _ in GRASS_POLICY_KEYS}
            settings = sorted([list(k), v] for k, v in _grass_ini_values(_tune_text(path)[0]).items()
                              if k not in consumer_keys)
            if settings:
                files[relative] = {"provider": owner.casefold(), "settings": settings}
            continue
        stat = path.stat()
        row = {"provider": owner.casefold(), "size": stat.st_size}
        # go regenerates PGPatcher meshes with identical bytes and a new mtime: identity is content
        if stat.st_size <= GRASS_HASH_MAX:
            row["sha256"] = _modops().sha256(path)
        elif owner.casefold() in GRASS_ALWAYS_HASH:
            stamp = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_dev)
            cached = _GRASS_HASH_CACHE.get(str(path))
            if cached is None or cached[0] != stamp:
                cached = _GRASS_HASH_CACHE[str(path)] = (stamp, _modops().sha256(path))
            row["sha256"] = cached[1]
        else:
            row["mtime_ns"] = stat.st_mtime_ns
        files[relative] = row
    settings = ctx.profile_dir / "settings.ini"
    text = settings.read_text(encoding="utf-8-sig") if settings.is_file() else ""
    local = bool(re.search(r"(?im)^\s*LocalSettings\s*=\s*(true|1)\s*$", text))
    ini_dir = ctx.profile_dir if local else ctx.ini
    profiles = {}
    implicit = {name.casefold() for name in _modops().implicit_game_plugins(ctx)}
    for label, root, names, strip_comments in (
            ("profile", ctx.profile_dir, ("plugins.txt",), True),
            ("ini", ini_dir, ("Skyrim.ini", "SkyrimCustom.ini"), False),
            ("game", ctx.game, ("Skyrim.ccc", "Skyrim.ini"), False)):
        for name in names:
            profiles[label + "/" + name] = _grass_text_sha256(
                root / name, strip_comments=strip_comments, ini=name.endswith(".ini"),
                drop=implicit if name == "plugins.txt" else ())
    data = {"schema": "modops.grass-inputs.v2", "profile": ctx.profile,
            "hash_max": GRASS_HASH_MAX,
            "game": str(ctx.game.resolve()), "ini_dir": str(ini_dir.resolve()),
            "mods": [m.casefold() for m in ordered_mods(ctx.profile_dir) if m.casefold() != "grass cache"],
            "files": files, "profile_files": profiles, "generator": config}
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return fingerprint, data, ini_dir


def _grass_files(root):
    files = {}
    if not root.is_dir():
        return files
    for path in root.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"linked grass cache is not supported: {path}")
        if not path.is_file() or path.suffix.casefold() != ".cgid":
            continue
        name = path.relative_to(root).as_posix().casefold()
        if "/" in name or name in files:
            raise ValueError("grass cache must have unique flat filenames")
        with path.open("rb") as stream:
            header = stream.read(4)
        size = path.stat().st_size
        if len(header) != 4 or ((header == b"\0" * 4) != (size == 4)):
            raise ValueError(f"truncated or invalid empty grass cache: {name}")
        files[name] = {"sha256": _modops().sha256(path), "size": size}
    return files


def _grass_completion(folder, log, config):
    """Check the pinned CLI's drained-write summary against every world/season.

    Interface references (not a source port): panthuncia/FasterNGIO
    5a1bff6ad3e44b5b9c4b5acdd0663ae20860ca40, apps/FasterNGIO/Generate.cpp
    and src/Grass/CellCache.cpp. The external program remains GPL-3.0.
    """
    worlds = {}
    selected = None
    current = None
    final = None
    for line in log.splitlines():
        match = re.search(r"\b(\d+) worldspace\(s\) with LAND records", line)
        if match:
            selected = int(match[1])
        match = re.search(r"\bworld (.+?) \(([0-9A-Fa-f]{8})\): (\d+) cell\(s\) -> ", line)
        if match:
            key = match[1].casefold()
            if key in worlds:
                raise ValueError("duplicate grass world completion")
            current = {"editor_id": match[1], "formid": int(match[2], 16),
                       "cells": int(match[3]), "passes": [], "pass_count": 0}
            worlds[key] = current
        match = re.search(r"seasons: pass (\d+) of (\d+): (.+?)(?: \(|$)", line)
        if match:
            if current is None or int(match[1]) != len(current["passes"]) + 1:
                raise ValueError("incomplete grass season pass list")
            if current["pass_count"] not in (0, int(match[2])):
                raise ValueError("inconsistent grass season pass count")
            current["pass_count"] = int(match[2])
            current["passes"].append(match[3].split(", "))
        match = re.search(r"(?:all (\d+) worldspace\(s\): )?wrote (\d+) file\(s\), skipped (\d+), empty (\d+), failed (\d+),", line)
        if match:
            if final is not None:
                raise ValueError("duplicate grass final summary")
            final = tuple(int(x or 1) for x in match.groups())
    if not worlds or final is None:
        raise ValueError("grass output lacks world/completion evidence")
    if final[0] != len(worlds) or final[2] or final[4]:
        raise ValueError("grass run skipped or failed files/worlds")
    if config["worlds"] == ["all"]:
        if selected != len(worlds):
            raise ValueError("grass run did not complete all selected worlds")
    elif {w["formid"] for w in worlds.values()} != {int(w, 16) for w in config["worlds"]}:
        raise ValueError("grass run did not complete the requested worlds")
    outputs = _grass_files(folder)
    cells = defaultdict(set)
    for name in outputs:
        match = re.fullmatch(r"(.+)x(-?\d+)y(-?\d+)(?:\.(win|spr|sum|aut))?\.cgid", name)
        if not match or match[1] not in worlds:
            raise ValueError(f"unexpected grass cache filename: {name}")
        key = (match[1], match[4] or "plain")
        coord = (int(match[2]), int(match[3]))
        if coord in cells[key]:
            raise ValueError("duplicate grass cell coordinates")
        cells[key].add(coord)
    expected = 0
    for key, world in worlds.items():
        passes = world.pop("passes")
        if len(passes) != world.pop("pass_count"):
            raise ValueError("missing grass season pass")
        seasons = [s.casefold() for p in passes for s in p] if passes else ["plain"]
        if ("plain" not in seasons or len(seasons) != len(set(seasons))
                or set(seasons) - {"plain", "win", "spr", "sum", "aut"}
                or (config["seasons"] == "off" and seasons != ["plain"])):
            raise ValueError("invalid grass season coverage")
        world["seasons"] = seasons
        base = cells.get((key, "plain"), set())
        if len(base) != world["cells"]:
            raise ValueError(f"incomplete grass cell coverage: {world['editor_id']}")
        for season in seasons:
            if cells.get((key, season), set()) != base:
                raise ValueError(f"incomplete grass season coverage: {world['editor_id']} {season}")
        if {s for w, s in cells if w == key} - set(seasons):
            raise ValueError("unexpected grass season files")
        expected += world["cells"] * len(seasons)
    if len(outputs) != expected or final[1] != expected:
        raise ValueError("grass file count disagrees with world/season coverage")
    return {"worlds": worlds, "files": outputs, "empty_cells": "write",
            "coverage_source": "pinned generator world/cell and season-pass log"}


def _grass_visible(ctx, replacement=None):
    visible = {}
    for _, root in _grass_roots(ctx, replacement=replacement):
        visible.update(_grass_files(root / "Grass"))
    return visible


def _grass_tool(ctx, config, destination):
    archive = ctx.tools / "downloads" / "FasterNGIO-Windows-1.6.zip"
    _modops().download_verified(config["url"], archive, config["sha256"])
    # Fresh extraction also verifies dependent DLLs through the archive pin.
    _modops().extract(archive, destination)
    exe = destination / "FasterNGIO.exe"
    _modops().check_hash(exe, config["exe_sha256"])
    return exe


def _grass_idle(ctx):
    from modops_worldqa import mo2_running
    if mo2_running() or _modops().skyrim_running():
        raise ValueError("close MO2 and Skyrim before offline grass generation/publication")


# MO2 2.5.2 `run` relays neither the child's stdout nor its exit code, and a console
# program started from the GUI ModOrganizer.exe keeps its output on its own console.
# This shim runs under MO2 (so usvfs applies to its child), sends the program's
# output to a file and writes the exit code last. A missing exit file is a failure.
_GRASS_SHIM = '''import subprocess
import sys
log, status, program = sys.argv[1:4]
try:
    with open(log, "wb") as out:
        code = subprocess.run([program] + sys.argv[4:], stdin=subprocess.DEVNULL,
                              stdout=out, stderr=subprocess.STDOUT).returncode
except OSError as error:
    with open(log, "ab") as out:
        out.write(("shim could not start the program: %s\\n" % error).encode("utf-8", "replace"))
    code = 127
with open(status, "w") as out:
    out.write(str(code))
'''


def _windows_process_parents():
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for name in ("Process32FirstW", "Process32NextW"):
        method = getattr(kernel, name)
        method.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
        method.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    parents = {}
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        ctypes.set_last_error(0)
        found = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            found = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(snapshot)

    return parents


def _windows_process_api():
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateProcess.restype = wintypes.BOOL
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.GetProcessTimes.restype = wintypes.BOOL
    kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    return kernel


def _process_lifetime(kernel, handle):
    from ctypes import wintypes

    times = [wintypes.FILETIME() for _ in range(4)]
    if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
        raise ctypes.WinError(ctypes.get_last_error())
    return tuple((stamp.dwHighDateTime << 32) | stamp.dwLowDateTime for stamp in times[:2])


def _process_start_time(kernel, handle):
    return _process_lifetime(kernel, handle)[0]


def _process_image_path(kernel, handle):
    from ctypes import wintypes

    name = ctypes.create_unicode_buffer(32768)
    size = wintypes.DWORD(len(name))
    if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(name.value).resolve()


class ManagedSkyrimProcess:
    """Bind cleanup to a Skyrim process object descended from the actual MO2 Popen."""

    def __init__(self, mo2, game_dir):
        self.mo2 = mo2  # Popen keeps the original MO2 process handle alive.
        self._game = (Path(game_dir) / "SkyrimSE.exe").resolve()
        self.pid = None
        self._handle = None
        self._kernel = _windows_process_api()
        self._descendants = {}
        self._lock = threading.Lock()
        self._watch_stop = threading.Event()
        self._watcher = threading.Thread(target=self._watch_lineage, daemon=True)
        self._watcher.start()

    def _watch_lineage(self):
        # SKSE can exit before the caller's first Skyrim PID enumeration.
        # Keep verified intermediary handles from the launch onward.
        while not self._watch_stop.is_set():
            try:
                with self._lock:
                    if self._watch_stop.is_set():
                        return
                    self._capture_lineage()
            except OSError:
                pass  # A failed snapshot proves nothing. The next one may succeed.
            self._watch_stop.wait(0.025)

    def _capture_lineage(self):
        children = defaultdict(list)
        for pid, parent in _windows_process_parents().items():
            if pid != self.mo2.pid and pid not in self._descendants:
                children[parent].append(pid)
        pending = [(self.mo2.pid, int(self.mo2._handle)), *self._descendants.items()]
        while pending:
            parent, parent_handle = pending.pop()
            for pid in children.get(parent, ()):
                handle = self._kernel.OpenProcess(0x101000, False, pid)
                if not handle:
                    continue
                try:
                    # Refresh the parent relationship after opening the exact object.
                    if _windows_process_parents().get(pid) != parent:
                        continue
                    child_time = _process_start_time(self._kernel, handle)
                    parent_state = self._kernel.WaitForSingleObject(parent_handle, 0)
                    if parent_state not in (0, 0x102):
                        continue
                    parent_time, parent_exit = _process_lifetime(self._kernel, parent_handle)
                    # The exit FILETIME is defined only after the parent signals.
                    if parent_time < child_time and (parent_state == 0x102 or child_time <= parent_exit):
                        self._descendants[pid] = handle
                        pending.append((pid, handle))
                        handle = None
                except OSError:
                    continue
                finally:
                    if handle is not None:
                        self._kernel.CloseHandle(handle)

    def observe(self, pids):
        if not pids:
            return
        with self._lock:
            if self._watch_stop.is_set():
                return
            if not pids <= self._descendants.keys():
                self._capture_lineage()
            for pid in sorted(pids & self._descendants.keys()):
                # Upgrade rights only after proving lineage, and confirm the
                # termination handle refers to the observed Skyrim generation.
                handle = self._kernel.OpenProcess(0x101001, False, pid)
                if not handle:
                    continue
                try:
                    if (_process_start_time(self._kernel, handle) ==
                            _process_start_time(self._kernel, self._descendants[pid])
                            and _process_image_path(self._kernel, handle) == self._game
                            and self._kernel.WaitForSingleObject(handle, 0) == 0x102):
                        self.pid, self._handle = pid, handle
                        handle = None
                        self._watch_stop.set()
                        return
                except OSError:
                    continue
                finally:
                    if handle is not None:
                        self._kernel.CloseHandle(handle)

    def launch_identities(self):
        """Report the exact process objects this launch knows for recovery."""
        return {
            "mo2": {"pid": self.mo2.pid,
                    "start_filetime": _process_start_time(self._kernel, int(self.mo2._handle))},
            "game": ({"pid": self.pid, "start_filetime": _process_start_time(self._kernel, self._handle)}
                     if self._handle is not None else None),
        }

    def diagnostic_identity(self, pids):
        if self._handle is None or pids != {self.pid} or self._kernel.WaitForSingleObject(self._handle, 0) != 0x102:
            raise SkyrimOwnershipError("Owned Skyrim process no longer uniquely available for diagnostics")
        return self.pid, _process_start_time(self._kernel, self._handle)

    def stop(self):
        if self._handle is None:
            return
        state = self._kernel.WaitForSingleObject(self._handle, 0)
        if state == 0x102:
            if (not self._kernel.TerminateProcess(self._handle, 1)
                    and self._kernel.WaitForSingleObject(self._handle, 0) != 0):
                raise ctypes.WinError(ctypes.get_last_error())
        if self._kernel.WaitForSingleObject(self._handle, 10000) != 0:
            raise OSError("Owned Skyrim process did not exit")

    def close(self):
        self._watch_stop.set()
        self._watcher.join()
        with self._lock:
            for handle in self._descendants.values():
                self._kernel.CloseHandle(handle)
            self._descendants.clear()
            if self._handle is not None:
                self._kernel.CloseHandle(self._handle)
                self._handle = None


def _grass_windows_descendant_handles(root_pid):
    """Pin waitable descendant handles before taskkill can reap the MO2 shim."""
    kernel = _windows_process_api()
    parents = _windows_process_parents()
    owned = {root_pid}
    for _ in range(len(parents)):
        expanded = owned | {pid for pid, parent in parents.items() if parent in owned}
        if expanded == owned:
            break
        owned = expanded
    handles = []
    try:
        for pid in sorted(owned - {root_pid}):
            handle = kernel.OpenProcess(0x00100001, False, pid)  # SYNCHRONIZE | TERMINATE
            if handle:
                handles.append(handle)
            elif ctypes.get_last_error() != 87:  # ERROR_INVALID_PARAMETER: already exited
                raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        for handle in handles:
            kernel.CloseHandle(handle)
        raise
    return kernel, handles


def _grass_stop_windows_tree(proc):
    """Return only after the owned generator and every captured child have exited.

    taskkill /T /F alone is asynchronous; waiting for proc only can leave a
    descendant holding fasterngio.log when the run directory is removed.
    """
    try:
        kernel, children = _grass_windows_descendant_handles(proc.pid)
    except BaseException:
        # Best-effort shutdown, but do not hide the inability to verify it.
        if proc.poll() is None:
            terminate_tree(proc.pid, runner=subprocess.run, timeout=20)
            proc.communicate(timeout=30)
        raise
    try:
        if proc.poll() is None:
            try:
                terminate_tree(proc.pid, runner=subprocess.run, timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                pass  # Fall back to terminating the already-pinned children.
        for child in children:
            result = kernel.WaitForSingleObject(child, 0)
            if result == 0x102:  # WAIT_TIMEOUT
                if not kernel.TerminateProcess(child, 1):
                    error = ctypes.get_last_error()  # capture before another Win32 call clobbers it
                    if error != 5:  # ERROR_ACCESS_DENIED: taskkill already terminating the child
                        raise ctypes.WinError(error)
                    # The bounded final wait below must still confirm the child exited.
            elif result != 0:  # WAIT_OBJECT_0
                raise RuntimeError("cannot inspect timed-out grass generator descendant")
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=30)  # also drain/close our stdout pipe
        deadline = time.monotonic() + 30
        for child in children:
            remaining = max(0, int((deadline - time.monotonic()) * 1000))
            if kernel.WaitForSingleObject(child, remaining) != 0:
                raise RuntimeError("timed-out grass generator descendant did not exit")
    finally:
        for child in children:
            kernel.CloseHandle(child)


def _grass_run(ctx, exe, arguments, timeout_seconds, run):
    """Run the generator through MO2; MO2 rewrites profile files on `run`, so restore them after."""
    import contextlib
    from modops_worldqa import ProfileFile, RestoreFailed
    try:
        with contextlib.ExitStack() as stack:
            for name in ("modlist.txt", "plugins.txt", "loadorder.txt",
                         "Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini"):
                stack.enter_context(ProfileFile(ctx.profile_dir / name))
            return _grass_run_mo2(ctx, exe, arguments, timeout_seconds, run)
    except RestoreFailed as exc:  # the profile is in an unknown state: callers must not downgrade this to SKIPPED
        raise GrassSafetyError(str(exc)) from exc


def _grass_run_mo2(ctx, exe, arguments, timeout_seconds, run):
    """Run the generator through MO2; return its own log from the file the shim wrote."""
    import sys
    shim, log, status = run / "grass-shim.py", run / "fasterngio.log", run / "fasterngio.exit"
    shim.write_text(_GRASS_SHIM, encoding="utf-8", newline="\n")
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run", "--arguments",
               subprocess.list2cmdline([str(shim), str(log), str(status), str(exe), *arguments]),
               sys.executable]
    options = {} if os.name == "nt" else {"start_new_session": True}
    require_desktop_lease("grass_run_launch")
    proc = subprocess.Popen(command, cwd=ctx.mo2, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", **options)
    try:
        stdout, _ = proc.communicate(timeout=timeout_seconds)
    except BaseException:
        if os.name == "nt":
            _grass_stop_windows_tree(proc)
        elif proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate(timeout=30)
        raise
    if proc.returncode:
        raise ValueError(f"MO2 run failed {proc.returncode}: {stdout[-500:]}")
    output = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    try:
        code = int(status.read_text(encoding="ascii").strip())
    except (OSError, ValueError) as exc:
        raise ValueError("FasterNGIO via MO2 left no exit receipt; "
                         f"MO2 said: {stdout[-300:]!r}; log tail: {output[-300:]!r}") from exc
    if code:
        raise ValueError(f"FasterNGIO exited {code}: {output[-500:]}")
    return output


def grass_precache(ctx, *, execute=False, timeout_seconds=3600):
    """Offline FasterNGIO only. PASS verifies cache files, never runtime fitness.

    Pre-generated caches require the same input-bound receipt and log as local
    generation; a count or a legacy profile PASS cannot admit an unrelated cache.
    """
    from modops_conflicts import ordered_mods
    from modops_worldqa import restore_stale_overrides
    try:  # a killed grass run leaves sidecars: undo them before the inputs are fingerprinted
        restore_stale_overrides(ctx.profile_dir)
    except OSError as exc:
        raise GrassSafetyError(f"stale override not restored: {exc}") from exc
    try:
        config = _grass_config(ctx)
        fingerprint, inputs, ini_dir = _grass_inputs(ctx, config)
    except (OSError, ValueError) as exc:
        if execute:
            raise ValueError(f"grass precache unavailable: {exc}") from exc
        return {"status": "NEEDS_PRECACHE", "note": str(exc)}
    for name in reversed(ordered_mods(ctx.profile_dir)):
        root = ctx.mo2 / "mods" / name
        receipt = root / ".modops-grass.json"
        try:
            old = _modops().load_json(receipt)
            if (old.get("schema") != "modops.grass-cache.v1" or old.get("status") != "COMPLETE"
                    or old.get("input_fingerprint") != fingerprint):
                continue
            log = (root / ".modops-grass.log").read_text(encoding="utf-8")
            actual = _grass_completion(root / "Grass", log, config)
            if actual != old.get("completeness") or _grass_visible(ctx) != actual["files"]:
                continue
            report = {"status": "ALREADY_DONE" if name.casefold() == "grass cache" else "PREGENERATED",
                      "receipt": str(receipt), "cgid_count": len(actual["files"]),
                      "runtime_evidence": "UNVERIFIED"}
        except (OSError, ValueError, TypeError, KeyError):
            continue
        return _grass_consumer_gate(ctx, execute, report)
    if not execute:
        return {"status": "NEEDS_PRECACHE", "note":
                "No enabled cache matches current inputs and completeness evidence; run grass --execute."}
    if timeout_seconds <= 0:
        raise ValueError("grass timeout must be positive")
    _grass_idle(ctx)
    work = ctx.mo2 / "modops"
    work.mkdir(parents=True, exist_ok=True)
    lock = work / ".grass-generation.lock"
    try:
        lock.open("x").close()
    except FileExistsError as exc:
        raise ValueError("grass generation already owned; inspect stale lock before retrying") from exc
    try:
        with inherited_temp_dir(work, "grass-") as run:
            staged = run / "Grass Cache"
            out = staged / "Grass"
            out.mkdir(parents=True)
            try:
                snapshot = _modops().snapshot(ctx, mods=["Grass Cache"])
            except Exception as exc:
                raise GrassSafetyError(f"grass snapshot failed: {exc}") from exc
            exe = _grass_tool(ctx, config, run / "tool")
            args = ["--data", str(ctx.game / "Data"),
                    "--plugins", str(ctx.profile_dir / "plugins.txt"), "--out", str(out),
                    "--world", ",".join(config["worlds"]), "--reject", "cpu",
                    "--placement", "vanilla", "--game-ini-dir", str(ini_dir),
                    "--write-empty-cells", "--seasons", config["seasons"]]
            rows_before = _grass_modlist_rows(ctx.profile_dir / "modlist.txt")
            log = _grass_run(ctx, exe, args, timeout_seconds, run)
            await_helpers_exit(timeout_s=30.0)  # exit proven before any later game launch
            complete = _grass_completion(out, log, config)
            after, after_inputs, _ = _grass_inputs(ctx, config)
            if after != fingerprint:
                moved = sorted(
                    [k for part in ("files", "profile_files") for k in
                     set(inputs[part]) | set(after_inputs[part])
                     if inputs[part].get(k) != after_inputs[part].get(k)]
                    + [k for k in set(inputs) | set(after_inputs) if k not in ("files", "profile_files")
                       and inputs.get(k) != after_inputs.get(k)])
                raise ValueError("grass inputs changed during generation; old cache retained"
                                 + (f" (changed: {', '.join(moved[:5])})" if moved else "")
                                 + _grass_modlist_diff(
                                     rows_before, _grass_modlist_rows(ctx.profile_dir / "modlist.txt")))
            _grass_idle(ctx)
            if _grass_visible(ctx, replacement=staged) != complete["files"]:
                raise ValueError("other enabled/Overwrite caches would pollute the generated cache")
            _modops().write_text(staged / ".modops-grass.log", log)
            consumer = _grass_consumer(ctx)
            _modops().write_json(staged / ".modops-grass.json", {
                "schema": "modops.grass-cache.v1", "status": "COMPLETE",
                "at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "input_fingerprint": fingerprint, "inputs": inputs,
                "completeness": complete, "runtime_evidence": "UNVERIFIED",
                "consumer_config": {"requires": GRASS_CONSUMER_EDIT, "file": consumer["file"],
                                    "target": consumer["target"], "previous": consumer["value"],
                                    "enabled_by_publication": not consumer["enabled"]}})
            target = ctx.mo2 / "mods" / "Grass Cache"
            previous = run / "previous"
            modlist = ctx.profile_dir / "modlist.txt"
            before = modlist.read_bytes()
            moved_old = published = False
            config_undo = None
            try:
                if target.exists():
                    target.rename(previous)
                    moved_old = True
                staged.rename(target)
                published = True
                lines = before.decode("utf-8-sig").splitlines(keepends=True)
                text = "+Grass Cache\n" + "".join(
                    line for line in lines if not (
                        line[:1] in ("+", "-") and line[1:].strip().casefold() == "grass cache"))
                _modops().write_text(modlist, text)
                if not consumer["enabled"]:
                    config_undo = _grass_enable_consumer(ctx, consumer)
            except BaseException as publication_error:
                try:
                    if published:
                        shutil.rmtree(target)
                    if moved_old:
                        previous.rename(target)
                    if config_undo is not None:
                        _grass_restore_consumer(*config_undo)
                    if modlist.read_bytes() != before:
                        modlist.write_bytes(before)
                except Exception as rollback_error:
                    raise GrassSafetyError(
                        f"grass publication failed: {publication_error}; "
                        f"rollback failed: {rollback_error}") from rollback_error
                raise
            return {"status": "PASS", "receipt": str(target / ".modops-grass.json"),
                    "cgid_count": len(complete["files"]), "snapshot": str(snapshot),
                    "consumer_config": _grass_consumer(ctx),
                    "runtime_evidence": "UNVERIFIED"}
    finally:
        lock.unlink()




MAX_LAUNCHES = 3


def crash_suspects(text):
    """Extract probable modules/plugins without assuming any crash log is definitive."""
    lines = text.splitlines()
    start = next((i for i,l in enumerate(lines)
                  if re.search(r"(?i)probable call stack|call stack", l)), 0)
    result = {"modules": [], "plugins": [], "first_module": None}
    skip = {"skyrimse.exe", "kernel32.dll", "ntdll.dll", "kernelbase.dll",
            "ucrtbase.dll", "vcruntime140.dll"}
    for line in lines[start:start+180]:
        for dll in re.findall(r"(?i)\b[A-Za-z0-9_.-]+\.(?:dll|exe)\b", line):
            if dll.casefold() not in skip and dll not in result["modules"]:
                result["modules"].append(dll)
        for plugin in re.findall(r"(?i)\b[A-Za-z0-9_. -]+\.(?:esp|esm|esl)\b", line):
            plugin=plugin.strip()
            if plugin not in result["plugins"]:
                result["plugins"].append(plugin)
    result["first_module"] = next(iter(result["modules"]), None)
    return result


def latest_crash(ctx, *, after=None):
    roots = [ctx.ini / "SKSE", ctx.mo2 / "overwrite" / "SKSE"]
    if os.environ.get("MODOPS_CRASH_DIR"):
        roots.insert(0, Path(os.environ["MODOPS_CRASH_DIR"]))
    paths = [p for root in roots if root.is_dir()
             for p in root.glob("crash-*.log") if p.is_file()]
    if after is not None:
        paths = [p for p in paths if p.stat().st_mtime >= after]
    if not paths:
        return None
    newest = max(paths, key=lambda p:p.stat().st_mtime)
    content = newest.read_text(encoding="utf-8",errors="replace")
    return {"log": str(newest), "mtime": newest.stat().st_mtime,
            "suspects": crash_suspects(content)}


def _enabled_mod_names(profile: Path):
    from modops_conflicts import ordered_mods
    return ordered_mods(profile)


def _set_mods(ctx, enabled):
    """One batched MO2 modlist edit, no per-mod processes."""
    from modops_conflicts import profile_mods
    keep = {name.casefold() for name in enabled}
    items = profile_mods(ctx.profile_dir)
    _modops().write_text(ctx.profile_dir / "modlist.txt",
                         "# Dragon Break Workshop QA isolation\n" + "".join(
                             ("+" if name.casefold() in keep else "-") + name + "\n"
                             for name, _ in items))


def _sync_active_plugins_after_isolation(ctx):
    """Keep plugin list coherent after disabling a culprit mod.

    Preserves LOOT's relative plugin order, but removes * activation for
    plugin names no longer visible through enabled MO2 mod folders or Data.
    """
    from modops_compat import _inventory, _text
    inventory = _inventory(ctx)
    path = ctx.profile_dir / "plugins.txt"
    lines = _text(path, inventory["unreadable"]).splitlines()
    # An inaccessible provider may still contain a missing-looking plugin.
    # Never deactivate its plugin merely because the resolver could not read it.
    if any(e["scope"] in ("provider", "provider_file") or e["mod"] == "<profile evidence>"
           for e in inventory["unreadable"]):
        return 0
    visible = inventory["plugins"]
    changed=0
    output=[]
    for line in lines:
        if line.startswith("*") and line[1:].strip().casefold() not in visible:
            output.append(line[1:])
            changed+=1
        else:
            output.append(line)
    if changed:
        _modops().write_text(path, "\n".join(output) + "\n")
    return changed


def _qa_save_preflight(ctx, qa_save):
    # Only profile-local saves may be written by the disposable console-start QA.
    settings = ctx.profile_dir / "settings.ini"
    contents = settings.read_text(encoding="utf-8-sig") if settings.is_file() else ""
    if not re.search(r"(?im)^\s*LocalSaves\s*=\s*true\s*$", contents):
        raise ValueError("soak requires MO2 LocalSaves=true (no formal saves)")
    return None



def skyrim_pids(*, runner=None, windows=None):
    """Read current Skyrim PIDs; never infer ownership from a process name alone."""
    import csv
    windows = (os.name=="nt") if windows is None else windows
    if not windows:
        return set()
    runner = runner or subprocess.run
    info=runner(["tasklist","/FI","IMAGENAME eq SkyrimSE.exe","/FO","CSV","/NH"],
                capture_output=True,text=True,timeout=15,check=False, creationflags=NO_WINDOW)
    if info.returncode:
        raise ValueError("unable to enumerate SkyrimSE.exe process IDs")
    found=set()
    for row in csv.reader(info.stdout.splitlines()):
        if len(row)>=2 and row[0].casefold()=="skyrimse.exe":
            try: found.add(int(row[1]))
            except ValueError: pass
    return found


def skyrim_process_details(pids, *, runner=None, windows=None):
    """Evidence for Skyrim PIDs: parent, start time, path and command line.

    Read-only. Used when the single-launch guard sees an extra PID so the log
    names which process it was instead of only a number.
    """
    windows = (os.name == "nt") if windows is None else windows
    wanted = sorted({int(p) for p in pids if isinstance(p, int) and p > 0})
    if not windows or not wanted:
        return []
    runner = runner or subprocess.run
    query = ("Get-CimInstance Win32_Process | Where-Object { @(" + ",".join(map(str, wanted)) +
             ") -contains $_.ProcessId } | Select-Object ProcessId,ParentProcessId,CreationDate,"
             "ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    try:
        info = runner(["powershell", "-NoProfile", "-NonInteractive", "-Command", query],
                      capture_output=True, text=True, timeout=20, check=False,
                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = (info.stdout or "").strip()
        rows = json.loads(text) if text else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return [{"ProcessId": p, "detail": "UNAVAILABLE"} for p in wanted]
    rows = [rows] if isinstance(rows, dict) else rows
    found = {r.get("ProcessId"): r for r in rows if isinstance(r, dict)}
    return [found.get(p, {"ProcessId": p, "detail": "ALREADY_EXITED"}) for p in wanted]


def helper_processes_alive(names=("FasterNGIO.exe",), *, runner=None, windows=None):
    """PIDs of owned offline helper executables (never Skyrim). Read-only."""
    import csv
    windows = (os.name == "nt") if windows is None else windows
    if not windows:
        return set()
    runner = runner or subprocess.run
    found = set()
    for name in names:
        info = runner(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
                      capture_output=True, text=True, timeout=15, check=False, creationflags=NO_WINDOW)
        if info.returncode:
            raise ValueError(f"unable to enumerate {name} process IDs")
        for row in csv.reader((info.stdout or "").splitlines()):
            if len(row) >= 2 and row[0].casefold() == name.casefold():
                try:
                    found.add(int(row[1]))
                except ValueError:
                    pass
    return found


def await_helpers_exit(names=("FasterNGIO.exe",), *, timeout_s=20.0, runner=None,
                       windows=None, clock=None, sleep=None):
    """Prove the offline helper has exited; raises ValueError when it has not."""
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    deadline = clock() + timeout_s
    while True:
        alive = helper_processes_alive(names, runner=runner, windows=windows)
        if not alive:
            return True
        if clock() >= deadline:
            raise ValueError("offline helper still running before the verify launch: "
                             + ", ".join(map(str, sorted(alive))))
        sleep(0.5)


def stop_owned_skyrim(started_after, *, runner=None, windows=None):
    """Stop only PIDs absent before the automation started."""
    windows=(os.name=="nt") if windows is None else windows
    if not windows:
        return []
    runner=runner or subprocess.run
    current=skyrim_pids(runner=runner,windows=windows)
    killed=[]
    for pid in sorted(current-set(started_after)):
        if pid <= 0:
            continue
        result=terminate_tree(pid, runner=runner, text=True, timeout=20)
        if result.returncode==0:
            killed.append(pid)
    return killed


def skyrim_dll_dialog():
    """Title of a visible SkyrimSE window named after a DLL (an SKSE plugin's
    blocking error box), or None."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    pids = set(skyrim_pids())
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(260)
            user32.GetWindowTextW(hwnd, buf, 260)
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            title = buf.value.lower()
            # Any message box Skyrim raises blocks loading; a plugin's own
            # box is titled after the plugin (e.g. "Infinity UI").
            if (title.endswith(".dll") or title.startswith("skse plugin loader")
                    or cls.value == "#32770"):
                found.append(buf.value or "(untitled dialog)")
        return True
    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def dialog_text_from_children(children):
    """Join the non-empty body lines of a dialog from (class name, text) pairs of its
    child windows. Only Static and Edit controls carry message text; buttons do not."""
    lines = []
    for cls, text in children:
        if str(cls).casefold() in ("static", "edit", "richedit20w") and str(text).strip():
            lines.append(" ".join(str(text).split()))
    return "\n".join(lines)


def skyrim_dll_dialog_text():
    """Body text of the blocking SkyrimSE dialog (its Static and Edit children), or ""."""
    if os.name != "nt":
        return ""
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    pids = set(skyrim_pids())
    result = []
    def child_text(hwnd):
        out = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit_child(child, _):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(child, cls, 64)
            buf = ctypes.create_unicode_buffer(4096)
            res = ctypes.c_size_t()
            # WM_GETTEXT (0x000D) with SMTO_ABORTIFHUNG (0x2) reads another process's control.
            user32.SendMessageTimeoutW(child, 0x000D, 4096, buf, 0x2, 500, ctypes.byref(res))
            out.append((cls.value, buf.value))
            return True
        user32.EnumChildWindows(hwnd, visit_child, 0)
        return out
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if result or pid.value not in pids or not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(260)
        user32.GetWindowTextW(hwnd, buf, 260)
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        title = buf.value.lower()
        if (title.endswith(".dll") or title.startswith("skse plugin loader")
                or cls.value == "#32770"):
            result.append(dialog_text_from_children(child_text(hwnd)))
        return True
    try:
        user32.EnumWindows(visit, 0)
    except OSError:
        return ""
    return result[0] if result else ""


def _dialog_dlls(ctx, title):
    """DLL names behind a blocking error box. The SKSE loader box lists the
    plugins it rejected, which skse64.log records as well."""
    if not title.lower().startswith("skse plugin loader"):
        return [title]
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    return sorted(set(re.findall(
        r"(?m)^plugin (\S+\.dll) \(.*\) (?:must be recompiled|reported as incompatible|disabled)", text)))



MENU_TIMEOUT = 900
STALL_PROBE_AT = 300
STALL_SECOND_PROBE_AFTER = 45
START_COMMAND = None
MENU_SETTLE = 10


def _process_cpu_seconds(pid):
    """User plus kernel CPU seconds, or None if unavailable."""
    if os.name != "nt":
        return None
    try:
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = k32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            ticks = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime
            return (ticks(times[2]) + ticks(times[3])) / 1e7
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return None


# Focus recovery is deliberately session-local; these helpers never touch a
# foreign window or the system language/desktop settings.
FOCUS_UNSAFE_EXES = frozenset({
    "consent.exe", "logonui.exe", "winlogon.exe", "lockapp.exe",
    "taskmgr.exe", "systemsettings.exe", "shellexperiencehost.exe",
    "searchhost.exe", "textinputhost.exe", "smartscreen.exe",
    "explorer.exe", "dwm.exe", "credentialuibroker.exe",
    "applicationframehost.exe",
})


def _window_pid(hwnd):
    if os.name != "nt" or not hwnd:
        return None
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    owner = wintypes.DWORD()
    return int(owner.value) if user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) and owner.value else None


def _foreground_hwnd():
    if os.name != "nt":
        return None
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32.GetForegroundWindow() or None


def _skyrim_hwnd(pid):
    """Largest visible non-dialog top-level HWND of the *owned* Skyrim PID."""
    if os.name != "nt" or not isinstance(pid, int) or pid <= 0:
        return None
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = (cb_type, wintypes.LPARAM)
    u.IsWindowVisible.argtypes = (wintypes.HWND,)
    u.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    u.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    found = []

    @cb_type
    def visit(hwnd, _):
        if _window_pid(hwnd) != pid or not u.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        rect = wintypes.RECT()
        if (u.GetClassNameW(hwnd, cls, len(cls)) and cls.value != "#32770"
                and u.GetWindowRect(hwnd, ctypes.byref(rect))):
            area = (rect.right - rect.left) * (rect.bottom - rect.top)
            if area > 0:
                found.append((area, int(hwnd)))
        return True

    u.EnumWindows(visit, 0)
    return max(found)[1] if found else None


def _foreground_window_info():
    """Bounded Win32 lookup; unknown identity is unsafe for activation."""
    result = {"hwnd": _foreground_hwnd(), "pid": None, "exe": None, "class": None, "title": None}
    hwnd = result["hwnd"]
    if os.name != "nt" or not hwnd:
        return result
    from ctypes import wintypes
    result["pid"] = _window_pid(hwnd)
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        cls = ctypes.create_unicode_buffer(128)
        if user32.GetClassNameW(hwnd, cls, len(cls)):
            result["class"] = cls.value
        title = ctypes.create_unicode_buffer(260)
        if user32.GetWindowTextW(hwnd, title, len(title)):
            result["title"] = title.value or None
        pid = result["pid"]
        if pid:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.QueryFullProcessImageNameW.argtypes = (
                wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
            k32.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = k32.OpenProcess(0x1000, False, pid)
            if handle:
                try:
                    name = ctypes.create_unicode_buffer(1024)
                    size = wintypes.DWORD(len(name))
                    if k32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
                        result["exe"] = os.path.basename(name.value).casefold()
                finally:
                    k32.CloseHandle(handle)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return result


def _process_table():
    """pid -> (ppid, exe basename) from one Toolhelp snapshot; no child process is started."""
    table = {}
    if os.name != "nt":
        return table
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
        k32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        if not snap or snap == wintypes.HANDLE(-1).value:
            return table
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            ok = k32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                table[int(entry.th32ProcessID)] = (int(entry.th32ParentProcessID),
                                                   entry.szExeFile.casefold())
                ok = k32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            k32.CloseHandle(snap)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return table


def process_ancestry(pid, *, table=None, depth=3, limit=12):
    """Evidence for a window owner: its pid, parent pid and parent exe, and its descendants.

    A Windows Terminal window opened for a console child shows the client (python, cmd,
    powershell, node) under OpenConsole.exe/WindowsTerminal.exe, so the descendants name
    the process that asked for the window. Read-only.
    """
    live = table is None   # a real lookup also reads command lines; tests pass a table
    table = _process_table() if table is None else table
    info = {"pid": pid, "ppid": None, "exe": None, "parent_exe": None, "children": []}
    if not isinstance(pid, int) or pid not in table:
        return info
    ppid, exe = table[pid]
    info.update(ppid=ppid, exe=exe, parent_exe=(table.get(ppid) or (None, None))[1])
    frontier, seen = [(pid, 0)], {pid}
    while frontier and len(info["children"]) < limit:
        parent, level = frontier.pop(0)
        if level >= depth:
            continue
        for child, (cparent, cexe) in sorted(table.items()):
            if cparent == parent and child not in seen:
                seen.add(child)
                if len(info["children"]) < limit:
                    info["children"].append({"pid": child, "ppid": cparent, "exe": cexe})
                frontier.append((child, level + 1))
    if live:
        lines = _process_cmdlines([pid] + [child["pid"] for child in info["children"]])
        info["cmdline"] = lines.get(pid)
        for child in info["children"]:
            child["cmdline"] = lines.get(child["pid"])
    return info


def _process_cmdlines(pids, timeout=6.0):
    """{pid: command line} through one read-only CIM query; {} on any failure (evidence only)."""
    pids = [p for p in pids if isinstance(p, int)]
    if not pids:
        return {}
    import subprocess
    script = ("Get-CimInstance Win32_Process -Filter '" + " OR ".join(f"ProcessId={p}" for p in pids) +
              "' | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=timeout,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    rows = {}
    for line in out.splitlines():
        pid, _, text = line.partition("	")
        if pid.strip().isdigit():
            rows[int(pid)] = text.strip()[:500]
    return rows


def _last_input_tick():
    """GetLastInputInfo's 32-bit system input tick; None means unsafe/unknown."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetLastInputInfo.argtypes = (ctypes.POINTER(LASTINPUTINFO),)
    u.GetLastInputInfo.restype = wintypes.BOOL
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    return int(info.dwTime) if u.GetLastInputInfo(ctypes.byref(info)) else None


def _tick_ms():
    if os.name != "nt":
        return None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetTickCount.restype = ctypes.c_uint32
    return int(k32.GetTickCount())


def _foreground_skyrim(pid, *, trace=None, user32=None, allow_alt=False):
    """One D4-authorized activation: first no input, then one bounded Alt fallback.

    FocusRecovery decides whether activation is allowed and alone passes
    allow_alt=True. A diagnostic direct caller never gets an Alt fallback.
    An Alt key-down/up to a foreign foreground window is the one documented
    activation exception; no Alt is sent if foreground or input changed.
    The default two-item return stays compatible with stall diagnostics.
    """
    if trace is not None:
        trace["activation_input"] = "none"
    if os.name != "nt" and user32 is None:
        return False, "foreground activation requires Windows"
    try:
        from ctypes import wintypes
        hwnd = _skyrim_hwnd(pid)
        if not hwnd or _window_pid(hwnd) != pid:
            return False, "owned main Skyrim HWND unavailable"
        foreground_before = _foreground_hwnd()
        tick_before = _last_input_tick()
        u = user32 if user32 is not None else ctypes.WinDLL("user32", use_last_error=True)
        u.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        u.SetForegroundWindow.argtypes = (wintypes.HWND,)
        u.keybd_event.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
        try:
            managed = require_desktop_lease("focus_activate") is not None
        except DesktopLeaseError:
            return False, "desktop_lease_lost"
        if _skyrim_hwnd(pid) != hwnd or _window_pid(hwnd) != pid:
            return False, "owned main Skyrim HWND changed; refusing activation"
        if managed and (_foreground_hwnd() != foreground_before or _last_input_tick() != tick_before):
            return False, "foreground/input changed; refusing activation"
        u.ShowWindow(hwnd, 9)
        u.SetForegroundWindow(hwnd)  # first try: no synthetic keyboard input
        if _foreground_hwnd() == hwnd and _window_pid(hwnd) == pid:
            return True, None
        switch = getattr(u, "SwitchToThisWindow", None)
        if switch is not None:  # still no synthetic input
            try:
                switch(hwnd, True)
            except (OSError, ValueError, TypeError, AttributeError):
                pass
            if _foreground_hwnd() == hwnd and _window_pid(hwnd) == pid:
                return True, None
        if not allow_alt:
            return False, "SetForegroundWindow refused; Alt fallback not authorized"
        try:
            require_desktop_lease("focus_alt_fallback")
        except DesktopLeaseError:
            return False, "desktop_lease_lost"
        if (not foreground_before or foreground_before == hwnd or
                _foreground_hwnd() != foreground_before or
                tick_before is None or _last_input_tick() != tick_before or
                _skyrim_hwnd(pid) != hwnd or _window_pid(hwnd) != pid):
            return False, "foreground/input changed; refusing Alt fallback"
        if trace is not None:
            trace["activation_input"] = "alt_tap"
        u.keybd_event(0x12, 0, 0, 0)
        u.keybd_event(0x12, 0, 2, 0)
        u.SetForegroundWindow(hwnd)  # exactly one retry
        if _foreground_hwnd() != hwnd or _window_pid(hwnd) != pid:
            return False, "main Skyrim HWND did not become foreground"
        return True, None
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        return False, f"foreground activation failed: {exc}"


class FocusRecovery:
    """One bounded focus incident at a time, never a focus fight.

    GetLastInputInfo includes injected events; injected_tick supplied by our
    guarded sender excludes only the known last event. It does NOT detect
    gamepad/controller input, so an owner using a controller can appear idle.
    Unknown owner intent forbids activation.
    """
    RETURN_SECONDS = 10.0
    SETTLE_SECONDS = 1.0
    MAX_VERIFY_INCIDENTS = 3

    def __init__(self, pid, *, mode="verify", main_hwnd=None, foreground=None,
                 last_input=None, tick_ms=None, activate=None, alive=None,
                 clock=None, sleep=None):
        if mode not in ("verify", "play"):
            raise ValueError("focus mode must be verify or play")
        self.pid = int(pid)
        self.mode = mode
        self._main = main_hwnd or _skyrim_hwnd
        self._front = foreground or _foreground_window_info
        self._input = last_input or _last_input_tick
        self._tick = tick_ms or _tick_ms
        self._activate = activate or _foreground_skyrim
        self._alive = alive or (lambda pid: pid in skyrim_pids())
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self.events = []
        self.disabled = False
        self._recovered_at = None

    def is_front(self):
        target = self._main(self.pid)
        front = self._front()
        return bool(target and front.get("hwnd") == target and front.get("pid") == self.pid)

    def _record(self, event):
        self.events.append(event)
        if len(self.events) > 50:
            del self.events[:-50]  # bounded evidence, including long play sessions

    def wait(self, *, check=None, limit_s=RETURN_SECONDS, stamp=None,
             phase="walk", owner_input_at_loss=False, injected_tick=None):
        """Return {back,failure,event}. Health checks continue during the pause."""
        clock, sleep = self._clock, self._sleep
        now = clock()
        mark = stamp or clock
        target = self._main(self.pid)
        foreign = self._front()
        initial_tick, uptime = self._input(), self._tick()
        event = {
            "lost_t": mark(), "back_t": None, "phase": phase,
            "thief_pid": foreign.get("pid"), "thief_exe": foreign.get("exe"),
            "thief_hwnd": foreign.get("hwnd"), "owner_input": False,
            "action": "refused", "reason": None, "activation_input": "none",
        }
        try:
            if isinstance(foreign.get("pid"), int):
                event["thief_owner"] = process_ancestry(foreign["pid"])
        except Exception as exc:
            event["thief_owner"] = {"error": type(exc).__name__}
        failure = None
        if self.is_front():
            event.update(back_t=mark(), action="natural", reason="already_returned")
            self._record(event)
            return {"back": True, "failure": None, "event": event}
        age = ((uptime - initial_tick) & 0xffffffff
               if uptime is not None and initial_tick is not None else None)
        owner = bool(owner_input_at_loss or age is None or
                     (age <= 2000 and initial_tick != injected_tick))
        unsafe = (not target or not foreign.get("hwnd") or not foreign.get("pid")
                  or foreign.get("pid") == self.pid or not foreign.get("exe")
                  or not foreign.get("class") or foreign.get("class") == "#32770"
                  or foreign["exe"].casefold() in FOCUS_UNSAFE_EXES)
        rapidly_lost = (self._recovered_at is not None
                        and 0 <= now - self._recovered_at < 2.0)
        if rapidly_lost:
            self.disabled = True
        cooldown = (self.mode == "play" and self._recovered_at is not None
                    and now - self._recovered_at < 60.0)
        over_limit = self.mode == "verify" and len(self.events) >= self.MAX_VERIFY_INCIDENTS
        can_recover = not (unsafe or owner or self.disabled or cooldown or over_limit)
        reason = ("rapid_reloss" if rapidly_lost else "focus_recovery_disabled" if self.disabled
                  else "owner_input" if owner else "unsafe_foreground" if unsafe
                  else "verify_incident_limit" if over_limit else "play_cooldown" if cooldown else None)
        attempted = False
        deadline = now + max(0.0, limit_s)
        while clock() < deadline:
            if check:
                failure = check()
                if failure:
                    reason = "health_failure"
                    break
            if not self._alive(self.pid):
                reason = "game_exited"
                failure = failure or "PROCESS_EXIT"
                break
            if self.is_front():
                event.update(back_t=mark(), action="natural", reason=None)
                break
            if can_recover and not attempted:
                last = self._input()
                if last is None or (initial_tick is not None and last != initial_tick
                                    and last != injected_tick):
                    owner = True
                    can_recover = False
                    reason = "owner_input"
            if (can_recover and not attempted and clock() - now >= self.SETTLE_SECONDS):
                attempted = True
                current = self._front()
                if (current.get("hwnd") != foreign.get("hwnd") or
                        self._main(self.pid) != target or
                        self._input() not in (initial_tick, injected_tick)):
                    reason, can_recover = "foreground_or_input_changed", False
                else:
                    trace = {"activation_input": "none"}
                    try:
                        if self._activate is _foreground_skyrim:
                            accepted, error = self._activate(self.pid, trace=trace,
                                                              allow_alt=True)
                        else:
                            outcome = self._activate(self.pid)
                            if len(outcome) == 3:  # mock may report the Alt exception
                                accepted, error, trace["activation_input"] = outcome
                            else:
                                accepted, error = outcome
                    except Exception as exc:
                        accepted, error = False, type(exc).__name__
                    event["activation_input"] = trace["activation_input"]
                    # The optional Alt fallback changes GetLastInputInfo. Treat
                    # that observed tick as our injected baseline, not owner input.
                    after_attempt_tick = self._input()
                    if after_attempt_tick is not None:
                        injected_tick = after_attempt_tick
                    if accepted and self.is_front():
                        self._recovered_at = clock()
                        event.update(back_t=mark(), action="recaptured", reason=None)
                        break
                    if error == "desktop_lease_lost":
                        event["reason"] = error
                        self._record(event)
                        raise DesktopLeaseError("Desktop lease lost during focus recovery")
                    reason, can_recover = error or "activation_refused", False
            sleep(min(0.25, max(0, deadline - clock())))
        event["owner_input"] = owner
        if event["back_t"] is None and self.is_front() and not failure:
            event.update(back_t=mark(), action="natural", reason=None)
        elif event["back_t"] is None:
            event["reason"] = reason or "foreground_timeout"
        self._record(event)
        return {"back": event["back_t"] is not None, "failure": failure, "event": event}


class PlayFocusGuardian:
    """Session-bound guardian. T2 must keep go alive until play closes."""
    def __init__(self, pid, *, recovery=None, pids=None, poll_s=2.0, stamp=None):
        self.pid = int(pid)
        self.recovery = recovery or FocusRecovery(pid, mode="play")
        self._pids = pids or skyrim_pids
        self._poll = poll_s
        self._stamp = stamp or time.monotonic
        self._stop = threading.Event()
        self._thread = None
        self._status = "NOT_STARTED"
        self._consecutive_errors = 0
        self._error_count = 0
        self._errors = []

    def evidence(self):
        """JSON-safe status snapshot for modops-verify.json; no Win32 calls."""
        return {"status": self._status,
                "consecutive_errors": self._consecutive_errors,
                "error_count": self._error_count,
                "errors": list(self._errors),
                "poll_seconds": self._poll}

    def run(self):
        seen_front = False
        loss_active = False
        self._status = "RUNNING"
        while not self._stop.is_set():
            try:
                require_desktop_lease("play_focus_guardian")
                if self.pid not in self._pids():
                    self._status = "GAME_EXITED"
                    break
                if self.recovery.is_front():
                    if loss_active and self.recovery.events:
                        incident = self.recovery.events[-1]
                        if incident.get("phase") == "play" and incident.get("back_t") is None:
                            # Close the SAME episode without changing its reason.
                            incident["back_t"] = self._stamp()
                            incident["returned_after_refusal"] = True
                    seen_front = True
                    loss_active = False  # only an actual return re-arms D4
                elif seen_front and not loss_active:
                    loss_active = True  # sticky owner activity for this episode
                    self.recovery.wait(
                        check=lambda: self.pid not in self._pids(),
                        phase="play", limit_s=FocusRecovery.RETURN_SECONDS,
                        stamp=self._stamp)
                    # A failed poll does not reset loss_active: no focus fight.
                    # GetLastInputInfo cannot observe gamepad/controller input.
            except DesktopLeaseError:
                self._status = "STOPPED_LEASE_LOST"
                break
            except Exception as exc:
                self._consecutive_errors += 1
                self._error_count += 1
                message = f"{type(exc).__name__}: {exc}"
                self._errors = (self._errors + [message])[-5:]
                print(f"[play] guardian warning {self._consecutive_errors}/5: {message}")
                if self._consecutive_errors >= 5:
                    self._status = "STOPPED_AFTER_ERRORS"
                    print("[play] guardian stopped after 5 errors; owner's game left running")
                    break
            else:
                self._consecutive_errors = 0
            self._stop.wait(self._poll)
        if self._status == "RUNNING":
            self._status = "STOPPED_BY_CALLER"

    def start(self):
        if self._thread is not None:
            raise RuntimeError("play guardian already started")
        self._thread = threading.Thread(target=self.run, name="SkyrimPlayFocus", daemon=True)
        self._thread.start()
        return self

    @property
    def lease_lost(self):
        return self._status == "STOPPED_LEASE_LOST"

    def stop(self):
        self._stop.set()
        if self._thread is not None and threading.current_thread() is not self._thread:
            self._thread.join(timeout=FocusRecovery.RETURN_SECONDS + 2)
        return list(self.recovery.events)


def _send_thread_dump_hotkey(pid):
    """Send Ctrl+Shift+F12 only while the requested Skyrim PID is foreground."""
    if os.name != "nt":
        return False, "thread dump hotkey requires Windows"
    try:
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.keybd_event.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
        owner = wintypes.DWORD()
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) or owner.value != pid:
            return False, "Skyrim is not foreground"
        pressed = []
        try:
            for vk in (0x11, 0x10, 0x7B):
                require_desktop_lease("thread_dump_hotkey")
                if (user32.GetForegroundWindow() != hwnd
                        or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                        or owner.value != pid):
                    return False, "Skyrim is not foreground"
                user32.keybd_event(vk, 0, 0, 0)
                pressed.append(vk)
                time.sleep(0.05)
        except DesktopLeaseError:
            return False, "desktop_lease_lost"
        finally:
            for vk in reversed(pressed):
                user32.keybd_event(vk, 0, 2, 0)
        return True, None
    except Exception as exc:
        return False, f"thread dump hotkey failed: {exc}"


def _write_minidump(ctx, pid, *, expected_start=None, authorize=None):
    """Write a thread-info minidump without full process memory."""
    if os.name != "nt":
        return {"error": "minidump requires Windows"}
    try:
        from ctypes import wintypes
        import msvcrt
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        dbghelp = ctypes.WinDLL("dbghelp", use_last_error=True)
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        dbghelp.MiniDumpWriteDump.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.HANDLE,
                                             wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        dbghelp.MiniDumpWriteDump.restype = wintypes.BOOL
        handle = k32.OpenProcess(0x0400 | 0x0010, False, pid)  # QUERY_INFORMATION | VM_READ
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if expected_start is not None:
                if _process_start_time(_windows_process_api(), handle) != expected_start:
                    raise SkyrimOwnershipError("Minidump process identity changed")
                authorize()
            folder = Path(ctx.backup) / "dumps"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"skyrim-{pid}-{time.time_ns()}-{os.urandom(3).hex()}.dmp"
            with path.open("xb") as output:
                file_handle = wintypes.HANDLE(msvcrt.get_osfhandle(output.fileno()))
                if not dbghelp.MiniDumpWriteDump(handle, pid, file_handle, 0x1000, None, None, None):
                    raise ctypes.WinError(ctypes.get_last_error())
            return {"path": str(path), "size": path.stat().st_size}
        finally:
            k32.CloseHandle(handle)
    except (DesktopLeaseError, SkyrimOwnershipError):
        raise
    except Exception as exc:
        return {"error": f"minidump failed: {exc}"}


def _thread_dump_files(ctx):
    roots = [Path(ctx.ini) / "SKSE", Path(ctx.mo2) / "overwrite" / "SKSE"]
    if os.environ.get("MODOPS_CRASH_DIR"):
        roots.insert(0, Path(os.environ["MODOPS_CRASH_DIR"]))
    return {p for root in roots if root.is_dir() for p in root.glob("threaddump-*.log") if p.is_file()}


def _recent_skse_logs(skse_dir, since):
    recent = []
    try:
        paths = skse_dir.rglob("*.log")
        for path in paths:
            try:
                stat = path.stat()
                if not path.is_file() or stat.st_mtime < since:
                    continue
                recent.append((stat.st_mtime, path, stat.st_size))
            except OSError:
                continue
        recent.sort(key=lambda item: item[0], reverse=True)
        result = []
        for mtime, path, size in recent[:12]:
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                last = next((line.strip() for line in reversed(lines) if line.strip()), "")
            except OSError:
                last = ""
            result.append({"name": path.name, "last_write": dt.datetime.fromtimestamp(
                mtime, dt.timezone.utc).isoformat(), "size": size, "last_line": last[:200]})
        return result
    except OSError:
        return []


def _stall_evidence(ctx, since, *, owned=None):
    """Capture a ten-second CPU sample, fresh log evidence and a process dump."""
    skse_dir = Path(ctx.ini) / "SKSE"
    errors = []
    def authorized_identity():
        require_desktop_lease("soak_stall_diagnostics")
        return owned.diagnostic_identity(skyrim_pids())

    identity = None
    if owned is not None:
        identity = authorized_identity()
        pids = [identity[0]]
    else:
        try:
            pids = sorted(skyrim_pids())
        except Exception as exc:
            pids = []
            errors.append(f"process enumeration failed: {exc}")

    def recheck():
        if owned is not None and authorized_identity() != identity:
            raise SkyrimOwnershipError("Skyrim diagnostics target changed")

    before = {pid: _process_cpu_seconds(pid) for pid in pids}
    time.sleep(10)
    recheck()
    cpu = {}
    for pid in pids:
        after = _process_cpu_seconds(pid)
        if before.get(pid) is not None and after is not None:
            cpu[str(pid)] = round(after - before[pid], 2)
        else:
            errors.append(f"CPU sample unavailable for PID {pid}")
    sent = False
    dump = None
    minidump = None
    if pids:
        pid = pids[0]
        # A stalled game is not proof the owner permits focus theft. Do not
        # run SetForegroundWindow or the Alt fallback from diagnostics.
        main = _skyrim_hwnd(pid)
        focused = bool(main and _foreground_hwnd() == main and _window_pid(main) == pid)
        if not focused:
            errors.append("D4 focus recovery skipped during stall; not already foreground")
        if focused:
            try:
                existing = _thread_dump_files(ctx)
                sent_at = time.time()
                recheck()
                sent, error = _send_thread_dump_hotkey(pid)
                if owned is not None and error == "desktop_lease_lost":
                    raise DesktopLeaseError("Desktop lease lost during stall diagnostics")
                if error:
                    errors.append(error)
                if sent:
                    deadline = time.monotonic() + 20
                    while True:
                        recheck()
                        new = [p for p in _thread_dump_files(ctx) - existing
                               if p.stat().st_mtime > sent_at]
                        if new:
                            dump = str(max(new, key=lambda p: p.stat().st_mtime))
                            break
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            errors.append("no new Crash Logger thread dump within 20 seconds")
                            break
                        time.sleep(min(1, remaining))
            except (DesktopLeaseError, SkyrimOwnershipError):
                raise
            except Exception as exc:
                errors.append(f"thread dump capture failed: {exc}")
        if not dump:
            if owned is None:
                minidump = _write_minidump(ctx, pid)
            else:
                recheck()
                minidump = _write_minidump(ctx, pid, expected_start=identity[1], authorize=recheck)
    else:
        errors.append("no Skyrim PID available for dump capture")
    try:
        log = skse_dir / "skse64.log"
        tail = (log.read_text(encoding="utf-8", errors="replace").splitlines()[-4:]
                if log.stat().st_mtime >= since else [])
    except OSError:
        tail = []
    return {"cpu_seconds_in_10s": cpu, "thread_dump_sent": sent,
            "thread_dumps": [dump] if dump else [], "thread_dump_error": "; ".join(errors) or None,
            "minidump": minidump, "skse_tail": tail,
            "recent_logs": _recent_skse_logs(skse_dir, since)}


def _data_loaded(ctx, since):
    """True once this launch's skse64.log records the kDataLoaded dispatch
    (message 8), which SKSE sends when the main menu is reached."""
    log = Path(ctx.ini) / "SKSE" / "skse64.log"
    try:
        if log.stat().st_mtime < since:
            return False
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "dispatch message (8) to plugin listeners" in text


class SkyrimOwnershipError(RuntimeError):
    """A new game process could not be attributed to this launch."""


def live_soak_probe(ctx, *, minutes=6, qa_save=None):
    """Launch, wait for the main menu and observe without keyboard input.

    START_COMMAND, when set, goes into the profile Skyrim.ini as
    sStartingConsoleCommand for the probe only. It is off: on this modlist the
    startup coc stalled the load before kDataLoaded (runs 2 and 3, 2026-11-09)."""
    from modops import skyrim_running
    original_pids = skyrim_pids()
    if original_pids:
        return {"crashed": True, "reason": "SKYRIM_ALREADY_RUNNING"}
    original_logs = latest_crash(ctx)
    baseline_mtime = original_logs["mtime"] + 0.0001 if original_logs else time.time()
    cell = START_COMMAND.split(" ", 1)[-1] if START_COMMAND else "main menu"
    ini_path = ctx.profile_dir / "Skyrim.ini"
    original_ini = ini_path.read_bytes() if ini_path.is_file() else None
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"]
    mo2 = None
    owned = None

    def game_running():
        if owned is None:
            return skyrim_running()
        current = skyrim_pids()
        owned.observe(current)
        if current and current != {owned.pid}:
            raise SkyrimOwnershipError(f"Unattributed Skyrim PIDs: {sorted(current - {owned.pid})}")
        return owned.pid in current

    try:
        if START_COMMAND:
            ini_path.parent.mkdir(parents=True, exist_ok=True)
            ini_text = original_ini.decode("utf-8-sig") if original_ini is not None else ""
            updated = _section_values(ini_text, {("General", "sStartingConsoleCommand"): START_COMMAND})
            ini_path.write_bytes(updated.encode("utf-8"))
        launched_at = time.time()
        managed = require_desktop_lease("soak_launch") is not None
        mo2 = subprocess.Popen(command, cwd=ctx.mo2, env=game_launch_env())
        if managed:
            owned = ManagedSkyrimProcess(mo2, ctx.game)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and not game_running():
            require_desktop_lease("soak_wait_for_game")
            time.sleep(0.25 if managed else 2)
        if not game_running():
            return {"crashed": True, "reason": "GAME_NOT_LAUNCHED",
                    "crash": latest_crash(ctx, after=baseline_mtime)}
        menu_ready = None
        started = time.monotonic()
        menu_deadline = started + MENU_TIMEOUT
        stall = None
        while time.monotonic() < menu_deadline:
            next_probe = (started + STALL_PROBE_AT + (STALL_SECOND_PROBE_AFTER if stall else 0)
                          if menu_ready is None and (stall is None or len(stall["probes"]) < 2)
                          else menu_deadline)
            time.sleep(max(0, min(2, next_probe - time.monotonic())))
            require_desktop_lease("soak_menu")
            if menu_ready is None and _data_loaded(ctx, launched_at):
                menu_ready = time.monotonic()
            if menu_ready is None and time.monotonic() >= next_probe and next_probe < menu_deadline:
                after_seconds = round(time.monotonic() - started)
                probe = (_stall_evidence(ctx, launched_at) if owned is None
                         else _stall_evidence(ctx, launched_at, owned=owned))
                probe["after_seconds"] = after_seconds
                if stall is None:
                    stall = dict(probe)
                    stall["probes"] = [probe]
                else:
                    stall["probes"].append(probe)
                print(f"[soak] no main menu after {after_seconds} s: "
                      f"cpu {probe['cpu_seconds_in_10s']}, dump sent {probe['thread_dump_sent']}, "
                      f"last {probe['skse_tail'][-1:]}", flush=True)
            dialog = skyrim_dll_dialog()
            if dialog:
                return {"crashed": True, "reason": "DLL_DIALOG",
                        "dlls": _dialog_dlls(ctx, dialog),
                        "dialog_text": skyrim_dll_dialog_text()}
            if not game_running():
                stalled = menu_ready is None and (
                    stall is not None or time.monotonic() - started >= STALL_PROBE_AT)
                return {"crashed": True,
                        "reason": "MAIN_MENU_STALL_EXIT" if stalled else "PROCESS_EXIT",
                        "stage": "loading", "stall": stall,
                        "crash": latest_crash(ctx, after=baseline_mtime)}
            if menu_ready is not None and time.monotonic() - menu_ready >= MENU_SETTLE:
                break
        else:
            return {"crashed": True, "reason": "MAIN_MENU_TIMEOUT", "stall": stall,
                    "crash": latest_crash(ctx, after=baseline_mtime)}
        if stall is not None:
            print(f"[soak] main menu reached after {round(time.monotonic() - started)} s "
                  "(slow load, not a hang)", flush=True)
        for _ in range(max(1, (int(minutes * 60) + 4) // 5)):
            time.sleep(5)
            require_desktop_lease("soak_observe")
            if not game_running():
                return {"crashed": True, "reason": "PROCESS_EXIT",
                        "crash": latest_crash(ctx, after=baseline_mtime)}
            dialog = skyrim_dll_dialog()
            if dialog:
                return {"crashed": True, "reason": "DLL_DIALOG",
                        "dlls": _dialog_dlls(ctx, dialog),
                        "dialog_text": skyrim_dll_dialog_text()}
        crash = latest_crash(ctx, after=baseline_mtime)
        if crash:
            return {"crashed": True, "reason": "NEW_CRASH_LOG", "crash": crash}
        require_desktop_lease("soak_result")
        if owned is not None:
            owned.diagnostic_identity(skyrim_pids())
        return {"crashed": False, "process_alive": True, "verified": True,
                "reason": "ALIVE", "cell": cell}
    except SkyrimOwnershipError as exc:
        return {"crashed": True, "reason": "SKYRIM_OWNERSHIP_UNVERIFIED", "error": str(exc)}
    except DesktopLeaseError as exc:
        return {"crashed": True, "reason": "DESKTOP_LEASE_LOST", "error": str(exc)}
    except (OSError, ValueError, UnicodeError) as exc:
        return {"crashed": True, "reason": "QA_DRIVER_UNVERIFIED",
                "error": str(exc), "crash": latest_crash(ctx, after=baseline_mtime)}
    finally:
        try:
            if owned is not None:
                try:
                    owned.stop()
                finally:
                    owned.close()
            elif mo2 is not None and not managed:
                stop_owned_skyrim(original_pids)
        finally:
            try:
                if mo2 is not None and mo2.poll() is None:
                    mo2.terminate()
                    try:
                        mo2.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        mo2.kill()
            finally:
                if START_COMMAND:
                    if original_ini is None:
                        ini_path.unlink(missing_ok=True)
                    else:
                        ini_path.write_bytes(original_ini)

def _quarantine(ctx, mods):
    """Record mods that go keeps disabled until their install receipt changes."""
    quarantine_file = ctx.profile_dir / "modops-quarantine.json"
    quarantine = (_modops().load_json(quarantine_file)
                  if quarantine_file.is_file() else {})
    if not isinstance(quarantine, dict):
        raise ValueError("invalid startup-dialog quarantine")
    for mod in mods:
        import modops_autogen
        quarantine[mod] = modops_autogen.quarantine_digest(ctx.mo2 / "mods" / mod)
    _modops().write_json(quarantine_file, quarantine)


def triage_missing_crashlog(ctx, launched_at):
    """One injectable evidence gateway. Tests may stub this, leaving game-launch
    counts and production crash-evidence collection independent."""
    import modops_autodebug
    gate_file = ctx.profile_dir / "modops-plugincheck.json"
    try:
        gate_report = _modops().load_json(gate_file) if gate_file.is_file() else None
    except (OSError, ValueError):
        gate_report = None
    return modops_autodebug.collect(ctx, launched_at, gate_report=gate_report)


def soak(ctx, *, minutes=6, qa_save=None, launcher=None, max_launches=MAX_LAUNCHES):
    """Back up saves and observe once, with at most two named-DLL dialog retries."""
    if qa_save is not None:
        raise ValueError("qa_save is not supported without keyboard input")
    max_launches = min(max_launches, MAX_LAUNCHES)
    _qa_save_preflight(ctx, None)
    enabled=_enabled_mod_names(ctx.profile_dir)
    snap=_modops().snapshot(ctx)
    ctx._autodebug_snapshot = snap  # before any verify-only crash quarantine
    last_good=ctx.profile_dir / "modops-soak-good.json"
    good=[]
    if last_good.is_file():
        try:
            good=json.loads(last_good.read_text(encoding="utf-8")).get("enabled_mods",[])
        except (OSError,ValueError):
            pass
    candidates = [n for n in enabled if n not in good] if good else enabled
    launcher=launcher or live_soak_probe
    plugin_file=ctx.profile_dir / "plugins.txt"
    original_plugins=(plugin_file.read_text(encoding="utf-8-sig")
                      if plugin_file.is_file() else None)
    launches=0
    trace=[]
    def attempt(active):
        nonlocal launches
        if launches >= max_launches:
            return {"crashed":True,"reason":"MAX_LAUNCHES"}
        _set_mods(ctx, active)
        if original_plugins is not None:
            _modops().write_text(plugin_file, original_plugins)
        _sync_active_plugins_after_isolation(ctx)
        _modops().repair_active_masters(ctx)
        _modops().backup_saves(ctx)
        launched_at=time.time()
        outcome=launcher(ctx, minutes=minutes, qa_save=qa_save)
        if not outcome.get("crashed", True) and outcome.get("verified"):
            try:
                require_desktop_lease("soak_last_good")
            except DesktopLeaseError as exc:
                outcome = {"crashed": True, "reason": "DESKTOP_LEASE_LOST", "error": str(exc)}
        if (outcome.get("crashed") and not outcome.get("crash")
                and outcome.get("reason") not in ("DESKTOP_LEASE_LOST", "SKYRIM_OWNERSHIP_UNVERIFIED")):
            outcome["triage"]=triage_missing_crashlog(ctx,launched_at)
        launches += 1
        trace.append({"attempt":launches,"enabled":len(active),
                      "outcome":outcome.get("reason","UNKNOWN"),
                      "dialog":outcome.get("dlls"),
                      "stall":outcome.get("stall"),
                      "crashed":outcome.get("crashed",True)})
        return outcome
    result = None
    dialog_culprits=[]
    triage_culprits=[]
    try:
        first=attempt(enabled)
        # Retry only one evidence-backed culprit and never more than three
        # combined automatic isolations in this go invocation.
        while (first.get("crashed") and first.get("triage",{}).get("probable_mod","unknown")!="unknown"
               and launches < max_launches and getattr(ctx,"_autodebug_retries",0)<3):
            import modops_autodebug
            candidate=first["triage"]["probable_mod"]
            isolation=modops_autodebug.quarantine(
                ctx,candidate,modops_autodebug.catalogue_for_quarantine(ctx))
            if isolation["status"]!="QUARANTINED":
                print(f"[triage] soak isolation refused: {candidate} ({isolation.get('reason')})")
                break
            ctx._autodebug_retries=getattr(ctx,"_autodebug_retries",0)+1
            print(f"[triage] soak retry {ctx._autodebug_retries}/3: {candidate}")
            triage_culprits.append(candidate)
            enabled=[m for m in enabled if m!=candidate]
            candidates=[m for m in candidates if m!=candidate]
            first=attempt(enabled)
        # A plugin error box names its DLL: disable that provider and relaunch.
        while first.get("reason")=="DLL_DIALOG" and launches < max_launches:
            names={d.casefold() for d in first.get("dlls",[])}
            owners=[]
            for dll in names:
                providers=[m for m in enabled if any(
                    f.name.casefold()==dll for f in (ctx.mo2/"mods"/m).rglob("*.dll"))]
                if not providers and not dll.endswith(".dll"):
                    # A plugin's own box carries its display name, not its DLL.
                    key=re.sub(r"[^a-z0-9]","",dll)
                    def alnum(text): return re.sub(r"[^a-z0-9]","",text.casefold())
                    # Match the title against the mod name or one of its DLL
                    # names ("SmoothCamera" box from SmoothCam.dll).
                    providers=[m for m in enabled if key and any(
                        (alnum(m).startswith(key) or key.startswith(alnum(f.stem)) and len(alnum(f.stem))>=4)
                        for f in (ctx.mo2/"mods"/m).rglob("*.dll"))]
                if providers:
                    owners.append(providers[-1])  # last MO2 priority is VFS winner
            owners=list(dict.fromkeys(owners))
            if not owners:
                break
            import modops_autodebug
            allowed=[]
            for owner in owners:
                okay, reason=modops_autodebug.can_quarantine(
                    ctx,owner,modops_autodebug.catalogue_for_quarantine(ctx))
                if okay:
                    allowed.append(owner)
                else:
                    print(f"[triage] DLL dialog quarantine refused for {owner}: {reason}")
            if not allowed or getattr(ctx,"_autodebug_retries",0)>=3:
                break
            _quarantine(ctx, allowed)
            print(f"[triage] auto-disabled DLL-dialog provider(s): {', '.join(allowed)}; "
                  f"snapshot: {snap}; restore: {modops_autodebug.restore_command(snap)}")
            ctx._autodebug_retries=getattr(ctx,"_autodebug_retries",0)+1
            owners=allowed
            dialog_culprits.extend(owners)
            enabled=[n for n in enabled if n not in owners]
            candidates=[n for n in candidates if n not in owners]
            first=attempt(enabled)
        if not first.get("crashed", True) and first.get("process_alive", False):
            verified = bool(first.get("verified", False))
            result={"status":"PASS" if verified else "BOOTED","culprits":[],
                    "verified":verified}
            if verified:
                _modops().write_json(last_good, {"enabled_mods":enabled,
                                                 "date":dt.datetime.now(dt.timezone.utc).isoformat()})
        elif first.get("reason") in ("MAIN_MENU_TIMEOUT", "MAIN_MENU_STALL_EXIT"):
            # A startup stall does not identify a culprit; retain its evidence.
            result={"status":"UNRESOLVED","culprits":[],"reason":first["reason"],
                    "stall":first.get("stall"),"evidence":first.get("crash") or {}}
        elif first.get("reason") in (
                "GAME_NOT_LAUNCHED", "DLL_DIALOG",
                "QA_DRIVER_UNVERIFIED", "SKYRIM_ALREADY_RUNNING",
                "DESKTOP_LEASE_LOST", "SKYRIM_OWNERSHIP_UNVERIFIED"):
            # Only a named dialog provider can be quarantined; report other
            # startup failures without launching again.
            result={"status":"UNRESOLVED","culprits":[],"reason":first["reason"],
                    "dialog":first.get("dlls"),
                    "evidence":first.get("crash") or {}}
        else:
            crash=first.get("crash") or {}
            result={"status":"UNRESOLVED","culprits":[],
                    "reason":first.get("reason","UNKNOWN"),
                    "suspects":crash.get("suspects") or {},
                    "candidate_mods":candidates,"evidence":crash,
                    "triage":first.get("triage")}
    finally:
        # Evidence-backed triage and named DLL dialog quarantines intentionally
        # change the enabled list; both remain disabled after this attempt.
        _set_mods(ctx, enabled)
        if original_plugins is not None:
            _modops().write_text(plugin_file, original_plugins)
        _sync_active_plugins_after_isolation(ctx)
        _modops().repair_active_masters(ctx)
    report={"schema":"modops.soak.v1","status":result["status"] if result else "ERROR",
            "result":result, "launches":launches,"max_launches":max_launches,
            "trace":trace,"qa_save":str(qa_save),"snapshot":str(snap),
            "restore_command": __import__("modops_autodebug").restore_command(snap),
            "dll_dialog_disabled":dialog_culprits,
            "triage_disabled":triage_culprits,
            "start_command":START_COMMAND,"formal_saves_loaded":False,
            "triage":(first.get("triage") if "first" in locals() else None),
            "automatic_retries":getattr(ctx,"_autodebug_retries",0)}
    _modops().write_json(ctx.profile_dir/"modops-soak.json",report)
    return report

