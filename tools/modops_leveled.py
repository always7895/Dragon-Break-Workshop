"""Leveled-list merge: a Bashed Patch style "ModOps - Leveled List Merge.esp"."""
import hashlib, json, struct, zlib
from pathlib import Path
from modops_conflicts import (COMPRESSED, PluginError, decompress_record, iter_records, iter_subrecords,
                              pack_grup, pack_record, pack_subrecord, read_tes4, resolve_formid, stat_sha256)
from modops_shared import hash_file
TYPES = (b"LVLI", b"LVLN", b"LVSP")
MOD_NAME, OUTPUT_NAME, RECEIPT_NAME, RECEIPT_SCHEMA = "ModOps - Leveled List Merge", "ModOps - Leveled List Merge.esp", ".modops-generate.json", "modops.leveled-merge-receipt.v1"
VERSION, MAX_ENTRIES, MAX_MASTERS, DELETED = 2, 255, 254, 0x20
KNOWN = {b"EDID", b"OBND", b"LVLD", b"LVLF", b"LVLG", b"LLCT", b"LVLO", b"COED", b"MODL", b"MODT", b"MODC"}
def _resolve(form_id, masters, own): return resolve_formid(form_id, masters, own)
def _sub(tag, payload): return pack_subrecord(tag, payload)
def _plugin_sha(path): return stat_sha256(path)
def read_lists(path):
    path = Path(path)
    lists, errors = {}, []
    with path.open("rb") as f:
        size = path.stat().st_size
        tes4 = read_tes4(f, size)
        masters = tes4["masters"]
        for pos, kind, flags, form_id, end, _dial in iter_records(f, size, tes4["start"], top=TYPES):
            if kind not in TYPES: continue
            try:
                key = resolve_formid(form_id, masters, path.name)
                f.seek(pos)
                hdr, body = f.read(24), f.read(end - pos - 24)
                if flags & COMPRESSED: body = decompress_record(body)
                rec, pending = {"type": kind, "flags": flags, "header": hdr, "formid": form_id, "subs": [], "entries": [], "lvlg": None, "problems": []}, None
                for tag, payload in iter_subrecords(body):
                    if tag == b"LVLO":
                        if len(payload) != 12: raise PluginError("LVLO is not 12 bytes")
                        lvl, p1, ref, cnt, p2, p3 = struct.unpack("<HHIHBB", payload)
                        rec["entries"].append(pending := [resolve_formid(ref, masters, path.name), lvl, cnt, None, (p1, p2, p3)])
                    elif tag == b"COED":
                        if pending is None or len(payload) != 12: raise PluginError("stray or malformed COED")
                        owner, rest = struct.unpack("<I8s", payload)
                        pending[3], pending = (resolve_formid(owner, masters, path.name), rest), None
                        rec["problems"].append("COED is not remapped")
                    else:
                        if tag not in KNOWN: rec["problems"].append(f"unsupported subrecord {tag.decode('latin-1')}")
                        if tag == b"LVLG": rec["lvlg"] = resolve_formid(struct.unpack("<I", payload)[0], masters, path.name)
                        if tag != b"LLCT": rec["subs"].append((tag, payload))
                        pending = None
                lists[key] = rec
            except (PluginError, zlib.error, struct.error, OSError) as exc: errors.append(f"{path.name} {kind.decode()} {form_id:08X}: {type(exc).__name__}: {exc}")
    return {"masters": masters, "lists": lists, "errors": errors}
def _entry_key(entry): return (entry[0], entry[1], entry[2])
def _brief(row): return {"record": f"{row['type']} {row['key'][0]}:{row['key'][1]:06X}", "winner": row["winner"], "added": row["added"]}
def analyse(order, visible, *, exclude=(OUTPUT_NAME,), reader=read_lists):
    skip, versions, errors, masters_of = {str(x).casefold() for x in exclude}, {}, [], {}
    for pos, name in enumerate(order):
        if (key := str(name).casefold()) in skip or (item := visible.get(key)) is None or key.startswith("modops - "): continue
        try: data = reader(item["path"])
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        errors.extend(data["errors"])
        masters_of[key] = {m.casefold() for m in data["masters"]}
        for rec_key, rec in data["lists"].items(): versions.setdefault(rec_key, []).append((pos, item["name"], rec))
    plan, skipped, seen = [], [], 0
    for rec_key, rows in versions.items():
        seen += 1
        definer = next((r for r in rows if r[1].casefold() == rec_key[0]), None)
        overriders = [r for r in rows if r is not definer and not r[2]["flags"] & DELETED]
        winner = rows[-1]
        if definer is None or len(overriders) < 2 or winner is definer or winner[2]["flags"] & DELETED: continue
        base, base_refs = {_entry_key(e) for e in definer[2]["entries"]}, {e[0] for e in definer[2]["entries"]}
        have, merged, added_by = {_entry_key(e) for e in winner[2]["entries"]}, list(winner[2]["entries"]), {}
        for at, (_p, name, rec) in enumerate(overriders):
            if name == winner[1] or any(name.casefold() in masters_of.get(l[1].casefold(), ()) for l in overriders[at + 1:]): continue
            for entry in rec["entries"]:
                if (k := _entry_key(entry)) in base or k in have or entry[0] in base_refs: continue
                have.add(k)
                merged.append(entry)
                added_by[name] = added_by.get(name, 0) + 1
        if not added_by: continue
        merged.sort(key=lambda e: e[1])
        row = {"key": rec_key, "type": winner[2]["type"].decode(), "winner": winner[1], "overriders": [r[1] for r in overriders], "added": sum(added_by.values()), "added_by": added_by, "entries": merged, "record": winner[2]}
        bad = winner[2]["problems"] or next((r[2]["problems"] for r in overriders if r[2]["problems"]), None)
        if bad or len(merged) > MAX_ENTRIES: skipped.append({**_brief(row), "reason": bad[0] if bad else f"merged list has {len(merged)} entries (limit {MAX_ENTRIES})"})
        else: plan.append(row)
    return {"plan": plan, "skipped": skipped, "records_seen": seen, "errors": errors}
