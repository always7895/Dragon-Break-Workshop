"""4-Layer Safe ESP/ESL/Ref-Handle Relief, Transaction Journal, Unwind-Floor Restore & Batch Pack ESL BSA."""
import errno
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
_SKIP_P = cfs((_MERGE_MOD, _PACK_MOD))
_CP_INV = ("ModOps - Conflict Patch.esp",)
def _utc(): return _dt_cls.now(_tz_cls.utc)
def _now(): return _utc().strftime("%Y-%m-%dT%H:%M:%SZ")
def _wj(p, d): write_json(p, d, durable=True)
def _arb(p, b): atomic_replace_bytes(p, b, make_parents=False, durable=True)
def _ridx(ctx, cands, ridx): return build_reference_index(ctx, cands, progress_every=0) if ridx is None else ridx
def _act_txs(ctx): return by_geq(load_tx_log(ctx)["transactions"], "status", "ACTIVE")
def _z1252(s): return s.encode("cp1252", "replace") + b"\0"
def _z1252_s(s):
    try: return s.encode("cp1252") + b"\0"
    except UnicodeEncodeError as exc: raise ValueError("BSA_NON_CP1252_PATH: %s" % s) from exc
def _abs_p(ctx, x):
    return p if (p := Path(x)).is_absolute() else (m2(ctx, x) if sl(x).lower().startswith("modops/") else mp(ctx, x))
def _is_imm(ctx, mod):
    return bool(mod and ga(ctx, "profile_dir") and isf(pf(ctx, "modops-adopted.json")) and __import__("modops_adopt").is_adopted_immutable(mod, ctx))
def _move_stash(src, dst):
    mkdirp((dst := Path(dst)))
    try: os.replace(src, dst)
    except OSError as exc:
        if ga(exc, "errno") != errno.EXDEV and ga(exc, "winerror") != 17: raise
        _copy_durable(src, dst)
        Path(src).unlink()
def _put_psnap(ctx, psnap):
    for fn, txt in psnap.items():
        if is_text(txt): write_profile_text(pf(ctx, fn), txt)
def _need_bak(p, sha, lbl, read=True):
    ban(nisf(p), "RELIEF_BACKUP_MISSING: %s" % p)
    if read:
        ban(_SHA(b := rbytes(p)) != sha, "RELIEF_BACKUP_HASH_MISMATCH: %s" % lbl)
        return b
    ban(hash_file(p) != sha, "RELIEF_BACKUP_HASH_MISMATCH: %s" % lbl)
def _copy_durable(src, dst):
    mkdirp(dst := Path(dst))
    fd, name = tempfile.mkstemp(dir=dst.parent, prefix=dst.name + ".", suffix=".tmp")
    tmp = Path(name)
    try:
        with Path(src).open("rb") as inf, os.fdopen(fd, "wb") as outf:
            while chunk := inf.read(1 << 20): outf.write(chunk)
            outf.flush()
            os.fsync(outf.fileno())
        os.replace(tmp, dst)
    except BaseException:
        unlink_ok(tmp)
        raise
def load_tx_log(ctx):
    return {"schema": TX_SCHEMA, "transactions": []} if ndict((d := read_json_or(pf(ctx, TX_FILE), None))) or gne(d, "schema",
        TX_SCHEMA) or nlist(d.get("transactions")) else d
def _save_tx(ctx, doc):
    mkdirs(ctx.profile_dir)
    _wj(pf(ctx, TX_FILE), doc)
def _snap_txts(ctx): return {fn: profile_text(p) for fn in _PROFILES_FN if isf(p := pf(ctx, fn))}
def _rec(layer, action, plug, mod, nsha, *, bak="", osha="", hedr=False, fmap=None, cr=(), inv=(), **kw):
    return {**mk(_REC_KEYS, RELIEF_SCHEMA, int(layer), action, plug, mod, bak, osha, nsha, bool(hedr), fmap or {}, list(cr), sorted(uniq(inv)), _now()), **kw}
def _rpaths(mdir, plug, layer): return (Path(mdir, '.modops-relief/{}.L{}.json'.format(plug, layer)), Path(mdir, ".modops-relief/" + plug + ".json"))
def record_receipt(mdir, plug, rec):
    mkdirs(Path(mdir, ".modops-relief"))
    for rp in (ps := _rpaths(mdir, plug, g0(rec, "layer"))): _wj(rp, rec)
    return vs(ps, 1)
def record_tx(ctx, layer, action, recs, *, invalidated=(), created_plugins=(), profile_snap=None, stashed_files=()):
    doc = load_tx_log(ctx)
    tid = '{}-L{}-{}'.format(_utc().strftime("%Y%m%dT%H%M%SZ"), layer, uuid.uuid4().hex[:6])
    for r in recs: r.setdefault("tx_id", tid)
    row = mk(_TX_KEYS, tid, int(layer), action, "ACTIVE", list(recs), list(created_plugins), sorted(uniq(invalidated)), profile_snap or {}, _now())
    if stashed_files: row["stashed_files"] = list(stashed_files)
    vapp(doc, "transactions", row)
    _save_tx(ctx, doc)
    return tid
def _commit(ctx, layer, action, items, *, inv=(), cr=(), psnap=None, stashed=()):
    tid = record_tx(ctx, layer, action, plk(items, 2), invalidated=inv, created_plugins=cr, profile_snap=psnap, stashed_files=stashed)
    for mdir, plug, rec in items:
        rec["tx_id"] = tid
        record_receipt(mdir, plug, rec)
    if inv: invalidate_step6_receipts(ctx, inv)
    return tid
