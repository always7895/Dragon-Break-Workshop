import heapq
from concurrent.futures import ThreadPoolExecutor
from modops_shared import use_shared
use_shared(globals(), 'sort_rx')
from modops_conflicts import read_tes4
def _RES(alt): return rf"(?<![a-z0-9])(?:{alt})(?![a-z0-9])"
_PLUGIN_EXTS = _QT25
_SHAPE_CACHE = StatMemo(2048, copy_on_return=False)
def _fields(kind, flags, body, *, skip_xxxx=False):
    lbl = dec_l(kind)
    if flags & 262144:
        ban(_X231(body), f'{lbl} compressed record is truncated')
        exp = u32(body, 0)
        try:
            body = _zdec(body[4:])
        except _zerr as exc:
            raise ValueError(f'{lbl} compressed record failed to decompress') from exc
        ban(lne(body, exp), f'{lbl} compressed record size mismatch')
    pos = 0
    big = None
    out = []
    while lgt(body, pos):
        ban(pos + 6 > (_c0 := len(body)), f'{lbl} subrecord header is truncated')
        tag, size = _upf("<4sH", body, pos)
        pos += 6
        if big is not None:
            ban(tag == b"XXXX", f'{lbl} consecutive XXXX subrecords')
            size = big
            big = None
        if tag == b"XXXX":
            ban(size != 4 or pos + 4 > _c0, f'{lbl} XXXX subrecord is broken')
            big = u32(body, pos)
            if skip_xxxx:
                pos += 4
                continue
        ban(pos + size > _c0 or sum((c < 32 for c in tag)) > 1, f'{lbl} record is broken')
        ap(out, tag, body[pos:pos + size])
        pos += size
    ban(big is not None, f'{lbl} dangling XXXX subrecord')
    return out
def _walk_plugin(path, *, shape=False):

    def _build(p):
        masters = m_tup(cf, (head := read_tes4(io.BytesIO((data := rbytes(p))), (size := len(data))))['masters'])
        ban(shape and lne(set(masters), len(masters)), 'duplicate masters')
        pos = head['start']
        ends = []
        out = [('TES4', data[:head['start']])] if shape else {}
        seen = _Cnt()
        while pos < size:
            while ends and (pos == sub2(ends, -1, 0) if shape else pos >= sub2(ends, -1, 0)):
                ends.pop()
                if shape:
                    out.append(('END',))
            ban(pos + 24 > size, 'truncated header')
            kind, rsz, flg, form = _upf('<4sIII', data, pos)
            if kind == b'GRUP':
                ban(rsz < 24 or pos + rsz > size or (shape and ends and (pos + rsz > sub2(ends, -1, 0))), 'bad GRUP size')
                ap(ends, pos + rsz, data[pos + 8:pos + 16])
                if shape:
                    ap(out, 'GRUP', data[pos + 8:pos + 24])
                pos += 24
            else:
                ban((end := ((_c0 := (pos + 24)) + rsz)) > size or (shape and ends and (end > sub2(ends, -1, 0))), 'truncated record')
                ban(shape and form and llt(masters, form >> 24), 'unresolved record master index')
                body = data[_c0:end]
                if shape:
                    ap(out, 'record', kind, flg & ~262144, form, data[pos + 16:_c0], tuple(_fields(kind, flg, body, skip_xxxx=True)))
                else:
                    out[form, seen[form]] = (kind, flg, body, tuple((g for _, g in ends)))
                    seen[form] += 1
                pos = end
        if not shape:
            return (list(masters), head['flags'] & 641, out)
        while ends and pos == sub2(ends, -1, 0):
            ends.pop()
            out.append(('END',))
        ban(ends, 'unclosed group')
        return (masters, head['flags'], out)
    return _SHAPE_CACHE.get_or_compute(Path(path), _build) if shape else _build(path)
def _promotion_shape(path): return _walk_plugin(path, shape=True)
def _records(path): return _walk_plugin(path)
def _promotion_proof(base, translation):
    from modops_translate import RECORD_SUBRECORDS
    unambiguous = frozenset(_QT24)
    text_fields = {k.encode(): frozenset((t.encode() for t in tags if t in unambiguous)) for k, tags in RECORD_SUBRECORDS.items()}
    for k in _QT23:
        text_fields[k] = frozenset(_QT4062)
    try:
        (ma, fa, a), (mb, fb, b) = (_promotion_shape(base), _promotion_shape(translation))
        if ma != mb:
            return 'master ordering differs; binary references cannot be compared safely'
        if fa != fb or lne(a, len(b)):
            return 'plugin headers or record/group structure differ'
        for left, right in zip(a, b):
            if left == right:
                continue
            if _X691(left) or _X691(right) or left[:-1] != right[:-1]:
                return 'record headers or group structure differ'
            if lne(last(left), vl(right, -1)):
                return 'record subrecord structure differs'
            for (ta, va), (tb, vb) in zip(last(left), last(right)):
                if (ta, va) == (tb, vb):
                    continue
                if ta != tb or ta not in gt(text_fields, left[1]) or fa & 128:
                    return 'non-text or ambiguous subrecord differs'
                for val in (va, vb):
                    if new(val, b'\x00') or b'\x00' in val[:-1]:
                        return 'ambiguous inline text payload'
                    if any((ord(c) < 32 and c not in '\t\r\n' for c in val[:-1].decode())):
                        return 'ambiguous inline text control characters'
        return
    except _E_OVSZ as exc:
        return 'binary safety proof failed: {}: {}'.format(ename(exc), exc)
_COMPILED_CATEGORY_RULES = tuple((CATEGORIES[i], _rcomp(p, _RI)) for i,
    p in read_json(REPO_ROOT / 'config/sort-categories.json'))
_CATEGORY_ALIASES = {k: cat for cat in CATEGORIES for k in (cat.casefold(), _QR100.sub("", cat).casefold())}
def entry_category(entry):
    if (override := _X280(entry)) is not None:
        ban(ntext(override), "category must be a string")
        ban((cat := _CATEGORY_ALIASES.get(_QR101.sub("\\1 ", override.strip()).casefold())) is None, f'unknown category: {override}')
        return cat
    return kind.title() if (kind := _X354(entry)) in _QT22 else "Translation" if _QR102.search((name := _X284(entry))) else "Patches" if _X692(entry, _QR103.search(name)) else next((cat for cat,
        pat in _COMPILED_CATEGORY_RULES if pat.search(name)), "Core")
def category_counts(entries):
    counts = dict.fromkeys(CATEGORIES, 0)
    for e in entries: counts[entry_category(e)] += 1
    return counts
def topological(nodes, predecessors, rank=None):
    nodes = list(nodes)
    ban(lne(nodes, len(set(nodes))), "duplicate entries")
    available = set(nodes)
    dep = {n: set(gt(predecessors, n)) for n in nodes}
    after = {n: [] for n in nodes}
    ban(any((n in s or not s <= available for n, s in dep.items())), "invalid dependency reference")
    for n, req in dep.items():
        for p in req:
            vapp(after, p, n)
    rank = rank or {}
    pos = {n: i for i, n in enumerate(nodes)}
    ordered = []

    def key(n):
        return (rank.get(n, pos[n]), pos[n], n)
    heapq.heapify((ready := [key(n) for n, req in dep.items() if not req]))
    while ready:
        ordered.append((picked := heapq.heappop(ready)[2]))
        for n in after[picked]:
            dep[n].remove(picked)
            if nv(dep, n):
                heapq.heappush(ready, key(n))
    ban(lne(ordered, len(nodes)), "dependency cycle")
    return ordered
