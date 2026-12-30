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
_CACHE_SIG = sha256_json([SCHEMA, 'v3-wrld-land', sorted({t for rule in RULES.values() for t in gt(rule, 'types')})])[:12]

def _disk_path(ctx):
    return m2(ctx, 'modops', 'rules-parsed-%s.marshal' % _CACHE_SIG) if ga(ctx, 'mo2') else None

def _disk_save(ctx):
    if not gaf(ctx, 'dry') and (p := _disk_path(ctx)) and _DISK_DIRTY.pop(str(p), False):
        try:
            arb_p(p, _mdumps(_PARSED))
        except _E_OVT:
            pass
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
    while todo:
        folder, rel = todo.pop()
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    name = rel + ncf(e)
                    if isd_ns(e):
                        ap(todo, e.path, name + '/')
                    elif e.is_symlink():
                        raise OSError(f'linked file or folder cannot be tracked: {e.path}')
                    elif name != 'meta.ini' and nsw(name, '.modops-') and new(name, _QT101) and not (overwrite and RUNTIME.fullmatch(name)):
                        ap(rows, name, (ep := e.path), (st := stat_ns(e)).st_size, st.st_mtime_ns, st.st_ino, mft_change_time_ns(ep) or 0)
        except FileNotFoundError:
            pass
    return rows

def _owned(owner, patterns):
    return any((fnmatch.fnmatchcase(cf(owner), cf(p)) for p in patterns))
_MISSING = object()

@_ctxmgr
def shared_scan(ctx):
    if (prev := getattr(ctx, '_scan_trees', _MISSING)) is _MISSING:
        ctx._scan_trees = None
    try:
        yield ctx
    finally:
        if prev is _MISSING:
            if hasattr(ctx, '_scan_trees'):
                delattr(ctx, '_scan_trees')
        else:
            ctx._scan_trees = prev

def scan(ctx):
    if ga(ctx, '_scan_trees') is not None:
        return ctx._scan_trees
    roots = ([('<game>', Path(game, 'Data'))] if (game := ga(ctx, 'game')) else []) + [(n, mp(ctx, n)) for n in ordered_mods(ctx.profile_dir)
        if not _owned(n, TABLE['ignore'])] + [('<overwrite>', m2(ctx, 'overwrite'))]
    res = [(n, rows) for (n, _), rows in zip(roots, _POOL.map(lambda r: _tree(r[1], veq(r, 0, '<overwrite>')), roots))]
    if hasattr(ctx, '_scan_trees'):
        ctx._scan_trees = res
    return res

def winners(rule, trees):
    ignore = gt(rule, 'ignore')
    wanted = None if (all_files := (pat := rule.get('files', '(?!)')) == '.') else _rc(pat).match
    return {k: r[1:] for owner, rows in trees if not (ignore and _owned(owner, ignore)) for r in rows for k in (r[0],)
        if all_files or wanted(k) or ('/' not in k and (k.endswith(PLUGIN_EXTS) or (rule.get('bsa') and k.endswith('.bsa'))))}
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
    data = rbytes(path)
    mv = memoryview(data)
    sums = {}
    over = {}
    wrld_sigs = {}
    try:
        pos = (head := read_tes4(io.BytesIO(data), len(data)))['start']
        names = cfl((*(ms := head['masters']), pn_of(path)))
        while lgt(data, pos):
            tag, size, label = _upf('<4sI4s', data, pos)
            ban(tag != b'GRUP' or size < 24 or llt(data, (e0 := pos + size)), 'not a top-level group')
            sums[key] = gs(sums, (key := dec_l(label))) + sha256_bytes(mv[(b0 := pos + 24):e0])
            if ms and key in _TYPES:
                ov, land, ws = _overrides(data, b0, e0, names, key == 'WRLD' and 'LAND' in _TYPES)
                over.setdefault(key, set()).update(ov)
                if land:
                    over.setdefault('LAND', set()).update(land)
                wrld_sigs |= ws
            pos = e0
        return ([head['flags'], ms, sha256_bytes(mv[:head['start']])], sums, over, wrld_sigs)
    except _E_VS:
        return ([sha256_bytes(data)], None, {}, {})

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
_LOOT_DLL_CACHE = {}
_LOOT_DLL_RE = _rc('skse/plugins/([^/\'\\"\\s)]+\\.dll)', _RI)

