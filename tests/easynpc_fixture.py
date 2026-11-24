"""Synthetic plugin and BSA writers for the EasyNPC completeness tests (standard library only)."""
from pathlib import Path
import struct


def _record(tag, form_id, data=b""):
    return tag + struct.pack("<IIIIHH", len(data), 0, form_id, 0, 44, 0) + data


def make_plugin(path, masters=(), npc_forms=()):
    """Write a minimal Skyrim SE plugin: TES4 header with masters and one NPC_ group."""
    body = b"HEDR" + struct.pack("<H", 12) + struct.pack("<fII", 1.7, len(npc_forms), 0x800)
    for name in masters:
        raw = name.encode("latin-1") + b"\0"
        body += b"MAST" + struct.pack("<H", len(raw)) + raw + b"DATA" + struct.pack("<H", 8) + b"\0" * 8
    header = b"TES4" + struct.pack("<IIIIHH", len(body), 0, 0, 0, 44, 0) + body
    records = b"".join(_record(b"NPC_", form) for form in npc_forms)
    group = b"GRUP" + struct.pack("<I", 24 + len(records)) + b"NPC_" + struct.pack("<IHHI", 0, 0, 0, 0) + records
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(header + (group if npc_forms else b""))
    return Path(path)


def make_bsa(path, files):
    """Write a v105 BSA index (no payload) naming each 'folder\\file' in files."""
    folders = {}
    for rel in files:
        folder, _, name = rel.replace("/", "\\").rpartition("\\")
        folders.setdefault(folder, []).append(name)
    folder_block = b"".join(
        struct.pack("<QIIQ", 0, len(names), 0, 0) for names in folders.values())
    file_block = b""
    for folder, names in folders.items():
        raw = folder.encode("latin-1") + b"\0"
        file_block += bytes([len(raw)]) + raw + b"".join(struct.pack("<QII", 0, 0, 0) for _ in names)
    name_block = b"".join(n.encode("latin-1") + b"\0" for names in folders.values() for n in names)
    header = struct.pack("<4sIIIIIIII", b"BSA\0", 105, 36, 0x3, len(folders), len(files),
                         sum(len(f) + 1 for f in folders), len(name_block), 0x2)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(header + folder_block + file_block + name_block)
    return Path(path)


def facegeom(plugin, form_id):
    return "meshes\\actors\\character\\facegendata\\facegeom\\%s\\%08x.nif" % (plugin, form_id)
