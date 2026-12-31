import datetime as dt, html, zipfile
from modops_shared import use_shared
use_shared(globals(), 'size_c')
from modops_sort import entry_category
from modops_vfs_engine import ordered_mods
import modops_saves
SMOKE = 0
SMOKE_FILE = REPO_ROOT / 'config/smoke-tier.json'
_cf = cfs

def _ap(p):
    return Path(_op_abspath(str(p)))

def _linked(p):
    return p.is_symlink() or p.is_junction()

def _enabled_rows(catalogue):
    return [r for r in gl(catalogue, 'entries') if is_dict(r) and gt1(r, 'enabled')]

@lru_cache(maxsize=4)
def _smoke_file(path, mtime_ns, size):
    ban(nlist((names := read_json(path)['entries'])) or not names or any((ntext(n) or not n for n in names)) or lne(cfs(names), len(names)), 'invalid names')
    return frozenset(cfs(names))

def smoke_names(catalogue=None):
    try:
        names = _smoke_file(SMOKE_FILE, (info := SMOKE_FILE.stat()).st_mtime_ns, info.st_size)
        ban(catalogue is not None and (not names <= {gcf(r, 'name') for r in catalogue['entries'] if is_dict(r) and gt1(r, 'enabled')}),
            'missing or disabled smoke entry')
        return names
    except _E_OVKTA as exc:
        _error(f'invalid smoke tier: {exc}')

def selected_entry(entry, catalogue, size):
    return gcf(entry, 'name') in smoke_names() if size == SMOKE else tier_of(entry, size_policy(catalogue)) <= size

def size_label(size):
    return 'UNVERIFIED' if is_int(size) and size > effective_verified_max() else 'AUDITED'

def parse_size(value):
    if cfeq(value, 'smoke'):
        return SMOKE
    try:
        parsed = int(value)
    except _E_TV:
        parsed = SMOKE
    ban(parsed == SMOKE, 'size must be smoke or an integer')
    return parsed

def _error(message):
    from modops import ModopsError
    raise ModopsError(message)

def size_policy(catalogue):
    if ndict((scale := gd(as_dict(catalogue), 'scale'))):
        _error('catalogue scale must be an object')
    policy = {k: scale.get(k, d) for k, d in (_QT100, _QT101, ('size_max', SIZE_MAX), _QT102)}
    if (bad := nx((f for f, v in policy.items() if nint(v)))):
        _error('scale.%s must be an integer' % bad)
    unit, base, maximum, size = policy.values()
    if unit != 500 or base != 1000 or maximum < base or (maximum - base) % unit:
        _error('scale size policy requires base 1000, unit 500 and a maximum on that ladder')
    upd_k(policy, 'size_max size', (maximum := min(maximum, SIZE_MAX)), (size := min(size, maximum)))
    if not base <= size <= maximum or (size - base) % unit:
        _error('scale.size must be a multiple of {} between {} and {}'.format(unit, base, maximum))
    return policy

def validate_tier(tier, policy, label='tier'):
    b, u, mx = gv(policy, 'size_base size_unit size_max')
    if nint(tier) or not b <= tier <= mx or (tier - b) % u:
        _error(f'{label} must be one of {b}, {b + u}, ... {mx}')
    return tier

def profile_size(ctx, policy=None):
    if (directory := ga(ctx, 'profile_dir')) is None or nisf((path := Path(directory, 'modops-size.json'))):
        return
    try: data = read_json(path)
    except _E_OV as exc: _error(f'invalid profile size state {path}: {ename(exc)}')
    if ndict(data) or gne(data, 'schema', 'modops.size.v1'):
        _error(f'invalid profile size state {path}: schema')
    return SMOKE if geq(data, 'size', 'smoke') else validate_tier(data.get('size'), policy or size_policy({}), 'saved profile size')

def _override(value, policy):
    return SMOKE if is_int(value) and value == SMOKE else validate_tier(value, policy, '--size')

def selected_size(ctx_or_args, catalogue):
    saved = profile_size(ctx_or_args, (policy := size_policy(catalogue)))
    cmd = ga(ctx_or_args, 'command')
    base = nn(saved, policy['size'])
    if (override := ga(ctx_or_args, 'size')) is None:
        return base
    chosen = _override(override, policy)
    if cmd in _QT300 and chosen != base:
        _error('{} cannot change modlist size from {} to {}; use go --size {}'.format(cmd, base, chosen, chosen))
    return chosen

def commit_go_size(ctx, catalogue, *, clock=None):
    size = selected_size(ctx, catalogue)
    write_json((path := pf(ctx, 'modops-size.json')), {'schema': 'modops.size.v1', 'size': 'smoke' if size == SMOKE else size, 'changed_at': (clock
        or (lambda: dt.datetime.now(dt.timezone.utc)))().isoformat()})
    return path

def describe_go_resize(ctx, catalogue, selected_rows, *, allow_save_loss=False):
    from modops import read_catalogue
    from modops_vfs_engine import newest_save_plugin_sets
    saved = profile_size(ctx, (policy := size_policy(catalogue)))
    after = selected_size(ctx, catalogue)
    if (before := nn(saved, policy['size'] if ga(ctx, 'profile_dir') is not None and isf(pf(ctx, 'modlist.txt')) else after)) == after:
        return mk('previous new enabled disabled', before, after, [], [])
    orig = ga(ctx, 'size')
    memo = {k: ga(ctx, k) for k in _QT23}
    try:
        ctx.size = before
        old_rows = read_catalogue(ctx)
    finally:
        ctx.size = orig
        for k, v in memo.items():
            if v is not None: setattr(ctx, k, v)
    older, current = by_cfn(old_rows), by_cfn(selected_rows)
    enabled = [r['name'] for k, r in current.items() if k not in older]
    disabled = [r['name'] for k, r in older.items() if k not in current]
    print(f'[size] explicit resize: {before} -> {after}' + (f' (UNVERIFIED: above the audited {effective_verified_max()} tier)'
        if size_label(after) == 'UNVERIFIED' else ''))
    for tag, xs in (('enable', enabled), ('disable', disabled)):
        for n in sk(xs, str.casefold): print(f'[size] {tag} {n}')
    if disabled and not allow_save_loss and modops_saves.playthrough(ctx) and (lock := resize_save_lock(old_rows, selected_rows,
            *newest_save_plugin_sets(ctx))):
        _error(f"size {after} would disable save plugins: {lock.partition(': ')[2]
                or 'unverified save headers'}; use go --size {after} --allow-save-loss to proceed")
    return mk('previous new enabled disabled', before, after, enabled, disabled)

def resize_save_lock(old_rows, new_rows, save_plugins, uncertain=(), *, allow_save_loss=False, has_saves=True):
    if not (gone := [r for r in old_rows if cfnin(r['name'], cfs(plki(new_rows, 'name')))]) or allow_save_loss or not has_saves:
        return
    return 'QUARANTINED_SAVE_LOCK: ' + jc(affected) if (affected := sorted(cfs((p for r in gone for p in gl(r,
        'plugins'))) & cfs(save_plugins))) else 'SAVE_PLUGIN_LIST_UNVERIFIED' if uncertain else None

def load_order_master_digest(masters):
    return sha256_bytes(enc_u(jn(map(cf, masters))))

def tier_of(row, policy):
    return validate_tier(row.get('tier', policy['size_base']), policy, f"{row.get('name', 'entry')}.tier")

def counts(catalogue):
    pol = size_policy(catalogue)
    return {str(t): n for t, n in sitems(Counter((tier_of(r, pol) for r in _enabled_rows(catalogue))))}

def sizes_json(catalogue, override=None):
    pol = size_policy(catalogue)
    return mk('size unit max tiers verified_max unverified', pol['size'] if override is None else _override(override, pol) or 'smoke',
        pol['size_unit'], pol['size_max'], (tiers := counts(catalogue)), effective_verified_max(),
        [int(t) for t in tiers if size_label(int(t)) == 'UNVERIFIED']) | ({'status': st} if (st := tier_status(catalogue)) else {})

def tier_status(catalogue):
    if ndict((raw := gd(as_dict(gd(as_dict(catalogue), 'scale')), 'tier_status'))):
        _error('scale.tier_status must be an object')
    policy = size_policy(catalogue)
    res = {}
    for key, val in raw.items():
        if not (is_text(key) and key.isdecimal()) or val not in TIER_STATES:
            _error(f'scale.tier_status.{key} must be VERIFIED or UNVERIFIED')
        validate_tier(int(key), policy, f'scale.tier_status.{key}')
        res[str(int(key))] = val
    return dict(sk(res.items(), lambda i: vi(i, 0)))

def assign_tier(existing, additions, row, batch, policy):
    lbl = f"{row.get('name', 'entry')}.tier"
    if (direct := row.get('tier', batch.get('tier'))) is not None:
        return validate_tier(direct, policy, lbl)
    enabled = [e for e in existing + additions if gt1(e, 'enabled')]
    highest = max((tier_of(e, policy) for e in enabled), default=policy['size_base'])
    return validate_tier(highest if sum((tier_of(e, policy) <= highest for e in enabled)) < highest else highest + policy['size_unit'], policy, lbl)

def assign_batch_tiers(existing, batch, policy, *, baseline=(), reporter=print):
    rows = gt(batch, 'entries')
    base = policy['size_base']

    def refs(row):
        return [cf(r) for k in _QT21 for r in gt(row, k)]
    names = {cfn(r): i for i, r in enumerate(rows) if is_dict(r) and gt_s(r, 'name')}
    existing_by_name = {cfn(r): r for r in existing if is_dict(r) and gt_s(r, 'name')}
    pinned = {ref for e in existing if is_dict(e) and tier_of(e, policy) == base for ref in refs(e)} | cfs((gs_o(i,
            'name') if is_dict(i) else str(i) for i in baseline))
    order = []
    states = {}

    def visit(i):
        if geq(states, i, 2):
            return
        if geq(states, i, 1):
            _error('cyclic batch dependencies prevent safe tier assignment')
        states[i] = 1
        for ref in refs(rows[i]) if is_dict(rows[i]) else ():
            if (ch := names.get(ref)) is not None and ch != i:
                visit(ch)
        states[i] = 2
        order.append(i)
    for idx in range(len(rows)):
        visit(idx)
    virtual = []
    assigned = {}
    explicit_high = base
    for i in order:
        if ndict((row := rows[i])) or ntext((name := gnm(row))):
            continue
        direct = row.get('tier', batch.get('tier'))
        if (adjusted := validate_tier(max([(natural := assign_tier(existing, virtual, row, batch, policy))] + [assigned[names[k]] if gin(names, k,
                assigned) else tier_of(existing_by_name[k], policy) for k in refs(row) if gin(names, k, assigned) or k in existing_by_name]), policy,
                name + '.tier')) > natural and reporter:
            reporter('[grow] raised tier for {}: {} -> {} (requires/patch target must exist at the same size)'.format(name, natural, adjusted))
        if direct is not None and adjusted > explicit_high:
            explicit_high = adjusted
        elif direct is None and natural >= explicit_high > base and reporter:
            reporter('[grow] auto tier for {} follows prior explicit higher tier {}'.format(name, explicit_high))
        if cfin(name, pinned) and adjusted != base:
            _error('baseline/size-1000 dependency {} cannot be at tier {}'.format(name, adjusted))
        assigned[i] = adjusted
        ap_d(virtual, 'name tier enabled', name, adjusted, True)
    return assigned

def future_size_entries(ctx, catalogue):
    import fnmatch, modops
    size_policy(catalogue)
    chosen = selected_size(ctx, catalogue)
    kd = gl(getattr(ctx, 'rules', {}) or {}, 'keep_disabled')
    rt = modops.runtime_tuple(modops.RUNTIME)
    out = []
    for row in _enabled_rows(catalogue):
        if selected_entry(row, catalogue, chosen):
            continue
        if ntext((name := gnm(row))) or (gok(row, 'supported_runtimes') and modops.RUNTIME not in row['supported_runtimes']):
            continue
        if row.get('min_runtime') and rt < modops.runtime_tuple(row['min_runtime']) or (row.get('max_runtime')
            and rt > modops.runtime_tuple(row['max_runtime'])):
            continue
        if any((is_dict(x) and 'mod_glob' in x and fnmatch.fnmatch(cf(name), cfk(x, 'mod_glob')) for x in kd)):
            continue
        out.append(row)
    return out

def cumulative_rows(catalogue, size):
    if size == SMOKE:
        sn = smoke_names()
        return [r for r in _enabled_rows(catalogue) if gcf(r, 'name') in sn]
    pol = size_policy(catalogue)
    return [r for r in _enabled_rows(catalogue) if tier_of(r, pol) <= size]

