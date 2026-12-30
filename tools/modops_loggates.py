from modops_stability import _try
from modops_autodebug import section_header
from modops_shared import use_shared
use_shared(globals())
ALLOWLIST_FILE = REPO_ROOT / 'config/log-gate-allowlists.json'
MAX_LOG_BYTES = 16000000
MAX_LISTED = 40
load_consts(globals(), 'loggates_rx')

def load_allowlists(path=None):
    return data if is_dict((data := read_json(path or ALLOWLIST_FILE))) else {}

def _severity(line):
    return vlow(m, 1) if (m := _LEVEL.search(line)) else None

def read_run_log(path, launched_at=None):
    path = Path(path)
    try:
        info = path.stat()
        if launched_at is not None and info.st_mtime < launched_at:
            return _QT101
        if info.st_size > MAX_LOG_BYTES:
            return _QT102
        text = dec_sr(rbytes(path))
    except FileNotFoundError:
        return _QT103
    except OSError as exc:
        return (None, 'LOG_UNREADABLE:' + ename(exc))
    return (text, None) if text.strip() else _QT104

def _unverified(path, reason, gate_reason):
    return mk('status reason detail path blocking', 'UNVERIFIED', gate_reason, reason, str(path), True)

_LGX = m_tup(_rc, _jl(
    r'["(?i)(?:\\b(?:total\\s+(?:loaded\\s+)?animations?|animations?\\s+loaded)\\D{0,10}(\\d+)\\b|'
    r'\\b(\\d+)\\s+(?:total\\s+)?(?:replacement\\s+)?animations?\\s+loaded\\b|'
    r'\\bloaded\\s+(\\d+)\\s+(?:replacement\\s+)?animations?\\b)",'
    r'"(?i)(?:\\bNaN\\b|\\binf\\b|fatal|crash|explosion|degenerate)",'
    r'"(?i)\\b(?:error|errors|failed|failure|exception)\\b","(?i)\\b(?:0|no|without)\\s+errors?\\b",'
    r'"(?i)(?:disabled,\\s*incompatible|couldn\u0027t\\s+load\\s+plugin|'
    r'reported\\s+as\\s+incompatible\\s+during\\s+query|not\\s+a\\s+valid\\s+dll)",'
    r'"(?i)([a-z0-9_.\\-]+\\.dll)\\b",'
    r'"(?:Date|TimeCreated)[^0-9]{0,20}(\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d+)?(?:Z|[+-]\\d{2}:?\\d{2})?)",'
    r'"(?is)<Event\\b[^>]*>.*?</Event>","(?i)<EventID\\b[^>]*>\\s*4101\\s*</EventID>",'
    r'"(?i)<TimeCreated\\b[^>]*SystemTime\\s*=\\s*[\u0027\"]([^\u0027\"]+)[\u0027\"]","(?i)\\bEvent\\s*ID\\s*:\\s*4101\\b",'
    r'"(\\.\\d{6})\\d+","(?i)<(?:Event|TimeCreated)\\b","(?i)(?=Event\\[\\d+\\])"]'
))

def gate_oar(text, *, engine_fixes=None):
    lines = text.splitlines()
    errors = [l[:300] for l in lines if (sev := _severity(l)) in _QT16 or (sev is None and rx_b(_QR100, l))]
    blocks = sum(1 for l in lines if _OAR_BLOCK.search(l))
    anim_n = max((int(m[1] or m[2] or m[3]) for m in _LGX[0].finditer(text)), default=0)
    bad = bool(errors) or blocks < 1
    ef_ok = is_dict(engine_fixes) and any(cf(str(d.get(k, '')).strip()) == 'true'
        for d in (engine_fixes, gmap(engine_fixes, 'Patches')) if is_dict(d)
        for k in ('AnimationLoadSignedCrash', 'bAnimationLoadSignedCrash'))
    st, rsn, blk = (('FAIL', 'OAR_ANIM_LIMIT_NEAR_65K', True) if anim_n >= 60000
        else ('FAIL', 'OAR_SIGNED_CRASH_UNPROTECTED', True) if anim_n >= 32768 and not ef_ok
        else ('UNVERIFIED', 'OAR_LOG_GATE', True) if bad
        else ('WARN', 'OAR_ANIM_LIMIT_WARN', False) if anim_n >= 48000
        else ('PASS', 'OAR_LOG_CLEAN', False))
    out = mk('errors error_lines replacement_blocks animation_count status reason blocking', len(errors), errors[:MAX_LISTED], blocks, anim_n, st, rsn, blk)
    if bad and st == 'UNVERIFIED': out['detail'] = 'errors' if errors else 'no Creating replacement animations block'
    return out

def bdi_baseline_pairs(allow):
    return {(cf(p.get('kind', 'event')), cf(p['name'] if 'name' in p else p['event']), cf(p['graph'])): g.get('reason') for g in glist(allow,
        'bdi_baseline') for p in glist(g, 'pairs')}

def gate_bdi(text, allow):
    baseline = bdi_baseline_pairs(allow)
    seen = set()
    regressions = []
    known = 0
    for line in text.splitlines():
        if (found := _BDI_FAIL.search(line)):
            kind, name, graph = found.groups()
            key = (cf(kind), cf(name), cf(graph))
            row = {'kind': kind, 'event': name, 'graph': graph}
        elif _BDI_OTHER.search(line):
            key = ('error', cf((norm := j1(line.split())[:300])), '')
            row = {'kind': 'error', 'line': norm}
        else:
            continue
        if key not in seen:
            seen.add(key)
            if key in baseline:
                known += 1
            else:
                regressions.append(row)
    return mk('failures_seen baseline_pairs allowlisted regressions regression_count status reason blocking', len(seen), len(baseline), known,
        regressions[:MAX_LISTED], len(regressions), 'UNVERIFIED' if (bad := bool(regressions)) else 'PASS', 'BDI_LOG_GATE' if bad else 'BDI_BASELINE_ONLY', bad)
_LG = qa_table('loggates')
_JBO_ANIMS = m_tup(enc_u, _LG['jbo_anims'])
_JBO_HKX = vt(_LG, 'jbo_hkx')

def jbo_verified(output):
    try:
        blobs = [rbytes(Path(output, 'meshes/actors/character', rel)).lower() for rel in _JBO_HKX]
    except OSError:
        return False
    return all((name in blob for blob in blobs for name in _JBO_ANIMS))

def fnis_folder_patched(line, roots, codes):
    if not (m := _FNIS_SCAN.match(line)):
        return False
    rel = Path('meshes/actors/character', m[1] or '', 'animations', m[2])
    holders = [Path(r) for r in roots if isd(Path(r, rel))]
    return False if any((_QR105.fullmatch(f.name) for h in holders for f in (h / rel).iterdir())) else bool(holders) and all((any((isf(Path(h, engine,
        'mod', str(c), 'info.ini')) for engine in _QT15 for c in codes)) for h in holders))

