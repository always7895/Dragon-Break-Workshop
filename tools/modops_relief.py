"""4-Layer Safe ESP/ESL/Ref-Handle Relief, Transaction Journal, Unwind-Floor Restore & Batch Pack ESL BSA."""
import datetime as dt, struct, uuid
from pathlib import Path
from modops_conflicts import COMPRESSED, decompress_record, is_master_plugin, iter_records, iter_subrecords, ordered_mods, pack_grup, plugin_paths, read_tes4
from modops_shared import use_shared
from modops_vfs_engine import all_dependents, all_form_version_44, archive_receipt, bsa_inventory, build_reference_index, count_refs, load_order_problems, partition_dependents, save_blocker
use_shared(globals(), "relief_c")
_ESM = 1
_ESL = 512
_PERSIST = 1024
_PK = struct.pack
_SKIP_P = cfs((_MERGE_MOD, _PACK_MOD))
_CP_INV = ("ModOps - Conflict Patch.esp",)
def _utc(): return dt.datetime.now(dt.timezone.utc)
def _now(): return _utc().strftime("%Y-%m-%dT%H:%M:%SZ")
def _wj(p, d): write_json(p, d, durable=True)
def _arb(p, b): atomic_replace_bytes(p, b, make_parents=False, durable=True)
def _ridx(ctx, cands, ridx): return build_reference_index(ctx, cands, progress_every=0) if ridx is None else ridx
def _act_txs(ctx): return by_geq(load_tx_log(ctx)["transactions"], "status", "ACTIVE")
def load_tx_log(ctx):
    d = read_json_or(pf(ctx, TX_FILE), None)
    return mk('schema transactions', TX_SCHEMA, []) if ndict(d) or gne(d, "schema", TX_SCHEMA) or nlist(d.get("transactions")) else d
def _save_tx(ctx, doc):
    mkdirs(ctx.profile_dir)
    _wj(pf(ctx, TX_FILE), doc)
def _snap_txts(ctx): return {fn: rbytes(p).decode("utf-8-sig", "replace") for fn in _PROFILES_FN if isf(p := pf(ctx, fn))}
def _rec(layer, action, plug, mod, nsha, *, bak="", osha="", hedr=False, fmap=None, cr=(), inv=(), **kw):
    return {**mk(_REC_KEYS, RELIEF_SCHEMA, int(layer), action, plug, mod, bak, osha, nsha, bool(hedr), fmap or {}, list(cr), sorted(uniq(inv)), _now()), **kw}
def record_receipt(mdir, plug, rec):
    mkdirs(rd := Path(mdir, ".modops-relief"))
    for fn in (f"{plug}.L{g0(rec, 'layer')}.json", f"{plug}.json"): _wj(rd / fn, rec)
    return str(rd / f"{plug}.json")
def record_tx(ctx, layer, action, recs, *, invalidated=(), created_plugins=(), profile_snap=None):
    doc = load_tx_log(ctx)
    tid = ('%s-L%s-%s' % (_utc().strftime('%Y%m%dT%H%M%SZ'), layer, uuid.uuid4().hex[:6]))
    for r in recs: r.setdefault("tx_id", tid)
    vapp(doc, "transactions", mk(_TX_KEYS, tid, int(layer), action, "ACTIVE", list(recs), list(created_plugins), sorted(uniq(invalidated)), profile_snap or {}, _now()))
    _save_tx(ctx, doc)
    return tid
def _commit(ctx, layer, action, items, *, inv=(), cr=(), psnap=None):
    tid = record_tx(ctx, layer, action, plk(items, 2), invalidated=inv, created_plugins=cr, profile_snap=psnap)
    for mdir, plug, rec in items:
        rec["tx_id"] = tid
        record_receipt(mdir, plug, rec)
    if inv: invalidate_step6_receipts(ctx, inv)
    return tid
def _flip(path, bit, layer):
    buf = bytearray(data := rbytes(path))
    struct.pack_into("<I", buf, 8, u32(buf, 8) | bit)
    bak = ('.modops-relief/%s.L%s.orig' % (path.name, layer))
    arb_d(path.parent / bak, data)
    _arb(path, nb := bytes(buf))
    return bak, sha256_bytes(data), sha256_bytes(nb)
