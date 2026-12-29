from modops_decision_engine import read_record
from modops_shared import use_shared
use_shared(globals(), 'leveled_c')
from modops_vfs_engine import (
    PluginError, _READ_Z, _folded, _pk, _plugin, _u32, _up,
    iter_records, iter_subrecords, pack_record, pack_subrecord, read_tes4, resolve_formid,
)
TYPES = _QT1
_HEAD = _QT0
KNOWN = {*_HEAD, b"LLCT", b"LVLO", b"COED", b"MODL", b"MODT", b"MODC"}
def read_lists(path):
    lists = {}
    errors = []
    with _plugin(path := Path(path)) as (f, size, tes4):
        masters = tes4["masters"]
        def res(fid): return resolve_formid(fid, masters, path.name)
        for pos, kind, flags, form_id, end, _d in iter_records(f, size, tes4["start"], top=TYPES):
            if kind not in TYPES: continue
            try:
                hdr, body = read_record(f, pos, end, flags)
                rec = mk('type flags header formid subs entries lvlg problems', kind, flags, hdr, form_id, [], [], None, [])
                pending = None
                for tag, payload in iter_subrecords(body):
                    if tag == b"LVLO":
                        ban(lne(payload, 12), 'LVLO is not 12 bytes', PluginError)
                        lvl, p1, ref, cnt, p2, p3 = _up("<HHIHBB", payload)
                        vapp(rec, "entries", pending := [res(ref), lvl, cnt, None, (p1, p2, p3)])
                    elif tag == b"COED":
                        ban(pending is None or lne(payload, 12), 'stray or malformed COED', PluginError)
                        owner, rest = _up("<I8s", payload)
                        pending[3] = (res(owner) if owner else (None, 0), rest)
                        pending = None
                        vapp(rec, "problems", "COED is not remapped")
                    else:
                        if tag not in KNOWN: vapp(rec, "problems", f"unsupported subrecord {dec_l(tag)}")
                        if tag == b"LVLG": rec["lvlg"] = res(gf) if (gf := _u32(payload)) else (None, 0)
                        if tag != b"LLCT": vapp(rec, "subs", (tag, payload))
                        pending = None
                lists[res(form_id)] = rec
            except _READ_Z as exc: errors.append('{} {} {:08X}: {}'.format(path.name, kind.decode(), form_id, _err(exc)))
    return {"masters": masters, "lists": lists, "errors": errors}
def _entry_key(entry): return tuple(entry[:3])
def add_entries(entries, extra, key=_entry_key):
    have = Counter(map(key, entries))
    seen = Counter()
    before = len(entries)
    for entry in extra:
        seen[k := key(entry)] += 1
        if vgt(seen, k, have[k]): entries.append(entry)
    return len(entries) - before
def analyse(order, visible, *, exclude=(OUTPUT_NAME,), reader=read_lists, split_over_255=False, remap_coed=False):
    skip = _folded(map(str, exclude))
    versions = {}
    errors = []
    masters_of = {}
    todo = []
    seen = set()
    for pos, name in enumerate(order):
        key = cf(name)
        if key in skip or key in seen or key.startswith("modops - ") or (item := visible.get(key)) is None: continue
        seen.add(key)
        ap(todo, pos, name, key, item)
    def _read_one(row):
        pos, name, key, item = row
        try: return pos, name, key, item, reader(item["path"]), None
        except _E_OV as exc: return pos, name, key, item, None, f"{name}: {_err(exc)}"
    for pos, name, key, item, data, err in (pmap(_read_one, todo, threshold=8) if reader is read_lists else lmap(_read_one, todo)):
        if err is not None:
            errors.append(err)
            continue
        errors.extend(data["errors"])
        masters_of[key] = _folded(data["masters"])
        for rk, rec in vit(data, "lists"): push(versions, rk, (pos, item["name"], rec))
    plan = []
    skipped = []
    def _probs(rec): return [p for p in rec["problems"] if not (remap_coed and p == "COED is not remapped")]
    for rk, rows in versions.items():
        definer = nx((r for r in rows if cfeq(r[1], rk[0])))
        overriders = [r for r in rows if r is not definer and not sub2(r, 2, "flags") & DELETED]
        winner = rows[-1]
        if definer is None or llt(overriders, 2) or winner is definer or sub2(winner, 2, "flags") & DELETED: continue
        base = smap(_entry_key, sub2(definer, 2, "entries"))
        base_refs = plks(sub2(definer, 2, "entries"), 0)
        merged = list(sub2(winner, 2, "entries"))
        added_by = {}
        for at, (_p, name, rec) in enumerate(overriders):
            if name == winner[1] or any(cfin(name, gt(masters_of, cfk(l, 1))) for l in overriders[at + 1:]): continue
            if n := add_entries(merged, [e for e in rec["entries"] if _entry_key(e) not in base and vnin(e, 0, base_refs)]):
                inc(added_by, name, n)
        if not added_by: continue
        merged.sort(key=ig(1))
        row = mk('key type winner overriders added added_by entries record',
            rk, sub2(winner, 2, "type").decode(), winner[1], plk(overriders, 1), sum(added_by.values()), added_by, merged, winner[2],
        )
        bad = _probs(winner[2]) or nx((pr for r in overriders if (pr := _probs(r[2]))))
        if bad or (not split_over_255 and lgt(merged, MAX_ENTRIES)):
            ap_d(skipped, "record winner added reason", '{} {}:{:06X}'.format(row['type'], rk[0], rk[1]), winner[1], row["added"],
                 bad[0] if bad else 'merged list has {} entries (limit {})'.format(len(merged), MAX_ENTRIES))
        else: plan.append(row)
    return {"plan": plan, "skipped": skipped, "errors": errors}
