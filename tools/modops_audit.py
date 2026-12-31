import ast
from ast import (Add, Assign, AsyncFunctionDef, Attribute, BinOp, Call, Compare, Constant, FunctionDef,
    Import, ImportFrom, JoinedStr, Name, Tuple, iter_child_nodes as _achild, walk as _awalk)
from time import time as _now
import modops, modops_vfs_engine as v
from modops_shared import use_shared, read_json_or as _read_json
use_shared(globals(), 'audit_c')
from modops import active_plugins_list as _mod_active_plugins_list, ordered_mods as _mod_ordered_mods
from modops_vfs_engine import PEX_MAGIC as _vfs_PEX_MAGIC, _folded as _vfs__folded, _plugin as _vfs__plugin, bsa_paths as _vfs_bsa_paths
_A = _X4663()
CLOSURE_SCHEMA, GATEWAY = _X2640(_A)
NET_CALLS, OPEN, _BASE_OFFICIAL = map(set, _X2641(_A))
NET_MODULES, CLEAN_RESULTS, HOLISTIC_BLOCKERS = map(tuple, _X2642(_A))
KNOWN_MISSING_PEX = smap(tuple, _A['known_missing_pex'])
_HW_KEYS, _UI_CODES, _RETIRE_CODES, _CHAR_V = (_A[k] for k in _QT100)
_SKIN_PARTS, _FALSY = _X2643(_A)
URL_RE, HEX64, SHELL_RE = map(_rcomp, _X2644(_A['regex']))

def _rx(pat, s):
    return _rsearch(pat, s, _RI)

def _is_str(n):
    return isinstance(n, Constant) and is_text(n.value)

def _child(folder, relative):
    cur = Path(folder)
    for part in _X931(relative):
        if nisd(cur) or cur.is_symlink() or (cur := v._child(cur, part)) is None:
            return
    return cur if isf(cur) and nsym(cur) else None

def mod_order(ctx, rows):
    return ordered if _X4095(ctx) and (ordered := cf_keep(_mod_ordered_mods(ctx.profile_dir),
        smap(cfn, rows))) else _X93(sk(rows, _X4257))

def winning_file(ctx, order, relative, *, include_overwrite=True):
    return ('<overwrite>', ow) if include_overwrite and (ow := _child(_X2091(ctx), relative)) is not None else nx(
        ((n, p) for n in reversed(order) if (p := _child(mp(ctx, n), relative)) is not None))

def load_closure(path):
    _X2645(_X4258((data := read_json(path))))
    return data

def host_status(host, closure):
    return 'STATIC_ALLOWED' if (host := _X4259(host or '')) in closure['hosts'] or amap(host.endswith,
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
    return f.attr if isinstance((f := node.func), Attribute) else _X2647(f)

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
                for x in _X2648(s, (s,))):
                return True
    return False

def net_imports(rel, tree):
    nm = set(NET_MODULES)
    return [mk('file line module status', rel, n.lineno, m, 'NET_SHELL_OUTSIDE_GATEWAY' if _is_str(n) else 'NET_IMPORT_OUTSIDE_GATEWAY')
        for n in _awalk(tree) for m in (['shell'] if _is_str(n) and SHELL_RE.search(n.value) else sorted(set(names(n.names)
        if isinstance(n, Import) else ['{}.{}'.format(n.module, a.name) for a in n.names] + [n.module or '']
        if isinstance(n, ImportFrom) and _X4784(n) else ()) & nm))]

