import ast
from ast import (Add, Assign, AsyncFunctionDef, Attribute, BinOp, Call, Compare, Constant, FunctionDef,
    Import, ImportFrom, JoinedStr, Name, Tuple, iter_child_nodes as _achild, walk as _awalk)
from time import time as _now
import modops, modops_vfs_engine as v
from modops_shared import use_shared, read_json_or as _read_json
use_shared(globals(), 'audit_c')
from modops import active_plugins_list as _mod_active_plugins_list, ordered_mods as _mod_ordered_mods
from modops_vfs_engine import PEX_MAGIC as _vfs_PEX_MAGIC, _folded as _vfs__folded, _plugin as _vfs__plugin, bsa_paths as _vfs_bsa_paths
_A = qa_table('audit')
CLOSURE_SCHEMA, GATEWAY = gv(_A, 'closure_schema gateway')
NET_CALLS, OPEN, _BASE_OFFICIAL = map(set, gv(_A, 'net_calls open_statuses base_official'))
NET_MODULES, CLEAN_RESULTS, HOLISTIC_BLOCKERS = map(tuple, gv(_A, 'net_modules clean_results holistic_blockers'))
KNOWN_MISSING_PEX = smap(tuple, _A['known_missing_pex'])
_HW_KEYS, _UI_CODES, _RETIRE_CODES, _CHAR_V = (_A[k] for k in _QT100)
_SKIN_PARTS, _FALSY = gv(_A, 'skin_parts falsy')
URL_RE, HEX64, SHELL_RE = map(_rcomp, gv(_A['regex'], 'url hex64 shell'))

def _rx(pat, s):
    return _rsearch(pat, s, _RI)

def _is_str(n):
    return isinstance(n, Constant) and is_text(n.value)

def _child(folder, relative):
    cur = Path(folder)
    for part in sp_s(sl(relative)):
        if nisd(cur) or cur.is_symlink() or (cur := v._child(cur, part)) is None:
            return
    return cur if isf(cur) and nsym(cur) else None

def mod_order(ctx, rows):
    return ordered if isf(pf(ctx, 'modlist.txt')) and (ordered := cf_keep(_mod_ordered_mods(ctx.profile_dir),
        smap(cfn, rows))) else plk(sk(rows, lambda r: g0(r, 'priority')), 'name')

def winning_file(ctx, order, relative, *, include_overwrite=True):
    return ('<overwrite>', ow) if include_overwrite and (ow := _child(m2(ctx, 'overwrite'), relative)) is not None else nx(
        ((n, p) for n in reversed(order) if (p := _child(mp(ctx, n), relative)) is not None))

def load_closure(path):
    ban(gne((data := read_json(path)), 'schema', 'modops.network-closure.v1'), 'network-closure.json: wrong schema')
    return data

def host_status(host, closure):
    return 'STATIC_ALLOWED' if (host := cf(host or '').strip('[]')) in closure['hosts'] or amap(host.endswith,
        closure['nexus_cdn_suffixes']) else 'STATIC_OWNER_PAGE' if host in closure['owner_page_hosts'] else 'STATIC_UNLISTED'

def url_host(text):
    try:
        return urlsplit(text).hostname if URL_RE.match(text) else None
    except ValueError:
        return

def literal(node, consts):
    return node.value if _is_str(node) else consts.get(node.id) if isinstance(node, Name) else literal(node.values[0],
        consts) if isinstance(node, JoinedStr) and node.values else literal(node.left, consts) if isinstance(node, BinOp) and isinstance(node.op, Add) else None

def module_consts(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, Assign):
            t = node.targets[0]
            val = node.value
            out |= {a.id: b.value for a, b in (zip(t.elts, val.elts) if isinstance(t, Tuple) and isinstance(val, Tuple) else ((t, val),))
                if isinstance(a, Name) and _is_str(b)}
    return out

def call_name(node):
    return f.attr if isinstance((f := node.func), Attribute) else ga(f, 'id')

def _reads(node, mods):
    return {n.id for n in _awalk(node) if isinstance(n, Name)} - mods

