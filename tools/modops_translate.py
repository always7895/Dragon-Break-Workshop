"""Traditional Chinese coverage, dictionary harvest and text fill for the whole modlist (stdlib only).

Coverage (read-only). For every active plugin the winning file is resolved with the same last-wins
order the conflict scanner uses (modops_conflicts.ordered_mods / plugin_paths), its user-facing
subrecords are read (plain, zlib-compressed or localized through the field's specific
English STRINGS/DLSTRINGS/ILSTRINGS table). Active INI/plugin BSAs provide resources beneath
loose Data/mod files; MO2 overwrite wins last. Chinese-suffixed files are harvest/comparison
sources only: this runtime uses sLanguage=ENGLISH.

A string counts once, at the last active plugin containing its whole record, including overrides
that remove/blank the text. Earlier text is `overridden`, never resurrected by a fill.
Untranslated = EN + CHS. ID (editor-style identifiers such as `EGD_Hello` or `RitualReanimateBody`)
and OTHER (numbers, markup only, non-English Latin text) are reported but are neither untranslated
nor part of the percentage; `unresolved` counts localized IDs missing from the correct
runtime table. A same-numbered ID from a different table is never substituted.

Gaps. translation_fit() compares master order, record identity/types and decompressed non-text
content before accepting a translated copy; fit_table() applies it to translation providers.
harvest_dictionary() collects consistent EN -> CHT pairs wherever one plugin (or
Interface file) carries EN and another carries CHT for the same FormID/subrecord or key;
config/cht-dictionary.json holds hand entries that win over harvested ones. build_cht_fill() writes
ESL patch plugins for plain records and complete loose English tables/Interface files for the other
two surfaces. Only matching EN/CHS values change. cht_pipeline fingerprints source content and
projects coverage using the complete generated mod without installing it or modifying inputs.
"""

import configparser
import hashlib
import json
import mmap
import os
import re
import struct
import time
import zlib
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from modops_conflicts import (PluginError, effective_load_order, iter_records, iter_subrecords,
                            read_tes4)
import modops_owner_terms as owner_terms
import modops_s2twp as s2twp

CLASSES = ("CHT", "CHS", "EN", "OTHER", "ID", "JA")
SAMPLE_LIMIT = 20
GAME_LABEL = "(game Data)"
SCHEMA = "modops.translate.v1"

# Record types that show text, and the subrecords that carry it. The numbered subrecords are
# the ones the game displays: FULL name, DESC description, NNAM quest objective, CNAM quest log
# entry / book description, SHRT short name, ITXT message button, RNAM dialogue prompt or activate
# text, NAM1 dialogue response text, DNAM magic-effect description, TNAM word-of-power translation.
RECORD_SUBRECORDS = {
    "WEAP": ("FULL", "DESC"), "ARMO": ("FULL", "DESC"), "BOOK": ("FULL", "DESC", "CNAM"),
    "MISC": ("FULL", "DESC"), "ALCH": ("FULL", "DESC"), "INGR": ("FULL", "DESC"),
    "SPEL": ("FULL", "DESC"), "MGEF": ("FULL", "DESC", "DNAM"), "PERK": ("FULL", "DESC"),
    "QUST": ("FULL", "DESC", "NNAM", "CNAM"), "NPC_": ("FULL", "SHRT"),
    "CELL": ("FULL",), "WRLD": ("FULL",), "LCTN": ("FULL",), "DIAL": ("FULL",),
    "REFR": ("FULL",),  # placed/map-marker names inside persistent/temporary CELL children
    "INFO": ("NAM1", "RNAM"), "MESG": ("FULL", "DESC", "ITXT"),
    "ACTI": ("FULL", "RNAM"), "CONT": ("FULL",), "DOOR": ("FULL",), "FLOR": ("FULL", "RNAM"),
    "FURN": ("FULL",), "KEYM": ("FULL", "DESC"), "AMMO": ("FULL", "DESC"),
    "SCRL": ("FULL", "DESC"), "SLGM": ("FULL",), "LIGH": ("FULL",), "TREE": ("FULL",),
    "SHOU": ("FULL", "DESC"), "WOOP": ("FULL", "TNAM"), "EXPL": ("FULL",), "HAZD": ("FULL",),
    # Skill names and descriptions of the Skills menu: an overhaul such as Adamant overrides
    # them with inline English, and the base-game STRINGS cannot reach those records.
    "AVIF": ("FULL", "DESC"),
}
_SUBS = {k.encode(): frozenset(s.encode() for s in v) for k, v in RECORD_SUBRECORDS.items()}
# Localized records in these types have an audited text-field layout. Any IDs
# in these fields must resolve through strings_kind() before the copied record
# can be emitted as nonlocalized; all other record types remain fail-closed.
_LOCALIZED_TEXT_LAYOUTS = {
    b"MGEF": frozenset((b"FULL", b"DESC", b"DNAM")),
    b"ACTI": frozenset((b"FULL", b"RNAM")),
    b"FLOR": frozenset((b"FULL", b"RNAM")),
    # NPC FULL/SHRT are both STRINGS; other fields such as RNAM stay opaque
    # binary data and are retained byte-for-byte by _rebuild_body().
    b"NPC_": frozenset((b"FULL", b"SHRT")),
}
# INFO and REFR are nested under DIAL and CELL/WRLD, never separate top-level groups.
_TOP_GROUPS = frozenset(_SUBS) - {b"INFO", b"REFR"}

def _known_traditional_characters():
    """Use reviewed shipped CHT targets to recognize Traditional usage absent from OpenCC."""
    path = Path(__file__).resolve().parents[1] / "config" / "cht-dictionary.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        return frozenset()
    entries = data.get("entries", {}) if isinstance(data, dict) else {}
    if not isinstance(entries, dict):
        return frozenset()
    return frozenset(char for value in entries.values()
                     if isinstance(value, str) for char in value)


SIMPLIFIED_ONLY = frozenset(
    s2twp.simplified_only_characters() - _known_traditional_characters())

# Valid Traditional characters that, in mod text, are in practice Simplified spellings (建筑, 万分).
_SOURCE_SIMPLIFIED_HINTS = frozenset("万筑")

_TAG = re.compile(r"<[^>]*>|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")


def _is_cjk(ch):
    code = ord(ch)
    return (0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF
            or 0x20000 <= code <= 0x2A6DF)


def _s2twp_output(text):
    """Convert CJK prose while retaining format codes and opaque placeholders."""
    if not any(_is_cjk(ch) for ch in text):
        return text
    output = []
    position = 0
    for match in _TAG.finditer(text):
        output.append(s2twp.convert(text[position:match.start()]))
        output.append(match.group(0))
        position = match.end()
    output.append(s2twp.convert(text[position:]))
    return "".join(output)


def _translation_for(text, dictionary):
    """Prefer explicit authority, then use deterministic Taiwan S2T for CJK. Text with kana is
    Japanese: it has no translation here, never a kana-bearing s2twp pseudo-CHT."""
    if not isinstance(text, str) or _KANA.search(text):
        return None
    if text in dictionary and classify_source(text) in ("EN", "CHS"):
        return dictionary[text]
    converted = _s2twp_output(text)
    return converted if converted != text else None


def _verified_target_pair(source, target, dictionary, *, japanese=False):
    """Whether a target is the exact validated output for an untranslated source."""
    if japanese:
        return (isinstance(source, str) and isinstance(target, str) and source != target and
                classify(target) == "CHT" and not has_kana(target) and
                dictionary.get(source) == target)
    return (isinstance(source, str) and isinstance(target, str) and
            source != target and classify_source(source) in ("EN", "CHS") and
            classify(target) == "CHT" and
            _translation_for(source, dictionary) == target)


# Hiragana and katakana letters; the katakana middle dot U+30FB is also used in Chinese names.
_KANA = re.compile(r"[ぁ-ゖゝ-ゟァ-ヺー-ヿ]")
# A plugin is a Japanese-source plugin when kana appears in at least this share of its CJK strings
# (and in at least JA_PLUGIN_MIN_KANA of them). Kanji-only strings of such a plugin are Japanese too.
JA_PLUGIN_MIN_KANA = 5
JA_PLUGIN_SHARE = 0.2


def has_kana(text):
    """Whether `text` holds hiragana or katakana: Japanese, never Chinese."""
    return isinstance(text, str) and _KANA.search(_TAG.sub(" ", text)) is not None


def japanese_plugins(parsed):
    """Casefolded names of the real (non-fill) plugins whose own inline text is Japanese.

    Kana in a minority of strings (a Chinese mod quoting a Japanese name) does not qualify.
    """
    names = set()
    for plugin in parsed:
        if _is_generated_fill(plugin):
            continue
        cjk = kana = 0
        for _o, _i, _r, _s, _n, value in plugin["record"]["texts"]:
            if isinstance(value, int):
                continue
            text = decode_text(value)
            kanji = has_kana(text)
            if kanji or any(_is_cjk(ch) for ch in _TAG.sub(" ", text)):
                cjk += 1
                kana += kanji
        if kana >= JA_PLUGIN_MIN_KANA and kana >= JA_PLUGIN_SHARE * cjk:
            names.add(plugin["name"].casefold())
    return names


def is_japanese_source(text, *, japanese_plugin=False):
    """Japanese player-visible text: any kana, or CJK text without kana inside a Japanese plugin."""
    if has_kana(text):
        return True
    return japanese_plugin and any(_is_cjk(ch) for ch in _TAG.sub(" ", text))


def _validated_pair(text, pair):
    """Whether `pair` is a source-to-target replacement that produced exactly `text`."""
    return (isinstance(pair, tuple) and len(pair) == 2 and
            pair[1] == text and pair[0] != pair[1] and
            (classify_source(pair[0]) in ("EN", "CHS") or is_japanese_source(
                pair[0], japanese_plugin=True)) and
            classify(pair[1]) == "CHT" and not has_kana(pair[1]))


def _owner_fold(text):
    """`text` with every owner rule's old form rewritten, whatever the English trigger."""
    for rule in owner_terms.load_rules():
        for old, new in rule.pairs:
            text = text.replace(old, new)
    return text


def _verified_owner_pair(source, target, dictionary):
    """Like `_verified_target_pair`, for a target the owner layer rewrote after the dictionary
    value was written (the layer works from the English baseline, so a Chinese key never
    triggers it): the two agree once the owner forms are folded."""
    if not (isinstance(source, str) and isinstance(target, str) and source != target and
            classify_source(source) in ("EN", "CHS") and classify(target) == "CHT" and
            not has_kana(target)):
        return False
    expected = _translation_for(source, dictionary)
    return expected is not None and _owner_fold(expected) == _owner_fold(target)


def _validated_output_class(text, pair):
    """Classify as target only when its source-to-target replacement was validated."""
    if _validated_pair(text, pair):
        return classify(text)
    return classify_source(text)


def scan_class(text, pair, *, japanese_plugin=False):
    """`_validated_output_class`, except Japanese text that no validated fill replaced is "JA"
    (it is neither Chinese nor English: it is never converted, harvested or counted as CHT)."""
    if not _validated_pair(text, pair) and is_japanese_source(
            text, japanese_plugin=japanese_plugin):
        return "JA"
    return _validated_output_class(text, pair)


def _classify(text, *, source=False):
    cjk = False
    script_text = _TAG.sub(" ", text) if source else text
    for ch in script_text:
        if _is_cjk(ch):
            cjk = True
            if ch in SIMPLIFIED_ONLY or (source and ch in _SOURCE_SIMPLIFIED_HINTS):
                return "CHS"
    if cjk:
        # Traditional-script text is CHT even when s2twp would rewrite it (that only
        # over-converts names and Taiwan vocabulary); only SIMPLIFIED_ONLY characters mark CHS.
        return "CHT"
    plain = _TAG.sub(" ", text)
    ascii_letters = False
    for ch in plain:
        if ch.isalpha():
            if ord(ch) > 127:
                return "OTHER"
            ascii_letters = True
    if not ascii_letters:
        return "OTHER"
    return "ID" if is_identifier(text) else "EN"


def classify(text):
    """Classify one user-facing string, accepting valid Traditional variants."""
    return _classify(text)


def classify_source(text):
    """Classify source text using script characters and the protected full CHT conversion."""
    return _classify(text, source=True)


_IDENT_CHARS = re.compile(r"[A-Za-z0-9_.:\-]+")
_CAMEL_HUMP = re.compile(r"[a-z][A-Z]")
_LETTER_DIGIT = re.compile(r"[A-Za-z][0-9]|[0-9][A-Za-z]")


def is_identifier(text):
    """Editor-style identifier rather than prose: one token (no whitespace, only letters, digits and
    _ . : -) that has an underscore, a camelCase hump or letters mixed with digits. A single
    capitalised word ("Whiterun") or an all-caps word ("AXE") is text."""
    if not _IDENT_CHARS.fullmatch(text):
        return False
    return "_" in text or bool(_CAMEL_HUMP.search(text) or _LETTER_DIGIT.search(text))


def decode_text(raw):
    """UTF-8 first (what xTranslator and the game's Chinese strings use), then Big5, GBK, cp1252."""
    raw = raw.split(b"\0", 1)[0]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    for codec in ("cp950", "gbk"):
        try:
            return raw.decode(codec)
        except UnicodeDecodeError:
            pass
    return raw.decode("cp1252", "replace")


# ---------------------------------------------------------------- strings tables

def _string_entries(data, kind):
    """Validated directory order and encoded entry bounds; offsets may be shared."""
    if kind not in ("strings", "dlstrings", "ilstrings") or len(data) < 8:
        raise ValueError("invalid strings kind/header")
    count, size = struct.unpack_from("<II", data)
    base = 8 + count * 8
    if base + size != len(data):
        raise ValueError("strings directory/data size differs from file")
    seen = set()
    for i in range(count):
        sid, offset = struct.unpack_from("<II", data, 8 + i * 8)
        start = base + offset
        text_start = start
        if sid in seen or start >= len(data):
            raise ValueError("duplicate string ID or invalid offset")
        seen.add(sid)
        if kind == "strings":
            end = data.find(b"\0", start) + 1
        else:
            if start + 4 > len(data):
                raise ValueError("truncated string length")
            length = struct.unpack_from("<I", data, start)[0]
            text_start += 4
            end = text_start + length
        if end <= text_start or end > len(data) or data[end - 1] != 0:
            raise ValueError("string exceeds data block or lacks terminator")
        yield sid, start, text_start, end


def parse_strings(data, kind):
    """Map IDs to raw text using the table's declared bounds and terminators."""
    return {sid: data[text:end - 1].split(b"\0", 1)[0]
            for sid, _start, text, end in _string_entries(data, kind)}


def fill_strings(data, kind, dictionary):
    """Replace matching EN/CHS entries; retain IDs/order and untouched encoded entries."""
    directory, body, changed = bytearray(), bytearray(), {}
    for sid, start, text_start, end in _string_entries(data, kind):
        text = decode_text(data[text_start:end - 1])
        replacement = _translation_for(text, dictionary) if dictionary else None
        directory.extend(struct.pack("<II", sid, len(body)))
        if replacement is None:
            body.extend(data[start:end])
        else:
            raw = replacement.encode("utf-8") + b"\0"
            if kind != "strings":
                body.extend(struct.pack("<I", len(raw)))
            body.extend(raw)
            changed[sid] = replacement
    if not changed:
        return data, changed
    return struct.pack("<II", len(directory) // 8, len(body)) + directory + body, changed


def strings_kind(record, subrecord):
    """Skyrim routing verified against xEdit LocalizedValueDecider in wbInterface.pas.

    DESC and BOOK/QUST CNAM use DLSTRINGS; INFO NAM1 uses ILSTRINGS.
    Other scanned fields, including DIAL FULL and INFO RNAM, use STRINGS.
    Missing IDs never fall through to a different table with the same ID.
    """
    if subrecord == "DESC" or (subrecord == "CNAM" and record in ("BOOK", "QUST")):
        return "dlstrings"
    return "ilstrings" if record == "INFO" and subrecord == "NAM1" else "strings"


# ---------------------------------------------------------------- plugin parsing

def _record_body(mm, pos, end, flags):
    body = bytes(mm[pos + 24:end])
    if flags & 0x00040000:
        if len(body) < 4:
            raise ValueError(f"compressed record too short at offset {pos}")
        body = zlib.decompress(body[4:])
    return body


def _open_plugin(path, handler):
    """Map a plugin read-only and call handler(mm, size)."""
    with path.open("rb") as f:
        size = f.seek(0, 2)
        if size < 24:
            raise ValueError("plugin smaller than TES4 record header")
        f.seek(0)
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            return handler(mm, size)


def read_plugin_text(path):
    """Text subrecords of one plugin.

    Returns {"masters", "localized", "records", "texts", "errors"}; `texts` is a list of
    (origin, object_id, record_type, subrecord, occurrence, payload) where payload is the raw bytes
    (inline string) or an int (string ID of a localized plugin). Headers are walked linearly:
    top-level groups of types without text are skipped by their declared size.
    """
    result = {"masters": [], "localized": False, "records": set(), "texts": [], "errors": [],
              "edids": {}}
    try:
        _open_plugin(path, lambda mm, size: _walk(mm, size, path, result))
    except (OSError, ValueError, struct.error, zlib.error) as exc:
        result["errors"].append(f"parse error: {type(exc).__name__}: {exc}")
    return result


def _origins(masters, path):
    return [m.casefold() for m in masters] + [path.name.casefold()]


def _record_error(path, kind, form_id, pos, exc):
    """Retain file/record identity when a strict body parser rejects a record."""
    return PluginError(f"{path.name}: {kind.decode('latin-1')} {form_id:08X} "
                       f"at file offset {pos} (payload starts {pos + 24}): {exc}")


def _walk(mm, size, path, result):
    header = read_tes4(mm, size)
    masters, head_flags, start = header["masters"], header["flags"], header["start"]
    result["masters"] = masters
    result["localized"] = bool(head_flags & 0x80)
    origins = _origins(masters, path)
    texts = result["texts"]
    for pos, kind, flags, form_id, end, _dial in iter_records(mm, size, start, top=_TOP_GROUPS):
        if not form_id:
            continue
        index = (form_id >> 24) & 0xFF
        origin = origins[index] if index < len(origins) else None
        if origin is None:
            result["errors"].append(f"unresolved FormID master index {index} at offset {pos}")
            continue
        result["records"].add((origin, form_id & 0xFFFFFF))
        wanted = _SUBS.get(kind)
        if wanted is None:
            continue
        seen = defaultdict(int)
        rtype = kind.decode()
        try:
            body = _record_body(mm, pos, end, flags)
            for sub, payload in iter_subrecords(body):
                if sub == b"EDID":
                    result["edids"][(origin, form_id & 0xFFFFFF)] = payload.split(b"\0", 1)[0]
                if sub not in wanted:
                    continue
                name = sub.decode()
                n = seen[name]
                seen[name] += 1
                if result["localized"] and len(payload) == 4:
                    value = struct.unpack("<I", payload)[0]
                    if value == 0:
                        continue
                else:
                    value = payload.split(b"\0", 1)[0]
                    if not value:
                        continue
                texts.append((origin, form_id & 0xFFFFFF, rtype, name, n, value))
        except (ValueError, struct.error, zlib.error) as exc:
            raise _record_error(path, kind, form_id, pos, exc) from exc


def plugin_index(path):
    """Record skeleton of a plugin for translation_fit: masters, new records and overrides.

    Returns {"masters": [...], "own": {object_id: type}, "overrides": {(origin, object_id): type},
    "errors": [...]}; every group is entered, no record body is read.
    """
    result = {"masters": [], "own": {}, "overrides": {}, "errors": []}

    def walk(mm, size):
        header = read_tes4(mm, size)
        masters, start = header["masters"], header["start"]
        result["masters"] = masters
        origins = _origins(masters, path)
        own_index = len(masters)
        for _pos, kind, _flags, form_id, _end, _dial in iter_records(mm, size, start):
            if not form_id:
                continue
            index = (form_id >> 24) & 0xFF
            if index == own_index:
                result["own"][form_id & 0xFFFFFF] = kind.decode()
            elif index < own_index:
                result["overrides"][(origins[index], form_id & 0xFFFFFF)] = kind.decode()
            else:
                result["errors"].append(f"unresolved FormID master index {index}")
    try:
        _open_plugin(path, walk)
    except (OSError, ValueError, struct.error) as exc:
        result["errors"].append(f"parse error: {type(exc).__name__}: {exc}")
    return result


def plugin_header(path):
    """TES4 view of a plugin file: masters, flags, HEDR version, HEDR record count."""
    def read(mm, size):
        header = read_tes4(mm, size)
        flags = header.pop("flags")
        header.pop("start")
        header.pop("raw_masters")
        return {**header, "flags": flags, "esl": bool(flags & 0x200), "localized": bool(flags & 0x80)}
    return _open_plugin(path, read)


from modops_lz4 import _lz4_block, _lz4_decode


class _BSAResource:
    """Lazy archive resource sharing the read_bytes/name interface of a loose Path."""
    def __init__(self, archive, relative, size, offset, flags, version):
        self.archive, self.relative = archive, relative
        self.size, self.offset, self.flags, self.version = size, offset, flags, version
        self.name = relative.rsplit("/", 1)[-1]
        self._data = None

    def __str__(self):
        return f"{self.archive}::{self.relative}"

    def read_bytes(self):
        if self._data is None:
            count = self.size & 0x3fffffff
            with self.archive.open("rb") as handle:
                handle.seek(self.offset)
                data = handle.read(count)
            if len(data) != count:
                raise ValueError(f"truncated BSA resource: {self}")
            if self.flags & 0x100:
                if not data or 1 + data[0] > len(data):
                    raise ValueError("truncated BSA embedded name")
                data = data[1 + data[0]:]
            if bool(self.flags & 4) ^ bool(self.size & 0x40000000):
                if len(data) < 4:
                    raise ValueError("truncated BSA expanded size")
                expected = struct.unpack_from("<I", data)[0]
                data = _lz4_decode(data[4:], expected) if self.version == 105 else zlib.decompress(data[4:])
                if len(data) != expected:
                    raise ValueError("BSA expanded size mismatch")
            self._data = data
        return self._data


def _resource_path(relative):
    relative = relative.replace("\\", "/").casefold()
    if ":" in relative or relative.startswith("/") or any(p in ("", ".", "..") for p in relative.split("/")):
        raise ValueError("unsafe resource path")
    return relative


def _decode_bsa_name(raw):
    """Decode each independent BSA name without losing Chinese/legacy bytes.

    UTF-8 keeps CJK stems exact; legacy CP1252 covers ANSI accents; Latin-1
    finally provides a total, reversible byte mapping for undefined CP1252.
    Structural filename-table errors remain fatal in _bsa_resources.
    """
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding, errors="strict")
        except UnicodeDecodeError:
            continue
    raise AssertionError("latin-1 decoder must accept every byte")


def _bsa_resources(path):
    """Read v104/v105 directory metadata only; selected resource bodies are lazy."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        def exact(count):
            if count > size - handle.tell():
                raise ValueError(f"BSA directory exceeds file: {path}")
            data = handle.read(count)
            if len(data) != count:
                raise ValueError(f"truncated BSA directory: {path}")
            return data

        magic, version, offset, flags, folders, files, _folder_bytes, name_bytes, _types = struct.unpack("<4s8I", exact(36))
        if magic != b"BSA\0" or version not in (104, 105) or flags & 3 != 3:
            raise ValueError(f"unsupported BSA header/names: {path}")
        handle.seek(offset)
        counts = [struct.unpack_from("<I", exact(24 if version == 105 else 16), 8)[0]
                  for _ in range(folders)]
        if sum(counts) != files:
            raise ValueError("BSA folder/file counts disagree")
        entries = []
        for count in counts:
            # Folder and member names may be UTF-8, CP1252, GBK or opaque
            # legacy bytes. Decode per-name, never abort on encoding alone.
            folder = _decode_bsa_name(exact(exact(1)[0]).rstrip(b"\0"))
            for _ in range(count):
                _hash, length, position = struct.unpack("<QII", exact(16))
                if position + (length & 0x3fffffff) > size:
                    raise ValueError("BSA file entry exceeds archive")
                entries.append((folder, length, position))
        # A v105 filename table may end with NUL padding or stale bytes.
        # The header's counted files, not split() length, define members.
        raw_names = exact(name_bytes)
        names, at = [], 0
        for index in range(files):
            terminator = raw_names.find(b"\0", at)
            if terminator <= at:
                raise ValueError(f"BSA filename {index} missing or empty: {path}")
            names.append(raw_names[at:terminator])
            at = terminator + 1
        resources = {}
        for name, (folder, length, position) in zip(names, entries):
            rel = _resource_path((folder + "/" if folder else "") +
                                 _decode_bsa_name(name))
            if (rel.startswith("strings/") and rel.rsplit(".", 1)[-1] in ("strings", "dlstrings", "ilstrings")
                    or _TRANSLATION_FILE.match(rel)):
                if rel in resources:
                    raise ValueError("duplicate BSA resource")
                resources[rel] = _BSAResource(path, rel, length, position, flags, version)
        return resources


def _decode_ini_bytes(data):
    """Try Unicode first, then Windows-compatible legacy code pages."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        for codec in ("cp1252", "mbcs"):
            try:
                return data.decode(codec)
            except (UnicodeDecodeError, LookupError):
                continue
        raise UnicodeDecodeError("utf-8", data, 0, min(1, len(data)),
                                 "no supported INI text encoding")


def _lenient_main_ini(data):
    """Engine-style INI: first (section, key) wins within each source file.

    Later files remain a separate layer and can override the earlier value.
    A header ends at its first ']', even when followed by an inline comment.
    """
    lines, section, seen = [], None, set()
    for line in _decode_ini_bytes(data).splitlines():
        content = line.strip()
        if not content or content.startswith((";", "#")):
            continue
        if content.startswith("["):
            close = content.find("]")
            if close > 1 and content[1:close].strip():
                section = content[1:close].strip()
                lines.append("[" + section.casefold() + "]")  # the engine ignores section case
            continue
        if section is not None and "=" in line:
            key, value = line.split("=", 1)
            name = key.strip()
            identity = (section.casefold(), name.casefold())
            if name and identity not in seen:
                seen.add(identity)
                lines.append(name + "=" + value)
    return "\n".join(lines) + "\n"


def _runtime_settings(ctx):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    main = ctx.profile_dir / "Skyrim.ini"
    if not main.is_file() and getattr(ctx, "ini", None):
        main = ctx.ini / "Skyrim.ini"
    # Skyrim_Default.ini is a template, not a runtime layer. It is only
    # consulted if no active Skyrim.ini exists at either profile location.
    paths = ([ctx.game / "Skyrim_Default.ini"]
             if not main.is_file() and getattr(ctx, "game", None) else [])
    if main.is_file():
        paths.append(main)
    paths.extend((ctx.profile_dir / "SkyrimCustom.ini", ctx.profile_dir / "initweaks.ini"))
    inputs, ignored = {}, []
    for path in paths:
        if path.is_file():
            data = path.read_bytes()
            inputs[str(path)] = hashlib.sha256(data).hexdigest()
            # Main game INIs are engine-lenient. Junk lines cannot hide an
            # sLanguage or archive list elsewhere in the same file.
            decoded = _lenient_main_ini(data)
            parser.read_string(decoded)
    language = parser.get("general", "sLanguage", fallback="ENGLISH").casefold()
    if language != "english":
        raise ValueError("CHT fill requires runtime sLanguage=ENGLISH")
    archives = []
    for key in ("sResourceArchiveList", "sResourceArchiveList2"):
        archives.extend(n.strip() for n in parser.get("archive", key, fallback="").split(",") if n.strip())
    return {"language": language, "configured_archives": archives,
            "ini_inputs": inputs, "ini_ignored": ignored}


