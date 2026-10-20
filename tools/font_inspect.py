"""Read-only, offline inspector for font-library SWF candidates (G4FA, DESIGN-G4FA r5 section 6). Standard library plus the toolkit's own bounded readers; a command of its own,
no autopilot.

    python tools/font_inspect.py --input LIST.json --out-dir NEW_FOLDER

LIST.json is `{"schema": "modops.font-inspect-input.v1", "libraries": [{"id": "...", "files": [{"path": "<absolute path>", "sha256": "<hex or null>"}],
"archives": [{"path": "<absolute path of a .zip, .7z or .rar>", "sha256": "<hex or null>"}], "fontconfig": {"path": "...", "sha256": "..."} (optional)}],
"corpus": [{"path": "...", "sha256": "..."}] (optional)}`.
It opens only the files the list names (each read-only, bounded, hashed before it is parsed; a given sha256 that differs refuses the file), reports for every library file
the container facts, the tag classes with their counts, the inflated length, every DefineEditText (flags, variable name and initial text, so a link or `asfunction:` is
visible before any pin is proposed), the byte proof of `font_coverage.font_swf_proof` (with the pinned tags of the code table where the whole-file hash is in it, and
without), the fonts and, for an optional corpus of the owner's own zh-TW text files, the code points the corpus uses that each font's code table lacks (code points above
U+FFFF are counted as missing from every font: a DefineFont table holds UCS-2 only). A listed archive is read through the toolkit's bounded container reader: each `.swf`,
`.gfx` and `fontconfig*.txt` member is extracted one at a time into a folder inside the run folder and reported the same way. It writes one report into the new `--out-dir` it
creates (create-only) and nothing else; it never opens a handle for write elsewhere and never touches MO2 or the game.
Every path (the list, each listed file, the out folder's parent) must be a local drive-letter absolute path; a double-backslash host, the device and extended-length prefixes,
any path through a reparse point (junction, symlink, mount point), a file with the offline or recall-on-access attribute (a cloud placeholder), any non-regular file and any
file with more than one name are refused, as is anything whose resolved long name lies inside the toolkit folder or below a folder named `downloads` (an 8.3 alias is resolved
first). It authorizes nothing and decides no rights, no installation and no acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import struct
import sys
import tempfile
import zlib
from pathlib import Path

SCHEMA = "modops.font-inspect-input.v1"
REPORT_SCHEMA = "modops.font-inspect-report.v1"
FILE_LIMIT = 32 << 20
CORPUS_FILE_LIMIT = 16 << 20
ARCHIVE_LIMIT = 4 << 30
MAX_FILES = 64
MAX_ARCHIVE_MEMBERS = 64
REPARSE, OFFLINE, RECALL_OPEN, RECALL_DATA = 0x400, 0x1000, 0x40000, 0x400000
TOOLKIT = Path(__file__).resolve().parent.parent
TAG_NAMES = {0: "End", 1: "ShowFrame", 9: "SetBackgroundColor", 10: "DefineFont", 13: "DefineFontInfo", 26: "PlaceObject2", 37: "DefineEditText", 41: "ProductInfo",
             43: "FrameLabel", 48: "DefineFont2", 56: "ExportAssets", 57: "ImportAssets", 62: "DefineFontInfo2", 65: "ScriptLimits", 69: "FileAttributes",
             73: "DefineFontAlignZones", 74: "CSMTextSettings", 75: "DefineFont3", 76: "SymbolClass", 77: "Metadata", 82: "DoABC", 88: "DefineFontName", 91: "DefineFont4"}


class InspectError(Exception):
    pass


def _coverage():
    path = Path(__file__).resolve().with_name("font_coverage.py")
    spec = importlib.util.spec_from_file_location("_font_inspect_font_coverage", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _modops():
    """The toolkit's main module (for its bounded archive reader), loaded on first use."""
    module = sys.modules.get("modops")
    if module is None:
        spec = importlib.util.spec_from_file_location("modops", TOOLKIT / "tools" / "modops.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["modops"] = module
        spec.loader.exec_module(module)
    return module


def check_path(text, kind):
    """The lstat-checked path: `kind` is "file" (one regular file with one name) or "folder". Raises InspectError with a stable code."""
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z]:[\\/][^\x00-\x1f]+", text) or text.startswith(("\\\\", "//")):
        raise InspectError("PATH_NOT_LOCAL_DRIVE")
    path = Path(text)
    if not path.is_absolute() or ".." in path.parts:
        raise InspectError("PATH_NOT_ABSOLUTE")
    here, st = Path(path.anchor), None
    for part in path.parts[1:]:
        here = here / part
        try:
            st = os.lstat(here)
        except OSError:
            raise InspectError("PATH_UNREADABLE") from None
        attributes = getattr(st, "st_file_attributes", 0)
        if stat.S_ISLNK(st.st_mode) or attributes & (REPARSE | OFFLINE | RECALL_OPEN | RECALL_DATA):
            raise InspectError("PATH_REPARSE_OR_PLACEHOLDER")
    if st is None:
        raise InspectError("PATH_NOT_ABSOLUTE")
    if kind == "file":
        if not stat.S_ISREG(st.st_mode):
            raise InspectError("NOT_REGULAR")
        if st.st_nlink != 1:
            raise InspectError("HARD_LINK")
    elif not stat.S_ISDIR(st.st_mode):
        raise InspectError("NOT_A_FOLDER")
    # the resolved long name (an 8.3 alias is expanded here) decides the two location rules
    resolved = Path(os.path.realpath(path))
    names = [p.casefold() for p in (resolved.parts if kind == "folder" else resolved.parts[:-1])]
    if "downloads" in names:
        raise InspectError("INSIDE_DOWNLOADS")
    try:
        resolved.relative_to(Path(os.path.realpath(TOOLKIT)))
    except ValueError:
        return path, st
    raise InspectError("INSIDE_TOOLKIT")