def guarded(scope, consts, closure, arg, mods=frozenset()):
    names = _reads(arg, mods)
    for node in _awalk(scope):
        if isinstance(node, Call) and call_name(node) == 'startswith' and node.args and isinstance(node.func, Attribute) and _reads(node.func.value,
            mods) & names and host_status(url_host(literal(node.args[0], consts) or ''), closure) == 'STATIC_ALLOWED':
            return True
        if isinstance(node, Compare):
            sides = [node.left, *node.comparators]
            if any(_reads(s, mods) & names for s in sides) and any(isinstance(x, Constant) and x.value in closure['hosts'] for s in sides
                for x in getattr(s, 'elts', (s,))):
                return True
    return False

def net_imports(rel, tree):
    nm = set(NET_MODULES)
    return [mk('file line module status', rel, n.lineno, m, 'NET_SHELL_OUTSIDE_GATEWAY' if _is_str(n) else 'NET_IMPORT_OUTSIDE_GATEWAY')
        for n in _awalk(tree) for m in (['shell'] if _is_str(n) and SHELL_RE.search(n.value) else sorted(set(names(n.names)
        if isinstance(n, Import) else ['{}.{}'.format(n.module, a.name) for a in n.names] + [n.module or '']
        if isinstance(n, ImportFrom) and not n.level else ()) & nm))]

def scan_source(rel, text, closure):
    gateway = pstem(rel) in (GATEWAY, GATEWAY + '_slice')
    consts = module_consts((tree := ast.parse(text, filename=rel)))
    nodes = list(_awalk(tree))
    mods = {(a.asname or a.name).split('.')[0] for n in nodes if isinstance(n, (Import, ImportFrom)) for a in n.names}
    parents = {c: n for n in nodes for c in _achild(n)}
    req_names = {t.id for n in nodes if isinstance(n, Assign) and isinstance(n.value, Call)
        and call_name(n.value) == 'Request' for t in n.targets if isinstance(t, Name)}
    sites = []
    literals = []
    for node in nodes:
        if _is_str(node):
            for url in URL_RE.findall(node.value):
                if (host := url_host(url)):
                    ap_d(literals, 'file line host status', rel, node.lineno, host,
                        'OWNER_PAGE_LINK' if (st := host_status(host, closure)) == 'STATIC_OWNER_PAGE' else st)
        if not gateway and isinstance(node, Call) and (name := call_name(node)) in NET_CALLS and node.args:
            arg = node.args[0]
            if not (name == 'urlopen' and (isinstance(arg, Call) and call_name(arg) == 'Request' or (isinstance(arg, Name) and arg.id in req_names))):
                text_arg = literal(arg, consts)
                host = text_arg if name.endswith('Connection') else url_host(text_arg or '')
                scope = node
                while scope in parents and nis(scope, (FunctionDef, AsyncFunctionDef)):
                    scope = parents[scope]
                ap_d(sites, 'file line call host status', rel, node.lineno, name, host,
                    host_status(host, closure) if host else 'GUARDED' if guarded(scope, consts, closure, arg, mods) else 'DYNAMIC_UNGUARDED')
    return (sites, literals, [] if gateway else net_imports(rel, tree))

def audit_pins(rel, data):
    rows = []

    def walk(obj, path, key, pending=False):
        if is_dict(obj):
            for k, val in obj.items():
                walk(val, '{}/{}'.format(path, k), k, geq(obj, 'pin_status', 'OWNER_PIN_REQUIRED'))
        elif is_list(obj):
            for i, val in enumerate(obj):
                walk(val, '{}/{}'.format(path, i), key, pending)
        elif cf(key).replace('-', '_').endswith('sha256'):
            ap_d(rows, 'file pointer status', rel, path, 'VALID' if HEX64.fullmatch((val := text_of(obj))) else 'PENDING_OWNER_PIN'
                if 'OWNER_PIN_REQUIRED' in val or (pending and not val) else 'MISSING_PIN' if obj is None else 'INVALID_PIN')
    walk(data, '', '')
    return rows

def remediate(row, closure):
    if (note := ((plan := gmap(closure, 'remediation')).get('{}#{}'.format(row['file'], nx(filter(None, gg(row, 'pointer call module host')))))
        or (None if veq(row, 'status', 'DYNAMIC_UNGUARDED') else plan.get(row['status'])))):
        row['remediation'] = note
    return bool(note)

