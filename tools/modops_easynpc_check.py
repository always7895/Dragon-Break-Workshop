"""Offline completeness check for an EasyNPC build (standard library only).

EasyNPC logs "[ERR] Analysis failed for X" for a plugin it cannot read and then builds
anyway. Run 20261124-135303 loaded such an output and crashed in the save-check load:
the merged plugin overrode 748 NPCs (master AI Overhaul.esp had failed analysis) while its
BSA carried facegen for only 3 of them. A build counts as complete only when

* no plugin that the merged plugin lists as a master failed analysis, and
* when any other plugin failed analysis, every NPC the output overrides has facegen
  (facegeom mesh) inside the output itself.
"""
from __future__ import annotations

from pathlib import Path
import re
import struct
import zlib

ESP_NAME = "NPC Appearances Merged.esp"
FAILED_RE = re.compile(r"(?m)^[^\r\n]*\[ERR\] Analysis failed for (.+?)[ \t]*\r?$")
FACEGEOM_RE = re.compile(
    r"^meshes/actors/character/facegendata/facegeom/([^/]+)/([0-9a-f]{8})\.nif$")


def analysis_failures(log_text):
    """Casefolded names of plugins that EasyNPC could not analyse."""
    return {m.group(1).strip().casefold() for m in FAILED_RE.finditer(log_text or "")}


def read_plugin(path):
    """Return (masters, npc_formids, record_count) from a TES4 plugin without compression support."""
    data = Path(path).read_bytes()
    if data[:4] != b"TES4":
        raise ValueError("not a plugin: " + str(path))
    size = struct.unpack_from("<I", data, 4)[0]
    masters, offset, end = [], 24, 24 + size
    while offset + 6 <= end:
        tag = data[offset:offset + 4]
        length = struct.unpack_from("<H", data, offset + 4)[0]
        if tag == b"MAST":
            masters.append(data[offset + 6:offset + 6 + length].split(b"\0", 1)[0].decode("latin-1"))
        offset += 6 + length
    npcs, count = [], 0
    pos = end
    while pos + 24 <= len(data):
        tag = data[pos:pos + 4]
        length = struct.unpack_from("<I", data, pos + 4)[0]
        if tag == b"GRUP":
            pos += 24  # descend: the group's records follow the 24 byte header
            continue
        count += 1
        if tag == b"NPC_":
            npcs.append(struct.unpack_from("<I", data, pos + 12)[0])
        pos += 24 + length
    return masters, npcs, count


def localized_inline_npc_names(path):
    """Count NPC_ FULL names that are inline strings inside a plugin flagged localized.

    A localized plugin must carry 4 byte string ids. An inline name there is malformed, and
    Mutagen (EasyNPC) fails with "String in Strings File format had unexpected length: N != 4"
    the moment it compares that NPC (run 20261124-152641: the overlay copies of Unofficial
    Skyrim Modders Patch.esp and AlternatePerspective.esp). Returns 0 for a sound plugin.
    """
    data = Path(path).read_bytes()
    if data[:4] != b"TES4" or not struct.unpack_from("<I", data, 8)[0] & 0x80:
        return 0
    pos = 24 + struct.unpack_from("<I", data, 4)[0]
    bad = 0
    while pos + 24 <= len(data):
        tag = data[pos:pos + 4]
        length = struct.unpack_from("<I", data, pos + 4)[0]
        if tag == b"GRUP":
            pos += 24
            continue
        if tag == b"NPC_":
            body = data[pos + 24:pos + 24 + length]
            if struct.unpack_from("<I", data, pos + 8)[0] & 0x40000:
                try:
                    body = zlib.decompress(body[4:])
                except zlib.error:
                    body = b""
            off = 0
            while off + 6 <= len(body):
                sub = body[off:off + 4]
                size = struct.unpack_from("<H", body, off + 4)[0]
                if sub == b"XXXX":
                    off += 10
                    continue
                if sub == b"FULL" and size != 4:
                    bad += 1
                off += 6 + size
        pos += 24 + length
    return bad


