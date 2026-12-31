"""Face Forward: a small generated override that repairs NPC faces whose head parts no longer exist."""
import modops_conflict_patch as cp, modops_vfs_engine as chk
from modops_decision_engine import compact_masters, read_record
from modops_shared import use_shared
use_shared(globals())
from modops_vfs_engine import (
    GAME_FACEGEN_DIRS, _origin, _pk, _plugin, _ranks, _tes4,
    iter_records, iter_subrecords, pack_grup, pack_record, pack_subrecord as _sub, read_tes4,
)
from modops_conflict_patch import MAX_MASTERS as _con_MAX_MASTERS, Skip as _con_Skip
MOD, PLUGIN, SCHEMA, RECEIPT, STATE = _QT4026
_FF = _X4662()
FACE_TAGS = frozenset(chk.FACE_SUBS)
HEAD_GROUP = _QT4025
SKIN_GROUP = m_tup(_X4518, _FF["skin_group"])
SKIN_ANCHORS = frozenset(k.encode() for k in _FF["skin_anchors"])
EXTRA_LAYOUT = {k: (v[0], _X565(v)) for k, v in _X2609(_FF)}
_DEST_TAGS = _X2610(_FF)
def _fmt(k): return f"{k[0]}:{k[1]}"
def _raw_npcs(path, keys):
    found = {}
    with _plugin(p := Path(path)) as (f, size, tes4):
        folded = cfl((names := tes4["masters"] + [p.name]))
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=(b"NPC_",)):
            if tag == b"NPC_" and (key := (_origin(folded, form), ('%08x' % (form & 0xFFFFFF)))) in keys:
                hdr, body = read_record(f, pos, end, flags)
                found[key] = (hdr, list(iter_subrecords(body)), names)
    return found
def _strings(model, win):
    return (None if not (_tes4(path := vp(model.plugins, win))["flags"] & 0x80)
            else cp.StringTables(root / path.name).resolve if (root := nx((d for d in (*(_X2611(model) or ()),
            path.parent) if cp.string_files(d / path.name)))) else False)
def _raw_by_plugin(model, pairs):
    wanted = {}
    for plugin, key in pairs: add_s(wanted, plugin, key)
    return {plugin: _raw_npcs(model.plugins[plugin], keys) for plugin, keys in wanted.items()}
def _decode(model, names, subs, strings=None):
    out = []
    for raw_tag, payload in subs:
        if (extra := EXTRA_LAYOUT.get((tag := dec_l(raw_tag)))) is None:
            parts = cp.decode_sub('ACTI' if tag in _DEST_TAGS else 'NPC_', tag, payload, names[:-1], last(names), lambda k: 'NPC_' if k and any(((k[0],
                '%08x' % k[1]) in rows for rows in _X4782(model))) else None, strings)
        elif _X524(extra, (None, len(payload))):
            raise _con_Skip(f'LAYOUT_SIZE NPC_.{tag}')
        else:
            parts = cp._split(payload, extra[1], names[:-1], last(names), 0)
        ap(out, raw_tag, parts)
    return out
_FG_G = _X164(GAME_FACEGEN_DIRS)
def facegen_asset_paths(defining_master, form_id, *, is_esl=False):
    return ('{}/{}/{}.nif'.format(_FG_G, (m := cf(defining_master)), (h := ('%08x' % (int(form_id) & (0xFFF if is_esl else 0xFFFFFF))))),
            'textures/actors/character/facegendata/facetint/{}/{}.dds'.format(m, h))
def _fg_k(model, k):
    p = gor(model.plugins, k[0], nx((v for n, v in _X4783(model) if cf(n) == _X84(k))))
    return facegen_asset_paths(k[0], i16(k[1]), is_esl=_X566(_X84(k)) or bool(p and _tes4(p)['flags'] & 512))
def _live_npcs(model):
    for k in sorted({k for rows in _X4782(model) for k in rows}):
        if k != _QT4024 and (w := model.winner(k)) is not None and not _X2613(row := g2(model.records, w, k, {})):
            yield k, w, row