def row_origins(row):
    lv = sub2(row, "record", "lvlg")
    return {o for o in (sub2(row, "key", 0), lv and lv[0], *(sub2(e, 0, 0) for e in row["entries"]), *(sub2(e[3], 0, 0) for e in row["entries"] if e[3])) if o}
def split_over_255(row, alloc_fid):
    if lle(entries := row["entries"], MAX_ENTRIES): return row, []
    rec = row["record"]
    k = -(-len((ranked := sorted(enumerate(entries), key=lambda p: (sub2(p, 1, 1), sub2(p[1], 0, 0) or "", sub2(p[1], 0, 1), p[0])))) // MAX_ENTRIES)
    lvlf = bytes([sub2(so, b'LVLF', 0) & 0x0F]) if (so := dict(rec["subs"])).get(b"LVLF") else b"\0"
    obnd = [(b"OBND", so[b"OBND"])] if b"OBND" in so else []
    stem = dec_l(so.get(b"EDID", b"ModOpsSplit").rstrip(b"\0"))
    rt = rec["type"]
    ch_out = []
    p_ent = []
    for ci in range(k):
        ch = [e for _, e in ranked[ci::k]]
        ck = (None, cf_ := alloc_fid())
        ch_out.append({**row, 'key': ck, 'added': 0, 'added_by': {}, 'entries': ch,
                'record': mk('type flags header formid subs entries lvlg problems', rt, 0, rt + _pk('<IIIIHH', 0, 0, cf_, 0, 44, 0), cf_,
                [(b'EDID', '{}_S{}\x00'.format(stem, ci).encode('latin-1', 'replace')), *obnd, (b'LVLD', b'\x00'), (b'LVLF', lvlf)], ch, None, []),
                'synthetic': True})
        p_ent.append([ck, min(e[1] for e in ch), 1, None, (0, 0, 0)])
    return {**row, "entries": p_ent, "record": {**rec, "subs": [(t, bytes([p[0] & 0x0F]) if t == b"LVLF" and p else p) for t, p in rec["subs"]]}}, ch_out
def row_record(row, fid, *, own_idx=0):
    def rf(k): return (own_idx << 24 | k[1] if k[1] else 0) if k[0] is None else fid(k)
    rec = row["record"]
    head = by_vin((subs := [(t, _pk("<I", rf(rec["lvlg"])) if t == b"LVLG" else p) for t, p in rec["subs"]]), 0, _HEAD)
    parts = [pack_subrecord(*s) for s in head] + [pack_subrecord(b"LLCT", bytes([vl(row, "entries")]))]
    for ref, lvl, cnt, coed, pad in row["entries"]:
        parts.append(pack_subrecord(b"LVLO", _pk("<HHIHBB", lvl, pad[0], rf(ref), cnt, pad[1], pad[2])))
        if coed: parts.append(pack_subrecord(b"COED", _pk("<I8s", rf(coed[0]), coed[1])))
    parts.extend(pack_subrecord(*s) for s in excl(subs, head))
    return (of := rf(row["key"])), pack_record(rec["header"], b"".join(parts), of)
def validate_light_header(path, expected_records, order, label, *, allow_new_records=False, max_new_records=1800):
    from modops_stability import eligibility, scan_formids
    with _plugin(path := Path(path)) as (_f, _sz, tes4): pass
    ban(bad := cf_excl(tes4["masters"], (present := _folded(map(str, order)))), f"{label} masters not in the load order: " + jc(bad))
    chk(tes4["flags"] & 0x200, f"{label} plugin is not ESL-flagged")
    ok, reason = eligibility({**(info := scan_formids(path)), "flags": 0})
    ban(not ok or (vgt(info, 'new_records', max_new_records) if allow_new_records else bool(info['new_records'])),
            f'{label} plugin is not light-eligible: ' + reason)
    return tes4, present
