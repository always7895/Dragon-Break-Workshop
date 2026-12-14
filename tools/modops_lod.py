"""LOD output status and the post-LOD gates (F5)."""
from __future__ import annotations
from pathlib import Path
from modops_shared import active_plugins_list, read_json_or
from modops_tool_engine import PLUGIN_SUFFIXES
LOD_ESM, LOD_ESP, OCCLUSION = "dyndolod.esm", "dyndolod.esp", "occlusion.esp"
LOD_PLUGIN_KEYS = (LOD_ESM, LOD_ESP, OCCLUSION)
LOD_TAIL_PREFIXES = ("modops - conflict patch", "modops - cht fill", "modops - face forward", "modops - classic mcm globals")
GATES_FILE, GATES_SCHEMA = "modops-lod-gates.json", "modops.lod-gates.v1"
def _os_list(fn):
    try: return fn()
    except OSError: return []
def _plugins(folder: Path): return _os_list(lambda: [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES])
def _matches(name: str, base: str) -> bool:
    low, base = name.casefold(), base.casefold()
    return low == base or low.startswith(base + " - ")
def _read_json(path):
    raw = read_json_or(Path(path), {})
    return raw if isinstance(raw, dict) else {}
def _stamp(folder: Path):
    stamps = [p.stat().st_mtime for p in _plugins(folder)]
    if stamps: return stamps
    files = _os_list(lambda: [p.stat().st_mtime for p in folder.rglob("*") if p.is_file()])
    return [max(files)] if files else []
def lod_status(mods_dir: Path, enabled_mods, spec):
    spec = spec or {}
    bases = [str(n) for n in spec.get("outputs", [])]
    folders = _os_list(lambda: [p.name for p in mods_dir.iterdir() if p.is_dir()])
    present = sorted(n for n in folders if any(_matches(n, b) for b in bases))
    skip = {n.casefold() for n in present} | {b.casefold() for b in bases}
    stamps = [t for name in present for t in _stamp(mods_dir / name)]
    result = {"mode": spec.get("mode", "owner-run"), "outputs": present, "newer": [], "steps": list(spec.get("steps", []))}
    if not present or not stamps: return dict(result, status="MISSING")
    oldest = min(stamps)
    result["newer"] = [m for m in enabled_mods if m.casefold() not in skip and any(p.stat().st_mtime > oldest for p in _plugins(mods_dir / m))]
    return dict(result, status="STALE" if result["newer"] else "CURRENT")
def place_lod_plugins(names, is_master, tail=(), masters_of=None):
    names = list(names)
    found = {n.casefold(): n for n in names if n.casefold() in LOD_PLUGIN_KEYS}
    if not found: return names
    extra = {str(n).casefold() for n in tail}
    rest = [n for n in names if n.casefold() not in found]
    in_tail = {n.casefold() for n in rest if n.casefold().startswith(LOD_TAIL_PREFIXES) or n.casefold() in extra}
    if masters_of is not None:
        grew = True
        while grew:
            grew = False
            for n in rest:
                key = n.casefold()
                if key not in in_tail and ({str(m).casefold() for m in masters_of(n) or ()} & ({LOD_ESM, LOD_ESP, OCCLUSION} | in_tail)):
                    in_tail.add(key)
                    grew = True
    head = [n for n in rest if n.casefold() not in in_tail]
    masters = [i for i, n in enumerate(head) if is_master(n)]
    if LOD_ESM in found: head.insert(masters[-1] + 1 if masters else 0, found[LOD_ESM])
    return head + [found[k] for k in (LOD_ESP, OCCLUSION) if k in found] + [n for n in rest if n.casefold() in in_tail]
def placement_problems(names, is_master, tail=(), masters_of=None):
    names = list(names)
    want, have = place_lod_plugins(names, is_master, tail, masters_of), {n.casefold(): i for i, n in enumerate(names)}
    if want == names: return []
    moved = [f"LOD_ORDER: {n} at {have[n.casefold()] + 1}, expected {i + 1}" for i, n in enumerate(want) if n.casefold() in LOD_PLUGIN_KEYS and have[n.casefold()] != i]
    return moved or [f"LOD_ORDER: {n} at {have[n.casefold()] + 1}, expected {i + 1}" for i, n in enumerate(want) if have[n.casefold()] != i]
def _dedupe_rows(lines, *, track_active=False):
    kept, slots, names, active = [], [], [], {}
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            kept.append(ln)
            continue
        is_act = track_active and s.startswith("*")
        name = s.lstrip("*").strip()
        key = name.casefold()
        if key in active:
            if is_act: active[key] = True
            continue
        active[key] = is_act
        slots.append(len(kept))
        names.append(name)
        kept.append(ln)
    return kept, slots, names, active
