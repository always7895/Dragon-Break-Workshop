"""Conservative, reversible ESL FormID compaction for supported TES4 layouts.

This is intentionally NOT an xEdit replacement. Unknown record or subrecord
types, VMAD fragments and any uncertain external reference REFUSE compaction.
Only an explicitly proven old->new map is applied to record FormIDs, listed
reference subrecords and FormID-bearing GRUP labels. No heuristic byte search.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import struct
import tempfile
import zlib
from pathlib import Path

from modops_conflicts import read_tes4
from modops_stability import LIGHT_FLAG, scan_formids, eligibility
from modops_shared import atomic_replace_bytes

COMPRESSED = 0x00040000
FORMS_IN_GROUP_LABEL = frozenset((1, 6, 7, 8, 9, 10))
TEXT_SUFFIXES = frozenset((".ini", ".json", ".toml", ".txt", ".yaml",
                           ".yml", ".xml", ".psc"))
MAX_RECORD = 128 << 20
# Tags listed below are the COMPLETE supported layout per record type.
# P: single four-byte FormID; A: contiguous array of four-byte FormIDs;
# E: FormID at offset 0 of an eight-byte XESP payload; O: no FormID.
LAYOUTS = {
    b"FLST": {b"EDID": "O", b"FULL": "O", b"LNAM": "P"},
    b"KYWD": {b"EDID": "O", b"CNAM": "O", b"TNAM": "O"},
    b"STAT": {b"EDID": "O", b"OBND": "O", b"MODL": "O",
              b"MODT": "O", b"MODS": "U", b"WNAM": "P"},
    b"MISC": {b"EDID": "O", b"FULL": "O", b"OBND": "O", b"MODL": "O",
              b"DATA": "O", b"KSIZ": "O", b"KWDA": "A", b"CNAM": "P"},
    b"REFR": {b"EDID": "O", b"NAME": "P", b"DATA": "O", b"XSCL": "O",
              b"XOWN": "P", b"XESP": "E", b"XLCM": "O", b"XMRK": "O"},
    b"CELL": {b"EDID": "O", b"FULL": "O", b"DATA": "O", b"XCLW": "O",
              b"XOWN": "P", b"XCCM": "P", b"LTMP": "P", b"XCLR": "A"},
}
SUPPORTED_RECORDS = tuple(k.decode("ascii") for k in LAYOUTS)


class CompactSkip(ValueError):
    def __init__(self, reason, detail=""):
        self.reason, self.detail = reason, detail
        super().__init__(reason + (": " + detail if detail else ""))


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def hedr_version(path):
    """Dedicated header-only HEDR query; keeps scan_formids API unchanged."""
    with Path(path).open("rb") as f:
        meta = read_tes4(f, Path(path).stat().st_size)
    return meta["version"] or 0


def allocation(info):
    ids = info["new_ids"]
    if len(set(ids)) != len(ids):
        raise CompactSkip("DUPLICATE_NEW_FORMID")
    reserved = set(value for value in ids if 0 <= value <= 0xFFF)
    # ESL IDs 0x001..0x7FF require HEDR >=1.71. Never allocate 0x000.
    version = float(info.get("hedr_version") or 0)
    needs = sum(old > 0xfff for old in ids)
    high_free = [i for i in range(0x800, 0x1000) if i not in reserved]
    if needs > len(high_free) and version < 1.71 - 1e-5:
        raise CompactSkip("FORM_VERSION_TOO_OLD_FOR_LOW_ESL_IDS")
    lower = [i for i in range(1, 0x800) if i not in reserved] if version >= 1.71 - 1e-5 else []
    free = iter(high_free + lower)
    own_index = len(info["masters"])
    changed = {}
    for old in ids:
        if old > 0xFFF:
            try:
                obj = next(free)
            except StopIteration as exc:
                raise CompactSkip("NO_ESL_SLOTS") from exc
            changed[(own_index << 24) | old] = (own_index << 24) | obj
    if not changed:
        raise CompactSkip("ALREADY_ELIGIBLE")
    return changed


def _subrecords(body, kind, mapping):
    layout = LAYOUTS.get(kind)
    if layout is None:
        raise CompactSkip("UNSUPPORTED_RECORD", kind.decode("ascii", "replace"))
    output = bytearray(body)
    pos = 0
    big = None
    count = 0
    while pos < len(body):
        if pos + 6 > len(body):
            raise CompactSkip("BAD_SUBRECORD", "truncated header")
        sub, size = struct.unpack_from("<4sH", body, pos)
        if sub == b"XXXX":
            if size != 4 or big is not None or pos + 10 > len(body):
                raise CompactSkip("BAD_SUBRECORD", "invalid XXXX extension")
            big = struct.unpack_from("<I", body, pos + 6)[0]
            pos += 10
            continue
        if big is not None:
            size, big = big, None
        end = pos + 6 + size
        if end > len(body):
            raise CompactSkip("BAD_SUBRECORD", "payload outside record")
        method = layout.get(sub)
        if method is None:
            raise CompactSkip("UNSUPPORTED_RECORD", kind.decode("ascii", "replace")
                              + "/" + sub.decode("ascii", "replace"))
        payload_at = pos + 6
        if method in ("P", "E"):
            length = 4 if method == "P" else 8
            if size != length:
                raise CompactSkip("BAD_REFERENCE_LAYOUT", kind.decode() + "/" + sub.decode())
            offsets = (0,)
        elif method == "A":
            if size % 4:
                raise CompactSkip("BAD_REFERENCE_LAYOUT", "FormID array length")
            offsets = range(0, size, 4)
        elif method == "O":
            offsets = ()
        elif method == "U":
            # STAT/MODS alternate texture fields embed TXST FormIDs in a
            # variable layout. No safe parser has been proven here.
            raise CompactSkip("UNSUPPORTED_REFERENCE_LAYOUT",
                              kind.decode() + "/" + sub.decode())
        else:
            raise CompactSkip("UNSUPPORTED_LAYOUT", str(method))
        for offset in offsets:
            address = payload_at + offset
            old = struct.unpack_from("<I", body, address)[0]
            if old in mapping:
                struct.pack_into("<I", output, address, mapping[old])
        count += 1
        pos = end
    if big is not None:
        raise CompactSkip("BAD_SUBRECORD", "dangling XXXX extension")
    return bytes(output), count


def transform(data, mapping, *, light):
    """Build a full TES4 tree with correct zlib and nested GRUP lengths."""
    if len(data) < 24 or data[:4] != b"TES4":
        raise CompactSkip("INVALID_TES4")
    try:
        meta = read_tes4(io.BytesIO(data), len(data))
    except (ValueError, struct.error) as exc:
        raise CompactSkip("INVALID_TES4", str(exc)) from exc
    start = meta["start"]
    tes4 = bytearray(data[:start])
    flags = struct.unpack_from("<I", tes4, 8)[0]
    struct.pack_into("<I", tes4, 8, (flags | LIGHT_FLAG) if light else flags & ~LIGHT_FLAG)
    counts = {"records": 0, "subrecords": 0, "compressed": 0, "groups": 0}

    def tree(at, end, depth=0):
        if depth > 64:
            raise CompactSkip("UNSUPPORTED_RECORD", "GRUP depth")
        built = []
        while at < end:
            if at + 24 > end:
                raise CompactSkip("BAD_RECORD", "truncated header")
            hdr = bytearray(data[at:at + 24])
            kind, length = struct.unpack_from("<4sI", hdr)
            if kind == b"GRUP":
                if length < 24 or at + length > end:
                    raise CompactSkip("BAD_GROUP")
                group_type = struct.unpack_from("<i", hdr, 12)[0]
                content = tree(at + 24, at + length, depth + 1)
                if group_type in FORMS_IN_GROUP_LABEL:
                    old = struct.unpack_from("<I", hdr, 8)[0]
                    if old in mapping:
                        struct.pack_into("<I", hdr, 8, mapping[old])
                elif group_type not in (0, 2, 3, 4, 5):
                    raise CompactSkip("UNSUPPORTED_GROUP", str(group_type))
                struct.pack_into("<I", hdr, 4, len(content) + 24)
                built.append(bytes(hdr) + content)
                counts["groups"] += 1
                at += length
                continue
            last = at + 24 + length
            if last > end:
                raise CompactSkip("BAD_RECORD", "record size exceeds group")
            flags, formid = struct.unpack_from("<II", hdr, 8)
            body = data[at + 24:last]
            if flags & COMPRESSED:
                if len(body) < 4:
                    raise CompactSkip("BAD_COMPRESSED_RECORD", "missing declared size")
                declared = struct.unpack_from("<I", body)[0]
                if declared > MAX_RECORD:
                    raise CompactSkip("BAD_COMPRESSED_RECORD", "oversized")
                try:
                    z = zlib.decompressobj()
                    unpacked = z.decompress(body[4:], declared + 1) + z.flush()
                except zlib.error as exc:
                    raise CompactSkip("BAD_COMPRESSED_RECORD", str(exc)) from exc
                if not z.eof or z.unused_data or len(unpacked) != declared:
                    raise CompactSkip("BAD_COMPRESSED_RECORD", "declared size mismatch")
                body = unpacked
            new_body, n = _subrecords(body, kind, mapping)
            counts["subrecords"] += n
            if flags & COMPRESSED:
                new_body = struct.pack("<I", len(new_body)) + zlib.compress(new_body)
                counts["compressed"] += 1
            if formid in mapping:
                struct.pack_into("<I", hdr, 12, mapping[formid])
            struct.pack_into("<I", hdr, 4, len(new_body))
            built.append(bytes(hdr) + new_body)
            counts["records"] += 1
            at = last
        if at != end:
            raise CompactSkip("BAD_RECORD", "group not consumed")
        return b"".join(built)

    return bytes(tes4) + tree(start, len(data)), counts


def logical_structure(data):
    """Compare all non-reference bytes after reversing; normalize zlib encoding."""
    if len(data) < 24:
        raise CompactSkip("BAD_RECORD")
    with io.BytesIO(data) as f:
        meta = read_tes4(f, len(data))
    header = bytearray(data[:meta["start"]])
    struct.pack_into("<I", header, 8, struct.unpack_from("<I", header, 8)[0] & ~LIGHT_FLAG)
    out = [bytes(header)]

    def each(at, end):
        while at < end:
            hdr = bytearray(data[at:at + 24])
            typ, n = struct.unpack_from("<4sI", hdr)
            if typ == b"GRUP":
                out.append((b"GRUP", hdr[8:24]))
                each(at + 24, at + n)
                at += n
            else:
                flags = struct.unpack_from("<I", hdr, 8)[0]
                raw = data[at + 24:at + 24 + n]
                if flags & COMPRESSED:
                    raw = zlib.decompress(raw[4:])
                out.append((typ, bytes(hdr[8:24]), raw))
                at += 24 + n
    each(meta["start"], len(data))
    return out


def verify_no_high_own_formids(candidate):
    """PC7 independent read-only enumeration of OWN record and reference IDs.

    This does not use the transform function or its reverse map.
    """
    from modops_conflicts import iter_records, iter_subrecords, read_tes4
    stream = io.BytesIO(candidate)
    info = read_tes4(stream, len(candidate))
    own = len(info["masters"])
    fields = {
        b"FLST": {b"LNAM": "P"},
        b"MISC": {b"KWDA": "A", b"CNAM": "P"},
        b"REFR": {b"NAME": "P", b"XOWN": "P", b"XESP": "E"},
        b"STAT": {b"WNAM": "P"},
        b"CELL": {b"XOWN": "P", b"XCCM": "P", b"LTMP": "P", b"XCLR": "A"},
    }
    for at, kind, flags, formid, end, _ in iter_records(stream, len(candidate), info["start"]):
        if formid and formid >> 24 == own and formid & 0xffffff > 0xfff:
            raise CompactSkip("VERIFY_OWN_FORMID_HIGH", f"record {kind!r} at {at}")
        body = candidate[at + 24:end]
        if flags & COMPRESSED:
            if len(body) < 4:
                raise CompactSkip("VERIFY_UNPACK_FAILED")
            declared = struct.unpack_from("<I", body)[0]
            if declared > MAX_RECORD:
                raise CompactSkip("VERIFY_UNPACK_FAILED")
            try:
                body = zlib.decompress(body[4:])
            except zlib.error as exc:
                raise CompactSkip("VERIFY_UNPACK_FAILED", str(exc)) from exc
            if len(body) != declared:
                raise CompactSkip("VERIFY_UNPACK_FAILED")
        for tag, payload in iter_subrecords(body):
            layout = fields.get(kind, {}).get(tag)
            if layout is None:
                continue
            minimum = 8 if layout == "E" else 4
            if len(payload) < minimum or (layout == "P" and len(payload) != 4) or (
                    layout == "A" and len(payload) % 4 != 0):
                raise CompactSkip("VERIFY_REFERENCE_LAYOUT", repr(tag))
            steps = range(0,len(payload),4) if layout == "A" else (0,)
            for offset in steps:
                ref = struct.unpack_from("<I", payload, offset)[0]
                if ref >> 24 == own and ref & 0xffffff > 0xfff:
                    raise CompactSkip("VERIFY_OWN_FORMID_HIGH",
                                      f"{kind.decode('ascii')}/{tag.decode('ascii')}")
    return True


def validate_rewrite(original, rewritten, mapping, stats):
    from modops_stability import scan_formids, eligibility
    with tempfile.TemporaryDirectory(prefix="modops-compact-verify-") as folder:
        target = Path(folder) / "Proposed.esp"
        target.write_bytes(rewritten)
        info = scan_formids(target)
        okay, reason = eligibility(info)
        if reason != "ALREADY_LIGHT" or any(i > 0xFFF for i in info["new_ids"]):
            raise CompactSkip("VERIFY_ELIGIBILITY", reason)
    verify_no_high_own_formids(rewritten)
    restored, reverse_stats = transform(rewritten, {v: k for k, v in mapping.items()}, light=False)
    if stats != reverse_stats or logical_structure(original) != logical_structure(restored):
        raise CompactSkip("VERIFY_REVERSE_MISMATCH")
    return True


MEDIA_SUFFIXES = {".dds", ".nif", ".tri", ".wav", ".xwm", ".fuz",
                  ".lip", ".bik", ".hkx", ".png", ".jpg", ".jpeg",
                  ".bmp", ".mp3", ".ogg", ".mp4"}
PLUGIN_SUFFIXES = {".esp", ".esm", ".esl"}


def _name_hit(blob, name):
    """ASCII/UTF-8 and UTF-16LE plugin filename in any textual/binary data."""
    try:
        return bool(re.search(re.escape(name.encode("utf-8")), blob, re.I)
                    or re.search(re.escape(name.encode("utf-16le")), blob, re.I))
    except (UnicodeError, ValueError):
        return True  # unable to prove absence


def external_blocker(ctx, path, provider, active_mods=None):
    """PC1: fail-closed filename-only scan of loose files and BSA/BA2 members.

    The target's own ESP is excluded. Any other enabled file containing the
    name in ASCII (case-insensitive) or UTF-16LE blocks compaction, regardless
    of how an ID is formatted. Unsupported archives also block compaction.
    """
    from modops_archive_refs import archive_reference
    from modops_conflicts import ordered_mods
    target = path.name.casefold()
    if not path.parent.is_dir():
        return "NO_PROVIDER"
    if provider.casefold() == "generated" or any(
            (path.parent / marker).exists() or (path.parent / marker).is_symlink()
            for marker in
            (".modops-synthesis.json", ".modops-cht-fill.json",
             ".modops-generate.json", ".modops-grass.json",
             ".modops-autogen.json")):
        return "GENERATED_OUTPUT"
    if active_mods is None:
        active_mods = ordered_mods(ctx.profile_dir)
    folders = [Path(ctx.mo2) / "mods" / provider]
    folders += [Path(ctx.mo2) / "mods" / mod for mod in active_mods
                if mod.casefold() != provider.casefold()]
    folders.append(Path(ctx.mo2) / "overwrite")
    if getattr(ctx, "game", None):
        folders.append(Path(ctx.game) / "Data")
    excluded = {".esp", ".esm", ".esl", ".dds", ".nif", ".tri", ".wav",
                ".xwm", ".fuz", ".lip", ".bik", ".hkx", ".png"}
    needle = target.encode("utf-8")
    wide = target.encode("utf-16le")
    seen = set()
    for root in folders:
        if not root.is_dir():
            continue
        try:
            paths = root.rglob("*")
            for file in paths:
                if file.is_symlink():
                    return "EXTERNAL_LINK_UNVERIFIED"
                if not file.is_file() or file == path:
                    continue
                canonical = str(file).casefold()
                if canonical in seen:
                    continue
                seen.add(canonical)
                rel = file.relative_to(root).as_posix().casefold()
                if "facegendata" in rel and target in rel:
                    return "FACEGEN"
                if rel.startswith("sound/voice/") and "/" + target + "/" in "/" + rel + "/":
                    return "VOICE_FILES"
                if file.suffix.casefold() == ".seq" and file.stem.casefold() == path.stem.casefold():
                    return "SEQ_FILE"
                if file.suffix.casefold() in (".bsa", ".ba2"):
                    reason = archive_reference(file, target)
                    if reason:
                        return reason
                    continue
                if file.suffix.casefold() in excluded:
                    continue
                # ModOps' own receipts are not runtime references.
                if file.name.startswith(".modops-") or ".modops-compact" in file.parts:
                    continue
                if target in rel:
                    return "PATH_FILENAME_REFERENCE"
                if file.stat().st_size > MAX_RECORD:
                    return "CONFIG_UNREADABLE"
                raw = file.read_bytes()
                if needle in raw.lower() or wide in raw.lower():
                    return ("PEX_GETFORMFROMFILE" if file.suffix.casefold() == ".pex"
                            else "DLL_PLUGIN_REFERENCE" if file.suffix.casefold() == ".dll"
                            else "CONFIG_FORMID_REFERENCE")
        except (OSError, ValueError, UnicodeError):
            return "CONFIG_UNREADABLE"
    return None



def has_cht_translation(ctx, provider):
    """A translated winning copy may replace a compacted original."""
    import modops
    try:
        catalog = modops.load_json(ctx.catalogue)
    except (OSError, ValueError):
        return True  # unknown metadata => refuse
    rows = catalog.get("entries", ())
    key = provider.casefold()
    if any(str(e.get("name", "")).casefold() == key and e.get("cht")
           for e in rows if isinstance(e, dict)):
        return True
    return any(e.get("category") == "Translation" and any(
        str(ref).casefold() == key
        for field in ("requires","patch_for") for ref in e.get(field,()))
        for e in rows if isinstance(e,dict))



def preview_one(ctx, name, *, provider, dependents=(), reference_index=None):
    """Prove a specific installed conversion without any installed-file writes."""
    path = ctx.mo2 / "mods" / provider / name
    if not path.is_file() or path.is_symlink() or path.suffix.casefold() != ".esp":
        return False, "NOT_REGULAR_ESP"
    if dependents:
        return False, "HAS_ACTIVE_DEPENDENTS"
    try:
        info = scan_formids(path)
        info["hedr_version"] = hedr_version(path)
        good, reason = eligibility(info)
        if good or reason != "NEW_FORMID_OUT_OF_RANGE":
            return False, reason
        if ctx.catalogue.is_file() and has_cht_translation(ctx, provider):
            return False, "CHT_TRANSLATION_DEPENDENCY"
        blocker = (external_blocker(ctx, path, provider) if reference_index is None
                   else reference_index["hits"].get(name.casefold()))
        if blocker:
            return False, blocker
        from modops_saverefs import save_blocker
        explicit = {str(value).casefold() for value in
                    getattr(ctx, "compact_plugins", ())}
        saved = save_blocker(ctx, name, owner_override=name.casefold() in explicit,
                             inventory=reference_index["saves"] if reference_index else None,
                             all_profiles=True)
        if saved:
            return False, saved
        original = path.read_bytes()
        mapping = allocation(info)
        proposed, stats = transform(original, mapping, light=True)
        validate_rewrite(original, proposed, mapping, stats)
        return True, "PROVEN_COMPACTABLE"
    except (CompactSkip, OSError, ValueError, struct.error) as exc:
        return False, exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED"


def all_dependents(ctx, entries=()):
    """PC5: include inactive installed masters plus planned catalogue edges.

    Unknown TES4 headers fail closed rather than concluding no dependents.
    """
    from modops_conflicts import read_tes4
    deps = {}
    roots = [Path(ctx.mo2) / "mods", Path(ctx.mo2) / "overwrite"]
    inventory = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.casefold() in (".esp", ".esm", ".esl"):
                inventory.append(path)
    for path in inventory:
        try:
            with path.open("rb") as stream:
                header = read_tes4(stream, path.stat().st_size)
        except (OSError, ValueError, struct.error):
            raise CompactSkip("DEPENDENCY_SCAN_UNVERIFIED", str(path))
        for master in header["masters"]:
            deps.setdefault(master.casefold(), set()).add(path.name)
    rows = [e for e in entries if isinstance(e, dict)]
    for child in rows:
        for parent in rows:
            if child is parent:
                continue
            targets = set(str(x).casefold() for field in ("requires", "patch_for")
                          for x in child.get(field, ()))
            if str(parent.get("name", "")).casefold() in targets:
                for plugin in parent.get("plugins", ()):
                    deps.setdefault(plugin.casefold(), set()).add(
                        str(child.get("name", "pending entry")))
    return deps


def budget_compaction_projection(ctx, entries):
    """Read-only PC4/5: never project compaction without explicit permission.

    Pending new downloads/replacements and a newly proposed patch must not
    be credited as verified installed forms.
    """
    if not bool(getattr(ctx, "compact", False)):
        return []
    try:
        depends = all_dependents(ctx, entries)
    except CompactSkip:
        return []
    import modops
    candidates, seen = [], set()
    for row in entries:
        if not isinstance(row, dict) or not row.get("enabled", True):
            continue
        owner = row.get("name")
        if not isinstance(owner, str):
            continue
        try:
            if modops.requires_install(ctx, row):
                continue  # installed bytes will be replaced in this run
        except (OSError, ValueError):
            continue
        for plugin in row.get("plugins", []):
            key = plugin.casefold()
            if key in seen:
                continue
            seen.add(key)
            if key in depends:
                continue
            okay, reason = preview_one(ctx, plugin, provider=owner,
                                       dependents=depends.get(key, ()))
            if okay:
                candidates.append(plugin)
    return candidates



def archive_receipt(directory, name):
    """Retain verified old map/original in a dated local audit folder."""
    import datetime as dt
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dest = directory / ("restored-" + stamp)
    dest.mkdir(parents=True, exist_ok=False)
    moved = []
    for suffix in (".orig", ".json"):
        source = directory / (name + suffix)
        if source.exists():
            destination = dest / source.name
            os.replace(source, destination)
            moved.append(str(destination))
    return {"archive": str(dest), "files": moved}


def compact_one(ctx, name, *, provider, dependents=(), allow=True,
                verifier=validate_rewrite, reference_index=None):
    """Atomic, receipt-bearing compaction of one proven safe plugin."""
    path = ctx.mo2 / "mods" / provider / name
    if not allow:
        return {"plugin": name, "mod": provider, "status": "SKIPPED",
                "reason": "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"}
    if path.suffix.lower() != ".esp" or not path.is_file() or path.is_symlink():
        return {"plugin": name, "mod": provider, "status": "SKIPPED",
                "reason": "NOT_REGULAR_ESP"}
    receipt_dir = path.parent / ".modops-compact"
    original_file = receipt_dir / (name + ".orig")
    receipt = receipt_dir / (name + ".json")
    data = path.read_bytes()
    before_hash = digest(data)
    if receipt.exists() or original_file.exists():
        try:
            previous = json.loads(receipt.read_text(encoding="utf-8"))
            if (previous.get("target_sha256") == before_hash and
                    original_file.is_file() and
                    digest(original_file.read_bytes()) == previous.get("source_sha256")):
                return {"plugin": name, "mod": provider, "status": "ALREADY_COMPACTED",
                        "source_sha256": previous["source_sha256"]}
            if (previous.get("source_sha256") == before_hash and
                    original_file.is_file() and
                    digest(original_file.read_bytes()) == before_hash):
                archive_receipt(receipt_dir, name)  # snapshot restored original
        except (OSError, ValueError):
            pass
        if receipt.exists() or original_file.exists():
            return {"plugin": name, "mod": provider, "status": "SKIPPED",
                    "reason": "RECEIPT_CONFLICT"}
    try:
        info = scan_formids(path)
        info["hedr_version"] = hedr_version(path)
        eligible, reason = eligibility(info)
        if eligible or reason != "NEW_FORMID_OUT_OF_RANGE":
            raise CompactSkip(reason if not eligible else "ALREADY_ELIGIBLE")
        if info["new_records"] >= 4096:
            raise CompactSkip("TOO_MANY_NEW_RECORDS")
        if dependents:
            raise CompactSkip("HAS_ACTIVE_DEPENDENTS", ", ".join(dependents))
        if info.get("flags", 0) & 1:
            raise CompactSkip("ESM_MASTER")
        if ctx.catalogue.is_file() and has_cht_translation(ctx, provider):
            raise CompactSkip("CHT_TRANSLATION_DEPENDENCY")
        blocked = (external_blocker(ctx, path, provider) if reference_index is None
                   else reference_index["hits"].get(name.casefold()))
        if blocked:
            raise CompactSkip(blocked)
        from modops_saverefs import save_blocker
        explicit = {str(value).casefold() for value in
                    getattr(ctx, "compact_plugins", ())}
        save_reason = save_blocker(ctx, name,
                                   owner_override=name.casefold() in explicit,
                                   inventory=reference_index["saves"] if reference_index else None,
                                   all_profiles=True)
        if save_reason:
            raise CompactSkip(save_reason)
        mapping = allocation(info)
        candidate, stats = transform(data, mapping, light=True)
        verifier(data, candidate, mapping, stats)
    except (CompactSkip, OSError, ValueError, struct.error) as exc:
        return {"plugin": name, "mod": provider, "status": "SKIPPED",
                "reason": exc.reason if isinstance(exc, CompactSkip) else "VERIFY_FAILED",
                "detail": str(exc)}
    receipt_dir.mkdir(exist_ok=True)
    info = {"schema": "modops.compact.v1", "plugin": name, "provider": provider,
            "source_sha256": before_hash, "target_sha256": digest(candidate),
            "formids": {f"{k:08X}": f"{v:08X}" for k, v in mapping.items()},
            "counts": stats}
    temp = path.with_name(path.name + ".modops-compact-tmp")
    if temp.exists():
        return {"plugin": name, "mod": provider, "status": "SKIPPED",
                "reason": "TEMP_FILE_EXISTS"}
    installed = False
    try:
        temp.write_bytes(candidate)
        atomic_replace_bytes(original_file, data, make_parents=True)
        os.replace(temp, path)
        installed = True
        atomic_replace_bytes(receipt, (json.dumps(info, indent=2) + "\n").encode(),
                             make_parents=True)
    except BaseException:
        if installed:
            atomic_replace_bytes(path, data, make_parents=False)
        original_file.unlink(missing_ok=True)
        receipt.unlink(missing_ok=True)
        raise
    finally:
        temp.unlink(missing_ok=True)
    return {"plugin": name, "mod": provider, "status": "COMPACTED",
            "new_records": len(mapping), "source_sha256": before_hash,
            "target_sha256": info["target_sha256"]}


def restore_compacted(path):
    path = Path(path)
    directory = path.parent / ".modops-compact"
    saved = directory / (path.name + ".orig")
    receipt = directory / (path.name + ".json")
    if not saved.is_file() or not receipt.is_file():
        raise CompactSkip("RESTORE_NO_RECEIPT")
    meta = json.loads(receipt.read_text(encoding="utf-8"))
    source = saved.read_bytes()
    if digest(source) != meta.get("source_sha256"):
        raise CompactSkip("RESTORE_ORIGINAL_HASH_MISMATCH")
    if digest(path.read_bytes()) != meta.get("target_sha256"):
        raise CompactSkip("RESTORE_MODIFIED_PLUGIN")
    atomic_replace_bytes(path, source, make_parents=False)
    archived = archive_receipt(directory, path.name)
    return {"status": "RESTORED", "plugin": path.name,
            "source_sha256": meta["source_sha256"],
            "archived": archived["archive"]}


def compact_capacity(ctx, candidates, *, allow=False, reference_index=None):
    """Result rows are audit-friendly even when all candidates skip."""
    compacted, skipped = [], []
    for c in candidates:
        if c.get("reason") != "NEW_FORMID_OUT_OF_RANGE":
            continue
        result = compact_one(ctx, c["plugin"], provider=c["mod"],
                             dependents=c.get("dependents") or (), allow=allow,
                             reference_index=reference_index)
        print(f"[compact] {result['plugin']}: {result['status']} "
              f"{result.get('reason', '')}")
        (compacted if result["status"] in ("COMPACTED", "ALREADY_COMPACTED")
         else skipped).append(result)
    return compacted, skipped


def prefer_pluginless_variant(entry):
    """File-choice metadata only. Never silently replace a downloaded file ID."""
    options = entry.get("variants")
    if not isinstance(options, list):
        return entry, False
    ranked = []
    for option in options:
        if not isinstance(option, dict):
            continue
        label = " ".join(str(option.get(k, "")) for k in
                         ("format", "name", "description", "kind")).casefold()
        pluginless = bool(re.search(r"\b(spid|kid|skypatcher|bos|flm|pluginless|no[ -]esp)\b",
                                    label))
        light = option.get("light") is True
        if option.get("fileid") and (pluginless or light):
            ranked.append((2 if pluginless else 1, option))
    if not ranked:
        return entry, False
    best = max(ranked, key=lambda x: x[0])[1]
    row = dict(entry)
    row["fileid"] = best["fileid"]
    row["file_name"] = best.get("name", row.get("file_name", ""))
    row["light"] = best.get("light") if type(best.get("light")) is bool else None
    row["plugins"] = best.get("plugins", row.get("plugins", []))
    row["pluginless_variant_chosen"] = True
    return row, True



def restore_compact_cli(ctx, plugin, *, provider=None):
    """Resolve an exact installed ESP unambiguously; never launch MO2."""
    from modops import ModopsError
    if Path(plugin).name != plugin or not plugin.lower().endswith(".esp"):
        raise ModopsError("restore-compact requires an exact ESP filename")
    root = Path(ctx.mo2) / "mods"
    candidates = []
    for folder in root.iterdir() if root.is_dir() else ():
        if not folder.is_dir() or (provider is not None and
                                   folder.name.casefold() != provider.casefold()):
            continue
        for path in folder.iterdir():
            if path.is_file() and path.name.casefold() == plugin.casefold():
                candidates.append(path)
    if len(candidates) != 1:
        raise ModopsError(f"restore-compact: expected one installed {plugin}, found {len(candidates)}")
    return restore_compacted(candidates[0])
