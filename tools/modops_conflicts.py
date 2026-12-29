"""Offline MO2 conflicts and the shared TES4/GRUP/subrecord walkers."""
import heapq, os
from collections import defaultdict
from pathlib import Path
from modops_shared import (
    ag, ap, ap_d, cf, cfeq, cfin, cfne, gcf, glist, hash_file, is_text, jc, llt, lne, mk, nany, nisd, nx, sitems, sk,
    slcf, sub2, uniq, vapp, veq, vno, vp,
)
from modops_vfs_engine import (BASE_PLUGINS, COMPRESSED, GENERATOR_PLUGIN_NAMES, GENERATOR_RECEIPTS, MAX_GROUP_DEPTH, PluginError, _plugin_masters, decompress_record,
    effective_load_order, generator_owners, hoisted_plugins, is_foreign_generator_output, is_master_plugin, iter_records, iter_subrecords, load_order_problems,
    ordered_mods, pack_grup, pack_record, pack_subrecord, plugin_paths, plugin_records, profile_mods, read_plugin_list, read_tes4, resolve_formid, scan_plugins,
    stat_sha256)
def priority_order(names, rules):
    names, skipped, out = list(names), [], []
    if lne(identities := {n.casefold(): n for n in names}, len(names)): raise ValueError("duplicate modlist names")
    predecessors = {n: set() for n in names}
    pos = {n: i for i, n in enumerate(names)}
    for row in rules:
        if (target := identities.get(gcf(row, "name"))) is None: continue
        for key in ("after", "before"):
            if is_text(declared := glist(row, key)): raise ValueError("after/before must be a list")
            for nb in declared:
                if (ref := identities.get(cf(nb))) is None: ap_d(skipped, 'name reference rule', target, nb, key)
                else: predecessors[target if key == "after" else ref].add(ref if key == "after" else target)
    indeg = {n: len(needs) for n, needs in predecessors.items()}
    succ = defaultdict(list)
    for target, needs in predecessors.items():
        for req in needs: vapp(succ, req, target)
    heap = [(pos[n], n) for n in names if veq(indeg, n, 0)]
    heapq.heapify(heap)
    while heap:
        _, item = heapq.heappop(heap)
        out.append(item)
        for nxt in succ[item]:
            indeg[nxt] -= 1
            if veq(indeg, nxt, 0): heapq.heappush(heap, (pos[nxt], nxt))
    if lne(out, len(names)): raise ValueError("catalogue after/before priority cycle")
    return out, skipped
def scan_files(mods, ordered, expected_winners=None):
    expected_winners = {slcf(str(k)): v for k, v in (expected_winners or {}).items()}
    seen = defaultdict(list)
    for name in ordered:
        if nisd(folder := mods / name): continue
        stack = [(str(folder), "")]
        while stack:
            top, prefix = stack.pop()
            try:
                with os.scandir(top) as it: items = sk(it, ag('name'))
            except OSError: continue
            for e in items:
                if e.is_symlink(): continue
                if e.is_dir(): ap(stack, e.path, f"{prefix}{e.name}/")
                elif e.is_file() and (rel := f"{prefix}{e.name}") not in (".modops-install.json", ".modops-generate.json", "meta.ini"): vapp(seen,
                        rel.casefold(), (name, rel))
    conflicts = []
    for key, owners in sitems(seen):
        if llt(distinct := uniq((n for n, _ in owners)), 2): continue
        expected = expected_winners.get(key)
        winner = distinct[-1]
        conflicts.append(mk('file winner losers expected_winner unexpected',
            sub2(owners, -1, 1), winner, distinct[:-1], expected, bool(expected and cf(expected) != winner.casefold()),
        ))
    return conflicts
def generator_ownership_problems(mo2, enabled_lowest_first, generated=()):
    owners = generator_owners(Path(mo2, "mods"), generated=generated)
    enabled_keys = {m.casefold() for m in enabled_lowest_first}
    problems = []
    for key, winner in sorted(plugin_paths(Path(mo2), None, enabled_lowest_first).items()):
        if key not in owners or vno(winner, "provider") or nany((cfin(m, enabled_keys) for m in owners[key])): continue
        mod = winner["provider"]
        if (match := nx((m for m in owners[key] if cfeq(m,
                mod.casefold())))) is None: problems.append('{} is won by {}, not by its generator ({})'.format(winner['name'], mod, jc(sorted(owners[key]))))
        elif sub2(owners, key, match) and cfne(hash_file(vp(winner, "path")),
                sub2(owners, key, match).casefold()): problems.append('{} in {} differs from its receipt hash'.format(winner['name'], mod))
    return problems
