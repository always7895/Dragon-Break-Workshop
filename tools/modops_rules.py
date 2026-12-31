from concurrent.futures import ThreadPoolExecutor, as_completed
from modops_shared import use_shared
use_shared(globals(), 'rules_c')
from modops_vfs_engine import BASE_PLUGINS, PLUGIN_EXTS, PluginError, bsa_inventory, iter_subrecords, ordered_mods, read_tes4
from modops_win32 import mft_change_time_ns
ROOT = REPO_ROOT
SCHEMA = 'modops.tool-inputs.v2'
HASH_MAX = 1 << 20
MARKS = 'modops-tool-marks.json'
TABLE = read_json(ROOT / 'config/tool-rules.json')
RULES = TABLE['tools']
TEXT = vt(TABLE, 'by_content')
NEVER, RUNTIME, BLAMES_INPUTS = (_rc(TABLE[k]) for k in _QT100)
_MO2_UI = _rc(b'^\\[(?:Geometry|Widgets|recentDirectories|Servers|DialogChoices)\\][^\\n]*(?:\\n(?!\\[)[^\\n]*)*\\n?', _RM)
_LOD_SWAP = _QR4002
_PARSED = {}
_SUMS = {}
_POOL = ThreadPoolExecutor(12)
_DISK_LOADED = set()
_DISK_DIRTY = {}
_CACHE_SIG = sha256_json([SCHEMA, 'v4-txst-norm', sorted({t for rule in RULES.values() for t in gt(rule, 'types')})])[:12]
_MFT_EXTS = ('.esp', '.esm', '.esl', '.bsa')
_TX_TAGS = {b'TX0%d' % i for i in range(8)}

def _disk_path(ctx):
    return _X332(ctx, 'rules-parsed-%s.marshal' % _CACHE_SIG) if _X134(ctx) else None

def _disk_save(ctx):
    if _X358(ctx) and (p := _disk_path(ctx)) and _DISK_DIRTY.pop(str(p), False): try_or(lambda: arb_p(p, _mdumps(_PARSED)), None, _E_OVT)
_RACILY_CLEAN_NS = 50000000
_WIN_EPOCH_NS = 11644473600000000000

def _racily_clean(mtime, ino=1, change_ns=1):
    return True if (not change_ns if is_nt() else ino == 0) else abs((now := time.time_ns()) - mtime) < _RACILY_CLEAN_NS or (is_nt()
        and mtime >= 10 ** 17 and abs(now - (change_ns - _WIN_EPOCH_NS if change_ns >= _WIN_EPOCH_NS else change_ns)) < _RACILY_CLEAN_NS)

def _once(kind, path, size, mtime, parse, ctx=None, ino=0, change_ns=0):
    if size <= 65536 or _racily_clean(mtime, ino, change_ns):
        return parse(path)
    if (dp := _disk_path(ctx)) and (sp := str(dp)) not in _DISK_LOADED:
        _DISK_LOADED.add(sp)
        if isf(dp):
            try:
                if is_dict((raw := _mloads(rbytes(dp)))):
                    _PARSED.update(raw)
            except (*_E_OVT, EOFError):
                pass
    if (key := (kind, path, size, mtime, ino, change_ns)) not in _PARSED:
        _PARSED[key] = parse(path)
        if dp:
            _DISK_DIRTY[sp] = True
    return _PARSED[key]

def _tree(root, overwrite):
    rows = []
    todo = [(str(root), '')]
    now = time.time_ns()
    while todo:
        folder, rel = todo.pop()
        try:
            with os.scandir(folder) as es:
                for e in es:
                    name = rel + ncf(e)
                    if isd_ns(e): ap(todo, e.path, name + '/')
                    elif e.is_symlink(): raise OSError(f'linked file or folder cannot be tracked: {e.path}')
                    elif name != 'meta.ini' and nsw(name, '.modops-') and new(name, _QT101) and not (overwrite and RUNTIME.fullmatch(name)):
                        ap(rows, name, (ep := e.path), (st := stat_ns(e)).st_size, st.st_mtime_ns, st.st_ino,
                            (mft_change_time_ns(ep) or 0) if now - st.st_mtime_ns < _RACILY_CLEAN_NS or name.endswith(_MFT_EXTS) else st.st_ctime_ns)
        except FileNotFoundError: pass
    return rows