def sync_l2_receipt(ctx, mod, plug, ob, nb, fmap, *, hedr_upgraded=False, invalidated=()):
    mdir = mp(ctx, mod)
    bak = f".modops-relief/{plug}.L2.orig"
    arb_d(mdir / bak, ob)
    rec = _rec(2, "l2_compact", plug, mod, sha256_bytes(nb), bak=bak, osha=sha256_bytes(ob), hedr=hedr_upgraded,
               fmap={f"0x{k:08X}": f"0x{v:08X}" for k, v in fmap.items()}, inv=invalidated)
    return _commit(ctx, 2, "l2_compact", [(mdir, plug, rec)], inv=invalidated)
def mark_plugin_restored(ctx, plug, *, layer=2):
    doc = load_tx_log(ctx)
    key = cf(plug)
    for tx in reversed(doc["transactions"]):
        if geq(tx, "status", "ACTIVE") and veq(tx, "layer", layer) and any(cfk(r, "plugin") == key for r in gseq(tx, "receipts")):
            upd_k(tx, 'status restored_at', "RESTORED", _now())
            return _save_tx(ctx, doc)
def active_reverse_formid_map(ctx):
    rev = {}
    for tx in _act_txs(ctx):
        for r in gseq(tx, "receipts"):
            if veq(r, "layer", 2) and is_dict(fm := r.get("formid_map")):
                pk = cfk(r, "plugin")
                for o, n in fm.items():
                    try: rev[(pk, int(str(n), 16) & 0xFFFFFF)] = int(str(o), 16) & 0xFFFFFF
                    except ValueError: pass
    return rev
def pending_invalidations(ctx):
    return sorted({g for tx in _act_txs(ctx) for g in gseq(tx, "invalidated_generators")})
def invalidate_step6_receipts(ctx, generators=None):
    removed = []
    targets = cfs(generators or pending_invalidations(ctx))
    for k, mod, rfn in _STEP6_MAP:
        if any(g.startswith(k) for g in targets) and isf(p := mp(ctx, mod, rfn)):
            unlink_ok(p)
            removed.append(str(p))
    return removed