def _tier_memo(saved=None):
    import modops, modops_stability as st
    if saved is not None:
        for mod, name, fn in saved:
            setattr(mod, name, fn)
        return
    saved = [(st, n, getattr(st, n)) for n in _QT22] + [(modops, 'requires_install', modops.requires_install)]

    def pk(p=None, **kw):
        return str(p if p is not None else nx(iter(kw.values())))
    for (mod, name, fn), key in zip(saved, (pk, pk, pk, pk, lambda m, g, mods: (str(m), str(g), tuple(mods)), lambda c, r, **_: (id(c), gs_s(r, 'name')))):

        def once(*a, _fn=fn, _key=key, _memo={}, **kw):
            if (k := (_key(*a, **kw), tuple(sorted(((x, str(y)) for x, y in kw.items()))))) not in _memo:
                _memo[k] = _fn(*a, **kw)
            return dict(_c0) if is_dict((_c0 := _memo[k])) else _c0
        setattr(mod, name, once)
    return saved

def tier_budget_table(catalogue, *, ctx=None, reporter=None, max_size=None, prepare=None):
    from modops import plugin_budget, plugin_budget_policy
    size_policy(catalogue)
    full_lim = (bp := plugin_budget_policy(catalogue))['hard_full'] - bp['reserve_full']
    light_lim = bp['light']
    tiers = [SMOKE] if max_size == SMOKE else sorted({int(t) for t in counts(catalogue) if max_size is None
        or int(t) <= max_size} | ({max_size} if max_size not in (None, SMOKE) else set()))
    result = []
    saved = _tier_memo()
    try:
        budgets = [(sz, (rows := (prepare(cumulative_rows(catalogue, sz)) if prepare is not None else cumulative_rows(catalogue, sz))), plugin_budget(rows,
            ctx)) for sz in tiers]
    finally:
        _tier_memo(saved)
    for sz, rows, b in budgets:
        row['over'] = vgt((row := mk('size entries full light full_limit light_limit provisional plugins_unscanned', sz, len(rows), b['full'], b['light'],
            full_lim, light_lim, lg(b, 'provisional_plugins'), sum((gb(r, 'plugins_unscanned') for r in rows)))), 'full', full_lim) or vgt(row, 'light',
            light_lim)
        result.append(row)
        if reporter is not None:
            reporter('[size] {}: {} entries; full {}/{}, light {}/{}'.format(sz, row['entries'], row['full'], full_lim, row['light'],
                light_lim) + (' OVER_CAPACITY' if row['over'] else '') + (' UNVERIFIED' if size_label(sz) == 'UNVERIFIED' else ''))
    return result
TIER_EXPANSION_FILE = REPO_ROOT / 'config/tier-expansion.json'

def tier_expansion_readiness(catalogue, target_tier, *, policy_path=None, evidence=None, ctx=None, budget_row=None):
    validate_tier(target_tier, (policy := size_policy(catalogue)), 'target_tier')
    path = Path(policy_path or TIER_EXPANSION_FILE)
    try:
        ban(ndict((cfg := read_json(path))), 'policy must be an object')
        step, raw_ver, raw_st, raw_gates, full_cap, light_cap, ref_cap, raw_esl = gv(cfg,
                'max_tier_step verified_tiers staged_targets required_live_gates max_full_plugins max_light_plugins max_ref_handles esl_bias_min_pct')
        ban(vne(cfg, 'schema', 'modops.tier-expansion.v1') or any((nint(v) or v < 1 for v in (step, full_cap, light_cap,
                ref_cap))) or any((not is_list(ls) or any((nint(v) or v < 1 for v in ls)) for ls in (raw_ver, raw_st))) or (not raw_st)
                or (not is_list(raw_gates)) or (not raw_gates) or any((ntext(g) or not g.strip() for g in raw_gates)) or (not _num(raw_esl))
                or (not math.isfinite((esl_min := float(raw_esl)))) or (not 0.0 <= esl_min <= 100.0), 'schema, types or limits')
        verified = set(raw_ver)
        gates = list(raw_gates)
    except _E_OVKTA as exc:
        _error('invalid tier expansion policy {}: {}'.format(path, exc))
    if ndict((ev := nn(evidence, {}))):
        _error('tier expansion evidence must be an object')
    rows = cumulative_rows(catalogue, target_tier)
    delta = [r for r in rows if tier_of(r, policy) == target_tier]
    names = cfs((gs_o(r, 'name') for r in rows))
    missing = sk({f'{gnm(r)} -> {t}' for r in rows for k in _QT21 for t in gseq(r, k) if cf(t) not in names}, str.casefold)
    esl = r2(100.0 * sum((not (ps := gseq(r, 'plugins')) or gis(r, 'light') or (gnf(r, 'light') and all((cf_end(str(p),
            '.esl') for p in ps))) for r in delta)) / len(delta)) if delta else None
    budget = budget_row if budget_row is not None else tier_budget_table(catalogue, ctx=ctx, max_size=target_tier)[-1]
    st_map = tier_status(catalogue)
    refs = ev.get('ref_handles')
    blockers = [n for n, bad in (('plugin_budget', budget['over'] or vgt(budget, 'full', full_cap) or vgt(budget, 'light', light_cap)),
            ('missing_dependencies', bool(missing)), ('esl_bias', esl is not None and esl < esl_min), ('ref_handles',
            refs is not None and (nint(refs) or refs < 0 or refs >= ref_cap)), ('staging', target_tier > VERIFIED_MAX and (step != policy['size_unit']
            or target_tier not in raw_st or any((t not in verified and gne(st_map, str(t), 'VERIFIED') for t in range(VERIFIED_MAX, target_tier,
            step)))))) if bad]
    open_gates = [g for g in gates if gne(ev, g, 'PASS')]
    return mk('schema target_tier status esl_bias_pct missing_dependencies open_gates blockers budget caps', 'modops.tier-readiness.v1', target_tier,
            'BLOCKED' if blockers else 'UNVERIFIED' if open_gates else 'READY', esl, missing, open_gates, blockers, budget, {'full': full_cap,
            'light': light_cap})

def _journal(path, obj):
    arb_d(path, enc_u(_jdumps(obj, sort_keys=True, indent=1)))

def validate_unit(u):
    if ndict(u):
        return ['SCHEMA_INVALID:unit']
    rm = (_c0 := u.get)('replaces_mods')
    ok = mk('schema unit_id tier wave_index replaces_mods adds_entries save_safe rollback_snapshot_required', geq(u, 'schema', RENEWAL_SCHEMA),
            is_text(_c0('unit_id')) and bool(_UNIT_ID.fullmatch(u['unit_id'])), is_int(_c0('tier')) and vge(u, 'tier', 1000) and (u['tier'] % TIER_STEP == 0),
            is_int(_c0('wave_index')) and 1 <= u['wave_index'] <= MAX_WAVES_PER_TIER, is_list(rm) and all((is_text(x) and x for x in rm)),
            is_list(_c0('adds_entries')), is_bool(_c0('save_safe')), gis(u, 'rollback_snapshot_required'))
    return [f'SCHEMA_INVALID:{k}' for k in UNIT_KEYS if nv(ok, k)] + [f'SCHEMA_UNKNOWN_KEY:{k}' for k in sorted(set(u) - set(UNIT_KEYS))]

def validate_waves(units):
    errors = [f"{(u.get('unit_id', '?') if is_dict(u) else '?')}:{e}" for u in units for e in validate_unit(u)]
    ids = Counter(plki((good := [u for u in units if not validate_unit(u)]), 'unit_id'))
    waves = Counter((gv(u, 'tier wave_index') for u in good))
    return errors + [f'DUPLICATE_UNIT:{k}' for k, n in ids.items() if n > 1] + ['DUPLICATE_WAVE:{}:{}'.format(t, w) for (t, w), n in waves.items() if n > 1]

def tree_digest(root):
    root = Path(root)
    h = _h256()
    for p in sk(grglob(root), lambda q: relp(q, root)):
        ban(_linked(p), f'STORE_LINK_REFUSED: {p}')
        ban(isf(p) and p.stat().st_nlink > 1, f'STORE_HARDLINK_REFUSED: {p}')
        if isf(p):
            h.update(enc_u(relp(p, root)) + b'\x00' + bytes.fromhex(hash_file(p)))
    return h.hexdigest()

def safe_extract(archive, dest, *, max_bytes=MAX_ARCHIVE_BYTES, max_files=MAX_ARCHIVE_FILES):
    (dest := Path(dest)).mkdir(parents=True)
    root = dest.resolve()
    try:
        with zipfile.ZipFile(archive) as zf:
            ban(lgt((infos := zf.infolist()), max_files) or (written := sum(map(ag('file_size'), infos))) > max_bytes, 'ARCHIVE_CAP_EXCEEDED')
            for info in infos:
                out = root.joinpath(*(parts := excl(sp_s(sl(info.filename)), _QT20))).resolve()
                ban(info.filename[:1] in '/\\' or any((':' in x for x in parts)) or (not parts) or stat.S_ISLNK(info.external_attr >> 16)
                        or (not out.is_relative_to(root)), f'ARCHIVE_MEMBER_REFUSED: {info.filename!r}')
                if isd(info):
                    mkdirs(out)
                else:
                    mkdirp(out)
                    with zf.open(info) as src, open(out, 'xb') as dst:
                        shutil.copyfileobj(src, dst)
    except BaseException:
        rm_tree(dest)
        raise
    return {'files': len(infos), 'bytes': written}

def save_lock_check(save_masters, new_plugins, *, allow_save_loss=False):
    return mk('status missing load_order_master_digest', 'SAVE_PLUGIN_LIST_UNVERIFIED', None,
            None) if save_masters is None else mk('status missing load_order_master_digest', 'QUARANTINED_SAVE_LOCK' if (missing := cf_excl(save_masters,
            cfs(new_plugins))) and (not allow_save_loss) else 'PASS', missing, load_order_master_digest(save_masters))

def plugin_facts(data):
    try:
        ban(data[:4] != b'TES4', 'PLUGIN_NOT_TES4')
        flags = u32(data, 8)
        pos = 24 + u32(data, 4)
        ids = set()
        while lgt(data, pos):
            if data[pos:pos + 4] == b'GRUP':
                pos += 24
            else:
                ids.add(u32(data, pos + 12))
                pos += 24 + u32(data, pos + 4)
    except struct.error:
        raise ValueError('PLUGIN_TRUNCATED') from None
    ban(lne(data, pos), 'PLUGIN_TRUNCATED')
    return (bool(flags & ESL_FLAG), frozenset(ids))

def own_records(data):
    from modops_vfs_engine import read_tes4
    light, ids = plugin_facts(data)
    masters = vl(read_tes4(io.BytesIO(data), len(data)), 'masters')
    return (light, frozenset((i & 16777215 for i in ids if i >> 24 >= masters)))

def plugin_invariance_gate(before, after, *, save_mode):
    if save_mode not in SAVE_MODES:
        return {'status': 'SAVE_MODE_INVALID', 'changed': None}
    old, new = ({cf(k): v for k, v in d.items()} for d in (before, after))
    try:
        changed = sorted((n for n in old if n not in new or (vne(old, n, new[n]) and (not (veq((w := own_records(old[n])), 0,
                (nw := own_records(new[n]))[0]) and vle(w, 1, nw[1]))))))
    except ValueError as exc:
        return mk('status changed reason', 'PLUGIN_UNREADABLE', None, str(exc))
    return {'status': 'BLOCKED_ACTIVE_SAVE', 'changed': changed} if changed and save_mode == 'active_save' else mk('status changed requires', 'PASS', changed,
            save_mode if changed else None)

def snapshot_profile(profile_dir, overwrite_dir, snap_root, unit_id):
    tmp = Path(snap_root, f'.incoming-{unit_id}')
    manifest = {}
    if exi((final := Path(snap_root, unit_id))):
        raise FileExistsError(f'SNAPSHOT_EXISTS: {final}')
    rm_tree(tmp)
    tmp.mkdir(parents=True)
    for name in SNAPSHOT_FILES:
        if isf((src := Path(profile_dir, name))):
            shutil.copy2(src, tmp / name)
        manifest[name] = hash_file(tmp / name) if isf(src) else None
    if isd(overwrite_dir):
        shutil.copytree(overwrite_dir, tmp / 'overwrite', symlinks=True)
    manifest['overwrite'] = tree_digest(tmp / 'overwrite') if isd(tmp / 'overwrite') else None
    _journal(tmp / 'manifest.json', {'schema': 'modops.renewal-snapshot.v1', 'files': manifest})
    os.replace(tmp, final)
    return str(final)

