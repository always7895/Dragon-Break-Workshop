from modops_shared import use_shared, read_json_dict as _read_json
use_shared(globals())
from modops_tool_engine import PLUGIN_SUFFIXES
from modops_vfs_engine import BASE_PLUGINS
_IMPLICIT_MASTERS = frozenset(map(cf, BASE_PLUGINS))
load_consts(globals(), "lod_c")
LOD_PLUGIN_KEYS = (LOD_ESM, LOD_ESP, OCCLUSION)
def _os_or(fn, default): return try_or(fn, default, OSError)
def _plugins(folder):
    return _os_or(lambda: [p for p in folder.iterdir() if isf(p) and extcf_in(p, PLUGIN_SUFFIXES)], [])
def _matches(name, base): return (low := name.casefold()) == (base := base.casefold()) or low.startswith(base + " - ")
def prune_orphan_underside_nifs(output_dir, ctx=None, *, extra_roots=(), dry_run=False):
    if nisd((terrain := ((root := Path(output_dir)) / 'meshes/terrain'))) or not (nifs := [p for p in sorted(grglob(terrain)) if isf(p)
        and cf_end(p.name, '_underside.nif')]):
        return []
    roots = [root, *map(Path, extra_roots)]
    if ctx is not None and ga(ctx, 'mo2'):
        mods_dir = mp(ctx)
        if (has_ml := bool((prof := ga(ctx, 'profile_dir')) and isf((ml := Path(prof, 'modlist.txt'))))):
            roots += [mods_dir / ln[1:].strip() for ln in rtext_s(ml).splitlines() if ln.startswith('+') and ln[1:].strip()]
        if isd(mods_dir):
            roots += [d for d in mods_dir.iterdir() if isd(d) and (dn := ncf(d))
                and ('xlodgen' in dn and 'output' in dn if has_ml else new(dn, '_separator'))]
        if isd((ov := m2(ctx, 'overwrite'))):
            roots.append(ov)
        if (g := ga(ctx, 'game')) and isd((gd := Path(g, 'Data'))):
            roots.append(gd)
    have_dds = set()
    bsa_list = []
    pruned = []
    for r in dict.fromkeys(roots):
        if nisd(r):
            continue
        if isd((td := (r / 'textures/terrain'))):
            have_dds.update((relp(d, r).casefold() for d in td.rglob('*.dds') if isf(d)))
        bsa_list.extend(filter(isf, r.glob('*.bsa')))
    for nif in nifs:
        try:
            if (refs := {slcf(m[0].decode('ascii', 'ignore')) for m in _UNDERSIDE_TEX_RE.finditer(nif.read_bytes())}):
                if bsa_list and (not refs <= have_dds):
                    from modops_vfs_engine import bsa_paths
                    for b in bsa_list:
                        have_dds.update((f for f in bsa_paths(b) if wraps(f, 'textures/terrain/', '.dds')))
                    bsa_list.clear()
                if not refs <= have_dds:
                    if not dry_run:
                        nif.unlink()
                    pruned.append(relp(nif, root))
        except OSError:
            pass
    return pruned
def _topo_band(items, masters_of):
    if masters_of is None or llt(items, 2): return items
    by_k = cfm(items)
    out = []
    done = set()
    visiting = set()
    def emit(k):
        if k in done or k in visiting or k not in by_k: return
        visiting.add(k)
        for m in masters_of(by_k[k]) or (): emit(cf(m))
        visiting.discard(k)
        done.add(k)
        out.append(by_k[k])
    for n in items: emit(n.casefold())
    return out
def _mset(masters_of, n): return smap(cf, masters_of(n) or ()) if masters_of is not None else set()
def _close(xs, seed, ms):
    while g := {m for n in xs if cfin(n, seed) for m in ms(n)} - seed: seed |= g
    return seed
