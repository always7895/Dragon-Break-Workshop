"""Read-only SSE v105 BSA reference inspection, with Oldrim v104 fallback.

BSA v104 is an Oldrim format. Skyrim Special Edition uses v105 with
24-byte folder records and LZ4 compressed members. Fallout BA2 is isolated.
Unknown/opaque member layouts fail closed, never proving safe compaction.
"""
from __future__ import annotations

import re
import struct
import zlib
from modops_lz4 import _lz4_decode
from pathlib import Path

MAX_MEMBER = 128 << 20
MAX_INDEX = 1_000_000


class ArchiveUnverified(ValueError):
    pass


class BSAInventory(list):
    """Validated named members and *all* residual filename-table bytes."""
    def __init__(self, rows, remainder):
        super().__init__(rows)
        self.remainder = remainder


def _read(file, at, size, total):
    if size < 0 or at < 0 or at + size > total or size > MAX_MEMBER:
        raise ArchiveUnverified("archive range invalid or oversized")
    file.seek(at)
    raw = file.read(size)
    if len(raw) != size:
        raise ArchiveUnverified("archive read incomplete")
    return raw


def _matches(raw, name):
    try:
        ansi = re.compile(re.escape(name.encode("utf-8")), re.I)
        wide = re.compile(re.escape(name.encode("utf-16le")), re.I)
    except UnicodeError as exc:
        raise ArchiveUnverified("unverifiable filename encoding") from exc
    return bool(ansi.search(raw) or wide.search(raw))


def _member(file, at, size, total, compressed, bsa=False, embedded=False,
            version=104):
    data = _read(file, at, size, total)
    if embedded:
        if not data or 1 + data[0] > len(data):
            raise ArchiveUnverified("truncated embedded BSA filename")
        data = data[1 + data[0]:]
    if not compressed:
        return data
    expected = None
    if bsa:
        if len(data) < 4:
            raise ArchiveUnverified("compressed BSA member lacks length")
        expected = struct.unpack_from("<I", data)[0]
        if expected > MAX_MEMBER:
            raise ArchiveUnverified("compressed BSA member too large")
        data = data[4:]
    try:
        if bsa and version == 105:
            return _lz4_decode(data, expected)
        z = zlib.decompressobj()
        unpacked = z.decompress(data, MAX_MEMBER + 1) + z.flush()
        if not z.eof or z.unused_data or z.unconsumed_tail:
            raise ArchiveUnverified("incomplete compressed member")
    except (ValueError, zlib.error) as exc:
        raise ArchiveUnverified("script/DLL compressed payload unverified") from exc
    if len(unpacked) > MAX_MEMBER or (expected is not None and len(unpacked) != expected):
        raise ArchiveUnverified("compressed member length mismatch")
    return unpacked


def bsa_inventory(path):
    """Return validated v104/v105 BSA resource descriptors, no extraction."""
    path = Path(path)
    total = path.stat().st_size
    with path.open("rb") as file:
        header = _read(file, 0, 36, total)
        magic, version, offset, flags, folders, count, _, name_bytes, _ = (
            struct.unpack("<4s8I", header))
        if (magic != b"BSA\x00" or version not in (104, 105) or
                flags & 3 != 3 or folders > MAX_INDEX or count > MAX_INDEX):
            raise ArchiveUnverified("unsupported BSA header/name flags")
        if name_bytes > MAX_MEMBER:
            raise ArchiveUnverified("BSA file-name table too large")
        # v105 stores Q hash, I count, I padding, Q offset.
        record_size = 24 if version == 105 else 16
        folder_table = _read(file, offset, folders * record_size, total)
        counts = [struct.unpack_from("<I", folder_table, i * record_size + 8)[0]
                  for i in range(folders)]
        if sum(counts) != count:
            raise ArchiveUnverified("BSA folder/file counts disagree")
        position = offset + folders * record_size
        entries = []
        for number in counts:
            length = _read(file, position, 1, total)[0]
            position += 1
            if length > 254:
                raise ArchiveUnverified("BSA folder-name length invalid")
            folder_name = _read(file, position, length, total).rstrip(b"\0")
            position += length
            try:
                directory = folder_name.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ArchiveUnverified("invalid folder encoding") from exc
            for _ in range(number):
                _hash, packed_length, location = struct.unpack(
                    "<QII", _read(file, position, 16, total))
                position += 16
                member_length = packed_length & 0x3fffffff
                if location + member_length > total:
                    raise ArchiveUnverified("BSA member out of bounds")
                entries.append((directory, packed_length, location))
        raw_names = _read(file, position, name_bytes, total)
        names, cursor = [], 0
        for index in range(count):
            terminator = raw_names.find(b"\0", cursor)
            if terminator <= cursor:
                raise ArchiveUnverified(
                    f"BSA filename table truncated or empty at member {index}")
            names.append(raw_names[cursor:terminator])
            cursor = terminator + 1
        # v105 archives can contain padding or stale names after the counted
        # members. Keep the bytes and scan for references; never ignore them.
        remainder = raw_names[cursor:]
        inventory = []
        for name, (folder, length, location) in zip(names, entries):
            if not name:
                raise ArchiveUnverified("empty BSA member name")
            rel = (folder + "/" if folder else "") + name.decode("utf-8", "replace")
            inventory.append({"name": rel.replace("\\", "/"),
                              "length": length, "offset": location,
                              "flags": flags, "version": version})
        return BSAInventory(inventory, remainder)