def _bak_rel(mdir, plug, layer):
    return base if nexi(Path(mdir, (base := '.modops-relief/{}.L{}.orig'.format(plug, layer)))) else '.modops-relief/{}.L{}.{}.orig'.format(plug, layer,
        uuid.uuid4().hex[:6])
def _flip(path, bit, layer):
    struct.pack_into('<I', (buf := bytearray((data := rbytes(path)))), 8, u32(buf, 8) | bit)
    arb_d(path.parent / (bak := _bak_rel(path.parent, path.name, layer)), data)
    _arb(path, (nb := bytes(buf)))
    return (bak, _SHA(data), _SHA(nb))
def sync_l2_receipt(ctx, mod, plug, ob, nb, fmap, *, hedr_upgraded=False, invalidated=()):
    mdir = mp(ctx, mod)
    arb_d(mdir / (bak := _bak_rel(mdir, plug, 2)), ob)
    return _commit(ctx, 2, 'l2_compact', [(mdir, plug, _rec(2, 'l2_compact', plug, mod, _SHA(nb), bak=bak, osha=_SHA(ob), hedr=hedr_upgraded,
        fmap={'0x%08X' % k: '0x%08X' % v for k, v in fmap.items()}, inv=invalidated))], inv=invalidated)
def _sync_rpaths(doc, md, plug, lay):
    mk_cf = cf(md.name)
    pk = cf(plug)
    same = by_veq((rem := [r for tt in doc['transactions'] if geq(tt, 'status', 'ACTIVE') for r in gseq(tt, 'receipts') if ng(r, 'restored_at') and cfk(r,
    'plugin') == pk and (cf(gstr(r, 'mod')) == mk_cf)]), 'layer', lay)
    for k_i, rp_f in enumerate(_rpaths(md, plug, lay)):
        if (prev := (last(same) if k_i == 0 and same else last(rem) if k_i == 1 and rem else None)) is not None:
            _wj(rp_f, prev)
        elif isf(rp_f) and is_dict((d := read_json_or(rp_f, None))) and (k_i == 0 or veq(d, 'layer', lay)):
            upd_k(d, 'status restored_at', 'RESTORED', _now())
            _wj(rp_f, d)
    return bool(same)
def _prune_baks(ctx, doc, baks, stashes=()):
    act = _act_txs(ctx) if doc is None else by_geq(doc["transactions"], "status", "ACTIVE")
    abaks = {cf(str(mp(ctx, gstr(r, "mod"), gstr(r, "backup_rel")))) for t in act for r in gseq(t, "receipts") if r.get("backup_rel") and ng(r, "restored_at")}
    for bp in baks:
        if cfnin(str(bp), abaks): unlink_ok(bp)
    if stashes:
        ast_ = {cf(str(_abs_p(ctx, s["stash"]))) for t in act for s in gseq(t, "stashed_files") if s.get("stash")}
        for sp in stashes:
            if cfnin(str(sp), ast_): unlink_ok(sp)
def mark_plugin_restored(ctx, plug, *, layer=2):
    doc, key, inv, baks, mods_hit, changed = load_tx_log(ctx), cf(plug), set(), [], [], False
    for tx in reversed(doc["transactions"]):
        if gne(tx, "status", "ACTIVE") or vne(tx, "layer", layer): continue
        hit = False
        for r in (recs := gseq(tx, "receipts")):
            if cfk(r, "plugin") == key and ng(r, "restored_at"):
                r["restored_at"], hit, changed = _now(), True, True
                if (rm := gstr(r, "mod")):
                    ap(mods_hit, mp(ctx, rm), r["plugin"])
                    if gstr(r, "backup_rel"): baks.append(mp(ctx, rm, r["backup_rel"]))
        if hit:
            inv.update(gseq(tx, "invalidated_generators"))
            if all(r.get("restored_at") for r in recs) and not gseq(tx, "created_plugins"):
                upd_k(tx, "status restored_at", "RESTORED", _now())
    if changed:
        for md, pn in mods_hit: _sync_rpaths(doc, md, pn, layer)
        _save_tx(ctx, doc)
        _prune_baks(ctx, doc, baks)
        if inv: invalidate_step6_receipts(ctx, inv)
    return sorted(inv)
def active_reverse_formid_map(ctx):
    rev = {}
    for tx in _act_txs(ctx):
        for r in gseq(tx, 'receipts'):
            if veq(r, 'layer', 2) and ng(r, 'restored_at') and is_dict((fm := r.get('formid_map'))):
                pk = cfk(r, 'plugin')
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
def pending_invalidations(ctx): return sorted({g for tx in _act_txs(ctx) for g in gseq(tx, "invalidated_generators")})
def invalidate_step6_receipts(ctx, generators=None):
    removed = []
    targets = cfs(pending_invalidations(ctx) if generators is None else generators)
    for k, mod, rfn in _STEP6_MAP:
        if any_sw(targets, k) and isf((p := mp(ctx, mod, rfn))):
            unlink_ok(p)
            removed.append(str(p))
    return removed
def _tx_artifacts(ctx, tx):
    out = []
    seen = set()
    for art in gseq(tx, 'created_plugins'):
        cands = [(p := _abs_p(ctx, art))]
        if extcf_in(p, _QT4058):
            cands.append(p.with_suffix('.bsa'))
            if isd(p.parent):
                pfx = stemcf(p) + ' - '
                cands.extend((q for q in p.parent.iterdir() if isf(q) and extcf_eq(q, '.bsa') and ncf(q).startswith(pfx)))
        for q in cands:
            if isf(q) and (k := cf(str(q))) not in seen:
                seen.add(k)
                out.append(q)
    return out