def restore_relief(ctx, *, layer=None, plugin=None, dry_run=False):
    doc = load_tx_log(ctx)
    act = [(i, t) for i, t in enumerate(doc["transactions"]) if geq(t, "status", "ACTIVE")]
    res = lambda st, fl, uw=(), rp=(), rm=(): mk(_RES_KEYS, "modops.relief-restore.v1", st, fl, list(uw), list(rp), list(rm))
    if not act: return res("NOOP", layer)
    if layer is not None: fl = int(layer)
    elif plugin:
        hits = [t["layer"] for _, t in act if any(cfk(r, "plugin") == cf(plugin) for r in gseq(t, "receipts"))]
        if not hits: return res("NOOP", None)
        fl = min(hits)
    else: fl = 1
    todo = sk([(i, t) for i, t in act if vi(t, "layer") >= fl], lambda x: (-vi(x[1], "layer"), -x[0]))
    if dry_run:
        return res("DRY_RUN", fl, [t["tx_id"] for _, t in todo], [r["plugin"] for _, t in todo for r in gseq(t, "receipts") if r.get("plugin")],
                   [p for _, t in todo for p in gseq(t, "created_plugins")])
    rp = []
    rm = []
    uw = []
    inv = set()
    for _, tx in todo:
        for r in reversed(gseq(tx, "receipts")):
            mod, plug, bak = (gstr(r, k) for k in ("mod", "plugin", "backup_rel"))
            if mod and plug and bak:
                md = mp(ctx, mod)
                ban(nisf(bp := md / bak), f"RELIEF_BACKUP_MISSING: {bp}")
                ban(sha256_bytes(orig := rbytes(bp)) != r.get("orig_sha256"), f"RELIEF_BACKUP_HASH_MISMATCH: {plug}")
                _arb(md / plug, orig)
                rp.append(plug)
                if veq(tx, "layer", 2) and isd(cd := md / ".modops-compact") and any(exi(cd / f"{plug}{s}") for s in (".json", ".orig")):
                    archive_receipt(cd, plug)
        for art in gseq(tx, "created_plugins"):
            p = Path(art) if Path(art).is_absolute() else mp(ctx, art)
            for q in (p, p.with_suffix(".bsa")):
                if isf(q):
                    unlink_ok(q)
                    rm.append(str(q))
        for fn, txt in gmap(tx, "profile_backup").items():
            if is_text(txt): write_profile_text(pf(ctx, fn), txt)
        inv.update(gseq(tx, "invalidated_generators"))
        upd_k(tx, 'status restored_at', "RESTORED", _now())
        uw.append(tx["tx_id"])
    _save_tx(ctx, doc)
    invalidate_step6_receipts(ctx, inv)
    return res("RESTORED", fl, uw, rp, rm)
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
def apply_layer1(ctx, candidates, *, reference_index=None, engine_fixes=None, allow_save_loss=False):
    from modops_stability import check_engine_fixes, eligibility, scan_formids
    if not candidates: return [], [], None
    esl_ok = gb(check_engine_fixes(ctx) if engine_fixes is None else engine_fixes, "bESLCellLoadBug")
    ridx = _ridx(ctx, candidates, reference_index)
    l1_h = gmap(ridx, "l1_hits")
    saves = ridx.get("saves")
    flg = []
    skp = []
    items = []
    for c in candidates:
        plug = c["plugin"]
        mod = c.get("mod")
        path = mp(ctx, mod, plug) if mod else None
        why = ("NOT_REGULAR_ESP" if not path or nisf(path) or not nsym(path)
               else _sb(ctx, plug, allow_save_loss, saves) or l1_h.get(cf(plug)))
        if not why:
            data = rbytes(path)
            if not all_form_version_44(data, allow_zero=True): why = "UNSUPPORTED_FORM_VERSION"
            elif _has_interior_cell(data) and not esl_ok: why = "ESL_CELL_LOAD_BUG_UNPROTECTED"
            else:
                ok, reason = try_or(lambda p=path: eligibility(scan_formids(p)), (False, "SCAN_FAILED"), _E_OV)
                if not ok: why = reason
        if why: ap_d(skp, 'plugin mod status reason', plug, mod, "SKIPPED", why)
        else:
            bak, osha, nsha = _flip(path, _ESL, 1)
            items.append((path.parent, plug, _rec(1, "esl_flag", plug, mod, nsha, bak=bak, osha=osha)))
            flg.append(plug)
    return flg, skp, (_commit(ctx, 1, "esl_flag", items) if items else None)
def _active_vis(ctx):
    mods = ordered_mods(ctx.profile_dir)
    return active_plugins_list(ctx.profile_dir), plugin_paths(ctx.mo2, ctx.game, mods), mods
def _esps(active, vis):
    for i, n in enumerate(active):
        if (v := vis.get(cf(n))) and (prov := v.get("provider")) and extcf(p := v["path"]) == ".esp": yield i, n, prov, p
def _esp_cands(active, vis): return [mk('plugin mod', n, prov) for _, n, prov, _ in _esps(active, vis)]
def _count_light(active, vis):
    return sum(1 for n in active if (v := vis.get(cf(n))) and (extcf(v["path"]) == ".esl" or (read_tes4(rbytes(v["path"]), fsz(v["path"]))["flags"] & _ESL)))
def _has_bsa(md, plug):
    st = Path(plug).stem.casefold()
    return isd(md) and any(extcf(p) == ".bsa" and (ncf(p) == st + ".bsa" or ncf(p).startswith(st + " - ")) for p in md.iterdir() if isf(p))
def _rewrite_txt(ctx, fn, fn_lines):
    if isf(p := pf(ctx, fn)): write_profile_text(p, jn(fn_lines(profile_text(p).splitlines())) + "\n")
def _post_loot(ctx, layer, loot_fn, fallback=None, extra=None):
    try:
        if loot_fn: loot_fn(ctx)
        elif fallback: fallback()
        if probs := load_order_problems(ctx.profile_dir, _active_vis(ctx)[1]): raise ValueError("; ".join(probs[:5]))
        return None, (extra() if extra else None)
    except Exception as exc:
        restore_relief(ctx, layer=layer)
        return str(exc), None
