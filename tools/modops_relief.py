"""4-Layer Safe ESP/ESL/Ref-Handle Relief, Transaction Journal, Unwind-Floor Restore & Batch Pack ESL BSA."""
import errno, stat, zlib
from modops_conflicts import COMPRESSED, decompress_record, is_master_plugin, iter_records, iter_subrecords, ordered_mods, pack_grup, plugin_paths, read_tes4
from modops_shared import use_shared
from modops_vfs_engine import all_dependents, all_form_version_44, archive_receipt, bsa_inventory, build_reference_index, count_refs, load_order_problems, partition_dependents, save_blocker
use_shared(globals(), "relief_c")
from modops_decision_engine import tes4_bytes
_ESM = 1
_ESL = 512
_PERSIST = 1024
_PK = _spk
_SHA = sha256_bytes
_E_BIN = (*_E_OV, zlib.error)
_SKIP_P = cfs((_MERGE_MOD, _PACK_MOD))
_CP_INV = ("ModOps - Conflict Patch.esp",)
def _utc(): return _dt_cls.now(_tz_cls.utc)
def _now(): return _utc().strftime("%Y-%m-%dT%H:%M:%SZ")
def _wj(p, d): write_json(p, d, durable=True)
def _clear_ro(p):
    if exi(p): try_or(lambda: os.chmod(p, stat.S_IWRITE | stat.S_IREAD), None, OSError)
def _arb(p, b):
    _clear_ro(p)
    atomic_replace_bytes(p, b, make_parents=False, durable=True)
def _ridx(ctx, cands, ridx): return build_reference_index(ctx, cands, progress_every=0) if ridx is None else ridx
def _act_txs(ctx): return _X502(load_tx_log(ctx)["transactions"])
def _z1252(s): return _X475(s) + b"\0"
def _z1252_s(s):
    try: return _X503(s) + b"\0"
    except UnicodeEncodeError as exc: raise ValueError("BSA_NON_CP1252_PATH: %s" % s) from exc
def _mdir(ctx, m): return _X132(ctx) if cfeq(m, 'overwrite') else mp(ctx, m)
def _abs_p(ctx, x):
    return p if (p := Path(x)).is_absolute() else (m2(ctx, x) if sl(x).lower().startswith(("modops/", "overwrite/")) else mp(ctx, x))
def _is_imm(ctx, mod):
    return bool(mod and _X52(ctx) and isf(_X461(ctx)) and __import__("modops_adopt").is_adopted_immutable(mod, ctx))
def _move_stash(src, dst):
    mkdirp((dst := Path(dst)))
    _clear_ro(dst)
    try: os.replace(src, dst)
    except OSError as exc:
        if _X173(exc) != errno.EXDEV and _X152(exc) != 17: raise
        _copy_durable(src, dst)
        _clear_ro(src)
        Path(src).unlink()
def _put_psnap(ctx, psnap):
    for fn, txt in psnap.items():
        if is_text(txt): write_profile_text(pf(ctx, fn), txt)
        elif txt is None: unlink_ok(pf(ctx, fn))
def _need_bak(p, sha, lbl, read=True):
    ban(nisf(p), "RELIEF_BACKUP_MISSING: %s" % p)
    if read:
        ban(_SHA(b := rbytes(p)) != sha, "RELIEF_BACKUP_HASH_MISMATCH: %s" % lbl)
        return b
    ban(hash_file(p) != sha, "RELIEF_BACKUP_HASH_MISMATCH: %s" % lbl)
def _copy_durable(src, dst):
    mkdirp(dst := Path(dst))
    with _X74(Path(src)) as inf:
        fd, name = tempfile.mkstemp(dir=dst.parent, prefix=dst.name + ".", suffix=".tmp")
        tmp = Path(name)
        try:
            with os.fdopen(fd, "wb") as outf:
                while chunk := inf.read(1 << 20): outf.write(chunk)
                outf.flush()
                os.fsync(outf.fileno())
            _clear_ro(dst)
            os.replace(tmp, dst)
        except BaseException:
            unlink_ok(tmp)
            raise
def load_tx_log(ctx):
    if nisf((p := pf(ctx, TX_FILE))):
        return {"schema": TX_SCHEMA, "transactions": []}
    ban(ndict((d := read_json_or(p, None))) or _X504(d, TX_SCHEMA) or nlist(d.get("transactions")), "RELIEF_TX_LOG_CORRUPT: %s" % p)
    return d
def _save_tx(ctx, doc):
    mkdirs(ctx.profile_dir)
    _wj(pf(ctx, TX_FILE), doc)
def _snap_txts(ctx): return {fn: (profile_text(p) if isf(p := pf(ctx, fn)) else None) for fn in _PROFILES_FN}
def _rec(layer, action, plug, mod, nsha, *, bak="", osha="", hedr=False, fmap=None, cr=(), inv=(), **kw):
    return {**mk(_REC_KEYS, RELIEF_SCHEMA, int(layer), action, plug, mod, bak, osha, nsha, bool(hedr), fmap or {}, list(cr), sorted(uniq(inv)), _now()), **kw}
def _rpaths(mdir, plug, layer): return (Path(mdir, '.modops-relief/{}.L{}.json'.format(plug, layer)), Path(mdir, ".modops-relief/" + plug + ".json"))
def record_receipt(mdir, plug, rec):
    mkdirs(Path(mdir, ".modops-relief"))
    for rp in (ps := _rpaths(mdir, plug, g0(rec, "layer"))): _wj(rp, rec)
    return vs(ps, 1)
def _step6_p(ctx, g):
    gc = cf(g)
    return nx((mp(ctx, mod, rfn) for k, mod, rfn in _STEP6_MAP if gc.startswith(k)))
def _bump_inv(ctx, doc, inv):
    if not inv: return
    imap = sdd(doc, "invalidated_at")
    for g in inv:
        p = _step6_p(ctx, g)
        imap[g] = float(fmtime(p) or 0.0) if p and isf(p) else 0.0
def record_tx(ctx, layer, action, recs, *, invalidated=(), created_plugins=(), profile_snap=None, stashed_files=()):
    doc = load_tx_log(ctx)
    tid = '{}-L{}-{}'.format(_utc().strftime("%Y%m%dT%H%M%SZ"), layer, uuid.uuid4().hex[:6])
    for r in recs: r.setdefault("tx_id", tid)
    row = mk(_TX_KEYS, tid, int(layer), action, "ACTIVE", list(recs), list(created_plugins), sorted(uniq(invalidated)), profile_snap or {}, _now())
    if stashed_files: row["stashed_files"] = list(stashed_files)
    vapp(doc, "transactions", row)
    _bump_inv(ctx, doc, invalidated)
    _save_tx(ctx, doc)
    return tid
def _commit(ctx, layer, action, items, *, inv=(), cr=(), psnap=None, stashed=()):
    items = list(items)
    for _, _, r in items:
        if (rm := _X505(r)) and cfnin(rm, _SKIP_P): ban(_is_imm(ctx, rm), "RELIEF_IMMUTABLE_MOD: %s" % rm)
    tid = record_tx(ctx, layer, action, _X506(items), invalidated=inv, created_plugins=cr, profile_snap=psnap, stashed_files=stashed)
    for mdir, plug, rec in items:
        rec["tx_id"] = tid
        record_receipt(mdir, plug, rec)
    if inv: invalidate_step6_receipts(ctx, inv)
    return tid
