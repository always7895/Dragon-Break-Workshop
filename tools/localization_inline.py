"""Bounded standard-library codec for the inline player-visible text of non-localized Skyrim SE plugins (ESP/ESM/ESL).

Data only: this module reads bytes and builds bytes. It never starts a game, plugin tool or native program, never writes a
file and never edits a source plugin, script, font, archive, DLL or save; a caller writes the same-name overlay it returns.

Format facts come from the captured primary references (UESP "Skyrim Mod:Mod File Format", its INFO and QUST pages, and the
pinned TES5Edit wbDefinitionsTES5.pas definitions; facts only, no upstream implementation is copied):
  * 24-byte record and GRUP headers; a GRUP size includes its own header and its children must tile it exactly; record data
    is a subrecord stream (4-byte tag, uint16 size, XXXX extended sizes); the record flag 0x00040000 stores a uint32
    decompressed size followed by one zlib stream; TES4 flag 0x80 means localized (text lives in string tables, handled by
    tools/localization_binary.py and refused here), 0x200 light master.
  * In a non-localized plugin an lstring/ilstring/dlstring subrecord is a plain NUL-terminated string (zstring).

Only an explicit record-signature + subrecord-signature allowlist (ALLOW) is read. FULL, DESC, RNAM, CNAM and NNAM are NOT
wildcards: names are overloaded, so the allowlist names the exact (record, subrecord) pairs the definitions mark as
translatable text at the record's top level, and QUST CNAM/NNAM and INFO NAM1 are accepted only in the subrecord context
that proves them (a log entry after QSDT, an objective after QOBJ+FNAM, a response right after TRDT). Everything else
is preserved byte for byte and never inferred: conditional or union fields, VMAD scripts, aliases, alias names and every
subrecord outside the table. A text subrecord that is not exactly one strict zstring, is XXXX-framed, repeats beyond its
documented multiplicity, sits in a deleted or too-new record, names a FormID master that is not in the header, or cannot
be decoded under the explicit source rule is counted as skipped, never rewritten.

Source text is decoded as strict UTF-8; with the explicit rule "windows-1252" a string that is not valid UTF-8 is decoded as
strict Windows-1252 (nothing else is guessed). Changed text is written as strict UTF-8. Multi-line values (books, quest
logs, dialogue) are split into one-line segments at their original CR LF / CR / LF separators; only segments are queued and
translated, the separators are never edited. A changed field is re-encoded as a whole, so the untouched segments of a field
whose source needed the Windows-1252 fallback are normalized to UTF-8; that count is bound explicitly. Fields that are not
changed keep their bytes exactly.

An overlay rebuilds only the changed records and the sizes of their ancestor GRUPs. Rebuilt, reparsed and verified against the
source by a separate lock-step structural comparison, so the TES4 header, masters, FormIDs, flags, versions, group labels,
record order and every non-target subrecord are proven unchanged. A rebuilt compressed record is compressed again with zlib
level 9; verification compares compressed payloads by their decompressed content, because a compressed stream is only a
representation. Size bounds: a source plugin is read up to PLUGIN_LIMIT (8 MiB) and an overlay up to OUTPUT_LIMIT (16 MiB); a rebuilt
overlay beyond OUTPUT_LIMIT is the CodecError OUTPUT_SIZE, never a truncated or partial plugin. Header versions: HEDR 0.94 (LE),
1.70 and 1.71 (SSE; the float is only checked, never interpreted) with form version 43 or 44; any other is refused. Whether the game renders UTF-8 text from a non-localized plugin (fonts, engine) is NOT established here.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import unicodedata
import zlib

CODEC_ID = "modops.localization-inline.v1"
FORMAT = "skyrim-plugin-inline-text.v1"

PLUGIN_LIMIT = 8 << 20          # one SOURCE plugin (a larger one is a PLUGIN_TOO_LARGE gap, never read)
OUTPUT_LIMIT = 16 << 20         # one OVERLAY plugin: translated text (3-byte UTF-8) may grow a source past its own bound, up to this one;
                                # everything that reads an overlay passes it explicitly (walk/scan_plugin limit=, same_content, inspect_overlay)
RECORD_LIMIT = 4 << 20          # one parsed record body (decompressed)
DECODE_LIMIT = 128 << 20        # all decompressed bytes of one scan, rebuild or comparison
MAX_RECORDS = 400000
MAX_GROUPS = 200000
MAX_DEPTH = 16
MAX_SUBRECORDS = 100000         # one record
MAX_FIELDS = 100000             # supported text fields of one plugin
MAX_MASTERS = 254
MAX_SEGMENTS = 4096             # lines of one text field that are addressed by a queue row (four decimal digits)
MAX_FORM_VERSION = 44           # Skyrim SE internal record version (LE is 43); newer is refused
HEADER_VERSIONS = (43, 44)
HEDR_VERSIONS = (0.94, 1.70, 1.71)   # LE 0.94; SSE 1.70 and the 1.71 that current xEdit / Creation Kit write (wbHEDRVersion); nothing here reads the float
RECORD_COMPRESSED = 0x00040000
RECORD_DELETED = 0x20
HEADER_LOCALIZED = 0x80

ENCODINGS = {"utf-8": None, "windows-1252": "cp1252"}    # closed explicit source rule -> fallback codec for strings that are not UTF-8

_NAMES = ("ACTI", "ALCH", "AMMO", "APPA", "ARMO", "AVIF", "BOOK", "CELL", "CLAS", "CONT", "DIAL", "DOOR", "ENCH", "EYES",
          "FACT", "FLOR", "FURN", "HDPT", "INGR", "KEYM", "LCTN", "LIGH", "MESG", "MGEF", "MISC", "NPC_", "PERK", "QUST",
          "RACE", "SCRL", "SHOU", "SLGM", "SPEL", "TACT", "TREE", "WEAP", "WOOP", "WRLD")           # wbFULL at record level
_DESCRIPTIONS = ("ALCH", "AMMO", "APPA", "ARMO", "AVIF", "BOOK", "CLAS", "LSCR", "MESG", "PERK", "RACE", "SCRL", "SHOU",
                 "SPEL", "WEAP")                                                                    # wbDESC at record level

# record signature -> {subrecord signature: (label, most occurrences one record may carry)}
ALLOW: dict = {}


def _allow(record: str, sub: str, label: str, limit: int = 1) -> None:
    ALLOW.setdefault(record, {})[sub] = (label, limit)


for _record in _NAMES:
    _allow(_record, "FULL", "name")
for _record in _DESCRIPTIONS:
    _allow(_record, "DESC", "description")
_allow("BOOK", "DESC", "book-text")
_allow("BOOK", "CNAM", "book-description")
_allow("ACTI", "RNAM", "activate-text")
_allow("FLOR", "RNAM", "activate-text")
_allow("MGEF", "DNAM", "effect-description")
_allow("NPC_", "SHRT", "short-name")
_allow("WOOP", "TNAM", "word-translation")
_allow("MESG", "ITXT", "button-text", 16)
_allow("QUST", "CNAM", "quest-log", 4096)           # only inside a log entry (after INDX and QSDT)
_allow("QUST", "NNAM", "quest-objective", 4096)     # only as the QOBJ, FNAM, NNAM objective triple
_allow("INFO", "NAM1", "dialogue-response", 256)    # only right after the response data TRDT
_allow("INFO", "RNAM", "dialogue-prompt")
ALLOW_SHA256 = hashlib.sha256(json.dumps(ALLOW, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()

_SIGNATURE = re.compile(rb"[A-Z0-9_]{4}")
_PLUGIN_NAME = re.compile(r'[^<>:"/\\|?*\x00-\x1f]+\.(esp|esm|esl)\Z', re.IGNORECASE)
_LINE = re.compile(r"(\r\n|\r|\n)")
_ROW_KEY = re.compile(r"(R\d{7}:F[0-9A-F]{8}:[A-Z0-9_]{4}\.[A-Z0-9]{4}:\d{4}):S(\d{4})\Z")


class CodecError(ValueError):
    """A refusal with a stable code; callers decide whether it is a gap or a failure."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def fail(code: str, message: str):
    raise CodecError(code, message)


