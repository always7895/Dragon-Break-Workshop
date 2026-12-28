"""Open Animation Replacer plays the first submod whose conditions pass, highest priority first; equal priorities have no defined order (OAR source, SortByPriority).
So an unconditional submod silences every other mod's conditional submod below it for the same file. A managed user.json moves it just under them."""
import json, re
from collections import Counter
from pathlib import Path
from modops_shared import atomic_replace_bytes, gseq, hash_file, is_dict, is_int, read_json_or, sha256_bytes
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
        if not is_dict(data := read_json_or(path, None)) or not is_int(data.get("priority")) or data.get("disabled"): continue
        folder = f"{m[2].split('/')[0]}/{other.casefold()}" if (other := data.get("overrideAnimationsFolder")) else m[2]
        off = [str(d.get("path")).replace("\\", "/").casefold() for k in ("replacementAnimDatas", "disabledAnimations")
               for d in gseq(data, k) if is_dict(d) and (d.get("disabled") or k[0] == "d")]
        out.append({"folder": name[:-12], "owner": owner, "player": source == "<overwrite>", "data": data, "priority": data["priority"],
                    "files": {f for f in clips.get((m[1], folder), ()) if not any(p.endswith(f[len(m[1]):]) for p in off)},
                    "open": all(is_dict(c) and c.get("disabled") for c in gseq(data, "conditions"))})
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
    n = len(rows)
    orig = [(moved or {}).get(r["folder"], r["priority"]) for r in rows]
    prio, by_f, ov_c, ov_a = list(orig), {}, [set() for _ in rows], [set() for _ in rows]
    for i, r in enumerate(rows):
        for f in r["files"]: by_f.setdefault(f, []).append(i)
    for idxs in by_f.values():
        for a in idxs:
            ov_a[a].update(b for b in idxs if b != a)
            ov_c[a].update(b for b in idxs if rows[b]["owner"] != rows[a]["owner"])
    comps = []
    for p in sorted({orig[i] for i in range(n) if ov_c[i]}):
        gset, seen = {i for i in range(n) if ov_c[i] and orig[i] == p}, set()
        for i in sorted(gset):
            if i in seen: continue
            comp, stk = [], [i]
            while stk:
                if (cur := stk.pop()) not in seen:
                    seen.add(cur)
                    comp.append(cur)
                    stk.extend(ov_c[cur] & gset - seen)
            if len(comp) < 2: continue
            oc = sorted(comp, key=lambda idx: (-idx, rows[idx]["folder"]))
            sh = set().union(*(rows[a]["files"] & rows[b]["files"] for k, a in enumerate(oc)
                               for b in oc[k + 1:] if rows[a]["owner"] != rows[b]["owner"]))
            if sh: comps.append((p, oc, len(sh)))
    def _shift(start, d, allow_p=False):
        if rows[start]["player"] and not allow_p: return False
        cand, q = list(prio), [start]
        cand[start] += d
        while q:
            pu, ru = cand[u := q.pop()], rows[u]
            for j in ov_a[u]:
                if (cand[j] - pu) * d > 0: continue
                rj = rows[j]
                diff_o = rj["owner"] != ru["owner"]
                if ((orig[j] - orig[u]) * d > 0 or (orig[j] == orig[u] and (j - u) * d > 0 and diff_o)
                        or (d > 0 and ru["open"] and not ru["player"] and not rj["open"] and diff_o and orig[j] >= FALLBACK)):
                    if rj["player"] and not allow_p: return False
                    cand[j] = pu + d
                    q.append(j)
        prio[:] = cand
        return True
    for _ in range(n * n + 1):
        pair = next(((lo, hi) for hi in range(n - 1, -1, -1)
                     for lo in sorted((j for j in ov_c[hi] if j < hi and prio[j] == prio[hi]), reverse=True)), None)
        if pair is None: break
        lo, hi = pair
        if not (_shift(lo, -1) or _shift(hi, 1, rows[lo]["player"] and rows[hi]["player"]) or _shift(hi, 1, True)): break
    offsets = {rows[i]["folder"]: prio[i] for i in range(n) if prio[i] != orig[i]}
    ties = [{"priority": p, "owners": list(dict.fromkeys(rows[i]["owner"] for i in oc)),
             "folders": [rows[i]["folder"] for i in oc], "shared_files": ns,
             "offsets": {rows[i]["folder"]: prio[i] for i in oc if prio[i] != orig[i]}} for p, oc, ns in comps]
    return ties, offsets
def apply(ctx, trees=None, *, resolve_ties=False):
    rows = submods(__import__("modops_rules").scan(ctx) if trees is None else trees)
    (moved, silent), folder = order(rows), Path(ctx.mo2) / "mods" / MOD_NAME
    ties, tie_offsets = equal_priority_ties(rows, moved=moved)
    effective = {**moved, **tie_offsets} if resolve_ties else moved
    old = read_json_or(folder / STATE, {}).get("files", {})
    state = {}
    files = {
        at + "/user.json": json.dumps({**r["data"], "priority": effective[at]}, ensure_ascii=False, indent=1).encode()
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
    atomic_replace_bytes(folder / STATE, json.dumps({"files": state}).encode(), make_parents=True)
    return result