def _sync_merge_txts(ctx, merged, disabled, anchor):
    dis = cfs(disabled)
    mk_cf = cf(merged)
    for fn, star in (("plugins.txt", True), ("loadorder.txt", False)):
        def _upd(lines, star=star):
            out = []
            placed = False
            for ln in lines:
                nm = ln.strip().lstrip("*")
                if (k := cf(nm)) == mk_cf: continue
                out.append(nm if (star and k in dis) else ln)
                if anchor and k == cf(anchor) and not placed:
                    out.append(("*" if star else "") + merged)
                    placed = True
            return out if placed else [*out, ("*" if star else "") + merged]
        _rewrite_txt(ctx, fn, _upd)
    _rewrite_txt(ctx, "modlist.txt", lambda ml: ml if any(cf(l[1:]) == cf(_MERGE_MOD) for l in ml if l[:1] in "+-") else [f"+{_MERGE_MOD}", *ml])
def _build_merged_esl(win_items, out_path):
    import modops_conflict_patch as cp
    from modops_decision_engine import tes4_bytes
    masters = []
    seen_m = set()
    winners = {}
    for name, path in win_items:
        meta = read_tes4(data := rbytes(path), len(data))
        pm = meta["masters"]
        for m in pm:
            if cf(m) not in seen_m:
                seen_m.add(cf(m))
                masters.append(m)
        for pos, kind, flags, fid, end, _d in iter_records(data, len(data), meta["start"]):
            if (idx := fid >> 24) >= len(pm): return None, "NEW_RECORD_FOUND"
            if (rt := kind.decode("ascii", "replace")) not in cp.LAYOUT: return None, f"UNSUPPORTED_TYPE:{rt}"
            subs = []
            for tag, pl in iter_subrecords(_body(data, pos, end, flags)):
                if tag == b"VMAD": return None, "VMAD_UNSUPPORTED"
                try: subs.append((tag, cp.decode_sub(rt, tag.decode("ascii", "replace"), pl, pm, name)))
                except cp.Skip as exc: return None, exc.reason
            winners[(cf(pm[idx]), fid & 0xFFFFFF, kind)] = (flags & ~COMPRESSED, subs)
    if lgt(masters, MAX_MERGED_MASTERS): return None, "TOO_MANY_MASTERS"
    mi = {cf(m): i for i, m in enumerate(masters)}
    by_k = {}
    for (om, oid, kind), (fl, subs) in winners.items():
        body = b"".join(t + _PK("<H", len(pl)) + pl for t, pts in subs for pl in (cp.encode_parts(pts, lambda k: (mi[k[0]] << 24) | k[1]),))
        push(by_k, kind, _PK("<4sIIIIHH", kind, len(body), fl, (mi[om] << 24) | oid, 0, 44, 0) + body)
    rcnt = sum(map(len, by_k.values()))
    rm = [m.encode("cp1252", "replace") + b"\0" for m in masters]
    arb_d(out_path, blob := tes4_bytes(rm, rcnt, b"ModOps Light Patch Merge\0", grup_count=len(by_k)) + b"".join(pack_grup(k, b"".join(r)) for k, r in sitems(by_k)))
    return mk('masters records sha256', masters, rcnt, sha256_bytes(blob)), None
