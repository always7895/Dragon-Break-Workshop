"""Bounded standard-library codec for plugin string tables and the BSA containers that may hold them.

Data only: this module reads bytes and builds bytes. It never starts a game, plugin tool or native program, never
writes a file and never rewrites a plugin, script, font, DLL or save.

Supported:
  * STRINGS / DLSTRINGS / ILSTRINGS tables (UESP "String Table File Format"): strict parse, byte-exact rebuild of
    only the requested ids, reparse proof.
  * Read-only BSA v104 (zlib) and v105 (LZ4 frame) indexing and selected-member extraction (UESP "Skyrim Mod:Archive
    File Format"; compression flag 0x4, per-file toggle 0x40000000, embedded names, size including the embedded name and
    the uncompressed-size field, as confirmed in TES5Edit wbBSArchive.pas).
  * LZ4 block (lz4_Block_format) and frame (lz4_Frame_format 1.6.4) decoding with XXH32 header, block and content
    checksums (xxhash_spec XXH32).

Not supported, always refused with a CodecError and never guessed: BSA v103/v10x other than 104/105, Xbox (big-endian)
and XMem archives, archives without directory or file names, unknown flag bits, LZ4 dictionaries, legacy and skippable
frames, concatenated frames, trailing bytes, offsets or sizes that do not fit, duplicate or unsafe names, root-level
members, non-ASCII names, and string tables whose directory, data size, ids, terminators or coverage are inconsistent.
Exact shared file-data spans (same offset, stored size and compression) are accepted; every other overlap is refused.

BSA lookup identity is verified, not trusted from the name tables alone: the stored folder offset must be the folder's name
block start plus the file-name-block length (wbBSArchive.pas), every folder hash and file hash must equal the TES5 hash
recomputed from the stored name (wbHash.pas _TES4, unsigned bytes; ASCII names only), and folder hashes, and the file
hashes of one folder, must be strictly ascending as unsigned 64-bit values, so colliding hashes are refused as ambiguous.

String encodings: the explicit choice "utf-8" decodes every string as strict UTF-8; "windows-1252" decodes each string as
strict UTF-8 first and as Windows-1252 only when that string is not valid UTF-8 (the game's per-string rule). A string that
neither rule can decode is refused, never dropped. Rebuilt tables are entirely UTF-8: every untouched string keeps its
decoded value and is written in canonical UTF-8.
"""
from __future__ import annotations

import hashlib
import re
import struct
import zlib

CODEC_ID = "modops.localization-binary.v1"
FORMAT = "skyrim-string-table.v1"

TABLE_LIMIT = 16 << 20          # raw bytes of one string table
MEMBER_LIMIT = 16 << 20         # stored (packed) bytes of one extracted archive member
AGGREGATE_LIMIT = 64 << 20      # all extracted table bytes of one run
MAX_MEMBERS = 256               # extracted members of one run
MAX_STRINGS = 200000            # directory entries of one table
MAX_STRING_BYTES = 1 << 20      # one string, without its terminator
META_LIMIT = 96 << 20           # BSA header, folder records, file records and name blocks
MAX_FOLDERS = 200000
MAX_FILES = 1000000
MAX_NAME_BLOCK = 32 << 20
CHUNK = 1 << 20

KINDS = {"strings": False, "dlstrings": True, "ilstrings": True}    # kind -> length-prefixed string data
ENCODINGS = {"utf-8": None, "windows-1252": "cp1252"}               # closed explicit source choice -> fallback codec for strings that are not UTF-8; target is UTF-8
TABLE_NAME = re.compile(r"(.+)_english\.(strings|dlstrings|ilstrings)\Z", re.IGNORECASE)

M32 = 0xFFFFFFFF
P1, P2, P3, P4, P5 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D, 0x27D4EB2F, 0x165667B1

ARCHIVE_INCLUDE_DIRS, ARCHIVE_INCLUDE_FILES, ARCHIVE_COMPRESSED = 0x1, 0x2, 0x4
ARCHIVE_RETAIN_BITS = 0x8 | 0x10 | 0x20 | 0x80          # instructions to the game; no effect on the file structure
ARCHIVE_EMBED_NAMES = 0x100
ARCHIVE_ALLOWED = ARCHIVE_INCLUDE_DIRS | ARCHIVE_INCLUDE_FILES | ARCHIVE_COMPRESSED | ARCHIVE_RETAIN_BITS | ARCHIVE_EMBED_NAMES
FILE_SIZE_TOGGLE = 0x40000000
FILE_SIZE_MASK = 0x3FFFFFFF
RESERVED_NAMES = re.compile(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9]|conin\$|conout\$|clock\$)(\..*)?")
BAD_NAME_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
M64 = 0xFFFFFFFFFFFFFFFF
HASH_EXTENSION_BITS = {b".kf": 0x80, b".nif": 0x8000, b".dds": 0x8080, b".wav": 0x80000000}


