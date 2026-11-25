"""Localized-string integrity of Skyrim plugins (stdlib only).

A plugin whose TES4 header has the Localized flag stores every lstring subrecord (FULL, DESC, ...)
as a 4-byte ID into its STRINGS / DLSTRINGS / ILSTRINGS tables; a plugin without the flag stores
them inline as zero-terminated text. A localized plugin that holds inline lstrings is malformed:
the game reads the first four text bytes as an ID and Mutagen (EasyNPC) cannot parse it.

`scan_plugin` reports both defects; `repair_plugin_bytes` rewrites a localized plugin so every
lstring is a valid ID again (inline text moves into the tables with new IDs, existing IDs and
tables are kept) or, when every lstring is inline, simply clears the Localized flag.
"""
import mmap
import re
import struct
import zlib
from pathlib import Path

from modops_conflicts import (PluginError, generator_owners, is_foreign_generator_output, iter_records,
                              iter_subrecords, read_tes4)

LOCALIZED_FLAG = 0x80
COMPRESSED = 0x00040000
KINDS = ("strings", "dlstrings", "ilstrings")

# lstring subrecords per record type (Skyrim SE, xEdit definitions). FULL and DESC are lstrings
# in every record type that has them; the rest are listed explicitly.
_COMMON = ("FULL", "DESC")
_EXTRA = {
    "NPC_": ("SHRT",), "BOOK": ("CNAM",), "QUST": ("NNAM", "CNAM"), "INFO": ("NAM1", "RNAM"),
    "MESG": ("ITXT",), "MGEF": ("DNAM",), "ACTI": ("RNAM",), "FLOR": ("RNAM",),
    "WOOP": ("TNAM",), "NOTE": ("TNAM",), "REGN": ("RDMP",), "PERK": ("EPF2",),
    "FACT": ("MNAM", "FNAM"), "LSCR": (), "RACE": (), "LCTN": (), "DIAL": (),
}
# Records on which FULL/DESC are NOT lstrings are rare; the ones that matter here do not occur.
_NO_COMMON = frozenset(("TES4", "GRUP", "REFR", "ACHR", "NAVM", "LAND", "PGRE", "PHZD", "PARW",
                        "PBAR", "PBEA", "PCON", "PFLA", "PMIS", "NAVI", "DLBR", "DLVW", "LAYR"))
# Records that carry text only through an explicit field.
_ONLY = {"REFR": ("FULL",), "GMST": ()}
_LONG_KINDS = {"DESC": "dlstrings", "CNAM": "dlstrings"}


def lstring_subrecords(rtype):
    if rtype in _ONLY:
        return frozenset(_ONLY[rtype])
    if rtype in _NO_COMMON:
        return frozenset()
    return frozenset(_COMMON + _EXTRA.get(rtype, ()))


def table_kind(rtype, sub):
    """STRINGS / DLSTRINGS / ILSTRINGS routing (xEdit LocalizedValueDecider)."""
    if sub == "DESC" or (sub == "CNAM" and rtype in ("BOOK", "QUST")):
        return "dlstrings"
    if rtype == "INFO" and sub == "NAM1":
        return "ilstrings"
    return "strings"


def _looks_inline4(payload):
    """A 4-byte payload that is a plausible 3-byte zero-terminated UTF-8 string."""
    if len(payload) != 4 or payload[3] != 0 or payload[0] == 0:
        return False
    try:
        text = payload[:3].decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(ch.isprintable() for ch in text)


def _body(mm, pos, end, flags):
    body = bytes(mm[pos + 24:end])
    if flags & COMPRESSED:
        body = zlib.decompress(body[4:])
    return body


def scan_plugin(path):
    """Return {"localized", "inline": [...], "ids": n, "errors": [...]}.

    `inline` rows are (record_type, form_id, subrecord, payload) for lstrings stored inline;
    for a non-localized plugin the rows describe 4-byte IDs instead (kind "id_in_nonlocalized").
    """
    path = Path(path)
    out = {"localized": False, "inline": [], "ids": 0, "errors": [], "bad_ids": []}
    try:
        with path.open("rb") as f:
            size = f.seek(0, 2)
            f.seek(0)
            if size < 24:
                raise PluginError("plugin smaller than TES4 record header")
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                header = read_tes4(mm, size)
                localized = bool(header["flags"] & LOCALIZED_FLAG)
                out["localized"] = localized
                for pos, kind, flags, form_id, end, _d in iter_records(mm, size, header["start"]):
                    if not form_id:
                        continue
                    rtype = kind.decode("latin-1")
                    wanted = lstring_subrecords(rtype)
                    if not wanted:
                        continue
                    for sub, payload in iter_subrecords(_body(mm, pos, end, flags)):
                        name = sub.decode("latin-1")
                        if name not in wanted or not payload.rstrip(b"\0"):
                            continue
                        if localized:
                            if len(payload) == 4 and not _looks_inline4(payload):
                                out["ids"] += 1
                            else:
                                out["inline"].append((rtype, form_id, name, payload))
                        elif len(payload) == 4 and not _looks_inline4(payload):
                            out["bad_ids"].append((rtype, form_id, name, payload))
    except (OSError, ValueError, struct.error, zlib.error, PluginError) as exc:
        out["errors"].append(f"{type(exc).__name__}: {exc}")
    return out