def apply_layer3(ctx, *, force=False, reference_index=None, loot_fn=None, allow_save_loss=False):
    from modops_stability import scan_formids
    active, vis, _ = _active_vis(ctx)
    lcnt = _count_light(active, vis)
    ret = lambda st, mg=(), cr=(), **kw: {**mk('status active_light merged created', st, lcnt, list(mg), list(cr)), **kw}
    if lcnt <= LIGHT_MERGE_TRIGGER and not force: return ret("DORMANT")
    deps = all_dependents(ctx)
    ridx = _ridx(ctx, _esp_cands(active, vis), reference_index)
    hits = gmap(ridx, "hits")
    saves = ridx.get("saves")
    elig = {}
    for i, n, prov, p in _esps(active, vis):
        if cf(prov) in _SKIP_P: continue
        fl = (info := scan_formids(p, strict=False))["flags"]
        if fl & (_ESM | 0x80) or not (fl & _ESL) or info["new_records"] or not info["all_records"] or info.get("malformed_master_index"): continue
        if _has_bsa(p.parent, n) or hits.get(cf(n)) or _sb(ctx, n, allow_save_loss, saves): continue
        if not partition_dependents(gt(deps, cf(n)))[0]: elig[i] = (n, p, cfs(info["masters"]))
    wins = []
    cur = []
    cur_m = set()
    for i in range(len(active) + 1):
        if i in elig and lle(cur_m | elig[i][2], MAX_MERGED_MASTERS):
            cur.append(elig[i][:2])
            cur_m |= elig[i][2]
        else:
            if lge(cur, MIN_MERGE_WINDOW): wins.append(cur)
            cur, cur_m = ([elig[i][:2]], set(elig[i][2])) if i in elig else ([], set())
    if not wins: return ret("NO_ELIGIBLE_WINDOW")
    psnap, out_dir, cr, mg, items = _snap_txts(ctx), mp(ctx, _MERGE_MOD), [], [], []
    mkdirs(out_dir)
    for wi, win in enumerate(wins, 1):
        built, err = _build_merged_esl(win, out_dir / (mn := f"ModOps - Light Patch Merge {wi}.esp"))
        if err or not built: continue
        _sync_merge_txts(ctx, mn, names := plk(win, 0), names[-1])
        cr.append(art := f"{_MERGE_MOD}/{mn}")
        mg.extend(names)
        items.append((out_dir, mn, _rec(3, "l3_merge", mn, _MERGE_MOD, built["sha256"], cr=[art], inv=_CP_INV)))
    if not items: return ret("NO_ELIGIBLE_WINDOW")
    tid = _commit(ctx, 3, "l3_merge", items, inv=_CP_INV, cr=cr, psnap=psnap)
    err, _ = _post_loot(ctx, 3, loot_fn)
    return ret("ROLLED_BACK", reason=err) if err else ret("MERGED", mg, cr, tx_id=tid)
def _esmify_check(path, masters, mdir):
    meta = read_tes4(data := rbytes(path), len(data))
    trefs = 0
    own_idx = len(masters)
    need_seq = False
    for pos, kind, flags, fid, end, _d in iter_records(data, len(data), meta["start"]):
        if u16(data, pos + 20) != 44: return 0, "UNSUPPORTED_FORM_VERSION"
        ov = (fid >> 24) < own_idx
        if ov and kind in _OV_KINDS: return 0, f"MASTER_OVERRIDE_{kind.decode('ascii', 'replace')}"
        if kind == b"ACHR" and not ov and not (flags & _PERSIST): return 0, "NEW_NON_PERSISTENT_ACHR"
        if (ov and kind == b"CELL") or kind == b"QUST":
            body = _body(data, pos, end, flags)
            if kind == b"CELL" and not _sub_bit0(body, b"DATA"): return 0, "EXTERIOR_WRLD_CELL_OVERRIDE"
            if kind == b"QUST" and _sub_bit0(body, b"DNAM"): need_seq = True
        if kind in _REF_KINDS and not (flags & _PERSIST): trefs += 1
    return (0, "MISSING_SEQ_FOR_START_ENABLED_QUEST") if need_seq and nisf(Path(mdir, "Seq", f"{Path(path).stem}.seq")) else (trefs, None)
def _hoist_esms(ctx, hoisted):
    hset = cfs(hoisted)
    def _ord(lines):
        esms = []
        mv = []
        rest = []
        for ln in lines:
            nm = ln.strip().lstrip("*")
            (mv if cf(nm) in hset else esms if not rest and cf_end(nm, ".esm") else rest).append(ln)
        return [*esms, *mv, *rest]
    for fn in ("plugins.txt", "loadorder.txt"): _rewrite_txt(ctx, fn, _ord)
