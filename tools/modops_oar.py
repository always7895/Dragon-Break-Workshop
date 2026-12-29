"""Open Animation Replacer plays the first submod whose conditions pass, highest priority first; equal priorities have no defined order (OAR source, SortByPriority).
So an unconditional submod silences every other mod's conditional submod below it for the same file. A managed user.json moves it just under them."""
import json, re
from collections import Counter
from pathlib import Path
from modops_shared import (
    add_s, ap, arb_p, atomic_replace_bytes, gaf, gd, gseq, gt, hash_file, is_dict, is_int, isf, llt, mk, mp, nany,
    ndict, new, nv, nx, push, read_json_or, sha256_bytes, sitems, sk, slcf, sub2, uniq, veq, vge, vl, vle, vlt, vne,
    vupd,
)
from json import dumps as _jdumps
MOD_NAME, STATE, FALLBACK = "ModOps - MCM Presets", ".modops-animation-order.json", 10  # below 10 the author wants every other mod to win
_IN = re.compile(r"(meshes/actors/.+/animations/)openanimationreplacer/([^/]+/[^/]+)/(.+)")
def submods(trees):
    clips = {}
    out = []
    won = {r[0]: (owner, r[1]) for owner, rows in trees if owner != MOD_NAME for r in rows if "/openanimationreplacer/" in r[0]}
    for name in won:
        if new(name, ".hkx") or not (m := _IN.fullmatch(name)): continue
        add_s(clips, (m[1], m[2]), m[1] + re.sub(r"(?:^|(?<=/))_variants_([^/]+)/.*", r"\1.hkx", m[3]))
    for name, (owner, path) in won.items():
        if not (m := _IN.fullmatch(name)) or vne(m, 3, "config.json"): continue
        source, path = won.get(name[:-11] + "user.json", ("", path))
        if ndict(data := read_json_or(path, None)) or not is_int(data.get("priority")) or data.get("disabled"): continue
        folder = f"{m[2].split('/')[0]}/{other.casefold()}" if (other := data.get("overrideAnimationsFolder")) else m[2]
        off = [slcf(str(d.get("path"))) for k in ("replacementAnimDatas", "disabledAnimations")
               for d in gseq(data, k) if is_dict(d) and (d.get("disabled") or veq(k, 0, "d"))]
        out.append(mk('folder owner player data priority files open',
            name[:-12], owner, source == "<overwrite>", data, data["priority"],
            {f for f in gt(clips, (m[1], folder)) if nany((p.endswith(f[vl(m, 1):]) for p in off))},
            all(is_dict(c) and c.get("disabled") for c in gseq(data, "conditions")),
        ))
    return out
def order(rows):
    free = {}
    moved = {}
    floor = {}
    silent = Counter()
    for r in rows:
        for f in () if r["open"] else r["files"]: push(free, f, r)
    for r in sk((r for r in rows if r["open"]), lambda r: -r["priority"]):
        under = [c for f in r["files"] for c in gt(free, f) if vne(c, "owner", r["owner"]) and vle(c, "priority", r["priority"])]
        silent.update((c["owner"], r["owner"]) for c in under)
        below = [c["priority"] for c in under if vge(c, "priority", FALLBACK) and nv(r, "player")] + [p for f in r["files"] if (p := floor.get(f,
                r["priority"] + 1)) <= r["priority"]]
        if below: moved[r["folder"]] = min(below) - 1
        floor.update(dict.fromkeys(r["files"], moved.get(r["folder"], r["priority"])))
    return moved, silent