def classify(scan):
    """"ok", "inline_in_localized", "all_inline_localized" or "ids_in_nonlocalized"."""
    if scan["errors"]:
        return "error"
    if scan["localized"] and scan["inline"]:
        return "all_inline_localized" if not scan["ids"] else "inline_in_localized"
    if not scan["localized"] and scan["bad_ids"]:
        return "ids_in_nonlocalized"
    return "ok"


# ---------------------------------------------------------------- strings tables

def table_entries(data, kind):
    """Ordered [(string_id, raw_entry_bytes)] of a STRINGS/DLSTRINGS/ILSTRINGS table.

    The raw entry includes the length prefix (DL/IL) and the terminator, so it can be copied
    byte for byte into a rebuilt table.
    """
    if kind not in KINDS or len(data) < 8:
        raise ValueError("invalid strings kind/header")
    count, size = struct.unpack_from("<II", data)
    base = 8 + count * 8
    if base + size != len(data):
        raise ValueError("strings directory/data size differs from file")
    rows = []
    for i in range(count):
        sid, offset = struct.unpack_from("<II", data, 8 + i * 8)
        start = base + offset
        if start >= len(data):
            raise ValueError("invalid string offset")
        if kind == "strings":
            end = data.find(b"\0", start) + 1
        else:
            if start + 4 > len(data):
                raise ValueError("truncated string length")
            end = start + 4 + struct.unpack_from("<I", data, start)[0]
        if end <= start or end > len(data) or data[end - 1] != 0:
            raise ValueError("string exceeds data block or lacks terminator")
        rows.append((sid, bytes(data[start:end])))
    return rows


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


# ---------------------------------------------------------------- rewriting

class Unrepairable(Exception):
    pass


def _sub_bytes(tag, payload):
    if len(payload) > 0xFFFF:
        return (b"XXXX" + struct.pack("<HI", 4, len(payload)) + tag + struct.pack("<H", 0)
                + payload)
    return tag + struct.pack("<H", len(payload)) + payload


def _rewrite_subs(rtype, body, decide):
    """Return the new record body, or None when nothing changed."""
    wanted = lstring_subrecords(rtype)
    parts, changed = [], False
    for tag, payload in iter_subrecords(body):
        name = tag.decode("latin-1")
        if name in wanted:
            new = decide(rtype, name, payload)
            if new is not None and new != payload:
                payload, changed = new, True
        parts.append(_sub_bytes(tag, payload))
    return (b"".join(parts) if changed else None)


def _rewrite_range(data, pos, end, decide, counter):
    out = bytearray()
    while pos < end:
        if pos + 24 > end:
            raise PluginError(f"truncated header at offset {pos}")
        kind = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        if kind == b"GRUP":
            stop = pos + size
            if size < 24 or stop > end:
                raise PluginError(f"bad GRUP size at offset {pos}")
            inner = _rewrite_range(data, pos + 24, stop, decide, counter)
            out += data[pos:pos + 4] + struct.pack("<I", 24 + len(inner)) + data[pos + 8:pos + 24]
            out += inner
            pos = stop
            continue
        stop = pos + 24 + size
        if stop > end:
            raise PluginError(f"record extends outside its group at offset {pos}")
        flags = struct.unpack_from("<I", data, pos + 8)[0]
        rtype = kind.decode("latin-1")
        new_body = None
        if lstring_subrecords(rtype):
            raw = bytes(data[pos + 24:stop])
            body = zlib.decompress(raw[4:]) if flags & COMPRESSED else raw
            new_body = _rewrite_subs(rtype, body, decide)
            if new_body is not None and flags & COMPRESSED:
                new_body = struct.pack("<I", len(new_body)) + zlib.compress(new_body)
        if new_body is None:
            out += data[pos:stop]
        else:
            counter[0] += 1
            out += data[pos:pos + 4] + struct.pack("<I", len(new_body)) + data[pos + 8:pos + 24]
            out += new_body
        pos = stop
    return bytes(out)