def lock_lod_order(profile_dir, is_master, write_text, tail=(), masters_of=None):
    changed, placed = [], None
    p_path = Path(profile_dir) / "plugins.txt"
    if p_path.is_file():
        orig = p_path.read_text(encoding="utf-8-sig").splitlines()
        kept, slots, names, active = _dedupe_rows(orig, track_active=True)
        placed = place_lod_plugins(names, is_master, tail, masters_of)
        for i, name in zip(slots, placed): kept[i] = ("*" if active[name.casefold()] else "") + name
        if kept != orig:
            write_text(p_path, "\n".join(kept) + "\n")
            changed.append("plugins.txt")
    lo_path = Path(profile_dir) / "loadorder.txt"
    if lo_path.is_file():
        orig_lo = lo_path.read_text(encoding="utf-8-sig").splitlines()
        lo_kept, lo_slots, lo_names, _ = _dedupe_rows(orig_lo, track_active=False)
        lo_rows = {n.casefold(): lo_kept[i] for i, n in zip(lo_slots, lo_names)}
        if placed is not None:
            p_keys = {n.casefold() for n in placed}
            existing_slots = [i for i, n in zip(lo_slots, lo_names) if n.casefold() in p_keys]
            existing_placed = [n for n in placed if n.casefold() in lo_rows]
            for i, name in zip(existing_slots, existing_placed): lo_kept[i] = lo_rows[name.casefold()]
            if not p_keys <= set(lo_rows):
                after, before_first, last_key, seen_existing = {}, [], None, False
                for n in placed:
                    k = n.casefold()
                    if k in lo_rows: last_key, seen_existing = k, True
                    elif seen_existing: after.setdefault(last_key, []).append(n)
                    else: before_first.append(n)
                if not existing_placed: lo_kept = lo_kept + list(placed)
                else:
                    first_key, slot_set, rebuilt = existing_placed[0].casefold(), set(existing_slots), []
                    for idx, ln in enumerate(lo_kept):
                        lk = ln.strip().casefold() if idx in slot_set else None
                        if lk == first_key: rebuilt.extend(before_first)
                        rebuilt.append(ln)
                        if lk in after: rebuilt.extend(after[lk])
                    lo_kept = rebuilt
        else:
            for i, name in zip(lo_slots, place_lod_plugins(lo_names, is_master, tail, masters_of)): lo_kept[i] = lo_rows[name.casefold()]
        if lo_kept != orig_lo:
            write_text(lo_path, "\n".join(lo_kept) + "\n")
            changed.append("loadorder.txt")
    return changed
def post_lod_report(ctx, capacity_result, *, implicit, is_master, is_light, fingerprint_now, count_refs, tail=(), masters_of=None):
    from modops_refcount import FAIL_THRESHOLD
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    profile = Path(ctx.profile_dir)
    active = [n for n in active_plugins_list(profile) if n]
    problems = placement_problems(active, is_master, tail, masters_of)
    state = _read_json(profile / "modops-lod-auto.json")
    built = state.get("input_fingerprint") if state.get("status") == "CURRENT" else None
    if not built: problems.append("ORDER_UNVERIFIED: modops-lod-auto.json holds no CURRENT input fingerprint")
    elif fingerprint_now != built: problems.append("ORDER_DRIFT: the load order differs from the one LOD was generated for")
    listed = {n.casefold() for n in active}
    extra = [n for n in implicit if n.casefold() not in listed]
    counts = (capacity_result or {}).get("counts") or {}
    full = int(counts.get("full", 0)) + sum(not is_light(n) for n in extra)
    light = int(counts.get("light", 0)) + sum(bool(is_light(n)) for n in extra)
    if (capacity_result or {}).get("issues"): problems.append(f"PLUGIN_BUDGET_UNVERIFIED: {len(capacity_result['issues'])} active plugin(s) missing or unreadable")
    if full > FULL_LIMIT or light > LIGHT_LIMIT: problems.append(f"PLUGIN_BUDGET: full {full}/{FULL_LIMIT}, light {light}/{LIGHT_LIMIT}")
    game = getattr(ctx, "game", None)
    refs = count_refs(ctx.mo2, profile, (Path(game) / "Data") if game else None, implicit=extra)
    if refs.get("error") or refs.get("missing") or refs.get("unreadable"): problems.append("REFS_UNVERIFIED: " + str(refs.get("error") or (refs.get("missing") or refs.get("unreadable"))[:5]))
    elif int(refs.get("spec_count", 0)) >= FAIL_THRESHOLD: problems.append(f"REFS_OVER_LIMIT: {refs['spec_count']} >= {FAIL_THRESHOLD}")
    return {"schema": GATES_SCHEMA, "status": "FAIL" if problems else "PASS", "problems": problems, "fingerprint": built, "lod_plugins": {n: i + 1 for i, n in enumerate(active) if n.casefold() in LOD_PLUGIN_KEYS},
            "plugins": {"full": full, "light": light, "limit_full": FULL_LIMIT, "limit_light": LIGHT_LIMIT, "implicit_added": extra}, "refs": {"spec_count": refs.get("spec_count"), "total": refs.get("total"), "plugins": refs.get("plugins"), "limit": FAIL_THRESHOLD}}
