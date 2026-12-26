"""LOD output status and the post-LOD gates (F5)."""
import contextlib, re
from pathlib import Path
from modops_shared import active_plugins_list, read_json_or
from modops_tool_engine import PLUGIN_SUFFIXES
LOD_ESM, LOD_ESP, OCCLUSION = "dyndolod.esm", "dyndolod.esp", "occlusion.esp"
LOD_PLUGIN_KEYS = (LOD_ESM, LOD_ESP, OCCLUSION)
LOD_TAIL_PREFIXES = ("modops - conflict patch", "modops - cht fill", "modops - face forward", "modops - classic mcm globals")
GATES_FILE, GATES_SCHEMA = "modops-lod-gates.json", "modops.lod-gates.v1"
_UNDERSIDE_TEX_RE = re.compile(rb"(?i)textures[\\/]terrain[\\/][^\x00\r\n]{1,180}\.32\.-?\d+\.-?\d+\.dds")
def _os_or(fn, default):
    try: return fn()
    except OSError: return default
def _plugins(folder): return _os_or(lambda: [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES], [])
def _matches(name, base): return (low := name.casefold()) == (base := base.casefold()) or low.startswith(base + " - ")
def _read_json(path): return raw if isinstance(raw := read_json_or(Path(path), {}), dict) else {}
def prune_orphan_underside_nifs(output_dir, ctx=None, *, extra_roots=(), dry_run=False):
    """Remove optional DynDOLOD *_underside.nif shadow caps whose referenced LOD32 terrain .dds is absent from VFS."""
    root = Path(output_dir)
    if not (terrain := root / "meshes" / "terrain").is_dir(): return []
    nifs = [p for p in sorted(terrain.rglob("*")) if p.is_file() and p.name.casefold().endswith("_underside.nif")]
    if not nifs: return []
    roots = [root, *(Path(r) for r in extra_roots)]
    if ctx is not None and getattr(ctx, "mo2", None):
        mods_dir = Path(ctx.mo2) / "mods"
        prof = getattr(ctx, "profile_dir", None)
        if prof and (ml := Path(prof) / "modlist.txt").is_file():
            for ln in ml.read_text(encoding="utf-8-sig").splitlines():
                if ln.startswith("+") and ln[1:].strip(): roots.append(mods_dir / ln[1:].strip())
        elif mods_dir.is_dir():
            roots.extend(d for d in mods_dir.iterdir() if d.is_dir() and not d.name.casefold().endswith("_separator"))
        if mods_dir.is_dir():
            roots.extend(d for d in mods_dir.iterdir() if d.is_dir() and "xlodgen" in d.name.casefold() and "output" in d.name.casefold())
        if (ov := Path(ctx.mo2) / "overwrite").is_dir(): roots.append(ov)
        if (game := getattr(ctx, "game", None)) and (gd := Path(game) / "Data").is_dir(): roots.append(gd)
    have_dds, bsa_list = set(), []
    for r in dict.fromkeys(roots):
        if not r.is_dir(): continue
        if (td := r / "textures" / "terrain").is_dir():
            for d in td.rglob("*.dds"):
                if d.is_file(): have_dds.add(d.relative_to(r).as_posix().casefold())
        bsa_list.extend(b for b in r.glob("*.bsa") if b.is_file())
    bsa_loaded = False
    def _exists(rel_cf):
        nonlocal bsa_loaded
        if rel_cf in have_dds: return True
        if not bsa_loaded and bsa_list:
            bsa_loaded = True
            from modops_vfs_engine import bsa_paths
            for b in bsa_list:
                have_dds.update(f for f in bsa_paths(b) if f.startswith("textures/terrain/") and f.endswith(".dds"))
        return rel_cf in have_dds
    pruned = []
    for nif in nifs:
        with contextlib.suppress(OSError):
            refs = {m.group(0).decode("ascii", "ignore").replace("\\", "/").casefold() for m in _UNDERSIDE_TEX_RE.finditer(nif.read_bytes())}
            if refs and any(not _exists(ref) for ref in refs):
                if not dry_run: nif.unlink()
                pruned.append(nif.relative_to(root).as_posix())
    return pruned