def place_lod_plugins(names, is_master, tail=(), masters_of=None):
    names = list(names)
    extra = smap(cf, tail)
    if not (found := {n.casefold(): n for n in names if cfin(n, LOD_PLUGIN_KEYS)}): return names
    rest = cf_excl(names, found)
    in_tail = {k for n in rest if (k := n.casefold()).startswith(LOD_TAIL_PREFIXES) or k in extra}
    def ms(n): return _mset(masters_of, n)
    while masters_of is not None and (g := {cf(n) for n in rest if cfnin(n, in_tail)
            and bool((m := ms(n)) & (in_tail | {LOD_ESP, OCCLUSION}) or (not is_master(n) and LOD_ESM in m))}): in_tail |= g
    esm_deps = {cf(n) for n in rest if is_master(n) and cfnin(n, in_tail) and LOD_ESM in ms(n)}
    while masters_of is not None and (g := {cf(n) for n in rest
            if is_master(n) and cfnin(n, in_tail) and cfnin(n, esm_deps) and ms(n) & esm_deps}): esm_deps |= g
    head_m = lflt(is_master, (raw_head := [n for n in rest if cfnin(n, in_tail) and cfnin(n, esm_deps)]))
    head_r = [n for n in raw_head if not is_master(n)]
    if masters_of is not None and head_m and head_r:
        if hm_hoist := cf_keep(head_r, _close(head_r, {m for n in head_m for m in ms(n)}, ms)):
            head_m = _topo_band(head_m + hm_hoist, masters_of)
            head_r = cf_excl(head_r, cfs(hm_hoist))
    head = head_m + head_r
    at = len(head_m)
    esm_list = _topo_band(cf_keep(rest, esm_deps), masters_of)
    tail_list = _topo_band(cf_keep(rest, in_tail), masters_of)
    if LOD_ESM in found and masters_of is not None:
        if hoisted := _topo_band(cf_keep(head[at:], _close(head[at:], {m for n in (found[LOD_ESM], *esm_list) for m in ms(n)}, ms)), masters_of):
            head = head[:at] + hoisted + cf_excl(head[at:], cfs(hoisted))
            at += len(hoisted)
    if LOD_ESM in found: head[at:at] = [found[LOD_ESM], *esm_list]
    else: head += esm_list
    return head + [found[k] for k in (LOD_ESP, OCCLUSION) if k in found] + tail_list
def placement_problems(names, is_master, tail=(), masters_of=None):
    names = list(names)
    problems = []
    if masters_of is not None:

        def ms(n):
            return _mset(masters_of, n)
        by_k = cfm(names)
        non_m_lod = {k for k in (LOD_ESP, OCCLUSION) if k in by_k and (not is_master(by_k[k]))}
        tail_set = smap(cf, tail)
        if non_m_lod and any((not is_master(n) and (k := cf(n)) not in LOD_PLUGIN_KEYS and nsw(k, LOD_TAIL_PREFIXES) and (k not in tail_set) for n in names)):
            if (bad := [n for n in names if is_master(n) and _close(names, ms(n), ms) & non_m_lod]):
                problems.append('LOD_MASTER_HOIST: %s hoists non-master LOD above regular plugins' % jc(bad))
    want = place_lod_plugins(names, is_master, tail, masters_of)
    have = {n.casefold(): i for i, n in enumerate(names)}
    if want != names:
        moved = [(n.casefold(), 'LOD_ORDER: {} at {}, expected {}'.format(n, at + 1, i + 1)) for i, n in enumerate(want) if (at := cv(have, n)) != i]
        problems.extend([text for key, text in moved if key in LOD_PLUGIN_KEYS] or [text for _, text in moved])
    return problems