def invalidate_scan_mods(ctx, mods=None):
    if (cur := ga(ctx, '_scan_trees')) is not None:
        ctx._scan_trees = None if mods is None else [(o, r) for o, r in cur if o != '<overwrite>' and not _owned(o, [mods] if is_text(mods) else mods)]

def _owned(owner, patterns):
    return any(fnmatch.fnmatchcase(cf(owner), cf(p)) for p in patterns)
_MISSING = object()

@_ctxmgr
def shared_scan(ctx):
    if (prev := ga(ctx, '_scan_trees', _MISSING)) is _MISSING: ctx._scan_trees = None
    try: yield ctx
    finally:
        if prev is _MISSING: hasattr(ctx, '_scan_trees') and delattr(ctx, '_scan_trees')
        else: ctx._scan_trees = prev

def scan(ctx):
    roots = ([('<game>', _X548(g))] if (g := _X48(ctx)) else []) + [(n, mp(ctx, n)) for n in ordered_mods(ctx.profile_dir)
        if not _owned(n, TABLE['ignore'])] + [('<overwrite>', _X290(ctx))]
    cached = dict(cur) if (cur := ga(ctx, '_scan_trees')) is not None else {}
    if cur is not None and _X522(cur) == _X522(roots): return cur
    if (todo := [r for r in roots if _X524(r, cached)]):
        cached.update(zip(_X522(todo), _POOL.map(lambda r: _tree(r[1], _X149(r, '<overwrite>')), todo)))
    res = [(n, cached[n]) for n, _ in roots]
    if hasattr(ctx, '_scan_trees'): ctx._scan_trees = res
    return res

def winners(rule, trees):
    ignore = gt(rule, 'ignore')
    wanted = None if (all_files := (pat := rule.get('files', '(?!)')) == '.') else _rc(pat).match
    return {k: r[1:] for owner, rows in trees if not (ignore and _owned(owner, ignore)) for r in rows for k in (r[0],)
        if all_files or wanted(k) or ('/' not in k and (k.endswith(PLUGIN_EXTS) or (rule.get('bsa') and _X698(k))))}
_TYPES = {t for rule in RULES.values() for t in gt(rule, 'types')}

def _overrides(data, pos, end, names, want_land=False):
    found = set()
    land = set()
    wrld_sigs = {}
    while pos < end:
        tag, size, flags, what = _upf('<4sIII', data, pos)
        if tag == b'GRUP':
            pos += size if (what in _QT102 if want_land else what in _QT103) and size >= 24 else 24
        else:
            if (mi := what >> 24) < len(names) - 1:
                key = '{}:{:x}'.format(names[mi], what & 16777215)
                if tag == b'LAND':
                    land |= {key}
                else:
                    found |= {key}
                    if tag == b'WRLD':
                        body = data[(b0 := pos + 24):b0 + size]
                        try:
                            wrld_sigs[key] = sha256_bytes(b''.join(sub + _spk('<I', len(val)) + bytes(val) for sub,
                                val in iter_subrecords(_zdec(body[4:]) if flags & 262144 else body) if sub not in _QT4059))
                        except (_zerr, PluginError, _serr, ValueError):
                            wrld_sigs[key] = sha256_bytes(body)
            pos += 24 + size
    return (found, land, wrld_sigs)