def gate_pandora(text, allow, patch_codes=(), output=None, roots=()):
    rules = [_rc(i['pattern']) for i in glist(allow, 'pandora_warn_allowlist')]
    warns = [l.rstrip() for l in text.splitlines() if l.startswith(_QT14)]
    codes = [_rc('\\b' + _resc(str(c)) + '\\b', _RI) for c in patch_codes]
    unlisted = []
    blocking = []
    listed = 0
    if output is not None and amap(_JBO_WARN.match, warns) and jbo_verified(output):
        rules.append(_JBO_WARN)
    for line in warns:
        if any((r.search(line) for r in rules)) or fnis_folder_patched(line, roots, patch_codes):
            listed += 1
            continue
        unlisted.append(line[:300])
        if line.startswith(_QT106) or _PATCH_FAILURE.search(line) or (_QR107.search(line) and any((c.search(line) for c in codes))):
            blocking.append(line[:300])
    return mk('warn_lines allowlisted unlisted unlisted_count blocking_lines status reason blocking', len(warns), listed, unlisted[:MAX_LISTED],
        len(unlisted), blocking[:MAX_LISTED], 'UNVERIFIED' if blocking else 'PASS' if not unlisted else 'REPORTED', 'PANDORA_LOG_GATE' if blocking else 'PANDORA_WARN_ALLOWLISTED' if not unlisted else 'PANDORA_WARN_UNLISTED', bool(blocking))

def gate_tdm(text, allow, plugins=None):
    ignore = [_rc(_resc(vs(i, 'pattern')), _RI) for i in glist(allow, 'tdm_ignore') if ng(i, 'absent_dll') or (plugins is not None
        and cf(i['absent_dll']) not in plugins)]
    return mk('status reason api_errors blocking', 'PASS' if not (unique := sorted({_QR2000.sub('',
        l)[:300] for l in text.splitlines() if _severity(l) in _QT300 and _rsearch('\\bAPI\\b|Failed to',
        l) and nany((r.search(l) for r in ignore))})) else 'REPORTED', 'TDM_API_CLEAN' if not unique else 'TDM_API_ERRORS', unique[:MAX_LISTED], False)

def evaluate(skse_dir, launched_at, *, pandora_log=None, allow=None, patch_codes=(), oar=True, bdi=True, tdm=True, plugins=None, roots=()):
    allow = nn(allow, load_allowlists())
    skse_dir = Path(skse_dir)
    out = {'launched_at': launched_at}
    blockers = []
    for name, on, fnm, fn in (('oar', oar, 'OpenAnimationReplacer.log', gate_oar), ('bdi', bdi, 'BehaviorDataInjector.log', lambda t: gate_bdi(t,
        allow)), ('tdm', tdm, 'TrueDirectionalMovement.log', lambda t: gate_tdm(t, allow, plugins))):
        if not on:
            out[name] = st_r('N/A', 'not_enabled', blocking=False)
            continue
        text, prob = read_run_log((p := skse_dir / fnm), launched_at)
        row = {**(fn(text) if text is not None else _unverified(p, prob, name.upper() + '_LOG_GATE')), 'path': str(p)}
        if name == 'tdm':
            row['blocking'] = False
        elif row.get('blocking'):
            blockers.append(row['reason'])
        out[name] = row
    if pandora_log is not None:
        text, prob = read_run_log(pandora_log)
        out['pandora'] = mk('status reason blocking path', 'REPORTED', 'PANDORA_LOG_' + prob, False,
            str(pandora_log)) if text is None else {**gate_pandora(text, allow, patch_codes, Path(pandora_log).parent, roots), 'path': str(pandora_log)}
        if vget(out, 'pandora', 'blocking'):
            blockers.append(sub2(out, 'pandora', 'reason'))
    else:
        out['pandora'] = st_r('N/A', 'no_pandora_output', blocking=False)
    return mku(out, 'blockers status reason', blockers, 'UNVERIFIED' if blockers else 'PASS', blockers[0] if blockers else 'LOG_GATES_CLEAN')

def summary_lines(gates):
    lines = [f'[world] 規則檔的每一條規則都失效：{ini}' for ini in gseq(gmap(gates, 'rule_triage'), 'dead_inis')]
    lines += ['[world] log gate {}: {} {}'.format(n, r.get('status'),
        r.get('reason')) + (' (%s)' % r['detail'] if r.get('detail') else '') for n in _QT977 for r in [gmap(gates, n)] if gnin(r, 'status', _QT978)]
    return lines + ['[world] log gate {}: {} {}'.format(n, r.get('status'), r.get('reason')) for n, r in sitems(gmap(gates, 'e4')) if is_dict(r)
        and gnin(r, 'status', _QT979)]

def enabled_plugin_dlls(ctx):
    from modops_conflicts import profile_mods
    return {ncf(p) for r in [mp(ctx, n) for n, on in profile_mods(ctx.profile_dir) if on] + [m2(ctx, 'overwrite'), gm(ctx,
        'Data')] for p in (r / 'SKSE/Plugins').glob('*.dll')}

def evaluate_run(ctx, launched_at, *, allow=None):
    try:
        plugins = enabled_plugin_dlls(ctx)
        rows = read_json_or((output := m2(ctx, 'mods/Pandora Output')) / 'Pandora_Engine/ActiveMods.json', [])
        return evaluate(ini_p(ctx, 'SKSE'), launched_at, pandora_log=engine if isd((engine := (output / 'Engine.log')).parent) else None, allow=allow,
            patch_codes=[r['code'] for r in rows if og(r, 'active') and r.get('code')] if is_list(rows) else [],
            oar='openanimationreplacer.dll' in plugins, bdi='behaviordatainjector.dll' in plugins, tdm='truedirectionalmovement.dll' in plugins,
            plugins=plugins, roots=[*(mp(ctx, n) for n in enabled_mods(ctx.profile_dir)), m2(ctx, 'overwrite')])
    except Exception as exc:
        return mk('status reason error blockers', 'UNVERIFIED', 'LOG_GATES_UNVERIFIED', _err(exc), ['LOG_GATES_UNVERIFIED'])

def _g(st, rsn, ev=(), blk=None, **kw):
    return {'status': st, 'reason': rsn, 'blocking': nn(blk, st == 'FAIL'), 'evidence': list(ev), **kw}

def _e4_unverified(reason, ev=(), **extra):
    return _g('UNVERIFIED', reason, ev, True, **extra)

def _papyrus_scripts(frames):
    return [m[1] for m in map(_PAPYRUS_FRAME.search, frames) if m and vne(m, 2, '<native>')]

def _papyrus_script(frames):
    return next(iter(_papyrus_scripts(frames)), '')