def malformed_sources(mods_dir, failed_names):
    """{plugin casefold: [(mod folder, bad NPC names)]} for failed plugins that are themselves malformed."""
    wanted = {str(n).casefold() for n in failed_names}
    found = {}
    try:
        folders = sorted(p for p in Path(mods_dir).iterdir() if p.is_dir())
    except OSError:
        return found
    for folder in folders:
        for name in wanted:
            for candidate in (folder / name, *(c for c in folder.glob("*") if c.name.casefold() == name)):
                try:
                    bad = localized_inline_npc_names(candidate) if candidate.is_file() else 0
                except (OSError, struct.error):
                    bad = 0
                if bad:
                    found.setdefault(name, []).append((folder.name, bad))
                    break
    return found


def bsa_paths(path):
    """Lowercase 'folder/file' paths of a v103/v104/v105 BSA read from its index only."""
    with open(path, "rb") as stream:
        head = stream.read(36)
        if len(head) < 36 or head[:4] != b"BSA\0":
            return set()
        _, version, offset, flags, folders, files, _, name_bytes, _ = struct.unpack("<4sIIIIIIII", head)
        if version not in (103, 104, 105) or (flags & 3) != 3:
            return set()
        record = 24 if version == 105 else 16
        stream.seek(offset)
        counts = []
        for _ in range(folders):
            row = stream.read(record)
            counts.append(struct.unpack_from("<I", row, 8)[0])
        stream.seek(offset + record * folders)
        names = []
        for count in counts:
            length = stream.read(1)[0]
            folder = stream.read(length).rstrip(b"\0").decode("latin-1")
            stream.seek(16 * count, 1)
            names.append((folder, count))
        blob = stream.read(name_bytes).split(b"\0")
    out, index = set(), 0
    for folder, count in names:
        for _ in range(count):
            if index >= len(blob):
                break
            out.add((folder.replace("\\", "/") + "/" + blob[index].decode("latin-1")).lower())
            index += 1
    return out


def facegen_keys(root):
    """(plugin casefold, 8 hex form id) pairs of facegeom meshes loose or packed under root."""
    root = Path(root)
    keys = set()

    def add(rel):
        match = FACEGEOM_RE.match(rel.replace("\\", "/").lower())
        if match:
            keys.add((match.group(1), match.group(2)))

    for path in root.rglob("*"):
        if path.is_file():
            if path.suffix.lower() == ".bsa":
                try:
                    for rel in bsa_paths(path):
                        add(rel)
                except (OSError, ValueError, struct.error, IndexError):
                    continue
            elif path.suffix.lower() == ".nif":
                add(path.relative_to(root).as_posix())
    return keys


def assess_output(produced, log_text, esp_name=ESP_NAME):
    """Return the completeness verdict of an EasyNPC output folder."""
    produced = Path(produced)
    verdict = {"complete": False, "problems": [], "overrides": 0, "facegen": 0,
               "facegen_missing": 0, "failed_plugins": [], "failed_masters": []}
    esp = next((p for p in produced.rglob("*.esp") if p.name.casefold() == esp_name.casefold()), None)
    if esp is None:
        verdict["problems"].append("MERGED_PLUGIN_MISSING")
        return verdict
    try:
        masters, npcs, _ = read_plugin(esp)
    except (OSError, ValueError, struct.error) as exc:
        verdict["problems"].append("MERGED_PLUGIN_UNREADABLE: " + type(exc).__name__)
        return verdict
    failed = analysis_failures(log_text)
    failed_masters = sorted(m for m in masters if m.casefold() in failed)
    verdict.update(overrides=len(npcs), failed_plugins=sorted(failed), failed_masters=failed_masters)
    if failed_masters:
        verdict["problems"].append("ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: " + ", ".join(failed_masters))
    if failed:
        have = facegen_keys(produced)
        wanted = set()
        for form in npcs:
            index = form >> 24
            plugin = masters[index] if index < len(masters) else esp.name
            wanted.add((plugin.casefold(), "%08x" % (form & 0xFFFFFF)))
        missing = wanted - have
        verdict.update(facegen=len(wanted) - len(missing), facegen_missing=len(missing))
        if missing and not failed_masters:
            verdict["problems"].append(
                f"FACEGEN_MISSING: {len(missing)} of {len(wanted)} overridden NPCs while analysis "
                "failed for " + ", ".join(sorted(failed)))
    verdict["complete"] = not verdict["problems"]
    return verdict
