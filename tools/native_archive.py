"""Read-only, bounded streaming verifier for exactly the native generator's archive recipe.

This module proves that one existing file is byte-for-byte the ZIP that
`tools/generation_package.py` `stream_package` writes: ZIP_STORED only, members in sorted order,
fixed 1980-01-01 timestamps, `create_system=0` / `external_attr=0x20`, no ZIP64, no split disks,
no comment, no extras, no data descriptors, no directories, no encryption and no compression.
It reads only: nothing is installed, extracted, written, executed, fetched or measured, and no model
or API is called. Every read is charged to the caller's shared byte budget and bounded by the
caller's deadline.

This is not a Havok semantic validator, not a general archive checker, and not rights, format or
runtime admission. A PASS here says only that these bytes are that producer's framing and that the
member bytes match the given inventory.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import stat
import struct
import zlib
from pathlib import Path

# The producer's fixed bounds (tools/generation_package.py), repeated here so this verifier never
# admits a larger archive than that producer could ever have written.
MIN_MEMBERS, MAX_MEMBERS = 1, 4096
MAX_MEMBER_BYTES = 1 << 30
MAX_ARCHIVE_BYTES = MAX_MEMBER_BYTES + (4 << 20)
MAX_CENTRAL_BYTES = 4 << 20
CHUNK = 1 << 20

EOCD_SIZE, CENTRAL_HEADER_SIZE, LOCAL_HEADER_SIZE = 22, 46, 30
EOCD_SIGNATURE = b"PK\x05\x06"
CENTRAL_SIGNATURE = b"PK\x01\x02"
LOCAL_SIGNATURE = b"PK\x03\x04"
EOCD_FORMAT = "<4s4H2LH"
CENTRAL_FORMAT = "<4s6H3L5H2L"
LOCAL_FORMAT = "<4s5H3L2H"
STORED = 0
UTF8_FLAG = 0x800
PRODUCER_VERSION = 20  # version made by and version needed for a non-ZIP64 stored member
PRODUCER_DOS_TIME, PRODUCER_DOS_DATE = 0, 33  # 1980-01-01 00:00:00, the producer's fixed stamp
PRODUCER_EXTERNAL_ATTR = 0x20
HEX64 = re.compile(r"[0-9a-f]{64}")


def fail(api, code: str, detail: str):
    raise api.ModopsError("NATIVE_ARCHIVE_" + code, detail)


def _refuse(exc) -> str:
    return getattr(exc, "code", type(exc).__name__) + ": " + str(exc)


def _identity(st) -> tuple:
    return (st.st_dev, st.st_ino, st.st_size, st.st_nlink)


def _stamp(st) -> tuple:
    return (st.st_mtime_ns, st.st_ctime_ns)


def _name_bytes(api, name: str) -> bytes:
    try:
        return name.encode("utf-8")
    except UnicodeEncodeError:
        fail(api, "NAME", f"member {name[:120]!r} cannot be encoded as UTF-8 archive name bytes")


def _finite_deadline(api, deadline):
    if type(deadline) not in (int, float):
        fail(api, "ARGUMENT", "deadline is not a finite positive monotonic number")
    try:
        finite = math.isfinite(deadline) and deadline > 0
    except OverflowError:
        finite = False
    if not finite:
        fail(api, "ARGUMENT", "deadline is not a finite positive monotonic number")


def _check_arguments(api, expected, expected_size, expected_sha256, budget, deadline) -> int:
    """Strict types and fixed bounds before anything is opened. `bool` is never accepted as an int."""
    if type(expected) is not dict or not MIN_MEMBERS <= len(expected) <= MAX_MEMBERS:
        fail(api, "LIMIT", "member inventory is not a dict of 1..4096 entries")
    total = 0
    for name, pair in expected.items():
        if type(name) is not str:
            fail(api, "MEMBER", "a member name is not a string")
        if type(pair) is not list or len(pair) != 2:
            fail(api, "MEMBER", f"{name[:120]!r} is not a [size, sha256] inventory pair")
        size, digest = pair
        if type(size) is not int or size < 0 or size > MAX_MEMBER_BYTES:
            fail(api, "MEMBER", f"{name[:120]!r} size is not an integer within the fixed member bound")
        if type(digest) is not str or not HEX64.fullmatch(digest):
            fail(api, "MEMBER", f"{name[:120]!r} SHA256 is not lowercase 64-hex")
        total += size
    if total > MAX_MEMBER_BYTES:
        fail(api, "LIMIT", f"{total} member bytes exceed the fixed {MAX_MEMBER_BYTES} byte bound")
    if type(expected_size) is not int or not EOCD_SIZE <= expected_size <= MAX_ARCHIVE_BYTES:
        fail(api, "LIMIT", f"archive size is not an integer within {EOCD_SIZE}..{MAX_ARCHIVE_BYTES}")
    smallest = EOCD_SIZE + sum(LOCAL_HEADER_SIZE + CENTRAL_HEADER_SIZE + 2 * len(_name_bytes(api, name)) + pair[0]
                               for name, pair in expected.items())
    if expected_size < smallest:
        fail(api, "LIMIT", f"{expected_size} bytes cannot hold {len(expected)} records, their names and "
                           f"{total} member bytes; the smallest archive of this inventory is {smallest}")
    if type(expected_sha256) is not str or not HEX64.fullmatch(expected_sha256):
        fail(api, "ARGUMENT", "expected archive SHA256 is not lowercase 64-hex")
    if type(budget) is not list or len(budget) != 1 or type(budget[0]) is not int or budget[0] < 0:
        fail(api, "ARGUMENT", "byte budget is not one non-negative integer cell")
    _finite_deadline(api, deadline)
    return total


def _check_names(api, expected):
    """Canonical archive paths only, and no two members that Windows would store under one name."""
    members = {}
    for name in expected:
        try:
            parts = api.ni_member(name, "native archive member")
        except api.ModopsError as exc:
            fail(api, "NAME", f"member {name[:120]!r} is not a plain archive path ({_refuse(exc)})")
        if not parts or "/".join(parts) != name:
            fail(api, "NAME", f"member {name[:120]!r} is not a canonical forward-slash relative path")
        members[name] = parts
    try:
        api.ni_layout([(parts, False) for parts in members.values()], "native archive members")
    except api.ModopsError as exc:
        fail(api, "NAME", f"members are not distinct on Windows ({_refuse(exc)})")
    return members


def _open_source(api, path: Path, expected_size: int) -> tuple:
    """One plain single-link regular file, opened once and re-bound to the same handle identity."""
    try:
        before = os.lstat(path)
    except OSError as exc:
        fail(api, "UNREADABLE", f"archive cannot be inspected ({type(exc).__name__})")
    if api._acq_is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        fail(api, "UNSAFE", "archive is a link, a reparse point, not a regular file or has more than one link")
    if before.st_size != expected_size or before.st_size > MAX_ARCHIVE_BYTES:
        fail(api, "SIZE", f"archive is {before.st_size} bytes, not the expected {expected_size} bytes")
    try:
        handle = open(path, "rb")
    except OSError as exc:
        fail(api, "UNREADABLE", f"archive cannot be opened ({type(exc).__name__})")
    try:
        opened = os.fstat(handle.fileno())
    except OSError as exc:
        handle.close()
        fail(api, "UNREADABLE", f"opened archive cannot be inspected ({type(exc).__name__})")
    if _identity(opened) != _identity(before) or _stamp(opened) != _stamp(before):
        handle.close()
        fail(api, "DRIFT", "archive identity, size or timestamps changed between the path check and the open")
    return handle, before


def _read(api, handle, budget, deadline, length: int, what: str) -> bytes:
    """Charge the exact requested length to the shared budget before reading it; a short read fails closed."""
    if length <= 0:
        fail(api, "ARGUMENT", f"asked to read {length} bytes of {what}")
    if budget[0] < length:
        fail(api, "BUDGET", f"byte budget is exhausted before reading {length} bytes of {what}")
    api.tm_deadline_check(deadline)
    budget[0] -= length
    data = handle.read(length)
    if len(data) != length:
        fail(api, "TRUNCATED", f"{what} ended after {len(data)} of {length} bytes")
    return data


def _hash_archive(api, handle, size: int, budget, deadline) -> str:
    handle.seek(0)
    hashed, left = hashlib.sha256(), size
    while left:
        block = _read(api, handle, budget, deadline, min(CHUNK, left), "archive bytes")
        hashed.update(block)
        left -= len(block)
    return hashed.hexdigest()


def _read_eocd(api, handle, size: int, count: int, budget, deadline) -> tuple:
    """The exact end-of-central-directory record at size-22: no comment, no split disks, no ZIP64, no trailing junk."""
    handle.seek(size - EOCD_SIZE)
    raw = _read(api, handle, budget, deadline, EOCD_SIZE, "end of central directory record")
    sig, disk, cd_disk, count_disk, records, cd_size, cd_offset, comment_len = struct.unpack(EOCD_FORMAT, raw)
    if sig != EOCD_SIGNATURE:
        fail(api, "LAYOUT", "no end-of-central-directory record at the exact end of the archive")
    if disk or cd_disk:
        fail(api, "LAYOUT", "archive spans more than one disk")
    if records != count or count_disk != records:
        fail(api, "LAYOUT", f"archive declares {records} central records on disk {count_disk}, not the expected {count}")
    if comment_len:
        fail(api, "LAYOUT", "archive carries an end-of-central-directory comment")
    if not 0 < cd_size <= MAX_CENTRAL_BYTES:
        fail(api, "LIMIT", f"central directory is {cd_size} bytes, outside 1..{MAX_CENTRAL_BYTES}")
    if cd_offset + cd_size != size - EOCD_SIZE:
        fail(api, "LAYOUT", "central directory is not the last record before the end-of-central-directory record "
                            "(a ZIP64 record, a prefix or trailing bytes follow it)")
    if cd_offset < LOCAL_HEADER_SIZE:
        fail(api, "LAYOUT", f"central directory starts at {cd_offset}, before any local member record")
    return cd_offset, cd_size


def _decode_name(api, raw: bytes, start: int, length: int, flags: int, want: str) -> str:
    """Strict decoding: the UTF-8 flag is set exactly when the producer had to set it, otherwise ASCII only."""
    text = raw[start:start + length]
    if flags & UTF8_FLAG:
        if text.isascii():
            fail(api, "NAME", f"member {want[:120]!r} sets the UTF-8 name flag for an ASCII name")
        try:
            name = text.decode("utf-8")
        except UnicodeDecodeError:
            fail(api, "NAME", f"member name at {start} is not valid UTF-8")
    else:
        try:
            name = text.decode("ascii")
        except UnicodeDecodeError:
            fail(api, "NAME", f"member name at {start} is not ASCII and does not set the UTF-8 name flag")
    if name != want:
        fail(api, "MEMBER", f"central record at {start} names {name[:120]!r}, not the expected member {want[:120]!r}")
    try:
        parts = api.ni_member(name, "native archive member")
    except api.ModopsError as exc:
        fail(api, "NAME", f"member {name[:120]!r} is not a plain archive path ({_refuse(exc)})")
    if not parts or "/".join(parts) != name:
        fail(api, "NAME", f"member {name[:120]!r} is not a canonical forward-slash relative path")
    return name


def _read_central(api, handle, cd_offset: int, cd_size: int, count: int, ordered, expected, budget, deadline) -> list:
    """Parse the admitted central records by hand; nothing outside them is handed to an archive parser."""
    handle.seek(cd_offset)
    raw = _read(api, handle, budget, deadline, cd_size, "central directory")
    pos, records = 0, []
    for index in range(count):
        want = ordered[index]
        if pos + CENTRAL_HEADER_SIZE > len(raw):
            fail(api, "CENTRAL", f"central header of {want[:120]!r} is truncated")
        (sig, made_by, needed, flags, method, mtime, mdate, crc, comp, uncomp, name_len, extra_len, comment_len,
         disk, internal, external, offset) = struct.unpack_from(CENTRAL_FORMAT, raw, pos)
        if sig != CENTRAL_SIGNATURE:
            fail(api, "CENTRAL", f"central record of {want[:120]!r} is not a central directory header")
        if (made_by != PRODUCER_VERSION or needed != PRODUCER_VERSION or flags not in (0, UTF8_FLAG)
                or method != STORED or mtime != PRODUCER_DOS_TIME or mdate != PRODUCER_DOS_DATE
                or comp != uncomp or extra_len or comment_len or disk or internal
                or external != PRODUCER_EXTERNAL_ATTR):
            fail(api, "FRAMING", f"central record of {want[:120]!r} differs from the native producer recipe "
                                 "(encryption, a data descriptor, compression, an unknown flag, an extra field, "
                                 "a comment, a directory or foreign attributes)")
        if uncomp != expected[want][0] or uncomp > MAX_MEMBER_BYTES:
            fail(api, "MEMBER", f"central record of {want[:120]!r} declares {uncomp} bytes, not the expected "
                                f"{expected[want][0]}")
        name_start = pos + CENTRAL_HEADER_SIZE
        name = _decode_name(api, raw, name_start, name_len, flags, want)
        if offset >= cd_offset or offset + LOCAL_HEADER_SIZE + name_len + uncomp > cd_offset:
            fail(api, "LAYOUT", f"local record of {want[:120]!r} at {offset} is outside the proven member region")
        records.append((name, offset, name_len, uncomp, crc, flags))
        pos = name_start + name_len + extra_len + comment_len
    if pos != len(raw):
        fail(api, "CENTRAL", f"central directory holds {pos} parsed bytes, not its declared {len(raw)} bytes")
    return records


def _verify_members(api, handle, records, cd_offset: int, expected, budget, deadline) -> dict:
    """Local records must be contiguous from offset 0 and end exactly at the central directory."""
    members, position = {}, 0
    for name, offset, name_len, size, crc, flags in records:
        api.tm_deadline_check(deadline)
        if offset != position:
            fail(api, "LAYOUT", f"local record of {name[:120]!r} is at {offset}, not after the previous member "
                                f"at {position}; local records must be contiguous and non-overlapping")
        handle.seek(offset)
        raw = _read(api, handle, budget, deadline, LOCAL_HEADER_SIZE + name_len, f"local record of {name[:120]!r}")
        (sig, needed, local_flags, method, mtime, mdate, local_crc, comp, uncomp, local_name_len,
         extra_len) = struct.unpack(LOCAL_FORMAT, raw[:LOCAL_HEADER_SIZE])
        if (sig != LOCAL_SIGNATURE or needed != PRODUCER_VERSION or local_flags != flags or method != STORED
                or mtime != PRODUCER_DOS_TIME or mdate != PRODUCER_DOS_DATE or local_crc != crc or comp != size
                or uncomp != size or local_name_len != name_len or extra_len
                or raw[LOCAL_HEADER_SIZE:] != name.encode("utf-8" if flags & UTF8_FLAG else "ascii")):
            fail(api, "FRAMING", f"local record of {name[:120]!r} disagrees with its central record or with the "
                                 "native producer recipe")
        hashed, running, left = hashlib.sha256(), 0, size
        while left:
            block = _read(api, handle, budget, deadline, min(CHUNK, left), f"member payload of {name[:120]!r}")
            hashed.update(block)
            running = zlib.crc32(block, running)
            left -= len(block)
        if running != crc:
            fail(api, "MEMBER", f"member {name[:120]!r} has CRC32 {running}, not the recorded {crc}")
        digest = hashed.hexdigest()
        if digest != expected[name][1]:
            fail(api, "MEMBER", f"member {name[:120]!r} has SHA256 {digest}, not the expected {expected[name][1]}")
        members[name] = [size, digest]
        position = offset + LOCAL_HEADER_SIZE + name_len + size
    if position != cd_offset:
        fail(api, "LAYOUT", f"member records end at {position}, not exactly at the central directory {cd_offset}")
    return members


def _recheck_source(api, handle, path: Path, before) -> None:
    try:
        after_handle, after_path = os.fstat(handle.fileno()), os.lstat(path)
    except OSError as exc:
        fail(api, "DRIFT", f"archive cannot be re-inspected after the proof ({type(exc).__name__})")
    if _identity(after_handle) != _identity(before) or _identity(after_path) != _identity(before):
        fail(api, "DRIFT", "archive identity, link count or size changed during the proof")
    if _stamp(after_handle) != _stamp(before) or _stamp(after_path) != _stamp(before):
        fail(api, "DRIFT", "archive modification or creation timestamps changed during the proof")
    if api._acq_is_link(after_path) or not stat.S_ISREG(after_path.st_mode):
        fail(api, "DRIFT", "archive path is no longer a plain regular file")


def verify_file_digest(api, path: Path, size: int, digest: str, budget: list, deadline: float, *, cap: int) -> None:
    """A bounded identity-stable byte binding only; no archive/format claim.

    Used for the separately typed native execution-evidence replay set. Ordinary
    small-artifact Reader limits remain unchanged.
    """
    if (not isinstance(path, Path) or type(size) is not int or type(cap) is not int
            or not 0 <= size <= cap <= MAX_ARCHIVE_BYTES or not isinstance(digest, str) or not HEX64.fullmatch(digest)
            or type(budget) is not list or len(budget) != 1 or type(budget[0]) is not int or budget[0] < 0):
        fail(api, "ARGUMENT", "malformed bounded native evidence binding")
    _finite_deadline(api, deadline)
    api.tm_deadline_check(deadline)
    pins = api.tm_plain_chain(path.parent)
    api.tm_check_pins(pins)
    handle, before = _open_source(api, path, size)
    try:
        if _hash_archive(api, handle, size, budget, deadline) != digest:
            fail(api, "DIGEST", "native evidence digest changed")
        _recheck_source(api, handle, path, before)
    finally:
        handle.close()
    api.tm_check_pins(pins)


def verify(api, path: Path, expected: dict, expected_size: int, expected_sha256: str,
          budget: list, deadline: float) -> dict:
    """Prove one file is exactly the producer's native archive of `expected`.

    `expected` maps a canonical member path to [size, lowercase sha256] and is never mutated; the
    returned members are a fresh dict that equals it. `budget` is the caller's shared one-cell byte
    budget and is charged for every read before it happens: the whole archive once for the digest,
    then the central directory, every local record and every member payload again. The caller must
    therefore supply at least `2 * expected_size + 22 + cd_size + sum(30 + len(name))` bytes.
    """
    _check_arguments(api, expected, expected_size, expected_sha256, budget, deadline)
    if not isinstance(path, Path):
        fail(api, "ARGUMENT", "archive path is not a Path")
    _check_names(api, expected)
    ordered = sorted(expected)
    pins = api.tm_plain_chain(path.parent)
    api.tm_check_pins(pins)
    handle, before = _open_source(api, path, expected_size)
    try:
        digest = _hash_archive(api, handle, expected_size, budget, deadline)
        if digest != expected_sha256:
            fail(api, "DIGEST", f"archive SHA256 is {digest}, not the expected {expected_sha256}")
        cd_offset, cd_size = _read_eocd(api, handle, expected_size, len(expected), budget, deadline)
        records = _read_central(api, handle, cd_offset, cd_size, len(expected), ordered, expected, budget, deadline)
        members = _verify_members(api, handle, records, cd_offset, expected, budget, deadline)
        _recheck_source(api, handle, path, before)
    finally:
        handle.close()
    api.tm_check_pins(pins)
    if members != expected:
        fail(api, "MEMBER", "the proven members differ from the expected inventory")
    return {"bytes": expected_size, "sha256": expected_sha256, "members": members}