def _bak_rel(mdir, plug, layer):
    return base if nexi(Path(mdir, (base := '.modops-relief/{}.L{}.orig'.format(plug, layer)))) else '.modops-relief/{}.L{}.{}.orig'.format(plug, layer,
        uuid.uuid4().hex[:6])
def _flip(path, bit, layer):
    ban(_X507(data := rbytes(path)) or nsw(data, b'TES4'), 'UNREADABLE_PLUGIN: %s' % path)
    struct.pack_into('<I', (buf := bytearray(data)), 8, _X508(buf) | bit)
    arb_d(path.parent / (bak := _bak_rel(path.parent, path.name, layer)), data)
    _arb(path, (nb := bytes(buf)))
    return (bak, _SHA(data), _SHA(nb))
def sync_l2_receipt(ctx, mod, plug, ob, nb, fmap, *, hedr_upgraded=False, invalidated=()):
    ban(_is_imm(ctx, mod), "RELIEF_IMMUTABLE_MOD: %s" % mod)
    arb_d((mdir := _mdir(ctx, mod)) / (bak := _bak_rel(mdir, plug, 2)), ob)
    return _commit(ctx, 2, 'l2_compact', [(mdir, plug, _rec(2, 'l2_compact', plug, mod, _SHA(nb), bak=bak, osha=_SHA(ob), hedr=hedr_upgraded,
        fmap={'0x%08X' % k: '0x%08X' % v for k, v in fmap.items()}, inv=invalidated))], inv=invalidated)
def _sync_rpaths(doc, md, plug, lay):
    mk_cf = cf(md.name)
    pk = cf(plug)
    same = by_veq((rem := [r for tt in doc['transactions'] if _X509(tt) for r in _X510(tt) if _X511(r) and _X223(r) == pk and (cf(_X505(r)) == mk_cf)]), 'layer', lay)
    for k_i, rp_f in enumerate(_rpaths(md, plug, lay)):
        if (prev := (last(same) if k_i == 0 and same else last(rem) if k_i == 1 and rem else None)) is not None:
            _wj(rp_f, prev)
        elif isf(rp_f) and is_dict((d := read_json_or(rp_f, None))) and (k_i == 0 or _X512(d, lay)):
            upd_k(d, 'status restored_at', 'RESTORED', _now())
            _wj(rp_f, d)
    return bool(same)
def _prune_baks(ctx, doc, baks, stashes=()):
    act = _act_txs(ctx) if doc is None else _X502(doc["transactions"])
    abaks = {cf(str(_mdir(ctx, _X505(r)) / _X513(r))) for t in act for r in _X510(t) if r.get("backup_rel") and _X511(r)}
    for bp in baks:
        if cfnin(str(bp), abaks):
            _clear_ro(bp)
            unlink_ok(bp)
    if stashes:
        ast_ = {cf(str(_abs_p(ctx, s["stash"]))) for t in act for s in _X514(t) if s.get("stash")}
        for sp in stashes:
            if cfnin(str(sp), ast_):
                _clear_ro(sp)
                unlink_ok(sp)
def mark_plugin_restored(ctx, plug, *, layer=2):
    doc, key, inv, baks, mods_hit, changed = load_tx_log(ctx), cf(plug), set(), [], [], False
    ban(any(_X509(tx) and _X515(tx) > max(layer, 2) and (
        any(_X223(r) == key and _X511(r) for r in _X510(tx))
        or any(cf(Path(_X516(s)).name) == key for s in _X514(tx))
        or any(cf(Path(a).name) == key for a in _X517(tx) if a)
    ) for tx in doc["transactions"]), "RELIEF_HIGHER_LAYER_ACTIVE: %s" % plug)
    for tx in reversed(doc["transactions"]):
        if gne(tx, "status", "ACTIVE") or vne(tx, "layer", layer): continue
        hit = False
        for r in (recs := _X510(tx)):
            if _X223(r) == key and _X511(r):
                r["restored_at"], hit, changed = _now(), True, True
                if (rm := _X505(r)):
                    ap(mods_hit, (md := _mdir(ctx, rm)), r['plugin'])
                    if _X513(r): ap(baks, md / r["backup_rel"])
        if hit:
            inv.update(_X377(tx))
            if all(r.get("restored_at") for r in recs) and not (tx.get("created_plugins") or tx.get("stashed_files") or tx.get("profile_backup")):
                upd_k(tx, "status restored_at", "RESTORED", _now())
    if changed:
        _bump_inv(ctx, doc, inv)
        for md, pn in mods_hit: _sync_rpaths(doc, md, pn, layer)
        _save_tx(ctx, doc)
        _prune_baks(ctx, doc, baks)
        if inv: invalidate_step6_receipts(ctx, inv)
    return sorted(inv)
def active_reverse_formid_map(ctx):
    rev = {}
    for tx in _act_txs(ctx):
        for r in _X510(tx):
            if veq(r, 'layer', 2) and _X511(r) and is_dict((fm := r.get('formid_map'))):
                pk = _X223(r)
                pairs = []
                for o, n in fm.items():
                    try:
                        ap(pairs, i16(str(o)) & 16777215, i16(str(n)) & 16777215)
                    except ValueError:
                        pass
                prev = {oid: rev.pop((pk, oid), oid) for oid, _ in pairs}
                for oid, nid in pairs:
                    if (orig := prev[oid]) != nid:
                        rev[pk, nid] = orig
    return rev
def _inv_fresh(ctx, g, ts):
    return bool((p := _step6_p(ctx, g)) and isf(p) and (fmtime(p) or 0.0) > ts)
def pending_invalidations(ctx):
    return sorted((g for g, ts in imap.items() if not _inv_fresh(ctx, g, float(ts or 0)))) if (imap := gmap((doc := load_tx_log(ctx)),
        'invalidated_at')) else sorted({g for tx in _X502(doc['transactions']) for g in _X377(tx)})
def invalidate_step6_receipts(ctx, generators=None):
    removed, cleared = [], set()
    targets = cfs(pending_invalidations(ctx) if generators is None else generators)
    for k, mod, rfn in _STEP6_MAP:
        if any_sw(targets, k) and isf((p := mp(ctx, mod, rfn))):
            unlink_ok(p)
            if nisf(p):
                ap(removed, str(p))
                cleared.add(k)
    if cleared and isf(pf(ctx, TX_FILE)):
        doc = load_tx_log(ctx)
        if (imap := gmap(doc, 'invalidated_at')) and any(cf(g).startswith(tuple(cleared)) and imap[g] for g in imap):
            for g in list(imap):
                if cf(g).startswith(tuple(cleared)): imap[g] = 0.0
            _save_tx(ctx, doc)
    return removed
def _tx_artifacts(ctx, tx):
    out = []
    seen = set()
    owned_dirs = {cf(str(mp(ctx, m))) for m in (_PACK_MOD, _MERGE_MOD)}
    for art in _X517(tx):
        cands = [(p := _abs_p(ctx, art))]
        if extcf_in(p, _QT4058) and cfin(str(p.parent), owned_dirs):
            cands.extend((p.with_suffix('.bsa'), p.with_name(p.stem + ' - Textures.bsa')))
        for q in cands:
            if isf(q) and (k := cf(str(q))) not in seen:
                seen.add(k)
                ap(out, q)
    return out
