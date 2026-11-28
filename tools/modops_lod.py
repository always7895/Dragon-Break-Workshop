"""LOD output status and the post-LOD gates (F5).

lod_status reports whether existing outputs predate the current plugins. The post-LOD gates
check the plugin placement DynDOLOD documents, that the load order LOD was generated for did not
drift, and the plugin and placed-reference budgets with every loaded plugin counted.
"""
from __future__ import annotations

import json

from pathlib import Path

PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")


def _plugins(folder: Path):
    try:
        return [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES]
    except OSError:
        return []


def _matches(name: str, base: str) -> bool:
    """Output mods carry a run suffix, e.g. "DynDOLOD Output - E115"."""
    low, base = name.casefold(), base.casefold()
    return low == base or low.startswith(base + " - ")


def _stamp(folder: Path):
    """Plugin mtimes; outputs without a plugin (TexGen) use their newest file."""
    stamps = [p.stat().st_mtime for p in _plugins(folder)]
    if stamps:
        return stamps
    try:
        files = [p.stat().st_mtime for p in folder.rglob("*") if p.is_file()]
    except OSError:
        files = []
    return [max(files)] if files else []


def lod_status(mods_dir: Path, enabled_mods, spec):
    """Return {status, newer, steps}. STALE means plugins newer than the oldest LOD output."""
    spec = spec or {}
    bases = [str(n) for n in spec.get("outputs", [])]
    try:
        folders = [p.name for p in mods_dir.iterdir() if p.is_dir()]
    except OSError:
        folders = []
    present = sorted(n for n in folders if any(_matches(n, b) for b in bases))
    skip = {n.casefold() for n in present} | {b.casefold() for b in bases}
    result = {"mode": spec.get("mode", "owner-run"), "outputs": present, "newer": [],
              "steps": list(spec.get("steps", []))}
    stamps = []
    for name in present:
        stamps += _stamp(mods_dir / name)
    if not present or not stamps:
        result["status"] = "MISSING"
        return result
    oldest = min(stamps)
    for mod in enabled_mods:
        if mod.casefold() in skip:
            continue
        for plugin in _plugins(mods_dir / mod):
            if plugin.stat().st_mtime > oldest:
                result["newer"].append(mod)
                break
    result["status"] = "STALE" if result["newer"] else "CURRENT"
    return result


LOD_ESM, LOD_ESP, OCCLUSION = "dyndolod.esm", "dyndolod.esp", "occlusion.esp"
LOD_PLUGIN_KEYS = (LOD_ESM, LOD_ESP, OCCLUSION)
# ModOps plugins rebuilt after LOD: the conflict patch and the CHT fills take DynDOLOD.esp and
# Occlusion.esp as masters, so they (and Face Forward, which loads after the fills) must follow.
LOD_TAIL_PREFIXES = ("modops - conflict patch", "modops - cht fill", "modops - face forward")
GATES_FILE = "modops-lod-gates.json"
GATES_SCHEMA = "modops.lod-gates.v1"


def place_lod_plugins(names, is_master, tail=(), masters_of=None):
    """`names` in load order with DynDOLOD.esm the last master-group plugin, then DynDOLOD.esp and
    Occlusion.esp after every ordinary plugin, followed only by the ModOps tail rows.

    A tail row is a name with a LOD_TAIL_PREFIXES prefix or in `tail`, wherever it sits (LOOT can
    leave ordinary or inactive rows between tail rows); all of them keep their relative order and
    move behind Occlusion.esp. With `masters_of` (name -> master names) a row whose masters name
    DynDOLOD.esp, Occlusion.esp or a tail row joins the tail too, so no LOD plugin ever loads after
    a plugin that masters it. Help_Load-Overwrite-Orders: "Occlusion.esp should be the last plugin
    to load right after DynDOLOD.esp. DynDOLOD.esm should be the ESM with highest priority possible
    or just before the first non-ESM"."""
    names = list(names)
    found = {n.casefold(): n for n in names if n.casefold() in LOD_PLUGIN_KEYS}
    if not found:
        return names
    extra = {str(n).casefold() for n in tail}
    rest = [n for n in names if n.casefold() not in found]
    in_tail = {n.casefold() for n in rest
               if n.casefold().startswith(LOD_TAIL_PREFIXES) or n.casefold() in extra}
    if masters_of is not None:
        holders = {LOD_ESP, OCCLUSION}
        grew = True
        while grew:
            grew = False
            for n in rest:
                key = n.casefold()
                if key in in_tail:
                    continue
                if {str(m).casefold() for m in masters_of(n) or ()} & (holders | in_tail):
                    in_tail.add(key)
                    grew = True
    head = [n for n in rest if n.casefold() not in in_tail]
    tail_rows = [n for n in rest if n.casefold() in in_tail]
    masters = [i for i, n in enumerate(head) if is_master(n)]
    if LOD_ESM in found:
        head.insert(masters[-1] + 1 if masters else 0, found[LOD_ESM])
    head += [found[k] for k in (LOD_ESP, OCCLUSION) if k in found]
    return head + tail_rows