def gate_papyrus(text, allow=None, since=None):
    rules = [(_rc(i['pattern']), _rc(i['script'], _RI), _rc(i['quest'], _RI) if i.get('quest') else None) for i in glist(allow or {},
        'papyrus_stack_allowlist') if i.get('script')]
    entries = []
    for line in text.splitlines():
        if (found := _PAPYRUS_ENTRY.match(line)):
            ap_d(entries, 'stamp message stack frames', found[1], (msg := found[2]), bool(_PAPYRUS_DUMP_TEXT.search(msg)), [])
        elif entries and _PAPYRUS_STACK_MARK.match(line):
            entries[-1]['stack'] = True
        elif entries and sub2(entries, -1, 'stack') and line[:1] in _QT13:
            sub2(entries, -1, 'frames').append(line.strip())
    if not entries:
        return _e4_unverified('PAPYRUS_FORMAT_UNKNOWN')
    if not (entries := [e for e in entries if _try(lambda st=e['stamp']: since is None or _dt_cls.strptime(st, PAPYRUS_STAMP) >= since, True,
        ValueError)]):
        return _e4_unverified('PAPYRUS_NO_ENTRIES_IN_WINDOW')
    blocks = [e for e in entries if e['stack']]
    unlisted = [e for e in blocks if nany((msg.search(e['message']) and scope.fullmatch(_papyrus_script(e['frames'])) and (owner is None
        or ((q := next(((qm[1] if (qm := _PAPYRUS_QUEST.search(om[1])) else bm[1] if (bm := _QR114.match(om[1])) else '') if (om := _PAPYRUS_OWNER.match(fr))
                else '' for fr in e['frames'] if (m := _PAPYRUS_FRAME.search(fr)) and vne(m, 2, '<native>')), ''))
                and owner.fullmatch(q))) for msg, scope, owner in rules))]
    fatal = [e for e in unlisted if _PAPYRUS_DUMP_TEXT.search(e['message']) or not (scs := _papyrus_scripts(e['frames']))
        or any((s.lower().startswith('modopsqa') for s in scs))]
    errors = sum((vlow(e, 'message').startswith('error:') for e in entries))
    kinds = Counter((f"{_papyrus_script(e['frames'])}: " + _QR115.sub('#', m)[:200] for e in unlisted if nsw((m := e['message']).lower(), 'warning:')))
    evidence = ['errors={} stack_blocks={} unlisted={} blocking={}'.format(errors, len(blocks), len(unlisted), len(fatal)),
        *(ln for e in unlisted[:MAX_LISTED] for ln in ('[{}] {}'.format(e['stamp'], e['message'])[:300], *(f'    {f}'[:300] for f in e['frames'][:2])))]
    return mk('errors stack_blocks unlisted_stack_blocks signatures loudest unbound_scripts blocking_stack_blocks evidence status reason blocking', errors,
        len(blocks), len(unlisted), sorted(kinds), list(max(((n, s) for s, n in kinds.items()), default=_QT116)), sorted({cf(m[1]
        or m[2]) for e in entries if (m := _PAPYRUS_UNBOUND.search(e['message']))}), len(fatal), evidence, 'FAIL' if fatal else 'PASS', 'PAPYRUS_STACK_DUMP' if fatal else 'PAPYRUS_UNLISTED_REPORT_ONLY' if unlisted else 'PAPYRUS_NO_UNLISTED_STACK', bool(fatal))

def gate_d3dx9_preload(text):
    for i, line in enumerate((lines := lmap(str.strip, text.splitlines()))):
        if _D3DX9_HOOK.search(line):
            ev = [line[:300], (nxt := (lines[i + 1] if lgt(lines, i + 1) else ''))[:300]]
            return _g('PASS', 'D3DX9_PRELOAD_OK', ev) if cfeq(nxt, 'success') else _g('FAIL', 'D3DX9_PRELOAD_FAILED',
                ev) if _D3DX9_FAILED.search(nxt) else _e4_unverified('D3DX9_PRELOAD_NOT_CONFIRMED', ev)
    return _e4_unverified('D3DX9_PRELOAD_LINE_NOT_FOUND')

def _cs_is_error(level, message):
    return level in _QT12 or (level == 'W' and bool(_QR117.search(message) and _QR118.search(message) and _QR119.search(message)))

def _last_session(text, header):
    return text[text.rfind('\n', 0, i) + 1:] if (i := text.rfind(header)) >= 0 else text

def _cs_rows(text, hdr='CommunityShaders v'):
    return [m.groups() for m in map(_CS_LINE.match, _last_session(text, hdr).splitlines()) if m]

def _lgf(lv, msg):
    return '[{}] {}'.format(lv, msg)[:300]

def _skse_plugin_map(log_text):
    lines = log_text.splitlines()
    if not (starts := [i for i, l in enumerate(lines) if _SKSE_PLUGIN_LIST.match(l.strip())]): return
    rows = []
    for l in lines[starts[-1] + 1:]:
        if not (m := _SKSE_PLUGIN_MAP.match(l)): break
        rows.append(m.groups())
    return rows or None

def gate_community_shaders(text, *, expect_fg=True):
    if not (rows := _cs_rows(text)):
        return _e4_unverified('CS_FORMAT_UNKNOWN')
    ev = ['errors={} frame_generation={} upscaler={}'.format(len((errors := [_lgf(lv, msg) for lv, msg in rows if _cs_is_error(lv, msg)])),
            len((fg := [msg for _, msg in rows if _CS_FRAMEGEN.search(msg)])), len((up := [msg for _, msg in rows if _CS_UPSCALER.search(msg)]))),
            *errors[:MAX_LISTED]]
    return _g('FAIL', 'CS_INIT_OR_COMPILE_ERROR', ev, errors=len(errors)) if errors else _e4_unverified('CS_ACTIVE_NOT_CONFIRMED', ev,
            detail=missing) if (missing := ','.join((n for n, found in ((('frame_generation', fg), ('upscaler', up)) if expect_fg else (('upscaler', up),
            )) if not found))) else _g('PASS', 'CS_CLEAN_ACTIVE', ev)

def gate_cs_cht(text):
    if not (rows := _cs_rows(text)):
        return _e4_unverified('CS_FORMAT_UNKNOWN')
    bad = [_lgf(lv, msg) for lv, msg in rows if _cs_is_error(lv, msg) or (lv in _QT120 and '[I18n]' in msg and ('zh_TW' in msg))]
    locs = [m[1] for _, msg in rows if (m := _CS_LOCALE.search(msg))]
    ev = ['locale={} cjk_atlas={} problems={}'.format(locs[-1] if locs else None,
        (atlas := any(("Rebuilt font atlas with locale glyph support for 'zh_TW'" in msg for _, msg in rows))), len(bad)), *bad[:MAX_LISTED]]
    return _g('FAIL', 'CS_CHT_INIT_ERROR', ev, errors=len(bad)) if bad else _g('PASS', 'CS_CHT_ACTIVE',
        ev) if locs[-1:] == ['zh_TW'] and atlas else _e4_unverified('CS_CHT_NOT_CONFIRMED', ev)