def _pbr_kind(name, rx): return nrx(_NEG_PBR, s := text_of(name)) and rx_b(rx, s)
def _has_pbr_name(name): return _pbr_kind(name, _PBR_ANY)
@_lru(4096)
def _pbr_size(root, _mtime):
    paths = (sorted(p for d, _,
            names in os.walk(root / "textures/pbr") for n in names if _X693(p := _pjoin(d, n).casefold()) and nrx(_MAP, p)))
    sizes = []
    for p in paths[::max(1, len(paths) // 16)]:
        with open(p, "rb") as f: sizes += [max(_upf("<2I", head, 12))] if leq(head := f.read(20), 20) else []
    return sorted(sizes)[len(sizes) // 2] if sizes else None
def _pbr_dir_token(root):
    top = os.stat(root).st_mtime_ns
    if nisd((pbr := (root / "textures/pbr"))):
        return top
    sub = top
    for dp, _, _ in os.walk(pbr):
        try:
            sub = max(sub, os.stat(dp).st_mtime_ns)
        except OSError:
            pass
    return sub
def quality_vfs_rank(name, entry=None, root=None):
    try:
        pbr = root is not None and (any((ncf(c) == 'pbrnifpatcher' and isd(c) for c in Path(root).iterdir())) or isd(Path(root, 'textures/pbr')))
    except OSError:
        pbr = False
    full = f"{name} {gstr(entry or {}, 'file_name')}"
    if entry_category((d := {**(entry or {}), 'name': name})) == 'Translation' and nany(map(d.get, _QT21)):
        return 0
    if _pbr_kind(name, _PBR_BASE):
        return 1
    if _pbr_kind(name, _PBR_AIO):
        return 0.95
    if pbr or _has_pbr_name(full):
        try:
            size = _pbr_size(Path(root), _pbr_dir_token(Path(root))) if root is not None else None
        except OSError:
            size = None
        if size is not None:
            return 0.9 * (1 - min(size, 8192) / 8192)
        if _QR_8K.search(full):
            return 0.0
        if _QR_4K.search(full):
            return 0.45
        if _QR_2K.search(full):
            return 0.675
        if _QR_1K.search(full):
            return 0.7875
        try:
            has_bsa = root is not None and any((_X530(c) and isf(c) for c in Path(root).iterdir()))
        except OSError:
            has_bsa = False
        return 0.55 if has_bsa else 0
    return 2 if _QR_CM.search(full) else 3.5 if _QR_S2X.search(str(name)) else 3 if _QR_HP.search(full) and nrx(_QR_DW,
        full) else 5 if _QR_HD2.search(full) else 6 if _QR_LEG.search(full) else 4
def sort_mod_priority(selected, dependencies, rules=(), *, sealed_rules=None, name_key=str.casefold, rank=None):
    selected = list(selected)
    canon = {name_key(n): n for n in selected}
    dep_map = {name_key(k): v for k, v in (dependencies or {}).items()}
    topological(selected, (deps := {n: [canon[k] for p in gt(dep_map, name_key(n)) if (k := name_key(p)) in canon and vne(canon, k, n)] for n in selected}))
    reverse = {n: [] for n in selected}
    for node, parents in deps.items():
        for p in parents:
            vapp(reverse, p, node)

    def _reach(src, dst):
        seen = {src}
        stk = [src]
        while stk:
            if (cur := stk.pop()) == dst:
                return True
            for nxt in gt(reverse, cur):
                if nxt not in seen:
                    seen.add(nxt)
                    stk.append(nxt)
        return False

    def _pairs(rs):
        for r in rs or ():
            if geq(r, 'kind', 'mod_after') and (ku := name_key(r['dependency'])) in canon and ((kv := name_key(r['mod'])) in canon):
                if (u := canon[ku]) != (v := canon[kv]):
                    yield (u, v)
    for u, v in _pairs(sealed_rules):
        vapp(reverse, u, v)
    topological(selected, reverse)
    for u, v in _pairs(rules):
        if not _reach(v, u):
            vapp(reverse, u, v)
    return topological(selected, reverse, rank=rank)
def pgpatcher_priority(names):
    names = list(names)
    pg = [n for n in names if cfeq(n, 'pgpatcher output')]
    built = cf_keep(names, _QT20)
    if not (pg or built):
        return names
    keep = _QT19
    return (top := ([n for n in names if keep.match(n.casefold())] if pg else [])) + pg + built + [n for n in names if n not in top and n not in pg
        and (n not in built)]
def sort_plugin_order(plugins, masters, rank=None): return topological(plugins, masters, rank)
def cht_safe_priority(ctx, ordered, entries, disabled=()):
    from modops_conflicts import effective_load_order, plugin_paths, scan_files
    from modops_translate import Scan, _Strings, _decoded_copy, active_plugins, fit_row, fit_table, plugin_copies, resource_providers, runtime_resources
    result = list(ordered)
    entries = tuple(entries)
    ban(lne((names := cfm(result)), len(result)), 'duplicate modlist names')
    enabled = cf_excl(reversed(result), cfs(disabled))
    sc = Scan()

    def _candidate_providers():
        if _X52(ctx) is None or _X48(ctx) is None or nisf((pfile := _X264(ctx))):
            return
        vis = plugin_paths(ctx.mo2, _X48(ctx), enabled)
        seen_dis = {cf(s) for raw in rlines(pfile) if (s := raw.strip()) and _X292(s) and _X221(s)}
        act_cf = smap(cf, (act := list(active_plugins(ctx.profile_dir))))
        for name in vis:
            if (k := cf(name)) not in act_cf and k not in seen_dis:
                act.append(name)
                act_cf.add(k)
        return runtime_resources(ctx, enabled, effective_load_order(act, vis))[0]
    provs = try_or(_candidate_providers, None, (ValueError, OSError, AttributeError, TypeError))
    if provs is None:
        provs = resource_providers(ctx.mo2, enabled, _X48(ctx))
    sc.ctx, sc.enabled, sc.priority, sc.providers, sc.cache = (ctx, enabled, {n: i for i, n in enumerate(enabled)}, provs, {})
    sc.strings = _Strings(sc.providers)
    fits = fit_table(sc)
    translations = {cfn(e) for e in entries if gnm(e) and entry_category(e) == 'Translation'}
    reported = {(_X223(r), _X694(r)) for r in fits}
    for key, chain in sitems(plugin_copies(sc)):
        base = min((copies := [_decoded_copy(sc, c) for c in chain]), key=_X649('cht'))
        for copy in copies:
            if vlt(copy, 'priority', 0) or cfnin(copy['mod'], translations) or (ident := (key, _X686(copy))) in reported:
                continue
            ref = base if base is not copy else min((o for o in copies if o is not copy), key=_X649('cht'))
            fits.append(fit_row(ref, copy, copies))
            reported.add(ident)
    fits.sort(key=lambda r: (_X223(r), r['translation_priority']))
    copies_by_key = plugin_copies(sc)
    for row in fits:
        row['skeleton_fit'] = row['fit']
        if veq(row, 'fit', 'MATCH'):
            ch = copies_by_key[_X223(row)]
            if (reason := _promotion_proof(next((c for c in ch if _X648(c, row['base_priority'])))['path'], next((c for c in ch if _X648(c, row['translation_priority'])))['path'])):
                upd_k(row, 'fit reasons', 'UNKNOWN', [reason])
    collisions = {p: (*col['losers'], col['winner']) for col in scan_files(mp(ctx), enabled) if (p := slcf(col['file'])) not in _QT18 and new(p, '.mohidden')}
    edges = set()
    for entry in entries:
        if (target := names.get(_X45(entry))) is None:
            continue
        for field in _QT17:
            for ref in (refs,) if is_text((refs := gseq(entry, field))) else refs:
                if (other := cg(names, ref)) is not None and other != target:
                    edges.add((other, target) if field == 'before' else (target, other))

    def pos_of(o):
        return {n: i for i, n in enumerate(o)}
    cur_pos = pos_of(result)
    n_ord = len(cur_pos)

    def pwin_one(ch, rk):
        return min(ch, key=lambda c: rk.get(c['mod'], n_ord + 1) if _X695(c) else n_ord)['mod']
    cur_plug = {k: pwin_one(ch, cur_pos) for k, ch in _X696(sc.cache)}
    cur_col = {p: min(owners, key=cur_pos.__getitem__) for p, owners in collisions.items()}
    by_mod_col = _dd(list)
    by_mod_plug = _dd(list)
    by_mod_edge = _dd(list)
    for p, owners in collisions.items():
        for m in owners:
            vapp(by_mod_col, m, (p, owners))
    for k, ch in _X696(sc.cache):
        for m in {c['mod'] for c in ch if _X695(c)}:
            vapp(by_mod_plug, m, (k, ch))
    for h, l in edges:
        vapp(by_mod_edge, h, (h, l))
        vapp(by_mod_edge, l, (h, l))
    prio = sk(range(len(fits)), lambda i: (_X223(fits[i]), -sub2(fits, i, 'translation_cht'), -sub2(fits, i, 'translation_priority')))
    rows = [mku(r, 'status reason changed_paths', '', '', []) for r in fits]

    def consider(i):
        nonlocal result, cur_pos
        row = rows[i]
        row['changed_paths'] = []
        plugin = _X223(row)
        provider = names.get(_X694(row)) if vge(row, 'translation_priority', 0) else None
        winner = cur_plug.get(plugin)

        def block(st, rsn):
            upd_k(row, 'status reason', st, rsn)
            return False
        if _QR104.fullmatch(plugin):
            return block('blocked', 'load-order-generated plugin is not promotable')
        if vne(row, 'fit', 'MATCH'):
            return block(vlow(row, 'fit'), vjc(row, 'reasons') or 'translation fit is not MATCH')
        if provider is None:
            return block('blocked', 'game Data cannot be moved')
        if winner == provider:
            return block(row['status'], row['reason']) if veq(row, 'status', 'promoted') else block('already_wins', 'matching translation already wins')
        if any((cfeq(o['plugin'], plugin) and veq(o, 'skeleton_fit', 'MATCH') and cfeq(o['translation_mod'], winner or '') for o in fits)):
            return block('existing_match_wins', 'another matching translation already wins')
        if winner is None:
            return block('blocked', 'winning provider cannot be moved above')
        chain = copies_by_key[plugin]
        if (reason := _promotion_proof(next((c for c in chain if _X473(c, winner)))['path'], next((c for c in chain if _X648(c, row['translation_priority'])))['path'])):
            upd_k(row, 'fit reasons', 'UNKNOWN', [reason])
            return block('unknown', reason)
        (proposed := result.copy()).remove(provider)
        proposed.insert(proposed.index(winner), provider)
        old_pos = cur_pos
        new_pos = pos_of(proposed)
        broken = sorted({(h, l) for h, l in by_mod_edge[provider] if vlt(old_pos, h, old_pos[l]) and vgt(new_pos, h, new_pos[l])})
        changed = {p for p, owners in by_mod_col[provider] if vne(cur_col, p, min(owners, key=new_pos.__getitem__))}
        changed |= {k for k, ch in by_mod_plug[provider] if k != plugin and vne(cur_plug, k, pwin_one(ch, new_pos))}
        changed.discard(plugin)
        if broken or changed:
            row['changed_paths'] = sorted(changed)
            return block('blocked', jc((['priority constraints: ' + jc(('{} above {}'.format(a, b) for a, b in broken))] if broken else [])
    + (['other VFS winners would change'] if changed else [])))
        result = proposed
        cur_pos = new_pos
        for p, owners in by_mod_col[provider]:
            cur_col[p] = min(owners, key=new_pos.__getitem__)
        for k, ch in by_mod_plug[provider]:
            cur_plug[k] = pwin_one(ch, new_pos)
        row['status'], row['reason'] = _QT105
        return True
    while amap(consider, prio):
        pass
    return (result, rows)
def cht_new_unsafe_winners(ctx, proposed_high_first, disabled, fit_rows):
    from modops_conflicts import ordered_mods, plugin_paths
    from modops_translate import GAME_LABEL
    old = plugin_paths(ctx.mo2, ctx.game, list(ordered_mods(ctx.profile_dir)))
    proposed = plugin_paths(ctx.mo2, ctx.game, cf_excl(reversed(list(proposed_high_first)), cfs(disabled)))
    unsafe = []
    for row in fit_rows:
        if vnin(row, 'fit', _QT16) or (winner := proposed.get((key := _X223(row)))) is None:
            continue
        provider = winner['provider']
        if (is_data := geq(row, 'translation_priority', -1)) and provider is not None or (not is_data and (provider is None or cfne(provider, _X694(row)))):
            continue
        old_prov = prev['provider'] if (prev := old.get(key)) is not None else None
        if prev is not None and (old_prov is None and provider is None or (old_prov is not None and provider is not None and cfeq(old_prov, provider))):
            continue
        fit = row['fit']
        reasons = vlist(row, 'reasons')
        if fit == 'MATCH' and prev is not None and (reason := _promotion_proof(prev['path'], winner['path'])):
            fit = 'UNKNOWN'
            reasons = [reason]
        if fit != 'MATCH':
            ap_d(unsafe, 'plugin old_provider new_provider translation_mod base_mod fit reasons', row['plugin'], GAME_LABEL if prev is not None
    and old_prov is None else old_prov, nn(provider, GAME_LABEL), None if is_data else row['translation_mod'], row.get('base_mod'), fit, reasons)
    return unsafe
NORDIC_UI = "nordic ui - interface overhaul"
def _ui_subject(name): return {t[:-2] if t.endswith("ie") and _X697(t) else t for t in _QR2000.findall(name.casefold().replace("quick loot",
        "quickloot")) if t not in _UI_NOISE}
def _swf_skyui_state(path):
    if llt((raw := path.read_bytes()), 16) or raw[:3] not in _QT15:
        return 'corrupt'
    if raw.startswith(b'ZWS'):
        return 'valid'
    try:
        payload = (_zdec(raw[8:]) if raw.startswith(b'C') else raw).lower()
    except _zerr:
        return 'corrupt'
    return 'skyui' if b'skyui' in payload or b'ski_' in payload else 'plain'
def _paper_map(root, top):
    lod = root / "meshes/terrain/tamriel"
    tex = root / "textures/terrain/tamriel"
    return (True) if (any(wraps(n, "fwmf", ".ini") for n in top) or any(isf(tex / n) for n in _QT14)) else (isf(lod / "tamriel.32.0.0.btr") and nany((any(lod.glob(f"tamriel.{n}.*.btr")) for n in _QT13)))
_UPGRADE_CHAINS = None
def _upgrade_chains():  # (legacy_rx, successor_rx) from config/renewal-slots.json, loaded once
    global _UPGRADE_CHAINS
    if _UPGRADE_CHAINS is None:
        try: _UPGRADE_CHAINS = tuple((_rcomp(c["legacy"], _RI), _rcomp(c["successor"],
            _RI)) for c in gt(read_json(REPO_ROOT / 'config/renewal-slots.json'), "upgrade_chains"))
        except (OSError, ValueError, KeyError, TypeError, _rerr): _UPGRADE_CHAINS = ()
    return _UPGRADE_CHAINS
_VER = r"(?:v\d+(?:\.\d+)*|\d+\.\d+(?:\.\d+)*)"
def _dup_stem(s):  # keeps pbr/parallax/part: an addon never collapses onto its base
    s = _rsub(rf"(?:\s+{_VER})?$", "", s, flags=_RI)
    while (t := _rsub(rf"(?:\s*[-\u2014]\s*|\s+)(?:se|sse|hq|8k|4k-2k|4k|2k-1k|2k|1k|optimized|downscale|lite|reduced|{_VER})$", "", s, flags=_RI)) != s: s = t
    return j1(s.split()).casefold()
def _dup_score(s): return next((v for v, alt in _QT12 if _rsearch(_RES(alt), s, _RI)), 1)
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
def _hkx_leak(base):
    if nisd(base):
        return False
    for p, s in ((p, cfl(p.relative_to(base).parts)) for p in grglob(base) if isf(p)):
        if new(last(s), '.hkx') or 'female' in s:
            continue
        if (k := nx((i for i, t in enumerate(s) if t in _QT10))) is None:
            if 'male' not in s[:-1]:
                return True
        elif sub2(s, k, 0) == 'd':
            if (c := j0((_read_low(d / '_conditions.txt') for d in p.parents[:len(s) - k - 1]))) and 'isfemale' not in c:
                return True
        elif (cfgs := [d / 'config.json' for d in p.parents[:len(s) - k - 1] if isf(d / 'config.json')]) and nany(map(_oar_fem, cfgs)):
            return True
    return False
def _female_leak(anim):  # character/animations, or a mod root (plus horse/mount)
    return _hkx_leak(anim) if (ncf(anim), ncf(anim.parent)) == _QT9 else any(_hkx_leak(Path(anim, "meshes/actors", s)) for s in _QT8)
def _text_mod(name): return bool(_UI_PINNED.match(name) or _UI_CHT.search(name)) or _X212(name)
def _shipped(root):
    return (r for f in (_pjoin(d, n) for d, _, names in os.walk(root) for n in names) if nsw((r := slcf(_op_rel(f, root))), _QT7))
def _code(data):
    from modops_translate import _pex_parse
    try:
        functions, _, names = _pex_parse(data)
    except (ValueError, IndexError, _serr):
        return
    return ([(name.casefold(), [(op, lmap(lambda a: 2 if _X632(a) else _X466(a) if _X633(a) else tuple(a), args)) for op, args in body]) for name, _,
        _, body in functions], {n for n in names if nsw(n, '::temp')})
def script_conflicts(mods_dir, ordered):
    from modops_vfs_engine import _plugin_masters
    owners = {}
    rows = []
    for mod in (m for m in ordered if not _text_mod(m)):
        for p in _X626(Path(mods_dir, mod, 'scripts')):
            push(owners, ncf(p), (mod, p))

    @_lru(None)
    def header(mod):
        return (smap(ncf, (own := [p for p in Path(mods_dir, mod).iterdir() if extcf_in(p, _PLUGIN_EXTS)])), {m.casefold() for p in own for m
    in _plugin_masters({'path': p})} | {ncf(p) + ext for p in Path(mods_dir, mod).glob('MCM/Config/*') for ext in _PLUGIN_EXTS})
    override = _lru(None)(lambda mod: all((_X596(f) and _X145(gt(owners, f[8:])) for f in _shipped(Path(mods_dir, mod)))))
    for script, found in sorted(((k, v) for k, v in owners.items() if _X145(v))):
        mods = list((built := {mod: (int.from_bytes(data[8:16], 'big') if (data := path.read_bytes()).startswith(b'\xfaW\xc0\xde') else 0, data[16:])
    for mod, path in found}))
        best = max((addon := [m for m in mods if all((o == m or header(o)[0] & header(m)[1] for o in mods))]) or mods, key=lambda m: (sub2(built, m, 0)
    + override(m) * 7776000, mods.index(m)))
        ap_d(rows, 'script winner expected rule mods', script, last(mods), last(mods) if sub2(built, best, 1) == sub2(built, last(mods), 1)
    or ((code := _code(vrb(dict(found), best))) and code == _code(vrb(dict(found),
    last(mods)))) else best, 'ADDON_OF_THE_OTHERS' if addon else 'NEWER_BUILD', mods)
    return rows
def vfs_ui_map_guard(mo2_dir, available_high_first, disabled=(), *, extra_plugins=()):
    order = list(available_high_first)
    off = {}
    moves = []
    mods_dir = _X213(mo2_dir)
    tops = {}
    ui = {}
    for name in (enabled := cf_excl(order, smap(cf, disabled))):
        tops[name] = smap(ncf, root.iterdir()) if isd((root := (mods_dir / name))) else set()
        ui[name] = {relp(p, root).casefold(): p for p in [p for top, rel in _QT6 if top in tops[name] for p in grglob(root / rel) if isf(p)]}

    def pinned(n):
        return _UI_PINNED.match(n) is not None

    def guarded(n):
        return pinned(n) or cfin(n, ('skyui', NORDIC_UI))

    def live():
        return excl(enabled, off)

    def free():
        return [n for n in live() if not guarded(n)]

    def move(name, base, below=0):
        order.remove(name)
        order.insert(order.index(base) + below, name)
        ap_d(moves, 'mod action', name, '{} {}'.format('below' if below else 'above', base))

    def has_plugin(n):
        return any((t.endswith(_PLUGIN_EXTS) for t in tops[n]))
    plugins = {t for n in enabled for t in tops[n] if t.endswith(_PLUGIN_EXTS)} | smap(cf, extra_plugins)
    if nany((wraps(p, 'fwmf', '.esp') for p in plugins)):
        off.update({n: 'ORPHAN_PAPER_MAP' for n in enabled if not guarded(n) and _paper_map(mods_dir / n, tops[n])})
    sup = lflt(_SUPERSEDED.search, live())
    off.update({n: 'SUPERSEDED_MOD' for n in sup if not guarded(n) and _subject(n) and any((_subject(n) <= _subject(o) for o in live() if o not in sup
        and nrx(_ADDON, o)))})
    off.update({n: 'FEMALE_ANIM_SHARED_LEAK' for n in free() if _FEM.search(n) and nrx(_QR108, n) and _female_leak(mods_dir / n)})
    if 'relationship dialogue overhaul - update and mcm' not in (lk := cfm(live())) and (rdo_l := lk.get('relationship dialogue overhaul - update and mcm - legacy settings loader')):
        off[rdo_l] = 'ORPHAN_SETTINGS_LOADER'
    off.update({lk[d]: 'DUPLICATE_EXCLUSIVE_MOD' for d, k in _DUPES.items() if d in lk and k in lk})

    def bare(n):
        return not guarded(n) and nany((t == 'skse' or t.endswith(('.bsa', *_PLUGIN_EXTS)) for t in tops[n]))
    off.update({n: 'STANDALONE_TOOL_MOD' for n in live() if bare(n) and tops[n] & _TOOL_EXES})
    hp = '\\b(?:patch(?:es)?|consistency)\\b'
    if nany((_QR109.match(o) and (not _rsearch(hp, o, _RI)) for o in live())):
        off.update({n: 'ORPHAN_HAIR_PATCH' for n in free() if _rsearch('\\bvanilla hair remake\\b.*' + hp, n, _RI)})
    if any((_MODERN_TEX.search(o) and (not (bare(o) and _OBSOLETE_TEX.search(o))) for o in live())):
        off.update({n: 'OBSOLETE_DOWNSCALE_PACK' for n in live() if bare(n) and _OBSOLETE_TEX.search(n)})
    stem = {n: _dup_stem(n) for n in live()}
    meta = {'meta.ini', '.modops-install.json', 'pics', 'images', 'photos', 'docs', 'readme.txt'}
    for n in [n for n in live() if bare(n) and (not tops[n] & {'pbrnifpatcher', 'lightplacer'}) and _X655(stem[n])]:
        if any((o != n and veq(stem, o, stem[n]) and ('textures' in tops[n] & tops[o]) and (tops[n] - meta <= tops[o]) and (bare(o) or _dup_score(o) >= 3)
            and (_dup_score(o) > _dup_score(n)) for o in live())):
            off[n] = 'LOWER_RES_DUPLICATE'
    for lx, sx in _upgrade_chains():
        if any((sx.search(o) and (not (lx.search(o) or _ADDON.search(o) or _UI_CHT.search(o) or _SUPERSEDED.search(o)
            or _OBSOLETE_TEX.search(o))) for o in live())):
            off.update({n: 'SUPERSEDED_BY_UPGRADE_CHAIN' for n in free() if lx.search(n)})

    def hph(n):
        return _QR110.search(n) and 'meshes' in tops[n]
    if 'high poly head.esm' not in plugins and nany((not hph(n) and any((ncf(p) == 'femalehead.nif' and fsz(p) > 200000.0 for p in _X336(Path(mods_dir, n,
        'meshes/actors/character/character assets')))) for n in live())):
        off.update({n: 'ORPHAN_HPH_MOD' for n in free() if hph(n)})
    swf = {n: {rel: _swf_skyui_state(p) for rel, p in vit(ui, n) if wraps(rel, 'interface/', '.swf')} for n in live()}
    off.update({n: 'CORRUPT_SWF' for n in free() if 'corrupt' in vvals(swf, n)})
    core = {f'interface/{n}' for n in CORE_SKYUI_SWFS}
    names = live()
    has_dll = {n: 'skse' in tops[n] and any(_X104(Path(mods_dir, n, 'skse/plugins'))) for n in names if ui[n]}
    if any((tops[n] & {'skyui_se.esp', 'skyui_se.bsa'} or any((geq(swf[n], r, 'skyui') for r in core)) for n in names)):
        for i, name in enumerate(names):
            if guarded(name) or not (plain := [r for r in core if geq(swf[name], r, 'plain')]):
                continue
            if any((cfeq(o, 'skyui') or tops[o] & {'skyui_se.esp', 'skyui_se.bsa'} or any((geq(swf[o], r, 'skyui') for r in plain)) for o in names[i + 1:])):
                off[name] = 'VANILLA_SWF_REGRESSION'
    if nany(('interface/deardiary/config.txt' in ui[n] for n in live())):
        off.update({n: 'ORPHAN_UI_SKIN' for n in live() if not guarded(n) and any_sw(ui[n], 'interface/deardiary/') and nv(has_dll, n)
            and (not has_plugin(n))})
    names = live()
    nordic = nx((n for n in names if cfeq(n, NORDIC_UI)))
    icons = {'interface/%smenu.swf' % n for n in _QT5}
    for name in reversed(names[:names.index(nordic)] if nordic else []):
        if guarded(name) or _X98(icons & ui[name].keys()) or has_dll[name] or _UI_STYLED.search(name):
            continue
        move(name, nordic, 1)
    for skin in [n for n in names if ui[n] and n != nordic and (not guarded(n)) and nv(has_dll, n) and _UI_RESKIN.search(n)]:
        above = [n for n in order[:order.index(skin)] if n in has_dll and n not in off and ui[n].keys() & ui[skin].keys()]
        stop = max((i for i, n in enumerate(above) if pinned(n) or _UI_CHT.search(n)), default=-1)
        if (bases := [n for n in above[stop + 1:] if _ui_subject(skin) & _ui_subject(n) and (has_dll[n] or nrx(_UI_RESKIN, n))]):
            move(skin, bases[0])
    upd = _QT4
    for n in [n for n in free() if tops[n] & {'textures', 'meshes'} and upd.match(n)]:
        above = order[:order.index(n)]
        pre = _X466(upd.match(n))
        on = set(live())
        if ' ' not in pre:
            continue
        text = has_plugin(n) or tops[n] & {'interface', 'scripts', 'strings'}
        stop = max((i for i, o in enumerate(above) if text and (pinned(o) or _UI_CHT.search(o))), default=-1)
        if (bases := [o for o in above[stop + 1:] if o in on and re.match(f'{_resc(pre)}(?:$|[\\s\\-_:(])', o, _RI) and nrm(upd, o)]):
            move(n, bases[0])
    on = set(live())
    contested = script_conflicts(mods_dir, keep(reversed(order), on))
    for n in dict.fromkeys((r['expected'] for r in contested if vne(r, 'winner', r['expected']))):
        rows = [r for r in contested if n in r['mods']]
        above = keep(order[:order.index(n)], on)
        passed = above[above.index((base := min((r['winner'] for r in rows if veq(r, 'expected', n)), key=order.index))):]
        if any((vne(r, 'expected', n) and vin(r, 'winner', passed) for r in rows)):
            continue
        if nany((nx((o for o in above if _X569(sp_s(f), tops[o]) and (_text_mod(o) or _X594(f))
            and isf(mods_dir / o / f))) in passed for f in _shipped(mods_dir / n))):
            move(n, base)
    return (order, off, moves)
REPAIR_MOD = "EasyNPC Missing Asset Repair"
# Who may win a file: a translated copy of a plugin only while it carries the game data of the mod it translates, a patch always over the mod it is made for.
def _bare(vmad):
    from modops_translate import _vmad_spans
    out = []
    last = 0
    for start, end, *_ in _vmad_spans(vmad, all_strings=True):
        out = [*out, vmad[last:start]]
        last = end
    return b"".join([*out, vmad[last:]])
def _damage(base, copy):
    from modops_translate import _SUBS
    (masters, flags, old), (masters2, flags2, new) = (_records(base), _records(copy))
    if masters != masters2 or flags != flags2:
        return 'it belongs to another version (masters or header differ)'
    if (gone := len(old.keys() ^ new.keys())):
        return f'it belongs to another version ({gone} records only in one of them)'
    for (form, _), was in old.items():
        if (now := new[form, _]) == was:
            continue
        text = _SUBS.get((_c0 := was[0]), frozenset()) | {b'FULL'}
        kind = dec_l(_c0)
        try:
            a = _fields(*was[:3])
            b = _fields(*now[:3])
        except _E_SVZ as exc:
            return '{} {:08X}: {}'.format(kind, form, exc)
        if _X70(now, _c0) or vne(now, 3, was[3]) or now[1] & ~262144 != was[1] & ~262144 or ([t for t, _ in a] != [t for t, _ in b]):
            return '{} {:08X} has other fields'.format(kind, form)
        gmst_str = _c0 != b'GMST' or any((v[:1].lower() == b's' for t, v in a if t == b'EDID'))
        for (tag, x), (_, y) in zip(a, b):
            if x == y or (tag in text and (tag != b'DATA' or gmst_str)) or (tag == b'VMAD' and _bare(x) == _bare(y)):
                continue
            if tag == b'CTDA' and leq(x, len(y)) and ({i for i, (p, q) in enumerate(zip(x, y)) if p != q} <= {1, 2, 3, 10, 11}):
                continue
            return '{} {:08X}: {} is no text and was changed'.format(kind, form, dec_l(tag))
    return ''
def damage(mo2, base, copy):
    from modops_translate import _parsed
    stats = [(str(p), (s := os.stat(p)).st_size, s.st_mtime_ns) for p in (base, copy)]
    try: return _parsed(mo2, '{}|{}|truecopy2'.format(copy, base), stats, lambda: _damage(base, copy))
    except _E_OVSZ as exc: return f"unreadable: {exc}"
def _plugins(folder):
    return [p for p in sdir(folder) if isf(p) and extcf_in(p, EXTS)] if isd(folder) else []
def _chains(mo2, high_first):
    out = _dd(list)
    for name in high_first:
        if _X204(name):
            for p in _plugins(_X6(mo2, name)): vapp(out, ncf(p), (name, p))
    return out
def _base(chain): return nx((p for name, p in chain[1:] if nrx(TRANSLATION, name))) if TRANSLATION.search(_X300(chain)) else None
def _stale_scripts(mo2, high_first, plugins=()):
    from modops_translate import _archives, _BSAResource
    names = [n for n in high_first if _X204(n)]
    loose = {}
    for n in names:
        for p in _X626(_X6(mo2, n, "scripts")):
            push(loose, ncf(p), (n, p))
    copies = {k: chain for k, chain in loose.items() if TRANSLATION.search(_X300(chain))}
    bases = {k: [b] for k, chain in copies.items() if (b := _base(chain))}
    rank = {stcf(p): i for i, p in enumerate(plugins)}
    for n in names if (packed := {k: [] for k in copies.keys() - bases.keys()}) else ():
        if TRANSLATION.search(n):
            continue
        for bsa in _X598(_X6(mo2, n)):
            try:
                rows = _archives.bsa_inventory(bsa)
            except _E_OVS:
                continue
            for r in rows:
                folder, _, file = _X529(rel := slcf(r["name"]))
                if folder == "scripts" and file in packed:
                    vapp(packed, file, (rank.get(stemcf(bsa), -1), _BSAResource(bsa, rel, r)))
    for k, found in packed.items():
        bases[k] = [r for i, r in found if i == max((i for i, _ in found))]
    for k, chain in sitems(copies):
        try:
            codes = [c for b in bases[k] if (c := _code(b.read_bytes()))]
        except _E_OVSZ:
            continue
        if codes and _code(_X164(chain).read_bytes()) not in codes:
            yield (_X164(chain), _X300(chain), "its code is not that of the script it translates")
def unsafe(mo2, high_first, plugins=()):
    return [*((_X164(chain), _X300(chain), why) for _, chain in sitems(_chains(mo2, high_first)) if _X145(chain) and (
        base := _base(chain)) and (why := damage(mo2, base, _X164(chain)))),
            *_stale_scripts(mo2, high_first, plugins)]
def _load_order(ctx): return _X217(p).splitlines() if isf(p := _X474(ctx)) else []
def guard(ctx, high_first, off=(), *, snapshot=None):
    folder = mp(ctx, SOURCES)
    live = excl((names := [n for n in high_first if n != SOURCES]), off)
    rows = []
    while (found := unsafe(ctx.mo2, live, _load_order(ctx))):
        if snapshot:
            snapshot(ctx, mod_files=[p for p, _, _ in found])
        for p, name, why in found:
            if not (script := extcf_eq(p, '.pex')) and nexi((kept := (folder / p.name))):
                folder.mkdir(exist_ok=True)
                shutil.copy2(p, kept)
            p.replace(next((q for n in range(99) if nexi((q := p.with_name(p.name + '.mohidden' + f'.{n}' * (n > 0)))))))
            ap_d(rows, 'plugin mod why', p.name, name, why)
            print('[cht] {} from {} no longer wins ({})'.format(p.name, name, why) + '; its texts are still used' * (not script))
    if rows:
        write_json(pf(ctx, 'modops-truecopy.json'), {'schema': 'modops.truecopy.v1', 'moved': rows})
    if nisd(folder):
        return names
    known = _chains(ctx.mo2, live)
    for p in [*_plugins(folder), *folder.glob('*.mohidden')]:
        if (wanted := (plain if cfin((plain := p.name.removesuffix('.mohidden')), known) else plain + '.mohidden')) != p.name:
            p.replace(p.with_name(wanted))
    return [*names, SOURCES]
_ASSET_DISK = {}
_ASSET_DIRTY = [False]
_PATCH_DISK = {}
_SORT_LOADED = set()
_SORT_LOCK = threading.Lock()
register_cache(lambda: (_ASSET_DISK.clear(), _PATCH_DISK.clear(), _SORT_LOADED.clear(), _ASSET_DIRTY.__setitem__(0, False)))
_FACE_SUBS = ('skse/plugins/xpmf', 'textures/actors/character/facegendata/facetint', 'meshes/actors/character/facegendata/facegeom')

def _mod_stamp(folder):
    try:
        rec = 0
        subs = []
        todo = [(str(folder), '')]
        while todo:
            cur, rel = todo.pop()
            with os.scandir(cur) as it:
                for e in it:
                    nm = ncf(e)
                    if isd_ns(e): ap(subs, (rn := rel + nm), 0, os.stat(e.path).st_mtime_ns) or ap(todo, e.path, rn + '/')
                    elif not rel:
                        if wraps(nm, '.modops-', '.json'): rec = max(rec, stat_ns(e).st_mtime_ns)
                        elif nm.endswith((*_PLUGIN_EXTS, '.bsa')): ap(subs, nm, (st := stat_ns(e)).st_size, st.st_mtime_ns)
        return (os.stat(folder).st_mtime_ns, rec, sorted(subs))
    except OSError: return

def _sort_disk(mo2, name, target, save=False):
    if mo2 and isd((p := Path(mo2))) and (isd(p / 'modops') or isd(p / 'profiles')):
        store = p / 'modops/cache' / name
        with _SORT_LOCK:
            if save: try_or(lambda: arb_p(store, _mdumps(dict(target))), None, _E_OVT)
            elif (sk_ := str(store)) not in _SORT_LOADED:
                _SORT_LOADED.add(sk_)
                if isf(store) and is_dict((raw := try_or(lambda: _mloads(rbytes(store)), None, (*_E_OVT, EOFError)))): target.update(raw)

def _mod_patch_facts(folder):
    ps = _plugins(folder)
    plugs = lmap(ncf, ps)
    masters = suniq(cf(m) for _, h in iter_tes4_headers(ps, require_hedr=False) if h for m in h['masters'])
    def _f(r, x): return [_X133(p.relative_to(d)).as_posix().casefold() for p in d.rglob('*' + x)] if isd((d := folder / r)) else []
    return (plugs, masters,
        [cf(Path(d, f).relative_to(folder)) for top in _QT3 for d, _, fs in os.walk(folder / top) for f in fs] if plugs or masters else [],
        [relp(p, folder).casefold() for p in (folder / _FACE_SUBS[0]).rglob('*.json')] if isd(folder / _FACE_SUBS[0]) else [],
        (tints := _f(_FACE_SUBS[1], '.dds')), _f(_FACE_SUBS[2], '.nif') if tints else [])

def patch_edges(mo2, names):
    root = _X213(mo2)
    dirty = False
    _sort_disk(mo2, 'patch-edges.marshal', _PATCH_DISK)
    owner = {}
    needs = {}
    files = {}
    xpmf = {}
    tints = {}
    heads = {}
    out = {}
    own_by = {}
    for n in names:
        st = _mod_stamp((fld := root / n))
        key = str(fld)
        if st is not None and (hit := _PATCH_DISK.get(key)) and _X149(hit, st): facts = hit[1]
        else:
            facts = _mod_patch_facts(fld)
            if st is not None:
                _PATCH_DISK[key] = (st, facts)
                dirty = True
        plugs, ms, pfs, xjs, tns, hds = facts
        is_tr = rx_b(TRANSLATION, n)
        if not (_X381(n) or is_tr):
            for p in plugs: add_s(owner, p, n)
            if plugs: sds(own_by, n).update(plugs)
            if ms: sds(needs, n).update(ms)
            if pfs: files[n] = frozenset(pfs)
        if _X204(n):
            if not is_tr and xjs: xpmf[n] = (frozenset(xjs), bool(plugs))
            if tns:
                tints[n] = frozenset(tns)
                heads[n] = frozenset(hds)
    if dirty: _sort_disk(mo2, 'patch-edges.marshal', _PATCH_DISK, True)
    E = frozenset()
    def _nocyc(a, b): return not (needs.get(a, E) & own_by.get(b, E))
    for n, masters in needs.items():
        if (nf := files.get(n)):
            for o in set().union(*(gt(owner, m) for m in masters)) - {n}:
                if _nocyc(o, n) and (nf & files.get(o, E)): push(out, n, o)
    for fw, (js, hp) in xpmf.items():
        if not hp and _QR111.search(fw) and nrx(_QR112, fw):
            for c, (cjs, _) in xpmf.items():
                if c != fw and (cjs & js) and fw not in gt(out, c): push(out, c, fw)
    for n, t in tints.items():
        if (whole := t & heads[n]):
            for o, ot in tints.items():
                if o != n and nv(heads, o) and (ot & whole) and _nocyc(o, n) and o not in gt(out, n): push(out, n, o)
    return {n: sorted(v) for n, v in out.items()}
def with_patches_above(ctx, entries):
    names = _X93(entries)
    key = [(n, os.stat(p).st_mtime_ns if isd(p := mp(ctx, n)) else 0) for n in names]
    if (known := ga(ctx, "_patch_edges")) is None or _X70(known, key): known = ctx._patch_edges = (key, patch_edges(ctx.mo2, names))
    return [{**e, "after": [*(gseq(e, "after")), *sub2(known, 1, e["name"])]} if _X119(e, known[1]) else e for e in entries]
def problems(ctx):
    from modops_vfs_engine import ordered_mods
    high = [*reversed(ordered_mods(ctx.profile_dir))]
    place = {n: i for i, n in enumerate(high)}
    return [*('{}：{} 的中文版蓋過原模組，但遊戲資料不同（{}）'.format(p.name, name, why) for p, name, why in unsafe(ctx.mo2, high, _load_order(ctx))),
            *(f"{patch} 應該蓋過 {base}" for patch, bases in patch_edges(ctx.mo2, high).items() for base in bases if vgt(place, patch, place[base]))]
def repair_lowest_priority(names):
    return sk(names, lambda n: (cfeq(n, SOURCES), cfeq(n, REPAIR_MOD)))
LABELS = read_json(REPO_ROOT / 'config/mo2-labels.json')
KINDS = {k: (i, k) for i, t in enumerate(LABELS["themes"]) for k in t["kinds"]}
def theme(entry):
    return gor(KINDS, entry.get("subtype") if (cat := ("Generated" if _UI_PINNED.match(entry["name"]) and _X373(entry, (REPAIR_MOD, SOURCES))
        and _X278(entry) else entry_category(entry))) not in _QT2 else None,
        (next((i for i, t in enumerate(LABELS["themes"]) if cat in t["from"])), ""))
def label(place, lang): return (sub2(row, "kinds", place[1]) if place[1] else row)[lang] if (row := sub2(LABELS, "themes", place[0])) else ""
def _asset_keys(folder):
    from modops_shared import _win_long_path
    if ncf((fp := Path(folder)).parent) == 'mods': _sort_disk(fp.parent.parent, 'asset-keys.marshal', _ASSET_DISK)
    key = str(fp)
    if (st := _mod_stamp(fp)) is not None:
        with _SORT_LOCK:
            if (hit := _ASSET_DISK.get(key)) and _X149(hit, st): return set(hit[1])
    loose = set()
    bsa_keys = set()
    todo = [(str(_win_long_path(fp)), "")]
    while todo:
        base, rel = todo.pop()
        try:
            if not _op_isd(base):
                continue
            with os.scandir(base) as found:
                rows = [(e, rel + ncf(e)) for e in found]
        except OSError:
            continue
        for e, r in rows:
            try:
                is_sub = isd_ns(e)
            except OSError:
                continue
            if is_sub:
                ap(todo, e.path, r + "/")
                continue
            if r == "meta.ini" or not nsw(r, _QT1):
                continue
            loose.add(r)
            if _X698(r) and "/" not in r:
                try:
                    for bpath in __import__("modops_vfs_engine").bsa_paths(p_ent(e)):
                        if (bp := _X547(slcf(bpath))) and nsw(bp, _QT1):
                            bsa_keys.add(bp)
                except _E_OVS:
                    pass
    res = {f'loose:{k}' for k in loose} | {f'bsa:{k}' for k in bsa_keys} | {"*" + _MAP.sub("",
        k.replace("textures/pbr/", "textures/")).removesuffix(".dds") for k in loose | bsa_keys if wraps(k, "textures/", ".dds")}
    if st is not None:
        with _SORT_LOCK:
            _ASSET_DISK[key] = (st, tuple(res))
            _ASSET_DIRTY[0] = True
    return res
def tarjan_scc(graph):
    idx = {}
    low = {}
    stack = []
    on_s = set()
    out = []
    cur = 0
    for root in sorted(graph):
        if root in idx:
            continue
        work = [(root, iter(sorted(gt(graph, root))), True)]
        while work:
            v, nbrs, init = last(work)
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
                if w in on_s:
                    low[v] = min(low[v], idx[w])
            else:
                work.pop()
                if work:
                    low[p] = min(low[(p := sub2(work, -1, 0))], low[v])
                if veq(low, v, idx[v]):
                    comp = []
                    while True:
                        w = stack.pop()
                        on_s.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    out.append(comp)
    return out
def classify_aio_breadth(folder_or_keys):
    rels = ['textures/' + r[13:] if _X699(r) else r for r in (_X65(k)[1] if k.startswith(_QT3007) else k for k in (_asset_keys(folder_or_keys) if isinstance(folder_or_keys, (str, os.PathLike)) else set(folder_or_keys)) if _X221(k))]
    return mk('kind domains breadth', 'aio' if _X462(doms := sorted({dom for dom, pfxs in _AIO_DOMAINS if any((r.startswith(tuple(pfxs)) for r in rels))})) else 'multi' if _X286(doms) else 'specific' if _X19(doms) else 'empty', doms, len(doms))
def _tier14_slot(name, cat=None):
    low = cf(name)
    if cat in _QT3006 and nsw(low, _QT2000): return
    for i, pfx in enumerate(_T14B_ORDER):
        if low.startswith(pfx): return 15, i
    for i, pfx in enumerate(_T14A_ORDER):
        if low.startswith(pfx): return 14, i
    return (15, len(_T14B_ORDER) - 3) if (_X476(low) or low.startswith("modops_")) else (None)
def canonical_14tier_order(entries, mods_dir=None, *, masters_by_mod=None, disk_order=True):
    mcount = {cf(k): int(v) if isinstance(v, _T_SI) else len(v) for k, v in (masters_by_mod or {}).items()}
    ranked = []
    for idx, raw in enumerate(entries):
        nm = _X18(e := (raw if is_dict(raw) else {"name": str(raw)}))
        cat = entry_category(e)
        tie = -idx if disk_order else idx
        if (t14 := _tier14_slot(nm, cat)) is not None:
            key = (t14[0], t14[1], 0, tie)
        elif cat == "Patches":
            key = (12, mcount.get(cf(nm), len(_X371(e)) + len(_X370(e))), 0, tie)
        elif cat == "Translation":
            key = (13, 0, 0, tie)
        elif cat == "Generated" or (t_idx := theme(e)[0]) >= 13:
            key = (14, len(_T14A_ORDER), 0, tie)
        else:
            aio_rk = 1
            if mods_dir and isd(Path(mods_dir, nm)):
                aio_rk = 0 if (b := classify_aio_breadth(Path(mods_dir, nm))["breadth"]) >= 3 else 1 if b in _QT3008 else 2
            key = (min(t_idx + 1, 11), aio_rk, 0, tie)
        ap(ranked, key, nm)
    low_to_high = [nm for _, nm in sk(ranked, ig(0))]
    return list(reversed(low_to_high)) if disk_order else low_to_high
def _blocks(low, above, group):
    inside = {n: i for i, n in enumerate(low)}
    need = _Cnt()
    for n in low:
        need.update((m for m in above[n] if m in inside))

    def fill(order):
        left = need.copy()
        ready = _dd(list)
        blocks = []
        for n in low:
            if nv(left, n):
                vapp(ready, group[n], n)
        for g in order:
            block = []
            todo = ready.pop(g, [])
            while todo:
                block.append((n := todo.pop()))
                for m in (m for m in above[n] if m in inside):
                    left[m] -= 1
                    if nv(left, m):
                        (todo if veq(group, m, g) else ready[group[m]]).append(m)
            blocks.append(block)
        return blocks if leq(low, sum_m(len, blocks)) else None
    order = []
    groups = sorted({group[n] for n in low})
    while (blocks := fill(order)) is None:
        ban(lgt(order, max(1, len(low)) * max(1, len(groups))), 'cycle in group_mods constraints')
        order += groups
    cur = fill((kept := {i: g for i, (g, b) in enumerate(zip(order, blocks)) if b}).values())
    for i in srev(kept):
        if (nxt := fill([g for k, g in kept.items() if k != i])) is not None:
            del kept[i]
            cur = nxt
    return [(g, sk(b, inside.__getitem__)) for g, b in zip(kept.values(), cur)]
def group_mods(mods_dir, high_first, off, places, rules=()):
    low = list(reversed(high_first))
    on = excl(high_first, off)
    prev = {}
    rows = []
    at = {n: i for i, n in enumerate(low)}
    above = {n: set() for n in low}
    _sort_disk((mo2 := Path(mods_dir).parent if ncf(Path(mods_dir)) == 'mods' else None), 'asset-keys.marshal', _ASSET_DISK)
    _ASSET_DIRTY[0] = False
    with ThreadPoolExecutor(8) as pool:
        for name, keys in zip(on, pool.map(lambda n: _asset_keys(Path(mods_dir, n)), on)):
            for key in keys:
                if (over := prev.get(key)) is not None: vadd(above, name, over)
                prev[key] = name
    if mo2 and _ASSET_DIRTY[0]:
        _ASSET_DIRTY[0] = False
        _sort_disk(mo2, 'asset-keys.marshal', _ASSET_DISK, True)
    made = _X325(LABELS) - 1
    for g in (n for n in on if sub2(places, n, 0) == made and _UI_PINNED.match(n)):
        for n in on:
            if vlt(at, n, at[g]): vadd(above, n, g)
            elif vlt(at, g, at[n]) and (_X491(g) or sub2(places, n, 0) == made): vadd(above, g, n)
    for bottom in (n for n in on if cfin(n, (SOURCES.casefold(), REPAIR_MOD.casefold()))):
        vupd(above, bottom, (m for m in on if vlt(at, bottom, at[m])))
    pbr_spec = {n for n in on if not _pbr_kind(n, _PBR_BASE) and (not _pbr_kind(n, _PBR_AIO)) and (_has_pbr_name(n) or isd(Path(mods_dir, n, 'PBRNifPatcher')))}
    aio_set = {n for n in on if _pbr_kind(n, _PBR_AIO) and (not _pbr_kind(n, _PBR_BASE))}
    smim_set = {n for n in on if _pbr_kind(n, _PBR_BASE) and (not _pbr_kind(n, _PBR_VAN))}
    for base in (n for n in on if _pbr_kind(n, _PBR_BASE)):
        vupd(above, base, (m for m in pbr_spec | aio_set if vlt(at, base, at[m])))
    for van in (n for n in on if _pbr_kind(n, _PBR_VAN)):
        vupd(above, van, (m for m in smim_set if vlt(at, van, at[m])))
    for aio in aio_set:
        vupd(above, aio, (m for m in pbr_spec if vlt(at, aio, at[m])))
    by_cf = cfm(on)
    for a, b in (sk((by_cf[_X84(p)], by_cf[_X466(p)]), at.__getitem__) for p in rules if is_text(p[0]) and is_text(p[1]) and cfne(p[0], _X466(p))
    and ({_X84(p), _X466(p)} <= by_cf.keys())):
        vadd(above, a, b)
    order = {n: [*sub2(LABELS['themes'], t, 'kinds')].index(k) if k else -1 for n, (t, k) in places.items()}
    for t, block in _blocks(low, above, {n: p[0] for n, p in places.items()}):
        ap(rows, (t, ''), [])
        for _, names in _blocks(block, above, order):
            if (kind := sub2(places, names[0], 1)) in ('', _X164(last(rows))) or llt(names, LABELS['min_again' if any((_X149(r, (t, kind)) for r
    in rows)) else 'min_kind']):
                sub2(rows, -1, 1).extend(names)
            else:
                ap(rows, (t, kind), names)
    return rows
def write_purposes(ctx, ask=None, batch=40):
    import modops, modops_models
    if _X7(ctx) == 'en':
        return 0
    catalogue = modops.load_json(ctx.catalogue)
    todo = dict(enumerate([e for e in catalogue['entries'] if _X46(e) and e.get('why') and ng(e, 'purpose_zh')][:batch]))
    reply = (ask or modops_models.run)('translate', jnl(LABELS['prompt']) + jdump(rows), timeout=300, profile_dir=ctx.profile_dir) if (rows := [{'i': i,
    **{k: e[k] for k in _QT0 if e.get(k)}} for i, e in todo.items()]) else {}
    count = 0
    for a in _X683(gmap(reply, 'answer')):
        if (e := todo.get(a.get('i'))) is None or not 4 <= len((text := gs_s(a, 'zh'))) <= 30 or (not _rsearch('[一-鿿]',
    text)) or _rsearch(LABELS['refuse'], text):
            continue
        e.update(purpose_zh=text, **{'subtype': a['c']} if gin(a, 'c', KINDS) else {})
        count += 1
    if count:
        modops.write_catalogue(ctx.catalogue, catalogue)
    return count
def _put_ini(path, *pairs):  # keeps every other byte: a name in an unknown encoding, the line ends
    from modops_bootstrap import set_ini
    text = functools.reduce(lambda t, pair: set_ini(t, *pair), pairs, (old := path.read_bytes().decode("utf-8-sig", "surrogateescape") if isf(path) else ""))
    if (text := text if "\r\n" in old else _X67(text)) != old: path.write_bytes(text.encode("utf-8", "surrogateescape"))
def _ini_text(raw, key):
    text = m[1] if (m := _rsearch('(?m)^%s="?(.*?)"?\\r?$' % key, raw)) else ""
    return _QR114.sub(lambda m: chr(i16(m[1])) if m[1] else m[2], text)
def label_mods(mo2, lang, entries):
    mo2, first, path = (Path(mo2), LABELS['first_id'], Path(mo2, 'modops/mo2-labels.json'))
    was = read_json_dict(path)
    now = {}
    ours = {}
    for (i, k), n in (ids := {(i, k): (first + i) * 100 ** bool(k) + j for i, t in enumerate(LABELS['themes']) for j, k in enumerate(('',
        *t['kinds']))}).items():
        ours[str(n)] = '{}|{}|{}'.format(n, _QR115.sub('', label((i, k), lang)), first + i if k else 0)
    cats = mo2 / 'categories.dat'
    others = [r for r in _read_low(cats, str).splitlines() if '|' in r and _X524(_X690(r), ours)]
    if _read_low(cats, str) != (rows := j0((r + '\n' for r in (*others, *ours.values())))):
        wtext(cats, rows)
    if nexi((nexus := (mo2 / 'nexuscatmap.dat'))):
        nexus.touch()
    if isf((main := (mo2 / 'ModOrganizer.ini'))):
        _put_ini(main, ('Settings', 'language', _QT1007[lang]))
    for e in entries:
        texts = dict(zip(_QT116, nx((n[1:] for n in LABELS['notes'] if _X278(e) and _rsearch(n[0], e['name'], _RI))) or (gstr(e, 'purpose_zh'), gstr(e,
            'why'))))
        ini = _X6(mo2, e['name'], 'meta.ini')
        place = theme(e)

        def stamp():
            return fmns(ini) if isf(ini) else 0
        number = ','.join((vs(ids, p) for p in dict.fromkeys((place, (place[0], '')))))
        if (row := was.get(e['name'])) != [stamp(), number, (text := j1(vsp(texts, lang)))]:
            said = _ini_text((raw := _read_low(ini, str)), 'comments')
            pairs = [('General', 'category', '"' + ','.join([number, *[c for c in _X3(_ini_text(raw, 'category')) if any((_X149(_X690(r), c) for r in others))]]) + ',"')]
            if said in ('', *texts.values(), row[2] if row else '') or _rsearch(LABELS['replace'], said):
                ap(pairs, 'General', 'comments', jdump(text))
            _put_ini(ini, *pairs)
            row = [stamp(), number, text]
        now[e['name']] = row
    if now != was:
        write_json(path, now)