class _RecordGap(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _u32(raw, pos: int) -> int:
    return struct.unpack_from("<I", raw, pos)[0]


def _u16(raw, pos: int) -> int:
    return struct.unpack_from("<H", raw, pos)[0]


# ---------------------------------------------------------------- framing

def walk(raw: bytes, max_size: int = PLUGIN_LIMIT):
    """Strictly framed events of one plugin (at most `max_size` bytes: PLUGIN_LIMIT for a source, OUTPUT_LIMIT for an overlay), in file order: ("GRUP", offset, end, depth) when a group opens, ("END", offset,
    end, depth) when it closes and ("REC", offset, end, depth) for a record (end = first byte after it). TES4 is the first and
    only record at depth 0, every other top-level item is a group, every group's children tile it exactly, and the record,
    group, depth and size bounds hold; anything else is a CodecError. Nothing is allocated per event beyond the open-group stack."""
    size = len(raw)
    if size < 24 or raw[:4] != b"TES4":
        fail("NOT_TES4", "the file does not start with a TES4 record")
    if size > max_size:
        fail("PLUGIN_SIZE", "plugin is larger than its inline-text bound (" + str(max_size) + " bytes)")
    stack, pos, records, groups = [], 0, 0, 0
    while True:
        while stack and pos == stack[-1][1]:
            offset, end = stack.pop()
            yield ("END", offset, end, len(stack))
        if pos == size:
            if stack:
                fail("FRAMING", "a group runs past the end of the file")
            return
        limit = stack[-1][1] if stack else size
        if pos > limit or limit - pos < 24:
            fail("FRAMING", "truncated record or group header")
        sig, length = raw[pos:pos + 4], _u32(raw, pos + 4)
        if pos == 0 and sig != b"TES4":
            fail("NOT_TES4", "the first record is not TES4")
        if sig == b"GRUP":
            if pos == 0 or length < 24 or length > limit - pos:
                fail("FRAMING", "invalid group size")
            if len(stack) >= MAX_DEPTH:
                fail("DEPTH", "groups are nested deeper than the bound")
            if _u32(raw, pos + 12) > 9:
                fail("GROUP_TYPE", "unknown group type")
            groups += 1
            if groups > MAX_GROUPS:
                fail("COUNT", "more groups than the bound")
            stack.append((pos, pos + length))
            yield ("GRUP", pos, pos + length, len(stack) - 1)
            pos += 24
            continue
        if pos != 0 and sig == b"TES4":
            fail("TES4_REPEATED", "a second TES4 record")
        if pos != 0 and not stack:
            fail("FRAMING", "a record outside any group follows the header")
        if not _SIGNATURE.fullmatch(sig):
            fail("SIGNATURE", "a record signature is not four of A-Z, 0-9, _")
        end = pos + 24 + length
        if end > limit:
            fail("FRAMING", "a record runs past its group")
        records += 1
        if records > MAX_RECORDS:
            fail("COUNT", "more records than the bound")
        yield ("REC", pos, end, len(stack))
        pos = end


def _body(payload, compressed: bool, budget: list) -> bytes:
    """The subrecord stream of one record: bounded zlib decompression for a compressed record (declared size checked before
    anything is allocated; the stream must end exactly and fill exactly that size; no trailing bytes)."""
    if not compressed:
        if len(payload) > RECORD_LIMIT:
            fail("RECORD_SIZE", "record body is larger than the bound")
        return payload
    if len(payload) < 4:
        fail("ZLIB", "compressed record has no size prefix")
    expected = _u32(payload, 0)
    if expected > RECORD_LIMIT:
        fail("RECORD_SIZE", "declared decompressed size is larger than the bound")
    budget[0] -= expected
    if budget[0] < 0:
        fail("DECODE_BUDGET", "decompressed bytes exceed the bound")
    stream = zlib.decompressobj()
    try:
        out = stream.decompress(payload[4:], expected + 1)
    except zlib.error as exc:
        fail("ZLIB", "invalid zlib stream: " + str(exc)[:80])
    if not stream.eof or stream.unused_data or stream.unconsumed_tail or len(out) != expected:
        fail("ZLIB", "zlib stream is incomplete, has trailing data or another size than declared")
    return out


def _subrecords(body) -> list:
    """[(tag, header offset, data start, data end, xxxx framed)] of a record body; XXXX must carry 4 bytes and be followed by
    a subrecord whose own size is 0, and nothing may be left over."""
    out, pos, size, big = [], 0, len(body), None
    while pos < size:
        if size - pos < 6:
            fail("SUB_TRUNCATED", "truncated subrecord header")
        tag, length = bytes(body[pos:pos + 4]), _u16(body, pos + 4)
        if tag == b"XXXX":
            if big is not None or length != 4 or size - pos < 10:
                fail("SUB_XXXX", "malformed XXXX subrecord")
            big = _u32(body, pos + 6)
            pos += 10
            continue
        framed = big is not None
        if framed:
            if length != 0:
                fail("SUB_XXXX", "a subrecord after XXXX does not have size 0")
            length, big = big, None
        start = pos + 6
        if length > size - start:
            fail("SUB_TRUNCATED", "subrecord data runs past the record")
        out.append((tag.decode("latin-1"), pos, start, start + length, framed))
        pos = start + length
        if len(out) > MAX_SUBRECORDS:
            fail("COUNT", "more subrecords than the bound")
    if big is not None:
        fail("SUB_XXXX", "a dangling XXXX subrecord")
    return out


# ---------------------------------------------------------------- scan

class Field:
    """One supported text subrecord. `data` is its text bytes without the terminator, `text` the decoded value."""
    __slots__ = ("record", "formid", "rec", "sub", "occ", "label", "hdr", "start", "end", "data", "text", "fallback")

    def __init__(self, record, formid, rec, sub, occ, label, hdr, start, end, data, text, fallback):
        self.record, self.formid, self.rec, self.sub, self.occ, self.label = record, formid, rec, sub, occ, label
        self.hdr, self.start, self.end, self.data, self.text, self.fallback = hdr, start, end, data, text, fallback


class Scan:
    def __init__(self, raw: bytes):
        self.raw = raw
        self.masters, self.localized, self.hedr, self.flags = [], False, 0.0, 0
        self.records, self.groups = 0, 0
        self.fields: list = []
        self.record_info: dict = {}      # record index -> (offset, total length, flags, compressed, ancestor group offsets)
        self.skipped: dict = {}          # reason -> count; every supported-looking subrecord left alone is counted here

    def note(self, reason: str, count: int = 1) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + count


def decode_text(data: bytes, encoding: str):
    """(text, used the Windows-1252 fallback). Strict UTF-8 first; the explicit "windows-1252" rule adds strict Windows-1252
    for a string that is not valid UTF-8; a string neither rule decodes is refused, never guessed."""
    if encoding not in ENCODINGS:
        fail("ENCODING", "source encoding is not one of the closed explicit choices")
    try:
        return data.decode("utf-8"), False
    except UnicodeDecodeError:
        legacy = ENCODINGS[encoding]
        if legacy is None:
            fail("TEXT_UNDECODABLE", "string bytes are not valid UTF-8, the chosen strict source rule")
    try:
        return data.decode(legacy), True
    except UnicodeDecodeError:
        fail("TEXT_UNDECODABLE", "string bytes are neither valid UTF-8 nor valid Windows-1252")


def _header(scan: Scan, raw: bytes, offset: int, end: int) -> None:
    flags, version = _u32(raw, offset + 8), _u16(raw, offset + 20)
    if flags & RECORD_COMPRESSED:
        fail("TES4_COMPRESSED", "the TES4 header record is compressed")
    if version not in HEADER_VERSIONS:
        fail("TES4_VERSION", "the TES4 form version is not a Skyrim LE/SE one")
    body = raw[offset + 24:end]
    subs = _subrecords(body)
    if not subs or subs[0][0] != "HEDR" or subs[0][3] - subs[0][2] != 12 or subs[0][4]:
        fail("TES4_HEDR", "the TES4 record does not start with a 12-byte HEDR")
    hedr = struct.unpack_from("<f", body, subs[0][2])[0]
    if not any(abs(hedr - known) < 1e-3 for known in HEDR_VERSIONS):
        fail("TES4_HEDR", "the plugin version is none of the supported Skyrim SE (1.70, 1.71) or LE (0.94) ones")
    masters = []
    for tag, _, start, stop, framed in subs:
        if tag != "MAST":
            continue
        data = body[start:stop]
        if framed or not data or data[-1] != 0 or b"\0" in data[:-1]:
            fail("TES4_MASTER", "a master name is not one plain zstring")
        try:
            name = data[:-1].decode("cp1252")
        except UnicodeDecodeError:
            fail("TES4_MASTER", "a master name is not Windows-1252")
        if not _PLUGIN_NAME.fullmatch(name):
            fail("TES4_MASTER", "a master name is not a plugin file name")
        masters.append(name)
    if len(masters) > MAX_MASTERS:
        fail("TES4_MASTER", "more masters than a plugin can address")
    scan.masters, scan.hedr, scan.flags = masters, hedr, flags
    scan.localized = bool(flags & HEADER_LOCALIZED)


def _candidates(rec: str, subs: list):
    """([(subrecord, occurrence, label)], skipped for context) of the allowlisted text subrecords of one record. The
    occurrence counts only accepted ones of that tag. A repeat beyond the documented multiplicity makes the whole record a gap."""
    spec = ALLOW[rec]
    found, counts, skipped = [], {}, 0
    prev1 = prev2 = ""
    indx = past_alias = log_open = late = False
    for sub in subs:
        tag = sub[0]
        if rec == "QUST":
            if tag in ("INDX", "QOBJ", "ANAM"):
                late = True
            if tag == "INDX":
                indx, log_open = True, False
            elif tag == "QSDT":
                log_open = indx and not past_alias
            elif tag == "QOBJ":
                log_open = False
            elif tag == "ANAM":
                past_alias, log_open = True, False
        item = spec.get(tag)
        if item is not None:
            ok = True
            if rec == "QUST":
                if tag == "FULL":
                    ok = not late
                elif tag == "CNAM":
                    ok = log_open
                elif tag == "NNAM":
                    ok = prev1 == "FNAM" and prev2 == "QOBJ" and not past_alias
            elif rec == "INFO" and tag == "NAM1":
                ok = prev1 == "TRDT"
            if ok:
                if rec == "QUST" and tag == "CNAM":
                    log_open = False
                occ = counts.get(tag, 0)
                if occ >= item[1]:
                    raise _RecordGap("repeated_subrecord")
                counts[tag] = occ + 1
                found.append((sub, occ, item[0]))
            else:
                skipped += 1
        prev2, prev1 = prev1, tag
    return found, skipped


def scan_plugin(raw: bytes, encoding: str, limit: int = PLUGIN_LIMIT) -> Scan:
    """Frame the whole plugin strictly (within `limit` bytes) and collect its supported text fields. A framing or header problem is a CodecError (the
    plugin is not usable); a problem inside one allowlisted record only leaves that record alone and is counted in scan.skipped.
    A localized plugin returns after its header with no fields (its text lives in string tables)."""
    if encoding not in ENCODINGS:
        fail("ENCODING", "source encoding is not one of the closed explicit choices")
    scan = Scan(raw)
    budget = [DECODE_LIMIT]
    stack, index = [], -1
    for kind, offset, end, _ in walk(raw, limit):
        if kind == "GRUP":
            stack.append(offset)
            scan.groups += 1
            continue
        if kind == "END":
            stack.pop()
            continue
        index += 1
        scan.records = index + 1
        if index == 0:
            _header(scan, raw, offset, end)
            if scan.localized:
                return scan
            continue
        rec = raw[offset:offset + 4].decode("ascii")
        if rec not in ALLOW:
            continue
        flags, formid, version = _u32(raw, offset + 8), _u32(raw, offset + 12), _u16(raw, offset + 20)
        if flags & RECORD_DELETED:
            scan.note("deleted_record")
            continue
        if not 1 <= version <= MAX_FORM_VERSION:
            scan.note("record_version")
            continue
        if formid >> 24 > len(scan.masters):
            scan.note("formid_master_index")
            continue
        compressed = bool(flags & RECORD_COMPRESSED)
        try:
            body = _body(raw[offset + 24:end], compressed, budget)
            subs = _subrecords(body)
            found, skipped = _candidates(rec, subs)
        except _RecordGap as gap:
            scan.note(gap.reason)
            continue
        except CodecError as exc:
            if exc.code == "DECODE_BUDGET":
                raise
            scan.note("record_" + exc.code.lower())
            continue
        if skipped:
            scan.note("context_unproven", skipped)
        for sub, occ, label in found:
            tag, hdr, start, stop, framed = sub
            data = bytes(body[start:stop])
            if framed:
                scan.note("text_xxxx")
            elif not data or data[-1] != 0 or b"\0" in data[:-1]:
                scan.note("text_not_zstring")
            elif len(data) == 1:
                scan.note("blank")
            else:
                try:
                    text, fallback = decode_text(data[:-1], encoding)
                except CodecError:
                    scan.note("text_undecodable")
                    continue
                if len(scan.fields) >= MAX_FIELDS:
                    fail("COUNT", "more supported text fields than the bound")
                scan.fields.append(Field(index, formid, rec, tag, occ, label, hdr, start, stop, data[:-1], text, fallback))
                scan.record_info[index] = (offset, end - offset, flags, compressed, tuple(stack))
    if stack:
        fail("FRAMING", "unclosed group")
    return scan


# ---------------------------------------------------------------- identities, segments, escapes

def field_key(field: Field) -> str:
    """Identity of one text field inside its plugin: physical record index, file-local FormID, record, subrecord and the
    occurrence among accepted subrecords of that tag. The record index keeps duplicate FormIDs apart."""
    return "R%07d:F%08X:%s.%s:%04d" % (field.record, field.formid, field.rec, field.sub, field.occ)


def row_key(field: Field, segment: int) -> str:
    return field_key(field) + ":S%04d" % segment


def parse_row_key(key: str):
    match = _ROW_KEY.fullmatch(key) if isinstance(key, str) else None
    if match is None:
        fail("ROW_KEY", "not an inline-text row key")
    return match.group(1), int(match.group(2))


def split_lines(text: str):
    """(segments, separators): the one-line pieces of a value and the exact CR LF / CR / LF separators between them;
    join_lines is the inverse, so a changed segment never changes any separator."""
    parts = _LINE.split(text)
    return parts[0::2], parts[1::2]


def join_lines(segments: list, separators: list) -> str:
    out = [segments[0]]
    for separator, segment in zip(separators, segments[1:]):
        out.append(separator)
        out.append(segment)
    return "".join(out)


def escape_line(text: str) -> str:
    """Reversible queue form of one line: TAB becomes \\t; a backslash or any other control, separator or surrogate is refused."""
    out = []
    for ch in text:
        if ch == "\\":
            fail("TEXT_BACKSLASH", "a literal backslash cannot be represented reversibly")
        if ch == "\t":
            out.append("\\t")
        elif ch in "\r\n" or ch in "\u2028\u2029" or unicodedata.category(ch) in ("Cc", "Cs"):
            fail("TEXT_CONTROL", "a control or line-separator character cannot be represented")
        else:
            out.append(ch)
    return "".join(out)


def unescape_line(text: str) -> str:
    out, at = [], 0
    while at < len(text):
        ch = text[at]
        if ch == "\\":
            if text[at + 1:at + 2] != "t":
                fail("TEXT_ESCAPE", "unknown escape sequence")
            out.append("\t")
            at += 2
            continue
        out.append(ch)
        at += 1
    result = "".join(out)
    if escape_line(result) != text:
        fail("TEXT_ESCAPE", "escape form is not canonical or the line has a raw control character")
    return result


def control_tokens(text: str) -> list:
    return re.findall(r"\\t", text)


def plugin_name_ok(name: str) -> bool:
    return isinstance(name, str) and _PLUGIN_NAME.fullmatch(name) is not None and name == name.strip() and not name.endswith(".")


# ---------------------------------------------------------------- digests

def supported_digest(scan: Scan) -> str:
    """Binds the exact supported-field mapping of one plugin: every field's identity and its source bytes, in file order."""
    digest = hashlib.sha256()
    for field in scan.fields:
        key = field_key(field).encode("ascii")
        digest.update(struct.pack("<H", len(key)) + key + hashlib.sha256(field.data).digest())
    return digest.hexdigest()


def fields_digest(items) -> str:
    """Digest of changed fields given as (field key, source text bytes, new text bytes), in the order given."""
    digest = hashlib.sha256()
    for key, before, after in items:
        raw = key.encode("ascii")
        digest.update(struct.pack("<H", len(raw)) + raw + hashlib.sha256(before).digest() + hashlib.sha256(after).digest())
    return digest.hexdigest()


def changed_items(scan: Scan, replacements: dict) -> list:
    return [(field_key(scan.fields[i]), scan.fields[i].data, replacements[i]) for i in sorted(replacements)]


# ---------------------------------------------------------------- rebuild and verification

def rebuild_plugin(scan: Scan, replacements: dict) -> bytes:
    """New plugin bytes: `replacements` maps a field index of scan.fields to its new text bytes (UTF-8, no terminator). Only the
    records holding a changed field are rebuilt (same header except the size, same subrecords except the changed ones, same
    compression flag) and only the size words of their ancestor groups change; every other byte is copied."""
    raw = scan.raw
    by_record: dict = {}
    for i, data in replacements.items():
        if not isinstance(i, int) or not 0 <= i < len(scan.fields) or not isinstance(data, bytes):
            fail("REPLACEMENT", "a replacement does not name a scanned text field")
        by_record.setdefault(scan.fields[i].record, []).append((scan.fields[i], data))
    edits, delta, budget = [], {}, [DECODE_LIMIT]
    for record, items in sorted(by_record.items()):
        offset, total, flags, compressed, ancestors = scan.record_info[record]
        body = _body(raw[offset + 24:offset + total], compressed, budget)
        rebuilt, last = bytearray(), 0
        for field, data in sorted(items, key=lambda item: item[0].hdr):
            if field.hdr < last:
                fail("REPLACEMENT", "two replacements overlap")
            if b"\0" in data or not data or len(data) + 1 > 0xFFFF:
                fail("TEXT_ENCODING", "new text is empty, contains NUL or does not fit one subrecord")
            rebuilt += body[last:field.hdr]
            rebuilt += field.sub.encode("latin-1") + struct.pack("<H", len(data) + 1) + data + b"\0"
            last = field.end
        rebuilt += body[last:]
        if len(rebuilt) > RECORD_LIMIT:
            fail("RECORD_SIZE", "a rebuilt record is larger than the bound")
        payload = struct.pack("<I", len(rebuilt)) + zlib.compress(bytes(rebuilt), 9) if compressed else bytes(rebuilt)
        record_bytes = raw[offset:offset + 4] + struct.pack("<I", len(payload)) + raw[offset + 8:offset + 24] + payload
        edits.append((offset, total, record_bytes))
        for group in ancestors:
            delta[group] = delta.get(group, 0) + len(record_bytes) - total
    for group, change in delta.items():
        size = _u32(raw, group + 4) + change
        if not 24 <= size <= 0xFFFFFFFF:
            fail("GROUP_SIZE", "a rebuilt group size is out of range")
        edits.append((group + 4, 4, struct.pack("<I", size)))
    out, cursor = bytearray(), 0
    for position, length, replacement in sorted(edits, key=lambda edit: edit[0]):
        if position < cursor:
            fail("REPLACEMENT", "rebuilt regions overlap")
        out += raw[cursor:position]
        out += replacement
        cursor = position + length
    out += raw[cursor:]
    if len(out) > OUTPUT_LIMIT:
        fail("OUTPUT_SIZE", "the overlay plugin is larger than the artifact bound")
    return bytes(out)


def verify_overlay(source: bytes, output: bytes, scan: Scan, replacements: dict) -> None:
    """Independent proof by lock-step comparison of two strict walks: same structure, group headers equal except their size,
    record headers equal except their size, every unchanged record's bytes identical, and in a changed record the same
    subrecords (tag, framing, bytes) except exactly the replaced ones, which carry exactly the new text and terminator. The
    walk of the output itself proves all group and record sizes tile the file."""
    changed: dict = {}
    for i, data in replacements.items():
        field = scan.fields[i]
        changed.setdefault(field.record, {})[field.hdr] = data
    budget, missing = [DECODE_LIMIT], object()
    output_events, index = walk(output, OUTPUT_LIMIT), -1
    for a in walk(source):
        b = next(output_events, missing)
        if b is missing or a[0] != b[0] or a[3] != b[3]:
            fail("VERIFY_STRUCTURE", "the overlay has another group/record structure than its source")
        if a[0] == "END":
            continue
        if a[0] == "GRUP":
            if source[a[1]:a[1] + 4] != output[b[1]:b[1] + 4] or source[a[1] + 8:a[1] + 24] != output[b[1] + 8:b[1] + 24]:
                fail("VERIFY_GROUP", "a group header differs beyond its size")
            continue
        index += 1
        source_header, output_header = source[a[1]:a[1] + 24], output[b[1]:b[1] + 24]
        if source_header[:4] != output_header[:4] or source_header[8:] != output_header[8:]:
            fail("VERIFY_RECORD", "a record header differs beyond its size")
        source_payload, output_payload = source[a[1] + 24:a[2]], output[b[1] + 24:b[2]]
        targets = changed.get(index)
        if targets is None:
            if source_payload != output_payload:
                fail("VERIFY_UNCHANGED", "a record that is not a target has other bytes")
            continue
        compressed = bool(_u32(source_header, 8) & RECORD_COMPRESSED)
        source_body, output_body = _body(source_payload, compressed, budget), _body(output_payload, compressed, budget)
        source_subs, output_subs = _subrecords(source_body), _subrecords(output_body)
        if len(source_subs) != len(output_subs):
            fail("VERIFY_SUBRECORDS", "a changed record has another number of subrecords")
        for s, o in zip(source_subs, output_subs):
            if s[0] != o[0] or s[4] != o[4]:
                fail("VERIFY_SUBRECORDS", "a changed record has other subrecord tags or framing")
            before, after = source_body[s[2]:s[3]], output_body[o[2]:o[3]]
            if s[1] in targets:
                if s[4] or after != targets[s[1]] + b"\0":
                    fail("VERIFY_TEXT", "a target subrecord does not carry exactly its new text")
            elif before != after:
                fail("VERIFY_SUBRECORDS", "a subrecord that is not a target has other bytes")
    if next(output_events, missing) is not missing:
        fail("VERIFY_STRUCTURE", "the overlay has more groups or records than its source")


def same_content(first: bytes, second: bytes) -> bool:
    """True when both plugins (two overlay-class plugins, each within OUTPUT_LIMIT) have the same structure, headers (except sizes)
    and record contents; compressed payloads that differ as bytes are compared by their decompressed content."""
    if first == second:
        return True
    budget, missing = [DECODE_LIMIT], object()
    second_events = walk(second, OUTPUT_LIMIT)
    for a in walk(first, OUTPUT_LIMIT):
        b = next(second_events, missing)
        if b is missing or a[0] != b[0] or a[3] != b[3]:
            return False
        if a[0] == "END":
            continue
        if a[0] == "GRUP":
            if first[a[1]:a[1] + 4] != second[b[1]:b[1] + 4] or first[a[1] + 8:a[1] + 24] != second[b[1] + 8:b[1] + 24]:
                return False
            continue
        ha, hb = first[a[1]:a[1] + 24], second[b[1]:b[1] + 24]
        if ha[:4] != hb[:4] or ha[8:] != hb[8:]:
            return False
        pa, pb = first[a[1] + 24:a[2]], second[b[1] + 24:b[2]]
        if pa != pb and (not _u32(ha, 8) & RECORD_COMPRESSED or _body(pa, True, budget) != _body(pb, True, budget)):
            return False
    return next(second_events, missing) is missing


def apply_targets(scan: Scan, targets: dict):
    """(overlay bytes, replacements) for `targets`: {queue row key: new one-line text}. A field gets its segments replaced at
    the addressed lines only (other segments keep their decoded value, separators are untouched), is written as strict UTF-8,
    and the whole result is verified against the source before it is returned."""
    by_field: dict = {}
    for key, text in targets.items():
        base, segment = parse_row_key(key)
        if not isinstance(text, str) or not text or _LINE.search(text) or "\0" in text:
            fail("TARGET", "a target is empty or contains a line break or NUL")
        by_field.setdefault(base, {})[segment] = text
    index_of = {field_key(field): i for i, field in enumerate(scan.fields)}
    replacements = {}
    for base, segments in by_field.items():
        i = index_of.get(base)
        if i is None:
            fail("TARGET", "a target names a field the plugin does not have")
        texts, separators = split_lines(scan.fields[i].text)
        for segment, text in segments.items():
            if not 0 <= segment < len(texts):
                fail("TARGET", "a target names a line the field does not have")
            texts[segment] = text
        try:
            data = join_lines(texts, separators).encode("utf-8")
        except UnicodeEncodeError:
            fail("TEXT_ENCODING", "target text cannot be encoded as UTF-8")
        if len(data) + 1 > 0xFFFF:
            fail("TEXT_ENCODING", "the new text does not fit one subrecord")
        replacements[i] = data
    output = rebuild_plugin(scan, replacements)
    verify_overlay(scan.raw, output, scan, replacements)
    return output, replacements


def inspect_overlay(source: bytes, output: bytes, encoding: str) -> dict:
    """Reparse a source plugin and a claimed overlay and prove the overlay changes nothing but text fields of the supported
    set: the same fields in the same order, a lock-step structural verification and an independent rebuild from the source
    and the overlay's own new field bytes that must have the same content. Returns the changed fields for the caller's rules."""
    source_scan = scan_plugin(source, encoding)
    if source_scan.localized:
        fail("LOCALIZED", "a localized plugin keeps its text in string tables")
    output_scan = scan_plugin(output, encoding, OUTPUT_LIMIT)
    if output_scan.localized or output_scan.masters != source_scan.masters:
        fail("OVERLAY_HEADER", "the overlay changes the localized flag or the master list")
    if [field_key(f) for f in source_scan.fields] != [field_key(f) for f in output_scan.fields]:
        fail("OVERLAY_FIELDS", "the overlay does not have exactly the source's supported text fields")
    replacements = {i: b.data for i, (a, b) in enumerate(zip(source_scan.fields, output_scan.fields)) if a.data != b.data}
    if not replacements:
        fail("OVERLAY_EMPTY", "the overlay changes no supported text field")
    verify_overlay(source, output, source_scan, replacements)
    if not same_content(rebuild_plugin(source_scan, replacements), output):
        fail("OVERLAY_REBUILD", "the overlay is not the exact rebuild of its source and its own text fields")
    changed = [(source_scan.fields[i], output_scan.fields[i].text) for i in sorted(replacements)]
    return {"scan": source_scan, "replacements": replacements, "changed": changed,
            "fields_sha256": fields_digest(changed_items(source_scan, replacements)),
            "normalized": sum(1 for field, _ in changed if field.fallback)}