def restore_relief(ctx, *, layer=None, plugin=None, tx_id=None, dry_run=False):
    doc = load_tx_log(ctx)
    act = [(i, t) for i, t in enumerate(doc['transactions']) if _X509(t)]
    _cfp = lambda p: cf(str(p))
    res = lambda st, fl, uw=(), rp=(), rm=(): mk(_RES_KEYS, 'modops.relief-restore.v1', st, fl, list(uw), list(rp), list(rm))
    if not act:
        return res('NOOP', layer)

    def _keys(t):
        ps = set()
        ks = set()
        for r in _X510(t):
            if _X362(r) and _X511(r):
                ps.add((k := _X223(r)))
                ks.add(k)
                if _X505(r):
                    ks.add(_cfp(_mdir(ctx, r['mod']) / r['plugin']))
        for rel in (*(a for a in _X517(t) if a), *(o for s in _X514(t) if (o := _X516(s)))):
            ps.add((nk := ncf((p := _abs_p(ctx, rel)))))
            ks.update((_cfp(p), nk))
        return (ps, ks, {scf(_X24(ln)) for ln in pb.splitlines() if ln.strip() and _X292(ln.strip())} if is_text((pb := _X518(t).get('plugins.txt'))) else None)
    am = dict(act)
    kc = {i: _keys(t) for i, t in act}
    if tx_id is not None:
        if not (seed := {i for i, t in act if geq(t, 'tx_id', tx_id)}):
            return res('NOOP', layer)
        fl = min((_X515(am[i]) for i in seed))
    elif plugin:
        lo = 1 if layer is None else int(layer)
        if not (hits := [_X515(t) for i, t in act if cfin(plugin, sub2(kc, i, 0)) and _X515(t) >= lo]):
            return res('NOOP', layer)
        fl = (fl0 := min(hits))
        seed = {i for i, t in act if _X515(t) >= fl0}
    else:
        fl = 1 if layer is None else int(layer)
        seed = {i for i, t in act if _X515(t) >= fl}
    if not seed:
        return res('NOOP', fl)
    todo_idx = set(seed)
    while (add := {j for j, tj in act if j not in todo_idx and any((i < j and (_X515(tj) > _X515(am[i]) or sub2(kc, j, 1) & sub2(kc, i, 1)
        or (bool(_X518(tj)) and bool(_X518(am[i]))) or (_X519(kc[i]) and bool(sub2(kc, j, 0) - sub2(kc, i,
            2)))) for i in todo_idx))}):
        todo_idx |= add
    todo = sk([(i, am[i]) for i in todo_idx], lambda x: -x[0])
    vp_d = {}
    vs_d = {}
    cr_d = {}
    for _, tx in todo:
        cr_cf = {_cfp(_abs_p(ctx, a)) for a in _X517(tx) if a}
        for r in reversed(_X510(tx)):
            if _X511(r) and gstr(r, 'plugin'):
                if (rm := _X505(r)) and _cfp((md := _mdir(ctx, rm)) / r['plugin']) in cr_cf:
                    cr_d[id(r)] = (md, r['plugin'])
                else:
                    ban(not (rm and _X513(r)), 'RELIEF_BACKUP_MISSING: %s' % _X362(r))
                    _need_bak((bp := (_mdir(ctx, rm) / r['backup_rel'])), r.get('orig_sha256'), r['plugin'], False)
                    vp_d[id(r)] = (_mdir(ctx, rm), r['plugin'], bp)
        for sf in _X514(tx):
            ban(not (gstr(sf, 'stash') and _X516(sf)), 'RELIEF_BACKUP_MISSING: %s' % sf)
            _need_bak((sp := _abs_p(ctx, sf['stash'])), _X20(sf), sf.get('orig'), False)
            vs_d[id(sf)] = (_abs_p(ctx, sf['orig']), sp)
    if dry_run:
        return res('DRY_RUN', fl, [t['tx_id'] for _, t in todo], [sub2(vp_d, id(r), 1) for _, t in todo for r in reversed(_X510(t)) if id(r) in vp_d], uniq([str(q) for _, t in todo for q in _tx_artifacts(ctx, t)]))
    rp = []
    rm = []
    uw = []
    inv = set()
    for _, tx in todo:
        baks = []
        stashes = []
        lay = _X515(tx)
        restore_tgts = {_cfp(it[0] / it[1]) for r in _X510(tx) if (it := vp_d.get(id(r)))} | {_cfp(it[0]) for sf in _X514(tx) if (it := vs_d.get(id(sf)))}
        for q in _tx_artifacts(ctx, tx):
            if isf(q) and _cfp(q) not in restore_tgts:
                _clear_ro(q)
                q.unlink()
                ap(rm, str(q))
        for r in reversed(_X510(tx)):
            if (it := vp_d.get(id(r))) is not None:
                md, plug, bp = it
                _copy_durable(bp, md / plug)
                r['restored_at'] = _now()
                ap(rp, plug)
                ap(baks, bp)
                if not _sync_rpaths(doc, md, plug, lay) and lay == 2 and isd((cd := (md / '.modops-compact'))) and any((exi(cd / (plug
                    + s)) for s in _QT4055)):
                    archive_receipt(cd, plug)
            elif (cr_it := cr_d.get(id(r))) is not None:
                r['restored_at'] = _now()
                for rp_f in _rpaths(*cr_it, lay):
                    unlink_ok(rp_f)
        for sf in reversed(_X514(tx)):
            if (it := vs_d.get(id(sf))) is not None:
                _copy_durable(it[1], it[0])
                ap(stashes, it[1])
        _put_psnap(ctx, _X518(tx))
        inv.update((ig_ := _X377(tx)))
        upd_k(tx, 'status restored_at', 'RESTORED', _now())
        ap(uw, tx['tx_id'])
        _bump_inv(ctx, doc, ig_)
        _save_tx(ctx, doc)
        _prune_baks(ctx, doc, baks, stashes)
    if inv:
        invalidate_step6_receipts(ctx, inv)
    return res('RESTORED', fl, uw, rp, uniq(rm))
def _body(data, pos, end, flags): return decompress_record(data[pos + 24:end], 64 << 20) if flags & COMPRESSED else data[pos + 24:end]
def _sub_bit0(body, tag): return any(pl and (pl[0] & 1) for _t, pl in iter_subrecords(body, wanted={tag}))
def _sb(ctx, plug, ok, saves): return save_blocker(ctx, plug, owner_override=ok, inventory=saves, all_profiles=True)
def _has_interior_cell(data):
    try:
        for pos, kind, flags, _f, end, _d in iter_records(data, len(data), read_tes4(data, len(data))['start']):
            if kind == b'CELL' and _sub_bit0(_body(data, pos, end, flags), b'DATA'):
                return True
    except _E_BIN:
        return True
    return False
def _rb_flips(flipped):
    for p_, orig, bp in reversed(flipped):
        try:
            _arb(p_, orig)
        except OSError:
            continue
        _clear_ro(bp)
        unlink_ok(bp)
