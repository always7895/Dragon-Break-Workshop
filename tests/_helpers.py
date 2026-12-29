"""Shared synthetic binary builders for tests: TES4 plugins (records, groups, subrecords), .strings files and BSA archives."""
import struct, zlib

U32 = lambda n: struct.pack("<I", n)
_b = lambda v: v if isinstance(v, bytes) else v.encode()
sub = lambda kind, data: _b(kind) + struct.pack("<H", len(data)) + data
z = lambda text: text.encode("utf-8") + b"\0"

def record(kind, form_id, subs, flags=0, compress=False):
    body = subs if isinstance(subs, bytes) else b"".join(subs)
    if compress:
        body, flags = U32(len(body)) + zlib.compress(body), flags | 0x00040000
    return _b(kind) + struct.pack("<IIIIHH", len(body), flags, form_id, 0, 44, 0) + body

def group(label, content, group_type=0):
    lbl = label if isinstance(label, bytes) else U32(label) if isinstance(label, int) else label.encode()
    body = bytes(content) if isinstance(content, (bytes, bytearray)) else b"".join(content)
    return b"GRUP" + U32(24 + len(body)) + lbl + struct.pack("<IHHHH", group_type, 0, 0, 0, 0) + body

def plugin_bytes(groups, masters=(), localized=False, flags=0, enc="utf-8", version=1.7, num_recs=0, next_id=0x800, extra=b""):
    hdr = (sub("HEDR", struct.pack("<fII", version, num_recs, next_id))
           + b"".join(sub("MAST", m.encode(enc) + b"\0") + sub("DATA", b"\0" * 8) for m in masters) + extra)
    return b"TES4" + struct.pack("<IIIIHH", len(hdr), (0x80 if localized else 0) | flags, 0, 0, 44, 0) + hdr + b"".join(groups)

def tes4_raw(flags=0, masters=(), recs=b"", **kw):
    return plugin_bytes([recs] if recs else [], masters, flags=flags, **kw)

def wstr(text):
    raw = text.encode("utf-8")
    return struct.pack("<H", len(raw)) + raw

def edid(text):
    return sub("EDID", z(text))

def full(val):
    return sub("FULL", U32(val) if isinstance(val, int) else z(val))

def weaps(*rows):
    return group("WEAP", [record("WEAP", fid, [edid(e), sub("FULL", f if isinstance(f, bytes) else z(f))]) for fid, e, f in rows])

def raw_strings(entries):
    d, body = b"", b""
    for sid, bval in entries:
        d, body = d + struct.pack("<II", sid, len(body)), body + (bval if isinstance(bval, bytes) else bval.encode("utf-8")) + b"\0"
    return struct.pack("<II", len(entries), len(body)) + d + body

def write_bsa(path, files):
    from pathlib import Path
    Path(path).write_bytes(bsa_file(files))

def pex_bytes(strings, *, tail=b"", enc="utf-8", meta=(b"x.psc", b"user", b"pc"), ver=(3, 2, 0, 1)):
    enc_s = lambda s: s if isinstance(s, bytes) else s.encode(enc)
    pstr = lambda b: struct.pack(">H", len(b)) + b
    head = bytes((0xFA, 0x57, 0xC0, 0xDE, *ver)) + b"\0" * 8 + b"".join(pstr(m) for m in meta)
    return head + struct.pack(">H", len(strings)) + b"".join(pstr(enc_s(s)) for s in strings) + tail

def strings_file(entries, kind="strings"):
    directory = b""
    data = b""
    for sid, text in entries:
        directory, raw = directory + struct.pack("<II", sid, len(data)), z(text)
        data += raw if kind == "strings" else U32(len(raw)) + raw
    return struct.pack("<II", len(entries), len(data)) + directory + data

def bsa_file(resources, version=105, compressed=False, embedded=False):
    folders = {}
    for rel, raw in resources.items():
        f, n = rel.rsplit("/", 1)
        folders.setdefault(f, []).append((n, raw))
    names = b"".join(n.encode() + b"\0" for rows in folders.values() for n, _ in rows)
    rec_sz = 24 if version == 105 else 16
    dir_sz = sum(2 + len(f.encode()) + 16 * len(r) for f, r in folders.items())
    offset = 36 + len(folders) * rec_sz + dir_sz + len(names)
    directory = bytearray()
    payload = bytearray()
    records = bytearray()
    for folder, rows in folders.items():
        foff = 36 + len(folders) * rec_sz + len(directory) + len(names)
        records.extend(struct.pack("<QIIQ", 0, len(rows), 0, foff) if version == 105 else struct.pack("<QII", 0, len(rows), foff))
        ef = folder.encode() + b"\0"
        directory.extend(bytes([len(ef)]) + ef)
        for name, raw in rows:
            data = raw
            if compressed:
                n = len(raw)
                packed = (bytes([min(n, 15) << 4]) + (b"\xff" * ((n - 15) // 255) + bytes([(n - 15) % 255]) if n >= 15 else b"") + raw) if version == 105 else zlib.compress(raw)
                data = U32(n) + packed
            if embedded:
                fn = (folder + "/" + name).encode()
                data = bytes([len(fn)]) + fn + data
            directory.extend(struct.pack("<QII", 0, len(data), offset + len(payload)))
            payload.extend(data)
    flags = 3 | (4 if compressed else 0) | (0x100 if embedded else 0)
    return struct.pack("<4s8I", b"BSA\0", version, 36, flags, len(folders), len(resources), sum(len(f.encode()) + 1 for f in folders), len(names), 0) + records + directory + names + payload


def set_so_linger_zero(sock):
    import socket, sys
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0))