def restore_relief(ctx, *, layer=None, plugin=None, tx_id=None, dry_run=False):
    doc = load_tx_log(ctx)
    act = [(i, t) for i, t in enumerate(doc['transactions']) if geq(t, 'status', 'ACTIVE')]

    def res(st, fl, uw=(), rp=(), rm=()):
        return mk(_RES_KEYS, 'modops.relief-restore.v1', st, fl, list(uw), list(rp), list(rm))
    if not act:
        return res('NOOP', layer)

    def pof(t):
        return {cfk(r, 'plugin') for r in gseq(t, 'receipts') if r.get('plugin') and ng(r, 'restored_at')}

    def sof(t):
        return {cf(str(_abs_p(ctx, gstr(s, 'orig')))) for s in gseq(t, 'stashed_files') if gstr(s, 'orig')}
    if tx_id is not None:
        if not (seed := {i for i, t in act if geq(t, 'tx_id', tx_id)}):
            return res('NOOP', layer)
        fl = min((vi(t, 'layer') for i, t in act if i in seed))
    elif plugin:
        lo = 1 if layer is None else int(layer)
        if not (hits := [vi(t, 'layer') for _, t in act if cfin(plugin, pof(t)) and vi(t, 'layer') >= lo]):
            return res('NOOP', layer)
        fl = min(hits) if layer is None else lo
        seed = {i for i, t in act if vi(t, 'layer') >= fl}
    else:
        fl = 1 if layer is None else int(layer)
        seed = {i for i, t in act if vi(t, 'layer') >= fl}
    if not seed:
        return res('NOOP', fl)
    am = dict(act)
    todo_idx = set(seed)
    grew = True
    while grew:
        grew = False
        for j, tj in act:
            if j in todo_idx:
                continue
            if any((i < j and (vi(tj, 'layer') > vi(am[i], 'layer') or pof(tj) & pof(am[i]) or sof(tj) & sof(am[i]) or (bool(gmap(tj, 'profile_backup'))
    and bool(gmap(am[i], 'profile_backup')))) for i in todo_idx)):
                todo_idx.add(j)
                grew = True
    todo = sk([(i, am[i]) for i in todo_idx], lambda x: -x[0])
    if dry_run:
        return res('DRY_RUN', fl, [t['tx_id'] for _, t in todo], [r['plugin'] for _, t in todo for r in gseq(t, 'receipts') if r.get('plugin') and ng(r,
    'restored_at')], [str(q) for _, t in todo for q in _tx_artifacts(ctx, t)])
    vp_d = {}
    vs_d = {}
    cr_d = {}
    for _, tx in todo:
        cr_cf = {ncf(_abs_p(ctx, a)) for a in gseq(tx, 'created_plugins')}
        for r in reversed(gseq(tx, 'receipts')):
            if ng(r, 'restored_at') and gstr(r, 'plugin'):
                if cfk(r, 'plugin') in cr_cf:
                    cr_d[id(r)] = (mp(ctx, r['mod']) if gstr(r, 'mod') else None, r['plugin'])
                else:
                    ban(not (gstr(r, 'mod') and gstr(r, 'backup_rel')), 'RELIEF_BACKUP_MISSING: %s' % r.get('plugin'))
                    bp = (md := mp(ctx, r['mod'])) / r['backup_rel']
                    vp_d[id(r)] = (md, r['plugin'], _need_bak(bp, r.get('orig_sha256'), r['plugin']), bp)
        for sf in gseq(tx, 'stashed_files'):
            _need_bak((sp := _abs_p(ctx, sf['stash'])), sf.get('sha256'), sf.get('orig'), False)
            vs_d[id(sf)] = (_abs_p(ctx, sf['orig']), sp)
    rp, rm, uw, inv = ([], [], [], set())
    for _, tx in todo:
        baks = []
        stashes = []
        lay = vi(tx, 'layer')
        for r in reversed(gseq(tx, 'receipts')):
            if (it := vp_d.get(id(r))) is not None:
                md, plug, orig, bp = it
                _arb(md / plug, orig)
                r['restored_at'] = _now()
                still_l = _sync_rpaths(doc, md, plug, lay)
                rp.append(plug)
                baks.append(bp)
                if lay == 2 and (not still_l) and isd((cd := (md / '.modops-compact'))) and any((exi(cd / (plug + s)) for s in _QT4055)):
                    archive_receipt(cd, plug)
            elif (cr_it := cr_d.get(id(r))) is not None:
                r['restored_at'] = _now()
                if vok(cr_it, 0):
                    for rp_f in _rpaths(cr_it[0], cr_it[1], lay):
                        unlink_ok(rp_f)
        for sf in reversed(gseq(tx, 'stashed_files')):
            if (it := vs_d.get(id(sf))) is not None:
                _copy_durable(it[1], it[0])
                stashes.append(it[1])
        for q in _tx_artifacts(ctx, tx):
            if isf(q):
                q.unlink()
                rm.append(str(q))
        _put_psnap(ctx, gmap(tx, 'profile_backup'))
        inv.update(gseq(tx, 'invalidated_generators'))
        upd_k(tx, 'status restored_at', 'RESTORED', _now())
        uw.append(tx['tx_id'])
        _save_tx(ctx, doc)
        _prune_baks(ctx, doc, baks, stashes)
    if inv:
        invalidate_step6_receipts(ctx, inv)
    return res('RESTORED', fl, uw, rp, rm)