def scan_source(rel, text, closure):
    gateway = pstem(rel) in (GATEWAY, GATEWAY + '_slice')
    consts = module_consts((tree := ast.parse(text, filename=rel)))
    nodes = list(_awalk(tree))
    mods = {_X27(a.asname or a.name)[0] for n in nodes if isinstance(n, (Import, ImportFrom)) for a in n.names}
    parents = {c: n for n in nodes for c in _achild(n)}
    req_names = {t.id for n in nodes if isinstance(n, Assign) and isinstance(n.value, Call)
        and call_name(n.value) == 'Request' for t in n.targets if isinstance(t, Name)}
    sites = []
    literals = []
    for node in nodes:
        if _is_str(node):
            for url in URL_RE.findall(node.value):
                if (host := url_host(url)):
                    _X2649(literals, rel, node.lineno, host,
                        'OWNER_PAGE_LINK' if (st := host_status(host, closure)) == 'STATIC_OWNER_PAGE' else st)
        if not gateway and isinstance(node, Call) and (name := call_name(node)) in NET_CALLS and node.args:
            arg = node.args[0]
            if not (name == 'urlopen' and (isinstance(arg, Call) and call_name(arg) == 'Request' or (isinstance(arg, Name) and arg.id in req_names))):
                text_arg = literal(arg, consts)
                host = text_arg if _X2650(name) else url_host(text_arg or '')
                scope = node
                while scope in parents and nis(scope, (FunctionDef, AsyncFunctionDef)):
                    scope = parents[scope]
                _X2651(sites, rel, node.lineno, name, host,
                    host_status(host, closure) if host else 'GUARDED' if guarded(scope, consts, closure, arg, mods) else 'DYNAMIC_UNGUARDED')
    return (sites, literals, [] if gateway else net_imports(rel, tree))

def audit_pins(rel, data):
    rows = []

    def walk(obj, path, key, pending=False):
        if is_dict(obj):
            for k, val in obj.items():
                walk(val, '{}/{}'.format(path, k), k, _X2652(obj))
        elif is_list(obj):
            for i, val in enumerate(obj):
                walk(val, '{}/{}'.format(path, i), key, pending)
        elif _X4496(key):
            _X2654(rows, rel, path, 'VALID' if HEX64.fullmatch((val := text_of(obj))) else 'PENDING_OWNER_PIN'
                if 'OWNER_PIN_REQUIRED' in val or (pending and not val) else 'MISSING_PIN' if obj is None else 'INVALID_PIN')
    walk(data, '', '')
    return rows

def remediate(row, closure):
    if (note := ((plan := _X2655(closure)).get('{}#{}'.format(row['file'], nx(filter(None, _X2656(row)))))
        or (None if _X2657(row) else plan.get(row['status'])))):
        row['remediation'] = note
    return bool(note)