class CodecError(ValueError):
    """A refusal with a stable code; callers decide whether it is a gap or a failure."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def fail(code: str, message: str):
    raise CodecError(code, message)


# ---------------------------------------------------------------- XXH32

def _rotl(value: int, bits: int) -> int:
    return ((value << bits) | (value >> (32 - bits))) & M32


class XXH32:
    """Incremental XXH32 as specified by xxhash_spec (little-endian lanes, seed default zero)."""

    def __init__(self, seed: int = 0):
        self.seed = seed & M32
        self.acc = [(self.seed + P1 + P2) & M32, (self.seed + P2) & M32, self.seed, (self.seed - P1) & M32]
        self.total = 0
        self.tail = b""

    def update(self, data) -> None:
        data = self.tail + bytes(data)
        self.total += len(data) - len(self.tail)
        usable = len(data) - len(data) % 16
        v1, v2, v3, v4 = self.acc
        for at in range(0, usable, 16):
            a, b, c, d = struct.unpack_from("<4I", data, at)
            v1 = (_rotl((v1 + a * P2) & M32, 13) * P1) & M32
            v2 = (_rotl((v2 + b * P2) & M32, 13) * P1) & M32
            v3 = (_rotl((v3 + c * P2) & M32, 13) * P1) & M32
            v4 = (_rotl((v4 + d * P2) & M32, 13) * P1) & M32
        self.acc = [v1, v2, v3, v4]
        self.tail = data[usable:]

    def intdigest(self) -> int:
        if self.total >= 16:
            v1, v2, v3, v4 = self.acc
            acc = (_rotl(v1, 1) + _rotl(v2, 7) + _rotl(v3, 12) + _rotl(v4, 18)) & M32
        else:
            acc = (self.seed + P5) & M32
        acc = (acc + self.total) & M32
        tail, at = self.tail, 0
        while len(tail) - at >= 4:
            acc = (acc + struct.unpack_from("<I", tail, at)[0] * P3) & M32
            acc = (_rotl(acc, 17) * P4) & M32
            at += 4
        while at < len(tail):
            acc = (acc + tail[at] * P5) & M32
            acc = (_rotl(acc, 11) * P1) & M32
            at += 1
        acc ^= acc >> 15
        acc = (acc * P2) & M32
        acc ^= acc >> 13
        acc = (acc * P3) & M32
        acc ^= acc >> 16
        return acc


def xxh32(data, seed: int = 0) -> int:
    state = XXH32(seed)
    for at in range(0, len(data), CHUNK):
        state.update(data[at:at + CHUNK])
    return state.intdigest()


# ---------------------------------------------------------------- LZ4 block and frame

def _lz4_length(block: bytes, at: int, base: int, limit: int) -> tuple[int, int]:
    """Length continuation bytes after a 15 nibble: each byte adds; a 255 byte means another follows."""
    total = base
    while True:
        if at >= len(block):
            fail("LZ4_BLOCK", "truncated length bytes")
        byte = block[at]
        at += 1
        total += byte
        if total > limit:
            fail("LZ4_BLOCK", "a length exceeds the permitted block size")
        if byte != 255:
            return total, at


def lz4_block_decode(block: bytes, out: bytearray, floor: int, max_total: int, max_block: int) -> None:
    """Append one LZ4 block to `out`. `floor` is the lowest index of `out` a match may reach (the block's own start for
    independent blocks, 0 for linked blocks); `max_total` bounds all of `out`, `max_block` this block's output."""
    size, at, start = len(block), 0, len(out)
    if size == 0:
        fail("LZ4_BLOCK", "an empty compressed block has no final token")
    matched, last_match = False, 0
    while True:
        if at >= size:
            fail("LZ4_BLOCK", "truncated token")
        token = block[at]
        at += 1
        literals = token >> 4
        if literals == 15:
            literals, at = _lz4_length(block, at, 15, max_block)
        if literals > size - at:
            fail("LZ4_BLOCK", "literals run past the block")
        if len(out) - start + literals > max_block or len(out) + literals > max_total:
            fail("LZ4_BLOCK", "output exceeds the declared bound")
        out += block[at:at + literals]
        at += literals
        if at == size:  # the last sequence has literals only
            produced = len(out) - start
            if matched and (literals < 5 or produced - last_match < 12):
                fail("LZ4_BLOCK", "the last match or last literals violate the block end conditions")
            return
        if size - at < 2:
            fail("LZ4_BLOCK", "truncated match offset")
        offset = block[at] | (block[at + 1] << 8)
        at += 2
        if offset == 0:
            fail("LZ4_BLOCK", "match offset zero")
        length = token & 15
        if length == 15:
            length, at = _lz4_length(block, at, 15, max_block)
        length += 4
        here = len(out)
        if offset > here - floor:
            fail("LZ4_BLOCK", "a match reaches before the permitted window")
        if here - start + length > max_block or here + length > max_total:
            fail("LZ4_BLOCK", "output exceeds the declared bound")
        if offset >= length:
            out += out[here - offset:here - offset + length]
        else:
            pattern = bytes(out[here - offset:here])
            out += (pattern * (length // offset + 1))[:length]
        matched, last_match = True, here - start


def lz4_frame_decode(payload: bytes, expected: int, limit: int = TABLE_LIMIT) -> bytes:
    """One complete LZ4 frame that consumes exactly `payload` and decodes to exactly `expected` bytes."""
    if not 1 <= expected <= limit:
        fail("LZ4_FRAME", "declared uncompressed size is outside the permitted range")
    size = len(payload)
    if size < 11 or payload[:4] != b"\x04\x22\x4d\x18":
        fail("LZ4_FRAME", "not a standard LZ4 frame (legacy, skippable and foreign magic are refused)")
    flg, bd = payload[4], payload[5]
    if flg >> 6 != 1:
        fail("LZ4_FRAME", "unsupported frame version")
    if flg & 0x02 or bd & 0x8F:
        fail("LZ4_FRAME", "reserved descriptor bits are set")
    if flg & 0x01:
        fail("LZ4_FRAME", "dictionary frames are unsupported")
    code = (bd >> 4) & 7
    if code < 4:
        fail("LZ4_FRAME", "unused block maximum size code")
    block_max = {4: 64 << 10, 5: 256 << 10, 6: 1 << 20, 7: 4 << 20}[code]
    independent, block_sum, has_size, content_sum = bool(flg & 0x20), bool(flg & 0x10), bool(flg & 0x08), bool(flg & 0x04)
    at = 6
    if has_size:
        if size < at + 9:
            fail("LZ4_FRAME", "truncated content size")
        if struct.unpack_from("<Q", payload, at)[0] != expected:
            fail("LZ4_FRAME", "frame content size differs from the archive's uncompressed size")
        at += 8
    if at >= size:
        fail("LZ4_FRAME", "truncated descriptor")
    if payload[at] != (xxh32(payload[4:at]) >> 8) & 0xFF:
        fail("LZ4_FRAME", "frame header checksum mismatch")
    at += 1
    out = bytearray()
    while True:
        if at + 4 > size:
            fail("LZ4_FRAME", "truncated block header")
        word = struct.unpack_from("<I", payload, at)[0]
        at += 4
        if word == 0:
            break
        stored, length = bool(word & 0x80000000), word & 0x7FFFFFFF
        if length > block_max:
            fail("LZ4_FRAME", "block larger than the declared maximum")
        if at + length > size:
            fail("LZ4_FRAME", "truncated block")
        block = payload[at:at + length]
        at += length
        if block_sum:
            if at + 4 > size:
                fail("LZ4_FRAME", "truncated block checksum")
            if struct.unpack_from("<I", payload, at)[0] != xxh32(block):
                fail("LZ4_FRAME", "block checksum mismatch")
            at += 4
        if stored:
            if len(out) + length > expected:
                fail("LZ4_FRAME", "frame content exceeds the declared size")
            out += block
        else:
            lz4_block_decode(block, out, len(out) if independent else 0, expected, block_max)
    if content_sum:
        if at + 4 > size:
            fail("LZ4_FRAME", "truncated content checksum")
        state = XXH32()
        for pos in range(0, len(out), CHUNK):
            state.update(out[pos:pos + CHUNK])
        if struct.unpack_from("<I", payload, at)[0] != state.intdigest():
            fail("LZ4_FRAME", "content checksum mismatch")
        at += 4
    if at != size:
        fail("LZ4_FRAME", "bytes follow the frame (concatenated or skippable frames are refused)")
    if len(out) != expected:
        fail("LZ4_FRAME", "decoded size differs from the archive's uncompressed size")
    return bytes(out)


def zlib_decode(payload: bytes, expected: int, limit: int = TABLE_LIMIT) -> bytes:
    if not 1 <= expected <= limit:
        fail("ZLIB", "declared uncompressed size is outside the permitted range")
    stream = zlib.decompressobj()
    try:
        out = stream.decompress(payload, expected + 1)
    except zlib.error as exc:
        fail("ZLIB", "invalid zlib stream: " + str(exc)[:80])
    if not stream.eof or stream.unused_data or stream.unconsumed_tail or len(out) != expected:
        fail("ZLIB", "zlib stream is incomplete, has trailing data or another size than declared")
    return out


# ---------------------------------------------------------------- string tables

def table_identity(name: str):
    """(plugin stem, kind) of a final path component such as Foo_English.STRINGS; None for anything else."""
    match = TABLE_NAME.fullmatch(name or "")
    if match is None or "/" in name or "\\" in name:
        return None
    return match.group(1), match.group(2).lower()


class Table:
    """A strictly parsed string table. `slots` maps each distinct data offset to (end offset, text bytes)."""

    def __init__(self, kind, raw, entries, data, slots):
        self.kind, self.raw, self.entries, self.data, self.slots = kind, raw, entries, data, slots
        self.offsets = dict(entries)

    @property
    def ids(self) -> list:
        return [sid for sid, _ in self.entries]

    def text(self, sid: int) -> bytes:
        return self.slots[self.offsets[sid]][1]


def parse_table(raw: bytes, kind: str) -> Table:
    if kind not in KINDS:
        fail("TABLE_KIND", "unsupported string table kind")
    if not 8 <= len(raw) <= TABLE_LIMIT:
        fail("TABLE_SIZE", "string table is smaller than its header or larger than the bound")
    count, data_size = struct.unpack_from("<II", raw, 0)
    if count > MAX_STRINGS:
        fail("TABLE_COUNT", "string table has more entries than the bound")
    if 8 + count * 8 + data_size != len(raw):
        fail("TABLE_SIZE", "header counts do not describe exactly the file's bytes (truncated or trailing data)")
    base = 8 + count * 8
    data = raw[base:]
    entries, seen = [], set()
    for index in range(count):
        sid, offset = struct.unpack_from("<II", raw, 8 + index * 8)
        if sid in seen:
            fail("TABLE_ID", "duplicate string id")
        if offset >= data_size:
            fail("TABLE_OFFSET", "string offset is outside the data area")
        seen.add(sid)
        entries.append((sid, offset))
    # The distinct offsets, sorted, must tile the data area exactly. The tiling is checked BEFORE a slot is searched, sliced or
    # allocated, so overlapping or nested offsets are refused up front and the total work is linear in the data size.
    prefixed, slots, cursor = KINDS[kind], {}, 0
    for offset in sorted({offset for _, offset in entries}):
        if offset != cursor:
            fail("TABLE_COVERAGE", "string data has unreferenced bytes or overlapping or nested strings")
        if prefixed:
            if offset + 4 > data_size:
                fail("TABLE_LENGTH", "truncated length prefix")
            length = struct.unpack_from("<I", data, offset)[0]
            if not 1 <= length <= MAX_STRING_BYTES + 1:
                fail("TABLE_LENGTH", "string length is zero or beyond the bound")
            end = offset + 4 + length
            if end > data_size:
                fail("TABLE_LENGTH", "string runs past the data area")
            body = data[offset + 4:end]
            if body.find(b"\0") != length - 1:
                fail("TABLE_TERMINATOR", "length-prefixed string lacks exactly one trailing NUL")
            text = body[:-1]
        else:
            nul = data.find(b"\0", offset, min(data_size, offset + MAX_STRING_BYTES + 1))
            if nul < 0:
                fail("TABLE_TERMINATOR", "string is unterminated or beyond the bound")
            end, text = nul + 1, data[offset:nul]
        slots[offset] = (end, text)
        cursor = end
    if cursor != data_size:
        fail("TABLE_COVERAGE", "unreferenced trailing string data")
    return Table(kind, raw, entries, data, slots)


def decode_text(raw_text: bytes, encoding: str) -> str:
    """The explicit source rule: strict UTF-8 for every string; with "windows-1252" the fallback for a string that is not valid
    UTF-8 is strict Windows-1252. Nothing else is guessed and a string neither rule decodes is refused."""
    if encoding not in ENCODINGS:
        fail("ENCODING", "source encoding is not one of the closed explicit choices")
    try:
        return raw_text.decode("utf-8")
    except UnicodeDecodeError:
        legacy = ENCODINGS[encoding]
        if legacy is None:
            fail("TEXT_UNDECODABLE", "string bytes are not valid UTF-8, the chosen strict source rule")
    try:
        return raw_text.decode(legacy)
    except UnicodeDecodeError:
        fail("TEXT_UNDECODABLE", "string bytes are neither valid UTF-8 nor valid Windows-1252")


def canonical_text(table: "Table", sid: int, encoding: str) -> bytes:
    """The decoded value of one string as canonical UTF-8; identical to the stored bytes when they already are valid UTF-8."""
    canonical = decode_text(table.text(sid), encoding).encode("utf-8")
    if len(canonical) > MAX_STRING_BYTES:
        fail("TEXT_ENCODING", "a string exceeds the bound once written as UTF-8")
    return canonical


def normalization(table: "Table", encoding: str, targets) -> list:
    """[(id, canonical UTF-8 bytes)] of every id outside `targets` whose stored bytes differ from their canonical UTF-8 form.
    A rebuilt table rewrites exactly these untouched strings, so queue, package and admission all bind this list."""
    changed = []
    for sid in table.ids:
        if sid not in targets:
            canonical = canonical_text(table, sid, encoding)
            if canonical != table.text(sid):
                changed.append((sid, canonical))
    return changed


def normalization_digest(items) -> str:
    digest = hashlib.sha256()
    for sid, data in items:
        digest.update(struct.pack("<II", sid, len(data)) + data)
    return digest.hexdigest()


def escape_text(text: str) -> str:
    """Reversible one-line form of a string: LF, CR and TAB become \\n \\r \\t; any backslash or other control is refused."""
    out = []
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            fail("TEXT_BACKSLASH", "a literal backslash cannot be represented reversibly")
        if ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 32 or code == 127 or 0xD800 <= code <= 0xDFFF:
            fail("TEXT_CONTROL", "a control character cannot be represented")
        else:
            out.append(ch)
    return "".join(out)


def unescape_text(text: str) -> str:
    out, at = [], 0
    while at < len(text):
        ch = text[at]
        if ch == "\\":
            if at + 1 >= len(text) or text[at + 1] not in "nrt":
                fail("TEXT_ESCAPE", "unknown escape sequence")
            out.append({"n": "\n", "r": "\r", "t": "\t"}[text[at + 1]])
            at += 2
            continue
        if ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF:
            fail("TEXT_CONTROL", "a raw control character is not allowed in a translated row")
        out.append(ch)
        at += 1
    result = "".join(out)
    if escape_text(result) != text:
        fail("TEXT_ESCAPE", "escape form is not canonical")
    return result


def control_tokens(text: str) -> list:
    return re.findall(r"\\[nrt]", text)


def _slot(kind: str, text: bytes) -> bytes:
    return (struct.pack("<I", len(text) + 1) if KINDS[kind] else b"") + text + b"\0"


def rebuild_table(table: Table, targets: dict, encoding: str) -> bytes:
    """New, entirely UTF-8 table bytes. The ids of `targets` (id -> text) get their new text; every other id keeps its decoded
    value (per the explicit source rule `encoding`) written as canonical UTF-8, which leaves valid UTF-8 bytes untouched;
    aliases among unchanged ids stay aliases and a changed id never shares storage with another id."""
    if encoding not in ENCODINGS:
        fail("ENCODING", "source encoding is not one of the closed explicit choices")
    known = set(table.ids)
    if not set(targets) <= known:
        fail("TABLE_TARGET", "a translation names an id the table does not have")
    new_text = {}
    for sid, text in targets.items():
        try:
            encoded = text.encode("utf-8")
        except UnicodeEncodeError:
            fail("TEXT_ENCODING", "target text cannot be encoded as UTF-8")
        if b"\0" in encoded or not encoded or len(encoded) > MAX_STRING_BYTES:
            fail("TEXT_ENCODING", "target text is empty, contains NUL or exceeds the bound")
        new_text[sid] = encoded
    kept = {offset for sid, offset in table.entries if sid not in targets}
    kept_text = {}
    for sid, offset in table.entries:
        if sid not in targets and offset not in kept_text:
            kept_text[offset] = canonical_text(table, sid, encoding)
    changed_by_slot = {}
    for sid, offset in table.entries:
        if sid in targets:
            changed_by_slot.setdefault(offset, []).append(sid)
    data, moved, fresh = bytearray(), {}, {}
    for offset in sorted(table.slots):
        if offset in kept:
            moved[offset] = len(data)
            data += _slot(table.kind, kept_text[offset])
        for sid in changed_by_slot.get(offset, []):
            fresh[sid] = len(data)
            data += _slot(table.kind, new_text[sid])
    directory = b"".join(struct.pack("<II", sid, fresh[sid] if sid in targets else moved[offset])
                         for sid, offset in table.entries)
    built = struct.pack("<II", len(table.entries), len(data)) + directory + bytes(data)
    if len(built) > TABLE_LIMIT:
        fail("TABLE_SIZE", "rebuilt table exceeds the bound")
    return built


def verify_rebuild(original: bytes, built: bytes, kind: str, targets: dict, encoding: str) -> None:
    """Reparse both: same ids in the same order, every string of the rebuilt table is valid UTF-8, changed ids carry exactly the
    target text, every other id carries exactly its decoded source value in canonical UTF-8, the alias partition among
    unchanged ids is preserved and no changed id shares its storage."""
    before, after = parse_table(original, kind), parse_table(built, kind)
    if before.ids != after.ids:
        fail("REBUILD_IDS", "rebuilt table has other ids or another id order")
    if not set(targets) <= set(before.ids):
        fail("REBUILD_TEXT", "a target names an id the table does not have")
    groups_before, groups_after, sharing = {}, {}, {}
    for sid in before.ids:
        try:
            after.text(sid).decode("utf-8")
        except UnicodeDecodeError:
            fail("REBUILD_ENCODING", "the rebuilt table is not entirely valid UTF-8")
        sharing[after.offsets[sid]] = sharing.get(after.offsets[sid], 0) + 1
        if sid in targets:
            if after.text(sid) != targets[sid].encode("utf-8"):
                fail("REBUILD_TEXT", "a changed id does not carry exactly its target text")
        else:
            if after.text(sid) != canonical_text(before, sid, encoding):
                fail("REBUILD_TEXT", "an unrequested id does not carry its decoded source value")
            groups_before.setdefault(before.offsets[sid], set()).add(sid)
            groups_after.setdefault(after.offsets[sid], set()).add(sid)
    if {frozenset(g) for g in groups_before.values()} != {frozenset(g) for g in groups_after.values()}:
        fail("REBUILD_ALIAS", "alias structure of unchanged ids changed")
    if any(sharing[after.offsets[sid]] != 1 for sid in targets):
        fail("REBUILD_ALIAS", "a changed id shares its storage with another id")


# ---------------------------------------------------------------- BSA

class Member:
    __slots__ = ("folder", "name", "size_field", "offset", "stored", "compressed")

    def __init__(self, folder, name, size_field, offset, stored, compressed):
        self.folder, self.name, self.size_field, self.offset = folder, name, size_field, offset
        self.stored, self.compressed = stored, compressed

    @property
    def path(self) -> str:
        return self.folder + "\\" + self.name if self.folder else self.name

    @property
    def key(self) -> str:
        return self.path.casefold()


class Archive:
    def __init__(self, version, flags, members, data_start, size, meta_len):
        self.version, self.flags, self.members = version, flags, members
        self.data_start, self.size, self.meta_len = data_start, size, meta_len
        self.by_key = {m.key: m for m in members}


def _hash_run(text: bytes) -> int:
    value = 0
    for byte in text:
        value = (byte + (value << 6) + (value << 16) - value) & M32     # value * 0x1003F + byte, modulo 2**32
    return value


def lookup_hash(name: str, has_extension: bool) -> int:
    """The TES5 archive lookup hash of an ASCII name, from wbHash.pas _TES4 with unsigned bytes: `name` is a folder path with
    backslashes (has_extension False) or one file name (True; the last dot starts the extension). The low 32 bits are the last,
    second-last (needed: length above 2), length and first byte plus the kf/nif/dds/wav bits; the high 32 bits are the sum of
    the 0x1003F recurrence over the middle bytes and over the extension."""
    try:
        raw = name.encode("ascii").lower()
    except UnicodeEncodeError:
        fail("ARCHIVE_NAME", "a non-ASCII name has no supported lookup hash")
    stem, extension = raw, b""
    if has_extension and raw.rfind(b".") >= 0:
        stem, extension = raw[:raw.rfind(b".")], raw[raw.rfind(b"."):]
    count = len(stem)
    if count > 255:
        fail("ARCHIVE_NAME", "a name longer than 255 bytes has no lookup hash")
    low = count << 16
    if count > 0:
        low |= stem[-1] | (stem[0] << 24)
    if count > 2:
        low |= stem[-2] << 8
    low |= HASH_EXTENSION_BITS.get(extension, 0)
    middle = stem[1:count - 2] if count > 3 else b""
    return (low + ((_hash_run(middle) + _hash_run(extension)) << 32)) & M64


def _name_ok(component: str) -> bool:
    return (1 <= len(component) <= 255 and not BAD_NAME_CHARS.search(component) and component not in (".", "..")
            and component[-1] not in ". " and RESERVED_NAMES.fullmatch(component) is None and not re.search(r"~\d", component))


def _ascii(raw: bytes, what: str) -> str:
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError:
        fail("ARCHIVE_NAME", what + " is not ASCII; non-ASCII archive names are refused")


def _read_exact(fobj, at: int, length: int) -> bytes:
    fobj.seek(at)
    data = fobj.read(length)
    if len(data) != length:
        fail("ARCHIVE_TRUNCATED", "archive is shorter than its header declares")
    return data


def _read_meta(fobj, size: int, charge):
    """(parsed header fields, the complete metadata bytes) after every count and length was bounded and charged."""
    if not 36 <= size <= 0xFFFFFFFF:
        fail("ARCHIVE_SIZE", "archive is smaller than its header or beyond 32-bit offsets")
    head = _read_exact(fobj, 0, 36)
    magic, version, offset, flags, folders, files, folder_names, file_names, _, _ = struct.unpack("<4s7I2H", head)
    if magic != b"BSA\0" or version not in (104, 105):
        fail("ARCHIVE_VERSION", "only BSA v104 and v105 are supported")
    if offset != 36:
        fail("ARCHIVE_HEADER", "folder records must start at offset 36")
    if flags & ~ARCHIVE_ALLOWED:
        fail("ARCHIVE_FLAGS", "unsupported archive flag bits (Xbox 360, XMem or unknown)")
    if not flags & ARCHIVE_INCLUDE_DIRS or not flags & ARCHIVE_INCLUDE_FILES:
        fail("ARCHIVE_FLAGS", "archive carries no directory or file names, so member paths cannot be proven")
    if folders > MAX_FOLDERS or files > MAX_FILES or folder_names > MAX_NAME_BLOCK or file_names > MAX_NAME_BLOCK:
        fail("ARCHIVE_COUNT", "archive metadata counts exceed the bounds")
    record = 16 if version == 104 else 24
    meta_len = 36 + folders * record + folder_names + folders + 16 * files + file_names
    if meta_len > META_LIMIT or meta_len > size:
        fail("ARCHIVE_COUNT", "archive metadata exceeds the bound or the archive")
    charge(meta_len, "archive metadata")
    meta = _read_exact(fobj, 0, meta_len)
    if meta[:36] != head:
        fail("ARCHIVE_CHANGED", "archive header changed while it was read")
    return (version, flags, folders, files, folder_names, file_names, record, meta_len), meta


def _parse_meta(fields, meta: bytes, size: int) -> Archive:
    version, flags, folders, files, folder_names, file_names, record, meta_len = fields
    records, pos = [], 36
    for _ in range(folders):
        if version == 104:
            hash_, count, offset = struct.unpack_from("<QII", meta, pos)
        else:
            hash_, count, _, offset, high = struct.unpack_from("<QIIII", meta, pos)
            if high:
                fail("ARCHIVE_HEADER", "folder offset beyond 32 bits")
        records.append((hash_, count, offset))
        pos += record
    if sum(count for _, count, _ in records) != files:
        fail("ARCHIVE_COUNT", "folder file counts do not sum to the header's file count")
    names_start = meta_len - file_names
    block, seen_folders, folder_total, previous_folder = [], set(), 0, -1
    for folder_hash, count, folder_offset in records:
        block_start = pos
        if pos >= names_start:
            fail("ARCHIVE_TRUNCATED", "folder record block runs into the file name block")
        length = meta[pos]
        if length < 1 or pos + 1 + length > names_start or meta[pos + length] != 0:
            fail("ARCHIVE_NAME", "folder name is not a length-prefixed zero-terminated string")
        folder = _ascii(meta[pos + 1:pos + length], "folder name")
        folder_total += length
        pos += 1 + length
        if not folder or any(not _name_ok(part) for part in folder.split("\\")):
            fail("ARCHIVE_NAME", "unsafe, root-level or forward-slash folder name")
        if folder.casefold() in seen_folders:
            fail("ARCHIVE_NAME", "duplicate folder name")
        seen_folders.add(folder.casefold())
        # wbBSArchive.pas: the stored folder offset is the start of the folder's own name block plus the file-name-block length
        if folder_offset - file_names != block_start:
            fail("ARCHIVE_OFFSET", "folder record offset is not its name block start plus the file name block length")
        if lookup_hash(folder, False) != folder_hash:
            fail("ARCHIVE_HASH", "a folder hash differs from the hash of its stored name")
        if folder_hash <= previous_folder:
            fail("ARCHIVE_HASH_ORDER", "folder hashes are colliding, duplicated or not strictly ascending (unsigned 64-bit)")
        previous_folder = folder_hash
        if pos + 16 * count > names_start:
            fail("ARCHIVE_TRUNCATED", "file records run into the file name block")
        previous_file = -1
        for _ in range(count):
            file_hash, size_field, offset = struct.unpack_from("<QII", meta, pos)
            if file_hash <= previous_file:
                fail("ARCHIVE_HASH_ORDER", "file hashes in a folder are colliding, duplicated or not strictly ascending (unsigned 64-bit)")
            previous_file = file_hash
            block.append((folder, file_hash, size_field, offset))
            pos += 16
    if pos != names_start or folder_total != folder_names:
        fail("ARCHIVE_COUNT", "folder name total or record layout differs from the header")
    names_raw = meta[names_start:]
    if files == 0:
        if names_raw:
            fail("ARCHIVE_COUNT", "file name block without files")
        names = []
    else:
        if names_raw[-1] != 0:
            fail("ARCHIVE_NAME", "file name block is not zero-terminated")
        names = names_raw[:-1].split(b"\0")
        if len(names) != files:
            fail("ARCHIVE_COUNT", "file name count differs from the header")
    members, keys = [], set()
    for (folder, file_hash, size_field, offset), raw_name in zip(block, names):
        name = _ascii(raw_name, "file name")
        if not _name_ok(name):
            fail("ARCHIVE_NAME", "unsafe file name")
        if lookup_hash(name, True) != file_hash:
            fail("ARCHIVE_HASH", "a file hash differs from the hash of its stored name")
        if size_field & 0x80000000:
            fail("ARCHIVE_SIZE", "unsupported file size flag bit")
        stored = size_field & FILE_SIZE_MASK
        compressed = bool(flags & ARCHIVE_COMPRESSED) != bool(size_field & FILE_SIZE_TOGGLE)
        member = Member(folder, name, size_field, offset, stored, compressed)
        if member.key in keys:
            fail("ARCHIVE_NAME", "two members share one case-insensitive path")
        keys.add(member.key)
        if offset < meta_len or offset + stored > size:
            fail("ARCHIVE_SPAN", "file data lies inside the metadata or outside the archive")
        members.append(member)
    previous = None
    for member in sorted((m for m in members if m.stored), key=lambda m: (m.offset, m.stored)):
        span = (member.offset, member.stored, member.compressed)
        # Bethesda/BSArch "share data" permits exact aliases, not other overlaps.
        if previous is not None and member.offset < previous[0] + previous[1] and span != previous:
            fail("ARCHIVE_SPAN", "file data spans overlap without being an exact alias")
        previous = span
    return Archive(version, flags, members, meta_len, size, meta_len)


def scan_archive(fobj, size: int, charge, expected_sha256: str = None) -> Archive:
    """Index of one BSA; `charge(n, label)` is called before reading any bytes. Without `expected_sha256` only the metadata is
    read and the result is an UNBOUND observation that must not support any absence claim. With it the whole archive is
    streamed through SHA-256 (the same bounded read as extraction, which also compares the metadata of both readings) and
    the index is returned only when the digest matched."""
    if expected_sha256 is not None:
        return extract_members(fobj, size, expected_sha256, (), charge, Budget(0, 0))[0]
    fields, meta = _read_meta(fobj, size, charge)
    return _parse_meta(fields, meta, size)


def _member_bytes(archive: Archive, member: Member, span: bytes) -> bytes:
    pos = 0
    if archive.flags & ARCHIVE_EMBED_NAMES:
        if not span or 1 + span[0] > len(span):
            fail("MEMBER_NAME", "embedded name runs past the member")
        embedded = _ascii(span[1:1 + span[0]], "embedded member name").replace("/", "\\")
        # Exact data aliases still fail closed when the shared embedded name differs from this member's path.
        if embedded.casefold() != member.key:
            fail("MEMBER_NAME", "embedded name differs from the member path")
        pos = 1 + span[0]
    if not member.compressed:
        return span[pos:]
    if len(span) - pos < 5:
        fail("MEMBER_SIZE", "compressed member lacks its uncompressed size and data")
    original = struct.unpack_from("<I", span, pos)[0]
    payload = span[pos + 4:]
    return lz4_frame_decode(payload, original) if archive.version == 105 else zlib_decode(payload, original)


class Budget:
    """Aggregate extraction bounds for one run, checked before any allocation."""

    def __init__(self, members: int = MAX_MEMBERS, extracted: int = AGGREGATE_LIMIT):
        self.members, self.extracted = members, extracted

    def take(self, stored: int):
        if self.members < 1 or stored > MEMBER_LIMIT or stored > self.extracted:
            fail("ARCHIVE_BUDGET", "member count or byte budget exceeded")
        self.members -= 1
        self.extracted -= stored


def extract_members(fobj, size: int, expected_sha256: str, keys, charge, budget: Budget) -> tuple:
    """Hash-bound streaming extraction: re-read and re-parse the metadata, stream the whole archive through SHA-256
    (which must equal `expected_sha256`) while capturing only the selected members, then decode them. Returns the
    Archive and {member key: decoded bytes}. Nothing is returned unless the complete archive digest matched."""
    fields, meta = _read_meta(fobj, size, charge)
    archive = _parse_meta(fields, meta, size)
    wanted = []
    for key in sorted(set(keys)):
        member = archive.by_key.get(key)
        if member is None:
            fail("ARCHIVE_MISSING", "a selected member is not in the archive")
        # Preserve the per-requested-member bound, even when aliases share one capture below.
        budget.take(member.stored)
        wanted.append(member)
    wanted.sort(key=lambda m: m.offset)
    requested_spans = sorted({(m.offset, m.stored) for m in wanted})
    charge(size, "archive contents")
    digest, pos, index, buffers, spans = hashlib.sha256(), 0, 0, {}, {}
    fobj.seek(0)
    while pos < size:
        chunk = fobj.read(min(CHUNK, size - pos))
        if not chunk:
            fail("ARCHIVE_CHANGED", "archive shrank while it was read")
        if pos < len(meta) and chunk[:len(meta) - pos] != meta[pos:pos + len(chunk)]:
            fail("ARCHIVE_CHANGED", "archive metadata changed between its two readings")
        digest.update(chunk)
        end = pos + len(chunk)
        while index < len(requested_spans):
            span = requested_spans[index]
            offset, stored = span
            if offset >= end and stored:
                break
            lo, hi = max(offset, pos), min(offset + stored, end)
            if lo < hi:
                buffers.setdefault(span, bytearray()).extend(chunk[lo - pos:hi - pos])
            if offset + stored <= end:
                captured = buffers.pop(span, b"")
                if len(captured) != stored:
                    fail("ARCHIVE_CHANGED", "captured member span differs from its stored size")
                spans[span] = bytes(captured)
                index += 1
            else:
                break
        pos = end
    if fobj.read(1) or digest.hexdigest() != expected_sha256 or index != len(requested_spans):
        fail("ARCHIVE_CHANGED", "archive bytes differ from the bound SHA-256")
    return archive, {m.key: _member_bytes(archive, m, spans[(m.offset, m.stored)]) for m in wanted}


# ---------------------------------------------------------------- automated archive facts (additive, separate budget)

class MemberHeaderBudget:
    """Bounds for header observations, independent of string-table extraction.

    Charge decoded sizes BEFORE reading a packed payload or allocating its output.
    Aliases are charged per member, as they represent separate installed content.
    The earlier NIF-specific bounds remain in addition to the aggregate decode cap.
    """

    def __init__(self, decoded=512 << 20, nif_members=4096, nif_bytes=256 << 20):
        if any(type(v) is not int or v < 0 for v in (decoded, nif_members, nif_bytes)):
            fail("BSA_DECODE_BUDGET", "invalid header budget")
        self.decoded, self.nif_members, self.nif_bytes = decoded, nif_members, nif_bytes
        self.exhausted = False

    def take(self, stored, original, extension):
        if self.exhausted or original > self.decoded:
            self.exhausted = True
            fail("BSA_DECODE_BUDGET", "aggregate decoded content exceeds 512 MiB or the supplied smaller budget")
        if stored > MEMBER_LIMIT or original > MEMBER_LIMIT:
            fail("MEMBER_BUDGET", "stored or decoded member exceeds MEMBER_LIMIT")
        if extension in ("nif", "bto", "btr"):
            if self.nif_members < 1 or original > self.nif_bytes:
                fail("NIF_BUDGET", "NIF member count or decoded byte budget exceeded")
            self.nif_members -= 1
            self.nif_bytes -= original
        self.decoded -= original


def iter_member_headers(fobj, archive: Archive, *, budget=None, header_bytes=64):
    """Yield {path, original_size, header, code} one member at a time.

    The caller must first scan_archive with expected_sha256 on this same, owned
    file. This iterator does not rescan/re-hash it; the caller owns the final
    unchanged-file check. Only NIF/BTO/BTR/HKX/DDS payloads are decoded, using the
    existing bounded, full-stream-checking codecs. At most one packed member and
    one decoded member are transiently held; only header_bytes survive a yield.
    Other members have their embedded name and original-size prefix checked, not
    their compressed payload. Their sizes are prefix observations, not proof of
    payload readability. Errors are explicit unknowns, never empty headers or zero
    sizes. After aggregate exhaustion every remaining observation is unknown.
    """
    if type(header_bytes) is not int or not 0 <= header_bytes <= 4096:
        fail("MEMBER_BUDGET", "header retention must be between 0 and 4096 bytes")
    budget = budget if budget is not None else MemberHeaderBudget()
    for member in archive.members:
        result = {"path": member.path, "original_size": "unknown", "header": None, "code": None}
        try:
            if budget.exhausted:
                fail("BSA_DECODE_BUDGET", "aggregate decoded budget was exhausted")
            pos = member.offset
            end = pos + member.stored
            if archive.flags & ARCHIVE_EMBED_NAMES:
                if pos == end:
                    fail("MEMBER_NAME", "embedded name is missing")
                length = _read_exact(fobj, pos, 1)[0]
                pos += 1
                if length > end - pos:
                    fail("MEMBER_NAME", "embedded name runs past the member")
                embedded = _ascii(_read_exact(fobj, pos, length), "embedded member name").replace("/", "\\")
                if embedded.casefold() != member.key:
                    fail("MEMBER_NAME", "embedded name differs from the member path")
                pos += length
            if member.compressed:
                if end - pos < 5:
                    fail("MEMBER_SIZE", "compressed member lacks its uncompressed size and data")
                original = struct.unpack("<I", _read_exact(fobj, pos, 4))[0]
                pos += 4
                if original == 0:
                    fail("MEMBER_SIZE", "compressed member has zero original size")
            else:
                original = end - pos
            extension = member.name.rsplit(".", 1)[-1].lower()
            if extension in ("nif", "bto", "btr", "hkx", "dds"):
                budget.take(member.stored, original, extension)
                if member.compressed:
                    payload = _read_exact(fobj, pos, end - pos)
                    decode = lz4_frame_decode if archive.version == 105 else zlib_decode
                    decoded = decode(payload, original, limit=MEMBER_LIMIT)
                    header = decoded[:header_bytes]
                    del payload, decoded
                else:
                    header = _read_exact(fobj, pos, min(header_bytes, original))
                result["header"] = header
            result["original_size"] = original
        except (CodecError, OSError) as exc:
            result["code"] = exc.code if isinstance(exc, CodecError) else "ARCHIVE_UNREADABLE"
        yield result