def _body(data, pos, end, flags): return decompress_record(data[pos + 24:end], 64 << 20) if flags & COMPRESSED else data[pos + 24:end]
def _sub_bit0(body, tag): return any(pl and (pl[0] & 1) for _t, pl in iter_subrecords(body, wanted={tag}))
def _sb(ctx, plug, ok, saves): return save_blocker(ctx, plug, owner_override=ok, inventory=saves, all_profiles=True)
def _has_interior_cell(data):
    try: meta = read_tes4(data, len(data))
    except _E_OV: return True
    for pos, kind, flags, _f, end, _d in iter_records(data, len(data), meta["start"]):
        if kind == b"CELL":
            try:
                if _sub_bit0(_body(data, pos, end, flags), b"DATA"): return True
            except ValueError: return True
    return False
def apply_layer1(ctx, candidates, *, reference_index=None, engine_fixes=None, allow_save_loss=False, dry_run=False):
    from modops_stability import check_engine_fixes, eligibility, scan_formids
    if not candidates:
        return ([], [], None)
    esl_ok = gb(check_engine_fixes(ctx) if engine_fixes is None else engine_fixes, "bESLCellLoadBug")
    l1_h = gmap((ridx := _ridx(ctx, candidates, reference_index)), "l1_hits")
    saves = ridx.get("saves")
    ok_c = []
    skp = []
    seen = set()
    for c in candidates:
        if (pk := cf((plug := c["plugin"]))) in seen:
            continue
        seen.add(pk)
        path = mp(ctx, mod, plug) if (mod := c.get("mod")) else None
        why = "ADOPTED_IMMUTABLE" if _is_imm(ctx, mod) else ("NOT_REGULAR_ESP" if not path or extcf(path) != ".esp" or nisf(path) or (not nsym(path))
            else _sb(ctx, plug, allow_save_loss, saves) or l1_h.get(pk))
        if not why:
            if not all_form_version_44((data := rbytes(path)), allow_zero=True):
                why = "UNSUPPORTED_FORM_VERSION"
            elif _has_interior_cell(data) and (not esl_ok):
                why = "ESL_CELL_LOAD_BUG_UNPROTECTED"
            else:
                ok, reason = try_or(lambda p=path: eligibility(scan_formids(p)), _QT4054, _E_OV)
                if not ok:
                    why = reason
        if why:
            ap_d(skp, "plugin mod status reason", plug, mod, "SKIPPED", why)
        else:
            ap(ok_c, c, path)
    if dry_run:
        return (plk(ok_c, 0), skp, None)
    flg = []
    items = []
    flipped = []
    try:
        for c, path in ok_c:
            bak, osha, nsha = _flip(path, _ESL, 1)
            ap(flipped, path, path.parent / bak)
            ap(items, path.parent, c["plugin"], _rec(1, "esl_flag", c["plugin"], c.get("mod"), nsha, bak=bak, osha=osha))
            flg.append(c["plugin"])
        tid = _commit(ctx, 1, "esl_flag", items) if items else None
    except BaseException:
        for path, bp in reversed(flipped):
            if isf(bp):
                try_or(lambda p=path, b=bp: _arb(p, rbytes(b)), None, OSError)
        raise
    return (flg, skp, tid)
def _active_vis(ctx):
    mods = ordered_mods(ctx.profile_dir)
    return active_plugins_list(ctx.profile_dir), plugin_paths(ctx.mo2, ctx.game, mods), mods
def _esps(active, vis):
    for i, n in enumerate(active):
        if (v := cg(vis, n)) and (prov := v.get('provider')) and extcf_eq((p := v['path']), '.esp'):
            yield (i, n, prov, p)
def _esp_cands(active, vis): return [{'plugin': n, 'mod': prov} for _, n, prov, _ in _esps(active, vis)]
def _is_light_file(p):
    if extcf_eq(p, '.esl'):
        return True
    try:
        with p.open('rb') as fh:
            h = fh.read(24)
    except OSError:
        return False
    return leq(h, 24) and h.startswith(b'TES4') and bool(u32(h, 8) & _ESL)
def _count_light(active, vis):
    return sum((1 for n in active if (v := cg(vis, n)) and _is_light_file(v['path'])))
def _vfs_roots(ctx, mods):
    return [d for d in (*(mp(ctx, m) for m in mods), m2(ctx, "overwrite"), gm_data(ctx)) if d and isd(d)]
def _vfs_ext(ctx, mods, ext):
    return [q for d in _vfs_roots(ctx, mods) for q in d.iterdir() if isf(q) and extcf_eq(q, ext)]
def _vfs_seq_set(ctx, mods):
    out = {ncf(q) for d in (*_vfs_roots(ctx, mods), mp(ctx, 'ModOps_SEQ_Overrides')) if isd((sd := (d / 'Seq'))) for q in sd.iterdir() if isf(q)
        and extcf_eq(q, '.seq')}
    for bf in _vfs_ext(ctx, mods, '.bsa'):
        for r in try_or(lambda q=bf: bsa_inventory(q), (), _E_OV):
            if wraps((nm := sl(r['name']).casefold()), 'seq/', '.seq'):
                out.add(pn_of(nm))
    return out