def apply_layer1(ctx, candidates, *, reference_index=None, engine_fixes=None, allow_save_loss=False, dry_run=False):
    from modops_stability import check_engine_fixes, eligibility, scan_formids
    if not candidates:
        return ([], [], None)
    esl_ok = gb(check_engine_fixes(ctx) if engine_fixes is None else engine_fixes, 'bESLCellLoadBug')
    l1_h = _X520(ridx := _ridx(ctx, candidates, reference_index))
    saves = _X521(ridx)
    vis = try_or(lambda: _active_vis(ctx)[1], {}, OSError)
    ok_c = []
    skp = []
    seen = set()
    for c in candidates:
        plug = c['plugin']
        mod = _X361(c)
        if (pk := cf(plug)) in seen:
            continue
        path = (_mdir(ctx, mod) / plug) if mod else None
        if (why := ('NOT_REGULAR_ESP' if Path(plug).name != plug else 'NOT_VFS_WINNER' if (v_win := cg(vis, plug)) is not None and path
            and (scf(_op_abspath(str(v_win['path']))) != scf(_op_abspath(str(path)))) else None)):
            ap_d(skp, 'plugin mod status reason', plug, mod, 'SKIPPED', why)
            continue
        seen.add(pk)
        why = 'ADOPTED_IMMUTABLE' if _is_imm(ctx,
            mod) else 'NOT_REGULAR_ESP' if not path or extcf(path) != '.esp' or nisf(path) or (not nsym(path)) else _sb(ctx, plug, allow_save_loss,
                saves) or l1_h.get(pk)
        if not why:
            try:
                if not all_form_version_44((data := rbytes(path)), allow_zero=True):
                    why = 'UNSUPPORTED_FORM_VERSION'
                elif _has_interior_cell(data) and (not esl_ok):
                    why = 'ESL_CELL_LOAD_BUG_UNPROTECTED'
                else:
                    ok, reason = eligibility(scan_formids(path))
                    if not ok:
                        why = reason
            except _E_BIN:
                why = 'UNREADABLE_PLUGIN'
        if why:
            ap_d(skp, 'plugin mod status reason', plug, mod, 'SKIPPED', why)
        else:
            ap(ok_c, c, path)
    if dry_run:
        return (_X522(ok_c), skp, None)
    flg = []
    items = []
    flipped = []
    try:
        for c, path in ok_c:
            orig = rbytes(path)
            bak, osha, nsha = _flip(path, _ESL, 1)
            ap(flipped, path, orig, path.parent / bak)
            ap(items, path.parent, c['plugin'], _rec(1, 'esl_flag', c['plugin'], _X361(c), nsha, bak=bak, osha=osha))
            ap(flg, c['plugin'])
        tid = _commit(ctx, 1, 'esl_flag', items) if items else None
    except BaseException:
        _rb_flips(flipped)
        raise
    return (flg, skp, tid)
def _active_vis(ctx):
    mods = ordered_mods(ctx.profile_dir)
    return active_plugins_list(ctx.profile_dir), plugin_paths(ctx.mo2, ctx.game, mods), mods
def _esps(active, vis):
    for i, n in enumerate(active):
        if (v := cg(vis, n)) and (prov := _X433(v)) and _X523(p := v['path']):
            yield (i, n, prov, p)
def _esp_cands(active, vis): return [{'plugin': n, 'mod': prov} for _, n, prov, _ in _esps(active, vis)]
def _is_light_file(p):
    if extcf_eq(p, '.esl'):
        return True
    try:
        with _X74(p) as fh:
            h = fh.read(24)
    except OSError:
        return False
    return leq(h, 24) and h.startswith(b'TES4') and bool(_X508(h) & _ESL)
def _count_light(active, vis):
    return sum((1 for n in active if (v := cg(vis, n)) and _is_light_file(v['path'])))
def _vfs_roots(ctx, mods):
    return [d for d in (*(mp(ctx, m) for m in mods), _X132(ctx), gm_data(ctx)) if d and isd(d)]
def _vfs_ext(ctx, mods, ext):
    return [q for d in _vfs_roots(ctx, mods) for q in d.iterdir() if isf(q) and extcf_eq(q, ext)]
def _vfs_seq_set(ctx, mods, active=None):
    out = {ncf(q) for d in _vfs_roots(ctx, mods) if isd((sd := (d / 'Seq'))) for q in sd.iterdir() if isf(q) and extcf_eq(q, '.seq')}
    act = _active_vis(ctx)[0] if active is None else active
    for bf in _vfs_ext(ctx, mods, '.bsa'):
        if act and nany((_has_bsa({ncf(bf)}, u) for u in act)):
            continue
        for r in try_or(lambda q=bf: bsa_inventory(q), (), _E_OV):
            if wraps((nm := sl(r['name']).casefold()), 'seq/', '.seq') and '/' not in nm[4:]:
                out.add(pn_of(nm))
    return out
def _rec_keys(path, *, only_overrides=False, strict=False):
    out = set()
    try:
        pm = cfl((meta := read_tes4((data := rbytes(path)), len(data)))['masters'])
        own = cf(path.name)
        for _pos, kind, flags, fid, _end, _d in iter_records(data, len(data), meta['start']):
            if not flags & 4096 and (not only_overrides or fid >> 24 < len(pm)):
                out.add((pm[idx] if (idx := (fid >> 24)) < len(pm) else own, fid & 16777215, kind))
    except _E_BIN:
        if strict: raise
    return out
def _order_bounds(active, vis, rows, skip_cf=()):
    pk = {}

    def get_k(u):
        if (k := cf(u)) not in pk:
            pk[k] = _rec_keys(sub2(vis, k, 'path'), strict=True) if k in vis else set()
        return pk[k]
    bounds = []
    for idx_r, (n, lo, hi, ks) in enumerate((rlist := list(rows))):
        mf = {cf(u) for u in active[:lo] if cfnin(u, skip_cf) and get_k(u) & ks}
        mp_s = {cf(u) for u in active[hi + 1:] if cfnin(u, skip_cf) and get_k(u) & ks}
        for jdx, (n2, lo2, hi2, ks2) in enumerate(rlist):
            if idx_r != jdx and (ks & ks2):
                if hi2 < lo: mf.add(cf(n2))
                elif hi < lo2: mp_s.add(cf(n2))
        if mf or mp_s:
            ap(bounds, n, cf(n), mf, mp_s)
    return (bounds, get_k)
def _chk_order(ctx, bounds, tag):
    pr = {cf(u): i for i, u in enumerate(_active_vis(ctx)[0])}
    for n, mk_, mf, mp_s in bounds:
        ban((r := pr.get(mk_)) is None or any(vgt(pr, u, r) for u in mf if u in pr) or any(vlt(pr, u, r) for u in mp_s if u in pr), tag + n)
def _has_bsa(bsa_names, plug):
    return (st := stcf(plug)) + ".bsa" in bsa_names or any((b.startswith(st + " - ") for b in bsa_names))
def _next_idx(out_dir, prefix, suffix):
    pc = cf(prefix)
    sc = cf(suffix)
    return 1 if nisd(out_dir) else max((int(m) for q in out_dir.iterdir() if wraps((nm := ncf(q)), pc, sc)
    and (m := nm[len(pc):len(nm) - len(sc)]).isdecimal()), default=0) + 1
def _rewrite_txt(ctx, fn, fn_lines):
    if isf((p := pf(ctx, fn))):
        write_profile_text(p, jnl(fn_lines(profile_text(p).splitlines())))
def _enable_mod(ctx, mod_name):
    tgt = cf(mod_name)

    def _upd(ml):
        hit = False
        out = []
        for l in ml:
            if l[:1] in '+-' and cf(l[1:]) == tgt:
                ap(out, '+' + l[1:])
                hit = True
            else:
                ap(out, l)
        if hit:
            return out
        pos = next((i for i, l in enumerate(out) if l.strip() and _X292(l)), len(out))
        if tgt == cf(_PACK_MOD):
            while pos < len(out) and out[pos][:1] in '+-' and cf_start(out[pos][1:].strip(), _TIER14B_PFX):
                pos += 1
        out.insert(pos, '+' + mod_name)
        return out
    _rewrite_txt(ctx, 'modlist.txt', _upd)