def inputs(ctx, tool, trees=None, **facts):
    rows = {}
    _c0 = (rule := (tool if is_dict(tool) else RULES[tool])).get
    game = ga(ctx, 'game')
    types = _c0('types')
    if types or _c0('files'):
        found = winners(rule, (trees := (trees or scan(ctx))))
        names = {}
        wanted = _rc('(?m)^(?:' + _c0('files', '(?!)') + ')')
        active_set = set((active := uniq(map(cf, (*(__import__('modops').implicit_game_plugins(ctx) if game else BASE_PLUGINS),
            *active_plugins_list(ctx.profile_dir))))))

        def _f5(n):
            return (*found[n], 0)[:5]

        def _st(n):
            return n.rsplit('.', 1)[0]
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
                            if s.startswith('[') and ']' in s:
                                sec = scf(s[1:s.index(']')])
                            elif sec == 'archive' and '=' in s and ((kl := scf((kv := s.split('=', 1))[0])) in _QT110):
                                vs = [scf(x) for x in kv[1].split(',') if x.strip()]
                                if dst is not None:
                                    dst[kl] = vs
                                else:
                                    extra_bsas.update(vs)
                except OSError:
                    pass
            for p in ([Path(game, 'Skyrim_Default.ini')] if game else []) + [Path(d, fn) for d, fns in ((ga(ctx, 'ini'), _QT108), (ga(ctx,
                'profile_dir'), _QT107)) if d for fn in fns]:
                _arc_ini(p, ini_vals)
            p_inis = {rel[:-4]: Path(path) for _, rws in trees for rel, path, *_ in rws if '/' not in rel and rel.endswith('.ini')
                and rel[:-4] in active_stems}
            for nm in active:
                if (ip := p_inis.get(_st(nm) if '.' in nm else '')):
                    _arc_ini(ip)
        ini_bsas = {a for items in ini_vals.values() for a in items} | extra_bsas
        game_data = cf(gm(ctx, 'Data').resolve()) if game else ''
        touched = {}
        touched_sigs = {}
        whole = all_t = types == ['*']
        if types:
            for name in active:
                if name in found:
                    p, sz, mt, ino, chg = _f5(name)
                    head, sums, over, wsigs = g if leq((g := _once('plugin', p, sz, mt, _groups, ctx, ino, chg)), 4) else (*g, {})
                    if all_t or sums is None or (hits := [sums[t] for t in types if t in sums]):
                        names[name] = 0
                        whole |= sums is None
                        for key in {k for t in types for k in gt(over, t)}:
                            push(touched, key, name)
                            if key in wsigs:
                                push(touched_sigs, key, wsigs[key])
                        rows[name] = sha256_json([head, sitems(sums) if all_t and sums else hits if sums else ''])
        rows['~plugin order'] = sha256_json(list(names) if whole else [(k, v) for k, v in sitems(touched) if lgt(v, 1) and not (leq(gt(touched_sigs, k),
            len(v)) and leq(set(touched_sigs[k]), 1))])
        ml_dlls = None
        if rule is RULES.get('loot') and (mo2 := ga(ctx, 'mo2')) and isf((ml := Path(mo2, 'modops/loot-data/Skyrim Special Edition/masterlist.yaml'))):
            try:
                if (key := (str(ml), (st := ml.stat()).st_mtime_ns, st.st_size)) not in _LOOT_DLL_CACHE:
                    _LOOT_DLL_CACHE.clear()
                    _LOOT_DLL_CACHE[key] = frozenset(map(cf, _LOOT_DLL_RE.findall(rtext(ml))))
                ml_dlls = _LOOT_DLL_CACHE[key]
            except OSError:
                pass
        for name in found:
            path, size, mtime, ino, chg = _f5(name)
            if name not in rows and not ((name.endswith(PLUGIN_EXTS) and nrm(wanted, name)) or (ml_dlls is not None and wraps(name, 'skse/plugins/',
                '.dll') and vnin(name.rsplit('/', 1), -1, ml_dlls))):
                if name.endswith('.bsa') and not_all and (((inner := _once('bsa', path, size, mtime, lambda p_: try_or(lambda: jn(sorted(map(cfn,
                    bsa_inventory(p_)))), None, _E_OVS), ctx, ino, chg)) is not None and nrx(wanted, inner)) or (name not in ini_bsas
                    and nany(_bsa_for((b := name[:-4]), s) for s in active_stems) and (ini_vals or extra_bsas or any(_bsa_for(b, s)
                    for s in inactive_stems)) and not (inner is None and game_data and cf(Path(path).parent.resolve()) == game_data))):
                    continue
                rows[name] = '{}:{}'.format(size, mtime)
        if _c0('bsa'):
            bsa_names = [r[:-4] for r in rows if r.endswith('.bsa')]
            rows['~archive order'] = sha256_json([n for n in active if (s := _st(n)) and any(_bsa_for(b, s) for b in bsa_names)])
        read = [n for n in rows if n not in names and n in found and (ng(rule, 'by_time') or (sub2(found, n, 1) <= HASH_MAX and n.endswith(TEXT)))]
        if (store := m2(ctx, 'modops/tool-inputs/content.json')) not in _SUMS:
            _SUMS[store] = read_json_dict(store)
        known = _SUMS[store]
        norm = lmap(_f5, read)
        fresh = [r for r in norm if _racily_clean(*r[2:]) or (v := glist(known, r[0]))[:3] != list(r[1:4]) or not (lgt(v, 4) and veq(v, 4, r[4]) or (nv(r,
            4) and lge(v, 4)))]
        sums = dict(zip((fp_ := plk(fresh, 0)), _POOL.map(hash_file, fp_)))
        known |= (settled := {p: [sz, mt, ino, sums[p], chg] for p, sz, mt, ino, chg in fresh if not _racily_clean(mt, ino, chg)})
        if settled and not gaf(ctx, 'dry'):
            alive = {row[1] for _, tr_ in trees for row in tr_}
            try:
                arb_p(store, _jdumps({p: v for p, v in known.items() if p in alive}).encode('utf-8', 'surrogatepass'))
            except OSError:
                pass
        rows |= zip(read, (sums.get((p := r[0])) or sub2(known, p, 3) for r in norm))
        for name in read:
            if (is_s := name.startswith('seasons/')) or name in _QT111:
                raw_b = rbytes(sub2(found, name, 0))
                rows[name] = sha256_bytes(b'\n'.join(l for l in raw_b.splitlines() if l.strip() and l[:1] != b';'
                    and nrx(_LOD_SWAP, l)) if is_s else raw_b.removeprefix(b'\xef\xbb\xbf'))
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
                    rows['~{}/{}'.format(key, ncf(p))] = sha256_bytes(_MO2_UI.sub(b'', rbytes(p))) if p.name == 'ModOrganizer.ini' else hash_file(p)
    rows |= code_files(gt(rule, 'code'))
    rows |= {f'~pin {n}': sha256_json(__import__('modops_toolpins').TOOL_PINS[n]) for n in gt(rule, 'pins')}
    rows |= {f'~{n}': sha256_json(_at(read_json_dict(pf(ctx, f)), ks)) for n, (f, *ks) in gd(rule, 'facts').items()}
    if (keys := _c0('catalogue')):
        cat = read_json_dict(c) if (c := ga(ctx, 'catalogue')) else {}
        rows |= {f'~catalogue {k}': sha256_json(cat.get(k)) for k in keys}
    if _DISK_DIRTY:
        _disk_save(ctx)
    return {**rows, '~rule': sha256_json([SCHEMA, rule]), **{f'~fact {k}': sha256_json(v) for k, v in facts.items()}}