def lock_lod_order(profile_dir, is_master, write_text, tail=(), masters_of=None, implicit=()):
    changed = []
    placed = None
    imp_keys = _IMPLICIT_MASTERS | smap(cf, implicit)
    for path in (Path(profile_dir, 'plugins.txt'), Path(profile_dir, 'loadorder.txt')):
        if nisf(path):
            continue
        kept = []
        slots = []
        names = []
        active = {}
        for ln in (orig := rtext_s(path).splitlines()):
            key = (name := (s := ln.strip()).lstrip('*').strip()).casefold()
            if s and nsw(s, '#'):
                seen = key in active
                active[key] = gf(active, key) or s.startswith('*')
                if seen:
                    continue
                slots.append(len(kept))
                names.append(name)
            kept.append(ln)
        if placed is None:
            placed = place_lod_plugins(names, is_master, tail, masters_of)
        if path.name == 'loadorder.txt':
            rows = {n.casefold(): kept[i] for i, n in zip(slots, names)}
            keys = cfs(placed)
            drop = {i for i, n in zip(slots, names) if cfnin(n, keys) and (not ((k := cf(n)) in imp_keys or wraps(k, 'cc', _QT0)))}
            if not (shared := [n.casefold() for n in placed if cfin(n, rows)]):
                kept = [ln for idx, ln in enumerate(kept) if idx not in drop] + placed
            else:
                for i, key in (at := dict(zip([i for i, n in zip(slots, names) if cfin(n, keys)], shared))).items():
                    kept[i] = rows[key]
                if keys <= set(rows):
                    kept = [ln for idx, ln in enumerate(kept) if idx not in drop]
                else:
                    after = {}
                    first = []
                    last_key = None
                    rebuilt = []
                    for n in placed:
                        if (k := n.casefold()) in rows:
                            last_key = k
                        else:
                            (first if last_key is None else sdl(after, last_key)).append(n)
                    for idx, ln in enumerate(kept):
                        if idx in drop:
                            continue
                        key = scf(ln) if idx in at else None
                        rebuilt += (first if key == shared[0] else []) + [ln] + gl(after, key)
                    kept = rebuilt
        else:
            for i, name in zip(slots, placed):
                kept[i] = ('*' if cv(active, name) else '') + name
        if kept == orig:
            continue
        write_text(path, jnl(kept))
        changed.append(path.name)
    return changed
def post_lod_report(ctx, capacity_result, *, implicit, is_master, is_light, fingerprint_now, count_refs, tail=(), masters_of=None):
    from modops_vfs_engine import FAIL_THRESHOLD
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    ap_ = (problems := placement_problems((active := lflt(None, active_plugins_list((profile := pf(ctx))))), is_master, tail, masters_of)).append
    if not (built := (state.get('input_fingerprint') if geq((state := _read_json(profile / 'modops-lod-auto.json')), 'status', 'CURRENT') else None)):
        ap_('ORDER_UNVERIFIED: modops-lod-auto.json holds no CURRENT input fingerprint')
    elif fingerprint_now != built:
        ap_('ORDER_DRIFT: the load order differs from the one LOD was generated for')
    extra = cf_excl(implicit, cfs(active))
    light = gi((counts := gmap((cap := (capacity_result or {})), 'counts')),
        'light') + (lights := (0 if (imp_in := bool(cap.get('implicit_included'))) else sum((bool(is_light(n)) for n in extra))))
    if cap.get('issues'):
        ap_('PLUGIN_BUDGET_UNVERIFIED: %s active plugin(s) missing or unreadable' % vl(cap, 'issues'))
    if (full := (gi(counts, 'full') + (0 if imp_in else len(extra) - lights))) > FULL_LIMIT or light > LIGHT_LIMIT:
        ap_('PLUGIN_BUDGET: full {}/{}, light {}/{}'.format(full, FULL_LIMIT, light, LIGHT_LIMIT))
    refs = count_refs(ctx.mo2, profile, Path(game, 'Data') if (game := ga(ctx, 'game')) else None, implicit=extra)
    if (bad := ((_c0 := refs.get)('error') or (_c0('missing') or _c0('unreadable') or [])[:5])):
        ap_(f'REFS_UNVERIFIED: {bad}')
    elif gi0(refs, 'spec_count') >= FAIL_THRESHOLD:
        ap_('REFS_OVER_LIMIT: {} >= {}'.format(refs['spec_count'], FAIL_THRESHOLD))
    return mk('schema status problems fingerprint lod_plugins plugins refs', GATES_SCHEMA, 'FAIL' if problems else 'PASS', problems, built, {n: i + 1 for i,
        n in enumerate(active) if cfin(n, LOD_PLUGIN_KEYS)}, mk('full light limit_full limit_light implicit_added', full, light, FULL_LIMIT, LIGHT_LIMIT,
            extra), {**{k: _c0(k) for k in _QT976}, 'limit': FAIL_THRESHOLD})
