"""Localized-string integrity of Skyrim plugins (stdlib only)."""
import io, mmap, struct, zlib
from pathlib import Path
from modops_conflicts import (PluginError, generator_owners, is_foreign_generator_output, iter_records, iter_subrecords, plugin_paths, read_tes4)
LOCALIZED_FLAG = 0x80
COMPRESSED = 0x00040000
KINDS = ("strings", "dlstrings", "ilstrings")
OVERLAY_MOD = "ModOps - CHT Lstring Repair"
RECEIPT_NAME = ".modops-lstring-repair.json"
SCHEMA = "modops.lstring-repair-receipt.v1"
_COMMON = ("FULL", "DESC")
_EXTRA = {"NPC_": ("SHRT",), "BOOK": ("CNAM",), "QUST": ("NNAM", "CNAM"), "INFO": ("NAM1", "RNAM"),
          "MESG": ("ITXT",), "MGEF": ("DNAM",), "ACTI": ("RNAM",), "FLOR": ("RNAM",), "WOOP": ("TNAM",),
          "NOTE": ("TNAM",), "REGN": ("RDMP",), "PERK": ("EPF2",), "FACT": ("MNAM", "FNAM"), "LSCR": (), "RACE": (), "LCTN": (), "DIAL": ()}
_NO_COMMON = frozenset(("TES4", "GRUP", "REFR", "ACHR", "NAVM", "LAND", "PGRE", "PHZD", "PARW",
                        "PBAR", "PBEA", "PCON", "PFLA", "PMIS", "NAVI", "DLBR", "DLVW", "LAYR"))
_ONLY = {"REFR": ("FULL",), "GMST": ()}
class Unrepairable(Exception):
    pass
def lstring_subrecords(rtype):
    if rtype in _ONLY:
        return frozenset(_ONLY[rtype])
    return frozenset() if rtype in _NO_COMMON else frozenset(_COMMON + _EXTRA.get(rtype, ()))
def table_kind(rtype, sub):
    if sub == "DESC" or (sub == "CNAM" and rtype in ("BOOK", "QUST")):
        return "dlstrings"
    return "ilstrings" if rtype == "INFO" and sub == "NAM1" else "strings"
def _looks_inline4(payload):
    if len(payload) != 4 or payload[3] != 0 or payload[0] == 0:
        return False
    try:
        return all(ch.isprintable() for ch in payload[:3].decode("utf-8"))
    except UnicodeDecodeError:
        return False
def _body(mm, pos, end, flags):
    raw = bytes(mm[pos + 24:end])
    if flags & COMPRESSED:
        if len(raw) < 4:
            raise ValueError(f"compressed record too short at offset {pos}")
        return zlib.decompress(raw[4:])
    return raw
def open_plugin(path, handler):
    with Path(path).open("rb") as f:
        size = f.seek(0, 2)
        if size < 24:
            raise PluginError("plugin smaller than TES4 record header")
        f.seek(0)
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            return handler(mm, size)
def _scan_bytes(buf, size):
    out = {"localized": False, "inline": [], "ids": 0, "errors": [], "bad_ids": []}
    stream = io.BytesIO(buf) if isinstance(buf, (bytes, bytearray)) else buf
    hdr = read_tes4(stream, size)
    loc = out["localized"] = bool(hdr["flags"] & LOCALIZED_FLAG)
    for pos, kind, flags, fid, end, _d in iter_records(stream, size, hdr["start"]):
        rtype = kind.decode("latin-1")
        wanted = lstring_subrecords(rtype) if fid else ()
        if wanted:
            for sub, payload in iter_subrecords(_body(buf, pos, end, flags)):
                name = sub.decode("latin-1")
                if name in wanted and payload.rstrip(b"\0"):
                    is_id = len(payload) == 4 and not _looks_inline4(payload)
                    if loc and is_id:
                        out["ids"] += 1
                    elif loc:
                        out["inline"].append((rtype, fid, name, payload))
                    elif is_id:
                        out["bad_ids"].append((rtype, fid, name, payload))
    return out
def scan_plugin(path):
    try:
        return open_plugin(path, _scan_bytes)
    except (OSError, ValueError, struct.error, zlib.error, PluginError) as exc:
        return {"localized": False, "inline": [], "ids": 0, "errors": [f"{type(exc).__name__}: {exc}"], "bad_ids": []}
def classify(scan):
    if scan["errors"]:
        return "error"
    if scan["localized"] and scan["inline"]:
        return "all_inline_localized" if not scan["ids"] else "inline_in_localized"
    return "ids_in_nonlocalized" if not scan["localized"] and scan["bad_ids"] else "ok"
