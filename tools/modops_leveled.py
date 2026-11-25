"""Leveled-list merge: a Bashed Patch style "ModOps - Leveled List Merge.esp".

When several plugins override the same LVLI/LVLN/LVSP record, only the last plugin's list wins and
the entries other plugins added are lost. For every such record this module takes the winning
record and appends every LVLO entry (reference, level, count) that any overriding plugin added
relative to the record's defining plugin. Deletions are never applied (the Bashed Patch default
without Delev tags). The winner's flags, LVLD chance and LVLG global are kept and LLCT is
recounted. A merged list over 255 entries is not written: the winner's own list stays in force.
"""
import hashlib
import json
import struct
import zlib
from pathlib import Path

from modops_conflicts import (COMPRESSED, PluginError, iter_records,
                              iter_subrecords, read_tes4)

TYPES = (b"LVLI", b"LVLN", b"LVSP")
MOD_NAME = "ModOps - Leveled List Merge"
OUTPUT_NAME = "ModOps - Leveled List Merge.esp"
RECEIPT_NAME = ".modops-generate.json"
RECEIPT_SCHEMA = "modops.leveled-merge-receipt.v1"
VERSION = 2
MAX_ENTRIES = 255
MAX_MASTERS = 254
DELETED = 0x20
# Subrecords the merge knows how to carry. LVLG/LVLO/COED hold FormIDs and are remapped; the others
# hold none and are copied byte for byte. A winner with anything else is reported, not written.
KNOWN = {b"EDID", b"OBND", b"LVLD", b"LVLF", b"LVLG", b"LLCT", b"LVLO", b"COED",
         b"MODL", b"MODT", b"MODC"}
# COED carries a global FormID for NPC owners and LVLN MODS carries TXST FormIDs: neither is
# remapped, so a record holding either is reported and left to the winner (fail closed).


def _resolve(form_id, masters, own):
    """(origin casefold, object id) of a FormID of a plugin with `masters`; None for zero."""
    if not form_id:
        return None
    index = (form_id >> 24) & 0xff
    if index < len(masters):
        return (masters[index].casefold(), form_id & 0xffffff)
    if index == len(masters):
        return (own.casefold(), form_id & 0xffffff)
    raise PluginError(f"unresolved FormID master index {index}")


def read_lists(path):
    """Leveled lists of one plugin: {(origin, object id): record dict}, plus its master list.

    A record dict holds type, flags, header (24 bytes), subs [(tag, payload)] with every FormID
    resolved: lvlg (key or None), entries [(ref key, level, count, coed)], problems.
    """
    path = Path(path)
    lists, errors = {}, []
    with path.open("rb") as f:
        size = path.stat().st_size
        tes4 = read_tes4(f, size)
        masters = tes4["masters"]
        for pos, kind, flags, form_id, end, _dial in iter_records(f, size, tes4["start"], top=TYPES):
            if kind not in TYPES:
                continue
            try:
                key = _resolve(form_id, masters, path.name)
                f.seek(pos + 24)
                body = f.read(end - pos - 24)
                if flags & COMPRESSED:
                    body = zlib.decompress(body[4:])
                record = {"type": kind, "flags": flags, "header": None, "formid": form_id,
                          "subs": [], "entries": [], "lvlg": None, "problems": []}
                f.seek(pos)
                record["header"] = f.read(24)
                pending = None
                for tag, payload in iter_subrecords(body):
                    if tag == b"LVLO":
                        if len(payload) != 12:
                            raise PluginError("LVLO is not 12 bytes")
                        level, pad1, ref, count, pad2, pad3 = struct.unpack("<HHIHBB", payload)
                        pending = [_resolve(ref, masters, path.name), level, count, None,
                                   (pad1, pad2, pad3)]
                        record["entries"].append(pending)
                    elif tag == b"COED":
                        if pending is None or len(payload) != 12:
                            raise PluginError("stray or malformed COED")
                        owner, rest = struct.unpack("<I8s", payload)
                        pending[3] = (_resolve(owner, masters, path.name), rest)
                        record["problems"].append("COED is not remapped")
                        pending = None
                    else:
                        if tag not in KNOWN:
                            record["problems"].append(f"unsupported subrecord {tag.decode('latin-1')}")
                        if tag == b"LVLG":
                            record["lvlg"] = _resolve(struct.unpack("<I", payload)[0], masters, path.name)
                        if tag != b"LLCT":
                            record["subs"].append((tag, payload))
                        pending = None
                lists[key] = record
            except (PluginError, zlib.error, struct.error, OSError) as exc:
                errors.append(f"{path.name} {kind.decode()} {form_id:08X}: {type(exc).__name__}: {exc}")
    return {"masters": masters, "lists": lists, "errors": errors}