def _post_loot(ctx, tx_id, loot_fn, fallback=None, extra=None):
    try:
        if loot_fn:
            loot_fn(ctx)
        elif fallback:
            fallback()
        ban((probs := load_order_problems(ctx.profile_dir, _active_vis(ctx)[1])), '; '.join(probs[:5]))
        return (None, extra() if extra else None)
    except BaseException as exc:
        restore_relief(ctx, tx_id=tx_id)
        if nis(exc, Exception):
            raise
        return (str(exc), None)
def _decode_esl_plugin(name, path):
    import modops_conflict_patch as cp
    try:
        if (meta := read_tes4((data := rbytes(path)), len(data)))['flags'] & 128:
            return (None, 'LOCALIZED_UNSUPPORTED')
        if not all_form_version_44(data):
            return (None, 'UNSUPPORTED_FORM_VERSION')
        pm_cf = cfs((pm := meta['masters']))
        nc = cf(name)
        recs = []
        for pos, kind, flags, fid, end, _d in iter_records(data, len(data), meta['start']):
            if flags & 4096:
                continue
            if (idx := (fid >> 24)) >= len(pm):
                return (None, 'NEW_RECORD_FOUND')
            if (rt := dec_a(kind)) not in cp.LAYOUT or rt in _L3_FORBIDDEN:
                return (None, 'UNSUPPORTED_TYPE:' + rt)
            subs = []
            for tag, pl in iter_subrecords(_body(data, pos, end, flags)):
                if tag == b'VMAD':
                    return (None, 'VMAD_UNSUPPORTED')
                try:
                    pts = cp.decode_sub(rt, dec_a(tag), pl, pm, name)
                except cp.Skip as exc:
                    return (None, exc.reason)
                if any((_X149(it, nc) or _X524(it, pm_cf) for it in pts if is_tup(it))):
                    return (None, 'SELF_OR_MERGED_MASTER_REF')
                ap(subs, tag, pts)
            ap(recs, (cfk(pm, idx), fid & 16777215, kind), (flags & ~COMPRESSED, subs))
        return ((pm, recs), None)
    except _E_BIN:
        return (None, 'UNREADABLE_PLUGIN')
def _build_merged_esl(win_items, out_path, *, master_rank=None):
    import modops_conflict_patch as cp
    merged_cf = cfs(_X522(win_items))
    all_masters = []
    seen_m = set()
    winners = {}
    seen_fid = {}
    for name, path in win_items:
        dec, err = _decode_esl_plugin(name, path)
        if err or not dec:
            return (None, err or 'UNSUPPORTED_PLUGIN')
        for m in dec[0]:
            if (mc := cf(m)) not in seen_m:
                seen_m.add(mc)
                ap(all_masters, m)
        for rk, rv in dec[1]:
            if (prev_k := seen_fid.get(rk[:2])) is not None and prev_k != rk[2]:
                return (None, 'RECORD_TYPE_CONFLICT')
            seen_fid[rk[:2]] = rk[2]
            winners[rk] = rv
    used_m = {om for om, _, _ in winners} | {it[0] for _, subs in winners.values() for _, pts in subs for it in pts if is_tup(it)}
    if any((m in merged_cf or m not in seen_m for m in used_m)):
        return (None, 'SELF_OR_MERGED_MASTER_REF')
    if lgt((masters := cf_keep(all_masters, used_m)), MAX_MERGED_MASTERS):
        return (None, 'TOO_MANY_MASTERS')
    if master_rank:
        masters = [m for _, m in sorted(enumerate(masters), key=lambda im: (master_rank.get(_X466(im), len(master_rank) + im[0]), im[0]))]
    mi = {cf(m): i for i, m in enumerate(masters)}
    by_k = {}
    for (om, oid, kind), (fl, subs) in winners.items():
        push(by_k, kind, _PK('<4sIIIIHH', kind, len((body := b''.join((b'XXXX' + _PK('<HI', 4, len(pl)) + t + _PK('<H', 0)
            + pl if _X525(pl := cp.encode_parts(pts, lambda k: mi[k[0]] << 24 | k[1])) else t + _PK('<H',
                len(pl)) + pl for t, pts in subs)))), fl, mi[om] << 24 | oid, 0, 44, 0) + body)
    arb_d(out_path, (blob := (tes4_bytes(lmap(_z1252, masters), (rcnt := sum_m(len, by_k.values())), b'ModOps Light Patch Merge\x00', grup_count=len(by_k))
        + b''.join((pack_grup(k, b''.join(r)) for k, r in sitems(by_k))))))
    return (mk('masters records sha256', masters, rcnt, _SHA(blob)), None)
def _l3_windows(ctx, active, vis, mods, reference_index, allow_save_loss, assumed_light=()):
    from modops_stability import scan_formids
    deps = all_dependents(ctx)
    hits = gmap((ridx := _ridx(ctx, _esp_cands(active, vis), reference_index)), 'hits')
    saves = _X521(ridx)
    bsas = smap(ncf, _vfs_ext(ctx, mods, '.bsa'))
    inis = smap(stemcf, _vfs_ext(ctx, mods, '.ini'))
    al_cf = cfs(assumed_light)
    elig = {}
    for i, n, prov, p in _esps(active, vis):
        if cfin(prov, _SKIP_P) or (info := try_or(lambda q=p: scan_formids(q, strict=False), None, _E_BIN)) is None:
            continue
        if (fl := info['flags']) & (_ESM | 128) or (not fl & _ESL and cfnin(n,
    al_cf)) or info['new_records'] or (not info['all_records']) or _X421(info):
            continue
        if _has_bsa(bsas, n) or stcf(n) in inis or isf(_X465(p)) or cg(hits, n) or _sb(ctx, n, allow_save_loss, saves):
            continue
        if not gt(deps, cf(n)) and (not partition_dependents([n])[1]) and ((dec := _decode_esl_plugin(n, p)[0]) is not None) and dec[1]:
            elig[i] = (n, p, cfs(info['masters']))
    wins = []
    cur = []
    cur_m = set()
    for i in range(len(active) + 1):
        if i in elig and lle(cur_m | sub2(elig, i, 2), MAX_MERGED_MASTERS):
            ap(cur, elig[i][:2])
            cur_m |= sub2(elig, i, 2)
        else:
            if lge(cur, MIN_MERGE_WINDOW):
                ap(wins, cur)
            cur = [elig[i][:2]] if i in elig else []
            cur_m = set(sub2(elig, i, 2)) if i in elig else set()
    return wins
def estimate_layer3_savings(ctx, *, reference_index=None, allow_save_loss=False, force=False, assumed_light=(), assumed_compacted=()):
    active, vis, mods = _active_vis(ctx)
    ex = cfs(assumed_light) | cfs(assumed_compacted)
    add = list({cf(n): n for _, n, prov, _ in _esps(active, vis) if cfin(n, ex) and cfnin(prov, _SKIP_P)}.values())
    return 0 if not force and _count_light(active, vis) + len(add) - _count_light(add,
        vis) <= LIGHT_MERGE_TRIGGER else sum((len(w) - 1 for w in _l3_windows(ctx, active, vis, mods, reference_index, allow_save_loss,
            assumed_light=assumed_light)))
