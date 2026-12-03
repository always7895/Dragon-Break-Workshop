"""F11: deleted navmeshes and deleted references (UDR) in the active load order, pure Python."""
from __future__ import annotations
import argparse, hashlib, json, mmap, os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from modops_conflicts import BASE_PLUGINS, PluginError, effective_load_order, iter_records, read_tes4, stat_sha256
from modops_refcount import _index_locations, active_plugins
from modops_shared import atomic_replace_bytes, read_json, read_json_or, write_json
SCHEMA, REPORT, CACHE, CACHE_SCHEMA = "modops.deleted-records.v1", "modops-deleted-records.json", "modops-deleted-records-cache.json", "modops.deleted-records-cache.v1"
DELETED_FLAG, NAVMESH, REFERENCES = 0x20, b"NAVM", frozenset((b"REFR", b"ACHR", b"PGRE"))
WATCHED, LIST_LIMIT, LOAD_ORDERS_KEPT, GATE_OK = REFERENCES | {NAVMESH}, 200, 4, ("PASS", "WARN")
XEDIT_NOT_RUN = {"status": "NOT_RUN", "reason": "the pinned SSEEdit runs only as a GUI through MO2 run; no headless Check for Errors is available to this gate"}
OFFICIAL_CLEAN_MASTERS = ("Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
QAC_ALLOWLIST = Path(__file__).resolve().parent.parent / "config" / "quick-auto-clean.json"
def qac_allowlist(path=QAC_ALLOWLIST):
    names = {n.casefold() for n in OFFICIAL_CLEAN_MASTERS}
    if not (path := Path(path)).is_file(): return names
    data = read_json(path)
    if not isinstance(entries := data.get("plugins") if isinstance(data, dict) else None, list): raise ValueError(f"{path.name}: plugins must be a list")
    for entry in entries:
        plugin = entry.get("plugin") if isinstance(entry, dict) else None
        if not isinstance(plugin, str) or not plugin.casefold().endswith((".esp", ".esm", ".esl")) or not str(entry.get("reason") or "").strip():
            raise ValueError(f"{path.name}: every entry needs a plugin file name and a reason")
        names.add(plugin.casefold())
    return names
def _key(origin, object_id): return f"{origin.casefold()}:{object_id:06X}"
def scan_plugin(path):
    path = Path(path)
    size, deleted, overrides, unresolved = path.stat().st_size, [], [], 0
    with path.open("rb") as handle:
        tes4 = read_tes4(handle, size)
        masters = tes4["masters"]
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as view:
            for _pos, tag, flags, form_id, _end, _dial in iter_records(view, size, tes4["start"]):
                if tag not in WATCHED: continue
                index, object_id = form_id >> 24, form_id & 0xFFFFFF
                if index < len(masters):
                    origin = masters[index]
                    overrides.append(_key(origin, object_id))
                elif index == len(masters): origin = path.name
                else:
                    unresolved += 1
                    continue
                if flags & DELETED_FLAG: deleted.append([tag.decode("ascii"), origin, f"{object_id:06X}", f"{form_id:08X}"])
    return {"masters": masters, "deleted": deleted, "overrides": overrides, "unresolved": unresolved}
def evaluate(scans, official=()):
    wanted = {_key(row[1], int(row[2], 16)) for _n, _p, scan in scans for row in scan["deleted"]}
    last = {}
    for index, (_n, _p, scan) in enumerate(scans):
        for key in scan["overrides"]:
            if key in wanted: last[key] = index
        for row in scan["deleted"]: last[_key(row[1], int(row[2], 16))] = index
    navmesh = {"winning_deleted": [], "overridden_deleted": [], "official_winning_deleted": []}
    official = {n.casefold() for n in official}
    udr, unresolved = {"winning": 0, "overridden": 0, "by_plugin": {}, "winning_sample": []}, {}
    for index, (name, provider, scan) in enumerate(scans):
        if scan.get("unresolved"): unresolved[name] = scan["unresolved"]
        for kind, origin, object_id, form_id in scan["deleted"]:
            winner = last[_key(origin, int(object_id, 16))]
            row = {"plugin": name, "provider": provider, "type": kind, "form_id": form_id, "origin": origin, "object_id": object_id}
            if winner != index: row["overridden_by"] = scans[winner][0]
            if kind == "NAVM": navmesh["overridden_deleted" if winner != index else "official_winning_deleted" if name.casefold() in official else "winning_deleted"].append(row)
            elif winner != index: udr["overridden"] += 1
            else:
                udr["winning"] += 1
                udr["by_plugin"][name] = udr["by_plugin"].get(name, 0) + 1
                if len(udr["winning_sample"]) < LIST_LIMIT: udr["winning_sample"].append(row)
    return {"navmesh": navmesh, "udr": udr, "unresolved_form_ids": unresolved}
def _implicit(ctx):
    try: return list(__import__("modops").implicit_game_plugins(ctx))
    except (AttributeError, ImportError, OSError, TypeError): return list(BASE_PLUGINS)
def load_order(ctx):
    profile = Path(ctx.profile_dir)
    if (names := active_plugins(profile)) is None: raise FileNotFoundError(f"plugins.txt missing in {profile}")
    game = Path(ctx.game) if getattr(ctx, "game", None) else None
    where = _index_locations(Path(ctx.mo2), profile, game / "Data" if game else None)
    implicit = _implicit(ctx)
    order = effective_load_order(list(dict.fromkeys([*implicit, *names])), {k: {"path": p, "provider": v} for k, (p, v) in where.items()}, implicit=implicit)
    return [(where[n.casefold()][0].name, where[n.casefold()][0], where[n.casefold()][1]) for n in order if n.casefold() in where], [n for n in names if n.casefold() not in where]
def _sha(path, stats):
    key, info = os.path.realpath(path), os.stat(path)
    if isinstance(row := stats.get(key), list) and row[:2] == [info.st_size, info.st_mtime_ns]: return row[2]
    stats[key] = [info.st_size, info.st_mtime_ns, digest := stat_sha256(path)]
    return digest
def _read_cache(path):
    data = read_json_or(Path(path), {}, encoding="utf-8")
    if not isinstance(data, dict) or data.get("schema") != CACHE_SCHEMA: data = {}
    return {"schema": CACHE_SCHEMA, "stat": dict(data.get("stat") or {}), "plugins": dict(data.get("plugins") or {}), "load_orders": dict(data.get("load_orders") or {})}
def _write(path, data, indent=None):
    atomic_replace_bytes(
        path,
        (json.dumps(data, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":")) + "\n").encode("utf-8"),
        make_parents=True,
    )
