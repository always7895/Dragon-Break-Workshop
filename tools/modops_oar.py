"""Open Animation Replacer plays the first submod whose conditions pass, highest priority first; equal priorities have no defined order (OAR source, SortByPriority).
So an unconditional submod silences every other mod's conditional submod below it for the same file. A managed user.json moves it just under them."""
import json, re
from collections import Counter
from pathlib import Path
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, sha256_bytes
MOD_NAME, STATE, FALLBACK = "ModOps - MCM Presets", ".modops-animation-order.json", 10  # below 10 the author wants every other mod to win
_IN = re.compile(r"(meshes/actors/.+/animations/)openanimationreplacer/([^/]+/[^/]+)/(.+)")
def submods(trees):
    clips = {}
    out = []
    won = {r[0]: (owner, r[1]) for owner, rows in trees if owner != MOD_NAME for r in rows if "/openanimationreplacer/" in r[0]}
    for name in won:
        if not name.endswith(".hkx") or not (m := _IN.fullmatch(name)): continue
        clips.setdefault((m[1], m[2]), set()).add(m[1] + re.sub(r"(?:^|(?<=/))_variants_([^/]+)/.*", r"\1.hkx", m[3]))
    for name, (owner, path) in won.items():
        if not (m := _IN.fullmatch(name)) or m[3] != "config.json": continue
        source, path = won.get(name[:-11] + "user.json", ("", path))
        if not isinstance(data := read_json_or(path, None), dict) or type(data.get("priority")) is not int or data.get("disabled"): continue
        folder = f"{m[2].split('/')[0]}/{other.casefold()}" if (other := data.get("overrideAnimationsFolder")) else m[2]
        off = [str(d.get("path")).replace("\\", "/").casefold() for k in ("replacementAnimDatas", "disabledAnimations")
               for d in data.get(k) or () if isinstance(d, dict) and (d.get("disabled") or k[0] == "d")]
        out.append({"folder": name[:-12], "owner": owner, "player": source == "<overwrite>", "data": data, "priority": data["priority"],
                    "files": {f for f in clips.get((m[1], folder), ()) if not any(p.endswith(f[len(m[1]):]) for p in off)},
                    "open": all(isinstance(c, dict) and c.get("disabled") for c in data.get("conditions") or ())})
    return out
def order(rows):
    free, moved, floor, silent = {}, {}, {}, Counter()
    for r in rows:
        for f in () if r["open"] else r["files"]: free.setdefault(f, []).append(r)
    for r in sorted((r for r in rows if r["open"]), key=lambda r: -r["priority"]):
        under = [c for f in r["files"] for c in free.get(f, ()) if c["owner"] != r["owner"] and c["priority"] <= r["priority"]]
        silent.update((c["owner"], r["owner"]) for c in under)
        below = [c["priority"] for c in under if c["priority"] >= FALLBACK and not r["player"]] + [p for f in r["files"] if (p := floor.get(f, r["priority"] + 1)) <= r["priority"]]
        if below: moved[r["folder"]] = min(below) - 1
        floor.update(dict.fromkeys(r["files"], moved.get(r["folder"], r["priority"])))
    return moved, silent
def equal_priority_ties(rows, *, moved=None):
    moved = moved or {}
    by_prio = {}
    for idx, r in enumerate(rows):
        if r["files"]: by_prio.setdefault(moved.get(r["folder"], r["priority"]), []).append((idx, r))
    used = {moved.get(r["folder"], r["priority"]) for r in rows}
    ties = []
    offsets = {}
    for prio, grp in sorted(by_prio.items()):
        if len({r["owner"] for _, r in grp}) < 2: continue
        seen = set()
        for i in range(len(grp)):
            if i in seen: continue
            comp = []
            stk = [i]
            seen.add(i)
            while stk:
                cur = grp[stk.pop()]
                comp.append(cur)
                for j, (_, rb) in enumerate(grp):
                    if j not in seen and cur[1]["files"] & rb["files"]:
                        seen.add(j)
                        stk.append(j)
            if len({r["owner"] for _, r in comp}) < 2: continue
            ordered = sorted(comp, key=lambda x: (-x[0], x[1]["folder"]))
            shared = set().union(*(a[1]["files"] & b[1]["files"] for k, a in enumerate(ordered) for b in ordered[k + 1:] if a[1]["owner"] != b[1]["owner"]))
            if not shared: continue
            grp_off = {}
            nxt = prio - 1
            for _, r in ordered[1:]:
                if r["player"]: continue
                while nxt in used: nxt -= 1
                grp_off[r["folder"]] = offsets[r["folder"]] = nxt
                used.add(nxt)
                nxt -= 1
            ties.append({"priority": prio, "owners": list(dict.fromkeys(r["owner"] for _, r in ordered)),
                         "folders": [r["folder"] for _, r in ordered], "shared_files": len(shared), "offsets": grp_off})
    return ties, offsets
def apply(ctx, trees=None, *, resolve_ties=False):
    rows = submods(__import__("modops_rules").scan(ctx) if trees is None else trees)
    (moved, silent), folder = order(rows), Path(ctx.mo2) / "mods" / MOD_NAME
    ties, tie_offsets = equal_priority_ties(rows, moved=moved)
    effective = {**moved, **tie_offsets} if resolve_ties else moved
    old = read_json_or(folder / STATE, {}).get("files", {})
    state = {}
    files = {
        at + "/user.json": json.dumps({**r["data"], "priority": effective[at]}, ensure_ascii=False, indent=1).encode("utf-8")
        for r in rows if (at := r["folder"]) in effective
    }
    result = {
        "moved": sorted(effective), "silenced": {f"{a} < {b}": n for (a, b), n in sorted(silent.items())},
        "ties": ties, "changed": 0,
    }
    if getattr(ctx, "dry", False) or not files and not old: return result
    for rel in sorted({*old, *files}):
        at = folder / rel
        want = sha256_bytes(files[rel]) if rel in files else None
        now = hash_file(at) if at.is_file() else None
        yours = now not in (None, old.get(rel), want)
        if want or yours: state[rel] = old.get(rel) if yours else want
        if yours or now == want: continue
        if want: atomic_replace_bytes(at, files[rel], make_parents=True)
        else: at.unlink()
        result["changed"] += 1
    atomic_replace_bytes(folder / STATE, json.dumps({"files": state}).encode("utf-8"), make_parents=True)
    return result