def string_spans(data, kind, *, unique_ids=False):
    if kind not in KINDS or len(data) < 8:
        raise ValueError("invalid strings kind/header")
    count, size = struct.unpack_from("<II", data)
    base, seen = 8 + count * 8, set()
    if base + size != len(data):
        raise ValueError("strings directory/data size differs from file")
    for i in range(count):
        sid, offset = struct.unpack_from("<II", data, 8 + i * 8)
        start = ts = base + offset
        if (unique_ids and sid in seen) or start >= len(data):
            raise ValueError("duplicate string ID or invalid offset")
        seen.add(sid)
        if kind == "strings":
            end = data.find(b"\0", start) + 1
        elif start + 4 > len(data):
            raise ValueError("truncated string length")
        else:
            ts += 4
            end = ts + struct.unpack_from("<I", data, start)[0]
        if end <= ts or end > len(data) or data[end - 1] != 0:
            raise ValueError("string exceeds data block or lacks terminator")
        yield sid, start, ts, end
def table_entries(data, kind):
    return [(sid, bytes(data[s:e])) for sid, s, _, e in string_spans(data, kind)]
def encode_entry(kind, text):
    raw = text + b"\0"
    return raw if kind == "strings" else struct.pack("<I", len(raw)) + raw
def build_table(rows):
    directory, body = bytearray(), bytearray()
    for sid, raw in rows:
        directory += struct.pack("<II", sid, len(body))
        body += raw
    return struct.pack("<II", len(rows), len(body)) + bytes(directory) + bytes(body)
def entry_text(kind, raw):
    return raw[:-1] if kind == "strings" else raw[4:-1]
def _sub_bytes(tag, payload):
    return (b"XXXX" + struct.pack("<HI", 4, len(payload)) + tag + struct.pack("<H", 0) + payload
            if len(payload) > 0xFFFF else tag + struct.pack("<H", len(payload)) + payload)
def _tes4_end(data):
    if data[:4] != b"TES4" or len(data) < 24:
        raise PluginError("plugin does not start with TES4")
    return 24 + struct.unpack_from("<I", data, 4)[0]
def _rewrite_range(data, pos, end, decide):
    out = bytearray()
    while pos < end:
        if pos + 24 > end:
            raise PluginError(f"truncated header at offset {pos}")
        kind, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        if kind == b"GRUP":
            stop = pos + size
            if size < 24 or stop > end:
                raise PluginError(f"bad GRUP size at offset {pos}")
            inner = _rewrite_range(data, pos + 24, stop, decide)
            out += kind + struct.pack("<I", 24 + len(inner)) + data[pos + 8:pos + 24] + inner
            pos = stop
            continue
        stop = pos + 24 + size
        if stop > end:
            raise PluginError(f"record extends outside its group at offset {pos}")
        flags, rtype = struct.unpack_from("<I", data, pos + 8)[0], kind.decode("latin-1")
        wanted, new_body = lstring_subrecords(rtype), None
        if wanted:
            body = _body(data, pos, stop, flags)
            parts, changed = [], False
            for tag, payload in iter_subrecords(body):
                name = tag.decode("latin-1")
                rep = decide(rtype, name, payload) if name in wanted else None
                if rep is not None and rep != payload:
                    payload, changed = rep, True
                parts.append(_sub_bytes(tag, payload))
            if changed:
                new_body = b"".join(parts)
                if flags & COMPRESSED:
                    new_body = struct.pack("<I", len(new_body)) + zlib.compress(new_body)
        out += data[pos:stop] if new_body is None else kind + struct.pack("<I", len(new_body)) + data[pos + 8:pos + 24] + new_body
        pos = stop
    return bytes(out)
def clear_localized_flag(data):
    _tes4_end(data)
    return data[:8] + struct.pack("<I", struct.unpack_from("<I", data, 8)[0] & ~LOCALIZED_FLAG) + data[12:]
def move_inline_to_tables(data, tables):
    tables = {k: list(tables.get(k, ())) for k in KINDS}
    used = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    next_id = 1 + max([0] + [sid for rows in tables.values() for sid, _ in rows])
    known, moved = {}, [0]
    def decide(rtype, sub, payload):
        nonlocal next_id
        kind = table_kind(rtype, sub)
        if len(payload) == 4 and (struct.unpack("<I", payload)[0] in used[kind] or not _looks_inline4(payload)):
            return None
        text = payload.split(b"\0", 1)[0]
        if not text:
            return b"\0\0\0\0"
        if (kind, text) not in known:
            known[(kind, text)] = next_id
            tables[kind].append((next_id, encode_entry(kind, text)))
            used[kind].add(next_id)
            next_id += 1
        moved[0] += 1
        return struct.pack("<I", known[(kind, text)])
    start = _tes4_end(data)
    return bytes(data[:start]) + _rewrite_range(data, start, len(data), decide), tables, moved[0]
