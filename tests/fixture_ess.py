"""Real-layout synthetic SSE v12 save writer (no game launch / no owner data)."""
from __future__ import annotations
import struct
import zlib

def _wstring(text):
    encoded = text.encode("cp1252")
    return struct.pack("<H", len(encoded)) + encoded

def lz4_literal_block(data):
    """Valid LZ4 block containing exactly one literal-only sequence."""
    n = len(data)
    start = bytes((min(15, n) << 4,))
    if n <= 15:
        return start + data
    remaining = n - 15
    lengths = bytearray()
    while remaining >= 255:
        lengths.append(255)
        remaining -= 255
    lengths.append(remaining)
    return start + bytes(lengths) + data

def make_sse_save(*, full=(), light=(), compression=2, version=12,
                  form_version=78, bad_plugin_size=False, location="Riverwood", player="Hero", played="4E 201 10:30", scripts=None):
    plugin_data = bytes((len(full),)) + b"".join(map(_wstring, full))
    if form_version >= 78:
        plugin_data += struct.pack("<H", len(light))
        plugin_data += b"".join(map(_wstring, light))
    plugin_size = len(plugin_data) + (1 if bad_plugin_size else 0)
    body = bytes((form_version,)) + struct.pack("<I", plugin_size)
    body += plugin_data + b"\x00" * 4
    if scripts is not None:  # {script: {(variable, type), ("", parent)}}: the offset table, one other table, then Papyrus
        names = sorted({"", *scripts, *(t for row in scripts.values() for pair in row for t in pair)})
        at, u32 = names.index, lambda *n: struct.pack(f"<{len(n)}I", *n)
        rows = b"".join(u32(at(n), at(next(t for v, t in row if not v)), len(row) - 1, *(at(t) for pair in sorted(row) if pair[0] for t in pair)) for n, row in scripts.items())
        table = struct.pack("<HI", 6, len(names)) + b"".join(map(_wstring, names)) + u32(len(scripts)) + rows
        start = 17 + 8 + 2 + len(player) + 4 + 2 + len(location) + 2 + len(played) + 2 + 8 + 18 + 10 + 8  # as in the game: counted from the file start
        body = body[:-4] + u32(0, 0, 0, 0, 0, start + len(body) - 4 + 100, *[0] * 19) + u32(1000, 3) + b"abc" + u32(1001, len(table)) + table
    if compression == 2:
        packed = lz4_literal_block(body)
    elif compression == 1:
        packed = zlib.compress(body)
    else:
        packed = body
    header = (struct.pack("<II", version, 3) + _wstring(player) +
              struct.pack("<I", 20) + _wstring(location) +
              _wstring(played) + _wstring("NordRace") +
              struct.pack("<HffQIIH", 1, 2.5, 3.5, 123456789, 2, 1, compression))
    return (b"TESV_SAVEGAME" + struct.pack("<I", len(header)) + header +
            b"\x00" * 8 + struct.pack("<II", len(body), len(packed)) + packed)
