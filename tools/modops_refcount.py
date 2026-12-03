"""Read-only placed-reference count across the active load order (E12)."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from modops_conflicts import ESM_FLAG, PLUGIN_EXTS, iter_records, ordered_mods, plugin_paths, read_plugin_list, read_tes4
COUNTED_TYPES = frozenset({b"REFR", b"ACHR", b"PGRE", b"PMIS", b"PHZD", b"PARW", b"PBAR", b"PBEA", b"PCON", b"PFLA"})
FAIL_THRESHOLD, TOP_N, ESL_FLAG, PERSISTENT_FLAG = 800_000, 20, 0x200, 0x400
SOURCE = {"verified": False, "repository": "TES5Edit/TES5Edit", "commit": None, "file": None, "lines": None,
          "note": "Count Loaded Refs.pas is absent at the pinned commit 081cd8672bd366306eaafbbc8771f3a72c6cea7a; no counting rule was verified."}
def verdict(total): return "FAIL" if total >= FAIL_THRESHOLD else "REPORT"
def active_plugins(profile_dir: Path): return read_plugin_list(p, active_only=True) if (p := profile_dir / "plugins.txt").is_file() else None
def _index_locations(mo2: Path, profile_dir: Path, game_data: Path | None):
    game = game_data.parent if game_data and game_data.name.casefold() == "data" else None
    where = {}
    if game_data and game is None and game_data.is_dir():
        for p in sorted(game_data.iterdir()):
            if p.is_file() and p.suffix.lower() in PLUGIN_EXTS: where[p.name.casefold()] = (p, "<game Data>")
    for k, item in plugin_paths(mo2, game, ordered_mods(profile_dir)).items(): where[k] = (item["path"], item["provider"] or "<game Data>")
    if (ow := mo2 / "overwrite").is_dir():
        for p in ow.iterdir():
            if p.is_file() and p.suffix.lower() in PLUGIN_EXTS: where[p.name.casefold()] = (p, "overwrite")
    return where
def count_plugin(path: Path):
    size = path.stat().st_size
    with path.open("rb") as f:
        tes4 = read_tes4(f, size)
        everything, temporary = {}, {}
        for _pos, tag, flags, _fid, _end, _dial in iter_records(f, size, tes4["start"]):
            if tag in COUNTED_TYPES:
                name = tag.decode("ascii")
                everything[name] = everything.get(name, 0) + 1
                if not flags & PERSISTENT_FLAG: temporary[name] = temporary.get(name, 0) + 1
    return everything, temporary, tes4["flags"]
def count_refs(mo2: Path, profile_dir: Path, game_data: Path | None = None, implicit=()):
    names = active_plugins(profile_dir)
    if names is not None and implicit:
        listed = {n.casefold() for n in names}
        names = [n for n in implicit if n.casefold() not in listed] + names
    if names is None: return {"status": "REPORT", "error": "NO_PLUGINS_TXT", "spec_count": 0, "total": 0, "top": [], "source": SOURCE, "plugins": 0, "unreadable": []}
    where, rows, unreadable, missing, total, spec = _index_locations(mo2, profile_dir, game_data), [], [], [], 0, 0
    for name in names:
        if (hit := where.get(name.casefold())) is None:
            missing.append(name)
            continue
        path, provider = hit
        try: everything, temporary, flags = count_plugin(path)
        except (OSError, ValueError) as exc:
            unreadable.append({"plugin": name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        esm = bool(flags & ESM_FLAG)
        contrib = 0 if (esm or path.suffix.lower() == ".esl") else sum(temporary.values())
        total += sum(everything.values())
        spec += contrib
        rows.append({"plugin": path.name, "provider": provider, "count": contrib, "total": sum(everything.values()), "temporary": sum(temporary.values()), "by_type": temporary, "esm": esm, "esl": bool(flags & ESL_FLAG)})
    spec_rows = sorted((r for r in rows if r["count"]), key=lambda r: (-r["count"], r["plugin"].casefold()))
    return {"status": verdict(spec), "spec_count": spec, "spec_threshold": FAIL_THRESHOLD, "total": total, "plugins": len(rows), "top": spec_rows[:TOP_N], "missing": missing, "unreadable": unreadable, "source": SOURCE,
            "label": "spec_count = temporary placed refs in plugins that are neither ESM-flagged nor .esl; total = every counted record in all active plugins (context only). Neither is the runtime handle count.",
            "rule": {"types": sorted(t.decode("ascii") for t in COUNTED_TYPES), "spec": "temporary (0x400 off) in plugins without ESM flag 0x1 and not .esl", "top_ranks": "spec_count contribution per plugin"}}
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mo2", type=Path, required=True)
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--game-data", type=Path, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = count_refs(args.mo2, args.profile, args.game_data)
    if args.json:
        json.dump(res, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
    else:
        print(f"status={res['status']} spec_count={res['spec_count']} total={res['total']} plugins={res['plugins']}\n{res.get('label', res.get('error', ''))}")
        for row in res["top"]: print(f"{row['count']:>9} {row['plugin']} [{row['provider']}]")
    return 0
if __name__ == "__main__": raise SystemExit(main())