def gate_grass_cache(text):
    from modops_ngio import CACHE_ENABLED_LINE, CACHE_INDEX_RE
    text = _last_session(text, 'NGIO-NG v')
    idx = _rfind(CACHE_INDEX_RE, text)
    ev = ['helper={} enabled={} indexed_files={} worldspaces={} errors={}'.format((helper := ('Grass Cache Helper NG detected' in text)),
        CACHE_ENABLED_LINE in text, sub2(idx, -1, 0) if idx else 0, sub2(idx, -1,
        1) if idx else 0, len((errors := [l.strip()[:300] for l in text.splitlines() if _NGIO_ERROR.search(l)]))), *errors[:MAX_LISTED]]
    return _g('FAIL', 'GRASS_CACHE_RUNTIME_ERROR', ev, runtime_evidence='UNVERIFIED') if errors else _g('PASS', 'GRASS_CACHE_LOADED', ev,
        runtime_evidence='VERIFIED') if helper and CACHE_ENABLED_LINE in text and idx and (int(sub2(idx, -1,
        0)) > 0) else _e4_unverified('GRASS_CACHE_NOT_CONFIRMED', ev, runtime_evidence='UNVERIFIED')

def gate_trp(text):
    if not (rows := _cs_rows(text, 'TheosRenderPipeline v')):
        return _e4_unverified('TRP_FORMAT_UNKNOWN')
    errors = [_lgf(lv, msg) for lv, msg in rows if lv in _QT12]
    ev = ['loaded={} nr_active={} dlssg_active={} errors={}'.format((loaded := any(('TheosRenderPipeline loaded' in m for _, m in rows))),
        (nr := any((_TRP_NR_ACTIVE.search(m) for _, m in rows))), (fg := any((_TRP_FRAMEGEN.search(m) for _,
        m in rows))), len(errors)), *errors[:MAX_LISTED]]
    return _g('FAIL', 'TRP_RUNTIME_ERROR', ev, errors=len(errors), nr_active=nr, dlssg_active=fg) if errors else _g('PASS', 'TRP_CLEAN_ACTIVE', ev,
        nr_active=nr, dlssg_active=fg) if loaded else _e4_unverified('TRP_INIT_NOT_CONFIRMED', ev)

def frame_generation_enabled(ctx, launched_at):
    text, _ = read_run_log(ini_p(ctx, 'SKSE/CommunityShaders.log'), launched_at)
    if text and _CS_FRAMEGEN.search(_last_session(text, 'CommunityShaders v')) is not None:
        return True
    trp, _ = read_run_log(ini_p(ctx, 'SKSE/TheosRenderPipeline.log'), launched_at)
    return bool(trp) and _TRP_FRAMEGEN.search(_last_session(trp, 'TheosRenderPipeline v')) is not None

def skse_cosave_problems(log_text):
    return ['({} -> {})\t{}'.format(o, n, name)[:300] for o, n, name in (_skse_plugin_map(log_text) or [] if log_text else []) if n in _SKSE_MISSING_SLOTS]

def gate_skse_cosave(text):
    if not text:
        return _e4_unverified('SKSE_LOG_FORMAT_UNKNOWN')
    text = _last_session(text, 'SKSE64 runtime: initialize')
    return _g('FAIL', 'SKSE_PLUGIN_REJECTED', rejected[:MAX_LISTED]) if (rejected := [m.strip()[:300] for m in _SKSE_REJECT.findall(text)]) else (_g('N/A',
            'SKSE_NO_COSAVE_LOADED') if not (loaded := _QR121.search(text)) and _QR122.search(text) else _e4_unverified('SKSE_PLUGIN_LIST_NOT_FOUND',
            detail='a co-save was loaded, but its plugin list cannot be read' if loaded
            else 'no co-save was loaded in this run (%s co-save(s) written)' % sum((l.strip() == 'Saving plugin list:'
            for l in text.splitlines())))) if _skse_plugin_map(text) is None else _g('FAIL', 'SKSE_COSAVE_MISSING_PLUGIN', problems[:MAX_LISTED],
            problems=len(problems)) if (problems := skse_cosave_problems(text)) else _g('PASS', 'SKSE_PLUGIN_LIST_CLEAN',
            ['plugin list block present; no plugin maps to a missing slot (provisional)'])

def gate_skse_inactive(folder, launched_at):
    return mk('status reason blocking path inactive', 'REPORTED' if (rows := [{'log': p.name, 'line': line.strip()[:300]} for p in sorted(pglob(folder,
        '*.log')) for line in (read_run_log(p, launched_at)[0]
        or '').splitlines() if _SKSE_INACTIVE.search(line) and _severity(line) not in _QT980]) else 'PASS',
        'SKSE_PLUGIN_INACTIVE' if rows else 'SKSE_PLUGINS_ACTIVE', False, str(folder), rows[:MAX_LISTED])
def _g_ev(bad, fail_r, ok_r):
    return _g('FAIL' if bad else 'PASS', fail_r if bad else ok_r, bad[:MAX_LISTED])

def gate_hdt_smp(text, *, max_actor_bound_r=0.0):
    return _g_ev([l.strip()[:240] for l in (text
        or '').splitlines() if _LGX[1].search(l)] + (['max_actor_bound_r=%.2f>3.5' % max_actor_bound_r] if max_actor_bound_r > 3.5 else []),
        'HDT_SMP_EXPLOSION', 'HDT_SMP_CLEAN')

def gate_skse_load_failures(text):
    raw = [l.strip() for l in _last_session(text or '', 'SKSE64 runtime: initialize').splitlines() if _LGX[4].search(l)]
    return _g('FAIL', 'SKSE_DLL_LOAD_SKIP', [l[:300] for l in raw[:MAX_LISTED]],
        dlls=uniq([m[1] for l in raw if (m := _LGX[5].search(l))])) if raw else _g('PASS', 'SKSE_DLLS_LOADED', dlls=[])