def restore_profile_snapshot(snapshot, profile_dir, overwrite_dir):
    files = doc.get('files') if is_dict((doc := read_json_or((snap := Path(snapshot)) / 'manifest.json'))) else None
    real = {n: hash_file(snap / n) if isf(snap / n) else None for n in SNAPSHOT_FILES}
    real['overwrite'] = tree_digest(_c0) if isd((_c0 := (snap / 'overwrite'))) else None
    if files != real:
        raise RuntimeError(f'SNAPSHOT_CORRUPT: {snap}')
    if (stage := (overwrite_dir and sfx_p(Path(overwrite_dir), '.restore'))):
        _rmtree(stage)
    if stage and real['overwrite']:
        shutil.copytree(_c0, stage)
    for name in SNAPSHOT_FILES:
        for p in filter(exi, ((dest := Path(profile_dir, name)), (tmp := Path(profile_dir, name + '.restore')))):
            p.chmod(438)
        if real[name]:
            shutil.copy2(snap / name, tmp)
            os.replace(tmp, dest)
        else:
            unlink_ok(dest)
    if stage:
        _rmtree(overwrite_dir)
    if stage and real['overwrite']:
        os.replace(stage, overwrite_dir)

def _quarantine(state_dir, rec, reason):
    doc = read_json_or(path) if exi((path := Path(state_dir, QUARANTINE_FILE))) else {'schema': QUARANTINE_SCHEMA, 'units': []}
    if ndict(doc) or gne(doc, 'schema', QUARANTINE_SCHEMA):
        raise RuntimeError(f'QUARANTINE_FILE_CORRUPT: {path}')
    vapp(doc, 'units', pick_g(rec, _QT19) | {'reason': reason})
    _journal(path, doc)
    return st_r('QUARANTINED', reason, unit_id=rec.get('unit_id'))

def run_renewal_unit(unit, stages, state_dir, *, save_masters, new_plugins, snapshot, invariance, allow_save_loss=False):
    if (errors := validate_unit(unit)):
        return {'status': 'SCHEMA_INVALID', 'errors': errors}
    if exi((journal := Path(state_dir, f"renewal-{unit['unit_id']}.journal.json"))):
        raise RuntimeError(f'RENEWAL_JOURNAL_PENDING: {journal}')
    rec = mk('schema stage attempt done', JOURNAL_SCHEMA, 'R0', 0, []) | pick_k(unit, _QT18)
    if vne((lock := save_lock_check(save_masters(), new_plugins, allow_save_loss=allow_save_loss)), 'status', 'PASS'):
        return _quarantine(state_dir, rec, lock['status'])
    try:
        rec['snapshot'] = snapshot()
    except _E_OV as exc:
        return _quarantine(state_dir, rec, f'SNAPSHOT_FAILED:{ename(exc)}')
    rec['lock'] = lock['load_order_master_digest']
    i = 0
    while lgt(STAGES, i):
        stage = rec['stage'] = STAGES[i]
        _journal(journal, rec)
        block = None
        if stage == 'R7' and vne(save_lock_check(save_masters(), new_plugins, allow_save_loss=allow_save_loss), 'load_order_master_digest', rec['lock']):
            block = 'SAVE_LOCK_DRIFT'
        elif stage == 'R7' and gne((inv := (invariance() or {})), 'status', 'PASS'):
            block = f"PLUGIN_INVARIANCE_{inv.get('status')}"
        try:
            ok = not block and stages[stage]() is True
            err = ''
        except Exception as exc:
            ok = False
            err = ':{}: {}'.format(ename(exc), exc)
        if ok:
            vapp(rec, 'done', stage)
            i += 1
        elif not block and stage in RETRYABLE and vlt(rec, 'attempt', MAX_WAVE_RETRIES):
            rec['attempt'], rec['done'], i = (rec['attempt'] + 1, rec['done'][:2], 2)
        else:
            stages['rollback'](dict(rec))
            journal.unlink()
            return _quarantine(state_dir, rec, block or f'{stage}_FAILED{err}')
    journal.unlink()
    return {'status': 'PROMOTED', 'unit_id': unit['unit_id'], 'attempts': rec['attempt'] + 1}

def reconcile_renewal_journals(state_dir, rollback):
    out = []
    for journal in sorted(pglob(state_dir, 'renewal-*.journal.json')):
        if ndict((rec := read_json_or(journal))) or gne(rec, 'schema', JOURNAL_SCHEMA):
            raise RuntimeError(f'RENEWAL_JOURNAL_CORRUPT: {journal}')
        if 'R7' in gt(rec, 'done'):
            for p in (*pglob(state_dir, f"renew-{(_c0 := rec['unit_id'])}-*"), *(Path(state_dir, '.{}-{}.json'.format(k, _c0)) for k in _QT1003)):
                _rmtree(p) if isd(p) else unlink_ok(p)
            ap_d(out, 'status unit_id', 'PROMOTED', _c0)
        else:
            rollback(rec)
            out.append(_quarantine(state_dir, rec, f"INTERRUPTED_AT_{rec.get('stage')}"))
        journal.unlink()
    return out

def _num(v):
    return is_num(v) and nis(v, bool)

def _eq(r, **want):
    return all((type(r.get(k)) is type(v) and geq(r, k, v) for k, v in want.items()))

def _le(r, **cap):
    return all((_num(r.get(k)) and vle(r, k, v) for k, v in cap.items()))

def _world_ok(r):
    return _eq(r, schema='modops.worldqa.v5', status='PASS', crashed=False) and _eq(gmap(r, 'save_check'), status='PASS')

def _c1_ok(r):
    fg_ok = gno(r, 'fg_ab') or _eq(r, fg_rollback=True, selected_fg=False) or _le(r['fg_ab'], worst=1.25)
    vistas = gad(r, 'vistas')
    return _eq(r, schema='modops.c1.v1') and fg_ok and all(_num(g2(vistas, v, k)) and g2(vistas, v, k) >= 30.0 for v in _QT17 for k in ('median_fps',
            'p1_low_fps'))

def _plugins_ok(r, rd):
    if 'deleted_records' in r:
        return _eq(r, unresolved_formids=0, deleted_records='GATE_OK') and gin(r, 'status', _QT16)
    dr = rd('modops-deleted-records.json')
    return gin(r, 'status', _QT16) and gin(dr, 'status', _QT15) and geq(dr, 'unresolved_form_ids', {})
RECEIPT_GATES = (
    ('P-1', 'modops-capacity.json', lambda r, rd: _eq(r, schema='modops.capacity.v1', over_capacity=False)
        and (r['provisional'] if 'provisional' in r else len(sub2(r, 'budget_measurement', 'provisional_plugins'))) == 0
        and _le(r.get('counts', r), full=244, light=3800)
        and _num((h := r['reference_handles'] if 'reference_handles' in r else rd('modops-refcount.json').get('spec_count'))) and h <= 799999),
    ('P-1', 'modops-plugincheck.json', _plugins_ok), ('P-2', 'modops-verify.json', lambda r,
    rd: gin(r, 'schema', _QT14) and _eq(r, result='VERIFY_PASS', game_closed=True, profile_restored=True) and (_eq(r, launch_attempts=1) or (_eq(r,
    launch_attempts=2) and geq(gmap(r, 'retry'), 'reason', 'KDATALOADED_STALL')))), ('P-2', 'modops-done.json', lambda r, rd: _eq(r,
    schema='modops.done.v1', status='DONE') and (r['open_rows'] if 'open_rows' in r else by_vne(r['rows'], 'status',
    'DONE')) == [] and gis(rd('modops-finalscan.json'), 'ok')), ('P-3', 'modops-c1.json', lambda r, rd: _c1_ok(r) and r.get('status',
    'PASS') == 'PASS'), ('P-3', 'modops-readback.json', lambda r, rd: _eq(r, status='PASS') and r.get('differences',
    r.get('unexpected_overwrite')) == []), ('P-4', 'modops-world.json', lambda r, rd: _world_ok(r)))

def verify_tier_promotion_receipts(profile_dir, target_tier, *, verified_max, catalogue_sha256):
    failed = [] if is_int(target_tier) and is_int(verified_max) and (target_tier > verified_max) and ((target_tier - verified_max) % TIER_STEP == 0) else ['TIER_STEP']
    failed += [] if is_text(catalogue_sha256) and _HEX64.fullmatch(catalogue_sha256) else ['CATALOGUE_SHA256']
    def rd(name): return read_json_dict(Path(profile_dir, name))
    for pid, name, ok in RECEIPT_GATES:
        r = read_json_or(Path(profile_dir, name))
        try:
            good = is_dict(r) and (r['size'] if 'size' in r else rd('modops-size.json').get('size')) == target_tier and (r.get('catalogue_sha256',
                catalogue_sha256) == catalogue_sha256) and ok(r, rd) is True
        except _E_OVKTA: good = False
        if not good: failed.append(f'{pid}:{name}')
    return mk('status failed verified_max', 'FAIL' if failed else 'PASS', failed, verified_max if failed else target_tier)

def gate(cand, runtime=RUNTIME):
    return 'BLOCKED_RUNTIME_INCOMPAT' if cand.get('dll') and runtime not in gt(cand, 'runtimes') else None if gis(cand, 'pin_verified') and gnf(cand,
        'contents_known') else 'BLOCKED_UNVERIFIED_SOURCE'

def score(cand, current_id=None):
    qt = gi0(cand, 'quality_tier')
    return W_QUALITY * (4 if qt == 4 else min(3, max(0, qt))) + round(W_CHT * min(1.0, max(0.0, float(g0(cand, 'cht_coverage'))))) + W_ESL * gb(cand,
        'esl') + W_SUPERSEDE * (current_id in gt(cand, 'supersedes')) + W_DEFECT * gi0(cand, 'known_defects') + W_SLOT * gi0(cand, 'full_slots')

def rank(cand, current_id=None):
    qt = gi0(cand, 'quality_tier')
    return (score(cand, current_id) + W_QUALITY * (qt > 4), max(3, qt))

@lru_cache(maxsize=4096)
def _stems(text):
    return frozenset((w.rstrip('s') for w in _QR105.findall(cfo(text))))

@lru_cache(maxsize=4096)
def subject(name):
    return (toks := _stems(name)) - _GENERIC or toks - {'old', 'new'}

def content_class(name):
    return {cf(w).rstrip('s') for w in _CLASS.findall(text_of(name))}

def same_subject(old, name, summary=''):
    addon = _QR106.search('{} {} {}'.format(old, name, summary))
    o = subject(old)
    n = _stems(name)
    ns = subject(name)
    return bool(not addon and content_class(old) == content_class(name) and o & n and llt(o, 2 * len(o & (n | _stems(summary)))) and (o <= _GENERIC
        or llt(ns, 2 * len(o & ns))))