def _groups(path):
    mv = memoryview((data := rbytes(path)))
    sums = {}
    over = {}
    ws = {}
    txr = []
    pgs = []
    ltx = set()
    txraw = ''
    try:
        pos = (head := read_tes4(io.BytesIO(data), len(data)))['start']
        names = cfl((*(ms := head['masters']), (pn := cf(pn_of(path)))))
        def _rf(f): return (names[m] if (m := f >> 24) < len(names) else pn, f & 16777215)
        while lgt(data, pos):
            tag, size, label = _upf('<4sI4s', data, pos)
            ban(tag != b'GRUP' or size < 24 or llt(data, (e0 := pos + size)), 'not a top-level group')
            sums[key] = gs(sums, (key := dec_l(label))) + sha256_bytes(mv[(b0 := pos + 24):e0])
            if key in ('TXST', 'LTEX') or (key == 'STAT' and (pn == 'pgpatcher.esp' or wraps(pn, 'pg_', '.esp'))):
                p = b0
                while p < e0:
                    if p + 24 > e0 or data[p:p + 4] != label or (ne := p + 24 + u32(data, p + 4)) > e0:
                        if key == 'TXST': txraw += sha256_bytes(mv[b0:e0])
                        elif key == 'STAT': pgs = None
                        break
                    fl, fid = _upf('<II', data, p + 8)
                    b = try_or(lambda: _zdec(data[p + 28:ne]), data[p + 24:ne], _zerr) if fl & 262144 else data[p + 24:ne]
                    ok = _rf(fid)
                    rd = sha256_bytes(_pk('<I', fl & ~262144) + b) if key != 'LTEX' else ''
                    if key == 'STAT': pgs is not None and ap(pgs, *ok, rd)
                    elif (subs := try_or(lambda: list(iter_subrecords(b)), None, PluginError)) is None:
                        if key == 'TXST': txraw += sha256_bytes(b)
                    elif key == 'TXST':
                        ap(txr, (*ok, rd),
                            [sp for t, v in subs if t in _TX_TAGS and (sp := _X346(slcf(dec_l(v.strip(b'\x00 \t\r\n')))).removeprefix('textures/'))])
                    else: ltx |= {_rf(u32(v)) for t, v in subs if t == b'TNAM' and _X606(v)}
                    p = ne
            if ms and key in _TYPES:
                ov, land, w2 = _overrides(data, b0, e0, names, key == 'WRLD' and 'LAND' in _TYPES)
                sds(over, key).update(ov)
                if land: sds(over, 'LAND').update(land)
                ws |= w2
            pos = e0
        if pgs: sums['STAT'] = sha256_json(sorted(pgs))
        txw = [(r, tp) for r, tp in txr if not (tp and all(x.startswith('actors/') for x in tp))]
        for tk, rs in (('TXST_WORLD', _X522(txw)),
            ('TXST_LAND', [r for r, tp in txw if _X70(r, pn) or r[:2] in ltx or not tp or any('landscape/' in x or 'terrain/' in x for x in tp)])):
            if rs or txraw:
                if ms: sds(over, tk).update(f'{o}:{f:x}' for o, f, _ in rs if o != pn)
                sums[tk] = sha256_json([sorted(rs), txraw])
        return ([head['flags'], ms, sha256_bytes(mv[:head['start']])], sums, over, ws)
    except _E_VS: return ([sha256_bytes(data)], None, {}, {})

def code_files(names):
    seen = {}
    for name in (todo := list(names)):
        if name not in seen and isf((path := Path(ROOT, 'tools', name + '.py'))):
            seen[name] = hash_file(path)
            todo += _QR104.findall((text := rtext(path))) + [m for line in _QR105.findall(text) for m in _QR106.findall(line)]
    return {'~tools/%s.py' % n: seen[n] for n in sorted(seen)}

def program():
    return sha256_json(lmap(hash_file, sorted((ROOT / 'tools').glob('*.py'))))

def _bsa_for(b, s):
    return b == s or b.startswith(s + ' - ')
_LOOT_DLL_MEMO = StatMemo(8, copy_on_return=False)
_LOOT_DLL_RE = _rc('skse/plugins/([^/\'\\"\\s)]+\\.dll)', _RI)

