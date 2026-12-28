"""Leveled-list merge: a Bashed Patch style "ModOps - Leveled List Merge.esp"."""
from collections import Counter
from pathlib import Path
from modops_decision_engine import read_record
from modops_shared import _err, pmap
from modops_vfs_engine import (
    PluginError, _READ_Z, _folded, _pk, _plugin, _u32, _up,
    iter_records, iter_subrecords, pack_record, pack_subrecord, read_tes4, resolve_formid,
)
from modops_shared import load_consts
load_consts(globals(), "leveled_c")
TYPES = _QT1
_HEAD = _QT0
KNOWN = {*_HEAD, b"LLCT", b"LVLO", b"COED", b"MODL", b"MODT", b"MODC"}
def read_lists(path):
    lists = {}
    errors = []
    with _plugin(path := Path(path)) as (f, size, tes4):
        masters = tes4["masters"]
        res = lambda fid: resolve_formid(fid, masters, path.name)
        for pos, kind, flags, form_id, end, _d in iter_records(f, size, tes4["start"], top=TYPES):
            if kind not in TYPES: continue
            try:
                hdr, body = read_record(f, pos, end, flags)
                rec = {"type": kind, "flags": flags, "header": hdr, "formid": form_id, "subs": [], "entries": [], "lvlg": None, "problems": []}
                pending = None
                for tag, payload in iter_subrecords(body):
                    if tag == b"LVLO":
                        if len(payload) != 12: raise PluginError("LVLO is not 12 bytes")
                        lvl, p1, ref, cnt, p2, p3 = _up("<HHIHBB", payload)
                        rec["entries"].append(pending := [res(ref), lvl, cnt, None, (p1, p2, p3)])
                    elif tag == b"COED":
                        if pending is None or len(payload) != 12: raise PluginError("stray or malformed COED")
                        owner, rest = _up("<I8s", payload)
                        pending[3], pending = (res(owner), rest), None
                        rec["problems"].append("COED is not remapped")
                    else:
                        if tag not in KNOWN: rec["problems"].append(f"unsupported subrecord {tag.decode('latin-1')}")
                        if tag == b"LVLG": rec["lvlg"] = res(_u32(payload))
                        if tag != b"LLCT": rec["subs"].append((tag, payload))
                        pending = None
                lists[res(form_id)] = rec
            except _READ_Z as exc: errors.append(f"{path.name} {kind.decode()} {form_id:08X}: {_err(exc)}")
    return {"masters": masters, "lists": lists, "errors": errors}
def _entry_key(entry): return tuple(entry[:3])
def add_entries(entries, extra, key=_entry_key):
    have = Counter(map(key, entries))
    seen = Counter()
    before = len(entries)
    for entry in extra:
        seen[k := key(entry)] += 1
        if seen[k] > have[k]: entries.append(entry)
    return len(entries) - before
def _brief(row): return {"record": f"{row['type']} {row['key'][0]}:{row['key'][1]:06X}", "winner": row["winner"], "added": row["added"]}
def analyse(order, visible, *, exclude=(OUTPUT_NAME,), reader=read_lists):
    skip, versions, errors, masters_of = _folded(map(str, exclude)), {}, [], {}
    todo = [
        (pos, name, key, item) for pos, name in enumerate(order)
        if (key := str(name).casefold()) not in skip
        and (item := visible.get(key)) is not None and not key.startswith("modops - ")
    ]
    def _read_one(row):
        pos, name, key, item = row
        try: return pos, name, key, item, reader(item["path"]), None
        except (OSError, ValueError) as exc: return pos, name, key, item, None, f"{name}: {_err(exc)}"
    loaded = pmap(_read_one, todo, threshold=8) if reader is read_lists else [_read_one(r) for r in todo]
    for pos, name, key, item, data, err in loaded:
        if err is not None:
            errors.append(err)
            continue
        errors.extend(data["errors"])
        masters_of[key] = _folded(data["masters"])
        for rk, rec in data["lists"].items(): versions.setdefault(rk, []).append((pos, item["name"], rec))
    plan = []
    skipped = []
    for rk, rows in versions.items():
        definer = next((r for r in rows if r[1].casefold() == rk[0]), None)
        overriders = [r for r in rows if r is not definer and not r[2]["flags"] & DELETED]
        winner = rows[-1]
        if definer is None or len(overriders) < 2 or winner is definer or winner[2]["flags"] & DELETED: continue
        base = {_entry_key(e) for e in definer[2]["entries"]}
        base_refs = {e[0] for e in definer[2]["entries"]}
        merged = list(winner[2]["entries"])
        added_by = {}
        for at, (_p, name, rec) in enumerate(overriders):
            if name == winner[1] or any(name.casefold() in masters_of.get(l[1].casefold(), ()) for l in overriders[at + 1:]): continue
            if n := add_entries(merged, [e for e in rec["entries"] if _entry_key(e) not in base and e[0] not in base_refs]):
                added_by[name] = added_by.get(name, 0) + n
        if not added_by: continue
        merged.sort(key=lambda e: e[1])
        row = {
            "key": rk, "type": winner[2]["type"].decode(), "winner": winner[1], "overriders": [r[1] for r in overriders],
            "added": sum(added_by.values()), "added_by": added_by, "entries": merged, "record": winner[2],
        }
        bad = winner[2]["problems"] or next((r[2]["problems"] for r in overriders if r[2]["problems"]), None)
        if bad or len(merged) > MAX_ENTRIES:
            skipped.append({**_brief(row), "reason": bad[0] if bad else f"merged list has {len(merged)} entries (limit {MAX_ENTRIES})"})
        else: plan.append(row)
    return {"plan": plan, "skipped": skipped, "errors": errors}
def row_origins(row):
    return {
        row["key"][0],
        *(e[0][0] for e in row["entries"] if e[0]),
        *(e[3][0][0] for e in row["entries"] if e[3] and e[3][0]),
        *((row["record"]["lvlg"][0],) if row["record"]["lvlg"] else ()),
    }
def row_record(row, fid):
    rec = row["record"]
    subs = [(t, _pk("<I", fid(rec["lvlg"])) if t == b"LVLG" else p) for t, p in rec["subs"]]
    head = [s for s in subs if s[0] in _HEAD]
    tail = [s for s in subs if s not in head]
    parts = [pack_subrecord(*s) for s in head] + [pack_subrecord(b"LLCT", bytes([len(row["entries"])]))]
    for ref, lvl, cnt, coed, pad in row["entries"]:
        parts.append(pack_subrecord(b"LVLO", _pk("<HHIHBB", lvl, pad[0], fid(ref), cnt, pad[1], pad[2])))
        if coed: parts.append(pack_subrecord(b"COED", _pk("<I8s", fid(coed[0]), coed[1])))
    parts.extend(pack_subrecord(*s) for s in tail)
    return (out_fid := fid(row["key"])), pack_record(rec["header"], b"".join(parts), out_fid)
def validate_light_header(path, expected_records, order, label):
    from modops_stability import eligibility, scan_formids
    with _plugin(path := Path(path)) as (_f, _sz, tes4): pass
    present = _folded(map(str, order))
    if bad := [m for m in tes4["masters"] if m.casefold() not in present]:
        raise ValueError(f"{label} masters not in the load order: " + ", ".join(bad))
    if not tes4["flags"] & 0x200: raise ValueError(f"{label} plugin is not ESL-flagged")
    info = scan_formids(path)
    ok, reason = eligibility({**info, "flags": 0})
    if not ok or info["new_records"]: raise ValueError(f"{label} plugin is not light-eligible: " + reason)
    return tes4, present