def res_fits(tex, old_name, new_text):

    def tier(s):
        return max((int(k or int(px) // 1024) for k, px in _RES.findall(text_of(s))), default=0)
    cap = _QT1004.get(tex, 8)
    cur = tier(old_name)
    return (not (nxt := tier(new_text)) or nxt <= cap) and (not (cur <= cap and 0 < nxt < cur))

def repick(entries, files, contents, tier):
    from modops_add import FOREIGN, MAIN, foreign, manifest_paths
    from modops_sources import _ADDON_MAIN, wrong_build
    entries = [e for e in entries if e.get('kind', 'nexus') == 'nexus']
    cap = _QT1005.get(tier, 4)
    picks = {}
    taken = {(gmid(e), gfid(e)) for e in entries}
    single = {m for m, n in Counter((gmid(e) for e in entries)).items() if n == 1}
    def parse(f):
        words = _QR107.findall(cf(_QR2000.sub(' ', _RES.sub(' ', (name := html.unescape(gs_o(f, 'name')))))))
        return (max((int(k or int(px) // 1024) for k, px in _RES.findall(name)), default=0), {*words} - _EDITION)
    def plain(f): return {w for w in parse(f)[1] if nfm(FOREIGN, w)}
    def is_part(f): return _QR108.search(gs_s(f, 'name'))
    def add(e, f, code, purpose, gain):
        picks.setdefault((e['modid'], f['fileId']), mkd('name modid old_fileid fileid file_name file_version size_bytes code kind purpose gain', e['name'],
                e['modid'], e['fileid'], f['fileId'], f['name'], f.get('version'), f.get('sizeInBytes'), code, 'repick' if code == 'LOWRES' else 'fix', purpose, gain))
    for e in entries:
        if (cur := nx((f for f in gseq(files, gmid(e)) if geq(f, 'fileId', gfid(e))))) is None: continue
        res, words = parse(cur)
        name = gs_s(cur, 'name')
        old = gs_s(cur, 'category').upper() in _QT13
        mains = [f for f in files[e['modid']] if gs_s(f, 'category').upper() in MAIN and (e['modid'], f['fileId']) not in taken
                and foreign(gnm(f)) <= foreign(name) and wrong_build(f) <= wrong_build(cur)]
        cur_sz = int(cur.get('sizeInBytes') or e.get('size_bytes') or 0)
        same = [(er, gi0(f, 'date'), f) for f in mains for r, w in [parse(f)]
                for er in [3 if tier == '4K' and res in _QT109 and r == 0 and cur_sz > 0 and gi0(f, 'sizeInBytes') >= 1.25 * cur_sz else r]
                if w == words and res <= er <= max(cap, res)]
        top = [t for t in same if (vgt(t, 1, gi0(cur, 'date')) if old else t[0] > res > 0) and (not res or veq(t, 0, max(plki(same, 0))))]
        if lgt(top, 1): top = [t for t in top if _RES.findall(gs_s(t[2], 'name')) == _RES.findall(name)]
        if leq((twin := [f for f in mains if plain(f) == plain(cur) and (foreign(gnm(f)) < foreign(name) or wrong_build(f) < wrong_build(cur))]), 1):
            add(e, twin[0], *(('FOREIGN', f'取代外語版檔案「{name}」', 80) if foreign(name) else ('WRONG_BUILD', f'目前的「{name}」是給其他遊戲版本用的', 95)))
        elif leq(top, 1):
            if old: add(e, sub2(top, 0, 2), 'OUTDATED', f"目前的檔案 {gstr(cur, 'version')} 已被作者標示為舊版", 10)
            elif ng(e, 'variants'):
                add(e, sub2(top, 0, 2), 'LOWRES', f'提高材質解析度：{res}K → {(top_k := 4 if sub2(top, 0, 0) == 3 else sub2(top, 0, 0))}K', top_k / res)
        elif vin(e, 'modid', single) and _ADDON_MAIN.search(name) and nrx(_QR110, name) and nrx(_ADDON_MAIN, e['name']):
            whole = lflt(is_part, mains) if is_part(cur) else [f for f in mains if nrx(_ADDON_MAIN, gs_s(f, 'name'))]
            for f in whole if is_part(cur) or leq(whole, 1) else ():
                add(e, f, 'ADDON_ONLY', f'目前只裝了附加檔「{name}」，缺少這個主檔', 90)
    plugins = {fid: paths and manifest_paths(paths)['plugins'] for fid, paths in (
        contents([(p['modid'], fid) for p in picks.values() for fid in dict.fromkeys(gv(p, 'old_fileid fileid'))]) if picks else {}).items()}
    out = [p for p in picks.values() if '?' not in ((o := plugins.get(p['old_fileid'], '?')), (n := plugins.get(p['fileid'], '?')))
        and (veq(p, 'code', 'ADDON_ONLY') or None in (o, n) or cfs(o) == cfs(n) or (veq(p, 'code', 'OUTDATED') and cfs(o) < cfs(n)))]
    for p in out:
        old = plugins[p['old_fileid']]
        new = plugins[p['fileid']]
        upd_k(p, 'plugins added', new if veq(p, 'code', 'ADDON_ONLY') or old is not None else None, cf_excl(new or (), cfs(nn(old, new))))
    return out

def classify_unavailable(entry):
    keys = {str(k): og(v, 'fileid', v) for k, v in gmit(entry, 'variants')}
    tags = [tuple(_RES.findall(k)) for k in keys]
    return 'SINGLE_FILE' if llt(set(keys.values()), 2) else ('CONTENT_CHOICE' if llt(set(tags),
        len(tags)) else 'UNKNOWN_RESOLUTION') if any(tags) else 'UNKNOWN_RESOLUTION' if _QR111.search(j1(keys)) else 'CONTENT_CHOICE'

def dir_matches_cand(d, c):
    if nisd(d):
        return False
    if nsw(gs_o(c, 'id'), 'nx-') or nint((mid := gmid(c))):
        return True
    meta = meta_ids(d)
    rec = read_json_or(d / '.modops-install.json') or {}
    rm, rf = (rec.get(k) or meta.get(k) for k in _QT11)
    return rm == mid and (not (fid := gfid(c)) or rf == fid)

def stale_round(rows, old, path):
    doc = path and read_json_or(path) or {}
    seen = Counter()
    now = int(time.time())
    scan = gd(doc, 'checked')
    found = gt(doc, 'found')
    order = sk((t for t in rows if vin(t[1], 'modid', found) or now - g0(scan, str(sub2(t, 1, 'modid'))) > PAGE_FRESH), lambda t: (not old(t[1]), g0(scan,
        str(sub2(t, 1, 'modid'))), t[0]))
    return [t for _, t in sk(((vnin(t[1], 'modid', found) and (seen.update([t[2]]) or seen[t[2]]), t) for t in order), ig(0))][:STALE_PER_RUN]

def pin_nexus_md5(slots, cached, **net):
    from modops_sources import _batched
    todo = [(c, hash_file(p, 'md5')) for s in slots.values() for c in s['candidates'] if vne(c, 'id', s['current']) and gfid(c) and (not gor2(c, 'sha256',
        'md5')) and (p := cached(gmid(c), c['fileid']))]
    hits = _batched([*{d for _, d in todo}], None, lambda j, d: 'h%s:fileHash(md5:"%s"){gameId modFile{modId fileId}}' % (j, d), lambda res, j: glist(res,
        f'h{j}'), key=str, **net)
    for c, d in todo:
        if any(((gs_s(h, 'gameId'), gs_s(f, 'modId'), gs_s(f, 'fileId')) == ('1704', vs(c, 'modid'), vs(c, 'fileid')) for h in gt(hits,
            d) if (f := h.get('modFile')))):
            c['md5'] = d

def score_slot_candidates(slot, runtime=RUNTIME):
    ban(lne(plks((rows := [mk('id score rank gate save_safe', c['id'], score(c, slot.get('current')), rank(c, slot.get('current')), gate(c, runtime),
        gis(c, 'save_safe')) for c in slot['candidates']]), 'id'), len(rows)), 'duplicate candidate id in slot')
    return sk(rows, lambda r: (*(-x for x in r['rank']), r['id']))

def soft_dependencies(files):
    from modops_vfs_engine import pex_strings
    refs = {}
    for path, data in sitems(files):
        if (key := slcf(str(path))).endswith('.pex'):
            strings = pex_strings(data)
            names = [x for x in strings if PLUGIN_NAME.fullmatch(x.encode('cp1252', 'replace'))] if any((cfeq(x,
                'getformfromfile') for x in strings)) else []
        elif key.startswith('skse/plugins/'):
            names = [m.decode('cp1252') for m in PLUGIN_NAME.findall(data)]
        else:
            continue
        for name in smap(scf, names):
            push(refs, name, str(path))
    return refs

def plan_slot_renewals(slots, runtime=RUNTIME, soft_refs=None):

    def keys(slot, cid):
        c = next((c for c in slot['candidates'] if veq(c, 'id', cid)), {})
        return {cid, f"m:{gor(c, 'modid', cid)}", f"r:{cf(gor(c, 'repo', cid))}"}
    plan = {}
    held = {n: keys(s, s.get('current')) for n, s in slots.items()}
    for name in sorted(slots):
        slot = slots[name]
        ranked = score_slot_candidates(slot, runtime)
        cmap = by_k(slot['candidates'], 'id')
        bar = cur['rank'] if (cur := nx((r for r in ranked if veq(r, 'id', slot.get('current'))))) and vno(cur, 'gate') else (-math.inf,)
        top = nx((r for r in ranked if r is not cur))
        taken = set().union(*(k for n, k in held.items() if n != name))
        free = [r for r in ranked if r is not cur and (not keys(slot, r['id']) & taken)]
        if (best := nx((r for r in free if vno(r, 'gate')))) and vgt(best, 'rank', bar):
            old, new = (cfs(gt(gd(cmap, cid), 'plugins')) for cid in (cur and cur['id'], best['id']))
            decision = ('SUPERSESSION_ORPHANED_PATCHES' if any((og(soft_refs, p) for p in old - new))
                else None if old and old == new else 'RENEWAL_REQUIRES_NEW_GAME' if (locked := (gt1(slot, 'save_locked') and cur is not None))
                and (old or new) else 'BLOCKED_SAVE_LOCK' if locked and nv(best, 'save_safe') else None) or 'UPGRADE_REPLACE'
            pick = best
        elif top and top['gate'] and vgt(top, 'rank', bar) and (top in free):
            decision = top['gate']
            pick = top
        elif cur and cur['gate']:
            decision = cur['gate']
            pick = cur
        else:
            decision = 'KEEP_CURRENT'
            pick = cur
        plan[name] = mk('decision id score current', decision, pick and pick['id'], pick and pick['score'], slot.get('current'))
        if decision == 'UPGRADE_REPLACE':
            held[name] |= keys(slot, pick['id'])
            plan[name]['invalidate_before_wave'] = list(PRE_WAVE_INVALIDATE)
    return plan

def _tier_policy(policy_path=None):
    return read_json_dict(Path(policy_path or TIER_EXPANSION_FILE))

def effective_verified_max(policy_path=None):
    return max(filter(is_int, vt if is_list((vt := _tier_policy(policy_path).get('verified_tiers'))) else ()), default=VERIFIED_MAX)

def scale_ceiling_report(ctx, catalogue=None, *, policy_path=None, compact_audit=None, live_capacity=None):
    cat = catalogue if catalogue is not None else read_json(ctx.catalogue)
    prof = ga(ctx, 'profile_dir')
    pol = size_policy(cat)
    tp = _tier_policy(policy_path)
    def pos(v): return v if is_int(v) and v > 0 else None
    def rd(n): return as_dict(read_json_or(Path(prof, n))) if prof else {}
    unit, base, top = gv(pol, 'size_unit size_base size_max')
    b = tier_budget_table(cat, ctx=ctx, max_size=(cur := (profile_size(ctx, pol) or pol['size'])))[-1]
    full_cap, light_cap, ref_cap = (pos(tp.get(k)) or d for k, d in _QT10)
    mods = max(1, b['entries'])
    esl = float(v) if type((v := tp.get('esl_bias_min_pct'))) in _T_IF else 90.0
    lc = as_dict(live_capacity if live_capacity is not None else rd('modops-capacity.json').get('counts'))
    def live(k, v): return max(v or 0, x) if (x := pos(lc.get(k))) else v
    full = live('full', b['full'])
    light = live('light', b['light'])
    freed = pos(og(compact_audit, 'potential_slots_freed')) or 0
    l1 = v if is_int((v := og(compact_audit, 'layer1_slots_freed'))) and v >= 0 else None
    comp = og(compact_audit, 'compactable')
    if l1 is None and (freed == 0 or is_list(comp)) and ga(ctx, 'mo2') and prof and isf(Path(prof, 'plugins.txt')) and isf(Path(prof, 'modlist.txt')):
        try:
            import modops_relief as rel
            seen = cfs(plki(comp, 'plugin')) if is_list(comp) else frozenset()
            cands = [c for c in rel._esp_cands(*rel._active_vis(ctx)[:2]) if cfnin(c['plugin'], seen)]
            l1 = len(rel.apply_layer1(ctx, cands, dry_run=True)[0]) if cands else 0
        except (OSError, ValueError): l1 = 0
    freed = min(full, max(0, light_cap - light), freed + (l1 or 0))
    rpm = refs / mods if (refs := live('ref_handles', pos(rd('modops-refcount.json').get('spec_count')))) else None
    ref_max = int((ref_cap - 1) / rpm) if rpm else None
    hrep = rd('modops-hardware-report.json')
    hcap = pos(g2(hrep, 'recommendations', 'recommended_max_tier'))
    full_step = min((hist := _ceil(unit * full / mods)), (cap_step := _ceil(unit * max(0.0, 100.0 - esl) / 100.0))) or (max(1,
            round(unit * (1.0 - esl / 100.0))) if esl < 100.0 else 0)
    def per(free, step): return -1 if free < 0 else free // step if step else None
    l_step = _ceil(unit * light / mods) + max(0, hist - cap_step)
    _, f_steps, l_steps = max(((min((v for v in (fs, ls) if v is not None), default=top), fs, ls)
            for x in range(freed + 1) for fs, ls in ((per(full_cap - full + x, full_step), per(light_cap - light - x, l_step)),)), key=lambda t: t[0])
    safe = min(top, max(base, cur + unit * (steps := mk('size_max full_plugins light_plugins ref_handles hardware', (top - cur) // unit,
            f_steps, l_steps,
            (ref_max - max(cur, mods)) // unit if ref_max is not None else None, (hcap - cur) // unit if hcap is not None else None))[
            (binding := min((k for k, v in steps.items() if v is not None), key=steps.get))]))
    return mk('schema current_tier effective_verified_max next_tier size_max entries full full_cap full_headroom light light_cap light_headroom compactable_full_slots_freed ref_handles ref_handles_cap ref_handles_headroom refs_per_mod ref_handle_max_mods hardware_recommended_max_tier hardware_ceiling steps_left binding_limit safe_auto_max_tier',
            'modops.scale-ceiling.v1', cur, effective_verified_max(policy_path), cur + unit if cur < top else None, top, b['entries'], full, full_cap,
            full_cap - full, light, light_cap, light_cap - light, freed, refs, ref_cap, ref_cap - refs if refs else None, round(rpm, 2) if rpm else None,
            ref_max, hcap, hardware_ceiling_check(hrep, current_mods=mods, target_mods=cur, full_plugins=full, light_plugins=light, ref_handles=refs,
            full_cap=full_cap, light_cap=light_cap, ref_cap=ref_cap) if hrep else None, steps, binding, min(safe, hcap) if hcap is not None else safe)
_TAX_MEMO = StatMemo(16, copy_on_return=False)

def _compile_tax(doc):
    subs = tuple(((s['category'], s['id'], re.compile(s['pattern'], _RI), gi(s, 'min_target', 5)) for s in gseq(doc, 'subcategory_taxonomy')))
    by_cat = {}
    for row in subs:
        push(by_cat, row[0], row)
    return (subs, by_cat, gmap(doc, 'category_quotas'))

def _taxonomy_compiled(cfg=None):
    if og(cfg, 'subcategory_taxonomy'):
        return _compile_tax(cfg)
    from modops_sources import RENEWAL_SLOTS_FILE, _slots_cfg
    return _TAX_MEMO.get_or_compute(Path(RENEWAL_SLOTS_FILE), lambda p: _compile_tax(_slots_cfg(p)))

def _classify_sub(entry, subs, by_cat, entry_category):
    if not subs:
        return _QT112
    try:
        raw_cat = entry_category(entry)
    except ValueError:
        raw_cat = 'Core'
    text = '{} {} {} {}'.format(gstr(entry, 'name'), gstr(entry, 'file_name'), gstr(entry, 'why'), gstr(entry, 'summary'))
    if (in_cat := by_cat.get(raw_cat)):
        for _, sid, pat, _ in in_cat:
            if pat.search(text):
                return (raw_cat, sid)
        return (raw_cat, f'{pfx}.other' if (pfx := raw_cat.split(' ', 1)[0]).isdigit() else 'core.other')
    if raw_cat in _QT9:
        return _QT113
    for cat, sid, pat, _ in subs:
        if pat.search(text):
            return (cat, sid)
    return _QT114

def classify_subcategory(entry, cfg=None):
    subs, by_cat, _ = _taxonomy_compiled(cfg)
    return _classify_sub(entry, subs, by_cat, entry_category)

def audit_taxonomy_balance(entries, cfg=None):
    subs, by_cat, quotas = _taxonomy_compiled(cfg)
    on = [e for e in entries if is_dict(e) and gt1(e, 'enabled') and ng(e, 'profile_disabled')]
    cats = dict.fromkeys(quotas, 0)
    sc = {row[1]: 0 for row in subs}
    for e in on:
        c, sid = _classify_sub(e, subs, by_cat, entry_category)
        if c:
            inc(cats, c)
        if sid:
            inc(sc, sid)
    tot = len(on) or 1
    scale = max(1.0, (len(on) / 2500.0) ** 0.5)
    shares = {c: round(n / tot, 4) for c, n in cats.items()}
    return mk('schema total categories category_shares overweight_categories underweight_categories subcategories missing_subcategories thin_subcategories',
            'modops.taxonomy-balance.v1', len(on), cats, shares, {c: {'share': shares[c], 'max_share': q['max_share']} for c,
            q in quotas.items() if g0(shares, c) > q['max_share']}, {c: {'share': g0(shares, c), 'min_share': q['min_share']} for c,
            q in quotas.items() if g0(shares, c) < q['min_share']}, sc, [row[1] for row in subs if g0(sc, row[1]) == 0], [row[1] for row in subs if 0 < g0(sc,
            row[1]) < int(round(row[3] * scale))])

_HW_CEIL_M = _jl(
    '[["full","full","FULL_SLOTS",0],["light","light","LIGHT_SLOTS",0],["ref_handles","ref_handles","REF_HANDLES",1],'
    '["vram","vram_mib","VRAM_CEILING",0],["bsas","bsas","BSA_CAP",0],["stdio","stdio_handles","STDIO_HANDLES",0],'
    '["oar","oar_animations","OAR_ANIMATIONS",1]]'
)

def hardware_ceiling_check(hardware, *, current_mods=1000, target_mods=None, full_plugins=0, light_plugins=0, ref_handles=None, peak_vram_mib=None,
        added_vram_mib=0, full_cap=244, light_cap=3800, ref_cap=800000, bsas=None, oar_animations=None, commit_gib=None, bsa_cap=BSA_CAP, stdio_cap=STDIO_CAP,
        oar_cap=OAR_CAP):
    import modops_hardware as _hw
    disp = gmap((hw := as_dict(hardware)), 'display')
    ram_b = gi0(gmap(hw, 'system'), 'ram_bytes')
    height = gi0(disp, 'height')
    vram_g = _hw.vram_gib(vram_b) if (vram_b := gi0(gmap(hw, 'gpu'), 'vram_bytes')) > 0 else 0
    vram_gib = r2(vram_b / 2 ** 30) if vram_b > 0 else 0.0
    ram_gib = r1(ram_b / 2 ** 30) if ram_b > 0 else 0.0
    uw_4k = gi0(disp, 'width') * height >= _hw.UW_4K_PIXELS and vram_g >= _hw.UW_4K_VRAM_GIB
    rec_max = 10000 if vram_g >= 28 and (ram_gib == 0.0 or ram_gib >= 30.5) else 8000 if vram_g >= 24 and (ram_gib == 0.0
            or ram_gib >= 22.5) else 6000 if vram_g >= 20 else 4000 if vram_g >= 16 else 3000 if vram_g >= 10 else 2000
    vram_qa_cap = max(0, min(int(vram_mib * 0.86), vram_mib - (4096 if vram_g >= 24 else 1536 if vram_g >= 8
            else 1024))) if (vram_mib := (vram_b // 2 ** 20 if vram_b > 0 else 0)) > 0 else 0
    proj_vram = int(peak_vram_mib) + int(added_vram_mib) if peak_vram_mib is not None else None
    stdio = full_plugins + light_plugins + (bsas or 0)
    min_ram, min_com = ((32.0, 64.0) if target_mods > 8000 else (24.0, 48.0) if target_mods > 6000 else (0.0, 0.0)) if target_mods is not None else (0.0, 0.0)
    rows = list(zip(_HW_CEIL_M, (full_plugins, light_plugins, ref_handles, proj_vram, bsas, stdio, oar_animations), (full_cap, light_cap, ref_cap,
            vram_qa_cap, bsa_cap, stdio_cap, oar_cap), (True, True, ref_handles is not None, proj_vram is not None and vram_qa_cap > 0, bsas is not None,
            bsas is not None, oar_animations is not None)))

    def _blks(sl):
        return ['%s:%s/%s' % (m[2], v, c) for m, v, c, ok in sl if ok and (v >= c if m[3] else v > c)]
    blockers = _blks(rows[:4]) + [msg for cond, msg in ((target_mods is not None and vram_gib > 0 and (target_mods > rec_max),
            'HARDWARE_TIER:%s>%s' % (target_mods, rec_max)), (min_ram and 0 < ram_gib < min_ram - 1.5, 'RAM_FLOOR:{:.1f}<{:.0f}'.format(ram_gib, min_ram)),
            (min_com and commit_gib is not None and (commit_gib < min_com - 1.5), 'COMMIT_FLOOR:{:.1f}<{:.0f}'.format(commit_gib or 0.0,
            min_com))) if cond] + _blks(rows[4:])
    ratios = {m[0]: v / max(1, c) for m, v, c, ok in rows if ok}
    return mk('schema ok texture_tier vram_gib ram_gib display_height vram_qa_ceiling_mib projected_vram_mib recommended_max_tier target_mods headroom binding_limit blockers',
            'modops.hardware-ceiling.v1', not blockers, '4K' if vram_g >= 20 and (height == 0 or height >= 2160) or uw_4k else '2K' if vram_g >= 10 else '1K',
            vram_gib, ram_gib, height, vram_qa_cap, proj_vram, rec_max, target_mods or current_mods, {m[1]: c - v if ok else None for m, v, c, ok in rows},
            max(ratios, key=ratios.get), blockers)

def collect_tier_live_evidence(ctx, target_tier, *, policy_path=None):
    def unproven(status, sources):
        return {'ref_handles': None, **dict.fromkeys(_QT8, status), '_sources': sources}
    if (prof := ga(ctx, 'profile_dir')) is None or nisd(prof):
        return unproven('OPEN', {})
    since = fmns(sp) if isf((sp := Path(prof, 'modops-size.json'))) else 0
    cat_sha = hash_file(ctx.catalogue) if isf(getattr(ctx, 'catalogue', '') or '') else None
    stale = []
    def rd(n):
        return {} if ndict((r := read_json_or((p := Path(prof, n))))) else stale.append(n) or {} if (n != 'modops-c1.json' and fmns(p) < since
            or r.get('catalogue_sha256', cat_sha) != cat_sha or (n != 'modops-size.json' and r.get('size', target_tier) != target_tier)) else r
    sz = rd('modops-size.json').get('size')
    enabled = len(ordered_mods(prof))
    if sz != target_tier or enabled < target_tier:
        return unproven('OPEN' if sz is None else 'STALE_SIZE' if sz != target_tier else 'BELOW_TIER_FLOOR', {'size': sz, 'enabled_mods': enabled})
    rc, pc, sk_, wq, vf, c1, rb, fs, dn = (rd(f'modops-{n}.json') for n in 'refcount plugincheck skse-scan world verify c1 readback finalscan done'.split())
    refs = rc.get('spec_count') if gt_i(rc, 'spec_count') else None
    c1_ok = _c1_ok(c1) and geq(c1, 'status', 'PASS') and (gnis(c1, 'selected_fg') or _eq(gmap(c1, 'fg_ab'), status='PASS'))
    dn_ok = geq(dn, 'status', 'DONE')
    ok = mk('ref_handles_lt_800k xedit_masters_dll_audit papyrus_zero_dumps vram_ram_leak_check crowded_city_ui_stress cht_zero_gaps_and_mojibake',
            refs is not None and 0 < refs < _tier_policy(policy_path).get('max_ref_handles', 800000),
            bool(pc) and _plugins_ok(pc, rd) and _eq(sk_, schema='modops.skse-scan.v1', unreadable_count=0) and ng(sk_, 'incompatible')
                and ng(sk_, 'unreadable') and g0(gmap(sk_, 'counts'), 'UNVERIFIED_UNREADABLE') == 0,
            _world_ok(wq) and geq(vf, 'result', 'VERIFY_PASS') and gno(vf, 'crash') and _eq(gmap(gmap(gmap(wq, 'log_gates'), 'e4'), 'papyrus'), status='PASS'),
            c1_ok and _eq(wq, status='PASS', crashed=False) and _eq(gmap(wq, 'perf'), status='PASS'),
            c1_ok and geq(rb, 'status', 'PASS') and geq(rb, 'differences', []) and ng(rb, 'unexpected_overwrite') and _eq(gmap(wq, 'ui_qa'), status='PASS'),
            gis(fs, 'ok') and all((g2(fs, 'counts', k) == 0 for k in _QT7)) and dn_ok
                and (dn['open_rows'] if 'open_rows' in dn else [x for x in gt(dn, 'rows') if gne(x, 'status', 'DONE')]) == [])
    return {'ref_handles': refs, **{g: 'PASS' if ok[g] and dn_ok else 'OPEN' for g in _QT8},
            '_sources': mk('size ref_handles enabled_mods stale', sz, refs, enabled, stale)}

def promote_tier(ctx, target_tier, *, execute=False, policy_path=None, evidence=None):
    from modops import _backup_write_catalogue
    pol_path = Path(policy_path or TIER_EXPANSION_FILE)
    catalogue = read_json((cat_path := Path(ctx.catalogue)))
    cur_max = effective_verified_max(pol_path)
    ev = dict(evidence) if evidence is not None and (not execute) else collect_tier_live_evidence(ctx, target_tier, policy_path=pol_path)
    rec = verify_tier_promotion_receipts(ctx.profile_dir, target_tier, verified_max=cur_max, catalogue_sha256=hash_file(cat_path))
    te = tier_expansion_readiness(catalogue, target_tier, policy_path=pol_path, evidence=ev, ctx=ctx)
    can = veq(rec, 'status', 'PASS') and (veq(te, 'status', 'READY') or (veq(te, 'blockers', ['staging']) and nv(te, 'open_gates')))
    promoted = False
    if execute and can:
        pol['verified_tiers'] = sorted({*(pol := read_json(pol_path))['verified_tiers'], target_tier})
        sdd(catalogue.setdefault('scale', {}), 'tier_status')[str(target_tier)] = 'VERIFIED'
        bak = _backup_write_catalogue(cat_path, catalogue)
        try:
            atomic_replace_bytes(pol_path, enc_u(jdump(pol, indent=2) + '\n'))
        except OSError:
            atomic_replace_bytes(cat_path, rbytes(bak))
            raise
        promoted = True
    return mk('schema status promoted target_tier verified_max readiness receipts evidence', 'modops.tier-promotion.v1',
            'PROMOTED' if promoted else 'READY' if can else 'BLOCKED' if execute or veq(te, 'status', 'BLOCKED') else 'UNVERIFIED', promoted, target_tier,
            target_tier if promoted else cur_max, te, rec, ev)

def scan_profile_soft_refs(ctx, *, exclude_mods=(), max_bytes=16 << 20):
    skip = cfs(exclude_mods)
    refs = {}
    warn = []
    exts = _QT6
    for mod in ordered_mods(ctx.profile_dir):
        if cfin(mod, skip) or nisd((root := mp(ctx, mod))) or _linked(root): continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if not _linked(Path(dp, d))]
            for sub in (Path(dp, f) for f in fns):
                low = cf((rel := relp(sub, root)))
                if sub.is_symlink() or nisf(sub) or not (low.endswith('.pex') or wraps(low, 'skse/plugins/', exts)): continue
                try:
                    if fsz(sub) > max_bytes: warn.append('{}/{}: skipped > {}B'.format(mod, rel, max_bytes))
                    else:
                        for plug, paths in soft_dependencies({rel: rbytes(sub)}).items():
                            sdl(refs, plug).extend(f'{mod}/{p}' for p in paths)
                except _E_OV as exc: warn.append('{}/{}: {}: {}'.format(mod, rel, ename(exc), exc))
    return {k: suniq(v) for k, v in refs.items()}, warn

def _renew_rollback(state_dir, prof, ow_dir, cat_path, rec):
    if (snap := rec.get('snapshot')):
        restore_profile_snapshot(snap, prof, ow_dir)
    meta = read_json_or((meta_path := Path(state_dir, f".rollback-{rec['unit_id']}.json"))) or {}
    if (bak := meta.get('cat_backup')) and cat_path and isf(bak):
        atomic_replace_bytes(Path(cat_path), rbytes(bak))
        unlink_ok(Path(bak))
    for d in list(gt(meta, 'staged_dirs')) + lmap(str, pglob(state_dir, f"renew-{rec['unit_id']}-*")):
        _rmtree(d)
    unlink_ok(meta_path)

def reconcile_renewal(ctx, sdir=None):
    sdir = sdir or m2(ctx, 'modops/renewal-state')
    return reconcile_renewal_journals(sdir, lambda rec: _renew_rollback(sdir, ctx.profile_dir, None, ga(ctx, 'catalogue'), rec))

def _rmtree(path):
    from modops import _retry_locked
    if isd(path):
        _retry_locked(lambda: shutil.rmtree(path, onerror=lambda fn, q, _e: (_chmod(q, 448), fn(q))))

def _esl_header(path):
    try:
        with open(path, 'rb') as fh:
            h = fh.read(12)
    except OSError:
        return False
    return leq(h, 12) and h[:4] == b'TES4' and bool(u32(h, 8) & ESL_FLAG)

def _bare(name):
    return bool(_QR115.fullmatch((s := text_of(name)))) and s.strip(' .') == s and nfm(_QR116, s)

def _locate_archive(cand, ctx):
    from modops_sources import _dl_index
    if (ap := (_c0 := cand.get)('archive_path')) and isf(ap):
        return Path(ap)
    roots = [Path(r) for r in (ga(ctx, 'downloads'), ga(ctx, 'download_cache')) if r]
    hits = [r / str(fn) for fn in (_c0('archive'), _c0('file_name')) if _bare(fn) for r in roots]
    if is_int((mid := _c0('modid'))):
        idx = _dl_index(ctx, want=(mid,))
        hits.append(vget(idx, 'by_id', (mid, cand['fileid'])) if _c0('fileid') else vget(idx, 'by_mod', mid))
    return nx((p for p in hits if p and isf(p) and (ng(cand, 'sha256') or hash_file(p) == vs(cand, 'sha256').lower())))

def _unpack_candidate(cand, dest, ctx):
    from modops import DATA_FOLDERS, download_verified, ensure_7zip
    if (src := _locate_archive(cand, ctx)) is None and (url := cand.get('url')) and cand.get('sha256'):
        ban(('.' + (urlsplit(url).hostname or '').rstrip('.')).endswith('.nexusmods.com'), 'NEXUS_DOWNLOAD_REFUSED: Nexus ToS 11, owner clicks only')
        chk(_bare((fn := (cand.get('archive') or p_ent(urlsplit(url)).name))), f'UNSAFE_ARCHIVE_NAME: {fn!r}')
        src = download_verified(url, Path(ga(ctx, 'downloads') or m2(ctx, 'downloads'), fn), cand['sha256'])
    if src is None:
        raise FileNotFoundError(f"missing verified archive for {cand.get('id')}")
    sha, md5 = (gs_o(cand, k).lower() for k in _QT5)
    ban(not (sha or md5) or (sha and hash_file(src) != sha) or (md5 and hash_file(src, 'md5') != md5),
            'UNVERIFIED_ARCHIVE_REFUSED: %s fails its sha256 or Nexus md5 pin' % src)
    if extcf(src) == '.zip':
        safe_extract(src, dest)
    else:
        from modops_shared import run_hidden
        dest.mkdir(parents=True)
        if (res := run_hidden([str(ensure_7zip(ctx)), 'x', '-y', '-snl', f'-o{dest}', str(src)], timeout=600)).returncode != 0:
            raise RuntimeError(f'7z failed: {res.returncode}')
    for dp, dns, fns in os.walk(dest):
        if (bad := [n for n in dns + fns if _linked(Path(dp, n))]):
            raise ValueError(f'ARCHIVE_LINK_REFUSED: {Path(dp, bad[0])}')
    if leq((top := list(dest.iterdir())), 1) and isd(top[0]) and (ncf(top[0]) == 'data'):
        for child in list((tmp := top[0].rename(dest / '.data-strip')).iterdir()):
            shutil.move(str(child), str(dest / child.name))
        tmp.rmdir()
    top = {ncf(p): p for p in dest.iterdir()}
    ban('fomod' in top and nany((n in DATA_FOLDERS - {'data', 'fomod'} or n.endswith(_QT301) for n in top)),
            'FOMOD_ONLY_ARCHIVE: %s needs FOMOD rules, not a flat unpack' % src.name)

def _promote_profile_files(prof, old_mods, new_mods, old_plugs, new_plugs):

    def key(ln):
        return scf(ln[1:])
    old_k = cfs(old_mods) - cfs(new_mods)
    new_k = cfs(new_mods)
    raw_ml = rtext_s(ml).splitlines() if isf((ml := Path(prof, 'modlist.txt'))) else []
    out = [f'-{ln[1:]}' if ln[:1] == '+' and key(ln) in old_k else '+' + ln[1:] if ln[:1] == '-' and key(ln) in new_k else ln for ln in raw_ml]
    seen = {key(ln) for ln in out if ln[:1] in _QT4}
    pos = next((i for i, ln in enumerate(out) if key(ln) in old_k), 0)
    out[pos:pos] = [f'+{m}' for m in new_mods if cfnin(m, seen)]
    arb_p(ml, enc_u(jn(out) + '\n'))
    for path, pfx in ((ml.with_name('plugins.txt'), '*'), (ml.with_name('loadorder.txt'), '')):
        rows = rtext_s(path).splitlines() if isf(path) else []
        at = next((i for i, ln in enumerate(rows) if scf(ln).endswith('.esp')), len(rows))
        have = cfs((ln.lstrip('*').strip() for ln in rows))
        atomic_replace_bytes(path, enc_u(j0((f'{ln}\n' for ln in rows[:at] + [pfx + n for n in new_plugs if cf_end(n, _QT1006) and cfnin(n,
                have)] + rows[at:]))))
    enable_plugin_lines(prof, new_plugs, drop=cfs(old_plugs) - cfs(new_plugs))

def _mod_name(cand):
    return gnm(cand) or cand['id']

def _swap_plugins(active, old, new):
    return cf_excl(active, cfs(old) - cfs(new)) + cf_excl(new, cfs(active))

def execute_renewal(ctx, spec, *, save_mode=None, execute=False, state_dir=None, snap_root=None, stage_hooks=None):
    ban((save_mode := (save_mode or modops_saves.mode(ctx))) not in SAVE_MODES, f'invalid save_mode: {save_mode}')
    from modops_build_pipeline import plan_incremental_tools
    from modops_shared import active_plugins_list
    prof = pf(ctx)
    cat_path = ga(ctx, 'catalogue')
    mods_d = (mo2 := m2(ctx)) / 'mods'
    sdir = Path(state_dir or mo2 / 'modops/renewal-state')
    snaps = Path(snap_root or Path(getattr(ctx, 'backup', mo2.with_name('ModOps-Backups'))) / 'renewal-snapshots')
    pending = sorted(map(ag('name'), sdir.glob('renewal-*.journal.json')))
    if execute:
        if stage_hooks is None: __import__('modops_tool_engine').require_idle('cross-mod renewal')
        mkdirs(sdir)
    reconciled = reconcile_renewal(ctx, sdir) if execute else []
    plan = plan_slot_renewals((slots := {k: {**v, 'save_locked': save_mode == 'active_save'} for k, v in gmit(spec, 'slots')}), soft_refs=spec.get('soft_refs'))
    tier = validate_tier(spec.get('tier') or profile_size(ctx) or 1000, size_policy({}), 'renewal tier')
    groups = [[g] for g in ups] if lle((ups := [(s, r) for s, r in sitems(plan) if veq(r, 'decision', 'UPGRADE_REPLACE')]),
            MAX_WAVES_PER_TIER) else [ups[i::MAX_WAVES_PER_TIER] for i in range(MAX_WAVES_PER_TIER)]
    cands = {sl: by_k(v['candidates'], 'id') for sl, v in slots.items()}

    def plugs_of(sl, cid):
        return list(gt(gd(cands[sl], cid), 'plugins'))
    waves = []
    for i, g in enumerate(groups, 1):
        uid_pfx = '-'.join((_QR119.sub('-', sl) for sl, _ in g))[:48]
        picks = [(sl, rw.get('current'), sub2(cands, sl, rw['id'])) for sl, rw in g]
        waves.append(mk('schema unit_id tier wave_index rollback_snapshot_required replaces_mods adds_entries save_safe', RENEWAL_SCHEMA, f'{uid_pfx}-w{i}',
                tier, i, True, [g2(cands[sl], cur, 'name') or cur or sl for sl, cur, _ in picks], [mku(new, 'slot replaces_plugins replaces_catalogue_name',
                sl, plugs_of(sl, cur), g2(cands[sl], cur, 'catalogue_name')) for sl, cur, new in picks], all((gb(new, 'save_safe') for _, _, new in picks))))
    if waves and (werrs := validate_waves(waves)):
        raise ValueError('invalid renewal waves: ' + '; '.join(werrs))
    now_set = cfs((plugins := active_plugins_list(prof)))
    after_plugs = list(plugins)
    for sl, rw in ups:
        after_plugs = _swap_plugins(after_plugs, plugs_of(sl, rw.get('current')), plugs_of(sl, rw['id']))
    act_masters = sorted(save['plugins'] & now_set) if (save := modops_saves.playthrough(ctx)) else []
    rep = mk('schema executed save_mode save save_lock reconciled pending_journals plan waves owner_click_needed results', 'modops.renew-exec.v1', False,
            save_mode, save and save['path'].name, (slock := save_lock_check(act_masters, after_plugs, allow_save_loss=save_mode == 'new_game')), reconciled,
            pending, plan, plk(waves, 'unit_id'), gl(spec, 'owner_click_needed'), [])
    if not execute:
        return rep
    if waves and vne(slock, 'status', 'PASS'):
        return {**rep, 'blocked': slock['status']}
    gdata = gm_data(ctx)
    cur_plugs = list(plugins)

    def _ok():
        return True
    for unit in waves:
        uid, old_mods, new_ents = gv(unit, 'unit_id replaces_mods adds_entries')
        wave_plugs = _swap_plugins(cur_plugs, (old_plugs := [p for e in new_ents for p in gt(e, 'replaces_plugins')]),
                (new_plugs := [p for e in new_ents for p in gt(e, 'plugins')]))
        meta_file = sdir / f'.rollback-{uid}.json'
        pre_dirs = [mo2 / 'overwrite'] + [mods_d / m for m in reversed(ordered_mods(prof)) if isd(mods_d / m)]

        def read_plugs(names, dirs):
            return {pn: rbytes(fp) for pn in names if (fp := nx((q for d in dirs if isf((q := Path(d, pn))))))}
        ctx_run = mk('staged deltas before after impact', {}, {}, read_plugs(cur_plugs, pre_dirs), {}, None)

        def r0():
            return all((_bare((nm := _mod_name(e))) and bool(dir_matches_cand(mods_d / nm, e) or _locate_archive(e,
                    ctx) or (e.get('url') and e.get('sha256'))) for e in new_ents))

        def r1():
            ctx_run['work'] = tmp = Path(tempfile.mkdtemp(prefix=f'renew-{uid}-', dir=sdir))
            for e in new_ents:
                if not dir_matches_cand((ex := (mods_d / (nm := _mod_name(e)))), e):
                    _unpack_candidate(e, (ex := (tmp / _QR120.sub('-', e['id']))), ctx)
                ctx_run['staged'][nm] = (ex, ex.parent == tmp)
                ctx_run['deltas'][nm] = [{'path': relp(p, ex), 'hash': hash_file(p)} for p in sorted(grglob(ex)) if isf(p)]
                have = cfs(wave_plugs)
                e['plugins'] = [*gt(e, 'plugins'), *(extra := [q.name for q in sorted(ex.iterdir()) if isf(q) and extcf(q) in _QT3 and (ncf(q) not in have)])]
                new_plugs.extend(extra)
                wave_plugs.extend(extra)
            return True

        def r2():
            ctx_run['impact'] = plan_incremental_tools(None, ctx_run['deltas'])
            return True

        def r3():
            for nm, (src_d, is_new) in vit(ctx_run, 'staged'):
                if not is_new:
                    continue
                dest = mods_d / nm
                meta = read_json_or(meta_file) or {}
                ban(exi(dest) and str(dest) not in gt(meta, 'staged_dirs'), f'FOREIGN_MOD_DIR_COLLISION: {nm}')
                _rmtree(dest)
                _journal(meta_file, {**meta, 'staged_dirs': sorted({*gt(meta, 'staged_dirs'), str(dest)})})
                shutil.copytree(src_d, dest)
            return True

        def r5():
            old_k = cfs(old_mods)
            ctx_run['after'] = after = read_plugs(wave_plugs, [d for d, _ in vvals(ctx_run, 'staged')] + [d for d in pre_dirs if ncf(d) not in old_k])
            need = cfs((*new_plugs, *ctx_run['before']))
            if (miss := [p for p in wave_plugs if cfin(p, need) and p not in after and (not (gdata and isf(gdata / p)))]):
                raise ValueError(f'RENEWAL_PLUGIN_MISSING: {miss[:5]}')
            cset = cfs(wave_plugs)
            light = {k for p in wave_plugs if (k := cf(p)).endswith('.esl') or (plugin_facts(after[p])[0] if p in after else gdata and _esl_header(gdata / p))}
            return lle(cset - light, 244) and lle(light, 3800) and nany(map(gmap(spec, 'soft_refs').get, cfs(old_plugs) - cfs(new_plugs)))

        def r7():
            rep_map = {_mod_name(e): e for e in new_ents}
            _promote_profile_files(prof, old_mods, lmap(_mod_name, new_ents), old_plugs, new_plugs)
            if cat_path and isf(cat_path):
                from modops import _backup_write_catalogue
                cat_obj = read_json(cat_path)
                new_k = cfs((*rep_map, *(e['catalogue_name'] for e in new_ents if e.get('catalogue_name'))))
                old_k = cfs((*old_mods, *(e['replaces_catalogue_name'] for e in new_ents if e.get('replaces_catalogue_name')))) - new_k

                def id_of(r):
                    return gv(r, 'modid fileid') if gt_i(r, 'modid') and gt_i(r, 'fileid') else None

                def row_key(r):
                    return gcf(r, 'name') if is_dict(r) else None
                new_ids = {k for e in new_ents if (k := id_of(e))}
                kept = [mku(r, 'enabled superseded_by', False, list(rep_map)) if row_key(r) in old_k else {**r, 'enabled': True} if row_key(r) in new_k
                        or id_of(r) in new_ids else r for r in gt(cat_obj, 'entries')]
                seen_rows = smap(row_key, kept)
                seen_ids = {k for r in kept if is_dict(r) and (k := id_of(r))}
                for nm, ent in rep_map.items():
                    if not cfs((nm, gor(ent, 'catalogue_name', nm))) & seen_rows and id_of(ent) not in seen_ids:
                        kept.append(mku(pick_in(ent, _QT2), 'name kind tier enabled plugins category', nm, 'github' if ent.get('repo') else 'nexus', tier,
                        True, list(gt(ent, 'plugins')), gor(ent, 'category', 'Core')))
                cat_obj['entries'] = kept
                shutil.copy2(cat_path, (bak := (sdir / f'.catalog-{uid}.json')))
                _journal(meta_file, {**(read_json_or(meta_file) or {}), 'cat_backup': str(bak)})
                _backup_write_catalogue(Path(cat_path), cat_obj)
            return True

        def r8():
            if (wk := ctx_run.get('work')) and isd(wk):
                _rmtree(wk)
            unlink_ok(sdir / f'.catalog-{uid}.json')
            unlink_ok(meta_file)
            return True
        stages = {**mk('R0 R1 R2 R3 R4 R5 R6 R7 R8 rollback', r0, r1, r2, r3, _ok, r5, _ok, r7, r8,
            lambda rec: _renew_rollback(sdir, prof, mo2 / 'overwrite', cat_path, rec)), **as_dict(stage_hooks)}

        def _snap():
            _journal(meta_file, {'staged_dirs': [], 'cat_backup': None})
            return snapshot_profile(prof, mo2 / 'overwrite', snaps, '{}-{}-{:09d}'.format(uid, int(time.time()), time.perf_counter_ns() % 10 ** 9))
        if geq((res := run_renewal_unit(unit, stages, sdir, save_masters=lambda: act_masters, new_plugins=wave_plugs, snapshot=_snap,
                invariance=lambda: modops_saves.renewal_loss(ctx, old_mods, ctx_run['staged'], save_mode) or plugin_invariance_gate(ctx_run['before'],
                ctx_run['after'], save_mode=save_mode), allow_save_loss=save_mode == 'new_game')), 'status', 'PROMOTED'):
            res['impact_run'] = gl(gmap(ctx_run, 'impact'), 'run')
            cur_plugs = wave_plugs
        vapp(rep, 'results', res)
    rep['executed'] = True
    write_json(prof / 'modops-renew-receipt.json', rep, sort_keys=False)
    return rep

def _reparse(p):
    return __import__('modops_shared').is_unsafe_reparse(p)

def _meta_archive(d):
    if isf((q := (d / 'meta.ini'))) and (not _reparse(q)):
        if (m := _QR121.search(q.read_text('utf-8-sig', 'replace'))):
            if (nm := pn_of(sl(vstrip(m, 1).strip('"')))):
                return nm
    if isf((j := (d / '.modops-install.json'))) and (not _reparse(j)):
        if is_dict((doc := read_json_or(j, {}))) and is_text((arc := doc.get('archive'))) and arc:
            return pn_of(sl(arc))
    return ''

def meta_ids(d):
    if nisf((q := (d / 'meta.ini'))) or _reparse(q):
        return {}
    found = _QR122.findall(q.read_text('utf-8-sig', 'replace'))
    ids = {k: v.strip() for k, v in ((k.lower(), v) for k, v in reversed(found))}
    if cfnin(ids.pop('gamename', ''), _QT1):
        return {}
    ids = {k: v if k == 'version' else int(v) for k, v in ids.items() if v and (k == 'version' or (v.isdecimal() and int(v)))}
    return ids if gmid(ids) else {}

def reclaim_retired_mods(ctx, retired_names, *, dry_run=True, snapshot_fn=None):
    mods = _ap(mp(ctx))
    lists = lflt(isf, (pf(ctx, 'modlist.txt'), *m2(ctx, 'profiles').glob('*/modlist.txt')))
    on = {scf(ln[1:]) for q in lists for ln in rtext_s(q).splitlines() if ln.startswith('+')}
    cat = [e for e in gt(read_json(ctx.catalogue), 'entries') if is_dict(e) and (gt1(e, 'enabled') or ng(e, 'superseded_by'))]
    ref_names = cfs((gs_o(e, 'name') for e in cat))
    ref_arcs = cfs((gs_o(e, k) for e in cat for k in _QT0))
    dl = _ap(ga(ctx, 'downloads') or m2(ctx, 'downloads'))
    rows = []
    refused = []
    arcs = set()
    for name in dict.fromkeys(map(str, retired_names)):
        d = mods / name
        ap_d(refused, 'mod reason', name, why) if (why := ('UNSAFE_NAME' if not _bare(name)
                else 'ADOPTED_IMMUTABLE' if __import__('modops_adopt').is_adopted_immutable(name, ctx) else 'ENABLED_IN_MODLIST' if cfin(name,
                on) else 'REFERENCED_BY_CATALOGUE' if cfin(name, ref_names) else 'NOT_A_PLAIN_DIR' if nisd(d) or _reparse(d) or _ap(d).parent != mods
                else 'CONTAINS_REPARSE_POINT' if any(_linked(Path(dp, n)) for dp, dns, fns in os.walk(d) for n in (*dns, *fns)) else None)) else ap_d(rows, 'mod path bytes', name, str(d), sum((os.lstat(_op_join(r,
                f)).st_size for r, _, fs in os.walk(d) for f in fs)))
    cands = cfs(plki(rows, 'mod'))
    ref_arcs |= cfs((_meta_archive(q) for q in mods.iterdir() if ncf(q) not in cands and isd(q)))
    for r in rows:
        if (ok := (_bare((an := _meta_archive(vp(r, 'path')))) and cfnin(an, ref_arcs | arcs) and isf((q := (dl / an))) and (not _reparse(q))
                and (_ap(q).parent == dl))):
            arcs.add(cf(an))
        upd_k(r, 'archive archive_bytes', str(dl / an) if ok else None, fsz(dl / an) if ok else 0)
    rep = mk('dry_run candidates refused reclaimable_mb reclaimed_mods reclaimed_archives freed_bytes snapshot', bool(dry_run), rows, refused,
            r1(sum((r['bytes'] + r['archive_bytes'] for r in rows)) / 2 ** 20), [], [], 0, None)
    if dry_run or not rows:
        return rep
    import modops
    modops.require_owned_profile(ctx)
    __import__('modops_tool_engine').require_idle('retired-mod reclaim')
    rep['snapshot'] = str((snapshot_fn or (lambda: modops.snapshot(ctx)))())
    for r in rows:
        _rmtree(r['path'])
        vapp(rep, 'reclaimed_mods', r['mod'])
        rep['freed_bytes'] += r['bytes']
        if (_c0 := r['archive']):
            for q in (Path(_c0), Path(_c0 + '.meta')):
                unlink_ok(q)
            vapp(rep, 'reclaimed_archives', pn_of(_c0))
            rep['freed_bytes'] += r['archive_bytes']
    return rep

def parse_dds_header(path_or_bytes):
    if isinstance(path_or_bytes, _T_BAM): raw = bytes(path_or_bytes[:148])
    else:
        with open(path_or_bytes, 'rb') as fh: raw = fh.read(148)
    ban(llt(raw, 128) or raw[:4] != b'DDS ' or u32(raw, 4) != 124, 'INVALID_DDS_HEADER')
    height = u32(raw, 12)
    ban(not (width := u32(raw, 16)) or not height, 'INVALID_DDS_DIMENSIONS')
    pf_flags = u32(raw, 80)
    fourcc = raw[84:88]
    dxgi_fmt = misc_flag = misc_flags2 = 0
    res_dim = 3
    array_size = 1
    fc_s = dec_a(fourcc)
    fmt_name = 'UNKNOWN'
    is_srgb = False
    if pf_flags & 4 and fourcc == b'DX10':
        ban(llt(raw, 148), 'TRUNCATED_DX10_HEADER')
        dxgi_fmt, res_dim, misc_flag, array_size, misc_flags2 = _upf('<IIIII', raw, 128)
        chk(array_size, 'INVALID_DDS_ARRAY_SIZE')
        fmt_name, is_srgb = _DXGI_FORMATS_S.get(str(dxgi_fmt), (f'DXGI_{dxgi_fmt}', False))
    elif pf_flags & 4:
        fmt_name, dxgi_fmt = _FOURCC_MAP_S.get(fc_s) or _LEGACY_FLOAT_FOURCC_S.get(str(u32(fourcc, 0)), _QT4061)
    else:
        bits, *masks = _upf('<IIIII', raw, 88)
        if pf_flags & 131072: fmt_name = 'R8_UNORM' if bits == 8 else 'R8G8_UNORM' if bits == 16 and pf_flags & 1 else 'UNKNOWN'
        elif pf_flags & 2: fmt_name = 'A8_UNORM' if bits == 8 else 'UNKNOWN'
        elif pf_flags & 64 and bits == 32: fmt_name = _RGB32_MASKS_S.get(','.join(map(str, masks)), 'UNKNOWN')
    caps2 = u32(raw, 112)
    return mk('width height mipmaps fourcc dxgi_format format_name resource_dimension misc_flag array_size misc_flags2 is_cubemap is_volume is_srgb', width,
            height, u32(raw, 28), fc_s, dxgi_fmt, fmt_name, res_dim, misc_flag, array_size, misc_flags2, bool(misc_flag & 4 or caps2 & 512),
            res_dim == 4 or bool(caps2 & 2097152), is_srgb)

def classify_dds_target(rel_path, dds_info, tier):
    ban((tier_u := str(tier).upper()) not in _VRAM_TIER_CAPS, f'INVALID_VRAM_TIER: {tier}')
    w = vi(dds_info, 'width')
    h = vi(dds_info, 'height')
    fmt = vs(dds_info, 'format_name')
    def _res(act, rsn, tw=w, th=h, sr=False): return mk('action reason format target_w target_h srgb_retag', act, rsn, fmt, tw, th, sr)
    if (skip_why := ('SKIP_PATH' if _TEX_SKIP_RE.search((rel := sl(rel_path))) else 'CUBEMAP_OR_VOLUME' if gor2(dds_info, 'is_cubemap',
            'is_volume') else 'UNSUPPORTED_DIMENSION_OR_ARRAY' if gi(dds_info, 'resource_dimension', 3) != 3 or gi(dds_info, 'array_size',
            1) > 1 else 'PREMULTIPLIED_ALPHA' if gi0(dds_info, 'misc_flags2') & 7 == 2 else 'UNSUPPORTED_FORMAT' if fmt == 'UNKNOWN'
            or fmt.startswith('DXGI_') else 'BELOW_2K' if max(w, h) < 2048 else None)):
        return _res('SKIP', skip_why)
    srgb_retag = bool((lin_srgb := bool(_LINEAR_TEX_RE.search(rel) and fmt.endswith('_SRGB'))) and dds_info.get('is_srgb'))
    if lin_srgb: fmt = fmt[:-5]
    if max(w, h) <= (cap := max(_VRAM_TIER_CAPS[tier_u], 2048 if _SKIN_FACE_RE.search(rel) else 0)):
        return _res('SKIP', 'WITHIN_CAP', w, h, srgb_retag)
    sc = cap / max(w, h)
    dim = (lambda v: max(4, int(round(v * sc)) // 4 * 4)) if fmt.startswith('BC') else (lambda v: max(1, int(round(v * sc))))
    return _res('CONVERT', 'EXCEEDS_CAP', dim(w), dim(h), srgb_retag)

def resolve_vfs_loose_texture_winners(mods_dir, active_mods_low_to_high):
    mdir = _ap(mods_dir)
    winners = {}
    for mod in active_mods_low_to_high:
        if cf(mod).startswith('dbw_vram_optimized_'):
            continue
        mod_root = mdir / mod
        try:
            with os.scandir(mod_root) as it:
                tdir = nx((p_ent(e) for e in it if ncf(e) == 'textures' and isd_ns(e)))
        except OSError:
            continue
        if tdir is None:
            continue
        for dp, _, fns in os.walk(tdir):
            for fn in fns:
                if not cf_end(fn, '.dds'):
                    continue
                p = Path(dp, fn)
                try:
                    st = p.stat()
                except OSError:
                    continue
                winners[cf(rel)] = mk('relpath winner_mod src_path mtime_ns size', (rel := relp(p, mod_root)), mod, str(p), st.st_mtime_ns, st.st_size)
    return winners

def _norm_sha64(v):
    if not is_text(v): return None
    s = v.strip().lower().removeprefix('sha256:').strip()
    return s if len(s) == 64 and all(c in '0123456789abcdef' for c in s) else None

def _texconv_pins(ctx):
    root = Path(ga(ctx, 'repo_root') or REPO_ROOT)
    td = read_json_or(root / 'config/tools/texconv.json', {})
    raw = []
    for box in (td, gmap(td, 'pin')):
        sv = box.get('sha256') if is_dict(box) else None
        if is_dict(sv): raw.extend((*sv.keys(), *sv.values()))
        elif is_text(sv): raw.append(sv)
    raw.append(gs_o(g2(read_json_or(root / 'config/bootstrap-lock.json', {}), 'artifacts', 'texconv') or {}, 'sha256'))
    return frozenset(h for v in raw if (h := _norm_sha64(v)))

def _sync_vram_modlist(ctx, active_mod):
    if not (ga(ctx, 'profile_dir') and ga(ctx, 'mo2') and isf((ml := pf(ctx, 'modlist.txt')))): return
    mdir = _ap(m2(ctx, 'mods'))
    ak = cf(active_mod) if active_mod else ''
    orig = rtext_s(ml).splitlines()
    out = []
    for ln in orig:
        if ln[:1] in '+-' and (nm := ln[1:].strip()).casefold().startswith('dbw_vram_optimized_'):
            if ak and cf(nm) == ak: continue
            if isd(mdir / nm): out.append('-' + ln[1:])
        else: out.append(ln)
    if active_mod:
        out.insert(next((i for i, l in enumerate(out) if nsw(l.lstrip(), '#')), len(out)), '+' + active_mod)
    if out != orig: arb_p(ml, enc_u(jn(out) + '\n'))

def build_vram_texture_overlay(ctx, *, tier, texconv_exe=None, run=None, active_mods_low_to_high=None, pinned_sha256=None):
    from modops_shared import run_hidden, wtext
    ban((tier_u := str(tier).upper()) not in _VRAM_TIER_CAPS, f'INVALID_VRAM_TIER: {tier}')
    out_root = (mdir := _ap(m2(ctx, 'mods'))) / (overlay_mod := f'DBW_VRAM_Optimized_{tier_u}')
    out_abs = _ap(out_root)
    old_entries = gmap(read_json_dict((man_path := pf(ctx, 'modops-vram-overlay-%s.json' % tier_u.lower()))), 'entries')
    winners = resolve_vfs_loose_texture_winners(mdir, list(active_mods_low_to_high) if active_mods_low_to_high is not None else ordered_mods(ctx.profile_dir))
    raw_p = (() if pinned_sha256 is None else [pinned_sha256] if is_text(pinned_sha256)
            else pinned_sha256 if isinstance(pinned_sha256, (set, frozenset, list, tuple)) else ())
    pins = frozenset(h for v in raw_p if (h := _norm_sha64(v)))
    ban(pinned_sha256 is not None and not pins, 'TEXCONV_PIN_MISMATCH')
    checked_exe = False
    run_fn = run or run_hidden
    new_entries = {}
    live_entries = dict(old_entries)
    completed = False
    converted = []
    reused = []
    skipped = []
    pruned = []

    def safe_unlink_rel(rp):
        if is_text(rp) and rp and (p := _ap(out_root / rp)).is_relative_to(out_abs) and p != out_abs and isf(p):
            unlink_ok(p)

    def skip_add(r, why, dst=None, k=None):
        if dst is not None and isf(dst):
            unlink_ok(dst)
        if k is not None:
            live_entries.pop(k, None)
        return ap_d(skipped, 'relpath reason', r, why)
    root_len = len(str(out_root))
    try:
        for k, win in sitems(winners):
            rel = win['relpath']
            try:
                info = parse_dds_header(win['src_path'])
            except _E_OV:
                skip_add(rel, 'UNREADABLE_DDS')
                continue
            if vne((plan := classify_dds_target(rel, info, tier_u)), 'action', 'CONVERT'):
                skip_add(rel, plan['reason'])
                continue
            prev = gmap(old_entries, k)
            rec = mk('relpath winner_mod mtime_ns size format target_w target_h', rel, win['winner_mod'], win['mtime_ns'], win['size'], plan['format'],
                    plan['target_w'], plan['target_h'])
            if isf((dst := (out_root / rel))) and all((geq(prev, f, v) for f, v in rec.items())):
                new_entries[k] = live_entries[k] = prev
                reused.append(rel)
                continue
            if lgt(str(dst), 255) or lgt(str(dst.parent), 247) or lgt(vs(win, 'src_path'),
                    255) or (root_len + 13 > 247) or (root_len + 14 + len(dst.name) > 255):
                skip_add(rel, 'MAX_PATH_EXCEEDED')
                continue
            if not checked_exe:
                chk(texconv_exe and isf((ep := Path(texconv_exe))), 'TEXCONV_MISSING')
                ban(pins and hash_file(ep) not in pins, 'TEXCONV_PIN_MISMATCH')
                checked_exe = True
            if prev.get('relpath') and vne(prev, 'relpath', rel):
                safe_unlink_rel(prev['relpath'])
                live_entries.pop(k, None)
            mkdirp(dst)
            with tempfile.TemporaryDirectory(prefix='.tc-', dir=out_root, ignore_cleanup_errors=True) as tdir:
                try:
                    res = run_fn([*[str(texconv_exe), '-w', vs(plan, 'target_w'), '-h', vs(plan, 'target_h'), '-f', plan['format'], '-sepalpha',
                        *(['-srgbo'] if plan.get('srgb_retag') else []), '-m', '0', '-y'], '-o', tdir, vs(win, 'src_path')], timeout=300)
                except _E_OSUB as exc:
                    skip_add(rel, f'TEXCONV_ERROR:{ename(exc)}', dst, k)
                    continue
                produced = nx((Path(tdir, f) for f in sorted(os.listdir(tdir)) if cf_end(f, '.dds'))) if res.returncode == 0 else None
                if res.returncode != 0 or produced is None or fsz(produced) <= 0:
                    skip_add(rel, f'TEXCONV_FAILED_{res.returncode}', dst, k)
                    continue
                os.replace(produced, dst)
            new_entries[k] = live_entries[k] = rec
            converted.append(rel)
        completed = True
    finally:
        def write_man(ents): return write_json(man_path, mk('schema tier overlay_mod entries', 'modops.vram-overlay.v1', tier_u, overlay_mod, ents),
                durable=True)
        def ensure_meta(): return nisf(out_root / 'meta.ini') and wtext(out_root / 'meta.ini', '[General]\nnotes=Generated by Dragon Break Workshop\n')
        if completed:
            for k, prev in sitems(old_entries):
                if k not in new_entries:
                    rp = as_dict(prev).get('relpath') or k
                    safe_unlink_rel(rp)
                    pruned.append(rp)
            if isd(out_root):
                for dp, dns, fns in os.walk(out_root, topdown=False):
                    if Path(dp) == out_root:
                        for d in dns:
                            if d.startswith('.tc-'): rm_tree(out_root / d)
                    for fn in fns:
                        if cf_end(fn, '.dds') and cfnin((rp := relp((fp := Path(dp, fn)), out_root)), new_entries):
                            unlink_ok(fp)
                            if rp not in pruned: pruned.append(rp)
                    if Path(dp) != out_root: try_or(lambda d=dp: os.rmdir(d), None, OSError)
                ensure_meta() if new_entries else rm_tree(out_root)
            write_man(new_entries)
        elif live_entries != old_entries:
            if isd(out_root) and live_entries: ensure_meta()
            write_man(live_entries)
        __import__('modops_sort')._pbr_size.cache_clear()
    return mk('schema tier overlay_mod converted reused pruned skipped manifest_path', 'modops.vram-overlay-result.v1', tier_u, overlay_mod, converted,
            reused, pruned, skipped, str(man_path))

def maybe_build_vram_overlay(ctx, policy, *, run=None, texconv_exe=None, pinned_sha256=None):
    tier = gs(policy, 'texture_tier') or '4K'
    if (gnum(policy, 'vram_gb') or 16) > 12 and not gb(policy, 'cap_8k'):
        _sync_vram_modlist(ctx, None)
        return mk('status reason tier overlay_mod', 'SKIPPED', 'VRAM_SUFFICIENT', tier, None)
    auto = not texconv_exe
    exe = (_ap(texconv_exe) if isf(texconv_exe) else None) if texconv_exe else None
    if auto and (tools := ga(ctx, 'tools')):
        tr = _ap(tools)
        exe = nx(p for p in (tr / 'texconv/texconv.exe', tr / 'DirectXTex/texconv.exe',
            tr / 'dyndolod/Edit Scripts/Texconvx64.exe', *(sorted(tr.glob('*/Edit Scripts/Texconvx64.exe')) if isd(tr) else ())) if isf(p))
    if exe is None:
        return mk('status reason tier overlay_mod', 'SKIPPED', 'TEXCONV_NOT_INSTALLED', tier, None)
    pins = pinned_sha256 if pinned_sha256 is not None else (_texconv_pins(ctx) if auto else None)
    ban(auto and not pins, 'TEXCONV_PIN_MISSING')
    res = build_vram_texture_overlay(ctx, tier=tier, texconv_exe=exe, run=run, pinned_sha256=pins)
    built = bool(res['converted'] or res['reused'])
    _sync_vram_modlist(ctx, res['overlay_mod'] if built else None)
    return mku(res, 'status texconv_exe', 'BUILT' if built else 'NO_CONVERSIONS', str(exe))
