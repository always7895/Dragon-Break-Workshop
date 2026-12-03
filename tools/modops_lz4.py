"""Bounded, standard-library LZ4 block/frame decoder shared by SSE saves and BSA resources."""
import struct
def _lz4_block(data, out, limit, floor=0):
    pos = 0
    def length(v):
        nonlocal pos
        if v == 15:
            while True:
                if pos >= len(data): raise ValueError("truncated LZ4 length")
                extra = data[pos]
                pos += 1
                v += extra
                if extra != 255: break
        return v
    while pos < len(data):
        tok = data[pos]
        pos += 1
        cnt = length(tok >> 4)
        if pos + cnt > len(data) or len(out) + cnt > limit: raise ValueError("LZ4 literal exceeds bounds")
        out.extend(data[pos:pos + cnt])
        pos += cnt
        if pos == len(data): break
        if pos + 2 > len(data): raise ValueError("truncated LZ4 match")
        off = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        cnt = length(tok & 15) + 4
        if not off or off > len(out) - floor or len(out) + cnt > limit: raise ValueError("LZ4 match exceeds bounds")
        while cnt:
            take = min(off, cnt)
            out.extend(out[len(out) - off:len(out) - off + take])
            cnt -= take
def _lz4_decode(data, expected):
    out = bytearray()
    if not data.startswith(b"\x04\x22\x4d\x18"): _lz4_block(data, out, expected)
    else:
        if len(data) < 7: raise ValueError("truncated LZ4 frame")
        flags = data[4]
        if flags >> 6 != 1 or flags & 1: raise ValueError("unsupported LZ4 frame version/dictionary")
        pos = 6 + (8 if flags & 8 else 0) + 1
        while True:
            if pos + 4 > len(data): raise ValueError("truncated LZ4 block header")
            sz = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            if not sz: break
            raw, sz = bool(sz & 0x80000000), sz & 0x7fffffff
            if pos + sz > len(data): raise ValueError("truncated LZ4 block")
            blk = data[pos:pos + sz]
            if raw: out.extend(blk)
            else: _lz4_block(blk, out, expected, len(out) if flags & 0x20 else 0)
            if len(out) > expected: raise ValueError("LZ4 output exceeds declared size")
            pos += sz + (4 if flags & 0x10 else 0)
        if pos + (4 if flags & 4 else 0) != len(data): raise ValueError("LZ4 frame length differs from payload")
    if len(out) != expected: raise ValueError("BSA expanded size mismatch")
    return bytes(out)