def _entry_key(entry):
    return (entry[0], entry[1], entry[2])


def analyse(order, visible, *, exclude=(OUTPUT_NAME,), reader=read_lists):
    """Plan the merge for plugins `order` (effective load order, lowest first).

    Returns {"plan": [...], "skipped": [...], "records_seen", "errors"}. A plan row has the winner
    plugin, the merged entries and the plugins that contributed. Records need two or more
    overriding plugins and a winner that lacks something another overrider added.
    """
    skip = {str(x).casefold() for x in exclude}
    versions, errors, parsed, masters_of = {}, [], {}, {}
    for position, name in enumerate(order):
        key = str(name).casefold()
        item = visible.get(key)
        if key in skip or item is None or key.startswith("modops - "):
            continue
        try:
            data = reader(item["path"])
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        errors.extend(data["errors"])
        parsed[key] = data
        masters_of[key] = {m.casefold() for m in data["masters"]}
        for rec_key, record in data["lists"].items():
            versions.setdefault(rec_key, []).append((position, item["name"], record))
    plan, skipped, seen = [], [], 0
    for rec_key, rows in versions.items():
        seen += 1
        origin = rec_key[0]
        definer = next((r for r in rows if r[1].casefold() == origin), None)
        overriders = [r for r in rows if r is not definer and not r[2]["flags"] & DELETED]
        if definer is None or len(overriders) < 2:
            continue
        base = {_entry_key(e) for e in definer[2]["entries"]}
        base_refs = {e[0] for e in definer[2]["entries"]}
        winner = rows[-1]
        if winner is definer or winner[2]["flags"] & DELETED:
            continue
        have = {_entry_key(e) for e in winner[2]["entries"]}
        merged, added_by = list(winner[2]["entries"]), {}
        for at, (_pos, name, record) in enumerate(overriders):
            if name == winner[1]:
                continue
            # A later overrider that has this contributor as a master saw its entries and chose
            # its own list (a deliberate removal or a patch): never undo that.
            if any(name.casefold() in masters_of.get(later[1].casefold(), ())
                   for later in overriders[at + 1:]):
                continue
            for entry in record["entries"]:
                k = _entry_key(entry)
                # Same item with another level or count is a re-level, not an addition.
                if k in base or k in have or entry[0] in base_refs:
                    continue
                have.add(k)
                merged.append(entry)
                added_by[name] = added_by.get(name, 0) + 1
        if not added_by:
            continue
        merged.sort(key=lambda e: e[1])  # stable: level order, as xEdit and the CK write it
        row = {"key": rec_key, "type": winner[2]["type"].decode(), "winner": winner[1],
               "overriders": [r[1] for r in overriders], "added": sum(added_by.values()),
               "added_by": added_by, "entries": merged, "record": winner[2]}
        bad = winner[2]["problems"] or next((r[2]["problems"] for r in overriders if r[2]["problems"]), None)
        if bad:
            skipped.append({**_brief(row), "reason": bad[0]})
        elif len(merged) > MAX_ENTRIES:
            skipped.append({**_brief(row), "reason": f"merged list has {len(merged)} entries (limit {MAX_ENTRIES})"})
        else:
            plan.append(row)
    return {"plan": plan, "skipped": skipped, "records_seen": seen, "errors": errors}