def _topo_band(items, masters_of):
    if masters_of is None or len(items) < 2: return items
    by_k, out, done, visiting = {n.casefold(): n for n in items}, [], set(), set()
    def emit(k):
        if k in done or k in visiting or k not in by_k: return
        visiting.add(k)
        for m in masters_of(by_k[k]) or (): emit(str(m).casefold())
        visiting.discard(k)
        done.add(k)
        out.append(by_k[k])
    for n in items: emit(n.casefold())
    return out
def place_lod_plugins(names, is_master, tail=(), masters_of=None):
    names, extra = list(names), {str(n).casefold() for n in tail}
    found = {n.casefold(): n for n in names if n.casefold() in LOD_PLUGIN_KEYS}
    if not found: return names
    rest = [n for n in names if n.casefold() not in found]
    in_tail = {k for n in rest if (k := n.casefold()).startswith(LOD_TAIL_PREFIXES) or k in extra}
    needs_tail = lambda n: n.casefold() not in in_tail and not is_master(n) and {str(m).casefold() for m in masters_of(n) or ()} & (in_tail | set(LOD_PLUGIN_KEYS))
    while masters_of is not None and (grew := {n.casefold() for n in rest if needs_tail(n)}): in_tail |= grew
    esm_deps = {n.casefold() for n in rest if is_master(n) and masters_of is not None and LOD_ESM in {str(m).casefold() for m in masters_of(n) or ()}}
    while masters_of is not None and (grew_e := {n.casefold() for n in rest if is_master(n) and n.casefold() not in esm_deps and {str(m).casefold() for m in masters_of(n) or ()} & esm_deps}): esm_deps |= grew_e
    head = [n for n in rest if n.casefold() not in in_tail and n.casefold() not in esm_deps]
    masters = [i for i, n in enumerate(head) if is_master(n)]
    at = masters[-1] + 1 if masters else 0
    esm_list = _topo_band([n for n in rest if n.casefold() in esm_deps], masters_of)
    tail_list = _topo_band([n for n in rest if n.casefold() in in_tail], masters_of)
    if LOD_ESM in found and masters_of is not None:
        own_m = {str(m).casefold() for n in (found[LOD_ESM], *esm_list) for m in masters_of(n) or ()}
        while grew_m := {str(m).casefold() for n in head[at:] if n.casefold() in own_m for m in masters_of(n) or ()} - own_m: own_m |= grew_m
        hoisted = _topo_band([n for n in head[at:] if n.casefold() in own_m], masters_of)
        if hoisted:
            hk = {n.casefold() for n in hoisted}
            head = head[:at] + hoisted + [n for n in head[at:] if n.casefold() not in hk]
            at += len(hoisted)
    if LOD_ESM in found: head[at:at] = [found[LOD_ESM], *esm_list]
    else: head += esm_list
    return head + [found[k] for k in (LOD_ESP, OCCLUSION) if k in found] + tail_list
def placement_problems(names, is_master, tail=(), masters_of=None):
    names = list(names)
    want, have = place_lod_plugins(names, is_master, tail, masters_of), {n.casefold(): i for i, n in enumerate(names)}
    if want == names: return []
    moved = [(n.casefold(), f"LOD_ORDER: {n} at {at + 1}, expected {i + 1}") for i, n in enumerate(want) if (at := have[n.casefold()]) != i]
    return [text for key, text in moved if key in LOD_PLUGIN_KEYS] or [text for _, text in moved]
def _dedupe_rows(lines):
    kept, slots, names, active = [], [], [], {}
    for ln in lines:
        key = (name := (s := ln.strip()).lstrip("*").strip()).casefold()
        if s and not s.startswith("#"):
            seen, active[key] = key in active, active.get(key, False) or s.startswith("*")
            if seen: continue
            slots.append(len(kept))
            names.append(name)
        kept.append(ln)
    return kept, slots, names, active