def row_origins(row):
    keys = {row["key"][0]}
    for entry in row["entries"]:
        if entry[0]: keys.add(entry[0][0])
        if entry[3] and entry[3][0]: keys.add(entry[3][0][0])
    if row["record"]["lvlg"]: keys.add(row["record"]["lvlg"][0])
    return keys
def row_record(row, fid):
    rec = row["record"]
    subs = [(t, struct.pack("<I", fid(rec["lvlg"])) if t == b"LVLG" else p) for t, p in rec["subs"]]
    head = [s for s in subs if s[0] in (b"EDID", b"OBND", b"LVLD", b"LVLF", b"LVLG")]
    tail = [s for s in subs if s not in head]
    body = b"".join(pack_subrecord(*s) for s in head) + pack_subrecord(b"LLCT", bytes([len(row["entries"])]))
    for ref, lvl, cnt, coed, pad in row["entries"]:
        body += pack_subrecord(b"LVLO", struct.pack("<HHIHBB", lvl, pad[0], fid(ref), cnt, pad[1], pad[2]))
        if coed: body += pack_subrecord(b"COED", struct.pack("<I8s", fid(coed[0]), coed[1]))
    body += b"".join(pack_subrecord(*s) for s in tail)
    return (out_fid := fid(row["key"])), pack_record(rec["header"], body, out_fid)
def build_plugin(plan, order, visible):
    from modops_translate import _tes4_bytes
    pos = {str(n).casefold(): i for i, n in enumerate(order)}
    names, used, kept, dropped = {}, set(), [], []
    for row in sorted(plan, key=lambda r: (pos.get(r["key"][0], 0), r["key"][1])):
        keys = row_origins(row)
        unknown = [k for k in keys if k not in visible]
        if unknown or len(used | keys) > MAX_MASTERS:
            dropped.append({**_brief(row), "reason": "unknown master " + unknown[0] if unknown else f"more than {MAX_MASTERS} masters"})
            continue
        try:
            for k in keys: names[k] = visible[k]["name"].encode("cp1252") + b"\0"
        except UnicodeEncodeError:
            dropped.append({**_brief(row), "reason": "master name is not cp1252"})
            continue
        used |= keys
        kept.append(row)
    masters = sorted(used, key=lambda k: pos.get(k, 0))
    index, groups = {k: i for i, k in enumerate(masters)}, {}
    fid = lambda k: (index[k[0]] << 24) | k[1] if k else 0
    for row in kept: groups.setdefault(row["type"], []).append(row_record(row, fid))
    content = b"".join(pack_grup(kind, b"".join(d for _f, d in sorted(groups[kind]))) for kind in ("LVLI", "LVLN", "LVSP") if groups.get(kind))
    return _tes4_bytes([names[k] for k in masters], len(kept), description=b"ModOps leveled list merge\0") + content, {"records": len(kept), "masters": [visible[k]["name"] for k in masters], "dropped": dropped}
def validate_light_header(path, expected_records, order, label):
    from modops_stability import eligibility, scan_formids
    with (path := Path(path)).open("rb") as f: tes4 = read_tes4(f, path.stat().st_size)
    present = {str(n).casefold() for n in order}
    if (bad := [m for m in tes4["masters"] if m.casefold() not in present]): raise ValueError(f"{label} masters not in the load order: " + ", ".join(bad))
    if not tes4["flags"] & 0x200: raise ValueError(f"{label} plugin is not ESL-flagged")
    info = scan_formids(path)
    ok, reason = eligibility({**info, "flags": 0})
    if not ok or info["new_records"]: raise ValueError(f"{label} plugin is not light-eligible: " + reason)
    return tes4, present
def validate_plugin(path, expected_records, order, visible):
    tes4, _ = validate_light_header(path := Path(path), expected_records, order, "leveled merge")
    if (data := read_lists(path))["errors"]: raise ValueError("leveled merge re-parse failed: " + data["errors"][0])
    if len(data["lists"]) != expected_records or tes4["records"] != expected_records: raise ValueError(f"leveled merge record count {len(data['lists'])}/{tes4['records']} differs from the plan ({expected_records})")
    return data
def fingerprint(order, visible, exclude=(OUTPUT_NAME,), cache=None):
    skip, rows, used = {str(x).casefold() for x in exclude}, [], set()
    for name in order:
        if (key := str(name).casefold()) in skip or (item := visible.get(key)) is None or key.startswith("modops - "): continue
        used.add(str(item["path"]))
        rows.append([name, stat_sha256(item["path"], cache)])
    if cache is not None:
        for stale in [k for k in cache if k not in used]: del cache[stale]
    return hashlib.sha256(json.dumps({"version": VERSION, "plugins": rows}, ensure_ascii=False).encode("utf-8")).hexdigest()
def sha256_file(path): return hash_file(Path(path))
def summarize(result):
    by_type, by_mod = {}, {}
    for row in result["plan"]:
        by_type[row["type"]] = by_type.get(row["type"], 0) + 1
        for mod, n in row["added_by"].items(): by_mod[mod] = by_mod.get(mod, 0) + n
    return {"records": len(result["plan"]), "by_type": by_type, "skipped": len(result["skipped"]), "records_seen": result["records_seen"], "added_entries": sum(r["added"] for r in result["plan"]), "top_mods": sorted(by_mod.items(), key=lambda kv: -kv[1])[:15]}