def verify(tools_dir, config_dir, closure=None):
    tools_dir = Path(tools_dir)
    config_dir = Path(config_dir)
    closure = closure or load_closure(config_dir / 'network-closure.json')
    chk((pys := sorted(tools_dir.rglob('*.py'))) and (jss := sorted(config_dir.rglob('*.json'))),
        'nothing to scan in {} / {}'.format(tools_dir, config_dir), FileNotFoundError)
    sites = []
    literals = []
    imports = []
    for py in pys:
        for dst, part in zip((sites, literals, imports), scan_source(relp(py, tools_dir.parent), rtext_s(py), closure)):
            dst += part
    pins = [r for js in jss if js != config_dir / 'network-closure.json' for r in audit_pins(relp(js, config_dir.parent), read_json(js))]
    return mk('schema verdict counts hosts_seen call_sites open_literals open_pins net_imports undocumented_open unresolved_hosts', CLOSURE_SCHEMA,
        'OPEN' if OPEN & set((counts := Counter(plki(sites + literals + pins + imports, 'status')))) else 'CLOSED', sdict(counts),
        suniq(filter(None, plki(sites + literals, 'host'))), sites, (open_lits := by_vin(literals, 'status', OPEN)),
        (open_pins := by_vne(pins, 'status', 'VALID')), imports, sum(not remediate(r, closure) for r in by_vin(sites + imports, 'status', OPEN)
        + open_lits + open_pins), closure['unresolved_hosts'])

def _safe(fn, err=None):
    try:
        return fn()
    except Exception as exc:
        return {'status': 'ERROR', 'error': _err(exc)} if err is None else err

def _past(val):
    try:
        return t if 0 < (t := (val if is_num(val) else _dt_cls.fromisoformat(val or '').timestamp())) <= _now() else None
    except _E_OVT:
        return

def _last_clean_run(ctx):
    out = []
    for name, key, ok in (('verify', 'result', CLEAN_RESULTS), _QN101):
        if (t := _past((doc := read_json_dict((f := pf(ctx, 'modops-%s.json' % name)))).get('last_clean_verify'))):
            out.append(t)
        if gin(doc, key, ok):
            try:
                out.append(fmtime(f))
            except OSError:
                pass
    return max(out, default=None)

def _vfs_roots(ctx):
    return [(m, r) for m, r in (([('<game Data>', gm(ctx, 'Data'))] if ga(ctx, 'game') else []) + [(m, mp(ctx,
        m)) for m in _mod_ordered_mods(ctx.profile_dir)] + [('<overwrite>', m2(ctx, 'overwrite'))]) if isd(r) and nsym(r)]

def _latest_crash(ctx):
    import modops_loggates as lg
    from modops_autodebug import SYSTEM_DLLS
    from modops_stability import latest_crash
    dx = lg.diagnose_crash_log((log := og(latest_crash(ctx), 'log')), since=_last_clean_run(ctx))
    if (geq(dx, 'status', 'DIAGNOSED') and ng(dx, 'stale') and geq(dx, 'faulting', 'skse_plugin')
        and (name := cfk(gs_o(dx, 'module').replace('/', '\\').rsplit('\\', 1), -1)) not in SYSTEM_DLLS and enabled_mods(ctx.profile_dir)
        and name in (cf(rtext(Path(log))).partition('skse plugins')[2] or name)
        and name not in _vfs__folded(map(ag('name'), (*(p for _, r in _vfs_roots(ctx) for p in (r / 'SKSE/Plugins').rglob('*.dll')),
        *pglob(ctx.game, '*.dll'))))):
        dx['status'] = 'RESOLVED_BY_CHANGE'
    return dx

def choices(ctx):
    import modops_hardware as hw, modops_size, modops_stability as st
    pc = st._try(st._tune_hardware, {})
    return {'language': ga(ctx, 'lang'), 'size': st._try(lambda: modops_size.selected_size(ctx, read_json(ctx.catalogue))),
        **{'hardware ' + k: pc.get(k) for k in _HW_KEYS}, 'hardware ram': st._try(lambda: round(hw.memory_status().total_phys / hw.GIB))}