def apply_layer3(ctx, *, force=False, reference_index=None, loot_fn=None, allow_save_loss=False):
    active, vis, mods = _active_vis(ctx)
    lcnt = _count_light(active, vis)

    def ret(st, mg=(), cr=(), **kw):
        return {**mk('status active_light merged created', st, lcnt, list(mg), list(cr)), **kw}
    if lcnt <= LIGHT_MERGE_TRIGGER and (not force):
        return ret('DORMANT')
    if not (wins := _l3_windows(ctx, active, vis, mods, reference_index, allow_save_loss)):
        return ret('NO_ELIGIBLE_WINDOW')
    psnap = _snap_txts(ctx)
    mkdirs((out_dir := mp(ctx, _MERGE_MOD)))
    built_w = []
    cr = []
    mg = []
    items = []
    pre_r = {cf(n): i for i, n in enumerate(active)}
    try:
        for wi, win in enumerate(wins, _next_idx(out_dir, 'ModOps - Light Patch Merge ', '.esp')):
            mn = 'ModOps - Light Patch Merge %s.esp' % wi
            built, err = _build_merged_esl(win, out_dir / mn, master_rank=pre_r)
            if err or not built:
                continue
            ap(built_w, mn, (nms := _X522(win)), set().union(*(_rec_keys(p, strict=True) for _, p in win)))
            ap(cr, (art := '{}/{}'.format(_MERGE_MOD, mn)))
            mg.extend(nms)
            ap(items, out_dir, mn, _rec(3, 'l3_merge', mn, _MERGE_MOD, built['sha256'], cr=[art], inv=_CP_INV))
        if not items:
            return ret('NO_ELIGIBLE_WINDOW')
        for mn, nms, _ in built_w:
            anchor = last(nms)
            dis = cfs(nms)
            mk_cf = cf(mn)
            for fn, star in _QT4053:

                def _upd(lines, s=star):
                    out = []
                    placed = False
                    for ln in lines:
                        nm = _X24(ln.strip())
                        if (k := cf(nm)) == mk_cf:
                            continue
                        ap(out, nm if s and k in dis else ln)
                        if anchor and k == cf(anchor) and (not placed):
                            ap(out, ('*' if s else '') + mn)
                            placed = True
                    return out if placed else [*out, ('*' if s else '') + mn]
                _rewrite_txt(ctx, fn, _upd)
            _enable_mod(ctx, _MERGE_MOD)
        tid = _commit(ctx, 3, 'l3_merge', items, inv=_CP_INV, cr=cr, psnap=psnap)
    except BaseException:
        for mn, _, _ in built_w:
            unlink_ok(out_dir / mn)
        _put_psnap(ctx, psnap)
        raise
    bounds, _ = _order_bounds(active, vis, [(mn, min(rs), max(rs), wkeys) for mn, nms, wkeys in built_w if (rs := [cv(pre_r, n) for n in nms if cfin(n,
        pre_r)])], cfs(mg))
    err, _ = _post_loot(ctx, tid, loot_fn, extra=lambda: _chk_order(ctx, bounds, 'L3_LOOT_ORDER_CONFLICT:'))
    return ret('ROLLED_BACK', reason=err) if err else ret('MERGED', mg, cr, tx_id=tid)
def _esmify_check(path, masters, mdir, *, seq_set=None):
    meta = read_tes4((data := rbytes(path)), len(data))
    trefs = 0
    own_idx = len(masters)
    need_seq = False
    for pos, kind, flags, fid, end, _d in iter_records(data, len(data), meta['start']):
        if u16(data, pos + 20) != 44:
            return (0, 'UNSUPPORTED_FORM_VERSION')
        if (ov := (fid >> 24 < own_idx)) and kind in _OV_KINDS:
            return (0, 'MASTER_OVERRIDE_' + dec_a(kind))
        if kind == b'ACHR' and (not ov) and (not flags & _PERSIST):
            return (0, 'NEW_NON_PERSISTENT_ACHR')
        if ov and kind == b'CELL' or kind == b'QUST':
            body = _body(data, pos, end, flags)
            if kind == b'CELL' and (not _sub_bit0(body, b'DATA')):
                return (0, 'EXTERIOR_WRLD_CELL_OVERRIDE')
            if kind == b'QUST' and _sub_bit0(body, b'DNAM'):
                need_seq = True
        if kind in _REF_KINDS and (not flags & _PERSIST):
            trefs += 1
    no_seq = cfnin(pstem(path) + '.seq', seq_set) if seq_set is not None else nisf(Path(mdir, 'Seq', pstem(path) + '.seq'))
    return _QT4052 if need_seq and no_seq else (trefs, None)
def _is_m(nm, vis, mc):
    return cf_end(nm, _QT4057) or bool((v := cg(vis, nm)) and is_master_plugin(nm, v['path'], mc))
def _hoist_esms(ctx, hoisted, vis, mc, active=None):
    hset = cfs(hoisted)
    aset = cfs(_active_vis(ctx)[0] if active is None else active)

    def _ord(lines):
        hdr = []
        esms = []
        mv = []
        rest = []
        past_m = False
        for ln in lines:
            if not (s := ln.strip()) or _X488(s):
                ap(hdr if not (esms or mv or rest) else esms if not (past_m or mv or rest) else rest, ln)
            elif (k := cf((nm := _X24(s)))) in hset:
                ap(mv, ln)
            elif (not past_m or k in aset) and _is_m(nm, vis, mc):
                ap(esms, ln)
            else:
                if k in aset:
                    past_m = True
                ap(rest, ln)
        return [*hdr, *esms, *mv, *rest]
    for fn in _QT4051:
        _rewrite_txt(ctx, fn, _ord)