def runtime_resources(ctx, enabled, order):
    """Active INI/plugin BSAs first; all loose providers override archives, overwrite last."""
    settings = _runtime_settings(ctx)
    folders = [(GAME_LABEL, ctx.game / "Data")] if ctx.game else []
    folders.extend((mod, ctx.mo2 / "mods" / mod) for mod in enabled)
    folders.append(("(overwrite)", ctx.mo2 / "overwrite"))
    archives, plugin_inis = {}, {}
    for owner, folder in folders:
        if folder.is_dir():
            for path in sorted(folder.iterdir()):
                if path.is_file() and path.suffix.casefold() == ".bsa":
                    archives[path.name.casefold()] = (owner, path)
                elif path.is_file() and path.suffix.casefold() == ".ini":
                    plugin_inis[path.name.casefold()] = path
    names = list(settings["configured_archives"])
    for plugin in order:
        stem = Path(plugin).stem.casefold()
        # SSE associates these two exact names, not arbitrary "Plugin - Whatever" archives.
        ini = plugin_inis.get(stem + ".ini")
        if ini:
            data = ini.read_bytes()
            settings["ini_inputs"][str(ini)] = hashlib.sha256(data).hexdigest()
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read_string(_decode_ini_bytes(data))
            except (configparser.Error, UnicodeDecodeError) as exc:
                # SPID distributions or non-decodable config files must not
                # abort the entire CHT fill.
                settings["ini_ignored"].append(
                    {"path": str(ini), "reason": type(exc).__name__})
            else:
                for section in parser.sections():
                    if section.casefold() != "archive":  # the engine ignores section case
                        continue
                    for key in ("sResourceArchiveList", "sResourceArchiveList2"):
                        names.extend(n.strip() for n in
                                     parser.get(section, key, fallback="").split(",") if n.strip())
        names.extend((stem + ".bsa", stem + " - textures.bsa"))
    found, loaded = defaultdict(list), set()
    settings["loaded_archives"] = []
    for name in names:
        key = name.casefold()
        if key in loaded or key not in archives:
            continue
        loaded.add(key)
        owner, path = archives[key]
        settings["loaded_archives"].append({"mod": owner, "path": str(path)})
        for rel, resource in _bsa_resources(path).items():
            found[rel].append((owner, resource))
    for rel, chain in resource_providers(ctx.mo2, enabled, ctx.game).items():
        found[rel].extend(chain)
    return dict(found), settings


# ---------------------------------------------------------------- winners

_TRANSLATION_FILE = re.compile(r"^interface/(?:translations/)?([^/]+)_(english|chinese)\.txt$")


def _child(folder, name):
    for item in folder.iterdir():
        if item.name.casefold() == name:
            return item
    return None


def resource_providers(mo2, enabled_lowest_first, game=None):
    """Every loose file that matters here (strings, Interface translation txt, MCM config.json).

    Returns {casefolded relative path: [(mod, absolute path), ...]} with the lowest priority first,
    so the last entry is the winner.
    """
    found = defaultdict(list)
    folders = [(GAME_LABEL, game / "Data")] if game else []
    folders.extend((name, mo2 / "mods" / name) for name in enabled_lowest_first)
    if game is not None:
        folders.append(("(overwrite)", mo2 / "overwrite"))
    for name, folder in folders:
        if not folder.is_dir():
            continue
        strings = _child(folder, "strings")
        if strings and strings.is_dir():
            for path in strings.rglob("*"):
                if path.is_file() and path.suffix.casefold() in (".strings", ".dlstrings", ".ilstrings"):
                    rel = "strings/" + path.relative_to(strings).as_posix()
                    found[rel.casefold()].append((name, path))
        interface = _child(folder, "interface")
        if interface and interface.is_dir():
            for path in interface.rglob("*.txt"):
                rel = ("interface/" + path.relative_to(interface).as_posix()).casefold()
                if _TRANSLATION_FILE.match(rel):
                    found[rel].append((name, path))
        tween = _child(interface, "tweenoptions") if interface and interface.is_dir() else None
        if tween and tween.is_dir():
            # Tween Menu Overhaul reads its tab labels (menuName) from these JSON files.
            for path in tween.glob("*.json"):
                found[("interface/tweenoptions/" + path.name).casefold()].append((name, path))
            # categories/categories.json holds the four banner names (character, inventory,
            # journal, world) that the SKSE plugin loads at startup.
            sub = _child(tween, "categories")
            if sub and sub.is_dir():
                for path in sub.glob("*.json"):
                    found[("interface/tweenoptions/categories/" + path.name).casefold()].append((name, path))
        scripts = _child(folder, "scripts")
        if scripts and scripts.is_dir():
            # Startup notification literals live in compiled scripts (see PEX_NOTIFICATIONS).
            for path in scripts.glob("*.pex"):
                if path.is_file() and pex_notification_literals_for(path.stem):
                    found[("scripts/" + path.name).casefold()].append((name, path))
        mcm = _child(folder, "mcm")
        config = _child(mcm, "config") if mcm and mcm.is_dir() else None
        if config and config.is_dir():
            for sub in config.iterdir():
                target = _child(sub, "config.json") if sub.is_dir() else None
                if target and target.is_file():
                    found[f"mcm/config/{sub.name}/config.json".casefold()].append((name, target))
    return dict(found)




def active_plugins(profile):
    """Names of the '*' lines of plugins.txt, in load order."""
    path = profile / "plugins.txt"
    if not path.is_file():
        return []
    return [line[1:].strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("*") and line[1:].strip()]


# ---------------------------------------------------------------- per-mod accounting

class _ModRow:
    def __init__(self, name):
        self.name = name
        self.surfaces = {}
        self.plugins = []
        self.samples = []
        self.problems = []

    def count(self, surface, key):
        """Add one to a class, 'unresolved' or 'overridden' of a surface."""
        row = self.surfaces.setdefault(surface, {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0})
        row[key] += 1

    def sample(self, plugin, formid, record, subrecord, text, source=None):
        if len(self.samples) < SAMPLE_LIMIT:
            row = {"plugin": plugin, "formid": formid, "record": record, "subrecord": subrecord,
                   "text": text[:120]}
            if source:
                row["strings"] = source
            self.samples.append(row)

    def totals(self):
        out = {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0}
        for row in self.surfaces.values():
            for key, value in row.items():
                out[key] += value
        return out

    def as_dict(self):
        totals = self.totals()
        untranslated = totals["EN"] + totals["CHS"]
        judged = totals["CHT"] + untranslated + totals["JA"]
        return {"mod": self.name, "plugins": sorted(self.plugins), "untranslated": untranslated,
                "japanese_source": totals["JA"],
                "percent_cht": round(100.0 * totals["CHT"] / judged, 2) if judged else None,
                "totals": totals, "surfaces": self.surfaces, "samples": self.samples,
                "problems": self.problems}