def probe_display_tdr_events(since_ts, *, runner=None):
    if runner is None and (not is_nt() or 'PYTEST_CURRENT_TEST' in _env):
        return _g('N/A', 'NON_WINDOWS_TDR_SKIP', blk=False, events=[])
    q = "*[System[Provider[@Name='Display'] and EventID=4101]]"
    cmd = ['wevtutil', 'qe', 'System', '/q:' + q, '/f:xml', '/rd:true', '/c:10']
    if (sv := _try(lambda: float(since_ts), 0.0, _E_TV)) <= 0 or not math.isfinite(sv) or (runner is None and sv < 1577836800):
        return _g('N/A', 'TDR_PROBE_UNAVAILABLE', blk=False, events=[])
    raw = _try(lambda: runner(cmd) if runner else jn(__import__('modops_autogen')._wevt_xml(q, 10)), None, Exception)
    rc = raw.get('returncode', 0) if is_dict(raw) else (0 if is_text(raw) or is_by(raw) else (ga(raw, 'returncode') or 0))
    if raw is None or rc:
        return _g('N/A', 'TDR_PROBE_UNAVAILABLE', blk=False, events=[])
    val = raw.get('stdout', '') if is_dict(raw) else raw if is_text(raw) or is_by(raw) else ga(raw, 'stdout') or ''
    txt = dec_sr(val) if is_by(val) else val if is_text(val) else ''
    blks, irx, trx = (_LGX[7].findall(txt) or [txt], _LGX[8], _LGX[9]) if _LGX[12].search(txt) else (_LGX[13].split(txt), _LGX[10], _LGX[6])
    ev = [m[1] for b in blks if irx.search(b) for m in trx.finditer(b) if (ts := _try(lambda s=m[1]: _dt_cls.fromisoformat(
        _LGX[11].sub(r'\1', s).upper().replace('Z', '+00:00')).timestamp(), None, ValueError)) is not None and ts >= sv]
    return _g('FAIL', 'DXGI_TDR_4101', ev[:MAX_LISTED], events=ev) if ev else _g('PASS', 'NO_DISPLAY_TDR', events=[])

def gate_audio_seq(ctx, log_text='', *, required_stems=(), have_seq=None, srd_log=None, fuz_log=None, launched_at=None):
    sh = ({ncf(Path(str(x))) for x in have_seq} if have_seq is not None else {ncf(p) for d in ([gm(ctx, 'Data/Seq')] if ga(ctx, 'game') else [])
        + ([*(mp(ctx, m, 'Seq') for m in (enabled_mods(ctx.profile_dir) if ga(ctx, 'profile_dir') else ())), m2(ctx,
        'overwrite/Seq')] if ga(ctx, 'mo2') else []) if isd(d) for p in pglob(d, '*.seq')}) if required_stems else frozenset()
    miss = [f'{st}.seq' for s in required_stems
        if cf(f"{(st := n[:-4] if cf((n := Path(str(s)).name)).endswith(('.seq', '.esp', '.esm', '.esl')) else n)}.seq") not in sh]
    xa = ['XAUDIO2_ERROR'] if any('xaudio2' in (cl := cf(ln)) and _LGX[2].search(cl) and nrx(_LGX[3], cl) for ln in (log_text or '').splitlines()) else []
    def _rd(p): return (read_run_log(p, launched_at)[0] or '') if launched_at is not None else _try(lambda: dec_sr(rbytes(p)), '', OSError)
    scan_disk = launched_at is not None or (not required_stems and have_seq is None)
    aux_t = jn(val if val is not None else (jn(_rd(p) for n in names if ga(ctx, 'ini') and isf((p := ini_p(ctx, 'SKSE', n)))) if scan_disk else '')
        for val, names in ((srd_log, ('SoundRecordDistributor.log',)), (fuz_log, ("Fuz Ro D'oh.log", 'FuzRoDoh.log'))))
    return _g_ev(miss + xa + [ln.strip()[:240] for ln in aux_t.splitlines() if _LGX[2].search(ln) and nrx(_LGX[3], ln)],
            'SEQ_MISSING' if miss else 'XAUDIO2_ERROR' if xa else 'SRD_OR_FUZRODOH_ERROR', 'AUDIO_SEQ_CLEAN')

def gate_render_flicker(frames):
    v = [float(x) for f in frames or () if (x := nx((y for y in ((f.get('luma'), f.get('mean_luma'),
        gmap(f, 'image').get('mean_luma')) if is_dict(f) else (f,)) if type(y) in _T_IF and math.isfinite(y)), None)) is not None]
    return _g_ev(['f{}-{}:{:.0f}/{:.0f}/{:.0f}'.format(i - 1, i + 1, v[i - 1], v[i], v[i + 1]) for i in range(1,
        len(v) - 1) if abs((d1 := (v[i] - v[i - 1]))) >= 25 and abs((d2 := (v[i + 1] - v[i]))) >= 25 and (d1 * d2 < 0)], 'RENDER_FLICKER', 'RENDER_STEADY')

def evaluate_e4(ctx, launched_at, *, allow=None, tdr_runner=None):
    out = {}
    try:
        allow = nn(allow, load_allowlists())
        since = datetime.datetime.fromtimestamp(launched_at) if launched_at is not None else None
        specs = [('papyrus', Path(ctx.ini).joinpath(*PAPYRUS_LOG), 'PAPYRUS', lambda t: gate_papyrus(t, allow, since)), ('engine_fixes_preload', gm(ctx,
            'd3dx9_42.log'), 'D3DX9_42', gate_d3dx9_preload), ('community_shaders', (ini_skse := ini_p(ctx, 'SKSE')) / 'CommunityShaders.log', 'CS',
            lambda t: gate_community_shaders(t, expect_fg=_try(lambda: (gmap(read_json(p),
            'Upscaling') if (p := (__import__('modops_stability')._find_config(ctx, 'SKSE/Plugins/CommunityShaders/SettingsUser.json') if hasattr(ctx,
            'mo2') and hasattr(ctx, 'profile_dir') else None)) else {}).get('frameGenerationMode', 1) != 0, True, Exception))), ('skse_cosave',
            ini_skse / 'skse64.log', 'SKSE', gate_skse_cosave), ('cs_cht', ini_skse / 'CommunityShaders.log', 'CS_CHT', gate_cs_cht if ga(ctx,
            'lang') != 'en' else lambda _t: _g('PASS', 'CS_EN_MODE')), ('grass_cache', ini_skse / 'NGIO-NG.log', 'GRASS', gate_grass_cache)]
    except Exception as exc:
        return {n: _e4_unverified('E4_GATES_ERROR', error=_err(exc)) for n in _QT11}
    trp_path = ini_skse / 'TheosRenderPipeline.log'
    if _try(lambda: 'theosrenderpipeline.dll' in enabled_plugin_dlls(ctx), False, Exception):
        ap(specs, 'trp', trp_path, 'TRP', gate_trp)
    else:
        out['trp'] = mk('status reason blocking path', 'N/A', 'trp_not_enabled', False, str(trp_path))
    if isf((hdt_p := ini_skse / 'hdtSMP64.log')):
        ap(specs, 'hdt_smp', hdt_p, 'HDT', gate_hdt_smp)
    ap(specs, 'skse_load_failures', ini_skse / 'skse64.log', 'SKSE_LOAD', gate_skse_load_failures)
    run_logs = []
    for name, path, prefix, fn in specs:
        try:
            text, prob = read_run_log(path, launched_at)
            if text is not None and name in ('papyrus', 'skse_cosave'): run_logs.append(text)
            row = fn(text) if text is not None else _e4_unverified('{}_{}'.format(prefix, prob))
        except Exception as exc:
            row = _e4_unverified(f'{prefix}_ERROR', error=_err(exc))
        out[name] = {**({'runtime_evidence': 'UNVERIFIED'} if name == 'grass_cache' else {}), **row, 'path': str(path)}
    out['audio_seq'] = {**_try(lambda: gate_audio_seq(ctx, log_text=jn(run_logs), launched_at=launched_at),
        _e4_unverified('AUDIO_SEQ_ERROR'), Exception), 'path': str(ini_skse)}
    out['tdr'] = {**_try(lambda: probe_display_tdr_events(launched_at, runner=tdr_runner) if tdr_runner is not None
        or _try(lambda: float(launched_at) > 0, False, _E_TV) else _g('N/A', 'TDR_PROBE_SKIPPED', blk=False, events=[]),
        _e4_unverified('TDR_ERROR'), Exception), 'path': 'eventlog://System/Display:4101'}
    return {**out, 'skse_inactive': _try(lambda: gate_skse_inactive(ini_skse, launched_at), _e4_unverified('SKSE_INACTIVE_ERROR'), Exception)}