def apply_layer4(ctx, *, force=False, spec_count=None, reference_index=None, loot_fn=None, allow_save_loss=False):
    active, vis, mods = _active_vis(ctx)

    def meas():
        return _X428(count_refs(ctx.mo2, ctx.profile_dir, gm_data(ctx)))
    before = meas() if spec_count is None else int(spec_count)

    def ret(st, esm=(), skp=(), **kw):
        return {**mk('status spec_count esmified skipped', st, before, list(esm), list(skp)), **kw}
    if before < ESMIFY_TRIGGER and (not force):
        return ret('DORMANT')
    l1_h = _X520(ridx := _ridx(ctx, _esp_cands(active, vis), reference_index))
    saves = _X521(ridx)
    seq_set = _vfs_seq_set(ctx, mods, active)
    mc = {}
    _, pk_of = _order_bounds(active, vis, ())
    chosen = []
    skp = []
    for idx_i, n, prov, p in _esps(active, vis):
        if (meta := read_tes4(rbytes(p), fsz(p)))['flags'] & _ESM:
            continue
        why = 'ADOPTED_IMMUTABLE' if _is_imm(ctx, prov) else 'ESMIFY_DENYLIST' if any_in(ESMIFY_DENYLIST,
    cf(n)) or partition_dependents([n])[1] else _sb(ctx, n, allow_save_loss, saves) or cg(l1_h, n) or ('NON_ESM_MASTERS' if any((not _is_m(m, vis, mc)
    for m in meta['masters'])) else None)
        if not why:
            trefs, unsafe = _esmify_check(p, meta['masters'], p.parent, seq_set=seq_set)
            why = unsafe or ('BELOW_REF_THRESHOLD' if trefs < ESMIFY_MIN_REFS else None)
        if not why and (h_ov := _rec_keys(p, only_overrides=True, strict=True)) and any((not _is_m(u, vis, mc) and pk_of(u) & h_ov for u in active[:idx_i])):
            why = 'ESMIFY_ORDER_CONFLICT'
        if why:
            ap_d(skp, 'plugin mod reason', n, prov, why)
        else:
            ap(chosen, n, prov, p, trefs, idx_i, cfs(meta['masters']))
    if not chosen:
        return ret('NO_CANDIDATES', skp=skp)
    l4_bounds, _ = _order_bounds(active, vis, [(n, i, i, hk) for n, _, p, _, i, _ in chosen if (hk := _rec_keys(p, strict=True))])
    l4_bounds.extend((n, cf(n), m_ms, set()) for n, _, _, _, _, m_ms in chosen if m_ms)
    psnap = _snap_txts(ctx)
    items = []
    esm = []
    flipped = []
    try:
        for n, prov, p, trefs, _, _ in sk(chosen, lambda x: -x[3]):
            orig = rbytes(p)
            bak, osha, nsha = _flip(p, _ESM, 4)
            ap(flipped, p, orig, p.parent / bak)
            ap(items, p.parent, n, _rec(4, 'l4_esmify', n, prov, nsha, bak=bak, osha=osha, inv=_CP_INV, temp_refs_freed=trefs))
            ap(esm, n)
        tid = _commit(ctx, 4, 'l4_esmify', items, inv=_CP_INV, psnap=psnap)
    except BaseException:
        _rb_flips(flipped)
        raise

    def chk():
        _chk_order(ctx, l4_bounds, 'ESMIFY_ORDER_CONFLICT:')
        after = meas()
        ban((before > 0 or not force) and after >= before, 'REF_COUNT_NOT_REDUCED')
        return after
    err, after = _post_loot(ctx, tid, loot_fn, lambda: _hoist_esms(ctx, esm, vis, mc, active), chk)
    return ret('ROLLED_BACK', skp=skp, reason='ESMIFY_ROLLBACK_POST_LOOT: ' + err) if err else ret('ESMIFIED', esm, skp, tx_id=tid, after_spec_count=after)
def _tes4_hash(name, ext=''):
    b = _z1252_s(_X526(name).lower())[:-1]
    eb = _z1252_s(ext.lower())[:-1]
    h2 = h3 = 0
    for c in b[1:-2]:
        h2 = h2 * 65599 + c & 4294967295
    for c in eb:
        h3 = h3 * 65599 + c & 4294967295
    return (h2 + h3 & 4294967295) << 32 | ((last(b) if b else 0) | (b[-2] if _X527(b) else 0) << 8 | (len(b) & 255) << 16 | (b[0] if b else 0) << 24
    | g0(_BSA_EXT_FLAGS, ext.lower()))
def write_bsa_v105(out_path, files):
    by_d = {}
    file_flags = 0
    for rel, data in files:
        f, _, fn = (norm := _X526(sl(rel).lower())).rpartition('\\')
        st, sep, ex = fn.rpartition('.')
        ext = '.' + ex if sep else ''
        file_flags |= g0(_BSA_FILE_FLAGS, ext) | (16 if norm.startswith('sound\\voice\\') else 0)
        push(by_d, f, (_tes4_hash(st if sep else fn, ext), fn, data))
    for f in (folders := sk(by_d.keys(), lambda f: (_tes4_hash(f), f))):
        by_d[f] = sk(by_d[f], _X112(0))
    f_b = lmap(_z1252_s, folders)
    ban(any((_X528(fb) for fb in f_b)), 'BSA_FOLDER_PATH_TOO_LONG')
    fn_n = len((fn_tbl := b''.join((_z1252_s(fn) for f in folders for _, fn, _ in by_d[f]))))
    cur_blk = 36 + 24 * len(folders)
    cur_dat = cur_blk + sum((1 + len(fb) + 16 * vl(by_d, f) for f, fb in zip(folders, f_b))) + fn_n
    frecs = bytearray()
    fblks = bytearray()
    blobs = bytearray()
    for f, fb in zip(folders, f_b):
        frecs += _PK('<QIIQ', _tes4_hash(f), len((its := by_d[f])), 0, cur_blk + fn_n)
        fblks += _PK('<B', len(fb)) + fb
        for fh, _, blob in its:
            ban(lgt(blob, 1073741823) or cur_dat + len(blob) > 2147483647, 'BSA_OFFSET_OVERFLOW')
            fblks += _PK('<QII', fh, len(blob), cur_dat)
            blobs += blob
            cur_dat += len(blob)
        cur_blk += 1 + len(fb) + 16 * len(its)
    arb_d(out_path, (out := bytes(_PK('<4s8I', b'BSA\x00', 105, 36, 3 | (16 if file_flags & 25 else 0), len(folders), sum_m(len, by_d.values()), sum_m(len,
        f_b), fn_n, file_flags) + frecs + fblks + fn_tbl + blobs)))
    return out
def _find_bsarch(ctx):
    if (exe := ga(ctx, 'bsarch_exe')) and isf((p := Path(exe))):
        return p
    cands = [Path(_X416(ctx) or _X288(ctx), 'bsarch/BSArch.exe')]
    exp_sha = _BSARCH_SHA256
    if (tp := try_or(lambda: __import__('modops_toolpins'), None, ImportError)) and (m := try_or(lambda: tp.load_manifest('bsarch'), None, Exception)):
        if (ep := try_or(lambda: tp.tool_exe(ctx, 'bsarch'), None, Exception)):
            cands.insert(0, Path(ep))
        exp_sha = _X385(m).lower() or exp_sha
    return nx((p for p in cands if isf(p) and hash_file(p).lower() == exp_sha))
def _pack_one_bsa(out_bsa, b_its, bsarch=None):
    if bsarch is None:
        return _SHA(write_bsa_v105(out_bsa, [(r, rbytes(p)) for r, _, p, _ in b_its]))
    with tempfile.TemporaryDirectory(prefix='.modops-bsa-', dir=out_bsa.parent) as td:
        for r, _, p, _ in b_its:
            mkdirp((dst := Path(td, r)))
            try_or(lambda: os.link(p, dst), None, OSError)
            if nisf(dst):
                shutil.copy2(p, dst)
        run_hidden([str(bsarch), 'pack', td, str(out_bsa), '-sse', *([] if any((extcf_in(p, PACK_UNCOMPRESSED_EXTS) for _, _, p,
            _ in b_its)) else ['-z'])], check=True, timeout=600)
    return hash_file(out_bsa)
def _bin_assets(items, cap_b):
    bins = []
    cur = []
    cur_b = 36
    cur_f = set()
    for r, m, p, raw in items:
        fp, _, fn = _X529(r)
        fl = len(_z1252_s(fp))
        fnl = len(_z1252_s(fn))
        rl = len(_z1252_s(r))
        sz = fsz(p)
        if fl > 255 or sz > 1073741823 or 102 + fl + fnl + rl + sz > cap_b:
            continue
        ov = 41 + fnl + rl + (0 if fp in cur_f else 25 + fl)
        if cur and cur_b + ov + sz > cap_b:
            ap(bins, cur)
            cur = []
            cur_b = 36
            cur_f = set()
            ov = 66 + fl + fnl + rl
        ap(cur, r, m, p, raw)
        cur_f.add(fp)
        cur_b += ov + sz
    if cur:
        ap(bins, cur)
    return bins