def _rec_keys(path, *, only_overrides=False):
    out = set()
    try:
        pm = cfl((meta := read_tes4((data := rbytes(path)), len(data)))['masters'])
        own = cf(path.name)
        for _pos, kind, flags, fid, _end, _d in iter_records(data, len(data), meta['start']):
            if not flags & 4096 and (not only_overrides or fid >> 24 < len(pm)):
                out.add((pm[idx] if (idx := (fid >> 24)) < len(pm) else own, fid & 16777215, kind))
    except _E_OV:
        pass
    return out
def _order_bounds(active, vis, rows, skip_cf=()):
    pk = {}

    def get_k(u):
        if (k := cf(u)) not in pk:
            pk[k] = _rec_keys(sub2(vis, k, 'path')) if k in vis else set()
        return pk[k]
    bounds = []
    for n, lo, hi, ks in rows:
        mf = {cf(u) for u in active[:lo] if cfnin(u, skip_cf) and get_k(u) & ks}
        mp_s = {cf(u) for u in active[hi + 1:] if cfnin(u, skip_cf) and get_k(u) & ks}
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
    return 1 if nisd(out_dir) else max((int(m) for q in out_dir.iterdir() if wraps((nm := q.name), prefix, suffix)
        and (m := nm[len(prefix):-len(suffix)]).isdecimal()), default=0) + 1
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
                out.append('+' + l[1:])
                hit = True
            else:
                out.append(l)
        if hit:
            return out
        pos = next((i for i, l in enumerate(out) if l.strip() and nsw(l, '#')), len(out))
        if tgt == cf(_PACK_MOD):
            while pos < len(out) and out[pos][:1] in '+-' and cf_start(out[pos][1:].strip(), _TIER14B_PFX):
                pos += 1
        out.insert(pos, '+' + mod_name)
        return out
    _rewrite_txt(ctx, 'modlist.txt', _upd)
def _post_loot(ctx, tx_id, loot_fn, fallback=None, extra=None):
    try:
        if loot_fn: loot_fn(ctx)
        elif fallback: fallback()
        ban(probs := load_order_problems(ctx.profile_dir, _active_vis(ctx)[1]), "; ".join(probs[:5]))
        return None, (extra() if extra else None)
    except Exception as exc:
        restore_relief(ctx, tx_id=tx_id)
        return str(exc), None
def _sync_merge_txts(ctx, merged, disabled, anchor):
    dis = cfs(disabled)
    mk_cf = cf(merged)
    for fn, star in _QT4053:
        def _upd(lines, s=star):
            out = []
            placed = False
            for ln in lines:
                nm = ln.strip().lstrip("*")
                if (k := cf(nm)) == mk_cf: continue
                out.append(nm if (s and k in dis) else ln)
                if anchor and k == cf(anchor) and not placed:
                    out.append(("*" if s else "") + merged)
                    placed = True
            return out if placed else [*out, ("*" if s else "") + merged]
        _rewrite_txt(ctx, fn, _upd)
    _enable_mod(ctx, _MERGE_MOD)
def _decode_esl_plugin(name, path):
    import modops_conflict_patch as cp
    try:
        meta = read_tes4((data := rbytes(path)), len(data))
    except _E_OV:
        return (None, 'UNREADABLE_PLUGIN')
    if meta['flags'] & 128:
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
            if any((veq(it, 0, nc) or vnin(it, 0, pm_cf) for it in pts if is_tup(it))):
                return (None, 'SELF_OR_MERGED_MASTER_REF')
            ap(subs, tag, pts)
        ap(recs, (cfk(pm, idx), fid & 16777215, kind), (flags & ~COMPRESSED, subs))
    return ((pm, recs), None)
def _build_merged_esl(win_items, out_path):
    import modops_conflict_patch as cp
    merged_cf = cfs(plk(win_items, 0))
    all_masters = []
    seen_m = set()
    winners = {}
    for name, path in win_items:
        dec, err = _decode_esl_plugin(name, path)
        if err or not dec:
            return (None, err or 'UNSUPPORTED_PLUGIN')
        for m in dec[0]:
            if (mc := cf(m)) not in seen_m:
                seen_m.add(mc)
                all_masters.append(m)
        for rk, rv in dec[1]:
            winners[rk] = rv
    used_m = {om for om, _, _ in winners} | {it[0] for _, subs in winners.values() for _, pts in subs for it in pts if is_tup(it)}
    if any((m in merged_cf or m not in seen_m for m in used_m)):
        return (None, 'SELF_OR_MERGED_MASTER_REF')
    if lgt((masters := cf_keep(all_masters, used_m)), MAX_MERGED_MASTERS):
        return (None, 'TOO_MANY_MASTERS')
    mi = {cf(m): i for i, m in enumerate(masters)}
    by_k = {}
    for (om, oid, kind), (fl, subs) in winners.items():
        push(by_k, kind, _PK('<4sIIIIHH', kind, len((body := b''.join((b'XXXX' + _PK('<HI', 4, len(pl)) + t + _PK('<H', 0)
            + pl if lgt((pl := cp.encode_parts(pts, lambda k: mi[k[0]] << 24 | k[1])), 65535) else t + _PK('<H',
                len(pl)) + pl for t, pts in subs)))), fl, mi[om] << 24 | oid, 0, 44, 0) + body)
    arb_d(out_path, (blob := (tes4_bytes(lmap(_z1252, masters), (rcnt := sum_m(len, by_k.values())), b'ModOps Light Patch Merge\x00', grup_count=len(by_k))
        + b''.join((pack_grup(k, b''.join(r)) for k, r in sitems(by_k))))))
    return (mk('masters records sha256', masters, rcnt, _SHA(blob)), None)