def equal_priority_ties(rows, *, moved=None):
    n = len(rows)
    orig = [(moved or {}).get(r["folder"], r["priority"]) for r in rows]
    prio = list(orig)
    by_f = {}
    ov_c = [set() for _ in rows]
    ov_a = [set() for _ in rows]
    for i, r in enumerate(rows):
        for f in r["files"]: push(by_f, f, i)
    for idxs in by_f.values():
        for a in idxs:
            vupd(ov_a, a, (b for b in idxs if b != a))
            vupd(ov_c, a, (b for b in idxs if vne(rows[b], "owner", sub2(rows, a, "owner"))))
    comps = []
    for p in sorted({orig[i] for i in range(n) if ov_c[i]}):
        gset = {i for i in range(n) if ov_c[i] and veq(orig, i, p)}
        seen = set()
        for i in sorted(gset):
            if i in seen: continue
            comp = []
            stk = [i]
            while stk:
                if (cur := stk.pop()) not in seen:
                    seen.add(cur)
                    comp.append(cur)
                    stk.extend(ov_c[cur] & gset - seen)
            if llt(comp, 2): continue
            oc = sk(comp, lambda idx: (-idx, sub2(rows, idx, "folder")))
            sh = set().union(*(sub2(rows, a, "files") & sub2(rows, b, "files") for k, a in enumerate(oc)
                               for b in oc[k + 1:] if vne(rows[a], "owner", sub2(rows, b, "owner"))))
            if sh: ap(comps, p, oc, len(sh))
    def _shift(start, d, allow_p=False):
        if sub2(rows, start, "player") and not allow_p: return False
        cand = list(prio)
        q = [start]
        cand[start] += d
        while q:
            pu = cand[u := q.pop()]
            ru = rows[u]
            if d > 0 and ru["open"] and nv(ru, "player") and vlt(orig, u, FALLBACK) and pu >= FALLBACK: return False
            for j in ov_a[u]:
                if (cand[j] - pu) * d > 0: continue
                rj = rows[j]
                if (orig[j] - orig[u]) * d > 0 or (veq(orig, j, orig[u]) and (j - u) * d > 0 and vne(rj, "owner", ru["owner"])):
                    if rj["player"] and not allow_p: return False
                    cand[j] = pu + d
                    q.append(j)
        prio[:] = cand
        return True
    for _ in range(n * n + 1):
        pair = nx(((lo, hi) for hi in range(n - 1, -1, -1)
                     for lo in sorted((j for j in ov_c[hi] if j < hi and veq(prio, j, prio[hi])), reverse=True)))
        if pair is None: break
        lo, hi = pair
        if not (_shift(lo, -1) or _shift(hi, 1, sub2(rows, lo, "player") and sub2(rows, hi, "player")) or _shift(hi, 1, True) or _shift(lo, -1, True)): break
    offsets = {sub2(rows, i, "folder"): prio[i] for i in range(n) if vne(prio, i, orig[i])}
    ties = [mk('priority owners folders shared_files offsets',
        p, uniq((sub2(rows, i, "owner") for i in oc)), [sub2(rows, i, "folder") for i in oc], ns, {sub2(rows, i,
                "folder"): prio[i] for i in oc if vne(prio, i, orig[i])},
    ) for p, oc, ns in comps]
    return ties, offsets
def apply(ctx, trees=None, *, resolve_ties=False):
    rows = submods(__import__("modops_rules").scan(ctx) if trees is None else trees)
    (moved, silent), folder = order(rows), mp(ctx, MOD_NAME)
    ties, tie_offsets = equal_priority_ties(rows, moved=moved)
    effective = {**moved, **tie_offsets} if resolve_ties else moved
    old = gd(read_json_or(folder / STATE, {}), "files")
    state = {}
    files = {
        at + "/user.json": _jdumps({**r["data"], "priority": effective[at]}, ensure_ascii=False, indent=1).encode()
        for r in rows if (at := r["folder"]) in effective
    }
    result = mk('moved silenced ties changed',
        sorted(effective), {f"{a} < {b}": n for (a, b), n in sitems(silent)}, ties, 0,
    )
    if gaf(ctx, "dry") or not files and not old: return result
    for rel in sorted({*old, *files}):
        at = folder / rel
        want = sha256_bytes(files[rel]) if rel in files else None
        now = hash_file(at) if isf(at) else None
        yours = now not in (None, old.get(rel), want)
        if want or yours: state[rel] = old.get(rel) if yours else want
        if yours or now == want: continue
        if want: arb_p(at, files[rel])
        else: at.unlink()
        result["changed"] += 1
    arb_p(folder / STATE, _jdumps({"files": state}).encode())
    return result