def _iter_ids(data):
    found = []
    _rewrite_range(data, _tes4_end(data), len(data), lambda rt, sub, p: found.append((table_kind(rt, sub), struct.unpack("<I", p)[0])) if len(p) == 4 and any(p) and not _looks_inline4(p) else None)
    return found
def unresolved_ids(data, tables):
    index = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    return {(k, sid) for k, sid in _iter_ids(data) if sid not in index.get(k, ())}
def verify_plugin(data, tables=None, tolerated=frozenset()):
    try:
        if len(data) < 24:
            raise PluginError("plugin smaller than TES4 record header")
        scan = _scan_bytes(data, len(data))
    except (OSError, ValueError, struct.error, zlib.error, PluginError) as exc:
        scan = {"localized": False, "inline": [], "errors": [f"{type(exc).__name__}: {exc}"]}
    problems = list(scan["errors"])
    if scan["localized"] and scan["inline"]:
        problems.append(f"{len(scan['inline'])} inline lstring(s) remain in a localized plugin")
    if tables is not None and scan["localized"]:
        for kind, sid in sorted(unresolved_ids(data, tables) - set(tolerated)):
            problems.append(f"unresolved {kind} ID {sid}")
            break
    return problems
def cht_owned(name):
    f = name.casefold()
    return "cht" in f or f.startswith(("zz - ", "modops"))
def _child(folder, name):
    try:
        want = name.casefold()
        return next((p for p in folder.iterdir() if p.name.casefold() == want), None)
    except OSError:
        return None
def plugin_winners(mo2, enabled_lowest_first):
    return {k: (v["provider"], v["path"]) for k, v in plugin_paths(Path(mo2), None, enabled_lowest_first).items()}
def find_defects(mo2, enabled_lowest_first, *, skip=(OVERLAY_MOD,), owned=cht_owned, cache=None):
    skipped = {s.casefold() for s in skip}
    sources = [m for m in enabled_lowest_first if m.casefold() not in skipped]
    owners, rows = generator_owners(Path(mo2) / "mods"), []
    for mod, path in plugin_winners(mo2, sources).values():
        if not owned(mod) or is_foreign_generator_output(path.name, mod, owners):
            continue
        try:
            st = path.stat()
            ident = (str(path), st.st_size, st.st_mtime_ns)
        except OSError:
            continue
        scan = cache.get(ident) if cache is not None else None
        if scan is None:
            scan = scan_plugin(path)
            if cache is not None:
                cache[ident] = scan
        kind = classify(scan)
        if kind != "ok":
            rows.append({"plugin": path.name, "mod": mod, "path": path, "class": kind, "inline": len(scan["inline"]),
                         "ids": scan["ids"], "bad_ids": len(scan["bad_ids"]), "errors": scan["errors"]})
    return rows
def repair_row(mo2, enabled_lowest_first, row):
    path = Path(row["path"])
    data = path.read_bytes()
    if row["class"] == "all_inline_localized":
        fixed = clear_localized_flag(data)
        probs = verify_plugin(fixed)
        if probs:
            raise Unrepairable("; ".join(probs))
        return {path.name: fixed}
    if row["class"] != "inline_in_localized":
        raise Unrepairable(f"no automatic repair for {row['class']}")
    needed = {k for k, _ in _iter_ids(data)}
    mods = [row["mod"]] + [m for m in reversed(list(enabled_lowest_first)) if m.casefold() != OVERLAY_MOD.casefold()]
    tables, names = {}, {}
    for kind in KINDS:
        want = f"{path.stem}_english.{kind}".casefold()
        hit = next((h for m in mods if (sd := _child(Path(mo2) / "mods" / m, "strings")) and sd.is_dir() and (h := _child(sd, want)) and h.is_file()), None)
        if hit is None:
            if kind in needed:
                raise Unrepairable(f"{path.stem}_English.{kind.upper()} not found but IDs reference it")
            tables[kind], names[kind] = [], f"{path.stem}_English.{kind.upper()}"
        else:
            try:
                tables[kind], names[kind] = table_entries(hit.read_bytes(), kind), hit.name
            except ValueError as exc:
                raise Unrepairable(f"{hit.name}: {exc}") from exc
    before = unresolved_ids(data, tables)
    fixed, new_tables, _ = move_inline_to_tables(data, tables)
    probs = verify_plugin(fixed, new_tables, before)
    if probs:
        raise Unrepairable("; ".join(probs[:3]))
    return {path.name: fixed, **{"Strings/" + names[k]: build_table(new_tables[k]) for k in KINDS if len(new_tables[k]) != len(tables[k])}}