def _l3_windows(ctx, active, vis, mods, reference_index, allow_save_loss, assumed_light=()):
    from modops_stability import scan_formids
    deps = all_dependents(ctx)
    hits = gmap((ridx := _ridx(ctx, _esp_cands(active, vis), reference_index)), 'hits')
    saves = ridx.get('saves')
    bsas = smap(ncf, _vfs_ext(ctx, mods, '.bsa'))
    inis = smap(stemcf, _vfs_ext(ctx, mods, '.ini'))
    al_cf = cfs(assumed_light)
    elig = {}
    for i, n, prov, p in _esps(active, vis):
        if cfin(prov, _SKIP_P):
            continue
        if (fl := (info := scan_formids(p, strict=False))['flags']) & (_ESM | 128) or (not fl & _ESL and cfnin(n,
    al_cf)) or info['new_records'] or (not info['all_records']) or info.get('malformed_master_index'):
            continue
        if _has_bsa(bsas, n) or stcf(n) in inis or isf(p.with_suffix('.ini')) or cg(hits, n) or _sb(ctx, n, allow_save_loss, saves):
            continue
        if not gt(deps, cf(n)) and (not partition_dependents([n])[1]) and ((dec := _decode_esl_plugin(n, p)[0]) is not None) and dec[1]:
            elig[i] = (n, p, cfs(info['masters']))
    wins = []
    cur = []
    cur_m = set()
    for i in range(len(active) + 1):
        if i in elig and lle(cur_m | sub2(elig, i, 2), MAX_MERGED_MASTERS):
            cur.append(elig[i][:2])
            cur_m |= sub2(elig, i, 2)
        else:
            if lge(cur, MIN_MERGE_WINDOW):
                wins.append(cur)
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
    try:
        for wi, win in enumerate(wins, _next_idx(out_dir, 'ModOps - Light Patch Merge ', '.esp')):
            mn = 'ModOps - Light Patch Merge %s.esp' % wi
            built, err = _build_merged_esl(win, out_dir / mn)
            if err or not built:
                continue
            ap(built_w, mn, (nms := plk(win, 0)), set().union(*(_rec_keys(p) for _, p in win)))
            cr.append((art := '{}/{}'.format(_MERGE_MOD, mn)))
            mg.extend(nms)
            ap(items, out_dir, mn, _rec(3, 'l3_merge', mn, _MERGE_MOD, built['sha256'], cr=[art], inv=_CP_INV))
        if not items:
            return ret('NO_ELIGIBLE_WINDOW')
        for mn, nms, _ in built_w:
            _sync_merge_txts(ctx, mn, nms, last(nms))
        tid = _commit(ctx, 3, 'l3_merge', items, inv=_CP_INV, cr=cr, psnap=psnap)
    except BaseException:
        for mn, _, _ in built_w:
            unlink_ok(out_dir / mn)
        _put_psnap(ctx, psnap)
        raise
    pre_r = {cf(n): i for i, n in enumerate(active)}
    rows = [(mn, min(rs), max(rs), wkeys) for mn, nms, wkeys in built_w if (rs := [cv(pre_r, n) for n in nms if cfin(n, pre_r)])]
    bounds, _ = _order_bounds(active, vis, rows, cfs(mg))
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
            if not (s := ln.strip()) or s.startswith("#"):
                (hdr if not (esms or mv or rest) else esms if not (past_m or mv or rest) else rest).append(ln)
            elif (k := cf((nm := s.lstrip("*")))) in hset:
                mv.append(ln)
            elif not past_m and _is_m(nm, vis, mc):
                esms.append(ln)
            else:
                if k in aset:
                    past_m = True
                rest.append(ln)
        return [*hdr, *esms, *mv, *rest]
    for fn in _QT4051:
        _rewrite_txt(ctx, fn, _ord)
def apply_layer4(ctx, *, force=False, spec_count=None, reference_index=None, loot_fn=None, allow_save_loss=False):
    active, vis, mods = _active_vis(ctx)

    def meas():
        return g0(count_refs(ctx.mo2, ctx.profile_dir, gm_data(ctx)), 'spec_count')
    before = meas() if spec_count is None else int(spec_count)

    def ret(st, esm=(), skp=(), **kw):
        return {**mk('status spec_count esmified skipped', st, before, list(esm), list(skp)), **kw}
    if before < ESMIFY_TRIGGER and (not force):
        return ret('DORMANT')
    l1_h = gmap((ridx := _ridx(ctx, _esp_cands(active, vis), reference_index)), 'l1_hits')
    saves = ridx.get('saves')
    seq_set = _vfs_seq_set(ctx, mods)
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
        if not why and (h_ov := _rec_keys(p, only_overrides=True)) and any((not _is_m(u, vis, mc) and pk_of(u) & h_ov for u in active[:idx_i])):
            why = 'ESMIFY_ORDER_CONFLICT'
        if why:
            ap_d(skp, 'plugin mod reason', n, prov, why)
        else:
            ap(chosen, n, prov, p, trefs, idx_i)
    if not chosen:
        return ret('NO_CANDIDATES', skp=skp)
    l4_bounds, _ = _order_bounds(active, vis, [(n, i, i, hk) for n, _, p, _, i in chosen if (hk := _rec_keys(p))])
    psnap = _snap_txts(ctx)
    items = []
    esm = []
    for n, prov, p, trefs, _ in sk(chosen, lambda x: -x[3]):
        bak, osha, nsha = _flip(p, _ESM, 4)
        ap(items, p.parent, n, _rec(4, 'l4_esmify', n, prov, nsha, bak=bak, osha=osha, inv=_CP_INV, temp_refs_freed=trefs))
        esm.append(n)
    tid = _commit(ctx, 4, 'l4_esmify', items, inv=_CP_INV, psnap=psnap)

    def chk():
        _chk_order(ctx, l4_bounds, 'ESMIFY_ORDER_CONFLICT:')
        after = meas()
        ban(spec_count is None and after >= before, 'REF_COUNT_NOT_REDUCED')
        return after
    err, after = _post_loot(ctx, tid, loot_fn, lambda: _hoist_esms(ctx, esm, vis, mc, active), chk)
    return ret('ROLLED_BACK', skp=skp, reason='ESMIFY_ROLLBACK_POST_LOOT: ' + err) if err else ret('ESMIFIED', esm, skp, tx_id=tid, after_spec_count=after)