def merge_e4(gates, e4):
    upd_k(gates, 'e4 e4_unverified', e4, [n for n, r in sitems(e4) if geq(r, 'status', 'UNVERIFIED')])
    if (failed := [n for n, r in sitems(e4) if geq(r, 'status', 'FAIL') or (n == 'trp' and geq(r, 'status', 'UNVERIFIED') and r.get('blocking'))]):
        (blockers := sdl(gates, 'blockers')).extend((vget(e4, n, 'reason') or n.upper() for n in failed))
        upd_k(gates, 'status reason', 'FAIL' if geq(gates, 'status', 'FAIL') else 'UNVERIFIED', blockers[0])
    return gates

def parse_crashlogger_log(src):
    sections = {}
    cur = 'HEAD'
    for line in (text := (rtext(src) if isinstance(src, Path) else src)).splitlines():
        cur = section_header(line) or (m[1] if (m := _STACK_HEAD.match(line)) else cur)
        push(sections, cur, line)
    stack = jn((l for name, rows in sections.items() if name.endswith('CALL STACK') and 'RECONSTRUCTED' not in name for l in rows if nrm(_SCAN_FRAME, l)))
    return mk('exception module rva frames formids files assets device_removed', (exc := _EXC.search(text)) and exc[1], exc and exc[2], exc and i16(exc[3]),
            [(m[1], i16(m[2])) for m in _FRAME.finditer(stack)], _QR124.findall((regs := jn((*gt(sections, 'REGISTERS'), *gt(sections,
            'POSSIBLE RELEVANT OBJECTS'))))), lmap(j0, _QR125.findall(regs)), _QR126.findall(regs), 'DXGI_ERROR_DEVICE_REMOVED' in text)
TOP_N_FRAMES = 5

def _base(module):
    return ntpath.basename(text_of(module)).lower()
CRASH_HINTS = m_tup(tuple, read_json(ALLOWLIST_FILE.with_name('crash-hints.json')))

def _uniq(items, limit):
    return uniq(items)[:limit]

def _mtime(p):
    return _try(lambda: fmtime(p), -1, OSError)

def _crash_focus(text):
    keep = []
    cur = 'HEAD'
    for line in text.splitlines():
        if (cur := (section_header(line) or cur)).upper() not in _CRASH_SKIP:
            keep.append(line)
    return jn(keep)

def diagnose_crash_log(path_or_dir, *, since=None):
    src = Path(path_or_dir) if path_or_dir else None
    if src is not None and isd(src):
        src = max(filter(Path.is_file, src.glob('crash-*.log')), key=_mtime, default=None)
    text, prob = read_run_log(src) if src is not None else _QT103
    if text is None:
        return mk('schema status reason log', 'modops.crash-diagnosis.v1', 'ABSENT', prob, str(src) if src else None)
    module = _base((parsed := parse_crashlogger_log(text))['module'])
    text = _crash_focus(text)
    plugins = _uniq(plki(_CRASH_PLUGIN.findall(text), 1), 20)
    assets = _uniq(plki(_CRASH_ASSET.findall(text), 1), 20)
    hints = [{'code': c, 'hint': h} for c, rx, h in CRASH_HINTS if _rsearch(rx, text)]
    if (where := ('none' if not module else 'game' if module == 'skyrimse.exe' else 'system' if module in CORE_HOOK_DLLS or _QR127.match(module or '')
            else 'skse_plugin')) == 'skse_plugin':
        hints.insert(0, {'code': 'SKSE_PLUGIN_DLL',
                'hint': f'crash inside {module}: run modops.py skse-scan to check it targets 1.7.104, then update or disable its mod'})
    if where == 'game' and (mods := cf_excl(plugins, _BASE_ESMS)):
        ap_d(hints, 'code hint', 'PLUGIN_RECORD', 'records from %s are involved: check their masters, load order and conflict patch' % jc(mods[:3]))
    return mk('schema status log mtime stale exception module rva faulting top_frames plugins assets formids hints', 'modops.crash-diagnosis.v1', 'DIAGNOSED',
            str(src), (mtime := _mtime(src)), since is not None and mtime < since, parsed['exception'], parsed['module'], '%X' % parsed['rva'] if vok(parsed,
            'rva') else None, where, ['{}+{:X}'.format(m, r) for m, r in [(_base(m), r) for m,
            r in parsed['frames'] if _base(m) not in CORE_HOOK_DLLS][:TOP_N_FRAMES]], plugins, assets, _uniq(((a or b).upper() for a,
            b in _CRASH_FORMID.findall(text)), 40), hints)

def triage_rule_logs(mo2_root, profile_dir, skse_log_dir):
    from modops import implicit_game_plugins
    game = _QR128.search(_try(lambda: rtext(Path(mo2_root, 'ModOrganizer.ini'), 'utf-8-sig'), '', OSError))
    if (active := cfs(active_plugins_list(profile_dir))):
        active |= cfs(implicit_game_plugins(SimpleNamespace(game=vp(game, 1) if game else None)))
    total = dict.fromkeys(_QT10, 0)
    logs = {}
    t_act = tuple(active)
    for name in _QT9:
        text, prob = read_run_log((path := Path(skse_log_dir, E4X_LOGS[name])))
        logs[name] = row = {'status': prob or 'READ', 'path': str(path), **dict.fromkeys(total, 0), 'samples': {}}
        for line in (text or '').splitlines():
            if 'MergeMapper' in line or nany((rx.search(line) for rx in (_RULE_FAIL, _E4X_BENIGN, _E4X_ERR, _E4X_WARN))):
                continue
            nms = {cf(m.strip().lstrip('+-')) for m in _RULE_PLUGIN.findall(_QR129.sub('', line))} - _BASE_ESMS
            row[(bucket := ('unattributed' if not nms or not active else 'active_plugin_error' if all((n in active or wraps(n, '0x',
                t_act) for n in nms)) else 'missing_plugin'))] += 1
            total[bucket] += 1
            if llt((kept := sdl(row['samples'], bucket)), 5):
                kept.append(line.strip()[:300])
    dead = []
    for ini, count in sitems(Counter(_QR130.findall(read_run_log(Path(skse_log_dir, E4X_LOGS['spid']))[0] or ''))):
        if (path := nx((p for mod in enabled_mods(profile_dir) if isf((p := Path(mo2_root, 'mods', mod, ini)))))):
            if 0 < (rules := len(_QR131.findall(path.read_text('utf-8-sig', 'replace')))) <= count:
                dead.append('{} ({}, {}/{})'.format(ini, path.parent.name, rules, rules))
    return mku(total, 'logs dead_inis', logs, dead)