def apply_layer4(ctx, *, force=False, spec_count=None, reference_index=None, loot_fn=None, allow_save_loss=False):
    active, vis, _ = _active_vis(ctx)
    meas = lambda: g0(count_refs(ctx.mo2, ctx.profile_dir, gm(ctx, "Data") if ga(ctx, "game") else None), "spec_count")
    before = meas() if spec_count is None else int(spec_count)
    ret = lambda st, esm=(), skp=(), **kw: {**mk('status spec_count esmified skipped', st, before, list(esm), list(skp)), **kw}
    if before < ESMIFY_TRIGGER and not force: return ret("DORMANT")
    ridx = _ridx(ctx, _esp_cands(active, vis), reference_index)
    l1_h = gmap(ridx, "l1_hits")
    saves = ridx.get("saves")
    mc = {}
    chosen = []
    skp = []
    for _, n, prov, p in _esps(active, vis):
        meta = read_tes4(rbytes(p), fsz(p))
        if meta["flags"] & _ESM: continue
        why = ("ESMIFY_DENYLIST" if any_in(ESMIFY_DENYLIST, cf(n)) or partition_dependents([n])[1]
               else _sb(ctx, n, allow_save_loss, saves) or l1_h.get(cf(n)))
        if not why and any(not (cf_end(m, ".esm") or ((mv := vis.get(cf(m))) and is_master_plugin(m, mv["path"], mc))) for m in meta["masters"]):
            why = "NON_ESM_MASTERS"
        if not why:
            trefs, unsafe = _esmify_check(p, meta["masters"], p.parent)
            why = unsafe or ("BELOW_REF_THRESHOLD" if trefs < ESMIFY_MIN_REFS else None)
        if why: ap_d(skp, 'plugin mod reason', n, prov, why)
        else: chosen.append((n, prov, p, trefs))
    if not chosen: return ret("NO_CANDIDATES", skp=skp)
    psnap = _snap_txts(ctx)
    items = []
    esm = []
    for n, prov, p, trefs in sk(chosen, lambda x: -x[3]):
        bak, osha, nsha = _flip(p, _ESM, 4)
        items.append((p.parent, n, _rec(4, "l4_esmify", n, prov, nsha, bak=bak, osha=osha, inv=_CP_INV, temp_refs_freed=trefs)))
        esm.append(n)
    tid = _commit(ctx, 4, "l4_esmify", items, inv=_CP_INV, psnap=psnap)
    def chk():
        after = meas()
        ban(spec_count is None and after >= before, "REF_COUNT_NOT_REDUCED")
        return after
    err, after = _post_loot(ctx, 4, loot_fn, lambda: _hoist_esms(ctx, esm), chk)
    return ret("ROLLED_BACK", skp=skp, reason=f"ESMIFY_ROLLBACK_POST_LOOT: {err}") if err else ret("ESMIFIED", esm, skp, tx_id=tid, after_spec_count=after)
def _tes4_hash(name, ext=""):
    b = name.lower().encode("ascii", "replace")
    h1 = (b[-1] if b else 0) | ((b[-2] if lgt(b, 2) else 0) << 8) | (len(b) << 16) | ((b[0] if b else 0) << 24)
    h2 = 0
    for c in (*b[1:-2], *ext.lower().encode("ascii", "replace")): h2 = ((h2 * 0x1003F) + c) & 0xFFFFFFFF
    return (h2 << 32) | (h1 | g0(_BSA_EXT_FLAGS, ext.lower()))