def _tes4_end(data):
    if data[:4] != b"TES4" or len(data) < 24:
        raise PluginError("plugin does not start with TES4")
    return 24 + struct.unpack_from("<I", data, 4)[0]


def clear_localized_flag(data):
    """Plugin bytes with the Localized flag cleared (every lstring must already be inline)."""
    _tes4_end(data)
    flags = struct.unpack_from("<I", data, 8)[0] & ~LOCALIZED_FLAG
    return data[:8] + struct.pack("<I", flags) + data[12:]


def move_inline_to_tables(data, tables):
    """Give every inline lstring a new ID in `tables` ({kind: [(id, raw_entry), ...]}).

    Existing IDs and entries are untouched. Returns (new_plugin_bytes, new_tables, moved).
    """
    tables = {kind: list(tables.get(kind, ())) for kind in KINDS}
    used = {kind: {sid for sid, _ in rows} for kind, rows in tables.items()}
    next_id = 1 + max([0] + [sid for rows in tables.values() for sid, _ in rows])
    known = {}
    moved = [0]

    def decide(rtype, sub, payload):
        nonlocal next_id
        kind = table_kind(rtype, sub)
        if len(payload) == 4 and (struct.unpack("<I", payload)[0] in used[kind]
                                  or not _looks_inline4(payload)):
            return None
        text = payload.split(b"\0", 1)[0]
        if not text:
            return b"\0\0\0\0"
        key = (kind, text)
        if key not in known:
            known[key] = next_id
            tables[kind].append((next_id, encode_entry(kind, text)))
            used[kind].add(next_id)
            next_id += 1
        moved[0] += 1
        return struct.pack("<I", known[key])

    counter = [0]
    out = bytearray(data[:_tes4_end(data)])
    out += _rewrite_range(data, _tes4_end(data), len(data), decide, counter)
    return bytes(out), tables, moved[0]


def unresolved_ids(data, tables):
    """{(kind, id)} of 4-byte lstring IDs in `data` that `tables` does not define."""
    index = {k: {sid for sid, _ in rows} for k, rows in tables.items()}
    missing = set()

    def decide(rtype, sub, payload):
        if len(payload) == 4 and any(payload) and not _looks_inline4(payload):
            kind = table_kind(rtype, sub)
            sid = struct.unpack("<I", payload)[0]
            if sid not in index.get(kind, ()):
                missing.add((kind, sid))
        return None
    _rewrite_range(data, _tes4_end(data), len(data), decide, [0])
    return missing


def verify_plugin(data, tables=None, tolerated=frozenset()):
    """Problems left in plugin bytes: inline lstrings in a localized plugin or new unresolved IDs.

    `tolerated` lists (kind, id) pairs that were already unresolved before the repair (an
    upstream gap that the repair neither causes nor can fix).
    """
    import tempfile, os
    handle, name = tempfile.mkstemp(suffix=".esp")
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
        scan = scan_plugin(name)
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass
    problems = list(scan["errors"])
    if scan["localized"] and scan["inline"]:
        problems.append(f"{len(scan['inline'])} inline lstring(s) remain in a localized plugin")
    if tables is not None and scan["localized"]:
        for kind, sid in sorted(unresolved_ids(data, tables) - set(tolerated)):
            problems.append(f"unresolved {kind} ID {sid}")
            break
    return problems


def _id_payloads(data):
    rows = []

    def decide(rtype, sub, payload):
        if len(payload) == 4 and any(payload):
            rows.append((rtype, 0, sub, payload))
        return None
    _rewrite_range(data, _tes4_end(data), len(data), decide, [0])
    return rows


# ---------------------------------------------------------------- mod-level planning

OVERLAY_MOD = "ModOps - CHT Lstring Repair"
RECEIPT_NAME = ".modops-lstring-repair.json"
SCHEMA = "modops.lstring-repair-receipt.v1"
_PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")


def cht_owned(name):
    """Mods the CHT pipeline stages or generates (overlays, fills, recovery mods, CHT packs)."""
    folded = name.casefold()
    return "cht" in folded or folded.startswith("zz - ") or folded.startswith("modops")


def _child(folder, name):
    try:
        for item in folder.iterdir():
            if item.name.casefold() == name.casefold():
                return item
    except OSError:
        pass
    return None


