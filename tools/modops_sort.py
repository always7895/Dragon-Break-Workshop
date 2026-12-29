import collections, functools, heapq, io, json, os, re, shutil, struct, time, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from modops_shared import (
    REPO_ROOT, add_s, ap, ap_d, cf, cf_start, cfeq, cfin, cfk, cfne, cfnin, dec_r, exi, extcf, fmns, fsz, ga, gcf,
    geq, gin, gmap, gs, gs_s, gseq, gstr, gt, gt1, ig, is_dict, is_text, isd, isd_ns, isf, j0, j1, jc, jn, leq, lge,
    lgt, llt, lne, load_consts, mk, mp, nany, ncf, nexi, ng, nisd, nisf, nrm, nrx, nsw, ntext, nv, nx, pf, push,
    read_json, read_json_dict, read_json_or, relp, rtext, sk, slcf, stemcf, sub2, text_of, try_or, vapp, veq, vge,
    vgt, vin, vit, vl, vlt, vne, vnin, vs, vupd, write_json, wtext,
)
from collections import Counter as _Cnt, defaultdict as _dd
from functools import lru_cache as _lru
from json import dumps as _jdumps
from os.path import join as _pjoin
from re import I as _RI, compile as _rcomp, search as _rsearch, sub as _rsub
from struct import error as _serr
from zlib import decompress as _zdec, error as _zerr
from re import search as _rs
from struct import unpack_from as _upf
load_consts(globals(), "sort_rx")
def _RES(alt): return rf"(?<![a-z0-9])(?:{alt})(?![a-z0-9])"
_PLUGIN_EXTS = _QT25
_SHAPE_CACHE = {}
def _fields(kind, flags, body, *, skip_xxxx=False):
    lbl = kind.decode("latin-1")
    if flags & 0x40000:
        if llt(body, 4): raise ValueError(f"{lbl} compressed record is truncated")
        exp = _upf("<I", body, 0)[0]
        try: body = _zdec(body[4:])
        except _zerr as exc: raise ValueError(f"{lbl} compressed record failed to decompress") from exc
        if lne(body, exp): raise ValueError(f"{lbl} compressed record size mismatch")
    pos = 0
    big = None
    out = []
    while pos < len(body):
        _c0 = len(body)
        if pos + 6 > _c0: raise ValueError(f"{lbl} subrecord header is truncated")
        tag, size = _upf("<4sH", body, pos)
        pos += 6
        if big is not None:
            if tag == b"XXXX": raise ValueError(f"{lbl} consecutive XXXX subrecords")
            size, big = big, None
        if tag == b"XXXX":
            if size != 4 or pos + 4 > _c0: raise ValueError(f"{lbl} XXXX subrecord is broken")
            big = _upf("<I", body, pos)[0]
            if skip_xxxx:
                pos += 4
                continue
        if pos + size > _c0 or sum(c < 32 for c in tag) > 1: raise ValueError(f"{lbl} record is broken")
        ap(out, tag, body[pos:pos + size])
        pos += size
    if big is not None: raise ValueError(f"{lbl} dangling XXXX subrecord")
    return out
def _walk_plugin(path, *, shape=False):
    from modops_conflicts import read_tes4
    p = Path(path)
    st = p.stat()
    key = (os.path.normcase(os.path.normpath(os.path.abspath(p))), st.st_mtime_ns, st.st_size)
    if shape and key in _SHAPE_CACHE: return _SHAPE_CACHE[key]
    data = p.read_bytes()
    head = read_tes4(io.BytesIO(data), size := len(data))
    masters = tuple(m.casefold() for m in head["masters"])
    if shape and lne(set(masters), len(masters)): raise ValueError("duplicate masters")
    pos = head["start"]
    ends = []
    out = [("TES4", data[:head["start"]])] if shape else {}
    seen = _Cnt()
    while pos < size:
        while ends and (pos == sub2(ends, -1, 0) if shape else pos >= sub2(ends, -1, 0)):
            ends.pop()
            if shape: out.append(("END",))
        if pos + 24 > size: raise ValueError("truncated header")
        kind, rsz, flg, form = _upf("<4sIII", data, pos)
        if kind == b"GRUP":
            if rsz < 24 or pos + rsz > size or (shape and ends and pos + rsz > sub2(ends, -1, 0)): raise ValueError("bad GRUP size")
            ap(ends, pos + rsz, data[pos + 8:pos + 16])
            if shape: ap(out, "GRUP", data[pos + 8:pos + 24])
            pos += 24
        else:
            _c0 = pos + 24
            if (end := _c0 + rsz) > size or (shape and ends and end > sub2(ends, -1, 0)): raise ValueError("truncated record")
            if shape and form and form >> 24 > len(masters): raise ValueError("unresolved record master index")
            body = data[_c0:end]
            if shape: ap(out, "record", kind, flg & ~0x40000, form, data[pos + 16:_c0], tuple(_fields(kind, flg, body, skip_xxxx=True)))
            else:
                out[(form, seen[form])] = (kind, flg, body, tuple(g for _, g in ends))
                seen[form] += 1
            pos = end
    if not shape: return list(masters), head["flags"] & 0x281, out
    while ends and pos == sub2(ends, -1, 0):
        ends.pop()
        out.append(("END",))
    if ends: raise ValueError("unclosed group")
    res = (masters, head["flags"], out)
    if (time.time_ns() - st.st_mtime_ns > 2_000_000_000 and size == st.st_size
            and (st2 := try_or(p.stat, None, OSError)) is not None and (st2.st_mtime_ns, st2.st_size) == (st.st_mtime_ns, st.st_size)):
        if lge(_SHAPE_CACHE, 2048): _SHAPE_CACHE.clear()
        _SHAPE_CACHE[key] = res
    return res
def _promotion_shape(path): return _walk_plugin(path, shape=True)
def _records(path): return _walk_plugin(path)
def _promotion_proof(base, translation):
    from modops_translate import RECORD_SUBRECORDS
    unambiguous = frozenset(_QT24)
    text_fields = {k.encode(): frozenset(t.encode() for t in tags if t in unambiguous) for k, tags in RECORD_SUBRECORDS.items()}
    for k in _QT23: text_fields[k] = frozenset((b"FULL", b"DESC"))
    try:
        (ma, fa, a), (mb, fb, b) = _promotion_shape(base), _promotion_shape(translation)
        if ma != mb: return "master ordering differs; binary references cannot be compared safely"
        if fa != fb or lne(a, len(b)): return "plugin headers or record/group structure differ"
        for left, right in zip(a, b):
            if left == right: continue
            if vne(left, 0, "record") or vne(right, 0, "record") or left[:-1] != right[:-1]: return "record headers or group structure differ"
            if lne(left[-1], vl(right, -1)): return "record subrecord structure differs"
            for (ta, va), (tb, vb) in zip(left[-1], right[-1]):
                if (ta, va) == (tb, vb): continue
                if ta != tb or ta not in gt(text_fields, left[1]) or fa & 0x80: return "non-text or ambiguous subrecord differs"
                for val in (va, vb):
                    if not val.endswith(b"\0") or b"\0" in val[:-1]: return "ambiguous inline text payload"
                    if any(ord(c) < 32 and c not in "\t\r\n" for c in val[:-1].decode()): return "ambiguous inline text control characters"
        return
    except (OSError, ValueError, _serr, _zerr) as exc: return 'binary safety proof failed: {}: {}'.format(type(exc).__name__, exc)
_COMPILED_CATEGORY_RULES = tuple((CATEGORIES[i], _rcomp(p, _RI)) for i,
    p in read_json(REPO_ROOT / 'config/sort-categories.json'))
_CATEGORY_ALIASES = {k: cat for cat in CATEGORIES for k in (cat.casefold(), _QR100.sub("", cat).casefold())}
def entry_category(entry):
    if (override := entry.get("category")) is not None:
        if ntext(override): raise ValueError("category must be a string")
        if (cat := _CATEGORY_ALIASES.get(_QR101.sub(r"\1 ", override.strip()).casefold())) is None: raise ValueError(f"unknown category: {override}")
        return cat
    if (kind := gcf(entry, "kind")) in _QT22: return kind.title()
    name = str(gs(entry, "name"))
    return "Translation" if _QR102.search(name) else ("Patches" if entry.get("patch_for") or _QR103.search(name) else next((cat for cat,
        pat in _COMPILED_CATEGORY_RULES if pat.search(name)), "Core"))