def pack_loose_asset_packs(ctx, *, force=False, max_pack_bytes=None, dry_run=False, stash_dir=None):
    active, vis, mods = _active_vis(ctx)
    seen = {}
    conf = set()
    total = 0
    pm_cf = cf(_PACK_MOD)
    if (gd := gm_data(ctx)) and isd(gd):
        conf.update((sl(relp(p, gd)).lower() for p in grglob(gd) if isf(p) or p.is_symlink()))
    for m in mods:
        if (mc := cf(m)) == pm_cf or nisd((mdir := mp(ctx, m))):
            continue
        is_sk = mc in _SKIP_P
        for p in grglob(mdir):
            if nisf(p) and (not p.is_symlink()) or (rel := (raw := sl(relp(p, mdir))).lower()).startswith('.modops-'):
                continue
            if p.is_symlink():
                conf.add(rel)
                continue
            if not is_sk:
                total += 1
            if rel in seen:
                conf.add(rel)
            seen[rel] = (m, p, raw)

    def ret(st, pk=(), **kw):
        return {**mk('status loose_files packs', st, total, list(pk)), **kw}
    if total <= PACK_LOOSE_TRIGGER and (not force):
        return ret('DORMANT')
    ex_bsas = [q for q in out_dir.iterdir() if isf(q) and _X530(q)] if (pm_off := (isd((out_dir := mp(ctx, _PACK_MOD)))
        and pm_cf not in cfs(mods))) else []
    ex_esps = sk((q.name for q in out_dir.iterdir() if isf(q) and _X523(q)), cf) if pm_off else []
    bsa_files = _vfs_ext(ctx, mods, '.bsa')
    bsa_m = {sl(row['name']).lower() for bf in bsa_files + ex_bsas for row in try_or(lambda q=bf: bsa_inventory(q), (), _E_OV)}
    cap_b = min(int(max_pack_bytes or PACK_MAX_BSA_BYTES), 2113929216)
    main_its = []
    tex_its = []
    for r, (m, p, raw) in sitems(seen):
        if '/' not in r or cfin(m, _SKIP_P) or _is_imm(ctx,
            m) or (r in conf) or (r in bsa_m) or (not raw.isascii()) or ((ex := extcf(p)) not in PACK_EXTS) or (ex in PACK_EXCLUDED_EXTS) or (not nsw(r,
                PACK_EXCLUDED_PREFIXES)):
            continue
        ap(tex_its if ex == '.dds' else main_its, r, m, p, raw)
    if not (n := max(len((m_bins := _bin_assets(main_its, cap_b))), len((t_bins := _bin_assets(tex_its, cap_b))))):
        return ret('NO_ELIGIBLE_ASSETS')
    slots = [(m_bins[k] if k < len(m_bins) else [], t_bins[k] if k < len(t_bins) else []) for k in range(n)]
    new_bsas = sum((bool(mb) + bool(tb) for mb, tb in slots))
    ab = len(bsa_files) + len(ex_bsas)
    ne = sum((cfnin(x, cfs(active)) for x in ex_esps))
    if _count_light(active, vis) + len(ex_esps) + n > LIGHT_HARD or ab + new_bsas > BSA_CAP or len(active) + ne + ab + n + new_bsas > STDIO_CAP:
        return ret('BLOCKED', reason='PACK_SLOT_BUDGET_EXCEEDED')
    if dry_run:
        return ret('DRY_RUN', [{'files': len(mb) + len(tb)} for mb, tb in slots])
    nonce = uuid.uuid4().hex[:12]
    sroot = Path(_op_abspath(str((s_base := (m2(ctx, 'modops/relief-stash') if stash_dir is None else Path(stash_dir))) / nonce)))
    sb_abs = Path(_op_abspath(str(s_base)))
    sb_real = Path(s_base).resolve()
    ban(any((s_c == f_c or f_c in s_c.parents or s_c in f_c.parents for forb in (_X432(ctx), *([gd] if gd else [])) for s_c, f_c in ((sb_abs,
        Path(_op_abspath(str(forb)))), (sb_real, Path(forb).resolve())))), 'STASH_INSIDE_MODS_FORBIDDEN')
    psnap, bsarch, packs, cr, items, stashed, new_p = (_snap_txts(ctx), _find_bsarch(ctx), [], [], [], [], [])
    mkdirs(out_dir)
    try:
        for i, (mb, tb) in enumerate(slots, max(_next_idx(out_dir, 'ModOps - Asset Pack ', '.esp'), _next_idx(out_dir, 'ModOps - Asset Pack ', '.bsa'))):
            slot_cr = [f"{_PACK_MOD}/{(en := ((pfx := ('ModOps - Asset Pack %s' % i)) + '.esp'))}"]
            bsa_rows = []
            for bn, b_its in [(pfx + '.bsa', mb), (pfx + ' - Textures.bsa', tb)] if mb and tb else [(pfx + '.bsa', mb or tb)]:
                ap(cr, (art_b := f'{_PACK_MOD}/{bn}'))
                bsa_sha = _pack_one_bsa(out_dir / bn, b_its, bsarch)
                ban(lne(bsa_inventory(out_dir / bn), len(b_its)), 'PACK_VERIFY_COUNT_MISMATCH')
                ap(slot_cr, art_b)
                ap(bsa_rows, bn, len(b_its), bsa_sha, b_its)
            ap(cr, f'{_PACK_MOD}/{en}')
            arb_d(out_dir / en, (esl_b := tes4_bytes([], 0, b'ModOps Asset Pack\x00')))
            ap(new_p, en)
            pk_row = mk('esl bsa files bsa_sha256', en, _X300(bsa_rows), _X531(bsa_rows), _X532(bsa_rows))
            if _X145(bsa_rows):
                upd_k(pk_row, 'textures_bsa textures_sha256', _X372(bsa_rows), sub2(bsa_rows, 1, 2))
            ap(packs, pk_row)
            ap(items, out_dir, en, _rec(3, 'asset_pack', en, _PACK_MOD, _SHA(esl_b), cr=slot_cr))
            for _, _, _, b_its in bsa_rows:
                for _, m, p, raw in b_its:
                    sha = hash_file(p)
                    _move_stash(p, (dst_s := (sroot / m / raw)))
                    ap_d(stashed, 'orig stash sha256', f'{m}/{raw}', 'modops/relief-stash/{}/{}/{}'.format(nonce, m,
                        raw) if stash_dir is None else str(dst_s), sha)
        p_cf = cfs((all_p := (ex_esps + new_p)))
        for fn, star in _QT4053:
            _rewrite_txt(ctx, fn, lambda ls, s=star: [l for l in ls if cfnin(_X24(l.strip()), p_cf)] + [('*' if s else '') + x for x in all_p])
        _enable_mod(ctx, _PACK_MOD)
        tid = _commit(ctx, 3, 'asset_pack', items, cr=uniq(cr), psnap=psnap, stashed=stashed)
    except BaseException:
        for sf in reversed(stashed):
            if isf((sp := _abs_p(ctx, sf['stash']))):
                try_or(lambda s=sp, d=mp(ctx, sf['orig']): _move_stash(s, d), None, OSError)
        for art in uniq(cr):
            _clear_ro((ap_ := mp(ctx, art)))
            unlink_ok(ap_)
        _put_psnap(ctx, psnap)
        raise
    return ret('PACKED', packs, tx_id=tid)