def arrived(ctx, since):
    size = og(_read_json(pf(ctx, 'modops-size.json')), 'size')
    mods = mp(ctx)
    rows = [e for e in read_json(ctx.catalogue)['entries'] if geq(e, 'kind', 'nexus') and gt1(e, 'enabled') and not (is_int(size) and gt_i(e, 'tier')
        and vgt(e, 'tier', size))]
    waiting = gmap(read_json_dict(pf(ctx, 'modops-saves.json')), 'waiting')
    missing = [e for e in rows if nisd(mods / e['name']) and vnin(e, 'name', waiting)]
    new = []
    now = _now()
    growing = False
    for path in (p_ent(e) for folder in modops._watch_folders(ctx) for e in os.scandir(folder) if isf(e) and fmtime(e) > since):
        if cf_end(path.name, (*modops.PARTIAL_SUFFIXES, '.aria2')):
            growing |= fmtime(path) > now - 600
        elif modops._archive_ext(path) and (missing if not path.suffix else any(vs(e, 'modid') in _QR102.findall(path.stem)
            and gs_s(read_json_dict(Path(mods, e['name'], '.modops-install.json')), 'fileid') != gs_s(e, 'fileid') for e in rows)):
            new.append(path)
    return (sorted(names(new)), missing, growing or any(fmtime(p) > now - 60 for p in new))

def files_changed(ctx):
    import modops_fastpath as fastpath
    rows = [fmns(seal) if isf((seal := pf(ctx, fastpath.RECEIPT))) else 0]
    for mod in enabled_mods(ctx.profile_dir):
        with os.scandir(mp(ctx, mod)) as found:
            rows.append([mod, sorted([e.name, isf(e) and (fsz(e), fmns(e))] for e in found if e.name != 'meta.ini')])
    memo = read_json_dict((memo_path := pf(ctx, 'modops-ready-files.json')))
    if gne(memo, 'top', (top := sha256_bytes(_jdumps(rows).encode()))) or not 0 <= _now() - memo['at'] < 86400:
        modops.write_json(memo_path, (memo := {'top': top, 'at': _now(), 'why': fastpath.untested(ctx).rpartition('first: ')[2]}))
    return memo['why']

def receipt_state_hash(mo2_root, profile):
    prof = Path(mo2_root, 'profiles', profile)
    try:
        (prof / 'plugins.txt').stat()
        (prof / 'modlist.txt').stat()
        return sha256_bytes(_jdumps([cf_excl(_mod_active_plugins_list(prof), _vfs__folded(modops.implicit_game_plugins(SimpleNamespace(
            game=(game := _QR103.search(rtext_s(ini) if isf((ini := Path(mo2_root, 'ModOrganizer.ini'))) else '')) and vp(game, 1))))),
            enabled_mods(prof)]).encode())
    except _E_OV:
        return ''

def run_doctor(ctx):
    import modops_ready
    qa = _safe(lambda: holistic_qa(ctx))
    return mk('schema profile ready_to_play done holistic_qa live_counterexamples', 'modops.doctor.v2', ctx.profile,
        {**(play := modops_ready.gate(ctx)), 'ready': not (blockers := (play['blockers'] + keep(HOLISTIC_BLOCKERS,
        {w for d in gmap(qa, 'dimensions').values() for w in gseq(d, 'warnings')}))), 'blockers': blockers},
        pick_g(read_json_dict(pf(ctx, 'modops-done.json')), _QT104), qa, _safe(lambda: v.live_counterexamples(ctx)))