def _decode_data(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    if b"\0" in raw[:200]:
        return raw.decode("utf-16-le", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return decode_text(raw)


def _decode_file(path):
    return _decode_data(Path(path).read_bytes())


def _parse_translation_txt_data(data):
    """{casefolded key: value} of a '$KEY<TAB>value' translation file's bytes."""
    keys = {}
    for line in _decode_data(data).splitlines():
        line = line.lstrip("\ufeff")
        if not line.startswith("$"):
            continue
        key, _, value = line.partition("\t")
        keys[key.strip().casefold()] = value.rstrip("\r\n")
    return keys


def parse_translation_txt(path):
    """{casefolded key: value} of a '$KEY<TAB>value' Interface file."""
    return _parse_translation_txt_data(path.read_bytes())


# Keys a shipped DLL reads that its own english file lacks. They are appended (English value) to that
# provider file before the fill, so the dictionary translates them like any other line. QuickLoot IE 4.1.3:
# the DLL reads $qlie_SortRule_Enchanted, QuickLootIE_english.txt never defines it (MCM showed the raw key).
_MISSING_TRANSLATION_KEYS = {
    "quicklootie_english.txt": (("$qlie_SortRule_Enchanted", "Enchanted Items"),)}


def add_missing_translation_keys(data, name):
    """`data` (UTF-16LE with BOM) plus the known-missing keys of file `name` that it does not define."""
    missing = _MISSING_TRANSLATION_KEYS.get(name.casefold(), ())
    if not missing or not data.startswith(b"\xff\xfe"):
        return data
    text = data[2:].decode("utf-16-le")
    have = {line.partition("\t")[0].strip().casefold() for line in text.splitlines()}
    extra = "".join(f"{key}\t{value}\r\n" for key, value in missing if key.casefold() not in have)
    if not extra:
        return data
    lead = "" if not text or text.endswith("\n") else "\r\n"
    return data + (lead + extra).encode("utf-16-le")


def fill_translation_txt(data, dictionary):
    """Patch value byte spans only. Require the runtime UTF-16LE BOM, retain all other bytes."""
    if not data.startswith(b"\xff\xfe"):
        raise ValueError("Interface translation must have a UTF-16LE BOM")
    text = data[2:].decode("utf-16-le")
    parts, changed = [data[:2]], {}
    offset = 2
    for line in text.splitlines(keepends=True):
        encoded = line.encode("utf-16-le")
        content = line.rstrip("\r\n")
        key, sep, value = content.partition("\t")
        replacement = (_translation_for(value, dictionary)
                       if dictionary and key.startswith("$") and sep else None)
        if replacement is None:
            parts.append(data[offset:offset + len(encoded)])
        else:
            # A dictionary value must not create a second key/line or extra column.
            if any(c in replacement for c in ("\r", "\n", "\t", "\0")):
                raise ValueError("Interface replacement contains a line/column delimiter")
            prefix = len((key + sep).encode("utf-16-le"))
            suffix = len(content.encode("utf-16-le"))
            parts.extend((data[offset:offset + prefix], replacement.encode("utf-16-le"),
                          data[offset + suffix:offset + len(encoded)]))
            changed[key.strip().casefold()] = replacement
        offset += len(encoded)
    return b"".join(parts), changed


# modName is MCM Helper's stable settings/keybind/Papyrus identifier, not
# display copy. It must retain its MCM/Config/<folder> spelling verbatim.
_MCM_TEXT_KEYS = frozenset({"text", "help", "pagedisplayname", "displayname", "label",
                            "title", "description", "tooltip"})


def mcm_display_strings(node, parent_key=""):
    """Display strings of an MCM Helper config.json (text, help, page names, option lists)."""
    if isinstance(node, dict):
        for key, value in node.items():
            low = str(key).casefold()
            if isinstance(value, str) and low in _MCM_TEXT_KEYS:
                yield value
            elif low == "options" and isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        yield item
            else:
                yield from mcm_display_strings(value, low)
    elif isinstance(node, list):
        for item in node:
            yield from mcm_display_strings(item, parent_key)


_TWEEN_MENU_NAME = re.compile(
    r'("(?:menuName|top|left|right|bottom)"\s*:\s*)"((?:[^"\\]|\\.)*)"')


# Papyrus Debug.Notification literals that appear in the HUD at every start. The compiled script
# keeps each literal as one length-prefixed entry of its string table (no offsets point into it),
# so a last-wins copy with the dictionary's text is a pure table rewrite. Only the listed literals
# of the listed scripts are touched; the installed mod is never edited. ski_configmanager (SkyUI
# framework) is deliberately NOT here: a live run showed its fill copy reverted to the shipped
# bytes by an unidentified writer, so "MCM: Registered N new menu(s)." is a documented language
# exception in modops_uiqa instead.
PEX_NOTIFICATIONS = {
    "pdgaxp_playerscript": ("PDGAXP Initialised!",),
    # DynDOLOD start notification (T22): the Quest script shows the literal when the DLL
    # returns no last message; the Resources master script shows it unconditionally.
    "sheson_dyndolod_quest": ("DynDOLOD successfully initialized",),
    "sheson_dyndolod_master": ("DynDOLOD successfully initialized",),
    # Completionist notificationText* variables (T32) and the other player-visible HUD or message
    # literals found by scanning the winning scripts of all enabled mods. A key ending in "__" is a
    # prefix for a family of fragment scripts. Developer, debug and error-path literals stay English.
    "completionist_mcmscript": ("Completionist: Entry Complete - ", "Completionist: Entry Complete - Stone of Barenziah!", " Collectable Items!", " Has Collectable Items!", " Has ", "Loose Items", "Collectables", "Items On NPC's", "Items In Containers", "Completionist: Updated To Version: ", "Completionist: Update Failed", "Completionist: Start Up Tasks Complete", "Completionist: Running Updates...", "Completionist: Version: ", " - Ready To Use", " - Word 1 (", " - Word 2 (", ") - Learnt!", "Completionist: ",),
    "completionist_updatescript": ("=== Completionist ===\nVersion 5.0.0.0 has undergone extensive changes to the patch framework\nPlease start a new game or alternatively make a manual save, exit the game and clean your save file with 'Resaver' to ensure the mod still works correctly.",),
    "ak69_tif__": ("Shale pulls you into a bear hug.", "This may need a unique key.", "Katana hugs you briefly but firmly.", "Megara gives you a tight, cheerful hug.",),
    "ak69katanacheckrelationshipscript": ("Cautious: -5 | Civil: 0 | Friendly: 2 | Warm: 5 | Current: ",),
    "arniel_meetthere": ("Arniel will try to travel alone to the destination",),
    "cow_arnielmeetthere1": ("Arniel is waiting for you at the location",),
    "cow_arniel_meetthere2": ("Arniel is waiting for you at the location",),
    "cow_arnielstuckforreal": ("Arniel is waiting for you at the location",),
    "azuritepresets": ("No Seasons.", "Seasonal.", "The air humidifies.", "The climate normalizes.", "Your world views have been cleared.",),
    "azuriteseasons": ("Evening Star: Beginning of Winter",),
    "convertspellstotomes": ("Spell not found in list", "Spell not found in right hand",),
    "ilqe_wine": ("The wine hasn't been poisoned", "There's no point in poisoning the wine anymore", "You can't do this while being observed", "The wine has already been poisoned", "The wine has been poisoned",),
    "ktn_weaponattunementscript": ("Weapon Attunement - Active", "Weapon Attunement - Inactive",),
    "leap_script": ("Nice jump!",),
    "mag_bloodclawsarmor_script": ("Spell cast!",),
    "quicklootiemaintenance": ("QuickLoot IE: Running updates...", "QuickLoot IE: Updated to version ", "Migrating control presets",),
    "refreshquestlogscript": ("Quest journal refresh finished", "Starting quest journal refresh",),
    "evgsr05leverpulldoor - orig": ("The lever cannot be pulled while submerged.",),
    "evgsr05luckyasfeasteregg": ("Failsafe: Player might be stuck between doors. Teleporting..",),
    "evgsr05watertimer": ("The button cannot be used right now.",),
    "evgsr06pelresurfacetrigsc1": ("Peletius has resurfaced..", "Peletius has been underwater for 20 seconds..",),
    "evgsr08cubeleverss": ("The lever handle broke!", "You replace the lever handle.", "The lever cannot be used without a new handle.",),
    "evgsr08foundcrilnote": ("Tilael may want to see this..",),
    "evgsr09raisewater2": ("The button does nothing now.",),
    "fec_mcm": ("[FEC] MCM settings saved!", "[FEC] MCM settings reset!", "[FEC] Loaded NPC reset started", "[FEC] : ", " loaded NPCs reset; ", " had effects", " was successfully reset!", " has no effects applied", "No NPC reference selected!",),
    "fskr_teachshoutsscript": ("Falskaar's shout learned.", "Falskaar's shout Unlocked.", "Shout cooldown reset.",),
    "fskr_tif__": ("Player is being confronted!", "Player is resisting arrest!", "Bounty paid!", "Sent to jail.",),
    "hidequestitemsquestscript": ("Hide quest items cancelled: busy",),
    "j3xcrossbowautoschematicsscript": ("You have learned how to craft a new item!",),
    "randomquestmcmscript": ("You have disabled all location-independent quests. This may cause unimmersive dialog in certain locations if no enabled quests are available for that location.",),
    "tsr_ashantiunconscious": ("Ashanti is unconscious.",),
    "tsr_geldiscoastunconscious": ("Geldis is unconscious.",),
    "tsr_doormeltmessagescript": ("The hinges and lock have melted due to the heat. Find another way out!",),
    "vv02_tif__": ("Taliesin gave you Berwhale", "You gave back Berwhale", "Taliesin took back Berwhale", "Summon Taliesin added", "You and Taliesin are official.", "You and Taliesin agreed to remain friends", "Taliesin feels safe with you.", "Taliesin feels closer with you.", "Taliesin looks a little uncomfortable.", "Taliesin picked up Skjor's Dagger", "Taliesin is annoyed", "Taliesin gives you a flute",),
    "vv_tallysummonspellscript": ("Summon Taliesin added",),
    "ahzmainquest": ("Uninstalling moreHUD",),
    "ssgwanebarramaintancescript": ("Nebarra: Added To AFT Blacklist Faction", "Nebarra: Added To AI Overhaul Blacklist Faction",),
    "mus3bphysicsmanager": ("Apply Actor SMP Physics List done", "CBBE 3BA Physics Manager : Json load failed", "CBBE 3BA Physics Manager : Json Save failed",),
    "apheadchoppingscriptextension": ("dependence broken.",),
    "mus3baddonmcm": (" 3BA CBPC Mode", " 3BA SMP Mode", " is female", "Cannot use unless ", "Cannot use unless the Player's female", "Cleaning SMP Actor List done", "Cleaning SMP Actor List...", "Player 3BA CBPC Mode", "Player 3BA SMP Mode",),
}
_PEX_MAGIC = bytes((0xFA, 0x57, 0xC0, 0xDE))


def pex_notification_literals_for(script):
    """The literals to localise in `script`: its own entry plus any family prefix entry ("__")."""
    key = script.casefold()
    wanted = PEX_NOTIFICATIONS.get(key, ())
    for prefix, literals in PEX_NOTIFICATIONS.items():
        if prefix.endswith("__") and key.startswith(prefix):
            wanted = wanted + literals
    return wanted


def _pex_string_table(data):
    """(start of the table, [string bytes], end of the table) of a Skyrim .pex."""
    if data[:4] != _PEX_MAGIC:
        raise ValueError("not a Skyrim .pex")
    pos = 16  # magic, major, minor, game id, compile time
    for _ in range(3):  # source file, user, computer
        length = struct.unpack_from(">H", data, pos)[0]
        pos += 2 + length
    count = struct.unpack_from(">H", data, pos)[0]
    start, pos = pos, pos + 2
    strings = []
    for _ in range(count):
        length = struct.unpack_from(">H", data, pos)[0]
        strings.append(data[pos + 2:pos + 2 + length])
        pos += 2 + length
    if pos > len(data):
        raise ValueError("truncated .pex string table")
    return start, strings, pos


_PEX_OP_ARGS = {0: 0, 1: 3, 2: 3, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3, 9: 3, 10: 2, 11: 2,
                12: 2, 13: 2, 14: 2, 15: 3, 16: 3, 17: 3, 18: 3, 19: 3, 20: 1, 21: 2, 22: 2,
                26: 1, 27: 3, 28: 3, 29: 3, 30: 2, 31: 2, 32: 3, 33: 3, 34: 4, 35: 4, 36: 3,
                37: 1, 38: 3, 39: 3, 40: 5, 41: 5, 42: 3, 43: 3, 44: 1, 45: 3, 46: 1, 47: 5}
_PEX_VARIADIC = {23: 3, 24: 2, 25: 3}  # callmethod, callparent, callstatic: fixed args then a count
_PEX_NOTIFY_CALLS = frozenset({("debug", "notification"), ("debug", "messagebox")})


def _pex_parse(data):
    """([(function, [(op, [identifier names of the call])], [string literals], [(op, args)])],
    [(variable, initial string)]) of a Skyrim .pex. An arg is (kind, text) for an identifier
    (1) or string (2) and (kind, number) otherwise.

    Literals are the type-2 (string) values inside the function's instructions. Raises
    ValueError/struct.error for a script that cannot be parsed to its exact end."""
    _, strings, pos = _pex_string_table(data)

    def text(index):
        return strings[index].decode("utf-8", "replace")

    def u(fmt):
        nonlocal pos
        value = struct.unpack_from(fmt, data, pos)
        pos += struct.calcsize(fmt)
        return value[0]

    def value():
        kind = u(">B")
        if kind == 0:
            return kind, None
        if kind in (1, 2):
            return kind, u(">H")
        if kind in (3, 4):
            return kind, u(">i")
        if kind == 5:
            return kind, u(">B")
        raise ValueError("bad .pex value type")

    if u(">B"):  # debug info
        pos += 8
        for _ in range(u(">H")):
            pos += 7
            lines = u(">H")
            pos += 2 * lines
    for _ in range(u(">H")):  # user flags
        pos += 3
    found, variables = [], []

    def function(name):
        u(">H"), u(">H"), u(">I"), u(">B")
        for _ in range(2):  # parameters, then locals: a count and (name, type) pairs each
            for _ in range(u(">H")):
                u(">H"), u(">H")
        calls, literals, instrs = [], [], []
        for _ in range(u(">H")):
            op = u(">B")
            if op in _PEX_VARIADIC:
                args = [value() for _ in range(_PEX_VARIADIC[op])]
                extra = value()
                args += [value() for _ in range(extra[1])]
                calls.append((op, [text(a[1]) for a in args if a[0] == 1]))
            elif op in _PEX_OP_ARGS:
                args = [value() for _ in range(_PEX_OP_ARGS[op])]
            else:
                raise ValueError("unknown .pex opcode")
            literals.extend(text(a[1]) for a in args if a[0] == 2)
            instrs.append((op, [(a[0], text(a[1])) if a[0] in (1, 2) else (a[0], a[1])
                                for a in args]))
        found.append((name, calls, literals, instrs))

    for _ in range(u(">H")):  # objects
        u(">H"), u(">I"), u(">H"), u(">H"), u(">I"), u(">H")
        for _ in range(u(">H")):  # variables
            var_name, _type, _flags = u(">H"), u(">H"), u(">I")
            initial = value()
            if initial[0] == 2:
                variables.append((text(var_name), text(initial[1])))
        for _ in range(u(">H")):  # properties
            u(">H"), u(">H"), u(">H"), u(">I")
            flags = u(">B")
            if flags & 4:
                u(">H")
            else:
                if flags & 1:
                    function("(get)")
                if flags & 2:
                    function("(set)")
        for _ in range(u(">H")):  # states
            u(">H")
            for _ in range(u(">H")):
                function(text(u(">H")))
    if pos != len(data):
        raise ValueError("trailing bytes after .pex objects")
    return found, variables


def _pex_literal_parts(instrs, index, name, depth=0):
    """String literals that flow into identifier `name` before instruction `index` (assign, cast
    and strcat chains only; any other writer ends the chain)."""
    if depth > 8:
        return []
    for i in range(index - 1, -1, -1):
        op, args = instrs[i]
        if op in (13, 14, 27) and args and args[0] == (1, name):
            parts = []
            for arg in args[1:]:
                if arg[0] == 2:
                    parts.append(arg[1])
                elif arg[0] == 1:
                    parts.extend(_pex_literal_parts(instrs, i, arg[1], depth + 1))
            return parts
        if ((op in (23, 25, 28, 32, 38) and len(args) > 2 and args[2] == (1, name)) or
                (op in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17, 18, 19, 30, 31, 36)
                 and args and args[0] == (1, name))):
            return []  # written by something that is not a text copy or concatenation
    return []


def pex_notification_literals(data):
    """[(function, call, [string literals])] for every Debug.Notification or Debug.MessageBox
    call: the literal arguments themselves and literals concatenated into a temporary argument."""
    result = []
    for name, _calls, _lits, instrs in _pex_parse(data)[0]:
        for index, (op, args) in enumerate(instrs):
            if op != 25 or len(args) < 3 or args[0][0] != 1 or args[1][0] != 1:
                continue
            call = (args[0][1].casefold(), args[1][1].casefold())
            if call not in _PEX_NOTIFY_CALLS:
                continue
            parts = []
            for arg in args[3:4]:  # the first call argument: the message text
                if arg[0] == 2:
                    parts.append(arg[1])
                elif arg[0] == 1:
                    parts.extend(_pex_literal_parts(instrs, index, arg[1]))
            result.append((name, call[1], parts))
    return result


def fill_pex_notifications(data, script, dictionary):
    """Replace the listed notification literals of one compiled script. Returns (bytes, {src: target})."""
    wanted = pex_notification_literals_for(script)
    start, strings, end = _pex_string_table(data)
    changed = {}
    out = []
    for raw in strings:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            out.append(raw)
            continue
        target = None
        if text in wanted:
            core = text.strip()
            lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
            value = dictionary.get(text) or dictionary.get(core)
            if value and value != core and value != text:
                target = (lead + value + trail) if value.strip() == value else value
        if target is None or len(target.encode("utf-8")) > 0xFFFF:
            out.append(raw)
            continue
        changed[text] = target
        out.append(target.encode("utf-8"))
    if not changed:
        return data, {}
    table = struct.pack(">H", len(out)) + b"".join(struct.pack(">H", len(x)) + x for x in out)
    return data[:start] + table + data[end:], changed


def fill_tween_json(data, dictionary):
    """Replace the English tab label (menuName) of one Tween Menu Overhaul option file.

    The label is literal text in the mod's JSON (not a $KEY), so the generated fill ships a
    last-wins copy of the file with the dictionary's Traditional Chinese label; the installed
    mod is never edited. Returns (bytes, {source: target})."""
    text = data.decode("utf-8-sig")
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    changed = {}

    def swap(match):
        source = json.loads('"' + match.group(2) + '"')
        if classify_source(source) not in ("EN", "CHS"):
            return match.group(0)
        target = _translation_for(source, dictionary)
        if target is None or target == source:
            return match.group(0)
        changed[source] = target
        return match.group(1) + json.dumps(target, ensure_ascii=False)

    out = _TWEEN_MENU_NAME.sub(swap, text)
    return bom + out.encode("utf-8"), changed


# Compare Equipment NG draws its item-card and button text from the plain-text values of
# SKSE/Plugins/CompareEquipmentNG_translation.ini (the SWF only holds the key names). The plugin
# writes that file into the MO2 overwrite folder on first start, where it outranks every mod, so
# a fill mod cannot carry it. Per-key table (not the global dictionary: "Light" or "None" would
# otherwise rewrite unrelated game strings).
CE_TRANSLATION_INI = "SKSE/Plugins/CompareEquipmentNG_translation.ini"
CE_TRANSLATIONS = {
    "quickloot ie hint text": "比較",
    "buttoncomparetext": "比較",
    "comparingto": "比較對象",
    "damagelabeltext": "傷害:",
    "critlabeltext": "暴擊:",
    "nonetext": "無",
    "armortypelabeltext": "護甲類型:",
    "heavyarmor": "重甲",
    "lightarmor": "輕甲",
    "clotharmor": "布衣",
    "armorratinglabeltext": "護甲值:",
    "goldlabeltext": "金幣價值:",
    "effectslabeltext": "效果:",
    "equippedto": "裝備於",
    "slotslabeltext": "部位:",
    "lefthand": "左手",
    "righthand": "右手",
    "bothhands": "雙手",
    "speedlabeltext": "速度:",
    "reachlabeltext": "攻擊距離:",
    "staggerlabeltext": "硬直:",
    "keytext": "圖例:",
    "settingsreloaded": "CompareEquipmentNG：設定已重新載入",
}
_CE_VALUE = re.compile(r"((?:<[^>]*>)*)([^<]*)((?:</[^>]*>)*)")


def fill_compare_translation_ini(data):
    """Translate the known value texts of CompareEquipmentNG_translation.ini.

    Only values whose inner text is still English are replaced; HTML wrappers, comments, other
    keys, line endings and the BOM are kept. Returns (bytes, {key: new value})."""
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    text = data.decode("utf-8-sig")
    changed, out = {}, []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        key, sep, value = body.partition("=")
        low = key.strip().casefold()
        if body.lstrip().startswith("#") or not sep or low not in CE_TRANSLATIONS:
            out.append(line)
            continue
        match = _CE_VALUE.fullmatch(value.strip())
        if match is None or classify_source(match.group(2)) != "EN":
            out.append(line)
            continue
        new_inner = CE_TRANSLATIONS[low]
        new_value = match.group(1) + new_inner + match.group(3)
        changed[low] = new_value
        lead = value[:len(value) - len(value.lstrip())]
        out.append(f"{key}={lead}{new_value}{ending}")
    return bom + "".join(out).encode("utf-8"), changed


def localize_compare_equipment_ini(mo2, backup_dir=None):
    """Rewrite the overwrite copy of CompareEquipmentNG_translation.ini in place.

    Backs the original up once (backup_dir) and writes atomically. Returns the number of changed
    keys (0 when the file is absent or already Chinese)."""
    path = Path(mo2) / "overwrite" / CE_TRANSLATION_INI
    if not path.is_file() or path.is_symlink():
        return 0
    raw = path.read_bytes()
    try:
        data, changed = fill_compare_translation_ini(raw)
    except UnicodeError:
        return 0
    if not changed:
        return 0
    if backup_dir is not None:
        backup = Path(backup_dir) / (path.name + ".orig")
        if not backup.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(raw)
    temp = path.with_name(path.name + ".modops-tmp")
    temp.write_bytes(data)
    os.replace(temp, path)
    return len(changed)


def fill_mcm_config(data, dictionary):
    """Translate only scanner-visible MCM Helper config.json string values.

    Never substitute JSON object keys, IDs, types, data paths or $KEY refs.
    Preserve the source UTF-8 BOM decision; emit valid JSON with the same
    field order, structure and non-display values.
    """
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    raw = data.decode("utf-8-sig")
    document = json.loads(raw)
    changes = {}

    def value(text):
        if text.startswith("$") or not dictionary:
            return text
        translated = _translation_for(text, dictionary)
        if translated is None:
            return text
        if not isinstance(translated, str):
            raise ValueError("MCM translation is not a string")
        changes[text] = translated
        return translated

    def visit(node):
        if isinstance(node, dict):
            for key, item in node.items():
                low = str(key).casefold()
                if isinstance(item, str) and low in _MCM_TEXT_KEYS:
                    node[key] = value(item)
                elif low == "options" and isinstance(item, list):
                    node[key] = [value(x) if isinstance(x, str) else x
                                 for x in item]
                else:
                    visit(item)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(document)
    if not changes:
        return data, {}
    rendered = json.dumps(document, ensure_ascii=False, indent=2)
    if raw.endswith("\n"):
        rendered += "\n"
    return bom + rendered.encode("utf-8"), changes


# ---------------------------------------------------------------- the scan

FILL_MOD = "ModOps - CHT Fill"
FILL_NAME = "ModOps - CHT Fill.esp"
_PLACEHOLDER = _TAG


def _is_generated_fill(plugin):
    """Only our generated ESPs, not similarly named user translation mods."""
    stem = Path(FILL_NAME).stem.casefold()
    name = plugin["name"].casefold()
    return (plugin["mod"] == FILL_MOD and
            (name == FILL_NAME.casefold() or
             (name.startswith(stem + " - ") and name.endswith(".esp"))))


CONFLICT_PATCH_MOD = "ModOps - Conflict Patch"
_CONFLICT_PATCH_NAME = re.compile(r"modops - conflict patch( \d+)?\.esp", re.IGNORECASE)


def _is_conflict_patch(plugin):
    """The generated conflict patch (or one of its numbered parts), not a similarly named user mod."""
    return (plugin["mod"] == CONFLICT_PATCH_MOD
            and _CONFLICT_PATCH_NAME.fullmatch(plugin["name"]) is not None)


def conflict_patch_skip(plugins):
    """Records the conflict patch wins, for the fill's skip set.

    `plugins` is the load order as dicts with name, mod and record["records"], lowest first, without
    any generated fill. A record belongs to the set when the last plugin that holds it is a conflict
    patch part: the fill of the plugin that lost it must not copy it, and the patch's own fill
    carries its Chinese text. Returns {(origin, object_id)}.
    """
    last = {}
    for plugin in plugins:
        if _is_generated_fill(plugin):
            continue
        patch = _is_conflict_patch(plugin)
        for key in plugin["record"]["records"]:
            last[key] = patch
    return {key for key, patch in last.items() if patch}


def conflict_patch_digest(records):
    """Stable digest of a skip set (sorted keys), part of the fill fingerprint."""
    blob = "\n".join(f"{origin}:{object_id:06X}" for origin, object_id in sorted(records))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def conflict_patch_inputs(visible, active):
    """Fill fingerprint input for the conflict patch: the active patch parts with their sha256 and
    the digest of the text records they hold (the fills' skip set). A patch change, a new part or a
    part that is switched off therefore rebuilds every fill. `visible` is plugin_paths(), `active`
    the active plugin names in load order."""
    parts, records = [], set()
    for name in active:
        item = visible.get(name.casefold())
        if item is None or item.get("provider") != CONFLICT_PATCH_MOD:
            continue
        if _CONFLICT_PATCH_NAME.fullmatch(item["name"]) is None:
            continue
        path = Path(item["path"])
        parts.append([item["name"], hashlib.sha256(path.read_bytes()).hexdigest()])
        records |= read_plugin_text(path)["records"]
    return {"plugins": parts, "records": len(records), "skip_sha256": conflict_patch_digest(records)}


def _fill_source_prefix_matches(fill, source):
    """Verify a source MAST at its original index and exact fill filename."""
    if (not isinstance(fill, dict) or not isinstance(source, dict) or
            not all(k in source for k in ("name", "mod", "record")) or
            not _is_generated_fill(fill) or _is_generated_fill(source)):
        return False
    masters = fill["record"].get("masters", ())
    own = source["record"].get("masters", ())
    index = len(own)
    if (index >= len(masters) or
            tuple(n.casefold() for n in masters[:index]) !=
            tuple(n.casefold() for n in own) or
            masters[index].casefold() != source["name"].casefold()):
        return False
    name = fill["name"].casefold()
    if name == FILL_NAME.casefold():
        return True  # Single-fill file has no source stem.
    expected = (Path(FILL_NAME).stem + " - " +
                Path(source["name"]).stem + Path(FILL_NAME).suffix).casefold()
    return name == expected


def _verified_fill_source_position(fill, parsed, original):
    """Identify one fill source from its prefix MAST index and exact filename.

    The fill's source master is at index len(source.record.masters);
    extra winning-parent masters may follow it. For a named multi-fill ESP,
    the source stem must also match the fill's filename exactly. A single
    ModOps - CHT Fill.esp has no stem; choose the earliest prefix-valid
    source with a non-fill winning record inside the fill. Never infer a
    source from the trailing MAST or an unverified FormID alone.
    """
    if not _is_generated_fill(fill):
        return None
    candidates = []
    for position, source in enumerate(parsed):
        if not _fill_source_prefix_matches(fill, source):
            continue
        support = sum(original.get(key) == position for key in
                      fill["record"]["records"])
        if support:
            candidates.append((len(source["record"]["masters"]), position))
    if not candidates:
        return None
    candidates.sort()
    # For the unnamed single-fill case, an appended winning patch can
    # itself appear to be a later prefix-valid source. The first real
    # contributing source precedes any appended patch by construction.
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        return None
    return candidates[0][1]


def _original_fill_sources(parsed, final):
    """Map generated overrides only to verified original non-fill winners.

    Source MAST is at len(source's own masters), not masters[-1].
    A copied winning parent belongs to the real non-fill winner W only
    when W is in the verified fill's appended master suffix; it must
    never be attributed to the obsolete losing source.
    """
    original = {}
    for position, plugin in enumerate(parsed):
        if _is_generated_fill(plugin):
            continue
        for key in plugin["record"]["records"]:
            original[key] = position
    fill_sources = {}
    sources = {}
    for key, position in final.items():
        fill = parsed[position]
        if not _is_generated_fill(fill):
            continue
        if position not in fill_sources:
            fill_sources[position] = _verified_fill_source_position(
                fill, parsed, original)
        source_position = fill_sources[position]
        if source_position is None:
            continue
        original_position = original.get(key)
        if original_position == source_position:
            sources[key] = source_position
        elif original_position is not None:
            # Only a real non-fill winner copied as a parent may use the
            # appended MAST suffix. Never attribute W's English FULL to
            # the source whose obsolete parent lost to W.
            source = parsed[source_position]
            fill_masters = fill["record"]["masters"]
            appended = {name.casefold() for name in
                        fill_masters[len(source["record"]["masters"]) + 1:]}
            winner = parsed[original_position]
            if winner["name"].casefold() in appended:
                sources[key] = original_position
    return sources


def _placeholders(text):
    return sorted(_PLACEHOLDER.findall(text))


class _Strings:
    """STRINGS/DLSTRINGS/ILSTRINGS lookup over every provider; `mod` restricts it to one mod, which
    is how a copy of a plugin that does not win is read with its own strings."""

    def __init__(self, providers):
        self.providers = providers
        self.cache = {}

    def _file(self, plugin, kind, mod):
        chain = self.providers.get(f"strings/{Path(plugin).stem}_english.{kind}".casefold(), ())
        if mod is None:
            return chain[-1] if chain else None
        return next(((owner, path) for owner, path in reversed(chain) if owner == mod), None)

    def table(self, plugin, kind, mod=None):
        key = (plugin.casefold(), kind, mod)
        if key not in self.cache:
            hit = self._file(plugin, kind, mod)
            table = None
            if hit:
                try:
                    table = (parse_strings(hit[1].read_bytes(), kind), hit[1].name)
                except (OSError, ValueError, struct.error):
                    table = None
            self.cache[key] = table
        return self.cache[key]

    def lookup(self, plugin, sid, kind, mod=None):
        table = self.table(plugin, kind, mod)
        return (table[0][sid], table[1]) if table and sid in table[0] else (None, None)


class Scan:
    """What one pass over a profile learns. build_report, harvest_dictionary, fit_table,
    build_cht_fill and cht_todo all work from it.

    report      the coverage report (what build_report returns)
    parsed      winning active plugins in load order: dicts with name, mod, path, record
    gaps        every untranslated (EN/CHS) winning string, with the context to locate it
    occurrences {(origin, object_id, subrecord, n): [(class, text), ...]} over all active plugins
    providers   {resource path: [(mod, path), ...]} lowest priority first
    """


def _catalogue_generated(ctx):
    try:
        from modops import _generated_mods
        return _generated_mods(ctx)
    except (AttributeError, ImportError, OSError, TypeError):
        return []


def _implicit_plugins(ctx):
    """Implicit game plugins in engine order (base five, then Skyrim.ccc entries)."""
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except (AttributeError, OSError, TypeError):
        from modops_conflicts import BASE_PLUGINS
        return BASE_PLUGINS


def scan_profile(ctx, extra=(), extra_resources=(), *, validated_targets=None):
    """Read the runtime English resource view. Simulated fill plugins/resources append last.

    `extra` contains (plugin name, path); `extra_resources` contains (relative path, path).
    Neither changes the profile nor installs the generated files. `validated_targets` is produced
    by build_cht_fill and maps only source/conversion-checked replacements to their targets.
    """
    from modops import BASE_MASTERS
    from modops_conflicts import ordered_mods, plugin_paths
    started = time.monotonic()
    sc = Scan()
    sc.ctx = ctx
    sc.enabled = ordered_mods(ctx.profile_dir)
    sc.priority = {mod: i for i, mod in enumerate(sc.enabled)}
    visible = plugin_paths(ctx.mo2, ctx.game, sc.enabled)
    for name, path in extra:
        visible[name.casefold()] = {"name": name, "path": Path(path), "provider": FILL_MOD}
    sc.visible = visible
    sc.cache = {}
    order = []
    seen = set()
    for name in [*BASE_MASTERS, *active_plugins(ctx.profile_dir), *(n for n, _ in extra)]:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            order.append(name)
    # The engine loads master-flagged plugins (ESM flag, .esm, .esl) first, whatever plugins.txt says.
    order = effective_load_order(order, visible, implicit=_implicit_plugins(ctx))
    sc.providers, sc.runtime = runtime_resources(ctx, sc.enabled, [n for n in order if n.casefold() in visible])
    for relative, path in extra_resources:
        sc.providers.setdefault(_resource_path(relative), []).append((FILL_MOD, Path(path)))
    sc.winners = {rel: chain[-1] for rel, chain in sc.providers.items()}
    sc.strings = _Strings(sc.providers)
    validated_targets = validated_targets or {}
    rows = {}

    def row(mod):
        return rows.setdefault(mod, _ModRow(mod))

    # Pass 1: read every winning active plugin once.
    sc.parsed = []
    missing = []
    for name in order:
        info = visible.get(name.casefold())
        if info is None:
            if name not in BASE_MASTERS:  # the base masters are implicit and may be absent from Data
                missing.append(name)
            continue
        mod = info["provider"] or GAME_LABEL
        record = read_plugin_text(info["path"])
        row(mod).plugins.append(info["name"])
        for error in record["errors"][:5]:
            row(mod).problems.append(f"{info['name']}: {error}")
        sc.parsed.append({"name": info["name"], "mod": mod, "path": info["path"], "record": record})

    # Whole-record overrides also win when text was removed, blanked or set to string ID zero.
    final = {}
    for position, plugin in enumerate(sc.parsed):
        for key in plugin["record"]["records"]:
            final[key] = position
    sc.record_winners = {key: sc.parsed[position]["path"] for key, position in final.items()}
    sc.fill_source_positions = _original_fill_sources(sc.parsed, final)
    # The real (non-generated) winner of every record: a generated fill that
    # wins a record can have been copied from a losing source, in which case
    # this winner is the plugin whose English the next fill must translate.
    sc.original_winners = {}
    for position, plugin in enumerate(sc.parsed):
        if _is_generated_fill(plugin):
            continue
        for key in plugin["record"]["records"]:
            sc.original_winners[key] = position
    # For *every* copied parent, recover the actual non-generated winner,
    # not the generated Fill and not a losing source parent. Refill provenance
    # is narrower: only physical records whose own source wins without Fill.
    sc.fill_record_winners = {}
    for plugin in sc.parsed:
        if _is_generated_fill(plugin):
            continue
        for key in plugin["record"]["records"]:
            sc.fill_record_winners[key] = plugin["path"]
    # Records the conflict patch wins: no other plugin's fill may copy them (T12b-5).
    sc.patch_skip = conflict_patch_skip(sc.parsed)

    # Refill inputs are English source fields that a generated CHT override
    # already translated. They are not runtime gaps, but must be rebuilt on
    # the next go so the previous successful translations are not lost.
    sc.refill_gaps = []
    # Winning-string classes per source plugin (casefolded name), fill records
    # attributed to the plugin they copy: the offline counter reads this.
    sc.plugin_classes = defaultdict(lambda: defaultdict(int))
    # The ID and OTHER texts themselves (identifiers, symbols), for the explicit kept list.
    sc.plugin_nonprose = defaultdict(list)

    def source_gap(plugin, position, origin, object_id, rtype, sub, n, value,
                   text, cls, strings_file):
        """Record physical translation provenance, not a generated fill owner."""
        name = plugin["name"]
        return {"mod": plugin["mod"], "surface": "plugin_text", "plugin": name,
                "formid": f"{origin}:{object_id:06X}", "record": rtype,
                "subrecord": sub, "n": n, "text": text, "class": cls,
                "strings": strings_file, "parsed": position,
                "origin": origin, "object_id": object_id,
                "string_id": value if isinstance(value, int) else None,
                "strings_path": (
                    f"strings/{Path(name).stem}_english.{strings_kind(rtype, sub)}".casefold()
                    if isinstance(value, int) else None)}

    # Pass 2: classify winning strings.
    sc.gaps = []
    sc.japanese_gaps = []
    ja_plugins = japanese_plugins(sc.parsed)
    sc.occurrences = defaultdict(list)
    for position, plugin in enumerate(sc.parsed):
        target = row(plugin["mod"])
        name = plugin["name"]
        for origin, object_id, rtype, sub, n, value in plugin["record"]["texts"]:
            record_key = (origin, object_id)
            key = (origin, object_id, sub, n)
            source_position = sc.fill_source_positions.get(record_key)
            is_fill = _is_generated_fill(plugin)
            source = None
            if isinstance(value, int):
                raw, source = sc.strings.lookup(name, value, strings_kind(rtype, sub))
                if raw is None:
                    if final[record_key] == position:
                        target.count("plugin_text", "unresolved")
                    continue
            else:
                raw = value
            text = decode_text(raw)
            pair = validated_targets.get("plugin_text", {}).get(key)
            if isinstance(value, int):
                strings_path = (
                    f"strings/{Path(name).stem}_english."
                    f"{strings_kind(rtype, sub)}".casefold())
                pair = validated_targets.get("localized_strings", {}).get(
                    (strings_path, value), pair)
            # A record belongs to a Japanese plugin by the plugin that carries it or by the
            # plugin that defines its FormID (a PGPatcher or conflict copy of its records).
            cls = scan_class(text, pair, japanese_plugin=(
                (name.casefold() in ja_plugins or str(origin).casefold() in ja_plugins)
                and not is_fill))
            # Generated outputs cannot be mined as independent translation
            # evidence: their CHT text originated in our own dictionary.
            if cls in ("EN", "ID", "CHT") and not is_fill:
                sc.occurrences[key].append((cls, text))
            if final[record_key] != position:
                if (cls in ("EN", "CHS", "JA") and
                        (source_position == position or
                         (_is_generated_fill(sc.parsed[final[record_key]]) and
                          sc.original_winners.get(record_key) == position))):
                    # A previous fill may already have translated this source,
                    # or a fill copied from a losing source overrides this
                    # real winner. Preserve it as a refill input for the next
                    # complete fill, without counting it as a runtime gap.
                    sc.refill_gaps.append(source_gap(
                        plugin, position, origin, object_id, rtype, sub, n,
                        value, text, cls, source))
                target.count("plugin_text", "overridden")
                continue
            if is_fill:
                if source_position is None:
                    # Do not invent an owner for an orphan/stale fill record.
                    # EN/CHS remains unverified rather than being attributed
                    # to ModOps - CHT Fill as if it were a translation source.
                    if cls in ("EN", "CHS", "JA"):
                        target.count("plugin_text", "unresolved")
                        if not target.problems:
                            target.problems.append(
                                f"{name}: generated override has no verified active source")
                    else:
                        target.count("plugin_text", cls)
                    continue
                origin_plugin = sc.parsed[source_position]
                current_gap = source_gap(
                    origin_plugin, source_position, origin, object_id, rtype,
                    sub, n, value, text, cls, source)
                target = row(origin_plugin["mod"])
            else:
                current_gap = source_gap(
                    plugin, position, origin, object_id, rtype, sub, n,
                    value, text, cls, source)
            target.count("plugin_text", cls)
            sc.plugin_classes[current_gap["plugin"].casefold()][cls] += 1
            if cls in ("ID", "OTHER"):
                sc.plugin_nonprose[current_gap["plugin"].casefold()].append(
                    {"plugin": current_gap["plugin"], "formid": current_gap["formid"],
                     "record": rtype, "subrecord": sub, "class": cls, "text": text})
            if cls in ("EN", "CHS"):
                target.sample(current_gap["plugin"], current_gap["formid"],
                              rtype, sub, text, source)
                sc.gaps.append(current_gap)
            elif cls == "JA":
                target.sample(current_gap["plugin"], current_gap["formid"],
                              rtype, sub, text, source)
                sc.japanese_gaps.append(current_gap)

    # English is the runtime file; Chinese-suffixed files are comparison/harvest sources only.
    translations = []
    for rel, (mod, path) in sorted(sc.winners.items()):
        is_fill = mod == FILL_MOD
        if is_fill:
            source = next((name for name, _path in
                           reversed(sc.providers.get(rel, ()))
                           if name != FILL_MOD), None)
            if source is None:
                continue
            mod = source
        match = _TRANSLATION_FILE.match(rel)
        if not match or match.group(2) != "english":
            continue
        zh = sc.winners.get(rel[:-len("english.txt")] + "chinese.txt")
        # Comparison metadata never substitutes Chinese values for the runtime English file.
        entry = {"file": rel, "english_provider": mod, "chinese_provider": zh[0] if zh else None,
                 "keys": 0, "missing_in_chinese": 0 if zh else None, "missing_samples": [], "problems": []}
        try:
            english = parse_translation_txt(path)
            chinese = parse_translation_txt(zh[1]) if zh else None
        except (OSError, ValueError) as exc:
            entry["problems"].append(f"{type(exc).__name__}: {exc}")
            row(mod).problems.append(f"{rel}: {exc}")
            translations.append(entry)
            continue
        entry["keys"] = len(english)
        target = row(mod)
        for key, value in english.items():
            if chinese is not None and key not in chinese:
                entry["missing_in_chinese"] += 1
                if len(entry["missing_samples"]) < 10:
                    entry["missing_samples"].append(key)
            cls = scan_class(
                value, validated_targets.get("translation_txt", {}).get(
                    (rel, key)))
            target.count("translation_txt", cls)
            if cls == "JA":
                target.sample(rel, key, "txt", "value", value)
                sc.japanese_gaps.append({
                    "mod": mod, "surface": "translation_txt", "plugin": rel, "formid": key,
                    "record": "txt", "subrecord": "value", "n": 0, "text": value,
                    "class": cls, "strings": None})
            if cls in ("EN", "CHS"):
                target.sample(rel, key, "txt", "value", value)
                sc.gaps.append({"mod": mod, "surface": "translation_txt", "plugin": rel, "formid": key,
                                "record": "txt", "subrecord": "value", "n": 0, "text": value,
                                "class": cls, "strings": None})
        entry["same_keys_in_chinese"] = chinese is not None and set(chinese) == set(english)
        translations.append(entry)

    # MCM Helper config.json display text.
    mcm = []
    for rel, (mod, path) in sorted(sc.winners.items()):
        if not rel.startswith("mcm/config/"):
            continue
        is_fill = mod == FILL_MOD
        if is_fill:
            source = next((name for name, _path in
                           reversed(sc.providers.get(rel, ()))
                           if name != FILL_MOD), None)
            if source is None:
                continue
            mod = source
        entry = {"file": rel, "provider": mod, "strings": 0, "cjk": 0, "keyed": 0}
        try:
            data = json.loads(_decode_file(path))
        except (OSError, ValueError) as exc:
            entry["problems"] = [f"{type(exc).__name__}: {exc}"]
            row(mod).problems.append(f"{rel}: {exc}")
            mcm.append(entry)
            continue
        target = row(mod)
        for ordinal, text in enumerate(mcm_display_strings(data)):
            if not text.strip():
                continue
            entry["strings"] += 1
            if text.startswith("$"):
                entry["keyed"] += 1  # a key into Interface/Translations, judged there
                continue
            cls = scan_class(
                text, validated_targets.get("mcm_config", {}).get(
                    (rel, ordinal)))
            target.count("mcm_config", cls)
            if cls == "JA":
                target.sample(rel, "-", "json", "display text", text)
                sc.japanese_gaps.append({
                    "mod": mod, "surface": "mcm_config", "plugin": rel, "formid": "-",
                    "record": "json", "subrecord": "display text", "n": 0, "text": text,
                    "class": cls, "strings": None})
            if cls in ("CHT", "CHS"):
                entry["cjk"] += 1
            if cls in ("EN", "CHS"):
                target.sample(rel, "-", "json", "display text", text)
                sc.gaps.append({"mod": mod, "surface": "mcm_config", "plugin": rel, "formid": "-",
                                "record": "json", "subrecord": "display text", "n": 0, "text": text,
                                "class": cls, "strings": None})
        mcm.append(entry)

    mods = sorted((r.as_dict() for r in rows.values()),
                  key=lambda m: (-m["untranslated"], m["mod"].casefold()))
    counted = CLASSES + ("unresolved", "overridden")
    overall = {c: sum(m["totals"][c] for m in mods) for c in counted}
    judged = overall["CHT"] + overall["EN"] + overall["CHS"] + overall["JA"]
    surfaces = {}
    for m in mods:
        for name, counts in m["surfaces"].items():
            into = surfaces.setdefault(name, {c: 0 for c in counted})
            for key, value in counts.items():
                into[key] += value
    for counts in surfaces.values():
        j = counts["CHT"] + counts["EN"] + counts["CHS"] + counts["JA"]
        counts["percent_cht"] = round(100.0 * counts["CHT"] / j, 2) if j else None
    sc.report = {"schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed),
                 "active_plugins_not_found": missing,
                 "overall": {**overall, "untranslated": overall["EN"] + overall["CHS"],
                             "japanese_source": overall["JA"],
                             "identifier_skipped": overall["ID"],
                             "percent_cht": round(100.0 * overall["CHT"] / judged, 2) if judged else None},
                 "surfaces": surfaces, "mods": mods, "translation_files": translations,
                 "mcm_configs": mcm, "japanese_source": japanese_report(sc),
                 "seconds": round(time.monotonic() - started, 1)}
    return sc


def installed_language_options(ctx, mod):
    """The FOMOD options recorded at install time for `mod` that name a language (best effort)."""
    try:
        receipt = json.loads((Path(ctx.mo2) / "mods" / mod / ".modops-install.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError, TypeError, AttributeError):
        return []
    return [str(o) for o in receipt.get("fomod", ()) if re.search(r"(?i)language|lang", str(o))]


def japanese_report(sc, *, samples=5):
    """Gap report of the Japanese player-visible strings (class japanese_source).

    Per mod: count, plugins, surfaces, samples, and the language option the installer picked (the
    usual cause: a FOMOD language group whose first option is Japanese while an English one exists).
    """
    mods = {}
    for gap in sc.japanese_gaps:
        row = mods.setdefault(gap["mod"], {"count": 0, "plugins": defaultdict(int),
                                           "surfaces": defaultdict(int), "samples": []})
        row["count"] += 1
        row["plugins"][gap["plugin"]] += 1
        row["surfaces"][gap["surface"]] += 1
        if len(row["samples"]) < samples:
            row["samples"].append({k: gap.get(k) for k in ("plugin", "formid", "record", "subrecord", "text")})
    for mod, row in mods.items():
        row["plugins"] = dict(sorted(row["plugins"].items()))
        row["surfaces"] = dict(sorted(row["surfaces"].items()))
        row["installed_language_options"] = installed_language_options(sc.ctx, mod)
        row["classification"] = "japanese_source"
    return {"count": len(sc.japanese_gaps),
            "mods": dict(sorted(mods.items(), key=lambda kv: (-kv[1]["count"], kv[0].casefold())))}


def build_report(ctx):
    """The coverage report for the enabled mods of ctx's profile. Reads only."""
    return scan_profile(ctx).report


# ---------------------------------------------------------------- translation fit

def _nontext_records(path, own_origin):
    """Digest every record type, excluding only documented type-specific display text.

    Record order/compression are serialization details. Master order is checked by
    translation_fit before raw non-text references may be compared.
    """
    text_fields = {**_SUBS, **{kind: frozenset((b"FULL", b"DESC"))
                              for kind in (b"ENCH", b"AVIF", b"LSCR", b"RACE", b"CLAS")}}

    def walk(mm, size):
        header = read_tes4(mm, size)
        origins = _origins(header["masters"], path)
        origins[-1] = own_origin  # a renamed translation copy still represents the base plugin
        result = {}
        for pos, kind, flags, form_id, end, _dial in iter_records(mm, size, header["start"]):
            if not form_id:
                continue
            index = form_id >> 24
            if index >= len(origins):
                raise ValueError(f"unresolved FormID {form_id:08X} at {pos}")
            key = (origins[index], form_id & 0xFFFFFF)
            if key in result:
                raise ValueError(f"duplicate record {key} at {pos}")
            digest = hashlib.sha256(kind + struct.pack("<I", flags & ~0x40000))
            try:
                for tag, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if tag not in text_fields.get(kind, ()):
                        digest.update(tag)
                        digest.update(struct.pack("<I", len(payload)))
                        digest.update(payload)
            except (ValueError, struct.error, zlib.error) as exc:
                raise _record_error(path, kind, form_id, pos, exc) from exc
            result[key] = digest.digest()
        return result
    return _open_plugin(path, walk)


def translation_fit(base_plugin_path, translated_plugin_path):
    """Does a translated copy of a plugin still match the base it translates?

    MATCH requires the same ordered masters, record identities/types and non-text bytes/flags
    in every overlapping decompressed record. Text and record/compression order may differ.
    STALE includes CONTENT_DIFFERS; UNKNOWN means unreadable or unsafe-to-compare master order.
    This is not a general reference-validity certificate for the base itself. Generated LOD
    plugins are not translation-promotion candidates.
    """
    base_plugin_path, translated_plugin_path = Path(base_plugin_path), Path(translated_plugin_path)
    if any(re.fullmatch(r"(?:dyndolod|occlusion)\.(?:esp|esm|esl)", p.name.casefold())
           for p in (base_plugin_path, translated_plugin_path)):
        return {"fit": "STALE", "reasons": ["GENERATED_PLUGIN: load-order-generated plugin"], "counts": {}}
    base = plugin_index(Path(base_plugin_path))
    other = plugin_index(Path(translated_plugin_path))
    errors = [f"base: {e}" for e in base["errors"][:3]] + [f"translation: {e}" for e in other["errors"][:3]]
    if errors:
        return {"fit": "UNKNOWN", "reasons": errors, "counts": {}}
    reasons = []
    masters_a = {m.casefold() for m in base["masters"]}
    masters_b = {m.casefold() for m in other["masters"]}
    if masters_a != masters_b:
        reasons.append("masters differ: translation lacks " + ", ".join(sorted(masters_a - masters_b) or ["-"])
                       + "; adds " + ", ".join(sorted(masters_b - masters_a) or ["-"]))
    elif [m.casefold() for m in base["masters"]] != [m.casefold() for m in other["masters"]]:
        return {"fit": "UNKNOWN", "reasons": ["master ordering differs; references cannot be compared safely"],
                "counts": {}}
    counts = {}
    for label, a, b in (("new_records", base["own"], other["own"]),
                        ("overrides", base["overrides"], other["overrides"])):
        dropped, added = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        retyped = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        counts[label] = {"base": len(a), "translation": len(b), "dropped": len(dropped),
                         "added": len(added), "retyped": len(retyped)}
        if dropped:
            reasons.append(f"{label}: translation drops {len(dropped)} of {len(a)}")
        if added:
            reasons.append(f"{label}: translation adds {len(added)}")
        if retyped:
            reasons.append(f"{label}: {len(retyped)} records changed type")
    if not reasons:
        try:
            own_origin = base_plugin_path.name.casefold()
            a = _nontext_records(base_plugin_path, own_origin)
            b = _nontext_records(translated_plugin_path, own_origin)
        except (OSError, ValueError, struct.error, zlib.error) as exc:
            return {"fit": "UNKNOWN", "reasons": [str(exc)], "counts": counts}
        changed = sorted(key for key in a.keys() & b.keys() if a[key] != b[key])
        counts["content_differences"] = len(changed)
        if changed:
            reasons.append(f"CONTENT_DIFFERS: {len(changed)} overlapping records differ in non-text bytes/flags")
            reasons.extend(f"{origin}:{object_id:06X}" for origin, object_id in changed[:5])
    return {"fit": "STALE" if reasons else "MATCH", "reasons": reasons, "counts": counts}


def plugin_copies(sc):
    """Every plugin file name shipped by two or more providers: {casefolded name: [copy, ...]}.

    A copy is {"name", "mod", "path", "priority", "record"} with the lowest priority first (game Data
    is -1); the last copy is the one the profile uses.
    """
    if "copies" in sc.cache:
        return sc.cache["copies"]
    chains = defaultdict(list)
    game = sc.ctx.game
    if game is not None and (game / "Data").is_dir():
        for path in sorted((game / "Data").iterdir()):
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                chains[path.name.casefold()].append(
                    {"name": path.name, "mod": GAME_LABEL, "path": path, "priority": -1})
    for mod in sc.enabled:
        folder = sc.ctx.mo2 / "mods" / mod
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix.lower() in (".esp", ".esm", ".esl"):
                chains[path.name.casefold()].append(
                    {"name": path.name, "mod": mod, "path": path, "priority": sc.priority[mod]})
    sc.cache["copies"] = {k: v for k, v in chains.items() if len(v) > 1}
    return sc.cache["copies"]


def _decoded_copy(sc, copy):
    """Classified text of one plugin copy: {key: (class, text)} plus CHT/EN counts."""
    if "texts" in copy:
        return copy
    record = read_plugin_text(copy["path"])
    owner = None if copy["mod"] == GAME_LABEL else copy["mod"]
    texts, counts, meta = {}, defaultdict(int), {}
    for origin, object_id, _rtype, sub, n, value in record["texts"]:
        if isinstance(value, int):
            raw, _source = sc.strings.lookup(copy["name"], value, strings_kind(_rtype, sub), owner)
            if raw is None:
                continue
        else:
            raw = value
        text = decode_text(raw)
        cls = source_class(text)
        texts[(origin, object_id, sub, n)] = (cls, text)
        meta[(origin, object_id, sub, n)] = (_rtype, record.get("edids", {}).get((origin, object_id)))
        counts[cls] += 1
    copy.update(record=record, texts=texts, meta=meta, cht=counts["CHT"], en=counts["EN"])
    return copy


def fit_table(sc):
    """For every translation provider that ships a plugin with the same name as a base plugin: does it
    win (priority) and does it fit?

    Per plugin name shipped by 2+ providers, the base is the copy with the least CHT text (lowest
    priority on a tie); every other copy with more CHT text than the base is a translation.
    """
    rows = []
    for _key, chain in sorted(plugin_copies(sc).items()):
        copies = [_decoded_copy(sc, c) for c in chain]
        base = min(copies, key=lambda c: (c["cht"], c["priority"]))
        top = max(c["priority"] for c in copies)
        for copy in copies:
            if copy is base or copy["cht"] <= base["cht"]:
                continue
            fit = translation_fit(base["path"], copy["path"])
            rows.append({"plugin": base["name"], "base_mod": base["mod"], "base_priority": base["priority"],
                         "base_cht": base["cht"], "base_en": base["en"],
                         "translation_mod": copy["mod"], "translation_priority": copy["priority"],
                         "translation_cht": copy["cht"], "translation_en": copy["en"],
                         "wins": copy["priority"] == top, "winner": next(c["mod"] for c in copies if c["priority"] == top),
                         "fit": fit["fit"], "reasons": fit["reasons"][:6]})
    rows.sort(key=lambda r: (r["plugin"].casefold(), r["translation_priority"]))
    return rows


# ---------------------------------------------------------------- dictionary

class _CachedDict(dict):
    """Dict carrying a file cache token that clears automatically on any in-place mutation."""
    __slots__ = ("_cache_token",)

    def __init__(self, mapping=(), token=None):
        super().__init__(mapping)
        self._cache_token = token

    def __setitem__(self, key, value):
        self._cache_token = None
        return super().__setitem__(key, value)

    def __delitem__(self, key):
        self._cache_token = None
        return super().__delitem__(key)

    def update(self, *args, **kwargs):
        self._cache_token = None
        return super().update(*args, **kwargs)

    def pop(self, *args):
        self._cache_token = None
        return super().pop(*args)

    def popitem(self):
        self._cache_token = None
        return super().popitem()

    def clear(self):
        self._cache_token = None
        return super().clear()

    def setdefault(self, key, default=None):
        if key not in self:
            self._cache_token = None
        return super().setdefault(key, default)

    def __ior__(self, other):
        self._cache_token = None
        return super().__ior__(other)


_DICTIONARY_CACHE: dict[str, tuple[int, int, dict[str, str]]] = {}


def load_dictionary(path):
    """The hand dictionary {EN text: CHT text} of config/cht-dictionary.json (empty if absent)."""
    path = Path(path)
    if not path.is_file():
        return {}
    try:
        st = path.stat()
        key = str(path.resolve())
    except OSError:
        st, key = None, None
    if st is not None and key is not None:
        cached = _DICTIONARY_CACHE.get(key)
        if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return _CachedDict(cached[2], (key, st.st_mtime_ns, st.st_size))
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, dict) or not all(isinstance(k, str) and isinstance(v, str)
                                                for k, v in entries.items()):
        raise ValueError(f"{path}: 'entries' must map EN text to CHT text")
    loaded = dict(entries)
    if st is not None and key is not None:
        _DICTIONARY_CACHE[key] = (st.st_mtime_ns, st.st_size, loaded)
        return _CachedDict(loaded, (key, st.st_mtime_ns, st.st_size))
    return loaded


def merge_dictionary(hand, harvested):
    """Hand entries win over harvested ones."""
    return {**harvested, **hand}


def usable_dictionary(entries):
    """Split a dictionary into entries that may be written into a plugin and rejected ones.

    An entry is usable when the key is plain English text (not an identifier) or Simplified Chinese
    (its Traditional conversion), the value is Traditional Chinese, and both carry the same
    placeholders (<Alias=...>, %s, $KEY, {0}).
    """
    usable, rejected = {}, []
    for en, cht in entries.items():
        if _KANA.search(en) or _KANA.search(cht):
            rejected.append({"en": en, "reason": "kana (Japanese) text is not converted"})
        elif classify_source(en) not in ("EN", "CHS"):
            rejected.append({"en": en, "reason": "key is not plain English or Simplified Chinese text"})
        elif classify(cht) != "CHT":
            rejected.append({"en": en, "reason": "value is not Traditional Chinese"})
        elif _placeholders(en) != _placeholders(cht):
            rejected.append({"en": en, "reason": "placeholders differ"})
        else:
            usable[en] = cht
    return usable, rejected


def _usable_fill_dictionary(sc, dictionary):
    """Apply deterministic fallback to current gaps, then enforce fill acceptance rules."""
    fallback = dict(dictionary)
    for gap in (*sc.gaps, *getattr(sc, "refill_gaps", ())):
        text = gap.get("text")
        if not isinstance(text, str) or text in fallback or _KANA.search(text):
            continue
        converted = _translation_for(text, {})
        if converted is not None:
            fallback[text] = converted
    # The owner terminology layer is the last word, after official, hand and model values.
    return usable_dictionary(owner_terms.apply_table(fallback))


_GLUED_EDID = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,}(?=[\u4e00-\u9fff])")


def broken_cht_copy(en, cht):
    """A harvested CHT value that starts with an ASCII identifier glued to Chinese text (an EDID
    from a broken copy, e.g. AudioTemplate奶牛) which the English source does not contain."""
    match = _GLUED_EDID.match(cht)
    return bool(match) and match.group(0).casefold() not in en.casefold()


def harvest_dictionary(sc):
    """Consistent EN -> CHT pairs found wherever one source holds EN and another CHT for the same
    (FormID, subrecord, occurrence) or Interface key.

    Sources: load-order overrides (a later plugin carries the CHT of an earlier plugin's EN), copies of
    the same plugin shipped by different mods (a base and its translations, winners or not), and
    Interface/Translations english and chinese files of every provider. Pairs whose placeholders
    differ are dropped; editor-style identifiers are skipped. One EN text with two different CHT
    texts is a conflict and stays out of the dictionary.
    Returns {"entries", "conflicts", "sources", "pairs_total"}.
    """
    pairs = defaultdict(lambda: defaultdict(int))  # en -> cht -> support
    stats = defaultdict(int)

    def feed(source, items):
        chts = {t for c, t in items if c == "CHT"}
        if not chts:
            return
        stats[source + "_identifier_skipped"] += sum(1 for c, _ in items if c == "ID")
        for en in {t for c, t in items if c == "EN"}:
            for cht in chts:
                if broken_cht_copy(en, cht):
                    stats["broken_cht_skipped"] += 1
                elif _placeholders(en) != _placeholders(cht):
                    stats["placeholder_mismatch"] += 1
                else:
                    pairs[en][cht] += 1
                    stats[source + "_pairs"] += 1

    for entries in sc.occurrences.values():
        if len(entries) > 1:
            feed("load_order", entries)
    merged = defaultdict(list)
    for chain in plugin_copies(sc).values():
        for copy in chain:
            if copy["mod"] == FILL_MOD:
                continue  # own generated fill is never external CHT evidence
            for key, item in _decoded_copy(sc, copy)["texts"].items():
                if item[0] in ("EN", "ID", "CHT"):
                    merged[(chain[0]["name"].casefold(),) + key].append(item)
    for entries in merged.values():
        feed("plugin_copies", entries)
    stems = defaultdict(lambda: defaultdict(list))
    for rel, chain in sc.providers.items():
        match = _TRANSLATION_FILE.match(rel)
        if not match:
            continue
        for _mod, path in chain:
            if _mod == FILL_MOD:
                continue  # generated loose translations are derived outputs
            try:
                values = parse_translation_txt(path)
            except (OSError, ValueError):
                stats["interface_unreadable"] += 1
                continue
            for key, value in values.items():
                stems[match.group(1)][key].append((source_class(value), value))
    for keys in stems.values():
        for items in keys.values():
            feed("interface", items)
    entries, conflicts = {}, {}
    for en in sorted(pairs):
        options = pairs[en]
        if len(options) == 1:
            entries[en] = next(iter(options))
        else:
            conflicts[en] = dict(sorted(options.items(), key=lambda kv: (-kv[1], kv[0])))
    return {"entries": entries, "conflicts": conflicts, "sources": dict(sorted(stats.items())),
            "pairs_total": sum(len(v) for v in pairs.values())}


def harvest_positional(sc):
    """Old translated text carried onto the current original, field by field.

    {(plugin, origin, object_id, subrecord, n): (EN, CHT)} for every plugin shipped by two or more
    providers where a translated copy (more CHT text than the base copy, as in fit_table) holds
    Chinese text at a field whose record still exists in the base with English text. Harvest by
    FormID and subrecord survives an EN text that changed between versions, and an EN text that
    has two different translations elsewhere (which harvest_dictionary drops as a conflict).
    The field must have the same record type and the same EDID in the base and the old copy (a
    compacted or reused FormID is skipped). Simplified Chinese is converted to the Taiwan form
    first (Mainland wording already in Traditional characters is not changed); the result must be
    Traditional Chinese and carry the same placeholders and the same digit sequence as the source.
    A later (higher priority) translation copy wins a disagreement.
    """
    found = {}
    if not hasattr(sc, "cache"):  # a hand-built scan without plugin copies has nothing to harvest
        return found
    for chain in plugin_copies(sc).values():
        copies = [_decoded_copy(sc, copy) for copy in chain if copy["mod"] != FILL_MOD]
        if len(copies) < 2:
            continue
        base = min(copies, key=lambda c: (c["cht"], c["priority"]))
        for copy in sorted(copies, key=lambda c: c["priority"]):
            if copy is base or copy["cht"] <= base["cht"]:
                continue
            for field, (cls, text) in copy["texts"].items():
                if cls not in ("CHT", "CHS"):
                    continue
                source = base["texts"].get(field)
                if source is None or source[0] != "EN":
                    continue
                rtype, edid = base["meta"].get(field, (None, None))
                old_rtype, old_edid = copy["meta"].get(field, (None, None))
                if rtype is None or rtype != old_rtype or not edid or edid != old_edid:
                    continue
                target = text if cls == "CHT" else _s2twp_output(text)
                if (classify(target) != "CHT" or _KANA.search(target) or
                        _placeholders(source[1]) != _placeholders(target)):
                    continue
                if re.findall(r"\d+", source[1]) != re.findall(r"\d+", target):
                    continue
                found[(base["name"].casefold(), rtype, *field)] = (source[1], target)
    return found


# ---------------------------------------------------------------- fill plugin

_COMPRESSED = 0x00040000


def _encode_sub(kind, payload):
    if len(payload) > 0xFFFF:
        return b"XXXX" + struct.pack("<HI", 4, len(payload)) + kind + struct.pack("<H", 0) + payload
    return kind + struct.pack("<H", len(payload)) + payload


def _rebuild_body(body, wanted, replacements):
    """Re-emit a record body with some text subrecords replaced.

    `replacements` maps (subrecord, occurrence) to new text. Returns (new body, replaced count), or
    None when the original subrecord stream does not round-trip byte for byte (then it is not safe to
    copy). Every other subrecord is kept byte-identical.
    """
    original, rebuilt, seen, replaced = [], [], defaultdict(int), 0
    for kind, payload in iter_subrecords(body):
        original.append(_encode_sub(kind, payload))
        if kind in wanted:
            name = kind.decode("latin-1")
            n = seen[name]
            seen[name] += 1
            new = replacements.get((name, n))
            if new is not None:
                payload = new.encode("utf-8") + b"\0"
                replaced += 1
        rebuilt.append(_encode_sub(kind, payload))
    if b"".join(original) != body:
        return None
    return b"".join(rebuilt), replaced


def _record_bytes(source_header, body):
    """A record with the source's type, FormID, version-control info and flags (uncompressed)."""
    flags = struct.unpack_from("<I", source_header, 8)[0] & ~_COMPRESSED
    return source_header[0:4] + struct.pack("<II", len(body), flags) + source_header[12:24] + body


def _tes4_bytes(raw_masters, record_count, description=b"ModOps CHT dictionary fill\0"):
    body = (_encode_sub(b"HEDR", struct.pack("<fII", 1.71, record_count, 0x800))
            + _encode_sub(b"CNAM", b"ModOps\0") + _encode_sub(b"SNAM", description)
            + b"".join(_encode_sub(b"MAST", raw) + _encode_sub(b"DATA", b"\0" * 8)
                       for raw in raw_masters))
    return b"TES4" + struct.pack("<II", len(body), 0x200) + struct.pack("<IIHH", 0, 0, 44, 0) + body


def _record_paths(mm, size, start):
    """Attach source GRUP offsets to the shared walker's validated record stream.

    Only group headers between yielded records are inspected here. The shared walker
    remains responsible for bounds/depth validation and skipped top-level groups.
    """
    cursor, stack = start, []
    for rec in iter_records(mm, size, start, top=_TOP_GROUPS):
        pos = rec[0]
        while cursor < pos:
            while stack and cursor >= stack[-1][1]:
                stack.pop()
            end = cursor + struct.unpack_from("<I", mm, cursor + 4)[0]
            if end <= pos:  # an empty or excluded group
                cursor = end
            else:
                stack.append((cursor, end))
                cursor += 24
        while stack and pos >= stack[-1][1]:
            stack.pop()
        yield rec, tuple(g[0] for g in stack)
        cursor = rec[4]


# Skyrim SE parent records: explicit subrecord classification for FormID
# rewriting. A name not in either set is NOT safe to copy. In particular,
# VMAD and water-current structures require dedicated decoders, rather
# than a generic 4-byte substitution. WRLD RNAM has one below.
_PARENT_FORM_IDS = {
    b"DIAL": frozenset((b"BNAM", b"QNAM")),  # branch, owning quest
    b"CELL": frozenset((b"LTMP", b"XLCN", b"XCWT", b"XOWN",
                        b"XILL", b"XCCM", b"XCAS", b"XEZN",
                        b"XCMO", b"XCIM")),
    b"WRLD": frozenset((b"LTMP", b"XEZN", b"XLCN", b"WNAM",
                        b"CNAM", b"NAM2", b"NAM3", b"INAM",
                        b"ZNAM")),
}
_PARENT_FORM_ID_ARRAYS = {
    b"DIAL": frozenset(),
    b"CELL": frozenset((b"XCLR",)),  # four-byte REGN FormIDs
    b"WRLD": frozenset(),
}
_PARENT_NON_FORM_IDS = {
    b"DIAL": frozenset((b"EDID", b"FULL", b"PNAM", b"DATA",
                        b"SNAM", b"TIFC")),
    b"CELL": frozenset((b"EDID", b"FULL", b"DATA", b"XCLC",
                        b"XCLL", b"XCLW", b"XNAM", b"XWEM",
                        b"XRNK", b"TVDT", b"MHDT")),
    b"WRLD": frozenset((b"EDID", b"FULL", b"WCTR", b"PNAM",
                        b"NAM4", b"DNAM", b"ICON", b"MICO",
                        b"MODL", b"MODT", b"MNAM", b"ONAM",
                        b"NAMA", b"DATA", b"NAM0", b"NAM9",
                        b"TNAM", b"UNAM", b"XWEM", b"NNAM",
                        b"XNAM", b"MHDT")),
}
# Fixed-size *non*-FormID values that could otherwise be mistaken for IDs.
_PARENT_FIXED_NO_IDS = {
    b"DIAL": {b"PNAM": (4,), b"DATA": (4,), b"SNAM": (4,),
              b"TIFC": (4,)},
    b"CELL": {b"DATA": (1, 2), b"XCLW": (4,), b"XRNK": (4,)},
    b"WRLD": {b"PNAM": (2,), b"NAM4": (4,), b"DNAM": (8,),
              b"ONAM": (16,), b"NAMA": (4,), b"DATA": (1,),
              b"NAM0": (8,), b"NAM9": (8,)},
}


def _winning_parent_index(path, cache):
    """One read-only lookup per winner file; never copy its child GRUPs."""
    if path not in cache:
        def collect(mm, size):
            header = read_tes4(mm, size)
            origins = _origins(header["masters"], path)
            rows = {}
            for (pos, kind, flags, form, end, _dial), _groups in _record_paths(
                    mm, size, header["start"]):
                if kind not in _PARENT_FORM_IDS or not form:
                    continue
                index = form >> 24
                if index >= len(origins):
                    continue
                key = (kind, (origins[index], form & 0xFFFFFF))
                # A duplicate record header within one winning file is
                # ambiguous. Never take an arbitrary first/last candidate.
                rows[key] = None if key in rows else bytes(mm[pos:end])
            return (header["masters"], header["raw_masters"],
                    bool(header["flags"] & 0x80), rows)
        cache[path] = _open_plugin(path, collect)
    return cache[path]


def _inline_parent_full(path, kind, payload, resolve):
    """Inline payload for a localized winner's FULL string ID: resolve(path, kind, tag, id) gives
    the text (None when unavailable); ID 0 is an empty name. Unresolvable IDs fail closed."""
    if len(payload) != 4:
        raise ValueError("winning parent localized FULL is not a string ID")
    sid = struct.unpack("<I", payload)[0]
    if sid == 0:
        return b"\0"
    text = resolve(path, kind, b"FULL", sid)
    if not isinstance(text, str) or "\0" in text:
        raise ValueError(f"winning parent localized FULL ID {sid} is unavailable")
    return text.encode("utf-8") + b"\0"


def _remap_winning_parent(path, kind, identity, master_names, raw_masters,
                          load_order, cache, resolve=None):
    """Return (uncompressed winning record, additional MAST pairs).

    Prefix masters are fixed because source child bytes use their indices.
    Both the header FormID and the only explicitly typed FormID subrecords
    are remapped. Unknown structures fail closed, never guessed by alignment.
    A localized winner's FULL string ID is inlined through `resolve`
    (see _inline_parent_full), because every fill plugin is nonlocalized.
    """
    wmasters, wraw, localized, entries = _winning_parent_index(path, cache)
    winner = entries.get((kind, identity))
    if winner is None:
        raise ValueError("winning parent record missing or ambiguous")
    if localized and resolve is None:
        raise ValueError("winning parent is localized")
    origins = [*(name.casefold() for name in wmasters), path.name.casefold()]
    if len(set(origins)) != len(origins):
        raise ValueError("winning parent has duplicate master names")
    header = winner[:24]
    if header[:4] != kind:
        raise ValueError("winning parent record type differs")
    compressed = bool(struct.unpack_from("<I", header, 8)[0] & 0x00040000)
    body = winner[24:]
    if compressed:
        if len(body) < 4:
            raise ValueError("winning parent compressed data too short")
        length = struct.unpack_from("<I", body)[0]
        body = zlib.decompress(body[4:])
        if len(body) != length:
            raise ValueError("winning parent decompressed size differs")
    values = [struct.unpack_from("<I", header, 12)[0]]
    chunks = []
    for tag, payload in iter_subrecords(body):
        if localized and tag == b"FULL":
            payload = _inline_parent_full(path, kind, payload, resolve)
        if kind == b"WRLD" and tag == b"RNAM":
            # One RNAM: grid Y:i16, grid X:i16, count:u32, then
            # count entries of (ref:FormID, y:i16, x:i16). The first
            # eight bytes hold no FormID. Never rewrite grid/count.
            if len(payload) < 8:
                raise ValueError("winning parent malformed subrecord RNAM")
            count = struct.unpack_from("<I", payload, 4)[0]
            if len(payload) != 8 + 8 * count:
                raise ValueError("winning parent malformed subrecord RNAM")
            offsets = range(8, len(payload), 8)
        elif tag in _PARENT_FORM_IDS[kind]:
            if len(payload) != 4:
                raise ValueError("winning parent malformed subrecord " +
                                 tag.decode("latin-1"))
            offsets = (0,)
        elif tag in _PARENT_FORM_ID_ARRAYS[kind]:
            if len(payload) % 4:
                raise ValueError("winning parent malformed subrecord " +
                                 tag.decode("latin-1"))
            offsets = range(0, len(payload), 4)
        elif tag in _PARENT_NON_FORM_IDS[kind]:
            allowed = _PARENT_FIXED_NO_IDS[kind].get(tag)
            if allowed and len(payload) not in allowed:
                raise ValueError("winning parent malformed subrecord " +
                                 tag.decode("latin-1"))
            offsets = ()
        else:
            raise ValueError("winning parent has unmapped subrecord " +
                             tag.decode("latin-1"))
        chunks.append((tag, payload, offsets))
        values.extend(struct.unpack_from("<I", payload, offset)[0]
                      for offset in offsets)
    required = {path.name.casefold()}  # Explicitly depend on winning patch.
    for value in values:
        if value == 0:
            continue
        index = value >> 24
        if index >= 0xFE:
            raise ValueError(f"winning parent unsupported light/dynamic FormID {value:08X}")
        if index >= len(origins):
            raise ValueError(f"winning parent unresolved FormID {value:08X}")
        required.add(origins[index])
    names = {name.casefold() for name in master_names}
    choices = {name.casefold(): (name, raw)
               for name, raw in zip(wmasters, wraw)}
    choices[path.name.casefold()] = (
        path.name, path.name.encode("cp1252") + b"\0")
    order = {name.casefold(): i for i, name in enumerate(load_order)}
    missing = required - names
    if any(name not in order for name in missing):
        raise ValueError("winning parent required master not in load order: " +
                         ", ".join(sorted(missing - order.keys())))
    if len(master_names) + len(missing) > 254:
        raise ValueError("winning parent exceeds 254 full-master limit")
    extra = [choices[name] for name in sorted(missing, key=order.__getitem__)]
    final = {name.casefold(): i for i, name in enumerate(
        (*master_names, *(name for name, _raw in extra)))}

    def remap(value):
        if value == 0:
            return 0
        origin = origins[value >> 24]
        return (final[origin] << 24) | (value & 0xFFFFFF)

    rebuilt = []
    for tag, payload, offsets in chunks:
        if offsets:
            data = bytearray(payload)
            for offset in offsets:
                value = struct.unpack_from("<I", data, offset)[0]
                struct.pack_into("<I", data, offset, remap(value))
            payload = bytes(data)
        rebuilt.append(_encode_sub(tag, payload))
    updated = bytearray(header)
    struct.pack_into("<I", updated, 12, remap(values[0]))
    return _record_bytes(bytes(updated), b"".join(rebuilt)), extra


def _parent_semantic_record(raw, kind, master_names, inline_full=None):
    """Compare full parent content modulo verified FormID-index remapping.

    Every subrecord stays byte-identical except explicitly classified
    FormID slots. Decode slots to (origin plugin, object ID), including
    the header FormID; never regard an unknown tag as opaque safe data.
    `inline_full` maps a localized FULL string ID payload to its inline text.
    """
    if len(raw) < 24 or raw[:4] != kind:
        raise ValueError("winning parent integrity mismatch: record header")
    size, flags, form = struct.unpack_from("<III", raw, 4)
    if size != len(raw) - 24:
        raise ValueError("winning parent integrity mismatch: record length")
    body = raw[24:]
    if flags & 0x00040000:
        if len(body) < 4:
            raise ValueError("winning parent integrity mismatch: compressed size")
        expected = struct.unpack_from("<I", body)[0]
        body = zlib.decompress(body[4:])
        if len(body) != expected:
            raise ValueError("winning parent integrity mismatch: decompressed size")
    names = tuple(name.casefold() for name in master_names)
    if len(names) > 254 or len(set(names)) != len(names):
        raise ValueError("winning parent integrity mismatch: full-master limit or duplicates")

    def reference(value):
        if not value:
            return None
        index = value >> 24
        if index >= len(names) or index >= 0xFE:
            raise ValueError("winning parent integrity mismatch: FormID master index")
        return names[index], value & 0xFFFFFF

    fields = []
    for tag, payload in iter_subrecords(body):
        if inline_full is not None and tag == b"FULL":
            payload = inline_full(payload)
        if kind == b"WRLD" and tag == b"RNAM":
            if len(payload) < 8 or len(payload) != (
                    8 + 8 * struct.unpack_from("<I", payload, 4)[0]):
                raise ValueError("winning parent integrity mismatch: RNAM layout")
            offsets = range(8, len(payload), 8)
        elif tag in _PARENT_FORM_IDS[kind]:
            if len(payload) != 4:
                raise ValueError("winning parent integrity mismatch: FormID size")
            offsets = (0,)
        elif tag in _PARENT_FORM_ID_ARRAYS[kind]:
            if len(payload) % 4:
                raise ValueError("winning parent integrity mismatch: FormID array")
            offsets = range(0, len(payload), 4)
        elif tag in _PARENT_NON_FORM_IDS[kind]:
            allowed = _PARENT_FIXED_NO_IDS[kind].get(tag)
            if allowed and len(payload) not in allowed:
                raise ValueError("winning parent integrity mismatch: fixed subrecord")
            offsets = ()
        else:
            raise ValueError("winning parent has unmapped subrecord " +
                             tag.decode("latin-1"))
        template = bytearray(payload)
        references = []
        for offset in offsets:
            references.append(reference(struct.unpack_from("<I", payload, offset)[0]))
            template[offset:offset + 4] = b"\0" * 4
        fields.append((tag, bytes(template), tuple(references)))
    return (kind, flags & ~0x00040000, raw[16:24],
            reference(form), tuple(fields))


def _assert_winning_parent_integrity(path, kind, identity, rewritten,
                                     master_names, extra, cache, resolve=None):
    """Independent build-time comparison with the real W record; fail closed."""
    masters, _raw, localized, rows = _winning_parent_index(path, cache)
    original = rows.get((kind, identity))
    if original is None:
        raise ValueError("winning parent integrity mismatch: missing original")
    if localized and resolve is None:
        raise ValueError("winning parent is localized")
    target_names = [*master_names, *(name for name, _raw in extra)]
    if len(target_names) > 254:
        raise ValueError("winning parent integrity mismatch: exceeds 254 full masters")
    before = _parent_semantic_record(
        original, kind, [*masters, path.name],
        (lambda payload: _inline_parent_full(path, kind, payload, resolve)) if localized else None)
    after = _parent_semantic_record(rewritten, kind, target_names)
    if before != after:
        raise ValueError("winning parent integrity mismatch: subrecord or FormID differs")


def _fill_one(plugin, items, record_winners, *, load_order=(),
              winning_cache=None, localized_lookup=None, dictionary=None, force=()):
    """Build one fill plugin for one source plugin.

    `force` is a set of (origin, object_id) records of this plugin that are copied unchanged even
    though they have no text to fill (the conflict patch's fill re-asserts a record that another
    fill had to copy as a parent). `items` is [(gap index, gap, CHT text)]. Source masters + source remain
    an immutable prefix (source child FormIDs unchanged). A winning parent may
    append masters and have only its own FormIDs remapped to the fill indices.
    Returns {"data", "records", "strings", "filled": {gap index}, "skipped": [...]}.
    """
    wanted = defaultdict(dict)
    for index, gap, cht in items:
        wanted[(gap["origin"], gap["object_id"])][(gap["subrecord"], gap["n"])] = (index, gap, cht)
    for key in force:
        wanted.setdefault(key, {})
    out = {"records": 0, "strings": 0, "filled": set(), "skipped": [],
           "validated_targets": {}, "parent_keys": set(), "keys": set()}
    selected, parents, tree = {}, {}, {}
    winning_cache = {} if winning_cache is None else winning_cache
    localized_fields = defaultdict(dict)
    if plugin["record"]["localized"]:
        # A localized ESP may still contain inline MGEF.DNAM / ACTI.RNAM /
        # FLOR.RNAM. The fill ESP is intentionally nonlocalized, so any
        # accompanying string IDs must be resolved and inlined as well.
        for origin, oid, kind, sub, n, value in plugin["record"]["texts"]:
            if isinstance(value, int):
                localized_fields[(origin, oid, kind)][(sub, n)] = value

    def parent_text(path, kind, tag, sid):
        """A localized winning parent's text as the scanner reads it, translated by exact key."""
        if localized_lookup is None:
            return None
        raw, _source = localized_lookup(path.name, sid, strings_kind(kind.decode(), tag.decode()))
        if raw is None:
            return None
        text = decode_text(raw)
        return (dictionary or {}).get(text, text)

    def build(mm, size):
        header = read_tes4(mm, size)
        masters, start = header["masters"], header["start"]
        out["masters"] = [*masters, plugin["name"]]
        try:
            source_master = plugin["name"].encode("cp1252") + b"\0"
            for raw in header["raw_masters"]:
                raw.rstrip(b"\0").decode("cp1252")  # do not invent a filename for undecodable bytes
        except UnicodeError as exc:
            out["skipped"].append({"plugin": plugin["name"], "record": "TES4",
                                   "reason": f"master filename is not representable in cp1252: {exc}"})
            return
        out["raw_masters"] = [*header["raw_masters"], source_master]
        origins = _origins(masters, plugin["path"])
        for rec, path in _record_paths(mm, size, start):
            pos, kind, flags, form_id, end, _dial = rec
            if kind in (b"WRLD", b"CELL", b"DIAL"):
                parents[(kind, form_id)] = (pos, end, path)
            subs = _SUBS.get(kind)
            if subs is None or not form_id:
                continue
            index = (form_id >> 24) & 0xFF
            key = (origins[index], form_id & 0xFFFFFF) if index < len(origins) else None
            if key not in wanted:
                continue
            replacements = {sub: cht for sub, (_i, _gap, cht) in wanted[key].items()}
            localized_targets = {}
            if plugin["record"]["localized"]:
                # Fail closed for unfamiliar localized inline layouts. Every
                # selected field and every localized ID in the record must be
                # in the audited schema before IDs are resolved and inlined.
                audited_fields = _LOCALIZED_TEXT_LAYOUTS.get(kind)
                localized_record_fields = localized_fields.get(
                    (key[0], key[1], kind.decode()), {})
                selected_fields = {sub.encode() for sub, _n in replacements}
                if (audited_fields is None or
                        not selected_fields <= audited_fields or
                        any(sub.encode() not in audited_fields
                            for sub, _n in localized_record_fields)):
                    out["skipped"].append({"formid": f"{key[0]}:{key[1]:06X}",
                                           "record": kind.decode(),
                                           "reason": "localized inline record type not audited"})
                    continue
                unresolved = None
                for field, sid in localized_record_fields.items():
                    if field in replacements:
                        continue
                    if localized_lookup is None:
                        unresolved = f"{field[0]} ID {sid}: no localized resource resolver"
                        break
                    raw, _source = localized_lookup(
                        plugin["name"], sid, strings_kind(kind.decode(), field[0]))
                    if raw is None:
                        unresolved = f"{field[0]} ID {sid}: localized resource unavailable"
                        break
                    text = decode_text(raw)
                    if "\0" in text:
                        unresolved = f"{field[0]} ID {sid}: invalid localized text"
                        break
                    target = (dictionary or {}).get(text, text)
                    replacements[field] = target
                    if _verified_target_pair(text, target, dictionary or {}):
                        localized_targets[field] = (text, target)
                if unresolved:
                    out["skipped"].append({"formid": f"{key[0]}:{key[1]:06X}",
                                           "record": kind.decode(), "reason": unresolved})
                    continue
            try:
                built = _rebuild_body(_record_body(mm, pos, end, flags), subs, replacements)
            except (ValueError, struct.error, zlib.error) as exc:
                raise _record_error(plugin["path"], kind, form_id, pos, exc) from exc
            if built is None or built[1] != len(replacements):
                out["skipped"].append({"formid": f"{key[0]}:{key[1]:06X}", "record": kind.decode(),
                                       "reason": "record layout does not round-trip" if built is None
                                       else "text subrecord not found at its occurrence"})
                continue
            if not path:
                raise ValueError(f"fill record has no top-level GRUP at {pos}")
            required, losing_parent = {}, None
            # Work on tentative master additions: an unsafe parent must not
            # change the fill's MAST list or count a child as translated.
            next_names = list(out["masters"])
            next_raw = list(out["raw_masters"])
            for depth, group_pos in enumerate(path):
                label, group_type = struct.unpack_from("<II", mm, group_pos + 8)
                parent_kind = {1: b"WRLD", 6: b"CELL", 7: b"DIAL"}.get(group_type)
                if parent_kind:
                    parent = parents.get((parent_kind, label))
                    if parent is None or parent[2] != path[:depth]:
                        raise ValueError(f"missing/misplaced {parent_kind.decode()} parent for GRUP at {group_pos}")
                    p_pos, p_end, p_path = parent
                    if label >> 24 >= len(origins):
                        raise ValueError(f"unresolved parent FormID {label:08X} at {p_pos}")
                    parent_key = (origins[label >> 24], label & 0xFFFFFF)
                    winner = record_winners.get(parent_key)
                    if winner == plugin["path"]:
                        required[p_pos] = (p_path, bytes(mm[p_pos:p_end]))
                    elif p_pos in selected:
                        # This parent has already been remapped and emitted
                        # by a previous selected child.
                        required[p_pos] = selected[p_pos]
                    else:
                        try:
                            if (not isinstance(winner, Path) or
                                    (winner.name.casefold().startswith(
                                        Path(FILL_NAME).stem.casefold()) and
                                     winner.parent.name == FILL_MOD)):
                                raise ValueError("winning parent is not a real active plugin")
                            data, extra = _remap_winning_parent(
                                winner, parent_kind, parent_key, next_names,
                                next_raw, load_order, winning_cache, resolve=parent_text)
                            _assert_winning_parent_integrity(
                                winner, parent_kind, parent_key, data,
                                next_names, extra, winning_cache, resolve=parent_text)
                            next_names.extend(name for name, _raw in extra)
                            next_raw.extend(raw for _name, raw in extra)
                            required[p_pos] = (p_path, data)
                            out["parent_keys"].add(parent_key)
                        except (OSError, UnicodeError, ValueError, struct.error,
                                zlib.error, PluginError) as exc:
                            losing_parent = {
                                "formid": f"{key[0]}:{key[1]:06X}",
                                "record": kind.decode(),
                                "parent": f"{parent_key[0]}:{parent_key[1]:06X}",
                                "winner": str(winner), "reason": str(exc)}
                            break
                elif group_type in (8, 9, 10):
                    if depth == 0 or struct.unpack_from("<II", mm, path[depth - 1] + 8) != (label, 6):
                        raise ValueError(f"CELL child GRUP has a mismatched parent at {group_pos}")
            if losing_parent:
                out["skipped"].append(losing_parent)
                continue
            out["masters"], out["raw_masters"] = next_names, next_raw
            for parent_pos, parent in required.items():
                selected.setdefault(parent_pos, parent)
            selected[pos] = (path, _record_bytes(bytes(mm[pos:pos + 24]), built[0]))
            out["keys"].add(key)
            out["strings"] += len(wanted[key])
            out["filled"].update(i for i, _gap, _c in wanted[key].values()
                                 if i is not None)
            for (sub, n), (_index, gap, target) in wanted[key].items():
                source = gap["text"]
                if _verified_target_pair(
                        source, target,
                        {source: target} if gap.get("positional") else dictionary or {},
                        japanese=bool(gap.get("japanese_source"))):
                    out["validated_targets"][(key[0], key[1], sub, n)] = (
                        source, target)
            for (sub, n), pair in localized_targets.items():
                out["validated_targets"][(key[0], key[1], sub, n)] = pair
        # Retain only selected branches; parent records do not drag in their siblings/children.
        for pos, (path, data) in selected.items():
            branch = tree
            for group_pos in path:
                if group_pos not in branch:
                    branch[group_pos] = (bytes(mm[group_pos:group_pos + 24]), {})
                branch = branch[group_pos][1]
            branch[pos] = data
    _open_plugin(plugin["path"], build)
    if not selected:
        out["data"] = b""
        return out

    def emit(branch):
        parts, group_count = [], 0
        for pos in sorted(branch):
            node = branch[pos]
            if isinstance(node, bytes):
                parts.append(node)
            else:
                header, children = node
                content, nested = emit(children)
                parts.append(header[:4] + struct.pack("<I", 24 + len(content)) + header[8:] + content)
                group_count += 1 + nested
        return b"".join(parts), group_count

    content, group_count = emit(tree)
    out["records"] = len(selected)
    out["data"] = _tes4_bytes(out["raw_masters"], out["records"] + group_count) + content
    return out


_CHT_SKSE_FONT = "NotoSansJP-Medium.ttf"  # Smaller installed OFL fallback.
_CHT_FULL_CJK_FONT = "JunkItOverlay-CJK.ttf"  # Complete Hant glyph set.
_CHT_FONT_TARGETS = (
    ("Dialogue History ", "Interface/DialogueHistory/fonts.ini",
     frozenset({"buttonfont", "titlefont", "localhistoryfont",
                "globalhistoryfont"})),
    ("Floating Subtitles ", "Interface/FloatingSubtitles/fonts.ini",
     frozenset({"primaryfont", "secondaryfont"})),
)


def _patch_cht_font_ini(raw, sections, *, font=_CHT_SKSE_FONT):
    """Rewrite only selected sFont values, leaving every other INI byte alone."""
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    try:
        text = raw.decode("utf-8-sig")
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.read_string(text)
    except (UnicodeError, configparser.Error):
        return raw, {}
    present = {section.casefold(): section for section in parser.sections()}
    if not sections <= set(present):
        return raw, {}
    if any(not parser.has_option(present[section], "sFont")
           for section in sections):
        return raw, {}
    changed, current, parts = {}, None, []
    for line in text.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else (
            "\n" if line.endswith("\n") else (
                "\r" if line.endswith("\r") else ""))
        body = line[:-len(ending)] if ending else line
        heading = re.fullmatch(r"\s*\[\s*([^\]\r\n]+?)\s*\]\s*", body)
        if heading:
            current = heading.group(1).strip().casefold()
        match = re.fullmatch(
            r"(\s*sFont\s*=\s*)([^;#\r\n]*?)(\s*(?:[;#].*)?)",
            body, flags=re.IGNORECASE)
        if current in sections and match is not None:
            before = match.group(2).strip()
            if before != font:
                body = match.group(1) + font + match.group(3)
                changed[current] = font
        parts.append(body + ending)
    if not changed:
        return raw, {}
    output = bom + "".join(parts).encode("utf-8")
    return output, changed


def _cht_skse_font_fills(sc):
    """Prepare a last-wins CHT overlay for two installed SKSE font INIs.

    Both mods load sFont filenames from Interface/ImGuiIcons/Fonts (their
    default Jost files only exist there). Prefer a locally installed,
    OFL-licensed, full-CJK font, copied into the generated Fill along with
    the source license notices; otherwise use the smaller installed OFL
    Noto Sans JP. Never publish a config whose font would be unavailable.
    """
    ctx = getattr(sc, "ctx", None)
    mo2 = getattr(ctx, "mo2", None)
    enabled = getattr(sc, "enabled", ())
    if mo2 is None or not enabled:
        return []
    base = Path(mo2) / "mods"
    font_ready = any(
        (base / mod / "Interface/ImGuiIcons/Fonts" /
         _CHT_SKSE_FONT).is_file() and
        (base / mod / "Interface/ImGuiIcons/Fonts/OFL.txt").is_file()
        for mod in enabled if mod != FILL_MOD)
    if not font_ready:
        return []
    selected_font, cjk_sources = _CHT_SKSE_FONT, None
    # Noto Sans JP misses several common Traditional Chinese glyphs (e.g.
    # 嗯/夠/啟). Junk It's OFL-derived overlay provides full CJK coverage;
    # preserve its two upstream OFL notices when repackaging it.
    for mod in enabled:
        if not mod.startswith("Junk It ") or mod == FILL_MOD:
            continue
        directory = base / mod / "Interface/JunkIt"
        names = (_CHT_FULL_CJK_FONT, "LICENSE.md",
                 "OFL.txt", "ResourceHanRounded-OFL.txt")
        paths = {name: directory / name for name in names}
        if not all(path.is_file() for path in paths.values()):
            continue
        try:
            licenses = {name: paths[name].read_bytes() for name in names[1:]}
            if (b"SIL OPEN FONT LICENSE" not in licenses["OFL.txt"]
                    or b"SIL OPEN FONT LICENSE" not in
                    licenses["ResourceHanRounded-OFL.txt"]
                    or b"JunkItOverlay-CJK.ttf" not in licenses["LICENSE.md"]):
                continue
        except OSError:
            continue
        selected_font, cjk_sources = _CHT_FULL_CJK_FONT, (
            mod, paths, licenses)
        break
    prepared = []
    for mod_prefix, relative, sections in _CHT_FONT_TARGETS:
        installed = any(
            mod.startswith(mod_prefix) and
            (base / mod / relative).is_file()
            for mod in enabled)
        if not installed:
            continue
        if (Path(mo2) / "overwrite" / relative).exists():
            continue  # MO2 overwrite would beat the generated fill.
        source = next(
            ((mod, base / mod / relative) for mod in reversed(enabled)
             if mod != FILL_MOD and (base / mod / relative).is_file()),
            None)
        if source is None:
            continue
        owner, path = source
        try:
            raw = path.read_bytes()
            data, changed = _patch_cht_font_ini(
                raw, sections, font=selected_font)
        except OSError:
            continue
        if not changed:
            continue
        info = {
            "relative": relative, "source": str(path),
            "source_mod": owner, "surface": "font_ini",
            "strings": len(changed),
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "sha256": hashlib.sha256(data).hexdigest()}
        prepared.append((relative.casefold(), info, data, changed))
    if prepared and cjk_sources is not None:
        mod, paths, licenses = cjk_sources
        # ImGui Icons is the consumer's font directory; the original font
        # remains untouched under JunkIt, and all OFL notices travel with it.
        asset_names = (
            (_CHT_FULL_CJK_FONT, _CHT_FULL_CJK_FONT, "font_asset"),
            ("LICENSE.md", "JunkItOverlay-CJK-LICENSE.md", "font_license"),
            ("OFL.txt", "JunkItOverlay-CJK-Quicksand-OFL.txt", "font_license"),
            ("ResourceHanRounded-OFL.txt",
             "JunkItOverlay-CJK-ResourceHanRounded-OFL.txt",
             "font_license"))
        for original, destination, surface in asset_names:
            path = paths[original]
            data = (path.read_bytes() if original == _CHT_FULL_CJK_FONT
                    else licenses[original])
            relative = "Interface/ImGuiIcons/Fonts/" + destination
            sha = hashlib.sha256(data).hexdigest()
            info = {
                "relative": relative, "source": str(path),
                "source_mod": mod, "surface": surface, "strings": 0,
                "source_sha256": sha, "sha256": sha}
            prepared.append((relative.casefold(), info, data, {}))
    return prepared


def _resource_fills(sc, dictionary):
    """Prepare complete winning resources before any output is written."""
    localized = {Path(p["name"]).stem.casefold() for p in sc.parsed if p["record"]["localized"]}
    prepared = []
    for rel, (owner, source) in sorted(sc.winners.items()):
        if owner == FILL_MOD:
            # A previous generated loose fill is not a source for the next
            # generation. Start from the latest actual non-generated provider
            # so old dictionary entries are rebuilt instead of inherited.
            original = next(((mod, path) for mod, path in
                             reversed(sc.providers.get(rel, ()))
                             if mod != FILL_MOD), None)
            if original is None:
                continue
            owner, source = original
        match = _TRANSLATION_FILE.match(rel)
        if match and match.group(2) == "english":
            # Use the same resolver as the writer: CHS values can be converted
            # by the deterministic S2TWP fallback even without a dictionary
            # key. Requiring exact dictionary membership here made a repeat
            # build omit files whose only prior translations came from that
            # fallback.
            if not any(_translation_for(v, dictionary) is not None
                       for v in parse_translation_txt(source).values()):
                continue
            raw = add_missing_translation_keys(source.read_bytes(), source.name)
            data, changed = fill_translation_txt(raw, dictionary)
            relative = "Interface/" + ("Translations/" if rel.startswith("interface/translations/") else "") + source.name
            surface = "translation_txt"
        elif rel.startswith("strings/") and "_english." in rel:
            stem, kind = rel[len("strings/"):].rsplit("_english.", 1)
            if stem not in localized:
                continue
            raw = source.read_bytes()
            data, changed = fill_strings(raw, kind, dictionary)
            relative, surface = "Strings/" + source.name, "localized_strings"
        elif re.fullmatch(r"interface/tweenoptions/(?:categories/)?[^/]+\.json", rel):
            raw = source.read_bytes()
            try:
                data, changed = fill_tween_json(raw, dictionary)
            except (UnicodeError, ValueError):
                continue
            relative = ("Interface/tweenoptions/" +
                        ("categories/" if "/categories/" in rel else "") + source.name)
            surface = "tween_json"
        elif re.fullmatch(r"scripts/[^/]+\.pex", rel):
            raw = source.read_bytes()
            try:
                data, changed = fill_pex_notifications(raw, source.stem, dictionary)
            except (ValueError, struct.error):
                continue  # An unparsable script is never rewritten.
            relative, surface = "Scripts/" + source.name, "pex_notifications"
        elif re.fullmatch(r"mcm/config/[^/]+/config\.json", rel):
            raw = source.read_bytes()
            try:
                data, changed = fill_mcm_config(raw, dictionary)
            except (UnicodeError, ValueError):
                continue  # A malformed or non-UTF-8 config cannot be rewritten.
            relative = "MCM/Config/" + source.parent.name + "/" + source.name
            surface = "mcm_config"
        else:
            continue
        if not changed:
            continue
        if owner == "(overwrite)":
            raise ValueError(f"MO2 overwrite would outrank the fill mod: {rel}")
        # TXT/STRINGS changes are keyed by unique physical entries; MCM
        # changes are keyed by source text and may appear in several labels.
        occurrences = (sum(text in changed for text in mcm_display_strings(
            json.loads(raw.decode("utf-8-sig"))))
            if surface == "mcm_config" else len(changed))
        info = {"relative": relative, "source": str(source), "source_mod": owner,
                "surface": surface, "strings": occurrences,
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "sha256": hashlib.sha256(data).hexdigest()}
        prepared.append((rel, info, data, changed, raw))
    _owner_term_fills(sc, prepared)
    prepared.extend(_cht_skse_font_fills(sc))
    return prepared


def owner_term_strings(base, current, kind, skip=()):
    """Rewrite entries of the CHT STRINGS table `current` whose English text in `base` (same ID)
    triggers an owner rule. IDs in `skip` are left alone. Returns (data, {id: new text}); `data` is
    `current` when nothing changes. An entry that is not valid UTF-8 (mojibake in the source table)
    is copied byte for byte and never rewritten; only UTF-8 entries that a rule matches change. A
    structural error in the table raises ValueError and the caller skips the whole table."""
    rules = owner_terms.load_rules()
    english = parse_strings(base, kind)
    directory, body, changed = bytearray(), bytearray(), {}
    for sid, start, text_start, end in _string_entries(current, kind):
        replacement = None
        try:
            old = current[text_start:end - 1].decode("utf-8")
        except UnicodeDecodeError:
            old = None
        if old is not None and sid in english and sid not in skip:
            new = owner_terms.apply(decode_text(english[sid]), old, rules)
            replacement = new if new != old else None
        directory.extend(struct.pack("<II", sid, len(body)))
        if replacement is None:
            body.extend(current[start:end])
        else:
            raw = replacement.encode("utf-8") + b"\0"
            if kind != "strings":
                body.extend(struct.pack("<I", len(raw)))
            body.extend(raw)
            changed[sid] = replacement
    if not changed:
        return current, changed
    return struct.pack("<II", len(directory) // 8, len(body)) + directory + body, changed


def owner_term_txt(base, current, skip=()):
    """Same for an Interface translation file: key by key, English value from `base`."""
    if not current.startswith(b"\xff\xfe"):
        raise ValueError("Interface translation must have a UTF-16LE BOM")
    rules = owner_terms.load_rules()
    english = _parse_translation_txt_data(base)
    parts, changed, offset = [current[:2]], {}, 2
    for line in current[2:].decode("utf-16-le").splitlines(keepends=True):
        encoded = line.encode("utf-16-le")
        content = line.rstrip("\r\n")
        key, sep, value = content.partition("\t")
        new = (owner_terms.apply(english.get(key.strip().casefold()), value, rules)
               if key.startswith("$") and sep and key.strip().casefold() not in skip else value)
        if new == value:
            parts.append(current[offset:offset + len(encoded)])
        else:
            prefix = len((key + sep).encode("utf-16-le"))
            suffix = len(content.encode("utf-16-le"))
            parts.extend((current[offset:offset + prefix], new.encode("utf-16-le"),
                          current[offset + suffix:offset + len(encoded)]))
            changed[key.strip().casefold()] = new
        offset += len(encoded)
    return b"".join(parts), changed


def _owner_term_fills(sc, prepared):
    """Vanilla and mod CHT tables that the gap fill never touches: where the lowest provider holds
    the English of the same ID/key and an owner rule triggers on it, write the winning table again
    with the owner terms. Builds on the fill's own output of the same file when there is one."""
    if not owner_terms.load_rules():
        return
    localized = {Path(p["name"]).stem.casefold() for p in sc.parsed if p["record"]["localized"]}
    index = {item[0]: n for n, item in enumerate(prepared)}
    sc.owner_term_skips = skips = []
    for rel in sorted(sc.winners):
        match = _TRANSLATION_FILE.match(rel)
        strings = rel.startswith("strings/") and "_english." in rel
        if not (strings or (match and match.group(2) == "english")):
            continue
        chain = [item for item in sc.providers.get(rel, ()) if item[0] != FILL_MOD]
        if len(chain) < 2:
            continue
        if strings and rel[len("strings/"):].rsplit("_english.", 1)[0] not in localized:
            continue
        # The winner is the last non-generated provider; the lowest one is the English baseline.
        winner_owner, winner_source = chain[-1]
        if winner_owner == "(overwrite)":
            continue
        slot = index.get(rel)
        try:
            base = chain[0][1].read_bytes()
            raw = winner_source.read_bytes()
            current = prepared[slot][2] if slot is not None else raw
            # No ID is skipped, not even one the gap fill wrote: its key is the winner's own text,
            # which can be Simplified Chinese (驱逐魔族 -> 驅逐魔族) that no owner trigger sees.
            # The rewrite is idempotent where the owner form is already there.
            if strings:
                data, changed = owner_term_strings(base, current, rel.rsplit(".", 1)[-1])
            else:
                data, changed = owner_term_txt(base, current)
        except (OSError, ValueError, struct.error, UnicodeError, zlib.error) as exc:
            # A corrupt archive member or an unparsable/non-UTF-8 table is never rewritten and
            # never aborts the fill.
            skips.append({"resource": rel, "provider": winner_owner,
                          "reason": f"{type(exc).__name__}: {exc}"[:160]})
            continue
        if not changed:
            continue
        if slot is not None:
            old_rel, info, _old_data, old_changed, source_data = prepared[slot]
            info = {**info, "strings": info["strings"] + len(set(changed) - set(old_changed)),
                    "sha256": hashlib.sha256(data).hexdigest()}
            prepared[slot] = (old_rel, info, data, {**old_changed, **changed}, source_data)
            continue
        if strings:
            relative, surface = "Strings/" + winner_source.name, "localized_strings"
        else:
            relative = ("Interface/" + ("Translations/" if rel.startswith("interface/translations/")
                                        else "") + winner_source.name)
            surface = "translation_txt"
        info = {"relative": relative, "source": str(winner_source), "source_mod": winner_owner,
                "surface": surface, "strings": len(changed), "owner_terms": True,
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "sha256": hashlib.sha256(data).hexdigest()}
        prepared.append((rel, info, data, changed, raw))


def _validated_resource_targets(rel, info, data, changed, dictionary,
                                source_data=None):
    """Validate resource replacements against their unchanged source and exact conversion."""
    surface = info.get("surface")
    if surface not in ("translation_txt", "localized_strings", "mcm_config"):
        return {}
    if source_data is None:
        source_data = Path(info["source"]).read_bytes()
    if hashlib.sha256(source_data).hexdigest() != info["source_sha256"]:
        raise ValueError(f"fill source changed during generation: {info['source']}")
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise ValueError(f"fill output digest mismatch: {info['relative']}")
    result = {}
    if surface == "translation_txt":
        source_values = _parse_translation_txt_data(source_data)
        output_values = _parse_translation_txt_data(data)
        for key, target in changed.items():
            source = source_values.get(key)
            if (output_values.get(key) == target and
                    (_verified_target_pair(source, target, dictionary) or
                     _verified_owner_pair(source, target, dictionary))):
                result[(rel, key)] = (source, target)
    elif surface == "localized_strings":
        kind = rel.rsplit(".", 1)[-1]
        source_values = parse_strings(source_data, kind)
        output_values = parse_strings(data, kind)
        for string_id, target in changed.items():
            source_raw = source_values.get(string_id)
            output_raw = output_values.get(string_id)
            if source_raw is None or output_raw is None:
                continue
            source, output = decode_text(source_raw), decode_text(output_raw)
            if (output == target and
                    (_verified_target_pair(source, target, dictionary) or
                     _verified_owner_pair(source, target, dictionary))):
                result[(rel, string_id)] = (source, target)
    else:
        source_doc = json.loads(source_data.decode("utf-8-sig"))
        output_doc = json.loads(data.decode("utf-8-sig"))
        source_values = list(mcm_display_strings(source_doc))
        output_values = list(mcm_display_strings(output_doc))
        if len(source_values) != len(output_values):
            return result
        for ordinal, (source, target) in enumerate(zip(source_values, output_values)):
            if (target != source and changed.get(source) == target and
                    (_verified_target_pair(source, target, dictionary) or
                     _verified_owner_pair(source, target, dictionary))):
                result[(rel, ordinal)] = (source, target)
    return result


def _plugin_field_text(sc, plugin, identity, *, original=False):
    """Read one field from a parsed plugin, resolving IDs from the right resource view."""
    for origin, object_id, rtype, sub, n, value in plugin["record"]["texts"]:
        if (origin, object_id, sub, n) != identity:
            continue
        if isinstance(value, int):
            kind = strings_kind(rtype, sub)
            owner = None
            if original:
                rel = (f"strings/{Path(plugin['name']).stem}_english."
                       f"{kind}".casefold())
                owner = next((name for name, _path in
                              reversed(sc.providers.get(rel, ()))
                              if name != FILL_MOD), None)
                if owner is None:
                    return None
            raw, _source = sc.strings.lookup(
                plugin["name"], value, kind, owner)
            if raw is None:
                return None
        else:
            raw = value
        return decode_text(raw)
    return None


def _validated_installed_fill_targets(sc, dictionary):
    """Recover prior-fill targets only when source and exact conversion still match."""
    targets = {"plugin_text": {}, "localized_strings": {},
               "translation_txt": {}, "mcm_config": {}}
    for fill in sc.parsed:
        if not _is_generated_fill(fill):
            continue
        for origin, object_id, _rtype, sub, n, _value in fill["record"]["texts"]:
            identity = (origin, object_id, sub, n)
            source_position = sc.fill_source_positions.get((origin, object_id))
            if source_position is None:
                continue
            source = _plugin_field_text(
                sc, sc.parsed[source_position], identity, original=True)
            target = _plugin_field_text(sc, fill, identity)
            if (source is not None and target is not None and
                    _verified_target_pair(source, target, dictionary)):
                targets["plugin_text"][identity] = (source, target)

    for rel, (owner, output_path) in sc.winners.items():
        if owner != FILL_MOD:
            continue
        source = next(((name, path) for name, path in
                       reversed(sc.providers.get(rel, ()))
                       if name != FILL_MOD), None)
        if source is None:
            continue
        try:
            source_data, output_data = source[1].read_bytes(), output_path.read_bytes()
            if _TRANSLATION_FILE.match(rel) and rel.endswith("_english.txt"):
                source_values = _parse_translation_txt_data(source_data)
                output_values = _parse_translation_txt_data(output_data)
                for key, source_text in source_values.items():
                    target = output_values.get(key)
                    if (target is not None and target != source_text and
                            _verified_target_pair(source_text, target, dictionary)):
                        targets["translation_txt"][(rel, key)] = (
                            source_text, target)
            elif rel.startswith("strings/") and "_english." in rel:
                kind = rel.rsplit(".", 1)[-1]
                source_values = parse_strings(source_data, kind)
                output_values = parse_strings(output_data, kind)
                for string_id, source_raw in source_values.items():
                    output_raw = output_values.get(string_id)
                    if output_raw is None:
                        continue
                    source_text = decode_text(source_raw)
                    target = decode_text(output_raw)
                    if (target != source_text and
                            _verified_target_pair(source_text, target, dictionary)):
                        targets["localized_strings"][(rel, string_id)] = (
                            source_text, target)
            elif re.fullmatch(r"mcm/config/[^/]+/config\.json", rel):
                source_values = list(mcm_display_strings(
                    json.loads(source_data.decode("utf-8-sig"))))
                output_values = list(mcm_display_strings(
                    json.loads(output_data.decode("utf-8-sig"))))
                if len(source_values) == len(output_values):
                    for ordinal, (source_text, target) in enumerate(
                            zip(source_values, output_values)):
                        if (target != source_text and
                                _verified_target_pair(source_text, target, dictionary)):
                            targets["mcm_config"][(rel, ordinal)] = (
                                source_text, target)
        except (OSError, UnicodeError, ValueError, struct.error, zlib.error):
            # Unreadable prior output is never evidence of a valid replacement.
            continue
    return targets


SOURCE_RECEIPT_NAME = "cht-fill-source-receipt.json"
SOURCE_RECEIPT_SCHEMA = "modops.cht-fill-source-receipt.v1"


def reuse_problem(en, cht):
    """Why a translation may not be reused for `en`, or None. Kana is never accepted: Japanese text
    is not Chinese and must not be converted by s2twp into a kana-bearing 'CHT'."""
    if not isinstance(en, str) or not isinstance(cht, str) or not cht:
        return "not text"
    if _KANA.search(en) or _KANA.search(cht):
        return "kana (Japanese) text"
    if en == cht:
        return "target equals source"
    if classify_source(en) not in ("EN", "CHS"):
        return "source is not English or Simplified Chinese"
    if (en != en.strip() or cht != cht.strip()) and (
            en[:len(en) - len(en.lstrip())] != cht[:len(cht) - len(cht.lstrip())] or
            en[len(en.rstrip()):] != cht[len(cht.rstrip()):]):
        return "edge whitespace differs"
    return batch_problems(en, cht) or (
        "placeholders differ" if _placeholders(en) != _placeholders(cht) else None)


_T6A = {}


def _t6a_problem(ctx, gap, cht):
    """The T6a import check (modops_closure.Rules.problem) for a reused translation, or None.

    Fails closed: when the validator cannot be built, nothing is reused."""
    try:
        official = getattr(ctx, "official_cache", None) or (
            Path(ctx.profile_dir) / "modops-cht-official.json")
        official = Path(official)
        official = official if official.is_file() else None
        stamp = (str(official), official.stat().st_mtime_ns if official else None)
        if _T6A.get("official") != stamp or "rules" not in _T6A:
            import modops_closure
            _T6A["rules"] = modops_closure.Rules(official_cache=official)
            _T6A["official"] = stamp
        row = {"en": gap["text"], "class": gap.get("class", "EN"), "record": gap.get("record", ""),
               "field": gap.get("subrecord", ""), "plugin": gap.get("plugin", "")}
        return _T6A["rules"].problem(row, cht)
    except Exception as exc:  # noqa: BLE001 - an unavailable validator must reject, not crash
        return "validator unavailable: " + type(exc).__name__


def _read_source_receipts(sc):
    """Fill fields whose source English was recorded when the fill was built.

    Returns ({(source plugin, origin, object id, sub, n): (English, CHT)}, stats). Only a receipt
    sitting next to an installed generated fill counts, only when that fill file still has the
    recorded digest, still carries the recorded text at that field, and the pair passes
    `reuse_problem`. A fill built before receipts existed has none and gives no authority.
    """
    hits, stats = {}, {"used": 0, "by_plugin": defaultdict(int),
                       "rejected": defaultdict(int), "receipts": 0}
    seen = {}
    for fill in getattr(sc, "parsed", ()):
        if not _is_generated_fill(fill):
            continue
        folder = Path(fill["path"]).parent
        if folder not in seen:
            seen[folder] = None
            try:
                data = json.loads((folder / SOURCE_RECEIPT_NAME).read_text(encoding="utf-8"))
                if data.get("schema") == SOURCE_RECEIPT_SCHEMA and isinstance(data.get("fills"), dict):
                    seen[folder] = data["fills"]
                    stats["receipts"] += 1
            except (OSError, ValueError):
                pass
        entry = (seen[folder] or {}).get(fill["name"])
        if not isinstance(entry, dict):
            continue
        try:
            digest = hashlib.sha256(Path(fill["path"]).read_bytes()).hexdigest()
        except OSError:
            continue
        if digest != entry.get("sha256"):
            stats["rejected"]["fill changed since the receipt"] += 1
            continue
        current = {}
        for origin, object_id, _rtype, sub, n, value in fill["record"]["texts"]:
            if not isinstance(value, int):
                current[(origin, object_id, sub, n)] = decode_text(value)
        for row in entry.get("entries", ()):
            try:
                plugin, origin, object_id, sub, n, en, cht = row
                key = (origin, int(object_id), sub, int(n))
            except (TypeError, ValueError):
                stats["rejected"]["malformed row"] += 1
                continue
            if current.get(key) != cht:
                stats["rejected"]["fill text differs from the receipt"] += 1
                continue
            problem = reuse_problem(en, cht)
            if problem:
                stats["rejected"][problem] += 1
                continue
            hits[(plugin.casefold(), *key)] = (en, cht)
    return hits, stats


JAPANESE_SOURCE_SCHEMA = "modops.cht-japanese-source.v1"
JAPANESE_SOURCE_PATH = Path(__file__).resolve().parent.parent / "config" / "cht-japanese-source.json"
_JA_FORMID = re.compile(r"^([^:]+):([0-9A-Fa-f]{1,8})$")


def japanese_problem(ja, cht):
    """Why `cht` may not stand for the Japanese text `ja`, or None. The target must be Traditional
    Chinese without kana, keep placeholders, tags, numbers and edge whitespace, and differ from `ja`."""
    if not isinstance(ja, str) or not isinstance(cht, str) or not cht.strip():
        return "not text"
    if _KANA.search(cht):
        return "target still has kana"
    if ja == cht:
        return "target equals source"
    if classify(cht) != "CHT":
        return "target is not Traditional Chinese"
    if (ja[:len(ja) - len(ja.lstrip())] != cht[:len(cht) - len(cht.lstrip())] or
            ja[len(ja.rstrip()):] != cht[len(cht.rstrip()):]):
        return "edge whitespace differs"
    if _placeholders(ja) != _placeholders(cht):
        return "placeholders differ"
    if protected_tokens(ja) != protected_tokens(cht):
        return "tags, placeholders, numbers or line breaks differ"
    return None


def read_japanese_source(path=None):
    """Positional Japanese-source translations: {(origin, object id, sub, n): {ja: cht}}.

    The file is config/cht-japanese-source.json: {"schema": ..., "entries": [{"plugin", "formid"
    ("origin:HEX"), "subrecord", "n", "ja", "cht"}]}. A translation applies only to the exact
    Japanese text at the exact record field; it is never matched by text alone. `plugin` records
    where the text was read; a generated copy of the record (PGPatcher output) shares the field.
    Returns (hits, rejected).
    """
    path = Path(path) if path else JAPANESE_SOURCE_PATH
    hits, rejected = {}, defaultdict(int)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return hits, dict(rejected)
    if not isinstance(data, dict) or data.get("schema") != JAPANESE_SOURCE_SCHEMA:
        return hits, {"schema": 1}
    for row in data.get("entries", ()):
        try:
            match = _JA_FORMID.match(row["formid"])
            key = (match.group(1).casefold(), int(match.group(2), 16),
                   row["subrecord"], int(row.get("n", 0)))
            row["plugin"].casefold()
            ja, cht = row["ja"], row["cht"]
        except (KeyError, AttributeError, TypeError, ValueError):
            rejected["malformed row"] += 1
            continue
        problem = japanese_problem(ja, cht)
        if problem:
            rejected[problem] += 1
        elif not is_japanese_source(ja, japanese_plugin=True):
            rejected["source is not Japanese"] += 1
        else:
            hits.setdefault(key, {})[ja] = cht
    return hits, dict(rejected)


def build_cht_fill(ctx, dictionary, out_path, scan=None, japanese_source=None):
    """Write ESL-flagged plugin(s) that fill untranslated plugin text from `dictionary`.

    A record is overridden only when its winning text is EN/CHS and its exact text has an entry in
    `dictionary` ({EN: CHT}); the record bytes are copied (decompressed if needed, written
    uncompressed) and only the text subrecords of the scanner (FULL DESC NNAM CNAM RNAM ITXT SHRT,
    plus NAM1/DNAM/TNAM where those carry text) are replaced. Localized tables and Interface English
    text are filled as loose resources instead of plugin overrides. CELL/WRLD child groups retain
    their original hierarchy, labels and header metadata; required parent records are copied once.

    A fill plugin's FormIDs are only valid against the master chain of the plugin they copy, so there
    is one fill plugin per source plugin: `out_path` itself when exactly one source plugin has fills,
    otherwise "<out stem> - <source stem><suffix>" next to it. Every fill must load last (after the
    plugin it copies and anything that overrides it). Output preserves source group/record order;
    unselected children and siblings are not copied.
    When a required parent loses, copy the winner's parent (not the source's
    obsolete version), remap its known FormIDs and append only proven masters.
    Unknown parent layouts and unsafe master dependencies skip that child with
    provenance. Unencodable source master names skip only that source plugin.
    Malformed record bodies fail closed before publication and include plugin/FormID/file offset.

    Returns plugin-only `files` plus separate `resource_files`, per-surface counts, total strings,
    records, skipped/rejected entries and filled scan-gap indexes. Copy the entire output mod folder,
    not just its ESPs; its loose English resources must win over earlier providers.
    """
    sc = scan or scan_profile(ctx)
    usable, rejected = _usable_fill_dictionary(sc, dictionary)
    ja_hits, ja_rejected = read_japanese_source(japanese_source)
    # Translations that came from an old translated copy (not from the dictionary) are kept
    # only through the fill's own source receipt: same plugin, record and field, same English.
    receipt_hits, receipt_stats = _read_source_receipts(sc)
    out_path = Path(out_path)
    by_plugin = defaultdict(list)
    skipped = {"localized": defaultdict(int), "unsupported_record": defaultdict(int),
               "no_dictionary_entry": 0, "records": [], "conflict_patch_wins": 0}
    # A previously installed fill overrides entire records. Some of its
    # already-translated fields are absent from sc.gaps, but must be rebuilt
    # from the non-generated source on every new go. Never copy a fill plugin
    # as the master of its successor.
    source_overrides = {
        (g["origin"], g["object_id"], g["subrecord"], g["n"]): g
        for g in getattr(sc, "refill_gaps", ())}
    candidates = {}
    for index, gap in enumerate(sc.gaps):
        if gap["surface"] != "plugin_text":
            continue
        key = (gap["origin"], gap["object_id"], gap["subrecord"], gap["n"])
        original = source_overrides.get(key)
        # The current runtime gap index counts as filled only if its text
        # still matches the physical source that we will actually copy.
        if original is not None:
            candidates[key] = (index if original["text"] == gap["text"]
                               else None, original)
        else:
            candidates[key] = (index, gap)
    for key, gap in source_overrides.items():
        candidates.setdefault(key, (None, gap))
    positional = harvest_positional(sc)
    # Japanese-source text (class JA) has no English key: it is translated only from the positional
    # Japanese-source file, never by dictionary, s2twp or harvest.
    for gap in getattr(sc, "japanese_gaps", ()):
        if gap["surface"] == "plugin_text":
            candidates.setdefault((gap["origin"], gap["object_id"], gap["subrecord"], gap["n"]),
                                  (None, gap))
    ja_skips, ja_emitted = [], []

    def ja_skip(gap, reason):
        ja_skips.append({k: gap.get(k) for k in (
            "mod", "plugin", "formid", "record", "subrecord", "n", "text")} | {"reason": reason})

    # Refill inputs (no runtime gap index) never drop silently: each one is
    # emitted or lands in skipped["refill"] with the reason it was not.
    refill_skips, refill_emitted = [], []

    def refill_skip(gap, reason):
        refill_skips.append({k: gap.get(k) for k in (
            "mod", "plugin", "formid", "record", "subrecord", "n", "text")} | {"reason": reason})

    # Generator outputs (NPC Appearances Merged.esp, DynDOLOD.esp, ...) provided by a mod that is
    # not their generator are stale copies: never fill them.
    from modops_conflicts import generator_owners, is_foreign_generator_output
    mo2 = getattr(ctx, "mo2", None)
    owners = (generator_owners(Path(mo2) / "mods", generated=_catalogue_generated(ctx))
              if mo2 is not None else {})
    foreign = {i for i, p in enumerate(sc.parsed)
               if p["mod"] != GAME_LABEL and is_foreign_generator_output(p["name"], p["mod"], owners)}
    if foreign:
        for v in candidates.values():
            if v[0] is None and v[1].get("parsed") in foreign:
                refill_skip(v[1], "generator_output_not_owned")
        candidates = {k: v for k, v in candidates.items()
                      if v[1].get("parsed") not in foreign}
    # The conflict patch wins these records (T12b-5): no other plugin's fill copies them, and the
    # patch's own fill (below, always the last fill) carries their Chinese text. A patch field with
    # no dictionary entry takes the translated copy of the plugin it was copied from.
    patch_skip = getattr(sc, "patch_skip", None) or set()
    patch_positions = {i for i, p in enumerate(sc.parsed) if _is_conflict_patch(p)}
    patch_base = {}
    if patch_positions:
        for i, p in enumerate(sc.parsed):
            if i not in patch_positions and not _is_generated_fill(p):
                for key in p["record"]["records"]:
                    patch_base[key] = p["name"]
        patch_gaps = {(g["origin"], g["object_id"], g["subrecord"], g["n"]): (i, g)
                      for i, g in enumerate(sc.gaps)
                      if g["surface"] == "plugin_text" and g.get("parsed") in patch_positions}
        kept = {}
        for ck, cv in candidates.items():
            gap = cv[1]
            if (gap["origin"], gap["object_id"]) in patch_skip and gap.get("parsed") not in patch_positions:
                skipped["conflict_patch_wins"] += 1
                if cv[0] is None:
                    refill_skip(gap, "conflict patch wins the record")
                if ck in patch_gaps:  # the patch's own field replaces the dropped copy
                    kept[ck] = patch_gaps[ck]
            else:
                kept[ck] = cv
        candidates = kept
    for index, gap in candidates.values():
        if gap.get("class") == "JA":
            hit = ja_hits.get((str(gap["origin"]).casefold(), gap["object_id"],
                               gap["subrecord"], gap["n"]))
            if gap.get("string_id") is not None:
                ja_skip(gap, "japanese source in a localized STRINGS table is not filled")
            elif hit is None:
                ja_skip(gap, "no japanese-source translation at this field")
            elif gap["text"] not in hit:
                ja_skip(gap, "japanese source text changed")
            else:
                by_plugin[gap["parsed"]].append(
                    (None, {**gap, "positional": True, "japanese_source": True}, hit[gap["text"]]))
                ja_emitted.append(gap)
            continue
        cht = usable.get(gap["text"])
        if cht is None:
            hit = positional.get((gap["plugin"].casefold(), gap["record"], gap["origin"], gap["object_id"],
                                  gap["subrecord"], gap["n"]))
            if hit is None and gap.get("parsed") in patch_positions:
                holder = patch_base.get((gap["origin"], gap["object_id"]))
                if holder:
                    hit = positional.get((holder.casefold(), gap["record"], gap["origin"],
                                          gap["object_id"], gap["subrecord"], gap["n"]))
            if hit is None and gap.get("string_id") is None:
                kept = receipt_hits.get((gap["plugin"].casefold(), gap["origin"], gap["object_id"],
                                         gap["subrecord"], gap["n"]))
                if kept is not None and kept[0] == gap["text"]:
                    hit = kept
                    receipt_stats["used"] += 1
                    receipt_stats["by_plugin"][gap["plugin"]] += 1
                elif kept is not None:
                    receipt_stats["rejected"]["source English changed"] += 1
            if hit and hit[0] == gap["text"] and gap.get("string_id") is None:
                # Owner terms first, then the T6a import checks: a positional or receipt
                # hit is old text and never skips either layer.
                reused = owner_terms.apply(hit[0], hit[1])
                problem = reuse_problem(hit[0], reused) or _t6a_problem(ctx, gap, reused)
                hit = (hit[0], reused)
                if problem:
                    receipt_stats["rejected"][problem] += 1
                    if index is not None:
                        skipped["no_dictionary_entry"] += 1
                    else:
                        refill_skip(gap, "refill: positional translation rejected: " + problem)
                    continue
                # An old translated copy of this very field; the pair is its own authority.
                by_plugin[gap["parsed"]].append((index, {**gap, "positional": True}, hit[1]))
                if index is None:
                    refill_emitted.append(gap)
                continue
            if index is not None:
                skipped["no_dictionary_entry"] += 1
            else:
                refill_skip(gap, "refill: no dictionary, harvested, positional or receipt "
                                 "translation for the winner's text")
        elif (sc.parsed[gap["parsed"]]["record"]["localized"] and
              gap.get("string_id") is not None):
            # Only a real localized string ID belongs to the loose STRINGS
            # resource path. A localized plugin can also contain inline
            # MGEF.DNAM / ACTI.RNAM / FLOR.RNAM that needs a record override.
            continue
        else:
            by_plugin[gap["parsed"]].append((index, gap, cht))
            if index is None:
                refill_emitted.append(gap)
    # For nested CELL/WRLD/DIAL records, the verified original source must
    # win the parent check rather than the generated fill being replaced.
    winners = getattr(sc, "fill_record_winners", sc.record_winners)
    order = [p["name"] for p in sc.parsed if not _is_generated_fill(p)]
    winning_cache = {}
    def one(position, items, force=()):
        result = _fill_one(
            sc.parsed[position], items, winners, load_order=order,
            winning_cache=winning_cache, localized_lookup=sc.strings.lookup,
            dictionary=usable, force=force)
        result["items"] = items
        return (sc.parsed[position], result)
    built = [one(position, items) for position, items in sorted(by_plugin.items())
             if position not in patch_positions]
    # The patch's fill comes last. A record the patch wins may still be copied as the parent of a
    # child another plugin's fill carries (a worldspace or cell of a map marker); the patch fill
    # then holds that record too, so the final winner stays the patch or its fill.
    reasserted = set()
    for _plugin, result in built:
        reasserted |= result["parent_keys"]
    reasserted &= patch_skip
    for position in sorted(patch_positions):
        force = {key for key in reasserted if key in sc.parsed[position]["record"]["records"]}
        if by_plugin.get(position) or force:
            built.append(one(position, by_plugin.get(position, []), force))
            missing = force - built[-1][1]["keys"]
            if missing:
                raise ValueError("conflict patch fill could not re-assert " + ", ".join(
                    f"{o}:{i:06X}" for o, i in sorted(missing)))
    held = set().union(*(sc.parsed[p]["record"]["records"] for p in patch_positions)) if patch_positions else set()
    if reasserted - held:
        raise ValueError("conflict patch fill could not re-assert " + ", ".join(
            f"{o}:{i:06X}" for o, i in sorted(reasserted - held)))
    record_refusals = defaultdict(list)
    for p, result in built:
        skipped["records"].extend(result["skipped"])
        for entry in result["skipped"]:
            formid = entry.get("formid")
            if formid:
                record_refusals[(p["name"].casefold(), formid)].append(entry["reason"])
            elif entry.get("plugin"):
                record_refusals[(p["name"].casefold(), None)].append(entry["reason"])
    # A fill must only master plugins that load in this profile. One fill with an absent or
    # inactive master would make publication refuse the whole overlay, leaving the previous
    # fill to be deactivated by the master repair on every following go. Skip just that fill;
    # the conflict patch's fill re-asserts records for the others and is never dropped alone.
    from modops import BASE_MASTERS
    loaded = {p["name"].casefold() for p in sc.parsed if not _is_generated_fill(p)}
    loaded |= {m.casefold() for m in BASE_MASTERS}
    kept_built = []
    for p, b in built:
        absent = [m for m in b.get("masters", ()) if m.casefold() not in loaded]
        # Only fills that carry records are skipped: a records-free fill (header only) is kept
        # because test_smoke_cht_fill_winning_parent expects the winning-parent fill to stay.
        if absent and b["records"] and not _is_conflict_patch(p):
            reason = "fill master inactive or absent: " + ", ".join(absent)
            skipped["records"].append({"plugin": p["name"], "mod": p["mod"], "reason": reason})
            record_refusals[(p["name"].casefold(), None)].append(reason)
            continue
        kept_built.append((p, b))
    built = kept_built
    emitted_keys = {(p["path"], key) for p, b in built for key in b["keys"]}
    for gap in refill_emitted:
        if (sc.parsed[gap["parsed"]]["path"], (gap["origin"], gap["object_id"])) in emitted_keys:
            continue
        parsed = sc.parsed[gap["parsed"]]
        refusals = (record_refusals.get((parsed["name"].casefold(), gap["formid"]), ()) or
                    record_refusals.get((parsed["name"].casefold(), None), ()))
        refill_skip(gap, "; ".join(dict.fromkeys(refusals)) if refusals else
                    "refill record not emitted despite a translation")
    for gap in ja_emitted:
        if (sc.parsed[gap["parsed"]]["path"], (gap["origin"], gap["object_id"])) in emitted_keys:
            continue
        parsed = sc.parsed[gap["parsed"]]
        refusals = (record_refusals.get((parsed["name"].casefold(), gap["formid"]), ()) or
                    record_refusals.get((parsed["name"].casefold(), None), ()))
        ja_skip(gap, "; ".join(dict.fromkeys(refusals)) if refusals else
                "japanese-source record not emitted despite a translation")
    built = [(p, b) for p, b in built if b["records"]]
    resources = _resource_fills(sc, usable)
    files, filled = [], set()
    validated_targets = {
        "plugin_text": {}, "localized_strings": {},
        "translation_txt": {}, "mcm_config": {}}
    if built:
        out_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_fills = {}
    for plugin, b in built:
        target = out_path if len(built) == 1 else out_path.with_name(
            f"{out_path.stem} - {Path(plugin['name']).stem}{out_path.suffix}")
        target.write_bytes(b["data"])
        # Source receipt: the English each non-dictionary (positional) translation was made from.
        rows = [[plugin["name"], gap["origin"], gap["object_id"], gap["subrecord"], gap["n"],
                 gap["text"], cht]
                for _index, gap, cht in b.get("items", ())
                if gap.get("positional") and not gap.get("japanese_source")
                and (gap["origin"], gap["object_id"]) in b["keys"]]
        receipt_fills[target.name] = {
            "sha256": hashlib.sha256(b["data"]).hexdigest(), "entries": rows}
        actual = {}
        for origin, object_id, _rtype, sub, n, value in read_plugin_text(target)["texts"]:
            if isinstance(value, int):
                continue
            actual[(origin, object_id, sub, n)] = decode_text(value)
        for identity, pair in b["validated_targets"].items():
            if actual.get(identity) != pair[1]:
                raise ValueError(
                    f"fill replacement did not round-trip: {plugin['name']} "
                    f"{identity[0]}:{identity[1]:06X} {identity[2]}.{identity[3]}")
            validated_targets["plugin_text"][identity] = pair
        filled |= b["filled"]
        files.append({"path": str(target), "source": plugin["name"], "source_mod": plugin["mod"],
                      "records": b["records"], "strings": b["strings"], "masters": b["masters"]})
    if receipt_fills:
        receipt_path = out_path.parent / SOURCE_RECEIPT_NAME
        receipt_path.write_text(json.dumps(
            {"schema": SOURCE_RECEIPT_SCHEMA, "fills": receipt_fills},
            ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    resource_files, changes = [], {}
    for resource in resources:
        if len(resource) == 5:
            rel, info, data, changed, source_data = resource
        else:
            rel, info, data, changed = resource
            source_data = None
        field = {"localized_strings": "localized_strings",
                 "translation_txt": "translation_txt",
                 "mcm_config": "mcm_config"}.get(info["surface"])
        if field:
            validated_targets[field].update(_validated_resource_targets(
                rel, info, data, changed, usable, source_data))
        target = out_path.parent / info["relative"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        resource_files.append({**info, "path": str(target)})
        changes[rel] = changed
    for index, gap in enumerate(sc.gaps):
        if gap["surface"] == "translation_txt":
            rel, key = gap["plugin"], gap["formid"]
        elif gap["surface"] == "mcm_config":
            rel, key = gap["plugin"], gap["text"]
        else:
            rel, key = gap.get("strings_path"), gap.get("string_id")
        if key in changes.get(rel, {}) and (
                usable.get(gap["text"]) == changes[rel][key] or
                (gap["text"] in usable and
                 _owner_fold(usable[gap["text"]]) == _owner_fold(changes[rel][key]))):
            filled.add(index)
    counts = {"plugin_text": sum(f["strings"] for f in files),
              "translation_txt": 0, "localized_strings": 0}
    for resource in resource_files:
        counts[resource["surface"]] = (
            counts.get(resource["surface"], 0) + resource["strings"])
    # Account for every remaining runtime gap. In particular, a usable
    # dictionary key must never disappear between candidate selection,
    # localized-table preparation, record emission and final scan projection.
    rejected_by_text = {row["en"]: row["reason"] for row in rejected}
    skipped_gaps, reasons, by_mod = [], defaultdict(int), defaultdict(lambda: defaultdict(int))
    for index, gap in enumerate(sc.gaps):
        if index in filled:
            continue
        text = gap["text"]
        if gap["surface"] == "plugin_text" and gap.get("parsed") in foreign:
            reason = "generator_output_not_owned"
        elif text in usable:
            if gap["surface"] != "plugin_text":
                reason = "resource not emitted or source text mismatch"
            elif gap.get("string_id") is not None:
                reason = "localized STRINGS resource not emitted or ID missing"
            else:
                parsed = sc.parsed[gap["parsed"]]
                refusals = record_refusals.get(
                    (parsed["name"].casefold(), gap["formid"]), ())
                refusals = refusals or record_refusals.get(
                    (parsed["name"].casefold(), None), ())
                reason = "; ".join(dict.fromkeys(refusals)) if refusals else (
                    "plugin record not emitted despite usable dictionary")
        elif text in rejected_by_text:
            reason = "dictionary rejected: " + rejected_by_text[text]
        else:
            reason = "no_dictionary_entry"
        item = {k: gap.get(k) for k in (
            "mod", "plugin", "formid", "record", "subrecord", "n",
            "surface", "text", "string_id", "strings_path")}
        item["reason"] = reason
        skipped_gaps.append(item)
        reasons[reason] += 1
        by_mod[gap["mod"]][reason] += 1
    skipped["gaps"] = skipped_gaps
    skipped["refill"] = refill_skips
    for item in refill_skips:
        reasons[item["reason"]] += 1
    skipped["receipt_reuse"] = {
        "receipts": receipt_stats["receipts"], "used": receipt_stats["used"],
        "by_plugin": dict(sorted(receipt_stats["by_plugin"].items())),
        "rejected": dict(sorted(receipt_stats["rejected"].items()))}
    skipped["japanese_source"] = {
        "gaps": ja_skips, "emitted": len(ja_emitted) - sum(
            1 for item in ja_skips if item["reason"].startswith("japanese-source record not emitted")),
        "rejected_entries": ja_rejected}
    for item in ja_skips:
        reasons[item["reason"]] += 1
    skipped["by_reason"] = dict(sorted(reasons.items()))
    skipped["by_mod"] = {name: dict(sorted(counts.items()))
                         for name, counts in sorted(by_mod.items())}
    skipped["owner_terms"] = list(getattr(sc, "owner_term_skips", ()))
    skipped["localized"] = dict(skipped["localized"])
    skipped["unsupported_record"] = dict(skipped["unsupported_record"])
    return {"files": files, "resource_files": resource_files, "surface_strings": counts,
            "strings": sum(counts.values()), "records": sum(f["records"] for f in files),
            "skipped": skipped, "rejected_entries": rejected, "filled": filled,
            "validated_targets": validated_targets, "scan": sc}


# ---------------------------------------------------------------- translator batches

_PROTECTED = re.compile(r"<[^>]*>|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}|[0-9]+(?:\.[0-9]+)?")
_WORD = re.compile(r"[A-Za-z0-9']+")
_MAX_TERM_WORDS = 8

# Closed list of unambiguous English *function* words; only individual words
# are suppressed. A multi-word term such as "Font Size" is never filtered
# just because it contains one of these words. No fuzzy stemming or model
# judgement: the rule is deterministic and version-independent.
_GLOSSARY_STOPWORDS = frozenset("""
    a an the i me my mine myself we us our ours ourselves you your yours
    yourself yourselves he him his himself she her hers herself it its itself
    they them their theirs themselves this these that those who whom whose
    whoever what which whatever whichever someone anyone everyone nobody
    somebody anybody everybody something anything everything nothing
    each every either neither both all any some none few many much more most
    another other others such several enough less little
    of in on at to for from with by as into onto upon out off up down
    over under above below across through between among around about
    along against beside besides behind beyond before after during since
    until till within without toward towards throughout underneath
    and or but nor yet if than then because although though unless while
    whereas whether so lest
    am is are was were be been being do does did doing done have has had
    having can could may might must shall should will would
    not no yes oh ah uh um hmm hey hi okay ok oops alas aye
""".split())


def is_glossary_stopword(term):
    """True only for a standalone function word (trailing punctuation ignored).

    The original glossary may contain "Me." or "Your:"; neither may force a
    literal translation in a long sentence. Proper/multiword names remain.
    """
    if not isinstance(term, str):
        return False
    word = term.strip().rstrip(".,!?;:…'\"’”)]}")
    return word.casefold() in _GLOSSARY_STOPWORDS


def protected_tokens(text):
    """Tokens a translation must keep: tags, printf/$KEY/{n} placeholders and numbers (sorted), plus
    the line-break count."""
    return sorted(_PROTECTED.findall(text)), text.count("\n")


def source_class(text):
    """`classify_source`, except that text with kana is "JA": it is Japanese, never CHT or CHS."""
    return "JA" if isinstance(text, str) and _KANA.search(text) else classify_source(text)


def batch_problems(source, translation, *, english_words=()):
    """Why `translation` may not stand for `source` in the dictionary, or None when it may."""
    if isinstance(translation, str) and _KANA.search(translation):
        return "value contains kana (Japanese text is not Chinese)"
    if (classify(translation) != "CHT" and
            not (source == translation and
                 protected_only_source(source, english_words=english_words))):
        return "value is not Traditional Chinese"
    if protected_tokens(source) != protected_tokens(translation):
        return "tags, placeholders, numbers or line breaks differ"
    return None


# Do not treat token spellings in URLs, image refs, paths or markup as prose.
# Preserve spacing/newlines while masking so mid-sentence context remains exact.
_CORPUS_NONPROSE = re.compile(
    r"""(?ix)
    <[^>]*>
    | https?://[^\s<>"']+
    | \bwww\.[^\s<>"']+
    | \b(?:img|image|icon|path|file):[^\s<>"']+
    | (?<!\w)[A-Za-z]:[\\/][^\s<>"']+
    | (?<!\w)[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+(?:[/\\][^\s<>"']*)?
    | (?<!\w)[A-Za-z0-9_-]+(?:[/\\][A-Za-z0-9_.-]+)+
    """)


def corpus_case_counts(texts, counts=None):
    """Count lowercase and *mid-sentence* capitalised official English tokens.

    Each key maps to [lowercase_count, mid_sentence_capital_count]. A single
    typo or a font/asset token cannot override hundreds of proper-name uses.
    """
    counts = {} if counts is None else counts
    for text in texts:
        if not isinstance(text, str):
            continue
        clean = _CORPUS_NONPROSE.sub(
            lambda match: " " * len(match.group()), text)
        for token in _WORD.finditer(clean):
            word = token.group()
            key = word.casefold()
            if word.islower():
                counts.setdefault(key, [0, 0])[0] += 1
            elif word[:1].isupper():
                prefix = clean[:token.start()].rstrip(" \t")
                if prefix and prefix[-1] not in ".!?…\n\r\"'“”‘’<>:)]}":
                    counts.setdefault(key, [0, 0])[1] += 1
    return counts


def lowercase_corpus_words(texts):
    """Legacy convenience view; the enforceable rule uses case counts."""
    return {key for key, (low, _cap) in corpus_case_counts(texts).items()
            if low}


def is_enforced_glossary_term(term, lowercase_words=()):
    """Long terms survive; an ambiguous single common word is not a proper name.

    A one-word dictionary *key* still has an exact= authority check when that
    entire key is translated. Only enforcing it inside longer text is relaxed.
    Mixed-use proper names such as Hold/Reach are intentionally suppressed
    when observed lowercase in the official corpus: sentence-initial capitals
    are not sufficient proof of a proper name.
    """
    if not isinstance(term, str) or is_glossary_stopword(term):
        return False
    words = _WORD.findall(term)
    return bool(words) and (len(words) != 1 or
                            words[0].casefold() not in lowercase_words)


_GLOSSARY_EN_ENDINGS = (".", "?", "!", "…")
_GLOSSARY_ZH_SENTENCE = frozenset("。？！；，…")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_GLOSSARY_MISS = object()
_GLOSSARY_ENTRY_CACHE: dict[tuple, dict] = {}


@lru_cache(maxsize=32)
def _mainland_re(terms):
    parts = [re.escape(t) for t in terms if t]
    return re.compile("|".join(parts)) if parts else None


def glossary_ambiguous_keys(entries, official_ambiguous=(), chosen_keys=()):
    """Block fixed-dictionary collisions; respect reviewed hand/override choices.

    An official key with multiple variants has no official single value. If a
    hand dictionary or explicit override supplies one, that choice resolves
    *official* ambiguity. Different translations for casefold-colliding keys
    inside the merged dictionary remain blocked, even when chosen manually.
    """
    seen = {}
    collisions = set()
    for en, zh in entries.items():
        if isinstance(en, str) and isinstance(zh, str):
            key = en.casefold()
            prev = seen.get(key)
            if prev is None:
                seen[key] = zh
            elif prev != zh:
                collisions.add(key)
    chosen = {en.casefold() for en in chosen_keys if isinstance(en, str)}
    official = {en.casefold() for en in official_ambiguous
                if isinstance(en, str)}
    return frozenset(collisions | (official - chosen))


def glossary_term_value(en, zh, *, lowercase_words=(),
                        ambiguous_keys=(), mainland_terms=()):
    """Return the enforceable CHT term or None; one policy for prompts/QA.

    R1 rejects sentence-like pairs, R2 rejects ambiguous or implausibly long
    bilingual matches, R3 rejects mainland values that QA itself would veto.
    The conservative size ceiling is based on official name-like pairs:
    p99 Chinese lengths for one/two/three/four English words are about
    5/9/14/11 chars. Permit at least 10, then 4 extra per English word
    plus six; ignore runtime <Alias=...> markup in the length comparison.
    """
    if (not isinstance(zh, str) or not zh or
            not is_enforced_glossary_term(en, lowercase_words)):
        return None
    words = _WORD.findall(en)
    mre = _mainland_re(tuple(mainland_terms))
    if (not words or len(words) > 4 or
            en.rstrip().endswith(_GLOSSARY_EN_ENDINGS) or
            any(mark in zh for mark in _GLOSSARY_ZH_SENTENCE) or
            en.casefold() in ambiguous_keys or
            (mre is not None and mre.search(zh) is not None)):
        return None
    display = _HTML_TAG_RE.sub("", zh) if "<" in zh else zh
    if len("".join(display.split())) > max(10, 4 * len(words) + 6):
        return None
    return zh


class _GlossaryIndex(dict):
    """Keep a single canonical (EN, CHT) per key plus all valid case forms.

    Existing callers can still access index[key] and index.values() as before.
    Form variants are not separate dictionary terms or prompt entries.
    """
    def __init__(self):
        super().__init__()
        self.forms = {}


_REAL_GLOSSARY_TERM_VALUE = glossary_term_value
_REAL_IS_ENFORCED_GLOSSARY_TERM = is_enforced_glossary_term
_REAL_IS_GLOSSARY_STOPWORD = is_glossary_stopword


def glossary_index(entries, limit_words=_MAX_TERM_WORDS, *,
                   lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    """Casefolded index with every approved same-translation surface form."""
    blocked = glossary_ambiguous_keys(entries, ambiguous_keys)
    index = _GlossaryIndex()
    if (glossary_term_value is _REAL_GLOSSARY_TERM_VALUE
            and is_enforced_glossary_term is _REAL_IS_ENFORCED_GLOSSARY_TERM
            and is_glossary_stopword is _REAL_IS_GLOSSARY_STOPWORD
            and isinstance(limit_words, int)):
        mterms = tuple(mainland_terms)
        lc_set = lowercase_words if isinstance(lowercase_words, (set, frozenset)) else frozenset(lowercase_words)
        cache = _GLOSSARY_ENTRY_CACHE.get(mterms)
        if cache is None:
            if len(_GLOSSARY_ENTRY_CACHE) >= 16:
                _GLOSSARY_ENTRY_CACHE.pop(next(iter(_GLOSSARY_ENTRY_CACHE)))
            cache = {}
            _GLOSSARY_ENTRY_CACHE[mterms] = cache
        mre = _mainland_re(mterms)
        miss = _GLOSSARY_MISS
        for en, cht in entries.items():
            if not (isinstance(en, str) and isinstance(cht, str)):
                words = _WORD.findall(en)
                if (0 < len(words) <= limit_words and len(en) <= 80
                        and en.strip() == en and "{" not in en and "{" not in cht and
                        glossary_term_value(en, cht, lowercase_words=lowercase_words,
                                            ambiguous_keys=blocked,
                                            mainland_terms=mainland_terms) is not None):
                    key = " ".join(w.casefold() for w in words)
                    previous = index.setdefault(key, (en, cht))
                    if previous[1] == cht:
                        variants = index.forms.setdefault(key, [])
                        if en not in variants:
                            variants.append(en)
                continue
            pair = (en, cht)
            cached = cache.get(pair, miss)
            if cached is miss:
                words = _WORD.findall(en)
                nwords = len(words)
                if (not words or nwords > 4 or len(en) > 80 or not cht
                        or en.strip() != en or "{" in en or "{" in cht
                        or is_glossary_stopword(en)
                        or en.rstrip().endswith(_GLOSSARY_EN_ENDINGS)
                        or any(mark in cht for mark in _GLOSSARY_ZH_SENTENCE)
                        or (mre is not None and mre.search(cht) is not None)):
                    cached = None
                else:
                    display = _HTML_TAG_RE.sub("", cht) if "<" in cht else cht
                    if len("".join(display.split())) > max(10, 4 * nwords + 6):
                        cached = None
                    else:
                        word0_cf = words[0].casefold() if nwords == 1 else None
                        cached = (nwords, word0_cf, " ".join(w.casefold() for w in words), en.casefold())
                if len(cache) < 200000:
                    cache[pair] = cached
            if (cached is not None and cached[0] <= limit_words
                    and (cached[1] is None or cached[1] not in lc_set)
                    and cached[3] not in blocked):
                key = cached[2]
                previous = index.setdefault(key, pair)
                if previous[1] == cht:
                    variants = index.forms.setdefault(key, [])
                    if en not in variants:
                        variants.append(en)
        return index
    for en, cht in entries.items():
        words = _WORD.findall(en)
        # A label that carries a format placeholder ("Master ({})") is not a name to enforce.
        if (0 < len(words) <= limit_words and len(en) <= 80
                and en.strip() == en and "{" not in en and "{" not in cht and
                glossary_term_value(en, cht, lowercase_words=lowercase_words,
                                    ambiguous_keys=blocked,
                                    mainland_terms=mainland_terms) is not None):
            key = " ".join(w.casefold() for w in words)
            previous = index.setdefault(key, (en, cht))
            # A casefold collision with another CHT value remains rejected
            # by glossary_ambiguous_keys; never mix translations as aliases.
            if previous[1] == cht:
                variants = index.forms.setdefault(key, [])
                if en not in variants:
                    variants.append(en)
    return index


# Glossary names are never inferred from a tag, bracketed metadata or a
# formatting control. The original validation of placeholders remains separate.
_GLOSSARY_HIDDEN = re.compile(
    r"<[^>]*>|\[[^\]]*\]|%(?:[0-9]+\$)?[-+#0-9.]*[A-Za-z%]"
    r"|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")


# Non-linguistic source text may be kept literally; never decide this
# category from a model answer or a Chinese dictionary translation.
_SCRIPT_FONT_FACES = frozenset(
    ("magescriptfont", "dwemerfont", "daedricfont", "falmerfont", "dragonfont"))
_SOURCE_TAG = re.compile(r"<!--.*?-->|<[^>]*>", re.DOTALL)
_FONT_FACE = re.compile(r"""\bface\s*=\s*(['"])\$([A-Za-z]+Font)\1""", re.I)
# Confirmed opaque tokens in the 2026-11-15 ModOps-Main 38-batch live queue.
# Do not expand from untrusted model output or ordinary all-caps English text.
_KEEP_SOURCE_LONG_CODES = frozenset(("NOTUSED", "PDGAXP", "PLAYSTATION", "OohQ", "Th"))
_KEEP_SOURCE_VOWEL_CODES = frozenset(
    ("ARMR", "BFCO", "FEC", "MCE", "RIT", "XBOW", "XBOX", "ZAP", "HUD"))
_KEEP_SOURCE_COMPOUND_CODES = frozenset(("CBBE 3BA",))
_KEEP_SOURCE_BRACKET_TOKEN = re.compile(r"\[([A-Za-z0-9_/-]+)\]\Z")
# Only actual book layout tags, not arbitrary [stage directions].
_KEEP_SOURCE_BOOK_TAG = re.compile(
    r"\[pagebreak\]|<\s*/?\s*(?:font|p|br|b|i|u|div|span|center|strong|em|img|hr)\b[^>]*>",
    re.I)


def _keep_source_bracket_token(text):
    """Recognize compact animation/keyword identifiers, not spoken directions."""
    match = _KEEP_SOURCE_BRACKET_TOKEN.fullmatch(text)
    if not match:
        return False
    token = match.group(1)
    if re.fullmatch(r"/[A-Za-z_][A-Za-z0-9_-]*/", token):
        return True
    if re.fullmatch(r"(?:is|has)[A-Z][A-Za-z0-9_]*", token):
        return True
    # Lower-camel animation tags such as [staggerN] are deliberately kept.
    if re.fullmatch(r"[a-z][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*", token):
        return True
    parts = token.split("-")
    return (len(parts) > 1
            and all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part)
                    for part in parts)
            and any(re.search(r"[a-z][A-Z]|[0-9]|_", part)
                    for part in parts))


def _keep_source_book_punctuation(text):
    """Keep marked-up book pages only when their visible content is punctuation."""
    if not _KEEP_SOURCE_BOOK_TAG.search(text):
        return False
    visible = "".join(_KEEP_SOURCE_BOOK_TAG.sub("", text).split())
    if not visible:
        return False
    import unicodedata
    return all(unicodedata.category(char).startswith("P") for char in visible)


@lru_cache(maxsize=1)
def _keep_source_dictionary_words():
    """Known lexical words block uppercase English prose from passing as codes."""
    words = set(_GLOSSARY_STOPWORDS)
    words.update("""
        sky junk iron sword armor armour bow blade blades load heavy
        dummy vanilla sack vile maul conditioning inhale shout shouts
        spell dragon attack press start save cancel open close play
        yes no hello world word words item items name names page
        light dark water fire steel gold silver stone music temp teleport
    """.split())
    try:
        document = json.loads((Path(__file__).resolve().parents[1] /
                               "config/cht-dictionary.json").read_text(encoding="utf-8-sig"))
        entries = document.get("entries", {}) if isinstance(document, dict) else {}
        if isinstance(entries, dict):
            words.update(key.casefold() for key in entries
                         if isinstance(key, str) and
                         re.fullmatch(r"[A-Za-z]{2,}", key))
    except (OSError, UnicodeError, ValueError):
        pass
    return frozenset(words)


def _script_font_only_source(text):
    """Every visible letter must be rendered using one of five cipher fonts."""
    if not isinstance(text, str) or "<font" not in text.casefold():
        return False
    active, previous, letters = [], 0, False
    for tag in _SOURCE_TAG.finditer(text):
        visible = text[previous:tag.start()]
        if any(ch.isalpha() for ch in visible):
            if not active or not active[-1]:
                return False
            letters = True
        markup = tag.group()
        if re.match(r"<\s*/\s*font\b", markup, re.I):
            if not active:
                return False
            active.pop()
        elif re.match(r"<\s*font\b", markup, re.I):
            face = _FONT_FACE.search(markup)
            inherited = active[-1] if active else False
            active.append((face.group(2).casefold() in _SCRIPT_FONT_FACES)
                          if face else inherited if "face" not in markup.casefold()
                          else False)
        previous = tag.end()
    if any(ch.isalpha() for ch in text[previous:]):
        if not active or not active[-1]:
            return False
        letters = True
    return letters


def keep_source_reason(text, *, english_words=()):
    """Why a source text may stay byte-identical, or None when it must be translated."""
    if _script_font_only_source(text):
        return "cipher script text (Dwemer, Daedric, Falmer, Dragon or mage font)"
    if not isinstance(text, str):
        return None
    if _keep_source_bracket_token(text):
        return "technical id (animation or keyword tag)"
    if _keep_source_book_punctuation(text):
        return "format token (book markup around punctuation only)"
    visible = _GLOSSARY_HIDDEN.sub(" ", text).strip()
    if (not visible or len("".join(visible.split())) > 12 or
            not re.fullmatch(r"[A-Za-z0-9]+(?:[ \t-]+[A-Za-z0-9]+)*", visible)):
        return None
    if visible in _KEEP_SOURCE_COMPOUND_CODES:
        return "technical id (body mesh code)"
    if (len(visible) == 1 and visible.isupper() or
            re.fullmatch(r"[IVXLCDM]{1,7}", visible)):
        return "format token (single letter or roman numeral)"
    words = re.findall(r"[A-Za-z]+", visible)
    if any(len(word) > 1 and word.islower() for word in words):
        return None
    ordinary = _keep_source_dictionary_words()
    corpus = (english_words if isinstance(english_words, (set, frozenset))
              else frozenset(word.casefold() for word in english_words
                             if isinstance(word, str)))
    known_codes = _KEEP_SOURCE_LONG_CODES | _KEEP_SOURCE_VOWEL_CODES
    if any(word not in known_codes and
           (word.casefold() in ordinary or word.casefold() in corpus)
           for word in words):
        return None
    # With no corpus, common all-caps UI words must fail closed. A short
    # consonant acronym, digit-bearing code or reviewed live code may remain.
    coded = bool(re.search(r"[0-9-]", visible))
    if all(word in known_codes
           or (word.isupper() and
               (len(word) <= 2 or
                (len(word) <= 4 and
                 (coded or not any(c in "AEIOUY" for c in word)))))
           or (sum(char.isupper() for char in word) >= 3
               and any(char.islower() for char in word)
               and re.fullmatch(r"(?:[A-Z][a-z]?){3,6}", word))
           for word in words):
        return "technical id (acronym or product code)"
    return None


def keep_source_text(text, *, english_words=()):
    """Source-only exception; known official/dictionary English is not a code."""
    return keep_source_reason(text, english_words=english_words) is not None


def protected_only_source(text, *, english_words=()):
    """Non-linguistic source may remain byte-identical without requiring CJK."""
    return (isinstance(text, str) and (
            (_GLOSSARY_HIDDEN.search(text) is not None
             and all(re.search(r"[A-Za-z]", span) is None
                     for span in _glossary_visible_segments(text)))
            or keep_source_text(text, english_words=english_words)))


def _glossary_visible_segments(text):
    """Yield contiguous, non-placeholder spans; terms cannot cross a gap."""
    previous = 0
    for match in _GLOSSARY_HIDDEN.finditer(text):
        if previous < match.start():
            yield text[previous:match.start()]
        previous = match.end()
    if previous < len(text):
        yield text[previous:]


# Same English surface can refer to a material, a UI action, a character,
# or a compositional name. Only these source-visible alternate senses are
# advisory; the standalone dictionary and other proper names stay mandatory.
_GLOSSARY_CONTEXT_VARIANTS = {
    "iron": (r"\bIron Maiden\b", r"\bMeteoric Iron\b",
             r"\bAtronach Iron\b", r"\bIron Hearts\b",
             r"\bHot Iron\b", r"\bIron as Tribute\b"),
    "load": (r"\bHeavy[- ]Load\b", r"\bHowl Load\b"),
    "dummy": (r"\b(?:Animal Strength|Animal Vitality|Totem Blessing) Dummy\b",
              r"\bDummy Ability\b"),
    "vanilla": (r"\bVanilla (?:Cake|Extract|Bean|Powder|Icing|Cream)\b",
                r"\bChocolate Vanilla\b",
                r"\bExtract from Vanilla Plant\b",
                r"\b(?:tsp|teaspoons?|cups?)\s+(?:of\s+)?Vanilla\b"),
    "sack": (r"\bSack of Flour\b",),
    "bow": (r"\bBow down\b",),
    "the pale": (r"\bthe Pale Lady\b",),
    "shouts": (r"\bShouts from\b",),
    "vile": (r"(?:^|[.!?…]\s+)Vile[.!?…]",),
    "maul": (r"\bSpiked Maul\b",),
    "conditioning": (r"\bConditioning Kit\b",),
    "blades": (r"\bBlades of Akatosh\b",),
    "inhale": (r"\(\s*Inhale\s*\)",),
}
_GLOSSARY_CONTEXT_PATTERNS = {
    key: tuple(re.compile(expr, re.I) for expr in variants)
    for key, variants in _GLOSSARY_CONTEXT_VARIANTS.items()}


def glossary_context_advisory(source, term):
    """Advisory only when EVERY occurrence has a known alternate sense."""
    if not isinstance(source, str) or not isinstance(term, str):
        return False
    key = " ".join(word.casefold() for word in _WORD.findall(term))
    contexts = _GLOSSARY_CONTEXT_PATTERNS.get(key)
    if not contexts:
        return False
    words = _WORD.findall(term)
    find = re.compile(r"(?<![A-Za-z0-9_])" + r"\s+".join(map(re.escape, words)) +
                      r"(?![A-Za-z0-9_])", re.I)
    seen = False
    for segment in _glossary_visible_segments(source):
        for match in find.finditer(segment):
            seen = True
            if not any(candidate.start() <= match.start() and
                       match.end() <= candidate.end()
                       for pattern in contexts
                       for candidate in pattern.finditer(segment)):
                return False
    return seen


def glossary_term_occurs(text, term, surface_forms=()):
    """Case-exact match of one approved spelling or any same-value variant.

    A single lowercase-only word never enforces a glossary translation.
    Tags, bracketed metadata and formatting codes stay invisible, and a term
    cannot bridge across a protected span.
    """
    if not isinstance(text, str) or not isinstance(term, str) or not term:
        return False
    candidates = (term, *surface_forms)
    visible = tuple(_glossary_visible_segments(text))
    for form in candidates:
        if not isinstance(form, str) or not form:
            continue
        tokens = _WORD.findall(form)
        if len(tokens) == 1 and tokens[0].islower():
            continue
        expression = re.compile(
            r"(?<!\w)(?<![A-Za-z]-)" + re.escape(form) +
            r"(?!\w)(?!-[A-Za-z])")
        if any(expression.search(part) for part in visible):
            return True
    return False


def _glossary_surface_at(segment, start, end, forms):
    """Exact surface spelling at one visible span, including hyphen guards."""
    if ((start and (segment[start - 1].isalnum() or
                    segment[start - 1] == "_")) or
            (end < len(segment) and (
                segment[end].isalnum() or segment[end] == "_")) or
            (start >= 2 and segment[start - 1] == "-" and
             segment[start - 2].isalpha()) or
            (end + 1 < len(segment) and segment[end] == "-" and
             segment[end + 1].isalpha())):
        return None
    surface = segment[start:end]
    for form in forms:
        words = _WORD.findall(form)
        if (form == surface and words and
                not (len(words) == 1 and words[0].islower())):
            return form
    return None


def glossary_hits(text, index, limit=14):
    """Case-exact glossary hits, one pair per canonical key across all forms."""
    hits, seen_keys = [], set()
    for segment in _glossary_visible_segments(text):
        words = list(_WORD.finditer(segment))
        taken = [False] * len(words)
        for size in range(min(_MAX_TERM_WORDS, len(words)), 0, -1):
            for start in range(len(words) - size + 1):
                if any(taken[start:start + size]):
                    continue
                surface = " ".join(m.group().casefold()
                                   for m in words[start:start + size])
                if surface in seen_keys:
                    continue
                found = index.get(surface)
                if not found or is_glossary_stopword(found[0]):
                    continue
                start_at = words[start].start()
                end_at = words[start + size - 1].end()
                forms = getattr(index, "forms", {}).get(surface, (found[0],))
                # This span-level guard also rejects Black inside Black-Briar
                # and Stone inside Stone-Fire without hiding their compounds.
                matched = _glossary_surface_at(
                    segment, start_at, end_at, forms)
                if (matched is None or
                        text.strip().casefold() == found[0].casefold()
                        or glossary_context_advisory(text, matched)):
                    continue
                hits.append([matched, found[1]])
                seen_keys.add(surface)
                taken[start:start + size] = [True] * size
                if len(hits) >= limit:
                    return hits
    return hits


_GLOSSARY_SUPPORT_CACHE = {}


def _glossary_support_signature(index, known_pairs, trusted, official_keys,
                                case_counts, min_contexts, consensus_pct,
                                official_pairs):
    """Content-address both evidence pools and the value/core policy."""
    h = hashlib.sha256()

    def put(*values):
        for value in values:
            payload = str(value).encode("utf-8")
            h.update(len(payload).to_bytes(4, "big"))
            h.update(payload)

    put("support.v3.value-core.official-or-combined", min_contexts, consensus_pct)
    for key in sorted(trusted):
        put("reviewed", key)
    for key in sorted(official_keys):
        put("official", key)
    for key, (en, zh) in sorted(index.items()):
        put("term", key, en, zh)
        for form in getattr(index, "forms", {}).get(key, ()):
            put("form", form)
        if key in official_keys:
            put("caps", key, repr(case_counts.get(key)))
    for en, zh in sorted(known_pairs.items()):
        if isinstance(en, str) and isinstance(zh, str):
            put("pair", en, zh)
    # Two official/harvested partitions may have identical merged pairs,
    # but different official-only consensus. Both must invalidate the cache.
    for en, zh in sorted(official_pairs.items()):
        if isinstance(en, str) and isinstance(zh, str):
            put("official-pair", en, zh)
    return h.digest()


def _glossary_support_copy(evidence):
    return {
        key: (value.copy() if isinstance(value, dict)
              else list(value) if isinstance(value, list) else value)
        for key, value in evidence.items()}


def glossary_supported_keys(index, known_pairs, authoritative_keys=(),
                            min_contexts=3, consensus_pct=60,
                            *, official_keys=(), case_counts=None):
    """V1-V5: enforce a term's *value* inside other strings only if supported.

    Other distinct, case-exact EN sources (never the term's own standalone
    translation) vote from static official+harvested pairs. A full value
    passes with >=3 contexts and >=60% agreement in either all static pairs
    or the official-only subset. Otherwise, the longest proper all-CJK
    prefix of >=2 characters meeting that same rule becomes the enforceable
    core. Reviewed hand/override terms with <3 contexts retain their full
    value; other unsupported terms are dropped. No TitleCase exception and
    no learned/model evidence. Exact whole-string dictionary authority is
    unaffected because only the returned term index is adjusted.
    """
    trusted = {
        " ".join(word.casefold() for word in _WORD.findall(en))
        for en in authoritative_keys if isinstance(en, str)}
    official_pairs = official_keys if isinstance(official_keys, dict) else {}
    official_keys = frozenset(
        " ".join(word.casefold() for word in _WORD.findall(en))
        for en in official_keys if isinstance(en, str))
    case_counts = case_counts if isinstance(case_counts, dict) else {}
    cache_key = _glossary_support_signature(
        index, known_pairs, trusted, official_keys, case_counts,
        min_contexts, consensus_pct, official_pairs)
    cached = _GLOSSARY_SUPPORT_CACHE.get(cache_key)
    if cached is not None:
        keys, evidence = cached
        return set(keys), _glossary_support_copy(evidence)

    # Lists hold references to existing static CHT values, not model output.
    # A term is counted once per OTHER source even if it appears repeatedly.
    values, official_values = defaultdict(list), defaultdict(list)
    total, agree = defaultdict(int), defaultdict(int)
    official_total, official_agree = defaultdict(int), defaultdict(int)
    forms = getattr(index, "forms", {})
    max_words = max((len(key.split(" ")) for key in index), default=0)
    for english, chinese in known_pairs.items():
        if not isinstance(english, str) or not isinstance(chinese, str):
            continue
        observed = set()
        for segment in _glossary_visible_segments(english):
            words = list(_WORD.finditer(segment))
            for start in range(len(words)):
                part = []
                for length in range(1, min(max_words, len(words)-start) + 1):
                    part.append(words[start + length - 1].group().casefold())
                    key = " ".join(part)
                    if (key not in index or key in observed or
                            english.casefold() == index[key][0].casefold()):
                        continue
                    end = words[start + length - 1].end()
                    if _glossary_surface_at(
                            segment, words[start].start(), end,
                            forms.get(key, (index[key][0],))) is not None:
                        observed.add(key)
        official = english in official_pairs and official_pairs[english] == chinese
        for key in observed:
            full = index[key][1]
            values[key].append(chinese)
            total[key] += 1
            if full in chinese:
                agree[key] += 1
            if official:
                official_values[key].append(chinese)
                official_total[key] += 1
                if full in chinese:
                    official_agree[key] += 1

    def passes(count, matches):
        return (count >= min_contexts and
                matches * 100 >= count * consensus_pct)

    supported, enforced_values, basis = set(), {}, {}
    for key, (_en, full) in index.items():
        n = total[key]
        if n < min_contexts:
            if key in trusted:
                supported.add(key)
                enforced_values[key] = full
                basis[key] = "reviewed-no-evidence"
            continue
        if passes(official_total[key], official_agree[key]):
            chosen, why = full, "official-full"
        elif passes(n, agree[key]):
            chosen, why = full, "combined-full"
        else:
            chosen, why = None, None
            # Accept only proper prefixes made entirely of CJK ideographs.
            # The first passing prefix is the longest valid core.
            for length in range(len(full) - 1, 1, -1):
                core = full[:length]
                if not all(
                        0x3400 <= ord(c) <= 0x9fff or
                        0xf900 <= ord(c) <= 0xfaff or
                        0x20000 <= ord(c) <= 0x2ebef for c in core):
                    continue
                if passes(official_total[key], sum(
                        core in text for text in official_values[key])):
                    chosen, why = core, "official-core"
                    break
                if passes(n, sum(core in text for text in values[key])):
                    chosen, why = core, "combined-core"
                    break
        if chosen is not None:
            supported.add(key)
            enforced_values[key] = chosen
            basis[key] = why

    evidence = {"tested": len(index), "supported": len(supported),
                "total": dict(total), "agree": dict(agree),
                "official_total": dict(official_total),
                "official_agree": dict(official_agree),
                "enforced_values": enforced_values,
                "basis": basis}
    # S3: one bounded content-addressed cache entry; callers get fresh maps.
    _GLOSSARY_SUPPORT_CACHE.clear()
    _GLOSSARY_SUPPORT_CACHE[cache_key] = (
        frozenset(supported), _glossary_support_copy(evidence))
    return supported, evidence


def glossary_filter_supported(index, supported, enforced_values=None):
    """Return enforcement-only terms; never change whole-string authority."""
    enforced_values = enforced_values or {}
    selected = _GlossaryIndex()
    for key, pair in index.items():
        if key in supported:
            selected[key] = (pair[0], enforced_values.get(key, pair[1]))
            if key in index.forms:
                selected.forms[key] = list(index.forms[key])
    return selected


def todo_batches(sc, known=(), skip_mods=(), size=300, index=None,
                 include_kept_source=False, english_words=()):
    """Untranslated texts for a translator, in batches of about `size`.

    Skips texts already in `known` (a dictionary) and gaps of mods whose names start with
    `skip_mods`. Order: texts that a fill plugin can write first (non-localized plugin text), then
    Interface/MCM text, then localized plugin text; inside a rank most repeated first. Each item
    is {"en", "count", "class", "where", "terms"}; `where` is "record.subrecord plugin" for context.
    """
    known, skip_mods = set(known), tuple(skip_mods)
    items = {}
    for gap in sc.gaps:
        if (gap["text"] in known or
                (not include_kept_source and keep_source_text(
                    gap["text"], english_words=english_words)) or
                (skip_mods and gap["mod"].startswith(skip_mods))):
            continue
        if gap["surface"] != "plugin_text":
            rank = 1
        elif sc.parsed[gap["parsed"]]["record"]["localized"]:
            rank = 2
        else:
            rank = 0
        item = items.get(gap["text"])
        if item is None:
            where = f"{gap['record']}.{gap['subrecord']} {gap['plugin']}"
            item = items[gap["text"]] = {"en": gap["text"], "count": 0, "class": gap["class"],
                                         "where": where, "rank": rank}
        item["count"] += 1
        item["rank"] = min(item["rank"], rank)
    ordered = sorted(items.values(), key=lambda i: (i["rank"], -i["count"], i["en"]))
    for item in ordered:
        item["terms"] = glossary_hits(item["en"], index) if index and item["class"] == "EN" else []
    return [ordered[i:i + size] for i in range(0, len(ordered), size)]


def merge_batch(batch, answers, dictionary):
    """Add the valid answers of one batch to `dictionary` (a {EN: CHT} dict, changed in place).

    `batch` is the todo_batches list, `answers` {EN: CHT}. Returns {"added", "problems"}: an answer
    for a text that is not in the batch, or one that fails batch_problems, is not added.
    """
    wanted = {item["en"] for item in batch}
    added, problems = 0, []
    for en, cht in answers.items():
        reason = "not in this batch" if en not in wanted else batch_problems(en, cht)
        if reason:
            problems.append({"en": en, "cht": cht, "reason": reason})
        else:
            added += en not in dictionary
            dictionary[en] = cht
    return {"added": added, "problems": problems}


def save_dictionary(path, entries):
    """Write the hand dictionary: sorted keys, UTF-8, LF, so reruns give identical bytes."""
    path = Path(path)
    existing = {}
    if path.is_file():
        existing = json.loads(path.read_text(encoding="utf-8-sig"))
    existing["entries"] = dict(sorted(entries.items()))
    existing.setdefault("schema", "modops.cht-dictionary.v1")
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- what is still missing

def cht_todo(sc, filled=(), dictionary=None, *, excluded_texts=(),
             english_words=()):
    """Untranslated strings that remain after a fill, grouped by mod for a translator.

    Per mod: unique texts, occurrence counts and one context sample. Optional exact-text
    exclusions preserve an existing human-reviewed dev-label list, not a new heuristic.
    Surface counts distinguish localized tables from inline plugin text. Known unfilled
    dictionary entries remain suggestions.
    """
    dictionary = dictionary or {}
    filled = set(filled)
    excluded_texts = set(excluded_texts)
    excluded, surfaces, mod_surfaces = defaultdict(int), defaultdict(int), defaultdict(lambda: defaultdict(int))
    kept_source, kept_where = defaultdict(int), {}
    mods = defaultdict(dict)
    for index, gap in enumerate(sc.gaps):
        if index in filled:
            continue
        if gap["class"] not in ("EN", "CHS"):
            continue
        reason = keep_source_reason(gap["text"], english_words=english_words)
        if reason:
            kept_source[gap["text"]] += 1
            kept_where.setdefault(gap["text"], {"mods": set(), "reason": reason})["mods"].add(gap["mod"])
            continue
        if gap["text"] in excluded_texts:
            excluded[gap["text"]] += 1
            continue
        surface = "localized_strings" if gap.get("string_id") is not None else gap["surface"]
        surfaces[surface] += 1
        mod_surfaces[gap["mod"]][surface] += 1
        entry = mods[gap["mod"]].get(gap["text"])
        if entry is None:
            entry = {"text": gap["text"], "count": 0, "class": gap["class"],
                     "context": {"surface": gap["surface"], "plugin": gap["plugin"], "formid": gap["formid"],
                                 "record": gap["record"], "subrecord": gap["subrecord"]}}
            if gap["text"] in dictionary:
                entry["suggestion"] = dictionary[gap["text"]]
            mods[gap["mod"]][gap["text"]] = entry
        entry["count"] += 1
    rows = []
    for mod, texts in mods.items():
        entries = sorted(texts.values(), key=lambda e: (-e["count"], e["text"]))
        rows.append({"mod": mod, "strings": sum(e["count"] for e in entries), "unique": len(entries),
                     "surfaces": dict(sorted(mod_surfaces[mod].items())), "entries": entries})
    rows.sort(key=lambda r: (-r["unique"], r["mod"].casefold()))
    return {"schema": "modops.cht-todo.v1", "profile": sc.ctx.profile,
            "strings": sum(r["strings"] for r in rows), "unique": sum(r["unique"] for r in rows),
            "surfaces": dict(sorted(surfaces.items())),
            "excluded": {"strings": sum(excluded.values()), "unique": len(excluded)},
            "kept_source": {"strings": sum(kept_source.values()),
                            "unique": len(kept_source)},
            "kept_source_entries": [{"text": text, "count": kept_source[text],
                                     "reason": kept_where[text]["reason"],
                                     "mods": sorted(kept_where[text]["mods"])}
                                    for text in sorted(kept_source)],
            "mods": rows}


STALE_RECEIPT = "modops-cht-stale.json"
STALE_ERRORS = []  # receipt read errors of the current process, reported in the fill summary


def stale_plugins(profile_dir):
    """Plugin names that go moved below their original (the profile's modops-cht-stale.json receipt)."""
    path = Path(profile_dir) / STALE_RECEIPT
    if not path.is_file():
        return []
    try:
        mods = json.loads(path.read_text(encoding="utf-8-sig")).get("mods", {})
        return sorted({row["plugin"] for mod in mods.values() for row in mod.get("plugins", ())
                       if isinstance(row, dict) and isinstance(row.get("plugin"), str)},
                      key=str.casefold)
    except (OSError, ValueError, AttributeError) as exc:
        STALE_ERRORS.append(f"{STALE_RECEIPT}: {type(exc).__name__}: {exc}")
        return []


def stale_english_counts(sc, plugins, *, english_words=()):
    """Player-visible winning strings of `plugins` that are still English, per plugin.

    Works on a scan that already includes the fill (the installed one, or a simulated one with its
    validated targets). Counts the same text surface as the fill: the plugin subrecords the scanner
    knows (FULL, DESC, NNAM, dialogue and so on). Every English string is either `left` (needs a
    translation) or on the explicit `kept` list with its reason: keep_source_text exceptions and
    editor-style identifiers. `other` is text with no translatable letters (numbers, symbols) and is
    not English. The English after the fill is left + kept; it equals the kept list when left is 0.
    Interface and MCM files are not plugin-bound, so they are counted by the todo, not here.
    """
    wanted = {name.casefold(): name for name in plugins}
    keys = ("total", "CHT", "left", "left_chs", "kept", "identifiers", "other")
    rows = {name: dict.fromkeys(keys, 0) for name in wanted.values()}
    kept, left, other = [], [], []
    for key, classes in sc.plugin_classes.items():
        if key in wanted:
            row = rows[wanted[key]]
            row["total"] = sum(classes.values())
            row["CHT"] = classes.get("CHT", 0)
    for key, items in sc.plugin_nonprose.items():
        if key not in wanted:
            continue
        row = rows[wanted[key]]
        for item in items:
            if item["class"] == "ID":
                row["identifiers"] += 1
                kept.append({**item, "reason": "editor-style identifier (technical id, not prose)"})
            else:
                row["other"] += 1
                other.append(item)
    for gap in sc.gaps:
        name = wanted.get(gap["plugin"].casefold()) if gap["surface"] == "plugin_text" else None
        if name is None or gap["class"] not in ("EN", "CHS"):
            continue
        reason = keep_source_reason(gap["text"], english_words=english_words)
        item = {"plugin": name, "formid": gap["formid"], "record": gap["record"],
                "subrecord": gap["subrecord"], "class": gap["class"], "text": gap["text"]}
        if reason:
            rows[name]["kept"] += 1
            kept.append({**item, "reason": reason})
        else:
            rows[name]["left"] += 1
            rows[name]["left_chs"] += gap["class"] == "CHS"
            left.append(item)
    totals = {k: sum(r[k] for r in rows.values()) for k in keys}
    totals["english_after"] = totals["left"] + totals["kept"] + totals["identifiers"]
    return {"plugins": dict(sorted(rows.items(), key=lambda kv: kv[0].casefold())), "totals": totals,
            "kept": kept, "left": left, "other": other}


def stale_report(ctx, dictionary_path=None, plugins=None):
    """Read-only counter for the installed profile: English left in the stale-CHT plugins after the
    installed fill. Rebuilds the fill's validated targets like cht_pipeline does, writes nothing."""
    if dictionary_path:
        hand_path = Path(dictionary_path)
    else:  # the same choice generate_cht_fill makes: the profile's learned dictionary first
        hand_path = ctx.profile_dir / "modops-translate-dictionary.json"  # modops_model_translate.LEARNED_FILE
        if not hand_path.is_file():
            hand_path = Path(__file__).resolve().parents[1] / "config" / "cht-dictionary.json"
    source_scan = scan_profile(ctx)
    merged = merge_dictionary(load_dictionary(hand_path), harvest_dictionary(source_scan)["entries"])
    usable, _rejected = _usable_fill_dictionary(source_scan, merged)
    targets = _validated_installed_fill_targets(source_scan, usable)
    sc = scan_profile(ctx, validated_targets=targets) if any(targets.values()) else source_scan
    return stale_english_counts(sc, stale_plugins(ctx.profile_dir) if plugins is None else plugins)


def cht_pipeline_inputs(ctx, dictionary_path=None, scan=None, *, excluded_texts=()):
    """Content fingerprint inputs, including BSA members and their provider/order identities.

    An installing caller must include this manifest in its own cache key. Hash only resource
    members the pipeline can read, not multi-GB texture payloads unrelated to localization.
    """
    from modops import BASE_MASTERS
    from modops_conflicts import ordered_mods, plugin_paths
    sc = scan
    if sc is None:
        sc = Scan()
        sc.ctx, sc.enabled, sc.cache = ctx, ordered_mods(ctx.profile_dir), {}
        sc.priority = {m: i for i, m in enumerate(sc.enabled)}
        sc.visible = plugin_paths(ctx.mo2, ctx.game, sc.enabled)
        order = effective_load_order(
            list(dict.fromkeys([*BASE_MASTERS, *active_plugins(ctx.profile_dir)])), sc.visible,
            implicit=_implicit_plugins(ctx))
        sc.providers, sc.runtime = runtime_resources(ctx, sc.enabled, [n for n in order if n.casefold() in sc.visible])
    paths = {item["path"] for item in sc.visible.values()}
    for chain in plugin_copies(sc).values():
        paths.update(copy["path"] for copy in chain)
    hand = Path(dictionary_path) if dictionary_path else Path(__file__).resolve().parents[1] / "config/cht-dictionary.json"
    root = Path(__file__).resolve().parents[1]
    paths.update((hand, Path(__file__), Path(__import__("modops_conflicts").__file__),
                  owner_terms.DEFAULT_PATH, Path(owner_terms.__file__),
                  # The Japanese-source rows, the T6a validator that vets reused text, the data
                  # it checks against (glossary, Taiwan and ambiguous term tables) and the S2T converter all change the generated fill.
                  JAPANESE_SOURCE_PATH, Path(__import__("modops_closure").__file__),
                  Path(s2twp.__file__),
                  root / "config" / "cht-glossary-overrides.json",
                  root / "config" / "cht-taiwan-terms.json",
                  root / "config" / "cht-s2t-ambiguous.json"))
    files = {}
    for path in sorted(paths):
        if path.is_file():
            with path.open("rb") as handle:
                files[str(path)] = hashlib.file_digest(handle, "sha256").hexdigest()
        else:
            files[str(path)] = None
    resources = {rel: [{"mod": mod, "source": str(source),
                        "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
                       for mod, source in chain]
                 for rel, chain in sorted(sc.providers.items())}
    return {"language": "english", "enabled_low_first": sc.enabled,
            "active_plugins": active_plugins(ctx.profile_dir), "runtime": sc.runtime,
            "files": files, "resources": resources, "excluded_texts": sorted(set(excluded_texts))}


def cht_pipeline(ctx, out_dir, dictionary_path=None, *, excluded_texts=()):
    """Harvest, merge with the hand dictionary, fit-check, fill and project, then write the files.

    Writes reports and the complete `fill/` mod: ESPs, Interface/Translations, and Strings.
    The mod is NOT installed. The caller must package resource_files as well as plugin files,
    enable it last, and include cht_pipeline_inputs in its installation cache fingerprint.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    source_scan = scan_profile(ctx)
    hand_path = Path(dictionary_path) if dictionary_path else Path(__file__).resolve().parents[1] / "config" / "cht-dictionary.json"
    hand = load_dictionary(hand_path)
    harvested = harvest_dictionary(source_scan)
    merged = merge_dictionary(hand, harvested["entries"])
    prior_usable, _prior_rejected = _usable_fill_dictionary(source_scan, merged)
    prior_targets = _validated_installed_fill_targets(source_scan, prior_usable)
    sc = (scan_profile(ctx, validated_targets=prior_targets)
          if any(prior_targets.values()) else source_scan)
    fits = fit_table(sc)
    excluded_texts = tuple(sorted(set(excluded_texts)))
    inputs = cht_pipeline_inputs(ctx, hand_path, sc, excluded_texts=excluded_texts)
    fingerprint = hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    fill = build_cht_fill(ctx, merged, out_dir / "fill" / FILL_NAME, scan=sc)
    after = scan_profile(ctx, extra=[(Path(f["path"]).name, f["path"]) for f in fill["files"]],
                         extra_resources=[(f["relative"], f["path"]) for f in fill["resource_files"]],
                         validated_targets=fill["validated_targets"])
    before, now = sc.report["overall"], after.report["overall"]
    todo = cht_todo(after, dictionary=merged, excluded_texts=excluded_texts)
    summary = {
        "schema": "modops.cht-fill.v1", "profile": ctx.profile,
        "fingerprint": fingerprint, "inputs": inputs,
        "dictionary": {"hand": len(hand), "harvested": len(harvested["entries"]), "merged": len(merged),
                       "conflicts": len(harvested["conflicts"]), "sources": harvested["sources"],
                       "rejected_entries": fill["rejected_entries"][:50],
                       "rejected_count": len(fill["rejected_entries"])},
        "identifiers": {"skipped": before["ID"], "en_with_identifiers": before["EN"] + before["ID"],
                        "en_without_identifiers": before["EN"]},
        "fill": {"files": fill["files"], "records": fill["records"], "strings": fill["strings"],
                 "resource_files": fill["resource_files"], "surface_strings": fill["surface_strings"],
                 "skipped": fill["skipped"], "load_order": "load the whole fill mod and its plugins last"},
        "coverage": {"before": {k: before[k] for k in ("CHT", "CHS", "EN", "ID", "OTHER", "JA", "untranslated", "percent_cht")},
                     "after": {k: now[k] for k in ("CHT", "CHS", "EN", "ID", "OTHER", "JA", "untranslated", "percent_cht")}},
        "japanese_source": {"before": sc.report["japanese_source"]["count"],
                            "after": after.report["japanese_source"]["count"],
                            "mods_after": after.report["japanese_source"]["mods"]},
        "todo": {"strings": todo["strings"], "unique": todo["unique"], "mods": len(todo["mods"])},
        "fit": {"rows": len(fits), "match": sum(1 for r in fits if r["fit"] == "MATCH"),
                "stale": sum(1 for r in fits if r["fit"] == "STALE"),
                "unknown": sum(1 for r in fits if r["fit"] == "UNKNOWN")}}

    del STALE_ERRORS[:]
    stale = stale_plugins(ctx.profile_dir)
    if STALE_ERRORS:
        summary["stale_cht_error"] = list(STALE_ERRORS)
    if stale:
        counts = stale_english_counts(after, stale)
        summary["stale_cht"] = {"plugins": counts["plugins"], "totals": counts["totals"],
                                "kept": counts["kept"], "left": counts["left"][:200]}

    def dump(name, data):
        (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                                    encoding="utf-8", newline="\n")
    dump("cht-fit.json", fits)
    dump("cht-dictionary-harvested.json", {"schema": "modops.cht-dictionary.v1", **harvested})
    dump("cht-fill-summary.json", summary)
    dump("cht-todo.json", todo)
    summary["scan_after"] = after
    return summary


def render_markdown(report, mod_limit=None):
    o = report["overall"]
    pct = lambda v: "n/a" if v is None else f"{v:.2f}%"
    lines = ["# Traditional Chinese coverage", "",
             f"Profile `{report['profile']}`: {report['plugins_scanned']} plugins scanned, "
             f"**{pct(o['percent_cht'])} CHT** ({o['CHT']} CHT, {o['CHS']} CHS, {o['EN']} EN, "
             f"{o['ID']} editor-style identifiers skipped, {o['OTHER']} other, "
             f"{o['JA']} Japanese source (kana, never counted as CHT), "
             f"{o['overridden']} overridden by a later plugin, "
             f"{o['unresolved']} unresolved string IDs). Untranslated = EN + CHS = **{o['untranslated']}**. "
             "Read-only; plugins are never edited.", "",
             "## By surface", "", "| Surface | CHT | CHS | EN | ID | OTHER | Unresolved | % CHT |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, c in sorted(report["surfaces"].items()):
        lines.append(f"| {name} | {c['CHT']} | {c['CHS']} | {c['EN']} | {c['ID']} | {c['OTHER']} | {c['unresolved']} "
                     f"| {pct(c['percent_cht'])} |")
    lines += ["", "## Mods by untranslated strings", "",
              "| Mod | Untranslated | CHT | CHS | EN | ID | OTHER | % CHT | Plugins |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for m in report["mods"][:mod_limit]:
        t = m["totals"]
        lines.append(f"| {m['mod']} | {m['untranslated']} | {t['CHT']} | {t['CHS']} | {t['EN']} | {t['ID']} | {t['OTHER']} "
                     f"| {pct(m['percent_cht'])} | {', '.join(m['plugins'])} |")
    lines += ["", "## First untranslated samples", ""]
    for m in report["mods"]:
        if not m["untranslated"]:
            break
        lines.append(f"### {m['mod']} ({m['untranslated']})")
        for s in m["samples"][:5]:
            text = s["text"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"- `{s['plugin']}` {s['formid']} {s['record']}.{s['subrecord']}: {text}")
        lines.append("")
    lines += ["## Interface translation files", "",
              "| File | English from | Chinese from | Keys | Missing in Chinese |", "|---|---|---|---:|---:|"]
    for t in report["translation_files"]:
        lines.append(f"| {t['file']} | {t['english_provider']} | {t['chinese_provider'] or '-'} | "
                     f"{t['keys']} | {'-' if t['missing_in_chinese'] is None else t['missing_in_chinese']} |")
    lines += ["", "## MCM config.json", "", "| File | Provider | Strings | CJK | `$key` references |",
              "|---|---|---:|---:|---:|"]
    for e in report["mcm_configs"]:
        lines.append(f"| {e['file']} | {e['provider']} | {e['strings']} | {e['cjk']} | {e['keyed']} |")
    if report["active_plugins_not_found"]:
        lines += ["", "## Active plugins with no file found", ""] + [f"- {n}" for n in report["active_plugins_not_found"]]
    problems = [(m["mod"], p) for m in report["mods"] for p in m["problems"]]
    if problems:
        lines += ["", "## Problems", ""] + [f"- {mod}: {p}" for mod, p in problems]
    return "\n".join(lines) + "\n"


def write_report(report, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "modops-translate.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    (out_dir / "modops-translate.md").write_text(render_markdown(report), encoding="utf-8", newline="\n")
    return out_dir / "modops-translate.json", out_dir / "modops-translate.md"


def run(args, out_dir=None):
    """Entry for the controller: `args` is the usual modops argparse namespace (mo2, game_root,
    profile, ...). Writes modops-translate.json/.md into the profile folder (or `out_dir`)."""
    import modops
    ctx = modops.Context(args)
    if not ctx.profile_dir.is_dir():
        raise modops.ModopsError("MO2 profile does not exist")
    report = build_report(ctx)
    json_path, md_path = write_report(report, out_dir or ctx.profile_dir)
    o = report["overall"]
    print(f"[translate] {report['plugins_scanned']} plugins: {o['percent_cht']}% CHT, "
          f"{o['untranslated']} untranslated (EN {o['EN']}, CHS {o['CHS']}); {md_path}")
    return 0


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog"):
        parser.add_argument(f"--{name}", default=None)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--out", default=None, help="report folder (default: the profile folder)")
    parser.add_argument("--fill-dir", default=None,
                        help="also harvest the dictionary, build the fill plugin(s) and cht-todo.json here")
    parser.add_argument("--dictionary", default=None,
                        help="hand dictionary (default: config/cht-dictionary.json)")
    parser.add_argument("--stale-report", action="store_true",
                        help="read-only: count the English left in the stale-CHT plugins (prints JSON, "
                             "writes stale-english.json to --out when given); nothing else is written")
    args = parser.parse_args(argv)
    if args.stale_report:
        import modops
        report = stale_report(modops.Context(args), args.dictionary)
        text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / "stale-english.json").write_text(text, encoding="utf-8", newline="\n")
        t = report["totals"]
        print(f"[translate] stale plugins: {t['total']} strings, {t['CHT']} CHT, "
              f"{t['english_after']} English after the fill ({t['kept']} kept source, {t['identifiers']} "
              f"identifiers, {t['left']} left: {t['left'] - t['left_chs']} EN, {t['left_chs']} CHS)")
        return 0
    code = run(args, out_dir=args.out)
    if args.fill_dir:
        import modops
        summary = cht_pipeline(modops.Context(args), args.fill_dir, args.dictionary)
        c = summary["coverage"]
        print(f"[translate] fill: {summary['fill']['strings']} strings in {summary['fill']['records']} records, "
              f"{len(summary['fill']['files'])} plugin(s); CHT {c['before']['percent_cht']}% -> "
              f"{c['after']['percent_cht']}%; {summary['todo']['unique']} unique texts left for a translator")
    return code


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