def facegen_parity(model):
    out = []
    seen = set()
    prov = _X2612(model)
    for r in _X2611(model) or ():
        for sub in (_FG_G, 'textures/actors/character/facegendata/facetint'):
            if isd(base := Path(r) / sub):
                try:
                    with os.scandir(base) as mds:
                        for md in mds:
                            with _sup(OSError):
                                if md.is_dir():
                                    with os.scandir(md.path) as fes:
                                        for fe in fes:
                                            with _sup(OSError):
                                                if fe.is_file():
                                                    seen.add(f'{sub}/{cf(md.name)}/{cf(fe.name)}')
                except OSError:
                    pass

    def has(kind, k, rel):
        return callable(prov) and bool(prov(kind, k)) or cf(rel) in seen
    for k, w, _ in _live_npcs(model):
        nr, dr = _fg_k(model, k)
        if (hn := has('geom', k, nr)) != (hd := has('tint', k, dr)):
            _X2614(out, _fmt(k), w, nr, dr, hn, hd)
    return out
def detect(model):
    flagged = []
    for key, win, row in _live_npcs(model):
        parts = [dec_u(p) for t, p in row["face"] if t == b"PNAM"]
        status, _, _, plugin, src, geom, _ = model.assess(key)
        usable = bool(src and plugin and geom and all(model.tables.exists(dec_u(p)) for t, p in src["face"] if t == b"PNAM"))
        if parts and nall((model.tables.exists(p) for p in parts)): ap(flagged, key, win, plugin if usable else None, row)
        elif usable and status == "mismatch" and plugin != win and _X2615(geom):
            in_m = False
            if _X2616(geom) and gne(model.owner, plugin, geom[1]) and (shapes := [e for p in parts if (e := model.tables.edids.get(p))]):
                for rel in (_fg_k(model, key)[0], '{}/{}/{}.nif'.format(_FG_G, key[0], key[1])):
                    try:
                        in_m = all_in(shapes, rbytes(model.mods_dir / geom[1] / rel))
                        break
                    except OSError: pass
            in_m or ap(flagged, key, win, plugin, row)  # a later plugin clobbered the FaceGen face
    return flagged
def _split_face(subs, face): return [(t, p) for t, p in subs if (t in FACE_TAGS) == face]
def _resolve_limit(max_masters, single_plugin):
    return min(_con_MAX_MASTERS, (_con_MAX_MASTERS if single_plugin else 250) if max_masters is None else int(max_masters))