def write_bsa_v105(out_path, files):
    by_d = {}
    for rel, data in sk(files, lambda x: slcf(x[0])):
        f, _, fn = slcf(rel).replace("/", "\\").rpartition("\\")
        push(by_d, f, (fn, data))
    folders = sorted(by_d)
    z1252 = lambda s: s.encode("cp1252", "replace") + b"\0"
    f_b = lmap(z1252, folders)
    fn_tbl = b"".join(z1252(fn) for f in folders for fn, _ in by_d[f])
    fn_n = len(fn_tbl)
    cur_blk = 36 + 24 * len(folders)
    cur_dat = cur_blk + sum(1 + len(fb) + 16 * vl(by_d, f) for f, fb in zip(folders, f_b)) + fn_n
    frecs = bytearray()
    fblks = bytearray()
    blobs = bytearray()
    for f, fb in zip(folders, f_b):
        frecs += _PK("<QIIQ", _tes4_hash(f), len(its := by_d[f]), 0, cur_blk + fn_n)
        fblks += _PK("<B", len(fb)) + fb
        for fn, blob in its:
            st, _, ex = fn.rpartition(".")
            fblks += _PK("<QII", _tes4_hash(st if ex else fn, "." + ex if ex else ""), len(blob), cur_dat)
            blobs += blob
            cur_dat += len(blob)
        cur_blk += 1 + len(fb) + 16 * len(its)
    hdr = _PK("<4s8I", b"BSA\0", 105, 36, 3, len(folders), sum(map(len, by_d.values())), sum(map(len, f_b)), fn_n, 0)
    arb_d(out_path, out := bytes(hdr + frecs + fblks + fn_tbl + blobs))
    return out
def pack_loose_asset_packs(ctx, *, force=False, max_pack_bytes=None):
    from modops_decision_engine import tes4_bytes
    active, vis, mods = _active_vis(ctx)
    seen = {}
    conf = set()
    total = 0
    for m in mods:
        if cf(m) in _SKIP_P or nisd(mdir := mp(ctx, m)): continue
        for p in grglob(mdir):
            if nisf(p) or p.is_symlink(): continue
            total += 1
            if (rel := slcf(relp(p, mdir))) in seen: conf.add(rel)
            seen[rel] = p
    ret = lambda st, pk=(), **kw: {**mk('status loose_files packs', st, total, list(pk)), **kw}
    if total <= PACK_LOOSE_TRIGGER and not force: return ret("DORMANT")
    elig = [(r, p, fsz(p)) for r, p in sitems(seen) if r not in conf and extcf(p) in PACK_EXTS and extcf(p) not in PACK_EXCLUDED_EXTS and nsw(r, PACK_EXCLUDED_PREFIXES)]
    if not elig: return ret("NO_ELIGIBLE_ASSETS")
    cap_b = int(max_pack_bytes or PACK_MAX_BSA_BYTES)
    bins = []
    cur = []
    cur_b = 0
    for r, p, sz in elig:
        if sz > cap_b: continue
        if cur and cur_b + sz > cap_b:
            bins.append(cur)
            cur = []
            cur_b = 0
        cur.append((r, p))
        cur_b += sz
    if cur: bins.append(cur)
    al = _count_light(active, vis)
    n = len(bins)
    ab = sum(1 for m in mods if isd(md := mp(ctx, m)) for q in md.iterdir() if isf(q) and extcf(q) == ".bsa")
    if al + n > LIGHT_HARD or ab + n > BSA_CAP or len(active) + ab + 2 * n > STDIO_CAP: return ret("BLOCKED", reason="PACK_SLOT_BUDGET_EXCEEDED")
    psnap = _snap_txts(ctx)
    out_dir = mp(ctx, _PACK_MOD)
    packs = []
    cr = []
    items = []
    mkdirs(out_dir)
    for i, b_its in enumerate(bins, 1):
        en = f"ModOps - Asset Pack {i}.esl"
        bn = f"ModOps - Asset Pack {i}.bsa"
        bsa_b = write_bsa_v105(out_dir / bn, [(r, rbytes(p)) for r, p in b_its])
        ban(lne(bsa_inventory(out_dir / bn), len(b_its)), "PACK_VERIFY_COUNT_MISMATCH")
        arb_d(out_dir / en, esl_b := tes4_bytes([], 0, b"ModOps Asset Pack\0"))
        cr.append(art := f"{_PACK_MOD}/{en}")
        ap_d(packs, 'esl bsa files bsa_sha256', en, bn, len(b_its), sha256_bytes(bsa_b))
        items.append((out_dir, en, _rec(3, "asset_pack", en, _PACK_MOD, sha256_bytes(esl_b), cr=[art])))
    return ret("PACKED", packs, tx_id=_commit(ctx, 3, "asset_pack", items, cr=cr, psnap=psnap))