def verify(tools_dir, config_dir, closure=None):
    tools_dir = Path(tools_dir)
    config_dir = Path(config_dir)
    closure = closure or load_closure(config_dir / 'network-closure.json')
    chk((pys := _X2658(tools_dir)) and (jss := _X2659(config_dir)),
        'nothing to scan in {} / {}'.format(tools_dir, config_dir), FileNotFoundError)
    sites = []
    literals = []
    imports = []
    for py in pys:
        for dst, part in zip((sites, literals, imports), scan_source(relp(py, tools_dir.parent), rtext_s(py), closure)):
            dst += part
    pins = [r for js in jss if js != config_dir / 'network-closure.json' for r in audit_pins(relp(js, config_dir.parent), read_json(js))]
    return mk('schema verdict counts hosts_seen call_sites open_literals open_pins net_imports undocumented_open unresolved_hosts', CLOSURE_SCHEMA,
        'OPEN' if OPEN & set((counts := Counter(_X2660(sites + literals + pins + imports)))) else 'CLOSED', sdict(counts),
        suniq(filter(None, _X2661(sites + literals))), sites, (open_lits := _X2662(literals, OPEN)),
        (open_pins := _X2663(pins)), imports, sum(not remediate(r, closure) for r in _X2662(sites + imports, OPEN)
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
        if (t := _past(_X345((doc := read_json_dict((f := pf(ctx, 'modops-%s.json' % name))))))):
            out.append(t)
        if gin(doc, key, ok):
            try:
                out.append(fmtime(f))
            except OSError:
                pass
    return _X2184(out)

def _vfs_roots(ctx):
    return [(m, r) for m, r in (([('<game Data>', _X1464(ctx))] if _X48(ctx) else []) + [(m, mp(ctx,
        m)) for m in _mod_ordered_mods(ctx.profile_dir)] + [('<overwrite>', _X2091(ctx))]) if isd(r) and nsym(r)]

def _latest_crash(ctx):
    import modops_loggates as lg
    from modops_autodebug import SYSTEM_DLLS
    from modops_stability import latest_crash
    dx = lg.diagnose_crash_log((log := _X1700(latest_crash(ctx))), since=_last_clean_run(ctx))
    if (_X1696(dx) and _X348(dx) and _X2664(dx)
        and (name := cfk(_X4467(_X4497(dx)), -1)) not in SYSTEM_DLLS and enabled_mods(ctx.profile_dir)
        and name in (_X4498(log)[2] or name)
        and name not in _vfs__folded(map(_X1180(), (*(p for _, r in _vfs_roots(ctx) for p in _X104(r / 'SKSE/Plugins')),
        *_X2667(ctx.game))))):
        dx['status'] = 'RESOLVED_BY_CHANGE'
    return dx

def choices(ctx):
    import modops_hardware as hw, modops_size, modops_stability as st
    pc = st._try(st._tune_hardware, {})
    return {'language': _X2668(ctx), 'size': st._try(lambda: modops_size.selected_size(ctx, read_json(ctx.catalogue))),
        **{'hardware ' + k: pc.get(k) for k in _HW_KEYS}, 'hardware ram': st._try(lambda: round(hw.memory_status().total_phys / hw.GIB))}

def arrived(ctx, since):
    size = _X2669(_read_json(_X1801(ctx)))
    mods = mp(ctx)
    rows = [e for e in read_json(ctx.catalogue)['entries'] if _X121(e) and _X46(e) and not (is_int(size) and _X2670(e)
        and _X2671(e, size))]
    waiting = _X2672(read_json_dict(_X4261(ctx)))
    missing = [e for e in rows if nisd(mods / e['name']) and _X373(e, waiting)]
    new = []
    now = _now()
    growing = False
    for path in (p_ent(e) for folder in modops._watch_folders(ctx) for e in _X1105(folder) if isf(e) and fmtime(e) > since):
        if cf_end(path.name, (*modops.PARTIAL_SUFFIXES, '.aria2')):
            growing |= fmtime(path) > now - 600
        elif modops._archive_ext(path) and (missing if _X4785(path) else any(_X2673(e) in _QR102.findall(path.stem)
            and _X116(read_json_dict(_X1904(mods, e['name']))) != _X116(e) for e in rows)):
            new.append(path)
    return (_X2674(new), missing, growing or any(fmtime(p) > now - 60 for p in new))

def files_changed(ctx):
    import modops_fastpath as fastpath
    rows = [fmns(seal) if isf((seal := pf(ctx, fastpath.RECEIPT))) else 0]
    for mod in enabled_mods(ctx.profile_dir):
        with _X1105(mp(ctx, mod)) as found:
            rows.append([mod, sorted([e.name, isf(e) and (fsz(e), fmns(e))] for e in found if e.name != 'meta.ini')])
    memo = read_json_dict((memo_path := _X2675(ctx)))
    if _X2676(memo, (top := _X4610(_jdumps(rows)))) or not 0 <= _now() - memo['at'] < 86400:
        modops.write_json(memo_path, (memo := {'top': top, 'at': _now(), 'why': _X2677(fastpath.untested(ctx))[2]}))
    return memo['why']

def receipt_state_hash(mo2_root, profile):
    prof = _X555(mo2_root, profile)
    try:
        (prof / 'plugins.txt').stat()
        (prof / 'modlist.txt').stat()
        return _X4610(_jdumps([cf_excl(_mod_active_plugins_list(prof), _vfs__folded(modops.implicit_game_plugins(SimpleNamespace(
            game=(game := _QR103.search(rtext_s(ini) if isf((ini := _X540(mo2_root))) else '')) and _X2678(game))))),
            enabled_mods(prof)]))
    except _E_OV:
        return ''

def run_doctor(ctx):
    import modops_ready
    qa = _safe(lambda: holistic_qa(ctx))
    return _X2679('schema profile ready_to_play done holistic_qa live_counterexamples', ctx.profile,
        {**(play := modops_ready.gate(ctx)), 'ready': not (blockers := (play['blockers'] + keep(HOLISTIC_BLOCKERS,
        {w for d in _X2711(qa).values() for w in _X2693(d)}))), 'blockers': blockers},
        pick_g(read_json_dict(_X4135(ctx)), _QT104), qa, _safe(lambda: v.live_counterexamples(ctx)))

def quest_script_audit(ctx):
    from modops_sort import script_conflicts
    loose = {}
    bsa = set()
    where = {}
    win = {}
    bad = (*v._READ_Z, KeyError)
    for q in (q for _, r in _vfs_roots(ctx) for q in r.iterdir()):
        if (low := ncf(q)) == 'scripts' and isd(q):
            loose |= {stemcf(p): p for p in q.iterdir() if _X2680(p)}
        elif low.endswith(v.PLUGIN_EXTS) and isf(q):
            where[low] = q
        elif _X698(low):
            bsa |= {n[8:-4] for n in _vfs_bsa_paths(q) if _X2681(n)}
    active = _mod_active_plugins_list(ctx.profile_dir)
    v.prewarm_gate_facts([where[k] for n in active if (k := cf(n)) in where], None if _X2071(ctx) else _X134(ctx))
    for name in active:
        try:
            win |= {rk: (name, fid, flags, vnames) for rk, fid, flags, vnames in v.plugin_gate_facts(cv(where, name))['qust_vmad']}
        except bad:
            pass
    scripts = {}
    known = []
    missing = []
    corrupt = []
    for (origin, _o), rec in win.items():
        for n in rec[3]:
            add_s(scripts, n, origin)
    for n in sorted(scripts):
        if n not in loose and n not in bsa:
            (known if {(p, n) for p in scripts[n]} <= KNOWN_MISSING_PEX else missing).append(n)
        try:
            with _X74(loose[n]) as f:
                if _X1009(f) not in (_vfs_PEX_MAGIC, _vfs_PEX_MAGIC[::-1]):
                    corrupt.append(n)
        except _E_KO:
            pass
    older = ['{}: {} beats {} ({})'.format(*_X4854(r)) for r in script_conflicts(mp(ctx),
        _mod_ordered_mods(ctx.profile_dir)) if _X2682(r, r['expected'])]
    return mk('status quests_checked scripts_checked deleted_quests missing_pex known_missing corrupt_pex older_scripts',
        'FAIL' if (deleted := ['{}:{:08X}'.format(n, i) for n, i, fl, _ in win.values() if fl & 32]) or corrupt else 'WARN'
        if older or missing else 'INFO' if known else 'PASS',
        len(win), len(scripts), deleted, missing, known, corrupt, older)

def vfs_pbr_clobbers(ctx, order=None):
    seen = {}
    for m in (m for m in order or _mod_ordered_mods(ctx.profile_dir) if not _rx('output|^modops - ', m)):
        pbr = isd((root := mp(ctx, m))) and (_rx('\\b(?:true\\s*pbr|pbr(?:ed)?)\\b', m) or any(_X2683(q)
            and isd(q) for q in root.iterdir()))
        seen |= {rel: None if pbr else m for f in _X335(root / 'textures')
            if nsw((rel := cf(relp(f, root))), _QT105) and (pbr or rel in seen)}
    return {'clobbered_files': (by := Counter(filter(None, seen.values()))).total(), 'top_clobberers': _X522(_X4262(by))}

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
    ds = _X17(dr)
    gfx = []
    if (trp := mod('\\btheo.?s render pipeline\\b')):
        ini, usr = (w[1] if (w := win(f'skse/plugins/theosrenderpipeline{x}ini')) else None for x in _QT107)
        low, usr = (so._read_low(f) if f else '' for f in (ini or nx(_X2684(trp)), usr))
        gfx = pick_on('TRP_DLL TRP_INI_NEURAL TRP_DOUBLE_SHARPENING TRP_LANG_ZH_TW', _X4263(trp),
            'neuralrenderingenabled' not in low, _QR108.search(usr if _QR9015.search(usr) else low),
            _X7(ctx) != 'en' and _X4264(trp))
    act = _vfs__folded(_safe(lambda: _mod_active_plugins_list(prof), ()))
    cs = _read_json(w[1]) if (w := win('skse/plugins/communityshaders/settingsuser.json')) else None
    if is_dict(cs) and _QR109.match(_X2686(cs)):
        hdr = _X1317(rj('hardware-report'))
        gfx += pick_on('CS_HDR_DISABLED_ON_HDR_DISPLAY CS_HDR_ENABLED_ON_SDR_DISPLAY LUX_HDR_ON_SDR_DISPLAY CS_PHYSICAL_SKY_WEATHER_CONFLICT',
            not (en := _X2687(cs) is True) and hdr is True, hdr is False and en, hdr is False and 'lux - hdr.esp' in act, any(_rx(
            '^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\\.esp)',
            p) for p in act) and _X2688(cs) is not True)
    wq = rj('world') or rj('worldqa')
    vf = nx((x for d in (_X2689(wq), wq) for x in (_X2690(d), *(_X2691(s) for s in reversed(_X2692(d)) if is_dict(s))) if is_dict(x)), {})
    gfx = uniq([*gfx, *(f for k in _QT110 for f in gseq(vf, k) if is_text(f)),
        *keep(_X2693(_X4265(_X4469(wq))), _CHAR_V)])
    hair = hit('ORPHAN_HAIR_PATCH')
    ca = 'meshes/actors/character/character assets/'
    roots = _vfs_roots(ctx)
    skel = {n: any(win(r) is not None or any(r in _vfs_bsa_paths(q) for _, rt in roots for q in _X598(rt)) for r in ('{}{}.nif'.format(ca, n),
        *((ca[:-1] + ' female/skeleton_female.nif',) if n == 'skeleton_female' else ()))) for n in _QT111}
    aw = pick_on('OAR_PRELOADING_ENABLED SMP_PHYSICS_DLL_MISSING FSMP_WIND_EXPLOSION',
        cfin(_X589(last(gor(st_mod._tune_values(st_mod._tune_text(w[1])[0]) if (w := win('skse/plugins/openanimationreplacer.ini')) else {},
        _QT112, ['']))), _FALSY), not (fsmp_dll := win('skse/plugins/hdtsmp64.dll'))
        and mod('\\b(?:vanilla hair remake smp|hdt[\\s-]?smp|fsmp)\\b'),
        mod('\\bvanilla hair remake\\b') and fsmp_dll and _safe(lambda: _X2694((wd := _X4266(read_json_dict(win(
        'skse/plugins/hdtskinnedmeshconfigs/configs.json')[1])))) and _X2695(wd) > 0.1, False) and _safe(
        lambda: not (mass := lmap(float, _QR114.findall(_QR113.sub('', j0(map(rtext, {(d, ncf(x)): x for d in {relp(x.parent, r) for m, r in roots
        if 'vanilla hair remake' in cf(m) for x in _X2696(r)} for _, r in roots for x in _X2697(r / d)}.values()))))))
        or any(0 < n <= 0.2 for n in mass), True))

    def skin_bad(g):
        try:
            h, b, *sk_ = (win('textures/actors/character/{}/{}{}.dds'.format(g, g, p)) for p in _SKIN_PARTS)
            return h and b and _QR115.sub('', _X84(h)) != _QR115.sub('', _X84(b)) or (any(s and _X2699(s[1]) for s in sk_) and any(x
                and not _rx('bnp', x[0]) for x in (h, b)))
        except Exception:
            return False
    ft, fh = (win('{}femalehead.{}'.format(ca, x)) for x in _QT116)
    want = act - _BASE_OFFICIAL
    pmap = {k: p_ent(e) for _, r in (roots if want else ()) for e in _safe(lambda: list(_X1105(r)), ()) if (k := ncf(e)) in want and isf_ns(e)}

    def npc7(p):
        try:
            if (fp := pmap.get(p)) is None:
                return False
            with _vfs__plugin(fp) as (f, n, h):
                m = h['masters']
                return any(k == b'NPC_' and i & 16777215 == 7 and lgt(m, i >> 24) and _X2700(m[i >> 24]) for _p, k, _f, i, _e,
                    _d in v.iter_records(f, n, h['start'], top={b'NPC_'}))
        except Exception:
            return False
    return {'dimensions': mk('mods conflicts graphics patches animations textures characters quests audio_ui',
        st(False, retired_duplicates=hit(*_RETIRE_CODES)),
        st(ds == 'FAIL', not (vanilla := ds == 'WARN' and (udr := _X2701(dr)) is not None
        and _vfs__folded(udr) <= _vfs__folded([*v._implicit(ctx), 'ccBGSSSE001-Fish.esm'])) and ds not in _QT119, dr, vanilla),
        st(_X265(c1), gfx, c1 or trp or gfx, missing=gfx, **({'visual_fidelity': vf} if vf else {})),
        st(_X265(vg) or _X2702(vg), _X2703(vg, (pw := pick_on('RFR_LEGACY_BOS_TARGET KNOWN_CTD_DLL_WHEREABOUTS',
        win('skse/plugins/po3_baseobjectswapper.dll') and _safe(lambda: any(is_dict(t) and _QR118.match(_X4267(t))
        for _, r in roots for d in r.iterdir() if isd(d) and _X4268(d) for j in _X4269(d) for d_ in (_read_json(j),)
        for t in (d_ if is_list(d_) else [d_] if d_ else ())), False), win('skse/plugins/whereabouts.dll')))) or _X1697(vg), vg or pw, w=pw),
        st(False, (leaks := hit('FEMALE_ANIM_SHARED_LEAK')) or aw or ((pandora := mod('^pandora output$')) and _X4270(pandora)),
        leaks=leaks, w=aw),
        st(_X1830(tex, 'purple_gate'), (n := (pbr := _safe(lambda: vfs_pbr_clobbers(ctx, order),
        _X2705()))['clobbered_files']), n or _X2706(tex, 'purple_gate'), pbr_clobbered=n,
        pbr_clobberers=pbr['top_clobberers']),
        st((kn := order or _X48(ctx)) and _X2707(skel), (cw := pick_on('SKIN_HEAD_BODY_MISMATCH ORPHAN_HPH_ASSET PLAYER_NPC_OVERRIDE',
        amap(skin_bad, _QT117), _safe(lambda: ft and ((v._u32(b, 8) > 2000 if _X542((b := _X4272(ft)[:12])) and b.startswith(b'FRTRI003')
        else _X2708(ft[1])) or _rx('\\b(?:for\\s+hph|with\\s+high\\s+poly\\s+head)\\b', ft[0])) and 'high poly head.esm' not in act
        and not (fh and _X2708(fh[1])), False), amap(npc7, sorted(want))) + keep(gfx, _CHAR_V)) or (kn and _X2709(skel)) or hair,
        kn or _X4616(skel), orphan_hair_patches=hair, high_poly_hair=bool(mod('\\b(?:vanilla hair remake|high poly vanilla hair)\\b')
        or win(ca + 'hair/male/hairmaleimperial1.nif')), **skel, w=cw),
        _safe(lambda: quest_script_audit(ctx)),
        st(hit('CORRUPT_SWF'), (ui := hit(*_UI_CODES)), mods=ui))}

def static_findings(ctx):
    return _findings(_safe(lambda: holistic_qa(ctx)), _safe(lambda: v.live_counterexamples(ctx)))

def _findings(qa, live):
    return ['{} {}: {}'.format(k, _X17(d), jc(map(str, _X2710(d) or ())) or 'see --json')
        for k, d in _X2711(qa).items() if _X2712(d)] + (
        ['{} {}'.format(*_X4855(r)) for r in live] if is_list(live) else [f"static checks: {_X260(live)}"])

def doctor_lines(rep):
    from modops_ready import gate_lines
    play = rep['ready_to_play']
    return [f'[doctor] {line}' for line in ('ready to play: ' + ('YES' if play['ready'] else f"NO {play['blockers']}"),
        *gate_lines(play), *(_X2713(rep) or '').splitlines(), *_findings(*_X4856(rep)))]