def category_counts(entries):
    counts = dict.fromkeys(CATEGORIES, 0)
    for e in entries: counts[entry_category(e)] += 1
    return counts
def topological(nodes, predecessors, rank=None):
    nodes = list(nodes)
    if lne(nodes, len(set(nodes))): raise ValueError("duplicate entries")
    available = set(nodes)
    dep = {n: set(gt(predecessors, n)) for n in nodes}
    after = {n: [] for n in nodes}
    if any(n in s or not s <= available for n, s in dep.items()): raise ValueError("invalid dependency reference")
    for n, req in dep.items():
        for p in req: vapp(after, p, n)
    rank, pos, ordered = rank or {}, {n: i for i, n in enumerate(nodes)}, []
    key = lambda n: (rank.get(n, pos[n]), pos[n], n)  # pos is unique: the node itself is never compared
    heapq.heapify(ready := [key(n) for n, req in dep.items() if not req])
    while ready:
        ordered.append(picked := heapq.heappop(ready)[2])
        for n in after[picked]:
            dep[n].remove(picked)
            if nv(dep, n): heapq.heappush(ready, key(n))
    if lne(ordered, len(nodes)): raise ValueError("dependency cycle")
    return ordered
def _pbr_kind(name, rx): return nrx(_NEG_PBR, s := text_of(name)) and bool(rx.search(s))
def _has_pbr_name(name): return _pbr_kind(name, _PBR_ANY)
@_lru(4096)
def _pbr_size(root, _mtime):
    paths, sizes = sorted(p for d, _,
            names in os.walk(root / "textures/pbr") for n in names if (p := _pjoin(d, n).casefold()).endswith(".dds") and nrx(_MAP, p)), []
    for p in paths[::max(1, len(paths) // 16)]:
        with open(p, "rb") as f: sizes += [max(_upf("<2I", head, 12))] if leq(head := f.read(20), 20) else []
    return sorted(sizes)[len(sizes) // 2] if sizes else None
def _pbr_dir_token(root):
    top = os.stat(root).st_mtime_ns
    pbr = root / 'textures/pbr'
    if not isd(pbr): return top
    sub = top
    for dp, _, _ in os.walk(pbr):
        try: sub = max(sub, os.stat(dp).st_mtime_ns)
        except OSError: pass
    return sub
def quality_vfs_rank(name, entry=None, root=None):
    try:
        pbr = root is not None and (
            any(ncf(c) == "pbrnifpatcher" and isd(c) for c in Path(root).iterdir())
            or isd(Path(root, "textures", "pbr"))
        )
    except OSError: pbr = False
    nm = str(name)
    full = f"{name} {gstr(entry or {}, 'file_name')}"
    if entry_category(d := {**(entry or {}), "name": name}) == "Translation" and nany((d.get(k) for k in _QT21)): return 0
    if _pbr_kind(name, _PBR_BASE): return 1
    if _pbr_kind(name, _PBR_AIO): return 0.95
    if pbr or _has_pbr_name(full):
        try: size = _pbr_size(Path(root), _pbr_dir_token(Path(root))) if root is not None else None
        except OSError: size = None
        if size is not None: return 0.9 * (1 - min(size, 8192) / 8192)
        if _QR_8K.search(full): return 0.0
        if _QR_4K.search(full): return 0.45
        if _QR_2K.search(full): return 0.675
        if _QR_1K.search(full): return 0.7875
        try: has_bsa = root is not None and any(extcf(c) == ".bsa" and isf(c) for c in Path(root).iterdir())
        except OSError: has_bsa = False
        return 0.55 if has_bsa else 0
    if _QR_CM.search(full): return 2
    return (3.5) if (_QR_S2X.search(nm)) else (3 if _QR_HP.search(full) and nrx(_QR_DW, full) else (5 if _QR_HD2.search(full) else (6 if _QR_LEG.search(full) else 4)))
def sort_mod_priority(selected, dependencies, rules=(), *, sealed_rules=None, name_key=str.casefold, rank=None):
    selected = list(selected)
    canon = {name_key(n): n for n in selected}
    dep_map = {name_key(k): v for k, v in (dependencies or {}).items()}
    deps = {n: [canon[k] for p in dep_map.get(name_key(n), ()) if (k := name_key(p)) in canon and vne(canon, k, n)] for n in selected}
    topological(selected, deps)
    reverse = {n: [] for n in selected}
    for node, parents in deps.items():
        for p in parents: vapp(reverse, p, node)
    def _reach(src, dst):
        seen = {src}
        stk = [src]
        while stk:
            cur = stk.pop()
            if cur == dst: return True
            for nxt in reverse.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stk.append(nxt)
        return False
    def _pairs(rs):
        for r in (rs or ()):
            if geq(r, "kind", "mod_after") and (ku := name_key(r["dependency"])) in canon and (kv := name_key(r["mod"])) in canon:
                if (u := canon[ku]) != (v := canon[kv]): yield u, v
    for u, v in _pairs(sealed_rules): vapp(reverse, u, v)
    topological(selected, reverse)
    for u, v in _pairs(rules):
        if not _reach(v, u): vapp(reverse, u, v)
    return topological(selected, reverse, rank=rank)
def pgpatcher_priority(names):
    names = list(names)
    pg = [n for n in names if cfeq(n, "pgpatcher output")]
    built = [n for n in names if cfin(n, _QT20)]
    if not pg and not built: return names
    keep = _QT19
    top = [n for n in names if keep.match(n.casefold())] if pg else []
    return top + pg + built + [n for n in names if n not in top and n not in pg and n not in built]
def sort_plugin_order(plugins, masters, rank=None): return topological(plugins, masters, rank)
def cht_safe_priority(ctx, ordered, entries, disabled=()):
    from modops_conflicts import effective_load_order, plugin_paths, scan_files
    from modops_translate import Scan, _Strings, _decoded_copy, active_plugins, fit_row, fit_table, plugin_copies, resource_providers, runtime_resources
    result, entries = list(ordered), tuple(entries)
    names = {n.casefold(): n for n in result}
    if lne(names, len(result)): raise ValueError("duplicate modlist names")
    disabled_keys = {n.casefold() for n in disabled}
    enabled = [n for n in reversed(result) if cfnin(n, disabled_keys)]
    sc = Scan()
    def _candidate_providers():
        if ga(ctx, "profile_dir") is None or ga(ctx, "game") is None or nisf(pfile := pf(ctx, "plugins.txt")): return
        vis = plugin_paths(ctx.mo2, ga(ctx, "game"), enabled)
        seen_dis = {cf(s) for raw in rtext(pfile).splitlines() if (s := raw.strip()) and nsw(s, "#") and nsw(s, "*")}
        act = list(active_plugins(ctx.profile_dir))
        act_cf = {cf(p) for p in act}
        for name in vis:
            if (k := cf(name)) not in act_cf and k not in seen_dis:
                act.append(name)
                act_cf.add(k)
        return runtime_resources(ctx, enabled, effective_load_order(act, vis))[0]
    provs = try_or(_candidate_providers, None, (ValueError, OSError, AttributeError, TypeError))
    if provs is None: provs = resource_providers(ctx.mo2, enabled, ga(ctx, "game"))
    sc.ctx, sc.enabled, sc.priority, sc.providers, sc.cache = ctx, enabled, {n: i for i, n in enumerate(enabled)}, provs, {}
    sc.strings = _Strings(sc.providers)
    fits = fit_table(sc)
    translations = {cf(e["name"]) for e in entries if e.get("name") and entry_category(e) == "Translation"}
    reported = {(cfk(r, "plugin"), cfk(r, "translation_mod")) for r in fits}
    for key, chain in sorted(plugin_copies(sc).items()):
        copies = [_decoded_copy(sc, c) for c in chain]
        base = min(copies, key=ig("cht", "priority"))
        for copy in copies:
            if vlt(copy, "priority", 0) or cfnin(copy["mod"], translations) or (ident := (key, cfk(copy, "mod"))) in reported: continue
            ref = base if base is not copy else min((o for o in copies if o is not copy), key=ig("cht", "priority"))
            fits.append(fit_row(ref, copy, copies))
            reported.add(ident)
    fits.sort(key=lambda r: (cfk(r, "plugin"), r["translation_priority"]))
    copies_by_key = plugin_copies(sc)
    for row in fits:
        row["skeleton_fit"] = row["fit"]
        if veq(row, "fit", "MATCH"):
            ch = copies_by_key[cfk(row, "plugin")]
            if (reason := _promotion_proof(next(c for c in ch if veq(c, "priority", row["base_priority"]))["path"], next(c for c in ch if veq(c,
                    "priority", row["translation_priority"]))["path"])):
                row["fit"], row["reasons"] = "UNKNOWN", [reason]
    collisions = {p: (*col["losers"], col["winner"]) for col in scan_files(mp(ctx), enabled)
                  if (p := slcf(col["file"])) not in _QT18 and not p.endswith(".mohidden")}
    edges = set()
    for entry in entries:
        if (target := names.get(gcf(entry, "name"))) is None: continue
        for field in _QT17:
            refs = gseq(entry, field)
            for ref in ((refs,) if is_text(refs) else refs):
                if (other := names.get(cf(ref))) is not None and other != target: edges.add((other, target) if field == "before" else (target, other))
    def pos_of(o): return {n: i for i, n in enumerate(o)}
    cur_pos = pos_of(result)
    n_ord = len(cur_pos)
    def pwin_one(ch, rk): return min(ch, key=lambda c: rk.get(c["mod"], n_ord + 1) if vge(c, "priority", 0) else n_ord)["mod"]
    cur_plug = {k: pwin_one(ch, cur_pos) for k, ch in vit(sc.cache, "copies")}
    cur_col = {p: min(owners, key=cur_pos.__getitem__) for p, owners in collisions.items()}
    by_mod_col = _dd(list)
    by_mod_plug = _dd(list)
    by_mod_edge = _dd(list)
    for p, owners in collisions.items():
        for m in owners: vapp(by_mod_col, m, (p, owners))
    for k, ch in vit(sc.cache, "copies"):
        for m in {c["mod"] for c in ch if vge(c, "priority", 0)}: vapp(by_mod_plug, m, (k, ch))
    for h, l in edges:
        vapp(by_mod_edge, h, (h, l))
        vapp(by_mod_edge, l, (h, l))
    prio = sk(range(len(fits)), lambda i: (cfk(fits[i], "plugin"), -sub2(fits, i, "translation_cht"), -sub2(fits, i, "translation_priority")))
    rows = [{**r, 'status': "", 'reason': "", 'changed_paths': []} for r in fits]
    def consider(i):
        nonlocal result, cur_pos
        row = rows[i]
        row["changed_paths"] = []
        plugin = cfk(row, "plugin")
        provider = names.get(cfk(row, "translation_mod")) if vge(row, "translation_priority", 0) else None
        winner = cur_plug.get(plugin)
        def block(st, rsn):
            row["status"], row["reason"] = st, rsn
            return False
        if _QR104.fullmatch(plugin): return block("blocked", "load-order-generated plugin is not promotable")
        if vne(row, "fit", "MATCH"): return block(row["fit"].lower(), jc(row["reasons"]) or "translation fit is not MATCH")
        if provider is None: return block("blocked", "game Data cannot be moved")
        if winner == provider:
            return block(row["status"], row["reason"]) if veq(row, "status", "promoted") else block("already_wins", "matching translation already wins")
        if any(cfeq(o["plugin"], plugin) and veq(o, "skeleton_fit", "MATCH")
               and cfeq(o["translation_mod"], (winner or "").casefold()) for o in fits):
            return block("existing_match_wins", "another matching translation already wins")
        if winner is None: return block("blocked", "winning provider cannot be moved above")
        chain = copies_by_key[plugin]
        w_path = next(c for c in chain if veq(c, "mod", winner))["path"]
        t_path = next(c for c in chain if veq(c, "priority", row["translation_priority"]))["path"]
        if (reason := _promotion_proof(w_path, t_path)):
            row["fit"], row["reasons"] = "UNKNOWN", [reason]
            return block("unknown", reason)
        proposed = result.copy()
        proposed.remove(provider)
        proposed.insert(proposed.index(winner), provider)
        old_pos = cur_pos
        new_pos = pos_of(proposed)
        broken = sorted({(h, l) for h, l in by_mod_edge[provider] if vlt(old_pos, h, old_pos[l]) and vgt(new_pos, h, new_pos[l])})
        changed = {p for p, owners in by_mod_col[provider] if vne(cur_col, p, min(owners, key=new_pos.__getitem__))}
        changed |= {k for k, ch in by_mod_plug[provider] if k != plugin and vne(cur_plug, k, pwin_one(ch, new_pos))}
        changed.discard(plugin)
        if broken or changed:
            row["changed_paths"] = sorted(changed)
            parts = (["priority constraints: " + jc((f"{a} above {b}" for a, b in broken))] if broken else []) + (
                ["other VFS winners would change"] if changed else []
            )
            return block("blocked", jc(parts))
        result = proposed
        cur_pos = new_pos
        for p, owners in by_mod_col[provider]: cur_col[p] = min(owners, key=new_pos.__getitem__)
        for k, ch in by_mod_plug[provider]: cur_plug[k] = pwin_one(ch, new_pos)
        row["status"], row["reason"] = _QT105
        return True
    while any(consider(i) for i in prio): pass
    return result, rows
def cht_new_unsafe_winners(ctx, proposed_high_first, disabled, fit_rows):
    from modops_conflicts import ordered_mods, plugin_paths
    from modops_translate import GAME_LABEL
    dis = {n.casefold() for n in disabled}
    old = plugin_paths(ctx.mo2, ctx.game, list(ordered_mods(ctx.profile_dir)))
    proposed = plugin_paths(ctx.mo2, ctx.game, [n for n in reversed(list(proposed_high_first)) if cfnin(n, dis)])
    unsafe = []
    for row in fit_rows:
        if vnin(row, "fit", _QT16) or (winner := proposed.get(key := cfk(row, "plugin"))) is None: continue
        provider = winner["provider"]
        is_data = geq(row, "translation_priority", -1)
        if (is_data and provider is not None) or (not is_data and (provider is None or cfne(provider, cfk(row, "translation_mod")))): continue
        prev = old.get(key)
        old_prov = prev["provider"] if prev is not None else None
        if prev is not None and ((old_prov is None and provider is None) or (old_prov is not None and provider is not None and cfeq(old_prov,
                provider.casefold()))): continue
        fit = row["fit"]
        reasons = list(row["reasons"])
        if fit == "MATCH" and prev is not None and (reason := _promotion_proof(prev["path"], winner["path"])): fit, reasons = "UNKNOWN", [reason]
        if fit != "MATCH": unsafe.append(mk('plugin old_provider new_provider translation_mod base_mod fit reasons', row["plugin"],
                GAME_LABEL if prev is not None \
                    and old_prov is None else old_prov, GAME_LABEL if provider is None else provider, None if is_data else row[
                            "translation_mod"], row.get("base_mod"), fit, reasons))
    return unsafe
NORDIC_UI = "nordic ui - interface overhaul"
def _ui_subject(name): return {t[:-2] if t.endswith("ie") and lgt(t, 5) else t for t in re.findall(r"[a-z]{3,}", name.casefold().replace("quick loot",
        "quickloot")) if t not in _UI_NOISE}
def _swf_skyui_state(path):
    raw = path.read_bytes()
    if llt(raw, 16) or raw[:3] not in _QT15: return "corrupt"
    if raw[:3] == b"ZWS": return "valid"
    try: payload = (_zdec(raw[8:]) if raw[:1] == b"C" else raw).lower()
    except _zerr: return "corrupt"
    return "skyui" if b"skyui" in payload or b"ski_" in payload else "plain"
def _paper_map(root, top):
    lod = root / "meshes/terrain/tamriel"
    tex = root / "textures/terrain/tamriel"
    return (True) if (any(n.startswith("fwmf") and n.endswith(".ini") for n in top) or any(isf(tex / n) for n in _QT14)) else (isf(lod / "tamriel.32.0.0.btr") and nany((any(lod.glob(f"tamriel.{n}.*.btr")) for n in _QT13)))
_UPGRADE_CHAINS = None
def _upgrade_chains():  # (legacy_rx, successor_rx) from config/renewal-slots.json, loaded once
    global _UPGRADE_CHAINS
    if _UPGRADE_CHAINS is None:
        try: _UPGRADE_CHAINS = tuple((_rcomp(c["legacy"], _RI), _rcomp(c["successor"],
            _RI)) for c in gt(read_json(Path(__file__).resolve().parents[1] / 'config/renewal-slots.json'), "upgrade_chains"))
        except (OSError, ValueError, KeyError, TypeError, re.error): _UPGRADE_CHAINS = ()
    return _UPGRADE_CHAINS
_VER = r"(?:v\d+(?:\.\d+)*|\d+\.\d+(?:\.\d+)*)"
def _dup_stem(s):  # keeps pbr/parallax/part: an addon never collapses onto its base
    s = _rsub(rf"(?:\s+{_VER})?$", "", s, flags=_RI)
    while (t := _rsub(rf"(?:\s*[-\u2014]\s*|\s+)(?:se|sse|hq|8k|4k-2k|4k|2k-1k|2k|1k|optimized|downscale|lite|reduced|{_VER})$", "", s, flags=_RI)) != s: s = t
    return j1(s.split()).casefold()
def _dup_score(s): return next((v for v, alt in _QT12 if _rs(_RES(alt), s, _RI)), 1)
def _subject(name): return set(_QR107.findall(_SUPERSEDED.sub("", name).casefold())) - _QT11
def _read_low(p, fold=str.casefold):
    try: return fold(dec_r(p.read_bytes()))
    except OSError: return ""
def _oar_fem(p):  # an OAR config.json gating on IsFemale directly or through a non-empty condition preset
    if not (raw := _read_low(p)): return False
    try: doc = json.loads(raw)
    except ValueError: return "isfemale" in raw
    cj = _jdumps(doc.get("conditions")) if is_dict(doc) else ""
    return is_dict(doc) and bool(doc.get("conditionpresets") or "isfemale" in cj or '"condition": "preset"' in cj)
def _hkx_leak(base):  # .hkx males can play: loose, or DAR/OAR without IsFemale
    if nisd(base): return False
    for p, s in ((p, [s.casefold() for s in p.relative_to(base).parts]) for p in base.rglob("*") if isf(p)):
        if not s[-1].endswith(".hkx") or "female" in s: continue
        if (k := nx((i for i, t in enumerate(s) if t in _QT10))) is None:
            if "male" not in s[:-1]: return True
        elif sub2(s, k, 0) == "d":  # only this file's own DAR ancestors, never a sibling condition folder
            if (c := j0((_read_low(d / "_conditions.txt") for d in p.parents[:len(s) - k - 1]))) and "isfemale" not in c: return True
        elif (cfgs := [d / "config.json" for d in p.parents[:len(s) - k - 1] if isf(d / "config.json")]) and nany((_oar_fem(c) for c in cfgs)): return True
    return False
def _female_leak(anim):  # character/animations, or a mod root (plus horse/mount)
    return _hkx_leak(anim) if (ncf(anim), ncf(anim.parent)) == _QT9 else any(_hkx_leak(anim / "meshes/actors" / s) for s in _QT8)
def _text_mod(name): return bool(_UI_PINNED.match(name) or _UI_CHT.search(name)) or cf_start(name, "zz - ")
def _shipped(root):
    files = (_pjoin(d, n) for d, _, names in os.walk(root) for n in names)
    return (r for f in files if nsw(r := slcf(os.path.relpath(f, root)), _QT7))
def _code(data):
    from modops_translate import _pex_parse
    try: functions, _, names = _pex_parse(data)  # shortcut: starting values of variables are not compared, extend _pex_parse when one matters
    except (ValueError, IndexError, _serr): return
    def plain(a): return 2 if veq(a, 0, 2) else a[1].casefold() if veq(a, 0, 1) else tuple(a)
    return [(name.casefold(), [(op, [plain(a) for a in args]) for op, args in body]) for name, _, _, body in functions], {n for n in names if nsw(n, "::temp")}
def script_conflicts(mods_dir, ordered):
    from modops_vfs_engine import _plugin_masters
    owners = {}
    rows = []
    for mod in (m for m in ordered if not _text_mod(m)):
        for p in (Path(mods_dir, mod, "scripts")).glob("*.pex"): push(owners, ncf(p), (mod, p))
    @_lru(None)
    def header(mod):  # (own plugins, plugins it builds on)
        own = [p for p in (Path(mods_dir, mod)).iterdir() if extcf(p) in _PLUGIN_EXTS]
        return {ncf(p) for p in own}, {m.casefold() for p in own for m in _plugin_masters({"path": p})} | {ncf(p) + ext
                for p in (Path(mods_dir, mod)).glob("MCM/Config/*") for ext in _PLUGIN_EXTS}
    override = _lru(None)(lambda mod: all(f.endswith(".pex") and lgt(gt(owners, f[8:]), 1) for f in _shipped(Path(mods_dir, mod))))
    for script, found in sorted((k, v) for k, v in owners.items() if lgt(v, 1)):
        built = {mod: (int.from_bytes(data[8:16], "big") if (data := path.read_bytes())[:4] == b"\xfa\x57\xc0\xde" else 0, data[16:]) for mod, path in found}
        mods = list(built)
        addon = [m for m in mods if all(o == m or header(o)[0] & header(m)[1] for o in mods)]
        best = max(addon or mods, key=lambda m: (sub2(built, m, 0) + override(m) * 7776000, mods.index(m)))
        rows.append(mk('script winner expected rule mods', script, mods[-1], mods[-1] if sub2(built, best, 1) == sub2(built, mods[-1],
                1) or (code := _code(dict(found)[best].read_bytes())) and code == _code(
                        dict(found)[mods[-1]].read_bytes()) else best, "ADDON_OF_THE_OTHERS" if addon else "NEWER_BUILD", mods))
    return rows
def vfs_ui_map_guard(mo2_dir, available_high_first, disabled=(), *, extra_plugins=()):
    order, off, moves, mods_dir, skip = list(available_high_first), {}, [], Path(mo2_dir, "mods"), {cf(n) for n in disabled}
    enabled = [n for n in order if cfnin(n, skip)]
    tops = {}
    ui = {}
    for name in enabled:
        root = mods_dir / name
        tops[name] = {ncf(p) for p in root.iterdir()} if isd(root) else set()
        found = [p for top, rel in _QT6 if top in tops[name] for p in (root / rel).rglob("*") if isf(p)]
        ui[name] = {relp(p, root).casefold(): p for p in found}
    def pinned(n): return _UI_PINNED.match(n) is not None
    def guarded(n): return pinned(n) or cfin(n, ("skyui", NORDIC_UI))
    def live(): return [n for n in enabled if n not in off]
    def free(): return [n for n in live() if not guarded(n)]
    def move(name, base, below=0):
        order.remove(name)
        order.insert(order.index(base) + below, name)
        moves.append({"mod": name, "action": f"{'below' if below else 'above'} {base}"})
    def has_plugin(n): return any(t.endswith(_PLUGIN_EXTS) for t in tops[n])
    plugins = {t for n in enabled for t in tops[n] if t.endswith(_PLUGIN_EXTS)} | {cf(p) for p in extra_plugins}
    if nany((p.startswith("fwmf") and p.endswith(".esp") for p in plugins)): off.update({n: "ORPHAN_PAPER_MAP" for n in enabled if not guarded(n)
            and _paper_map(mods_dir / n, tops[n])})
    sup = [n for n in live() if _SUPERSEDED.search(n)]
    off.update({n: "SUPERSEDED_MOD" for n in sup if not guarded(n) and _subject(n) and any(_subject(n) <= _subject(o) for o in live() if o not in sup
            and nrx(_ADDON, o))})
    off.update({n: "FEMALE_ANIM_SHARED_LEAK" for n in free() if _FEM.search(n) and nrx(_QR108, n) and _female_leak(mods_dir / n)})
    lk = {n.casefold(): n for n in live()}
    if "relationship dialogue overhaul - update and mcm" not in lk and (rdo_l := lk.get("relationship dialogue overhaul - update and mcm - legacy settings loader")): off[rdo_l] = "ORPHAN_SETTINGS_LOADER"
    off.update({lk[d]: "DUPLICATE_EXCLUSIVE_MOD" for d, k in _DUPES.items() if d in lk and k in lk})
    def bare(n): return not guarded(n) and nany((t == "skse" or t.endswith((".bsa", *_PLUGIN_EXTS)) for t in tops[n]))
    off.update({n: "STANDALONE_TOOL_MOD" for n in live() if bare(n) and tops[n] & _TOOL_EXES})
    hp = r"\b(?:patch(?:es)?|consistency)\b"
    if nany((_QR109.match(o) and not _rs(hp, o, _RI) for o in live())):
        off.update({n: "ORPHAN_HAIR_PATCH" for n in free() if _rs(r"\bvanilla hair remake\b.*" + hp, n, _RI)})
    if any(_MODERN_TEX.search(o) and not (bare(o) and _OBSOLETE_TEX.search(o)) for o in live()): off.update({n: "OBSOLETE_DOWNSCALE_PACK" for n in live() if bare(n) and _OBSOLETE_TEX.search(n)})
    stem = {n: _dup_stem(n) for n in live()}
    meta = {"meta.ini", ".modops-install.json", "pics", "images", "photos", "docs", "readme.txt"}
    for n in [n for n in live() if bare(n) and not tops[n] & {"pbrnifpatcher", "lightplacer"} and lge(stem[n], 5)]:
        if any(o != n and veq(stem, o, stem[n]) and "textures" in tops[n] & tops[o] and tops[n] - meta <= tops[o]
           and (bare(o) or _dup_score(o) >= 3) and _dup_score(o) > _dup_score(n) for o in live()): off[n] = "LOWER_RES_DUPLICATE"
    for lx, sx in _upgrade_chains():  # only a real base successor (never an addon/CHT/legacy pack) retires it
        if any(sx.search(o) and not (lx.search(o) or _ADDON.search(o) or _UI_CHT.search(o) or _SUPERSEDED.search(o) or _OBSOLETE_TEX.search(o)) for o in live()): off.update({n: "SUPERSEDED_BY_UPGRADE_CHAIN" for n in free() if lx.search(n)})
    def hph(n): return _QR110.search(n) and "meshes" in tops[n]
    def cas(n): return (mods_dir / n / "meshes/actors/character/character assets").rglob("*.nif")
    def big(n): return any(ncf(p) == "femalehead.nif" and fsz(p) > 2e5 for p in cas(n))
    if "high poly head.esm" not in plugins and nany((not hph(n) and big(n) for n in live())): off.update({n: "ORPHAN_HPH_MOD" for n in free() if hph(n)})
    swf = {n: {rel: _swf_skyui_state(p) for rel, p in vit(ui, n) if rel.startswith("interface/") and rel.endswith(".swf")} for n in live()}
    off.update({n: "CORRUPT_SWF" for n in free() if "corrupt" in swf[n].values()})
    core = {f"interface/{n}" for n in CORE_SKYUI_SWFS}
    names = live()
    has_dll = {n: "skse" in tops[n] and any((mods_dir / n / "skse/plugins").rglob("*.dll")) for n in names if ui[n]}
    if any(tops[n] & {"skyui_se.esp", "skyui_se.bsa"} or any(geq(swf[n], r, "skyui") for r in core) for n in names):
        for i, name in enumerate(names):
            if guarded(name) or not (plain := [r for r in core if geq(swf[name], r, "plain")]): continue
            if any(cfeq(o, "skyui") or tops[o] & {"skyui_se.esp", "skyui_se.bsa"} or any(geq(swf[o], r,
                    "skyui") for r in plain) for o in names[i + 1:]): off[name] = "VANILLA_SWF_REGRESSION"
    if nany(("interface/deardiary/config.txt" in ui[n] for n in live())):
        off.update({n: "ORPHAN_UI_SKIN" for n in live()
                    if not guarded(n) and any(r.startswith("interface/deardiary/") for r in ui[n]) and nv(has_dll, n) and not has_plugin(n)})
    names = live()
    nordic = nx((n for n in names if cfeq(n, NORDIC_UI)))
    icons = {f"interface/{n}menu.swf" for n in _QT5}
    for name in reversed(names[:names.index(nordic)] if nordic else []):
        if guarded(name) or llt(icons & ui[name].keys(), 2) or has_dll[name] or _UI_STYLED.search(name): continue
        move(name, nordic, 1)
    for skin in [n for n in names if ui[n] and n != nordic and not guarded(n) and nv(has_dll, n) and _UI_RESKIN.search(n)]:
        above = [n for n in order[:order.index(skin)] if n in has_dll and n not in off and ui[n].keys() & ui[skin].keys()]
        stop = max((i for i, n in enumerate(above) if pinned(n) or _UI_CHT.search(n)), default=-1)
        if (bases := [n for n in above[stop + 1:] if _ui_subject(skin) & _ui_subject(n) and (has_dll[n] or nrx(_UI_RESKIN, n))]): move(skin, bases[0])
    upd = _QT4
    for n in [n for n in free() if tops[n] & {"textures", "meshes"} and upd.match(n)]:
        above = order[:order.index(n)]
        pre = upd.match(n)[1].casefold()
        on = set(live())
        if " " not in pre: continue
        text = has_plugin(n) or tops[n] & {"interface", "scripts", "strings"}  # only text can hide a translation that lies between the fix and its base
        stop = max((i for i, o in enumerate(above) if text and (pinned(o) or _UI_CHT.search(o))), default=-1)
        if bases := [o for o in above[stop + 1:] if o in on and re.match(rf"{re.escape(pre)}(?:$|[\s\-_:(])", o, _RI) and nrm(upd, o)]: move(n, bases[0])
    on = set(live())
    contested = script_conflicts(mods_dir, [n for n in reversed(order) if n in on])
    for n in dict.fromkeys(r["expected"] for r in contested if vne(r, "winner", r["expected"])):  # up it goes, unless that changes the winner of any other file
        rows = [r for r in contested if n in r["mods"]]
        above = [o for o in order[:order.index(n)] if o in on]
        passed = above[above.index(base := min((r["winner"] for r in rows if veq(r, "expected", n)), key=order.index)):]
        if any(vne(r, "expected", n) and vin(r, "winner", passed) for r in rows): continue
        def wins(f): return nx((o for o in above if vin(f.split("/"), 0, tops[o]) and (_text_mod(o) or not f.endswith(".pex")) and isf(mods_dir / o / f)))
        if nany((wins(f) in passed for f in _shipped(mods_dir / n))): move(n, base)
    return order, off, moves
REPAIR_MOD = "EasyNPC Missing Asset Repair"
# Who may win a file: a translated copy of a plugin only while it carries the game data of the mod it translates, a patch always over the mod it is made for.
def _bare(vmad):  # script properties without their texts
    from modops_translate import _vmad_spans
    out = []
    last = 0
    for start, end, *_ in _vmad_spans(vmad, all_strings=True): out, last = [*out, vmad[last:start]], end
    return b"".join([*out, vmad[last:]])
def _damage(base, copy):
    from modops_translate import _SUBS
    (masters, flags, old), (masters2, flags2, new) = _records(base), _records(copy)
    if masters != masters2 or flags != flags2: return "it belongs to another version (masters or header differ)"
    if gone := len(old.keys() ^ new.keys()): return f"it belongs to another version ({gone} records only in one of them)"
    for (form, _), was in old.items():
        if (now := new[(form, _)]) == was: continue
        _c0 = was[0]
        text = _SUBS.get(_c0, frozenset()) | {b"FULL"}
        kind = _c0.decode("latin-1")
        try: a, b = _fields(*was[:3]), _fields(*now[:3])
        except (ValueError, _serr, _zerr) as exc: return '{} {:08X}: {}'.format(kind, form, exc)
        if (
            vne(now, 0, _c0) or vne(now, 3, was[3])
            or (now[1] & ~0x40000) != (was[1] & ~0x40000)
            or [t for t, _ in a] != [t for t, _ in b]
        ):
            return '{} {:08X} has other fields'.format(kind, form)
        gmst_str = _c0 != b"GMST" or any(v[:1].lower() == b"s" for t, v in a if t == b"EDID")
        for (tag, x), (_, y) in zip(a, b):
            if x == y or (tag in text and (tag != b"DATA" or gmst_str)) or tag == b"VMAD" and _bare(x) == _bare(y): continue
            if tag == b"CTDA" and leq(x, len(y)) and {i for i, (p, q) in enumerate(zip(x, y)) if p != q} <= {1, 2, 3, 10,
                    11}: continue  # bytes the game does not read
            return '{} {:08X}: {} is no text and was changed'.format(kind, form, tag.decode('latin-1'))
    return ""
def damage(mo2, base, copy):
    from modops_translate import _parsed
    stats = [(str(p), (s := os.stat(p)).st_size, s.st_mtime_ns) for p in (base, copy)]
    try: return _parsed(mo2, '{}|{}|truecopy2'.format(copy, base), stats, lambda: _damage(base, copy))
    except (OSError, ValueError, _serr, _zerr) as exc: return f"unreadable: {exc}"
def _plugins(folder): return [p for p in sorted(folder.iterdir()) if isf(p) and extcf(p) in EXTS] if isd(folder) else []
def _chains(mo2, high_first):
    out = _dd(list)
    for name in high_first:
        if nsw(name, "ModOps - "):
            for p in _plugins(Path(mo2, "mods", name)): vapp(out, ncf(p), (name, p))
    return out
def _base(chain): return nx((p for name, p in chain[1:] if nrx(TRANSLATION, name))) if TRANSLATION.search(sub2(chain, 0, 0)) else None
def _stale_scripts(mo2, high_first, plugins=()):
    from modops_translate import _archives, _BSAResource
    names = [n for n in high_first if nsw(n, "ModOps - ")]
    loose = {}
    for n in names:
        for p in (Path(mo2, "mods", n, "scripts")).glob("*.pex"): push(loose, ncf(p), (n, p))
    copies = {k: chain for k, chain in loose.items() if TRANSLATION.search(sub2(chain, 0, 0))}
    bases = {k: [b] for k, chain in copies.items() if (b := _base(chain))}
    rank = {stemcf(Path(p)): i for i, p in enumerate(plugins)}
    packed = {k: [] for k in copies.keys() - bases.keys()}
    for n in names if packed else ():
        if TRANSLATION.search(n): continue
        for bsa in (Path(mo2, "mods", n)).glob("*.bsa"):
            try: rows = _archives.bsa_inventory(bsa)
            except (OSError, ValueError, _serr): continue
            for r in rows:
                folder, _, file = (rel := slcf(r["name"])).rpartition("/")
                if folder == "scripts" and file in packed: vapp(packed, file, (rank.get(stemcf(bsa), -1), _BSAResource(bsa, rel, r)))
    for k, found in packed.items(): bases[k] = [r for i, r in found if i == max(i for i, _ in found)]  # the game takes the archive of the last plugin; any of them while the order is unknown
    for k, chain in sorted(copies.items()):
        try: codes = [c for b in bases[k] if (c := _code(b.read_bytes()))]
        except (OSError, ValueError, _serr, _zerr): continue
        if codes and _code(sub2(chain, 0, 1).read_bytes()) not in codes: yield sub2(chain, 0, 1), sub2(chain, 0,
                0), "its code is not that of the script it translates"
def unsafe(mo2, high_first, plugins=()):
    return [*((sub2(chain, 0, 1), sub2(chain, 0, 0), why) for _, chain in sorted(_chains(mo2, high_first).items()) if lgt(chain, 1) and (
        base := _base(chain)) and (why := damage(mo2, base, sub2(chain, 0, 1)))),
            *_stale_scripts(mo2, high_first, plugins)]
def _load_order(ctx): return rtext(p, "utf-8-sig").splitlines() if isf(p := pf(ctx, "loadorder.txt")) else []
def guard(ctx, high_first, off=(), *, snapshot=None):
    folder = mp(ctx, SOURCES)
    names = [n for n in high_first if n != SOURCES]
    live = [n for n in names if n not in off]
    rows = []
    while found := unsafe(ctx.mo2, live, _load_order(ctx)):
        if snapshot: snapshot(ctx, mod_files=[p for p, _, _ in found])
        for p, name, why in found:
            if not (script := extcf(p) == ".pex") and nexi(kept := folder / p.name):
                folder.mkdir(exist_ok=True)
                shutil.copy2(p, kept)
            p.replace(next(q for n in range(99) if nexi(q := p.with_name(p.name + ".mohidden" + f".{n}" * (n > 0)))))
            ap_d(rows, 'plugin mod why', p.name, name, why)
            print('[cht] {} from {} no longer wins ({})'.format(p.name, name, why) + "; its texts are still used" * (not script))
    if rows: write_json(pf(ctx, "modops-truecopy.json"), {"schema": "modops.truecopy.v1", "moved": rows})
    if nisd(folder): return names
    known = _chains(ctx.mo2, live)
    for p in [*_plugins(folder), *folder.glob("*.mohidden")]:  # without the mod itself the copy would be the plugin
        plain = p.name.removesuffix(".mohidden")
        if (wanted := plain if cfin(plain, known) else plain + ".mohidden") != p.name: p.replace(p.with_name(wanted))
    return [*names, SOURCES]
def patch_edges(mo2, names):
    from modops_conflicts import read_tes4
    root = Path(mo2, "mods")
    owner = {}
    needs = {}
    for n in names:
        if n.startswith("ModOps - ") or TRANSLATION.search(n): continue
        for p in _plugins(root / n):
            add_s(owner, ncf(p), n)
            try:
                with open(p, "rb") as f: needs.setdefault(n, set()).update(m.casefold() for m in read_tes4(f, fsz(p))["masters"])
            except (OSError, ValueError, _serr): continue
    trees = {}
    out = {}
    _PATCH_TOPS = _QT3
    def files(n):
        if n not in trees:
            trees[n] = {cf(Path(d, f).relative_to(root / n)): os.path.getsize(Path(d, f))
                        for top in _PATCH_TOPS for d, _, fs in os.walk(root / n / top) for f in fs}
        return trees[n]
    for n, masters in needs.items():
        for other in set().union(*(gt(owner, m) for m in masters)) - {n}:
            if needs.get(other, set()) & {p for p, o in owner.items() if n in o}: continue  # they need each other
            if files(n).keys() & files(other).keys(): push(out, n, other)
    xpmf = {n: {relp(p, root / n).casefold() for p in (root / n / "skse/plugins/xpmf").rglob("*.json")} for n in names if nsw(n,
            "ModOps - ") and nrx(TRANSLATION, n) and (root / n / "skse/plugins/xpmf").is_dir()}
    for fw in (n for n, js in xpmf.items() if js and not _plugins(root / n) and _QR111.search(n) and nrx(_QR112, n)):
        for consumer in (o for o, js in xpmf.items() if o != fw and js & xpmf[fw]):
            if fw not in gt(out, consumer): push(out, consumer, fw)
    def faces(n, kind, ext): return {p.relative_to(root / n / kind).with_suffix("").as_posix().casefold() for p in (root / n / kind).rglob("*" + ext)}
    geom = "meshes/actors/character/facegendata/facegeom"
    tint = "textures/actors/character/facegendata/facetint"
    tints = {n: faces(n, tint, ".dds") for n in names if nsw(n, "ModOps - ") and isd(root / n / tint)}
    heads = {n: faces(n, geom, ".nif") for n in tints}
    for n, whole in ((n, t & heads[n]) for n, t in tints.items() if heads[n]):
        for other in (o for o in tints if o != n and nv(heads, o) and tints[o] & whole):
            if not needs.get(other, set()) & {p for p, o in owner.items() if n in o} and other not in gt(out, n): push(out, n, other)
    return {n: sorted(v) for n, v in out.items()}
def with_patches_above(ctx, entries):
    names = [e["name"] for e in entries]
    key = [(n, os.stat(p).st_mtime_ns if isd(p := mp(ctx, n)) else 0) for n in names]
    if (known := ga(ctx, "_patch_edges")) is None or vne(known, 0, key): known = ctx._patch_edges = (key, patch_edges(ctx.mo2, names))
    return [{**e, "after": [*(gseq(e, "after")), *sub2(known, 1, e["name"])]} if vin(e, "name", known[1]) else e for e in entries]
def problems(ctx):
    from modops_vfs_engine import ordered_mods
    high = [*reversed(ordered_mods(ctx.profile_dir))]
    place = {n: i for i, n in enumerate(high)}
    return [*('{}：{} 的中文版蓋過原模組，但遊戲資料不同（{}）'.format(p.name, name, why) for p, name, why in unsafe(ctx.mo2, high, _load_order(ctx))),
            *(f"{patch} 應該蓋過 {base}" for patch, bases in patch_edges(ctx.mo2, high).items() for base in bases if vgt(place, patch, place[base]))]
def repair_lowest_priority(names):
    return sk(names, lambda n: (cfeq(n, SOURCES.casefold()), cfeq(n, REPAIR_MOD.casefold())))
LABELS = read_json(REPO_ROOT / 'config/mo2-labels.json')
KINDS = {k: (i, k) for i, t in enumerate(LABELS["themes"]) for k in t["kinds"]}
def theme(entry):
    cat = "Generated" if (_UI_PINNED.match(entry["name"]) and vnin(entry, "name", (REPAIR_MOD, SOURCES)) and ng(entry, "modid")) else entry_category(entry)
    return KINDS.get(entry.get("subtype") if cat not in _QT2 else None) or (next(i for i, t in enumerate(LABELS["themes"]) if cat in t["from"]), "")
def label(place, lang): return (sub2(row, "kinds", place[1]) if place[1] else row)[lang] if (row := sub2(LABELS, "themes", place[0])) else ""
def _asset_keys(folder):  # namespaced loose:/bsa: keys + one * key per texture material set
    from modops_shared import _win_long_path
    loose = set()
    bsa_keys = set()
    todo = [(str(_win_long_path(folder)), "")]
    while todo:
        base, rel = todo.pop()
        try:
            if not os.path.isdir(base): continue
            with os.scandir(base) as found: rows = [(e, rel + ncf(e)) for e in found]
        except OSError: continue
        for e, r in rows:
            try: is_sub = isd_ns(e)
            except OSError: continue
            if is_sub:
                ap(todo, e.path, r + "/")
                continue
            if r == "meta.ini" or not nsw(r, _QT1): continue
            loose.add(r)
            if r.endswith(".bsa") and "/" not in r:
                try:
                    for bpath in __import__("modops_vfs_engine").bsa_paths(Path(e.path)):
                        bp = slcf(bpath).lstrip("./")
                        if bp and nsw(bp, _QT1): bsa_keys.add(bp)
                except (OSError, ValueError, _serr): pass
    mat = {"*" + _MAP.sub("", k.replace("textures/pbr/", "textures/")).removesuffix(".dds")
           for k in (loose | bsa_keys) if k.startswith("textures/") and k.endswith(".dds")}
    return {f"loose:{k}" for k in loose} | {f"bsa:{k}" for k in bsa_keys} | mat
def tarjan_scc(graph):
    idx, low, stack, on_s, out, cur = {}, {}, [], set(), [], 0
    for root in sorted(graph):
        if root in idx: continue
        work = [(root, iter(sorted(gt(graph, root))), True)]
        while work:
            v, nbrs, init = work[-1]
            if init:
                idx[v] = low[v] = cur
                cur += 1
                stack.append(v)
                on_s.add(v)
                work[-1] = (v, nbrs, False)
            for w in nbrs:
                if w not in idx:
                    ap(work, w, iter(sorted(gt(graph, w))), True)
                    break
                if w in on_s: low[v] = min(low[v], idx[w])
            else:
                work.pop()
                if work:
                    p = sub2(work, -1, 0)
                    low[p] = min(low[p], low[v])
                if veq(low, v, idx[v]):
                    comp = []
                    while True:
                        w = stack.pop()
                        on_s.discard(w)
                        comp.append(w)
                        if w == v: break
                    out.append(comp)
    return out
def classify_aio_breadth(folder_or_keys):
    keys = _asset_keys(folder_or_keys) if isinstance(folder_or_keys, (str, os.PathLike)) else set(folder_or_keys)
    raw = (k.split(":", 1)[1] if k.startswith(("loose:", "bsa:")) else k for k in keys if nsw(k, "*"))
    rels = [("textures/" + r[13:]) if r.startswith("textures/pbr/") else r for r in raw]
    doms = sorted({dom for dom, pfxs in _AIO_DOMAINS if any(r.startswith(tuple(pfxs)) for r in rels)})
    kind = "aio" if lge(doms, 3) else ("multi" if leq(doms, 2) else ("specific" if leq(doms, 1) else "empty"))
    return mk('kind domains breadth', kind, doms, len(doms))
def _tier14_slot(name, cat=None):
    low = cf(name)
    is_owned = low.startswith(_QT2000)
    if cat in ("Patches", "Translation") and not is_owned: return None
    for i, pfx in enumerate(_T14B_ORDER):
        if low.startswith(pfx): return 15, i
    for i, pfx in enumerate(_T14A_ORDER):
        if low.startswith(pfx): return 14, i
    return (15, len(_T14B_ORDER) - 3) if (low.startswith("modops - ") or low.startswith("modops_")) else (None)
def canonical_14tier_order(entries, mods_dir=None, *, masters_by_mod=None, disk_order=True):
    mcount = {cf(k): (int(v) if isinstance(v, (int, str)) else len(v)) for k, v in (masters_by_mod or {}).items()}
    ranked = []
    for idx, raw in enumerate(entries):
        e = raw if is_dict(raw) else {"name": str(raw)}
        nm = str(e["name"])
        cat = entry_category(e)
        tie = -idx if disk_order else idx
        t14 = _tier14_slot(nm, cat)
        if t14 is not None and t14[0] >= 14:
            key = (t14[0], t14[1], 0, tie)
        elif cat == "Patches":
            mc = mcount.get(cf(nm), len(gseq(e, "patch_for")) + len(gseq(e, "requires")))
            key = (12, mc, 0, tie)
        elif cat == "Translation":
            key = (13, 0, 0, tie)
        elif t14 is not None:
            key = (t14[0], t14[1], 0, tie)
        else:
            t_idx = theme(e)[0]
            aio_rk = 1
            if mods_dir and isd(Path(mods_dir, nm)):
                b = classify_aio_breadth(Path(mods_dir, nm))["breadth"]
                aio_rk = 0 if b >= 3 else (1 if b in (0, 2) else 2)
            key = (min(t_idx + 1, 11), aio_rk, 0, tie)
        ap(ranked, key, nm)
    low_to_high = [nm for _, nm in sk(ranked, ig(0))]
    return list(reversed(low_to_high))  # MO2 modlist.txt disk order: index 0 = highest VFS priority (Theme 14b)
def _blocks(low, above, group):
    inside = {n: i for i, n in enumerate(low)}
    need = _Cnt()
    for n in low: need.update(m for m in above[n] if m in inside)
    def fill(order):  # the mods of each block, or None when some find no place
        left = need.copy()
        ready = _dd(list)
        blocks = []
        for n in low:
            if nv(left, n): vapp(ready, group[n], n)
        for g in order:
            block = []
            todo = ready.pop(g, [])
            while todo:
                block.append(n := todo.pop())
                for m in (m for m in above[n] if m in inside):
                    left[m] -= 1
                    if nv(left, m): (todo if veq(group, m, g) else ready[group[m]]).append(m)
            blocks.append(block)
        return blocks if sum(map(len, blocks)) == len(low) else None
    order = []
    groups = sorted({group[n] for n in low})
    while (blocks := fill(order)) is None:
        if lgt(order, max(1, len(low)) * max(1, len(groups))): raise ValueError("cycle in group_mods constraints")
        order += groups
    kept = {i: g for i, (g, b) in enumerate(zip(order, blocks)) if b}
    cur = fill(kept.values())
    for i in sorted(kept, reverse=True):  # never by size: one more mod would then move the others
        if (nxt := fill([g for k, g in kept.items() if k != i])) is not None:
            del kept[i]
            cur = nxt
    return [(g, sk(b, inside.__getitem__)) for g, b in zip(kept.values(), cur)]
def group_mods(mods_dir, high_first, off, places, rules=()):
    low = list(reversed(high_first))
    on = [n for n in high_first if n not in off]
    at = {n: i for i, n in enumerate(low)}
    prev = {}
    above = {n: set() for n in low}
    rows = []
    with ThreadPoolExecutor(8) as pool:
        for name, keys in zip(on, pool.map(lambda n: _asset_keys(Path(mods_dir, n)), on)):
            for key in keys:
                if (over := prev.get(key)) is not None: above[name].add(over)
                prev[key] = name
    made = vl(LABELS, "themes") - 1
    for g in (n for n in on if sub2(places, n, 0) == made and _UI_PINNED.match(n)):
        is_grass = cfeq(g, "grass cache")
        for n in on:
            if vlt(at, n, at[g]): above[n].add(g)
            elif vlt(at, g, at[n]) and (is_grass or sub2(places, n, 0) == made): above[g].add(n)
    for bottom in (n for n in on if cfin(n, (SOURCES.casefold(), REPAIR_MOD.casefold()))):
        vupd(above, bottom, (m for m in on if vlt(at, bottom, at[m])))
    pbr_spec = {n for n in on if not _pbr_kind(n, _PBR_BASE) and not _pbr_kind(n, _PBR_AIO) and (_has_pbr_name(n) or isd(Path(mods_dir, n,
        "PBRNifPatcher")))}
    aio_set = {n for n in on if _pbr_kind(n, _PBR_AIO) and not _pbr_kind(n, _PBR_BASE)}
    smim_set = {n for n in on if _pbr_kind(n, _PBR_BASE) and not _pbr_kind(n, _PBR_VAN)}
    for base in (n for n in on if _pbr_kind(n, _PBR_BASE)): vupd(above, base, (m for m in pbr_spec | aio_set if vlt(at, base, at[m])))
    for van in (n for n in on if _pbr_kind(n, _PBR_VAN)): vupd(above, van, (m for m in smim_set if vlt(at, van, at[m])))
    for aio in aio_set: vupd(above, aio, (m for m in pbr_spec if vlt(at, aio, at[m])))
    by_cf = {n.casefold(): n for n in on}
    for a, b in (sk((by_cf[p[0].casefold()], by_cf[p[1].casefold()]), at.__getitem__) for p in rules if is_text(p[0]) and is_text(p[1]) and cfne(p[0],
            p[1].casefold()) and {p[0].casefold(), p[1].casefold()} <= by_cf.keys()): above[a].add(b)
    order = {n: [*sub2(LABELS["themes"], t, "kinds")].index(k) if k else -1 for n, (t, k) in places.items()}
    for t, block in _blocks(low, above, {n: p[0] for n, p in places.items()}):
        ap(rows, (t, ""), [])
        for _, names in _blocks(block, above, order):
            if (kind := sub2(places, names[0], 1)) in ("", sub2(rows[-1], 0, 1)) or llt(names,
                    LABELS["min_again" if any(veq(r, 0, (t, kind)) for r in rows) else "min_kind"]): sub2(rows, -1, 1).extend(names)
            else: ap(rows, (t, kind), names)
    return rows
def write_purposes(ctx, ask=None, batch=40):
    import modops, modops_models
    if getattr(ctx, "lang", "zh") == "en": return 0
    catalogue = modops.load_json(ctx.catalogue)
    todo = dict(enumerate([e for e in catalogue["entries"] if gt1(e, "enabled") and e.get("why") and ng(e, "purpose_zh")][:batch]))
    rows = [{"i": i, **{k: e[k] for k in _QT0 if e.get(k)}} for i, e in todo.items()]
    reply = (ask or modops_models.run)("translate", jn(LABELS["prompt"]) + "\n" + _jdumps(rows, ensure_ascii=False), timeout=300,
            profile_dir=ctx.profile_dir) if rows else {}
    count = 0
    for a in gseq(gmap(reply, "answer"), "items"):
        if (e := todo.get(a.get("i"))) is None or not 4 <= len(text := gs_s(a, "zh")) <= 30 or not _rsearch("[\u4e00-\u9fff]",
                text) or _rsearch(LABELS["refuse"], text): continue
        e.update(purpose_zh=text, **{"subtype": a["c"]} if gin(a, "c", KINDS) else {})
        count += 1
    if count: modops.write_catalogue(ctx.catalogue, catalogue)
    return count
def _put_ini(path, *pairs):  # keeps every other byte: a name in an unknown encoding, the line ends
    from modops_bootstrap import set_ini
    old = path.read_bytes().decode("utf-8-sig", "surrogateescape") if isf(path) else ""
    text = functools.reduce(lambda t, pair: set_ini(t, *pair), pairs, old)
    if (text := text if "\r\n" in old else text.replace("\r\n", "\n")) != old: path.write_bytes(text.encode("utf-8", "surrogateescape"))
def _ini_text(raw, key):
    text = m[1] if (m := _rs(rf'(?m)^{key}="?(.*?)"?\r?$', raw)) else ""
    return _QR114.sub(lambda m: chr(int(m[1], 16)) if m[1] else m[2], text)
def label_mods(mo2, lang, entries):
    mo2, first, path = Path(mo2), LABELS["first_id"], Path(mo2, 'modops/mo2-labels.json')
    was = read_json_dict(path)
    now = {}
    ours = {}
    ids = {(i, k): (first + i) * 100 ** bool(k) + j for i, t in enumerate(LABELS["themes"]) for j, k in enumerate(("", *t["kinds"]))}
    for (i, k), n in ids.items(): ours[str(n)] = '{}|{}|{}'.format(n, _QR115.sub('', label((i, k), lang)), first + i if k else 0)
    cats = mo2 / "categories.dat"
    others = [r for r in _read_low(cats, str).splitlines() if "|" in r and vnin(r.split("|"), 0, ours)]
    if _read_low(cats, str) != (rows := j0((r + "\n" for r in (*others, *ours.values())))): wtext(cats, rows)
    if nexi(nexus := mo2 / "nexuscatmap.dat"): nexus.touch()  # without it MO2 adds its own English categories
    if isf(main := mo2 / "ModOrganizer.ini"): _put_ini(main, ("Settings", "language", _QT1007[lang]))
    for e in entries:
        made = nx((n[1:] for n in LABELS["notes"] if ng(e, "modid") and _rs(n[0], e["name"], _RI)))
        texts = dict(zip(_QT116, made or (gstr(e, "purpose_zh"), gstr(e, "why"))))
        ini = mo2 / "mods" / e["name"] / "meta.ini"
        place = theme(e)
        def stamp(): return fmns(ini) if isf(ini) else 0
        number = ",".join(vs(ids, p) for p in dict.fromkeys((place, (place[0], ""))))
        text = j1(texts[lang].split())
        row = was.get(e["name"])
        if row != [stamp(), number, text]:
            raw = _read_low(ini, str)
            said = _ini_text(raw, "comments")
            mine = [c for c in _ini_text(raw, "category").split(",") if any(veq(r.split("|"), 0, c) for r in others)]
            pairs = [("General", "category", '"' + ",".join([number, *mine]) + ',"')]
            if said in ("", *texts.values(), row[2] if row else "") or _rsearch(LABELS["replace"], said): ap(pairs, "General", "comments",
                    _jdumps(text, ensure_ascii=False))
            _put_ini(ini, *pairs)
            row = [stamp(), number, text]
        now[e["name"]] = row
    if now != was: write_json(path, now)