def build_partitioned(model, flagged, *, max_masters=None, single_plugin=False):
    limit = _resolve_limit(max_masters, single_plugin)
    rec_cap = _con_MAX_MASTERS if not single_plugin and max_masters is None else limit
    rows = [(k, w, s) for k, w, s, _ in flagged if s]
    raw = _raw_by_plugin(model, [(w, k) for k, w, _ in rows])
    src_raw = _raw_by_plugin(model, [(s, k) for k, _, s in rows])
    strings = {w: _strings(model, w) for w in raw}
    skipped = []
    plans = []
    rank = {}
    display = {}
    for key, win, source in rows:
        if key not in raw[win] or key not in src_raw[source]:
            continue
        (header, subs, names), (_, s_subs, s_names), opaque = (sub2(raw, win, key), sub2(src_raw, source, key), None)
        folded = cfl(names)
        try:
            _X2617((_c0 := strings[win]) is False, _con_Skip)
            face = _decode(model, s_names, _split_face(s_subs, True))
            try:
                body = _decode(model, names, _split_face(subs, False), _c0)
            except _con_Skip as exc:
                if _c0:
                    raise
                body = [(t, [p]) for t, p in _split_face(subs, False)]
                opaque = exc.reason
            ban(lgt((needs := (cp.origins_of(face + body) | {cf(win), _X84(key)} | set(folded if opaque else ()))), rec_cap),
                'MORE_THAN_%s_MASTERS' % rec_cap, _con_Skip)
        except _con_Skip as exc:
            ap(skipped, key, exc.reason)
            continue
        for source_names in (names, s_names):
            last = -1
            for name in source_names:
                last = model.position.get((low := name.casefold()), last)
                rank.setdefault(low, last)
                display.setdefault(low, name)
        h_spot = nx((i for i, (t, _) in enumerate(subs) if t in HEAD_GROUP))
        if h_spot is None:
            h_spot = b_tags.index(b'DNAM') + 1 if b'DNAM' in (b_tags := _X522(body)) else nx(((i for i, (t,
                _) in enumerate(subs) if t in FACE_TAGS)), len(body))
        ap(plans, key, win, source, header, body, face, h_spot, folded, opaque, needs)
    order_r = _ranks(sk(rank, rank.get))

    def _op_ok(used_s, items):
        cm, _ = compact_masters(used_s, order_r)
        return all((_X4852(p, cm[:_X567(p)]) and (not (_X2619(p) and lgt(cm, _X567(p)))) for p in items if p[8]))
    buckets = []
    for pl in sk(plans, _X2620):
        _h0 = pl[8]
        if _h0 and not _op_ok(pl[9], [pl]):
            ap(skipped, pl[0], _h0)
            continue
        if (hit := nx((b for b in buckets if lle((u := (b[0] | pl[9])), limit) and (not (_h0 or any((p[8] for p in b[1]))) or _op_ok(u, [*b[1], pl]))))):
            _X2621(hit, pl[9])
            _X2622(hit, pl)
        elif single_plugin and buckets:
            ap(skipped, pl[0], not lgt(_X300(buckets) | pl[9], limit) and _h0 or 'MORE_THAN_%s_MASTERS' % limit)
        else:
            ap(buckets, _X2623(pl), [pl])
    parts = []
    for b_used, b_list in buckets:
        used = set(b_used)
        b_lim = max(limit, len(used))
        for full in sk(smap(_X2624, b_list), lambda ns: (-len(ns), ns)):
            if nany((_X318(m) for m in full)) and lle((u := (used | set(full))), b_lim) and (nany((p[8] for p in b_list)) or _op_ok(u,
                b_list)):
                used = u
        masters, fid = compact_masters(used, order_r)
        records = []
        kept_b = []
        for key, win, source, header, out, face, spot, folded, opaque, _ in b_list:
            if opaque and (masters[:len(folded)] != folded or (_X568(opaque) and lgt(masters, len(folded)))):
                ap(skipped, key, opaque)
                continue
            out = list(out)
            (skin := [r for r in face if _X524(r, HEAD_GROUP)]).sort(key=lambda r: SKIN_GROUP.index(r[0]) if _X569(r, SKIN_GROUP[:4]) else 4)
            spot = min(spot, len(out))
            out[spot:spot] = (head_part := _X2625(face, HEAD_GROUP))
            place = anchors[-1] + 1 if (anchors := [i for i, (tag, _) in enumerate(out) if tag in SKIN_ANCHORS and i >= spot]) else spot + len(head_part)
            out[place:place] = skin
            ap(records, pack_record(header, b''.join((_sub(t, cp.encode_parts(p, fid)) for t, p in out)), fid((key[0], i16(key[1])))))
            ap(kept_b, key, win, source)
        if kept_b:
            head = _sub(b'HEDR', _pk('<fII', 1.7, len(kept_b), 2048)) + _sub(b'CNAM', b'ModOps\x00') + b''.join((_sub(b'MAST', cp.encode_master(display[m])) + _sub(b'DATA', b'\x00' * 8) for m in masters))
            blob = b'TES4' + _pk('<IIIIHH', len(head), 512, 0, 0, 44, 0) + head + pack_grup(b'NPC_', b''.join(records))
            ap(parts, f'ModOps - Face Forward {len(parts) + 1}.esp' if parts else PLUGIN, blob, kept_b)
    return (parts, skipped)