def _brief(row):
    return {"record": f"{row['type']} {row['key'][0]}:{row['key'][1]:06X}", "winner": row["winner"],
            "added": row["added"]}


def _sub(tag, payload):
    return tag + struct.pack("<H", len(payload)) + payload


def _mast_name(name):
    return name.encode("cp1252") + b"\0"


def row_origins(row):
    """Origin plugins (casefolded) a plan row's written record refers to, its own record included."""
    keys = {row["key"][0]}
    for entry in row["entries"]:
        if entry[0]:
            keys.add(entry[0][0])
        if entry[3] and entry[3][0]:
            keys.add(entry[3][0][0])
    if row["record"]["lvlg"]:
        keys.add(row["record"]["lvlg"][0])
    return keys


def row_record(row, fid):
    """(FormID, record bytes) of one plan row. `fid(key)` maps (origin, object id) to the FormID in
    the plugin being written. The winner's header is kept except the compressed flag; LLCT is
    recounted and every LVLO keeps its padding."""
    record = row["record"]
    subs = []
    for tag, payload in record["subs"]:
        if tag == b"LVLG":
            payload = struct.pack("<I", fid(record["lvlg"]))
        subs.append((tag, payload))
    # LLCT sits before the first entry; the winner's own order is kept for everything else.
    head = [s for s in subs if s[0] in (b"EDID", b"OBND", b"LVLD", b"LVLF", b"LVLG")]
    tail = [s for s in subs if s not in head]
    body = b"".join(_sub(*s) for s in head) + _sub(b"LLCT", bytes([len(row["entries"])]))
    for ref, level, count, coed, pad in row["entries"]:
        body += _sub(b"LVLO", struct.pack("<HHIHBB", level, pad[0], fid(ref), count, pad[1], pad[2]))
        if coed:
            body += _sub(b"COED", struct.pack("<I8s", fid(coed[0]), coed[1]))
    body += b"".join(_sub(*s) for s in tail)
    header = record["header"]
    new_flags = struct.unpack_from("<I", header, 8)[0] & ~COMPRESSED
    data = (header[0:4] + struct.pack("<II", len(body), new_flags)
            + struct.pack("<I", fid(row["key"])) + header[16:24] + body)
    return fid(row["key"]), data


def build_plugin(plan, order, visible):
    """Bytes of the merge plugin for `plan`, plus {"records", "masters", "dropped"}.

    Masters are only the plugins a written record refers to, in load order. A record whose masters
    would push the count past MAX_MASTERS is dropped (reported in "dropped").
    """
    from modops_translate import _tes4_bytes
    position = {str(n).casefold(): i for i, n in enumerate(order)}
    names = {}

    used, kept, dropped = set(), [], []
    for row in sorted(plan, key=lambda r: (position.get(r["key"][0], 0), r["key"][1])):
        keys = row_origins(row)
        unknown = [k for k in keys if k not in visible]
        if unknown or len(used | keys) > MAX_MASTERS:
            dropped.append({**_brief(row), "reason": "unknown master " + unknown[0] if unknown
                            else f"more than {MAX_MASTERS} masters"})
            continue
        try:
            for k in keys:
                names[k] = _mast_name(visible[k]["name"])
        except UnicodeEncodeError:
            dropped.append({**_brief(row), "reason": "master name is not cp1252"})
            continue
        used |= keys
        kept.append(row)
    masters = sorted(used, key=lambda k: position.get(k, 0))
    index = {k: i for i, k in enumerate(masters)}

    def fid(key):
        return (index[key[0]] << 24) | key[1] if key else 0

    groups = {}
    for row in kept:
        form_id, data = row_record(row, fid)
        groups.setdefault(row["type"], []).append((form_id, data))
    content = b""
    for kind in ("LVLI", "LVLN", "LVSP"):
        rows = sorted(groups.get(kind, []))
        if rows:
            inner = b"".join(d for _f, d in rows)
            content += (b"GRUP" + struct.pack("<I", 24 + len(inner)) + kind.encode() + struct.pack("<IHHHH", 0, 0, 0, 0, 0)
                        + inner)
    tes4 = _tes4_bytes([names[k] for k in masters], len(kept), description=b"ModOps leveled list merge\0")
    return tes4 + content, {"records": len(kept), "masters": [visible[k]["name"] for k in masters],
                            "dropped": dropped}


