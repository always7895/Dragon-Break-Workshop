"""Static, receipt-bound font-library inspection for the optional --font-selection of the trial localization commands.

Source-only and untested. This module reads no game, MO2 or native tool, installs, downloads, rewrites or selects no font, and
decides no rights. It answers one narrow question from bytes the receipt already binds: for each explicitly selected font alias of one
explicitly named fontconfig, which UCS-2 code points does the code table of the uniquely matching embedded font contain, and which code
points of a bounded text corpus are missing from it. Everything else stays an explicit gap and the result never becomes an acceptance:
  - the config selection is conditional: receipt-known loose winners by receipt priority, or optional packed winners from an injected,
    runtime-unqualified model, are not proof of the game's VFS, INI, archive or Creation Club behavior; unresolved winners stay unresolved;
  - code-table membership is neither glyph shape validity, rendering, layout nor linguistic review; shapes are never parsed;
  - the text-to-alias mapping is unknown, so every selected alias is checked against the whole inspected corpus;
  - DefineFont1/DefineFontInfo, DefineFont4 (CFF), LZMA/encrypted containers and malformed inputs are reported as unsupported or
    malformed, never as covered; same-family/style duplicates are reported as ambiguous and never merged into a union;
  - an alias gets a membership result only when its font winner is KNOWN. Any unresolved config library, any unsupported or malformed
    font tag whose family cannot be recovered, any library with ImportAssets, and any entry whose family differs only by case or
    whitespace make the winner unknown (state FONT_WINNER_UNRESOLVED): only bounded per-candidate advisory counts are kept then;
  - an alias whose winner lives in a library with a FontTextureInfo or unparsed-tag dependency gap is still evaluated, but it is
    listed with summary_blockers and never counts towards aliases_all_codepoints_present or static_table_membership_all_present,
    which therefore mean: every selected alias has a known winner, no dependency gap and no missing corpus code point.
Formats read (grounding: Adobe SWF 19 DefineFont2/DefineFont3, retained in the evidence sources; the Scaleform DefineCompactedFont
layout, 1005, as a format reference only): FWS/CWS and GFX/CFX framing with declared lengths and bounded zlib inflation, tags with
complete framing and a final End tag, DefineFont2/3 with offset tables, code table and layout tables framed exactly, and tag 1005 with
its glyph byte block, glyph info table and kerning table framed exactly. Standard library only; no third-party code was used.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import re
import struct
import unicodedata
import zlib
from array import array
from pathlib import Path, PurePosixPath

SELECTION_SCHEMA = "modops.font-selection.v1"
BLOCK_SCHEMA = "modops.font-coverage-selection.v1"
RESULT_SCHEMA = "modops.font-coverage-result.v1"
PARSER = "modops.font-coverage-parser.v1"
SELECTION_FILE = "font-selection.json"
SOURCE_KIND = "SOURCE_ADVISORY"
TARGET_KIND = "BUILT_TARGET"

MAX_SELECTION_BYTES = 64 << 10
MAX_ALIASES = 64
MAX_EVIDENCE = 16
MAX_CONFIG_BYTES = 64 << 10
MAX_CONFIG_LINES = 512
MAX_LIBRARIES = 16
MAX_MAPS = 256
MAX_LIBRARY_BYTES = 48 << 20
MAX_LIBRARY_BODY = 96 << 20
MAX_TOTAL_LIBRARY_BYTES = 128 << 20
MAX_PACKED_MEMBER_BYTES = 16 << 20
MAX_TOTAL_BODY = 192 << 20
MAX_TOTAL_CODES = 4000000
MAX_TAGS = 100000
MAX_FONTS_PER_LIBRARY = 1024
MAX_TOTAL_FONT_ENTRIES = 2048
MAX_COMPACT_FONTS_PER_TAG = 16
MAX_GLYPHS = 65536
MAX_CORPUS_CHARS = 64 << 20
MISSING_SAMPLE = 64
MAX_LISTED_UNSUPPORTED = 32
MAX_LISTED_CANDIDATES = 16     # candidate details listed per alias; the total count and a digest of ALL of them are always recorded
MAX_RESULT_BYTES = 4 << 20     # serialized size of one coverage result; a larger one is refused before any report or publication

LIMITS = {"selection_bytes": MAX_SELECTION_BYTES, "aliases": MAX_ALIASES, "config_bytes": MAX_CONFIG_BYTES,
          "config_lines": MAX_CONFIG_LINES, "libraries": MAX_LIBRARIES, "maps": MAX_MAPS, "library_bytes": MAX_LIBRARY_BYTES,
          "library_body_bytes": MAX_LIBRARY_BODY, "total_library_bytes": MAX_TOTAL_LIBRARY_BYTES,
          "total_body_bytes": MAX_TOTAL_BODY, "total_codes": MAX_TOTAL_CODES, "tags_per_library": MAX_TAGS,
          "fonts_per_library": MAX_FONTS_PER_LIBRARY, "font_entries": MAX_TOTAL_FONT_ENTRIES, "corpus_characters": MAX_CORPUS_CHARS,
          "listed_candidates_per_alias": MAX_LISTED_CANDIDATES, "result_bytes": MAX_RESULT_BYTES,
          "packed_member_bytes": MAX_PACKED_MEMBER_BYTES}

# every flag is fixed False: this module can only observe code-table membership of selected aliases
ACCEPTANCE = {"activated": False, "runtime_ready": False, "accepted": False, "authorizes_install": False, "authorizes_admission": False,
              "game_font_selection_verified": False, "glyph_shapes_verified": False, "rendering_verified": False,
              "text_to_alias_mapping_known": False, "linguistic_review": False, "full_language_coverage": False}

COVERAGE_GAPS = [
    "fonts: only static UCS-2 code-table membership of the selected aliases was inspected (an optional explicit --font-selection); glyph "
    "shapes, rendering, layout and visual quality are not validated",
    "fonts: the config selection is conditional (receipt-known loose winners by receipt priority); the game's actual font selection, "
    "VFS/INI behavior and packed, base-game or Creation Club providers are not observed",
    "fonts: which UI text uses which alias is unknown, so every selected alias is checked against the whole inspected corpus",
    "full-language coverage, translation quality and runtime behavior remain unreviewed; code-table membership is none of them"]

PROVENANCE = ("receipt-known loose winners by receipt priority; this is not proof of the game's VFS, INI, archive or Creation Club "
              "behavior, and a library without a loose winner is unresolved")

_FONT_TAGS = {10: "DefineFont", 13: "DefineFontInfo", 48: "DefineFont2", 56: "ExportAssets", 57: "ImportAssets", 62: "DefineFontInfo2",
              71: "ImportAssets2", 73: "DefineFontAlignZones", 75: "DefineFont3", 88: "DefineFontName", 91: "DefineFont4",
              1002: "FontTextureInfo", 1005: "DefineCompactedFont"}
_UNSUPPORTED_TAGS = {10: "DefineFont (glyph shapes only; names and codes need separate DefineFontInfo support)",
                     13: "DefineFontInfo (separate code table of a DefineFont; not supported)",
                     62: "DefineFontInfo2 (separate code table of a DefineFont; not supported)",
                     91: "DefineFont4 (CFF/SFNT font data; not supported)"}

_FONTLIB = re.compile(r'fontlib[ \t]+"([^"]*)"')
_MAP = re.compile(r'map[ \t]+"([^"]*)"[ \t]*=[ \t]*"([^"]*)"[ \t]+([A-Za-z]+)')
_VALID = re.compile(r'validNameChars[ \t]+"([^"]*)"')


class FontError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class _Problem(Exception):
    """A malformed or unsupported input. state MALFORMED is contained to one font tag; any other state is the whole library."""

    def __init__(self, code, message, state="MALFORMED"):
        super().__init__(message)
        self.code, self.state = code, state
        self.family, self.font_id = None, None  # set when the name of a malformed font was already read before the problem


def producer_sha256():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def frozen_digest(block):
    return hashlib.sha256(canonical(block)).hexdigest()


def _text_ok(value, limit, empty_ok=False):
    if not isinstance(value, str) or len(value) > limit or (not value and not empty_ok):
        return False
    for ch in value:
        o = ord(ch)
        if o < 0x20 or 0x7F <= o < 0xA0 or 0xD800 <= o <= 0xDFFF or o in (0x2028, 0x2029):
            return False
    return True


def _interface_parts(api, value, backslash):
    """The safe Interface-relative path components. A selection path uses forward slashes only; a config directive path is Windows
    style and its backslashes are literal path separators, never string escapes."""
    if not isinstance(value, str) or not value or len(value) > 260 or any(ord(c) < 32 for c in value):
        raise FontError("PATH", "a font path is empty, too long or has control characters")
    if not backslash and "\\" in value:
        raise FontError("PATH", "a selection path uses forward slashes only")
    parts = value.replace("\\", "/").split("/")
    if not 2 <= len(parts) <= 8 or parts[0].casefold() != "interface":
        raise FontError("PATH", "only safe Interface-relative paths of at most eight components are accepted")
    for part in parts:
        try:
            api._pv_file_name(part, "font path component")
        except api.ModopsError:
            raise FontError("PATH", "a font path component is not a plain Windows name") from None
    return parts


# ---------------------------------------------------------------- selection

def parse_selection(api, raw, path):
    value, _ = api.plan_input(path, "font selection", data=raw)
    if not isinstance(value, dict) or not {"schema", "config", "aliases"} <= set(value) or set(value) - {"schema", "config", "aliases", "evidence"}:
        raise FontError("SELECTION_SHAPE", "the font selection must be an object with exactly schema, config, aliases and an optional evidence list")
    if value["schema"] != SELECTION_SCHEMA:
        raise FontError("SELECTION_SCHEMA", "unsupported font selection schema")
    parts = _interface_parts(api, value["config"], False)
    if not parts[-1].casefold().endswith(".txt"):
        raise FontError("SELECTION_CONFIG", "the selected fontconfig must be a .txt file below Interface")
    aliases = value["aliases"]
    if not isinstance(aliases, list) or not 1 <= len(aliases) <= MAX_ALIASES:
        raise FontError("SELECTION_ALIASES", "the selection needs between 1 and " + str(MAX_ALIASES) + " aliases")
    seen = set()
    for alias in aliases:
        if not _text_ok(alias, 128) or alias != alias.strip() or '"' in alias:
            raise FontError("SELECTION_ALIASES", "an alias is empty, too long, padded, quoted or has control characters")
        if alias.casefold() in seen:
            raise FontError("SELECTION_ALIASES", "aliases must be distinct, also ignoring case")
        seen.add(alias.casefold())
    evidence = value.get("evidence", [])
    if not isinstance(evidence, list) or len(evidence) > MAX_EVIDENCE or not all(_text_ok(item, 512) for item in evidence):
        raise FontError("SELECTION_EVIDENCE", "descriptive evidence is an optional bounded list of plain strings")
    return {"config": "/".join(parts), "aliases": list(aliases), "evidence": list(evidence)}


def load_selection(api, path, budget):
    path = Path(path)
    raw, identity = api.tm_plain_file(path, MAX_SELECTION_BYTES, "font selection", budget)
    selection = parse_selection(api, raw, path)
    return {"path": path, "raw": raw, "identity": identity, "sha256": hashlib.sha256(raw).hexdigest(), "selection": selection,
            "budget": budget}


# ---------------------------------------------------------------- receipt resolution

def _provider(position, mod, rel, value):
    size, digest = value
    return {"candidate": mod["id"], "folder": mod["folder"], "path": rel, "bytes": size, "sha256": digest, "priority": position}


def _ntfs_key(api, parts):
    """How NTFS compares a path: one api.name_key per component (the authority; never Python's casefold)."""
    return tuple(api.name_key(part) for part in parts)


def _units(parts):
    """UTF-16 unit lengths per component: NTFS-equal names always have equal ones, so this only prefilters before name_key is computed."""
    return tuple(len(part) if part.isascii() else len(part) + sum(1 for ch in part if ord(ch) > 0xFFFF) for part in parts)


class _Names:
    """The requested names of one role (files, or the folders above them) indexed twice, by NTFS key and by casefold. A path denotes a
    requested name only when BOTH agree; when exactly one agrees the spellings are ambiguous and the request is blocked, never resolved
    towards a lower provider."""

    def __init__(self, api, items):
        self.api, self.by_key, self.by_fold, self.sizes = api, {}, {}, set()
        for index, parts in items:
            self.by_key.setdefault(_ntfs_key(api, parts), set()).add(index)
            self.by_fold.setdefault("/".join(parts).casefold(), set()).add(index)
            self.sizes.add(_units(parts))

    def hit(self, rel):
        """(requests this path is the same name as, requests whose spelling disagrees between name_key and casefold)."""
        folded = self.by_fold.get(rel.casefold(), set())
        parts = rel.split("/")
        keyed = self.by_key.get(_ntfs_key(self.api, parts), set()) if folded or _units(parts) in self.sizes else set()
        both = folded & keyed
        return both, (folded | keyed) - both


def _locate(api, context, rels):
    """For each requested Interface path: the unique receipt-known loose winner by receipt priority, or why there is none. Names are
    matched by NTFS name equivalence (api.name_key per component); any disagreement with casefold grouping, a file/folder clash on the
    path or on a folder above it, or two providers of one mod block it; a packed or external provider is never guessed."""
    by_folder = {v["folder"]: v for v in context["verified"]}
    priority = context["doc"].get("profile", {}).get("enabled")
    if priority != context["receipt"]["modlist_priority"] or set(priority) != set(by_folder):
        raise FontError("PRIORITY", "actual profile priority differs from the complete receipt-known provider set")
    requested = list(rels)
    split = [rel.split("/") for rel in requested]
    keys = {_ntfs_key(api, parts) for parts in split}
    if len(keys) != len(requested) or len({rel.casefold() for rel in requested}) != len(requested):
        raise FontError("PATH", "requested font paths must be distinct under both NTFS and casefold name equivalence")
    files = _Names(api, list(enumerate(split)))
    above = _Names(api, [(i, parts[:n]) for i, parts in enumerate(split) for n in range(1, len(parts))])
    found = [[] for _ in requested]
    clash, ambiguous = set(), set()
    for position, folder in enumerate(priority):  # highest priority first
        mod = by_folder[folder]
        for rel, value in mod["inventory"].items():
            same, bad = files.hit(rel)
            for i in same:
                found[i].append((position, mod, rel, value))
            ambiguous.update(bad)
            same, bad = above.hit(rel)  # a file where a requested folder is needed
            clash.update(same)
            ambiguous.update(bad)
        for rel in mod["dirs"]:
            same, bad = files.hit(rel)  # a folder where a requested file is needed
            clash.update(same)
            ambiguous.update(bad)
    located = {}
    for i, name in enumerate(requested):
        providers = found[i]
        record = {"requested": name, "state": "ABSENT", "winner": None, "shadowed": [], "mod": None}
        if i in clash:
            record["state"] = "CLASH"
        elif i in ambiguous or len({position for position, _, _, _ in providers}) != len(providers):
            record["state"] = "AMBIGUOUS_NAME"
        elif providers:
            record["state"] = "WINNER"
            position, mod, rel, value = providers[0]
            record["winner"] = _provider(position, mod, rel, value)
            record["shadowed"] = [_provider(p, m, r, v) for p, m, r, v in providers[1:]]
            record["mod"] = mod
        located[name.casefold()] = record
    return located


def _read(api, context, record, label):
    if "_packed_raw" in record:
        return record["_packed_raw"]  # already hash-bound and charged by the injected resolver; never a cross-inspect cache
    winner = record["winner"]
    path = record["mod"]["path"].joinpath(*PurePosixPath(winner["path"]).parts)
    raw = api.audit_read(path, context["hashes"], winner["bytes"], label)
    if len(raw) != winner["bytes"] or hashlib.sha256(raw).hexdigest() != winner["sha256"]:
        raise FontError("SOURCE_CHANGED", label + " bytes differ from the audited inventory")
    api.report().inputs[str(path)] = winner["sha256"]
    return raw


# ---------------------------------------------------------------- fontconfig subset

def decode_config(raw):
    try:
        if raw.startswith(b"\xff\xfe"):
            text = raw[2:].decode("utf-16-le")
        elif raw.startswith(b"\xfe\xff"):
            text = raw[2:].decode("utf-16-be")
        elif raw.startswith(b"\xef\xbb\xbf"):
            text = raw[3:].decode("utf-8")
        else:
            text = raw.decode("utf-8")
    except UnicodeError:
        return None
    return None if "\x00" in text else text


def parse_config(text):
    """Only the grounded subset: quoted `fontlib` paths, `map "$alias" = "family" Normal` and one `validNameChars` string. Backslashes
    inside quotes are literal. Sections, comments, other styles and every other directive are listed as unsupported, never given
    invented semantics, and make the whole config not evaluated."""
    result = {"fontlibs": [], "maps": [], "valid_name_chars": None, "unsupported": [], "unsupported_count": 0, "sections": False,
              "lines": 0}

    def unsupported(number, reason, body):
        result["unsupported_count"] += 1
        if len(result["unsupported"]) < MAX_LISTED_UNSUPPORTED:
            result["unsupported"].append({"line": number, "reason": reason, "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest()})

    lines = re.split(r"\r\n|\n|\r", text)
    if len(lines) > MAX_CONFIG_LINES:
        unsupported(0, "TOO_MANY_LINES", text[:0])
        return result
    for number, line in enumerate(lines, 1):
        body = line.strip(" \t")
        if not body:
            continue
        result["lines"] += 1
        if body.startswith("["):
            result["sections"] = True
            unsupported(number, "SECTION_HEADER_UNSUPPORTED", body)
            continue
        lib = _FONTLIB.fullmatch(body)
        if lib:
            if len(result["fontlibs"]) >= MAX_LIBRARIES:
                unsupported(number, "TOO_MANY_FONTLIBS", body)
            elif not _text_ok(lib.group(1), 260):
                unsupported(number, "FONTLIB_PATH_SHAPE", body)
            else:
                result["fontlibs"].append(lib.group(1))
            continue
        mapped = _MAP.fullmatch(body)
        if mapped:
            alias, family, style = mapped.groups()
            if style != "Normal":
                unsupported(number, "MAP_STYLE_UNSUPPORTED:" + style[:16], body)
            elif len(result["maps"]) >= MAX_MAPS:
                unsupported(number, "TOO_MANY_MAPS", body)
            elif not _text_ok(alias, 128) or not _text_ok(family, 128):
                unsupported(number, "MAP_VALUE_SHAPE", body)
            else:
                result["maps"].append({"alias": alias, "family": family, "style": "Normal"})
            continue
        valid = _VALID.fullmatch(body)
        if valid:
            if result["valid_name_chars"] is not None:
                unsupported(number, "DUPLICATE_VALIDNAMECHARS", body)
            else:
                chars = valid.group(1)
                result["valid_name_chars"] = {"characters": len(chars), "sha256": hashlib.sha256(chars.encode("utf-8")).hexdigest()}
            continue
        word = re.match(r"[A-Za-z]{1,24}", body)
        unsupported(number, "UNKNOWN_DIRECTIVE:" + (word.group(0) if word else "?"), body)
    return result


# ---------------------------------------------------------------- SWF / GFX libraries

def _need(data, pos, count):
    if count < 0 or pos < 0 or pos + count > len(data):
        raise _Problem("TRUNCATED", "a structure extends past its tag or container")


def _inflate(data, limit):
    inflater = zlib.decompressobj()
    try:
        out = inflater.decompress(data, limit + 1)
    except zlib.error:
        raise _Problem("INFLATE", "the zlib stream is invalid", "MALFORMED") from None
    if len(out) > limit or inflater.unconsumed_tail:
        raise _Problem("INFLATED_LIMIT", "the inflated body exceeds its declared or allowed length", "LIMIT_EXCEEDED")
    if not inflater.eof or inflater.unused_data:
        raise _Problem("INFLATE", "the zlib stream is truncated or has trailing bytes", "MALFORMED")
    return out


def _container(raw, body_budget):
    if len(raw) < 8:
        raise _Problem("HEADER", "the file is shorter than its eight-byte header")
    signature, version = raw[:3], raw[3]
    kinds = {b"FWS": ("swf", False), b"CWS": ("swf", True), b"GFX": ("gfx", False), b"CFX": ("gfx", True)}
    if signature not in kinds:
        raise _Problem("SIGNATURE", "signature " + repr(signature.decode("latin-1")) + " (LZMA, encrypted or unknown) is not supported",
                       "UNSUPPORTED_FORMAT")
    kind, compressed = kinds[signature]
    declared = struct.unpack_from("<I", raw, 4)[0]
    if declared < 8 or declared - 8 > MAX_LIBRARY_BODY or declared - 8 > body_budget[0]:
        raise _Problem("LENGTH_LIMIT", "the declared length is below the header or exceeds the inflation limit", "LIMIT_EXCEEDED")
    body = _inflate(raw[8:], declared - 8) if compressed else raw[8:]
    if len(body) != declared - 8:
        raise _Problem("LENGTH", "the declared file length differs from the actual body")
    body_budget[0] -= len(body)
    return body, {"signature": signature.decode("ascii"), "kind": kind, "version": version, "compressed": compressed,
                  "declared_length": declared, "body_bytes": len(body)}


def _name(raw):
    if raw.endswith(b"\0"):
        raw = raw[:-1]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _Problem("NAME", "a font name is not strict UTF-8") from None
    if not _text_ok(text, 255):
        raise _Problem("NAME", "a font name is empty, too long or has control characters")
    return text


def _entry(tag, ordinal, font_id, family, bold, italic, kind, reason, codes=None, glyphs=0):
    return {"tag": tag, "ordinal": ordinal, "font_id": font_id, "family": family, "bold": bold, "italic": italic, "kind": kind,
            "reason": reason, "codes": codes, "glyphs": glyphs, "ambiguous_id": False}


def _sorted_codes(codes):
    previous = -1
    for code in codes:
        if code <= previous:
            raise _Problem("CODE_TABLE", "the code table is not strictly ascending")
        if 0xD800 <= code <= 0xDFFF:
            raise _Problem("CODE_TABLE", "the code table holds a surrogate code unit, which is not a UCS-2 character")
        previous = code
    return array("H", codes)


def _skip_rect(body, pos):
    _need(body, pos, 1)
    size = (5 + 4 * (body[pos] >> 3) + 7) // 8
    _need(body, pos, size)
    return pos + size


def _font23(body, tag, ordinal, version, codes_budget):
    _need(body, 0, 5)
    font_id = body[0] | body[1] << 8
    flags, name_len = body[2], body[4]
    bold, italic = bool(flags & 1), bool(flags & 2)
    _need(body, 5, name_len)
    family = _name(body[5:5 + name_len])  # read before any gate: an unsupported or malformed font keeps the family it is known by
    try:
        return _font23_tail(body, tag, ordinal, version, codes_budget, font_id, family, flags, bold, italic, 5 + name_len)
    except _Problem as exc:
        exc.family, exc.font_id = family, font_id
        raise


def _font23_tail(body, tag, ordinal, version, codes_budget, font_id, family, flags, bold, italic, pos):
    if tag == 48 and version < 6:
        return _entry(tag, ordinal, font_id, family, None, None, "UNSUPPORTED_FORMAT", "SWF version below 6 has no UCS-2 code-table guarantee")
    if tag == 75 and version < 8:
        return _entry(tag, ordinal, font_id, family, None, None, "UNSUPPORTED_FORMAT", "DefineFont3 needs SWF version 8")
    _need(body, pos, 2)
    glyphs = body[pos] | body[pos + 1] << 8
    pos += 2
    if glyphs == 0:
        return _entry(tag, ordinal, font_id, family, bold, italic, "DEVICE_OR_EMPTY",
                      "NumGlyphs is zero: a device-only or empty font; no embedded glyph coverage is claimed")
    if not flags & 4 or flags & 0x50:
        return _entry(tag, ordinal, font_id, family, bold, italic, "UNSUPPORTED_FORMAT",
                      "an 8-bit, ANSI or ShiftJIS code table is not a UCS-2 table")
    wide, osz = bool(flags & 8), 4 if flags & 8 else 2
    table = pos
    _need(body, table, (glyphs + 1) * osz)
    offsets = struct.unpack_from("<%d%s" % (glyphs, "I" if wide else "H"), body, table)
    code_off = struct.unpack_from("<I" if wide else "<H", body, table + glyphs * osz)[0]
    if offsets[0] != (glyphs + 1) * osz or any(b <= a for a, b in zip(offsets, offsets[1:])) or code_off <= offsets[-1]:
        raise _Problem("OFFSET_TABLE", "the glyph offset table is not strictly increasing from the end of the table")
    code_start = table + code_off
    _need(body, code_start, glyphs * 2)
    codes_budget[0] -= glyphs
    if codes_budget[0] < 0:
        raise _Problem("CODES_LIMIT", "the inspected libraries exceed the total code-table limit", "LIMIT_EXCEEDED")
    codes = _sorted_codes(struct.unpack_from("<%dH" % glyphs, body, code_start))
    pos = code_start + glyphs * 2
    if flags & 0x80:  # layout: ascent, descent, leading, advance table, bounds table and kerning table must frame exactly
        _need(body, pos, 6 + glyphs * 2)
        pos += 6 + glyphs * 2
        for _ in range(glyphs):
            pos = _skip_rect(body, pos)
        _need(body, pos, 2)
        kerning = body[pos] | body[pos + 1] << 8
        pos += 2
        _need(body, pos, kerning * 6)
        pos += kerning * 6
    if pos != len(body):
        raise _Problem("LAYOUT_FRAMING", "the tag does not end exactly after its code and layout tables")
    return _entry(tag, ordinal, font_id, family, bold, italic, "EMBEDDED_UCS2_TABLE", None, codes, glyphs)


def _compact(body, ordinal, codes_budget):
    _need(body, 0, 2)
    font_id = body[0] | body[1] << 8
    fonts, known = [], [None]
    try:
        _compact_fonts(body, ordinal, codes_budget, font_id, fonts, known)
    except _Problem as exc:
        if exc.state != "MALFORMED":
            raise
        # The later records of this tag cannot be framed, so their families are unknown: the records read so far and the failing one keep
        # their names as MALFORMED entries (never covered), and one family-less MALFORMED entry stands for the unframed remainder.
        reason = exc.code + ": " + str(exc)
        fonts[:] = [_entry(1005, ordinal, font_id, f["family"], None, None, "MALFORMED", "a later record of this tag is malformed") for f in fonts]
        if known[0] is not None:
            fonts.append(_entry(1005, ordinal, font_id, known[0], None, None, "MALFORMED", reason))
        fonts.append(_entry(1005, ordinal, font_id, None, None, None, "MALFORMED", "remaining records of the tag cannot be framed: " + reason))
    return fonts


def _compact_fonts(body, ordinal, codes_budget, font_id, fonts, known):
    pos, size = 2, len(body)
    while pos < size:
        known[0] = None
        if len(fonts) >= MAX_COMPACT_FONTS_PER_TAG:
            raise _Problem("FONT_COUNT", "too many fonts in one compacted tag")
        start = pos
        end = body.find(b"\0", pos, min(size, pos + 256))
        if end < 0:
            raise _Problem("NAME", "an unterminated or overlong font name")
        family = _name(body[pos:end])
        known[0] = family
        pos = end + 1
        _need(body, pos, 18)
        flags, _nominal, _ascent, _descent, _leading, glyphs, glyph_bytes = struct.unpack_from("<HHhhhII", body, pos)
        pos += 18
        if glyphs > MAX_GLYPHS or glyph_bytes > size - pos:
            raise _Problem("GLYPH_BLOCK", "the glyph count or glyph byte block exceeds its tag")
        low, high = pos - start, pos - start + glyph_bytes
        pos += glyph_bytes
        _need(body, pos, glyphs * 8)
        codes = []
        for i in range(glyphs):
            code, _advance, offset = struct.unpack_from("<HhI", body, pos + 8 * i)
            if not low <= offset < high:
                raise _Problem("GLYPH_OFFSET", "a glyph offset lies outside its font's glyph byte block")
            codes.append(code)
        pos += glyphs * 8
        _need(body, pos, 1)
        extra = body[pos] & 3
        _need(body, pos, 1 + extra)
        kerning = body[pos] >> 2
        for i in range(extra):
            kerning |= body[pos + 1 + i] << (6 + 8 * i)
        pos += 1 + extra
        _need(body, pos, kerning * 6)
        pos += kerning * 6
        bold, italic = bool(flags & 2), bool(flags & 1)
        if glyphs == 0:
            fonts.append(_entry(1005, ordinal, font_id, family, bold, italic, "DEVICE_OR_EMPTY",
                                "no embedded glyphs; no coverage is claimed"))
        elif flags & ~3:
            fonts.append(_entry(1005, ordinal, font_id, family, None, None, "UNSUPPORTED_FORMAT", "unknown font flag bits"))
        else:
            codes_budget[0] -= glyphs
            if codes_budget[0] < 0:
                raise _Problem("CODES_LIMIT", "the inspected libraries exceed the total code-table limit", "LIMIT_EXCEEDED")
            fonts.append(_entry(1005, ordinal, font_id, family, bold, italic, "EMBEDDED_UCS2_TABLE", None, _sorted_codes(codes), glyphs))
    known[0] = None
    if not fonts:
        raise _Problem("FONT_COUNT", "a compacted tag without a font")


def _info_name(body, tag, ordinal):
    """The family of a DefineFontInfo/DefineFontInfo2, only so that an alias naming it is reported as unsupported, never covered."""
    try:
        _need(body, 0, 3)
        length = body[2]
        _need(body, 3, length)
        return _entry(tag, ordinal, body[0] | body[1] << 8, _name(body[3:3 + length]), None, None, "UNSUPPORTED_FORMAT", _UNSUPPORTED_TAGS[tag])
    except _Problem:
        return _entry(tag, ordinal, None, None, None, None, "UNSUPPORTED_FORMAT", _UNSUPPORTED_TAGS[tag])


def _font4_name(body, ordinal):
    try:
        _need(body, 0, 4)
        end = body.find(b"\0", 3, min(len(body), 3 + 256))
        if end < 0:
            raise _Problem("NAME", "unterminated")
        return _entry(91, ordinal, body[0] | body[1] << 8, _name(body[3:end]), None, None, "UNSUPPORTED_FORMAT", _UNSUPPORTED_TAGS[91])
    except _Problem:
        return _entry(91, ordinal, None, None, None, None, "UNSUPPORTED_FORMAT", _UNSUPPORTED_TAGS[91])


def parse_library(raw, body_budget, codes_budget):
    """One SWF/GFX library: its container facts and every font tag as an explicit entry. A container, framing or limit problem makes the
    whole library unusable (state != INSPECTED); a problem inside one font tag makes only that tag MALFORMED."""
    result = {"state": "INSPECTED", "reason": None, "container": None, "tags": 0, "fonts": [], "font_related_tags": {}, "gaps": []}
    try:
        body, container = _container(raw, body_budget)
        result["container"] = container
        _need(body, 0, 1)
        pos = (5 + 4 * (body[0] >> 3) + 7) // 8 + 4  # RECT, frame rate, frame count
        total, version, ordinal = len(body), container["version"], 0
        counts, fonts, texture, imports = {}, [], 0, 0
        while True:
            _need(body, pos, 2)
            header = body[pos] | body[pos + 1] << 8
            pos += 2
            code, length = header >> 6, header & 63
            if length == 63:
                _need(body, pos, 4)
                length = struct.unpack_from("<I", body, pos)[0]
                pos += 4
            _need(body, pos, length)
            ordinal += 1
            if ordinal > MAX_TAGS:
                raise _Problem("TAG_LIMIT", "too many tags", "LIMIT_EXCEEDED")
            if code == 0:
                if length != 0 or pos != total:
                    raise _Problem("END_TAG", "the End tag is not empty or is followed by bytes")
                break
            name = _FONT_TAGS.get(code)
            if name is not None:
                counts[name] = counts.get(name, 0) + 1
            if code in (48, 75, 1005, 10, 13, 62, 91):
                data = body[pos:pos + length]
                try:
                    if code in (48, 75):
                        fonts.append(_font23(data, code, ordinal, version, codes_budget))
                    elif code == 1005:
                        fonts.extend(_compact(data, ordinal, codes_budget))
                    elif code == 91:
                        fonts.append(_font4_name(data, ordinal))
                    elif code == 10:
                        fonts.append(_entry(10, ordinal, data[0] | data[1] << 8 if len(data) >= 2 else None, None, None, None,
                                            "UNSUPPORTED_FORMAT", _UNSUPPORTED_TAGS[10]))
                    else:
                        fonts.append(_info_name(data, code, ordinal))
                except _Problem as exc:
                    if exc.state != "MALFORMED":
                        raise
                    fonts.append(_entry(code, ordinal, exc.font_id, exc.family, None, None, "MALFORMED", exc.code + ": " + str(exc)))
                if len(fonts) > MAX_FONTS_PER_LIBRARY:
                    raise _Problem("FONT_LIMIT", "too many font entries", "LIMIT_EXCEEDED")
            elif code == 1002:
                texture += 1
            elif code in (57, 71):
                imports += 1
            pos += length
    except _Problem as exc:
        result.update(state=exc.state, reason=exc.code + ": " + str(exc), fonts=[], gaps=[])
        return result
    ids = {}
    for font in fonts:
        if font["tag"] in (48, 75, 1005) and font["font_id"] is not None:
            ids.setdefault(font["font_id"], set()).add(font["ordinal"])
    for font in fonts:
        font["ambiguous_id"] = font["tag"] in (48, 75, 1005) and font["font_id"] is not None and len(ids[font["font_id"]]) > 1
    result["tags"], result["fonts"], result["font_related_tags"] = ordinal, fonts, counts
    gaps = ["GLYPH_SHAPES_NOT_VALIDATED"]
    if texture:
        gaps.append("FONT_TEXTURE_INFO_PRESENT")
    if imports:
        gaps.append("IMPORT_ASSETS_PRESENT")
    if any(font["kind"] in ("UNSUPPORTED_FORMAT", "MALFORMED") for font in fonts):
        gaps.append("UNPARSED_FONT_TAGS_PRESENT")
    result["gaps"] = gaps
    return result


def _codes_json(codes):
    if codes is None or not len(codes):
        return None
    ranges, start, previous = 1, codes[0], codes[0]
    for code in codes[1:]:
        if code != previous + 1:
            ranges += 1
        previous = code
    return {"count": len(codes), "min": codes[0], "max": codes[-1], "ranges": ranges,
            "sha256": hashlib.sha256(struct.pack("<%dH" % len(codes), *codes)).hexdigest()}


def _font_json(index, font):
    return {"index": index, "tag": font["tag"], "tag_name": _FONT_TAGS.get(font["tag"], str(font["tag"])), "font_id": font["font_id"],
            "family": font["family"], "bold": font["bold"], "italic": font["italic"], "kind": font["kind"], "reason": font["reason"],
            "glyphs": font["glyphs"], "ambiguous_id": font["ambiguous_id"], "codes": _codes_json(font["codes"])}


# ---------------------------------------------------------------- inspection of one selection

def _config_block(selection, record):
    return {"requested": selection["config"], "resolution": record["state"], "provider": record["winner"], "shadowed": record["shadowed"],
            "parse": "NOT_READ", "reason": None, "fontlibs": [], "maps": [], "valid_name_chars": None, "unsupported": [],
            "unsupported_count": 0, "sections": False, "lines": 0}


def inspect(api, context, font_in, packed=None):
    """The frozen, deterministic observation of one explicit selection: the config and library winners, their bytes' parse and the
    per-library font entries. Reads only through the audited receipt readers; produces JSON-ready `block` and the in-memory font
    tables `evaluate` needs. Nothing here depends on the corpus. packed(fresh) is caller-injected; this module never imports
    the model producer. Each returned view resolves the config and batches its libraries, with no recheck cache reuse."""
    selection = font_in["selection"]
    located = _locate(api, context, [selection["config"]])
    view = None if packed is None else packed(False)
    if view is not None:
        view["resolve"](located)
    record = located[selection["config"].casefold()]
    config = _config_block(selection, record)
    if "shadowed_packed" in record:
        config["shadowed_packed"] = record["shadowed_packed"]
    parsed, libraries, fonts, ok = None, [], [], False
    if record["state"] in ("PACKED_UNRESOLVED", "TOO_LARGE"):
        config["parse"] = "TOO_LARGE" if record["state"] == "TOO_LARGE" else "NOT_READ"
        config["reason"] = record["reason"]
        config.update({key: record[key] for key in ("outcome", "packed_providers")})
    elif record["state"] != "WINNER":
        config["reason"] = {"ABSENT": ("no receipt-known loose winner or packed provider in the usable archive model; "
                                     "base-game, Creation Club or external providers remain unresolved"
                                     if view is not None and view["usable"] else
                                     "no receipt-known loose winner (packed, base-game or external providers are not resolved)"),
                            "CLASH": "file/folder providers of this path clash", "AMBIGUOUS_NAME": "provider spellings are not one NTFS name"}[record["state"]]
    elif record["winner"]["bytes"] > MAX_CONFIG_BYTES:
        config["parse"], config["reason"] = "TOO_LARGE", ("the extracted config exceeds its byte limit and was not parsed"
                                                           if "_packed_raw" in record else "the config exceeds its byte limit and was not read")
    else:
        text = decode_config(_read(api, context, record, "font config"))
        if text is None:
            config["parse"], config["reason"] = "UNSUPPORTED_ENCODING", "only strict UTF-8 or UTF-16 with BOM without NUL characters is supported"
        else:
            parsed = parse_config(text)
            config.update(parse="SUPPORTED_SUBSET" if not parsed["unsupported_count"] and not parsed["sections"] else "UNSUPPORTED_DIRECTIVES",
                          fontlibs=list(parsed["fontlibs"]), maps=list(parsed["maps"]), valid_name_chars=parsed["valid_name_chars"],
                          unsupported=parsed["unsupported"], unsupported_count=parsed["unsupported_count"], sections=parsed["sections"],
                          lines=parsed["lines"])
            ok = config["parse"] == "SUPPORTED_SUBSET"
    if ok:
        libraries, fonts = _libraries(api, context, parsed["fontlibs"], view)
    block = {"schema": BLOCK_SCHEMA,
             "selection": {"name": SELECTION_FILE, "bytes": len(font_in["raw"]), "sha256": font_in["sha256"], "config": selection["config"],
                           "aliases": list(selection["aliases"]), "untrusted_evidence": list(selection["evidence"])},
             "producer": {"module": "tools/font_coverage.py", "sha256": producer_sha256(), "parser": PARSER},
             "limits": {k: v for k, v in LIMITS.items() if view is not None or k != "packed_member_bytes"},
             "provenance": PROVENANCE, "config": config, "libraries": [lib["json"] for lib in libraries],
             "summary": _summary(libraries, fonts), "gaps": list(COVERAGE_GAPS), "acceptance": dict(ACCEPTANCE)}
    if view is not None:
        block["packed"] = {k: view[k] for k in ("model", "usable", "reason")}
        if view["usable"]:
            block["provenance"] = ("receipt-known loose winners by receipt priority and, where resolved, packed providers selected by a "
                                   "runtime-unqualified archive precedence model; actual game VFS/INI/base-game/Creation Club behavior "
                                   "is not observed, and an unresolved library leaves its font winner unknown")
            block["gaps"][1] = "fonts: " + block["provenance"]
        else:
            block["gaps"].append("FONT_PACKED_NOT_ANALYSED")
        if any((entry["provider"] or {}).get("packed") or entry.get("shadowed_packed")
               for entry in [config, *block["libraries"]]):
            block["gaps"].append("FONT_PACKED_PRECEDENCE_MODELLED")
    by_family, maps = {}, {}
    for font in fonts:
        font["norm"] = None if font["family"] is None else _norm_family(font["family"])
        if font["family"] is not None:
            by_family.setdefault(font["family"], []).append(font)
    for item in config["maps"]:
        maps.setdefault(item["alias"], []).append(item)
    return {"block": block, "block_sha256": frozen_digest(block), "selection": selection, "config_ok": ok, "maps": maps,
            "libraries": libraries, "fonts": fonts, "by_family": by_family,
            "unresolved": sum(1 for lib in libraries if lib["json"]["state"] != "INSPECTED"),
            "family_less": _family_less(fonts), "imports": _imports(libraries)}


def _libraries(api, context, directives, packed=None):
    libraries, fonts, seen_keys, seen_folds = [], [], {}, {}
    for directive in directives:
        lib = {"json": {"directive": directive, "path": None, "state": "PATH_UNSUPPORTED", "reason": None, "provider": None, "shadowed": [],
                        "container": None, "tags": 0, "fonts": [], "font_related_tags": {}, "gaps": []}, "fonts": []}
        libraries.append(lib)
        try:
            parts = _interface_parts(api, directive, True)
            if not parts[-1].casefold().endswith((".swf", ".gfx")):
                raise FontError("PATH", "a font library is a .swf or .gfx file")
        except FontError as exc:
            lib["json"]["reason"] = str(exc)
            continue
        path = "/".join(parts)
        lib["json"]["path"] = path
        keyed, folded = _ntfs_key(api, parts), path.casefold()
        firsts = [x for x in (seen_keys.get(keyed), seen_folds.get(folded)) if x is not None]
        if firsts:
            if all(x[1] == folded and x[2] == keyed for x in firsts):
                lib["json"]["state"], lib["json"]["reason"] = "DUPLICATE_FONTLIB", "the same library path is named twice; the second is not read"
            else:  # NTFS name equivalence and casefold grouping disagree about two directives: neither is read
                for other in [x[0] for x in firsts] + [lib]:
                    other["json"]["state"] = "PATH_AMBIGUOUS_NAME"
                    other["json"]["reason"] = "two library paths are the same name under NTFS or casefold but not under both; neither is read"
            continue
        seen_keys[keyed] = seen_folds[folded] = (lib, folded, keyed)
        lib["json"]["state"] = "PENDING"
    wanted = [lib["json"]["path"] for lib in libraries if lib["json"]["state"] == "PENDING"]
    located = _locate(api, context, wanted) if wanted else {}
    if packed is not None and located:
        packed["resolve"](located)  # all needed libraries of each container in one hash-bound extraction
    # Budgets are shared by all libraries and conservatively consumed: what a library used before it failed to parse stays used, so a
    # later library can hit a limit because of it. A refusal is never retried with a refunded budget.
    body_budget, codes_budget, entries_budget, total_bytes = [MAX_TOTAL_BODY], [MAX_TOTAL_CODES], [MAX_TOTAL_FONT_ENTRIES], 0
    for index, lib in enumerate(libraries):
        out = lib["json"]
        if out["state"] != "PENDING":
            continue
        record = located[out["path"].casefold()]
        out["provider"], out["shadowed"] = record["winner"], record["shadowed"]
        if "shadowed_packed" in record:
            out["shadowed_packed"] = record["shadowed_packed"]
        if record["state"] in ("PACKED_UNRESOLVED", "TOO_LARGE"):
            out["state"], out["reason"] = record["state"], record["reason"]
            out.update({key: record[key] for key in ("outcome", "packed_providers")})
            continue
        if record["state"] != "WINNER":
            out["state"] = "NO_LOOSE_WINNER" if record["state"] == "ABSENT" else "PATH_" + record["state"]
            out["reason"] = {"ABSENT": ("no receipt-known loose winner or packed provider in the usable archive model; "
                                      "base-game, Creation Club or external providers remain unresolved"
                                      if packed is not None and packed["usable"] else
                                      "no receipt-known loose winner: a packed, base-game, Creation Club or INI-listed provider is not resolved"),
                             "CLASH": "file/folder providers of this path clash",
                             "AMBIGUOUS_NAME": "provider spellings are not one NTFS name"}[record["state"]]
            continue
        member = record["winner"].get("packed", {}).get("member")
        if member is not None and member["stored_bytes"] > MAX_PACKED_MEMBER_BYTES:
            out["state"], out["reason"] = "TOO_LARGE", "packed member stored bytes exceed the codec's 16 MiB limit"
            continue
        size = len(record["_packed_raw"]) if member is not None else record["winner"]["bytes"]
        if size > MAX_LIBRARY_BYTES:
            out["state"], out["reason"] = "TOO_LARGE", "the library exceeds its byte limit and was not read"
            continue
        if total_bytes + size > MAX_TOTAL_LIBRARY_BYTES:
            out["state"], out["reason"] = "AGGREGATE_LIMIT", ("the aggregate library byte limit would be exceeded; extracted member not parsed"
                                                              if member is not None else "the aggregate library byte limit would be exceeded; not read")
            continue
        total_bytes += size
        parsed = parse_library(_read(api, context, record, "font library"), body_budget, codes_budget)
        if len(parsed["fonts"]) > entries_budget[0]:  # keeps the frozen manifest block bounded
            parsed = dict(parsed, state="LIMIT_EXCEEDED", reason="FONT_ENTRY_LIMIT: more font entries than the total listing limit", fonts=[], gaps=[])
        entries_budget[0] -= len(parsed["fonts"])
        out.update(state=parsed["state"], reason=parsed["reason"], container=parsed["container"], tags=parsed["tags"],
                   font_related_tags=parsed["font_related_tags"], gaps=parsed["gaps"],
                   fonts=[_font_json(i, font) for i, font in enumerate(parsed["fonts"])])
        for i, font in enumerate(parsed["fonts"]):
            font["lib"], font["index"] = index, i
            lib["fonts"].append(font)
            fonts.append(font)
    return libraries, fonts


def _norm_family(name):
    """Case and whitespace insensitive spelling of a family name. How the engine really compares names is not established, so spellings
    that are equal only in this sense are treated as possible competitors, never as the same or as different families."""
    return " ".join(name.split()).casefold()


def _family_less(fonts):
    """Unsupported or malformed font tags whose family could not be recovered: each may define any family, so the candidate set is unknown."""
    return sum(1 for font in fonts if font["family"] is None and font["kind"] in ("UNSUPPORTED_FORMAT", "MALFORMED"))


def _imports(libraries):
    """Inspected libraries with ImportAssets: an imported font may define or replace any family."""
    return sum(1 for lib in libraries if "IMPORT_ASSETS_PRESENT" in lib["json"]["gaps"])


def _summary(libraries, fonts):
    kinds = {}
    for font in fonts:
        kinds[font["kind"]] = kinds.get(font["kind"], 0) + 1
    return {"libraries": len(libraries), "libraries_inspected": sum(1 for lib in libraries if lib["json"]["state"] == "INSPECTED"),
            "libraries_unresolved_or_unusable": sum(1 for lib in libraries if lib["json"]["state"] != "INSPECTED"),
            "font_entries": len(fonts), "font_kinds": kinds, "fonts_without_family": _family_less(fonts),
            "libraries_with_imports": _imports(libraries)}


def recheck(api, font_in, state, context, packed=None):
    """Before any publication: the selection bytes and identity, then the whole observation, must be exactly the frozen ones."""
    raw, identity = api.tm_plain_file(font_in["path"], MAX_SELECTION_BYTES, "font selection recheck", font_in["budget"])
    if raw != font_in["raw"] or identity != font_in["identity"]:
        raise FontError("SELECTION_CHANGED", "the font selection changed after it was frozen")
    later = inspect(api, context, font_in, None if packed is None else lambda fresh: packed(fresh=True))
    if later["block"] != state["block"] or later["block_sha256"] != state["block_sha256"]:
        raise FontError("SOURCE_CHANGED", "the font config, library winners or their bytes changed after they were frozen")


# ---------------------------------------------------------------- corpus

class Corpus:
    """A bounded text corpus reduced to code points. A surrogate is refused, C0/C1 controls are counted but never required, an empty
    corpus is never a vacuous success and code points beyond UCS-2 are counted as outside it."""

    def __init__(self, kind, gaps):
        self.kind, self.gaps = kind, list(gaps)
        self.codepoints, self.strings, self.chars, self.controls = set(), 0, 0, 0
        self._rows, self._written = [], hashlib.sha256()

    def add_text(self, text, written=False):
        """Counts one text. With written=True it is also a value of a loose table the build writes and enters the length-prefixed
        written_table_values_sha256 stream, in the order given."""
        if not isinstance(text, str):
            raise FontError("CORPUS", "a corpus text is not a string")
        self.chars += len(text)
        if self.chars > MAX_CORPUS_CHARS:
            raise FontError("CORPUS_LIMIT", "the corpus exceeds its character limit")
        distinct = set(text)
        for ch in distinct:
            if 0xD800 <= ord(ch) <= 0xDFFF:
                raise FontError("SURROGATE", "a corpus text holds an unpaired surrogate code unit")
        controls = {ch for ch in distinct if unicodedata.category(ch) == "Cc"}
        self.controls += sum(text.count(ch) for ch in controls)
        self.codepoints.update(ord(ch) for ch in distinct - controls)
        self.strings += 1
        if written:
            data = text.encode("utf-8")
            self._written.update(struct.pack("<I", len(data)) + data)

    def add_row(self, identifier, text, count=True):
        """A row bound by identity and exact text. With count=False only the binding is recorded (its characters are counted elsewhere, for
        example as part of a merged table value), so no text is counted twice."""
        if not isinstance(identifier, str) or not isinstance(text, str):
            raise FontError("CORPUS", "a corpus row needs a string identity and text")
        self._rows.append((identifier, text))
        if count:
            self.add_text(text)

    def summary(self):
        rows = hashlib.sha256()
        for identifier, text in sorted(self._rows):
            a, b = identifier.encode("utf-8"), text.encode("utf-8")
            rows.update(struct.pack("<I", len(a)) + a + struct.pack("<I", len(b)) + b)
        ordered = sorted(self.codepoints)
        return {"kind": self.kind, "strings": self.strings, "characters": self.chars, "excluded_controls": self.controls,
                "distinct_codepoints": len(ordered), "outside_ucs2": sum(1 for cp in ordered if cp > 0xFFFF),
                "codepoints_sha256": hashlib.sha256(struct.pack("<%dI" % len(ordered), *ordered)).hexdigest(),
                "rows": {"count": len(self._rows), "sha256": rows.hexdigest()},
                "written_table_values_sha256": self._written.hexdigest(), "empty": not ordered, "gaps": list(self.gaps)}


# ---------------------------------------------------------------- evaluation

def _cp(code):
    return "U+%04X" % code


def _membership(codes, ordered):
    missing = []
    for cp in ordered:
        if cp > 0xFFFF:
            missing.append(cp)
            continue
        i = bisect.bisect_left(codes, cp)
        if i == len(codes) or codes[i] != cp:
            missing.append(cp)
    return missing


def _font_ref(state, font):
    """The JSON detail of one font entry. Computed once per entry; the dict is shared between results and must never be mutated."""
    ref = font.get("ref")
    if ref is None:
        lib = state["libraries"][font["lib"]]["json"]
        ref = {"library": font["lib"], "library_path": lib["path"], "font_index": font["index"], "tag": font["tag"],
               "tag_name": _FONT_TAGS.get(font["tag"], str(font["tag"])), "font_id": font["font_id"], "family": font["family"],
               "bold": font["bold"], "italic": font["italic"], "kind": font["kind"], "codes": _codes_json(font["codes"])}
        font["ref"], font["ref_bytes"] = ref, canonical(ref)
    return ref


def _pool_listing(state, pool, ordered, advisory):
    """Bounded details of one alias's COMPLETE candidate pool: at most MAX_LISTED_CANDIDATES are listed, but the exact total and a digest of
    the metadata of every candidate are always recorded, and truncation is explicit. The selection itself always considered the whole
    pool; the advisory per-candidate missing counts (listed candidates only) are never merged into a coverage claim."""
    digest = hashlib.sha256(struct.pack("<I", len(pool)))
    listed = []
    for number, font in enumerate(pool):
        ref = _font_ref(state, font)
        digest.update(struct.pack("<I", len(font["ref_bytes"])) + font["ref_bytes"])
        if number < MAX_LISTED_CANDIDATES:
            if advisory and font["kind"] == "EMBEDDED_UCS2_TABLE":
                ref = dict(ref, advisory_missing=len(_membership(font["codes"], ordered)))
            listed.append(ref)
    return {"candidates": listed, "candidates_total": len(pool), "candidates_sha256": digest.hexdigest(),
            "candidates_truncated": len(pool) > len(listed)}


def _alias_result(state, alias, ordered):
    gaps = {"GLYPH_SHAPES_NOT_VALIDATED"}
    result = {"alias": alias, "state": None, "config_map": None, "font": None, "membership": None, "summary_blockers": [], "gaps": None}
    result.update(_pool_listing(state, [], ordered, False))

    def finish(label):
        result["state"], result["gaps"] = label, sorted(gaps)
        return result

    if not state["config_ok"]:
        gaps.add("CONFIG_NOT_EVALUATED")
        return finish("CONFIG_NOT_EVALUATED")
    entries = state["maps"].get(alias, [])
    if not entries:
        gaps.add("NOT_MAPPED_IN_CONFIG")
        if any(name.casefold() == alias.casefold() for name in state["maps"]):
            gaps.add("NEAR_ALIAS_NAME_NOT_USED")
        return finish("NOT_MAPPED_IN_CONFIG")
    if len(entries) > 1:
        gaps.add("MAP_DUPLICATE")
        return finish("MAP_AMBIGUOUS")
    if any(name != alias and _norm_family(name) == _norm_family(alias) for name in state["maps"]):
        gaps.add("NEAR_ALIAS_NAME_COMPETITOR")  # how the engine compares alias names is not established
        return finish("MAP_AMBIGUOUS")
    family = entries[0]["family"]
    result["config_map"] = {"family": family, "style": entries[0]["style"]}
    candidates = state["by_family"].get(family, [])
    # The font winner is KNOWN only when nothing outside the inspected, exactly spelled entries could also define the family.
    norm = _norm_family(family)
    near = [f for f in state["fonts"] if f["family"] is not None and f["family"] != family and f["norm"] == norm]
    blockers = []
    if state["unresolved"]:
        blockers.append("UNRESOLVED_CONFIG_LIBRARIES")  # an unresolved, unread or unusable library may define the family
    if state["family_less"]:
        blockers.append("FAMILY_LESS_UNPARSED_FONT_TAGS")  # an unsupported or malformed tag whose family is unknown may define it
    if state["imports"]:
        blockers.append("LIBRARY_IMPORTS_PRESENT")  # an imported font may define or replace it
    if near:
        blockers.append("NEAR_FAMILY_NAME_COMPETITOR")  # equal only ignoring case or whitespace
    if blockers:
        gaps.update(blockers)
        if not candidates:
            gaps.add("FAMILY_NOT_IN_INSPECTED_LIBRARIES")
        result.update(_pool_listing(state, candidates + near, ordered, True))
        return finish("FONT_WINNER_UNRESOLVED")
    result.update(_pool_listing(state, candidates, ordered, False))
    normal = [f for f in candidates if f["bold"] is False and f["italic"] is False and f["kind"] in ("EMBEDDED_UCS2_TABLE", "DEVICE_OR_EMPTY")]
    unknown = [f for f in candidates if f["kind"] in ("UNSUPPORTED_FORMAT", "MALFORMED")]
    selectable = normal + unknown
    if not candidates:
        gaps.add("FAMILY_NOT_IN_INSPECTED_LIBRARIES")
        return finish("FAMILY_NOT_FOUND")
    if not selectable:
        gaps.add("FAMILY_STYLE_NOT_NORMAL")
        return finish("NO_NORMAL_STYLE_FONT")
    if len(selectable) > 1:
        gaps.add("FAMILY_AMBIGUOUS")
        chosen = {id(f) for f in selectable}  # the competing entries are listed first; advisory per candidate only, never a union
        result.update(_pool_listing(state, selectable + [f for f in candidates if id(f) not in chosen], ordered, True))
        return finish("FONT_AMBIGUOUS")
    font = selectable[0]
    result["font"] = _font_ref(state, font)
    dependency = {"FONT_TEXTURE_INFO_PRESENT": "LIBRARY_TEXTURE_INFO_PRESENT", "UNPARSED_FONT_TAGS_PRESENT": "LIBRARY_UNPARSED_FONT_TAGS"}
    for gap in state["libraries"][font["lib"]]["json"]["gaps"]:
        gaps.add(dependency.get(gap, gap))
        if gap in dependency:  # still evaluated, but never counted as fully present by the summary flags
            result["summary_blockers"].append(dependency[gap])
    result["summary_blockers"].sort()
    if font["kind"] in ("UNSUPPORTED_FORMAT", "MALFORMED"):
        gaps.add("FAMILY_DEFINED_BY_UNSUPPORTED_ENTRY")
        return finish("FAMILY_DEFINED_BY_UNSUPPORTED_ENTRY")
    if font["kind"] == "DEVICE_OR_EMPTY":
        gaps.add("DEVICE_ONLY_OR_EMPTY_FONT")
        return finish("DEVICE_ONLY_OR_EMPTY_FONT")
    if font["ambiguous_id"]:
        gaps.add("FONT_ID_DEFINED_TWICE")
        return finish("FONT_AMBIGUOUS")
    if not ordered:
        gaps.add("CORPUS_EMPTY")
        return finish("CORPUS_EMPTY")
    missing = _membership(font["codes"], ordered)
    outside = sum(1 for cp in missing if cp > 0xFFFF)
    if missing:
        gaps.add("CORPUS_CODEPOINTS_MISSING")
    if outside:
        gaps.add("CORPUS_OUTSIDE_UCS2")
    result["membership"] = {"corpus_codepoints": len(ordered), "present": len(ordered) - len(missing), "missing": len(missing),
                            "outside_ucs2": outside, "missing_sample": [_cp(cp) for cp in missing[:MISSING_SAMPLE]],
                            "missing_sha256": hashlib.sha256(struct.pack("<%dI" % len(missing), *missing)).hexdigest(),
                            "all_present": not missing}
    return finish("MEMBERSHIP_EVALUATED")


def evaluate(state, corpus):
    """Conservative per-alias code-table membership of the corpus. No input or output (only per-entry detail caches inside `state`).
    Never reports a pass: every acceptance flag stays False. An alias is evaluated only with a KNOWN winner (see the module docstring:
    no unresolved library, family-less unparsed tag, import or near-name competitor) that is one unique, supported, embedded
    normal-style font; its summary flags exclude aliases with dependency gaps."""
    if corpus.kind not in (SOURCE_KIND, TARGET_KIND):
        raise FontError("CORPUS", "unknown corpus kind")
    ordered = sorted(corpus.codepoints)
    aliases = [_alias_result(state, alias, ordered) for alias in state["selection"]["aliases"]]
    counts = {}
    for item in aliases:
        counts[item["state"]] = counts.get(item["state"], 0) + 1
    evaluated = [item for item in aliases if item["state"] == "MEMBERSHIP_EVALUATED"]
    # only an alias with a known winner, no dependency gap and no missing corpus code point counts as fully present
    all_present = [item for item in evaluated if item["membership"]["all_present"] and not item["summary_blockers"]]
    gaps = list(state["block"]["gaps"])
    if corpus.kind == SOURCE_KIND:
        gaps.append("this is the advisory coverage of the exported SOURCE strings, never of the translated target text")
    result = {"schema": RESULT_SCHEMA, "kind": corpus.kind, "selection_sha256": state["block"]["selection"]["sha256"],
              "frozen_block_sha256": state["block_sha256"], "corpus": corpus.summary(), "aliases": aliases,
              "summary": {"aliases": len(aliases), "aliases_evaluated": len(evaluated), "aliases_not_evaluated": len(aliases) - len(evaluated),
                          "aliases_with_dependency_gaps": sum(1 for item in evaluated if item["summary_blockers"]),
                          "aliases_all_codepoints_present": len(all_present), "states": counts,
                          "static_table_membership_all_present": bool(ordered) and len(all_present) == len(aliases)},
              "membership_only": True, "gaps": gaps, "acceptance": dict(ACCEPTANCE)}
    if len(canonical(result)) > MAX_RESULT_BYTES:  # refused here, before any report or publication; nothing is truncated into a claim
        raise FontError("RESULT_LIMIT", "the serialized coverage result exceeds its " + str(MAX_RESULT_BYTES) + "-byte limit")
    return result


# ---------------------------------------------------------------- manifest shape (producer, launcher and admission agree on it)

def check_manifest(manifest, artifact):
    """The font blocks of a queue (artifact=False) or built-artifact (artifact=True) manifest: schemas, kinds, one frozen block, every
    acceptance flag exactly False. It decides nothing about coverage; it only refuses a manifest that claims more than membership."""
    block, source, target = manifest.get("font_selection"), manifest.get("font_source_coverage"), manifest.get("font_target_coverage")
    if not isinstance(block, dict) or block.get("schema") != BLOCK_SCHEMA or not isinstance(source, dict) or \
            source.get("schema") != RESULT_SCHEMA or source.get("kind") != SOURCE_KIND:
        raise FontError("MANIFEST", "the manifest lacks its frozen font selection or source coverage block")
    blocks = [block, source]
    if artifact:
        if not isinstance(target, dict) or target.get("schema") != RESULT_SCHEMA or target.get("kind") != TARGET_KIND:
            raise FontError("MANIFEST", "a built artifact needs its target coverage block")
        blocks.append(target)
    elif target is not None:
        raise FontError("MANIFEST", "a queue manifest cannot carry target coverage")
    for item in blocks:
        flags = item.get("acceptance")
        if not isinstance(flags, dict) or set(flags) != set(ACCEPTANCE) or any(value is not False for value in flags.values()):
            raise FontError("MANIFEST", "a font block claims acceptance, selection or coverage it cannot establish")
    digest = frozen_digest(block)
    if any(item.get("frozen_block_sha256") != digest for item in blocks[1:]):
        raise FontError("MANIFEST", "a coverage result does not bind the frozen font selection block")
    return block


# ---------------------------------------------------------------- font-library SWF proof (G4FA, DESIGN-G4FA r5 section 5)
# A pure check of one SWF font library against the closed tag list of the amendment's font item (3) and, only for the three files
# it names, the pinned tags of its item 5. It reads no file, writes nothing and decides no rights: it answers "are these exact bytes
# admissible" and nothing about what the bytes do. FONT_PINNED_EXCEPTIONS must equal the item-5 table of the committed amendment
# section whose digest is in autonomy.FONT_ROUTE_AMENDMENT_SHA256 (tests compare them); a policy row can never add to it.

FONT_SWF_INPUT_LIMIT = 32 << 20     # compressed (or plain) bytes of one library (observed maximum 12,553,647)
FONT_SWF_BODY_LIMIT = 64 << 20      # inflated body (observed maximum 17,646,402)
FONT_SWF_MAX_TAGS = 4096
FONT_SWF_TAG_LIMIT = 48 << 20       # one tag body (observed maximum 15,110,498)
# 0 End, 1 ShowFrame, 9 SetBackgroundColor, 69 FileAttributes, 77 Metadata, 48 DefineFont2, 75 DefineFont3, 73 DefineFontAlignZones,
# 88 DefineFontName, 56 ExportAssets, 26 PlaceObject2 (clip actions clear), 74 CSMTextSettings
FONT_GENERAL_TAGS = frozenset({0, 1, 9, 26, 48, 56, 69, 73, 74, 75, 77, 88})
FONT_PINNED_EXCEPTIONS = {
    "35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2": {
        "sha256": "35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2",
        "header_sha256": "b6d1921ab8c8dc64613f5713579171c17096e978555e98c947a335c550b46731", "tags_total": 16,
        "pinned_tags": [
            {"index": 0, "code": 69, "length": 4, "long_form": False, "sha256": "0623ccb9b1619bd388284a438034d8cb6431964ba727d8b1c450303105735488"},
            {"index": 2, "code": 65, "length": 4, "long_form": False, "sha256": "1fd6f3f462ab087f59033a9831ed96c8cae01b3b3f83959f81578f0e2ae4514b"},
            {"index": 4, "code": 41, "length": 26, "long_form": False, "sha256": "8c79ba29a403027c8ea94c214cfa711d337dca739a75f95ddf1c3e95d540dec4"},
            {"index": 5, "code": 43, "length": 12, "long_form": False, "sha256": "55f7e70e0241db31eefb481f7088c6b35b6356261b0126953af4992233b7654c"},
            {"index": 10, "code": 82, "length": 942, "long_form": True, "sha256": "294a06a8f3f5e7a53839d68ac67a6d96ac2b16db46ba1c661ed94b4645bf51c2"},
            {"index": 11, "code": 76, "length": 66, "long_form": True, "sha256": "0843b2b3dc4f10bb8a1b50c38d47a4ca44a0a15975f0395339f7e2c563967585"}]},
    "3982e64f7700ba8942b0190039e70da16537ff41bef803241ef9ad3aba1a6e70": {
        "sha256": "3982e64f7700ba8942b0190039e70da16537ff41bef803241ef9ad3aba1a6e70",
        "header_sha256": "12002d72c8b6588ab31abfa352ea97496ca099cb7a9c37ae218351865c5b4ccb", "tags_total": 12,
        "pinned_tags": [
            {"index": 6, "code": 37, "length": 460, "long_form": True, "sha256": "a47f9f7bd583d7c53a6c9b43323a82d7b04476ffb6cf88681ec6374c9b8db752"}]},
    "787f419241366287d75abc3f45ae2c20aa8713ed748d7c2773d4234c1daac8f0": {
        "sha256": "787f419241366287d75abc3f45ae2c20aa8713ed748d7c2773d4234c1daac8f0",
        "header_sha256": "1126d86357649631ecf665126109eb16e1cf250bfb02217af6dfd8fa47b8858f", "tags_total": 12,
        "pinned_tags": [
            {"index": 6, "code": 37, "length": 469, "long_form": True, "sha256": "f644e9df455fbc6792dc369758842a7e313843b63690897f4cd200a9eec3dd58"}]},
}


def _proof_fail(reason, message):
    raise FontError("FONT_PROOF:" + reason, message)


def font_swf_proof(raw, pin=None):
    """The record of one admissible SWF font library, or FontError('FONT_PROOF:<reason>'). `pin` is an entry of FONT_PINNED_EXCEPTIONS (the caller looks it up by the
    whole-file SHA256 in the code table, never from an archive or a policy row alone) or None: without it no tag outside the general list is admitted and the
    ActionScript 3 and network flags of FileAttributes must be clear."""
    if not isinstance(raw, (bytes, bytearray)):
        _proof_fail("INPUT", "the library is not bytes")
    raw = bytes(raw)
    if len(raw) > FONT_SWF_INPUT_LIMIT:
        _proof_fail("LIMIT", "the library exceeds its input limit")
    digest = hashlib.sha256(raw).hexdigest()
    if pin is not None and pin.get("sha256") != digest:
        _proof_fail("FILE_HASH", "the whole-file SHA256 differs from the pin")
    if len(raw) < 8:
        _proof_fail("HEADER", "shorter than the eight-byte header")
    signature, version = raw[:3], raw[3]
    if signature not in (b"FWS", b"CWS"):
        _proof_fail("SIGNATURE", "only FWS and CWS are admitted (GFX, CFX, ZWS and anything else are refused)")
    if not 1 <= version <= 50:
        _proof_fail("VERSION", "the version byte is outside 1..50")
    declared = struct.unpack_from("<I", raw, 4)[0]
    if declared < 8 or declared - 8 > FONT_SWF_BODY_LIMIT:
        _proof_fail("LIMIT", "the declared length is below the header or above the inflation limit")
    compressed = signature == b"CWS"
    if compressed:
        inflater = zlib.decompressobj()
        try:
            body = inflater.decompress(raw[8:], declared - 8 + 1)
        except zlib.error:
            _proof_fail("INFLATE", "the zlib stream is invalid")
        if len(body) > declared - 8 or inflater.unconsumed_tail:
            _proof_fail("LIMIT", "the inflated body exceeds the declared length")
        if not inflater.eof or inflater.unused_data:
            _proof_fail("INFLATE", "the zlib stream is truncated or has trailing bytes")
        if len(body) != declared - 8:
            _proof_fail("LENGTH", "the declared length differs from the inflated body plus eight")
    else:
        body = raw[8:]
        if declared != len(raw):
            _proof_fail("LENGTH", "the declared length differs from the file length")
    if len(body) < 1:
        _proof_fail("HEADER", "no frame header")
    nbits = body[0] >> 3
    start = (5 + 4 * nbits + 7) // 8 + 4
    if start > len(body):
        _proof_fail("HEADER", "the frame header extends past the body")
    header_sha256 = hashlib.sha256(raw[:8] + body[:start]).hexdigest()
    pinned = {}
    if pin is not None:
        if pin.get("header_sha256") != header_sha256:
            _proof_fail("PIN_MISMATCH", "the header differs from the pin")
        pinned = {row["index"]: row for row in pin["pinned_tags"]}
    pinned_bodies = {row["sha256"] for row in pinned.values()}
    pos, tags, counts, fonts, used = start, 0, {}, 0, []
    ended = False
    while pos < len(body):
        if tags >= FONT_SWF_MAX_TAGS:
            _proof_fail("LIMIT", "more than " + str(FONT_SWF_MAX_TAGS) + " tags")
        if pos + 2 > len(body):
            _proof_fail("TRUNCATED", "a tag header extends past the body")
        head = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        code, length, long_form = head >> 6, head & 63, (head & 63) == 63
        if long_form:
            if pos + 4 > len(body):
                _proof_fail("TRUNCATED", "a long tag header extends past the body")
            length = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        if length > FONT_SWF_TAG_LIMIT:
            _proof_fail("LIMIT", "a tag body exceeds its limit")
        if pos + length > len(body):
            _proof_fail("TRUNCATED", "a tag body extends past the body")
        data = body[pos:pos + length]
        pos += length
        index = tags
        tags += 1
        counts[code] = counts.get(code, 0) + 1
        sha = hashlib.sha256(data).hexdigest()
        row = pinned.get(index)
        if row is not None:
            if (row["code"], row["length"], row["long_form"], row["sha256"]) != (code, length, long_form, sha):
                _proof_fail("PIN_MISMATCH", "the pinned tag at index " + str(index) + " differs")
            used.append({"index": index, "code": code, "length": length, "long_form": long_form, "sha256": sha})
        else:
            if sha in pinned_bodies:
                _proof_fail("PIN_MISMATCH", "a pinned body occurs at another position")
            if code not in FONT_GENERAL_TAGS:
                _proof_fail("TAG_NOT_ALLOWED", "tag code " + str(code) + " is not on the closed list")
            if code == 69 and (length != 4 or data[0] & 0x09):
                _proof_fail("TAG_NOT_ALLOWED", "FileAttributes with an ActionScript 3 or network flag, or of an odd length")
            if code == 26 and (length < 1 or data[0] & 0x80):
                _proof_fail("TAG_NOT_ALLOWED", "PlaceObject2 with clip actions")
        if code in (48, 75):
            fonts += 1
        if code == 0:
            if length != 0:
                _proof_fail("TAG_NOT_ALLOWED", "an End tag with a body")
            ended = True
            break
    if not ended:
        _proof_fail("END", "no End tag")
    if pos != len(body):
        _proof_fail("TRAILING", "bytes follow the End tag")
    if fonts < 1:
        _proof_fail("NO_FONT", "no DefineFont2 or DefineFont3 tag")
    if pin is not None:
        if pin.get("tags_total") != tags:
            _proof_fail("PIN_MISMATCH", "the tag count differs from the pin")
        if len(used) != len(pinned):
            _proof_fail("PIN_MISMATCH", "a pinned tag index lies past the last tag")
    return {"sha256": digest, "signature": signature.decode("ascii"), "version": version, "compressed": compressed, "declared_length": declared,
            "body_bytes": len(body), "header_sha256": header_sha256, "tags_total": tags, "tag_counts": {str(k): counts[k] for k in sorted(counts)},
            "font_tags": fonts, "pinned_tags_used": used}


def fontlib_targets(text):
    """The casefolded, slash-normalised `fontlib` targets of one fontconfig text (a leading `Interface/` removed), as the game names them."""
    found = set()
    for value in _FONTLIB.findall(text):
        name = value.replace("\\", "/").strip().casefold()
        if name.startswith("interface/"):
            name = name[len("interface/"):]
        found.add(name)
    return found