def _bsa(file, total, target):
    """Metadata is validated once; compressed PEX/DLL contents are decoded."""
    inventory = bsa_inventory(file.name)
    if _matches(inventory.remainder, target):
        return "ARCHIVE_FILENAME_REFERENCE"
    for entry in inventory:
        name = entry["name"]
        if _matches(name.encode("utf-8", "replace"), target):
            return "ARCHIVE_FILENAME_REFERENCE"
        if name.casefold().endswith((".pex", ".dll")):
            length = entry["length"]
            compressed = bool(entry["flags"] & 4) ^ bool(length & 0x40000000)
            try:
                data = _member(file, entry["offset"], length & 0x3fffffff, total,
                               compressed, bsa=True,
                               embedded=bool(entry["flags"] & 0x100),
                               version=entry["version"])
            except ArchiveUnverified:
                return "ARCHIVE_SCRIPT_DLL_REFERENCE"  # opaque member blocks
            if _matches(data, target):
                return "ARCHIVE_SCRIPT_DLL_REFERENCE"
    return None


def _ba2(file, total, target):
    data = _read(file, 0, 24, total)
    magic, version, kind, count, names_at = struct.unpack("<4sI4sIQ", data)
    if magic != b"BTDX" or kind != b"GNRL" or not 1 <= version <= 8 or count > MAX_INDEX:
        raise ArchiveUnverified("unsupported BA2 header/version/type")
    record_data = _read(file, 24, count * 36, total)
    at = names_at
    for i in range(count):
        length = struct.unpack_from("<H", _read(file, at, 2, total))[0]
        at += 2
        if not 0 < length < 2048:
            raise ArchiveUnverified("BA2 filename invalid")
        raw = _read(file, at, length, total)
        at += length
        if _matches(raw, target):
            return "ARCHIVE_FILENAME_REFERENCE"
        name = raw.decode("utf-8", "replace")
        if name.lower().endswith((".pex", ".dll")):
            record = record_data[i * 36:(i + 1) * 36]
            offset = struct.unpack_from("<Q", record, 16)[0]
            packed, unpacked = struct.unpack_from("<II", record, 24)
            if unpacked > MAX_MEMBER:
                raise ArchiveUnverified("BA2 script/DLL too large")
            data = _member(file, offset, packed if packed else unpacked, total,
                           compressed=bool(packed))
            if len(data) != unpacked:
                raise ArchiveUnverified("BA2 unpacked size mismatch")
            if _matches(data, target):
                return "ARCHIVE_SCRIPT_DLL_REFERENCE"
    return None


def archive_reference(path, plugin_name):
    try:
        path = Path(path)
        total = path.stat().st_size
        with path.open("rb") as file:
            magic = file.read(4)
            if magic == b"BSA\x00":
                return _bsa(file, total, plugin_name)
            if magic == b"BTDX":
                return _ba2(file, total, plugin_name)
            raise ArchiveUnverified("unknown archive signature")
    except (ArchiveUnverified, OSError, ValueError, struct.error):
        return "ARCHIVE_UNVERIFIED"
