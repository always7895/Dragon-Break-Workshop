"""Bounded, standard-library LZ4 block/frame decoder shared by SSE saves and BSA resources."""
import struct

def _lz4_block(data, out, limit, floor=0):
    """Decode LZ4 literals and overlapping matches within declared output bounds."""
    pos = 0

    def length(value):
        nonlocal pos
        if value == 15:
            while True:
                if pos >= len(data):
                    raise ValueError("truncated LZ4 length")
                extra = data[pos]
                pos += 1
                value += extra
                if extra != 255:
                    break
        return value

    while pos < len(data):
        token = data[pos]
        pos += 1
        count = length(token >> 4)
        if pos + count > len(data) or len(out) + count > limit:
            raise ValueError("LZ4 literal exceeds bounds")
        out.extend(data[pos:pos + count])
        pos += count
        if pos == len(data):
            break
        if pos + 2 > len(data):
            raise ValueError("truncated LZ4 match")
        offset = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        count = length(token & 15) + 4
        if not offset or offset > len(out) - floor or len(out) + count > limit:
            raise ValueError("LZ4 match exceeds bounds")
        while count:
            take = min(offset, count)
            out.extend(out[len(out) - offset:len(out) - offset + take])
            count -= take


def _lz4_decode(data, expected):
    out = bytearray()
    if not data.startswith(b"\x04\x22\x4d\x18"):
        _lz4_block(data, out, expected)
    else:
        if len(data) < 7:
            raise ValueError("truncated LZ4 frame")
        flags = data[4]
        if flags >> 6 != 1 or flags & 1:
            raise ValueError("unsupported LZ4 frame version/dictionary")
        pos = 6 + (8 if flags & 8 else 0) + 1
        while True:
            if pos + 4 > len(data):
                raise ValueError("truncated LZ4 block header")
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            if not size:
                break
            raw, size = bool(size & 0x80000000), size & 0x7fffffff
            if pos + size > len(data):
                raise ValueError("truncated LZ4 block")
            block = data[pos:pos + size]
            if raw:
                out.extend(block)
            else:
                _lz4_block(block, out, expected, len(out) if flags & 0x20 else 0)
            if len(out) > expected:
                raise ValueError("LZ4 output exceeds declared size")
            pos += size + (4 if flags & 0x10 else 0)
        if pos + (4 if flags & 4 else 0) != len(data):
            raise ValueError("LZ4 frame length differs from payload")
    if len(out) != expected:
        raise ValueError("BSA expanded size mismatch")
    return bytes(out)