def inputs(ctx, tool, trees=None, **facts):
    rows = {}
    _c0 = (rule := tool if is_dict(tool) else RULES[tool]).get
    game = _X48(ctx)
    if (types := _c0('types')) or _c0('files'):
        found = winners(rule, (trees := trees or scan(ctx)))
        names = {}
        wanted = _rc('(?m)^(?:' + _c0('files', '(?!)') + ')')
        active_set = set((active := uniq(map(cf, (*(__import__('modops').implicit_game_plugins(ctx) if game else BASE_PLUGINS),
            *active_plugins_list(ctx.profile_dir))))))
        def _f5(n): return (*found[n], 0)[:5]
        def _st(n): return _X625(n)[0]
        active_stems = {_st(n) for n in active if '.' in n}
        inactive_stems = {_st(n) for n in found if n.endswith(PLUGIN_EXTS) and n not in active_set and '.' in n}
        ini_vals = {}
        extra_bsas = set()
        if (not_all := _c0('files') != '.') and _c0('bsa'):
            def _arc_ini(p, dst=None):
                try:
                    sec = ''
                    for ln in dec_sr(rbytes(p)).splitlines():
                        if (s := ln.strip()) and nsw(s, _QT109):
                            if s.startswith('[') and ']' in s: sec = scf(s[1:s.index(']')])
                            elif sec == 'archive' and '=' in s and (kl := _X556((kv := _X564(s)))) in _QT110:
                                vs = [scf(x) for x in _X3(kv[1]) if x.strip()]
                                if dst is not None: dst[kl] = vs
                                else: extra_bsas.update(vs)
                except OSError: pass
            for p in ([Path(game, 'Skyrim_Default.ini')] if game else []) + [Path(d, fn) for d, fns in ((_X498(ctx), _QT108), (_X52(ctx), _QT107)) if d for fn in fns]:
                _arc_ini(p, ini_vals)
            p_inis = {rel[:-4]: Path(path) for _, rws in trees for rel, path, *_ in rws if '/' not in rel and rel.endswith('.ini') and rel[:-4] in active_stems}
            for nm in active:
                if (ip := p_inis.get(_st(nm) if '.' in nm else '')): _arc_ini(ip)
        ini_bsas = {a for items in ini_vals.values() for a in items} | extra_bsas
        game_data = cf(_X215(ctx).resolve()) if game else ''
        touched = {}
        touched_sigs = {}
        whole = all_t = types == ['*']
        masters_of = {}
        if types:
            for name in active:
                if name in found:
                    p, sz, mt, ino, chg = _f5(name)
                    head, sums, over, wsigs = g if _X602(g := _once('plugin', p, sz, mt, _groups, ctx, ino, chg)) else (*g, {})
                    if sums is not None: masters_of[name] = cfl(head[1])
                    if all_t or sums is None or (hits := [sums[t] for t in types if t in sums]):
                        names[name] = 0
                        whole |= sums is None
                        for key in {k for t in types for k in gt(over, t)}:
                            push(touched, key, name)
                            if key in wsigs: push(touched_sigs, key, wsigs[key])
                        rows[name] = sha256_json([head[:2] if not all_t and sums and (name == 'pgpatcher.esp' or wraps(name, 'pg_', '.esp')) else head,
                            sitems(sums) if all_t and sums else hits if sums else ''])
        if whole and not all_t:
            keep_ord = set(names)
            while (add_m := {m for n in keep_ord for m in gt(masters_of, n) if m in found} - keep_ord): keep_ord |= add_m
            rows['~plugin order'] = sha256_json([n for n in active if n in keep_ord])
        else:
            rows['~plugin order'] = sha256_json(list(names) if whole else [(k, v) for k, v in sitems(touched) if _X145(v) and not (leq(gt(touched_sigs, k), len(v)) and _X19(set(touched_sigs[k])))])
        ml_dlls = try_or(lambda: _LOOT_DLL_MEMO.get_or_compute(ml, lambda p: cfs(_LOOT_DLL_RE.findall(rtext(p)))), None,
            OSError) if rule is RULES.get('loot') and (mo2 := _X134(ctx)) and isf((ml := Path(mo2, 'modops/loot-data/Skyrim Special Edition/masterlist.yaml'))) else None
        for name in found:
            path, size, mtime, ino, chg = _f5(name)
            if name not in rows and not ((name.endswith(PLUGIN_EXTS) and nrm(wanted, name)) or (ml_dlls is not None and wraps(name, 'skse/plugins/', '.dll') and vnin(_X105(name), -1, ml_dlls))):
                if _X698(name) and not_all and (((inner := _once('bsa', path, size, mtime, lambda p_: try_or(lambda: jn(sorted(map(cfn,
                    bsa_inventory(p_)))), None, _E_OVS), ctx, ino, chg)) is not None and nrx(wanted, inner)) or (name not in ini_bsas
                    and nany(_bsa_for((b := name[:-4]), s) for s in active_stems) and (ini_vals or extra_bsas or any(_bsa_for(b, s)
                    for s in inactive_stems)) and not (inner is None and game_data and cf(Path(path).parent.resolve()) == game_data))):
                    continue
                rows[name] = f'{size}:{mtime}'
        if _c0('bsa'):
            bsa_names = [r[:-4] for r in rows if _X698(r)]
            rows['~archive order'] = sha256_json([n for n in active if (s := _st(n)) and any(_bsa_for(b, s) for b in bsa_names)])
        read = [n for n in rows if n not in names and n in found and (ng(rule, 'by_time') or (sub2(found, n, 1) <= HASH_MAX and n.endswith(TEXT)))]
        if (store := m2(ctx, 'modops/tool-inputs/content.json')) not in _SUMS: _SUMS[store] = read_json_dict(store)
        known = _SUMS[store]
        norm = lmap(_f5, read)
        fresh = [r for r in norm if _racily_clean(*r[2:]) or (v := glist(known, r[0]))[:3] != list(r[1:4]) or not (_X352(v) and veq(v, 4, r[4]) or (nv(r, 4) and _X606(v)))]
        sums = dict(zip((fp_ := _X522(fresh)), _POOL.map(hash_file, fp_)))
        known |= (settled := {p: [sz, mt, ino, sums[p], chg] for p, sz, mt, ino, chg in fresh if not _racily_clean(mt, ino, chg)})
        if settled and not gaf(ctx, 'dry'):
            alive = {row[1] for _, tr_ in trees for row in tr_}
            try_or(lambda: arb_p(store, _X624(_jdumps({p: v for p, v in known.items() if p in alive}))), None, OSError)
        rows |= zip(read, (sums.get((p := r[0])) or sub2(known, p, 3) for r in norm))
        for name in read:
            if (is_s := name.startswith('seasons/')) or name in _QT111:
                raw_b = rbytes(sub2(found, name, 0))
                rows[name] = sha256_bytes(b'\n'.join(l for l in raw_b.splitlines() if l.strip() and l[:1] != b';' and nrx(_LOD_SWAP, l)) if is_s else raw_b.removeprefix(b'\xef\xbb\xbf'))
        if rule is RULES.get('grass'):
            ig_r = gt(rule, 'ignore')
            bh = {k: p for ow, tr_ in trees if not (ig_r and _owned(ow, ig_r)) for k, p, *_ in tr_ if k.endswith('_swap.ini')}
            if (bl := [(rb, sha256_bytes(b'\n'.join(kb))) for rb in sorted(bh) if (kb := [s for ln in try_or(lambda: rbytes(bh[rb]).splitlines(),
                (), OSError) if (s := ln.strip()) and s[:1] != b';' and _rs(b'(?i)\\b(?:GRAS|LTEX)\\b|grass|landscape', ln)])]):
                rows['~bos_grass'] = sha256_json(bl)
    for key, folder in (('root', game), ('profile', ctx.profile_dir), ('config', ROOT / 'config')):
        if (pattern := _c0(key)):
            for p in (sdir(folder) if isd((folder := Path(folder))) else []) + [m2(ctx, 'ModOrganizer.ini')] * (key == 'profile'):
                if isf(p) and _rmatch(pattern, ncf(p)):
                    rows[f'~{key}/{ncf(p)}'] = sha256_bytes(_MO2_UI.sub(b'', rbytes(p))) if p.name == 'ModOrganizer.ini' else hash_file(p)
    rows |= code_files(gt(rule, 'code'))
    rows |= {f'~pin {n}': sha256_json(__import__('modops_toolpins').TOOL_PINS[n]) for n in gt(rule, 'pins')}
    rows |= {f'~{n}': sha256_json(_at(read_json_dict(pf(ctx, f)), ks)) for n, (f, *ks) in gd(rule, 'facts').items()}
    if (keys := _c0('catalogue')):
        cat = read_json_dict(c) if (c := _X9(ctx)) else {}
        rows |= {f'~catalogue {k}': sha256_json(cat.get(k)) for k in keys}
    if _DISK_DIRTY: _disk_save(ctx)
    return {**rows, '~rule': sha256_json([SCHEMA, rule]), **{f'~fact {k}': sha256_json(v) for k, v in facts.items()}}