def quest_script_audit(ctx):
    from modops_autodebug import vmad_script_names
    from modops_sort import script_conflicts
    loose = {}
    bsa = set()
    where = {}
    win = {}
    bad = (*v._READ_Z, KeyError)
    for q in (q for _, r in _vfs_roots(ctx) for q in r.iterdir()):
        if (low := ncf(q)) == 'scripts' and isd(q):
            loose |= {stemcf(p): p for p in q.iterdir() if extcf(p) == '.pex'}
        elif low.endswith(v.PLUGIN_EXTS) and isf(q):
            where[low] = q
        elif low.endswith('.bsa'):
            bsa |= {n[8:-4] for n in _vfs_bsa_paths(q) if wraps(n, 'scripts/', '.pex')}
    for name in _mod_active_plugins_list(ctx.profile_dir):
        try:
            with _vfs__plugin(where[cf(name)]) as (f, size, h):
                win |= {v.resolve_formid(fid, h['masters'], name): (name, fid, flags, v._record_body(f, pos, end, flags))
                    for pos, _k, flags, fid, end, _d in v.iter_records(f, size, h['start'], top={b'QUST'})}
        except bad:
            pass
    scripts = {}
    known = []
    missing = []
    corrupt = []
    for (origin, _o), rec in win.items():
        if (body := rec[3]) is not None:
            try:
                for n in (cf(n) for _, vm in v.iter_subrecords(body, wanted={b'VMAD'}) for n in vmad_script_names(vm)):
                    add_s(scripts, n, origin)
            except bad:
                pass
    for n in sorted(scripts):
        if n not in loose and n not in bsa:
            (known if {(p, n) for p in scripts[n]} <= KNOWN_MISSING_PEX else missing).append(n)
        try:
            with loose[n].open('rb') as f:
                if f.read(4) not in (_vfs_PEX_MAGIC, _vfs_PEX_MAGIC[::-1]):
                    corrupt.append(n)
        except (OSError, KeyError):
            pass
    older = ['{}: {} beats {} ({})'.format(r['script'], r['winner'], r['expected'], r['rule']) for r in script_conflicts(mp(ctx),
        _mod_ordered_mods(ctx.profile_dir)) if vne(r, 'winner', r['expected'])]
    return mk('status quests_checked scripts_checked deleted_quests missing_pex known_missing corrupt_pex older_scripts',
        'FAIL' if (deleted := ['{}:{:08X}'.format(n, i) for n, i, fl, _ in win.values() if fl & 32]) or corrupt else 'WARN'
        if older or missing else 'INFO' if known else 'PASS',
        len(win), len(scripts), deleted, missing, known, corrupt, older)

def vfs_pbr_clobbers(ctx, order=None):
    seen = {}
    for m in (m for m in order or _mod_ordered_mods(ctx.profile_dir) if not _rx('output|^modops - ', m)):
        pbr = isd((root := mp(ctx, m))) and (_rx('\\b(?:true\\s*pbr|pbr(?:ed)?)\\b', m) or any(ncf(q) == 'pbrnifpatcher'
            and isd(q) for q in root.iterdir()))
        seen |= {rel: None if pbr else m for f in (root / 'textures').rglob('*.dds')
            if nsw((rel := cf(relp(f, root))), _QT105) and (pbr or rel in seen)}
    return {'clobbered_files': (by := Counter(filter(None, seen.values()))).total(), 'top_clobberers': plk(by.most_common(5), 0)}

