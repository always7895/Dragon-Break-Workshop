from collections import Counter
from pathlib import Path
from modops_decision_engine import read_record
from modops_shared import (
    _E_OV, _err, ap, cf, cfeq, cfin, cfnin, g0, gt, ig, jc, lgt, llt, lne, load_consts, mk, nx, pmap, push, sub2,
    vapp, vgt, vit, vl, vnin,
)
from modops_vfs_engine import (
    PluginError, _READ_Z, _folded, _pk, _plugin, _u32, _up,
    iter_records, iter_subrecords, pack_record, pack_subrecord, read_tes4, resolve_formid,
)
load_consts(globals(), "leveled_c")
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
                        if lne(payload, 12): raise PluginError("LVLO is not 12 bytes")
                        lvl, p1, ref, cnt, p2, p3 = _up("<HHIHBB", payload)
                        vapp(rec, "entries", pending := [res(ref), lvl, cnt, None, (p1, p2, p3)])
                    elif tag == b"COED":
                        if pending is None or lne(payload, 12): raise PluginError("stray or malformed COED")
                        owner, rest = _up("<I8s", payload)
                        pending[3], pending = (res(owner), rest), None
                        vapp(rec, "problems", "COED is not remapped")
                    else:
                        if tag not in KNOWN: vapp(rec, "problems", f"unsupported subrecord {tag.decode('latin-1')}")
                        if tag == b"LVLG": rec["lvlg"] = res(_u32(payload))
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
def _brief(row): return {"record": '{} {}:{:06X}'.format(row['type'], sub2(row, 'key', 0), sub2(row, 'key', 1)), "winner": row["winner"], "added": row["added"]}
def analyse(order, visible, *, exclude=(OUTPUT_NAME,), reader=read_lists):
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
    for pos, name, key, item, data, err in (pmap(_read_one, todo, threshold=8) if reader is read_lists else [_read_one(r) for r in todo]):
        if err is not None:
            errors.append(err)
            continue
        errors.extend(data["errors"])
        masters_of[key] = _folded(data["masters"])
        for rk, rec in vit(data, "lists"): push(versions, rk, (pos, item["name"], rec))
    plan = []
    skipped = []
    for rk, rows in versions.items():
        definer = nx((r for r in rows if cfeq(r[1], rk[0])))
        overriders = [r for r in rows if r is not definer and not sub2(r, 2, "flags") & DELETED]
        winner = rows[-1]
        if definer is None or llt(overriders, 2) or winner is definer or sub2(winner, 2, "flags") & DELETED: continue
        base = {_entry_key(e) for e in sub2(definer, 2, "entries")}
        base_refs = {e[0] for e in sub2(definer, 2, "entries")}
        merged = list(sub2(winner, 2, "entries"))
        added_by = {}
        for at, (_p, name, rec) in enumerate(overriders):
            if name == winner[1] or any(cfin(name, gt(masters_of, l[1].casefold())) for l in overriders[at + 1:]): continue
            if n := add_entries(merged, [e for e in rec["entries"] if _entry_key(e) not in base and vnin(e, 0, base_refs)]):
                added_by[name] = g0(added_by, name) + n
        if not added_by: continue
        merged.sort(key=ig(1))
        row = mk('key type winner overriders added added_by entries record',
            rk, sub2(winner, 2, "type").decode(), winner[1], [r[1] for r in overriders], sum(added_by.values()), added_by, merged, winner[2],
        )
        bad = sub2(winner, 2, "problems") or nx((sub2(r, 2, "problems") for r in overriders if sub2(r, 2, "problems")))
        if bad or lgt(merged, MAX_ENTRIES):
            skipped.append({**_brief(row), "reason": bad[0] if bad else 'merged list has {} entries (limit {})'.format(len(merged), MAX_ENTRIES)})
        else: plan.append(row)
    return {"plan": plan, "skipped": skipped, "errors": errors}
def row_origins(row):
    return {
        sub2(row, "key", 0),
        *(sub2(e, 0, 0) for e in row["entries"] if e[0]),
        *(sub2(e[3], 0, 0) for e in row["entries"] if e[3] and sub2(e, 3, 0)),
        *((sub2(row["record"], "lvlg", 0),) if sub2(row, "record", "lvlg") else ()),
    }
def row_record(row, fid):
    rec = row["record"]
    subs = [(t, _pk("<I", fid(rec["lvlg"])) if t == b"LVLG" else p) for t, p in rec["subs"]]
    head = [s for s in subs if s[0] in _HEAD]
    tail = [s for s in subs if s not in head]
    parts = [pack_subrecord(*s) for s in head] + [pack_subrecord(b"LLCT", bytes([vl(row, "entries")]))]
    for ref, lvl, cnt, coed, pad in row["entries"]:
        parts.append(pack_subrecord(b"LVLO", _pk("<HHIHBB", lvl, pad[0], fid(ref), cnt, pad[1], pad[2])))
        if coed: parts.append(pack_subrecord(b"COED", _pk("<I8s", fid(coed[0]), coed[1])))
    parts.extend(pack_subrecord(*s) for s in tail)
    return (out_fid := fid(row["key"])), pack_record(rec["header"], b"".join(parts), out_fid)
def validate_light_header(path, expected_records, order, label):
    from modops_stability import eligibility, scan_formids
    with _plugin(path := Path(path)) as (_f, _sz, tes4): pass
    present = _folded(map(str, order))
    if bad := [m for m in tes4["masters"] if cfnin(m, present)]:
        raise ValueError(f"{label} masters not in the load order: " + jc(bad))
    if not tes4["flags"] & 0x200: raise ValueError(f"{label} plugin is not ESL-flagged")
    info = scan_formids(path)
    ok, reason = eligibility({**info, "flags": 0})
    if not ok or info["new_records"]: raise ValueError(f"{label} plugin is not light-eligible: " + reason)
    return tes4, present