def _tes4_hash(name, ext=''):
    b = _z1252_s(name.replace('/', '\\').lower())[:-1]
    eb = _z1252_s(ext.lower())[:-1]
    h2 = h3 = 0
    for c in b[1:-2]:
        h2 = h2 * 65599 + c & 4294967295
    for c in eb:
        h3 = h3 * 65599 + c & 4294967295
    return (h2 + h3 & 4294967295) << 32 | ((last(b) if b else 0) | (b[-2] if lgt(b, 2) else 0) << 8 | (len(b) & 255) << 16 | (b[0] if b else 0) << 24
    | g0(_BSA_EXT_FLAGS, ext.lower()))
def write_bsa_v105(out_path, files):
    by_d = {}
    file_flags = 0
    for rel, data in files:
        f, _, fn = (norm := sl(rel).lower().replace('/', '\\')).rpartition('\\')
        st, sep, ex = fn.rpartition('.')
        ext = '.' + ex if sep else ''
        file_flags |= g0(_BSA_FILE_FLAGS, ext) | (16 if norm.startswith('sound\\voice\\') else 0)
        push(by_d, f, (_tes4_hash(st if sep else fn, ext), fn, data))
    for f in (folders := sk(by_d.keys(), lambda f: (_tes4_hash(f), f))):
        by_d[f] = sk(by_d[f], ig(0, 1))
    f_b = lmap(_z1252_s, folders)
    ban(any((lgt(fb, 255) for fb in f_b)), 'BSA_FOLDER_PATH_TOO_LONG')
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
    cands = [Path(ga(ctx, 'tools') or m2(ctx, 'tools'), 'bsarch/BSArch.exe')]
    exp_sha = _BSARCH_SHA256
    if (tp := try_or(lambda: __import__('modops_toolpins'), None, ImportError)) and (m := try_or(lambda: tp.load_manifest('bsarch'), None, Exception)):
        if (ep := try_or(lambda: tp.tool_exe(ctx, 'bsarch'), None, Exception)):
            cands.insert(0, Path(ep))
        exp_sha = gstr(m, 'sha256').lower() or exp_sha
    return nx((p for p in cands if isf(p) and hash_file(p).lower() == exp_sha))
def _pack_one_bsa(out_bsa, b_its, bsarch=None):
    if bsarch is None:
        return write_bsa_v105(out_bsa, [(r, rbytes(p)) for r, _, p, _ in b_its])
    with tempfile.TemporaryDirectory(prefix='.modops-bsa-', dir=out_bsa.parent) as td:
        for r, _, p, _ in b_its:
            mkdirp((dst := Path(td, r)))
            try_or(lambda: os.link(p, dst), None, OSError)
            if nisf(dst):
                shutil.copy2(p, dst)
        run_hidden([str(bsarch), 'pack', td, str(out_bsa), '-sse', *([] if all((extcf_in(p, PACK_UNCOMPRESSED_EXTS) for _, _, p,
            _ in b_its)) else ['-z'])], check=True, timeout=600)
    return rbytes(out_bsa)
def _bin_assets(items, cap_b):
    bins = []
    cur = []
    cur_b = 36
    cur_f = set()
    for r, m, p, raw in items:
        fp, _, fn = r.rpartition('/')
        fl = len(_z1252_s(fp))
        fnl = len(_z1252_s(fn))
        sz = fsz(p)
        if fl > 255 or sz > 1073741823 or 78 + fl + fnl + sz > cap_b:
            continue
        ov = 17 + fnl + (0 if fp in cur_f else 25 + fl)
        if cur and cur_b + ov + sz > cap_b:
            bins.append(cur)
            cur = []
            cur_b = 36
            cur_f = set()
            ov = 42 + fl + fnl
        ap(cur, r, m, p, raw)
        cur_f.add(fp)
        cur_b += ov + sz
    if cur:
        bins.append(cur)
    return bins