def checked_file(text, limit):
    """The bytes of one explicitly listed file, or InspectError."""
    path, st = check_path(text, "file")
    if st.st_size > limit:
        raise InspectError("FILE_LIMIT")
    with open(path, "rb") as stream:
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    if len(raw) != st.st_size or after.st_size != st.st_size:
        raise InspectError("CHANGED_WHILE_READ")
    return raw


def bounded_body(fonts, raw):
    """The inflated SWF body, bounded exactly as font_swf_proof bounds it (declared length checked before any inflation, at most FONT_SWF_BODY_LIMIT, no stray zlib state),
    or None when the file does not stand in that bound."""
    try:
        if len(raw) < 8 or raw[:3] not in (b"FWS", b"CWS"):
            return None
        declared = struct.unpack_from("<I", raw, 4)[0]
        if declared < 8 or declared - 8 > fonts.FONT_SWF_BODY_LIMIT:
            return None
        if raw[:3] == b"FWS":
            return raw[8:] if declared == len(raw) else None
        inflater = zlib.decompressobj()
        body = inflater.decompress(raw[8:], declared - 8 + 1)
        if len(body) != declared - 8 or inflater.unconsumed_tail or not inflater.eof or inflater.unused_data:
            return None
        return body
    except (zlib.error, ValueError, struct.error, MemoryError):
        return None


def edit_texts(body, pos):
    """Every DefineEditText of an inflated SWF body (the tag walk starts at `pos`): flags, variable name and initial text."""
    out, index = [], 0
    while pos + 2 <= len(body):
        head = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        code, length = head >> 6, head & 63
        if length == 63:
            if pos + 4 > len(body):
                break
            length = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        data = body[pos:pos + length]
        if code == 37:
            out.append(dict(index=index, **_edit_text(data)))
        pos += length
        index += 1
        if code == 0:
            break
    return out


def _cstr(data, pos):
    end = data.index(b"\0", pos)
    return data[pos:end], end + 1