def build(model, flagged, *, max_masters=None):
    parts, skipped = build_partitioned(model, flagged, max_masters=max_masters, single_plugin=True)
    return (_X164(parts), _X532(parts), skipped) if parts else (b'', [], skipped)
def validate(path, model, kept, flagged_rows):
    _a0 = (problems := []).append
    rows = chk.npc_records(path)
    winners = _raw_by_plugin(model, [(w, k) for k, w, _ in kept])
    donors = _raw_by_plugin(model, [(s, k) for k, _, s in kept])
    built = _raw_npcs(path, {k for k, _, _ in kept})
    strings = {w: _strings(model, w) for w in winners}
    for key, win, source in kept:
        fk = _fmt(key)
        if (row := rows.get(key)) is None:
            _a0("MISSING_RECORD " + fk)
            continue
        for tag, payload in row["face"]:
            if tag == b"PNAM" and not model.tables.exists(dec_u(payload)): _a0("DANGLING_PNAM " + fk)
        (_, orig, o_names), (_, donor, d_names), (_, mine, m_names) = sub2(winners, win, key), sub2(donors, source, key), built[key]
        try: f_ok = sk(_decode(model, d_names, _split_face(donor, True)), _X1037()) == sk(_decode(model, m_names, _split_face(mine, True)), _X1037())
        except _con_Skip: f_ok = False
        f_ok or _a0("FACE_CHANGED " + fk)
        _h0 = strings[win]
        if _h0 is False: same = False
        else:
            try: same = _decode(model, o_names, _split_face(orig, False), _h0) == _decode(model, m_names, _split_face(mine, False))
            except _con_Skip as exc:
                same = (not _h0) and _split_face(orig, False) == _split_face(mine, False) and cfl(m_names[:len(o_names)]) == cfl(o_names) and not (_X568(exc.reason) and len(m_names) - 1 > len(o_names))
        same or _a0("NON_FACE_CHANGED " + fk)
    return problems
def fingerprint(ctx_like, mo2, profile_dir):
    import modops_rules as rules
    try: return rules.digest(rules.inputs(SimpleNamespace(mo2=Path(mo2), profile_dir=Path(profile_dir),
            game=_X936(game) if (game := _X570(ctx_like)) else None), rules.RULES["face_forward"]))
    except OSError: return
def _load_order(ctx_like):
    model = chk.FaceModel(ctx_like['mods_dir'], (mods := [m for m in ctx_like['mods_lowest_first'] if cfne(m, MOD)]), (gd := _X570(ctx_like)), [n for n
    in _X2626(ctx_like) if not _X571(n)] or None, wanted=None, implicit=_X2627(ctx_like), dry=_X2628(ctx_like))
    model.roots = [Path(ctx_like['mods_dir'], m) for m in reversed(mods)] + ([Path(gd)] if gd else [])
    return model