def pack_loose_asset_packs(ctx, *, force=False, max_pack_bytes=None, dry_run=False, stash_dir=None):
    active, vis, mods = _active_vis(ctx)
    seen, conf, total, pm_cf = ({}, set(), 0, cf(_PACK_MOD))
    for m in mods:
        if (mc := cf(m)) == pm_cf or nisd((mdir := mp(ctx, m))):
            continue
        is_sk = mc in _SKIP_P
        for p in grglob(mdir):
            if nisf(p) or p.is_symlink() or (rel := (raw := sl(relp(p, mdir))).lower()).startswith('.modops-'):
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
    pm_off = isd((out_dir := mp(ctx, _PACK_MOD))) and pm_cf not in cfs(mods)
    ex_bsas = [q for q in out_dir.iterdir() if isf(q) and extcf_eq(q, '.bsa')] if pm_off else []
    ex_esps = sk((q.name for q in out_dir.iterdir() if isf(q) and extcf_eq(q, '.esp')), cf) if pm_off else []
    bsa_files = _vfs_ext(ctx, mods, '.bsa')
    bsa_m = {sl(row['name']).lower() for bf in bsa_files + ex_bsas for row in try_or(lambda q=bf: bsa_inventory(q), (), _E_OV)}
    cap_b = min(int(max_pack_bytes or PACK_MAX_BSA_BYTES), 2147418112)
    main_its = []
    tex_its = []
    for r, (m, p, raw) in sitems(seen):
        if cfin(m, _SKIP_P) or _is_imm(ctx, m) or r in conf or (r in bsa_m) or (not raw.isascii()) or ((ex := extcf(p)) not in PACK_EXTS) or (ex
    in PACK_EXCLUDED_EXTS) or (not nsw(r, PACK_EXCLUDED_PREFIXES)):
            continue
        ap(tex_its if ex == '.dds' else main_its, r, m, p, raw)
    if not (n := max(len((m_bins := _bin_assets(main_its, cap_b))), len((t_bins := _bin_assets(tex_its, cap_b))))):
        return ret('NO_ELIGIBLE_ASSETS')
    slots = [(m_bins[k] if k < len(m_bins) else [], t_bins[k] if k < len(t_bins) else []) for k in range(n)]
    new_bsas = sum((bool(mb) + bool(tb) for mb, tb in slots))
    ab = len(bsa_files) + len(ex_bsas)
    ne = sum((cfnin(x, cfs(active)) for x in ex_esps))
    if _count_light(active, vis) + ne + n > LIGHT_HARD or ab + new_bsas > BSA_CAP or len(active) + ne + ab + n + new_bsas > STDIO_CAP:
        return ret('BLOCKED', reason='PACK_SLOT_BUDGET_EXCEEDED')
    if dry_run:
        return ret('DRY_RUN', [{'files': len(mb) + len(tb)} for mb, tb in slots])
    nonce = uuid.uuid4().hex[:6]
    sroot = Path(_op_abspath(str(m2(ctx, 'modops/relief-stash', nonce) if stash_dir is None else stash_dir)))
    ban((mods_abs := Path(_op_abspath(str(m2(ctx, 'mods'))))) in sroot.parents or sroot == mods_abs, 'STASH_INSIDE_MODS_FORBIDDEN')
    psnap, bsarch, packs, cr, items, stashed, new_p = (_snap_txts(ctx), _find_bsarch(ctx), [], [], [], [], [])
    mkdirs(out_dir)
    try:
        for i, (mb, tb) in enumerate(slots, max(_next_idx(out_dir, 'ModOps - Asset Pack ', '.esp'), _next_idx(out_dir, 'ModOps - Asset Pack ', '.bsa'))):
            pfx = 'ModOps - Asset Pack %s' % i
            slot_cr = [f"{_PACK_MOD}/{(en := (pfx + '.esp'))}"]
            bsa_rows = []
            for bn, b_its in [(pfx + '.bsa', mb), (pfx + ' - Textures.bsa', tb)] if mb and tb else [(pfx + '.bsa', mb or tb)]:
                bsa_b = _pack_one_bsa(out_dir / bn, b_its, bsarch)
                ban(lne(bsa_inventory(out_dir / bn), len(b_its)), 'PACK_VERIFY_COUNT_MISMATCH')
                slot_cr.append(f'{_PACK_MOD}/{bn}')
                ap(bsa_rows, bn, len(b_its), _SHA(bsa_b), b_its)
            arb_d(out_dir / en, (esl_b := tes4_bytes([], 0, b'ModOps Asset Pack\x00')))
            cr.extend(slot_cr)
            new_p.append(en)
            pk_row = mk('esl bsa files bsa_sha256', en, sub2(bsa_rows, 0, 0), sum_p(bsa_rows, 1), sub2(bsa_rows, 0, 2))
            if lgt(bsa_rows, 1):
                upd_k(pk_row, 'textures_bsa textures_sha256', sub2(bsa_rows, 1, 0), sub2(bsa_rows, 1, 2))
            packs.append(pk_row)
            ap(items, out_dir, en, _rec(3, 'asset_pack', en, _PACK_MOD, _SHA(esl_b), cr=slot_cr))
            for _, _, _, b_its in bsa_rows:
                for _, m, p, raw in b_its:
                    sha = hash_file(p)
                    _move_stash(p, (dst_s := (sroot / m / raw)))
                    ap_d(stashed, 'orig stash sha256', f'{m}/{raw}', 'modops/relief-stash/{}/{}/{}'.format(nonce, m, raw) if stash_dir is None
    else str(dst_s), sha)
        p_cf = cfs((all_p := (ex_esps + new_p)))
        for fn, star in _QT4053:
            _rewrite_txt(ctx, fn, lambda ls, s=star: [l for l in ls if cfnin(l.strip().lstrip('*'), p_cf)] + [('*' if s else '') + x for x in all_p])
        _enable_mod(ctx, _PACK_MOD)
        tid = _commit(ctx, 3, 'asset_pack', items, cr=cr, psnap=psnap, stashed=stashed)
    except BaseException:
        for sf in reversed(stashed):
            if isf((sp := _abs_p(ctx, sf['stash']))):
                _move_stash(sp, mp(ctx, sf['orig']))
        for art in cr:
            unlink_ok(mp(ctx, art))
        _put_psnap(ctx, psnap)
        raise
    return ret('PACKED', packs, tx_id=tid)