def _follow_order(kept, slots, names, placed):
    """Put the loadorder.txt rows in the placed order; a missing plugin goes next to the neighbour it follows in plugins.txt."""
    rows, keys = {n.casefold(): kept[i] for i, n in zip(slots, names)}, {n.casefold() for n in placed}
    shared = [n.casefold() for n in placed if n.casefold() in rows]
    if not shared: return kept + placed
    at = dict(zip([i for i, n in zip(slots, names) if n.casefold() in keys], shared))
    for i, key in at.items(): kept[i] = rows[key]
    if keys <= set(rows): return kept
    after, first, last_key, rebuilt = {}, [], None, []
    for n in placed:
        if (k := n.casefold()) in rows: last_key = k
        else: (first if last_key is None else after.setdefault(last_key, [])).append(n)
    for idx, ln in enumerate(kept):
        key = ln.strip().casefold() if idx in at else None
        rebuilt += (first if key == shared[0] else []) + [ln] + after.get(key, [])
    return rebuilt
def lock_lod_order(profile_dir, is_master, write_text, tail=(), masters_of=None):
    changed, placed = [], None
    for path in (Path(profile_dir) / "plugins.txt", Path(profile_dir) / "loadorder.txt"):
        if not path.is_file(): continue
        kept, slots, names, active = _dedupe_rows(orig := path.read_text(encoding="utf-8-sig").splitlines())
        if placed is None: placed = place_lod_plugins(names, is_master, tail, masters_of)
        if path.name == "loadorder.txt": kept = _follow_order(kept, slots, names, placed)
        else:
            for i, name in zip(slots, placed): kept[i] = ("*" if active[name.casefold()] else "") + name
        if kept == orig: continue
        write_text(path, "\n".join(kept) + "\n")
        changed.append(path.name)
    return changed
def post_lod_report(ctx, capacity_result, *, implicit, is_master, is_light, fingerprint_now, count_refs, tail=(), masters_of=None):
    from modops_refcount import FAIL_THRESHOLD
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    active, capacity = list(filter(None, active_plugins_list(profile := Path(ctx.profile_dir)))), capacity_result or {}
    problems, state = placement_problems(active, is_master, tail, masters_of), _read_json(profile / "modops-lod-auto.json")
    built = state.get("input_fingerprint") if state.get("status") == "CURRENT" else None
    if not built: problems.append("ORDER_UNVERIFIED: modops-lod-auto.json holds no CURRENT input fingerprint")
    elif fingerprint_now != built: problems.append("ORDER_DRIFT: the load order differs from the one LOD was generated for")
    extra, counts = [n for n in implicit if n.casefold() not in {a.casefold() for a in active}], capacity.get("counts") or {}
    lights = sum(bool(is_light(n)) for n in extra)
    if capacity.get("implicit_included"): full, light = int(counts.get("full", 0)), int(counts.get("light", 0))
    else: full, light = int(counts.get("full", 0)) + len(extra) - lights, int(counts.get("light", 0)) + lights
    if capacity.get("issues"): problems.append(f"PLUGIN_BUDGET_UNVERIFIED: {len(capacity['issues'])} active plugin(s) missing or unreadable")
    if full > FULL_LIMIT or light > LIGHT_LIMIT: problems.append(f"PLUGIN_BUDGET: full {full}/{FULL_LIMIT}, light {light}/{LIGHT_LIMIT}")
    refs = count_refs(ctx.mo2, profile, (Path(game) / "Data") if (game := getattr(ctx, "game", None)) else None, implicit=extra)
    if bad := refs.get("error") or (refs.get("missing") or refs.get("unreadable") or [])[:5]: problems.append(f"REFS_UNVERIFIED: {bad}")
    elif int(refs.get("spec_count", 0)) >= FAIL_THRESHOLD: problems.append(f"REFS_OVER_LIMIT: {refs['spec_count']} >= {FAIL_THRESHOLD}")
    return {"schema": GATES_SCHEMA, "status": "FAIL" if problems else "PASS", "problems": problems, "fingerprint": built, "lod_plugins": {n: i + 1 for i, n in enumerate(active) if n.casefold() in LOD_PLUGIN_KEYS},
            "plugins": {"full": full, "light": light, "limit_full": FULL_LIMIT, "limit_light": LIGHT_LIMIT, "implicit_added": extra}, "refs": {**{k: refs.get(k) for k in ("spec_count", "total", "plugins")}, "limit": FAIL_THRESHOLD}}
