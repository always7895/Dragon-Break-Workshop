"""F11: deleted navmeshes and deleted references (UDR) in the active load order, pure Python.

Only TES4/GRUP/record headers are read (modops_conflicts.read_tes4 / iter_records): Deleted is
record header flag 0x20, so no record body is read or decompressed and xEdit is never run.

Per-plugin results are cached by the plugin's casefolded file name and SHA-256 (a scan records the
file name as the origin of the plugin's own forms; the SHA-256 itself is reused while path, size and
mtime are unchanged); the load-order result is cached by a hash of the ordered
(plugin, SHA-256) list. A deleted NAVM that wins (no later plugin carries the same form) is FAIL,
except in an official game plugin (base masters and Skyrim.ccc creations, as the engine loads them
implicitly): those ship with the game, no mod tool can change them, so they are reported only.
A winning deleted REFR/ACHR/PGRE is reported as WARN and never fails go.

xEdit "Check for Errors" is not run: the pinned SSEEdit is a GUI program that the toolkit only
starts through `ModOrganizer.exe run` (modops_xedit.check_generated_plugin), so it cannot run
headless here. The report says NOT_RUN instead of claiming a result.

QuickAutoClean allowlist: the official DLC masters plus config/quick-auto-clean.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mmap
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from modops_conflicts import BASE_PLUGINS, PluginError, effective_load_order, iter_records, read_tes4
from modops_refcount import _index_locations, active_plugins
from modops_shared import atomic_replace_bytes, hash_file

SCHEMA = "modops.deleted-records.v1"
REPORT = "modops-deleted-records.json"
CACHE = "modops-deleted-records-cache.json"
CACHE_SCHEMA = "modops.deleted-records-cache.v1"
DELETED_FLAG = 0x20
NAVMESH = b"NAVM"
REFERENCES = frozenset((b"REFR", b"ACHR", b"PGRE"))
WATCHED = REFERENCES | {NAVMESH}
LIST_LIMIT = 200
LOAD_ORDERS_KEPT = 4
GATE_OK = ("PASS", "WARN")
XEDIT_NOT_RUN = {"status": "NOT_RUN",
                 "reason": "the pinned SSEEdit runs only as a GUI through MO2 run; no headless "
                           "Check for Errors is available to this gate"}
# QuickAutoClean may touch these masters (when an MO2 mod provides them) and the vetted config list.
OFFICIAL_CLEAN_MASTERS = ("Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
QAC_ALLOWLIST = Path(__file__).resolve().parent.parent / "config" / "quick-auto-clean.json"


def qac_allowlist(path=QAC_ALLOWLIST):
    """Casefolded plugin names QuickAutoClean may clean. Each config entry needs a reason."""
    names = {name.casefold() for name in OFFICIAL_CLEAN_MASTERS}
    path = Path(path)
    if not path.is_file():
        return names
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    entries = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError(f"{path.name}: plugins must be a list")
    for entry in entries:
        plugin = entry.get("plugin") if isinstance(entry, dict) else None
        if (not isinstance(plugin, str) or not plugin.casefold().endswith((".esp", ".esm", ".esl"))
                or not str(entry.get("reason") or "").strip()):
            raise ValueError(f"{path.name}: every entry needs a plugin file name and a reason")
        names.add(plugin.casefold())
    return names


def _key(origin, object_id):
    return f"{origin.casefold()}:{object_id:06X}"


def scan_plugin(path):
    """Deleted and overriding watched records of one plugin, from record headers only.

    deleted: [type, origin plugin, object id, raw FormID] for each watched record with flag 0x20.
    overrides: keys of every watched record whose form comes from a master (it replaces an
    earlier plugin's record), deleted or not. unresolved counts FormIDs past the master list."""
    path = Path(path)
    size = path.stat().st_size
    deleted, overrides, unresolved = [], [], 0
    with path.open("rb") as handle:
        tes4 = read_tes4(handle, size)
        masters = tes4["masters"]
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as view:
            for _pos, tag, flags, form_id, _end, _dial in iter_records(view, size, tes4["start"]):
                if tag not in WATCHED:
                    continue
                index, object_id = form_id >> 24, form_id & 0xFFFFFF
                if index < len(masters):
                    origin = masters[index]
                    overrides.append(_key(origin, object_id))
                elif index == len(masters):
                    origin = path.name
                else:
                    unresolved += 1
                    continue
                if flags & DELETED_FLAG:
                    deleted.append([tag.decode("ascii"), origin, f"{object_id:06X}", f"{form_id:08X}"])
    return {"masters": masters, "deleted": deleted, "overrides": overrides, "unresolved": unresolved}


def evaluate(scans, official=()):
    """scans: [(plugin, provider, scan)] in load order. A deleted form wins when no later plugin
    carries a record for the same form."""
    wanted = {_key(row[1], int(row[2], 16)) for _n, _p, scan in scans for row in scan["deleted"]}
    last = {}
    for index, (_name, _provider, scan) in enumerate(scans):
        for key in scan["overrides"]:
            if key in wanted:
                last[key] = index
        for row in scan["deleted"]:
            last[_key(row[1], int(row[2], 16))] = index
    navmesh = {"winning_deleted": [], "overridden_deleted": [], "official_winning_deleted": []}
    official = {name.casefold() for name in official}
    udr = {"winning": 0, "overridden": 0, "by_plugin": {}, "winning_sample": []}
    unresolved = {}
    for index, (name, provider, scan) in enumerate(scans):
        if scan.get("unresolved"):
            unresolved[name] = scan["unresolved"]
        for kind, origin, object_id, form_id in scan["deleted"]:
            winner = last[_key(origin, int(object_id, 16))]
            row = {"plugin": name, "provider": provider, "type": kind, "form_id": form_id,
                   "origin": origin, "object_id": object_id}
            if winner != index:
                row["overridden_by"] = scans[winner][0]
            if kind == NAVMESH.decode("ascii"):
                if winner != index:
                    navmesh["overridden_deleted"].append(row)
                elif name.casefold() in official:
                    navmesh["official_winning_deleted"].append(row)
                else:
                    navmesh["winning_deleted"].append(row)
            elif winner != index:
                udr["overridden"] += 1
            else:
                udr["winning"] += 1
                udr["by_plugin"][name] = udr["by_plugin"].get(name, 0) + 1
                if len(udr["winning_sample"]) < LIST_LIMIT:
                    udr["winning_sample"].append(row)
    return {"navmesh": navmesh, "udr": udr, "unresolved_form_ids": unresolved}


def _implicit(ctx):
    try:
        from modops import implicit_game_plugins
        return list(implicit_game_plugins(ctx))
    except (AttributeError, ImportError, OSError, TypeError):
        return list(BASE_PLUGINS)


def load_order(ctx):
    """([(plugin, path, provider)] in engine order, active plugins.txt rows that are not visible)."""
    profile = Path(ctx.profile_dir)
    names = active_plugins(profile)
    if names is None:
        raise FileNotFoundError(f"plugins.txt missing in {profile}")
    game = Path(ctx.game) if getattr(ctx, "game", None) else None
    where = _index_locations(Path(ctx.mo2), profile, game / "Data" if game else None)
    implicit = _implicit(ctx)
    listed, seen = [], set()
    for name in [*implicit, *names]:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            listed.append(name)
    visible = {key: {"path": path, "provider": provider} for key, (path, provider) in where.items()}
    order = effective_load_order(listed, visible, implicit=implicit)
    missing = [name for name in names if name.casefold() not in where]
    rows = [(where[n.casefold()][0].name, where[n.casefold()][0], where[n.casefold()][1])
            for n in order if n.casefold() in where]
    return rows, missing


def _sha(path, stats):
    key = os.path.realpath(path)  # one entry per file whether reached by 8.3 or long path
    info = os.stat(path)
    row = stats.get(key)
    if isinstance(row, list) and row[:2] == [info.st_size, info.st_mtime_ns]:
        return row[2]
    digest = hash_file(path)
    stats[key] = [info.st_size, info.st_mtime_ns, digest]
    return digest


def _read_cache(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or data.get("schema") != CACHE_SCHEMA:
        data = {}
    return {"schema": CACHE_SCHEMA, "stat": dict(data.get("stat") or {}),
            "plugins": dict(data.get("plugins") or {}),
            "load_orders": dict(data.get("load_orders") or {})}


def _write(path, data, indent=None):
    text = json.dumps(data, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"))
    atomic_replace_bytes(Path(path), (text + "\n").encode("utf-8"), make_parents=True)


def _xedit_status(ctx):
    catalogue = getattr(ctx, "catalogue", None)
    try:
        enabled = json.loads(Path(catalogue).read_text(encoding="utf-8")).get("xedit", {}).get("enabled")
    except (OSError, ValueError, TypeError, AttributeError):
        enabled = None
    return dict(XEDIT_NOT_RUN, catalogue_xedit_enabled=enabled)


def run(ctx, *, cache_path=None, report_path=None, write=True):
    """Scan the active load order of ctx.profile_dir; writes the report and the cache unless
    write=False. Returns the report."""
    profile = Path(ctx.profile_dir)
    cache_path = Path(cache_path) if cache_path else profile / CACHE
    report_path = Path(report_path) if report_path else profile / REPORT
    cache = _read_cache(cache_path)
    order, missing = load_order(ctx)
    official = sorted(name.casefold() for name in _implicit(ctx))
    hashed, unreadable = [], []
    for name, path, provider in order:
        try:
            hashed.append((name, path, provider, _sha(path, cache["stat"])))
        except OSError as exc:
            unreadable.append({"plugin": name, "error": f"{type(exc).__name__}: {exc}"})
    identity = [SCHEMA, [[n.casefold(), digest] for n, _p, _v, digest in hashed],
                [m.casefold() for m in missing], [u["plugin"].casefold() for u in unreadable], official]
    order_hash = hashlib.sha256(json.dumps(identity).encode("utf-8")).hexdigest()
    found = cache["load_orders"].get(order_hash)
    scanned = reused = 0
    if isinstance(found, dict):
        result = found
        state = "HIT"
    else:
        state = "MISS"
        scans = []
        for name, path, provider, digest in hashed:
            plugin_key = f"{name.casefold()}:{digest}"
            scan = cache["plugins"].get(plugin_key)
            if isinstance(scan, dict):
                reused += 1
            else:
                try:
                    scan = scan_plugin(path)
                except (OSError, ValueError, PluginError) as exc:
                    unreadable.append({"plugin": name, "error": f"{type(exc).__name__}: {exc}"})
                    continue
                cache["plugins"][plugin_key] = scan
                scanned += 1
            scans.append((name, provider, scan))
        result = evaluate(scans, official)
        result["unreadable"] = unreadable
        result["plugins"] = len(scans)
        cache["load_orders"] = dict(list(cache["load_orders"].items())[-(LOAD_ORDERS_KEPT - 1):])
        cache["load_orders"][order_hash] = result
    current = {f"{name.casefold()}:{digest}" for name, _p, _v, digest in hashed}
    cache["plugins"] = {key: scan for key, scan in cache["plugins"].items() if key in current}
    paths = {os.path.realpath(path) for _n, path, _v, _d in hashed}
    cache["stat"] = {p: row for p, row in cache["stat"].items() if p in paths}
    navmesh, udr = result["navmesh"], result["udr"]
    if navmesh["winning_deleted"]:
        status = "FAIL"
    elif result["unreadable"] or missing:
        status = "UNVERIFIED"
    elif udr["winning"] or navmesh["official_winning_deleted"]:
        status = "WARN"
    else:
        status = "PASS"
    report = {"schema": SCHEMA, "status": status,
              "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "load_order_hash": order_hash, "missing": missing,
              "cache": {"load_order": state, "plugins_scanned": scanned, "plugins_from_cache": reused},
              "xedit_check_for_errors": _xedit_status(ctx),
              "rule": "FAIL: a deleted NAVM wins outside the official game plugins; official ones and "
                      "winning deleted REFR/ACHR/PGRE are reported (WARN, never a gate); header flag "
                      "0x20, no xEdit", **result}
    if write:
        _write(cache_path, cache)
        _write(report_path, report, indent=2)
    return report


def summary(report):
    nav = report["navmesh"]
    return (f"[deleted] {report['status']}: winning deleted navmeshes {len(nav['winning_deleted'])} "
            f"(official {len(nav['official_winning_deleted'])}, overridden {len(nav['overridden_deleted'])}); "
            f"winning deleted references {report['udr']['winning']} (report only); load-order cache "
            f"{report['cache']['load_order']}; xEdit Check for Errors "
            f"{report['xedit_check_for_errors']['status']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mo2", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True,
                        help="profile directory holding plugins.txt and modlist.txt")
    parser.add_argument("--game", type=Path, default=None, help="game folder (holds Data)")
    parser.add_argument("--cache", type=Path, required=True, help="cache file (written)")
    parser.add_argument("--output", type=Path, required=True, help="report file (written)")
    args = parser.parse_args(argv)
    ctx = SimpleNamespace(mo2=args.mo2, profile_dir=args.profile, game=args.game, catalogue=None)
    report = run(ctx, cache_path=args.cache, report_path=args.output)
    print(summary(report))
    for row in report["navmesh"]["winning_deleted"]:
        print(f"  FAIL {row['plugin']}: deleted NAVM {row['form_id']} ({row['origin']} {row['object_id']})")
    for plugin, count in sorted(report["udr"]["by_plugin"].items(), key=lambda kv: -kv[1])[:20]:
        print(f"  WARN {plugin}: {count} winning deleted reference(s)")
    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