def owned(folder): return is_dict(r := read_json_or(Path(folder, RECEIPT))) and _X21(r, SCHEMA) and _X22(r, MOD)
def run(ctx_like, mo2, state_path, *, enabled=True, max_masters=None, partition=None):
    state = read_json_or((_c0 := Path(state_path)), {})
    if (folder := _X6(mo2, MOD)).exists() and (not owned(folder)) and (_X4519(folder) or nall((_X572(cf(p.name)) or _X2629(p.name, RECEIPT + '.') for p in folder.iterdir()))):
        return _X2630()
    if not enabled:
        if (removed := folder.is_dir()):
            _X1283(folder)
        write_json(_c0, mk('schema fingerprint npcs status unfixed plugins facegen_parity_mismatches', SCHEMA, None, [], 'DISABLED', [], [], []), indent=1)
        return {'status': 'DISABLED', 'changed': removed}
    cfg_k = [(do_part := _X2631(ctx_like) if partition is None else bool(partition)), _resolve_limit(max_masters, not do_part), (f_cht := _X2632(ctx_like))]
    digest = fingerprint(ctx_like, mo2, _c0.parent)
    mark = read_json_or(_X2633(_c0), {})
    rec = read_json_or(folder / RECEIPT, {})
    r_plugs = [p for p in _X82(rec) if is_text(p) and p] or [PLUGIN]
    dir_ok = owned(folder) and _X308(rec, digest) and _X573(rec, cfg_k) and _X574(rec) and ({ncf(p) for p in folder.iterdir() if isf(p) and _X523(p)} == cfs(r_plugs)) if (has_npcs := _X2634(state)) else _X4520(folder)
    if digest and (not (is_dict(mark) and mark and _X2635(mark))) and (not (has_npcs and _X2636().damaged(folder,
        _X574(rec)))) and _X308(state, digest) and _X21(state, SCHEMA) and _X573(state, cfg_k) and dir_ok:
        return _X2637('status changed npcs unfixed plugins facegen_parity_mismatches', False, _X329(state), _X4255(state),
            r_plugs if has_npcs else [], _X4256(state))
    flagged = detect((model := _load_order(ctx_like)))
    par = facegen_parity(model)[:50]
    parts, skipped = build_partitioned(model, flagged, max_masters=max_masters, single_plugin=not do_part)
    kept = [row for _, _, kb in parts for row in kb]
    pnames = _X522(parts)
    changed = False
    unfixed = [(_fmt(k), 'NO_FACEGEN_SOURCE') for k, _, s, _ in flagged if not s] + [(_fmt(k), r) for k, r in skipped]
    if not kept:
        if folder.is_dir():
            _X1283(folder)
            changed = True
        result = mk('status changed npcs unfixed plugins facegen_parity_mismatches', 'UNFIXABLE' if flagged else 'NONE_FLAGGED', changed, [], unfixed, [],
            par)
    else:
        had_dir = folder.exists()
        temps = []
        prev_b = {}
        swapped = []
        mkdirs(folder)

        def _clean_new():
            for tp_, _, _ in temps:
                unlink_ok(tp_)
            (had_dir or owned(folder)) or rm_tree(folder)
        try:
            for pname, blob, kept_b in parts:
                (temp := (folder / (pname + '.tmp'))).write_bytes(blob)
                ap(temps, temp, pname, blob)
                if (probs := (validate(temp, model, kept_b, flagged) or (['CHT_FILL_MASTER_FORBIDDEN:' + pname] if f_cht and amap(_X318, read_tes4(blob, len(blob))['masters']) else []))):
                    _clean_new()
                    return _X2638('status changed problems facegen_parity_mismatches', False, probs[:10], par)
            prev_b = {pn: rbytes(folder / pn) for _, pn, _ in temps if isf(folder / pn)}
            for tp_, pn, _ in temps:
                _X914(tp_, folder / pn)
                ap(swapped, pn)
            write_json(folder / RECEIPT, mk('schema mod plugins fingerprint cfg npcs files facegen_parity_mismatches', SCHEMA, MOD, pnames, digest, cfg_k,
                (names := lmap(_fmt, _X522(kept))), {pn: sha256_bytes(b) for _, pn, b in temps}, par), indent=1)
        except BaseException:
            for pn in reversed(swapped):
                _X1587(lambda p=folder / pn, d=prev_b[pn]: arb_d(p, d), OSError) if pn in prev_b else unlink_ok(folder / pn)
            _clean_new()
            raise
        p_cf = cfs(pnames)
        for old_p in _X1017(folder):
            if isf(old_p) and (_X571(old_p.name) and _X523(old_p) and cfnin(old_p.name, p_cf)
                or _X572(cf(old_p.name)) or _X2629(old_p.name, RECEIPT + '.')):
                _X1587(lambda q=old_p: unlink_ok(q), OSError)
        result = _X2639('status changed npcs unfixed plugins facegen_parity_mismatches', True, names, unfixed, pnames, par)
    write_json(_c0, mk('schema fingerprint cfg npcs status unfixed plugins facegen_parity_mismatches', SCHEMA, digest, cfg_k, result['npcs'],
        result['status'], unfixed, result['plugins'], par), indent=1)
    return result
