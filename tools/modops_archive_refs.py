"""Read-only SSE v105 BSA reference inspection, with Oldrim v104 fallback."""
from __future__ import annotations
import re, struct, zlib
from pathlib import Path
from modops_lz4 import _lz4_decode
MAX_MEMBER, MAX_INDEX = 128 << 20, 1_000_000
class ArchiveUnverified(ValueError): pass
class BSAInventory(list):
    def __init__(self, rows, remainder):
        super().__init__(rows)
        self.remainder = remainder
def _read(file, at, size, total):
    if size < 0 or at < 0 or at + size > total or size > MAX_MEMBER: raise ArchiveUnverified("archive range invalid or oversized")
    file.seek(at)
    if len(raw := file.read(size)) != size: raise ArchiveUnverified("archive read incomplete")
    return raw
def _matches(raw, name):
    try: ansi, wide = re.compile(re.escape(name.encode("utf-8")), re.I), re.compile(re.escape(name.encode("utf-16le")), re.I)
    except UnicodeError as exc: raise ArchiveUnverified("unverifiable filename encoding") from exc
    return bool(ansi.search(raw) or wide.search(raw))
def _member(file, at, size, total, compressed, bsa=False, embedded=False, version=104):
    data = _read(file, at, size, total)
    if embedded:
        if not data or 1 + data[0] > len(data): raise ArchiveUnverified("truncated embedded BSA filename")
        data = data[1 + data[0]:]
    if not compressed: return data
    expected = None
    if bsa:
        if len(data) < 4: raise ArchiveUnverified("compressed BSA member lacks length")
        if (expected := struct.unpack_from("<I", data)[0]) > MAX_MEMBER: raise ArchiveUnverified("compressed BSA member too large")
        data = data[4:]
    try:
        if bsa and version == 105: return _lz4_decode(data, expected)
        z = zlib.decompressobj()
        unpacked = z.decompress(data, MAX_MEMBER + 1) + z.flush()
        if not z.eof or z.unused_data or z.unconsumed_tail: raise ArchiveUnverified("incomplete compressed member")
    except (ValueError, zlib.error) as exc: raise ArchiveUnverified("script/DLL compressed payload unverified") from exc
    if len(unpacked) > MAX_MEMBER or (expected is not None and len(unpacked) != expected): raise ArchiveUnverified("compressed member length mismatch")
    return unpacked
def bsa_member_data(file, entry, total):
    packed = entry["length"]
    return _member(file, entry["offset"], packed & 0x3fffffff, total, bool(entry["flags"] & 4) ^ bool(packed & 0x40000000), bsa=True, embedded=bool(entry["flags"] & 0x100), version=entry["version"])
def bsa_inventory(path):
    path = Path(path)
    total = path.stat().st_size
    with path.open("rb") as file:
        magic, version, offset, flags, folders, count, _, name_bytes, _ = struct.unpack("<4s8I", _read(file, 0, 36, total))
        if magic != b"BSA\x00" or version not in (104, 105) or flags & 3 != 3 or folders > MAX_INDEX or count > MAX_INDEX:
            raise ArchiveUnverified("unsupported BSA header/name flags")
        if name_bytes > MAX_MEMBER: raise ArchiveUnverified("BSA file-name table too large")
        rec_sz = 24 if version == 105 else 16
        ftable = _read(file, offset, folders * rec_sz, total)
        counts = [struct.unpack_from("<I", ftable, i * rec_sz + 8)[0] for i in range(folders)]
        if sum(counts) != count: raise ArchiveUnverified("BSA folder/file counts disagree")
        pos, entries = offset + folders * rec_sz, []
        for number in counts:
            if (length := _read(file, pos, 1, total)[0]) > 254: raise ArchiveUnverified("BSA folder-name length invalid")
            try: directory = _read(file, pos + 1, length, total).rstrip(b"\0").decode("utf-8")
            except UnicodeDecodeError as exc: raise ArchiveUnverified("invalid folder encoding") from exc
            pos += 1 + length
            for _ in range(number):
                _h, plen, loc = struct.unpack("<QII", _read(file, pos, 16, total))
                pos += 16
                if loc + (plen & 0x3fffffff) > total: raise ArchiveUnverified("BSA member out of bounds")
                entries.append((directory, plen, loc))
        raw_names, names, cursor = _read(file, pos, name_bytes, total), [], 0
        for index in range(count):
            if (term := raw_names.find(b"\0", cursor)) <= cursor: raise ArchiveUnverified(f"BSA filename table truncated or empty at member {index}")
            names.append(raw_names[cursor:term])
            cursor = term + 1
        rows = []
        for name, (folder, length, loc) in zip(names, entries):
            if not name: raise ArchiveUnverified("empty BSA member name")
            rows.append({"name": ((folder + "/" if folder else "") + name.decode("utf-8", "replace")).replace("\\", "/"), "length": length, "offset": loc, "flags": flags, "version": version})
        return BSAInventory(rows, raw_names[cursor:])
def _bsa(file, total, target):
    inv = bsa_inventory(file.name)
    if _matches(inv.remainder, target): return "ARCHIVE_FILENAME_REFERENCE"
    for entry in inv:
        if _matches(entry["name"].encode("utf-8", "replace"), target): return "ARCHIVE_FILENAME_REFERENCE"
        if entry["name"].casefold().endswith((".pex", ".dll")):
            try: data = bsa_member_data(file, entry, total)
            except ArchiveUnverified: return "ARCHIVE_SCRIPT_DLL_REFERENCE"
            if _matches(data, target): return "ARCHIVE_SCRIPT_DLL_REFERENCE"
    return None
def _ba2(file, total, target):
    magic, version, kind, count, names_at = struct.unpack("<4sI4sIQ", _read(file, 0, 24, total))
    if magic != b"BTDX" or kind != b"GNRL" or not 1 <= version <= 8 or count > MAX_INDEX: raise ArchiveUnverified("unsupported BA2 header/version/type")
    recs, at = _read(file, 24, count * 36, total), names_at
    for i in range(count):
        length = struct.unpack_from("<H", _read(file, at, 2, total))[0]
        if not 0 < length < 2048: raise ArchiveUnverified("BA2 filename invalid")
        raw = _read(file, at + 2, length, total)
        at += 2 + length
        if _matches(raw, target): return "ARCHIVE_FILENAME_REFERENCE"
        if raw.decode("utf-8", "replace").lower().endswith((".pex", ".dll")):
            offset, = struct.unpack_from("<Q", recs, i * 36 + 16)
            packed, unpacked = struct.unpack_from("<II", recs, i * 36 + 24)
            if unpacked > MAX_MEMBER: raise ArchiveUnverified("BA2 script/DLL too large")
            if len(data := _member(file, offset, packed or unpacked, total, compressed=bool(packed))) != unpacked: raise ArchiveUnverified("BA2 unpacked size mismatch")
            if _matches(data, target): return "ARCHIVE_SCRIPT_DLL_REFERENCE"
    return None
def archive_reference(path, plugin_name):
    try:
        path = Path(path)
        total = path.stat().st_size
        with path.open("rb") as file:
            if (magic := file.read(4)) == b"BSA\x00": return _bsa(file, total, plugin_name)
            if magic == b"BTDX": return _ba2(file, total, plugin_name)
            raise ArchiveUnverified("unknown archive signature")
    except (ArchiveUnverified, OSError, ValueError, struct.error): return "ARCHIVE_UNVERIFIED"