digest = sha256_json

def changed(was, now):
    return '{} input(s) changed, first: {}'.format(len(keys), keys[0].lstrip('~')) if (keys := sorted(k for k in {**was, **now}
        if gne(was, k, now.get(k)))) else ''

def damaged(folder, files, *, ctx=None):
    if ndict(files) or not files:
        return 'its receipt lists no files'
    root = Path(folder)
    if (cp := (mo2 / 'modops/tool-inputs/stat-hashes.marshal' if (mo2 := (m2(ctx) if _X134(ctx) else root.parent.parent
        if ncf(root.parent) == 'mods' else None)) is not None else None)):
        hash_cache(cp)
    files = {rel: d for rel, d in files.items() if not _rmatch(TABLE['moved_outputs'], cf(rel))}
    stop = _Event()

    def bad(rel):
        return '' if stop.is_set() or not try_or(lambda: hash_file(root.joinpath(*sp_s(str(rel)))) != cfk(files, rel), True,
            OSError) else stop.set() or f'output file missing or changed: {rel}'
    futs = [_POOL.submit(bad, rel) for rel in files]
    try:
        hit_rel = nx((msg for fut in as_completed(futs) if (msg := fut.result())), '')
    finally:
        stop.set()
        for fut in futs:
            fut.cancel()
        _wait_futures(futs)
    if cp and ctx and not gaf(ctx, 'dry'):
        hash_cache(cp, save=True)
    return hit_rel

