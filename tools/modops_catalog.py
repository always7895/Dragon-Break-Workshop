"""The mod list in two files: config/modlist-catalog.json ships with the program, modlist-changes.json beside MO2's list holds what this PC changed.
Run it to write the shipped list from the list this PC plays; --check fails when both differ."""
import modops
from modops_shared import use_shared
use_shared(globals(), 'catalog_c')
from modops_size import size_policy, smoke_names
REPO = modops.ROOT / 'config/modlist-catalog.json'
SYNC = modops.ROOT / 'config/catalog-sync.json'
CHANGES = 'modlist-changes.json'
BASE = '.modops-shipped-base.json'
ON = FILE + 'name enabled nexus_alias_modids plugins plugins_unscanned disabled_plugins archive_plugin_inventory light category purpose_zh why cht tier priority\nrequires patch_for dependencies after before auto_requirement_of game_files variants fomod_choice_fileid install_transform exclude_files required_files reinstall\nruntime_incompatible_dlls supported_runtimes min_runtime max_runtime protected_framework generated_output generation_policy profile_disabled'.split()

key = cfn

def links(row):
    return [cf(n) for k in _QT3 for n in gseq(row, k)]

def in_order(rows):
    return sk(rows, lambda e: (gfl(e, 'enabled'), gnum(e, 'priority'), key(e)))

def note(text):
    return j1((s for s in _QR100.split(TICKET.sub('', text_of(text))) if nrx(PRIVATE, s)))

def game_files(folder, off=()):
    found = [p for p in folder.glob('*.es[mpl]') if p.name not in off]
    return sorted(set.intersection(*needs)) if (needs := [{cf(m) for m in modops.plugin_masters(p) if _QR101.match(m)} for p in found]) else []