digest = sha256_json

def changed(was, now):
    return '{} input(s) changed, first: {}'.format(len(keys), keys[0].lstrip('~')) if (keys := sorted(k for k in {**was, **now}
        if gne(was, k, now.get(k)))) else ''

def damaged(folder, files, *, ctx=None):
    if ndict(files) or not files:
        return 'its receipt lists no files'
    root = Path(folder)
    if (cp := (mo2 / 'modops/tool-inputs/stat-hashes.marshal' if (mo2 := (m2(ctx) if ga(ctx, 'mo2') else root.parent.parent
        if ncf(root.parent) == 'mods' else None)) is not None else None)):
        hash_cache(cp)
    files = {rel: d for rel, d in files.items() if not _rmatch(TABLE['moved_outputs'], cf(rel))}
    stop = _Event()

    def bad(rel):
        return '' if stop.is_set() or not try_or(lambda: hash_file(root.joinpath(*sp_s(str(rel)))) != cf(files[rel]), True,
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
            arb_p(_lists(ctx, tool), jdump({**{k: v for k, v in known.items() if stored in (None, k)}, fp: rows}).encode('utf-8', 'surrogatepass'))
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
        if ga(ctx, '_scan_trees') is not None:
            ctx._scan_trees = None
    if start and ((status := start if why else 'CURRENT') == 'RAN' or gg((g2(ga(ctx, '_go_report') or {}, 'tools', label) or [{}])[-1],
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
                fp = digest((rows := inputs(ctx, tool, trees, **{'lang': getattr(ctx, 'lang', 'zh')} if tool == 'final_scan'
                    else {'generator': catalogue['grass_generator']} if tool == 'grass' and gt_d(catalogue, 'grass_generator') else {})))
                tried, *keys = at.get('failed', [''])
                failed = _at(read_json_dict(prof / tried), keys) if tried else None
                if tool == 'easynpc' and not mods:
                    if g2(read_json_dict(prof / 'modops-autogen.json'), 'easynpc', 'status') == 'DISABLED':
                        continue
                    if gin((en_auto := read_json_dict(prof / 'modops-easynpc-auto.json')), 'status', _QT1002) or (geq(en_auto, 'status', 'FAILED')
                        and BLAMES_INPUTS.search(gs_o(en_auto, 'error'))):
                        failed = en_auto.get('input_fingerprint')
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
    if not (times := [row[3] for _, rs in own_t for row in rs if row[0].endswith('.dds')]):
        return ''
    times += [fmns(rec) for owner, _ in own_t if isf((rec := m2(ctx, 'mods', owner, '.modops-autogen.json')))
        and read_json_or(rec, {}).get('tool_inputs')]
    built = max(times)
    ground = {name: max(row[2], os.stat(row[0]).st_ctime_ns) for name, row in winners(rule, trees).items() if '/' in name}
    return 'terrain LOD of {} is older than {} of {} winning landscape textures, first: {}'.format(time.strftime('%Y-%m-%d',
        time.localtime(built / 1000000000.0)), len(newer), len(ground), newer[0]) if (newer := sorted(n for n,
        at in ground.items() if at > built)) else ''