def dead_rule_file(text, ids_of):
    for form in (rules := _QR132.findall(text)):
        if not (m := _QR133.fullmatch(form)) or (ids := ids_of(cfk(m, 2))) is None:
            return False
        if {(n := i16(m[1])) & 16777215, n & 4095} & ids:
            return False
    return bool(rules)

def dead_rule_files(mo2_root, profile_dir, hidden=()):
    from modops_stability import scan_formids
    mods = [Path(mo2_root, 'mods', n) for n in enabled_mods(profile_dir)]
    active = cfs(active_plugins_list(profile_dir))
    cache = {}

    def ids_of(name):
        if name not in cache:
            copies = [p for m in mods if isf((p := (m / name)))] if name in active else []
            cache[name] = None if not (found := [_try(lambda q=p: set(scan_formids(q)['new_ids']), None, Exception)
                    for p in copies]) or None in found else set().union(*found)
        return cache[name]
    def dead(p): return _try(lambda: dead_rule_file(rtext_s(p), ids_of), False, _E_OV)
    away = [(p, h) for p in map(Path, hidden) if isf((h := sfx_p(p, '.mohidden'))) and nexi(p)]
    return ([p for m in mods for p in sorted(m.glob('*_DISTR.ini')) if dead(p)], [p for p, h in away if not dead(h)])

def bodyslide_uncovered_rows(mo2_root, uncovered):
    return [{'mod': m, 'status': 'INFO' if _JEWELRY.search(m) and any((extcf(p) == '.nif' for p in grglob(Path(mo2_root, 'mods', m,
        'meshes')))) else 'WARN'} for m in uncovered]

def _ess_header(path):
    from modops_shared import parse_ess_header
    from modops_vfs_engine import SaveFormatError
    try:
        return parse_ess_header(path)
    except ValueError as exc:
        raise SaveFormatError(str(exc)) from None
_HINT_ROUTES, _TOUR_DEFECT_CLASS, _DEFECT_ROUTES = ({k: tuple(v) for k, v in vit(_LG, n)} for n in _QT8)

def _dget(m, *ks):
    for k in ks:
        if ndict(m) or ndict((m := m.get(k))):
            return {}
    return m

_CLF_TBL = _jl(
    '{"e4":[["hdt_smp","HDT_SMP","animation_spell_papyrus",null,"hdt_smp_triage"],'
    '["render_flicker","RENDER_FLICKER","render_display_config",null,"display_tune"],'
    '["tdr","DXGI_TDR_4101","render_display_config",null,"display_tune"],'
    '["audio_seq","AUDIO_SEQ","animation_spell_papyrus",null,"seq_generate"],'
    '["papyrus","PAPYRUS_STACK_DUMP","animation_spell_papyrus","conflict_patch","papyrus_script_triage"]],'
    '"xdef":{"WIDGET_CLIPPED_BY_LETTERBOX":["ui_hud_clip",null,"dialogue_hud_repair"],'
    '"WIDGET_CLIPPED_AT_EDGE":["ui_hud_clip",null,"dialogue_hud_repair"],'
    '"MISSING_MESH_MARKER":["texture_pbr_error","pgpatcher","texture_qa"]},'
    '"path":[["r",["evidence","coc_on_load"],"rejected_lines","skse_dll_failure","COC_PLUGIN_REJECTED","skse_scan",null,"blocking"],'
    '["e",["papyrus"],"unbound_scripts","animation_spell_papyrus","PAPYRUS_UNBOUND_SCRIPTS","papyrus_script_triage","conflict_patch","warning"],'
    '["g",["rule_triage"],"dead_inis","animation_spell_papyrus","DEAD_SPID_RULE_INI","spid_rule_hide",null,"warning"]],'
    '"stat":[["g","tdm","REPORTED",0,"api_errors","animation_spell_papyrus","TDM_API_ERRORS","tool_rebuild","pandora","warning"],'
    '["r","focus_qa","FAIL",1,"error","render_display_config","FOCUS_LOSS_FREEZES_THE_GAME","display_tune",null,"blocking"],'
    '["t","endurance","FAIL",0,"bad","tour_visual_defect","TOUR_ENDURANCE_FAIL","endurance_triage",null,"blocking"],'
    '["e","trp","BLK",1,"evidence","render_display_config","TRP_ERROR","trp_reconfigure",null,"blocking"],'
    '["e","skse_inactive","REPORTED",0,"inactive_lines","skse_dll_failure","SKSE_PLUGIN_INACTIVE","skse_scan",null,"warning"]]}'
)