def levels(rows, first, votes, base=1000, unit=500):
    by = by_cfn(rows)
    order = {}

    def place(r):
        if key(r) in order:
            return
        order[key(r)] = None
        for n in links(r):
            place(by[n])
        order[key(r)] = order.pop(key(r))
    for r in sk(rows, lambda r: (key(r) not in first, veq(r, 'kind', 'nexus'), -g0(votes, gs_s(r, 'modid')), key(r))):
        place(r)
    return {name: max(base, -(-(i + 1) // unit) * unit) for i, name in enumerate(order)}

def export(live, repo, sync, mods=None):
    before = by_k(repo['entries'], 'name')
    on = []
    off = []
    left = {}
    for e in live['entries']:
        name = e['name']
        if gfl(e, 'enabled') or name in sync['gone']:
            e = mku(e, 'enabled exclude_reason superseded_by', False, next(filter(None, (vget(sync, 'gone', name), *(note(e.get(k)) for k in _QT2),
                    'Not part of this list.'))), [n for n in gseq(e, 'superseded_by') if nsw(n, 'evicted-')])
            off.append({k: e[k] for k in OFF if gnin(e, k, (None, []))})
            continue
        if e.get('owner_off'):
            e = {k: v for k, v in e.items() if k != 'profile_disabled'}
        e = {**e, 'why': note(e.get('why')), 'kind': 'generated' if e.get('generated_output') and veq(e, 'kind', 'local') else e['kind'], **gd(sync['obtain'],
                name)}
        if vin(e, 'kind', _QT1):
            left[name] = e['kind']
            continue
        e['game_files'] = game_files(mods / name, gseq(e, 'disabled_plugins')) if mods and vne(e, 'kind', 'generated') and isd(mods / name) else g2(before,
                name, 'game_files')
        on.append({k: e[k] for k in ON if gnin(e, k, (None, '', {})) and (vne(e, k, []) or k in _QT0)})
    names = smap(key, on)
    if (lost := sorted({f"{e['name']} needs {n}" for e in on for n in links(e) if n not in names})):
        raise SystemExit('no source for a required mod: ' + '; '.join(lost))
    level = levels(on, {key(e) for e in on if veq(e, 'kind', 'generated') or gin(e, 'modid', sync['tools'])} | smap(key,
            repo['stability_baseline']) | smoke_names(), sync['votes'])
    for e in on:
        e['tier'] = level[key(e)]
    size_policy({'scale': (scale := {k: v for k, v in vit(repo, 'scale') if k != 'tier_status'})})
    return ({k: scale if k == 'scale' else in_order(on + off) if k == 'entries' else (repo if k in OURS else live).get(k, repo[k]) for k in repo}, left)
_FILE_SIG = _QT2000
_FILE_ALL = tuple(dict.fromkeys((*FILE, 'fomod_inputs')))

def _fsig(row):
    return m_tup(row.get, _FILE_SIG)

def _seq_enabled(entries, other):
    return [key(e) for e in in_order(entries) if gnf(e, 'enabled') and g2(other, key(e), 'enabled') is not False and (key(e) in other)]

def changes_of(mine, shipped):
    rows = {}
    last = None
    moved = _seq_enabled(mine['entries'], (base := by_cfn(shipped['entries']))) != _seq_enabled(shipped['entries'], by_cfn(mine['entries']))
    for e in in_order(mine['entries']):
        was = base.pop(key(e), None)
        row = {k: v for k, v in e.items() if v != og(was, k) and (k != 'name' or not was) and (k != 'priority' or (moved and was))} | {k: None for k in (was
                or {}).keys() - e.keys() - {'priority', 'name'}}
        if was is None:
            row['follows'] = last
        elif 'fileid' in row:
            row['was'] = gfid(was)
        if row:
            rows[e['name']] = row
        last = e['name']
    return {'rows': rows | {e['name']: None for e in base.values()}, 'top': {k: v for k, v in mine.items() if k not in (*OURS,
            'entries') and k in shipped and (v != shipped[k])}}

def merged(shipped, changes):
    own_cf = {cf(k): (k, v) for k, v in vit(changes, 'rows')}
    out = []
    for e in in_order(shipped['entries']):
        _, row = own_cf.pop(key(e), (None, {}))
        if row is None:
            continue
        newer = 'fileid' in row and gne(row, 'was', gfid(e)) and ((row['fileid'] or 0) <= gnum(e, 'fileid')) and (not bool(gor2(row, 'pinned',
                'user_pinned_fileid') or row.get('_keep_file')))
        merged_row = {**e, **{k: v for k, v in row.items() if not (newer and k in _FILE_ALL)}}
        out.append({k: v for k, v in merged_row.items() if v is not None and k not in _QT956})
    out = in_order(out)
    for name, row in own_cf.values():
        if row and cfeq(gstr(row, 'name'), cf(name)):
            out.insert(next((i for i, e in enumerate(out, 1) if key(e) == cfk(row, 'follows')), len(out)) if row.get('follows') else 0, {k: v for k,
                    v in row.items() if v is not None and k not in _QT957})
    return {**shipped, **changes['top'], 'entries': [{**e, 'priority': i} for i, e in enumerate(out)]}

def remember(path, catalogue, changes=None):
    if isf((at := path.with_name(CHANGES))) or changes:
        write_json(at, {'shipped': hash_file(REPO), 'list': hash_file(path), 'changes': changes or changes_of(catalogue, read_json(REPO))})
        modops.atomic_replace_bytes(path.with_name(BASE), rbytes(REPO), make_parents=True)

def _rebase_local(shipped, local, base_ch, old_shipped=None):
    ship_by = by_cfn(shipped['entries'])
    local_by = by_cfn(local['entries'])
    base_by = by_cfn(old_shipped['entries']) if (has_base := (is_dict(old_shipped) and gt_l(old_shipped, 'entries'))) else {}
    base_rows = {} if has_base else {cf(k): v for k, v in gmit(base_ch, 'rows')}
    diff = changes_of(local, old_shipped if has_base else shipped)
    r_cf = cfm((rows := {k: dict(v) if is_dict(v) else None for k, v in vit(diff, 'rows')}))
    warnings = []
    moved_sh = _seq_enabled(local['entries'], ship_by) != _seq_enabled(shipped['entries'], local_by)
    for k, rk in list(r_cf.items()):
        if has_base and k in base_by and (k not in ship_by):
            rows.pop(rk, None)
    for k, loc_e in local_by.items():
        if k not in ship_by:
            continue
        ship_e = ship_by[k]
        base_e = base_by.get(k)
        rk = r_cf.get(k, loc_e['name'])
        row = gad(rows, rk)
        if has_base and base_e is None:
            row = {fk: fv for fk, fv in loc_e.items() if fk != 'name' and fv != ship_e.get(fk) and (fk != 'priority' or moved_sh)} | {fk: None
                    for fk in ship_e.keys() - loc_e.keys() - {'priority', 'name'} - set(_FILE_ALL)}
        else:
            row.pop('name', None)
        prev = None if has_base else base_rows.get(k) if gt_d(base_rows, k) else None
        if not has_base:
            row = {fk: fv for fk, fv in row.items() if fv is not None or (prev is not None and gno(prev, fk) and (fk in prev))}
        pinned = any((d and gor2(d, 'user_pinned_fileid', 'pinned') for d in (loc_e, prev)))
        has_pf = bool(prev and any_in(_FILE_ALL, prev))
        if has_base:
            unedited = base_e is not None and _fsig(loc_e) == _fsig(base_e)
            ship_same = base_e is not None and _fsig(ship_e) == _fsig(base_e)
        else:
            unedited = not has_pf and 'fileid' in row and (gnum(loc_e, 'fileid') < gnum(ship_e, 'fileid'))
            ship_same = not (has_pf or unedited) or (has_pf and (prev['was'] if prev and 'was' in prev else gfid(ship_e) if not (prev and 'fileid' in prev)
                    else None) == gfid(ship_e) and all((geq(loc_e, fk, ship_e.get(fk)) for fk in _FILE_SIG if fk not in prev)))
        if unedited and (not pinned) or _fsig(loc_e) == _fsig(ship_e):
            row = {fk: fv for fk, fv in row.items() if fk not in _FILE_ALL and fk not in _QT958}
        else:
            if not ship_same:
                row = {**row, **{fk: loc_e.get(fk) for fk in _FILE_ALL if fk in loc_e or fk in ship_e}}
                if not (unedited and pinned):
                    row['_keep_file'] = True
                    ap_d(warnings, 'kind name local shipped base', 'rebase_conflict', loc_e['name'], *(dict(zip(_FILE_SIG,
                        _fsig(e))) if e else None for e in (loc_e, ship_e, base_e)))
            row.pop('follows', None)
        if row:
            rows[rk] = row
        else:
            rows.pop(rk, None)
    return {'rows': rows, 'top': diff['top'] if has_base else {**gmap(base_ch, 'top'), **diff['top']}, **({'warnings': warnings} if warnings else {})}

def own_list(path, mo2, s):
    same_mo2 = s.get('mo2_root') and _pnc(_pabs(mo2)) == _pnc(_pabs(s['mo2_root']))
    if path.resolve() == REPO and same_mo2 and isf(mo2 / 'ModOrganizer.exe'):
        path = Path(mo2, 'modops', REPO.name)
        doc = read_json_or(path.with_name(CHANGES)) or {'shipped': None, 'changes': {'rows': {}, 'top': {}}}
    elif not (doc := (read_json_or(path.with_name(CHANGES)) if path.resolve() != REPO else None)):
        return path
    fresh = vne(doc, 'shipped', hash_file(REPO)) or nisf(path)
    same = isf(path) and geq(doc, 'list', hash_file(path))
    if fresh:
        modops.atomic_replace_bytes(path, modops.catalogue_bytes((out := merged((shipped := read_json(REPO)), _rebase_local(shipped, read_json(path),
            doc['changes'], read_json_or(path.with_name(BASE))) if isf(path) and (not same) else doc['changes']))), make_parents=True, durable=True)
        remember(path, out, changes_of(out, shipped))
    elif not same:
        remember(path, read_json(path))
    return path

def _last(ctx):
    return pf(ctx, '.modops-last-modlist.json')

def _listed(ctx):
    return (read_json_or(at) if (at := ga(ctx, 'catalogue')) else None) or {}

def owner_rows(ctx, rows):
    last = read_json_or(_last(ctx)) or {}

    def base(n):
        return _QR102.split(n)[0]
    if not rows or (not last and '# Generated by Dragon Break' in profile_text(pf(ctx, 'modlist.txt'))):
        return []
    known = smap(key, gt(_listed(ctx), 'entries'))
    known |= {cf(n) for n in gt(last, 'rows') if n not in last['owner']}
    bases = () if last else smap(base, known)

    return [r for r in rows if not (cfin((n := r[1:].strip()), known) or base(cf(n)) in bases or n.startswith('ModOps '))
        and isd((at := mp(ctx, n))) and nany(at.glob('.modops*'))]

def carry(lines, old, own):
    floor = 0

    def name(row):
        return scf(row[1:])
    for i, row in ((i, r) for i, r in enumerate(old) if r in own):
        at = {name(l): k for k, l in enumerate(lines, 1)}
        floor = max(floor, next((at[name(o)] for o in reversed(old[:i]) if name(o) in at), 0)) + 1
        lines.insert(floor - 1, row + '\n')

def seal(ctx, done, own=None):
    rows = read_modlist_lines(ctx.profile_dir)

    def name(r):
        return r[1:].strip()
    if not rows or nisf(_last(ctx).with_name('.modops-minimal-profile.json')):
        return
    own = owner_rows(ctx, rows) if own is None else own
    write_json(_last(ctx), {'done': done, 'rows': {name(r): r[0] for r in rows}, 'owner': lmap(name, own)})

def owner_switches(ctx):
    last = read_json_or(_last(ctx)) or {}
    now = {r[1:].strip(): r[0] for r in read_modlist_lines(ctx.profile_dir)}
    cat = _listed(ctx)
    was = last['rows'] if last.get('done') else {}
    ours = [e for e in gt(cat, 'entries') if gt1(e, 'enabled') and gne(e, 'kind', 'generated')]
    off = [e for e in ours if geq(was, e['name'], '+') and geq(now, e['name'], '-')]
    back = [e for e in ours if e.get('owner_off') and geq(now, e['name'], '+')]
    for e in off:
        upd_k(e, 'profile_disabled owner_off', True, True)
    for e in back:
        del e['profile_disabled'], e['owner_off']
    if off or back:
        modops.write_catalogue(ctx.catalogue, cat)
    seal(ctx, False)

def main(argv=None):
    (parser := argparse.ArgumentParser(description=__doc__)).add_argument('--live', type=Path,
            default=modops.settings_catalog((s := modops.read_local_settings())))
    parser.add_argument('--mods', type=Path, default=Path(s['mo2_root'], 'mods') if s.get('mo2_root') else None)
    parser.add_argument('--out', type=Path, default=REPO)
    parser.add_argument('--check', action='store_true')
    made, left = export(read_json((args := parser.parse_args(argv)).live), read_json(REPO), read_json(SYNC), args.mods if args.live.resolve() != REPO else None)
    changed = made != read_json(args.out) if args.check else modops.write_catalogue(args.out, made)
    print(jdump({'mods': (count := Counter((e['kind'] for e in made['entries'] if gnf(e, 'enabled')))).total(), **count, 'only_here': left,
            'differs': bool(changed)}, indent=1))
    return int(bool(changed))
if __name__ == '__main__':
    sys.exit(main())