def placement_problems(names, is_master, tail=(), masters_of=None):
    """One LOD_ORDER row per LOD plugin that is not where place_lod_plugins puts it."""
    names = list(names)
    want = place_lod_plugins(names, is_master, tail, masters_of)
    if want == names:
        return []
    have = {n.casefold(): i for i, n in enumerate(names)}
    return [f"LOD_ORDER: {n} at {have[n.casefold()] + 1}, expected {i + 1}"
            for i, n in enumerate(want)
            if n.casefold() in (LOD_ESM, LOD_ESP, OCCLUSION) and have[n.casefold()] != i]


def _row_name(line):
    return line.strip().lstrip("*").strip()


def lock_lod_order(profile_dir, is_master, write_text, tail=(), masters_of=None):
    """Apply place_lod_plugins to plugins.txt and loadorder.txt (flags and comments kept).
    Returns the names of the files rewritten."""
    changed = []
    for filename in ("plugins.txt", "loadorder.txt"):
        path = Path(profile_dir) / filename
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        slots = [i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith("#")]
        names = [_row_name(lines[i]) for i in slots]
        placed = place_lod_plugins(names, is_master, tail, masters_of)
        if placed == names:
            continue
        rows = {_row_name(lines[i]).casefold(): lines[i] for i in slots}
        for i, name in zip(slots, placed):
            lines[i] = rows[name.casefold()]
        write_text(path, "\n".join(lines) + "\n")
        changed.append(filename)
    return changed


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def post_lod_report(ctx, capacity_result, *, implicit, is_master, is_light, fingerprint_now,
                    count_refs, tail=(), masters_of=None):
    """The post-LOD gate report (status PASS or FAIL with `problems`).

    Checks the LOD plugin placement, that the load order still has the fingerprint the LOD chain
    was generated for (modops-lod-auto.json), the full/light plugin limits and the placed-reference
    limit, counting implicit plugins (base masters, Skyrim.ccc creations) without a plugins.txt row.
    `capacity_result` is modops_stability.capacity(ctx, fix=False); `count_refs` is
    modops_refcount.count_refs."""
    from modops_refcount import FAIL_THRESHOLD
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    profile = Path(ctx.profile_dir)
    path = profile / "plugins.txt"
    rows = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    active = [line[1:].strip() for line in rows if line.startswith("*") and line[1:].strip()]
    problems = placement_problems(active, is_master, tail, masters_of)
    state = _read_json(profile / "modops-lod-auto.json")
    built = state.get("input_fingerprint") if state.get("status") == "CURRENT" else None
    if not built:
        problems.append("ORDER_UNVERIFIED: modops-lod-auto.json holds no CURRENT input fingerprint")
    elif fingerprint_now != built:
        problems.append("ORDER_DRIFT: the load order differs from the one LOD was generated for")
    listed = {n.casefold() for n in active}
    extra = [n for n in implicit if n.casefold() not in listed]
    counts = (capacity_result or {}).get("counts") or {}
    full = int(counts.get("full", 0)) + sum(not is_light(n) for n in extra)
    light = int(counts.get("light", 0)) + sum(bool(is_light(n)) for n in extra)
    if (capacity_result or {}).get("issues"):
        problems.append(f"PLUGIN_BUDGET_UNVERIFIED: {len(capacity_result['issues'])} active plugin(s) "
                        "missing or unreadable")
    if full > FULL_LIMIT or light > LIGHT_LIMIT:
        problems.append(f"PLUGIN_BUDGET: full {full}/{FULL_LIMIT}, light {light}/{LIGHT_LIMIT}")
    game = getattr(ctx, "game", None)
    refs = count_refs(ctx.mo2, profile, (Path(game) / "Data") if game else None, implicit=extra)
    if refs.get("error") or refs.get("missing") or refs.get("unreadable"):
        problems.append("REFS_UNVERIFIED: " + str(refs.get("error") or
                                                  (refs.get("missing") or refs.get("unreadable"))[:5]))
    elif int(refs.get("spec_count", 0)) >= FAIL_THRESHOLD:
        problems.append(f"REFS_OVER_LIMIT: {refs['spec_count']} >= {FAIL_THRESHOLD}")
    return {"schema": GATES_SCHEMA, "status": "FAIL" if problems else "PASS", "problems": problems,
            "fingerprint": built,
            "lod_plugins": {n: i + 1 for i, n in enumerate(active)
                            if n.casefold() in (LOD_ESM, LOD_ESP, OCCLUSION)},
            "plugins": {"full": full, "light": light, "limit_full": FULL_LIMIT,
                        "limit_light": LIGHT_LIMIT, "implicit_added": extra},
            "refs": {"spec_count": refs.get("spec_count"), "total": refs.get("total"),
                     "plugins": refs.get("plugins"), "limit": FAIL_THRESHOLD}}
