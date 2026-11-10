"""Fail-closed installed BSA/BA2 member inspection for FormID compaction.

No extraction or writes. Known BSA(v104) and BA2(GNRL) tables are read
in place; compressed .pex/.dll members that cannot be decoded block.
Unknown archive variants are never treated as proof of absence.
"""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

MAX_MEMBER = 128 << 20
MAX_INDEX = 1_000_000


class ArchiveUnverified(ValueError):
    pass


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


def _member(file, at, size, total, compressed, bsa=False, embedded=False):
    raw = _read(file, at, size, total)
    if embedded:
        if not raw:
            raise ArchiveUnverified("empty embedded-name payload")
        count = raw[0] + 1
        if count > len(raw):
            raise ArchiveUnverified("bad embedded filename")
        raw = raw[count:]
    if compressed:
        expected = None
        if bsa:
            if len(raw) < 4:
                raise ArchiveUnverified("missing BSA unpacked size")
            expected = struct.unpack_from("<I", raw)[0]
            raw = raw[4:]
        try:
            decompressor = zlib.decompressobj()
            inflated = decompressor.decompress(raw, MAX_MEMBER + 1)
            inflated += decompressor.flush()
        except zlib.error as exc:
            # SSE BSA/BA2 may use LZ4, but no stdlib decoder is available.
            raise ArchiveUnverified("compressed script/DLL requires unsupported decoder") from exc
        if not decompressor.eof or decompressor.unused_data or len(inflated) > MAX_MEMBER:
            raise ArchiveUnverified("script/DLL compressed payload unverified")
        if expected is not None and len(inflated) != expected:
            raise ArchiveUnverified("BSA member unpacked size mismatch")
        return inflated
    return raw


def _bsa(file, total, target):
    header = _read(file, 0, 36, total)
    magic, version, folder_offset, flags, folders, files, _, _, _ = struct.unpack(
        "<4s8I", header)
    if magic != b"BSA\x00" or version != 104 or folders > MAX_INDEX or files > MAX_INDEX:
        raise ArchiveUnverified("unsupported BSA header/version")
    # v104 folder records: hash u64, count u32, offset u32.
    position = folder_offset
    metadata = []
    for index in range(folders):
        raw = _read(file, position + 16 * index, 16, total)
        _, count, location = struct.unpack("<QII", raw)
        if count > MAX_INDEX:
            raise ArchiveUnverified("oversized BSA folder")
        metadata.append((count, location))
    files_seen = []
    position += folders * 16
    for count, location in metadata:
        length = _read(file, position, 1, total)[0]
        if length < 1 or length > 254:
            raise ArchiveUnverified("bad BSA folder-name size")
        _read(file, position + 1, length, total)
        position += length + 1
        for _ in range(count):
            raw = _read(file, position, 16, total)
            _, packed_size, offset = struct.unpack("<QII", raw)
            files_seen.append((packed_size, offset))
            position += 16
    if len(files_seen) != files:
        raise ArchiveUnverified("BSA file-count mismatch")
    # Filename table: the number of null-terminated file names is exact.
    for packed_size, offset in files_seen:
        name_bytes = bytearray()
        while len(name_bytes) < 1024:
            byte = _read(file, position, 1, total)
            position += 1
            if byte == b"\x00":
                break
            name_bytes.extend(byte)
        else:
            raise ArchiveUnverified("BSA filename unbounded")
        name = bytes(name_bytes).decode("utf-8", "replace")
        if _matches(name.encode("utf-8", "replace"), target):
            return "ARCHIVE_FILENAME_REFERENCE"
        if name.casefold().endswith((".pex", ".dll")):
            size = packed_size & 0x3fffffff
            compressed = bool(flags & 0x4) ^ bool(packed_size & 0x40000000)
            content = _member(file, offset, size, total, compressed, bsa=True,
                              embedded=bool(flags & 0x100))
            if _matches(content, target):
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