LOD_PATCH_MOD = "ModOps_LOD_Patch"
LOD_PATCH_ESP = "ModOps_LOD_Patch.esp"
LOD_PATCH_SCHEMA = "modops.lod-patch.v1"
_LOD_OV = (LOD_ESP, OCCLUSION)
_CELL_WT = ("XCWT", "XCLW", "LTMP", "XCAS", "XCMO")
def build_lod_patch(ctx, order, visible, *, out_dir=None):
    import modops_conflict_patch as cp, modops_leveled as lv
    from modops_conflicts import stat_sha256
    clean = [n for n in order if cfnin(n, (cf(LOD_PATCH_ESP), 'modops_cht_overrides.esp')) and (not cf_start(n, 'modops - ')) and cfin(n, visible)]
    esp_p = (folder := (Path(out_dir) if out_dir else mp(ctx, LOD_PATCH_MOD))) / LOD_PATCH_ESP
    rec_p = folder / '.modops-generate.json'

    def res(st, fp, nr=0, nm=0):
        return mk('status fingerprint plugin records masters path', st, fp, LOD_PATCH_ESP, nr, nm, str(esp_p))
    if gaf(ctx, 'dry'):
        return res('DRY_RUN', '')

    def empty(fp_):
        unlink_ok(esp_p)
        if isd(folder) or fp_:
            mkdirs(folder)
            write_json(rec_p, mk('schema mod plugins fingerprint files records masters', LOD_PATCH_SCHEMA, LOD_PATCH_MOD, [], fp_, {}, 0, 0))
        return res('EMPTY', fp_)
    if not {LOD_ESP, OCCLUSION} & cfs(clean):
        return empty('')
    fp = sha256_json([LOD_PATCH_SCHEMA, [[k, stat_sha256(sub2(visible, k, 'path'))] for n in clean if (k := cf(n))]])
    if geq((rec := read_json_or(rec_p, {})), 'schema', LOD_PATCH_SCHEMA) and geq(rec, 'fingerprint', fp):
        if geq(rec, 'plugins', []) and nisf(esp_p):
            return res('EMPTY', fp)
        if isf(esp_p) and g2(rec, 'files', LOD_PATCH_ESP) == sha256_bytes(esp_p.read_bytes()):
            return res('CURRENT', fp, g0(rec, 'records'), g0(rec, 'masters'))
    meta = cp.scan_order(clean, visible)
    pos = {cf(n): i for i, n in enumerate(clean)}
    by_r = {}
    items = []
    ot = cp.type_lookup(meta)
    for pk, m in meta.items():
        for rk in m['recs']:
            if vin(rk, 2, (b'CELL', b'WRLD')):
                push(by_r, rk, pk)
    with cp.Reader(meta) as rdr:
        worlds = cp.Worlds(meta, pos, rdr, ot)
        rof = rdr.record
        dec_a = cp._decode_all
        rep_s = cp._replace_subs
        for rk, hs in by_r.items():
            ph = [p for p in hs if p not in LOD_PLUGIN_KEYS and p != rk[0]]
            if not (lh := keep(hs, _LOD_OV)) or not (ph or lgt(lh, 1)) or rk not in g2(meta, rk[0], 'recs', ()):
                continue
            if ((lr := rof((lw := max(lh, key=pos.get)), rk))['flags'] | (pr := rof((pw := (max(ph, key=pos.get) if ph else rk[0])), rk))['flags']) & 32:
                continue
            try:
                if (is_w := ((rt := rk[2].decode()) == 'WRLD')):
                    loc_w = bool(sub2(meta, pw, 'flags') & 128 and (not sub2(meta, lw, 'flags') & 128))
                    ds = dec_a({**pr, 'subs': [s for s in pr['subs'] if vne(s, 0, b'OFST') and (not (loc_w and veq(s, 0, b'FULL')))]}, ot)
                    ol = dec_a({**lr, 'subs': by_vne(lr['subs'], 0, b'OFST')}, ot)
                    if loc_w and (fl_ := dec_a(lr, ot, {'FULL'})):
                        ds = rep_s(ds, rt, {'FULL'}, fl_)
                    for s, tg in ((OCCLUSION, 'MHDT'), (LOD_ESP, 'RNAM')):
                        if s in lh:
                            ds = rep_s(ds, rt, {tg}, dec_a(rof(s, rk), ot, {tg}))
                    if OCCLUSION not in lh and nany((veq(x, 0, 'MHDT') for x in ds)) and (mh := dec_a(lr, ot, {'MHDT'})):
                        ds = rep_s(ds, rt, {'MHDT'}, mh)
                else:
                    ls = vdict(lr, 'subs')
                    if lw not in worlds.cells:
                        worlds.cells[lw] = cp.world_cells(sub2(meta, lw, 'path'), sub2(meta, lw, 'name'))
                    if lr['flags'] & 1024 or not (ld := ls.get(b'DATA', b'')) or ld[0] & 1 or llt((xc := ls.get(b'XCLC', b'')),
                        8) or ((wk := vget(worlds.cells, lw, rk[:2])) is None):
                        continue
                    ol = ds = dec_a(lr, ot)
                    ps = vdict(pr, 'subs')
                    for sr, tg in [(rof(s, rk), t) for s, t in ((OCCLUSION, 'TVDT'), (LOD_ESP, 'XCLC')) if s in lh and lw != s] + [(pr,
                        t) for t in _CELL_WT if ph and t.encode() in ps]:
                        if (dec := dec_a(sr, ot, {tg})):
                            ds = rep_s(ds, rt, {tg}, dec)
                    if ph and (md := cp._merge_cell_data(vdict(rof(rk[0], rk), 'subs').get(b'DATA', b'\x00\x00'), ld, ps.get(b'DATA', ld),
                        force_water=bool(ps.keys() & {b'XCWT', b'XCLW'}))) != ld:
                        ds = rep_s(ds, rt, {'DATA'}, [('DATA', [md])])
                if (sd := cp._semantic(rt, ds)) != (so := cp._semantic(rt, ol)):
                    ap(items, 'rec', cp._rec_item(rk, rt, lr, ds, [], [], lw, False, pw if is_w else lw, sorted({t for t, _ in (*sd, *so) if [v for k,
                        v in sd if k == t] != [v for k, v in so if k == t]}), None if is_w else {'key': wk,
                            'built': worlds.world(wk)}, None if is_w else _upf('<ii', xc)))
            except cp.Skip:
                pass
    if not items:
        return empty(fp)
    parts, skipped = cp.partition(items, clean, visible, max_masters=250)
    ban(lne(parts, 1) or bool(skipped), 'LOD patch exceeds 250-master cap (parts={}, skipped={})'.format(len(parts), len(skipped)))
    data, info = cp.build_plugin(parts[0], clean, visible, 1)
    ban((nm := vl(info, 'masters')) > 250, 'LOD patch exceeds 250 masters (%s)' % nm)
    mkdirs(folder)
    (tmp := (folder / (LOD_PATCH_ESP + '.tmp'))).write_bytes(data)
    try:
        lv.validate_light_header(tmp, (nr := info['records']), clean, 'LOD patch')
        cp.validate_plugin(tmp, info, clean, visible, ot)
    except Exception:
        unlink_ok(tmp)
        raise
    os.replace(tmp, esp_p)
    write_json(rec_p, mk('schema mod plugins fingerprint files records masters', LOD_PATCH_SCHEMA, LOD_PATCH_MOD, [LOD_PATCH_ESP], fp,
        {LOD_PATCH_ESP: sha256_bytes(data)}, nr, nm))
    return res('GENERATED', fp, nr, nm)
