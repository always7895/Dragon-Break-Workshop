"""Read-only placed-reference count across the active load order (E12).

Counts header-level placed-reference records (see COUNTED_TYPES) in each active
plugin's winning file. Reports spec_count (temporary refs, persistent flag 0x400 off,
in plugins that are neither ESM-flagged nor .esl) and total (all counted records,
context only). Neither is the runtime handle count. Record bodies are never read.
The counting rule is NOT verified against an upstream xEdit source (see SOURCE
below); F2 still gates on it: spec_count at or above FAIL_THRESHOLD is FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from modops_conflicts import ordered_mods, read_tes4, iter_records

# Placed-reference signatures; subset of the reference types skipped by modops_conflict_patch.SKIP_TYPES.
COUNTED_TYPES = frozenset({b"REFR", b"ACHR", b"PGRE", b"PMIS", b"PHZD",
                           b"PARW", b"PBAR", b"PBEA", b"PCON", b"PFLA"})
FAIL_THRESHOLD = 800_000
TOP_N = 20
# No verified upstream source for the counting rule: see RESULT-E12.md.
SOURCE = {"verified": False, "repository": "TES5Edit/TES5Edit", "commit": None,
          "file": None, "lines": None, "note": "Count Loaded Refs.pas is absent at the pinned commit "
          "081cd8672bd366306eaafbbc8771f3a72c6cea7a; no counting rule was verified."}
ESM_FLAG = 0x1
ESL_FLAG = 0x200
PERSISTENT_FLAG = 0x400


def verdict(total):
    """FAIL at or above the threshold, else REPORT. The count rule is unverified (SOURCE), so a
    count below the threshold is a report, never a PASS."""
    return "FAIL" if total >= FAIL_THRESHOLD else "REPORT"


def active_plugins(profile_dir: Path):
    """Enabled plugin names from plugins.txt in load order; '*' marks enabled."""
    path = profile_dir / "plugins.txt"
    if not path.is_file():
        return None
    names = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("*") and line[1:].strip():
            names.append(line[1:].strip())
    return names


def _index_locations(mo2: Path, profile_dir: Path, game_data: Path | None):
    """Map casefolded plugin name to (path, provider); the highest-priority provider wins."""
    where = {}
    if game_data and game_data.is_dir():
        for path in game_data.iterdir():
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                where[path.name.casefold()] = (path, "<game Data>")
    for mod in ordered_mods(profile_dir):
        folder = mo2 / "mods" / mod
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                where[path.name.casefold()] = (path, mod)
    overwrite = mo2 / "overwrite"
    if overwrite.is_dir():
        for path in overwrite.iterdir():
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                where[path.name.casefold()] = (path, "overwrite")
    return where


def count_plugin(path: Path):
    """Return (all counts, temporary counts, flags) by signature for one plugin; headers only.

    Temporary means the record header lacks PERSISTENT_FLAG (0x400)."""
    size = path.stat().st_size
    with path.open("rb") as f:
        tes4 = read_tes4(f, size)
        everything, temporary = {}, {}
        for _pos, tag, flags, _form_id, _end, _dial in iter_records(f, size, tes4["start"]):
            if tag in COUNTED_TYPES:
                name = tag.decode("ascii")
                everything[name] = everything.get(name, 0) + 1
                if not flags & PERSISTENT_FLAG:
                    temporary[name] = temporary.get(name, 0) + 1
    return everything, temporary, tes4["flags"]


def count_refs(mo2: Path, profile_dir: Path, game_data: Path | None = None, implicit=()):
    """`implicit`: plugins the engine loads without a plugins.txt row (base masters, Skyrim.ccc
    creations); those not listed are counted ahead of the listed ones."""
    names = active_plugins(profile_dir)
    if names is not None and implicit:
        listed = {n.casefold() for n in names}
        names = [n for n in implicit if n.casefold() not in listed] + names
    if names is None:
        return {"status": "REPORT", "error": "NO_PLUGINS_TXT", "spec_count": 0, "total": 0,
                "top": [], "source": SOURCE, "plugins": 0, "unreadable": []}
    where = _index_locations(mo2, profile_dir, game_data)
    rows, unreadable, missing = [], [], []
    total = spec = 0
    for name in names:
        hit = where.get(name.casefold())
        if hit is None:
            missing.append(name)
            continue
        path, provider = hit
        try:
            everything, temporary, flags = count_plugin(path)
        except (OSError, ValueError) as exc:  # PluginError subclasses ValueError
            unreadable.append({"plugin": name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        esm = bool(flags & ESM_FLAG)
        master = esm or path.suffix.lower() == ".esl"  # .esl is treated as a master
        total += sum(everything.values())
        # Spec population: temporary placed refs in plugins that are neither ESM nor .esl.
        contribution = 0 if master else sum(temporary.values())
        spec += contribution
        rows.append({"plugin": path.name, "provider": provider, "count": contribution,
                     "total": sum(everything.values()), "temporary": sum(temporary.values()),
                     "by_type": temporary, "esm": esm, "esl": bool(flags & ESL_FLAG)})
    spec_rows = sorted((r for r in rows if r["count"]),
                       key=lambda r: (-r["count"], r["plugin"].casefold()))
    return {"status": verdict(spec), "spec_count": spec, "spec_threshold": FAIL_THRESHOLD,
            "total": total, "plugins": len(rows), "top": spec_rows[:TOP_N],
            "missing": missing, "unreadable": unreadable, "source": SOURCE,
            "label": ("spec_count = temporary placed refs in plugins that are neither ESM-flagged "
                      "nor .esl; total = every counted record in all active plugins (context only). "
                      "Neither is the runtime handle count."),
            "rule": {"types": sorted(t.decode("ascii") for t in COUNTED_TYPES),
                     "spec": "temporary (0x400 off) in plugins without ESM flag 0x1 and not .esl",
                     "top_ranks": "spec_count contribution per plugin"}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mo2", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True,
                        help="profile directory holding plugins.txt and modlist.txt")
    parser.add_argument("--game-data", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = count_refs(args.mo2, args.profile, args.game_data)
    if args.json:
        json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
    else:
        print(f"status={result['status']} spec_count={result['spec_count']} "
              f"total={result['total']} plugins={result['plugins']}")
        print(result.get("label", result.get("error", "")))
        for row in result["top"]:
            print(f"{row['count']:>9} {row['plugin']} [{row['provider']}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