def _lists(ctx, tool):
    return m2(ctx, 'modops/tool-inputs', cf(_QR112.sub('-', tool)) + '.json')

def listed(ctx, tool):
    return read_json_dict(_lists(ctx, tool))

def keep_list(ctx, tool, known, stored, rows):
    try:
        if (fp := digest(rows)) not in known and not gaf(ctx, 'dry'):
            arb_p(_lists(ctx, tool), _X624(jdump({**{k: v for k, v in known.items() if stored in (None, k)}, fp: rows})))
    except OSError:
        pass

def why_changed(known, stored, rows, drop='~none'):
    return 'no receipt' if not stored else '' if stored == digest(rows) else 'receipt from another rule set or toolkit version' if ndict((old := known.get(stored))) else changed(
        *({k: v for k, v in a.items() if not (k.startswith(drop) and k not in b)} for a, b in ((old, rows), (rows, old))))

def decide(ctx, tool, stored, output='', *, rule=None, trees=None, start='RAN', **facts):
    label = g2(RULES, tool, 'label', tool)
    if stored and is_dict((pre := ga(ctx, '_pre_run_merkle') if rule is None and trees is None and not (facts or output) else None)) and geq(pre, tool,
        stored):
        fp = stored
        why = ''
    else:
        known = listed(ctx, tool)
        try:
            fp = digest((rows := inputs(ctx, rule or tool, trees, **facts)))
        except _E_OVTA as exc:
            fp = None
            why = 'inputs unreadable: ' + _err(exc)
        else:
            why = output if stored == fp else why_changed(known, stored, rows)
            keep_list(ctx, tool, known, stored, rows)
    reason = why or 'inputs and output unchanged'
    if why and start:
        ctx._pre_run_merkle = None
        invalidate_scan_mods(ctx, [p] if (p := (rd := (rule if is_dict(rule) else gmap(RULES, tool))).get('output_mod') or g2(rd, 'receipt', 'mod')) else None)
    if start and ((status := start if why else 'CURRENT') == 'RAN' or gg((g2(_X8(ctx) or {}, 'tools', label) or [{}])[-1],
        'decision reason') != (status, reason)):
        __import__('modops').record_tool(ctx, label, status, reason)
    return (fp, why)