def _edit_text(data):
    try:
        nbits = data[2] >> 3
        pos = 2 + (5 + 4 * nbits + 7) // 8
        flags = data[pos], data[pos + 1]
        pos += 2
        has_text, has_color, has_max, has_font, has_class = flags[0] >> 7 & 1, flags[0] >> 2 & 1, flags[0] >> 1 & 1, flags[0] & 1, flags[1] >> 7 & 1
        if has_font:
            pos += 2
        if has_class:
            _, pos = _cstr(data, pos)
        if has_font or has_class:
            pos += 2
        if has_color:
            pos += 4
        if has_max:
            pos += 2
        if flags[1] >> 5 & 1:
            pos += 9
        variable, pos = _cstr(data, pos)
        text = _cstr(data, pos)[0].decode("utf-8", "replace") if has_text else None
        lowered = (text or "").casefold()
        # second flag byte: HasFontClass 0x80, AutoSize 0x40, HasLayout 0x20, NotSelectable 0x10, Border 0x08, WasStatic 0x04, HTML 0x02, UseOutlines 0x01
        return {"flags": "0x%02x 0x%02x" % flags, "html": bool(flags[1] & 0x02), "use_outlines": bool(flags[1] & 0x01), "variable_name": variable.decode("latin-1"),
                "initial_text": text, "has_link_like_text": any(word in lowered for word in ("<a ", "href", "asfunction:", "<img", "javascript:", "http:", "https:"))}
    except (IndexError, ValueError, struct.error):
        return {"flags": None, "malformed": True}


def inspect_swf(fonts, raw, corpus_codes, supplementary=0):
    record = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    pin = fonts.FONT_PINNED_EXCEPTIONS.get(record["sha256"])
    for label, use in (("proof_general", None), ("proof_pinned", pin)):
        if label == "proof_pinned" and pin is None:
            record[label] = None
            continue
        try:
            result = fonts.font_swf_proof(raw, use)
            record[label] = {"admissible": True, "tags_total": result["tags_total"], "tag_counts": result["tag_counts"], "font_tags": result["font_tags"]}
        except fonts.FontError as exc:
            record[label] = {"admissible": False, "reason": exc.code}
    library = {"state": "REFUSED", "reason": "BODY_LIMIT", "container": None, "tags": 0, "fonts": [], "font_related_tags": {}, "gaps": []}
    classes, edits, inflated = {}, [], None
    body = bounded_body(fonts, raw)   # one bounded inflation; nothing below inflates again
    if body is not None:
        try:
            library = fonts.parse_library(raw, [fonts.MAX_TOTAL_BODY], [fonts.MAX_TOTAL_CODES])
        except fonts.FontError as exc:
            library = dict(library, reason=exc.code)
        inflated = len(body)
        try:
            pos = (5 + 4 * (body[0] >> 3) + 7) // 8 + 4
            edits = edit_texts(body, pos)
            walk = pos
            while walk + 2 <= len(body):
                head = struct.unpack_from("<H", body, walk)[0]
                walk += 2
                code, length = head >> 6, head & 63
                if length == 63:
                    if walk + 4 > len(body):
                        break
                    length = struct.unpack_from("<I", body, walk)[0]
                    walk += 4
                name = TAG_NAMES.get(code, "tag%d" % code)
                classes[name] = classes.get(name, 0) + 1
                walk += length
                if code == 0:
                    break
        except (IndexError, struct.error):
            record["walk_error"] = True
    else:
        record["walk_error"] = "BODY_LIMIT"
    record["library_state"], record["container"] = library["state"], library["container"]
    record["tags_total"] = library["tags"]
    record["font_related_tags"] = library["font_related_tags"]
    record["inflated_bytes"], record["tag_classes"], record["edit_texts"] = inflated, classes, edits
    entries = []
    for font in library["fonts"]:
        codes = font.get("codes")
        row = {"tag": font["tag"], "family": font["family"], "kind": font["kind"], "glyphs": font["glyphs"], "codes": len(codes) if codes is not None else None}
        if codes is not None and (corpus_codes or supplementary):
            lacking = sorted(corpus_codes - set(codes))
            row["corpus_missing_count"] = len(lacking) + supplementary
            row["corpus_missing_sample"] = ["U+%04X" % c for c in lacking[:64]]
            row["corpus_supplementary_missing"] = supplementary
        entries.append(row)
    record["fonts"] = entries
    return record


