"""Pillar-4 decision engine: plugin writer helpers shared by the CHT fill, leveled merge, conflict patch and Face Forward."""
import struct
from modops_conflicts import COMPRESSED, decompress_record
from modops_lstring import _sub_bytes
def tes4_bytes(raw_masters, record_count, description=b"ModOps CHT dictionary fill\0", *, grup_count=0):
    body = (_sub_bytes(b"HEDR", struct.pack("<fII", 1.71, record_count + grup_count, 0x800)) + _sub_bytes(b"CNAM", b"ModOps\0")
            + _sub_bytes(b"SNAM", description) + b"".join(_sub_bytes(b"MAST", r) + _sub_bytes(b"DATA", b"\0" * 8) for r in raw_masters))
    return b"TES4" + struct.pack("<II", len(body), 0x200) + struct.pack("<IIHH", 0, 0, 44, 0) + body
def compact_masters(used, pos):
    index = {k: i for i, k in enumerate(sorted(used, key=lambda k: pos.get(k, 0)))}
    return list(index), lambda k: (index[k[0]] << 24) | k[1] if k else 0
def read_record(f, pos, end, flags):
    f.seek(pos)
    head, body = f.read(24), f.read(end - pos - 24)
    return head, decompress_record(body) if flags & COMPRESSED else body