def _mark_tools():
    return [t for t, r in RULES.items() if geq(gd(r, 'receipt'), 'file', MARKS)]

def mark(ctx):
    marks = {}
    trees = scan(ctx)
    for tool in _mark_tools():
        if tool not in getattr(ctx, '_tools_failed', ()):
            marks[tool] = digest((rows := inputs(ctx, tool, trees)))
            keep_list(ctx, tool + '-mark', listed(ctx, tool + '-mark'), None, rows)
    write_json(pf(ctx, MARKS), marks)

def pre_run_merkle_snapshot(ctx, trees=None):
    trees = scan(ctx) if trees is None else trees
    pre = {}
    for t in _mark_tools():
        try:
            pre[t] = digest(inputs(ctx, t, trees))
        except _E_OVTA:
            pass
    ctx._pre_run_merkle = pre
    return {**pre}

def _at(value, keys):
    for key in keys:
        value = og(value, key)
    return value

def pending(ctx):
    out = {}
    trees = scan(ctx)
    catalogue = read_json(ctx.catalogue)
    prof = pf(ctx)
    enabled = ordered_mods(ctx.profile_dir)
    for tool, rule in RULES.items():
        if (at := rule.get('receipt')):
            mods = [n for n in enabled if _owned(n, [at['mod']])] if 'mod' in at else []
            if _at(catalogue, gt(at, 'enabled')) and not ('enabled' not in at and 'mod' in at and not mods):
                receipt = read_json_dict((mp(ctx, mods[-1]) if mods else prof) / at['file']) if mods or 'mod' not in at else {}
                fp = digest((rows := inputs(ctx, tool, trees, **{'lang': _X7(ctx)} if tool == 'final_scan'
                    else {'generator': catalogue['grass_generator']} if tool == 'grass' and gt_d(catalogue, 'grass_generator') else {})))
                tried, *keys = at.get('failed', [''])
                failed = _at(read_json_dict(prof / tried), keys) if tried else None
                if tool == 'easynpc' and not mods:
                    if g2(read_json_dict(prof / 'modops-autogen.json'), 'easynpc', 'status') == 'DISABLED':
                        continue
                    if _X135(en_auto := read_json_dict(prof / 'modops-easynpc-auto.json'), _QT1002) or (geq(en_auto, 'status', 'FAILED')
                        and BLAMES_INPUTS.search(gs_o(en_auto, 'error'))):
                        failed = _X238(en_auto)
                if not (failed and (failed == fp or not why_changed(listed(ctx, tool), failed, rows, '~fact '))) and (
                    stored := (receipt.get(at['field']) if all(geq(receipt, k, v) for k, v in gd(at, 'ok').items()) else None)) != fp and (
                    why := why_changed(listed(ctx, tool + '-mark' * veq(at, 'file', MARKS)), stored, rows, '~fact ')):
                    out[tool] = why
    _disk_save(ctx)
    return out

def terrain_lod_stale(ctx, trees=None):
    trees = trees or scan(ctx)
    rule = RULES['xlodgen']
    own_t = [(o, rs) for o, rs in trees if _owned(o, [rule['output']])]
    if not (times := [row[3] for _, rs in own_t for row in rs if _X693(row[0])]):
        return ''
    times += [fmns(rec) for owner, _ in own_t if isf((rec := m2(ctx, 'mods', owner, '.modops-autogen.json')))
        and read_json_or(rec, {}).get('tool_inputs')]
    built = max(times)
    ground = {name: max(row[2], os.stat(row[0]).st_ctime_ns) for name, row in winners(rule, trees).items() if '/' in name}
    return 'terrain LOD of {} is older than {} of {} winning landscape textures, first: {}'.format(time.strftime('%Y-%m-%d',
        time.localtime(built / 1000000000.0)), len(newer), len(ground), newer[0]) if (newer := sorted(n for n,
        at in ground.items() if at > built)) else ''
