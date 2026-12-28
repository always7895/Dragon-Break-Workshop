"""Offline MO2 conflicts and the shared TES4/GRUP/subrecord walkers."""
import heapq, os
from collections import defaultdict
from pathlib import Path
from modops_shared import hash_file
from modops_vfs_engine import (BASE_PLUGINS, COMPRESSED, GENERATOR_PLUGIN_NAMES, GENERATOR_RECEIPTS, MAX_GROUP_DEPTH, PluginError, _plugin_masters, decompress_record,
    effective_load_order, generator_owners, hoisted_plugins, is_foreign_generator_output, is_master_plugin, iter_records, iter_subrecords, load_order_problems,
    ordered_mods, pack_grup, pack_record, pack_subrecord, plugin_paths, plugin_records, profile_mods, read_plugin_list, read_tes4, resolve_formid, scan_plugins,
    stat_sha256)
def priority_order(names, rules):
    names, skipped, out = list(names), [], []
    if len(identities := {n.casefold(): n for n in names}) != len(names): raise ValueError("duplicate modlist names")
    predecessors = {n: set() for n in names}
    pos = {n: i for i, n in enumerate(names)}
    for row in rules:
        if (target := identities.get(str(row.get("name", "")).casefold())) is None: continue
        for key in ("after", "before"):
            if isinstance(declared := row.get(key) or [], str): raise ValueError("after/before must be a list")
            for nb in declared:
                if (ref := identities.get(str(nb).casefold())) is None: skipped.append({"name": target, "reference": nb, "rule": key})
                else: predecessors[target if key == "after" else ref].add(ref if key == "after" else target)
    indeg = {n: len(needs) for n, needs in predecessors.items()}
    succ = defaultdict(list)
    for target, needs in predecessors.items():
        for req in needs: succ[req].append(target)
    heap = [(pos[n], n) for n in names if indeg[n] == 0]
    heapq.heapify(heap)
    while heap:
        _, item = heapq.heappop(heap)
        out.append(item)
        for nxt in succ[item]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0: heapq.heappush(heap, (pos[nxt], nxt))
    if len(out) != len(names): raise ValueError("catalogue after/before priority cycle")
    return out, skipped
def scan_files(mods, ordered, expected_winners=None):
    expected_winners = {str(k).replace("\\", "/").casefold(): v for k, v in (expected_winners or {}).items()}
    seen = defaultdict(list)
    for name in ordered:
        if not (folder := mods / name).is_dir(): continue
        stack = [(str(folder), "")]
        while stack:
            top, prefix = stack.pop()
            try:
                with os.scandir(top) as it: items = sorted(it, key=lambda e: e.name)
            except OSError: continue
            for e in items:
                if e.is_symlink(): continue
                if e.is_dir(): stack.append((e.path, f"{prefix}{e.name}/"))
                elif e.is_file() and (rel := f"{prefix}{e.name}") not in (".modops-install.json", ".modops-generate.json", "meta.ini"): seen[rel.casefold()].append((name, rel))
    conflicts = []
    for key, owners in sorted(seen.items()):
        if len(distinct := list(dict.fromkeys(n for n, _ in owners))) < 2: continue
        expected = expected_winners.get(key)
        winner = distinct[-1]
        conflicts.append({"file": owners[-1][1], "winner": winner, "losers": distinct[:-1], "expected_winner": expected, "unexpected": bool(expected and str(expected).casefold() != winner.casefold())})
    return conflicts
def generator_ownership_problems(mo2, enabled_lowest_first, generated=()):
    owners = generator_owners(Path(mo2) / "mods", generated=generated)
    enabled_keys = {m.casefold() for m in enabled_lowest_first}
    problems = []
    for key, winner in sorted(plugin_paths(Path(mo2), None, enabled_lowest_first).items()):
        if key not in owners or winner["provider"] is None or not any(m.casefold() in enabled_keys for m in owners[key]): continue
        mod = winner["provider"]
        if (match := next((m for m in owners[key] if m.casefold() == mod.casefold()), None)) is None: problems.append(f"{winner['name']} is won by {mod}, not by its generator ({', '.join(sorted(owners[key]))})")
        elif owners[key][match] and hash_file(Path(winner["path"])).casefold() != owners[key][match].casefold(): problems.append(f"{winner['name']} in {mod} differs from its receipt hash")
    return problems