def plugin_winners(mo2, enabled_lowest_first):
    """{casefolded plugin name: (mod, path)} over loose mod plugins, last mod wins."""
    winners = {}
    for mod in enabled_lowest_first:
        folder = Path(mo2) / "mods" / mod
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix.casefold() in _PLUGIN_SUFFIXES:
                winners[path.name.casefold()] = (mod, path)
    return winners


def find_defects(mo2, enabled_lowest_first, *, skip=(OVERLAY_MOD,), owned=cht_owned, cache=None):
    """Malformed winning plugins of CHT-owned mods.

    A row is {"plugin", "mod", "path", "class", "inline", "ids", "bad_ids"}. `cache` maps
    (path, size, mtime_ns) to a previous scan so unchanged plugins are not re-read.
    """
    skipped = {s.casefold() for s in skip}
    rows = []
    sources = [m for m in enabled_lowest_first if m.casefold() not in skipped]
    # A generator output name (NPC Appearances Merged.esp, DynDOLOD.esp, ...) belongs to its
    # generator; a copy in a CHT mod is stale and the fresh output is translated by the CHT fill.
    owners = generator_owners(Path(mo2) / "mods")
    for key, (mod, path) in plugin_winners(mo2, sources).items():
        if not owned(mod):
            continue
        if is_foreign_generator_output(path.name, mod, owners):
            continue
        try:
            stat = path.stat()
            ident = (str(path), stat.st_size, stat.st_mtime_ns)
        except OSError:
            continue
        scan = cache.get(ident) if cache is not None else None
        if scan is None:
            scan = scan_plugin(path)
            if cache is not None:
                cache[ident] = scan
        kind = classify(scan)
        if kind != "ok":
            rows.append({"plugin": path.name, "mod": mod, "path": path, "class": kind,
                         "inline": len(scan["inline"]), "ids": scan["ids"],
                         "bad_ids": len(scan["bad_ids"]), "errors": scan["errors"]})
    return rows


def _table_bytes(mo2, enabled_lowest_first, provider, stem, kind):
    wanted = f"{stem}_english.{kind}".casefold()
    others = [m for m in reversed(list(enabled_lowest_first)) if m.casefold() != OVERLAY_MOD.casefold()]
    for mod in [provider] + others:
        strings = _child(Path(mo2) / "mods" / mod, "strings")
        if strings is None or not strings.is_dir():
            continue
        for item in strings.iterdir():
            if item.is_file() and item.name.casefold() == wanted:
                return item.name, item.read_bytes()
    return None, None


def repair_row(mo2, enabled_lowest_first, row):
    """Repaired files for one defect row: {published relative path: bytes}.

    Raises Unrepairable when the plugin cannot be repaired safely.
    """
    path = Path(row["path"])
    data = path.read_bytes()
    if row["class"] == "all_inline_localized":
        fixed = clear_localized_flag(data)
        problems = verify_plugin(fixed)
        if problems:
            raise Unrepairable("; ".join(problems))
        return {path.name: fixed}
    if row["class"] != "inline_in_localized":
        raise Unrepairable(f"no automatic repair for {row['class']}")
    needed = _id_kinds(data)
    tables, names = {}, {}
    for kind in KINDS:
        name, raw = _table_bytes(mo2, enabled_lowest_first, row["mod"], path.stem, kind)
        if raw is None:
            if kind in needed:
                raise Unrepairable(f"{path.stem}_English.{kind.upper()} not found but IDs reference it")
            tables[kind], names[kind] = [], f"{path.stem}_English.{kind.upper()}"
            continue
        try:
            tables[kind] = table_entries(raw, kind)
        except ValueError as exc:
            raise Unrepairable(f"{name}: {exc}") from exc
        names[kind] = name
    before = unresolved_ids(data, tables)
    fixed, new_tables, moved = move_inline_to_tables(data, tables)
    problems = verify_plugin(fixed, new_tables, before)
    if problems:
        raise Unrepairable("; ".join(problems[:3]))
    out = {path.name: fixed}
    for kind in KINDS:
        if len(new_tables[kind]) != len(tables[kind]):
            out["Strings/" + names[kind]] = build_table(new_tables[kind])
    return out


def _id_kinds(data):
    kinds = set()

    def decide(rtype, sub, payload):
        if len(payload) == 4 and any(payload) and not _looks_inline4(payload):
            kinds.add(table_kind(rtype, sub))
        return None
    _rewrite_range(data, _tes4_end(data), len(data), decide, [0])
    return kinds