def validate_plugin(path, expected_records, order, visible):
    """Re-parse the written plugin with the toolkit's own parser; raise on any mismatch."""
    from modops_stability import eligibility, scan_formids
    path = Path(path)
    with path.open("rb") as f:
        tes4 = read_tes4(f, path.stat().st_size)
    present = {str(n).casefold() for n in order}
    bad = [m for m in tes4["masters"] if m.casefold() not in present]
    if bad:
        raise ValueError("leveled merge masters not in the load order: " + ", ".join(bad))
    data = read_lists(path)
    if data["errors"]:
        raise ValueError("leveled merge re-parse failed: " + data["errors"][0])
    if len(data["lists"]) != expected_records or tes4["records"] != expected_records:
        raise ValueError(f"leveled merge record count {len(data['lists'])}/{tes4['records']} "
                         f"differs from the plan ({expected_records})")
    if not tes4["flags"] & 0x200:
        raise ValueError("leveled merge plugin is not ESL-flagged")
    info = scan_formids(path)
    ok, reason = eligibility({**info, "flags": 0})
    if not ok or info["new_records"]:
        raise ValueError("leveled merge plugin is not light-eligible: " + reason)
    return data


def _plugin_sha(path, cache):
    path = Path(path)
    try:
        info = path.stat()
    except OSError:
        return None
    stamp = [info.st_size, info.st_mtime_ns]
    if cache is not None:
        hit = cache.get(str(path))
        if isinstance(hit, list) and hit[:2] == stamp:
            return hit[2]
    digest = sha256_file(path)
    if cache is not None:
        cache[str(path)] = stamp + [digest]
    return digest


def fingerprint(order, visible, exclude=(OUTPUT_NAME,), cache=None):
    """Digest of the enabled plugin set and order (own output excluded), each plugin's sha256
    (`cache` maps path -> [size, mtime_ns, sha256] and is updated in place) and the generator version."""
    skip = {str(x).casefold() for x in exclude}
    rows, used = [], set()
    for name in order:
        key = str(name).casefold()
        item = visible.get(key)
        # Own output and every generated "ModOps - ..." plugin (CHT fills, Face Forward, Lstring
        # repair) load after the merge and are not inputs: counting them would rebuild every go.
        if key in skip or item is None or key.startswith("modops - "):
            continue
        used.add(str(item["path"]))
        rows.append([name, _plugin_sha(item["path"], cache)])
    if cache is not None:
        for stale in [k for k in cache if k not in used]:
            del cache[stale]
    blob = json.dumps({"version": VERSION, "plugins": rows}, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def summarize(result):
    """Counts and top contributing plugins of an analyse() result."""
    by_type, by_mod = {}, {}
    for row in result["plan"]:
        by_type[row["type"]] = by_type.get(row["type"], 0) + 1
        for mod, n in row["added_by"].items():
            by_mod[mod] = by_mod.get(mod, 0) + n
    top = sorted(by_mod.items(), key=lambda kv: -kv[1])
    return {"records": len(result["plan"]), "by_type": by_type, "skipped": len(result["skipped"]),
            "records_seen": result["records_seen"],
            "added_entries": sum(r["added"] for r in result["plan"]), "top_mods": top[:15]}