def _xedit_status(ctx):
    data = read_json_or(Path(cat), {}, encoding="utf-8") if (cat := getattr(ctx, "catalogue", None)) else {}
    return dict(XEDIT_NOT_RUN, catalogue_xedit_enabled=data.get("xedit", {}).get("enabled") if isinstance(data, dict) else None)
def run(ctx, *, cache_path=None, report_path=None, write=True):
    profile = Path(ctx.profile_dir)
    cache_path, report_path = Path(cache_path) if cache_path else profile / CACHE, Path(report_path) if report_path else profile / REPORT
    cache, (order, missing), official = _read_cache(cache_path), load_order(ctx), sorted(n.casefold() for n in _implicit(ctx))
    hashed, unreadable = [], []
    for name, path, provider in order:
        try: hashed.append((name, path, provider, _sha(path, cache["stat"])))
        except OSError as exc: unreadable.append({"plugin": name, "error": f"{type(exc).__name__}: {exc}"})
    identity = [SCHEMA, [[n.casefold(), d] for n, _p, _v, d in hashed], [m.casefold() for m in missing], [u["plugin"].casefold() for u in unreadable], official]
    order_hash = hashlib.sha256(json.dumps(identity).encode("utf-8")).hexdigest()
    scanned = reused = 0
    if isinstance(found := cache["load_orders"].get(order_hash), dict): result, state = found, "HIT"
    else:
        state, scans = "MISS", []
        for name, path, provider, digest in hashed:
            pkey = f"{name.casefold()}:{digest}"
            if isinstance(scan := cache["plugins"].get(pkey), dict): reused += 1
            else:
                try: scan = scan_plugin(path)
                except (OSError, ValueError, PluginError) as exc:
                    unreadable.append({"plugin": name, "error": f"{type(exc).__name__}: {exc}"})
                    continue
                cache["plugins"][pkey] = scan
                scanned += 1
            scans.append((name, provider, scan))
        result = evaluate(scans, official)
        result["unreadable"], result["plugins"] = unreadable, len(scans)
        cache["load_orders"] = {**dict(list(cache["load_orders"].items())[-(LOAD_ORDERS_KEPT - 1):]), order_hash: result}
    current, paths = {f"{n.casefold()}:{d}" for n, _p, _v, d in hashed}, {os.path.realpath(p) for _n, p, _v, _d in hashed}
    cache["plugins"], cache["stat"] = {k: v for k, v in cache["plugins"].items() if k in current}, {p: r for p, r in cache["stat"].items() if p in paths}
    navmesh, udr = result["navmesh"], result["udr"]
    status = "FAIL" if navmesh["winning_deleted"] else "UNVERIFIED" if result["unreadable"] or missing else "WARN" if udr["winning"] or navmesh["official_winning_deleted"] else "PASS"
    report = {"schema": SCHEMA, "status": status, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "load_order_hash": order_hash, "missing": missing,
              "cache": {"load_order": state, "plugins_scanned": scanned, "plugins_from_cache": reused}, "xedit_check_for_errors": _xedit_status(ctx),
              "rule": "FAIL: a deleted NAVM wins outside the official game plugins; official ones and winning deleted REFR/ACHR/PGRE are reported (WARN, never a gate); header flag 0x20, no xEdit", **result}
    if write:
        _write(cache_path, cache)
        write_json(report_path, report, indent=2, sort_keys=False)
    return report
def summary(report):
    nav = report["navmesh"]
    return f"[deleted] {report['status']}: winning deleted navmeshes {len(nav['winning_deleted'])} (official {len(nav['official_winning_deleted'])}, overridden {len(nav['overridden_deleted'])}); winning deleted references {report['udr']['winning']} (report only); load-order cache {report['cache']['load_order']}; xEdit Check for Errors {report['xedit_check_for_errors']['status']}"
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for opt, req in (("--mo2", True), ("--profile", True), ("--game", False), ("--cache", True), ("--output", True)):
        ap.add_argument(opt, type=Path, required=req, default=None if not req else ...)
    args = ap.parse_args(argv)
    report = run(SimpleNamespace(mo2=args.mo2, profile_dir=args.profile, game=args.game, catalogue=None), cache_path=args.cache, report_path=args.output)
    print(summary(report))
    for row in report["navmesh"]["winning_deleted"]: print(f"  FAIL {row['plugin']}: deleted NAVM {row['form_id']} ({row['origin']} {row['object_id']})")
    for plugin, count in sorted(report["udr"]["by_plugin"].items(), key=lambda kv: -kv[1])[:20]: print(f"  WARN {plugin}: {count} winning deleted reference(s)")
    return 1 if report["status"] == "FAIL" else 0
if __name__ == "__main__": raise SystemExit(main())