def corpus_codepoints(rows):
    """(UCS-2 code points, distinct code points above U+FFFF, listed files) of the corpus files."""
    codes, supplementary, listed = set(), set(), []
    for row in rows:
        raw = checked_file(row.get("path"), CORPUS_FILE_LIMIT)
        digest = hashlib.sha256(raw).hexdigest()
        if row.get("sha256") not in (None, digest):
            raise InspectError("CORPUS_HASH")
        if raw.startswith(b"\xff\xfe"):
            text = raw[2:].decode("utf-16-le", "replace")
        else:
            text = raw.decode("utf-8-sig", "replace")
        for ch in set(text):
            value = ord(ch)
            if value < 0x20 or 0xD800 <= value <= 0xDFFF:
                continue
            (supplementary if value > 0xFFFF else codes).add(value)
        listed.append({"sha256": digest, "bytes": len(raw)})
    return codes, supplementary, listed


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while block := stream.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def inspect_archive(fonts, item, work, corpus_codes, supplementary):
    """The `.swf`, `.gfx` and fontconfig members of one listed archive, read through the toolkit's bounded container reader into `work` (inside the run folder)."""
    path, st = check_path(item.get("path"), "file")
    if st.st_size > ARCHIVE_LIMIT:
        raise InspectError("ARCHIVE_LIMIT")
    first = file_sha256(path)
    if item.get("sha256") not in (None, first):
        raise InspectError("ARCHIVE_HASH")
    modops = _modops()
    exe = None
    if path.suffix.lower() != ".zip":   # a 7z or rar archive needs 7-Zip: resolve the configured or the managed copy ONCE, never download or install one, and use exactly that
        try:
            exe = modops.ensure_seven_zip(allow_bootstrap=False)
        except modops.ModopsError as exc:
            raise InspectError("ARCHIVE_" + str(exc.code)) from None
    supply = modops.toolkit_sibling("autonomy_supply")
    limits = modops.ni_default_limits()
    try:
        kind, entries = supply.list_archive(path, limits, work, seven_zip=exe)
    except modops.ModopsError as exc:
        raise InspectError("ARCHIVE_" + str(exc.code)) from None
    except OSError:   # the archive or the resolved 7-Zip could not be opened or started (7-Zip vanished): a refusal, never a second resolution
        raise InspectError("ARCHIVE_UNREADABLE") from None
    wanted = [(parts, size) for parts, size in entries if size is not None and (parts[-1].casefold().endswith((".swf", ".gfx")) or
                                                                                 re.fullmatch(r"fontconfig[^/]*\.txt", parts[-1].casefold()))]
    if len(wanted) > MAX_ARCHIVE_MEMBERS:
        raise InspectError("TOO_MANY_MEMBERS")
    out = {"sha256": first, "bytes": st.st_size, "members_total": len(entries), "files": [], "fontconfigs": []}
    for parts, size in wanted:
        if size > FILE_LIMIT:
            out["files"].append({"name": "/".join(parts), "refused": "FILE_LIMIT", "bytes": size})
            continue
        with tempfile.TemporaryDirectory(dir=work, prefix="member-") as temp:
            try:
                target, _ = supply._extract_member(path, kind, parts, size, Path(temp), limits, work, seven_zip=exe)
            except modops.ModopsError as exc:
                raise InspectError("ARCHIVE_" + str(exc.code)) from None
            except OSError:
                raise InspectError("ARCHIVE_UNREADABLE") from None
            raw = target.read_bytes()
        name = "/".join(parts)
        if parts[-1].casefold().endswith(".txt"):
            text = fonts.decode_config(raw)
            out["fontconfigs"].append({"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                                       "fontlib_targets": sorted(fonts.fontlib_targets(text)) if text is not None else None})
        else:
            report = inspect_swf(fonts, raw, corpus_codes, supplementary)
            report["name"] = name
            out["files"].append(report)
    if file_sha256(path) != first:   # the reported hash must be that of the bytes the members were read from
        raise InspectError("ARCHIVE_CHANGED_WHILE_READ")
    return out


def run(input_path, out_dir):
    fonts = _coverage()
    spec = json.loads(checked_file(str(input_path), 1 << 20).decode("utf-8"))
    if not isinstance(spec, dict) or spec.get("schema") != SCHEMA or not isinstance(spec.get("libraries"), list):
        raise InspectError("INPUT_SHAPE")
    out_dir = Path(out_dir)
    if not re.fullmatch(r"[A-Za-z]:[\\/].+", str(out_dir)):
        raise InspectError("OUT_NOT_LOCAL_DRIVE")
    check_path(str(out_dir.parent), "folder")   # a plain existing folder, not inside the toolkit or below a downloads folder
    corpus_codes, supplementary_codes, corpus_listed = corpus_codepoints(spec.get("corpus") or [])
    supplementary = len(supplementary_codes)
    out = {"schema": REPORT_SCHEMA, "authorizes": False, "corpus": corpus_listed, "corpus_codepoints": len(corpus_codes), "corpus_supplementary_count": supplementary,
           "corpus_supplementary_sample": ["U+%04X" % c for c in sorted(supplementary_codes)[:64]], "libraries": []}
    out_dir.mkdir(parents=False, exist_ok=False)   # a new folder: create-only
    total = 0
    for library in spec["libraries"]:
        entry = {"id": str(library.get("id"))[:80], "files": [], "archives": [], "fontconfig": None}
        for item in library.get("files") or []:
            total += 1
            if total > MAX_FILES:
                raise InspectError("TOO_MANY_FILES")
            raw = checked_file(item.get("path"), FILE_LIMIT)
            if item.get("sha256") not in (None, hashlib.sha256(raw).hexdigest()):
                raise InspectError("FILE_HASH")
            report = inspect_swf(fonts, raw, corpus_codes, supplementary)
            report["name"] = Path(item["path"]).name
            entry["files"].append(report)
        for item in library.get("archives") or []:
            work = out_dir / "work"
            work.mkdir(exist_ok=True)
            entry["archives"].append(inspect_archive(fonts, item, work, corpus_codes, supplementary))
        config = library.get("fontconfig")
        if config:
            raw = checked_file(config.get("path"), 1 << 20)
            digest = hashlib.sha256(raw).hexdigest()
            text = fonts.decode_config(raw)
            entry["fontconfig"] = {"sha256": digest, "bytes": len(raw), "matches_given": config.get("sha256") in (None, digest),
                                   "fontlib_targets": sorted(fonts.fontlib_targets(text)) if text is not None else None}
        out["libraries"].append(entry)
    data = (json.dumps(out, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")
    with open(out_dir / "report.json", "xb") as stream:
        stream.write(data)
    work = out_dir / "work"
    if work.is_dir():
        os.rmdir(work)   # the extraction folder is empty again; a non-empty one stays and is visible
    return hashlib.sha256(data).hexdigest(), out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only offline inspector of font-library SWF candidates (G4FA).")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    try:
        digest, report = run(args.input, args.out_dir)
    except InspectError as exc:
        print("REFUSED:" + str(exc))
        return 1
    print("REPORT_SHA256=" + digest)
    print("LIBRARIES=%d FILES=%d" % (len(report["libraries"]), sum(len(l["files"]) for l in report["libraries"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