def classify_live_failures(res, *, tour_receipt=None):
    res = as_dict(res)
    e4 = _dget((gates := _dget(res, 'log_gates')), 'e4')
    tour = tour_receipt or {}
    findings = []
    seen = set()
    shots = gseq(res, 'screenshots')

    def _b(fc, why, act='inspect', ev=(), tl=None, sev='blocking', culp=None):
        if (k := (fc, str(why), culp or '', tl or '', act)) not in seen:
            seen.add(k)
            ap_d(findings, 'failure_class severity reason culprit tool action evidence', fc, sev, str(why), culp, tl, act,
                [str(x)[:240] for x in (() if ev is None else ev if is_seq(ev) else (ev,))[:8]])
    if (dlls := list(gseq(res, 'dlls'))):
        _b('skse_dll_failure', 'DLL_DIALOG', 'skse_dll_quarantine', dlls, culp=res.get('probable_mod'))
    for k, dft, fc, tl, act in (*((k, d, 'skse_dll_failure', None, 'skse_scan') for k, d in _QT7), *_CLF_TBL['e4']):
        if geq((g := _dget(e4, k)), 'status', 'FAIL'):
            r_ = gor(g, 'reason', dft)
            _b(*(('render_display_config', r_, 'audio_triage') if k == 'audio_seq' and r_ == 'XAUDIO2_ERROR' else (fc, r_, act)), gseq(g, 'evidence'), tl)
    cmap = _dget(res, 'crash', 'mapping')
    dx = _dget(res, 'crash_diagnosis')
    culp = nx((m for m in (res.get('frozen_mod'), cmap.get('probable_mod'), _dget(res, 'triage').get('probable_mod'),
            res.get('probable_mod')) if m and m != 'unknown'))
    if geq(res, 'status', 'CRASH') or geq(dx, 'status', 'DIAGNOSED'):
        _b('crash_attribution', res.get('reason') or dx.get('exception') or 'CRASH', 'crash_quarantine' if culp else 'crash_triage', lflt(None,
                (cmap.get('via'), dx.get('module'), *gseq(dx, 'top_frames')[:3])), culp=culp)
        for h in gseq(dx, 'hints'):
            if (r := _HINT_ROUTES.get(h.get('code'))):
                _b(r[0], 'CRASH_HINT_' + h['code'], r[2], [gstr(h, 'hint')], r[1], 'warning', culp)
    for d in gseq(res, 'blocking_defects'):
        if (r := (_DEFECT_ROUTES.get((code := d.get('code'))) or _CLF_TBL['xdef'].get(code))):
            _b(r[0], code, r[2], gseq(d, 'captures'), r[1])
    if geq((cs := _dget(e4, 'community_shaders')), 'status', 'FAIL'):
        _b('render_display_config', gor(cs, 'reason', 'CS_INIT_OR_COMPILE_ERROR'), 'display_tune', (ev := gseq(cs, 'evidence')))
        if any((_PBR_RX.search(str(ln)) for ln in ev)):
            _b('texture_pbr_error', 'PBR_SHADER_ERROR', 'texture_qa', ev, 'pgpatcher')
    for c in gseq(_dget(res, 'ui_qa'), 'checks'):
        if gne(c, 'status', 'FAIL'): continue
        sh = [gor(c, 'screenshot', (nm := text_of(c.get('name'))))]
        if (rsn := text_of(c.get('reason'))) == 'LANGUAGE_FAIL' or geq(_dget(c, 'verdict', 'parts', 'language'), 'status', 'FAIL'):
            _b('cht_glyph_leak', f'UI_CHT_{nm.upper()}', 'cht_fill', sh, 'cht_fill')
        if rsn in _QT134: _b('mcm_ini_drift', rsn, 'mcm_ini_sync', sh)
        if rsn == 'MAP_VIEWPORT_BLANK_OR_HAZE': _b('render_display_config', rsn, 'display_tune', sh)
        if nm.startswith('mcm'): _b('mcm_ini_drift', f'MCM_CHECK_{nm.upper()}', 'mcm_ini_sync', [rsn or nm])
    for row in ts if is_seq((ts := tour.get('settings'))) else ():
        if is_seq(row) and lge(row, 3) and vnin(row, 1, (None, row[2])):
            _b('mcm_ini_drift', f'INI_DRIFT_{row[0]}', 'mcm_ini_sync', ['{}: want={} got={}'.format(*row[:3])], sev='warning')
    for k in _QT5:
        if gin((g := _dget(gates, k)), 'status', _QT4) and g.get('blocking'):
            _b('animation_spell_papyrus', g.get('reason') or k.upper(), 'tool_rebuild', g.get('error_lines') or g.get('blocking_lines')
                    or g.get('regressions') or (), 'pandora')
    srcs = mk('r e g t', res, e4, gates, tour)
    for sc, ks, fld, fc, why, act, tl, sev in _CLF_TBL['path']:
        if (val := _dget(srcs[sc], *ks).get(fld)): _b(fc, why, act, val, tl, sev)
    for sc, k, st, use_r, evk, fc, why, act, tl, sev in _CLF_TBL['stat']:
        g = _dget(srcs[sc], k)
        if gin(g, 'status', _QT4) and g.get('blocking') if st == 'BLK' else geq(g, 'status', st):
            _b(fc, gor(g, 'reason', why) if use_r else why, act, [gstr(g, evk)] if evk == 'error' else plk_g(gseq(g, 'inactive')[:4],
                    'line') if evk == 'inactive_lines' else gseq(g, evk), tl, sev)
    if geq((udr := _dget(gates, 'udr')), 'status', 'FAIL') or gseq(gd(res, 'deleted_records'), 'udr_winning'):
        _b('plugin_udr', 'UDR_WINNING', 'udr_undelete', gseq(udr, 'evidence'))
    if (purp := [gor2(s, 'label', 'path') for s in shots if gnum(_dget(s, 'image'), 'purple_share') > 0.01]):
        _b('texture_pbr_error', 'PURPLE_TEXTURE_SHARE', 'texture_qa', purp, 'pgpatcher')
    if gin((cht := _dget(e4, 'cs_cht')), 'status', _QT4) and gnin(cht, 'reason', _QT6):
        _b('cht_glyph_leak', gor(cht, 'reason', 'CS_CHT_ERROR'), 'fonts' if 'atlas' in str((ev_c := gseq(cht, 'evidence'))) else 'cht_fill', ev_c, 'cht_fill',
                'blocking' if geq(cht, 'status', 'FAIL') else 'warning')
    if geq((perf := _dget(res, 'perf')), 'status', 'FAIL') or gs_o(res, 'reason').startswith(_QT3):
        _b('render_display_config', perf.get('reason') or res.get('reason') or 'PERF_FLOOR_FAIL', 'c1_demote', [gs_o(perf, 'frame_time')])
    if (vfw := sorted({w for s in shots for w in gseq(_dget(s, 'image', 'visual_fidelity'), 'warnings')})):
        _b('render_display_config', 'VISUAL_FIDELITY_DRIFT', 'display_tune', vfw, None, 'warning')
    for k, v in _dget(res, 'combat_vision').items():
        if k.startswith('tpose-') and is_dict(v) and geq(v, 'status', 'FAIL'):
            _b('animation_spell_papyrus', f'COMBAT_{k.upper()}', 'tool_rebuild', [gor(v, 'reason', k)], 'pandora')
    for sid, row in (_dget(tour, 'stops') or _dget(tour, 'rows')).items():
        if ndict(row) or gnin(row, 'status', _QT2): continue
        for df in gseq(row, 'defects'):
            fc, tn, act = _TOUR_DEFECT_CLASS.get(df, _QT1)
            _b(fc, f'TOUR_{df.upper()}', act, [f'{sid}: {df}'], tn, 'blocking' if vin(row, 'status', _QT0) else 'warning',
                    mods[0] if (mods := gseq(_dget(row, 'mods'), df)) else None)
    return mk('schema status failure_classes findings', 'modops.live-diagnosis.v1', 'DEFECTS_FOUND' if findings else 'CLEAN', sorted(plks(findings,
            'failure_class')), findings)