def holistic_qa(ctx):
    import modops_sort as so, modops_stability as st_mod
    prof = pf(ctx)
    order = v.ordered_mods(ctx.profile_dir)

    def st(bad, warn=False, known=True, info=False, w=None, **kw):
        return {'status': 'FAIL' if bad else 'WARN' if warn else 'INFO' if info else 'PASS' if known else 'UNKNOWN',
            **({'warnings': w} if w else {}), **kw}

    def win(rel):
        return winning_file(ctx, order, rel)

    def rj(name):
        return read_json_dict(prof / ('modops-%s.json' % name))
    off = _safe(lambda: so.vfs_ui_map_guard(ctx.mo2, order[::-1])[1], {})

    def hit(*codes):
        return sorted(m for m, c in off.items() if c in codes)

    def mod(pat):
        return nx(mp(ctx, m) for m in order if _rx(pat, m))

    def pick_on(ks, *vs):
        return [k for k, on in zip(ks.split(), vs) if on]
    dr, c1, tex, vg = map(rj, _QT106)
    ds = dr.get('status')
    gfx = []
    if (trp := mod('\\btheo.?s render pipeline\\b')):
        ini, usr = (w[1] if (w := win(f'skse/plugins/theosrenderpipeline{x}ini')) else None for x in _QT107)
        low, usr = (so._read_low(f) if f else '' for f in (ini or nx(trp.rglob('TheosRenderPipeline.ini')), usr))
        gfx = pick_on('TRP_DLL TRP_INI_NEURAL TRP_DOUBLE_SHARPENING TRP_LANG_ZH_TW', nany(trp.rglob('*.dll')),
            'neuralrenderingenabled' not in low, _QR108.search(usr if _QR9015.search(usr) else low),
            getattr(ctx, 'lang', 'zh') != 'en' and nany(trp.rglob('zh-TW.ini')))
    act = _vfs__folded(_safe(lambda: _mod_active_plugins_list(prof), ()))
    cs = _read_json(w[1]) if (w := win('skse/plugins/communityshaders/settingsuser.json')) else None
    if is_dict(cs) and _QR109.match(gs_s(cs, 'Version')):
        hdr = g2(rj('hardware-report'), 'display', 'hdr_active')
        gfx += pick_on('CS_HDR_DISABLED_ON_HDR_DISPLAY CS_HDR_ENABLED_ON_SDR_DISPLAY LUX_HDR_ON_SDR_DISPLAY CS_PHYSICAL_SKY_WEATHER_CONFLICT',
            not (en := g2(cs, 'HDR Display', 'enableHDR') is True) and hdr is True, hdr is False and en, hdr is False and 'lux - hdr.esp' in act, any(_rx(
            '^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\\.esp)',
            p) for p in act) and g2(cs, 'Disable at Boot', 'PhysicalSky') is not True)
    wq = rj('world') or rj('worldqa')
    vf = nx((x for d in (gmap(wq, 'evidence'), wq) for x in (g2(d, 'frame_metrics', 'visual_fidelity'), *(g2(s, 'image',
        'visual_fidelity') for s in reversed(gseq(d, 'screenshots')) if is_dict(s))) if is_dict(x)), {})
    gfx = uniq([*gfx, *(f for k in _QT110 for f in gseq(vf, k) if is_text(f)),
        *keep(gseq(gad(gad(wq, 'advisor'), 'summary'), 'warnings'), _CHAR_V)])
    hair = hit('ORPHAN_HAIR_PATCH')
    ca = 'meshes/actors/character/character assets/'
    roots = _vfs_roots(ctx)
    skel = {n: any(win(r) is not None or any(r in _vfs_bsa_paths(q) for _, rt in roots for q in rt.glob('*.bsa')) for r in ('{}{}.nif'.format(ca, n),
        *((ca[:-1] + ' female/skeleton_female.nif',) if n == 'skeleton_female' else ()))) for n in _QT111}
    aw = pick_on('OAR_PRELOADING_ENABLED SMP_PHYSICS_DLL_MISSING FSMP_WIND_EXPLOSION',
        cfin(gor(st_mod._tune_values(st_mod._tune_text(w[1])[0]) if (w := win('skse/plugins/openanimationreplacer.ini')) else {},
        _QT112, [''])[-1].strip('"'), _FALSY), not (fsmp_dll := win('skse/plugins/hdtsmp64.dll'))
        and mod('\\b(?:vanilla hair remake smp|hdt[\\s-]?smp|fsmp)\\b'),
        mod('\\bvanilla hair remake\\b') and fsmp_dll and _safe(lambda: gis((wd := gmap(read_json_dict(win(
        'skse/plugins/hdtskinnedmeshconfigs/configs.json')[1]), 'wind')), 'enabled') and gf0(wd, 'windStrength') > 0.1, False) and _safe(
        lambda: not (mass := lmap(float, _QR114.findall(_QR113.sub('', j0(map(rtext, {(d, ncf(x)): x for d in {relp(x.parent, r) for m, r in roots
        if 'vanilla hair remake' in cf(m) for x in r.rglob('*.xml')} for _, r in roots for x in (r / d).glob('*.xml')}.values()))))))
        or any(0 < n <= 0.2 for n in mass), True))

    def skin_bad(g):
        try:
            h, b, *sk_ = (win('textures/actors/character/{}/{}{}.dds'.format(g, g, p)) for p in _SKIN_PARTS)
            return h and b and _QR115.sub('', cf(h[0])) != _QR115.sub('', cf(b[0])) or (any(s and fsz(s[1]) <= 256 for s in sk_) and any(x
                and not _rx('bnp', x[0]) for x in (h, b)))
        except Exception:
            return False
    ft, fh = (win(ca + 'femalehead.' + x) for x in _QT116)
    want = act - _BASE_OFFICIAL
    pmap = {k: p_ent(e) for _, r in (roots if want else ()) for e in _safe(lambda: list(os.scandir(r)), ()) if (k := ncf(e)) in want and isf_ns(e)}

    def npc7(p):
        try:
            if (fp := pmap.get(p)) is None:
                return False
            with _vfs__plugin(fp) as (f, n, h):
                m = h['masters']
                return any(k == b'NPC_' and i & 16777215 == 7 and lgt(m, i >> 24) and cfeq(m[i >> 24], 'skyrim.esm') for _p, k, _f, i, _e,
                    _d in v.iter_records(f, n, h['start'], top={b'NPC_'}))
        except Exception:
            return False
    return {'dimensions': mk('mods conflicts graphics patches animations textures characters quests audio_ui',
        st(False, retired_duplicates=hit(*_RETIRE_CODES)),
        st(ds == 'FAIL', not (vanilla := ds == 'WARN' and (udr := g2(dr, 'udr', 'by_plugin')) is not None
        and _vfs__folded(udr) <= _vfs__folded([*v._implicit(ctx), 'ccBGSSSE001-Fish.esm'])) and ds not in _QT119, dr, vanilla),
        st(geq(c1, 'status', 'FAIL'), gfx, c1 or trp or gfx, missing=gfx, **({'visual_fidelity': vf} if vf else {})),
        st(geq(vg, 'status', 'FAIL') or gfl(vg, 'ok'), gor(vg, 'offenders', (pw := pick_on('RFR_LEGACY_BOS_TARGET KNOWN_CTD_DLL_WHEREABOUTS',
        win('skse/plugins/po3_baseobjectswapper.dll') and _safe(lambda: any(is_dict(t) and _QR118.match(gs_s(t, 'target'))
        for _, r in roots for d in r.iterdir() if isd(d) and ncf(d) == 'runtimefileresolver' for j in d.glob('*.json') for d_ in (_read_json(j),)
        for t in (d_ if is_list(d_) else [d_] if d_ else ())), False), win('skse/plugins/whereabouts.dll')))) or geq(vg, 'status', 'WARN'), vg or pw, w=pw),
        st(False, (leaks := hit('FEMALE_ANIM_SHARED_LEAK')) or aw or ((pandora := mod('^pandora output$')) and nany(pandora.rglob('*.hkx'))),
        leaks=leaks, w=aw),
        st(geq(tex, 'purple_gate', 'FAIL'), (n := (pbr := _safe(lambda: vfs_pbr_clobbers(ctx, order),
        {'clobbered_files': 0, 'top_clobberers': []}))['clobbered_files']), n or gin(tex, 'purple_gate', _QT120), pbr_clobbered=n,
        pbr_clobberers=pbr['top_clobberers']),
        st((kn := order or ga(ctx, 'game')) and nv(skel, 'skeleton'), (cw := pick_on('SKIN_HEAD_BODY_MISMATCH ORPHAN_HPH_ASSET PLAYER_NPC_OVERRIDE',
        amap(skin_bad, _QT117), _safe(lambda: ft and ((v._u32(b, 8) > 2000 if leq((b := rbytes(ft[1])[:12]), 12) and b.startswith(b'FRTRI003')
        else fsz(ft[1]) > 200000) or _rx('\\b(?:for\\s+hph|with\\s+high\\s+poly\\s+head)\\b', ft[0])) and 'high poly head.esm' not in act
        and not (fh and fsz(fh[1]) > 200000), False), amap(npc7, sorted(want))) + keep(gfx, _CHAR_V)) or (kn and nv(skel, 'skeleton_female')) or hair,
        kn or any(skel.values()), orphan_hair_patches=hair, high_poly_hair=bool(mod('\\b(?:vanilla hair remake|high poly vanilla hair)\\b')
        or win(ca + 'hair/male/hairmaleimperial1.nif')), **skel, w=cw),
        _safe(lambda: quest_script_audit(ctx)),
        st(hit('CORRUPT_SWF'), (ui := hit(*_UI_CODES)), mods=ui))}

def static_findings(ctx):
    return _findings(_safe(lambda: holistic_qa(ctx)), _safe(lambda: v.live_counterexamples(ctx)))

def _findings(qa, live):
    return ['{} {}: {}'.format(k, d.get('status'), jc(map(str, gor2(d, 'warnings', 'missing') or ())) or 'see --json')
        for k, d in gmap(qa, 'dimensions').items() if gin(d, 'status', _QT121)] + (
        ['{} {}'.format(r['id'], r['problem']) for r in live] if is_list(live) else [f"static checks: {live.get('error')}"])

def doctor_lines(rep):
    from modops_ready import gate_lines
    play = rep['ready_to_play']
    return [f'[doctor] {line}' for line in ('ready to play: ' + ('YES' if play['ready'] else f"NO {play['blockers']}"),
        *gate_lines(play), *(sub2(rep, 'done', 'summary_zh') or '').splitlines(), *_findings(rep['holistic_qa'], rep['live_counterexamples']))]
